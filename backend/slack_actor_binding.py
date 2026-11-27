"""Private, offline boundary for binding a Doers actor to a Slack OIDC subject.

This store does not implement OAuth and never opens a network connection. A live
``proof_verifier`` must exchange the authorization response and validate the Slack
OpenID Connect signature and claims. Authorization codes and tokens are passed to
that adapter in memory and are never returned or persisted here.
"""
from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time
from uuid import UUID

from backend.integration_configuration_service import private_database
from backend.operations import BrokerError


SLACK_ISSUER = 'https://slack.com'
SLACK_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z')
PROFILE_ID = re.compile(r'[a-z0-9][a-z0-9_-]{0,63}\Z')
MAX_PENDING_BINDINGS = 8
MAX_ACTIVE_BINDINGS = 8
MAX_AUTHORIZATION_RESPONSE_BYTES = 16 * 1024
MAX_STATE_BYTES = 256
DEFAULT_STATE_TTL = 600


def _uuid(value):
    try:
        canonical = str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        return None
    return canonical if canonical == value else None


def _digest(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def _bounded_response(value):
    if isinstance(value, str):
        return len(value.encode('utf-8')) <= MAX_AUTHORIZATION_RESPONSE_BYTES
    if isinstance(value, bytes):
        return len(value) <= MAX_AUTHORIZATION_RESPONSE_BYTES
    if isinstance(value, dict):
        try:
            raw = json.dumps(value, separators=(',', ':'), ensure_ascii=False).encode('utf-8')
        except (TypeError, ValueError):
            return False
        return len(raw) <= MAX_AUTHORIZATION_RESPONSE_BYTES
    return False


class SlackActorBindingStore:
    """Persist explicit, revocable Slack OIDC bindings for authenticated actors.

    ``membership.current_actor`` is an independent, current Doers authority. It
    must return the exact organization, agent, actor and profile plus ``active``.
    ``teams.current_team`` is the private executor-team authority; a ``team_id``
    supplied by an HTTP body is never sufficient. ``proof_verifier.verify`` is
    the only OAuth/OIDC adapter. It must exchange any
    code without exposing credentials and validate signature, issuer, audience and
    expiry before returning the bounded normalized claim set checked below.
    """

    def __init__(self, database, membership, teams, proof_verifier, audience, *,
                 issuer=SLACK_ISSUER, state_ttl=DEFAULT_STATE_TTL, clock=None):
        if (not callable(getattr(membership, 'current_actor', None))
                or not callable(getattr(teams, 'current_team', None))
                or not callable(getattr(proof_verifier, 'verify', None))
                or not isinstance(audience, str) or not 1 <= len(audience) <= 256
                or issuer != SLACK_ISSUER or type(state_ttl) is not int
                or not 60 <= state_ttl <= DEFAULT_STATE_TTL
                or clock is not None and not callable(clock)):
            raise ValueError('Invalid Slack actor binding store')
        self.membership = membership
        self.teams = teams
        self.proof_verifier = proof_verifier
        self.audience = audience
        self.issuer = issuer
        self.state_ttl = state_ttl
        self.clock = clock or time.time
        self.lock = threading.RLock()
        path = private_database(Path(database))
        self.db = sqlite3.connect(path, isolation_level=None, timeout=1,
                                  check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute('PRAGMA journal_mode=WAL')
        self.db.execute('PRAGMA foreign_keys=ON')
        self.db.executescript('''
          CREATE TABLE IF NOT EXISTS slack_actor_binding_challenges (
            state_digest TEXT PRIMARY KEY,
            nonce_digest TEXT NOT NULL,
            organization TEXT NOT NULL,
            agent TEXT NOT NULL,
            profile TEXT NOT NULL,
            actor TEXT NOT NULL,
            team TEXT NOT NULL,
            generation INTEGER NOT NULL,
            consented_at INTEGER NOT NULL,
            expires_at INTEGER NOT NULL,
            consumed_at INTEGER);
          CREATE INDEX IF NOT EXISTS slack_actor_binding_challenge_actor
            ON slack_actor_binding_challenges
              (organization,agent,profile,actor,expires_at);
          CREATE TABLE IF NOT EXISTS slack_actor_binding_epochs (
            organization TEXT NOT NULL,
            agent TEXT NOT NULL,
            profile TEXT NOT NULL,
            actor TEXT NOT NULL,
            team TEXT NOT NULL,
            generation INTEGER NOT NULL,
            PRIMARY KEY(organization,agent,profile,actor,team));
          CREATE TABLE IF NOT EXISTS slack_actor_bindings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            organization TEXT NOT NULL,
            agent TEXT NOT NULL,
            profile TEXT NOT NULL,
            actor TEXT NOT NULL,
            team TEXT NOT NULL,
            slack_user TEXT NOT NULL,
            consented_at INTEGER NOT NULL,
            proofed_at INTEGER NOT NULL,
            revoked_at INTEGER);
          CREATE UNIQUE INDEX IF NOT EXISTS slack_actor_binding_active_actor_team
            ON slack_actor_bindings (organization,agent,profile,actor,team)
            WHERE revoked_at IS NULL;
          CREATE UNIQUE INDEX IF NOT EXISTS slack_actor_binding_active_subject
            ON slack_actor_bindings (organization,agent,profile,team,slack_user)
            WHERE revoked_at IS NULL;
        ''')

    def close(self):
        self.db.close()

    @contextmanager
    def _transaction(self):
        with self.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                yield
            except Exception:
                self.db.execute('ROLLBACK')
                raise
            else:
                self.db.execute('COMMIT')

    @staticmethod
    def _scope(organization_id, agent_id, actor_id, profile_id, team_id):
        if (_uuid(organization_id) is None or _uuid(agent_id) is None
                or _uuid(actor_id) is None or not isinstance(profile_id, str)
                or PROFILE_ID.fullmatch(profile_id) is None
                or not isinstance(team_id, str)
                or SLACK_ID.fullmatch(team_id) is None):
            raise BrokerError('not_found', 404)
        return organization_id, agent_id, profile_id, actor_id, team_id

    def _require_self(self, organization_id, agent_id, actor_id, profile_id,
                      authenticated_actor_id):
        if actor_id != authenticated_actor_id or _uuid(authenticated_actor_id) is None:
            raise BrokerError('not_found', 404)
        expected = {
            'organization_id': organization_id,
            'agent_id': agent_id,
            'actor_id': actor_id,
            'profile_id': profile_id,
            'active': True,
        }
        try:
            actual = self.membership.current_actor(
                organization_id=organization_id, agent_id=agent_id,
                actor_id=actor_id, profile_id=profile_id)
        except Exception:
            raise BrokerError('integration_authorization_required', 409) from None
        if actual != expected:
            raise BrokerError('integration_authorization_required', 409)

    def _require_team(self, organization_id, agent_id, profile_id, team_id, *,
                      require_active=True):
        expected = {
            'organization_id': organization_id,
            'agent_id': agent_id,
            'profile_id': profile_id,
            'team_id': team_id,
        }
        try:
            actual = self.teams.current_team(
                organization_id=organization_id, agent_id=agent_id,
                profile_id=profile_id, team_id=team_id)
        except Exception:
            raise BrokerError('integration_authorization_required', 409) from None
        if (not isinstance(actual, dict) or set(actual) != {*expected, 'active'}
                or any(actual[key] != value for key, value in expected.items())
                or type(actual['active']) is not bool
                or require_active and actual['active'] is not True):
            raise BrokerError('integration_authorization_required', 409)

    def begin_binding(self, *, organization_id, agent_id, actor_id, profile_id,
                      team_id, authenticated_actor_id, consent):
        scope = self._scope(organization_id, agent_id, actor_id, profile_id, team_id)
        if consent is not True:
            raise BrokerError('invalid_change', 400)
        self._require_self(organization_id, agent_id, actor_id, profile_id,
                           authenticated_actor_id)
        self._require_team(organization_id, agent_id, profile_id, team_id)
        now = int(self.clock())
        state = secrets.token_urlsafe(32)
        nonce = secrets.token_urlsafe(32)
        with self._transaction():
            self.db.execute(
                'DELETE FROM slack_actor_binding_challenges '
                'WHERE expires_at<=? OR consumed_at IS NOT NULL', (now,))
            pending = self.db.execute('''
                SELECT COUNT(*) FROM slack_actor_binding_challenges
                WHERE organization=? AND agent=? AND profile=? AND actor=?
                  AND expires_at>? AND consumed_at IS NULL''',
                (*scope[:4], now)).fetchone()[0]
            if pending >= MAX_PENDING_BINDINGS:
                raise BrokerError('integration_authorization_required', 429)
            self.db.execute('''
                INSERT OR IGNORE INTO slack_actor_binding_epochs
                  (organization,agent,profile,actor,team,generation)
                VALUES(?,?,?,?,?,0)''', scope)
            generation = self.db.execute('''
                SELECT generation FROM slack_actor_binding_epochs
                WHERE organization=? AND agent=? AND profile=? AND actor=?
                  AND team=?''', scope).fetchone()['generation']
            self.db.execute('''
                INSERT INTO slack_actor_binding_challenges
                  (state_digest,nonce_digest,organization,agent,profile,actor,team,
                   generation,consented_at,expires_at,consumed_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,NULL)''',
                (_digest(state), _digest(nonce), *scope, generation,
                 now, now + self.state_ttl))
        return {'state': state, 'nonce': nonce, 'team_id': team_id,
                'expires_at': now + self.state_ttl}

    def _consume_challenge(self, scope, state, now):
        if (not isinstance(state, str)
                or not 32 <= len(state.encode('utf-8')) <= MAX_STATE_BYTES):
            raise BrokerError('integration_authorization_required', 409)
        with self._transaction():
            row = self.db.execute('''
                SELECT * FROM slack_actor_binding_challenges
                WHERE state_digest=? AND organization=? AND agent=? AND profile=?
                  AND actor=? AND team=?''', (_digest(state), *scope)).fetchone()
            if row is None or row['consumed_at'] is not None or row['expires_at'] <= now:
                raise BrokerError('integration_authorization_required', 409)
            changed = self.db.execute('''
                UPDATE slack_actor_binding_challenges SET consumed_at=?
                WHERE state_digest=? AND consumed_at IS NULL''',
                (now, row['state_digest'])).rowcount
            if changed != 1:
                raise BrokerError('integration_authorization_required', 409)
        return row

    def complete_binding(self, *, organization_id, agent_id, actor_id, profile_id,
                         team_id, authenticated_actor_id, consent, state,
                         authorization_response):
        scope = self._scope(organization_id, agent_id, actor_id, profile_id, team_id)
        if consent is not True or not _bounded_response(authorization_response):
            raise BrokerError('invalid_change', 400)
        self._require_self(organization_id, agent_id, actor_id, profile_id,
                           authenticated_actor_id)
        self._require_team(organization_id, agent_id, profile_id, team_id)
        now = int(self.clock())
        challenge = self._consume_challenge(scope, state, now)
        try:
            proof = self.proof_verifier.verify(
                authorization_response, issuer=self.issuer, audience=self.audience)
        except Exception:
            raise BrokerError('integration_authorization_required', 409) from None
        now = int(self.clock())
        required = {'verified', 'signature_valid', 'issuer', 'audience', 'nonce',
                    'expires_at', 'team_id', 'subject', 'user_id'}
        if (not isinstance(proof, dict) or set(proof) != required
                or proof['verified'] is not True or proof['signature_valid'] is not True
                or proof['issuer'] != self.issuer or proof['audience'] != self.audience
                or challenge['expires_at'] <= now
                or type(proof['expires_at']) is not int or proof['expires_at'] <= now
                or not isinstance(proof['nonce'], str)
                or len(proof['nonce'].encode('utf-8')) > MAX_STATE_BYTES
                or not secrets.compare_digest(_digest(proof['nonce']),
                                               challenge['nonce_digest'])
                or proof['team_id'] != team_id
                or proof['subject'] != proof['user_id']
                or not isinstance(proof['user_id'], str)
                or SLACK_ID.fullmatch(proof['user_id']) is None):
            raise BrokerError('integration_authorization_required', 409)
        # OAuth verification can take long enough for either authority to be
        # revoked. Recheck both immediately before the local durable write.
        self._require_self(organization_id, agent_id, actor_id, profile_id,
                           authenticated_actor_id)
        self._require_team(organization_id, agent_id, profile_id, team_id)
        with self._transaction():
            generation = self.db.execute('''
                SELECT generation FROM slack_actor_binding_epochs
                WHERE organization=? AND agent=? AND profile=? AND actor=?
                  AND team=?''', scope).fetchone()
            if generation is None or generation['generation'] != challenge['generation']:
                raise BrokerError('integration_authorization_required', 409)
            active = self.db.execute('''
                SELECT actor FROM slack_actor_bindings
                WHERE organization=? AND agent=? AND profile=? AND team=?
                  AND slack_user=? AND revoked_at IS NULL''',
                (organization_id, agent_id, profile_id, team_id,
                 proof['user_id'])).fetchone()
            if active is not None and active['actor'] != actor_id:
                raise BrokerError('integration_authorization_required', 409)
            current = self.db.execute('''
                SELECT id,slack_user FROM slack_actor_bindings
                WHERE organization=? AND agent=? AND profile=? AND actor=?
                  AND team=? AND revoked_at IS NULL''', scope).fetchone()
            if current is not None:
                if current['slack_user'] != proof['user_id']:
                    raise BrokerError('integration_authorization_required', 409)
            else:
                count = self.db.execute('''
                    SELECT COUNT(*) FROM slack_actor_bindings
                    WHERE organization=? AND agent=? AND profile=? AND actor=?
                      AND revoked_at IS NULL''', scope[:4]).fetchone()[0]
                if count >= MAX_ACTIVE_BINDINGS:
                    raise BrokerError('integration_authorization_required', 429)
                self.db.execute('''
                    INSERT INTO slack_actor_bindings
                      (organization,agent,profile,actor,team,slack_user,
                       consented_at,proofed_at,revoked_at)
                    VALUES(?,?,?,?,?,?,?,?,NULL)''',
                    (*scope, proof['user_id'], challenge['consented_at'], now))
        return {'bound': True, 'team_id': team_id,
                'slack_user_id': proof['user_id']}

    def revoke_binding(self, *, organization_id, agent_id, actor_id, profile_id,
                       team_id, authenticated_actor_id):
        scope = self._scope(organization_id, agent_id, actor_id, profile_id, team_id)
        self._require_self(organization_id, agent_id, actor_id, profile_id,
                           authenticated_actor_id)
        self._require_team(organization_id, agent_id, profile_id, team_id,
                           require_active=False)
        now = int(self.clock())
        with self._transaction():
            epoch = self.db.execute('''
                SELECT generation FROM slack_actor_binding_epochs
                WHERE organization=? AND agent=? AND profile=? AND actor=?
                  AND team=?''', scope).fetchone()
            if epoch is None:
                raise BrokerError('not_found', 404)
            self.db.execute('''
                UPDATE slack_actor_bindings SET revoked_at=?
                WHERE organization=? AND agent=? AND profile=? AND actor=?
                  AND team=? AND revoked_at IS NULL''', (now, *scope))
            self.db.execute('''
                UPDATE slack_actor_binding_epochs SET generation=generation+1
                WHERE organization=? AND agent=? AND profile=? AND actor=?
                  AND team=?''', scope)
            self.db.execute('''
                UPDATE slack_actor_binding_challenges SET consumed_at=?
                WHERE organization=? AND agent=? AND profile=? AND actor=?
                  AND team=? AND consumed_at IS NULL''', (now, *scope))
        return {'revoked': True, 'team_id': team_id}

    def binding_status(self, *, organization_id, agent_id, actor_id, profile_id,
                       team_id, authenticated_actor_id):
        scope = self._scope(organization_id, agent_id, actor_id, profile_id, team_id)
        self._require_self(organization_id, agent_id, actor_id, profile_id,
                           authenticated_actor_id)
        self._require_team(organization_id, agent_id, profile_id, team_id)
        now = int(self.clock())
        with self.lock:
            bound = self.db.execute('''
                SELECT 1 FROM slack_actor_bindings
                WHERE organization=? AND agent=? AND profile=? AND actor=?
                  AND team=? AND revoked_at IS NULL''', scope).fetchone() is not None
            pending = self.db.execute('''
                SELECT 1 FROM slack_actor_binding_challenges
                WHERE organization=? AND agent=? AND profile=? AND actor=?
                  AND team=? AND expires_at>? AND consumed_at IS NULL''',
                (*scope, now)).fetchone() is not None
        return {'bound': bound, 'pending': pending}

    def current_actor(self, *, organization_id, agent_id, actor_id, profile_id,
                      team_id, slack_user_id):
        try:
            scope = self._scope(
                organization_id, agent_id, actor_id, profile_id, team_id)
            if (not isinstance(slack_user_id, str)
                    or SLACK_ID.fullmatch(slack_user_id) is None):
                return None
            self._require_self(organization_id, agent_id, actor_id, profile_id,
                               actor_id)
            self._require_team(organization_id, agent_id, profile_id, team_id)
            with self.lock:
                row = self.db.execute('''
                    SELECT 1 FROM slack_actor_bindings
                    WHERE organization=? AND agent=? AND profile=? AND actor=?
                      AND team=? AND slack_user=? AND revoked_at IS NULL''',
                    (*scope, slack_user_id)).fetchone()
            if row is None:
                return None
            return {
                'organization_id': organization_id,
                'agent_id': agent_id,
                'actor_id': actor_id,
                'profile_id': profile_id,
                'team_id': team_id,
                'slack_user_id': slack_user_id,
                'active': True,
            }
        except Exception:
            return None
