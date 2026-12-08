"""Agent onboarding contract. Real API, control registry, SQLite and Composio adapter;
Hermes, Supabase and provider responses are confined to synthetic fixtures.
"""
import json
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from backend import test_platform as fixtures
from backend.agent_profiles import AgentProfiles, creation_preset
from backend.app import create_app
from backend.broker import ControlBroker
from backend.integration_configuration_service import DisabledBridge
from backend.operations import BrokerError
from backend.tenant_integration_broker import HostedIntegrationService, ProfileInventory
from backend.tenant_integrations import utc_now
from backend.test_agent_profiles import ACTOR, FakeNative, SEEDS
from backend.test_tenant_integrations import toolkit

PRESET_FILE = Path(__file__).resolve().parent / 'agent_templates/creation-preset.example.json'
PRESET = json.loads(PRESET_FILE.read_text())


class CreationPlanTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.native = FakeNative()

    def manager(self, preset=PRESET):
        manager = AgentProfiles(self.root, self.root / 'profiles.db', SEEDS, native=self.native, preset=preset)
        self.addCleanup(manager.db.close)
        return manager

    def test_only_catalog_recipes_and_nonsecret_defaults_are_accepted(self):
        for invalid in (dict(token='secret'), dict(version=True), dict(composio_toolkits=['whatsapp']),
                        dict(composio_toolkits=['gmail', 'gmail']), dict(composio_toolkits=[]),
                        dict(composio_toolkits=[{'account_id': 'ca_fixture'}])):
            with self.subTest(fields=invalid), self.assertRaises(ValueError):
                creation_preset(PRESET | invalid)

    def test_reusing_a_version_with_different_defaults_is_refused(self):
        manager = self.manager()
        with self.assertRaisesRegex(ValueError, 'new version'):
            self.manager(PRESET | {'department': 'Changed'})
        self.assertEqual(manager.list()['default_creation_preset']['department'], PRESET['department'])

    def test_failed_create_keeps_original_recipe_across_restart_and_rollout(self):
        first = self.manager()
        body = dict(name='Ana', revision=first.list()['revision'], idempotency_key=str(uuid4()))
        self.native.fail = True
        with self.assertRaises(BrokerError):
            first.create(body, ACTOR)
        reserved_id = self.native.calls[-1][1]
        self.native.fail = False
        second = self.manager(PRESET | dict(version=2, role='Outra função', composio_toolkits=['github']))
        with self.assertRaises(BrokerError) as stale:
            second.create(body | dict(idempotency_key=str(uuid4())), ACTOR)
        self.assertEqual(stale.exception.code, 'stale_revision')
        other = second.create(dict(name='Outro', revision=second.list()['revision'],
                                   idempotency_key=str(uuid4())), ACTOR)
        self.assertEqual(other['creation_preset']['version'], 2)
        recovered = second.create(body, ACTOR)
        self.assertEqual(recovered['id'], reserved_id)
        self.assertEqual(recovered['role'], PRESET['role'])
        self.assertEqual(recovered['appearance'], self.native.calls[0][2]['appearance'])
        self.assertEqual(recovered['creation_preset']['composio_toolkits'], ['gmail', 'notion'])
        third = self.manager(None)
        self.assertEqual(third.create(body, ACTOR)['id'], reserved_id)
        self.assertIsNone(third.list()['default_creation_preset'])
        changed = third.patch(reserved_id, dict(revision=recovered['revision'], role='Revisão',
                              idempotency_key=str(uuid4())), ACTOR)
        self.assertEqual(changed['creation_preset'], recovered['creation_preset'])

    def test_concurrent_identical_creates_reserve_one_native_profile(self):
        first, second = self.manager(), self.manager()
        body = dict(name='Revisão', role='Função explícita', revision=first.list()['revision'],
                    idempotency_key=str(uuid4()))
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda manager: manager.create(body, ACTOR), (first, second)))
        self.assertEqual(results[0]['id'], results[1]['id'])
        self.assertEqual(results[0]['role'], body['role'])
        self.assertEqual(len(self.native.calls), 1)
        with self.assertRaises(BrokerError) as mismatch:
            first.create(body | {'name': 'Diferente'}, ACTOR)
        self.assertEqual(mismatch.exception.code, 'idempotency_conflict')


