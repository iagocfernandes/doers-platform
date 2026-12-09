"""Resolve a provider in the caller's trusted scope, with no implicit fallback."""
from backend.tool_providers.base import (
    ChatProvider, ProviderContext, ProviderNotConnected, ProviderUnavailable,
    PROVIDERS, TaskProvider, ToolPreference,
)


def connection_state(preference: ToolPreference) -> str:
    if preference.provider == 'doers':
        return 'native'
    if preference.connection_ref and preference.verified_at:
        return 'verified'
    return 'pending'


class ProviderRegistry:
    def __init__(self, adapters: dict[tuple[str, str], TaskProvider | ChatProvider]):
        self.adapters = dict(adapters)

    def resolve(self, ctx: ProviderContext, preference: ToolPreference) -> TaskProvider | ChatProvider:
        if (preference.organization_id != ctx.organization_id or
                preference.provider not in PROVIDERS.get(preference.kind, ())):
            raise ProviderUnavailable('A preferência está indisponível para este espaço.')
        if connection_state(preference) == 'pending':
            raise ProviderNotConnected('Finalize a conexão em Configurações da organização.')
        adapter = self.adapters.get((preference.kind, preference.provider))
        if adapter is None or adapter.provider_id != preference.provider:
            raise ProviderUnavailable('A ferramenta escolhida está indisponível.')
        return adapter
