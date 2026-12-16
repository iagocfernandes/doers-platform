import json
import unittest
import sys
from types import SimpleNamespace
from unittest.mock import patch

from backend import whatsapp_native_private as native


CHAT = '5511999990000@s.whatsapp.net'


class NativePrivateCronTests(unittest.TestCase):
    @patch.dict('os.environ', {'DOERS_WHATSAPP_NATIVE_PRIVATE': '1'})
    def test_cron_delivery_route_requires_same_whatsapp_origin_dm(self):
        job = {'origin': {'platform': 'whatsapp', 'chat_id': CHAT, 'user_id': CHAT}}
        self.assertIsNone(native.CRON_ROUTE.get())
        with native.cron_delivery_route(job, 'whatsapp', CHAT):
            self.assertEqual(native.CRON_ROUTE.get(), (CHAT, CHAT))
        self.assertIsNone(native.CRON_ROUTE.get())

        mismatches = (
            ({'origin': {'platform': 'whatsapp', 'chat_id': CHAT, 'user_id': 'other'}}, 'whatsapp', CHAT),
            (job, 'whatsapp', '5511888880000@s.whatsapp.net'),
            (job, 'slack', CHAT),
            ({'origin': {'platform': 'whatsapp', 'chat_id': CHAT}}, 'whatsapp', CHAT),
        )
        for candidate, platform, target in mismatches:
            with self.subTest(candidate=candidate, platform=platform, target=target):
                with native.cron_delivery_route(candidate, platform, target):
                    self.assertIsNone(native.CRON_ROUTE.get())

    @patch.dict('os.environ', {'DOERS_WHATSAPP_NATIVE_PRIVATE': '1'})
    def test_oneoff_reminder_route_is_same_group_or_dm_without_worker_tools(self):
        group = '123456-123456@g.us'
        for chat in (group, CHAT):
            job = {'origin': {'platform':'whatsapp', 'chat_id':chat, 'user_id':CHAT,
                              'doers_whatsapp_reminder':True}}
            with native.cron_delivery_route(job, 'whatsapp', chat):
                self.assertEqual(native.CRON_ROUTE.get(), (chat, CHAT, True))
            with native.cron_delivery_route(job, 'whatsapp', '123456789@s.whatsapp.net'):
                self.assertIsNone(native.CRON_ROUTE.get())
            self.assertIsNone(native._cron_origin(job))

    def test_toolsets_preserve_native_and_connected_tools_but_gate_cron(self):
        source = SimpleNamespace(chat_type='dm', profile='default', chat_id=CHAT, user_id=CHAT)
        native_tools = ['terminal', 'cronjob', 'file']
        inventory = {'tools': ['gmail_search_messages', 'clickup_list_due_list_tasks'], 'cron_allowed': False}
        with patch.object(native, 'request', return_value=inventory), patch.object(
                native, '_register', side_effect=lambda name: 'connected_' + name):
            self.assertEqual(native.toolsets(source, 'Leia meu Gmail', native_tools),
                             ['terminal', 'file', 'connected_gmail_search_messages',
                              'connected_clickup_list_due_list_tasks'])

        inventory['cron_allowed'] = True
        with patch.object(native, 'request', return_value=inventory), patch.object(
                native, '_register', side_effect=lambda name: 'connected_' + name):
            self.assertEqual(native.toolsets(source, 'Agende uma rotina', native_tools),
                             ['terminal', 'file', 'cronjob', 'connected_gmail_search_messages',
                              'connected_clickup_list_due_list_tasks'])
            self.assertEqual(native.toolsets(source, 'Agende uma rotina', ['terminal']),
                             ['terminal', 'connected_gmail_search_messages',
                              'connected_clickup_list_due_list_tasks'])

    def test_non_private_surface_never_receives_cron(self):
        source = SimpleNamespace(chat_type='group', profile='default')
        self.assertEqual(native.toolsets(source, 'Agende', ['terminal', 'cronjob']), ['terminal'])

    @patch.dict('os.environ', {'DOERS_WHATSAPP_NATIVE_PRIVATE': '1'})
    def test_pilot_prefers_the_batch_only_for_simple_pair_requests(self):
        from backend.whatsapp_clickup_routing import integration_guidance
        source = SimpleNamespace(chat_type='dm', profile='default', chat_id=CHAT, user_id=CHAT)
        data = {'doersNativePrivate': True, 'chatId': CHAT, 'senderId': CHAT}
        single = 'clickup_prepare_task'
        pair = native.AGENDA_PAIR_TOOL
        message = 'Steve, crie dois compromissos de teste na Agenda Gustavo dia 15.'
        with patch.object(
                native, '_register', side_effect=lambda name: name), patch.object(native, 'request') as request:
            request.return_value = {'tools': [single, pair]}
            with native.delivery_route(dict(data, body=message)):
                augmented = '[Replying to your previous message:\n"contexto anterior"]\n' + message
                self.assertEqual(native.toolsets(source, augmented, []), [pair])
                self.assertIn(pair, integration_guidance())
            for unsupported in (message.replace('crie', 'não crie'), message + ' Com duração de 1 hora.'):
                with native.delivery_route(dict(data, body=unsupported)):
                    self.assertEqual(native.toolsets(source, message, []), [single, pair])
                    self.assertNotIn(pair, integration_guidance())
            request.return_value = {'tools': [single]}
            with native.delivery_route(dict(data, body=message)):
                self.assertEqual(native.toolsets(source, message, []), [single])
                self.assertNotIn(pair, integration_guidance())

    def test_additional_account_schema_is_selected_only_from_private_inventory(self):
        source = SimpleNamespace(chat_type='dm', profile='default', chat_id=CHAT, user_id=CHAT)
        drive = 'google_drive_search_files'
        super_tool = 'google_super_account_identity'
        variant = native.ACCOUNT_TOOLSET_PREFIX + drive
        static_tools = ['terminal', variant, native.TOOLSET_PREFIX + super_tool]

        def register(name, with_alias=False):
            return (native.ACCOUNT_TOOLSET_PREFIX if with_alias else native.TOOLSET_PREFIX) + name

        with patch.object(native, '_register', side_effect=register), patch.object(native, 'request') as request:
            request.return_value = {'tools': [drive, super_tool], 'account_tools': [drive]}
            self.assertEqual(native.toolsets(source, 'Qual e-mail da conta no Google Super?', static_tools),
                             ['terminal', variant, native.TOOLSET_PREFIX + super_tool])
            request.assert_called_once_with('read_tools', CHAT, CHAT, preferred_toolkit='googlesuper')
            request.return_value = {'tools': [drive]}
            self.assertEqual(native.toolsets(source, 'Procure um arquivo', static_tools),
                             ['terminal', native.TOOLSET_PREFIX + drive])
            source.chat_type = 'group'
            self.assertEqual(native.toolsets(source, 'Procure um arquivo', static_tools), ['terminal'])

    @patch.dict('os.environ', {'DOERS_WHATSAPP_NATIVE_PRIVATE': '1'})
    def test_group_history_tool_uses_only_the_authenticated_private_route(self):
        source = SimpleNamespace(chat_type='dm', profile='default', chat_id=CHAT, user_id=CHAT)
        name = native.GROUP_HISTORY_TOOL
        environment = {'HERMES_SESSION_PLATFORM': 'whatsapp', 'HERMES_SESSION_CHAT_TYPE': 'dm',
                       'HERMES_SESSION_CHAT_ID': CHAT, 'HERMES_SESSION_ACTOR_ID': CHAT}
        session = SimpleNamespace(get_session_env=environment.get)
        with patch.dict(sys.modules, {'gateway.session_context': session}), patch.object(
                native, 'request', return_value={'archive': ['Kickoff']}) as request:
            self.assertIn('error', json.loads(native._execute(name, {})))
            request.assert_not_called()
            with native.delivery_route({'doersNativePrivate': True, 'chatId': CHAT, 'senderId': CHAT}):
                self.assertEqual(json.loads(native._execute(name, {})), {'archive': ['Kickoff']})
                request.assert_called_once_with('group_history', CHAT, CHAT)
            request.return_value = {'tools': [name]}
            with patch.object(native, '_register', side_effect=lambda tool: tool):
                self.assertIn(name, native.toolsets(source, 'O que ficou combinado no grupo?', []))

    @patch.dict('os.environ', {'DOERS_WHATSAPP_NATIVE_PRIVATE': '1'})
    def test_cron_worker_keeps_native_tools_and_adds_connected_reads_only(self):
        job = {'origin': {'platform': 'whatsapp', 'chat_id': CHAT, 'user_id': CHAT}}
        token = native.enter_cron_job(job)
        try:
            with patch.object(native, 'request', return_value={
                    'tools': ['gmail_search_messages', 'clickup_list_due_list_tasks', 'clickup_prepare_task',
                              'google_super_account_identity'], 'account_tools': ['gmail_search_messages']}), patch.object(
                    native, '_register', side_effect=lambda name: 'connected_' + name):
                self.assertEqual(native.cron_toolsets(job, ['terminal', 'file']),
                                 ['terminal', 'file', 'connected_gmail_search_messages',
                                  'connected_clickup_list_due_list_tasks'])
        finally:
            native.exit_cron_job(token)
        self.assertIsNone(native.CRON_JOB_ROUTE.get())
        token = native.enter_cron_job(job)
        try:
            self.assertEqual(native.cron_toolsets(job, []), [])
        finally:
            native.exit_cron_job(token)

    @patch.dict('os.environ', {'DOERS_WHATSAPP_NATIVE_PRIVATE': '1'})
    def test_cron_arguments_force_origin_and_restrict_mutations_to_origin_jobs(self):
        route_token = native.PRIVATE_ROUTE.set((CHAT, CHAT))
        own = {'id': 'canonical-own-id',
               'origin': {'platform': 'whatsapp', 'chat_id': CHAT, 'user_id': CHAT}}
        other = {'id': 'canonical-other-id',
                 'origin': {'platform': 'whatsapp', 'chat_id': '5511888880000@s.whatsapp.net',
                            'user_id': '5511888880000@s.whatsapp.net'}}
        try:
            with patch.object(native, 'request', return_value={'allowed': True}):
                created = native.cron_arguments({'action': 'create', 'deliver': 'all',
                                                 'failure_deliver': 'local'})
                self.assertIsNone(created['deliver'])
                self.assertIsNone(created['failure_deliver'])
                self.assertEqual(native.filter_cron_jobs([own, other, {}]), [own])
                lookup = SimpleNamespace(get_job={'own': own, 'other': other}.get)
                with patch.dict(sys.modules, {'cron.jobs': lookup}):
                    references = ['own', 'self']
                    self.assertEqual(native.cron_arguments({'action': 'create', 'context_from': references})
                                     ['context_from'], references)
                    with self.assertRaises(ValueError):
                        native.cron_arguments({'action': 'create', 'context_from': ['other']})
                with self.assertRaises(ValueError):
                    native.cron_arguments({'action': 'run', 'job_id': 'own'})
                for job, allowed in ((own, True), (other, False)):
                    module = SimpleNamespace(resolve_job_ref=lambda _ref, value=job: value)
                    with patch.dict(sys.modules, {'cron.jobs': module}):
                        if allowed:
                            updated = native.cron_arguments({'action': 'update', 'job_id': 'job',
                                                             'deliver': 'whatsapp:other'})
                            self.assertEqual(updated['job_id'], 'canonical-own-id')
                            self.assertIsNone(updated['deliver'])
                        else:
                            with self.assertRaises(ValueError):
                                native.cron_arguments({'action': 'pause', 'job_id': 'job'})
        finally:
            native.PRIVATE_ROUTE.reset(route_token)
        self.assertEqual(native.filter_cron_jobs([own, other]), [own, other])


