"""Typed comment mentions use live organization authority and never imply execution."""
import unittest
from unittest.mock import patch
from uuid import uuid4

from backend import test_office_work_deliveries as fixtures
from backend.test_platform import ORG_A, USER_A, USER_B, AGENT_A, AGENT_B


class CommentMentionTests(unittest.TestCase):
    setUp = fixtures.WorkDeliveryTests.setUp
    tearDown = fixtures.WorkDeliveryTests.tearDown
    request = fixtures.WorkDeliveryTests.request
    create = fixtures.WorkDeliveryTests.create
    item = fixtures.WorkDeliveryTests.item
    assert_error = fixtures.WorkDeliveryTests.assert_error

    def body(self, task, targets):
        tokens = ['@[' + target['type'] + ':' + target['id'] +
                  (':' + target['profile_id'] if target['type'] == 'agent' else '') + ']' for target in targets]
        return {'text': ' '.join(tokens) + ' confira os dados.', 'mentions': targets,
                'expected_revision': task['revision'], 'idempotency_key': str(uuid4())}

    def test_multiple_people_and_profiles_without_delivery_or_execution(self):
        task = self.create()
        targets = [{'type': 'user', 'id': USER_B}, {'type': 'agent', 'id': AGENT_A, 'profile_id': 'product-engineer'},
                   {'type': 'agent', 'id': AGENT_B, 'profile_id': 'default'},
                   {'type': 'agent', 'id': AGENT_B, 'profile_id': 'specialist'}]
        body = self.body(task, targets)
        authority = {'mention_user_ids': [USER_B], 'mention_agent_profiles': [{'id': AGENT_A, 'profile_id': 'product-engineer'}, {'id': AGENT_B, 'profile_id': 'default'}, {'id': AGENT_B, 'profile_id': 'specialist'}]}
        result = self.request('comment_create', work_id=task['id'], body=body, **authority)
        self.assertIsNone(result['comment']['execution_id'])
        self.assertEqual(result['comment']['mentions'], targets)
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_work_executions').fetchone()[0], 0)
        replay = self.request('comment_create', work_id=task['id'], body=body, **authority)
        self.assertEqual(result['comment'], replay['comment'])
        # Revocation wins even over an old idempotency key.
        self.assert_error('work_mention_unavailable', self.request, 'comment_create', work_id=task['id'], body=body,
                          mention_agent_profiles=[{'id': AGENT_A, 'profile_id': 'product-engineer'}, {'id': AGENT_B, 'profile_id': 'default'}])

    def test_foreign_users_agents_and_profile_fallback_are_denied(self):
        task = self.create()
        targets = [{'type': 'user', 'id': USER_B}, {'type': 'agent', 'id': AGENT_B, 'profile_id': 'default'},
                   {'type': 'agent', 'id': AGENT_A, 'profile_id': 'missing'},
                   {'type': 'agent', 'id': AGENT_B, 'profile_id': 'product-engineer'}]
        for target in targets:
            with self.subTest(target=target):
                authority = {} if target in targets[:2] else {'mention_agent_profiles': [{'id': AGENT_A, 'profile_id': 'product-engineer'}, {'id': AGENT_B, 'profile_id': 'default'}]}
                self.assert_error('work_mention_unavailable', self.request, 'comment_create', work_id=task['id'],
                                  body=self.body(task, [target]), **authority)
        target = {'type': 'user', 'id': USER_B}
        self.assert_error('work_mention_required', self.request, 'comment_create', work_id=task['id'],
                          body=self.body(task, [target]) | {'text': '@Pessoa'}, mention_user_ids=[USER_B])


