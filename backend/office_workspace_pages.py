"""Shared workspace documents with a scoped hierarchy independent of tasks."""
from collections import defaultdict
import hashlib
import json
import re
import time
from urllib.parse import urlencode
from uuid import uuid4

from backend.office_view import iso
from backend.office_work import identifier, text
from backend.operations import BrokerError


MAX_PAGES = 200
MAX_PARENT_DEPTH = 8
CHANGE_FIELDS = {'title', 'parent_id', 'document', 'appearance', 'database_source_id'}


def workspace_page_url(organization_id, agent_id, profile_id, page_id):
    query = urlencode({'organization_id': organization_id, 'agent_id': agent_id, 'profile_id': profile_id})
    return f'/?{query}#work/pages/{page_id}'


def appearance(value):
    if not isinstance(value, dict) or set(value) - {'emoji', 'notion_icon', 'notion_cover'}:
        raise BrokerError('invalid_change', 400)
    if 'emoji' in value and ('notion_icon' in value or not isinstance(value['emoji'], str)
                             or not 1 <= len(value['emoji']) <= 16 or any(not char.isprintable() and char != '\u200d' for char in value['emoji'])):
        raise BrokerError('invalid_change', 400)
    for key, pattern in [('notion_icon', r'[a-z0-9-]{1,80}_[a-z]{1,16}'),
                         ('notion_cover', r'[a-zA-Z0-9_-]{1,120}\.(?:jpg|jpeg|png|webp)')]:
        if key in value and (not isinstance(value[key], str) or not re.fullmatch(pattern, value[key])):
            raise BrokerError('invalid_change', 400)
    return value


