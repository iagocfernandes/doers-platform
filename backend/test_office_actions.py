import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from backend.app import create_app
from backend.office_actions import OfficeActions, NativeOfficeAPI
from backend.operations import BrokerError
from backend import test_platform as fixtures
from backend.test_platform import ORG_A, ORG_B, AGENT_A, AGENT_B, USER_A, USER_B


class FakeNative:
    def __init__(self):
        self.calls, self.runs, self.keys = [], {}, {}
        self.lose_acceptance = False

    def request(self, profile, method, run_id=None, action=None, body=None, key=None):
        self.calls.append((profile, method, run_id, action, body, key))
        if method == 'POST' and not run_id:
            if key not in self.keys:
                native_id = 'run_' + uuid4().hex
                self.keys[key] = native_id
                self.runs[native_id] = {'run_id': native_id, 'status': 'running', 'profile': profile}
            run_id = self.keys[key]
            if self.lose_acceptance:
                self.lose_acceptance = False
                raise BrokerError('native_office_unavailable')
            return {'run_id': run_id, 'status': 'started'}
        if action == 'stop':
            self.runs[run_id]['status'] = 'cancelled'
        if action == 'approval':
            self.runs[run_id].update(status='running')
            self.runs[run_id].pop('pending_controls', None)
        return dict(self.runs[run_id])

    def complete(self, output='Resposta real do runtime'):
        for run in self.runs.values():
            if run['status'] not in ('completed', 'cancelled'):
                run.update(status='completed', output=output)


class OfficeActionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.temp.name) / 'office.sqlite')
        self.config = {'bindings': [{'organization_id': ORG_A, 'agent_id': AGENT_A,
                                     'profiles': ['default', 'product-engineer', 'comercial']} ]}
        self.native = FakeNative()
        self.office = OfficeActions(self.config, self.path, native=self.native)

    def tearDown(self):
        self.office.db.close()
        self.temp.cleanup()

    def request(self, operation, **kwargs):
        return self.office.request(operation, ORG_A, AGENT_A, actor_id=USER_A, **kwargs)

    def create(self, kind='chat', profiles=None, **extra):
        body = dict(kind=kind, profile_ids=profiles or ['default'], message='Analise este texto, sem ferramentas.', idempotency_key=str(uuid4()))
        body.update(extra)
        return body, self.request('office_create', body=body)

    def test_archived_profile_history_remains_readable_but_cannot_generate(self):
        _, created = self.create(profiles=['product-engineer'])
        cid = created['conversation_id']
        self.office.db.execute("UPDATE office_runs SET status='completed',output='Entrega preservada'")
        self.office.db.execute("UPDATE office_conversations SET status='completed'")
        self.office.bindings[(ORG_A, AGENT_A)] = frozenset({'default'})
        history = self.request('office_get', conversation_id=cid)
        self.assertEqual(history['conversation_id'], cid)
        before = self.office.db.execute('SELECT count(*) FROM office_runs').fetchone()[0]
        with self.assertRaises(BrokerError) as error:
            self.request('office_message', conversation_id=cid,
                         body={'message': 'Continue', 'idempotency_key': str(uuid4())})
        self.assertEqual(error.exception.code, 'profile_archived')
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_runs').fetchone()[0], before)

    def test_chat_durable_history_native_session_and_native_idempotency(self):
        body, data = self.create()
        conversation = data['conversations'][0]
        self.assertEqual(data['conversation_id'], conversation['id'])
        self.assertEqual(conversation['status'], 'queued')
        self.assertEqual(self.native.calls, [])
        replay = self.request('office_create', body=body)
        self.assertEqual(len(replay['conversations']), 1)
        self.assertEqual(replay['conversation_id'], conversation['id'])
        self.office.tick()
        first = self.native.calls[-1]
        self.assertEqual(first[0:4], ('default', 'POST', None, None))
        self.assertTrue(first[4]['session_id'].startswith('office_'))
        self.assertEqual(first[4]['input'], body['message'])
        self.assertIn('canais externos', first[4]['instructions'])
        self.native.complete()
        self.office.tick()
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=self.native)
        data = self.request('office_list')
        self.assertEqual(data['conversations'][0]['status'], 'completed')
        self.assertEqual(data['conversations'][0]['messages'][-1]['text'], 'Resposta real do runtime')
        self.assertNotIn('native_session', json.dumps(data))
        self.assertNotIn(first[4]['session_id'], json.dumps(data))
        self.assertNotIn(next(iter(self.native.runs)), json.dumps(data))
        self.request('office_message', conversation_id=conversation['id'], body={'message': 'Continue.', 'idempotency_key': str(uuid4())})
        self.office.tick()
        self.assertEqual(self.native.calls[-1][4]['session_id'], first[4]['session_id'])

    def test_scope_guesses_native_ids_and_foreign_profiles_are_rejected(self):
        _, data = self.create()
        conversation = data['conversations'][0]
        for org, agent, actor in [(ORG_B, AGENT_A, USER_A), (ORG_A, AGENT_B, USER_A)]:
            with self.assertRaises(BrokerError):
                self.office.request('office_list', org, agent, actor_id=actor)
        self.assertEqual(self.office.request('office_list', ORG_A, AGENT_A, actor_id=USER_B)['conversations'], [])
        with self.assertRaises(BrokerError):
            self.office.request('office_message', ORG_A, AGENT_A, actor_id=USER_B, conversation_id=conversation['id'],
                                body={'message': 'Forged', 'idempotency_key': str(uuid4())})
        for extra in [{'profile_ids': ['marina']}, {'session_id': 'existing_customer_chat'}, {'profile_ids': ['../default']}, {'kind': 'shell'}]:
            with self.assertRaises(BrokerError):
                self.create(**extra)
        self.assertEqual(self.native.calls, [])

    def test_lost_acceptance_recovery_reuses_native_key_without_duplicate_run(self):
        _, data = self.create(kind='task', profiles=['product-engineer'])
        self.native.lose_acceptance = True
        self.office.tick()
        self.assertEqual(len(self.native.runs), 1)
        self.assertEqual(self.request('office_list')['conversations'][0]['runs'][0]['connection_status'], 'unavailable')
        self.office.tick()
        self.assertEqual(len(self.native.runs), 1)
        self.assertEqual(self.native.calls[0][-1], self.native.calls[1][-1])
        self.assertEqual(self.request('office_list')['conversations'][0]['runs'][0]['connection_status'], 'connected')

    def test_completed_admission_replay_fetches_real_output_before_terminal(self):
        self.create()
        original = self.native.request
        def replay(*args, **kwargs):
            answer = original(*args, **kwargs)
            if kwargs.get('key'):
                self.native.complete('Recovered actual answer')
                answer['status'] = 'completed'
            return answer
        with patch.object(self.native, 'request', side_effect=replay):
            self.office.tick()
        conversation = self.request('office_list')['conversations'][0]
        self.assertEqual(conversation['status'], 'completed')
        self.assertEqual(conversation['messages'][-1]['text'], 'Recovered actual answer')

    def test_true_meeting_waits_for_participants_then_consolidates_once(self):
        _, data = self.create(kind='meeting', profiles=['comercial', 'product-engineer'])
        self.office.tick()
        self.assertEqual(len(self.native.runs), 2)
        self.native.complete('Contribuição real')
        self.office.tick()
        data = self.request('office_list')['conversations'][0]
        self.assertEqual(len(data['runs']), 3)
        self.assertEqual(data['runs'][-1]['phase'], 'consolidation')
        self.assertEqual(data['runs'][-1]['profile_id'], 'default')
        self.assertEqual(data['status'], 'queued')
        self.office.tick()
        self.assertEqual(len(self.native.runs), 3)
        self.assertIn('comercial:\nContribuição real', self.native.calls[-1][4]['input'])
        self.native.complete('Consolidação real')
        self.office.tick()
        self.office.tick()
        self.assertEqual(len(self.native.runs), 3)
        data = self.request('office_list')['conversations'][0]
        self.assertEqual(data['status'], 'completed')
        self.assertEqual(len([m for m in data['messages'] if m['role'] == 'assistant']), 3)

    def test_busy_and_conflict_do_not_submit_new_work(self):
        body, data = self.create()
        with self.assertRaises(BrokerError) as caught:
            self.request('office_create', body=body | {'message': 'Changed'})
        self.assertEqual(caught.exception.status, 409)
        with self.assertRaises(BrokerError) as caught:
            self.request('office_message', conversation_id=data['conversations'][0]['id'], body={'message': 'Concurrent', 'idempotency_key': str(uuid4())})
        self.assertEqual(caught.exception.code, 'office_busy')
        self.assertEqual(self.native.calls, [])

    def test_cancel_before_admission_never_executes_stale_worker_copy(self):
        _, data = self.create()
        stale = self.office.db.execute('SELECT * FROM office_runs').fetchone()
        self.request('office_stop', run_id=data['conversations'][0]['runs'][0]['id'], body={})
        self.office._advance(stale)
        self.office.tick()
        self.assertEqual(self.native.calls, [])
        self.assertEqual(self.request('office_list')['conversations'][0]['status'], 'cancelled')

    def test_approval_forwards_only_exact_request_once_or_deny_and_stored_generation(self):
        _, data = self.create()
        run_id = data['conversations'][0]['runs'][0]['id']
        self.office.tick()
        native_run = next(iter(self.native.runs))
        self.native.runs[native_run].update(status='waiting_for_approval', execution_generation=7,
            pending_controls=[{'kind': 'approval', 'prompt_id': 'approval-123', 'description': 'Confirmar ação', 'command': 'safe command'}])
        self.office.tick()
        approval = self.request('office_list')['conversations'][0]['runs'][0]['approval']
        self.assertEqual(approval['choices'], ['once', 'deny'])
        for body in [{'choice': 'always', 'request_id': 'approval-123'}, {'choice': 'once', 'request_id': 'other'},
                     {'choice': 'once', 'request_id': 'approval-123', 'execution_generation': 999}]:
            with self.assertRaises(BrokerError):
                self.request('office_approval', run_id=run_id, body=body)
        self.request('office_approval', run_id=run_id, body={'choice': 'once', 'request_id': 'approval-123'})
        self.assertEqual(self.native.calls[-1][3:5], ('approval', {'choice': 'once', 'request_id': 'approval-123', 'execution_generation': 7}))

    def test_loopback_transport_never_accepts_arbitrary_host_verb_or_run_path(self):
        api = NativeOfficeAPI({'default': 'private-key-1234567890'})
        with patch('backend.office_actions.http.client.HTTPConnection') as connection:
            for profile, method, run, action in [('marina', 'POST', None, None), ('default', 'DELETE', None, None),
                                                 ('default', 'GET', '../../sessions', None), ('default', 'POST', 'run_' + 'a' * 32, 'shell')]:
                with self.assertRaises(BrokerError):
                    api.request(profile, method, run, action)
            connection.assert_not_called()
        for keys in [{'../x': 'private-key-1234567890'}, {'default': 'short'}]:
            with self.assertRaises(ValueError):
                NativeOfficeAPI(keys)

    def test_permanent_native_rejection_stops_retry_and_unknown_is_not_failed(self):
        self.create()
        with patch.object(self.native, 'request', side_effect=BrokerError('native_office_rejected', 401)) as native:
            self.office.tick()
            self.office.tick()
            self.assertEqual(native.call_count, 1)
        data = self.request('office_list')['conversations'][0]
        self.assertEqual(data['status'], 'failed')
        self.assertEqual(data['runs'][0]['error_code'], 'native_office_rejected')
        self.create(kind='task')
        self.office.tick()
        with patch.object(self.native, 'request', side_effect=BrokerError('native_run_unknown')):
            self.office.tick()
        data = self.request('office_list')['conversations'][0]
        self.assertEqual(data['status'], 'unknown')
        self.assertEqual(data['runs'][0]['error_code'], 'native_run_unknown')

    def test_utf8_snapshot_aggregate_budget_is_bounded(self):
        for _ in range(8):
            _, data = self.create(message='😀' * 7000)
            self.office.tick()
            self.native.complete('😀' * 12000)
            self.office.tick()
        data = self.request('office_list')
        self.assertLessEqual(len(json.dumps(data, ensure_ascii=False).encode()), 1024 * 1024)

    def finish_meeting(self, output='Consolidação final real'):
        self.office.tick()
        self.native.complete('Contribuição real')
        self.office.tick()
        self.office.tick()
        self.native.complete(output)
        self.office.tick()

    def detail(self, identifier, **kwargs):
        return self.request('office_get', conversation_id=identifier, **kwargs)['conversations'][0]

    def test_review_and_close_are_exact_durable_local_and_reopen_is_new_round(self):
        _, data = self.create(kind='meeting', profiles=['comercial', 'product-engineer'])
        identifier = data['conversation_id']
        self.assertEqual(self.detail(identifier)['meeting_state'], 'contributing')
        self.finish_meeting()
        meeting = self.detail(identifier)
        self.assertEqual(meeting['meeting_state'], 'awaiting_review')
        self.assertTrue(meeting['result_unread'])
        final = meeting['result']
        self.assertEqual(final['text'], 'Consolidação final real')
        message = next(m for m in meeting['messages'] if m['run_id'] == final['id'])
        self.assertEqual(message['phase'], 'consolidation')
        self.assertEqual(message['round_id'], meeting['round_id'])
        calls = len(self.native.calls)
        reviewed = self.request('office_review', conversation_id=identifier, body={'result_id': final['id']})
        self.assertFalse(reviewed['conversations'][0]['result_unread'])
        self.assertEqual(reviewed['unread_results'], [])
        closed = self.request('office_close', conversation_id=identifier, body={'round_id': meeting['round_id']})
        closed_at = closed['conversations'][0]['closed_at']
        self.assertEqual(closed['conversations'][0]['meeting_state'], 'closed')
        self.assertEqual(closed['meeting_presence'], [])
        self.assertEqual(self.request('office_close', conversation_id=identifier, body={'round_id': meeting['round_id']})['conversations'][0]['closed_at'], closed_at)
        self.assertEqual(len(self.native.calls), calls)
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=self.native)
        self.assertEqual(self.detail(identifier)['result']['reviewed_at'], reviewed['conversations'][0]['result']['reviewed_at'])
        self.assertEqual(self.detail(identifier)['closed_at'], closed_at)
        self.request('office_message', conversation_id=identifier, body={'message': 'Nova rodada', 'idempotency_key': str(uuid4())})
        reopened = self.detail(identifier)
        self.assertNotEqual(reopened['round_id'], meeting['round_id'])
        self.assertIsNone(reopened['result'])
        self.assertIsNone(reopened['closed_at'])
        self.assertEqual(reopened['meeting_state'], 'contributing')
        for operation, body in [('office_review', {'result_id': final['id']}), ('office_close', {'round_id': meeting['round_id']}),
                                ('office_close', {'round_id': reopened['round_id']})]:
            with self.assertRaises(BrokerError) as caught:
                self.request(operation, conversation_id=identifier, body=body)
            self.assertEqual(caught.exception.status, 409)
        self.finish_meeting('Resultado da nova rodada')
        self.assertTrue(self.detail(identifier)['result_unread'])

    def test_lifecycle_and_detail_cannot_be_forged_across_actor_org_or_agent(self):
        _, data = self.create(kind='meeting', profiles=['comercial', 'product-engineer'])
        self.finish_meeting()
        meeting = self.detail(data['conversation_id'])
        calls = len(self.native.calls)
        for context in [(ORG_A, AGENT_A, USER_B), (ORG_B, AGENT_A, USER_A), (ORG_A, AGENT_B, USER_A)]:
            for operation, kwargs in [('office_get', {}), ('office_review', {'body': {'result_id': meeting['result']['id']}}),
                                      ('office_close', {'body': {'round_id': meeting['round_id']}})]:
                with self.assertRaises(BrokerError) as caught:
                    self.office.request(operation, *context[:2], actor_id=context[2], conversation_id=meeting['id'], **kwargs)
                self.assertEqual(caught.exception.status, 404)
        self.assertEqual(calls, len(self.native.calls))

    def test_missing_empty_or_failed_consolidation_is_not_a_delivered_result(self):
        _, data = self.create(kind='meeting', profiles=['comercial', 'product-engineer'])
        identifier = data['conversation_id']
        self.finish_meeting('   ')
        meeting = self.detail(identifier)
        self.assertEqual(meeting['meeting_state'], 'needs_attention')
        self.assertIsNone(meeting['result'])
        self.assertFalse(meeting['result_unread'])
        self.assertEqual(self.request('office_list')['unread_results'], [])
        self.request('office_message', conversation_id=identifier, body={'message': 'Outra tentativa', 'idempotency_key': str(uuid4())})
        self.office.tick()
        self.native.complete('')
        self.office.tick()
        meeting = self.detail(identifier)
        self.assertEqual(len(meeting['runs']), 2)
        self.assertEqual(meeting['meeting_state'], 'needs_attention')
        self.assertIsNone(meeting['result'])
        self.request('office_close', conversation_id=identifier, body={'round_id': meeting['round_id']})
        self.assertEqual(self.detail(identifier)['meeting_state'], 'closed')

    def test_overlap_reserves_facilitator_across_actors_only_until_terminal(self):
        _, data = self.create(kind='meeting', profiles=['comercial', 'product-engineer'])
        body = {'kind': 'meeting', 'profile_ids': ['default', 'comercial'], 'message': 'Outra pauta', 'idempotency_key': str(uuid4())}
        with self.assertRaises(BrokerError) as caught:
            self.office.request('office_create', ORG_A, AGENT_A, actor_id=USER_B, body=body)
        self.assertEqual((caught.exception.code, caught.exception.status), ('office_busy', 409))
        self.assertEqual(len(self.request('office_list')['conversations']), 1)
        self.finish_meeting()
        newer = self.office.request('office_create', ORG_A, AGENT_A, actor_id=USER_B, body=body)
        self.assertEqual(newer['conversations'][0]['meeting_state'], 'contributing')
        self.assertEqual(self.detail(data['conversation_id'])['meeting_state'], 'awaiting_review')

    def test_kind_history_pages_include_legacy_tasks_and_no_eight_item_cutoff(self):
        identifiers = []
        for index in range(25):
            _, data = self.create(kind='task' if index % 2 else 'chat')
            identifiers.append(data['conversation_id'])
            self.office.tick()
            self.native.complete()
            self.office.tick()
        first = self.request('office_list', kind='chat')
        self.assertEqual(len(first['conversations']), 20)
        self.assertEqual(first['total_counts'], {'chat': 25, 'meeting': 0})
        self.assertTrue(first['has_more'])
        second = self.request('office_list', kind='chat', cursor=first['next_cursor'])
        found = first['conversations'] + second['conversations']
        self.assertEqual({c['id'] for c in found}, set(identifiers))
        self.assertEqual(len(found), 25)
        self.assertTrue(all(c['kind'] == 'chat' for c in found))
        self.assertFalse(second['has_more'])
        self.assertIsNone(second['next_cursor'])
        self.assertEqual(self.detail(identifiers[0])['id'], identifiers[0])
        self.assertEqual(self.request('office_list', kind='meeting')['conversations'], [])
        with self.assertRaises(BrokerError):
            self.request('office_list', kind='meeting', cursor=first['next_cursor'])

    def test_detail_message_pages_have_truthful_boundaries_and_full_latest_round(self):
        _, data = self.create()
        identifier = data['conversation_id']
        for index in range(14):
            self.office.tick()
            self.native.complete('Resposta ' + str(index))
            self.office.tick()
            if index < 13:
                self.request('office_message', conversation_id=identifier, body={'message': 'Pergunta ' + str(index), 'idempotency_key': str(uuid4())})
        first = self.detail(identifier)
        self.assertEqual(len(first['messages']), 20)
        self.assertTrue(first['has_more_messages'])
        second = self.detail(identifier, before=first['next_message_cursor'])
        self.assertEqual(len(second['messages']), 8)
        self.assertFalse(second['has_more_messages'])
        self.assertIsNone(second['next_message_cursor'])
        self.assertEqual(len({m['id'] for m in first['messages'] + second['messages']}), 28)
        self.assertEqual(first['runs'], second['runs'])
        for cursor in ['bad', self.office._cursor(1, str(uuid4()), 'messages:' + str(uuid4()))]:
            with self.assertRaises(BrokerError):
                self.detail(identifier, before=cursor)

    def test_unread_presence_and_result_survive_list_trimming_and_utf8_pages(self):
        _, data = self.create(kind='meeting', profiles=['comercial', 'product-engineer'])
        identifier = data['conversation_id']
        self.finish_meeting('😀' * 12000)
        for _ in range(22):
            self.create(message='😀' * 7000)
            self.office.tick()
            self.native.complete('😀' * 12000)
            self.office.tick()
        data = self.request('office_list', kind='chat')
        self.assertEqual(data['unread_results'][0]['id'], identifier)
        self.assertEqual(data['meeting_presence'][0]['id'], identifier)
        self.assertNotIn(identifier, {c['id'] for c in data['conversations']})
        seen = set()
        while True:
            self.assertLessEqual(len(json.dumps(data, ensure_ascii=False).encode()), 1024 * 1024)
            seen.update(c['id'] for c in data['conversations'])
            if not data['has_more']:
                break
            self.assertTrue(data['next_cursor'])
            data = self.request('office_list', kind='chat', cursor=data['next_cursor'])
        self.assertEqual(len(seen), 22)
        self.assertEqual(self.detail(identifier)['result']['text'], '😀' * 12000)

    def test_additive_lifecycle_schema_preserves_old_positional_inserts(self):
        columns = self.office.db.execute('PRAGMA table_info(office_conversations)').fetchall()
        self.assertEqual(len(columns), 10)
        identifier = str(uuid4())
        self.office.db.execute('INSERT INTO office_conversations VALUES(?,?,?,?,?,?,?,?,?,?)',
                               (identifier, ORG_A, AGENT_A, USER_A, 'task', 'Legacy record', '["default"]', 'completed', 1, 1))
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=self.native)
        self.assertEqual(self.detail(identifier)['kind'], 'chat')
        self.assertEqual(self.request('office_list')['total_counts']['chat'], 1)
        self.request('office_message', conversation_id=identifier, body={'message': 'Continue', 'idempotency_key': str(uuid4())})
        self.assertEqual(self.detail(identifier)['status'], 'queued')

    def test_concurrent_new_round_and_old_close_cannot_close_new_work(self):
        _, data = self.create(kind='meeting', profiles=['comercial', 'product-engineer'])
        identifier = data['conversation_id']
        self.finish_meeting()
        old_round = self.detail(identifier)['round_id']
        start = threading.Barrier(3)
        outcomes = []
        def close():
            start.wait()
            try:
                self.request('office_close', conversation_id=identifier, body={'round_id': old_round})
                outcomes.append('closed_old')
            except BrokerError as exc:
                outcomes.append(exc.status)
        def reopen():
            start.wait()
            self.request('office_message', conversation_id=identifier, body={'message': 'Nova rodada concorrente', 'idempotency_key': str(uuid4())})
            outcomes.append('reopened')
        threads = [threading.Thread(target=close), threading.Thread(target=reopen)]
        for worker in threads:
            worker.start()
        start.wait()
        for worker in threads:
            worker.join(5)
            self.assertFalse(worker.is_alive())
        self.assertIn('reopened', outcomes)
        self.assertEqual(len(outcomes), 2)
        meeting = self.detail(identifier)
        self.assertNotEqual(meeting['round_id'], old_round)
        self.assertEqual(meeting['meeting_state'], 'contributing')
        self.assertIsNone(meeting['closed_at'])


