"""Expose connected tools to an active, authenticated Office turn."""
from functools import cache, partial
import json
import os
from pathlib import Path
import sqlite3
import re


from backend.operations import BrokerError, OperationClient


OFFICE_SESSION = re.compile(r'office_[0-9a-f]{64}')
TOOLSET_PREFIX = 'doers_connected_read_'
PROVIDER_TOOLSET_PREFIX = 'doers_provider_'
UNAVAILABLE = 'Esta consulta não está disponível nesta conversa. Confira a conexão em Integrações.'
PROVIDER_EXECUTE = 'tool_provider_execute'


def descriptors():
    from backend.connected_read_catalog import ACTIONS
    return {name: (action.toolkit, action.label, action.description, action.parameters)
            for name, action in ACTIONS.items()}


def provider_operations():
    from backend.tool_providers.executor import OPERATIONS
    return OPERATIONS


class OfficeConnectedTools:
    def __init__(self, database, resolve_client, *, provider_executor=None, resolve_provider_context=None):
        if (provider_executor is None) != (resolve_provider_context is None):
            raise ValueError('Provider tools require a current authorization source')
        self.database = Path(database).resolve().as_uri() + '?mode=ro'
        self.resolve_client = resolve_client
        self.provider_executor = provider_executor
        self.resolve_provider_context = resolve_provider_context

    def _context(self, session_id, profile_id):
        if not isinstance(session_id, str) or not OFFICE_SESSION.fullmatch(session_id):
            raise BrokerError('not_found', 404)
        db = sqlite3.connect(self.database, uri=True, timeout=0.5)
        try:
            rows = db.execute("""
                SELECT c.organization, c.agent, c.actor, r.profile, c.purpose, r.id FROM office_runs AS r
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
        provider_call = operation == PROVIDER_EXECUTE
        execute = operation == 'integration_read_execute' or provider_call
        if (organization_id is not None or agent_id is not None or
                operation not in ('integration_read_tools', 'integration_read_execute', PROVIDER_EXECUTE) or
                set(kwargs) != ({'tool_name', 'arguments'} if execute else set())):
            raise BrokerError('invalid_change', 400)
        if execute:
            allowed = provider_operations() if provider_call else descriptors()
            if (profile_id is None or not isinstance(kwargs['tool_name'], str) or
                    kwargs['tool_name'] not in allowed or not isinstance(kwargs['arguments'], dict)):
                raise BrokerError('invalid_change', 400)
        organization, agent, actor, profile, purpose, run_id = self._context(session_id, profile_id)
        scope = (organization, agent, actor, profile)
        if provider_call:
            return self._provider_request(session_id, scope, purpose, run_id, **kwargs)
        provider_names = []
        if not execute and self.provider_executor is not None:
            try:
                provider_names = self._provider_request(session_id, scope, purpose, run_id)['tools']
            except BrokerError:
                pass
        try:
            broker = self.resolve_client(organization, agent)
            if broker is None:
                raise BrokerError('integration_unavailable', 503)
            result = broker.request(operation, organization, agent, actor_id=actor, profile_id=profile, **kwargs)
            if 'result' in result:
                from backend.named_profile_integrations import checked_result
                result = checked_result(result, (organization, agent, profile))
        except BrokerError:
            if not provider_names:
                raise
            return {'tools': provider_names}
        if provider_names:
            legacy_names = result.get('tools', [])
            allowed = descriptors()
            if isinstance(legacy_names, list):
                provider_names = [name for name in legacy_names if isinstance(name, str) and name in allowed] + provider_names
            result = {**result, 'tools': provider_names}
        return result

    def _provider_request(self, session_id, scope, purpose, run_id, *, tool_name=None, arguments=None):
        from backend.tool_providers.agent_onboarding import OnboardingError
        from backend.tool_providers.base import (
            ProviderConflict, ProviderContext, ProviderNotConnected, ProviderPermissionDenied,
        )
        from backend.tool_providers.executor import InvalidOperation

        if self.provider_executor is None:
            raise BrokerError('tool_provider_permission_denied', 403)
        try:
            ctx = self.resolve_provider_context(*scope, run_id=run_id)
            if not isinstance(ctx, ProviderContext) or (ctx.organization_id, ctx.agent_id, ctx.actor_id, ctx.profile_id) != scope:
                raise ProviderPermissionDenied()
            if self._context(session_id, ctx.profile_id) != (*scope, purpose, run_id):
                raise BrokerError('not_found', 404)
            if tool_name is None:
                return {'tools': self.provider_executor.tool_names(ctx)}
            return self.provider_executor.execute(ctx, tool_name, arguments)
        except BrokerError:
            raise
        except OnboardingError as exc:
            return {'error': str(exc), 'code': exc.code, 'organization_id': scope[0],
                    'agent_id': scope[1], 'profile_id': scope[3]}
        except InvalidOperation:
            raise BrokerError('invalid_change', 400) from None
        except ProviderConflict:
            raise BrokerError('tool_provider_conflict', 409) from None
        except ProviderNotConnected:
            raise BrokerError('tool_provider_not_connected', 409) from None
        except ProviderPermissionDenied:
            raise BrokerError('tool_provider_permission_denied', 403) from None
        except Exception:
            raise BrokerError('tool_provider_unavailable', 503) from None


class OfficeToolClient(OperationClient):
    operation_timeouts = {'integration_read_tools': 7, 'integration_read_execute': 14, PROVIDER_EXECUTE: 22}


def _session(session_id, task_id):
    return session_id if isinstance(session_id, str) and OFFICE_SESSION.fullmatch(session_id) else task_id


def _execute(name, arguments, *, session_id=None, task_id=None):
    from gateway.session_context import get_session_env
    profile = get_session_env('HERMES_SESSION_PROFILE', '')
    socket_path = os.environ.get('DOERS_OFFICE_TOOLS_SOCKET')
    if not profile or not socket_path or get_session_env('HERMES_SESSION_PLATFORM', '') != 'api_server':
        return json.dumps({'error': UNAVAILABLE}, ensure_ascii=False)
    operation = PROVIDER_EXECUTE if name in provider_operations() else 'integration_read_execute'
    try:
        result = OfficeToolClient(socket_path).request(
            operation, None, None, session_id=_session(session_id, task_id),
            profile_id=profile, tool_name=name, arguments=arguments)
    except BrokerError as exc:
        result = {'error': {
            'invalid_change': 'Confira os parâmetros da consulta.',
            'integration_authorization_required': 'Confira as permissões de leitura da conta em Integrações.',
            'calendar_authorization_required': 'Confira a autorização de leitura do Google Agenda em Integrações.',
            'integration_upstream_unavailable': 'O serviço conectado não respondeu à consulta. Tente novamente.',
            'tool_provider_permission_denied': 'Esta operação não está autorizada para esta conta e perfil.',
            'tool_provider_not_connected': 'Finalize a conexão em Configurações da organização.',
            'tool_provider_conflict': 'Confira a revisão do item e a chave da operação antes de tentar novamente.',
            'tool_provider_unavailable': 'Não foi possível confirmar a operação. Se repetir uma alteração, use a mesma chave.',
        }.get(exc.code, UNAVAILABLE)}
        if operation == PROVIDER_EXECUTE:
            result['code'] = exc.code
    return json.dumps(result, ensure_ascii=False)


@cache
def _register(name):
    from tools.registry import registry
    spec = provider_operations().get(name)
    if spec is None:
        _, _, description, parameters = descriptors()[name]
        toolset = TOOLSET_PREFIX + name
    else:
        description, parameters = spec.description, spec.parameters
        toolset = PROVIDER_TOOLSET_PREFIX + name
    registry.register(name, toolset, {
        'name': name, 'description': description, 'parameters': parameters,
    }, partial(_execute, name), description=description)
    return toolset


def add_connected_toolsets(toolsets, session_id):
    socket_path = os.environ.get('DOERS_OFFICE_TOOLS_SOCKET')
    toolsets = [name for name in toolsets if not name.startswith((TOOLSET_PREFIX, PROVIDER_TOOLSET_PREFIX))]
    if not socket_path:
        return toolsets
    if not isinstance(session_id, str) or not OFFICE_SESSION.fullmatch(session_id):
        return toolsets
    try:
        result = OfficeToolClient(socket_path).request('integration_read_tools', None, None, session_id=session_id)
    except BrokerError:
        return toolsets
    names = result.get('tools')
    allowed = descriptors().keys() | provider_operations().keys()
    if not isinstance(names, list) or len(names) > len(allowed) or not all(isinstance(name, str) for name in names):
        return toolsets
    return toolsets + [_register(name) for name in dict.fromkeys(names) if name in allowed]
