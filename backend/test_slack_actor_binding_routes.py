"""Offline HTTP proof for personal Slack identity binding routes."""
from pathlib import Path
import json
import os
import tempfile
import unittest
from urllib.parse import parse_qs, urlencode, urlsplit

from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.operations import BrokerError
from backend.platform import Settings, bearer_token
from backend.slack_actor_binding import SLACK_ISSUER, SlackActorBindingStore
from backend.slack_actor_binding_routes import (
    SlackActorBindingFactory, SlackActorBindingRequestContext, _RequestMembership,
)

ORG = '11111111-1111-1111-1111-111111111111'
AGENT = '22222222-2222-2222-2222-222222222222'
ACTOR = '33333333-3333-3333-3333-333333333333'
OTHER = '44444444-4444-4444-4444-444444444444'
PROFILE, TEAM, AUDIENCE = 'sales', 'T_FIXTURE', '1234567890.1234567890'
ORIGIN = 'http://127.0.0.1:4187'


class Gateway:
    def __init__(self):
        self.tokens = {'token-a': ACTOR, 'token-other': OTHER}
        self.active = {ACTOR: True, OTHER: True}
        self.agent_status = 'active'

    def verify(self, authorization):
        token = bearer_token(authorization)
        actor = self.tokens.get(token)
        if actor is None:
            raise HTTPException(401, detail={'code': 'session_invalid'})
        return {'id': actor, 'email': None}, token

    def memberships(self, user, token, organization_id=None):
        if self.tokens.get(token) != user['id'] or not self.active.get(user['id']):
            return []
        return [{'organization_id': ORG, 'role': 'viewer'}] if organization_id in (None, ORG) else []

    def agents(self, user, token, organization_id, agent_id=None):
        if not self.memberships(user, token, organization_id):
            raise HTTPException(404, detail={'code': 'not_found'})
        return [] if agent_id not in (None, AGENT) else [
            {'id': AGENT, 'organization_id': ORG, 'status': self.agent_status}]


class Membership:
    def __init__(self, gateway, user, token):
        self.gateway, self.user, self.token = gateway, user, token

    def current_actor(self, **scope):
        try:
            rows = self.gateway.agents(self.user, self.token,
                                       scope['organization_id'], scope['agent_id'])
            active = (scope['actor_id'] == self.user['id'] and scope['profile_id'] == PROFILE
                      and len(rows) == 1 and rows[0]['status'] == 'active')
        except Exception:
            active = False
        return {**scope, 'active': active}


class Teams:
    def current_team(self, **scope):
        return {**scope, 'active': scope['team_id'] == TEAM}


class Proof:
    def __init__(self):
        self.challenges, self.calls, self.after_verify = {}, [], None

    def authorization_url(self, *, state, nonce):
        self.challenges[state] = nonce
        return 'https://slack.com/openid/connect/authorize?' + urlencode({
            'client_id': AUDIENCE, 'redirect_uri': 'https://doers.test/integrations/oauth/callback',
            'state': state, 'nonce': nonce})

    def verify(self, response, **expected):
        self.calls.append((dict(response), dict(expected)))
        state = response['code'].removeprefix('code.')
        if self.after_verify:
            self.after_verify()
        return {'verified': True, 'signature_valid': True, 'issuer': SLACK_ISSUER,
                'audience': AUDIENCE, 'nonce': self.challenges[state],
                'expires_at': 2_000_000_000, 'team_id': TEAM,
                'subject': 'U_PERSON', 'user_id': 'U_PERSON'}


class Factory:
    def __init__(self, root, gateway):
        self.database, self.gateway, self.proof = root / 'bindings.sqlite', gateway, Proof()

    def request_context(self, *, user, token, organization_id, agent_id, profile_id):
        if (organization_id, agent_id, profile_id) != (ORG, AGENT, PROFILE):
            raise BrokerError('not_found', 404)
        store = SlackActorBindingStore(
            self.database, Membership(self.gateway, user, token), Teams(), self.proof,
            AUDIENCE, clock=lambda: 1_900_000_000)
        return SlackActorBindingRequestContext(store, self.proof, ORG, AGENT, PROFILE, TEAM)

    def current(self, actor=ACTOR):
        token = 'token-a' if actor == ACTOR else 'token-other'
        store = SlackActorBindingStore(
            self.database, Membership(self.gateway, {'id': actor}, token), Teams(),
            self.proof, AUDIENCE, clock=lambda: 1_900_000_000)
        try:
            return store.current_actor(organization_id=ORG, agent_id=AGENT, actor_id=actor,
                                       profile_id=PROFILE, team_id=TEAM, slack_user_id='U_PERSON')
        finally:
            store.close()


class SlackActorBindingRouteTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(dir=Path('/tmp').resolve())
        self.addCleanup(temporary.cleanup)
        self.gateway, root = Gateway(), Path(temporary.name)
        self.factory = Factory(root, self.gateway)
        settings = Settings(mode='supabase', supabase_url='https://test.supabase.co',
                            supabase_key='sb_publishable_testing_only_not_real')
        self.client = TestClient(create_app(settings=settings, gateway=self.gateway,
                                            slack_actor_binding_factory=self.factory), base_url=ORIGIN)
        self.addCleanup(self.client.close)
        self.path = f'/api/agents/{AGENT}/integrations/slack/actor-binding'
        self.params = {'organization_id': ORG, 'profile_id': PROFILE}

    def headers(self, token='token-a', origin=ORIGIN):
        return {'X-Doers-Client': 'panel', 'Authorization': 'Bearer ' + token, 'Origin': origin}

    def begin(self, token='token-a'):
        response = self.client.post(self.path + '/begin', params=self.params,
                                    headers=self.headers(token), json={'consent': True})
        self.assertEqual(response.status_code, 200, response.text)
        state = parse_qs(urlsplit(response.json()['authorization_url']).query)['state'][0]
        return response, state

    def complete(self, state, token='token-a'):
        return self.client.post(self.path + '/complete', params=self.params,
            headers=self.headers(token), json={'consent': True, 'code': 'code.' + state, 'state': state})

    def test_viewer_binds_with_fixed_url_and_minimal_response(self):
        initial = self.client.get(self.path + '/status', params=self.params,
                                  headers=self.headers())
        self.assertEqual(initial.json(), {'bound': False, 'pending': False})
        begin, state = self.begin()
        pending = self.client.get(self.path + '/status', params=self.params,
                                  headers=self.headers())
        self.assertEqual(pending.json(), {'bound': False, 'pending': True})
        self.assertEqual(set(begin.json()), {'authorization_url', 'expires_at'})
        url = urlsplit(begin.json()['authorization_url'])
        self.assertEqual((url.scheme, url.netloc, url.path),
                         ('https', 'slack.com', '/openid/connect/authorize'))
        self.assertEqual(self.complete(state).json(), {'bound': True})
        bound = self.client.get(self.path + '/status', params=self.params,
                                headers=self.headers())
        self.assertEqual(bound.json(), {'bound': True, 'pending': False})
        self.assertIsNotNone(self.factory.current())
        self.assertEqual(self.factory.proof.calls[-1][1], {'issuer': SLACK_ISSUER, 'audience': AUDIENCE})

    def test_callback_pins_session_and_rechecks_membership_after_proof(self):
        _begin, state = self.begin()
        self.assertEqual(self.complete(state, 'token-other').status_code, 409)
        self.assertEqual(self.factory.proof.calls, [])
        self.assertEqual(self.complete(state).json(), {'bound': True})
        _begin, second = self.begin()
        self.factory.proof.after_verify = lambda: self.gateway.active.__setitem__(ACTOR, False)
        self.assertEqual(self.complete(second).status_code, 409)
        self.gateway.active[ACTOR] = True
        self.assertIsNotNone(self.factory.current())

    def test_same_origin_auth_scope_and_fields_fail_closed(self):
        cases = [
            (self.headers(origin='https://evil.test'), self.params, {'consent': True}, 403),
            ({'X-Doers-Client': 'panel', 'Origin': ORIGIN}, self.params, {'consent': True}, 401),
            ({k: v for k, v in self.headers().items() if k != 'Origin'}, self.params, {'consent': True}, 400),
            (self.headers(), self.params, {'consent': True, 'actor_id': ACTOR}, 400),
            (self.headers(), self.params | {'team_id': TEAM}, {'consent': True}, 400),
        ]
        for headers, params, body, expected in cases:
            response = self.client.post(self.path + '/begin', params=params, headers=headers, json=body)
            self.assertEqual(response.status_code, expected, response.text)
        response = self.client.post(self.path + '/begin', params=self.params | {'profile_id': 'default'},
                                    headers=self.headers(), json={'consent': True})
        self.assertEqual(response.status_code, 404)

    def test_archived_agent_is_denied_at_start_and_after_oidc_proof(self):
        self.gateway.agent_status = 'archived'
        denied = self.client.post(self.path + '/begin', params=self.params,
                                  headers=self.headers(), json={'consent': True})
        self.assertEqual(denied.status_code, 409)
        self.gateway.agent_status = 'active'
        _begin, state = self.begin()
        self.factory.proof.after_verify = lambda: setattr(
            self.gateway, 'agent_status', 'archived')
        self.assertEqual(self.complete(state).status_code, 409)
        self.gateway.agent_status = 'active'
        self.assertIsNone(self.factory.current())

    def test_revocation_consumes_binding_and_pending_callback(self):
        _begin, state = self.begin()
        self.assertEqual(self.complete(state).json(), {'bound': True})
        _pending, pending = self.begin()
        revoked = self.client.post(self.path + '/revoke', params=self.params,
                                   headers=self.headers(), json={})
        self.assertEqual(revoked.json(), {'revoked': True})
        self.assertIsNone(self.factory.current())
        self.assertEqual(self.complete(pending).status_code, 409)

    def test_request_and_pending_limits(self):
        huge = self.client.post(self.path + '/complete', params=self.params, headers=self.headers(),
            json={'consent': True, 'code': 'x' * 17000, 'state': 's' * 32})
        self.assertEqual(huge.status_code, 413)
        for _index in range(8):
            self.begin()
        ninth = self.client.post(self.path + '/begin', params=self.params,
                                 headers=self.headers(), json={'consent': True})
        self.assertEqual(ninth.status_code, 429)


