"""Tenant-local integration transport. No caller-controlled paths, endpoints or secrets."""
import argparse
import base64
from contextlib import nullcontext
from datetime import datetime, timezone
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import threading
import time
from uuid import UUID

from backend.whatsapp_defaults import ENV_KEYS, whatsapp_defaults, whatsapp_environment
from backend.whatsapp_account import paired_number
from backend.operations import BrokerError


def stamp(value=None):
    return datetime.fromtimestamp(time.time() if value is None else value, timezone.utc).isoformat()


def canonical_uuid(value):
    try:
        if str(UUID(value)) != value:
            raise ValueError()
        return value
    except (ValueError, TypeError, AttributeError):
        raise BrokerError('invalid_change', 400) from None


class WhatsAppBridge:
    """Own bridge child, fresh profile session, health verified against exact session."""
    def __init__(self, home, source, node, port=3000):
        self.home, self.source, self.node = Path(home), Path(source), str(node)
        self.session = self.home / 'whatsapp' / 'session'
        self.port, self.process, self.qr, self.expiry = port, None, None, 0
        self.state, self.reason = 'disconnected', None
        self.lock = threading.RLock()

    def _health(self):
        conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=1)
        try:
            conn.request('GET', '/health')
            response = conn.getresponse()
            data = json.loads(response.read(16384))
            if (response.status != 200 or not isinstance(data, dict) or
                    data.get('session') != str(self.session) or
                    ('authenticated' in data and data['authenticated'] is not True)):
                return None
            return data.get('status')
        except (OSError, ValueError):
            return None
        finally:
            conn.close()

    def _config(self):
        raw=(self.home/'config.yaml').read_text()
        try:
            config=json.loads(raw)
        except ValueError:
            import hermes_yaml
            config=hermes_yaml.safe_load(raw)
        if not isinstance(config,dict): raise BrokerError('integration_unavailable',503)
        return config

    def _private_environment(self):
        # Match the native adapter: own process env, then own private secret scope.
        # Never parse, print or copy another profile's .env.
        from gateway.platforms._shared import get_scoped_secret
        environment = dict(os.environ)
        for key in ENV_KEYS.values():
            value = get_scoped_secret(key, None, external_fallback=True)
            if value is not None:
                environment[key] = value
        return environment

    def _environment(self, config):
        whatsapp_defaults(config)  # Validate explicit mode before invoking the runtime.
        environment = self._private_environment()
        return whatsapp_environment(whatsapp_defaults(config, environment), environment)

    def _channel(self, enabled):
        config_path=self.home/'config.yaml'
        previous=self._config()
        try:
            config=whatsapp_defaults(previous, self._private_environment())
        except ValueError as exc:
            raise BrokerError('invalid_whatsapp_mode',503) from exc
        channel=config['platforms']['whatsapp']
        channel.update(enabled=enabled,bridge_port=self.port,session_path=str(self.session))
        if config == previous:
            return
        temporary=self.home/'config.yaml.doers.tmp'
        temporary.write_text(json.dumps(config,indent=2)+'\n')
        temporary.chmod(0o600)
        temporary.replace(config_path)
        (self.home/'doers-gateway-reload').write_text(str(time.time_ns()))

    def status(self):
        with self.lock:
            health = self._health()
            if health == 'connected':
                self._channel(True)
                self.qr, self.expiry = None, 0
                return dict(state='connected', configured=True, expires_at=None, qr_data_url=None,
                            can_connect=False, can_disconnect=True, connected_number=paired_number(self.session))
            if self.qr and self.expiry > time.time() and self.process and self.process.poll() is None:
                state, qr, expires = 'qr_pending', self.qr, stamp(self.expiry)
            else:
                state, qr, expires = self.state, None, None
                if state == 'qr_pending':
                    state = 'expired'
                if state == 'connected':
                    state = 'disconnected'
                if state == 'connecting' and (not self.process or self.process.poll() is not None):
                    state = 'disconnected'
            result = dict(state=state, configured=True, expires_at=expires, qr_data_url=qr,
                          can_connect=state not in ('connecting','qr_pending'),
                          can_disconnect=bool(self.process and self.process.poll() is None) or self.session.exists())
            if self.reason:
                result['reason_code'] = self.reason
            return result

    def connect(self):
        with self.lock:
            if self._health() == 'connected':
                return
            if self.process and self.process.poll() is None:
                if self.state == 'connecting' or (self.qr and self.expiry > time.time()):
                    return
                self.process.terminate()
                try: self.process.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self.process.kill();self.process.wait(timeout=2)
            if self.session.is_symlink() or self.home.is_symlink():
                raise BrokerError('integration_unavailable', 503)
            self.session.mkdir(parents=True, exist_ok=True, mode=0o700)
            self.qr, self.expiry, self.state, self.reason = None, 0, 'connecting', None
            try:
                env = self._environment(self._config())
            except ValueError as exc:
                raise BrokerError('invalid_whatsapp_mode',503) from exc
            env.update(HERMES_HOME=str(self.home), WHATSAPP_SEND_READ_RECEIPTS='false')
            self.process = subprocess.Popen([self.node, str(self.source / 'scripts/whatsapp-bridge/bridge.js'),
                '--pair-json', '--port', str(self.port), '--session', str(self.session)],
                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL,
                env=env, cwd=self.source, start_new_session=True, text=True)
            threading.Thread(target=self._events, args=(self.process,), daemon=True).start()

    def _events(self, process):
        # Consume only explicit pairing JSON. Never persist stdout/QR/phone/user metadata.
        for line in process.stdout:
            if len(line) > 20000:
                continue
            try:
                event = json.loads(line)
            except ValueError:
                continue
            with self.lock:
                if process is not self.process:
                    return
                if event.get('event') == 'qr' and isinstance(event.get('qr'), str) and len(event['qr']) < 8192:
                    try:
                        import qrcode
                        from qrcode.image.pure import PyPNGImage
                        output = io.BytesIO()
                        qrcode.make(event['qr'], image_factory=PyPNGImage).save(output)
                        self.qr = 'data:image/png;base64,' + base64.b64encode(output.getvalue()).decode()
                        self.expiry, self.state = time.time() + 45, 'qr_pending'
                    except Exception:
                        self.state, self.reason = 'error', 'qr_unavailable'
                elif event.get('event') == 'connected':
                    self.qr, self.expiry, self.state = None, 0, 'connected'
                    if self._health() == 'connected': self._channel(True)
                elif event.get('event') == 'error':
                    self.qr, self.expiry, self.state = None, 0, 'error'
                    self.reason = 'passkey_required' if event.get('error') == 'passkey_required' else 'bridge_unavailable'

    def disconnect(self):
        with self.lock:
            self._channel(False)
            # Tenant-only bridge endpoint added by the immutable bootstrap overlay.
            if self._health() is not None:
                conn = http.client.HTTPConnection('127.0.0.1', self.port, timeout=4)
                try:
                    conn.request('POST', '/doers/disconnect')
                    response = conn.getresponse()
                    result=json.loads(response.read(1024))
                    if response.status != 200 or result.get('authenticated') is not False:
                        raise BrokerError('integration_unavailable', 503)
                except OSError:
                    raise BrokerError('integration_unavailable', 503) from None
                finally:
                    conn.close()
            if self.process and self.process.poll() is None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=4)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait(timeout=2)
            if self.session.exists():
                archive = self.session.parent / ('disconnected-' + str(time.time_ns()))
                self.session.rename(archive)  # preserve private credentials for audited recovery; never reuse.
            self.qr, self.expiry, self.state, self.reason = None, 0, 'disconnected', None


