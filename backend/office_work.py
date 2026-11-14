"""Durable, private work registry. CRUD records intent; it never schedules native work."""
import hashlib
import json
import re
import time
from datetime import datetime, timezone
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from backend.office_view import iso
from backend.operations import BrokerError

STATUSES = ('todo', 'in_progress', 'waiting', 'completed', 'cancelled')
FIELDS = frozenset(('title', 'description', 'assignee_profile_id', 'status', 'due_at',
                    'conversation_id', 'result_id', 'outcome'))
ACTIVE = frozenset(('todo', 'in_progress', 'waiting'))
LOCAL_TIMEZONE = ZoneInfo('America/Sao_Paulo')


def identifier(value):
    try:
        if str(UUID(value)) != value:
            raise ValueError()
        return value
    except (ValueError, TypeError, AttributeError):
        raise BrokerError('invalid_change', 400) from None


def text(value, maximum, required=False):
    if (not isinstance(value, str) or len(value) > maximum or
            any(ord(c) < 32 and c not in '\n\r\t' for c in value) or
            required and not value.strip()):
        raise BrokerError('invalid_change', 400)
    return value.strip()


def due(value):
    if value is None:
        return None
    if not isinstance(value, str) or not 10 <= len(value) <= 40:
        raise BrokerError('invalid_change', 400)
    try:
        if re.fullmatch(r'\d{4}-\d{2}-\d{2}', value):
            parsed = datetime.fromisoformat(value + 'T23:59:59').replace(tzinfo=LOCAL_TIMEZONE)
        else:
            # An explicit timezone prevents server-local time from changing the deadline.
            parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
            if parsed.tzinfo is None or 'T' not in value:
                raise ValueError()
        return parsed.astimezone(timezone.utc).isoformat()
    except (ValueError, OverflowError):
        raise BrokerError('invalid_change', 400) from None


