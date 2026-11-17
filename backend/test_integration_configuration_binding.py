"""Dedicated configuration bindings; temporary paths and deterministic HTTP only."""
import socket
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.operations import BrokerError
from backend.platform import HermesBindings
from backend import test_platform as fixtures
from backend.tenant_integrations import unconfigured


class ConfigurationBindingTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='ic-', dir='/tmp')
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def entry(self, org=fixtures.ORG_A, agent=fixtures.AGENT_A, **fields):
        return dict(organization_id=org, agent_id=agent,
                    broker_socket=str(self.root / org[0] / 'control.sock'), **fields)

    def test_configuration_socket_preserves_legacy_integration_and_whatsapp_access(self):
        legacy = self.root / 'legacy' / 'broker.sock'
        dedicated = self.root / 'config' / 'broker.sock'
        for path in (legacy, dedicated):
            path.parent.mkdir()
            stream = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.addCleanup(stream.close)
            stream.bind(str(path))
        bindings = HermesBindings(entries=[self.entry(integration_socket=str(legacy),
            integration_configuration_socket=str(dedicated))])
        self.assertTrue(bindings.valid)
        self.assertEqual(bindings.integration_client(fixtures.ORG_A, fixtures.AGENT_A).socket_path, str(legacy))
        self.assertEqual(bindings.integration_configuration_client(fixtures.ORG_A, fixtures.AGENT_A).socket_path,
                         str(dedicated))
        self.assertEqual(bindings.whatsapp_access_client(fixtures.ORG_A, fixtures.AGENT_A).socket_path,
                         str(legacy.parent / 'access.sock'))

    def test_configuration_only_binding_is_valid_and_has_no_legacy_or_access_client(self):
        bindings = HermesBindings(entries=[self.entry(
            integration_configuration_socket=str(self.root / 'configuration.sock'))])
        self.assertTrue(bindings.valid)
        self.assertTrue(bindings.has(fixtures.ORG_A, fixtures.AGENT_A))
        self.assertIsNotNone(bindings.integration_configuration_client(fixtures.ORG_A, fixtures.AGENT_A))
        self.assertIsNone(bindings.integration_client(fixtures.ORG_A, fixtures.AGENT_A))
        self.assertIsNone(bindings.whatsapp_access_client(fixtures.ORG_A, fixtures.AGENT_A))
        for org, agent in ((fixtures.ORG_B, fixtures.AGENT_A), (fixtures.ORG_A, fixtures.AGENT_B)):
            self.assertIsNone(bindings.integration_configuration_client(org, agent))

    def test_configuration_paths_reject_relative_and_parent_traversal(self):
        for path in ('relative.sock', str(self.root / '..' / 'configuration.sock')):
            with self.subTest(path=path):
                bindings = HermesBindings(entries=[self.entry(integration_configuration_socket=path)])
                self.assertFalse(bindings.valid)
                self.assertIsNone(bindings.integration_configuration_client(fixtures.ORG_A, fixtures.AGENT_A))

    def test_cross_tenant_socket_aliases_fail_closed_across_service_fields(self):
        shared = self.root / 'shared.sock'
        alias = self.root / 'alias.sock'
        alias.symlink_to(shared)
        for field in ('integration_configuration_socket', 'integration_socket', 'office_socket'):
            with self.subTest(field=field):
                bindings = HermesBindings(entries=[self.entry(integration_configuration_socket=str(shared)),
                    self.entry(fixtures.ORG_B, fixtures.AGENT_B, **{field: str(alias)})])
                self.assertFalse(bindings.valid)
                self.assertIsNone(bindings.integration_configuration_client(fixtures.ORG_A, fixtures.AGENT_A))
                self.assertIsNone(bindings.integration_client(fixtures.ORG_B, fixtures.AGENT_B))


class Client:
    def __init__(self):
        self.calls = []
        self.scope_override = {}
        self.error = None

    def request(self, operation, org, agent, **kwargs):
        self.calls.append((operation, org, agent, kwargs))
        if self.error:
            raise self.error
        scope = dict(organization_id=org, agent_id=agent, profile_id=kwargs['profile_id'])
        scope.update(self.scope_override)
        if operation.startswith('integration_configuration'):
            return dict(scope, configurations=[], available=True)
        if operation.startswith('integration_runtime'):
            return dict(scope, connections=[], runtime_available=False)
        value = dict(unconfigured(tuple(scope.values())), configuration_setup={'available': True},
                     runtime_setup={'available': False})
        if operation == 'integration_catalog':
            value.update(items=[], next_cursor=None)
        return value


