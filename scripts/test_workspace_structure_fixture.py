"""The preview importer uses the same workspace operations as the panel."""
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

from backend import test_office_work as fixtures
from scripts.workspace_structure_fixture import StructureFixture, prepare_state


class WorkspaceStructureFixtureTests(unittest.TestCase):
    setUp = fixtures.OfficeWorkTests.setUp
    tearDown = fixtures.OfficeWorkTests.tearDown

    def invoke(self, operation, **kwargs):
        return self.office.request(operation, self.org, self.agent, actor_id=self.actor, **kwargs)

    def test_hierarchy_views_tabs_and_full_page_links_share_one_empty_database(self):
        table = {'type': 'view', 'database': 'catalog', 'view': 'main'}
        gallery = {'database': 'catalog', 'view': 'gallery'}
        manifest = {'pages': [
            {'key': 'child', 'title': 'Rotina', 'parent_key': 'root', 'blocks': [table, {'type': 'database', 'database': 'catalog'}]},
            {'key': 'root', 'title': 'Operações', 'parent_key': None, 'blocks': [
                {'type': 'heading', 'text': 'Procedimentos', 'level': 1},
                {'type': 'toggle', 'text': 'Gestão', 'level': 2, 'blocks': [
                    {'type': 'page', 'key': 'child'},
                    {'type': 'views', 'items': [table, gallery]},
                    {'type': 'divider'},
                ]},
                {'type': 'database', 'database': 'catalog'},
            ]},
        ], 'databases': [{'key': 'catalog', 'title': 'Catálogo', 'description': 'Descrição fictícia da base.', 'fields': [
            {'key': 'name', 'name': 'Título', 'type': 'title'},
            {'key': 'status', 'name': 'Estado', 'type': 'status', 'options': ['Ativo']},
            {'key': 'attachment', 'name': 'Anexo', 'type': 'files'},
        ], 'views': [
            {'key': 'main', 'name': 'Tabela', 'layout': 'table', 'visible': ['name', 'status'],
             'filters': [{'field': 'status', 'operator': 'equals', 'value': 'Ativo'}],
             'sort': [{'field': 'name', 'direction': 'asc'}], 'group_by': 'status'},
            {'key': 'gallery', 'name': 'Galeria', 'layout': 'gallery'},
        ], 'rows': [{'title': 'Linha externa descartada'}]}], 'gaps': ['Texto de diagnóstico da origem']}
        report = StructureFixture(manifest, self.invoke).seed()
        self.assertEqual((report['pages'], report['databases']), (3, 1))
        self.assertEqual(report['gaps'], {'campos files → texto': 1, 'campos status → select': 1, 'lacunas declaradas na origem': 1})
        catalog = self.invoke('office_work_workspace_databases_list')
        database = catalog['databases'][0]
        self.assertEqual([field['type'] for field in database['properties']], ['select', 'text'])
        self.assertEqual(database['description'], 'Descrição fictícia da base.')
        self.assertEqual(database['field_labels'], {'title': 'Título'})
        self.assertEqual(self.invoke('office_work_workspace_databases_record_list', database_id=database['id'])['rows'], [])
        self.assertEqual(self.invoke('office_work_list')['work_items'], [])
        status = database['properties'][0]['id']
        first, second = catalog['views']
        self.assertEqual(first['config']['visible_properties'], ['title', status])
        self.assertEqual(first['config']['group_by'], status)
        self.assertEqual(second['layout'], 'gallery')

        pages = {row['title']: row for row in self.invoke('office_work_workspace_pages_list')['pages']}
        self.assertEqual(pages['Rotina']['parent_id'], pages['Operações']['id'])
        self.assertEqual(pages['Catálogo']['parent_id'], pages['Operações']['id'])
        self.assertEqual(pages['Catálogo']['database_source_id'], database['id'])
        self.assertNotIn('database_source_id', pages['Operações'])
        self.assertNotIn('database_source_id', pages['Rotina'])

        def blocks(title):
            return self.invoke('office_work_workspace_pages_get', page_id=pages[title]['id'])['item']['document']['content']

        heading, toggle, full_page = blocks('Operações')
        summary, link, tabs, rule = toggle['content']
        self.assertEqual((heading['type'], summary['type'], rule['type']), ('heading', 'paragraph', 'horizontalRule'))
        self.assertEqual(link['attrs']['pageId'], pages['Rotina']['id'])
        self.assertEqual(full_page['attrs']['pageId'], blocks('Rotina')[1]['attrs']['pageId'])
        self.assertEqual([view['attrs']['viewId'] for view in tabs['content']], [first['id'], second['id']])
        self.assertEqual(blocks('Catálogo')[0]['type'], 'workspaceViewTabs')
        self.assertEqual(tabs['content'][0]['attrs']['viewId'], blocks('Rotina')[0]['attrs']['viewId'])
        rows = self.invoke('office_work_workspace_pages_block_rows', page_id=pages['Operações']['id'],
                           block_id=tabs['content'][0]['attrs']['blockId'])
        self.assertEqual(rows['rows'], [])
        self.assertEqual(rows['view']['database_id'], database['id'])

    def test_missing_and_cyclic_parents_cannot_start_a_prepared_fixture(self):
        for parent in ('a', 'ausente'):
            with self.subTest(parent=parent), self.assertRaisesRegex(ValueError, 'hierarquia|pai ausente'):
                StructureFixture({'pages': [{'key': 'a', 'title': 'A', 'parent_key': parent}], 'databases': []}, self.invoke).seed()
        self.assertEqual(self.invoke('office_work_workspace_pages_list')['pages'], [])

    def test_preserves_distinct_full_page_tabs_and_links_cross_database_relations(self):
        manifest = {'pages': [{'key': 'root', 'title': 'Central', 'blocks': [
            {'type': 'database', 'database': 'projects', 'items': [{'database': 'projects', 'view': 'table'}]},
            {'type': 'database', 'database': 'projects', 'items': [{'database': 'projects', 'view': 'list'}]},
        ]}], 'databases': [
            {'key': 'projects', 'title': 'Projetos', 'fields': [
                {'key': 'client', 'name': 'Cliente', 'type': 'relation', 'relation_database': 'clients'},
            ], 'views': [{'key': 'table', 'name': 'Tabela', 'layout': 'table'}, {'key': 'list', 'name': 'Lista', 'layout': 'list'}]},
            {'key': 'clients', 'title': 'Clientes', 'fields': [
                {'key': 'project', 'name': 'Projeto', 'type': 'relation', 'relation_database': 'projects'},
            ]},
        ]}
        report = StructureFixture(manifest, self.invoke).seed()
        self.assertEqual(report['pages'], 3)
        catalog = self.invoke('office_work_workspace_databases_list')
        projects, clients = catalog['databases']
        self.assertEqual(projects['properties'][0]['target_database_id'], clients['id'])
        self.assertEqual(clients['properties'][0]['target_database_id'], projects['id'])
        pages = self.invoke('office_work_workspace_pages_list')['pages']
        root = self.invoke('office_work_workspace_pages_get', page_id=next(page['id'] for page in pages if page['title'] == 'Central'))['item']
        proxies = [item['attrs']['pageId'] for item in root['document']['content']]
        self.assertEqual(len(set(proxies)), 2)
        for proxy, view in zip(proxies, catalog['views']):
            page = self.invoke('office_work_workspace_pages_get', page_id=proxy)['item']
            block_id = page['document']['content'][0]['attrs']['blockId']
            result = self.invoke('office_work_workspace_pages_block_rows', page_id=proxy, block_id=block_id)
            self.assertEqual((result['view']['id'], result['view']['database_id']), (view['id'], projects['id']))


