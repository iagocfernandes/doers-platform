"""Test durable Office groups with a mocked native runtime and real SQLite."""
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from backend.app import create_app
from backend.office_actions import OfficeActions
from backend.operations import BrokerError
from backend.test_office_actions import FakeNative
from backend import test_platform as platform
from backend.test_platform import AGENT_A, AGENT_B, ORG_A, ORG_B, USER_A, USER_B

PROFILES = ['default', 'comercial', 'product-engineer', 'ops-operator', 'extra']


class OfficeGroupTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = str(Path(self.temp.name) / 'office.sqlite')
        self.config = {'bindings': [
            {'organization_id': organization, 'agent_id': agent, 'profiles': PROFILES}
            for organization, agent in ((ORG_A, AGENT_A), (ORG_A, AGENT_B), (ORG_B, AGENT_B))
        ]}
        self.native = FakeNative()
        self.office = OfficeActions(self.config, self.path, native=self.native)
        self.addCleanup(lambda: self.office.db.close())

    def request(self, operation, scope=(ORG_A, AGENT_A, USER_A), **options):
        return self.office.request(operation, *scope[:2], actor_id=scope[2],
                                   conversations_pilot=scope[0] == ORG_A, **options)

    def create(self, **changes):
        body = {'kind': 'group', 'title': 'Equipe comercial', 'profile_ids': ['comercial', 'default'],
                'idempotency_key': str(uuid4()), **changes}
        result = self.request('office_create', body=body)
        return body, result['conversation_id']

    def detail(self, conversation):
        return self.request('office_get', conversation_id=conversation)['conversations'][0]

    def send(self, conversation, message='Pedido ao grupo', **changes):
        body = {'message': message, 'idempotency_key': str(uuid4()), **changes}
        self.request('office_message', conversation_id=conversation, body=body)
        return body

    def dispatches(self):
        return [call for call in self.native.calls if call[1] == 'POST' and call[2] is None]

    def test_creates_empty_named_group_that_survives_restart_without_a_run(self):
        body, cid = self.create(profile_ids=PROFILES[:4])
        self.office.tick()
        self.assertEqual(self.dispatches(), [])
        entry = self.detail(cid)
        self.assertEqual(entry['kind'], 'group')
        self.assertEqual(entry['profile_ids'], PROFILES[:4])
        self.assertEqual(entry['status'], 'completed')
        self.assertEqual(entry['default_responder_profile_id'], 'default')
        self.assertEqual(entry['messages'], [])
        self.assertEqual(entry['runs'], [])
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=self.native)
        self.assertEqual(self.request('office_create', body=body)['conversation_id'], cid)
        groups = self.request('office_list', kind='group')
        self.assertTrue(groups['capabilities']['group'])
        self.assertEqual(groups['total_counts']['group'], 1)
        self.assertEqual([row['id'] for row in groups['conversations']], [cid])
        self.assertEqual(self.request('office_list', kind='chat')['conversations'], [])
        with self.assertRaises(BrokerError) as failure:
            self.request('office_create', body={**body, 'title': 'Outra equipe'})
        self.assertEqual(failure.exception.code, 'idempotency_conflict')

    def test_routes_each_turn_to_one_member_and_reuses_their_private_session(self):
        _, cid = self.create(message='Pergunta inicial')
        self.office.tick()
        with self.assertRaises(BrokerError) as failure:
            self.send(cid, target_profile_id='default')
        self.assertEqual(failure.exception.code, 'office_busy')
        self.native.complete('Resposta do Comercial')
        self.office.tick()
        sent = self.send(cid, 'Agora para Steve', target_profile_id='default')
        self.request('office_message', conversation_id=cid, body=sent)
        self.office.tick()
        self.native.complete('Resposta do Steve')
        self.office.tick()
        self.send(cid, 'Volte ao ponto')
        self.office.tick()
        self.native.complete('Continuação do Comercial')
        self.office.tick()
        posts = self.dispatches()
        self.assertEqual([call[0] for call in posts], ['comercial', 'default', 'comercial'])
        self.assertEqual(posts[0][4]['session_id'], posts[2][4]['session_id'])
        self.assertNotEqual(posts[0][4]['session_id'], posts[1][4]['session_id'])
        self.assertIn('Resposta do Comercial', posts[1][4]['instructions'])
        self.assertIn('Pergunta inicial', posts[1][4]['instructions'])
        self.assertNotIn('Agora para Steve', posts[1][4]['instructions'])
        result = self.detail(cid)
        self.assertNotIn('meeting_state', result)
        self.assertEqual(self.request('office_list')['meeting_presence'], [])
        self.assertEqual([(message['role'], message['profile_id']) for message in result['messages']], [
            ('user', None), ('assistant', 'comercial'), ('user', None), ('assistant', 'default'),
            ('user', None), ('assistant', 'comercial'),
        ])
        user_messages = [row for row in result['messages'] if row['role'] == 'user']
        self.assertEqual([message['target_profile_id'] for message in user_messages], ['comercial', 'default', 'comercial'])
        self.assertTrue(all(message['author_user_id'] == USER_A for message in user_messages))
        self.assertEqual(self.office.db.execute("SELECT DISTINCT phase FROM office_runs").fetchall()[0][0], 'participant')

    def test_validates_group_title_members_and_targets(self):
        for body in ({'title': None}, {'title': '  '}, {'profile_ids': ['default']}, {'profile_ids': PROFILES},
                     {'profile_ids': ['default', 'default']}, {'profile_ids': ['default', 'unknown']},
                     {'target_profile_id': 'default'}, {'message': 'Pedido', 'target_profile_id': None},
                     {'message': 'Pedido', 'target_profile_id': 'product-engineer'}):
            with self.subTest(body=body), self.assertRaises(BrokerError) as failure:
                self.create(**body)
            self.assertEqual(failure.exception.code, 'invalid_change')
        _, cid = self.create()
        with self.assertRaises(BrokerError) as failure:
            self.send(cid, target_profile_id='product-engineer')
        self.assertEqual(failure.exception.code, 'invalid_change')
        chat_id = self.request('office_create', body={'kind': 'chat', 'message': 'Chat existente',
            'profile_ids': ['default'], 'idempotency_key': str(uuid4())})['conversation_id']
        with self.assertRaises(BrokerError) as failure:
            self.send(chat_id, target_profile_id='default')
        self.assertEqual(failure.exception.code, 'invalid_change')

    def test_archived_group_target_preserves_history_and_never_falls_back(self):
        _, cid = self.create()
        self.office.bindings[(ORG_A, AGENT_A)] = {'default'}
        with self.assertRaises(BrokerError) as failure:
            self.send(cid)
        self.assertEqual(failure.exception.code, 'profile_archived')
        self.assertEqual(self.detail(cid)['profile_ids'], ['comercial', 'default'])
        self.send(cid, target_profile_id='default')
        self.office.tick()
        self.assertEqual([call[0] for call in self.dispatches()], ['default'])

    def test_keeps_actor_workspace_and_binding_private(self):
        _, cid = self.create()
        for scope in ((ORG_A, AGENT_A, USER_B), (ORG_A, AGENT_B, USER_A), (ORG_B, AGENT_B, USER_A)):
            with self.subTest(scope=scope):
                self.assertEqual(self.request('office_list', scope=scope)['conversations'], [])
                with self.assertRaises(BrokerError) as failure:
                    self.request('office_get', scope=scope, conversation_id=cid)
                self.assertEqual(failure.exception.code, 'not_found')
                with self.assertRaises(BrokerError) as failure:
                    self.request('office_message', scope=scope, conversation_id=cid,
                                 body={'message': 'Outro escopo', 'idempotency_key': str(uuid4())})
                self.assertEqual(failure.exception.code, 'not_found')

    def test_group_history_paginated_separately(self):
        groups = {self.create(title=f'Grupo {index}')[1] for index in range(21)}
        first = self.request('office_list', kind='group')
        second = self.request('office_list', kind='group', cursor=first['next_cursor'])
        self.assertEqual(len(first['conversations']), 20)
        self.assertEqual(len(second['conversations']), 1)
        self.assertEqual({row['id'] for row in first['conversations'] + second['conversations']}, groups)
        self.assertFalse(second['has_more'])

    def test_other_bridge_rechecks_admission_after_a_stale_read(self):
        _, cid = self.create()
        other = OfficeActions(self.config, self.path, native=self.native)
        self.addCleanup(other.db.close)
        scope = (ORG_A, AGENT_A, USER_A)
        with other._group_scope(ORG_A):
            stale = other._owned(scope, cid)
            sent = self.send(cid, target_profile_id='default')
            self.assertEqual(other.add_message(scope, stale, sent)['conversation_id'], cid)
            with self.assertRaises(BrokerError) as failure:
                other.add_message(scope, stale, dict(sent, idempotency_key=str(uuid4())))
        self.assertEqual(failure.exception.code, 'office_busy')
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_runs WHERE conversation=?', (cid,)).fetchone()[0], 1)


