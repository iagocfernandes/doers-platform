"""Same-origin panel with two strict, read-only operating modes.

local: loopback pilot for the existing Steve store.
supabase: verified users + organization RLS + private server-side Hermes bindings.
"""
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from typing import Optional
import asyncio
import base64
import json
import time
import re
from urllib.parse import quote

from fastapi import FastAPI, Request, Query, HTTPException
from fastapi.responses import JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from backend.memory_view import NODE_ID
from backend.agent_profiles import PROFILE as AGENT_PROFILE_ID
from starlette.middleware.trustedhost import TrustedHostMiddleware

from backend.hermes import HermesReader, SourceError
from backend.office_computer import PROFILE_ID as COMPUTER_PROFILE_ID, decode_frame
from backend.office_computer_control import ACTIONS as COMPUTER_ACTIONS, validate_control
from backend.office_work import MAX_OFFSET as WORK_MAX_OFFSET
from backend.office_workspace_access import WorkspaceAccess
from backend.operations import BrokerError, JOB_ID, validate_change, OperationClient
from backend.provider_service import (EFFORTS, ProviderClient, validate_body as validate_provider_body, disabled as provider_disabled,
                                      MODEL, EXCLUSIVE_RPC, PUBLIC_READS, provider_profile, validate_provider_scope,
                                      public_model_pair)
from backend.platform import Settings, SupabaseGateway, HermesBindings, bearer_token, catalog_payload, failure, canonical_id, GUSTAVO_ORGANIZATION_ID
from backend.service_protocol import CONTROL_PROTOCOL
from backend.whatsapp_pairing_contract import MAX_BODY_BYTES as MAX_PAIRING_BODY

MAX_OFFICE_UPLOAD = 20 * 1024 * 1024
MEDIA_CHUNK_SIZE = 8192


LIVE_SECONDS, LIVE_PAUSE_SECONDS, LIVE_CALM_SECONDS = 45, .3, .9


def live_change(before, now):
    """Only what is new since the last line: the text grows, the steps change now and then."""
    before = before or {}
    change = {key: now.get(key) for key in ('run_id', 'status', 'ended', 'seconds', 'steps') if key not in before or key != 'seconds' and before[key] != now.get(key)}
    text, old = now.get('text') or '', before.get('text')
    if old and text.startswith(old):
        if len(text) > len(old):
            change['add'] = text[len(old):]
    elif text != old:
        change['text'] = text
    if change:
        change['seconds'] = now.get('seconds')
    return change


