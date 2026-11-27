import asyncio
from contextlib import nullcontext
from contextvars import copy_context
import json
from pathlib import Path
import socket
import tempfile
from threading import Thread
from types import ModuleType, SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch
from uuid import uuid4

from deploy.chief_whatsapp import doers_chief_whatsapp as native


PHONE = '15550102030@s.whatsapp.net'
LID = '12345678901@lid'
READ = 'gmail_search_messages'
TOOL = native.PREFIX + READ
SESSION = 'synthetic-native-session'
BASE = ['hermes-whatsapp', 'terminal', 'skills', 'native_notion']
DEFINITION = {'description': 'Read Gmail', 'parameters': {'type': 'object'}}


def event_fixture(identifier, *, chat=PHONE, sender=PHONE, profile='', **flags):
    source = SimpleNamespace(platform='whatsapp', chat_type='dm', chat_id=chat, user_id=sender, profile=profile)
    witness = {'chatId': chat, 'senderId': sender, 'messageId': identifier, 'isGroup': False, 'fromOwner': False,
               'readReceiptKey': {'remoteJid': chat, 'id': identifier, 'fromMe': False}}
    return SimpleNamespace(message_id=identifier, source=source, internal=False, raw_message=witness, **flags), source


class NativeTests(IsolatedAsyncioTestCase):
    def setUp(self):
        self.values = {
            'HERMES_SESSION_PLATFORM': 'whatsapp', 'HERMES_SESSION_ID': SESSION, 'HERMES_SESSION_PROFILE': '',
            'HERMES_SESSION_CHAT_ID': PHONE, 'HERMES_SESSION_USER_ID': PHONE, 'HERMES_SESSION_ACTOR_ID': PHONE,
        }
        self.registry = {}
        self.calls = []
        self.connected = False
        self.delegated = False
        session = ModuleType('gateway.session_context')
        session.get_session_env = lambda name: self.values.get(name, '')
        delegation = ModuleType('agent.delegation_context')
        delegation.is_delegated_child_context = lambda: self.delegated
        registry = ModuleType('tools.registry')
        registry.no_cache_check_fn = lambda check: check
        registry.registry = SimpleNamespace(register=self.register, current_scope_key=lambda: '/hermes-fixture')
        for patcher in (
                patch.dict('sys.modules', {'gateway.session_context': session, 'tools.registry': registry,
                                           'agent.delegation_context': delegation}),
                patch.object(native, 'read_catalog', return_value={READ: DEFINITION}),
                patch.object(native, '_REGISTERED', set()),
                patch.object(native, '_gateway_request', side_effect=self.request)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def register(self, name, toolset, schema, handler, *, scope, check_fn, **_):
        self.assertEqual((name, toolset, schema['name']), (TOOL,) * 3)
        self.assertEqual(scope, '/hermes-fixture')
        self.tool_available = check_fn
        self.assertNotIn(name, self.registry)
        self.registry[name] = handler

    def request(self, witness, action, **fields):
        self.calls.append((witness, action, fields))
        if action == native.TOOLS:
            return {'tools': [READ, 'gmail_send'] if self.connected else [], 'coverage': 'confirmed'}
        if not self.connected:
            raise native.RelayError('integration_access_denied', 403)
        return {'messages': [{'subject': 'synthetic'}]}

    async def test_same_session_grant_and_revocation_keep_native_tools_and_gate_cached_handler(self):
        first, source = event_fixture('msg-one')
        with native.admitted(first, source, SESSION):
            self.assertEqual(await asyncio.to_thread(native.add_toolsets, BASE, SESSION, first.message_id), BASE)
        self.connected = True
        second, source = event_fixture('msg-two')
        with native.admitted(second, source, SESSION):
            self.assertEqual(await asyncio.to_thread(native.add_toolsets, BASE, SESSION, second.message_id), BASE + [TOOL])
            handler = self.registry[TOOL]
            self.assertEqual(native.filter_tool_names({'terminal', TOOL}, None), {'terminal'})
            self.assertEqual(native.filter_tool_names({'terminal', TOOL}, [TOOL]), {'terminal', TOOL})
            self.assertTrue(self.tool_available())
            self.assertIn('messages', json.loads(await asyncio.to_thread(handler, {'consulta': 'fixture'})))
            self.connected = False
            self.assertEqual(json.loads(handler({'consulta': 'fixture'})), {'error': native.UNAVAILABLE})
            expired = copy_context()
        calls_before = len(self.calls)
        self.assertIn('error', json.loads(expired.run(handler, {'consulta': 'fixture'})))
        self.assertFalse(expired.run(self.tool_available))
        self.assertEqual(len(self.calls), calls_before)
        third, source = event_fixture('msg-three')
        with native.admitted(third, source, SESSION):
            self.assertEqual(native.add_toolsets(BASE + [TOOL], SESSION, third.message_id), BASE)
            self.assertIn('error', json.loads(handler({'consulta': 'fixture'})))
        self.assertEqual([request[0].message for request in self.calls],
                         ['msg-one', 'msg-two', 'msg-two', 'msg-two', 'msg-three'])

    async def test_group_alt_profile_replay_owner_echo_and_forged_witness_do_not_contact_relay(self):
        for mode in ('group', 'profile', 'replay', 'self_authored', 'native_echo', 'sender', 'pinned', 'wrong_inbound'):
            with self.subTest(mode=mode):
                event, source = event_fixture('msg', profile='secondary' if mode == 'profile' else '')
                if mode == 'group':
                    source.chat_type = 'group'
                    event.raw_message['isGroup'] = True
                if mode == 'replay':
                    event.raw_message = None
                if mode == 'self_authored':
                    event.raw_message['fromOwner'] = True
                if mode == 'native_echo':
                    event.raw_message['readReceiptKey']['fromMe'] = True
                if mode == 'sender':
                    event.raw_message['senderId'] = LID
                if mode == 'pinned':
                    event.inherit_channel_pin = True
                with native.admitted(event, source, SESSION):
                    self.assertEqual(native.add_toolsets(BASE, SESSION, 'not-msg' if mode == 'wrong_inbound' else 'msg'), BASE)
        self.assertEqual(self.calls, [])

    async def test_unavailable_and_malformed_relay_preserve_native_tools(self):
        event, source = event_fixture('msg')
        with native.admitted(event, source, SESSION):
            for response in ({'tools': [READ], 'coverage': 'unavailable'}, native.RelayError(),
                             {'tools': [READ, READ], 'coverage': 'confirmed'}):
                options = {'side_effect': response} if isinstance(response, Exception) else {'return_value': response}
                with patch.object(native, '_gateway_request', **options):
                    self.assertEqual(native.add_toolsets(BASE, SESSION, 'msg'), BASE)
            self.assertIsNone(native.add_toolsets(None, SESSION, 'msg'))

    async def test_same_chat_turn_with_erased_actor_is_denied_even_after_discovery(self):
        self.connected = True
        event, source = event_fixture('msg', chat=LID, sender=LID)
        for name in ('CHAT_ID', 'USER_ID', 'ACTOR_ID'):
            self.values[f'HERMES_SESSION_{name}'] = LID
        with native.admitted(event, source, SESSION):
            self.assertEqual(native.add_toolsets(BASE, SESSION, 'msg'), BASE + [TOOL])
            self.values['HERMES_SESSION_ACTOR_ID'] = ''
            self.assertIn('error', json.loads(self.registry[TOOL]({'consulta': 'fixture'})))
        self.assertEqual(len(self.calls), 1)

    async def test_registered_tool_cannot_appear_or_run_in_a_delegated_child(self):
        self.connected = True
        event, source = event_fixture('msg')
        with native.admitted(event, source, SESSION):
            self.assertEqual(native.add_toolsets(BASE, SESSION, 'msg'), BASE + [TOOL])
            self.delegated = True
            self.assertEqual(native.filter_tool_names({'terminal', TOOL}, [TOOL]), {'terminal'})
            self.assertIn('error', json.loads(self.registry[TOOL]({'consulta': 'fixture'})))
            self.delegated = False
            self.assertIn('error', json.loads(self.registry[TOOL]({'consulta': 'fixture'}, session_id='other')))
        self.assertEqual(native.filter_tool_names({'terminal', TOOL}, [TOOL]), {'terminal'})
        self.assertEqual(len(self.calls), 1)


class TransportTests(TestCase):
    def test_request_wire_and_small_body_bound(self):
        abstract = hasattr(socket, 'SO_PEERCRED')
        directory = nullcontext() if abstract else tempfile.TemporaryDirectory(dir='/tmp')
        with directory as root, socket.socket(socket.AF_UNIX) as listener:
            path = '\0doers-chief-whatsapp-test-' + uuid4().hex if abstract else str(Path(root) / 'relay.sock')
            frames = []
            listener.bind(path)
            listener.listen(1)

            def exchange():
                with listener.accept()[0] as connection, connection.makefile('rb') as source:
                    frames.append(json.loads(source.readline()))
                    connection.sendall(b'{"data":{"tools":[],"coverage":"confirmed"}}\n')

            worker = Thread(target=exchange, daemon=True)
            worker.start()
            self.assertEqual(native.request_unix(path, {'operation': native.TOOLS}, 1)['coverage'], 'confirmed')
            worker.join(2)
            self.assertEqual(frames, [{'operation': native.TOOLS}])
            with self.assertRaises(native.RelayError) as error:
                native.request_unix(path, {'payload': 'a' * native.MAX_REQUEST}, 1)
            self.assertEqual(error.exception.status, 400)
