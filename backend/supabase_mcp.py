"""Private, actor-scoped Supabase MCP OAuth. Only list_tables can be called.

Resource restrictions are enforced by this broker. An opaque OAuth token is not
proof of project-scoped authority. Nothing here exports credentials to Hermes.
"""
import base64
from contextlib import contextmanager
import fcntl
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time
from urllib.parse import urlencode, urlsplit

from backend.integration_configurations import FileCredentialVault, public_url, uuid
from backend.integration_protocols import (BoundedHTTPSTransport, IntegrationProtocolError,
    _json, _status, _sse_events)
from backend.operations import BrokerError

from backend.supabase_mcp_contract import (ISSUER, AUTHORIZE_URL as AUTHORIZE,
    MCP_URL as MCP, MAX_TABLES, READ_SCOPE as SCOPES, resource_url, valid_project_ref)

TOKEN = ISSUER + '/v1/oauth/token'
REGISTER = ISSUER + '/platform/oauth/apps/register'
METADATA = ISSUER + '/.well-known/oauth-authorization-server'
RESOURCE_METADATA = 'https://mcp.supabase.com/.well-known/oauth-protected-resource/mcp'
TTL = 600
OPERATION_BUDGET = 9.0


def _error(code='supabase_mcp_failed', status=502):
    raise BrokerError(code, status) from None


def _text(value, maximum=2048):
    if (not isinstance(value, str) or not 1 <= len(value) <= maximum or
            any(ord(c) < 32 or ord(c) == 127 for c in value)):
        _error('supabase_mcp_invalid_response')
    return value


def _secret(value):
    value = _text(value)
    if any(ord(c) < 33 or ord(c) > 126 for c in value):
        _error('supabase_mcp_invalid_response')
    return value


def _scopes(value):
    if not isinstance(value, str) or set(value.split()) != {SCOPES}:
        _error('supabase_mcp_scope_rejected', 409)


