"""Owner, RPC and Composio evidence for verified organization destinations."""
import base64
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, call
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.guided_integration_service import GuidedIntegrationService
from backend.operations import BrokerError
from backend.platform import Settings, SupabaseGateway
from backend.test_platform import AGENT_A, ORG_A, USER_A
from backend.tool_providers.base import (
    ProviderContext, ProviderNotConnected, ProviderPermissionDenied, ProviderUnavailable, TaskDraft, ToolPreference,
)
from backend.tool_providers.external import ExternalChat, ExternalTasks
from backend.tool_providers.composio import (
    PREPARE_OPERATION, STATUS_OPERATION, VERIFY_OPERATION, authorize_composio_connection,
)
from backend.tool_providers.discovery import DISCOVER_OPERATION, PAGE_SIZE

REVISION = '2026-12-09T15:00:00+00:00'
VERIFIED = '2026-12-09T15:00:01+00:00'
VERIFIER = 'header.' + base64.urlsafe_b64encode(b'{"role":"doers_tool_verifier"}').decode().rstrip('=') + '.sig'
REF = 'f4000000-0000-0000-0000-000000000001'
SLACK = {'destination_id': 'C123', 'team_id': 'T123'}
NOTION_ID = 'f1000000-0000-0000-0000-000000000003'
TEAMS = {'team_id': 'f1000000-0000-0000-0000-000000000004', 'destination_id': '19:test@thread.tacv2'}
TEAMS_GENERAL = TEAMS | {'destination_id': '19:skypespaces_fixture@thread.skype'}
MAPPED = {'title': 'Título', 'assignee': 'Pessoa', 'status': 'Situação',
          'due_at': 'Prazo', 'description': 'Descrição'}
NOTION_SCHEMA = {'id': NOTION_ID, 'properties': {MAPPED[key]: {'type': kind} for key, kind in
    {'title': 'title', 'assignee': 'people', 'status': 'status', 'due_at': 'date', 'description': 'rich_text'}.items()}}
NOTION_PERSON = 'f1000000-0000-0000-0000-000000000009'
NOTION_MAPPING = {'destination_id': NOTION_ID, 'fields': MAPPED, 'assignee_id': NOTION_PERSON,
                  'status_map': {'todo': 'A fazer', 'in_progress': 'Em curso'}}
NOTION_MAPPED_SCHEMA = NOTION_SCHEMA | {'properties': NOTION_SCHEMA['properties'] | {
    MAPPED['status']: {'type': 'status', 'status': {'options': [
        {'id': 'todo', 'name': 'A fazer'}, {'id': 'active', 'name': 'Em curso'},
    ]}},
}}
CLICKUP_SCOPE = {'workspace_id': '42', 'space_id': '3'}
CLICKUP_SPACES = {'spaces': [{'id': '3', 'name': 'Produto'}]}
CLICKUP_FOLDERS = {'folders': [{'id': '4', 'name': 'Equipe'}]}
CLICKUP_MAPPING = {'destination_id': '21', 'assignee_id': '35',
                   'status_map': {'todo': 'open', 'in_progress': 'doing'}}
CLICKUP_MAPPED_LIST = {'id': '21', 'statuses': [{'status': 'open'}, {'status': 'doing'}]}
CLICKUP_MEMBERS = {'members': [{'id': 35, 'username': 'Ana', 'email': 'ana@example.test'},
                              {'id': 36, 'username': 'Outra'}]}


