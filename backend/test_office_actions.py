import json
import sqlite3
import http.server
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi.testclient import TestClient
from backend.app import create_app
from backend.office_actions import ActivityBatch, MAX_ACTIVITY_RESPONSE, OfficeActions, NativeOfficeAPI, public_activity, agent_proposal, AGENT_SETUP_INSTRUCTIONS
from backend.operations import BrokerError
from backend import test_platform as fixtures
from backend.test_platform import ORG_A, ORG_B, AGENT_A, AGENT_B, USER_A, USER_B


class FakeNative:
    def __init__(self):
        self.calls, self.runs, self.keys = [], {}, {}
        self.lose_acceptance = False
        self.events = {}
        self.activity_limit = None
        self.activity_cursors = []
        self.histories, self.steers = {}, []
        self.session = Mock(side_effect=BrokerError('native_office_rejected', 404))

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
        if action == 'steer':
            if self.runs[run_id]['status'] != 'running':
                raise BrokerError('native_office_rejected', 409)
            self.steers.append(body['input'])
            return {'object': 'hermes.run.steer', 'run_id': run_id, 'accepted': True}
        if action == 'approval':
            self.runs[run_id].update(status='running')
            self.runs[run_id].pop('pending_controls', None)
        return dict(self.runs[run_id])

    def complete(self, output='Resposta real do runtime'):
        for run in self.runs.values():
            if run['status'] not in ('completed', 'cancelled'):
                run.update(status='completed', output=output)

    def history(self, _profile, session, limit, offset=0):
        rows = self.histories[session]
        end = len(rows) - offset
        return rows[max(0, end - limit):max(0, end)]

    def activity(self, profile, run_id, after=-1):
        self.activity_cursors.append(after)
        events = [event for event in self.events.get(run_id, [])
                  if event.get('event') == 'replay.truncated' or event.get('seq', -1) > after]
        page = ActivityBatch(events[:self.activity_limit] if self.activity_limit else events)
        page.complete = len(page) == len(events)
        return page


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

    def test_agent_setup_contract_restricts_purpose_and_idempotency(self):
        body, created = self.create(purpose='agent_setup')
        cid = created['conversation_id']
        self.assertEqual(self.detail(cid)['purpose'], 'agent_setup')
        self.assertIsNone(self.detail(cid)['agent_proposal'])
        self.assertEqual(self.request('office_create', body=body)['conversation_id'], cid)
        for purpose in (None, '', 'agent_create', {}, True):
            with self.subTest(purpose=purpose), self.assertRaises(BrokerError) as error:
                self.request('office_create', body=body | {'purpose': purpose, 'idempotency_key': str(uuid4())})
            self.assertEqual(error.exception.code, 'invalid_change')
        for kind, profiles in (('task', ['default']), ('meeting', ['default', 'comercial']), ('chat', ['comercial'])):
            with self.subTest(kind=kind, profiles=profiles), self.assertRaises(BrokerError):
                self.create(kind=kind, profiles=profiles, purpose='agent_setup')
        normal = {k: v for k, v in body.items() if k != 'purpose'}
        with self.assertRaises(BrokerError) as error:
            self.request('office_create', body=normal)
        self.assertEqual(error.exception.code, 'idempotency_conflict')
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_conversations').fetchone()[0], 1)

    def test_agent_setup_instructions_persist_after_restart_and_followup(self):
        _, created = self.create(purpose='agent_setup')
        cid = created['conversation_id']
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=self.native)
        self.office.tick()
        first = next(call for call in self.native.calls if call[1] == 'POST' and call[2] is None)
        self.assertIn(AGENT_SETUP_INSTRUCTIONS, first[4]['instructions'])
        self.native.complete('Qual é o objetivo do agente?')
        self.office.tick()
        self.request('office_message', conversation_id=cid,
                     body={'message': 'Preciso de apoio comercial.', 'idempotency_key': str(uuid4())})
        self.office.tick()
        submissions = [call for call in self.native.calls if call[1] == 'POST' and call[2] is None]
        self.assertEqual(len(submissions), 2)
        self.assertIn(AGENT_SETUP_INSTRUCTIONS, submissions[1][4]['instructions'])
        self.assertEqual(first[4]['session_id'], submissions[1][4]['session_id'])
        self.assertEqual(first[0], 'default')

    def test_agent_setup_exposes_only_valid_latest_completed_draft_without_writes(self):
        _, created = self.create(purpose='agent_setup')
        cid = created['conversation_id']
        draft = dict(name='Ana', role='Analista', department='Comercial', soul='Ajude com propostas.\nConfirme antes de enviar.')
        output = 'Preparei um rascunho para revisão.\n```agent-profile\n' + json.dumps(draft) + '\n```'
        self.office.tick()
        self.native.complete(output)
        self.office.tick()
        detail = self.detail(cid)
        self.assertEqual(detail['agent_proposal'], draft)
        self.assertEqual(detail['messages'][-1]['text'], 'Preparei um rascunho para revisão.')
        self.assertEqual(detail['runs'][0]['output'], 'Preparei um rascunho para revisão.')
        self.assertIn('```agent-profile', self.office.db.execute('SELECT output FROM office_runs').fetchone()[0])
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=self.native)
        self.assertEqual(self.detail(cid)['agent_proposal'], draft)
        self.request('office_message', conversation_id=cid,
                     body={'message': 'Reconsidere o objetivo.', 'idempotency_key': str(uuid4())})
        self.office.tick()
        self.native.complete('Qual resultado você espera?')
        self.office.tick()
        self.assertIsNone(self.detail(cid)['agent_proposal'])
        self.assertEqual(self.office.bindings[(ORG_A, AGENT_A)], frozenset(self.config['bindings'][0]['profiles']))
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_conversations').fetchone()[0], 1)
        self.assertEqual(self.request('office_list')['capabilities'], created['capabilities'])
        self.assertTrue(all(call[2] is not None or set(call[4]) == {'input', 'session_id', 'instructions'}
                            for call in self.native.calls if call[1] == 'POST'))

    def test_agent_setup_preserves_profile_limits_including_long_escaped_soul(self):
        _, created = self.create(purpose='agent_setup')
        draft = dict(name='A' * 120, role='R' * 180, department='D' * 120, soul='😀' * 12000)
        self.office.tick()
        self.native.complete('```agent-profile\n' + json.dumps(draft) + '\n```')
        self.office.tick()
        self.assertEqual(self.detail(created['conversation_id'])['agent_proposal'], draft)
        self.assertEqual(self.detail(created['conversation_id'])['runs'][0]['output'], '')

    def test_agent_setup_malformed_or_failed_output_is_visible_and_not_a_proposal(self):
        _, created = self.create(purpose='agent_setup')
        cid = created['conversation_id']
        output = 'Confira os limites:\n```agent-profile\n{"name":"Ana","provider":"injected"}\n```'
        self.office.tick()
        self.native.complete(output)
        self.office.tick()
        detail = self.detail(cid)
        self.assertIsNone(detail['agent_proposal'])
        self.assertEqual(detail['messages'][-1]['text'], output)
        self.assertEqual(detail['runs'][0]['output'], output)
        self.request('office_message', conversation_id=cid,
                     body={'message': 'Tente novamente.', 'idempotency_key': str(uuid4())})
        self.office.tick()
        valid = '```agent-profile\n' + json.dumps(dict(name='Ana', role='', department='', soul='')) + '\n```'
        for run in self.native.runs.values():
            if run['status'] == 'running':
                run.update(status='failed', output=valid)
        self.office.tick()
        self.assertIsNone(self.detail(cid)['agent_proposal'])
        self.assertEqual(self.detail(cid)['messages'][-1]['text'], valid)
        self.assertEqual(self.detail(cid)['runs'][0]['output'], valid)

    def test_agent_setup_ownership_and_existing_conversation_cannot_change_purpose(self):
        _, created = self.create(purpose='agent_setup')
        cid = created['conversation_id']
        self.office.bindings[(ORG_B, AGENT_B)] = frozenset({'default'})
        self.office.bindings[(ORG_A, AGENT_B)] = frozenset({'default'})
        for org, agent, actor in ((ORG_B, AGENT_B, USER_A), (ORG_A, AGENT_B, USER_A), (ORG_A, AGENT_A, USER_B)):
            for operation, kwargs in (('office_get', {}), ('office_message', {'body': {'message': 'Continue', 'idempotency_key': str(uuid4())}})):
                with self.subTest(operation=operation, context=(org, agent, actor)), self.assertRaises(BrokerError) as error:
                    self.office.request(operation, org, agent, actor_id=actor, conversation_id=cid, **kwargs)
                self.assertEqual(error.exception.code, 'not_found')
        _, normal = self.create()
        normal_id = normal['conversation_id']
        with self.assertRaises(BrokerError) as error:
            self.request('office_message', conversation_id=normal_id,
                         body={'message': 'Crie um agente', 'idempotency_key': str(uuid4()), 'purpose': 'agent_setup'})
        self.assertEqual(error.exception.code, 'invalid_change')
        self.assertIsNone(self.detail(normal_id)['purpose'])

    def test_normal_chat_never_parses_profile_protocol_or_receives_setup_instructions(self):
        _, created = self.create()
        self.office.tick()
        submission = self.native.calls[0]
        self.assertNotIn(AGENT_SETUP_INSTRUCTIONS, submission[4]['instructions'])
        output = '```agent-profile\n' + json.dumps(dict(name='Ana', role='', department='', soul='')) + '\n```'
        self.native.complete(output)
        self.office.tick()
        detail = self.detail(created['conversation_id'])
        self.assertEqual(detail['messages'][-1]['text'], output)
        self.assertEqual(detail['runs'][0]['output'], output)
        self.assertIsNone(detail['agent_proposal'])

    def test_agent_proposal_rejects_extra_duplicate_missing_invalid_or_oversized_fields(self):
        draft = dict(name='Ana', role='Analista', department='Comercial', soul='Apoio com limites.')
        valid = json.dumps(draft)
        candidates = [json.dumps(draft | {key: 'injected'}) for key in ('provider', 'integrations', 'appearance', 'id')]
        candidates += [json.dumps({key: value for key, value in draft.items() if key != 'role'}), '[]', 'null', '{bad',
                       valid[:-1] + ', "name": "Outro"}', json.dumps(draft | {'name': ''}), json.dumps(draft | {'name': ' \t'}),
                       json.dumps(draft | {'name': '\ud800'})]
        for key, maximum in (('name', 120), ('role', 180), ('department', 120), ('soul', 12000)):
            candidates += [json.dumps(draft | {key: value}) for value in (None, True, 1, {}, [], 'a' * (maximum + 1), 'a\x01')]
            if key != 'soul':
                candidates.append(json.dumps(draft | {key: 'a\nb'}))
        for raw in candidates:
            output = 'Revise:\n```agent-profile\n' + raw + '\n```'
            with self.subTest(raw=raw[:100]):
                self.assertEqual(agent_proposal(output), (output, None))
        block = '```agent-profile\n' + valid + '\n```'
        self.assertEqual(agent_proposal(block + '\n' + block), (block + '\n' + block, None))
        incomplete = block + '\n```agent-profile\n'
        self.assertEqual(agent_proposal(incomplete), (incomplete, None))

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

    def test_activity_is_allowlisted_incremental_deduplicated_and_gap_aware(self):
        self.create()
        self.office.tick()
        native_run = next(iter(self.native.runs))
        self.native.events[native_run] = [
            {'event': 'replay.truncated', 'oldest_retained_seq': 3},
            {'event': 'reasoning.available', 'seq': 3, 'text': 'private reasoning'},
            {'event': 'tool.started', 'seq': 4, 'tool': 'read_file', 'preview': '/private/path',
             'args': {'path': '/private/path'}, 'tool_call_id': 'call:1'},
            {'event': 'tool.completed', 'seq': 5, 'tool': 'read_file', 'preview': 'secret result',
             'result': 'secret result', 'tool_call_id': 'call:1'},
            {'event': 'subagent.start', 'seq': 6, 'goal': 'private goal', 'output_tail': 'private'},
            {'event': 'message.delta', 'seq': 7, 'delta': 'draft output'},
        ]
        self.office.tick()
        self.office.tick()
        run = self.request('office_list')['conversations'][0]['runs'][0]
        self.assertEqual([item['seq'] for item in run['activity']], [2, 4, 5, 6])
        self.assertEqual(run['activity_cursor'], 7)
        public = json.dumps(run['activity'])
        for private in ('private', 'secret', 'draft output', '/private/path', 'reasoning'):
            self.assertNotIn(private, public)
        self.assertEqual(len(run['activity']), len({item['seq'] for item in run['activity']}))

    def test_terminal_replay_drains_across_reload_without_reexecution(self):
        self.create()
        self.office.tick()
        native_run = next(iter(self.native.runs))
        self.native.activity_limit = 40
        self.native.events[native_run] = [
            {'event': 'message.delta', 'seq': seq, 'delta': 'private'} for seq in range(125)
        ] + [{'event': 'tool.completed', 'seq': 125, 'tool': 'read_file'}]
        self.native.complete()
        self.office.tick()
        self.assertEqual(self.request('office_list')['conversations'][0]['status'], 'completed')
        calls = len(self.native.calls)
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=self.native)
        for _ in range(3):
            self.office.tick()
        run = self.request('office_list')['conversations'][0]['runs'][0]
        self.assertEqual(run['activity_cursor'], 125)
        self.assertEqual([item['seq'] for item in run['activity']], [125])
        self.assertEqual(len(self.native.calls), calls)
        fetches = len(self.native.activity_cursors)
        self.office.tick()
        self.assertEqual(len(self.native.activity_cursors), fetches)

    def test_activity_outage_preserves_terminal_truth_and_retry_identity(self):
        self.create()
        self.office.tick()
        self.native.complete('Resposta canônica')
        with patch.object(self.native, 'activity', side_effect=BrokerError('native_run_unknown', 503)):
            self.office.tick()
        run = self.request('office_list')['conversations'][0]['runs'][0]
        self.assertEqual(run['status'], 'completed')
        self.assertEqual(run['output'], 'Resposta canônica')
        self.assertIsNone(run['error_code'])
        calls = len(self.native.calls)
        with patch.object(self.native, 'activity', side_effect=BrokerError('native_run_unknown', 503)) as fetch:
            self.office.tick()
            fetch.assert_not_called()
        self.office.db.execute('UPDATE office_run_activity_sync SET next_check=0')
        self.office.tick()
        self.assertEqual(len(self.native.calls), calls)
        self.assertEqual(self.office.db.execute('SELECT complete FROM office_run_activity_sync').fetchone()[0], 1)
        self.office.db.execute('UPDATE office_runs SET updated=?', (time.time() - 12 * 3600 - 1,))
        self.office.db.execute('UPDATE office_run_activity_sync SET complete=0,next_check=0')
        with patch.object(self.native, 'activity') as fetch:
            self.office.tick()
            fetch.assert_not_called()
        admissions = [call for call in self.native.calls if call[1] == 'POST' and call[2] is None]
        self.assertEqual(len(admissions), 1)

    def test_terminal_recovery_budget_stops_after_clean_replay(self):
        for _ in range(4):
            self.create()
        self.office.tick()
        self.office.db.execute("UPDATE office_runs SET status='completed'")
        original = self.native.activity
        with patch.object(self.native, 'activity', side_effect=original) as fetch:
            self.office.tick()
            self.assertEqual(fetch.call_count, 3)
            self.office.tick()
            self.assertEqual(fetch.call_count, 4)
            self.office.tick()
            self.assertEqual(fetch.call_count, 4)

    def test_completed_admission_already_has_native_id_for_activity(self):
        self.create()
        original = self.native.request
        def admission(*args, **kwargs):
            answer = original(*args, **kwargs)
            if kwargs.get('body') is not None:
                native_run = answer['run_id']
                self.native.runs[native_run].update(status='completed', output='Done')
                self.native.events[native_run] = [{'event': 'tool.completed', 'seq': 0}]
                answer['status'] = 'completed'
            return answer
        with patch.object(self.native, 'request', side_effect=admission):
            self.office.tick()
        run = self.request('office_list')['conversations'][0]['runs'][0]
        self.assertEqual(run['status'], 'completed')
        self.assertEqual(run['activity_cursor'], 0)

    def test_activity_rejects_oversized_sequences_and_hides_raw_identifiers(self):
        for seq in (-1, True, 2 ** 63):
            self.assertIsNone(public_activity({'event': 'tool.started', 'seq': seq}))
        item = public_activity({'event': 'tool.started', 'seq': 1,
                                'tool_call_id': 'private.prompt.secret'})
        self.assertNotIn('private', json.dumps(item))
        self.assertRegex(item['tool_call_id'], r'^call_[a-f0-9]{24}$')
        self.create()
        self.office.tick()
        native_run = next(iter(self.native.runs))
        self.native.events[native_run] = [{'event': 'tool.started', 'seq': 2 ** 63},
                                         {'event': 'tool.completed', 'seq': 1}]
        self.office.tick()
        self.assertEqual(self.request('office_list')['conversations'][0]['runs'][0]['activity_cursor'], 1)

    def test_public_activity_rejects_unknown_shapes_and_raw_content(self):
        self.assertIsNone(public_activity({'event': 'tool.started', 'seq': '1', 'tool': 'terminal'}))
        self.assertIsNone(public_activity({'event': 'message.delta', 'seq': 1, 'delta': 'draft'}))
        item = public_activity({'event': 'tool.started', 'seq': 1, 'tool': 'unknown_tool',
                                'preview': 'raw arguments', 'tool_call_id': '../bad'})
        self.assertEqual(item, {'seq': 1, 'kind': 'tool_started', 'label': 'Executando uma etapa autorizada'})

    def test_subagent_completion_labels_status_without_private_text(self):
        expected = {'completed': 'Apoio especializado concluído',
                    'failed': 'Apoio especializado falhou', 'error': 'Apoio especializado falhou',
                    'cancelled': 'Apoio especializado interrompido',
                    'interrupted': 'Apoio especializado interrompido',
                    'unknown': 'Apoio especializado encerrado', None: 'Apoio especializado encerrado'}
        for seq, (status, label) in enumerate(expected.items()):
            event = {'event': 'subagent.complete', 'seq': seq, 'summary': 'private summary',
                     'goal': 'private goal', 'output_tail': 'private tail'}
            if status is not None:
                event['status'] = status
            item = public_activity(event)
            self.assertEqual(item, {'seq': seq, 'kind': 'subagent_complete', 'label': label})
            self.assertNotIn('private', json.dumps(item))

    def test_filtered_prefix_larger_than_batch_advances_watermark_without_starvation(self):
        self.create()
        self.office.tick()
        native_run = next(iter(self.native.runs))
        self.native.activity_limit = 40
        self.native.events[native_run] = [
            {'event': 'message.delta', 'seq': seq, 'delta': 'private raw ' + str(seq)} for seq in range(45)
        ] + [{'event': 'tool.started', 'seq': 45, 'tool': 'read_file', 'preview': '/private/path'}]
        self.office.tick()
        self.assertEqual(self.native.activity_cursors[-1], -1)
        self.office.tick()
        self.assertEqual(self.native.activity_cursors[-1], 39)
        run = self.request('office_list')['conversations'][0]['runs'][0]
        self.assertEqual(run['activity_cursor'], 45)
        self.assertEqual(run['activity'], [{'seq': 45, 'kind': 'tool_started', 'label': 'Lendo um arquivo autorizado'}])
        self.assertNotIn('private raw', json.dumps(run))

    def test_activity_network_wait_does_not_hold_office_database_lock(self):
        self.create()
        self.office.tick()
        run = self.office.db.execute('SELECT * FROM office_runs').fetchone()
        entered, release = threading.Event(), threading.Event()
        def blocked_activity(*_args):
            entered.set()
            release.wait(2)
            return []
        with patch.object(self.native, 'activity', side_effect=blocked_activity):
            worker = threading.Thread(target=self.office._sync_activity, args=(run,))
            worker.start()
            self.assertTrue(entered.wait(1))
            started = time.monotonic()
            self.assertEqual(len(self.request('office_list')['conversations']), 1)
            self.assertLess(time.monotonic() - started, .2)
            release.set()
            worker.join(2)
            self.assertFalse(worker.is_alive())

    def test_native_activity_real_sse_framing_authorization_limits_disconnect_and_deadline(self):
        received = []
        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = 'HTTP/1.1'
            def log_message(self, *_args):
                pass
            def do_GET(self):
                self.close_connection = True
                received.append((self.path, self.headers.get('Authorization'), self.headers.get('Accept')))
                if self.path.endswith('last_seq=11'):
                    try:
                        for byte in b'HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\n\r\n':
                            self.wfile.write(bytes([byte])); self.wfile.flush(); time.sleep(.03)
                    except (BrokenPipeError, ConnectionResetError):
                        pass
                    return
                self.send_response(200)
                self.send_header('Content-Type', 'text/event-stream; charset=utf-8')
                self.send_header('Connection', 'close')
                self.end_headers()
                try:
                    if self.path.endswith('last_seq=7'):
                        frames = [': open\n\n', 'id: 8\ndata: {"event":"future.event","seq":8,"private":"hidden"}\n\n',
                                  'id: 9\ndata: {"event":"tool.started","seq":9,"tool":"read_file"}\n\n',
                                  'data: {"event":"incomplete"}']
                        for frame in frames:
                            self.wfile.write(frame.encode())
                        self.wfile.flush()
                    elif self.path.endswith('last_seq=8'):
                        for seq in range(50):
                            self.wfile.write(('data: '+json.dumps({'event': 'message.delta', 'seq': seq})+'\n\n').encode())
                        self.wfile.flush()
                    elif self.path.endswith('last_seq=10') or self.path.endswith('last_seq=13'):
                        self.wfile.write(b'data: {"event":"tool.started","seq":14}\n\n')
                        self.wfile.flush()
                        if self.path.endswith('last_seq=10'):
                            time.sleep(.2)
                    elif self.path.endswith('last_seq=15'):
                        self.wfile.write(b'data: {"event":"tool.started","seq":16}\n\ndata: ' + b'x' * (MAX_ACTIVITY_RESPONSE + 1))
                        self.wfile.flush()
                    elif self.path.endswith('last_seq=12'):
                        self.wfile.write(b'data: ' + b'x' * (MAX_ACTIVITY_RESPONSE + 1))
                        self.wfile.flush()
                    else:
                        for byte in b'data: {"event":"tool.started","seq":10}\n\n':
                            self.wfile.write(bytes([byte])); self.wfile.flush(); time.sleep(.03)
                except (BrokenPipeError, ConnectionResetError):
                    pass
        server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        try:
            api = NativeOfficeAPI({'default': 'private-key-1234567890'}, server.server_port)
            with self.assertRaises(BrokerError):
                api.activity('foreign', 'run_' + 'a' * 32)
            with self.assertRaises(BrokerError):
                api.activity('default', '../bad')
            events = api.activity('default', 'run_' + 'a' * 32, 7)
            self.assertEqual([event['event'] for event in events], ['future.event', 'tool.started'])
            self.assertEqual(public_activity(events[1])['label'], 'Lendo um arquivo autorizado')
            self.assertIsNone(public_activity(events[0]))
            with patch('backend.office_actions.MAX_ACTIVITY_EVENTS', 40):
                limited = api.activity('default', 'run_' + 'a' * 32, 8)
            self.assertEqual(len(limited), 40)
            started = time.monotonic()
            self.assertEqual(api.activity('default', 'run_' + 'a' * 32, 9), [])
            self.assertLess(time.monotonic() - started, .7)
            started = time.monotonic()
            idle = api.activity('default', 'run_' + 'a' * 32, 10)
            self.assertEqual([e['seq'] for e in idle], [14])
            self.assertFalse(idle.complete)
            self.assertLess(time.monotonic() - started, .2)
            started = time.monotonic()
            with self.assertRaises(BrokerError):
                api.activity('default', 'run_' + 'a' * 32, 11)
            self.assertLess(time.monotonic() - started, .7)
            with self.assertRaises(BrokerError):
                api.activity('default', 'run_' + 'a' * 32, 12)
            kept = api.activity('default', 'run_' + 'a' * 32, 15)
            self.assertEqual(([e['seq'] for e in kept], kept.complete), ([16], False))
            self.assertTrue(api.activity('default', 'run_' + 'a' * 32, 13).complete)
            self.assertEqual(received[0], ('/p/default/v1/runs/run_' + 'a' * 32 + '/events?last_seq=7',
                                           'Bearer private-key-1234567890', 'text/event-stream'))
            self.assertEqual(len(received), 8)
        finally:
            server.shutdown()
            server.server_close()
            worker.join(2)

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

    def test_session_lookup_is_only_an_exact_profile_scoped_get(self):
        api = NativeOfficeAPI({'ana': 'a' * 20, 'default': 'b' * 20})
        with patch('backend.office_actions.http.client.HTTPConnection') as connection:
            response = connection.return_value.getresponse.return_value
            response.status = 200
            response.read.return_value = b'{"object":"hermes.session","session":{"id":"child"}}'
            for profile, sid in [('bia', 'child'), ('ana', '../default'), ('ana', 'x/messages'),
                                 ('ana', 'x?y'), ('ana', 'x%2f'), ('ana', 'x'*257), ('ana', None)]:
                with self.assertRaises(BrokerError):
                    api.session(profile, sid)
            connection.assert_not_called()
            api.session('ana', 'child')
            call = connection.return_value.request.call_args
            self.assertEqual(call.args, ('GET', '/p/ana/api/sessions/child'))
            self.assertEqual(call.kwargs['headers']['Authorization'], 'Bearer ' + 'a'*20)
            self.assertIsNone(call.kwargs['body'])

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
        self.assertEqual(first['total_counts'], {'chat': 25, 'meeting': 0, 'archived': 0})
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

    def test_purpose_migration_preserves_legacy_records_and_named_inserts(self):
        # Simulate a database created before guided setup, including the original schema.
        self.office.db.close()
        legacy = sqlite3.connect(self.path)
        for column in ('purpose', 'archived', 'deleted'):
            legacy.execute(f'ALTER TABLE office_conversations DROP COLUMN {column}')
        identifier = str(uuid4())
        legacy.execute('INSERT INTO office_conversations VALUES(?,?,?,?,?,?,?,?,?,?)',
                       (identifier, ORG_A, AGENT_A, USER_A, 'task', 'Legacy record', '["default"]', 'completed', 1, 1))
        legacy.commit()
        legacy.close()
        self.office = OfficeActions(self.config, self.path, native=self.native)
        self.assertEqual(self.detail(identifier)['kind'], 'chat')
        self.assertIsNone(self.detail(identifier)['purpose'])
        self.assertIsNone(self.detail(identifier)['agent_proposal'])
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

    def test_assistant_purposes_use_existing_operator_and_actor_gates(self):
        path = f'/api/agents/{AGENT_A}/office/conversations?organization_id={ORG_A}'
        headers = self.headers() | {'Origin': 'http://127.0.0.1:4187'}
        for purpose in ('agent_setup', 'panel_assistant'):
            with self.subTest(purpose=purpose):
                self.action_calls.clear()
                body = dict(kind='chat', profile_ids=['default'], purpose=purpose, message='Ajude no painel', idempotency_key=str(uuid4()))
                self.assertEqual(self.client.post(path, headers=headers, json=body).status_code, 403)
                self.assertEqual(self.action_calls, [])
                with patch.object(self.gateway, 'require_operator') as operator:
                    self.assertEqual(self.client.post(path, headers=headers, json=body).status_code, 200)
                    operator.assert_called_once()
                self.assertEqual(self.action_calls[0][0], ('office_create', ORG_A, AGENT_A))
                self.assertEqual(self.action_calls[0][1], {'actor_id': USER_A, 'body': body,
                    'chat_work_context': {'role': 'viewer', 'members': [], 'members_complete': True}})


if __name__ == '__main__':
    unittest.main()
