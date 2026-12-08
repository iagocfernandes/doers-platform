import tempfile
import unittest
from pathlib import Path
from urllib.parse import urlencode

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.integration_configuration_service import IntegrationConfigurationService, checked_bindings
from backend.operations import BrokerError
from backend.platform import Settings, failure
from backend.supabase_mcp_contract import AUTHORIZE_URL, CALLBACK_PATH, resource_url
from backend.test_platform import AGENT_A, AGENT_B, ORG_A, ORG_B, USER_A, USER_B

ORIGIN = 'https://doers.example'
REF = 'abcdefghijklmnopqrst'
STATE = 'a' * 43
PATH = f'/api/agents/{AGENT_A}/integrations/supabase-mcp'
SCOPE = dict(organization_id=ORG_A, agent_id=AGENT_A, profile_id='default')
QUERY = dict(organization_id=ORG_A, profile_id='default')
HEADERS = {'X-Doers-Client': 'panel', 'Origin': ORIGIN}


def oauth_link(**changes):
    params = dict(redirect_uri=ORIGIN + CALLBACK_PATH, client_id='fixture-client', scope='database:read',
                  response_type='code', state=STATE, resource=resource_url(REF),
                  code_challenge='b' * 43, code_challenge_method='S256')
    return AUTHORIZE_URL + '?' + urlencode(dict(params, **changes))


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.role = 'operator'
        self.actor = USER_A
        self.calls = []
        self.available = True
        self.result = dict(SCOPE, available=True, read_only=True, state='disconnected')
        fixture = self

        class Gateway:
            def verify(self, _):
                return {'id': fixture.actor}, 'session'

            def agents(self, user, token, org, agent):
                return [{'organization_id': ORG_A, 'id': AGENT_A}] if (org, agent) == (ORG_A, AGENT_A) else []

            def memberships(self, user, token, org):
                return [{'organization_id': ORG_A, 'role': fixture.role}]

            def require_operator(self, user, token, org):
                if fixture.role not in ('owner', 'operator'):
                    raise failure(403, 'operator_required', 'Acesso de operação necessário.')

        class Bindings:
            def integration_configuration_client(self, org, agent):
                return fixture if fixture.available else None

            def integration_client(self, org, agent):
                raise AssertionError('Wrong broker')

        self.http = TestClient(create_app(settings=Settings(mode='supabase', allowed_hosts=('doers.example',)),
                                          gateway=Gateway(), bindings=Bindings()), base_url=ORIGIN)
        self.addCleanup(self.http.close)

    def request(self, operation, org, agent, **kwargs):
        self.calls.append((operation, org, agent, kwargs))
        return self.result

    def get(self, suffix='', query=None):
        return self.http.get(PATH + suffix, params=query or QUERY, headers=HEADERS)

    def post(self, suffix, body, headers=None):
        return self.http.post(PATH + suffix, params=QUERY, json=body, headers=headers or HEADERS)

    def test_actor_and_profile_are_bound_and_browser_can_complete(self):
        expected = dict(SCOPE, available=True, read_only=True, state='authorization_pending',
                        expires_at=2100000000, project_ref=REF, authorization_url=oauth_link())
        self.result = dict(expected, token='private')
        response = self.post('/authorize', {'project_ref': REF})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json(), expected)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertEqual(self.calls.pop(), ('supabase_mcp_authorize', ORG_A, AGENT_A,
                                           dict(profile_id='default', actor_id=USER_A, project_ref=REF)))
        self.actor = USER_B
        self.result = dict(SCOPE, available=True, read_only=True, state='connected', project_ref=REF)
        self.assertEqual(self.post('/complete', {'state': STATE, 'code': 'fixture-code'}).status_code, 200)
        self.assertEqual(self.calls.pop()[3]['actor_id'], USER_B)

    def test_invalid_links_scope_and_secret_fields_fail_closed(self):
        pending = dict(SCOPE, available=True, read_only=True, state='authorization_pending',
                       expires_at=2100000000, project_ref=REF)
        for url in (oauth_link(scope='database:write'), oauth_link(resource=resource_url('z' * 20)),
                    oauth_link(redirect_uri='https://other.example' + CALLBACK_PATH),
                    oauth_link().replace('api.supabase.com', 'other.example')):
            self.result = dict(pending, authorization_url=url)
            self.assertEqual(self.get().status_code, 503)
        self.result = dict(pending, organization_id=ORG_B, authorization_url=oauth_link())
        self.assertEqual(self.get().status_code, 503)
        self.result = dict(SCOPE, available=True, read_only=True, state='connected', project_ref=REF,
                           tables=[{'schema': 'public', 'name': 'clients', 'rows': ['private']}])
        self.assertEqual(self.get('/tables').json()['tables'], [{'schema': 'public', 'name': 'clients'}])
        self.assertNotIn('tables', self.get().json())

    def test_project_catalog_and_explicit_target_are_projected(self):
        projects = [{'project_ref': REF, 'name': 'Project A'},
                    {'project_ref': 'z' * 20, 'name': 'Project B'}]
        self.result = dict(self.result, projects=projects)
        self.assertEqual(self.get().json()['projects'], projects)
        self.assertEqual(self.get(query=dict(QUERY, project_ref=REF)).status_code, 503)
        self.result = dict(SCOPE, available=True, read_only=True, state='disconnected', project_ref=REF)
        response = self.get(query=dict(QUERY, project_ref=REF))
        self.assertEqual(response.json()['project_ref'], REF)
        self.assertEqual(self.calls[-1][3]['project_ref'], REF)
        self.assertEqual(self.get(query=dict(QUERY, project_ref='z' * 20)).status_code, 503)
        self.assertEqual(self.get(query=dict(QUERY, project_ref='wrong')).status_code, 400)
        self.assertEqual(self.post('/disconnect', {'project_ref': REF}).json()['project_ref'], REF)
        self.assertEqual(self.calls[-1][3]['project_ref'], REF)

    def test_link_and_table_projection_cannot_swap_selected_project(self):
        self.result = dict(SCOPE, available=True, read_only=True, state='connected',
                           project_ref='z' * 20, tables=[])
        self.assertEqual(self.get('/tables', dict(QUERY, project_ref=REF)).status_code, 503)
        self.result = dict(SCOPE, available=True, read_only=True, state='authorization_pending',
                           expires_at=2100000000, project_ref=REF, authorization_url=oauth_link())
        response = self.post('/authorize', {'project_ref': 'z' * 20})
        self.assertEqual(response.status_code, 503)
        self.assertNotIn('fixture-client', response.text)

    def test_requires_same_origin_operator_and_explicit_default_profile(self):
        self.role = 'viewer'
        self.assertFalse(self.get().json()['available'])
        self.assertEqual(self.get('/tables').status_code, 403)
        self.assertEqual(self.post('/disconnect', {}).status_code, 403)
        self.assertEqual(self.calls, [])
        self.role = 'owner'
        self.assertFalse(self.get(query=dict(QUERY, profile_id='sales')).json()['available'])
        self.assertEqual(self.get(query=dict(QUERY, organization_id=ORG_B)).status_code, 404)
        self.assertEqual(self.post('/authorize', {'project_ref': REF}, {'X-Doers-Client': 'panel'}).status_code, 400)
        self.assertEqual(self.post('/authorize', {'project_ref': REF},
                                   HEADERS | {'Origin': 'https://other.example'}).status_code, 403)
        self.assertEqual(self.post('/authorize', {'project_ref': REF, 'read_only': False}).status_code, 400)
        self.assertEqual(self.post('/execute', {'sql': 'SELECT 1'}).status_code, 405)
        self.assertEqual(self.calls, [])
        self.available = False
        self.assertFalse(self.get().json()['available'])

    def test_callback_serves_only_same_origin_script_and_no_query_content(self):
        response = self.http.get(CALLBACK_PATH, params={'code': 'fixture-code', 'state': STATE})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn('/supabase-mcp-oauth-callback.js', response.text)
        self.assertNotIn('fixture-code', response.text)
        self.assertEqual(response.headers['referrer-policy'], 'no-referrer')
        self.assertIn("script-src 'self'", response.headers['content-security-policy'])


