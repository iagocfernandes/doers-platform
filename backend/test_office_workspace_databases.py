"""Workspace database storage, scoped saved views and browser authorization."""
import json
import unittest
from unittest.mock import patch
from uuid import uuid4

from backend import test_office_work as fixtures, test_office_workspace_pages as page_fixtures
from backend.office_actions import OfficeActions
from backend.office_workspace_databases import PREFIX
from backend.test_platform import AGENT_A, ORG_A
from backend.work_view import ROW_PAGE_BYTES


def property_definition(name, kind='text', options=()):
    return {'id': str(uuid4()), 'name': name, 'type': kind, 'options': list(options)}


class WorkspaceDatabaseTests(unittest.TestCase):
    setUp = fixtures.OfficeWorkTests.setUp
    tearDown = fixtures.OfficeWorkTests.tearDown
    error = fixtures.OfficeWorkTests.error

    def request(self, action, **kwargs):
        return self.office.request(PREFIX + action, self.org, self.agent, actor_id=self.actor, **kwargs)

    def mutation(self, action, body, **scope):
        return self.request(action, body={'idempotency_key': str(uuid4())} | body, **scope)['item']

    def create_page_view(self, view):
        def page(action, **kwargs):
            return self.office.request('office_work_workspace_pages_' + action, self.org, self.agent, actor_id=self.actor, **kwargs)
        item = page('create', body={'title': 'Operações', 'idempotency_key': str(uuid4())})['item']
        document = page_fixtures.linked_view(view['id'])
        item = page('update', page_id=item['id'], body={'document': document,
                    'expected_revision': item['revision'], 'idempotency_key': str(uuid4())})['item']
        block_id = item['document']['content'][0]['attrs']['blockId']
        return lambda **options: page('block_rows', page_id=item['id'], block_id=block_id, **options)

    def test_durable_typed_values_partial_updates_and_idempotency(self):
        props = [property_definition('Contato'), property_definition('Valor', 'number'),
                 property_definition('Fase', 'select', ['Abordagem', 'Fechado']),
                 property_definition('Produtos', 'multi_select', ['API', 'Office']),
                 property_definition('Prazo', 'date'), property_definition('Pago', 'checkbox')]
        original = ['Ana', 2.5, 'Fechado', ['API', 'Office'], '2026-11-20', True]
        db = self.mutation('create', {'name': 'Contatos', 'properties': props})
        db_id = db['id']
        ids = [prop['id'] for prop in props]
        values = dict(zip(ids, original))
        body = {'title': 'Empresa', 'values': values, 'idempotency_key': str(uuid4())}
        record = self.request('record_create', database_id=db_id, body=body)['item']
        self.assertEqual(record['values'], values)
        self.error('idempotency_conflict', self.request, 'record_create', database_id=db_id, body=body | {'title': 'Duplicata'})
        change = {'title': 'Cliente', 'values': {ids[0]: None, ids[5]: False},
                  'expected_revision': record['revision'], 'idempotency_key': str(uuid4())}
        updated = self.request('record_update', database_id=db_id, record_id=record['id'], body=change)['item']
        self.assertEqual(updated['values'], {key: value for key, value in values.items() if key != ids[0]} | {ids[5]: False})
        self.error('work_revision_conflict', self.request, 'record_update', database_id=db_id, record_id=record['id'],
                   body=change | {'idempotency_key': str(uuid4())})
        for key, bad in zip(ids, [9, True, 'Outro', ['API', 'API'], '2026-11-31', 1]):
            self.error('invalid_change', self.mutation, 'record_create', {'title': 'Inválido', 'values': {key: bad}}, database_id=db_id)
        self.error('invalid_change', self.mutation, 'record_create', {'title': 'Inválido', 'values': {str(uuid4()): 1}}, database_id=db_id)

        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=fixtures.NoRuntime())
        self.assertEqual(self.request('record_create', database_id=db_id, body=body)['item'], updated)
        self.assertEqual(self.request('record_update', database_id=db_id, record_id=record['id'], body=change)['item'], updated)
        self.assertEqual(self.request('record_list', database_id=db_id)['rows'], [updated])
        self.assertEqual(self.request('list'), {'databases': [db], 'views': []})

    def test_schema_changes_preserve_records_and_saved_view_columns(self):
        status = property_definition('Fase', 'select', ['Aberto', 'Ganho'])
        due = property_definition('Prazo', 'date')
        db = self.mutation('create', {'name': 'Pipeline', 'properties': [status, due]})
        db_id = db['id']
        record = self.mutation('record_create', {'title': 'Loja', 'values': {status['id']: 'Aberto'}}, database_id=db_id)
        self.mutation('view_create', {'name': 'Calendário', 'layout': 'calendar',
                      'config': {'calendar_date_field': due['id'], 'visible_properties': ['title', status['id']]}}, database_id=db_id)
        for invalid in [[due], [status], [status | {'options': ['Ganho']}, due], [status, due | {'type': 'text'}]]:
            self.error('workspace_database_schema_conflict', self.mutation, 'update',
                       {'properties': invalid, 'expected_revision': db['revision']}, database_id=db_id)
        self.error('invalid_change', self.mutation, 'update',
                   {'properties': [status, status], 'expected_revision': db['revision']}, database_id=db_id)
        props = [status | {'name': 'Etapa', 'options': ['Aberto', 'Ganho', 'Perdido']}, due, {'name': 'Anotações', 'type': 'text'}]
        updated = self.mutation('update', {'name': 'Vendas', 'properties': props, 'expected_revision': db['revision']}, database_id=db_id)
        self.assertEqual(updated['revision'], db['revision'] + 1)
        self.assertEqual([prop['name'] for prop in updated['properties']], ['Etapa', 'Prazo', 'Anotações'])
        self.assertEqual(self.request('record_list', database_id=db_id)['rows'], [record])

    def test_saved_views_link_to_current_records_and_are_scoped_to_their_database(self):
        stage = property_definition('Etapa', 'select', ['Sim', 'Não'])
        db = self.mutation('create', {'name': 'Clientes', 'properties': [stage]})
        unrelated = self.mutation('create', {'name': 'Outro', 'properties': [stage]})
        db_id = db['id']
        config = {'filters': [{'field': stage['id'], 'operator': 'equals', 'value': 'Sim'}],
                  'sort': [{'field': 'title', 'direction': 'asc'}], 'group_by': stage['id'],
                  'visible_properties': ['title', stage['id']]}
        view = self.mutation('view_create', {'name': 'Ativos', 'layout': 'board', 'config': config}, database_id=db_id)
        query = self.create_page_view(view)
        def create_record(title, option, database_id=db_id):
            return self.mutation('record_create', {'title': title, 'values': {stage['id']: option}}, database_id=database_id)
        zeta, alpha = create_record('Zulu', 'Sim'), create_record('Alfa', 'Sim')
        create_record('Excluído', 'Não')
        create_record('Outra base', 'Sim', unrelated['id'])
        result = query(limit=1)
        self.assertEqual(result['view']['properties'], db['properties'])
        self.assertEqual(result['rows'][0]['property_values'], alpha['values'])
        self.assertEqual((result['rows'][0]['id'], result['total'], result['has_more'], result['next_offset']), (alpha['id'], 2, True, 1))
        self.assertNotIn('values', result['rows'][0])
        self.mutation('record_update', {'values': {stage['id']: 'Não'}, 'expected_revision': alpha['revision']},
                      database_id=db_id, record_id=alpha['id'])
        self.assertEqual([row['id'] for row in query()['rows']], [zeta['id']])
        saved = self.mutation('view_update', {'layout': 'list', 'expected_revision': view['revision']}, database_id=db_id, view_id=view['id'])
        self.assertEqual((query()['view']['revision'], query()['view']['layout']), (saved['revision'], 'list'))
        self.error('not_found', self.mutation, 'view_update', {'name': 'Outra', 'expected_revision': saved['revision']},
                   database_id=unrelated['id'], view_id=view['id'])
        self.error('not_found', self.mutation, 'record_update', {'title': 'Outra', 'expected_revision': zeta['revision']},
                   database_id=unrelated['id'], record_id=zeta['id'])
        self.error('not_found', self.office.request, 'office_work_create', self.org, self.agent, actor_id=self.actor,
                   body={'title': 'Tarefa', 'document': page_fixtures.linked_view(view['id']), 'idempotency_key': str(uuid4())})

        for org, agent in ((self.other_org, self.agent), (self.org, self.other_agent)):
            def request(action, **kwargs):
                return self.office.request(PREFIX + action, org, agent, actor_id=self.actor, **kwargs)
            self.assertEqual(request('list'), {'databases': [], 'views': []})
            self.error('not_found', request, 'record_list', database_id=db_id)
            page = self.office.request('office_work_workspace_pages_create', org, agent, actor_id=self.actor,
                                      body={'title': 'Privado', 'idempotency_key': str(uuid4())})['item']
            self.error('not_found', self.office.request, 'office_work_workspace_pages_update', org, agent, actor_id=self.actor,
                       page_id=page['id'], body={'document': page_fixtures.linked_view(view['id']),
                       'expected_revision': page['revision'], 'idempotency_key': str(uuid4())})

    def test_budgeted_pages_continue_until_all_large_rows_are_reachable(self):
        field = property_definition('Anotações')
        db = self.mutation('create', {'name': 'Arquivo', 'properties': [field]})
        database_id = db['id']
        values = {field['id']: 'ç' * 1980}
        expected = {self.mutation('record_create', {'title': str(index), 'values': values},
                                  database_id=database_id)['id'] for index in range(48)}
        view = self.mutation('view_create', {'name': 'Relatório'}, database_id=database_id)
        for fetch in (lambda **options: self.request('record_list', database_id=database_id, **options), self.create_page_view(view)):
            first = fetch(limit=50)
            self.assertTrue(first['has_more'])
            self.assertLess(len(json.dumps(first['rows'])), ROW_PAGE_BYTES)
            rest = fetch(limit=50, offset=first['next_offset'])
            self.assertFalse(rest['has_more'])
            self.assertEqual({row['id'] for row in first['rows'] + rest['rows']}, expected)
        with patch('backend.office_workspace_databases.CATALOG_BYTES', 600):
            self.error('work_limit', self.mutation, 'create', {'name': 'Acima da cota'})
        self.assertEqual(self.request('list')['databases'], [db])

    def test_a_view_can_display_all_custom_and_builtin_columns(self):
        properties = [property_definition('Coluna ' + str(index)) for index in range(50)]
        db = self.mutation('create', {'name': 'Contatos', 'properties': properties})
        columns = ['title', 'created_at', 'updated_at'] + [prop['id'] for prop in properties]
        view = self.mutation('view_create', {'name': 'Tudo', 'config': {'visible_properties': columns}}, database_id=db['id'])
        self.assertEqual(view['config']['visible_properties'], columns)


