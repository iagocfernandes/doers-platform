"""Local panel-to-Hermes acceptance using the real shared policy and a fake Notion."""
from uuid import uuid4

from backend.operations import BrokerError
from backend.organization_task_manager_policy import TaskManagerPolicyClient, TaskManagerRuntimeBroker
from backend.test_notion_office_flow import NotionOfficeAcceptanceTests, ORG, AGENT, PROFILE
from backend.test_integration_capabilities import ACTOR


class TaskManagerNotionPathTests(NotionOfficeAcceptanceTests):
    def test_owner_selects_notion_then_steve_creates_and_edits(self):
        # A verified directory is supplied by this fixture only, not asserted for deployment.
        authority = self.integrations.task_manager_policy
        authority.activation_enabled = True
        authority.runtime_readiness = lambda organization: organization == ORG
        self.office.task_manager_policy = TaskManagerPolicyClient(TaskManagerRuntimeBroker(
            authority, ORG, AGENT, ('default', PROFILE)))
        selected = self.request('POST', '/task-manager', json={
            'manager': 'notion', 'expected_revision': 0, 'idempotency_key': str(uuid4()),
        })
        self.assertEqual((selected['manager'], selected['revision']), ('notion', 1))
        self.assertEqual(authority.get(str(uuid4()))['manager'], 'doers')
        with self.assertRaises(BrokerError) as blocked:
            self.office.request('office_work_list', ORG, AGENT, ACTOR)
        self.assertEqual(blocked.exception.code, 'external_task_manager_active')
        page = self.office.request('office_work_workspace_pages_create', ORG, AGENT, ACTOR,
            body={'title': 'Documento preservado', 'idempotency_key': str(uuid4())})['item']
        self.assertEqual(page['title'], 'Documento preservado')
        self.test_create_update_confirm_readback_and_repeat()
