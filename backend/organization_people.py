"""Who has access to an organization, and who is invited. The person's own session authorizes every step in the database."""
import re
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
INVITE_FIELDS = ('id', 'email', 'role', 'created_at', 'expires_at', 'expired')
INVITE_REFUSALS = {
    'member': (409, 'already_member', 'Esta pessoa já tem acesso à organização.'),
    'removed': (409, 'person_removed', 'Esta pessoa já fez parte da organização. Use Devolver acesso, na lista Sem acesso.'),
    'limit': (409, 'invite_limit', 'Há convites demais em aberto. Cancele os que não valem mais.'),
}
LINK = re.compile(r'[0-9a-f]{64}')
EMAIL = re.compile(r'[^\s@]+@[^\s@]+\.[^\s@]+')
LINK_REFUSED = (404, 'invite_invalid', 'Este convite venceu, já foi usado ou foi cancelado. Peça outro a quem convidou você.')


def register_people_routes(app, identity, gateway):
    def schema_failure():
        return failure(503, 'platform_schema', 'O cadastro da plataforma precisa ser verificado.')

    async def fields(request, expected):
        try:
            data = await request.json()
        except (ValueError, UnicodeError):
            data = None
        if not isinstance(data, dict) or set(data) != expected:
            raise failure(400, 'invalid_change', 'Confira os dados enviados.')
        return data

    def rpc(name, token, body):
        settings = gateway.settings
        try:
            with httpx.Client(timeout=8, follow_redirects=False, transport=gateway.transport, trust_env=False) as client:
                response = client.post(settings.supabase_url.rstrip('/') + '/rest/v1/rpc/' + name, json=body,
                                       headers={'apikey': settings.supabase_key, 'Accept': 'application/json',
                                                **({'Authorization': 'Bearer ' + token} if token else {})})
            if response.status_code == 401 and token:
                raise failure(401, 'session_invalid', 'Sua sessão expirou ou não é válida. Entre novamente.')
            if response.status_code == 403 and token:
                raise failure(403, 'owner_required', 'Somente o responsável pode ver e mudar quem tem acesso.')
            if response.status_code == 404 and 'invite' in name:
                raise failure(503, 'invites_not_configured', 'Os convites ainda não foram ativados neste servidor.')
            if response.status_code == 404:
                raise failure(503, 'people_not_configured', 'A área Pessoas ainda não foi ativada neste servidor.')
            if response.status_code != 200 or len(response.content) > 1024 * 1024:
                raise ValueError()
            return response.json()
        except (httpx.HTTPError, httpx.InvalidURL, ValueError):
            raise failure(503, 'platform_unavailable', 'Não foi possível consultar os convites agora.' if 'invite' in name
                          else 'Não foi possível consultar quem tem acesso.') from None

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
            raise schema_failure() from None

    def editable_owner(request, organization_id):
        user, token, org_id = owner(request, organization_id)
        if org_id == GUSTAVO_ORGANIZATION_ID:
            raise failure(403, 'organization_read_only', 'A Operação Gustavo está disponível apenas para visualização neste painel.')
        return user, token, org_id

    def invites(token, org_id):
        rows = rpc('organization_invites', token, {'target_organization_id': org_id})
        try:
            if not isinstance(rows, list) or any(
                    not isinstance(row, dict) or str(UUID(row['id'])) != row['id'] or not isinstance(row['email'], str) or
                    row['role'] not in ('operator', 'viewer') or not isinstance(row['expired'], bool) for row in rows):
                raise ValueError()
            return {'organization_id': org_id, 'invites': [{key: row[key] for key in INVITE_FIELDS} for row in rows]}
        except (KeyError, ValueError, TypeError, AttributeError):
            raise schema_failure() from None

    def single(rows, keys):
        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict) or not keys <= set(rows[0]):
            raise schema_failure()
        return rows[0]

    def link(data):
        if not isinstance(data['token'], str) or not LINK.fullmatch(data['token']):
            raise failure(*LINK_REFUSED)
        return {'token': data['token']}

    @app.get('/api/organizations/{organization_id}/people')
    def list_people(organization_id: str, request: Request):
        return people(*owner(request, organization_id))

    @app.patch('/api/organizations/{organization_id}/people/{person_id}')
    async def change_person(organization_id: str, person_id: str, request: Request):
        user, token, org_id = await run_in_threadpool(editable_owner, request, organization_id)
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
            raise schema_failure()
        if outcome in REFUSALS:
            raise failure(*REFUSALS[outcome])
        return await run_in_threadpool(people, user, token, org_id)

    @app.get('/api/organizations/{organization_id}/invites')
    def list_invites(organization_id: str, request: Request):
        _user, token, org_id = owner(request, organization_id)
        return invites(token, org_id)

    @app.post('/api/organizations/{organization_id}/invites')
    async def create_invite(organization_id: str, request: Request):
        _user, token, org_id = await run_in_threadpool(editable_owner, request, organization_id)
        data = await fields(request, {'email', 'role'})
        email = data['email'].strip().lower() if isinstance(data['email'], str) else ''
        if len(email) > 254 or not EMAIL.fullmatch(email) or data['role'] not in ('operator', 'viewer'):
            raise failure(400, 'invalid_invite', 'Confira o e-mail e o papel escolhido.')
        made = single(await run_in_threadpool(rpc, 'organization_invite_create', token, {
            'target_organization_id': org_id, 'invited_email': email, 'invited_role': data['role']}), {'outcome', 'token'})
        if made['outcome'] in INVITE_REFUSALS:
            raise failure(*INVITE_REFUSALS[made['outcome']])
        if made['outcome'] != 'created' or not isinstance(made['token'], str) or not LINK.fullmatch(made['token']):
            raise schema_failure()
        # The link exists only in this answer. A failed list must not lose it.
        return {'organization_id': org_id, 'email': email, 'role': data['role'], 'token': made['token']}

    @app.post('/api/organizations/{organization_id}/invites/{invite_id}/cancel')
    async def cancel_invite(organization_id: str, invite_id: str, request: Request):
        _user, token, org_id = await run_in_threadpool(editable_owner, request, organization_id)
        target = canonical_id(invite_id)
        await fields(request, set())
        outcome = await run_in_threadpool(rpc, 'organization_invite_cancel', token, {
            'target_organization_id': org_id, 'target_invite_id': target})
        if outcome == 'accepted':
            raise failure(409, 'invite_accepted', 'A pessoa já aceitou este convite. Para tirar o acesso, use a lista Com acesso.')
        if outcome == 'missing':
            raise failure(404, 'invite_missing', 'Este convite não existe mais.')
        if outcome != 'cancelled':
            raise schema_failure()
        return await run_in_threadpool(invites, token, org_id)

    # The invited person has no session yet, so the link itself is the proof. It travels in the body, never in a path.
    @app.post('/api/invites/preview')
    async def preview_invite(request: Request):
        rows = await run_in_threadpool(rpc, 'organization_invite_preview', None, link(await fields(request, {'token'})))
        if rows == []:
            raise failure(*LINK_REFUSED)
        row = single(rows, {'organization_name', 'email', 'role', 'expires_at'})
        return {key: row[key] for key in ('organization_name', 'email', 'role', 'expires_at')}

    @app.post('/api/invites/accept')
    async def accept_invite(request: Request):
        _user, token = await run_in_threadpool(identity, request)
        answer = single(await run_in_threadpool(rpc, 'organization_invite_accept', token, link(await fields(request, {'token'}))),
                        {'outcome', 'organization_id'})
        if answer['outcome'] == 'other_account':
            raise failure(409, 'invite_other_account', 'Este convite é para outro e-mail. Entre com a conta convidada.')
        if answer['outcome'] == 'invalid':
            raise failure(*LINK_REFUSED)
        if answer['outcome'] != 'accepted':
            raise schema_failure()
        return {'organization_id': canonical_id(answer['organization_id'])}
