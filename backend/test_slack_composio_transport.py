"""Offline proof for fixed Composio Slack delivery and its durable fence."""
from contextlib import nullcontext
import hashlib
import hmac
import json
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path
from uuid import uuid4

import httpx

from backend import integration_capabilities as access
from backend.operations import BrokerError
from backend.office_actions import OfficeActions
from backend.slack_composio_transport import (
    CHAT_POST_MESSAGE_ENDPOINT,
    ComposioSlackTransport,
    composio_slack_post_message,
)
from backend.tenant_integration_broker import IntegrationBroker
from backend.test_office_actions import FakeNative
from backend.test_platform import ORG_A, AGENT_A, USER_A


PROFILE = 'product-engineer'
TEAM = 'T_FIXTURE'
CHANNEL = 'C_FIXTURE'
THREAD = '1795700000.000100'
ACCOUNT_REF = 'a' * 64


class ProxyFixture:
    def __init__(self):
        self.calls = []
        self.response = {'status': 200, 'data': {
            'ok': True, 'channel': CHANNEL, 'ts': '1795700001.000200'}}

    def __call__(self, method, path, body):
        self.calls.append((method, path, body))
        return self.response


class ComposioFixture:
    def __init__(self):
        self.scope = (ORG_A, AGENT_A, PROFILE)
        self.calls = []
        self.fail = False

    def budget(self, _seconds):
        return nullcontext()

    def slack_post_message(self, actor_id, **message):
        self.calls.append((actor_id, dict(message)))
        if self.fail:
            raise TimeoutError('fixture acknowledgement lost')
        return {'ts': '1795700001.000200'}


class DirectClient:
    def __init__(self, broker):
        self.broker = broker

    def request(self, operation, organization, agent, **kwargs):
        return self.broker.request(operation, organization, agent, **kwargs)


