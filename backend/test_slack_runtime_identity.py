"""Offline proof for the Slack runtime identity boundary."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4

import httpx

from backend.slack_capability_adapter import SlackCapabilityAdapter
from backend import integration_capabilities as access
from backend.operations import BrokerError
from backend.slack_runtime_identity import (
    ComposioSlackIdentityClient, SLACK_AUTH_TEST_ENDPOINT,
    SlackRuntimeIdentityVerifier,
)
from backend.tenant_integration_broker import IntegrationBroker
from backend.tenant_integrations import ComposioConnectStore
from backend.tenant_runtime_service import TENANT_ONLY_OPERATIONS


ORG = '11111111-1111-1111-1111-111111111111'
AGENT = '22222222-2222-2222-2222-222222222222'
ACTOR = '33333333-3333-3333-3333-333333333333'
PROFILE = 'sales'
TEAM = 'T_FIXTURE'
ACCOUNT_REF = 'a' * 64
CHANNEL = 'C_ALLOWED'
SLACK_ACTOR = 'U_ALLOWED'
SLACK_EXECUTOR = 'U_EXECUTOR'
COMPOSIO_ACCOUNT = 'ca_slack_fixture'
COMPOSIO_AUTH = 'ac_slack_fixture'


class CapabilityFixture:
    def __init__(self):
        self.account_ref = ACCOUNT_REF

    def request(self, operation, organization_id, agent_id, **kwargs):
        return access.capability(
            (organization_id, agent_id, kwargs['profile_id']), 'slack',
            kwargs['context'], 'connected', account_ref=self.account_ref,
            names=[access.SLACK_RECEIVE_AND_REPLY], reason=None)


def executor():
    return dict(organization_id=ORG, agent_id=AGENT, actor_id=ACTOR,
                profile_id=PROFILE, team_id=TEAM,
                account_ref=ACCOUNT_REF, enabled=True)


def authorize(adapter):
    return adapter.authorize_slack_team_channel(
        organization_id=ORG, agent_id=AGENT, actor_id=ACTOR,
        profile_id=PROFILE, team_id=TEAM, channel_id=CHANNEL,
        slack_user_id=SLACK_ACTOR, operation='receive_and_reply')


class ComposioFixture:
    def __init__(self):
        self.identity = {'ok': True, 'team_id': TEAM, 'user_id': SLACK_EXECUTOR}
        self.calls = []

    def auth_test(self, **scope):
        self.calls.append(scope)
        return self.identity


class NativeFixture:
    def __init__(self):
        self.identity = {'ok': True, 'team_id': TEAM, 'user_id': SLACK_EXECUTOR}
        self.pages = [{'ok': True, 'members': [SLACK_ACTOR, SLACK_EXECUTOR],
                       'response_metadata': {'next_cursor': ''}}]
        self.auth_calls = []
        self.member_calls = []

    def auth_test(self, **scope):
        self.auth_calls.append(scope)
        return self.identity

    def conversations_members(self, **scope):
        self.member_calls.append(scope)
        return self.pages[len(self.member_calls) - 1]


class ActorsFixture:
    def __init__(self):
        self.active = True
        self.slack_user_id = SLACK_ACTOR
        self.calls = []

    def current_actor(self, **scope):
        self.calls.append(scope)
        return {'organization_id': ORG, 'agent_id': AGENT, 'actor_id': ACTOR,
                'profile_id': PROFILE, 'team_id': scope['team_id'],
                'slack_user_id': self.slack_user_id,
                'active': self.active}


class SlackRuntimeIdentityVerifierTests(unittest.TestCase):
    def setUp(self):
        self.composio = ComposioFixture()
        self.native = NativeFixture()
        self.actors = ActorsFixture()
        self.verifier = SlackRuntimeIdentityVerifier(
            self.composio, self.native, self.actors)

    def verify(self, **changes):
        identity = dict(organization_id=ORG, agent_id=AGENT, actor_id=ACTOR,
                        profile_id=PROFILE, team_id=TEAM, channel_id=CHANNEL,
                        slack_user_id=SLACK_ACTOR, account_ref=ACCOUNT_REF)
        identity.update(changes)
        return self.verifier(**identity)

    def test_exact_auth_test_identity_current_actor_and_membership_are_required(self):
        self.assertTrue(self.verify())
        self.assertEqual(self.composio.calls, [{
            'organization_id': ORG, 'agent_id': AGENT, 'actor_id': ACTOR,
            'profile_id': PROFILE, 'account_ref': ACCOUNT_REF,
        }])
        self.assertEqual(self.native.member_calls[0]['limit'], 200)
        self.assertEqual(self.native.member_calls[0]['cursor'], '')

    def test_mismatched_composio_and_native_principals_fail_closed(self):
        for target, change in ((self.composio, {'user_id': 'U_OTHER'}),
                               (self.native, {'team_id': 'T_OTHER'})):
            with self.subTest(target=target.__class__.__name__, change=change):
                original = dict(target.identity)
                target.identity.update(change)
                self.assertFalse(self.verify())
                target.identity = original

    def test_inactive_or_differently_bound_doers_actor_fails_before_slack_calls(self):
        self.actors.active = False
        self.assertFalse(self.verify())
        self.assertEqual(self.composio.calls, [])
        self.actors.active = True
        self.actors.slack_user_id = 'U_OTHER'
        self.assertFalse(self.verify())
        self.assertEqual(self.composio.calls, [])

    def test_both_executor_and_event_actor_must_be_channel_members(self):
        for members in ([SLACK_ACTOR], [SLACK_EXECUTOR], []):
            with self.subTest(members=members):
                self.native.pages = [{'ok': True, 'members': members,
                                      'response_metadata': {'next_cursor': ''}}]
                self.native.member_calls = []
                self.assertFalse(self.verify())

    def test_membership_paginates_with_a_hard_limit_and_rejects_cursor_loops(self):
        self.native.pages = [
            {'ok': True, 'members': [SLACK_ACTOR],
             'response_metadata': {'next_cursor': 'next'}},
            {'ok': True, 'members': [SLACK_EXECUTOR],
             'response_metadata': {'next_cursor': ''}},
        ]
        self.assertTrue(self.verify())
        self.assertEqual([call['cursor'] for call in self.native.member_calls], ['', 'next'])
        looping_native = NativeFixture()
        looping_native.pages = [
            {'ok': True, 'members': [SLACK_ACTOR],
             'response_metadata': {'next_cursor': 'same'}},
            {'ok': True, 'members': [SLACK_ACTOR],
             'response_metadata': {'next_cursor': 'same'}},
        ]
        verifier = SlackRuntimeIdentityVerifier(
            self.composio, looping_native, self.actors, max_member_pages=2)
        self.assertFalse(verifier(
            organization_id=ORG, agent_id=AGENT, actor_id=ACTOR,
            profile_id=PROFILE, team_id=TEAM, channel_id=CHANNEL,
            slack_user_id=SLACK_ACTOR, account_ref=ACCOUNT_REF))
        self.assertEqual(len(looping_native.member_calls), 2)

    def test_errors_malformed_results_and_invalid_scope_fail_closed(self):
        self.composio.auth_test = lambda **_: (_ for _ in ()).throw(RuntimeError('offline'))
        self.assertFalse(self.verify())
        self.assertFalse(self.verify(account_ref='not-a-ref'))

    def test_composes_with_capability_adapter_and_account_ref(self):
        client = CapabilityFixture()
        adapter = SlackCapabilityAdapter(
            lambda organization, agent: client, self.verifier, [executor()])
        self.assertTrue(authorize(adapter))
        client.account_ref = 'b' * 64
        self.assertFalse(authorize(adapter))


class ComposioSlackAuthTestTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.calls = []
        scope_key = hashlib.sha256(json.dumps((ORG, AGENT, PROFILE)).encode()).hexdigest()
        self.account_ref = hashlib.sha256(
            f'{scope_key}:slack:{COMPOSIO_ACCOUNT}'.encode()).hexdigest()
        self.active = True
        self.slack_ok = True
        self.store = ComposioConnectStore(
            self.root / 'composio.sqlite', (ORG, AGENT, PROFILE),
            api_key='LOCAL_TEST_KEY', auth_configs={'slack': COMPOSIO_AUTH},
            slack_executor={'enabled': True, 'account_ref': self.account_ref},
            transport=httpx.MockTransport(self.upstream))
        self.addCleanup(self.store.close)
        self.store.db.execute('INSERT INTO composio_connections VALUES(?,?,?,?,NULL,NULL)',
                              (self.store.scope_key, 'slack', COMPOSIO_ACCOUNT, COMPOSIO_AUTH))
        self.store.db.execute('INSERT INTO composio_consent_actors VALUES(?,?,?,?)',
                              (self.store.scope_key, 'slack', COMPOSIO_ACCOUNT, ACTOR))
        self.broker = IntegrationBroker(
            {'organization_id': ORG, 'agent_id': AGENT},
            self.root / 'broker.sqlite', object(), composio=self.store,
            profile_id=PROFILE)
        self.addCleanup(self.broker.db.close)

        class DirectClient:
            def __init__(direct, broker):
                direct.broker = broker
                direct.calls = []

            def request(direct, operation, organization_id, agent_id, **kwargs):
                direct.calls.append((operation, organization_id, agent_id, kwargs))
                return direct.broker.request(
                    operation, organization_id, agent_id, **kwargs)

        self.direct = DirectClient(self.broker)
        self.client = ComposioSlackIdentityClient(
            (ORG, AGENT, PROFILE), client=self.direct)

    def upstream(self, request):
        self.calls.append(request)
        if request.method == 'GET':
            self.assertEqual(request.url.path,
                             '/api/v3.1/connected_accounts/' + COMPOSIO_ACCOUNT)
            return httpx.Response(200, json={
                'id': COMPOSIO_ACCOUNT, 'user_id': self.store.user_id,
                'toolkit': {'slug': 'slack'},
                'auth_config': {'id': COMPOSIO_AUTH, 'is_disabled': False},
                'status': 'ACTIVE' if self.active else 'REVOKED',
                'is_disabled': not self.active,
            })
        self.assertEqual((request.method, request.url.path),
                         ('POST', '/api/v3.1/tools/execute/proxy'))
        payload = json.loads(request.content)
        self.assertEqual(payload, {
            'connected_account_id': COMPOSIO_ACCOUNT,
            'user_id': self.store.user_id,
            'endpoint': SLACK_AUTH_TEST_ENDPOINT,
            'method': 'POST',
        })
        return httpx.Response(200, json={
            'status': 200,
            'data': {'ok': self.slack_ok, 'team_id': TEAM,
                     'user_id': SLACK_EXECUTOR,
                     'url': 'https://fixture.slack.com/', 'team': 'Private fixture'},
        })

    def auth_test(self, actor=ACTOR, account_ref=None):
        return self.client.auth_test(
            organization_id=ORG, agent_id=AGENT, actor_id=actor,
            profile_id=PROFILE, account_ref=account_ref or self.account_ref)

    def test_exact_consented_account_calls_only_fixed_auth_test_and_projects_identity(self):
        self.assertEqual(self.auth_test(), {
            'ok': True, 'team_id': TEAM, 'user_id': SLACK_EXECUTOR,
        })
        self.assertEqual([call.method for call in self.calls], ['GET', 'POST'])
        self.assertNotIn('url', self.auth_test())
        self.assertEqual(len(self.direct.calls), 2)

    def test_wrong_account_actor_revocation_and_slack_denial_fail_closed(self):
        for actor, account_ref in ((str(uuid4()), self.account_ref),
                                   (ACTOR, 'b' * 64)):
            with self.subTest(actor=actor, account_ref=account_ref):
                self.calls.clear()
                with self.assertRaises(BrokerError):
                    self.auth_test(actor=actor, account_ref=account_ref)
                self.assertEqual(self.calls, [])
        self.active = False
        with self.assertRaises(BrokerError) as revoked:
            self.auth_test()
        self.assertEqual(revoked.exception.code, 'integration_authorization_required')
        self.active = True
        self.slack_ok = False
        with self.assertRaises(BrokerError) as denied:
            self.auth_test()
        self.assertEqual(denied.exception.code, 'integration_authorization_required')

    def test_disabled_executor_and_malformed_broker_request_fail_closed(self):
        self.store.slack_executor['enabled'] = False
        with self.assertRaises(BrokerError) as disabled:
            self.auth_test()
        self.assertEqual(disabled.exception.code, 'integration_authorization_required')
        self.store.slack_executor['enabled'] = True
        with self.assertRaises(BrokerError) as malformed:
            self.broker.request(
                access.SLACK_AUTH_TEST_OPERATION, ORG, AGENT,
                profile_id=PROFILE, actor_id=ACTOR,
                account_ref=self.account_ref, endpoint='https://example.test')
        self.assertEqual(malformed.exception.code, 'invalid_change')

    def test_operation_is_tenant_only_and_client_scope_cannot_be_overridden(self):
        self.assertIn(access.SLACK_AUTH_TEST_OPERATION, access.TRUSTED_AGENT_OPERATIONS)
        self.assertIn(access.SLACK_AUTH_TEST_OPERATION, TENANT_ONLY_OPERATIONS)
        self.assertNotIn(access.SLACK_AUTH_TEST_OPERATION, access.OPERATIONS)
        with self.assertRaises(BrokerError):
            self.client.auth_test(
                organization_id=ORG, agent_id=AGENT, actor_id=ACTOR,
                profile_id='default', account_ref=self.account_ref)
        self.assertEqual(self.direct.calls, [])


if __name__ == '__main__':
    unittest.main()
