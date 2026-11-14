import unittest
from unittest.mock import patch
from uuid import uuid4

from backend import test_office_actions as fixtures
from backend.test_platform import ORG_A, AGENT_A, USER_A


class WorkApiTests(unittest.TestCase):
    setUp = fixtures.OfficeActionApiTests.setUp
    tearDown = fixtures.OfficeActionApiTests.tearDown
    headers = fixtures.OfficeActionApiTests.headers
    upstream = fixtures.OfficeActionApiTests.upstream

    def path(self, suffix=''):
        return f'/api/agents/{AGENT_A}/work{suffix}?organization_id={ORG_A}'

    def test_reads_are_scoped_and_viewers_cannot_mutate(self):
        response = self.client.get(self.path(), headers=self.headers())
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()['capabilities']['create'])
        self.assertEqual(self.action_calls.pop(), (('office_work_list', ORG_A, AGENT_A), {'actor_id': USER_A, 'limit': 100}))
        self.assertEqual(self.client.get(self.path(), headers=self.headers('token-b')).status_code, 404)
        self.assertEqual(self.client.get(self.path(), headers={'X-Doers-Client': 'panel'}).status_code, 401)
        for method, path in [('post', self.path()), ('patch', self.path('/'+str(uuid4())))]:
            response = getattr(self.client, method)(path, headers=self.headers()|{'Origin': 'http://127.0.0.1:4187'}, json={'title': 'No permission'})
            self.assertEqual(response.status_code, 403)
        self.assertFalse(self.action_calls)

    def test_same_origin_operator_writes_and_exact_id_forwarding(self):
        work_id = str(uuid4())
        for method, operation, suffix in [('post', 'create', ''), ('patch', 'update', '/'+work_id)]:
            path = self.path(suffix)
            body = {'title': 'Explicit commitment', 'idempotency_key': str(uuid4())}
            self.assertEqual(getattr(self.client, method)(path, headers=self.headers(), json=body).status_code, 400)
            self.assertEqual(getattr(self.client, method)(path, headers=self.headers()|{'Origin': 'https://foreign.test'}, json=body).status_code, 403)
            with patch.object(self.gateway, 'require_operator') as check:
                response = getattr(self.client, method)(path, headers=self.headers()|{'Origin': 'http://127.0.0.1:4187'}, json=body)
                self.assertEqual(response.status_code, 200)
                self.assertEqual(check.call_count, 2)
            args, kwargs = self.action_calls.pop()
            self.assertEqual(args, ('office_work_'+operation, ORG_A, AGENT_A))
            self.assertEqual(kwargs['actor_id'], USER_A)
            self.assertEqual(kwargs['body'], body)
            if suffix:
                self.assertEqual(kwargs['work_id'], work_id)
            self.assertEqual(response.headers['cache-control'], 'no-store')

    def test_bounded_filters_and_revocation_precede_store_access(self):
        self.assertEqual(self.client.get(self.path()+'&limit=101', headers=self.headers()).status_code, 422)
        self.assertEqual(self.client.get(self.path()+'&q='+'x'*161, headers=self.headers()).status_code, 422)
        self.revoked = True
        self.assertEqual(self.client.get(self.path(), headers=self.headers()).status_code, 404)
        self.assertFalse(self.action_calls)
