"""Putting away and deleting conversations: what goes, what stays and who may do it."""
import http.server
import json
import threading
import unittest
from uuid import uuid4

from backend import test_office_actions as actions
from backend import test_office_work_deliveries as deliveries
from backend.office_actions import NativeOfficeAPI
from backend.operations import BrokerError
from backend.test_platform import AGENT_A, ORG_A, USER_A, USER_B

KEPT = {'office_conversations', 'office_requests', 'office_session_removals'}


class ArchiveTests(unittest.TestCase):
    setUp = actions.OfficeActionTests.setUp
    tearDown = actions.OfficeActionTests.tearDown
    request = actions.OfficeActionTests.request
    create = actions.OfficeActionTests.create

    def talk(self, title='Relatório de dezembro', **extra):
        _, made = self.create(title=title, **extra)
        self.office.tick()
        self.native.complete()
        self.office.tick()
        return made['conversation_id']

    def ids(self, kind='chat'):
        return [item['id'] for item in self.request('office_list', kind=kind)['conversations']]

    def archive(self, cid, value=True):
        return self.request('office_archive', conversation_id=cid, body={'archived': value})

    def refused(self, code, operation, actor=USER_A, **kwargs):
        with self.assertRaises(BrokerError) as error:
            self.office.request(operation, ORG_A, AGENT_A, actor_id=actor, **kwargs)
        self.assertEqual(error.exception.code, code)

    def test_archived_leaves_the_list_keeps_everything_and_returns_to_its_place(self):
        first, second = self.talk('Primeira'), self.talk('Segunda')
        answer = self.archive(first)
        self.assertEqual(answer['total_counts'], {'chat': 1, 'meeting': 0, 'archived': 1})
        self.assertEqual((self.ids(), self.ids('archived')), ([second], [first]))
        opened = self.request('office_get', conversation_id=first)['conversations'][0]
        self.assertTrue(opened['archived'])
        self.assertEqual(opened['messages'][-1]['text'], 'Resposta real do runtime')
        self.archive(first, False)
        self.assertEqual((self.ids(), self.ids('archived')), ([second, first], []))

    def test_writing_in_an_archived_conversation_brings_it_back(self):
        cid = self.talk()
        self.archive(cid)
        self.request('office_message', conversation_id=cid, body={'message': 'Mais uma coisa', 'idempotency_key': str(uuid4())})
        self.assertEqual((self.ids(), self.ids('archived')), ([cid], []))

    def test_work_in_progress_is_neither_archived_nor_deleted(self):
        _, made = self.create()
        cid = made['conversation_id']
        self.office.tick()
        self.refused('office_busy', 'office_archive', conversation_id=cid, body={'archived': True})
        self.refused('office_busy', 'office_delete', conversation_id=cid, body={})
        self.assertEqual(self.ids(), [cid])

    def test_only_who_talks_there_may_do_it_and_the_body_is_exact(self):
        cid = self.talk()
        self.refused('not_found', 'office_archive', actor=USER_B, conversation_id=cid, body={'archived': True})
        self.refused('not_found', 'office_delete', actor=USER_B, conversation_id=cid, body={})
        for body in ({}, {'archived': 1}, {'archived': True, 'x': 1}):
            self.refused('invalid_change', 'office_archive', conversation_id=cid, body=body)
        self.refused('invalid_change', 'office_delete', conversation_id=cid, body={'force': True})
        self.assertEqual(self.ids(), [cid])

    def test_archived_and_deleted_conversations_free_the_limit(self):
        cid = self.talk()
        row = self.office.db.execute('SELECT * FROM office_conversations').fetchone()
        for _ in range(99):
            self.office.db.execute('INSERT INTO office_conversations(id,organization,agent,actor,kind,title,profiles,status,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?)',
                                   (str(uuid4()), *tuple(row)[1:10]))
        with self.assertRaises(BrokerError) as error:
            self.create()
        self.assertEqual(error.exception.code, 'office_limit')
        self.archive(cid)
        self.create()
        with self.assertRaises(BrokerError):
            self.create()
        self.request('office_delete', conversation_id=self.ids()[-1], body={})
        self.create()

    def test_delete_erases_every_trace_and_asks_hermes_for_each_session(self):
        kept, cid = self.talk('Outra conversa'), self.talk('Segredo no título')
        run = self.office.db.execute('SELECT * FROM office_runs WHERE conversation=?', (cid,)).fetchone()
        root = self.office.media.root
        for name in ('inbox', 'outbox'):
            (root / run['id'] / name).mkdir(parents=True, exist_ok=True)
            (root / run['id'] / name / 'nota.txt').write_text('Segredo no arquivo')
        now = run['created']
        self.office.db.execute('INSERT INTO office_session_lineage VALUES(?,?,?,?,?)', ('default', 'continuada', run['native_session'], run['id'], now))
        self.office.db.execute("INSERT INTO office_run_steers VALUES(?,?,?,'sent',?,1)", (run['id'], str(uuid4()), 'Segredo na orientação', now))
        self.office.db.execute("INSERT INTO office_media(id,organization,agent,actor,filename,mime,size,sha256,status,created,target_conversation) VALUES('m',?,?,?,'segredo.txt','text/plain',1,'x','uploading',?,?)",
                               (ORG_A, AGENT_A, USER_A, now, cid))
        asked = []
        self.native.remove_session = lambda profile, session: asked.append((profile, session))
        answer = self.request('office_delete', conversation_id=cid, body={})
        self.assertEqual(answer['deleted'], {'id': cid, 'agent_waiting': False})
        self.assertEqual(sorted(asked), sorted([('default', run['native_session']), ('default', 'continuada')]))
        self.assertEqual(self.ids(), [kept])
        self.refused('not_found', 'office_get', conversation_id=cid)
        self.refused('not_found', 'office_delete', conversation_id=cid, body={})
        self.refused('not_found', 'office_message', conversation_id=cid, body={'message': 'Oi', 'idempotency_key': str(uuid4())})
        self.assertFalse((root / run['id']).exists())
        tables = [row[0] for row in self.office.db.execute("SELECT name FROM sqlite_master WHERE type='table'")]
        for table in tables:
            for row in self.office.db.execute(f'SELECT * FROM {table}'):
                values = [str(value) for value in tuple(row)]
                self.assertFalse(any('egredo' in value for value in values), table)
                if table not in KEPT:
                    self.assertFalse({cid, run['id']} & set(values), table)

    def test_hermes_away_does_not_hold_the_person_and_is_asked_again(self):
        cid = self.talk()
        answers = [BrokerError('native_office_unavailable'), BrokerError('native_office_rejected', 409), None]
        asked = []

        def remove(profile, session):
            asked.append(session)
            answer = answers.pop(0)
            if answer:
                raise answer
        self.native.remove_session = remove
        self.assertTrue(self.request('office_delete', conversation_id=cid, body={})['deleted']['agent_waiting'])
        self.office.tick()
        self.assertEqual(len(asked), 1)  # Not before its time.
        for expected in (2, 3):
            self.office.db.execute('UPDATE office_session_removals SET next_try=0')
            self.office.tick()
            self.assertEqual(len(asked), expected)
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_session_removals').fetchone()[0], 0)

    def test_with_hermes_away_only_one_session_is_waited_for(self):
        cid = self.talk()
        run = self.office.db.execute('SELECT * FROM office_runs').fetchone()
        for number in range(5):
            self.office.db.execute('INSERT INTO office_session_lineage VALUES(?,?,?,?,?)',
                                   ('default', f'continuada-{number}', run['native_session'], run['id'], run['created']))
        asked = []

        def remove(profile, session):
            asked.append(session)
            raise BrokerError('native_office_unavailable')
        self.native.remove_session = remove
        self.assertTrue(self.request('office_delete', conversation_id=cid, body={})['deleted']['agent_waiting'])
        self.office.tick()
        self.assertEqual(len(asked), 1)
        self.native.remove_session = lambda profile, session: asked.append(session)
        for _ in range(2):
            self.office.db.execute('UPDATE office_session_removals SET next_try=0')
            self.office.tick()
        self.assertEqual((len(asked), len(set(asked))), (7, 6))
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_session_removals').fetchone()[0], 0)
        self.assertIn('office_delete', self.office.side_operations)

    def test_a_continuation_not_confirmed_goes_too_unless_another_conversation_uses_it(self):
        other, cid = self.talk('Outra'), self.talk('Esta')
        run = {row['conversation']: row for row in self.office.db.execute('SELECT * FROM office_runs')}
        for target, expected in (('nova-sessao', True), (run[other]['native_session'], False)):
            self.office.db.execute('INSERT OR REPLACE INTO office_session_checks(run,target) VALUES(?,?)', (run[cid]['id'], target))
            self.office.db.execute('BEGIN')
            _, sessions = self.office.archive._erase(cid)
            self.office.db.execute('ROLLBACK')
            self.assertIn(('default', run[cid]['native_session']), sessions)
            self.assertEqual(('default', target) in sessions, expected)

    def test_a_reading_that_ends_after_the_deletion_leaves_nothing(self):
        cid = self.talk()
        run = self.office.db.execute('SELECT * FROM office_runs').fetchone()
        read = self.native.activity

        def slow(*args):
            self.request('office_delete', conversation_id=cid, body={})
            return read(*args)
        self.native.activity = slow
        self.office._sync_activity(run, terminal=True)
        for table in ('office_run_activity', 'office_run_activity_cursors', 'office_run_activity_sync'):
            self.assertEqual(self.office.db.execute(f'SELECT count(*) FROM {table}').fetchone()[0], 0, table)


