"""Agent operations over the organization's current task and chat providers."""
from dataclasses import dataclass, fields
import hashlib
import json
import re
from uuid import UUID

from backend.integration_protocols import IntegrationProtocolError, _validate_schema
from backend.tool_providers.base import (
    Comment, Message, Page, PROVIDERS, ProviderConflict, ProviderContext, ProviderNotConnected,
    ProviderPermissionDenied, ProviderUnavailable, Task, TaskDraft, ToolPreference,
)
from backend.tool_providers.registry import connection_state

MAX_ARGUMENTS = 12 * 1024
MAX_RESULT = 256 * 1024
PROFILE = re.compile(r'[a-z0-9][a-z0-9_-]{0,63}')
WRITE_ROLES = ('owner', 'operator')
READ_ROLES = (*WRITE_ROLES, 'viewer')


class InvalidOperation(ValueError):
    pass


@dataclass(frozen=True)
class Operation:
    kind: str
    method: str
    description: str
    parameters: dict
    result: type
    mutation: bool
    roles: tuple | None = None


def _object(properties, required=(), **bounds):
    return {'type': 'object', 'properties': properties, 'required': list(required),
            'additionalProperties': False, **bounds}


def _string(maximum, *, nullable=False):
    return {'type': ['string', 'null'] if nullable else 'string', 'minLength': 1, 'maxLength': maximum}


def _operation(kind, method, description, parameters, *, required=(), result=Page, mutation=False):
    if mutation:
        parameters = {**parameters, 'idempotency_key': {
            **_string(36), 'minLength': 36, 'description': 'UUID da operação. Reutilize a mesma chave em uma tentativa idêntica.',
        }}
        required = (*required, 'idempotency_key')
    return Operation(kind, method, description, _object(parameters, required), result, mutation)


REF = _string(256)
CURSOR = {'cursor': _string(1024, nullable=True), 'limit': {'type': 'integer', 'minimum': 1, 'maximum': 100}}
DRAFT = {'title': _string(300), 'project_id': _string(256, nullable=True),
         'description': {'type': ['string', 'null'], 'maxLength': 8000},
         'assignee_id': {**_string(256, nullable=True), 'description': 'Identificador do responsável no destino. '
                         'Ao criar, a omissão usa o responsável padrão, se configurado.'},
         'status': {**_string(160, nullable=True), 'description': 'Situação do destino ou situação Doers mapeada.'},
         'due_at': _string(64, nullable=True)}
MENTIONS = {'type': 'array', 'items': REF, 'maxItems': 50}
TEXT = _string(8000)
REVISION = {'anyOf': [_string(256), {'type': 'integer', 'minimum': 0}],
            'description': 'Revisão recebida ao consultar a tarefa.'}

OPERATIONS = {
    'doers_tasks_list_projects': _operation(
        'tasks', 'list_projects', 'Lista os projetos disponíveis na ferramenta de tarefas da organização.', CURSOR),
    'doers_tasks_list_tasks': _operation(
        'tasks', 'list_tasks', 'Lista e filtra as tarefas da organização.',
        {**CURSOR, 'project_id': DRAFT['project_id'], 'query': _string(500, nullable=True),
         'filters': {'type': ['object', 'null'], 'maxProperties': 32}}),
    'doers_tasks_get_task': _operation(
        'tasks', 'get_task', 'Consulta uma tarefa e sua revisão atual.', {'task_id': REF},
        required=('task_id',), result=Task),
    'doers_tasks_create_task': _operation(
        'tasks', 'create_task', 'Cria uma tarefa na ferramenta escolhida pela organização.',
        {'draft': _object(DRAFT, ('title',))}, required=('draft',), result=Task, mutation=True),
    'doers_tasks_update_task': _operation(
        'tasks', 'update_task', 'Atualiza uma tarefa quando a revisão informada ainda está vigente.',
        {'task_id': REF, 'patch': _object(DRAFT, minProperties=1), 'expected_revision': REVISION},
        required=('task_id', 'patch', 'expected_revision'), result=Task, mutation=True),
    'doers_tasks_comment_task': _operation(
        'tasks', 'comment_task', 'Publica um comentário em uma tarefa.',
        {'task_id': REF, 'text': TEXT, 'mentions': MENTIONS},
        required=('task_id', 'text'), result=Comment, mutation=True),
    'doers_chat_list_channels': _operation(
        'communication', 'list_channels', 'Lista canais autorizados para este agente.', CURSOR),
    'doers_chat_read_messages': _operation(
        'communication', 'read_messages', 'Lê mensagens de um canal ou da conversa em uma thread.',
        {**CURSOR, 'channel_id': REF, 'thread_id': _string(256, nullable=True)}, required=('channel_id',)),
    'doers_chat_post_message': _operation(
        'communication', 'post_message', 'Publica a mensagem solicitada em um canal ou thread autorizados.',
        {'channel_id': REF, 'text': TEXT, 'thread_id': _string(256, nullable=True), 'mentions': MENTIONS},
        required=('channel_id', 'text'), result=Message, mutation=True),
    'doers_chat_react': _operation(
        'communication', 'react', 'Adiciona uma reação à mensagem selecionada.',
        {'channel_id': REF, 'message_id': REF, 'emoji': _string(100)},
        required=('channel_id', 'message_id', 'emoji'), result=type(None), mutation=True),
    'doers_chat_search_messages': _operation(
        'communication', 'search_messages', 'Busca mensagens entre os canais autorizados.',
        {**CURSOR, 'query': _string(500)}, required=('query',)),
}

