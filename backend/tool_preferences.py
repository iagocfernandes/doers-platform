"""Organization tool choices persisted by RLS and an owner-only compare-and-set RPC."""
import base64
import json
import re
from dataclasses import asdict
from datetime import datetime
from uuid import UUID

import httpx
from fastapi import HTTPException, Request
from starlette.concurrency import run_in_threadpool

from backend.agent_profiles import PROFILE
from backend.operations import BrokerError
from backend.platform import canonical_id, failure
from backend.tool_providers.composio import (
    AUTHORIZATION_ERRORS, DESTINATION_ERRORS, PREPARE_OPERATION, STATUS_OPERATION, VERIFY_OPERATION,
)
from backend.tool_providers.destination import validate_destination
from backend.tool_providers.discovery import DISCOVER_OPERATION, validate_discovery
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
        if row['verified_at'] is None:
            if row['connection_ref'] is not None or row['config']:
                raise ValueError('unverified destination')
        else:
            _timestamp(row['verified_at'])
            _uuid(row['connection_ref'])
            validate_destination(row['provider'], row['config'])
        _timestamp(row['updated_at'])
        _uuid(row['updated_by'])
        return ToolPreference(**row)
    except (ValueError, TypeError, KeyError):
        raise failure(503, 'tool_preferences_unavailable', 'Não foi possível conferir as ferramentas deste espaço.') from None


def parse_tool_preferences(rows, org_id):
    if not isinstance(rows, list) or len(rows) > len(PROVIDERS):
        raise failure(503, 'tool_preferences_unavailable', 'Não foi possível conferir as ferramentas deste espaço.')
    preferences = {}
    for row in rows:
        preference = _preference(row, org_id)
        if preference.kind in preferences:
            raise failure(503, 'tool_preferences_unavailable', 'Não foi possível conferir as ferramentas deste espaço.')
        preferences[preference.kind] = preference
    return {kind: preferences.get(kind, ToolPreference(org_id, kind)) for kind in PROVIDERS}


def read_tool_preferences(gateway, token, org_id):
    rows = gateway.rows(TABLE, token, {'organization_id': 'eq.' + org_id, 'select': FIELDS})
    return parse_tool_preferences(rows, org_id)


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


