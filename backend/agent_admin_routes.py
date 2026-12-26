"""Authenticated HTTP surface for agent administration.

Each route validates the body at the edge, requires owner/operator, preserves the
selected Hermes profile and forwards one bounded broker verb. No paths, shell or
native configuration ever cross this boundary.
"""
from typing import Optional
from uuid import UUID

from fastapi import Request
from starlette.concurrency import run_in_threadpool

from backend.agent_admin import (PROCESS_ID, validate_process_activation, validate_routine_create,
                                 validate_routine_remove)
from backend.agent_learnings import ENTRY_ID, SKILL_NAME, validate_learning_action
from backend.official_rules import validate_rule_action
from backend.memory_view import NODE_ID, SECTIONS as MEMORY_SECTIONS
from backend.operations import JOB_ID
from backend.platform import failure


def validate_memory_add(body):
    if (not isinstance(body, dict) or set(body) != {'section', 'text', 'idempotency_key'} or
            body['section'] not in MEMORY_SECTIONS or not isinstance(body['text'], str) or
            not 1 <= len(body['text'].strip()) <= 12000 or str(UUID(body['idempotency_key'])) != body['idempotency_key']):
        raise ValueError('body')
    return body


def validate_memory_remove(body, node_id):
    if (not isinstance(body, dict) or set(body) != {'revision', 'idempotency_key'} or
            not NODE_ID.fullmatch(node_id) or body['revision'] != node_id or
            str(UUID(body['idempotency_key'])) != body['idempotency_key']):
        raise ValueError('body')
    return body


def require_process_scope(data, org_id, agent_id, profile_id):
    # scoped_capabilities stamps the authenticated binding; check the original first.
    expected = (org_id, agent_id, 'default' if profile_id is None else profile_id)
    if not isinstance(data, dict) or (
            data.get('organization_id'), data.get('agent_id'), data.get('profile_id')) != expected:
        raise failure(503, 'profile_unavailable', 'O serviço não confirmou os processos deste agente.')


