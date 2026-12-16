import base64
from dataclasses import replace
import json
from pathlib import Path
import sqlite3
from sys import argv
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx

from backend.office_actions import main
from backend.platform import Settings
from backend.tool_providers.base import Page, ProviderNotConnected, ProviderPermissionDenied, ProviderUnavailable, Task
from backend.tool_providers.composio import CONNECTION_OPERATION
from backend.tool_providers.runtime import RPC, ToolRuntimeAuthority, provider_runtime


class ToolRuntimeTests(unittest.TestCase):
    def setUp(self):
        self.organization, self.agent, self.actor, self.run, self.ref = [str(uuid4()) for _ in range(5)]
        self.settings = Settings(mode='supabase', supabase_url='https://fixture.example',
                                 supabase_key='sb_publishable_fixture')
        self.bindings = {(self.organization, self.agent): ['default', 'sales']}
        self.requests = []
        self.payload = {'organization_id': self.organization, 'agent_id': self.agent, 'actor_id': self.actor,
                        'role': 'operator', 'preferences': []}
        self.transport = httpx.MockTransport(self.mock_rpc)
        self.token = self.issue_token()
        self.authority = ToolRuntimeAuthority(self.settings, self.token, self.bindings, transport=self.transport)

    def issue_token(self, **changes):
        claims = {'role': 'doers_tool_runtime', 'organization_id': self.organization, 'agent_id': self.agent}
        encoded = base64.urlsafe_b64encode(json.dumps(claims | changes).encode()).decode().rstrip('=')
        return 'e30.' + encoded + '.fake'

    def mock_rpc(self, request):
        self.requests.append(request)
        return httpx.Response(200, content=json.dumps(self.payload).encode())

    def resolve(self, *, profile='sales', organization=None, agent=None):
        return self.authority(organization or self.organization, agent or self.agent, self.actor, profile,
                              run_id=self.run)

    def test_runtime_membership_and_selection_are_read_once_per_call(self):
        context = self.resolve()
        self.assertEqual((context.agent_id, context.profile_id, context.actor_id, context.role),
                         (self.agent, 'sales', self.actor, 'operator'))
        request = self.requests[-1]
        self.assertEqual(request.url.path, RPC)
        self.assertEqual(request.headers['Authorization'], 'Bearer ' + self.token)
        self.assertEqual(request.headers['apikey'], self.settings.supabase_key)
        self.assertEqual(json.loads(request.content),
                         {'p_organization_id': self.organization, 'p_agent_id': self.agent, 'p_actor_id': self.actor})
        self.assertEqual(context.preferences['tasks'].provider, 'doers')
        self.payload['role'] = 'viewer'
        self.assertEqual(self.resolve().role, 'viewer')
        self.payload = None
        with self.assertRaises(ProviderPermissionDenied):
            self.resolve()
        self.assertEqual(len(self.requests), 3)

    def test_runtime_registers_sibling_chat_and_rechecks_the_named_profiles_role(self):
        def actor(ctx):
            return {'binding_id': ctx.agent_id, 'profile_id': ctx.profile_id, 'role': ctx.role}

        fake_client = Mock()

        def construct(client, *, revalidate):
            self.assertIs(client, fake_client)

            def list_channels(ctx):
                self.assertEqual(revalidate(), actor(ctx))
                return Page([{'id': 'channel'}])

            return Mock(provider_id='doers', list_channels=list_channels)

        modules = {
            'backend.tool_providers.native_chat': SimpleNamespace(NativeChatProvider=Mock(side_effect=construct, actor=actor)),
            'backend.communication_transport': SimpleNamespace(CommunicationClient=Mock(return_value=fake_client)),
        }
        env = {'DOERS_TOOL_RUNTIME_TOKEN': self.token, 'DOERS_SUPABASE_URL': self.settings.supabase_url,
               'DOERS_SUPABASE_PUBLISHABLE_KEY': self.settings.supabase_key}
        with TemporaryDirectory() as directory, patch.dict('os.environ', env), patch.dict('sys.modules', modules):
            runtime = provider_runtime(Path(directory) / 'office.sqlite', Mock(), self.bindings, transport=self.transport)
            context = runtime['resolve_provider_context'](self.organization, self.agent, self.actor, 'sales', run_id=self.run)
            executor = runtime['provider_executor']
            names = [name for name in executor.tool_names(context) if name.startswith(('doers_chat_', 'doers_tasks_'))]
            self.assertEqual(names, ['doers_chat_list_channels', 'doers_chat_read_messages'])
            with self.assertRaises(ProviderUnavailable):
                executor.execute(context, 'doers_chat_post_message',
                                 {'channel_id': 'channel', 'text': 'Mensagem', 'idempotency_key': str(uuid4())})
            with sqlite3.connect(Path(directory) / 'office.sqlite') as db:
                self.assertEqual(db.execute('SELECT count(*) FROM tool_provider_receipts').fetchone(), (0,))
                self.assertEqual(db.execute('SELECT profile,outcome FROM tool_provider_audit').fetchall(),
                                 [('sales', 'unavailable')])
            self.assertEqual(executor.execute(context, 'doers_chat_list_channels', {})['result']['items'],
                             [{'id': 'channel'}])
            self.assertEqual(len(self.requests), 2)
            self.assertEqual(context.profile_id, 'sales')
            self.payload['role'] = 'viewer'
            with self.assertRaises(ProviderPermissionDenied):
                executor.execute(context, 'doers_chat_list_channels', {})

    def test_rejects_service_credentials_cross_scope_and_invalid_results(self):
        for token in (self.issue_token(role='service_role'), self.issue_token(organization_id=str(uuid4())),
                      self.issue_token(agent_id=None)):
            with self.assertRaises(ValueError):
                ToolRuntimeAuthority(self.settings, token, self.bindings, transport=self.transport)
        for scope in ({'agent': str(uuid4())}, {'organization': str(uuid4())}, {'profile': 'archive'}):
            with self.assertRaises(ProviderPermissionDenied):
                self.resolve(**scope)
        self.assertEqual(self.requests, [])
        self.payload['actor_id'] = str(uuid4())
        with self.assertRaises(ProviderUnavailable):
            self.resolve()
        self.payload.update(actor_id=self.actor, preferences=[{'organization_id': str(uuid4())}])
        with self.assertRaises(ProviderUnavailable):
            self.resolve()
        self.payload['preferences'] = 'a' * 32768
        with self.assertRaises(ProviderUnavailable):
            self.resolve()

    def test_runtime_startup_and_external_execution_check_the_live_bound_reference(self):
        pref = {'organization_id': self.organization, 'kind': 'tasks', 'provider': 'clickup',
                'config': {'destination_id': '9000'}, 'connection_ref': self.ref, 'verified_at': '2026-12-09T13:20:00Z',
            'updated_at': '2026-12-09T13:20:00Z', 'updated_by': self.actor}
        self.payload['preferences'].append(pref)
        client = Mock()
        client.request.return_value = {'organization_id': self.organization, 'agent_id': self.agent,
                                       'profile_id': 'sales', 'authorized': True}
        adapter = Mock(provider_id='clickup')
        adapter.get_task.return_value = Task('item', 'Trabalho externo', 'v2')
        env = {'DOERS_TOOL_RUNTIME_TOKEN': self.token, 'DOERS_SUPABASE_URL': self.settings.supabase_url,
               'DOERS_SUPABASE_PUBLISHABLE_KEY': self.settings.supabase_key}
        with (TemporaryDirectory() as directory,
              patch.dict('os.environ', env),
              patch('backend.tool_providers.external.external_adapters',
                    return_value={('tasks', 'clickup'): lambda *_: adapter})):
            configured = provider_runtime(Path(directory) / 'office.sqlite', lambda *_: client,
                                          self.bindings, transport=self.transport)
            authority = configured['resolve_provider_context']
            executor = configured['provider_executor']
            context = authority(self.organization, self.agent, self.actor, 'sales', run_id=self.run)
            self.assertIn('doers_tasks_create_task', executor.tool_names(context))
            self.assertNotIn('doers_tasks_update_task', executor.tool_names(context))
            with self.assertRaises(ProviderUnavailable):
                executor.execute(context, 'doers_tasks_update_task', {'task_id': 'item', 'patch': {'title': 'Outro'},
                    'expected_revision': 'v2', 'idempotency_key': str(uuid4())})
            client.request.assert_not_called()
            result = executor.execute(context, 'doers_tasks_get_task', {'task_id': 'item'})
            self.assertEqual(result['result']['title'], 'Trabalho externo')
            client.request.assert_called_once_with(CONNECTION_OPERATION, self.organization, self.agent,
                                                    profile_id='sales', actor_id=self.actor, integration_id='clickup',
                                                    connection_ref=self.ref, config=pref['config'],
                                                    verified_at=pref['verified_at'])
            self.payload['preferences'] = [pref | {'config': {}, 'connection_ref': None, 'verified_at': None}]
            context = authority(self.organization, self.agent, self.actor, 'sales', run_id=self.run)
            with self.assertRaises(ProviderNotConnected):
                executor.execute(context, 'doers_tasks_get_task', {'task_id': 'item'})
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(adapter.get_task.call_count, 1)

    def test_office_starts_with_runtime_only_for_a_matching_token(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            config = root / 'office.json'
            config.write_text(json.dumps({'bindings': [{'organization_id': self.organization,
                'agent_id': self.agent, 'profiles': ['default', 'sales']}]}))
            args = [argv[0], '--config', str(config), '--database', str(root / 'office.sqlite'),
                    '--socket', str(root / 'panel.sock'), '--integration-socket', str(root / 'integrations.sock'),
                    '--connected-tools-socket', str(root / 'hermes.sock')]
            for token, valid in ((self.token, True), (self.issue_token(role='service_role'), False), ('', False)):
                env = {'DOERS_TOOL_RUNTIME_TOKEN': token, 'DOERS_SUPABASE_URL': self.settings.supabase_url,
                       'DOERS_SUPABASE_PUBLISHABLE_KEY': self.settings.supabase_key}
                with (self.subTest(configured=bool(token), valid=valid), patch.dict('os.environ', env),
                      patch('sys.argv', args), patch('os.umask'), patch('backend.office_actions.OfficeActions') as office,
                      patch('backend.office_actions.serve'), patch('threading.Thread') as thread):
                    office.return_value.bindings = self.bindings
                    main()
                    bridge = next(call.kwargs['args'][0] for call in thread.call_args_list
                                  if call.kwargs['name'] == 'office-connected-tools')
                    self.assertEqual(bridge.provider_executor is not None, valid)
                    self.assertEqual(office.return_value.provider_tools_available, valid)

    def test_onboarding_rpc_overwrites_untrusted_identity_and_rejects_cross_scope(self):
        self.payload['role'] = 'owner'
        context = self.resolve()
        self.payload = dict(organization_id=self.organization, kind='tasks', provider='notion', config={},
                            connection_ref=None, verified_at=None, updated_by=self.actor,
                            updated_at='2026-12-09T13:20:00Z')
        selection = dict(p_provider='notion', p_expected_updated_at=None, p_idempotency_key=str(uuid4()),
                         p_actor_id=str(uuid4()), p_agent_id=str(uuid4()), p_profile_id='default',
                         p_organization_id=str(uuid4()), p_kind='communication')
        saved = self.authority.preference_rpc(context, 'set_organization_tool_runtime_preference', 'tasks', selection)
        self.assertEqual(saved.provider, 'notion')
        request = self.requests[-1]
        self.assertEqual(request.url.path, '/rest/v1/rpc/set_organization_tool_runtime_preference')
        body = json.loads(request.content)
        self.assertEqual((body['p_actor_id'], body['p_agent_id'], body['p_profile_id']),
                         (self.actor, self.agent, 'sales'))
        self.assertEqual((body['p_organization_id'], body['p_kind']), (self.organization, 'tasks'))
        self.assertEqual(request.headers['Authorization'], 'Bearer ' + self.token)
        for context in (replace(context, role='operator'), replace(context, agent_id=str(uuid4())),
                        replace(context, organization_id=str(uuid4())), replace(context, profile_id='archive')):
            with self.assertRaises(ProviderPermissionDenied):
                self.authority.preference_rpc(context, 'set_organization_tool_runtime_preference', 'tasks', selection)
        self.assertEqual(len(self.requests), 2)

    def test_runtime_registers_supplied_native_adapters_and_preserves_named_profile(self):
        native = Mock(provider_id='doers')
        native.get_task.return_value = Task('native', 'Tarefa nativa', 1)
        env = {'DOERS_TOOL_RUNTIME_TOKEN': self.token, 'DOERS_SUPABASE_URL': self.settings.supabase_url,
               'DOERS_SUPABASE_PUBLISHABLE_KEY': self.settings.supabase_key}
        with TemporaryDirectory() as directory, patch.dict('os.environ', env):
            configured = provider_runtime(Path(directory) / 'office.sqlite', Mock(), self.bindings,
                                          transport=self.transport, native_adapters={('tasks', 'doers'): native})
            context = configured['resolve_provider_context'](self.organization, self.agent, self.actor,
                                                             'sales', run_id=self.run)
            result = configured['provider_executor'].execute(context, 'doers_tasks_get_task', {'task_id': 'native'})
            self.assertEqual(result['result']['id'], 'native')
            native.get_task.assert_called_once_with(context, task_id='native')
            self.assertEqual(context.profile_id, 'sales')
