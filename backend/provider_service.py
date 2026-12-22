"""Private provider broker. Explicit homes only; no fallback to panel/Steve credentials.

python -m backend.provider_service --bindings FILE --socket PATH --audit FILE --peer-uid UID
Bindings: [{organization_id, agent_id, hermes_home, allow_provider_changes: true,
            provider_subscription_only: bool}]. Missing/invalid policy is read-only.
Only sanitized command metadata is persisted. Native credentials stay in bound homes.
"""
import argparse
import contextlib
import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import socket
import socketserver
import sqlite3
import struct
import threading
import time
from datetime import datetime, timezone
from uuid import UUID, uuid4

from backend.operations import BrokerError, OperationClient
from backend.platform import Settings, SupabaseGateway
from fastapi import HTTPException

MAX_REQUEST = 16384
MODEL = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:/@+\-]{0,159}\Z')
TERMINAL = {'succeeded', 'failed', 'cancelled', 'expired'}
ERRORS = {
    'provider_unavailable': 'A conexão do provedor está temporariamente indisponível.',
    'provider_not_configured': 'Este agente ainda não tem uma conexão de provedor configurada.',
    'invalid_change': 'Confira os dados da conexão.',
    'not_found': 'Esta tentativa não está disponível para sua conta.',
    'idempotency_conflict': 'Esta solicitação já foi usada para outra conexão.',
    'provider_busy': 'Já existe uma conexão em andamento para este agente.',
    'provider_cancelled': 'A conexão foi cancelada.',
    'provider_expired': 'O prazo para conectar terminou. Inicie outra tentativa.',
    'provider_interrupted': 'A conexão foi interrompida. Inicie outra tentativa.',
    'session_required': 'Entre na sua conta para acessar a plataforma.',
    'session_invalid': 'Sua sessão expirou ou não é válida. Entre novamente.',
    'operator_required': 'Esta conexão exige acesso de operação.',
    'provider_access_required': 'Esta conexão exige o responsável da organização.',
    'credential_rejected': 'O provedor não validou esta credencial.',
    'catalog_unavailable': 'Não foi possível consultar os modelos deste perfil. Confira a conexão de IA.',
    'model_conflict': 'O padrão mudou. Confira a escolha atual antes de continuar.',
    'model_not_applied': 'A alteração não foi aplicada. Confira o modelo atual antes de continuar.',
    'model_pending': 'Alteração sem confirmação. Consulte o recibo antes de continuar.',
    'model_unavailable': 'Este modelo não está disponível na conexão deste perfil.',
    'computer_unavailable': 'O computador do Steve está indisponível agora.',
    'computer_control_busy': 'Outra pessoa está controlando o computador do Steve.',
    'computer_control_lost': 'O controle desta janela expirou ou mudou. Assuma novamente.',
    'member_access_unavailable': 'Não foi possível confirmar o acesso desta pessoa agora.',
    'computer_access_required': 'Sua conta precisa de acesso de operação para ver esta tela.',
}


class ProviderError(BrokerError):
    def __init__(self, code='provider_unavailable', status=503):
        if code not in ERRORS:
            code = 'provider_unavailable'
        if type(status) is not int or status not in (400, 401, 403, 404, 409, 429, 503):
            status = 503
        self.status, self.code, self.message = status, code, ERRORS[code]
        Exception.__init__(self, self.message)


def uuid(value):
    try:
        if not isinstance(value, str) or str(UUID(value)) != value:
            raise ValueError()
        return value
    except (ValueError, TypeError, AttributeError):
        raise ProviderError('invalid_change', 400) from None


def validate_body(operation, body):
    if not isinstance(body, dict):
        raise ProviderError('invalid_change', 400)
    expected = ({'idempotency_key'} if operation == 'subscription' else
                {'provider', 'api_key', 'model', 'idempotency_key'} if operation == 'api_key' else
                {'model', 'revision', 'idempotency_key'} if operation == 'model' else set())
    if set(body) != expected:
        raise ProviderError('invalid_change', 400)
    if expected:
        uuid(body['idempotency_key'])
    if operation == 'api_key':
        if (body['provider'] not in ('openai', 'openrouter') or
                not isinstance(body['api_key'], str) or not 10 <= len(body['api_key']) <= 4096 or
                any(ord(c) < 33 or ord(c) > 126 for c in body['api_key']) or
                not isinstance(body['model'], str) or not MODEL.fullmatch(body['model'])):
            raise ProviderError('invalid_change', 400)
    if operation == 'model' and (not valid_revision(body['revision']) or not public_model_pair('openai', body['model'])):
        raise ProviderError('invalid_change', 400)
    return body


