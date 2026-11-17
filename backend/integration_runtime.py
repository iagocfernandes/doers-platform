"""Opt-in integration runtime. All provider I/O is injected by the caller.

SQLite holds scoped state and opaque vault references. OAuth material, request
fingerprints and execution results live in the private credential vault. Merely
constructing this object never contacts a provider or activates Hermes tools.
"""
import base64
import copy
import hashlib
import hmac
import json
import math
import re
import secrets
import time
from urllib.parse import urlencode
from uuid import uuid4

from backend.integration_configurations import SCOPE_KEYS, public_url, uuid
from backend.integration_protocols import IntegrationProtocolError
from backend.operations import BrokerError

MAX_COMMANDS = 256
MAX_TOOLS = 24
MAX_JSON = 8192
AUTHORIZATION_TTL = 600
TOOL_NAME = re.compile(r'[A-Za-z][A-Za-z0-9_.-]{0,63}\Z')
SENSITIVE_KEYS = re.compile(r'(?:token|secret|password|authorization|credential|code_verifier|api.?key)', re.I)


def _json(value, limit=MAX_JSON):
    count = [0]
    def visit(item, depth=0):
        count[0] += 1
        if depth > 12 or count[0] > 2048:
            raise BrokerError('integration_invalid_input', 400)
        if isinstance(item, dict):
            if any(not isinstance(key, str) for key in item):
                raise BrokerError('integration_invalid_input', 400)
            for child in item.values():
                visit(child, depth + 1)
        elif isinstance(item, list):
            for child in item:
                visit(child, depth + 1)
        elif item is not None and type(item) not in (str, int, float, bool):
            raise BrokerError('integration_invalid_input', 400)
    visit(value)
    try:
        encoded = json.dumps(value, separators=(',', ':'), allow_nan=False)
    except (ValueError, TypeError, RecursionError):
        raise BrokerError('integration_invalid_input', 400) from None
    if len(encoded.encode()) > limit:
        raise BrokerError('integration_invalid_input', 400)
    return encoded


