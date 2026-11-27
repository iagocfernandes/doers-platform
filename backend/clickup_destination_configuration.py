"""Owner-managed ClickUp task destination over the private Composio broker."""
import json
import re
from uuid import UUID

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from backend import clickup_office as clickup
from backend import integration_capabilities as access
from backend.operations import BrokerError
from backend.platform import failure


SNAPSHOT = 'clickup_destination_configuration'
LISTS = 'clickup_destination_lists'
VALIDATE = 'clickup_destination_validate'
SAVE = 'clickup_destination_save'
REVOKE = 'clickup_destination_revoke'
OPERATIONS = frozenset((SNAPSHOT, LISTS, VALIDATE, SAVE, REVOKE))
MUTATIONS = frozenset((SAVE, REVOKE))
MAX_BODY = 1024
ORIGINS = frozenset(('binding', 'owner', 'revoked', 'none'))
DESTINATION_STATES = frozenset(('unselected', 'selected', 'revoked', 'account_changed', 'account_unavailable'))
LIST_ID = re.compile(r'[0-9]{1,24}\Z')


def uuid(value):
    if not isinstance(value, str) or str(UUID(value)) != value:
        raise ValueError('Invalid identifier')
    return value


def mutation_body(value, *, revoke=False):
    expected = {'expected_revision', 'idempotency_key'} | (set() if revoke else {'list_id'})
    if (not isinstance(value, dict) or set(value) != expected or
            type(value.get('expected_revision')) is not int or
            not 0 <= value['expected_revision'] < 2147483647):
        raise ValueError('Invalid destination change')
    result = dict(value, idempotency_key=uuid(value['idempotency_key']))
    if not revoke and (not isinstance(value['list_id'], str) or not LIST_ID.fullmatch(value['list_id'])):
        raise ValueError('Invalid destination change')
    return result


def query_text(value):
    if not isinstance(value, str) or len(value) > 200 or any(ord(char) < 32 for char in value):
        raise ValueError('Invalid destination query')
    return ' '.join(value.split())


def public_snapshot(data, scope, role, *, lists=False):
    """Rebuild the browser contract without provider or credential extras."""
    try:
        if (not isinstance(data, dict) or any(data.get(key) != item for key, item in zip(
                ('organization_id', 'agent_id', 'profile_id'), scope)) or
                data.get('integration_id') != 'clickup'):
            raise ValueError
        account = data['account']
        state, ref = account['state'], account.get('ref')
        if (state not in access.ACCOUNT_STATES or
                ref is not None and (not isinstance(ref, str) or not access.ACCOUNT_REF.fullmatch(ref) or
                                     state != 'connected')):
            raise ValueError
        result = dict(zip(('organization_id', 'agent_id', 'profile_id'), scope), integration_id='clickup',
                      account={'state': state, 'ref': ref}, available=data.get('available') is True,
                      read_only=role != 'owner')
        if lists:
            if role != 'owner':
                raise BrokerError('integration_access_denied', 403)
            rows = data['lists']
            if (not isinstance(rows, list) or len(rows) > clickup.MAX_DISCOVERED_LISTS or
                    type(data['truncated']) is not bool):
                raise ValueError
            result.update(lists=[clickup.checked_configured_list(row) for row in rows],
                          truncated=data['truncated'])
            return result
        revision, origin, destination, destination_state = (
            data['revision'], data['origin'], data.get('destination'), data['state'])
        if (type(revision) is not int or not 0 <= revision < 2147483647 or origin not in ORIGINS or
                destination_state not in DESTINATION_STATES or
                destination_state == 'selected' and destination is None or
                destination_state == 'revoked' and (origin != 'revoked' or destination is not None) or
                origin == 'owner' and destination is None or origin == 'none' and destination is not None or
                origin == 'binding' and destination is None and destination_state not in
                    ('unselected', 'account_unavailable')):
            raise ValueError
        projected = clickup.checked_configured_list(destination) if destination is not None else None
        if projected is not None and projected['origin'] != origin:
            raise ValueError
        operation_names = data['operations']
        if (not isinstance(operation_names, list) or len(operation_names) > 2 or
                any(name not in (clickup.CREATE, clickup.UPDATE) for name in operation_names) or
                len(set(operation_names)) != len(operation_names)):
            raise ValueError
        result.update(destination=projected if role == 'owner' else None, revision=revision,
                      origin=origin, state=destination_state,
                      operations=[access.action_summary(name) for name in operation_names]
                                 if role == 'owner' else [])
        return result
    except (BrokerError, KeyError, TypeError, ValueError, AttributeError):
        raise BrokerError('integration_response_invalid', 503) from None


