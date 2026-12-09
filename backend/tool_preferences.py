"""Organization tool choices persisted by RLS and an owner-only compare-and-set RPC."""
import json
from dataclasses import asdict
from datetime import datetime
from uuid import UUID

import httpx
from fastapi import HTTPException, Request
from starlette.concurrency import run_in_threadpool

from backend.agent_profiles import PROFILE
from backend.platform import canonical_id, failure
from backend.tool_providers.base import PROVIDERS, ToolPreference
from backend.tool_providers.registry import connection_state

TABLE = 'organization_tool_preferences'
FIELDS = 'organization_id,kind,provider,config,connection_ref,verified_at,updated_by,updated_at'


def _timestamp(value):
    if not isinstance(value, str) or not 20 <= len(value) <= 40 or 'T' not in value:
        raise ValueError('timestamp')
    if datetime.fromisoformat(value).utcoffset() is None:
        raise ValueError('timezone')
    return value


def _uuid(value):
    if not isinstance(value, str) or str(UUID(value)) != value:
        raise ValueError('UUID')
    return value


def _preference(row, org_id):
    try:
        row = {field: row[field] for field in FIELDS.split(',')}
        if (row['organization_id'] != org_id or row['provider'] not in PROVIDERS[row['kind']]
                or not isinstance(row['config'], dict)):
            raise ValueError('preference')
        if row['connection_ref'] is not None and not isinstance(row['connection_ref'], str):
            raise ValueError('connection')
        if row['verified_at'] is not None:
            _timestamp(row['verified_at'])
        _timestamp(row['updated_at'])
        _uuid(row['updated_by'])
        return ToolPreference(**row)
    except (ValueError, TypeError, KeyError):
        raise failure(503, 'tool_preferences_unavailable', 'Não foi possível conferir as ferramentas deste espaço.') from None


def read_tool_preferences(gateway, token, org_id):
    rows = gateway.rows(TABLE, token, {'organization_id': 'eq.' + org_id, 'select': FIELDS})
    preferences = {}
    for row in rows:
        preference = _preference(row, org_id)
        if preference.kind in preferences:
            raise failure(503, 'tool_preferences_unavailable', 'Não foi possível conferir as ferramentas deste espaço.')
        preferences[preference.kind] = preference
    return {kind: preferences.get(kind, ToolPreference(org_id, kind)) for kind in PROVIDERS}


def _selection(data, kind):
    try:
        if not isinstance(data, dict) or set(data) != {'provider', 'expected_updated_at', 'idempotency_key'}:
            raise ValueError('selection')
        if data['provider'] not in PROVIDERS[kind]:
            raise ValueError('provider')
        if data['expected_updated_at'] is not None:
            _timestamp(data['expected_updated_at'])
        _uuid(data['idempotency_key'])
    except (ValueError, TypeError):
        raise failure(400, 'invalid_tool_preference', 'Confira a ferramenta selecionada e tente novamente.') from None
    return {f'p_{key}': value for key, value in data.items()}


def _write(gateway, token, org_id, kind, selection):
    settings = gateway.settings
    try:
        with httpx.Client(timeout=8, follow_redirects=False, transport=gateway.transport, trust_env=False) as client:
            response = client.post(settings.supabase_url.rstrip('/') + '/rest/v1/rpc/set_organization_tool_preference',
                                   headers={'apikey': settings.supabase_key, 'Authorization': 'Bearer ' + token,
                                            'Accept': 'application/json'},
                                   json={'p_organization_id': org_id, 'p_kind': kind, **selection})
        if len(response.content) > 32768:
            raise ValueError('response size')
        payload = response.json()
        if response.status_code != 200:
            code = payload.get('code') if isinstance(payload, dict) else None
            if code in ('40001', '23505', 'PT409') or response.status_code == 409:
                raise failure(409, 'tool_preference_changed', 'Outra edição mudou esta escolha. Confira a versão atual antes de salvar.')
            if code == '42501' or response.status_code == 403:
                raise failure(403, 'owner_required', 'Somente o titular pode alterar as ferramentas.')
            if response.status_code == 401:
                raise failure(401, 'session_invalid', 'Sua sessão expirou. Entre novamente.')
            raise ValueError('write response')
        preference = _preference(payload, org_id)
        if preference.kind != kind or preference.provider != selection['p_provider']:
            raise ValueError('write scope')
        return preference
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        raise failure(503, 'tool_preferences_unavailable', 'Não foi possível confirmar a escolha. Tente salvar novamente.') from None


def _public(preference):
    return {**asdict(preference), 'connection_state': connection_state(preference)}


def register_tool_preference_routes(app, identity, gateway, agent_context, invoke):
    def membership(request, organization_id):
        user, token = identity(request)
        org_id = canonical_id(organization_id)
        roles = {row.get('role') for row in gateway.memberships(user, token, org_id)
                 if row.get('organization_id') == org_id}
        role = next((role for role in ('owner', 'operator', 'viewer') if role in roles), None)
        if role is None:
            raise failure(404, 'not_found', 'Recurso não disponível para esta conta.')
        return token, org_id, role

    @app.get('/api/organization/tool-preferences')
    def list_preferences(request: Request, organization_id: str):
        token, org_id, role = membership(request, organization_id)
        return {'organization_id': org_id, 'role': role, 'preferences': [
            _public(preference) for preference in read_tool_preferences(gateway, token, org_id).values()
        ]}

    @app.put('/api/organization/tool-preferences/{kind}')
    async def set_preference(request: Request, organization_id: str, kind: str):
        token, org_id, role = await run_in_threadpool(membership, request, organization_id)
        if role != 'owner':
            raise failure(403, 'owner_required', 'Somente o titular pode alterar as ferramentas.')
        if kind not in PROVIDERS:
            raise failure(404, 'not_found', 'Tipo de ferramenta indisponível.')
        try:
            data = json.loads(await request.body())
        except (ValueError, TypeError):
            raise failure(400, 'invalid_tool_preference', 'Confira a ferramenta selecionada e tente novamente.') from None
        preference = await run_in_threadpool(_write, gateway, token, org_id, kind, _selection(data, kind))
        return {'preference': _public(preference)}

    @app.get('/api/agents/{agent_id}/tool-preferences')
    def agent_preferences(request: Request, agent_id: str, organization_id: str, profile_id: str):
        _user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        if not PROFILE.fullmatch(profile_id):
            raise failure(404, 'not_found', 'Perfil indisponível neste espaço.')
        registry = invoke('profiles_list', org_id, scoped_id)
        profiles = registry.get('profiles') if isinstance(registry, dict) else None
        if not isinstance(profiles, list) or any(not isinstance(profile, dict) for profile in profiles):
            raise failure(503, 'agent_profiles_unavailable', 'Não foi possível consultar os perfis deste espaço.')
        if not any(profile.get('id') == profile_id for profile in profiles):
            raise failure(404, 'not_found', 'Perfil indisponível neste espaço.')
        return {'organization_id': org_id, 'agent_id': scoped_id, 'profile_id': profile_id, 'preferences': [
            {key: value for key, value in _public(preference).items()
             if key in ('kind', 'provider', 'connection_state', 'updated_at')}
            for preference in read_tool_preferences(gateway, token, org_id).values()
        ]}


def tasks_provider_for_turn(gateway, token, org_id):
    """The automatic Office task workflow needs a current, trusted choice."""
    try:
        return read_tool_preferences(gateway, token, org_id)['tasks'].provider
    except HTTPException as exc:
        if exc.status_code < 500:
            raise
        return 'unavailable'
