"""Offline profile-scoped hosted read broker regressions."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier, Event
import time
import unittest
from uuid import uuid4
from unittest.mock import patch

import httpx

from backend.guided_integration_service import GuidedIntegrationService
from backend.integration_configuration_service import DisabledBridge, IntegrationConfigurationService
from backend.operations import BrokerError
from backend.tenant_integration_broker import (
    HostedIntegrationService, IntegrationBroker, ProfileInventory,
)
from backend.tenant_integrations import ComposioConnectStore


ORG, AGENT, ACTOR, OTHER = (str(uuid4()) for _ in range(4))
AUTH, ACCOUNT = 'ac_read_fixture', 'ca_read_fixture'


class ReadBrokerTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.state, self.calls = 'ACTIVE', []
        self.store = self.make_store('default')
        self.addCleanup(self.store.close)
        self.seed(self.store, ACTOR)
        self.broker = IntegrationBroker(dict(organization_id=ORG, agent_id=AGENT),
            self.root / 'commands.sqlite', DisabledBridge(), composio=self.store)
        self.addCleanup(self.broker.db.close)

    def make_store(self, profile):
        return ComposioConnectStore(self.root / 'composio.sqlite', (ORG, AGENT, profile),
            api_key='LOCAL_TEST_KEY', auth_configs={'gmail': AUTH},
            transport=httpx.MockTransport(self.provider))

    @staticmethod
    def seed(store, actor):
        store.db.execute('INSERT INTO composio_connections VALUES(?,?,?,?,NULL,NULL)',
                         (store.scope_key, 'gmail', ACCOUNT, AUTH))
        store.db.execute('INSERT INTO composio_consent_actors VALUES(?,?,?,?)',
                         (store.scope_key, 'gmail', ACCOUNT, actor))

    def provider(self, request):
        self.calls.append(request)
        if request.method == 'GET':
            return httpx.Response(200, json={'id': ACCOUNT, 'user_id': self.current_store.user_id,
                'toolkit': {'slug': 'gmail'}, 'auth_config': {'id': AUTH}, 'status': self.state,
                'is_disabled': False})
        body = json.loads(request.content)
        self.assertEqual(body['connected_account_id'], ACCOUNT)
        return httpx.Response(200, json={'status': 200,
            'data': {'messages': [], 'resultSizeEstimate': 0}})

    def request(self, operation, actor=ACTOR, **kwargs):
        self.current_store = self.store
        return self.broker.request(operation, ORG, AGENT, actor_id=actor, **kwargs)

    def test_panel_listing_checks_gmail_before_the_time_budget_runs_out(self):
        self.store.db.execute('INSERT INTO composio_connections VALUES(?,?,?,?,NULL,NULL)',
                              (self.store.scope_key, 'github', 'ca_github', AUTH))
        self.store.db.execute('INSERT INTO composio_consent_actors VALUES(?,?,?,?)',
                              (self.store.scope_key, 'github', 'ca_github', ACTOR))
        checked = []

        def slow(toolkit, actor_id=None, *, fetched=None):
            checked.append(toolkit)
            self.store.request_context.deadline = 0
            return {'state': 'connected'}

        with patch.object(self.store, '_config', return_value=AUTH), patch.object(self.store, 'status', slow):
            self.assertIn('gmail_list_recent_messages', self.request('integration_read_tools')['tools'])
        self.assertEqual(checked, ['gmail'])

    def test_listing_checks_accounts_side_by_side(self):
        self.store.db.execute('INSERT INTO composio_connections VALUES(?,?,?,?,NULL,NULL)',
                              (self.store.scope_key, 'github', 'ca_github', AUTH))
        self.store.db.execute('INSERT INTO composio_consent_actors VALUES(?,?,?,?)',
                              (self.store.scope_key, 'github', 'ca_github', ACTOR))
        together = Barrier(2, timeout=2)  # breaks unless both checks are in flight at once

        def provider(request):
            together.wait()
            account = request.url.path.rsplit('/', 1)[1]
            return httpx.Response(200, json={'id': account, 'user_id': self.store.user_id,
                'toolkit': {'slug': 'github' if account == 'ca_github' else 'gmail'},
                'auth_config': {'id': AUTH}, 'status': 'ACTIVE', 'is_disabled': False})

        self.store.transport = httpx.MockTransport(provider)
        with patch.object(self.store, '_config', return_value=AUTH):
            tools = self.request('integration_read_tools')['tools']
        self.assertIn('gmail_list_recent_messages', tools)
        self.assertIn('github_search_issues', tools)

    def test_one_failed_account_check_keeps_the_others(self):
        self.store.db.execute('INSERT INTO composio_connections VALUES(?,?,?,?,NULL,NULL)',
                              (self.store.scope_key, 'github', 'ca_github', AUTH))
        self.store.db.execute('INSERT INTO composio_consent_actors VALUES(?,?,?,?)',
                              (self.store.scope_key, 'github', 'ca_github', ACTOR))
        gmail = self.provider
        self.store.transport = httpx.MockTransport(
            lambda request: httpx.Response(500) if 'ca_github' in request.url.path else gmail(request))
        with patch.object(self.store, '_config', return_value=AUTH):
            self.assertEqual(self.request('integration_read_tools')['tools'],
                             ['gmail_search_messages', 'gmail_list_recent_messages', 'gmail_read_message'])

    def test_parallel_reads_receive_the_time_left_for_the_request(self):
        limits = []
        account = self.provider

        def provider(request):
            limits.append(request.extensions['timeout']['read'])
            if request.method == 'GET':
                return account(request)
            endpoint = json.loads(request.content)['endpoint']
            data = {'id': 'm_1', 'threadId': 't_1', 'internalDate': '1795489200000'}
            if endpoint.endswith('/messages'):
                data = {'messages': [{'id': 'm_1', 'threadId': 't_1'}], 'resultSizeEstimate': 1}
            return httpx.Response(200, json={'status': 200, 'data': data})

        self.current_store, self.store.transport = self.store, httpx.MockTransport(provider)
        with self.store.budget(1):  # a thread without the deadline would wait up to 2 seconds
            self.store.read_tools(ACTOR)
            self.store.read_execute(ACTOR, 'gmail_list_recent_messages', {})
        self.assertEqual(len(limits), 4)
        self.assertLessEqual(max(limits), 0.5)

    def test_listing_without_a_provider_key_makes_no_calls(self):
        self.store.api_key = ''
        self.assertEqual(self.store.read_tools(ACTOR), {'tools': []})
        self.assertEqual(self.calls, [])

    def test_worker_threads_keep_the_request_deadline(self):
        with ThreadPoolExecutor(1) as pool, self.store.budget(0.05):
            reader = self.store._reader()
            time.sleep(0.06)
            with self.assertRaises(BrokerError) as raised:
                pool.submit(reader, 'GET', '/connected_accounts/' + ACCOUNT).result()
        self.assertEqual(raised.exception.code, 'integration_upstream_unavailable')
        self.assertEqual(self.calls, [])

    def test_tools_are_actor_specific_even_after_shared_connected_cache(self):
        self.assertEqual(self.request('integration_read_tools'), {'tools': ['gmail_search_messages', 'gmail_list_recent_messages', 'gmail_read_message']})
        provider_calls = len(self.calls)
        self.assertEqual(self.request('integration_read_tools', actor=OTHER), {'tools': []})
        self.assertEqual(len(self.calls), provider_calls)
        self.assertNotIn('agent_read_actions', self.store.status_cache['gmail'][1])
        self.assertEqual(self.request('integration_read_tools'), {'tools': ['gmail_search_messages', 'gmail_list_recent_messages', 'gmail_read_message']})
        self.assertEqual(len(self.calls), provider_calls)

    def test_private_whatsapp_can_use_connected_agent_account_and_revocation_applies(self):
        with self.assertRaises(BrokerError):
            self.request('whatsapp_agent_read_tools', actor=OTHER)
        self.broker.whatsapp_shared_agent = True
        for contact in (ACTOR, OTHER):
            self.assertEqual(self.request('whatsapp_agent_read_tools', actor=contact),
                             {'tools': ['gmail_search_messages', 'gmail_list_recent_messages', 'gmail_read_message']})
            self.assertEqual(self.request('whatsapp_agent_read_execute', actor=contact,
                tool_name='gmail_search_messages', arguments={'consulta': 'cliente'})['messages'], [])
        self.assertEqual(self.request('integration_read_tools', actor=OTHER), {'tools': []})
        self.store.db.execute('DELETE FROM composio_connections WHERE scope=?', (self.store.scope_key,))
        self.assertEqual(self.request('whatsapp_agent_read_tools', actor=OTHER), {'tools': []})
        with self.assertRaises(BrokerError):
            self.request('whatsapp_agent_read_execute', actor=OTHER,
                         tool_name='gmail_search_messages', arguments={'consulta': 'cliente'})

    def test_execute_revalidates_live_account_and_consent_every_time(self):
        result = self.request('integration_read_execute', tool_name='gmail_search_messages',
                              arguments={'consulta': 'cliente'})
        self.assertEqual(result, {'messages': [], 'result_count_estimate': 0, 'truncated': False})
        self.assertEqual([call.method for call in self.calls[-2:]], ['GET', 'POST'])
        self.state = 'REVOKED'
        with self.assertRaises(BrokerError) as raised:
            self.request('integration_read_execute', tool_name='gmail_search_messages',
                         arguments={'consulta': 'cliente'})
        self.assertEqual(raised.exception.code, 'integration_authorization_required')
        self.store.db.execute('UPDATE composio_consent_actors SET actor=?', (OTHER,))
        before = len(self.calls)
        with self.assertRaises(BrokerError) as raised:
            self.request('integration_read_execute', tool_name='gmail_search_messages',
                         arguments={'consulta': 'cliente'})
        self.assertEqual(raised.exception.code, 'integration_access_denied')
        self.assertEqual(len(self.calls), before)

    def test_clickup_confirmation_is_actor_bound_and_cannot_repeat_the_remote_write(self):
        self.broker.whatsapp_shared_agent = True
        action = {'list_id': '123', 'name': 'Teste do Steve'}
        receipt = {'id': 'task123', 'name': action['name'], 'url': 'https://app.clickup.com/t/task123'}
        handle = {'account': 'account_initial'}
        with (patch.object(self.store, '_active_read_account', return_value=(handle, {})),
              patch('backend.clickup_write.get_list', return_value={'id': '123', 'name': 'Entrada'}),
              patch('backend.clickup_write.create_task', return_value=receipt) as create):
            proposal = self.request('whatsapp_clickup_prepare_task', epoch=7, arguments=action)
            create.assert_not_called()
            self.assertEqual(proposal['list_name'], 'Entrada')
            with self.assertRaises(BrokerError):
                self.request('whatsapp_clickup_confirm_task', actor=OTHER, epoch=7, code=proposal['code'])
            with self.assertRaises(BrokerError):
                self.request('whatsapp_clickup_confirm_task', epoch=8, code=proposal['code'])
            for _ in range(2):
                self.assertEqual(self.request('whatsapp_clickup_confirm_task', epoch=7, code=proposal['code']), receipt)
            create.assert_called_once()
            proposal = self.request('whatsapp_clickup_prepare_task', epoch=7, arguments=action)
            handle['account'] = 'account_reconnected'
            with self.assertRaises(BrokerError) as caught:
                self.request('whatsapp_clickup_confirm_task', epoch=7, code=proposal['code'])
            self.assertEqual(caught.exception.code, 'clickup_proposal_unavailable')
            create.assert_called_once()

    def test_default_clickup_list_uses_the_same_account_as_creation(self):
        self.broker.whatsapp_shared_agent = True
        account = {'account': 'authorized_account'}
        receipt = {'name': 'Demo', 'url': 'https://app.clickup.com/t/demo'}
        with (patch.object(self.store, '_active_read_account', return_value=(account, {})),
              patch('backend.connected_read_catalog.single_clickup_list', return_value='123') as discover,
              patch('backend.clickup_write.get_list', return_value={'id': '123', 'name': 'List'}) as verify,
              patch('backend.clickup_write.create_task', return_value=receipt) as create):
            proposal = self.request('whatsapp_clickup_prepare_task', epoch=7, arguments={'name': 'Demo'})
            discover.assert_called_once_with(self.store._http, account['account'], self.store.user_id)
            verify.assert_called_once_with(self.store._http, account['account'], self.store.user_id, '123')
            self.assertEqual(self.request('whatsapp_clickup_confirm_task', epoch=7, code=proposal['code']), receipt)
            create.assert_called_once_with(self.store._http, account['account'], self.store.user_id,
                                           {'list_id': '123', 'name': 'Demo'})

    def test_clickup_edits_keep_one_receipt_and_do_not_retry_an_uncertain_put(self):
        self.broker.whatsapp_shared_agent = True
        action = {'task_id': 'task_1', 'name': 'Final'}
        receipt = {'id': 'task_1', 'name': 'Final', 'url': 'https://app.clickup.com/t/task_1',
                   'updated_fields': ['name']}
        with (patch.object(self.store, '_active_read_account', return_value=({'account': 'account_initial'}, {})),
              patch('backend.clickup_write.get_task_target', return_value={'name': 'Anterior'}),
              patch('backend.clickup_write.update_task',
                    side_effect=[receipt, BrokerError('integration_response_invalid')]) as put,
              patch('backend.clickup_write.create_task') as post):
            proposal = self.request('whatsapp_clickup_prepare_task', epoch=7, arguments=action)
            self.assertEqual(proposal['task_name'], 'Anterior')
            for _ in range(2):
                self.assertEqual(self.request('whatsapp_clickup_confirm_task', epoch=7, code=proposal['code']), receipt)
            put.assert_called_once_with(self.store._http, 'account_initial', self.store.user_id, action)
            proposal = self.request('whatsapp_clickup_prepare_task', epoch=7, arguments=action)
            for _ in range(2):
                with self.assertRaises(BrokerError) as uncertain:
                    self.request('whatsapp_clickup_confirm_task', epoch=7, code=proposal['code'])
                self.assertEqual(uncertain.exception.code, 'clickup_write_unconfirmed')
            self.assertEqual(put.call_count, 2)
            post.assert_not_called()
            states = {row[0] for row in self.store.db.execute('SELECT state FROM composio_clickup_task_proposals')}
            self.assertEqual(states, {'updated', 'submitted'})

    def test_native_clickup_creates_two_agenda_items_and_recovers_each_receipt(self):
        self.broker.whatsapp_shared_agent = True
        key = str(uuid4())
        first = {'list_id': '123', 'name': 'Reunião com a equipe', 'due_date': '2026-12-03T09:00:00-03:00'}
        second = {**first, 'due_date': '2026-12-03T11:00:00-03:00'}
        receipts = [{'id': 'event1', 'name': first['name']}, {'id': 'event2', 'name': second['name']}]
        with (patch.object(self.store, '_active_read_account', return_value=({'account': ACCOUNT}, {})),
              patch('backend.clickup_write.get_list', return_value={'id': '123', 'name': 'Agenda Gustavo'}),
              patch('backend.clickup_write.create_task', side_effect=receipts) as create):
            for arguments, expected in ((first, receipts[0]), (second, receipts[1]),
                                        ({**second, 'name': ' Reunião  com a equipe '}, receipts[1]),
                                        (first, receipts[0])):
                result = self.request('whatsapp_clickup_native_write', idempotency_key=key, epoch=7, arguments=arguments)
                self.assertEqual(result, expected)
            self.assertEqual([call.args[-1] for call in create.call_args_list], [first, second])
            stored = self.store.db.execute("SELECT code FROM composio_clickup_task_proposals WHERE arguments=?",
                                           (json.dumps(first, ensure_ascii=False),)).fetchone()
            self.assertEqual(stored['code'], key.replace('-', ''))

    def test_native_clickup_keeps_an_uncertain_first_item_from_repeating(self):
        self.broker.whatsapp_shared_agent = True
        key = str(uuid4())
        first = {'list_id': '123', 'name': 'Reunião 1'}
        second = {'list_id': '123', 'name': 'Reunião 2'}
        with (patch.object(self.store, '_active_read_account', return_value=({'account': ACCOUNT}, {})),
              patch('backend.clickup_write.get_list', return_value={'id': '123', 'name': 'Agenda Gustavo'}),
              patch('backend.clickup_write.create_task', side_effect=[
                  BrokerError('integration_response_invalid', 503), {'id': 'second'}]) as create):
            for arguments in (first, second, first, second):
                options = dict(idempotency_key=key, epoch=7, arguments=arguments)
                if arguments == first:
                    with self.assertRaises(BrokerError) as caught:
                        self.request('whatsapp_clickup_native_write', **options)
                    self.assertEqual(caught.exception.code, 'clickup_write_unconfirmed')
                else:
                    self.assertEqual(self.request('whatsapp_clickup_native_write', **options), {'id': 'second'})
            self.assertEqual([call.args[-1] for call in create.call_args_list], [first, second])

    def test_agenda_pair_validates_once_and_never_repeats_an_uncertain_write(self):
        self.broker.whatsapp_shared_agent = True
        key = str(uuid4())
        appointments = [
            {'name': 'Teste 1', 'due_date': '2026-12-15T08:00:00-03:00'},
            {'name': 'Teste 2', 'due_date': '2026-12-15T15:00:00-03:00'},
        ]
        options = {'idempotency_key': key, 'epoch': 7, 'arguments': {'appointments': appointments}}
        with self.assertRaises(BrokerError) as denied:
            self.request('whatsapp_clickup_agenda_pair', **options)
        self.assertEqual(denied.exception.code, 'policy_access_denied')
        self.broker.whatsapp_agenda_pilot_people = frozenset({ACTOR})
        with (patch.object(self.store, '_active_read_account', return_value=({'account': ACCOUNT}, {})),
              patch('backend.clickup_write.get_list', return_value={'name': 'Agenda Gustavo'}) as get_list,
              patch('backend.clickup_write.create_task', side_effect=[
                  BrokerError('integration_response_invalid', 503),
                  {'id': 'second', **appointments[1]}]) as create):
            result = self.request('whatsapp_clickup_agenda_pair', **options)
            self.assertEqual(self.request('whatsapp_clickup_agenda_pair', **options), result)
            self.assertEqual([item['state'] for item in result['appointments']], ['unconfirmed', 'created'])
            self.assertEqual(create.call_count, 2)
            get_list.assert_called_once()
            with self.assertRaises(BrokerError) as conflict:
                self.request('whatsapp_clickup_native_write', idempotency_key=key, epoch=7,
                             arguments={'list_id': '123', **appointments[0]})
            self.assertEqual(conflict.exception.code, 'idempotency_conflict')
            with self.assertRaises(BrokerError):
                self.request('whatsapp_clickup_agenda_pair', **{
                    **options, 'arguments': {'appointments': list(reversed(appointments))},
                })

    def test_native_clickup_serializes_simultaneous_items_from_one_message(self):
        self.broker.whatsapp_shared_agent = True
        key = str(uuid4())
        first_started, release_first, second_started = Event(), Event(), Event()

        def create(_proxy, _account, _user, arguments):
            if arguments['name'] == 'Primeiro':
                first_started.set()
                self.assertTrue(release_first.wait(4))
            return {'id': arguments['name']}

        def submit(name):
            if name == 'Segundo':
                second_started.set()
            return self.request('whatsapp_clickup_native_write', idempotency_key=key, epoch=7,
                                arguments={'list_id': '123', 'name': name})

        with (patch.object(self.store, '_active_read_account', return_value=({'account': ACCOUNT}, {})),
              patch('backend.clickup_write.get_list', return_value={'id': '123', 'name': 'Agenda Gustavo'}),
              patch('backend.clickup_write.create_task', side_effect=create) as writes,
              ThreadPoolExecutor(max_workers=2) as workers):
            first = workers.submit(submit, 'Primeiro')
            try:
                self.assertTrue(first_started.wait(1))
                second = workers.submit(submit, 'Segundo')
                self.assertTrue(second_started.wait(1))
                # The former one-second integration lock would reject the second item.
                self.assertFalse(release_first.wait(1.2))
            finally:
                release_first.set()
            self.assertEqual(first.result(timeout=3), {'id': 'Primeiro'})
            self.assertEqual(second.result(timeout=3), {'id': 'Segundo'})
            self.assertEqual(writes.call_count, 2)

    def test_google_write_requires_granted_scope_and_has_a_durable_receipt(self):
        self.broker.whatsapp_shared_agent = True
        account = {'state': {'authScheme': 'OAUTH2', 'val': {
            'scope': 'https://www.googleapis.com/auth/calendar.readonly'}}}
        result = {'title': 'Revisão', 'meet_url': 'https://meet.google.com/abc-defg-hij'}
        operation = dict(tool_name='google_calendar_create_event', arguments={'title': 'Revisão'}, operation_id='a'*64)
        writer = type('EventWriter', (), {'toolkit': 'googlecalendar'})()
        with (patch.object(self.store, '_active_read_account', return_value=({'account': 'first'}, account)) as active,
              patch.dict('backend.connected_google_actions.WRITE_ACTIONS', {'google_calendar_create_event': writer}),
              patch.object(writer, 'execute', create=True, return_value=result) as execute):
            with self.assertRaises(BrokerError) as denied:
                self.request('whatsapp_google_write_execute', **operation)
            self.assertEqual(denied.exception.code, 'google_write_permission_required')
            execute.assert_not_called()
            account['state']['val']['scope'] = 'https://www.googleapis.com/auth/calendar.events'
            for _ in range(2):
                self.assertEqual(self.request('whatsapp_google_write_execute', **operation), result)
            execute.assert_called_once()
            active.return_value = ({'account': 'replacement'}, account)
            with self.assertRaises(BrokerError) as changed:
                self.request('whatsapp_google_write_execute', **operation)
            self.assertEqual(changed.exception.code, 'idempotency_conflict')
            execute.assert_called_once()

    def test_uncertain_google_write_is_never_automatically_repeated(self):
        self.broker.whatsapp_shared_agent = True
        account = {'state': {'authScheme': 'OAUTH2', 'val': {
            'scope': 'https://www.googleapis.com/auth/spreadsheets'}}}
        writer = type('SheetsWriter', (), {'toolkit': 'googlesheets'})()
        operation = dict(tool_name='google_sheets_append_rows', arguments={'valores': [['x']]}, operation_id='b'*64)
        with (patch.object(self.store, '_active_read_account', return_value=({'account': 'first'}, account)),
              patch.dict('backend.connected_google_actions.WRITE_ACTIONS', {'google_sheets_append_rows': writer}),
              patch.object(writer, 'execute', create=True, side_effect=BrokerError('integration_upstream_unavailable')) as execute):
            for _ in range(2):
                with self.assertRaises(BrokerError) as uncertain:
                    self.request('whatsapp_google_write_execute', **operation)
                self.assertEqual(uncertain.exception.code, 'google_write_unconfirmed')
            execute.assert_called_once()

    def test_panel_clickup_task_reuses_provider_write_and_rejects_an_old_connection(self):
        action = {'name': 'Teste de integração do Doers', 'list_id': '123'}
        receipt = {'id': 'task123', 'name': action['name'], 'url': 'https://app.clickup.com/t/task123'}
        handle = {'account': 'account_initial'}
        key = str(uuid4())
        args = {'idempotency_key': key, 'integration_id': 'clickup', 'list_id': '123'}
        with self.assertRaises(BrokerError):
            self.request('integration_clickup_test_task', **args)
        self.broker.whatsapp_shared_agent = True
        with (patch.object(self.store, '_active_read_account', return_value=(handle, {})),
              patch('backend.clickup_write.get_list', return_value={'id': '123', 'name': 'Entrada'}),
              patch('backend.clickup_write.create_task', return_value=receipt) as create):
            for _ in range(2):
                self.assertEqual(self.request('integration_clickup_test_task', **args)['task'], receipt)
            self.assertEqual(create.call_count, 1)
            with self.assertRaises(BrokerError) as mismatch:
                self.request('integration_clickup_test_task', **{**args, 'list_id': '456'})
            self.assertEqual(mismatch.exception.code, 'idempotency_conflict')
            handle = {'account': 'account_reconnected'}
            self.store._active_read_account.return_value = (handle, {})
            with self.assertRaises(BrokerError) as changed:
                self.request('integration_clickup_test_task', **args)
            self.assertEqual(changed.exception.code, 'clickup_proposal_unavailable')
            self.assertEqual(self.request('integration_clickup_test_task',
                **{**args, 'idempotency_key': str(uuid4())})['task'], receipt)
            self.assertEqual(create.call_count, 2)

    def test_uncertain_clickup_write_requires_review_instead_of_resubmission(self):
        self.broker.whatsapp_shared_agent = True
        with (patch.object(self.store, '_active_read_account', return_value=({'account': 'clickup'}, {})),
              patch('backend.clickup_write.get_list', return_value={'id': '123', 'name': 'Entrada'}),
              patch('backend.clickup_write.create_task',
                    side_effect=BrokerError('integration_upstream_unavailable')) as create):
            proposal = self.request('whatsapp_clickup_prepare_task', epoch=7,
                                    arguments={'list_id': '123', 'name': 'Teste'})
            for _ in range(2):
                with self.assertRaises(BrokerError) as caught:
                    self.request('whatsapp_clickup_confirm_task', epoch=7, code=proposal['code'])
                self.assertEqual(caught.exception.code, 'clickup_write_unconfirmed')
            create.assert_called_once()

    def test_named_profile_uses_same_database_without_default_fallback(self):
        named = self.make_store('sales')
        self.addCleanup(named.close)
        self.seed(named, ACTOR)
        self.current_store = named
        named_broker = IntegrationBroker(dict(organization_id=ORG, agent_id=AGENT),
            self.root / 'named-commands.sqlite', DisabledBridge(), composio=named)
        self.addCleanup(named_broker.db.close)
        self.assertEqual(named_broker.request('integration_read_tools', ORG, AGENT,
            profile_id='sales', actor_id=ACTOR), {'tools': ['gmail_search_messages', 'gmail_list_recent_messages', 'gmail_read_message']})
        self.store.db.execute('DELETE FROM composio_connections WHERE scope=?', (self.store.scope_key,))
        self.store.status_cache.clear()
        self.assertEqual(self.request('integration_read_tools'), {'tools': []})


class ProfileInventoryTests(unittest.TestCase):
    def test_live_registry_is_authoritative_and_uses_nonsecret_rpc(self):
        class Source:
            def __init__(self): self.profiles, self.calls = ['default', 'sales'], []
            def request(self, operation, *identity):
                self.calls.append((operation, identity))
                return {'profiles': list(self.profiles)}
        source = Source()
        inventory = ProfileInventory((ORG, AGENT), ['default'], source)
        self.assertEqual(inventory.require('sales'), 'sales')
        self.assertEqual(source.calls, [('profiles_provider_registry', (ORG, AGENT))])
        source.profiles = ['default']
        with self.assertRaises(BrokerError) as raised:
            inventory.require('sales')
        self.assertEqual(raised.exception.code, 'not_found')

    def test_hosted_service_lazily_creates_only_authorized_profile_scope(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            inventory = ProfileInventory((ORG, AGENT), ['default', 'sales'])
            service = HostedIntegrationService(dict(organization_id=ORG, agent_id=AGENT),
                root / 'commands.sqlite', root / 'composio.sqlite', DisabledBridge(), inventory)
            self.addCleanup(service.close)
            result = service.request('integration_read_tools', ORG, AGENT, profile_id='sales', actor_id=ACTOR)
            self.assertEqual(result, {'tools': []})
            self.assertEqual(set(service.stores), {'default', 'sales'})
            with self.assertRaises(BrokerError):
                service.request('integration_read_tools', ORG, AGENT, profile_id='forged', actor_id=ACTOR)
            self.assertEqual(set(service.stores), {'default', 'sales'})


class ProfileServiceTests(unittest.TestCase):
    def test_existing_agent_bindings_resolves_live_inventory_by_exact_identity(self):
        class Source:
            def request(self, operation, organization_id, agent_id):
                self.last = (operation, organization_id, agent_id)
                return {'profiles': ['default', 'sales']}
        created = []
        def source_factory(path):
            created.append((path, Source()))
            return created[-1][1]
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            registry = root / 'agent-bindings.json'
            registry.write_text(json.dumps([dict(organization_id=ORG, agent_id=AGENT,
                                                 broker_socket='/run/doers-control-fixture/broker.sock')]))
            service = IntegrationConfigurationService(
                [dict(organization_id=ORG, agent_id=AGENT)], root / 'settings',
                profile_source_factory=source_factory, agent_bindings_file=str(registry))
            self.addCleanup(service.close)
            result = service.request('integration_configurations', ORG, AGENT,
                                     profile_id='sales', actor_id=ACTOR)
            self.assertEqual(result['profile_id'], 'sales')
            self.assertEqual(created[0][0], '/run/doers-control-fixture/broker.sock')
            self.assertEqual(created[0][1].last,
                             ('profiles_provider_registry', ORG, AGENT))

    def test_guided_static_allowlist_creates_scoped_store_without_default_fallback(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            binding = dict(organization_id=ORG, agent_id=AGENT, profile_id='default',
                           profiles=['default', 'sales'])
            service = GuidedIntegrationService(binding, root / 'guided')
            self.addCleanup(service.close)
            result = service.request('integration_status', ORG, AGENT,
                                     profile_id='sales', actor_id=ACTOR)
            self.assertEqual((result['profile_id'], set(service.hosted.stores)),
                             ('sales', {'default', 'sales'}))
            self.assertEqual(result['integrations'][0]['state'], 'not_configured')
            with self.assertRaises(BrokerError):
                service.request('integration_status', ORG, AGENT,
                                profile_id='forged', actor_id=ACTOR)

    def test_configuration_service_forwards_same_authorized_profile(self):
        class Legacy:
            def __init__(self, _path): self.calls = []
            def request(self, operation, organization_id, agent_id, **kwargs):
                self.calls.append((operation, kwargs))
                return dict(organization_id=organization_id, agent_id=agent_id,
                            profile_id=kwargs['profile_id'], integrations=[],
                            connection_setup={'configured': True})
        clients = []
        def factory(path):
            client = Legacy(path); clients.append(client); return client
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            entries = [dict(organization_id=ORG, agent_id=AGENT,
                            profiles=['default', 'sales'],
                            legacy_socket='/run/doers-profile-fixture/broker.sock')]
            service = IntegrationConfigurationService(entries, root / 'settings', factory)
            self.addCleanup(service.close)
            result = service.request('integration_status', ORG, AGENT,
                                     profile_id='sales', actor_id=ACTOR)
            self.assertEqual(result['profile_id'], 'sales')
            self.assertEqual(clients[0].calls, [('integration_status', {
                'profile_id': 'sales', 'actor_id': ACTOR, 'idempotency_key': None})])
            self.assertIn((ORG, AGENT, 'sales'), service.brokers)


if __name__ == '__main__':
    unittest.main()