class OfficeActionApiTests(unittest.TestCase):
    headers = fixtures.PlatformTests.headers
    upstream = fixtures.PlatformTests.upstream
    tearDown = fixtures.PlatformTests.tearDown

    def setUp(self):
        fixtures.PlatformTests.setUp(self)
        self.action_calls = []
        class Actions:
            def request(inner, *args, **kwargs):
                self.action_calls.append((args, kwargs))
                return {'enabled': True, 'capabilities': {'chat': True}, 'conversations': []}
        self.client.close()
        self.client = TestClient(create_app(settings=self.settings, gateway=self.gateway, bindings=self.bindings, office_operations=Actions()), base_url='http://127.0.0.1:4187')

    def test_owner_check_same_origin_and_scoped_actor_precede_enqueue(self):
        path = f'/api/agents/{AGENT_A}/office/conversations?organization_id={ORG_A}'
        headers = self.headers() | {'Origin': 'http://127.0.0.1:4187'}
        self.assertEqual(self.client.post(path, headers=self.headers(), json={}).status_code, 400)
        self.assertEqual(self.client.post(path, headers=headers, json={}).status_code, 403)
        self.assertEqual(self.action_calls, [])
        with patch.object(self.gateway, 'require_operator') as operator:
            response = self.client.post(path, headers=headers, json={'message': 'Approved caller'})
            self.assertEqual(response.status_code, 200)
            operator.assert_called_once()
        self.assertEqual(self.action_calls[0][0], ('office_create', ORG_A, AGENT_A))
        self.assertEqual(self.action_calls[0][1]['actor_id'], USER_A)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertEqual(self.client.post(path, headers=headers | {'Origin': 'https://foreign.test'}, json={}).status_code, 403)
        self.assertEqual(len(self.action_calls), 1)


if __name__ == '__main__':
    unittest.main()
