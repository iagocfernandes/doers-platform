"""Owner-only organization name changes through the caller's Supabase JWT."""
import httpx
from fastapi import Request

from backend.platform import canonical_id, failure


def register_organization_routes(app, identity, gateway):
    @app.patch('/api/organizations/{organization_id}/whatsapp-onboarding')
    async def save_whatsapp_onboarding(organization_id: str, request: Request):
        user, token = identity(request)
        org_id = canonical_id(organization_id)
        roles = {m.get('role') for m in gateway.memberships(user, token, org_id)
                 if m.get('organization_id') == org_id}
        if not roles:
            raise failure(404, 'not_found', 'Espaço indisponível.')
        if 'owner' not in roles:
            raise failure(403, 'owner_required', 'Somente o titular pode configurar o onboarding.')
        try:
            data = await request.json()
        except (ValueError, UnicodeError):
            data = None
        if not isinstance(data, dict) or set(data) != {'state'} or data['state'] not in ('deferred', 'done'):
            raise failure(400, 'invalid_change', 'Estado do onboarding inválido.')
        settings = gateway.settings
        if not settings.configured or settings.mode != 'supabase':
            raise failure(503, 'platform_not_configured', 'O espaço ainda não foi configurado.')
        params = {'id': 'eq.' + org_id, 'select': 'id,whatsapp_onboarding'}
        if data['state'] == 'deferred':
            # A late skip from another tab must never reopen a completed step.
            params['whatsapp_onboarding'] = 'neq.done'
        try:
            with httpx.Client(timeout=8, transport=gateway.transport, trust_env=False) as client:
                result = client.patch(settings.supabase_url.rstrip('/') + '/rest/v1/organizations',
                    params=params, json={'whatsapp_onboarding': data['state']},
                    headers={'Authorization': 'Bearer ' + token, 'apikey': settings.supabase_key,
                             'Prefer': 'return=representation'})
            if result.status_code in (401, 403):
                raise failure(403, 'owner_required', 'A alteração exige acesso de titular.')
            if result.status_code != 200 or len(result.content) > 2048:
                raise ValueError()
            rows = result.json()
            if rows == []:
                if not any(m.get('role') == 'owner' and m.get('organization_id') == org_id
                           for m in gateway.memberships(user, token, org_id)):
                    raise failure(403, 'owner_required', 'A alteração exige acesso de titular.')
                rows = gateway.rows('organizations', token, {'id': 'eq.' + org_id, 'select': 'id,whatsapp_onboarding'})
            if (not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict)
                    or rows[0].get('id') != org_id or rows[0].get('whatsapp_onboarding') not in (data['state'], 'done')):
                raise ValueError()
        except (httpx.HTTPError, ValueError):
            raise failure(503, 'platform_unavailable', 'Não foi possível salvar esta etapa do onboarding.') from None
        return {'organization_id': org_id, 'whatsapp_onboarding': rows[0]['whatsapp_onboarding']}

    @app.patch('/api/organizations/{organization_id}/logo')
    async def update_organization_logo(organization_id: str, request: Request):
        import json
        from uuid import UUID, uuid4

        user, token = identity(request)
        org_id = canonical_id(organization_id)
        memberships = gateway.memberships(user, token, org_id)
        roles = {m.get('role') for m in memberships if m.get('organization_id') == org_id}
        if not roles:
            raise failure(404, 'not_found', 'Recurso não disponível para esta conta.')
        if 'owner' not in roles:
            raise failure(403, 'owner_required', 'Somente o titular pode alterar a foto do espaço.')
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > 100000:
                raise failure(413, 'body_too_large', 'A foto é grande demais.')
            body.extend(chunk)
        try:
            data = json.loads(body)
            if not isinstance(data, dict) or set(data) != {'logo_data_url', 'expected_logo_version'}:
                raise ValueError()
            logo, expected = data['logo_data_url'], data['expected_logo_version']
            if expected is not None:
                if not isinstance(expected, str) or str(UUID(expected)) != expected:
                    raise ValueError()
            if not valid_logo(logo):
                raise ValueError()
        except (ValueError, UnicodeError, TypeError, AttributeError):
            raise failure(400, 'invalid_logo', 'Informe uma imagem PNG válida de até 128 pixels.') from None
        settings = gateway.settings
        if not settings.configured or settings.mode != 'supabase':
            raise failure(503, 'platform_not_configured', 'O acesso da plataforma ainda não foi configurado.')
        version = str(uuid4())
        fields = 'id,name,slug,logo_data_url,logo_version'
        try:
            with httpx.Client(timeout=8, follow_redirects=False, transport=gateway.transport, trust_env=False) as client:
                response = client.patch(settings.supabase_url.rstrip('/') + '/rest/v1/organizations',
                    params={'id': 'eq.' + org_id, 'logo_version': 'is.null' if expected is None else 'eq.' + expected,
                            'select': fields},
                    json={'logo_data_url': logo, 'logo_version': version},
                    headers={'apikey': settings.supabase_key, 'Authorization': 'Bearer ' + token,
                             'Accept': 'application/json', 'Prefer': 'return=representation'})
            if response.status_code in (401, 403):
                raise failure(403, 'owner_required', 'Não foi possível autorizar esta alteração.')
            if response.status_code != 200 or len(response.content) > 200000:
                raise ValueError()
            rows = response.json()
            if not isinstance(rows, list) or len(rows) > 1 or any(not isinstance(r, dict) for r in rows):
                raise ValueError()
        except (httpx.HTTPError, httpx.InvalidURL, ValueError):
            raise failure(503, 'platform_unavailable', 'Não foi possível alterar a foto do espaço.') from None
        if not rows:
            # Recheck current owner membership before treating a lost CAS as a retry.
            roles = {m.get('role') for m in gateway.memberships(user, token, org_id)
                     if m.get('organization_id') == org_id}
            if 'owner' not in roles:
                raise failure(403, 'owner_required', 'Não foi possível autorizar esta alteração.')
            rows = gateway.rows('organizations', token, {'select': fields, 'id': 'eq.' + org_id})
            roles = {m.get('role') for m in gateway.memberships(user, token, org_id)
                     if m.get('organization_id') == org_id}
            if 'owner' not in roles:
                raise failure(403, 'owner_required', 'Não foi possível autorizar esta alteração.')
            if len(rows) != 1 or rows[0].get('id') != org_id or rows[0].get('logo_data_url') != logo:
                raise failure(409, 'organization_changed', 'A foto mudou em outra edição. Atualize e tente novamente.')
        row = rows[0]
        if (row.get('id') != org_id or row.get('logo_data_url') != logo or
                not isinstance(row.get('name'), str) or not isinstance(row.get('slug'), str) or
                not isinstance(row.get('logo_version'), str)):
            raise failure(503, 'platform_schema', 'O cadastro da plataforma precisa ser verificado.')
        return {'organization': {key: row[key] for key in ('id', 'name', 'slug', 'logo_data_url', 'logo_version')} | {'role': 'owner'}}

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


