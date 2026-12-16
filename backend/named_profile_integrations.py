"""Named-profile integration routing for existing single-binding services."""
import hashlib
import os
import re
from backend.operations import BrokerError, OperationClient

READS = {'integration_read_tools', 'integration_read_execute'}
HOSTED = {'integration_status', 'integration_catalog', 'composio_connect', 'composio_disconnect'}


def checked_result(response, scope):
    fields = ('organization_id', 'agent_id', 'profile_id')
    if (not isinstance(response, dict) or tuple(response.get(k) for k in fields) != scope
            or not isinstance(response.get('result'), dict)):
        raise BrokerError('integration_response_invalid', 503)
    return response['result']


def require_profile(scope):
    org, parent, profile = scope
    socket = os.environ.get('DOERS_INTEGRATION_REGISTRY_SOCKET')
    if not socket:
        raise BrokerError('profile_unsupported', 409)
    if not isinstance(profile, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', profile):
        raise BrokerError('not_found', 404)
    data = OperationClient(socket).request('profiles_integration_registry', org, parent)
    profiles = data.get('profiles') if isinstance(data, dict) else None
    if (not isinstance(profiles, list) or not 1 <= len(profiles) <= 32
            or (data.get('organization_id'), data.get('agent_id')) != (org, parent)
            or any(not isinstance(p, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', p) for p in profiles)
            or len(set(profiles)) != len(profiles)):
        raise BrokerError('profile_unavailable', 503)
    if profile not in profiles:
        raise BrokerError('not_found', 404)


class _RegistrySource:
    """Expose the native admin registry as a trusted ProfileInventory source."""
    def __init__(self, socket):
        self.socket = socket

    def request(self, operation, org, parent):
        if operation != 'profiles_provider_registry':
            raise BrokerError('invalid_change', 400)
        data = OperationClient(self.socket).request('profiles_integration_registry', org, parent)
        if not isinstance(data, dict) or (data.get('organization_id'), data.get('agent_id')) != (org, parent):
            raise BrokerError('profile_unavailable', 503)
        return {'profiles': data.get('profiles')}


def registry_source():
    socket = os.environ.get('DOERS_INTEGRATION_REGISTRY_SOCKET')
    return _RegistrySource(socket) if socket else None


def named_settings(service, operation, identity, profile, actor, key, kwargs):
    from backend.integration_configuration_service import CONFIGURATION_OPERATIONS, DisabledBridge, private_database, private_directory
    from backend.integration_configurations import FileCredentialVault, IntegrationConfigurationStore
    from backend.tenant_integration_broker import IntegrationBroker
    scope = (*identity, profile)
    require_profile(scope)
    binding = dict(zip(('organization_id', 'agent_id', 'profile_id'), scope))
    if operation in CONFIGURATION_OPERATIONS:
        if scope not in service.brokers:
            directory = private_directory(service.data_directory / hashlib.sha256(':'.join(scope).encode()).hexdigest())
            store = IntegrationConfigurationStore(private_database(directory / 'configurations.sqlite'),
                                                 scope, FileCredentialVault(directory / 'vault'))
            try:
                service.brokers[scope] = IntegrationBroker(binding, private_database(directory / 'commands.sqlite'),
                                                          DisabledBridge(), configuration_store=store)
            except Exception:
                store.db.close()
                raise
        return service.brokers[scope].request(operation, *scope, actor, key, **kwargs)
    if operation not in HOSTED | READS:
        raise BrokerError('profile_unsupported', 409)
    client = service.legacy_clients.get(identity)
    if client is None:
        raise BrokerError('integration_not_configured', 503)
    if operation in HOSTED:
        service._validate_legacy(operation, key, kwargs)
    response = client.request(operation, *identity, profile_id=profile, actor_id=actor, idempotency_key=key, **kwargs)
    if operation in READS:
        # O broker hospedado do piloto devolve a leitura sem envelope; o envelope antigo continua verificado.
        return checked_result(response, scope) if isinstance(response, dict) and 'result' in response else response
    if not isinstance(response, dict) or any(response.get(k) != v for k, v in binding.items()):
        raise BrokerError('integration_response_invalid', 503)
    if operation != 'integration_catalog':
        response = dict(response, configuration_setup={'available': True}, runtime_setup={'available': False})
    return response
