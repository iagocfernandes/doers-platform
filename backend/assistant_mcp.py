"""Scoped assistant tools over stateless MCP Streamable HTTP and a shared REST API.

OAuth never substitutes for current tenant access. ``resolve_directory`` MUST read
current membership and agents using the grant's subject/org and a bounded server
credential; it returns (role, rows). It must fail closed on revoked membership.
Only the existing bound profile broker can read or change native profile state.
"""
import copy
import json
import sqlite3
import re
from uuid import UUID

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse, Response
from starlette.concurrency import run_in_threadpool

from backend.agent_profiles import (APPEARANCE_COLORS, APPEARANCE_OPTIONS, AVATAR_WARDROBE_FIELDS,
                                    AVATAR_WARDROBE_OUTFITS, PROFILE, appearance, text)
from backend.operations import BrokerError, JOB_ID, validate_change
from backend.platform import bearer_token, canonical_id, failure

PROTOCOLS = ('2025-11-25', '2025-06-18', '2025-03-26')
READ_SCOPE = 'agents:read'
WRITE_SCOPE = 'agents:write'
MAX_BODY = 32768
SOUL_MAX_CHARS = 12_000
PERSONA_SOUL_MAX_CHARS = 32_768
# Escaped JSON can use twelve bytes for one non-BMP Unicode character.
PERSONA_PATCH_MAX_BYTES = 400 * 1024
PERSONA_PROFILE = 'default'
CHANGE_KEYS = {'revision', 'idempotency_key'}
EDIT_FIELDS = {'name', 'role', 'department', 'soul', 'appearance', 'visible'}
REVISION = re.compile(r'[a-f0-9]{64}\Z')
MESSAGES = {
    'not_found': 'Agente não disponível nesta autorização.',
    'insufficient_scope': 'A conexão não autoriza esta operação.',
    'operator_required': 'Personalização exige acesso de operação.',
    'invalid_change': 'Confira os campos, a revisão e a chave de idempotência.',
    'stale_revision': 'O agente mudou. Leia a configuração atual antes de editar.',
    'idempotency_conflict': 'Esta chave já foi usada para outra alteração.',
    'pending_command': 'A alteração anterior precisa de conferência.',
    'owner_required': 'Somente o titular pode gerenciar os acessos de WhatsApp.',
    'profile_unavailable': 'A configuração deste perfil não está disponível no serviço conectado.',
    'avatar_wardrobe_unavailable': 'O guarda-roupa ampliado ainda não está disponível para este perfil.',
    'profiles_not_configured': 'A personalização deste agente ainda não está habilitada.',
    'broker_unavailable': 'O serviço privado deste agente está indisponível.',
    'controls_not_connected': 'O serviço de operações deste agente não está conectado.',
    'routine_unavailable': 'As rotinas deste perfil não estão disponíveis no serviço conectado.',
    'policy_runtime_pending': 'A política gerenciada de WhatsApp não está habilitada neste agente.',
    'policy_revision_conflict': 'As permissões mudaram. Leia a política atual antes de editar.',
}


def denied(status=404, code='not_found'):
    return failure(status, code, MESSAGES.get(code, 'Não foi possível concluir a operação.'))


def profile_id(value):
    if not isinstance(value, str) or not PROFILE.fullmatch(value):
        raise denied()
    return value


def persona_soul_patch_shape(body):
    return isinstance(body, dict) and set(body) == CHANGE_KEYS | {'soul'} and isinstance(body['soul'], str)


def persona_profile_rows(data):
    rows = data.get('profiles') if isinstance(data, dict) else None
    if (not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict) or
            rows[0].get('id') != PERSONA_PROFILE):
        raise denied(503, 'profile_unavailable')
    return rows


def validate_patch(body, *, persona_only=False):
    if not isinstance(body, dict) or set(body) - (EDIT_FIELDS | CHANGE_KEYS):
        raise denied(400, 'invalid_change')
    if persona_only and set(body) not in (CHANGE_KEYS | {'soul'}, CHANGE_KEYS | {'appearance'}):
        raise denied(400, 'invalid_change')
    if not set(body) & EDIT_FIELDS or not isinstance(body.get('revision'), str) or not REVISION.fullmatch(body['revision']):
        raise denied(400, 'invalid_change')
    try:
        if str(UUID(body['idempotency_key'])) != body['idempotency_key']:
            raise ValueError()
        for key, maximum in (('name', 120), ('role', 180), ('department', 120),
                             ('soul', PERSONA_SOUL_MAX_CHARS if persona_only else SOUL_MAX_CHARS)):
            if key in body:
                text(body[key], maximum, empty=key != 'name', multiline=key == 'soul')
        if persona_only and 'soul' in body:
            body['soul'].encode('utf-8')
        if 'appearance' in body:
            appearance(body['appearance'])
        if 'visible' in body and type(body['visible']) is not bool:
            raise ValueError()
    except (KeyError, TypeError, ValueError, AttributeError, BrokerError):
        raise denied(400, 'invalid_change') from None
    # Preserve the original payload: the private broker owns normalization and the
    # idempotency digest. Do not add SOUL or replace unmentioned fields.
    return body