class CommentMentionApiTests(unittest.TestCase):
    setUp = fixtures.WorkDeliveryApiTests.setUp
    tearDown = fixtures.WorkDeliveryApiTests.tearDown
    headers = fixtures.WorkDeliveryApiTests.headers
    upstream = fixtures.WorkDeliveryApiTests.upstream
    path = fixtures.WorkDeliveryApiTests.path

    def test_directory_and_write_authority_are_current_and_server_owned(self):
        member = {'id': USER_B, 'name': 'Ana Silva', 'role': 'operator'}
        agent = {'organization_id': ORG_A, 'id': AGENT_A, 'name': 'Steve', 'status': 'active'}
        with patch.object(self.gateway, 'work_members', return_value=[member]) as members, \
             patch.object(self.gateway, 'agents', return_value=[agent]) as agents, \
             patch.object(self.bindings, 'operation', return_value={'profiles': [{'id': 'default', 'name': 'Steve', 'available': True}]}) as profiles:
            response = self.client.get(self.path('/members'), headers=self.headers())
            self.assertEqual(response.json()['mention_agents'], [{'id': AGENT_A, 'name': 'Steve', 'profiles': [{'id': 'default', 'name': 'Steve'}], 'available': True}])
            self.assertEqual(response.json()['mention_agent_id'], AGENT_A)
            body = {'text': '@[user:' + USER_B + '] confira.', 'mentions': [{'type': 'user', 'id': USER_B}],
                    'expected_revision': 1, 'idempotency_key': str(uuid4())}
            with patch.object(self.gateway, 'require_operator'):
                response = self.client.post(self.path('/'+str(uuid4())+'/comments'), json=body,
                                            headers=self.headers() | {'Origin': 'http://127.0.0.1:4187'})
            self.assertEqual(response.status_code, 200)
            _, kwargs = self.action_calls.pop()
            self.assertEqual(kwargs['mention_user_ids'], [USER_B])
            self.assertEqual(kwargs['mention_agent_profiles'], [])
            self.assertEqual(members.call_count, 2)
            self.assertEqual(agents.call_count, 4)  # Context authorization plus live mention directory.

    def test_profile_directory_paginates_all_bindings_and_fails_closed(self):
        from backend.operations import BrokerError
        agents = [{'organization_id': ORG_A, 'id': agent, 'name': 'Agente', 'status': 'active'}
                  for agent in [AGENT_A] + [str(uuid4()) for _ in range(9)]]
        def rows(user, token, organization, agent_id=None):
            return [agents[0]] if agent_id else agents
        response_data = {'profiles': [{'id': 'specialist', 'name': 'Nome Sobrenome', 'visible': True,
                                       'available': True, 'soul': 'private never expose'},
                                      {'id': 'hidden', 'name': 'Oculto', 'visible': False, 'available': True}]}
        with patch.object(self.gateway, 'work_members', return_value=[]), \
             patch.object(self.gateway, 'agents', side_effect=rows), \
             patch.object(self.bindings, 'operation', return_value=response_data) as profiles:
            first = self.client.get(self.path('/members'), headers=self.headers()).json()
            self.assertEqual(len(first['mention_agents']), 8)
            self.assertEqual(first['mention_agent_next_offset'], 8)
            self.assertEqual(profiles.call_count, 8)
            second = self.client.get(self.path('/members')+'&agent_offset=8', headers=self.headers()).json()
            self.assertEqual(len(second['mention_agents']), 2)
            self.assertIsNone(second['mention_agent_next_offset'])
            self.assertEqual(first['mention_agents'][0]['profiles'], [{'id': 'specialist', 'name': 'Nome Sobrenome'}])
            self.assertNotIn('private', str(first))
            profiles.side_effect = BrokerError('broker_unavailable', 503)
            unavailable = self.client.get(self.path('/members'), headers=self.headers()).json()
            self.assertTrue(all(not agent['available'] and agent['profiles'] == [] for agent in unavailable['mention_agents']))

    def test_named_profile_in_other_binding_is_rechecked_before_write(self):
        agents = [{'organization_id': ORG_A, 'id': agent, 'name': 'Agente', 'status': 'active'}
                  for agent in [AGENT_A, AGENT_B]]
        def rows(user, token, organization, agent_id=None):
            return [agents[0]] if agent_id else agents
        body = {'text': '@[agent:'+AGENT_B+':specialist] confira.',
                'mentions': [{'type': 'agent', 'id': AGENT_B, 'profile_id': 'specialist'}],
                'expected_revision': 1, 'idempotency_key': str(uuid4())}
        with patch.object(self.gateway, 'work_members', return_value=[]), \
             patch.object(self.gateway, 'agents', side_effect=rows), \
             patch.object(self.gateway, 'require_operator'), \
             patch.object(self.bindings, 'operation', return_value={'profiles': [{'id': 'specialist', 'name': 'Especialista', 'available': True}]}) as profiles:
            response = self.client.post(self.path('/'+str(uuid4())+'/comments'), json=body,
                                        headers=self.headers() | {'Origin': 'http://127.0.0.1:4187'})
            self.assertEqual(response.status_code, 200)
            profiles.assert_called_once_with('profiles_list', ORG_A, AGENT_B)
            _, kwargs = self.action_calls.pop()
            self.assertEqual(kwargs['mention_agent_profiles'], [{'id': AGENT_B, 'profile_id': 'specialist'}])