class BrokerForwardingTests(unittest.TestCase):
    def test_only_explicit_binding_routes_oauth_to_the_guided_socket(self):
        calls = []
        socket = '/run/doers-test-guided/broker.sock'
        enabled = dict(organization_id=ORG_A, agent_id=AGENT_A, legacy_socket=socket, supabase_mcp=True)
        disabled = dict(organization_id=ORG_B, agent_id=AGENT_B, legacy_socket=socket)

        class Legacy:
            def __init__(self, path):
                self.path = path

            def request(self, *args, **kwargs):
                calls.append((self.path, args, kwargs))
                return dict(organization_id=args[1], agent_id=args[2], profile_id=kwargs['profile_id'])

        with tempfile.TemporaryDirectory() as path:
            client = IntegrationConfigurationService([enabled, disabled], Path(path).resolve() / 'state',
                                                     legacy_client_factory=Legacy)
            try:
                result = client.request('supabase_mcp_status', ORG_B, AGENT_B, actor_id=USER_B)
                self.assertFalse(result['available'])
                with self.assertRaises(BrokerError):
                    client.request('supabase_mcp_authorize', ORG_A, AGENT_A, actor_id=USER_A,
                                   project_ref=REF, scope='database:write')
                client.request('supabase_mcp_authorize', ORG_A, AGENT_A, actor_id=USER_A, project_ref=REF)
                self.assertEqual(calls, [(socket, ('supabase_mcp_authorize', ORG_A, AGENT_A),
                                          dict(profile_id='default', actor_id=USER_A, project_ref=REF))])
            finally:
                client.close()
        with self.assertRaises(ValueError):
            checked_bindings([dict(organization_id=ORG_A, agent_id=AGENT_A, supabase_mcp=True)])
