"""Strict Slack OpenID Connect verifier with injectable offline HTTP.

The live verifier only contacts Slack's fixed token and JWKS endpoints. Client
credentials and the callback URI are supplied by private server configuration.
"""
from base64 import urlsafe_b64decode
import json
import re
import time
from urllib.parse import urlencode, urlsplit

import httpx
import jwt


SLACK_ISSUER = 'https://slack.com'
SLACK_AUTHORIZE_ENDPOINT = 'https://slack.com/openid/connect/authorize'
SLACK_TOKEN_ENDPOINT = 'https://slack.com/api/openid.connect.token'
SLACK_JWKS_ENDPOINT = 'https://slack.com/openid/connect/keys'
SLACK_SCOPES = 'openid profile'

MAX_CODE_BYTES = 2048
MAX_ID_TOKEN_BYTES = 16 * 1024
MAX_HTTP_RESPONSE_BYTES = 256 * 1024
MAX_JWKS_KEYS = 16
MAX_IDENTIFIER_BYTES = 256
MAX_TOKEN_LIFETIME = 24 * 60 * 60
MAX_CLOCK_SKEW = 60
HTTP_TIMEOUT_SECONDS = 5.0

_SAFE_VALUE = re.compile(r'[A-Za-z0-9._~:/+-]+\Z')
_SLACK_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z')


class SlackOidcVerificationError(ValueError):
    """A deliberately non-specific, fail-closed verification failure."""


def _bounded_text(value, maximum, *, safe=False):
    if not isinstance(value, str):
        return False
    try:
        size = len(value.encode('utf-8'))
    except UnicodeError:
        return False
    return 1 <= size <= maximum and (not safe or _SAFE_VALUE.fullmatch(value) is not None)


def _redirect_uri(value):
    if not _bounded_text(value, 2048):
        return None
    parsed = urlsplit(value)
    if (parsed.scheme != 'https' or not parsed.netloc or parsed.username is not None
            or parsed.password is not None or parsed.fragment):
        return None
    return value


def _json_content(status_code, content):
    if status_code != 200:
        raise SlackOidcVerificationError('Slack OIDC verification failed')
    if not isinstance(content, bytes) or len(content) > MAX_HTTP_RESPONSE_BYTES:
        raise SlackOidcVerificationError('Slack OIDC verification failed')
    try:
        value = json.loads(content)
    except (UnicodeDecodeError, json.JSONDecodeError, TypeError, ValueError):
        raise SlackOidcVerificationError('Slack OIDC verification failed') from None
    if not isinstance(value, dict):
        raise SlackOidcVerificationError('Slack OIDC verification failed')
    return value


def _json_request(client, method, url, **kwargs):
    """Read at most the configured bound, before a response is accumulated."""
    try:
        stream = client.stream(method, url, follow_redirects=False, **kwargs)
        with stream as response:
            content = bytearray()
            for chunk in response.iter_bytes():
                content.extend(chunk)
                if len(content) > MAX_HTTP_RESPONSE_BYTES:
                    raise SlackOidcVerificationError('Slack OIDC verification failed')
            return _json_content(response.status_code, bytes(content))
    except SlackOidcVerificationError:
        raise
    except Exception:
        raise SlackOidcVerificationError('Slack OIDC verification failed') from None


def _b64url_integer(value):
    if not _bounded_text(value, 2048, safe=True):
        raise SlackOidcVerificationError('Slack OIDC verification failed')
    try:
        raw = urlsafe_b64decode(value + '=' * (-len(value) % 4))
    except (ValueError, TypeError):
        raise SlackOidcVerificationError('Slack OIDC verification failed') from None
    if not raw:
        raise SlackOidcVerificationError('Slack OIDC verification failed')
    return int.from_bytes(raw, 'big')


