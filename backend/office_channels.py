"""Tenant-gated organization channels with review-aware restricted threads."""
import hashlib
import json
import time
from uuid import uuid4

from backend.office_view import iso
from backend.office_work import identifier, text, MAX_OFFSET
from backend.operations import BrokerError


CHANNELS = {'marketing': '#marketing'}
MAX_MESSAGES = 10000


class OfficeChannels:
    def __init__(self, office):
        self.office, self.db = office, office.db
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS office_channel_messages (
              id TEXT PRIMARY KEY, organization TEXT NOT NULL, agent TEXT NOT NULL,
              channel TEXT NOT NULL, actor TEXT NOT NULL, kind TEXT NOT NULL,
              text TEXT NOT NULL, parent_id TEXT, review_id TEXT, created REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS office_channel_timeline
              ON office_channel_messages(organization,agent,channel,created,id);
            CREATE INDEX IF NOT EXISTS office_channel_review
              ON office_channel_messages(review_id,created,id);
            CREATE TABLE IF NOT EXISTS office_channel_requests (
              scope TEXT PRIMARY KEY, digest TEXT NOT NULL, message_id TEXT NOT NULL);
        ''')

    def _enabled(self, context, channel='marketing'):
        if channel not in CHANNELS or channel not in self.office.shared_channels.get(context[:2], ()):
            raise BrokerError('not_found', 404)
        return channel

    @staticmethod
    def _visible_clause():
        return '''(m.review_id IS NULL OR EXISTS(
            SELECT 1 FROM office_reviews r WHERE r.id=m.review_id
              AND (r.submitter_actor=? OR r.reviewer_actor=?)))'''

    @staticmethod
    def _message(row):
        return {'id': row['id'], 'kind': row['kind'], 'actor_id': row['actor'],
                'text': row['text'], 'parent_id': row['parent_id'],
                'review_id': row['review_id'], 'created_at': iso(row['created'])}

    def channels(self, context):
        enabled = self.office.shared_channels.get(context[:2], ())
        return {'channels': [{'id': channel, 'name': CHANNELS[channel],
                              'capabilities': {'read': True, 'post': True}}
                             for channel in sorted(enabled)]}

    def listing(self, context, channel, limit=50, offset=0):
        channel = self._enabled(context, channel)
        if type(limit) is not int or not 1 <= limit <= 100 or type(offset) is not int or not 0 <= offset <= MAX_OFFSET:
            raise BrokerError('invalid_change', 400)
        base = ''' FROM office_channel_messages m
            WHERE m.organization=? AND m.agent=? AND m.channel=? AND ''' + self._visible_clause()
        params = (*context[:2], channel, context[2], context[2])
        rows = self.db.execute('SELECT m.*' + base + ' ORDER BY m.created DESC,m.id DESC LIMIT ? OFFSET ?',
                               (*params, limit, offset)).fetchall()
        total = self.db.execute('SELECT count(*)' + base, params).fetchone()[0]
        messages = [self._message(row) for row in rows][::-1]
        return {'channel': {'id': channel, 'name': CHANNELS[channel]}, 'messages': messages,
                'total': total, 'limit': limit, 'offset': offset,
                'has_more': offset + len(rows) < total,
                'next_offset': offset + len(rows) if offset + len(rows) < total else None,
                'capabilities': {'post': True}}

    def _parent(self, context, channel, parent_id):
        if parent_id is None:
            return None
        row = self.db.execute('''SELECT m.* FROM office_channel_messages m
            WHERE m.id=? AND m.organization=? AND m.agent=? AND m.channel=? AND ''' + self._visible_clause(),
            (identifier(parent_id), *context[:2], channel, context[2], context[2])).fetchone()
        if row is None:
            raise BrokerError('not_found', 404)
        return row

    def post(self, context, channel, body):
        channel = self._enabled(context, channel)
        if (not isinstance(body, dict) or set(body) != {'text', 'parent_id', 'idempotency_key'} or
                body['parent_id'] is not None and not isinstance(body['parent_id'], str)):
            raise BrokerError('invalid_change', 400)
        content = text(body['text'], 4000, required=True)
        key = ':'.join((*context, identifier(body['idempotency_key'])))
        digest = hashlib.sha256(json.dumps({'channel': channel, 'body': body},
                                           sort_keys=True, ensure_ascii=True).encode()).hexdigest()
        with self.office.action_lock, self.office.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                replay = self.db.execute('SELECT * FROM office_channel_requests WHERE scope=?', (key,)).fetchone()
                if replay:
                    if replay['digest'] != digest:
                        raise BrokerError('idempotency_conflict', 409)
                    message_id = replay['message_id']
                else:
                    parent = self._parent(context, channel, body['parent_id'])
                    total = self.db.execute('''SELECT count(*) FROM office_channel_messages
                        WHERE organization=? AND agent=? AND channel=?''', (*context[:2], channel)).fetchone()[0]
                    if total >= MAX_MESSAGES:
                        raise BrokerError('office_channel_limit', 429)
                    message_id, now = str(uuid4()), time.time()
                    self.db.execute('INSERT INTO office_channel_messages VALUES(?,?,?,?,?,?,?,?,?,?)',
                        (message_id, *context[:2], channel, context[2], 'message', content,
                         parent['id'] if parent else None, parent['review_id'] if parent else None, now))
                    self.db.execute('INSERT INTO office_channel_requests VALUES(?,?,?)',
                                    (key, digest, message_id))
                self.db.execute('COMMIT')
            except Exception:
                self.db.execute('ROLLBACK')
                raise
            row = self.db.execute('SELECT * FROM office_channel_messages WHERE id=?', (message_id,)).fetchone()
            return {'message': self._message(row)}

    def review_thread_root(self, review_id):
        root = self.db.execute("""SELECT m.id FROM office_channel_messages m
            JOIN office_review_events e ON e.id=m.id
            WHERE m.review_id=? AND e.kind='submitted'""", (review_id,)).fetchone()
        return root['id'] if root else None

    def review_event(self, context, review_id, event_id, kind, actor, feedback, created):
        """Insert inside the caller's review transaction; never starts a transaction."""
        self._enabled(context)
        labels = {'submitted': 'Enviou uma peça para revisão.',
                  'revision_submitted': 'Enviou uma nova versão para revisão.',
                  'approved': 'Aprovou a peça.',
                  'changes_requested': feedback}
        self.db.execute('INSERT INTO office_channel_messages VALUES(?,?,?,?,?,?,?,?,?,?)',
            (event_id, *context[:2], 'marketing', actor, 'review_event', labels[kind],
             self.review_thread_root(review_id) if kind != 'submitted' else None, review_id, created))

    def review_messages(self, context, review_id):
        self._enabled(context)
        rows = self.db.execute('''SELECT m.* FROM office_channel_messages m
            JOIN office_reviews r ON r.id=m.review_id
            WHERE m.review_id=? AND (r.submitter_actor=? OR r.reviewer_actor=?)
            ORDER BY m.created DESC,m.id DESC LIMIT 100''', (review_id, context[2], context[2])).fetchall()
        return [self._message(row) for row in rows][::-1]

    def request(self, operation, context, **kwargs):
        if operation == 'office_channels_list' and not kwargs:
            return self.channels(context)
        if operation == 'office_channel_messages_list' and {'channel'} <= set(kwargs) and not set(kwargs) - {'channel', 'limit', 'offset'}:
            return self.listing(context, **kwargs)
        if operation == 'office_channel_message_create' and set(kwargs) == {'channel', 'body'}:
            return self.post(context, **kwargs)
        raise BrokerError('invalid_change', 400)
