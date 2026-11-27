"""Durable, organization-scoped selection of the Office task manager.

The caller owns authentication and membership checks.  This store only gives
that already-authorized caller a small CAS/idempotency boundary on the same
SQLite connection used by an Office instance; it performs no network I/O.
"""
import hashlib
import json
from uuid import UUID

from backend.operations import BrokerError


MANAGERS = frozenset(('doers', 'notion'))
_MAX_REVISION = 2147483647


def _uuid(value):
    if not isinstance(value, str) or str(UUID(value)) != value:
        raise ValueError
    return value


class TaskManagerPolicy:
    """Task-manager policy with a Doers default until an organization chooses.

    ``db`` must be the Office instance's SQLite connection.  ``set`` uses
    ``BEGIN IMMEDIATE`` so a revision CAS and an idempotency reservation share
    one SQLite write transaction.  The caller must verify that ``actor`` may
    alter ``organization`` before calling it.
    """

    def __init__(self, db):
        self.db = db
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS office_task_manager_policies (
              organization TEXT PRIMARY KEY, manager TEXT NOT NULL,
              revision INTEGER NOT NULL, actor TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS office_task_manager_policy_commands (
              organization TEXT NOT NULL, actor TEXT NOT NULL, key TEXT NOT NULL,
              digest TEXT NOT NULL, result TEXT NOT NULL,
              PRIMARY KEY(organization, actor, key));
        ''')

    @staticmethod
    def _scope(organization):
        try:
            return _uuid(organization)
        except (TypeError, ValueError, AttributeError):
            raise BrokerError('invalid_change', 400) from None

    @staticmethod
    def _command(actor, manager, expected_revision, idempotency_key):
        try:
            actor, key = _uuid(actor), _uuid(idempotency_key)
            if manager not in MANAGERS or type(expected_revision) is not int or not 0 <= expected_revision < _MAX_REVISION:
                raise ValueError
            return actor, manager, expected_revision, key
        except (TypeError, ValueError, AttributeError):
            raise BrokerError('invalid_change', 400) from None

    @staticmethod
    def _snapshot(row):
        return {'manager': row['manager'], 'revision': row['revision']} if row else {'manager': 'doers', 'revision': 0}

    def get(self, organization):
        organization = self._scope(organization)
        row = self.db.execute('SELECT manager,revision FROM office_task_manager_policies WHERE organization=?',
                              (organization,)).fetchone()
        return self._snapshot(row)

    def set(self, organization, actor, manager, expected_revision, idempotency_key):
        organization = self._scope(organization)
        actor, manager, expected_revision, key = self._command(actor, manager, expected_revision, idempotency_key)
        digest = hashlib.sha256(json.dumps([manager, expected_revision], separators=(',', ':')).encode()).hexdigest()
        self.db.execute('BEGIN IMMEDIATE')
        try:
            previous = self.db.execute(
                'SELECT digest,result FROM office_task_manager_policy_commands WHERE organization=? AND actor=? AND key=?',
                (organization, actor, key)).fetchone()
            if previous:
                if previous['digest'] != digest:
                    raise BrokerError('idempotency_conflict', 409)
                self.db.execute('COMMIT')
                return json.loads(previous['result'])
            current = self.db.execute(
                'SELECT manager,revision FROM office_task_manager_policies WHERE organization=?', (organization,)).fetchone()
            if self._snapshot(current)['revision'] != expected_revision:
                raise BrokerError('stale_revision', 409)
            snapshot = {'manager': manager, 'revision': expected_revision + 1}
            self.db.execute(
                'INSERT OR REPLACE INTO office_task_manager_policies(organization,manager,revision,actor) VALUES(?,?,?,?)',
                (organization, manager, snapshot['revision'], actor))
            self.db.execute(
                'INSERT INTO office_task_manager_policy_commands(organization,actor,key,digest,result) VALUES(?,?,?,?,?)',
                (organization, actor, key, digest, json.dumps(snapshot, separators=(',', ':'))))
            self.db.execute('COMMIT')
            return snapshot
        except Exception:
            if self.db.in_transaction:
                self.db.execute('ROLLBACK')
            raise
