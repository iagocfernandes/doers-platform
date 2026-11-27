"""Central organization task-manager policy and non-expiring action fences.

Policy changes belong to the authenticated panel service. Runtime reads and
leases belong on a separate Unix listener whose organization/agent identity is
fixed by construction; request payloads never grant that identity.
"""
import hashlib
import json
import re
import sqlite3
import time
from contextlib import contextmanager
from functools import wraps
from threading import RLock
from uuid import UUID, uuid4

from backend.operations import BrokerError


POLICY_GET = 'task_manager_policy_get'
POLICY_SET = 'task_manager_policy_set'
LEASE_ACQUIRE = 'task_manager_policy_lease_acquire'
LEASE_FINISH = 'task_manager_policy_lease_finish'
RUNTIME_REGISTER = 'task_manager_runtime_register'
CONTROL_OPERATIONS = frozenset((POLICY_GET, POLICY_SET))
RUNTIME_OPERATIONS = frozenset((POLICY_GET, LEASE_ACQUIRE, LEASE_FINISH, RUNTIME_REGISTER))
MANAGERS = frozenset(('doers', 'notion'))
PROFILE = re.compile(r'[a-z0-9][a-z0-9_-]{0,63}\Z')
_MAX_REVISION = 2147483647


def locked(method):
    @wraps(method)
    def synchronized(self, *args, **kwargs):
        with self.lock:
            return method(self, *args, **kwargs)
    return synchronized


def canonical_uuid(value):
    try:
        if not isinstance(value, str) or str(UUID(value)) != value:
            raise ValueError
        return value
    except (ValueError, TypeError, AttributeError):
        raise BrokerError('invalid_change', 400) from None


def checked_profile(value):
    if not isinstance(value, str) or not PROFILE.fullmatch(value):
        raise BrokerError('not_found', 404)
    return value


