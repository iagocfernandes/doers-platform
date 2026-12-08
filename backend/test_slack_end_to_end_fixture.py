"""Signed HTTP to Office and capability contract, entirely offline."""
import tempfile
import time
import unittest
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
import jwt

from backend import integration_capabilities as access
from backend.office_actions import OfficeActions
from backend.slack_actor_binding import SlackActorBindingStore
from backend.slack_capability_adapter import SlackCapabilityAdapter
from backend.slack_events_http import create_app
from backend.slack_oidc import SlackOidcVerifier
from backend.slack_runtime_identity import SlackRuntimeIdentityVerifier
from backend.test_office_actions import FakeNative
from backend.test_platform import ORG_A, AGENT_A, USER_A
from backend import test_slack_oidc as oidc_fixture
from backend import test_slack_events_http as http_fixture
from backend import test_slack_team_channels as slack_fixture

TEAM, CHANNEL, SLACK_USER = slack_fixture.TEAM, slack_fixture.CHANNEL, slack_fixture.SLACK_USER
APP, SIGNING_SECRET = slack_fixture.APP, slack_fixture.SIGNING_SECRET
PROFILE = 'product-engineer'
ACCOUNT_REF = 'a' * 64
SLACK_EXECUTOR = 'U_EXECUTOR'
OIDC_CLIENT_ID = 'slack-client-fixture'
OIDC_REDIRECT_URI = 'https://doers.test/integrations/oauth/callback'


class CapabilityBroker:
    def __init__(self):
        self.ref = ACCOUNT_REF
        self.calls = []

    def request(self, operation, organization, agent, **kwargs):
        self.calls.append((operation, organization, agent, kwargs))
        return access.capability((organization, agent, kwargs['profile_id']), 'slack',
                                 'slack', 'connected', account_ref=self.ref,
                                 names=[access.SLACK_RECEIVE_AND_REPLY], reason=None)


class MembershipAuthority:
    """Fixture for the existing authenticated Doers membership authority."""

    def __init__(self):
        self.active = True

    def current_actor(self, **scope):
        expected = (ORG_A, AGENT_A, USER_A, PROFILE)
        current = tuple(scope[key] for key in (
            'organization_id', 'agent_id', 'actor_id', 'profile_id'))
        return {**scope, 'active': self.active is True and current == expected}


class TeamAuthority:
    def __init__(self):
        self.active = True

    def current_team(self, **scope):
        expected = (ORG_A, AGENT_A, PROFILE, TEAM)
        current = tuple(scope[key] for key in (
            'organization_id', 'agent_id', 'profile_id', 'team_id'))
        return {**scope, 'active': self.active is True and current == expected}


class RuntimeSlackFixture:
    """The effective Composio and native identities, without a network client."""

    def __init__(self):
        self.auth_calls = []
        self.member_calls = []

    def auth_test(self, **scope):
        self.auth_calls.append(dict(scope))
        return {'ok': True, 'team_id': TEAM, 'user_id': SLACK_EXECUTOR}

    def conversations_members(self, **scope):
        self.member_calls.append(dict(scope))
        return {'ok': True, 'members': [SLACK_USER, SLACK_EXECUTOR],
                'response_metadata': {'next_cursor': ''}}


class SlackEndToEndFixtureTests(unittest.TestCase):
    def test_signed_event_through_capability_and_office_replies_once(self):
        with tempfile.TemporaryDirectory(dir=Path('/tmp').resolve()) as temporary:
            broker, native, transport = CapabilityBroker(), FakeNative(), slack_fixture.FixtureSlackTransport()
            executor = dict(organization_id=ORG_A, agent_id=AGENT_A, actor_id=USER_A,
                            profile_id='product-engineer', team_id=TEAM,
                            account_ref=broker.ref, enabled=True)
            capabilities = SlackCapabilityAdapter(lambda org, agent: broker, lambda **_: True, [executor])
            office = OfficeActions(slack_fixture.SlackTeamChannelTests.configuration(),
                                   str(Path(temporary) / 'office.sqlite'), native=native,
                                   slack_transport=transport, slack_capabilities=capabilities)
            self.addCleanup(office.db.close)
            http = TestClient(create_app(dict(organization_id=ORG_A, agent_id=AGENT_A,
                                              app_id=APP, team_id=TEAM, signing_secret=SIGNING_SECRET,
                                              office_socket='/fixture/office.sock'), office))
            payload = {'type': 'event_callback', 'api_app_id': APP, 'team_id': TEAM,
                       'event_id': 'Ev_1', 'event': {'type': 'app_mention', 'channel': CHANNEL,
                       'user': SLACK_USER, 'text': 'Prepare o resumo', 'ts': '1795700000.000100'}}
            raw = http_fixture.SlackEventsHttpTests.body(payload)
            headers = http_fixture.SlackEventsHttpTests.headers(raw)
            self.assertEqual(http.post('/slack/events', content=raw, headers=headers).status_code, 200)
            self.assertEqual(http.post('/slack/events', content=raw, headers=headers).status_code, 200)
            office.tick()
            native.complete('Resposta do perfil.')
            office.tick()
            self.assertEqual(len(transport.calls), 1)
            self.assertEqual(transport.calls[0]['thread_ts'], payload['event']['ts'])
            self.assertEqual(transport.calls[0]['channel_id'], CHANNEL)
            self.assertTrue(all(call[3]['actor_id'] == USER_A and
                                call[3]['profile_id'] == 'product-engineer' for call in broker.calls))
            broker.ref = 'b' * 64
            payload['event_id'] = 'Ev_2'
            raw = http_fixture.SlackEventsHttpTests.body(payload)
            self.assertEqual(http.post('/slack/events', content=raw,
                                       headers=http_fixture.SlackEventsHttpTests.headers(raw)).status_code, 403)
            self.assertEqual(len(transport.calls), 1)


