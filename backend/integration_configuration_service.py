"""Private, configuration-only Unix broker. No native home or external transport.

Each binding owns an IntegrationBroker and a private SQLite/vault directory. An
optional existing Unix client preserves explicitly requested legacy integrations;
configuration operations never touch it. Runtime activation is deliberately absent.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import stat

from backend import integration_capabilities as access
from backend import clickup_destination_configuration as clickup_destination
from backend import notion_destination_configuration as notion_destination
from backend.integration_configurations import FileCredentialVault, IntegrationConfigurationStore
from backend.operations import BrokerError, OperationClient
from backend.organization_task_manager_policy import (
    CONTROL_OPERATIONS as TASK_MANAGER_OPERATIONS,
    OrganizationTaskManagerPolicy,
    POLICY_GET as TASK_MANAGER_GET,
    POLICY_SET as TASK_MANAGER_SET,
)
from backend.supabase_mcp_contract import OPERATIONS as SUPABASE_MCP_OPERATIONS, unavailable, validate_parameters
from backend.tenant_integration_broker import IntegrationBroker, ProfileInventory, canonical_uuid
from backend.whatsapp_account import verified_number
from backend.whatsapp_native_contacts import validate_contact_change
from backend.whatsapp_native_groups import validate_group_change
from backend import whatsapp_pairing_contract as pairing

MAX_BINDINGS = 128
MAX_BINDINGS_BYTES = 65536
CONFIGURATION_OPERATIONS = frozenset((
    'integration_configurations', 'integration_configuration_save', 'integration_configuration_remove',
    'integration_runtime_snapshot', 'integration_runtime_status', 'integration_runtime_authorize',
    'integration_runtime_complete', 'integration_runtime_verify', 'integration_runtime_execute',
    'integration_runtime_disconnect',
))
NATIVE_WHATSAPP_MUTATIONS = {
    'whatsapp_native_group_change': validate_group_change,
    'whatsapp_native_contact_change': validate_contact_change,
}
NATIVE_WHATSAPP_OPERATIONS = frozenset(('whatsapp_native_policy', *NATIVE_WHATSAPP_MUTATIONS))
LEGACY_OPERATIONS = frozenset((
    'integration_status', 'integration_catalog', 'whatsapp_connect', 'whatsapp_disconnect',
    'composio_connect', 'composio_disconnect', 'integration_read_tools', 'integration_read_execute',
)) | access.OPERATIONS | notion_destination.OPERATIONS | clickup_destination.OPERATIONS
TRUSTED_READ_OPERATIONS = frozenset(('integration_read_tools', 'integration_read_execute'))


class LegacyIntegrationClient(OperationClient):
    # The guided broker budgets 9s. Leave time inside the outer 12s transport
    # for the independent channel observer and the final response projection.
    operation_timeouts = {operation: 9.5 for operation in LEGACY_OPERATIONS | SUPABASE_MCP_OPERATIONS.keys()}


class WhatsAppObservationClient(OperationClient):
    operation_timeouts = {
        'integration_status': 2, 'whatsapp_native_policy': 2,
        **dict.fromkeys(NATIVE_WHATSAPP_MUTATIONS, 5),
    }


class WhatsAppPairingClient(OperationClient):
    operation_timeouts = dict.fromkeys(pairing.OPERATIONS, 4)


def agent_binding_control_sources(filename):
    """Resolve only exact-identity control sockets from the existing private registry."""
    if not filename:
        return None
    from backend.platform import HermesBindings
    bindings = HermesBindings(filename=filename)
    return bindings if bindings.valid else None


def private_path(value):
    """Reject aliases and symlinks, including symlinked ancestor directories."""
    path = Path(value)
    if (not path.is_absolute() or str(path) != str(value) or '..' in path.parts or
            any(parent.is_symlink() for parent in (path, *path.parents))):
        raise ValueError('Invalid private service path')
    return path


def checked_bindings(bindings):
    if not isinstance(bindings, list) or not 1 <= len(bindings) <= MAX_BINDINGS:
        raise ValueError('Invalid configuration bindings')
    result = {}
    for entry in bindings:
        if (not isinstance(entry, dict) or not {'organization_id', 'agent_id'} <= set(entry) or
                set(entry) - {'organization_id', 'agent_id', 'legacy_socket', 'whatsapp_status_socket',
                              'supabase_mcp', 'profiles', 'profile_control_socket', 'whatsapp_pairing_socket'}):
            raise ValueError('Invalid configuration binding')
        try:
            identity = (canonical_uuid(entry['organization_id']), canonical_uuid(entry['agent_id']))
        except BrokerError:
            raise ValueError('Invalid configuration binding identity') from None
        if identity in result:
            raise ValueError('Duplicate configuration binding')
        if 'whatsapp_pairing_socket' in entry and ('whatsapp_status_socket' not in entry or
                entry['whatsapp_pairing_socket'] == entry['whatsapp_status_socket']):
            raise ValueError('Pairing requires a separate native observation binding')
        legacy_socket = entry.get('legacy_socket')
        supabase_mcp = entry.get('supabase_mcp', False)
        if type(supabase_mcp) is not bool or supabase_mcp and not legacy_socket:
            raise ValueError('Invalid Supabase MCP binding')
        try:
            ProfileInventory(identity, entry.get('profiles', ['default']))
        except ValueError:
            raise ValueError('Invalid configuration profiles') from None
        for field in ('legacy_socket', 'whatsapp_status_socket', 'profile_control_socket', 'whatsapp_pairing_socket'):
            if field not in entry:
                continue
            value = entry[field]
            if (not isinstance(value, str) or len(value) > 107 or
                    not re.fullmatch(r'/run/(?:[A-Za-z0-9_-][A-Za-z0-9_.-]*/)+broker\.sock', value)):
                raise ValueError('Invalid integration socket')
            path = private_path(value)
            if (path.parts[:2] != ('/', 'run') or path.name != 'broker.sock' or
                    len(path.parts) < 4 or path.exists() and not path.is_socket()):
                raise ValueError('Invalid integration socket')
        result[identity] = legacy_socket
    return result


def load_bindings(value):
    path = private_path(value)
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_size > MAX_BINDINGS_BYTES:
            raise ValueError('Invalid configuration bindings file')
        with os.fdopen(descriptor, 'rb', closefd=False) as stream:
            raw = stream.read(MAX_BINDINGS_BYTES + 1)
        if len(raw) > MAX_BINDINGS_BYTES:
            raise ValueError('Invalid configuration bindings file')
        entries = json.loads(raw)
        checked_bindings(entries)
        return entries
    finally:
        os.close(descriptor)


def private_directory(path):
    path = private_path(path)
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    path.chmod(0o700)
    return path


def private_database(path):
    for candidate in (path, Path(str(path) + '-wal'), Path(str(path) + '-shm')):
        private_path(candidate)
        if candidate.exists():
            metadata = candidate.stat()
            if not stat.S_ISREG(metadata.st_mode) or metadata.st_nlink != 1:
                raise ValueError('Invalid configuration database')
            candidate.chmod(0o600)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    os.close(descriptor)
    return path


class DisabledBridge:
    """No native adapter, process, network connection, or credential discovery."""
    def status(self):
        return dict(state='not_configured', configured=False, expires_at=None, qr_data_url=None,
                    can_connect=False, can_disconnect=False, reason_code='not_configured')

    def connect(self):
        raise BrokerError('integration_not_configured', 503)

    def disconnect(self):
        raise BrokerError('integration_not_configured', 503)


class IntegrationConfigurationService:
    def __init__(self, bindings, data_directory, legacy_client_factory=LegacyIntegrationClient,
                 whatsapp_status_client_factory=WhatsAppObservationClient,
                 profile_source_factory=OperationClient, agent_bindings_file='',
                 whatsapp_pairing_client_factory=WhatsAppPairingClient,
                 task_manager_runtime_readiness=None, task_manager_activation_enabled=False):
        entries = checked_bindings(bindings)
        self.data_directory = private_directory(data_directory)
        self.task_manager_policy = OrganizationTaskManagerPolicy(
            private_database(self.data_directory / 'task-manager.sqlite'),
            runtime_readiness=task_manager_runtime_readiness,
            activation_enabled=task_manager_activation_enabled)
        self.whatsapp_pairing_clients = {}
        self.brokers, self.legacy_clients, self.whatsapp_status_clients, self.inventories = {}, {}, {}, {}
        self.supabase_mcp_bindings = {(entry['organization_id'], entry['agent_id'])
                                      for entry in bindings if entry.get('supabase_mcp')}
        status_sockets = {(entry['organization_id'], entry['agent_id']): entry['whatsapp_status_socket']
                          for entry in bindings if 'whatsapp_status_socket' in entry}
        configured = {(entry['organization_id'], entry['agent_id']): entry for entry in bindings}
        control_sources = agent_binding_control_sources(agent_bindings_file)
        try:
            for identity, legacy_socket in entries.items():
                entry = configured[identity]
                control_socket = entry.get('profile_control_socket')
                if control_socket is None and control_sources is not None:
                    control_socket = control_sources.control_socket(*identity)
                source = profile_source_factory(control_socket) if control_socket else None
                self.inventories[identity] = ProfileInventory(identity, entry.get('profiles', ['default']), source)
                self._create_broker(identity, 'default')
                if legacy_socket is not None:
                    self.legacy_clients[identity] = legacy_client_factory(legacy_socket)
                if identity in status_sockets:
                    self.whatsapp_status_clients[identity] = whatsapp_status_client_factory(status_sockets[identity])
                if 'whatsapp_pairing_socket' in entry:
                    self.whatsapp_pairing_clients[identity] = whatsapp_pairing_client_factory(entry['whatsapp_pairing_socket'])
        except Exception:
            self.close()
            raise

    def _create_broker(self, identity, profile_id):
        # Full server-authorized scope owns the opaque directory name. The default
        # formula is unchanged, preserving all existing rows and vault references.
        identifier = hashlib.sha256(':'.join((*identity, profile_id)).encode()).hexdigest()
        directory = private_directory(self.data_directory / identifier)
        store = IntegrationConfigurationStore(private_database(directory / 'configurations.sqlite'),
            (*identity, profile_id), FileCredentialVault(directory / 'vault'))
        try:
            broker = IntegrationBroker(dict(zip(('organization_id', 'agent_id'), identity)),
                private_database(directory / 'commands.sqlite'), DisabledBridge(), configuration_store=store,
                profile_id=profile_id)
        except Exception:
            store.db.close()
            raise
        key = identity if profile_id == 'default' else (*identity, profile_id)
        self.brokers[key] = broker
        # SQLite WAL/shm inherit database permissions; force existing files private too.
        private_database(directory / 'commands.sqlite')
        private_database(directory / 'configurations.sqlite')
        return broker

    def _broker(self, identity, profile_id):
        key = identity if profile_id == 'default' else (*identity, profile_id)
        return self.brokers.get(key) or self._create_broker(identity, profile_id)

    def request(self, operation, organization_id, agent_id, profile_id='default', actor_id=None,
                idempotency_key=None, **kwargs):
        identity = (canonical_uuid(organization_id), canonical_uuid(agent_id))
        canonical_uuid(actor_id)
        if identity not in self.inventories:
            raise BrokerError('not_found', 404)
        if not isinstance(operation, str):
            raise BrokerError('invalid_change', 400)
        profile_id = self.inventories[identity].require_for_operation(profile_id, operation, kwargs)
        if operation in TASK_MANAGER_OPERATIONS:
            scope = dict(organization_id=identity[0], agent_id=identity[1], profile_id=profile_id)
            if operation == TASK_MANAGER_GET:
                if idempotency_key is not None or kwargs:
                    raise BrokerError('invalid_change', 400)
                return dict(self.task_manager_policy.get(identity[0]), **scope, available=True,
                            runtime_ready=self.task_manager_policy.runtime_ready(identity[0]))
            if operation == TASK_MANAGER_SET:
                if set(kwargs) != {'manager', 'expected_revision'}:
                    raise BrokerError('invalid_change', 400)
                result = self.task_manager_policy.set(
                    identity[0], actor_id, kwargs['manager'], kwargs['expected_revision'], idempotency_key)
                return dict(result, **scope, available=True,
                            runtime_ready=self.task_manager_policy.runtime_ready(identity[0]))
            raise BrokerError('invalid_change', 400)
        if operation in SUPABASE_MCP_OPERATIONS:
            if idempotency_key is not None:
                raise BrokerError('invalid_change', 400)
            validate_parameters(operation, kwargs)
            if identity not in self.supabase_mcp_bindings:
                if operation == 'supabase_mcp_status':
                    return unavailable((*identity, profile_id))
                raise BrokerError('supabase_mcp_unavailable', 503)
            if profile_id != 'default':
                raise BrokerError('supabase_mcp_unavailable', 503)
            result = self.legacy_clients[identity].request(operation, *identity, profile_id=profile_id,
                                                          actor_id=actor_id, **kwargs)
            if (not isinstance(result, dict) or
                    (result.get('organization_id'), result.get('agent_id'), result.get('profile_id')) != (*identity, profile_id)):
                raise BrokerError('integration_response_invalid', 503)
            return result
        if operation in pairing.OPERATIONS:
            return self._native_pairing(operation, identity, profile_id, actor_id, idempotency_key, kwargs)
        if operation not in CONFIGURATION_OPERATIONS | LEGACY_OPERATIONS | NATIVE_WHATSAPP_OPERATIONS:
            raise BrokerError('invalid_change', 400)
        if operation in NATIVE_WHATSAPP_OPERATIONS:
            if (profile_id != 'default' or idempotency_key is not None or
                    identity not in self.whatsapp_status_clients):
                raise BrokerError('policy_native_unavailable', 503)
            validate = NATIVE_WHATSAPP_MUTATIONS.get(operation)
            changing = validate is not None
            if set(kwargs) != ({'body'} if changing else set()):
                raise BrokerError('invalid_change', 400)
            if changing:
                validate(kwargs['body'])
            result = self.whatsapp_status_clients[identity].request(operation, *identity,
                profile_id=profile_id, actor_id=actor_id, **kwargs)
            if (not isinstance(result, dict) or
                    any(result.get(key) != value for key, value in zip(
                        ('organization_id', 'agent_id', 'profile_id'), (*identity, profile_id))) or
                    (result.get('state') not in ('applied', 'pending_restart') if changing else result.get('mode') != 'native')):
                raise BrokerError('policy_native_unavailable', 503)
            return result
        broker = self._broker(identity, profile_id)
        parameters = dict(profile_id=profile_id, actor_id=actor_id, idempotency_key=idempotency_key, **kwargs)
        if operation in CONFIGURATION_OPERATIONS:
            return broker.request(operation, *identity, **parameters)
        self._validate_legacy(operation, idempotency_key, kwargs)
        if (profile_id != 'default' or identity in self.whatsapp_status_clients) and operation in ('whatsapp_connect', 'whatsapp_disconnect'):
            raise BrokerError('integration_unsupported', 409)
        legacy = self.legacy_clients.get(identity)
        scoped_action = operation in access.TRUSTED_AGENT_OPERATIONS or operation in TRUSTED_READ_OPERATIONS
        if legacy is not None and scoped_action:
            parameters['include_scope'] = True
        result = (legacy if legacy is not None else broker).request(operation, *identity, **parameters)
        if legacy is not None and scoped_action:
            if (not isinstance(result, dict) or
                    (result.get('organization_id'), result.get('agent_id'), result.get('profile_id')) != (*identity, profile_id)):
                raise BrokerError('integration_response_invalid', 503)
            result = result.get('result')
        if operation in access.TRUSTED_AGENT_OPERATIONS:
            if not isinstance(result, dict):
                raise BrokerError('integration_response_invalid', 503)
            return result
        if operation in TRUSTED_READ_OPERATIONS:
            if (not isinstance(result, dict) or operation == 'integration_read_tools' and
                    (set(result) != {'tools'} or not isinstance(result['tools'], list))):
                raise BrokerError('integration_response_invalid', 503)
            return result
        scope = dict(organization_id=organization_id, agent_id=agent_id, profile_id=profile_id)
        if not isinstance(result, dict) or any(result.get(key) != value for key, value in scope.items()):
            raise BrokerError('integration_response_invalid', 503)
        if operation == access.CAPABILITY_OPERATION:
            return access.checked_capability(result, (*identity, profile_id), kwargs['integration_id'], kwargs['context'])
        if operation == 'integration_status' and profile_id == 'default' and identity in self.whatsapp_status_clients:
            rows = result.get('integrations')
            if not isinstance(rows, list) or len(rows) > 40:
                raise BrokerError('integration_response_invalid', 503)
            whatsapp = self._whatsapp_status(identity, scope, actor_id)
            result = dict(result, integrations=[whatsapp] + [row for row in rows
                if not isinstance(row, dict) or row.get('id') != 'whatsapp'])
        if operation != 'integration_catalog':
            # Legacy native auth cannot imply readiness of the separate generic runtime.
            return dict(result, configuration_setup={'available': True}, runtime_setup={'available': False})
        return result

    def _whatsapp_status(self, identity, scope, actor_id):
        # The observer supplies only this channel, with pairing operations disabled.
        from backend.tenant_integrations import timestamp, utc_now
        now = utc_now()
        fallback = dict(id='whatsapp', state='error', configured=True, observed_at=now.isoformat(),
                        expires_at=None, qr_data_url=None, can_connect=False, can_disconnect=False,
                        reason_code='service_unavailable')
        if identity in self.whatsapp_pairing_clients:
            fallback['connection_mode'] = 'native'
        try:
            data = self.whatsapp_status_clients[identity].request('integration_status', *identity,
                profile_id=scope['profile_id'], actor_id=actor_id)
            if (not isinstance(data, dict) or any(data.get(key) != value for key, value in scope.items()) or
                    not isinstance(data.get('integrations'), list) or len(data['integrations']) != 1):
                return fallback
            row = data['integrations'][0]
            if (not isinstance(row, dict) or row.get('id') != 'whatsapp' or row.get('configured') is not True or
                    row.get('state') not in ('connected', 'disconnected', 'error') or
                    type(row.get('can_connect')) is not bool or type(row.get('can_disconnect')) is not bool or
                    row.get('expires_at') is not None or row.get('qr_data_url') is not None or
                    row.get('reason_code') not in (None, 'bridge_unavailable', 'stale_status', 'service_unavailable')):
                return fallback
            observed = timestamp(row.get('observed_at'))
            if not -30 <= (now - observed).total_seconds() <= 120:
                return fallback
            return dict(fallback, state=row['state'], observed_at=observed.isoformat(),
                        reason_code=row.get('reason_code'),
                        connected_number=verified_number(row.get('connected_number')) if row['state'] == 'connected' else None)
        except (BrokerError, OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError):
            return fallback

    def _native_pairing(self, operation, identity, profile_id, actor_id, key, kwargs):
        from backend.tenant_integrations import png_data_url, timestamp, utc_now
        if profile_id != 'default' or identity not in self.whatsapp_pairing_clients:
            raise BrokerError('integration_unsupported', 409)
        if set(kwargs) != ({'attempt_id'} if operation == pairing.CANCEL else set()):
            raise BrokerError('invalid_change', 400)
        if operation == pairing.STATUS:
            if key is not None:
                raise BrokerError('invalid_change', 400)
        else:
            canonical_uuid(key)
        if operation == pairing.CANCEL:
            canonical_uuid(kwargs['attempt_id'])
        scope = dict(organization_id=identity[0], agent_id=identity[1], profile_id=profile_id)
        observed = self._whatsapp_status(identity, scope, actor_id)
        active = observed['state'] == 'connected'
        try:
            result = self.whatsapp_pairing_clients[identity].request(
                operation, *identity, profile_id=profile_id, actor_id=actor_id, idempotency_key=key, **kwargs)
            if not isinstance(result, dict) or any(result.get(name) != value for name, value in scope.items()):
                raise ValueError()
            rows = result['integrations']
            if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
                raise ValueError()
            row = rows[0]
            state, reason = row['state'], row['reason_code']
            can_connect, can_cancel = row['can_connect'], row['can_disconnect']
            if (row.get('id') != 'whatsapp' or row.get('configured') is not True or state not in pairing.STATES or
                    reason is not None and reason not in pairing.REASONS or
                    type(can_connect) is not bool or type(can_cancel) is not bool or
                    can_connect and state not in ('disconnected', 'expired', 'error') or
                    can_cancel and state not in ('connecting', 'qr_pending')):
                raise ValueError()
            now, seen = utc_now(), timestamp(row['observed_at'])
            attempt_id = canonical_uuid(row.get('pairing_attempt_id')) if can_cancel else None
            qr, expires = None, None
            if not -5 <= (now - seen).total_seconds() <= 10:
                raise ValueError()
            if state == 'qr_pending':
                qr = png_data_url(row['qr_data_url'])
                expires = timestamp(row['expires_at'])
                if not qr or not attempt_id or (expires - seen).total_seconds() > 21:
                    raise ValueError()
                if expires <= now:
                    state, qr, expires = 'connecting', None, None
            if active and state == 'disconnected':
                state = 'connected'
            return dict(scope, integrations=[dict(id='whatsapp', configured=True, connection_mode='native',
                state=state, reason_code=reason, can_connect=can_connect, can_disconnect=can_cancel,
                active_session=active, connected_number=observed.get('connected_number'),
                pairing_attempt_id=attempt_id, qr_data_url=qr, expires_at=expires.isoformat() if expires else None,
                observed_at=seen.isoformat())])
        except BrokerError:
            if operation != pairing.STATUS:
                raise
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
            if operation != pairing.STATUS:
                raise BrokerError('integration_unavailable', 503) from None
        return dict(scope, integrations=[dict(observed, reason_code=None if active else 'service_unavailable',
                                              can_connect=False, can_disconnect=False)])

    @staticmethod
    def _validate_legacy(operation, idempotency_key, kwargs):
        from backend.tenant_integrations import catalog_parameters, toolkit_id
        from backend.integration_catalog_data import catalog_category
        if operation in access.OPERATIONS:
            access.validate_request(operation, idempotency_key, kwargs)
            if operation == access.CAPABILITY_OPERATION and not toolkit_id(kwargs['integration_id']):
                raise BrokerError('invalid_change', 400)
        elif operation in notion_destination.OPERATIONS | clickup_destination.OPERATIONS:
            destination = notion_destination if operation in notion_destination.OPERATIONS else clickup_destination
            target_key = 'source_id' if destination is notion_destination else 'list_id'
            if operation == destination.SNAPSHOT:
                valid = idempotency_key is None and not kwargs
            elif operation == (destination.SOURCES if destination is notion_destination else destination.LISTS):
                valid = idempotency_key is None and set(kwargs) == {'query'}
                if valid:
                    try: destination.query_text(kwargs['query'])
                    except ValueError: valid = False
            elif operation == destination.VALIDATE:
                valid = (set(kwargs) == {target_key, 'expected_revision'} and
                         type(kwargs['expected_revision']) is int)
                if valid:
                    try:
                        if destination is notion_destination:
                            canonical_uuid(kwargs[target_key])
                        elif not isinstance(kwargs[target_key], str) or not re.fullmatch(r'[0-9]{1,24}', kwargs[target_key]):
                            raise BrokerError('invalid_change', 400)
                        canonical_uuid(idempotency_key)
                    except BrokerError: valid = False
            else:
                expected = {'expected_revision'} | ({'validation_id', target_key}
                                                    if operation == destination.SAVE else set())
                valid = set(kwargs) == expected and type(kwargs['expected_revision']) is int
                try: canonical_uuid(idempotency_key)
                except BrokerError: valid = False
                if valid and operation == destination.SAVE:
                    try:
                        canonical_uuid(kwargs['validation_id'])
                        if destination is notion_destination:
                            canonical_uuid(kwargs[target_key])
                        elif not isinstance(kwargs[target_key], str) or not re.fullmatch(r'[0-9]{1,24}', kwargs[target_key]):
                            raise BrokerError('invalid_change', 400)
                    except BrokerError: valid = False
            if not valid:
                raise BrokerError('invalid_change', 400)
        elif operation in ('integration_status', 'integration_catalog'):
            if idempotency_key is not None or set(kwargs) - ({'query', 'cursor', 'category'} if operation == 'integration_catalog' else set()):
                raise BrokerError('invalid_change', 400)
            if operation == 'integration_catalog':
                try:
                    catalog_parameters(kwargs.get('query', ''), kwargs.get('cursor'))
                    catalog_category(kwargs.get('category', ''))
                except (ValueError, TypeError, AttributeError):
                    raise BrokerError('invalid_change', 400) from None
        elif operation in TRUSTED_READ_OPERATIONS:
            expected = set() if operation == 'integration_read_tools' else {'tool_name', 'arguments'}
            if idempotency_key is not None or set(kwargs) != expected or (
                    operation == 'integration_read_execute' and
                    (not isinstance(kwargs['tool_name'], str) or not isinstance(kwargs['arguments'], dict))):
                raise BrokerError('invalid_change', 400)
        else:
            canonical_uuid(idempotency_key)
            if operation.startswith('composio_'):
                if set(kwargs) != {'integration_id'} or not toolkit_id(kwargs['integration_id']):
                    raise BrokerError('invalid_change', 400)
            elif kwargs:
                raise BrokerError('invalid_change', 400)

    def close(self):
        policy = getattr(self, 'task_manager_policy', None)
        if policy is not None:
            policy.close()
            self.task_manager_policy = None
        for broker in self.brokers.values():
            broker.db.close()
            broker.configuration_store.db.close()
        self.brokers.clear()
        self.inventories.clear()


def main():
    from backend.broker import serve
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--bindings', required=True)
    parser.add_argument('--data-directory', required=True)
    parser.add_argument('--socket', required=True)
    parser.add_argument('--peer-uid', type=int, default=999)
    parser.add_argument('--agent-bindings', default=os.environ.get('DOERS_AGENT_BINDINGS_FILE', ''))
    args = parser.parse_args()
    if args.peer_uid < 0:
        parser.error('--peer-uid must be nonnegative')
    os.umask(0o077)
    socket = private_path(args.socket)
    if socket.exists() and not socket.is_socket():
        raise ValueError('Configuration service socket path occupied')
    entries = load_bindings(args.bindings)
    if any(entry.get(field) == str(socket) for entry in entries
           for field in ('legacy_socket', 'whatsapp_status_socket', 'whatsapp_pairing_socket')):
        raise ValueError('Configuration service cannot forward to itself')
    broker = IntegrationConfigurationService(entries, args.data_directory,
                                             agent_bindings_file=args.agent_bindings)
    try:
        serve(broker, str(socket), args.peer_uid)
    finally:
        broker.close()


if __name__ == '__main__':
    main()
