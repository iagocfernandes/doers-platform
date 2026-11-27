"""Fail-closed Office guards for an organization-selected external task manager."""
import json
import tempfile
import unittest
from pathlib import Path
from uuid import uuid4

from backend.office_actions import OfficeActions
from backend.office_work_proposals import TIMEZONE
from backend.operations import BrokerError
from backend.test_office_actions import FakeNative
from backend.test_platform import ORG_A, ORG_B, AGENT_A, AGENT_B, USER_A, USER_B


class DummyTaskManagerPolicy:
    def __init__(self, manager='doers', revision=0):
        self.values = {ORG_A: {'manager': manager, 'revision': revision}}
        self.fail = False

    def get(self, organization_id):
        if self.fail:
            raise OSError('fixture authority unavailable')
        return dict(self.values.get(organization_id, {'manager': 'doers', 'revision': 0}))

    def select(self, manager, organization_id=ORG_A):
        previous = self.values.get(organization_id, {'manager': 'doers', 'revision': 0})
        self.values[organization_id] = {'manager': manager, 'revision': previous['revision'] + 1}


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
                         ('failed', 'external_task_manager_active'))
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_work_items').fetchone()[0], 0)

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


if __name__ == '__main__':
    unittest.main()
