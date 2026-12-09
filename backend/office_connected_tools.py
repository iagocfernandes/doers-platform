"""Serve connected actions only to an active, authenticated Office turn."""
from functools import cache, partial
import json
import os
from pathlib import Path
import sqlite3
from backend.operations import BrokerError, OperationClient
from backend.office_workspace_tools import OFFICE_SESSION, WORKSPACE_TOOLS, parameters as workspace_parameters


TOOLSET_PREFIX = 'doers_connected_read_'
WORKSPACE_PREFIX = 'doers_office_workspace_'
UNAVAILABLE = 'Esta consulta não está disponível nesta conversa. Confira a conexão em Integrações.'


def descriptors():
    from backend.connected_read_catalog import ACTIONS
    return {name: (action.toolkit, action.label, action.description, action.parameters)
            for name, action in ACTIONS.items()}


class OfficeConnectedTools:
    def __init__(self, database, resolve_client, workspace=None):
        self.database = Path(database).resolve().as_uri() + '?mode=ro'
        self.resolve_client = resolve_client
        self.workspace = workspace

    def _context(self, session_id, profile_id):
        if not isinstance(session_id, str) or not OFFICE_SESSION.fullmatch(session_id):
            raise BrokerError('not_found', 404)
        db = sqlite3.connect(self.database, uri=True, timeout=0.5)
        try:
            rows = db.execute("""
                SELECT c.organization, c.agent, c.actor, r.profile FROM office_runs AS r
                JOIN office_conversations AS c ON c.id = r.conversation
                WHERE r.native_session = ? AND r.attempts > 0 AND r.status IN ('queued','running')
                  AND r.phase = 'participant' AND c.kind = 'chat' AND (c.purpose IS NULL OR c.purpose = 'panel_assistant')
                LIMIT 2
            """, (session_id,)).fetchall()
        finally:
            db.close()
        if len(rows) != 1 or profile_id is not None and rows[0][3] != profile_id:
            raise BrokerError('not_found', 404)
        return rows[0]

    def request(self, operation, organization_id, agent_id, *, session_id, profile_id=None, **kwargs):
        if operation == 'workspace_execute':
            if self.workspace is None or organization_id is not None or agent_id is not None:
                raise BrokerError('not_found', 404)
            if set(kwargs) != {'tool_name', 'arguments'}:
                raise BrokerError('invalid_change', 400)
            return self.workspace.execute(session_id, profile_id, kwargs['tool_name'], kwargs['arguments'])
        execute = operation == 'integration_read_execute'
        if (organization_id is not None or agent_id is not None or
                operation not in ('integration_read_tools', 'integration_read_execute') or
                set(kwargs) != ({'tool_name', 'arguments'} if execute else set())):
            raise BrokerError('invalid_change', 400)
        if execute and (profile_id is None or not isinstance(kwargs['tool_name'], str) or
                        kwargs['tool_name'] not in descriptors() or not isinstance(kwargs['arguments'], dict)):
            raise BrokerError('invalid_change', 400)
        organization, agent, actor, profile = self._context(session_id, profile_id)
        broker = self.resolve_client(organization, agent)
        workspace_tools = self.workspace.available(session_id) if self.workspace is not None and not execute else []
        try:
            if broker is None:
                raise BrokerError('integration_unavailable', 503)
            result = broker.request(operation, organization, agent, actor_id=actor, profile_id=profile, **kwargs)
        except BrokerError:
            if workspace_tools:
                return {'tools': workspace_tools}
            raise
        if workspace_tools:
            connected = result.get('tools')
            return {'tools': [*(connected if isinstance(connected, list) else []), *workspace_tools]}
        if 'result' in result:
            from backend.named_profile_integrations import checked_result
            return checked_result(result, (organization, agent, profile))
        return result


class OfficeToolClient(OperationClient):
    operation_timeouts = {'integration_read_tools': 3, 'integration_read_execute': 14, 'workspace_execute': 48}


def _session(session_id, task_id):
    return session_id if isinstance(session_id, str) and OFFICE_SESSION.fullmatch(session_id) else task_id


def _execute(name, arguments, *, session_id=None, task_id=None):
    from gateway.session_context import get_session_env
    profile = get_session_env('HERMES_SESSION_PROFILE', '')
    socket_path = os.environ.get('DOERS_OFFICE_TOOLS_SOCKET')
    if not profile or not socket_path or get_session_env('HERMES_SESSION_PLATFORM', '') != 'api_server':
        return json.dumps({'error': UNAVAILABLE}, ensure_ascii=False)
    try:
        result = OfficeToolClient(socket_path).request(
            'integration_read_execute', None, None, session_id=_session(session_id, task_id),
            profile_id=profile, tool_name=name, arguments=arguments)
    except BrokerError as exc:
        result = {'error': {
            'invalid_change': 'Confira os parâmetros da consulta.',
            'integration_authorization_required': 'Confira as permissões de leitura da conta em Integrações.',
            'calendar_authorization_required': 'Confira a autorização de leitura do Google Agenda em Integrações.',
            'integration_upstream_unavailable': 'O serviço conectado não respondeu à consulta. Tente novamente.',
        }.get(exc.code, UNAVAILABLE)}
    return json.dumps(result, ensure_ascii=False)


def _execute_workspace(name, arguments, *, session_id=None, task_id=None):
    from gateway.session_context import get_session_env
    profile = get_session_env('HERMES_SESSION_PROFILE', '')
    socket_path = os.environ.get('DOERS_OFFICE_TOOLS_SOCKET')
    if not profile or not socket_path or get_session_env('HERMES_SESSION_PLATFORM', '') != 'api_server':
        return json.dumps({'code': 'not_found', 'error': 'Ferramenta indisponível nesta conversa.'}, ensure_ascii=False)
    try:
        result = OfficeToolClient(socket_path).request(
            'workspace_execute', None, None, session_id=_session(session_id, task_id),
            profile_id=profile, tool_name=name, arguments=arguments)
    except BrokerError as exc:
        result = {'code': exc.code, 'error': exc.message}
    return json.dumps(result, ensure_ascii=False)


@cache
def _register(name):
    from tools.registry import registry
    if name in WORKSPACE_TOOLS:
        description, _ = WORKSPACE_TOOLS[name]
        toolset = WORKSPACE_PREFIX + name
        registry.register(name, toolset, {'name': name, 'description': description, 'parameters': workspace_parameters(name)},
                          partial(_execute_workspace, name), description=description)
        return toolset
    _, _, description, parameters = descriptors()[name]
    toolset = TOOLSET_PREFIX + name
    registry.register(name, toolset, {
        'name': name, 'description': description, 'parameters': parameters,
    }, partial(_execute, name), description=description)
    return toolset


def add_connected_toolsets(toolsets, session_id):
    socket_path = os.environ.get('DOERS_OFFICE_TOOLS_SOCKET')
    toolsets = [name for name in toolsets if not name.startswith((TOOLSET_PREFIX, WORKSPACE_PREFIX))]
    if not socket_path:
        return toolsets
    if not isinstance(session_id, str) or not OFFICE_SESSION.fullmatch(session_id):
        return toolsets
    try:
        result = OfficeToolClient(socket_path).request('integration_read_tools', None, None, session_id=session_id)
    except BrokerError:
        return toolsets
    names = result.get('tools')
    allowed = set(descriptors()) | set(WORKSPACE_TOOLS)
    if not isinstance(names, list) or len(names) > len(allowed) or not all(isinstance(name, str) for name in names):
        return toolsets
    return toolsets + [_register(name) for name in dict.fromkeys(names) if name in allowed]
