"""Authenticated SaaS catalog and private Hermes bindings.

No service-role credentials, local fallback, user-metadata authorization or execution.
The caller's verified JWT is forwarded to PostgREST so RLS remains authoritative.
"""
import base64
import json
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

import httpx
from fastapi import HTTPException

from backend.hermes import HermesReader, SourceError
from backend.operations import OperationClient

GUSTAVO_ORGANIZATION_ID = '0ada9a8a-d1ba-4f26-abaf-8e32e6775cd6'


def failure(status, code, message):
    return HTTPException(status_code=status, detail={'code': code, 'message': message})


def canonical_id(value):
    try:
        return str(UUID(str(value)))
    except (ValueError, TypeError, AttributeError):
        raise failure(404, 'not_found', 'Recurso não disponível para esta conta.') from None


def bearer_token(authorization):
    parts = (authorization or '').split()
    if (len(parts) != 2 or parts[0].lower() != 'bearer' or len(parts[1]) > 8192 or
            re.fullmatch(r'[A-Za-z0-9._~-]+', parts[1]) is None):
        raise failure(401, 'session_required', 'Entre na sua conta para acessar a plataforma.')
    return parts[1]


def public_key(value):
    """Only accept explicitly public key classes; never return an arbitrary env value."""
    if not isinstance(value, str) or not 16 <= len(value) <= 4096:
        return False
    if value.startswith('sb_publishable_'):
        return not any(c.isspace() for c in value)
    try:
        parts = value.split('.')
        if len(parts) != 3:
            return False
        claims = json.loads(base64.urlsafe_b64decode(parts[1] + '=' * (-len(parts[1]) % 4)))
        return isinstance(claims, dict) and claims.get('role') == 'anon'
    except (ValueError, TypeError, UnicodeError):
        return False


@dataclass(frozen=True)
class Settings:
    mode: str = 'local'
    supabase_url: str = ''
    supabase_key: str = ''
    bindings_file: str = ''
    allowed_hosts: tuple = ('localhost', '127.0.0.1', '[::1]')
    office_socket: str = ''
    provider_socket: str = ''

    @classmethod
    def from_env(cls):
        return cls(mode=os.environ.get('DOERS_MODE', 'local'),
                   supabase_url=os.environ.get('DOERS_SUPABASE_URL', '').rstrip('/'),
                   supabase_key=os.environ.get('DOERS_SUPABASE_PUBLISHABLE_KEY', ''),
                   bindings_file=os.environ.get('DOERS_AGENT_BINDINGS_FILE', ''),
                   office_socket=os.environ.get('DOERS_OFFICE_SOCKET', ''),
                   provider_socket=os.environ.get('DOERS_PROVIDER_SOCKET', ''),
                   allowed_hosts=tuple(h.strip() for h in os.environ.get(
                       'DOERS_ALLOWED_HOSTS', 'localhost,127.0.0.1,[::1]').split(',') if h.strip()))

    @property
    def configured(self):
        if self.mode == 'local':
            return True
        if self.mode != 'supabase' or not public_key(self.supabase_key):
            return False
        try:
            url = urlsplit(self.supabase_url)
            port = url.port  # Validate malformed/out-of-range ports before constructing HTTP requests.
            secure = url.scheme == 'https' or (url.scheme == 'http' and url.hostname in ('localhost', '127.0.0.1', '::1'))
            return bool(secure and url.hostname and len(self.supabase_url) <= 2048 and
                        not any(c.isspace() for c in self.supabase_url) and not url.username and not url.password and
                        url.path in ('', '/') and not url.query and not url.fragment)
        except ValueError:
            return False

    def public(self):
        configured = self.configured
        return {'mode': self.mode, 'configured': configured, 'read_only': self.mode == 'local',
                'execution_enabled': False,
                'auth': {'url': self.supabase_url.rstrip('/'), 'publishable_key': self.supabase_key}
                if self.mode == 'supabase' and configured else None}