class SupabaseMCP:
    def __init__(self, directory, scope, redirect_uri, *, projects=None, transport=None, clock=time.time):
        try:
            if not isinstance(scope, (tuple, list)) or len(scope) != 3:
                raise ValueError()
            uuid(scope[0]); uuid(scope[1])
            if not isinstance(scope[2], str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,64}', scope[2]):
                raise ValueError()
            if projects is not None and (not isinstance(projects, dict) or
                    any(not valid_project_ref(ref) or not isinstance(name, str) or not name.strip()
                        for ref, name in projects.items())):
                raise ValueError()
            public_url(redirect_uri)
        except (ValueError, TypeError, AttributeError):
            _error('supabase_mcp_invalid_configuration', 400)
        self.scope, self.redirect_uri, self.clock = tuple(scope), redirect_uri, clock
        self.projects = None if projects is None else dict(projects)
        root = Path(directory)
        if root.is_symlink():
            _error('supabase_mcp_unavailable', 503)
        root.mkdir(parents=True, exist_ok=True, mode=0o700)
        root.chmod(0o700)
        self.directory = root / hashlib.sha256(json.dumps(list(scope)).encode()).hexdigest()
        if self.directory.is_symlink():
            _error('supabase_mcp_unavailable', 503)
        self.directory.mkdir(mode=0o700, exist_ok=True)
        self.directory.chmod(0o700)
        self.vault = FileCredentialVault(self.directory / 'vault')
        dbpath = self.directory / 'state.sqlite3'
        fd = os.open(dbpath, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        os.fchmod(fd, 0o600)
        os.close(fd)
        self.db = sqlite3.connect(dbpath, timeout=0.25, check_same_thread=False)
        self.db.execute('CREATE TABLE IF NOT EXISTS accounts (actor TEXT PRIMARY KEY, private_ref TEXT NOT NULL)')
        self.db.execute('CREATE TABLE IF NOT EXISTS clients (callback TEXT PRIMARY KEY, private_ref TEXT NOT NULL)')
        self.db.commit()
        self.lock = threading.RLock()
        self.lockfd = os.open(self.directory / 'lock', os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
        os.fchmod(self.lockfd, 0o600)
        self.transport = transport if transport is not None else BoundedHTTPSTransport(
            [ISSUER, 'https://mcp.supabase.com'], enabled=True)

    @contextmanager
    def _operation(self, actor, project_ref=None):
        try:
            uuid(actor)
        except (ValueError, TypeError, AttributeError):
            _error('supabase_mcp_invalid_input', 400)
        if project_ref is not None and not valid_project_ref(project_ref):
            _error('supabase_mcp_invalid_project', 400)
        if self.projects is not None and project_ref not in self.projects:
            _error('supabase_mcp_invalid_project', 400)
        deadline = time.monotonic() + OPERATION_BUDGET
        if not self.lock.acquire(timeout=OPERATION_BUDGET):
            _error('supabase_mcp_timeout', 504)
        acquired = False
        try:
            while not acquired:
                try:
                    fcntl.flock(self.lockfd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                    acquired = True
                except BlockingIOError:
                    if time.monotonic() >= deadline:
                        _error('supabase_mcp_timeout', 504)
                    time.sleep(0.01)
            self.deadline = deadline
            try:
                account, data = self._select_account(actor, project_ref)
                yield account, data
            except BrokerError:
                raise
            except IntegrationProtocolError as exc:
                if exc.code == 'transport_timeout':
                    _error('supabase_mcp_timeout', 504)
                if exc.code in ('authentication_failed', 'access_denied'):
                    current = self._load(account) or {}
                    self._save(account, {'state': 'expired', 'project_ref': current.get('project_ref')}
                        if current.get('project_ref') else {'state': 'disconnected'})
                    _error('supabase_mcp_authorization_required', 409)
                _error('supabase_mcp_failed')
            except Exception:
                _error('supabase_mcp_failed')
            finally:
                fcntl.flock(self.lockfd, fcntl.LOCK_UN)
        finally:
            self.lock.release()

    def _select_account(self, actor, project_ref):
        # A UUID never contains '/', so project slots cannot collide with legacy grants.
        account = actor if self.projects is None else f'{actor}/{project_ref}'
        data = self._load(account)
        if data is None and self.projects is not None:
            legacy = self._load(actor)
            if legacy and legacy.get('project_ref') == project_ref:
                account, data = actor, legacy
        if data is None:
            data = {'state': 'disconnected'}
        if project_ref is not None and data['state'] != 'disconnected':
            if data.get('project_ref') != project_ref:
                _error('supabase_mcp_invalid_project', 409)
            if data['state'] in ('connected', 'authorization_pending') and data.get('resource') != resource_url(project_ref):
                _error('supabase_mcp_invalid_project', 409)
        return account, data

    def _load(self, actor):
        row = self.db.execute('SELECT private_ref FROM accounts WHERE actor=?', (actor,)).fetchone()
        return self.vault.get(row[0]) if row else None

    def _save(self, actor, data):
        old = self.db.execute('SELECT private_ref FROM accounts WHERE actor=?', (actor,)).fetchone()
        reference = self.vault.put(data)
        try:
            self.db.execute('INSERT OR REPLACE INTO accounts VALUES (?, ?)', (actor, reference))
            self.db.commit()
        except Exception:
            self.db.rollback()
            self.vault.delete(reference)
            raise
        if old:
            self.vault.delete(old[0])

    def _public(self, data):
        result = {'state': data['state']}
        if data.get('project_ref'):
            result['project_ref'] = data['project_ref']
        if data['state'] == 'authorization_pending':
            if data['expires_at'] <= self.clock():
                result['state'] = 'expired'
            else:
                result.update(authorization_url=data['authorization_url'], expires_at=data['expires_at'])
        if data['state'] == 'connected' and data['token']['expires_at'] <= self.clock() and not data['token'].get('refresh_token'):
            result['state'] = 'expired'
        return result

    def _request(self, method, url, **kwargs):
        # Reject every destination not constructed here, even with injected transports.
        allowed = (METADATA, REGISTER, TOKEN)
        if url not in allowed and not any(url.startswith(base + '?project_ref=') for base in (MCP, RESOURCE_METADATA)):
            _error('supabase_mcp_destination_rejected')
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            _error('supabase_mcp_timeout', 504)
        if isinstance(self.transport, BoundedHTTPSTransport):
            # Budget covers discovery, exchange and MCP together, including DNS.
            # BoundedHTTPSTransport also aborts sockets at its absolute deadline.
            original = self.transport.timeout, self.transport.deadline
            self.transport.timeout = min(original[0], remaining)
            self.transport.deadline = min(original[1], remaining)
            try:
                response = self.transport.request(method, url, **kwargs)
            finally:
                self.transport.timeout, self.transport.deadline = original
        else:
            response = self.transport.request(method, url, **kwargs)
        if time.monotonic() > self.deadline:
            _error('supabase_mcp_timeout', 504)
        _status(response)
        return response

    def _getjson(self, url):
        return _json(self._request('GET', url, headers={'Accept': 'application/json', 'User-Agent': 'Doers/1.0'}).body)

    def status(self, actor, project_ref=None):
        with self._operation(actor, project_ref) as (account, data):
            public = self._public(data)
            if public['state'] == 'expired' and data['state'] != 'expired':
                self._save(account, {'state': 'expired', 'project_ref': data.get('project_ref')})
            return public

    def authorize(self, actor, project_ref):
        if not valid_project_ref(project_ref):
            _error('supabase_mcp_invalid_input', 400)
        with self._operation(actor, project_ref if self.projects is not None else None) as (account, current):
            if current['state'] == 'connected':
                _error('supabase_mcp_already_connected', 409)
            if (current.get('project_ref') == project_ref and current['state'] == 'authorization_pending'
                    and current['expires_at'] > self.clock()):
                return self._public(current)
            resource = resource_url(project_ref)
            query = urlsplit(resource).query
            metadata = self._getjson(RESOURCE_METADATA + '?' + query)
            if (not isinstance(metadata, dict) or metadata.get('resource') != resource or
                    metadata.get('authorization_servers') != [ISSUER] or
                    SCOPES not in metadata.get('scopes_supported', [])):
                _error('supabase_mcp_discovery_rejected')
            server = self._getjson(METADATA)
            if not isinstance(server, dict) or any(server.get(k) != v for k, v in {
                    'issuer': ISSUER, 'authorization_endpoint': AUTHORIZE,
                    'token_endpoint': TOKEN, 'registration_endpoint': REGISTER}.items()):
                _error('supabase_mcp_discovery_rejected')
            if ('S256' not in server.get('code_challenge_methods_supported', []) or
                    'client_secret_post' not in server.get('token_endpoint_auth_methods_supported', [])):
                _error('supabase_mcp_discovery_rejected')
            client = self._client()
            state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
            challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
            params = {'response_type': 'code', 'client_id': client['client_id'], 'redirect_uri': self.redirect_uri,
                'scope': SCOPES, 'state': state, 'code_challenge': challenge, 'code_challenge_method': 'S256', 'resource': resource}
            data = {'state': 'authorization_pending', 'project_ref': project_ref, 'resource': resource,
                'client': client, 'nonce': state, 'verifier': verifier, 'expires_at': int(self.clock()) + TTL,
                'redirect_uri': self.redirect_uri, 'authorization_url': AUTHORIZE + '?' + urlencode(params)}
            self._save(account, data)
            return self._public(data)

    def _client(self):
        row = self.db.execute('SELECT private_ref FROM clients WHERE callback=?', (self.redirect_uri,)).fetchone()
        if row:
            cached = self.vault.get(row[0])
            if not cached.get('expires_at') or cached['expires_at'] > self.clock() + TTL:
                return cached
        registration = {'client_name': 'Doers Supabase read-only', 'redirect_uris': [self.redirect_uri],
            'grant_types': ['authorization_code', 'refresh_token'], 'response_types': ['code'],
            'token_endpoint_auth_method': 'client_secret_post', 'scope': SCOPES}
        client = _json(self._request('POST', REGISTER, json_body=registration,
            headers={'Accept': 'application/json'}).body)
        if not isinstance(client, dict):
            _error('supabase_mcp_registration_rejected')
        if (client.get('redirect_uris') != [self.redirect_uri] or
                any(key in client and client[key] != expected for key, expected in {
                    'token_endpoint_auth_method': 'client_secret_post',
                    'grant_types': ['authorization_code', 'refresh_token'],
                    'response_types': ['code']}.items())):
            _error('supabase_mcp_registration_rejected')
        # Hosted Supabase DCR returns credentials and redirect_uris only.
        # Reject contradictory metadata when supplied; never request broader scopes.
        if 'scope' in client:
            _scopes(client['scope'])
        expiry = client.get('client_secret_expires_at', 0)
        if type(expiry) not in (int, float) or not math.isfinite(expiry) or expiry != 0 and expiry <= self.clock() + TTL:
            _error('supabase_mcp_registration_rejected')
        client = {'client_id': _secret(client.get('client_id')), 'client_secret': _secret(client.get('client_secret')),
            'expires_at': expiry}
        reference = self.vault.put(client)
        try:
            self.db.execute('INSERT OR REPLACE INTO clients VALUES (?, ?)', (self.redirect_uri, reference))
            self.db.commit()
        except Exception:
            self.db.rollback()
            self.vault.delete(reference)
            raise
        if row:
            self.vault.delete(row[0])
        return client

    def _token(self, data, form):
        if data['client'].get('expires_at') and data['client']['expires_at'] <= self.clock():
            _error('supabase_mcp_authorization_required', 409)
        form = dict(form, client_id=data['client']['client_id'], client_secret=data['client']['client_secret'], resource=data['resource'])
        value = _json(self._request('POST', TOKEN, form_body=form, headers={'Accept': 'application/json'}).body)
        if not isinstance(value, dict) or str(value.get('token_type', '')).lower() != 'bearer':
            _error('supabase_mcp_token_rejected')
        # RFC 6749 section 5.1: omitted scope means identical to the request.
        # Every authorization/refresh request here fixes scope to database:read.
        if 'scope' in value:
            _scopes(value['scope'])
        duration = value.get('expires_in')
        if type(duration) not in (int, float) or not math.isfinite(duration) or not 1 <= duration <= 31536000:
            _error('supabase_mcp_token_rejected')
        access = _secret(value.get('access_token'))
        # Reject contradictory observable claims; decoding is NOT signature verification.
        claims = value
        if access.count('.') == 2:
            try:
                part = access.split('.')[1]
                claims = json.loads(base64.urlsafe_b64decode(part + '=' * (-len(part) % 4)))
            except Exception:
                _error('supabase_mcp_token_rejected')
            if not isinstance(claims, dict):
                _error('supabase_mcp_token_rejected')
        for observed in (value, claims):
            if 'resource' in observed and observed['resource'] != data['resource']:
                _error('supabase_mcp_audience_rejected')
            if 'aud' in observed and observed['aud'] != data['resource'] and observed['aud'] != [data['resource']]:
                _error('supabase_mcp_audience_rejected')
        token = {'access_token': access, 'expires_at': self.clock() + duration}
        if 'refresh_token' in value:
            token['refresh_token'] = _secret(value['refresh_token'])
        return token

    def complete(self, actor, state, code, iss=None, project_ref=None):
        if (not isinstance(state, str) or not re.fullmatch(r'[A-Za-z0-9_-]{32,128}', state) or
                not isinstance(code, str) or not 1 <= len(code) <= 2048 or any(ord(c) < 33 or ord(c) > 126 for c in code)):
            _error('supabase_mcp_invalid_input', 400)
        with self._operation(actor, project_ref) as (account, data):
            if (data['state'] != 'authorization_pending' or data['expires_at'] <= self.clock() or
                    not hmac.compare_digest(data['nonce'], state) or data['redirect_uri'] != self.redirect_uri or
                    iss is not None and iss != ISSUER):
                _error('supabase_mcp_invalid_callback', 409)
            # Commit consumption before external I/O. A replay cannot exchange again,
            # including after a crash or a failed verification.
            self._save(account, {'state': 'expired', 'project_ref': data['project_ref']})
            token = self._token(data, {'grant_type': 'authorization_code', 'code': code,
                'redirect_uri': self.redirect_uri, 'code_verifier': data['verifier']})
            self._tables(data['resource'], token['access_token'])
            connected = {k: data[k] for k in ('project_ref', 'resource', 'client')}
            connected.update(state='connected', token=token)
            self._save(account, connected)
            return self._public(connected)

    def _tables(self, resource, access, private_values=()):
        headers = {'Authorization': 'Bearer ' + access, 'Accept': 'application/json, text/event-stream'}
        counter = 0
        def rpc(method, params=None, notification=False):
            nonlocal counter
            counter += 1
            body = {'jsonrpc': '2.0', 'method': method}
            if params is not None:
                body['params'] = params
            if not notification:
                body['id'] = counter
            response = self._request('POST', resource, headers=dict(headers), json_body=body)
            lower = {str(k).lower(): v for k, v in response.headers.items()}
            if 'mcp-session-id' in lower:
                session = _secret(lower['mcp-session-id'])
                if 'Mcp-Session-Id' in headers and session != headers['Mcp-Session-Id']:
                    _error('supabase_mcp_invalid_response')
                headers['Mcp-Session-Id'] = session
            if notification:
                return None
            if 'text/event-stream' in str(lower.get('content-type', '')):
                candidates = [_json(content.encode()) for _, content in _sse_events(response.body)]
                matches = [v for v in candidates if isinstance(v, dict) and v.get('id') == counter]
                if len(matches) != 1:
                    _error('supabase_mcp_invalid_response')
                value = matches[0]
            else:
                value = _json(response.body)
            if (not isinstance(value, dict) or value.get('jsonrpc') != '2.0' or type(value.get('id')) is not int or
                    value['id'] != counter or 'error' in value or not isinstance(value.get('result'), dict)):
                _error('supabase_mcp_invalid_response')
            return value['result']
        initialized = rpc('initialize', {'protocolVersion': '2025-03-26', 'capabilities': {},
            'clientInfo': {'name': 'doers-supabase-readonly', 'version': '1.0'}})
        version = initialized.get('protocolVersion')
        if version not in ('2025-03-26', '2025-06-18', '2025-11-25') or not isinstance(initialized.get('capabilities'), dict):
            _error('supabase_mcp_invalid_response')
        headers['MCP-Protocol-Version'] = version
        rpc('notifications/initialized', notification=True)
        # No arbitrary tool names/arguments, SQL, row reads, tools/list or API calls.
        result = rpc('tools/call', {'name': 'list_tables', 'arguments': {'schemas': ['public'], 'verbose': False}})
        if result.get('isError'):
            _error('supabase_mcp_read_failed')
        value = result.get('structuredContent')
        if value is None:
            content = result.get('content')
            if not isinstance(content, list) or len(content) != 1 or content[0].get('type') != 'text':
                _error('supabase_mcp_invalid_response')
            value = _json(_text(content[0].get('text'), 262144).encode())
        rows = value.get('tables') if isinstance(value, dict) else value
        if not isinstance(rows, list) or len(rows) > MAX_TABLES:
            _error('supabase_mcp_invalid_response')
        tables = []
        for row in rows:
            if not isinstance(row, dict):
                _error('supabase_mcp_invalid_response')
            name = _text(row.get('name'), 256)
            schema = row.get('schema')
            if schema is None:
                if not name.startswith('public.'):
                    _error('supabase_mcp_invalid_response')
                schema, name = 'public', name[len('public.'):]
            if schema != 'public' or not name or len(name.encode()) > 63:
                _error('supabase_mcp_invalid_response')
            if any(secret and secret in name for secret in (access, *private_values)):
                _error('supabase_mcp_invalid_response')
            tables.append({'schema': schema, 'name': name})
        return tables

    def tables(self, actor, project_ref=None):
        with self._operation(actor, project_ref) as (account, data):
            if data['state'] != 'connected':
                _error('supabase_mcp_authorization_required', 409)
            if data['token']['expires_at'] <= self.clock() + 30:
                refresh = data['token'].get('refresh_token')
                if not refresh:
                    self._save(account, {'state': 'expired', 'project_ref': data['project_ref']})
                    _error('supabase_mcp_authorization_required', 409)
                try:
                    token = self._token(data, {'grant_type': 'refresh_token', 'refresh_token': refresh, 'scope': SCOPES})
                except Exception:
                    self._save(account, {'state': 'expired', 'project_ref': data['project_ref']})
                    raise
                token.setdefault('refresh_token', refresh)
                data['token'] = token
                self._save(account, data)
            rows = self._tables(data['resource'], data['token']['access_token'],
                (data['client']['client_secret'], data['token'].get('refresh_token')))
            return dict(self._public(data), tables=rows)

    def disconnect(self, actor, project_ref=None):
        with self._operation(actor, project_ref) as (account, _):
            self._save(account, {'state': 'disconnected'})
            return {'state': 'disconnected'}

    def close(self):
        with self.lock:
            self.db.close()
            os.close(self.lockfd)
