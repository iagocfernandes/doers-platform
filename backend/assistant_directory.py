"""Translate a delegated connection into the currently allowed container bindings."""
import hashlib
import os
import secrets
import sqlite3
from contextlib import closing

import httpx
from fastapi import Request

from backend.platform import canonical_id, failure


class AssistantDirectory:
    def __init__(self, settings, database, enrolled, transport=None):
        self.settings = settings
        self.database = database
        self.enrolled = frozenset(enrolled)
        self.transport = transport
        with closing(sqlite3.connect(database)) as db, db:
            db.execute('''CREATE TABLE IF NOT EXISTS assistant_directory_proofs (
                user_id TEXT NOT NULL, organization_id TEXT NOT NULL, proof TEXT NOT NULL,
                PRIMARY KEY(user_id, organization_id))''')

    def _rpc(self, name, data, token=None):
        headers = {'apikey': self.settings.supabase_key}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        try:
            with httpx.Client(timeout=8, follow_redirects=False, trust_env=False,
                              transport=self.transport) as client:
                response = client.post(self.settings.supabase_url.rstrip('/') + '/rest/v1/rpc/' + name,
                                       json=data, headers=headers)
            if response.status_code != 200 or len(response.content) > 2 * 1024 * 1024:
                raise ValueError()
            return response.json()
        except (ValueError, httpx.HTTPError):
            raise failure(503, 'directory_unavailable', 'Não foi possível verificar as permissões atuais da operação.') from None

    def bind(self, user_id, organization_id, token):
        with closing(sqlite3.connect(self.database, timeout=10)) as db, db:
            db.execute('INSERT OR IGNORE INTO assistant_directory_proofs VALUES (?,?,?)',
                       (user_id, organization_id, secrets.token_hex(32)))
            proof, = db.execute('SELECT proof FROM assistant_directory_proofs WHERE user_id=? AND organization_id=?',
                                (user_id, organization_id)).fetchone()
        bound = self._rpc('assistant_bind_directory', {'target_org': organization_id,
                          'fingerprint': hashlib.sha256(proof.encode()).hexdigest()}, token)
        if bound is not True:
            raise failure(403, 'organization_unavailable', 'Seu acesso a esta organização mudou.')

    def resolve(self, grant):
        user_id, org_id = canonical_id(grant['user_id']), canonical_id(grant['organization_id'])
        with closing(sqlite3.connect(self.database)) as db:
            record = db.execute('SELECT proof FROM assistant_directory_proofs WHERE user_id=? AND organization_id=?',
                                (user_id, org_id)).fetchone()
        if not record:
            raise failure(403, 'access_denied', 'Esta conexão perdeu acesso à organização.')
        data = self._rpc('assistant_lookup_directory', {'target_org': org_id, 'actor': user_id, 'proof': record[0]})
        if not isinstance(data, dict) or data.get('role') not in ('viewer', 'owner', 'operator'):
            raise failure(403, 'access_denied', 'Esta conexão perdeu acesso à organização.')
        agents = [a for a in data['agents'] if a['organization_id'] == org_id and a['status'] == 'active'
                  and (org_id, a['id']) in self.enrolled]
        return data['role'], agents


def register_assistant_connections(app, settings, identity, gateway, invoke, bindings):
    origin, database = os.getenv('DOERS_ASSISTANT_PUBLIC_ORIGIN'), os.getenv('DOERS_ASSISTANT_DB')
    if not origin or not database or settings.mode != 'supabase' or not settings.configured:
        return
    from backend.assistant_oauth import AssistantOAuthStore, register_assistant_oauth_routes
    from backend.assistant_mcp import persona_profile_rows, register_assistant_mcp_routes
    persona_only = {}
    for configured in os.getenv('DOERS_ASSISTANT_PERSONA_ONLY_BINDINGS', '').split(','):
        if configured.strip():
            org_id, agent_id = map(canonical_id, configured.strip().split('/'))
            if org_id in persona_only:
                raise ValueError('Only one persona-only Assistant binding is allowed per organization')
            persona_only[org_id] = agent_id
    # Only the deployment operator enrolls a verified container socket. An ordinary
    # host-backed Hermes profile is never a fallback for a missing enrollment.
    enrolled = []
    for pair in os.getenv('DOERS_ASSISTANT_CONTAINER_BINDINGS', '').split(','):
        if pair.strip():
            identity_pair, socket_path = pair.strip().split('=', 1)
            org_id, agent_id = map(canonical_id, identity_pair.split('/'))
            if persona_only.get(org_id, agent_id) == agent_id and bindings.control_socket(org_id, agent_id) == socket_path:
                enrolled.append((org_id, agent_id))
    store = AssistantOAuthStore(database, origin)
    directory = AssistantDirectory(settings, database, enrolled, getattr(gateway, 'transport', None))

    @app.get('/assistant/v1/openapi.json')
    def assistant_openapi():
        from backend.assistant_openapi import description
        return description(store.public_origin)

    def profiles_for(org_id, parent):
        data = invoke('profiles_list', org_id, parent)
        return persona_profile_rows(data) if persona_only.get(org_id) == parent else data['profiles']

    @app.get('/api/assistant-connections/targets')
    def targets(request: Request, organization_id: str):
        user, token = identity(request)
        org_id = canonical_id(organization_id)
        result, pending = [], []
        for row in gateway.agents(user, token, org_id):
            parent = row['id']
            if row['status'] != 'active':
                continue
            if (org_id, parent) not in directory.enrolled:
                pending.append({'agent_id': parent, 'name': row['name']})
                continue
            result.extend({'agent_id': parent, 'profile_id': p['id'], 'name': p['name']}
                          for p in profiles_for(org_id, parent) if p.get('available', True))
        return {'agents': result, 'pending_containers': pending, 'organization_id': org_id}

    def authorize_selection(request, organization_id, profiles, scopes):
        user, token = identity(request)
        org_id = gateway.require_organization(user, token, organization_id)
        if 'agents:write' in scopes:
            gateway.require_operator(user, token, org_id)
        allowed = {row['id'] for row in gateway.agents(user, token, org_id) if row['status'] == 'active'
                   and (org_id, row['id']) in directory.enrolled}
        if profiles is not None:
            agent_profiles = {}
            for selected in profiles:
                parent = selected['agent_id']
                if parent not in allowed:
                    raise failure(403, 'invalid_selection', 'Escolha agentes ativos em um ambiente isolado desta organização.')
                if parent not in agent_profiles:
                    agent_profiles[parent] = {r['id'] for r in profiles_for(org_id, parent) if r.get('available', True)}
                if selected['profile_id'] not in agent_profiles[parent]:
                    raise failure(403, 'invalid_selection', 'Um dos perfis selecionados está indisponível.')
        directory.bind(user['id'], org_id, token)

    register_assistant_oauth_routes(app, store=store, identity=identity, authorize_selection=authorize_selection)
    def whatsapp_invoke(operation, organization_id, agent_id, **kwargs):
        client = bindings.whatsapp_access_client(organization_id, agent_id)
        if client is None:
            raise failure(503, 'policy_runtime_pending', 'As permissões gerenciadas ainda não estão disponíveis.')
        return client.request(operation, organization_id, agent_id, **kwargs)

    register_assistant_mcp_routes(app, store=store, resolve_directory=directory.resolve, invoke=invoke,
                                  whatsapp_invoke=whatsapp_invoke,
                                  whatsapp_enabled=lambda org, parent: bindings.whatsapp_access_client(org, parent) is not None,
                                  persona_only_bindings=persona_only.items())
