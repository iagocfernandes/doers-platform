"""Expose hosted actions only within the matching authenticated Office turn."""
from functools import cache, partial
import json
import os
from pathlib import Path
import sqlite3
from uuid import uuid4

from backend import integration_capabilities as access
from backend import clickup_office as clickup
from backend import notion_office as notion
from backend.gmail_send import CONFIRMATION_DESCRIPTION, SEND_TOOL, confirmation_text
from backend.office_calendar_tool import OFFICE_SESSION, add_calendar_toolset
from backend.operations import BrokerError, OperationClient


TOOLSET_PREFIX = 'doers_connected_read_'
WRITE_TOOLSET_PREFIX = 'doers_connected_write_'
CAPABILITY_TOOL = 'doers_integration_capabilities'
CAPABILITY_PARAMETERS = {
    'type': 'object', 'additionalProperties': False,
    'properties': {'integration_id': {'type': 'string', 'pattern': '^[a-z0-9_][a-z0-9_-]{0,63}$',
                                      'description': 'Opcional. Informe o identificador para verificar só uma integração.'}},
}
UNAVAILABLE = 'Esta ação não está disponível nesta conversa. Confira a conexão em Integrações.'


def descriptors():
    return {
        **{name: (action.toolkit, action.label, action.description, action.parameters)
           for name, action in access.ACTIONS.items()},
        CAPABILITY_TOOL: (None, 'Consultar acesso à integração',
                          'Sem argumentos, descobre as ações efetivas deste turno, mesmo sem conhecer o serviço. '
                          'Com integration_id, verifica a conta e as ações daquele serviço.',
                          CAPABILITY_PARAMETERS),
    }


class OfficeConnectedTools:
    def __init__(self, database, resolve_client):
        self.database = Path(database).resolve().as_uri() + '?mode=ro'
        self.resolve_client = resolve_client

    def _context(self, session_id, profile_id):
        if not isinstance(session_id, str) or not OFFICE_SESSION.fullmatch(session_id):
            raise BrokerError('not_found', 404)
        db = sqlite3.connect(self.database, uri=True, timeout=0.5)
        try:
            rows = db.execute("""
                SELECT c.organization, c.agent, c.actor, r.profile, c.purpose, r.id FROM office_runs AS r
                JOIN office_conversations AS c ON c.id = r.conversation
                WHERE r.native_session = ? AND r.attempts > 0 AND r.status IN ('queued','running','waiting_for_approval')
                  AND c.kind = 'chat' AND r.phase = 'participant' AND (c.purpose IS NULL OR c.purpose = 'panel_assistant')
                LIMIT 2
            """, (session_id,)).fetchall()
        finally:
            db.close()
        if len(rows) != 1 or profile_id is not None and rows[0][3] != profile_id:
            raise BrokerError('not_found', 404)
        org, agent, actor, profile, purpose, run_id = rows[0]
        context = access.PANEL_ASSISTANT if purpose == 'panel_assistant' else access.OFFICE_CHAT
        return org, agent, actor, profile, context, run_id

    def request(self, operation, organization_id, agent_id, *, session_id, profile_id=None, **kwargs):
        fields = {
            'integration_read_tools': set(),
            'integration_read_execute': {'tool_name', 'arguments'},
            access.TOOLS_OPERATION: set(),
            access.CAPABILITY_OPERATION: {'integration_id'},
            access.PREPARE_OPERATION: {'tool_name', 'arguments'},
            access.WRITE_OPERATION: {'tool_name', 'arguments', 'account_ref', 'sender', 'request_id'},
        }
        discover = operation == access.CAPABILITY_OPERATION and not kwargs
        if discover:
            fields[access.CAPABILITY_OPERATION] = set()
        writes = operation in (access.PREPARE_OPERATION, access.WRITE_OPERATION)
        executes = operation == 'integration_read_execute' or writes
        if (organization_id is not None or agent_id is not None or operation not in fields or
                set(kwargs) != fields[operation]):
            raise BrokerError('invalid_change', 400)
        if (writes or operation == access.CAPABILITY_OPERATION) and profile_id is None:
            raise BrokerError('invalid_change', 400)
        if executes and (not isinstance(kwargs['tool_name'], str) or not isinstance(kwargs['arguments'], dict)):
            raise BrokerError('invalid_change', 400)
        if operation == 'integration_read_execute' and kwargs['tool_name'] not in access.READ_ACTIONS:
            raise BrokerError('invalid_change', 400)
        if writes and kwargs['tool_name'] not in access.WRITE_ACTIONS:
            raise BrokerError('invalid_change', 400)
        organization, agent, actor, profile, context, run_id = self._context(session_id, profile_id)
        if writes and not access.context_allows(kwargs['tool_name'], context):
            raise BrokerError('integration_context_unsupported', 403)
        if (operation == 'integration_read_execute' and profile_id is None
                and (context == access.PANEL_ASSISTANT or profile != 'default')):
            raise BrokerError('not_found', 404)
        if discover:
            operation = access.TOOLS_OPERATION
        if context == access.PANEL_ASSISTANT:
            # Bind the context obtained from the Office run even for a legacy tool call.
            operation = {'integration_read_tools': access.TOOLS_OPERATION,
                         'integration_read_execute': access.READ_OPERATION}.get(operation, operation)
        if operation in access.OPERATIONS:
            kwargs['context'] = context
            if operation == access.WRITE_OPERATION:
                from backend.tenant_integration_broker import canonical_uuid
                request_id = canonical_uuid(kwargs.pop('request_id'))
                kwargs.update(approval_run_id=run_id, idempotency_key=request_id)
        broker = self.resolve_client(organization, agent)
        try:
            if broker is None:
                raise BrokerError('integration_unavailable', 503)
            result = broker.request(operation, organization, agent, actor_id=actor, profile_id=profile, **kwargs)
        except BrokerError as exc:
            if operation != access.TOOLS_OPERATION:
                raise
            if exc.code in ('broker_unavailable', 'integration_unavailable', 'integration_upstream_unavailable'):
                result = {'tools': [], 'coverage': 'unavailable'}
            elif not discover and context != access.PANEL_ASSISTANT and exc.code == 'invalid_change':
                return broker.request('integration_read_tools', organization, agent, actor_id=actor, profile_id=profile)
            else:
                raise
        if operation == access.TOOLS_OPERATION:
            if 'coverage' not in result:
                result = {'tools': [], 'coverage': 'unavailable'}
            inventory = access.turn_inventory(result, context)
            return inventory if discover else dict(result, capability_lookup=True)
        if operation == access.CAPABILITY_OPERATION:
            return access.checked_capability(result, (organization, agent, profile), kwargs['integration_id'], context)
        return result


