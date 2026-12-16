"""Use the restricted runtime role to resolve one active Office call."""
import base64
from dataclasses import dataclass, field
import json
import os
import re
from types import SimpleNamespace
from uuid import UUID

import httpx
from fastapi import HTTPException

from backend.platform import Settings
from backend.tool_preferences import parse_tool_preferences
from backend.tool_providers.base import PROVIDERS, ProviderContext, ProviderPermissionDenied, ProviderUnavailable
from backend.tool_providers.composio import authorize_composio_connection
from backend.tool_providers.executor import ProviderExecutor, READ_ROLES
from backend.tool_providers.journal import OperationJournal
from backend.tool_providers.registry import ProviderRegistry

RPC = '/rest/v1/rpc/resolve_organization_tool_runtime'
MAX_RESPONSE = 32768
JWT = re.compile(r'[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+')


def _claims(token):
    if not isinstance(token, str) or len(token) > 8192 or not JWT.fullmatch(token):
        raise ValueError('Invalid provider runtime token')
    try:
        encoded = token.split('.')[1]
        claims = json.loads(base64.urlsafe_b64decode(encoded + '=' * (-len(encoded) % 4)))
        if isinstance(claims, dict) and claims.get('role') == 'doers_tool_runtime':
            return claims
    except ValueError:
        pass
    raise ValueError('Invalid provider runtime token')


@dataclass(frozen=True)
class RuntimeContext(ProviderContext):
    preferences: dict = field(default_factory=dict, repr=False)
    run_id: str | None = field(default=None, repr=False)


class ToolRuntimeAuthority:
    def __init__(self, settings, token, bindings, *, transport=None):
        if not settings.configured or settings.mode != 'supabase':
            raise ValueError('Invalid tool runtime Supabase configuration')
        claims = _claims(token)
        scope = (claims.get('organization_id'), claims.get('agent_id'))
        if (not all(isinstance(item, str) and str(UUID(item)) == item for item in scope)
                or scope not in bindings):
            raise ValueError('Invalid tool runtime token scope')
        self.settings = settings
        self._token = token
        self._scope = scope
        self.bindings = bindings
        self.transport = transport

    def preference_rpc(self, ctx, rpc, kind, selection, *, preflight=False):
        from backend.tool_preferences import _preference_rpc

        if (rpc not in ('set_organization_tool_runtime_preference', 'record_organization_tool_runtime_verification')
                or (ctx.organization_id, ctx.agent_id) != self._scope
                or ctx.profile_id not in self.bindings.get(self._scope, ()) or ctx.role != 'owner'):
            raise ProviderPermissionDenied('Somente o titular pode configurar as ferramentas deste vínculo.')
        gateway = SimpleNamespace(settings=self.settings, transport=self.transport)
        # Trusted run scope wins over all parameters. SQL rechecks owner membership
        # and organization/agent JWT claims in the same transaction as the write.
        selection = selection | {'p_organization_id': ctx.organization_id, 'p_kind': kind,
                                 'p_actor_id': ctx.actor_id, 'p_agent_id': ctx.agent_id,
                                 'p_profile_id': ctx.profile_id}
        return _preference_rpc(gateway, self._token, rpc, ctx.organization_id, kind, selection, preflight=preflight)

    def __call__(self, organization, agent, actor, profile, *, run_id):
        if (organization, agent) != self._scope or profile not in self.bindings.get(self._scope, ()):
            raise ProviderPermissionDenied('O perfil não está autorizado neste vínculo.')
        try:
            headers = {'apikey': self.settings.supabase_key, 'Authorization': 'Bearer ' + self._token,
                       'Accept': 'application/json'}
            body = {'p_organization_id': organization, 'p_agent_id': agent, 'p_actor_id': actor}
            with httpx.Client(timeout=4, follow_redirects=False, transport=self.transport, trust_env=False) as client:
                with client.stream('POST', self.settings.supabase_url.rstrip('/') + RPC, headers=headers, json=body) as response:
                    if response.status_code != 200:
                        raise ValueError('runtime response status')
                    payload = bytearray()
                    for chunk in response.iter_bytes(chunk_size=4096):
                        payload.extend(chunk)
                        if len(payload) > MAX_RESPONSE:
                            raise ValueError('runtime response limit')
            result = json.loads(payload)
            if result is None:
                raise ProviderPermissionDenied('A conta não tem acesso ao vínculo deste agente.')
            if (not isinstance(result, dict) or
                    (result.get('organization_id'), result.get('agent_id'), result.get('actor_id')) != (organization, agent, actor)
                    or result.get('role') not in READ_ROLES):
                raise ValueError('runtime response scope')
            preferences = parse_tool_preferences(result.get('preferences'), organization)
            return RuntimeContext(organization, actor, result['role'], agent, profile, preferences, run_id)
        except (HTTPException, httpx.HTTPError, ValueError, TypeError, RecursionError):
            raise ProviderUnavailable('Não foi possível conferir as ferramentas e permissões deste espaço.') from None


