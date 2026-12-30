"""Durability, scope, hierarchy and live task views for workspace pages."""
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from backend import test_office_work as fixtures, test_platform as http_fixtures
from backend.app import create_app
from backend.office_actions import OfficeActions
from backend.office_workspace_pages import MAX_PAGES, MAX_PARENT_DEPTH
from backend.test_platform import AGENT_A, ORG_A, USER_A
from backend.work_document import plain_text


def paragraph(value):
    return {'type': 'doc', 'content': [{'type': 'paragraph', 'content': [{'type': 'text', 'text': value}]}]}


def linked_view(view_id):
    return {'type': 'doc', 'content': [{'type': 'linkedWorkView', 'attrs': {'viewId': view_id}}]}


class WorkspacePagesTests(unittest.TestCase):
    setUp = fixtures.OfficeWorkTests.setUp
    tearDown = fixtures.OfficeWorkTests.tearDown
    request = fixtures.OfficeWorkTests.request
    error = fixtures.OfficeWorkTests.error

    def pages(self, operation, **kwargs):
        return self.request('workspace_pages_' + operation, **kwargs)

    def create(self, title, parent_id=None):
        return self.pages('create', body={'title': title, 'parent_id': parent_id, 'idempotency_key': str(uuid4())})['item']

    def update(self, item, **changes):
        return self.pages('update', page_id=item['id'], body={'expected_revision': item['revision'],
                          'idempotency_key': str(uuid4())} | changes)['item']

    def test_restricted_page_inherits_access_and_rejects_broader_links(self):
        outsider = str(uuid4())
        access = {'readers': [self.actor, self.other_actor], 'editors': [self.actor]}
        body = {'title': 'Restrita', 'access': access, 'idempotency_key': str(uuid4()), 'document': paragraph('Privado')}
        page = self.pages('create', body=body)['item']
        self.assertEqual(self.pages('create', body=body)['item'], page)
        child = self.create('Filha', parent_id=page['id'])
        shared = self.create('Comum')

        def as_actor(actor, action, **kwargs):
            return self.office.request('office_work_workspace_pages_' + action, self.org, self.agent, actor_id=actor, **kwargs)

        self.assertEqual([item['id'] for item in as_actor(outsider, 'list')['pages']], [shared['id']])
        for item in (page, child):
            self.error('not_found', as_actor, outsider, 'get', page_id=item['id'])
            self.assertFalse(as_actor(self.other_actor, 'get', page_id=item['id'])['item']['can_edit'])
            update = {'expected_revision': item['revision'], 'title': 'Inválido', 'idempotency_key': str(uuid4())}
            self.error('workspace_access_read_only', as_actor, self.other_actor, 'update', page_id=item['id'], body=update)
        self.error('workspace_access_read_only', as_actor, self.other_actor, 'create', body={
            'title': 'Inválido', 'parent_id': page['id'], 'idempotency_key': str(uuid4())})

        link = {'type': 'doc', 'content': [{'type': 'workspacePageLink', 'attrs': {'pageId': page['id']}}]}
        self.error('workspace_access_conflict', self.update, shared, document=link)
        self.error('workspace_access_conflict', self.update, shared, parent_id=page['id'])
        self.assertEqual(self.update(child, document=link)['document']['content'][0]['attrs']['pageId'], page['id'])
        self.assertEqual(self.update(page, parent_id=shared['id'])['parent_id'], shared['id'])

        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=fixtures.NoRuntime())
        self.error('not_found', as_actor, outsider, 'get', page_id=child['id'])
        self.assertEqual(plain_text(as_actor(self.other_actor, 'get', page_id=page['id'])['item']['document']), 'Privado')

    def test_blocks_change_pages_in_one_transaction_and_come_back(self):
        block_id = str(uuid4())
        moved = {'type': 'paragraph', 'attrs': {'blockId': block_id}, 'content': [{'type': 'text', 'text': 'Vai'}]}
        origin, other = self.create('Origem'), self.create('Destino')
        origin = self.update(origin, document={'type': 'doc', 'content': [paragraph('Fica')['content'][0], moved]})
        other = self.update(other, document={'type': 'doc', 'content': [paragraph('Antes')['content'][0], {'type': 'paragraph'}]})
        words = lambda page: [plain_text({'type': 'doc', 'content': [block]}) for block in self.pages('get', page_id=page['id'])['item']['document']['content']]

        body = {'document': paragraph('Fica'), 'transfer': {'page_id': other['id'], 'blocks': [moved]},
                'expected_revision': origin['revision'], 'idempotency_key': str(uuid4())}
        sent = self.pages('update', page_id=origin['id'], body=body)['item']
        self.assertEqual((words(origin), words(other)), (['Fica'], ['Antes', 'Vai', '']))
        self.assertEqual(self.pages('get', page_id=other['id'])['item']['revision'], other['revision'] + 1)
        self.assertEqual(self.pages('update', page_id=origin['id'], body=body)['item'], sent, 'the same request moves it once')
        self.assertEqual(words(other), ['Antes', 'Vai', ''])

        back = self.update(sent, document={'type': 'doc', 'content': [paragraph('Fica')['content'][0], moved]},
                           transfer={'page_id': other['id'], 'block_ids': [block_id]})
        self.assertEqual((words(origin), words(other)), (['Fica', 'Vai'], ['Antes', '']))

        # When one page refuses, neither changes.
        self.error('work_block_not_found', self.update, back, document=paragraph('Nada'), transfer={'page_id': other['id'], 'block_ids': [block_id]})
        for transfer in ({'page_id': origin['id'], 'blocks': [moved]}, {'page_id': other['id'], 'blocks': []}, {'page_id': other['id']},
                         {'page_id': other['id'], 'blocks': [{'type': 'desconhecido'}]}, {'page_id': other['id'], 'blocks': [moved], 'title': 'Outro'}):
            self.error('invalid_change', self.update, back, document=paragraph('Nada'), transfer=transfer)
        self.error('invalid_change', self.update, back, title='Sem texto', transfer={'page_id': other['id'], 'blocks': [moved]})
        self.error('not_found', self.update, back, document=paragraph('Nada'), transfer={'page_id': str(uuid4()), 'blocks': [moved]})
        self.assertEqual((words(origin), words(other)), (['Fica', 'Vai'], ['Antes', '']))

    def test_blocks_only_go_to_a_page_the_person_can_change(self):
        access = {'readers': [self.actor, self.other_actor], 'editors': [self.other_actor, self.actor]}
        closed = self.pages('create', body={'title': 'Fechada', 'access': {**access, 'editors': [self.actor]}, 'idempotency_key': str(uuid4())})['item']
        shared = self.create('Comum')
        body = {'document': paragraph('Fica'), 'transfer': {'page_id': closed['id'], 'blocks': paragraph('Vai')['content']},
                'expected_revision': shared['revision'], 'idempotency_key': str(uuid4())}
        self.error('workspace_access_read_only', lambda: self.office.request('office_work_workspace_pages_update', self.org, self.agent,
                   actor_id=self.other_actor, page_id=shared['id'], body=body))
        self.assertEqual(self.pages('get', page_id=shared['id'])['item']['revision'], shared['revision'])

    def test_restricted_creation_validates_access_before_committing(self):
        access = {'readers': [self.actor], 'editors': [self.actor]}
        body = {'title': 'Restrita', 'access': access, 'idempotency_key': str(uuid4())}
        for invalid in (None, {'readers': [self.actor], 'editors': [self.other_actor]},
                        {'readers': [self.actor, self.actor], 'editors': [self.actor]}):
            self.error('invalid_change', self.pages, 'create', body=body | {'access': invalid})
        self.error('workspace_access_conflict', self.pages, 'create', body=body | {
            'access': {'readers': [self.other_actor], 'editors': [self.other_actor]}})
        self.error('not_found', self.pages, 'create', body=body | {'document': linked_view(str(uuid4()))})
        self.assertFalse(self.pages('list')['pages'])
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_workspace_access').fetchone()[0], 0)
        alone = self.pages('create', body=body)['item']
        self.assertTrue(alone['restricted'])
        self.assertTrue(alone['private'])
        few = self.pages('create', body={'title': 'Algumas pessoas', 'idempotency_key': str(uuid4()),
                                         'access': {'readers': [self.actor, self.other_actor], 'editors': [self.actor]}})['item']
        self.assertTrue(few['restricted'])
        self.assertNotIn('private', few)

    def test_pages_and_revisions_persist_across_restart_and_are_shared_within_binding(self):
        body = {'title': 'Área de operações', 'idempotency_key': str(uuid4())}
        root = self.pages('create', body=body)['item']
        self.assertEqual(self.pages('create', body=body)['item'], root)
        self.error('idempotency_conflict', self.pages, 'create', body=body | {'title': 'Outro título'})
        child = self.create('Processo', parent_id=root['id'])
        update = {'document': paragraph('Instruções duráveis'), 'expected_revision': child['revision'], 'idempotency_key': str(uuid4())}
        saved = self.pages('update', page_id=child['id'], body=update)['item']
        self.error('work_revision_conflict', self.update, child, title='Revisão obsoleta')
        self.assertEqual(saved['revision'], 2)

        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=fixtures.NoRuntime())
        self.assertEqual(self.pages('update', page_id=child['id'], body=update)['item'], saved)
        self.error('idempotency_conflict', self.pages, 'update', page_id=child['id'], body=update | {'title': 'Conflito'})
        before = self.office.db.total_changes
        listing = self.office.request('office_work_workspace_pages_list', self.org, self.agent, actor_id=self.other_actor)['pages']
        self.assertEqual([page['id'] for page in listing], [root['id'], child['id']])
        self.assertTrue(all('document' not in page for page in listing))
        self.assertEqual(listing[1]['parent_id'], root['id'])
        self.assertEqual(self.pages('get', page_id=child['id'])['item'], saved)
        self.assertEqual(plain_text(saved['document']), 'Instruções duráveis')
        self.assertEqual(self.office.db.total_changes, before)
        self.assertEqual(self.request('list')['work_items'], [])

    def test_page_appearance_survives_document_updates_and_rejects_arbitrary_asset_paths(self):
        page = self.create('Central')
        style = {'emoji': '📘', 'notion_cover': 'stock-image.jpg'}
        saved = self.update(page, appearance=style)
        edited = self.update(saved, document=paragraph('Área de trabalho'))
        self.assertEqual(edited['appearance'], style)
        self.assertEqual(self.pages('list')['pages'][0]['appearance'], style)
        for invalid in [{'notion_icon': '../icon_gray'}, {'notion_cover': 'https://unrelated.test/image.jpg'},
                        {'icon': 'rocket'}, {'icon': 'rocket_teal'}, {'icon': '../rocket_blue'}, {'icon': ['rocket_blue']}, {'icon': 'rocket_blue', 'emoji': '📘'},
                        {'emoji': '\U000e0067'}, {'cover': 'desconhecida'}, {'cover': ['mar']}, {'cover': 'mar', 'notion_cover': 'stock-image.jpg'}]:
            self.error('invalid_change', self.update, edited, appearance=invalid)

    def test_page_takes_a_cover_from_our_gallery_and_drops_the_appearance_when_emptied(self):
        page = self.create('Central')
        saved = self.update(page, appearance={'emoji': '📘', 'cover': 'mar'})
        self.assertEqual(saved['appearance'], {'emoji': '📘', 'cover': 'mar'})
        self.assertNotIn('appearance', self.update(saved, appearance={}))

    def test_page_takes_an_icon_of_the_inventory_and_any_emoji(self):
        page = self.create('Central')
        # The flag of England ends in letters that do not print.
        for style in ({'icon': 'rocket-launch_blue'}, {'emoji': '\U0001f3f4\U000e0067\U000e0062\U000e0065\U000e006e\U000e0067\U000e007f'},
                      {'emoji': '\U0001f469\U0001f3fb\u200d\u2764\ufe0f\u200d\U0001f48b\u200d\U0001f468\U0001f3ff'}):
            page = self.update(page, appearance=style)
            self.assertEqual(page['appearance'], style)

    def test_database_page_metadata_is_explicit_revisioned_and_scoped(self):
        database = self.request('workspace_databases_create', body={'name': 'Catálogo', 'idempotency_key': str(uuid4())})['item']
        ordinary = self.create('Catálogo')
        body = {'title': 'Página da base', 'database_source_id': database['id'], 'idempotency_key': str(uuid4())}
        page = self.pages('create', body=body)['item']
        self.assertEqual(self.pages('create', body=body)['item'], page)
        self.assertEqual(self.pages('get', page_id=page['id'])['item']['database_source_id'], database['id'])
        self.assertNotIn('database_source_id', ordinary)
        listing = {item['id']: item for item in self.pages('list')['pages']}
        self.assertEqual(listing[page['id']]['database_source_id'], database['id'])
        self.assertNotIn('database_source_id', listing[ordinary['id']])
        edited = self.update(page, title='Catálogo revisado')
        self.assertEqual(edited['database_source_id'], database['id'])
        self.error('work_revision_conflict', self.update, page, database_source_id=None)
        for org, agent in ((self.other_org, self.agent), (self.org, self.other_agent)):
            foreign = self.office.request('office_work_workspace_databases_create', org, agent, actor_id=self.actor,
                                          body={'name': 'Base privada', 'idempotency_key': str(uuid4())})['item']
            self.error('not_found', self.update, edited, database_source_id=foreign['id'])
        self.error('invalid_change', self.update, edited, database_source_id={'id': database['id']})
        cleared = self.update(edited, database_source_id=None)
        self.assertNotIn('database_source_id', cleared)

    def test_startup_adds_database_source_column_to_older_page_tables_without_guessing(self):
        legacy = self.create('Página anterior')
        self.office.db.execute('ALTER TABLE office_workspace_pages DROP COLUMN database_source_id')
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=fixtures.NoRuntime())
        self.assertEqual(self.pages('get', page_id=legacy['id'])['item'], legacy)
        self.assertNotIn('database_source_id', self.pages('list')['pages'][0])

    def test_scoped_parent_moves_include_descendant_depth_and_reject_cycles(self):
        root = self.create('Área')
        subtree = parent = self.create('Seção')
        leaf = self.create('Procedimento', parent_id=subtree['id'])
        for depth in range(MAX_PARENT_DEPTH - 1):
            parent = self.create(f'Nível {depth + 1}', parent_id=parent['id'])
        deepest = self.create('Limite', parent_id=parent['id'])
        self.error('invalid_change', self.create, 'Muito fundo', parent_id=deepest['id'])
        self.error('invalid_change', self.update, subtree, parent_id=root['id'])
        self.error('invalid_change', self.update, subtree, parent_id=leaf['id'])
        self.error('invalid_change', self.update, subtree, parent_id=subtree['id'])
        moved = self.update(leaf, parent_id=root['id'])
        self.assertEqual(moved['parent_id'], root['id'])
        self.assertIsNone(self.update(moved, parent_id=None)['parent_id'])

        for org, agent in ((self.other_org, self.agent), (self.org, self.other_agent)):
            def request(operation, **kwargs):
                return self.office.request('office_work_workspace_pages_' + operation, org, agent, actor_id=self.actor, **kwargs)
            self.assertEqual(request('list')['pages'], [])
            self.error('not_found', request, 'get', page_id=root['id'])
            self.error('not_found', request, 'update', page_id=root['id'], body={'title': 'Forjada',
                       'expected_revision': root['revision'], 'idempotency_key': str(uuid4())})
            self.error('not_found', request, 'block_rows', page_id=root['id'], block_id=str(uuid4()))
            foreign = request('create', body={'title': 'Estrangeira', 'idempotency_key': str(uuid4())})['item']
            self.error('not_found', self.create, 'Pai externo', parent_id=foreign['id'])
            self.error('not_found', self.update, root, parent_id=foreign['id'])

    def test_page_limit_keeps_every_page_discoverable(self):
        for index in range(MAX_PAGES):
            self.create(f'Página {index + 1}')
        self.assertEqual(len(self.pages('list')['pages']), MAX_PAGES)
        self.error('work_limit', self.create, 'Acima do limite')

    def test_page_links_survive_moving_and_copying_and_require_the_same_scope(self):
        target = self.create('Procedimento')
        parent = self.create('Departamento')
        record_db = self.request('workspace_databases_create', body={'name': 'Registros', 'idempotency_key': str(uuid4())})['item']
        record = self.request('workspace_databases_record_create', database_id=record_db['id'],
                              body={'title': 'Registro', 'idempotency_key': str(uuid4())})['item']
        doc = {'type': 'doc', 'content': [{'type': 'workspacePageLink', 'attrs': {'pageId': item['id']}} for item in (target, record)]}
        origin = self.pages('create', body={'title': 'Referências', 'document': doc, 'idempotency_key': str(uuid4())})['item']
        self.assertEqual(plain_text(origin['document']), '[Página vinculada]\n[Página vinculada]')
        self.update(target, parent_id=parent['id'], title='Procedimento revisado')
        copied = self.pages('create', body={'title': 'Cópia', 'document': origin['document'], 'idempotency_key': str(uuid4())})['item']
        self.assertEqual(copied['document'], origin['document'])
        self.assertEqual(self.pages('get', page_id=origin['id'])['item'], origin)
        self.assertEqual(self.pages('get', page_id=record['id'])['item']['database_id'], record_db['id'])

        shared_copy = self.office.request('office_work_workspace_pages_create', self.org, self.agent, actor_id=self.other_actor,
                                          body={'title': 'Outra pessoa', 'document': copied['document'], 'idempotency_key': str(uuid4())})['item']
        self.assertEqual(shared_copy['document'], copied['document'])
        for org, agent in ((self.other_org, self.agent), (self.org, self.other_agent)):
            for node in copied['document']['content']:
                self.error('not_found', self.office.request, 'office_work_workspace_pages_create', org, agent, actor_id=self.actor,
                           body={'title': 'Fora do escopo', 'document': {'type': 'doc', 'content': [node]}, 'idempotency_key': str(uuid4())})
            self.error('not_found', self.office.request, 'office_work_workspace_pages_get', org, agent, actor_id=self.actor, page_id=record['id'])

        self.error('invalid_change', self.update, origin, document={'type': 'doc', 'content': [{'type': 'workspacePageLink'}]})
        self.error('not_found', self.update, origin, document={'type': 'doc', 'content': [
            {'type': 'workspacePageLink', 'attrs': {'pageId': str(uuid4())}}]})

    def test_records_can_parent_subpages_in_the_same_scope_including_depth_validation(self):
        database = self.request('workspace_databases_create', body={'name': 'Base', 'idempotency_key': str(uuid4())})['item']
        record = self.request('workspace_databases_record_create', database_id=database['id'],
                              body={'title': 'Registro', 'idempotency_key': str(uuid4())})['item']
        child = self.create('Subpágina', parent_id=record['id'])
        other = self.create('Outra página')
        self.assertEqual(self.update(other, parent_id=record['id'])['parent_id'], record['id'])
        self.assertEqual(self.pages('get', page_id=child['id'])['item']['parent_id'], record['id'])
        self.assertNotIn(record['id'], {page['id'] for page in self.pages('list')['pages']})
        parent = child
        for depth in range(1, MAX_PARENT_DEPTH):
            parent = self.create(f'Nível {depth + 1}', parent_id=parent['id'])
        self.error('invalid_change', self.create, 'Excede a profundidade', parent_id=parent['id'])
        self.error('invalid_change', self.update, child, parent_id=parent['id'])
        for org, agent in ((self.other_org, self.agent), (self.org, self.other_agent)):
            self.error('not_found', self.office.request, 'office_work_workspace_pages_create', org, agent, actor_id=self.actor,
                       body={'title': 'Fora de escopo', 'parent_id': record['id'], 'idempotency_key': str(uuid4())})

    def test_links_use_live_scoped_task_views_and_reject_files_and_foreign_views(self):
        view_body = {'name': 'Minha revisão', 'idempotency_key': str(uuid4()), 'config': {
            'filters': [{'field': 'status', 'operator': 'equals', 'value': 'waiting'}],
            'sort': [{'field': 'title', 'direction': 'asc'}]}}
        view = self.request('views_create', body=view_body)['item']
        page = self.create('Manual')
        saved = self.update(page, document=linked_view(view['id']))
        block_id = saved['document']['content'][0]['attrs']['blockId']
        self.error('not_found', self.pages, 'block_rows', page_id=page['id'], block_id=str(uuid4()))

        def create_task(org, agent, title):
            return self.office.request('office_work_create', org, agent, actor_id=self.actor, body={'title': title,
                'description': 'PRIVATE BODY', 'status': 'waiting', 'idempotency_key': str(uuid4())})['item']

        beta = create_task(self.org, self.agent, 'Beta')
        alpha = create_task(self.org, self.agent, 'Alpha')
        create_task(self.other_org, self.agent, 'PRIVATE ORGANIZATION')
        create_task(self.org, self.other_agent, 'PRIVATE BINDING')
        self.error('not_found', self.request, 'get', work_id=page['id'])
        result = self.pages('block_rows', page_id=page['id'], block_id=block_id, limit=1)
        self.assertEqual((result['work_id'], result['revision'], result['view']), (saved['id'], saved['revision'], view))
        self.assertEqual((result['total'], result['has_more'], result['next_offset']), (2, True, 1))
        self.assertEqual([row['id'] for row in result['rows']], [alpha['id']])
        self.assertFalse(set(result['rows'][0]) & {'document', 'description', 'outcome', 'conversation_id', 'result_id'})
        self.request('update', work_id=alpha['id'], body={'status': 'todo', 'expected_revision': alpha['revision'], 'idempotency_key': str(uuid4())})
        result = self.pages('block_rows', page_id=page['id'], block_id=block_id)
        self.assertEqual((result['total'], result['has_more'], [row['id'] for row in result['rows']]), (1, False, [beta['id']]))

        override = linked_view(view['id'])
        override['content'][0]['attrs']['config'] = {'filters': [], 'layout': 'list'}
        local_view = self.update(saved, document=override)
        local_block = local_view['document']['content'][0]['attrs']['blockId']
        result = self.pages('block_rows', page_id=page['id'], block_id=local_block)
        self.assertEqual((result['view']['layout'], result['view']['config']['filters'], result['total']), ('list', [], 2))
        self.assertEqual(self.request('views_list')['views'], [view])

        foreign = self.office.request('office_work_views_create', self.org, self.other_agent, actor_id=self.actor, body=view_body)['item']
        self.error('not_found', self.update, local_view, document=linked_view(foreign['id']))
        self.error('not_found', self.update, local_view,
                   document={'type': 'doc', 'content': [{'type': 'fileAttachment', 'attrs': {'attachmentId': str(uuid4())}}]})
        self.assertEqual(self.pages('get', page_id=page['id'])['item'], local_view)