class OfficeToolClient(OperationClient):
    operation_timeouts = {'integration_read_tools': 3, 'integration_read_execute': 14,
                          access.TOOLS_OPERATION: 4, access.WRITE_OPERATION: 14}


def _session(session_id, task_id):
    return session_id if isinstance(session_id, str) and OFFICE_SESSION.fullmatch(session_id) else task_id


def _confirm(request_id, command, description=CONFIRMATION_DESCRIPTION):
    """Use the active Hermes approval queue, with an explicit one-time answer."""
    try:
        from tools.approval import _gateway_notify_cb, get_current_session_key
        from tools.approval_gateway_wait import _await_gateway_decision
    except ImportError:
        return False
    key = get_current_session_key()
    notify = _gateway_notify_cb(key)
    if notify is None:
        return False
    decision = _await_gateway_decision(key, notify, {
        'request_id': request_id,
        'command': command,
        'description': description,
        'pattern_key': 'doers_gmail_send',
        'allow_session': False, 'allow_permanent': False,
    })
    return decision.get('resolved') is True and decision.get('choice') == 'once' and not decision.get('cancelled')


def _execute_write(client, name, arguments, session_id, profile):
    if name not in access.WRITE_ACTIONS:
        raise BrokerError('invalid_change', 400)
    # Snapshot the model arguments so the confirmed text and execution stay bound.
    arguments = json.loads(json.dumps(arguments, ensure_ascii=False))
    target = client.request(access.PREPARE_OPERATION, None, None, session_id=session_id,
                            profile_id=profile, tool_name=name, arguments=arguments)
    ref, sender = target.get('account_ref'), target.get('sender')
    if not isinstance(ref, str) or not access.ACCOUNT_REF.fullmatch(ref):
        raise BrokerError('integration_response_invalid', 503)
    adapter = notion if name in (notion.CREATE, notion.UPDATE) else clickup
    command = (confirmation_text(sender, ref, arguments) if name == SEND_TOOL else
               adapter.confirmation_text(sender, ref, name, arguments))
    request_id = str(uuid4())
    if not (_confirm(request_id, command) if name == SEND_TOOL else _confirm(request_id, command, adapter.DESCRIPTION)):
        raise BrokerError('integration_approval_required', 409)
    try:
        return client.request(access.WRITE_OPERATION, None, None, session_id=session_id, profile_id=profile,
                              tool_name=name, arguments=arguments, account_ref=ref, sender=sender, request_id=request_id)
    except BrokerError as exc:
        if exc.code == 'broker_unavailable':
            raise BrokerError('integration_execution_uncertain', 409) from None
        raise