class AssistantOperations:
    def __init__(self, *, resolve_directory, invoke, whatsapp_invoke=None, whatsapp_enabled=None, persona_only_bindings=()):
        self.resolve_directory = resolve_directory
        self.invoke = invoke
        self.whatsapp_invoke = whatsapp_invoke
        self.whatsapp_enabled = whatsapp_enabled
        self.persona_only_bindings = frozenset(persona_only_bindings)

    def context(self, grant):
        org = canonical_id(grant.get('organization_id'))
        canonical_id(grant.get('user_id'))
        role, rows = self.resolve_directory(grant)
        if role not in ('owner', 'operator', 'viewer') or not isinstance(rows, list):
            raise denied()
        if 'profiles' not in grant or not isinstance(grant.get('scopes'), list):
            raise denied()
        allowed = grant['profiles']
        selected = None
        if allowed is not None:
            if not isinstance(allowed, list) or not allowed:
                raise denied()
            selected = set()
            for entry in allowed:
                if not isinstance(entry, dict) or set(entry) != {'agent_id', 'profile_id'}:
                    raise denied()
                selected.add((canonical_id(entry['agent_id']), profile_id(entry['profile_id'])))
        persona_only_agents = {parent for organization, parent in self.persona_only_bindings if organization == org}
        agents = {}
        for row in rows:
            if not isinstance(row, dict) or row.get('organization_id') != org or row.get('status') != 'active':
                continue
            parent = canonical_id(row.get('id'))
            if persona_only_agents and parent not in persona_only_agents:
                continue
            if selected is None or any(item[0] == parent for item in selected):
                agents[parent] = row
        whatsapp_agents = {parent for parent in agents if parent not in persona_only_agents and self.whatsapp_invoke is not None and
                           self.whatsapp_enabled is not None and self.whatsapp_enabled(org, parent) is True}
        return {'grant': grant, 'organization_id': org, 'role': role, 'agents': agents,
                'selected': selected, 'whatsapp_agents': whatsapp_agents, 'persona_only_agents': persona_only_agents}

    def require_scope(self, context, write=False):
        scopes = context['grant'].get('scopes', [])
        if (WRITE_SCOPE if write else READ_SCOPE) not in scopes:
            raise denied(403, 'insufficient_scope')
        if write and context['role'] not in ('owner', 'operator'):
            raise denied(403, 'operator_required')

    def allowed(self, context, parent, pid):
        return (parent in context['agents'] and (parent not in context['persona_only_agents'] or pid == PERSONA_PROFILE) and
                (context['selected'] is None or (parent, pid) in context['selected']))

    def accepts_long_patch(self, context, parent, pid):
        return (isinstance(parent, str) and parent in context['persona_only_agents'] and
                context['role'] in ('owner', 'operator') and WRITE_SCOPE in context['grant']['scopes'] and
                self.allowed(context, parent, pid))

    def roster(self, context, parent):
        if parent not in context['agents']:
            raise denied()
        data = self.invoke('profiles_list', context['organization_id'], parent)
        return self.profile_rows(context, parent, data)

    def profile_rows(self, context, parent, data):
        profiles = data.get('profiles') if isinstance(data, dict) else None
        if parent in context['persona_only_agents']:
            profiles = persona_profile_rows(data)
        if not isinstance(profiles, list) or len(profiles) > 32:
            raise denied(503, 'profile_unavailable')
        capabilities = data.get('capabilities')
        avatar_styles = isinstance(capabilities, dict) and capabilities.get('avatar_styles') is True
        avatar_wardrobe = isinstance(capabilities, dict) and capabilities.get('avatar_wardrobe') is True
        result, seen = [], set()
        for row in profiles:
            if not isinstance(row, dict):
                raise denied(503, 'profile_unavailable')
            pid = profile_id(row.get('id'))
            if pid in seen:
                raise denied(503, 'profile_unavailable')
            seen.add(pid)
            if self.allowed(context, parent, pid):
                row_capabilities = row.get('capabilities')
                wardrobe_available = (avatar_wardrobe and isinstance(row_capabilities, dict) and
                                      row_capabilities.get('avatar_wardrobe') is True)
                result.append(row | {'avatar_styles_available': avatar_styles,
                                     'avatar_wardrobe_available': wardrobe_available})
        return result

    def public(self, context, parent, row, *, configuration=False):
        # Construct from known fields: never forward config, homes, runtime keys,
        # integration catalogs, broker diagnostics or arbitrary nested objects.
        pid = profile_id(row.get('id'))
        if not self.allowed(context, parent, pid):
            raise denied()
        result = {'organization_id': context['organization_id'], 'agent_id': parent, 'profile_id': pid}
        try:
            for key, maximum in (('name', 120), ('role', 180), ('department', 120)):
                result[key] = text(row.get(key, ''), maximum, empty=True)
            result['visible'] = row.get('visible') is True
            result['available'] = row.get('available') is True
            result['avatar_wardrobe_available'] = row.get('avatar_wardrobe_available') is True
            result['whatsapp_available'] = context['role'] == 'owner' and parent in context['whatsapp_agents']
            result['can_customize'] = (context['role'] in ('owner', 'operator') and
                                      WRITE_SCOPE in context['grant'].get('scopes', []) and result['available'])
            if configuration:
                if not isinstance(row.get('revision'), str) or not REVISION.fullmatch(row['revision']):
                    raise ValueError()
                result['revision'] = row['revision']
                maximum = PERSONA_SOUL_MAX_CHARS if parent in context['persona_only_agents'] else SOUL_MAX_CHARS
                result['soul'] = text(row.get('soul', ''), maximum, empty=True, multiline=True)
                result['appearance'] = appearance(row.get('appearance', {}))
                result['avatar_styles_available'] = row.get('avatar_styles_available') is True
                result['applies_to'] = 'future_sessions'
        except (ValueError, TypeError, BrokerError):
            raise denied(503, 'profile_unavailable') from None
        return result

    def list_agents(self, context):
        self.require_scope(context)
        result, unavailable = [], []
        for parent in sorted(context['agents']):
            try:
                rows = self.roster(context, parent)
            except (HTTPException, BrokerError) as exc:
                status = getattr(exc, 'status_code', getattr(exc, 'status', 503))
                if status < 500:
                    raise
                unavailable.append({'agent_id': parent, 'available': False, 'reason': 'profiles_unavailable'})
                continue
            for row in rows:
                result.append(self.public(context, parent, row))
        return {'organization_id': context['organization_id'], 'agents': result, 'unavailable_agents': unavailable,
                'message': None if result else 'Nenhum agente habilitado está disponível para esta conexão.'}


    def read_agent(self, context, agent_id, profile):
        self.require_scope(context)
        parent, pid = canonical_id(agent_id), profile_id(profile)
        if not self.allowed(context, parent, pid):
            raise denied()
        row = next((p for p in self.roster(context, parent) if p['id'] == pid), None)
        if row is None:
            raise denied()
        return self.public(context, parent, row, configuration=True)

    def customize_agent(self, context, agent_id, profile, body):
        self.require_scope(context, write=True)
        parent, pid = canonical_id(agent_id), profile_id(profile)
        if not self.allowed(context, parent, pid):
            raise denied()
        validate_patch(body, persona_only=parent in context['persona_only_agents'])
        # Re-resolve the private roster; a deleted profile never falls back to root.
        current = next((row for row in self.roster(context, parent) if row['id'] == pid), None)
        if current is None:
            raise denied()
        avatar = body.get('appearance', {})
        if not current['avatar_wardrobe_available'] and (any(key in avatar for key in AVATAR_WARDROBE_FIELDS) or
                                                         avatar.get('outfit') in AVATAR_WARDROBE_OUTFITS):
            raise denied(409, 'avatar_wardrobe_unavailable')
        result = self.invoke('profiles_patch', context['organization_id'], parent,
                             profile_id=pid, body=body, actor_id=context['grant']['user_id'])
        # ControlBroker returns the complete manager.list() roster after a patch,
        # including idempotent replay. Select the exact target after validating all
        # row IDs; never return the roster or a neighboring/default profile.
        rows = self.profile_rows(context, parent, result)
        target = next((row for row in rows if row['id'] == pid), None)
        if target is None:
            raise denied(503, 'profile_unavailable')
        return self.public(context, parent, target, configuration=True)


    def routine_scope(self, context, agent_id, profile, *, write=False):
        self.require_scope(context, write=write)
        parent, pid = canonical_id(agent_id), profile_id(profile)
        if (parent in context['persona_only_agents'] or not self.allowed(context, parent, pid) or
                not any(p['id'] == pid for p in self.roster(context, parent))):
            raise denied()
        return parent, pid

    def public_routines(self, context, parent, pid, data):
        rows = data.get('routines') if isinstance(data, dict) else None
        if not isinstance(rows, list) or len(rows) > 10000:
            raise denied(503, 'routine_unavailable')
        result = []
        writable = context['role'] in ('owner', 'operator') and WRITE_SCOPE in context['grant']['scopes']
        try:
            for row in rows:
                if not isinstance(row, dict) or not isinstance(row.get('id'), str) or not JOB_ID.fullmatch(row['id']):
                    raise ValueError()
                if type(row.get('enabled')) is not bool or not isinstance(row.get('revision'), str) or not REVISION.fullmatch(row['revision']):
                    raise ValueError()
                schedule = row['schedule']
                entry = {'id': row['id'], 'name': text(row['name'], 1024, empty=True),
                         'enabled': row['enabled'], 'revision': row['revision'],
                         'state': text(row['state'], 40, empty=True),
                         'schedule': {key: (text(schedule[key], maximum, empty=True) if schedule.get(key) is not None else None)
                                      for key, maximum in (('kind', 30), ('expression', 1024), ('timezone', 80), ('display', 2048))},
                         'capabilities': {key: writable and row.get('capabilities', {}).get(key) is True for key in ('toggle', 'edit')}}
                for key in ('next_run_at', 'last_run_at', 'last_status', 'destination_kind'):
                    entry[key] = text(row[key], 100, empty=True) if row.get(key) is not None else None
                result.append(entry)
        except (ValueError, TypeError, KeyError, AttributeError, BrokerError):
            raise denied(503, 'routine_unavailable') from None
        return {'organization_id': context['organization_id'], 'agent_id': parent, 'profile_id': pid, 'routines': result}

    def list_routines(self, context, agent_id, profile):
        parent, pid = self.routine_scope(context, agent_id, profile)
        data = self.invoke('snapshot', context['organization_id'], parent, profile_id=pid)
        return self.public_routines(context, parent, pid, data)

    def update_routine(self, context, agent_id, profile, job_id, changes):
        parent, pid = self.routine_scope(context, agent_id, profile, write=True)
        try:
            if not isinstance(job_id, str) or not JOB_ID.fullmatch(job_id):
                raise ValueError()
            validate_change(changes)
        except (ValueError, TypeError, AttributeError):
            raise denied(400, 'invalid_change') from None
        data = self.invoke('mutate', context['organization_id'], parent, profile_id=pid,
                           job_id=job_id, actor_id=context['grant']['user_id'], change=changes)
        return self.public_routines(context, parent, pid, data)


    def whatsapp_access(self, context, agent_id, profile, body=None):
        self.require_scope(context, write=body is not None)
        if context['role'] != 'owner':
            raise denied(403, 'owner_required')
        parent, pid = canonical_id(agent_id), profile_id(profile)
        if parent in context['persona_only_agents'] or not self.allowed(context, parent, pid):
            raise denied()
        if self.whatsapp_invoke is None or parent not in context['whatsapp_agents']:
            raise denied(503, 'policy_runtime_pending')
        self.routine_scope(context, parent, pid, write=body is not None)
        from backend.whatsapp_access_routes import public_snapshot
        scope = (context['organization_id'], parent, pid)
        options = {'profile_id': pid, 'actor_id': context['grant']['user_id']}
        current = public_snapshot(self.whatsapp_invoke('whatsapp_access_get', *scope[:2], **options), scope)
        # Never adopt, edit, or silently convert a legacy native policy.
        if current['capabilities']['managed'] is not True:
            raise denied(409, 'policy_runtime_pending')
        if body is None:
            return current
        try:
            if (not isinstance(body, dict) or set(body) != {'revision', 'idempotency_key', 'policy'} or
                    not isinstance(body['revision'], str) or not re.fullmatch(r'[1-9][0-9]{0,12}', body['revision']) or
                    str(UUID(body['idempotency_key'])) != body['idempotency_key'] or not isinstance(body['policy'], dict)):
                raise ValueError()
        except (ValueError, TypeError, AttributeError, KeyError):
            raise denied(400, 'invalid_change') from None
        if current['capabilities']['can_edit'] is not True or current['capabilities']['runtime_ready'] is not True:
            raise denied(409, 'policy_runtime_pending')
        result = public_snapshot(self.whatsapp_invoke('whatsapp_access_save', *scope[:2], body=body, **options), scope)
        if result['capabilities']['managed'] is not True:
            raise denied(503, 'policy_runtime_pending')
        return result


