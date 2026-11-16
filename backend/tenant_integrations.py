"""Authenticated integration projection; private brokers own credentials and effects.

Register after agent_context is available. The caller supplies the existing Auth/RLS
context and membership role resolver, plus a binding registry exposing
integration_client(organization_id, agent_id). There is deliberately no global
socket fallback. Broker responses must echo the complete organization/agent/profile
identity. Public responses are a bounded allowlist, never a native response dump.
"""
import base64
import binascii
import hashlib
import json
import re
import sqlite3
import threading
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from backend.operations import BrokerError
from backend.platform import failure

PROFILE = re.compile(r'[a-z0-9][a-z0-9_-]{0,63}\Z')
CATALOG = {
    'whatsapp': ('WhatsApp', 'channel'),
    'gmail': ('Gmail', 'composio'),
    'googlecalendar': ('Google Agenda', 'composio'),
    'googledrive': ('Google Drive', 'composio'),
    'slack': ('Slack', 'composio'),
    'notion': ('Notion', 'composio'),
    'github': ('GitHub', 'composio'),
    'hubspot': ('HubSpot', 'composio'),
}
STATES = frozenset(('not_configured', 'disconnected', 'connecting', 'qr_pending',
                    'connected', 'expired', 'error', 'unsupported'))
REASONS = frozenset(('not_configured', 'profile_unsupported', 'bridge_unavailable',
                     'qr_expired', 'authorization_expired', 'connection_failed',
                     'service_unavailable', 'stale_status', 'composio_not_configured',
                     'revocation_not_supported', 'pending_command'))
MAX_QR_BYTES = 196608
PUBLIC_ERRORS = {
    'not_found': (404, 'Esta integração não está disponível para este agente.'),
    'profile_unavailable': (503, 'O perfil deste agente ainda não foi confirmado.'),
    'integration_not_configured': (503, 'Esta integração ainda não foi configurada para este agente.'),
    'integration_unsupported': (409, 'Esta integração não está disponível neste perfil.'),
    'idempotency_conflict': (409, 'Esta solicitação já foi usada para outra ação.'),
    'pending_command': (409, 'A ação anterior está sendo conferida. Atualize antes de tentar novamente.'),
    'invalid_change': (400, 'Confira os dados da conexão.'),
    'integration_revocation_unsupported': (409, 'O provedor não confirmou a revogação. Revogue o acesso no serviço de origem.'),
}


def utc_now():
    return datetime.now(timezone.utc)


def timestamp(value):
    if not isinstance(value, str) or len(value) > 48:
        raise ValueError('Invalid timestamp')
    parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if parsed.tzinfo is None:
        raise ValueError('Missing timezone')
    return parsed.astimezone(timezone.utc)


def hosted_url(value):
    """Only the documented hosted Connect Link origin; no browser-selected URL."""
    if not isinstance(value, str) or len(value) > 2048 or any(c.isspace() for c in value):
        return None
    try:
        url = urlsplit(value)
        if (url.scheme == 'https' and url.hostname == 'connect.composio.dev' and
                url.port in (None, 443) and not url.username and not url.password and
                re.fullmatch(r'/link/[A-Za-z0-9_-]+', url.path) and not url.fragment):
            return value
    except ValueError:
        pass
    return None


def png_data_url(value):
    if not isinstance(value, str) or not value.startswith('data:image/png;base64,') or len(value) > 262200:
        raise ValueError('Invalid QR image')
    try:
        data = base64.b64decode(value.partition(',')[2], validate=True)
    except (ValueError, binascii.Error):
        raise ValueError('Invalid QR image') from None
    if (not 33 <= len(data) <= MAX_QR_BYTES or data[:8] != b'\x89PNG\r\n\x1a\n' or
            data[12:16] != b'IHDR' or not 1 <= int.from_bytes(data[16:20], 'big') <= 2048 or
            not 1 <= int.from_bytes(data[20:24], 'big') <= 2048):
        raise ValueError('Invalid QR image')
    return value


def unconfigured(scope):
    return dict(zip(('organization_id', 'agent_id', 'profile_id'), scope), integrations=[])


