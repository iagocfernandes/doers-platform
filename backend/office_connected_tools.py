"""Serve connected read actions and the workspace tool only to an active, authenticated Office turn."""
from functools import cache, partial
import json
import os
from pathlib import Path
import sqlite3

from backend.office_calendar_tool import OFFICE_SESSION, add_calendar_toolset
from backend.connected_actions import CODES, MAX_SHOWN, OPERATION as ACTION
from backend.member_access import OPERATORS, REVOKED, UNAVAILABLE as ACCESS_UNAVAILABLE
from backend.operations import BrokerError, OperationClient


TOOLSET_PREFIX = 'doers_connected_read_'
PRIVATE_PATH = ('Nada foi feito: os campos citam a pasta interna de um arquivo, que não vale fora daqui. Para mandar o arquivo, chame anexar e use o que ele '
                'devolver. Num texto, escreva só o nome do arquivo.')
UNAVAILABLE = 'Esta consulta não está disponível nesta conversa. Confira a conexão em Integrations.'


def descriptors():
    from backend.connected_read_catalog import ACTIONS
    return {name: (action.toolkit, action.label, action.description, action.parameters)
            for name, action in ACTIONS.items()}


class OfficeConnectedTools:
    # A consultation may wait for an outside service; the workspace is here and does not wait behind it.
    side_operations = frozenset(('workspace_tool',))
    free_operations = frozenset((ACTION,))

    def __init__(self, database, resolve_client, member_access=None, workspace=None, office=None):
        self.workspace = workspace
        self.office = office
        self.database = Path(database).resolve().as_uri() + '?mode=ro'
        self.resolve_client = resolve_client
        self.member_access = member_access

    def _context(self, session_id, profile_id):
        if not isinstance(session_id, str) or not OFFICE_SESSION.fullmatch(session_id):
            raise BrokerError('not_found', 404)
        db = sqlite3.connect(self.database, uri=True, timeout=0.5)
        try:
            rows = db.execute("""
                SELECT c.organization, c.agent, c.actor, r.profile, c.id, r.round FROM office_runs AS r
                JOIN office_conversations AS c ON c.id = r.conversation
                WHERE r.native_session = ? AND r.attempts > 0 AND r.status IN ('queued','running')
                  AND c.kind = 'chat' AND (c.purpose IS NULL OR c.purpose = 'panel_assistant')
                LIMIT 2
            """, (session_id,)).fetchall()
        finally:
            db.close()
        if len(rows) != 1 or profile_id is not None and rows[0][3] != profile_id:
            raise BrokerError('not_found', 404)
        return rows[0]

    def _turn(self, conversation, message, session_id, action):
        """What the person wrote in this request and which confirmations the answer right before it showed them.

        Both come from the panel's own records. The agent does not take part. Guidance given while the agent works is part
        of what the person wrote: "sim" followed by "espera" is not a yes.
        """
        db = sqlite3.connect(self.database, uri=True, timeout=0.5)
        db.row_factory = sqlite3.Row
        try:
            asked = db.execute("SELECT text,created FROM office_messages WHERE id=? AND conversation=? AND role='user'",
                               (message, conversation)).fetchone()
            if asked is None:
                raise BrokerError('not_found', 404)
            guided = []
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='office_run_steers'").fetchone():
                guided = db.execute('''SELECT s.text FROM office_run_steers AS s JOIN office_runs AS r ON r.id=s.run
                                       WHERE r.native_session=? AND r.status IN ('queued','running') ORDER BY s.created,s.rowid''', (session_id,)).fetchall()
            answer = db.execute("""SELECT m.role,m.text,r.status,c.organization,c.agent,c.kind,c.purpose FROM office_messages AS m
                                   JOIN office_conversations AS c ON c.id=m.conversation
                                   LEFT JOIN office_runs AS r ON r.id=m.run WHERE m.conversation=? AND m.id<>? AND m.created<=?
                                   ORDER BY m.created DESC,m.rowid DESC LIMIT 1""", (conversation, message, asked[1])).fetchone()
        finally:
            db.close()
        # What the panel put on the screen, not what is stored: a long answer is cut and the parts for the panel are taken out.
        read = self.office.visible_text(answer, answer['text'], answer['status'] == 'completed') if answer and answer['role'] == 'assistant' and self.office else ''
        return {'conversation': conversation, 'message': message, 'text': '\n'.join([asked[0], *(row[0] for row in guided)])[:1000],
                'shown': list(dict.fromkeys(CODES.findall(read))),
                # The whole question has to be there, not only its code.
                **({'answer': read[-MAX_SHOWN:]} if action == 'confirmar' else {})}

    def request(self, operation, organization_id, agent_id, *, session_id, profile_id=None, **kwargs):
        if operation == 'workspace_tool' and self.workspace is not None:
            if set(kwargs) != {'action', 'arguments'}:
                raise BrokerError('invalid_change', 400)
            return self.workspace.request(organization_id, agent_id, session_id=session_id, profile_id=profile_id, **kwargs)
        if operation == ACTION:
            if (organization_id is not None or agent_id is not None or profile_id is None or set(kwargs) != {'action', 'arguments'}
                    or not isinstance(kwargs['arguments'], dict)):
                raise BrokerError('invalid_change', 400)
            organization, agent, actor, profile, conversation, message = self._context(session_id, profile_id)
            broker = self._authorized(organization, agent, actor)
            if kwargs['action'] == 'executar' and self.office and self.office.media.names_private(json.dumps(kwargs['arguments'], ensure_ascii=False)):
                return {'erro': PRIVATE_PATH}  # The panel hides it from the person, who could never read the whole question.
            return broker.request(ACTION, organization, agent, actor_id=actor, profile_id=profile, turn=self._turn(conversation, message, session_id, kwargs['action']), **kwargs)
        execute = operation == 'integration_read_execute'
        if (organization_id is not None or agent_id is not None or
                operation not in ('integration_read_tools', 'integration_read_execute') or
                set(kwargs) != ({'tool_name', 'arguments'} if execute else set())):
            raise BrokerError('invalid_change', 400)
        if execute and (profile_id is None or not isinstance(kwargs['tool_name'], str) or
                        kwargs['tool_name'] not in descriptors() or not isinstance(kwargs['arguments'], dict)):
            raise BrokerError('invalid_change', 400)
        organization, agent, actor, profile, _, _ = self._context(session_id, profile_id)
        broker = self._authorized(organization, agent, actor)
        return broker.request(operation, organization, agent, actor_id=actor, profile_id=profile, **kwargs)

    def _authorized(self, organization, agent, actor):
        if self.member_access is not None and self.member_access.role(organization, agent, actor) not in OPERATORS:
            raise BrokerError(REVOKED, 403)
        broker = self.resolve_client(organization, agent)
        if broker is None:
            raise BrokerError('integration_unavailable', 503)
        return broker


