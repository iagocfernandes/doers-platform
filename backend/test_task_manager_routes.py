"""Owner-scoped manager routes; all integrations are in-memory fixtures."""
import unittest
from uuid import uuid4
from fastapi import FastAPI
from fastapi.testclient import TestClient
from backend.task_manager_routes import register_task_manager_routes
from backend import integration_capabilities as access
from backend import notion_office as notion

ORG, AGENT, ACTOR, PROFILE = str(uuid4()), str(uuid4()), str(uuid4()), 'default'


class Client:
    def __init__(self):
        self.manager, self.revision, self.ready, self.notion = 'doers', 0, True, True
    def request(self, operation, org, agent, **kwargs):
        scope = {'organization_id': org, 'agent_id': agent, 'profile_id': kwargs['profile_id']}
        if operation == access.CAPABILITY_OPERATION:
            return access.capability((org, agent, PROFILE), 'notion', access.OFFICE_CHAT, 'connected',
                account_ref='a'*64, names=(notion.CREATE, notion.UPDATE) if self.notion else (),
                reason=None if self.notion else 'integration_authorization_required',
                destination={'source_id': '11111111-1111-4111-8111-111111111111',
                    'database_id': '22222222-2222-4222-8222-222222222222', 'name': 'Equipe',
                    'title_property': 'Nome', 'status_properties': [{'name': 'Status', 'options': ['Aberto']}],
                    'origin': 'owner'} if self.notion else None, destination_revision=1)
        if operation == 'task_manager_policy_set':
            self.manager, self.revision = kwargs['manager'], self.revision + 1
        return scope | {'manager': self.manager, 'revision': self.revision, 'available': True, 'runtime_ready': self.ready}


class Bindings:
    def __init__(self, client): self.client = client
    def integration_configuration_client(self, org, agent): return self.client


class TaskManagerRoutesTests(unittest.TestCase):
    def setUp(self):
        self.role, self.broker = 'owner', Client()
        app = FastAPI()
        register_task_manager_routes(app, agent_context=lambda req, org, agent, mutate=False:
            ({'id': ACTOR}, 'fixture', ORG, AGENT), member_role=lambda *_: self.role, bindings=Bindings(self.broker))
        self.client = TestClient(app, base_url='http://127.0.0.1:4187')
        self.addCleanup(self.client.close)
        self.path = f'/api/agents/{AGENT}/task-manager?organization_id={ORG}&profile_id={PROFILE}'
        self.headers = {'X-Doers-Client': 'panel', 'Origin': 'http://127.0.0.1:4187'}
    def test_owner_selects_only_with_authorized_destination(self):
        self.assertTrue(self.client.get(self.path, headers=self.headers).json()['notion_ready'])
        body = {'manager': 'notion', 'expected_revision': 0, 'idempotency_key': str(uuid4())}
        self.assertEqual(self.client.post(self.path, headers=self.headers, json=body).json()['manager'], 'notion')
        self.broker.notion = False
        body['idempotency_key'] = str(uuid4())
        self.assertEqual(self.client.post(self.path, headers=self.headers, json=body).status_code, 409)
    def test_uncovered_runtime_blocks_selection(self):
        self.broker.ready = False
        result = self.client.post(self.path, headers=self.headers, json={
            'manager': 'notion', 'expected_revision': 0, 'idempotency_key': str(uuid4())})
        self.assertEqual(result.status_code, 503)
        self.assertEqual(self.broker.manager, 'doers')

    def test_non_owner_cannot_change_policy(self):
        self.role = 'operator'
        result = self.client.post(self.path, headers=self.headers, json={
            'manager': 'notion', 'expected_revision': 0, 'idempotency_key': str(uuid4())})
        self.assertEqual(result.status_code, 403)
        self.assertEqual(self.broker.manager, 'doers')