class WorkspaceStructureStateTests(unittest.TestCase):
    def test_state_requires_its_own_matching_marker_and_does_not_reseed_edits(self):
        manifest = {'pages': [], 'databases': []}
        calls = []

        def seed(path):
            calls.append(path)
            with sqlite3.connect(path) as connection:
                connection.execute('CREATE TABLE demo (title TEXT NOT NULL)')
                connection.execute("INSERT INTO demo VALUES ('Original')")
            return {'pages': 1}

        with TemporaryDirectory() as tmp:
            directory = Path(tmp) / 'saved'
            database, report = prepare_state(directory, manifest, seed)
            self.assertEqual(report, {'pages': 1})
            self.assertNotEqual(calls[0], database)
            with sqlite3.connect(database) as connection:
                connection.execute("UPDATE demo SET title='Editada'")
            reopened, report = prepare_state(directory, {'databases': [], 'pages': []}, seed)
            self.assertEqual((reopened, report, len(calls)), (database, None, 1))
            with sqlite3.connect(reopened) as connection:
                self.assertEqual(connection.execute('SELECT title FROM demo').fetchone()[0], 'Editada')
            with self.assertRaisesRegex(ValueError, 'outro manifesto'):
                prepare_state(directory, manifest | {'gaps': ['Outro']}, seed)
            foreign = Path(tmp) / 'existing'
            foreign.mkdir()
            with self.assertRaisesRegex(ValueError, 'estado da demo reconhecido'):
                prepare_state(foreign, manifest, seed)
            self.assertEqual(len(calls), 1)

    def test_a_failed_seed_leaves_no_state_directory(self):
        def fail(path):
            path.touch()
            raise ValueError('Manifesto rejeitado')

        with TemporaryDirectory() as tmp:
            directory = Path(tmp) / 'not-published'
            with self.assertRaisesRegex(ValueError, 'Manifesto rejeitado'):
                prepare_state(directory, {'pages': [], 'databases': []}, fail)
            self.assertFalse(directory.exists())

    def test_concurrent_publish_reuses_the_winner_without_replacing_an_existing_directory(self):
        manifest = {'pages': [], 'databases': []}
        with TemporaryDirectory() as tmp:
            destination = Path(tmp) / 'shared'

            def winner(path):
                path.write_text('First published')
                return {'pages': 1}

            def loser(path):
                path.write_text('Discarded')
                prepare_state(destination, manifest, winner)
                return {'pages': 2}

            database, report = prepare_state(destination, manifest, loser)
            self.assertIsNone(report)
            self.assertEqual(database.read_text(), 'First published')

            existing = Path(tmp) / 'existing'
            directory_ids = []

            def unrelated_directory(path):
                path.write_text('Discarded')
                existing.mkdir()
                directory_ids.append(existing.stat().st_ino)
                return {'pages': 3}

            with self.assertRaisesRegex(ValueError, 'estado da demo reconhecido'):
                prepare_state(existing, manifest, unrelated_directory)
            self.assertEqual(existing.stat().st_ino, directory_ids[0])
            self.assertEqual(list(existing.iterdir()), [])