class OfficeToolClient(OperationClient):
    operation_timeouts = {'integration_read_tools': 3, 'integration_read_execute': 14}


def _session(session_id, task_id):
    return session_id if isinstance(session_id, str) and OFFICE_SESSION.fullmatch(session_id) else task_id


def _execute(name, arguments, *, session_id=None, task_id=None):
    from gateway.session_context import get_session_env
    profile = get_session_env('HERMES_SESSION_PROFILE', '') or 'default'
    socket_path = os.environ.get('DOERS_OFFICE_TOOLS_SOCKET')
    if not socket_path or get_session_env('HERMES_SESSION_PLATFORM', '') != 'api_server':
        return json.dumps({'error': UNAVAILABLE}, ensure_ascii=False)
    try:
        result = OfficeToolClient(socket_path).request(
            'integration_read_execute', None, None, session_id=_session(session_id, task_id),
            profile_id=profile, tool_name=name, arguments=arguments)
    except BrokerError as exc:
        result = {'error': {
            'invalid_change': 'Confira os parâmetros da consulta.',
            'integration_authorization_required': 'Confira as permissões de leitura da conta em Integrations.',
            'calendar_authorization_required': 'Confira a autorização de leitura do Google Agenda em Integrations.',
            REVOKED: 'Quem fez este pedido não tem mais acesso para usar esta ferramenta.',
            ACCESS_UNAVAILABLE: 'Não foi possível confirmar o acesso de quem fez este pedido. Tente novamente.',
            'integration_upstream_unavailable': 'O serviço conectado não respondeu à consulta. Tente novamente.',
        }.get(exc.code, UNAVAILABLE)}
    return json.dumps(result, ensure_ascii=False)


@cache
def _register(name):
    from tools.registry import registry
    _, _, description, parameters = descriptors()[name]
    toolset = TOOLSET_PREFIX + name
    registry.register(name, toolset, {
        'name': name, 'description': description, 'parameters': parameters,
    }, partial(_execute, name), description=description)
    return toolset


def add_connected_toolsets(toolsets, session_id):
    socket_path = os.environ.get('DOERS_OFFICE_TOOLS_SOCKET')
    if not socket_path:
        return add_calendar_toolset(toolsets, session_id)
    toolsets = [name for name in toolsets if name != 'doers_google_calendar' and not name.startswith(TOOLSET_PREFIX)]
    if not isinstance(session_id, str) or not OFFICE_SESSION.fullmatch(session_id):
        return toolsets
    try:
        result = OfficeToolClient(socket_path).request('integration_read_tools', None, None, session_id=session_id)
    except BrokerError:
        return toolsets
    names = result.get('tools')
    allowed = descriptors()
    if not isinstance(names, list) or len(names) > len(allowed) or not all(isinstance(name, str) for name in names):
        return toolsets
    return toolsets + [_register(name) for name in dict.fromkeys(names) if name in allowed]
