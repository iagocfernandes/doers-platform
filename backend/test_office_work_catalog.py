"""Catalog extensions preserve legacy rows and enforce the organization boundary and private conversation ownership."""
import unittest
from uuid import uuid4

from backend.office_actions import OfficeActions
from backend.test_office_work import NoRuntime
from backend import test_office_work as fixtures


class OfficeWorkCatalogTests(unittest.TestCase):
    setUp = fixtures.OfficeWorkTests.setUp
    tearDown = fixtures.OfficeWorkTests.tearDown
    request = fixtures.OfficeWorkTests.request
    create = fixtures.OfficeWorkTests.create
    update = fixtures.OfficeWorkTests.update
    error = fixtures.OfficeWorkTests.error

    def catalog(self, kind, **fields):
        return self.request(kind + '_create', body={'idempotency_key': str(uuid4()), **fields})['item']

    def change_catalog(self, kind, item, **fields):
        return self.request(kind + '_update', entity_id=item['id'], body={
            'idempotency_key': str(uuid4()), 'expected_revision': item['revision'], **fields})['item']

    def test_catalog_durability_task_metadata_and_legacy_defaults(self):
        _, legacy = self.create()
        self.office.db.execute('DELETE FROM office_work_metadata WHERE work_id=?', (legacy['work_id'],))
        self.assertEqual(self.request('get', work_id=legacy['work_id'])['item']['priority'], 'normal')
        project = self.catalog('projects', name='Lançamento', status='active', due_at='2026-11-20')
        prop = self.catalog('properties', name='Canal', type='select', options=['Site', 'Email'])
        _, task = self.create(project_id=project['id'], priority='urgent', expected_delivery='PDF final',
                              property_values={prop['id']: 'Site'})
        view = self.catalog('views', name='Calendário editorial', layout='calendar', config={
            'filters': {'project_id': project['id']}, 'sort': [{'field': 'due_at', 'direction': 'asc'}],
            'visible_properties': [prop['id']], 'calendar_date_field': 'due_at'})
        changed = self.change_catalog('projects', project, status='completed')
        self.assertEqual(changed['revision'], 2)
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=NoRuntime())
        snapshot = self.request('list')
        item = next(item for item in snapshot['work_items'] if item['id'] == task['work_id'])
        self.assertEqual((item['project_id'], item['priority'], item['expected_delivery']), (project['id'], 'urgent', 'PDF final'))
        self.assertEqual(item['property_values'], {prop['id']: 'Site'})
        self.assertEqual(snapshot['views'][0]['id'], view['id'])
        self.assertEqual(snapshot['projects'][0]['status'], 'completed')
        self.assertEqual(snapshot['property_definitions'][0]['type'], 'select')
        self.assertEqual(len(self.office.db.execute('PRAGMA table_info(office_work_items)').fetchall()), 15)

    def test_catalog_ownership_revisions_and_idempotency(self):
        for kind, values in [('projects', {'name': 'Privado'}), ('properties', {'name': 'Campo', 'type': 'text'}),
                             ('views', {'name': 'Tabela'})]:
            body = {'idempotency_key': str(uuid4()), **values}
            created = self.request(kind + '_create', body=body)
            replay = self.request(kind + '_create', body=body)
            self.assertEqual(created['entity_id'], replay['entity_id'])
            item = self.change_catalog(kind, created['item'], name='Editado')
            self.assertEqual(item['revision'], 2)
            self.assertEqual(self.request(kind + '_create', body=body)['item']['name'], 'Editado')
            self.error('idempotency_conflict', self.request, kind + '_create', body={**body, 'name': 'Outro'})
            self.error('work_revision_conflict', self.change_catalog, kind, created['item'], name='Obsoleto')
            for context in [(self.other_org, self.agent, self.actor),
                            (self.org, self.other_agent, self.actor)]:
                self.error('not_found', self.office.request, 'office_work_' + kind + '_update', *context,
                           entity_id=item['id'], body={'idempotency_key': str(uuid4()), 'expected_revision': 2, 'name': 'Forjado'})
        foreign = self.office.request('office_work_projects_create', self.other_org, self.agent, self.other_actor,
                                     body={'idempotency_key': str(uuid4()), 'name': 'Foreign'})['item']
        self.error('not_found', self.create, project_id=foreign['id'])
        prop = self.office.request('office_work_properties_create', self.other_org, self.agent, self.other_actor,
                                  body={'idempotency_key': str(uuid4()), 'name': 'Foreign', 'type': 'text'})['item']
        self.error('not_found', self.create, property_values={prop['id']: 'secret'})

    def test_typed_values_validation_and_definition_edits(self):
        cases = [('text', [], 'Texto', False), ('number', [], 1.5, True), ('checkbox', [], True, 1),
                 ('date', [], '2026-11-15', '2026-11-99'), ('select', ['A', 'B'], 'A', 'C'),
                 ('multi_select', ['A', 'B'], ['A'], ['A', 'A'])]
        for kind, options, valid, invalid in cases:
            prop = self.catalog('properties', name=kind, type=kind, options=options)
            _, created = self.create(property_values={prop['id']: valid})
            self.error('invalid_change', self.create, property_values={prop['id']: invalid})
            _, cleared = self.update(created['item'], property_values={prop['id']: None})
            self.assertIsNone(cleared['item']['property_values'][prop['id']])
        prop = self.catalog('properties', name='Canal', type='select', options=['A', 'B'])
        self.create(property_values={prop['id']: 'A'})
        self.error('invalid_change', self.change_catalog, 'properties', prop, options=['B'])
        self.error('invalid_change', self.change_catalog, 'properties', prop, type='number', options=[])
        self.assertEqual(self.change_catalog('properties', prop, options=['A', 'B', 'C'])['revision'], 2)
        for value in [float('nan'), float('inf'), 10 ** 400]:
            number = self.catalog('properties', name='Número', type='number')
            self.error('invalid_change', self.create, property_values={number['id']: value})

    def test_offset_pagination_filters_and_complete_traversal(self):
        project = self.catalog('projects', name='Projeto')
        for index in range(105):
            self.create(title=f'Tarefa {index}', project_id=project['id'] if index % 2 else None)
        first = self.request('list')
        self.assertEqual((len(first['work_items']), first['total'], first['next_offset']), (100, 105, 100))
        last = self.request('list', offset=first['next_offset'])
        self.assertEqual((len(last['work_items']), last['total'], last['next_offset']), (5, 105, None))
        self.assertEqual(len({item['id'] for item in first['work_items'] + last['work_items']}), 105)
        filtered = self.request('list', project_id=project['id'], offset=50)
        self.assertEqual((filtered['total'], len(filtered['work_items'])), (52, 2))
        for value in [-1, 2 ** 31, True, '1']:
            self.error('invalid_change', self.request, 'list', offset=value)

    def test_strict_catalog_inputs_and_execution_edit_guard(self):
        invalid = [('projects', {'name': ''}), ('projects', {'name': 'P', 'status': []}),
                   ('properties', {'name': 'P', 'type': 'bad'}), ('properties', {'name': 'P', 'type': 'text', 'options': ['A']}),
                   ('properties', {'name': 'P', 'type': 'select', 'options': ['A', 'A']}),
                   ('views', {'name': 'V', 'layout': 'bad'}), ('views', {'name': 'V', 'config': {'unknown': 1}}),
                   ('views', {'name': 'V', 'config': {'filters': {'value': float('nan')}}}),
                   ('views', {'name': 'V', 'config': {'visible_properties': [1]}})]
        for kind, fields in invalid:
            self.error('invalid_change', self.catalog, kind, **fields)
        _, created = self.create()
        class ActiveExecution:
            def describe(self, work_id, context=None):
                return {'state': 'running'}
            def is_active(self, work_id):
                return True
        self.office.work_execution = ActiveExecution()
        self.error('work_execution_active', self.update, created['item'], title='Modificado')
        _, changed = self.update(created['item'], priority='high')
        self.assertEqual(changed['item']['execution']['state'], 'running')
        self.assertEqual(changed['item']['priority'], 'high')


if __name__ == '__main__':
    unittest.main()
