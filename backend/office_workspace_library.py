"""What surrounds the pages and bases of the workspace: the home of the company, favorites, the order people give, copies,
who sees each item, the trash and the search.

The trash only hides: nothing here deletes, and what comes back is what went. Every table is an addition, so an earlier
version of the panel ignores them: there, what is in the trash simply shows again.
"""
from contextlib import contextmanager
import hashlib
import json
import re
import time
from uuid import uuid4

from backend.office_view import iso
from backend.office_work import identifier, text
from backend.office_work_cards import plain
from backend.office_workspace_access import VISIBLE, WorkspaceAccess, live, require_compatible
from backend.office_workspace_databases import LIMITS, VISIBLE_ITEMS
from backend.office_workspace_pages import MAX_PAGES
from backend.operations import BrokerError
from backend.work_document import block_index, plain_text

PREFIX = 'office_work_workspace_library_'
KINDS = ('page', 'record', 'database', 'view')
MAX_FAVORITES = 100
MAX_TRASH = 200
MAX_FOUND = 20
# How much text one search opens, newest first, after looking at every title.
MAX_SCAN, OPEN_COST = 2_000_000, 200
SNIPPET = 120
STANDS_FOR = re.compile(r'\[(?:Visualização vinculada de tarefas|Página vinculada|PDF anexado à tarefa|Marcador de site|Imagem)\]')
UUIDS = re.compile('[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}')


