"""Hermes registered handlers -> Office socket/session -> registry -> chat socket.

Only Hermes' registration/session APIs and the onboarding RPC are fixtures. Both
Unix dispatchers, Office sessions, Communication transport and SQLite are real.
"""
import base64
from contextlib import contextmanager
import json
import os
import socketserver
import sys
from threading import Event, Thread
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx

from backend import test_communication_transport as communication
from backend.broker import serve
from backend.office_actions import OfficeActions
from backend.office_connected_tools import (
    CHAT_EXECUTE, OfficeConnectedTools, OfficeToolClient, _register, add_connected_toolsets,
)
from backend.operations import BrokerError
from backend.platform import Settings
from backend.tool_providers.base import ProviderPermissionDenied, ProviderUnavailable
from backend.tool_providers.chat_runtime import ToolRuntimeAuthority, chat_runtime


ORG, FIRST, SECOND, ACTOR = communication.ORG, communication.BINDING, communication.SECOND, communication.HUMAN


class ChatHermesRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.fixture = communication.CommunicationTransportTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.database = self.fixture.root / 'office.db'
        # The profile is deliberately present only in the second binding.
        self.office = OfficeActions({'bindings': [
            {'organization_id': ORG, 'agent_id': FIRST, 'profiles': ['default']},
            {'organization_id': ORG, 'agent_id': SECOND, 'profiles': ['default', 'editorial']},
        ]}, self.database, native=Mock())
        self.addCleanup(self.office.db.close)
        self.role, self.preferences, self.reply = 'operator', [], None
        claims = {'role': 'doers_tool_runtime', 'organization_id': ORG, 'agent_id': SECOND}
        payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip('=')
        self.token = 'fixture.' + payload + '.signature'
        self.transport = httpx.MockTransport(self.rpc)
        self.authority = ToolRuntimeAuthority(
            Settings(mode='supabase', supabase_url='https://fixture.invalid', supabase_key='sb_publishable_fixture_key'),
            self.token, self.office.bindings, transport=self.transport)
        self.tools = OfficeConnectedTools(self.database, lambda *_: None,
                                          chat_authority=self.authority, chat_client=self.fixture.client)
        conversation = self.office.create((ORG, SECOND, ACTOR), {
            'kind': 'chat', 'profile_ids': ['editorial'], 'message': 'Liste minhas conversas',
            'idempotency_key': str(uuid4()),
        })['conversation_id']
        row = self.office.db.execute('SELECT id,native_session FROM office_runs WHERE conversation=?', (conversation,)).fetchone()
        self.run, self.session = row['id'], row['native_session']
        self.office.db.execute('UPDATE office_runs SET attempts=1 WHERE id=?', (self.run,))
        _register.cache_clear()
        self.addCleanup(_register.cache_clear)

    def rpc(self, request):
        self.assertEqual(request.url.path, '/rest/v1/rpc/resolve_organization_tool_runtime')
        self.assertEqual(request.method, 'POST')
        self.assertEqual(json.loads(request.content), {
            'p_organization_id': ORG, 'p_agent_id': SECOND, 'p_actor_id': ACTOR,
        })
        if self.reply is not None:
            return self.reply
        result = None if self.role is None else dict(organization_id=ORG, agent_id=SECOND,
                    actor_id=ACTOR, role=self.role, preferences=self.preferences)
        return httpx.Response(200, content=json.dumps(result).encode())

    @contextmanager
    def runtime(self):
        path = str(self.fixture.root / 'tools.sock')
        ready = Event()
        servers = []

        class FixtureServer(socketserver.UnixStreamServer):
            def serve_forever(self):
                servers.append(self)
                ready.set()
                super().serve_forever(poll_interval=0.01)

        registry = Mock()
        env = {'HERMES_SESSION_PROFILE': 'editorial', 'HERMES_SESSION_PLATFORM': 'api_server'}
        with (patch('backend.broker.socketserver.UnixStreamServer', FixtureServer),
              patch.dict(os.environ, {'DOERS_OFFICE_TOOLS_SOCKET': path}),
              patch.dict(sys.modules, {'tools.registry': SimpleNamespace(registry=registry),
                  'gateway.session_context': SimpleNamespace(get_session_env=lambda key, default: env.get(key, default))})):
            thread = Thread(target=serve, args=(self.tools, path, os.geteuid()), daemon=True)
            thread.start()
            self.assertTrue(ready.wait(2))
            try:
                enabled = add_connected_toolsets(['terminal'], self.session)
                handlers = {call.args[0]: call.args[3] for call in registry.register.call_args_list}
                yield enabled, handlers, env, OfficeToolClient(path)
            finally:
                servers[0].shutdown()
                thread.join(timeout=2)
                self.assertFalse(thread.is_alive())

    def test_registered_hermes_handler_reads_second_binding_profile_through_both_sockets(self):
        with self.fixture.listener(), self.runtime() as (enabled, handlers, _, _client):
            self.assertIn('doers_connected_read_doers_chat_list_channels', enabled)
            result = json.loads(handlers['doers_chat_list_channels']({}, session_id=self.session))
            self.assertEqual((result['organization_id'], result['agent_id'], result['profile_id']), (ORG, SECOND, 'editorial'))
            self.assertIn('privado', [item['id'] for item in result['data']['items']])
            versions = result['write_preconditions']
            self.assertEqual(versions['collection']['id'], ORG)
            self.assertEqual(versions['destinations']['geral']['conversation'], {'id': 'geral', 'revision': 7})
            message = json.loads(handlers['doers_chat_read_messages']({'channel_id': 'privado'}, task_id=self.session))
            self.assertEqual([row['id'] for row in message['data']['items']], ['privada'])
            roster = json.loads(handlers['doers_chat_query']({
                'operation': 'members.list', 'target': {'conversation_id': 'direta'},
            }, session_id=self.session))
            self.assertEqual({row['binding_id'] for row in roster['data']['items']}, {FIRST, SECOND})
            self.assertEqual(roster['write_preconditions']['roster']['id'], 'direta')

    def test_selected_external_without_verified_connection_never_reaches_native(self):
        with self.fixture.listener(), self.runtime() as (_, handlers, _, _client):
            self.preferences = [dict(organization_id=ORG, kind='communication', provider='slack',
                                    config={}, connection_ref=None, verified_at=None)]
            with patch.object(self.fixture.client, 'request', wraps=self.fixture.client.request) as native:
                result = json.loads(handlers['doers_chat_list_channels']({}, session_id=self.session))
                self.assertEqual(result['code'], 'tool_provider_not_connected')
                self.assertIn('Conecte e verifique', result['error'])
                native.assert_not_called()

    def test_session_profile_platform_and_model_identity_overrides_are_rejected(self):
        with self.fixture.listener(), self.runtime() as (_, handlers, env, client):
            call = handlers['doers_chat_list_channels']
            with patch.object(self.fixture.client, 'request', wraps=self.fixture.client.request) as native:
                result = json.loads(call({'profile_id': 'default'}, session_id=self.session))
                self.assertEqual(result['code'], 'invalid_request')
                for profile in ('default', 'missing', ''):
                    env['HERMES_SESSION_PROFILE'] = profile
                    self.assertIn('error', json.loads(call({}, session_id=self.session)))
                env['HERMES_SESSION_PROFILE'] = 'editorial'
                env['HERMES_SESSION_PLATFORM'] = 'whatsapp'
                self.assertIn('error', json.loads(call({}, session_id=self.session)))
                with self.assertRaises(BrokerError):
                    client.request(CHAT_EXECUTE, ORG, SECOND, session_id=self.session,
                                   profile_id='editorial', tool_name='doers_chat_list_channels', arguments={})
                native.assert_not_called()

    def test_finished_run_revoked_membership_and_binding_cannot_dispatch(self):
        with self.fixture.listener(), self.runtime() as (_, handlers, _, _client):
            call = handlers['doers_chat_list_channels']
            self.role = None
            self.assertEqual(json.loads(call({}, session_id=self.session))['code'], 'tool_provider_permission_denied')
            self.role = 'operator'
            self.office.bindings[(ORG, SECOND)] = frozenset(['default'])
            self.assertEqual(json.loads(call({}, session_id=self.session))['code'], 'tool_provider_permission_denied')
            self.office.bindings[(ORG, SECOND)] = frozenset(['default', 'editorial'])
            self.office.db.execute("UPDATE office_runs SET status='completed' WHERE id=?", (self.run,))
            self.assertEqual(json.loads(call({}, session_id=self.session))['code'], 'not_found')

    def test_authority_refuses_cross_binding_profile_and_invalid_response_without_native_default(self):
        with self.assertRaises(ProviderPermissionDenied):
            self.authority(ORG, FIRST, ACTOR, 'editorial', run_id=self.run)
        for reply in (httpx.Response(503), httpx.Response(200, json={}),
                      httpx.Response(200, json=dict(organization_id=ORG, agent_id=FIRST, actor_id=ACTOR,
                                                   role='owner', preferences=[]))):
            self.reply = reply
            with self.assertRaises(ProviderUnavailable):
                self.authority(ORG, SECOND, ACTOR, 'editorial', run_id=self.run)

    def test_main_runtime_factory_uses_restricted_contract_and_no_implicit_native_configuration(self):
        with patch.dict(os.environ, {'DOERS_TOOL_RUNTIME_TOKEN': ''}):
            self.assertEqual(chat_runtime(self.office.bindings), {})
        with patch.dict(os.environ, {'DOERS_TOOL_RUNTIME_TOKEN': self.token,
                                   'DOERS_SUPABASE_URL': 'https://fixture.invalid',
                                   'DOERS_SUPABASE_PUBLISHABLE_KEY': 'sb_publishable_fixture_key'}):
            options = chat_runtime(self.office.bindings, transport=self.transport, client=self.fixture.client)
            context = options['chat_authority'](ORG, SECOND, ACTOR, 'editorial', run_id=self.run)
            self.assertEqual(context.preferences['communication'].provider, 'doers')
            self.assertIs(options['chat_client'], self.fixture.client)

    def test_run_finishing_during_authority_check_cannot_reach_the_chat_transport(self):
        with self.fixture.listener(), self.runtime() as (_, handlers, _, _client):
            def finish(request):
                response = self.rpc(request)
                self.office.db.execute("UPDATE office_runs SET status='completed' WHERE id=?", (self.run,))
                return response

            self.authority.transport = httpx.MockTransport(finish)
            with patch.object(self.fixture.client, 'request', wraps=self.fixture.client.request) as native:
                result = json.loads(handlers['doers_chat_list_channels']({}, session_id=self.session))
                self.assertEqual(result['code'], 'not_found')
                native.assert_not_called()

    def test_service_entrypoint_wires_native_runtime_without_an_external_integration_broker(self):
        from backend.office_actions import main
        config = self.fixture.root / 'office-config.json'
        config.write_text(json.dumps({'bindings': []}))
        args = ['office', '--config', str(config), '--database', str(self.database),
                '--socket', str(self.fixture.root / 'panel.sock'),
                '--connected-tools-socket', str(self.fixture.root / 'native-tools.sock')]
        with (patch('sys.argv', args), patch('os.umask'), patch('backend.office_actions.serve'),
              patch('backend.office_actions.OfficeActions') as office,
              patch('backend.office_connected_tools.OfficeConnectedTools') as connected,
              patch('threading.Thread'), patch.dict(os.environ, {
                  'DOERS_TOOL_RUNTIME_TOKEN': self.token,
                  'DOERS_SUPABASE_URL': 'https://fixture.invalid',
                  'DOERS_SUPABASE_PUBLISHABLE_KEY': 'sb_publishable_fixture_key'})):
            office.return_value.bindings = self.office.bindings
            main()
            self.assertIsInstance(connected.call_args.kwargs['chat_authority'], ToolRuntimeAuthority)
            self.assertIsNone(connected.call_args.args[1](ORG, SECOND))


if __name__ == '__main__':
    unittest.main()