def public_model_pair(provider, model):
    # Runtime and saved settings are not catalog responses. Never forward URLs,
    # credentials or adapter metadata alongside the public identifiers.
    if (provider not in ('openai', 'openai-codex', 'openrouter') or
            not isinstance(model, str) or not MODEL.fullmatch(model) or
            not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._+\-]*(?:[/:][A-Za-z0-9][A-Za-z0-9._+\-]*)*', model) or
            re.search(r'(?i)(?:^|[/:])(?:sk-|gh[pousr]_|hf_|xox[baprs]-|eyJ)', model)):
        return None
    return {'provider': provider, 'model': model}


def safe_models(value):
    """Only model identifiers cross the public protocol; adapter extras are discarded."""
    if not isinstance(value, list) or not 1 <= len(value) <= 2000:
        raise ValueError('Invalid models')
    result, seen = [], set()
    for row in value:
        mid = row.get('id') if isinstance(row, dict) else None
        if not isinstance(mid, str) or not MODEL.fullmatch(mid) or mid in seen:
            raise ValueError('Invalid model')
        seen.add(mid)
        result.append({'id': mid, 'name': mid})
    return result


def disconnected():
    return {'provider': None, 'method': None, 'status': 'disconnected', 'model': None,
            'inference_verified': False, 'requires_new_session': False}


def safe_connection(value):
    """Never expose adapter extras, native errors, paths, tokens or auth metadata."""
    if not isinstance(value, dict):
        return disconnected()
    provider, method, status = value.get('provider'), value.get('method'), value.get('status')
    if (provider not in ('openai-codex', 'openai', 'openrouter') or
            method not in ('subscription', 'api_key') or status not in ('authenticated', 'credential_validated', 'configured', 'needs_reauthentication', 'inherited_pending')):
        result = disconnected()
    else:
        model = value.get('model')
        result = {'provider': provider, 'method': method, 'status': status,
                  'model': model if isinstance(model, str) and MODEL.fullmatch(model) else None,
                  'inference_verified': False, 'requires_new_session': bool(value.get('requires_new_session', True))}
    if value.get('credential_scope') in ('own', 'inherited', 'not_configured'):
        result['credential_scope'] = value['credential_scope']
        result['inheritance_status'] = 'pending' if value.get('inheritance_status') == 'pending' else 'none'
    return result


def disabled():
    return {'enabled': False, 'capabilities': {'subscription': False, 'api_key': False}, 'connection': disconnected()}