def register_agent_admin_routes(app, *, agent_context, member_role, scoped_capabilities, invoke):
    async def command(request, agent_id, organization_id, profile_id, operation, validate, message, **kwargs):
        user, token, org_id, scoped_id = await run_in_threadpool(agent_context, request, organization_id, agent_id, True)
        try:
            body = validate(await request.json())
        except (ValueError, TypeError, AttributeError, KeyError):
            raise failure(400, 'invalid_change', message) from None
        options = {'profile_id': profile_id} if profile_id is not None else {}
        data = await run_in_threadpool(invoke, operation, org_id, scoped_id, actor_id=user['id'], change=body, **kwargs, **options)
        if operation == 'process_activation':
            require_process_scope(data, org_id, scoped_id, profile_id)
        role = await run_in_threadpool(member_role, user, token, org_id)
        return scoped_capabilities(data, role, org_id, scoped_id)

    @app.post('/api/agents/{agent_id}/memory')
    async def memory_add(agent_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        return await command(request, agent_id, organization_id, profile_id, 'memory_add', validate_memory_add,
                             'Confira o texto e o tipo da informação antes de salvar.')

    @app.post('/api/agents/{agent_id}/memory/{node_id}/remove')
    async def memory_remove(agent_id: str, node_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        return await command(request, agent_id, organization_id, profile_id, 'memory_remove',
                             lambda body: validate_memory_remove(body, node_id),
                             'Atualize a memória antes de remover esta informação.', node_id=node_id)

    @app.post('/api/agents/{agent_id}/routines')
    async def routine_create(agent_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        return await command(request, agent_id, organization_id, profile_id, 'routine_create', validate_routine_create,
                             'Confira nome, instrução e horário da rotina. Não inclua senhas ou chaves na instrução.')

    @app.post('/api/agents/{agent_id}/routines/{job_id}/remove')
    async def routine_remove(agent_id: str, job_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        if not JOB_ID.fullmatch(job_id):
            raise failure(400, 'invalid_change', 'Esta rotina não pode ser identificada.')
        return await command(request, agent_id, organization_id, profile_id, 'routine_remove', validate_routine_remove,
                             'Atualize as rotinas antes de excluir.', job_id=job_id)

    @app.post('/api/agents/{agent_id}/processes/{process_id}/activation')
    async def process_activation(agent_id: str, process_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        if (not PROCESS_ID.fullmatch(process_id) or not profile_id or not profile_id.strip() or
                len(request.query_params.getlist('profile_id')) != 1 or
                len(request.query_params.getlist('organization_id')) != 1):
            raise failure(400, 'invalid_change', 'Este processo não pode ser identificado.')
        return await command(request, agent_id, organization_id, profile_id, 'process_activation', validate_process_activation,
                             'Atualize os processos antes de alterar a ativação.', process_id=process_id)

    def learning_view(data, user, token, org_id, scoped_id, profile_id):
        require_process_scope(data, org_id, scoped_id, profile_id)
        for item in data.get('learnings', []):
            # The panel says whether it was you; it never sends a colleague's account id.
            actor = item.pop('actor', None)
            item['by'] = None if actor is None else 'you' if actor == user['id'] else 'colleague'
        return scoped_capabilities(data, member_role(user, token, org_id), org_id, scoped_id)

    @app.get('/api/agents/{agent_id}/learnings')
    def learnings(agent_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        options = {'profile_id': profile_id} if profile_id is not None else {}
        return learning_view(invoke('learnings', org_id, scoped_id, **options), user, token, org_id, scoped_id, profile_id)

    @app.get('/api/agents/{agent_id}/learnings/{learning_id}')
    def learning_detail(agent_id: str, learning_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        if not ENTRY_ID.fullmatch(learning_id):
            raise failure(400, 'invalid_change', 'Este aprendizado não pode ser identificado.')
        options = {'profile_id': profile_id} if profile_id is not None else {}
        data = invoke('learning_detail', org_id, scoped_id, learning_id=learning_id, **options)
        return learning_view(data, user, token, org_id, scoped_id, profile_id)

    @app.post('/api/agents/{agent_id}/learnings/actions')
    async def learning_action(agent_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        user, token, org_id, scoped_id = await run_in_threadpool(agent_context, request, organization_id, agent_id, True)
        try:
            body = validate_learning_action(await request.json())
        except (ValueError, TypeError, AttributeError, KeyError):
            raise failure(400, 'invalid_change', 'Atualize os aprendizados antes de tentar novamente.') from None
        options = {'profile_id': profile_id} if profile_id is not None else {}
        data = await run_in_threadpool(invoke, 'learning_action', org_id, scoped_id, actor_id=user['id'], change=body, **options)
        return await run_in_threadpool(learning_view, data, user, token, org_id, scoped_id, profile_id)

    def rule_view(data, user, token, org_id, scoped_id, profile_id):
        require_process_scope(data, org_id, scoped_id, profile_id)
        items = [item for name in ('rules', 'suggestions', 'versions') for item in data.get(name) or []]
        for item in items + ([data['suggestion']] if data.get('suggestion') else []):
            item['by'] = 'you' if item.pop('actor', None) == user['id'] else 'colleague'
        role = member_role(user, token, org_id)
        data['capabilities'] = {'manage': role == 'owner', 'suggest': role in ('owner', 'operator')}
        return scoped_capabilities(data, role, org_id, scoped_id)

    @app.get('/api/agents/{agent_id}/rules')
    def rules(agent_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        options = {'profile_id': profile_id} if profile_id is not None else {}
        return rule_view(invoke('rules', org_id, scoped_id, **options), user, token, org_id, scoped_id, profile_id)

    @app.get('/api/agents/{agent_id}/rules/{skill}')
    def rule_detail(agent_id: str, skill: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None,
                    version: Optional[int] = None, suggestion: Optional[UUID] = None):
        user, token, org_id, scoped_id = agent_context(request, organization_id, agent_id)
        if not SKILL_NAME.fullmatch(skill):
            raise failure(400, 'invalid_change', 'Esta regra não pode ser identificada.')
        options = {name: value for name, value in (('profile_id', profile_id), ('version', version),
                                                   ('suggestion', suggestion and str(suggestion))) if value is not None}
        return rule_view(invoke('rule_detail', org_id, scoped_id, skill=skill, **options), user, token, org_id, scoped_id, profile_id)

    @app.post('/api/agents/{agent_id}/rules/actions')
    async def rule_action(agent_id: str, request: Request, organization_id: Optional[str] = None, profile_id: Optional[str] = None):
        user, token, org_id, scoped_id = await run_in_threadpool(agent_context, request, organization_id, agent_id, True)
        try:
            body = validate_rule_action(await request.json())
        except (ValueError, TypeError, AttributeError, KeyError):
            raise failure(400, 'invalid_change', 'Confira o texto e atualize a página antes de tentar novamente.') from None
        if body['action'] != 'suggest' and await run_in_threadpool(member_role, user, token, org_id) != 'owner':
            raise failure(403, 'owner_required', 'Só o dono da empresa cria ou muda regras oficiais. Você pode enviar uma sugestão.')
        options = {'profile_id': profile_id} if profile_id is not None else {}
        data = await run_in_threadpool(invoke, 'rule_action', org_id, scoped_id, actor_id=user['id'], change=body, **options)
        return await run_in_threadpool(rule_view, data, user, token, org_id, scoped_id, profile_id)
