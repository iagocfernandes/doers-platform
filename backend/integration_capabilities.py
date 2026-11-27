"""Effective actions for a hosted account in an explicit Doers context."""
import re
from types import MappingProxyType

from backend.connected_read_catalog import ACTIONS as READ_ACTIONS, ConnectedAction
from backend.gmail_send import CONFIRMATION_TITLE, PARAMETERS, SEND_TOOL, send_message
from backend.operations import BrokerError
from backend.whatsapp_integration_ingress import WHATSAPP_PRIVATE, validate_whatsapp_read
from backend import clickup_office as clickup
from backend import notion_office as notion

OFFICE_CHAT = 'office_chat'
PANEL_ASSISTANT = 'panel_assistant'
SLACK_CONTEXT = 'slack'
SLACK_RECEIVE_AND_REPLY = 'slack_team_receive_and_reply'
CONTEXTS = frozenset((OFFICE_CHAT, PANEL_ASSISTANT, 'task_manager', SLACK_CONTEXT, WHATSAPP_PRIVATE))
WRITE_ACTIONS = MappingProxyType({
    notion.CREATE: ConnectedAction('notion', 'Cria item na fonte de dados escolhida. Confirme o destino e o status.', notion.CREATE_PARAMETERS, 'Criar item no Notion', None),
    notion.UPDATE: ConnectedAction('notion', 'Altera o status do item indicado. Confirme a fonte de dados.', notion.UPDATE_PARAMETERS, 'Alterar status no Notion', None),
    clickup.CREATE: ConnectedAction('clickup', 'Cria uma tarefa na lista indicada; confirme o destino.', clickup.CREATE_PARAMETERS, 'Criar tarefa no ClickUp', None),
    clickup.UPDATE: ConnectedAction('clickup', 'Renomeia uma tarefa da lista indicada; confirme o destino.', clickup.UPDATE_PARAMETERS, 'Editar tarefa no ClickUp', None),
    SEND_TOOL: ConnectedAction(
    'gmail',
    'Envia um e-mail pelo Gmail conectado. Só use quando a pessoa pedir o envio e fornecer os destinatários. '
    'A Doers mostra a mensagem completa para confirmação humana antes de enviar.',
    PARAMETERS, CONFIRMATION_TITLE, send_message,
)})
CHANNEL_ACTIONS = MappingProxyType({
    SLACK_RECEIVE_AND_REPLY: ConnectedAction(
        'slack',
        'Recebe uma mensagem de um canal Slack autorizado e responde na mesma thread.',
        {'type': 'object', 'properties': {}, 'additionalProperties': False},
        'Receber e responder no canal Slack',
        None,
    ),
})
ACTIONS = MappingProxyType({**READ_ACTIONS, **WRITE_ACTIONS, **CHANNEL_ACTIONS})
ACCOUNT_REF = re.compile(r'[a-f0-9]{64}\Z')
DENIALS = frozenset(('integration_not_connected', 'integration_access_denied', 'integration_authorization_required',
                    'integration_unavailable', 'integration_context_unsupported', 'integration_action_unsupported'))
ACCOUNT_STATES = frozenset(('not_configured', 'disconnected', 'connecting', 'connected', 'expired', 'error', 'unsupported'))
SCOPE_FIELDS = ('organization_id', 'agent_id', 'profile_id')
CAPABILITY_OPERATION = 'integration_action_capabilities'
TOOLS_OPERATION = 'integration_action_tools'
READ_OPERATION = 'integration_action_read'
PREPARE_OPERATION = 'integration_action_prepare'
WRITE_OPERATION = 'integration_action_write'
SLACK_AUTH_TEST_OPERATION = 'integration_slack_auth_test'
SLACK_POST_MESSAGE_OPERATION = 'integration_slack_post_message'
_MISSING = object()

OPERATION_FIELDS = {
    CAPABILITY_OPERATION: {'context', 'integration_id'},
    TOOLS_OPERATION: {'context'},
    READ_OPERATION: {'context', 'tool_name', 'arguments'},
    PREPARE_OPERATION: {'context', 'tool_name', 'arguments'},
    WRITE_OPERATION: {'context', 'tool_name', 'arguments', 'account_ref', 'sender', 'approval_run_id'},
}
OPERATIONS = frozenset(OPERATION_FIELDS)
TRUSTED_AGENT_OPERATIONS = ((OPERATIONS - {CAPABILITY_OPERATION}) |
                            {SLACK_AUTH_TEST_OPERATION, SLACK_POST_MESSAGE_OPERATION})


