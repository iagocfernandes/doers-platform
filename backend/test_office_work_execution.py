"""Execution approvals survive restarts and claim races without a second native run."""
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from backend.office_actions import OfficeActions
from backend.operations import BrokerError
from backend.test_office_actions import FakeNative
from backend.test_platform import ORG_A, ORG_B, AGENT_A, AGENT_B, USER_A, USER_B


class OfficeWorkExecutionTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.temp.name) / 'office.sqlite')
        self.config = {'bindings': [{'organization_id': ORG_A, 'agent_id': AGENT_A,
                                     'profiles': ['default', 'product-engineer', 'comercial']},
                                    {'organization_id': ORG_B, 'agent_id': AGENT_B, 'profiles': ['default']}]}
        self.native = FakeNative()
        self.office = OfficeActions(self.config, self.path, native=self.native)
        self.context = (ORG_A, AGENT_A, USER_A)

    def tearDown(self):
        self.office.db.close()
        self.temp.cleanup()

    def request(self, operation, **kwargs):
        return self.office.request('office_work_' + operation, ORG_A, AGENT_A, actor_id=USER_A, **kwargs)

    def create(self, **extra):
        body = {'title': 'Preparar proposta', 'description': 'Analisar os dados e produzir um rascunho.',
                'assignee_profile_id': 'product-engineer', 'idempotency_key': str(uuid4())}
        return self.request('create', body=body | extra)['item']

    def item(self, identifier):
        return self.request('get', work_id=identifier)['item']

    def execute(self, item, action='run_now', **extra):
        body = {'action': action, 'expected_revision': item['revision'], 'idempotency_key': str(uuid4())} | extra
        return body, self.request('execute', work_id=item['id'], body=body)['item']

    def assert_error(self, code, func, *args, **kwargs):
        with self.assertRaises(BrokerError) as error:
            func(*args, **kwargs)
        self.assertEqual(error.exception.code, code)

    def restart(self):
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=self.native)

    def test_runs_without_browser_exact_profile_and_separate_execution_evidence(self):
        task = self.create()
        body, approved = self.execute(task)
        self.assertEqual(approved['execution']['state'], 'pending')
        self.assertEqual(self.native.calls, [])
        self.restart()
        self.office.tick()
        current = self.item(task['id'])
        self.assertEqual(current['status'], 'in_progress')
        self.assertEqual(current['execution']['profile_id'], 'product-engineer')
        submissions = [call for call in self.native.calls if call[1] == 'POST' and call[2] is None]
        self.assertEqual(len(submissions), 1)
        self.assertEqual(submissions[0][0], 'product-engineer')
        self.assertIn(task['description'], submissions[0][4]['input'])
        self.native.complete('Proposta com dados reais para revisão.')
        self.office.tick()
        result = self.item(task['id'])
        self.assertEqual(result['status'], 'waiting')
        self.assertEqual(result['outcome'], 'Proposta com dados reais para revisão.')
        self.assertEqual(result['execution']['state'], 'completed')
        self.assertEqual(result['execution']['evidence']['kind'], 'completed_execution')
        self.assertIsNone(result['conversation_id'])
        self.assertIsNone(result['result_id'])
        replay = self.request('execute', work_id=task['id'], body=body)['item']
        self.assertEqual(replay['execution']['execution_id'], approved['execution']['execution_id'])
        self.office.tick()
        self.assertEqual(len(self.native.runs), 1)
        self.assert_error('work_execution_terminal', self.execute, result, 'cancel')

    def test_scheduling_utc_timezone_reschedule_invalidates_previous_and_replay(self):
        task = self.create()
        moment = time.time() + 600
        when = datetime.fromtimestamp(moment, timezone.utc).isoformat()
        original, scheduled = self.execute(task, 'schedule', execute_at=when, timezone='America/Sao_Paulo')
        self.office.tick()
        self.assertEqual(self.native.calls, [])
        replacement, changed = self.execute(scheduled, 'run_now')
        states = [row[0] for row in self.office.db.execute('SELECT state FROM office_work_executions ORDER BY schedule_revision')]
        self.assertEqual(states, ['superseded', 'pending'])
        self.office.tick()
        self.assertEqual(len(self.native.runs), 1)
        current = self.item(task['id'])
        self.assertEqual(current['execution']['execution_id'], changed['execution']['execution_id'])
        with patch('backend.office_work_execution.time.time', return_value=moment + 60):
            self.request('execute', work_id=task['id'], body=original)
        self.assert_error('work_revision_conflict', self.execute, task)
        self.assert_error('idempotency_conflict', self.request, 'execute', work_id=task['id'], body=replacement | {'action': 'cancel'})

    def test_unbound_profiles_and_other_organizations_cannot_schedule_or_read(self):
        task = self.create(assignee_profile_id=None)
        self.assert_error('work_execution_profile_required', self.execute, task)
        task = self.create()
        self.office.bindings[(ORG_A, AGENT_A)] = frozenset(['default'])
        self.assert_error('work_execution_profile_required', self.execute, task)
        body = {'action': 'run_now', 'expected_revision': task['revision'], 'idempotency_key': str(uuid4())}
        shared = self.office.request('office_work_get', ORG_A, AGENT_A, actor_id=USER_B, work_id=task['id'])['item']
        self.assertEqual(shared['creator_id'], USER_A)
        self.assert_error('work_execution_profile_required', self.office.request, 'office_work_execute', ORG_A, AGENT_A, actor_id=USER_B, work_id=task['id'], body=body)
        for org, agent, actor in [(ORG_B, AGENT_B, USER_A)]:
            self.assert_error('not_found', self.office.request, 'office_work_execute', org, agent, actor_id=actor,
                              work_id=task['id'], body=body)
            self.assert_error('not_found', self.office.request, 'office_work_get', org, agent, actor_id=actor, work_id=task['id'])
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_runs').fetchone()[0], 0)

    def test_bad_schedule_values_and_revision_have_no_effect(self):
        task = self.create()
        for value in ['2026-01-01', '2026-01-01T10:00:00', 'not-a-date', 23]:
            self.assert_error('invalid_change', self.execute, task, 'schedule', execute_at=value, timezone='UTC')
        self.assert_error('invalid_change', self.execute, task, 'schedule', execute_at='2090-01-01T10:00:00+00:00', timezone='Invalid/Unknown')
        self.assert_error('invalid_change', self.execute, task, 'schedule', execute_at='2090-01-01T10:00:00+00:00')
        self.assert_error('invalid_change', self.execute, task, 'run_now', execute_at='2090-01-01T10:00:00+00:00')
        self.assert_error('invalid_change', self.execute, task, 'run_now', expected_revision=True)
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_work_executions').fetchone()[0], 0)

    def test_cancel_pending_never_submits_and_cancel_running_stops_real_run(self):
        task = self.create()
        _, pending = self.execute(task)
        body, cancelled = self.execute(pending, 'cancel')
        self.assertEqual(cancelled['execution']['state'], 'cancelled')
        self.office.tick()
        self.assertEqual(self.native.calls, [])
        self.request('execute', work_id=task['id'], body=body)
        _, next_task = self.execute(cancelled)
        self.office.tick()
        _, stopping = self.execute(self.item(task['id']), 'cancel')
        self.assertTrue(stopping['execution']['cancel_requested'])
        self.assertTrue(any(call[3] == 'stop' for call in self.native.calls))
        self.office.tick()
        self.assertEqual(self.item(task['id'])['execution']['state'], 'cancelled')
        self.assertEqual(len(self.native.runs), 1)
        self.assertTrue(all(row['status'] == 'cancelled' for row in self.native.runs.values()))

    def test_cancel_admitted_before_native_submission_uses_existing_stop_path(self):
        task = self.create()
        self.execute(task)
        self.office.work_execution.admit()
        _, cancelled = self.execute(self.item(task['id']), 'cancel')
        self.assertEqual(cancelled['execution']['state'], 'cancelled')
        self.office.tick()
        self.assertEqual(self.native.calls, [])

    def test_busy_profile_and_offline_runtime_remain_visible_and_recover(self):
        first, second = self.create(), self.create()
        self.execute(first)
        self.execute(second)
        with patch.object(self.native, 'request', side_effect=BrokerError('native_office_unavailable')):
            self.office.tick()
        a, b = self.item(first['id']), self.item(second['id'])
        self.assertEqual(a['execution']['state'], 'queued')
        self.assertEqual(a['execution']['error'], 'native_office_unavailable')
        self.assertEqual(b['execution']['state'], 'pending')
        self.assertEqual(b['execution']['error'], 'office_busy')
        self.office.tick()
        self.native.complete('Primeiro resultado')
        self.office.tick()
        self.office.tick()
        self.assertEqual(len(self.native.runs), 2)
        self.assertEqual(self.item(second['id'])['status'], 'in_progress')

    def test_atomic_admission_rolls_back_partial_office_enqueue(self):
        task = self.create()
        self.execute(task)
        enqueue = self.office._enqueue
        def fail(*args, **kwargs):
            enqueue(*args, **kwargs)
            raise RuntimeError('fixture interrupted before ledger reservation')
        with patch.object(self.office, '_enqueue', side_effect=fail):
            with self.assertRaises(RuntimeError):
                self.office.work_execution.admit()
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_runs').fetchone()[0], 0)
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_conversations').fetchone()[0], 0)
        self.assertEqual(self.item(task['id'])['execution']['state'], 'pending')
        self.restart()
        self.office.tick()
        self.assertEqual(len(self.native.runs), 1)

    def test_active_meeting_reserves_steve_before_its_consolidation_exists(self):
        self.office.request('office_create', ORG_A, AGENT_A, actor_id=USER_A,
                            body={'kind': 'meeting', 'profile_ids': ['comercial', 'product-engineer'],
                                  'message': 'Discutir proposta.', 'idempotency_key': str(uuid4())})
        task = self.create(assignee_profile_id='default')
        self.execute(task)
        self.office.work_execution.admit()
        current = self.item(task['id'])
        self.assertEqual(current['execution']['state'], 'pending')
        self.assertEqual(current['execution']['error'], 'office_busy')
        self.assertEqual(self.office.db.execute("SELECT count(*) FROM office_runs WHERE profile='default'").fetchone()[0], 0)

    def test_due_admission_refreshes_binding_and_defers_when_authority_unavailable(self):
        task = self.create()
        self.execute(task)
        class Controls:
            def request(self, *args):
                raise BrokerError('unavailable')
        self.office.profile_controls = Controls()
        self.office.tick()
        self.assertEqual(self.item(task['id'])['execution']['error'], 'profile_verification_unavailable')
        self.assertEqual(self.native.runs, {})
        with patch.object(self.office.profile_controls, 'request', return_value={'profiles': ['default'], 'api_keys': {'default': 'x' * 16}}):
            self.office.tick()
        self.assertEqual(self.item(task['id'])['execution']['error'], 'profile_unavailable')
        self.assertEqual(self.native.runs, {})

    def test_expired_uncertain_native_submission_is_never_replayed_by_cancel(self):
        task = self.create()
        self.execute(task)
        self.native.lose_acceptance = True
        self.office.tick()
        self.office.db.execute('UPDATE office_runs SET created=?', (time.time() - 13 * 3600,))
        submissions = len(self.native.calls)
        self.execute(self.item(task['id']), 'cancel')
        self.office.tick()
        self.assertEqual(len(self.native.calls), submissions)
        self.assertEqual(self.item(task['id'])['execution']['error'], 'recovery_expired')
        self.assertEqual(len(self.native.runs), 1)

    def test_competing_bridge_claims_reserve_single_office_run(self):
        task = self.create()
        self.execute(task)
        second = OfficeActions(self.config, self.path, native=self.native)
        barrier, errors = threading.Barrier(2), []
        def claim(office):
            try:
                barrier.wait()
                office.work_execution.admit()
            except Exception as exc:
                errors.append(exc)
        threads = [threading.Thread(target=claim, args=(office,)) for office in [self.office, second]]
        try:
            for thread in threads:
                thread.start()
            for thread in threads:
                thread.join(5)
                self.assertFalse(thread.is_alive())
            self.assertEqual(errors, [])
            self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_runs').fetchone()[0], 1)
            self.office.tick()
            second.tick()
            self.assertEqual(len(self.native.runs), 1)
        finally:
            second.db.close()

    def test_lost_native_acceptance_reuses_same_key_across_restart_and_cancel(self):
        task = self.create()
        self.execute(task)
        self.native.lose_acceptance = True
        self.office.tick()
        old_key = next(call[5] for call in self.native.calls if call[1] == 'POST')
        self.assertEqual(len(self.native.runs), 1)
        self.restart()
        _, cancelling = self.execute(self.item(task['id']), 'cancel')
        self.office.tick()
        self.assertEqual(self.item(task['id'])['execution']['state'], 'cancelled')
        keys = [call[5] for call in self.native.calls if call[1] == 'POST' and call[2] is None]
        self.assertGreaterEqual(len(keys), 2)
        self.assertEqual(set(keys), {old_key})
        self.assertEqual(len(self.native.runs), 1)

    def test_native_failure_and_empty_completion_never_claim_success(self):
        for output, native_status, expected_error in [('', 'completed', 'work_execution_output_missing'), ('', 'failed', None)]:
            task = self.create()
            self.execute(task)
            self.office.tick()
            for native in self.native.runs.values():
                if native['status'] == 'running':
                    native.update(status=native_status, output=output)
            self.office.tick()
            current = self.item(task['id'])
            self.assertEqual(current['status'], 'waiting')
            self.assertEqual(current['execution']['state'], 'failed')
            self.assertEqual(current['execution']['error'], expected_error)
            self.assertIsNone(current['execution']['evidence']['kind'])

    def test_approved_delivery_is_immutable_while_active(self):
        task = self.create(expected_delivery='Uma proposta editável com fontes.')
        _, scheduled = self.execute(task)
        self.assertEqual(scheduled['execution']['approved']['expected_delivery'], task['expected_delivery'])
        for field, value in [('title', 'Outro escopo'), ('description', 'Outra tarefa'),
                             ('assignee_profile_id', 'comercial'), ('expected_delivery', 'Outra entrega'),
                             ('status', 'completed'), ('outcome', 'Alegação sem execução')]:
            self.assert_error('work_execution_active', self.request, 'update', work_id=task['id'],
                              body={field: value, 'expected_revision': scheduled['revision'], 'idempotency_key': str(uuid4())})
        for value in (None, USER_B):
            self.assert_error('work_execution_active', self.request, 'update', work_id=task['id'],
                              body={'assignee_user_id': value, 'expected_revision': scheduled['revision'],
                                    'idempotency_key': str(uuid4())}, assignee_user_ids=[USER_B])
        self.office.tick()
        call = next(call for call in self.native.calls if call[1] == 'POST' and call[2] is None)
        self.assertIn('Uma proposta editável com fontes.', call[4]['input'])

    def test_meeting_origin_is_preserved_and_does_not_prove_task_execution(self):
        meeting = self.office.request('office_create', ORG_A, AGENT_A, actor_id=USER_A,
                                      body={'kind': 'meeting', 'profile_ids': ['comercial', 'product-engineer'],
                                            'message': 'Discutir proposta.', 'idempotency_key': str(uuid4())})
        self.office.tick()
        self.native.complete('Contribuição real')
        self.office.tick()
        self.office.tick()
        self.native.complete('Reunião consolidada, sugestão: preparar proposta.')
        self.office.tick()
        result = self.office.db.execute("SELECT id FROM office_runs WHERE conversation=? AND phase='consolidation'", (meeting['conversation_id'],)).fetchone()[0]
        task = self.create(conversation_id=meeting['conversation_id'], result_id=result)
        self.assertEqual(task['execution']['state'], 'unscheduled')
        _, approved = self.execute(task)
        self.assertIsNone(approved['execution']['evidence']['kind'])
        self.office.tick()
        self.native.complete('Entrega real da tarefa')
        self.office.tick()
        current = self.item(task['id'])
        self.assertEqual(current['result_id'], result)
        self.assertEqual(current['conversation_id'], meeting['conversation_id'])
        self.assertNotEqual(current['execution']['run_id'], result)
        self.assertEqual(current['execution']['evidence']['kind'], 'completed_execution')

    def test_lost_stop_response_is_durable_until_runtime_confirms(self):
        task = self.create()
        self.execute(task)
        self.office.tick()
        request = self.native.request
        def unavailable_stop(profile, method, run_id=None, action=None, body=None, **kwargs):
            if action == 'stop':
                raise BrokerError('native_office_unavailable')
            return request(profile, method, run_id, action, body, **kwargs)
        with patch.object(self.native, 'request', side_effect=unavailable_stop):
            self.execute(self.item(task['id']), 'cancel')
        self.restart()
        self.office.tick()
        self.assertEqual(self.item(task['id'])['execution']['state'], 'cancelled')
        self.assertIsNone(self.item(task['id'])['execution']['error'])
        self.assertEqual(len(self.native.runs), 1)


if __name__ == '__main__':
    unittest.main()
