"""Serve connected read actions only to an active, authenticated Office turn."""
from functools import cache, partial
import json
import os
from pathlib import Path
import sqlite3
import re


from backend.operations import BrokerError, OperationClient


OFFICE_SESSION = re.compile(r'office_[0-9a-f]{64}')
TOOLSET_PREFIX = 'doers_connected_read_'
CHAT_EXECUTE = 'chat_read_execute'
UNAVAILABLE = 'Esta consulta não está disponível nesta conversa. Confira a conexão em Integrações.'


def descriptors():
    from backend.connected_read_catalog import ACTIONS
    from backend.chat_tool_catalog import DESCRIPTORS
    return {**{name: (action.toolkit, action.label, action.description, action.parameters)
               for name, action in ACTIONS.items()}, **DESCRIPTORS}


class OfficeConnectedTools:
    def __init__(self, database, resolve_client, *, chat_authority=None, chat_client=None):
        if (chat_authority is None) != (chat_client is None):
            raise ValueError('Chat tools require a current authorization source and transport')
        self.database = Path(database).resolve().as_uri() + '?mode=ro'
        self.resolve_client = resolve_client
        self.chat_authority, self.chat_client = chat_authority, chat_client

    def _context(self, session_id, profile_id, *, include_run=False):
        if not isinstance(session_id, str) or not OFFICE_SESSION.fullmatch(session_id):
            raise BrokerError('not_found', 404)
        db = sqlite3.connect(self.database, uri=True, timeout=0.5)
        try:
            rows = db.execute("""
                SELECT c.organization, c.agent, c.actor, r.profile, r.id FROM office_runs AS r
                JOIN office_conversations AS c ON c.id = r.conversation
                WHERE r.native_session = ? AND r.attempts > 0 AND r.status IN ('queued','running')
                  AND r.phase = 'participant' AND c.kind = 'chat' AND (c.purpose IS NULL OR c.purpose = 'panel_assistant')
                LIMIT 2
            """, (session_id,)).fetchall()
        finally:
            db.close()
        if len(rows) != 1 or profile_id is not None and rows[0][3] != profile_id:
            raise BrokerError('not_found', 404)
        return rows[0] if include_run else rows[0][:4]

    def request(self, operation, organization_id, agent_id, *, session_id, profile_id=None, **kwargs):
        from backend.chat_tool_catalog import DESCRIPTORS
        if operation == CHAT_EXECUTE:
            if (organization_id is not None or agent_id is not None or profile_id is None or
                    set(kwargs) != {'tool_name', 'arguments'} or not isinstance(kwargs['tool_name'], str) or
                    kwargs['tool_name'] not in DESCRIPTORS or not isinstance(kwargs['arguments'], dict)):
                raise BrokerError('invalid_change', 400)
            return self._chat_request(session_id, profile_id, **kwargs)
        execute = operation == 'integration_read_execute'
        if (organization_id is not None or agent_id is not None or
                operation not in ('integration_read_tools', 'integration_read_execute') or
                set(kwargs) != ({'tool_name', 'arguments'} if execute else set())):
            raise BrokerError('invalid_change', 400)
        if execute and (profile_id is None or not isinstance(kwargs['tool_name'], str) or
                        kwargs['tool_name'] not in descriptors() or kwargs['tool_name'] in DESCRIPTORS or
                        not isinstance(kwargs['arguments'], dict)):
            raise BrokerError('invalid_change', 400)
        organization, agent, actor, profile = self._context(session_id, profile_id)
        chat_names = []
        if not execute and self.chat_authority is not None:
            try:
                self._chat_context(session_id, profile)
                chat_names = list(DESCRIPTORS)
            except BrokerError:
                pass
        broker = self.resolve_client(organization, agent)
        if broker is None:
            if chat_names:
                return {'tools': chat_names}
            raise BrokerError('integration_unavailable', 503)
        try:
            result = broker.request(operation, organization, agent, actor_id=actor, profile_id=profile, **kwargs)
        except BrokerError:
            if chat_names:
                return {'tools': chat_names}
            raise
        if 'result' in result:
            from backend.named_profile_integrations import checked_result
            return checked_result(result, (organization, agent, profile))
        if chat_names:
            legacy = result.get('tools', [])
            if not isinstance(legacy, list):
                legacy = []
            return {**result, 'tools': list(dict.fromkeys(
                [name for name in legacy if isinstance(name, str) and name in descriptors() and name not in DESCRIPTORS]
                + chat_names))}
        return result

    def _chat_context(self, session_id, profile_id):
        from backend.tool_providers.base import ProviderContext, ProviderPermissionDenied, ProviderUnavailable
        if self.chat_authority is None:
            raise BrokerError('tool_provider_unavailable', 503)
        scope = self._context(session_id, profile_id, include_run=True)
        try:
            ctx = self.chat_authority(*scope[:4], run_id=scope[4])
            if (not isinstance(ctx, ProviderContext) or
                    (ctx.organization_id, ctx.agent_id, ctx.actor_id, ctx.profile_id) != scope[:4]):
                raise ProviderPermissionDenied()
            if self._context(session_id, profile_id, include_run=True) != scope:
                raise ProviderPermissionDenied()
            return ctx
        except ProviderPermissionDenied:
            raise BrokerError('tool_provider_permission_denied', 403) from None
        except ProviderUnavailable:
            raise BrokerError('tool_provider_unavailable', 503) from None

    def _chat_request(self, session_id, profile_id, *, tool_name, arguments):
        from backend.chat_tools import invoke_chat_tool
        from backend.tool_providers.base import ProviderNotConnected, ProviderPermissionDenied, ProviderUnavailable
        try:
            result = invoke_chat_tool(session_id, tool_name, arguments,
                attest=lambda session: self._chat_context(session, profile_id),
                resolve_provider=lambda ctx: ctx.preferences['communication'], client=self.chat_client)
            organization, agent, _, profile = self._context(session_id, profile_id)
            return {**result, 'organization_id': organization, 'agent_id': agent, 'profile_id': profile}
        except ProviderNotConnected:
            raise BrokerError('tool_provider_not_connected', 409) from None
        except ProviderPermissionDenied:
            raise BrokerError('tool_provider_permission_denied', 403) from None
        except ProviderUnavailable as exc:
            raise BrokerError(getattr(exc, 'code', 'tool_provider_unavailable'), 503) from None