def _schema(schema, value=None, *, validate=False, depth=0):
    """Fail closed on schemas outside this explicitly supported JSON subset.

    No remote references, regex evaluation or implicit type coercion. Unsupported
    catalogs are rejected during verification, before they become executable.
    """
    if depth > 8:
        raise BrokerError('integration_invalid_catalog', 502)
    if schema is True or schema == {}:
        return
    if schema is False:
        if validate:
            raise BrokerError('integration_invalid_arguments', 400)
        return
    allowed = {'type', 'description', 'title', 'properties', 'required', 'additionalProperties',
               'items', 'enum', 'minimum', 'maximum', 'minLength', 'maxLength', 'minItems', 'maxItems'}
    if (depth > 8 or not isinstance(schema, dict) or set(schema) - allowed or
            schema.get('type') not in ('object', 'array', 'string', 'integer', 'number', 'boolean', 'null')):
        raise BrokerError('integration_invalid_catalog', 502)
    kind = schema['type']
    contextual = {'properties': ('object',), 'required': ('object',), 'additionalProperties': ('object',),
                  'items': ('array',), 'minimum': ('integer', 'number'), 'maximum': ('integer', 'number'),
                  'minLength': ('string',), 'maxLength': ('string',), 'minItems': ('array',), 'maxItems': ('array',)}
    if any(key in schema and kind not in kinds for key, kinds in contextual.items()):
        raise BrokerError('integration_invalid_catalog', 502)
    if any(key in schema and (not isinstance(schema[key], str) or len(schema[key]) > 1000) for key in ('description', 'title')):
        raise BrokerError('integration_invalid_catalog', 502)
    props = schema.get('properties', {})
    required = schema.get('required', [])
    if (not isinstance(props, dict) or len(props) > 64 or
            any(not isinstance(key, str) or len(key) > 120 for key in props) or
            not isinstance(required, list) or any(key not in props for key in required) or
            type(schema.get('additionalProperties', False)) is not bool):
        raise BrokerError('integration_invalid_catalog', 502)
    for child in props.values():
        _schema(child, depth=depth + 1)
    if kind == 'array':
        _schema(schema.get('items'), depth=depth + 1)
    for name in ('minimum', 'maximum', 'minLength', 'maxLength', 'minItems', 'maxItems'):
        bound = schema.get(name)
        if name in schema and (type(bound) not in (int, float) or not math.isfinite(bound) or
                               name not in ('minimum', 'maximum') and (type(bound) is not int or bound < 0)):
            raise BrokerError('integration_invalid_catalog', 502)
    if 'enum' in schema and (not isinstance(schema['enum'], list) or not schema['enum']):
        raise BrokerError('integration_invalid_catalog', 502)
    if not validate:
        return
    valid = {'object': isinstance(value, dict), 'array': isinstance(value, list),
             'string': isinstance(value, str), 'integer': type(value) is int,
             'number': type(value) in (int, float), 'boolean': type(value) is bool,
             'null': value is None}[kind]
    if not valid or 'enum' in schema and not any(type(value) is type(item) and value == item for item in schema['enum']):
        raise BrokerError('integration_invalid_arguments', 400)
    if kind == 'object':
        if any(key not in value for key in required) or not schema.get('additionalProperties', False) and set(value) - set(props):
            raise BrokerError('integration_invalid_arguments', 400)
        for key, item in value.items():
            if key in props:
                _schema(props[key], item, validate=True, depth=depth + 1)
    if kind == 'array':
        for item in value:
            _schema(schema['items'], item, validate=True, depth=depth + 1)
    for low, high, measure in (('minimum', 'maximum', value if kind in ('integer', 'number') else None),
                              ('minLength', 'maxLength', len(value) if kind == 'string' else None),
                              ('minItems', 'maxItems', len(value) if kind == 'array' else None)):
        if measure is not None and (low in schema and measure < schema[low] or high in schema and measure > schema[high]):
            raise BrokerError('integration_invalid_arguments', 400)