class SupabaseGateway:
    def __init__(self, settings, transport=None):
        self.settings = settings
        self.transport = transport  # httpx.MockTransport in isolated integration tests.

    def _get(self, path, token, params=None):
        if not self.settings.configured or self.settings.mode != 'supabase':
            raise failure(503, 'platform_not_configured', 'O acesso da plataforma ainda não foi configurado.')
        try:
            # No redirects: never forward a user's bearer token to another origin.
            with httpx.Client(timeout=8, follow_redirects=False, transport=self.transport, trust_env=False) as client:
                response = client.get(self.settings.supabase_url.rstrip('/') + path, params=params,
                                      headers={'apikey': self.settings.supabase_key, 'Authorization': 'Bearer ' + token,
                                               'Accept': 'application/json'})
            if response.status_code in (401, 403):
                raise failure(401, 'session_invalid', 'Sua sessão expirou ou não é válida. Entre novamente.')
            if response.status_code != 200 or len(response.content) > 2 * 1024 * 1024:
                raise failure(503, 'platform_unavailable', 'Não foi possível consultar o acesso da plataforma.')
            return response.json()
        except (httpx.HTTPError, httpx.InvalidURL, ValueError):
            raise failure(503, 'platform_unavailable', 'Não foi possível consultar o acesso da plataforma.') from None

    def member_role(self, organization_id, user_id, credential):
        """Role of a person without their session; the credential only answers for its organization."""
        try:
            with httpx.Client(timeout=2, follow_redirects=False, transport=self.transport, trust_env=False) as client:
                # In the body, never in the URL, so the credential stays out of access logs.
                response = client.post(self.settings.supabase_url.rstrip('/') + '/rest/v1/rpc/member_access_check',
                                       headers={'apikey': self.settings.supabase_key, 'Accept': 'application/json'},
                                       json={'target_organization_id': organization_id, 'target_user_id': user_id,
                                             'credential': credential})
            role = response.json() if response.status_code == 200 and len(response.content) <= 64 else None
        except (httpx.HTTPError, httpx.InvalidURL, ValueError):
            role = None
        if role not in ('owner', 'operator', 'viewer', 'none'):
            raise failure(503, 'platform_unavailable', 'Não foi possível consultar o acesso da plataforma.')
        return role

    def verify(self, authorization):
        if not self.settings.configured:
            raise failure(503, 'platform_not_configured', 'O acesso da plataforma ainda não foi configurado.')
        token = bearer_token(authorization)
        user = self._get('/auth/v1/user', token)
        if not isinstance(user, dict) or not user.get('id'):
            raise failure(401, 'session_invalid', 'Sua sessão não é válida. Entre novamente.')
        if user.get('is_anonymous') is True:
            raise failure(403, 'account_required', 'Use uma conta cadastrada para acessar a plataforma.')
        try:
            user_id = str(UUID(user['id']))
        except (ValueError, TypeError, AttributeError):
            raise failure(401, 'session_invalid', 'Sua sessão não é válida. Entre novamente.') from None
        return {'id': user_id, 'email': user.get('email') if isinstance(user.get('email'), str) else None}, token

    def rows(self, table, token, params):
        data = self._get('/rest/v1/' + table, token, params)
        if not isinstance(data, list) or any(not isinstance(row, dict) for row in data):
            raise failure(503, 'platform_schema', 'O cadastro da plataforma precisa ser verificado.')
        return data

    def memberships(self, user, token, organization_id=None):
        params = {'select': 'organization_id,role', 'user_id': 'eq.' + user['id'], 'status': 'eq.active'}
        if organization_id:
            params['organization_id'] = 'eq.' + organization_id
        return self.rows('memberships', token, params)

    def organizations(self, user, token):
        memberships = self.memberships(user, token)
        if not memberships:
            return []
        # IDs originate in the database, not client-provided filter syntax.
        roles = {canonical_id(m.get('organization_id')): m.get('role') for m in memberships}
        fields = 'id,name,slug,logo_data_url,logo_version'
        params = {'order': 'name.asc', 'id': 'in.(' + ','.join(roles) + ')'}
        try:
            rows = self.rows('organizations', token, dict(params, select=fields + ',whatsapp_onboarding'))
        except HTTPException as error:
            if error.status_code != 503 or error.detail.get('code') != 'platform_unavailable':
                raise
            # Older databases can still serve the catalog while the migration rolls out.
            rows = self.rows('organizations', token, dict(params, select=fields))
        return [{'id': canonical_id(r.get('id')), 'name': r.get('name'), 'slug': r.get('slug'),
                 'role': roles[r['id']], 'logo_data_url': r.get('logo_data_url'),
                 'logo_version': r.get('logo_version'),
                 **({'whatsapp_onboarding': r['whatsapp_onboarding']} if 'whatsapp_onboarding' in r else {})}
                for r in rows if r.get('id') in roles]

    def work_members(self, user, token, organization_id):
        """Minimal, current active member directory; the caller JWT authorizes the RPC."""
        org_id = self.require_organization(user, token, organization_id)
        members, seen = [], set()
        offset = 0
        while True:
            rows = self.rows('rpc/organization_work_members', token, {'target_organization_id': org_id, 'page_offset': offset})
            if len(rows) > 100 or offset >= 10000:
                raise failure(503, 'platform_schema', 'O cadastro da plataforma precisa ser verificado.')
            for row in rows:
                member_id, name, role = row.get('id'), row.get('name'), row.get('role')
                try:
                    valid_id = isinstance(member_id, str) and str(UUID(member_id)) == member_id
                except (ValueError, TypeError, AttributeError):
                    valid_id = False
                if (not valid_id or member_id in seen or not isinstance(name, str) or not name.strip() or
                        len(name) > 160 or any(ord(char) < 32 for char in name) or role not in ('owner', 'operator', 'viewer')):
                    raise failure(503, 'platform_schema', 'O cadastro da plataforma precisa ser verificado.')
                seen.add(member_id)
                members.append({'id': member_id, 'name': name.strip(), 'role': role})
            if len(rows) < 100:
                break
            offset += len(rows)
        return members

    def require_organization(self, user, token, organization_id):
        org_id = canonical_id(organization_id)
        if not any(m.get('organization_id') == org_id for m in self.memberships(user, token, org_id)):
            raise failure(404, 'not_found', 'Recurso não disponível para esta conta.')
        return org_id

    def require_operator(self, user, token, organization_id):
        org_id = self.require_organization(user, token, organization_id)
        roles = {m.get('role') for m in self.memberships(user, token, org_id) if m.get('organization_id') == org_id}
        if not roles.intersection({'owner', 'operator'}):
            raise failure(403, 'operator_required', 'Sua conta permite consultar este espaço. Alterações exigem acesso de operação.')
        return org_id

    def agents(self, user, token, organization_id, agent_id=None):
        org_id = self.require_organization(user, token, organization_id)
        params = {'select': 'id,organization_id,name,role,status', 'organization_id': 'eq.' + org_id,
                  'order': 'name.asc'}
        if agent_id:
            params['id'] = 'eq.' + canonical_id(agent_id)
        rows = self.rows('agents', token, params)
        # Recheck server-side binding scope even if the upstream schema is misconfigured.
        return [r for r in rows if r.get('organization_id') == org_id and
                (not agent_id or r.get('id') == canonical_id(agent_id))]