class WorkspacePagesApiTests(unittest.TestCase):
    headers = http_fixtures.PlatformTests.headers

    def setUp(self):
        self.role = 'viewer'
        http_fixtures.PlatformTests.setUp(self)
        self.office = OfficeActions({'bindings': [{'organization_id': ORG_A, 'agent_id': AGENT_A, 'profiles': ['default']}]},
                                    ':memory:', native=fixtures.NoRuntime())
        self.client.close()
        self.client = TestClient(create_app(settings=self.settings, gateway=self.gateway, bindings=self.bindings,
                                           office_operations=self.office), base_url='http://127.0.0.1:4187')

    def tearDown(self):
        http_fixtures.PlatformTests.tearDown(self)
        self.office.db.close()

    def upstream(self, request):
        response = http_fixtures.PlatformTests.upstream(self, request)
        if request.url.path == '/rest/v1/memberships':
            return httpx.Response(200, json=[row | {'role': self.role} for row in response.json()])
        return response

    def path(self, suffix=''):
        return f'/api/agents/{AGENT_A}/work/workspace-pages{suffix}?organization_id={ORG_A}'

    def test_restricted_create_rejects_members_outside_the_organization(self):
        self.role = 'operator'
        headers = self.headers() | {'Origin': 'http://127.0.0.1:4187'}
        foreign = str(uuid4())
        access = {'readers': [USER_A, foreign], 'editors': [USER_A]}
        body = {'title': 'Restrita', 'idempotency_key': str(uuid4()), 'access': access}
        with patch.object(self.gateway, 'work_members', return_value=[{'id': USER_A, 'role': 'operator'}]):
            unauthorized = self.client.post(self.path(), headers=headers, json=body)
            self.assertEqual(unauthorized.status_code, 400)
            self.assertEqual(unauthorized.json()['detail']['code'], 'workspace_access_members_invalid')
            access['readers'].remove(foreign)
            created = self.client.post(self.path(), headers=headers, json=body)
        self.assertEqual(created.status_code, 200)
        self.assertTrue(created.json()['item']['restricted'])

    def test_same_origin_writes_require_current_role_while_viewers_can_read(self):
        read_headers = self.headers()
        headers = read_headers | {'Origin': 'http://127.0.0.1:4187'}
        body = {'title': 'Runbook', 'idempotency_key': str(uuid4())}
        self.assertEqual(self.client.post(self.path(), headers=headers, json=body).status_code, 403)
        self.role = 'operator'
        created = self.client.post(self.path(), headers=headers, json=body)
        self.assertEqual(created.status_code, 200)
        page = created.json()['item']
        self.assertEqual(created.json()['capabilities'], {'create': True, 'update': True})

        body = {'document': paragraph('a' * 9000 + '😀' * 4500), 'expected_revision': page['revision'], 'idempotency_key': str(uuid4())}
        path = self.path('/' + page['id'])
        self.assertEqual(self.client.patch(path, headers=read_headers, json=body).status_code, 400)
        self.assertEqual(self.client.patch(self.path('/' + page['id'].upper()), headers=read_headers, json=body).status_code, 400)
        response = self.client.patch(path, headers=headers, json=body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['item']['revision'], 2)

        self.role = 'viewer'
        self.assertEqual(self.client.patch(path, headers=headers, json=body).status_code, 403)
        listing = self.client.get(self.path(), headers=read_headers).json()
        self.assertEqual(listing['pages'][0]['title'], 'Runbook')
        self.assertTrue(listing['read_only'])
        self.assertFalse(listing['capabilities']['update'])
        self.assertEqual(self.client.get(path, headers=read_headers).json()['item'], response.json()['item'])
        self.assertEqual(self.client.get(path, headers=self.headers('token-b')).status_code, 404)
        self.revoked = True
        self.assertEqual(self.client.get(path, headers=read_headers).status_code, 404)
