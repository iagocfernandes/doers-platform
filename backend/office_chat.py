"""Private SQLite authority for the native Communication partition.

This module deliberately exposes only reads through :meth:`OfficeChat.request`.
The seed, event and delivery-lease methods are service/test harness APIs; public
chat mutations are introduced by wave 03B.
"""

from __future__ import annotations

import json
import os
import secrets
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from uuid import UUID

from backend.communication_protocol import READ_ARGUMENTS
from backend.operations import MAX_MESSAGE
from backend.platform import failure


_ROLES = frozenset({'owner', 'operator', 'viewer'})
_KINDS = frozenset({'human', 'hermes'})
_MESSAGE_PAGE_BYTES = MAX_MESSAGE // 2
_CONTEXT_FEED_LIMIT = 20


def _now():
    return datetime.now(timezone.utc).isoformat(timespec='microseconds')


def _uuid(value):
    try:
        parsed = str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        raise failure(422, 'invalid_request', 'A identidade informada não é válida.') from None
    if parsed != value:
        raise failure(422, 'invalid_request', 'A identidade informada não é válida.')
    return parsed


def _identifier(value, field='identificador'):
    if (not isinstance(value, str) or not value or len(value) > 128 or value.strip() != value or
            any(ord(char) < 33 for char in value)):
        raise failure(422, 'invalid_request', f'O {field} informado não é válido.')
    return value


def _actor_shape(actor):
    """Return the exact, canonical actor tuple. Extra keys are rejected."""
    if not isinstance(actor, dict) or actor.get('kind') not in _KINDS or actor.get('role') not in _ROLES:
        raise failure(422, 'invalid_request', 'A identidade do ator não é válida.')
    if actor['kind'] == 'human':
        if set(actor) != {'kind', 'id', 'role'}:
            raise failure(422, 'invalid_request', 'A identidade do ator não é válida.')
        return ('human', _uuid(actor['id']), '', '', actor['role'])
    if set(actor) != {'kind', 'binding_id', 'profile_id', 'role'}:
        raise failure(422, 'invalid_request', 'A identidade do ator não é válida.')
    return ('hermes', '', _uuid(actor['binding_id']), _identifier(actor['profile_id'], 'perfil'), actor['role'])


