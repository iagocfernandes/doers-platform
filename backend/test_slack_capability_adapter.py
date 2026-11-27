"""Slack capability contract and the native executor account boundary."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from backend import integration_capabilities as access
from backend.slack_capability_adapter import SlackCapabilityAdapter
from backend.tenant_integrations import ComposioConnectStore


ORG = '11111111-1111-1111-1111-111111111111'
AGENT = '22222222-2222-2222-2222-222222222222'
ACTOR = '33333333-3333-3333-3333-333333333333'
OTHER_ACTOR = '44444444-4444-4444-4444-444444444444'
PROFILE = 'sales'
TEAM = 'T_FIXTURE'
ACCOUNT_REF = 'a' * 64


class FixtureClient:
    def __init__(self):
        self.allowed = True
        self.account_ref = ACCOUNT_REF
        self.calls = []

    def request(self, operation, organization_id, agent_id, **kwargs):
        self.calls.append((operation, organization_id, agent_id, kwargs))
        names = [access.SLACK_RECEIVE_AND_REPLY] if self.allowed else []
        return access.capability(
            (organization_id, agent_id, kwargs['profile_id']), 'slack',
            kwargs['context'], 'connected', account_ref=self.account_ref,
            names=names, reason=None if names else 'integration_action_unsupported')


def executor(**changes):
    value = dict(organization_id=ORG, agent_id=AGENT, actor_id=ACTOR,
                 profile_id=PROFILE, team_id=TEAM,
                 account_ref=ACCOUNT_REF, enabled=True)
    value.update(changes)
    return value


def authorize(adapter, **changes):
    value = dict(organization_id=ORG, agent_id=AGENT, actor_id=ACTOR,
                 profile_id=PROFILE, team_id=TEAM, channel_id='C_ALLOWED',
                 slack_user_id='U_ALLOWED', operation='receive_and_reply')
    value.update(changes)
    return adapter.authorize_slack_team_channel(**value)


class SlackCapabilityAdapterTests(unittest.TestCase):
    def setUp(self):
        self.client = FixtureClient()
        self.actor_allowed = True
        self.actor_checks = []

        def authorize_actor(**identity):
            self.actor_checks.append(identity)
            return self.actor_allowed

        self.authorize_actor = authorize_actor
        self.adapter = SlackCapabilityAdapter(lambda org, agent: self.client, self.authorize_actor,
                                              [executor()])

    def test_exact_enabled_executor_and_current_account_are_required(self):
        self.assertTrue(authorize(self.adapter))
        self.assertEqual(self.actor_checks[0], {
            'organization_id': ORG, 'agent_id': AGENT, 'actor_id': ACTOR,
            'profile_id': PROFILE, 'team_id': TEAM, 'channel_id': 'C_ALLOWED',
            'slack_user_id': 'U_ALLOWED', 'account_ref': ACCOUNT_REF,
        })
        self.assertEqual(self.client.calls[0][3], {
            'profile_id': PROFILE, 'actor_id': ACTOR,
            'context': access.SLACK_CONTEXT, 'integration_id': 'slack',
        })
        for changes in ({'actor_id': OTHER_ACTOR}, {'team_id': 'T_OTHER'},
                        {'profile_id': 'default'}, {'operation': 'send'}):
            with self.subTest(changes=changes):
                self.assertFalse(authorize(self.adapter, **changes))

    def test_revocation_and_account_replacement_are_rechecked(self):
        self.assertTrue(authorize(self.adapter))
        self.actor_allowed = False
        self.assertFalse(authorize(self.adapter))
        self.actor_allowed = True
        self.client.allowed = False
        self.assertFalse(authorize(self.adapter))
        self.client.allowed = True
        self.client.account_ref = 'b' * 64
        self.assertFalse(authorize(self.adapter))

    def test_disabled_executor_never_queries_the_account(self):
        adapter = SlackCapabilityAdapter(lambda org, agent: self.client, self.authorize_actor,
                                         [executor(enabled=False)])
        self.assertFalse(authorize(adapter))
        self.assertEqual(self.client.calls, [])
        self.assertEqual(self.actor_checks, [])

    def test_invalid_or_unavailable_contract_fails_closed(self):
        self.client.request = lambda *args, **kwargs: {'actions': [access.SLACK_RECEIVE_AND_REPLY]}
        self.assertFalse(authorize(self.adapter))
        adapter = SlackCapabilityAdapter(lambda org, agent: None, self.authorize_actor, [executor()])
        self.assertFalse(authorize(adapter))


class SlackCapabilityContractTests(unittest.TestCase):
    def _store(self, enabled, expected_ref):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        return ComposioConnectStore(
            Path(temporary.name) / 'composio.sqlite', (ORG, AGENT, PROFILE),
            auth_configs={'slack': 'ac_slack_fixture'},
            slack_executor={'enabled': enabled, 'account_ref': expected_ref})

    def test_channel_action_exists_only_for_enabled_matching_account(self):
        account_id = 'ca_slack_fixture'
        scope_key = hashlib.sha256(json.dumps((ORG, AGENT, PROFILE)).encode()).hexdigest()
        actual_ref = hashlib.sha256(f'{scope_key}:slack:{account_id}'.encode()).hexdigest()
        for enabled, expected_ref, allowed in (
                (False, actual_ref, False), (True, 'b' * 64, False),
                (True, actual_ref, True)):
            with self.subTest(enabled=enabled, matching=expected_ref == actual_ref):
                store = self._store(enabled, expected_ref)
                self.addCleanup(store.close)
                names = store._account_action_names('slack', {'id': account_id})
                self.assertEqual(access.SLACK_RECEIVE_AND_REPLY in names, allowed)
        summary = access.action_summary(access.SLACK_RECEIVE_AND_REPLY)
        self.assertEqual(summary['impact'], 'high_impact')
        self.assertFalse(summary['requires_confirmation'])

    def test_capability_projects_only_the_current_consent_actor(self):
        account_id = 'ca_slack_fixture'
        scope_key = hashlib.sha256(json.dumps((ORG, AGENT, PROFILE)).encode()).hexdigest()
        actual_ref = hashlib.sha256(f'{scope_key}:slack:{account_id}'.encode()).hexdigest()
        store = self._store(True, actual_ref)
        self.addCleanup(store.close)
        store.db.execute('INSERT INTO composio_connections VALUES(?,?,?,?,?,?)',
                         (store.scope_key, 'slack', account_id, 'ac_slack_fixture', None, None))
        store.db.execute('INSERT INTO composio_consent_actors VALUES(?,?,?,?)',
                         (store.scope_key, 'slack', account_id, ACTOR))
        names = store._account_action_names('slack', {'id': account_id})
        status = {'state': 'connected', 'account_action_names': names}
        proof = store._capability('slack', ACTOR, access.SLACK_CONTEXT, status)
        self.assertEqual(proof['account']['ref'], actual_ref)
        self.assertEqual([action['id'] for action in proof['actions']],
                         [access.SLACK_RECEIVE_AND_REPLY])
        denied = store._capability('slack', OTHER_ACTOR, access.SLACK_CONTEXT, status)
        self.assertEqual(denied['actions'], [])
        self.assertEqual(denied['reason_code'], 'integration_access_denied')


if __name__ == '__main__':
    unittest.main()