def stamp(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


PUBLIC_READS = ('snapshot', 'models')
EXCLUSIVE_RPC = {name: 'v2_' + name for name in ('subscription', 'model', 'model_change', 'attempt', 'cancel')}
EXCLUSIVE_NAMES = {wire: name for name, wire in EXCLUSIVE_RPC.items()}


def provider_policy(entry):
    value = entry.get('provider_subscription_only')
    return value if type(value) is bool else None


def checked_operation(wire, policy):
    if wire in PUBLIC_READS:
        return wire
    if policy is True and wire == 'api_key':
        raise ProviderError('provider_access_required', 403)
    if policy is True and wire in EXCLUSIVE_NAMES:
        return EXCLUSIVE_NAMES[wire]
    if policy is False and (wire in EXCLUSIVE_RPC or wire == 'api_key'):
        return wire
    raise ProviderError('provider_not_configured', 503)


def valid_revision(value):
    return isinstance(value, str) and bool(re.fullmatch('[0-9a-f]{64}', value))


def receipt(result, idem, body=None):
    pair = public_model_pair(result.get('provider'), result.get('model'))
    previous, revision = result.get('previous_revision'), result.get('revision')
    if (not pair or result.get('status') != 'saved' or result.get('idempotency_key') != uuid(idem)
            or not valid_revision(previous) or not valid_revision(revision) or previous == revision
            or body and (body['model'] != pair['model'] or body['revision'] != previous)):
        raise ProviderError('model_pending')
    return dict(pair, status='saved', idempotency_key=idem, previous_revision=previous, revision=revision)


class ProviderBroker:
    def __init__(self, bindings, audit_file, native=None, timeout=900, now=time.time, gateway=None, journal=None):
        self.bindings, self.attempts = {}, {}
        self._policies = {}
        # No implicit identity trust from a Unix peer UID shared with native agents.
        self.gateway = gateway
        homes = []
        if not isinstance(bindings, list):
            raise ValueError('Invalid provider bindings')
        for entry in bindings:
            if not isinstance(entry, dict) or set(entry) - {'provider_subscription_only'} != {'organization_id', 'agent_id', 'hermes_home', 'allow_provider_changes'}:
                raise ValueError('Invalid provider binding')
            key = (uuid(entry['organization_id']), uuid(entry['agent_id']))
            home = Path(entry['hermes_home'])
            if (entry['allow_provider_changes'] is not True or not home.is_absolute() or home.is_symlink() or
                    not home.is_dir() or key in self.bindings):
                raise ValueError('Invalid provider home')
            home = home.resolve()
            if any(home == other or home in other.parents or other in home.parents for other in homes):
                raise ValueError('Provider homes must be exclusive')
            homes.append(home)
            self.bindings[key] = {'hermes_home': str(home)}
            self._policies[key] = provider_policy(entry)
        if native is None:
            from backend.provider_native import NativeProviderAdapter
            native = NativeProviderAdapter()
        self.native, self.timeout, self.now = native, min(max(timeout, 1), 900), now
        self.lock = threading.RLock()
        self.audit = sqlite3.connect(audit_file, check_same_thread=False, isolation_level=None)
        self.audit.execute('PRAGMA journal_mode=WAL')
        self.audit.execute('CREATE TABLE IF NOT EXISTS provider_meta (key TEXT PRIMARY KEY, value BLOB NOT NULL)')
        self.audit.execute('INSERT OR IGNORE INTO provider_meta VALUES (?,?)', ('digest_salt', secrets.token_bytes(32)))
        self.salt = self.audit.execute('SELECT value FROM provider_meta WHERE key=?', ('digest_salt',)).fetchone()[0]
        self.audit.execute('CREATE TABLE IF NOT EXISTS provider_attempts (id TEXT PRIMARY KEY, idem TEXT UNIQUE NOT NULL, org TEXT NOT NULL, agent TEXT NOT NULL, actor TEXT NOT NULL, digest TEXT NOT NULL, provider TEXT NOT NULL, method TEXT NOT NULL, status TEXT NOT NULL, created REAL NOT NULL, expires REAL NOT NULL, error TEXT)')
        self.audit.execute('CREATE TABLE IF NOT EXISTS provider_model_changes (idem TEXT PRIMARY KEY, digest TEXT NOT NULL)')
        self.audit.execute("UPDATE provider_attempts SET status='failed',error='provider_interrupted' WHERE status NOT IN ('succeeded','failed','cancelled','expired')")

        if journal is not None:
            fd = os.open(journal, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            try:
                os.fchmod(fd, 0o600)
            finally:
                os.close(fd)
            self.audit.execute('ATTACH DATABASE ? AS shared', (str(journal),))
        self.journal = 'shared.model_receipts' if journal else 'main.model_receipts'
        self.audit.execute(f"""CREATE TABLE IF NOT EXISTS {self.journal} (
            idem TEXT PRIMARY KEY, scope TEXT NOT NULL, actor TEXT NOT NULL, digest TEXT NOT NULL,
            previous TEXT NOT NULL, model TEXT NOT NULL, generation TEXT NOT NULL, outcome TEXT)""")
        schema = 'shared' if journal else 'main'
        self.audit.execute(f'CREATE UNIQUE INDEX IF NOT EXISTS {schema}.one_pending ON model_receipts(scope) WHERE outcome IS NULL')

    def _model_binding(self, key):
        binding = self.bindings[key]
        return dict(binding, model_scope=json.dumps([*key, binding.get('profile_id', 'default')]))

    def _blocked(self, key, legacy=True):
        # Legacy model changes have no commit proof: they block model writes only.
        scope = self._model_binding(key)['model_scope']
        return (self.audit.execute(f'SELECT 1 FROM {self.journal} WHERE scope=? AND outcome IS NULL', (scope,)).fetchone()
                or legacy and self.audit.execute('SELECT 1 FROM provider_model_changes LIMIT 1').fetchone())

    def _change(self, key, actor, authorize, idem, body=None):
        binding = self._model_binding(key)
        scope = binding['model_scope']
        digest = hmac.new(self.salt, json.dumps([scope, actor, 'model', body], sort_keys=True).encode(), hashlib.sha256).hexdigest()
        row = self.audit.execute(f'SELECT scope,actor,digest,previous,model,generation,outcome FROM {self.journal} WHERE idem=?', (idem,)).fetchone()
        if row and (row[:2] != (scope, actor) or body and not hmac.compare_digest(row[2], digest)):
            raise ProviderError('idempotency_conflict', 409) if body else ProviderError('not_found', 404)
        if row:
            _, _, _, previous, model, generation, outcome = row
            if outcome:
                saved = json.loads(outcome)
                if 'error' in saved:
                    raise ProviderError(saved['error'], saved['status'])
                return receipt(saved, idem, body)
        else:
            if not body:
                raise ProviderError('not_found', 404)
            if getattr(self.native, 'exclusive_model_writer', False) is not True:
                raise ProviderError('provider_not_configured')
            if self._blocked(key):
                raise ProviderError('model_pending')
            if self.audit.execute('SELECT 1 FROM provider_attempts WHERE idem=?', (idem,)).fetchone():
                raise ProviderError('idempotency_conflict', 409)
            for attempt in self.attempts.values():
                self._expire(attempt)
                if (attempt['org'], attempt['agent']) == key and attempt['status'] not in TERMINAL:
                    raise ProviderError('provider_busy', 409)
            previous, model, generation = body['revision'], body['model'], secrets.token_hex(16)
            try:
                self.audit.execute(f'INSERT INTO {self.journal} VALUES (?,?,?,?,?,?,?,NULL)',
                                   (idem, scope, actor, digest, previous, model, generation))
            except sqlite3.IntegrityError:
                raise ProviderError('provider_busy', 409) from None

        def finish(value):
            self.audit.execute(f'UPDATE {self.journal} SET outcome=? WHERE idem=? AND outcome IS NULL',
                               (json.dumps(value), idem))

        sent = False

        @contextlib.contextmanager
        def activate():
            nonlocal sent
            authorize()
            # From here the commit line can reach the worker; outcome needs proof.
            sent = True
            yield

        try:
            if row:
                proof = self.native.model_proof(binding)
            else:
                proof = self.native.set_model(binding, model, activation_lock=activate(),
                                              revision=previous, operation_id=generation)
        except Exception as exc:
            code = getattr(exc, 'code', None)
            if not row and code in ('model_conflict', 'model_unavailable', 'catalog_unavailable'):
                status = {'model_conflict': 409, 'model_unavailable': 400, 'catalog_unavailable': 503}[code]
                finish(dict(error=code, status=status))
                raise ProviderError(code, status) from None
            if not row and not sent:
                # The commit was never released to the worker: definitively not applied.
                status = exc.status if isinstance(exc, ProviderError) else 409
                code = exc.code if isinstance(exc, ProviderError) else 'model_not_applied'
                finish(dict(error=code, status=status))
                raise ProviderError(code, status) from None
            raise ProviderError('model_pending') from None
        if row and isinstance(proof, dict) and proof.get('operation_id') != generation and valid_revision(proof.get('revision')):
            # proof ran under the same profile lock the worker holds from ready to replace,
            # and this pending row blocks every other generation writer of this broker.
            finish(dict(error='model_not_applied', status=409))
            raise ProviderError('model_not_applied', 409)
        if not isinstance(proof, dict) or proof.get('operation_id') != generation or proof.get('model') != model:
            raise ProviderError('model_pending')
        saved = receipt(dict(proof, previous_revision=previous, status='saved', idempotency_key=idem), idem, body)
        finish(saved)
        return saved

    def _save(self, a):
        self.audit.execute('UPDATE provider_attempts SET status=?,error=? WHERE id=?', (a['status'], a.get('error'), a['id']))

    def _expire(self, a):
        if a['status'] not in TERMINAL and self.now() >= a['expires']:
            a.pop('requester_token', None)
            a.pop('challenge', None)
            a['status'], a['error'] = 'expired', 'provider_expired'
            a['cancel'].set()
            self._save(a)

    def _public(self, a):
        self._expire(a)
        result = {k: a[k] for k in ('id', 'status', 'provider', 'method')}
        result['expires_at'] = stamp(a['expires'])
        if a.get('challenge') and a['status'] == 'awaiting_user':
            result['challenge'] = dict(a['challenge'])
        if a.get('error'):
            code = a['error'] if a['error'] in ERRORS else 'provider_unavailable'
            result['error'] = {'code': code, 'message': ERRORS[code]}
        return result

    def _lookup(self, aid, key, actor):
        uuid(aid)
        a = self.attempts.get(aid)
        if a is None:
            row = self.audit.execute('SELECT id,org,agent,actor,provider,method,status,expires,error FROM provider_attempts WHERE id=?', (aid,)).fetchone()
            if row:
                a = dict(zip(('id','org','agent','actor','provider','method','status','expires','error'), row))
                a['cancel'] = threading.Event()
        if a is None or (a['org'], a['agent']) != key or a['actor'] != actor:
            raise ProviderError('not_found', 404)
        return a

    def _snapshot(self, key, actor, attempt=None, catalog=None):
        if key not in self.bindings:
            return disabled()
        try:
            connection = safe_connection(catalog if catalog is not None else self.native.status(self.bindings[key]))
        except Exception:
            connection = disconnected()
        result = {'enabled': True, 'capabilities': {'subscription': True, 'api_key': self._policies[key] is False}, 'connection': connection}
        if attempt is None:
            attempt = next((a for a in reversed(list(self.attempts.values())) if (a['org'],a['agent']) == key and a['actor'] == actor), None)
        if attempt is not None:
            result['attempt'] = self._public(attempt)
        return result

    def _authorize(self, operation, key, actor, requester_token):
        if self.gateway is None:
            raise ProviderError('provider_not_configured', 503)
        if not isinstance(requester_token, str) or not requester_token or len(requester_token) > 8192:
            raise ProviderError('session_required', 401)
        try:
            user, token = self.gateway.verify('Bearer ' + requester_token)
            if user.get('id') != actor:
                raise ProviderError('not_found', 404)
            rows = self.gateway.agents(user, token, key[0], key[1])
            if (len(rows) != 1 or rows[0].get('organization_id') != key[0] or rows[0].get('id') != key[1]):
                raise ProviderError('not_found', 404)
            policy = self._policies.get(key)
            if operation not in PUBLIC_READS and policy is False:
                self.gateway.require_operator(user, token, key[0])
                return True
            roles = {m.get('role') for m in self.gateway.memberships(user, token, key[0])
                     if m.get('organization_id') == key[0]}
            if not roles:
                raise ProviderError('not_found', 404)
            if policy is False:
                return bool(roles.intersection({'owner', 'operator'}))
            owner = policy is True and roles == {'owner'}
            if operation not in PUBLIC_READS and (not owner or operation not in EXCLUSIVE_RPC):
                raise ProviderError('provider_access_required', 403)
            return owner
        except HTTPException as exc:
            code = exc.detail.get('code') if isinstance(exc.detail, dict) else None
            raise ProviderError(code if code in ERRORS else 'provider_unavailable', exc.status_code) from None

    def request(self, operation, organization_id, agent_id, actor_id, requester_token=None, **kwargs):
        key, actor = (uuid(organization_id), uuid(agent_id)), uuid(actor_id)
        if key not in self.bindings and operation not in PUBLIC_READS:
            raise ProviderError('not_found', 404)
        operation = checked_operation(operation, self._policies.get(key))
        operator = self._authorize(operation, key, actor, requester_token)
        with self.lock:
            if operation == 'snapshot' and not kwargs:
                result = self._snapshot(key, actor)
                if not operator:
                    result['capabilities'] = {'subscription': False, 'api_key': False}
                    result.pop('attempt', None)
                return result
            if key not in self.bindings:
                raise ProviderError('provider_not_configured', 503)
            if operation == 'models' and not kwargs:
                try:
                    catalog = self.native.models(self._model_binding(key))
                    models = safe_models(catalog.get('models'))
                except Exception as exc:
                    code = getattr(exc, 'code', None)
                    raise ProviderError(code if code in ('model_unavailable', 'catalog_unavailable') else 'catalog_unavailable', 503) from None
                operator = self._authorize(operation, key, actor, requester_token)
                result = self._snapshot(key, actor, catalog=catalog)
                result.update(models=models, model_scope='profile')
                if valid_revision(catalog.get('revision')):
                    result['revision'] = catalog['revision']
                result['capabilities']['models'] = bool(operator and 'revision' in result and
                    getattr(self.native, 'exclusive_model_writer', False) is True and not self._blocked(key))
                if not operator:
                    result['capabilities'].update(subscription=False, api_key=False)
                    result.pop('attempt', None)
                return result
            if operation in ('model', 'model_change'):
                def authorize():
                    self._authorize(operation, key, actor, requester_token)
                authorize()
                if operation == 'model' and set(kwargs) == {'body'}:
                    body = validate_body(operation, kwargs['body'])
                    return self._change(key, actor, authorize, body['idempotency_key'], body)
                if operation == 'model_change' and set(kwargs) == {'idempotency_key'}:
                    return self._change(key, actor, authorize, uuid(kwargs['idempotency_key']))
                raise ProviderError('invalid_change', 400)
            if operation in ('attempt', 'cancel'):
                if set(kwargs) != ({'attempt_id'} if operation == 'attempt' else {'attempt_id', 'body'}):
                    raise ProviderError('invalid_change', 400)
                if operation == 'cancel':
                    validate_body('cancel', kwargs['body'])
                a = self._lookup(kwargs['attempt_id'], key, actor)
                self._expire(a)
                if operation == 'cancel' and a['status'] not in TERMINAL:
                    a.pop('requester_token', None)
                    a.pop('challenge', None)
                    a['status'], a['error'] = 'cancelled', 'provider_cancelled'
                    a['cancel'].set()
                    self._save(a)
                return self._snapshot(key, actor, a)
            if operation not in ('subscription', 'api_key') or set(kwargs) != {'body'}:
                raise ProviderError('invalid_change', 400)
            body = validate_body(operation, kwargs['body'])
            digest = hmac.new(self.salt, json.dumps([key, actor, operation, body], sort_keys=True).encode(), hashlib.sha256).hexdigest()
            row = self.audit.execute('SELECT id,digest FROM provider_attempts WHERE idem=?', (body['idempotency_key'],)).fetchone()
            if self._blocked(key, legacy=False):
                raise ProviderError('model_pending')
            if self.audit.execute(f'SELECT idem FROM {self.journal} WHERE idem=?', (body['idempotency_key'],)).fetchone():
                raise ProviderError('idempotency_conflict', 409)
            if row:
                if not hmac.compare_digest(row[1], digest):
                    raise ProviderError('idempotency_conflict', 409)
                return self._snapshot(key, actor, self._lookup(row[0], key, actor))
            for a in self.attempts.values():
                self._expire(a)
                if (a['org'],a['agent']) == key and a['status'] not in TERMINAL:
                    raise ProviderError('provider_busy', 409)
            created = self.now()
            a = {'id': str(uuid4()), 'org':key[0], 'agent':key[1], 'actor':actor,
                 'provider': 'openai-codex' if operation == 'subscription' else body['provider'],
                 'method':'subscription' if operation == 'subscription' else 'api_key', 'status':'pending',
                 'created':created, 'expires':created+self.timeout, 'cancel':threading.Event(),
                 'requester_token':requester_token}
            self.attempts[a['id']] = a
            self.audit.execute('INSERT INTO provider_attempts VALUES (?,?,?,?,?,?,?,?,?,?,?,?)',
                               (a['id'],body['idempotency_key'],*key,actor,digest,a['provider'],a['method'],a['status'],created,a['expires'],None))
            # Only a bounded number of terminal entries remain in memory; metadata stays in SQLite.
            for old in list(self.attempts.values())[:-128]:
                if old['status'] in TERMINAL:
                    self.attempts.pop(old['id'], None)
            threading.Thread(target=self._run, args=(a, key, operation, dict(body)), daemon=True).start()
            return self._snapshot(key, actor, a)

    def _run(self, a, key, operation, body):
        def cancelled():
            with self.lock:
                self._expire(a)
                return a['status'] in TERMINAL or a['cancel'].is_set()

        def progress(value):
            with self.lock:
                if cancelled():
                    return
                # Native device secret is never accepted from the adapter progress channel.
                from urllib.parse import urlsplit
                uri, code = value.get('verification_uri'), value.get('user_code')
                parsed = urlsplit(uri) if isinstance(uri, str) and len(uri) <= 256 else None
                if (not parsed or parsed.scheme != 'https' or parsed.netloc != 'auth.openai.com' or
                        parsed.path != '/codex/device' or parsed.query or parsed.fragment or
                        not isinstance(code, str) or not re.fullmatch(r'[A-Za-z0-9-]{4,32}', code)):
                    raise ProviderError('provider_unavailable')
                a['status'], a['challenge'] = 'awaiting_user', {'verification_uri':uri, 'user_code':code}
                self._save(a)

        @contextlib.contextmanager
        def activation():
            # Cancel and final native commit share this lock. The winning operation defines outcome.
            with self.lock:
                if cancelled():
                    raise ProviderError('provider_cancelled', 409)
                # Reverify the original JWT and fresh catalog/membership at activation too.
                # A revoked or expired requester cannot complete a grant started earlier.
                self._authorize(operation, key, a['actor'], a.get('requester_token'))
                if cancelled():
                    raise ProviderError('provider_expired', 409)
                yield
                a.pop('requester_token', None)
                a.pop('challenge', None)
                a['status'] = 'succeeded'
                self._save(a)

        class Guard:
            def __enter__(self):
                self.context = activation()
                return self.context.__enter__()
            def __exit__(self, *exc):
                return self.context.__exit__(*exc)

        try:
            with self.lock:
                if cancelled():
                    return
                a['status'] = 'validating' if operation == 'api_key' else 'pending'
                self._save(a)
            if operation == 'subscription':
                self.native.start_subscription(self.bindings[key], cancelled, progress, activation_lock=Guard())
            else:
                self.native.connect_api(self.bindings[key], body['provider'], body['api_key'], body['model'], cancelled=cancelled, activation_lock=Guard())
            with self.lock:
                if a['status'] not in TERMINAL:
                    # Native implementations must use guarded commit, never infer success from return alone.
                    a.pop('requester_token', None)
                    a.pop('challenge', None)
                    a['status'], a['error'] = 'failed', 'provider_unavailable'
                    self._save(a)
        except Exception as exc:
            with self.lock:
                self._expire(a)
                if a['status'] not in TERMINAL:
                    code = getattr(exc, 'code', '')
                    code = {'api_key_rejected':'credential_rejected', 'device_code_timeout':'provider_expired', 'provider_timeout':'provider_expired'}.get(code, code)
                    a.pop('requester_token', None)
                    a.pop('challenge', None)
                    a['status'], a['error'] = 'failed', code if code in ERRORS else 'provider_unavailable'
                    self._save(a)
        finally:
            with self.lock:
                a.pop('requester_token', None)
            body.clear()


PROVIDER_READS = ('snapshot', 'attempt')


def provider_profile(operation, profile_id):
    if profile_id is None and operation in PROVIDER_READS:
        return 'default'
    if not isinstance(profile_id, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', profile_id):
        raise ProviderError('invalid_change', 400)
    return profile_id


def validate_provider_scope(result, organization_id, agent_id, profile_id=None, attempt_id=None):
    # Older brokers omit binding IDs; an explicit conflict must never be projected away.
    # Only the isolated (root-only) protocol can omit the profile.
    if (not isinstance(result, dict) or
            result.get('organization_id', organization_id) != organization_id or
            result.get('agent_id', agent_id) != agent_id):
        raise ProviderError()
    if profile_id is not None or 'profile_id' in result:
        if result.get('profile_id') != (profile_id or 'default'):
            raise ProviderError()
    if attempt_id is not None:
        attempt = result.get('attempt')
        if not isinstance(attempt, dict) or attempt.get('id') != attempt_id:
            raise ProviderError()


class ProviderClient(OperationClient):
    # Catalog discovery/native guarded save can exceed the ordinary control RPC window.
    operation_timeouts = {'models': 40, 'model': 40, EXCLUSIVE_RPC['model']: 40}

    def request(self, operation, organization_id, agent_id, **kwargs):
        try:
            profile_id = None
            if getattr(self, 'supports_profiles', False):
                profile_id = provider_profile(operation, kwargs.get('profile_id'))
            result = super().request(operation, organization_id, agent_id, **kwargs)
            validate_provider_scope(result, organization_id, agent_id, profile_id, kwargs.get('attempt_id'))
            if EXCLUSIVE_NAMES.get(operation, operation) in ('model', 'model_change'):
                body = kwargs.get('body')
                idem = body['idempotency_key'] if body else kwargs['idempotency_key']
                saved = receipt(result, idem, body)
                if profile_id is not None:
                    saved['profile_id'] = profile_id
                return saved
            # HTTP boundary receives only this protocol's exact public schema.
            if not isinstance(result.get('enabled'), bool):
                raise ValueError()
            safe = {'enabled': result['enabled'], 'capabilities': {'subscription': result.get('capabilities', {}).get('subscription') is True,
                    'api_key': result.get('capabilities', {}).get('api_key') is True}, 'connection': safe_connection(result.get('connection'))}
            if 'profile_id' in result:
                if not isinstance(result['profile_id'], str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', result['profile_id']):
                    raise ValueError()
                safe['profile_id'] = result['profile_id']
            if 'models' in result:
                safe['models'] = safe_models(result['models'])
                safe['model_scope'] = 'profile'
            if 'models' in result.get('capabilities', {}):
                if valid_revision(result.get('revision')):
                    safe['revision'] = result['revision']
                safe['capabilities']['models'] = result['capabilities']['models'] is True and 'revision' in safe
            if 'attempt' in result:
                a = result['attempt']
                uuid(a.get('id'))
                if (a.get('status') not in TERMINAL | {'pending','awaiting_user','validating'} or
                        a.get('provider') not in ('openai-codex','openai','openrouter') or a.get('method') not in ('subscription','api_key')):
                    raise ValueError()
                safe['attempt'] = {k:a[k] for k in ('id','status','provider','method','expires_at')}
                datetime.fromisoformat(a['expires_at'])
                if a.get('challenge') and a['status'] == 'awaiting_user':
                    challenge = a['challenge']
                    if challenge.get('verification_uri') != 'https://auth.openai.com/codex/device' or not re.fullmatch(r'[A-Za-z0-9-]{4,32}',challenge.get('user_code','')):
                        raise ValueError()
                    safe['attempt']['challenge'] = {k:challenge[k] for k in ('verification_uri','user_code')}
                if a.get('error'):
                    code = a['error'].get('code')
                    if code not in ERRORS:
                        code = 'provider_unavailable'
                    safe['attempt']['error'] = {'code':code,'message':ERRORS[code]}
            return safe
        except ProviderError:
            raise
        except BrokerError as exc:
            raise ProviderError(exc.code, exc.status) from None
        except (ValueError, TypeError, KeyError, AttributeError):
            raise ProviderError() from None


def serve(broker, socket_path, peer_uid):
    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            self.request.settimeout(12)
            if hasattr(socket, 'SO_PEERCRED'):
                _, uid, _ = struct.unpack('3i', self.request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            elif hasattr(self.request, 'getpeereid'):
                uid, _ = self.request.getpeereid()
            else:
                return  # Fail closed if peer identity cannot be checked.
            if uid != peer_uid:
                return
            try:
                raw = self.rfile.readline(MAX_REQUEST+1)
                if len(raw) > MAX_REQUEST or not raw.endswith(b'\n'):
                    raise ProviderError('invalid_change',400)
                body = json.loads(raw)
                if not isinstance(body, dict):
                    raise ProviderError('invalid_change',400)
                result = {'data':broker.request(**body)}
            except ProviderError as exc:
                result = {'error':{'code':exc.code,'status':exc.status}}
            except Exception:
                result = {'error':{'code':'provider_unavailable','status':503}}
            self.wfile.write(json.dumps(result, separators=(',',':')).encode()+b'\n')
    path = Path(socket_path)
    if not path.is_absolute() or not path.parent.is_dir():
        raise ValueError('Invalid socket')
    if path.exists():
        # Never replace a possibly active service socket.
        raise ValueError('Socket already exists')
    class Server(socketserver.ThreadingUnixStreamServer):
        daemon_threads = True
    with Server(str(path), Handler) as server:
        path.chmod(0o660)
        server.serve_forever()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--bindings', required=True)
    parser.add_argument('--socket', required=True)
    parser.add_argument('--audit', required=True)
    parser.add_argument('--peer-uid', required=True, type=int)
    parser.add_argument('--source')
    parser.add_argument('--python')
    parser.add_argument('--supabase-url', required=True)
    parser.add_argument('--publishable-key', required=True)
    args = parser.parse_args()
    os.umask(0o077)
    config = Path(args.bindings)
    if not config.is_absolute() or config.stat().st_size > 1024*1024:
        raise ValueError('Invalid bindings file')
    # Reject an occupied socket before opening/updating command metadata.
    socket_path = Path(args.socket)
    if not socket_path.is_absolute() or socket_path.exists() or socket_path.is_symlink():
        raise ValueError('Socket already exists or is invalid')
    from backend.provider_native import NativeProviderAdapter
    native = NativeProviderAdapter(hermes_source=args.source, python_executable=args.python)
    settings = Settings(mode='supabase', supabase_url=args.supabase_url, supabase_key=args.publishable_key)
    if not settings.configured:
        raise ValueError('Provider authorization must be configured')
    serve(ProviderBroker(json.loads(config.read_text()), args.audit, native=native,
                         gateway=SupabaseGateway(settings)), args.socket, args.peer_uid)


if __name__ == '__main__':
    main()