class OfficeWork:
    def __init__(self, office):
        self.office, self.db = office, office.db
        # Additive tables preserve every existing positional INSERT and rollback path.
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS office_work_items (
              id TEXT PRIMARY KEY, organization TEXT NOT NULL, agent TEXT NOT NULL, actor TEXT NOT NULL,
              title TEXT NOT NULL, description TEXT NOT NULL, assignee_profile_id TEXT,
              status TEXT NOT NULL, due_at TEXT, conversation_id TEXT, result_id TEXT,
              outcome TEXT NOT NULL, revision INTEGER NOT NULL, created REAL NOT NULL, updated REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS office_work_owner ON office_work_items(organization,agent,actor,updated);
            CREATE TABLE IF NOT EXISTS office_work_requests (
              scope TEXT PRIMARY KEY, digest TEXT NOT NULL, work_id TEXT NOT NULL);
        ''')

    def request(self, operation, context, **kwargs):
        if operation == 'office_work_list' and not set(kwargs) - {'status', 'q', 'limit'}:
            return self.snapshot(context, **kwargs)
        if operation == 'office_work_get' and set(kwargs) == {'work_id'}:
            return self.snapshot(context, work_id=kwargs['work_id'])
        if operation == 'office_work_create' and set(kwargs) == {'body'}:
            return self.mutate(context, kwargs['body'])
        if operation == 'office_work_update' and set(kwargs) == {'work_id', 'body'}:
            return self.mutate(context, kwargs['body'], work_id=kwargs['work_id'])
        raise BrokerError('invalid_change', 400)

    def owned(self, context, work_id):
        row = self.db.execute('SELECT * FROM office_work_items WHERE id=? AND organization=? AND agent=? AND actor=?',
                              (identifier(work_id), *context)).fetchone()
        if row is None:
            raise BrokerError('not_found', 404)
        return row

    def validate(self, context, values):
        values['title'] = text(values['title'], 160, required=True)
        for name in ('description', 'outcome'):
            values[name] = text(values[name], 8000)
        if not isinstance(values['status'], str) or values['status'] not in STATUSES:
            raise BrokerError('invalid_change', 400)
        assignee = values['assignee_profile_id']
        if assignee is not None and (not isinstance(assignee, str) or assignee not in self.office.bindings[context[:2]]):
            raise BrokerError('invalid_change', 400)
        values['due_at'] = due(values['due_at'])
        conversation, result = values['conversation_id'], values['result_id']
        if conversation is not None:
            self.office._owned(context, conversation)
        if result is not None:
            identifier(result)
            if conversation is None:
                raise BrokerError('invalid_change', 400)
            run = self.db.execute('SELECT * FROM office_runs WHERE id=? AND conversation=?', (result, conversation)).fetchone()
            if run is None:
                raise BrokerError('not_found', 404)
            if run['status'] != 'completed' or not run['output'].strip():
                raise BrokerError('invalid_change', 400)
        if values['status'] == 'completed' and not values['outcome'] and result is None:
            raise BrokerError('work_outcome_required', 400)
        return values

    def mutate(self, context, body, work_id=None):
        allowed = FIELDS | {'idempotency_key'} | ({'expected_revision'} if work_id is not None else set())
        if not isinstance(body, dict) or set(body) - allowed:
            raise BrokerError('invalid_change', 400)
        key = ':'.join((*context, identifier(body.get('idempotency_key'))))
        if work_id is not None:
            identifier(work_id)
            revision = body.get('expected_revision')
            if type(revision) is not int or revision < 1 or not set(body) & FIELDS:
                raise BrokerError('invalid_change', 400)
        elif 'title' not in body:
            raise BrokerError('invalid_change', 400)
        digest = hashlib.sha256(json.dumps({'target': work_id, 'body': body}, sort_keys=True, ensure_ascii=True).encode()).hexdigest()
        self.db.execute('BEGIN IMMEDIATE')
        try:
            replay = self.db.execute('SELECT * FROM office_work_requests WHERE scope=?', (key,)).fetchone()
            if replay:
                if replay['digest'] != digest:
                    raise BrokerError('idempotency_conflict', 409)
                saved_id = replay['work_id']
                self.owned(context, saved_id)
            else:
                existing = self.owned(context, work_id) if work_id is not None else None
                if existing is not None and existing['revision'] != revision:
                    raise BrokerError('work_revision_conflict', 409)
                if existing is None:
                    total = self.db.execute('SELECT COUNT(*) FROM office_work_items WHERE organization=? AND agent=? AND actor=?', context).fetchone()[0]
                    if total >= 500:
                        raise BrokerError('office_work_limit', 429)
                values = {field: existing[field] for field in FIELDS} if existing else {
                    'title': '', 'description': '', 'outcome': '', 'status': 'todo', 'due_at': None,
                    'conversation_id': None, 'result_id': None, 'assignee_profile_id': None}
                values.update({field: body[field] for field in FIELDS if field in body})
                self.validate(context, values)
                now = time.time()
                saved_id = work_id or str(uuid4())
                if existing is None:
                    self.db.execute('''INSERT INTO office_work_items
                        (id,organization,agent,actor,title,description,assignee_profile_id,status,due_at,conversation_id,result_id,outcome,revision,created,updated)
                        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                        (saved_id, *context, values['title'], values['description'], values['assignee_profile_id'], values['status'],
                         values['due_at'], values['conversation_id'], values['result_id'], values['outcome'], 1, now, now))
                else:
                    self.db.execute('''UPDATE office_work_items SET title=?,description=?,assignee_profile_id=?,status=?,due_at=?,
                        conversation_id=?,result_id=?,outcome=?,revision=revision+1,updated=? WHERE id=?''',
                        (values['title'], values['description'], values['assignee_profile_id'], values['status'], values['due_at'],
                         values['conversation_id'], values['result_id'], values['outcome'], now, saved_id))
                self.db.execute('INSERT INTO office_work_requests VALUES(?,?,?)', (key, digest, saved_id))
            self.db.execute('COMMIT')
        except Exception:
            self.db.execute('ROLLBACK')
            raise
        snapshot = self.snapshot(context)
        snapshot.update(work_id=saved_id, item=self.entry(self.owned(context, saved_id)))
        return snapshot

    @staticmethod
    def entry(row):
        result = {name: row[name] for name in FIELDS | {'id', 'revision'}}
        result.update(created_at=iso(row['created']), updated_at=iso(row['updated']), reminder_channel='in_app',
                      evidence={'kind': 'user_recorded' if row['outcome'] else 'completed_run' if row['result_id'] else None,
                                'external_delivery_verified': False})
        return result

    def snapshot(self, context, status=None, q=None, limit=100, work_id=None):
        if status is not None and (not isinstance(status, str) or status not in STATUSES):
            raise BrokerError('invalid_change', 400)
        if type(limit) is not int or not 1 <= limit <= 100:
            raise BrokerError('invalid_change', 400)
        if q is not None:
            q = text(q, 160).casefold()
        rows = self.db.execute('SELECT * FROM office_work_items WHERE organization=? AND agent=? AND actor=? ORDER BY updated DESC,id DESC', context).fetchall()
        counts = dict.fromkeys(('total', *STATUSES, 'overdue', 'due_today', 'attention'), 0)
        now = datetime.now(timezone.utc)
        for row in rows:
            counts['total'] += 1
            counts[row['status']] += 1
            overdue = False
            if row['status'] in ACTIVE and row['due_at']:
                date = datetime.fromisoformat(row['due_at'])
                overdue = date < now
                counts['overdue'] += int(overdue)
                counts['due_today'] += int(date.astimezone(LOCAL_TIMEZONE).date() == now.astimezone(LOCAL_TIMEZONE).date())
            counts['attention'] += int(row['status'] == 'waiting' or overdue)
        selected = [self.owned(context, work_id)] if work_id is not None else [
            row for row in rows if (status is None or row['status'] == status) and
            (not q or q in (row['title'] + '\n' + row['description'] + '\n' + row['outcome']).casefold())]
        items, budget = [], 0
        for row in selected[:limit]:
            item = self.entry(row)
            size = len(json.dumps(item, ensure_ascii=True).encode())
            if items and budget + size > 700000:
                break
            items.append(item)
            budget += size
        result = {'enabled': True, 'source': 'office-local-work', 'observed_at': iso(time.time()),
                  'work_items': items, 'counts': counts, 'has_more': len(selected) > len(items), 'limit': limit,
                  'reminders': {'channel': 'in_app', 'external_notifications': False}, 'timezone': 'America/Sao_Paulo'}
        if work_id is not None:
            result.update(work_id=work_id, item=items[0])
        return result