class HermesBindings:
    """Immutable allowlist loaded from a server-owned file, never a request parameter."""
    def __init__(self, filename='', entries=None):
        self._readers = {}
        self._operations = {}
        self._providers = {}
        self._computer_view = {}
        self._offices = {}
        self._integrations = {}
        self._integration_configurations = {}
        self._owner_only_profiles = set()
        self._whatsapp_management_urls = {}
        self._whatsapp_controls = {}
        self._provider_policies = {}
        self.valid = True
        try:
            if entries is None:
                if not filename:
                    entries = []
                else:
                    path = Path(filename)
                    public_root = Path(__file__).resolve().parents[1] / 'dist'
                    if (not path.is_absolute() or path.resolve().is_relative_to(public_root.resolve()) or
                            path.stat().st_size > 1024 * 1024):
                        raise ValueError('Invalid binding file')
                    entries = json.loads(path.read_text())
            if not isinstance(entries, list):
                raise ValueError('Expected bindings array')
            homes, socket_owners, access_owners, identities = {}, {}, {}, set()
            for entry in entries:
                org_id, agent_id = canonical_id(entry.get('organization_id')), canonical_id(entry.get('agent_id'))
                key = (org_id, agent_id)
                if key in identities:
                    raise ValueError('Duplicate identity')
                identities.add(key)
                management_url = entry.get('whatsapp_management_url')
                if management_url is not None:
                    if not isinstance(management_url, str) or not 10 <= len(management_url) <= 300:
                        raise ValueError('Invalid WhatsApp management URL')
                    destination = urlsplit(management_url)
                    if (not management_url.startswith('https://') or destination.netloc != destination.hostname or
                            not re.fullmatch(r'(?:[a-z0-9-]+\.)+[a-z]{2,63}', destination.netloc) or destination.query or
                            not re.fullmatch(r'/[a-zA-Z0-9_/-]*', destination.path) or
                            not re.fullmatch(r'[a-zA-Z0-9_/-]*', destination.fragment) or
                            any(ord(char) <= 32 for char in management_url)):
                        raise ValueError('Invalid WhatsApp management URL')
                    self._whatsapp_management_urls[key] = management_url
                # A broker must not turn one shared home/service into two tenants.
                for field in ('broker_socket', 'office_socket', 'provider_socket', 'integration_socket',
                              'integration_configuration_socket', 'whatsapp_control_socket'):
                    if not entry.get(field):
                        continue
                    path = Path(entry[field])
                    if not path.is_absolute() or '..' in path.parts:
                        raise ValueError('Invalid service binding')
                    path = path.resolve()
                    owner = socket_owners.get(path)
                    if owner is not None and owner != org_id:
                        raise ValueError('Cross-organization service binding')
                    socket_owners[path] = org_id
                    if field == 'integration_socket':
                        access_path = path.parent / 'access.sock'
                        if access_path in access_owners and access_owners[access_path] != org_id:
                            raise ValueError('Cross-organization access binding')
                        access_owners[access_path] = org_id
                if entry.get('hermes_home'):
                    home = Path(entry['hermes_home']).expanduser()
                    if not home.is_absolute():
                        raise ValueError('Home must be absolute')
                    home = home.resolve()
                    if any(home == existing or home in existing.parents or existing in home.parents for existing in homes):
                        raise ValueError('Overlapping Hermes homes')
                    homes[home] = org_id
                if entry.get('office_socket'):
                    self._offices[key] = OperationClient(entry['office_socket'])
                if entry.get('integration_socket'):
                    self._integrations[key] = OperationClient(entry['integration_socket'])
                if entry.get('integration_configuration_socket'):
                    self._integration_configurations[key] = OperationClient(entry['integration_configuration_socket'])
                if entry.get('whatsapp_control_socket'):
                    self._whatsapp_controls[key] = OperationClient(entry['whatsapp_control_socket'])
                if entry.get('provider_socket'):
                    from backend.office_provider_service import OfficeProviderClient
                    from backend.provider_service import ProviderClient
                    path = Path(entry['provider_socket'])
                    if not path.is_absolute() or '..' in path.parts or key in self._providers:
                        raise ValueError('Invalid provider binding')
                    mode = entry.get('provider_mode', 'office')
                    if mode not in ('office', 'isolated'):
                        raise ValueError('Invalid provider mode')
                    self._providers[key] = (OfficeProviderClient if mode == 'office' else ProviderClient)(path)
                    policy = entry.get('provider_subscription_only')
                    if type(policy) is bool:
                        self._provider_policies[key] = policy
                if entry.get('computer_view_profile') == 'default' and key in self._providers and entry.get('provider_mode', 'office') == 'office':
                    self._computer_view[key] = self._providers[key]
                if entry.get('broker_socket'):
                    socket_path = Path(entry['broker_socket'])
                    if not socket_path.is_absolute() or key in self._operations or key in self._readers:
                        raise ValueError('Invalid broker binding')
                    self._operations[key] = OperationClient(socket_path)
                    if entry.get('profiles_owner_only') is True:
                        self._owner_only_profiles.add(key)
                    continue
                home = Path(entry['hermes_home']).expanduser()
                if not home.is_absolute():
                    raise ValueError('Home must be absolute')
                home = home.resolve()
                key = (org_id, agent_id)
                overlap = any(owner != org_id and (home == existing or home in existing.parents or
                              existing in home.parents) for existing, owner in homes.items())
                if key in self._readers or overlap:
                    raise ValueError('Duplicate or cross-organization home')
                homes[home] = org_id
                self._readers[key] = HermesReader(home, entry.get('timezone') or 'America/Sao_Paulo')
        except (OSError, ValueError, TypeError, KeyError, AttributeError, HTTPException):
            self._readers.clear()
            self._operations.clear()
            self._providers.clear()
            self._computer_view.clear()
            self._offices.clear()
            self._integrations.clear()
            self._integration_configurations.clear()
            self._owner_only_profiles.clear()
            self._whatsapp_management_urls.clear()
            self._whatsapp_controls.clear()
            self._provider_policies.clear()
            self.valid = False

    def control_socket(self, organization_id, agent_id):
        client = self._operations.get((organization_id, agent_id)) if self.valid else None
        return str(client.socket_path) if client is not None else None

    def profiles_owner_only(self, organization_id, agent_id):
        return self.valid and (organization_id, agent_id) in self._owner_only_profiles

    def whatsapp_management_url(self, organization_id, agent_id):
        return self._whatsapp_management_urls.get((organization_id, agent_id)) if self.valid else None

    def whatsapp_control_client(self, organization_id, agent_id):
        return self._whatsapp_controls.get((organization_id, agent_id)) if self.valid else None

    def provider_subscription_only(self, organization_id, agent_id):
        return self._provider_policies.get((organization_id, agent_id)) if self.valid else None

    def provider_policy_projection(self, organization_id, agent_id):
        """Private provisioning only: merge into the matching broker entry, never native/UI.

        Drain pending operations before replacing a generation. Legacy entries need
        explicit verification; never infer an unrestricted binding from absence.
        """
        policy = self.provider_subscription_only(organization_id, agent_id)
        if policy is None:
            raise ValueError('Unconfirmed provider policy')
        return dict(organization_id=organization_id, agent_id=agent_id, provider_subscription_only=policy)

    def provider_client(self, organization_id, agent_id):
        return self._providers.get((organization_id, agent_id)) if self.valid else None

    def computer_view_client(self, organization_id, agent_id):
        return self._computer_view.get((organization_id, agent_id)) if self.valid else None

    def office_client(self, organization_id, agent_id):
        return self._offices.get((organization_id, agent_id)) if self.valid else None

    def integration_client(self, organization_id, agent_id):
        return self._integrations.get((organization_id, agent_id)) if self.valid else None

    def integration_configuration_client(self, organization_id, agent_id):
        return self._integration_configurations.get((organization_id, agent_id)) if self.valid else None

    def whatsapp_access_client(self, organization_id, agent_id):
        integration = self.integration_client(organization_id, agent_id)
        return OperationClient(Path(integration.socket_path).parent / 'access.sock') if integration is not None else None

    def has(self, organization_id, agent_id):
        return (organization_id, agent_id) in self._readers or (organization_id, agent_id) in self._operations

    def snapshot(self, organization_id, agent_id):
        if not self.valid:
            raise failure(503, 'bindings_not_configured', 'A conexão operacional precisa ser verificada.')
        operation = self._operations.get((organization_id, agent_id))
        if operation:
            return operation.request('snapshot', organization_id, agent_id) | {'organization_id': organization_id, 'agent_id': agent_id}
        reader = self._readers.get((organization_id, agent_id))
        if reader is None:
            raise failure(503, 'agent_not_connected', 'Este agente ainda não tem uma conexão operacional configurada.')
        snapshot = reader.snapshot()
        snapshot.update(source='hermes-server', organization_id=organization_id, agent_id=agent_id)
        return snapshot

    def operation(self, name, organization_id, agent_id, **kwargs):
        operation = self._operations.get((organization_id, agent_id))
        if not self.valid or operation is None:
            raise failure(503, 'controls_not_connected', 'O controle deste agente ainda não foi conectado.')
        return operation.request(name, organization_id, agent_id, **kwargs)


def catalog_payload(rows, org_id, bindings):
    return {'source': 'supabase', 'read_only': True, 'observed_at': datetime.now(timezone.utc).isoformat(),
            'organization_id': org_id,
            'agents': [{'id': r['id'], 'organization_id': r['organization_id'], 'name': r.get('name'),
                        'role': r.get('role'), 'status': r.get('status'), 'workspace': '',
                        **({'whatsapp_management_url': link} if (link := bindings.whatsapp_management_url(org_id, r['id'])) else {}),
                        **({'whatsapp_managed_here': True} if bindings.whatsapp_control_client(org_id, r['id']) else {}),
                        'runtime_status': 'configured' if bindings.has(org_id, r['id']) else 'not_connected',
                        'runtime_label': 'Conexão cadastrada · consulte as rotinas' if bindings.has(org_id, r['id'])
                        else 'Aguardando conexão operacional',
                        'routines_total': None, 'routines_enabled': None, 'routines_paused': None,
                        'routines_attention': None, 'scheduler_last_seen_at': None}
                       for r in rows if r.get('status') != 'archived']}
