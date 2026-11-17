"""Page data, hierarchy and approved execution remain isolated and durable."""
import json
import multiprocessing
import os
import socket
import tempfile
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from backend.test_office_work import OfficeWorkTests
from backend.test_office_work_execution import OfficeWorkExecutionTests
from backend.operations import BrokerError, OperationClient
from backend.broker import serve
from backend.test_work_manager_api import WorkManagerApiTests
from backend.work_document import plain_text

DOC = {'type': 'doc', 'content': [{'type': 'paragraph', 'content': [{'type': 'text', 'text': 'Contexto aprovado'}]}]}


class WorkPagesTests(OfficeWorkTests):
    def test_persistence_old_rows_idempotency_and_stale(self):
        _, old = self.create()
        self.assertEqual((old['item']['document'], old['item']['parent_id']), (None, None))
        self.office.db.execute('DELETE FROM office_work_pages WHERE work_id=?', (old['item']['id'],))
        self.assertIsNone(self.request('get', work_id=old['item']['id'])['item']['document'])
        body, child = self.create(parent_id=old['item']['id'], document=DOC)
        self.assertEqual(self.request('create', body=body)['item']['document'], DOC)
        self.office.db.close()
        from backend.office_actions import OfficeActions
        from backend.test_office_work import NoRuntime
        self.office = OfficeActions(self.config, self.path, native=NoRuntime())
        item = self.request('get', work_id=child['item']['id'])['item']
        self.assertEqual((item['document'], item['parent_id']), (DOC, old['item']['id']))
        self.update(item, document=None)
        self.error('work_revision_conflict', self.update, item, document=DOC)

    def test_cycles_and_cross_organization_are_rejected_but_members_can_link(self):
        _, a = self.create()
        _, b = self.create(parent_id=a['item']['id'])
        self.error('invalid_change', self.update, a['item'], parent_id=b['item']['id'])
        self.error('invalid_change', self.update, a['item'], parent_id=a['item']['id'])
        shared = self.office.request('office_work_create', self.org, self.agent, actor_id=self.other_actor,
            body={'title': 'Equipe', 'idempotency_key': str(uuid4()), 'parent_id': a['item']['id']})['item']
        self.assertEqual(shared['parent_id'], a['item']['id'])
        self.error('not_found', self.office.request, 'office_work_create', self.other_org, self.agent, actor_id=self.actor,
            body={'title': 'Outra organização', 'idempotency_key': str(uuid4()), 'parent_id': a['item']['id']})

    def test_tiptap_default_table_and_ordered_list_attributes(self):
        document = {'type': 'doc', 'content': [
            {'type': 'orderedList', 'attrs': {'start': 1, 'type': None}, 'content': [
                {'type': 'listItem', 'content': [{'type': 'paragraph'}]}]},
            {'type': 'table', 'content': [{'type': 'tableRow', 'content': [
                {'type': 'tableCell', 'attrs': {'colspan': 1, 'rowspan': 1, 'colwidth': None, 'align': None},
                 'content': [{'type': 'paragraph'}]}]}]}]}
        _, result = self.create(document=document)
        self.assertEqual(result['item']['document'], document)

    def test_tree_depth_and_moving_subtree(self):
        _, root = self.create()
        first = root['item']
        item = first
        for _ in range(8):
            _, result = self.create(parent_id=item['id'])
            item = result['item']
        self.error('invalid_change', self.create, parent_id=item['id'])
        _, other = self.create()
        self.error('invalid_change', self.update, first, parent_id=other['item']['id'])

    def test_snapshot_pagination_stays_within_budget(self):
        document = {'type': 'doc', 'content': [{'type': 'paragraph', 'content': [{'type': 'text', 'text': 'x' * 15000}]}]}
        for _ in range(55):
            self.create(document=document)
        first = self.request('list', limit=100)
        self.assertTrue(first['has_more'])
        self.assertLessEqual(len(json.dumps(first, ensure_ascii=True).encode()), 2 * 1024 * 1024)
        second = self.request('list', limit=100, offset=first['next_offset'])
        self.assertEqual(len(first['work_items']) + len(second['work_items']), 55)

    def test_marked_line_break_roundtrip(self):
        doc = {'type': 'doc', 'content': [{'type': 'paragraph', 'content': [
            {'type': 'text', 'text': 'A', 'marks': [{'type': 'bold'}]},
            {'type': 'hardBreak', 'marks': [{'type': 'bold'}]},
            {'type': 'text', 'text': 'B', 'marks': [{'type': 'bold'}]}]}]}
        _, result = self.create(document=doc)
        self.assertEqual(result['item']['document'], doc)
        self.assertEqual(plain_text(doc), 'A\nB')

    def test_structure_and_plain_text(self):
        paragraph = lambda text: {'type': 'paragraph', 'content': [{'type': 'text', 'text': text}]}
        doc = {'type': 'doc', 'content': [
            {'type': 'taskList', 'content': [
                {'type': 'taskItem', 'attrs': {'checked': True}, 'content': [paragraph('Feito')]},
                {'type': 'taskItem', 'attrs': {'checked': False}, 'content': [paragraph('Pendente')]}]},
            {'type': 'table', 'content': [{'type': 'tableRow', 'content': [
                {'type': 'tableCell', 'content': [paragraph('A')]}, {'type': 'tableCell', 'content': [paragraph('B')]}]}]}]}
        _, item = self.create(document=doc)
        self.assertEqual(plain_text(item['item']['document']), '[x] Feito\n[ ] Pendente\nA | B')
        invalid = [
            {'type': 'doc', 'content': []},
            {'type': 'doc', 'content': [{'type': 'listItem', 'content': [paragraph('x')]}]},
            {'type': 'doc', 'content': [{'type': 'bulletList', 'content': []}]},
            {'type': 'doc', 'content': [{'type': 'table', 'content': []}]},
            {'type': 'doc', 'content': [{'type': 'bulletList', 'content': [{'type': 'listItem', 'content': [{'type': 'heading', 'attrs': {'level': 1}}]}]}]},
            {'type': 'doc', 'content': [{'type': 'table', 'content': [
                {'type': 'tableRow', 'content': [{'type': 'tableCell', 'content': [paragraph('x')]}]},
                {'type': 'tableRow', 'content': [{'type': 'tableCell', 'content': [paragraph('x')]}, {'type': 'tableCell', 'content': [paragraph('y')]}]}]}]},
            {'type': 'doc', 'content': [{'type': 'table', 'content': [{'type': 'tableRow', 'content': [
                {'type': 'tableCell', 'attrs': {'colspan': 2}, 'content': [paragraph('x')]}]}]}]},
        ]
        for bad in invalid:
            with self.subTest(document=bad): self.error('invalid_change', self.create, document=bad)

    def test_document_rejects_unsafe_or_malformed(self):
        for doc in [
            {'type': 'doc', 'content': [{'type': 'image', 'attrs': {'src': 'javascript:alert(1)'}}]},
            {'type': 'doc', 'content': [{'type': 'paragraph', 'attrs': {'style': 'x'}}]},
            {'type': 'doc', 'content': [{'type': 'paragraph', 'content': [{'type': 'text', 'text': 'x', 'marks': [{'type': 'link', 'attrs': {'href': 'javascript:x'}}]}]}]},
            {'type': 'doc', 'content': [{'type': 'heading', 'attrs': {'level': 4}}]},
            {'type': 'doc', 'content': [{'type': 'paragraph', 'content': [{'type': 'text', 'text': 'x' * 33000}]}]},
        ]:
            with self.subTest(doc=str(doc)[:100]):
                self.error('invalid_change', self.create, document=doc)


