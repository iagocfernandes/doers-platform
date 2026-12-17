"""Public profile operations keep Auth, tenant, role and same-origin boundaries."""
import unittest
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from backend.app import create_app
from backend import test_platform as fixtures
ORG_A, ORG_B, AGENT_A, AGENT_B = fixtures.ORG_A, fixtures.ORG_B, fixtures.AGENT_A, fixtures.AGENT_B


class ProfilesTransport:
    def __init__(self):
        self.calls = []

    def request(self, operation, organization_id, agent_id, **kwargs):
        self.calls.append((operation, organization_id, agent_id, kwargs))
        return {'profiles': [{'id': 'default', 'name': 'Steve', 'soul': 'Private tenant instructions',
                              'capabilities': {'edit': True}}],
                'revision': 'a' * 64, 'capabilities': {'edit': True, 'create': True, 'integrations': True}}


class ProfileAPITests(unittest.TestCase):
    def setUp(self):
        self.base = fixtures.PlatformTests()
        self.base.setUp()
        self.transport = ProfilesTransport()
        original = self.base.upstream
        def upstream(request):
            response = original(request)
            if request.url.path == '/rest/v1/memberships' and response.status_code == 200 and request.headers['authorization'] == 'Bearer token-a':
                return httpx.Response(200, json=[dict(row, role='owner') for row in response.json()])
            return response
        self.base.gateway.transport = httpx.MockTransport(upstream)
        self.client = TestClient(create_app(settings=self.base.settings, gateway=self.base.gateway,
                                            bindings=self.base.bindings, operations=self.transport),
                                 base_url='http://127.0.0.1:4187')
        self.url = '/api/agents/' + AGENT_A + '/profiles?organization_id=' + ORG_A
        self.headers = self.base.headers() | {'Origin': 'http://127.0.0.1:4187'}

    def tearDown(self):
        self.client.close()
        self.base.tearDown()

    def test_owner_mutations_are_bound_to_verified_identity(self):
        body = {'revision': 'a' * 64, 'idempotency_key': str(uuid4()), 'name': 'Useful agent'}
        for method, path, expected in [('POST', self.url, 'profiles_create'),
                                       ('PATCH', self.url.replace('/profiles?', '/profiles/default?'), 'profiles_patch'),
                                       ('POST', self.url.replace('/profiles?', '/profiles/visibility?'), 'profiles_visibility')]:
            response = self.client.request(method, path, json=body, headers=self.headers)
            self.assertEqual(response.status_code, 200, response.text)
            call = self.transport.calls[-1]
            self.assertEqual(call[:3], (expected, ORG_A, AGENT_A))
            self.assertEqual(call[3]['actor_id'], 'a0000000-0000-0000-0000-000000000001')
            self.assertEqual(call[3]['body'], body)

    def test_viewer_reads_but_cannot_edit(self):
        path = self.url.replace(AGENT_A, AGENT_B).replace(ORG_A, ORG_B)
        headers = self.base.headers('token-b') | {'Origin': 'http://127.0.0.1:4187'}
        response = self.client.get(path, headers=headers)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(all(value is False for value in response.json()['capabilities'].values()))
        self.assertFalse(response.json()['profiles'][0]['capabilities']['edit'])
        before = len(self.transport.calls)
        response = self.client.post(path, json={'name': 'No permission'}, headers=headers)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(len(self.transport.calls), before)

    def test_owner_only_binding_does_not_send_profiles_to_other_roles(self):
        restricted = self.base.bindings._owner_only_profiles
        restricted.update({(ORG_A, AGENT_A), (ORG_B, AGENT_B)})
        before = len(self.transport.calls)
        other = self.url.replace(AGENT_A, AGENT_B).replace(ORG_A, ORG_B)
        headers = self.base.headers('token-b') | {'Origin': 'http://127.0.0.1:4187'}
        self.assertEqual(self.client.get(other, headers=headers).status_code, 403)
        self.assertEqual(len(self.transport.calls), before)
        self.assertEqual(self.client.get(self.url, headers=self.headers).status_code, 200)

        owner_transport = self.base.gateway.transport
        def as_operator(request):
            response = owner_transport.handle_request(request)
            if request.url.path == '/rest/v1/memberships' and response.status_code == 200:
                return httpx.Response(200, json=[dict(row, role='operator') for row in response.json()])
            return response
        self.base.gateway.transport = httpx.MockTransport(as_operator)
        before = len(self.transport.calls)
        target = self.url.replace('/profiles?', '/profiles/default?')
        self.assertEqual(self.client.get(self.url, headers=self.headers).status_code, 403)
        response = self.client.patch(target, json={'name': 'Operator edit'}, headers=self.headers)
        self.assertEqual(response.status_code, 403)
        self.assertEqual(len(self.transport.calls), before)

    def test_auth_scope_same_origin_and_private_verbs(self):
        for path in [self.url.replace(ORG_A, ORG_B), self.url.replace(AGENT_A, AGENT_B)]:
            self.assertEqual(self.client.get(path, headers=self.headers).status_code, 404)
        self.assertEqual(self.client.get(self.url, headers={'X-Doers-Client': 'panel'}).status_code, 401)
        self.assertEqual(self.client.post(self.url, json={}, headers=self.headers | {'Origin': 'https://other.example'}).status_code, 403)
        self.assertEqual(self.client.post(self.url, json={}, headers=self.base.headers()).status_code, 400)
        self.assertEqual(self.client.get('/api/agents/' + AGENT_A + '/profiles_runtime?organization_id=' + ORG_A, headers=self.headers).status_code, 404)
        self.assertEqual(self.client.patch(self.url.replace('/profiles?', '/profiles/default?'), json={'soul': 'x' * 17000}, headers=self.headers).status_code, 400)


if __name__ == '__main__':
    unittest.main()