class DeletedOriginTests(unittest.TestCase):
    setUp = deliveries.WorkDeliveryTests.setUp
    tearDown = deliveries.WorkDeliveryTests.tearDown
    request = deliveries.WorkDeliveryTests.request
    create = deliveries.WorkDeliveryTests.create
    item = deliveries.WorkDeliveryTests.item
    execute = deliveries.WorkDeliveryTests.execute
    delivered = deliveries.WorkDeliveryTests.delivered
    list = deliveries.WorkDeliveryTests.list

    def test_a_task_keeps_its_delivery_and_can_be_approved_without_the_conversation(self):
        task = self.delivered()
        before = self.list(task)
        run = self.office.db.execute('SELECT * FROM office_runs').fetchone()
        self.native.events[run['native_run']] = [{'event': 'tool.started', 'seq': 900, 'tool': 'terminal', 'preview': 'cat segredo.txt'}]
        self.office.db.execute('UPDATE office_run_activity_sync SET complete=0,next_check=0')
        self.office.request('office_delete', ORG_A, AGENT_A, actor_id=USER_A, conversation_id=run['conversation'], body={})
        self.office.tick()
        self.office._sync_activity(run, terminal=True)
        for table in ('office_run_activity', 'office_run_step_details', 'office_run_activity_sync'):
            self.assertEqual(self.office.db.execute(f'SELECT count(*) FROM {table}').fetchone()[0], 0, table)
        self.assertEqual(self.list(task), before)
        file = before[0]['attachments'][0]['id']
        part = self.office.request('office_work_attachment_download', ORG_A, AGENT_A, actor_id=USER_A, work_id=task['id'], attachment_id=file)
        self.assertTrue(part['eof'])
        self.assertEqual(self.office.db.execute('SELECT input FROM office_runs').fetchone()[0], '')
        self.assertEqual(self.office.db.execute("SELECT count(*) FROM office_messages WHERE role='user'").fetchone()[0], 0)
        after = self.item(task['id'])
        self.assertIsNone(after['conversation_id'])
        self.assertIsNone(after['execution']['conversation_id'])
        saved = self.office.request('office_work_update', ORG_A, AGENT_A, actor_id=USER_A, work_id=task['id'],
                                    body={'title': 'Novo título', 'expected_revision': after['revision'], 'idempotency_key': str(uuid4())})['item']
        approved = self.office.request('office_work_delivery_approve', ORG_A, AGENT_A, actor_id=USER_A, work_id=task['id'], delivery_id=before[0]['id'],
                                       body={'expected_revision': saved['revision'], 'idempotency_key': str(uuid4())})
        self.assertEqual((approved['item']['title'], approved['item']['status']), ('Novo título', 'completed'))

    def test_work_that_delivered_nothing_leaves_nothing(self):
        task = self.create()
        self.execute(task)
        self.office.tick()
        for run in self.native.runs.values():
            run.update(status='failed', output='')
        self.office.tick()
        before = self.item(task['id'])['execution']
        self.assertEqual(before['state'], 'failed')
        cid = self.office.db.execute('SELECT conversation FROM office_runs').fetchone()[0]
        self.office.request('office_delete', ORG_A, AGENT_A, actor_id=USER_A, conversation_id=cid, body={})
        for table in ('office_runs', 'office_messages'):
            self.assertEqual(self.office.db.execute(f'SELECT count(*) FROM {table}').fetchone()[0], 0, table)
        after = self.item(task['id'])['execution']
        self.assertEqual((after['state'], after['run_id']), ('failed', None))

    def test_a_task_made_in_a_conversation_can_still_be_edited(self):
        made = self.office.request('office_create', ORG_A, AGENT_A, actor_id=USER_A,
                                   body={'kind': 'chat', 'profile_ids': ['default'], 'message': 'Oi', 'idempotency_key': str(uuid4())})['conversation_id']
        self.office.tick()
        self.native.complete('Certo.')
        self.office.tick()
        task = self.create(conversation_id=made)
        self.office.request('office_delete', ORG_A, AGENT_A, actor_id=USER_A, conversation_id=made, body={})
        saved = self.office.request('office_work_update', ORG_A, AGENT_A, actor_id=USER_A, work_id=task['id'],
                                    body={'title': 'Continua', 'expected_revision': task['revision'], 'idempotency_key': str(uuid4())})['item']
        self.assertEqual((saved['title'], saved['conversation_id']), ('Continua', None))
        with self.assertRaises(BrokerError):
            self.create(conversation_id=made)


class NativeRemovalTests(unittest.TestCase):
    def test_only_a_session_hermes_does_not_have_counts_as_gone(self):
        answers, seen = [], []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_DELETE(self):
                seen.append(self.path)
                status, body = answers.pop(0)
                raw = json.dumps(body).encode()
                self.send_response(status)
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def log_message(self, *_args):
                pass
        server = http.server.HTTPServer(('127.0.0.1', 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        native = NativeOfficeAPI({'default': 'k' * 32}, server.server_port)
        answers += [(200, {'deleted': True}), (404, {'error': {'code': 'session_not_found'}})]
        native.remove_session('default', 'office_a')
        native.remove_session('default', 'office_a')
        for refusal in ((404, {'error': {'code': 'unknown_profile'}}), (404, ['x']), (409, {'error': {'code': 'session_active_turn'}}), (503, {})):
            answers.append(refusal)
            with self.assertRaises(BrokerError):
                native.remove_session('default', 'office_a')
        self.assertEqual(set(seen), {'/p/default/api/sessions/office_a'})
        for profile, session in (('outro', 'office_a'), ('default', '../x')):
            with self.assertRaises(BrokerError):
                native.remove_session(profile, session)


if __name__ == '__main__':
    unittest.main()
