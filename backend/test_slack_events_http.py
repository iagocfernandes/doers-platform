"""Offline Slack HTTP ingress tests; no socket or external request is made."""
import hashlib
import hmac
import json
import time
import unittest

from fastapi.testclient import TestClient

from backend.slack_events_http import create_app
from backend.slack_team_channels import MAX_EVENT_BYTES
from backend.test_platform import AGENT_A, ORG_A


APP = 'A_DOERS'
TEAM = 'T_DOERS'
SECRET = 'fixture-slack-signing-secret'


class FakeOffice:
    def __init__(self):
        self.calls = []

    def request(self, *args, **kwargs):
        self.calls.append((args, kwargs))
        return {'slack_event': {'status': 'accepted'}}


class SlackEventsHttpTests(unittest.TestCase):
    def setUp(self):
        self.office = FakeOffice()
        self.config = {
            'organization_id': ORG_A, 'agent_id': AGENT_A,
            'app_id': APP, 'team_id': TEAM, 'signing_secret': SECRET,
            'office_socket': '/fixture/office.sock',
        }
        self.client = TestClient(create_app(self.config, self.office))

    @staticmethod
    def body(payload):
        return json.dumps(payload, separators=(',', ':'))

    @staticmethod
    def headers(raw_body, timestamp=None, secret=SECRET):
        timestamp = timestamp or str(int(time.time()))
        signature = 'v0=' + hmac.new(
            secret.encode(), f'v0:{timestamp}:{raw_body}'.encode(), hashlib.sha256).hexdigest()
        return {'x-slack-request-timestamp': timestamp, 'x-slack-signature': signature,
                'content-type': 'application/json'}

    def test_signed_challenge_is_answered_without_dispatch(self):
        raw = self.body({'type': 'url_verification', 'challenge': 'fixture-challenge'})
        response = self.client.post('/slack/events', content=raw, headers=self.headers(raw))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.text, 'fixture-challenge')
        self.assertEqual(self.office.calls, [])

    def test_signed_event_for_bound_app_and_team_forwards_without_actor(self):
        raw = self.body({'type': 'event_callback', 'api_app_id': APP, 'team_id': TEAM,
                         'event_id': 'Ev_1', 'event': {'type': 'app_mention'}})
        headers = self.headers(raw)
        response = self.client.post('/slack/events', content=raw, headers=headers)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {'ok': True})
        args, kwargs = self.office.calls.pop()
        self.assertEqual(args, ('slack_event_ingest', ORG_A, AGENT_A))
        self.assertEqual(kwargs, {'raw_body': raw,
                                  'timestamp': headers['x-slack-request-timestamp'],
                                  'signature': headers['x-slack-signature']})
        self.assertNotIn('actor_id', kwargs)

    def test_signature_app_team_type_and_size_fail_closed(self):
        valid = {'type': 'event_callback', 'api_app_id': APP, 'team_id': TEAM,
                 'event_id': 'Ev_1', 'event': {'type': 'app_mention'}}
        raw = self.body(valid)
        bad_signature = self.client.post('/slack/events', content=raw, headers=self.headers(raw, secret='wrong-fixture-secret'))
        self.assertEqual(bad_signature.status_code, 401)
        for change in ({'api_app_id': 'A_OTHER'}, {'team_id': 'T_OTHER'}, {'type': 'other'}):
            changed = valid | change
            changed_raw = self.body(changed)
            response = self.client.post('/slack/events', content=changed_raw,
                                        headers=self.headers(changed_raw))
            self.assertEqual(response.status_code, 403)
        oversized = 'x' * (MAX_EVENT_BYTES + 1)
        response = self.client.post('/slack/events', content=oversized,
                                    headers=self.headers(oversized))
        self.assertEqual(response.status_code, 413)
        self.assertEqual(self.office.calls, [])


if __name__ == '__main__':
    unittest.main()
