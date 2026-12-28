"""What a link to a task, page or database shows in a conversation, always as it is now and only to who may see it."""
import json
import re
import unicodedata

from backend.office_view import iso
from backend.office_work import identifier, text
from backend.office_workspace_databases import VISIBLE_ITEMS
from backend.office_workspace_pages import MAX_PARENT_DEPTH
from backend.operations import BrokerError

PREFIX = 'office_work_cards_'
KINDS = ('task', 'page', 'database')
MAX_REFS = 40
MAX_FOUND = 20
PREVIEW_ROWS = 3
LINK = re.compile(r'https?://(?:[^\s#]+#work/(?:tasks|pages|databases)/[0-9a-f-]{36}|(?:docs|drive)\.google\.com/\S+)')


def plain(value):
    return ''.join(char for char in unicodedata.normalize('NFD', value) if not unicodedata.combining(char)).casefold()


def without_links(message):
    """The words of a message, for the name of its conversation: the address of an item names nothing."""
    return ' '.join(LINK.sub('', message).split()) if LINK.search(message) else message


class OfficeWorkCards:
    def __init__(self, office):
        self.office, self.db = office, office.db

    def request(self, operation, context, **kwargs):
        if operation == PREFIX + 'get' and set(kwargs) == {'refs'}:
            return self.get(context, kwargs['refs'])
        if operation == PREFIX + 'find' and set(kwargs) == {'kind', 'q'}:
            return self.find(context, kwargs['kind'], kwargs['q'])
        raise BrokerError('invalid_change', 400)

    def get(self, context, refs):
        if not isinstance(refs, list) or not 1 <= len(refs) <= MAX_REFS or any(not isinstance(ref, str) for ref in refs):
            raise BrokerError('invalid_change', 400)
        cards = []
        for ref in dict.fromkeys(refs):
            kind, _, item_id = ref.partition(':')
            if kind not in KINDS:
                raise BrokerError('invalid_change', 400)
            identifier(item_id)
            try:
                cards.append(getattr(self, kind)(context, item_id))
            except BrokerError as error:
                if error.code != 'not_found':
                    raise
                # Whoever may not open it learns only that it is restricted: no title, owner or date.
                cards.append({'kind': kind, 'id': item_id, 'unavailable': 'restricted' if self.exists(context, kind, item_id) else 'missing'})
        return {'cards': cards}

    def find(self, context, kind, q):
        if kind not in KINDS:
            raise BrokerError('invalid_change', 400)
        wanted = plain(text(q, 160))
        if kind == 'task':
            rows = self.db.execute('''SELECT id,title FROM office_work_items WHERE organization=? AND agent=?
                ORDER BY status IN ('completed','cancelled'),updated DESC,id''', context[:2]).fetchall()
        elif kind == 'page':
            rows = sorted(self.office.workspace_pages.list(context)['pages'], key=lambda page: page['updated_at'], reverse=True)
        else:
            rows = [{'id': row['id'], 'title': row['name']} for row in self.office.workspace_databases.list(context)['databases']]
        found = [row['id'] for row in rows if wanted in plain(row['title'])]
        return {'cards': [getattr(self, kind)(context, item_id) for item_id in found[:MAX_FOUND]], 'has_more': len(found) > MAX_FOUND}

    def exists(self, context, kind, item_id):
        if kind == 'page' and self.db.execute('SELECT 1 FROM office_workspace_pages WHERE id=? AND organization=? AND agent=?',
                                              (item_id, *context[:2])).fetchone():
            return True
        return kind != 'task' and self.db.execute(
            'SELECT 1 FROM office_workspace_database_items WHERE id=? AND organization=? AND agent=? AND kind=?',
            (item_id, *context[:2], 'record' if kind == 'page' else 'database')).fetchone() is not None

    def task(self, context, item_id):
        row = self.office.work_registry.owned(context, item_id)
        project_id = self.office.work_registry.metadata(row['id'])['project_id']
        project = self.db.execute("SELECT data FROM office_work_catalog WHERE id=? AND kind='projects'", (project_id,)).fetchone() if project_id else None
        agent = row['assignee_profile_id']
        return {'kind': 'task', 'id': row['id'], 'title': row['title'], 'status': row['status'], 'due_at': row['due_at'],
                'assignee_profile_id': agent, 'assignee_user_id': None if agent else self.office.work_registry.assignee_user(row) or row['actor'],
                'project': json.loads(project['data'])['name'] if project else None, 'revision': row['revision'],
                # A task closes with what was done: without it the panel asks before closing.
                'needs_outcome': row['status'] != 'completed' and not row['outcome'] and row['result_id'] is None,
                'running': self.office.work_execution.is_active(row['id'])}

    def page(self, context, item_id):
        pages, databases = self.office.workspace_pages, self.office.workspace_databases
        row, record = pages.resolve(context, item_id)
        if record:
            title, style, path = json.loads(row['data'])['title'], {}, [json.loads(databases.owned(context, 'database', row['database_id'])['data'])['name']]
        else:
            title, style, path = row['title'], json.loads(row['appearance']), self.path(context, row['parent_id'])
        access = pages.access.metadata(context, pages.access.get('record' if record else 'page', row['id']))
        return {'kind': 'page', 'id': row['id'], 'title': title, 'path': path, 'updated_at': iso(row['updated']),
                'emoji': style.get('emoji')} | access

    def path(self, context, parent_id):
        """Names above a page, up to the first one this person may not see."""
        names = []
        while parent_id is not None and len(names) < MAX_PARENT_DEPTH:
            parent = self.office.workspace_pages.find(context, parent_id)
            if parent is None:
                break
            names.append(parent['title'])
            parent_id = parent['parent_id']
        return names[::-1]

    def database(self, context, item_id):
        databases = self.office.workspace_databases
        row = databases.owned(context, 'database', item_id)
        data = json.loads(row['data'])
        first = lambda kind: next((prop['id'] for prop in data['properties'] if prop['type'] == kind), None)
        status, date = first('select'), first('date')
        where, params = VISIBLE_ITEMS + " AND item.kind='record' AND item.database_id=?", (*context, row['id'])
        rows = []
        for record in self.db.execute('SELECT item.data ' + where + ' ORDER BY item.created,item.id LIMIT ?', (*params, PREVIEW_ROWS)):
            saved = json.loads(record['data'])
            rows.append({'title': saved['title'], 'status': saved['values'].get(status), 'date': saved['values'].get(date)})
        return {'kind': 'database', 'id': row['id'], 'title': data['name'], 'rows': rows,
                'total': self.db.execute('SELECT count(*) ' + where, params).fetchone()[0]} | databases.access.metadata(
                    context, databases.access.get('database', row['id']))