def object_schema(properties, required=()):
    return {'type': 'object', 'properties': properties, 'required': list(required), 'additionalProperties': False}


APPEARANCE_SCHEMA = object_schema({
    **{key: {'type': 'string', 'pattern': '^#[a-fA-F0-9]{6}$'} for key in APPEARANCE_COLORS},
    **{key: {'type': 'string', 'enum': list(choices)} for key, choices in APPEARANCE_OPTIONS.items()},
})
APPEARANCE_SCHEMA['description'] = (
    'Leia a aparência atual e preserve os campos que já estiverem configurados. '
    'Consulte avatar_styles_available para usar gênero visual, maquiagem, joias e as demais opções de estilo. '
    'Use sleeves, arm_accessory, bottom, footwear, shoe_color e as roupas streetwear, sport, denim, linen, '
    'turtleneck, blouse e knit somente quando avatar_wardrobe_available estiver ativo. '
    'Os padrões são classic para gender, none para makeup, jewelry e arm_accessory, '
    'original para sleeves, bottom e footwear, e #454744 para shoe_color.'
)
APPEARANCE_SCHEMA['properties']['gender']['description'] = (
    'Escolha classic para o visual masculino original ou feminine para o feminino. '
    'Os valores masculine e neutral são aceitos para compatibilidade com perfis existentes.'
)
TARGET = {'agent_id': {'type': 'string', 'format': 'uuid'}, 'profile_id': {'type': 'string', 'pattern': '^[a-z0-9][a-z0-9_-]{0,63}$'}}
PATCH_PROPERTIES = {
    'revision': {'type': 'string', 'pattern': '^[a-f0-9]{64}$'},
    'idempotency_key': {'type': 'string', 'format': 'uuid'},
    'name': {'type': 'string', 'minLength': 1, 'maxLength': 120},
    'role': {'type': 'string', 'maxLength': 180},
    'department': {'type': 'string', 'maxLength': 120},
    'soul': {'type': 'string', 'maxLength': SOUL_MAX_CHARS},
    'appearance': APPEARANCE_SCHEMA,
    'visible': {'type': 'boolean'},
}