class OrganizationTaskManagerPolicy:
    """Organization authority shared by all agents enrolled in its service.

    ``runtime_readiness`` must consult a complete authenticated agent directory,
    including its version, and current runtime registrations. Missing or failed
    proof is false. A pending lease never expires automatically: after a crash it
    blocks policy changes until the same fixed runtime reconciles the operation.
    """

    def __init__(self, database, runtime_readiness=None, *, activation_enabled=False,
                 clock=time.time, registration_ttl=90):
        self.runtime_readiness = runtime_readiness
        if type(activation_enabled) is not bool:
            raise ValueError('Invalid task-manager activation setting')
        self.activation_enabled = activation_enabled
        if not callable(clock) or type(registration_ttl) is not int or not 30 <= registration_ttl <= 300:
            raise ValueError('Invalid runtime registration settings')
        self.clock, self.registration_ttl = clock, registration_ttl
        self.lock = RLock()
        self.db = sqlite3.connect(database, timeout=5, isolation_level=None, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS organization_task_manager_policies (
              organization TEXT PRIMARY KEY, manager TEXT NOT NULL,
              revision INTEGER NOT NULL, actor TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS organization_task_manager_policy_commands (
              organization TEXT NOT NULL, actor TEXT NOT NULL, key TEXT NOT NULL,
              digest TEXT NOT NULL, result TEXT NOT NULL,
              PRIMARY KEY(organization, actor, key));
            CREATE TABLE IF NOT EXISTS organization_task_manager_leases (
              id TEXT PRIMARY KEY, organization TEXT NOT NULL, agent TEXT NOT NULL,
              profile TEXT NOT NULL, operation_key TEXT NOT NULL, digest TEXT NOT NULL,
              manager TEXT NOT NULL, revision INTEGER NOT NULL, state TEXT NOT NULL,
              UNIQUE(organization, agent, profile, operation_key));
            CREATE INDEX IF NOT EXISTS organization_task_manager_pending_leases
              ON organization_task_manager_leases(organization, state);
            CREATE TABLE IF NOT EXISTS organization_task_manager_directories (
              organization TEXT PRIMARY KEY, revision TEXT NOT NULL, complete INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS organization_task_manager_runtime_agents (
              organization TEXT NOT NULL, agent TEXT NOT NULL,
              PRIMARY KEY(organization, agent));
            CREATE TABLE IF NOT EXISTS organization_task_manager_runtime_registrations (
              organization TEXT NOT NULL, agent TEXT NOT NULL, revision TEXT NOT NULL,
              instance TEXT NOT NULL, observed REAL NOT NULL,
              PRIMARY KEY(organization, agent));
        ''')

    @staticmethod
    def _snapshot(row):
        return ({'manager': row['manager'], 'revision': row['revision']}
                if row else {'manager': 'doers', 'revision': 0})

    def runtime_ready(self, organization):
        organization = canonical_uuid(organization)
        if not self.activation_enabled:
            return False
        if self.runtime_readiness is not None:
            try:
                return self.runtime_readiness(organization) is True
            except Exception:
                return False
        with self.lock:
            directory = self.db.execute(
                'SELECT revision,complete FROM organization_task_manager_directories WHERE organization=?',
                (organization,)).fetchone()
            if directory is None or directory['complete'] != 1:
                return False
            expected = self.db.execute(
                'SELECT agent FROM organization_task_manager_runtime_agents WHERE organization=?',
                (organization,)).fetchall()
            if not expected:
                return False
            minimum = float(self.clock()) - self.registration_ttl
            ready = self.db.execute(
                'SELECT agent FROM organization_task_manager_runtime_registrations '
                'WHERE organization=? AND revision=? AND observed>?',
                (organization, directory['revision'], minimum)).fetchall()
            return {row['agent'] for row in ready} == {row['agent'] for row in expected}

    @locked
    def configure_runtime_directory(self, organization, revision, agents, *, complete):
        organization, revision = canonical_uuid(organization), canonical_uuid(revision)
        if (type(complete) is not bool or not isinstance(agents, (list, tuple)) or
                not 1 <= len(agents) <= 128):
            raise ValueError('Invalid runtime directory')
        agents = tuple(canonical_uuid(agent) for agent in agents)
        if len(set(agents)) != len(agents):
            raise ValueError('Invalid runtime directory')
        self.db.execute('BEGIN IMMEDIATE')
        try:
            previous = self.db.execute(
                'SELECT revision FROM organization_task_manager_directories WHERE organization=?',
                (organization,)).fetchone()
            self.db.execute(
                'INSERT OR REPLACE INTO organization_task_manager_directories VALUES(?,?,?)',
                (organization, revision, int(complete)))
            self.db.execute(
                'DELETE FROM organization_task_manager_runtime_agents WHERE organization=?',
                (organization,))
            self.db.executemany(
                'INSERT INTO organization_task_manager_runtime_agents VALUES(?,?)',
                ((organization, agent) for agent in agents))
            if previous is None or previous['revision'] != revision:
                self.db.execute(
                    'DELETE FROM organization_task_manager_runtime_registrations WHERE organization=?',
                    (organization,))
            self.db.execute('COMMIT')
        except Exception:
            if self.db.in_transaction:
                self.db.execute('ROLLBACK')
            raise

    @locked
    def register_runtime(self, organization, agent, revision, instance):
        organization, agent = canonical_uuid(organization), canonical_uuid(agent)
        revision, instance = canonical_uuid(revision), canonical_uuid(instance)
        directory = self.db.execute(
            'SELECT revision,complete FROM organization_task_manager_directories WHERE organization=?',
            (organization,)).fetchone()
        enrolled = self.db.execute(
            'SELECT 1 FROM organization_task_manager_runtime_agents WHERE organization=? AND agent=?',
            (organization, agent)).fetchone()
        if directory is None or directory['complete'] != 1 or enrolled is None or directory['revision'] != revision:
            raise BrokerError('task_manager_runtime_unavailable', 503)
        observed = float(self.clock())
        self.db.execute(
            'INSERT OR REPLACE INTO organization_task_manager_runtime_registrations VALUES(?,?,?,?,?)',
            (organization, agent, revision, instance, observed))
        return {'organization_id': organization, 'agent_id': agent,
                'directory_revision': revision, 'runtime_instance': instance,
                'registered': True, 'observed_at': observed}

    @locked
    def get(self, organization):
        organization = canonical_uuid(organization)
        row = self.db.execute(
            'SELECT manager,revision FROM organization_task_manager_policies WHERE organization=?',
            (organization,)).fetchone()
        return self._snapshot(row)

    @locked
    def set(self, organization, actor, manager, expected_revision, idempotency_key):
        """Change after the HTTP route has rechecked owner and provider capability."""
        organization, actor = canonical_uuid(organization), canonical_uuid(actor)
        key = canonical_uuid(idempotency_key)
        if (manager not in MANAGERS or type(expected_revision) is not int or
                not 0 <= expected_revision < _MAX_REVISION):
            raise BrokerError('invalid_change', 400)
        digest = hashlib.sha256(json.dumps(
            [manager, expected_revision], separators=(',', ':')).encode()).hexdigest()
        self.db.execute('BEGIN IMMEDIATE')
        try:
            previous = self.db.execute(
                'SELECT digest,result FROM organization_task_manager_policy_commands '
                'WHERE organization=? AND actor=? AND key=?',
                (organization, actor, key)).fetchone()
            if previous:
                if previous['digest'] != digest:
                    raise BrokerError('idempotency_conflict', 409)
                self.db.execute('COMMIT')
                return json.loads(previous['result'])
            # Bindings alone are not proof of a complete agent directory. Never
            # enable an org-wide policy until the injected authority proves it.
            if not self.runtime_ready(organization):
                raise BrokerError('task_manager_runtime_unavailable', 503)
            if self.db.execute(
                    "SELECT 1 FROM organization_task_manager_leases "
                    "WHERE organization=? AND state='pending' LIMIT 1", (organization,)).fetchone():
                raise BrokerError('task_manager_policy_busy', 409)
            current = self.db.execute(
                'SELECT manager,revision FROM organization_task_manager_policies WHERE organization=?',
                (organization,)).fetchone()
            if self._snapshot(current)['revision'] != expected_revision:
                raise BrokerError('stale_revision', 409)
            result = {'manager': manager, 'revision': expected_revision + 1}
            self.db.execute(
                'INSERT OR REPLACE INTO organization_task_manager_policies '
                '(organization,manager,revision,actor) VALUES(?,?,?,?)',
                (organization, manager, result['revision'], actor))
            self.db.execute(
                'INSERT INTO organization_task_manager_policy_commands '
                '(organization,actor,key,digest,result) VALUES(?,?,?,?,?)',
                (organization, actor, key, digest, json.dumps(result, separators=(',', ':'))))
            self.db.execute('COMMIT')
            return result
        except Exception:
            if self.db.in_transaction:
                self.db.execute('ROLLBACK')
            raise

    @locked
    def acquire(self, organization, agent, profile, manager, expected_revision, operation_key):
        organization, agent = canonical_uuid(organization), canonical_uuid(agent)
        profile, operation_key = checked_profile(profile), canonical_uuid(operation_key)
        if (manager not in MANAGERS or type(expected_revision) is not int or
                not 0 <= expected_revision < _MAX_REVISION):
            raise BrokerError('invalid_change', 400)
        digest = hashlib.sha256(json.dumps(
            [manager, expected_revision], separators=(',', ':')).encode()).hexdigest()
        self.db.execute('BEGIN IMMEDIATE')
        try:
            previous = self.db.execute(
                'SELECT * FROM organization_task_manager_leases '
                'WHERE organization=? AND agent=? AND profile=? AND operation_key=?',
                (organization, agent, profile, operation_key)).fetchone()
            if previous:
                if previous['digest'] != digest:
                    raise BrokerError('idempotency_conflict', 409)
                result = self._lease(previous)
                self.db.execute('COMMIT')
                return result
            current = self.db.execute(
                'SELECT manager,revision FROM organization_task_manager_policies WHERE organization=?',
                (organization,)).fetchone()
            if self._snapshot(current) != {'manager': manager, 'revision': expected_revision}:
                raise BrokerError('task_manager_policy_changed', 409)
            lease_id = str(uuid4())
            self.db.execute(
                'INSERT INTO organization_task_manager_leases '
                '(id,organization,agent,profile,operation_key,digest,manager,revision,state) '
                "VALUES(?,?,?,?,?,?,?,?, 'pending')",
                (lease_id, organization, agent, profile, operation_key, digest,
                 manager, expected_revision))
            row = self.db.execute(
                'SELECT * FROM organization_task_manager_leases WHERE id=?', (lease_id,)).fetchone()
            result = self._lease(row)
            self.db.execute('COMMIT')
            return result
        except Exception:
            if self.db.in_transaction:
                self.db.execute('ROLLBACK')
            raise

    @locked
    def finish(self, organization, agent, profile, lease_id, outcome):
        organization, agent = canonical_uuid(organization), canonical_uuid(agent)
        profile, lease_id = checked_profile(profile), canonical_uuid(lease_id)
        if outcome not in ('completed', 'aborted'):
            raise BrokerError('invalid_change', 400)
        self.db.execute('BEGIN IMMEDIATE')
        try:
            row = self.db.execute(
                'SELECT * FROM organization_task_manager_leases '
                'WHERE id=? AND organization=? AND agent=? AND profile=?',
                (lease_id, organization, agent, profile)).fetchone()
            if row is None:
                raise BrokerError('not_found', 404)
            if row['state'] == 'pending':
                self.db.execute('UPDATE organization_task_manager_leases SET state=? WHERE id=?',
                                (outcome, lease_id))
                row = self.db.execute(
                    'SELECT * FROM organization_task_manager_leases WHERE id=?', (lease_id,)).fetchone()
            elif row['state'] != outcome:
                raise BrokerError('task_manager_lease_outcome_conflict', 409)
            result = self._lease(row)
            self.db.execute('COMMIT')
            return result
        except Exception:
            if self.db.in_transaction:
                self.db.execute('ROLLBACK')
            raise

    @staticmethod
    def _lease(row):
        return {
            'organization_id': row['organization'], 'agent_id': row['agent'],
            'profile_id': row['profile'], 'manager': row['manager'],
            'revision': row['revision'], 'lease_id': row['id'], 'state': row['state'],
        }

    @locked
    def close(self):
        self.db.close()


class TaskManagerRuntimeBroker:
    """Read/lease-only API for one separately mounted runtime socket."""

    def __init__(self, authority, organization_id, agent_id, profiles=('default',), directory_revision=None):
        self.authority = authority
        self.organization_id = canonical_uuid(organization_id)
        self.agent_id = canonical_uuid(agent_id)
        self.directory_revision = canonical_uuid(directory_revision) if directory_revision is not None else None
        if (not isinstance(profiles, (list, tuple, set, frozenset)) or
                not 1 <= len(profiles) <= 32 or 'default' not in profiles or
                len(set(profiles)) != len(profiles)):
            raise ValueError('Invalid runtime policy profiles')
        self.profiles = frozenset(checked_profile(profile) for profile in profiles)

    def request(self, operation, organization_id, agent_id, profile_id='default', **kwargs):
        if (organization_id, agent_id) != (self.organization_id, self.agent_id):
            raise BrokerError('not_found', 404)
        profile_id = checked_profile(profile_id)
        if profile_id not in self.profiles:
            raise BrokerError('not_found', 404)
        if operation == POLICY_GET and not kwargs:
            return dict(self.authority.get(self.organization_id),
                        organization_id=self.organization_id, agent_id=self.agent_id,
                        profile_id=profile_id,
                        runtime_ready=self.authority.runtime_ready(self.organization_id))
        if operation == RUNTIME_REGISTER and set(kwargs) == {'directory_revision', 'runtime_instance'}:
            if self.directory_revision is None or kwargs['directory_revision'] != self.directory_revision:
                raise BrokerError('task_manager_runtime_unavailable', 503)
            return self.authority.register_runtime(
                self.organization_id, self.agent_id, self.directory_revision,
                kwargs['runtime_instance'])
        if operation == LEASE_ACQUIRE and set(kwargs) == {
                'manager', 'expected_revision', 'operation_key'}:
            return self.authority.acquire(
                self.organization_id, self.agent_id, profile_id, kwargs['manager'],
                kwargs['expected_revision'], kwargs['operation_key'])
        if operation == LEASE_FINISH and set(kwargs) == {'lease_id', 'outcome'}:
            return self.authority.finish(
                self.organization_id, self.agent_id, profile_id,
                kwargs['lease_id'], kwargs['outcome'])
        raise BrokerError('invalid_change', 400)


class TaskManagerPolicyClient:
    """Office adapter for an identity-fixed runtime policy socket.

    An exception leaves the lease pending: the client cannot prove that a
    failed process made no durable write. Successful exit records completion.
    """

    def __init__(self, transport):
        if not hasattr(transport, 'request'):
            raise ValueError('Invalid task-manager policy transport')
        self.transport = transport

    def get(self, organization_id, agent_id, profile_id='default'):
        result = self.transport.request(
            POLICY_GET, organization_id, agent_id, profile_id=profile_id)
        if (not isinstance(result, dict) or
                result.get('organization_id') != organization_id or
                result.get('agent_id') != agent_id or
                result.get('profile_id') != profile_id or
                result.get('manager') not in MANAGERS or
                type(result.get('revision')) is not int or result['revision'] < 0 or
                result.get('runtime_ready') is not True):
            raise BrokerError('task_manager_policy_unavailable', 503)
        return result

    @contextmanager
    def lease(self, organization_id, agent_id, profile_id, manager,
              expected_revision, operation_key):
        result = self.transport.request(
            LEASE_ACQUIRE, organization_id, agent_id, profile_id=profile_id,
            manager=manager, expected_revision=expected_revision,
            operation_key=operation_key)
        if (not isinstance(result, dict) or result.get('state') != 'pending' or
                result.get('organization_id') != organization_id or
                result.get('agent_id') != agent_id or
                result.get('profile_id') != profile_id or
                result.get('manager') != manager or
                result.get('revision') != expected_revision):
            raise BrokerError('task_manager_policy_unavailable', 503)
        try:
            yield result
        except BaseException:
            raise
        finished = self.transport.request(
            LEASE_FINISH, organization_id, agent_id, profile_id=profile_id,
            lease_id=result['lease_id'], outcome='completed')
        if not isinstance(finished, dict) or finished.get('state') != 'completed':
            raise BrokerError('task_manager_policy_unavailable', 503)
