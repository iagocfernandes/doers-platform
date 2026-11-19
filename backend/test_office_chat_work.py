import json
import sqlite3
import threading
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi import HTTPException

from backend.office_actions import OfficeActions
from backend.office_work_proposals import work_action
from backend.operations import BrokerError
from backend import test_office_work_proposals as proposal_fixtures
from backend import test_office_actions as action_fixtures

draft = proposal_fixtures.draft
from backend.test_platform import ORG_A, ORG_B, AGENT_A, USER_A, USER_B


def action(intent='create', prose='Registro solicitado.', **changes):
    values = draft(execute_at=None) | {'intent': intent, 'assignee_user_id': None} | changes
    return prose + '\n```work-action\n' + json.dumps(values) + '\n```'


class ChatWorkTests(unittest.TestCase):
    setUp = proposal_fixtures.OfficeManagedChatTests.setUp
    tearDown = proposal_fixtures.OfficeManagedChatTests.tearDown
    detail = proposal_fixtures.OfficeManagedChatTests.detail
    complete = proposal_fixtures.OfficeManagedChatTests.complete

    def request(self, operation, **options):
        return proposal_fixtures.OfficeManagedChatTests.request(self, operation, conversations_pilot=True, **options)

    def authority(self, role='owner'):
        return {'role': role, 'members': [{'id': USER_A, 'name': 'Iago'}, {'id': USER_B, 'name': 'Diego'}], 'members_complete': True}

    def create(self, authority=True, profile='comercial', **changes):
        self.body = dict(kind='chat', profile_ids=[profile], message='Cadastre a tarefa solicitada.', idempotency_key=str(uuid4())) | changes
        kwargs = {'body': self.body}
        if authority is not False:
            kwargs['chat_work_context'] = self.authority() if authority is True else authority
        return self.request('office_create', **kwargs)['conversation_id']

    def count(self, table):
        return self.office.db.execute('SELECT COUNT(*) FROM ' + table).fetchone()[0]

    def send(self, cid, message='Altere o título.'):
        self.request('office_message', conversation_id=cid, body={'message': message, 'idempotency_key': str(uuid4())},
                     chat_work_context=self.authority())

    def test_direct_work_does_not_register_or_repeat_and_instructions_enable_it(self):
        cid = self.create(message='Escreva o resumo agora.')
        self.complete('Resumo completo da análise solicitada.')
        self.assertEqual(self.detail(cid)['work_actions'], [])
        self.assertEqual(self.count('office_work_items'), 0)
        self.assertEqual(len(self.native.runs), 1)
        submission = next(call for call in self.native.calls if call[1] == 'POST')
        context = json.loads(submission[4]['instructions'].rsplit('\n', 1)[1])
        self.assertEqual(context['current_user_id'], USER_A)
        self.assertEqual(context['authorized_members'][1]['name'], 'Diego')
        self.assertTrue(context['can_manage_work'])

    def test_human_registers_immediately_persists_replay_and_get_is_read_only(self):
        cid = self.create()
        self.complete(action(assignee_profile_id=None, assignee_user_id=USER_B))
        card = self.detail(cid)['work_actions'][0]
        self.assertEqual((card['state'], card['item']['assignee_user_id'], card['item']['creator_id']), ('created', USER_B, USER_A))
        self.assertEqual(card['item']['conversation_id'], cid)
        self.assertEqual(self.count('office_work_executions'), 0)
        trace = []
        self.office.db.set_trace_callback(trace.append)
        self.detail(cid)
        self.request('office_list')
        self.office.db.set_trace_callback(None)
        self.assertFalse([sql for sql in trace if sql.split()[0].upper() in ('UPDATE', 'INSERT', 'DELETE', 'REPLACE')])
        self.assertEqual(self.request('office_create', body=self.body, chat_work_context=self.authority())['conversation_id'], cid)
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=self.native)
        self.office.tick()
        self.assertEqual(self.detail(cid)['work_actions'][0], card)
        self.assertEqual(self.count('office_work_items'), 1)
        self.assertEqual(len(self.native.runs), 1)

    def test_same_profile_records_actual_source_without_second_execution(self):
        cid = self.create()
        self.complete(action('run_now', prose='Relatório: receita 120, despesas 80, saldo 40.'))
        card = self.detail(cid)['work_actions'][0]
        self.assertEqual((card['state'], card['item']['status']), ('completed', 'waiting'))
        self.assertEqual(card['item']['result_id'], card['result_id'])
        self.assertEqual(card['item']['outcome'], 'Relatório: receita 120, despesas 80, saldo 40.')
        self.assertNotIn('```work-action', card['item']['outcome'])
        self.assertEqual(self.count('office_work_executions'), 0)
        deliveries = self.request('office_work_deliveries_list', work_id=card['work_id'])['deliveries']
        self.assertEqual(len(deliveries), 1)
        self.assertEqual(deliveries[0]['text'], card['item']['outcome'])
        self.assertEqual(deliveries[0]['source_kind'], 'chat_execution')
        for _ in range(3):
            self.office.tick()
        self.assertEqual(len(self.native.runs), 1)
        self.assertNotIn('```work-action', self.detail(cid)['messages'][-1]['text'])

    def test_same_profile_empty_delivery_fails_without_partial_task(self):
        cid = self.create()
        self.complete(action('run_now', prose=''))
        card = self.detail(cid)['work_actions'][0]
        self.assertEqual((card['state'], card['error']), ('failed', 'work_execution_output_missing'))
        self.assertEqual(self.count('office_work_items'), 0)

    def test_future_schedule_has_durable_execution_and_due_alone_does_not_schedule(self):
        cid = self.create()
        self.complete(action('schedule', execute_at='2099-11-16T09:30:00-03:00'))
        card = self.detail(cid)['work_actions'][0]
        self.assertEqual(card['state'], 'scheduled')
        self.assertEqual(card['item']['execution']['profile_id'], 'comercial')
        self.assertEqual(card['item']['execution']['execute_at'], '2099-11-16T12:30:00+00:00')
        self.office.tick()
        self.assertEqual(len(self.native.runs), 1)
        self.send(cid)
        self.complete(action(due_at='2099-11-16T09:30:00-03:00'))
        self.assertEqual(self.detail(cid)['work_actions'][-1]['item']['execution']['state'], 'unscheduled')
        self.assertEqual(self.count('office_work_executions'), 1)

    def test_other_profile_enqueues_once_and_reports_failure(self):
        cid = self.create()
        self.complete(action('run_now', assignee_profile_id='default'))
        self.office.tick()
        self.assertEqual(len(self.native.runs), 2)
        delegated = self.office.db.execute('SELECT * FROM office_work_executions').fetchone()
        self.assertEqual(delegated['profile'], 'default')
        native_id = self.office.db.execute('SELECT native_run FROM office_runs WHERE id=?', (delegated['run_id'],)).fetchone()[0]
        self.native.runs[native_id].update(status='failed', output='')
        self.office.tick()
        self.office.tick()
        self.assertEqual(self.detail(cid)['work_actions'][0]['state'], 'failed')
        self.assertEqual(len(self.native.runs), 2)
        self.assertEqual(self.count('office_work_executions'), 1)

    def assert_delegation_delivery(self, cid):
        self.complete(action('run_now', assignee_profile_id='default'))
        card = self.detail(cid)['work_actions'][0]
        self.assertEqual(card['delegated_by_profile_id'], 'comercial')
        self.assertEqual(card['requested_by_name'], 'Iago')
        self.assertEqual(card['item']['assignee_profile_id'], 'default')
        self.assertIn(card['state'], ('pending', 'queued', 'running'))
        self.assertIsNone(card['delivery'])

        self.complete('Steve verificou o estoque. Há 24 sacas.')
        self.office.tick()
        card = self.detail(cid)['work_actions'][0]
        self.assertEqual(card['state'], 'completed')
        self.assertEqual(card['item']['status'], 'waiting')
        self.assertEqual(card['delivery']['profile_id'], 'default')
        self.assertEqual(card['delivery']['text'], 'Steve verificou o estoque. Há 24 sacas.')
        self.assertEqual(card['delivery']['attachment_count'], 0)
        self.assertEqual(self.count('office_work_executions'), 1)
        self.assertEqual(len(self.native.runs), 2)
        self.assertNotIn('Steve verificou o estoque', '\n'.join(message['text'] for message in self.detail(cid)['messages']))

        # A shared task note isn't the source evidence of the named agent's delivery.
        self.request('office_work_update', work_id=card['work_id'], body={
            'outcome': 'Observação manual posterior.',
            'expected_revision': card['item']['revision'], 'idempotency_key': str(uuid4()),
        })
        self.assertEqual(self.detail(cid)['work_actions'][0]['delivery'], card['delivery'])

    def test_individual_conversation_keeps_confirmed_delegation_and_exact_delivery(self):
        self.assert_delegation_delivery(self.create(message='Delegue a verificação de estoque ao Steve.'))

    def test_group_keeps_same_delegation_and_exact_delivery_from_selected_profile(self):
        cid = self.create(kind='group', title='Operação', profile_ids=['default', 'comercial'], message='')
        self.assertEqual(len(self.native.runs), 0)
        self.request('office_message', conversation_id=cid, body={
            'message': 'Comercial, delegue a verificação de estoque ao Steve.',
            'target_profile_id': 'comercial', 'idempotency_key': str(uuid4()),
        }, chat_work_context=self.authority())
        self.assert_delegation_delivery(cid)

    def test_missing_authority_reader_and_outside_member_fail_closed(self):
        for authority, changes, code in [(False, {}, 'operator_required'),
                (self.authority('viewer'), {}, 'operator_required'),
                (True, {'assignee_profile_id': None, 'assignee_user_id': str(uuid4())}, 'invalid_change'),
                (True, {'assignee_profile_id': 'outside'}, 'invalid_change'),
                ({'role': 'owner', 'members': [], 'members_complete': False},
                 {'assignee_profile_id': None, 'assignee_user_id': USER_B}, 'invalid_change')]:
            cid = self.create(authority)
            self.complete(action(**changes))
            card = self.detail(cid)['work_actions'][0]
            self.assertEqual((card['state'], card['error']), ('failed', code))
        self.assertEqual(self.count('office_work_items'), 0)

    def test_past_schedule_rolls_back_record_and_persists_error(self):
        cid = self.create()
        self.complete(action('schedule', execute_at='2001-06-01T10:00:00-03:00'))
        card = self.detail(cid)['work_actions'][0]
        self.assertEqual((card['state'], card['work_id'], card['error']), ('failed', None, 'invalid_change'))
        for table in ('office_work_items', 'office_work_executions', 'office_work_requests', 'office_work_audit'):
            self.assertEqual(self.count(table), 0)
        self.office.tick()
        self.assertEqual(self.count('office_chat_work_actions'), 1)

    def test_transaction_failure_then_restart_recovers_once(self):
        cid = self.create()
        self.office.tick()
        self.native.complete(action())
        original = self.office.chat_work.finish
        def fail_after_effect(*args):
            original(*args)
            raise sqlite3.OperationalError('fixture crash before terminal commit')
        with patch.object(self.office.chat_work, 'finish', side_effect=fail_after_effect):
            with self.assertRaises(sqlite3.OperationalError):
                self.office.tick()
        self.assertEqual(self.count('office_work_items'), 0)
        self.assertEqual(self.count('office_chat_work_actions'), 0)
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=self.native)
        self.office.tick()
        self.office.tick()
        self.assertEqual(self.detail(cid)['work_actions'][0]['state'], 'created')
        self.assertEqual(self.count('office_work_items'), 1)
        self.assertEqual(self.count('office_work_audit'), 1)
        self.assertEqual(len(self.native.runs), 1)

    def test_chat_patch_preserves_other_fields_and_checks_turn_revision(self):
        cid = self.create()
        self.complete(action(description='Texto completo preservado.', expected_delivery='Entrega original.'))
        item = self.detail(cid)['work_actions'][0]['item']
        self.send(cid)
        self.office.tick()
        payload = {'intent': 'update', 'work_id': item['id'], 'expected_revision': item['revision'], 'changes': {'title': 'Título corrigido'}}
        self.native.complete('Alteração solicitada.\n```work-action\n' + json.dumps(payload) + '\n```')
        self.office.tick()
        updated = self.detail(cid)['work_actions'][-1]
        self.assertEqual(updated['state'], 'updated')
        self.assertEqual(updated['item']['title'], 'Título corrigido')
        self.assertEqual(updated['item']['description'], 'Texto completo preservado.')
        self.assertEqual(updated['item']['expected_delivery'], 'Entrega original.')
        self.assertEqual(self.count('office_work_items'), 1)
        self.send(cid)
        self.complete('```work-action\n' + json.dumps(payload) + '\n```')
        self.assertEqual(self.detail(cid)['work_actions'][-1]['error'], 'work_revision_conflict')

    def test_source_private_and_cross_binding_isolation(self):
        cid = self.create()
        self.complete(action())
        for org, actor in ((ORG_A, USER_B), (ORG_B, USER_A)):
            with self.assertRaises(BrokerError):
                self.office.request('office_get', org, AGENT_A, actor_id=actor, conversation_id=cid)
        other = self.office.request('office_work_list', ORG_A, AGENT_A, actor_id=USER_B)['work_items'][0]
        self.assertIsNone(other['conversation_id'])
        self.assertIsNone(other['result_id'])

    def test_malformed_human_execution_duplicate_json_and_ambiguous_time_rejected(self):
        for output in (action('schedule'), action('create', execute_at='2099-01-01T10:00:00-03:00'),
                       action('run_now', assignee_profile_id=None, assignee_user_id=USER_B),
                       action().replace('"title":', '"title":"Duplicate", "title":', 1),
                       action('schedule', execute_at='2099-01-01T10:00:00'),
                       action('schedule', execute_at='2099-01-01T10:00:00+09:00'), action() + '\n' + action()):
            self.assertEqual(work_action(output), (output, None))
        cid = self.create()
        self.complete(action('schedule'))
        self.assertEqual(self.detail(cid)['work_actions'][0]['error'], 'invalid_work_action')
        self.assertEqual(self.count('office_work_items'), 0)

    def test_concurrent_completion_is_one_atomic_effect(self):
        cid = self.create()
        self.office.tick()
        run = self.office.db.execute('SELECT * FROM office_runs WHERE conversation=?', (cid,)).fetchone()
        second = OfficeActions(self.config, self.path, native=self.native)
        barrier, errors = threading.Barrier(2), []
        def finish(office):
            try:
                barrier.wait(timeout=5)
                with office.lock:
                    office._finish(run, 'completed', action())
            except Exception as exc:
                errors.append(exc)
        workers = [threading.Thread(target=finish, args=(office,)) for office in (self.office, second)]
        try:
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join(6)
                self.assertFalse(worker.is_alive())
            self.assertEqual(errors, [])
            self.assertEqual(self.count('office_work_items'), 1)
            self.assertEqual(self.count('office_work_audit'), 1)
            self.assertEqual(self.count('office_chat_work_actions'), 1)
        finally:
            second.db.close()

    def test_cancelled_run_and_forged_body_cannot_write(self):
        with self.assertRaises(BrokerError):
            self.create(chat_work_context=self.authority())
        cid = self.create()
        self.office.tick()
        native_id = next(iter(self.native.runs))
        self.native.runs[native_id].update(status='cancelled', output=action())
        self.office.tick()
        self.assertEqual(self.detail(cid)['work_actions'], [])
        self.assertEqual(self.count('office_work_items'), 0)

    def test_bounded_cards_and_exact_untruncated_edit_fields(self):
        cid = self.create()
        self.complete(action())
        work_id = self.detail(cid)['work_actions'][0]['work_id']
        big = 'é' * 8000
        self.request('office_work_update', work_id=work_id, body={
            'title': 'Registro extenso', 'description': big, 'outcome': big, 'expected_delivery': big,
            'document': {'type': 'doc', 'content': [{'type': 'paragraph', 'content': [{'type': 'text', 'text': 'é' * 15900}]}]},
            'expected_revision': 1, 'idempotency_key': str(uuid4())})
        for i in range(20):
            self.office.db.execute('INSERT INTO office_chat_work_actions VALUES(?,?,?,?,?,?,?)',
                (str(uuid4()), cid, 'update', 'updated', work_id, None, 9999999999 + i))
        result = self.request('office_get', conversation_id=cid)
        self.assertLess(len(json.dumps(result, ensure_ascii=False).encode()), 1024 * 1024)
        self.assertTrue(result['conversations'][0]['work_actions_limited'])
        card = result['conversations'][0]['work_actions'][-1]
        self.assertEqual(card['item']['description'], big)
        self.assertEqual(card['item']['expected_delivery'], big)