def valid_logo(value):
    """Accept a bounded, complete PNG raster, never an external or SVG URL."""
    import base64
    import binascii
    import struct
    import zlib

    if value is None:
        return True
    prefix = 'data:image/png;base64,'
    if not isinstance(value, str) or len(value) > 98304 or not value.startswith(prefix):
        return False
    try:
        encoded = value[len(prefix):]
        raw = base64.b64decode(encoded, validate=True)
        if base64.b64encode(raw).decode('ascii') != encoded or raw[:8] != b'\x89PNG\r\n\x1a\n':
            return False
        pos, seen_header, seen_data, ended_data, seen_end = 8, False, False, False, False
        compressed = bytearray()
        seen_palette = False
        while pos < len(raw):
            if pos + 12 > len(raw):
                return False
            length = struct.unpack_from('>I', raw, pos)[0]
            end = pos + 12 + length
            if end > len(raw):
                return False
            kind, payload = raw[pos + 4:pos + 8], raw[pos + 8:pos + 8 + length]
            if (len(kind) != 4 or any(not (65 <= c <= 90 or 97 <= c <= 122) for c in kind) or
                    not 65 <= kind[2] <= 90 or
                    zlib.crc32(kind + payload) != struct.unpack_from('>I', raw, pos + 8 + length)[0]):
                return False
            if not seen_header:
                if kind != b'IHDR' or length != 13:
                    return False
                width, height, depth, color, compression, filtering, interlace = struct.unpack('>IIBBBBB', payload)
                channels = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}.get(color)
                if (not 1 <= width <= 128 or not 1 <= height <= 128 or channels is None or
                    depth not in {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8),
                                  4: (8, 16), 6: (8, 16)}[color] or
                    compression != 0 or filtering != 0 or interlace != 0):
                    return False
                row_bytes = (width * channels * depth + 7) // 8
                seen_header = True
            elif kind == b'IHDR':
                return False
            elif kind == b'IDAT':
                if ended_data or (color == 3 and not seen_palette):
                    return False
                compressed.extend(payload)
                seen_data = True
            elif kind == b'PLTE':
                if (seen_palette or seen_data or color in (0, 4) or length == 0 or
                        length > 768 or length % 3 or (color == 3 and length // 3 > 2 ** depth)):
                    return False
                seen_palette = True
            elif kind == b'IEND':
                if length or not seen_data or end != len(raw):
                    return False
                seen_end = True
                break
            else:
                if seen_data:
                    ended_data = True
                # Reject unknown critical chunks. PLTE is the only other standard one.
                if kind[:1].isupper() and kind != b'PLTE':
                    return False
            pos = end
        if not seen_end:
            return False
        expected = (row_bytes + 1) * height
        decoder = zlib.decompressobj()
        pixels = decoder.decompress(bytes(compressed), expected + 1)
        return (len(pixels) == expected and decoder.eof and not decoder.unused_data and
                not decoder.unconsumed_tail and all(pixels[y * (row_bytes + 1)] <= 4 for y in range(height)))
    except (ValueError, binascii.Error, struct.error, zlib.error, OverflowError):
        return False
