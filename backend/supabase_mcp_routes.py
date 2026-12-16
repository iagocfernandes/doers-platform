"""Expose the actor's own connection to the fixed Supabase MCP broker."""
import json
import re
from urllib.parse import parse_qsl, urlsplit

from fastapi import Request
from fastapi.responses import HTMLResponse
from starlette.concurrency import run_in_threadpool

from backend.operations import BrokerError
from backend.platform import failure
from backend.supabase_mcp_contract import (
    AUTHORIZE_URL, CALLBACK_PATH, MAX_BODY, MAX_TABLES, READ_SCOPE, SCOPE_KEYS,
    project_catalog, resource_url, unavailable, valid_project_ref, validate_parameters,
)

PATH = '/api/agents/{agent_id}/integrations/supabase-mcp'
STATES = {'disconnected', 'authorization_pending', 'connected', 'expired'}
WRITES = {'authorize', 'complete', 'disconnect'}
ERROR_MESSAGES = {
    'invalid_change': 'Confira os dados antes de continuar.',
    'supabase_mcp_invalid_project': 'Confira a referência do projeto no painel do Supabase.',
    'supabase_mcp_invalid_callback': 'Este link de autorização venceu ou já foi usado. Gere um novo link.',
    'supabase_mcp_authorization_required': 'Autorize o projeto no Supabase para continuar.',
    'supabase_mcp_scope_rejected': 'O Supabase não confirmou a permissão de somente leitura para essa conexão.',
    'supabase_mcp_audience_rejected': 'O Supabase não confirmou o destino da autorização.',
    'supabase_mcp_already_connected': 'Desconecte o projeto atual antes de conectar outro.',
    'supabase_mcp_unavailable': 'A conexão oficial com o Supabase não está disponível para este agente.',
}


def checked_authorization_url(value, project_ref, redirect_uri):
    if not isinstance(value, str) or len(value) > 4096 or any(char.isspace() for char in value):
        raise ValueError('Invalid authorization URL')
    address, query = value.split('?', 1)
    if address != AUTHORIZE_URL or urlsplit(value).fragment:
        raise ValueError('Invalid authorization destination')
    pairs = parse_qsl(query, keep_blank_values=True, strict_parsing=True, max_num_fields=8)
    params = dict(pairs)
    if (len(pairs) != 8 or set(params) != {'response_type', 'client_id', 'redirect_uri', 'scope',
                                         'state', 'code_challenge', 'code_challenge_method', 'resource'} or
            params['response_type'] != 'code' or params['code_challenge_method'] != 'S256' or
            params['redirect_uri'] != redirect_uri or
            not re.fullmatch(r'[A-Za-z0-9_.-]{1,256}', params['client_id']) or
            params['scope'] != READ_SCOPE or params['resource'] != resource_url(project_ref) or
            not re.fullmatch(r'[A-Za-z0-9_-]{32,128}', params['state']) or
            not re.fullmatch(r'[A-Za-z0-9_-]{43}', params['code_challenge'])):
        raise ValueError('Invalid authorization parameters')
    return value


def public_supabase_mcp(data, scope, action, redirect_uri, expected_project=None):
    try:
        if not isinstance(data, dict) or any(data.get(key) != item for key, item in zip(SCOPE_KEYS, scope)):
            raise ValueError('Invalid connection scope')
        available, state = data['available'], data['state']
        if type(available) is not bool or data['read_only'] is not True or state not in STATES:
            raise ValueError('Invalid connection state')
        if not available:
            if state != 'disconnected' or action != 'status':
                raise ValueError('Invalid capability')
            return unavailable(scope)
        result = dict(zip(SCOPE_KEYS, scope), available=True, read_only=True, state=state)
        if 'projects' in data:
            if action != 'status' or expected_project is not None or state != 'disconnected' or 'project_ref' in data:
                raise ValueError('Invalid project catalog')
            result['projects'] = project_catalog(data['projects'])
        project_ref = data.get('project_ref')
        if expected_project is not None and project_ref != expected_project:
            raise ValueError('Unexpected project reference')
        if state != 'disconnected' or project_ref is not None:
            if not valid_project_ref(project_ref):
                raise ValueError('Invalid project reference')
            result['project_ref'] = project_ref
        if state == 'authorization_pending':
            expires_at = data['expires_at']
            if type(expires_at) is not int or expires_at <= 0:
                raise ValueError('Invalid expiration')
            result.update(expires_at=expires_at, authorization_url=checked_authorization_url(
                data['authorization_url'], result['project_ref'], redirect_uri))
        if action == 'tables' and state == 'connected':
            rows = data['tables']
            if not isinstance(rows, list) or len(rows) > MAX_TABLES:
                raise ValueError('Invalid table list')
            tables = []
            for row in rows:
                table = {key: row[key] for key in ('schema', 'name')}
                name = table['name']
                if (table['schema'] != 'public' or not isinstance(name, str) or not 1 <= len(name.encode()) <= 63
                        or any(ord(char) < 32 or ord(char) == 127 for char in name)):
                    raise ValueError('Invalid table name')
                tables.append(table)
            result['tables'] = tables
        return result
    except (ValueError, TypeError, KeyError, AttributeError):
        raise BrokerError('integration_response_invalid', 503) from None


