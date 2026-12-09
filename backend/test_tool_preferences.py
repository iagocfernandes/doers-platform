import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.platform import HermesBindings, Settings, SupabaseGateway
from backend.test_platform import AGENT_A, ORG_A, ORG_B, USER_A
from backend.tool_preferences import tasks_provider_for_turn
from backend.tool_providers.base import ProviderContext, ProviderNotConnected, ProviderUnavailable, ToolPreference
from backend.tool_providers.registry import ProviderRegistry
from backend.test_tool_preferences_fixture import OrganizationToolsFixture


class ToolPreferencesApiTests(unittest.TestCase):
    def setUp(self):
        self.role = 'owner'
        self.roles = {ORG_A: self.role}
        self.store = OrganizationToolsFixture()
        self.rpc_calls = []
        settings = Settings(mode='supabase', supabase_url='https://auth.example.test', supabase_key='sb_publishable_fixture_key')
        self.gateway = SupabaseGateway(settings, transport=httpx.MockTransport(self.upstream))
        operations = Mock()
        operations.request.return_value = {'profiles': [{'id': 'default'}, {'id': 'comercial'}]}
        self.operations = operations
        self.client = TestClient(create_app(settings=settings, gateway=self.gateway, bindings=HermesBindings(entries=[]),
                                            operations=operations), base_url='http://127.0.0.1:4187')
        self.addCleanup(self.client.close)
        self.headers = {'X-Doers-Client': 'panel', 'Authorization': 'Bearer fixture', 'Origin': 'http://127.0.0.1:4187'}

    def upstream(self, request):
        self.assertEqual(request.headers['authorization'], 'Bearer fixture')
        path = request.url.path
        if path == '/auth/v1/user':
            return httpx.Response(200, json={'id': USER_A})
        if path == '/rest/v1/memberships':
            self.assertEqual(request.url.params['status'], 'eq.active')
            return httpx.Response(200, json=[{'organization_id': org, 'role': role} for org, role in self.roles.items()
                                            if request.url.params['organization_id'] == 'eq.' + org])
        if path == '/rest/v1/agents':
            return httpx.Response(200, json=[{'id': AGENT_A, 'organization_id': ORG_A, 'status': 'active'}])
        if path == '/rest/v1/rpc/set_organization_tool_preference':
            self.rpc_calls.append(request)
        return self.store.upstream(request, USER_A, self.roles)

    def read(self, organization=ORG_A):
        return self.client.get('/api/organization/tool-preferences', params={'organization_id': organization}, headers=self.headers)

    def write(self, provider='notion', revision=None, key=None, kind='tasks', headers=None, **extra):
        data = {'provider': provider, 'expected_updated_at': revision, 'idempotency_key': key or str(uuid4()), **extra}
        return self.client.put('/api/organization/tool-preferences/' + kind, params={'organization_id': ORG_A},
                               headers=self.headers if headers is None else headers, json=data)

    def test_defaults_pending_external_and_switch_back(self):
        result = self.read().json()
        self.assertEqual(result['role'], 'owner')
        self.assertEqual([(p['kind'], p['provider'], p['updated_at']) for p in result['preferences']],
                         [('tasks', 'doers', None), ('communication', 'doers', None)])
        saved = self.write().json()['preference']
        self.assertEqual(saved['connection_state'], 'pending')
        self.assertIsNone(saved['verified_at'])
        self.assertIsNone(saved['connection_ref'])
        self.assertEqual(self.read().json()['preferences'][0], saved)
        self.assertEqual(tasks_provider_for_turn(self.gateway, 'fixture', ORG_A), 'notion')
        reset = self.write('doers', saved['updated_at']).json()['preference']
        self.assertEqual(reset['connection_state'], 'native')
        self.assertNotEqual(reset['updated_at'], saved['updated_at'])

    def test_members_can_read_and_only_owner_can_write(self):
        for role in ('operator', 'viewer'):
            with self.subTest(role=role):
                self.roles[ORG_A] = role
                self.assertEqual(self.read().json()['role'], role)
                self.assertEqual(self.write().status_code, 403)
        self.assertFalse(self.rpc_calls)
        self.assertEqual(self.read(ORG_B).status_code, 404)
        self.roles.clear()
        self.assertEqual(self.read().status_code, 404)

    def test_optimistic_concurrency_distinguishes_exact_and_conflicting_retries(self):
        key = str(uuid4())
        original = self.write(key=key)
        self.assertEqual(original.status_code, 200)
        self.assertEqual(self.write(key=key).json(), original.json())
        self.assertEqual(self.write('clickup', key=key).status_code, 409)
        self.assertEqual(self.write('clickup').status_code, 409)
        revision = original.json()['preference']['updated_at']
        self.assertEqual(self.write('clickup', revision).status_code, 200)
        self.assertEqual(self.write(key=key).json(), original.json())
        self.assertEqual(self.read().json()['preferences'][0]['provider'], 'clickup')

    def test_disallows_client_authorship_proof_secrets_or_cross_origin(self):
        for provider, extra in (('slack', {}), ('notion', {'config': {'token': 'fixture'}}),
                                ('notion', {'verified_at': '2026-12-09T00:00:00Z'}), ('notion', {'updated_by': USER_A})):
            self.assertEqual(self.write(provider, **extra).status_code, 400)
        self.assertEqual(self.write(headers=self.headers | {'Origin': 'https://other.example.test'}).status_code, 403)
        self.assertFalse(self.rpc_calls)

    def test_profiles_are_explicit_checked_and_never_fall_back(self):
        self.write('slack', kind='communication')
        path = f'/api/agents/{AGENT_A}/tool-preferences'
        params = {'organization_id': ORG_A}
        self.assertEqual(self.client.get(path, params=params, headers=self.headers).status_code, 422)
        self.assertEqual(self.client.get(path, params=params | {'profile_id': 'unknown'}, headers=self.headers).status_code, 404)
        result = self.client.get(path, params=params | {'profile_id': 'comercial'}, headers=self.headers).json()
        self.assertEqual((result['organization_id'], result['agent_id'], result['profile_id']), (ORG_A, AGENT_A, 'comercial'))
        self.assertEqual(result['preferences'][1]['provider'], 'slack')
        self.assertNotIn('config', result['preferences'][1])
        self.operations.request.assert_called_with('profiles_list', ORG_A, AGENT_A)
        self.assertEqual(self.client.get(path, params={'organization_id': ORG_B, 'profile_id': 'comercial'},
                                         headers=self.headers).status_code, 404)

    def test_preference_outage_does_not_imply_native(self):
        with patch.object(self.gateway, 'rows', return_value=[{'kind': 'tasks', 'provider': 'notion'}]):
            self.assertEqual(tasks_provider_for_turn(self.gateway, 'fixture', ORG_A), 'unavailable')


