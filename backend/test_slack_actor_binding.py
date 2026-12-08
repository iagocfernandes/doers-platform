"""Offline security proof for explicit Doers actor ↔ Slack OIDC bindings."""
import os
from pathlib import Path
import tempfile
import unittest

from backend.operations import BrokerError
from backend.slack_actor_binding import (
    MAX_PENDING_BINDINGS, SLACK_ISSUER, SlackActorBindingStore,
)


ORG = '11111111-1111-1111-1111-111111111111'
AGENT = '22222222-2222-2222-2222-222222222222'
ACTOR = '33333333-3333-3333-3333-333333333333'
OTHER_ACTOR = '44444444-4444-4444-4444-444444444444'
PROFILE = 'sales'
TEAM = 'T_FIXTURE'
USER = 'U_PERSON'
AUDIENCE = 'slack-client-fixture'


class MembershipFixture:
    def __init__(self):
        self.active = {ACTOR: True, OTHER_ACTOR: True}
        self.calls = []

    def current_actor(self, **scope):
        self.calls.append(scope)
        return {
            'organization_id': scope['organization_id'],
            'agent_id': scope['agent_id'],
            'actor_id': scope['actor_id'],
            'profile_id': scope['profile_id'],
            'active': self.active.get(scope['actor_id']) is True,
        }


class OidcProofFixture:
    def __init__(self):
        self.claims = None
        self.calls = []
        self.after_verify = None

    def verify(self, response, **expected):
        self.calls.append((response, expected))
        if self.claims is None:
            raise RuntimeError('No fixture proof')
        if self.after_verify is not None:
            self.after_verify()
        return dict(self.claims)


class TeamFixture:
    def __init__(self):
        self.inactive = set()
        self.calls = []

    def current_team(self, **scope):
        self.calls.append(scope)
        return {
            'organization_id': scope['organization_id'],
            'agent_id': scope['agent_id'],
            'profile_id': scope['profile_id'],
            'team_id': scope['team_id'],
            'active': scope['team_id'] not in self.inactive,
        }


class SlackActorBindingStoreTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=Path('/tmp').resolve())
        self.addCleanup(temporary.cleanup)
        self.database = Path(temporary.name) / 'slack-bindings.sqlite'
        self.now = 1_800_000_000
        self.membership = MembershipFixture()
        self.teams = TeamFixture()
        self.proof = OidcProofFixture()
        self.store = self.open_store()
        self.addCleanup(lambda: self.store.close() if self.store is not None else None)

    def open_store(self):
        return SlackActorBindingStore(
            self.database, self.membership, self.teams, self.proof, AUDIENCE,
            clock=lambda: self.now)

    def scope(self, actor=ACTOR, team=TEAM):
        return dict(organization_id=ORG, agent_id=AGENT, actor_id=actor,
                    profile_id=PROFILE, team_id=team)

    def begin(self, actor=ACTOR, team=TEAM, **changes):
        values = dict(**self.scope(actor, team), authenticated_actor_id=actor,
                      consent=True)
        values.update(changes)
        return self.store.begin_binding(**values)

    def set_proof(self, challenge, *, team=TEAM, user=USER, **changes):
        proof = {
            'verified': True,
            'signature_valid': True,
            'issuer': SLACK_ISSUER,
            'audience': AUDIENCE,
            'nonce': challenge['nonce'],
            'expires_at': self.now + 300,
            'team_id': team,
            'subject': user,
            'user_id': user,
        }
        proof.update(changes)
        self.proof.claims = proof

    def complete(self, challenge, actor=ACTOR, team=TEAM, response=None, **changes):
        values = dict(**self.scope(actor, team), authenticated_actor_id=actor,
                      consent=True, state=challenge['state'],
                      authorization_response=response or {
                          'code': 'private-code-fixture',
                          'id_token': 'private-token-fixture',
                      })
        values.update(changes)
        return self.store.complete_binding(**values)

    def current(self, actor=ACTOR, team=TEAM, user=USER):
        return self.store.current_actor(**self.scope(actor, team),
                                        slack_user_id=user)

    def bind(self, actor=ACTOR, team=TEAM, user=USER):
        challenge = self.begin(actor, team)
        self.set_proof(challenge, team=team, user=user)
        return self.complete(challenge, actor, team)

    def assert_code(self, code, callable_, *args, **kwargs):
        with self.assertRaises(BrokerError) as raised:
            callable_(*args, **kwargs)
        self.assertEqual(raised.exception.code, code)

    def test_verified_binding_persists_only_ids_and_rechecks_membership(self):
        challenge = self.begin()
        self.set_proof(challenge)
        self.assertEqual(self.complete(challenge), {
            'bound': True, 'team_id': TEAM, 'slack_user_id': USER,
        })
        self.assertEqual(self.proof.calls, [({
            'code': 'private-code-fixture', 'id_token': 'private-token-fixture',
        }, {'issuer': SLACK_ISSUER, 'audience': AUDIENCE})])
        self.assertEqual(self.current(), {
            'organization_id': ORG, 'agent_id': AGENT, 'actor_id': ACTOR,
            'profile_id': PROFILE, 'team_id': TEAM,
            'slack_user_id': USER, 'active': True,
        })
        self.assertEqual(os.stat(self.database).st_mode & 0o777, 0o600)
        persisted = ' '.join(str(tuple(row)) for table in (
            'slack_actor_binding_challenges', 'slack_actor_bindings')
            for row in self.store.db.execute(f'SELECT * FROM {table}'))
        self.assertNotIn('private-code-fixture', persisted)
        self.assertNotIn('private-token-fixture', persisted)
        self.assertNotIn(challenge['state'], persisted)
        self.assertNotIn(challenge['nonce'], persisted)

    def test_state_is_pinned_to_self_and_team_without_consuming_on_scope_swap(self):
        challenge = self.begin()
        self.set_proof(challenge)
        self.assert_code('not_found', self.complete, challenge,
                         authenticated_actor_id=OTHER_ACTOR)
        self.assert_code('integration_authorization_required', self.complete,
                         challenge, team='T_OTHER')
        self.assertEqual(self.proof.calls, [])
        self.assertTrue(self.complete(challenge)['bound'])

    def test_state_is_one_time_even_when_nonce_or_team_proof_is_invalid(self):
        for changes in ({'nonce': 'wrong-nonce'}, {'team_id': 'T_OTHER'}):
            with self.subTest(changes=changes):
                challenge = self.begin()
                self.set_proof(challenge, **changes)
                self.assert_code('integration_authorization_required',
                                 self.complete, challenge)
                self.set_proof(challenge)
                self.assert_code('integration_authorization_required',
                                 self.complete, challenge)

    def test_expiry_replay_and_unverified_claims_fail_closed(self):
        challenge = self.begin()
        self.now = challenge['expires_at']
        self.set_proof(challenge)
        self.assert_code('integration_authorization_required', self.complete,
                         challenge)
        challenge = self.begin()
        self.set_proof(challenge, signature_valid=False)
        self.assert_code('integration_authorization_required', self.complete,
                         challenge)
        self.assertIsNone(self.current())

    def test_challenge_expiring_during_proof_cannot_create_binding(self):
        challenge = self.begin()
        self.set_proof(challenge, expires_at=challenge['expires_at'] + 300)
        self.proof.after_verify = lambda: setattr(
            self, 'now', challenge['expires_at'])
        self.assert_code('integration_authorization_required', self.complete,
                         challenge)
        self.assertIsNone(self.current())

    def test_oidc_subject_must_equal_projected_slack_user_id(self):
        challenge = self.begin()
        self.set_proof(challenge, subject='U_DIFFERENT')
        self.assert_code('integration_authorization_required', self.complete,
                         challenge)
        self.assertIsNone(self.current())

    def test_revocation_restart_and_membership_are_rechecked(self):
        self.bind()
        self.membership.active[ACTOR] = False
        self.assertIsNone(self.current())
        self.membership.active[ACTOR] = True
        self.store.close()
        self.store = self.open_store()
        self.assertIsNotNone(self.current())
        self.assertEqual(self.store.revoke_binding(
            **self.scope(), authenticated_actor_id=ACTOR), {
                'revoked': True, 'team_id': TEAM,
            })
        self.assertIsNone(self.current())
        self.store.close()
        self.store = self.open_store()
        self.assertIsNone(self.current())

    def test_revocation_consumes_older_pending_callback(self):
        self.bind()
        pending = self.begin()
        self.set_proof(pending)
        self.store.revoke_binding(**self.scope(), authenticated_actor_id=ACTOR)
        self.assert_code('integration_authorization_required', self.complete,
                         pending)
        self.assertIsNone(self.current())

    def test_first_binding_pending_can_be_cancelled_before_callback(self):
        pending = self.begin()
        self.set_proof(pending)
        self.assertEqual(self.store.revoke_binding(
            **self.scope(), authenticated_actor_id=ACTOR), {
                'revoked': True, 'team_id': TEAM,
            })
        self.assert_code('integration_authorization_required', self.complete,
                         pending)
        self.assertIsNone(self.current())

    def test_first_binding_can_be_revoked_while_proof_is_in_flight(self):
        pending = self.begin()
        self.set_proof(pending)
        self.proof.after_verify = lambda: self.store.revoke_binding(
            **self.scope(), authenticated_actor_id=ACTOR)
        self.assert_code('integration_authorization_required', self.complete,
                         pending)
        self.assertIsNone(self.current())

    def test_revocation_during_proof_invalidates_consumed_callback_generation(self):
        self.bind()
        pending = self.begin()
        self.set_proof(pending)
        self.proof.after_verify = lambda: self.store.revoke_binding(
            **self.scope(), authenticated_actor_id=ACTOR)
        self.assert_code('integration_authorization_required', self.complete,
                         pending)
        self.assertIsNone(self.current())

    def test_membership_and_server_team_are_rechecked_after_oidc_proof(self):
        challenge = self.begin()
        self.set_proof(challenge)
        self.proof.after_verify = lambda: self.membership.active.__setitem__(
            ACTOR, False)
        self.assert_code('integration_authorization_required', self.complete,
                         challenge)
        self.assertIsNone(self.current())
        self.proof.after_verify = None
        self.membership.active[ACTOR] = True
        self.teams.inactive.add('T_NEVER_ALLOWED')
        self.assert_code('integration_authorization_required', self.begin,
                         team='T_NEVER_ALLOWED')
        second = self.begin(team='T_REVOKED')
        self.teams.inactive.add('T_REVOKED')
        self.set_proof(second, team='T_REVOKED')
        self.assert_code('integration_authorization_required', self.complete,
                         second, team='T_REVOKED')
        self.assertEqual(len(self.proof.calls), 1)

    def test_same_slack_subject_cannot_be_claimed_by_another_actor(self):
        self.bind()
        challenge = self.begin(OTHER_ACTOR)
        self.set_proof(challenge)
        self.assert_code('integration_authorization_required', self.complete,
                         challenge, OTHER_ACTOR)
        self.assertIsNone(self.current(OTHER_ACTOR))

    def test_explicit_consent_and_pending_limit_are_enforced(self):
        self.assert_code('invalid_change', self.begin, consent=False)
        for index in range(MAX_PENDING_BINDINGS):
            self.begin(team=f'T_{index}')
        self.assert_code('integration_authorization_required', self.begin,
                         team='T_LIMIT')

    def test_response_and_claim_shapes_are_bounded(self):
        challenge = self.begin()
        self.set_proof(challenge)
        self.assert_code('invalid_change', self.complete, challenge,
                         response='x' * (16 * 1024 + 1))
        # Shape validation happens only after a valid one-time state is consumed.
        self.assertTrue(self.complete(challenge)['bound'])
        second = self.begin(team='T_SECOND')
        self.set_proof(second, team='T_SECOND', display_name='not-accepted')
        self.assert_code('integration_authorization_required', self.complete,
                         second, team='T_SECOND')


if __name__ == '__main__':
    unittest.main()