def register_supabase_mcp_routes(app, *, agent_context, member_role, bindings):
    from backend.tenant_integrations import PROFILE, browser_boundary

    def authorized_context(request, organization_id, agent_id, mutate=False):
        context = agent_context(request, organization_id, agent_id, mutate=mutate)
        user, token, organization_id, agent_id = context[:4]
        role = context[4] if len(context) == 5 else member_role(user, token, organization_id)
        return user['id'], organization_id, agent_id, role

    def invoke(action, request, organization_id, agent_id, profile_id, parameters):
        mutate = action in WRITES
        actor, organization_id, agent_id, role = authorized_context(request, organization_id, agent_id, mutate)
        if not isinstance(profile_id, str) or not PROFILE.fullmatch(profile_id):
            raise failure(400, 'profile_required', 'Escolha o perfil do agente.')
        scope = (organization_id, agent_id, profile_id)
        if role not in ('owner', 'operator') or profile_id != 'default':
            if action == 'status':
                return unavailable(scope)
            if role not in ('owner', 'operator'):
                raise failure(403, 'operator_required', 'Esta ação exige acesso de operação.')
            raise failure(409, 'profile_unsupported', 'Este perfil ainda não oferece conexão com o Supabase.')
        client = getattr(bindings, 'integration_configuration_client', lambda *_: None)(organization_id, agent_id)
        operation = 'supabase_mcp_' + action
        try:
            if client is None:
                if action == 'status':
                    return unavailable(scope)
                raise BrokerError('supabase_mcp_unavailable', 503)
            validate_parameters(operation, parameters)
            data = client.request(operation, organization_id, agent_id, profile_id=profile_id,
                                  actor_id=actor, **parameters)
            # Links and table names are actor-specific, including after slow provider requests.
            if authorized_context(request, organization_id, agent_id, mutate) != (actor, organization_id, agent_id, role):
                raise failure(403, 'operator_required', 'Sua autorização mudou. Atualize a página.')
            redirect_uri = f'{request.url.scheme}://{request.url.netloc}{CALLBACK_PATH}'
            return public_supabase_mcp(data, scope, action, redirect_uri, parameters.get('project_ref'))
        except BrokerError as exc:
            code = exc.code
            if code not in ERROR_MESSAGES and not code.startswith('supabase_mcp_'):
                code = 'supabase_mcp_unavailable'
            status = exc.status if exc.status in {400, 403, 409, 429, 502, 503, 504} else 503
            raise failure(status, code, ERROR_MESSAGES.get(
                code, 'O Supabase não confirmou a operação. Confira a conexão e tente de novo.')) from None

    @app.get(PATH)
    def supabase_mcp_status(request: Request, agent_id: str, organization_id: str = None,
                            profile_id: str = None, project_ref: str = None):
        browser_boundary(request)
        return invoke('status', request, organization_id, agent_id, profile_id,
                      {'project_ref': project_ref} if project_ref is not None else {})

    @app.get(PATH + '/tables')
    def supabase_mcp_tables(request: Request, agent_id: str, organization_id: str = None,
                            profile_id: str = None, project_ref: str = None):
        browser_boundary(request)
        return invoke('tables', request, organization_id, agent_id, profile_id,
                      {'project_ref': project_ref} if project_ref is not None else {})

    @app.post(PATH + '/{action}')
    async def supabase_mcp_action(request: Request, agent_id: str, action: str,
                                  organization_id: str = None, profile_id: str = None):
        browser_boundary(request, mutate=True)
        if action not in WRITES:
            raise failure(404, 'not_found', 'Esta ação não está disponível.')
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > MAX_BODY:
                raise failure(413, 'invalid_change', 'A solicitação excedeu o limite permitido.')
            raw.extend(chunk)
        try:
            payload = json.loads(raw)
        except (ValueError, RecursionError):
            raise failure(400, 'invalid_change', ERROR_MESSAGES['invalid_change']) from None
        return await run_in_threadpool(invoke, action, request, organization_id, agent_id, profile_id, payload)

    @app.get(CALLBACK_PATH)
    def supabase_mcp_callback(request: Request):
        # The script needs the browser's URL, but the code must not reach the access log.
        request.scope['query_string'] = b''
        return HTMLResponse(
            '<!doctype html><html lang="pt-BR"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>Autorização do Supabase · Doers</title></head>'
            '<body><main><h1>Autorização do Supabase</h1>'
            '<p data-callback-status>Conferindo retorno…</p></main>'
            '<script type="module" src="/supabase-mcp-oauth-callback.js"></script></body></html>',
            headers={'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer',
                     'Content-Security-Policy': "default-src 'none'; script-src 'self'; base-uri 'none'; "
                                                "frame-ancestors 'none'; form-action 'none'"})
