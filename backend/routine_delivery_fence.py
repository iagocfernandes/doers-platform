"""Durable admission, drain and receipt states for forwarded routine occurrences.

Internal component only: the caller MUST authenticate and authorize its Scope,
validate source/owner bindings and obtain real transport evidence. It neither
changes cron jobs nor calls a sender. In particular, ``accepted`` means that a
trusted adapter reported acceptance with a receipt, not delivery to a device.
"""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import hashlib
import hmac
import json
import math
import os
import re
import sqlite3
import stat
import threading
from uuid import UUID, uuid4

PROFILE = re.compile(r'[a-z0-9][a-z0-9_-]{0,63}\Z')
DIGEST = re.compile(r'[0-9a-f]{64}\Z')
MAX_PAYLOAD_BYTES = 48 * 1024


class FenceError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _uuid(value):
    try:
        if not isinstance(value, str) or str(UUID(value)) != value:
            raise ValueError
        return value
    except (ValueError, AttributeError, TypeError):
        raise FenceError('invalid_input') from None


def _digest(value):
    if not isinstance(value, str) or not DIGEST.fullmatch(value):
        raise FenceError('invalid_input')
    return value


def _instant(value):
    try:
        if not isinstance(value, str) or len(value) > 64:
            raise ValueError
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.tzinfo is None or parsed.utcoffset() is None:
            raise ValueError
        return parsed.astimezone(timezone.utc).isoformat(timespec='microseconds')
    except (ValueError, TypeError, OverflowError):
        raise FenceError('invalid_input') from None


def _finite_number(value):
    if type(value) not in (int, float):
        return False
    try:
        return math.isfinite(value)
    except (OverflowError, TypeError):
        return False


@dataclass(frozen=True)
class Scope:
    """Identifiers already authenticated and resolved by the caller, never client paths."""
    org_id: str
    agent_id: str
    profile_id: str
    owner_id: str

    def __post_init__(self):
        for value in (self.org_id, self.agent_id, self.owner_id):
            _uuid(value)
        if not isinstance(self.profile_id, str) or not PROFILE.fullmatch(self.profile_id):
            raise FenceError('invalid_input')

    @property
    def key(self):
        raw = json.dumps([self.org_id, self.agent_id, self.profile_id, self.owner_id], separators=(',', ':'))
        return hashlib.sha256(raw.encode()).hexdigest()

    @property
    def profile_key(self):
        raw = json.dumps([self.org_id, self.agent_id, self.profile_id], separators=(',', ':'))
        return hashlib.sha256(raw.encode()).hexdigest()


def _scope(scope):
    if not isinstance(scope, Scope):
        raise FenceError('invalid_input')
    return scope.profile_key


def _event_id(scope_key, owner_key, source_ref, occurrence):
    return hashlib.sha256(json.dumps([scope_key, owner_key, source_ref, occurrence], separators=(',', ':')).encode()).hexdigest()


def legacy_payload(chat, message):
    """Canonical bytes for a verified legacy recipient/message; never log these."""
    if not isinstance(chat, str) or not isinstance(message, str):
        raise FenceError('invalid_input')
    try:
        return json.dumps([chat, message], ensure_ascii=False, separators=(',', ':')).encode('utf-8')
    except UnicodeError:
        raise FenceError('invalid_input') from None


def _fingerprint(secret, label, value):
    return hmac.new(secret, label + b'\x00' + value, hashlib.sha256).hexdigest()


