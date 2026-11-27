"""Cryptographically signed, network-free tests for Slack OIDC verification."""
import json
import unittest
from urllib.parse import parse_qs, urlsplit

from cryptography.hazmat.primitives.asymmetric import rsa
import jwt

from backend.slack_oidc import (
    MAX_HTTP_RESPONSE_BYTES,
    SLACK_AUTHORIZE_ENDPOINT,
    SLACK_ISSUER,
    SLACK_JWKS_ENDPOINT,
    SLACK_SCOPES,
    SLACK_TOKEN_ENDPOINT,
    SlackOidcVerificationError,
    SlackOidcVerifier,
)


CLIENT_ID = 'slack-client-fixture'
CLIENT_SECRET = 'private-client-secret-fixture'
REDIRECT_URI = 'https://doers.example/api/integrations/slack/oidc/callback'
NOW = 1_800_000_000
TEAM = 'T_FIXTURE'
USER = 'U_FIXTURE'
NONCE = 'nonce-from-binding-store'
KID = 'fixture-rsa-key'


def b64url(number):
    size = (number.bit_length() + 7) // 8
    return jwt.utils.base64url_encode(number.to_bytes(size, 'big')).decode('ascii')


class FixtureResponse:
    def __init__(self, status, value=None, *, content=None):
        self.status_code = status
        self.content = (json.dumps(value, separators=(',', ':')).encode('utf-8')
                        if content is None else content)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False

    def iter_bytes(self):
        for offset in range(0, len(self.content), 4096):
            yield self.content[offset:offset + 4096]