class SlackOidcOfficeEndToEndFixtureTests(unittest.TestCase):
    """One proof from signed OIDC consent through the native Office reply path."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(dir=Path('/tmp').resolve())
        self.addCleanup(self.temporary.cleanup)
        root = Path(self.temporary.name)
        self.now = int(time.time())
        self.membership = MembershipAuthority()
        self.teams = TeamAuthority()
        self.oidc_http = oidc_fixture.OfflineHttpClient()
        self.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public = self.private_key.public_key().public_numbers()
        self.oidc_http.jwks_response = oidc_fixture.FixtureResponse(200, {'keys': [{
            'kty': 'RSA', 'kid': 'fixture-key', 'use': 'sig', 'alg': 'RS256',
            'n': oidc_fixture.b64url(public.n), 'e': oidc_fixture.b64url(public.e),
        }]})
        self.oidc = SlackOidcVerifier(
            OIDC_CLIENT_ID, 'fixture-client-secret', OIDC_REDIRECT_URI,
            http_client=self.oidc_http, clock=lambda: self.now)
        self.binding = SlackActorBindingStore(
            root / 'bindings.sqlite', self.membership, self.teams, self.oidc,
            OIDC_CLIENT_ID, clock=lambda: self.now)
        self.addCleanup(self.binding.close)
        self._bind_signed_oidc_actor()

        self.runtime_slack = RuntimeSlackFixture()
        identity = SlackRuntimeIdentityVerifier(
            self.runtime_slack, self.runtime_slack, self.binding)
        self.broker = CapabilityBroker()
        executor = dict(
            organization_id=ORG_A, agent_id=AGENT_A, actor_id=USER_A,
            profile_id=PROFILE, team_id=TEAM, account_ref=ACCOUNT_REF,
            enabled=True)
        self.capabilities = SlackCapabilityAdapter(
            lambda organization, agent: self.broker, identity, [executor])
        self.native = FakeNative()
        self.transport = slack_fixture.FixtureSlackTransport()
        self.office = OfficeActions(
            slack_fixture.SlackTeamChannelTests.configuration(),
            str(root / 'office.sqlite'), native=self.native,
            slack_transport=self.transport, slack_capabilities=self.capabilities)
        self.addCleanup(self.office.db.close)
        self.http = TestClient(create_app({
            'organization_id': ORG_A, 'agent_id': AGENT_A,
            'app_id': APP, 'team_id': TEAM, 'signing_secret': SIGNING_SECRET,
            'office_socket': '/fixture/office.sock',
        }, self.office))
        self.addCleanup(self.http.close)

    def _binding_scope(self):
        return dict(organization_id=ORG_A, agent_id=AGENT_A, actor_id=USER_A,
                    profile_id=PROFILE, team_id=TEAM)

    def _bind_signed_oidc_actor(self):
        challenge = self.binding.begin_binding(
            **self._binding_scope(), authenticated_actor_id=USER_A, consent=True)
        token = jwt.encode({
            'iss': 'https://slack.com', 'aud': OIDC_CLIENT_ID,
            'exp': self.now + 300, 'iat': self.now - 5,
            'sub': SLACK_USER, 'nonce': challenge['nonce'],
            'https://slack.com/team_id': TEAM,
            'https://slack.com/user_id': SLACK_USER,
        }, self.private_key, algorithm='RS256', headers={'kid': 'fixture-key'})
        self.oidc_http.token_response = oidc_fixture.FixtureResponse(
            200, {'ok': True, 'id_token': token})
        result = self.binding.complete_binding(
            **self._binding_scope(), authenticated_actor_id=USER_A, consent=True,
            state=challenge['state'], authorization_response={'code': 'fixture-code'})
        self.assertEqual(result, {
            'bound': True, 'team_id': TEAM, 'slack_user_id': SLACK_USER})

    @staticmethod
    def _payload(event_id, *, team=TEAM, channel=CHANNEL, user=SLACK_USER,
                 ts='1795700000.000100'):
        return {
            'type': 'event_callback', 'api_app_id': APP, 'team_id': team,
            'event_id': event_id,
            'event': {'type': 'app_mention', 'channel': channel,
                      'user': user, 'text': 'Prepare o resumo', 'ts': ts},
        }

    def _post(self, payload):
        raw = http_fixture.SlackEventsHttpTests.body(payload)
        return self.http.post(
            '/slack/events', content=raw,
            headers=http_fixture.SlackEventsHttpTests.headers(raw))

    def test_signed_oidc_binding_gates_scoped_idempotent_thread_reply_and_revocation(self):
        self.assertEqual([call[:2] for call in self.oidc_http.calls], [
            ('POST', oidc_fixture.SLACK_TOKEN_ENDPOINT),
            ('GET', oidc_fixture.SLACK_JWKS_ENDPOINT),
        ])

        first = self._payload('Ev_oidc_1')
        self.assertEqual(self._post(first).status_code, 200)
        self.assertEqual(self._post(first).status_code, 200)
        self.assertEqual(self.office.db.execute(
            'SELECT count(*) FROM office_slack_events').fetchone()[0], 1)
        self.assertEqual(self.office.db.execute(
            'SELECT count(*) FROM office_runs').fetchone()[0], 1)

        outside_scope = self._payload('Ev_other_channel', channel='C_OTHER')
        self.assertEqual(self._post(outside_scope).status_code, 403)
        other_user = self._payload('Ev_other_user', user='U_OTHER')
        self.assertEqual(self._post(other_user).status_code, 403)
        other_team = self._payload('Ev_other_team', team='T_OTHER')
        self.assertEqual(self._post(other_team).status_code, 403)
        self.assertEqual(self.office.db.execute(
            'SELECT count(*) FROM office_slack_events').fetchone()[0], 1)

        self.office.tick()
        self.native.complete('Resposta do perfil verificado.')
        self.office.tick()
        self.assertEqual(len(self.transport.calls), 1)
        self.assertEqual(
            (self.transport.calls[0]['team_id'],
             self.transport.calls[0]['channel_id'],
             self.transport.calls[0]['thread_ts']),
            (TEAM, CHANNEL, first['event']['ts']))
        self.assertEqual(self.transport.calls[0]['text'],
                         'Resposta do perfil verificado.')
        admissions = [call for call in self.native.calls
                      if call[1] == 'POST' and call[2] is None]
        self.assertEqual(len(admissions), 1)
        self.assertEqual(len(self.native.runs), 1)

        accepted_before_revocation = self._payload(
            'Ev_oidc_2', ts='1795700000.000200')
        self.assertEqual(self._post(accepted_before_revocation).status_code, 200)
        self.office.tick()
        self.assertEqual(len(self.native.runs), 2)
        self.native.complete('Resposta concluída, mas já revogada.')
        self.assertTrue(all(run['status'] == 'completed'
                            for run in self.native.runs.values()))
        self.assertEqual(self.binding.revoke_binding(
            **self._binding_scope(), authenticated_actor_id=USER_A),
            {'revoked': True, 'team_id': TEAM})
        self.office.tick()
        revoked = self.office.request(
            'slack_event_get', ORG_A, AGENT_A, actor_id=USER_A,
            team_id=TEAM, event_id='Ev_oidc_2')['slack_event']
        self.assertEqual(revoked['status'], 'revoked')
        self.assertEqual(len(self.transport.calls), 1)

        self.assertEqual(self._post(self._payload(
            'Ev_oidc_3', ts='1795700000.000300')).status_code, 403)
        self.assertEqual(self.office.db.execute(
            'SELECT count(*) FROM office_slack_events').fetchone()[0], 2)
        self.assertGreaterEqual(len(self.runtime_slack.auth_calls), 4)
        self.assertTrue(all(call['channel_id'] == CHANNEL
                            for call in self.runtime_slack.member_calls))


if __name__ == '__main__':
    unittest.main()