class FenceStore:
    """Persistent local protocol. DB path and HMAC inputs are server-controlled.

    SQLite BEGIN IMMEDIATE serializes admission, fencing and transitions across
    participating processes. This does NOT fence a scheduler that bypasses it.
    """
    def __init__(self, db_path):
        self._lock = threading.RLock()
        self.db = None
        try:
            if str(db_path) != ':memory:':
                # The caller supplies a private server-side location, never a
                # request path. Do not follow an existing database symlink.
                fd = os.open(db_path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
                try:
                    info = os.fstat(fd)
                    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
                            info.st_uid != os.geteuid() or stat.S_IMODE(info.st_mode) & 0o077):
                        raise OSError('unsafe database permissions')
                finally:
                    os.close(fd)
            self.db = sqlite3.connect(str(db_path), timeout=5, isolation_level=None, check_same_thread=False)
            self.db.row_factory = sqlite3.Row
            self.db.execute('PRAGMA busy_timeout=5000')
            self.db.execute('PRAGMA journal_mode=WAL')
            self.db.execute('PRAGMA synchronous=FULL')
            self.db.executescript('''
                CREATE TABLE IF NOT EXISTS routine_fence_scopes (
                    scope_key TEXT PRIMARY KEY, state TEXT NOT NULL, cutover_attestation TEXT,
                    cutover_attester TEXT, legacy_key_check TEXT
                );
                CREATE TABLE IF NOT EXISTS routine_fence_occurrences (
                    occurrence_id TEXT PRIMARY KEY, scope_key TEXT NOT NULL, owner_key TEXT NOT NULL, source_ref TEXT NOT NULL,
                    scheduled_at TEXT NOT NULL, payload_digest TEXT NOT NULL, origin TEXT NOT NULL,
                    status TEXT NOT NULL, token TEXT NOT NULL, receipt_digest TEXT, attestation_id TEXT,
                    UNIQUE(scope_key, owner_key, source_ref, scheduled_at)
                );
                CREATE INDEX IF NOT EXISTS routine_fence_scope_state
                    ON routine_fence_occurrences(scope_key, status);
                CREATE TABLE IF NOT EXISTS routine_fence_legacy_claims (
                    occurrence_id TEXT PRIMARY KEY, legacy_rowid INTEGER NOT NULL, next_epoch REAL NOT NULL
                );
                CREATE UNIQUE INDEX IF NOT EXISTS routine_fence_receipt_once
                    ON routine_fence_occurrences(scope_key, owner_key, receipt_digest)
                    WHERE receipt_digest IS NOT NULL;
                CREATE TABLE IF NOT EXISTS routine_fence_audit (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT, scope_key TEXT NOT NULL, owner_key TEXT NOT NULL,
                    occurrence_id TEXT, action TEXT NOT NULL, at TEXT NOT NULL, evidence_digest TEXT
                );
            ''')
        except (sqlite3.Error, OSError, ValueError):
            if self.db is not None:
                self.db.close()
            raise FenceError('unavailable') from None

    def close(self):
        with self._lock:
            self.db.close()

    @contextmanager
    def _transaction(self):
        with self._lock:
            try:
                self.db.execute('BEGIN IMMEDIATE')
                yield
                self.db.execute('COMMIT')
            except BaseException as exc:
                try:
                    self.db.execute('ROLLBACK')
                except sqlite3.Error:
                    pass
                if isinstance(exc, sqlite3.Error):
                    raise FenceError('unavailable') from None
                raise

    def _state(self, key):
        row = self.db.execute('SELECT state,cutover_attestation,cutover_attester,legacy_key_check FROM routine_fence_scopes WHERE scope_key=?', (key,)).fetchone()
        if row is None:
            raise FenceError('scope_not_registered')
        return row

    def _occurrence(self, key, owner_key, occurrence_id):
        _digest(occurrence_id)
        row = self.db.execute('SELECT * FROM routine_fence_occurrences WHERE scope_key=? AND owner_key=? AND occurrence_id=?',
                              (key, owner_key, occurrence_id)).fetchone()
        if row is None:
            raise FenceError('not_found')
        return row

    def _audit(self, key, owner_key, occurrence_id, action, evidence=None):
        self.db.execute('INSERT INTO routine_fence_audit(scope_key,owner_key,occurrence_id,action,at,evidence_digest) VALUES (?,?,?,?,?,?)',
                        (key, owner_key, occurrence_id, action, datetime.now(timezone.utc).isoformat(), evidence))

    def _legacy_schema(self):
        """Fail closed if the installed table differs from the inspected legacy version."""
        table = self.db.execute("SELECT type,sql FROM sqlite_master WHERE name='wa_dm_routines'").fetchone()
        sql = (table['sql'] or '').upper() if table else ''
        if (not table or table['type'] != 'table' or 'WITHOUT ROWID' in sql or
                sql.lstrip().startswith('CREATE VIRTUAL TABLE') or
                self.db.execute("SELECT 1 FROM sqlite_master WHERE type='trigger' AND tbl_name='wa_dm_routines' LIMIT 1").fetchone()):
            raise FenceError('legacy_schema')
        columns = self.db.execute('PRAGMA table_xinfo(wa_dm_routines)').fetchall()
        expected = [('scope', 'TEXT', 1), ('person', 'TEXT', 2), ('chat', 'TEXT', 3),
                    ('message', 'TEXT', 4), ('hour', 'INTEGER', 5), ('minute', 'INTEGER', 6),
                    ('weekdays', 'INTEGER', 7), ('next_run', 'REAL', 0)]
        if ([(item['name'], item['type'].upper(), item['pk']) for item in columns] != expected or
                any(item['hidden'] for item in columns)):
            raise FenceError('legacy_schema')

    @staticmethod
    def _public(row):
        result = {'occurrence_id': row['occurrence_id'], 'status': row['status']}
        if row['status'] == 'admitted':
            result['token'] = row['token']
        return result

    def receipt(self, scope, occurrence_id):
        """Read one owner's recorded state; no admission token is exposed."""
        key = _scope(scope)
        with self._transaction():
            self._state(key)
            row = self._occurrence(key, scope.key, occurrence_id)
            result = self._public(row)
            result.pop('token', None)
            result['authority'] = row['origin']
            if row['receipt_digest']:
                result['receipt_digest'] = row['receipt_digest']
            return result

    def register(self, scope, authority='legacy'):
        key = _scope(scope)
        if authority not in ('legacy', 'hermes'):
            raise FenceError('invalid_input')
        with self._transaction():
            created = self.db.execute('INSERT OR IGNORE INTO routine_fence_scopes(scope_key,state) VALUES (?,?)', (key, authority)).rowcount
            row = self._state(key)
            if row['state'] != authority:
                raise FenceError('authority_conflict')
            if created:
                self._audit(key, scope.key, None, 'registered_' + authority)
            return {'authority': row['state']}

    def admit(self, scope, origin, source_ref, scheduled_at, payload_digest, *, require_legacy_claim=False):
        key = _scope(scope)
        source_ref, payload_digest, slot = _digest(source_ref), _digest(payload_digest), _instant(scheduled_at)
        if origin not in ('legacy', 'hermes'):
            raise FenceError('invalid_input')
        occurrence_id = _event_id(key, scope.key, source_ref, slot)
        with self._transaction():
            state = self._state(key)['state']
            if state != origin:
                raise FenceError('admission_fenced')
            row = self.db.execute('SELECT * FROM routine_fence_occurrences WHERE occurrence_id=? AND scope_key=?',
                                  (occurrence_id, key)).fetchone()
            if origin == 'legacy' and require_legacy_claim:
                claim = self.db.execute('SELECT 1 FROM routine_fence_legacy_claims WHERE occurrence_id=?', (occurrence_id,)).fetchone()
                if row is None or claim is None:
                    raise FenceError('legacy_claim_required')
            if row:
                if row['owner_key'] != scope.key:
                    raise FenceError('not_found')
                if row['payload_digest'] != payload_digest:
                    raise FenceError('payload_conflict')
                return self._public(row)
            token = str(uuid4())
            self.db.execute('INSERT INTO routine_fence_occurrences VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                            (occurrence_id, key, scope.key, source_ref, slot, payload_digest, origin, 'admitted', token, None, None))
            self._audit(key, scope.key, occurrence_id, 'admitted')
            return self._public(self._occurrence(key, scope.key, occurrence_id))

    def legacy_create(self, scope, chat, message, hour, minute, weekdays, next_epoch):
        """Fenced insert compatible with the legacy table; caller enforces channel policy."""
        key = _scope(scope)
        if scope.profile_id != 'default':
            raise FenceError('profile_unsupported')
        if (not isinstance(chat, str) or not 1 <= len(chat) <= 256 or
                not isinstance(message, str) or not 1 <= len(message) <= 500 or
                type(hour) is not int or not 0 <= hour <= 23 or
                type(minute) is not int or not 0 <= minute <= 59 or
                type(weekdays) not in (int, bool) or weekdays not in (0, 1) or
                not _finite_number(next_epoch)):
            raise FenceError('invalid_input')
        try:
            datetime.fromtimestamp(next_epoch, timezone.utc)
        except (ValueError, OverflowError, OSError):
            raise FenceError('invalid_input') from None
        legacy_scope = ':'.join((scope.org_id, scope.agent_id, scope.profile_id))
        with self._transaction():
            if self._state(key)['state'] != 'legacy':
                raise FenceError('admission_fenced')
            self._legacy_schema()
            created = self.db.execute('INSERT OR IGNORE INTO wa_dm_routines VALUES (?,?,?,?,?,?,?,?)',
                                      (legacy_scope, scope.owner_id, chat, message, hour, minute, int(weekdays), next_epoch)).rowcount
            if created:
                self._audit(key, scope.key, None, 'legacy_created')
            return {'created': bool(created)}

    def legacy_cancel(self, scope, chat):
        """Fence cancellation; do not race any unresolved send owned by this person."""
        key = _scope(scope)
        if scope.profile_id != 'default':
            raise FenceError('profile_unsupported')
        if not isinstance(chat, str) or not 1 <= len(chat) <= 256:
            raise FenceError('invalid_input')
        legacy_scope = ':'.join((scope.org_id, scope.agent_id, scope.profile_id))
        with self._transaction():
            if self._state(key)['state'] != 'legacy':
                raise FenceError('admission_fenced')
            self._legacy_schema()
            # A receipt doesn't reveal a chat. Conservatively block while ANY
            # occurrence of this owner is unresolved, rather than race a send.
            pending = self.db.execute("SELECT count(*) FROM routine_fence_occurrences WHERE scope_key=? AND owner_key=? AND status IN ('admitted','forwarding','unknown','not_sent','held')", (key, scope.key)).fetchone()[0]
            if pending:
                raise FenceError('drain_pending')
            removed = self.db.execute('DELETE FROM wa_dm_routines WHERE scope=? AND person=? AND chat=?',
                                      (legacy_scope, scope.owner_id, chat)).rowcount
            if removed:
                self._audit(key, scope.key, None, 'legacy_cancelled')
            return {'cancelled': removed}

    def claim_legacy(self, scope, row_id, expected_epoch, next_epoch, secret, *, now_epoch):
        """Atomically fence, advance and record an ab68f10 legacy occurrence.

        This must point to the SAME private SQLite file used by the legacy
        scheduler. The caller must independently revalidate channel policy and
        authorize the trusted owner/profile before calling; this method is not
        an HTTP endpoint and does not send. Other legacy writers must also use
        the same admission fence for the guarantee to hold.
        """
        key = _scope(scope)
        if scope.profile_id != 'default':
            raise FenceError('profile_unsupported')
        if (type(row_id) is not int or row_id <= 0 or not isinstance(secret, bytes) or len(secret) < 32 or
                not _finite_number(expected_epoch) or not _finite_number(next_epoch) or
                not _finite_number(now_epoch) or next_epoch <= expected_epoch):
            raise FenceError('invalid_input')
        try:
            slot = datetime.fromtimestamp(expected_epoch, timezone.utc).isoformat(timespec='microseconds')
            datetime.fromtimestamp(next_epoch, timezone.utc)
        except (ValueError, OverflowError, OSError):
            raise FenceError('invalid_input') from None
        legacy_scope = ':'.join((scope.org_id, scope.agent_id, scope.profile_id))
        with self._transaction():
            state = self._state(key)
            if state['state'] != 'legacy':
                raise FenceError('admission_fenced')
            self._legacy_schema()
            key_check = _fingerprint(secret, b'legacy-key-check', key.encode('ascii'))
            if state['legacy_key_check'] is not None and not hmac.compare_digest(state['legacy_key_check'], key_check):
                raise FenceError('key_conflict')
            row = self.db.execute('SELECT scope,person,chat,message,hour,minute,weekdays,next_run FROM wa_dm_routines WHERE rowid=? AND scope=? AND person=?',
                                  (row_id, legacy_scope, scope.owner_id)).fetchone()
            if row is None:
                raise FenceError('not_found')
            if (type(row['hour']) is not int or not 0 <= row['hour'] <= 23 or
                    type(row['minute']) is not int or not 0 <= row['minute'] <= 59 or
                    type(row['weekdays']) is not int or row['weekdays'] not in (0, 1)):
                raise FenceError('invalid_input')
            try:
                natural_key = json.dumps([row['scope'], row['person'], row['chat'], row['message'], row['hour'], row['minute'], row['weekdays']],
                                         ensure_ascii=False, separators=(',', ':')).encode('utf-8')
                payload = legacy_payload(row['chat'], row['message'])
                if not 0 < len(payload) <= MAX_PAYLOAD_BYTES:
                    raise FenceError('invalid_input')
            except (TypeError, UnicodeError):
                raise FenceError('invalid_input') from None
            source_ref = _fingerprint(secret, b'legacy-routine', natural_key)
            payload_digest = _fingerprint(secret, b'payload', payload)
            occurrence_id = _event_id(key, scope.key, source_ref, slot)
            existing = self.db.execute('SELECT * FROM routine_fence_occurrences WHERE occurrence_id=? AND scope_key=? AND owner_key=?',
                                       (occurrence_id, key, scope.key)).fetchone()
            if existing:
                claim = self.db.execute('SELECT legacy_rowid,next_epoch FROM routine_fence_legacy_claims WHERE occurrence_id=?', (occurrence_id,)).fetchone()
                if (claim is None or claim['legacy_rowid'] != row_id or claim['next_epoch'] != next_epoch or
                        existing['payload_digest'] != payload_digest):
                    raise FenceError('claim_conflict')
                return self._public(existing) | {'source_ref': source_ref}
            if now_epoch < expected_epoch:
                raise FenceError('not_due')
            if now_epoch - expected_epoch >= 900:
                # The old worker silently skipped these. Do not advance or
                # dispatch without an explicit reconciliation decision.
                raise FenceError('occurrence_expired')
            changed = self.db.execute('UPDATE wa_dm_routines SET next_run=? WHERE rowid=? AND scope=? AND person=? AND next_run=?',
                                      (next_epoch, row_id, legacy_scope, scope.owner_id, expected_epoch)).rowcount
            if changed != 1:
                raise FenceError('stale_occurrence')
            if state['legacy_key_check'] is None:
                self.db.execute('UPDATE routine_fence_scopes SET legacy_key_check=? WHERE scope_key=?', (key_check, key))
            self.db.execute('INSERT INTO routine_fence_occurrences VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                            (occurrence_id, key, scope.key, source_ref, slot, payload_digest, 'legacy', 'admitted', str(uuid4()), None, None))
            self.db.execute('INSERT INTO routine_fence_legacy_claims VALUES (?,?,?)', (occurrence_id, row_id, next_epoch))
            self._audit(key, scope.key, occurrence_id, 'legacy_claimed')
            return self._public(self._occurrence(key, scope.key, occurrence_id)) | {'source_ref': source_ref}

    def begin_forward(self, scope, occurrence_id, token):
        key, token = _scope(scope), _uuid(token)
        with self._transaction():
            row = self._occurrence(key, scope.key, occurrence_id)
            if row['token'] != token:
                raise FenceError('not_found')
            if row['status'] == 'forwarding':
                raise FenceError('already_forwarding')
            if row['status'] != 'admitted' or self._state(key)['state'] != row['origin']:
                raise FenceError('admission_fenced')
            self.db.execute("UPDATE routine_fence_occurrences SET status='forwarding' WHERE occurrence_id=? AND scope_key=?", (occurrence_id, key))
            self._audit(key, scope.key, occurrence_id, 'forwarding')
            return {'status': 'forwarding'}

    def settle(self, scope, occurrence_id, token, outcome, receipt_digest=None):
        key, token = _scope(scope), _uuid(token)
        if outcome not in ('accepted', 'unknown', 'not_sent'):
            raise FenceError('invalid_input')
        if outcome == 'accepted':
            if receipt_digest is None:
                raise FenceError('receipt_required')
            _digest(receipt_digest)
        elif receipt_digest is not None:
            raise FenceError('invalid_input')
        with self._transaction():
            row = self._occurrence(key, scope.key, occurrence_id)
            if row['token'] != token:
                raise FenceError('not_found')
            if row['status'] == outcome and row['receipt_digest'] == receipt_digest:
                return {'status': outcome}
            # A late receipt from the same original in-flight attempt can settle
            # an unknown outcome; no new send is started by this transition.
            if row['status'] != 'forwarding' and not (row['status'] == 'unknown' and outcome == 'accepted'):
                raise FenceError('result_conflict')
            try:
                self.db.execute('UPDATE routine_fence_occurrences SET status=?,receipt_digest=? WHERE occurrence_id=? AND scope_key=?',
                                (outcome, receipt_digest, occurrence_id, key))
            except sqlite3.IntegrityError:
                raise FenceError('receipt_conflict') from None
            self._audit(key, scope.key, occurrence_id, outcome, receipt_digest)
            return {'status': outcome}

    def retry_not_sent(self, scope, occurrence_id):
        key = _scope(scope)
        with self._transaction():
            row = self._occurrence(key, scope.key, occurrence_id)
            if self._state(key)['state'] != row['origin']:
                raise FenceError('admission_fenced')
            if row['status'] == 'admitted':
                return self._public(row)
            if row['status'] != 'not_sent':
                raise FenceError('retry_forbidden')
            self.db.execute("UPDATE routine_fence_occurrences SET status='admitted',token=?,receipt_digest=NULL WHERE occurrence_id=? AND scope_key=?",
                            (str(uuid4()), occurrence_id, key))
            self._audit(key, scope.key, occurrence_id, 'retry_admitted')
            return self._public(self._occurrence(key, scope.key, occurrence_id))

    def mark_unknown(self, scope, occurrence_id, attestation_id):
        """Record a verified interrupted/abandoned attempt; never retry it here."""
        key, attestation_id = _scope(scope), _uuid(attestation_id)
        with self._transaction():
            row = self._occurrence(key, scope.key, occurrence_id)
            if row['status'] == 'unknown' and row['attestation_id'] == attestation_id:
                return {'status': 'unknown'}
            if row['status'] != 'forwarding':
                raise FenceError('result_conflict')
            self.db.execute("UPDATE routine_fence_occurrences SET status='unknown',attestation_id=? WHERE occurrence_id=? AND scope_key=?",
                            (attestation_id, occurrence_id, key))
            self._audit(key, scope.key, occurrence_id, 'abandoned_unknown', hashlib.sha256(attestation_id.encode()).hexdigest())
            return {'status': 'unknown'}

    def begin_drain(self, scope, expected_authority='legacy'):
        key = _scope(scope)
        if expected_authority != 'legacy':
            raise FenceError('invalid_input')
        with self._transaction():
            state = self._state(key)['state']
            if state not in ('legacy', 'draining_legacy'):
                raise FenceError('authority_conflict')
            self.db.execute("UPDATE routine_fence_scopes SET state='draining_legacy' WHERE scope_key=?", (key,))
            # These have not begun forwarding; do not silently lose them.
            self.db.execute("UPDATE routine_fence_occurrences SET status='held' WHERE scope_key=? AND status='admitted'", (key,))
            if state == 'legacy':
                self._audit(key, scope.key, None, 'drain_started')
        return self.drain_status(scope)

    def drain_status(self, scope):
        key = _scope(scope)
        with self._transaction():
            state = self._state(key)['state']
            rows = self.db.execute('SELECT status,count(*) AS n FROM routine_fence_occurrences WHERE scope_key=? GROUP BY status', (key,)).fetchall()
            counts = {row['status']: row['n'] for row in rows}
            return {'state': state, 'pending_forwarding': counts.get('forwarding', 0),
                    'pending_unknown': counts.get('unknown', 0), 'pending_held': counts.get('held', 0),
                    'pending_not_sent': counts.get('not_sent', 0)}

    def reconcile(self, scope, occurrence_id, resolution, attestation_id, receipt_digest=None):
        key, attestation_id = _scope(scope), _uuid(attestation_id)
        if resolution not in ('accepted', 'waived'):
            raise FenceError('invalid_input')
        if resolution == 'accepted':
            if receipt_digest is None:
                raise FenceError('receipt_required')
            _digest(receipt_digest)
        elif receipt_digest is not None:
            raise FenceError('invalid_input')
        with self._transaction():
            row = self._occurrence(key, scope.key, occurrence_id)
            if (row['status'] == resolution and row['attestation_id'] == attestation_id and
                    row['receipt_digest'] == receipt_digest):
                return {'status': resolution}
            if row['status'] not in ('unknown', 'held', 'not_sent') or (resolution == 'accepted' and row['status'] != 'unknown'):
                raise FenceError('result_conflict')
            # The component records the attestation but cannot verify it. The
            # authenticated caller must verify the independent evidence/decision.
            try:
                self.db.execute('UPDATE routine_fence_occurrences SET status=?,receipt_digest=?,attestation_id=? WHERE occurrence_id=? AND scope_key=?',
                                (resolution, receipt_digest, attestation_id, occurrence_id, key))
            except sqlite3.IntegrityError:
                raise FenceError('receipt_conflict') from None
            self._audit(key, scope.key, occurrence_id, 'reconciled_' + resolution, receipt_digest or hashlib.sha256(attestation_id.encode()).hexdigest())
            return {'status': resolution}

    def restore_legacy(self, scope, attestation_id):
        """Abort a pre-cutover drain after independent reconciliation.

        This is ledger restoration only. The caller must verify and authorize
        the attestation, and ensure all participating workers use this ledger.
        A cutover to Hermes cannot be reversed by this method.
        """
        key, attestation_id = _scope(scope), _uuid(attestation_id)
        evidence = hashlib.sha256(attestation_id.encode()).hexdigest()
        with self._transaction():
            state = self._state(key)['state']
            last = self.db.execute(
                'SELECT action,owner_key,evidence_digest FROM routine_fence_audit WHERE scope_key=? ORDER BY seq DESC LIMIT 1',
                (key,)).fetchone()
            if state == 'legacy' and last and last['action'] == 'legacy_restored' and last['owner_key'] == scope.key and last['evidence_digest'] == evidence:
                return {'authority': 'legacy'}
            if state != 'draining_legacy':
                raise FenceError('authority_conflict')
            used = self.db.execute(
                "SELECT 1 FROM routine_fence_audit WHERE scope_key=? AND action='legacy_restored' AND evidence_digest=? LIMIT 1",
                (key, evidence)).fetchone()
            if used:
                raise FenceError('attestation_reused')
            pending = self.db.execute(
                "SELECT count(*) FROM routine_fence_occurrences WHERE scope_key=? AND status IN ('admitted','forwarding','unknown','held','not_sent')", (key,)).fetchone()[0]
            if pending:
                raise FenceError('drain_pending')
            self.db.execute("UPDATE routine_fence_scopes SET state='legacy' WHERE scope_key=?", (key,))
            self._audit(key, scope.key, None, 'legacy_restored', evidence)
            return {'authority': 'legacy'}

    def authorize_cutover(self, scope, attestation_id):
        key, attestation_id = _scope(scope), _uuid(attestation_id)
        with self._transaction():
            row = self._state(key)
            if row['state'] == 'hermes':
                if row['cutover_attestation'] == attestation_id and row['cutover_attester'] == scope.key:
                    return {'authority': 'hermes'}
                raise FenceError('authority_conflict')
            if row['state'] != 'draining_legacy':
                raise FenceError('authority_conflict')
            pending = self.db.execute("SELECT count(*) FROM routine_fence_occurrences WHERE scope_key=? AND status IN ('forwarding','unknown','held','not_sent')", (key,)).fetchone()[0]
            if pending:
                raise FenceError('drain_pending')
            # This external attestation represents the separately verified drain
            # of pre-fence legacy work; no local table can prove it retroactively.
            self.db.execute("UPDATE routine_fence_scopes SET state='hermes',cutover_attestation=?,cutover_attester=? WHERE scope_key=?", (attestation_id, scope.key, key))
            self._audit(key, scope.key, None, 'cutover_attested', hashlib.sha256(attestation_id.encode()).hexdigest())
            return {'authority': 'hermes'}
