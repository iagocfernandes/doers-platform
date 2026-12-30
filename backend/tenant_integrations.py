"""Authenticated integration projection; private brokers own credentials and effects.

Register after agent_context is available. The caller supplies the existing Auth/RLS
context and membership role resolver, plus a binding registry exposing
integration_client(organization_id, agent_id). There is deliberately no global
socket fallback. Broker responses must echo the complete organization/agent/profile
identity. Public responses are a bounded allowlist, never a native response dump.
"""
import base64
import binascii
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from functools import partial
import hashlib
import json
import re
from secrets import token_hex
import sqlite3
import threading
import time
import unicodedata
from collections import OrderedDict
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import urlsplit
from uuid import UUID, uuid4, uuid5

import httpx
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from backend.operations import BrokerError
from backend.platform import failure
from backend.whatsapp_account import verified_number
from backend import whatsapp_pairing_contract as pairing
from backend.whatsapp_pairing_ticket import issue_ticket, load_panel_secret
from backend.integration_catalog_data import CATALOG_AREA_BY_PROVIDER, CATALOG_CATEGORIES, catalog_category, suggested_catalog
from backend.integration_oauth_permissions import granted_permissions, public_permissions

PROFILE = re.compile(r'[a-z0-9][a-z0-9_-]{0,63}\Z')
TOOLKIT = re.compile(r'[a-z0-9_][a-z0-9_-]{0,63}\Z')
AUTH_SCHEME = re.compile(r'[A-Z][A-Z0-9_]{0,39}\Z')
ADDITIONAL_ACCOUNT_ALIAS = re.compile(r'[a-z0-9][a-z0-9_-]{0,31}\Z')
OAUTH_NOTICE_ID = re.compile(r'[0-9a-f]{64}\Z')
OAUTH_NOTICE_LIMIT = 64
OAUTH_NOTICE_GRACE = timedelta(hours=24)
OAUTH_NOTICE_PENDING_GRACE = timedelta(minutes=2)
PARALLEL_ACCOUNT_CHECKS = 8
WHATSAPP_INVENTORY_BATCH_SIZE = 16
CATALOG_PAGE_SIZE = 24
MAX_CONNECTIONS = 32
CLICKUP_TEST_TASK_NAME = 'Teste de integração do Doers'
GOOGLE_WHATSAPP_LABELS = {
    'gmail': {
        'gmail_search_messages': 'Buscar e-mails no Gmail',
        'gmail_list_recent_messages': 'Consultar e-mails recentes no Gmail',
        'gmail_read_message': 'Ler e-mail específico no Gmail',
        'gmail_send_message': 'Enviar e-mails pelo WhatsApp',
    },
    'googlecalendar': {
        'google_calendar_list_events': 'Consultar eventos da agenda principal',
        'google_calendar_list_calendars': 'Listar agendas do Google',
        'google_calendar_create_event': 'Criar eventos com Google Meet pelo WhatsApp',
    },
    'googlesheets': {
        'google_sheets_read_values': 'Ler intervalo do Google Sheets',
        'google_sheets_analyze_workbook': 'Analisar planilha do Google Sheets',
        'google_sheets_find_spreadsheets': 'Localizar planilhas do Google Sheets',
        'google_sheets_list_tabs': 'Inspecionar abas do Google Sheets',
        'google_sheets_create_spreadsheet': 'Criar planilha do Google Sheets',
        'google_sheets_update_range': 'Atualizar células do Google Sheets',
        'google_sheets_append_rows': 'Acrescentar linhas no Google Sheets',
        'google_sheets_add_tab': 'Adicionar aba no Google Sheets',
    },
}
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
    'integration_unsupported': (409, 'Esta integração não está disponível neste perfil.'),
    'idempotency_conflict': (409, 'Esta solicitação já foi usada para outra ação.'),
    'pending_command': (409, 'A ação anterior está sendo conferida. Atualize antes de tentar novamente.'),
    'invalid_change': (400, 'Confira os dados da conexão.'),
    'native_maintenance_required': (409, 'A janela de pareamento precisa estar ativa.'),
    'native_activation_in_progress': (409, 'O Steve está ativando o novo vínculo do WhatsApp.'),
    'native_activation_unavailable': (503, 'A ativação do WhatsApp está temporariamente indisponível.'),
    'native_session_preserved': (409, 'O Hermes preservou a sessão existente do WhatsApp.'),
    'native_session_metadata_required': (409, 'A equipe precisa conferir as permissões da sessão original.'),
    'native_pairing_recovery': (409, 'A tentativa anterior precisa de conferência pelo operador.'),
    'native_passkey_required': (409, 'O WhatsApp pediu confirmação por chave de acesso.'),
    'integration_revocation_unsupported': (409, 'O provedor não confirmou a revogação. Revogue o acesso no serviço de origem.'),
    'clickup_list_ambiguous': (409, 'Há mais de uma lista ativa. Informe o link de uma lista do ClickUp.'),
    'clickup_no_active_lists': (409, 'A conta conectada não tem uma lista ativa visível no ClickUp.'),
    'clickup_task_rejected': (400, 'O ClickUp recusou a criação. Confira a lista e seus campos obrigatórios.'),
    'clickup_write_denied': (403, 'A conta conectada não pode criar tarefas nessa lista.'),
    'clickup_write_unconfirmed': (409, 'Confira a lista no ClickUp antes de iniciar outro teste. A criação anterior pode ter sido concluída.'),
    'clickup_proposal_unavailable': (409, 'A conexão mudou. Inicie um novo teste com a conta atual.'),
    'integration_authorization_required': (409, 'Confira a autorização e as permissões da conta do ClickUp.'),
    'integration_not_connected': (409, 'Conecte sua conta do ClickUp para continuar.'),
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


# What `connected_actions` does with any app this person connected. Shown as is on the card.
AGENT_ACTIONS = ('Ler, criar e editar: o agente faz na hora, quando você pede.',
                 'Apagar, movimentar dinheiro, enviar para fora da empresa e dar acesso a outras pessoas: só depois do seu “sim”.')


def connection_guidance(item, permissions, read_actions=(), someone_else=False):
    """Describe current account consent and the actions admitted by the broker."""
    state, reason = item['state'], item['reason_code']
    verified = state == 'connected'
    account_state = ('verified' if verified else 'pending' if state == 'connecting'
                     else 'unverified' if state == 'error' else 'not_connected')
    if reason == 'pending_command' or state == 'unsupported':
        next_step = 'contact_admin'
    elif read_actions:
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
        'agent_access': {'state': 'available' if read_actions else 'not_verified', 'verified': False,
                         'capabilities': list(read_actions), 'reason_code': None if read_actions else 'connected_by_someone_else' if someone_else else 'agent_tools_not_verified'},
        'next_step': next_step,
    }


