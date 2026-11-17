"""Local configuration records only: no activation, HTTP client or runtime effects."""
import hashlib
import ipaddress
import json
import os
from pathlib import Path
import re
import sqlite3
import stat
import tempfile
import threading
from urllib.parse import urlsplit
from uuid import UUID, uuid4

from fastapi import Request
from fastapi.responses import JSONResponse
from starlette.concurrency import run_in_threadpool

from backend.operations import BrokerError
from backend.platform import failure

MAX_BODY = 12288
MAX_VAULT_BYTES = MAX_BODY
MAX_CONFIGURATIONS = 24
DESTINATION_FIELDS = ('base_url', 'url', 'resource_url', 'authorization_url', 'token_url', 'client_id', 'redirect_uri')
SCOPE_KEYS = ('organization_id', 'agent_id', 'profile_id')
SECRET_FIELDS = {'none': (), 'api_key': ('api_key',), 'bearer': ('token',),
                 'basic': ('username', 'password'), 'oauth2': ('client_secret',)}
ERRORS = {
    'invalid_change': (400, 'Confira os campos da configuração.'),
    'revision_conflict': (409, 'A configuração mudou. Atualize antes de salvar.'),
    'idempotency_conflict': (409, 'Esta solicitação já foi usada para outra alteração.'),
    'configuration_limit': (409, 'O limite de configurações deste agente foi atingido.'),
    'configuration_unavailable': (503, 'O armazenamento privado de configurações não está disponível.'),
    'profile_unsupported': (409, 'O armazenamento de configurações não atende este perfil.'),
    'not_found': (404, 'Esta configuração não está disponível para este agente.'),
}


def uuid(value):
    if not isinstance(value, str) or str(UUID(value)) != value:
        raise ValueError('Invalid identifier')
    return value


def text(value, maximum, empty=False):
    if (not isinstance(value, str) or len(value) > maximum or
            not empty and not value.strip() or any(ord(c) < 32 or ord(c) == 127 for c in value)):
        raise ValueError('Invalid text')
    return value.strip()


def public_url(value):
    """Lexical checks only. Never resolve hosts or request a configured URL."""
    text(value, 2048)
    if any(c.isspace() for c in value) or '\\' in value or '%' in value:
        raise ValueError('Invalid public URL')
    parsed = urlsplit(value)
    host = parsed.hostname
    if (parsed.scheme != 'https' or not host or parsed.username is not None or
            parsed.password is not None or parsed.query or parsed.fragment or '?' in value or '#' in value):
        raise ValueError('Invalid public URL')
    if parsed.port is not None and not 1 <= parsed.port <= 65535:
        raise ValueError('Invalid public URL')
    host = host.rstrip('.').lower()
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None:
        if not address.is_global:
            raise ValueError('Invalid public URL')
    else:
        labels = host.split('.')
        if (len(labels) < 2 or len(host) > 253 or
                any(not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label) for label in labels) or
                any(label in ('localhost', 'local', 'internal') for label in labels) or
                labels[-1] in ('invalid', 'test', 'example') or
                not re.fullmatch(r'[a-z]{2,63}', labels[-1])):
            raise ValueError('Invalid public URL')
    return value


