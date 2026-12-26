import json
import unittest

import httpx
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.platform import GUSTAVO_ORGANIZATION_ID, Settings, SupabaseGateway

ORG = 'a1000000-0000-4000-8000-000000000001'
OWNER, INVITE = 'a0000000-0000-4000-8000-000000000001', 'a2000000-0000-4000-8000-000000000001'
LINK = 'ab' * 32
PANEL = {'X-Doers-Client': 'panel', 'Origin': 'http://testserver'}
HEADERS = {**PANEL, 'Authorization': 'Bearer user-jwt'}
BIA = {'email': ' Bia@Example.test ', 'role': 'operator'}
URL = f'/api/organizations/{ORG}/invites'


class OrganizationInviteTests(unittest.TestCase):
    def setUp(self):
        self.role, self.rpc_status, self.sent = 'owner', 200, []
        self.answers = {
            'organization_invites': [{'id': INVITE, 'email': 'bia@example.test', 'role': 'operator', 'created_at': 'x',
                                      'expires_at': 'y', 'expired': False, 'token_sha256': 'never forwarded'}],
            'organization_invite_create': [{'outcome': 'created', 'token': LINK}],
            'organization_invite_cancel': 'cancelled',
            'organization_invite_preview': [{'organization_name': 'Empresa', 'email': 'bia@example.test', 'role': 'operator', 'expires_at': 'y'}],
            'organization_invite_accept': [{'outcome': 'accepted', 'organization_id': ORG}]}
        settings = Settings(mode='supabase', supabase_url='https://test.supabase.co', supabase_key='sb_publishable_testing_only',
                            allowed_hosts=('testserver',))
        self.client = TestClient(create_app(settings=settings, gateway=SupabaseGateway(settings, httpx.MockTransport(self.upstream))))
        self.addCleanup(self.client.close)

    def upstream(self, req):
        if req.url.path == '/auth/v1/user':
            return httpx.Response(200, json={'id': OWNER})
        if req.url.path.endswith('/memberships'):
            org = req.url.params['organization_id'].removeprefix('eq.')
            return httpx.Response(200, json=[{'organization_id': org, 'role': self.role}] if self.role else [])
        name = req.url.path.removeprefix('/rest/v1/rpc/')
        self.sent.append((name, req.headers.get('authorization'), json.loads(req.content)))
        return httpx.Response(self.rpc_status, json=self.answers.get(name))

    def post(self, path, body, headers=HEADERS):
        return self.client.post(path, json=body, headers=headers)

    def outcome(self, response):
        return response.status_code, response.json()['detail']['code']

    def test_owner_invites_lists_and_cancels_with_the_own_session(self):
        made = self.post(URL, BIA)
        self.assertEqual((made.status_code, made.json()), (200, {'organization_id': ORG, 'email': 'bia@example.test', 'role': 'operator', 'token': LINK}))
        self.assertEqual(self.sent, [('organization_invite_create', 'Bearer user-jwt', {
            'target_organization_id': ORG, 'invited_email': 'bia@example.test', 'invited_role': 'operator'})])
        listed = self.client.get(URL, headers=HEADERS).json()
        self.assertEqual(set(listed['invites'][0]), {'id', 'email', 'role', 'created_at', 'expires_at', 'expired'})
        self.assertEqual(self.post(f'{URL}/{INVITE}/cancel', {}).json(), listed)
        self.assertEqual(self.sent[2][2], {'target_organization_id': ORG, 'target_invite_id': INVITE})

    def test_others_are_refused_before_the_database(self):
        def answers():
            return {self.client.get(URL, headers=HEADERS).status_code, self.post(URL, BIA).status_code,
                    self.post(f'{URL}/{INVITE}/cancel', {}).status_code}
        for role, status in (('operator', 403), ('viewer', 403), (None, 404)):
            self.role = role
            self.assertEqual(answers(), {status})
        self.role = 'owner'
        self.assertEqual(self.post(f'/api/organizations/{GUSTAVO_ORGANIZATION_ID}/invites', BIA).status_code, 403)
        self.assertEqual(self.post(URL, BIA, {**HEADERS, 'Origin': 'https://other.test'}).status_code, 403)
        self.assertEqual(self.post('/api/invites/preview', {'token': LINK}, {**PANEL, 'Origin': 'https://other.test'}).status_code, 403)
        self.assertEqual(self.post(URL, BIA, PANEL).status_code, 401)
        self.assertEqual(self.post('/api/invites/accept', {'token': LINK}, PANEL).status_code, 401)
        self.assertEqual(self.sent, [])

    def test_invalid_requests_never_reach_the_database(self):
        for body in ({}, [], BIA | {'role': 'owner'}, BIA | {'role': []}, BIA | {'email': 'x'}, BIA | {'email': 1},
                     BIA | {'email': 'a@b.c' * 60}, BIA | {'more': 1}):
            self.assertEqual(self.post(URL, body).status_code, 400, body)
        self.assertEqual(self.post(f'{URL}/{INVITE}/cancel', {'x': 1}).status_code, 400)
        for path in ('/api/invites/preview', '/api/invites/accept'):
            for token in ('', 'x', LINK.upper(), LINK + '\n', 1, None):
                self.assertEqual(self.outcome(self.post(path, {'token': token})), (404, 'invite_invalid'), token)
        self.assertEqual(self.sent, [])

    def test_the_link_opens_without_a_session_and_is_accepted_with_one(self):
        # A session of another account in the same browser is not used to read the link.
        seen = self.post('/api/invites/preview', {'token': LINK}, PANEL)
        self.assertEqual((seen.status_code, seen.json()['organization_name']), (200, 'Empresa'))
        self.assertEqual(self.post('/api/invites/accept', {'token': LINK}).json(), {'organization_id': ORG})
        self.assertEqual(self.sent, [('organization_invite_preview', None, {'token': LINK}),
                                     ('organization_invite_accept', 'Bearer user-jwt', {'token': LINK})])

    def test_refusals_and_failures_are_explicit(self):
        cases = [('organization_invite_create', URL, BIA, [
                    ('member', 409, 'already_member'), ('removed', 409, 'person_removed'), ('limit', 409, 'invite_limit'),
                    ('created', 503, 'platform_schema'), ('other', 503, 'platform_schema')]),
                 ('organization_invite_accept', '/api/invites/accept', {'token': LINK}, [
                    ('invalid', 404, 'invite_invalid'), ('other_account', 409, 'invite_other_account'), ('other', 503, 'platform_schema')])]
        for name, path, body, outcomes in cases:
            for outcome, status, code in outcomes:
                self.answers[name] = [{'outcome': outcome, 'token': None, 'organization_id': None}]
                self.assertEqual(self.outcome(self.post(path, body)), (status, code))
        for answer, status, code in (('accepted', 409, 'invite_accepted'), ('missing', 404, 'invite_missing'), ([], 503, 'platform_schema')):
            self.answers['organization_invite_cancel'] = answer
            self.assertEqual(self.outcome(self.post(f'{URL}/{INVITE}/cancel', {})), (status, code))
        self.answers['organization_invite_preview'] = []
        self.assertEqual(self.outcome(self.post('/api/invites/preview', {'token': LINK}, PANEL)), (404, 'invite_invalid'))
        for upstream, status, code in ((404, 503, 'invites_not_configured'), (401, 503, 'platform_unavailable'), (500, 503, 'platform_unavailable')):
            self.rpc_status = upstream
            self.assertEqual(self.outcome(self.post('/api/invites/preview', {'token': LINK}, PANEL)), (status, code))
        self.rpc_status = 404
        self.assertEqual(self.outcome(self.client.get(URL, headers=HEADERS)), (503, 'invites_not_configured'))
        self.assertEqual(self.outcome(self.client.get(f'/api/organizations/{ORG}/people', headers=HEADERS)), (503, 'people_not_configured'))


if __name__ == '__main__':
    unittest.main()
