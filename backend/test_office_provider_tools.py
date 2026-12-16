from pathlib import Path
from tempfile import TemporaryDirectory
import json
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from backend.office_actions import OfficeActions
from backend.office_connected_tools import (
    OfficeConnectedTools, PROVIDER_EXECUTE, PROVIDER_TOOLSET_PREFIX, TOOLSET_PREFIX, _register, add_connected_toolsets,
)
from backend.office_work_proposals import work_instructions
from backend.operations import BrokerError
from backend.tool_providers.base import ProviderContext, Task, ToolPreference
from backend.tool_providers.executor import ProviderExecutor
from backend.tool_providers.journal import OperationJournal
from backend.tool_providers.registry import ProviderRegistry


class OfficeProviderToolsTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        database = Path(directory.name) / 'office.sqlite'
        self.org, self.agent, self.actor = (str(uuid4()) for _ in range(3))
        self.office = OfficeActions({'bindings': [{
            'organization_id': self.org, 'agent_id': self.agent, 'profiles': ['default', 'sales'],
        }]}, database, native=Mock())
        self.addCleanup(self.office.db.close)
        self.role = 'operator'
        self.provider = 'doers'
        self.tasks = Mock(provider_id='doers')
        self.tasks.get_task.return_value = Task('task', 'Onboarding', 2)
        self.tasks.update_task.return_value = Task('task', 'Novo título', 3)
        self.legacy = Mock()
        self.legacy.request.return_value = {'tools': ['gmail_search_messages']}
        self.authority = Mock(side_effect=self.current_authority)
        self.notion = Mock(provider_id='notion')
        executor = ProviderExecutor(ProviderRegistry({('tasks', 'doers'): self.tasks, ('tasks', 'notion'): self.notion}),
                                    lambda ctx, kind: ToolPreference(ctx.organization_id, kind, self.provider),
                                    OperationJournal(database))
        self.tools = OfficeConnectedTools(database, lambda *_: self.legacy, provider_executor=executor,
                                          resolve_provider_context=self.authority)

    def current_authority(self, organization, agent, actor, profile, *, run_id):
        if self.role is None:
            return None
        return ProviderContext(organization, actor, self.role, agent, profile)

    def turn(self, *, profile='sales', purpose=None):
        body = {'kind': 'chat', 'profile_ids': [profile], 'message': 'Mostre minha tarefa',
                'idempotency_key': str(uuid4())}
        if purpose:
            body['purpose'] = purpose
        conversation = self.office.create((self.org, self.agent, self.actor), body)['conversation_id']
        run = self.office.db.execute('SELECT id,native_session FROM office_runs WHERE conversation=?',
                                     (conversation,)).fetchone()
        self.office.db.execute('UPDATE office_runs SET attempts=1 WHERE id=?', (run['id'],))
        return run['id'], run['native_session']

    def call(self, session, name, arguments, *, profile='sales'):
        return self.tools.request(PROVIDER_EXECUTE, None, None, session_id=session, profile_id=profile,
                                  tool_name=name, arguments=arguments)

    def test_onboarding_uses_active_run_and_current_owner_role(self):
        from backend.tool_providers.agent_onboarding import OnboardingError

        run, session = self.turn()
        onboarding = Mock()
        onboarding.select.return_value = dict(organization_id=self.org, agent_id=self.agent, profile_id='sales')
        self.tools.provider_executor.onboarding = onboarding
        args = dict(kind='tasks', provider='notion', expected_updated_at=None, idempotency_key=str(uuid4()))
        self.role = 'owner'
        response = self.call(session, 'doers_onboarding_select', args)
        self.assertEqual(response['result']['profile_id'], 'sales')
        onboarding.select.assert_called_once_with(ProviderContext(self.org, self.actor, 'owner', self.agent, 'sales'), **args)
        self.authority.assert_called_with(self.org, self.agent, self.actor, 'sales', run_id=run)
        self.role = 'operator'
        with self.assertRaises(BrokerError) as denied:
            self.call(session, 'doers_onboarding_select', args)
        self.assertEqual(denied.exception.code, 'tool_provider_permission_denied')
        self.assertEqual(onboarding.select.call_count, 1)
        self.role = 'owner'
        onboarding.select.side_effect = OnboardingError('tool_verification_uncertain', 'Confira a gravação no destino.')
        response = self.call(session, 'doers_onboarding_select', args)
        self.assertEqual(response['code'], 'tool_verification_uncertain')
        self.assertEqual(response['profile_id'], 'sales')

    def test_hermes_announces_and_executes_current_provider_with_the_exact_profile(self):
        run, session = self.turn()
        registered = Mock()
        gateway_env = {'HERMES_SESSION_PROFILE': 'sales', 'HERMES_SESSION_PLATFORM': 'api_server'}
        registry_api = SimpleNamespace(registry=registered)
        session_api = SimpleNamespace(get_session_env=lambda key, default: gateway_env.get(key, default))
        with (patch.dict(sys.modules, {'tools.registry': registry_api, 'gateway.session_context': session_api}),
              patch.dict('os.environ', {'DOERS_OFFICE_TOOLS_SOCKET': '/tmp/fixture-tools.sock'}),
              patch('backend.office_connected_tools.OfficeToolClient') as socket_client):
            self.addCleanup(_register.cache_clear)
            socket_client.return_value.request.side_effect = self.tools.request
            enabled = add_connected_toolsets(['terminal'], session)
            self.assertIn(TOOLSET_PREFIX + 'gmail_search_messages', enabled)
            self.assertIn(PROVIDER_TOOLSET_PREFIX + 'doers_tasks_get_task', enabled)
            call = next(call for call in registered.register.call_args_list if call.args[0] == 'doers_tasks_get_task')
            schema, handler = call.args[2:4]
            self.assertEqual(schema['parameters']['required'], ['task_id'])
            response = json.loads(handler({'task_id': 'task'}, session_id=session))
            self.assertEqual(response['result']['revision'], 2)
            self.authority.assert_called_with(self.org, self.agent, self.actor, 'sales', run_id=run)
            self.tasks.get_task.assert_called_once_with(
                ProviderContext(self.org, self.actor, 'operator', self.agent, 'sales'), task_id='task')
            self.provider = 'notion'
            response = json.loads(handler({'task_id': 'task'}, session_id=session))
            self.assertIn('Finalize a conexão', response['error'])
            self.assertEqual(response['code'], 'tool_provider_not_connected')
            self.assertEqual(self.tasks.get_task.call_count, 1)

    def test_unauthorized_member_profiles_and_closed_turns_cannot_execute(self):
        run, session = self.turn()
        arguments = {'task_id': 'task', 'patch': {'title': 'Novo título'},
                     'expected_revision': 2, 'idempotency_key': str(uuid4())}
        self.authority.assert_not_called()
        with self.assertRaisesRegex(BrokerError, 'Recurso|recurso'):
            self.call(session, 'doers_tasks_get_task', {'task_id': 'task'}, profile='default')
        self.authority.assert_not_called()
        self.role = 'viewer'
        names = self.tools.request('integration_read_tools', None, None, session_id=session)['tools']
        self.assertIn('doers_tasks_get_task', names)
        self.assertNotIn('doers_tasks_update_task', names)
        with self.assertRaises(BrokerError) as denied:
            self.call(session, 'doers_tasks_update_task', arguments)
        self.assertEqual(denied.exception.status, 403)
        self.role = None
        with self.assertRaises(BrokerError) as revoked:
            self.call(session, 'doers_tasks_get_task', {'task_id': 'task'})
        self.assertEqual(revoked.exception.status, 403)
        self.role = 'operator'
        self.office.db.execute("UPDATE office_runs SET status='completed' WHERE id=?", (run,))
        with self.assertRaises(BrokerError) as expired:
            self.call(session, 'doers_tasks_get_task', {'task_id': 'task'})
        self.assertEqual(expired.exception.status, 404)
        self.assertFalse(self.tasks.mock_calls)

    def test_panel_routes_to_the_current_external_provider_and_blocks_native_on_pending(self):
        _, panel_session = self.turn(profile='default', purpose='panel_assistant')
        self.provider = 'notion'
        names = self.tools.request('integration_read_tools', None, None, session_id=panel_session)['tools']
        self.assertIn('doers_tasks_get_task', names)
        with self.assertRaises(BrokerError) as panel:
            self.call(panel_session, 'doers_tasks_get_task', {'task_id': 'task'}, profile='default')
        self.assertEqual(panel.exception.code, 'tool_provider_not_connected')
        self.assertFalse(self.tasks.mock_calls)
        self.assertFalse(self.notion.mock_calls)

    def test_turn_that_finishes_while_membership_is_checked_cannot_dispatch(self):
        run, session = self.turn()

        def finish_turn(*scope, run_id):
            self.office.db.execute("UPDATE office_runs SET status='completed' WHERE id=?", (run_id,))
            return self.current_authority(*scope, run_id=run_id)

        self.authority.side_effect = finish_turn
        with self.assertRaises(BrokerError) as finished:
            self.call(session, 'doers_tasks_get_task', {'task_id': 'task'})
        self.assertEqual(finished.exception.status, 404)
        self.authority.assert_called_once_with(self.org, self.agent, self.actor, 'sales', run_id=run)
        self.assertFalse(self.tasks.mock_calls)

    def test_runtime_instructions_use_contract_tools_and_keep_legacy_actions_blocked(self):
        authority = {'role': 'operator', 'members': [], 'tasks_provider': 'notion'}
        legacy = work_instructions(['sales'], 'sales', 0, authority)
        instructions = work_instructions(['sales'], 'sales', 0, authority, provider_tools=True)
        self.assertIn('organização é Notion', legacy)
        self.assertIn('não use o gestor Doers, ferramentas externas, tool_search', legacy)
        self.assertNotIn('doers_tasks', legacy)
        self.assertIn('use as ferramentas doers_tasks', instructions)
        self.assertIn('não use work-action', instructions)
        self.assertIn('somente quando a pessoa pedir expressamente', instructions)
        self.assertNotIn('organização é Notion', instructions)
        self.assertFalse(json.loads(instructions.rsplit('\n', 1)[-1])['can_manage_work'])
        outage = work_instructions(['sales'], 'sales', 0, authority | {'tasks_provider': 'unavailable'}, provider_tools=True)
        self.assertNotIn('use as ferramentas doers_tasks', outage)