class OfflineHttpClient:
    def __init__(self):
        self.calls = []
        self.token_response = None
        self.jwks_response = None

    def stream(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        response = self.token_response if method == 'POST' else self.jwks_response
        if response is None:
            raise AssertionError('No offline HTTP fixture')
        return response


class SlackOidcVerifierTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        numbers = cls.private_key.public_key().public_numbers()
        cls.jwk = {
            'kty': 'RSA', 'kid': KID, 'use': 'sig', 'alg': 'RS256',
            'n': b64url(numbers.n), 'e': b64url(numbers.e),
        }
        cls.other_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        other = cls.other_key.public_key().public_numbers()
        cls.other_jwk = {
            'kty': 'RSA', 'kid': 'rotated-rsa-key', 'use': 'sig', 'alg': 'RS256',
            'n': b64url(other.n), 'e': b64url(other.e),
        }

    def setUp(self):
        self.http = OfflineHttpClient()
        self.verifier = SlackOidcVerifier(
            CLIENT_ID, CLIENT_SECRET, REDIRECT_URI,
            http_client=self.http, clock=lambda: NOW)
        self.http.jwks_response = FixtureResponse(200, {'keys': [self.jwk]})

    def token(self, headers=None, key=None, **changes):
        claims = {
            'iss': SLACK_ISSUER,
            'aud': CLIENT_ID,
            'exp': NOW + 300,
            'iat': NOW - 5,
            'sub': USER,
            'nonce': NONCE,
            'https://slack.com/team_id': TEAM,
            'https://slack.com/user_id': USER,
        }
        claims.update(changes)
        return jwt.encode(claims, key or self.private_key, algorithm='RS256',
                          headers=headers or {'kid': KID, 'typ': 'JWT'})

    def verify(self, token=None):
        self.http.token_response = FixtureResponse(
            200, {'ok': True, 'token_type': 'Bearer',
                  'id_token': token or self.token()})
        return self.verifier.verify(
            {'code': 'one-use-code-fixture'},
            issuer=SLACK_ISSUER, audience=CLIENT_ID)

    def assert_rejected(self, callable_, *args, **kwargs):
        with self.assertRaisesRegex(SlackOidcVerificationError,
                                    '^Slack OIDC verification failed$'):
            callable_(*args, **kwargs)

    def test_authorization_url_uses_fixed_endpoint_and_store_state_nonce(self):
        result = self.verifier.authorization_url(
            state='state-from-binding-store', nonce=NONCE)
        parsed = urlsplit(result)
        self.assertEqual(f'{parsed.scheme}://{parsed.netloc}{parsed.path}',
                         SLACK_AUTHORIZE_ENDPOINT)
        self.assertEqual(parse_qs(parsed.query), {
            'response_type': ['code'],
            'client_id': [CLIENT_ID],
            'scope': [SLACK_SCOPES],
            'redirect_uri': [REDIRECT_URI],
            'state': ['state-from-binding-store'],
            'nonce': [NONCE],
        })
        self.assertEqual(self.http.calls, [])
        with self.assertRaisesRegex(ValueError, 'authorization request'):
            self.verifier.authorization_url(
                state='state-from-binding-store', nonce=NONCE,
                redirect_uri='https://attacker.example/callback')

    def test_signed_token_is_exchanged_and_normalized_without_secret_output(self):
        proof = self.verify()
        self.assertEqual(proof, {
            'verified': True,
            'signature_valid': True,
            'issuer': SLACK_ISSUER,
            'audience': CLIENT_ID,
            'nonce': NONCE,
            'expires_at': NOW + 300,
            'team_id': TEAM,
            'subject': USER,
            'user_id': USER,
        })
        self.assertEqual([call[:2] for call in self.http.calls], [
            ('POST', SLACK_TOKEN_ENDPOINT), ('GET', SLACK_JWKS_ENDPOINT)])
        request = self.http.calls[0][2]
        self.assertEqual(request['data'], {
            'client_id': CLIENT_ID,
            'client_secret': CLIENT_SECRET,
            'code': 'one-use-code-fixture',
            'redirect_uri': REDIRECT_URI,
        })
        self.assertIs(request['follow_redirects'], False)
        self.assertIs(self.http.calls[1][2]['follow_redirects'], False)
        self.assertNotIn(CLIENT_SECRET, json.dumps(proof))

    def test_invalid_signature_kid_remote_key_headers_and_ambiguous_jwk_fail(self):
        self.assert_rejected(self.verify, self.token(key=self.other_key))
        self.assert_rejected(self.verify, self.token(headers={'kid': 'unknown-key'}))
        for remote_header in ({'kid': KID, 'jku': 'https://attacker.example/keys'},
                              {'kid': KID, 'x5u': 'https://attacker.example/cert'}):
            with self.subTest(header=remote_header):
                self.http.calls.clear()
                self.assert_rejected(self.verify, self.token(headers=remote_header))
                self.assertEqual([call[0] for call in self.http.calls], ['POST'])
        self.http.jwks_response = FixtureResponse(
            200, {'keys': [self.jwk, dict(self.jwk)]})
        self.assert_rejected(self.verify)

    def test_jwks_is_refetched_for_key_rotation(self):
        self.verify()
        self.http.jwks_response = FixtureResponse(200, {'keys': [self.other_jwk]})
        rotated = self.token(
            key=self.other_key, headers={'kid': 'rotated-rsa-key', 'typ': 'JWT'})
        proof = self.verify(rotated)
        self.assertEqual(proof['user_id'], USER)
        self.assertEqual([call[1] for call in self.http.calls].count(
            SLACK_JWKS_ENDPOINT), 2)

    def test_issuer_audience_expiry_iat_nonce_and_slack_claims_are_required(self):
        invalid_claims = (
            {'iss': 'https://attacker.example'},
            {'aud': 'other-client'},
            {'exp': NOW},
            {'iat': NOW + 61},
            {'nbf': NOW + 61},
            {'nbf': 'not-an-integer'},
            {'nonce': ''},
            {'sub': 'U_OTHER'},
            {'https://slack.com/team_id': ''},
            {'https://slack.com/user_id': ''},
        )
        for changes in invalid_claims:
            with self.subTest(changes=changes):
                self.http.calls.clear()
                self.assert_rejected(self.verify, self.token(**changes))

    def test_redirects_errors_and_oversized_responses_never_continue(self):
        for response in (
                FixtureResponse(302, {'location': 'https://attacker.example'}),
                FixtureResponse(200, {'ok': False, 'error': 'invalid_code'}),
                FixtureResponse(200, content=b'x' * (MAX_HTTP_RESPONSE_BYTES + 1))):
            with self.subTest(status=response.status_code,
                              size=len(response.content)):
                self.http.calls.clear()
                self.http.token_response = response
                self.assert_rejected(
                    self.verifier.verify, {'code': 'one-use-code-fixture'},
                    issuer=SLACK_ISSUER, audience=CLIENT_ID)
                self.assertEqual([call[0] for call in self.http.calls], ['POST'])
        self.http.token_response = FixtureResponse(
            200, {'ok': True, 'id_token': self.token()})
        self.http.jwks_response = FixtureResponse(
            302, {'location': 'https://attacker.example/keys'})
        self.assert_rejected(
            self.verifier.verify, {'code': 'one-use-code-fixture'},
            issuer=SLACK_ISSUER, audience=CLIENT_ID)

    def test_configuration_and_callback_shape_are_fixed(self):
        for redirect in ('http://doers.example/callback',
                         'https://user@doers.example/callback',
                         'https://doers.example/callback#fragment'):
            with self.subTest(redirect=redirect), self.assertRaisesRegex(
                    ValueError, 'configuration'):
                SlackOidcVerifier(CLIENT_ID, CLIENT_SECRET, redirect,
                                  http_client=self.http)
        for response, issuer, audience in (
                ({'code': 'x', 'id_token': 'untrusted'}, SLACK_ISSUER, CLIENT_ID),
                ({'code': 'x'}, 'https://attacker.example', CLIENT_ID),
                ({'code': 'x'}, SLACK_ISSUER, 'other-client')):
            with self.subTest(response=response, issuer=issuer, audience=audience):
                self.assert_rejected(self.verifier.verify, response,
                                     issuer=issuer, audience=audience)


if __name__ == '__main__':
    unittest.main()
