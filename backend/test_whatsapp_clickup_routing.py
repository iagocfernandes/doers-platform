import json
from contextvars import copy_context
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from backend import whatsapp_native_private as native
from backend.whatsapp_clickup_routing import browser_block, integration_guidance


CHAT = '5511999990000@s.whatsapp.net'
SOURCE = SimpleNamespace(chat_type='dm', profile='default', chat_id=CHAT, user_id=CHAT)
DETAIL = 'clickup_read_task'
WRITER = 'clickup_prepare_task_update'
BROWSER = {'code': "browser.open('https://app.clickup.com/t/task42')"}
SESSION = {
    'HERMES_SESSION_PLATFORM': 'whatsapp',
    'HERMES_SESSION_CHAT_TYPE': 'dm',
    'HERMES_SESSION_CHAT_ID': CHAT,
    'HERMES_SESSION_ACTOR_ID': CHAT,
    'HERMES_SESSION_MESSAGE_ID': 'message-42',
}


@patch.dict('os.environ', {'DOERS_WHATSAPP_NATIVE_PRIVATE': '1'})
class ClickUpRoutingTests(unittest.TestCase):
    def route(self, text=''):
        return native.delivery_route({
            'doersNativePrivate': True, 'chatId': CHAT, 'senderId': CHAT, 'body': text,
        })

    def inventory(self, message, connected=True):
        tools = [DETAIL, WRITER, 'clickup_list_due_list_tasks'] if connected else []
        with patch.object(native, 'request', return_value={'tools': tools}) as api, patch.object(
                native, '_register', side_effect=lambda name: name):
            native.toolsets(SOURCE, message, ['browser-use', 'terminal'])
        return api

    def execute(self, name, result):
        session = SimpleNamespace(get_session_env=SESSION.get)
        with patch.dict(sys.modules, {'gateway.session_context': session}), patch.object(
                native, 'request', return_value=result):
            return json.loads(native._execute(name, {'task_id': 'task42'}))

    def test_transcribed_request_uses_connector_and_complete_read_keeps_browser_closed(self):
        with self.route():
            api = self.inventory('Confere os compromissos de amanhã na minha agenda.')
            api.assert_called_once_with('read_tools', CHAT, CHAT, preferred_toolkit='clickup')
            self.assertIn('integração direta', integration_guidance())
            self.assertIn('integração direta', browser_block({}))
            self.execute(DETAIL, {'task': {'description': 'Acessos', 'markdown_description': '**Acessos**'}})
            self.assertIn('integração direta', browser_block(BROWSER))
        self.assertIsNone(browser_block(BROWSER))
        self.assertEqual(integration_guidance(), '')

    def test_failed_and_incomplete_reads_allow_fallback_in_the_same_turn(self):
        fallback_results = (
            {'error': 'Falha', 'code': 'integration_upstream_unavailable'},
            {'task': {'description': 'Trecho'}, 'truncated': True},
            {'task': {'description': None, 'markdown_description': None}},
        )
        for result in fallback_results:
            with self.subTest(result=result), self.route('Leia o card do ClickUp'):
                self.inventory('Leia o card do ClickUp')
                self.assertIsNotNone(browser_block(BROWSER))
                copy_context().run(self.execute, DETAIL, result)
                self.assertIsNone(copy_context().run(browser_block, BROWSER))
                self.execute(DETAIL, {'task': {'description': 'Completa'}})
                self.assertIsNotNone(browser_block(BROWSER))

    def test_unconfirmed_write_stops_browser_retry_even_when_opening_was_requested(self):
        message = 'Use o navegador para editar o card do ClickUp'
        with self.route(message):
            self.inventory(message)
            self.assertIsNone(browser_block(BROWSER))
            self.execute(WRITER, {'error': 'Não confirmado', 'code': 'clickup_write_unconfirmed'})
            self.assertIn('não confirmou', browser_block(BROWSER))

    def test_browser_stays_available_for_clickup_inbox_and_other_sites(self):
        message = 'Olhe as menções na caixa de entrada do ClickUp'
        with self.route(message):
            self.inventory(message)
            self.assertIsNone(browser_block(BROWSER))
        message = 'Consulte minha agenda do ClickUp e leia a página https://example.org'
        with self.route(message):
            self.inventory(message)
            self.assertIsNone(browser_block({'url': 'https://example.org'}))
            self.assertIsNotNone(browser_block(BROWSER))
        message = 'Consulte a caixa de entrada do Gmail e o card do ClickUp'
        with self.route(message):
            self.inventory(message)
            self.assertIsNotNone(browser_block(BROWSER))

    def test_no_connector_allows_a_read_fallback_and_keeps_writes_in_the_connector(self):
        for text, can_open in (('Leia o card no ClickUp', True), ('Crie a tarefa no ClickUp', False)):
            with self.subTest(text=text), self.route(text):
                self.inventory(text, connected=False)
                self.assertEqual(browser_block(BROWSER) is None, can_open)

    def test_an_explicit_clickup_browser_target_covers_short_followups(self):
        with self.route('E esse?'):
            self.inventory('E esse?')
            self.assertIsNotNone(browser_block(BROWSER))
            self.assertIsNone(browser_block({'url': 'https://developer.clickup.com/reference/gettask'}))

    def test_optional_browser_still_waits_for_the_clickup_connector(self):
        message = 'Use o navegador se precisar para ler esse card do ClickUp'
        with self.route(message):
            self.inventory(message)
            self.assertIsNotNone(browser_block(BROWSER))
            self.execute(DETAIL, {})
            self.assertIsNone(browser_block(BROWSER))


if __name__ == '__main__':
    unittest.main()
