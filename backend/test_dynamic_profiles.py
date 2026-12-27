"""Newly created profiles are usable immediately, without reusing old identities."""
import unittest
from unittest.mock import patch
from uuid import uuid4
from backend.office_actions import OfficeActions, NativeOfficeAPI
from backend.operations import BrokerError
from backend.test_platform import ORG_A, AGENT_A, USER_A


class RuntimeCatalog:
    def __init__(self):
        self.ids = ['default']
        self.calls = []

    def request(self, operation, org, agent):
        self.calls.append((operation, org, agent))
        return {'profiles': list(self.ids), 'api_keys': {p: 'PRIVATE_NEW_KEY_' + p for p in self.ids if p != 'default'}}


class DynamicProfilesTests(unittest.TestCase):
    def setUp(self):
        config = {'bindings': [{'organization_id': ORG_A, 'agent_id': AGENT_A, 'profiles': ['default']}],
                  'api_keys': {'default': 'PRIVATE_ORIGINAL_KEY'}}
        self.office = OfficeActions(config, ':memory:')
        self.catalog = RuntimeCatalog()
        self.office.profile_controls = self.catalog

    def tearDown(self):
        self.office.db.close()

    def test_new_profile_is_immediately_available_for_work_and_chat(self):
        first = {'title': 'Original work', 'idempotency_key': str(uuid4())}
        self.office.request('office_work_create', ORG_A, AGENT_A, USER_A, body=first)
        self.catalog.ids.append('agent-new')
        work = self.office.request('office_work_create', ORG_A, AGENT_A, USER_A,
                                  body={'title': 'New work', 'assignee_profile_id': 'agent-new', 'idempotency_key': str(uuid4())})
        self.assertEqual(work['item']['assignee_profile_id'], 'agent-new')
        chat = self.office.request('office_create', ORG_A, AGENT_A, USER_A,
                                   body={'kind': 'chat', 'profile_ids': ['agent-new'], 'message': 'Hello', 'idempotency_key': str(uuid4())})
        self.assertEqual(chat['conversations'][0]['profile_ids'], ['agent-new'])
        self.assertNotIn('PRIVATE_', str(chat))
        self.assertEqual(self.office.native.keys['default'], 'PRIVATE_ORIGINAL_KEY')
        self.assertEqual(self.catalog.calls[-1], ('profiles_runtime', ORG_A, AGENT_A))

    def test_failed_refresh_keeps_existing_keys_and_cannot_authorize_unknown_profile(self):
        class Unavailable:
            def request(self, *args):
                raise BrokerError('broker_unavailable', 503)
        self.office.profile_controls = Unavailable()
        self.office.request('office_create', ORG_A, AGENT_A, USER_A,
                            body={'kind': 'chat', 'profile_ids': ['default'], 'message': 'Existing', 'idempotency_key': str(uuid4())})
        with self.assertRaises(BrokerError):
            self.office.request('office_create', ORG_A, AGENT_A, USER_A,
                                body={'kind': 'chat', 'profile_ids': ['forged'], 'message': 'No', 'idempotency_key': str(uuid4())})

    def test_only_the_first_request_waits_for_a_slow_control_service(self):
        clock, catalog = [100.0], self.catalog

        class Slow:
            calls = 0

            def request(self, *_args):
                self.calls += 1
                clock[0] += 3
                raise BrokerError('broker_unavailable', 503)
        slow = self.office.profile_controls = Slow()
        with patch('backend.office_actions.time.monotonic', lambda: clock[0]):
            for _ in range(5):
                self.office._refresh_profiles((ORG_A, AGENT_A))
            self.assertEqual((slow.calls, clock[0]), (1, 103.0))
            self.office.profile_controls = catalog
            catalog.ids.append('agent-new')
            clock[0] += 16
            self.office._refresh_profiles((ORG_A, AGENT_A))
        self.assertIn('agent-new', self.office.bindings[ORG_A, AGENT_A])


if __name__ == '__main__':
    unittest.main()
