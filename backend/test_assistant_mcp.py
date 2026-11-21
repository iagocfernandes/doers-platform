"""Real HTTP transport plus private profile command semantics, without network."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.agent_profiles import AgentProfiles
from backend.assistant_mcp import register_assistant_mcp_routes
from backend.operations import BrokerError
from backend.platform import failure
from backend.test_agent_profiles import ACTOR, FakeNative, SEEDS
from backend.test_platform import ORG_A, ORG_B, AGENT_A, AGENT_B
from backend.test_whatsapp_access_routes import snapshot as whatsapp_snapshot


class AssistantMCPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.native = FakeNative()
        self.manager = AgentProfiles(Path(self.temp.name), ':memory:', SEEDS, native=self.native)
        self.addCleanup(self.manager.db.close)
        self.grant = {'grant_id': str(uuid4()), 'user_id': ACTOR, 'organization_id': ORG_A,
                      'profiles': [{'agent_id': AGENT_A, 'profile_id': 'engineer'}],
                      'scopes': ['agents:read', 'agents:write'], 'client_id': 'client'}
        self.role = 'owner'
        self.agents = [{'id': AGENT_A, 'organization_id': ORG_A, 'status': 'active'},
                       {'id': AGENT_B, 'organization_id': ORG_B, 'status': 'active'}]
        self.revoked = False
        self.membership_revoked = False
        self.calls, self.directory_calls, self.wa_calls = [], [], []
        self.recorded_uses = []
        self.error = None
        self.wa = whatsapp_snapshot()
        self.wa['profile_id'] = 'engineer'
        self.routines = {'routines': [{'id': 'daily', 'name': 'Daily', 'revision': 'a' * 64,
            'enabled': True, 'state': 'scheduled', 'schedule': {'kind': 'cron', 'expression': '0 9 * * *',
            'timezone': 'America/Sao_Paulo', 'display': 'Daily'}, 'capabilities': {'edit': True, 'toggle': True},
            'command': 'SECRET_SHELL', 'prompt': 'SECRET_PROMPT'}], 'secret': 'SECRET_CONFIG'}
        test = self
        class Store:
            public_origin = 'https://doers.example'
            resource = public_origin + '/mcp'
            def record_use(self, grant_id):
                test.recorded_uses.append(grant_id)
            def validate_access(self, token):
                if token != 'valid-token' or test.revoked:
                    raise ValueError('SECRET_TOKEN_ERROR')
                return copy.deepcopy(test.grant)
        def directory(grant):
            self.directory_calls.append(copy.deepcopy(grant))
            if self.membership_revoked:
                raise failure(403, 'access_revoked', 'SECRET_MEMBERSHIP')
            return self.role, copy.deepcopy(self.agents)
        def invoke(operation, org, parent, **kwargs):
            self.calls.append((operation, org, parent, copy.deepcopy(kwargs)))
            self.assertEqual((org, parent), (ORG_A, AGENT_A))
            if self.error:
                raise BrokerError(self.error, 503)
            if operation == 'profiles_list':
                data = self.manager.list()
                data['secret'] = 'SECRET_CONFIG'
                for row in data['profiles']:
                    row['api_key'] = 'SECRET_KEY'
                return data
            if operation == 'profiles_patch':
                return self.manager.patch(kwargs['profile_id'], kwargs['body'], kwargs['actor_id'])
            if operation in ('snapshot', 'mutate'):
                return copy.deepcopy(self.routines)
            raise AssertionError(operation)
        def wa_invoke(operation, org, parent, **kwargs):
            self.wa_calls.append((operation, org, parent, copy.deepcopy(kwargs)))
            return copy.deepcopy(self.wa)
        app = FastAPI()
        self.service = register_assistant_mcp_routes(app, store=Store(), resolve_directory=directory,
                                                    invoke=invoke, whatsapp_invoke=wa_invoke)
        self.client = TestClient(app, base_url='https://doers.example')
        self.addCleanup(self.client.close)
        self.headers = {'Authorization': 'Bearer valid-token', 'Accept': 'application/json, text/event-stream'}
        self.url = f'/assistant/v1/agents/{AGENT_A}/profiles/engineer'

    def rpc(self, method, params=None, **options):
        return self.client.post('/mcp', headers=options.pop('headers', self.headers),
                                json={'jsonrpc': '2.0', 'id': 1, 'method': method, 'params': params or {}}, **options)

    def call(self, name, arguments=None):
        return self.rpc('tools/call', {'name': name, 'arguments': arguments or {}})

    def changes(self, **values):
        return {'revision': self.manager.get('engineer')['revision'], 'idempotency_key': str(uuid4()), **values}

    def test_streamable_initialize_version_and_notification(self):
        result = self.rpc('initialize', {'protocolVersion': '2025-11-25', 'capabilities': {}, 'clientInfo': {'name': 'fixture', 'version': '1'}})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()['result']['protocolVersion'], '2025-11-25')
        self.assertIn('tools', result.json()['result']['capabilities'])
        self.assertEqual(result.headers['cache-control'], 'no-store')
        self.assertNotIn('mcp-session-id', result.headers)
        result = self.client.post('/mcp', headers=self.headers, json={'jsonrpc': '2.0', 'method': 'notifications/initialized'})
        self.assertEqual((result.status_code, result.content), (202, b''))
        self.assertEqual(self.rpc('ping').json()['result'], {})
        for method in ('get', 'delete'):
            self.assertEqual(getattr(self.client, method)('/mcp', headers=self.headers).status_code, 405)

    def test_usage_only_after_authorized_success(self):
        self.membership_revoked = True
        self.assertEqual(self.rpc('initialize').status_code, 403)
        self.assertEqual(self.recorded_uses, [])
        self.membership_revoked = False
        self.call('missing_tool')
        self.assertEqual(self.recorded_uses, [])
        self.rpc('initialize')
        self.assertEqual(self.recorded_uses, [self.grant['grant_id']])
        self.recorded_uses.clear()
        self.revoked = True
        self.client.get(self.url, headers=self.headers)
        self.assertEqual(self.recorded_uses, [])
        self.revoked = False
        self.client.get(self.url, headers=self.headers)
        self.assertEqual(self.recorded_uses, [self.grant['grant_id']])

    def test_http_auth_origin_accept_and_version(self):
        response = self.rpc('initialize', headers={'Accept': self.headers['Accept']})
        self.assertEqual(response.status_code, 401)
        self.assertIn('/.well-known/oauth-protected-resource', response.headers['www-authenticate'])
        self.assertEqual(self.rpc('ping', headers=self.headers | {'Origin': 'https://evil.example'}).status_code, 403)
        self.assertEqual(self.rpc('ping', headers=self.headers | {'MCP-Protocol-Version': 'future'}).status_code, 400)
        self.assertEqual(self.rpc('ping', headers=self.headers | {'Accept': 'application/json'}).status_code, 406)
        self.assertEqual(self.rpc('ping', headers=self.headers | {'Origin': 'https://doers.example'}).status_code, 200)

    def test_invalid_requests_unknown_tools_and_body_limit(self):
        for value in ([], {}, {'jsonrpc': '2.0', 'id': True, 'method': 'ping'}):
            result = self.client.post('/mcp', headers=self.headers, json=value)
            self.assertEqual(result.json()['error']['code'], -32600)
        self.assertEqual(self.rpc('shell').json()['error']['code'], -32601)
        self.assertEqual(self.call('shell').json()['error']['code'], -32602)
        self.assertEqual(self.call('doers_list_agents', {'organization_id': ORG_B}).json()['error']['code'], -32602)
        self.assertEqual(self.client.patch(self.url, headers=self.headers, json={'soul': 'x' * 33000}).status_code, 413)

    def test_list_and_read_only_selected_profile_no_secrets(self):
        result = self.call('doers_list_agents').json()['result']
        self.assertFalse(result['isError'])
        agents = result['structuredContent']['agents']
        self.assertEqual([(p['agent_id'], p['profile_id']) for p in agents], [(AGENT_A, 'engineer')])
        self.assertNotIn('soul', agents[0])
        response = self.client.get(self.url, headers=self.headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['soul'], 'SOUL engineer')
        self.assertNotIn('SECRET', response.text)
        self.assertNotIn('integration_catalog', response.text)

    def test_all_mode_revalidates_roster_and_cross_org_rows(self):
        self.grant['profiles'] = None
        result = self.client.get('/assistant/v1/agents', headers=self.headers)
        self.assertEqual({p['profile_id'] for p in result.json()['agents']}, {'default', 'engineer'})
        self.manager.db.execute("DELETE FROM agent_profile_records WHERE id='engineer'")
        self.assertEqual(self.client.get(self.url, headers=self.headers).status_code, 404)
        self.assertTrue(all(call[2] == AGENT_A for call in self.calls))

    def test_wrong_parent_profile_and_traversal_never_fallback(self):
        for url in (self.url.replace(AGENT_A, AGENT_B), self.url.replace('engineer', 'default'), self.url.replace('engineer', 'absent')):
            before = len(self.calls)
            self.assertEqual(self.client.get(url, headers=self.headers).status_code, 404)
            self.assertEqual(len(self.calls), before)
        response = self.call('doers_read_agent', {'agent_id': AGENT_A, 'profile_id': '../default'})
        self.assertTrue(response.json()['result']['isError'])

    def test_revocation_and_current_membership_checked_every_http_call(self):
        self.assertEqual(self.rpc('ping').status_code, 200)
        self.assertEqual(self.client.get(self.url, headers=self.headers).status_code, 200)
        self.assertEqual(len(self.directory_calls), 2)
        self.membership_revoked = True
        before = len(self.calls)
        result = self.client.get(self.url, headers=self.headers)
        self.assertEqual(result.status_code, 403)
        self.assertNotIn('SECRET', result.text)
        self.assertEqual(len(self.calls), before)
        self.membership_revoked = False
        self.revoked = True
        self.assertEqual(self.rpc('tools/list').status_code, 401)

    def test_removed_agent_and_role_demotion_are_immediate(self):
        self.role = 'viewer'
        result = self.client.patch(self.url, headers=self.headers, json=self.changes(name='No'))
        self.assertEqual(result.status_code, 403)
        self.assertFalse(self.client.get(self.url, headers=self.headers).json()['can_customize'])
        names = {t['name'] for t in self.rpc('tools/list').json()['result']['tools']}
        self.assertNotIn('doers_customize_agent', names)
        self.assertNotIn('doers_update_routine', names)
        self.agents = []
        self.assertEqual(self.client.get(self.url, headers=self.headers).status_code, 404)
        self.assertIn('Nenhum agente', self.client.get('/assistant/v1/agents', headers=self.headers).json()['message'])

    def test_read_scope_does_not_allow_direct_write_calls(self):
        self.grant['scopes'] = ['agents:read']
        response = self.call('doers_customize_agent', {'agent_id': AGENT_A, 'profile_id': 'engineer', 'changes': self.changes(name='No')})
        self.assertTrue(response.json()['result']['isError'])
        self.assertIn('insufficient_scope', response.text)
        self.assertFalse(any(c[0] == 'profiles_patch' for c in self.calls))
        self.grant['scopes'] = ['agents:write']
        self.assertEqual(self.client.get(self.url, headers=self.headers).status_code, 403)

    def test_patch_reuses_real_revision_idempotency_and_preserves_soul(self):
        change = self.changes(name='New name')
        first = self.client.patch(self.url, headers=self.headers, json=change)
        self.assertEqual(first.status_code, 200, first.text)
        self.assertEqual(first.json()['soul'], 'SOUL engineer')
        self.assertNotEqual(first.json()['revision'], change['revision'])
        self.assertEqual(self.client.patch(self.url, headers=self.headers, json=change).status_code, 200)
        self.assertEqual(len(self.native.calls), 1)
        conflict = self.client.patch(self.url, headers=self.headers, json=change | {'name': 'Other'})
        self.assertEqual(conflict.status_code, 409)
        stale = self.client.patch(self.url, headers=self.headers, json=change | {'idempotency_key': str(uuid4())})
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(self.calls[-1][3]['actor_id'], ACTOR)
        self.assertEqual(self.calls[-1][3]['profile_id'], 'engineer')

    def test_patch_forbids_config_commands_integrations_and_unscoped_fields(self):
        for field in ('command', 'config', 'path', 'integrations', 'organization_id', 'actor_id', 'profile_id'):
            result = self.client.patch(self.url, headers=self.headers, json=self.changes(name='No') | {field: 'evil'})
            self.assertEqual(result.status_code, 400, field)
        self.assertEqual(self.native.calls, [])
        self.assertEqual(self.client.patch(self.url, headers=self.headers, json={'name': 'No'}).status_code, 400)

    def test_unavailable_bindings_report_no_profiles_without_secret_diagnostics(self):
        self.error = 'broker_unavailable'
        result = self.client.get('/assistant/v1/agents', headers=self.headers)
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()['agents'], [])
        self.assertEqual(result.json()['unavailable_agents'][0]['reason'], 'profiles_unavailable')
        self.assertEqual(self.client.get(self.url, headers=self.headers).status_code, 503)

    def test_routines_keep_profile_and_project_safe_fields(self):
        response = self.call('doers_list_routines', {'agent_id': AGENT_A, 'profile_id': 'engineer'})
        self.assertFalse(response.json()['result']['isError'], response.text)
        self.assertNotIn('SECRET', response.text)
        self.assertEqual(self.calls[-1], ('snapshot', ORG_A, AGENT_A, {'profile_id': 'engineer'}))
        result = self.client.get(self.url + '/routines', headers=self.headers)
        self.assertEqual(result.json()['profile_id'], 'engineer')

    def test_routine_updates_use_existing_validation_and_bound_mutate(self):
        change = {'revision': 'a' * 64, 'idempotency_key': str(uuid4()), 'enabled': False}
        response = self.client.patch(self.url + '/routines/daily', headers=self.headers, json=change)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.calls[-1], ('mutate', ORG_A, AGENT_A, {'profile_id': 'engineer', 'job_id': 'daily', 'actor_id': ACTOR, 'change': change}))
        for values in ({'command': 'shell'}, {'enabled': False, 'schedule': {'expression': '0 8 * * *', 'timezone': 'UTC'}}):
            self.assertEqual(self.client.patch(self.url + '/routines/daily', headers=self.headers, json=change | values).status_code, 400)
        change = {**change, 'schedule': {'expression': '0 8 * * *', 'timezone': 'UTC'}}
        del change['enabled']
        response = self.call('doers_update_routine', {'agent_id': AGENT_A, 'profile_id': 'engineer', 'routine_id': 'daily', 'changes': change})
        self.assertFalse(response.json()['result']['isError'], response.text)

    def test_whatsapp_managed_only_owner_and_no_legacy_fallback(self):
        response = self.client.get(self.url + '/whatsapp/access', headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn('SECRET', response.text)
        change = {'revision': '1', 'idempotency_key': str(uuid4()), 'policy': self.wa['policy']}
        response = self.client.put(self.url + '/whatsapp/access', headers=self.headers, json=change)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.wa_calls[-1][0], 'whatsapp_access_save')
        self.assertEqual(self.wa_calls[-1][3]['body'], change)
        self.assertEqual(self.wa_calls[-1][3]['actor_id'], ACTOR)
        self.wa['capabilities']['managed'] = False
        self.assertEqual(self.client.put(self.url + '/whatsapp/access', headers=self.headers, json=change).status_code, 409)
        self.role = 'operator'
        self.assertEqual(self.client.get(self.url + '/whatsapp/access', headers=self.headers).status_code, 403)
        self.assertNotIn('whatsapp_native_policy', str(self.wa_calls))

    def test_whatsapp_mismatched_response_and_disabled_runtime_are_rejected(self):
        self.wa['profile_id'] = 'default'
        self.assertEqual(self.client.get(self.url + '/whatsapp/access', headers=self.headers).status_code, 503)
        self.wa['profile_id'] = 'engineer'
        self.wa['capabilities']['runtime_ready'] = False
        change = {'revision': '1', 'idempotency_key': str(uuid4()), 'policy': self.wa['policy']}
        self.assertEqual(self.client.put(self.url + '/whatsapp/access', headers=self.headers, json=change).status_code, 409)
        self.assertFalse(any(c[0] == 'whatsapp_access_save' for c in self.wa_calls))


if __name__ == '__main__':
    unittest.main()
