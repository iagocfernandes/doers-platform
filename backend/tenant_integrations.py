"""Authenticated integration projection; private brokers own credentials and effects.

Register after agent_context is available. The caller supplies the existing Auth/RLS
context and membership role resolver, plus a binding registry exposing
integration_client(organization_id, agent_id). There is deliberately no global
socket fallback. Broker responses must echo the complete organization/agent/profile
identity. Public responses are a bounded allowlist, never a native response dump.
"""
import base64
import binascii
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import re
import sqlite3
import threading
import time
from collections import OrderedDict
from datetime import datetime, timezone
from typing import Optional
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from backend import integration_capabilities as access
from backend.gmail_send import SEND_TOOL, approval_available, build_message, mailbox, verify_approval, verify_command
from backend import clickup_office as clickup
from backend import clickup_destination_configuration as clickup_destination
from backend import notion_office as notion
from backend import notion_destination_configuration as notion_destination
from backend.operations import BrokerError
from backend.platform import failure
from backend.whatsapp_account import verified_number
from backend import whatsapp_pairing_contract as pairing
from backend.integration_catalog_data import CATALOG_AREA_BY_PROVIDER, CATALOG_CATEGORIES, catalog_category, suggested_catalog
from backend.integration_oauth_permissions import GOOGLE_AUTH, granted_permissions, oauth_scopes, public_permissions

PROFILE = re.compile(r'[a-z0-9][a-z0-9_-]{0,63}\Z')
TOOLKIT = re.compile(r'[a-z0-9_][a-z0-9_-]{0,63}\Z')
AUTH_SCHEME = re.compile(r'[A-Z][A-Z0-9_]{0,39}\Z')
CATALOG_PAGE_SIZE = 24
MAX_CONNECTIONS = 32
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
                     'revocation_not_supported', 'pending_command')) | pairing.REASONS
MAX_QR_BYTES = 196608
PUBLIC_ERRORS = {
    'not_found': (404, 'Esta integração não está disponível para este agente.'),
    'profile_unavailable': (503, 'O perfil deste agente ainda não foi confirmado.'),
    'integration_not_configured': (503, 'Esta integração ainda não foi configurada para este agente.'),
    'integration_setup_required': (503, 'Ative o serviço de integrações deste ambiente para continuar a conexão.'),
    'integration_catalog_unavailable': (503, 'O catálogo de ferramentas não respondeu. Tente novamente.'),
    'integration_limit': (409, 'O limite de conexões deste agente foi atingido.'),
    'integration_unavailable': (503, 'O serviço de integrações está indisponível para este perfil.'),
    'integration_unsupported': (409, 'Esta integração não está disponível neste perfil.'),
    'idempotency_conflict': (409, 'Esta solicitação já foi usada para outra ação.'),
    'pending_command': (409, 'A ação anterior está sendo conferida. Atualize antes de tentar novamente.'),
    'invalid_change': (400, 'Confira os dados da conexão.'),
    'native_maintenance_required': (409, 'A janela de pareamento precisa estar ativa.'),
    'native_session_preserved': (409, 'O Hermes preservou a sessão existente do WhatsApp.'),
    'native_session_metadata_required': (409, 'A equipe precisa conferir as permissões da sessão original.'),
    'native_pairing_recovery': (409, 'A tentativa anterior precisa de conferência pelo operador.'),
    'native_passkey_required': (409, 'O WhatsApp pediu confirmação por chave de acesso.'),
    'integration_revocation_unsupported': (409, 'O provedor não confirmou a revogação. Revogue o acesso no serviço de origem.'),
}


def toolkit_id(value):
    return isinstance(value, str) and TOOLKIT.fullmatch(value) is not None and value not in ('whatsapp', 'catalog')


def bounded_text(value, maximum, empty=False):
    if (not isinstance(value, str) or len(value) > maximum or not empty and not value.strip() or
            any(ord(char) < 32 for char in value)):
        raise ValueError('Invalid public text')
    return value.strip()


def schemes(values):
    if not isinstance(values, list) or len(values) > 16:
        raise ValueError('Invalid authentication schemes')
    result = []
    for value in values:
        if not isinstance(value, str) or not AUTH_SCHEME.fullmatch(value.upper()):
            raise ValueError('Invalid authentication scheme')
        if value.upper() not in result:
            result.append(value.upper())
    return result


def toolkit_metadata(value, upstream=False):
    if not isinstance(value, dict):
        raise ValueError('Invalid toolkit')
    identifier = value.get('slug' if upstream else 'id')
    if not toolkit_id(identifier):
        raise ValueError('Invalid toolkit identifier')
    auth = value.get('auth_schemes')
    if auth is None and upstream:
        details = value.get('auth_config_details', [])
        if not isinstance(details, list) or len(details) > 16:
            raise ValueError('Invalid authentication details')
        auth = [item.get('mode') for item in details if isinstance(item, dict)]
    managed_values = value.get('composio_managed_auth_schemes' if upstream else 'managed_auth_schemes', [])
    managed = schemes([] if managed_values is None and upstream else managed_values)
    auth = schemes(auth or [])
    supported = bool(set(managed) & {'OAUTH2', 'OAUTH1', 'DCR_OAUTH'} or 'API_KEY' in auth)
    if upstream:
        # Only public, native, non-local toolkits may create automatic auth configs.
        supported = supported and value.get('type', 'native') == 'native' and value.get('access', 'all') == 'all' and value.get('is_local_toolkit') is not True and value.get('enabled') is not False and not value.get('no_auth')
        meta = value.get('meta') or {}
        description = meta.get('description', '') if isinstance(meta, dict) else ''
        if description is None:
            description = ''
        if not isinstance(description, str) or len(description) > 16000:
            raise ValueError('Invalid toolkit description')
        description = ' '.join(description.split())[:600]
    else:
        if value.get('kind') != 'composio' or type(value.get('can_connect')) is not bool:
            raise ValueError('Invalid toolkit metadata')
        supported = supported and value['can_connect']
        description = value.get('description', '')
    categories = (value.get('meta') or {}).get('categories', []) if upstream and isinstance(value.get('meta') or {}, dict) else value.get('categories', [])
    if not isinstance(categories, list) or len(categories) > 32:
        raise ValueError('Invalid categories')
    category_ids = []
    for category in categories:
        category_value = (category.get('id') or category.get('slug')) if isinstance(category, dict) else category
        slug = bounded_text(category_value, 120)
        area = CATALOG_AREA_BY_PROVIDER.get(slug, slug)
        if area not in category_ids:
            category_ids.append(area)
    return {'id': identifier, 'name': bounded_text(value.get('name'), 120), 'kind': 'composio',
            'description': bounded_text(description, 600, empty=True), 'auth_schemes': auth,
            'managed_auth_schemes': managed, 'can_connect': supported, 'categories': category_ids}


def connection_setup(configured=False):
    return {'configured': bool(configured), 'state': 'ready' if configured else 'required',
            'reason_code': None if configured else 'composio_not_configured'}


def catalog_parameters(query='', cursor=None):
    query = bounded_text(query, 100, empty=True)
    if cursor is not None and (not isinstance(cursor, str) or len(cursor) != 36 or str(UUID(cursor)) != cursor):
        raise ValueError('Invalid cursor')
    return query, cursor


def curated_items(query=''):
    return [{'id': identifier, 'name': name, 'kind': kind, 'description': '',
             'auth_schemes': ['OAUTH2'], 'managed_auth_schemes': ['OAUTH2'], 'can_connect': True}
            for identifier, (name, kind) in CATALOG.items()
            if kind == 'composio' and (not query or query.casefold() in (name + ' ' + identifier).casefold())]


def public_catalog(data, scope, role):
    expected = dict(zip(('organization_id', 'agent_id', 'profile_id'), scope))
    try:
        if not isinstance(data, dict) or any(data.get(key) != value for key, value in expected.items()):
            raise ValueError('Invalid scope')
        setup = data.get('connection_setup', {})
        if type(setup.get('configured')) is not bool:
            raise ValueError('Invalid setup')
        rows, cursor = data.get('items'), data.get('next_cursor')
        if not isinstance(rows, list) or len(rows) > CATALOG_PAGE_SIZE or cursor is not None and str(UUID(cursor)) != cursor:
            raise ValueError('Invalid catalog')
        items = [toolkit_metadata(row) for row in rows]
        if len({row['id'] for row in items}) != len(items):
            raise ValueError('Duplicate toolkit')
        for row in items:
            row['can_connect'] = setup['configured'] and role in ('owner', 'operator') and row['can_connect']
            row['setup_required'] = not setup['configured']
            row['suggested'] = not setup['configured']
        return dict(expected, items=items, next_cursor=cursor, read_only=role not in ('owner', 'operator'),
                    connection_setup=connection_setup(setup['configured']))
    except (ValueError, TypeError, AttributeError):
        raise BrokerError('integration_response_invalid', 503) from None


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
    return dict(zip(('organization_id', 'agent_id', 'profile_id'), scope), integrations=[], connection_setup=connection_setup())


def connection_guidance(item, permissions, actions=()):
    """Describe current account consent and read actions admitted by the broker."""
    state, reason = item['state'], item['reason_code']
    verified = state == 'connected'
    account_state = ('verified' if verified else 'pending' if state == 'connecting'
                     else 'unverified' if state == 'error' else 'not_connected')
    if reason == 'pending_command' or state == 'unsupported':
        next_step = 'contact_admin'
    elif actions:
        next_step = 'ask_agent'
    elif verified:
        next_step = 'verify_agent_access'
    elif state == 'error':
        next_step = 'retry_status'
    elif state == 'connecting':
        next_step = 'complete_authorization'
    elif item['setup_required']:
        next_step = 'activate_service'
    else:
        next_step = 'authorize_account'
    return {
        'account': {'state': account_state, 'verified': verified,
                    'observed_at': item['observed_at'] if verified else None, **permissions},
        'agent_access': {'state': 'available' if actions else 'not_verified', 'verified': False,
                         'capabilities': list(actions), 'reason_code': None if actions else 'agent_tools_not_verified'},
        'next_step': next_step,
    }


def public_read_actions(toolkit, names):
    if not isinstance(names, list) or not 0 < len(names) <= 16 or not all(isinstance(name, str) for name in names):
        return []
    known = access.READ_ACTIONS
    return list(dict.fromkeys(known[name].label for name in names if name in known and known[name].toolkit == toolkit))


