"""Named-profile integration routing for existing single-binding services."""
import hashlib
import os
import re
from backend.operations import BrokerError, OperationClient

READS = {'integration_read_tools', 'integration_read_execute'}
HOSTED = {'integration_status', 'integration_catalog', 'composio_connect', 'composio_disconnect'}


def require_profile(scope):
    org, parent, profile = scope
    socket = os.environ.get('DOERS_INTEGRATION_REGISTRY_SOCKET')
    if not socket:
        raise BrokerError('profile_unsupported', 409)
    if not isinstance(profile, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', profile):
        raise BrokerError('not_found', 404)
    data = OperationClient(socket).request('profiles_integration_registry', org, parent)
    if (not isinstance(data, dict) or (data.get('organization_id'), data.get('agent_id')) != (org, parent)
            or not isinstance(data.get('profiles'), list) or len(data['profiles']) > 32):
        raise BrokerError('profile_unavailable', 503)
    if profile not in data['profiles']:
        raise BrokerError('not_found', 404)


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
    if not isinstance(response, dict) or any(response.get(k) != v for k, v in binding.items()):
        raise BrokerError('integration_response_invalid', 503)
    if operation in READS:
        result = response.get('result')
        if not isinstance(result, dict):
            raise BrokerError('integration_response_invalid', 503)
        return result
    if operation != 'integration_catalog':
        response = dict(response, configuration_setup={'available': True}, runtime_setup={'available': False})
    return response
