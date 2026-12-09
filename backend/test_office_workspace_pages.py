"""Durability, scope, hierarchy and live task views for workspace pages."""
import json
import os
import socketserver
import tempfile
import unittest
from pathlib import Path
from queue import Queue
from threading import Thread
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from backend import test_office_work as fixtures, test_platform as http_fixtures
from backend.app import create_app
from backend.broker import serve
from backend.office_actions import OfficeActions
from backend.office_connected_tools import OfficeConnectedTools
from backend.office_workspace_pages import MAX_PAGES, MAX_PARENT_DEPTH
from backend.office_workspace_tools import WORKSPACE_TOOLS
from backend.operations import BrokerError, OperationClient
from backend.test_platform import AGENT_A, AGENT_B, ORG_A, ORG_B, USER_A, USER_B
from backend.work_document import plain_text


LONG_TEST_TOKEN = 'a.' + 'b' * 1511 + '.c'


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
        for invalid in [{'notion_icon': '../icon_gray'}, {'notion_cover': 'https://unrelated.test/image.jpg'}]:
            self.error('invalid_change', self.update, edited, appearance=invalid)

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
            self.assertEqual(request('list'), {'pages': [], 'root_collection_revision': 1})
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
        catalog = self.pages('list')
        self.assertNotIn(record['id'], {page['id'] for page in catalog['pages']})
        self.assertEqual(catalog['record_parents'], [{
            'id': record['id'], 'database_id': database['id'], 'revision': record['revision'],
            'title': record['title'], 'parent_id': None, 'collection_revision': 3,
        }])
        parent = child
        for depth in range(1, MAX_PARENT_DEPTH):
            parent = self.create(f'Nível {depth + 1}', parent_id=parent['id'])
        self.error('invalid_change', self.create, 'Excede a profundidade', parent_id=parent['id'])
        self.error('invalid_change', self.update, child, parent_id=parent['id'])
        for org, agent in ((self.other_org, self.agent), (self.org, self.other_agent)):
            catalog = self.office.request('office_work_workspace_pages_list', org, agent, actor_id=self.actor)
            self.assertNotIn('record_parents', catalog)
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
        self.error('workspace_page_attachments_unsupported', self.update, local_view,
                   document={'type': 'doc', 'content': [{'type': 'fileAttachment', 'attrs': {'attachmentId': str(uuid4())}}]})
        self.assertEqual(self.pages('get', page_id=page['id'])['item'], local_view)