def validate_request(operation, key, parameters):
    if ((key is not None) != (operation == WRITE_OPERATION) or set(parameters) != OPERATION_FIELDS[operation]):
        raise BrokerError('invalid_change', 400)
    context = context_required(parameters['context'])
    if context == WHATSAPP_PRIVATE:
        validate_whatsapp_read(operation, context, key, {name: value for name, value in parameters.items() if name != 'context'})
        return
    if operation in (READ_OPERATION, PREPARE_OPERATION, WRITE_OPERATION) and (
            not isinstance(parameters['tool_name'], str) or not isinstance(parameters['arguments'], dict)):
        raise BrokerError('invalid_change', 400)


def context_required(context):
    if not isinstance(context, str) or context not in CONTEXTS:
        raise BrokerError('invalid_change', 400)
    return context


def context_allows(name, context):
    if name in CHANNEL_ACTIONS:
        return context == SLACK_CONTEXT
    if context in (PANEL_ASSISTANT, WHATSAPP_PRIVATE):
        return name in READ_ACTIONS
    return context == OFFICE_CHAT


def action_summary(name):
    impact = 'high_impact' if name in WRITE_ACTIONS or name in CHANNEL_ACTIONS else 'read'
    return {'id': name, 'label': ACTIONS[name].label, 'impact': impact,
            'requires_confirmation': name in WRITE_ACTIONS}


def turn_inventory(value, context):
    """Project only current-turn proof and server-owned action labels."""
    names = value.get('tools') if isinstance(value, dict) else None
    coverage = value.get('coverage') if isinstance(value, dict) else None
    if (coverage not in ('confirmed', 'partial', 'unavailable')
            or not isinstance(names, list) or len(names) > len(ACTIONS)
            or coverage == 'unavailable' and names
            or any(not isinstance(name, str) or name not in ACTIONS or not context_allows(name, context)
                   for name in names) or len(set(names)) != len(names)):
        raise BrokerError('integration_response_invalid', 503)
    return {'context': context, 'coverage': coverage,
            'actions': [dict(action_summary(name), integration_id=ACTIONS[name].toolkit) for name in names]}


def capability(scope, toolkit, context, state='not_configured', *, account_ref=None, names=(),
               reason='integration_unavailable', destination=_MISSING, destination_revision=None):
    result = dict(zip(SCOPE_FIELDS, scope), integration_id=toolkit, context=context,
                  account={'state': state, 'ref': account_ref}, actions=[action_summary(name) for name in names],
                  reason_code=reason)
    if destination is not _MISSING:
        result.update(destination=destination, destination_revision=destination_revision)
    return result


def checked_capability(value, scope, toolkit, context, *, writable=True, reveal_destination=True):
    """Project known actions and opaque account identity at the service boundary."""
    if (not isinstance(value, dict) or any(value.get(key) != item for key, item in zip(SCOPE_FIELDS, scope))
            or value.get('integration_id') != toolkit or value.get('context') != context):
        raise BrokerError('integration_response_invalid', 503)
    account, actions, reason = value.get('account'), value.get('actions'), value.get('reason_code')
    state = account.get('state') if isinstance(account, dict) else None
    if (not isinstance(state, str) or state not in ACCOUNT_STATES
            or not isinstance(actions, list) or len(actions) > len(ACTIONS)
            or reason is not None and (not isinstance(reason, str) or reason not in DENIALS)
            or bool(actions) != (reason is None)):
        raise BrokerError('integration_response_invalid', 503)
    ref = account.get('ref')
    if (ref is not None and (not isinstance(ref, str) or not ACCOUNT_REF.fullmatch(ref)
                             or state != 'connected') or actions and ref is None):
        raise BrokerError('integration_response_invalid', 503)
    names = []
    for action in actions:
        name = action.get('id') if isinstance(action, dict) else None
        if (not isinstance(name, str) or name not in ACTIONS or ACTIONS[name].toolkit != toolkit
                or not context_allows(name, context) or name in names):
            raise BrokerError('integration_response_invalid', 503)
        names.append(name)
    if not writable and names:
        names = []
        reason = 'integration_access_denied'
    destination = value.get('destination', _MISSING)
    revision = value.get('destination_revision')
    if destination is not _MISSING:
        if toolkit not in ('notion', 'clickup') or type(revision) is not int or not 0 <= revision < 2147483647:
            raise BrokerError('integration_response_invalid', 503)
        if destination is not None:
            destination = (notion.checked_configured_source(destination) if toolkit == 'notion' else
                           clickup.checked_configured_list(destination))
            if destination['origin'] not in ('binding', 'owner'):
                raise BrokerError('integration_response_invalid', 503)
    elif 'destination_revision' in value:
        raise BrokerError('integration_response_invalid', 503)
    if not reveal_destination:
        destination = _MISSING
    return capability(scope, toolkit, context, state, account_ref=ref, names=names, reason=reason,
                      **({} if destination is _MISSING else {
                          'destination': destination, 'destination_revision': revision}))
