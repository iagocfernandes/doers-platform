import json
import unittest

import httpx
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.platform import GUSTAVO_ORGANIZATION_ID, Settings, SupabaseGateway

ORG = 'a1000000-0000-4000-8000-000000000001'
OWNER, BIA = 'a0000000-0000-4000-8000-000000000001', 'a0000000-0000-4000-8000-000000000002'
HEADERS = {'Authorization': 'Bearer user-jwt', 'X-Doers-Client': 'panel', 'Origin': 'http://testserver'}
REMOVE = {'role': 'operator', 'status': 'revoked', 'expected_role': 'operator', 'expected_status': 'active'}


class OrganizationPeopleTests(unittest.TestCase):
    def setUp(self):
        self.role, self.outcome, self.rpc_status, self.sent = 'owner', 'changed', 200, []
        self.rows = [self.row(OWNER, 'owner'), self.row(BIA, 'operator')]
        settings = Settings(mode='supabase', supabase_url='https://test.supabase.co', supabase_key='sb_publishable_testing_only',
                            allowed_hosts=('testserver',))
        self.client = TestClient(create_app(settings=settings, gateway=SupabaseGateway(settings, httpx.MockTransport(self.upstream))))
        self.addCleanup(self.client.close)

    def row(self, person, role):
        return {'id': person, 'name': 'Nome', 'email': 'x@example.test', 'role': role, 'status': 'active',
                'changed_at': None, 'changed_by_you': None, 'extra': 'never forwarded'}

    def upstream(self, req):
        self.assertEqual(req.headers['authorization'], 'Bearer user-jwt')
        if req.url.path == '/auth/v1/user':
            return httpx.Response(200, json={'id': OWNER})
        if req.url.path.endswith('/memberships'):
            org = req.url.params['organization_id'].removeprefix('eq.')
            return httpx.Response(200, json=[{'organization_id': org, 'role': self.role}] if self.role else [])
        name = req.url.path.removeprefix('/rest/v1/rpc/')
        self.sent.append((name, json.loads(req.content)))
        return httpx.Response(self.rpc_status, json=self.rows if name == 'organization_people' else self.outcome)

    def change(self, body=REMOVE, person=BIA, org=ORG, headers=HEADERS):
        return self.client.patch(f'/api/organizations/{org}/people/{person}', json=body, headers=headers)

    def people(self):
        return self.client.get(f'/api/organizations/{ORG}/people', headers=HEADERS)

    def test_owner_lists_and_removes_with_the_own_session(self):
        data = self.people().json()
        self.assertEqual([(p['role'], p['you']) for p in data['people']], [('owner', True), ('operator', False)])
        self.assertNotIn('extra', data['people'][0])
        self.assertEqual(self.change().status_code, 200)
        self.assertEqual(self.sent[1], ('organization_person_change', {
            'target_organization_id': ORG, 'target_user_id': BIA, 'expected_role': 'operator', 'expected_status': 'active',
            'new_role': 'operator', 'new_status': 'revoked'}))
        self.outcome = 'unchanged'
        self.assertEqual(self.change().status_code, 200)

    def test_others_are_refused_before_the_database(self):
        for role, status in (('operator', 403), ('viewer', 403), (None, 404)):
            self.role = role
            self.assertEqual((self.people().status_code, self.change().status_code), (status, status))
        self.role = 'owner'
        self.assertEqual(self.change(org=GUSTAVO_ORGANIZATION_ID).status_code, 403)
        self.assertEqual(self.change(headers={**HEADERS, 'Origin': 'https://other.test'}).status_code, 403)
        self.assertEqual(self.client.get(f'/api/organizations/{ORG}/people', headers={'X-Doers-Client': 'panel'}).status_code, 401)
        self.assertEqual(self.sent, [])

    def test_invalid_changes_never_reach_the_database(self):
        for body in ({}, [], REMOVE | {'role': 'owner'}, REMOVE | {'expected_role': 'owner'}, REMOVE | {'status': 'x'},
                     REMOVE | {'role': []}, REMOVE | {'more': 1}):
            self.assertEqual(self.change(body).status_code, 400, body)
        self.assertEqual(self.sent, [])

    def test_refusals_and_failures_are_explicit(self):
        for outcome, status, code in (('missing', 404, 'person_missing'), ('protected', 409, 'owner_protected'),
                                      ('conflict', 409, 'person_changed'), ('other', 503, 'platform_schema'), ([], 503, 'platform_schema')):
            self.outcome = outcome
            result = self.change()
            self.assertEqual((result.status_code, result.json()['detail']['code']), (status, code))
        for upstream, status, code in ((401, 401, 'session_invalid'), (403, 403, 'owner_required'),
                                       (404, 503, 'people_not_configured'), (500, 503, 'platform_unavailable')):
            self.rpc_status = upstream
            result = self.people()
            self.assertEqual((result.status_code, result.json()['detail']['code']), (status, code))
        self.rpc_status, self.rows = 200, [{'id': BIA}]
        self.assertEqual(self.people().status_code, 503)


if __name__ == '__main__':
    unittest.main()