# Identity is resolved from the active Office run, never supplied by the model.
ONBOARDING_PARAMETERS = {
    'kind': {'type': 'string', 'enum': list(PROVIDERS)},
    'provider': {'type': 'string', 'enum': sorted({p for providers in PROVIDERS.values() for p in providers})},
    'expected_updated_at': _string(40, nullable=True),
}


def _onboarding(method, description, parameters, required=(), *, mutation=False, owner=True):
    spec = _operation('onboarding', method, description, parameters, required=required,
                      result=dict, mutation=mutation)
    return Operation(spec.kind, spec.method, spec.description, spec.parameters, spec.result,
                     spec.mutation, ('owner',) if owner else READ_ROLES)


OPERATIONS.update({
    'doers_onboarding_preferences': _onboarding(
        'preferences', 'Consulta as ferramentas escolhidas e a revisão da organização.', {}, owner=False),
    'doers_onboarding_select': _onboarding(
        'select', 'Altera a ferramenta da organização a pedido do titular. Exige a revisão consultada.',
        ONBOARDING_PARAMETERS, tuple(ONBOARDING_PARAMETERS), mutation=True),
    'doers_onboarding_discover': _onboarding(
        'discover', 'Consulta destinos, campos, situações e responsáveis autorizados no perfil desta conversa.',
        {k: v for k, v in ONBOARDING_PARAMETERS.items() if k != 'expected_updated_at'} | {
            'scope': {'type': 'object', 'maxProperties': 8,
                      'description': 'Em Notion e ClickUp, destination_id consulta campos ou situações. '
                                     'Junte resource="assignees" para consultar pessoas.'},
            'cursor': _string(36, nullable=True)},
        ('kind', 'provider')),
    'doers_onboarding_status': _onboarding(
        'status', 'Consulta o estado atual da verificação no perfil desta conversa.',
        {'kind': ONBOARDING_PARAMETERS['kind']}, ('kind',)),
    'doers_onboarding_verify': _onboarding(
        'verify', 'Verifica o destino selecionado com uma gravação de teste solicitada pelo titular. '
                  'Reutilize a chave em caso de confirmação incerta.',
        ONBOARDING_PARAMETERS | {'config': {'type': 'object', 'maxProperties': 8,
            'description': 'Destino do catálogo. Para Notion e ClickUp, assignee_id e status_map são opcionais. '
                           'Mapeie todo, in_progress, waiting, completed ou cancelled para os nomes do destino. '
                           'O teste usa assignee_id e a situação mapeada em todo, quando informados.'},
            'selection_token': _string(36), 'confirm_write': {'type': 'boolean', 'enum': [True]}},
        (*ONBOARDING_PARAMETERS, 'config', 'selection_token', 'confirm_write'), mutation=True),
})

OUTCOMES = {
    InvalidOperation: 'invalid_arguments',
    ProviderNotConnected: 'not_connected',
    ProviderPermissionDenied: 'permission_denied',
    ProviderConflict: 'conflict',
    ProviderUnavailable: 'unavailable',
}


def _uuid(value):
    return isinstance(value, str) and str(UUID(value)) == value


def _check_identity(ctx):
    try:
        if (isinstance(ctx, ProviderContext) and all(_uuid(value) for value in
                (ctx.organization_id, ctx.agent_id, ctx.actor_id))
                and isinstance(ctx.profile_id, str) and PROFILE.fullmatch(ctx.profile_id)):
            return
    except ValueError:
        pass
    raise ProviderPermissionDenied('O contexto autenticado do agente está incompleto.')