def public_read_actions(toolkit, names):
    if not isinstance(names, list) or not 0 < len(names) <= 16 or not all(isinstance(name, str) for name in names):
        return []
    from backend.office_connected_tools import descriptors
    known = descriptors()
    return list(dict.fromkeys(known[name][1] for name in names if name in known and known[name][0] == toolkit))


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
    permissions_by_id, actions_by_id, someone_else = {}, {}, set()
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
                if channel_write and fresh and 'activation_generation' in row:
                    generation = row['activation_generation']
                    if not isinstance(generation, str) or str(UUID(generation)) != generation:
                        raise ValueError('Invalid activation generation')
                    projected['activation_generation'] = generation
            if identifier == 'whatsapp' and writable and (state == 'connected' or
                    native_pairing and values[identifier]['active_session']):
                number = verified_number(row.get('connected_number'))
                if number:
                    values[identifier]['connected_number'] = number
            if metadata:
                values[identifier].update({key: metadata[key] for key in ('description', 'auth_schemes', 'managed_auth_schemes')})
            if state == 'connected' and row.get('catalog_verified') is True:
                permissions_by_id[identifier] = public_permissions(identifier, row)
                actions = public_read_actions(identifier, row.get('agent_read_actions'))
                google_actions = row.get('agent_whatsapp_google_actions')
                if identifier in GOOGLE_WHATSAPP_LABELS and isinstance(google_actions, list) and len(google_actions) <= 16:
                    labels = GOOGLE_WHATSAPP_LABELS[identifier]
                    actions.extend(labels[name] for name in google_actions if isinstance(name, str) and name in labels)
                if row.get('agent_actions') is True:
                    actions = AGENT_ACTIONS
                elif row.get('agent_actions') is False:
                    someone_else.add(identifier)
                actions_by_id[identifier] = list(dict.fromkeys(actions))
                if identifier == 'clickup' and row.get('clickup_task_creation') == 'available':
                    values[identifier]['clickup_task_creation'] = 'available'
                    values[identifier]['clickup_task_creation_verified'] = row.get('clickup_task_creation_verified') is True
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
            item.update(connection_guidance(item, permissions_by_id.get(identifier, {}), actions_by_id.get(identifier, ()), identifier in someone_else))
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
    from backend.integration_runtime_routes import register_runtime_routes
    register_runtime_routes(app, agent_context=agent_context, member_role=member_role, bindings=bindings)
    from backend.supabase_mcp_routes import register_supabase_mcp_routes
    register_supabase_mcp_routes(app, agent_context=agent_context, member_role=member_role, bindings=bindings)

    def whatsapp_control(org, agent, profile):
        lookup = getattr(bindings, 'whatsapp_control_client', None)
        return lookup(org, agent) if lookup is not None and profile == 'default' else None

    def invoke(operation, request, organization_id, agent_id, profile_id, key=None, integration_id=None, query='', cursor=None, category='', list_id=None):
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
        control = whatsapp_control(*scope)
        if control is not None and (operation.startswith('whatsapp_') or operation == 'integration_status' and client is None):
            if key is not None and role != 'owner':
                raise failure(403, 'owner_required', 'Somente o responsável pode configurar o WhatsApp.')
            try:
                result = control.request(operation, org_id, scoped_id, profile_id=profile_id, actor_id=user['id'],
                                         include_qr=role == 'owner', **({'idempotency_key': key} if key is not None else {}))
                return public_snapshot(result, scope, role if role == 'owner' else 'viewer') | {'role': role}
            except BrokerError as exc:
                status, message = PUBLIC_ERRORS.get(exc.code, PUBLIC_ERRORS['integration_unavailable'])
                raise failure(status, exc.code if exc.code in PUBLIC_ERRORS else 'integration_unavailable', message) from None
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
            return public_snapshot(unconfigured(scope), scope, role)
        kwargs = {'profile_id': profile_id, 'actor_id': user['id']}
        if key is not None:
            kwargs['idempotency_key'] = key
        if integration_id is not None and integration_id != 'whatsapp':
            kwargs['integration_id'] = integration_id
        if operation == 'integration_catalog':
            kwargs.update(query=query, cursor=cursor)
            if category:
                kwargs['category'] = category
        if operation == 'integration_clickup_test_task':
            kwargs['list_id'] = list_id
        try:
            data = client.request(operation, org_id, scoped_id, **kwargs)
            if control is not None and operation == 'integration_status':
                channel = control.request(operation, org_id, scoped_id, **kwargs, include_qr=role == 'owner')
                row = next((item for item in public_snapshot(channel, scope, role if role == 'owner' else 'viewer')['integrations']
                            if item['id'] == 'whatsapp'), None)
                if row is None or not isinstance(data, dict) or not isinstance(data.get('integrations'), list) or any(
                        not isinstance(item, dict) for item in data['integrations']):
                    raise BrokerError('integration_response_invalid', 503)
                data = dict(data, integrations=[item for item in data['integrations'] if item.get('id') != 'whatsapp'] + [row])
            if operation == 'integration_clickup_test_task':
                expected = dict(zip(('organization_id', 'agent_id', 'profile_id'), scope))
                task = data.get('task')
                if (any(data.get(key) != value for key, value in expected.items()) or not isinstance(task, dict)
                        or task.get('name') != CLICKUP_TEST_TASK_NAME
                        or not isinstance(task.get('url'), str)
                        or not re.fullmatch(r'https://app\.clickup\.com/t/[A-Za-z0-9_-]{1,180}', task['url'])):
                    raise BrokerError('integration_response_invalid', 503)
                return dict(expected, task={'name': task['name'], 'url': task['url']})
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
            return (public_catalog if operation == 'integration_catalog' else public_snapshot)(data, scope, role)
        except BrokerError as exc:
            status, message = PUBLIC_ERRORS.get(exc.code, (503, 'Não foi possível confirmar o estado das integrações. Atualize para consultar novamente.'))
            raise failure(status, exc.code if exc.code in PUBLIC_ERRORS else 'integrations_unavailable', message) from None

    def response(data):
        return JSONResponse(data, headers={'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer', 'X-Content-Type-Options': 'nosniff'})

    def channel_policy(request, organization_id, agent_id, profile_id, command=None):
        user, token, org, agent = agent_context(request, organization_id, agent_id, mutate=command is not None)[:4]
        if member_role(user, token, org) != 'owner':
            raise failure(403, 'owner_required', 'Somente o responsável pode gerenciar acessos do WhatsApp.')
        control = whatsapp_control(org, agent, profile_id)
        if control is None:
            raise failure(404, 'not_found', 'A política deste canal não está disponível.')
        try:
            result = control.request('fazenda_whatsapp_policy', org, agent, profile_id=profile_id,
                                     actor_id=user['id'], **(command or {}))
            scope = {'organization_id': org, 'agent_id': agent, 'profile_id': profile_id}
            if any(result.get(field) != value for field, value in scope.items()):
                raise ValueError('Unexpected scope')
            revision = result['revision']
            if not isinstance(revision, str) or not re.fullmatch(r'[a-f0-9]{64}', revision):
                raise ValueError('Invalid revision')
            policy = result['policy']
            if policy['group_mode'] != 'mention_or_reply' or type(policy['direct_messages']) is not bool:
                raise ValueError('Invalid policy')
            public = {**scope, 'revision': revision, 'direct_messages': policy['direct_messages'], 'group_mode': policy['group_mode']}
            for field in ('senders', 'groups'):
                rows = policy[field]
                if not isinstance(rows, list) or len(rows) > 100 or any(not isinstance(row, dict) or
                        not isinstance(row.get('id'), str) or len(row['id']) > 60 or type(row.get('enabled')) is not bool or
                        not isinstance(row.get('name', ''), str) or len(row.get('name', '')) > 100 for row in rows):
                    raise ValueError('Invalid access list')
                public[field] = [{key: row[key] for key in ('id', 'name', 'enabled') if key in row} for row in rows]
            return public
        except BrokerError as exc:
            if exc.code == 'stale_revision':
                raise failure(409, exc.code, 'A lista mudou. Atualize os acessos antes de salvar.') from None
            if exc.status == 400:
                raise failure(400, 'invalid_change', 'Confira os números e grupos autorizados.') from None
            if exc.status == 409:
                raise failure(409, 'idempotency_conflict', 'Esta alteração já foi enviada. Atualize os acessos.') from None
            raise failure(503, 'integration_unavailable', PUBLIC_ERRORS['integration_unavailable'][1]) from None
        except (KeyError, TypeError, ValueError, AttributeError):
            raise failure(503, 'integration_unavailable', PUBLIC_ERRORS['integration_unavailable'][1]) from None

    @app.get('/api/agents/{agent_id}/whatsapp/fazenda-policy')
    async def get_channel_policy(agent_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        browser_boundary(request)
        return response(await run_in_threadpool(channel_policy, request, organization_id, agent_id, profile_id))

    @app.put('/api/agents/{agent_id}/whatsapp/fazenda-policy')
    async def save_channel_policy(agent_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        browser_boundary(request, True)
        try:
            change = await request.json()
            if (not isinstance(change, dict) or set(change) != {'revision', 'idempotency_key', 'policy'} or
                    not isinstance(change['policy'], dict) or not re.fullmatch(r'[a-f0-9]{64}', change['revision']) or
                    str(UUID(change['idempotency_key'])) != change['idempotency_key']):
                raise ValueError('Invalid change')
        except (ValueError, TypeError, AttributeError, KeyError):
            raise failure(400, 'invalid_change', 'Confira os números e grupos autorizados.') from None
        return response(await run_in_threadpool(channel_policy, request, organization_id, agent_id, profile_id, change))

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
        if operation == pairing.START:
            try:
                owner_ticket = issue_ticket(load_panel_secret(), (org, agent, profile_id), user['id'], key)
            except (OSError, ValueError, AttributeError):
                raise failure(503, 'native_activation_unavailable', PUBLIC_ERRORS['native_activation_unavailable'][1]) from None
            parameters = {'owner_ticket': owner_ticket}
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
        if (integration_id != 'whatsapp' and not toolkit_id(integration_id)) or (action not in ('connect', 'disconnect') and (integration_id, action) != ('clickup', 'test-task')):
            raise failure(404, 'not_found', 'Esta integração não está disponível.')
        raw = await request.body()
        if len(raw) > 1024:
            raise failure(413, 'invalid_change', 'A solicitação excedeu o limite permitido.')
        try:
            body = await request.json()
            allowed = {'idempotency_key', 'list_id'} if action == 'test-task' else {'idempotency_key'}
            if (not isinstance(body, dict) or body.keys() - allowed
                    or str(UUID(body.get('idempotency_key', ''))) != body['idempotency_key']
                    or 'list_id' in body and (not isinstance(body['list_id'], str)
                                             or not re.fullmatch(r'[0-9]{1,24}', body['list_id']))):
                raise ValueError('Invalid mutation')
        except (ValueError, TypeError, AttributeError):
            raise failure(400, 'invalid_change', 'Confira os dados da conexão.') from None
        operation = ('integration_clickup_test_task' if action == 'test-task' else
                     ('whatsapp_' if integration_id == 'whatsapp' else 'composio_') + action)
        data = await run_in_threadpool(invoke, operation, request, organization_id, agent_id, profile_id,
                                       body['idempotency_key'], integration_id, list_id=body.get('list_id'))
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
        if len(self.auth_configs) > MAX_CONNECTIONS or any(not toolkit_id(key) or not isinstance(value, str) or
               not re.fullmatch(r'ac_[A-Za-z0-9_-]{1,120}', value) for key, value in self.auth_configs.items()):
            raise ValueError('Invalid Composio auth config')
        if callback_url is not None:
            parsed = urlsplit(callback_url)
            if (parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or
                    parsed.fragment or any(c.isspace() for c in callback_url) or len(callback_url) > 2048):
                raise ValueError('Invalid private callback URL')
        self.callback_url = callback_url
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
          CREATE TABLE IF NOT EXISTS composio_additional_accounts (
            scope TEXT NOT NULL, actor TEXT NOT NULL, toolkit TEXT NOT NULL, alias TEXT NOT NULL,
            account TEXT NOT NULL, auth_config TEXT NOT NULL, link TEXT, expires TEXT,
            disabled INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(scope,actor,toolkit,alias),
            UNIQUE(scope,account));
          CREATE TABLE IF NOT EXISTS composio_commands (
            scope TEXT NOT NULL, actor TEXT NOT NULL, key TEXT NOT NULL, toolkit TEXT NOT NULL,
            action TEXT NOT NULL, state TEXT NOT NULL, error TEXT,
            PRIMARY KEY(scope,actor,key));
          CREATE TABLE IF NOT EXISTS composio_auth_configs (
            scope TEXT NOT NULL, toolkit TEXT NOT NULL, config TEXT NOT NULL,
            scheme TEXT NOT NULL, PRIMARY KEY(scope,toolkit));
          CREATE TABLE IF NOT EXISTS composio_toolkits (
            scope TEXT NOT NULL, toolkit TEXT NOT NULL, metadata TEXT NOT NULL,
            observed REAL NOT NULL, PRIMARY KEY(scope,toolkit));
          CREATE TABLE IF NOT EXISTS composio_clickup_task_proposals (
            scope TEXT NOT NULL, actor TEXT NOT NULL, code TEXT NOT NULL, epoch INTEGER NOT NULL,
            account TEXT NOT NULL, arguments TEXT NOT NULL, created REAL NOT NULL, state TEXT NOT NULL,
            result TEXT, PRIMARY KEY(scope,actor,code));
          CREATE TABLE IF NOT EXISTS composio_google_writes (
            scope TEXT NOT NULL, actor TEXT NOT NULL, key TEXT NOT NULL, account TEXT NOT NULL,
            tool TEXT NOT NULL, digest TEXT NOT NULL, state TEXT NOT NULL, result TEXT, created REAL NOT NULL,
            PRIMARY KEY(scope,actor,key));
          CREATE TABLE IF NOT EXISTS composio_catalog_cursors (
            id TEXT PRIMARY KEY, scope TEXT NOT NULL, query TEXT NOT NULL,
            upstream TEXT NOT NULL, expires REAL NOT NULL);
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
    def _locked(self, *, wait=1):
        remaining = getattr(self.request_context, 'deadline', time.monotonic() + wait) - time.monotonic()
        if remaining <= 0 or not self.lock.acquire(timeout=min(wait, remaining)):
            raise BrokerError('integration_upstream_unavailable', 503)
        try:
            yield
        finally:
            self.lock.release()

    def _reader(self):
        """HTTP for reads that use worker threads, which cannot see this thread's deadline."""
        return partial(self._http, deadline=getattr(self.request_context, 'deadline', None))

    def _http(self, method, path, body=None, params=None, *, list_read_timeout=5, deadline=None):
        if deadline is None:
            deadline = getattr(self.request_context, 'deadline', None)
        try:
            remaining = 6 if deadline is None else deadline - time.monotonic()
            if remaining <= 0:
                raise BrokerError('integration_upstream_unavailable', 503)
            # ClickUp returns full task objects even though the tool projects a few fields.
            list_tasks = (method == 'POST' and path == '/tools/execute/proxy' and isinstance(body, dict)
                          and body.get('method') == 'GET'
                          and re.fullmatch(r'https://api\.clickup\.com/api/v2/list/[0-9]+/task',
                                           str(body.get('endpoint', ''))) is not None)
            max_bytes = 8 * 1024 * 1024 if list_tasks else 512 * 1024
            read_limit = list_read_timeout if list_tasks else 2
            timeout = httpx.Timeout(connect=min(2, remaining / 4), read=min(read_limit, remaining / 2),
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
                        if len(raw) > max_bytes or deadline is not None and time.monotonic() > deadline:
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
        return self.db.execute("SELECT 1 FROM composio_commands WHERE scope=? AND toolkit=? AND state='pending' "
                               "AND (action NOT LIKE 'account:%' OR (? AND action LIKE 'account:add:%'))",
                               (self.scope_key, toolkit, self._config(toolkit) is None)).fetchone() is not None

    def _account(self, toolkit, row, *, user_id=None, fetched=None):
        data = fetched() if fetched else self._http('GET', '/connected_accounts/' + row['account'])
        if not self._matches_account(data, row, toolkit, user_id or self.user_id):
            raise BrokerError('integration_response_invalid', 503)
        return data

    @staticmethod
    def _matches_account(data, row, toolkit, user_id):
        config, remote_toolkit = data.get('auth_config'), data.get('toolkit')
        return (data.get('id') == row['account'] and data.get('user_id') == user_id and
                isinstance(config, dict) and config.get('id') == row['auth_config'] and
                isinstance(remote_toolkit, dict) and remote_toolkit.get('slug') == toolkit)

    def _additional_user_id(self, actor_id):
        return 'doers_' + hashlib.sha256(f'{self.scope_key}:account:{actor_id}'.encode()).hexdigest()

    def _additional_row(self, toolkit, actor_id, alias):
        if not isinstance(alias, str) or not ADDITIONAL_ACCOUNT_ALIAS.fullmatch(alias):
            raise BrokerError('invalid_change', 400)
        return self.db.execute(
            'SELECT * FROM composio_additional_accounts WHERE scope=? AND actor=? AND toolkit=? AND alias=?',
            (self.scope_key, actor_id, toolkit, alias),
        ).fetchone()

    def _additional_status(self, toolkit, actor_id, row, *, include_link=False, notice_check=False):
        if row is None:
            return {'state': 'not_found'}
        if row['disabled']:
            return {'state': 'disabled'}
        if row['auth_config'] != self._config(toolkit):
            return {'state': 'error'}
        data = self._account(toolkit, row, user_id=self._additional_user_id(actor_id))
        if data.get('is_disabled') is True or data.get('status') in ('REVOKED', 'DISABLED'):
            return {'state': 'disabled'}
        if data.get('auth_config', {}).get('is_disabled') is True:
            return {'state': 'error'}
        state = data.get('status')
        if state == 'ACTIVE':
            return {'state': 'connected'}
        if state in ('INITIATED', 'INITIALIZING', 'PENDING', 'INACTIVE'):
            if notice_check:
                # Allow a completion already in flight to settle after the link expires.
                pending = row['expires'] and timestamp(row['expires']) + OAUTH_NOTICE_PENDING_GRACE >= utc_now()
                return {'state': 'connecting' if pending else 'expired'}
            if row['expires'] and timestamp(row['expires']) > utc_now() and hosted_url(row['link']):
                return dict(state='connecting', **({'connect_url': row['link']} if include_link else {}))
            return {'state': 'expired'}
        return {'state': 'expired' if state == 'EXPIRED' else 'error'}

    def _pending_additional_account(self, toolkit, actor_id, alias):
        return self.db.execute(
            "SELECT 1 FROM composio_commands WHERE scope=? AND actor=? AND toolkit=? AND state='pending' "
            "AND action IN (?,?)", (self.scope_key, actor_id, toolkit,
                'account:add:' + alias, 'account:disconnect_account:' + alias),
        ).fetchone() is not None

    def _oauth_notice_id(self, row):
        identity = [row[key] for key in ('scope', 'actor', 'toolkit', 'alias', 'account', 'auth_config', 'expires')]
        return hashlib.sha256(json.dumps(identity).encode()).hexdigest()

    def _whatsapp_inventory_candidates(self, actor_id):
        rows = self.db.execute('''
            SELECT toolkit, account, auth_config, NULL AS alias FROM composio_connections WHERE scope=?
            UNION ALL
            SELECT toolkit, account, auth_config, alias FROM composio_additional_accounts
            WHERE scope=? AND actor=? AND disabled=0
            ORDER BY toolkit, alias
        ''', (self.scope_key, self.scope_key, actor_id)).fetchall()
        candidates, duplicates = {}, set()
        complete = True
        for row in rows:
            toolkit, alias, account = row['toolkit'], row['alias'], row['account']
            if (not toolkit_id(toolkit) or not re.fullmatch(r'ca_[A-Za-z0-9_-]{1,120}', account) or
                    alias is not None and not ADDITIONAL_ACCOUNT_ALIAS.fullmatch(alias)):
                complete = False
                continue
            if row['auth_config'] != self._config(toolkit):
                continue
            pending = (self._pending(toolkit) if alias is None
                       else self._pending_additional_account(toolkit, actor_id, alias))
            if pending:
                complete = False
                continue
            if account in candidates or account in duplicates:
                candidates.pop(account, None)
                duplicates.add(account)
                complete = False
                continue
            candidates[account] = row
        return candidates, complete

    def _whatsapp_inventory_batch(self, candidates, actor_id):
        # The API and SDK encode array filters as repeated query keys. Query all
        # statuses so an expired or disabled row and a missing row are distinct.
        additional_user = self._additional_user_id(actor_id)
        users = {account: self.user_id if row['alias'] is None else additional_user
                 for account, row in candidates.items()}
        params = {'connected_account_ids': list(candidates), 'user_ids': sorted(set(users.values())),
                  'limit': len(candidates)}
        active, seen, cursors = set(), set(), set()
        complete = True
        while True:
            try:
                page = self._http('GET', '/connected_accounts', params=params)
            except BrokerError:
                return active, False
            items = page.get('items')
            if not isinstance(items, list):
                return active, False
            for data in items:
                account = data.get('id') if isinstance(data, dict) else None
                row = candidates.get(account) if isinstance(account, str) else None
                if row is None:
                    complete = False
                    continue
                if account in seen:
                    complete = False
                    active.discard(account)
                    continue
                seen.add(account)
                if not self._matches_account(data, row, row['toolkit'], users[account]):
                    complete = False
                    continue
                status = data.get('status')
                if status == 'ACTIVE':
                    account_disabled = data.get('is_disabled')
                    config_disabled = data['auth_config'].get('is_disabled')
                    if account_disabled is False and config_disabled is False:
                        active.add(account)
                    elif account_disabled is not True and config_disabled is not True:
                        complete = False
                elif status not in ('INITIALIZING', 'INITIATED', 'PENDING', 'INACTIVE', 'FAILED', 'EXPIRED',
                                    'REVOKED', 'DISABLED'):
                    complete = False
            cursor = page.get('next_cursor')
            if cursor is None or cursor == '':
                return active, complete and len(seen) == len(candidates) == page.get('total_items', len(seen))
            if (not isinstance(cursor, str) or len(cursor) > 2048 or cursor in cursors or
                    len(cursors) >= len(candidates)):
                return active, False
            cursors.add(cursor)
            params['cursor'] = cursor

    def whatsapp_active_integrations(self, actor_id):
        unavailable = {'complete': False, 'integrations': []}
        if not self.api_key:
            return unavailable
        with self.budget():
            try:
                with self._locked():
                    candidates, complete = self._whatsapp_inventory_candidates(actor_id)
            except BrokerError:
                return unavailable
            active = set()
            accounts = list(candidates)
            for offset in range(0, len(accounts), WHATSAPP_INVENTORY_BATCH_SIZE):
                if time.monotonic() >= self.request_context.deadline:
                    complete = False
                    break
                batch_ids = accounts[offset:offset + WHATSAPP_INVENTORY_BATCH_SIZE]
                batch = {account: candidates[account] for account in batch_ids}
                verified, batch_complete = self._whatsapp_inventory_batch(batch, actor_id)
                active.update(verified)
                complete = complete and batch_complete
            # A mutation may have changed the local bindings during the provider reads.
            # Do not wait for the store lock again after spending the network budget.
            if not self.lock.acquire(blocking=False):
                return unavailable
            try:
                current, current_complete = self._whatsapp_inventory_candidates(actor_id)
                integrations = {}
                for account, row in current.items():
                    if account not in active or row != candidates.get(account):
                        continue
                    toolkit, alias = row['toolkit'], row['alias']
                    if toolkit not in integrations:
                        metadata = self._metadata(toolkit)
                        integrations[toolkit] = {'toolkit': toolkit, 'name': metadata['name'] if metadata else toolkit,
                                                 'primary': False, 'aliases': []}
                    integration = integrations[toolkit]
                    if alias is None:
                        integration['primary'] = True
                    else:
                        integration['aliases'].append(alias)
                return {'complete': complete and current_complete and current == candidates,
                        'integrations': list(integrations.values())}
            finally:
                self.lock.release()

    def whatsapp_oauth_notice_rows(self, actor_id):
        if not self.api_key:
            raise BrokerError('integration_setup_required', 503)
        cutoff = (utc_now() - OAUTH_NOTICE_GRACE).isoformat()
        with self._locked():
            rows = self.db.execute('''
                SELECT scope, actor, toolkit, alias, account, auth_config, expires FROM composio_additional_accounts
                WHERE scope=? AND actor=? AND disabled=0 AND julianday(expires)>=julianday(?)
                ORDER BY julianday(expires) DESC, toolkit, alias LIMIT ?
            ''', (self.scope_key, actor_id, cutoff, OAUTH_NOTICE_LIMIT))
            return {'accounts': [dict(toolkit=row['toolkit'], alias=row['alias'], notice_id=self._oauth_notice_id(row))
                                 for row in rows]}

    def whatsapp_oauth_notice_status(self, actor_id, toolkit, alias, notice_id):
        if (not toolkit_id(toolkit) or not isinstance(notice_id, str) or not OAUTH_NOTICE_ID.fullmatch(notice_id)):
            raise BrokerError('invalid_change', 400)
        if not self.api_key:
            raise BrokerError('integration_setup_required', 503)
        with self._locked():
            row = self._additional_row(toolkit, actor_id, alias)
            metadata = self._metadata(toolkit)
            result = dict(state='not_found', toolkit=toolkit, alias=alias, notice_id=notice_id,
                          name=metadata['name'] if metadata else toolkit)
            if (row is None or row['disabled'] or not row['expires'] or self._oauth_notice_id(row) != notice_id or
                    timestamp(row['expires']) < utc_now() - OAUTH_NOTICE_GRACE):
                return result
            if self._pending_additional_account(toolkit, actor_id, alias):
                raise BrokerError('pending_command', 409)
            state = self._additional_status(toolkit, actor_id, row, notice_check=True)['state']
            current = self._additional_row(toolkit, actor_id, alias)
            if current is not None and not current['disabled'] and self._oauth_notice_id(current) == notice_id:
                if self._pending_additional_account(toolkit, actor_id, alias):
                    raise BrokerError('pending_command', 409)
                result['state'] = state
            return result

    def _active_additional_account(self, toolkit, actor_id, alias):
        row = self._additional_row(toolkit, actor_id, alias)
        if self._pending_additional_account(toolkit, actor_id, alias):
            raise BrokerError('pending_command', 409)
        if row is None or row['disabled'] or row['auth_config'] != self._config(toolkit):
            raise BrokerError('integration_not_connected', 409)
        user_id = self._additional_user_id(actor_id)
        account = self._account(toolkit, row, user_id=user_id)
        if (account.get('status') != 'ACTIVE' or account.get('is_disabled') is True or
                account.get('auth_config', {}).get('is_disabled') is True):
            raise BrokerError('integration_authorization_required', 409)
        return row, account, user_id

    def _additional_oauth(self, action, toolkit, actor_id, alias, idempotency_key, expected_connection_revision=None):
        metadata = self._metadata(toolkit) or self._toolkit(toolkit)[0]
        result = {'toolkit': toolkit, 'name': metadata['name']}
        if action == 'list_accounts':
            accounts = self.db.execute(
                'SELECT alias, disabled FROM composio_additional_accounts '
                'WHERE scope=? AND actor=? AND toolkit=? ORDER BY alias', (self.scope_key, actor_id, toolkit),
            )
            return dict(result, state='accounts', accounts=[
                {'alias': row['alias'], 'state': 'disabled' if row['disabled'] else 'registered'} for row in accounts
            ])
        row = self._additional_row(toolkit, actor_id, alias)
        result['alias'] = alias
        if action == 'status_account':
            if self._pending_additional_account(toolkit, actor_id, alias):
                raise BrokerError('pending_command', 409)
            status = self._additional_status(toolkit, actor_id, row)
            if status['state'] == 'connected':
                status['connection_revision'] = self._oauth_notice_id(row)
            return result | status
        if expected_connection_revision is not None:
            self._require_connection_revision(row, expected_connection_revision)
        try:
            if str(UUID(actor_id)) != actor_id or str(UUID(idempotency_key)) != idempotency_key:
                raise ValueError('Invalid identity')
        except (ValueError, TypeError, AttributeError):
            raise BrokerError('invalid_change', 400) from None
        status = self._additional_status(toolkit, actor_id, row, include_link=action == 'add')
        create_link = action == 'add' and status['state'] not in ('connected', 'connecting')
        if create_link:
            metadata, native = self._toolkit(toolkit)
            if self._pending(toolkit):
                raise BrokerError('pending_command', 409)
            if not metadata['can_connect'] or toolkit in self.auth_configs:
                raise BrokerError('integration_unsupported', 409)
        with self._transaction():
            if expected_connection_revision is not None:
                current = self._additional_row(toolkit, actor_id, alias)
                self._require_connection_revision(current, expected_connection_revision)
            reserved = self._reserve_additional_command(action, toolkit, actor_id, alias, idempotency_key)
        if not reserved:
            return result | status
        if create_link:
            try:
                config = self._create_config(toolkit, metadata, native)
            except BrokerError as exc:
                if exc.code == 'integration_unsupported':
                    self._finish_additional_command(actor_id, idempotency_key, error=exc.code)
                raise
            upstream_alias = 'doers_' + idempotency_key.replace('-', '')
            data = self._http('POST', '/connected_accounts/link', {
                'auth_config_id': config, 'user_id': self._additional_user_id(actor_id), 'alias': upstream_alias,
            })
            link = hosted_url(data.get('redirect_url'))
            account = data.get('connected_account_id')
            expires = timestamp(data.get('expires_at'))
            if (not link or not isinstance(account, str) or not re.fullmatch(r'ca_[A-Za-z0-9_-]{1,120}', account) or
                    not 0 < (expires - utc_now()).total_seconds() <= 86400):
                raise BrokerError('integration_response_invalid', 503)
            with self._transaction():
                self.db.execute('''
                    INSERT INTO composio_additional_accounts
                      (scope,actor,toolkit,alias,account,auth_config,link,expires,disabled)
                    VALUES(?,?,?,?,?,?,?,?,0)
                    ON CONFLICT(scope,actor,toolkit,alias) DO UPDATE SET account=excluded.account,
                      auth_config=excluded.auth_config, link=excluded.link, expires=excluded.expires, disabled=0
                ''', (self.scope_key, actor_id, toolkit, alias, account, config, link, expires.isoformat()))
                self._finish_additional_command(actor_id, idempotency_key)
            return dict(result, state='connecting', connect_url=link)
        if action == 'disconnect_account' and row is not None and not row['disabled']:
            if status['state'] != 'disabled':
                # Disable just this Composio account. Provider revocation can
                # affect other grants that share the same Google OAuth project.
                data = self._http('PATCH', '/connected_accounts/' + row['account'] + '/status', {'enabled': False})
                if data.get('success') is not True:
                    raise BrokerError('integration_response_invalid', 503)
            with self._transaction():
                self.db.execute('UPDATE composio_additional_accounts SET disabled=1, link=NULL, expires=NULL '
                                'WHERE scope=? AND actor=? AND toolkit=? AND alias=?',
                                (self.scope_key, actor_id, toolkit, alias))
                self._finish_additional_command(actor_id, idempotency_key)
            return dict(result, state='disabled')
        self._finish_additional_command(actor_id, idempotency_key)
        return result | status

    def _require_connection_revision(self, row, expected):
        if row is None or row['disabled'] or self._oauth_notice_id(row) != expected:
            raise BrokerError('integration_connection_changed', 409)

    @contextmanager
    def _transaction(self):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            yield
            self.db.execute('COMMIT')
        except BaseException:
            self.db.execute('ROLLBACK')
            raise

    def _reserve_additional_command(self, action, toolkit, actor_id, alias, idempotency_key):
        command = (self.scope_key, actor_id, idempotency_key)
        operation = f'account:{action}:{alias}'
        previous = self.db.execute('SELECT * FROM composio_commands WHERE scope=? AND actor=? AND key=?',
                                   command).fetchone()
        if previous:
            if (previous['toolkit'], previous['action']) != (toolkit, operation):
                raise BrokerError('idempotency_conflict', 409)
            if previous['state'] == 'failed':
                raise BrokerError(previous['error'], 409)
        if self._pending_additional_account(toolkit, actor_id, alias):
            raise BrokerError('pending_command', 409)
        if previous:
            return False
        self.db.execute("INSERT INTO composio_commands VALUES(?,?,?,?,?,'pending',NULL)",
                        (*command, toolkit, operation))
        return True

    def _finish_additional_command(self, actor_id, idempotency_key, *, error=None):
        self.db.execute('UPDATE composio_commands SET state=?,error=? WHERE scope=? AND actor=? AND key=?',
                        ('failed' if error else 'applied', error, self.scope_key, actor_id, idempotency_key))

    def _read_catalog(self, *, shared=False):
        try:
            from backend.connected_read_catalog import (
                ACTIONS, CLICKUP_TASK_DETAIL_TOOL, GUSTAVO_AGENDA_TOOL, GUSTAVO_DUE_LIST_TOOL, GUSTAVO_ORG,
            )
        except ImportError:
            return {}
        if not hasattr(ACTIONS, 'items'):
            raise BrokerError('integration_response_invalid', 503)
        private_clickup = {GUSTAVO_AGENDA_TOOL, GUSTAVO_DUE_LIST_TOOL, CLICKUP_TASK_DETAIL_TOOL}
        personal = shared and self.scope[0] == GUSTAVO_ORG and self.scope[2] == 'default'
        actions = {name: action for name, action in ACTIONS.items() if personal or name not in private_clickup}
        if shared:
            from backend.connected_google_actions import READ_ACTIONS
            actions.update(READ_ACTIONS)
        return actions

    def _read_action_names(self, toolkit, actor_id, *, shared=False):
        """Project actor-specific capability only after a verified status read.

        The connected status cache is shared by scope, so this method deliberately
        reads consent after copying a cached row and its result is never cached.
        """
        row = self._row(toolkit)
        if row is None or row['auth_config'] != self._config(toolkit):
            return []
        consent = self.db.execute(
            'SELECT actor FROM composio_consent_actors WHERE scope=? AND toolkit=? AND account=?',
            (self.scope_key, toolkit, row['account']),
        ).fetchone()
        if consent is None or (not shared and consent['actor'] != actor_id):
            return []
        return [name for name, action in self._read_catalog(shared=shared).items()
                if getattr(action, 'toolkit', None) == toolkit]

    def _active_read_account(self, toolkit, actor_id, *, shared=False):
        if not self.api_key or self._pending(toolkit):
            raise BrokerError('integration_unavailable', 503)
        row = self._row(toolkit)
        if row is None or row['auth_config'] != self._config(toolkit):
            raise BrokerError('integration_not_connected', 409)
        consent = self.db.execute(
            'SELECT actor FROM composio_consent_actors WHERE scope=? AND toolkit=? AND account=?',
            (self.scope_key, toolkit, row['account']),
        ).fetchone()
        if consent is None or (not shared and consent['actor'] != actor_id):
            raise BrokerError('integration_access_denied', 403)
        account = self._account(toolkit, row)
        if (account.get('status') != 'ACTIVE' or account.get('is_disabled') is True or
                account.get('auth_config', {}).get('is_disabled') is True):
            raise BrokerError('integration_authorization_required', 409)
        return row, account

    def read_tools(self, actor_id, *, shared=False, preferred_toolkit=None, additional_accounts=False):
        """List connected actions for the actor or the authorized private agent channel."""
        actions = self._read_catalog(shared=shared)
        account_tools = []
        supported = {getattr(action, 'toolkit', None) for action in actions.values()}
        available = set()
        writes = []
        from backend.connected_google_actions import WRITE_ACTIONS
        with self._locked():
            if shared and additional_accounts:
                from backend.connected_google_actions import GOOGLE_SUPER_READ_ACTIONS
                actions.update(GOOGLE_SUPER_READ_ACTIONS)
                additional = {row['toolkit'] for row in self.db.execute(
                    'SELECT DISTINCT toolkit FROM composio_additional_accounts WHERE scope=? AND actor=? AND disabled=0',
                    (self.scope_key, actor_id),
                )}
                from backend.connected_read_catalog import CLICKUP_TASK_DETAIL_TOOL, GUSTAVO_AGENDA_TOOL, GUSTAVO_DUE_LIST_TOOL
                additional_names = [name for name, action in actions.items() if action.toolkit in additional
                                    and name not in (CLICKUP_TASK_DETAIL_TOOL, GUSTAVO_AGENDA_TOOL, GUSTAVO_DUE_LIST_TOOL)]
                available.update(additional_names)
                account_tools = [name for name in additional_names if name not in GOOGLE_SUPER_READ_ACTIONS]
            candidates = [row['toolkit'] for row in self.db.execute('''
                SELECT connection.toolkit FROM composio_connections AS connection
                JOIN composio_consent_actors AS consent
                  ON consent.scope=connection.scope AND consent.toolkit=connection.toolkit
                 AND consent.account=connection.account
                WHERE connection.scope=? AND (? OR consent.actor=?)''', (self.scope_key, shared, actor_id))
                if row['toolkit'] in supported and not self._pending(row['toolkit'])]
            if preferred_toolkit in candidates:
                candidates.remove(preferred_toolkit)
                candidates.insert(0, preferred_toolkit)
            previous_deadline = getattr(self.request_context, 'deadline', None)
            self.request_context.deadline = min(previous_deadline or float('inf'), time.monotonic() + 2.5)
            pool = ThreadPoolExecutor(max_workers=PARALLEL_ACCOUNT_CHECKS)
            try:
                checked, fetches, reader = [], {}, self._reader()
                for toolkit in candidates:
                    row = self._row(toolkit)
                    if row is None or row['auth_config'] != self._config(toolkit):
                        continue
                    cached = self.status_cache.get(toolkit)
                    value = dict(cached[1]) if cached and time.monotonic() - cached[0] < 30 else None
                    if value is None and self.api_key:
                        # Only the provider read leaves this thread; the lock and the database stay here.
                        fetches[toolkit] = pool.submit(reader, 'GET', '/connected_accounts/' + row['account']).result
                    checked.append((toolkit, value))
                for toolkit, value in checked:
                    if value is None:
                        if time.monotonic() >= self.request_context.deadline:
                            break
                        value = self.status(toolkit, actor_id, fetched=fetches.get(toolkit))
                        if value.get('state') == 'connected':
                            self.status_cache[toolkit] = (time.monotonic(), dict(value))
                    if value.get('state') == 'connected':
                        names = self._read_action_names(toolkit, actor_id, shared=shared)
                        if toolkit == 'googlesheets' and value.get('google_sheet_discovery_allowed') is not True:
                            names = [name for name in names if name != 'google_sheets_find_spreadsheets']
                        available.update(names)
                        if shared and value.get('google_write_allowed') is True:
                            writes.extend(name for name, action in WRITE_ACTIONS.items() if action.toolkit == toolkit)
            finally:
                pool.shutdown(cancel_futures=True)
                if previous_deadline is None:
                    del self.request_context.deadline
                else:
                    self.request_context.deadline = previous_deadline
        result = {'tools': [name for name in actions if name in available]}
        if account_tools:
            result['account_tools'] = account_tools
        if writes:
            result['write_tools'] = writes
        return result

    def google_write_execute(self, actor_id, tool_name, arguments, operation_id):
        from backend.connected_google_actions import WRITE_ACTIONS, permits_write
        action = WRITE_ACTIONS.get(tool_name) if isinstance(tool_name, str) else None
        if (action is None or not isinstance(arguments, dict) or not isinstance(operation_id, str)
                or not re.fullmatch(r'[0-9a-f]{64}', operation_id)):
            raise BrokerError('invalid_change', 400)
        try:
            encoded = json.dumps(arguments, sort_keys=True, ensure_ascii=False, allow_nan=False)
            if len(encoded) > 20000:
                raise ValueError
        except (TypeError, ValueError):
            raise BrokerError('invalid_change', 400) from None
        digest = hashlib.sha256(encoded.encode()).hexdigest()
        key = (self.scope_key, actor_id, operation_id)
        with self._locked():
            row, account = self._active_read_account(action.toolkit, actor_id, shared=True)
            if not permits_write(action.toolkit, account):
                raise BrokerError('google_write_permission_required', 403)
            old = self.db.execute('SELECT * FROM composio_google_writes WHERE scope=? AND actor=? AND key=?', key).fetchone()
            if old:
                if (old['account'], old['tool'], old['digest']) != (row['account'], tool_name, digest):
                    raise BrokerError('idempotency_conflict', 409)
                if old['state'] == 'done':
                    return json.loads(old['result'])
                raise BrokerError('google_write_unconfirmed', 409)
            self.db.execute("DELETE FROM composio_google_writes WHERE scope=? AND created<?",
                            (self.scope_key, time.time() - 7 * 86400))
            self.db.execute("INSERT INTO composio_google_writes VALUES(?,?,?,?,?,?,'submitted',NULL,?)",
                            (*key, row['account'], tool_name, digest, time.time()))
            try:
                receipt = action.execute(self._http, row['account'], self.user_id, arguments, operation_id=operation_id)
                result = json.dumps(receipt, ensure_ascii=False, allow_nan=False)
            except BrokerError as exc:
                if exc.status in (400, 403, 404) or exc.code == 'integration_authorization_required':
                    self.db.execute("DELETE FROM composio_google_writes WHERE scope=? AND actor=? AND key=?", key)
                    raise
                raise BrokerError('google_write_unconfirmed', 409) from None
            self.db.execute("UPDATE composio_google_writes SET state='done',result=? WHERE scope=? AND actor=? AND key=?",
                            (result, *key))
            return receipt

    def read_execute(self, actor_id, tool_name, arguments, *, shared=False, additional_accounts=False):
        actions = self._read_catalog(shared=shared)
        if shared and additional_accounts:
            from backend.connected_google_actions import GOOGLE_SUPER_READ_ACTIONS
            actions.update(GOOGLE_SUPER_READ_ACTIONS)
        action = actions.get(tool_name) if isinstance(tool_name, str) else None
        if action is None or not isinstance(arguments, dict):
            raise BrokerError('invalid_change', 400)
        toolkit = getattr(action, 'toolkit', None)
        if not toolkit_id(toolkit) or not callable(getattr(action, 'execute', None)):
            raise BrokerError('integration_response_invalid', 503)
        with self._locked():
            selected = 'account_alias' in arguments or toolkit == 'googlesuper'
            if selected:
                if not shared or not additional_accounts:
                    raise BrokerError('integration_access_denied', 403)
                from backend.connected_read_catalog import CLICKUP_TASK_DETAIL_TOOL, GUSTAVO_AGENDA_TOOL, GUSTAVO_DUE_LIST_TOOL
                if tool_name in (CLICKUP_TASK_DETAIL_TOOL, GUSTAVO_AGENDA_TOOL, GUSTAVO_DUE_LIST_TOOL):
                    raise BrokerError('invalid_change', 400)
                arguments = dict(arguments)
                row, account, user_id = self._active_additional_account(toolkit, actor_id, arguments.pop('account_alias', None))
            else:
                row, account = self._active_read_account(toolkit, actor_id, shared=shared)
                user_id = self.user_id
            if tool_name == 'google_sheets_find_spreadsheets':
                from backend.connected_google_actions import permits_sheet_discovery
                if not permits_sheet_discovery(account):
                    raise BrokerError('integration_authorization_required', 409)
            result = action.execute(self._reader(), row['account'], user_id, arguments)
        if not isinstance(result, dict):
            raise BrokerError('integration_response_invalid', 503)
        return result

    def whatsapp_crm_workbook(self, actor_id):
        from backend.clickup_crm import read_commercial_pipeline
        from backend.crm_workbook import FILENAME, build_pipeline_workbook

        with self._locked(wait=3):
            account, _ = self._active_read_account('clickup', actor_id, shared=True)
        pipeline = read_commercial_pipeline(partial(self._http, list_read_timeout=12),
                                            account['account'], self.user_id)
        with self._locked(wait=3):
            current = self._row('clickup')
            if current is None or current['account'] != account['account'] or self._pending('clickup'):
                raise BrokerError('integration_authorization_required', 409)
        payload = base64.b64encode(build_pipeline_workbook(pipeline)).decode('ascii')
        if len(payload) > 1900000:
            raise BrokerError('response_too_large', 413)
        return {'filename': FILENAME, 'base64': payload, 'card_count': len(pipeline['rows']),
                'stage_count': len(pipeline['stages'])}

    def prepare_clickup_task(self, actor_id, epoch, arguments, *, code=None, native=False):
        from backend.clickup_write import get_list, get_task_target, validate_create_task, validate_update_task
        from backend.connected_read_catalog import single_clickup_list

        if type(epoch) is not int or epoch < 1:
            raise BrokerError('invalid_change', 400)
        editing = (code is None or native) and isinstance(arguments, dict) and 'task_id' in arguments
        arguments = validate_update_task(arguments) if editing else validate_create_task(arguments, allow_default=True)
        with self._locked():
            account, _ = self._active_read_account('clickup', actor_id, shared=True)
            if editing:
                target = get_task_target(self._http, account['account'], self.user_id, arguments['task_id'])
                preview = {'task_name': target['name']}
            else:
                if 'list_id' not in arguments:
                    arguments['list_id'] = single_clickup_list(self._http, account['account'], self.user_id)
                destination = get_list(self._http, account['account'], self.user_id, arguments['list_id'])
                if destination['id'] != arguments['list_id']:
                    raise BrokerError('integration_response_invalid', 503)
                preview = {'list_name': destination['name'], 'name': arguments['name']}
            now = time.time()
            self.db.execute('DELETE FROM composio_clickup_task_proposals WHERE scope=? AND created<?',
                            (self.scope_key, now - 86400))
            if code is None:
                self.db.execute("UPDATE composio_clickup_task_proposals SET state='cancelled' "
                                "WHERE scope=? AND actor=? AND state='pending' AND length(code)=8",
                                (self.scope_key, actor_id))
                code = token_hex(4)
            self.db.execute('INSERT INTO composio_clickup_task_proposals VALUES(?,?,?,?,?,?,?,?,NULL)',
                            (self.scope_key, actor_id, code, epoch, account['account'],
                             json.dumps(arguments, ensure_ascii=False), now, 'pending'))
            return {'code': code, **preview}

    def test_clickup_task(self, actor_id, idempotency_key, *, list_id=None):
        code = UUID(idempotency_key).hex
        with self._locked():
            proposal = self.db.execute('SELECT account,arguments FROM composio_clickup_task_proposals '
                                       'WHERE scope=? AND actor=? AND code=?',
                                       (self.scope_key, actor_id, code)).fetchone()
            if proposal:
                current, _ = self._active_read_account('clickup', actor_id, shared=True)
                if proposal['account'] != current['account']:
                    raise BrokerError('clickup_proposal_unavailable', 409)
                if list_id is not None and json.loads(proposal['arguments'])['list_id'] != list_id:
                    raise BrokerError('idempotency_conflict', 409)
            else:
                arguments = {'name': CLICKUP_TEST_TASK_NAME}
                if list_id is not None:
                    arguments['list_id'] = list_id
                self.prepare_clickup_task(actor_id, 1, arguments, code=code)
            return self.confirm_clickup_task(actor_id, 1, code, panel=True)

    def native_clickup_task(self, actor_id, idempotency_key, *, epoch, arguments):
        from backend.clickup_write import validate_create_task, validate_update_task
        editing = isinstance(arguments, dict) and 'task_id' in arguments
        validator = validate_update_task if editing else validate_create_task
        arguments = validator(arguments)
        request_id = UUID(idempotency_key)
        code = request_id.hex
        # The gateway can execute both items in one message concurrently.
        with self._locked(wait=5):
            query = 'SELECT arguments FROM composio_clickup_task_proposals WHERE scope=? AND actor=? AND code=?'
            if not editing and self.db.execute(
                    query, (self.scope_key, actor_id, uuid5(request_id, 'agenda-pair-second').hex)).fetchone():
                raise BrokerError('idempotency_conflict', 409)
            proposal = self.db.execute(query, (self.scope_key, actor_id, code)).fetchone()
            if proposal and json.loads(proposal['arguments']) != arguments:
                # Keep the first item's receipt at the original key, including receipts
                # from versions before multiple creates per WhatsApp message.
                if editing:
                    raise BrokerError('idempotency_conflict', 409)
                payload = json.dumps(arguments, sort_keys=True, ensure_ascii=False)
                code = uuid5(request_id, payload).hex
                proposal = self.db.execute(query, (self.scope_key, actor_id, code)).fetchone()
                if proposal and json.loads(proposal['arguments']) != arguments:
                    raise BrokerError('idempotency_conflict', 409)
            if not proposal:
                self.prepare_clickup_task(actor_id, epoch, arguments, code=code, native=True)
            return self.confirm_clickup_task(actor_id, epoch, code, native=True)

    def native_agenda_pair(self, actor_id, idempotency_key, *, epoch, arguments):
        from backend.clickup_write import GUSTAVO_AGENDA_LIST, get_list, validate_agenda_pair

        if type(epoch) is not int or epoch < 1:
            raise BrokerError('invalid_change', 400)
        appointments = validate_agenda_pair(arguments)
        request_id = UUID(idempotency_key)
        codes = request_id.hex, uuid5(request_id, 'agenda-pair-second').hex
        with self._locked(wait=5):
            query = ('SELECT code,epoch,account,arguments,state FROM composio_clickup_task_proposals '
                     'WHERE scope=? AND actor=? AND code IN (?,?)')
            stored = {row['code']: row for row in self.db.execute(query, (self.scope_key, actor_id, *codes))}
            if stored and (len(stored) != 2 or any(
                    stored[code]['epoch'] != epoch or json.loads(stored[code]['arguments']) != appointment
                    for code, appointment in zip(codes, appointments))):
                raise BrokerError('idempotency_conflict', 409)
            account, _ = self._active_read_account('clickup', actor_id, shared=True)
            account_id = account['account']
            if stored and any(row['account'] != account_id for row in stored.values()):
                raise BrokerError('clickup_proposal_unavailable', 409)
            if not stored:
                destination = get_list(self._http, account_id, self.user_id, GUSTAVO_AGENDA_LIST)
                if not destination['name'].casefold().startswith('agenda gustavo'):
                    raise BrokerError('integration_response_invalid', 503)
                now = time.time()
                values = tuple((self.scope_key, actor_id, code, epoch, account_id,
                                json.dumps(appointment, ensure_ascii=False), now, 'pending')
                               for code, appointment in zip(codes, appointments))
                self.db.execute('INSERT INTO composio_clickup_task_proposals VALUES '
                                '(?,?,?,?,?,?,?,?,NULL),(?,?,?,?,?,?,?,?,NULL)', values[0] + values[1])
            results = []
            for code, appointment in zip(codes, appointments):
                try:
                    receipt = self.confirm_clickup_task(actor_id, epoch, code, native=True, bound_account=account_id)
                except BrokerError as exc:
                    status = 'unconfirmed' if exc.code == 'clickup_write_unconfirmed' else 'failed'
                    results.append({'state': status, 'name': appointment['name'],
                                    'due_date': appointment['due_date'], 'code': exc.code})
                else:
                    results.append({'state': 'created', **receipt})
            return {'appointments': results}

    def confirm_clickup_task(self, actor_id, epoch, code, *, panel=False, native=False, bound_account=None):
        from backend.clickup_write import create_task, update_task

        if type(epoch) is not int or not isinstance(code, str) or not re.fullmatch(r'[a-f0-9]{32}' if (panel or native) else r'[a-f0-9]{8}', code):
            raise BrokerError('invalid_change', 400)
        key = (self.scope_key, actor_id, code)
        with self._locked():
            proposal = self.db.execute('SELECT * FROM composio_clickup_task_proposals '
                                       'WHERE scope=? AND actor=? AND code=?', key).fetchone()
            if not proposal or proposal['epoch'] != epoch:
                raise BrokerError('clickup_proposal_unavailable', 409)
            if proposal['state'] in ('created', 'updated'):
                return json.loads(proposal['result'])
            if proposal['state'] == 'submitted':
                raise BrokerError('clickup_write_unconfirmed', 409)
            if proposal['state'] != 'pending' or not 0 <= time.time() - proposal['created'] <= 600:
                raise BrokerError('clickup_proposal_unavailable', 409)
            if bound_account is None:
                account, _ = self._active_read_account('clickup', actor_id, shared=True)
                bound_account = account['account']
            if bound_account != proposal['account']:
                raise BrokerError('clickup_proposal_unavailable', 409)
            arguments = json.loads(proposal['arguments'])
            editing = 'task_id' in arguments
            if editing and panel:
                raise BrokerError('invalid_change', 400)
            write = update_task if editing else create_task
            # Reserve durably before the remote write. An uncertain acknowledgement
            # must never trigger an automatic repeat.
            changed = self.db.execute("UPDATE composio_clickup_task_proposals SET state='submitted' "
                "WHERE scope=? AND actor=? AND code=? AND state='pending'", key).rowcount
            if changed != 1:
                raise BrokerError('clickup_write_unconfirmed', 409)
            try:
                receipt = write(self._http, bound_account, self.user_id, arguments)
            except BrokerError as exc:
                if exc.code in ('integration_authorization_required', 'clickup_write_denied', 'clickup_task_rejected',
                                'clickup_task_archived', 'clickup_description_unavailable', 'clickup_description_changed'):
                    self.db.execute("UPDATE composio_clickup_task_proposals SET state='rejected' "
                                    "WHERE scope=? AND actor=? AND code=?", key)
                    raise
                raise BrokerError('clickup_write_unconfirmed', 409) from None
            self.db.execute('UPDATE composio_clickup_task_proposals SET state=?,result=? '
                            'WHERE scope=? AND actor=? AND code=?',
                            ('updated' if editing else 'created', json.dumps(receipt, ensure_ascii=False), *key))
            return receipt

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

    def status(self, toolkit, actor_id=None, *, fetched=None):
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
                data = self._account(toolkit, row, fetched=fetched)
                status = data.get('status')
                if data.get('auth_config', {}).get('is_disabled') is True:
                    return dict(result, state='error', can_connect=False, reason_code='connection_failed')
                if status == 'ACTIVE' and data.get('is_disabled') is not True:
                    google_write = {}
                    if toolkit in GOOGLE_WHATSAPP_LABELS:
                        from backend.connected_google_actions import permits_sheet_discovery, permits_write
                        google_write['google_write_allowed'] = permits_write(toolkit, data)
                        if toolkit == 'googlesheets':
                            google_write['google_sheet_discovery_allowed'] = permits_sheet_discovery(data)
                    return dict(result, state='connected', can_connect=False, can_disconnect=True,
                                **granted_permissions(toolkit, data), **google_write)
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
                if status in ('REVOKED', 'DISABLED') or data.get('is_disabled') is True:
                    return result
                if status in ('EXPIRED', 'FAILED'):
                    return dict(result, state='expired' if status == 'EXPIRED' else 'error',
                                can_disconnect=True, reason_code='authorization_expired' if status == 'EXPIRED' else 'connection_failed')
                return dict(result, state='error', can_connect=False, reason_code='service_unavailable')
            except (BrokerError, ValueError, TypeError, AttributeError):
                return dict(result, state='error', can_connect=False, reason_code='service_unavailable')

    def snapshot(self, actor_id=None, *, whatsapp_shared_agent=False):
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
                    if values[toolkit].get('state') == 'connected':
                        actions = self._read_action_names(toolkit, actor_id)
                        if actions:
                            values[toolkit]['agent_read_actions'] = actions
                        if actor_id is not None and toolkit != 'whatsapp':
                            values[toolkit]['agent_actions'] = self.db.execute('''
                                SELECT 1 FROM composio_connections AS c JOIN composio_consent_actors AS p ON p.scope=c.scope AND p.toolkit=c.toolkit
                                  AND p.account=c.account WHERE c.scope=? AND c.toolkit=? AND p.actor=?''',
                                (self.scope_key, toolkit, actor_id)).fetchone() is not None
                        if whatsapp_shared_agent and toolkit in GOOGLE_WHATSAPP_LABELS:
                            from backend.connected_google_actions import WRITE_ACTIONS
                            shared = self._read_action_names(toolkit, actor_id, shared=True)
                            names = list(shared)
                            if toolkit == 'googlesheets' and values[toolkit].get('google_sheet_discovery_allowed') is not True:
                                names = [name for name in names if name != 'google_sheets_find_spreadsheets']
                            if shared and values[toolkit].get('google_write_allowed') is True:
                                names.extend(name for name, action in WRITE_ACTIONS.items() if action.toolkit == toolkit)
                            values[toolkit]['agent_whatsapp_google_actions'] = names
                        if (toolkit == 'clickup' and whatsapp_shared_agent and
                                'clickup_list_workspaces' in self._read_action_names(toolkit, actor_id, shared=True)):
                            values[toolkit]['clickup_task_creation'] = 'available'
                            account = self._row(toolkit)['account']
                            values[toolkit]['clickup_task_creation_verified'] = self.db.execute(
                                "SELECT 1 FROM composio_clickup_task_proposals WHERE scope=? AND account=? "
                                "AND state='created' LIMIT 1", (self.scope_key, account)).fetchone() is not None
                self.snapshot_offset = (offset + max(1, len(identifiers) // 2)) % len(identifiers) if identifiers else 0
                return [values[toolkit] for toolkit in identifiers if toolkit in values]
            finally:
                if previous_deadline is None:
                    del self.request_context.deadline
                else:
                    self.request_context.deadline = previous_deadline

    def _resolve_whatsapp_toolkit(self, reference):
        slug = reference.casefold()
        if toolkit_id(slug):
            if self._row(slug) or self._metadata(slug):
                return slug, []
            try:
                self._toolkit(slug)
                return slug, []
            except BrokerError as exc:
                if exc.code != 'not_found':
                    raise

        def normalized(text):
            plain = ''.join(char for char in unicodedata.normalize('NFKD', text.casefold())
                            if not unicodedata.combining(char))
            return re.sub(r'[\s_-]+', ' ', plain).strip()

        target = normalized(reference)
        items = {}
        cursor = None
        # Keep a typed name within the private broker's request deadline.
        for _ in range(3):
            page = self.catalog(reference, cursor)
            items.update((item['id'], item) for item in page['items'])
            cursor = page['next_cursor']
            if cursor is None:
                break
        matches = [item for item in items.values()
                   if target in (normalized(item['id']), normalized(item['name']))]
        if len(matches) == 1 and cursor is None:
            return matches[0]['id'], []
        return None, [{'id': item['id'], 'name': item['name']} for item in (matches or list(items.values()))[:5]]

    def whatsapp_oauth(self, action, toolkit, actor_id, idempotency_key=None, alias=None, expected_connection_revision=None):
        from backend.whatsapp_oauth import PROVIDERS

        additional = action in ('add', 'status_account', 'list_accounts', 'disconnect_account')
        if (not additional and action not in ('link', 'status', 'disconnect')
                or (not additional or action == 'list_accounts') and alias is not None
                or expected_connection_revision is not None and (
                    action != 'disconnect_account' or not isinstance(expected_connection_revision, str)
                    or not OAUTH_NOTICE_ID.fullmatch(expected_connection_revision))
                or toolkit is None and action != 'status'
                or toolkit is not None and (not isinstance(toolkit, str)
                    or not re.fullmatch(r"[\w .&+()'’\-]{1,100}", toolkit) or not toolkit.strip())):
            raise BrokerError('invalid_change', 400)
        with self._locked():
            if toolkit is None:
                last = self.db.execute('SELECT toolkit FROM composio_consent_actors '
                                       'WHERE scope=? AND actor=? ORDER BY rowid DESC LIMIT 1',
                                       (self.scope_key, actor_id)).fetchone()
                toolkit = last['toolkit'] if last else None
                if toolkit is None:
                    return {'state': 'provider_required'}
            else:
                if not self.api_key:
                    raise BrokerError('integration_setup_required', 503)
                toolkit, choices = self._resolve_whatsapp_toolkit(toolkit.strip())
                if toolkit is None:
                    return {'state': 'choose_toolkit' if choices else 'toolkit_not_found', 'choices': choices}
            if additional:
                return self._additional_oauth(action, toolkit, actor_id, alias, idempotency_key,
                                              expected_connection_revision)
            row = self._row(toolkit)
            consent = (self.db.execute('SELECT actor FROM composio_consent_actors WHERE scope=? AND toolkit=? AND account=?',
                                       (self.scope_key, toolkit, row['account'])).fetchone() if row else None)
            if action == 'disconnect' and row and (consent is None or consent['actor'] != actor_id):
                raise BrokerError('integration_connection_owned', 403)
            if action == 'link' and row and (consent is None or consent['actor'] != actor_id):
                verified = self.status(toolkit, actor_id)
                if verified['state'] not in ('connected', 'connecting'):
                    raise BrokerError('integration_connection_owned', 403)
            elif action == 'status':
                verified = self.status(toolkit, actor_id)
            else:
                verified = self.mutate('connect' if action == 'link' else 'disconnect',
                                       toolkit, actor_id, idempotency_key, whatsapp_hosted=action == 'link')
            result = {'toolkit': toolkit, 'state': verified['state']}
            if toolkit not in PROVIDERS:
                result['name'] = verified['name']
            if action == 'link' and verified['state'] == 'connecting':
                url = hosted_url(verified.get('connect_url'))
                if url:
                    result['connect_url'] = url
            return result

    def mutate(self, action, toolkit, actor_id, idempotency_key, *, whatsapp_hosted=False):
        with self.budget():
            return self._mutate(action, toolkit, actor_id, idempotency_key, whatsapp_hosted=whatsapp_hosted)

    def _mutate(self, action, toolkit, actor_id, idempotency_key, *, whatsapp_hosted=False):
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
                if whatsapp_hosted:
                    existing = self.db.execute('SELECT scheme FROM composio_auth_configs WHERE scope=? AND toolkit=?',
                                               (self.scope_key, toolkit)).fetchone()
                    hosted_schemes = {'OAUTH2', 'OAUTH1', 'DCR_OAUTH', 'API_KEY'}
                    if manual or existing and existing['scheme'] not in hosted_schemes:
                        raise BrokerError('integration_unsupported', 409)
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
                        if self.callback_url and not whatsapp_hosted:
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
                    if toolkit == 'clickup':
                        self.db.execute("UPDATE composio_clickup_task_proposals SET state='cancelled' "
                                        "WHERE scope=? AND state='pending'", (self.scope_key,))
                    current = self._account(toolkit, row)
                    if current.get('status') != 'REVOKED':
                        path = '/connected_accounts/' + row['account']
                        try:
                            revoked = self._http('POST', path + '/revoke', {}).get('connected_account', {})
                        except BrokerError as exc:
                            if (exc.code != 'integration_revocation_unsupported'
                                    or (toolkit != 'clickup' and current.get('status') != 'EXPIRED')):
                                raise
                            # Delete the exact Composio link when ClickUp refuses to revoke it,
                            # or when a provider can no longer revoke an expired grant.
                            removed = self._http('DELETE', path)
                            if removed.get('success') is not True:
                                raise BrokerError('integration_response_invalid', 503)
                        else:
                            if revoked.get('id') != row['account'] or revoked.get('status') != 'REVOKED':
                                raise BrokerError('integration_response_invalid', 503)
                self.db.execute('BEGIN IMMEDIATE')
                try:
                    if action == 'disconnect' and row is not None:
                        self.db.execute('DELETE FROM composio_connections WHERE scope=? AND toolkit=?', (self.scope_key, toolkit))
                        self.db.execute('DELETE FROM composio_consent_actors WHERE scope=? AND toolkit=?', (self.scope_key, toolkit))
                    self.db.execute("UPDATE composio_commands SET state='applied' WHERE scope=? AND actor=? AND key=?", command)
                    self.db.execute('COMMIT')
                except Exception:
                    self.db.execute('ROLLBACK')
                    raise
            except BrokerError as exc:
                # A definitive refusal may be retried with another intentional command.
                # Timeouts/unknown HTTP outcomes remain pending, never auto-replayed.
                if exc.code in ('integration_revocation_unsupported', 'integration_unsupported'):
                    self.db.execute("UPDATE composio_commands SET state='failed',error=? WHERE scope=? AND actor=? AND key=?", (exc.code, *command))
                raise
            except (ValueError, TypeError, AttributeError):
                raise BrokerError('integration_response_invalid', 503) from None
            return self.status(toolkit, actor_id)

