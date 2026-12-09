"""Trusted agent entry point for the native Communication read slice."""

from dataclasses import asdict

from backend.tool_providers.base import ProviderContext, ProviderNotConnected, ProviderPermissionDenied
from backend.tool_providers.native_chat import NativeChatProvider, unavailable


def invoke_chat_tool(authenticated_session, tool_name, arguments, *, attest, resolve_provider, client):
    """Use trusted session and provider resolvers supplied by the calling runtime."""
    ctx = attest(authenticated_session)
    if not isinstance(ctx, ProviderContext) or not ctx.agent_id or not ctx.profile_id:
        raise ProviderPermissionDenied('A ferramenta exige uma sessão Hermes autenticada.')

    def require_native():
        if resolve_provider(ctx) != 'doers':
            raise ProviderNotConnected('Conecte e verifique o provedor de Comunicação escolhido.')

    require_native()
    actor = NativeChatProvider.actor(ctx)

    def revalidate():
        if attest(authenticated_session) != ctx:
            raise ProviderPermissionDenied('A sessão ou a autorização do agente mudou.')
        require_native()
        return actor

    provider = NativeChatProvider(client, revalidate=revalidate)
    if not isinstance(arguments, dict):
        raise unavailable('invalid_request', 'Informe os parâmetros da consulta.')

    try:
        if tool_name == 'doers_chat_list_channels':
            page = provider.list_channels(ctx, **arguments)
        elif tool_name == 'doers_chat_read_messages':
            page = provider.read_messages(ctx, **arguments)
        elif tool_name == 'doers_chat_query':
            operation = arguments.get('operation')
            if not arguments.keys() <= {'operation', 'target', 'params'}:
                raise TypeError()
            target, params = arguments.get('target', {}), arguments.get('params', {})
            if not isinstance(target, dict) or not isinstance(params, dict):
                raise TypeError()
            if operation == 'members.list' and target.keys() == {'conversation_id'}:
                page = provider.members_list(ctx, target['conversation_id'], **params)
            elif operation == 'context.get' and not target and not params:
                return read_result(provider.context(ctx))
            elif operation == 'events.list' and not target:
                return read_result(provider.events(ctx, **params))
            else:
                raise unavailable('action_closed', 'Esta consulta de Comunicação ainda está indisponível.')
        else:
            raise unavailable('action_closed', 'Esta operação de Comunicação ainda está indisponível.')
    except TypeError:
        raise unavailable('invalid_request', 'Confira o alvo e os parâmetros da consulta.') from None

    data = asdict(page)
    revision = data.pop('revision') or {}
    conversation_id = arguments.get('channel_id') or arguments.get('target', {}).get('conversation_id')
    ids = {'conversation': conversation_id, 'roster': conversation_id, 'root': arguments.get('thread_id')}
    return read_result(data, {key: {'id': ids[key], 'revision': value}
                              for key, value in revision.items() if ids.get(key)})


def read_result(data, versions=None):
    return {'data': data, 'write_preconditions': versions or {},
            'capabilities': {'supports_operation': True, 'supports_precondition': False,
                             'supports_idempotent_recovery': False}}
