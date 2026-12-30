"""Shared workspace documents with a scoped hierarchy independent of tasks."""
from collections import defaultdict
import hashlib
import json
import re
import time
from uuid import uuid4

from backend.office_view import iso
from backend.office_work import identifier, text
from backend.office_workspace_access import VISIBLE, live, require_compatible
from backend.operations import BrokerError
from backend.work_document import valid_emoji


MAX_PAGES = 500
MAX_PARENT_DEPTH = 8
CHANGE_FIELDS = {'title', 'parent_id', 'document', 'appearance', 'database_source_id'}
# Our own gallery, drawn by the panel (dist/workspace-appearance.js).
COVERS = {'mar', 'areia', 'noite', 'mata', 'ceu', 'uva', 'cinza', 'sol'}
PAGE_LINK = re.compile('"pageId": ?"([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})"')


# An icon of our inventory and its colour: "rocket_blue" (dist/workspace-icons.js).
ICON = re.compile('[a-z0-9-]{1,48}_(?:gray|brown|orange|yellow|green|blue|purple|pink|red)')
ICONS, PICTURES = ('emoji', 'icon', 'icon_file', 'notion_icon'), ('cover', 'cover_file', 'notion_cover')


def appearance(value, require_images):
    """The icon and the cover of a page: ours, or an image kept among its own files. `require_images` checks those."""
    if (not isinstance(value, dict) or set(value) - {*ICONS, *PICTURES, 'cover_y'}
            or any(sum(key in value for key in keys) > 1 for keys in (ICONS, PICTURES))):
        raise BrokerError('invalid_change', 400)
    if 'emoji' in value and not valid_emoji(value['emoji']):
        raise BrokerError('invalid_change', 400)
    if 'icon' in value and (not isinstance(value['icon'], str) or not ICON.fullmatch(value['icon'])):
        raise BrokerError('invalid_change', 400)
    if 'cover' in value and (not isinstance(value['cover'], str) or value['cover'] not in COVERS):
        raise BrokerError('invalid_change', 400)
    # Which part of a tall image shows, from the top to the bottom.
    if 'cover_y' in value and ('cover_file' not in value or type(value['cover_y']) is not int or not 0 <= value['cover_y'] <= 100):
        raise BrokerError('invalid_change', 400)
    if images := [identifier(value[key]) for key in ('cover_file', 'icon_file') if key in value]:
        require_images(images)
    for key, pattern in [('notion_icon', r'[a-z0-9-]{1,80}_[a-z]{1,16}'),
                         ('notion_cover', r'[a-zA-Z0-9_-]{1,120}\.(?:jpg|jpeg|png|webp)')]:
        if key in value and (not isinstance(value[key], str) or not re.fullmatch(pattern, value[key])):
            raise BrokerError('invalid_change', 400)
    return value