def register_routes(app, *, agent_context, member_role, bindings):
    from backend.tenant_integrations import PROFILE, browser_boundary

    def invoke(operation, request, organization_id, agent_id, profile_id, *, query='', body=None):
        changing = operation in MUTATIONS
        context = agent_context(request, organization_id, agent_id, mutate=False)
        user, token, org, agent = context[:4]
        role = context[4] if len(context) == 5 else member_role(user, token, org)
        if not isinstance(profile_id, str) or not PROFILE.fullmatch(profile_id):
            raise failure(400, 'profile_required', 'Escolha o perfil do agente para configurar o destino.')
        if changing and role != 'owner':
            raise failure(403, 'owner_required', 'Somente o proprietário pode alterar o destino do agente.')
        if operation == LISTS and role != 'owner':
            raise failure(403, 'owner_required', 'Somente o proprietário pode consultar listas do ClickUp.')
        if changing:
            agent_context(request, org, agent, mutate=True)
        scope = (org, agent, profile_id)
        client = (bindings.integration_configuration_client(org, agent)
                  if bindings is not None and hasattr(bindings, 'integration_configuration_client') else None)
        if client is None:
            client = (bindings.integration_client(org, agent)
                      if bindings is not None and hasattr(bindings, 'integration_client') else None)
        if client is None:
            if changing:
                raise failure(503, 'integration_unavailable', 'O serviço de integrações está indisponível.')
            empty = dict(zip(('organization_id', 'agent_id', 'profile_id'), scope), integration_id='clickup',
                         account={'state': 'not_configured', 'ref': None}, available=False)
            empty.update(lists=[], truncated=False) if operation == LISTS else empty.update(
                destination=None, revision=0, origin='none', state='unselected', operations=[])
            return public_snapshot(empty, scope, role, lists=operation == LISTS)
        kwargs = {'profile_id': profile_id, 'actor_id': user['id']}
        if operation == LISTS:
            kwargs['query'] = query
        if body is not None:
            kwargs.update(expected_revision=body['expected_revision'], idempotency_key=body['idempotency_key'])
            if operation == SAVE:
                kwargs['list_id'] = body['list_id']
        try:
            if operation == SAVE:
                candidate = client.request(VALIDATE, org, agent, profile_id=profile_id,
                    actor_id=user['id'], list_id=body['list_id'],
                    expected_revision=body['expected_revision'], idempotency_key=body['idempotency_key'])
                checked = agent_context(request, org, agent, mutate=True)
                checked_role = checked[4] if len(checked) == 5 else member_role(checked[0], checked[1], org)
                if checked[0].get('id') != user.get('id') or checked_role != 'owner':
                    raise failure(403, 'owner_required', 'Somente o proprietário pode alterar o destino do agente.')
                kwargs['validation_id'] = uuid(candidate['validation_id'])
            data = client.request(operation, org, agent, **kwargs)
            if changing:
                checked = agent_context(request, org, agent, mutate=True)
                checked_role = checked[4] if len(checked) == 5 else member_role(checked[0], checked[1], org)
                if checked[0].get('id') != user.get('id') or checked_role != 'owner':
                    raise failure(403, 'owner_required', 'Somente o proprietário pode alterar o destino do agente.')
            return public_snapshot(data, scope, role, lists=operation == LISTS)
        except BrokerError as exc:
            messages = {
                'integration_not_connected': 'Conecte uma conta ClickUp neste perfil.',
                'integration_access_denied': 'A conta ou o proprietário autorizado mudou.',
                'integration_authorization_required': 'Autorize novamente a conta ClickUp.',
                'revision_conflict': 'O destino mudou. Atualize antes de salvar.',
                'idempotency_conflict': 'Esta solicitação já foi usada para outra alteração.',
                'clickup_destination_not_found': 'A lista não está mais disponível nesta conta ClickUp.',
            }
            status = exc.status if exc.status in (400, 403, 404, 409, 429, 503, 504) else 503
            raise failure(status, exc.code,
                          messages.get(exc.code, 'Não foi possível confirmar o destino do ClickUp.')) from None

    def response(value):
        return JSONResponse(value, headers={'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer',
                                            'X-Content-Type-Options': 'nosniff'})

    @app.get('/api/agents/{agent_id}/integrations/clickup/destination')
    async def destination_get(agent_id: str, request: Request, organization_id: str = None,
                              profile_id: str = None):
        browser_boundary(request)
        return response(await run_in_threadpool(invoke, SNAPSHOT, request, organization_id, agent_id, profile_id))

    @app.get('/api/agents/{agent_id}/integrations/clickup/destination/lists')
    async def destination_lists(agent_id: str, request: Request, organization_id: str = None,
                                profile_id: str = None, query: str = ''):
        browser_boundary(request)
        try:
            query = query_text(query)
        except ValueError:
            raise failure(400, 'invalid_change', 'Confira a busca de listas do ClickUp.') from None
        return response(await run_in_threadpool(invoke, LISTS, request, organization_id, agent_id,
                                                profile_id, query=query))

    async def mutate(operation, agent_id, request, organization_id, profile_id):
        browser_boundary(request, mutate=True)
        raw = await request.body()
        if len(raw) > MAX_BODY:
            raise failure(413, 'invalid_change', 'A solicitação excedeu o limite permitido.')
        try:
            body = mutation_body(json.loads(raw), revoke=operation == REVOKE)
        except (ValueError, TypeError, KeyError, AttributeError, json.JSONDecodeError):
            raise failure(400, 'invalid_change', 'Confira os dados do destino.') from None
        return response(await run_in_threadpool(invoke, operation, request, organization_id,
                                                agent_id, profile_id, body=body))

    @app.post('/api/agents/{agent_id}/integrations/clickup/destination')
    async def destination_save(agent_id: str, request: Request, organization_id: str = None,
                               profile_id: str = None):
        return await mutate(SAVE, agent_id, request, organization_id, profile_id)

    @app.post('/api/agents/{agent_id}/integrations/clickup/destination/revoke')
    async def destination_revoke(agent_id: str, request: Request, organization_id: str = None,
                                 profile_id: str = None):
        return await mutate(REVOKE, agent_id, request, organization_id, profile_id)
