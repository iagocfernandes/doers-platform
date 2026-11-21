"""Inbound OAuth for assistant MCP clients; opaque credentials, durable scoped grants.

The panel authenticates consent using its existing session. That session is never
persisted here. Resource handlers MUST revalidate organization membership and the
selected profiles using their authoritative directory on every operation.
"""
import base64
import hashlib
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import parse_qsl, unquote_plus, urlencode, urlsplit, urlunsplit
from uuid import UUID

from fastapi import Request
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.concurrency import run_in_threadpool

SCOPES = ('agents:read', 'agents:write')
MAX_BODY = 16384
ACCESS_TTL = 3600
REFRESH_TTL = 30 * 86400
REQUEST_TTL = 600
CODE_TTL = 120
PROFILE = re.compile(r'[a-z0-9][a-z0-9_-]{0,63}')
TOKEN = re.compile(r'[A-Za-z0-9_-]{40,128}')
NO_STORE = {'Cache-Control': 'no-store', 'Pragma': 'no-cache', 'Referrer-Policy': 'no-referrer'}


class OAuthError(ValueError):
    def __init__(self, error='invalid_request', status=400):
        self.error = error
        self.status = status
        super().__init__(error)


def _digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def _secret():
    return secrets.token_urlsafe(32)


def _uuid(value):
    try:
        if not isinstance(value, str) or str(UUID(value)) != value:
            raise ValueError()
        return value
    except (ValueError, TypeError, AttributeError):
        raise OAuthError() from None


def checked_profiles(value):
    if value is None:
        return None
    if not isinstance(value, list) or not 1 <= len(value) <= 128:
        raise OAuthError()
    result = []
    for entry in value:
        if not isinstance(entry, dict) or set(entry) != {'agent_id', 'profile_id'}:
            raise OAuthError()
        agent = _uuid(entry['agent_id'])
        profile = entry['profile_id']
        if not isinstance(profile, str) or not PROFILE.fullmatch(profile):
            raise OAuthError()
        item = {'agent_id': agent, 'profile_id': profile}
        if item in result:
            raise OAuthError()
        result.append(item)
    return sorted(result, key=lambda item: (item['agent_id'], item['profile_id']))


def checked_scopes(value):
    values = value.split() if isinstance(value, str) else value
    if (not isinstance(values, list) or not values or any(not isinstance(s, str) for s in values)
            or len(values) != len(set(values)) or not set(values) <= set(SCOPES)
            or 'agents:read' not in values):
        raise OAuthError('invalid_scope')
    return [s for s in SCOPES if s in values]


def checked_origin(value):
    try:
        parsed = urlsplit(value)
        if (not isinstance(value, str) or len(value) > 2048 or any(c.isspace() for c in value)
                or parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password
                or parsed.path not in ('', '/') or parsed.query or parsed.fragment or parsed.port == 0):
            raise ValueError()
        return value.rstrip('/')
    except (ValueError, TypeError):
        raise ValueError('DOERS_ASSISTANT_PUBLIC_ORIGIN must be a fixed HTTPS origin') from None


def checked_redirect(value):
    """DCR accepts HTTPS callbacks and exact loopback callbacks.

    URI ownership is not a client identity assertion. Consent always displays the
    registered client and callback. No redirect URL is ever fetched server-side.
    """
    try:
        parsed = urlsplit(value)
        if (not isinstance(value, str) or not 1 <= len(value) <= 2048
                or any(ord(c) <= 32 or ord(c) >= 127 for c in value)
                or '\\' in value or parsed.username or parsed.password or parsed.fragment
                or not parsed.hostname or not parsed.path.startswith('/') or parsed.port == 0):
            raise ValueError()
        loopback = parsed.hostname in ('127.0.0.1', '::1', 'localhost')
        if parsed.scheme == 'http' and loopback:
            pass
        elif parsed.scheme == 'https' and not loopback and '.' in parsed.hostname:
            pass
        else:
            raise ValueError()
        pairs = parse_qsl(parsed.query, keep_blank_values=True, max_num_fields=20)
        if any(key in ('code', 'state', 'error', 'iss') for key, _ in pairs):
            raise ValueError()
        return value
    except (ValueError, TypeError, AttributeError):
        raise OAuthError('invalid_redirect_uri') from None


