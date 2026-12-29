"""Scoped, revisioned workspace databases, their records and saved views."""
from datetime import date
import hashlib
import json
import re
from urllib.parse import urlsplit
import time
from uuid import uuid4

from backend.office_view import iso
from backend.office_work import MAX_OFFSET, PROPERTY_TYPES, VIEW_LAYOUTS, identifier, text
from backend.office_workspace_access import VISIBLE, live, require_compatible
from backend.office_workspace_pages import appearance
from backend.operations import BrokerError
from backend.work_document import canonical_document
from backend.work_view import normalize_view_config, paginate_rows, select_rows


PREFIX = 'office_work_workspace_databases_'
WORKSPACE_VIEW_LAYOUTS = (*VIEW_LAYOUTS, 'gallery', 'timeline')
WORKSPACE_PROPERTY_TYPES = (*PROPERTY_TYPES, 'relation', 'url', 'email', 'phone_number')
FIELDS = {'database': {'name', 'description', 'properties', 'field_labels'}, 'record': {'title', 'values', 'document', 'appearance'},
          'view': {'name', 'layout', 'config'}}
BUILTIN_FIELDS = {'title', 'created_at', 'updated_at'}
BUILTIN_DATES = {'created_at', 'updated_at'}
LIMITS = {'database': 50, 'record': 500, 'view': 50}
CATALOG_BYTES = 500000
CATALOG_METADATA_BYTES = 256
MUTATIONS = {'create': ('database', False), 'update': ('database', True),
             'record_create': ('record', False), 'record_update': ('record', True),
             'view_create': ('view', False), 'view_update': ('view', True)}
VISIBLE_ITEMS = '''FROM office_workspace_database_items item
    LEFT JOIN office_workspace_access acl ON acl.kind=item.kind AND acl.id=item.id
    WHERE item.organization=? AND item.agent=? AND ''' + VISIBLE + ' AND ' + live('item')


def encode(value):
    try:
        json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
        return json.dumps(value, sort_keys=True, allow_nan=False)
    except (UnicodeError, TypeError, ValueError, OverflowError, RecursionError):
        raise BrokerError('invalid_change', 400) from None


