"""Workspace database storage, scoped saved views and browser authorization."""
import json
import unittest
from unittest.mock import patch
from uuid import uuid4

from backend import test_office_work as fixtures, test_office_workspace_pages as page_fixtures
from backend.office_actions import OfficeActions
from backend.office_workspace_databases import PREFIX
from backend.test_platform import AGENT_A, ORG_A
from backend.work_document import plain_text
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

    def create_page_view(self, view, *, config=None):
        def page(action, **kwargs):
            return self.office.request('office_work_workspace_pages_' + action, self.org, self.agent, actor_id=self.actor, **kwargs)
        item = page('create', body={'title': 'Operações', 'idempotency_key': str(uuid4())})['item']
        document = page_fixtures.linked_view(view['id'])
        if config is not None:
            document['content'][0]['attrs']['config'] = config
        item = page('update', page_id=item['id'], body={'document': document,
                    'expected_revision': item['revision'], 'idempotency_key': str(uuid4())})['item']
        block_id = item['document']['content'][0]['attrs']['blockId']
        return lambda **options: page('block_rows', page_id=item['id'], block_id=block_id, **options)

    def test_restricted_records_filter_lists_views_counts_and_page_routes(self):
        access = {'readers': [self.actor, self.other_actor], 'editors': [self.actor]}
        narrower = {'readers': [self.actor], 'editors': [self.actor]}
        database = self.mutation('create', {'name': 'Privada', 'access': access})
        database_id = database['id']
        secret = self.mutation('record_create', {'title': 'Reservado', 'access': narrower}, database_id=database_id)
        visible = self.mutation('record_create', {'title': 'Visível'}, database_id=database_id)
        view = self.mutation('view_create', {'name': 'Registros'}, database_id=database_id)
        page = self.office.request('office_work_workspace_pages_create', self.org, self.agent, actor_id=self.actor,
            body={'title': 'Privada', 'idempotency_key': str(uuid4()), 'access': access,
                  'database_source_id': database_id, 'document': page_fixtures.linked_view(view['id'])})['item']
        block = page['document']['content'][0]['attrs']['blockId']

        def call(actor, resource, **kwargs):
            return self.office.request('office_work_workspace_' + resource, self.org, self.agent, actor_id=actor, **kwargs)

        invisible = str(uuid4())
        self.assertEqual(call(invisible, 'databases_list'), {'databases': [], 'views': []})
        self.error('not_found', call, invisible, 'databases_record_list', database_id=database_id)
        self.error('not_found', call, invisible, 'pages_block_rows', page_id=page['id'], block_id=block)
        self.error('not_found', call, self.other_actor, 'pages_get', page_id=secret['id'])
        self.error('not_found', call, self.other_actor, 'databases_record_get', database_id=database_id, record_id=secret['id'])
        self.error('workspace_access_read_only', call, self.other_actor, 'databases_record_update', database_id=database_id,
                   record_id=visible['id'], body={'title': 'Inválido', 'expected_revision': visible['revision'],
                                                 'idempotency_key': str(uuid4())})
        for page_data in (call(self.other_actor, 'databases_record_list', database_id=database_id, limit=1),
                          call(self.other_actor, 'pages_block_rows', page_id=page['id'], block_id=block, limit=1)):
            self.assertEqual((page_data['total'], page_data['has_more']), (1, False))
            self.assertEqual([row['id'] for row in page_data['rows']], [visible['id']])

        for body in ({'database_source_id': database_id}, {'document': page_fixtures.linked_view(view['id'])}):
            self.error('workspace_access_conflict', call, self.actor, 'pages_create',
                       body={'title': 'Aberta demais', 'idempotency_key': str(uuid4())} | body)

    def test_relations_and_saved_filters_cannot_publish_restricted_entity_references(self):
        access = {'readers': [self.actor, self.other_actor], 'editors': [self.actor]}
        narrower = {'readers': [self.actor], 'editors': [self.actor]}
        target = self.mutation('create', {'name': 'Restrita', 'access': access})
        target_id = target['id']
        secret = self.mutation('record_create', {'title': 'Reservado', 'access': narrower}, database_id=target_id)
        relation = property_definition('Projeto', 'relation') | {'target_database_id': target_id}
        self.error('workspace_access_conflict', self.mutation, 'create', {'name': 'Comum', 'properties': [relation]})
        source = self.mutation('create', {'name': 'Fonte', 'access': access, 'properties': [relation]})
        source_id = source['id']
        values = {relation['id']: [secret['id']]}
        self.error('workspace_access_conflict', self.mutation, 'record_create', {'title': 'Comum', 'values': values}, database_id=source_id)
        alias = self.mutation('record_create', {'title': 'Restrito', 'access': narrower, 'values': values}, database_id=source_id)
        self.assertEqual(alias['relation_titles'], {secret['id']: 'Reservado'})
        config = {'filters': [{'field': relation['id'], 'operator': 'equals', 'value': secret['id']}]}
        self.error('workspace_access_conflict', self.mutation, 'view_create', {'name': 'Filtro', 'config': config}, database_id=source_id)
        view = self.mutation('view_create', {'name': 'Registros'}, database_id=source_id)
        doc = page_fixtures.linked_view(view['id'])
        doc['content'][0]['attrs']['config'] = config
        self.error('workspace_access_conflict', self.office.request, 'office_work_workspace_pages_create',
                   self.org, self.agent, actor_id=self.actor,
                   body={'title': 'Filtro', 'document': doc, 'access': access, 'idempotency_key': str(uuid4())})

    def test_gallery_is_available_as_a_saved_view_and_as_a_local_layout(self):
        stage = property_definition('Etapa', 'select', ['Ativo'])
        db = self.mutation('create', {'name': 'Processos', 'properties': [stage]})
        visible = ['title', stage['id']]
        record = self.mutation('record_create', {'title': 'Catálogo', 'values': {stage['id']: 'Ativo'}}, database_id=db['id'])
        gallery = self.mutation('view_create', {'name': 'Galeria', 'layout': 'gallery',
                                 'config': {'visible_properties': visible}}, database_id=db['id'])
        table = self.mutation('view_create', {'name': 'Tabela', 'layout': 'table'}, database_id=db['id'])
        saved = self.create_page_view(gallery)()
        linked = self.create_page_view(table, config={'layout': 'gallery', 'visible_properties': visible})()
        for result in (saved, linked):
            self.assertEqual(result['view']['layout'], 'gallery')
            self.assertEqual(result['view']['config']['visible_properties'], visible)
            self.assertEqual([row['id'] for row in result['rows']], [record['id']])
        self.assertEqual(self.office.workspace_databases.view((self.org, self.agent, self.actor), table['id'])['layout'], 'table')

    def test_timeline_date_fields_are_validated_and_local_end_can_be_cleared(self):
        start = property_definition('Início', 'date')
        end = property_definition('Fim', 'date')
        text = property_definition('Observação')
        db = self.mutation('create', {'name': 'Projetos', 'properties': [start, end, text]})
        config = {'calendar_date_field': start['id'], 'timeline_end_field': end['id']}
        timeline = self.mutation('view_create', {'name': 'Prazos', 'layout': 'timeline', 'config': config}, database_id=db['id'])
        self.assertEqual(self.create_page_view(timeline)()['view']['config']['timeline_end_field'], end['id'])
        local = self.create_page_view(timeline, config={'timeline_end_field': None})()
        self.assertNotIn('timeline_end_field', local['view']['config'])
        self.assertEqual(local['view']['config']['calendar_date_field'], start['id'])
        self.error('invalid_change', self.mutation, 'view_create', {
            'name': 'Inválido', 'layout': 'timeline', 'config': config | {'timeline_end_field': text['id']},
        }, database_id=db['id'])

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
        self.assertEqual(self.request('record_list', database_id=db_id)['rows'], [{k: v for k, v in updated.items() if k != 'document'}])
        self.assertEqual(self.request('list'), {'databases': [db], 'views': []})

    def test_grouped_status_filters_match_the_union_of_exact_choices(self):
        field = property_definition('Fase', 'select', ['Novo', 'Em revisão', 'Concluído'])
        db = self.mutation('create', {'name': 'Processos', 'properties': [field]})
        for status in field['options']:
            self.mutation('record_create', {'title': status, 'values': {field['id']: status}}, database_id=db['id'])
        rule = {'operator': 'is_any_of', 'field': field['id'], 'value': ['Novo', 'Em revisão']}
        view = self.mutation('view_create', {'name': 'Em aberto', 'config': {'filters': [rule]}}, database_id=db['id'])
        self.assertCountEqual([row['title'] for row in self.create_page_view(view)()['rows']], rule['value'])
        self.error('invalid_change', self.mutation, 'view_create',
                   {'name': 'Filtro inválido', 'config': {'filters': [rule | {'value': []}]}}, database_id=db['id'])

    def test_relation_values_resolve_live_titles_and_require_the_declared_database(self):
        target = self.mutation('create', {'name': 'Projetos'})
        project = self.mutation('record_create', {'title': 'Projeto inicial'}, database_id=target['id'])
        relation = property_definition('Projeto', 'relation') | {'target_database_id': target['id']}
        source = self.mutation('create', {'name': 'Processos', 'properties': [relation]})
        body = {'title': 'Processo', 'values': {relation['id']: [project['id']]}}
        record = self.mutation('record_create', body, database_id=source['id'])
        self.assertEqual(record['relation_titles'], {project['id']: 'Projeto inicial'})
        self.mutation('record_update', {'title': 'Projeto renomeado', 'expected_revision': project['revision']},
                      database_id=target['id'], record_id=project['id'])
        view = self.mutation('view_create', {'name': 'Processos'}, database_id=source['id'])
        self.assertEqual(self.create_page_view(view)()['rows'][0]['relation_titles'], {project['id']: 'Projeto renomeado'})
        self.error('not_found', self.mutation, 'record_create',
                   body | {'values': {relation['id']: [record['id']]}}, database_id=source['id'])
        self.error('invalid_change', self.mutation, 'record_create',
                   body | {'values': {relation['id']: [project['id'], project['id']]}}, database_id=source['id'])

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
        self.assertEqual(self.request('record_list', database_id=db_id)['rows'], [{k: v for k, v in record.items() if k != 'document'}])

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

    def test_optional_description_is_updated_and_cleared_in_the_catalog(self):
        body = {'name': 'Contatos', 'description': '  Descrição curta.\nSegunda linha.  ', 'idempotency_key': str(uuid4())}
        database = self.request('create', body=body)['item']
        self.assertEqual(database['description'], 'Descrição curta.\nSegunda linha.')
        self.assertEqual(self.request('create', body=body)['item'], database)
        renamed = self.mutation('update', {'name': 'Catálogo', 'expected_revision': database['revision']}, database_id=database['id'])
        self.assertEqual(renamed['description'], database['description'])
        self.error('invalid_change', self.mutation, 'update', {'description': 'x' * 8001, 'expected_revision': renamed['revision']}, database_id=database['id'])
        edited = self.mutation('update', {'description': 'Nova descrição.', 'expected_revision': renamed['revision']}, database_id=database['id'])
        self.assertEqual(self.request('list')['databases'], [edited])
        cleared = self.mutation('update', {'description': None, 'expected_revision': edited['revision']}, database_id=database['id'])
        self.assertNotIn('description', cleared)
        self.assertEqual(self.request('list')['databases'], [cleared])

    def test_record_documents_share_revision_and_idempotency_across_both_routes(self):
        property = property_definition('Área')
        database = self.mutation('create', {'name': 'Clientes', 'properties': [property]})
        db_id = database['id']
        unrelated = self.mutation('create', {'name': 'Outra base'})
        doc = page_fixtures.paragraph('Registro privado no corpo')
        record = self.mutation('record_create', {'title': 'Empresa', 'document': doc, 'values': {property['id']: 'Contas'}}, database_id=db_id)
        record_id = record['id']
        self.assertEqual(plain_text(record['document']), 'Registro privado no corpo')
        self.error('not_found', self.request, 'record_get', database_id=unrelated['id'], record_id=record_id)

        def page(action, **kwargs):
            return self.office.request('office_work_workspace_pages_' + action, self.org, self.agent, actor_id=self.actor, **kwargs)
        self.assertEqual(page('get', page_id=record_id)['item'], record | {'parent_id': None})
        self.assertEqual(page('list'), {'pages': []})
        view = self.mutation('view_create', {'name': 'Todos os clientes'}, database_id=db_id)
        doc = page_fixtures.linked_view(view['id'])
        change = {'title': 'Conta', 'document': doc, 'expected_revision': record['revision'], 'idempotency_key': str(uuid4())}
        updated = page('update', page_id=record_id, body=change)['item']
        self.assertEqual(updated['values'], record['values'])
        self.assertEqual(updated['revision'], record['revision'] + 1)
        replay = self.request('record_update', database_id=db_id, record_id=record_id, body=change)['item']
        self.assertEqual(replay | {'parent_id': None}, updated)
        self.error('work_revision_conflict', self.request, 'record_update', database_id=db_id, record_id=record_id,
                   body=change | {'idempotency_key': str(uuid4())})

        block_id = updated['document']['content'][0]['attrs']['blockId']
        filtered = page('block_rows', page_id=record_id, block_id=block_id)
        self.assertEqual([row['id'] for row in filtered['rows']], [record_id])
        self.assertNotIn('document', filtered['rows'][0])
        self.assertNotIn('document', self.request('record_list', database_id=db_id)['rows'][0])

        file_doc = {'type': 'doc', 'content': [{'type': 'fileAttachment', 'attrs': {'attachmentId': str(uuid4())}}]}
        self.error('workspace_page_attachments_unsupported', self.mutation, 'record_update',
                   {'document': file_doc, 'title': 'Descartado', 'expected_revision': updated['revision']},
                   database_id=db_id, record_id=record_id)
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=fixtures.NoRuntime())
        self.assertEqual(page('get', page_id=record_id)['item'], updated)
        self.assertEqual(self.request('record_get', database_id=db_id, record_id=record_id)['item'], replay)

    def test_blocks_use_independent_filters_and_layouts_with_live_records(self):
        database = self.mutation('create', {'name': 'Funil'})
        database_id = database['id']
        source = self.mutation('view_create', {'name': 'Todos', 'layout': 'table', 'config': {'sort': 'title'}}, database_id=database_id)
        first = self.mutation('record_create', {'title': 'Alfa'}, database_id=database_id)
        second = self.mutation('record_create', {'title': 'Beta'}, database_id=database_id)
        config = {'layout': 'board', 'filters': [{'field': 'title', 'operator': 'equals', 'value': 'Alfa'}]}
        doc = {'type': 'doc', 'content': [
            {'type': 'linkedWorkView', 'attrs': {'viewId': source['id'], 'config': config}},
            {'type': 'linkedWorkView', 'attrs': {'viewId': source['id'], 'config': config | {
                'layout': 'list', 'filters': [{'field': 'title', 'operator': 'equals', 'value': 'Beta'}]}}},
            {'type': 'linkedWorkView', 'attrs': {'viewId': source['id'], 'config': None}},
        ]}
        def page(action, **kwargs):
            return self.office.request('office_work_workspace_pages_' + action, self.org, self.agent, actor_id=self.actor, **kwargs)
        item = page('create', body={'title': 'Visões', 'document': doc, 'idempotency_key': str(uuid4())})['item']
        blocks = item['document']['content']

        def rows(index):
            return page('block_rows', page_id=item['id'], block_id=blocks[index]['attrs']['blockId'])

        for index, layout, expected in [(0, 'board', [first['id']]), (1, 'list', [second['id']]), (2, 'table', [first['id'], second['id']])]:
            result = rows(index)
            self.assertEqual(result['view']['layout'], layout)
            self.assertEqual(result['view']['config']['sort'], [{'field': 'title', 'direction': 'asc'}])
            self.assertEqual([row['id'] for row in result['rows']], expected)
        self.assertEqual(self.request('list')['views'], [source])
        self.mutation('record_update', {'title': 'Beta', 'expected_revision': first['revision']}, database_id=database_id, record_id=first['id'])
        self.assertEqual(rows(0)['total'], 0)
        self.assertEqual({row['id'] for row in rows(1)['rows']}, {first['id'], second['id']})
        self.assertEqual(rows(2)['total'], 2)
        for invalid in ({'layout': 'invalid'}, {'sort': str(uuid4())}, {'database_id': database_id}):
            malformed = {'type': 'doc', 'content': [{'type': 'linkedWorkView', 'attrs': {'viewId': source['id'], 'config': invalid}}]}
            self.error('invalid_change', page, 'update', page_id=item['id'], body={'document': malformed,
                       'expected_revision': item['revision'], 'idempotency_key': str(uuid4())})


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
        self.assertNotIn('document', records['rows'][0])
        record_path = self.path(database_path + '/records/' + record['id'])
        detail = self.client.get(record_path, headers=read_headers)
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()['item']['title'], 'Serviços')
        self.assertEqual(detail.json()['item']['document']['type'], 'doc')
        self.assertEqual(self.client.get(record_path, headers=self.headers('token-b')).status_code, 404)
        self.assertEqual(self.client.get(self.path(database_path + '/records'), headers=self.headers('token-b')).status_code, 404)
