"""Task-scoped delivery snapshots and atomic, attributed review requests.

Only completed, explicitly linked Office runs are publishable. Conversation access
remains private; task access grants precisely the snapshotted output attachments.
"""
import hashlib
import json
import re
import time
from uuid import uuid4, uuid5, NAMESPACE_URL

from backend.office_view import iso
from backend.office_work import identifier, text, MAX_OFFSET
from backend.office_work_execution import ACTIVE
from backend.operations import BrokerError
from backend.work_document import plain_text
from backend.office_work_proposals import work_action

MAX_TEXT = 32000
MAX_COMMENTS = 1000


class OfficeWorkDeliveries:
    def __init__(self, office):
        self.office, self.db = office, office.db
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS office_work_deliveries (
              id TEXT PRIMARY KEY, work_id TEXT NOT NULL, run_id TEXT NOT NULL,
              version INTEGER NOT NULL, profile TEXT NOT NULL, text TEXT NOT NULL,
              source_kind TEXT NOT NULL, created REAL NOT NULL, text_truncated INTEGER NOT NULL DEFAULT 0,
              UNIQUE(work_id,run_id), UNIQUE(work_id,version));
            CREATE TABLE IF NOT EXISTS office_work_delivery_media (
              delivery_id TEXT NOT NULL, media_id TEXT NOT NULL,
              PRIMARY KEY(delivery_id,media_id));
            CREATE TABLE IF NOT EXISTS office_work_comments (
              id TEXT PRIMARY KEY, work_id TEXT NOT NULL, actor TEXT NOT NULL,
              text TEXT NOT NULL, mentions TEXT NOT NULL, delivery_id TEXT,
              execution_id TEXT, created REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS office_work_comments_task ON office_work_comments(work_id,created,id);
            CREATE TABLE IF NOT EXISTS office_work_comment_requests (
              scope TEXT PRIMARY KEY, digest TEXT NOT NULL, comment_id TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS office_work_revision_context (
              execution_id TEXT PRIMARY KEY, delivery_id TEXT NOT NULL, comment_id TEXT NOT NULL);
        ''')
        if 'text_truncated' not in {row['name'] for row in self.db.execute('PRAGMA table_info(office_work_deliveries)')}:
            self.db.execute('ALTER TABLE office_work_deliveries ADD COLUMN text_truncated INTEGER NOT NULL DEFAULT 0')

    def sources(self, task):
        # A conversation alone is not a delivery link: its other turns stay private.
        return self.db.execute('''SELECT r.*,CASE WHEN e.id IS NOT NULL THEN 'execution' ELSE 'chat_execution' END AS source_kind
            FROM office_runs r JOIN office_conversations c ON c.id=r.conversation
            LEFT JOIN office_work_executions e ON e.run_id=r.id AND e.work_id=? AND e.state='completed'
            LEFT JOIN office_chat_work_actions a ON a.run=r.id AND a.work_id=? AND a.action='run_now' AND a.state='completed'
            WHERE c.organization=? AND c.agent=? AND r.status='completed'
              AND ((e.id IS NOT NULL) OR (a.run IS NOT NULL AND r.id=? AND r.conversation=?))
            ORDER BY r.created,r.id''',
            (task['id'], task['id'], task['organization'], task['agent'], task['result_id'], task['conversation_id'])).fetchall()

    def run_attachments(self, run_id):
        # Completion evidence and delivery publication use the identical allowlist.
        return self.db.execute('''SELECT m.* FROM office_media m
            JOIN office_messages msg ON msg.id=m.message
            JOIN office_runs r ON r.id=msg.run
            JOIN office_conversations c ON c.id=r.conversation
            WHERE r.id=? AND r.status='completed' AND msg.role='assistant' AND msg.profile=r.profile
              AND msg.conversation=r.conversation AND m.conversation=r.conversation
              AND m.organization=c.organization AND m.agent=c.agent AND m.actor=c.actor
              AND m.direction='outgoing' AND m.status='attached'
              AND m.size BETWEEN 1 AND 20971520 AND m.received=m.size
            ORDER BY m.created,m.id LIMIT 10''', (run_id,)).fetchall()

    def capture(self, task):
        """Caller holds write transaction; never called by a GET."""
        for run in self.sources(task):
            if self.db.execute('SELECT 1 FROM office_work_deliveries WHERE work_id=? AND run_id=?', (task['id'], run['id'])).fetchone():
                continue
            media = self.run_attachments(run['id'])
            output = self.office.media.public_text(run['output'])
            if run['source_kind'] == 'chat_execution':
                output, _action = work_action(output)
            truncated = len(output) > MAX_TEXT
            output = output[:MAX_TEXT]
            if not output and not media:
                continue
            delivery_id = str(uuid5(NAMESPACE_URL, 'doers:delivery:' + task['id'] + ':' + run['id']))
            version = self.db.execute('SELECT coalesce(max(version),0)+1 FROM office_work_deliveries WHERE work_id=?', (task['id'],)).fetchone()[0]
            self.db.execute('INSERT INTO office_work_deliveries VALUES(?,?,?,?,?,?,?,?,?)',
                            (delivery_id, task['id'], run['id'], version, run['profile'], output, run['source_kind'], run['updated'], int(truncated)))
            for item in media:
                self.db.execute('INSERT INTO office_work_delivery_media VALUES(?,?)', (delivery_id, item['id']))

    def backfill(self):
        # Additive startup migration materializes legacy evidence without re-execution.
        with self.office.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                for task in self.db.execute('SELECT * FROM office_work_items').fetchall():
                    self.capture(task)
                self.db.execute('COMMIT')
            except Exception:
                self.db.execute('ROLLBACK')
                raise

    def delivery(self, row):
        attachments = self.db.execute('''SELECT m.* FROM office_media m JOIN office_work_delivery_media dm ON dm.media_id=m.id
            WHERE dm.delivery_id=? AND m.status='attached' ORDER BY m.created,m.id''', (row['id'],)).fetchall()
        return {'id': row['id'], 'version': row['version'], 'profile_id': row['profile'],
                'text': row['text'], 'text_truncated': bool(row['text_truncated']), 'created_at': iso(row['created']), 'source_kind': row['source_kind'],
                'attachments': [self.office.media.metadata(m) for m in attachments]}

    @staticmethod
    def comment(row):
        return {'id': row['id'], 'text': row['text'], 'author_id': row['actor'], 'created_at': iso(row['created']),
                'mentions': json.loads(row['mentions']), 'execution_id': row['execution_id'], 'delivery_id': row['delivery_id']}

    def listing(self, context, work_id, kind, limit=20, offset=0):
        task = self.office.work_registry.owned(context, work_id)
        if type(limit) is not int or not 1 <= limit <= 50 or type(offset) is not int or not 0 <= offset <= MAX_OFFSET:
            raise BrokerError('invalid_change', 400)
        table = 'office_work_deliveries' if kind == 'deliveries' else 'office_work_comments'
        order = 'version DESC' if kind == 'deliveries' else 'created DESC,id DESC'
        rows = self.db.execute(f'SELECT * FROM {table} WHERE work_id=? ORDER BY {order} LIMIT ? OFFSET ?', (work_id, limit, offset)).fetchall()
        total = self.db.execute(f'SELECT count(*) FROM {table} WHERE work_id=?', (work_id,)).fetchone()[0]
        convert = self.delivery if kind == 'deliveries' else self.comment
        # Keep bridge responses below its bounded frame size even for long output.
        items, budget = [], 0
        for row in rows:
            item = convert(row)
            size = len(json.dumps(item, ensure_ascii=True).encode())
            if items and budget + size > 600000:
                break
            items.append(item)
            budget += size
        more = offset + len(items) < total
        return {'work_id': work_id, 'revision': task['revision'], kind: items, 'total': total,
                'limit': limit, 'offset': offset, 'has_more': more, 'next_offset': offset + len(items) if more else None,
                'capabilities': {'comment': True, 'request_revision': True}}

    def download(self, context, work_id, attachment_id, offset=0):
        self.office.work_registry.owned(context, work_id)
        row = self.db.execute('''SELECT m.* FROM office_media m JOIN office_work_delivery_media dm ON dm.media_id=m.id
            JOIN office_work_deliveries d ON d.id=dm.delivery_id
            WHERE d.work_id=? AND m.id=? AND m.organization=? AND m.agent=?
              AND m.direction='outgoing' AND m.status='attached' AND m.size BETWEEN 1 AND 20971520''',
            (work_id, identifier(attachment_id), *context[:2])).fetchone()
        if row is None:
            raise BrokerError('not_found', 404)
        return self.office.media.download(row, offset)

    def request(self, operation, context, **kwargs):
        if operation in ('office_work_deliveries_list', 'office_work_comments_list') and 'work_id' in kwargs and not set(kwargs) - {'work_id', 'limit', 'offset'}:
            return self.listing(context, kind='deliveries' if operation.endswith('deliveries_list') else 'comments', **kwargs)
        if operation == 'office_work_attachment_download' and {'work_id', 'attachment_id'} <= set(kwargs) and not set(kwargs) - {'work_id', 'attachment_id', 'offset'}:
            return self.download(context, **kwargs)
        raise BrokerError('invalid_change', 400)

    def add_comment(self, context, work_id, body):
        if not isinstance(body, dict) or set(body) - {'text', 'mentions', 'expected_revision', 'idempotency_key', 'delivery_id'}:
            raise BrokerError('invalid_change', 400)
        content = text(body.get('text'), 4000, required=True)
        revision, mentions = body.get('expected_revision'), body.get('mentions', [])
        if type(revision) is not int or revision < 1 or not isinstance(mentions, list) or len(mentions) > 1:
            raise BrokerError('invalid_change', 400)
        for profile in mentions:
            if not isinstance(profile, str) or profile not in self.office.bindings[context[:2]]:
                raise BrokerError('work_execution_profile_required', 409)
            aliases = [profile] + (['Steve'] if profile == 'default' else [])
            if not any(re.search(r'(?<![\w@])@' + re.escape(alias) + r'(?![\w-])', content, re.I) for alias in aliases):
                raise BrokerError('work_mention_required', 400)
        delivery_id = identifier(body['delivery_id']) if body.get('delivery_id') is not None else None
        scope = ':'.join((*context, identifier(body.get('idempotency_key'))))
        digest = hashlib.sha256(json.dumps({'work_id': work_id, 'body': body}, sort_keys=True).encode()).hexdigest()
        with self.office.action_lock, self.office.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                task = self.office.work_registry.owned(context, work_id)
                replay = self.db.execute('SELECT * FROM office_work_comment_requests WHERE scope=?', (scope,)).fetchone()
                if replay:
                    if replay['digest'] != digest:
                        raise BrokerError('idempotency_conflict', 409)
                    comment_id = replay['comment_id']
                else:
                    if task['revision'] != revision:
                        raise BrokerError('work_revision_conflict', 409)
                    if self.db.execute('SELECT count(*) FROM office_work_comments WHERE work_id=?', (work_id,)).fetchone()[0] >= MAX_COMMENTS:
                        raise BrokerError('office_work_limit', 409)
                    self.capture(task)
                    delivery = self.db.execute('SELECT * FROM office_work_deliveries WHERE work_id=?' + (' AND id=?' if delivery_id else '') + ' ORDER BY version DESC LIMIT 1',
                                               (work_id, delivery_id) if delivery_id else (work_id,)).fetchone()
                    if delivery_id and delivery is None:
                        raise BrokerError('not_found', 404)
                    execution_id, now, comment_id = None, time.time(), str(uuid4())
                    if mentions:
                        if not delivery:
                            raise BrokerError('work_delivery_required', 409)
                        previous = self.office.work_execution.latest(work_id)
                        if previous and previous['state'] in ACTIVE:
                            raise BrokerError('work_execution_active', 409)
                        if task['status'] in ('completed', 'cancelled'):
                            raise BrokerError('work_execution_terminal', 409)
                        execution_id = str(uuid4())
                        expected = self.office.work_registry.metadata(work_id)['expected_delivery']
                        self.db.execute('''INSERT INTO office_work_executions
                          (id,work_id,schedule_revision,organization,agent,actor,title,brief,expected_delivery,profile,execute_at,timezone,state,created,updated)
                          VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                          (execution_id, work_id, revision + 1, *context, task['title'], task['description'], expected, mentions[0], now, 'America/Sao_Paulo', 'pending', now, now))
                        self.db.execute('INSERT INTO office_work_execution_pages VALUES(?,?)', (execution_id, plain_text(self.office.work_registry.page(work_id)['document'])))
                        self.db.execute('INSERT INTO office_work_revision_context VALUES(?,?,?)', (execution_id, delivery['id'], comment_id))
                    self.db.execute('INSERT INTO office_work_comments VALUES(?,?,?,?,?,?,?,?)',
                                    (comment_id, work_id, context[2], content, json.dumps(mentions), delivery['id'] if delivery else None, execution_id, now))
                    self.db.execute('INSERT INTO office_work_comment_requests VALUES(?,?,?)', (scope, digest, comment_id))
                    self.db.execute('UPDATE office_work_items SET revision=revision+1,updated=? WHERE id=?', (now, work_id))
                    self.office.work_registry.audit(context, work_id, 'comment', 'request_revision' if mentions else 'create', revision + 1)
                self.db.execute('COMMIT')
            except Exception:
                self.db.execute('ROLLBACK')
                raise
            item = self.office.work_registry.entry(self.office.work_registry.owned(context, work_id), context)
            row = self.db.execute('SELECT * FROM office_work_comments WHERE id=?', (comment_id,)).fetchone()
            return {'comment': self.comment(row), 'item': item, 'revision': item['revision'], 'execution': item['execution'],
                    'capabilities': {'comment': True, 'request_revision': True}}

    def revision_prompt(self, execution_id):
        row = self.db.execute('''SELECT c.text AS feedback,d.text AS delivery,d.version FROM office_work_revision_context rc
            JOIN office_work_comments c ON c.id=rc.comment_id JOIN office_work_deliveries d ON d.id=rc.delivery_id
            WHERE rc.execution_id=?''', (execution_id,)).fetchone()
        if not row:
            return ''
        return '\nRevise a entrega anterior conforme o comentário. Produza uma nova versão completa na mesma tarefa.\n' + json.dumps(dict(row), ensure_ascii=False)
