"""Fail-closed Office guards for an organization-selected external task manager."""
import json
import sqlite3
import tempfile
import unittest
from contextlib import contextmanager
from pathlib import Path
from uuid import uuid4

from backend.office_actions import OfficeActions
from backend.organization_task_manager_policy import (
    OrganizationTaskManagerPolicy, TaskManagerPolicyClient, TaskManagerRuntimeBroker,
)
from backend.office_work_proposals import TIMEZONE
from backend.operations import BrokerError
from backend.test_office_actions import FakeNative
from backend.test_platform import ORG_A, ORG_B, AGENT_A, AGENT_B, USER_A, USER_B


class DummyTaskManagerPolicy:
    def __init__(self, manager='doers', revision=0):
        self.values = {ORG_A: {'manager': manager, 'revision': revision}}
        self.fail = False
        self.after_get = None
        self.active = False
        self.before_finish = None

    def get(self, organization_id, agent_id=None, profile_id=None):
        if self.fail:
            raise OSError('fixture authority unavailable')
        result = dict(self.values.get(organization_id, {'manager': 'doers', 'revision': 0}))
        callback, self.after_get = self.after_get, None
        if callback is not None:
            callback()
        return result

    def select(self, manager, organization_id=ORG_A):
        if self.active:
            raise BrokerError('task_manager_policy_busy', 409)
        previous = self.values.get(organization_id, {'manager': 'doers', 'revision': 0})
        self.values[organization_id] = {'manager': manager, 'revision': previous['revision'] + 1}

    @contextmanager
    def lease(self, organization_id, agent_id, profile_id, manager, revision, operation_key):
        self.active = True
        try:
            try:
                snapshot = self.get(organization_id)
            except OSError:
                raise BrokerError('task_manager_policy_unavailable', 503) from None
            if (snapshot != {'manager': manager, 'revision': revision} or
                    not agent_id or not profile_id or not operation_key):
                raise BrokerError('task_manager_policy_changed', 409)
            yield snapshot | {'lease_id': str(uuid4())}
        finally:
            if self.before_finish is not None:
                self.before_finish()
            self.active = False


def action():
    values = {
        'intent': 'create', 'title': 'Registrar proposta', 'description': 'Contexto confirmado.',
        'expected_delivery': 'Item criado.', 'assignee_profile_id': 'comercial',
        'assignee_user_id': None, 'due_at': None, 'execute_at': None,
        'timezone': TIMEZONE,
    }
    return 'Registro solicitado.\n```work-action\n' + json.dumps(values) + '\n```'


class OfficeTaskManagerGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.temp.name) / 'office.sqlite')
        self.native = FakeNative()
        self.policy = DummyTaskManagerPolicy()
        self.office = OfficeActions({'bindings': [{
            'organization_id': ORG_A, 'agent_id': AGENT_A,
            'profiles': ['default', 'comercial'],
        }]}, self.path, native=self.native, task_manager_policy=self.policy)

    def tearDown(self):
        self.office.db.close()
        self.temp.cleanup()

    def request(self, operation, **kwargs):
        return self.office.request(operation, ORG_A, AGENT_A, actor_id=USER_A, **kwargs)

    @staticmethod
    def authority():
        return {'role': 'owner', 'members': [
            {'id': USER_A, 'name': 'Iago'}, {'id': USER_B, 'name': 'Diego'},
        ], 'members_complete': True}

    def create(self):
        return self.request('office_create', body={
            'kind': 'chat', 'profile_ids': ['comercial'],
            'message': 'Cadastre a tarefa solicitada.', 'idempotency_key': str(uuid4()),
        }, chat_work_context=self.authority())['conversation_id']

    def complete(self, output):
        self.native.complete(output)
        self.office.tick()

    def test_notion_context_directs_capability_and_never_trusts_native_tasks(self):
        self.policy.select('notion')
        conversation = self.create()
        self.office.tick()
        submission = next(call for call in self.native.calls if call[1] == 'POST')
        instructions = submission[4]['instructions']
        context = json.loads(instructions.rsplit('\n', 1)[1])
        self.assertEqual((context['default_task_manager'], context['task_manager_revision']), ('notion', 1))
        self.assertEqual(context['verified_external_managers'], [])
        self.assertFalse(context['can_manage_work'])
        self.assertEqual((context['trusted_tasks'], context['trusted_pages']), ([], []))
        self.assertIn('doers_integration_capabilities', instructions)
        self.assertIn('nunca use o gestor Doers como fallback', instructions)

        self.complete(action())
        snapshot = self.request('office_get', conversation_id=conversation)['conversations'][0]
        self.assertEqual(snapshot['work_actions'][0]['error'], 'external_task_manager_active')
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_work_items').fetchone()[0], 0)

    def test_policy_is_revalidated_after_native_admission_before_work_write(self):
        conversation = self.create()
        self.office.tick()
        submitted = next(call for call in self.native.calls if call[1] == 'POST')
        self.assertEqual(json.loads(submitted[4]['instructions'].rsplit('\n', 1)[1])['default_task_manager'],
                         'doers')

        self.policy.select('notion')
        self.complete(action())
        snapshot = self.request('office_get', conversation_id=conversation)['conversations'][0]
        self.assertEqual((snapshot['work_actions'][0]['state'], snapshot['work_actions'][0]['error']),
                         ('failed', 'task_manager_policy_changed'))
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_work_items').fetchone()[0], 0)

    def test_doers_aba_revision_change_rejects_a_stale_native_turn(self):
        conversation = self.create()
        self.office.tick()
        self.policy.select('notion')
        self.policy.select('doers')

        self.complete(action())
        snapshot = self.request('office_get', conversation_id=conversation)['conversations'][0]
        self.assertEqual((snapshot['work_actions'][0]['state'], snapshot['work_actions'][0]['error']),
                         ('failed', 'task_manager_policy_changed'))
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_work_items').fetchone()[0], 0)

    def test_policy_change_during_completion_rolls_back_the_native_write(self):
        conversation = self.create()
        self.office.tick()
        # First completion read returns Doers, then changes the shared authority.
        # The post-mutation check must observe Notion and rollback the savepoint.
        self.policy.after_get = lambda: self.policy.select('notion')

        self.complete(action())
        snapshot = self.request('office_get', conversation_id=conversation)['conversations'][0]
        self.assertEqual((snapshot['work_actions'][0]['state'], snapshot['work_actions'][0]['error']),
                         ('failed', 'task_manager_policy_busy'))
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_work_items').fetchone()[0], 0)

    def test_injected_policy_without_lease_never_falls_back_to_doers(self):
        class ReadOnlyPolicy:
            @staticmethod
            def get(organization_id, agent_id, profile_id):
                return {'manager': 'doers', 'revision': 0}

        self.office.task_manager_policy = ReadOnlyPolicy()
        conversation = self.create()
        self.office.tick()
        self.complete(action())

        snapshot = self.request('office_get', conversation_id=conversation)['conversations'][0]
        self.assertEqual((snapshot['work_actions'][0]['state'], snapshot['work_actions'][0]['error']),
                         ('failed', 'task_manager_policy_lease_unavailable'))
        with self.assertRaises(BrokerError) as blocked:
            self.request('office_work_create', body={
                'title': 'Não gravar sem lease', 'idempotency_key': str(uuid4()),
            })
        self.assertEqual(blocked.exception.code, 'task_manager_policy_lease_unavailable')
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_work_items').fetchone()[0], 0)

    def test_shared_lease_remains_active_through_the_local_commit(self):
        leased = DummyTaskManagerPolicy()
        self.office.task_manager_policy = leased
        observed = {}

        def before_finish():
            external = sqlite3.connect(self.path)
            try:
                observed['committed_rows'] = external.execute(
                    'SELECT count(*) FROM office_work_items').fetchone()[0]
            finally:
                external.close()
            try:
                leased.select('notion')
            except BrokerError as exc:
                observed['selection_error'] = exc.code

        leased.before_finish = before_finish
        conversation = self.create()
        self.office.tick()
        self.complete(action())

        snapshot = self.request('office_get', conversation_id=conversation)['conversations'][0]
        self.assertEqual(snapshot['work_actions'][0]['state'], 'created')
        self.assertEqual(observed, {'committed_rows': 1, 'selection_error': 'task_manager_policy_busy'})
        leased.select('notion')
        self.assertEqual(leased.get(ORG_A)['manager'], 'notion')

    def test_real_fixed_runtime_client_leases_the_specialist_write(self):
        authority = OrganizationTaskManagerPolicy(
            str(Path(self.temp.name) / 'organization-policy.sqlite'),
            runtime_readiness=lambda organization: organization == ORG_A, activation_enabled=True)
        self.addCleanup(authority.close)
        self.office.task_manager_policy = TaskManagerPolicyClient(TaskManagerRuntimeBroker(
            authority, ORG_A, AGENT_A, ('default', 'comercial')))

        conversation = self.create()
        self.office.tick()
        self.complete(action())

        snapshot = self.request('office_get', conversation_id=conversation)['conversations'][0]
        self.assertEqual(snapshot['work_actions'][0]['state'], 'created')
        lease = authority.db.execute(
            'SELECT profile,state FROM organization_task_manager_leases').fetchone()
        self.assertEqual((lease['profile'], lease['state']), ('comercial', 'completed'))
        self.assertEqual(authority.set(
            ORG_A, USER_A, 'notion', 0, str(uuid4())), {'manager': 'notion', 'revision': 1})

    def test_direct_native_mutation_holds_the_same_runtime_lease(self):
        authority = OrganizationTaskManagerPolicy(
            str(Path(self.temp.name) / 'direct-policy.sqlite'),
            runtime_readiness=lambda organization: organization == ORG_A, activation_enabled=True)
        self.addCleanup(authority.close)
        self.office.task_manager_policy = TaskManagerPolicyClient(TaskManagerRuntimeBroker(
            authority, ORG_A, AGENT_A, ('default', 'comercial')))
        original = self.office.work_registry.request
        observed = {}

        def during_lease(operation, context, **kwargs):
            try:
                authority.set(ORG_A, USER_A, 'notion', 0, str(uuid4()))
            except BrokerError as exc:
                observed['selection_error'] = exc.code
            return original(operation, context, **kwargs)

        self.office.work_registry.request = during_lease
        created = self.request('office_work_create', body={
            'title': 'Tarefa direta protegida', 'idempotency_key': str(uuid4()),
        })['item']
        self.assertEqual(created['title'], 'Tarefa direta protegida')
        self.assertEqual(observed['selection_error'], 'task_manager_policy_busy')
        lease = authority.db.execute(
            'SELECT profile,state FROM organization_task_manager_leases').fetchone()
        self.assertEqual((lease['profile'], lease['state']), ('default', 'completed'))

    def test_native_task_operations_are_blocked_but_workspace_documents_remain_writable(self):
        self.policy.select('notion')
        with self.assertRaises(BrokerError) as blocked:
            self.request('office_work_list')
        self.assertEqual((blocked.exception.code, blocked.exception.status),
                         ('external_task_manager_active', 409))

        page = self.request('office_work_workspace_pages_create', body={
            'title': 'Documento preservado', 'idempotency_key': str(uuid4()),
        })['item']
        self.assertEqual(page['title'], 'Documento preservado')
        self.assertEqual(self.request('office_work_workspace_pages_list')['pages'][0]['id'], page['id'])
        self.assertEqual(self.request('office_work_workspace_databases_list'), {'databases': [], 'views': []})

    def test_invalid_policy_fails_closed(self):
        self.policy.values[ORG_A] = {'manager': 'unknown', 'revision': 2}
        with self.assertRaises(BrokerError) as blocked:
            self.request('office_work_list')
        self.assertEqual(blocked.exception.code, 'task_manager_policy_invalid')

    def test_injected_policy_outage_blocks_native_tasks_without_blocking_workspace(self):
        self.policy.fail = True
        with self.assertRaises(BrokerError) as blocked:
            self.request('office_work_list')
        self.assertEqual(blocked.exception.code, 'task_manager_policy_unavailable')
        self.assertEqual(self.request('office_work_workspace_pages_list'), {'pages': []})

    def test_policy_outage_at_completion_keeps_chat_readable_and_fails_closed(self):
        conversation = self.create()
        self.office.tick()
        self.policy.fail = True
        self.complete(action())

        snapshot = self.request('office_get', conversation_id=conversation)['conversations'][0]
        self.assertEqual((snapshot['work_actions'][0]['state'], snapshot['work_actions'][0]['error']),
                         ('failed', 'task_manager_policy_unavailable'))
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_work_items').fetchone()[0], 0)

    def test_shared_policy_guards_two_office_databases_and_keeps_other_org_doers(self):
        self.policy.select('notion')
        second_temp = tempfile.TemporaryDirectory()
        second_native = FakeNative()
        second = OfficeActions({'bindings': [
            {'organization_id': ORG_A, 'agent_id': AGENT_B, 'profiles': ['default', 'comercial']},
            {'organization_id': ORG_B, 'agent_id': AGENT_B, 'profiles': ['default', 'comercial']},
        ]}, str(Path(second_temp.name) / 'office.sqlite'), native=second_native,
            task_manager_policy=self.policy)
        self.addCleanup(second_temp.cleanup)
        self.addCleanup(second.db.close)

        def finish(office, native, organization, agent):
            conversation = office.request('office_create', organization, agent, actor_id=USER_A, body={
                'kind': 'chat', 'profile_ids': ['comercial'], 'message': 'Cadastre a tarefa.',
                'idempotency_key': str(uuid4()),
            }, chat_work_context=self.authority())['conversation_id']
            office.tick()
            native.complete(action())
            office.tick()
            return office.request('office_get', organization, agent, actor_id=USER_A,
                                  conversation_id=conversation)['conversations'][0]

        first = finish(self.office, self.native, ORG_A, AGENT_A)
        second_scope = finish(second, second_native, ORG_A, AGENT_B)
        self.assertEqual(first['work_actions'][0]['error'], 'external_task_manager_active')
        self.assertEqual(second_scope['work_actions'][0]['error'], 'external_task_manager_active')
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_work_items').fetchone()[0], 0)
        self.assertEqual(second.db.execute('SELECT count(*) FROM office_work_items').fetchone()[0], 0)

        other = finish(second, second_native, ORG_B, AGENT_B)
        self.assertEqual(other['work_actions'][0]['state'], 'created')
        self.assertEqual(second.db.execute(
            'SELECT count(*) FROM office_work_items WHERE organization=?', (ORG_B,)).fetchone()[0], 1)

    def test_external_policy_applies_to_primary_and_new_specialist_profiles(self):
        self.policy.select('notion')
        extra_temp = tempfile.TemporaryDirectory()
        extra_native = FakeNative()
        extra = OfficeActions({'bindings': [{
            'organization_id': ORG_A, 'agent_id': AGENT_B,
            'profiles': ['default', 'especialista-novo'],
        }]}, str(Path(extra_temp.name) / 'office.sqlite'), native=extra_native,
            task_manager_policy=self.policy)
        self.addCleanup(extra_temp.cleanup)
        self.addCleanup(extra.db.close)

        for profile in ('default', 'especialista-novo'):
            with self.subTest(profile=profile):
                conversation = extra.request('office_create', ORG_A, AGENT_B, actor_id=USER_A, body={
                    'kind': 'chat', 'profile_ids': [profile], 'message': 'Cadastre a tarefa.',
                    'idempotency_key': str(uuid4()),
                }, chat_work_context=self.authority())['conversation_id']
                extra.tick()
                submission = [call for call in extra_native.calls if call[1] == 'POST'][-1]
                context = json.loads(submission[4]['instructions'].rsplit('\n', 1)[1])
                self.assertEqual((context['current_profile_id'], context['default_task_manager']),
                                 (profile, 'notion'))
                extra_native.complete(action().replace('comercial', profile))
                extra.tick()
                snapshot = extra.request('office_get', ORG_A, AGENT_B, actor_id=USER_A,
                                         conversation_id=conversation)['conversations'][0]
                self.assertEqual(snapshot['work_actions'][0]['error'], 'external_task_manager_active')
        self.assertEqual(extra.db.execute('SELECT count(*) FROM office_work_items').fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