class PresetJourneyTests(unittest.TestCase):
    def setUp(self):
        base = self.base = fixtures.PlatformTests()
        base.setUp()
        self.addCleanup(base.tearDown)
        def upstream(request):
            response = base.upstream(request)
            if request.url.path == '/rest/v1/memberships' and response.is_success:
                return httpx.Response(200, json=[dict(row, role='owner') for row in response.json()])
            return response
        base.gateway.transport = httpx.MockTransport(upstream)
        entries = []
        identities = [(fixtures.ORG_A, fixtures.AGENT_A), (fixtures.ORG_B, fixtures.AGENT_B)]
        for org, agent in identities:
            entries.append(dict(organization_id=org, agent_id=agent, hermes_home=str(base.homes[org]),
                                office_profiles=SEEDS, profile_management=True, profile_creation_preset=PRESET))
        control = self.control = ControlBroker(entries, base.root / 'audit.sqlite')
        self.addCleanup(control.audit.close)
        self.hosted = {}
        self.accounts = {}
        self.mailboxes = {}
        self.links = []
        for org, agent in identities:
            manager = control.profile_managers[org, agent]
            manager.native = FakeNative()
            self.addCleanup(manager.db.close)
            inventory = ProfileInventory((org, agent), source=control)
            hosted = HostedIntegrationService(dict(organization_id=org, agent_id=agent),
                base.homes[org] / 'commands.db', base.homes[org] / 'integrations.db', DisabledBridge(), inventory,
                api_key='fixture-project', auth_configs={'gmail': 'ac_fixture'},
                transport=httpx.MockTransport(self.provider))
            self.hosted[org, agent] = hosted
            self.addCleanup(hosted.close)
        binding_patch = patch.object(base.bindings, 'integration_configuration_client',
                                     side_effect=lambda org, agent: self.hosted[org, agent])
        binding_patch.start()
        self.addCleanup(binding_patch.stop)
        self.client = TestClient(create_app(settings=base.settings, gateway=base.gateway,
                                 bindings=base.bindings, operations=control), base_url='http://127.0.0.1:4187')
        self.addCleanup(self.client.close)

    def provider(self, request):
        path = request.url.path
        if '/toolkits/' in path:
            return httpx.Response(200, json=toolkit(path.rsplit('/', 1)[1]))
        if path.endswith('/link'):
            data = json.loads(request.content)
            self.assertEqual(data['auth_config_id'], 'ac_fixture')
            account = 'ca_' + uuid4().hex
            self.accounts[account] = dict(id=account, user_id=data['user_id'], auth_config={'id': 'ac_fixture'},
                                          toolkit={'slug': 'gmail'}, status='INITIATED')
            self.links.append(account)
            return httpx.Response(201, json=dict(connected_account_id=account,
                                  redirect_url='https://connect.composio.dev/link/fake',
                                  expires_at=(utc_now()+timedelta(minutes=10)).isoformat()))
        if '/connected_accounts/' in path:
            return httpx.Response(200, json=self.accounts[path.rsplit('/', 1)[1]])
        if path.endswith('/tools/execute/proxy'):
            body = json.loads(request.content)
            account = body['connected_account_id']
            self.assertEqual(body['user_id'], self.accounts[account]['user_id'])
            subject = self.mailboxes.get(account)
            if body['endpoint'].endswith('/messages'):
                query = next(p['value'] for p in body['parameters'] if p['name'] == 'q').strip('"')
                found = subject is not None and subject == query
                data = {'messages': [{'id': 'm1', 'threadId': 't1'}], 'resultSizeEstimate': 1} if found else {'resultSizeEstimate': 0}
            else:
                self.assertIn('/messages/m1?', body['endpoint'])
                data = dict(id='m1', threadId='t1', internalDate='1795388400000', snippet='fixture',
                            payload={'headers': [{'name': 'Subject', 'value': subject}]})
            return httpx.Response(200, json={'status': 200, 'data': data})
        self.fail('Unexpected fixture operation ' + path)

    def test_create_authorize_read_revoke_and_replicate(self):
        def call(method, org, agent, token, path, body=None, profile=None):
            params = {'organization_id': org}
            if profile:
                params['profile_id'] = profile
            return self.client.request(method, f'/api/agents/{agent}/' + path, params=params, json=body,
                                       headers=self.base.headers(token) | {'Origin': 'http://127.0.0.1:4187'})

        tenants = [(fixtures.ORG_A, fixtures.AGENT_A, 'token-a'), (fixtures.ORG_B, fixtures.AGENT_B, 'token-b')]
        ids = []
        for org, agent, token in tenants:
            roster = call('GET', org, agent, token, 'profiles').json()
            self.assertEqual(roster['default_creation_preset']['version'], 1)
            body = dict(name='Especialista', revision=roster['revision'], idempotency_key=str(uuid4()))
            snapshot = call('POST', org, agent, token, 'profiles', body)
            self.assertEqual(snapshot.status_code, 200, snapshot.text)
            pid = snapshot.json()['created_profile_id']
            ids.append(pid)
            saved = next(p for p in call('GET', org, agent, token, 'profiles').json()['profiles'] if p['id'] == pid)
            self.assertEqual(saved['creation_preset']['composio_toolkits'], ['gmail', 'notion'])
            self.assertEqual((saved['role'], saved['soul']), (PRESET['role'], PRESET['soul']))
            self.assertEqual(call('POST', org, agent, token, 'profiles', body).json()['created_profile_id'], pid)
            self.assertEqual(saved['integrations'], [])
        self.assertEqual(self.links, [])
        first, second = tenants
        pid = ids[0]
        scope = dict(profile_id=pid, actor_id=fixtures.USER_A)
        broker = self.hosted[first[:2]]
        def tools():
            return broker.request('integration_read_tools', *first[:2], **scope)['tools']
        self.assertEqual(tools(), [])
        action = 'integrations/gmail/connect'
        key = {'idempotency_key': str(uuid4())}
        begin = call('POST', *first, action, key, pid)
        self.assertEqual(begin.status_code, 200, begin.text)
        self.assertEqual(self.accounts[self.links[0]]['status'], 'INITIATED')
        self.accounts[self.links[0]]['status'] = 'ACTIVE'
        self.assertEqual(call('POST', *first, action, key, pid).status_code, 200)
        self.assertEqual(len(self.links), 1)
        self.assertIn('gmail_search_messages', tools())
        execute = dict(scope, tool_name='gmail_search_messages', arguments={'consulta': 'fixture'})
        reply = broker.request('integration_read_execute', *first[:2], **execute)
        self.assertEqual(reply['messages'], [])
        self.assertEqual(broker.request('integration_read_tools', *first[:2], profile_id='default',
                                       actor_id=fixtures.USER_A)['tools'], [])
        other = call('GET', *second, 'integrations/gmail', profile=ids[1]).json()['integrations'][0]
        self.assertFalse(other['account']['verified'])
        denied = call('GET', *second, 'integrations/gmail', profile=pid)
        self.assertEqual(denied.status_code, 404)
        self.mailboxes[self.links[0]] = 'Piloto Snoop'
        for tenant, profile, title in [(first, 'default', 'Piloto Steve'), (second, ids[1], 'Outra organização')]:
            begin = call('POST', *tenant, action, dict(idempotency_key=str(uuid4())), profile)
            self.assertEqual(begin.status_code, 200, begin.text)
            account = self.links[-1]
            self.accounts[account]['status'] = 'ACTIVE'
            self.mailboxes[account] = title
        self.assertEqual(len({row['user_id'] for row in self.accounts.values()}), 3)
        for tenant, profile, actor, own in [(first, pid, fixtures.USER_A, 'Piloto Snoop'),
                (first, 'default', fixtures.USER_A, 'Piloto Steve'), (second, ids[1], fixtures.USER_B, 'Outra organização')]:
            for query in self.mailboxes.values():
                result = self.hosted[tenant[:2]].request('integration_read_execute', *tenant[:2],
                    profile_id=profile, actor_id=actor, tool_name='gmail_search_messages', arguments={'consulta': query})
                self.assertEqual([row['subject'] for row in result['messages']], [own] if own == query else [])
        self.accounts[self.links[0]]['status'] = 'REVOKED'
        with self.assertRaises(BrokerError):
            broker.request('integration_read_execute', *first[:2], **execute)
