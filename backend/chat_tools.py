"""Trusted agent entry point for the native Communication read slice."""

from dataclasses import asdict

from backend.tool_providers.base import ProviderContext, ProviderPermissionDenied, ToolPreference
from backend.tool_providers.native_chat import NativeChatProvider, unavailable
from backend.tool_providers.registry import ProviderRegistry


def invoke_chat_tool(authenticated_session, tool_name, arguments, *, attest, resolve_provider, client, registry=None):
    """Use trusted session and provider resolvers supplied by the calling runtime."""
    ctx = attest(authenticated_session)
    if not isinstance(ctx, ProviderContext) or not ctx.agent_id or not ctx.profile_id:
        raise ProviderPermissionDenied('A ferramenta exige uma sessão Hermes autenticada.')

    actor = NativeChatProvider.actor(ctx)

    def preference(context):
        selected = resolve_provider(context)
        # Compatibility for existing trusted in-process callers. Runtime supplies
        # the complete authoritative preference returned by the onboarding RPC.
        return ToolPreference(context.organization_id, 'communication', selected) if isinstance(selected, str) else selected

    selected = preference(ctx)

    def revalidate():
        fresh = attest(authenticated_session)
        if fresh != ctx or preference(fresh) != selected:
            raise ProviderPermissionDenied('A sessão ou a autorização do agente mudou.')
        return actor

    registry = registry or ProviderRegistry({}, native_factories={
        ('communication', 'doers'): lambda _ctx, _preference: NativeChatProvider(client, revalidate=revalidate),
    })
    provider = registry.resolve(ctx, selected)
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
    revision = data.pop('revision', None) or {}
    conversation_id = arguments.get('channel_id') or arguments.get('target', {}).get('conversation_id')
    ids = {'conversation': conversation_id, 'roster': conversation_id, 'root': arguments.get('thread_id'),
           'collection': ctx.organization_id}
    versions = {key: {'id': ids[key], 'revision': value} for key, value in revision.items() if ids.get(key)}
    if tool_name == 'doers_chat_list_channels':
        versions['destinations'] = {item['id']: {
            'conversation': {'id': item['id'], 'revision': item['revision']},
            'roster': {'id': item['id'], 'revision': item['roster_revision']},
        } for item in data['items']}
    return read_result(data, versions)


def read_result(data, versions=None):
    return {'data': data, 'write_preconditions': versions or {},
            'capabilities': {'supports_operation': True, 'supports_precondition': False,
                             'supports_idempotent_recovery': False}}
