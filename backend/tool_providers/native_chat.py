"""Native Communication read adapter over the private Office socket."""

from dataclasses import dataclass

from fastapi import HTTPException

from backend.tool_providers.base import (
    ChatProvider, Page, ProviderContext, ProviderPermissionDenied, ProviderUnavailable,
)


def unavailable(code, message):
    error = ProviderUnavailable(message)
    error.code = code
    return error


@dataclass(frozen=True)
class NativeChatPage(Page):
    # Keep read preconditions with the same snapshot, outside the common Page type.
    revision: dict | None = None


class NativeChatProvider(ChatProvider):
    provider_id = 'doers'

    def __init__(self, client, *, revalidate=None):
        self.client = client
        self.revalidate = revalidate

    @staticmethod
    def actor(ctx):
        if (not isinstance(ctx, ProviderContext) or not ctx.organization_id or not ctx.agent_id or not ctx.profile_id or
                ctx.role not in ('owner', 'operator', 'viewer')):
            raise ProviderPermissionDenied('O vínculo e o perfil Hermes precisam ser explícitos.')
        return {'kind': 'hermes', 'binding_id': ctx.agent_id, 'profile_id': ctx.profile_id, 'role': ctx.role}

    def _request(self, ctx, operation, **arguments):
        actor = self.actor(ctx)
        try:
            return self.client.request(ctx.organization_id, actor, operation, revalidate=self.revalidate, **arguments)
        except HTTPException as exc:
            code = exc.detail['code']
            if code in ('not_found', 'permission_denied'):
                raise ProviderPermissionDenied('O agente não tem acesso a este recurso.') from None
            raise unavailable(code, exc.detail['message']) from None
        except OSError:
            raise unavailable('transport_unavailable', 'A Comunicação está temporariamente indisponível.') from None

    def _page(self, ctx, operation, **arguments):
        data = self._request(ctx, operation, **arguments)
        return NativeChatPage(items=data['items'], next_cursor=data['cursor'], revision=data.get('revision'))

    def list_channels(self, ctx, *, cursor=None, limit=100) -> Page:
        return self._page(ctx, 'chat_list_channels', limit=limit, cursor=cursor)

    def read_messages(self, ctx, channel_id, *, thread_id=None, cursor=None, limit=50) -> Page:
        target = {'conversation_id': channel_id}
        if thread_id is not None:
            target['thread_id'] = thread_id
        return self._page(ctx, 'chat_read_messages', target=target, limit=limit, cursor=cursor)

    def members_list(self, ctx, conversation_id, *, cursor=None, limit=100) -> Page:
        return self._page(ctx, 'chat_list_members', target={'conversation_id': conversation_id}, limit=limit, cursor=cursor)

    def context(self, ctx):
        return self._request(ctx, 'chat_context')

    def events(self, ctx, *, cursor):
        return self._request(ctx, 'chat_events', cursor=cursor)

    def post_message(self, ctx, channel_id, text, *, thread_id=None, mentions=(), idempotency_key):
        raise unavailable('revision_required', 'A publicação exige uma operação versionada de Comunicação.')

    def react(self, ctx, channel_id, message_id, emoji, *, idempotency_key) -> None:
        raise unavailable('revision_required', 'Reagir exige uma operação versionada de Comunicação.')

    def search_messages(self, ctx, query, *, cursor=None, limit=20) -> Page:
        raise unavailable('action_closed', 'Busca de mensagens ainda está indisponível.')
