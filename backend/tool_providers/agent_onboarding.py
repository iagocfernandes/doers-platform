"""Structured onboarding actions for an authenticated, active Office run."""
from functools import wraps

from fastapi import HTTPException

from backend.operations import BrokerError
from backend.tool_providers.base import ProviderConflict, ProviderNotConnected, ProviderPermissionDenied, ProviderUnavailable


class OnboardingError(ProviderUnavailable):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


def _errors(method):
    @wraps(method)
    def invoke(*args, **kwargs):
        try:
            return method(*args, **kwargs)
        except HTTPException as exc:
            from backend.tool_providers.executor import InvalidOperation

            detail = exc.detail if isinstance(exc.detail, dict) else {}
            # Preserve recovery guidance for an already executed or uncertain write.
            if detail.get('code') in ('tool_verification_uncertain', 'tool_verification_written_preference_changed',
                                      'tool_verification_written_save_pending', 'tool_verification_write_denied',
                                      'tool_destination_selection_expired', 'tool_destination_unavailable',
                                      'tool_connection_rate_limited'):
                raise OnboardingError(detail['code'], detail['message']) from None
            error = {400: InvalidOperation, 403: ProviderPermissionDenied, 409: ProviderConflict}.get(
                exc.status_code, ProviderUnavailable)
            raise error('Não foi possível concluir a configuração. Confira o estado e a revisão antes de repetir.') from None
        except BrokerError as exc:
            from backend.tool_providers.composio import AUTHORIZATION_ERRORS

            if exc.code in AUTHORIZATION_ERRORS:
                raise ProviderNotConnected('Autorize esta ferramenta no perfil da conversa.') from None
            if exc.code == 'tool_destination_cursor_expired':
                raise ProviderConflict('A página expirou. Consulte os destinos sem cursor.') from None
            raise ProviderUnavailable('Não foi possível consultar os destinos autorizados.') from None
    return invoke


class AgentOnboarding:
    def __init__(self, authority, resolve_client):
        self.authority, self.resolve_client = authority, resolve_client

    @staticmethod
    def _scope(ctx, **result):
        return dict(organization_id=ctx.organization_id, agent_id=ctx.agent_id,
                    profile_id=ctx.profile_id, **result)

    def _client(self, ctx):
        client = self.resolve_client(ctx.organization_id, ctx.agent_id)
        if client is None:
            raise ProviderUnavailable('As integrações deste vínculo estão indisponíveis.')
        return client

    @_errors
    def preferences(self, ctx):
        from backend.tool_preferences import _public

        return self._scope(ctx, preferences=[_public(p) for p in ctx.preferences.values()])

    @_errors
    def select(self, ctx, *, kind, provider, expected_updated_at, idempotency_key):
        from backend.tool_preferences import _public, _selection

        selection = _selection(dict(provider=provider, expected_updated_at=expected_updated_at,
                                    idempotency_key=idempotency_key), kind)
        saved = self.authority.preference_rpc(ctx, 'set_organization_tool_runtime_preference', kind, selection)
        return self._scope(ctx, preference=_public(saved))

    @_errors
    def discover(self, ctx, *, kind, provider, scope=None, cursor=None):
        from backend.tool_preferences import _discovery_parameters, _uuid
        from backend.tool_providers.discovery import DISCOVER_OPERATION

        data = dict(provider=provider, scope=scope or {}, cursor=cursor,
                    agent_id=ctx.agent_id, profile_id=ctx.profile_id)
        _discovery_parameters(data, kind)
        if ctx.preferences[kind].provider != provider:
            raise ProviderConflict('A ferramenta escolhida mudou. Consulte as preferências.')
        result = self._client(ctx).request(DISCOVER_OPERATION, ctx.organization_id, ctx.agent_id,
            profile_id=ctx.profile_id, actor_id=ctx.actor_id, integration_id=provider,
            scope=data['scope'], cursor=cursor)
        try:
            if (not isinstance(result, dict) or
                any(result.get(key) != value for key, value in self._scope(ctx).items()) or
                not isinstance(result.get('items'), list)):
                raise ValueError('Invalid scope')
            next_cursor = result['next_cursor']
            if next_cursor is not None:
                _uuid(next_cursor)
            return self._scope(ctx, items=result['items'], next_cursor=next_cursor,
                               account_label=result.get('account_label'))
        except (ValueError, TypeError, KeyError):
            raise ProviderUnavailable('O catálogo não confirmou o contexto solicitado.') from None

    @_errors
    def status(self, ctx, *, kind):
        from backend.tool_preferences import _profile_connection_state

        preference = ctx.preferences[kind]
        state = _profile_connection_state(self._client(ctx), ctx.organization_id, ctx.agent_id,
                                         ctx.profile_id, ctx.actor_id, preference)
        return self._scope(ctx, kind=kind, provider=preference.provider,
                           updated_at=preference.updated_at, connection_state=state)

    @_errors
    def verify(self, ctx, *, kind, provider, expected_updated_at, idempotency_key,
               config, selection_token, confirm_write):
        from backend.tool_preferences import _public, _verification, _verify_with_preflight

        selection = _verification(dict(provider=provider, expected_updated_at=expected_updated_at,
            idempotency_key=idempotency_key, config=config, selection_token=selection_token,
            confirm_write=confirm_write, agent_id=ctx.agent_id, profile_id=ctx.profile_id), kind)
        selection['p_actor_id'] = ctx.actor_id

        def record(proof, *, preflight=False):
            arguments = {key: value for key, value in selection.items() if key != 'p_selection_token'} | proof
            return self.authority.preference_rpc(ctx, 'record_organization_tool_runtime_verification',
                                                 kind, arguments, preflight=preflight)

        saved = _verify_with_preflight(self._client(ctx), ctx.organization_id, selection, record)
        return self._scope(ctx, preference=_public(saved))
