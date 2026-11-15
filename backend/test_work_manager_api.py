"""The work manager keeps the same authenticated boundary as legacy tasks."""
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from uuid import uuid4

from backend import test_office_actions as fixtures
from backend.test_platform import ORG_A, AGENT_A, USER_A
from backend.app import create_app
from fastapi.testclient import TestClient


class WorkManagerApiTests(unittest.TestCase):
    setUp = fixtures.OfficeActionApiTests.setUp
    tearDown = fixtures.OfficeActionApiTests.tearDown
    headers = fixtures.OfficeActionApiTests.headers
    upstream = fixtures.OfficeActionApiTests.upstream

    def path(self, suffix=''):
        return f'/api/agents/{AGENT_A}/work{suffix}?organization_id={ORG_A}'

    def test_collections_are_not_interpreted_as_task_ids(self):
        for collection in ('projects', 'properties', 'views'):
            response = self.client.get(self.path('/' + collection), headers=self.headers())
            self.assertEqual(response.status_code, 200)
            self.assertEqual(self.action_calls.pop(), (
                ('office_work_' + collection + '_list', ORG_A, AGENT_A), {'actor_id': USER_A}))

    def test_new_writes_require_operator_and_same_origin(self):
        entity_id = str(uuid4())
        actions = [('post', '/' + name, name + '_create') for name in ('projects', 'properties', 'views')]
        actions += [('patch', '/' + name + '/' + entity_id, name + '_update') for name in ('projects', 'properties', 'views')]
        actions.append(('post', '/' + entity_id + '/execution', 'execute'))
        for method, suffix, operation in actions:
            with self.subTest(operation=operation):
                body = {'idempotency_key': str(uuid4())}
                call = getattr(self.client, method)
                self.assertEqual(call(self.path(suffix), headers=self.headers(), json=body).status_code, 400)
                self.assertEqual(call(self.path(suffix), headers=self.headers() | {'Origin': 'https://foreign.test'}, json=body).status_code, 403)
                self.assertEqual(call(self.path(suffix), headers=self.headers() | {'Origin': 'http://127.0.0.1:4187'}, json=body).status_code, 403)
                self.assertFalse(self.action_calls)
                with patch.object(self.gateway, 'require_operator'):
                    response = call(self.path(suffix), headers=self.headers() | {'Origin': 'http://127.0.0.1:4187'}, json=body)
                self.assertEqual(response.status_code, 200)
                args, kwargs = self.action_calls.pop()
                self.assertEqual(args, ('office_work_' + operation, ORG_A, AGENT_A))
                self.assertEqual(kwargs['actor_id'], USER_A)
                self.assertEqual(kwargs['body'], body)
                if operation.endswith('_update'):
                    self.assertEqual(kwargs['entity_id'], entity_id)
                elif operation == 'execute':
                    self.assertEqual(kwargs['work_id'], entity_id)

    def test_pagination_is_forwarded_and_bounded(self):
        response = self.client.get(self.path() + '&offset=100&limit=100', headers=self.headers())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.action_calls.pop()[1], {'actor_id': USER_A, 'offset': 100, 'limit': 100})
        for offset in ('-1', str(2 ** 31), 'not-an-integer'):
            self.assertEqual(self.client.get(self.path() + '&offset=' + offset, headers=self.headers()).status_code, 422)
        self.revoked = True
        self.assertEqual(self.client.get(self.path('/projects'), headers=self.headers()).status_code, 404)
        self.assertFalse(self.action_calls)

    def test_viewers_cannot_receive_mutation_capabilities(self):
        actions = SimpleNamespace(request=lambda *args, **kwargs: {'work_items': [], 'capabilities': {
            name: True for name in ('create', 'update', 'projects', 'properties', 'views', 'execute', 'schedule', 'cancel_execution')}})
        with TestClient(create_app(settings=self.settings, gateway=self.gateway, bindings=self.bindings,
                                   office_operations=actions), base_url='http://127.0.0.1:4187') as client:
            response = client.get(self.path(), headers=self.headers())
        self.assertEqual(response.status_code, 200)
        self.assertFalse(any(response.json()['capabilities'].values()))
