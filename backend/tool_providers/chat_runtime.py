"""Read-only Communication binding for the onboarding runtime authority contract.

The RPC and restricted role are owned by the onboarding branch. Missing runtime
configuration or an unavailable RPC never implies a native provider preference.
"""
import base64
from dataclasses import dataclass, field
from datetime import datetime
import json
import os
import re
from uuid import UUID

import httpx

from backend.platform import Settings
from backend.tool_providers.base import (
    PROVIDERS, ProviderContext, ProviderPermissionDenied, ProviderUnavailable, ToolPreference,
)

RPC = '/rest/v1/rpc/resolve_organization_tool_runtime'
MAX_RESPONSE = 32768


@dataclass(frozen=True)
class RuntimeContext(ProviderContext):
    preferences: dict = field(default_factory=dict, repr=False)
    run_id: str | None = field(default=None, repr=False)


def parse_preferences(rows, organization):
    """Validate the shared onboarding DTO; only an absent row defaults to native."""
    if not isinstance(rows, list) or len(rows) > len(PROVIDERS):
        raise ValueError('Invalid preferences')
    preferences = {}
    for row in rows:
        if not isinstance(row, dict) or not {'organization_id', 'kind', 'provider', 'config', 'connection_ref', 'verified_at'} <= row.keys():
            raise ValueError('Invalid preference')
        preference = ToolPreference(**row)
        if (preference.organization_id != organization or preference.kind in preferences or
                preference.provider not in PROVIDERS.get(preference.kind, ()) or not isinstance(preference.config, dict)):
            raise ValueError('Invalid preference scope')
        if preference.verified_at is None:
            if preference.connection_ref is not None or preference.config:
                raise ValueError('Unverified preference')
        else:
            if (not isinstance(preference.connection_ref, str) or
                    str(UUID(preference.connection_ref)) != preference.connection_ref or
                    not isinstance(preference.verified_at, str) or
                    datetime.fromisoformat(preference.verified_at).utcoffset() is None):
                raise ValueError('Invalid connection evidence')
        preferences[preference.kind] = preference
    return {kind: preferences.get(kind, ToolPreference(organization, kind)) for kind in PROVIDERS}


class ToolRuntimeAuthority:
    """Same scoped, read-only RPC used by onboarding; no service-role fallback."""
    def __init__(self, settings, token, bindings, *, transport=None):
        if not settings.configured or settings.mode != 'supabase':
            raise ValueError('Invalid runtime configuration')
        if (not isinstance(token, str) or len(token) > 8192 or
                not re.fullmatch(r'[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+', token)):
            raise ValueError('Invalid runtime token')
        encoded = token.split('.')[1]
        claims = json.loads(base64.urlsafe_b64decode(encoded + '=' * (-len(encoded) % 4)))
        if not isinstance(claims, dict) or claims.get('role') != 'doers_tool_runtime':
            raise ValueError('Invalid runtime role')
        scope = (claims.get('organization_id'), claims.get('agent_id'))
        if (not all(isinstance(item, str) and str(UUID(item)) == item for item in scope) or scope not in bindings):
            raise ValueError('Invalid runtime scope')
        self.settings, self._token, self._scope = settings, token, scope
        self.bindings, self.transport = bindings, transport

    def __call__(self, organization, agent, actor, profile, *, run_id):
        if (organization, agent) != self._scope or profile not in self.bindings.get((organization, agent), ()):
            raise ProviderPermissionDenied('O perfil não está autorizado neste vínculo.')
        try:
            headers = {'apikey': self.settings.supabase_key, 'Authorization': 'Bearer ' + self._token,
                       'Accept': 'application/json'}
            body = {'p_organization_id': organization, 'p_agent_id': agent, 'p_actor_id': actor}
            with httpx.Client(timeout=4, follow_redirects=False, transport=self.transport, trust_env=False) as client:
                with client.stream('POST', self.settings.supabase_url.rstrip('/') + RPC, headers=headers, json=body) as response:
                    if response.status_code != 200:
                        raise ValueError('Runtime unavailable')
                    payload = bytearray()
                    for chunk in response.iter_bytes(chunk_size=4096):
                        payload.extend(chunk)
                        if len(payload) > MAX_RESPONSE:
                            raise ValueError('Runtime response limit')
            result = json.loads(payload)
            if result is None:
                raise ProviderPermissionDenied('A conta não tem acesso ao vínculo deste agente.')
            if (not isinstance(result, dict) or
                    (result.get('organization_id'), result.get('agent_id'), result.get('actor_id')) != (organization, agent, actor) or
                    result.get('role') not in ('owner', 'operator', 'viewer')):
                raise ValueError('Invalid authority scope')
            preferences = parse_preferences(result.get('preferences'), organization)
            return RuntimeContext(organization, actor, result['role'], agent, profile, preferences, run_id)
        except (httpx.HTTPError, ValueError, TypeError, RecursionError):
            raise ProviderUnavailable('Não foi possível conferir as ferramentas e permissões deste espaço.') from None


def chat_runtime(bindings, *, transport=None, client=None):
    token = os.environ.get('DOERS_TOOL_RUNTIME_TOKEN')
    if not token:
        return {}
    from backend.communication_transport import CommunicationClient
    settings = Settings(mode='supabase', supabase_url=os.environ.get('DOERS_SUPABASE_URL', ''),
                        supabase_key=os.environ.get('DOERS_SUPABASE_PUBLISHABLE_KEY', ''))
    return {'chat_authority': ToolRuntimeAuthority(settings, token, bindings, transport=transport),
            'chat_client': client or CommunicationClient()}
