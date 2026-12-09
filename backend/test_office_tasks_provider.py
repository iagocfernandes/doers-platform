import json
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from backend import test_office_chat_work as chat_fixtures
from backend import test_office_work_proposals as proposal_fixtures
from backend.app import create_app
from backend.office_actions import OfficeActions
from backend.office_work_proposals import WORK_INSTRUCTIONS
from backend.operations import BrokerError
from backend.platform import HermesBindings, Settings, SupabaseGateway
from backend.test_platform import AGENT_A, ORG_A, USER_A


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

    def test_panel_applies_the_turn_policy_to_open_and_update_drafts(self):
        task = self.request('office_work_create', body={'title': 'Tarefa existente', 'idempotency_key': str(uuid4())})['item']
        body = {'kind': 'chat', 'purpose': 'panel_assistant', 'profile_ids': ['default'],
                'message': 'Altere a tarefa desta tela.', 'idempotency_key': str(uuid4())}
        cid = self.request('office_create', body=body, chat_work_context=self.authority('doers'))['conversation_id']
        update = {'kind': 'work_update', 'values': {'id': task['id'], 'changes': {'title': 'Novo título'}}}
        open_task = {'kind': 'work_open', 'values': {'id': task['id']}}

        def finish(proposal):
            self.complete('Revise antes de aplicar.\n```panel-config\n' + json.dumps(proposal) + '\n```')
            return self.detail(cid)

        self.assertEqual(finish(update)['panel_proposal'], update)
        for provider, label in [('notion', 'Notion'), ('clickup', 'ClickUp'), ('unavailable', 'indisponível')]:
            for proposal in (update, open_task):
                with self.subTest(provider=provider, kind=proposal['kind']):
                    self.send(cid, provider)
                    self.assertIsNone(self.detail(cid)['panel_proposal'])
                    entry = finish(proposal)
                    self.assertIsNone(entry['panel_proposal'])
                    self.assertIsNone(entry['work_proposal'])
                    response = entry['messages'][-1]['text']
                    self.assertIn(label, response)
                    self.assertIn('Configurações da organização', response)
                    self.assertIn('Trabalho', response)
                    self.assertNotIn('panel-config', response)
                    self.assertEqual(entry['runs'][0]['output'], response)
        self.send(cid, 'notion')
        navigate = {'kind': 'navigate', 'values': {'page': 'work'}}
        self.assertEqual(finish(navigate)['panel_proposal'], navigate)
        self.assertEqual(self.request('office_work_update', work_id=task['id'], body={
            'title': 'Editada manualmente', 'expected_revision': task['revision'], 'idempotency_key': str(uuid4()),
        })['item']['title'], 'Editada manualmente')

    def test_blocked_turn_does_not_read_or_send_linked_native_document(self):
        document = {'type': 'doc', 'content': [{'type': 'paragraph', 'content': [{'type': 'text', 'text': 'Texto da página Doers'}]}]}
        task = self.request('office_work_create', body={'title': 'Página de tarefa', 'document': document,
                          'idempotency_key': str(uuid4())})['item']
        page = self.request('office_work_page_get', work_id=task['id'])
        patch_action = {'intent': 'patch_blocks', 'work_id': task['id'], 'expected_revision': task['revision'],
                        'operations': [{'op': 'remove', 'block_id': page['document']['content'][0]['attrs']['blockId']}]}
        reference = {'work_id': task['id'], 'expected_revision': task['revision']}
        for provider in ('notion', 'clickup', 'unavailable'):
            with self.subTest(provider=provider), patch.object(self.office.work_blocks, 'page') as read:
                body = {'kind': 'chat', 'profile_ids': ['comercial'], 'message': 'Consulte a página vinculada.',
                        'work_page': reference, 'idempotency_key': str(uuid4())}
                cid = self.request('office_create', body=body, chat_work_context=self.authority(provider))['conversation_id']
                self.complete('Confira a preferência do gestor.')
                self.request('office_message', conversation_id=cid, chat_work_context=self.authority(provider),
                             body={'message': 'Edite a mesma página.', 'work_page': reference, 'idempotency_key': str(uuid4())})
                self.complete('```work-action\n' + json.dumps(patch_action) + '\n```')
                read.assert_not_called()
                self.assertEqual(self.detail(cid)['work_actions'], [])
                for submission in self.submissions()[-2:]:
                    instructions = submission[4]['instructions']
                    context = json.loads(instructions.rsplit('\n', 1)[1])
                    self.assertEqual(context['trusted_pages'], [])
                    self.assertFalse(context['can_manage_work'])
                    self.assertNotIn('Texto da página Doers', instructions)
        self.assertEqual(self.request('office_work_page_get', work_id=task['id']), page)

    def test_api_isolates_preference_outage_and_skips_non_work_conversations(self):
        preference_reads = []

        def upstream(request):
            path = request.url.path
            auth = request.headers['authorization']
            if path == '/auth/v1/user':
                return httpx.Response(401) if auth == 'Bearer expired' else httpx.Response(200, json={'id': USER_A})
            if path == '/rest/v1/memberships':
                members = [] if auth == 'Bearer revoked' else [{'organization_id': ORG_A, 'role': 'owner'}]
                return httpx.Response(200, json=members)
            if path == '/rest/v1/agents':
                return httpx.Response(200, json=[{'id': AGENT_A, 'organization_id': ORG_A, 'status': 'active'}])
            if path == '/rest/v1/rpc/organization_work_members':
                return httpx.Response(200, json=[])
            self.assertEqual(path, '/rest/v1/organization_tool_preferences')
            preference_reads.append(request.url.params['organization_id'])
            return httpx.Response(403, json={'code': '42501'})

        settings = Settings(mode='supabase', supabase_url='https://auth.example.test', supabase_key='sb_publishable_fixture_key')
        gateway = SupabaseGateway(settings, httpx.MockTransport(upstream))
        app = create_app(settings=settings, gateway=gateway, bindings=HermesBindings(entries=[]), office_operations=self.office)
        path = f'/api/agents/{AGENT_A}/office/conversations'
        headers = {'X-Doers-Client': 'panel', 'Authorization': 'Bearer fixture', 'Origin': 'http://127.0.0.1:4187'}
        with TestClient(app, base_url='http://127.0.0.1:4187') as client:
            def post(uri, body, auth=headers):
                return client.post(uri, params={'organization_id': ORG_A}, headers=auth,
                                   json={'message': 'Continue a conversa.', 'idempotency_key': str(uuid4()), **body})

            cases = ({'kind': 'chat', 'profile_ids': ['comercial']},
                     {'kind': 'chat', 'profile_ids': ['default'], 'purpose': 'agent_setup'},
                     {'kind': 'meeting', 'profile_ids': ['default', 'comercial']},
                     {'kind': 'task', 'profile_ids': ['comercial']})
            for index, body in enumerate(cases):
                with self.subTest(body=body):
                    lookups, admissions = len(preference_reads), len(self.submissions())
                    created = post(path, body)
                    self.assertEqual(created.status_code, 200, created.text)
                    cid = created.json()['conversation_id']
                    self.complete('Resposta da fixture.')
                    if body['kind'] == 'meeting':
                        self.complete('Consolidação da fixture.')
                    self.assertEqual(post(f'{path}/{cid}/messages', {}).status_code, 200)
                    self.complete('Resposta seguinte.')
                    if body['kind'] == 'meeting':
                        self.complete('Consolidação seguinte.')
                    self.assertEqual(len(preference_reads) - lookups, 2 if index == 0 else 0)
                    instructions = [call[4]['instructions'] for call in self.submissions()[admissions:]]
                    self.assertTrue(instructions)
                    for prompt in instructions:
                        if index == 0:
                            context = json.loads(prompt.rsplit('\n', 1)[1])
                            self.assertEqual(context['default_task_manager'], 'unavailable')
                            self.assertFalse(context['can_manage_work'])
                        else:
                            self.assertNotIn('default_task_manager', prompt)
            self.assertEqual(preference_reads, ['eq.' + ORG_A] * 2)
            runs = self.count('office_runs')
            for token, status in [('expired', 401), ('revoked', 404)]:
                response = post(path, cases[0], headers | {'Authorization': 'Bearer ' + token})
                self.assertEqual(response.status_code, status)
            self.assertEqual(self.count('office_runs'), runs)
            self.assertEqual(len(preference_reads), 2)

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
