"""Private-origin, explicitly shared review threads for real Office output.

The source conversation remains owned by its initiating actor.  A review copies
only a completed run's public output and allowlisted outgoing attachments into a
dedicated thread whose only members are the submitter and designated reviewer.
"""
import hashlib
import json
import time
from uuid import uuid4

from backend.office_view import iso
from backend.office_work import identifier, text, MAX_OFFSET
from backend.office_work_deliveries import MAX_TEXT
from backend.operations import BrokerError


QUEUES = frozenset(('attention', 'submitted', 'all', 'saved', 'resolved'))
DECISIONS = frozenset(('approve', 'request_changes'))
MAX_REVIEWS = 5000


class OfficeReviews:
    def __init__(self, office):
        self.office, self.db = office, office.db
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS office_reviews (
              id TEXT PRIMARY KEY, work_id TEXT NOT NULL, source_conversation TEXT NOT NULL,
              submitter_actor TEXT NOT NULL, submitter_profile TEXT NOT NULL,
              reviewer_actor TEXT NOT NULL, status TEXT NOT NULL, revision INTEGER NOT NULL,
              created REAL NOT NULL, updated REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS office_reviews_participants
              ON office_reviews(submitter_actor,reviewer_actor,updated);
            CREATE INDEX IF NOT EXISTS office_reviews_attention
              ON office_reviews(reviewer_actor,status,updated);
            CREATE TABLE IF NOT EXISTS office_review_versions (
              id TEXT PRIMARY KEY, review_id TEXT NOT NULL, version INTEGER NOT NULL,
              source_run TEXT NOT NULL, text TEXT NOT NULL, text_truncated INTEGER NOT NULL,
              created REAL NOT NULL, UNIQUE(review_id,version), UNIQUE(review_id,source_run));
            CREATE TABLE IF NOT EXISTS office_review_version_media (
              version_id TEXT NOT NULL, media_id TEXT NOT NULL,
              PRIMARY KEY(version_id,media_id));
            CREATE TABLE IF NOT EXISTS office_review_events (
              id TEXT PRIMARY KEY, review_id TEXT NOT NULL, kind TEXT NOT NULL,
              actor TEXT NOT NULL, version INTEGER NOT NULL, feedback TEXT NOT NULL,
              created REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS office_review_events_thread
              ON office_review_events(review_id,created,id);
            CREATE TABLE IF NOT EXISTS office_review_pins (
              review_id TEXT NOT NULL, actor TEXT NOT NULL, pinned INTEGER NOT NULL,
              updated REAL NOT NULL, PRIMARY KEY(review_id,actor));
            CREATE TABLE IF NOT EXISTS office_review_requests (
              scope TEXT PRIMARY KEY, digest TEXT NOT NULL, review_id TEXT NOT NULL,
              event_id TEXT);
        ''')

    @staticmethod
    def _request(body, allowed, required):
        if not isinstance(body, dict) or set(body) - set(allowed) or not set(required) <= set(body):
            raise BrokerError('invalid_change', 400)
        identifier(body.get('idempotency_key'))
        return body

    def _participant(self, context, review_id):
        self.office.channels._enabled(context)
        row = self.db.execute('''SELECT * FROM office_reviews
            WHERE id=? AND (submitter_actor=? OR reviewer_actor=?)''',
            (identifier(review_id), context[2], context[2])).fetchone()
        if row is None:
            raise BrokerError('not_found', 404)
        task = self.office.work_registry.owned(context, row['work_id'])
        return row, task

    def _submitter(self, context, review_id):
        row, task = self._participant(context, review_id)
        if row['submitter_actor'] != context[2]:
            raise BrokerError('review_submitter_required', 403)
        return row, task

    def _reviewer(self, context, review_id):
        row, task = self._participant(context, review_id)
        if row['reviewer_actor'] != context[2]:
            raise BrokerError('review_reviewer_required', 403)
        return row, task

    def _source(self, context, conversation_id, run_id, *, profile=None):
        conversation = self.office._owned(context, identifier(conversation_id))
        run = self.db.execute('''SELECT * FROM office_runs
            WHERE id=? AND conversation=? AND status='completed' AND phase='participant' ''',
            (identifier(run_id), conversation['id'])).fetchone()
        if run is None or profile is not None and run['profile'] != profile:
            raise BrokerError('not_found', 404)
        output = self.office.media.public_text(run['output'])
        media = self.office.work_deliveries.run_attachments(run['id'])
        if not output and not media:
            raise BrokerError('review_piece_required', 409)
        return conversation, run, output, media

    @staticmethod
    def _digest(operation, target, body):
        return hashlib.sha256(json.dumps({'operation': operation, 'target': target, 'body': body},
                                         sort_keys=True, ensure_ascii=True).encode()).hexdigest()

    def _replay(self, context, operation, target, body):
        scope = ':'.join((*context, identifier(body['idempotency_key'])))
        digest = self._digest(operation, target, body)
        row = self.db.execute('SELECT * FROM office_review_requests WHERE scope=?', (scope,)).fetchone()
        if row and row['digest'] != digest:
            raise BrokerError('idempotency_conflict', 409)
        return scope, digest, row

    def _save_version(self, review_id, run, output, media, version, now):
        version_id = str(uuid4())
        self.db.execute('INSERT INTO office_review_versions VALUES(?,?,?,?,?,?,?)',
                        (version_id, review_id, version, run['id'], output[:MAX_TEXT],
                         int(len(output) > MAX_TEXT), now))
        for item in media:
            self.db.execute('INSERT INTO office_review_version_media VALUES(?,?)',
                            (version_id, item['id']))
        return version_id

    def _save_event(self, review_id, kind, actor, version, feedback, now):
        event_id = str(uuid4())
        self.db.execute('INSERT INTO office_review_events VALUES(?,?,?,?,?,?,?)',
                        (event_id, review_id, kind, actor, version, feedback, now))
        return event_id

    def _attachments(self, version_id):
        return self.db.execute('''SELECT m.* FROM office_media m
            JOIN office_review_version_media vm ON vm.media_id=m.id
            WHERE vm.version_id=? AND m.status='attached'
            ORDER BY m.created,m.id''', (version_id,)).fetchall()

    def _version(self, row, source=False):
        result = {'id': row['id'], 'version': row['version'], 'text': row['text'],
                  'text_truncated': bool(row['text_truncated']), 'created_at': iso(row['created']),
                  'attachments': [self.office.media.metadata(item) for item in self._attachments(row['id'])]}
        if source:
            result['source_run_id'] = row['source_run']
        return result

    @staticmethod
    def _event(row):
        return {'id': row['id'], 'kind': row['kind'], 'actor_id': row['actor'],
                'version': row['version'], 'feedback': row['feedback'],
                'created_at': iso(row['created'])}

    def _public(self, context, row, task, detail=True):
        is_submitter = row['submitter_actor'] == context[2]
        version_limit, event_limit = (20, 100) if detail else (1, 5)
        versions = self.db.execute('''SELECT * FROM office_review_versions
            WHERE review_id=? ORDER BY version DESC LIMIT ?''', (row['id'], version_limit)).fetchall()
        version_total = self.db.execute('SELECT count(*) FROM office_review_versions WHERE review_id=?',
                                        (row['id'],)).fetchone()[0]
        events = self.db.execute('''SELECT * FROM office_review_events
            WHERE review_id=? ORDER BY created DESC,id DESC LIMIT ?''',
            (row['id'], event_limit)).fetchall()[::-1]
        event_total = self.db.execute('SELECT count(*) FROM office_review_events WHERE review_id=?',
                                      (row['id'],)).fetchone()[0]
        pin = self.db.execute('SELECT pinned FROM office_review_pins WHERE review_id=? AND actor=?',
                              (row['id'], context[2])).fetchone()
        status = row['status']
        capabilities = {
            'submit_revision': is_submitter and status == 'changes_requested',
            'approve': row['reviewer_actor'] == context[2] and status == 'pending',
            'request_changes': row['reviewer_actor'] == context[2] and status == 'pending',
            'pin': True,
        }
        visible_versions = [self._version(version, source=is_submitter) for version in versions]
        return {
            'id': row['id'], 'thread_id': self.office.channels.review_thread_root(row['id']),
            'task': {'id': task['id'], 'title': task['title'], 'status': task['status'],
                     'revision': task['revision']},
            'status': status, 'revision': row['revision'],
            'submitter': {'actor_id': row['submitter_actor'], 'profile_id': row['submitter_profile']},
            'reviewer_id': row['reviewer_actor'],
            'latest_version': visible_versions[0] if visible_versions else None,
            'versions': visible_versions, 'events': [self._event(event) for event in events],
            'messages': self.office.channels.review_messages(context, row['id']) if detail else [],
            'version_total': version_total, 'versions_limited': version_total > len(visible_versions),
            'event_total': event_total, 'events_limited': event_total > len(events),
            'pinned': bool(pin and pin['pinned']),
            'source_thread': {'id': row['source_conversation'] if is_submitter else None,
                              'accessible': is_submitter},
            'created_at': iso(row['created']), 'updated_at': iso(row['updated']),
            'capabilities': capabilities,
        }

    def create(self, context, body, reviewer_ids=()):
        self.office.channels._enabled(context)
        body = self._request(body,
            ('task_id', 'conversation_id', 'run_id', 'reviewer_id', 'idempotency_key'),
            ('task_id', 'conversation_id', 'run_id', 'reviewer_id', 'idempotency_key'))
        work_id, conversation_id = identifier(body['task_id']), identifier(body['conversation_id'])
        run_id, reviewer_id = identifier(body['run_id']), identifier(body['reviewer_id'])
        if reviewer_id == context[2]:
            raise BrokerError('review_reviewer_unavailable', 403)
        with self.office.action_lock, self.office.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                task = self.office.work_registry.owned(context, work_id)
                scope, digest, replay = self._replay(context, 'create', work_id, body)
                if replay:
                    review_id = replay['review_id']
                else:
                    if reviewer_id not in {identifier(value) for value in reviewer_ids}:
                        raise BrokerError('review_reviewer_unavailable', 403)
                    _conversation, run, output, media = self._source(context, conversation_id, run_id)
                    total = self.db.execute('''SELECT count(*) FROM office_reviews r
                        JOIN office_work_items w ON w.id=r.work_id
                        WHERE w.organization=? AND w.agent=?''', context[:2]).fetchone()[0]
                    if total >= MAX_REVIEWS:
                        raise BrokerError('office_review_limit', 429)
                    review_id, now = str(uuid4()), time.time()
                    self.db.execute('INSERT INTO office_reviews VALUES(?,?,?,?,?,?,?,?,?,?)',
                        (review_id, work_id, conversation_id, context[2], run['profile'], reviewer_id,
                         'pending', 1, now, now))
                    self._save_version(review_id, run, output, media, 1, now)
                    event_id = self._save_event(review_id, 'submitted', context[2], 1, '', now)
                    self.office.channels.review_event(context, review_id, event_id, 'submitted', context[2], '', now)
                    self.office.work_registry.audit(context, work_id, 'review', 'submit', 1)
                    self.db.execute('INSERT INTO office_review_requests VALUES(?,?,?,?)',
                                    (scope, digest, review_id, event_id))
                self.db.execute('COMMIT')
            except Exception:
                self.db.execute('ROLLBACK')
                raise
            row, task = self._participant(context, review_id)
            return {'review': self._public(context, row, task)}

    def revision(self, context, review_id, body):
        body = self._request(body, ('run_id', 'expected_revision', 'idempotency_key'),
                             ('run_id', 'expected_revision', 'idempotency_key'))
        run_id, expected = identifier(body['run_id']), body['expected_revision']
        if type(expected) is not int or expected < 1:
            raise BrokerError('invalid_change', 400)
        with self.office.action_lock, self.office.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                review, task = self._submitter(context, review_id)
                scope, digest, replay = self._replay(context, 'revision', review['id'], body)
                if not replay:
                    if review['revision'] != expected:
                        raise BrokerError('review_revision_conflict', 409)
                    if review['status'] != 'changes_requested':
                        raise BrokerError('review_state_conflict', 409)
                    _conversation, run, output, media = self._source(
                        context, review['source_conversation'], run_id, profile=review['submitter_profile'])
                    version = self.db.execute('SELECT max(version)+1 FROM office_review_versions WHERE review_id=?',
                                              (review['id'],)).fetchone()[0]
                    now = time.time()
                    self._save_version(review['id'], run, output, media, version, now)
                    event_id = self._save_event(review['id'], 'revision_submitted', context[2], version, '', now)
                    self.office.channels.review_event(context, review['id'], event_id, 'revision_submitted', context[2], '', now)
                    self.db.execute("UPDATE office_reviews SET status='pending',revision=revision+1,updated=? WHERE id=?",
                                    (now, review['id']))
                    self.office.work_registry.audit(context, review['work_id'], 'review', 'submit_revision', expected + 1)
                    self.db.execute('INSERT INTO office_review_requests VALUES(?,?,?,?)',
                                    (scope, digest, review['id'], event_id))
                self.db.execute('COMMIT')
            except Exception:
                self.db.execute('ROLLBACK')
                raise
            row, task = self._participant(context, review_id)
            return {'review': self._public(context, row, task)}

    def decide(self, context, review_id, body):
        body = self._request(body, ('decision', 'feedback', 'expected_revision', 'idempotency_key'),
                             ('decision', 'expected_revision', 'idempotency_key'))
        decision, expected = body['decision'], body['expected_revision']
        if decision not in DECISIONS or type(expected) is not int or expected < 1:
            raise BrokerError('invalid_change', 400)
        feedback = text(body.get('feedback', ''), 4000, required=decision == 'request_changes')
        if decision == 'approve' and feedback:
            raise BrokerError('invalid_change', 400)
        with self.office.action_lock, self.office.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                review, task = self._reviewer(context, review_id)
                scope, digest, replay = self._replay(context, 'decision', review['id'], body)
                if not replay:
                    if review['revision'] != expected:
                        raise BrokerError('review_revision_conflict', 409)
                    if review['status'] != 'pending':
                        raise BrokerError('review_state_conflict', 409)
                    version = self.db.execute('SELECT max(version) FROM office_review_versions WHERE review_id=?',
                                              (review['id'],)).fetchone()[0]
                    now = time.time()
                    kind = 'approved' if decision == 'approve' else 'changes_requested'
                    event_id = self._save_event(review['id'], kind, context[2], version, feedback, now)
                    self.office.channels.review_event(context, review['id'], event_id, kind, context[2], feedback, now)
                    self.db.execute('UPDATE office_reviews SET status=?,revision=revision+1,updated=? WHERE id=?',
                                    (kind, now, review['id']))
                    self.office.work_registry.audit(context, review['work_id'], 'review',
                                                    'approve' if decision == 'approve' else 'request_changes', expected + 1)
                    self.db.execute('INSERT INTO office_review_requests VALUES(?,?,?,?)',
                                    (scope, digest, review['id'], event_id))
                self.db.execute('COMMIT')
            except Exception:
                self.db.execute('ROLLBACK')
                raise
            row, task = self._participant(context, review_id)
            return {'review': self._public(context, row, task)}

    def pin(self, context, review_id, body):
        body = self._request(body, ('pinned', 'idempotency_key'), ('pinned', 'idempotency_key'))
        if type(body['pinned']) is not bool:
            raise BrokerError('invalid_change', 400)
        with self.office.action_lock, self.office.lock:
            self.db.execute('BEGIN IMMEDIATE')
            try:
                review, task = self._participant(context, review_id)
                scope, digest, replay = self._replay(context, 'pin', review['id'], body)
                if not replay:
                    now = time.time()
                    self.db.execute('''INSERT INTO office_review_pins VALUES(?,?,?,?)
                        ON CONFLICT(review_id,actor) DO UPDATE SET pinned=excluded.pinned,updated=excluded.updated''',
                        (review['id'], context[2], int(body['pinned']), now))
                    self.db.execute('INSERT INTO office_review_requests VALUES(?,?,?,?)',
                                    (scope, digest, review['id'], None))
                self.db.execute('COMMIT')
            except Exception:
                self.db.execute('ROLLBACK')
                raise
            row, task = self._participant(context, review_id)
            return {'review': self._public(context, row, task)}

    def get(self, context, review_id):
        row, task = self._participant(context, review_id)
        return {'review': self._public(context, row, task)}

    def listing(self, context, queue='all', limit=20, offset=0, conversation_id=None):
        self.office.channels._enabled(context)
        if queue not in QUEUES or type(limit) is not int or not 1 <= limit <= 50 or type(offset) is not int or not 0 <= offset <= MAX_OFFSET:
            raise BrokerError('invalid_change', 400)
        where, params = ('(r.submitter_actor=? OR r.reviewer_actor=?)', [context[2], context[2]])
        if queue == 'attention':
            where, params = ("((r.reviewer_actor=? AND r.status='pending') OR "
                             "(r.submitter_actor=? AND r.status='changes_requested'))",
                             [context[2], context[2]])
        elif queue == 'submitted':
            where, params = ('r.submitter_actor=?', [context[2]])
        elif queue == 'resolved':
            where += " AND r.status='approved'"
        elif queue == 'saved':
            where += ' AND EXISTS(SELECT 1 FROM office_review_pins p WHERE p.review_id=r.id AND p.actor=? AND p.pinned=1)'
            params.append(context[2])
        if conversation_id is not None:
            if queue != 'submitted':
                raise BrokerError('invalid_change', 400)
            where += ' AND r.source_conversation=?'
            params.append(identifier(conversation_id))
        base = ''' FROM office_reviews r JOIN office_work_items w ON w.id=r.work_id
            WHERE w.organization=? AND w.agent=? AND ''' + where
        rows = self.db.execute('SELECT r.*' + base + ''' ORDER BY
            EXISTS(SELECT 1 FROM office_review_pins p WHERE p.review_id=r.id AND p.actor=? AND p.pinned=1) DESC,
            r.updated DESC,r.id DESC LIMIT ? OFFSET ?''',
            (*context[:2], *params, context[2], limit, offset)).fetchall()
        total = self.db.execute('SELECT count(*)' + base, (*context[:2], *params)).fetchone()[0]
        reviews = []
        for row in rows:
            task = self.office.work_registry.owned(context, row['work_id'])
            reviews.append(self._public(context, row, task, detail=False))
        return {'reviews': reviews, 'total': total, 'limit': limit, 'offset': offset,
                'has_more': offset + len(reviews) < total,
                'next_offset': offset + len(reviews) if offset + len(reviews) < total else None}

    def download(self, context, review_id, attachment_id, offset=0):
        review, _task = self._participant(context, review_id)
        row = self.db.execute('''SELECT m.* FROM office_media m
            JOIN office_review_version_media vm ON vm.media_id=m.id
            JOIN office_review_versions v ON v.id=vm.version_id
            WHERE v.review_id=? AND m.id=? AND m.organization=? AND m.agent=?
              AND m.direction='outgoing' AND m.status='attached'
              AND m.size BETWEEN 1 AND 20971520''',
            (review['id'], identifier(attachment_id), *context[:2])).fetchone()
        if row is None:
            raise BrokerError('not_found', 404)
        return self.office.media.download(row, offset)

    def request(self, operation, context, **kwargs):
        if operation == 'office_reviews_list' and not set(kwargs) - {'queue', 'limit', 'offset', 'conversation_id'}:
            return self.listing(context, **kwargs)
        if operation == 'office_review_get' and set(kwargs) == {'review_id'}:
            return self.get(context, kwargs['review_id'])
        if operation == 'office_review_create' and {'body', 'reviewer_ids'} == set(kwargs):
            return self.create(context, kwargs['body'], kwargs['reviewer_ids'])
        if operation == 'office_review_revision' and set(kwargs) == {'review_id', 'body'}:
            return self.revision(context, kwargs['review_id'], kwargs['body'])
        if operation == 'office_review_decide' and set(kwargs) == {'review_id', 'body'}:
            return self.decide(context, kwargs['review_id'], kwargs['body'])
        if operation == 'office_review_pin' and set(kwargs) == {'review_id', 'body'}:
            return self.pin(context, kwargs['review_id'], kwargs['body'])
        if operation == 'office_review_attachment_download' and {'review_id', 'attachment_id'} <= set(kwargs) and not set(kwargs) - {'review_id', 'attachment_id', 'offset'}:
            return self.download(context, **kwargs)
        raise BrokerError('invalid_change', 400)