class IntegrationRuntime:
    def __init__(self, store, protocols, *, clock=time.time, allowed_redirect_uris=()):
        if store.vault is None:
            raise BrokerError('integration_unavailable', 503)
        self.store, self.protocols, self.clock = store, protocols, clock
        self.allowed_redirect_uris = frozenset(public_url(uri) for uri in allowed_redirect_uris)
        self.db, self.lock, self.vault = store.db, store.lock, store.vault
        with self.lock:
            self.db.execute('CREATE TABLE IF NOT EXISTS integration_runtime (scope TEXT, id TEXT, revision INTEGER, state TEXT, private_ref TEXT, busy TEXT, PRIMARY KEY(scope,id))')
            self.db.execute('CREATE TABLE IF NOT EXISTS integration_runtime_commands (scope TEXT, actor TEXT, key TEXT, id TEXT, revision INTEGER, operation TEXT, request_ref TEXT, result_ref TEXT, outcome TEXT, PRIMARY KEY(scope,actor,key))')

    @property
    def scope_key(self):
        return self.store.scope_key

    def _identity(self, actor, identifier=None):
        try:
            uuid(actor)
            if identifier is not None:
                uuid(identifier)
        except (ValueError, TypeError, AttributeError):
            raise BrokerError('integration_invalid_input', 400) from None

    def _configuration(self, identifier, revision=None):
        row = self.db.execute('SELECT data,credential_ref FROM integration_configurations WHERE scope=? AND id=?',
                              (self.scope_key, identifier)).fetchone()
        if row is None:
            raise BrokerError('not_found', 404)
        config = json.loads(row[0])
        if revision is not None and config['revision'] != revision:
            raise BrokerError('revision_conflict', 409)
        return config, row[1]

    def _record(self, config):
        row = self.db.execute('SELECT revision,state,private_ref,busy FROM integration_runtime WHERE scope=? AND id=?',
                              (self.scope_key, config['id'])).fetchone()
        if row is None or row[0] != config['revision']:
            return {'state': 'configured', 'verification': 'not_verified', 'tools': []}, {}, None, None
        return json.loads(row[1]), self.vault.get(row[2]) if row[2] else {}, row[2], row[3]

    def _scope(self, **value):
        return dict(zip(SCOPE_KEYS, self.store.scope), **value)

    def _public(self, config, state):
        return self._scope(connection=dict(id=config['id'], revision=config['revision'],
            state=state['state'], verification=state['verification'], tools=copy.deepcopy(state.get('tools', [])),
            requires_approval=True, **({'error': state['error']} if state.get('error') else {})))

    def status(self, actor, identifier):
        self._identity(actor, identifier)
        with self.lock:
            config, _ = self._configuration(identifier)
            state, _, _, _ = self._record(config)
            return self._public(config, state)

    def snapshot(self, actor):
        self._identity(actor)
        with self.lock:
            configs = self.store._snapshot()['configurations']
            connections = []
            for config in configs:
                item = self._public(config, self._record(config)[0])['connection']
                item['tool_count'], item['tools'] = len(item['tools']), []
                connections.append(item)
            result = self._scope(connections=connections)
            _json(result)
            return result

    def _delete(self, reference):
        if reference:
            try:
                self.vault.delete(reference)
            except Exception:
                pass

    def _write(self, config, state, private, busy):
        """Caller owns a transaction; publish only after checking current revision."""
        self._configuration(config['id'], config['revision'])
        old = self.db.execute('SELECT private_ref FROM integration_runtime WHERE scope=? AND id=?',
                              (self.scope_key, config['id'])).fetchone()
        reference = self.vault.put(private) if private else None
        try:
            self.db.execute('INSERT OR REPLACE INTO integration_runtime VALUES (?,?,?,?,?,?)',
                            (self.scope_key, config['id'], config['revision'], _json(state), reference, busy))
        except Exception:
            self._delete(reference)
            raise
        return reference, old[0] if old else None

    def _credentials(self, config, private):
        current, reference = self._configuration(config['id'], config['revision'])
        credentials = self.vault.get(reference)
        if current['auth_type'] == 'oauth2':
            token = private.get('oauth', {})
            if not token.get('access_token'):
                raise BrokerError('integration_authorization_required', 409)
            credentials = dict(credentials, access_token=token['access_token'])
        return credentials

    def _redact(self, value, secret_values):
        if isinstance(value, dict):
            return {self._redact(str(key), secret_values): '[REDACTED]' if SENSITIVE_KEYS.search(str(key)) else self._redact(item, secret_values)
                    for key, item in value.items()}
        if isinstance(value, list):
            return [self._redact(item, secret_values) for item in value]
        if isinstance(value, str):
            for secret in sorted(set(secret_values), key=len, reverse=True):
                if secret:
                    value = value.replace(secret, '[REDACTED]')
            value = re.sub(r'(?i)\bBearer\s+[^\s"<>]+', 'Bearer [REDACTED]', value)
        return value

    def _secrets(self, config, private):
        _, reference = self._configuration(config['id'], config['revision'])
        values = list(self.vault.get(reference).values())
        values.extend(value for key, value in private.get('oauth', {}).items() if key in ('access_token', 'refresh_token') and isinstance(value, str))
        values.extend(value for key, value in private.get('pending', {}).items() if key == 'verifier' and isinstance(value, str))
        return [value for value in values if isinstance(value, str)]

    def _token(self, config, form):
        _, reference = self._configuration(config['id'], config['revision'])
        secret = self.vault.get(reference).get('client_secret')
        try:
            token = self.protocols.oauth_token(config['settings']['token_url'], form, client_secret=secret)
        except Exception:
            raise BrokerError('integration_authorization_failed', 502) from None
        try:
            self._configuration(config['id'], config['revision'])
            if (not isinstance(token, dict) or not isinstance(token.get('access_token'), str) or
                    not 1 <= len(token['access_token']) <= 2048 or
                    any(ord(c) < 33 or ord(c) > 126 for c in token['access_token']) or
                    str(token.get('token_type', '')).lower() != 'bearer'):
                raise ValueError('Invalid token')
            expiry = token.get('expires_in', 3600)
            if type(expiry) not in (int, float) or not math.isfinite(expiry) or not 1 <= expiry <= 31536000:
                raise ValueError('Invalid expiry')
            result = {'access_token': token['access_token'], 'expires_at': self.clock() + expiry, 'token_type': 'Bearer'}
            for key in ('refresh_token', 'scope'):
                if key in token:
                    if not isinstance(token[key], str) or not (0 if key == 'scope' else 1) <= len(token[key]) <= 2048 or any(ord(c) < 32 or ord(c) == 127 for c in token[key]):
                        raise ValueError('Invalid token field')
                    result[key] = token[key]
            return result
        except BrokerError:
            raise
        except Exception:
            raise BrokerError('integration_authorization_failed', 502) from None

    def _refresh(self, config, state, private, command_key):
        if config['auth_type'] != 'oauth2':
            return private
        token = private.get('oauth', {})
        if not token.get('access_token'):
            raise BrokerError('integration_authorization_required', 409)
        if token['expires_at'] > self.clock() + 30:
            return private
        if not token.get('refresh_token'):
            raise BrokerError('integration_authorization_required', 409)
        form = {'grant_type': 'refresh_token', 'refresh_token': token['refresh_token'],
                'client_id': config['settings']['client_id']}
        if config['kind'] == 'mcp' or config['settings'].get('resource_url'):
            form['resource'] = config['settings'].get('resource_url') or config['settings']['url']
        updated = self._token(config, form)
        updated.setdefault('refresh_token', token['refresh_token'])
        private = dict(private, oauth=updated)
        # Persist rotated refresh tokens before subsequent probe/tool I/O.
        self.db.execute('BEGIN IMMEDIATE')
        new_ref = None
        try:
            new_ref, old_ref = self._write(config, state, private, command_key)
            self.db.execute('COMMIT')
        except Exception:
            if self.db.in_transaction:
                self.db.execute('ROLLBACK')
            self._delete(new_ref)
            raise
        self._delete(old_ref)
        return private

    def _run(self, actor, identifier, revision, key, operation, payload, perform):
        self._identity(actor, identifier)
        try:
            uuid(key)
        except (ValueError, TypeError, AttributeError):
            raise BrokerError('integration_invalid_input', 400) from None
        if type(revision) is not int or not 1 <= revision <= 2147483647:
            raise BrokerError('integration_invalid_input', 400)
        digest = hashlib.sha256(_json(dict(id=identifier, revision=revision, operation=operation, payload=payload)).encode()).hexdigest()
        with self.lock:
            self.db.execute('BEGIN IMMEDIATE')
            request_ref = new_ref = None
            try:
                config, _ = self._configuration(identifier, revision)
                old = self.db.execute('SELECT request_ref,result_ref,outcome FROM integration_runtime_commands WHERE scope=? AND actor=? AND key=?',
                                      (self.scope_key, actor, key)).fetchone()
                if old:
                    if self.vault.get(old[0]) != {'digest': digest}:
                        raise BrokerError('idempotency_conflict', 409)
                    if old[2] in ('pending', 'uncertain'):
                        raise BrokerError('integration_execution_uncertain' if operation == 'execute' else 'integration_operation_pending', 409)
                    result = self.vault.get(old[1])
                    self.db.execute('COMMIT')
                    if 'error_code' in result:
                        raise BrokerError(result['error_code'], result['status'])
                    # Replays prove an operation's outcome, not a current connection.
                    current_state, current_private, _, _ = self._record(config)
                    refreshed = self._public(config, current_state)
                    if 'execution' in result:
                        refreshed['execution'] = result['execution']
                    if 'revocation' in result:
                        refreshed['revocation'] = result['revocation']
                    authorization = result.get('authorization')
                    if authorization and current_private.get('pending', {}).get('attempt_id') == authorization['attempt_id']:
                        refreshed['authorization'] = authorization
                    return refreshed
                state, private, _, busy = self._record(config)
                if busy:
                    raise BrokerError('integration_operation_pending', 409)
                if operation == 'execute' and self.db.execute("SELECT 1 FROM integration_runtime_commands WHERE scope=? AND id=? AND operation='execute' AND outcome IN ('pending','uncertain') LIMIT 1", (self.scope_key, identifier)).fetchone():
                    raise BrokerError('integration_execution_uncertain', 409)
                count = self.db.execute('SELECT COUNT(*) FROM integration_runtime_commands WHERE scope=?', (self.scope_key,)).fetchone()[0]
                if count >= MAX_COMMANDS:
                    raise BrokerError('integration_command_limit', 409)
                request_ref = self.vault.put({'digest': digest})
                self.db.execute('INSERT INTO integration_runtime_commands VALUES (?,?,?,?,?,?,?,?,?)',
                                (self.scope_key, actor, key, identifier, revision, operation, request_ref, None, 'pending'))
                new_ref, old_ref = self._write(config, state, private, key)
                self.db.execute('COMMIT')
                self._delete(old_ref)
            except Exception:
                if self.db.in_transaction:
                    self.db.execute('ROLLBACK')
                    self._delete(request_ref)
                    self._delete(new_ref)
                raise
            started = [False]
            try:
                state, private, extra = perform(config, copy.deepcopy(state), private, started)
                result = dict(self._public(config, state), **extra)
                _json(result)
                self.db.execute('BEGIN IMMEDIATE')
                new_ref = result_ref = None
                try:
                    new_ref, old_ref = self._write(config, state, private, None)
                    result_ref = self.vault.put(result)
                    self.db.execute("UPDATE integration_runtime_commands SET result_ref=?,outcome='complete' WHERE scope=? AND actor=? AND key=?",
                                    (result_ref, self.scope_key, actor, key))
                    self.db.execute('COMMIT')
                except Exception:
                    if self.db.in_transaction:
                        self.db.execute('ROLLBACK')
                    self._delete(new_ref)
                    self._delete(result_ref)
                    raise
                self._delete(old_ref)
                return result
            except Exception as exc:
                uncertain = operation == 'execute' and started[0]
                code = 'integration_execution_uncertain' if uncertain else exc.code if isinstance(exc, BrokerError) else 'integration_operation_failed'
                status = 409 if uncertain else exc.status if isinstance(exc, BrokerError) and hasattr(exc, 'status') else 502
                # Never persist provider exception text, code, arguments or credentials.
                self.db.execute('BEGIN IMMEDIATE')
                try:
                    current, _ = self._configuration(identifier)
                    if current['revision'] == revision:
                        latest_state, latest_private, _, _ = self._record(current)
                        if code not in ('integration_approval_required', 'integration_unknown_tool', 'integration_invalid_arguments',
                                        'integration_authorization_invalid', 'integration_verification_required'):
                            latest_state = {'state': 'error', 'verification': 'not_verified', 'tools': [], 'error': code}
                        error_ref, old_ref = self._write(config, latest_state, latest_private, None)
                    else:
                        old_ref = None
                    result_ref = self.vault.put({'error_code': code, 'status': status})
                    self.db.execute('UPDATE integration_runtime_commands SET result_ref=?,outcome=? WHERE scope=? AND actor=? AND key=?',
                                    (result_ref, 'uncertain' if uncertain else 'error', self.scope_key, actor, key))
                    self.db.execute('COMMIT')
                    self._delete(old_ref)
                except Exception:
                    if self.db.in_transaction:
                        self.db.execute('ROLLBACK')
                raise BrokerError(code, status) from None

    def authorize(self, actor, identifier, expected_revision, idempotency_key):
        def perform(config, state, private, started):
            if config['auth_type'] != 'oauth2':
                self._credentials(config, private)
                return {'state': 'authorized', 'verification': 'not_verified', 'tools': []}, {}, {}
            settings = config['settings']
            for key in ('authorization_url', 'token_url', 'redirect_uri'):
                public_url(settings[key])
            if settings['redirect_uri'] not in self.allowed_redirect_uris:
                raise BrokerError('integration_redirect_not_allowed', 409)
            verifier, nonce, attempt = secrets.token_urlsafe(48), secrets.token_urlsafe(32), str(uuid4())
            pending = dict(actor=actor, scope=list(self.store.scope), id=identifier, revision=expected_revision,
                           attempt_id=attempt, state=nonce, verifier=verifier, expires_at=self.clock() + AUTHORIZATION_TTL,
                           redirect_uri=settings['redirect_uri'], client_id=settings['client_id'])
            challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')
            parameters = dict(response_type='code', client_id=settings['client_id'], redirect_uri=settings['redirect_uri'],
                              scope=settings['scopes'], state=nonce, code_challenge=challenge, code_challenge_method='S256')
            if config['kind'] == 'mcp' or settings.get('resource_url'):
                parameters['resource'] = settings.get('resource_url') or settings['url']
            url = settings['authorization_url'] + '?' + urlencode(parameters)
            return {'state': 'authorization_pending', 'verification': 'not_verified', 'tools': []}, {'pending': pending}, {
                'authorization': {'attempt_id': attempt, 'url': url, 'expires_at': pending['expires_at']}}
        return self._run(actor, identifier, expected_revision, idempotency_key, 'authorize', {}, perform)

    def complete_authorization(self, actor, identifier, expected_revision, attempt_id, state, code, idempotency_key):
        if (not isinstance(state, str) or not 32 <= len(state) <= 128 or not isinstance(code, str) or not 1 <= len(code) <= 2048 or
                any(ord(c) < 33 or ord(c) == 127 for c in code)):
            raise BrokerError('integration_invalid_input', 400)
        self._identity(actor, attempt_id)
        def perform(config, current, private, started):
            pending = private.get('pending', {})
            settings = config['settings']
            expected = dict(actor=actor, scope=list(self.store.scope), id=identifier, revision=expected_revision,
                            attempt_id=attempt_id, redirect_uri=settings.get('redirect_uri'), client_id=settings.get('client_id'))
            if (config['auth_type'] != 'oauth2' or not all(pending.get(key) == value for key, value in expected.items()) or
                    not hmac.compare_digest(pending.get('state', ''), state) or pending.get('expires_at', 0) <= self.clock()):
                raise BrokerError('integration_authorization_invalid', 409)
            # Consume the attempt durably before exchanging the one-use code.
            self.db.execute('BEGIN IMMEDIATE')
            try:
                new_ref, old_ref = self._write(config, current, {}, idempotency_key)
                self.db.execute('COMMIT')
            except Exception:
                if self.db.in_transaction:
                    self.db.execute('ROLLBACK')
                raise
            self._delete(old_ref)
            form = dict(grant_type='authorization_code', code=code, client_id=pending['client_id'],
                        redirect_uri=pending['redirect_uri'], code_verifier=pending['verifier'])
            if config['kind'] == 'mcp' or settings.get('resource_url'):
                form['resource'] = settings.get('resource_url') or settings['url']
            token = self._token(config, form)
            return {'state': 'authorized', 'verification': 'not_verified', 'tools': []}, {'oauth': token}, {}
        return self._run(actor, identifier, expected_revision, idempotency_key, 'complete_authorization',
                         dict(attempt_id=attempt_id, state=state, code=code), perform)

    def verify(self, actor, identifier, expected_revision, idempotency_key):
        def perform(config, state, private, started):
            if state['state'] not in ('authorized', 'verified', 'error'):
                raise BrokerError('integration_authorization_required', 409)
            private = self._refresh(config, state, private, idempotency_key)
            credentials = self._credentials(config, private)
            try:
                proof = self.protocols.probe(copy.deepcopy(config), copy.deepcopy(credentials))
            except IntegrationProtocolError as exc:
                if exc.code in ('authentication_failed', 'access_denied'):
                    raise BrokerError('integration_authorization_required', 409) from None
                raise BrokerError('integration_verification_failed', 502) from None
            except Exception:
                raise BrokerError('integration_verification_failed', 502) from None
            self._configuration(identifier, expected_revision)
            if not isinstance(proof, dict) or not isinstance(proof.get('tools'), list) or not 1 <= len(proof['tools']) <= MAX_TOOLS:
                raise BrokerError('integration_invalid_catalog', 502)
            tools, names = [], set()
            sensitive = self._secrets(config, private)
            for raw in proof['tools']:
                if (not isinstance(raw, dict) or not isinstance(raw.get('name'), str) or not TOOL_NAME.fullmatch(raw['name']) or
                        raw['name'] in names or self._redact(raw['name'], sensitive) != raw['name'] or
                        not isinstance(raw.get('description', ''), str) or len(raw.get('description', '')) > 1000):
                    raise BrokerError('integration_invalid_catalog', 502)
                schema = raw.get('input_schema')
                _schema(schema)
                if (schema not in ({}, True, False) and schema.get('type') != 'object' or
                        self._redact(schema, sensitive) != schema):
                    raise BrokerError('integration_invalid_catalog', 502)
                names.add(raw['name'])
                tools.append(dict(name=raw['name'], description=self._redact(raw.get('description', ''), sensitive), input_schema=schema))
            _json(tools, 4096)
            return {'state': 'verified', 'verification': 'verified', 'tools': tools}, private, {}
        return self._run(actor, identifier, expected_revision, idempotency_key, 'verify', {}, perform)

    def execute(self, actor, identifier, expected_revision, tool_name, arguments, idempotency_key, approved=False):
        if not isinstance(tool_name, str) or not TOOL_NAME.fullmatch(tool_name) or not isinstance(arguments, dict) or type(approved) is not bool:
            raise BrokerError('integration_invalid_input', 400)
        _json(arguments, 4096)
        def perform(config, state, private, started):
            if not approved:
                raise BrokerError('integration_approval_required', 409)
            if state['state'] != 'verified' or state['verification'] != 'verified':
                raise BrokerError('integration_verification_required', 409)
            tool = next((item for item in state['tools'] if item['name'] == tool_name), None)
            if tool is None:
                raise BrokerError('integration_unknown_tool', 400)
            _schema(tool['input_schema'], arguments, validate=True)
            private = self._refresh(config, state, private, idempotency_key)
            credentials = self._credentials(config, private)
            self._configuration(identifier, expected_revision)
            started[0] = True
            try:
                raw = self.protocols.execute(copy.deepcopy(config), copy.deepcopy(credentials), tool_name, copy.deepcopy(arguments))
            except Exception:
                raise BrokerError('integration_execution_uncertain', 409) from None
            self._configuration(identifier, expected_revision)
            if not isinstance(raw, dict):
                raise BrokerError('integration_invalid_result', 502)
            _json(raw, 4096)
            result = self._redact(raw, self._secrets(config, private))
            _json(result)
            return state, private, {'execution': {'id': idempotency_key, 'status': 'complete', 'result': result}}
        return self._run(actor, identifier, expected_revision, idempotency_key, 'execute',
                         dict(tool_name=tool_name, arguments=arguments, approved=approved), perform)

    def disconnect(self, actor, identifier, expected_revision, idempotency_key):
        def perform(config, state, private, started):
            return {'state': 'disconnected', 'verification': 'not_verified', 'tools': []}, {}, {'revocation': 'local_only'}
        return self._run(actor, identifier, expected_revision, idempotency_key, 'disconnect', {}, perform)