class DestinationRouteTests(unittest.TestCase):
    def setUp(self):
        self.settings = Settings(mode='supabase', supabase_url='https://auth.example.test',
                                 supabase_key='sb_publishable_fixture_key', tool_verification_token=VERIFIER)
        gateway = SupabaseGateway(self.settings, transport=httpx.MockTransport(self.upstream))
        self.role, self.receipt, self.rpc, self.current_revision = 'owner', None, [], REVISION
        self.operations = Mock()
        self.operations.request.return_value = {'profiles': [{'id': 'sales'}]}
        self.broker = Mock()
        self.broker.request.return_value = {'organization_id': ORG_A, 'agent_id': AGENT_A, 'profile_id': 'sales',
                                            'connection_ref': REF, 'verified_at': VERIFIED}
        self.broker.request.side_effect = self.proof_reply
        bindings = Mock()
        bindings.integration_configuration_client.return_value = self.broker
        self.client = TestClient(create_app(settings=self.settings, gateway=gateway, bindings=bindings,
                                            operations=self.operations), base_url='http://127.0.0.1:4187')
        self.addCleanup(self.client.close)
        self.headers = {'X-Doers-Client': 'panel', 'Authorization': 'Bearer person', 'Origin': 'http://127.0.0.1:4187'}
        self.data = {'provider': 'slack', 'agent_id': AGENT_A, 'profile_id': 'sales',
                     'expected_updated_at': REVISION, 'config': SLACK, 'confirm_write': True,
                     'idempotency_key': str(uuid4()), 'selection_token': str(uuid4())}

    def proof_reply(self, operation, *_args, **_kwargs):
        data = self.broker.request.return_value
        return data | {'verified_at': None} if operation == PREPARE_OPERATION else data

    def upstream(self, request):
        path = request.url.path
        if path == '/rest/v1/rpc/record_organization_tool_verification':
            self.assertEqual(request.headers['authorization'], 'Bearer ' + VERIFIER)
            body = json.loads(request.content)
            self.rpc.append(body)
            self.assertEqual((body['p_organization_id'], body['p_actor_id'], body['p_agent_id'], body['p_profile_id']),
                             (ORG_A, USER_A, AGENT_A, 'sales'))
            if self.receipt is not None:
                return httpx.Response(200, json=self.receipt)
            if body['p_expected_updated_at'] != self.current_revision:
                return httpx.Response(409, json={'code': '40001'})
            if body['p_connection_ref'] is None:
                return httpx.Response(200, content='null')
            self.receipt = dict(organization_id=ORG_A, kind=body['p_kind'], provider=body['p_provider'], config=body['p_config'],
                                connection_ref=REF, verified_at=VERIFIED, updated_at=VERIFIED, updated_by=USER_A)
            return httpx.Response(200, json=self.receipt)
        self.assertEqual(request.headers['authorization'], 'Bearer person')
        if path == '/auth/v1/user':
            return httpx.Response(200, json={'id': USER_A})
        if path == '/rest/v1/memberships':
            return httpx.Response(200, json=[{'organization_id': ORG_A, 'role': self.role}])
        if path == '/rest/v1/agents':
            return httpx.Response(200, json=[{'id': AGENT_A, 'organization_id': ORG_A, 'status': 'active'}])
        if path == '/rest/v1/organization_tool_preferences':
            return httpx.Response(200, json=[self.receipt] if self.receipt else [])
        self.fail(path)

    def verify(self, **changes):
        return self.client.post('/api/organization/tool-preferences/communication/verify',
                                params={'organization_id': ORG_A}, headers=self.headers, json=self.data | changes)

    def test_owner_verification_has_scope_confirmation_and_exact_replay(self):
        result = self.verify()
        self.assertEqual(result.status_code, 200, result.text)
        preference = result.json()['preference']
        self.assertEqual(preference['connection_state'], 'verified')
        self.assertEqual(preference['config'], SLACK)
        self.assertNotIn('connection_ref', preference)
        self.assertNotIn(VERIFIER, self.client.get('/api/config').text)
        self.assertNotIn(VERIFIER, repr(self.settings))
        self.assertEqual(len(self.rpc), 3)
        self.assertIsNone(self.rpc[0]['p_verified_at'])
        self.assertIsNone(self.rpc[1]['p_verified_at'])
        self.assertEqual(self.rpc[2]['p_verified_at'], VERIFIED)
        self.assertNotIn('p_selection_token', self.rpc[2])
        self.assertEqual(self.verify().json(), result.json())
        self.assertEqual(self.broker.request.call_args_list, [
            call(operation, ORG_A, AGENT_A, profile_id='sales', actor_id=USER_A, integration_id='slack',
                 idempotency_key=self.data['idempotency_key'], config=SLACK, expected_updated_at=REVISION,
                 selection_token=self.data['selection_token'])
            for operation in (PREPARE_OPERATION, VERIFY_OPERATION)])

    def test_scope_confirmation_and_revision_gate_precede_any_probe(self):
        for body in ({'confirm_write': False}, {'verified_at': VERIFIED},
                     {'config': {'destination_id': 'C123'}}, {'selection_token': None},
                     {'config': {'destination_id': 'C123', 'token': 'fixture'}}, {'profile_id': ''}):
            self.assertEqual(self.verify(**body).status_code, 400)
        self.assertEqual(self.verify(profile_id='default').status_code, 404)
        self.role = 'operator'
        self.assertEqual(self.verify().status_code, 403)
        self.role = 'owner'
        self.assertEqual(self.verify(expected_updated_at=VERIFIED).status_code, 409)
        self.broker.request.assert_not_called()
        self.assertIsNone(self.receipt)

    def test_tasks_api_verifies_mapping_with_the_same_profile_revision_and_key(self):
        data = self.data | {'provider': 'clickup', 'config': CLICKUP_MAPPING}
        path = '/api/organization/tool-preferences/tasks/verify'

        def send(config):
            return self.client.post(path, params={'organization_id': ORG_A}, headers=self.headers,
                                    json=data | {'config': config})

        self.assertEqual(send(CLICKUP_MAPPING | {'status_map': {'unknown': 'open'}}).status_code, 400)
        self.broker.request.assert_not_called()
        response = send(CLICKUP_MAPPING)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()['preference']['config'], CLICKUP_MAPPING)
        self.assertEqual(send(CLICKUP_MAPPING).json(), response.json())
        self.assertEqual(self.broker.request.call_args_list, [
            call(operation, ORG_A, AGENT_A, profile_id='sales', actor_id=USER_A, integration_id='clickup',
                 idempotency_key=data['idempotency_key'], config=CLICKUP_MAPPING, expected_updated_at=REVISION,
                 selection_token=data['selection_token'])
            for operation in (PREPARE_OPERATION, VERIFY_OPERATION)])

    def test_revision_changed_during_read_prevents_write(self):
        def during_read(operation, *_args, **_kwargs):
            self.assertEqual(operation, PREPARE_OPERATION)
            self.current_revision = VERIFIED
            return self.proof_reply(operation)

        self.broker.request.side_effect = during_read
        response = self.verify()
        self.assertEqual(response.json()['detail']['code'], 'tool_preference_changed')
        self.assertEqual(len(self.rpc), 2)
        self.broker.request.assert_called_once()

    def test_revision_changed_after_write_reports_the_confirmed_side_effect(self):
        def during_write(operation, *_args, **_kwargs):
            if operation == VERIFY_OPERATION:
                self.current_revision = VERIFIED
            return self.proof_reply(operation)

        self.broker.request.side_effect = during_write
        response = self.verify()
        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json()['detail']['code'], 'tool_verification_written_preference_changed')
        self.assertIn('foi feita', response.json()['detail']['message'])
        self.assertIsNone(self.receipt)

    def test_public_read_rejects_out_of_contract_configuration(self):
        self.receipt = dict(organization_id=ORG_A, kind='communication', provider='slack',
                            config=SLACK | {'token': 'private'}, connection_ref=REF, verified_at=VERIFIED,
                            updated_at=VERIFIED, updated_by=USER_A)
        result = self.client.get('/api/organization/tool-preferences', params={'organization_id': ORG_A},
                                 headers=self.headers)
        self.assertEqual(result.status_code, 503)
        self.assertNotIn('private', result.text)

    def test_incomplete_or_cross_profile_probe_keeps_preference_pending(self):
        self.broker.request.return_value['profile_id'] = 'default'
        self.assertEqual(self.verify().status_code, 503)
        self.assertIsNone(self.receipt)
        self.broker.request.side_effect = BrokerError('tool_verification_uncertain', 409)
        self.assertEqual(self.verify().json()['detail']['code'], 'tool_verification_uncertain')
        self.assertEqual(len(self.rpc), 2)
        self.assertIsNone(self.receipt)


    def test_discovery_requires_owner_current_provider_and_explicit_profile(self):
        self.receipt = dict(organization_id=ORG_A, kind='communication', provider='slack', config={},
                            connection_ref=None, verified_at=None, updated_at=REVISION, updated_by=USER_A)
        data = {'provider': 'slack', 'agent_id': AGENT_A, 'profile_id': 'sales'}
        self.broker.request.return_value = dict(organization_id=ORG_A, agent_id=AGENT_A, profile_id='sales',
                                                items=[dict(id='C123', label='#geral', team_id='T123')],
                                                next_cursor=None)

        def discover(**changes):
            return self.client.post('/api/organization/tool-preferences/communication/discover',
                                    params={'organization_id': ORG_A}, headers=self.headers, json=data | changes)

        self.role = 'viewer'
        self.assertEqual(discover().status_code, 403)
        self.role = 'owner'
        self.assertEqual(discover(profile_id='default').status_code, 404)
        self.assertEqual(discover(scope={'endpoint': 'https://other.example'}).status_code, 400)
        self.assertEqual(discover(provider='microsoft_teams').status_code, 409)
        self.broker.request.assert_not_called()
        self.assertEqual(discover().json(), {'items': [{'id': 'C123', 'label': '#geral', 'team_id': 'T123'}],
                                            'next_cursor': None})
        self.broker.request.assert_called_once_with(DISCOVER_OPERATION, ORG_A, AGENT_A, actor_id=USER_A,
                                                    profile_id='sales', integration_id='slack', scope={}, cursor=None)
        self.broker.request.return_value['profile_id'] = 'default'
        self.assertEqual(discover().status_code, 503)
        self.broker.request.side_effect = BrokerError('tool_destination_cursor_expired', 409)
        self.assertEqual(discover(cursor=REF).json()['detail']['code'], 'tool_destination_cursor_expired')
        self.assertEqual(self.rpc, [])

    def test_current_status_and_agent_read_follow_broker_without_mutating_last_proof(self):
        self.assertEqual(self.verify().status_code, 200)
        query = {'organization_id': ORG_A, 'agent_id': AGENT_A, 'profile_id': 'sales'}
        path = '/api/organization/tool-preferences/communication/status'
        self.broker.request.return_value = dict(query, authorized=True)
        result = self.client.get(path, params=query, headers=self.headers)
        self.assertEqual(result.json(), dict(query, provider='slack', updated_at=VERIFIED,
                                            connection_state='verified'))
        self.broker.request.assert_called_with(STATUS_OPERATION, ORG_A, AGENT_A, profile_id='sales',
            actor_id=USER_A, integration_id='slack', connection_ref=REF, config=SLACK, verified_at=VERIFIED)
        self.broker.request.return_value['authorized'] = False
        self.assertEqual(self.client.get(path, params=query, headers=self.headers).json()['connection_state'],
                         'reconnect')
        response = self.client.get(f'/api/agents/{AGENT_A}/tool-preferences', params=query, headers=self.headers)
        self.assertEqual(response.json()['preferences'][1]['connection_state'], 'reconnect')
        self.broker.request.side_effect = BrokerError('integration_upstream_unavailable', 503)
        self.assertEqual(self.client.get(path, params=query, headers=self.headers).status_code, 503)
        self.broker.request.side_effect = BrokerError('tool_connection_rate_limited', 429)
        response = self.client.get(path, params=query, headers=self.headers)
        self.assertEqual(response.status_code, 429)
        self.assertEqual(response.json()['detail']['code'], 'tool_connection_rate_limited')
        self.assertEqual(len(self.rpc), 3)
        self.assertEqual(self.receipt['verified_at'], VERIFIED)


class ProfileProbeTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.active, self.requests = True, []
        self.probe_replies = []
        self.selection_tokens = {}
        self.scope = (ORG_A, AGENT_A, 'default')
        self.binding = dict(organization_id=ORG_A, agent_id=AGENT_A, profile_id='default',
                            composio={'auth_configs': {name: 'ac_test' for name in ('notion', 'clickup', 'slack', 'microsoft_teams')}})
        self.service = GuidedIntegrationService(self.binding, Path(temp.name).resolve() / 'state',
            api_key='fixture', transport=httpx.MockTransport(self.upstream))
        self.addCleanup(self.service.close)
        self.store = self.service.composio
        for name in self.binding['composio']['auth_configs']:
            self.store.db.execute('INSERT INTO composio_connections VALUES(?,?,?,?,NULL,NULL)',
                                  (self.store.scope_key, name, 'ca_' + name, 'ac_test'))
            self.store.db.execute('INSERT INTO composio_consent_actors VALUES(?,?,?,?)',
                                  (self.store.scope_key, name, 'ca_' + name, USER_A))

    def upstream(self, request):
        if '/connected_accounts/' in request.url.path:
            account = request.url.path.rsplit('/', 1)[1]
            return httpx.Response(200, json={'id': account, 'user_id': self.store.user_id,
                'auth_config': {'id': 'ac_test'}, 'toolkit': {'slug': account.removeprefix('ca_')},
                'status': 'ACTIVE' if self.active else 'REVOKED', 'state': {'token': 'private-fixture'}})
        self.assertTrue(request.url.path.endswith('/tools/execute/proxy'))
        data = json.loads(request.content)
        self.assertEqual(data['user_id'], self.store.user_id)
        self.requests.append(data)
        reply = self.probe_replies.pop(0)
        if reply is None:
            raise httpx.ReadTimeout('synthetic timeout')
        return httpx.Response(200, json=reply)

    def select(self, provider, config):
        destination = config['destination_id']
        if provider == 'clickup':
            return self.catalog('clickup', CLICKUP_SPACES, CLICKUP_FOLDERS,
                {'lists': [{'id': destination, 'name': 'Tarefas'}]}, scope=CLICKUP_SCOPE)['items'][-1]['selection_token']
        if provider == 'slack':
            page = self.catalog('slack', {'ok': True, 'team_id': 'T123', 'team': 'Doers Workspace'},
                                {'ok': True, 'channels': [{'id': destination, 'name': 'produto'}]})
            self.assertEqual(page['account_label'], 'Doers Workspace')
        elif provider == 'notion':
            page = self.catalog('notion',
                {'results': [{'object': 'data_source', 'id': destination, 'title': []}], 'has_more': False},
                {'type': 'bot', 'bot': {'workspace_name': 'Estúdio'}})
        else:
            page = self.catalog('microsoft_teams', {'value': [{'id': destination, 'displayName': 'Geral'}]},
                                scope={'team_id': config['team_id']})
        return page['items'][0]['selection_token']

    def verification(self, operation, provider, config, key, token):
        return self.service.request(operation, *self.scope, actor_id=USER_A, integration_id=provider,
                                    config=config, selection_token=token,
                                    expected_updated_at=REVISION, idempotency_key=key)

    def verify(self, provider, config, key):
        coordinate = (provider, config['destination_id'])
        if coordinate not in self.selection_tokens:
            probes, count = self.probe_replies, len(self.requests)
            self.selection_tokens[coordinate] = self.select(provider, config)
            del self.requests[count:]
            self.probe_replies = probes
        token = self.selection_tokens[coordinate]
        count = len(self.requests)
        if provider == 'clickup' and self.probe_replies:
            self.probe_replies = [dict(status=200, data=value) for value in (
                CLICKUP_SPACES, CLICKUP_FOLDERS, {'lists': [{'id': config['destination_id'], 'name': 'Tarefas'}]})
            ] + self.probe_replies
        try:
            prepared = self.verification(PREPARE_OPERATION, provider, config, key, token)
        finally:
            if provider == 'clickup' and len(self.requests) > count:
                del self.requests[count:count + 3]
        if prepared['verified_at'] is not None:
            return prepared
        return self.verification(VERIFY_OPERATION, provider, config, key, token)

    def status(self, provider, config, proof):
        return self.service.request(STATUS_OPERATION, *self.scope, actor_id=USER_A, integration_id=provider,
            connection_ref=proof['connection_ref'], config=config, verified_at=proof['verified_at'])['authorized']

    def test_probes_use_the_same_account_for_read_and_confirmed_write_on_each_destination(self):
        cases = [
            ('slack', SLACK, [{'ok': True, 'team_id': 'T123'}, {'ok': True, 'messages': []},
                              {'ok': True, 'channel': 'C123', 'ts': '123.456'}]),
            ('clickup', {'destination_id': '21'}, [{'id': '21'}, {'id': 'abc', 'list': {'id': '21'}}]),
            ('notion', {'destination_id': NOTION_ID, 'fields': MAPPED},
             [{'id': NOTION_ID, 'properties': {MAPPED[k]: {'type': t} for k, t in
               {'title': 'title', 'assignee': 'people', 'status': 'status', 'due_at': 'date', 'description': 'rich_text'}.items()}},
              {'id': REF, 'parent': {'data_source_id': NOTION_ID}}]),
            ('microsoft_teams', TEAMS_GENERAL, [{'id': TEAMS_GENERAL['destination_id']}, {'value': []},
                {'id': '21', 'channelIdentity': {'teamId': TEAMS_GENERAL['team_id'],
                                                'channelId': TEAMS_GENERAL['destination_id']}}]),
        ]
        for provider, config, responses in cases:
            with self.subTest(provider=provider):
                self.requests.clear()
                self.probe_replies = [dict(status=200, data=reply) for reply in responses]
                key = str(uuid4())
                result = self.verify(provider, config, key)
                self.assertEqual(self.verify(provider, config, key), result)
                self.assertEqual(len(self.requests), len(responses))
                self.assertEqual({entry['connected_account_id'] for entry in self.requests}, {'ca_' + provider})
                self.assertEqual(self.requests[-1]['method'], 'POST')
                self.assertIn('verificação', json.dumps(self.requests[-1]['body'], ensure_ascii=False))
                self.assertNotIn('private-fixture', json.dumps(result))
                self.assertNotIn('ca_' + provider, json.dumps(result))

    def test_invalid_task_mapping_never_prepares_a_write_or_proves_the_destination(self):
        cases = [
            ('notion', NOTION_MAPPING, NOTION_MAPPED_SCHEMA, {'id': NOTION_PERSON, 'type': 'bot'}),
            ('clickup', CLICKUP_MAPPING, CLICKUP_MAPPED_LIST, {'members': [{'id': 36, 'username': 'Outra'}]}),
        ]
        for provider, config, schema, wrong_assignee in cases:
            for changes, replies in (({'status_map': {'todo': 'Inexistente'}}, [schema]), ({}, [schema, wrong_assignee])):
                with self.subTest(provider=provider, changes=changes):
                    self.requests.clear()
                    invalid = config | changes
                    key = str(uuid4())
                    self.probe_replies = [dict(status=200, data=reply) for reply in replies]
                    with self.assertRaises(BrokerError) as rejected:
                        self.verify(provider, invalid, key)
                    self.assertEqual(rejected.exception.code, 'tool_destination_invalid')
                    token = self.selection_tokens[(provider, config['destination_id'])]
                    with self.assertRaises(BrokerError) as not_prepared:
                        self.verification(VERIFY_OPERATION, provider, invalid, key, token)
                    self.assertEqual(not_prepared.exception.code, 'tool_destination_selection_expired')
                    self.assertEqual([request['method'] for request in self.requests], ['GET'] * len(replies))
        self.assertIsNone(self.store.db.execute('SELECT 1 FROM composio_tool_proofs').fetchone())

    def test_task_probe_with_unconfirmed_mapped_fields_cannot_be_replayed_as_success(self):
        cases = [
            ('notion', NOTION_MAPPING, [NOTION_MAPPED_SCHEMA, {'id': NOTION_PERSON, 'type': 'person'},
                {'id': REF, 'parent': {'data_source_id': NOTION_ID}, 'properties': {
                    MAPPED['assignee']: {'people': [{'id': NOTION_PERSON}]},
                    MAPPED['status']: {'status': {'name': 'Em curso'}},
                }}]),
            ('clickup', CLICKUP_MAPPING, [CLICKUP_MAPPED_LIST, CLICKUP_MEMBERS,
                {'id': 'abc', 'list': {'id': '21'}, 'assignees': [], 'status': {'status': 'open'}}]),
        ]
        for provider, config, replies in cases:
            with self.subTest(provider=provider):
                self.requests.clear()
                self.probe_replies = [dict(status=200, data=reply) for reply in replies]
                key = str(uuid4())
                for _ in range(2):
                    with self.assertRaises(BrokerError) as uncertain:
                        self.verify(provider, config, key)
                    self.assertEqual(uncertain.exception.code, 'tool_verification_uncertain')
                self.assertEqual([request['method'] for request in self.requests], ['GET', 'GET', 'POST'])
        self.assertIsNone(self.store.db.execute('SELECT 1 FROM composio_tool_proofs').fetchone())

    def test_notion_probe_and_agent_tasks_use_mapped_fields(self):
        person = {'id': NOTION_PERSON, 'type': 'person'}
        properties = {MAPPED['assignee']: {'people': [{'id': NOTION_PERSON}]},
                      MAPPED['status']: {'status': {'name': 'A fazer'}}}
        row = {'id': REF, 'parent': {'data_source_id': NOTION_ID}, 'last_edited_time': REVISION,
               'properties': properties | {MAPPED['title']: {'title': [{'plain_text': 'Tarefa'}]}}}
        ctx, adapter = self.adapter('notion', NOTION_MAPPING, [NOTION_MAPPED_SCHEMA, person, row])
        self.assertEqual(self.requests[-2]['endpoint'], f'https://api.notion.com/v1/users/{NOTION_PERSON}')
        probe_body = self.requests[-1]['body']
        self.assertEqual(probe_body['parent'], {'type': 'data_source_id', 'data_source_id': NOTION_ID})
        self.assertEqual({name: probe_body['properties'][name] for name in properties}, properties)
        self.assertIn('verificação', probe_body['properties'][MAPPED['title']]['title'][0]['text']['content'])

        self.probe_replies = [dict(status=200, data=reply) for reply in (NOTION_MAPPED_SCHEMA, person, row)]
        key = str(uuid4())
        draft = TaskDraft('Tarefa')
        task = adapter.create_task(ctx, draft, idempotency_key=key)
        body = self.requests[-1]['body']
        self.assertEqual(task.id, REF)
        self.assertEqual(body['properties'], properties | {
            MAPPED['title']: {'title': [{'type': 'text', 'text': {'content': 'Tarefa'}}]},
        })
        count = len(self.requests)
        self.assertEqual(adapter.create_task(ctx, draft, idempotency_key=key), task)
        with self.assertRaises(ProviderPermissionDenied):
            adapter.create_task(replace(ctx, profile_id='sales'), draft, idempotency_key=key)
        self.assertEqual(len(self.requests), count)

        self.probe_replies = [dict(status=200, data={'results': [row], 'next_cursor': None})]
        page = adapter.list_tasks(ctx, filters={'status': 'in_progress'})
        self.assertEqual([task['id'] for task in page.items], [REF])
        self.assertEqual(self.requests[-1]['body']['filter'],
                         {'property': MAPPED['status'], 'status': {'equals': 'Em curso'}})

    def test_clickup_probe_and_agent_tasks_use_mapped_list_status_and_assignee(self):
        row = {'id': 'abc', 'name': 'Tarefa', 'date_updated': '10', 'list': {'id': '21'},
               'assignees': [{'id': 35}], 'status': {'status': 'open'}}
        read_replies = (CLICKUP_MAPPED_LIST, CLICKUP_MEMBERS)
        ctx, adapter = self.adapter('clickup', CLICKUP_MAPPING, [*read_replies, row])
        probe = self.requests[-1]['body']
        self.assertEqual((probe['status'], probe['assignees']), ('open', [35]))
        self.assertIn('verificação', probe['name'])

        self.probe_replies = [dict(status=200, data=reply) for reply in (*read_replies, row)]
        draft, key = TaskDraft('Tarefa'), str(uuid4())
        result = adapter.create_task(ctx, draft, idempotency_key=key)
        self.assertEqual(result.id, 'abc')
        self.assertEqual(self.requests[-1]['body'], {'name': 'Tarefa', 'status': 'open', 'assignees': [35]})
        count = len(self.requests)
        self.assertEqual(adapter.create_task(ctx, draft, idempotency_key=key), result)
        with self.assertRaises(ProviderNotConnected):
            changed = replace(adapter.preference, config=CLICKUP_MAPPING | {'assignee_id': '36'})
            ExternalTasks(self.service, ctx, changed).list_tasks(ctx)
        self.assertEqual(len(self.requests), count)

        self.probe_replies = [dict(status=200, data=reply) for reply in (
            *read_replies, row, {'tasks': [row], 'last_page': True},
        )]
        adapter.create_task(ctx, replace(draft, assignee_id='36', status='in_progress'), idempotency_key=str(uuid4()))
        self.assertEqual(self.requests[-1]['body'], {'name': 'Tarefa', 'status': 'doing', 'assignees': [36]})
        page = adapter.list_tasks(ctx, filters={'status': 'in_progress'})
        self.assertEqual([task['id'] for task in page.items], ['abc'])
        self.assertIn({'type': 'query', 'name': 'statuses[]', 'value': 'doing'}, self.requests[-1]['parameters'])

    def test_denied_read_and_uncertain_write_never_produce_a_proof_or_repeat_a_write(self):
        key = str(uuid4())
        self.probe_replies = [{'status': 403, 'data': {}}]
        with self.assertRaises(BrokerError) as denied:
            self.verify('clickup', {'destination_id': '21'}, key)
        self.assertEqual(denied.exception.code, 'tool_destination_denied')
        self.probe_replies = [{'status': 200, 'data': {'id': '21'}}, None]
        for _ in range(2):
            with self.assertRaises(BrokerError) as uncertain:
                self.verify('clickup', {'destination_id': '21'}, key)
            self.assertEqual(uncertain.exception.code, 'tool_verification_uncertain')
        self.assertEqual([req['method'] for req in self.requests], ['GET', 'GET', 'POST'])

    def test_confirmed_write_rejection_allows_a_safe_retry_with_the_same_key(self):
        config, key = {'destination_id': '21'}, str(uuid4())
        self.probe_replies = [dict(status=200, data={'id': '21'}), dict(status=403, data={})]
        with self.assertRaises(BrokerError) as denied:
            self.verify('clickup', config, key)
        self.assertEqual(denied.exception.code, 'tool_verification_write_denied')
        self.probe_replies = [dict(status=200, data={'id': '21'}),
                              dict(status=200, data={'id': 'abc', 'list': {'id': '21'}})]
        self.assertIsNotNone(self.verify('clickup', config, key)['verified_at'])
        self.assertEqual([req['method'] for req in self.requests], ['GET', 'POST', 'GET', 'POST'])

    def test_missing_mismatched_or_moved_clickup_selection_cannot_authorize_a_probe(self):
        config, key = {'destination_id': '21'}, str(uuid4())
        token = self.select('clickup', config)
        count = len(self.requests)
        for selection, original in ((str(uuid4()), config), (token, {'destination_id': '22'})):
            with self.assertRaises(BrokerError) as mismatched:
                self.verification(PREPARE_OPERATION, 'clickup', original, key, selection)
            self.assertEqual(mismatched.exception.code, 'tool_destination_selection_expired')
        self.assertEqual(len(self.requests), count)
        with self.assertRaises(BrokerError) as not_prepared:
            self.verification(VERIFY_OPERATION, 'clickup', config, key, token)
        self.assertEqual(not_prepared.exception.code, 'tool_destination_selection_expired')
        self.probe_replies = [dict(status=200, data=reply) for reply in
                              (CLICKUP_SPACES, CLICKUP_FOLDERS, {'lists': [{'id': '22', 'name': 'Outra'}]})]
        with self.assertRaises(BrokerError) as moved:
            self.verification(PREPARE_OPERATION, 'clickup', config, key, token)
        self.assertEqual(moved.exception.code, 'tool_destination_denied')
        self.assertEqual([request['method'] for request in self.requests[count:]], ['GET'] * 3)

    def test_catalog_selection_cannot_be_reused_for_another_workspace_or_account(self):
        token = self.select('slack', SLACK)
        for config in ({'destination_id': 'C123'}, SLACK | {'team_id': 'T999'}):
            with self.assertRaises(BrokerError):
                self.verification(PREPARE_OPERATION, 'slack', config, str(uuid4()), token)
        self.store.db.execute("UPDATE composio_connections SET account='ca_another' WHERE toolkit='slack'")
        self.store.db.execute("UPDATE composio_consent_actors SET account='ca_another' WHERE toolkit='slack'")
        # Keep the same toolkit metadata when the connected account changes.
        self.store.transport = httpx.MockTransport(lambda request: httpx.Response(200, json={
            'id': 'ca_another', 'user_id': self.store.user_id, 'auth_config': {'id': 'ac_test'},
            'toolkit': {'slug': 'slack'}, 'status': 'ACTIVE',
        }))
        with self.assertRaises(BrokerError) as changed:
            self.verification(PREPARE_OPERATION, 'slack', SLACK, str(uuid4()), token)
        self.assertEqual(changed.exception.code, 'tool_destination_selection_expired')

    def test_real_broker_connection_check_rejects_a_different_profile_actor_or_revoked_account(self):
        self.probe_replies = [{'status': 200, 'data': {'ok': True, 'team_id': 'T123'}},
                              {'status': 200, 'data': {'ok': True, 'messages': []}},
                              {'status': 200, 'data': {'ok': True, 'channel': 'C123', 'ts': '1.1'}}]
        config = SLACK
        proof = self.verify('slack', config, str(uuid4()))
        preference = ToolPreference(ORG_A, 'communication', 'slack', config, proof['connection_ref'], proof['verified_at'])
        ctx = ProviderContext(ORG_A, USER_A, 'owner', AGENT_A, 'default')
        self.assertTrue(authorize_composio_connection(self.service, ctx, preference))
        self.assertFalse(authorize_composio_connection(self.service, replace(ctx, profile_id='other'), preference))
        self.assertFalse(authorize_composio_connection(self.service, replace(ctx, actor_id=str(uuid4())), preference))
        self.assertFalse(authorize_composio_connection(self.service, ctx, replace(preference, connection_ref=REF)))
        self.active = False
        self.assertFalse(authorize_composio_connection(self.service, ctx, preference))
        self.active = True
        self.assertFalse(authorize_composio_connection(self.service, ctx, preference))
        self.assertEqual(len(self.requests), 3)


    def catalog(self, provider, *replies, scope=None, cursor=None, actor=USER_A):
        self.probe_replies = [dict(status=200, data=reply) for reply in replies]
        return self.service.request(DISCOVER_OPERATION, *self.scope, actor_id=actor,
                                    integration_id=provider, scope=scope or {}, cursor=cursor)

    def test_notion_discovery_pages_sources_and_projects_supported_field_types(self):
        source = {'object': 'data_source', 'id': NOTION_ID, 'title': [{'plain_text': 'Planejamento'}],
                  'properties': {'Interno': 'não projetar'}}
        first = self.catalog('notion', {'results': [source], 'has_more': True, 'next_cursor': REF},
                             {'type': 'bot', 'name': 'Conexão', 'bot': {'workspace_name': 'Estúdio'}})
        self.assertEqual(first['account_label'], 'Estúdio')
        self.assertEqual(first['items'], [{'id': NOTION_ID, 'label': 'Planejamento',
                                         'selection_token': first['items'][0]['selection_token']}])
        self.assertNotIn(REF, str(first))
        self.assertNotIn('Interno', str(first))
        self.assertEqual(self.requests[-2]['body']['filter'], {'property': 'object', 'value': 'data_source'})
        self.assertTrue(self.requests[-1]['endpoint'].endswith('/users/me'))
        second = self.catalog('notion', {'results': [source | {'in_trash': True}], 'has_more': False},
                              cursor=first['next_cursor'])
        self.assertEqual(second['items'], [])
        self.assertEqual(self.requests[-1]['body']['start_cursor'], REF)
        status = {'type': 'status', 'status': {'options': [{'id': 'custom-option', 'name': 'Em curso'}]}}
        fields = self.catalog('notion', {'id': NOTION_ID, 'properties': {
            'Título': {'type': 'title'}, 'Pessoa': {'type': 'people'}, 'Situação': status,
            'Fórmula': {'type': 'formula'}}}, scope={'destination_id': NOTION_ID})
        self.assertEqual(fields['items'], [
            {'id': 'Pessoa', 'label': 'Pessoa', 'type': 'people'},
            {'id': 'Situação', 'label': 'Situação', 'type': 'status',
             'options': [{'id': 'custom-option', 'label': 'Em curso'}]},
            {'id': 'Título', 'label': 'Título', 'type': 'title'},
        ])
        with self.assertRaises(BrokerError) as expired:
            self.catalog('notion', scope={'destination_id': NOTION_ID}, cursor=first['next_cursor'])
        self.assertEqual(expired.exception.code, 'tool_destination_cursor_expired')

    def test_notion_assignee_catalog_pages_people_without_bots_or_contact_details(self):
        scope = {'destination_id': NOTION_ID, 'resource': 'assignees'}
        first = self.catalog('notion', NOTION_MAPPED_SCHEMA, {
            'results': [
                {'id': NOTION_PERSON, 'type': 'person', 'name': 'Ana',
                 'avatar_url': 'https://person.example.test/photo', 'person': {'email': 'ana@example.test'}},
                {'id': AGENT_A, 'type': 'bot', 'name': 'Robô'},
            ],
            'has_more': True, 'next_cursor': 'upstream-people-page',
        }, scope=scope)
        self.assertEqual(first['items'], [{'id': NOTION_PERSON, 'label': 'Ana'}])
        self.assertNotIn('upstream-people-page', str(first))
        self.assertNotIn('example.test', str(first))
        second = self.catalog('notion', NOTION_MAPPED_SCHEMA, {
            'results': [{'id': USER_A, 'type': 'person', 'name': None, 'person': {}}],
            'has_more': False,
        }, scope=scope, cursor=first['next_cursor'])
        self.assertEqual(second['items'], [{'id': USER_A, 'label': USER_A}])
        self.assertIsNone(second['next_cursor'])
        self.assertEqual(self.requests[-1]['endpoint'], 'https://api.notion.com/v1/users')
        self.assertIn({'type': 'query', 'name': 'start_cursor', 'value': 'upstream-people-page'},
                      self.requests[-1]['parameters'])
        count = len(self.requests)
        with self.assertRaises(BrokerError) as foreign:
            self.catalog('notion', scope=scope | {'destination_id': REF}, cursor=first['next_cursor'])
        self.assertEqual(foreign.exception.code, 'tool_destination_cursor_expired')
        self.assertEqual(len(self.requests), count)

    def test_clickup_hierarchy_pages_lists_and_rejects_foreign_folder(self):
        scope = {'workspace_id': '42', 'space_id': '3'}
        spaces = {'spaces': [{'id': '3', 'name': 'Produto'}]}
        folders = {'folders': [{'id': '3', 'name': 'Arquivo'}, {'id': '4', 'name': 'Antiga', 'archived': True}]}
        lists = {'lists': [{'id': str(number), 'name': f'Lista {number:02}'} for number in range(PAGE_SIZE + 1)]}
        workspace = self.catalog('clickup', {'teams': [{'id': 42, 'name': 'Equipe'}]})
        self.assertEqual(workspace['items'][0], {'id': '42', 'label': 'Equipe', 'type': 'workspace'})
        self.assertEqual(self.catalog('clickup', spaces, scope={'workspace_id': '42'})['items'][0]['type'], 'space')
        first = self.catalog('clickup', spaces, folders, lists, scope=scope)
        self.assertEqual(first['items'][0], {'id': '3', 'label': 'Arquivo', 'type': 'folder'})
        self.assertEqual(len(first['items']), PAGE_SIZE)
        second = self.catalog('clickup', spaces, folders, lists, scope=scope, cursor=first['next_cursor'])
        self.assertEqual([item['id'] for item in second['items']], ['24', '25'])
        self.assertIsNone(second['next_cursor'])
        nested = self.catalog('clickup', spaces, folders, {'lists': [{'id': '42', 'name': 'Operações'}]},
                              scope=scope | {'folder_id': '3'})
        self.assertEqual(nested['items'], [{'id': '42', 'label': 'Operações', 'type': 'list',
                                          'selection_token': nested['items'][0]['selection_token']}])
        with self.assertRaises(BrokerError) as denied:
            self.catalog('clickup', spaces, folders, scope=scope | {'folder_id': '8'})
        self.assertEqual(denied.exception.code, 'tool_destination_denied')
        self.assertEqual(self.requests[-1]['endpoint'], 'https://api.clickup.com/api/v2/space/3/folder')

    def test_clickup_catalog_projects_list_statuses_and_pages_list_members(self):
        scope = {'destination_id': '21'}
        statuses = self.catalog('clickup', CLICKUP_MAPPED_LIST, scope=scope)
        self.assertEqual(statuses['items'], [
            {'id': label, 'label': label, 'type': 'status'} for label in ('open', 'doing')
        ])
        self.assertIsNone(statuses['next_cursor'])
        people = {'members': [
            {'id': number, 'username': f'Pessoa {number:02}', 'email': 'private@example.test'}
            for number in range(PAGE_SIZE + 1, 0, -1)
        ] + [{'id': 'bad-id', 'username': 'Inválido'}]}
        scope |= {'resource': 'assignees'}
        first = self.catalog('clickup', CLICKUP_MAPPED_LIST, people, scope=scope)
        self.assertEqual(first['items'], [
            {'id': str(number), 'label': f'Pessoa {number:02}'} for number in range(1, PAGE_SIZE + 1)
        ])
        second = self.catalog('clickup', CLICKUP_MAPPED_LIST, people, scope=scope, cursor=first['next_cursor'])
        last = PAGE_SIZE + 1
        self.assertEqual(second['items'], [{'id': str(last), 'label': f'Pessoa {last:02}'}])
        self.assertIsNone(second['next_cursor'])
        self.assertEqual(self.requests[-1]['endpoint'], 'https://api.clickup.com/api/v2/list/21/member')

    def test_slack_discovery_binds_workspace_cursor_and_consent(self):
        identity = {'ok': True, 'team_id': 'T123'}
        first = self.catalog('slack', identity, {'ok': True, 'channels': [],
                                                'response_metadata': {'next_cursor': 'private-cursor='}})
        second = self.catalog('slack', identity, {'ok': True, 'channels': [{'id': 'C123', 'name': 'produto'}]},
                              cursor=first['next_cursor'])
        self.assertEqual(second['items'], [{'id': 'C123', 'label': '#produto', 'team_id': 'T123',
                                          'selection_token': second['items'][0]['selection_token']}])
        params = {p['name']: p['value'] for p in self.requests[-1]['parameters']}
        self.assertEqual((params['team_id'], params['cursor']), ('T123', 'private-cursor='))
        with self.assertRaises(BrokerError) as denied:
            self.catalog('slack', cursor=first['next_cursor'], actor=str(uuid4()))
        self.assertEqual(denied.exception.code, 'integration_access_denied')
        with self.assertRaises(BrokerError) as expired:
            self.catalog('clickup', cursor=first['next_cursor'])
        self.assertEqual(expired.exception.code, 'tool_destination_cursor_expired')
        self.assertEqual(len(self.requests), 4)

    def test_slack_rejected_upstream_cursor_is_recoverable(self):
        identity = {'ok': True, 'team_id': 'T123'}
        page = self.catalog('slack', identity, {'ok': True, 'channels': [],
                                               'response_metadata': {'next_cursor': 'upstream-page'}})
        with self.assertRaises(BrokerError) as rejected:
            self.catalog('slack', identity, {'ok': False, 'error': 'invalid_cursor'}, cursor=page['next_cursor'])
        self.assertEqual(rejected.exception.code, 'tool_destination_cursor_expired')
        refreshed = self.catalog('slack', identity, {'ok': True, 'channels': [{'id': 'C123', 'name': 'produto'}]})
        self.assertEqual(refreshed['items'][0]['id'], 'C123')

    def test_teams_discovery_follows_only_the_same_graph_collection(self):
        team, channel = TEAMS['team_id'], TEAMS['destination_id']
        root = self.catalog('microsoft_teams', {'value': [{'id': team, 'displayName': 'Operações'}]})
        self.assertEqual(root['items'], [{'id': team, 'label': 'Operações'}])
        self.assertNotIn('parameters', self.requests[-1])
        base = f'https://graph.microsoft.com/v1.0/teams/{team}/channels'
        scope = {'team_id': team}
        first = self.catalog('microsoft_teams', {'value': [], '@odata.nextLink': base + '?%24skiptoken=page2'},
                             scope=scope)
        second = self.catalog('microsoft_teams', {'value': [{'id': channel, 'displayName': 'Produto'},
            {'id': TEAMS_GENERAL['destination_id'], 'displayName': 'Geral'}]},
                              scope=scope, cursor=first['next_cursor'])
        self.assertEqual([(item['id'], item['label']) for item in second['items']],
                         [(channel, 'Produto'), (TEAMS_GENERAL['destination_id'], 'Geral')])
        self.assertTrue(all(item['selection_token'] for item in second['items']))
        self.assertEqual(self.requests[-1]['endpoint'], base)
        self.assertEqual(self.requests[-1]['parameters'], [{'type': 'query', 'name': '$skiptoken', 'value': 'page2'}])
        with self.assertRaises(BrokerError) as denied:
            self.catalog('microsoft_teams', {'value': [], '@odata.nextLink':
                base.replace('graph.microsoft.com', 'foreign.example') + '?%24skiptoken=page3'}, scope=scope)
        self.assertEqual(denied.exception.status, 503)

    def test_profile_status_reads_the_verified_destination_and_marks_lost_access(self):
        self.probe_replies = [dict(status=200, data={'id': '21'}),
                              dict(status=200, data={'id': 'abc', 'list': {'id': '21'}})]
        config = {'destination_id': '21'}
        proof = self.verify('clickup', config, str(uuid4()))

        self.assertFalse(self.status('clickup', {'destination_id': '22'}, proof))
        self.probe_replies = [dict(status=403, data={}), dict(status=200, data={'id': '21'})]
        self.assertFalse(self.status('clickup', config, proof))
        self.assertFalse(self.status('clickup', config, proof))
        self.assertEqual(len(self.probe_replies), 1)
        self.probe_replies.append(dict(status=200, data={'id': 'abc', 'list': {'id': '21'}}))
        fresh = self.verify('clickup', config, str(uuid4()))
        self.assertFalse(self.status('clickup', config, proof))
        self.probe_replies = [dict(status=200, data={'id': '21'})]
        self.assertTrue(self.status('clickup', config, fresh))

    def test_notion_schema_loss_invalidates_proof_before_agent_creation(self):
        config = {'destination_id': NOTION_ID, 'fields': MAPPED}
        ctx, adapter = self.adapter('notion', config, [NOTION_SCHEMA, {'id': REF, 'parent': {'data_source_id': NOTION_ID}}])
        missing = NOTION_SCHEMA | {'properties': {key: value for key, value in NOTION_SCHEMA['properties'].items()
                                                  if key != MAPPED['description']}}
        self.probe_replies = [dict(status=200, data=missing)]
        count = len(self.requests)
        with self.assertRaises(ProviderNotConnected):
            adapter.create_task(ctx, TaskDraft('Tarefa'), idempotency_key=str(uuid4()))
        self.assertEqual([call['method'] for call in self.requests[count:]], ['GET'])
        proof = {'connection_ref': adapter.preference.connection_ref, 'verified_at': adapter.preference.verified_at}
        self.assertFalse(self.status('notion', config, proof))
        with self.assertRaises(ProviderNotConnected):
            adapter.create_task(ctx, TaskDraft('Tarefa'), idempotency_key=str(uuid4()))
        self.assertEqual(len(self.requests), count + 1)

    def test_agent_observed_write_revocation_prevents_reuse_of_the_old_proof(self):
        config = {'destination_id': '21'}
        ctx, adapter = self.adapter('clickup', config, [{'id': '21'}, {'id': 'abc', 'list': {'id': '21'}}])
        self.probe_replies = [dict(status=403, data={})]
        with self.assertRaises(ProviderNotConnected):
            adapter.create_task(ctx, TaskDraft('Tarefa'), idempotency_key=str(uuid4()))
        proof = {'connection_ref': adapter.preference.connection_ref, 'verified_at': adapter.preference.verified_at}
        self.assertFalse(self.status('clickup', config, proof))

    def test_slack_status_caches_metadata_and_rate_limits_without_reading_history(self):
        identity = {'ok': True, 'team_id': 'T123'}
        self.probe_replies = [dict(status=200, data=data) for data in
            (identity, {'ok': True, 'messages': []}, {'ok': True, 'channel': 'C123', 'ts': '1.1'})]
        proof = self.verify('slack', SLACK, str(uuid4()))
        count = len(self.requests)
        self.probe_replies = [dict(status=200, data=identity), dict(status=429, data={})]
        for _ in range(4):
            with self.assertRaises(BrokerError) as limited:
                self.status('slack', SLACK, proof)
            self.assertEqual(limited.exception.code, 'tool_connection_rate_limited')
        self.assertEqual([call['endpoint'].rsplit('/', 1)[-1] for call in self.requests[count:]],
                         ['auth.test', 'conversations.info'])
        self.store.db.execute('UPDATE composio_tool_status SET expires=0')
        self.probe_replies = [dict(status=200, data=identity), None]
        with self.assertRaises(BrokerError) as transient:
            self.status('slack', SLACK, proof)
        self.assertEqual(transient.exception.status, 503)
        self.probe_replies = [dict(status=200, data=data) for data in
                              (identity, {'ok': True, 'channel': {'id': 'C123'}})]
        self.assertTrue(self.status('slack', SLACK, proof))
        self.assertTrue(self.status('slack', SLACK, proof))
        self.assertEqual(self.probe_replies, [])

    def adapter(self, provider, config, probe_replies):
        self.probe_replies = [dict(status=200, data=reply) for reply in probe_replies]
        proof = self.verify(provider, config, str(uuid4()))
        kind = 'tasks' if provider in ('notion', 'clickup') else 'communication'
        ctx = ProviderContext(ORG_A, USER_A, 'owner', AGENT_A, 'default')
        preference = ToolPreference(ORG_A, kind, provider, config, proof['connection_ref'], proof['verified_at'])
        adapter_type = ExternalTasks if kind == 'tasks' else ExternalChat
        return ctx, adapter_type(self.service, ctx, preference)

    def test_clickup_task_mapping_limit_and_scope_and_cas_fail_closed(self):
        ctx, adapter = self.adapter('clickup', {'destination_id': '21'},
                                    [{'id': '21'}, {'id': 'abc', 'list': {'id': '21'}}])
        task = dict(id='abc', list={'id': '21'}, name='Tarefa', date_updated='10')
        self.probe_replies = [dict(status=200, data={'tasks': [task, task | {'id': 'def'}], 'last_page': True})]
        page = adapter.list_tasks(ctx, limit=1, project_id='21')
        self.assertEqual([row['id'] for row in page.items], ['abc'])
        self.assertEqual(page.next_cursor, '0:1')
        self.probe_replies = [dict(status=200, data=task)]
        draft = TaskDraft('Tarefa', project_id='21', assignee_id='35', status='open',
                          description='Descrição', due_at='2026-12-09T18:00:00+00:00')
        key = str(uuid4())
        task = adapter.create_task(ctx, draft, idempotency_key=key)
        self.assertEqual(adapter.create_task(ctx, draft, idempotency_key=key), task)
        self.assertEqual(task.revision, '10')
        self.assertEqual(self.requests[-1]['body']['assignees'], [35])
        count = len(self.requests)
        with self.assertRaises(ProviderPermissionDenied):
            adapter.list_tasks(ctx, project_id='22')
        with self.assertRaises(ProviderUnavailable):
            adapter.update_task(ctx, 'abc', {'title': 'Outra'}, expected_revision='10', idempotency_key=str(uuid4()))
        with self.assertRaises(ProviderNotConnected):
            ExternalTasks(self.service, ctx, replace(adapter.preference, config={'destination_id': '22'})).list_tasks(ctx)
        self.assertEqual(len(self.requests), count)

    def test_notion_task_ref_and_comment_are_limited_to_the_verified_data_source(self):
        config = {'destination_id': NOTION_ID, 'fields': MAPPED}
        ctx, adapter = self.adapter('notion', config, [
            {'id': NOTION_ID, 'properties': {MAPPED[k]: {'type': t} for k, t in
             {'title': 'title', 'assignee': 'people', 'status': 'status', 'due_at': 'date', 'description': 'rich_text'}.items()}},
            {'id': REF, 'parent': {'data_source_id': NOTION_ID}},
        ])
        row = {'id': REF, 'parent': {'data_source_id': NOTION_ID}, 'last_edited_time': REVISION,
               'properties': {'Título': {'title': [{'plain_text': 'Exemplo'}]}}}
        self.probe_replies = [dict(status=200, data=row), dict(status=200, data={'id': REF})]
        comment = adapter.comment_task(ctx, REF, 'Verificar', mentions=[AGENT_A], idempotency_key=str(uuid4()))
        self.assertEqual(comment.text, 'Verificar')
        self.assertEqual(self.requests[-1]['body']['rich_text'][1]['mention']['user']['id'], AGENT_A)
        self.probe_replies = [dict(status=200, data=row | {'parent': {'data_source_id': AGENT_A}})]
        with self.assertRaises(ProviderPermissionDenied):
            adapter.comment_task(ctx, REF, 'Verificar', idempotency_key=str(uuid4()))
        self.assertEqual(self.requests[-1]['method'], 'GET')

    def test_slack_chat_deduplicates_messages_and_keeps_reads_and_mentions_scoped(self):
        ctx, adapter = self.adapter('slack', SLACK, [{'ok': True, 'team_id': 'T123'}, {'ok': True, 'messages': []},
                                                   {'ok': True, 'channel': 'C123', 'ts': '1.000001'}])
        self.probe_replies = [dict(status=200, data={'ok': True, 'channel': 'C123', 'ts': '1.000002'})]
        key = str(uuid4())
        message = adapter.post_message(ctx, 'C123', 'Texto <!channel>', thread_id='1.000001',
                                       mentions=['U123'], idempotency_key=key)
        self.assertEqual(adapter.post_message(ctx, 'C123', 'Texto <!channel>', thread_id='1.000001',
                                              mentions=['U123'], idempotency_key=key), message)
        self.assertEqual(self.requests[-1]['body']['text'], 'Texto &lt;!channel&gt; <@U123>')
        self.assertEqual(self.requests[-1]['body']['thread_ts'], '1.000001')
        self.probe_replies = [dict(status=200, data={'ok': True, 'messages': [{'ts': '1.000002', 'text': 'Texto'}],
                                                   'response_metadata': {'next_cursor': 'cursor'}})]
        self.assertEqual(adapter.search_messages(ctx, 'texto').next_cursor, 'cursor')
        with self.assertRaises(ProviderPermissionDenied):
            adapter.read_messages(ctx, 'C999')
        self.assertEqual(self.requests[-1]['parameters'][0]['value'], 'C123')

    def test_teams_cursor_never_redirects_and_reaction_accepts_empty_success(self):
        team, channel = TEAMS_GENERAL['team_id'], TEAMS_GENERAL['destination_id']
        ctx, adapter = self.adapter('microsoft_teams', TEAMS_GENERAL, [{'id': channel}, {'value': []},
                            {'id': '21', 'channelIdentity': {'teamId': team, 'channelId': channel}}])
        self.probe_replies = [
            dict(status=200, data={'value': [], '@odata.nextLink': 'https://example.test/?%24skiptoken=next'}),
            dict(status=200, data={'value': []}),
            dict(status=204, data=None),
        ]
        page = adapter.read_messages(ctx, channel)
        self.assertEqual(page.next_cursor, 'next')
        adapter.read_messages(ctx, channel, cursor=page.next_cursor)
        self.assertIn({'type': 'query', 'name': '$skiptoken', 'value': 'next'}, self.requests[-1]['parameters'])
        self.assertTrue(self.requests[-1]['endpoint'].startswith('https://graph.microsoft.com/'))
        self.assertIn('thread.skype', self.requests[-1]['endpoint'])
        self.assertIsNone(adapter.react(ctx, channel, '21', 'like', idempotency_key=str(uuid4())))
        self.assertTrue(self.requests[-1]['endpoint'].endswith('/messages/21/setReaction'))
