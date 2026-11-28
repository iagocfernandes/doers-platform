"""SaaS request isolation against a deterministic Auth/PostgREST transport.

Real Postgres RLS is tested separately by supabase/tests/rls_access.sql.
No cloud credentials, Hermes runtime calls, execution or outbound network here.
"""
import base64
import json
import tempfile
import unittest
from uuid import UUID
from pathlib import Path
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.platform import Settings, SupabaseGateway, HermesBindings, public_key

ORG_A = 'a1000000-0000-0000-0000-000000000001'
ORG_B = 'b1000000-0000-0000-0000-000000000001'
USER_A = 'a0000000-0000-0000-0000-000000000001'
USER_B = 'b0000000-0000-0000-0000-000000000001'
AGENT_A = 'a2000000-0000-0000-0000-000000000001'
AGENT_B = 'b2000000-0000-0000-0000-000000000001'
KEY = 'sb_publishable_testing_only_not_a_real_key'


class PlatformTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.calls = []
        self.revoked = False
        self.upstream_failure = False
        self.agent_status = {}
        self.homes = {}
        entries = []
        for org, agent, name in [(ORG_A, AGENT_A, 'A'), (ORG_B, AGENT_B, 'B')]:
            home = self.root / name
            (home / 'cron').mkdir(parents=True)
            (home / 'cron' / 'jobs.json').write_text(json.dumps({'jobs': [
                {'id': 'routine-' + name, 'name': 'Routine for tenant ' + name,
                 'enabled': True, 'prompt': 'PRIVATE_PROMPT_' + name,
                 'provider_snapshot': {'api_key': 'PRIVATE_KEY'}, 'deliver': 'whatsapp:PRIVATE_PHONE'}]}))
            self.homes[org] = home
            entries.append({'organization_id': org, 'agent_id': agent, 'hermes_home': str(home)})
        self.bindings = HermesBindings(entries=entries)
        self.settings = Settings(mode='supabase', supabase_url='https://test.supabase.co', supabase_key=KEY)
        self.gateway = SupabaseGateway(self.settings, httpx.MockTransport(self.upstream))
        self.client = TestClient(create_app(settings=self.settings, gateway=self.gateway, bindings=self.bindings),
                                 base_url='http://127.0.0.1:4187')

    def tearDown(self):
        self.client.close()
        self.temp.cleanup()

    def headers(self, token='token-a'):
        return {'X-Doers-Client': 'panel', 'Authorization': 'Bearer ' + token}

    def upstream(self, request):
        self.calls.append(request)
        self.assertEqual(request.headers['apikey'], KEY)
        token = request.headers['authorization'].removeprefix('Bearer ')
        if self.upstream_failure:
            return httpx.Response(500, text='PRIVATE_SERVER_ERROR')
        if token not in ('token-a', 'token-b', 'token-unassigned', 'token-anonymous'):
            return httpx.Response(401, json={'message': 'PRIVATE_EXPIRED_TOKEN_DETAIL'})
        user = USER_A if token == 'token-a' else USER_B
        org = ORG_A if token == 'token-a' else ORG_B
        agent = AGENT_A if token == 'token-a' else AGENT_B
        if request.url.path == '/auth/v1/user':
            return httpx.Response(200, json={'id': user, 'email': 'user@example.test',
                'is_anonymous': token == 'token-anonymous',
                'user_metadata': {'organization_id': ORG_A, 'role': 'owner'}, 'PRIVATE_SECRET': 'discard'})
        params = request.url.params
        if request.url.path == '/rest/v1/memberships':
            self.assertEqual(params['user_id'], 'eq.' + user)
            self.assertEqual(params['status'], 'eq.active')
            if token == 'token-unassigned' or self.revoked or params.get('organization_id', 'eq.' + org) != 'eq.' + org:
                return httpx.Response(200, json=[])
            return httpx.Response(200, json=[{'organization_id': org, 'role': 'viewer'}])
        if request.url.path == '/rest/v1/organizations':
            return httpx.Response(200, json=[{'id': org, 'name': 'Tenant ' + org[0], 'slug': 'tenant-' + org[0]}])
        if request.url.path == '/rest/v1/agents':
            self.assertEqual(params['organization_id'], 'eq.' + org)
            statuses = {agent: 'active'}
            if org == ORG_A:
                statuses.update(self.agent_status)
            return httpx.Response(200, json=[
                {'id': agent_id, 'organization_id': org, 'name': 'Agent ' + org[0],
                 'role': 'Assistant', 'status': status}
                for agent_id, status in statuses.items() if params.get('id', 'eq.' + agent_id) == 'eq.' + agent_id])
        self.fail('Unexpected upstream endpoint: ' + request.url.path)

    def test_work_member_directory_pages_and_rejects_malformed_or_duplicate_rows(self):
        members = [{'id': str(UUID(int=index + 1)), 'name': 'Member', 'role': 'viewer'}
                   for index in range(105)]
        offsets = []
        def directory(request):
            self.assertEqual(request.headers['authorization'], 'Bearer token-a')
            if request.url.path == '/rest/v1/memberships':
                return httpx.Response(200, json=[{'organization_id': ORG_A, 'role': 'owner'}])
            self.assertEqual(request.url.path, '/rest/v1/rpc/organization_work_members')
            self.assertEqual(request.url.params['target_organization_id'], ORG_A)
            offset = int(request.url.params['page_offset'])
            offsets.append(offset)
            return httpx.Response(200, json=members[offset:offset + 100])
        gateway = SupabaseGateway(self.settings, httpx.MockTransport(directory))
        self.assertEqual(gateway.work_members({'id': USER_A}, 'token-a', ORG_A), members)
        self.assertEqual(offsets, [0, 100])
        from fastapi import HTTPException
        for rows in ([members[0], members[0]], [{'id': USER_B, 'name': '', 'role': 'viewer'}],
                     [{'id': USER_B, 'name': 'Member', 'role': 'admin'}],
                     [{'id': 'invalid', 'name': 'Member', 'role': 'owner'}]):
            with patch.object(gateway, 'rows', return_value=rows), patch.object(gateway, 'require_organization', return_value=ORG_A):
                with self.assertRaises(HTTPException) as failure:
                    gateway.work_members({'id': USER_A}, 'token-a', ORG_A)
                self.assertEqual(failure.exception.status_code, 503)

    def test_config_public_and_session_allowlist(self):
        config = self.client.get('/api/config', headers={'X-Doers-Client': 'panel'}).json()
        self.assertEqual(config['mode'], 'supabase')
        self.assertTrue(config['configured'])
        self.assertFalse(config['execution_enabled'])
        self.assertEqual(config['auth']['publishable_key'], KEY)
        session = self.client.get('/api/session', headers=self.headers()).json()
        self.assertEqual(session, {'mode': 'supabase', 'user': {'id': USER_A, 'email': 'user@example.test'}})
        self.assertEqual([r.url.path for r in self.calls], ['/auth/v1/user'])

    def test_each_user_sees_only_own_org_and_agent(self):
        for token, org, agent in [('token-a', ORG_A, AGENT_A), ('token-b', ORG_B, AGENT_B)]:
            response = self.client.get('/api/organizations', headers=self.headers(token))
            self.assertEqual(response.status_code, 200)
            self.assertEqual([r['id'] for r in response.json()['organizations']], [org])
            response = self.client.get('/api/agents', params={'organization_id': org}, headers=self.headers(token))
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json()['agents'][0]['id'], agent)
            self.assertIsNone(response.json()['agents'][0]['routines_total'])
            self.assertNotIn('hermes_home', response.text)

    def test_whatsapp_management_link_stays_in_its_bound_catalog(self):
        url = 'https://farm.example.com/#gestao/conexoes'
        first = {'organization_id': ORG_A, 'agent_id': AGENT_A, 'hermes_home': str(self.homes[ORG_A])}
        second = {'organization_id': ORG_B, 'agent_id': AGENT_B, 'hermes_home': str(self.homes[ORG_B])}
        bindings = HermesBindings(entries=[first | {'whatsapp_management_url': url}, second])
        self.assertTrue(bindings.valid)
        with TestClient(create_app(settings=self.settings, gateway=self.gateway, bindings=bindings),
                        base_url='http://127.0.0.1:4187') as client:
            for token, org, expected in (('token-a', ORG_A, url), ('token-b', ORG_B, None)):
                result = client.get('/api/agents', params={'organization_id': org}, headers=self.headers(token))
                self.assertEqual(result.status_code, 200)
                self.assertEqual(result.json()['agents'][0].get('whatsapp_management_url'), expected)
            denied = client.get('/api/agents', params={'organization_id': ORG_A}, headers=self.headers('token-b'))
            self.assertEqual(denied.status_code, 404)
        for unsafe in ('javascript:alert(1)', 'https://one.example@farm.example.com/',
                       'https://farm.example.com/?token=SECRET', 'https://farm.example.com/#access_token=SECRET'):
            with self.subTest(unsafe=unsafe):
                self.assertFalse(HermesBindings(entries=[first | {'whatsapp_management_url': unsafe}]).valid)

    def test_archived_agent_is_hidden_from_catalog_and_can_be_restored(self):
        active, paused = (str(UUID(int=index)) for index in (1, 2))
        self.agent_status.update({AGENT_A: 'archived', active: 'active', paused: 'paused'})
        scope = {'organization_id': ORG_A}

        response = self.client.get('/api/agents', params=scope, headers=self.headers())
        self.assertEqual(response.status_code, 200)
        self.assertEqual([row['id'] for row in response.json()['agents']], [active, paused])

        response = self.client.get('/api/agents/' + AGENT_A + '/routines', params=scope, headers=self.headers())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['routines'][0]['id'], 'routine-A')

        self.agent_status[AGENT_A] = 'active'
        response = self.client.get('/api/agents', params=scope, headers=self.headers())
        self.assertEqual([row['id'] for row in response.json()['agents']], [AGENT_A, active, paused])

    def test_forged_tenant_or_agent_never_reads_binding(self):
        with patch.object(self.bindings, 'snapshot', wraps=self.bindings.snapshot) as snapshot:
            paths = [(AGENT_B, ORG_B), (AGENT_B, ORG_A), (AGENT_A, ORG_B), ('steve', ORG_A), (AGENT_A, "x),id.eq.any")]
            for agent, org in paths:
                response = self.client.get('/api/agents/' + agent + '/routines',
                                           params={'organization_id': org}, headers=self.headers())
                self.assertEqual(response.status_code, 404, response.text)
                self.assertNotIn('PRIVATE_', response.text)
            snapshot.assert_not_called()

    def test_authorized_binding_projection_and_files_unchanged(self):
        for token, org, agent, name in [('token-a', ORG_A, AGENT_A, 'A'), ('token-b', ORG_B, AGENT_B, 'B')]:
            store = self.homes[org] / 'cron' / 'jobs.json'
            original = store.read_bytes()
            response = self.client.get('/api/agents/' + agent + '/routines',
                                       params={'organization_id': org, 'home': str(self.homes[ORG_B])}, headers=self.headers(token))
            self.assertEqual(response.status_code, 200)
            data = response.json()
            self.assertEqual((data['organization_id'], data['agent_id']), (org, agent))
            self.assertEqual(data['source'], 'hermes-server')
            self.assertEqual(data['timezone'], 'America/Sao_Paulo')
            self.assertEqual(data['routines'][0]['id'], 'routine-' + name)
            self.assertNotIn('PRIVATE_', response.text)
            self.assertNotIn(str(self.root), response.text)
            self.assertEqual(store.read_bytes(), original)

    def test_expired_invalid_missing_and_anonymous_session(self):
        for token in ('expired', 'forged', 'malformed:token'):
            response = self.client.get('/api/agents', params={'organization_id': ORG_A}, headers=self.headers(token))
            self.assertEqual(response.status_code, 401)
            self.assertNotIn('PRIVATE_', response.text)
        self.assertEqual(self.client.get('/api/session', headers={'X-Doers-Client': 'panel'}).status_code, 401)
        self.assertEqual(self.client.get('/api/session', headers=self.headers('token-anonymous')).status_code, 403)

    def test_unassigned_metadata_and_revocation_do_not_grant_access(self):
        response = self.client.get('/api/organizations', headers=self.headers('token-unassigned'))
        self.assertEqual(response.json(), {'organizations': []})
        self.revoked = True
        response = self.client.get('/api/agents', params={'organization_id': ORG_A}, headers=self.headers())
        self.assertEqual(response.status_code, 404)

    def test_errors_and_missing_bindings_never_fallback_to_local(self):
        self.upstream_failure = True
        response = self.client.get('/api/session', headers=self.headers())
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('PRIVATE_', response.text)
        self.upstream_failure = False
        with patch.object(self.bindings, '_readers', {}):
            response = self.client.get('/api/agents/' + AGENT_A + '/routines',
                                      params={'organization_id': ORG_A}, headers=self.headers())
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json()['detail']['code'], 'agent_not_connected')

    def test_unconfigured_saas_does_not_construct_hermes_reader(self):
        with patch('backend.app.HermesReader', side_effect=AssertionError('Local fallback forbidden')):
            with TestClient(create_app(settings=Settings(mode='supabase')), base_url='http://127.0.0.1:4187') as client:
                self.assertFalse(client.get('/api/config', headers=self.headers()).json()['configured'])
                for path in ['/api/session', '/api/organizations', '/api/agents', '/api/agents/steve/routines']:
                    self.assertEqual(client.get(path, headers=self.headers()).status_code, 503)

    def test_writes_and_cross_origin_are_rejected_before_upstream(self):
        self.assertEqual(self.client.post('/api/agents', headers=self.headers()).status_code, 405)
        self.assertEqual(self.client.get('/api/session', headers=dict(self.headers(), Origin='https://other.test')).status_code, 403)
        self.assertEqual(self.calls, [])

    def test_binding_configuration_rejects_cross_tenant_home_and_public_files(self):
        same = [{'organization_id': ORG_A, 'agent_id': AGENT_A, 'hermes_home': str(self.homes[ORG_A])},
                {'organization_id': ORG_B, 'agent_id': AGENT_B, 'hermes_home': str(self.homes[ORG_A])}]
        self.assertFalse(HermesBindings(entries=same).valid)
        same[1]['hermes_home'] = str(self.homes[ORG_A] / 'nested')
        self.assertFalse(HermesBindings(entries=same).valid)
        public_file = Path(__file__).resolve().parents[1] / 'dist' / 'index.html'
        self.assertFalse(HermesBindings(str(public_file)).valid)
        self.assertFalse(HermesBindings(entries=[{'organization_id': ORG_A, 'agent_id': AGENT_A,
                                                'hermes_home': 'relative/path'}]).valid)

    def test_secret_or_malformed_keys_never_become_public_config(self):
        for claims in ({'role': 'service_role'}, [], None):
            encoded = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip('=')
            self.assertFalse(public_key('header.' + encoded + '.signature'))
        for key in ('sb_secret_DONT_EXPOSE', 'bad-key', ''):
            config = Settings(mode='supabase', supabase_url='https://test.supabase.co', supabase_key=key).public()
            self.assertFalse(config['configured'])
            self.assertIsNone(config['auth'])
        for url in ('https://example.test:invalid', 'https://example.test:99999', 'https://user:pass@example.test', 'https://example.test/a'):
            self.assertFalse(Settings(mode='supabase', supabase_url=url, supabase_key=KEY).configured)


if __name__ == '__main__':
    unittest.main()
