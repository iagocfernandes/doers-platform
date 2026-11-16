"""Owner-only organization name changes through the caller's Supabase JWT."""
import httpx
from fastapi import Request

from backend.platform import canonical_id, failure


def register_organization_routes(app, identity, gateway):
    @app.patch('/api/organizations/{organization_id}')
    async def rename_organization(organization_id: str, request: Request):
        user, token = identity(request)
        org_id = canonical_id(organization_id)
        memberships = gateway.memberships(user, token, org_id)
        roles = {m.get('role') for m in memberships if m.get('organization_id') == org_id}
        if not roles:
            raise failure(404, 'not_found', 'Recurso não disponível para esta conta.')
        if 'owner' not in roles:
            raise failure(403, 'owner_required', 'Somente o titular pode alterar o nome do espaço.')
        try:
            data = await request.json()
        except (ValueError, UnicodeError):
            raise failure(400, 'invalid_change', 'Informe um nome válido.') from None
        if not isinstance(data, dict) or set(data) != {'name', 'expected_name'}:
            raise failure(400, 'invalid_change', 'Informe o nome e o nome anterior do espaço.')
        name, expected = data['name'], data['expected_name']
        if (not isinstance(name, str) or not isinstance(expected, str) or
                not 1 <= len(name.strip()) <= 120 or len(expected) > 120 or
                any(ord(c) < 32 or ord(c) == 127 for c in name)):
            raise failure(400, 'invalid_name', 'O nome deve ter de 1 a 120 caracteres, sem quebras de linha.')
        name = name.strip()
        settings = gateway.settings
        if not settings.configured or settings.mode != 'supabase':
            raise failure(503, 'platform_not_configured', 'O acesso da plataforma ainda não foi configurado.')
        try:
            with httpx.Client(timeout=8, follow_redirects=False, transport=gateway.transport, trust_env=False) as client:
                response = client.patch(settings.supabase_url.rstrip('/') + '/rest/v1/organizations',
                    params={'id': 'eq.' + org_id, 'name': 'eq.' + expected, 'select': 'id,name,slug'},
                    json={'name': name}, headers={'apikey': settings.supabase_key,
                        'Authorization': 'Bearer ' + token, 'Accept': 'application/json',
                        'Prefer': 'return=representation'})
            if response.status_code in (401, 403):
                raise failure(403, 'owner_required', 'Não foi possível autorizar esta alteração.')
            if response.status_code != 200 or len(response.content) > 65536:
                raise failure(503, 'platform_unavailable', 'Não foi possível alterar o nome do espaço.')
            rows = response.json()
            if not isinstance(rows, list) or len(rows) > 1 or any(not isinstance(r, dict) for r in rows):
                raise ValueError('Invalid response')
        except (httpx.HTTPError, httpx.InvalidURL, ValueError):
            raise failure(503, 'platform_unavailable', 'Não foi possível alterar o nome do espaço.') from None
        if not rows:
            # A retry after a successful write is idempotent; a different name is a conflict.
            current = gateway.rows('organizations', token, {'select': 'id,name,slug', 'id': 'eq.' + org_id})
            if len(current) == 1 and current[0].get('id') == org_id and current[0].get('name') == name:
                rows = current
            else:
                raise failure(409, 'organization_changed', 'O nome mudou em outra edição. Atualize a página e tente novamente.')
        row = rows[0]
        if row.get('id') != org_id or row.get('name') != name or not isinstance(row.get('slug'), str):
            raise failure(503, 'platform_schema', 'O cadastro da plataforma precisa ser verificado.')
        return {'organization': {'id': org_id, 'name': name, 'slug': row['slug'], 'role': 'owner'}}