def _read_preference(ctx, kind):
    if not isinstance(ctx, RuntimeContext) or kind not in ctx.preferences:
        raise ProviderUnavailable('Não foi possível conferir a ferramenta escolhida.')
    return ctx.preferences[kind]


def _connect_adapter(resolve_client, key):
    def build(ctx, preference):
        from backend.tool_providers.external import external_adapters

        client = resolve_client(ctx.organization_id, ctx.agent_id)
        factory = external_adapters(client).get(key) if client is not None else None
        return factory(ctx, preference) if factory is not None else None

    return build


def _native_chat_factories(authority):
    try:
        from backend.tool_providers.native_chat import NativeChatProvider
        from backend.communication_transport import CommunicationClient
    except ModuleNotFoundError as error:
        if error.name not in ('backend.tool_providers.native_chat', 'backend.communication_transport'):
            raise
        return {}

    client = CommunicationClient()

    def connect(ctx, _preference):
        def revalidate():
            fresh = authority(ctx.organization_id, ctx.agent_id, ctx.actor_id, ctx.profile_id, run_id=ctx.run_id)
            if fresh.role != ctx.role or fresh.preferences['communication'].provider != 'doers':
                raise ProviderPermissionDenied('A autorização ou a ferramenta de Comunicação mudou.')
            return NativeChatProvider.actor(fresh)

        return NativeChatProvider(client, revalidate=revalidate)

    return {('communication', 'doers'): connect}


def provider_runtime(database, resolve_client, bindings, *, transport=None, native_adapters=None):
    token = os.environ.get('DOERS_TOOL_RUNTIME_TOKEN')
    if not token:
        return {}
    settings = Settings(mode='supabase', supabase_url=os.environ.get('DOERS_SUPABASE_URL', ''),
                        supabase_key=os.environ.get('DOERS_SUPABASE_PUBLISHABLE_KEY', ''))
    authority = ToolRuntimeAuthority(settings, token, bindings, transport=transport)

    def authorize(ctx, preference):
        return authorize_composio_connection(resolve_client(ctx.organization_id, ctx.agent_id), ctx, preference)

    external = {(kind, provider): _connect_adapter(resolve_client, (kind, provider))
                for kind, providers in PROVIDERS.items() for provider in providers if provider != 'doers'}
    native = native_adapters or {}
    native_factories = {key: factory for key, factory in _native_chat_factories(authority).items() if key not in native}
    closed = {key: {'update_task'} for key in external if key[0] == 'tasks'}
    if ('communication', 'doers') in native_factories:
        closed[('communication', 'doers')] = {'post_message', 'react', 'search_messages'}
    from backend.tool_providers.agent_onboarding import AgentOnboarding

    executor = ProviderExecutor(ProviderRegistry(native, authorize_connection=authorize,
                                                external_adapters=external, native_factories=native_factories,
                                                closed_operations=closed),
                                _read_preference, OperationJournal(database),
                                onboarding=AgentOnboarding(authority, resolve_client))
    return {'provider_executor': executor, 'resolve_provider_context': authority}
