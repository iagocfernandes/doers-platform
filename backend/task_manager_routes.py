"""Authenticated panel boundary for a shared organization task-manager policy."""
from uuid import UUID
from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from backend import integration_capabilities as access
from backend.operations import BrokerError
from backend.platform import failure
from backend.tenant_integrations import PROFILE, browser_boundary


def register_task_manager_routes(app, *, agent_context, member_role, bindings):
    def invoke(request, org, agent, profile, body=None):
        user, token, org, agent = agent_context(request, org, agent)
        role = member_role(user, token, org)
        if not isinstance(profile, str) or not PROFILE.fullmatch(profile):
            raise failure(400, 'profile_required', 'Escolha o perfil do agente.')
        changing = body is not None
        if changing and role != 'owner':
            raise failure(403, 'owner_required', 'Somente o proprietário pode alterar o gestor.')
        client = bindings.integration_configuration_client(org, agent) if bindings and hasattr(bindings, 'integration_configuration_client') else None
        if client is None:
            raise failure(503, 'task_manager_unavailable', 'A política do gestor ainda não está disponível.')
        try:
            policy = client.request('task_manager_policy_get', org, agent, actor_id=user['id'], profile_id=profile)
            if (not isinstance(policy, dict) or any(policy.get(k) != v for k, v in
                    zip(('organization_id', 'agent_id', 'profile_id'), (org, agent, profile))) or
                    policy.get('manager') not in ('doers', 'notion') or type(policy.get('revision')) is not int or
                    type(policy.get('runtime_ready')) is not bool or policy.get('available') is not True):
                raise BrokerError('integration_response_invalid', 503)
            ready = False
            try:
                proof = client.request(access.CAPABILITY_OPERATION, org, agent, actor_id=user['id'], profile_id=profile,
                                       context=access.OFFICE_CHAT, integration_id='notion')
                proof = access.checked_capability(proof, (org, agent, profile), 'notion', access.OFFICE_CHAT)
                ready = (proof['account']['state'] == 'connected' and bool(proof.get('destination')) and
                         {'notion_create_item', 'notion_update_item_status'} <= {row['id'] for row in proof['actions']})
            except BrokerError:
                pass
            if changing:
                if (not isinstance(body, dict) or set(body) != {'manager', 'expected_revision', 'idempotency_key'} or
                        body['manager'] not in ('doers', 'notion') or type(body['expected_revision']) is not int or
                        body['expected_revision'] < 0 or not isinstance(body['idempotency_key'], str) or
                        str(UUID(body['idempotency_key'])) != body['idempotency_key']):
                    raise BrokerError('invalid_change', 400)
                if body['manager'] == 'notion' and not policy['runtime_ready']:
                    raise BrokerError('task_manager_runtime_unavailable', 503)
                if body['manager'] == 'notion' and not ready:
                    raise BrokerError('integration_authorization_required', 409)
                checked = agent_context(request, org, agent, mutate=True)
                if checked[0]['id'] != user['id'] or member_role(checked[0], checked[1], org) != 'owner':
                    raise BrokerError('access_denied', 403)
                policy = client.request('task_manager_policy_set', org, agent, actor_id=user['id'], profile_id=profile,
                                        idempotency_key=body['idempotency_key'], manager=body['manager'],
                                        expected_revision=body['expected_revision'])
                if (not isinstance(policy, dict) or any(policy.get(k) != v for k, v in
                        zip(('organization_id', 'agent_id', 'profile_id'), (org, agent, profile))) or
                        policy.get('manager') != body['manager'] or type(policy.get('revision')) is not int or
                        type(policy.get('runtime_ready')) is not bool):
                    raise BrokerError('integration_response_invalid', 503)
            return {k: policy[k] for k in ('organization_id', 'agent_id', 'profile_id', 'manager', 'revision', 'runtime_ready')} | {
                'read_only': role != 'owner', 'notion_ready': ready}
        except (ValueError, TypeError, KeyError):
            raise failure(400, 'invalid_change', 'Confira a escolha do gestor.') from None
        except BrokerError as exc:
            raise failure(exc.status, exc.code, {
                'stale_revision': 'O gestor mudou. Atualize antes de salvar.',
                'integration_authorization_required': 'Autorize a fonte Notion e as operações neste perfil.',
                'task_manager_runtime_unavailable': 'A política ainda não alcança todos os agentes.',
                'task_manager_policy_busy': 'Aguarde a operação em andamento antes de trocar o gestor.',
            }.get(exc.code, 'Não foi possível confirmar o gestor agora.')) from None

    @app.get('/api/agents/{agent_id}/task-manager')
    async def get_manager(agent_id: str, request: Request, organization_id: str = None, profile_id: str = None):
        browser_boundary(request)
        result = await run_in_threadpool(invoke, request, organization_id, agent_id, profile_id)
        return JSONResponse(result, headers={'Cache-Control': 'no-store'})

    @app.post('/api/agents/{agent_id}/task-manager')
    async def set_manager(agent_id: str, request: Request, organization_id: str = None, profile_id: str = None):
        browser_boundary(request, mutate=True)
        try:
            body = await request.json()
        except (ValueError, UnicodeError):
            raise failure(400, 'invalid_change', 'Confira a escolha do gestor.') from None
        if not isinstance(body, dict):
            raise failure(400, 'invalid_change', 'Confira a escolha do gestor.')
        result = await run_in_threadpool(invoke, request, organization_id, agent_id, profile_id, body)
        return JSONResponse(result, headers={'Cache-Control': 'no-store'})