def persona_patch_schema():
    schema = object_schema(
        {'revision': PATCH_PROPERTIES['revision'], 'idempotency_key': PATCH_PROPERTIES['idempotency_key'],
         'soul': {'type': 'string', 'maxLength': PERSONA_SOUL_MAX_CHARS}, 'appearance': APPEARANCE_SCHEMA},
        ('revision', 'idempotency_key'),
    )
    schema['oneOf'] = [{'required': ['soul']}, {'required': ['appearance']}]
    return schema


def tool_catalog():
    """Complete protocol schemas, independent of any user, role or runtime target."""
    read = {'readOnlyHint': True, 'destructiveHint': False, 'idempotentHint': True, 'openWorldHint': False}
    write = dict(read, readOnlyHint=False, destructiveHint=True)
    return [
        {'name': 'doers_list_agents', 'description': 'Lista somente os perfis atuais autorizados da organização.',
         'inputSchema': object_schema({}), 'annotations': read},
        {'name': 'doers_read_agent', 'description': 'Lê nome, função, instruções de persona, aparência e revisão de um perfil autorizado.',
         'inputSchema': object_schema(TARGET, TARGET), 'annotations': read},
        {'name': 'doers_list_routines', 'description': 'Consulta rotinas e revisões somente do perfil autorizado.',
         'inputSchema': object_schema(TARGET, TARGET), 'annotations': read},
        {'name': 'doers_customize_agent',
         'description': 'Personaliza um perfil com revisão e chave UUID de idempotência. Envie somente campos solicitados; SOUL substitui a persona e deve preservar instruções existentes. Efeito em sessões futuras.',
         'inputSchema': object_schema(TARGET | {'changes': object_schema(PATCH_PROPERTIES, ('revision', 'idempotency_key'))}, (*TARGET, 'changes')),
         'annotations': write},
        {'name': 'doers_update_routine',
         'description': 'Altera nome/agendamento OU pausa/retoma rotina existente com revisão e chave UUID de idempotência. Não executa rotina nem modifica comandos.',
         'inputSchema': object_schema(TARGET | {'routine_id': {'type': 'string', 'maxLength': 120},
             'changes': object_schema({'revision': PATCH_PROPERTIES['revision'], 'idempotency_key': PATCH_PROPERTIES['idempotency_key'],
                 'name': {'type': 'string', 'maxLength': 160}, 'enabled': {'type': 'boolean'},
                 'schedule': object_schema({'expression': {'type': 'string', 'maxLength': 100}, 'timezone': {'type': 'string', 'maxLength': 80}}, ('expression', 'timezone'))}, ('revision', 'idempotency_key'))},
             (*TARGET, 'routine_id', 'changes')), 'annotations': write},
        {'name': 'doers_read_whatsapp_access',
         'description': 'Consulta somente a política gerenciada de WhatsApp e handles de grupos, contatos e recursos; exige titular.',
         'inputSchema': object_schema(TARGET, TARGET), 'annotations': read},
        {'name': 'doers_update_whatsapp_access',
         'description': 'Atualiza a política gerenciada completa, com revisão e idempotência. Preserve regras não solicitadas. Use somente handles do catálogo; não envia mensagens nem converte configuração legada.',
         'inputSchema': object_schema(TARGET | {'changes': object_schema({
             'revision': {'type': 'string', 'pattern': '^[1-9][0-9]{0,12}$'},
             'idempotency_key': PATCH_PROPERTIES['idempotency_key'],
             'policy': {'type': 'object', 'description': 'Objeto policy completo retornado por doers_read_whatsapp_access, com as alterações solicitadas.'}},
             ('revision', 'idempotency_key', 'policy'))}, (*TARGET, 'changes')), 'annotations': write},
    ]


