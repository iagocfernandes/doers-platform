import base64
import hashlib
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.assistant_oauth import AssistantOAuthStore, OAuthError, register_assistant_oauth_routes

USER = '11111111-1111-4111-8111-111111111111'
OTHER = '22222222-2222-4222-8222-222222222222'
ORG = '33333333-3333-4333-8333-333333333333'
AGENT = '44444444-4444-4444-8444-444444444444'
ORIGIN = 'https://doers.example'
REDIRECT = 'http://127.0.0.1:53421/callback'
VERIFIER = 'v' * 64
CHALLENGE = base64.urlsafe_b64encode(hashlib.sha256(VERIFIER.encode()).digest()).decode().rstrip('=')
PROFILES = [{'agent_id': AGENT, 'profile_id': 'steve'}]
HEADERS = {'Origin': ORIGIN, 'X-Doers-Client': 'panel'}


class OAuthStoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.now = 1800000000
        self.path = Path(self.tmp.name) / 'oauth.sqlite3'
        self.store = AssistantOAuthStore(self.path, ORIGIN, clock=lambda: self.now)
        self.client = self.store.register(dict(client_name='Codex', redirect_uris=[REDIRECT]))['client_id']

    def request(self, **overrides):
        return self.store.authorize(dict(client_id=self.client, redirect_uri=REDIRECT, response_type='code',
                                         code_challenge=CHALLENGE, code_challenge_method='S256', state='opaque-state',
                                         resource=self.store.resource, scope='agents:read agents:write', **overrides))

    def code(self, *, profiles=PROFILES, scopes=None):
        handle = self.request()
        result = self.store.consent(handle, USER, ORG, profiles, scopes or ['agents:read'], True)
        query = parse_qs(urlsplit(result['redirect_uri']).query)
        self.assertEqual(query['state'], ['opaque-state'])
        self.assertEqual(query['iss'], [ORIGIN])
        return query['code'][0]

    def exchange(self, code, **overrides):
        data = dict(grant_type='authorization_code', code=code, client_id=self.client,
                    redirect_uri=REDIRECT, code_verifier=VERIFIER, resource=self.store.resource)
        data.update(overrides)
        return self.store.exchange(data)

    def refresh(self, token, **overrides):
        data = dict(grant_type='refresh_token', refresh_token=token, client_id=self.client)
        data.update(overrides)
        return self.store.exchange(data)

    def test_durable_scoped_grant_and_no_cleartext_credentials(self):
        code = self.code()
        tokens = self.exchange(code)
        grant = self.store.validate_access(tokens['access_token'])
        self.assertEqual(grant['user_id'], USER)
        self.assertEqual(grant['organization_id'], ORG)
        self.assertEqual(grant['profiles'], PROFILES)
        self.assertEqual(grant['scopes'], ['agents:read'])
        restarted = AssistantOAuthStore(self.path, ORIGIN, clock=lambda: self.now)
        self.assertEqual(restarted.validate_access(tokens['access_token']), grant)
        raw = self.path.read_bytes()
        for secret in (code, tokens['access_token'], tokens['refresh_token'], VERIFIER):
            self.assertNotIn(secret.encode(), raw)
        self.assertEqual(os.stat(self.path).st_mode & 0o777, 0o600)
        with self.assertRaises(ValueError):
            AssistantOAuthStore(self.path, 'https://different.example')

    def test_pkce_client_redirect_and_resource_bound(self):
        code = self.code()
        for changes in ({'code_verifier': 'x' * 64}, {'client_id': 'different'},
                        {'redirect_uri': 'http://127.0.0.1:9/callback'}, {'resource': ORIGIN + '/other'},
                        {'code_verifier': ''}, {'scope': 'agents:read agents:write'}):
            with self.subTest(changes=changes), self.assertRaises(OAuthError):
                self.exchange(code, **changes)
        self.assertIn('access_token', self.exchange(code))

    def test_code_one_use_and_replay_revokes_issued_family(self):
        code = self.code()
        tokens = self.exchange(code)
        with self.assertRaises(OAuthError):
            self.exchange(code)
        with self.assertRaises(OAuthError):
            self.store.validate_access(tokens['access_token'])

    def test_refresh_rotation_and_replay_revokes_new_tokens(self):
        first = self.exchange(self.code())
        second = self.refresh(first['refresh_token'])
        self.assertNotEqual(first['refresh_token'], second['refresh_token'])
        with self.assertRaises(OAuthError):
            self.refresh(first['refresh_token'])
        with self.assertRaises(OAuthError):
            self.refresh(second['refresh_token'])
        with self.assertRaises(OAuthError):
            self.store.validate_access(second['access_token'])

    def test_concurrent_exchange_only_one_succeeds(self):
        code = self.code()
        def attempt(_):
            try:
                return self.exchange(code)
            except OAuthError:
                return None
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(attempt, range(2)))
        self.assertEqual(sum(result is not None for result in results), 1)

    def test_expiration_and_revocation(self):
        tokens = self.exchange(self.code())
        grant = self.store.validate_access(tokens['access_token'])
        self.now += 3601
        with self.assertRaises(OAuthError):
            self.store.validate_access(tokens['access_token'])
        tokens = self.refresh(tokens['refresh_token'])
        with self.assertRaises(OAuthError):
            self.store.revoke_grant(grant['grant_id'], OTHER)
        self.store.revoke_grant(grant['grant_id'], USER)
        self.store.revoke_grant(grant['grant_id'], USER)
        with self.assertRaises(OAuthError):
            self.store.validate_access(tokens['access_token'])
        with self.assertRaises(OAuthError):
            self.refresh(tokens['refresh_token'])
        self.assertEqual(self.store.list_grants(USER)[0]['status'], 'revoked')
        self.assertEqual(self.store.list_grants(OTHER), [])

    def test_usage_requires_explicit_success_and_cannot_restore_revoked_grant(self):
        tokens = self.exchange(self.code())
        grant = self.store.validate_access(tokens['access_token'])
        self.assertIsNone(self.store.list_grants(USER)[0]['last_used_at'])
        self.store.record_use(grant['grant_id'])
        self.assertEqual(self.store.list_grants(USER)[0]['last_used_at'], self.now)
        self.store.revoke_grant(grant['grant_id'], USER)
        self.now += 5
        self.store.record_use(grant['grant_id'])
        record = self.store.list_grants(USER)[0]
        self.assertEqual(record['last_used_at'], self.now - 5)
        self.assertEqual(record['status'], 'revoked')

    def test_token_revocation_bound_to_client(self):
        tokens = self.exchange(self.code())
        self.store.revoke_token(tokens['refresh_token'], 'wrong')
        self.store.validate_access(tokens['access_token'])
        self.store.revoke_token(tokens['refresh_token'], self.client)
        with self.assertRaises(OAuthError):
            self.store.validate_access(tokens['access_token'])

    def test_consent_actor_single_use_scope_and_expiry(self):
        handle = self.request()
        self.store.consent_info(handle, USER)
        with self.assertRaises(OAuthError):
            self.store.consent_info(handle, OTHER)
        with self.assertRaises(OAuthError):
            self.store.consent(handle, OTHER, ORG, None, ['agents:read'], True)
        denied = self.store.consent(handle, USER, None, None, None, False)
        self.assertEqual(parse_qs(urlsplit(denied['redirect_uri']).query)['error'], ['access_denied'])
        with self.assertRaises(OAuthError):
            self.store.consent(handle, USER, ORG, PROFILES, ['agents:read'], True)
        handle = self.request()
        self.now += 601
        with self.assertRaises(OAuthError):
            self.store.consent_info(handle, USER)

    def test_all_profiles_and_selected_profiles_are_explicit(self):
        grant = self.store.validate_access(self.exchange(self.code(profiles=None))['access_token'])
        self.assertIsNone(grant['profiles'])
        for profiles in ([], [{}], [{'agent_id': AGENT}], [{'agent_id': AGENT, 'profile_id': '../root'}],
                         PROFILES * 2, 'all'):
            with self.subTest(profiles=profiles), self.assertRaises(OAuthError):
                self.code(profiles=profiles)

    def test_registration_rejects_unsafe_redirects_and_client_secrets(self):
        for redirect in ('https://good.example/cb#fragment', 'javascript:alert(1)', '//evil.example/callback',
                         'http://evil.example/callback', 'https://user:pass@good.example/cb',
                         'https://good.example/cb?code=existing', 'https://good.example/\ncb',
                         'https://good.example\\@evil.example/cb'):
            with self.subTest(redirect=redirect), self.assertRaises(OAuthError):
                self.store.register(dict(redirect_uris=[redirect]))
        with self.assertRaises(OAuthError):
            self.store.register(dict(redirect_uris=[REDIRECT], token_endpoint_auth_method='private_key_jwt'))

    def test_client_secret_methods_are_hashed_and_enforced(self):
        for method in ('client_secret_post', 'client_secret_basic'):
            registered = self.store.register(dict(redirect_uris=[REDIRECT], token_endpoint_auth_method=method))
            previous = self.client
            self.client = registered['client_id']
            code = self.code()
            with self.assertRaises(OAuthError):
                self.exchange(code)
            data = dict(grant_type='authorization_code', code=code, redirect_uri=REDIRECT, code_verifier=VERIFIER)
            if method == 'client_secret_post':
                data.update(client_id=self.client, client_secret=registered['client_secret'])
                tokens = self.store.exchange(data)
            else:
                basic = base64.b64encode((self.client + ':' + registered['client_secret']).encode()).decode()
                tokens = self.store.exchange(data, 'Basic ' + basic)
            self.store.validate_access(tokens['access_token'])
            self.assertNotIn(registered['client_secret'].encode(), self.path.read_bytes())
            self.client = previous

    def test_authorize_rejects_downgrade_and_unregistered_redirect(self):
        defaults = dict(client_id=self.client, redirect_uri=REDIRECT, response_type='code',
                        code_challenge=CHALLENGE, code_challenge_method='S256')
        for change in ({'code_challenge_method': 'plain'}, {'response_type': 'token'},
                       {'resource': 'https://elsewhere.example/mcp'}, {'scope': 'admin'},
                       {'redirect_uri': 'http://127.0.0.1:123/callback'}):
            with self.subTest(change=change), self.assertRaises(OAuthError):
                self.store.authorize(dict(defaults, **change))
        self.assertTrue(self.store.authorize(defaults))


