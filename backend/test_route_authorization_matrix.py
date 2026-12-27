"""Every agent and organization route refuses the wrong company, role or session.

The routes come from the application itself, so a new one is covered (or fails here)
without editing this file. Private services and database functions are recorded: a
refused request must never reach them.
"""
import json
import re
import unittest

import httpx
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.operations import BrokerError
from backend.platform import Settings, SupabaseGateway
from backend.test_platform import ORG_A, ORG_B, AGENT_A, AGENT_B, USER_A, KEY

ORIGIN = 'http://127.0.0.1:4187'
ID = 'c3000000-0000-4000-8000-000000000001'
# Values each route accepts, so refusal comes from authorization and not from a bad path.
PATH_VALUES = {'profile_id': 'default', 'job_id': 'routine-1', 'node_id': 'memory:memory:1:abcdef012345',
               'process_id': 'a' * 24, 'integration_id': 'gmail'}
ACTIONS = {'/office/computer/{action}': 'acquire', '/configurations/{configuration_id}/{action}': 'verify',
           '/supabase-mcp/{action}': 'authorize', '/native-pairing/{action}': 'connect',
           '/integrations/{integration_id}/{action}': 'connect'}
CHANGE = {'idempotency_key': ID}
POLICY = {**CHANGE, 'revision': 'a' * 64, 'policy': {}}
# These routes validate the shape first. A valid body makes the refusal come from the permission.
BODIES = {
    '/integrations/configurations': {**CHANGE, 'expected_revision': 0, 'configuration': {
        'id': None, 'name': 'Fixture', 'kind': 'api', 'auth_type': 'none',
        'settings': {'base_url': 'https://api.example.com/v1'}, 'credentials': {}}},
    '/configurations/{configuration_id}/remove': {**CHANGE, 'expected_revision': 1},
    '/configurations/{configuration_id}/{action}': {**CHANGE, 'expected_revision': 1},
    '/native-pairing/{action}': CHANGE,
    '/integrations/{integration_id}/{action}': CHANGE,
    '/people/{person_id}': {'role': 'viewer', 'status': 'active', 'expected_role': 'operator', 'expected_status': 'active'},
    '/invites': {'email': 'person@example.test', 'role': 'viewer'},
    '/invites/{invite_id}/cancel': {},
    '/whatsapp/fazenda-policy': POLICY,
    '/whatsapp/access/contacts': {'revision': 'a' * 64, 'phone_number': '+5511999990000', 'action': 'allow'},
}
WRITES = {'POST', 'PUT', 'PATCH', 'DELETE'}
MINIMUM_ROUTES = 100
# The panel forwards this one with the session, and the service itself refuses the viewer:
# test_office_computer.test_control_revalidates_the_binding_role_and_session_on_every_event.
ROLE_CHECKED_BY_SERVICE = {('POST', '/api/agents/{agent_id}/office/computer/{action}')}
# Marking a channel as read changes only the reader's own mark, so whoever only reads may do it:
# test_office_channels.ChannelApiTests.test_writing_needs_an_operator_and_marking_as_read_does_not.
OWN_STATE = {('POST', '/api/agents/{agent_id}/office/channels/{channel_id}/read')}


class Recorder:
    """Stands in for every private service; any call is evidence that a request got through."""
    def __init__(self):
        self.reached = []

    def __getattr__(self, name):
        if name.startswith('__'):
            raise AttributeError(name)

        def call(*args, **kwargs):
            self.reached.append(name)
            raise BrokerError('source_unavailable', 503)
        return call


def flatten(routes):
    for route in routes:
        if getattr(route, 'methods', None):
            yield route
        nested = getattr(route, 'routes', None) or getattr(getattr(route, 'original_router', None), 'routes', None)
        yield from flatten(nested or ())