def configuration(value, include_credentials=True):
    allowed = {'id', 'name', 'kind', 'auth_type', 'settings'} | ({'credentials'} if include_credentials else set())
    if not isinstance(value, dict) or set(value) != allowed:
        raise ValueError('Invalid configuration')
    identifier = uuid(value['id']) if value['id'] is not None else None
    name = text(value['name'], 120)
    kind, auth = value['kind'], value['auth_type']
    if (not isinstance(kind, str) or not isinstance(auth, str) or
            kind not in ('api', 'oauth2', 'mcp') or auth not in SECRET_FIELDS or
            kind == 'api' and auth == 'oauth2' or kind == 'oauth2' and auth != 'oauth2' or
            kind == 'mcp' and auth == 'basic'):
        raise ValueError('Invalid authentication type')
    raw = value['settings']
    if not isinstance(raw, dict):
        raise ValueError('Invalid settings')
    required = {'base_url'} if kind == 'api' else set() if kind == 'oauth2' else {'url', 'transport'}
    optional = {'header_name'} if kind in ('api', 'mcp') and auth == 'api_key' else set()
    if kind == 'oauth2':
        optional.add('resource_url')
    if auth == 'oauth2':
        required |= {'authorization_url', 'token_url', 'client_id', 'scopes', 'redirect_uri'}
    if not required <= set(raw) or set(raw) - required - optional:
        raise ValueError('Invalid settings')
    settings = {}
    for key, item in raw.items():
        if key.endswith('_url') or key in ('url', 'redirect_uri'):
            settings[key] = public_url(item)
        elif key == 'transport':
            if item not in ('streamable_http', 'sse'):
                raise ValueError('Invalid transport')
            settings[key] = item
        elif key == 'header_name':
            if (not isinstance(item, str) or not re.fullmatch(r'[A-Za-z][A-Za-z0-9-]{0,63}', item) or
                    item.lower() in {'accept', 'host', 'connection', 'content-length', 'content-type', 'transfer-encoding',
                        'proxy-authorization', 'proxy-authenticate', 'cookie', 'set-cookie', 'origin', 'referer',
                        'forwarded', 'x-forwarded-for', 'x-forwarded-host', 'x-forwarded-proto',
                        'mcp-session-id', 'mcp-protocol-version', 'upgrade', 'te', 'trailer'}):
                raise ValueError('Invalid header name')
            settings[key] = item
        else:
            settings[key] = text(item, 1000 if key == 'scopes' else 256, empty=key == 'scopes')
    result = dict(id=identifier, name=name, kind=kind, auth_type=auth, settings=settings)
    if include_credentials:
        credentials = value['credentials']
        if not isinstance(credentials, dict) or set(credentials) - set(SECRET_FIELDS[auth]):
            raise ValueError('Invalid credential fields')
        for item in credentials.values():
            # Preserve secret bytes; whitespace is meaningful, empty values are rejected.
            if not isinstance(item, str) or not 1 <= len(item) <= 2048 or any(ord(c) < 32 or ord(c) == 127 for c in item):
                raise ValueError('Invalid credential value')
        result['credentials'] = dict(credentials)
    return result


def change_body(value, remove=False):
    fields = {'idempotency_key', 'expected_revision'} | (set() if remove else {'configuration'})
    if (not isinstance(value, dict) or set(value) != fields or
            type(value.get('expected_revision')) is not int or not 0 <= value['expected_revision'] < 2147483647):
        raise ValueError('Invalid change')
    result = dict(value, idempotency_key=uuid(value['idempotency_key']))
    if not remove:
        result['configuration'] = configuration(value['configuration'])
        if (result['configuration']['id'] is None) != (result['expected_revision'] == 0):
            raise ValueError('Invalid creation revision')
    elif value['expected_revision'] == 0:
        raise ValueError('Invalid removal revision')
    # The Unix protocol serializes with ASCII escaping and has a 16 KiB envelope.
    # Bound the normalized body too, so Unicode cannot expand past that envelope.
    if len(json.dumps(result, separators=(',', ':')).encode()) > MAX_BODY:
        raise ValueError('Invalid change size')
    return result