class SlackOidcVerifier:
    """Exchange a Slack authorization code and validate its signed ID token."""

    def __init__(self, client_id, client_secret, redirect_uri, *, http_client=None,
                 clock=None):
        if (not _bounded_text(client_id, MAX_IDENTIFIER_BYTES, safe=True)
                or not _bounded_text(client_secret, 1024)
                or _redirect_uri(redirect_uri) is None
                or http_client is not None
                and not callable(getattr(http_client, 'stream', None))
                or clock is not None and not callable(clock)):
            raise ValueError('Invalid Slack OIDC verifier configuration')
        self.client_id = client_id
        self._client_secret = client_secret
        self.redirect_uri = redirect_uri
        self._owns_client = http_client is None
        self._http = http_client or httpx.Client(
            follow_redirects=False,
            timeout=httpx.Timeout(HTTP_TIMEOUT_SECONDS),
            headers={'Accept': 'application/json'},
            trust_env=False,
        )
        self._clock = clock or time.time

    def close(self):
        if self._owns_client:
            self._http.close()

    def authorization_url(self, *, state, nonce, redirect_uri=None):
        """Build the fixed authorize URL using store-issued state and nonce."""
        callback = self.redirect_uri if redirect_uri is None else redirect_uri
        if (callback != self.redirect_uri
                or not _bounded_text(state, MAX_IDENTIFIER_BYTES, safe=True)
                or not _bounded_text(nonce, MAX_IDENTIFIER_BYTES, safe=True)):
            raise ValueError('Invalid Slack OIDC authorization request')
        parameters = {
            'response_type': 'code',
            'client_id': self.client_id,
            'scope': SLACK_SCOPES,
            'redirect_uri': self.redirect_uri,
            'state': state,
            'nonce': nonce,
        }
        return f'{SLACK_AUTHORIZE_ENDPOINT}?{urlencode(parameters)}'

    def verify(self, authorization_response, *, issuer, audience):
        """Return the normalized proof expected by SlackActorBindingStore."""
        if (issuer != SLACK_ISSUER or audience != self.client_id
                or not isinstance(authorization_response, dict)
                or set(authorization_response) != {'code'}
                or not _bounded_text(authorization_response.get('code'), MAX_CODE_BYTES)):
            raise SlackOidcVerificationError('Slack OIDC verification failed')
        try:
            token_body = _json_request(
                self._http, 'POST', SLACK_TOKEN_ENDPOINT,
                data={
                    'client_id': self.client_id,
                    'client_secret': self._client_secret,
                    'code': authorization_response['code'],
                    'redirect_uri': self.redirect_uri,
                },
                headers={'Accept': 'application/json'},
            )
            if token_body.get('ok') is False:
                raise SlackOidcVerificationError('Slack OIDC verification failed')
            id_token = token_body.get('id_token')
            if not _bounded_text(id_token, MAX_ID_TOKEN_BYTES):
                raise SlackOidcVerificationError('Slack OIDC verification failed')
            header = jwt.get_unverified_header(id_token)
            if (not isinstance(header, dict) or header.get('alg') != 'RS256'
                    or not _bounded_text(header.get('kid'), MAX_IDENTIFIER_BYTES, safe=True)
                    or header.get('typ') not in (None, 'JWT')
                    or 'jku' in header or 'x5u' in header):
                raise SlackOidcVerificationError('Slack OIDC verification failed')

            jwks = _json_request(
                self._http, 'GET', SLACK_JWKS_ENDPOINT,
                headers={'Accept': 'application/json'},
            )
            keys = jwks.get('keys')
            if not isinstance(keys, list) or not 1 <= len(keys) <= MAX_JWKS_KEYS:
                raise SlackOidcVerificationError('Slack OIDC verification failed')
            candidates = [key for key in keys if isinstance(key, dict)
                          and key.get('kid') == header['kid']]
            if len(candidates) != 1:
                raise SlackOidcVerificationError('Slack OIDC verification failed')
            jwk = candidates[0]
            if (jwk.get('kty') != 'RSA' or jwk.get('alg') not in (None, 'RS256')
                    or jwk.get('use') not in (None, 'sig')):
                raise SlackOidcVerificationError('Slack OIDC verification failed')
            modulus = _b64url_integer(jwk.get('n'))
            exponent = _b64url_integer(jwk.get('e'))
            if modulus.bit_length() < 2048 or exponent < 3 or exponent % 2 == 0:
                raise SlackOidcVerificationError('Slack OIDC verification failed')
            key = jwt.PyJWK.from_dict(jwk, algorithm='RS256').key
            claims = jwt.decode(
                id_token,
                key=key,
                algorithms=['RS256'],
                issuer=SLACK_ISSUER,
                audience=self.client_id,
                options={
                    'require': ['iss', 'aud', 'exp', 'iat', 'sub', 'nonce',
                                'https://slack.com/team_id',
                                'https://slack.com/user_id'],
                    'verify_exp': False,
                    'verify_iat': False,
                    'verify_nbf': False,
                },
            )
            return self._proof(claims)
        except SlackOidcVerificationError:
            raise
        except Exception:
            raise SlackOidcVerificationError('Slack OIDC verification failed') from None

    def _proof(self, claims):
        now = int(self._clock())
        exp = claims.get('exp')
        iat = claims.get('iat')
        nbf = claims.get('nbf')
        subject = claims.get('sub')
        nonce = claims.get('nonce')
        team_id = claims.get('https://slack.com/team_id')
        user_id = claims.get('https://slack.com/user_id')
        if (claims.get('iss') != SLACK_ISSUER or claims.get('aud') != self.client_id
                or type(exp) is not int or type(iat) is not int
                or exp <= now or iat > now + MAX_CLOCK_SKEW or exp <= iat
                or nbf is not None and (type(nbf) is not int or nbf > now + MAX_CLOCK_SKEW)
                or exp - iat > MAX_TOKEN_LIFETIME
                or not _bounded_text(subject, 128)
                or not _bounded_text(nonce, MAX_IDENTIFIER_BYTES, safe=True)
                or not isinstance(team_id, str) or _SLACK_ID.fullmatch(team_id) is None
                or not isinstance(user_id, str) or _SLACK_ID.fullmatch(user_id) is None
                or subject != user_id):
            raise SlackOidcVerificationError('Slack OIDC verification failed')
        return {
            'verified': True,
            'signature_valid': True,
            'issuer': SLACK_ISSUER,
            'audience': self.client_id,
            'nonce': nonce,
            'expires_at': exp,
            'team_id': team_id,
            'subject': subject,
            'user_id': user_id,
        }