class OfficeToolClient(OperationClient):
    operation_timeouts = {'integration_read_tools': 7, 'integration_read_execute': 14, CHAT_EXECUTE: 22}


def _session(session_id, task_id):
    return session_id if isinstance(session_id, str) and OFFICE_SESSION.fullmatch(session_id) else task_id


def _execute(name, arguments, *, session_id=None, task_id=None):
    from gateway.session_context import get_session_env
    profile = get_session_env('HERMES_SESSION_PROFILE', '')
    socket_path = os.environ.get('DOERS_OFFICE_TOOLS_SOCKET')
    if not profile or not socket_path or get_session_env('HERMES_SESSION_PLATFORM', '') != 'api_server':
        return json.dumps({'error': UNAVAILABLE}, ensure_ascii=False)
    try:
        from backend.chat_tool_catalog import DESCRIPTORS
        result = OfficeToolClient(socket_path).request(
            CHAT_EXECUTE if name in DESCRIPTORS else 'integration_read_execute', None, None, session_id=_session(session_id, task_id),
            profile_id=profile, tool_name=name, arguments=arguments)
    except BrokerError as exc:
        result = {'code': exc.code, 'error': {
            'tool_provider_not_connected': 'Conecte e verifique o provedor de Comunicação em Configurações da organização.',
            'tool_provider_permission_denied': 'A sessão ou a autorização do agente mudou.',
            'tool_provider_unavailable': 'Não foi possível conferir a ferramenta de Comunicação escolhida.',
            'invalid_change': 'Confira os parâmetros da consulta.',
            'integration_authorization_required': 'Confira as permissões de leitura da conta em Integrações.',
            'calendar_authorization_required': 'Confira a autorização de leitura do Google Agenda em Integrações.',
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
    toolsets = [name for name in toolsets if not name.startswith(TOOLSET_PREFIX)]
    if not socket_path:
        return toolsets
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
