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
from backend.connected_actions import OPERATION as CONNECTED_ACTION, ConnectedActions
from backend.operations import BrokerError
from backend.crm_workbook import OPERATION as CRM_WORKBOOK_OPERATION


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
        self.activation_file = self.home / 'doers-whatsapp-activation-requested'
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

    def _channel(self, enabled, *, reload_if_unchanged=False):
        config_path=self.home/'config.yaml'
        previous=self._config()
        try:
            config=whatsapp_defaults(previous, self._private_environment())
        except ValueError as exc:
            raise BrokerError('invalid_whatsapp_mode',503) from exc
        channel=config['platforms']['whatsapp']
        channel.update(enabled=enabled,bridge_port=self.port,session_path=str(self.session))
        if config != previous:
            temporary=self.home/'config.yaml.doers.tmp'
            temporary.write_text(json.dumps(config,indent=2)+'\n')
            temporary.chmod(0o600)
            temporary.replace(config_path)
        elif not reload_if_unchanged:
            return
        reload_marker = self.home / 'doers-gateway-reload'
        next_marker = reload_marker.with_suffix('.tmp')
        next_marker.write_text(str(time.time_ns()))
        next_marker.replace(reload_marker)

    def _gateway_serving(self):
        # The Node bridge can be linked before Hermes has reloaded the adapter.
        try:
            from gateway.status import read_runtime_status
            state = read_runtime_status(self.home / 'gateway_state.json')
            updated = datetime.fromisoformat(state['updated_at'].replace('Z', '+00:00'))
            pid = state['pid']
            if (updated.tzinfo is None or not -5 <= time.time() - updated.timestamp() <= 75
                    or state.get('hermes_home', str(self.home)) != str(self.home)
                    or type(pid) is not int or pid <= 1
                    or state['gateway_state'] not in ('running', 'degraded')
                    or state['platforms']['whatsapp']['state'] != 'connected'):
                return False
            # Compare with the exact subprocess launched for this config generation.
            marker = self.home / 'doers-gateway-reload'
            generation = marker.read_text() if marker.exists() else ''
            applied = json.loads((self.home / 'doers-gateway-applied').read_text())
            if applied != {'pid': pid, 'generation': generation}:
                return False
            os.kill(pid, 0)
            return True
        except (AttributeError, TypeError, KeyError, ValueError, OSError, OverflowError, ImportError):
            return False

    def _finish_activation(self):
        # Persist intent before changing config. The supervisor starts all services
        # together after an interruption, so replay is safe if the browser is gone.
        if self.activation_file.is_file():
            self._channel(True, reload_if_unchanged=True)
            self.activation_file.unlink(missing_ok=True)
            self.state, self.reason = 'connected', None

    def resume_activation(self):
        with self.lock:
            if self.activation_file.is_file() and paired_number(self.session):
                self._finish_activation()

    def _wait_for_link(self, process):
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            with self.lock:
                if self.process is not process or not self.activation_file.is_file():
                    return
                if self._health() == 'connected':
                    self._finish_activation()
                    return
                if process.poll() is not None:
                    return
            time.sleep(0.5)
        with self.lock:
            if self.process is process and self.activation_file.exists():
                self.state, self.reason = 'error', 'bridge_unavailable'

    def status(self):
        with self.lock:
            health = self._health()
            if health == 'connected':
                requested = self.activation_file.exists()
                enabled = self._config().get('platforms', {}).get('whatsapp', {}).get('enabled') is True
                if not enabled and not requested:
                    return dict(state='disconnected', configured=True, expires_at=None, qr_data_url=None,
                                can_connect=True, can_disconnect=True)
                if requested or not self._gateway_serving():
                    try:
                        started = (self.activation_file if requested else self.home / 'doers-gateway-reload').stat().st_mtime
                    except FileNotFoundError:
                        started = 0
                    if time.time() - started > 180:
                        return dict(state='error', reason_code='bridge_unavailable', configured=True,
                                    expires_at=None, qr_data_url=None, can_connect=True, can_disconnect=True)
                    return dict(state='connecting', configured=True, expires_at=None, qr_data_url=None,
                                can_connect=False, can_disconnect=True)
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
                if self._gateway_serving() and self._config().get('platforms', {}).get('whatsapp', {}).get('enabled') is True:
                    return
                self.activation_file.touch(mode=0o600)
                self._finish_activation()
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
            self.activation_file.touch(mode=0o600)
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
            if not isinstance(event, dict):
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
                    self.qr, self.expiry, self.state = None, 0, 'connecting'
                    if self.activation_file.is_file():
                        if self._health() == 'connected':
                            self._finish_activation()
                        else:
                            threading.Thread(target=self._wait_for_link, args=(process,), daemon=True).start()
                elif event.get('event') == 'error':
                    self.qr, self.expiry, self.state = None, 0, 'error'
                    self.reason = 'passkey_required' if event.get('error') == 'passkey_required' else 'bridge_unavailable'

    def disconnect(self):
        with self.lock:
            self.activation_file.unlink(missing_ok=True)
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
        self.whatsapp_shared_agent = binding.get('whatsapp_shared_agent_access') is True and profile_id == 'default'
        people = binding.get('whatsapp_additional_account_people', ())
        if not isinstance(people, (tuple, list)):
            raise ValueError('Invalid WhatsApp additional account allowlist')
        self.whatsapp_additional_account_people = frozenset(canonical_uuid(person) for person in people)
        notice_people = binding.get('whatsapp_oauth_notice_people', ())
        if not isinstance(notice_people, (tuple, list)):
            raise ValueError('Invalid WhatsApp OAuth notice allowlist')
        self.whatsapp_oauth_notice_people = frozenset(canonical_uuid(person) for person in notice_people)
        if not self.whatsapp_oauth_notice_people <= self.whatsapp_additional_account_people:
            raise ValueError('WhatsApp OAuth notices require additional account access')
        agenda_people = binding.get('whatsapp_agenda_pilot_people', ())
        if not isinstance(agenda_people, (tuple, list)):
            raise ValueError('Invalid WhatsApp agenda pilot allowlist')
        self.whatsapp_agenda_pilot_people = frozenset(canonical_uuid(person) for person in agenda_people)
        agenda_read_person = binding.get('whatsapp_agenda_read_pilot_person')
        self.whatsapp_agenda_read_pilot_person = canonical_uuid(agenda_read_person) if agenda_read_person is not None else None
        self.bridge, self.composio = bridge, composio
        self.configuration_store = configuration_store
        self.integration_runtime = integration_runtime  # Explicit injection only. Never auto-enable a transport.
        self.db = sqlite3.connect(database, isolation_level=None, check_same_thread=False)
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('CREATE TABLE IF NOT EXISTS commands (scope TEXT, actor TEXT, key TEXT, digest TEXT, state TEXT, observed_at TEXT, PRIMARY KEY(scope,actor,key))')
        self.lock = threading.RLock()

    def request(self, operation, organization_id, agent_id, profile_id='default', actor_id=None, idempotency_key=None, **kwargs):
        if operation in ('integration_runtime_snapshot','integration_runtime_status','integration_runtime_authorize',
                         'integration_runtime_complete','integration_runtime_verify','integration_runtime_execute','integration_runtime_disconnect'):
            return self._runtime(operation, organization_id, agent_id, profile_id, actor_id, idempotency_key, **kwargs)
        if operation in ('integration_configurations', 'integration_configuration_save', 'integration_configuration_remove'):
            return self._configurations(operation, organization_id, agent_id, profile_id, actor_id, idempotency_key, **kwargs)
        # All Composio reads/writes in one Unix request share a budget, including
        # the final snapshot. Never start another slow provider request afterward.
        seconds = 90 if operation == CRM_WORKBOOK_OPERATION else 9
        context = self.composio.budget(seconds) if self.composio and hasattr(self.composio, 'budget') else nullcontext()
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
        if operation == CRM_WORKBOOK_OPERATION:
            from backend.connected_read_catalog import GUSTAVO_ORG
            if organization_id != GUSTAVO_ORG or not self.whatsapp_shared_agent or self.composio is None:
                raise BrokerError('not_found', 404)
            if kwargs or idempotency_key is not None:
                raise BrokerError('invalid_change', 400)
            return self.composio.whatsapp_crm_workbook(actor_id)
        if operation == 'whatsapp_active_integrations':
            if not self.whatsapp_shared_agent or self.composio is None:
                raise BrokerError('not_found', 404)
            if actor_id not in self.whatsapp_additional_account_people:
                raise BrokerError('policy_access_denied', 403)
            if idempotency_key is not None or kwargs:
                raise BrokerError('invalid_change', 400)
            return self.composio.whatsapp_active_integrations(actor_id)
        if operation in ('whatsapp_oauth_notice_rows', 'whatsapp_oauth_notice_status'):
            if not self.whatsapp_shared_agent or self.composio is None:
                raise BrokerError('not_found', 404)
            if actor_id not in self.whatsapp_oauth_notice_people:
                raise BrokerError('policy_access_denied', 403)
            listing = operation == 'whatsapp_oauth_notice_rows'
            if idempotency_key is not None or set(kwargs) != (set() if listing else {'toolkit', 'alias', 'notice_id'}):
                raise BrokerError('invalid_change', 400)
            if listing:
                return self.composio.whatsapp_oauth_notice_rows(actor_id)
            return self.composio.whatsapp_oauth_notice_status(actor_id, **kwargs)
        if operation == 'whatsapp_oauth':
            if not self.whatsapp_shared_agent or self.composio is None:
                raise BrokerError('not_found', 404)
            action = kwargs.get('action')
            additional = action in ('add', 'status_account', 'list_accounts', 'disconnect_account')
            expected = {'action', 'toolkit'}
            if additional and action != 'list_accounts':
                expected.add('alias')
            if action == 'disconnect_account' and 'expected_connection_revision' in kwargs:
                expected.add('expected_connection_revision')
            if set(kwargs) != expected:
                raise BrokerError('invalid_change', 400)
            if additional and actor_id not in self.whatsapp_additional_account_people:
                raise BrokerError('policy_access_denied', 403)
            if action in ('link', 'disconnect', 'add', 'disconnect_account'):
                canonical_uuid(idempotency_key)
            elif idempotency_key is not None:
                raise BrokerError('invalid_change', 400)
            return self.composio.whatsapp_oauth(actor_id=actor_id, idempotency_key=idempotency_key, **kwargs)
        if operation == 'integration_clickup_test_task':
            if not self.whatsapp_shared_agent or self.composio is None:
                raise BrokerError('not_found', 404)
            if set(kwargs) != {'integration_id', 'list_id'} or kwargs['integration_id'] != 'clickup':
                raise BrokerError('invalid_change', 400)
            canonical_uuid(idempotency_key)
            list_id = kwargs['list_id']
            if list_id is not None and (not isinstance(list_id, str) or not re.fullmatch(r'[0-9]{1,24}', list_id)):
                raise BrokerError('invalid_change', 400)
            task = self.composio.test_clickup_task(actor_id, idempotency_key, list_id=list_id)
            return dict(organization_id=organization_id, agent_id=agent_id, profile_id=profile_id, task=task)
        if operation in ('whatsapp_clickup_native_write', 'whatsapp_clickup_agenda_pair'):
            if not self.whatsapp_shared_agent or self.composio is None:
                raise BrokerError('not_found', 404)
            if set(kwargs) != {'epoch', 'arguments'}:
                raise BrokerError('invalid_change', 400)
            canonical_uuid(idempotency_key)
            if operation == 'whatsapp_clickup_agenda_pair':
                if actor_id not in self.whatsapp_agenda_pilot_people:
                    raise BrokerError('policy_access_denied', 403)
                return self.composio.native_agenda_pair(actor_id, idempotency_key, **kwargs)
            return self.composio.native_clickup_task(actor_id, idempotency_key, **kwargs)
        if operation in ('whatsapp_clickup_prepare_task', 'whatsapp_clickup_confirm_task'):
            if not self.whatsapp_shared_agent or self.composio is None:
                raise BrokerError('not_found', 404)
            if idempotency_key is not None:
                raise BrokerError('invalid_change', 400)
            if operation == 'whatsapp_clickup_prepare_task' and set(kwargs) == {'epoch', 'arguments'}:
                return self.composio.prepare_clickup_task(actor_id, **kwargs)
            if operation == 'whatsapp_clickup_confirm_task' and set(kwargs) == {'epoch', 'code'}:
                return self.composio.confirm_clickup_task(actor_id, **kwargs)
            raise BrokerError('invalid_change', 400)
        if operation == 'whatsapp_google_write_execute':
            if not self.whatsapp_shared_agent or self.composio is None:
                raise BrokerError('not_found', 404)
            if idempotency_key is not None or set(kwargs) != {'tool_name', 'arguments', 'operation_id'}:
                raise BrokerError('invalid_change', 400)
            return self.composio.google_write_execute(actor_id, **kwargs)
        if operation in ('integration_read_tools', 'integration_read_execute',
                          'whatsapp_agent_read_tools', 'whatsapp_agent_read_execute'):
            from backend.connected_read_catalog import GUSTAVO_AGENDA_TOOL, GUSTAVO_ORG

            shared = operation.startswith('whatsapp_')
            if shared and not self.whatsapp_shared_agent:
                raise BrokerError('not_found', 404)
            listing = operation.endswith('_tools')
            expected = set() if listing else {'tool_name', 'arguments'}
            if shared and listing and kwargs.get('preferred_toolkit') in ('clickup', 'gmail', 'googlecalendar', 'googlesheets'):
                expected.add('preferred_toolkit')
            arguments = kwargs.get('arguments')
            additional = (
                kwargs.get('additional_accounts') is True if listing else
                str(kwargs.get('tool_name', '')).startswith('google_super_') or
                isinstance(arguments, dict) and 'account_alias' in arguments
            )
            if additional:
                if not shared or actor_id not in self.whatsapp_additional_account_people:
                    raise BrokerError('policy_access_denied', 403)
                if listing:
                    expected.add('additional_accounts')
                    if kwargs.get('preferred_toolkit') == 'googlesuper':
                        expected.add('preferred_toolkit')
            if idempotency_key is not None or set(kwargs) != expected:
                raise BrokerError('invalid_change', 400)
            agenda_read_allowed = (shared and organization_id == GUSTAVO_ORG
                                   and actor_id == self.whatsapp_agenda_read_pilot_person)
            if kwargs.get('tool_name') == GUSTAVO_AGENDA_TOOL and not agenda_read_allowed:
                raise BrokerError('policy_access_denied', 403)
            if self.composio is None:
                if listing:
                    return {'tools': []}
                raise BrokerError('integration_unavailable', 503)
            options = {'shared': True} if shared else {}
            if listing:
                if not shared:
                    # The listing has a time budget. Check first the account people ask about most.
                    options['preferred_toolkit'] = 'gmail'
                available = self.composio.read_tools(actor_id, **options, **kwargs)
                if not agenda_read_allowed:
                    available['tools'] = [name for name in available['tools'] if name != GUSTAVO_AGENDA_TOOL]
                    if 'account_tools' in available:
                        available['account_tools'] = [name for name in available['account_tools']
                                                      if name != GUSTAVO_AGENDA_TOOL]
                return available
            if additional:
                options['additional_accounts'] = True
            return self.composio.read_execute(actor_id, kwargs['tool_name'], kwargs['arguments'], **options)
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
        snapshot_options = {'whatsapp_shared_agent': True} if self.whatsapp_shared_agent else {}
        integrations = self.composio.snapshot(actor_id=actor_id, **snapshot_options) if self.composio else []
        return dict(organization_id=organization_id, agent_id=agent_id, profile_id=profile_id,
                    integrations=[item] + integrations,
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
        if profile_id == 'default':
            return profile_id
        allowed = self.profiles
        if self.source is not None:
            try:
                data = self.source.request('profiles_provider_registry', *self.identity)
                values = data.get('profiles') if isinstance(data, dict) else None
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


class _UnavailableBridge:
    def status(self):
        return dict(state='not_configured', configured=False, expires_at=None, qr_data_url=None,
                    can_connect=False, can_disconnect=False, reason_code='not_configured')

    def connect(self):
        raise BrokerError('integration_unsupported', 409)

    disconnect = connect


class HostedIntegrationService:
    """Lazily owns one hosted account store per trusted profile in one private DB."""
    # Waits for the app of the person, so it does not hold the screen of anyone else.
    free_operations = frozenset((CONNECTED_ACTION,))

    def __init__(self, binding, command_database, composio_database, bridge, inventory, *, api_key='',
                 auth_configs=None, callback_url=None, transport=None, configuration_store=None):
        from backend.tenant_integrations import ComposioConnectStore
        self.identity = (canonical_uuid(binding['organization_id']), canonical_uuid(binding['agent_id']))
        if inventory.identity != self.identity:
            raise ValueError('Invalid integration inventory')
        self.binding = dict(zip(('organization_id', 'agent_id'), self.identity),
                            whatsapp_shared_agent_access=binding.get('whatsapp_shared_agent_access') is True,
                            whatsapp_additional_account_people=binding.get('whatsapp_additional_account_people', ()),
                            whatsapp_oauth_notice_people=binding.get('whatsapp_oauth_notice_people', ()),
                            whatsapp_agenda_pilot_people=binding.get('whatsapp_agenda_pilot_people', ()),
                            whatsapp_agenda_read_pilot_person=binding.get('whatsapp_agenda_read_pilot_person'))
        self.command_database, self.composio_database = command_database, composio_database
        self.bridge, self.inventory = bridge, inventory
        self.store_options = dict(api_key=api_key, auth_configs=auth_configs,
                                  callback_url=callback_url, transport=transport)
        self.configuration_store = configuration_store
        self.stores, self.brokers, self.actions = {}, {}, {}
        self.opening = threading.Lock()
        self.store_class = ComposioConnectStore
        self._create('default')
        self.composio, self.broker = self.stores['default'], self.brokers['default']

    def _create(self, profile_id):
        store = self.store_class(self.composio_database, (*self.identity, profile_id), **self.store_options)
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
        started = time.monotonic()
        profile_id = self.inventory.require(profile_id)
        if operation == CONNECTED_ACTION:
            actor = canonical_uuid(kwargs.pop('actor_id', None))
            if kwargs.pop('idempotency_key', None) is not None or set(kwargs) != {'action', 'arguments', 'turn'}:
                raise BrokerError('invalid_change', 400)
            return self.connected_actions(profile_id).request(actor, **kwargs, spent=time.monotonic() - started)
        with self.opening:
            broker = self.brokers.get(profile_id) or self._create(profile_id)
        return broker.request(operation, organization_id, agent_id, profile_id=profile_id, **kwargs)

    def connected_actions(self, profile_id):
        """Any action of the apps connected to this profile. The caller has already checked who asks."""
        with self.opening:
            if profile_id not in self.brokers:
                self._create(profile_id)
            if profile_id not in self.actions:
                self.actions[profile_id] = ConnectedActions(self.stores[profile_id])
            return self.actions[profile_id]

    def close(self):
        self.actions.clear()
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
    parser.add_argument('--peer-uid', type=int, default=999)
    args = parser.parse_args()
    os.umask(0o077)
    from backend.integration_configurations import FileCredentialVault, IntegrationConfigurationStore
    from backend.operations import OperationClient
    binding=json.loads(Path(args.binding).read_text())
    if os.environ.get('DOERS_WHATSAPP_SHARED_AGENT_ACCESS') == '1':
        binding['whatsapp_shared_agent_access'] = True
    private=binding.get('composio',{})
    identity=(canonical_uuid(binding['organization_id']),canonical_uuid(binding['agent_id']))
    control_socket=args.control_socket or binding.get('profile_control_socket')
    inventory=ProfileInventory(identity,binding.get('profiles',('default',)),
                               OperationClient(control_socket) if control_socket else None)
    configuration_store = IntegrationConfigurationStore(
        str(Path(args.database).with_suffix('.configurations.sqlite')),
        (binding['organization_id'], binding['agent_id'], 'default'),
        FileCredentialVault(Path(args.database).with_suffix('.configuration-vault')))
    bridge = WhatsAppBridge(args.home, args.source, args.node)
    bridge.resume_activation()
    broker = HostedIntegrationService(binding,args.database,
        str(Path(args.database).with_suffix('.composio.sqlite')),
        bridge,inventory,
        api_key=os.environ.get('DOERS_COMPOSIO_API_KEY',''),auth_configs=private.get('auth_configs',{}),
        callback_url=private.get('callback_url'),configuration_store=configuration_store)
    try:
        serve(broker,args.socket,args.peer_uid)
    finally:
        broker.close()
        configuration_store.db.close()

if __name__ == '__main__':
    main()
