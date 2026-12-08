"""Authenticated route, persistent store and signed Slack OIDC fixture."""
import tempfile
import time
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
import jwt

from backend.app import create_app
from backend.platform import Settings
from backend.slack_actor_binding_routes import SlackActorBindingFactory
from backend.slack_oidc import SlackOidcVerifier
from backend import test_slack_actor_binding_routes as routes
from backend import test_slack_oidc as oidc


class SlackSignedBindingIntegrationTests(unittest.TestCase):
    def test_session_to_verified_oidc_and_revocation(self):
        with tempfile.TemporaryDirectory(dir=Path('/tmp').resolve()) as temporary:
            gateway = routes.Gateway()
            http = oidc.OfflineHttpClient()
            private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            public = private_key.public_key().public_numbers()
            http.jwks_response = oidc.FixtureResponse(200, {'keys': [{
                'kty': 'RSA', 'kid': 'fixture-key', 'use': 'sig', 'alg': 'RS256',
                'n': oidc.b64url(public.n), 'e': oidc.b64url(public.e)}]})
            verifier = SlackOidcVerifier(routes.AUDIENCE, 'fixture-secret',
                'https://doers.test/integrations/oauth/callback', http_client=http)
            factory = SlackActorBindingFactory(Path(temporary) / 'bindings.sqlite',
                {(routes.ORG, routes.AGENT, routes.PROFILE): routes.TEAM}, verifier,
                routes.AUDIENCE, gateway, lambda *_: {'profiles': [{'id': routes.PROFILE, 'available': True}]})
            settings = Settings(mode='supabase', supabase_url='https://test.supabase.co',
                                supabase_key='sb_publishable_testing_only_not_real')
            app = create_app(settings=settings, gateway=gateway, slack_actor_binding_factory=factory)
            with TestClient(app, base_url=routes.ORIGIN) as client:
                path = f'/api/agents/{routes.AGENT}/integrations/slack/actor-binding'
                params = {'organization_id': routes.ORG, 'profile_id': routes.PROFILE}
                headers = {'X-Doers-Client': 'panel', 'Authorization': 'Bearer token-a',
                           'Origin': routes.ORIGIN}
                begin = client.post(path + '/begin', params=params, headers=headers, json={'consent': True})
                self.assertEqual(begin.status_code, 200, begin.text)
                query = parse_qs(urlsplit(begin.json()['authorization_url']).query)
                now = int(time.time())
                token = jwt.encode({'iss': 'https://slack.com', 'aud': routes.AUDIENCE,
                    'exp': now + 300, 'iat': now, 'sub': 'U_PERSON', 'nonce': query['nonce'][0],
                    'https://slack.com/team_id': routes.TEAM, 'https://slack.com/user_id': 'U_PERSON'},
                    private_key, algorithm='RS256', headers={'kid': 'fixture-key'})
                http.token_response = oidc.FixtureResponse(200, {'ok': True, 'id_token': token})
                body = {'consent': True, 'code': 'fixture-one-use-code', 'state': query['state'][0]}
                wrong = client.post(path + '/complete', params=params,
                    headers={**headers, 'Authorization': 'Bearer token-other'}, json=body)
                self.assertEqual(wrong.status_code, 409)
                self.assertEqual(http.calls, [])
                completed = client.post(path + '/complete', params=params, headers=headers, json=body)
                self.assertEqual(completed.json(), {'bound': True})
                self.assertEqual(client.post(path + '/complete', params=params,
                                             headers=headers, json=body).status_code, 409)
                self.assertEqual(client.post(path + '/revoke', params=params,
                                             headers=headers, json={}).json(), {'revoked': True})
                self.assertEqual([call[:2] for call in http.calls], [
                    ('POST', oidc.SLACK_TOKEN_ENDPOINT), ('GET', oidc.SLACK_JWKS_ENDPOINT)])


if __name__ == '__main__':
    unittest.main()
