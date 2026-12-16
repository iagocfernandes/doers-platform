"""Resolve a provider in the caller's trusted scope, with no implicit fallback."""
from backend.tool_providers.base import (
    ChatProvider, ProviderContext, ProviderNotConnected, ProviderPermissionDenied, ProviderUnavailable,
    PROVIDERS, TaskProvider, ToolPreference,
)


def connection_state(preference: ToolPreference) -> str:
    if preference.provider == 'doers':
        return 'native'
    if preference.connection_ref and preference.verified_at:
        return 'verified'
    return 'pending'


class ProviderRegistry:
    def __init__(self, adapters: dict[tuple[str, str], TaskProvider | ChatProvider], *,
                 authorize_connection=None, external_adapters=None, native_factories=None, closed_operations=None):
        self.adapters = dict(adapters)
        self.authorize_connection = authorize_connection
        self.external_adapters = dict(external_adapters or {})
        self.native_factories = dict(native_factories or {})
        self.closed_operations = dict(closed_operations or {})

    def supports(self, preference, method):
        key = (preference.kind, preference.provider)
        if method in self.closed_operations.get(key, ()):
            return False
        factories = self.native_factories if preference.provider == 'doers' else self.external_adapters
        return key in factories or callable(getattr(self.adapters.get(key), method, None))

    def resolve(self, ctx: ProviderContext, preference: ToolPreference) -> TaskProvider | ChatProvider:
        if (preference.organization_id != ctx.organization_id or
                preference.provider not in PROVIDERS.get(preference.kind, ())):
            raise ProviderUnavailable('A preferência está indisponível para este espaço.')
        if connection_state(preference) == 'pending':
            raise ProviderNotConnected('Finalize a conexão em Configurações da organização.')
        key = (preference.kind, preference.provider)
        adapter = self.adapters.get(key)
        if preference.provider != 'doers':
            if not ctx.agent_id or not ctx.profile_id:
                raise ProviderPermissionDenied('Informe o agente e o perfil autorizados para esta conexão.')
            if self.authorize_connection is None:
                raise ProviderUnavailable('Não foi possível conferir a autorização desta conexão.')
            if self.authorize_connection(ctx, preference) is not True:
                raise ProviderPermissionDenied('Esta conexão não está autorizada para o perfil selecionado.')
        factories = self.native_factories if preference.provider == 'doers' else self.external_adapters
        factory = factories.get(key)
        if factory is not None:
            adapter = factory(ctx, preference)
        if getattr(adapter, 'provider_id', None) != preference.provider:
            raise ProviderUnavailable('A ferramenta escolhida está indisponível.')
        return adapter