class WorkspacePagesApiTests(unittest.TestCase):
    headers = http_fixtures.PlatformTests.headers

    def setUp(self):
        self.role = 'viewer'
        http_fixtures.PlatformTests.setUp(self)
        self.database = self.root / 'office.sqlite'
        config = {'bindings': [
            {'organization_id': ORG_A, 'agent_id': AGENT_A, 'profiles': ['default', 'writer'],
             'workspace_tool_profiles': ['default', 'writer']},
            {'organization_id': ORG_B, 'agent_id': AGENT_B, 'profiles': ['default']},
        ]}
        self.office = OfficeActions(config, self.database, native=fixtures.NoRuntime(), workspace_gateway=self.gateway)
        self.client.close()
        self.client = TestClient(create_app(settings=self.settings, gateway=self.gateway, bindings=self.bindings,
                                           office_operations=self.office), base_url='http://127.0.0.1:4187')

    def tearDown(self):
        self.office.db.close()
        http_fixtures.PlatformTests.tearDown(self)

    def upstream(self, request):
        if request.headers['authorization'] == 'Bearer ' + LONG_TEST_TOKEN:
            request.headers['authorization'] = 'Bearer token-a'
        if request.url.path == '/rest/v1/rpc/organization_work_members':
            return httpx.Response(200, json=[])
        response = http_fixtures.PlatformTests.upstream(self, request)
        if request.url.path == '/rest/v1/memberships':
            return httpx.Response(200, json=[row | {'role': self.role} for row in response.json()])
        return response

    def path(self, suffix=''):
        return f'/api/agents/{AGENT_A}/work/workspace-pages{suffix}?organization_id={ORG_A}'

    def socket_client(self, broker):
        root = self.enterContext(tempfile.TemporaryDirectory(dir='/tmp'))
        path = str(Path(root) / 'office.sock')
        ready = Queue()

        class FixtureServer(socketserver.UnixStreamServer):
            def serve_forever(self):
                ready.put(self)
                super().serve_forever(poll_interval=0.01)

        thread = Thread(target=serve, args=(broker, path, os.getuid()), daemon=True)
        with patch('backend.broker.socketserver.UnixStreamServer', FixtureServer):
            thread.start()
            server = ready.get(timeout=5)
        self.addCleanup(thread.join, 5)
        self.addCleanup(server.shutdown)
        return OperationClient(path)

    def setup_office_socket(self):
        socket_client = self.socket_client(self.office)
        self.client.close()
        self.client = TestClient(create_app(settings=self.settings, gateway=self.gateway, bindings=self.bindings,
                                           office_operations=socket_client), base_url='http://127.0.0.1:4187')
        return socket_client

    def open_turn(self, profile, headers, **options):
        path = f'/api/agents/{AGENT_A}/office/conversations?organization_id={ORG_A}'
        body = {'kind': 'chat', 'profile_ids': [profile], 'message': 'Atualize o manual.',
                'idempotency_key': str(uuid4())} | options
        response = self.client.post(path, headers=headers, json=body)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertNotIn(headers['Authorization'].removeprefix('Bearer '), response.text)
        run = self.office.db.execute('SELECT * FROM office_runs WHERE conversation=?',
                                     (response.json()['conversation_id'],)).fetchone()
        self.office.db.execute("UPDATE office_runs SET attempts=1,status='running' WHERE id=?", (run['id'],))
        return run

    def test_chat_size_is_independent_of_workspace_credential_on_the_office_socket(self):
        self.setup_office_socket()
        self.role = 'operator'
        self.office.workspace_tools.enabled_profiles[(ORG_A, AGENT_A)] = {'writer'}
        headers = self.headers(LONG_TEST_TOKEN) | {'Origin': 'http://127.0.0.1:4187'}
        message = '😀' * 1950
        for profile in ('default', 'writer'):
            with self.subTest(profile=profile):
                run = self.open_turn(profile, headers, title='Chat', message=message)
                token = self.office.workspace_tools.tokens.get(run['id'])
                self.assertEqual(token, LONG_TEST_TOKEN if profile == 'writer' else None)
                self.office.db.execute("UPDATE office_runs SET status='completed' WHERE id=?", (run['id'],))
                self.office.db.execute("UPDATE office_conversations SET status='completed' WHERE id=?", (run['conversation'],))
                path = f"/api/agents/{AGENT_A}/office/conversations/{run['conversation']}/messages?organization_id={ORG_A}"
                response = self.client.post(path, headers=headers, json={'message': message, 'idempotency_key': str(uuid4())})
                self.assertEqual(response.status_code, 200, response.text)
                self.assertNotIn(LONG_TEST_TOKEN, response.text)
                next_run = self.office.db.execute('SELECT id FROM office_runs WHERE conversation=? AND id!=?',
                                                  (run['conversation'], run['id'])).fetchone()
                self.assertEqual(self.office.workspace_tools.tokens.get(next_run['id']), token)
                oversized = self.client.post(path, headers=headers, json={
                    'message': '😀' * 2100, 'idempotency_key': str(uuid4())})
                self.assertEqual((oversized.status_code, oversized.json()['detail']['code']), (400, 'invalid_change'))

    def test_native_record_read_and_write_use_live_membership_and_shared_revision(self):
        self.setup_office_socket()
        self.role = 'owner'
        headers = self.headers() | {'Origin': 'http://127.0.0.1:4187'}
        database_path = f'/api/agents/{AGENT_A}/work/workspace-databases'
        scope = f'?organization_id={ORG_A}'
        database = self.client.post(database_path + scope, headers=headers,
                                    json={'name': 'Processos', 'idempotency_key': str(uuid4())}).json()['item']
        record = self.client.post(f"{database_path}/{database['id']}/records{scope}", headers=headers,
                                  json={'title': 'Processo', 'idempotency_key': str(uuid4())}).json()['item']
        writer = self.open_turn('writer', headers)
        neighbor = self.open_turn('default', headers)
        tools = self.socket_client(OfficeConnectedTools(self.database, lambda *_: None, workspace=self.office.workspace_tools))
        target = record['id']
        path = self.path('/' + target)

        def call(name, values, run=writer):
            return tools.request('workspace_execute', None, None, session_id=run['native_session'], profile_id=run['profile'],
                                 tool_name='doers_workspace_' + name, arguments=values)

        writer_read = call('get_page', {'target': target})
        source = writer_read['item']
        neighbor_read = call('get_page', {'target': target}, neighbor)
        self.assertEqual(neighbor_read['item'], source)
        self.assertEqual(neighbor_read['url'],
                         f'/?organization_id={ORG_A}&agent_id={AGENT_A}&profile_id=default#work/pages/{target}')
        args = {'title': 'Procedimento', 'document': paragraph('Edição do agente')}
        command = {'target': target, 'args': args, 'expected_revision': source['revision'], 'idempotency_key': str(uuid4())}
        saved = call('patch_page', command)
        self.assertEqual(saved['actor'], {'user_id': USER_A, 'profile_id': 'writer'})
        self.assertEqual(saved['result'], {'reference': target, 'organization_id': ORG_A, 'agent_id': AGENT_A,
            'profile_id': 'writer', 'url': f'/?organization_id={ORG_A}&agent_id={AGENT_A}&profile_id=writer#work/pages/{target}'})
        self.assertEqual(saved['result']['url'], writer_read['url'])
        self.assertEqual(saved['revision'], 2)
        for changes, run, code in (
            ({}, neighbor, 'work_revision_conflict'),
            ({'idempotency_key': str(uuid4())}, writer, 'work_revision_conflict'),
            ({'args': {'title': 'Outro título'}}, writer, 'idempotency_conflict'),
        ):
            with self.assertRaises(BrokerError) as failed:
                call('patch_page', command | changes, run)
            self.assertEqual((failed.exception.status, failed.exception.code), (409, code))

        self.role = 'operator'
        item = self.client.get(path, headers=headers).json()['item']
        self.assertEqual(item, call('get_page', {'target': target})['item'])
        human_change = {'document': paragraph('Edição humana'), 'expected_revision': item['revision'], 'idempotency_key': str(uuid4())}
        response = self.client.patch(path, headers=headers, json=human_change)
        self.assertEqual(response.status_code, 200, response.text)
        item = response.json()['item']
        self.assertEqual(item['revision'], 3)
        self.assertEqual(self.client.post(self.path(), headers=headers, json={'title': 'Checklist',
                         'parent_id': target, 'expected_revision': 1, 'idempotency_key': str(uuid4())}).status_code, 200)
        self.assertEqual(call('patch_page', command), saved | {'replayed': True})

        operations = [{'op': 'replace', 'block_id': item['document']['content'][0]['attrs']['blockId'],
                       'block': paragraph('Edição em lote')['content'][0]}]
        batch = {'target': target, 'args': {'operations': operations}, 'expected_revision': item['revision'],
                 'idempotency_key': str(uuid4())}
        bad_batch = batch | {'args': {'operations': operations + [{'op': 'remove', 'block_id': str(uuid4())}]}}
        with self.assertRaises(BrokerError) as failed_batch:
            call('patch_blocks', bad_batch)
        self.assertEqual(failed_batch.exception.code, 'work_block_not_found')
        self.assertEqual(call('get_page', {'target': target})['item'], item)
        edited = call('patch_blocks', batch)
        self.assertEqual(edited['revision'], 4)

        self.role = 'viewer'
        read = self.client.get(path, headers=headers)
        self.assertEqual(read.status_code, 200, read.text)
        self.assertEqual(read.json()['item'], call('get_page', {'target': target})['item'])
        self.assertEqual(plain_text(read.json()['item']['document']), 'Edição em lote')
        self.assertEqual(self.client.patch(path, headers=headers, json=human_change).status_code, 403)
        with self.assertRaises(BrokerError) as read_only:
            call('patch_page', command)
        self.assertEqual((read_only.exception.status, read_only.exception.code), (403, 'operator_required'))
        self.revoked = True
        self.assertEqual(self.client.get(path, headers=headers).status_code, 404)
        with self.assertRaises(BrokerError) as revoked:
            call('get_page', {'target': target})
        self.assertEqual(revoked.exception.status, 404)

        audit = self.office.db.execute('''SELECT organization,agent,actor,profile,revision,command_id FROM office_work_audit
            WHERE entity_id=? ORDER BY revision''', (target,)).fetchall()
        self.assertEqual([tuple(row) for row in audit], [
            (ORG_A, AGENT_A, USER_A, None, 1, None),
            (ORG_A, AGENT_A, USER_A, 'writer', 2, saved['command_id']),
            (ORG_A, AGENT_A, USER_A, None, 3, None),
            (ORG_A, AGENT_A, USER_A, 'writer', 4, edited['command_id']),
        ])

    def test_explicit_navigation_profile_links_free_pages_and_records_in_the_authorized_binding(self):
        self.role = 'operator'
        headers = self.headers() | {'Origin': 'http://127.0.0.1:4187'}
        scope = f'?organization_id={ORG_A}'
        writer = '&profile_id=writer'
        body = {'title': 'Manual', 'expected_revision': 1, 'idempotency_key': str(uuid4())}
        created = self.client.post(self.path() + writer, headers=headers, json=body)
        self.assertEqual(created.status_code, 200, created.text)
        page = created.json()
        page_id = page['item']['id']
        self.assertIsNone(page['command']['actor']['profile_id'])
        replay = self.client.post(self.path() + writer, headers=headers, json=body).json()
        self.assertEqual(replay['url'], page['url'])
        self.assertEqual(replay['command'], page['command'] | {'replayed': True})
        self.assertEqual(replay['collection_revision'], page['collection_revision'])
        neighbor_replay = self.client.post(self.path() + '&profile_id=default', headers=headers, json=body).json()
        self.assertEqual(neighbor_replay['command'], replay['command'])
        self.assertEqual(neighbor_replay['item']['id'], page_id)
        self.assertEqual(neighbor_replay['url'],
                         f'/?organization_id={ORG_A}&agent_id={AGENT_A}&profile_id=default#work/pages/{page_id}')

        database_path = f'/api/agents/{AGENT_A}/work/workspace-databases'
        database = self.client.post(database_path + scope, headers=headers,
                                    json={'name': 'Processos', 'idempotency_key': str(uuid4())}).json()['item']
        records_path = f"{database_path}/{database['id']}/records"
        created = self.client.post(records_path + scope + writer, headers=headers,
                                   json={'title': 'Processo', 'idempotency_key': str(uuid4())})
        self.assertEqual(created.status_code, 200, created.text)
        record = created.json()
        record_id = record['item']['id']

        self.role = 'viewer'
        for created, path, item_id in ((page, self.path('/' + page_id), page_id),
                                       (record, self.path('/' + record_id), record_id),
                                       (record, f'{records_path}/{record_id}{scope}', record_id)):
            with self.subTest(path=path):
                prefix = f'/?organization_id={ORG_A}&agent_id={AGENT_A}&profile_id='
                writer_url = prefix + f'writer#work/pages/{item_id}'
                self.assertEqual(created['url'], writer_url)
                read = self.client.get(path + writer, headers=headers).json()
                self.assertEqual(read['url'], writer_url)
                neighbor = self.client.get(path + '&profile_id=default', headers=headers).json()
                self.assertEqual(neighbor['url'], prefix + f'default#work/pages/{item_id}')
                self.assertEqual(neighbor['item'], read['item'])
                for query in ('', '&profile_id=%23work', writer + '&profile_id=default'):
                    unscoped = self.client.get(path + query, headers=headers)
                    self.assertEqual(unscoped.status_code, 200, unscoped.text)
                    self.assertNotIn('url', unscoped.json())
                denied = self.client.get(path, headers=self.headers('token-b'))
                self.assertEqual(denied.status_code, 404, denied.text)
        foreign = self.client.get(f'/api/agents/{AGENT_B}/work/workspace-pages/{record_id}'
                                  f'?organization_id={ORG_B}&profile_id=default', headers=self.headers('token-b'))
        self.assertEqual(foreign.status_code, 404, foreign.text)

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

    def test_verified_workspace_tools_share_human_commands_and_persist_profile_author(self):
        self.role = 'operator'
        headers = self.headers() | {'Origin': 'http://127.0.0.1:4187'}
        root_revision = self.client.get(self.path(), headers=headers).json()['root_collection_revision']
        root = self.client.post(self.path(), headers=headers, json={'title': 'Manual',
            'expected_revision': root_revision, 'idempotency_key': str(uuid4())}).json()['item']
        original_request = {'title': 'Padrões', 'parent_id': root['id'], 'expected_revision': root['collection_revision'],
                            'idempotency_key': str(uuid4())}
        child = self.client.post(self.path(), headers=headers, json=original_request).json()
        self.assertEqual(child['collection_revision'], root['collection_revision'] + 1)
        self.assertEqual(child['command']['actor']['profile_id'], None)
        stale = self.client.post(self.path(), headers=headers, json=original_request | {'idempotency_key': str(uuid4())})
        self.assertEqual((stale.status_code, stale.json()['detail']['code']), (409, 'workspace_page_collection_conflict'))

        writer = self.open_turn('writer', headers)
        default = self.open_turn('default', headers)
        tools = OfficeConnectedTools(self.database, lambda *_: None, workspace=self.office.workspace_tools)

        def call(name, values, run=writer, profile='writer'):
            return tools.request('workspace_execute', None, None, session_id=run['native_session'], profile_id=profile,
                                 tool_name='doers_workspace_' + name, arguments=values)

        self.assertEqual(set(tools.request('integration_read_tools', None, None, session_id=writer['native_session'])['tools']),
                         set(WORKSPACE_TOOLS))
        self.assertEqual(call('get_page', {'target': root['id']})['item']['children_count'], 1)
        foreign = self.office.request('office_work_workspace_pages_create', ORG_B, AGENT_B, actor_id=USER_B,
                                      body={'title': 'Página privada', 'idempotency_key': str(uuid4())})['item']
        with self.assertRaises(BrokerError) as outside_binding:
            call('get_page', {'target': foreign['id']})
        self.assertEqual(outside_binding.exception.code, 'not_found')
        for run in (self.open_turn('default', headers, purpose='panel_assistant'), self.open_turn('default', headers, kind='task')):
            with self.assertRaises(BrokerError) as unsupported:
                call('list_pages', {}, run=run, profile='default')
            self.assertEqual(unsupported.exception.code, 'not_found')
        revisions = call('list_pages', {})['pages']
        parent = next(item for item in revisions if item['id'] == root['id'])
        command = {'target': parent['id'], 'args': {'title': 'Procedimento', 'document': paragraph('Corpo inicial')},
                   'expected_revision': parent['collection_revision'], 'idempotency_key': original_request['idempotency_key']}
        for profile in ('default', None):
            with self.assertRaisesRegex(BrokerError, 'Este recurso'):
                call('create_page', command, profile=profile)
        created = call('create_page', command)
        page_id = created['result']['reference']
        self.assertEqual(created['actor'], {'user_id': child['command']['actor']['user_id'], 'profile_id': 'writer'})
        self.assertNotEqual(page_id, child['item']['id'])
        self.assertEqual(created['result']['url'],
                         f'/?organization_id={ORG_A}&agent_id={AGENT_A}&profile_id=writer#work/pages/{page_id}')
        self.assertEqual(call('get_page', {'target': page_id})['url'], created['result']['url'])

        change = {'target': page_id, 'args': {'title': 'Procedimento revisado'}, 'expected_revision': 1,
                  'idempotency_key': str(uuid4())}
        self.assertEqual(call('patch_page', change)['revision'], 2)
        with self.assertRaises(BrokerError) as wrong_profile:
            call('patch_page', change, run=default, profile='default')
        self.assertEqual(wrong_profile.exception.code, 'work_revision_conflict')
        document = call('get_page', {'target': page_id})['item']['document']
        block_id = document['content'][0]['attrs']['blockId']
        operations = [{'op': 'replace', 'block_id': block_id, 'block': paragraph('Edição do Hermes')['content'][0]}]
        block_change = {'operations': operations, 'expected_revision': 2, 'idempotency_key': str(uuid4())}
        amended = call('patch_blocks', {'target': page_id, 'args': {'operations': operations},
                      'expected_revision': 2, 'idempotency_key': block_change['idempotency_key']})
        self.assertEqual((amended['revision'], amended['actor']['profile_id']), (3, 'writer'))
        page = self.client.get(self.path('/' + page_id), headers=headers).json()['item']
        self.assertEqual((page['title'], plain_text(page['document'])), ('Procedimento revisado', 'Edição do Hermes'))
        self.assertEqual(page['document']['content'][0]['attrs']['blockId'], block_id)
        self.assertEqual(call('create_page', command), created | {'replayed': True})
        replay = self.client.post(self.path(), headers=headers, json=original_request).json()
        self.assertEqual(replay['command'], child['command'] | {'replayed': True})

        block_path = self.path('/' + page_id + '/blocks')
        bad_batch = [*operations, {'op': 'remove', 'block_id': str(uuid4())}]
        failed = self.client.patch(block_path, headers=headers, json=block_change | {'expected_revision': 3, 'operations': bad_batch})
        self.assertEqual(failed.status_code, 409)
        block_edit = self.client.patch(block_path, headers=headers, json=block_change | {'expected_revision': 3})
        self.assertEqual((block_edit.status_code, block_edit.json()['item']['revision']), (200, 4))
        second_profile = call('patch_page', change | {'expected_revision': 4}, run=default, profile='default')
        self.assertEqual((second_profile['revision'], second_profile['actor']['profile_id']), (5, 'default'))

        self.role = 'viewer'
        with self.assertRaises(BrokerError) as revoked:
            call('create_page', command)
        self.assertEqual(revoked.exception.code, 'operator_required')
        self.role = 'operator'
        self.revoked = True
        with self.assertRaises(BrokerError) as revoked:
            call('create_page', command)
        self.assertEqual(revoked.exception.code, 'not_found')
        self.revoked = False
        self.office.workspace_tools.enabled_profiles[(ORG_A, AGENT_A)] = {'default'}
        with self.assertRaises(BrokerError) as disabled:
            call('create_page', command)
        self.assertEqual(disabled.exception.code, 'not_found')
        self.office.workspace_tools.enabled_profiles[(ORG_A, AGENT_A)] = {'default', 'writer'}
        self.office.db.execute("UPDATE office_runs SET status='completed' WHERE id=?", (writer['id'],))
        with self.assertRaises(BrokerError) as closed:
            call('create_page', command)
        self.assertEqual(closed.exception.code, 'not_found')

        audit = self.office.db.execute('''SELECT actor,profile,action,revision,command_id FROM office_work_audit
            WHERE entity_id=? ORDER BY revision''', (page_id,)).fetchall()
        self.assertEqual([(row['profile'], row['action'], row['revision']) for row in audit],
                         [('writer', 'create_page', 1), ('writer', 'patch_page', 2), ('writer', 'patch_blocks', 3),
                          (None, 'patch_blocks', 4), ('default', 'patch_page', 5)])
        self.assertEqual(audit[0]['command_id'], created['command_id'])
        self.assertNotIn('token-a', '\n'.join(self.office.db.iterdump()))
        self.assertNotIn('Corpo inicial', json.dumps([dict(row) for row in audit]))