class SlackActorBindingConfigTests(unittest.TestCase):
    def test_private_files_and_fixed_same_origin_callback(self):
        with tempfile.TemporaryDirectory(dir=Path('/tmp').resolve()) as temporary:
            root = Path(temporary)
            secret = root / 'secret'
            secret.write_text('private-client-secret-fixture')
            secret.chmod(0o600)
            config = root / 'config.json'
            payload = {
                'database': str(root / 'bindings.sqlite'), 'client_id': AUDIENCE,
                'client_secret_file': str(secret), 'panel_origin': 'https://doers.test',
                'redirect_uri': 'https://doers.test/integrations/oauth/callback',
                'scopes': [{'organization_id': ORG, 'agent_id': AGENT,
                            'profile_id': PROFILE, 'team_id': TEAM}],
            }
            config.write_text(json.dumps(payload))
            config.chmod(0o600)
            factory = SlackActorBindingFactory.from_file(
                str(config), gateway=Gateway(),
                profiles=lambda *_: {'profiles': [{'id': PROFILE, 'available': True}]})
            factory.close()

            payload['redirect_uri'] = 'https://other.test/integrations/oauth/callback'
            config.write_text(json.dumps(payload))
            with self.assertRaises(ValueError):
                SlackActorBindingFactory.from_file(str(config), gateway=Gateway(), profiles=lambda *_: {})
            payload['redirect_uri'] = 'https://doers.test/integrations/oauth/callback'
            config.write_text(json.dumps(payload))
            config.chmod(0o644)
            with self.assertRaises(ValueError):
                SlackActorBindingFactory.from_file(str(config), gateway=Gateway(), profiles=lambda *_: {})
            config.chmod(0o600)
            linked = root / 'linked-config.json'
            os.symlink(config, linked)
            with self.assertRaises(ValueError):
                SlackActorBindingFactory.from_file(str(linked), gateway=Gateway(), profiles=lambda *_: {})

    def test_membership_requires_active_agent_and_available_registered_profile(self):
        gateway = Gateway()
        profiles = lambda *_: {'profiles': [{'id': PROFILE, 'available': True,
                                              'visible': False}]}
        membership = _RequestMembership(gateway, profiles, {'id': ACTOR}, 'token-a')
        scope = {'organization_id': ORG, 'agent_id': AGENT,
                 'actor_id': ACTOR, 'profile_id': PROFILE}
        self.assertTrue(membership.current_actor(**scope)['active'])
        gateway.agent_status = 'archived'
        self.assertFalse(membership.current_actor(**scope)['active'])
        gateway.agent_status = 'active'
        unavailable = _RequestMembership(
            gateway, lambda *_: {'profiles': [{'id': PROFILE, 'available': False}]},
            {'id': ACTOR}, 'token-a')
        self.assertFalse(unavailable.current_actor(**scope)['active'])


if __name__ == '__main__':
    unittest.main()
