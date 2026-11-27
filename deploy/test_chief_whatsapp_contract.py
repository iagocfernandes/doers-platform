import ast
import asyncio
import hashlib
import os
from contextvars import copy_context
from pathlib import Path
from types import SimpleNamespace
import unittest

from backend.operations import BrokerError
from deploy.fixtures.chief_whatsapp_contract import Binding, CONTEXT, NativeTurns, Peer, PREFIX, READ, Relay, TOOLS


SENDER = '15551234567@s.whatsapp.net'
CONTACT = '15557654321@s.whatsapp.net'
LID = '12345678901234@lid'
SESSION = 'same-native-whatsapp-session'
READ_TOOL = 'googlecalendar_list_events'
WRITE_TOOL = 'gmail_send_message'
NATIVE = ['hermes-whatsapp', 'skills', 'notion', 'fazenda-lagoa']
SOURCE_PINS = {
    'run_turn.py': '32de792e49dbe085fca9ce17cf75e522a7ef67dcc375bd465e274127f089e333',
    'run_turn_runner.py': 'ab1a4084010065779f40ce7100c2f9a1e0983fc2ec5f701027d551112d37340c',
    'session_execution.py': 'd3ff9ef1f0227075b01da3360cf89ead0a63659a0722d4248f1d821a2091342e',
    'run_agent_cache.py': 'dc849e24047f906ae5457ef403cd7ec520f9483b1f6949f21a1ead94ce91193e',
}


def inbound(message, *, chat=SENDER, sender=SENDER, profile=None, **changes):
    source = SimpleNamespace(
        platform=SimpleNamespace(value='whatsapp'), chat_type='dm', profile=profile,
        chat_id=chat, user_id=sender, is_bot=False,
    )
    raw = dict(chatId=chat, senderId=sender, messageId=message, isGroup=False, fromOwner=False)
    return SimpleNamespace(source=source, raw_message=raw, message_id=message, internal=False,
                           text='Quais são meus próximos compromissos?', **changes)


class AccountBroker:
    """C's capability oracle in the fixture. It rechecks consent at execution."""

    def __init__(self):
        self.connected = set()
        self.calls = []
        self.coverage = 'confirmed'

    def request(self, operation, organization, agent, *, profile_id, actor_id, context, **fields):
        key = Binding(organization, agent, profile_id, actor_id)
        self.calls.append((operation, key, context, fields))
        if operation == TOOLS:
            names = [READ_TOOL, WRITE_TOOL] if key in self.connected else []
            return {'tools': names, 'coverage': self.coverage}
        if operation == READ and key in self.connected:
            return {'events': []}
        raise BrokerError('integration_authorization_required', 403)


class WhatsAppTurnContractTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.owner = Binding('doers', 'steve-original', 'default', 'consented-owner')
        self.named = Binding('doers', 'steve-original', 'specialist', 'consented-owner')
        self.routes = {('default', SENDER, SENDER): self.owner}
        self.gateway = Peer(999, 4001, 52_000)
        self.settings = AccountBroker()
        self.relay = Relay(lambda: self.gateway, lambda *source: self.routes.get(source), self.settings, [READ_TOOL])
        self.turns = NativeTurns(lambda *args, **kwargs: self.relay.request(self.gateway, *args, **kwargs))

    def native_accept(self, event, session=SESSION):
        # The installed _handle_message_with_agent owns this bracket after
        # native admission. Both tool discovery and execution use the same ID.
        return self.turns.from_admitted_event(event, event.source, session)

    async def test_existing_private_conversation_rereads_consent_each_message(self):
        with self.native_accept(inbound('message-1')):
            self.assertEqual(self.turns.toolsets(NATIVE, SESSION, 'message-1'), NATIVE)

        self.settings.connected.add(self.owner)
        with self.native_accept(inbound('message-2')):
            expected = NATIVE + [PREFIX + READ_TOOL]
            self.assertEqual(await asyncio.to_thread(self.turns.toolsets, NATIVE, SESSION, 'message-2'), expected)
            self.assertEqual(await asyncio.to_thread(
                self.turns.execute, PREFIX + READ_TOOL, {}, session=SESSION, inbound_message='message-2'),
                {'events': []})
            self.assertEqual(self.settings.calls[-1][:3], (READ, self.owner, CONTEXT))
            self.settings.connected.remove(self.owner)
            with self.assertRaises(BrokerError) as denied:
                self.turns.execute(PREFIX + READ_TOOL, {}, session=SESSION, inbound_message='message-2')
            self.assertEqual(denied.exception.code, 'integration_authorization_required')

        with self.native_accept(inbound('message-3')):
            self.assertEqual(self.turns.toolsets(expected, SESSION, 'message-3'), NATIVE)
        self.assertEqual(self.settings.calls[-1][:3], (TOOLS, self.owner, CONTEXT))
        self.assertEqual(NATIVE, ['hermes-whatsapp', 'skills', 'notion', 'fazenda-lagoa'])

    async def test_profile_and_explicit_lid_pair_do_not_inherit_the_owners_consent(self):
        self.settings.connected.add(self.owner)
        for event in (inbound('other-person', chat=CONTACT, sender=CONTACT),
                      inbound('named-profile', profile='specialist'),
                      inbound('unbound-lid', chat=LID),
                      inbound('ambiguous-lid', chat=LID, sender=LID),
                      inbound('different-pn-chat', chat=CONTACT)):
            with self.native_accept(event):
                self.assertEqual(self.turns.toolsets(NATIVE, SESSION, event.message_id), NATIVE)
        self.assertEqual(self.settings.calls, [])

        self.routes['specialist', LID, SENDER] = self.named
        self.settings.connected.add(self.named)
        event = inbound('named-lid', chat=LID, profile='specialist')
        with self.native_accept(event):
            self.assertIn(PREFIX + READ_TOOL, self.turns.toolsets(NATIVE, SESSION, event.message_id))
            del self.routes['specialist', LID, SENDER]
            with self.assertRaises(BrokerError) as denied:
                self.turns.execute(PREFIX + READ_TOOL, {}, session=SESSION, inbound_message=event.message_id)
            self.assertEqual(denied.exception.code, 'integration_access_denied')
        self.assertEqual(self.settings.calls[-1][:3], (TOOLS, self.named, CONTEXT))

    async def test_internal_group_replay_and_bridge_mismatch_never_project_tools(self):
        for key, value in (('isGroup', True), ('fromOwner', True), ('fromMe', True), ('senderId', CONTACT),
                           ('messageId', 'not-this-turn')):
            event = inbound('native-id')
            event.raw_message[key] = value
            with self.native_accept(event):
                self.assertEqual(self.turns.toolsets(NATIVE, SESSION, event.message_id), NATIVE)
        for attr, value in (('internal', True), ('raw_message', None)):
            event = inbound('no-witness')
            setattr(event, attr, value)
            with self.native_accept(event):
                self.assertEqual(self.turns.toolsets(NATIVE, SESSION, event.message_id), NATIVE)
        with self.native_accept(inbound('only-this-message')):
            self.assertEqual(self.turns.toolsets(NATIVE, SESSION, 'other-message'), NATIVE)
            self.assertEqual(self.turns.toolsets(NATIVE, 'another-private', 'only-this-message'), NATIVE)
        self.assertEqual(self.settings.calls, [])

    async def test_same_uid_terminal_and_expired_turn_context_cannot_execute(self):
        self.settings.connected.add(self.owner)
        with self.native_accept(inbound('real-message')):
            snapshot = copy_context()
            witness = self.turns.active.get().message
            for peer in (Peer(999, 4002, 52_001), Peer(999, 4001, 52_001), Peer(1000, 4001, 52_000)):
                with self.assertRaises(BrokerError) as denied:
                    self.relay.request(peer, witness, READ, tool_name=READ_TOOL, arguments={})
                self.assertEqual(denied.exception.code, 'integration_access_denied')
        with self.assertRaises(BrokerError):
            snapshot.run(self.turns.execute, PREFIX + READ_TOOL, {}, session=SESSION, inbound_message='real-message')
        self.assertEqual(self.settings.calls, [])

    async def test_unavailable_inventory_preserves_native_tools_and_writes_stay_gated(self):
        self.settings.connected.add(self.owner)
        with self.native_accept(inbound('scope-check')):
            self.assertIsNone(self.turns.toolsets(None, SESSION, 'scope-check'))
            self.settings.coverage = 'unavailable'
            self.assertEqual(self.turns.toolsets(NATIVE, SESSION, 'scope-check'), NATIVE)
            with self.assertRaises(BrokerError) as denied:
                self.turns.execute(PREFIX + WRITE_TOOL, {}, session=SESSION, inbound_message='scope-check')
            self.assertEqual(denied.exception.code, 'integration_context_unsupported')
            with self.assertRaises(BrokerError):
                message = self.turns.active.get().message
                self.relay.request(self.gateway, message, READ, tool_name=READ_TOOL, arguments={}, actor_id='forged')
        self.assertEqual(len(self.settings.calls), 1)

    @unittest.skipUnless(os.getenv('DOERS_CHIEF_HERMES_SOURCE'), 'requires local capture of the original Hermes source')
    async def test_original_native_dispatch_call_supplies_the_inbound_witness(self):
        directory = Path(os.environ['DOERS_CHIEF_HERMES_SOURCE'])
        sources = {}
        for name, digest in SOURCE_PINS.items():
            original = (directory / name).read_bytes()
            self.assertEqual(hashlib.sha256(original).hexdigest(), digest, name)
            sources[name] = ast.parse(original, filename=name)
        entry, = [node for node in ast.walk(sources['run_turn.py'])
                  if isinstance(node, ast.AsyncFunctionDef) and node.name == '_handle_message_with_agent']
        dispatch, = [node for node in ast.walk(entry) if isinstance(node, ast.Assign)
                     and isinstance(node.value, ast.Await) and isinstance(node.value.value, ast.Call)
                     and ast.unparse(node.value.value.func) == 'self._run_agent']
        self.assertIn('inbound_message_id', {arg.arg for arg in dispatch.value.value.keywords})
        office_hook, = [node for node in ast.walk(sources['run_turn_runner.py']) if isinstance(node, ast.If)
                        and ast.unparse(node.test) == 'api is not None and room is None'
                        and 'add_connected_toolsets' in ast.unparse(node)]
        cache_call, = [node for node in ast.walk(sources['session_execution.py']) if isinstance(node, ast.Call)
                        and ast.unparse(node.func) == 'runner._agent_config_signature']
        self.assertIn('ctx.enabled_toolsets', [ast.unparse(arg) for arg in cache_call.args])
        signature, = [node for node in ast.walk(sources['run_agent_cache.py']) if isinstance(node, ast.FunctionDef)
                      and node.name == '_agent_config_signature']
        signature.decorator_list = []

        # Compile the exact installed dispatch call and Office hook in memory.
        # Replace model/runtime with a fixture, and bracket only these two seams.
        bracket = ast.parse("""
async def dispatch_fixture(self, event, prepared):
    history, message_text = [], event.text
    _turn_source = event.source
    _run_start_session_id = session_key = session
    _turn_channel_prompt = ''
    run_generation = 1
    with turns.from_admitted_event(event, _turn_source, _run_start_session_id):
        pass
    return agent_result
""")
        bracket.body[0].body[-2].body = [dispatch]
        projection = ast.parse("""
def projection_fixture(ctx, api=None, room=None, platform_key='whatsapp'):
    pass
    return ctx.enabled_toolsets
""")
        office_hook.orelse = ast.parse("""
if api is None and room is None and platform_key == 'whatsapp':
    ctx.enabled_toolsets = turns.toolsets(ctx.enabled_toolsets, ctx.session_id, ctx.inbound_message_id)
""").body
        projection.body[0].body[0] = office_hook
        scope = {'session': SESSION, 'turns': self.turns, 'persisted_user_metadata_for_event': lambda _: {},
                 'reply_expected_metadata': lambda _: {}, 'diagnostic_metadata': lambda _: {}}
        for module in (bracket, projection, ast.Module(body=[signature], type_ignores=[])):
            exec(compile(ast.fix_missing_locations(module), '<pinned Hermes fixture>', 'exec'), scope)
        async def run_agent(**values):
            self.assertEqual(values['session_id'], SESSION)
            self.assertEqual(values['inbound_message_id'], event.message_id)
            return scope['projection_fixture'](SimpleNamespace(
                enabled_toolsets=NATIVE, session_id=values['session_id'], inbound_message_id=values['inbound_message_id']))

        prepared = SimpleNamespace(**{name: None for name in ('context_prompt', 'title_user_message',
            'persist_user_message', 'persist_user_timestamp', 'persist_user_display_kind', 'persistence_owner')})
        runner = SimpleNamespace(_run_agent=run_agent, _reply_anchor_for_event=lambda item: item.message_id)
        cache_keys = []
        for index, connected in enumerate((False, True, False)):
            self.settings.connected = {self.owner} if connected else set()
            event = inbound(f'captured-callsite-{index}', reply_expected=True, message_type='text')
            tools = await scope['dispatch_fixture'](runner, event, prepared)
            self.assertEqual(tools, NATIVE + ([PREFIX + READ_TOOL] if connected else []))
            cache_keys.append(scope['_agent_config_signature']('fixture-model', {}, tools, ''))
        self.assertNotEqual(cache_keys[0], cache_keys[1])
        self.assertEqual(cache_keys[0], cache_keys[2])
        self.assertEqual(self.settings.calls[-1][:3], (TOOLS, self.owner, CONTEXT))


if __name__ == '__main__':
    unittest.main()