class OfficeGroupApiTests(unittest.TestCase):
    headers = platform.PlatformTests.headers
    upstream = platform.PlatformTests.upstream
    tearDown = platform.PlatformTests.tearDown

    def setUp(self):
        platform.PlatformTests.setUp(self)
        self.settings = replace(self.settings, conversations_pilot_orgs=frozenset({ORG_A}))
        config = {'bindings': [{'organization_id': org, 'agent_id': agent, 'profiles': PROFILES}
                               for org, agent in ((ORG_A, AGENT_A), (ORG_B, AGENT_B))]}
        self.office = OfficeActions(config, ':memory:', native=FakeNative())
        self.addCleanup(self.office.db.close)
        self.client.close()
        self.client = TestClient(create_app(settings=self.settings, gateway=self.gateway, bindings=self.bindings,
                                          office_operations=self.office), base_url='http://127.0.0.1:4187')

    def test_group_routes_use_existing_auth_and_exact_actor_boundaries(self):
        path = f'/api/agents/{AGENT_A}/office/conversations'
        params = {'organization_id': ORG_A}
        origin = {'Origin': 'http://127.0.0.1:4187'}
        body = {'kind': 'group', 'title': 'Equipe', 'profile_ids': PROFILES[:2], 'idempotency_key': str(uuid4())}
        self.assertEqual(self.client.post(path, params=params, headers=self.headers(), json=body).status_code, 400)
        self.assertEqual(self.client.post(path, params=params, headers=self.headers() | origin, json=body).status_code, 403)
        memberships = self.gateway.memberships
        def operator_membership(user, token, organization_id=None):
            return [dict(row, role='operator') for row in memberships(user, token, organization_id)]

        with patch.object(self.gateway, 'memberships', side_effect=operator_membership), patch.object(
                self.gateway, 'work_members', return_value=[{'id': USER_A, 'name': 'Operador'}]):
            created = self.client.post(path, params=params, headers=self.headers() | origin, json=body)
            self.assertEqual(created.status_code, 200)
            self.assertTrue(created.json()['capabilities']['group'])
            detail = path + '/' + created.json()['conversation_id']
            response = self.client.post(detail + '/messages', params=params, headers=self.headers() | origin,
                json={'message': 'Ao Comercial', 'target_profile_id': 'comercial', 'idempotency_key': str(uuid4())})
            self.assertEqual(response.status_code, 200)
        listing = self.client.get(path, params=params | {'kind': 'group'}, headers=self.headers())
        self.assertEqual(listing.status_code, 200)
        self.assertEqual(listing.headers['cache-control'], 'no-store')
        self.assertFalse(listing.json()['capabilities']['group'])
        self.assertTrue(listing.json()['read_only'])
        self.assertEqual(listing.json()['total_counts']['group'], 1)
        self.assertEqual(listing.json()['conversations'][0]['messages'][0]['target_profile_id'], 'comercial')
        self.assertEqual(self.client.get(detail, params=params, headers=self.headers('token-b')).status_code, 404)

    def test_pilot_allowlist_defaults_empty_and_requires_organization_ids(self):
        from backend.platform import Settings

        with patch.dict('os.environ', {'DOERS_CONVERSATIONS_PILOT_ORGS': ''}):
            self.assertEqual(Settings.from_env().conversations_pilot_orgs, frozenset())
        with patch.dict('os.environ', {'DOERS_CONVERSATIONS_PILOT_ORGS': f' {ORG_A.upper()}, {ORG_A}, {ORG_B} '}):
            self.assertEqual(Settings.from_env().conversations_pilot_orgs, frozenset({ORG_A, ORG_B}))
        with patch.dict('os.environ', {'DOERS_CONVERSATIONS_PILOT_ORGS': '*'}):
            with self.assertRaisesRegex(ValueError, 'DOERS_CONVERSATIONS_PILOT_ORGS'):
                Settings.from_env()

    def test_non_pilot_org_cannot_use_saved_group_or_alternate_routes(self):
        path = f'/api/agents/{AGENT_B}/office'
        conversations = path + '/conversations'
        params = {'organization_id': ORG_B}
        headers = self.headers('token-b')
        origin = {'Origin': 'http://127.0.0.1:4187'}
        body = {'kind': 'group', 'title': 'Equipe antiga', 'profile_ids': PROFILES[:2],
                'message': 'Conteúdo privado', 'idempotency_key': str(uuid4())}
        scope = (ORG_B, AGENT_B)
        saved = self.office.request('office_create', *scope, actor_id=USER_B, conversations_pilot=True, body=body)
        detail = conversations + '/' + saved['conversation_id']
        run_id = saved['conversations'][0]['runs'][0]['id']
        attachment_body = {'conversation_id': saved['conversation_id'], 'filename': 'note.txt',
                           'mime_type': 'text/plain', 'size_bytes': 1, 'sha256': 'a' * 64,
                           'idempotency_key': str(uuid4())}
        media = self.office.request('office_media_begin', *scope, actor_id=USER_B,
                                    conversations_pilot=True, body=attachment_body)
        attachment = path + '/attachments/' + media['attachment']['id']

        for token, expected in (('token-a', True), ('token-b', False)):
            listing = self.client.get('/api/organizations', headers=self.headers(token))
            self.assertIs(listing.json()['organizations'][0]['conversations_pilot'], expected)
        self.assertEqual(self.client.get(conversations, params=params | {'kind': 'group'}, headers=headers).status_code, 404)
        self.assertEqual(self.client.get(detail, params=params, headers=headers).status_code, 404)
        self.assertEqual(self.client.get(attachment + '/content', params=params, headers=headers).status_code, 404)
        listing = self.client.get(conversations, params=params, headers=headers).json()
        self.assertFalse(listing['capabilities']['group'])
        self.assertNotIn('group', listing['total_counts'])
        self.assertEqual(listing['conversations'], [])

        memberships = self.gateway.memberships
        def owner_membership(user, token, organization_id=None):
            return [dict(row, role='owner') for row in memberships(user, token, organization_id)]

        with patch.object(self.gateway, 'memberships', side_effect=owner_membership), patch.object(
                self.gateway, 'work_members', return_value=[{'id': USER_B, 'name': 'Titular'}]):
            for endpoint, payload in (
                (conversations, body),
                (detail + '/messages', {'message': 'Tentativa', 'idempotency_key': str(uuid4())}),
                (path + '/runs/' + run_id + '/stop', {}),
                (path + '/attachments', attachment_body),
                (attachment + '/discard', {}),
            ):
                with self.subTest(endpoint=endpoint):
                    response = self.client.post(endpoint, params=params, headers=headers | origin, json=payload)
                    self.assertEqual(response.status_code, 404)
            # An unrelated chat/reunion in the same authenticated scope still works.
            for kind, profiles in (('chat', ['product-engineer']), ('meeting', ['ops-operator', 'extra'])):
                response = self.client.post(conversations, params=params, headers=headers | origin,
                    json=body | {'kind': kind, 'profile_ids': profiles, 'idempotency_key': str(uuid4())})
                self.assertEqual(response.status_code, 200, response.text)
