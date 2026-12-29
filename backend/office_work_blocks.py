"""Canonical page reads, atomic block edits and live, scoped view references."""
import copy
import hashlib
import json
from uuid import UUID, uuid4, uuid5

from backend.operations import BrokerError
from backend.office_view import iso
from backend.office_work import identifier, MAX_OFFSET, VIEW_LAYOUTS
from backend.office_workspace_access import require_compatible
from backend.office_workspace_databases import WORKSPACE_VIEW_LAYOUTS
from backend.work_document import document, canonical_document, block_index, file_ids, EDITABLE
from backend.work_view import view_config, select_rows, paginate_rows


class OfficeWorkBlocks:
    def __init__(self, office):
        self.office, self.db = office, office.db
        self.db.execute('''CREATE TABLE IF NOT EXISTS office_work_block_requests (
            scope TEXT PRIMARY KEY, digest TEXT NOT NULL, work_id TEXT NOT NULL)''')

    @staticmethod
    def references(value):
        """The views and pages a document points to, as each one is written there."""
        found = {}
        for block_id, (node, _parent) in (block_index(value) if value else {}).items():
            if node['type'] in ('linkedWorkView', 'workspacePageLink'):
                found[block_id] = json.dumps([node['type'], {key: item for key, item in node['attrs'].items() if key != 'blockId'}], sort_keys=True)
        return found

    def validate_references(self, context, value, *, workspace=False, access=None, known=()):
        """`known` are the references the document already had. Their target may have gone to the trash, or be closed to some
        of its readers since then: whoever opens it is told, and the rest of the page can still be saved."""
        written = self.references(value) if known else {}

        def check(node):
            if node['type'] == 'linkedWorkView':
                view, config = self.resolve_view(context, node['attrs'], workspace=workspace)
                if workspace and 'database_id' in view:
                    databases = self.office.workspace_databases
                    require_compatible(access, self.office.workspace_access.get('database', view['database_id']))
                    properties = {prop['id']: prop for prop in view['properties']}
                    databases.validate_view_references(context, properties, config, access)
            if node['type'] == 'workspacePageLink':
                if not workspace:
                    raise BrokerError('invalid_change', 400)
                require_compatible(access, self.office.workspace_pages.access_to(context, node['attrs']['pageId']))

        def visit(node):
            try:
                check(node)
            except BrokerError:
                if written.get(node.get('attrs', {}).get('blockId')) not in known:
                    raise
            for child in node.get('content', []):
                visit(child)
        if value:
            visit(value)

    def workspace_document(self, context, page_id, value, *, access=None, previous=None):
        result = canonical_document(value, page_id, random_missing=True)
        self.office.workspace_files.validate_document(context, page_id, result)
        self.validate_references(context, result, workspace=True, access=access, known=set(self.references(previous).values()))
        return result

    def resolve_view(self, context, attrs, *, workspace):
        registry = self.office.work_registry
        view_id = attrs['viewId']
        custom = self.office.workspace_databases.view(context, view_id) if workspace else None
        view = custom if custom is not None else registry.catalog_entry(registry.catalog_owned(context, 'views', view_id))
        config = view['config']
        override = attrs.get('config')
        if override is not None:
            layout = override.get('layout', view['layout'])
            if layout not in (WORKSPACE_VIEW_LAYOUTS if custom is not None else VIEW_LAYOUTS):
                raise BrokerError('invalid_change', 400)
            config = config | {key: value for key, value in override.items() if key != 'layout'}
            view = view | {'layout': layout}
        if custom is not None:
            config = self.office.workspace_databases.view_config({prop['id']: prop for prop in view['properties']}, config)
        else:
            config = view_config(registry, context, config)
        if custom is not None or override is not None:
            view = view | {'config': config}
        return view, config

    def page(self, context, work_id):
        task = self.office.work_registry.owned(context, work_id)
        item = self.office.work_registry.entry(task, context)
        return {'work_id': work_id, 'revision': task['revision'], 'title': task['title'], 'description': task['description'],
                'properties': {field: item[field] for field in ('status', 'priority', 'due_at', 'project_id', 'assignee_profile_id',
                                                               'assignee_user_id', 'property_values', 'expected_delivery', 'parent_id')},
                'document': canonical_document(item['document'], work_id, legacy_text=item['description']),
                'capabilities': {'patch_blocks': not self.office.work_execution.is_active(work_id)}}

    @staticmethod
    def validate_operations(operations):
        if not isinstance(operations, list) or not 1 <= len(operations) <= 20:
            raise BrokerError('invalid_change', 400)
        fields = {'insert': {'op', 'parent_id', 'after_id', 'block'}, 'replace': {'op', 'block_id', 'block'},
                  'remove': {'op', 'block_id'}, 'move': {'op', 'block_id', 'parent_id', 'after_id'}}
        for op in operations:
            if not isinstance(op, dict) or not isinstance(op.get('op'), str) or set(op) != fields.get(op['op']):
                raise BrokerError('invalid_change', 400)
            for field in ('block_id', 'parent_id', 'after_id'):
                if field in op and (op[field] is not None or field == 'block_id'):
                    identifier(op[field])
            if 'block' in op and (not isinstance(op['block'], dict) or not isinstance(op['block'].get('type'), str) or op['block']['type'] not in EDITABLE):
                raise BrokerError('invalid_change', 400)

    def apply_operations(self, value, work_id, operations, legacy_text=''):
        result = canonical_document(value, work_id, legacy_text=legacy_text)
        initial_ids = set(block_index(result))
        for op in operations:
            index = block_index(result)
            node = parent = None
            if 'block_id' in op:
                if op['block_id'] not in index:
                    raise BrokerError('work_block_not_found', 409)
                node, parent = index[op['block_id']]
            if op['op'] in ('insert', 'replace'):
                block = copy.deepcopy(op['block'])
                if op['op'] == 'replace':
                    attrs = block.setdefault('attrs', {})
                    if not isinstance(attrs, dict) or attrs.get('blockId', op['block_id']) != op['block_id']:
                        raise BrokerError('invalid_change', 400)
                    attrs['blockId'] = op['block_id']
                count = [0]
                def assign(current, depth=0):
                    count[0] += 1
                    if depth > 12 or count[0] > 1000 or not isinstance(current.get('type'), str) or not isinstance(current.get('attrs', {}), dict):
                        raise BrokerError('invalid_change', 400)
                    if 'blockId' in current.get('attrs', {}):
                        identifier(current['attrs']['blockId'])
                    if current.get('type') in EDITABLE:
                        attrs = current.setdefault('attrs', {})
                        if not isinstance(attrs, dict):
                            raise BrokerError('invalid_change', 400)
                        if 'blockId' not in attrs:
                            attrs['blockId'] = str(uuid4())
                    if not isinstance(current.get('content', []), list):
                        raise BrokerError('invalid_change', 400)
                    for child in current.get('content', []):
                        if not isinstance(child, dict):
                            raise BrokerError('invalid_change', 400)
                        assign(child, depth + 1)
                assign(block)
                if op['op'] == 'insert' and set(block_index(block)) & initial_ids:
                    raise BrokerError('invalid_change', 400)
            if op['op'] == 'replace':
                parent['content'][parent['content'].index(node)] = block
            elif op['op'] == 'remove':
                parent['content'].remove(node)
            else:
                destination = result if op['parent_id'] is None else index.get(op['parent_id'], (None,))[0]
                if destination is None or destination['type'] not in ('doc', *EDITABLE):
                    raise BrokerError('work_block_not_found', 409)
                if op['op'] == 'move':
                    if destination is node or op['parent_id'] in block_index(node):
                        raise BrokerError('invalid_change', 400)
                    parent['content'].remove(node)
                    block = node
                children = destination.setdefault('content', [])
                position = 0
                if op['after_id'] is not None:
                    positions = [i for i, child in enumerate(children) if child.get('attrs', {}).get('blockId') == op['after_id']]
                    if len(positions) != 1:
                        raise BrokerError('work_block_not_found', 409)
                    position = positions[0] + 1
                children.insert(position, block)
        if not result.get('content'):
            result = canonical_document(None, work_id, random_missing=True)
        document(result)
        return result

    def patch(self, context, work_id, body, _in_transaction=False):
        if not isinstance(body, dict) or set(body) != {'expected_revision', 'idempotency_key', 'operations'}:
            raise BrokerError('invalid_change', 400)
        revision = body['expected_revision']
        if type(revision) is not int or revision < 1:
            raise BrokerError('invalid_change', 400)
        self.validate_operations(body['operations'])
        key = identifier(body['idempotency_key'])
        scope = ':'.join((*context, identifier(work_id), key))
        digest = hashlib.sha256(json.dumps(body, ensure_ascii=True, sort_keys=True).encode()).hexdigest()
        if not _in_transaction:
            self.db.execute('BEGIN IMMEDIATE')
        try:
            task = self.office.work_registry.owned(context, work_id)
            replay = self.db.execute('SELECT * FROM office_work_block_requests WHERE scope=?', (scope,)).fetchone()
            if replay:
                if replay['digest'] != digest:
                    raise BrokerError('idempotency_conflict', 409)
            else:
                if task['revision'] != revision:
                    raise BrokerError('work_revision_conflict', 409)
                value = self.apply_operations(self.office.work_registry.page(work_id)['document'], work_id, body['operations'], legacy_text=task['description'])
                self.validate_references(context, value)
                self.office.work_registry.mutate(context, {'document': value, 'expected_revision': revision,
                    'idempotency_key': str(uuid5(UUID(key), 'blocks:' + work_id))}, work_id=work_id, _in_transaction=True)
                self.office.work_registry.audit(context, work_id, 'page', 'patch_blocks', revision + 1)
                self.db.execute('INSERT INTO office_work_block_requests VALUES(?,?,?)', (scope, digest, work_id))
            if not _in_transaction:
                self.db.execute('COMMIT')
        except Exception:
            if not _in_transaction:
                self.db.execute('ROLLBACK')
            raise
        item = self.office.work_registry.entry(self.office.work_registry.owned(context, work_id), context)
        return {'work_id': work_id, 'revision': item['revision'], 'document': canonical_document(item['document'], work_id, legacy_text=item['description']), 'item': item}

    def rows(self, context, work_id, block_id, limit=50, offset=0):
        self.validate_rows_bounds(limit, offset)
        return self.document_rows(context, work_id, self.page(context, work_id), block_id, limit, offset)

    @staticmethod
    def validate_rows_bounds(limit, offset):
        if type(limit) is not int or not 1 <= limit <= 50 or type(offset) is not int or not 0 <= offset <= MAX_OFFSET:
            raise BrokerError('invalid_change', 400)

    def document_rows(self, context, work_id, page, block_id, limit, offset, *, workspace=False):
        node = block_index(page['document']).get(identifier(block_id), (None,))[0]
        if node is None or node['type'] != 'linkedWorkView':
            raise BrokerError('not_found', 404)
        try:
            view, config = self.resolve_view(context, node['attrs'], workspace=workspace)
        except BrokerError as error:
            if not workspace or error.code != 'not_found':
                raise
            why = self.office.workspace_library.missing(context, 'view', node['attrs']['viewId'])
            raise BrokerError(error.code if why == 'missing' else 'workspace_view_' + why, 404) from None
        database_id = view.get('database_id')
        rows = (self.office.workspace_databases.view_rows(context, database_id, config, view['id']) if database_id is not None
                else self.task_view_rows(context, config))
        data = paginate_rows(rows[offset:offset + limit], len(rows), limit, offset, bounded=database_id is not None)
        for row in data['rows']:
            row.pop('_execution_state', None)
        return {'work_id': work_id, 'block_id': block_id, 'revision': page['revision'], 'view': view} | data

    def task_view_rows(self, context, config):
        registry = self.office.work_registry
        rows = []
        for task in self.db.execute('SELECT * FROM office_work_items WHERE organization=? AND agent=?', context[:2]):
            row = {field: task[field] for field in ('id', 'revision', 'title', 'status', 'due_at', 'assignee_profile_id')}
            metadata = registry.metadata(task['id'])
            row.update({key: metadata[key] for key in ('project_id', 'priority', 'property_values')})
            row.update(assignee_user_id=None if task['assignee_profile_id'] else registry.assignee_user(task) or task['actor'],
                       created_at=iso(task['created']), updated_at=iso(task['updated']))
            execution = self.office.work_execution.latest(task['id'])
            row['execute_at'] = iso(execution['execute_at']) if execution else None
            row['_execution_state'] = execution['state'] if execution else None
            rows.append(row)
        return select_rows(rows, config, actor_id=context[2])

    def linked_context(self, context, page):
        # References belong to this page only. Never follow documents from rows,
        # and never add row IDs to the page-edit authority.
        nodes = [node for node, _parent in block_index(page['document']).values() if node['type'] == 'linkedWorkView']
        snapshots, candidates = [], []
        for node in nodes[:2]:
            snapshot = {'block_id': node['attrs']['blockId'], 'view_id': node['attrs']['viewId'],
                        'name': None, 'view_revision': None, 'available': False, 'rows': [],
                        'total': None, 'has_more': False, 'truncated': False}
            rows = []
            try:
                resolved = self.rows(context, page['work_id'], node['attrs']['blockId'], limit=10)
                if resolved['revision'] != page['revision'] or resolved['view']['id'] != snapshot['view_id']:
                    raise BrokerError('work_revision_conflict', 409)
                snapshot.update(name=resolved['view']['name'], view_revision=resolved['view']['revision'],
                                available=True, total=resolved['total'], has_more=resolved['total'] > 0,
                                truncated=resolved['total'] > 0)
                rows = resolved['rows']
            except BrokerError as exc:
                snapshot['error'] = 'invalid_view' if exc.code == 'invalid_change' else 'unavailable'
            snapshots.append(snapshot)
            candidates.append(rows)
        result = {'linked_views': snapshots, 'linked_views_total': len(nodes), 'linked_views_has_more': len(nodes) > 2}
        for snapshot, rows in zip(snapshots, candidates):
            for row in rows:
                snapshot['rows'].append(row)
                snapshot['has_more'] = snapshot['truncated'] = snapshot['total'] > len(snapshot['rows'])
                # Include metadata and JSON escaping in the cap. Oversized first
                # rows yield an explicit empty, truncated snapshot.
                if len(json.dumps(result, ensure_ascii=True).encode()) > 16384:
                    snapshot['rows'].pop()
                    snapshot['has_more'] = snapshot['truncated'] = True
                    break
        return result

    def request(self, operation, context, **kwargs):
        if operation == 'office_work_page_get' and set(kwargs) == {'work_id'}:
            return self.page(context, **kwargs)
        if operation == 'office_work_blocks_patch' and set(kwargs) == {'work_id', 'body'}:
            return self.patch(context, **kwargs)
        if operation == 'office_work_block_rows' and {'work_id', 'block_id'} <= set(kwargs) and not set(kwargs) - {'work_id', 'block_id', 'limit', 'offset'}:
            return self.rows(context, **kwargs)
        raise BrokerError('invalid_change', 400)
