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
from backend.whatsapp_account import verified_number
from backend.whatsapp_native_contacts import MAX_CONTACTS, READ_ONLY_STATES, UNAVAILABLE_STATES, validate_contact_change
from backend.whatsapp_native_groups import MAX_GROUPS, REVISION, group_id, validate_group_change

ERRORS = {
    'broker_unavailable': (503, 'A ativação das permissões está pendente neste ambiente.'),
    'policy_alias_conflict': (409, 'Este nome alternativo já está em uso. Ajuste o nome do grupo.'),
    'policy_revision_conflict': (409, 'As permissões mudaram. Atualize antes de salvar.'),
    'policy_runtime_pending': (409, 'A ativação das permissões está pendente neste ambiente.'),
    'policy_access_denied': (403, 'Você não pode alterar estas permissões.'),
    'invalid_change': (400, 'Confira os dados das permissões.'),
    'idempotency_conflict': (409, 'Esta solicitação já foi usada para outra alteração.'),
    'profile_unavailable': (503, 'O perfil deste agente ainda não foi confirmado.'),
    'profile_unsupported': (409, 'As regras deste perfil ainda não estão disponíveis para consulta.'),
    'policy_native_pending_restart': (409, 'O arquivo de configuração foi atualizado. Falta o Hermes recarregar para confirmar as permissões.'),
    'policy_native_contacts_unsupported': (409, 'A política atual do Hermes impede a alteração deste número pelo painel.'),
    'policy_native_groups_unsupported': (409, 'Este gateway ainda não permite alterar a lista de grupos pelo painel.'),
    'policy_native_unavailable': (503, 'Não foi possível confirmar as regras atuais do Steve. Atualize para consultar novamente.'),
}


def public_native_snapshot(data, scope):
    """Project the applied rules of the exact native gateway."""
    try:
        from backend.tenant_integrations import timestamp, utc_now
        if (not isinstance(data, dict) or data.get('mode') != 'native' or data.get('source_state') != 'confirmed' or
                any(data.get(key) != value for key, value in zip(('organization_id', 'agent_id', 'profile_id'), scope))):
            raise ValueError()
        observed = timestamp(data['observed_at'])
        if not -5 <= (utc_now() - observed).total_seconds() <= 120:
            raise ValueError()
        caps, native = data['capabilities'], data['native']
        if any(caps.get(key) is not False for key in ('managed', 'can_edit', 'hot_reload')):
            raise ValueError()
        result = {}
        for key, options in {
            'dm_access': ('all', 'allowlist', 'pairing', 'blocked', 'unknown'),
            'groups_access': ('all', 'allowlist', 'blocked', 'unknown'),
            'group_trigger': ('mention_reply_command', 'all', 'unknown'),
            'observe_unmentioned': ('enabled', 'disabled', 'unverified', 'unknown'),
            'reaction': ('all_addressed', 'selected_groups', 'disabled', 'unknown'),
            'tools_access': ('agent_tools', 'none', 'unknown'),
        }.items():
            value = native[key]
            if not isinstance(value, str) or value not in options:
                raise ValueError()
            result[key] = value
        for key in ('allowed_contacts', 'allowed_groups', 'reaction_groups'):
            value = native[key]
            if value is not None and (type(value) is not int or not 0 <= value <= 10000):
                raise ValueError()
            result[key] = value
        if native['owner_messages'] is not None and type(native['owner_messages']) is not bool:
            raise ValueError()
        if native['per_sender_roles'] is not False:
            raise ValueError()
        names = native['toolset_names']
        if not isinstance(names, list) or len(names) > 50 or not all(isinstance(x, str) and re.fullmatch(r'[A-Za-z0-9_.:-]{1,80}', x) for x in names):
            raise ValueError()
        result.update(owner_messages=native['owner_messages'], per_sender_roles=False, toolset_names=names)
        snapshot = dict(zip(('organization_id', 'agent_id', 'profile_id'), scope), mode='native',
            source_state='confirmed', native=result, observed_at=observed.isoformat(),
            capabilities=dict(managed=False, can_edit=False, hot_reload=False))
        if 'group_rules' in data:
            rules = data['group_rules']
            revision, ids = rules['revision'], rules['group_ids']
            if (not isinstance(revision, str) or not REVISION.fullmatch(revision) or not isinstance(ids, list) or
                    len(ids) > MAX_GROUPS or not all(group_id(value) for value in ids) or len(set(ids)) != len(ids) or
                    (len(ids) != result['allowed_groups'] if result['groups_access'] == 'allowlist'
                     else ids or result['groups_access'] not in ('all', 'blocked'))):
                raise ValueError()
            snapshot['group_rules'] = dict(revision=revision, group_ids=ids)
        if 'contact_rules' in data:
            rules = data['contact_rules']
            state = rules['state']
            if state in UNAVAILABLE_STATES:
                snapshot['contact_rules'] = dict(state=state)
            elif state == 'editable' or state in READ_ONLY_STATES:
                revision, numbers = rules['revision'], rules['phone_numbers']
                if (result['dm_access'] != 'allowlist' or not isinstance(numbers, list) or
                        len(numbers) != result['allowed_contacts'] or len(numbers) > MAX_CONTACTS or
                        not all(verified_number(value) for value in numbers) or len(set(numbers)) != len(numbers) or
                        (not isinstance(revision, str) or not REVISION.fullmatch(revision)
                         if state == 'editable' else revision is not None)):
                    raise ValueError()
                snapshot['contact_rules'] = dict(state=state, revision=revision, phone_numbers=numbers)
            else:
                raise ValueError()
        return snapshot
    except (ValueError, TypeError, KeyError, AttributeError, OverflowError):
        raise BrokerError('policy_native_unavailable', 503) from None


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
                          'voice_notes': boolean(caps.get('voice_notes', False)),
                          'public_voice_notes': boolean(caps.get('public_voice_notes', False)),
                          'supported_actions': string_list(caps['supported_actions'])},
            observed_at=text(data['observed_at'], 64, False))
        return result
    except (ValueError, TypeError, KeyError, AttributeError):
        raise BrokerError('policy_response_invalid', 503) from None