def create_app(reader=None, settings=None, gateway=None, bindings=None, operations=None, office_operations=None, provider_operations=None):
    # Explicit dependencies are used by isolated tests/embedders. Environment
    # sockets are never a fallback for an unbound organization in production.
    injected_office = office_operations
    injected_provider = provider_operations
    settings = settings or Settings.from_env()
    app = FastAPI(title='Doers · Plataforma', docs_url=None, redoc_url=None, openapi_url=None)
    # Constructing a SaaS app must never resolve or read the default local Hermes home.
    local_reader = (reader or HermesReader()) if settings.mode == 'local' else None
    gateway = gateway or SupabaseGateway(settings)
    bindings = (bindings or HermesBindings(settings.bindings_file)) if settings.mode == 'supabase' else None
    office_operations = office_operations or (OperationClient(settings.office_socket) if settings.office_socket else None)
    provider_operations = provider_operations or (ProviderClient(settings.provider_socket) if settings.provider_socket else None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=list(settings.allowed_hosts))

    @app.middleware('http')
    async def browser_boundary(request: Request, call_next):
        if request.url.path.startswith('/api/'):
            # No CORS. Custom headers force cross-origin browsers to preflight, rejected here.
            origin = request.headers.get('origin')
            if (request.headers.get('x-doers-client') != 'panel' or
                    (origin and origin != f'{request.url.scheme}://{request.url.netloc}') or
                    request.headers.get('sec-fetch-site') == 'cross-site'):
                return JSONResponse({'detail': {'code': 'same_origin_required', 'message': 'Abra o painel pelo endereço da plataforma.'}},
                                    status_code=403, headers={'Cache-Control': 'no-store'})
            mutable = (request.method in ('POST', 'PATCH') and re.fullmatch(r'/api/agents/[^/]+/profiles(?:/[a-z0-9_-]+)?', request.url.path) is not None)
            mutable = mutable or request.method == 'PATCH' and request.url.path.startswith('/api/agents/') and ('/routines/' in request.url.path or '/memory/' in request.url.path)
            # Agent administration: memory add/remove, routine create/remove, process activation, steps on learnings and rules.
            agent_admin_write = settings.mode == 'supabase' and request.method == 'POST' and re.fullmatch(
                r'/api/agents/[^/]+/(?:memory(?:/memory:(?:memory|profile):[0-9]{1,4}:[a-f0-9]{12}/remove)?|routines(?:/[A-Za-z0-9][A-Za-z0-9_.-]{0,119}/remove)?|processes/[a-f0-9]{24}/activation|(?:learnings|rules)/actions)',
                request.url.path) is not None
            mutable = mutable or agent_admin_write
            mutable = mutable or (request.method == 'POST' and request.url.path.startswith('/api/agents/') and '/office/' in request.url.path)
            mutable = mutable or (request.method == 'POST' and re.fullmatch(r'/api/agents/[^/]+/provider/(subscription|api-key|model|attempts/[0-9a-f-]{36}/cancel)', request.url.path) is not None)
            mutable = mutable or (request.method == 'POST' and re.fullmatch(r'/api/agents/[^/]+/work(?:/(?:projects|properties|views|workspace-pages)|/[0-9a-f-]{36}/(?:execution|comments|deliveries/[0-9a-f-]{36}/approve|files(?:/[0-9a-f-]{36}/(?:chunks|complete|discard))?))?', request.url.path) is not None)
            mutable = mutable or (request.method == 'PATCH' and re.fullmatch(r'/api/agents/[^/]+/work/(?:[0-9a-f-]{36}(?:/blocks)?|(?:projects|properties|views)/[0-9a-f-]{36})', request.url.path) is not None)
            mutable = mutable or (request.method == 'PATCH' and re.fullmatch(r'/api/agents/[^/]+/office/channels/[0-9a-f-]{36}', request.url.path) is not None)
            workspace_page_patch = request.method == 'PATCH' and re.fullmatch(
                r'/api/agents/[^/]+/work/workspace-pages/[^/]+', request.url.path) is not None
            mutable = mutable or workspace_page_patch
            mutable = mutable or (request.method == 'POST' and re.fullmatch(
                r'/api/agents/[^/]+/work/workspace-pages/[0-9a-f-]{36}/files(?:/[0-9a-f-]{36}/(?:chunks|complete|discard))?',
                request.url.path) is not None)
            workspace_database_write = ((request.method == 'POST' and re.fullmatch(
                r'/api/agents/[^/]+/work/workspace-databases(?:/[^/]+/(?:records|views))?', request.url.path)) or
                (request.method == 'PATCH' and re.fullmatch(
                    r'/api/agents/[^/]+/work/workspace-databases/[^/]+(?:/(?:records|views)/[^/]+)?', request.url.path)))
            mutable = mutable or workspace_database_write
            mutable = mutable or (request.method == 'POST' and re.fullmatch(
                r'/api/agents/[^/]+/work/workspace/(?:home|favorites|order|trash|restore|duplicate|access)', request.url.path) is not None)
            mutable = mutable or (request.method == 'PATCH' and re.fullmatch(r'/api/organizations/[0-9a-f-]{36}(?:/whatsapp-onboarding|/people/[0-9a-f-]{36})?', request.url.path) is not None)
            mutable = mutable or (request.method == 'POST' and re.fullmatch(
                r'/api/(?:organizations/[0-9a-f-]{36}/invites(?:/[0-9a-f-]{36}/cancel)?|invites/(?:preview|accept))', request.url.path) is not None)
            organization_logo_write = (request.method == 'PATCH' and re.fullmatch(
                r'/api/organizations/[0-9a-f-]{36}/logo', request.url.path) is not None)
            mutable = mutable or organization_logo_write
            mutable = mutable or (request.method == 'POST' and re.fullmatch(
                r'/api/assistant-connections/(?:consent|[A-Za-z0-9_-]{22,128}/revoke)', request.url.path) is not None)
            mutable = mutable or (request.method == 'POST' and re.fullmatch(r'/api/agents/[^/]+/integrations/(?:whatsapp/(?:connect|disconnect)|[a-z0-9_-]+/(?:connect|disconnect))', request.url.path) is not None)
            configuration_write = (request.method == 'POST' and re.fullmatch(
                r'/api/agents/[^/]+/integrations/configurations(?:/[0-9a-f-]{36}/(?:remove|authorize|complete-authorization|verify|execute|disconnect))?', request.url.path) is not None)
            supabase_mcp_write = request.method == 'POST' and re.fullmatch(
                r'/api/agents/[^/]+/integrations/supabase-mcp/(?:authorize|complete|disconnect)', request.url.path) is not None
            native_pairing_write = request.method == 'POST' and re.fullmatch(
                r'/api/agents/[^/]+/integrations/whatsapp/native-pairing/(?:connect|disconnect)', request.url.path) is not None
            mutable = mutable or configuration_write or supabase_mcp_write or native_pairing_write
            whatsapp_access_write = request.method == 'PUT' and re.fullmatch(r'/api/agents/[^/]+/whatsapp/(?:access|fazenda-policy)', request.url.path) is not None
            whatsapp_native_access_write = request.method == 'POST' and re.fullmatch(
                r'/api/agents/[^/]+/whatsapp/access(?:/contacts)?', request.url.path) is not None
            mutable = mutable or whatsapp_access_write or whatsapp_native_access_write
            media_upload = request.method == 'POST' and re.fullmatch(
                r'/api/agents/[^/]+/office/attachments/[0-9a-f-]{36}/content', request.url.path) is not None
            expected_type = 'application/octet-stream' if media_upload else 'application/json'
            work_page_write = ((request.method == 'POST' and re.fullmatch(r'/api/agents/[^/]+/work(?:/workspace-pages)?', request.url.path)) or
                               (request.method == 'PATCH' and re.fullmatch(r'/api/agents/[^/]+/work/[0-9a-f-]{36}(?:/blocks)?', request.url.path)) or
                               workspace_page_patch or workspace_database_write)
            rule_write = request.method == 'POST' and re.fullmatch(r'/api/agents/[^/]+/rules/actions', request.url.path) is not None
            routine_write = request.method == 'POST' and re.fullmatch(
                r'/api/agents/[^/]+/office/channel(?:s/[0-9a-f-]{36}/routines(?:/[0-9a-f-]{36})?|-routine-tests)', request.url.path) is not None
            maximum = (360 * 1024 if rule_write else 40 * 1024 if routine_write else MAX_PAIRING_BODY if native_pairing_write else 100 * 1024 if whatsapp_access_write
                       else 1024 if whatsapp_native_access_write else MAX_OFFICE_UPLOAD if media_upload
                       else 100000 if organization_logo_write else 131072 if work_page_write
                       else 12288 if configuration_write else 4096 if supabase_mcp_write else 16384)
            if mutable and (not origin or request.headers.get('content-type', '').split(';')[0].strip() != expected_type or
                            not request.headers.get('content-length', '').isdigit() or
                            not 0 < int(request.headers['content-length']) <= maximum):
                return JSONResponse({'detail': {'code': 'json_required', 'message': 'Envie a alteração pelo formulário do painel.'}}, status_code=400)
            # These routes enforce their own streaming limits before accumulating bytes.
            if mutable and not (media_upload or organization_logo_write or configuration_write or
                                supabase_mcp_write or native_pairing_write) and len(await request.body()) > maximum:
                return JSONResponse({'detail': {'code': 'invalid_change', 'message': 'A alteração excedeu o limite permitido.'}}, status_code=413)
            if request.method not in ('GET', 'HEAD') and not mutable:
                return JSONResponse({'detail': {'code': 'read_only', 'message': 'Esta conexão permite apenas consulta.'}}, status_code=405,
                                    headers={'Cache-Control': 'no-store'})
        response = await call_next(request)
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'no-referrer'
        return response

    @app.exception_handler(SourceError)
    async def source_error(_request, exc):
        message = exc.message if settings.mode == 'local' or isinstance(exc, BrokerError) else 'Não foi possível consultar os dados deste agente.'
        return JSONResponse({'detail': {'code': exc.code, 'message': message}}, status_code=getattr(exc, 'status', 503))

    def identity(request):
        # Explicit mode selection, never fall back to the local reader after any failure.
        if settings.mode != 'supabase':
            raise failure(503, 'platform_not_configured', 'O modo da plataforma precisa ser configurado.')
        return gateway.verify(request.headers.get('authorization'))

    @app.get('/api/config')
    def config():
        return settings.public()

    def control_protocol_health():
        if operations is not None:
            clients = [operations] if isinstance(operations, OperationClient) else []
        else:
            # These are the control clients already validated by HermesBindings.
            clients = getattr(bindings, '_operations', {}).values()
        by_socket = {client.socket_path: client for client in clients}
        if not by_socket:
            return {'expected': CONTROL_PROTOCOL, 'found': None, 'compatible': None}
        versions = set()
        for client in by_socket.values():
            try:
                info = client.service_info()
            except BrokerError:
                info = None
            versions.add(info['protocol'] if info is not None else None)
        compatible = versions == {CONTROL_PROTOCOL}
        # Show a known mismatch even when another broker cannot report its version.
        found = CONTROL_PROTOCOL if compatible else min(versions - {CONTROL_PROTOCOL, None}, default=None)
        return {'expected': CONTROL_PROTOCOL, 'found': found, 'compatible': compatible}

    @app.get('/api/health')
    def health():
        return {'service': 'doers-panel', 'mode': 'local-read-only' if settings.mode == 'local' else settings.mode,
                'configured': settings.configured, 'execution_enabled': False,
                'control_protocol': control_protocol_health()}

    @app.get('/api/session')
    def session(request: Request):
        if settings.mode == 'local':
            return {'mode': 'local', 'user': None}
        user, _token = identity(request)
        return {'mode': 'supabase', 'user': user}

    @app.get('/api/organizations')
    def organizations(request: Request):
        if settings.mode == 'local':
            return {'organizations': [{'id': 'local', 'name': 'Doers · piloto local', 'slug': 'local', 'role': 'owner'}]}
        user, token = identity(request)
        return {'organizations': gateway.organizations(user, token)}

    @app.get('/api/agents')
    def agents(request: Request, organization_id: Optional[str] = None):
        if settings.mode == 'local':
            return local_reader.agents()
        user, token = identity(request)
        if not organization_id:
            raise failure(400, 'organization_required', 'Escolha um espaço para consultar os agentes.')
        rows = gateway.agents(user, token, organization_id)
        return catalog_payload(rows, canonical_id(organization_id), bindings)

    @app.get('/api/agents/{agent_id}/routines')
    def routines(agent_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        if settings.mode == 'local':
            if agent_id != 'steve' or profile_id not in (None, 'default'):
                raise failure(404, 'not_found', 'Recurso não disponível nesta conexão.')
            return local_reader.snapshot()
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        options = {'profile_id': profile_id} if profile_id is not None else {}
        data = operations.request('snapshot', org_id, scoped_id, **options) if operations else (bindings.operation('snapshot', org_id, scoped_id, **options) if options else bindings.snapshot(org_id, scoped_id))
        role = member_role(user, token, org_id)
        return scoped_capabilities(data, role, org_id, scoped_id)

    def member_role(user, token, org_id):
        roles = {m.get('role') for m in gateway.memberships(user, token, org_id) if m.get('organization_id') == org_id}
        return 'owner' if 'owner' in roles else 'operator' if 'operator' in roles else 'viewer'

    def scoped_capabilities(data, role, org_id, agent_id):
        data.update(role=role, organization_id=org_id, agent_id=agent_id)
        if role not in ('owner', 'operator'):
            data['read_only'] = True
            data['capabilities'] = {key: False for key in data.get('capabilities', {})}
            for collection in ('routines', 'entries', 'profiles', 'processes', 'learnings', 'archived'):
                for item in data.get(collection, []):
                    item['capabilities'] = {key: False for key in item.get('capabilities', {})}
                    for flag in ('editable', 'removable'):
                        if flag in item:
                            item[flag] = False
        return data

    def agent_context(request, organization_id, agent_id, mutate=False):
        user, token = identity(request)
        if not organization_id:
            raise failure(400, 'organization_required', 'Escolha um espaço para consultar este agente.')
        rows = gateway.agents(user, token, organization_id, agent_id)
        if len(rows) != 1:
            raise failure(404, 'not_found', 'Recurso não disponível para esta conta.')
        org_id, scoped_id = rows[0]['organization_id'], rows[0]['id']
        # Every non-GET agent route is a panel command. This is deliberately
        # based on the authenticated, server-resolved organization ID, never a
        # slug or a value supplied by the browser.
        panel_write = request.method in ('POST', 'PUT', 'PATCH', 'DELETE')
        if org_id == GUSTAVO_ORGANIZATION_ID and (mutate or panel_write):
            raise failure(403, 'organization_read_only', 'A Operação Gustavo está disponível apenas para visualização neste painel.')
        if org_id == GUSTAVO_ORGANIZATION_ID and request.method == 'GET' and not re.fullmatch(
                r'/api/agents/[^/]+/profiles', request.url.path):
            raise failure(403, 'organization_read_only', 'A Operação Gustavo exibe apenas os agentes vinculados neste painel.')
        if mutate:
            gateway.require_operator(user, token, org_id)
        return user, token, org_id, scoped_id

    def invoke(name, org_id, agent_id, **kwargs):
        return operations.request(name, org_id, agent_id, **kwargs) if operations else bindings.operation(name, org_id, agent_id, **kwargs)

    def provider_invoke(name, user, token, org_id, scoped_id, profile_id=None, **kwargs):
        client = bindings.provider_client(org_id, scoped_id) if bindings is not None and hasattr(bindings, 'provider_client') else None
        if client is not None:
            restriction = getattr(bindings, 'provider_subscription_only', None)
            subscription_only = restriction(org_id, scoped_id) if restriction else None
            if type(subscription_only) is not bool and name not in PUBLIC_READS:
                raise failure(503, 'provider_not_configured', 'Política da conexão de IA indisponível.')
            owner = subscription_only is True and member_role(user, token, org_id) == 'owner'
            if subscription_only is True and name not in PUBLIC_READS and (not owner or name not in EXCLUSIVE_RPC):
                raise failure(403, 'provider_access_required', 'O responsável pode conectar a assinatura ChatGPT da organização.')
            options = dict(actor_id=user['id'], requester_token=token, **kwargs)
            if getattr(client, 'supports_profiles', False):
                options['profile_id'] = provider_profile(name, profile_id)
            elif profile_id not in (None, 'default'):
                raise failure(503, 'provider_not_configured', 'A conexão de IA deste agente ainda não está disponível.')
            wire = EXCLUSIVE_RPC[name] if subscription_only is True and name not in PUBLIC_READS else name
            result = client.request(wire, org_id, scoped_id, **options)
            validate_provider_scope(result, org_id, scoped_id, options.get('profile_id'), kwargs.get('attempt_id'))
            if subscription_only is not False:
                result['capabilities']['api_key'] = False
                if not owner:
                    result['capabilities'].update(subscription=False, models=False)
                    result.pop('attempt', None)
            return result
        if profile_id not in (None, 'default'):
            raise failure(503, 'provider_not_configured', 'A conexão de IA deste agente ainda não está disponível.')
        if injected_provider is None:
            if name == 'snapshot':
                return provider_disabled()
            raise failure(503, 'provider_not_configured', 'Este agente ainda não tem uma conexão de provedor configurada.')
        result = injected_provider.request(name, org_id, scoped_id, actor_id=user['id'], requester_token=token, **kwargs)
        validate_provider_scope(result, org_id, scoped_id, attempt_id=kwargs.get('attempt_id'))
        return result

    def provider_scope(data, role, org_id, agent_id):
        data.update(role=role, organization_id=org_id, agent_id=agent_id)
        if role not in ('owner', 'operator'):
            data['capabilities'] = {'subscription': False, 'api_key': False}
            data.pop('attempt', None)
        return data

    def profiles_owner_only(org_id, agent_id):
        lookup = getattr(bindings, 'profiles_owner_only', None)
        return lookup is not None and lookup(org_id, agent_id)

    def profiles_role(user, token, org_id, agent_id):
        if org_id == GUSTAVO_ORGANIZATION_ID:
            return 'viewer'
        role = member_role(user, token, org_id)
        if profiles_owner_only(org_id, agent_id) and role != 'owner':
            raise failure(403, 'profile_access_required', 'Apenas o responsável pelo escritório pode acessar estes perfis.')
        return role

    @app.get('/api/agents/{agent_id}/profiles')
    def profiles_list(agent_id: str, request: Request, organization_id: Optional[str] = None):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        role = profiles_role(user, token, org_id, scoped_id)
        result = invoke('profiles_list', org_id, scoped_id)
        return scoped_capabilities(result, role, org_id, scoped_id)

    async def profiles_change(agent_id, request, organization_id, name, profile_id=None):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id, mutate=True)
        role = await run_in_threadpool(profiles_role, user, token, org_id, scoped_id)
        try:
            body = await request.json()
            if not isinstance(body, dict):
                raise ValueError('Invalid body')
        except (ValueError, TypeError):
            raise failure(400, 'invalid_change', 'Confira os dados do agente.') from None
        kwargs = {'body': body, 'actor_id': user['id']}
        if profile_id is not None:
            kwargs['profile_id'] = profile_id
        try:
            result = await run_in_threadpool(invoke, name, org_id, scoped_id, **kwargs)
        except BrokerError as exc:
            if exc.code == 'stale_revision':
                raise BrokerError('profile_revision_conflict', 409) from None
            raise
        return scoped_capabilities(result, role, org_id, scoped_id)

    @app.post('/api/agents/{agent_id}/profiles')
    async def profiles_create(agent_id: str, request: Request, organization_id: Optional[str] = None):
        return await profiles_change(agent_id, request, organization_id, 'profiles_create')

    @app.post('/api/agents/{agent_id}/profiles/visibility')
    async def profiles_visibility(agent_id: str, request: Request, organization_id: Optional[str] = None):
        return await profiles_change(agent_id, request, organization_id, 'profiles_visibility')

    @app.patch('/api/agents/{agent_id}/profiles/{profile_id}')
    async def profiles_patch(agent_id: str, profile_id: str, request: Request, organization_id: Optional[str] = None):
        return await profiles_change(agent_id, request, organization_id, 'profiles_patch', profile_id)

    @app.get('/api/agents/{agent_id}/provider')
    def provider_snapshot(agent_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        return provider_scope(provider_invoke('snapshot', user, token, org_id, scoped_id, profile_id=profile_id),
                              member_role(user, token, org_id), org_id, scoped_id)

    @app.get('/api/agents/{agent_id}/provider/models')
    def provider_models(agent_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        return provider_scope(provider_invoke('models', user, token, org_id, scoped_id, profile_id=profile_id),
                              member_role(user, token, org_id), org_id, scoped_id)

    @app.post('/api/agents/{agent_id}/provider/model')
    async def provider_model(agent_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        return await provider_write('model', agent_id, request, organization_id, profile_id)

    @app.get('/api/agents/{agent_id}/provider/attempts/{attempt_id}')
    def provider_attempt(agent_id: str, attempt_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        # Attempts contain a device challenge; viewers may only see sanitized connection status.
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id, True)
        return provider_scope(provider_invoke('attempt', user, token, org_id, scoped_id, profile_id=profile_id, attempt_id=canonical_id(attempt_id)),
                              member_role(user, token, org_id), org_id, scoped_id)

    async def provider_write(name, agent_id, request, organization_id, profile_id=None, **kwargs):
        if any(len(request.query_params.getlist(key)) > 1 for key in ('profile_id', 'organization_id')):
            raise failure(400, 'invalid_change', 'Informe a organização e o perfil no máximo uma vez.')
        user, token, org_id, scoped_id = await run_in_threadpool(agent_context, request, organization_id, agent_id, True)
        try:
            body = validate_provider_body(name, await request.json())
        except (ValueError, TypeError, AttributeError):
            raise failure(400, 'invalid_change', 'Confira os dados da conexão.') from None
        data = await run_in_threadpool(provider_invoke, name, user, token, org_id, scoped_id, profile_id=profile_id, body=body, **kwargs)
        role = await run_in_threadpool(member_role, user, token, org_id)
        return provider_scope(data, role, org_id, scoped_id)

    @app.post('/api/agents/{agent_id}/provider/subscription')
    async def provider_subscription(agent_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        return await provider_write('subscription', agent_id, request, organization_id, profile_id)

    @app.post('/api/agents/{agent_id}/provider/api-key')
    async def provider_api_key(agent_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        return await provider_write('api_key', agent_id, request, organization_id, profile_id)

    @app.post('/api/agents/{agent_id}/provider/attempts/{attempt_id}/cancel')
    async def provider_cancel(agent_id: str, attempt_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        return await provider_write('cancel', agent_id, request, organization_id, profile_id, attempt_id=canonical_id(attempt_id))

    @app.get('/api/agents/{agent_id}/processes')
    def processes(agent_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        options = {'profile_id': profile_id} if profile_id is not None else {}
        data = invoke('processes', org_id, scoped_id, **options)
        require_process_scope(data, org_id, scoped_id, profile_id)
        return scoped_capabilities(data, member_role(user, token, org_id), org_id, scoped_id)

    @app.get('/api/agents/{agent_id}/runtime')
    def runtime(agent_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        return scoped_capabilities(invoke('runtime', org_id, scoped_id, **({'profile_id': profile_id} if profile_id is not None else {})), member_role(user, token, org_id), org_id, scoped_id)

    @app.get('/api/agents/{agent_id}/office')
    def office(agent_id: str, request: Request, organization_id: Optional[str] = None):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        role = member_role(user, token, org_id)
        data = invoke('office', org_id, scoped_id)
        client = computer_client(org_id, scoped_id) if role in ('owner', 'operator') else None
        features = client.computer_capabilities(org_id, scoped_id) if client else {}
        for profile in data.get('profiles', []):
            capabilities = profile.setdefault('capabilities', {})
            for name in ('computer_view', 'computer_control', 'computer_input_batch'):
                capabilities.pop(name, None)
            if profile.get('id') == COMPUTER_PROFILE_ID:
                capabilities.update(features)
        return scoped_capabilities(data, role, org_id, scoped_id)

    def computer_client(org_id, scoped_id):
        bound_client = getattr(bindings, 'computer_view_client', None)
        return bound_client(org_id, scoped_id) if bound_client else None

    def computer_scope(agent_id, request, organization_id, profile_id):
        if settings.mode != 'supabase' or not settings.configured:
            raise failure(503, 'platform_not_configured', 'O modo da plataforma precisa ser configurado.')
        token = bearer_token(request.headers.get('authorization'))
        if not organization_id:
            raise failure(400, 'organization_required', 'Escolha um espaço para consultar este agente.')
        # Keep frame/control routes behind the same authenticated tenant gate
        # as every other agent route.
        agent_context(request, organization_id, agent_id)
        if profile_id != COMPUTER_PROFILE_ID:
            raise BrokerError('not_found', 404)
        if len(request.query_params.multi_items()) != 2:
            raise BrokerError('invalid_change', 400)
        org_id, scoped_id = canonical_id(organization_id), canonical_id(agent_id)
        client = computer_client(org_id, scoped_id)
        if client is None:
            raise BrokerError('not_found', 404)
        return client, org_id, scoped_id, token

    @app.get('/api/agents/{agent_id}/office/computer/frame')
    def office_computer_frame(agent_id: str, request: Request, organization_id: Optional[str] = None,
                              profile_id: Optional[str] = None):
        client, org_id, scoped_id, token = computer_scope(agent_id, request, organization_id, profile_id)
        result = client.computer_frame(org_id, scoped_id, token)
        data = decode_frame(result.get('jpeg_base64'))
        return Response(content=data, media_type='image/jpeg', headers={'Cross-Origin-Resource-Policy': 'same-origin'})

    @app.post('/api/agents/{agent_id}/office/computer/{action}')
    async def office_computer_control(action: str, agent_id: str, request: Request,
                                      organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        if action not in COMPUTER_ACTIONS:
            raise HTTPException(405 if action == 'frame' else 404)
        client, org_id, scoped_id, token = computer_scope(agent_id, request, organization_id, profile_id)
        try:
            body = await request.json()
        except (ValueError, UnicodeError):
            raise BrokerError('invalid_change', 400) from None
        validate_control(action, body)
        return await run_in_threadpool(client.computer_control, org_id, scoped_id, token, action, body)

    def office_invoke(name, user, org_id, scoped_id, **kwargs):
        client = bindings.office_client(org_id, scoped_id) if bindings is not None and hasattr(bindings, 'office_client') else None
        client = client or injected_office
        if client is None:
            if name == 'office_list':
                return {'enabled': False, 'conversations': [], 'capabilities': {'chat': False, 'tasks': False, 'meetings': False, 'stop': False, 'approval': False}}
            raise failure(503, 'office_not_configured', 'As conversas deste Office ainda precisam ser conectadas ao Hermes.')
        return client.request(name, org_id, scoped_id, actor_id=user['id'], **kwargs)

    def work_scope(data, role, org_id, scoped_id):
        data = dict(data)
        writable = role in ('owner', 'operator')
        capabilities = dict(data.get('capabilities') or {})
        for key in ('create', 'update', 'projects', 'properties', 'views', 'execute', 'schedule', 'cancel_execution', 'comment', 'request_revision', 'approve_delivery', 'upload_files', 'patch_blocks'):
            capabilities[key] = writable and capabilities.get(key, key in ('create', 'update'))
        data['capabilities'] = capabilities
        return scoped_capabilities(data, role, org_id, scoped_id)

    @app.get('/api/agents/{agent_id}/work')
    def work_list(agent_id: str, request: Request, organization_id: Optional[str] = None,
                  status: Optional[str] = Query(default=None, max_length=30),
                  q: Optional[str] = Query(default=None, max_length=160),
                  limit: int = Query(default=100, ge=1, le=100),
                  offset: Optional[int] = Query(default=None, ge=0, le=WORK_MAX_OFFSET)):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        options = {key: value for key, value in {'status': status, 'q': q, 'limit': limit, 'offset': offset}.items() if value is not None}
        data = office_invoke('office_work_list', user, org_id, scoped_id, **options)
        return work_scope(data, member_role(user, token, org_id), org_id, scoped_id)

    def mention_agent_directory(org_id, agents):
        # Profile homes/bindings are resolved only by the private broker, never by the client.
        def read(agent):
            entry = {'id': canonical_id(agent['id']), 'name': agent['name'], 'profiles': [], 'available': False}
            if profiles_owner_only(org_id, entry['id']):
                return entry
            try:
                data = invoke('profiles_list', org_id, entry['id'])
                profiles = data.get('profiles') if isinstance(data, dict) else None
                if not isinstance(profiles, list) or len(profiles) > 32:
                    raise BrokerError('invalid_change', 503)
                for profile in profiles:
                    if not isinstance(profile, dict):
                        raise BrokerError('invalid_change', 503)
                    if profile.get('available', True) and profile.get('visible', True):
                        if (not isinstance(profile.get('id'), str) or not AGENT_PROFILE_ID.fullmatch(profile['id']) or
                                not isinstance(profile.get('name'), str) or not profile['name'].strip() or len(profile['name']) > 120):
                            raise BrokerError('invalid_change', 503)
                        entry['profiles'].append({'id': profile['id'], 'name': profile['name']})
                entry['available'] = bool(entry['profiles'])
            except (BrokerError, HTTPException):
                # No implicit default/root agent when a binding/profile source is unavailable.
                entry['profiles'] = []
            return entry
        if not agents:
            return []
        with ThreadPoolExecutor(max_workers=min(4, len(agents))) as pool:
            return list(pool.map(read, agents))

    @app.get('/api/agents/{agent_id}/work/members')
    def work_members(agent_id: str, request: Request, organization_id: Optional[str] = None,
                     agent_offset: int = Query(default=0, ge=0, le=10000)):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        agents = [agent for agent in gateway.agents(user, token, org_id) if agent.get('status') == 'active']
        batch = agents[agent_offset:agent_offset + 8]
        return {'members': gateway.work_members(user, token, org_id), 'mention_agent_id': scoped_id,
                'mention_agents': mention_agent_directory(org_id, batch),
                'mention_agent_next_offset': agent_offset + len(batch) if agent_offset + len(batch) < len(agents) else None}

    # Static collection paths must precede the task-ID route.
    def work_collection_routes(collection):
        async def read_collection(agent_id: str, request: Request, organization_id: Optional[str] = None,
                                  limit: Optional[int] = Query(default=None, ge=1, le=100),
                                  offset: Optional[int] = Query(default=None, ge=0, le=WORK_MAX_OFFSET)):
            user, token, org_id, scoped_id = await run_in_threadpool(agent_context, request, organization_id, agent_id)
            options = {key: value for key, value in {'limit': limit, 'offset': offset}.items() if value is not None}
            data = await run_in_threadpool(office_invoke, 'office_work_' + collection + '_list', user, org_id, scoped_id, **options)
            role = await run_in_threadpool(member_role, user, token, org_id)
            return work_scope(data, role, org_id, scoped_id)

        async def create_entity(agent_id: str, request: Request, organization_id: Optional[str] = None):
            return await work_write('office_work_' + collection + '_create', agent_id, request, organization_id)

        async def update_entity(agent_id: str, entity_id: str, request: Request, organization_id: Optional[str] = None):
            return await work_write('office_work_' + collection + '_update', agent_id, request, organization_id, entity_id=canonical_id(entity_id))

        path = '/api/agents/{agent_id}/work/' + collection
        app.add_api_route(path, read_collection, methods=['GET'], name='work_' + collection + '_list')
        app.add_api_route(path, create_entity, methods=['POST'], name='work_' + collection + '_create')
        app.add_api_route(path + '/{entity_id}', update_entity, methods=['PATCH'], name='work_' + collection + '_update')

    for collection in ('projects', 'properties', 'views'):
        work_collection_routes(collection)

    def workspace_scope(data, role, org_id, scoped_id):
        writable = role in ('owner', 'operator')
        return scoped_capabilities(dict(data, capabilities={'create': writable, 'update': writable}), role, org_id, scoped_id)

    @app.get('/api/agents/{agent_id}/work/workspace-pages')
    def workspace_pages(agent_id: str, request: Request, organization_id: Optional[str] = None):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        data = office_invoke('office_work_workspace_pages_list', user, org_id, scoped_id)
        return workspace_scope(data, member_role(user, token, org_id), org_id, scoped_id)

    @app.post('/api/agents/{agent_id}/work/workspace-pages')
    async def workspace_page_create(agent_id: str, request: Request, organization_id: Optional[str] = None):
        return await work_write('office_work_workspace_pages_create', agent_id, request, organization_id, scope=workspace_scope)

    @app.get('/api/agents/{agent_id}/work/workspace-pages/{page_id}')
    def workspace_page(agent_id: str, page_id: str, request: Request, organization_id: Optional[str] = None):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        data = office_invoke('office_work_workspace_pages_get', user, org_id, scoped_id, page_id=canonical_id(page_id))
        return workspace_scope(data, member_role(user, token, org_id), org_id, scoped_id)

    @app.patch('/api/agents/{agent_id}/work/workspace-pages/{page_id}')
    async def workspace_page_update(agent_id: str, page_id: str, request: Request, organization_id: Optional[str] = None):
        return await work_write('office_work_workspace_pages_update', agent_id, request, organization_id,
                                scope=workspace_scope, page_id=canonical_id(page_id))

    @app.get('/api/agents/{agent_id}/work/workspace-pages/{page_id}/blocks/{block_id}/rows')
    def workspace_page_block_rows(agent_id: str, page_id: str, block_id: str, request: Request, organization_id: Optional[str] = None,
                                  limit: int = Query(default=50, ge=1, le=50), offset: int = Query(default=0, ge=0, le=WORK_MAX_OFFSET)):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        data = office_invoke('office_work_workspace_pages_block_rows', user, org_id, scoped_id, page_id=canonical_id(page_id),
                            block_id=canonical_id(block_id), limit=limit, offset=offset)
        return workspace_scope(data, member_role(user, token, org_id), org_id, scoped_id)

    @app.get('/api/agents/{agent_id}/work/workspace-pages/{page_id}/files')
    def workspace_files(agent_id: str, page_id: str, request: Request, organization_id: Optional[str] = None,
                        limit: int = Query(default=50, ge=1, le=50), offset: int = Query(default=0, ge=0, le=WORK_MAX_OFFSET)):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        data = office_invoke('office_workspace_files_list', user, org_id, scoped_id,
                             page_id=canonical_id(page_id), limit=limit, offset=offset)
        return work_scope(data, member_role(user, token, org_id), org_id, scoped_id)

    @app.post('/api/agents/{agent_id}/work/workspace-pages/{page_id}/files')
    async def workspace_file_begin(agent_id: str, page_id: str, request: Request, organization_id: Optional[str] = None):
        return await work_write('office_workspace_files_begin', agent_id, request, organization_id, page_id=canonical_id(page_id))

    @app.get('/api/agents/{agent_id}/work/workspace-pages/{page_id}/files/{file_id}')
    def workspace_file_info(agent_id: str, page_id: str, file_id: str, request: Request, organization_id: Optional[str] = None):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        data = office_invoke('office_workspace_file_info', user, org_id, scoped_id,
                             page_id=canonical_id(page_id), file_id=canonical_id(file_id))
        return work_scope(data, member_role(user, token, org_id), org_id, scoped_id)

    def workspace_file_write_route(action):
        async def write_file(agent_id: str, page_id: str, file_id: str, request: Request, organization_id: Optional[str] = None):
            return await work_write('office_workspace_file_' + action, agent_id, request, organization_id,
                                    page_id=canonical_id(page_id), file_id=canonical_id(file_id))
        suffix = 'chunks' if action == 'chunk' else action
        app.add_api_route('/api/agents/{agent_id}/work/workspace-pages/{page_id}/files/{file_id}/' + suffix,
                          write_file, methods=['POST'], name='workspace_file_' + action)

    for action in ('chunk', 'complete', 'discard'):
        workspace_file_write_route(action)

    @app.get('/api/agents/{agent_id}/work/workspace-pages/{page_id}/files/{file_id}/content')
    def workspace_file_content(agent_id: str, page_id: str, file_id: str, request: Request,
                               organization_id: Optional[str] = None, inline: bool = False):
        user, _token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        return media_stream('office_workspace_file_download', user, org_id, scoped_id, canonical_id(file_id),
                            page_id=canonical_id(page_id), inline=inline)

    # What surrounds pages and bases: home, favorites, order, trash, copies, who sees each one and the search.
    def workspace_library_write(path, action):
        async def write(agent_id: str, request: Request, organization_id: Optional[str] = None):
            return await work_write('office_work_workspace_library_' + action, agent_id, request, organization_id, scope=workspace_scope)
        app.add_api_route('/api/agents/{agent_id}/work/workspace/' + path, write, methods=['POST'], name='workspace_' + action)

    for path, action in (('home', 'home'), ('favorites', 'favorite'), ('order', 'arrange'), ('trash', 'trash'), ('restore', 'restore'),
                         ('duplicate', 'duplicate'), ('access', 'share')):
        workspace_library_write(path, action)

    def workspace_library_read(agent_id, request, organization_id, action, **options):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        role = member_role(user, token, org_id)
        if action == 'audience':
            options['owner'] = role == 'owner'
        data = office_invoke('office_work_workspace_library_' + action, user, org_id, scoped_id, **options)
        return workspace_scope(data, role, org_id, scoped_id)

    @app.get('/api/agents/{agent_id}/work/workspace/trash')
    def workspace_trash(agent_id: str, request: Request, organization_id: Optional[str] = None):
        return workspace_library_read(agent_id, request, organization_id, 'trash_list')

    @app.get('/api/agents/{agent_id}/work/workspace/search')
    def workspace_search(agent_id: str, request: Request, organization_id: Optional[str] = None, q: str = Query(default='', max_length=160)):
        return workspace_library_read(agent_id, request, organization_id, 'search', q=q)

    @app.get('/api/agents/{agent_id}/work/workspace/access/{kind}/{item_id}')
    def workspace_audience(agent_id: str, kind: str, item_id: str, request: Request, organization_id: Optional[str] = None):
        return workspace_library_read(agent_id, request, organization_id, 'audience', kind=kind, item_id=canonical_id(item_id))

    @app.get('/api/agents/{agent_id}/work/workspace-databases')
    def workspace_databases(agent_id: str, request: Request, organization_id: Optional[str] = None):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        data = office_invoke('office_work_workspace_databases_list', user, org_id, scoped_id)
        return workspace_scope(data, member_role(user, token, org_id), org_id, scoped_id)

    @app.post('/api/agents/{agent_id}/work/workspace-databases')
    async def workspace_database_create(agent_id: str, request: Request, organization_id: Optional[str] = None):
        return await work_write('office_work_workspace_databases_create', agent_id, request, organization_id, scope=workspace_scope)

    @app.patch('/api/agents/{agent_id}/work/workspace-databases/{database_id}')
    async def workspace_database_update(agent_id: str, database_id: str, request: Request, organization_id: Optional[str] = None):
        return await work_write('office_work_workspace_databases_update', agent_id, request, organization_id, scope=workspace_scope,
                                database_id=canonical_id(database_id))

    @app.get('/api/agents/{agent_id}/work/workspace-databases/{database_id}/records')
    def workspace_database_records(agent_id: str, database_id: str, request: Request, organization_id: Optional[str] = None,
                                   limit: int = Query(default=50, ge=1, le=100), offset: int = Query(default=0, ge=0, le=WORK_MAX_OFFSET),
                                   view_id: Optional[str] = None):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        data = office_invoke('office_work_workspace_databases_record_list', user, org_id, scoped_id,
                            database_id=canonical_id(database_id), limit=limit, offset=offset, **({'view_id': canonical_id(view_id)} if view_id else {}))
        return workspace_scope(data, member_role(user, token, org_id), org_id, scoped_id)

    @app.post('/api/agents/{agent_id}/work/workspace-databases/{database_id}/records')
    async def workspace_database_record_create(agent_id: str, database_id: str, request: Request, organization_id: Optional[str] = None):
        return await work_write('office_work_workspace_databases_record_create', agent_id, request, organization_id, scope=workspace_scope,
                                database_id=canonical_id(database_id))

    @app.get('/api/agents/{agent_id}/work/workspace-databases/{database_id}/records/{record_id}')
    def workspace_database_record(agent_id: str, database_id: str, record_id: str, request: Request, organization_id: Optional[str] = None):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        data = office_invoke('office_work_workspace_databases_record_get', user, org_id, scoped_id,
                            database_id=canonical_id(database_id), record_id=canonical_id(record_id))
        return workspace_scope(data, member_role(user, token, org_id), org_id, scoped_id)

    @app.patch('/api/agents/{agent_id}/work/workspace-databases/{database_id}/records/{record_id}')
    async def workspace_database_record_update(agent_id: str, database_id: str, record_id: str, request: Request,
                                               organization_id: Optional[str] = None):
        return await work_write('office_work_workspace_databases_record_update', agent_id, request, organization_id, scope=workspace_scope,
                                database_id=canonical_id(database_id), record_id=canonical_id(record_id))

    @app.post('/api/agents/{agent_id}/work/workspace-databases/{database_id}/views')
    async def workspace_database_view_create(agent_id: str, database_id: str, request: Request, organization_id: Optional[str] = None):
        return await work_write('office_work_workspace_databases_view_create', agent_id, request, organization_id, scope=workspace_scope,
                                database_id=canonical_id(database_id))

    @app.patch('/api/agents/{agent_id}/work/workspace-databases/{database_id}/views/{view_id}')
    async def workspace_database_view_update(agent_id: str, database_id: str, view_id: str, request: Request,
                                             organization_id: Optional[str] = None):
        return await work_write('office_work_workspace_databases_view_update', agent_id, request, organization_id, scope=workspace_scope,
                                database_id=canonical_id(database_id), view_id=canonical_id(view_id))

    def work_cards_answer(agent_id, request, organization_id, name, **options):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        data = office_invoke('office_work_cards_' + name, user, org_id, scoped_id, **options)
        # Names come from the current directory, and only when a task belongs to somebody else.
        others = {card.get('assignee_user_id') for card in data['cards']} - {None, user['id']}
        if others:
            names = {member['id']: member['name'] for member in gateway.work_members(user, token, org_id)}
            for card in data['cards']:
                if card.get('assignee_user_id') in others:
                    card['assignee_name'] = names.get(card['assignee_user_id'])
        return workspace_scope(data, member_role(user, token, org_id), org_id, scoped_id) | {'viewer_id': user['id']}

    @app.get('/api/agents/{agent_id}/work/cards')
    def work_cards(agent_id: str, request: Request, organization_id: Optional[str] = None,
                   ref: list[str] = Query(default=[], max_length=40)):
        return work_cards_answer(agent_id, request, organization_id, 'get', refs=ref)

    @app.get('/api/agents/{agent_id}/work/cards/search')
    def work_cards_search(agent_id: str, request: Request, organization_id: Optional[str] = None,
                          kind: str = Query(default='', max_length=20), q: str = Query(default='', max_length=160)):
        return work_cards_answer(agent_id, request, organization_id, 'find', kind=kind, q=q)

    @app.get('/api/agents/{agent_id}/work/{work_id}')
    def work_item(agent_id: str, work_id: str, request: Request, organization_id: Optional[str] = None):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        data = office_invoke('office_work_get', user, org_id, scoped_id, work_id=canonical_id(work_id))
        return work_scope(data, member_role(user, token, org_id), org_id, scoped_id)

    async def work_write(operation, agent_id, request, organization_id, *, scope=work_scope, **kwargs):
        user, token, org_id, scoped_id = await run_in_threadpool(agent_context, request, organization_id, agent_id, True)
        try:
            body = await request.json()
            if not isinstance(body, dict):
                raise ValueError('Invalid work body')
        except (ValueError, TypeError, RecursionError):
            raise failure(400, 'invalid_change', 'Confira os dados do trabalho.') from None
        await run_in_threadpool(gateway.require_operator, user, token, org_id)
        sharing = operation == 'office_work_workspace_library_share'
        if sharing:
            kwargs['owner'] = await run_in_threadpool(member_role, user, token, org_id) == 'owner'
        if body.get('access') is not None and (sharing or operation in ('office_work_workspace_pages_create',
                'office_work_workspace_databases_create', 'office_work_workspace_databases_record_create')):
            access = WorkspaceAccess.parse(body['access'])
            members = await run_in_threadpool(gateway.work_members, user, token, org_id)
            roles = {member['id']: member['role'] for member in members}
            if not access.readers <= roles.keys() or any(roles[actor] not in ('owner', 'operator') for actor in access.editors):
                raise BrokerError('workspace_access_members_invalid', 400)
        if operation in ('office_work_create', 'office_work_update') and body.get('assignee_user_id') is not None:
            members = await run_in_threadpool(gateway.work_members, user, token, org_id)
            kwargs['assignee_user_ids'] = [member['id'] for member in members if member['id'] == body['assignee_user_id']]
        if operation == 'office_work_comment_create' and isinstance(body.get('mentions'), list) and any(isinstance(mention, dict) for mention in body['mentions']):
            # Directory authority is refreshed at write time; never trust IDs/names from the browser.
            members = await run_in_threadpool(gateway.work_members, user, token, org_id)
            agents = await run_in_threadpool(gateway.agents, user, token, org_id)
            requested_users = {mention.get('id') for mention in body['mentions'] if isinstance(mention, dict) and mention.get('type') == 'user' and isinstance(mention.get('id'), str)}
            kwargs['mention_user_ids'] = [member['id'] for member in members if member['id'] in requested_users]
            requested = {mention.get('id') for mention in body['mentions'] if isinstance(mention, dict) and mention.get('type') == 'agent' and isinstance(mention.get('id'), str)}
            if len(requested) > 20:
                raise failure(400, 'invalid_change', 'Mencione no máximo 20 pessoas ou agentes.')
            directory = await run_in_threadpool(mention_agent_directory, org_id, [agent for agent in agents if agent.get('status') == 'active' and agent['id'] in requested])
            kwargs['mention_agent_profiles'] = [{'id': agent['id'], 'profile_id': profile['id']} for agent in directory for profile in agent['profiles']]
        data = await run_in_threadpool(office_invoke, operation, user, org_id, scoped_id, body=body, **kwargs)
        role = await run_in_threadpool(member_role, user, token, org_id)
        return scope(data, role, org_id, scoped_id)

    @app.post('/api/agents/{agent_id}/work')
    async def work_create(agent_id: str, request: Request, organization_id: Optional[str] = None):
        return await work_write('office_work_create', agent_id, request, organization_id)

    @app.patch('/api/agents/{agent_id}/work/{work_id}')
    async def work_update(agent_id: str, work_id: str, request: Request, organization_id: Optional[str] = None):
        return await work_write('office_work_update', agent_id, request, organization_id, work_id=canonical_id(work_id))

    @app.post('/api/agents/{agent_id}/work/{work_id}/execution')
    async def work_execute(agent_id: str, work_id: str, request: Request, organization_id: Optional[str] = None):
        return await work_write('office_work_execute', agent_id, request, organization_id, work_id=canonical_id(work_id))

    @app.get('/api/agents/{agent_id}/work/{work_id}/page')
    def work_page(agent_id: str, work_id: str, request: Request, organization_id: Optional[str] = None):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        data = office_invoke('office_work_page_get', user, org_id, scoped_id, work_id=canonical_id(work_id))
        return work_scope(data, member_role(user, token, org_id), org_id, scoped_id)

    @app.patch('/api/agents/{agent_id}/work/{work_id}/blocks')
    async def work_blocks_patch(agent_id: str, work_id: str, request: Request, organization_id: Optional[str] = None):
        return await work_write('office_work_blocks_patch', agent_id, request, organization_id, work_id=canonical_id(work_id))

    @app.get('/api/agents/{agent_id}/work/{work_id}/blocks/{block_id}/rows')
    def work_block_rows(agent_id: str, work_id: str, block_id: str, request: Request, organization_id: Optional[str] = None,
                        limit: int = Query(default=50, ge=1, le=50), offset: int = Query(default=0, ge=0, le=WORK_MAX_OFFSET)):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        data = office_invoke('office_work_block_rows', user, org_id, scoped_id, work_id=canonical_id(work_id),
                            block_id=canonical_id(block_id), limit=limit, offset=offset)
        return work_scope(data, member_role(user, token, org_id), org_id, scoped_id)

    @app.get('/api/agents/{agent_id}/work/{work_id}/files')
    def work_files(agent_id: str, work_id: str, request: Request, organization_id: Optional[str] = None,
                   limit: int = Query(default=50, ge=1, le=50), offset: int = Query(default=0, ge=0, le=WORK_MAX_OFFSET)):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        data = office_invoke('office_work_files_list', user, org_id, scoped_id, work_id=canonical_id(work_id), limit=limit, offset=offset)
        return work_scope(data, member_role(user, token, org_id), org_id, scoped_id)

    @app.post('/api/agents/{agent_id}/work/{work_id}/files')
    async def work_file_begin(agent_id: str, work_id: str, request: Request, organization_id: Optional[str] = None):
        return await work_write('office_work_files_begin', agent_id, request, organization_id, work_id=canonical_id(work_id))

    @app.get('/api/agents/{agent_id}/work/{work_id}/files/{file_id}')
    def work_file_info(agent_id: str, work_id: str, file_id: str, request: Request, organization_id: Optional[str] = None):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        data = office_invoke('office_work_file_info', user, org_id, scoped_id, work_id=canonical_id(work_id), file_id=canonical_id(file_id))
        return work_scope(data, member_role(user, token, org_id), org_id, scoped_id)

    def work_file_write_route(action):
        async def write_file(agent_id: str, work_id: str, file_id: str, request: Request, organization_id: Optional[str] = None):
            return await work_write('office_work_file_' + action, agent_id, request, organization_id,
                                    work_id=canonical_id(work_id), file_id=canonical_id(file_id))
        suffix = 'chunks' if action == 'chunk' else action
        app.add_api_route('/api/agents/{agent_id}/work/{work_id}/files/{file_id}/' + suffix, write_file, methods=['POST'], name='work_file_' + action)

    for action in ('chunk', 'complete', 'discard'):
        work_file_write_route(action)

    @app.get('/api/agents/{agent_id}/work/{work_id}/files/{file_id}/content')
    def work_file_content(agent_id: str, work_id: str, file_id: str, request: Request,
                          organization_id: Optional[str] = None, inline: bool = False):
        user, _token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        return media_stream('office_work_file_download', user, org_id, scoped_id, canonical_id(file_id),
                            work_id=canonical_id(work_id), inline=inline)

    @app.get('/api/agents/{agent_id}/work/{work_id}/deliveries')
    def work_deliveries(agent_id: str, work_id: str, request: Request, organization_id: Optional[str] = None,
                        limit: int = Query(default=20, ge=1, le=50), offset: int = Query(default=0, ge=0, le=WORK_MAX_OFFSET)):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        data = office_invoke('office_work_deliveries_list', user, org_id, scoped_id, work_id=canonical_id(work_id), limit=limit, offset=offset)
        return work_scope(data, member_role(user, token, org_id), org_id, scoped_id)

    @app.post('/api/agents/{agent_id}/work/{work_id}/deliveries/{delivery_id}/approve')
    async def work_delivery_approve(agent_id: str, work_id: str, delivery_id: str, request: Request,
                                    organization_id: Optional[str] = None):
        return await work_write('office_work_delivery_approve', agent_id, request, organization_id,
                                work_id=canonical_id(work_id), delivery_id=canonical_id(delivery_id))

    @app.get('/api/agents/{agent_id}/work/{work_id}/comments')
    def work_comments(agent_id: str, work_id: str, request: Request, organization_id: Optional[str] = None,
                      limit: int = Query(default=20, ge=1, le=50), offset: int = Query(default=0, ge=0, le=WORK_MAX_OFFSET)):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        data = office_invoke('office_work_comments_list', user, org_id, scoped_id, work_id=canonical_id(work_id), limit=limit, offset=offset)
        return work_scope(data, member_role(user, token, org_id), org_id, scoped_id)

    @app.post('/api/agents/{agent_id}/work/{work_id}/comments')
    async def work_comment(agent_id: str, work_id: str, request: Request, organization_id: Optional[str] = None):
        return await work_write('office_work_comment_create', agent_id, request, organization_id, work_id=canonical_id(work_id))

    @app.get('/api/agents/{agent_id}/work/{work_id}/attachments/{attachment_id}/content')
    def work_attachment(agent_id: str, work_id: str, attachment_id: str, request: Request,
                        organization_id: Optional[str] = None, inline: bool = False):
        user, _token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        return media_stream('office_work_attachment_download', user, org_id, scoped_id,
                            canonical_id(attachment_id), work_id=canonical_id(work_id), inline=inline)

    @app.get('/api/agents/{agent_id}/office/conversations')
    def office_conversations(agent_id: str, request: Request, organization_id: Optional[str] = None,
                             kind: Optional[str] = Query(default=None, max_length=20),
                             cursor: Optional[str] = Query(default=None, max_length=512)):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        options = {key: value for key, value in {'kind': kind, 'cursor': cursor}.items() if value is not None}
        return scoped_capabilities(office_invoke('office_list', user, org_id, scoped_id, **options), member_role(user, token, org_id), org_id, scoped_id)

    @app.get('/api/agents/{agent_id}/office/conversations/{conversation_id}')
    def office_conversation(agent_id: str, conversation_id: str, request: Request,
                            organization_id: Optional[str] = None,
                            before: Optional[str] = Query(default=None, max_length=512)):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        options = {'conversation_id': canonical_id(conversation_id)}
        if before is not None:
            options['before'] = before
        return scoped_capabilities(office_invoke('office_get', user, org_id, scoped_id, **options), member_role(user, token, org_id), org_id, scoped_id)

    @app.get('/api/agents/{agent_id}/office/conversations/{conversation_id}/runs/{run_id}/live')
    async def office_live(agent_id: str, conversation_id: str, run_id: str, request: Request,
                          organization_id: Optional[str] = None):
        user, _token, org_id, scoped_id = await run_in_threadpool(agent_context, request, organization_id, agent_id)
        target = {'conversation_id': canonical_id(conversation_id), 'run_id': canonical_id(run_id)}

        def look():
            return office_invoke('office_live', user, org_id, scoped_id, **target)

        first = await run_in_threadpool(look)

        async def frames():
            # Access is checked again on each new request, so one never lasts long.
            frame, sent, until, quiet = first, None, time.monotonic() + LIVE_SECONDS, 0
            while True:
                line = live_change(sent, frame)
                quiet = 0 if line else quiet + 1
                if line or quiet % 10 == 0:
                    yield json.dumps(line, ensure_ascii=False, separators=(',', ':')) + '\n'
                sent = frame
                if frame.get('ended') or time.monotonic() >= until:
                    return
                # The office answers one request at a time: a long silent step is asked about less often.
                await asyncio.sleep(LIVE_PAUSE_SECONDS if quiet < 10 else LIVE_CALM_SECONDS)
                try:
                    frame = await run_in_threadpool(look)
                except (BrokerError, HTTPException):
                    return

        return StreamingResponse(frames(), media_type='application/x-ndjson', headers={'X-Accel-Buffering': 'no'})

    def turn_default(user, token, org_id, scoped_id, profile):
        # Read the saved native configuration, not the catalog or a client hint.
        # Older root-only brokers cannot attest an explicit profile.
        if not isinstance(profile, str) or not AGENT_PROFILE_ID.fullmatch(profile):
            return None
        try:
            data = provider_invoke('snapshot', user, token, org_id, scoped_id, profile_id=profile)
        except (BrokerError, HTTPException):
            return None
        connection = data.get('connection')
        if (data.get('enabled') is not True or data.get('profile_id') != profile or
                not isinstance(connection, dict) or connection.get('status') not in
                ('configured', 'authenticated', 'credential_validated') or
                connection.get('credential_scope') != 'own' or connection.get('inheritance_status') == 'pending'):
            return None
        pair = public_model_pair(connection.get('provider'), connection.get('model'))
        if pair:
            return dict(pair, organization_id=org_id, agent_id=scoped_id, actor_id=user['id'], profile_id=profile)

    async def office_write(name, agent_id, request, organization_id, **kwargs):
        user, token, org_id, scoped_id = await run_in_threadpool(agent_context, request, organization_id, agent_id, True)
        try:
            body = await request.json()
            if not isinstance(body, dict):
                raise ValueError('body')
        except (ValueError, TypeError):
            raise failure(400, 'invalid_change', 'Confira os dados da conversa.') from None
        if name in ('office_create', 'office_message'):
            conversation = body
            if name == 'office_message':
                try:
                    snapshot = await run_in_threadpool(office_invoke, 'office_get', user, org_id, scoped_id,
                                                       conversation_id=kwargs['conversation_id'])
                    conversation = next((row for row in snapshot.get('conversations', []) if row.get('id') == kwargs['conversation_id']), {})
                except (BrokerError, HTTPException):
                    if 'model' in body or 'effort' in body:
                        raise
                    conversation = {}  # Office still enforces ownership and admission.
            profiles, kind = conversation.get('profile_ids'), conversation.get('kind')
            single_chat = kind == 'chat' and isinstance(profiles, list) and len(profiles) == 1
            if 'model' in body:
                model = body['model']
                if model is not None and (not isinstance(model, str) or not MODEL.fullmatch(model)):
                    raise failure(400, 'invalid_change', 'Escolha um modelo disponível para este perfil.')
                if not single_chat:
                    raise failure(400, 'invalid_change', 'O modelo individual exige uma conversa com um agente.')
                kwargs['model_context'] = None
                if model is not None:
                    catalog = await run_in_threadpool(provider_invoke, 'models', user, token, org_id, scoped_id,
                                                      profile_id=profiles[0])
                    provider = catalog.get('connection', {}).get('provider')
                    if provider not in ('openai-codex', 'openai', 'openrouter') or not any(
                            row.get('id') == model for row in catalog.get('models', [])):
                        raise failure(400, 'model_unavailable', 'Este modelo não está disponível na conexão deste perfil.')
                    kwargs['model_context'] = {'model': model, 'provider': provider}
            if 'effort' in body and (not single_chat or body['effort'] is not None and body['effort'] not in EFFORTS):
                raise failure(400, 'invalid_change', 'Escolha um nível de esforço da lista.')
            role = await run_in_threadpool(member_role, user, token, org_id)
            members, directory_available = [], True
            if role in ('owner', 'operator'):
                try:
                    members = await run_in_threadpool(gateway.work_members, user, token, org_id)
                except HTTPException as exc:
                    if exc.status_code < 500:
                        raise
                    # Chat delivery does not depend on directory availability. Human targets
                    # remain unauthorized until a later turn verifies them successfully.
                    directory_available = False
            # Keep the private socket request bounded; never pretend a partial directory is complete.
            selected = []
            budget = max(0, min(6000, 14000 - len(json.dumps(body, ensure_ascii=True).encode())))
            for member in sorted(members, key=lambda member: member['id'] != user['id']):
                entry = {'id': member['id'], 'name': member['name']}
                size = len(json.dumps(entry, ensure_ascii=True).encode())
                if len(selected) >= 50 or size > budget:
                    break
                selected.append(entry)
                budget -= size
            kwargs['chat_work_context'] = {'role': role, 'members': selected, 'members_complete': directory_available and len(selected) == len(members)}
            if (single_chat and conversation.get('purpose') in (None, 'panel_assistant') and body.get('model') is None
                    and ('model' in body or not conversation.get('model_override'))):
                default = await run_in_threadpool(turn_default, user, token, org_id, scoped_id, profiles[0])
                if default:
                    # Optional evidence must not push a valid message over the broker's line limit.
                    wire = dict(operation=name, organization_id=org_id, agent_id=scoped_id, actor_id=user['id'],
                                body=body, default_context=default, **kwargs)
                    if len(json.dumps(wire, separators=(',', ':'), ensure_ascii=True)) + 1 <= 16384:
                        kwargs['default_context'] = default
        data = await run_in_threadpool(office_invoke, name, user, org_id, scoped_id, body=body, **kwargs)
        role = await run_in_threadpool(member_role, user, token, org_id)
        return scoped_capabilities(data, role, org_id, scoped_id)

    @app.post('/api/agents/{agent_id}/office/attachments')
    async def office_media_begin(agent_id: str, request: Request, organization_id: Optional[str] = None):
        return await office_write('office_media_begin', agent_id, request, organization_id)

    @app.post('/api/agents/{agent_id}/office/attachments/{attachment_id}/discard')
    async def office_media_discard(agent_id: str, attachment_id: str, request: Request,
                                 organization_id: Optional[str] = None):
        return await office_write('office_media_discard', agent_id, request, organization_id,
                                  attachment_id=canonical_id(attachment_id))

    @app.post('/api/agents/{agent_id}/office/attachments/{attachment_id}/content')
    async def office_media_upload(agent_id: str, attachment_id: str, request: Request,
                                organization_id: Optional[str] = None):
        user, token, org_id, scoped_id = await run_in_threadpool(agent_context, request, organization_id, agent_id, True)
        attachment_id = canonical_id(attachment_id)
        info = await run_in_threadpool(office_invoke, 'office_media_info', user, org_id, scoped_id,
                                      attachment_id=attachment_id)
        expected = info.get('attachment', {}).get('size')
        if type(expected) is not int or not 0 < expected <= MAX_OFFICE_UPLOAD:
            raise failure(503, 'media_unavailable', 'Não foi possível conferir este arquivo.')
        if int(request.headers.get('content-length', '0')) != expected:
            raise failure(400, 'media_size_mismatch', 'O tamanho do arquivo mudou. Selecione o arquivo novamente.')
        offset, received = 0, 0
        pending = bytearray()
        async for chunk in request.stream():
            received += len(chunk)
            if received > expected:
                raise failure(413, 'media_too_large', 'O arquivo ultrapassou o tamanho informado.')
            pending.extend(chunk)
            while len(pending) >= MEDIA_CHUNK_SIZE:
                data = bytes(pending[:MEDIA_CHUNK_SIZE])
                del pending[:MEDIA_CHUNK_SIZE]
                await run_in_threadpool(office_invoke, 'office_media_chunk', user, org_id, scoped_id,
                                       attachment_id=attachment_id,
                                       body={'offset': offset, 'data_base64': base64.b64encode(data).decode('ascii')})
                offset += len(data)
        if received != expected:
            raise failure(400, 'media_size_mismatch', 'O envio ficou incompleto. Tente novamente.')
        if pending:
            await run_in_threadpool(office_invoke, 'office_media_chunk', user, org_id, scoped_id,
                                   attachment_id=attachment_id,
                                   body={'offset': offset, 'data_base64': base64.b64encode(pending).decode('ascii')})
        # Re-check membership before making the finished file usable in a conversation.
        await run_in_threadpool(gateway.require_operator, user, token, org_id)
        return await run_in_threadpool(office_invoke, 'office_media_complete', user, org_id, scoped_id,
                                      attachment_id=attachment_id, body={})

    @app.get('/api/agents/{agent_id}/office/attachments/{attachment_id}/content')
    def office_media_download(agent_id: str, attachment_id: str, request: Request,
                              organization_id: Optional[str] = None):
        user, _token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        return media_stream('office_media_download', user, org_id, scoped_id, canonical_id(attachment_id))

    def media_stream(operation, user, org_id, scoped_id, attachment_id, work_id=None, inline=False, page_id=None, **options):
        if work_id:
            options['work_id'] = work_id
        if page_id is not None:
            options['page_id'] = page_id
        first = office_invoke(operation, user, org_id, scoped_id, attachment_id=attachment_id, offset=0, **options)
        attachment = first.get('attachment', {})
        size, name, mime = attachment.get('size'), attachment.get('name'), attachment.get('mime_type')
        if (type(size) is not int or not 0 < size <= MAX_OFFICE_UPLOAD or
                not isinstance(name, str) or not 1 <= len(name) <= 255 or
                not isinstance(mime, str) or not re.fullmatch(r'[a-zA-Z0-9.+-]+/[a-zA-Z0-9.+-]+', mime)):
            raise failure(503, 'media_unavailable', 'Não foi possível conferir este arquivo.')

        def decode(part, offset):
            try:
                data = base64.b64decode(part['data_base64'], validate=True)
                if part.get('offset') != offset or not 0 < len(data) <= MEDIA_CHUNK_SIZE or offset + len(data) > size:
                    raise ValueError('Invalid chunk')
                if bool(part.get('eof')) != (offset + len(data) == size):
                    raise ValueError('Invalid boundary')
                return data
            except (KeyError, ValueError, TypeError):
                raise failure(503, 'media_unavailable', 'O download foi interrompido. Tente novamente.') from None

        initial = decode(first, 0)

        def content():
            yield initial
            offset = len(initial)
            while offset < size:
                part = office_invoke(operation, user, org_id, scoped_id,
                                     attachment_id=attachment_id, offset=offset, **options)
                data = decode(part, offset)
                yield data
                offset += len(data)

        disposition = 'inline' if inline and mime in ('image/png', 'image/jpeg', 'image/webp', 'image/gif', 'application/pdf') else 'attachment'
        return StreamingResponse(content(), media_type=mime, headers={
            'Content-Length': str(size), 'Cache-Control': 'private, no-store',
            'Content-Disposition': disposition + "; filename=\"arquivo\"; filename*=UTF-8''" + quote(name, safe=''),
            'X-Content-Type-Options': 'nosniff', 'Content-Security-Policy': "default-src 'none'; sandbox",
        })

    @app.post('/api/agents/{agent_id}/office/conversations')
    async def office_create(agent_id: str, request: Request, organization_id: Optional[str] = None):
        return await office_write('office_create', agent_id, request, organization_id)

    @app.post('/api/agents/{agent_id}/office/conversations/{conversation_id}/messages')
    async def office_message(agent_id: str, conversation_id: str, request: Request, organization_id: Optional[str] = None):
        return await office_write('office_message', agent_id, request, organization_id, conversation_id=conversation_id)

    @app.post('/api/agents/{agent_id}/office/conversations/{conversation_id}/review')
    async def office_review(agent_id: str, conversation_id: str, request: Request, organization_id: Optional[str] = None):
        return await office_write('office_review', agent_id, request, organization_id, conversation_id=conversation_id)

    @app.post('/api/agents/{agent_id}/office/conversations/{conversation_id}/close')
    async def office_close(agent_id: str, conversation_id: str, request: Request, organization_id: Optional[str] = None):
        return await office_write('office_close', agent_id, request, organization_id, conversation_id=conversation_id)

    @app.post('/api/agents/{agent_id}/office/conversations/{conversation_id}/archive')
    async def office_archive(agent_id: str, conversation_id: str, request: Request, organization_id: Optional[str] = None):
        return await office_write('office_archive', agent_id, request, organization_id, conversation_id=conversation_id)

    @app.post('/api/agents/{agent_id}/office/conversations/{conversation_id}/delete')
    async def office_delete(agent_id: str, conversation_id: str, request: Request, organization_id: Optional[str] = None):
        return await office_write('office_delete', agent_id, request, organization_id, conversation_id=conversation_id)

    @app.post('/api/agents/{agent_id}/office/runs/{run_id}/recheck')
    async def office_recheck(agent_id: str, run_id: str, request: Request, organization_id: Optional[str] = None):
        return await office_write('office_recheck', agent_id, request, organization_id, run_id=run_id)

    @app.post('/api/agents/{agent_id}/office/runs/{run_id}/stop')
    async def office_stop(agent_id: str, run_id: str, request: Request, organization_id: Optional[str] = None):
        return await office_write('office_stop', agent_id, request, organization_id, run_id=run_id)

    @app.post('/api/agents/{agent_id}/office/runs/{run_id}/steer')
    async def office_steer(agent_id: str, run_id: str, request: Request, organization_id: Optional[str] = None):
        return await office_write('office_steer', agent_id, request, organization_id, run_id=run_id)

    @app.post('/api/agents/{agent_id}/office/runs/{run_id}/approval')
    async def office_approval(agent_id: str, run_id: str, request: Request, organization_id: Optional[str] = None):
        return await office_write('office_approval', agent_id, request, organization_id, run_id=run_id)

    from backend.office_channel_routes import register_channel_routes
    register_channel_routes(app, agent_context=agent_context, member_role=member_role, scoped_capabilities=scoped_capabilities,
                            office_invoke=office_invoke, work_members=lambda *who: gateway.work_members(*who), agent_directory=mention_agent_directory, media_stream=media_stream)

    @app.get('/api/agents/{agent_id}/memory')
    def memory(agent_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        return scoped_capabilities(invoke('memory', org_id, scoped_id, **({'profile_id': profile_id} if profile_id is not None else {})), member_role(user, token, org_id), org_id, scoped_id)

    @app.patch('/api/agents/{agent_id}/routines/{job_id}')
    async def mutate_routine(agent_id: str, job_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        user, token, org_id, scoped_id = await run_in_threadpool(agent_context, request, organization_id, agent_id, True)
        try:
            body = validate_change(await request.json())
            if not JOB_ID.fullmatch(job_id):
                raise ValueError('id')
        except (ValueError, TypeError, AttributeError):
            raise failure(400, 'invalid_change', 'Confira os dados da alteração. Altere ativação e agendamento separadamente.') from None
        data = await run_in_threadpool(invoke, 'mutate', org_id, scoped_id, job_id=job_id, actor_id=user['id'], change=body, **({'profile_id': profile_id} if profile_id is not None else {}))
        role = await run_in_threadpool(member_role, user, token, org_id)
        return scoped_capabilities(data, role, org_id, scoped_id)

    @app.patch('/api/agents/{agent_id}/memory/{node_id:path}')
    async def mutate_memory(agent_id: str, node_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        user, token, org_id, scoped_id = await run_in_threadpool(agent_context, request, organization_id, agent_id, True)
        try:
            body = await request.json()
            from uuid import UUID
            if (not isinstance(body, dict) or set(body) != {'text', 'revision', 'idempotency_key'} or
                    not isinstance(body['text'], str) or not 1 <= len(body['text']) <= 12000 or
                    not isinstance(body['revision'], str) or not NODE_ID.fullmatch(body['revision']) or body['revision'] != node_id or
                    str(UUID(body['idempotency_key'])) != body['idempotency_key']):
                raise ValueError('body')
        except (ValueError, TypeError, AttributeError):
            raise failure(400, 'invalid_change', 'Confira o texto da memória antes de salvar.') from None
        data = await run_in_threadpool(invoke, 'memory_mutate', org_id, scoped_id, node_id=node_id, actor_id=user['id'], change=body, **({'profile_id': profile_id} if profile_id is not None else {}))
        role = await run_in_threadpool(member_role, user, token, org_id)
        return scoped_capabilities(data, role, org_id, scoped_id)

    from backend.agent_admin_routes import register_agent_admin_routes, require_process_scope
    register_agent_admin_routes(app, agent_context=agent_context, member_role=member_role,
                                scoped_capabilities=scoped_capabilities, invoke=invoke)

    from backend.organization_settings import register_organization_routes
    register_organization_routes(app, identity, gateway)
    from backend.organization_people import register_people_routes
    register_people_routes(app, identity, gateway)

    from backend.tenant_integrations import register_integrations_routes
    register_integrations_routes(app, agent_context=agent_context, member_role=member_role, bindings=bindings)

    @app.get('/integrations/oauth/callback')
    def integration_oauth_landing(request: Request):
        # The browser retains its URL; remove the one-use code from access-log scope.
        request.scope['query_string'] = b''
        # A landing page cannot exchange a code. Completion still requires the caller's JWT,
        # same-origin POST, one-use state/PKCE and the exact configuration revision.
        from fastapi.responses import HTMLResponse
        return HTMLResponse('''<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Retorno da autorização · Doers</title></head><body><main><h1>Autorização da integração</h1><p data-callback-status>Conferindo retorno…</p><button type="button" data-copy-return hidden>Copiar retorno</button></main><script type="module" src="/integration-oauth-callback.js"></script></body></html>''',
            headers={'Cache-Control':'no-store','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff',
                     'Content-Security-Policy':"default-src 'none'; script-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"})
    from backend.whatsapp_access_routes import register_whatsapp_access_routes
    register_whatsapp_access_routes(app, agent_context=agent_context, member_role=member_role, bindings=bindings)

    from backend.assistant_directory import register_assistant_connections
    register_assistant_connections(app, settings, identity, gateway, invoke, bindings)

    @app.api_route('/api/{path:path}', methods=['GET', 'HEAD'])
    def unknown_api(path: str):
        return JSONResponse({'detail': {'code': 'not_found', 'message': 'Recurso não disponível nesta conexão.'}}, status_code=404)

    app.mount('/', StaticFiles(directory=Path(__file__).resolve().parents[1] / 'dist', html=True), name='panel')
    return app


app = create_app()
