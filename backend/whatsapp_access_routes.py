"""Owner-only WhatsApp access projection through the scoped private broker."""
import re
from typing import Optional
from uuid import UUID

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from backend.operations import BrokerError
from backend.platform import failure
from backend.tenant_integrations import PROFILE, browser_boundary

ERRORS = {
    'broker_unavailable': (503, 'A ativação das permissões está pendente neste ambiente.'),
    'policy_alias_conflict': (409, 'Este nome alternativo já está em uso. Ajuste o nome do grupo.'),
    'policy_revision_conflict': (409, 'As permissões mudaram. Atualize antes de salvar.'),
    'policy_runtime_pending': (409, 'A ativação das permissões está pendente neste ambiente.'),
    'policy_access_denied': (403, 'Você não pode alterar estas permissões.'),
    'invalid_change': (400, 'Confira os dados das permissões.'),
    'idempotency_conflict': (409, 'Esta solicitação já foi usada para outra alteração.'),
    'profile_unavailable': (503, 'O perfil deste agente ainda não foi confirmado.'),
}


def public_snapshot(data, scope):
    """Allow only the documented fields at every depth, rejecting malformed responses."""
    try:
        if not isinstance(data, dict) or any(data.get(k) != v for k, v in zip(('organization_id', 'agent_id', 'profile_id'), scope)):
            raise ValueError()
        def text(value, maxlen=512, empty=True):
            if not isinstance(value, str) or len(value) > maxlen or (not empty and not value):
                raise ValueError()
            return value
        def boolean(value):
            if type(value) is not bool:
                raise ValueError()
            return value
        def enum(value, options):
            if value not in options:
                raise ValueError()
            return value
        def collection(value, convert):
            if not isinstance(value, list) or len(value) > 10000:
                raise ValueError()
            return [convert(x) for x in value]
        def string_list(value):
            return collection(value, lambda x: text(x, 256, False))
        def person(p):
            return {'person_id': text(p['person_id'], 256, False), 'name': text(p['name']),
                    'role': enum(p['role'], ('visitor', 'member', 'operator', 'admin')),
                    'enabled': boolean(p['enabled']), 'resources': string_list(p['resources']),
                    'can_create_tasks': boolean(p['can_create_tasks']), 'can_update_tasks': boolean(p['can_update_tasks']),
                    'can_send': boolean(p['can_send']), 'destinations': string_list(p['destinations'])}
        def group(g):
            return {'group_id': text(g['group_id'], 256, False), 'alias': text(g['alias']),
                    'enabled': boolean(g['enabled']), 'trigger': enum(g['trigger'], ('mention', 'either', 'both', 'all', 'observe', 'off')),
                    'scope': enum(g['scope'], ('public', 'selected')), 'resources': string_list(g['resources']),
                    **{k: boolean(g[k]) for k in ('react', 'typing', 'observe', 'send')}}
        def catalog(row):
            return {'id': text(row['id'], 256, False), 'name': text(row['name']), 'label': text(row['label'])}
        def resource(row):
            return {'id': text(row['id'], 256, False), 'title': text(row['title'])}
        revision = data['revision']
        if not isinstance(revision, str) or not re.fullmatch(r'[0-9]{1,30}', revision):
            raise ValueError()
        policy, caps = data['policy'], data['capabilities']
        if type(policy['schema_version']) is not int or policy['schema_version'] != 1:
            raise ValueError()
        result = dict(zip(('organization_id', 'agent_id', 'profile_id'), scope))
        result.update(revision=revision, policy={'schema_version': 1, 'enabled': boolean(policy['enabled']),
            'public_chat': boolean(policy['public_chat']), 'people': collection(policy['people'], person),
            'groups': collection(policy['groups'], group)},
            people_catalog=collection(data['people_catalog'], catalog), groups_catalog=collection(data['groups_catalog'], catalog),
            resources_catalog=collection(data['resources_catalog'], resource),
            capabilities={**{k: boolean(caps[k]) for k in ('runtime_ready', 'managed', 'can_edit', 'hot_reload')},
                          'supported_actions': string_list(caps['supported_actions'])},
            observed_at=text(data['observed_at'], 64, False))
        return result
    except (ValueError, TypeError, KeyError, AttributeError):
        raise BrokerError('policy_response_invalid', 503) from None


def register_whatsapp_access_routes(app, *, agent_context, member_role, bindings):
    def invoke(request, organization_id, agent_id, profile_id, body=None):
        context = agent_context(request, organization_id, agent_id)
        user, token, org, agent = context[:4]
        if member_role(user, token, org) != 'owner':
            raise failure(403, 'owner_required', 'Somente o titular pode gerenciar acessos do WhatsApp.')
        if not isinstance(profile_id, str) or not PROFILE.fullmatch(profile_id):
            raise failure(400, 'profile_required', 'Escolha o perfil do agente.')
        if body is not None:
            agent_context(request, organization_id, agent_id, mutate=True)
        client = bindings.whatsapp_access_client(org, agent) if bindings is not None and hasattr(bindings, 'whatsapp_access_client') else None
        if client is None:
            raise failure(503, 'policy_runtime_pending', 'A ativação das permissões está pendente neste ambiente.')
        kwargs = {'profile_id': profile_id, 'actor_id': user['id']}
        if body is not None:
            kwargs['body'] = body
        try:
            result = client.request('whatsapp_access_save' if body is not None else 'whatsapp_access_get', org, agent, **kwargs)
            return public_snapshot(result, (org, agent, profile_id))
        except BrokerError as exc:
            status, message = ERRORS.get(exc.code, (503, 'Não foi possível consultar as permissões. Tente novamente.'))
            raise failure(status, exc.code if exc.code in ERRORS else 'policy_unavailable', message) from None

    def response(result):
        return JSONResponse(result, headers={'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer', 'X-Content-Type-Options': 'nosniff'})

    @app.get('/api/agents/{agent_id}/whatsapp/access')
    async def get_access(agent_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        browser_boundary(request)
        return response(await run_in_threadpool(invoke, request, organization_id, agent_id, profile_id))

    @app.put('/api/agents/{agent_id}/whatsapp/access')
    async def put_access(agent_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        browser_boundary(request, mutate=True)
        try:
            raw = await request.body()
            if len(raw) > 100 * 1024:
                raise ValueError()
            body = await request.json()
            if (not isinstance(body, dict) or set(body) != {'revision', 'idempotency_key', 'policy'} or
                not isinstance(body['revision'], str) or not re.fullmatch(r'[0-9]{1,30}', body['revision']) or
                not isinstance(body['idempotency_key'], str) or str(UUID(body['idempotency_key'])) != body['idempotency_key'] or
                not isinstance(body['policy'], dict)):
                raise ValueError()
        except (ValueError, TypeError, AttributeError):
            raise failure(400, 'invalid_change', 'Confira os dados das permissões.') from None
        return response(await run_in_threadpool(invoke, request, organization_id, agent_id, profile_id, body))