def snippet(value, wanted):
    """The stretch of a text where the first of the words shows up, or nothing."""
    folded, origin = [], []
    for index, char in enumerate(value):
        for piece in plain(char):
            folded.append(piece)
            origin.append(index)
    folded = ''.join(folded)
    places = [place for word in wanted if (place := folded.find(word)) >= 0]
    if not places:
        return ''
    middle = origin[min(places)]
    start = max(0, middle - SNIPPET // 3)
    start = value.find(' ', start, middle) + 1 or start if start else 0
    piece = ' '.join(value[start:start + SNIPPET].split())
    return ('… ' if start else '') + piece + (' …' if start + SNIPPET < len(value) else '')


class OfficeWorkspaceLibrary:
    def __init__(self, office):
        self.office, self.db = office, office.db
        self.access, self.pages, self.databases = office.workspace_access, office.workspace_pages, office.workspace_databases
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS office_workspace_trash (
                id TEXT PRIMARY KEY, kind TEXT NOT NULL, organization TEXT NOT NULL, agent TEXT NOT NULL,
                root_id TEXT NOT NULL, actor TEXT NOT NULL, deleted REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS office_workspace_trash_root ON office_workspace_trash(organization,agent,root_id);
            CREATE TABLE IF NOT EXISTS office_workspace_home (
                organization TEXT NOT NULL, agent TEXT NOT NULL, page_id TEXT NOT NULL, PRIMARY KEY(organization,agent));
            CREATE TABLE IF NOT EXISTS office_workspace_order (
                organization TEXT NOT NULL, agent TEXT NOT NULL, scope TEXT NOT NULL, item_id TEXT NOT NULL,
                position INTEGER NOT NULL, PRIMARY KEY(organization,agent,scope,item_id));
            CREATE TABLE IF NOT EXISTS office_workspace_favorites (
                organization TEXT NOT NULL, agent TEXT NOT NULL, actor TEXT NOT NULL, item_id TEXT NOT NULL,
                kind TEXT NOT NULL, created REAL NOT NULL, PRIMARY KEY(organization,agent,actor,item_id));
            CREATE TABLE IF NOT EXISTS office_workspace_library_requests (
                scope TEXT PRIMARY KEY, digest TEXT NOT NULL, item_id TEXT NOT NULL);
            CREATE INDEX IF NOT EXISTS office_workspace_pages_parent ON office_workspace_pages(parent_id);
        ''')

    @contextmanager
    def changing(self):
        self.db.execute('BEGIN IMMEDIATE')
        try:
            yield
            self.db.execute('COMMIT')
        except Exception:
            self.db.execute('ROLLBACK')
            raise

    # One item, whatever it is.

    @staticmethod
    def target(body, *more, kinds=KINDS):
        if not isinstance(body, dict) or set(body) != {'kind', 'id', *more} or body['kind'] not in kinds:
            raise BrokerError('invalid_change', 400)
        return body['kind'], identifier(body['id'])

    def find(self, context, kind, item_id):
        return self.pages.find(context, item_id) if kind == 'page' else self.databases.find(context, kind, item_id)

    def owned(self, context, kind, item_id):
        row = self.find(context, kind, item_id)
        if row is None:
            raise BrokerError('not_found', 404)
        return row

    def saved(self, context, kind, item_id):
        """The row of an item in the trash or out of it, whoever may see it."""
        if kind == 'page':
            return self.db.execute('SELECT * FROM office_workspace_pages WHERE id=? AND organization=? AND agent=?',
                                   (item_id, *context[:2])).fetchone()
        return self.db.execute('SELECT * FROM office_workspace_database_items WHERE id=? AND kind=? AND organization=? AND agent=?',
                               (item_id, kind, *context[:2])).fetchone()

    def named(self, kind, row):
        """What a list shows of an item."""
        if kind == 'page':
            title, style = row['title'], json.loads(row['appearance'])
        else:
            data = json.loads(row['data'])
            title, style = data['title' if kind == 'record' else 'name'], data.get('appearance')
        place = {'database_id': row['database_id']} if kind in ('record', 'view') else {}
        return {'kind': kind, 'id': row['id'], 'title': title} | place | ({'appearance': style} if style else {})

    def audit(self, context, kind, item_id, action):
        self.office.work_registry.audit(context, item_id, 'workspace_' + kind, action, self.saved(context, kind, item_id)['revision'])

    def tree(self, kind, item_id):
        """An item and everything that goes along with it, the ones above first."""
        found, roots = [(kind, item_id)], [item_id]
        if kind == 'database':
            inside = self.db.execute('''SELECT kind,id FROM office_workspace_database_items
                WHERE database_id=? ORDER BY kind DESC,created,id''', (item_id,)).fetchall()
            found += [(row['kind'], row['id']) for row in inside]
            roots = [row['id'] for row in inside if row['kind'] == 'record']
        if kind != 'view':
            found += [('page', row['id']) for row in self.db.execute('''WITH RECURSIVE tree(id,depth) AS (
                  SELECT value,0 FROM json_each(?)
                  UNION SELECT page.id,tree.depth+1 FROM tree JOIN office_workspace_pages page ON page.parent_id=tree.id WHERE tree.depth<32)
                SELECT id FROM tree WHERE depth>0 ORDER BY depth,id''', (json.dumps(roots),))]
        return found

    def require_edit(self, context, kind, row):
        self.access.require_edit(context, self.access.get('database', row['database_id']) if kind == 'view' else self.access.get(kind, row['id']))

    # Home.

    def home_id(self, context):
        """The page that opens first. In the trash, or no longer for the whole company, it is not a home."""
        row = self.db.execute('''SELECT page.id FROM office_workspace_home home JOIN office_workspace_pages page ON page.id=home.page_id
            LEFT JOIN office_workspace_access acl ON acl.kind='page' AND acl.id=page.id
            WHERE home.organization=? AND home.agent=? AND acl.id IS NULL AND ''' + live('page'), context[:2]).fetchone()
        return row['id'] if row is not None else None

    def called(self, context, name):
        """A page of the whole company that already carries its name, as an imported home does."""
        name = plain(name)
        names = [name, f'{name} workspace', f'workspace {name}', f'{name} home', f'home {name}', 'home']
        found = [(names.index(title), order, row['id']) for order, row in enumerate(self.db.execute(
            '''SELECT page.id,page.title FROM office_workspace_pages page
               LEFT JOIN office_workspace_access acl ON acl.kind='page' AND acl.id=page.id
               WHERE page.organization=? AND page.agent=? AND page.parent_id IS NULL AND acl.id IS NULL AND ''' + live('page') + '''
               ORDER BY page.created,page.id''', context[:2])) if (title := plain(row['title'])) in names]
        return min(found)[2] if found else None

    def home(self, context, body):
        """Chooses the home, or makes sure there is one: the page with the name of the company, or a new empty one."""
        if not isinstance(body, dict) or set(body) not in ({'page_id'}, {'name'}):
            raise BrokerError('invalid_change', 400)
        with self.changing():
            if 'page_id' in body:
                page_id = self.pages.owned(context, body['page_id'])['id']
                if self.access.get('page', page_id) is not None:
                    raise BrokerError('workspace_home_shared', 409)
            else:
                name = text(body['name'], 120, required=True)
                page_id = self.home_id(context) or self.called(context, name) or self.pages.save(context, {'title': name}, None)
            if page_id != self.home_id(context):
                self.db.execute('''INSERT INTO office_workspace_home VALUES(?,?,?)
                    ON CONFLICT(organization,agent) DO UPDATE SET page_id=excluded.page_id''', (*context[:2], page_id))
                self.audit(context, 'page', page_id, 'home')
        return self.pages.get(context, page_id)

    # Favorites and the order people give.

    def favorites(self, context):
        """What this person keeps at hand, in their own order, among what still exists for them."""
        rows = self.db.execute('''SELECT favorite.kind,favorite.item_id FROM office_workspace_favorites favorite
            LEFT JOIN office_workspace_order place ON place.organization=favorite.organization AND place.agent=favorite.agent
              AND place.scope=? AND place.item_id=favorite.item_id
            WHERE favorite.organization=? AND favorite.agent=? AND favorite.actor=?
            ORDER BY place.position IS NULL,place.position,favorite.created,favorite.item_id''', ('favorites:' + context[2], *context)).fetchall()
        return [self.named(row['kind'], item) for row in rows if (item := self.find(context, row['kind'], row['item_id'])) is not None]

    def favorite(self, context, body):
        kind, item_id = self.target(body, 'favorite', kinds=('page', 'record', 'database'))
        if type(body['favorite']) is not bool:
            raise BrokerError('invalid_change', 400)
        with self.changing():
            self.db.execute('DELETE FROM office_workspace_favorites WHERE organization=? AND agent=? AND actor=? AND item_id=?', (*context, item_id))
            if body['favorite']:
                self.owned(context, kind, item_id)
                if self.db.execute('SELECT count(*) FROM office_workspace_favorites WHERE organization=? AND agent=? AND actor=?',
                                   context).fetchone()[0] >= MAX_FAVORITES:
                    raise BrokerError('work_limit', 429)
                self.db.execute('INSERT INTO office_workspace_favorites VALUES(?,?,?,?,?,?)', (*context, item_id, kind, time.time()))
        return {'favorites': self.favorites(context)}

    def ordered(self, context, scope):
        """Every item of one place in its order, also what is in the trash: it comes back to where it was."""
        rows, params = {
            'pages': ('SELECT id,created FROM office_workspace_pages WHERE organization=? AND agent=? AND parent_id IS NULL', context[:2]),
            'databases': ("SELECT id,created FROM office_workspace_database_items WHERE organization=? AND agent=? AND kind='database'", context[:2]),
            'favorites': ('SELECT item_id AS id,created FROM office_workspace_favorites WHERE organization=? AND agent=? AND actor=?', context),
        }.get(scope, (None, None))
        name, linked = f'favorites:{context[2]}' if scope == 'favorites' else scope, {}
        if rows is None:
            item_id = identifier(scope)
            if row := self.databases.find(context, 'view', item_id) or self.databases.find(context, 'database', item_id):
                # The records of a base, in the order of one of its views or of the base itself.
                base = row['database_id'] or row['id']
                self.require_edit(context, row['kind'], row)
                rows, params = "SELECT id,created FROM office_workspace_database_items WHERE kind='record' AND database_id=?", (base,)
            else:
                self.access.require_edit(context, self.pages.access_to(context, item_id))
                rows, params, linked = 'SELECT id,created FROM office_workspace_pages WHERE parent_id=?', (item_id,), self.pages.linked({item_id})
        found = self.db.execute(f'''SELECT item.id,place.position,? AS parent_id FROM ({rows}) item LEFT JOIN office_workspace_order place
            ON place.organization=? AND place.agent=? AND place.scope=? AND place.item_id=item.id
            ORDER BY place.position IS NULL,place.position,item.created,item.id''', (scope, *params, *context[:2], name)).fetchall()
        return name, [row['id'] for row in self.pages.arranged(found, linked)]

    def place(self, context, scope, item_id, *, before=None, after=None):
        name, ids = self.ordered(context, scope)
        beside = before if before is not None else after
        if item_id not in ids or beside is not None and beside not in ids:
            raise BrokerError('not_found', 404)
        if beside != item_id:
            ids.remove(item_id)
            ids.insert(len(ids) if beside is None else ids.index(beside) + (before is None), item_id)
        self.db.execute('DELETE FROM office_workspace_order WHERE organization=? AND agent=? AND scope=?', (*context[:2], name))
        self.db.executemany('INSERT INTO office_workspace_order VALUES(?,?,?,?,?)',
                            [(*context[:2], name, each, position) for position, each in enumerate(ids)])

    def arrange(self, context, body):
        """Puts an item right before or after another one of the same place; before none is the end."""
        if not isinstance(body, dict) or set(body) not in ({'scope', 'id', 'before'}, {'scope', 'id', 'after'}) or not isinstance(body['scope'], str):
            raise BrokerError('invalid_change', 400)
        beside = {key: identifier(body[key]) for key in ('before', 'after') if body.get(key) is not None}
        if 'after' in body and not beside:
            raise BrokerError('invalid_change', 400)
        with self.changing():
            self.place(context, body['scope'], identifier(body['id']), **beside)
        return {'arranged': True}

    # The trash.

    def gone(self, context, item_id):
        """How an item is in the trash, for who may see it."""
        row = self.db.execute('SELECT * FROM office_workspace_trash WHERE id=? AND organization=? AND agent=?', (item_id, *context[:2])).fetchone()
        return row if row is not None and self.access.can_read(context, self.access.get(row['kind'], item_id)) else None

    def missing(self, context, kind, item_id):
        """Why an item cannot be shown. Who may not see it learns only that it is restricted: no title, owner or date."""
        kinds = ('page', 'record') if kind == 'page' else (kind,)
        if kind != 'task' and any(self.saved(context, each, item_id) is not None for each in kinds):
            return 'trashed' if self.gone(context, item_id) else 'restricted'
        return 'missing'

    def trash(self, context):
        """What was thrown away, once each: what went along is only counted."""
        rows = self.db.execute('''SELECT gone.*,(SELECT count(*) FROM office_workspace_trash along WHERE along.root_id=gone.id AND along.id<>gone.id
                AND along.organization=gone.organization AND along.agent=gone.agent AND along.kind='page'
                AND EXISTS (SELECT 1 FROM (SELECT along.id) page LEFT JOIN office_workspace_access acl ON acl.kind='page' AND acl.id=page.id
                    WHERE ''' + VISIBLE + ''')) AS pages
            FROM office_workspace_trash gone WHERE gone.organization=? AND gone.agent=? AND gone.id=gone.root_id
            ORDER BY gone.deleted DESC,gone.id''', (context[2], *context[:2])).fetchall()
        found = []
        for row in rows:
            access = self.access.get(row['kind'], row['id'])
            if not self.access.can_read(context, access):
                continue
            if len(found) == MAX_TRASH:
                break
            item = self.saved(context, row['kind'], row['id'])
            entry = self.named(row['kind'], item) | {'deleted_at': iso(row['deleted']), 'deleted_by': row['actor'], 'pages': row['pages'],
                                                    'can_edit': access is None or context[2] in access.editors}
            if 'database_id' in entry:
                entry['database'] = self.named('database', self.saved(context, 'database', item['database_id']))['title']
            found.append(entry)
        return {'items': found}

    def discard(self, context, body):
        kind, item_id = self.target(body)
        with self.changing():
            row = self.find(context, kind, item_id)
            if row is None:
                # The same request again, as after a lost answer.
                if self.gone(context, item_id) is None:
                    raise BrokerError('not_found', 404)
                return self.thrown(context, kind, item_id)
            self.require_edit(context, kind, row)
            along = self.tree(kind, item_id)
            if self.home_id(context) in {each for _, each in along}:
                raise BrokerError('workspace_home_required', 409)
            now = time.time()
            # What was already in the trash stays there on its own when this one comes back.
            self.db.executemany('INSERT OR IGNORE INTO office_workspace_trash VALUES(?,?,?,?,?,?,?)',
                                [(each, each_kind, *context[:2], item_id, context[2], now) for each_kind, each in along])
            self.audit(context, kind, item_id, 'trash')
        return self.thrown(context, kind, item_id)

    def thrown(self, context, kind, item_id):
        return {'item': self.named(kind, self.saved(context, kind, item_id))}

    def restore(self, context, body):
        kind, item_id = self.target(body)
        with self.changing():
            gone = self.gone(context, item_id)
            if gone is not None:
                row = self.saved(context, kind, item_id)
                if row is None:
                    raise BrokerError('invalid_change', 400)
                self.require_edit(context, kind, row)
                self.bring_back(context, kind, row, gone['root_id'])
                self.audit(context, kind, item_id, 'restore')
            row = self.owned(context, kind, item_id)
        return {'item': self.named(kind, row)}

    def bring_back(self, context, kind, row, root_id):
        if kind in ('record', 'view') and self.databases.find(context, 'database', row['database_id']) is None:
            raise BrokerError('workspace_restore_base', 409)
        along = [each for _, each in self.tree(kind, row['id'])]
        self.db.execute('DELETE FROM office_workspace_trash WHERE root_id=? AND id IN (SELECT value FROM json_each(?))', (root_id, json.dumps(along)))
        if kind == 'page' and row['parent_id'] is not None:
            try:
                self.pages.access_to(context, row['parent_id'])
                self.pages.validate_parent(context, row['id'], row['parent_id'])
            except BrokerError:
                # The page above is still in the trash, or has no room this deep anymore.
                self.db.execute('UPDATE office_workspace_pages SET parent_id=NULL WHERE id=?', (row['id'],))
        elif kind in ('record', 'view'):
            self.databases.mend(context, row)
        self.room(context)

    def room(self, context):
        """The limits count what is out of the trash. They hold for what comes back and for copies too."""
        used = self.db.execute('SELECT count(*) FROM office_workspace_pages page WHERE organization=? AND agent=? AND ' + live('page'), context[:2]).fetchone()[0]
        most = self.db.execute('''SELECT kind,count(*) AS used FROM office_workspace_database_items item WHERE organization=? AND agent=? AND '''
                               + live('item') + ' GROUP BY kind,database_id', context[:2]).fetchall()
        if used > MAX_PAGES or any(row['used'] > LIMITS[row['kind']] for row in most):
            raise BrokerError('work_limit', 429)
        self.databases.require_catalog_room(context)

    # Copies.

    def duplicate(self, context, body):
        """A copy of what this person sees of an item, with everything inside, right beside the original."""
        kind, item_id = self.target(body, 'idempotency_key')
        key = ':'.join((*context, identifier(body['idempotency_key'])))
        digest = hashlib.sha256(json.dumps(['duplicate', kind, item_id]).encode()).hexdigest()
        with self.changing():
            replay = self.db.execute('SELECT * FROM office_workspace_library_requests WHERE scope=?', (key,)).fetchone()
            if replay is not None and replay['digest'] != digest:
                raise BrokerError('idempotency_conflict', 409)
            if replay is None:
                saved_id = self.copy(context, kind, self.owned(context, kind, item_id))
                self.db.execute('INSERT INTO office_workspace_library_requests VALUES(?,?,?)', (key, digest, saved_id))
            else:
                saved_id = replay['item_id']
            row = self.owned(context, kind, saved_id)
        return {'item': self.named(kind, row)}

    def copy(self, context, kind, row):
        if kind == 'page':
            above = row['parent_id']
            self.access.require_edit(context, self.pages.access_to(context, above) if above is not None else None)
        elif kind != 'database':
            above = row['database_id']
            self.access.require_edit(context, self.access.get('database', above))
        kinds = {each: each_kind for each_kind, each in self.tree(kind, row['id'])}
        # What this person may not see is not copied, nor what is in the trash.
        rows = {each: found for each, each_kind in kinds.items() if (found := self.find(context, each_kind, each)) is not None}
        names, now = {each: str(uuid4()) for each in rows}, time.time()
        renamed = lambda value: UUIDS.sub(lambda found: names.get(found[0], found[0]), value)  # noqa: E731
        documents = {}
        for each, found in rows.items():
            if kinds[each] == 'page':
                documents[each], style = found['document'], found['appearance']
            elif kinds[each] == 'record':
                saved = self.db.execute('SELECT document FROM office_workspace_record_documents WHERE record_id=?', (each,)).fetchone()
                documents[each], style = saved['document'] if saved is not None else 'null', found['data']
            else:
                continue
            document = json.loads(documents[each])
            names |= {block: str(uuid4()) for block in block_index(document)} if document else {}
            names |= self.office.workspace_files.copy(context, each, names[each], set(UUIDS.findall(documents[each] + style)))
        title = lambda value: ('Cópia de ' + value)[:160]  # noqa: E731
        for index, (each, found) in enumerate(rows.items()):
            each_kind, created, access = kinds[each], now + index / 1e6, self.access.get(kinds[each], each)
            if each_kind == 'page':
                self.db.execute('''INSERT INTO office_workspace_pages
                    (id,organization,agent,parent_id,title,document,database_source_id,revision,created,updated,appearance) VALUES(?,?,?,?,?,?,?,1,?,?,?)''',
                    (names[each], *context[:2], names.get(found['parent_id'], found['parent_id']), title(found['title']) if each == row['id'] else found['title'],
                     renamed(found['document']), names.get(found['database_source_id'], found['database_source_id']), created, created, renamed(found['appearance'])))
            else:
                data = json.loads(renamed(found['data']))
                if each == row['id']:
                    label = 'title' if each_kind == 'record' else 'name'
                    data[label] = title(data[label])
                self.db.execute('''INSERT INTO office_workspace_database_items
                    (id,organization,agent,kind,database_id,data,revision,created,updated) VALUES(?,?,?,?,?,?,1,?,?)''',
                    (names[each], *context[:2], each_kind, names.get(found['database_id'], found['database_id']), json.dumps(data, sort_keys=True), created, created))
                if documents.get(each, 'null') != 'null':
                    self.db.execute('INSERT INTO office_workspace_record_documents VALUES(?,?)', (names[each], renamed(documents[each])))
            if access is not None:
                # Whoever makes the copy can change it.
                self.access.add(each_kind, names[each], WorkspaceAccess(access.readers, access.editors | {context[2]}))
            self.audit(context, each_kind, names[each], 'create')
        self.room(context)
        arranged = self.db.execute('SELECT scope,item_id,position FROM office_workspace_order WHERE organization=? AND agent=?', context[:2]).fetchall()
        # What was in order inside the original is in the same order inside the copy. The records of a copied view are the same ones.
        self.db.executemany('INSERT INTO office_workspace_order VALUES(?,?,?,?,?)', [
            (*context[:2], names[place['scope']], names.get(place['item_id'], place['item_id']), place['position']) for place in arranged
            if place['scope'] in names and (place['item_id'] in names or kind == 'view')])
        if kind == 'record':
            for place in arranged:
                if place['item_id'] == row['id'] and not place['scope'].startswith('favorites:'):
                    self.place(context, place['scope'], names[row['id']], after=row['id'])
        elif kind != 'view':
            self.place(context, 'databases' if kind == 'database' else above or 'pages', names[row['id']], after=row['id'])
        return names[row['id']]

    # Who sees each item.

    def author(self, kind, item_id):
        row = self.db.execute("SELECT actor FROM office_work_audit WHERE entity_id=? AND kind=? AND action='create' ORDER BY created LIMIT 1",
                              (item_id, 'workspace_' + kind)).fetchone()
        return row['actor'] if row is not None else None

    def limit(self, context, kind, row):
        """The audience of the place where an item is: nobody outside it can see the item."""
        if kind == 'page':
            return self.pages.access_to(context, row['parent_id']) if row['parent_id'] is not None else None
        return self.access.get('database', row['database_id']) if kind == 'record' else None

    def may_change(self, context, kind, item_id, owner):
        """Closing to some what everyone sees takes it from the others: only who made it, or the owner of the company, does it."""
        access = self.access.get(kind, item_id)
        return context[2] in access.editors if access is not None else owner or self.author(kind, item_id) == context[2]

    def audience(self, context, kind, item_id, owner=False):
        row, access = self.owned(context, kind, item_id), self.access.get(kind, item_id)
        limit = self.limit(context, kind, row)
        # Only what this person sees is counted, and apart the pages of other people, which do not follow a closing.
        tree, inside, others = self.tree(kind, item_id), 0, 0
        follow = {each for each_kind, each in tree if each_kind != 'page'} | {item_id}
        for each_kind, each in tree[1:]:
            if each_kind == 'page' and (page := self.pages.find(context, each)) is not None:
                # What is under a page that stays out stays out with it.
                if page['parent_id'] in follow and self.may_change(context, 'page', each, owner):
                    follow.add(each)
                    inside += 1
                else:
                    others += 1
        return {'access': access.value() if access is not None else None, 'limit': limit.value() if limit is not None else None,
                'can_change': kind in ('page', 'database') and self.may_change(context, kind, item_id, owner),
                'home': kind == 'page' and item_id == self.home_id(context), 'pages': inside, 'others': others}

    def share(self, context, body, owner=False):
        """Changes who sees an item. What is inside follows: whoever had the same keeps having the same, and nobody gains what was closed to them."""
        kind, item_id = self.target(body, 'access', kinds=('page', 'database'))
        access = WorkspaceAccess.parse(body['access']) if body['access'] is not None else None
        with self.changing():
            row, before = self.owned(context, kind, item_id), self.access.get(kind, item_id)
            self.access.require_edit(context, before)
            apart = 0
            if access != before:
                if not self.may_change(context, kind, item_id, owner):
                    raise BrokerError('workspace_access_not_yours', 403)
                if access is not None and context[2] not in access.editors:
                    raise BrokerError('workspace_access_conflict', 409)
                if access is not None and self.home_id(context) in {each for _, each in self.tree(kind, item_id)}:
                    raise BrokerError('workspace_home_shared', 409)
                try:
                    require_compatible(access, self.limit(context, kind, row), edit=True)
                except BrokerError:
                    raise BrokerError('workspace_access_above', 409) from None
                self.access.change(kind, item_id, access)
                apart = self.settle(context, item_id, before, access, owner) if kind == 'page' else self.settle_base(context, item_id, before, access, owner)
                self.audit(context, kind, item_id, 'share')
        return {'item': self.named(kind, self.owned(context, kind, item_id)), 'apart': apart} | self.audience(context, kind, item_id, owner)

    def settle(self, context, parent_id, before, access, owner):
        """The pages under an item whose audience changed, also the ones in the trash. Returns how many left, with who still has them."""
        apart = 0
        for child in self.db.execute('SELECT id FROM office_workspace_pages WHERE parent_id=?', (parent_id,)).fetchall():
            own = self.access.get('page', child['id'])
            follows = access if own == before else own.within(access) if own is not None else access
            closes = access is not None and own != follows and (own is None or follows is None or own.within(follows) != own)
            if closes and (follows is None or not self.may_change(context, 'page', child['id'], owner)):
                # It belongs to people who are no longer here, or closing it is not up to this person: it goes on as it was, outside.
                self.db.execute('UPDATE office_workspace_pages SET parent_id=NULL WHERE id=?', (child['id'],))
                # In the trash with a page above, it is now there on its own: that page does not bring it back anymore.
                self.db.execute('''UPDATE office_workspace_trash SET root_id=? WHERE root_id=(SELECT root_id FROM office_workspace_trash WHERE id=?)
                    AND id IN (SELECT value FROM json_each(?))''', (child['id'], child['id'], json.dumps([each for _, each in self.tree('page', child['id'])])))
                apart += 1
            elif follows != own:
                self.access.change('page', child['id'], follows)
                apart += self.settle(context, child['id'], own, follows, owner)
        return apart

    def settle_base(self, context, database_id, before, access, owner):
        apart = 0
        for item in self.db.execute('SELECT id,kind FROM office_workspace_database_items WHERE database_id=?', (database_id,)).fetchall():
            own = self.access.get(item['kind'], item['id'])
            follows = access if own == before or own is None else own.within(access)
            # Who changes the columns of a base changes every record: a record closed to one of them cannot stay.
            if follows != access and (access is None or follows is None or not access.editors <= follows.readers):
                raise BrokerError('workspace_access_records', 409)
            if follows != own:
                self.access.change(item['kind'], item['id'], follows)
                if item['kind'] == 'record':
                    apart += self.settle(context, item['id'], own, follows, owner)
        return apart

    # The search.

    def search(self, reader, wanted, kinds, most=MAX_FOUND, scan=MAX_SCAN):
        """Items whose title has every word, then the ones whose text has them, the newest first in each group, and if some were left closed."""
        # A title as saved, and the text a second look opens. Records are pages too.
        sources = {
            'page': [('''SELECT page.id,page.title,page.updated,page.document AS body,NULL AS data FROM office_workspace_pages page
                         LEFT JOIN office_workspace_access acl ON acl.kind='page' AND acl.id=page.id
                         WHERE page.organization=? AND page.agent=? AND ''' + VISIBLE + ' AND ' + live('page'), reader),
                     ('''SELECT item.id,json_extract(item.data,'$.title') AS title,item.updated,item.data,
                         (SELECT saved.document FROM office_workspace_record_documents saved WHERE saved.record_id=item.id) AS body '''
                      + VISIBLE_ITEMS + " AND item.kind='record'", reader)],
            'database': [("SELECT item.id,json_extract(item.data,'$.name') AS title,item.updated,item.data,NULL AS body "
                          + VISIBLE_ITEMS + " AND item.kind='database'", reader)],
            'task': [('''SELECT item.id,item.title,item.updated,json_quote(item.description) AS data,
                         (SELECT saved.document FROM office_work_pages saved WHERE saved.work_id=item.id) AS body
                         FROM office_work_items item WHERE item.organization=? AND item.agent=?''', reader[:2])]}
        every = [(kind, sql, params) for kind in kinds for sql, params in sources[kind]]
        rows = sorted(((row['updated'], kind, row['id'], row['title']) for kind, sql, params in every
                       for row in self.db.execute(f'SELECT id,title,updated FROM ({sql})', params)), reverse=True)
        titled = [(kind, item_id) for _, kind, item_id, title in rows if all(word in plain(title) for word in wanted)]
        if not wanted or len(titled) > most:
            return titled, False
        known, size = set(titled), 0
        for _, kind, item_id, title in rows:
            if (kind, item_id) in known:
                continue
            if size > scan:
                return titled, True
            row = next(row for sql, params in sources[kind] for row in self.db.execute(f'SELECT data,body FROM ({sql}) WHERE id=?', (*params, item_id)))
            # Opening an item costs something even when it is empty.
            size += len(row['body'] or '') + len(row['data'] or '') + OPEN_COST
            if all(word in plain(title + ' ' + self.said(row)) for word in wanted):
                titled.append((kind, item_id))
        return titled, False

    @staticmethod
    def said(row):
        """The words inside an item: its text, and those of a base or of the columns of a record. An id of another record says nothing."""
        data, words = json.loads(row['data'] or 'null'), []
        if isinstance(data, str):
            words.append(data)
        elif data:
            words += [data.get('description', ''), *(prop['name'] for prop in data.get('properties', []))]
            for value in data.get('values', {}).values():
                words += value if isinstance(value, list) else [value]
        said = [str(value) for value in words if not isinstance(value, bool) and not UUIDS.fullmatch(str(value))]
        # What stands for a block without words of its own is not something the person wrote.
        body = STANDS_FOR.sub(' ', plain_text(json.loads(row['body'] or 'null')))
        return ' '.join(filter(None, [body, *said]))

    def look(self, context, q):
        """The search of a person: each item with its place and the stretch of text where the words are."""
        wanted = plain(text(q, 160)).split()
        found, partial = self.search(context, wanted, ('page', 'database', 'task'))
        results = []
        for kind, item_id in found[:MAX_FOUND]:
            card = getattr(self.office.work_cards, kind)(context, item_id)
            result = {'kind': kind, 'id': item_id, 'title': card['title']}
            if kind == 'page':
                result |= {'path': card['path'], 'appearance': card['appearance']}
            if kind == 'task':
                result['status'] = card['status']
            if wanted and not all(word in plain(card['title']) for word in wanted):
                result['text'] = snippet(self.said(self.words(context, kind, item_id)), wanted)
            results.append(result)
        return {'results': results, 'has_more': len(found) > MAX_FOUND, 'partial': partial}

    def words(self, context, kind, item_id):
        """The saved text of one item already found."""
        if kind == 'task':
            return self.db.execute('''SELECT json_quote(item.description) AS data,
                (SELECT saved.document FROM office_work_pages saved WHERE saved.work_id=item.id) AS body FROM office_work_items item WHERE item.id=?''', (item_id,)).fetchone()
        return self.db.execute('''SELECT NULL AS data,document AS body FROM office_workspace_pages WHERE id=? UNION ALL
            SELECT item.data,(SELECT saved.document FROM office_workspace_record_documents saved WHERE saved.record_id=item.id)
            FROM office_workspace_database_items item WHERE item.id=?''', (item_id, item_id)).fetchone()

    def request(self, operation, context, **kwargs):
        action = operation.removeprefix(PREFIX)
        changes = {'home': self.home, 'favorite': self.favorite, 'arrange': self.arrange, 'trash': self.discard,
                   'restore': self.restore, 'duplicate': self.duplicate}
        if action in changes and set(kwargs) == {'body'}:
            return changes[action](context, kwargs['body'])
        # `owner` comes from the role the panel just read, never from the browser.
        owner = kwargs.pop('owner', False) is True
        if action == 'share' and set(kwargs) == {'body'}:
            return self.share(context, kwargs['body'], owner)
        if action == 'audience' and set(kwargs) == {'kind', 'item_id'} and kwargs['kind'] in KINDS:
            return self.audience(context, kwargs['kind'], identifier(kwargs['item_id']), owner)
        if action == 'trash_list' and not kwargs:
            return self.trash(context)
        if action == 'search' and set(kwargs) == {'q'}:
            return self.look(context, kwargs['q'])
        raise BrokerError('invalid_change', 400)