class ConfigurationRouteBindingTests(unittest.TestCase):
    def setUp(self):
        self.base = fixtures.PlatformTests()
        self.base.setUp()
        self.addCleanup(self.base.tearDown)
        self.dedicated, self.legacy = Client(), Client()
        self.lookups = []
        self.selected_scope = (fixtures.ORG_A, fixtures.AGENT_A)
        self.dedicated_available = True
        fixture = self

        class LegacyBindings:
            def integration_client(self, org, agent):
                fixture.lookups.append(('legacy', org, agent))
                return fixture.legacy if (org, agent) == fixture.selected_scope else None

        class DedicatedBindings(LegacyBindings):
            def integration_configuration_client(self, org, agent):
                fixture.lookups.append(('configuration', org, agent))
                return fixture.dedicated if fixture.dedicated_available and (org, agent) == fixture.selected_scope else None

        self.LegacyBindings = LegacyBindings
        self.bindings = DedicatedBindings()
        self.path = '/api/agents/' + fixtures.AGENT_A + '/integrations'
        self.query = '?organization_id=' + fixtures.ORG_A + '&profile_id=sales'

    def client(self, bindings=None):
        client = TestClient(create_app(settings=self.base.settings, gateway=self.base.gateway,
            bindings=bindings or self.bindings), base_url='http://127.0.0.1:4187')
        self.addCleanup(client.close)
        return client

    def reads(self, client, expected=200):
        for suffix in ('', '/catalog', '/configurations', '/runtime'):
            response = client.get(self.path + suffix + self.query, headers=self.base.headers())
            self.assertEqual(response.status_code, expected, (suffix, response.text))
            if expected == 200:
                for key, value in (('organization_id', fixtures.ORG_A), ('agent_id', fixtures.AGENT_A),
                                   ('profile_id', 'sales')):
                    self.assertEqual(response.json()[key], value)

    def test_all_route_groups_prefer_dedicated_client_and_preserve_authenticated_scope(self):
        self.reads(self.client())
        self.assertEqual(len(self.dedicated.calls), 4)
        self.assertEqual(self.legacy.calls, [])
        self.assertTrue(all(kind == 'configuration' for kind, *_ in self.lookups))
        for _, org, agent, kwargs in self.dedicated.calls:
            self.assertEqual((org, agent, kwargs['profile_id'], kwargs['actor_id']),
                             (fixtures.ORG_A, fixtures.AGENT_A, 'sales', fixtures.USER_A))

    def test_old_registry_without_dedicated_method_uses_legacy_client(self):
        self.reads(self.client(self.LegacyBindings()))
        self.assertEqual(len(self.legacy.calls), 4)
        self.assertEqual(self.dedicated.calls, [])

    def test_absent_dedicated_binding_falls_back_only_within_same_scope(self):
        self.dedicated_available = False
        self.reads(self.client())
        self.assertEqual(len(self.legacy.calls), 4)
        self.assertTrue(all((org, agent) == self.selected_scope for _, org, agent in self.lookups))

    def test_missing_scoped_binding_never_uses_another_org_or_agent(self):
        for scope in ((fixtures.ORG_B, fixtures.AGENT_A), (fixtures.ORG_A, fixtures.AGENT_B)):
            with self.subTest(scope=scope):
                self.selected_scope = scope
                self.reads(self.client())
        self.assertEqual(self.dedicated.calls, [])
        self.assertEqual(self.legacy.calls, [])
        self.assertTrue(all((org, agent) == (fixtures.ORG_A, fixtures.AGENT_A) for _, org, agent in self.lookups))

    def test_dedicated_response_scope_mismatch_never_retries_legacy(self):
        client = self.client()
        for key, value in (('organization_id', fixtures.ORG_B), ('agent_id', fixtures.AGENT_B),
                           ('profile_id', 'default')):
            with self.subTest(key=key):
                self.dedicated.scope_override = {key: value}
                self.reads(client, 503)
        self.assertEqual(self.legacy.calls, [])
        self.assertTrue(all(kind == 'configuration' for kind, *_ in self.lookups))

    def test_dedicated_service_error_never_retries_legacy(self):
        self.dedicated.error = BrokerError('integration_runtime_unavailable', 503)
        self.reads(self.client(), 503)
        self.assertEqual(self.legacy.calls, [])
        self.assertTrue(all(kind == 'configuration' for kind, *_ in self.lookups))

    def test_unauthorized_org_or_agent_never_reaches_either_binding(self):
        client = self.client()
        for org, agent in ((fixtures.ORG_B, fixtures.AGENT_A), (fixtures.ORG_A, fixtures.AGENT_B)):
            response = client.get('/api/agents/' + agent + '/integrations?organization_id=' + org +
                '&profile_id=sales', headers=self.base.headers())
            self.assertIn(response.status_code, (403, 404))
        self.assertEqual(self.lookups, [])


if __name__ == '__main__':
    unittest.main()
