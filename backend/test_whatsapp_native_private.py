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
    def test_cron_worker_keeps_native_tools_and_adds_connected_reads_only(self):
        job = {'origin': {'platform': 'whatsapp', 'chat_id': CHAT, 'user_id': CHAT}}
        token = native.enter_cron_job(job)
        try:
            with patch.object(native, 'request', return_value={
                    'tools': ['gmail_search_messages', 'clickup_list_due_list_tasks', 'clickup_prepare_task']}), patch.object(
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
