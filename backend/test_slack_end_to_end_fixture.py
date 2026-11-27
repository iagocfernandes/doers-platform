"""Signed HTTP to Office and capability contract, entirely offline."""
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend import integration_capabilities as access
from backend.office_actions import OfficeActions
from backend.slack_capability_adapter import SlackCapabilityAdapter
from backend.slack_events_http import create_app
from backend.test_office_actions import FakeNative
from backend.test_platform import ORG_A, AGENT_A, USER_A
from backend import test_slack_events_http as http_fixture
from backend import test_slack_team_channels as slack_fixture

TEAM, CHANNEL, SLACK_USER = slack_fixture.TEAM, slack_fixture.CHANNEL, slack_fixture.SLACK_USER
APP, SIGNING_SECRET = slack_fixture.APP, slack_fixture.SIGNING_SECRET


class CapabilityBroker:
    def __init__(self):
        self.ref = 'a' * 64
        self.calls = []

    def request(self, operation, organization, agent, **kwargs):
        self.calls.append((operation, organization, agent, kwargs))
        return access.capability((organization, agent, kwargs['profile_id']), 'slack',
                                 'slack', 'connected', account_ref=self.ref,
                                 names=[access.SLACK_RECEIVE_AND_REPLY], reason=None)


class SlackEndToEndFixtureTests(unittest.TestCase):
    def test_signed_event_through_capability_and_office_replies_once(self):
        with tempfile.TemporaryDirectory() as temporary:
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


if __name__ == '__main__':
    unittest.main()