class WorkspaceDatabaseApiTests(unittest.TestCase):
    setUp = page_fixtures.WorkspacePagesApiTests.setUp
    tearDown = page_fixtures.WorkspacePagesApiTests.tearDown
    upstream = page_fixtures.WorkspacePagesApiTests.upstream
    headers = page_fixtures.WorkspacePagesApiTests.headers

    def path(self, suffix=''):
        return f'/api/agents/{AGENT_A}/work/workspace-databases{suffix}?organization_id={ORG_A}'

    def test_all_mutations_check_current_role_and_origin(self):
        read_headers = self.headers()
        headers = read_headers | {'Origin': 'http://127.0.0.1:4187'}
        body = {'name': 'Clientes', 'idempotency_key': str(uuid4())}
        self.assertEqual(self.client.post(self.path(), headers=headers, json=body).status_code, 403)
        self.role = 'owner'
        database = self.client.post(self.path(), headers=headers, json=body).json()['item']
        database_path = '/' + database['id']
        record = self.client.post(self.path(database_path + '/records'), headers=headers,
                                  json={'title': 'Varejo', 'idempotency_key': str(uuid4())}).json()['item']
        view = self.client.post(self.path(database_path + '/views'), headers=headers,
                                json={'name': 'Todos', 'idempotency_key': str(uuid4())}).json()['item']
        for prefix, object_id, patch_body in [('', database['id'], {'name': 'Prospects'}),
                                            (database_path + '/records', record['id'], {'title': 'Serviços'}),
                                            (database_path + '/views', view['id'], {'layout': 'calendar'})]:
            patch_body |= {'idempotency_key': str(uuid4()), 'expected_revision': 1}
            path = self.path(prefix + '/' + object_id.upper())
            self.assertEqual(self.client.patch(path, headers=read_headers, json=patch_body).status_code, 400)
            self.assertEqual(self.client.patch(path, headers=headers, json=patch_body).status_code, 200)
            self.role = 'viewer'
            self.assertEqual(self.client.patch(path, headers=headers, json=patch_body).status_code, 403)
            self.role = 'operator'
        self.role = 'viewer'
        catalog = self.client.get(self.path(), headers=read_headers).json()
        self.assertEqual([db['name'] for db in catalog['databases']], ['Prospects'])
        self.assertTrue(catalog['read_only'])
        self.assertEqual(catalog['views'][0]['layout'], 'calendar')
        records = self.client.get(self.path(database_path + '/records') + '&limit=1', headers=read_headers).json()
        self.assertEqual([row['title'] for row in records['rows']], ['Serviços'])
        self.assertEqual(self.client.get(self.path(database_path + '/records'), headers=self.headers('token-b')).status_code, 404)