class NativeCronDeliveryTests(unittest.IsolatedAsyncioTestCase):
    @patch.dict('os.environ', {'DOERS_WHATSAPP_NATIVE_PRIVATE': '1'})
    async def test_bridge_uses_cron_ticket_only_inside_matching_origin_scope(self):
        calls = []

        class Response:
            async def __aenter__(self):
                return SimpleNamespace(status=200)

            async def __aexit__(self, *_args):
                return False

        class Session:
            def post(self, url, **kwargs):
                calls.append((url, kwargs))
                return Response()

        adapter = SimpleNamespace(_http_session=Session(), _bridge_url=lambda path: '/' + path)
        job = {'origin': {'platform': 'whatsapp', 'chat_id': CHAT, 'user_id': CHAT}}
        aiohttp = SimpleNamespace(ClientTimeout=lambda **kwargs: kwargs)
        with patch.dict(sys.modules, {'aiohttp': aiohttp}), patch.object(
                native, 'request', return_value={'ticket': 'cron-ticket'}) as request:
            with native.cron_delivery_route(job, 'whatsapp', CHAT):
                async with native.bridge_post(adapter, 'send', 5, json={'chatId': CHAT, 'message': 'feito'}):
                    pass
            request.assert_called_once_with('cron_ticket', CHAT, CHAT, kind='message')
        self.assertEqual(calls[0][1]['json']['doersTicket'], 'cron-ticket')

        with patch.dict(sys.modules, {'aiohttp': aiohttp}), self.assertRaises(PermissionError):
            async with native.bridge_post(adapter, 'send', 5, json={'chatId': CHAT, 'message': 'negado'}):
                pass


if __name__ == '__main__':
    unittest.main()