class WorkPageExecutionTests(OfficeWorkExecutionTests):
    def test_full_bounded_text_reaches_native_input(self):
        content = 'D' * 16000
        description = 'B' * 8000
        doc = {'type': 'doc', 'content': [{'type': 'paragraph', 'content': [{'type': 'text', 'text': content}]}]}
        task = self.create(document=doc, description=description)
        self.execute(task)
        self.office.tick()
        calls = [call for call in self.native.calls if call[1] == 'POST' and call[2] is None]
        native_input = calls[0][4]['input']
        self.assertIn(content, native_input)
        self.assertIn(description, native_input)

    def test_execution_snapshots_page_and_blocks_edits(self):
        task = self.create(document=DOC)
        _, scheduled = self.execute(task)
        self.assertEqual(scheduled['execution']['approved']['document_text'], 'Contexto aprovado')
        self.assert_error('work_execution_active', self.request, 'update', work_id=task['id'], body={
            'idempotency_key': str(uuid4()), 'expected_revision': scheduled['revision'], 'document': None})
        self.restart()
        self.office.tick()
        calls = [call for call in self.native.calls if call[1] == 'POST' and call[2] is None]
        self.assertIn('Contexto aprovado', calls[0][4]['input'])


class WorkPageTransportTests(WorkManagerApiTests):
    def test_http_limit_is_scoped_to_task_writes(self):
        headers = self.headers() | {'Origin': 'http://127.0.0.1:4187'}
        body = {'title': 'x' * 18000, 'idempotency_key': str(uuid4())}
        with patch.object(self.gateway, 'require_operator'):
            self.assertEqual(self.client.post(self.path(), headers=headers, json=body).status_code, 200)
            self.assertEqual(self.client.patch(self.path('/' + str(uuid4())), headers=headers, json=body).status_code, 200)
            self.assertEqual(self.client.post(self.path('/projects'), headers=headers, json=body).status_code, 400)


class EchoBroker:
    def request(self, **kwargs):
        return {'size': len(kwargs.get('body', {}).get('text', ''))}


class WorkPageSocketTests(unittest.TestCase):
    def test_socket_large_work_only(self):
        with tempfile.TemporaryDirectory() as temp:
            path = os.path.join(temp, 'office.sock')
            process = multiprocessing.Process(target=serve, args=(EchoBroker(), path, os.getuid()), daemon=True)
            process.start()
            try:
                # Python 3.14 forkserver/spawn imports the full app in this fixture.
                # Readiness is independent of the RPC deadline and host CPU budget.
                deadline = time.monotonic() + 15
                while not os.path.exists(path):
                    if not process.is_alive():
                        self.fail(f"Fixture broker exited before readiness: {process.exitcode}")
                    if time.monotonic() >= deadline:
                        self.fail("Fixture broker did not create its socket within 15 seconds")
                    time.sleep(.01)
                client = OperationClient(path)
                self.assertEqual(client.request('office_work_create', 'org', 'agent', body={'text': 'x' * 20000})['size'], 20000)
                with self.assertRaises(BrokerError) as error:
                    client.request('office_work_projects_create', 'org', 'agent', body={'text': 'x' * 20000})
                self.assertEqual(error.exception.code, 'invalid_change')
            finally:
                process.terminate()
                process.join(timeout=5)


if __name__ == '__main__':
    unittest.main()