def _execute(name, arguments, *, session_id=None, task_id=None):
    from gateway.session_context import get_session_env
    profile = get_session_env('HERMES_SESSION_PROFILE', '')
    socket_path = os.environ.get('DOERS_OFFICE_TOOLS_SOCKET')
    if not socket_path or get_session_env('HERMES_SESSION_PLATFORM', '') != 'api_server':
        return json.dumps({'error': UNAVAILABLE}, ensure_ascii=False)
    try:
        client = OfficeToolClient(socket_path)
        session = _session(session_id, task_id)
        if name == CAPABILITY_TOOL:
            if not isinstance(arguments, dict) or arguments.keys() - {'integration_id'}:
                raise BrokerError('invalid_change', 400)
            result = client.request(access.CAPABILITY_OPERATION, None, None, session_id=session,
                                    profile_id=profile or None, **arguments)
        elif name in access.WRITE_ACTIONS:
            result = _execute_write(client, name, arguments, session, profile or None)
        else:
            result = client.request('integration_read_execute', None, None, session_id=session,
                                    profile_id=profile or None, tool_name=name, arguments=arguments)
    except BrokerError as exc:
        result = {'error': {
            'invalid_change': 'Confira os parâmetros da consulta.',
            'integration_authorization_required': 'Confira a autorização e as permissões da conta em Integrações.',
            'profile_unavailable': 'Não foi possível confirmar o agente principal desta conversa.',
            'integration_not_connected': 'Conecte a conta deste perfil em Integrações.',
            'integration_access_denied': 'O acesso à conta mudou. Confira a conta conectada em Integrações.',
            'integration_context_unsupported': 'Esta ação está disponível em uma conversa do Escritório.',
            'integration_approval_required': 'A ação exige confirmação humana em Permitir uma vez. Nenhuma ação foi iniciada.',
            'integration_execution_uncertain': 'A ação pode ter sido executada. Confira o destino antes de tentar novamente.',
            'notion_destination_mismatch': 'O item ou a fonte de dados não corresponde ao destino autorizado.',
            'clickup_destination_mismatch': 'A tarefa não pertence à lista indicada ou deixou de estar disponível.',
            'gmail_send_rejected': 'O Gmail recusou o envio. Confira os dados da mensagem.',
            'calendar_authorization_required': 'Confira a autorização de leitura do Google Agenda em Integrações.',
            'integration_upstream_unavailable': 'O serviço conectado não respondeu. Confira o estado em Integrações ou tente consultar de novo.',
            'integration_response_invalid': 'Não foi possível confirmar as capacidades. Confira o estado em Integrações.',
        }.get(exc.code, UNAVAILABLE)}
    return json.dumps(result, ensure_ascii=False)


@cache
def _register(name):
    from tools.registry import registry
    _, _, description, parameters = descriptors()[name]
    toolset = (WRITE_TOOLSET_PREFIX if name in access.WRITE_ACTIONS else TOOLSET_PREFIX) + name
    registry.register(name, toolset, {
        'name': name, 'description': description, 'parameters': parameters,
    }, partial(_execute, name), description=description)
    return toolset


def add_connected_toolsets(toolsets, session_id):
    socket_path = os.environ.get('DOERS_OFFICE_TOOLS_SOCKET')
    if not socket_path:
        return add_calendar_toolset(toolsets, session_id)
    toolsets = [name for name in toolsets if name != 'doers_google_calendar' and not name.startswith((TOOLSET_PREFIX, WRITE_TOOLSET_PREFIX))]
    if not isinstance(session_id, str) or not OFFICE_SESSION.fullmatch(session_id):
        return toolsets
    try:
        result = OfficeToolClient(socket_path).request(access.TOOLS_OPERATION, None, None, session_id=session_id)
    except BrokerError as exc:
        if exc.code != 'invalid_change':
            return toolsets
        try:
            result = OfficeToolClient(socket_path).request('integration_read_tools', None, None, session_id=session_id)
        except BrokerError:
            return toolsets
        allowed = access.READ_ACTIONS
    else:
        allowed = access.ACTIONS
    names = result.get('tools')
    if not isinstance(names, list) or len(names) > len(allowed) or not all(isinstance(name, str) for name in names):
        return toolsets
    selected = [_register(name) for name in dict.fromkeys(names) if name in allowed]
    if result.get('capability_lookup') is True:
        selected.append(_register(CAPABILITY_TOOL))
    return toolsets + selected
