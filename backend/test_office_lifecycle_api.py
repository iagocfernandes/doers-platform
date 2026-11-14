"""Public lifecycle routes retain the existing tenant, actor and write boundary."""
import unittest
from unittest.mock import patch
from uuid import uuid4

from backend import test_office_actions as actions_fixture
from backend.test_platform import ORG_A, AGENT_A, USER_A


class OfficeLifecycleApiTests(unittest.TestCase):
    setUp = actions_fixture.OfficeActionApiTests.setUp
    tearDown = actions_fixture.OfficeActionApiTests.tearDown
    headers = actions_fixture.OfficeActionApiTests.headers
    upstream = actions_fixture.OfficeActionApiTests.upstream

    def test_history_queries_forward_only_typed_bounded_pagination(self):
        base = f'/api/agents/{AGENT_A}/office/conversations'
        response = self.client.get(base, params={'organization_id': ORG_A, 'kind': 'meeting', 'cursor': 'opaque'}, headers=self.headers())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.action_calls[-1], (('office_list', ORG_A, AGENT_A), {'actor_id': USER_A, 'kind': 'meeting', 'cursor': 'opaque'}))
        cid = str(uuid4())
        response = self.client.get(base + '/' + cid, params={'organization_id': ORG_A, 'before': 'message-page'}, headers=self.headers())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.action_calls[-1], (('office_get', ORG_A, AGENT_A), {'actor_id': USER_A, 'conversation_id': cid, 'before': 'message-page'}))
        before = len(self.action_calls)
        self.assertEqual(self.client.get(base, params={'organization_id': ORG_A, 'cursor': 'x' * 513}, headers=self.headers()).status_code, 422)
        self.assertEqual(len(self.action_calls), before)
        self.assertEqual(response.headers['cache-control'], 'no-store')

    def test_review_and_close_require_operator_and_same_origin(self):
        cid = str(uuid4())
        origin = {'Origin': 'http://127.0.0.1:4187'}
        for action, body in [('review', {'result_id': str(uuid4())}), ('close', {'round_id': str(uuid4())})]:
            path = f'/api/agents/{AGENT_A}/office/conversations/{cid}/{action}?organization_id={ORG_A}'
            self.assertEqual(self.client.post(path, headers=self.headers(), json=body).status_code, 400)
            self.assertEqual(self.client.post(path, headers=self.headers() | origin, json=body).status_code, 403)
            self.assertEqual(self.action_calls, [])
            with patch.object(self.gateway, 'require_operator') as check:
                response = self.client.post(path, headers=self.headers() | origin, json=body)
                self.assertEqual(response.status_code, 200)
                check.assert_called_once()
            self.assertEqual(self.action_calls.pop(), (('office_' + action, ORG_A, AGENT_A), {'actor_id': USER_A, 'body': body, 'conversation_id': cid}))
            self.assertEqual(self.client.post(path, headers=self.headers() | {'Origin': 'https://other.test'}, json=body).status_code, 403)

    def test_foreign_tenant_and_missing_session_never_reach_bridge(self):
        path = f'/api/agents/{AGENT_A}/office/conversations/{uuid4()}?organization_id={ORG_A}'
        self.assertEqual(self.client.get(path, headers=self.headers('token-b')).status_code, 404)
        self.assertEqual(self.client.get(path, headers={'X-Doers-Client': 'panel'}).status_code, 401)
        self.assertEqual(self.action_calls, [])


if __name__ == '__main__':
    unittest.main()
