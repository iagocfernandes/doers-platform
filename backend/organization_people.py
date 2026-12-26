"""Who has access to an organization. The owner's own session authorizes every step in the database."""
from uuid import UUID

import httpx
from fastapi import Request
from starlette.concurrency import run_in_threadpool

from backend.platform import GUSTAVO_ORGANIZATION_ID, canonical_id, failure

FIELDS = ('id', 'name', 'email', 'role', 'status', 'changed_at', 'changed_by_you')
CHANGE = {'role', 'status', 'expected_role', 'expected_status'}
REFUSALS = {
    'missing': (404, 'person_missing', 'Esta pessoa não faz parte da organização.'),
    'protected': (409, 'owner_protected', 'O acesso de um responsável não muda por aqui.'),
    'conflict': (409, 'person_changed', 'O acesso desta pessoa mudou em outra tela.'),
}


def register_people_routes(app, identity, gateway):
    def rpc(name, token, body):
        settings = gateway.settings
        try:
            with httpx.Client(timeout=8, follow_redirects=False, transport=gateway.transport, trust_env=False) as client:
                response = client.post(settings.supabase_url.rstrip('/') + '/rest/v1/rpc/' + name, json=body,
                                       headers={'apikey': settings.supabase_key, 'Authorization': 'Bearer ' + token,
                                                'Accept': 'application/json'})
            if response.status_code == 401:
                raise failure(401, 'session_invalid', 'Sua sessão expirou ou não é válida. Entre novamente.')
            if response.status_code == 403:
                raise failure(403, 'owner_required', 'Somente o responsável pode ver e mudar quem tem acesso.')
            if response.status_code == 404:
                raise failure(503, 'people_not_configured', 'A área Pessoas ainda não foi ativada neste servidor.')
            if response.status_code != 200 or len(response.content) > 1024 * 1024:
                raise ValueError()
            return response.json()
        except (httpx.HTTPError, httpx.InvalidURL, ValueError):
            raise failure(503, 'platform_unavailable', 'Não foi possível consultar quem tem acesso.') from None

    def owner(request, organization_id):
        user, token = identity(request)
        org_id = canonical_id(organization_id)
        roles = {m.get('role') for m in gateway.memberships(user, token, org_id) if m.get('organization_id') == org_id}
        if not roles:
            raise failure(404, 'not_found', 'Recurso não disponível para esta conta.')
        if 'owner' not in roles:
            raise failure(403, 'owner_required', 'Somente o responsável pode ver e mudar quem tem acesso.')
        return user, token, org_id

    def people(user, token, org_id):
        rows = rpc('organization_people', token, {'target_organization_id': org_id})
        try:
            if not isinstance(rows, list) or any(
                    not isinstance(row, dict) or str(UUID(row['id'])) != row['id'] or not isinstance(row['name'], str) or
                    row['role'] not in ('owner', 'operator', 'viewer') or row['status'] not in ('active', 'revoked')
                    for row in rows):
                raise ValueError()
            return {'organization_id': org_id,
                    'people': [{key: row[key] for key in FIELDS} | {'you': row['id'] == user['id']} for row in rows]}
        except (KeyError, ValueError, TypeError, AttributeError):
            raise failure(503, 'platform_schema', 'O cadastro da plataforma precisa ser verificado.') from None

    @app.get('/api/organizations/{organization_id}/people')
    def list_people(organization_id: str, request: Request):
        return people(*owner(request, organization_id))

    @app.patch('/api/organizations/{organization_id}/people/{person_id}')
    async def change_person(organization_id: str, person_id: str, request: Request):
        user, token, org_id = await run_in_threadpool(owner, request, organization_id)
        if org_id == GUSTAVO_ORGANIZATION_ID:
            raise failure(403, 'organization_read_only', 'A Operação Gustavo está disponível apenas para visualização neste painel.')
        target = canonical_id(person_id)
        try:
            data = await request.json()
        except (ValueError, UnicodeError):
            data = None
        if (not isinstance(data, dict) or set(data) != CHANGE or
                data['role'] not in ('operator', 'viewer') or data['expected_role'] not in ('operator', 'viewer') or
                any(data[key] not in ('active', 'revoked') for key in ('status', 'expected_status'))):
            raise failure(400, 'invalid_change', 'Confira o acesso escolhido.')
        outcome = await run_in_threadpool(rpc, 'organization_person_change', token, {
            'target_organization_id': org_id, 'target_user_id': target, 'expected_role': data['expected_role'],
            'expected_status': data['expected_status'], 'new_role': data['role'], 'new_status': data['status']})
        if not isinstance(outcome, str) or outcome not in {'changed', 'unchanged', *REFUSALS}:
            raise failure(503, 'platform_schema', 'O cadastro da plataforma precisa ser verificado.')
        if outcome in REFUSALS:
            raise failure(*REFUSALS[outcome])
        return await run_in_threadpool(people, user, token, org_id)