def _redirect(uri, **params):
    parsed = urlsplit(uri)
    query = parse_qsl(parsed.query, keep_blank_values=True) + list(params.items())
    return urlunsplit((parsed.scheme, parsed.netloc, parsed.path, urlencode(query), ''))


class AssistantOAuthStore:
    def __init__(self, db_path, public_origin, *, clock=time.time):
        self.public_origin = checked_origin(public_origin)
        self.resource = self.public_origin + '/mcp'
        self.db_path = str(db_path)
        self.clock = clock
        path = Path(db_path)
        if not path.is_absolute() or path.is_symlink():
            raise ValueError('DOERS_ASSISTANT_DB must be an absolute private SQLite path')
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if path.exists() and (not path.is_file() or path.stat().st_mode & 0o077):
            raise ValueError('DOERS_ASSISTANT_DB must have private file permissions')
        fd = os.open(path, os.O_CREAT | os.O_RDWR | getattr(os, 'O_NOFOLLOW', 0), 0o600)
        os.close(fd)
        with self._db() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS oauth_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS oauth_clients (
                    id TEXT PRIMARY KEY, name TEXT NOT NULL, redirects TEXT NOT NULL, created INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS oauth_client_auth (
                    client_id TEXT PRIMARY KEY, method TEXT NOT NULL, secret_hash TEXT);
                CREATE TABLE IF NOT EXISTS oauth_requests (
                    id TEXT PRIMARY KEY, client_id TEXT NOT NULL, redirect_uri TEXT NOT NULL,
                    challenge TEXT NOT NULL, state TEXT NOT NULL, scopes TEXT NOT NULL,
                    expires INTEGER NOT NULL, actor_id TEXT, used INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS oauth_grants (
                    id TEXT PRIMARY KEY, client_id TEXT NOT NULL, user_id TEXT NOT NULL,
                    organization_id TEXT NOT NULL, profiles TEXT NOT NULL, scopes TEXT NOT NULL,
                    created INTEGER NOT NULL, last_used INTEGER, revoked INTEGER);
                CREATE TABLE IF NOT EXISTS oauth_codes (
                    hash TEXT PRIMARY KEY, grant_id TEXT NOT NULL, redirect_uri TEXT NOT NULL,
                    challenge TEXT NOT NULL, expires INTEGER NOT NULL, used INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS oauth_tokens (
                    hash TEXT PRIMARY KEY, grant_id TEXT NOT NULL, kind TEXT NOT NULL,
                    expires INTEGER NOT NULL, used INTEGER NOT NULL DEFAULT 0);
                CREATE INDEX IF NOT EXISTS oauth_grant_actor ON oauth_grants(user_id, organization_id);
                CREATE INDEX IF NOT EXISTS oauth_token_grant ON oauth_tokens(grant_id);
                CREATE TABLE IF NOT EXISTS oauth_limits (
                    bucket TEXT PRIMARY KEY, start INTEGER NOT NULL, count INTEGER NOT NULL);
            ''')
            row = db.execute("SELECT value FROM oauth_settings WHERE key='issuer'").fetchone()
            if row and row['value'] != self.public_origin:
                raise ValueError('OAuth database issuer cannot change')
            db.execute("INSERT OR IGNORE INTO oauth_settings VALUES ('issuer', ?)", (self.public_origin,))

    @classmethod
    def from_env(cls):
        origin, path = os.environ.get('DOERS_ASSISTANT_PUBLIC_ORIGIN'), os.environ.get('DOERS_ASSISTANT_DB')
        return cls(path, origin) if origin and path else None

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.db_path, timeout=10)
        db.row_factory = sqlite3.Row
        try:
            db.execute('PRAGMA busy_timeout=10000')
            # DELETE journal shares the private DB permissions; no shared WAL secrets.
            db.execute('PRAGMA foreign_keys=ON')
            db.execute('BEGIN IMMEDIATE')
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def throttle(self, category, peer, maximum=60):
        now = int(self.clock())
        bucket = category + ':' + _digest(peer or 'unknown')
        with self._db() as db:
            row = db.execute('SELECT * FROM oauth_limits WHERE bucket=?', (bucket,)).fetchone()
            if row and now - row['start'] < 60 and row['count'] >= maximum:
                raise OAuthError('temporarily_unavailable', 429)
            if not row or now - row['start'] >= 60:
                db.execute('INSERT OR REPLACE INTO oauth_limits VALUES (?, ?, 1)', (bucket, now))
            else:
                db.execute('UPDATE oauth_limits SET count=count+1 WHERE bucket=?', (bucket,))
            db.execute('DELETE FROM oauth_limits WHERE start<?', (now - 3600,))

    def register(self, payload):
        if not isinstance(payload, dict):
            raise OAuthError('invalid_client_metadata')
        redirects = payload.get('redirect_uris')
        method = payload.get('token_endpoint_auth_method', 'none')
        grants = payload.get('grant_types', ['authorization_code', 'refresh_token'])
        if (not isinstance(redirects, list) or not 1 <= len(redirects) <= 10
                or method not in ('none', 'client_secret_post', 'client_secret_basic')
                or payload.get('response_types', ['code']) != ['code']
                or not isinstance(grants, list) or not grants or any(not isinstance(g, str) for g in grants)
                or not set(grants) <= {'authorization_code', 'refresh_token'} or 'authorization_code' not in grants):
            raise OAuthError('invalid_client_metadata')
        redirects = list(dict.fromkeys(checked_redirect(uri) for uri in redirects))
        name = payload.get('client_name', 'Assistente externo')
        if not isinstance(name, str) or not 1 <= len(name) <= 100 or any(ord(c) < 32 for c in name):
            raise OAuthError('invalid_client_metadata')
        client_id = _secret()
        client_secret = _secret() if method != 'none' else None
        now = int(self.clock())
        with self._db() as db:
            if db.execute('SELECT count(*) FROM oauth_clients').fetchone()[0] >= 10000:
                raise OAuthError('temporarily_unavailable', 429)
            db.execute('INSERT INTO oauth_clients VALUES (?, ?, ?, ?)', (client_id, name, json.dumps(redirects), now))
            db.execute('INSERT INTO oauth_client_auth VALUES (?, ?, ?)',
                       (client_id, method, _digest(client_secret) if client_secret else None))
        result = dict(client_id=client_id, client_name=name, client_id_issued_at=now,
                      redirect_uris=redirects, token_endpoint_auth_method=method,
                      grant_types=['authorization_code', 'refresh_token'], response_types=['code'])
        if client_secret:
            result.update(client_secret=client_secret, client_secret_expires_at=0)
        return result

    def authorize(self, params):
        client_id, redirect = params.get('client_id'), params.get('redirect_uri')
        challenge, state = params.get('code_challenge'), params.get('state', '')
        if (params.get('response_type') != 'code' or params.get('code_challenge_method') != 'S256'
                or not isinstance(challenge, str) or not re.fullmatch(r'[A-Za-z0-9_-]{43}', challenge)
                or not isinstance(state, str) or len(state) > 2048 or any(ord(c) < 32 for c in state)
                or params.get('resource', self.resource) != self.resource):
            raise OAuthError()
        scopes = checked_scopes(params.get('scope', 'agents:read'))
        handle = _secret()
        now = int(self.clock())
        with self._db() as db:
            client = db.execute('SELECT * FROM oauth_clients WHERE id=?', (client_id,)).fetchone()
            if not client or redirect not in json.loads(client['redirects']):
                raise OAuthError('invalid_client')
            db.execute('DELETE FROM oauth_requests WHERE expires<?', (now,))
            if db.execute('SELECT count(*) FROM oauth_requests').fetchone()[0] >= 10000:
                raise OAuthError('temporarily_unavailable', 429)
            db.execute('INSERT INTO oauth_requests (id,client_id,redirect_uri,challenge,state,scopes,expires) VALUES (?,?,?,?,?,?,?)',
                       (_digest(handle), client_id, redirect, challenge, state, json.dumps(scopes), now + REQUEST_TTL))
        return handle

    def _pending(self, db, handle, user_id):
        if not isinstance(handle, str) or not TOKEN.fullmatch(handle):
            raise OAuthError('invalid_request', 404)
        row = db.execute('SELECT r.*, c.name FROM oauth_requests r JOIN oauth_clients c ON c.id=r.client_id WHERE r.id=?',
                         (_digest(handle),)).fetchone()
        if not row or row['used'] or row['expires'] <= int(self.clock()):
            raise OAuthError('invalid_request', 409)
        if row['actor_id'] and row['actor_id'] != user_id:
            raise OAuthError('access_denied', 403)
        db.execute('UPDATE oauth_requests SET actor_id=? WHERE id=?', (user_id, row['id']))
        return row

    def consent_info(self, handle, user_id):
        _uuid(user_id)
        with self._db() as db:
            row = self._pending(db, handle, user_id)
            return dict(request_id=handle, client_id=row['client_id'], client_name=row['name'],
                        redirect_uri=row['redirect_uri'], scopes=json.loads(row['scopes']), expires_at=row['expires'],
                        mcp_url=self.resource)

    def consent(self, handle, user_id, organization_id, profiles, scopes, approved):
        _uuid(user_id)
        if type(approved) is not bool:
            raise OAuthError()
        if approved:
            _uuid(organization_id)
            profiles, scopes = checked_profiles(profiles), checked_scopes(scopes)
        now = int(self.clock())
        with self._db() as db:
            row = self._pending(db, handle, user_id)
            if approved and not set(scopes) <= set(json.loads(row['scopes'])):
                raise OAuthError('invalid_scope')
            db.execute('UPDATE oauth_requests SET used=1 WHERE id=?', (row['id'],))
            result = dict(state=row['state'], iss=self.public_origin)
            if approved:
                grant_id, code = _secret(), _secret()
                db.execute('INSERT INTO oauth_grants (id,client_id,user_id,organization_id,profiles,scopes,created) VALUES (?,?,?,?,?,?,?)',
                           (grant_id, row['client_id'], user_id, organization_id, json.dumps(profiles), json.dumps(scopes), now))
                db.execute('INSERT INTO oauth_codes (hash,grant_id,redirect_uri,challenge,expires) VALUES (?,?,?,?,?)',
                           (_digest(code), grant_id, row['redirect_uri'], row['challenge'], now + CODE_TTL))
                result['code'] = code
            else:
                result['error'] = 'access_denied'
            return {'redirect_uri': _redirect(row['redirect_uri'], **result)}

    def _grant(self, db, grant_id):
        row = db.execute('SELECT * FROM oauth_grants WHERE id=?', (grant_id,)).fetchone()
        if not row or row['revoked'] is not None:
            raise OAuthError('invalid_grant')
        return row

    def _issue(self, db, grant):
        access, refresh = _secret(), _secret()
        now = int(self.clock())
        db.execute('DELETE FROM oauth_tokens WHERE expires<?', (now,))
        db.execute('DELETE FROM oauth_codes WHERE expires<?', (now,))
        db.executemany('INSERT INTO oauth_tokens (hash,grant_id,kind,expires) VALUES (?,?,?,?)',
                       [(_digest(access), grant['id'], 'access', now + ACCESS_TTL),
                        (_digest(refresh), grant['id'], 'refresh', now + REFRESH_TTL)])
        return dict(access_token=access, token_type='Bearer', expires_in=ACCESS_TTL,
                    refresh_token=refresh, scope=' '.join(json.loads(grant['scopes'])))

    def authenticate_client(self, params, authorization=None):
        client_id, secret = params.get('client_id'), params.get('client_secret')
        supplied = 'client_secret_post' if secret is not None else 'none'
        if authorization is not None:
            if secret is not None or not isinstance(authorization, str) or not authorization.startswith('Basic '):
                raise OAuthError('invalid_client', 401)
            try:
                decoded = base64.b64decode(authorization[6:], validate=True).decode('utf-8')
                basic_id, basic_secret = decoded.split(':', 1)
                basic_id, basic_secret = unquote_plus(basic_id), unquote_plus(basic_secret)
                if client_id is not None and client_id != basic_id:
                    raise ValueError()
                client_id, secret, supplied = basic_id, basic_secret, 'client_secret_basic'
            except (ValueError, UnicodeError):
                raise OAuthError('invalid_client', 401) from None
        if not isinstance(client_id, str) or not TOKEN.fullmatch(client_id):
            raise OAuthError('invalid_client', 401)
        with self._db() as db:
            client = db.execute('SELECT c.id, a.method, a.secret_hash FROM oauth_clients c '
                                'LEFT JOIN oauth_client_auth a ON a.client_id=c.id WHERE c.id=?', (client_id,)).fetchone()
        if not client or (client['method'] or 'none') != supplied:
            raise OAuthError('invalid_client', 401)
        if supplied != 'none' and (not isinstance(secret, str) or len(secret) > 1024
                                  or not secrets.compare_digest(_digest(secret), client['secret_hash'] or '')):
            raise OAuthError('invalid_client', 401)
        return client_id

    def exchange(self, params, authorization=None):
        if params.get('resource', self.resource) != self.resource:
            raise OAuthError('invalid_target')
        kind, client_id = params.get('grant_type'), self.authenticate_client(params, authorization)
        raw = params.get('code' if kind == 'authorization_code' else 'refresh_token')
        if kind not in ('authorization_code', 'refresh_token'):
            raise OAuthError('unsupported_grant_type')
        if not isinstance(raw, str) or not TOKEN.fullmatch(raw):
            raise OAuthError('invalid_grant')
        # Replay revocation is committed before raising, so rollback cannot restore a stolen family.
        replay = False
        result = None
        with self._db() as db:
            table = 'oauth_codes' if kind == 'authorization_code' else 'oauth_tokens'
            row = db.execute(f'SELECT * FROM {table} WHERE hash=?', (_digest(raw),)).fetchone()
            if not row or row['expires'] <= int(self.clock()):
                raise OAuthError('invalid_grant')
            grant = self._grant(db, row['grant_id'])
            if client_id != grant['client_id'] or (kind == 'refresh_token' and row['kind'] != 'refresh'):
                raise OAuthError('invalid_grant')
            if kind == 'authorization_code':
                verifier = params.get('code_verifier', '')
                if not isinstance(verifier, str) or not re.fullmatch(r'[A-Za-z0-9._~-]{43,128}', verifier):
                    raise OAuthError('invalid_grant')
                digest = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
                if not secrets.compare_digest(digest, row['challenge']) or params.get('redirect_uri') != row['redirect_uri']:
                    raise OAuthError('invalid_grant')
            if params.get('scope') is not None and checked_scopes(params['scope']) != json.loads(grant['scopes']):
                raise OAuthError('invalid_scope')
            if row['used']:
                db.execute('UPDATE oauth_grants SET revoked=? WHERE id=?', (int(self.clock()), grant['id']))
                replay = True
            else:
                db.execute(f'UPDATE {table} SET used=1 WHERE hash=?', (_digest(raw),))
                result = self._issue(db, grant)
        if replay:
            raise OAuthError('invalid_grant')
        return result

    def validate_access(self, token):
        if not isinstance(token, str) or not TOKEN.fullmatch(token):
            raise OAuthError('invalid_token', 401)
        with self._db() as db:
            row = db.execute('SELECT * FROM oauth_tokens WHERE hash=? AND kind=\'access\'', (_digest(token),)).fetchone()
            if not row or row['expires'] <= int(self.clock()):
                raise OAuthError('invalid_token', 401)
            try:
                grant = self._grant(db, row['grant_id'])
            except OAuthError:
                raise OAuthError('invalid_token', 401) from None
            return dict(grant_id=grant['id'], user_id=grant['user_id'], organization_id=grant['organization_id'],
                        client_id=grant['client_id'], profiles=json.loads(grant['profiles']), scopes=json.loads(grant['scopes']))

    def record_use(self, grant_id):
        """Called only after successful directory authorization and MCP response.

        A concurrent revocation wins; telemetry must never restore a grant.
        """
        with self._db() as db:
            db.execute('UPDATE oauth_grants SET last_used=? WHERE id=? AND revoked IS NULL',
                       (int(self.clock()), grant_id))

    def revoke_token(self, token, client_id):
        if not isinstance(token, str) or not TOKEN.fullmatch(token):
            return
        with self._db() as db:
            row = db.execute('SELECT g.id FROM oauth_grants g JOIN oauth_tokens t ON t.grant_id=g.id WHERE t.hash=? AND g.client_id=?',
                             (_digest(token), client_id)).fetchone()
            if row:
                db.execute('UPDATE oauth_grants SET revoked=COALESCE(revoked,?) WHERE id=?', (int(self.clock()), row['id']))

    def list_grants(self, user_id, organization_id=None):
        _uuid(user_id)
        if organization_id is not None:
            _uuid(organization_id)
        with self._db() as db:
            rows = db.execute('SELECT g.*, c.name FROM oauth_grants g JOIN oauth_clients c ON c.id=g.client_id '
                              'WHERE g.user_id=? AND (? IS NULL OR g.organization_id=?) ORDER BY g.created DESC LIMIT 200',
                              (user_id, organization_id, organization_id)).fetchall()
            return [dict(id=row['id'], client_name=row['name'], user_id=row['user_id'], organization_id=row['organization_id'],
                         profiles=json.loads(row['profiles']), scopes=json.loads(row['scopes']), created_at=row['created'],
                         last_used_at=row['last_used'], revoked_at=row['revoked'], status='revoked' if row['revoked'] is not None else 'authorized')
                    for row in rows]

    def revoke_grant(self, grant_id, user_id):
        _uuid(user_id)
        with self._db() as db:
            row = db.execute('SELECT id FROM oauth_grants WHERE id=? AND user_id=?', (grant_id, user_id)).fetchone()
            if not row:
                raise OAuthError('access_denied', 404)
            db.execute('UPDATE oauth_grants SET revoked=COALESCE(revoked,?) WHERE id=?', (int(self.clock()), grant_id))
        return {'revoked': True}


async def _body(request, *, form=False):
    expected = 'application/x-www-form-urlencoded' if form else 'application/json'
    if request.headers.get('content-type', '').split(';')[0].strip() != expected:
        raise OAuthError()
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > MAX_BODY:
            raise OAuthError('invalid_request', 413)
        raw.extend(chunk)
    try:
        if form:
            pairs = parse_qsl(raw.decode('utf-8'), keep_blank_values=True, strict_parsing=True, max_num_fields=32)
            payload = dict(pairs)
            if len(payload) != len(pairs):
                raise ValueError()
        else:
            def unique(pairs):
                if len(dict(pairs)) != len(pairs):
                    raise ValueError()
                return dict(pairs)
            payload = json.loads(raw, object_pairs_hook=unique)
        if not isinstance(payload, dict):
            raise ValueError()
        return payload
    except (ValueError, UnicodeError, RecursionError):
        raise OAuthError() from None


def register_assistant_oauth_routes(app, *, store, identity, authorize_selection):
    """authorize_selection(request, org, profiles, scopes) validates current access.

    It must raise on unauthorized organizations, profiles or write scopes and may
    record an authorization proof for a separate authoritative directory service.
    """
    @app.exception_handler(OAuthError)
    async def oauth_error(_request, exc):
        return JSONResponse({'error': exc.error, 'error_description': 'Não foi possível autorizar esta solicitação.'},
                            status_code=exc.status, headers=NO_STORE)

    def browser(request, mutate=False):
        if (request.headers.get('x-doers-client') != 'panel'
                or request.headers.get('sec-fetch-site') == 'cross-site'
                or request.headers.get('origin') not in ((store.public_origin,) if mutate else (None, store.public_origin))):
            raise OAuthError('access_denied', 403)
        return identity(request)[0]['id']

    def limit(request, category, maximum=60):
        store.throttle(category, request.client.host if request.client else '', maximum)

    @app.get('/.well-known/oauth-authorization-server')
    def metadata():
        return dict(issuer=store.public_origin, authorization_endpoint=store.public_origin + '/oauth/authorize',
                    token_endpoint=store.public_origin + '/oauth/token', registration_endpoint=store.public_origin + '/oauth/register',
                    revocation_endpoint=store.public_origin + '/oauth/revoke', response_types_supported=['code'],
                    grant_types_supported=['authorization_code', 'refresh_token'], scopes_supported=list(SCOPES),
                    code_challenge_methods_supported=['S256'], token_endpoint_auth_methods_supported=['none', 'client_secret_post', 'client_secret_basic'],
                    revocation_endpoint_auth_methods_supported=['none', 'client_secret_post', 'client_secret_basic'], authorization_response_iss_parameter_supported=True)

    @app.get('/.well-known/oauth-protected-resource')
    @app.get('/.well-known/oauth-protected-resource/mcp')
    def resource_metadata():
        return dict(resource=store.resource, authorization_servers=[store.public_origin], scopes_supported=list(SCOPES),
                    bearer_methods_supported=['header'], resource_name='Doers')

    @app.post('/oauth/register')
    async def register(request: Request):
        await run_in_threadpool(limit, request, 'register', 20)
        data = await _body(request)
        result = await run_in_threadpool(store.register, data)
        return JSONResponse(result, status_code=201, headers=NO_STORE)

    @app.get('/oauth/authorize')
    def authorize(request: Request):
        limit(request, 'authorize')
        pairs = list(request.query_params.multi_items())
        if len(dict(pairs)) != len(pairs) or len(pairs) > 20 or len(request.scope.get('query_string', b'')) > 8192:
            raise OAuthError()
        handle = store.authorize(dict(pairs))
        return RedirectResponse(store.public_origin + '/#assistant-consent?request_id=' + handle, status_code=303, headers=NO_STORE)

    @app.post('/oauth/token')
    async def token(request: Request):
        await run_in_threadpool(limit, request, 'token', 120)
        result = await run_in_threadpool(store.exchange, await _body(request, form=True), request.headers.get('authorization'))
        return JSONResponse(result, headers=NO_STORE)

    @app.post('/oauth/revoke')
    async def revoke(request: Request):
        await run_in_threadpool(limit, request, 'revoke')
        data = await _body(request, form=True)
        client_id = await run_in_threadpool(store.authenticate_client, data, request.headers.get('authorization'))
        await run_in_threadpool(store.revoke_token, data.get('token'), client_id)
        return JSONResponse({}, headers=NO_STORE)

    @app.get('/api/assistant-connections/consent')
    def consent_info(request: Request, request_id: str):
        return store.consent_info(request_id, browser(request))

    @app.post('/api/assistant-connections/consent')
    async def consent(request: Request):
        user_id = await run_in_threadpool(browser, request, True)
        data = await _body(request)
        if set(data) - {'request_id', 'organization_id', 'profiles', 'scopes', 'approved'} or 'approved' not in data:
            raise OAuthError()
        if type(data['approved']) is not bool:
            raise OAuthError()
        # Check actor, expiry and requested scope before any directory-proof mutation.
        pending = await run_in_threadpool(store.consent_info, data.get('request_id'), user_id)
        if data['approved']:
            if not {'organization_id', 'profiles', 'scopes'} <= set(data):
                raise OAuthError()
            profiles = checked_profiles(data['profiles'])
            scopes = checked_scopes(data['scopes'])
            _uuid(data['organization_id'])
            if not set(scopes) <= set(pending['scopes']):
                raise OAuthError('invalid_scope')
            await run_in_threadpool(authorize_selection, request, data['organization_id'], profiles, scopes)
        result = await run_in_threadpool(store.consent, data.get('request_id'), user_id, data.get('organization_id'),
                                         data.get('profiles'), data.get('scopes'), data['approved'])
        return JSONResponse(result, headers=NO_STORE)

    @app.get('/api/assistant-connections')
    def connections(request: Request, organization_id: str = None):
        actor = browser(request)
        return dict(connections=store.list_grants(actor, organization_id), mcp_url=store.resource,
                    organization_id=organization_id)

    @app.post('/api/assistant-connections/{grant_id}/revoke')
    def revoke_connection(request: Request, grant_id: str):
        return store.revoke_grant(grant_id, browser(request, True))