class OAuthRouteTests(OAuthStoreTests):
    def setUp(self):
        super().setUp()
        self.actor = USER
        self.selections = []
        app = FastAPI()
        def selection(request, organization_id, profiles, scopes):
            self.selections.append((organization_id, profiles, scopes))
        register_assistant_oauth_routes(app, store=self.store,
                                       identity=lambda request: ({'id': self.actor}, 'supabase-session-never-stored'),
                                       authorize_selection=selection)
        self.http = TestClient(app, base_url=ORIGIN)
        self.addCleanup(self.http.close)

    def test_metadata_uses_fixed_origin_and_mcp_resource(self):
        data = self.http.get('/.well-known/oauth-authorization-server', headers={'Host': 'evil.example'}).json()
        self.assertEqual(data['issuer'], ORIGIN)
        self.assertEqual(data['code_challenge_methods_supported'], ['S256'])
        for path in ('/.well-known/oauth-protected-resource', '/.well-known/oauth-protected-resource/mcp'):
            self.assertEqual(self.http.get(path).json()['resource'], ORIGIN + '/mcp')

    def test_routes_end_to_end_with_consent_selection(self):
        auth = self.http.get('/oauth/authorize', params=dict(client_id=self.client, redirect_uri=REDIRECT,
                            response_type='code', code_challenge=CHALLENGE, code_challenge_method='S256'), follow_redirects=False)
        self.assertEqual(auth.status_code, 303)
        handle = auth.headers['location'].split('request_id=')[1]
        info = self.http.get('/api/assistant-connections/consent', params={'request_id': handle}, headers=HEADERS)
        self.assertEqual(info.json()['client_name'], 'Codex')
        approved = self.http.post('/api/assistant-connections/consent', headers=HEADERS,
                                 json=dict(request_id=handle, organization_id=ORG, profiles=PROFILES,
                                           scopes=['agents:read'], approved=True))
        self.assertEqual(approved.status_code, 200, approved.text)
        code = parse_qs(urlsplit(approved.json()['redirect_uri']).query)['code'][0]
        tokens = self.http.post('/oauth/token', data=dict(grant_type='authorization_code', code=code,
                                client_id=self.client, redirect_uri=REDIRECT, code_verifier=VERIFIER))
        self.assertEqual(tokens.status_code, 200, tokens.text)
        self.assertEqual(tokens.headers['cache-control'], 'no-store')
        self.assertEqual(self.selections, [(ORG, PROFILES, ['agents:read'])])
        connections = self.http.get('/api/assistant-connections', headers=HEADERS).json()
        self.assertEqual(connections['mcp_url'], ORIGIN + '/mcp')
        grant_id = connections['connections'][0]['id']
        response = self.http.post('/api/assistant-connections/' + grant_id + '/revoke', headers=HEADERS)
        self.assertEqual(response.json(), {'revoked': True})
        self.assertNotIn(b'supabase-session-never-stored', self.path.read_bytes())

    def test_consent_rejects_csrf_duplicates_and_implicit_all_profiles(self):
        body = dict(request_id=self.request(), organization_id=ORG, profiles=None, scopes=['agents:read'], approved=True)
        for headers in ({}, {'X-Doers-Client': 'panel'}, dict(HEADERS, Origin='https://evil.example')):
            response = self.http.post('/api/assistant-connections/consent', headers=headers, json=body)
            self.assertEqual(response.status_code, 403)
        response = self.http.post('/api/assistant-connections/consent', headers=HEADERS,
                                  json={k: v for k, v in body.items() if k != 'profiles'})
        self.assertEqual(response.status_code, 400)
        response = self.http.post('/oauth/token', headers={'Content-Type': 'application/x-www-form-urlencoded'},
                                  content='grant_type=refresh_token&grant_type=authorization_code')
        self.assertEqual(response.status_code, 400)
        response = self.http.post('/oauth/register', headers={'Content-Type': 'application/json'},
                                  content='{"redirect_uris":[],"redirect_uris":[]}')
        self.assertEqual(response.status_code, 400)
        self.assertEqual(self.selections, [])

    def test_oversized_body_and_registration_rate_limit(self):
        response = self.http.post('/oauth/register', headers={'Content-Type': 'application/json'}, content='x' * 20000)
        self.assertEqual(response.status_code, 413)
        for _ in range(19):
            self.http.post('/oauth/register', json={'redirect_uris': [REDIRECT]})
        self.assertEqual(self.http.post('/oauth/register', json={'redirect_uris': [REDIRECT]}).status_code, 429)