def tools_for(context):
    """Project the public schemas onto the current caller's authorized targets."""
    result = []
    scopes = context['grant'].get('scopes', [])
    persona_only_agents = context.get('persona_only_agents')
    for tool in tool_catalog():
        write = tool['annotations']['readOnlyHint'] is False
        if (WRITE_SCOPE if write else READ_SCOPE) not in scopes:
            continue
        if write and context['role'] not in ('owner', 'operator'):
            continue
        if persona_only_agents:
            if tool['name'] not in ('doers_list_agents', 'doers_read_agent', 'doers_customize_agent'):
                continue
            if tool['name'] != 'doers_list_agents':
                tool = copy.deepcopy(tool)
                properties = tool['inputSchema']['properties']
                properties['profile_id']['enum'] = [PERSONA_PROFILE]
                if context['agents']:
                    properties['agent_id']['enum'] = sorted(context['agents'])
                if tool['name'] == 'doers_customize_agent':
                    tool['description'] = 'Atualiza a aparência ou substitui o SOUL do perfil autorizado. Envie um desses campos por alteração, com revisão e chave UUID de idempotência. Preserve o texto completo do SOUL, válido para sessões futuras.'
                    properties['changes'] = persona_patch_schema()
        if tool['name'] in ('doers_read_whatsapp_access', 'doers_update_whatsapp_access'):
            if context['role'] != 'owner' or not context.get('whatsapp_agents'):
                continue
            # Never mutate TARGET or the public catalog used by OpenAPI.
            tool = copy.deepcopy(tool)
            tool['inputSchema']['properties']['agent_id']['enum'] = sorted(context['whatsapp_agents'])
        result.append(tool)
    return result