class OfficeWorkspacePages:
    def __init__(self, office):
        self.office, self.db = office, office.db
        self.access = office.workspace_access
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS office_workspace_pages (
                id TEXT PRIMARY KEY, organization TEXT NOT NULL, agent TEXT NOT NULL,
                parent_id TEXT, title TEXT NOT NULL, document TEXT NOT NULL, database_source_id TEXT,
                revision INTEGER NOT NULL, created REAL NOT NULL, updated REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS office_workspace_pages_scope
                ON office_workspace_pages(organization,agent,created,id);
            CREATE TABLE IF NOT EXISTS office_workspace_page_requests (
                scope TEXT PRIMARY KEY, digest TEXT NOT NULL, page_id TEXT NOT NULL);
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

    def summary(self, context, row):
        return self.entry(row) | self.access.metadata(context, self.access.get('page', row['id']))

    def list(self, context):
        """Every page in the order people gave, with the home of the company and what this person keeps at hand."""
        rows = self.db.execute('''SELECT page.id,page.parent_id,page.title,page.revision,page.created,
                   page.updated,page.appearance,page.database_source_id,place.position FROM office_workspace_pages page
            LEFT JOIN office_workspace_access acl ON acl.kind='page' AND acl.id=page.id
            LEFT JOIN office_workspace_order place ON place.organization=page.organization AND place.agent=page.agent
              AND place.scope=coalesce(page.parent_id,'pages') AND place.item_id=page.id
            WHERE page.organization=? AND page.agent=? AND ''' + VISIBLE + ' AND ' + live('page') + '''
            ORDER BY place.position IS NULL,place.position,page.created,page.id LIMIT ?''', (*context, MAX_PAGES)).fetchall()
        library = self.office.workspace_library
        rows = self.arranged(rows, self.linked({row['parent_id'] for row in rows if row['parent_id'] is not None}))
        return {'pages': [self.summary(context, row) for row in rows], 'home_id': library.home_id(context), 'favorites': library.favorites(context)}

    def linked(self, parent_ids):
        """Where the text of each of these pages and records names the ones inside it."""
        found, ids = {}, json.dumps(sorted(parent_ids))
        for row in self.db.execute('''SELECT id,document FROM office_workspace_pages WHERE id IN (SELECT value FROM json_each(?))
                UNION ALL SELECT record_id,document FROM office_workspace_record_documents
                WHERE record_id IN (SELECT value FROM json_each(?))''', (ids, ids)):
            for page_id in PAGE_LINK.findall(row['document']):
                found.setdefault((row['id'], page_id), len(found))
        return found

    @staticmethod
    def arranged(rows, linked):
        """The order people gave; where nobody gave one, the pages follow the text of the page above, and then their age."""
        return sorted(rows, key=lambda row: (row['position'] is None,
                                             linked.get((row['parent_id'], row['id']), len(linked)) if row['position'] is None else row['position']))

    def find(self, context, page_id):
        return self.db.execute('''SELECT page.* FROM office_workspace_pages page
            LEFT JOIN office_workspace_access acl ON acl.kind='page' AND acl.id=page.id
            WHERE page.id=? AND page.organization=? AND page.agent=? AND ''' + VISIBLE + ' AND ' + live('page'),
            (identifier(page_id), *context)).fetchone()

    def owned(self, context, page_id):
        row = self.find(context, page_id)
        if row is None:
            raise BrokerError('not_found', 404)
        return row

    def resolve(self, context, page_id):
        row = self.find(context, page_id)
        if row is not None:
            return row, False
        return self.office.workspace_databases.owned(context, 'record', page_id), True

    def get(self, context, page_id):
        row, record = self.resolve(context, page_id)
        if record:
            return {'item': self.office.workspace_databases.record_entry(context, row) | {'parent_id': None}}
        return {'item': self.summary(context, row) | {'document': json.loads(row['document'])}}

    def access_to(self, context, page_id):
        row, record = self.resolve(context, page_id)
        return self.access.get('record' if record else 'page', row['id'])

    def update(self, context, page_id, body):
        row, record = self.resolve(context, page_id)
        if record:
            result = self.office.workspace_databases.mutate(context, 'record', body, row['database_id'], row['id'])
            return {'item': result['item'] | {'parent_id': None}}
        return self.mutate(context, body, page_id=page_id)

    def validate_parent(self, context, page_id, parent_id):
        parents = {row['id']: row['parent_id'] for row in self.db.execute(
            'SELECT id,parent_id FROM office_workspace_pages page WHERE organization=? AND agent=? AND ' + live('page'), context[:2])}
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

    def mutate(self, context, body, page_id=None):
        if not isinstance(body, dict):
            raise BrokerError('invalid_change', 400)
        if page_id is None:
            if set(body) - (CHANGE_FIELDS | {'idempotency_key', 'access'}) or 'title' not in body:
                raise BrokerError('invalid_change', 400)
        else:
            identifier(page_id)
            expected = body.get('expected_revision')
            if (set(body) - (CHANGE_FIELDS | {'expected_revision', 'idempotency_key', 'transfer'}) or not CHANGE_FIELDS & set(body)
                    or 'transfer' in body and body.get('document') is None
                    or type(expected) is not int or expected < 1):
                raise BrokerError('invalid_change', 400)

        key = ':'.join((*context, identifier(body.get('idempotency_key'))))
        digest = hashlib.sha256(json.dumps({'target': page_id, 'body': body}, sort_keys=True).encode()).hexdigest()
        self.db.execute('BEGIN IMMEDIATE')
        try:
            replay = self.db.execute('SELECT * FROM office_workspace_page_requests WHERE scope=?', (key,)).fetchone()
            if replay:
                if replay['digest'] != digest:
                    raise BrokerError('idempotency_conflict', 409)
                saved_id = replay['page_id']
            else:
                saved_id = self.save(context, body, page_id)
                if 'transfer' in body:
                    self.transfer(context, saved_id, body['transfer'])
                self.db.execute('INSERT INTO office_workspace_page_requests VALUES(?,?,?)', (key, digest, saved_id))
            result = self.get(context, saved_id)
            self.db.execute('COMMIT')
        except Exception:
            self.db.execute('ROLLBACK')
            raise
        return result

    def transfer(self, context, page_id, value):
        """The other half of blocks that change pages, in the same transaction: the document of this page is already without them
        (or with them back). `blocks` go to the end of the other page; `block_ids` leave it."""
        if not isinstance(value, dict) or set(value) not in ({'page_id', 'blocks'}, {'page_id', 'block_ids'}):
            raise BrokerError('invalid_change', 400)
        moved = value.get('blocks', value.get('block_ids'))
        if not isinstance(moved, list) or not 1 <= len(moved) <= 1000 or identifier(value['page_id']) == page_id:
            raise BrokerError('invalid_change', 400)
        other = self.owned(context, value['page_id'])
        document = json.loads(other['document'])
        content = document['content']
        if 'blocks' in value:
            last = content[-1]
            # The empty line that closes a page stays the last one.
            blank = last['type'] == 'paragraph' and not last.get('content')
            content[len(content) - blank:len(content) - blank] = moved
        else:
            wanted = {identifier(block_id) for block_id in moved}
            document['content'] = [block for block in content if block.get('attrs', {}).get('blockId') not in wanted]
            if len(content) - len(document['content']) != len(wanted):
                raise BrokerError('work_block_not_found', 409)
            document['content'] = document['content'] or [{'type': 'paragraph'}]
        self.save(context, {'document': document, 'expected_revision': other['revision']}, other['id'])

    def save(self, context, body, page_id):
        existing = self.owned(context, page_id) if page_id is not None else None
        if existing is not None and existing['revision'] != body['expected_revision']:
            raise BrokerError('work_revision_conflict', 409)
        if existing is None:
            count = self.db.execute('SELECT COUNT(*) FROM office_workspace_pages page WHERE organization=? AND agent=? AND ' + live('page'),
                                    context[:2]).fetchone()[0]
            if count >= MAX_PAGES:
                raise BrokerError('work_limit', 429)

        saved_id = page_id or str(uuid4())
        parent_id = existing['parent_id'] if existing else None
        if 'parent_id' in body:
            parent_id = identifier(body['parent_id']) if body['parent_id'] is not None else None
        parent_access = self.access_to(context, parent_id) if parent_id is not None else None
        if existing is None:
            self.access.require_edit(context, parent_access)
            access = self.access.for_create(context, body, parent_access)
        else:
            access = self.access.get('page', page_id)
            self.access.require_edit(context, access)
            require_compatible(access, parent_access, edit=True)
        if 'parent_id' in body:
            self.validate_parent(context, saved_id, parent_id)
        database_source_id = existing['database_source_id'] if existing else None
        if 'database_source_id' in body:
            database_source_id = body['database_source_id']
            if database_source_id is not None:
                source = self.office.workspace_databases.owned(context, 'database', database_source_id)
                require_compatible(access, self.access.get('database', source['id']))
        title = text(body['title'], 160, required=True) if 'title' in body else existing['title']
        try:
            title.encode()
        except UnicodeError:
            raise BrokerError('invalid_change', 400) from None
        if existing is None or 'document' in body:
            value = self.office.work_blocks.workspace_document(context, saved_id, body.get('document'), access=access,
                                                               previous=json.loads(existing['document']) if existing else None)
            serialized = json.dumps(value)
        else:
            serialized = existing['document']

        now = time.time()
        if existing is None:
            revision = 1
            self.db.execute('''INSERT INTO office_workspace_pages
                (id,organization,agent,parent_id,title,document,database_source_id,revision,created,updated) VALUES (?,?,?,?,?,?,?,?,?,?)''',
                (saved_id, *context[:2], parent_id, title, serialized, database_source_id, revision, now, now))
            self.access.add('page', saved_id, access)
        else:
            revision = existing['revision'] + 1
            self.db.execute('''UPDATE office_workspace_pages SET title=?,parent_id=?,document=?,database_source_id=?,revision=?,updated=?
                WHERE id=? AND organization=? AND agent=?''', (title, parent_id, serialized, database_source_id, revision, now, saved_id, *context[:2]))
        if 'appearance' in body:
            style = appearance(body['appearance'], lambda images: self.office.workspace_files.require_images(context, saved_id, images))
            self.db.execute('UPDATE office_workspace_pages SET appearance=? WHERE id=?', (json.dumps(style), saved_id))
        self.office.work_registry.audit(context, saved_id, 'workspace_page', 'update' if existing else 'create', revision)
        return saved_id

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
        if operation == 'office_work_workspace_pages_block_rows' and {'page_id', 'block_id'} <= set(kwargs) and not set(kwargs) - {'page_id', 'block_id', 'limit', 'offset'}:
            return self.rows(context, **kwargs)
        raise BrokerError('invalid_change', 400)