class RouteAuthorizationMatrixTests(unittest.TestCase):
    def setUp(self):
        self.role = 'owner'
        self.private = Recorder()
        settings = Settings(mode='supabase', supabase_url='https://test.supabase.co', supabase_key=KEY)
        app = create_app(settings=settings, gateway=SupabaseGateway(settings, httpx.MockTransport(self.upstream)),
                         bindings=self.private, operations=self.private, office_operations=self.private,
                         provider_operations=self.private)
        self.client = TestClient(app, base_url=ORIGIN, raise_server_exceptions=False)
        self.addCleanup(self.client.close)
        self.routes = sorted({(method, route.path) for route in flatten(app.routes) for method in route.methods
                              if method != 'HEAD' and re.match(r'/api/(agents|organizations)/\{', route.path)})

    def upstream(self, request):
        """USER_A belongs only to ORG_A; row security hides everything else, as in Postgres."""
        if request.headers.get('authorization') != 'Bearer token-a':
            return httpx.Response(401, json={})
        path, params = request.url.path, request.url.params
        if path == '/auth/v1/user':
            return httpx.Response(200, json={'id': USER_A, 'email': 'user@example.test', 'is_anonymous': False,
                                             'user_metadata': {'organization_id': ORG_B, 'role': 'owner'}})
        if '/rpc/' in path:
            self.private.reached.append(path)
        if self.role is None or request.method != 'GET':
            return httpx.Response(200, json=[])
        rows = {'memberships': [{'organization_id': ORG_A, 'role': self.role}],
                'organizations': [{'id': ORG_A, 'name': 'A', 'slug': 'a'}],
                'agents': [{'id': AGENT_A, 'organization_id': ORG_A, 'name': 'A', 'role': 'x', 'status': 'active'}],
                }.get(path.rsplit('/', 1)[-1], [])
        for key in ('organization_id', 'id'):
            wanted = params.get(key, '').removeprefix('eq.')
            rows = [row for row in rows if not wanted or row.get(key, wanted) == wanted]
        return httpx.Response(200, json=rows)

    def send(self, method, path, organization=ORG_A, agent=AGENT_A, token='token-a'):
        action = next((value for suffix, value in ACTIONS.items() if path.endswith(suffix)), 'connect')
        values = PATH_VALUES | {'organization_id': organization, 'agent_id': agent, 'action': action}
        url = re.sub(r'\{(\w+)(?::path)?\}', lambda match: values.get(match[1], ID), path)
        headers = {'X-Doers-Client': 'panel', 'Origin': ORIGIN, 'Content-Type': 'application/json'}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        if path.endswith('/office/attachments/{attachment_id}/content') and method == 'POST':
            headers['Content-Type'] = 'application/octet-stream'
        body = next((value for suffix, value in BODIES.items() if path.endswith(suffix)), {'fixture': True})
        if path.endswith('/whatsapp/access'):
            body = ({**POLICY, 'revision': '1'} if method == 'PUT' else
                    {'revision': 'a' * 64, 'group_id': '120363000000000001@g.us', 'action': 'allow', 'restrict_groups': False})
        self.private.reached.clear()
        params = {} if path.startswith('/api/organizations/') else {'organization_id': organization, 'profile_id': 'default'}
        return self.client.request(method, url, params=params, headers=headers,
                                   content=json.dumps(body) if method in WRITES else None)

    def refused(self, routes, statuses, **target):
        self.assertTrue(routes)
        for method, path in routes:
            with self.subTest(route=method + ' ' + path):
                response = self.send(method, path, **target)
                self.assertIn(response.status_code, statuses, response.text)
                self.assertEqual(self.private.reached, [], response.text)

    def test_the_matrix_sees_the_whole_api(self):
        self.assertGreaterEqual(len(self.routes), MINIMUM_ROUTES)

    def test_another_company_is_never_reached(self):
        self.refused(self.routes, (403, 404), organization=ORG_B, agent=AGENT_B)

    def test_an_agent_of_another_company_cannot_be_named_inside_the_own_company(self):
        self.refused([r for r in self.routes if r[1].startswith('/api/agents/')], (404,), agent=AGENT_B)

    def test_revoked_person_loses_every_route_with_the_session_still_valid(self):
        self.role = None
        self.refused(self.routes, (403, 404))

    def test_missing_and_expired_sessions_are_refused(self):
        self.refused(self.routes, (401,), token=None)
        self.refused(self.routes, (401,), token='expired')

    def test_viewer_cannot_write_anywhere(self):
        self.role = 'viewer'
        allowed = ROLE_CHECKED_BY_SERVICE | OWN_STATE
        self.assertLessEqual(allowed, set(self.routes))
        self.refused([r for r in self.routes if r[0] in WRITES and r not in allowed], (403,))

    def test_the_owner_passes_authorization_on_the_same_requests(self):
        """Without this control, a wrong fixture could make every refusal above look right."""
        for method, path in self.routes:
            with self.subTest(route=method + ' ' + path):
                response = self.send(method, path)
                # Either the private service was called or the fixture's content was refused after the gate.
                self.assertTrue(self.private.reached or response.status_code == 400, response.text)


if __name__ == '__main__':
    unittest.main()
