import json
import unittest
from unittest.mock import patch
from uuid import uuid4

from backend import test_office_chat_work as chat_fixtures
from backend import test_office_work_proposals as proposal_fixtures
from backend.office_actions import OfficeActions
from backend.office_work_proposals import WORK_INSTRUCTIONS
from backend.operations import BrokerError


class OfficeTasksProviderTests(unittest.TestCase):
    setUp = chat_fixtures.ChatWorkTests.setUp
    tearDown = chat_fixtures.ChatWorkTests.tearDown
    request = chat_fixtures.ChatWorkTests.request
    detail = chat_fixtures.ChatWorkTests.detail
    complete = chat_fixtures.ChatWorkTests.complete
    count = chat_fixtures.ChatWorkTests.count

    def authority(self, provider):
        return chat_fixtures.ChatWorkTests.authority(self) | {'tasks_provider': provider}

    def create(self, provider, message='Cadastre a tarefa solicitada.'):
        body = {'kind': 'chat', 'profile_ids': ['comercial'], 'message': message, 'idempotency_key': str(uuid4())}
        result = self.request('office_create', body=body, chat_work_context=self.authority(provider))
        return result['conversation_id'], body

    def send(self, cid, provider, message='Cadastre outra tarefa.'):
        self.request('office_message', conversation_id=cid,
                     body={'message': message, 'idempotency_key': str(uuid4())},
                     chat_work_context=self.authority(provider))

    def submissions(self):
        return [call for call in self.native.calls if call[1] == 'POST' and call[2] is None]

    def test_pending_managers_preserve_chat_and_block_natively_formatted_artifacts(self):
        for provider, label in [('notion', 'Notion'), ('clickup', 'ClickUp'), ('unavailable', 'indisponível')]:
            with self.subTest(provider=provider):
                cid, _ = self.create(provider, 'Escreva o resumo agora.')
                self.complete('Resumo completo da análise solicitada.')
                submission = self.submissions()[-1]
                instructions = submission[4]['instructions']
                context = json.loads(instructions.rsplit('\n', 1)[1])
                self.assertEqual((submission[0], context['current_profile_id']), ('comercial', 'comercial'))
                self.assertEqual(context['default_task_manager'], provider)
                self.assertFalse(context['can_manage_work'])
                self.assertEqual(context['trusted_tasks'], [])
                self.assertIn(label, instructions)
                self.assertIn('Configurações da organização', instructions)
                self.assertIn('não use o gestor Doers, ferramentas externas', instructions)
                self.assertNotIn(WORK_INSTRUCTIONS, instructions)
                answer = self.detail(cid)['messages'][-1]
                self.assertEqual((answer['text'], answer['profile_id']), ('Resumo completo da análise solicitada.', 'comercial'))

                for output in (proposal_fixtures.block(proposal_fixtures.draft()), chat_fixtures.action('schedule', execute_at='2099-01-01T10:00:00-03:00')):
                    self.send(cid, provider)
                    self.complete(output)
                    entry = self.detail(cid)
                    self.assertIsNone(entry['work_proposal'])
                    self.assertEqual(entry['work_actions'], [])
                    self.assertEqual(entry['messages'][-1]['text'], output)
                    self.assertEqual(entry['runs'][0]['output'], output)
        for table in ('office_chat_work_actions', 'office_work_items', 'office_work_executions', 'office_work_audit'):
            self.assertEqual(self.count(table), 0)

    def test_original_manager_replays_after_restart_and_new_turn_uses_new_preference(self):
        cid, body = self.create('notion')
        self.native.lose_acceptance = True
        with patch('backend.office_actions.time.time', return_value=1794774000):
            self.office.tick()
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=self.native)
        replay = self.request('office_create', body=body, chat_work_context=self.authority('doers'))
        self.assertEqual(replay['conversation_id'], cid)
        with patch('backend.office_actions.time.time', return_value=1794775000):
            self.office.tick()
        self.assertEqual(len(self.submissions()), 2)
        self.assertEqual(self.submissions()[0], self.submissions()[1])
        output = chat_fixtures.action()
        self.native.complete(output)
        self.office.tick()
        self.assertEqual(self.detail(cid)['work_actions'], [])

        self.send(cid, 'doers')
        self.complete(output)
        native_turn = self.submissions()[-1]
        self.assertEqual(native_turn[0], 'comercial')
        self.assertIn(WORK_INSTRUCTIONS, native_turn[4]['instructions'])
        self.assertEqual(native_turn[4]['session_id'], self.submissions()[0][4]['session_id'])
        entry = self.detail(cid)
        card, = entry['work_actions']
        self.assertEqual(card['state'], 'created')
        assistant_messages = [message['text'] for message in entry['messages'] if message['role'] == 'assistant']
        self.assertEqual(assistant_messages, [output, 'Registro solicitado.'])

        self.send(cid, 'doers')
        draft = proposal_fixtures.draft()
        self.complete(proposal_fixtures.block(draft))
        self.assertEqual(self.detail(cid)['work_proposal']['values'], draft)

        self.send(cid, 'clickup')
        self.complete('Confira o gestor nas Configurações da organização.')
        self.assertIsNone(self.detail(cid)['work_proposal'])
        self.assertEqual(self.detail(cid)['work_actions'], [card])
        self.request('office_work_update', work_id=card['work_id'], body={
            'title': 'Editada manualmente', 'expected_revision': card['item']['revision'], 'idempotency_key': str(uuid4())})
        self.assertEqual(self.detail(cid)['work_actions'][0]['item']['title'], 'Editada manualmente')
        self.assertEqual(self.count('office_work_items'), 1)

    def test_manager_must_be_recognized_and_stay_out_of_client_body(self):
        for provider in (None, 'trello', {}, ['notion']):
            with self.subTest(provider=provider), self.assertRaises(BrokerError) as error:
                self.create(provider)
            self.assertEqual(error.exception.code, 'invalid_change')
        body = {'kind': 'chat', 'profile_ids': ['comercial'], 'message': 'Registre uma tarefa.',
                'idempotency_key': str(uuid4()), 'tasks_provider': 'doers'}
        with self.assertRaises(BrokerError) as error:
            self.request('office_create', body=body, chat_work_context=self.authority('notion'))
        self.assertEqual(error.exception.code, 'invalid_change')
        self.assertEqual(self.count('office_runs'), 0)
