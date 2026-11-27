"""Loopback-only ClickUp destination fixture; it never contacts ClickUp or Hermes.

Run after the ClickUp destination routes are available:
  /Users/iagoamorim/Projects/doers/30_operations/doers-frente-c-integracoes/.venv/bin/python \\
    scripts/serve-clickup-destination-fixture.py

Open http://127.0.0.1:4202 and sign in with operator@example.test / Fixture-Only-123.
Every account, list, selection and revocation below lives only in this process.
"""
import importlib.util
from pathlib import Path
from uuid import UUID, uuid4


spec = importlib.util.spec_from_file_location(
    'tenant_fixture', Path(__file__).with_name('serve-tenant-fixture.py'))
tenant = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tenant)


tenant.fixture.PORT = 4202

SNAPSHOT = 'clickup_destination_configuration'
LISTS = 'clickup_destination_lists'
VALIDATE = 'clickup_destination_validate'
SAVE = 'clickup_destination_save'
REVOKE = 'clickup_destination_revoke'
DESTINATION_OPERATIONS = frozenset((SNAPSHOT, LISTS, VALIDATE, SAVE, REVOKE))
ACCOUNT_REF = 'a' * 64
LIST = {'list_id': '123', 'name': 'Operações', 'workspace_id': '1',
        'workspace_name': 'Equipe', 'origin': 'owner'}


def _key(value):
    if not isinstance(value, str):
        raise tenant.BrokerError('invalid_change', 400)
    try:
        return str(UUID(value))
    except ValueError:
        raise tenant.BrokerError('invalid_change', 400) from None


class ClickUpDestinationBroker:
    """Small in-memory contract double for the owner destination panel only."""
    def __init__(self, organization_id, agent_id, fallback):
        self.scope = (organization_id, agent_id)
        self.fallback = fallback
        self.destinations = {}
        self.receipts = {}
        self.validations = {}

    def _scope(self, organization_id, agent_id, kwargs):
        if (organization_id, agent_id) != self.scope:
            raise tenant.BrokerError('not_found', 404)
        profile = kwargs.get('profile_id', 'default')
        if not isinstance(profile, str) or not profile:
            raise tenant.BrokerError('invalid_change', 400)
        return organization_id, agent_id, profile

    @staticmethod
    def _snapshot(scope, record):
        destination = record.get('destination')
        selected = destination is not None
        return {
            'organization_id': scope[0], 'agent_id': scope[1], 'profile_id': scope[2],
            'integration_id': 'clickup',
            'account': {'state': 'connected', 'ref': ACCOUNT_REF},
            'available': True, 'read_only': False,
            'destination': dict(destination) if selected else None,
            'revision': record['revision'], 'origin': record['origin'],
            'state': 'selected' if selected else record['state'],
            'operations': (['clickup_create_task', 'clickup_update_task'] if selected else []),
        }

    def _record(self, scope):
        return self.destinations.setdefault(scope, {
            'destination': None, 'revision': 0, 'origin': 'none', 'state': 'unselected',
        })

    def request(self, operation, organization_id, agent_id, **kwargs):
        if operation not in DESTINATION_OPERATIONS:
            # Keep the ordinary tenant fixture behaviour for all non-destination
            # panel reads and mutations.  Mark ClickUp connected only in memory.
            profile = kwargs.get('profile_id', 'default')
            # Let the tenant fixture seed its full catalog first.  A bare state
            # dict omits its normal integration rows and makes the public
            # projection reject the initial panel snapshot.
            if profile not in self.fallback.states:
                self.fallback.request('integration_status', organization_id, agent_id, **kwargs)
            state = self.fallback.states[profile]
            state['clickup'] = 'connected'
            result = self.fallback.request(operation, organization_id, agent_id, **kwargs)
            if operation == 'integration_status':
                for row in result['integrations']:
                    if row['id'] == 'clickup':
                        row.update(catalog_verified=True, name='ClickUp', kind='composio',
                                   description='Conta ClickUp fictícia para validar o destino de tarefas.',
                                   auth_schemes=['OAUTH2'], managed_auth_schemes=['OAUTH2'])
            return result

        scope = self._scope(organization_id, agent_id, kwargs)
        record = self._record(scope)
        if operation == SNAPSHOT:
            return self._snapshot(scope, record)
        if operation == LISTS:
            return {'organization_id': scope[0], 'agent_id': scope[1], 'profile_id': scope[2],
                    'integration_id': 'clickup', 'account': {'state': 'connected', 'ref': ACCOUNT_REF},
                    'available': True, 'read_only': False, 'lists': [dict(LIST)], 'truncated': False}

        actor = kwargs.get('actor_id')
        if not isinstance(actor, str) or not actor:
            raise tenant.BrokerError('integration_access_denied', 403)
        revision = kwargs.get('expected_revision')
        key = _key(kwargs.get('idempotency_key'))
        receipt_key = (scope, actor, key)
        if receipt_key in self.receipts:
            return self.receipts[receipt_key]
        if revision != record['revision']:
            raise tenant.BrokerError('revision_conflict', 409)

        if operation == VALIDATE:
            if kwargs.get('list_id') != LIST['list_id']:
                raise tenant.BrokerError('clickup_destination_mismatch', 409)
            validation_id = str(uuid4())
            self.validations[(scope, actor, validation_id)] = (revision, key)
            return {'validation_id': validation_id}
        if operation == SAVE:
            if kwargs.get('list_id') != LIST['list_id']:
                raise tenant.BrokerError('clickup_destination_mismatch', 409)
            validation_id = kwargs.get('validation_id')
            if validation_id is not None:
                try:
                    validation_id = str(UUID(validation_id))
                except (TypeError, ValueError):
                    raise tenant.BrokerError('invalid_change', 400) from None
                if self.validations.pop((scope, actor, validation_id), None) != (revision, key):
                    raise tenant.BrokerError('integration_access_denied', 403)
            record.update(destination=dict(LIST), revision=revision + 1, origin='owner', state='selected')
        elif operation == REVOKE:
            record.update(destination=None, revision=revision + 1, origin='revoked', state='revoked')
        else:
            raise tenant.BrokerError('invalid_change', 400)
        result = self._snapshot(scope, record)
        self.receipts[receipt_key] = result
        return result


class FixtureBindings(tenant.FixtureBindings):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for entry in kwargs.get('entries', []):
            scope = entry['organization_id'], entry['agent_id']
            self._integration_configurations[scope] = ClickUpDestinationBroker(
                *scope, self._integrations[scope])


tenant.fixture.HermesBindings = FixtureBindings


if __name__ == '__main__':
    print('Fixture ClickUp fictícia em http://127.0.0.1:4202; sem rede externa ou contas reais.', flush=True)
    tenant.fixture.main()