def register_whatsapp_access_routes(app, *, agent_context, member_role, bindings):
    def invoke(request, organization_id, agent_id, profile_id, body=None, *, native_change=None):
        context = agent_context(request, organization_id, agent_id)
        user, token, org, agent = context[:4]
        if member_role(user, token, org) != 'owner':
            raise failure(403, 'owner_required', 'Somente o titular pode gerenciar acessos do WhatsApp.')
        if not isinstance(profile_id, str) or not PROFILE.fullmatch(profile_id):
            raise failure(400, 'profile_required', 'Escolha o perfil do agente.')
        if body is not None:
            agent_context(request, organization_id, agent_id, mutate=True)
        client = bindings.whatsapp_access_client(org, agent) if bindings is not None and hasattr(bindings, 'whatsapp_access_client') else None
        if native_change and client is not None:
            code = f'policy_native_{native_change}s_unsupported'
            raise failure(409, code, ERRORS[code][1])
        native = client is None and (body is None or native_change)
        if native:
            client = bindings.integration_configuration_client(org, agent) if bindings is not None and hasattr(bindings, 'integration_configuration_client') else None
        if client is None:
            raise failure(503, 'policy_runtime_pending', 'A ativação das permissões está pendente neste ambiente.')
        kwargs = {'profile_id': profile_id, 'actor_id': user['id']}
        if body is not None:
            kwargs['body'] = body
        try:
            if native_change:
                result = client.request(f'whatsapp_native_{native_change}_change', org, agent, **kwargs)
                scope = dict(organization_id=org, agent_id=agent, profile_id=profile_id)
                if (not isinstance(result, dict) or any(result.get(key) != value for key, value in scope.items()) or
                        result.get('state') not in ('applied', 'pending_restart')):
                    raise BrokerError('policy_native_unavailable', 503)
                return dict(scope, state=result['state'])
            operation = 'whatsapp_native_policy' if native else 'whatsapp_access_save' if body is not None else 'whatsapp_access_get'
            result = client.request(operation, org, agent, **kwargs)
            return (public_native_snapshot if native else public_snapshot)(result, (org, agent, profile_id))
        except BrokerError as exc:
            status, message = ERRORS.get(exc.code, (503, 'Não foi possível consultar as permissões. Tente novamente.'))
            raise failure(status, exc.code if exc.code in ERRORS else 'policy_unavailable', message) from None

    def response(result, status=200):
        return JSONResponse(result, status_code=status, headers={'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer', 'X-Content-Type-Options': 'nosniff'})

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

    async def change_native_access(request, organization_id, agent_id, profile_id, kind, validate):
        browser_boundary(request, mutate=True)
        try:
            if len(await request.body()) > 1024:
                raise ValueError()
            body = validate(await request.json())
        except (ValueError, TypeError, BrokerError):
            raise failure(400, 'invalid_change', ERRORS['invalid_change'][1]) from None
        result = await run_in_threadpool(invoke, request, organization_id, agent_id, profile_id, body, native_change=kind)
        return response(result, 202 if result['state'] == 'pending_restart' else 200)

    @app.post('/api/agents/{agent_id}/whatsapp/access')
    async def change_native_group(agent_id: str, request: Request, organization_id: Optional[str] = None,
                                  profile_id: Optional[str] = None):
        return await change_native_access(request, organization_id, agent_id, profile_id, 'group', validate_group_change)

    @app.post('/api/agents/{agent_id}/whatsapp/access/contacts')
    async def change_native_contact(agent_id: str, request: Request, organization_id: Optional[str] = None,
                                    profile_id: Optional[str] = None):
        return await change_native_access(request, organization_id, agent_id, profile_id, 'contact', validate_contact_change)