class OfficeChat:
    """Single-partition Communication store and authorization barrier."""

    protocol = 1

    def __init__(self, database_path, organization_id, partition_id, *, poll_wait=8):
        self.database_path = str(Path(database_path).resolve())
        self.organization_id = _uuid(organization_id)
        self.partition_id = _identifier(partition_id, 'ID da partição')
        if not isinstance(poll_wait, (int, float)) or isinstance(poll_wait, bool) or poll_wait < 0 or poll_wait > 30:
            raise ValueError('poll_wait must be a number between 0 and 30 seconds')
        self.poll_wait = float(poll_wait)
        self._lock = threading.RLock()
        Path(self.database_path).parent.mkdir(parents=True, exist_ok=True)
        existed = Path(self.database_path).exists()
        self._initialize()
        if not existed:
            os.chmod(self.database_path, 0o600)

    def _connect(self):
        db = sqlite3.connect(self.database_path, timeout=5, isolation_level=None)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        db.execute('PRAGMA busy_timeout=5000')
        return db

    @contextmanager
    def _transaction(self, *, write=False):
        db = self._connect()
        try:
            db.execute('BEGIN IMMEDIATE' if write else 'BEGIN')
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def _initialize(self):
        with self._lock, self._connect() as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.executescript('''
                CREATE TABLE IF NOT EXISTS chat_control (
                    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                    organization_id TEXT NOT NULL,
                    partition_id TEXT NOT NULL,
                    gate_generation INTEGER NOT NULL CHECK(gate_generation>=0),
                    config_generation INTEGER NOT NULL CHECK(config_generation>=0),
                    enabled INTEGER NOT NULL CHECK(enabled IN (0,1))
                );
                CREATE TABLE IF NOT EXISTS chat_principals (
                    principal_id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL CHECK(kind IN ('human','hermes')),
                    human_id TEXT NOT NULL DEFAULT '',
                    binding_id TEXT NOT NULL DEFAULT '',
                    profile_id TEXT NOT NULL DEFAULT '',
                    role TEXT NOT NULL CHECK(role IN ('owner','operator','viewer')),
                    name TEXT NOT NULL,
                    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
                    UNIQUE(kind,human_id,binding_id,profile_id)
                );
                CREATE TABLE IF NOT EXISTS chat_organization (
                    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                    name TEXT NOT NULL,
                    slug TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS chat_conversations (
                    conversation_id TEXT PRIMARY KEY,
                    kind TEXT NOT NULL,
                    name TEXT NOT NULL,
                    topic TEXT NOT NULL DEFAULT '',
                    revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>=1),
                    extra_json TEXT NOT NULL DEFAULT '{}'
                );
                CREATE TABLE IF NOT EXISTS chat_conversation_members (
                    conversation_id TEXT NOT NULL REFERENCES chat_conversations ON DELETE CASCADE,
                    principal_id TEXT NOT NULL REFERENCES chat_principals,
                    revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>=1),
                    active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
                    PRIMARY KEY(conversation_id,principal_id)
                );
                CREATE TABLE IF NOT EXISTS chat_roster_revisions (
                    conversation_id TEXT PRIMARY KEY REFERENCES chat_conversations ON DELETE CASCADE,
                    revision INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS chat_access_revisions (
                    principal_id TEXT PRIMARY KEY REFERENCES chat_principals ON DELETE CASCADE,
                    revision INTEGER NOT NULL
                );
                INSERT OR IGNORE INTO chat_roster_revisions
                    SELECT conversation_id, MAX(revision) FROM chat_conversation_members GROUP BY conversation_id;
                CREATE TRIGGER IF NOT EXISTS chat_members_insert AFTER INSERT ON chat_conversation_members BEGIN
                    INSERT INTO chat_roster_revisions VALUES(NEW.conversation_id, 1)
                        ON CONFLICT(conversation_id) DO UPDATE SET revision=revision+1;
                    INSERT INTO chat_access_revisions SELECT NEW.principal_id, 1 WHERE NEW.active=1
                        ON CONFLICT(principal_id) DO UPDATE SET revision=revision+1;
                END;
                CREATE TRIGGER IF NOT EXISTS chat_members_update AFTER UPDATE OF active,revision ON chat_conversation_members
                WHEN OLD.active<>NEW.active OR OLD.revision<>NEW.revision BEGIN
                    INSERT INTO chat_roster_revisions VALUES(NEW.conversation_id, 1)
                        ON CONFLICT(conversation_id) DO UPDATE SET revision=revision+1;
                    INSERT INTO chat_access_revisions SELECT NEW.principal_id, 1 WHERE OLD.active<>NEW.active
                        ON CONFLICT(principal_id) DO UPDATE SET revision=revision+1;
                END;
                CREATE TRIGGER IF NOT EXISTS chat_members_delete AFTER DELETE ON chat_conversation_members BEGIN
                    UPDATE chat_roster_revisions SET revision=revision+1 WHERE conversation_id=OLD.conversation_id;
                    INSERT INTO chat_access_revisions SELECT OLD.principal_id, 1
                        WHERE OLD.active=1 AND EXISTS(SELECT 1 FROM chat_principals WHERE principal_id=OLD.principal_id)
                        ON CONFLICT(principal_id) DO UPDATE SET revision=revision+1;
                END;
                CREATE TRIGGER IF NOT EXISTS chat_roster_principal_update
                AFTER UPDATE OF name,kind,binding_id,profile_id,active ON chat_principals
                WHEN OLD.name<>NEW.name OR OLD.kind<>NEW.kind OR OLD.binding_id<>NEW.binding_id
                    OR OLD.profile_id<>NEW.profile_id OR OLD.active<>NEW.active BEGIN
                    UPDATE chat_roster_revisions SET revision=revision+1 WHERE conversation_id IN
                        (SELECT conversation_id FROM chat_conversation_members WHERE principal_id=NEW.principal_id AND active=1);
                    INSERT INTO chat_access_revisions SELECT NEW.principal_id, 1
                        WHERE OLD.kind<>NEW.kind OR OLD.binding_id<>NEW.binding_id OR OLD.profile_id<>NEW.profile_id
                           OR OLD.active<>NEW.active
                        ON CONFLICT(principal_id) DO UPDATE SET revision=revision+1;
                END;
                CREATE TABLE IF NOT EXISTS chat_messages (
                    message_id TEXT PRIMARY KEY,
                    conversation_id TEXT NOT NULL REFERENCES chat_conversations ON DELETE CASCADE,
                    author_principal_id TEXT NOT NULL REFERENCES chat_principals,
                    thread_root_id TEXT REFERENCES chat_messages,
                    sequence INTEGER NOT NULL,
                    text TEXT NOT NULL,
                    revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>=1),
                    extra_json TEXT NOT NULL DEFAULT '{}',
                    UNIQUE(conversation_id,sequence)
                );
                CREATE INDEX IF NOT EXISTS chat_messages_order
                    ON chat_messages(conversation_id,thread_root_id,sequence,message_id);
                CREATE TABLE IF NOT EXISTS chat_event_outbox (
                    event_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    public_id TEXT NOT NULL UNIQUE,
                    kind TEXT NOT NULL,
                    entity_id TEXT NOT NULL,
                    revision INTEGER NOT NULL CHECK(revision>=0),
                    conversation_id TEXT,
                    visible_principal_id TEXT REFERENCES chat_principals,
                    payload_json TEXT NOT NULL DEFAULT '{}',
                    committed_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS chat_cursors (
                    token TEXT PRIMARY KEY,
                    principal_id TEXT NOT NULL REFERENCES chat_principals,
                    gate_generation INTEGER NOT NULL,
                    operation TEXT NOT NULL,
                    filters_json TEXT NOT NULL,
                    position INTEGER NOT NULL,
                    expires_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS chat_poll_waiters (
                    waiter_id TEXT PRIMARY KEY,
                    principal_id TEXT NOT NULL,
                    gate_generation INTEGER NOT NULL,
                    admitted_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS chat_delivery_leases (
                    token TEXT PRIMARY KEY,
                    principal_id TEXT NOT NULL REFERENCES chat_principals,
                    gate_generation INTEGER NOT NULL,
                    source_id TEXT NOT NULL,
                    target_id TEXT NOT NULL,
                    state TEXT NOT NULL CHECK(state IN ('active','committed','revoked')),
                    admitted_at TEXT NOT NULL,
                    committed_at TEXT
                );
                CREATE TABLE IF NOT EXISTS chat_delivery_commits (
                    commit_id INTEGER PRIMARY KEY AUTOINCREMENT,
                    lease_token TEXT NOT NULL UNIQUE,
                    payload_json TEXT NOT NULL,
                    committed_at TEXT NOT NULL
                );
            ''')
            db.execute('INSERT OR IGNORE INTO chat_control VALUES(1,?,?,0,0,0)',
                       (self.organization_id, self.partition_id))
            db.execute("INSERT OR IGNORE INTO chat_organization VALUES(1,'Comunicação','')")
            control = db.execute('SELECT * FROM chat_control WHERE singleton=1').fetchone()
            if (control['organization_id'], control['partition_id']) != (self.organization_id, self.partition_id):
                raise failure(503, 'partition_mismatch', 'A partição de Comunicação não corresponde à rota configurada.')

    def _control(self, db):
        row = db.execute('SELECT * FROM chat_control WHERE singleton=1').fetchone()
        if row is None or (row['organization_id'], row['partition_id']) != (self.organization_id, self.partition_id):
            raise failure(503, 'partition_mismatch', 'A partição de Comunicação não corresponde à rota configurada.')
        return row

    def _info(self, control):
        return {'protocol': self.protocol, 'organization_id': self.organization_id, 'partition_id': self.partition_id,
                'gate_generation': control['gate_generation'], 'config_generation': control['config_generation'],
                'enabled': bool(control['enabled'])}

    def service_info(self):
        with self._transaction() as db:
            return self._info(self._control(db))

    def close(self):
        """Compatibility hook; connections are scoped to individual calls."""
        return None

    def configure(self, config_generation, enabled):
        if not isinstance(config_generation, int) or isinstance(config_generation, bool) or config_generation < 1:
            raise failure(422, 'invalid_request', 'A geração de configuração não é válida.')
        if not isinstance(enabled, bool):
            raise failure(422, 'invalid_request', 'O estado do gate não é válido.')
        with self._lock, self._transaction(write=True) as db:
            current = self._control(db)
            if config_generation < current['config_generation']:
                raise failure(409, 'resync_required', 'A configuração é anterior à geração já aplicada.')
            if config_generation == current['config_generation']:
                if bool(current['enabled']) != enabled:
                    raise failure(409, 'resync_required', 'A mesma geração descreve outro estado do gate.')
                return self._info(current)
            generation = current['gate_generation'] + 1
            db.execute('UPDATE chat_control SET gate_generation=?,config_generation=?,enabled=? WHERE singleton=1',
                       (generation, config_generation, int(enabled)))
            db.execute("UPDATE chat_delivery_leases SET state='revoked' WHERE state='active'")
            db.execute('DELETE FROM chat_cursors WHERE gate_generation<>?', (generation,))
            return self._info(self._control(db))

    def _principal(self, db, actor):
        kind, human_id, binding_id, profile_id, _role = _actor_shape(actor)
        row = db.execute('''SELECT * FROM chat_principals
                            WHERE kind=? AND human_id=? AND binding_id=? AND profile_id=? AND active=1''',
                         (kind, human_id, binding_id, profile_id)).fetchone()
        if row is None:
            raise failure(404, 'not_found', 'Recurso não disponível para esta conta.')
        return row

    def _authorize(self, db, actor, gate_generation):
        if not isinstance(gate_generation, int) or isinstance(gate_generation, bool):
            raise failure(422, 'invalid_request', 'A geração de autorização não é válida.')
        control = self._control(db)
        if not control['enabled']:
            raise failure(404, 'module_disabled', 'Comunicação não está disponível para este espaço.')
        if gate_generation != control['gate_generation']:
            raise failure(409, 'resync_required', 'A autorização mudou. Atualize a Comunicação.')
        return control, self._principal(db, actor)

    # Internal fixture/service setup API. None of these methods is reachable via request().
    def seed_organization(self, *, name, slug=''):
        if (not isinstance(name, str) or not name.strip() or len(name) > 160 or not isinstance(slug, str) or
                len(slug) > 128):
            raise failure(422, 'invalid_seed', 'A organização de teste não é válida.')
        with self._lock, self._transaction(write=True) as db:
            db.execute('UPDATE chat_organization SET name=?,slug=? WHERE singleton=1', (name.strip(), slug))

    def seed_principal(self, actor, *, principal_id, name):
        identity = _actor_shape(actor)
        principal_id = _identifier(principal_id, 'principal')
        if not isinstance(name, str) or not name.strip() or len(name) > 160:
            raise failure(422, 'invalid_seed', 'O nome do principal não é válido.')
        with self._lock, self._transaction(write=True) as db:
            db.execute('''INSERT INTO chat_principals
                          (principal_id,kind,human_id,binding_id,profile_id,role,name,active)
                          VALUES(?,?,?,?,?,?,?,1)
                          ON CONFLICT(principal_id) DO UPDATE SET kind=excluded.kind,human_id=excluded.human_id,
                          binding_id=excluded.binding_id,profile_id=excluded.profile_id,role=excluded.role,
                          name=excluded.name,active=1''', (principal_id, *identity[:-1], identity[-1], name.strip()))
        return principal_id

    def seed_conversation(self, data, *, members):
        if not isinstance(data, dict) or not isinstance(members, (list, tuple)) or not members:
            raise failure(422, 'invalid_seed', 'A conversa de teste não é válida.')
        conversation_id = _identifier(data.get('id'), 'conversa')
        kind = data.get('kind')
        name = data.get('name')
        revision = data.get('revision', 1)
        if kind not in ('channel', 'public_channel', 'private_channel', 'dm', 'direct', 'group_direct'):
            raise failure(422, 'invalid_seed', 'O tipo da conversa de teste não é válido.')
        if not isinstance(name, str) or not name.strip() or not isinstance(revision, int) or revision < 1:
            raise failure(422, 'invalid_seed', 'A conversa de teste não é válida.')
        reserved = {'id', 'kind', 'name', 'topic', 'revision', 'members', 'messages'}
        extra = {key: value for key, value in data.items() if key not in reserved}
        with self._lock, self._transaction(write=True) as db:
            db.execute('''INSERT INTO chat_conversations VALUES(?,?,?,?,?,?)
                          ON CONFLICT(conversation_id) DO UPDATE SET kind=excluded.kind,name=excluded.name,
                          topic=excluded.topic,revision=excluded.revision,extra_json=excluded.extra_json''',
                       (conversation_id, kind, name.strip(), data.get('topic', ''), revision,
                        json.dumps(extra, separators=(',', ':'), sort_keys=True)))
            for principal_id in members:
                db.execute('''INSERT INTO chat_conversation_members VALUES(?,?,1,1)
                              ON CONFLICT(conversation_id,principal_id) DO UPDATE SET active=1''',
                           (conversation_id, _identifier(principal_id, 'principal')))
        return conversation_id

    def seed_message(self, data, *, conversation_id, author_principal_id, thread_root_id=None):
        if not isinstance(data, dict):
            raise failure(422, 'invalid_seed', 'A mensagem de teste não é válida.')
        message_id = _identifier(data.get('id'), 'mensagem')
        conversation_id = _identifier(conversation_id, 'conversa')
        author_principal_id = _identifier(author_principal_id, 'principal')
        if thread_root_id is not None:
            thread_root_id = _identifier(thread_root_id, 'raiz')
        text, revision = data.get('text'), data.get('revision', 1)
        if not isinstance(text, str) or not isinstance(revision, int) or revision < 1:
            raise failure(422, 'invalid_seed', 'A mensagem de teste não é válida.')
        reserved = {'id', 'text', 'revision', 'author', 'replies'}
        extra = {key: value for key, value in data.items() if key not in reserved}
        with self._lock, self._transaction(write=True) as db:
            sequence = data.get('sequence')
            if not isinstance(sequence, int) or sequence < 1:
                sequence = db.execute('SELECT COALESCE(MAX(sequence),0)+1 FROM chat_messages WHERE conversation_id=?',
                                      (conversation_id,)).fetchone()[0]
            db.execute('''INSERT INTO chat_messages VALUES(?,?,?,?,?,?,?,?)
                          ON CONFLICT(message_id) DO UPDATE SET text=excluded.text,revision=excluded.revision,
                          extra_json=excluded.extra_json''',
                       (message_id, conversation_id, author_principal_id, thread_root_id, sequence, text, revision,
                        json.dumps(extra, separators=(',', ':'), sort_keys=True)))
        return message_id

    def record_test_event(self, *, kind, entity_id, revision=1, conversation_id=None, visible_to=None, payload=None):
        kind, entity_id = _identifier(kind, 'tipo do evento'), _identifier(entity_id, 'entidade')
        if not isinstance(revision, int) or revision < 0 or payload is not None and not isinstance(payload, dict):
            raise failure(422, 'invalid_seed', 'O evento de teste não é válido.')
        with self._lock, self._transaction(write=True) as db:
            if visible_to is not None and db.execute('SELECT 1 FROM chat_principals WHERE principal_id=?',
                                                     (visible_to,)).fetchone() is None:
                raise failure(422, 'invalid_seed', 'O destinatário do evento de teste não existe.')
            cursor = db.execute('''INSERT INTO chat_event_outbox
                (public_id,kind,entity_id,revision,conversation_id,visible_principal_id,payload_json,committed_at)
                VALUES(?,?,?,?,?,?,?,?)''', (secrets.token_urlsafe(18), kind, entity_id, revision, conversation_id, visible_to,
                                          json.dumps(payload or {}, separators=(',', ':'), sort_keys=True), _now()))
            return cursor.lastrowid

    def _lease_target_exists(self, db, principal_id, source_id, target_id):
        return db.execute('''SELECT 1 FROM chat_messages source
            JOIN chat_conversation_members member ON member.conversation_id=source.conversation_id
            WHERE source.message_id=? AND source.conversation_id=?
              AND member.principal_id=? AND member.active=1''', (source_id, target_id, principal_id)).fetchone() is not None

    def acquire_delivery_lease(self, actor, gate_generation, *, source_id, target_id):
        source_id, target_id = _identifier(source_id, 'origem'), _identifier(target_id, 'destino')
        with self._lock, self._transaction(write=True) as db:
            _control, principal = self._authorize(db, actor, gate_generation)
            if not self._lease_target_exists(db, principal['principal_id'], source_id, target_id):
                raise failure(404, 'not_found', 'Recurso não disponível para esta conta.')
            token = secrets.token_urlsafe(24)
            db.execute('INSERT INTO chat_delivery_leases VALUES(?,?,?,?,?,?,?,NULL)',
                       (token, principal['principal_id'], gate_generation, source_id, target_id, 'active', _now()))
            return {'token': token, 'gate_generation': gate_generation}

    def commit_delivery_lease(self, token, *, event=None):
        if not isinstance(token, str) or event is not None and not isinstance(event, dict):
            return False
        with self._lock, self._transaction(write=True) as db:
            lease = db.execute('SELECT * FROM chat_delivery_leases WHERE token=?', (token,)).fetchone()
            control = self._control(db)
            principal = None if lease is None else db.execute(
                'SELECT active FROM chat_principals WHERE principal_id=?', (lease['principal_id'],)).fetchone()
            if (lease is None or lease['state'] != 'active' or not control['enabled'] or
                    lease['gate_generation'] != control['gate_generation'] or principal is None or not principal['active'] or
                    not self._lease_target_exists(db, lease['principal_id'], lease['source_id'], lease['target_id'])):
                if lease is not None and lease['state'] == 'active':
                    db.execute("UPDATE chat_delivery_leases SET state='revoked' WHERE token=?", (token,))
                return False
            committed_at = _now()
            db.execute("UPDATE chat_delivery_leases SET state='committed',committed_at=? WHERE token=?",
                       (committed_at, token))
            db.execute('INSERT INTO chat_delivery_commits(lease_token,payload_json,committed_at) VALUES(?,?,?)',
                       (token, json.dumps(event or {}, separators=(',', ':'), sort_keys=True), committed_at))
            return True

    def delivery_commit_count(self):
        with self._transaction() as db:
            return db.execute('SELECT COUNT(*) FROM chat_delivery_commits').fetchone()[0]

    def wait_for_poll(self, *, timeout=2):
        deadline = time.monotonic() + timeout
        while True:
            with self._transaction() as db:
                row = db.execute('SELECT waiter_id FROM chat_poll_waiters ORDER BY admitted_at LIMIT 1').fetchone()
            if row is not None:
                return row['waiter_id']
            if time.monotonic() >= deadline:
                return None
            time.sleep(0.01)

    def _cursor(self, db, principal_id, generation, operation, filters, position):
        token = secrets.token_urlsafe(24)
        filters_json = json.dumps(filters, separators=(',', ':'), sort_keys=True)
        db.execute('DELETE FROM chat_cursors WHERE expires_at<?', (time.time(),))
        db.execute('INSERT INTO chat_cursors VALUES(?,?,?,?,?,?,?)',
                   (token, principal_id, generation, operation, filters_json, position, time.time() + 86400))
        return token

    def _cursor_position(self, db, token, principal_id, generation, operation, filters):
        if token is None:
            return None
        if not isinstance(token, str) or len(token) > 256:
            raise failure(409, 'resync_required', 'O cursor não pertence a esta leitura.')
        row = db.execute('SELECT * FROM chat_cursors WHERE token=?', (token,)).fetchone()
        expected = json.dumps(filters, separators=(',', ':'), sort_keys=True)
        if (row is None or row['principal_id'] != principal_id or row['gate_generation'] != generation or
                row['operation'] != operation or row['filters_json'] != expected or row['expires_at'] < time.time()):
            raise failure(409, 'resync_required', 'O cursor não pertence a esta leitura.')
        return row['position']

    def _actor_public(self, principal):
        result = {'id': principal['principal_id'], 'name': principal['name'], 'kind': principal['kind']}
        if principal['kind'] == 'hermes':
            result.update(binding_id=principal['binding_id'], profile_id=principal['profile_id'])
        return result

    def _visible_conversations(self, db, principal_id):
        return db.execute('''SELECT c.*,r.revision AS roster_revision FROM chat_conversations c
            JOIN chat_conversation_members m ON m.conversation_id=c.conversation_id
            JOIN chat_roster_revisions r ON r.conversation_id=c.conversation_id
            WHERE m.principal_id=? AND m.active=1 ORDER BY c.name,c.conversation_id''', (principal_id,)).fetchall()

    def _access_revision(self, db, principal_id):
        row = db.execute('SELECT revision FROM chat_access_revisions WHERE principal_id=?', (principal_id,)).fetchone()
        return row['revision'] if row else 0

    def verify_access(self, actor, generation, revision):
        with self._transaction() as db:
            _, principal = self._authorize(db, actor, generation)
            if self._access_revision(db, principal['principal_id']) != revision:
                raise failure(409, 'resync_required', 'Seu acesso às conversas mudou.')

    def _project_message(self, db, row):
        author = db.execute('SELECT * FROM chat_principals WHERE principal_id=?',
                            (row['author_principal_id'],)).fetchone()
        result = json.loads(row['extra_json'])
        result.update({'id': row['message_id'], 'author': self._actor_public(author), 'text': row['text'],
                       'revision': row['revision']})
        result.setdefault('time', '')
        result.setdefault('day', '')
        result.setdefault('mention', False)
        result.setdefault('reactions', [])
        result['replies'] = []
        if row['thread_root_id'] is None:
            target = (row['conversation_id'], row['message_id'])
            result['reply_count'] = db.execute('''SELECT COUNT(*) FROM chat_messages
                WHERE conversation_id=? AND thread_root_id=?''', target).fetchone()[0]
            if result['reply_count']:
                result['last_reply_time'] = db.execute('''SELECT json_extract(extra_json,'$.time') FROM chat_messages
                    WHERE conversation_id=? AND thread_root_id=? ORDER BY sequence DESC LIMIT 1''', target).fetchone()[0]
        return result

    def _project_conversation(self, db, row):
        result = json.loads(row['extra_json'])
        stored_kind = row['kind']
        kind = 'dm' if stored_kind in ('dm', 'direct', 'group_direct') else 'channel'
        visibility = 'public' if stored_kind in ('channel', 'public_channel') else 'private'
        member_rows = db.execute('''SELECT p.* FROM chat_principals p JOIN chat_conversation_members m
            ON m.principal_id=p.principal_id WHERE m.conversation_id=? AND m.active=1 AND p.active=1
            ORDER BY p.name,p.principal_id''', (row['conversation_id'],)).fetchall()
        result.update({'id': row['conversation_id'], 'kind': kind, 'name': row['name'],
                       'topic': row['topic'], 'revision': row['revision'], 'visibility': visibility,
                       'archived': bool(result.get('archived', False)),
                       'members': [self._actor_public(member) for member in member_rows],
                       'roster_revision': row['roster_revision']})
        return result

    def _context_feed(self, db, principal_id):
        # The landing/catalog response carries short previews, never message or reply pages.
        query = '''SELECT m.message_id, m.conversation_id, p.name AS author, substr(m.text,1,240) AS text
            FROM chat_messages m JOIN chat_conversation_members member USING(conversation_id)
            JOIN chat_principals p ON p.principal_id=m.author_principal_id
            WHERE member.principal_id=? AND member.active=1 AND m.thread_root_id IS NULL AND {}
            ORDER BY m.sequence DESC, m.message_id LIMIT ?'''
        filters = {
            'activity': "json_extract(m.extra_json,'$.mention')=1",
            'threads': '''EXISTS(SELECT 1 FROM chat_messages reply
                WHERE reply.conversation_id=m.conversation_id AND reply.thread_root_id=m.message_id)''',
        }
        return {key: [dict(row) for row in db.execute(query.format(condition), (principal_id, _CONTEXT_FEED_LIMIT))]
                for key, condition in filters.items()}

    def _context(self, db, control, principal, role, access_revision):
        conversations = self._visible_conversations(db, principal['principal_id'])
        member_ids = set()
        for conversation in conversations:
            member_ids.update(row[0] for row in db.execute(
                'SELECT principal_id FROM chat_conversation_members WHERE conversation_id=? AND active=1',
                (conversation['conversation_id'],)))
        member_ids.discard(principal['principal_id'])
        recipients = []
        for member_id in sorted(member_ids):
            member = db.execute('SELECT * FROM chat_principals WHERE principal_id=? AND active=1', (member_id,)).fetchone()
            if member is not None:
                recipients.append(self._actor_public(member))
        high_water = db.execute('SELECT COALESCE(MAX(event_id),0) FROM chat_event_outbox').fetchone()[0]
        cursor = self._cursor(db, principal['principal_id'], control['gate_generation'], 'chat_events',
                              {'access': access_revision}, high_water)
        organization = db.execute('SELECT * FROM chat_organization WHERE singleton=1').fetchone()
        return {'organization': {'id': self.organization_id, 'name': organization['name'],
                                 'slug': organization['slug'], 'role': role},
                'role': role, 'capabilities': {'post': False, 'reply': False, 'react': False},
                'actor': self._actor_public(principal),
                'conversations': [self._project_conversation(db, row) for row in conversations],
                'recipients': recipients, 'event_cursor': cursor, 'gate_generation': control['gate_generation'],
                'history': 'paged', 'feed': self._context_feed(db, principal['principal_id']),
                'access_revision': access_revision}

    def _events(self, actor, gate_generation, cursor):
        waiter_id = None
        deadline = time.monotonic() + self.poll_wait
        position = None
        access_revision = None
        try:
            while True:
                with self._transaction(write=True) as db:
                    control, principal = self._authorize(db, actor, gate_generation)
                    current_access = self._access_revision(db, principal['principal_id'])
                    if access_revision is not None and current_access != access_revision:
                        raise failure(409, 'resync_required', 'Seu acesso às conversas mudou.')
                    access_revision = current_access
                    filters = {'access': access_revision}
                    if position is None:
                        if cursor is None:
                            position = db.execute('SELECT COALESCE(MAX(event_id),0) FROM chat_event_outbox').fetchone()[0]
                        else:
                            position = self._cursor_position(db, cursor, principal['principal_id'], gate_generation,
                                                             'chat_events', filters)
                    rows = db.execute('SELECT * FROM chat_event_outbox WHERE event_id>? ORDER BY event_id LIMIT 1000',
                                      (position,)).fetchall()
                    visible = []
                    for row in rows:
                        position = row['event_id']
                        allowed = row['visible_principal_id'] in (None, principal['principal_id'])
                        if allowed and row['conversation_id'] is not None:
                            allowed = db.execute('''SELECT 1 FROM chat_conversation_members
                                WHERE conversation_id=? AND principal_id=? AND active=1''',
                                                 (row['conversation_id'], principal['principal_id'])).fetchone() is not None
                        if allowed:
                            visible.append({'event_id': row['public_id'], 'entity_id': row['entity_id'],
                                            'kind': row['kind'], 'revision': row['revision'],
                                            'committed_at': row['committed_at'], 'payload': json.loads(row['payload_json'])})
                        if len(visible) == 100:
                            break
                    if visible or time.monotonic() >= deadline:
                        next_cursor = self._cursor(db, principal['principal_id'], gate_generation, 'chat_events', filters, position)
                        return {'events': visible, 'cursor': next_cursor, 'gate_generation': gate_generation,
                                'access_revision': access_revision}
                    if waiter_id is None:
                        waiter_id = secrets.token_urlsafe(18)
                        db.execute('INSERT INTO chat_poll_waiters VALUES(?,?,?,?)',
                                   (waiter_id, principal['principal_id'], gate_generation, time.time()))
                time.sleep(min(0.05, max(0, deadline - time.monotonic())))
        finally:
            if waiter_id is not None:
                with self._transaction(write=True) as db:
                    db.execute('DELETE FROM chat_poll_waiters WHERE waiter_id=?', (waiter_id,))

    def _page(self, db, control, principal, operation, rows, *, cursor, limit, filters, project):
        offset = self._cursor_position(db, cursor, principal['principal_id'], control['gate_generation'],
                                       operation, filters) if cursor is not None else 0
        selected = rows[offset:offset + limit]
        next_offset = offset + len(selected)
        next_cursor = (self._cursor(db, principal['principal_id'], control['gate_generation'], operation, filters,
                                    next_offset) if next_offset < len(rows) else None)
        return {'items': [project(row) for row in selected], 'cursor': next_cursor,
                'gate_generation': control['gate_generation'], 'access_revision': filters['access']}

    def _messages(self, db, control, principal, conversation, target, *, cursor, limit, order, anchor_id):
        if order not in ('oldest', 'latest') or anchor_id is not None and order != 'latest':
            raise failure(422, 'invalid_request', 'A ordem do histórico não é válida.')
        conversation_id = conversation['conversation_id']
        thread_id = target.get('thread_id')
        root = None
        if thread_id is not None:
            thread_id = _identifier(thread_id, 'thread')
            root = db.execute('''SELECT * FROM chat_messages WHERE message_id=? AND conversation_id=?
                                 AND thread_root_id IS NULL''', (thread_id, conversation_id)).fetchone()
            if root is None:
                raise failure(404, 'not_found', 'Recurso não disponível para esta conta.')
        access = self._access_revision(db, principal['principal_id'])
        filters = {'target': target, 'limit': limit, 'order': order, 'anchor': anchor_id, 'access': access}
        position = self._cursor_position(db, cursor, principal['principal_id'], control['gate_generation'],
                                         'chat_read_messages', filters)
        anchored = anchor_id is not None and position is None and (root is None or anchor_id != root['message_id'])
        if anchored:
            anchor = db.execute('''SELECT sequence FROM chat_messages
                WHERE conversation_id=? AND thread_root_id IS ? AND message_id=?''',
                (conversation_id, thread_id, _identifier(anchor_id, 'mensagem'))).fetchone()
            if anchor is None:
                raise failure(404, 'not_found', 'Recurso não disponível para esta conta.')
            position = anchor['sequence']
        latest = order == 'latest'
        where = 'thread_root_id IS ?'
        args = [conversation_id, thread_id]
        if root is not None and not latest:
            where = '(thread_root_id=? OR message_id=?)'
            args.append(root['message_id'])
        if position is not None:
            if anchored:
                where += ' AND sequence<=?'
            else:
                where += ' AND sequence<?' if latest else ' AND sequence>?'
            args.append(position)
        direction = 'DESC' if latest else 'ASC'
        rows = db.execute(f'''SELECT * FROM chat_messages WHERE conversation_id=? AND {where}
                              ORDER BY sequence {direction} LIMIT ?''', (*args, limit + 1))
        items, size, next_cursor = [], 0, None
        root_item = self._project_message(db, root) if latest and root is not None else None
        for row in rows:
            item = self._project_message(db, row) if len(items) < limit else None
            if item is not None:
                size += len(json.dumps(item, ensure_ascii=False, separators=(',', ':')).encode())
            if item is None or items and size > _MESSAGE_PAGE_BYTES:
                next_cursor = self._cursor(db, principal['principal_id'], control['gate_generation'],
                                           'chat_read_messages', filters, last_sequence)
                break
            items.append(item)
            last_sequence = row['sequence']
        revision = {'conversation': conversation['revision']}
        result = {'items': items[::-1] if latest else items, 'cursor': next_cursor, 'revision': revision,
                  'gate_generation': control['gate_generation'], 'access_revision': access}
        if root is not None:
            revision['root'] = root['revision']
        if root_item is not None:
            result['root'] = root_item
        return result

    def request(self, operation, actor: dict, gate_generation: int, **kwargs):
        if operation not in READ_ARGUMENTS:
            raise failure(422, 'invalid_request', 'A operação de Comunicação não está disponível.')
        if set(kwargs) - READ_ARGUMENTS[operation]:
            raise failure(422, 'invalid_request', 'A leitura contém campos não reconhecidos.')
        if operation == 'chat_events':
            return self._events(actor, gate_generation, kwargs.get('cursor'))
        with self._transaction(write=True) as db:
            control, principal = self._authorize(db, actor, gate_generation)
            access = self._access_revision(db, principal['principal_id'])
            if operation == 'chat_context':
                return self._context(db, control, principal, actor['role'], access)
            limit, cursor = kwargs.get('limit', 50), kwargs.get('cursor')
            if type(limit) is not int or not 1 <= limit <= 100:
                raise failure(422, 'invalid_request', 'O limite deve ficar entre 1 e 100.')
            if operation == 'chat_list_channels':
                rows = list(self._visible_conversations(db, principal['principal_id']))
                result = self._page(db, control, principal, operation, rows, cursor=cursor, limit=limit,
                                    filters={'limit': limit, 'access': access},
                                    project=lambda row: self._project_conversation(db, row))
                result['revision'] = {'collection': max((row['revision'] for row in rows), default=0)}
                return result
            target = kwargs.get('target')
            if not isinstance(target, dict) or set(target) - {'conversation_id', 'thread_id'} or 'conversation_id' not in target:
                raise failure(422, 'invalid_request', 'O destino da leitura não é válido.')
            conversation_id = _identifier(target['conversation_id'], 'conversa')
            conversation = db.execute('''SELECT c.*,r.revision AS roster_revision FROM chat_conversations c
                JOIN chat_conversation_members m ON m.conversation_id=c.conversation_id
                JOIN chat_roster_revisions r ON r.conversation_id=c.conversation_id
                WHERE c.conversation_id=? AND m.principal_id=? AND m.active=1''',
                                      (conversation_id, principal['principal_id'])).fetchone()
            if conversation is None:
                raise failure(404, 'not_found', 'Recurso não disponível para esta conta.')
            if operation == 'chat_list_members':
                if set(target) != {'conversation_id'}:
                    raise failure(422, 'invalid_request', 'O destino da leitura não é válido.')
                rows = db.execute('''SELECT p.* FROM chat_principals p
                    JOIN chat_conversation_members m ON m.principal_id=p.principal_id
                    WHERE m.conversation_id=? AND m.active=1 AND p.active=1 ORDER BY p.name,p.principal_id''',
                                  (conversation_id,)).fetchall()
                result = self._page(db, control, principal, operation, list(rows), cursor=cursor, limit=limit,
                                    filters={'target': target, 'limit': limit, 'access': access,
                                             'roster': conversation['roster_revision']}, project=self._actor_public)
                result['revision'] = {'conversation': conversation['revision'],
                                      'roster': conversation['roster_revision']}
                return result
            return self._messages(db, control, principal, conversation, target, cursor=cursor, limit=limit,
                                  order=kwargs.get('order', 'oldest'), anchor_id=kwargs.get('anchor_id'))