def public_snapshot(data, scope, role, now=None):
    now = now or utc_now()
    expected = dict(zip(('organization_id', 'agent_id', 'profile_id'), scope))
    if not isinstance(data, dict) or any(data.get(key) != value for key, value in expected.items()):
        raise BrokerError('integration_response_invalid', 503)
    rows = data.get('integrations')
    if not isinstance(rows, list) or len(rows) > len(CATALOG):
        raise BrokerError('integration_response_invalid', 503)
    writable = role in ('owner', 'operator')
    values = {}
    try:
        for row in rows:
            if (not isinstance(row, dict) or row.get('id') not in CATALOG or row['id'] in values or
                    row.get('state') not in STATES or type(row.get('configured')) is not bool or
                    type(row.get('can_connect')) is not bool or type(row.get('can_disconnect')) is not bool):
                raise ValueError('Invalid integration')
            identifier, state = row['id'], row['state']
            observed = timestamp(row['observed_at'])
            reason = row.get('reason_code') if row.get('reason_code') in REASONS else None
            expires = timestamp(row['expires_at']) if row.get('expires_at') is not None else None
            fresh = -30 <= (now - observed).total_seconds() <= 120
            qr, link = None, None
            if not row['configured'] and state not in ('not_configured', 'unsupported', 'error'):
                raise ValueError('Unconfigured connection')
            if not fresh:
                state, reason = 'error', 'stale_status'
            elif state in ('qr_pending', 'connecting') and expires is not None and expires <= now:
                state, reason = 'expired', 'qr_expired' if identifier == 'whatsapp' else 'authorization_expired'
            elif state == 'qr_pending':
                if identifier != 'whatsapp' or expires is None or not 0 < (expires - now).total_seconds() <= 300:
                    raise ValueError('Invalid QR expiration')
                qr = png_data_url(row.get('qr_data_url'))
            elif state == 'connecting' and row.get('connect_url') is not None:
                link = hosted_url(row['connect_url'])
                if identifier == 'whatsapp' or not link or expires is None or not 0 < (expires - now).total_seconds() <= 86400:
                    raise ValueError('Invalid authorization link')
            values[identifier] = {
                'id': identifier, 'name': CATALOG[identifier][0], 'kind': CATALOG[identifier][1],
                'state': state, 'configured': row['configured'], 'observed_at': observed.isoformat(),
                'expires_at': expires.isoformat() if expires and state in ('connecting', 'qr_pending') else None,
                'qr_data_url': qr if writable else None, 'connect_url': link if writable else None,
                'can_connect': writable and fresh and row['configured'] and row['can_connect'],
                'can_disconnect': writable and fresh and row['configured'] and row['can_disconnect'],
                'reason_code': reason,
            }
    except (ValueError, KeyError, TypeError, OverflowError):
        raise BrokerError('integration_response_invalid', 503) from None
    for identifier, (name, kind) in CATALOG.items():
        if identifier not in values:
            values[identifier] = {'id': identifier, 'name': name, 'kind': kind,
                'state': 'not_configured', 'configured': False, 'observed_at': None,
                'expires_at': None, 'qr_data_url': None, 'connect_url': None,
                'can_connect': False, 'can_disconnect': False,
                'reason_code': 'composio_not_configured' if kind == 'composio' else 'not_configured'}
    return dict(expected, role=role, read_only=not writable,
                integrations=[values[key] for key in CATALOG], observed_at=now.isoformat())


def browser_boundary(request, mutate=False):
    origin = request.headers.get('origin')
    if (request.headers.get('x-doers-client') != 'panel' or
            request.headers.get('sec-fetch-site') == 'cross-site' or
            origin and origin != f'{request.url.scheme}://{request.url.netloc}'):
        raise failure(403, 'same_origin_required', 'Abra o painel pelo endereço da plataforma.')
    if mutate and (not origin or request.headers.get('content-type', '').split(';')[0].strip() != 'application/json'):
        raise failure(400, 'json_required', 'Envie a alteração pelo painel.')


