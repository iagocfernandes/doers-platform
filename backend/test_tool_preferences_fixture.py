"""In-memory stand-in for the preference database behind the synthetic UI server."""
import json
from datetime import datetime, timezone
from threading import Lock

import httpx


class OrganizationToolsFixture:
    def __init__(self):
        self.rows = {}
        self.receipts = {}
        self.lock = Lock()

    def upstream(self, request, actor_id, roles):
        with self.lock:
            if request.method == 'GET':
                org_id = request.url.params['organization_id'].removeprefix('eq.')
                return httpx.Response(200, json=[row for (org, _), row in self.rows.items()
                                                if org == org_id and org in roles])
            data = json.loads(request.content)
            org, kind = data['p_organization_id'], data['p_kind']
            if roles.get(org) != 'owner':
                return httpx.Response(403, json={'code': '42501'})
            identity = (org, actor_id, data['p_idempotency_key'])
            if identity in self.receipts:
                source, row = self.receipts[identity]
                if source == data:
                    return httpx.Response(200, json=row)
                return httpx.Response(409, json={'code': '40001'})
            current = self.rows.get((org, kind), {})
            if current.get('updated_at') != data['p_expected_updated_at']:
                return httpx.Response(409, json={'code': '40001'})
            if current.get('provider') == data['p_provider']:
                row = current
            else:
                row = {
                    'organization_id': org, 'kind': kind, 'provider': data['p_provider'],
                    'config': {}, 'connection_ref': None, 'verified_at': None,
                    'updated_at': datetime.now(timezone.utc).isoformat(), 'updated_by': actor_id,
                }
            self.receipts[identity] = (data, row)
            self.rows[(org, kind)] = row
            return httpx.Response(200, json=row)