class IntegrationBroker:
    def __init__(self, binding, database, bridge, composio=None, configuration_store=None, integration_runtime=None,
                 profile_id=None):
        self.identity = (canonical_uuid(binding['organization_id']), canonical_uuid(binding['agent_id']))
        bound_scopes = [tuple(scope) for scope in (
            getattr(composio, 'scope', None), getattr(configuration_store, 'scope', None),
            getattr(getattr(integration_runtime, 'store', None), 'scope', None),
        ) if isinstance(scope, (tuple, list)) and len(scope) == 3]
        if any(scope[:2] != self.identity for scope in bound_scopes):
            raise ValueError('Invalid integration broker scope')
        inferred = {scope[2] for scope in bound_scopes}
        if profile_id is None:
            profile_id = next(iter(inferred), 'default')
        if (not isinstance(profile_id, str) or len(inferred | {profile_id}) != 1 or
                not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', profile_id)):
            raise ValueError('Invalid integration broker profile')
        self.profile_id = profile_id
        self.bridge, self.composio = bridge, composio
        self.configuration_store = configuration_store
        self.integration_runtime = integration_runtime  # Explicit injection only. Never auto-enable a transport.
        self.db = sqlite3.connect(database, isolation_level=None, check_same_thread=False)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('CREATE TABLE IF NOT EXISTS commands (scope TEXT, actor TEXT, key TEXT, digest TEXT, state TEXT, observed_at TEXT, PRIMARY KEY(scope,actor,key))')
        self.db.execute('''CREATE TABLE IF NOT EXISTS slack_delivery_commands (
            scope TEXT NOT NULL, actor TEXT NOT NULL, key TEXT NOT NULL,
            digest TEXT NOT NULL, state TEXT NOT NULL, outbound_ts TEXT,
            observed_at TEXT NOT NULL, PRIMARY KEY(scope,actor,key))''')
        slack_scope = ':'.join((*self.identity, self.profile_id, 'slack'))
        self.db.execute("""UPDATE slack_delivery_commands SET state='uncertain',observed_at=?
            WHERE scope=? AND state='pending'""", (stamp(), slack_scope))
        self.lock = threading.RLock()

    def _slack_post_message(self, profile_id, actor_id, idempotency_key, parameters):
        from backend import integration_capabilities as access
        if self.composio is None:
            raise BrokerError('integration_unavailable', 503)
        canonical_uuid(idempotency_key)
        expected = {'account_ref', 'team_id', 'channel_id', 'thread_ts', 'text'}
        if set(parameters) != expected:
            raise BrokerError('invalid_change', 400)
        scope = ':'.join((*self.identity, profile_id, 'slack'))
        digest = hashlib.sha256(json.dumps(parameters, sort_keys=True,
                                           separators=(',', ':')).encode()).hexdigest()
        with self.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                old = self.db.execute('''SELECT digest,state,outbound_ts
                    FROM slack_delivery_commands WHERE scope=? AND actor=? AND key=?''',
                    (scope, actor_id, idempotency_key)).fetchone()
                if old:
                    if old[0] != digest:
                        raise BrokerError('idempotency_conflict', 409)
                    if old[1] == 'done' and old[2]:
                        self.db.execute('COMMIT')
                        return {'ts': old[2], 'replayed': True}
                    raise BrokerError('integration_execution_uncertain', 409)
                self.db.execute('INSERT INTO slack_delivery_commands VALUES(?,?,?,?,?,?,?)',
                                (scope, actor_id, idempotency_key, digest,
                                 'pending', None, stamp()))
                self.db.execute('COMMIT')
            except Exception:
                if self.db.in_transaction:
                    self.db.execute('ROLLBACK')
                raise
        try:
            result = self.composio.slack_post_message(
                actor_id, idempotency_key=idempotency_key, **parameters)
            timestamp = result.get('ts') if isinstance(result, dict) else None
            from backend.slack_composio_transport import SLACK_TS
            if not isinstance(timestamp, str) or SLACK_TS.fullmatch(timestamp) is None:
                raise BrokerError('integration_response_invalid', 503)
        except Exception:
            with self.lock:
                self.db.execute("""UPDATE slack_delivery_commands
                    SET state='uncertain',observed_at=?
                    WHERE scope=? AND actor=? AND key=? AND state='pending'""",
                    (stamp(), scope, actor_id, idempotency_key))
            raise
        with self.lock:
            self.db.execute("""UPDATE slack_delivery_commands
                SET state='done',outbound_ts=?,observed_at=?
                WHERE scope=? AND actor=? AND key=? AND state='pending'""",
                (timestamp, stamp(), scope, actor_id, idempotency_key))
        return {'ts': timestamp, 'replayed': False}

    def request(self, operation, organization_id, agent_id, profile_id='default', actor_id=None, idempotency_key=None, **kwargs):
        if operation in ('integration_runtime_snapshot','integration_runtime_status','integration_runtime_authorize',
                         'integration_runtime_complete','integration_runtime_verify','integration_runtime_execute','integration_runtime_disconnect'):
            return self._runtime(operation, organization_id, agent_id, profile_id, actor_id, idempotency_key, **kwargs)
        if operation in ('integration_configurations', 'integration_configuration_save', 'integration_configuration_remove'):
            return self._configurations(operation, organization_id, agent_id, profile_id, actor_id, idempotency_key, **kwargs)
        # All Composio reads/writes in one Unix request share a budget, including
        # the final snapshot. Never start another slow provider request afterward.
        context = self.composio.budget(9) if self.composio and hasattr(self.composio, 'budget') else nullcontext()
        with context:
            return self._request(operation, organization_id, agent_id, profile_id, actor_id, idempotency_key, **kwargs)

    def _runtime(self, operation, organization_id, agent_id, profile_id, actor_id, idempotency_key, **kwargs):
        if (organization_id, agent_id) != self.identity:
            raise BrokerError('not_found', 404)
        if profile_id != self.profile_id:
            raise BrokerError('profile_unsupported', 409)
        canonical_uuid(actor_id)
        if idempotency_key is not None:
            raise BrokerError('invalid_change', 400)
        scope = (*self.identity, profile_id)
        snapshot = operation == 'integration_runtime_snapshot'
        status = operation == 'integration_runtime_status'
        expected = set() if snapshot else {'configuration_id'} if status else {'configuration_id','body'}
        if set(kwargs) != expected:
            raise BrokerError('invalid_change', 400)
        runtime = self.integration_runtime
        if runtime is None:
            if snapshot:
                return dict(zip(('organization_id','agent_id','profile_id'),scope),runtime_available=False,connections=[])
            raise BrokerError('integration_runtime_unavailable', 503)
        if runtime.store.scope != scope or runtime.store is not self.configuration_store:
            raise BrokerError('integration_runtime_unavailable', 503)
        if snapshot:
            return dict(runtime.snapshot(actor_id), runtime_available=True)
        identifier = canonical_uuid(kwargs['configuration_id'])
        if status:
            return dict(runtime.status(actor_id, identifier), runtime_available=True)
        from backend.integration_runtime_routes import runtime_body
        action = operation.removeprefix('integration_runtime_')
        try:
            body = runtime_body(kwargs['body'], 'complete-authorization' if action=='complete' else action)
        except (ValueError,TypeError,AttributeError):
            raise BrokerError('invalid_change',400) from None
        method = runtime.complete_authorization if action=='complete' else getattr(runtime, action)
        return dict(method(actor_id, identifier, **body), runtime_available=True)

    def _configurations(self, operation, organization_id, agent_id, profile_id, actor_id, idempotency_key, **kwargs):
        if (organization_id, agent_id) != self.identity:
            raise BrokerError('not_found', 404)
        if profile_id != self.profile_id:
            raise BrokerError('profile_unsupported', 409)
        canonical_uuid(actor_id)
        if idempotency_key is not None:
            raise BrokerError('invalid_change', 400)
        allowed = set() if operation == 'integration_configurations' else {'body'} if operation == 'integration_configuration_save' else {'body', 'configuration_id'}
        if set(kwargs) != allowed:
            raise BrokerError('invalid_change', 400)
        store = self.configuration_store
        scope = (*self.identity, profile_id)
        if store is None:
            if operation != 'integration_configurations':
                raise BrokerError('configuration_unavailable', 503)
            return dict(zip(('organization_id', 'agent_id', 'profile_id'), scope), configurations=[], available=False)
        if store.scope != scope:
            raise BrokerError('configuration_unavailable', 503)
        if operation == 'integration_configurations':
            return store.snapshot()
        return store.mutate(actor_id, kwargs['body'], kwargs.get('configuration_id'))

    def _request(self, operation, organization_id, agent_id, profile_id='default', actor_id=None, idempotency_key=None, **kwargs):
        if (organization_id, agent_id) != self.identity or profile_id != self.profile_id:
            raise BrokerError('not_found', 404)
        canonical_uuid(actor_id)
        from backend import integration_capabilities as access
        from backend import clickup_destination_configuration as clickup_destination
        from backend import notion_destination_configuration as notion_destination
        if operation == access.SLACK_AUTH_TEST_OPERATION:
            if idempotency_key is not None or set(kwargs) != {'account_ref'}:
                raise BrokerError('invalid_change', 400)
            if self.composio is None:
                raise BrokerError('integration_unavailable', 503)
            return self.composio.slack_auth_test(actor_id, kwargs['account_ref'])
        if operation == access.SLACK_POST_MESSAGE_OPERATION:
            return self._slack_post_message(
                profile_id, actor_id, idempotency_key, kwargs)
        if operation in notion_destination.OPERATIONS | clickup_destination.OPERATIONS:
            if self.composio is None:
                raise BrokerError('integration_unavailable', 503)
            destination = notion_destination if operation in notion_destination.OPERATIONS else clickup_destination
            toolkit = 'notion' if destination is notion_destination else 'clickup'
            if operation == destination.SNAPSHOT:
                if idempotency_key is not None or kwargs:
                    raise BrokerError('invalid_change', 400)
                return getattr(self.composio, toolkit + '_destination_snapshot')(actor_id)
            discovery = destination.SOURCES if destination is notion_destination else destination.LISTS
            if operation == discovery:
                if idempotency_key is not None or set(kwargs) != {'query'}:
                    raise BrokerError('invalid_change', 400)
                return getattr(self.composio, toolkit + '_destination_' +
                               ('sources' if toolkit == 'notion' else 'lists'))(actor_id, kwargs['query'])
            target_key = 'source_id' if toolkit == 'notion' else 'list_id'
            if operation == destination.VALIDATE:
                if set(kwargs) != {target_key, 'expected_revision'}:
                    raise BrokerError('invalid_change', 400)
                canonical_uuid(idempotency_key)
                return getattr(self.composio, 'validate_' + toolkit + '_destination')(
                    actor_id, kwargs[target_key], kwargs['expected_revision'], idempotency_key)
            if set(kwargs) != {'expected_revision'} | ({'validation_id', target_key}
                                                       if operation == destination.SAVE else set()):
                raise BrokerError('invalid_change', 400)
            canonical_uuid(idempotency_key)
            return getattr(self.composio, 'mutate_' + toolkit + '_destination')(
                actor_id, idempotency_key, kwargs['expected_revision'],
                validation_id=kwargs.get('validation_id'), **{target_key: kwargs.get(target_key)},
                revoke=operation == destination.REVOKE)
        if operation in access.OPERATIONS:
            access.validate_request(operation, idempotency_key, kwargs)
            context = kwargs['context']
            if operation == access.CAPABILITY_OPERATION:
                toolkit = kwargs['integration_id']
                from backend.tenant_integrations import toolkit_id
                if not toolkit_id(toolkit):
                    raise BrokerError('invalid_change', 400)
                if self.composio is None:
                    return access.capability((*self.identity, profile_id), toolkit, context)
                return self.composio.capabilities(toolkit, actor_id, context)
            if operation == access.TOOLS_OPERATION:
                return self.composio.read_tools(actor_id, context) if self.composio else {'tools': []}
            if self.composio is None:
                raise BrokerError('integration_unavailable', 503)
            if operation == access.READ_OPERATION:
                name = kwargs['tool_name']
                if name not in access.READ_ACTIONS or not access.context_allows(name, context):
                    raise BrokerError('integration_context_unsupported', 403)
                return self.composio.read_execute(actor_id, name, kwargs['arguments'])
            if operation == access.PREPARE_OPERATION:
                return self.composio.prepare_write(actor_id, context, kwargs['tool_name'], kwargs['arguments'])
            canonical_uuid(idempotency_key)
            return self.composio.write_execute(actor_id, context, kwargs['tool_name'], kwargs['arguments'],
                                              kwargs['account_ref'], kwargs['sender'], canonical_uuid(kwargs['approval_run_id']),
                                              idempotency_key)
        if operation in ('integration_read_tools', 'integration_read_execute'):
            expected = set() if operation == 'integration_read_tools' else {'tool_name', 'arguments'}
            if idempotency_key is not None or set(kwargs) != expected:
                raise BrokerError('invalid_change', 400)
            if self.composio is None:
                if operation == 'integration_read_tools':
                    return {'tools': []}
                raise BrokerError('integration_unavailable', 503)
            if operation == 'integration_read_tools':
                return self.composio.read_tools(actor_id)
            return self.composio.read_execute(actor_id, kwargs['tool_name'], kwargs['arguments'])
        if operation in ('calendar_access', 'calendar_events'):
            if idempotency_key is not None or set(kwargs) != ({'arguments'} if operation == 'calendar_events' else set()):
                raise BrokerError('invalid_change', 400)
            if operation == 'calendar_access':
                return {'available': bool(self.composio and self.composio.calendar_available(actor_id))}
            if self.composio is None:
                raise BrokerError('integration_unavailable', 503)
            return self.composio.calendar_events(actor_id, kwargs['arguments'])
        if operation == 'integration_catalog':
            if set(kwargs) - {'query', 'cursor', 'category'} or idempotency_key is not None:
                raise BrokerError('invalid_change', 400)
            from backend.tenant_integrations import catalog_parameters, curated_items, connection_setup
            from backend.integration_catalog_data import catalog_category, suggested_catalog
            try:
                query, cursor = catalog_parameters(kwargs.get('query', ''), kwargs.get('cursor'))
                category = catalog_category(kwargs.get('category', ''))
            except (ValueError, TypeError, AttributeError):
                raise BrokerError('invalid_change', 400) from None
            if self.composio:
                result = self.composio.catalog(query, cursor, category=category) if category else self.composio.catalog(query, cursor)
            else:
                try:
                    result = suggested_catalog((organization_id, agent_id, profile_id), query, cursor, category)
                except ValueError:
                    raise BrokerError('invalid_change', 400) from None
            return dict(organization_id=organization_id, agent_id=agent_id, profile_id=profile_id, **result)
        if operation in ('composio_connect','composio_disconnect'):
            if set(kwargs) != {'integration_id'}: raise BrokerError('invalid_change',400)
            canonical_uuid(actor_id);canonical_uuid(idempotency_key)
            if self.composio is None: raise BrokerError('integration_setup_required',503)
            self.composio.mutate('connect' if operation=='composio_connect' else 'disconnect',kwargs['integration_id'],actor_id,idempotency_key)
            operation='integration_status'
            kwargs={}
        if kwargs or operation not in ('integration_status', 'whatsapp_connect', 'whatsapp_disconnect'):
            raise BrokerError('invalid_change', 400)
        canonical_uuid(actor_id)
        if operation != 'integration_status' and profile_id != 'default':
            raise BrokerError('integration_unsupported', 409)
        if operation != 'integration_status':
            canonical_uuid(idempotency_key)
            scope = ':'.join((*self.identity, profile_id))
            digest = hashlib.sha256(operation.encode()).hexdigest()
            with self.lock:
                old = self.db.execute('SELECT digest,state FROM commands WHERE scope=? AND actor=? AND key=?',
                    (scope,actor_id,idempotency_key)).fetchone()
                if old and old[0] != digest:
                    raise BrokerError('idempotency_conflict', 409)
                if old and old[1] == 'pending':
                    raise BrokerError('pending_command', 409)
                if old and old[1] == 'failed':
                    raise BrokerError('integration_unavailable', 503)
                if not old:
                    self.db.execute('INSERT INTO commands VALUES (?,?,?,?,?,?)', (scope,actor_id,idempotency_key,digest,'pending',stamp()))
                    try:
                        getattr(self.bridge, 'connect' if operation == 'whatsapp_connect' else 'disconnect')()
                    except Exception:
                        self.db.execute('UPDATE commands SET state=? WHERE scope=? AND actor=? AND key=?', ('failed',scope,actor_id,idempotency_key))
                        raise
                    self.db.execute('UPDATE commands SET state=? WHERE scope=? AND actor=? AND key=?', ('done',scope,actor_id,idempotency_key))
        bridge = self.bridge if profile_id == 'default' else None
        bridge_status = bridge.status() if bridge is not None else dict(
            state='not_configured', configured=False, expires_at=None, qr_data_url=None,
            can_connect=False, can_disconnect=False, reason_code='not_configured')
        item = dict(bridge_status, id='whatsapp', observed_at=stamp())
        from backend.tenant_integrations import connection_setup
        return dict(organization_id=organization_id, agent_id=agent_id, profile_id=profile_id,
                    integrations=[item] + (self.composio.snapshot(actor_id=actor_id) if self.composio else []),
                    configuration_setup={'available': bool(self.configuration_store and self.configuration_store.vault is not None and self.configuration_store.scope == (*self.identity, profile_id))},
                    runtime_setup={'available': self.integration_runtime is not None and self.configuration_store is not None and self.integration_runtime.store is self.configuration_store},
                    connection_setup=self.composio.setup() if self.composio else connection_setup())


class ProfileInventory:
    """Trusted profile authority; request data can never add a profile."""
    def __init__(self, identity, profiles=('default',), source=None):
        self.identity = tuple(identity)
        values = tuple(profiles or ())
        if (not 1 <= len(values) <= 32 or len(set(values)) != len(values) or 'default' not in values or
                any(not isinstance(value, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', value)
                    for value in values)):
            raise ValueError('Invalid integration profiles')
        self.profiles, self.source = frozenset(values), source

    def require(self, profile_id):
        if not isinstance(profile_id, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', profile_id):
            raise BrokerError('not_found', 404)
        allowed = self.profiles
        if self.source is not None:
            try:
                data = self.source.request('profiles_integration_registry', *self.identity)
                if not isinstance(data, dict) or (data.get('organization_id'), data.get('agent_id')) != self.identity:
                    raise ValueError('Invalid integration registry identity')
                values = data.get('profiles')
                if (not isinstance(values, list) or not 1 <= len(values) <= 32 or len(set(values)) != len(values) or
                        any(not isinstance(value, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', value)
                            for value in values)):
                    raise ValueError('Invalid profile inventory')
                allowed = frozenset(values)
            except BrokerError:
                raise BrokerError('profile_unavailable', 503) from None
            except (ValueError, TypeError, AttributeError):
                raise BrokerError('profile_unavailable', 503) from None
        if profile_id not in allowed:
            raise BrokerError('not_found', 404)
        return profile_id

    def require_for_operation(self, profile_id, operation, options):
        from backend.integration_capabilities import OPERATIONS, PANEL_ASSISTANT
        if operation not in OPERATIONS or options.get('context') != PANEL_ASSISTANT:
            return self.require(profile_id)
        if self.source is None:
            raise BrokerError('profile_unavailable', 503)
        try:
            data = self.source.request('profiles_primary_registry', *self.identity)
            if (not isinstance(data, dict) or (data.get('organization_id'), data.get('agent_id')) != self.identity):
                raise ValueError('Invalid primary profile scope')
            primary, profiles = data.get('primary_profile_id'), data.get('profiles')
            if (not isinstance(primary, str) or not isinstance(profiles, list) or not 1 <= len(profiles) <= 32 or
                    any(not isinstance(value, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', value)
                        for value in profiles) or len(set(profiles)) != len(profiles) or primary not in profiles):
                raise ValueError('Invalid primary profile inventory')
        except (BrokerError, ValueError, TypeError, AttributeError):
            raise BrokerError('profile_unavailable', 503) from None
        if profile_id != primary:
            raise BrokerError('not_found', 404)
        return primary


class _UnavailableBridge:
    def status(self):
        return dict(state='not_configured', configured=False, expires_at=None, qr_data_url=None,
                    can_connect=False, can_disconnect=False, reason_code='not_configured')

    def connect(self):
        raise BrokerError('integration_unsupported', 409)

    disconnect = connect


class HostedIntegrationService:
    """Lazily owns one hosted account store per trusted profile in one private DB."""
    def __init__(self, binding, command_database, composio_database, bridge, inventory, *, api_key='',
                 auth_configs=None, callback_url=None, transport=None, configuration_store=None,
                 approval_database=None, clickup_lists=None, notion_sources=None, slack_executors=None):
        from backend.tenant_integrations import ComposioConnectStore
        self.identity = (canonical_uuid(binding['organization_id']), canonical_uuid(binding['agent_id']))
        if inventory.identity != self.identity:
            raise ValueError('Invalid integration inventory')
        self.binding = dict(zip(('organization_id', 'agent_id'), self.identity))
        self.command_database, self.composio_database = command_database, composio_database
        self.bridge, self.inventory = bridge, inventory
        self.store_options = dict(api_key=api_key, auth_configs=auth_configs,
                                  callback_url=callback_url, transport=transport, approval_database=approval_database)
        self.configuration_store = configuration_store
        self.clickup_lists = clickup_lists or {}
        self.notion_sources = notion_sources or {}
        self.slack_executors = slack_executors or {}
        self.stores, self.brokers = {}, {}
        self.store_class = ComposioConnectStore
        self._create('default')
        self.composio, self.broker = self.stores['default'], self.brokers['default']

    def _create(self, profile_id):
        store = self.store_class(self.composio_database, (*self.identity, profile_id),
                                 clickup_lists=self.clickup_lists.get(profile_id, []),
                                 notion_sources=self.notion_sources.get(profile_id, []),
                                 slack_executor=self.slack_executors.get(profile_id), **self.store_options)
        try:
            configuration = self.configuration_store if profile_id == 'default' else None
            broker = IntegrationBroker(self.binding, self.command_database,
                self.bridge if profile_id == 'default' else _UnavailableBridge(), composio=store,
                configuration_store=configuration, profile_id=profile_id)
        except Exception:
            store.close()
            raise
        self.stores[profile_id], self.brokers[profile_id] = store, broker
        return broker

    def request(self, operation, organization_id, agent_id, profile_id='default', **kwargs):
        if (organization_id, agent_id) != self.identity:
            raise BrokerError('not_found', 404)
        if not isinstance(operation, str):
            raise BrokerError('invalid_change', 400)
        profile_id = self.inventory.require_for_operation(profile_id, operation, kwargs)
        broker = self.brokers.get(profile_id) or self._create(profile_id)
        include_scope = kwargs.pop('include_scope', False)
        if type(include_scope) is not bool:
            raise BrokerError('invalid_change', 400)
        result = broker.request(operation, organization_id, agent_id, profile_id=profile_id, **kwargs)
        if include_scope:
            org, parent, profile = self.stores[profile_id].scope
            return dict(organization_id=org, agent_id=parent, profile_id=profile, result=result)
        return result

    def close(self):
        for broker in self.brokers.values():
            broker.db.close()
        for store in self.stores.values():
            store.close()
        self.brokers.clear()
        self.stores.clear()


def main():
    from backend.broker import serve
    parser = argparse.ArgumentParser()
    for option in ('binding','database','socket','home','source','node'):
        parser.add_argument('--' + option, required=True)
    parser.add_argument('--control-socket')
    parser.add_argument('--office-approval-database')
    parser.add_argument('--peer-uid', type=int, default=999)
    args = parser.parse_args()
    os.umask(0o077)
    from backend.integration_configurations import FileCredentialVault, IntegrationConfigurationStore
    from backend.operations import OperationClient
    binding=json.loads(Path(args.binding).read_text())
    private=binding.get('composio',{})
    identity=(canonical_uuid(binding['organization_id']),canonical_uuid(binding['agent_id']))
    control_socket=args.control_socket or binding.get('profile_control_socket')
    inventory=ProfileInventory(identity,binding.get('profiles',('default',)),
                               OperationClient(control_socket) if control_socket else None)
    configuration_store = IntegrationConfigurationStore(
        str(Path(args.database).with_suffix('.configurations.sqlite')),
        (binding['organization_id'], binding['agent_id'], 'default'),
        FileCredentialVault(Path(args.database).with_suffix('.configuration-vault')))
    broker = HostedIntegrationService(binding,args.database,
        str(Path(args.database).with_suffix('.composio.sqlite')),
        WhatsAppBridge(args.home,args.source,args.node),inventory,
        api_key=os.environ.get('DOERS_COMPOSIO_API_KEY',''),auth_configs=private.get('auth_configs',{}),
        callback_url=private.get('callback_url'), configuration_store=configuration_store,
        approval_database=args.office_approval_database)
    try:
        serve(broker,args.socket,args.peer_uid)
    finally:
        broker.close()
        configuration_store.db.close()

if __name__ == '__main__':
    main()
