"""Durable organization work registry; conversations and runtime identities remain private. Catalog CRUD records intent; native execution has a separate coordinator."""
import hashlib
import json
import math
import re
import time
from datetime import datetime, timezone
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from backend.office_view import iso
from backend.operations import BrokerError
from backend.work_document import document
from backend.work_view import view_config

STATUSES = ('todo', 'in_progress', 'waiting', 'completed', 'cancelled')
FIELDS = frozenset(('title', 'description', 'assignee_profile_id', 'status', 'due_at',
                    'conversation_id', 'result_id', 'outcome'))
EXTRA_FIELDS = frozenset(('project_id', 'priority', 'expected_delivery', 'property_values'))
PAGE_FIELDS = frozenset(('document', 'parent_id'))
ASSIGNEE_FIELDS = frozenset(('assignee_user_id',))
TASK_FIELDS = FIELDS | EXTRA_FIELDS | PAGE_FIELDS | ASSIGNEE_FIELDS
PROPERTY_TYPES = ('text', 'number', 'select', 'multi_select', 'date', 'checkbox')
PRIORITIES = ('low', 'normal', 'high', 'urgent')
VIEW_LAYOUTS = ('table', 'board', 'calendar', 'list')
CATALOG_FIELDS = {
    'projects': frozenset(('name', 'description', 'status', 'due_at')),
    'properties': frozenset(('name', 'type', 'options')),
    'views': frozenset(('name', 'layout', 'config')),
}
ACTIVE = frozenset(('todo', 'in_progress', 'waiting'))
LOCAL_TIMEZONE = ZoneInfo('America/Sao_Paulo')
CATALOG_PAGE_BYTES = 240000
MAX_OFFSET = 2 ** 31 - 1  # Existing users' combined legacy records can exceed the creation quota.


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
            CREATE TABLE IF NOT EXISTS office_work_metadata (
              work_id TEXT PRIMARY KEY, project_id TEXT, priority TEXT NOT NULL,
              expected_delivery TEXT NOT NULL, property_values TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS office_work_pages (
              work_id TEXT PRIMARY KEY, document TEXT, parent_id TEXT);
            CREATE INDEX IF NOT EXISTS office_work_pages_parent ON office_work_pages(parent_id);
            CREATE TABLE IF NOT EXISTS office_work_assignees (
              work_id TEXT PRIMARY KEY, user_id TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS office_work_catalog (
              id TEXT PRIMARY KEY, organization TEXT NOT NULL, agent TEXT NOT NULL, actor TEXT NOT NULL,
              kind TEXT NOT NULL, data TEXT NOT NULL, revision INTEGER NOT NULL, created REAL NOT NULL, updated REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS office_work_catalog_owner ON office_work_catalog(organization,agent,actor,kind);
            CREATE TABLE IF NOT EXISTS office_work_catalog_requests (
              scope TEXT PRIMARY KEY, digest TEXT NOT NULL, entity_id TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS office_work_shared ON office_work_items(organization,agent,updated);
            CREATE INDEX IF NOT EXISTS office_work_catalog_shared ON office_work_catalog(organization,agent,kind);
            CREATE TABLE IF NOT EXISTS office_work_audit (
              id TEXT PRIMARY KEY, organization TEXT NOT NULL, agent TEXT NOT NULL, actor TEXT NOT NULL,
              entity_id TEXT NOT NULL, kind TEXT NOT NULL, action TEXT NOT NULL, revision INTEGER NOT NULL, created REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS office_work_audit_entity ON office_work_audit(entity_id,created,id);
        ''')
        self.db.execute('BEGIN IMMEDIATE')
        try:
            audit_columns = {column['name'] for column in self.db.execute('PRAGMA table_info(office_work_audit)')}
            for name in ('profile', 'command_id'):
                if name not in audit_columns:
                    self.db.execute(f'ALTER TABLE office_work_audit ADD COLUMN {name} TEXT')
            self.db.execute('COMMIT')
        except Exception:
            self.db.execute('ROLLBACK')
            raise

    def request(self, operation, context, **kwargs):
        if operation == 'office_work_list' and not set(kwargs) - {'status', 'q', 'limit', 'offset', 'project_id'}:
            return self.snapshot(context, **kwargs)
        if operation == 'office_work_get' and set(kwargs) == {'work_id'}:
            return self.snapshot(context, work_id=kwargs['work_id'])
        if operation == 'office_work_create' and 'body' in kwargs and not set(kwargs) - {'body', 'assignee_user_ids'}:
            return self.mutate(context, kwargs['body'], assignee_user_ids=kwargs.get('assignee_user_ids', ()))
        if operation == 'office_work_update' and {'work_id', 'body'} <= set(kwargs) and not set(kwargs) - {'work_id', 'body', 'assignee_user_ids'}:
            return self.mutate(context, kwargs['body'], work_id=kwargs['work_id'], assignee_user_ids=kwargs.get('assignee_user_ids', ()))
        for kind in CATALOG_FIELDS:
            if operation == 'office_work_' + kind + '_list' and not set(kwargs) - {'limit', 'offset'}:
                return self.catalog_snapshot(context, kind, **kwargs)
            if operation == 'office_work_' + kind + '_create' and set(kwargs) == {'body'}:
                return self.mutate_catalog(context, kind, kwargs['body'])
            if operation == 'office_work_' + kind + '_update' and set(kwargs) == {'entity_id', 'body'}:
                return self.mutate_catalog(context, kind, kwargs['body'], kwargs['entity_id'])
        raise BrokerError('invalid_change', 400)

    def owned(self, context, work_id):
        row = self.db.execute('SELECT * FROM office_work_items WHERE id=? AND organization=? AND agent=?',
                              (identifier(work_id), *context[:2])).fetchone()
        if row is None:
            raise BrokerError('not_found', 404)
        return row

    def validate(self, context, values, existing=None):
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
            source_context = context
            # A teammate can edit shared work without gaining access to its private origin.
            # Only unchanged, already validated links may retain the original conversation owner.
            if existing is not None and conversation == existing['conversation_id'] and result == existing['result_id']:
                source = self.db.execute('SELECT actor FROM office_conversations WHERE id=? AND organization=? AND agent=?',
                                         (conversation, *context[:2])).fetchone()
                if source is None:
                    raise BrokerError('not_found', 404)
                source_context = (*context[:2], source['actor'])
            self.office._owned(source_context, conversation)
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
            deliveries = getattr(self.office, 'work_deliveries', None)
            # A verified file-only approval remains completion evidence while
            # editing metadata. A reopened task still needs a fresh approval.
            if existing is None or deliveries is None or not deliveries.approved_completion(existing):
                raise BrokerError('work_outcome_required', 400)
        return values

    def mutate(self, context, body, work_id=None, assignee_user_ids=(), _in_transaction=False):
        allowed = TASK_FIELDS | {'idempotency_key'} | ({'expected_revision'} if work_id is not None else set())
        if not isinstance(body, dict) or set(body) - allowed:
            raise BrokerError('invalid_change', 400)
        # The HTTP gateway supplies this private argument from the current organization directory.
        # A body field or an old persisted assignment can never authorize a new target.
        if not isinstance(assignee_user_ids, (list, tuple)) or len(assignee_user_ids) > 10000:
            raise BrokerError('invalid_change', 400)
        verified_members = {identifier(member) for member in assignee_user_ids}
        requested_user = body.get('assignee_user_id')
        if requested_user is not None:
            if identifier(requested_user) not in verified_members:
                raise BrokerError('invalid_change', 400)
            if body.get('assignee_profile_id') is not None:
                raise BrokerError('invalid_change', 400)
        key = ':'.join((*context, identifier(body.get('idempotency_key'))))
        if work_id is not None:
            identifier(work_id)
            revision = body.get('expected_revision')
            if type(revision) is not int or revision < 1 or not set(body) & TASK_FIELDS:
                raise BrokerError('invalid_change', 400)
        elif 'title' not in body:
            raise BrokerError('invalid_change', 400)
        digest = hashlib.sha256(json.dumps({'target': work_id, 'body': body}, sort_keys=True, ensure_ascii=True).encode()).hexdigest()
        if not _in_transaction:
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
                    total = self.db.execute('SELECT COUNT(*) FROM office_work_items WHERE organization=? AND agent=?', context[:2]).fetchone()[0]
                    if total >= 500:
                        raise BrokerError('office_work_limit', 429)
                executor = getattr(self.office, 'work_execution', None)
                if existing is not None and executor is not None and executor.is_active(work_id) and set(body) & {
                        'title', 'description', 'document', 'assignee_profile_id', 'assignee_user_id', 'expected_delivery', 'status',
                        'conversation_id', 'result_id', 'outcome'}:
                    raise BrokerError('work_execution_active', 409)
                values = {field: existing[field] for field in FIELDS} if existing else {
                    'title': '', 'description': '', 'outcome': '', 'status': 'todo', 'due_at': None,
                    'conversation_id': None, 'result_id': None, 'assignee_profile_id': None}
                values.update({field: body[field] for field in FIELDS if field in body})
                # Missing metadata preserves legacy ownership by the immutable creator.
                assigned_user = self.assignee_user(existing) if existing is not None else None
                if 'assignee_user_id' in body:
                    assigned_user = requested_user
                    if requested_user is not None or 'assignee_profile_id' not in body:
                        values['assignee_profile_id'] = None
                elif 'assignee_profile_id' in body:
                    assigned_user = None
                self.validate(context, values, existing)
                metadata = self.metadata(work_id) if existing is not None else self.metadata(None)
                metadata.update({field: body[field] for field in EXTRA_FIELDS if field in body})
                self.validate_metadata(context, metadata)
                saved_id = work_id or str(uuid4())
                page = self.page(work_id) if existing is not None else self.page(None)
                page.update({field: body[field] for field in PAGE_FIELDS if field in body})
                document(page['document'])
                if getattr(self.office, 'work_blocks', None) is not None:
                    self.office.work_blocks.validate_references(context, page['document'])
                if getattr(self.office, 'work_files', None) is not None:
                    self.office.work_files.validate_document(context, saved_id, page['document'])
                self.validate_parent(context, saved_id, page['parent_id'])
                now = time.time()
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
                self.db.execute('DELETE FROM office_work_assignees WHERE work_id=?', (saved_id,))
                if assigned_user is not None:
                    self.db.execute('INSERT INTO office_work_assignees VALUES(?,?)', (saved_id, assigned_user))
                self.db.execute('INSERT OR REPLACE INTO office_work_metadata VALUES(?,?,?,?,?)',
                                (saved_id, metadata['project_id'], metadata['priority'], metadata['expected_delivery'],
                                 json.dumps(metadata['property_values'], ensure_ascii=True, sort_keys=True)))
                self.db.execute('INSERT OR REPLACE INTO office_work_pages VALUES(?,?,?)',
                                (saved_id, json.dumps(page['document'], ensure_ascii=True) if page['document'] is not None else None, page['parent_id']))
                self.audit(context, saved_id, 'task', 'update' if existing is not None else 'create', existing['revision'] + 1 if existing else 1)
                self.db.execute('INSERT INTO office_work_requests VALUES(?,?,?)', (key, digest, saved_id))
            if getattr(self.office, 'work_deliveries', None) is not None:
                self.office.work_deliveries.capture(self.owned(context, saved_id))
            if not _in_transaction:
                self.db.execute('COMMIT')
        except Exception:
            if not _in_transaction:
                self.db.execute('ROLLBACK')
            raise
        snapshot = self.snapshot(context)
        snapshot.update(work_id=saved_id, item=self.entry(self.owned(context, saved_id), context))
        return snapshot

    def audit(self, context, entity_id, kind, action, revision, *, profile=None, command_id=None):
        # Actor attribution stays separate from immutable creators and contains no task/transcript text.
        self.db.execute('''INSERT INTO office_work_audit
            (id,organization,agent,actor,entity_id,kind,action,revision,created,profile,command_id)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)''',
            (str(uuid4()), *context, entity_id, kind, action, revision, time.time(), profile, command_id))

    def assignee_user(self, row):
        assigned = self.db.execute('SELECT user_id FROM office_work_assignees WHERE work_id=?', (row['id'],)).fetchone()
        return assigned['user_id'] if assigned is not None else None

    def entry(self, row, context=None):
        result = {name: row[name] for name in FIELDS | {'id', 'revision'}}
        result.update(self.metadata(row['id']))
        result.update(self.page(row['id']))
        executor = getattr(self.office, 'work_execution', None)
        if executor is not None:
            result['execution'] = executor.describe(row['id'], context=context)
        result['creator_id'] = row['actor']
        result['assignee_user_id'] = None if row['assignee_profile_id'] is not None else self.assignee_user(row) or row['actor']
        if context is not None and row['conversation_id'] is not None:
            source = self.db.execute('SELECT actor FROM office_conversations WHERE id=? AND organization=? AND agent=?',
                                     (row['conversation_id'], *context[:2])).fetchone()
            if source is None or source['actor'] != context[2]:
                result.update(conversation_id=None, result_id=None, source_private=True)
        result.update(created_at=iso(row['created']), updated_at=iso(row['updated']), reminder_channel='in_app',
                      evidence={'kind': 'user_recorded' if row['outcome'] else 'completed_run' if row['result_id'] else None,
                                'external_delivery_verified': False})
        return result

    def snapshot(self, context, status=None, q=None, limit=100, work_id=None, offset=0, project_id=None):
        if status is not None and (not isinstance(status, str) or status not in STATUSES):
            raise BrokerError('invalid_change', 400)
        if type(limit) is not int or not 1 <= limit <= 100:
            raise BrokerError('invalid_change', 400)
        if type(offset) is not int or not 0 <= offset <= MAX_OFFSET:
            raise BrokerError('invalid_change', 400)
        if project_id is not None:
            self.catalog_owned(context, 'projects', project_id)
        if q is not None:
            q = text(q, 160).casefold()
        rows = self.db.execute('SELECT * FROM office_work_items WHERE organization=? AND agent=? ORDER BY updated DESC,id DESC', context[:2]).fetchall()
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
            (project_id is None or self.metadata(row['id'])['project_id'] == project_id) and
            (not q or q in (row['title'] + '\n' + row['description'] + '\n' + row['outcome']).casefold())]
        items, budget = [], 0
        for row in selected[offset:offset + limit]:
            item = self.entry(row, context)
            size = len(json.dumps(item, ensure_ascii=True).encode())
            if items and budget + size > 700000:
                break
            items.append(item)
            budget += size
        result = {'enabled': True, 'shared': True,
                  'sharing': {'mode': 'organization', 'actor_id': context[2]},
                  'scope': {'organization_id': context[0], 'agent_id': context[1], 'actor_id': context[2]},
                  'source': 'office-local-work', 'observed_at': iso(time.time()),
                  'work_items': items, 'counts': counts, 'has_more': len(selected) > offset + len(items), 'limit': limit, 'offset': offset,
                  'total': len(selected), 'next_offset': offset + len(items) if len(selected) > offset + len(items) else None,
                  'reminders': {'channel': 'in_app', 'external_notifications': False}, 'timezone': 'America/Sao_Paulo'}
        catalogs = {kind: self.catalog_page(context, kind) for kind in CATALOG_FIELDS}
        result.update(projects=catalogs['projects']['items'], property_definitions=catalogs['properties']['items'],
                      views=catalogs['views']['items'],
                      catalog_pagination={kind: {key: value for key, value in page.items() if key != 'items'} for kind, page in catalogs.items()},
                      capabilities={'create': True, 'update': True, 'projects': True, 'properties': True, 'views': True,
                                    'custom_properties': True, 'saved_views': True,
                                    'layouts': list(VIEW_LAYOUTS), 'pagination': 'offset',
                                    'max_tasks': 500, 'max_page_size': 100})
        if getattr(self.office, 'work_execution', None) is not None:
            result['capabilities'].update(execute=True, schedule=True, cancel_execution=True)
        if work_id is not None:
            result.update(work_id=work_id, item=items[0])
        return result

    def metadata(self, work_id):
        row = self.db.execute('SELECT * FROM office_work_metadata WHERE work_id=?', (work_id,)).fetchone() if work_id else None
        return {'project_id': row['project_id'] if row else None, 'priority': row['priority'] if row else 'normal',
                'expected_delivery': row['expected_delivery'] if row else '',
                'property_values': json.loads(row['property_values']) if row else {}}

    def page(self, work_id):
        row = self.db.execute('SELECT document,parent_id FROM office_work_pages WHERE work_id=?', (work_id,)).fetchone() if work_id else None
        return {'document': json.loads(row['document']) if row and row['document'] is not None else None,
                'parent_id': row['parent_id'] if row else None}

    def validate_parent(self, context, work_id, parent_id):
        # Bound the complete resulting tree, including descendants of a moved task.
        ancestors = set()
        current = parent_id
        while current is not None:
            self.owned(context, current)
            if current == work_id or current in ancestors:
                raise BrokerError('invalid_change', 400)
            ancestors.add(current)
            if len(ancestors) > 8:
                raise BrokerError('invalid_change', 400)
            current = self.page(current)['parent_id']
        frontier = [(work_id, len(ancestors))]
        seen = set()
        while frontier:
            current, depth = frontier.pop()
            if current in seen or depth > 8:
                raise BrokerError('invalid_change', 400)
            seen.add(current)
            children = self.db.execute('SELECT p.work_id FROM office_work_pages p JOIN office_work_items i ON i.id=p.work_id WHERE p.parent_id=? AND i.organization=? AND i.agent=?', (current, *context[:2])).fetchall()
            frontier.extend((child['work_id'], depth + 1) for child in children)

    def catalog_owned(self, context, kind, entity_id):
        row = self.db.execute('SELECT * FROM office_work_catalog WHERE id=? AND organization=? AND agent=? AND kind=?',
                              (identifier(entity_id), *context[:2], kind)).fetchone()
        if row is None:
            raise BrokerError('not_found', 404)
        return row

    @staticmethod
    def catalog_entry(row):
        return dict(json.loads(row['data']), id=row['id'], revision=row['revision'], creator_id=row['actor'],
                    created_at=iso(row['created']), updated_at=iso(row['updated']))

    def catalog_list(self, context, kind):
        return [self.catalog_entry(row) for row in self.db.execute(
            'SELECT * FROM office_work_catalog WHERE organization=? AND agent=? AND kind=? ORDER BY created,id',
            (*context[:2], kind)).fetchall()]

    def catalog_page(self, context, kind, limit=100, offset=0):
        if type(limit) is not int or not 1 <= limit <= 100 or type(offset) is not int or not 0 <= offset <= MAX_OFFSET:
            raise BrokerError('invalid_change', 400)
        total = self.db.execute('SELECT count(*) FROM office_work_catalog WHERE organization=? AND agent=? AND kind=?',
                                (*context[:2], kind)).fetchone()[0]
        rows = self.db.execute('SELECT * FROM office_work_catalog WHERE organization=? AND agent=? AND kind=? ORDER BY created,id LIMIT ? OFFSET ?',
                               (*context[:2], kind, limit, offset)).fetchall()
        items, budget = [], 0
        for row in rows:
            item = self.catalog_entry(row)
            size = len(json.dumps(item, ensure_ascii=True).encode())
            if items and budget + size > CATALOG_PAGE_BYTES:
                break
            items.append(item)
            budget += size
        more = total > offset + len(items)
        return {'items': items, 'has_more': more, 'total': total, 'limit': limit, 'offset': offset,
                'next_offset': offset + len(items) if more else None}

    def catalog_snapshot(self, context, kind, limit=100, offset=0):
        page = self.catalog_page(context, kind, limit, offset)
        field = 'property_definitions' if kind == 'properties' else kind
        return {'enabled': True, 'shared': True, 'source': 'office-local-work',
                'sharing': {'mode': 'organization', 'actor_id': context[2]},
                'scope': {'organization_id': context[0], 'agent_id': context[1], 'actor_id': context[2]},
                'capabilities': {name: True for name in ('create', 'update', 'projects', 'properties', 'views')},
                field: page['items'], **{key: value for key, value in page.items() if key != 'items'}}

    def property_value(self, definition, value):
        # Null clears a property. Booleans are not numbers in this public contract.
        if value is None:
            return None
        kind = definition['type']
        if kind == 'text':
            return text(value, 2000)
        if kind == 'number' and type(value) in (int, float) and abs(value) <= 1e15 and math.isfinite(value):
            return value
        if kind == 'checkbox' and type(value) is bool:
            return value
        if kind == 'date':
            return due(value)
        if kind == 'select' and isinstance(value, str) and value in definition['options']:
            return value
        if kind == 'multi_select' and isinstance(value, list) and len(value) <= 50 and all(
                isinstance(option, str) and option in definition['options'] for option in value) and len(set(value)) == len(value):
            return value
        raise BrokerError('invalid_change', 400)

    def validate_metadata(self, context, values):
        if values['project_id'] is not None:
            self.catalog_owned(context, 'projects', values['project_id'])
        if not isinstance(values['priority'], str) or values['priority'] not in PRIORITIES:
            raise BrokerError('invalid_change', 400)
        values['expected_delivery'] = text(values['expected_delivery'], 8000)
        props = values['property_values']
        if not isinstance(props, dict) or len(props) > 50:
            raise BrokerError('invalid_change', 400)
        values['property_values'] = {identifier(key): self.property_value(
            json.loads(self.catalog_owned(context, 'properties', key)['data']), value) for key, value in props.items()}
        if len(json.dumps(values['property_values'], ensure_ascii=True).encode()) > 16000:
            raise BrokerError('invalid_change', 400)

    def bounded_json(self, value, depth=0):
        if depth > 8:
            raise BrokerError('invalid_change', 400)
        if value is None or type(value) is bool:
            return
        if isinstance(value, str):
            text(value, 2000)
            return
        if type(value) in (int, float) and abs(value) <= 1e15 and math.isfinite(value):
            return
        if isinstance(value, list) and len(value) <= 100:
            for child in value:
                self.bounded_json(child, depth + 1)
            return
        if isinstance(value, dict) and len(value) <= 50:
            for key, child in value.items():
                text(key, 160, required=True)
                self.bounded_json(child, depth + 1)
            return
        raise BrokerError('invalid_change', 400)

    def validate_catalog(self, context, kind, values):
        values['name'] = text(values['name'], 160, required=True)
        if kind == 'projects':
            values['description'] = text(values['description'], 8000)
            if not isinstance(values['status'], str) or values['status'] not in ('planned', 'active', 'completed', 'archived'):
                raise BrokerError('invalid_change', 400)
            values['due_at'] = due(values['due_at'])
        elif kind == 'properties':
            if not isinstance(values['type'], str) or values['type'] not in PROPERTY_TYPES:
                raise BrokerError('invalid_change', 400)
            options = values['options']
            if not isinstance(options, list) or len(options) > 50:
                raise BrokerError('invalid_change', 400)
            values['options'] = [text(option, 160, required=True) for option in options]
            if len(set(values['options'])) != len(values['options']) or (
                    values['type'] not in ('select', 'multi_select') and options):
                raise BrokerError('invalid_change', 400)
        else:
            if not isinstance(values['layout'], str) or values['layout'] not in VIEW_LAYOUTS:
                raise BrokerError('invalid_change', 400)
            config = values['config']
            if not isinstance(config, dict) or set(config) - {'filters', 'sort', 'group_by', 'visible_properties', 'calendar_date_field'}:
                raise BrokerError('invalid_change', 400)
            self.bounded_json(config)
            if len(json.dumps(config, ensure_ascii=True).encode()) > 12000:
                raise BrokerError('invalid_change', 400)
            for key in ('group_by', 'calendar_date_field'):
                if key in config and config[key] is not None and not isinstance(config[key], str):
                    raise BrokerError('invalid_change', 400)
            if 'visible_properties' in config and (not isinstance(config['visible_properties'], list) or
                    not all(isinstance(field, str) for field in config['visible_properties'])):
                raise BrokerError('invalid_change', 400)
            if 'filters' in config and not isinstance(config['filters'], (list, dict)):
                raise BrokerError('invalid_change', 400)
            if 'sort' in config and not isinstance(config['sort'], (str, list, dict)):
                raise BrokerError('invalid_change', 400)
            view_config(self, context, config)

    def mutate_catalog(self, context, kind, body, entity_id=None):
        fields = CATALOG_FIELDS[kind]
        allowed = fields | {'idempotency_key'} | ({'expected_revision'} if entity_id is not None else set())
        if not isinstance(body, dict) or set(body) - allowed:
            raise BrokerError('invalid_change', 400)
        key = ':'.join((*context, identifier(body.get('idempotency_key'))))
        if entity_id is not None:
            identifier(entity_id)
            revision = body.get('expected_revision')
            if type(revision) is not int or revision < 1 or not set(body) & fields:
                raise BrokerError('invalid_change', 400)
        elif 'name' not in body or kind == 'properties' and 'type' not in body:
            raise BrokerError('invalid_change', 400)
        digest = hashlib.sha256(json.dumps({'kind': kind, 'target': entity_id, 'body': body}, sort_keys=True, ensure_ascii=True).encode()).hexdigest()
        self.db.execute('BEGIN IMMEDIATE')
        try:
            replay = self.db.execute('SELECT * FROM office_work_catalog_requests WHERE scope=?', (key,)).fetchone()
            if replay:
                if replay['digest'] != digest:
                    raise BrokerError('idempotency_conflict', 409)
                saved_id = replay['entity_id']
                self.catalog_owned(context, kind, saved_id)
            else:
                existing = self.catalog_owned(context, kind, entity_id) if entity_id else None
                if existing is not None and existing['revision'] != revision:
                    raise BrokerError('work_revision_conflict', 409)
                defaults = {'projects': {'name': '', 'description': '', 'status': 'planned', 'due_at': None},
                            'properties': {'name': '', 'type': 'text', 'options': []},
                            'views': {'name': '', 'layout': 'table', 'config': {}}}
                values = json.loads(existing['data']) if existing else defaults[kind]
                values.update({field: body[field] for field in fields if field in body})
                self.validate_catalog(context, kind, values)
                if kind == 'properties' and existing:
                    # A definition edit must preserve validity of all already stored values.
                    for row in self.db.execute('''SELECT m.property_values FROM office_work_metadata m
                            JOIN office_work_items w ON m.work_id=w.id WHERE w.organization=? AND w.agent=?''', context[:2]):
                        props = json.loads(row['property_values'])
                        if entity_id in props:
                            self.property_value(values, props[entity_id])
                if existing is None:
                    count = self.db.execute('SELECT COUNT(*) FROM office_work_catalog WHERE organization=? AND agent=? AND kind=?',
                                            (*context[:2], kind)).fetchone()[0]
                    if count >= (100 if kind == 'projects' else 50):
                        raise BrokerError('office_work_limit', 429)
                encoded = json.dumps(values, ensure_ascii=True, sort_keys=True)
                catalog_bytes = sum(len(row['data'].encode()) for row in self.db.execute(
                    'SELECT id,data FROM office_work_catalog WHERE organization=? AND agent=?', context[:2])
                    if row['id'] != entity_id)
                previous_bytes = catalog_bytes + (len(existing['data'].encode()) if existing is not None else 0)
                next_bytes = catalog_bytes + len(encoded.encode())
                if next_bytes > 500000 and next_bytes > previous_bytes:
                    # Sharing legacy per-person catalogs must not prevent edits that reduce an existing excess.
                    raise BrokerError('office_work_limit', 429)
                now = time.time()
                saved_id = entity_id or str(uuid4())
                if existing:
                    self.db.execute('UPDATE office_work_catalog SET data=?,revision=revision+1,updated=? WHERE id=?',
                                    (encoded, now, saved_id))
                else:
                    self.db.execute('INSERT INTO office_work_catalog VALUES(?,?,?,?,?,?,?,?,?)',
                                    (saved_id, *context, kind, encoded, 1, now, now))
                self.audit(context, saved_id, kind, 'update' if existing is not None else 'create', existing['revision'] + 1 if existing else 1)
                self.db.execute('INSERT INTO office_work_catalog_requests VALUES(?,?,?)', (key, digest, saved_id))
            self.db.execute('COMMIT')
        except Exception:
            self.db.execute('ROLLBACK')
            raise
        result = self.snapshot(context)
        result.update(entity_id=saved_id, item=self.catalog_entry(self.catalog_owned(context, kind, saved_id)))
        return result