class ToolProviderRegistryTests(unittest.TestCase):
    def test_explicit_profile_and_pending_or_cross_tenant_preferences(self):
        with self.assertRaises(ValueError):
            ProviderContext(ORG_A, USER_A, 'operator', AGENT_A)
        context = ProviderContext(ORG_A, USER_A, 'operator', AGENT_A, 'comercial')
        native = Mock(provider_id='doers')
        registry = ProviderRegistry({('tasks', 'doers'): native})
        self.assertIs(registry.resolve(context, ToolPreference(ORG_A, 'tasks')), native)
        with self.assertRaises(ProviderNotConnected):
            registry.resolve(context, ToolPreference(ORG_A, 'tasks', 'notion', connection_ref='fixture'))
        with self.assertRaises(ProviderNotConnected):
            registry.resolve(context, ToolPreference(ORG_A, 'communication', 'slack'))
        with self.assertRaises(ProviderUnavailable):
            registry.resolve(context, ToolPreference(ORG_B, 'tasks'))
        with self.assertRaises(ProviderUnavailable):
            registry.resolve(context, ToolPreference(ORG_A, 'tasks', 'notion', connection_ref='fixture',
                                                     verified_at='2026-12-09T00:00:00Z'))
        self.assertFalse(native.mock_calls)