def public_snapshot(data, scope, role, now=None):
    now = now or utc_now()
    expected = dict(zip(('organization_id', 'agent_id', 'profile_id'), scope))
    if not isinstance(data, dict) or any(data.get(key) != value for key, value in expected.items()):
        raise BrokerError('integration_response_invalid', 503)
    rows = data.get('integrations')
    if not isinstance(rows, list) or len(rows) > MAX_CONNECTIONS + len(CATALOG):
        raise BrokerError('integration_response_invalid', 503)
    writable = role in ('owner', 'operator')
    setup = data.get('connection_setup', {})
    if not isinstance(setup, dict) or type(setup.get('configured', False)) is not bool:
        raise BrokerError('integration_response_invalid', 503)
    configuration_setup = data.get('configuration_setup', {'available': False})
    if not isinstance(configuration_setup, dict) or type(configuration_setup.get('available')) is not bool:
        raise BrokerError('integration_response_invalid', 503)
    runtime_setup = data.get('runtime_setup', {'available': False})
    if not isinstance(runtime_setup, dict) or type(runtime_setup.get('available')) is not bool:
        raise BrokerError('integration_response_invalid', 503)
    values = {}
    permissions_by_id, actions_by_id = {}, {}
    try:
        for row in rows:
            if (not isinstance(row, dict) or not (row.get('id') in CATALOG or toolkit_id(row.get('id'))) or row['id'] in values or
                    row.get('state') not in STATES or type(row.get('configured')) is not bool or
                    type(row.get('can_connect')) is not bool or type(row.get('can_disconnect')) is not bool):
                raise ValueError('Invalid integration')
            identifier, state = row['id'], row['state']
            native_pairing = identifier == 'whatsapp' and row.get('connection_mode') == 'native'
            channel_write = role == 'owner' if native_pairing else writable
            metadata = None
            if identifier not in CATALOG:
                if row.get('catalog_verified') is not True:
                    raise ValueError('Toolkit not verified')
                metadata = toolkit_metadata(dict(row, can_connect=True))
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
                'id': identifier, 'name': metadata['name'] if metadata else CATALOG[identifier][0],
                'kind': 'composio' if metadata else CATALOG[identifier][1],
                'state': state, 'configured': row['configured'], 'observed_at': observed.isoformat(),
                'expires_at': expires.isoformat() if expires and state in ('connecting', 'qr_pending') else None,
                'qr_data_url': qr if channel_write else None, 'connect_url': link if writable else None,
                'can_connect': channel_write and fresh and row['can_connect'],
                'can_disconnect': channel_write and fresh and row['configured'] and row['can_disconnect'],
                'reason_code': reason,
                'setup_required': identifier != 'whatsapp' and not setup.get('configured', False),
            }
            if native_pairing:
                projected = values[identifier]
                projected['connection_mode'] = 'native'
                projected['active_session'] = fresh and (state == 'connected' or row.get('active_session') is True)
                if state == 'connected':
                    projected['can_disconnect'] = False
                if not channel_write:
                    projected['expires_at'] = None
                if projected['can_disconnect']:
                    attempt_id = row['pairing_attempt_id']
                    if not isinstance(attempt_id, str) or str(UUID(attempt_id)) != attempt_id:
                        raise ValueError('Invalid pairing attempt')
                    projected['pairing_attempt_id'] = attempt_id
            if identifier == 'whatsapp' and writable and (state == 'connected' or
                    native_pairing and values[identifier]['active_session']):
                number = verified_number(row.get('connected_number'))
                if number:
                    values[identifier]['connected_number'] = number
            if metadata:
                values[identifier].update({key: metadata[key] for key in ('description', 'auth_schemes', 'managed_auth_schemes')})
            if fresh and state == row['state'] and row.get('catalog_verified') is True and 'capability' in row:
                proof = access.checked_capability(row['capability'], scope, identifier, access.OFFICE_CHAT,
                                                  writable=writable)
                if proof['account']['state'] != state:
                    raise BrokerError('integration_response_invalid', 503)
                values[identifier]['capability'] = proof
                actions_by_id[identifier] = [item['label'] for item in proof['actions']]
            if state == 'connected' and row.get('catalog_verified') is True:
                permissions_by_id[identifier] = public_permissions(identifier, row)
                if 'capability' not in row:
                    actions_by_id[identifier] = public_read_actions(identifier, row.get('agent_read_actions'))
    except (ValueError, KeyError, TypeError, OverflowError):
        raise BrokerError('integration_response_invalid', 503) from None
    for identifier, (name, kind) in CATALOG.items():
        if identifier not in values:
            # A ready service may omit an account when its observation budget is
            # exhausted. Missing proof must not become a claim of missing setup.
            unavailable = kind == 'composio' and setup.get('configured', False)
            values[identifier] = {'id': identifier, 'name': name, 'kind': kind,
                'state': 'error' if unavailable else 'not_configured',
                'configured': unavailable, 'observed_at': None,
                'expires_at': None, 'qr_data_url': None, 'connect_url': None,
                'can_connect': writable and kind == 'composio' and not unavailable, 'can_disconnect': False,
                'setup_required': kind == 'composio' and not unavailable,
                'reason_code': 'service_unavailable' if unavailable else
                               'composio_not_configured' if kind == 'composio' else 'not_configured'}
    for item in values.values():
        if item['kind'] == 'composio':
            identifier = item['id']
            item.update(connection_guidance(item, permissions_by_id.get(identifier, {}), actions_by_id.get(identifier, ())))
    return dict(expected, role=role, read_only=not writable,
                integrations=[values[key] for key in CATALOG] + [value for key, value in values.items() if key not in CATALOG],
                configuration_setup={'available': configuration_setup['available']},
                runtime_setup={'available': runtime_setup['available']},
                observed_at=now.isoformat(), connection_setup=connection_setup(setup.get('configured', False)))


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
    from backend.integration_configurations import register_configuration_routes
    register_configuration_routes(app, agent_context=agent_context, member_role=member_role, bindings=bindings)
    from backend.notion_destination_configuration import register_routes as register_notion_destination_routes
    register_notion_destination_routes(app, agent_context=agent_context, member_role=member_role, bindings=bindings)
    from backend.clickup_destination_configuration import register_routes as register_clickup_destination_routes
    register_clickup_destination_routes(app, agent_context=agent_context, member_role=member_role, bindings=bindings)
    from backend.integration_runtime_routes import register_runtime_routes
    register_runtime_routes(app, agent_context=agent_context, member_role=member_role, bindings=bindings)
    from backend.supabase_mcp_routes import register_supabase_mcp_routes
    register_supabase_mcp_routes(app, agent_context=agent_context, member_role=member_role, bindings=bindings)
    def invoke(operation, request, organization_id, agent_id, profile_id, key=None, integration_id=None, query='', cursor=None, category='', action_context=None):
        context = agent_context(request, organization_id, agent_id, mutate=key is not None)
        user, token, org_id, scoped_id = context[:4]
        role = context[4] if len(context) == 5 else member_role(user, token, org_id)
        if not isinstance(profile_id, str) or not PROFILE.fullmatch(profile_id):
            raise failure(400, 'profile_required', 'Escolha o perfil do agente para consultar suas integrações.')
        scope = (org_id, scoped_id, profile_id)
        if key is not None and role not in ('owner', 'operator'):
            raise failure(403, 'operator_required', 'Alterações exigem acesso de operação.')
        client = bindings.integration_configuration_client(org_id, scoped_id) if bindings is not None and hasattr(bindings, 'integration_configuration_client') else None
        if client is None:
            client = bindings.integration_client(org_id, scoped_id) if bindings is not None and hasattr(bindings, 'integration_client') else None
        if client is None:
            if key is not None:
                code = 'integration_setup_required' if integration_id != 'whatsapp' else 'integration_not_configured'
                raise failure(503, code, PUBLIC_ERRORS[code][1])
            if operation == 'integration_catalog':
                try:
                    result = suggested_catalog(scope, query, cursor, category, CATALOG_PAGE_SIZE)
                except ValueError:
                    raise failure(400, 'invalid_change', 'Atualize a busca de ferramentas.') from None
                return public_catalog(dict(unconfigured(scope), **result), scope, role)
            if operation == access.CAPABILITY_OPERATION:
                if action_context == access.PANEL_ASSISTANT:
                    status, message = PUBLIC_ERRORS['profile_unavailable']
                    raise failure(status, 'profile_unavailable', message)
                return access.capability(scope, integration_id, action_context)
            return public_snapshot(unconfigured(scope), scope, role)
        kwargs = {'profile_id': profile_id, 'actor_id': user['id']}
        if key is not None:
            kwargs['idempotency_key'] = key
        if integration_id is not None and integration_id != 'whatsapp':
            kwargs['integration_id'] = integration_id
        if operation == access.CAPABILITY_OPERATION:
            kwargs['context'] = action_context
        if operation == 'integration_catalog':
            kwargs.update(query=query, cursor=cursor)
            if category:
                kwargs['category'] = category
        try:
            data = client.request(operation, org_id, scoped_id, **kwargs)
            if operation == 'integration_status' and role == 'owner' and isinstance(data, dict):
                current = data.get('integrations')
                if isinstance(current, list) and any(isinstance(row, dict) and row.get('id') == 'whatsapp' and
                        row.get('connection_mode') == 'native' for row in current):
                    try:
                        observed = client.request(pairing.STATUS, org_id, scoped_id, **kwargs)
                        if all(observed.get(name) == value for name, value in zip(
                                ('organization_id', 'agent_id', 'profile_id'), scope)):
                            [replacement] = observed['integrations']
                            if replacement.get('id') == 'whatsapp' and replacement.get('connection_mode') == 'native':
                                data = dict(data, integrations=[replacement if isinstance(row, dict) and
                                    row.get('id') == 'whatsapp' else row for row in current])
                    except (BrokerError, KeyError, ValueError, TypeError, AttributeError):
                        pass
            if operation == access.CAPABILITY_OPERATION:
                return access.checked_capability(data, scope, integration_id, action_context,
                                                 writable=role in ('owner', 'operator'),
                                                 reveal_destination=role == 'owner')
            return (public_catalog if operation == 'integration_catalog' else public_snapshot)(data, scope, role)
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

    # This static path must precede /{integration_id}.
    @app.get('/api/agents/{agent_id}/integrations/catalog')
    async def integration_catalog(agent_id: str, request: Request, organization_id: Optional[str] = None,
                                  profile_id: Optional[str] = None, query: str = '', cursor: Optional[str] = None, category: str = ''):
        browser_boundary(request)
        try:
            query, cursor = catalog_parameters(query, cursor)
            category = catalog_category(category)
        except ValueError:
            raise failure(400, 'invalid_change', 'Confira a busca de ferramentas.') from None
        data = await run_in_threadpool(invoke, 'integration_catalog', request, organization_id, agent_id, profile_id,
                                      query=query, cursor=cursor, category=category)
        return response(data)

    @app.get('/api/agents/{agent_id}/integrations/{integration_id}')
    async def integration_status(agent_id: str, integration_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        browser_boundary(request)
        if integration_id != 'whatsapp' and not toolkit_id(integration_id):
            raise failure(404, 'not_found', 'Esta integração não está disponível.')
        data = await run_in_threadpool(invoke, 'integration_status', request, organization_id, agent_id, profile_id)
        data['integrations'] = [row for row in data['integrations'] if row['id'] == integration_id]
        if not data['integrations']:
            raise failure(404, 'not_found', 'Esta integração não está disponível.')
        return response(data)

    @app.get('/api/agents/{agent_id}/integrations/{integration_id}/capabilities')
    async def integration_capabilities(agent_id: str, integration_id: str, request: Request,
                                       organization_id: Optional[str] = None, profile_id: Optional[str] = None,
                                       context: str = ''):
        browser_boundary(request)
        if not toolkit_id(integration_id):
            raise failure(404, 'not_found', 'Esta integração não está disponível.')
        try:
            access.context_required(context)
            if context == access.WHATSAPP_PRIVATE:
                raise BrokerError('integration_context_unsupported', 403)
        except BrokerError:
            raise failure(400, 'invalid_change', 'Informe o contexto de uso da integração.') from None
        data = await run_in_threadpool(invoke, access.CAPABILITY_OPERATION, request, organization_id,
                                       agent_id, profile_id, integration_id=integration_id, action_context=context)
        return response(data)

    def change_native_pairing(request, organization_id, agent_id, profile_id, operation, key, parameters):
        context = agent_context(request, organization_id, agent_id, mutate=True)
        user, token, org, agent = context[:4]
        role = context[4] if len(context) == 5 else member_role(user, token, org)
        if role != 'owner':
            raise failure(403, 'owner_required', 'Somente o titular pode parear o WhatsApp do Steve.')
        if profile_id != 'default':
            raise failure(409, 'integration_unsupported', PUBLIC_ERRORS['integration_unsupported'][1])
        client = bindings.integration_configuration_client(org, agent) if bindings is not None and hasattr(
            bindings, 'integration_configuration_client') else None
        if client is None:
            raise failure(503, 'integration_not_configured', PUBLIC_ERRORS['integration_not_configured'][1])
        try:
            result = client.request(operation, org, agent, profile_id=profile_id, actor_id=user['id'],
                                    idempotency_key=key, **parameters)
            data = public_snapshot(result, (org, agent, profile_id), role)
            data['integrations'] = [row for row in data['integrations'] if row['id'] == 'whatsapp']
            if data['integrations'][0].get('connection_mode') != 'native':
                raise BrokerError('integration_unavailable', 503)
            return data
        except BrokerError as exc:
            status, message = PUBLIC_ERRORS.get(exc.code, PUBLIC_ERRORS['integration_unavailable'])
            raise failure(status, exc.code if exc.code in PUBLIC_ERRORS else 'integration_unavailable', message) from None

    @app.post('/api/agents/{agent_id}/integrations/whatsapp/native-pairing/{action}')
    async def native_pairing_change(agent_id: str, action: str, request: Request,
                                    organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        browser_boundary(request, True)
        if action not in ('connect', 'disconnect'):
            raise failure(404, 'not_found', 'Esta operação não está disponível.')
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > pairing.MAX_BODY_BYTES:
                raise failure(413, 'invalid_change', 'A solicitação excedeu o limite permitido.')
            raw.extend(chunk)
        try:
            body = json.loads(raw)
            fields = {'idempotency_key', 'attempt_id'} if action == 'disconnect' else {'idempotency_key'}
            if not isinstance(body, dict) or set(body) != fields or any(
                    not isinstance(body[field], str) or str(UUID(body[field])) != body[field] for field in fields):
                raise ValueError()
        except (ValueError, TypeError, AttributeError):
            raise failure(400, 'invalid_change', 'Confira os dados da conexão.') from None
        key = body.pop('idempotency_key')
        operation = pairing.START if action == 'connect' else pairing.CANCEL
        return response(await run_in_threadpool(change_native_pairing, request, organization_id, agent_id,
                                                profile_id, operation, key, body))

    @app.post('/api/agents/{agent_id}/integrations/{integration_id}/{action}')
    async def integration_change(agent_id: str, integration_id: str, action: str, request: Request,
                                 organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        browser_boundary(request, True)
        if (integration_id != 'whatsapp' and not toolkit_id(integration_id)) or action not in ('connect', 'disconnect'):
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

    def __init__(self, database, scope, api_key='', auth_configs=None, callback_url=None, transport=None,
                 approval_database=None, clickup_lists=None, notion_sources=None, slack_executor=None,
                 slack_delivery_authority=None):
        if (not isinstance(clickup_lists or [], (tuple, list)) or any(
                not isinstance(item, str) or not re.fullmatch(r"[0-9]{1,24}", item) for item in (clickup_lists or []))):
            raise ValueError("Invalid ClickUp list policy")
        self.clickup_lists = frozenset(clickup_lists or [])
        if not isinstance(notion_sources or [], (tuple, list)):
            raise ValueError('Invalid Notion source policy')
        try:
            if any(not isinstance(item, str) or str(UUID(item)) != item for item in (notion_sources or [])):
                raise ValueError
        except (ValueError, TypeError, AttributeError):
            raise ValueError('Invalid Notion source policy') from None
        self.notion_sources = frozenset(notion_sources or [])
        if (slack_executor is not None and
                (not isinstance(slack_executor, dict) or set(slack_executor) != {'enabled', 'account_ref'}
                 or type(slack_executor['enabled']) is not bool
                 or not isinstance(slack_executor['account_ref'], str)
                 or not access.ACCOUNT_REF.fullmatch(slack_executor['account_ref']))):
            raise ValueError('Invalid Slack executor policy')
        self.slack_executor = dict(slack_executor) if slack_executor is not None else None
        if slack_delivery_authority is not None and not callable(slack_delivery_authority):
            raise ValueError('Invalid Slack delivery authority')
        self.slack_delivery_authority = slack_delivery_authority
        if (not isinstance(scope, (tuple, list)) or len(scope) != 3 or
                str(UUID(scope[0])) != scope[0] or str(UUID(scope[1])) != scope[1] or not PROFILE.fullmatch(scope[2])):
            raise ValueError('Invalid Composio scope')
        self.scope = tuple(scope)
        self.scope_key = hashlib.sha256(json.dumps(self.scope).encode()).hexdigest()
        self.user_id = 'doers_' + self.scope_key
        self.api_key, self.transport = api_key, transport
        self.auth_configs = dict(auth_configs or {})
        if len(self.auth_configs) > MAX_CONNECTIONS or any(not toolkit_id(key) or not isinstance(value, str) or
               not re.fullmatch(r'ac_[A-Za-z0-9_-]{1,120}', value) for key, value in self.auth_configs.items()):
            raise ValueError('Invalid Composio auth config')
        if callback_url is not None:
            parsed = urlsplit(callback_url)
            if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or
                    parsed.fragment or any(c.isspace() for c in callback_url) or len(callback_url) > 2048):
                raise ValueError('Invalid private callback URL')
        self.callback_url = callback_url
        self.approval_database = Path(approval_database).resolve().as_uri() + '?mode=ro' if approval_database else None
        self.lock = threading.RLock()
        self.catalog_cache = OrderedDict()
        self.status_cache = {}
        self.snapshot_offset = 0
        self.request_context = threading.local()
        self.db = sqlite3.connect(database, isolation_level=None, timeout=1, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.executescript('''
          CREATE TABLE IF NOT EXISTS composio_connections (
            scope TEXT NOT NULL, toolkit TEXT NOT NULL, account TEXT NOT NULL,
            auth_config TEXT NOT NULL, link TEXT, expires TEXT, PRIMARY KEY(scope,toolkit));
          CREATE TABLE IF NOT EXISTS composio_consent_actors (
            scope TEXT NOT NULL, toolkit TEXT NOT NULL, account TEXT NOT NULL,
            actor TEXT NOT NULL, PRIMARY KEY(scope,toolkit));
          CREATE TABLE IF NOT EXISTS composio_commands (
            scope TEXT NOT NULL, actor TEXT NOT NULL, key TEXT NOT NULL, toolkit TEXT NOT NULL,
            action TEXT NOT NULL, state TEXT NOT NULL, error TEXT,
            PRIMARY KEY(scope,actor,key));
          CREATE TABLE IF NOT EXISTS composio_writes (
            scope TEXT NOT NULL, actor TEXT NOT NULL, key TEXT NOT NULL,
            digest TEXT NOT NULL, receipt TEXT, PRIMARY KEY(scope,actor,key));
          CREATE TABLE IF NOT EXISTS composio_auth_configs (
            scope TEXT NOT NULL, toolkit TEXT NOT NULL, config TEXT NOT NULL,
            scheme TEXT NOT NULL, PRIMARY KEY(scope,toolkit));
          CREATE TABLE IF NOT EXISTS composio_toolkits (
            scope TEXT NOT NULL, toolkit TEXT NOT NULL, metadata TEXT NOT NULL,
            observed REAL NOT NULL, PRIMARY KEY(scope,toolkit));
          CREATE TABLE IF NOT EXISTS composio_catalog_cursors (
            id TEXT PRIMARY KEY, scope TEXT NOT NULL, query TEXT NOT NULL,
            upstream TEXT NOT NULL, expires REAL NOT NULL);
          CREATE TABLE IF NOT EXISTS composio_notion_destinations (
            scope TEXT PRIMARY KEY, state TEXT NOT NULL, actor TEXT NOT NULL,
            account TEXT NOT NULL, account_ref TEXT NOT NULL, revision INTEGER NOT NULL, data TEXT);
          CREATE TABLE IF NOT EXISTS composio_notion_destination_validations (
            id TEXT PRIMARY KEY, scope TEXT NOT NULL, actor TEXT NOT NULL, account TEXT NOT NULL,
            account_ref TEXT NOT NULL, revision INTEGER NOT NULL, data TEXT NOT NULL, expires REAL NOT NULL);
          CREATE TABLE IF NOT EXISTS composio_notion_destination_commands (
            scope TEXT NOT NULL, actor TEXT NOT NULL, key TEXT NOT NULL,
            digest TEXT NOT NULL, result TEXT NOT NULL, PRIMARY KEY(scope,actor,key));
          CREATE TABLE IF NOT EXISTS composio_clickup_destinations (
            scope TEXT PRIMARY KEY, state TEXT NOT NULL, actor TEXT NOT NULL,
            account TEXT NOT NULL, account_ref TEXT NOT NULL, revision INTEGER NOT NULL, data TEXT);
          CREATE TABLE IF NOT EXISTS composio_clickup_destination_validations (
            id TEXT PRIMARY KEY, scope TEXT NOT NULL, actor TEXT NOT NULL, account TEXT NOT NULL,
            account_ref TEXT NOT NULL, revision INTEGER NOT NULL, data TEXT NOT NULL, expires REAL NOT NULL);
          CREATE TABLE IF NOT EXISTS composio_clickup_destination_commands (
            scope TEXT NOT NULL, actor TEXT NOT NULL, key TEXT NOT NULL,
            digest TEXT NOT NULL, result TEXT NOT NULL, PRIMARY KEY(scope,actor,key));
        ''')

    def close(self):
        self.db.close()

    @contextmanager
    def budget(self, seconds=9):
        previous = getattr(self.request_context, 'deadline', None)
        self.request_context.deadline = min(previous or float('inf'), time.monotonic() + seconds)
        try:
            yield
        finally:
            if previous is None:
                del self.request_context.deadline
            else:
                self.request_context.deadline = previous

    @contextmanager
    def _locked(self):
        remaining = getattr(self.request_context, 'deadline', time.monotonic() + 1) - time.monotonic()
        if remaining <= 0 or not self.lock.acquire(timeout=min(1, remaining)):
            raise BrokerError('integration_upstream_unavailable', 503)
        try:
            yield
        finally:
            self.lock.release()

    def _http(self, method, path, body=None, params=None):
        try:
            remaining = getattr(self.request_context, 'deadline', time.monotonic() + 6) - time.monotonic()
            if remaining <= 0:
                raise BrokerError('integration_upstream_unavailable', 503)
            timeout = httpx.Timeout(connect=min(2, remaining / 4), read=min(2, remaining / 2),
                                    write=min(1, remaining / 8), pool=min(1, remaining / 8))
            with httpx.Client(timeout=timeout, follow_redirects=False, trust_env=False, transport=self.transport) as client:
                with client.stream(method, self.BASE + path, json=body, params=params,
                                   headers={'x-api-key': self.api_key, 'Accept': 'application/json'}) as response:
                    if response.status_code not in (200, 201):
                        if method == 'GET' and path.startswith('/toolkits/') and response.status_code == 404:
                            raise BrokerError('not_found', 404)
                        if method == 'POST' and path.endswith('/revoke') and response.status_code in (400, 409):
                            raise BrokerError('integration_revocation_unsupported', 409)
                        raise BrokerError('integration_upstream_unavailable', 503)
                    raw = bytearray()
                    for chunk in response.iter_bytes():
                        raw.extend(chunk)
                        if len(raw) > 512 * 1024 or time.monotonic() > getattr(self.request_context, 'deadline', float('inf')):
                            raise ValueError('Response too large')
                    value = json.loads(raw)
                    if not isinstance(value, dict):
                        raise ValueError('Invalid response')
                    return value
        except BrokerError:
            raise
        except (httpx.HTTPError, ValueError, TypeError):
            raise BrokerError('integration_upstream_unavailable', 503) from None

    def setup(self):
        return connection_setup(bool(self.api_key))

    def _metadata(self, toolkit):
        row = self.db.execute('SELECT metadata FROM composio_toolkits WHERE scope=? AND toolkit=?',
                              (self.scope_key, toolkit)).fetchone()
        return json.loads(row['metadata']) if row else next((item for item in curated_items() if item['id'] == toolkit), None)

    def _save_metadata(self, metadata):
        # A cache of safe public fields, never native tool URLs, commands or credentials.
        self.db.execute('INSERT OR REPLACE INTO composio_toolkits VALUES(?,?,?,?)',
                        (self.scope_key, metadata['id'], json.dumps(metadata), time.time()))
        self.db.execute('''DELETE FROM composio_toolkits WHERE scope=? AND toolkit IN (
            SELECT toolkit FROM composio_toolkits WHERE scope=?
            AND toolkit NOT IN (SELECT toolkit FROM composio_connections WHERE scope=?)
            AND toolkit NOT IN (SELECT toolkit FROM composio_auth_configs WHERE scope=?)
            ORDER BY observed DESC LIMIT -1 OFFSET 1000)''', (self.scope_key,) * 4)

    def _toolkit(self, toolkit):
        if not toolkit_id(toolkit):
            raise BrokerError('not_found', 404)
        data = self._http('GET', '/toolkits/' + toolkit)
        try:
            metadata = toolkit_metadata(data, upstream=True)
            if metadata['id'] != toolkit:
                raise ValueError('Toolkit mismatch')
        except (ValueError, TypeError, AttributeError):
            raise BrokerError('integration_response_invalid', 503) from None
        with self._locked():
            self._save_metadata(metadata)
        return metadata, data

    def catalog(self, query='', cursor=None, category=''):
        try:
            query, cursor = catalog_parameters(query, cursor)
            category = catalog_category(category)
        except (ValueError, TypeError, AttributeError):
            raise BrokerError('invalid_change', 400) from None
        if not self.api_key:
            try:
                return suggested_catalog(self.scope, query, cursor, category, CATALOG_PAGE_SIZE)
            except ValueError:
                raise BrokerError('invalid_change', 400) from None
        cache_key = (query, cursor, category)
        filter_key = json.dumps([query, category]) if category else query
        with self._locked():
            self.db.execute('DELETE FROM composio_catalog_cursors WHERE expires<?', (time.time(),))
            upstream_cursor = None
            if cursor:
                entry = self.db.execute('SELECT upstream FROM composio_catalog_cursors WHERE id=? AND scope=? AND query=? AND expires>?',
                                        (cursor, self.scope_key, filter_key, time.time())).fetchone()
                if entry is None:
                    raise BrokerError('invalid_change', 400)
                upstream_cursor = entry['upstream']
            cached = self.catalog_cache.get(cache_key)
            if cached and time.monotonic() - cached[0] < 60:
                self.catalog_cache.move_to_end(cache_key)
                return cached[1]
        params = {'limit': CATALOG_PAGE_SIZE, 'type': 'native', 'sort_by': 'usage', 'include_deprecated': 'false'}
        if category:
            params['category'] = CATALOG_CATEGORIES[category][0]
        if query:
            params['search'] = query
        if upstream_cursor:
            params['cursor'] = upstream_cursor
        try:
            data = self._http('GET', '/toolkits', params=params)
            raw, upstream_next = data.get('items'), data.get('next_cursor')
            if upstream_next == '':
                upstream_next = None
            if not isinstance(raw, list) or len(raw) > CATALOG_PAGE_SIZE:
                raise ValueError('Invalid catalog page')
            if upstream_next is not None:
                bounded_text(upstream_next, 512)
            items = []
            for value in raw:
                # WhatsApp is exclusively the native tenant channel, never a marketplace alias.
                if isinstance(value, dict) and value.get('slug') == 'whatsapp':
                    continue
                items.append(toolkit_metadata(value, upstream=True))
            if len({item['id'] for item in items}) != len(items):
                raise ValueError('Duplicate toolkit')
        except (ValueError, TypeError, AttributeError):
            raise BrokerError('integration_catalog_unavailable', 503) from None
        next_cursor = None
        with self._locked():
            for item in items:
                self._save_metadata(item)
            if upstream_next:
                next_cursor = str(uuid4())
                self.db.execute('INSERT INTO composio_catalog_cursors VALUES(?,?,?,?,?)',
                                (next_cursor, self.scope_key, filter_key, upstream_next, time.time() + 600))
                self.db.execute('DELETE FROM composio_catalog_cursors WHERE scope=? AND id IN (SELECT id FROM composio_catalog_cursors WHERE scope=? ORDER BY expires DESC LIMIT -1 OFFSET 128)', (self.scope_key, self.scope_key))
            result = dict(items=items, next_cursor=next_cursor, connection_setup=self.setup())
            self.catalog_cache[cache_key] = (time.monotonic(), result)
            while len(self.catalog_cache) > 32:
                self.catalog_cache.popitem(last=False)
        return result

    def _config(self, toolkit):
        if toolkit in self.auth_configs:
            return self.auth_configs[toolkit]
        row = self.db.execute('SELECT config FROM composio_auth_configs WHERE scope=? AND toolkit=?',
                              (self.scope_key, toolkit)).fetchone()
        return row['config'] if row else None

    def _create_config(self, toolkit, metadata, native):
        existing = self._config(toolkit)
        if existing:
            return existing
        managed = bool(set(metadata['managed_auth_schemes']) & {'OAUTH2', 'OAUTH1', 'DCR_OAUTH'})
        if managed:
            options = {'type': 'use_composio_managed_auth'}
        elif 'API_KEY' in metadata['auth_schemes']:
            # API keys are entered at Composio's hosted page, never this panel/API.
            details = [item for item in native.get('auth_config_details', []) if isinstance(item, dict) and item.get('mode', '').upper() == 'API_KEY']
            if not details or any(item.get('fields', {}).get('auth_config_creation', {}).get('required') for item in details):
                raise BrokerError('integration_unsupported', 409)
            options = {'type': 'use_custom_auth', 'auth_scheme': 'API_KEY', 'credentials': {}}
        else:
            raise BrokerError('integration_unsupported', 409)
        data = self._http('POST', '/auth_configs', {'toolkit': {'slug': toolkit}, 'auth_config': options})
        config = data.get('auth_config', {})
        identifier, scheme = config.get('id'), config.get('auth_scheme')
        if (data.get('toolkit', {}).get('slug') != toolkit or not isinstance(identifier, str) or
                not re.fullmatch(r'ac_[A-Za-z0-9_-]{1,120}', identifier) or not isinstance(scheme, str) or
                scheme.upper() not in (metadata['managed_auth_schemes'] if managed else ['API_KEY']) or
                managed and config.get('is_composio_managed') is not True):
            raise BrokerError('integration_response_invalid', 503)
        self.db.execute('INSERT INTO composio_auth_configs VALUES(?,?,?,?)', (self.scope_key, toolkit, identifier, scheme.upper()))
        return identifier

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

    def _notion_policy(self):
        return self.db.execute('SELECT * FROM composio_notion_destinations WHERE scope=?',
                               (self.scope_key,)).fetchone()

    def _notion_source_ids(self, actor_id, row, account_ref):
        policy = self._notion_policy()
        if policy is None:
            return self.notion_sources if len(self.notion_sources) == 1 else frozenset()
        if (policy['state'] != 'active' or policy['actor'] != actor_id or
                policy['account'] != row['account'] or policy['account_ref'] != account_ref):
            return frozenset()
        try:
            return frozenset((notion.checked_configured_source(json.loads(policy['data']))['source_id'],))
        except (BrokerError, json.JSONDecodeError, TypeError):
            raise BrokerError('integration_response_invalid', 503) from None

    def _notion_selected(self, actor_id, row, account_ref, *, load_binding):
        policy = self._notion_policy()
        if policy is not None:
            if policy['state'] != 'active':
                return None
            try:
                return notion.checked_configured_source(json.loads(policy['data']))
            except (BrokerError, json.JSONDecodeError, TypeError):
                raise BrokerError('integration_response_invalid', 503) from None
        if not load_binding or len(self.notion_sources) != 1:
            return None
        source_id = next(iter(self.notion_sources))
        source = notion.read_source(self._http, row['account'], self.user_id, {'data_source_id': source_id})
        return notion.configured_source(source, origin='binding')

    def notion_destination_snapshot(self, actor_id):
        with self._locked():
            policy = self._notion_policy()
            revision = policy['revision'] if policy else 0
            origin = ('revoked' if policy and policy['state'] == 'revoked' else
                      'owner' if policy else 'binding' if self.notion_sources else 'none')
            status = self.status('notion', actor_id)
            row, ref, selected, effective = self._row('notion'), None, None, False
            if status['state'] == 'connected' and row is not None and self._consent_owned('notion', row, actor_id):
                ref = self._account_ref('notion', row['account'])
                selected = self._notion_selected(actor_id, row, ref, load_binding=True)
                effective = bool(self._notion_source_ids(actor_id, row, ref))
            elif policy and policy['state'] == 'active':
                selected = self._notion_selected(actor_id, policy, policy['account_ref'], load_binding=False)
            if policy and policy['state'] == 'revoked':
                state = 'revoked'
            elif selected is None:
                state = 'unselected' if status['state'] == 'connected' else 'account_unavailable'
            elif not effective:
                state = 'account_changed'
            else:
                state = 'selected'
            operations = ([notion.CREATE, notion.UPDATE]
                          if state == 'selected' and approval_available(self.approval_database) else [])
            return dict(zip(('organization_id', 'agent_id', 'profile_id'), self.scope), integration_id='notion',
                        account={'state': status['state'], 'ref': ref}, destination=selected,
                        revision=revision, origin=origin, state=state, operations=operations, available=True)

    def notion_destination_sources(self, actor_id, query):
        with self._locked():
            row, _account = self._active_read_account('notion', actor_id)
            result = notion.discover_sources(self._http, row['account'], self.user_id, query)
            return dict(zip(('organization_id', 'agent_id', 'profile_id'), self.scope), integration_id='notion',
                        account={'state': 'connected', 'ref': self._account_ref('notion', row['account'])},
                        available=True, **result)

    def validate_notion_destination(self, actor_id, source_id, expected_revision, key):
        if type(expected_revision) is not int or not 0 <= expected_revision < 2147483647:
            raise BrokerError('invalid_change', 400)
        try:
            source_id = str(UUID(source_id)) if isinstance(source_id, str) else None
        except (ValueError, TypeError, AttributeError):
            source_id = None
        if source_id is None:
            raise BrokerError('invalid_change', 400)
        with self._locked():
            digest = hashlib.sha256(json.dumps([expected_revision, source_id, False], separators=(',', ':')).encode()).hexdigest()
            previous = self.db.execute('SELECT digest FROM composio_notion_destination_commands '
                                       'WHERE scope=? AND actor=? AND key=?',
                                       (self.scope_key, actor_id, key)).fetchone()
            if previous:
                if previous['digest'] != digest:
                    raise BrokerError('idempotency_conflict', 409)
                return dict(zip(('organization_id', 'agent_id', 'profile_id'), self.scope),
                            validation_id=key)
            policy = self._notion_policy()
            if (policy['revision'] if policy else 0) != expected_revision:
                raise BrokerError('revision_conflict', 409)
            row, _account = self._active_read_account('notion', actor_id)
            ref = self._account_ref('notion', row['account'])
            source = notion.configured_source(
                notion.read_source(self._http, row['account'], self.user_id, {'data_source_id': source_id}),
                origin='owner')
            validation_id = str(uuid4())
            self.db.execute('DELETE FROM composio_notion_destination_validations WHERE scope=? AND expires<?',
                            (self.scope_key, time.time()))
            self.db.execute('INSERT INTO composio_notion_destination_validations VALUES(?,?,?,?,?,?,?,?)',
                (validation_id, self.scope_key, actor_id, row['account'], ref, expected_revision,
                 json.dumps(source, ensure_ascii=False, separators=(',', ':')), time.time() + 120))
            return dict(zip(('organization_id', 'agent_id', 'profile_id'), self.scope),
                        validation_id=validation_id)

    def mutate_notion_destination(self, actor_id, key, expected_revision, *, validation_id=None,
                                  source_id=None, revoke=False):
        try:
            if str(UUID(actor_id)) != actor_id or str(UUID(key)) != key:
                raise ValueError
            if type(expected_revision) is not int or not 0 <= expected_revision < 2147483647:
                raise ValueError
            if not revoke:
                if str(UUID(validation_id)) != validation_id:
                    raise ValueError
                source_id = str(UUID(source_id))
        except (BrokerError, ValueError, TypeError, AttributeError):
            raise BrokerError('invalid_change', 400) from None
        digest = hashlib.sha256(json.dumps([expected_revision, source_id, revoke], separators=(',', ':')).encode()).hexdigest()
        command = (self.scope_key, actor_id, key)
        with self._locked():
            old = self.db.execute('SELECT digest,result FROM composio_notion_destination_commands '
                                  'WHERE scope=? AND actor=? AND key=?', command).fetchone()
            if old:
                if old['digest'] != digest:
                    raise BrokerError('idempotency_conflict', 409)
                return json.loads(old['result'])
            policy = self._notion_policy()
            if (policy['revision'] if policy else 0) != expected_revision:
                raise BrokerError('revision_conflict', 409)
            row = self._row('notion')
            owned_row = row is not None and self._consent_owned('notion', row, actor_id)
            if not revoke and not owned_row:
                raise BrokerError('integration_access_denied', 403)
            account = (row['account'] if owned_row else policy['account'] if policy else '')
            ref = (self._account_ref('notion', row['account']) if owned_row else policy['account_ref'] if policy else '')
            data, state = None, 'revoked'
            if not revoke:
                validation = self.db.execute('SELECT * FROM composio_notion_destination_validations '
                    'WHERE id=? AND scope=? AND actor=? AND expires>?',
                    (validation_id, self.scope_key, actor_id, time.time())).fetchone()
                if (validation is None or validation['account'] != row['account'] or
                        validation['account_ref'] != ref or validation['revision'] != expected_revision):
                    raise BrokerError('integration_access_denied', 403)
                data, state = validation['data'], 'active'
                if notion.checked_configured_source(json.loads(data))['source_id'] != source_id:
                    raise BrokerError('integration_access_denied', 403)
            revision = expected_revision + 1
            self.db.execute('BEGIN IMMEDIATE')
            try:
                current = self._notion_policy()
                if (current['revision'] if current else 0) != expected_revision:
                    raise BrokerError('revision_conflict', 409)
                locked_row = self._row('notion')
                if not revoke:
                    if (locked_row is None or locked_row['account'] != row['account'] or
                            self._account_ref('notion', locked_row['account']) != ref or
                            not self._consent_owned('notion', locked_row, actor_id)):
                        raise BrokerError('integration_access_denied', 403)
                self.db.execute('INSERT OR REPLACE INTO composio_notion_destinations VALUES(?,?,?,?,?,?,?)',
                    (self.scope_key, state, actor_id, account, ref, revision, data))
                if validation_id:
                    self.db.execute('DELETE FROM composio_notion_destination_validations WHERE id=?', (validation_id,))
                selected = notion.checked_configured_source(json.loads(data)) if data is not None else None
                result = dict(zip(('organization_id', 'agent_id', 'profile_id'), self.scope), integration_id='notion',
                              account={'state': 'connected' if owned_row else 'disconnected',
                                       'ref': ref if owned_row else None}, destination=selected,
                              revision=revision, origin='owner' if selected else 'revoked',
                              state='selected' if selected else 'revoked',
                              operations=([notion.CREATE, notion.UPDATE]
                                          if selected and approval_available(self.approval_database) else []),
                              available=True)
                encoded = json.dumps(result, ensure_ascii=False, separators=(',', ':'))
                self.db.execute('INSERT INTO composio_notion_destination_commands VALUES(?,?,?,?,?)',
                                (*command, digest, encoded))
                self.db.execute('COMMIT')
            except Exception:
                if self.db.in_transaction:
                    self.db.execute('ROLLBACK')
                raise
            self.status_cache.pop('notion', None)
            return result

    def _clickup_policy(self):
        return self.db.execute('SELECT * FROM composio_clickup_destinations WHERE scope=?',
                               (self.scope_key,)).fetchone()

    def _clickup_list_ids(self, actor_id, row, account_ref):
        policy = self._clickup_policy()
        if policy is None:
            return self.clickup_lists if len(self.clickup_lists) == 1 else frozenset()
        if (policy['state'] != 'active' or policy['actor'] != actor_id or
                policy['account'] != row['account'] or policy['account_ref'] != account_ref):
            return frozenset()
        try:
            return frozenset((clickup.checked_configured_list(json.loads(policy['data']))['list_id'],))
        except (BrokerError, json.JSONDecodeError, TypeError):
            raise BrokerError('integration_response_invalid', 503) from None

    def _clickup_selected(self, actor_id, row, account_ref, *, load_binding):
        policy = self._clickup_policy()
        if policy is not None:
            if policy['state'] != 'active':
                return None
            try:
                return clickup.checked_configured_list(json.loads(policy['data']))
            except (BrokerError, json.JSONDecodeError, TypeError):
                raise BrokerError('integration_response_invalid', 503) from None
        if not load_binding or len(self.clickup_lists) != 1:
            return None
        list_id = next(iter(self.clickup_lists))
        target = clickup.get_list(self._http, row['account'], self.user_id, list_id)
        return clickup.configured_list({'list_id': target['id'], 'name': target['name']}, origin='binding')

    def clickup_destination_snapshot(self, actor_id):
        with self._locked():
            policy = self._clickup_policy()
            revision = policy['revision'] if policy else 0
            origin = ('revoked' if policy and policy['state'] == 'revoked' else
                      'owner' if policy else 'binding' if self.clickup_lists else 'none')
            status = self.status('clickup', actor_id)
            row, ref, selected, effective = self._row('clickup'), None, None, False
            if status['state'] == 'connected' and row is not None and self._consent_owned('clickup', row, actor_id):
                ref = self._account_ref('clickup', row['account'])
                selected = self._clickup_selected(actor_id, row, ref, load_binding=True)
                effective = bool(self._clickup_list_ids(actor_id, row, ref))
            elif policy and policy['state'] == 'active':
                selected = self._clickup_selected(actor_id, policy, policy['account_ref'], load_binding=False)
            if policy and policy['state'] == 'revoked':
                state = 'revoked'
            elif selected is None:
                state = 'unselected' if status['state'] == 'connected' else 'account_unavailable'
            elif not effective:
                state = 'account_changed'
            else:
                state = 'selected'
            operations = ([clickup.CREATE, clickup.UPDATE]
                          if state == 'selected' and approval_available(self.approval_database) else [])
            return dict(zip(('organization_id', 'agent_id', 'profile_id'), self.scope), integration_id='clickup',
                        account={'state': status['state'], 'ref': ref}, destination=selected,
                        revision=revision, origin=origin, state=state, operations=operations, available=True)

    def clickup_destination_lists(self, actor_id, query):
        with self._locked():
            row, _account = self._active_read_account('clickup', actor_id)
            result = clickup.discover_lists(self._http, row['account'], self.user_id, query)
            return dict(zip(('organization_id', 'agent_id', 'profile_id'), self.scope), integration_id='clickup',
                        account={'state': 'connected', 'ref': self._account_ref('clickup', row['account'])},
                        available=True, **result)

    def validate_clickup_destination(self, actor_id, list_id, expected_revision, key):
        if (type(expected_revision) is not int or not 0 <= expected_revision < 2147483647 or
                not isinstance(list_id, str) or not re.fullmatch(r'[0-9]{1,24}', list_id)):
            raise BrokerError('invalid_change', 400)
        with self._locked():
            digest = hashlib.sha256(json.dumps([expected_revision, list_id, False],
                                               separators=(',', ':')).encode()).hexdigest()
            previous = self.db.execute('SELECT digest FROM composio_clickup_destination_commands '
                                       'WHERE scope=? AND actor=? AND key=?',
                                       (self.scope_key, actor_id, key)).fetchone()
            if previous:
                if previous['digest'] != digest:
                    raise BrokerError('idempotency_conflict', 409)
                return dict(zip(('organization_id', 'agent_id', 'profile_id'), self.scope), validation_id=key)
            policy = self._clickup_policy()
            if (policy['revision'] if policy else 0) != expected_revision:
                raise BrokerError('revision_conflict', 409)
            row, _account = self._active_read_account('clickup', actor_id)
            ref = self._account_ref('clickup', row['account'])
            try:
                selected = clickup.read_configured_list(
                    self._http, row['account'], self.user_id, list_id, origin='owner')
            except BrokerError as exc:
                if exc.code == 'clickup_task_rejected':
                    raise BrokerError('clickup_destination_not_found', 409) from None
                raise
            validation_id = str(uuid4())
            self.db.execute('DELETE FROM composio_clickup_destination_validations WHERE scope=? AND expires<?',
                            (self.scope_key, time.time()))
            self.db.execute('INSERT INTO composio_clickup_destination_validations VALUES(?,?,?,?,?,?,?,?)',
                (validation_id, self.scope_key, actor_id, row['account'], ref, expected_revision,
                 json.dumps(selected, ensure_ascii=False, separators=(',', ':')), time.time() + 120))
            return dict(zip(('organization_id', 'agent_id', 'profile_id'), self.scope),
                        validation_id=validation_id)

    def mutate_clickup_destination(self, actor_id, key, expected_revision, *, validation_id=None,
                                   list_id=None, revoke=False):
        try:
            if str(UUID(actor_id)) != actor_id or str(UUID(key)) != key:
                raise ValueError
            if type(expected_revision) is not int or not 0 <= expected_revision < 2147483647:
                raise ValueError
            if not revoke:
                if str(UUID(validation_id)) != validation_id or not re.fullmatch(r'[0-9]{1,24}', list_id or ''):
                    raise ValueError
        except (ValueError, TypeError, AttributeError):
            raise BrokerError('invalid_change', 400) from None
        digest = hashlib.sha256(json.dumps([expected_revision, list_id, revoke],
                                           separators=(',', ':')).encode()).hexdigest()
        command = (self.scope_key, actor_id, key)
        with self._locked():
            old = self.db.execute('SELECT digest,result FROM composio_clickup_destination_commands '
                                  'WHERE scope=? AND actor=? AND key=?', command).fetchone()
            if old:
                if old['digest'] != digest:
                    raise BrokerError('idempotency_conflict', 409)
                return json.loads(old['result'])
            policy = self._clickup_policy()
            if (policy['revision'] if policy else 0) != expected_revision:
                raise BrokerError('revision_conflict', 409)
            row = self._row('clickup')
            owned_row = row is not None and self._consent_owned('clickup', row, actor_id)
            if not revoke and not owned_row:
                raise BrokerError('integration_access_denied', 403)
            account = row['account'] if owned_row else policy['account'] if policy else ''
            ref = (self._account_ref('clickup', row['account']) if owned_row else
                   policy['account_ref'] if policy else '')
            data, state = None, 'revoked'
            if not revoke:
                validation = self.db.execute('SELECT * FROM composio_clickup_destination_validations '
                    'WHERE id=? AND scope=? AND actor=? AND expires>?',
                    (validation_id, self.scope_key, actor_id, time.time())).fetchone()
                if (validation is None or validation['account'] != row['account'] or
                        validation['account_ref'] != ref or validation['revision'] != expected_revision):
                    raise BrokerError('integration_access_denied', 403)
                data, state = validation['data'], 'active'
                if clickup.checked_configured_list(json.loads(data))['list_id'] != list_id:
                    raise BrokerError('integration_access_denied', 403)
            revision = expected_revision + 1
            self.db.execute('BEGIN IMMEDIATE')
            try:
                current = self._clickup_policy()
                if (current['revision'] if current else 0) != expected_revision:
                    raise BrokerError('revision_conflict', 409)
                locked_row = self._row('clickup')
                if not revoke and (locked_row is None or locked_row['account'] != row['account'] or
                        self._account_ref('clickup', locked_row['account']) != ref or
                        not self._consent_owned('clickup', locked_row, actor_id)):
                    raise BrokerError('integration_access_denied', 403)
                self.db.execute('INSERT OR REPLACE INTO composio_clickup_destinations VALUES(?,?,?,?,?,?,?)',
                    (self.scope_key, state, actor_id, account, ref, revision, data))
                if validation_id:
                    self.db.execute('DELETE FROM composio_clickup_destination_validations WHERE id=?',
                                    (validation_id,))
                selected = clickup.checked_configured_list(json.loads(data)) if data is not None else None
                result = dict(zip(('organization_id', 'agent_id', 'profile_id'), self.scope),
                              integration_id='clickup',
                              account={'state': 'connected' if owned_row else 'disconnected',
                                       'ref': ref if owned_row else None}, destination=selected,
                              revision=revision, origin='owner' if selected else 'revoked',
                              state='selected' if selected else 'revoked',
                              operations=([clickup.CREATE, clickup.UPDATE]
                                          if selected and approval_available(self.approval_database) else []),
                              available=True)
                encoded = json.dumps(result, ensure_ascii=False, separators=(',', ':'))
                self.db.execute('INSERT INTO composio_clickup_destination_commands VALUES(?,?,?,?,?)',
                                (*command, digest, encoded))
                self.db.execute('COMMIT')
            except Exception:
                if self.db.in_transaction:
                    self.db.execute('ROLLBACK')
                raise
            self.status_cache.pop('clickup', None)
            return result

    def _account_action_names(self, toolkit, account, actor_id=None, row=None):
        names = [name for name, action in access.READ_ACTIONS.items() if action.toolkit == toolkit]
        notion_sources = (self._notion_source_ids(actor_id, row, self._account_ref(toolkit, row['account']))
                          if toolkit == 'notion' and actor_id is not None and row is not None else self.notion_sources)
        if toolkit == 'notion' and not notion_sources:
            names = [name for name in names if name != 'notion_read_source']
        if toolkit == 'notion' and notion_sources and approval_available(self.approval_database):
            names.extend((notion.CREATE, notion.UPDATE))
        clickup_lists = (self._clickup_list_ids(actor_id, row, self._account_ref(toolkit, row['account']))
                         if toolkit == 'clickup' and actor_id is not None and row is not None else
                         self.clickup_lists)
        if toolkit == 'clickup' and clickup_lists and approval_available(self.approval_database):
            names.extend((clickup.CREATE, clickup.UPDATE))
        if (toolkit == 'slack' and self.slack_executor
                and self.slack_executor['enabled'] is True
                and self.slack_executor['account_ref'] == self._account_ref(toolkit, account['id'])):
            names.append(access.SLACK_RECEIVE_AND_REPLY)
        if toolkit != 'gmail':
            return names
        scopes = oauth_scopes(account)
        full = 'https://mail.google.com/'
        modify, readonly, send, compose, metadata = (GOOGLE_AUTH + 'gmail.' + value
            for value in ('modify', 'readonly', 'send', 'compose', 'metadata'))
        if scopes is not None and not scopes & {full, modify, readonly}:
            names = []
        # The adapter reads the mailbox identity before sending.
        if (scopes and scopes & {full, modify, compose, send} and scopes & {full, modify, compose, readonly, metadata}
                and approval_available(self.approval_database)):
            names.append(SEND_TOOL)
        return names

    def _account_ref(self, toolkit, account_id):
        return hashlib.sha256(f"{self.scope_key}:{toolkit}:{account_id}".encode()).hexdigest()

    def _consent_owned(self, toolkit, row, actor_id):
        consent = self.db.execute(
            'SELECT actor FROM composio_consent_actors WHERE scope=? AND toolkit=? AND account=?',
            (self.scope_key, toolkit, row['account']),
        ).fetchone()
        return consent is not None and consent['actor'] == actor_id

    def _capability(self, toolkit, actor_id, context, status):
        state = status['state']
        if state != 'connected' or self._pending(toolkit):
            reason = ('integration_authorization_required' if state == 'expired' else
                      'integration_not_connected' if state in ('disconnected', 'connecting') else
                      'integration_unavailable')
            return access.capability(self.scope, toolkit, context, state, reason=reason)
        row = self._row(toolkit)
        if row is None or row['auth_config'] != self._config(toolkit):
            return access.capability(self.scope, toolkit, context, state, reason='integration_not_connected')
        if not self._consent_owned(toolkit, row, actor_id):
            return access.capability(self.scope, toolkit, context, state, reason='integration_access_denied')
        ref = self._account_ref(toolkit, row['account'])
        supported = [name for name, action in access.ACTIONS.items() if action.toolkit == toolkit]
        permitted = [name for name in supported if access.context_allows(name, context)]
        eligible = status.get('account_action_names', ())
        names = [name for name in permitted if name in eligible]
        reason = (None if names else 'integration_action_unsupported' if not supported else
                  'integration_context_unsupported' if not permitted else 'integration_authorization_required')
        destination_options = {}
        if toolkit == 'notion':
            policy = self._notion_policy()
            selected = (self._notion_selected(actor_id, row, ref, load_binding=True)
                        if self._notion_source_ids(actor_id, row, ref) else None)
            destination_options = {
                'destination': selected,
                'destination_revision': policy['revision'] if policy else 0,
            }
        elif toolkit == 'clickup':
            policy = self._clickup_policy()
            selected = (self._clickup_selected(actor_id, row, ref, load_binding=True)
                        if self._clickup_list_ids(actor_id, row, ref) else None)
            destination_options = {
                'destination': selected,
                'destination_revision': policy['revision'] if policy else 0,
            }
        return access.capability(self.scope, toolkit, context, state, account_ref=ref, names=names,
                                 reason=reason, **destination_options)

    def capabilities(self, toolkit, actor_id, context):
        with self._locked():
            observed = self.status(toolkit, actor_id)
            if observed['state'] == 'connected':
                self.status_cache[toolkit] = (time.monotonic(), dict(observed))
            else:
                self.status_cache.pop(toolkit, None)
            return self._capability(toolkit, actor_id, context, observed)

    def _active_read_account(self, toolkit, actor_id, account_ref=None):
        if not self.api_key or self._pending(toolkit):
            raise BrokerError('integration_unavailable', 503)
        row = self._row(toolkit)
        if row is None or row['auth_config'] != self._config(toolkit):
            raise BrokerError('integration_not_connected', 409)
        if not self._consent_owned(toolkit, row, actor_id):
            raise BrokerError('integration_access_denied', 403)
        if account_ref is not None and self._account_ref(toolkit, row['account']) != account_ref:
            raise BrokerError('integration_access_denied', 403)
        try:
            account = self._account(toolkit, row)
            if (account.get('status') != 'ACTIVE' or account.get('is_disabled') is True or
                    account['auth_config'].get('is_disabled') is True):
                raise BrokerError('integration_authorization_required', 409)
        except BrokerError:
            self.status_cache.pop(toolkit, None)
            raise
        cached = self.status_cache.get(toolkit)
        if cached and cached[1].get('account_action_names') != self._account_action_names(toolkit, account, actor_id, row):
            self.status_cache.pop(toolkit, None)
        return row, account

    def slack_auth_test(self, actor_id, account_ref):
        """Prove the effective Slack principal without exposing account credentials."""
        if not isinstance(account_ref, str) or not access.ACCOUNT_REF.fullmatch(account_ref):
            raise BrokerError('invalid_change', 400)
        with self._locked():
            row, account = self._active_read_account('slack', actor_id, account_ref)
            if access.SLACK_RECEIVE_AND_REPLY not in self._account_action_names('slack', account):
                raise BrokerError('integration_authorization_required', 409)
            from backend.slack_runtime_identity import composio_slack_auth_test
            return composio_slack_auth_test(self._http, row['account'], self.user_id)

    def slack_post_message(self, actor_id, account_ref, team_id, channel_id,
                           thread_ts, text, idempotency_key):
        """Post to one authorized thread through the current Slack account."""
        if not isinstance(account_ref, str) or not access.ACCOUNT_REF.fullmatch(account_ref):
            raise BrokerError('invalid_change', 400)
        with self._locked():
            # Same-UID tenant peers are not an authorization boundary. Production
            # keeps this operation unavailable until the runtime injects an
            # independent current membership/binding authority.
            if self.slack_delivery_authority is None:
                raise BrokerError('integration_unavailable', 503)
            from backend.slack_composio_transport import office_delivery_proof
            proof = office_delivery_proof(
                self.approval_database, (*self.scope[:2], actor_id, self.scope[2]),
                account_ref, idempotency_key, team_id=team_id, channel_id=channel_id,
                thread_ts=thread_ts, text=text)
            allowed = self.slack_delivery_authority(
                organization_id=self.scope[0], agent_id=self.scope[1], actor_id=actor_id,
                profile_id=self.scope[2], account_ref=account_ref, team_id=team_id,
                channel_id=channel_id, slack_user_id=proof['slack_user_id'])
            if allowed is not True:
                raise BrokerError('integration_access_denied', 403)
            row, account = self._active_read_account('slack', actor_id, account_ref)
            if access.SLACK_RECEIVE_AND_REPLY not in self._account_action_names('slack', account):
                raise BrokerError('integration_authorization_required', 409)
            from backend.slack_runtime_identity import composio_slack_auth_test
            identity = composio_slack_auth_test(self._http, row['account'], self.user_id)
            if identity['team_id'] != team_id:
                raise BrokerError('integration_access_denied', 403)
            # Account verification can involve network I/O. Recheck the durable
            # Office intent and current authority before starting provider write.
            latest_proof = office_delivery_proof(
                self.approval_database, (*self.scope[:2], actor_id, self.scope[2]),
                account_ref, idempotency_key, team_id=team_id, channel_id=channel_id,
                thread_ts=thread_ts, text=text)
            if latest_proof != proof or self.slack_delivery_authority(
                    organization_id=self.scope[0], agent_id=self.scope[1], actor_id=actor_id,
                    profile_id=self.scope[2], account_ref=account_ref, team_id=team_id,
                    channel_id=channel_id, slack_user_id=proof['slack_user_id']) is not True:
                raise BrokerError('integration_access_denied', 403)
            from backend.slack_composio_transport import composio_slack_post_message
            return composio_slack_post_message(
                self._http, row['account'], self.user_id, team_id=team_id,
                channel_id=channel_id, thread_ts=thread_ts, text=text)

    def read_tools(self, actor_id, context=None):
        """Resolve effective actions and coverage for a trusted turn."""
        actions = access.ACTIONS if context is not None else access.READ_ACTIONS
        office_context = context or access.OFFICE_CHAT
        supported = {action.toolkit for name, action in actions.items() if access.context_allows(name, office_context)}
        available = set()
        if context is not None and not self.api_key:
            return {'tools': [], 'coverage': 'unavailable'}
        observed, incomplete = 0, False
        with self._locked(), self.budget(2.5):
            candidates = [row['toolkit'] for row in self.db.execute("""
                SELECT connection.toolkit FROM composio_connections AS connection
                JOIN composio_consent_actors AS consent
                  ON consent.scope=connection.scope AND consent.toolkit=connection.toolkit
                 AND consent.account=connection.account
                WHERE connection.scope=? AND consent.actor=?
                ORDER BY connection.toolkit""", (self.scope_key, actor_id))
                if row['toolkit'] in supported]
            for toolkit in candidates:
                if time.monotonic() >= self.request_context.deadline:
                    incomplete = True
                    break
                cached = self.status_cache.get(toolkit)
                # Only the legacy registry can reuse a prior provider observation.
                use_cache = (context is None and cached and time.monotonic() - cached[0] < 30
                             and not self._pending(toolkit))
                try:
                    value = dict(cached[1]) if use_cache else self.status(toolkit, actor_id)
                    if value['state'] == 'connected':
                        proof = self._capability(toolkit, actor_id, office_context, value)
                        available.update(item['id'] for item in proof['actions'])
                except BrokerError:
                    if context is None:
                        raise
                    value = {'state': 'error'}
                if value['state'] == 'connected':
                    if not use_cache:
                        self.status_cache[toolkit] = (time.monotonic(), dict(value))
                else:
                    self.status_cache.pop(toolkit, None)
                if value['state'] == 'error':
                    incomplete = True
                else:
                    observed += 1
        result = {'tools': [name for name in actions if name in available]}
        if context is not None:
            result['coverage'] = ('confirmed' if not incomplete else 'partial' if observed else 'unavailable')
        return result

    def read_execute(self, actor_id, tool_name, arguments):
        actions = access.READ_ACTIONS
        action = actions.get(tool_name) if isinstance(tool_name, str) else None
        if action is None or not isinstance(arguments, dict):
            raise BrokerError('invalid_change', 400)
        toolkit = getattr(action, 'toolkit', None)
        if not toolkit_id(toolkit) or not callable(getattr(action, 'execute', None)):
            raise BrokerError('integration_response_invalid', 503)
        with self._locked():
            row, account = self._active_read_account(toolkit, actor_id)
            if tool_name == 'notion_read_source':
                ref = self._account_ref(toolkit, row['account'])
                if (set(arguments) != {'data_source_id'} or not isinstance(arguments.get('data_source_id'), str) or
                        arguments['data_source_id'] not in self._notion_source_ids(actor_id, row, ref)):
                    raise BrokerError('integration_access_denied', 403)
            if tool_name not in self._account_action_names(toolkit, account, actor_id, row):
                raise BrokerError('integration_authorization_required', 409)
            result = action.execute(self._http, row['account'], self.user_id, arguments)
        if not isinstance(result, dict):
            raise BrokerError('integration_response_invalid', 503)
        return result

    def _write_account(self, actor_id, context, tool_name=SEND_TOOL):
        toolkit = access.WRITE_ACTIONS[tool_name].toolkit
        if not access.context_allows(tool_name, context):
            raise BrokerError('integration_context_unsupported', 403)
        row, account = self._active_read_account(toolkit, actor_id)
        proof = self._capability(toolkit, actor_id, context, {
            'state': 'connected', 'account_action_names': self._account_action_names(toolkit, account, actor_id, row),
        })
        if tool_name not in {item['id'] for item in proof['actions']}:
            raise BrokerError('integration_authorization_required', 409)
        return row, proof['account']['ref']

    def prepare_write(self, actor_id, context, tool_name, arguments):
        if tool_name not in access.WRITE_ACTIONS:
            raise BrokerError('invalid_change', 400)
        if tool_name == SEND_TOOL:
            build_message(arguments)
        else:
            self._task_adapter(tool_name).validate(tool_name, arguments)
        with self._locked():
            row, ref = self._write_account(actor_id, context, tool_name)
            if tool_name == SEND_TOOL:
                sender = mailbox(self._http, row['account'], self.user_id)
            else:
                revision = self._check_task_destination(tool_name, arguments, actor_id, row, ref)
                sender = self._task_adapter(tool_name).destination(
                    self._http, row['account'], self.user_id, tool_name, arguments)
                target = json.loads(sender)
                target['destination_revision'] = revision
                sender = json.dumps(target, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
            return {'account_ref': ref, 'sender': sender}

    def write_execute(self, actor_id, context, tool_name, arguments, account_ref, sender, approval_run_id, key):
        if (tool_name not in access.WRITE_ACTIONS or not isinstance(account_ref, str) or not access.ACCOUNT_REF.fullmatch(account_ref)
                or not isinstance(sender, str) or not 1 <= len(sender) <= 1500):
            raise BrokerError('invalid_change', 400)
        if not access.context_allows(tool_name, context):
            raise BrokerError('integration_context_unsupported', 403)
        if tool_name == SEND_TOOL:
            verify_approval(self.approval_database, self.scope, actor_id, approval_run_id, key,
                            sender, account_ref, arguments)
        else:
            self._task_adapter(tool_name).validate(tool_name, arguments)
            verify_command(self.approval_database, self.scope, actor_id, approval_run_id, key,
                           self._task_adapter(tool_name).confirmation_text(sender, account_ref, tool_name, arguments))
        digest = hashlib.sha256(json.dumps([context, tool_name, account_ref, sender, arguments],
                                           sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        command = (self.scope_key, actor_id, key)
        with self._locked():
            row, ref = self._write_account(actor_id, context, tool_name)
            if ref != account_ref:
                raise BrokerError('integration_access_denied', 403)
            if tool_name != SEND_TOOL:
                revision = self._check_task_destination(tool_name, arguments, actor_id, row, ref)
                try:
                    confirmed_revision = json.loads(sender).get('destination_revision')
                except (json.JSONDecodeError, TypeError, AttributeError):
                    confirmed_revision = None
                if confirmed_revision != revision:
                    raise BrokerError('integration_access_denied', 403)
            self.db.execute('BEGIN IMMEDIATE')
            try:
                if tool_name != SEND_TOOL:
                    locked_row = self._row(access.WRITE_ACTIONS[tool_name].toolkit)
                    if locked_row is None or locked_row['account'] != row['account']:
                        raise BrokerError('integration_access_denied', 403)
                    locked_revision = self._check_task_destination(
                        tool_name, arguments, actor_id, locked_row, ref)
                    if locked_revision != revision:
                        raise BrokerError('integration_access_denied', 403)
                previous = self.db.execute('SELECT digest,receipt FROM composio_writes WHERE scope=? AND actor=? AND key=?',
                                           command).fetchone()
                if previous:
                    if previous['digest'] != digest:
                        raise BrokerError('idempotency_conflict', 409)
                    if previous['receipt'] is None:
                        raise BrokerError('integration_execution_uncertain', 409)
                    receipt = json.loads(previous['receipt'])
                    if 'error' in receipt:
                        raise BrokerError(receipt['error'], receipt['status'])
                    self.db.execute('COMMIT')
                    return receipt
                if tool_name != SEND_TOOL:
                    current_sender = self._task_adapter(tool_name).destination(
                        self._http, row['account'], self.user_id, tool_name, arguments)
                    current = json.loads(current_sender)
                    current['destination_revision'] = revision
                    current_sender = json.dumps(current, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
                    if current_sender != sender:
                        raise BrokerError('integration_access_denied', 403)
                self.db.execute('INSERT INTO composio_writes VALUES(?,?,?,?,NULL)', (*command, digest))
                self.db.execute('COMMIT')
            except Exception:
                self.db.execute('ROLLBACK')
                raise
            protected_task = tool_name != SEND_TOOL
            if protected_task:
                # The durable pending receipt already exists. Hold a second
                # cross-process write transaction through the provider call so
                # a destination revocation cannot overtake this final recheck.
                self.db.execute('BEGIN IMMEDIATE')
                try:
                    locked_row = self._row(access.WRITE_ACTIONS[tool_name].toolkit)
                    if locked_row is None or locked_row['account'] != row['account']:
                        raise BrokerError('integration_access_denied', 403)
                    if self._check_task_destination(tool_name, arguments, actor_id, locked_row, ref) != revision:
                        raise BrokerError('integration_access_denied', 403)
                except Exception:
                    self.db.execute('ROLLBACK')
                    raise
            try:
                try:
                    result = (access.WRITE_ACTIONS[tool_name].execute(
                        self._http, row['account'], self.user_id, arguments, expected_sender=sender)
                        if tool_name == SEND_TOOL else self._task_adapter(tool_name).execute(
                            self._http, row['account'], self.user_id, tool_name, arguments))
                except BrokerError as exc:
                    if exc.code not in ('gmail_send_rejected', 'integration_authorization_required',
                                        'integration_access_denied'):
                        raise BrokerError('integration_execution_uncertain', 409) from None
                    self.db.execute('UPDATE composio_writes SET receipt=? WHERE scope=? AND actor=? AND key=?',
                                    (json.dumps({'error': exc.code, 'status': exc.status}), *command))
                    if protected_task:
                        self.db.execute('COMMIT')
                    raise
                self.db.execute('UPDATE composio_writes SET receipt=? WHERE scope=? AND actor=? AND key=?',
                                (json.dumps(result), *command))
                if protected_task:
                    self.db.execute('COMMIT')
                return result
            except BrokerError:
                if protected_task and self.db.in_transaction:
                    self.db.execute('ROLLBACK')
                raise
            except Exception:
                if protected_task and self.db.in_transaction:
                    try:
                        self.db.execute('ROLLBACK')
                    except Exception:
                        pass
                raise BrokerError('integration_execution_uncertain', 409) from None

    def _task_adapter(self, tool_name):
        if tool_name in (notion.CREATE, notion.UPDATE):
            return notion
        if tool_name in (clickup.CREATE, clickup.UPDATE):
            return clickup
        raise BrokerError('invalid_change', 400)

    def _check_task_destination(self, tool_name, arguments, actor_id, row, account_ref):
        adapter = self._task_adapter(tool_name)
        values = adapter.validate(tool_name, arguments)
        allowed = (values['data_source_id'] in self._notion_source_ids(actor_id, row, account_ref) if adapter is notion else
                   values['list_id'] in self._clickup_list_ids(actor_id, row, account_ref))
        if not allowed:
            raise BrokerError('integration_access_denied', 403)
        policy = self._notion_policy() if adapter is notion else self._clickup_policy()
        return policy['revision'] if policy else 0

    def _calendar_account(self, actor_id):
        from backend.google_calendar_read import TOOLKIT
        if not self.api_key or self._pending(TOOLKIT):
            raise BrokerError('integration_unavailable', 503)
        row = self._row(TOOLKIT)
        if row is None:
            raise BrokerError('calendar_not_connected', 409)
        consent = self.db.execute(
            'SELECT actor FROM composio_consent_actors WHERE scope=? AND toolkit=? AND account=?',
            (self.scope_key, TOOLKIT, row['account']),
        ).fetchone()
        if not consent or consent['actor'] != actor_id:
            raise BrokerError('calendar_access_denied', 403)
        if row['auth_config'] != self._config(TOOLKIT):
            raise BrokerError('integration_unavailable', 503)
        return row

    def calendar_available(self, actor_id):
        with self._locked():
            try:
                self._calendar_account(actor_id)
            except BrokerError:
                return False
            return True

    def calendar_events(self, actor_id, arguments):
        from backend.google_calendar_read import TOOLKIT, read_events
        with self._locked():
            row = self._calendar_account(actor_id)
            account = self._account(TOOLKIT, row)
            if (account.get('status') != 'ACTIVE' or account.get('is_disabled') is True or
                    account['auth_config'].get('is_disabled') is True):
                raise BrokerError('calendar_authorization_required', 409)
            return read_events(self._http, row['account'], self.user_id, arguments)

    def status(self, toolkit, actor_id=None):
        if not toolkit_id(toolkit):
            raise BrokerError('not_found', 404)
        metadata = self._metadata(toolkit)
        if metadata is None and toolkit in self.auth_configs and self.api_key:
            metadata, _ = self._toolkit(toolkit)
        if metadata is None:
            raise BrokerError('not_found', 404)
        configured = bool(self.api_key)
        result = {**metadata, 'catalog_verified': True, 'state': 'disconnected' if configured else 'not_configured',
            'configured': configured, 'observed_at': utc_now().isoformat(), 'expires_at': None,
            'qr_data_url': None, 'connect_url': None, 'can_connect': metadata['can_connect'], 'can_disconnect': False,
            'setup_required': not configured,
            'reason_code': None if configured else 'composio_not_configured'}
        if not configured:
            return result
        with self._locked():
            if self._pending(toolkit):
                return dict(result, state='error', can_connect=False, reason_code='pending_command')
            row = self._row(toolkit)
            if row is None:
                if not metadata['can_connect']:
                    result.update(state='unsupported', reason_code='profile_unsupported')
                return result
            if row['auth_config'] != self._config(toolkit):
                return dict(result, state='error', can_connect=False, reason_code='not_configured')
            try:
                data = self._account(toolkit, row)
                status = data.get('status')
                if (status == 'ACTIVE' and data.get('is_disabled') is not True and
                        data['auth_config'].get('is_disabled') is not True):
                    return dict(result, state='connected', can_connect=False, can_disconnect=True,
                                account_action_names=self._account_action_names(toolkit, data, actor_id, row),
                                **granted_permissions(toolkit, data))
                if status in ('INITIATED', 'INITIALIZING', 'PENDING', 'INACTIVE') and data.get('is_disabled') is not True:
                    expires = timestamp(row['expires']) if row['expires'] else None
                    if expires and expires > utc_now() and hosted_url(row['link']):
                        consent = self.db.execute('SELECT actor FROM composio_consent_actors WHERE scope=? AND toolkit=? AND account=?',
                                                  (self.scope_key, toolkit, row['account'])).fetchone()
                        # A hosted consent URL is a bearer credential. Old rows
                        # without a durable initiator deliberately reveal no link.
                        link = row['link'] if consent is not None and actor_id == consent['actor'] else None
                        return dict(result, state='connecting', can_connect=False, can_disconnect=True,
                                    connect_url=link, expires_at=expires.isoformat())
                    return dict(result, state='expired', can_disconnect=True, reason_code='authorization_expired')
                if (status in ('REVOKED', 'DISABLED') or data.get('is_disabled') is True or
                        data['auth_config'].get('is_disabled') is True):
                    return result
                if status in ('EXPIRED', 'FAILED'):
                    return dict(result, state='expired' if status == 'EXPIRED' else 'error',
                                can_disconnect=True, reason_code='authorization_expired' if status == 'EXPIRED' else 'connection_failed')
                return dict(result, state='error', can_connect=False, reason_code='service_unavailable')
            except (BrokerError, ValueError, TypeError, AttributeError):
                return dict(result, state='error', can_connect=False, reason_code='service_unavailable')

    def snapshot(self, actor_id=None):
        with self._locked():
            stored = [row['toolkit'] for row in self.db.execute('SELECT toolkit FROM composio_connections WHERE scope=? UNION SELECT toolkit FROM composio_auth_configs WHERE scope=?', (self.scope_key, self.scope_key))]
            identifiers = list(dict.fromkeys([item['id'] for item in curated_items()] + list(self.auth_configs) + stored))
            if len(identifiers) > MAX_CONNECTIONS + len(CATALOG):
                raise BrokerError('integration_limit', 409)
            previous_deadline = getattr(self.request_context, 'deadline', None)
            self.request_context.deadline = min(previous_deadline or float('inf'), time.monotonic() + 6)
            try:
                # Rotate live reads when many providers are slow. Already verified
                # connections keep their original observation time for at most 30s.
                offset = self.snapshot_offset % len(identifiers) if identifiers else 0
                order = identifiers[offset:] + identifiers[:offset]
                values = {}
                for toolkit in order:
                    cached = self.status_cache.get(toolkit)
                    if cached and time.monotonic() - cached[0] < 30 and not self._pending(toolkit):
                        values[toolkit] = dict(cached[1])
                    else:
                        try:
                            value = self.status(toolkit, actor_id)
                            values[toolkit] = value
                            if value['state'] == 'connected':
                                # Actor capability is added only to the response copy below.
                                self.status_cache[toolkit] = (time.monotonic(), dict(value))
                            else:
                                self.status_cache.pop(toolkit, None)
                        except BrokerError:
                            # Unknown manual toolkit metadata cannot be fabricated.
                            # Other verified integrations remain independently visible.
                            continue
                    proof = self._capability(toolkit, actor_id, access.OFFICE_CHAT, values[toolkit])
                    values[toolkit]['capability'] = proof
                    values[toolkit].pop('account_action_names', None)
                self.snapshot_offset = (offset + max(1, len(identifiers) // 2)) % len(identifiers) if identifiers else 0
                return [values[toolkit] for toolkit in identifiers if toolkit in values]
            finally:
                if previous_deadline is None:
                    del self.request_context.deadline
                else:
                    self.request_context.deadline = previous_deadline

    def mutate(self, action, toolkit, actor_id, idempotency_key):
        with self.budget():
            return self._mutate(action, toolkit, actor_id, idempotency_key)

    def _mutate(self, action, toolkit, actor_id, idempotency_key):
        if action not in ('connect', 'disconnect') or not toolkit_id(toolkit):
            raise BrokerError('not_found', 404)
        if not self.api_key:
            raise BrokerError('integration_setup_required', 503)
        try:
            if str(UUID(actor_id)) != actor_id or str(UUID(idempotency_key)) != idempotency_key:
                raise ValueError('Invalid identity')
        except (ValueError, TypeError, AttributeError):
            raise BrokerError('invalid_change', 400) from None
        command = (self.scope_key, actor_id, idempotency_key)
        with self._locked():
            # Read-only validation precedes reservation. A failed catalog GET can
            # be retried; no remote configuration exists yet to duplicate.
            metadata, native = None, None
            previous = self.db.execute('SELECT * FROM composio_commands WHERE scope=? AND actor=? AND key=?', command).fetchone()
            if previous is None and self._pending(toolkit):
                raise BrokerError('pending_command', 409)
            if previous is None and action == 'connect':
                metadata, native = self._toolkit(toolkit)
                manual = toolkit in self.auth_configs
                if (not metadata['can_connect'] and not (manual and metadata['auth_schemes'] and
                        native.get('type', 'native') == 'native' and native.get('access', 'all') == 'all' and
                        native.get('is_local_toolkit') is not True and native.get('enabled') is not False and not native.get('no_auth'))):
                    raise BrokerError('integration_unsupported', 409)
                known = set(self.auth_configs) | {row['toolkit'] for row in self.db.execute('SELECT toolkit FROM composio_connections WHERE scope=? UNION SELECT toolkit FROM composio_auth_configs WHERE scope=?', (self.scope_key, self.scope_key))}
                if len(known) >= MAX_CONNECTIONS and toolkit not in known:
                    raise BrokerError('integration_limit', 409)
            elif previous is None and self._metadata(toolkit) is None:
                raise BrokerError('not_found', 404)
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
                return self.status(toolkit, actor_id)
            self.status_cache.pop(toolkit, None)
            try:
                row = self._row(toolkit)
                if action == 'connect':
                    # Reuse a known active/pending account instead of duplicating authorization.
                    current = self._account(toolkit, row) if row is not None else None
                    reuse = current is not None and (current.get('status') == 'ACTIVE' or
                        current.get('status') in ('INITIATED', 'INITIALIZING', 'PENDING', 'INACTIVE') and
                        row['expires'] and timestamp(row['expires']) > utc_now()) and current.get('is_disabled') is not True
                    if not reuse:
                        config_id = self._create_config(toolkit, metadata, native)
                        body = {'auth_config_id': config_id, 'user_id': self.user_id}
                        if self.callback_url:
                            body['callback_url'] = self.callback_url
                        data = self._http('POST', '/connected_accounts/link', body)
                        link, account, expires = hosted_url(data.get('redirect_url')), data.get('connected_account_id'), timestamp(data.get('expires_at'))
                        if (not link or not isinstance(account, str) or not re.fullmatch(r'ca_[A-Za-z0-9_-]{1,120}', account) or
                                not 0 < (expires - utc_now()).total_seconds() <= 86400):
                            raise BrokerError('integration_response_invalid', 503)
                        self.db.execute('BEGIN IMMEDIATE')
                        try:
                            self.db.execute('INSERT OR REPLACE INTO composio_connections VALUES(?,?,?,?,?,?)',
                                (self.scope_key, toolkit, account, config_id, link, expires.isoformat()))
                            self.db.execute('INSERT OR REPLACE INTO composio_consent_actors VALUES(?,?,?,?)',
                                (self.scope_key, toolkit, account, actor_id))
                            self.db.execute('COMMIT')
                        except Exception:
                            self.db.execute('ROLLBACK')
                            raise
                elif row is not None:
                    current = self._account(toolkit, row)
                    if current.get('status') != 'REVOKED':
                        data = self._http('POST', '/connected_accounts/' + row['account'] + '/revoke', {})
                        if (data.get('connected_account', {}).get('id') != row['account'] or
                                data.get('connected_account', {}).get('status') != 'REVOKED'):
                            raise BrokerError('integration_response_invalid', 503)
                    self.db.execute('DELETE FROM composio_connections WHERE scope=? AND toolkit=?', (self.scope_key, toolkit))
                    self.db.execute('DELETE FROM composio_consent_actors WHERE scope=? AND toolkit=?', (self.scope_key, toolkit))
                self.db.execute("UPDATE composio_commands SET state='applied' WHERE scope=? AND actor=? AND key=?", command)
            except BrokerError as exc:
                # A definitive refusal may be retried with another intentional command.
                # Timeouts/unknown HTTP outcomes remain pending, never auto-replayed.
                if exc.code in ('integration_revocation_unsupported', 'integration_unsupported'):
                    self.db.execute("UPDATE composio_commands SET state='failed',error=? WHERE scope=? AND actor=? AND key=?", (exc.code, *command))
                raise
            except (ValueError, TypeError, AttributeError):
                raise BrokerError('integration_response_invalid', 503) from None
            return self.status(toolkit, actor_id)