def _preference_rpc(gateway, token, rpc, org_id, kind, selection, *, preflight=False):
    settings = gateway.settings
    try:
        with httpx.Client(timeout=8, follow_redirects=False, transport=gateway.transport, trust_env=False) as client:
            response = client.post(settings.supabase_url.rstrip('/') + '/rest/v1/rpc/' + rpc,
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
            if code == '42501' or rpc == 'set_organization_tool_preference' and response.status_code == 403:
                raise failure(403, 'owner_required', 'Somente o titular pode alterar as ferramentas.')
            if rpc == 'set_organization_tool_preference' and response.status_code == 401:
                raise failure(401, 'session_invalid', 'Sua sessão expirou. Entre novamente.')
            raise ValueError('write response')
        if preflight and payload is None:
            return None
        preference = _preference(payload, org_id)
        if preference.kind != kind or preference.provider != selection['p_provider']:
            raise ValueError('write scope')
        return preference
    except (httpx.HTTPError, httpx.InvalidURL, ValueError):
        raise failure(503, 'tool_preferences_unavailable', 'Não foi possível confirmar a escolha. Tente salvar novamente.') from None


def _write(gateway, token, org_id, kind, selection):
    return _preference_rpc(gateway, token, 'set_organization_tool_preference', org_id, kind, selection)


def _public(preference):
    data = asdict(preference)
    del data['connection_ref']
    return {**data, 'connection_state': connection_state(preference)}


def _verifier_token(token):
    if not isinstance(token, str) or len(token) > 8192 or not re.fullmatch(r'[A-Za-z0-9_-]+[.][A-Za-z0-9_-]+[.][A-Za-z0-9_-]+', token):
        return False
    try:
        payload = token.split('.')[1]
        claims = json.loads(base64.urlsafe_b64decode(payload + '=' * (-len(payload) % 4)))
        return isinstance(claims, dict) and claims.get('role') == 'doers_tool_verifier'
    except ValueError:
        return False


def _verification(data, kind):
    try:
        fields = {'provider', 'expected_updated_at', 'idempotency_key', 'config',
                  'agent_id', 'profile_id', 'confirm_write', 'selection_token'}
        if not isinstance(data, dict) or data.keys() != fields or data['confirm_write'] is not True:
            raise ValueError('confirmation')
        provider = data['provider']
        if provider == 'doers' or provider not in PROVIDERS[kind]:
            raise ValueError('provider')
        validate_destination(provider, data['config'])
        if provider == 'slack' and 'team_id' not in data['config']:
            raise ValueError('workspace')
        _timestamp(data['expected_updated_at'])
        _uuid(data['idempotency_key'])
        _uuid(data['agent_id'])
        _uuid(data['selection_token'])
        if not isinstance(data['profile_id'], str) or not PROFILE.fullmatch(data['profile_id']):
            raise ValueError('profile')
    except (ValueError, TypeError):
        raise failure(400, 'invalid_tool_destination', 'Confira o destino e confirme a gravação de teste.') from None
    return {f'p_{key}': value for key, value in data.items() if key != 'confirm_write'}


def _prove_destination(client, org_id, selection, *, prepare=False):
    agent_id, profile_id = selection['p_agent_id'], selection['p_profile_id']
    try:
        operation = PREPARE_OPERATION if prepare else VERIFY_OPERATION
        data = client.request(operation, org_id, agent_id, profile_id=profile_id,
                              actor_id=selection['p_actor_id'], integration_id=selection['p_provider'],
                              idempotency_key=selection['p_idempotency_key'], config=selection['p_config'],
                              selection_token=selection['p_selection_token'],
                              expected_updated_at=selection['p_expected_updated_at'])
        if (not isinstance(data, dict) or
                tuple(data.get(key) for key in ('organization_id', 'agent_id', 'profile_id'))
                != (org_id, agent_id, profile_id)):
            raise ValueError('scope')
        reference = _uuid(data['connection_ref'])
        if prepare and data['verified_at'] is None:
            return None
        return {'p_connection_ref': reference, 'p_verified_at': _timestamp(data['verified_at'])}
    except BrokerError as error:
        if error.code in ('integration_not_connected', 'integration_authorization_required', 'integration_access_denied'):
            raise failure(409, 'tool_connection_required', 'Autorize esta ferramenta neste perfil antes de verificar.') from None
        if error.code in DESTINATION_ERRORS:
            raise failure(409, 'tool_destination_unavailable', 'Confira o destino, os campos e as permissões da conexão.') from None
        if error.code == 'tool_destination_selection_expired':
            raise failure(409, error.code, 'Recarregue o catálogo e selecione o destino novamente.') from None
        if error.code == 'tool_verification_write_denied':
            raise failure(409, error.code, 'O serviço recusou a gravação de teste. Confira as permissões e tente novamente.') from None
        if error.code == 'tool_connection_rate_limited':
            raise failure(429, error.code, 'O serviço limitou as consultas. Aguarde antes de tentar novamente.') from None
        if error.code == 'tool_verification_uncertain':
            raise failure(409, error.code, 'Confira se a gravação de teste apareceu no destino antes de iniciar outra verificação.') from None
        if error.code == 'idempotency_conflict':
            raise failure(409, error.code, 'Inicie uma nova verificação para este destino.') from None
        if not prepare:
            raise failure(409, 'tool_verification_uncertain', 'Confira se a gravação de teste apareceu no destino antes de iniciar outra verificação.') from None
        raise failure(503, 'tool_verification_unavailable', 'Não foi possível consultar o destino para verificar o acesso.') from None
    except (ValueError, TypeError, KeyError):
        if not prepare:
            raise failure(409, 'tool_verification_uncertain', 'Confira se a gravação de teste apareceu no destino antes de iniciar outra verificação.') from None
        raise failure(503, 'tool_verification_unavailable', 'A conexão retornou uma prova indisponível.') from None


def _verify_with_preflight(client, org_id, selection, record):
    pending = {'p_connection_ref': None, 'p_verified_at': None}
    saved = record(pending, preflight=True)
    if saved is not None:
        return saved
    proof = _prove_destination(client, org_id, selection, prepare=True)
    if proof is None:
        # The provider read can take several seconds. Recheck the CAS immediately before dispatching the write.
        saved = record(pending, preflight=True)
        if saved is not None:
            return saved
        proof = _prove_destination(client, org_id, selection)
    try:
        return record(proof)
    except HTTPException as error:
        if error.status_code in (403, 409):
            raise failure(409, 'tool_verification_written_preference_changed',
                          'A gravação de teste foi feita, mas a escolha ou sua autorização mudou. Confira o destino e a configuração atual.') from None
        raise failure(503, 'tool_verification_written_save_pending',
                      'A gravação de teste foi feita. Tente novamente para salvar a verificação com a mesma chave.') from None


def _discovery_parameters(data, kind):
    try:
        if not isinstance(data, dict) or data.keys() - {'provider', 'agent_id', 'profile_id', 'scope', 'cursor'}:
            raise ValueError('discovery')
        provider = data['provider']
        if provider == 'doers' or provider not in PROVIDERS[kind]:
            raise ValueError('provider')
        scope, cursor = data.get('scope', {}), data.get('cursor')
        validate_discovery(provider, scope, cursor)
        agent_id, profile_id = _uuid(data['agent_id']), data['profile_id']
        if not isinstance(profile_id, str) or not PROFILE.fullmatch(profile_id):
            raise ValueError('profile')
        return provider, agent_id, profile_id, scope, cursor
    except (KeyError, TypeError, ValueError):
        raise failure(400, 'invalid_tool_destination', 'Confira o destino selecionado.') from None


def _profile_connection_state(client, org_id, agent_id, profile_id, actor, preference):
    state = connection_state(preference)
    if state != 'verified':
        return state
    if client is None:
        return 'unavailable'
    try:
        data = client.request(STATUS_OPERATION, org_id, agent_id, profile_id=profile_id, actor_id=actor,
                              integration_id=preference.provider, connection_ref=preference.connection_ref,
                              config=preference.config, verified_at=preference.verified_at)
        identity = dict(organization_id=org_id, agent_id=agent_id, profile_id=profile_id)
        if data == dict(identity, authorized=True):
            return state
        if data == dict(identity, authorized=False):
            return 'reconnect'
    except BrokerError as error:
        if error.code in AUTHORIZATION_ERRORS or error.code in ('not_found', 'profile_unsupported'):
            return 'reconnect'
        if error.code == 'tool_connection_rate_limited':
            return 'rate_limited'
    return 'unavailable'


def register_tool_preference_routes(app, identity, gateway, agent_context, invoke, bindings=None):
    def membership(request, organization_id):
        user, token = identity(request)
        org_id = canonical_id(organization_id)
        roles = {row.get('role') for row in gateway.memberships(user, token, org_id)
                 if row.get('organization_id') == org_id}
        role = next((role for role in ('owner', 'operator', 'viewer') if role in roles), None)
        if role is None:
            raise failure(404, 'not_found', 'Recurso não disponível para esta conta.')
        return user, token, org_id, role

    @app.get('/api/organization/tool-preferences')
    def list_preferences(request: Request, organization_id: str):
        _user, token, org_id, role = membership(request, organization_id)
        return {'organization_id': org_id, 'role': role, 'preferences': [
            _public(preference) for preference in read_tool_preferences(gateway, token, org_id).values()
        ]}

    @app.put('/api/organization/tool-preferences/{kind}')
    async def set_preference(request: Request, organization_id: str, kind: str):
        _user, token, org_id, role = await run_in_threadpool(membership, request, organization_id)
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

    def require_profile(org_id, scoped_id, profile_id):
        if not PROFILE.fullmatch(profile_id):
            raise failure(404, 'not_found', 'Perfil indisponível neste espaço.')
        registry = invoke('profiles_list', org_id, scoped_id)
        profiles = registry.get('profiles') if isinstance(registry, dict) else None
        if not isinstance(profiles, list) or any(not isinstance(profile, dict) for profile in profiles):
            raise failure(503, 'agent_profiles_unavailable', 'Não foi possível consultar os perfis deste espaço.')
        if not any(profile.get('id') == profile_id for profile in profiles):
            raise failure(404, 'not_found', 'Perfil indisponível neste espaço.')

    def integration_client(org_id, agent_id):
        client = bindings.integration_configuration_client(org_id, agent_id) if hasattr(bindings, 'integration_configuration_client') else None
        if client is None and hasattr(bindings, 'integration_client'):
            client = bindings.integration_client(org_id, agent_id)
        return client

    def owner_tool(request, organization_id, kind):
        user, token, org_id, role = membership(request, organization_id)
        if role != 'owner':
            raise failure(403, 'owner_required', 'Somente o titular pode alterar as ferramentas.')
        if kind not in PROVIDERS:
            raise failure(404, 'not_found', 'Tipo de ferramenta indisponível.')
        return user, token, org_id

    def check_scope(request, org_id, agent_id, profile_id):
        _user, _token, agent_org, scoped_id = agent_context(request, org_id, agent_id)
        if (agent_org, scoped_id) != (org_id, agent_id):
            raise failure(404, 'not_found', 'Perfil indisponível neste espaço.')
        require_profile(org_id, scoped_id, profile_id)

    @app.get('/api/agents/{agent_id}/tool-preferences')
    def agent_preferences(request: Request, agent_id: str, organization_id: str, profile_id: str):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        require_profile(org_id, scoped_id, profile_id)
        return {'organization_id': org_id, 'agent_id': scoped_id, 'profile_id': profile_id, 'preferences': [
            dict(kind=preference.kind, provider=preference.provider, updated_at=preference.updated_at,
                 connection_state=_profile_connection_state(integration_client(org_id, scoped_id), org_id,
                                                             scoped_id, profile_id, user['id'], preference))
            for preference in read_tool_preferences(gateway, token, org_id).values()
        ]}

    def discover_destinations(request, organization_id, kind, data):
        user, token, org_id = owner_tool(request, organization_id, kind)
        provider, agent_id, profile_id, scope, cursor = _discovery_parameters(data, kind)
        check_scope(request, org_id, agent_id, profile_id)
        if read_tool_preferences(gateway, token, org_id)[kind].provider != provider:
            raise failure(409, 'tool_preference_changed', 'Outra edição mudou esta escolha. Recarregue a ferramenta ativa.')
        client = integration_client(org_id, agent_id)
        if client is not None:
            try:
                data = client.request(DISCOVER_OPERATION, org_id, agent_id, profile_id=profile_id,
                                      actor_id=user['id'], integration_id=provider, scope=scope, cursor=cursor)
                if (tuple(data.get(key) for key in ('organization_id', 'agent_id', 'profile_id'))
                        == (org_id, agent_id, profile_id) and isinstance(data.get('items'), list)):
                    next_cursor = data['next_cursor']
                    if next_cursor is not None:
                        _uuid(next_cursor)
                    label = data.get('account_label')
                    return {'items': data['items'], 'next_cursor': next_cursor,
                            **({'account_label': label} if isinstance(label, str) else {})}
            except BrokerError as error:
                if error.code in AUTHORIZATION_ERRORS:
                    raise failure(409, 'tool_connection_required', 'Autorize esta ferramenta neste perfil para ver os destinos.') from None
                if error.code in DESTINATION_ERRORS:
                    raise failure(409, 'tool_destination_unavailable', 'Confira se a conexão tem acesso a este destino.') from None
                if error.code == 'tool_destination_cursor_expired':
                    raise failure(409, error.code, 'A página expirou. Recarregue a lista de destinos.') from None
                if error.code == 'tool_connection_rate_limited':
                    raise failure(429, error.code, 'O serviço limitou as consultas. Aguarde antes de tentar novamente.') from None
            except (TypeError, ValueError, KeyError, AttributeError):
                pass
        raise failure(503, 'tool_destinations_unavailable', 'Não foi possível consultar os destinos. Tente novamente.')

    @app.post('/api/organization/tool-preferences/{kind}/discover')
    async def discover_preference(request: Request, organization_id: str, kind: str):
        try:
            data = json.loads(await request.body())
        except (ValueError, TypeError):
            raise failure(400, 'invalid_tool_destination', 'Confira o destino selecionado.') from None
        return await run_in_threadpool(discover_destinations, request, organization_id, kind, data)

    @app.get('/api/organization/tool-preferences/{kind}/status')
    def preference_status(request: Request, organization_id: str, kind: str, agent_id: str, profile_id: str):
        user, token, org_id = owner_tool(request, organization_id, kind)
        agent_id = canonical_id(agent_id)
        check_scope(request, org_id, agent_id, profile_id)
        preference = read_tool_preferences(gateway, token, org_id)[kind]
        state = _profile_connection_state(integration_client(org_id, agent_id), org_id, agent_id,
                                          profile_id, user['id'], preference)
        if state == 'unavailable':
            raise failure(503, 'tool_connection_unavailable', 'Não foi possível conferir esta conexão. Tente novamente.')
        if state == 'rate_limited':
            raise failure(429, 'tool_connection_rate_limited', 'O serviço limitou as consultas. Aguarde antes de tentar novamente.')
        return dict(organization_id=org_id, agent_id=agent_id, profile_id=profile_id, provider=preference.provider,
                    updated_at=preference.updated_at, connection_state='verification_pending' if state == 'pending' else state)

    def verify_destination(request, organization_id, kind, data):
        user, _token, org_id = owner_tool(request, organization_id, kind)
        selection = _verification(data, kind)
        agent_id = selection['p_agent_id']
        check_scope(request, org_id, agent_id, selection['p_profile_id'])
        client = integration_client(org_id, agent_id)
        verifier = gateway.settings.tool_verification_token
        if client is None or not _verifier_token(verifier):
            raise failure(503, 'tool_verification_unavailable', 'A verificação de destinos ainda está indisponível neste espaço.')
        selection['p_actor_id'] = user['id']
        params = {key: value for key, value in selection.items() if key != 'p_selection_token'}

        def record(proof, *, preflight=False):
            return _preference_rpc(gateway, verifier, 'record_organization_tool_verification',
                                   org_id, kind, params | proof, preflight=preflight)

        saved = _verify_with_preflight(client, org_id, selection, record)
        return {'preference': _public(saved)}

    @app.post('/api/organization/tool-preferences/{kind}/verify')
    async def verify_preference(request: Request, organization_id: str, kind: str):
        try:
            data = json.loads(await request.body())
        except (ValueError, TypeError):
            raise failure(400, 'invalid_tool_destination', 'Confira o destino selecionado.') from None
        return await run_in_threadpool(verify_destination, request, organization_id, kind, data)


def tasks_provider_for_turn(gateway, token, org_id):
    """Use the task choice only after the Office request verifies its session and membership."""
    try:
        return read_tool_preferences(gateway, token, org_id)['tasks'].provider
    except HTTPException:
        # A failure confined to this table limits the turn's task operations.
        return 'unavailable'