class SlackComposioTransportTests(unittest.TestCase):
    def test_fixed_proxy_call_projects_only_receipt(self):
        proxy = ProxyFixture()
        result = composio_slack_post_message(
            proxy, 'ca_fixture', 'doers_fixture', team_id=TEAM,
            channel_id=CHANNEL, thread_ts=THREAD, text='Resposta verificada.')
        self.assertEqual(result, {'ts': '1795700001.000200'})
        self.assertEqual(proxy.calls, [('POST', '/tools/execute/proxy', {
            'connected_account_id': 'ca_fixture',
            'user_id': 'doers_fixture',
            'endpoint': CHAT_POST_MESSAGE_ENDPOINT,
            'method': 'POST',
            'body': {'channel': CHANNEL, 'thread_ts': THREAD,
                     'text': 'Resposta verificada.', 'reply_broadcast': False},
        })])

    def test_transport_and_broker_replay_one_confirmed_delivery(self):
        with tempfile.TemporaryDirectory() as temporary:
            composio = ComposioFixture()
            broker = IntegrationBroker(
                {'organization_id': ORG_A, 'agent_id': AGENT_A},
                Path(temporary) / 'broker.sqlite', object(), composio=composio,
                profile_id=PROFILE)
            self.addCleanup(broker.db.close)
            transport = ComposioSlackTransport(
                (ORG_A, AGENT_A, USER_A, PROFILE), ACCOUNT_REF, TEAM,
                client=DirectClient(broker))
            key = str(uuid4())
            request = dict(team_id=TEAM, channel_id=CHANNEL, thread_ts=THREAD,
                           text='Resposta verificada.', idempotency_key=key)
            self.assertEqual(transport.post_message(**request),
                             {'ts': '1795700001.000200'})
            self.assertEqual(transport.post_message(**request),
                             {'ts': '1795700001.000200'})
            self.assertEqual(len(composio.calls), 1)
            self.assertEqual(composio.calls[0][0], USER_A)
            self.assertEqual(composio.calls[0][1]['account_ref'], ACCOUNT_REF)

    def test_unknown_delivery_is_fenced_and_never_retried(self):
        with tempfile.TemporaryDirectory() as temporary:
            composio = ComposioFixture()
            composio.fail = True
            broker = IntegrationBroker(
                {'organization_id': ORG_A, 'agent_id': AGENT_A},
                Path(temporary) / 'broker.sqlite', object(), composio=composio,
                profile_id=PROFILE)
            self.addCleanup(broker.db.close)
            transport = ComposioSlackTransport(
                (ORG_A, AGENT_A, USER_A, PROFILE), ACCOUNT_REF, TEAM,
                client=DirectClient(broker))
            request = dict(team_id=TEAM, channel_id=CHANNEL, thread_ts=THREAD,
                           text='Resposta incerta.', idempotency_key=str(uuid4()))
            with self.assertRaises(TimeoutError):
                transport.post_message(**request)
            with self.assertRaises(BrokerError) as blocked:
                transport.post_message(**request)
            self.assertEqual(blocked.exception.code, 'integration_execution_uncertain')
            self.assertEqual(len(composio.calls), 1)

    def test_scope_team_and_payload_are_not_caller_selectable(self):
        with tempfile.TemporaryDirectory() as temporary:
            composio = ComposioFixture()
            broker = IntegrationBroker(
                {'organization_id': ORG_A, 'agent_id': AGENT_A},
                Path(temporary) / 'broker.sqlite', object(), composio=composio,
                profile_id=PROFILE)
            self.addCleanup(broker.db.close)
            transport = ComposioSlackTransport(
                (ORG_A, AGENT_A, USER_A, PROFILE), ACCOUNT_REF, TEAM,
                client=DirectClient(broker))
            key = str(uuid4())
            with self.assertRaises(BrokerError):
                transport.post_message(team_id='T_OTHER', channel_id=CHANNEL,
                                       thread_ts=THREAD, text='Não enviar',
                                       idempotency_key=key)
            self.assertEqual(composio.calls, [])
            first = dict(team_id=TEAM, channel_id=CHANNEL, thread_ts=THREAD,
                         text='Texto A', idempotency_key=key)
            transport.post_message(**first)
            with self.assertRaises(BrokerError) as conflict:
                transport.post_message(**{**first, 'text': 'Texto B'})
            self.assertEqual(conflict.exception.code, 'idempotency_conflict')
            self.assertEqual(len(composio.calls), 1)

    def test_operation_is_private_to_same_tenant_uid(self):
        from backend.tenant_runtime_service import TENANT_ONLY_OPERATIONS
        self.assertIn(access.SLACK_POST_MESSAGE_OPERATION,
                      access.TRUSTED_AGENT_OPERATIONS)
        self.assertIn(access.SLACK_POST_MESSAGE_OPERATION,
                      TENANT_ONLY_OPERATIONS)
        self.assertNotIn(access.SLACK_POST_MESSAGE_OPERATION, access.OPERATIONS)

    def test_production_store_without_independent_authority_cannot_send(self):
        from backend.tenant_integrations import ComposioConnectStore
        store = ComposioConnectStore(
            ':memory:', (ORG_A, AGENT_A, PROFILE),
            slack_executor={'enabled': True, 'account_ref': ACCOUNT_REF})
        self.addCleanup(store.close)
        with self.assertRaises(BrokerError) as unavailable:
            store.slack_post_message(
                USER_A, ACCOUNT_REF, TEAM, CHANNEL, THREAD, 'Não enviar',
                str(uuid4()))
        self.assertEqual(unavailable.exception.code, 'integration_unavailable')


