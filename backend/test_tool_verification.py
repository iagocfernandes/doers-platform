"""Owner, RPC and Composio evidence for verified organization destinations."""
import base64
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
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
    VERIFY_OPERATION, authorize_composio_connection,
)

REVISION = '2026-12-09T15:00:00+00:00'
VERIFIED = '2026-12-09T15:00:01+00:00'
VERIFIER = 'header.' + base64.urlsafe_b64encode(b'{"role":"doers_tool_verifier"}').decode().rstrip('=') + '.sig'
REF = 'f4000000-0000-0000-0000-000000000001'
SLACK = {'destination_id': 'C123', 'team_id': 'T123'}
NOTION_ID = 'f1000000-0000-0000-0000-000000000003'
TEAMS = {'team_id': 'f1000000-0000-0000-0000-000000000004', 'destination_id': '19:test@thread.tacv2'}
MAPPED = {'title': 'Título', 'assignee': 'Pessoa', 'status': 'Situação',
          'due_at': 'Prazo', 'description': 'Descrição'}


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
        bindings = Mock()
        bindings.integration_configuration_client.return_value = self.broker
        self.client = TestClient(create_app(settings=self.settings, gateway=gateway, bindings=bindings,
                                            operations=self.operations), base_url='http://127.0.0.1:4187')
        self.addCleanup(self.client.close)
        self.headers = {'X-Doers-Client': 'panel', 'Authorization': 'Bearer person', 'Origin': 'http://127.0.0.1:4187'}
        self.data = {'provider': 'slack', 'agent_id': AGENT_A, 'profile_id': 'sales',
                     'expected_updated_at': REVISION, 'config': SLACK, 'confirm_write': True,
                     'idempotency_key': str(uuid4())}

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
            self.receipt = dict(organization_id=ORG_A, kind='communication', provider='slack', config=SLACK,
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
        self.assertEqual(len(self.rpc), 2)
        self.assertIsNone(self.rpc[0]['p_verified_at'])
        self.assertEqual(self.rpc[1]['p_verified_at'], VERIFIED)
        self.assertEqual(self.verify().json(), result.json())
        self.broker.request.assert_called_once_with(VERIFY_OPERATION, ORG_A, AGENT_A,
            profile_id='sales', actor_id=USER_A, integration_id='slack',
            idempotency_key=self.data['idempotency_key'], config=SLACK, expected_updated_at=REVISION)

    def test_scope_confirmation_and_revision_gate_precede_any_probe(self):
        for body in ({'confirm_write': False}, {'verified_at': VERIFIED},
                     {'config': {'destination_id': 'C123', 'token': 'fixture'}}, {'profile_id': ''}):
            self.assertEqual(self.verify(**body).status_code, 400)
        self.assertEqual(self.verify(profile_id='default').status_code, 404)
        self.role = 'operator'
        self.assertEqual(self.verify().status_code, 403)
        self.role = 'owner'
        self.assertEqual(self.verify(expected_updated_at=VERIFIED).status_code, 409)
        self.broker.request.assert_not_called()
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


class ProfileProbeTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.active, self.requests = True, []
        self.probe_replies = []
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

    def verify(self, provider, config, key):
        return self.service.request(VERIFY_OPERATION, *self.scope, actor_id=USER_A, integration_id=provider,
                                    config=config, expected_updated_at=REVISION, idempotency_key=key)

    def test_probes_use_the_same_account_for_read_and_confirmed_write_on_each_destination(self):
        cases = [
            ('slack', SLACK, [{'ok': True, 'team_id': 'T123'}, {'ok': True, 'messages': []},
                              {'ok': True, 'channel': 'C123', 'ts': '123.456'}]),
            ('clickup', {'destination_id': '21'}, [{'id': '21'}, {'id': 'abc', 'list': {'id': '21'}}]),
            ('notion', {'destination_id': NOTION_ID, 'fields': MAPPED},
             [{'id': NOTION_ID, 'properties': {MAPPED[k]: {'type': t} for k, t in
               {'title': 'title', 'assignee': 'people', 'status': 'status', 'due_at': 'date', 'description': 'rich_text'}.items()}},
              {'id': REF, 'parent': {'data_source_id': NOTION_ID}}]),
            ('microsoft_teams', TEAMS, [{'id': TEAMS['destination_id']}, {'value': []},
                                       {'id': '21', 'channelIdentity': {'teamId': TEAMS['team_id'], 'channelId': TEAMS['destination_id']}}]),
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

    def test_real_broker_connection_check_rejects_a_different_profile_actor_or_revoked_account(self):
        self.probe_replies = [{'status': 200, 'data': {'ok': True, 'messages': []}},
                              {'status': 200, 'data': {'ok': True, 'channel': 'C123', 'ts': '1.1'}}]
        config = {'destination_id': 'C123'}
        proof = self.verify('slack', config, str(uuid4()))
        preference = ToolPreference(ORG_A, 'communication', 'slack', config, proof['connection_ref'], proof['verified_at'])
        ctx = ProviderContext(ORG_A, USER_A, 'owner', AGENT_A, 'default')
        self.assertTrue(authorize_composio_connection(self.service, ctx, preference))
        self.assertFalse(authorize_composio_connection(self.service, replace(ctx, profile_id='other'), preference))
        self.assertFalse(authorize_composio_connection(self.service, replace(ctx, actor_id=str(uuid4())), preference))
        self.assertFalse(authorize_composio_connection(self.service, ctx, replace(preference, connection_ref=REF)))
        self.active = False
        self.assertFalse(authorize_composio_connection(self.service, ctx, preference))
        self.assertEqual(len(self.requests), 2)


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
        ctx, adapter = self.adapter('microsoft_teams', TEAMS, [{'id': TEAMS['destination_id']}, {'value': []},
                            {'id': '21', 'channelIdentity': {'teamId': TEAMS['team_id'], 'channelId': TEAMS['destination_id']}}])
        self.probe_replies = [
            dict(status=200, data={'value': [], '@odata.nextLink': 'https://example.test/?%24skiptoken=next'}),
            dict(status=200, data={'value': []}),
            dict(status=204, data=None),
        ]
        page = adapter.read_messages(ctx, TEAMS['destination_id'])
        self.assertEqual(page.next_cursor, 'next')
        adapter.read_messages(ctx, TEAMS['destination_id'], cursor=page.next_cursor)
        self.assertIn({'type': 'query', 'name': '$skiptoken', 'value': 'next'}, self.requests[-1]['parameters'])
        self.assertTrue(self.requests[-1]['endpoint'].startswith('https://graph.microsoft.com/'))
        self.assertIsNone(adapter.react(ctx, TEAMS['destination_id'], '21', 'like', idempotency_key=str(uuid4())))
        self.assertTrue(self.requests[-1]['endpoint'].endswith('/messages/21/setReaction'))