def register_assistant_mcp_routes(app, *, store, resolve_directory, invoke, whatsapp_invoke=None, whatsapp_enabled=None,
                                  persona_only_bindings=()):
    """Mount outside /api/: bearer OAuth boundary is independent of panel cookies."""
    service = AssistantOperations(resolve_directory=resolve_directory, invoke=invoke, whatsapp_invoke=whatsapp_invoke,
                                  whatsapp_enabled=whatsapp_enabled, persona_only_bindings=persona_only_bindings)

    def boundary(request):
        origin = request.headers.get('origin')
        if origin is not None and origin != store.public_origin:
            raise denied(403, 'origin_rejected')
        try:
            grant = store.validate_access(bearer_token(request.headers.get('authorization')))
        except HTTPException:
            raise
        except ValueError:
            raise denied(401, 'invalid_token') from None
        return service.context(grant)

    def error_response(exc):
        status = getattr(exc, 'status_code', getattr(exc, 'status', 503))
        detail = getattr(exc, 'detail', {})
        code = detail.get('code', 'operation_unavailable') if isinstance(detail, dict) else 'operation_unavailable'
        code = getattr(exc, 'code', code)
        headers = {'Cache-Control': 'no-store'}
        if status == 401:
            headers['WWW-Authenticate'] = 'Bearer resource_metadata="' + store.public_origin + '/.well-known/oauth-protected-resource"'
        elif status == 403 and code == 'insufficient_scope':
            headers['WWW-Authenticate'] = 'Bearer error="insufficient_scope"'
        return JSONResponse({'error': code, 'message': MESSAGES.get(code, 'Não foi possível concluir a operação.')}, status_code=status, headers=headers)

    async def body(request, allow_long_patch=None):
        if request.headers.get('content-type', '').split(';')[0].strip() != 'application/json':
            raise denied(415, 'json_required')
        maximum = PERSONA_PATCH_MAX_BYTES if allow_long_patch else MAX_BODY
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > maximum:
                raise denied(413, 'invalid_change')
            data.extend(chunk)
        try:
            value = json.loads(data)
        except (ValueError, RecursionError):
            raise denied(400, 'invalid_json') from None
        if allow_long_patch and len(data) > MAX_BODY and not allow_long_patch(value):
            raise denied(413, 'invalid_change')
        return value

    def mcp_persona_patch(context, message):
        if (not isinstance(message, dict) or message.get('jsonrpc') != '2.0' or
                type(message.get('id')) not in (str, int) or message.get('method') != 'tools/call'):
            return False
        params = message.get('params')
        if not isinstance(params, dict) or params.get('name') != 'doers_customize_agent':
            return False
        args = params.get('arguments')
        return (isinstance(args, dict) and set(args) == {*TARGET, 'changes'} and
                args['profile_id'] == PERSONA_PROFILE and service.accepts_long_patch(context, args['agent_id'], args['profile_id']) and
                persona_soul_patch_shape(args['changes']))

    def rpc_result(id_, result=None, error=None):
        value = {'jsonrpc': '2.0', 'id': id_}
        value['error' if error else 'result'] = error or result
        return JSONResponse(value, headers={'Cache-Control': 'no-store'})

    async def successful(context, response):
        # Authorization already resolved the current directory. Telemetry failure
        # must not turn an already-applied mutation into an apparent failed write.
        record = getattr(store, 'record_use', None)
        if record is not None:
            try:
                await run_in_threadpool(record, context['grant']['grant_id'])
            except sqlite3.Error:
                pass
        return response

    @app.api_route('/mcp', methods=['GET', 'POST', 'DELETE'])
    async def mcp(request: Request):
        try:
            context = await run_in_threadpool(boundary, request)
            if request.headers.get('mcp-protocol-version', '2025-03-26') not in PROTOCOLS:
                raise denied(400, 'unsupported_protocol')
            if request.method != 'POST':
                return Response(status_code=405, headers={'Allow': 'POST', 'Cache-Control': 'no-store'})
            accept = {item.split(';')[0].strip() for item in request.headers.get('accept', '').split(',')}
            if not {'application/json', 'text/event-stream'} <= accept:
                raise denied(406, 'accept_required')
            allow_long_patch = None
            if any(service.accepts_long_patch(context, parent, PERSONA_PROFILE) for parent in context['persona_only_agents']):
                allow_long_patch = lambda message: mcp_persona_patch(context, message)
            message = await body(request, allow_long_patch)
            if (not isinstance(message, dict) or message.get('jsonrpc') != '2.0' or
                    not isinstance(message.get('method'), str) or
                    ('id' in message and (type(message['id']) not in (str, int))) or
                    not isinstance(message.get('params', {}), dict)):
                return rpc_result(None, error={'code': -32600, 'message': 'Invalid Request'})
            method, params = message['method'], message.get('params', {})
            if 'id' not in message:
                if method.startswith('notifications/'):
                    return Response(status_code=202, headers={'Cache-Control': 'no-store'})
                return Response(status_code=400, headers={'Cache-Control': 'no-store'})
            id_ = message['id']
            if method == 'initialize':
                version = params.get('protocolVersion')
                return await successful(context, rpc_result(id_, {'protocolVersion': version if version in PROTOCOLS else PROTOCOLS[0],
                                        'capabilities': {'tools': {'listChanged': False}},
                                        'serverInfo': {'name': 'doers-agents', 'version': '1.0.0'},
                                        'instructions': 'Use somente os agentes autorizados. Preserve instruções e leia a revisão antes de personalizar.'}))
            if method == 'ping':
                return await successful(context, rpc_result(id_, {}))
            if method == 'tools/list':
                return await successful(context, rpc_result(id_, {'tools': tools_for(context)}))
            if method != 'tools/call':
                return rpc_result(id_, error={'code': -32601, 'message': 'Method not found'})
            name, arguments = params.get('name'), params.get('arguments', {})
            known = {'doers_list_agents', 'doers_read_agent', 'doers_customize_agent', 'doers_list_routines', 'doers_update_routine', 'doers_read_whatsapp_access', 'doers_update_whatsapp_access'}
            if not isinstance(name, str) or name not in known or not isinstance(arguments, dict):
                return rpc_result(id_, error={'code': -32602, 'message': 'Invalid params'})
            required = set() if name == 'doers_list_agents' else set(TARGET)
            if name in ('doers_customize_agent', 'doers_update_routine', 'doers_update_whatsapp_access'):
                required.add('changes')
            if name == 'doers_update_routine':
                required.add('routine_id')
            if set(arguments) != required:
                return rpc_result(id_, error={'code': -32602, 'message': 'Invalid params'})
            try:
                if name == 'doers_list_agents':
                    result = await run_in_threadpool(service.list_agents, context)
                elif name == 'doers_read_agent':
                    result = await run_in_threadpool(service.read_agent, context, arguments['agent_id'], arguments['profile_id'])
                elif name in ('doers_read_whatsapp_access', 'doers_update_whatsapp_access'):
                    result = await run_in_threadpool(service.whatsapp_access, context, arguments['agent_id'], arguments['profile_id'], arguments.get('changes'))
                elif name == 'doers_list_routines':
                    result = await run_in_threadpool(service.list_routines, context, arguments['agent_id'], arguments['profile_id'])
                elif name == 'doers_update_routine':
                    result = await run_in_threadpool(service.update_routine, context, arguments['agent_id'], arguments['profile_id'], arguments['routine_id'], arguments['changes'])
                else:
                    result = await run_in_threadpool(service.customize_agent, context, arguments['agent_id'], arguments['profile_id'], arguments['changes'])
                return await successful(context, rpc_result(id_, {'content': [{'type': 'text', 'text': json.dumps(result, ensure_ascii=False)}], 'structuredContent': result, 'isError': False}))
            except (HTTPException, BrokerError) as exc:
                response = error_response(exc)
                return rpc_result(id_, {'content': [{'type': 'text', 'text': response.body.decode()}], 'isError': True})
        except (HTTPException, BrokerError) as exc:
            return error_response(exc)

    @app.get('/assistant/v1/agents')
    async def list_agents(request: Request):
        try:
            context = await run_in_threadpool(boundary, request)
            data = await run_in_threadpool(service.list_agents, context)
            return await successful(context, JSONResponse(data, headers={'Cache-Control': 'no-store'}))
        except (HTTPException, BrokerError) as exc:
            return error_response(exc)

    @app.api_route('/assistant/v1/agents/{agent_id}/profiles/{profile}', methods=['GET', 'PATCH'])
    async def agent_configuration(agent_id: str, profile: str, request: Request):
        try:
            context = await run_in_threadpool(boundary, request)
            if request.method == 'PATCH':
                allow_long_patch = persona_soul_patch_shape if service.accepts_long_patch(context, agent_id, profile) else None
                data = await run_in_threadpool(service.customize_agent, context, agent_id, profile,
                                               await body(request, allow_long_patch))
            else:
                data = await run_in_threadpool(service.read_agent, context, agent_id, profile)
            return await successful(context, JSONResponse(data, headers={'Cache-Control': 'no-store'}))
        except (HTTPException, BrokerError) as exc:
            return error_response(exc)

    @app.get('/assistant/v1/agents/{agent_id}/profiles/{profile}/routines')
    async def routines(agent_id: str, profile: str, request: Request):
        try:
            context = await run_in_threadpool(boundary, request)
            data = await run_in_threadpool(service.list_routines, context, agent_id, profile)
            return await successful(context, JSONResponse(data, headers={'Cache-Control': 'no-store'}))
        except (HTTPException, BrokerError) as exc:
            return error_response(exc)

    @app.patch('/assistant/v1/agents/{agent_id}/profiles/{profile}/routines/{routine_id}')
    async def routine_change(agent_id: str, profile: str, routine_id: str, request: Request):
        try:
            context = await run_in_threadpool(boundary, request)
            data = await run_in_threadpool(service.update_routine, context, agent_id, profile, routine_id, await body(request))
            return await successful(context, JSONResponse(data, headers={'Cache-Control': 'no-store'}))
        except (HTTPException, BrokerError) as exc:
            return error_response(exc)

    @app.api_route('/assistant/v1/agents/{agent_id}/profiles/{profile}/whatsapp/access', methods=['GET', 'PUT'])
    async def whatsapp_access(agent_id: str, profile: str, request: Request):
        try:
            context = await run_in_threadpool(boundary, request)
            changes = await body(request) if request.method == 'PUT' else None
            data = await run_in_threadpool(service.whatsapp_access, context, agent_id, profile, changes)
            return await successful(context, JSONResponse(data, headers={'Cache-Control': 'no-store'}))
        except (HTTPException, BrokerError) as exc:
            return error_response(exc)

    return service