class RealComposioSlackDeliveryTests(unittest.TestCase):
    ACCOUNT = 'ca_slack_fixture'
    AUTH_CONFIG = 'ac_slack_fixture'

    def setUp(self):
        from backend.tenant_integrations import ComposioConnectStore
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.office_database = self.root / 'office.sqlite'
        scope_key = hashlib.sha256(json.dumps((ORG_A, AGENT_A, PROFILE)).encode()).hexdigest()
        self.account_ref = hashlib.sha256(
            f'{scope_key}:slack:{self.ACCOUNT}'.encode()).hexdigest()
        self.authority_active = True
        self.authority_calls, self.provider_calls = [], []
        self.lose_ack = False
        self.revoke_during_auth = False
        with sqlite3.connect(self.office_database) as db:
            db.execute('''CREATE TABLE office_slack_events(
                team_id TEXT NOT NULL,event_id TEXT NOT NULL,digest TEXT NOT NULL,
                organization TEXT NOT NULL,agent TEXT NOT NULL,actor TEXT NOT NULL,
                profile TEXT NOT NULL,channel_id TEXT NOT NULL,slack_user_id TEXT NOT NULL,
                event_type TEXT NOT NULL,message_ts TEXT NOT NULL,thread_ts TEXT NOT NULL,
                input_text TEXT NOT NULL,conversation_id TEXT NOT NULL,run_id TEXT NOT NULL,
                status TEXT NOT NULL,response_text TEXT NOT NULL,delivery_key TEXT NOT NULL,
                account_ref TEXT,outbound_ts TEXT,last_error TEXT,created REAL NOT NULL,
                updated REAL NOT NULL,PRIMARY KEY(team_id,event_id))''')
        self.store = ComposioConnectStore(
            self.root / 'composio.sqlite', (ORG_A, AGENT_A, PROFILE),
            api_key='LOCAL_TEST_KEY', auth_configs={'slack': self.AUTH_CONFIG},
            approval_database=self.office_database,
            slack_executor={'enabled': True, 'account_ref': self.account_ref},
            slack_delivery_authority=self.authority,
            transport=httpx.MockTransport(self.upstream))
        self.addCleanup(self.store.close)
        self.store.db.execute('INSERT INTO composio_connections VALUES(?,?,?,?,NULL,NULL)',
                              (self.store.scope_key, 'slack', self.ACCOUNT, self.AUTH_CONFIG))
        self.store.db.execute('INSERT INTO composio_consent_actors VALUES(?,?,?,?)',
                              (self.store.scope_key, 'slack', self.ACCOUNT, USER_A))

    def authority(self, **identity):
        self.authority_calls.append(dict(identity))
        return self.authority_active and identity == {
            'organization_id': ORG_A, 'agent_id': AGENT_A, 'actor_id': USER_A,
            'profile_id': PROFILE, 'account_ref': self.account_ref,
            'team_id': TEAM, 'channel_id': CHANNEL, 'slack_user_id': 'U_EVENT_ACTOR'}

    def upstream(self, request):
        self.provider_calls.append(request)
        if request.method == 'GET' and request.url.path.endswith('/connected_accounts/' + self.ACCOUNT):
            return httpx.Response(200, json={
                'id': self.ACCOUNT, 'user_id': self.store.user_id,
                'toolkit': {'slug': 'slack'},
                'auth_config': {'id': self.AUTH_CONFIG, 'is_disabled': False},
                'status': 'ACTIVE', 'is_disabled': False})
        self.assertEqual((request.method, request.url.path),
                         ('POST', '/api/v3.1/tools/execute/proxy'))
        body = json.loads(request.content)
        if body['endpoint'].endswith('/auth.test'):
            if self.revoke_during_auth:
                self.authority_active = False
            return httpx.Response(200, json={'status': 200, 'data': {
                'ok': True, 'team_id': TEAM, 'user_id': 'U_EXECUTOR'}})
        self.assertEqual(body['endpoint'], CHAT_POST_MESSAGE_ENDPOINT)
        self.assertEqual(body['body']['channel'], CHANNEL)
        self.assertEqual(body['body']['thread_ts'], THREAD)
        if self.lose_ack:
            raise httpx.ReadTimeout('fixture acknowledgement lost')
        return httpx.Response(200, json={'status': 200, 'data': {
            'ok': True, 'channel': CHANNEL, 'ts': '1795700001.000200'}})

    def reserve(self, key, text='Resposta verificada.', **overrides):
        values = dict(
            organization=ORG_A, agent=AGENT_A, actor=USER_A, profile=PROFILE,
            account_ref=self.account_ref, delivery_key=key, team_id=TEAM,
            channel_id=CHANNEL, thread_ts=THREAD, response_text=text,
            status='sending', slack_user_id='U_EVENT_ACTOR')
        values.update(overrides)
        with sqlite3.connect(self.office_database) as db:
            db.execute('''INSERT INTO office_slack_events(
                organization,agent,actor,profile,account_ref,delivery_key,team_id,
                channel_id,thread_ts,response_text,status,slack_user_id,
                event_id,digest,event_type,message_ts,input_text,conversation_id,
                run_id,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                tuple(values.values()) + (str(uuid4()), 'a' * 64, 'app_mention',
                    THREAD, 'entrada', str(uuid4()), str(uuid4()), time.time(), time.time()))

    def send_store(self, key, text='Resposta verificada.', **overrides):
        values = dict(actor_id=USER_A, account_ref=self.account_ref, team_id=TEAM,
                      channel_id=CHANNEL, thread_ts=THREAD, text=text,
                      idempotency_key=key)
        values.update(overrides)
        return self.store.slack_post_message(**values)

    def test_proof_mismatch_or_revoked_authority_stops_before_provider(self):
        key = str(uuid4())
        self.reserve(key)
        for changes in ({'channel_id': 'C_OTHER'}, {'text': 'Outro texto'},
                        {'idempotency_key': str(uuid4())}, {'actor_id': str(uuid4())},
                        {'account_ref': 'b' * 64}):
            with self.subTest(changes=changes), self.assertRaises(BrokerError):
                self.send_store(key, **changes)
        self.assertEqual(self.provider_calls, [])
        self.assertEqual(self.authority_calls, [])
        self.authority_active = False
        with self.assertRaises(BrokerError) as revoked:
            self.send_store(key)
        self.assertEqual(revoked.exception.code, 'integration_access_denied')
        self.assertEqual(self.provider_calls, [])

    def test_real_store_replay_and_uncertain_delivery_are_one_shot(self):
        broker = IntegrationBroker(
            {'organization_id': ORG_A, 'agent_id': AGENT_A},
            self.root / 'broker.sqlite', object(), composio=self.store,
            profile_id=PROFILE)
        self.addCleanup(broker.db.close)
        transport = ComposioSlackTransport(
            (ORG_A, AGENT_A, USER_A, PROFILE), self.account_ref, TEAM,
            client=DirectClient(broker))
        first_key = str(uuid4())
        self.reserve(first_key)
        first = dict(team_id=TEAM, channel_id=CHANNEL, thread_ts=THREAD,
                     text='Resposta verificada.', idempotency_key=first_key)
        self.assertEqual(transport.post_message(**first), {'ts': '1795700001.000200'})
        calls = len(self.provider_calls)
        self.assertEqual(transport.post_message(**first), {'ts': '1795700001.000200'})
        self.assertEqual(len(self.provider_calls), calls)

        uncertain_key = str(uuid4())
        self.reserve(uncertain_key, 'Resposta incerta.')
        uncertain = dict(team_id=TEAM, channel_id=CHANNEL, thread_ts=THREAD,
                         text='Resposta incerta.', idempotency_key=uncertain_key)
        self.lose_ack = True
        with self.assertRaises(BrokerError):
            transport.post_message(**uncertain)
        calls = len(self.provider_calls)
        with self.assertRaises(BrokerError) as fenced:
            transport.post_message(**uncertain)
        self.assertEqual(fenced.exception.code, 'integration_execution_uncertain')
        self.assertEqual(len(self.provider_calls), calls)

    def test_revocation_during_account_check_blocks_message_write(self):
        key = str(uuid4())
        self.reserve(key)
        self.revoke_during_auth = True
        with self.assertRaises(BrokerError) as denied:
            self.send_store(key)
        self.assertEqual(denied.exception.code, 'integration_access_denied')
        endpoints = [json.loads(call.content).get('endpoint') for call in self.provider_calls
                     if call.method == 'POST']
        self.assertEqual(endpoints, ['https://slack.com/api/auth.test'])

    def test_startup_only_fences_pending_rows_for_its_own_profile(self):
        database = self.root / 'shared-broker.sqlite'
        broker = IntegrationBroker(
            {'organization_id': ORG_A, 'agent_id': AGENT_A}, database,
            object(), composio=self.store, profile_id=PROFILE)
        other_scope = ':'.join((ORG_A, AGENT_A, 'other-profile', 'slack'))
        own_scope = ':'.join((ORG_A, AGENT_A, PROFILE, 'slack'))
        for scope, key in ((other_scope, str(uuid4())), (own_scope, str(uuid4()))):
            broker.db.execute('INSERT INTO slack_delivery_commands VALUES(?,?,?,?,?,?,?)',
                              (scope, USER_A, key, 'a' * 64, 'pending', None, 'now'))
        broker.db.close()
        reopened = IntegrationBroker(
            {'organization_id': ORG_A, 'agent_id': AGENT_A}, database,
            object(), composio=self.store, profile_id=PROFILE)
        self.addCleanup(reopened.db.close)
        states = dict(reopened.db.execute(
            'SELECT scope,state FROM slack_delivery_commands').fetchall())
        self.assertEqual(states[own_scope], 'uncertain')
        self.assertEqual(states[other_scope], 'pending')

    def test_office_to_transport_to_real_store_preserves_proof_and_thread(self):
        class Capabilities:
            def authorize_slack_team_channel(inner_self, **scope):
                return (scope['organization_id'], scope['agent_id'], scope['actor_id'],
                        scope['profile_id'], scope['team_id'], scope['channel_id'],
                        scope['slack_user_id'], scope['operation']) == (
                    ORG_A, AGENT_A, USER_A, PROFILE, TEAM, CHANNEL,
                    'U_EVENT_ACTOR', 'receive_and_reply')

        broker = IntegrationBroker(
            {'organization_id': ORG_A, 'agent_id': AGENT_A},
            self.root / 'office-broker.sqlite', object(), composio=self.store,
            profile_id=PROFILE)
        self.addCleanup(broker.db.close)
        transport = ComposioSlackTransport(
            (ORG_A, AGENT_A, USER_A, PROFILE), self.account_ref, TEAM,
            client=DirectClient(broker))
        native = FakeNative()
        secret = 'fixture-slack-signing-secret'
        office = OfficeActions({
            'bindings': [{'organization_id': ORG_A, 'agent_id': AGENT_A,
                          'profiles': ['default', PROFILE]}],
            'slack_signing_secrets': {TEAM: secret},
            'slack_team_channels': [{
                'organization_id': ORG_A, 'agent_id': AGENT_A, 'actor_id': USER_A,
                'profile_id': PROFILE, 'app_id': 'A_FIXTURE', 'team_id': TEAM,
                'channel_id': CHANNEL, 'participant_user_ids': ['U_EVENT_ACTOR'],
                'event_types': ['app_mention']}],
        }, str(self.office_database), native=native, slack_transport=transport,
            slack_capabilities=Capabilities())
        self.addCleanup(office.db.close)
        payload = {'type': 'event_callback', 'api_app_id': 'A_FIXTURE',
                   'team_id': TEAM, 'event_id': 'Ev_real_store',
                   'event': {'type': 'app_mention', 'channel': CHANNEL,
                             'user': 'U_EVENT_ACTOR', 'text': 'Prepare o resumo',
                             'ts': THREAD}}
        raw = json.dumps(payload, separators=(',', ':'))
        timestamp = str(int(time.time()))
        signature = 'v0=' + hmac.new(
            secret.encode(), f'v0:{timestamp}:{raw}'.encode(), hashlib.sha256).hexdigest()
        office.request('slack_event_ingest', ORG_A, AGENT_A,
                       raw_body=raw, timestamp=timestamp, signature=signature)
        office.tick()
        native.complete('Resposta do Office real.')
        office.tick()
        row = office.db.execute(
            "SELECT status,account_ref,thread_ts,response_text FROM office_slack_events "
            "WHERE event_id='Ev_real_store'").fetchone()
        self.assertEqual(tuple(row), ('delivered', self.account_ref, THREAD,
                                     'Resposta do Office real.'))
        proxy_body = next(json.loads(call.content) for call in self.provider_calls
                          if call.method == 'POST' and
                          json.loads(call.content).get('endpoint') == CHAT_POST_MESSAGE_ENDPOINT)
        self.assertEqual(proxy_body['body'], {
            'channel': CHANNEL, 'thread_ts': THREAD,
            'text': 'Resposta do Office real.', 'reply_broadcast': False})


if __name__ == '__main__':
    unittest.main()