class OfficeWorkspacePages:
    def __init__(self, office):
        self.office, self.db = office, office.db
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS office_workspace_pages (
                id TEXT PRIMARY KEY, organization TEXT NOT NULL, agent TEXT NOT NULL,
                parent_id TEXT, title TEXT NOT NULL, document TEXT NOT NULL, database_source_id TEXT,
                revision INTEGER NOT NULL, created REAL NOT NULL, updated REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS office_workspace_pages_scope
                ON office_workspace_pages(organization,agent,created,id);
            CREATE INDEX IF NOT EXISTS office_workspace_pages_parent
                ON office_workspace_pages(organization,agent,parent_id);
            CREATE TABLE IF NOT EXISTS office_workspace_page_requests (
                scope TEXT PRIMARY KEY, digest TEXT NOT NULL, page_id TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS office_workspace_page_collections (
                organization TEXT NOT NULL, agent TEXT NOT NULL, parent TEXT NOT NULL, revision INTEGER NOT NULL,
                PRIMARY KEY(organization,agent,parent));
            CREATE TABLE IF NOT EXISTS office_workspace_page_commands (
                scope TEXT PRIMARY KEY, digest TEXT NOT NULL, command_id TEXT NOT NULL, page_id TEXT NOT NULL,
                revision INTEGER NOT NULL, collection_revision INTEGER, original_parent TEXT);
        ''')
        self.db.execute('BEGIN IMMEDIATE')
        try:
            columns = {row['name'] for row in self.db.execute('PRAGMA table_info(office_workspace_pages)')}
            if 'appearance' not in columns:
                self.db.execute("ALTER TABLE office_workspace_pages ADD COLUMN appearance TEXT NOT NULL DEFAULT '{}'")
            if 'database_source_id' not in columns:
                self.db.execute('ALTER TABLE office_workspace_pages ADD COLUMN database_source_id TEXT')
            self.db.execute('COMMIT')
        except Exception:
            self.db.execute('ROLLBACK')
            raise

    @staticmethod
    def entry(row):
        style = json.loads(row['appearance'])
        metadata = {'appearance': style} if style else {}
        if row['database_source_id'] is not None:
            metadata['database_source_id'] = row['database_source_id']
        return metadata | {field: row[field] for field in ('id', 'parent_id', 'title', 'revision')} | {
            'created_at': iso(row['created']), 'updated_at': iso(row['updated'])}

    def list(self, context):
        rows = self.db.execute('''SELECT id,parent_id,title,revision,created,updated,appearance,database_source_id
            FROM office_workspace_pages WHERE organization=? AND agent=? ORDER BY created,id LIMIT ?''',
            (*context[:2], MAX_PAGES)).fetchall()
        revisions = {row['parent']: row['revision'] for row in self.db.execute(
            'SELECT parent,revision FROM office_workspace_page_collections WHERE organization=? AND agent=?', context[:2])}
        counts = defaultdict(int)
        for row in rows:
            counts[row['parent_id']] += 1
        page_ids = {row['id'] for row in rows}
        record_ids = [parent_id for parent_id in counts if parent_id and parent_id not in page_ids]
        records = self.db.execute('''SELECT record.id,record.database_id,record.revision,
                   json_extract(record.data,'$.title') AS title
            FROM office_workspace_database_items AS record
            JOIN office_workspace_database_items AS source
              ON source.id=record.database_id AND source.organization=record.organization
              AND source.agent=record.agent AND source.kind='database'
            WHERE record.organization=? AND record.agent=? AND record.kind='record'
              AND record.id IN (SELECT value FROM json_each(?))''',
            (*context[:2], json.dumps(record_ids)))
        result = {'root_collection_revision': revisions.get('', 1),
                  'pages': [self.entry(row) | {'collection_revision': revisions.get(row['id'], 1),
                            'children_count': counts[row['id']]} for row in rows]}
        record_parents = [dict(row) | {'parent_id': None, 'collection_revision': revisions.get(row['id'], 1)}
                          for row in records]
        if record_parents:
            result['record_parents'] = record_parents
        return result

    def collection_revision(self, context, parent_id):
        row = self.db.execute('''SELECT revision FROM office_workspace_page_collections
            WHERE organization=? AND agent=? AND parent=?''', (*context[:2], parent_id or '')).fetchone()
        return row['revision'] if row else 1

    def advance_collection(self, context, parent_id):
        self.db.execute('''INSERT INTO office_workspace_page_collections VALUES(?,?,?,2)
            ON CONFLICT(organization,agent,parent) DO UPDATE SET revision=revision+1''',
            (*context[:2], parent_id or ''))
        return self.collection_revision(context, parent_id)

    def find(self, context, page_id):
        return self.db.execute('SELECT * FROM office_workspace_pages WHERE id=? AND organization=? AND agent=?',
                               (identifier(page_id), *context[:2])).fetchone()

    def resolve(self, context, page_id):
        row = self.find(context, page_id)
        if row is not None:
            return row, False
        return self.office.workspace_databases.owned(context, 'record', page_id), True

    def get(self, context, page_id):
        row, record = self.resolve(context, page_id)
        revision = self.collection_revision(context, page_id)
        if record:
            return {'item': self.office.workspace_databases.record_entry(row) | {'parent_id': None},
                    'collection_revision': revision}
        item = self.entry(row) | {'document': json.loads(row['document'])}
        count = self.db.execute('''SELECT count(*) FROM office_workspace_pages
            WHERE organization=? AND agent=? AND parent_id=?''', (*context[:2], page_id)).fetchone()[0]
        return {'item': item | {'collection_revision': revision, 'children_count': count}}

    def update(self, context, page_id, body):
        row, record = self.resolve(context, page_id)
        if record:
            result = self.office.workspace_databases.mutate(context, 'record', body, row['database_id'], row['id'])
            return {'item': result['item'] | {'parent_id': None}}
        return self.mutate(context, body, page_id=page_id)

    def validate_parent(self, context, page_id, parent_id):
        parents = {row['id']: row['parent_id'] for row in self.db.execute(
            'SELECT id,parent_id FROM office_workspace_pages WHERE organization=? AND agent=?', context[:2])}
        children = defaultdict(list)
        for child, parent in parents.items():
            children[parent].append(child)
        ancestors = set()
        current = parent_id
        while current is not None:
            if current == page_id or current in ancestors or len(ancestors) == MAX_PARENT_DEPTH:
                raise BrokerError('invalid_change', 400)
            if current not in parents:
                # Records are virtual roots, but may own regular workspace subpages.
                self.office.workspace_databases.owned(context, 'record', current)
            ancestors.add(current)
            current = parents.get(current)

        # Reparenting must respect the depth limit all the way down the moved subtree.
        pending = [(page_id, len(ancestors))]
        seen = set()
        while pending:
            current, depth = pending.pop()
            if depth > MAX_PARENT_DEPTH or current in seen:
                raise BrokerError('invalid_change', 400)
            seen.add(current)
            pending.extend((child, depth + 1) for child in children[current])

    def mutate(self, context, body, page_id=None, *, profile=None, patch_blocks=False):
        if not isinstance(body, dict):
            raise BrokerError('invalid_change', 400)
        expected = body.get('expected_revision')
        if 'expected_revision' in body and (type(expected) is not int or expected < 1):
            raise BrokerError('invalid_change', 400)
        if page_id is None:
            operation = 'create_page'
            if (set(body) - (CHANGE_FIELDS | {'idempotency_key', 'expected_revision'}) or 'title' not in body or
                    profile is not None and expected is None):
                raise BrokerError('invalid_change', 400)
        elif patch_blocks:
            operation = 'patch_blocks'
            if set(body) != {'expected_revision', 'idempotency_key', 'operations'}:
                raise BrokerError('invalid_change', 400)
            self.office.work_blocks.validate_operations(body['operations'])
        else:
            operation = 'patch_page'
            if (set(body) - (CHANGE_FIELDS | {'expected_revision', 'idempotency_key'}) or not CHANGE_FIELDS & set(body)
                    or expected is None):
                raise BrokerError('invalid_change', 400)

        parent = identifier(body['parent_id']) if body.get('parent_id') is not None else None
        target = identifier(page_id) if page_id is not None else parent
        key = identifier(body.get('idempotency_key'))
        legacy_key = ':'.join((*context, key))
        scope = (legacy_key if page_id is None and expected is None else
                 ':'.join((*context, profile or '', operation, target or '', key)))
        try:
            payload = json.dumps({'target': page_id, 'body': body}, sort_keys=True, allow_nan=False)
        except (ValueError, TypeError, RecursionError):
            raise BrokerError('invalid_change', 400) from None
        digest = hashlib.sha256(payload.encode()).hexdigest()
        self.db.execute('BEGIN IMMEDIATE')
        try:
            existing, record = self.resolve(context, page_id) if page_id is not None else (None, False)
            if record and not patch_blocks and set(body) & (CHANGE_FIELDS - {'title', 'document'}):
                raise BrokerError('invalid_change', 400)
            original_parent = existing['parent_id'] if existing is not None and not record else None
            for parent_id in (parent, original_parent):
                if parent_id is not None:
                    self.resolve(context, parent_id)
            replay = self.db.execute('SELECT * FROM office_workspace_page_commands WHERE scope=?', (scope,)).fetchone()
            if replay is None and profile is None and not patch_blocks:
                legacy = self.db.execute('SELECT * FROM office_workspace_page_requests WHERE scope=?', (legacy_key,)).fetchone()
                if legacy:
                    if legacy['digest'] != digest:
                        raise BrokerError('idempotency_conflict', 409)
                    result = self.get(context, legacy['page_id'])
                    self.db.execute('COMMIT')
                    return result
            if replay:
                if replay['digest'] != digest:
                    raise BrokerError('idempotency_conflict', 409)
                if replay['original_parent'] is not None:
                    self.resolve(context, replay['original_parent'])
                command_id, saved_id = replay['command_id'], replay['page_id']
                revision, collection_revision = replay['revision'], replay['collection_revision']
            else:
                if existing is not None and existing['revision'] != expected:
                    raise BrokerError('work_revision_conflict', 409)
                if existing is None and expected is not None and self.collection_revision(context, parent) != expected:
                    raise BrokerError('workspace_page_collection_conflict', 409)
                command_id = str(uuid4())
                databases = self.office.workspace_databases
                change = body
                if patch_blocks:
                    document = databases.record_entry(existing)['document'] if record else json.loads(existing['document'])
                    change = {'document': self.office.work_blocks.apply_operations(document, page_id, body['operations'])}
                collection_revision = None
                if record:
                    database = databases.owned(context, 'database', existing['database_id'])
                    saved_id, revision = databases.save_change(context, 'record', change, existing, database,
                                                               profile=profile, command_id=command_id, action=operation)
                else:
                    saved_id, revision, new_parent = self.save(context, change, existing, page_id)
                    if existing is None or new_parent != original_parent:
                        collection_revision = self.advance_collection(context, new_parent)
                        if existing is not None:
                            self.advance_collection(context, original_parent)
                    self.office.work_registry.audit(context, saved_id, 'workspace_page', operation, revision,
                                                    profile=profile, command_id=command_id)
                self.db.execute('INSERT INTO office_workspace_page_commands VALUES(?,?,?,?,?,?,?)',
                                (scope, digest, command_id, saved_id, revision, collection_revision, original_parent))
            result = self.get(context, saved_id)
            if record:
                result.pop('collection_revision')
            if result['item']['parent_id'] is not None:
                self.resolve(context, result['item']['parent_id'])
            result['command'] = {'id': command_id, 'revision': revision, 'replayed': replay is not None,
                                 'actor': {'user_id': context[2], 'profile_id': profile}}
            if collection_revision is not None:
                result['collection_revision'] = collection_revision
            self.db.execute('COMMIT')
        except Exception:
            self.db.execute('ROLLBACK')
            raise
        return result

    def save(self, context, body, existing, page_id):
        if existing is None:
            count = self.db.execute('SELECT COUNT(*) FROM office_workspace_pages WHERE organization=? AND agent=?',
                                    context[:2]).fetchone()[0]
            if count >= MAX_PAGES:
                raise BrokerError('work_limit', 429)

        saved_id = page_id or str(uuid4())
        parent_id = existing['parent_id'] if existing else None
        if 'parent_id' in body:
            parent_id = identifier(body['parent_id']) if body['parent_id'] is not None else None
            self.validate_parent(context, saved_id, parent_id)
        database_source_id = existing['database_source_id'] if existing else None
        if 'database_source_id' in body:
            database_source_id = body['database_source_id']
            if database_source_id is not None:
                self.office.workspace_databases.owned(context, 'database', database_source_id)
        title = text(body['title'], 160, required=True) if 'title' in body else existing['title']
        try:
            title.encode()
        except UnicodeError:
            raise BrokerError('invalid_change', 400) from None
        if existing is None or 'document' in body:
            value = self.office.work_blocks.workspace_document(context, saved_id, body.get('document'))
            serialized = json.dumps(value)
        else:
            serialized = existing['document']

        now = time.time()
        if existing is None:
            revision = 1
            self.db.execute('''INSERT INTO office_workspace_pages
                (id,organization,agent,parent_id,title,document,database_source_id,revision,created,updated) VALUES (?,?,?,?,?,?,?,?,?,?)''',
                (saved_id, *context[:2], parent_id, title, serialized, database_source_id, revision, now, now))
        else:
            revision = existing['revision'] + 1
            self.db.execute('''UPDATE office_workspace_pages SET title=?,parent_id=?,document=?,database_source_id=?,revision=?,updated=?
                WHERE id=? AND organization=? AND agent=?''', (title, parent_id, serialized, database_source_id, revision, now, saved_id, *context[:2]))
        if 'appearance' in body:
            style = appearance(body['appearance'])
            self.db.execute('UPDATE office_workspace_pages SET appearance=? WHERE id=?', (json.dumps(style), saved_id))
        return saved_id, revision, parent_id

    def rows(self, context, page_id, block_id, limit=50, offset=0):
        self.office.work_blocks.validate_rows_bounds(limit, offset)
        return self.office.work_blocks.document_rows(context, page_id, self.get(context, page_id)['item'], block_id, limit, offset, workspace=True)

    def request(self, operation, context, **kwargs):
        if operation == 'office_work_workspace_pages_list' and not kwargs:
            return self.list(context)
        if operation == 'office_work_workspace_pages_get' and set(kwargs) == {'page_id'}:
            return self.get(context, **kwargs)
        if operation == 'office_work_workspace_pages_create' and set(kwargs) == {'body'}:
            return self.mutate(context, **kwargs)
        if operation == 'office_work_workspace_pages_update' and set(kwargs) == {'page_id', 'body'}:
            return self.update(context, **kwargs)
        if operation == 'office_work_workspace_pages_patch_blocks' and set(kwargs) == {'page_id', 'body'}:
            return self.mutate(context, **kwargs, patch_blocks=True)
        if operation == 'office_work_workspace_pages_block_rows' and {'page_id', 'block_id'} <= set(kwargs) and not set(kwargs) - {'page_id', 'block_id', 'limit', 'offset'}:
            return self.rows(context, **kwargs)
        raise BrokerError('invalid_change', 400)
