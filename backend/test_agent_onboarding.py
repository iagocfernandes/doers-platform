from dataclasses import replace
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from backend.tool_providers.agent_onboarding import AgentOnboarding, OnboardingError
from backend.tool_providers.base import ProviderConflict, ProviderPermissionDenied, ProviderUnavailable, ToolPreference
from backend.tool_providers.executor import InvalidOperation, ProviderExecutor
from backend.tool_providers.journal import OperationJournal
from backend.tool_providers.registry import ProviderRegistry
from backend.tool_providers.runtime import RuntimeContext


class AgentOnboardingTests(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.database = Path(self.temp.name) / 'office.sqlite'
        org, actor, agent = [str(uuid4()) for _ in range(3)]
        self.preference = ToolPreference(org, 'communication', 'slack', updated_at='2026-12-09T13:20:00Z',
                                         updated_by=actor)
        self.ctx = RuntimeContext(org, actor, 'owner', agent, 'sales', {'communication': self.preference})
        self.authority, self.client = Mock(), Mock()
        self.resolve = Mock(return_value=self.client)
        self.onboarding = AgentOnboarding(self.authority, self.resolve)
        self.executor = ProviderExecutor(ProviderRegistry({}), Mock(), OperationJournal(self.database),
                                         onboarding=self.onboarding)
        self.authority.preference_rpc.return_value = self.preference

    def select_args(self):
        return dict(kind='communication', provider='slack', expected_updated_at=None, idempotency_key=str(uuid4()))

    def test_catalog_and_permissions_preserve_owner_only_onboarding(self):
        for role in ('owner', 'operator', 'viewer'):
            ctx = replace(self.ctx, role=role)
            names = self.executor.tool_names(ctx)
            self.assertIn('doers_onboarding_preferences', names)
            for action in ('select', 'discover', 'verify', 'status'):
                self.assertEqual(f'doers_onboarding_{action}' in names, role == 'owner')
            if role != 'owner':
                with self.assertRaises(ProviderPermissionDenied):
                    self.executor.execute(ctx, 'doers_onboarding_select', self.select_args())
        self.authority.preference_rpc.assert_not_called()

    def test_select_returns_scope_and_audits_without_delegating_to_provider(self):
        args = self.select_args()
        result = self.executor.execute(self.ctx, 'doers_onboarding_select', args)['result']
        self.assertEqual(result['profile_id'], 'sales')
        self.assertEqual(result['organization_id'], self.ctx.organization_id)
        self.assertNotIn('connection_ref', result['preference'])
        self.authority.preference_rpc.assert_called_once_with(self.ctx, 'set_organization_tool_runtime_preference',
            'communication', {f'p_{k}': v for k, v in args.items() if k != 'kind'})
        self.executor.read_preference.assert_not_called()
        with sqlite3.connect(self.database) as db:
            self.assertEqual(db.execute('SELECT organization,agent,profile,actor,operation,outcome FROM tool_provider_audit').fetchall(),
                [(self.ctx.organization_id, self.ctx.agent_id, 'sales', self.ctx.actor_id,
                  'doers_onboarding_select', 'complete')])

    def test_model_cannot_supply_identity_or_skip_revision_and_key(self):
        for change in ({'actor_id': str(uuid4())}, {'profile_id': 'default'}, {'agent_id': str(uuid4())},
                       {'organization_id': str(uuid4())}, {'idempotency_key': 'invalid'}):
            with self.subTest(change=change), self.assertRaises(InvalidOperation):
                self.executor.execute(self.ctx, 'doers_onboarding_select', self.select_args() | change)
        args = self.select_args()
        del args['expected_updated_at']
        with self.assertRaises(InvalidOperation):
            self.executor.execute(self.ctx, 'doers_onboarding_select', args)
        self.authority.preference_rpc.assert_not_called()

    def test_discovery_uses_exact_run_scope_and_rejects_wrong_profile(self):
        identity = dict(organization_id=self.ctx.organization_id, agent_id=self.ctx.agent_id, profile_id='sales')
        self.client.request.return_value = identity | {'items': [{'id': 'C123', 'selection_token': str(uuid4())}],
                                                       'next_cursor': None, 'account_label': 'Workspace'}
        args = {'kind': 'communication', 'provider': 'slack'}
        result = self.executor.execute(self.ctx, 'doers_onboarding_discover', args)['result']
        self.assertEqual(result['account_label'], 'Workspace')
        self.assertEqual(self.client.request.call_args.kwargs['profile_id'], 'sales')
        self.assertEqual(self.client.request.call_args.kwargs['actor_id'], self.ctx.actor_id)
        self.client.request.return_value['profile_id'] = 'default'
        with self.assertRaises(ProviderUnavailable):
            self.executor.execute(self.ctx, 'doers_onboarding_discover', args)
        with self.assertRaises(ProviderConflict):
            self.executor.execute(self.ctx, 'doers_onboarding_discover', args | {'provider': 'microsoft_teams'})
        self.assertEqual(self.client.request.call_count, 2)

    def test_verification_reuses_shared_preflight_and_trusted_scope(self):
        args = dict(kind='communication', provider='slack', config={'destination_id': 'C123', 'team_id': 'T123'},
                    expected_updated_at=self.preference.updated_at, idempotency_key=str(uuid4()),
                    selection_token=str(uuid4()), confirm_write=True)

        def verify(client, org, selection, record):
            self.assertIs(client, self.client)
            self.assertEqual(org, self.ctx.organization_id)
            self.assertEqual(selection['p_profile_id'], 'sales')
            self.assertEqual(selection['p_actor_id'], self.ctx.actor_id)
            self.assertEqual(selection['p_selection_token'], args['selection_token'])
            return record({'p_connection_ref': None, 'p_verified_at': None}, preflight=True)

        with patch('backend.tool_preferences._verify_with_preflight', side_effect=verify):
            result = self.executor.execute(self.ctx, 'doers_onboarding_verify', args)['result']
        self.assertEqual(result['profile_id'], 'sales')
        call = self.authority.preference_rpc.call_args
        self.assertEqual(call.args[1], 'record_organization_tool_runtime_verification')
        self.assertNotIn('p_selection_token', call.args[3])
        self.assertTrue(call.kwargs['preflight'])
        with self.assertRaises(InvalidOperation):
            self.executor.execute(self.ctx, 'doers_onboarding_verify', args | {'confirm_write': False})

    def test_agent_discovers_assignees_and_can_send_the_task_mapping_for_verification(self):
        tasks = replace(self.preference, kind='tasks', provider='clickup')
        ctx = replace(self.ctx, preferences={'tasks': tasks})
        self.client.request.return_value = dict(organization_id=ctx.organization_id, agent_id=ctx.agent_id,
            profile_id=ctx.profile_id, items=[{'id': '81', 'label': 'Rita'}], next_cursor=None)
        scope = {'destination_id': '44', 'resource': 'assignees'}
        base = dict(kind='tasks', provider='clickup')
        result = self.executor.execute(ctx, 'doers_onboarding_discover', base | {'scope': scope})['result']
        self.assertEqual(result['items'], [{'id': '81', 'label': 'Rita'}])
        self.assertEqual(self.client.request.call_args.kwargs['scope'], scope)
        self.assertEqual(self.client.request.call_args.kwargs['profile_id'], 'sales')
        mapped = {'destination_id': '44', 'assignee_id': '81', 'status_map': {'todo': 'Backlog'}}
        args = base | dict(config=mapped, expected_updated_at=tasks.updated_at, idempotency_key=str(uuid4()),
                           selection_token=str(uuid4()), confirm_write=True)
        from backend.platform import failure

        with patch('backend.tool_preferences._verify_with_preflight', side_effect=failure(
                409, 'tool_destination_unavailable', 'Confira o destino, os campos e as permissões da conexão.')) as verify:
            with self.assertRaises(OnboardingError) as raised:
                self.executor.execute(ctx, 'doers_onboarding_verify', args)
            self.assertEqual(raised.exception.code, 'tool_destination_unavailable')
            self.assertEqual(verify.call_args.args[2]['p_config'], mapped)

    def test_uncertain_verification_retains_actionable_error(self):
        from backend.platform import failure

        self.authority.preference_rpc.side_effect = failure(409, 'tool_verification_uncertain',
                                                           'Confira o destino antes de repetir.')
        with self.assertRaises(OnboardingError) as raised:
            self.executor.execute(self.ctx, 'doers_onboarding_select', self.select_args())
        self.assertEqual(raised.exception.code, 'tool_verification_uncertain')


if __name__ == '__main__':
    unittest.main()