class ChatWorkApiTests(unittest.TestCase):
    setUp = action_fixtures.OfficeActionApiTests.setUp
    tearDown = action_fixtures.OfficeActionApiTests.tearDown
    headers = action_fixtures.OfficeActionApiTests.headers
    upstream = action_fixtures.OfficeActionApiTests.upstream

    def test_gateway_authority_uses_current_members_and_trusted_actor(self):
        path = f'/api/agents/{AGENT_A}/office/conversations?organization_id={ORG_A}'
        members = [{'id': USER_A, 'name': 'Iago', 'role': 'owner'}, {'id': USER_B, 'name': 'Diego', 'role': 'operator'}]
        body = {'kind': 'chat', 'profile_ids': ['comercial'], 'message': 'Delegue para Diego.', 'idempotency_key': str(uuid4())}
        with patch.object(self.gateway, 'require_operator'), patch.object(self.gateway, 'memberships', return_value=[{'organization_id': ORG_A, 'role': 'operator'}]), patch.object(self.gateway, 'work_members', return_value=members) as directory:
            result = self.client.post(path, headers=self.headers() | {'Origin': 'http://127.0.0.1:4187'}, json=body)
        self.assertEqual(result.status_code, 200)
        directory.assert_called_once()
        args, kwargs = self.action_calls[0]
        self.assertEqual(args, ('office_create', ORG_A, AGENT_A))
        self.assertEqual(kwargs['actor_id'], USER_A)
        self.assertEqual(kwargs['chat_work_context'], {'role': 'operator', 'members': [
            {'id': USER_A, 'name': 'Iago'}, {'id': USER_B, 'name': 'Diego'}], 'members_complete': True})
        self.assertNotIn('chat_work_context', kwargs['body'])

    def test_large_directory_is_bounded_and_marked_partial(self):
        path = f'/api/agents/{AGENT_A}/office/conversations?organization_id={ORG_A}'
        members = [{'id': str(uuid4()), 'name': 'é' * 160, 'role': 'operator'} for _ in range(100)]
        members.append({'id': USER_A, 'name': 'Iago', 'role': 'owner'})
        body = {'kind': 'chat', 'profile_ids': ['comercial'], 'message': 'x' * 8000, 'idempotency_key': str(uuid4())}
        with patch.object(self.gateway, 'require_operator'), patch.object(self.gateway, 'memberships', return_value=[{'organization_id': ORG_A, 'role': 'owner'}]), patch.object(self.gateway, 'work_members', return_value=members):
            result = self.client.post(path, headers=self.headers() | {'Origin': 'http://127.0.0.1:4187'}, json=body)
        self.assertEqual(result.status_code, 200)
        args, kwargs = self.action_calls[0]
        self.assertFalse(kwargs['chat_work_context']['members_complete'])
        self.assertEqual(kwargs['chat_work_context']['members'][0], {'id': USER_A, 'name': 'Iago'})
        self.assertLess(len(kwargs['chat_work_context']['members']), 50)
        payload = dict(operation=args[0], organization_id=args[1], agent_id=args[2], **kwargs)
        self.assertLess(len(json.dumps(payload).encode()), 16384)

    def test_directory_outage_preserves_chat_but_auth_errors_still_stop_it(self):
        path = f'/api/agents/{AGENT_A}/office/conversations?organization_id={ORG_A}'
        body = {'kind': 'chat', 'profile_ids': ['comercial'], 'message': 'Resuma este texto.', 'idempotency_key': str(uuid4())}
        for status in (503, 401, 403):
            self.action_calls.clear()
            with patch.object(self.gateway, 'require_operator'), patch.object(self.gateway, 'memberships', return_value=[{'organization_id': ORG_A, 'role': 'owner'}]), patch.object(self.gateway, 'work_members', side_effect=HTTPException(status_code=status)):
                result = self.client.post(path, headers=self.headers() | {'Origin': 'http://127.0.0.1:4187'}, json=body)
            if status == 503:
                self.assertEqual(result.status_code, 200)
                self.assertEqual(self.action_calls[0][1]['chat_work_context'],
                    {'role': 'owner', 'members': [], 'members_complete': False})
            else:
                self.assertEqual(result.status_code, status)
                self.assertEqual(self.action_calls, [])


if __name__ == '__main__':
    unittest.main()