def register_integrations_routes(app, *, agent_context, member_role, bindings):
    """Routes use existing agent_context(request, org, agent, mutate=False).

    Four-value context (user, token, org, agent) and five-value context with role
    are supported. Mutation authorization remains in agent_context. The broker
    must revalidate its own profile allowlist and persist idempotency by complete
    scope+actor+key. Status polling never starts a connection or sends a message.
    """
    def invoke(operation, request, organization_id, agent_id, profile_id, key=None, integration_id=None):
        context = agent_context(request, organization_id, agent_id, mutate=key is not None)
        user, token, org_id, scoped_id = context[:4]
        role = context[4] if len(context) == 5 else member_role(user, token, org_id)
        if not isinstance(profile_id, str) or not PROFILE.fullmatch(profile_id):
            raise failure(400, 'profile_required', 'Escolha o perfil do agente para consultar suas integrações.')
        scope = (org_id, scoped_id, profile_id)
        if key is not None and role not in ('owner', 'operator'):
            raise failure(403, 'operator_required', 'Alterações exigem acesso de operação.')
        client = bindings.integration_client(org_id, scoped_id) if bindings is not None and hasattr(bindings, 'integration_client') else None
        if client is None:
            if key is not None:
                raise failure(503, 'integration_not_configured', 'Esta integração ainda não foi configurada para este agente.')
            return public_snapshot(unconfigured(scope), scope, role)
        kwargs = {'profile_id': profile_id, 'actor_id': user['id']}
        if key is not None:
            kwargs['idempotency_key'] = key
        if integration_id is not None and integration_id != 'whatsapp':
            kwargs['integration_id'] = integration_id
        try:
            return public_snapshot(client.request(operation, org_id, scoped_id, **kwargs), scope, role)
        except BrokerError as exc:
            status, message = PUBLIC_ERRORS.get(exc.code, (503, 'Não foi possível confirmar o estado das integrações. Atualize para consultar novamente.'))
            raise failure(status, exc.code if exc.code in PUBLIC_ERRORS else 'integrations_unavailable', message) from None

    def response(data):
        return JSONResponse(data, headers={'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer', 'X-Content-Type-Options': 'nosniff'})

    @app.get('/api/agents/{agent_id}/integrations')
    async def integrations(agent_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        browser_boundary(request)
        data = await run_in_threadpool(invoke, 'integration_status', request, organization_id, agent_id, profile_id)
        return response(data)


    @app.get('/api/agents/{agent_id}/integrations/{integration_id}')
    async def integration_status(agent_id: str, integration_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        browser_boundary(request)
        if integration_id not in CATALOG:
            raise failure(404, 'not_found', 'Esta integração não está disponível.')
        data = await run_in_threadpool(invoke, 'integration_status', request, organization_id, agent_id, profile_id)
        data['integrations'] = [row for row in data['integrations'] if row['id'] == integration_id]
        return response(data)

    @app.post('/api/agents/{agent_id}/integrations/{integration_id}/{action}')
    async def integration_change(agent_id: str, integration_id: str, action: str, request: Request,
                                 organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        browser_boundary(request, True)
        if integration_id not in CATALOG or action not in ('connect', 'disconnect'):
            raise failure(404, 'not_found', 'Esta integração não está disponível.')
        raw = await request.body()
        if len(raw) > 1024:
            raise failure(413, 'invalid_change', 'A solicitação excedeu o limite permitido.')
        try:
            body = await request.json()
            if not isinstance(body, dict) or set(body) != {'idempotency_key'} or str(UUID(body['idempotency_key'])) != body['idempotency_key']:
                raise ValueError('Invalid mutation')
        except (ValueError, TypeError, AttributeError):
            raise failure(400, 'invalid_change', 'Confira os dados da conexão.') from None
        operation = ('whatsapp_' if integration_id == 'whatsapp' else 'composio_') + action
        data = await run_in_threadpool(invoke, operation, request, organization_id, agent_id, profile_id, body['idempotency_key'], integration_id)
        return response(data)

class ComposioConnectStore:
    """Optional PRIVATE broker adapter. Never construct with request-supplied config.

    One store per tenant runtime. `scope` is the binding's fixed (org, agent,
    profile), `auth_configs` maps curated toolkit IDs to private auth config IDs.
    Caller MUST check the authenticated request against this scope before invoking.
    API keys stay in process memory; OAuth credential payloads are never persisted.
    Connect links are held in the private DB and returned only while unexpired.
    Uncertain mutations remain pending and cannot automatically create duplicates.
    """
    BASE = 'https://backend.composio.dev/api/v3.1'

    def __init__(self, database, scope, api_key='', auth_configs=None, callback_url=None, transport=None):
        if (not isinstance(scope, (tuple, list)) or len(scope) != 3 or
                str(UUID(scope[0])) != scope[0] or str(UUID(scope[1])) != scope[1] or not PROFILE.fullmatch(scope[2])):
            raise ValueError('Invalid Composio scope')
        self.scope = tuple(scope)
        self.scope_key = hashlib.sha256(json.dumps(self.scope).encode()).hexdigest()
        self.user_id = 'doers_' + self.scope_key
        self.api_key, self.transport = api_key, transport
        self.auth_configs = dict(auth_configs or {})
        if any(key not in CATALOG or CATALOG[key][1] != 'composio' or not isinstance(value, str) or
               not re.fullmatch(r'ac_[A-Za-z0-9_-]{1,120}', value) for key, value in self.auth_configs.items()):
            raise ValueError('Invalid Composio auth config')
        if callback_url is not None:
            parsed = urlsplit(callback_url)
            if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or
                    parsed.fragment or any(c.isspace() for c in callback_url) or len(callback_url) > 2048):
                raise ValueError('Invalid private callback URL')
        self.callback_url = callback_url
        self.lock = threading.RLock()
        self.db = sqlite3.connect(database, isolation_level=None, timeout=12, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.executescript('''
          CREATE TABLE IF NOT EXISTS composio_connections (
            scope TEXT NOT NULL, toolkit TEXT NOT NULL, account TEXT NOT NULL,
            auth_config TEXT NOT NULL, link TEXT, expires TEXT, PRIMARY KEY(scope,toolkit));
          CREATE TABLE IF NOT EXISTS composio_commands (
            scope TEXT NOT NULL, actor TEXT NOT NULL, key TEXT NOT NULL, toolkit TEXT NOT NULL,
            action TEXT NOT NULL, state TEXT NOT NULL, error TEXT,
            PRIMARY KEY(scope,actor,key));
        ''')

    def close(self):
        self.db.close()

    def _http(self, method, path, body=None):
        try:
            with httpx.Client(timeout=8, follow_redirects=False, trust_env=False, transport=self.transport) as client:
                with client.stream(method, self.BASE + path, json=body,
                                   headers={'x-api-key': self.api_key, 'Accept': 'application/json'}) as response:
                    if response.status_code not in (200, 201):
                        if method == 'POST' and path.endswith('/revoke') and response.status_code in (400, 409):
                            raise BrokerError('integration_revocation_unsupported', 409)
                        raise BrokerError('integration_upstream_unavailable', 503)
                    raw = bytearray()
                    for chunk in response.iter_bytes():
                        raw.extend(chunk)
                        if len(raw) > 512 * 1024:
                            raise ValueError('Response too large')
                    value = json.loads(raw)
                    if not isinstance(value, dict):
                        raise ValueError('Invalid response')
                    return value
        except BrokerError:
            raise
        except (httpx.HTTPError, ValueError, TypeError):
            raise BrokerError('integration_upstream_unavailable', 503) from None

    def _row(self, toolkit):
        return self.db.execute('SELECT * FROM composio_connections WHERE scope=? AND toolkit=?',
                               (self.scope_key, toolkit)).fetchone()

    def _pending(self, toolkit):
        return self.db.execute("SELECT 1 FROM composio_commands WHERE scope=? AND toolkit=? AND state='pending'",
                               (self.scope_key, toolkit)).fetchone() is not None

    def _account(self, toolkit, row):
        data = self._http('GET', '/connected_accounts/' + row['account'])
        if (data.get('id') != row['account'] or data.get('user_id') != self.user_id or
                data.get('auth_config', {}).get('id') != row['auth_config'] or
                data.get('toolkit', {}).get('slug') != toolkit):
            raise BrokerError('integration_response_invalid', 503)
        return data

    def status(self, toolkit):
        if toolkit not in CATALOG or CATALOG[toolkit][1] != 'composio':
            raise BrokerError('not_found', 404)
        configured = bool(self.api_key and self.auth_configs.get(toolkit))
        result = {'id': toolkit, 'state': 'disconnected' if configured else 'not_configured',
            'configured': configured, 'observed_at': utc_now().isoformat(), 'expires_at': None,
            'qr_data_url': None, 'connect_url': None, 'can_connect': configured, 'can_disconnect': False,
            'reason_code': None if configured else 'composio_not_configured'}
        if not configured:
            return result
        with self.lock:
            if self._pending(toolkit):
                return dict(result, state='error', can_connect=False, reason_code='pending_command')
            row = self._row(toolkit)
            if row is None:
                return result
            if row['auth_config'] != self.auth_configs[toolkit]:
                return dict(result, state='error', can_connect=False, reason_code='not_configured')
            try:
                data = self._account(toolkit, row)
                status = data.get('status')
                if status == 'ACTIVE' and data.get('is_disabled') is not True:
                    return dict(result, state='connected', can_connect=False, can_disconnect=True)
                if status in ('INITIATED', 'INITIALIZING', 'PENDING', 'INACTIVE') and data.get('is_disabled') is not True:
                    expires = timestamp(row['expires']) if row['expires'] else None
                    if expires and expires > utc_now() and hosted_url(row['link']):
                        return dict(result, state='connecting', can_connect=False, can_disconnect=True,
                                    connect_url=row['link'], expires_at=expires.isoformat())
                    return dict(result, state='expired', can_disconnect=True, reason_code='authorization_expired')
                if status in ('REVOKED', 'DISABLED') or data.get('is_disabled') is True:
                    return result
                if status in ('EXPIRED', 'FAILED'):
                    return dict(result, state='expired' if status == 'EXPIRED' else 'error',
                                can_disconnect=True, reason_code='authorization_expired' if status == 'EXPIRED' else 'connection_failed')
                return dict(result, state='error', can_connect=False, reason_code='service_unavailable')
            except (BrokerError, ValueError, TypeError, AttributeError):
                return dict(result, state='error', can_connect=False, reason_code='service_unavailable')

    def snapshot(self):
        return [self.status(toolkit) for toolkit, (_, kind) in CATALOG.items() if kind == 'composio']

    def mutate(self, action, toolkit, actor_id, idempotency_key):
        if action not in ('connect', 'disconnect') or toolkit not in self.auth_configs or not self.api_key:
            raise BrokerError('integration_not_configured', 503)
        try:
            if str(UUID(actor_id)) != actor_id or str(UUID(idempotency_key)) != idempotency_key:
                raise ValueError('Invalid identity')
        except (ValueError, TypeError, AttributeError):
            raise BrokerError('invalid_change', 400) from None
        command = (self.scope_key, actor_id, idempotency_key)
        with self.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                previous = self.db.execute('SELECT * FROM composio_commands WHERE scope=? AND actor=? AND key=?', command).fetchone()
                if previous:
                    if (previous['toolkit'], previous['action']) != (toolkit, action):
                        raise BrokerError('idempotency_conflict', 409)
                    if previous['state'] == 'pending':
                        raise BrokerError('pending_command', 409)
                    if previous['state'] == 'failed':
                        raise BrokerError(previous['error'], 409)
                elif self._pending(toolkit):
                    raise BrokerError('pending_command', 409)
                else:
                    self.db.execute('INSERT INTO composio_commands VALUES(?,?,?,?,?,?,NULL)', (*command, toolkit, action, 'pending'))
                self.db.execute('COMMIT')
            except Exception:
                self.db.execute('ROLLBACK')
                raise
            if previous:
                return self.status(toolkit)
            try:
                row = self._row(toolkit)
                if action == 'connect':
                    # Reuse a known active/pending account instead of duplicating authorization.
                    current = self._account(toolkit, row) if row is not None else None
                    reuse = current is not None and (current.get('status') == 'ACTIVE' or
                        current.get('status') in ('INITIATED', 'INITIALIZING', 'PENDING') and
                        row['expires'] and timestamp(row['expires']) > utc_now()) and current.get('is_disabled') is not True
                    if not reuse:
                        body = {'auth_config_id': self.auth_configs[toolkit], 'user_id': self.user_id}
                        if self.callback_url:
                            body['callback_url'] = self.callback_url
                        data = self._http('POST', '/connected_accounts/link', body)
                        link, account, expires = hosted_url(data.get('redirect_url')), data.get('connected_account_id'), timestamp(data.get('expires_at'))
                        if (not link or not isinstance(account, str) or not re.fullmatch(r'ca_[A-Za-z0-9_-]{1,120}', account) or
                                not 0 < (expires - utc_now()).total_seconds() <= 86400):
                            raise BrokerError('integration_response_invalid', 503)
                        self.db.execute('INSERT OR REPLACE INTO composio_connections VALUES(?,?,?,?,?,?)',
                            (self.scope_key, toolkit, account, self.auth_configs[toolkit], link, expires.isoformat()))
                elif row is not None:
                    current = self._account(toolkit, row)
                    if current.get('status') != 'REVOKED':
                        data = self._http('POST', '/connected_accounts/' + row['account'] + '/revoke', {})
                        if (data.get('connected_account', {}).get('id') != row['account'] or
                                data.get('connected_account', {}).get('status') != 'REVOKED'):
                            raise BrokerError('integration_response_invalid', 503)
                    self.db.execute('DELETE FROM composio_connections WHERE scope=? AND toolkit=?', (self.scope_key, toolkit))
                self.db.execute("UPDATE composio_commands SET state='applied' WHERE scope=? AND actor=? AND key=?", command)
            except BrokerError as exc:
                # A definitive refusal may be retried with another intentional command.
                # Timeouts/unknown HTTP outcomes remain pending, never auto-replayed.
                if exc.code == 'integration_revocation_unsupported':
                    self.db.execute("UPDATE composio_commands SET state='failed',error=? WHERE scope=? AND actor=? AND key=?", (exc.code, *command))
                raise
            except (ValueError, TypeError, AttributeError):
                raise BrokerError('integration_response_invalid', 503) from None
            return self.status(toolkit)