def _arguments(spec, data):
    try:
        if not isinstance(data, dict):
            raise ValueError('object required')
        encoded = json.dumps(data, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()
        if len(encoded) > MAX_ARGUMENTS:
            raise ValueError('arguments too large')
        values = json.loads(encoded)
        _validate_schema(spec.parameters, values)
        if spec.mutation and not _uuid(values['idempotency_key']):
            raise ValueError('UUID required')
        return values
    except (IntegrationProtocolError, ValueError, TypeError, RecursionError):
        raise InvalidOperation('Confira os parâmetros da ferramenta.') from None


def _project(value):
    if isinstance(value, (Task, Comment, Message, Page)):
        return {field.name: _project(getattr(value, field.name)) for field in fields(value)
                if field.name != 'raw_ref'}
    if isinstance(value, dict):
        return {key: _project(item) for key, item in value.items() if key != 'raw_ref'}
    if isinstance(value, list):
        return [_project(item) for item in value]
    return value


class ProviderExecutor:
    def __init__(self, registry, read_preference, journal, *, onboarding=None):
        self.registry = registry
        self.read_preference = read_preference
        self.journal = journal
        self.onboarding = onboarding

    def tool_names(self, ctx):
        _check_identity(ctx)
        if ctx.role not in READ_ROLES:
            raise ProviderPermissionDenied('A conta não tem acesso às ferramentas desta organização.')
        names, choices = [], {}
        for name, spec in OPERATIONS.items():
            if ctx.role not in (spec.roles or (WRITE_ROLES if spec.mutation else READ_ROLES)):
                continue
            if spec.kind == 'onboarding':
                if self.onboarding is not None:
                    names.append(name)
                continue
            if spec.kind not in choices:
                try:
                    choices[spec.kind] = self._preference(ctx, spec.kind)
                except ProviderUnavailable:
                    choices[spec.kind] = None
            preference = choices[spec.kind]
            if preference is not None and self.registry.supports(preference, spec.method):
                names.append(name)
        return names

    def _preference(self, ctx, kind):
        preference = self.read_preference(ctx, kind)
        if (not isinstance(preference, ToolPreference) or preference.kind != kind
                or preference.organization_id != ctx.organization_id or preference.provider not in PROVIDERS[kind]):
            raise ProviderUnavailable('Não foi possível consultar a ferramenta escolhida.')
        return preference

    def execute(self, ctx, name, arguments):
        _check_identity(ctx)
        spec = OPERATIONS.get(name) if isinstance(name, str) else None
        if spec is None:
            raise InvalidOperation('Ferramenta indisponível.')
        provider, outcome = None, 'complete'
        try:
            if ctx.role not in (spec.roles or (WRITE_ROLES if spec.mutation else READ_ROLES)):
                raise ProviderPermissionDenied('A conta não tem permissão para esta operação.')
            values = _arguments(spec, arguments)
            if spec.kind == 'onboarding':
                if self.onboarding is None:
                    raise ProviderUnavailable('A configuração de ferramentas está indisponível.')
                # The SQL CAS and verification broker own mutation receipts. Keeping
                # a second pending receipt here would prevent recovery after a refusal.
                return self._invoke(ctx, spec, getattr(self.onboarding, spec.method), values)
            preference = self._preference(ctx, spec.kind)
            provider = preference.provider
            if connection_state(preference) != 'pending' and not self.registry.supports(preference, spec.method):
                raise ProviderUnavailable('A ferramenta não oferece esta operação.')
            adapter = self.registry.resolve(ctx, preference)
            method = getattr(adapter, spec.method, None)
            if not callable(method):
                raise ProviderUnavailable('A ferramenta não oferece esta operação.')
            if spec.mutation:
                key = values.pop('idempotency_key')
                fingerprint = (name, values, provider, preference.config, preference.connection_ref,
                               preference.updated_at, preference.verified_at)
                digest = hashlib.sha256(json.dumps(fingerprint, sort_keys=True, allow_nan=False).encode()).hexdigest()
                return self.journal.mutate(ctx, preference, name, key, digest,
                                           lambda scoped_key: self._invoke(ctx, spec, method,
                                                                           values | {'idempotency_key': scoped_key}))
            return self._invoke(ctx, spec, method, values)
        except tuple(OUTCOMES) as exc:
            outcome = next(code for kind, code in OUTCOMES.items() if isinstance(exc, kind))
            raise
        except Exception:
            outcome = 'unavailable'
            raise ProviderUnavailable('A ferramenta escolhida está indisponível.') from None
        finally:
            self.journal.record(ctx, name, provider, outcome)

    @staticmethod
    def _invoke(ctx, spec, method, values):
        if 'draft' in values:
            values = values | {'draft': TaskDraft(**values['draft'])}
        value = method(ctx, **values)
        if not isinstance(value, spec.result):
            raise ProviderUnavailable('A ferramenta não confirmou o resultado.')
        response = {'result': _project(value)}
        encoded = json.dumps(response, ensure_ascii=False, allow_nan=False).encode()
        if len(encoded) > MAX_RESULT:
            raise ProviderUnavailable('A ferramenta devolveu um resultado acima do limite.')
        return json.loads(encoded)