class FileCredentialVault:
    """Private directory supplied by the broker, never by an HTTP request.

    Atomic files have opaque names and 0600 permissions. This stores configuration
    secrets only; it never opens environment, provider auth or Hermes files.
    """
    def __init__(self, directory):
        self.directory = Path(directory)
        if self.directory.is_symlink():
            raise BrokerError('configuration_unavailable', 503)
        self.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.directory.chmod(0o700)

    def _path(self, reference):
        uuid(reference)
        return self.directory / reference

    def put(self, value):
        data = json.dumps(value, separators=(',', ':')).encode()
        if len(data) > MAX_VAULT_BYTES:
            raise BrokerError('configuration_unavailable', 503)
        reference = str(uuid4())
        handle, temporary = tempfile.mkstemp(dir=self.directory, prefix='.pending-')
        try:
            with os.fdopen(handle, 'wb') as stream:
                os.fchmod(stream.fileno(), 0o600)
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self._path(reference))
            return reference
        finally:
            if os.path.exists(temporary):
                os.unlink(temporary)

    def get(self, reference):
        descriptor = os.open(self._path(reference), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            metadata = os.fstat(descriptor)
            if (not stat.S_ISREG(metadata.st_mode) or stat.S_IMODE(metadata.st_mode) != 0o600 or
                    metadata.st_size > MAX_VAULT_BYTES):
                raise BrokerError('configuration_unavailable', 503)
            with os.fdopen(descriptor, 'rb', closefd=False) as stream:
                data = stream.read(MAX_VAULT_BYTES + 1)
            if len(data) > MAX_VAULT_BYTES:
                raise BrokerError('configuration_unavailable', 503)
            return json.loads(data)
        finally:
            os.close(descriptor)

    def delete(self, reference):
        self._path(reference).unlink(missing_ok=True)


class IntegrationConfigurationStore:
    """CAS records with secret values kept exclusively in an injected private vault.

    A failed/crashed cross-store write can leave an unreferenced private vault file;
    no record is published until SQLite commits. Never delete vault files by scanning
    a caller-supplied directory. The store does not activate any configuration.
    """
    def __init__(self, database, scope, vault=None):
        self.scope = tuple(scope)
        if len(self.scope) != 3 or not isinstance(self.scope[2], str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', self.scope[2]):
            raise ValueError('Invalid scope')
        uuid(self.scope[0]); uuid(self.scope[1])
        self.vault = vault
        self.db = sqlite3.connect(database, isolation_level=None, check_same_thread=False)
        self.db.execute('CREATE TABLE IF NOT EXISTS integration_configurations (scope TEXT, id TEXT, data TEXT, credential_ref TEXT, PRIMARY KEY(scope,id))')
        self.db.execute('CREATE TABLE IF NOT EXISTS integration_configuration_commands (scope TEXT, actor TEXT, key TEXT, request_ref TEXT, result TEXT, PRIMARY KEY(scope,actor,key))')
        self.lock = threading.RLock()

    @property
    def scope_key(self):
        return json.dumps(self.scope, separators=(',', ':'))

    def _snapshot(self):
        rows = self.db.execute('SELECT data FROM integration_configurations WHERE scope=? ORDER BY id', (self.scope_key,)).fetchall()
        return dict(zip(SCOPE_KEYS, self.scope), configurations=[json.loads(row[0]) for row in rows], available=self.vault is not None)

    def snapshot(self):
        with self.lock:
            return self._snapshot()

    def mutate(self, actor_id, body, identifier=None):
        try:
            uuid(actor_id)
            body = change_body(body, remove=identifier is not None)
            if identifier is not None:
                uuid(identifier)
        except (ValueError, TypeError, AttributeError):
            raise BrokerError('invalid_change', 400) from None
        if self.vault is None:
            raise BrokerError('configuration_unavailable', 503)
        digest = hashlib.sha256(json.dumps(dict(body=body, remove=identifier), sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        new_refs, old_ref, invalidated_runtime_ref = [], None, None
        with self.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                old = self.db.execute('SELECT request_ref,result FROM integration_configuration_commands WHERE scope=? AND actor=? AND key=?',
                    (self.scope_key, actor_id, body['idempotency_key'])).fetchone()
                if old:
                    if self.vault.get(old[0]) != {'digest': digest}:
                        raise BrokerError('idempotency_conflict', 409)
                    result = self._snapshot()
                    self.db.execute('COMMIT')
                    return result
                item = body.get('configuration')
                identifier = identifier or item['id'] or str(uuid4())
                previous = self.db.execute('SELECT data,credential_ref FROM integration_configurations WHERE scope=? AND id=?', (self.scope_key, identifier)).fetchone()
                if previous is None and body['expected_revision'] != 0:
                    raise BrokerError('not_found', 404)
                previous_data = json.loads(previous[0]) if previous else None
                if previous_data and previous_data['revision'] != body['expected_revision']:
                    raise BrokerError('revision_conflict', 409)
                if previous:
                    old_ref = previous[1]
                if item is None:
                    self.db.execute('DELETE FROM integration_configurations WHERE scope=? AND id=?', (self.scope_key, identifier))
                else:
                    if not previous and len(self._snapshot()['configurations']) >= MAX_CONFIGURATIONS:
                        raise BrokerError('configuration_limit', 409)
                    same_destination = (previous_data is not None and previous_data['kind'] == item['kind'] and
                        previous_data['auth_type'] == item['auth_type'] and all(
                            previous_data['settings'].get(field) == item['settings'].get(field) for field in DESTINATION_FIELDS))
                    credentials = self.vault.get(old_ref) if old_ref and same_destination else {}
                    credentials.update(item['credentials'])
                    required = set(SECRET_FIELDS[item['auth_type']]) if item['auth_type'] != 'oauth2' else set()
                    if not required <= set(credentials):
                        raise BrokerError('invalid_change', 400)
                    reference = self.vault.put(credentials)
                    new_refs.append(reference)
                    public = {key: value for key, value in item.items() if key != 'credentials'}
                    public.update(id=identifier, revision=body['expected_revision'] + 1, state='configured', verification='not_verified', secret_fields_set=sorted(credentials))
                    self.db.execute('INSERT OR REPLACE INTO integration_configurations VALUES (?,?,?,?)',
                        (self.scope_key, identifier, json.dumps(public), reference))
                result = self._snapshot()
                # Configuration edits/removal invalidate authorization and tool proof atomically.
                # Preserve execution receipts (including uncertain outcomes) to prevent replay.
                if self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='integration_runtime'").fetchone():
                    runtime_row = self.db.execute('SELECT private_ref FROM integration_runtime WHERE scope=? AND id=?',
                                                  (self.scope_key, identifier)).fetchone()
                    invalidated_runtime_ref = runtime_row[0] if runtime_row else None
                    self.db.execute('DELETE FROM integration_runtime WHERE scope=? AND id=?', (self.scope_key, identifier))
                request_ref = self.vault.put({'digest': digest})
                new_refs.append(request_ref)
                self.db.execute('INSERT INTO integration_configuration_commands VALUES (?,?,?,?,?)',
                    (self.scope_key, actor_id, body['idempotency_key'], request_ref, json.dumps(result)))
                self.db.execute('COMMIT')
            except Exception as exc:
                if self.db.in_transaction:
                    self.db.execute('ROLLBACK')
                for reference in new_refs:
                    try: self.vault.delete(reference)
                    except Exception: pass
                if isinstance(exc, BrokerError):
                    raise
                raise BrokerError('configuration_unavailable', 503) from None
            if old_ref:
                try: self.vault.delete(old_ref)
                except Exception: pass
            if invalidated_runtime_ref:
                try: self.vault.delete(invalidated_runtime_ref)
                except Exception: pass
            return result


def public_snapshot(data, scope, role):
    """Revalidate broker output and construct the public allowlist from scratch."""
    try:
        if not isinstance(data, dict) or any(data.get(key) != value for key, value in zip(SCOPE_KEYS, scope)) or type(data.get('available')) is not bool:
            raise ValueError('Invalid scope')
        rows = data['configurations']
        if not isinstance(rows, list) or len(rows) > MAX_CONFIGURATIONS:
            raise ValueError('Invalid configurations')
        result = []
        for row in rows:
            item = configuration({key: row[key] for key in ('id', 'name', 'kind', 'auth_type', 'settings')}, include_credentials=False)
            uuid(item['id'])
            fields = row['secret_fields_set']
            if (row['state'] != 'configured' or row['verification'] != 'not_verified' or type(row['revision']) is not int or
                    not 1 <= row['revision'] <= 2147483647 or not isinstance(fields, list) or
                    any(not isinstance(field, str) or field not in SECRET_FIELDS[item['auth_type']] for field in fields) or len(set(fields)) != len(fields)):
                raise ValueError('Invalid configuration state')
            item.update(revision=row['revision'], state='configured', verification='not_verified', secret_fields_set=sorted(fields))
            result.append(item)
        if len({item['id'] for item in result}) != len(result):
            raise ValueError('Duplicate configuration')
        return dict(zip(SCOPE_KEYS, scope), configurations=result, available=data['available'], read_only=role not in ('owner', 'operator'))
    except (ValueError, TypeError, KeyError, AttributeError):
        raise BrokerError('configuration_unavailable', 503) from None


def register_configuration_routes(app, *, agent_context, member_role, bindings):
    from backend.tenant_integrations import PROFILE, browser_boundary

    def invoke(operation, request, organization_id, agent_id, profile_id, body=None, identifier=None):
        context = agent_context(request, organization_id, agent_id, mutate=body is not None)
        user, token, org, agent = context[:4]
        role = context[4] if len(context) == 5 else member_role(user, token, org)
        if not isinstance(profile_id, str) or not PROFILE.fullmatch(profile_id):
            raise failure(400, 'profile_required', 'Escolha o perfil do agente para consultar suas configurações.')
        if body is not None and role not in ('owner', 'operator'):
            raise failure(403, 'operator_required', 'Alterações exigem acesso de operação.')
        scope = (org, agent, profile_id)
        client = bindings.integration_configuration_client(org, agent) if bindings is not None and hasattr(bindings, 'integration_configuration_client') else None
        if client is None:
            client = bindings.integration_client(org, agent) if bindings is not None and hasattr(bindings, 'integration_client') else None
        if client is None:
            if body is not None:
                raise failure(503, 'configuration_unavailable', ERRORS['configuration_unavailable'][1])
            return public_snapshot(dict(zip(SCOPE_KEYS, scope), configurations=[], available=False), scope, role)
        kwargs = dict(profile_id=profile_id, actor_id=user['id'])
        if body is not None:
            kwargs['body'] = body
        if identifier is not None:
            kwargs['configuration_id'] = identifier
        try:
            return public_snapshot(client.request(operation, org, agent, **kwargs), scope, role)
        except BrokerError as exc:
            code = exc.code if exc.code in ERRORS else 'configuration_unavailable'
            status, message = ERRORS[code]
            raise failure(status, code, message) from None

    def response(data):
        return JSONResponse(data, headers={'Cache-Control': 'no-store', 'Referrer-Policy': 'no-referrer', 'X-Content-Type-Options': 'nosniff'})

    @app.get('/api/agents/{agent_id}/integrations/configurations')
    async def configurations_get(agent_id: str, request: Request, organization_id: str = None, profile_id: str = None):
        browser_boundary(request)
        return response(await run_in_threadpool(invoke, 'integration_configurations', request, organization_id, agent_id, profile_id))

    async def write(agent_id, request, organization_id, profile_id, identifier=None):
        browser_boundary(request, mutate=True)
        raw = bytearray()
        async for chunk in request.stream():
            if len(raw) + len(chunk) > MAX_BODY:
                raise failure(413, 'invalid_change', 'A configuração excedeu o limite permitido.')
            raw.extend(chunk)
        try:
            if identifier is not None:
                uuid(identifier)
            body = change_body(json.loads(raw), remove=identifier is not None)
        except (ValueError, TypeError, KeyError, AttributeError):
            raise failure(400, 'invalid_change', ERRORS['invalid_change'][1]) from None
        operation = 'integration_configuration_remove' if identifier else 'integration_configuration_save'
        return response(await run_in_threadpool(invoke, operation, request, organization_id, agent_id, profile_id, body, identifier))

    @app.post('/api/agents/{agent_id}/integrations/configurations')
    async def configurations_save(agent_id: str, request: Request, organization_id: str = None, profile_id: str = None):
        return await write(agent_id, request, organization_id, profile_id)

    @app.post('/api/agents/{agent_id}/integrations/configurations/{configuration_id}/remove')
    async def configurations_remove(agent_id: str, configuration_id: str, request: Request, organization_id: str = None, profile_id: str = None):
        return await write(agent_id, request, organization_id, profile_id, configuration_id)
