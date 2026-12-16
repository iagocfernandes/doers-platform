"""Adapters for verified Composio destinations, using only the private broker."""
from dataclasses import asdict
from functools import partial

from backend.operations import BrokerError
from backend.tool_providers.base import (
    Comment, Message, Page, ProviderConflict, ProviderNotConnected, ProviderPermissionDenied,
    ProviderUnavailable, Task, PROVIDERS,
)

EXECUTE = 'composio_tool_execute'
PROVIDER_ERRORS = {
    'idempotency_conflict': ProviderConflict,
    'tool_provider_conflict': ProviderConflict,
    'tool_provider_permission_denied': ProviderPermissionDenied,
    'integration_access_denied': ProviderPermissionDenied,
    'tool_destination_denied': ProviderPermissionDenied,
    'tool_destination_not_found': ProviderPermissionDenied,
    'integration_authorization_required': ProviderNotConnected,
    'integration_not_connected': ProviderNotConnected,
}


class ExternalAdapter:
    def __init__(self, client, ctx, preference):
        self.client, self.context, self.preference = client, ctx, preference
        self.provider_id = preference.provider

    def invoke(self, ctx, operation, result_type, values, key=None):
        if ctx != self.context:
            raise ProviderPermissionDenied('A conexão não está autorizada para este contexto.')
        try:
            response = self.client.request(
                EXECUTE, ctx.organization_id, ctx.agent_id, profile_id=ctx.profile_id, actor_id=ctx.actor_id,
                idempotency_key=key, integration_id=self.provider_id, connection_ref=self.preference.connection_ref,
                config=self.preference.config, verified_at=self.preference.verified_at, tool_name=operation, arguments=values,
            )
            if (not isinstance(response, dict) or
                    tuple(response.get(field) for field in ('organization_id', 'agent_id', 'profile_id'))
                    != (ctx.organization_id, ctx.agent_id, ctx.profile_id)):
                raise ValueError('scope')
            result = response['result']
            if result_type is None and result is None:
                return None
            if not isinstance(result, dict):
                raise ValueError('result')
            return result_type(**result)
        except BrokerError as error:
            kind = PROVIDER_ERRORS.get(error.code, ProviderUnavailable)
            raise kind('A operação não pôde ser confirmada no destino escolhido.') from None
        except (KeyError, TypeError, ValueError):
            raise ProviderUnavailable('A ferramenta devolveu um resultado inválido.') from None


class ExternalTasks(ExternalAdapter):
    def list_projects(self, ctx, *, cursor=None, limit=50):
        return self.invoke(ctx, 'doers_tasks_list_projects', Page, dict(cursor=cursor, limit=limit))

    def list_tasks(self, ctx, *, project_id=None, query=None, filters=None, cursor=None, limit=50):
        return self.invoke(ctx, 'doers_tasks_list_tasks', Page,
                           dict(project_id=project_id, query=query, filters=filters, cursor=cursor, limit=limit))

    def get_task(self, ctx, task_id):
        return self.invoke(ctx, 'doers_tasks_get_task', Task, dict(task_id=task_id))

    def create_task(self, ctx, draft, *, idempotency_key):
        return self.invoke(ctx, 'doers_tasks_create_task', Task, dict(draft=asdict(draft)), idempotency_key)

    def update_task(self, ctx, task_id, patch, *, expected_revision, idempotency_key):
        # Neither provider guarantees a conditional write on the observed revision.
        raise ProviderUnavailable('Este provedor não oferece atualização condicional por revisão.')

    def comment_task(self, ctx, task_id, text, *, mentions=(), idempotency_key):
        return self.invoke(ctx, 'doers_tasks_comment_task', Comment,
                           dict(task_id=task_id, text=text, mentions=list(mentions)), idempotency_key)


class ExternalChat(ExternalAdapter):
    def list_channels(self, ctx, *, cursor=None, limit=100):
        return self.invoke(ctx, 'doers_chat_list_channels', Page, dict(cursor=cursor, limit=limit))

    def read_messages(self, ctx, channel_id, *, thread_id=None, cursor=None, limit=50):
        return self.invoke(ctx, 'doers_chat_read_messages', Page,
                           dict(channel_id=channel_id, thread_id=thread_id, cursor=cursor, limit=limit))

    def post_message(self, ctx, channel_id, text, *, thread_id=None, mentions=(), idempotency_key):
        return self.invoke(ctx, 'doers_chat_post_message', Message,
                           dict(channel_id=channel_id, text=text, thread_id=thread_id, mentions=list(mentions)),
                           idempotency_key)

    def react(self, ctx, channel_id, message_id, emoji, *, idempotency_key):
        return self.invoke(ctx, 'doers_chat_react', None, dict(channel_id=channel_id, message_id=message_id, emoji=emoji),
                           idempotency_key)

    def search_messages(self, ctx, query, *, cursor=None, limit=20):
        return self.invoke(ctx, 'doers_chat_search_messages', Page, dict(query=query, cursor=cursor, limit=limit))


def external_adapters(client):
    return {(kind, provider): partial(ExternalTasks if kind == 'tasks' else ExternalChat, client)
            for kind, providers in PROVIDERS.items() for provider in providers if provider != 'doers'}
