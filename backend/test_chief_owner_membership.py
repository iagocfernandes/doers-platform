from unittest import TestCase
from unittest.mock import patch
from uuid import uuid4

from backend.chief_owner_membership import ChiefOwnerMembership


class ChiefOwnerMembershipTests(TestCase):
    def setUp(self):
        self.config = {
            'organization_id': str(uuid4()),
            'agent_id': str(uuid4()),
            'actor_id': str(uuid4()),
            'supabase_url': 'https://abcdefghijklmnopqrst.supabase.co',
            'publishable_key': 'sb_publishable_fixture',
            'probe_token': 'ab' * 32,
        }
        self.probe = ChiefOwnerMembership(self.config)

    def test_requires_the_provisioned_scope_before_contacting_supabase(self):
        with patch('backend.chief_owner_membership.http.client.HTTPSConnection') as connect:
            self.assertFalse(self.probe(*self.probe.scope[:2], str(uuid4())))
            connect.assert_not_called()

    def test_rechecks_membership_without_reusing_an_earlier_confirmation(self):
        with patch('backend.chief_owner_membership.http.client.HTTPSConnection') as connect:
            connection = connect.return_value
            response = connection.getresponse.return_value
            response.status = 200
            response.read.side_effect = [b'true', b'false', b'true x']
            self.assertTrue(self.probe(*self.probe.scope))
            self.assertFalse(self.probe(*self.probe.scope))
            self.assertFalse(self.probe(*self.probe.scope))
            response.status = 302
            self.assertFalse(self.probe(*self.probe.scope))
            connection.request.side_effect = TimeoutError
            self.assertFalse(self.probe(*self.probe.scope))
            self.assertEqual(connection.close.call_count, 5)