class OfficeWorkspaceDatabases:
    def __init__(self, office):
        self.office, self.db = office, office.db
        self.access = office.workspace_access
        self.db.executescript('''
            CREATE TABLE IF NOT EXISTS office_workspace_database_items (
                id TEXT PRIMARY KEY, organization TEXT NOT NULL, agent TEXT NOT NULL,
                kind TEXT NOT NULL, database_id TEXT, data TEXT NOT NULL,
                revision INTEGER NOT NULL, created REAL NOT NULL, updated REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS office_workspace_database_items_scope
                ON office_workspace_database_items(organization,agent,kind,database_id,created,id);
            CREATE TABLE IF NOT EXISTS office_workspace_database_requests (
                scope TEXT PRIMARY KEY, digest TEXT NOT NULL, entity_id TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS office_workspace_record_documents (
                record_id TEXT PRIMARY KEY, document TEXT NOT NULL);
        ''')

    @staticmethod
    def entry(row):
        item = json.loads(row['data']) | {'id': row['id'], 'revision': row['revision'],
                    'created_at': iso(row['created']), 'updated_at': iso(row['updated'])}
        if row['kind'] != 'database':
            item['database_id'] = row['database_id']
        return item

    def find(self, context, kind, item_id, database_id=None):
        return self.db.execute('SELECT item.* ' + VISIBLE_ITEMS + '''
            AND item.id=? AND item.kind=? AND (? IS NULL OR item.database_id=?)''',
            (*context, identifier(item_id), kind, database_id, database_id)).fetchone()

    def owned(self, context, kind, item_id, database_id=None):
        row = self.find(context, kind, item_id, database_id)
        if row is None:
            raise BrokerError('not_found', 404)
        return row

    def list(self, context):
        rows = self.db.execute('SELECT item.* ' + VISIBLE_ITEMS + ''' AND item.kind IN ('database','view') ORDER BY (
                SELECT position FROM office_workspace_order place WHERE place.organization=item.organization AND place.agent=item.agent
                  AND place.scope='databases' AND place.item_id=item.id) NULLS LAST,item.created,item.id''', context).fetchall()
        result = {'databases': [], 'views': []}
        for row in rows:
            result[row['kind'] + 's'].append(self.summary(context, row))
        return result

    def summary(self, context, row):
        return self.entry(row) | self.access.metadata(context, self.access.get(row['kind'], row['id']))

    def records(self, context, database_id, limit=50, offset=0, view_id=None):
        """The records of a base, in the order people gave them there or in one of its views."""
        if type(limit) is not int or not 1 <= limit <= 100 or type(offset) is not int or not 0 <= offset <= MAX_OFFSET:
            raise BrokerError('invalid_change', 400)
        database = self.owned(context, 'database', database_id)
        if view_id is not None:
            self.owned(context, 'view', view_id, database_id)
        rows = self.in_order(context, database_id, view_id)
        return paginate_rows((self.record_summary(context, row, database) for row in rows[offset:]), len(rows), limit, offset, bounded=True)

    def record_summary(self, context, row, database):
        item = self.summary(context, row)
        relations = [prop['id'] for prop in json.loads(database['data'])['properties'] if prop['type'] == 'relation']
        references = [record_id for field in relations for record_id in item['values'].get(field, [])]
        if references:
            titles = dict(self.db.execute("SELECT item.id,json_extract(item.data,'$.title') " + VISIBLE_ITEMS + """
                AND item.kind='record' AND item.id IN (SELECT value FROM json_each(?))""",
                (*context, encode(references))).fetchall())
            item['relation_titles'] = titles
            for field in relations:
                if field in item['values']:
                    item['values'][field] = [record_id for record_id in item['values'][field] if record_id in titles]
        return item

    def record_entry(self, context, row):
        database = self.owned(context, 'database', row['database_id'])
        item = self.record_summary(context, row, database)
        saved = self.db.execute('SELECT document FROM office_workspace_record_documents WHERE record_id=?', (item['id'],)).fetchone()
        item['document'] = json.loads(saved['document']) if saved is not None else canonical_document(None, item['id'])
        return item

    def record(self, context, database_id, record_id):
        self.owned(context, 'database', database_id)
        return {'item': self.record_entry(context, self.owned(context, 'record', record_id, database_id))}

    def property_definitions(self, context, properties, *, access=None, previous=()):
        if not isinstance(properties, list) or len(properties) > 50:
            raise BrokerError('invalid_change', 400)
        targets = {prop['id']: prop['target_database_id'] for prop in previous if prop['type'] == 'relation'}
        definitions = {}
        for prop in properties:
            if (not isinstance(prop, dict) or not {'name', 'type'} <= set(prop)
                    or set(prop) - {'id', 'name', 'type', 'options', 'target_database_id'}):
                raise BrokerError('invalid_change', 400)
            prop_id = identifier(prop['id']) if 'id' in prop else str(uuid4())
            if prop_id in definitions:
                raise BrokerError('invalid_change', 400)
            definition = {'options': []} | prop | {'id': prop_id}
            if definition['type'] == 'relation':
                target_id = identifier(definition.get('target_database_id'))
                # A column that already points there stays, even with the other base in the trash or closed to some.
                if targets.get(prop_id) != target_id:
                    self.owned(context, 'database', target_id)
                    require_compatible(access, self.access.get('database', target_id))
                if definition['options'] != []:
                    raise BrokerError('invalid_change', 400)
                definition.update(name=text(definition['name'], 160, required=True))
            else:
                if 'target_database_id' in definition:
                    raise BrokerError('invalid_change', 400)
                if definition['type'] in ('url', 'email', 'phone_number'):
                    definition['name'] = text(definition['name'], 160, required=True)
                    if definition['options'] != []:
                        raise BrokerError('invalid_change', 400)
                else:
                    self.office.work_registry.validate_catalog(context, 'properties', definition)
            definitions[prop_id] = definition
        return definitions

    def property_value(self, context, definition, value, *, access=None, kept=()):
        if definition['type'] == 'relation':
            if not isinstance(value, list) or len(value) > max(50, len(kept)):
                raise BrokerError('invalid_change', 400)
            ids = [identifier(record_id) for record_id in value]
            if len(set(ids)) != len(ids):
                raise BrokerError('invalid_change', 400)
            for record_id in ids:
                self.owned(context, 'record', record_id, definition['target_database_id'])
                # A link that was already there stays, even when the other record was closed to some later.
                if record_id not in kept:
                    require_compatible(access, self.access.get('record', record_id))
            return ids
        if definition['type'] in ('url', 'email', 'phone_number'):
            result = text(value, 2000)
            if definition['type'] == 'url':
                try:
                    url = urlsplit(result)
                    if url.scheme not in ('http', 'https') or not url.hostname or any(c.isspace() for c in result):
                        raise ValueError()
                except ValueError:
                    raise BrokerError('invalid_change', 400) from None
            if definition['type'] == 'email' and not re.fullmatch(r'[^@\s]+@[^@\s]+', result):
                raise BrokerError('invalid_change', 400)
            return result
        if definition['type'] == 'date' and value is not None:
            try:
                if date.fromisoformat(value).isoformat() == value:
                    return value
            except (TypeError, ValueError):
                pass
            raise BrokerError('invalid_change', 400)
        return self.office.work_registry.property_value(definition, value)

    def view_config(self, properties, config):
        end_field = widths = None
        if isinstance(config, dict):
            config = config.copy()
            end_field = config.pop('timeline_end_field', None)
            widths = config.pop('column_widths', None)
            if config.get('calendar_date_field', '') is None:
                config['calendar_date_field'] = 'created_at'
        fields = BUILTIN_FIELDS | properties.keys()
        dates = BUILTIN_DATES | {key for key, prop in properties.items() if prop['type'] == 'date'}
        config = normalize_view_config(config, fields, dates, 'created_at', self.office.work_registry.bounded_json, max_columns=len(fields))
        if end_field is not None:
            if not isinstance(end_field, str) or end_field not in dates:
                raise BrokerError('invalid_change', 400)
            config['timeline_end_field'] = end_field
        if widths:
            # A column that is gone leaves its width behind: it holds nothing.
            if not isinstance(widths, dict) or any(type(width) is not int or not 60 <= width <= 1200 for width in widths.values()):
                raise BrokerError('invalid_change', 400)
            if widths := {field: width for field, width in widths.items() if field in fields}:
                config['column_widths'] = widths
        if len(encode(config)) > 12000:
            raise BrokerError('invalid_change', 400)
        return config

    def validate_view_references(self, context, properties, config, access, known=()):
        for rule in config['filters']:
            prop = properties.get(rule['field'])
            if prop is None or prop['type'] != 'relation' or rule in known:
                continue
            value = rule['value']
            references = value if isinstance(value, list) else str(value).split(',')
            for record_id in references:
                if re.fullmatch('[0-9a-fA-F-]{36}', record_id):
                    record_id = record_id.lower()
                    self.owned(context, 'record', record_id, prop['target_database_id'])
                    require_compatible(access, self.access.get('record', record_id))

    def validate_schema_change(self, context, database_id, definitions, previous):
        """What is in the trash does not hold a change: it is fitted to the columns of then if it comes back."""
        rows = self.db.execute('''SELECT id,kind,data FROM office_workspace_database_items item
            WHERE organization=? AND agent=? AND kind IN ('record','view') AND database_id=? AND ''' + live('item'), (*context[:2], database_id)).fetchall()
        before = {prop['id']: prop for prop in previous}
        same = {key for key, prop in definitions.items() if key in before and all(prop.get(field) == before[key].get(field) for field in ('type', 'options', 'target_database_id'))}
        try:
            for row in rows:
                data = json.loads(row['data'])
                if row['kind'] == 'view':
                    self.view_config(definitions, data['config'])
                else:
                    for key, value in data['values'].items():
                        if key not in definitions:
                            raise BrokerError('invalid_change', 400)
                        if key not in same:
                            self.property_value(context, definitions[key], value, access=self.access.get('record', row['id']))
        except BrokerError:
            raise BrokerError('workspace_database_schema_conflict', 409) from None

    def mend(self, context, row):
        """Fits what comes back from the trash to the columns its base has now. What no longer has a column is left out."""
        data, database = json.loads(row['data']), self.owned(context, 'database', row['database_id'])
        definitions = {prop['id']: prop for prop in json.loads(database['data'])['properties']}

        def accepted(check):
            try:
                check()
                return True
            except BrokerError as error:
                return error.code == 'not_found'  # Another item in the trash: its place is kept.
        if row['kind'] == 'record':
            for key, value in list(data['values'].items()):
                if key in definitions and definitions[key]['type'] == 'relation' and isinstance(value, list):
                    # The records of the base this column points to, also the ones in the trash or closed to who brings this one back.
                    data['values'][key] = [each['id'] for each in self.db.execute('''SELECT item.id FROM json_each(?) saved JOIN office_workspace_database_items item
                        ON item.id=saved.value WHERE item.kind='record' AND item.database_id=? ORDER BY saved.key''', (encode(value), definitions[key]['target_database_id']))]
                elif key not in definitions or not accepted(lambda: self.property_value(context, definitions[key], value)):
                    del data['values'][key]
        elif not accepted(lambda: self.view_config(definitions, data['config'])):
            fields, config = BUILTIN_FIELDS | definitions.keys(), data['config']
            config['filters'] = [rule for rule in config['filters'] if rule['field'] in fields]
            config['sort'] = [rule for rule in config['sort'] if rule['field'] in fields]
            config['visible_properties'] = [field for field in config['visible_properties'] if field in fields]
            config['group_by'] = config['group_by'] if config['group_by'] in fields else None
            if not accepted(lambda: self.view_config(definitions, config)):
                config['calendar_date_field'] = 'created_at'
                config.pop('timeline_end_field', None)
            data['config'] = self.view_config(definitions, config)
        else:
            return
        if (encoded := encode(data)) != row['data']:
            self.db.execute('UPDATE office_workspace_database_items SET data=?,revision=revision+1 WHERE id=?', (encoded, row['id']))

    def build(self, context, kind, body, existing, database, access):
        values = json.loads(existing['data']) if existing is not None else {}
        if kind == 'database':
            values['name'] = text(body.get('name', values.get('name')), 160, required=True)
            if 'description' in body:
                description = '' if body['description'] is None else text(body['description'], 8000)
                if description:
                    values['description'] = description
                else:
                    values.pop('description', None)
            if 'field_labels' in body:
                labels = body['field_labels']
                if not isinstance(labels, dict) or labels.keys() - BUILTIN_FIELDS:
                    raise BrokerError('invalid_change', 400)
                values['field_labels'] = {key: text(label, 160, required=True) for key, label in labels.items()}
            if 'properties' in body or existing is None:
                previous = values.get('properties', [])
                definitions = self.property_definitions(context, body.get('properties', []), access=access, previous=previous)
                if existing is not None:
                    self.validate_schema_change(context, existing['id'], definitions, previous)
                values['properties'] = list(definitions.values())
            return values

        definitions = {prop['id']: prop for prop in json.loads(database['data'])['properties']}
        if kind == 'record':
            values['title'] = text(body.get('title', values.get('title')), 160, required=True)
            props = values.setdefault('values', {})
            changes = body.get('values', {})
            if not isinstance(changes, dict) or len(changes) > 50:
                raise BrokerError('invalid_change', 400)
            for key, value in changes.items():
                if key not in definitions:
                    raise BrokerError('invalid_change', 400)
                relation = definitions[key]['type'] == 'relation'
                kept = props.get(key, []) if relation else []
                new = self.property_value(context, definitions[key], value, access=access, kept=kept) if value is not None else None
                if relation:
                    # Who changes a relation does not see what is in the trash or closed to them: those stay.
                    unseen = [each for each in kept if each not in (new or []) and self.find(context, 'record', each) is None]
                    new = (new or []) + unseen if new is not None or unseen else None
                    if len(new or []) > max(50, len(kept)):
                        raise BrokerError('invalid_change', 400)
                if new is None:
                    props.pop(key, None)
                else:
                    props[key] = new
            if len(encode(props)) > 16000:
                raise BrokerError('invalid_change', 400)
            if 'appearance' in body:
                # A record that does not exist yet has no files: its images come right after.
                item_id = existing['id'] if existing is not None else None
                values['appearance'] = appearance(body['appearance'], lambda images: self.office.workspace_files.require_images(context, item_id, images))
                if not values['appearance']:
                    del values['appearance']
        else:
            values['name'] = text(body.get('name', values.get('name')), 160, required=True)
            values['layout'] = body.get('layout', values.get('layout', 'table'))
            if values['layout'] not in WORKSPACE_VIEW_LAYOUTS:
                raise BrokerError('invalid_change', 400)
            known = values.get('config', {}).get('filters', [])
            values['config'] = self.view_config(definitions, body.get('config', values.get('config', {})))
            self.validate_view_references(context, definitions, values['config'], access, known)
        return values

    def mutate(self, context, kind, body, database_id=None, item_id=None):
        fields = FIELDS[kind]
        allowed = fields | {'idempotency_key'}
        if item_id is not None:
            allowed |= {'expected_revision'}
        elif kind != 'view':
            allowed |= {'access'}
        if not isinstance(body, dict) or set(body) - allowed:
            raise BrokerError('invalid_change', 400)
        label = 'title' if kind == 'record' else 'name'
        if item_id is None and label not in body:
            raise BrokerError('invalid_change', 400)
        revision = body.get('expected_revision')
        if item_id is not None and (not fields & body.keys() or type(revision) is not int or revision < 1):
            raise BrokerError('invalid_change', 400)
        key = ':'.join((*context, identifier(body.get('idempotency_key'))))
        digest = hashlib.sha256(encode([kind, database_id, item_id, body]).encode()).hexdigest()
        self.db.execute('BEGIN IMMEDIATE')
        try:
            database = self.owned(context, 'database', database_id) if database_id is not None else None
            parent_access = self.access.get('database', database_id) if database is not None else None
            replay = self.db.execute('SELECT * FROM office_workspace_database_requests WHERE scope=?', (key,)).fetchone()
            if replay:
                if replay['digest'] != digest:
                    raise BrokerError('idempotency_conflict', 409)
                saved_id = replay['entity_id']
            else:
                existing = self.owned(context, kind, item_id, database_id) if item_id is not None else None
                if existing is None:
                    self.access.require_edit(context, parent_access)
                    access = self.access.for_create(context, body, parent_access)
                    # Schema changes validate every record. A database editor must
                    # already see each record that can affect those results.
                    if kind == 'record' and access is not None and (parent_access is None
                            or not parent_access.editors <= access.readers):
                        raise BrokerError('workspace_access_conflict', 409)
                else:
                    access = self.access.get(kind, item_id)
                    self.access.require_edit(context, access)
                    if existing['revision'] != revision:
                        raise BrokerError('work_revision_conflict', 409)
                encoded = encode(self.build(context, kind, body, existing, database, access))
                saved_id = self.save(context, kind, database_id, existing, encoded)
                if existing is None:
                    self.access.add(kind, saved_id, access)
                if kind == 'record' and 'document' in body:
                    saved = self.db.execute('SELECT document FROM office_workspace_record_documents WHERE record_id=?', (saved_id,)).fetchone()
                    document = self.office.work_blocks.workspace_document(context, saved_id, body['document'], access=access,
                                                                          previous=json.loads(saved['document']) if saved is not None else None)
                    self.db.execute('''INSERT INTO office_workspace_record_documents VALUES(?,?)
                        ON CONFLICT(record_id) DO UPDATE SET document=excluded.document''', (saved_id, encode(document)))
                self.db.execute('INSERT INTO office_workspace_database_requests VALUES(?,?,?)', (key, digest, saved_id))
            saved = self.owned(context, kind, saved_id, database_id)
            result = self.record_entry(context, saved) if kind == 'record' else self.summary(context, saved)
            self.db.execute('COMMIT')
        except Exception:
            self.db.execute('ROLLBACK')
            raise
        return {'item': result}

    def require_catalog_room(self, context, more=0):
        used = self.db.execute('''SELECT coalesce(sum(length(data)+?),0) FROM office_workspace_database_items item
            WHERE organization=? AND agent=? AND kind IN ('database','view') AND ''' + live('item'), (CATALOG_METADATA_BYTES, *context[:2])).fetchone()[0]
        if used + more > CATALOG_BYTES:
            raise BrokerError('work_limit', 429)

    def save(self, context, kind, database_id, existing, encoded):
        if kind != 'record':
            self.require_catalog_room(context, len(encoded) - len(existing['data']) if existing is not None else len(encoded) + CATALOG_METADATA_BYTES)
        now = time.time()
        if existing is None:
            count = self.db.execute('''SELECT count(*) FROM office_workspace_database_items item
                WHERE organization=? AND agent=? AND kind=? AND database_id IS ? AND ''' + live('item'), (*context[:2], kind, database_id)).fetchone()[0]
            if count >= LIMITS[kind]:
                raise BrokerError('work_limit', 429)
            item_id, revision = str(uuid4()), 1
            self.db.execute('''INSERT INTO office_workspace_database_items
                (id,organization,agent,kind,database_id,data,revision,created,updated) VALUES(?,?,?,?,?,?,?,?,?)''',
                (item_id, *context[:2], kind, database_id, encoded, revision, now, now))
        else:
            item_id, revision = existing['id'], existing['revision'] + 1
            self.db.execute('''UPDATE office_workspace_database_items SET data=?,revision=?,updated=?
                WHERE id=? AND organization=? AND agent=?''', (encoded, revision, now, item_id, *context[:2]))
        self.office.work_registry.audit(context, item_id, 'workspace_' + kind, 'create' if existing is None else 'update', revision)
        return item_id

    def view(self, context, view_id):
        row = self.find(context, 'view', view_id)
        if row is None:
            return None
        view = self.summary(context, row)
        database = self.entry(self.owned(context, 'database', view['database_id']))
        return view | {'properties': database['properties'], 'field_labels': database.get('field_labels', {})}

    def in_order(self, context, database_id, view_id=None):
        """The records of a base in the order people gave them in a view, and the others after, as they were created."""
        return self.db.execute('SELECT item.* ' + VISIBLE_ITEMS + ''' AND item.kind='record' AND item.database_id=? ORDER BY (
                SELECT position FROM office_workspace_order place WHERE place.organization=item.organization AND place.agent=item.agent
                  AND place.scope=? AND place.item_id=item.id) NULLS LAST,item.created,item.id''', (*context, database_id, view_id or database_id)).fetchall()

    def view_rows(self, context, database_id, config, view_id=None):
        database = self.owned(context, 'database', database_id)
        rows = []
        for row in self.in_order(context, database_id, view_id):
            item = self.record_summary(context, row, database)
            item['property_values'] = item.pop('values')
            rows.append(item)
        return select_rows(rows, config, arranged=True)

    def request(self, operation, context, **kwargs):
        action = operation.removeprefix(PREFIX)
        if action == 'list' and not kwargs:
            return self.list(context)
        if action == 'record_list' and 'database_id' in kwargs and not set(kwargs) - {'database_id', 'limit', 'offset', 'view_id'}:
            return self.records(context, **kwargs)
        if action == 'record_get' and set(kwargs) == {'database_id', 'record_id'}:
            return self.record(context, **kwargs)
        if action in MUTATIONS:
            kind, updating = MUTATIONS[action]
            item_field = kind + '_id'
            expected = {'body'} | ({'database_id'} if kind != 'database' else set()) | ({item_field} if updating else set())
            if kwargs.keys() == expected:
                database_id = identifier(kwargs['database_id']) if kind != 'database' else None
                item_id = identifier(kwargs[item_field]) if updating else None
                return self.mutate(context, kind, kwargs['body'], database_id, item_id)
        raise BrokerError('invalid_change', 400)
