"""No external authentication or credential probes: deterministic private-provider transport."""
import json
from pathlib import Path
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.platform import failure, HermesBindings
from backend.provider_service import ProviderBroker, ProviderClient, ProviderError, validate_body, disabled
from backend import test_platform as platform_fixture
from backend.test_platform import ORG_A, AGENT_A, USER_A, ORG_B, AGENT_B, USER_B


class MemoryGateway:
    """Explicit broker-side verifier fixture; production has no identity fallback."""
    def __init__(self):
        self.revoked=False
        self.viewer=False
        self.role='owner'
    def verify(self, authorization):
        token=authorization.removeprefix('Bearer ')
        if token not in ('token-a','token-b','token-viewer'):
            raise failure(401,'session_invalid','PRIVATE_AUTH_ERROR')
        return {'id':USER_B if token=='token-b' else USER_A},token
    def agents(self,user,token,org,agent):
        expected=(ORG_B,AGENT_B) if token=='token-b' else (ORG_A,AGENT_A)
        return [] if self.revoked or (org,agent)!=expected else [{'id':agent,'organization_id':org}]
    def memberships(self,user,token,org):
        return [] if self.revoked else [{'organization_id':org,'role':'viewer' if self.viewer or token=='token-viewer' else self.role}]
    def require_operator(self,user,token,org):
        if self.revoked:
            raise failure(404,'not_found','PRIVATE_MEMBERSHIP_ERROR')
        if self.viewer or token=='token-viewer':
            raise failure(403,'operator_required','PRIVATE_ROLE_ERROR')
        return org


class Native:
    def __init__(self):
        self.ready = threading.Event()
        self.release = threading.Event()
        self.committed = []
        self.fail = False
        self.connection = {}

    def status(self, binding):
        return self.connection | {'api_key':'PRIVATE_STATUS', 'path':'/PRIVATE/HOME'}

    def _connect(self, binding, cancelled, activation_lock, progress=None, provider='openai-codex', model='gpt-5'):
        if progress:
            progress({'verification_uri':'https://auth.openai.com/codex/device','user_code':'ABCD-EFGH',
                      'device_secret':'PRIVATE_DEVICE_SECRET', 'expires_in':900})
        self.ready.set()
        self.release.wait(2)
        if self.fail:
            raise RuntimeError('PRIVATE_RAW_ERROR /PRIVATE/HOME sk-PRIVATE')
        with activation_lock:
            if cancelled():
                raise ProviderError('provider_cancelled')
            self.committed.append(provider)
            self.connection = {'provider':provider, 'method':'subscription' if progress else 'api_key',
                               'status':'authenticated' if progress else 'credential_validated', 'model':model}
        return self.connection

    def start_subscription(self, binding, cancelled, progress, activation_lock):
        return self._connect(binding, cancelled, activation_lock, progress)

    def connect_api(self, binding, provider, api_key, model, cancelled, activation_lock):
        return self._connect(binding, cancelled, activation_lock, provider=provider, model=model)


class ProviderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name)/'agent'
        self.home.mkdir(mode=0o700)
        self.native = Native()
        self.audit = Path(self.temp.name)/'audit.sqlite'
        self.entries = [{'organization_id':ORG_A,'agent_id':AGENT_A,'hermes_home':str(self.home),'allow_provider_changes':True,'provider_subscription_only':False}]
        self.gateway=MemoryGateway()
        self.broker = ProviderBroker(self.entries, self.audit, native=self.native, gateway=self.gateway)

    def tearDown(self):
        self.native.release.set()
        deadline = time.time()+2
        while any(a['status'] not in {'succeeded','cancelled','failed','expired'} for a in self.broker.attempts.values()) and time.time()<deadline:
            time.sleep(.01)
        self.broker.audit.close()
        self.temp.cleanup()

    def invoke(self, operation, **kwargs):
        return self.broker.request(operation, ORG_A, AGENT_A, USER_A, requester_token='token-a', **kwargs)

    def start(self, operation='subscription', body=None):
        return self.invoke(operation, body=body or {'idempotency_key':str(uuid4())})['attempt']

    def poll(self, aid, expected):
        deadline=time.time()+2
        while time.time()<deadline:
            value=self.invoke('attempt',attempt_id=aid)
            if value['attempt']['status']==expected:
                return value
            time.sleep(.01)
        self.fail('Attempt did not become '+expected)

    def configure(self, **policy):
        self.broker.audit.close()
        entry = dict(self.entries[0])
        del entry['provider_subscription_only']
        self.broker = ProviderBroker([entry | policy], self.audit, native=self.native, gateway=self.gateway)

    def test_demoted_before_activation(self):
        self.configure(provider_subscription_only=True)
        aid = self.start('v2_subscription')['id']
        self.assertTrue(self.native.ready.wait(1))
        self.assertIn('challenge', self.invoke('v2_attempt', attempt_id=aid)['attempt'])
        self.gateway.role = 'operator'
        self.assertNotIn('attempt', self.invoke('snapshot'))
        for op, args in [('v2_attempt', {}), ('v2_cancel', {'body': {}})]:
            with self.assertRaises(ProviderError) as caught:
                self.invoke(op, attempt_id=aid, **args)
            self.assertEqual(caught.exception.status, 403)
        self.native.release.set()
        attempt = self.broker.attempts[aid]
        deadline = time.monotonic() + 2
        while attempt['status'] not in ('succeeded', 'failed') and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertEqual(self.native.committed, [])
        self.assertEqual(attempt['status'], 'failed')
        self.assertNotIn('challenge', attempt)
        self.assertNotIn('requester_token', attempt)

    def test_explicit_policy_controls(self):
        self.native.release.set()
        for exclusive, role, prefix in [(True, 'owner', 'v2_'), (False, 'operator', '')]:
            with self.subTest(role=role):
                self.gateway.role = role
                self.configure(provider_subscription_only=exclusive)
                self.native.committed.clear()
                idem = dict(idempotency_key=str(uuid4()))
                aid = self.start(prefix + 'subscription', idem)['id']
                deadline = time.monotonic() + 2
                while time.monotonic() < deadline:
                    result = self.invoke(prefix + 'attempt', attempt_id=aid)
                    if result['attempt']['status'] == 'succeeded':
                        break
                    time.sleep(.01)
                self.assertEqual(result['attempt']['status'], 'succeeded')
                self.assertEqual(result['capabilities']['api_key'], not exclusive)
                self.assertEqual(self.start(prefix + 'subscription', idem)['id'], aid)
                self.assertEqual(self.native.committed, ['openai-codex'])
                self.assertEqual(set(self.broker.bindings[ORG_A, AGENT_A]), {'hermes_home'})

    def test_projection_and_protocol_mismatch(self):
        source = dict(organization_id=ORG_A, agent_id=AGENT_A, broker_socket='/private/control',
                      provider_mode='isolated', provider_socket='/private/provider')
        for policy in ({}, {'provider_subscription_only': 0}, {'provider_subscription_only': 'true'},
                       {'provider_subscription_only': True}, {'provider_subscription_only': False}):
            with self.subTest(policy=policy):
                bindings = HermesBindings(entries=[source | policy])
                self.assertTrue(bindings.valid)
                with self.assertRaises(ValueError):
                    bindings.provider_policy_projection(ORG_B, AGENT_A)
                value = policy.get('provider_subscription_only')
                if type(value) is bool:
                    projection = bindings.provider_policy_projection(ORG_A, AGENT_A)
                    self.assertEqual(projection, dict(organization_id=ORG_A, agent_id=AGENT_A, **policy))
                    self.configure(**projection)
                else:
                    with self.assertRaises(ValueError):
                        bindings.provider_policy_projection(ORG_A, AGENT_A)
                    self.configure(**policy)
                    self.assertFalse(any(self.invoke('snapshot')['capabilities'].values()))
                for prefix, required in [('', False), ('v2_', True)]:
                    if value is required:
                        continue
                    for op in ('subscription', 'model', 'attempt', 'cancel'):
                        with self.assertRaises(ProviderError) as caught:
                            self.invoke(prefix + op, body={'idempotency_key': str(uuid4())})
                        self.assertEqual(caught.exception.status, 503)
                if value is not False:
                    with self.assertRaises(ProviderError) as caught:
                        self.start('api_key', dict(idempotency_key=str(uuid4()), provider='openai',
                                                   model='after', api_key='sk-PRIVATE'))
                    self.assertEqual(caught.exception.status, 403 if value is True else 503)
                self.assertFalse(self.native.ready.is_set())

    def test_subscription_idempotency_and_no_secret_persistence(self):
        idem = str(uuid4())
        a=self.start(body={'idempotency_key':idem})
        self.assertTrue(self.native.ready.wait(1))
        waiting=self.invoke('attempt',attempt_id=a['id'])
        self.assertEqual(waiting['attempt']['status'],'awaiting_user')
        self.assertEqual(set(waiting['attempt']['challenge']),{'verification_uri','user_code'})
        self.assertNotIn('PRIVATE',json.dumps(waiting))
        self.assertEqual(self.start(body={'idempotency_key':idem})['id'],a['id'])
        with self.assertRaises(ProviderError) as caught:
            self.start()
        self.assertEqual(caught.exception.code,'provider_busy')
        self.native.release.set()
        result=self.poll(a['id'],'succeeded')
        self.assertEqual(result['connection']['status'],'authenticated')
        self.assertFalse(result['connection']['inference_verified'])
        self.assertEqual(self.native.committed,['openai-codex'])
        for path in Path(self.temp.name).glob('audit*'):
            self.assertNotIn(b'PRIVATE',path.read_bytes())

    def test_cancel_wins_against_late_native_result(self):
        a=self.start()
        self.assertTrue(self.native.ready.wait(1))
        result=self.invoke('cancel',attempt_id=a['id'],body={})
        self.assertEqual(result['attempt']['status'],'cancelled')
        self.native.release.set()
        time.sleep(.05)
        self.assertEqual(self.native.committed,[])
        self.assertEqual(self.invoke('attempt',attempt_id=a['id'])['attempt']['status'],'cancelled')

    def test_commit_wins_before_later_cancel(self):
        self.native.release.set()
        a=self.start()
        self.poll(a['id'],'succeeded')
        result=self.invoke('cancel',attempt_id=a['id'],body={})
        self.assertEqual(result['attempt']['status'],'succeeded')
        self.assertEqual(self.native.committed,['openai-codex'])

    def test_attempts_are_bound_to_actor_tenant_and_agent(self):
        a=self.start()
        for org,agent,actor in [(ORG_A,AGENT_A,USER_B),(ORG_A,AGENT_B,USER_A),(ORG_B,AGENT_A,USER_A)]:
            with self.assertRaises(ProviderError) as caught:
                self.broker.request('attempt',org,agent,actor,requester_token='token-a',attempt_id=a['id'])
            self.assertIn(caught.exception.code,('not_found','provider_not_configured'))
        self.assertEqual(self.broker.request('snapshot',ORG_A,AGENT_A,USER_A,requester_token='token-viewer').get('attempt'),None)
        self.assertEqual(self.broker.request('snapshot',ORG_B,AGENT_B,USER_B,requester_token='token-b'),disabled())

    def test_timeout_and_failure_never_expose_native_error(self):
        now=[100.]
        self.broker.now=lambda:now[0]
        a=self.start()
        self.assertTrue(self.native.ready.wait(1))
        now[0]=1000.
        result=self.invoke('attempt',attempt_id=a['id'])
        self.assertEqual(result['attempt']['status'],'expired')
        self.native.release.set()
        time.sleep(.05)
        self.assertEqual(self.native.committed,[])
        self.native.fail=True
        b=self.start()
        result=self.poll(b['id'],'failed')
        self.assertNotIn('PRIVATE',json.dumps(result))

    def test_api_connect_validation_and_idempotency_secret_digest(self):
        self.native.release.set()
        body={'provider':'openrouter','api_key':'sk-PRIVATE_API_KEY','model':'openai/gpt-4.1','idempotency_key':str(uuid4())}
        a=self.start('api_key',body)
        result=self.poll(a['id'],'succeeded')
        self.assertEqual(result['connection']['status'],'credential_validated')
        self.assertEqual(self.start('api_key',body)['id'],a['id'])
        with self.assertRaises(ProviderError) as caught:
            self.start('api_key',body | {'api_key':'sk-OTHER_PRIVATE_API_KEY'})
        self.assertEqual(caught.exception.code,'idempotency_conflict')
        self.assertNotIn('PRIVATE',json.dumps(result))
        for path in Path(self.temp.name).glob('audit*'):
            self.assertNotIn(b'PRIVATE',path.read_bytes())
        for change in [{'provider':'evil'},{'api_key':'a\nbbbbbbbbbbbbb'},{'model':'https://evil.test model'},{'extra':True},{'idempotency_key':'bad'}]:
            with self.assertRaises(ProviderError):
                validate_body('api_key',body | change)

    def test_restart_replays_interrupted_attempt_without_reconnecting(self):
        idem=str(uuid4())
        a=self.start(body={'idempotency_key':idem})
        # A stopped process cannot race a late progress write into the new broker.
        self.assertTrue(self.native.ready.wait(2))
        restarted=ProviderBroker(self.entries,self.audit,native=self.native,gateway=self.gateway)
        result=restarted.request('subscription',ORG_A,AGENT_A,USER_A,requester_token='token-a',body={'idempotency_key':idem})
        self.assertEqual(result['attempt']['id'],a['id'])
        self.assertEqual(result['attempt']['status'],'failed')
        self.assertEqual(result['attempt']['error']['code'],'provider_interrupted')
        restarted.audit.close()
        self.invoke('cancel',attempt_id=a['id'],body={})

    def test_private_rpc_requires_jwt_and_rejects_forged_actor_viewer_and_tenant(self):
        for token,actor,org,agent,expected in [
                (None,USER_A,ORG_A,AGENT_A,'session_required'),
                ('invalid-jwt',USER_A,ORG_A,AGENT_A,'session_invalid'),
                ('token-b',USER_A,ORG_A,AGENT_A,'not_found'),
                ('token-a',USER_A,ORG_B,AGENT_B,'not_found'),
                ('token-viewer',USER_A,ORG_A,AGENT_A,'operator_required')]:
            with self.assertRaises(ProviderError) as caught:
                self.broker.request('subscription',org,agent,actor,requester_token=token,body={'idempotency_key':str(uuid4())})
            self.assertEqual(caught.exception.code,expected)
        self.assertFalse(self.native.ready.is_set())
        unconfigured=ProviderBroker(self.entries,':memory:',native=self.native)
        try:
            with self.assertRaises(ProviderError) as caught:
                unconfigured.request('snapshot',ORG_A,AGENT_A,USER_A,requester_token='token-a')
            self.assertEqual(caught.exception.code,'provider_not_configured')
        finally:
            unconfigured.audit.close()

    def test_private_viewer_snapshot_hides_challenge_and_polling_is_denied(self):
        a=self.start()
        self.assertTrue(self.native.ready.wait(1))
        result=self.broker.request('snapshot',ORG_A,AGENT_A,USER_A,requester_token='token-viewer')
        self.assertNotIn('attempt',result)
        self.assertEqual(result['capabilities'],{'subscription':False,'api_key':False})
        with self.assertRaises(ProviderError) as caught:
            self.broker.request('attempt',ORG_A,AGENT_A,USER_A,requester_token='token-viewer',attempt_id=a['id'])
        self.assertEqual(caught.exception.code,'operator_required')
        self.invoke('cancel',attempt_id=a['id'],body={})
        self.assertNotIn('requester_token',self.broker.attempts[a['id']])

    def test_revoked_owner_cannot_commit_grant_started_before_revocation(self):
        a=self.start()
        self.assertTrue(self.native.ready.wait(1))
        self.gateway.revoked=True
        with self.assertRaises(ProviderError) as caught:
            self.invoke('snapshot')
        self.assertEqual(caught.exception.code,'not_found')
        self.native.release.set()
        deadline=time.time()+1
        while self.broker.attempts[a['id']]['status'] not in {'failed','succeeded'} and time.time()<deadline:
            time.sleep(.01)
        self.assertEqual(self.broker.attempts[a['id']]['status'],'failed')
        self.assertEqual(self.native.committed,[])
        self.assertNotIn('requester_token',self.broker.attempts[a['id']])
        for path in Path(self.temp.name).glob('audit*'):
            self.assertNotIn(b'token-a',path.read_bytes())

    def test_expired_jwt_cannot_commit_and_native_does_not_receive_requester_token(self):
        a=self.start()
        self.assertTrue(self.native.ready.wait(1))
        def expired(_authorization):
            raise failure(401,'session_invalid','PRIVATE_AUTH_ERROR')
        self.gateway.verify=expired
        terminal_saved=threading.Event()
        retained_tokens=[]
        original_save=self.broker._save
        def observe_terminal(attempt):
            if attempt['status']=='failed':
                retained_tokens.append('requester_token' in attempt)
            original_save(attempt)
            if attempt['status']=='failed':
                terminal_saved.set()
        self.broker._save=observe_terminal
        self.native.release.set()
        self.assertTrue(terminal_saved.wait(1))
        self.assertEqual(retained_tokens,[False], 'Terminal state must discard the requester token before persistence')
        deadline=time.time()+1
        while self.broker.attempts[a['id']]['status'] not in {'failed','succeeded'} and time.time()<deadline:
            time.sleep(.01)
        attempt=self.broker.attempts[a['id']]
        self.assertEqual(attempt['status'],'failed')
        self.assertEqual(attempt['error'],'session_invalid')
        self.assertNotIn('requester_token',attempt)
        self.assertEqual(self.native.committed,[])

    def test_shared_and_implicit_homes_rejected(self):
        for entry in [self.entries[0] | {'allow_provider_changes':False}, self.entries[0] | {'hermes_home':'relative'}]:
            with self.assertRaises(ValueError):
                ProviderBroker([entry],':memory:',native=self.native)
        with self.assertRaises(ValueError):
            ProviderBroker(self.entries+[self.entries[0] | {'agent_id':AGENT_B}],':memory:',native=self.native)


class ProviderApiTests(unittest.TestCase):
    setUp=platform_fixture.PlatformTests.setUp
    tearDown=platform_fixture.PlatformTests.tearDown
    headers=platform_fixture.PlatformTests.headers
    upstream=platform_fixture.PlatformTests.upstream

    def client_with(self, broker):
        self.client.close()
        self.client=TestClient(create_app(settings=self.settings,gateway=self.gateway,bindings=self.bindings,provider_operations=broker),base_url='http://127.0.0.1:4187')

    def office_client(self, role='owner'):
        def transport(request):
            response = self.upstream(request)
            if request.url.path == '/rest/v1/memberships' and response.status_code == 200:
                return httpx.Response(200, json=[row | {'role': role} for row in response.json()])
            return response
        self.gateway.transport = httpx.MockTransport(transport)
        client = Mock(supports_profiles=True)
        self.bindings.provider_client = lambda *args: client
        self.bindings.provider_subscription_only = lambda *args: False
        self.base = f'/api/agents/{AGENT_A}/provider'
        self.origin = self.headers() | {'Origin': 'http://127.0.0.1:4187'}
        return client

    def test_office_identity_before_api_scope(self):
        client = self.office_client()
        params = dict(organization_id=ORG_A, profile_id='alpha')
        valid = disabled() | params | dict(agent_id=AGENT_A, models=[{'id': 'PRIVATE'}])
        client.request.return_value = valid.copy()
        control = self.client.get(self.base + '/models', params=params, headers=self.origin)
        self.assertEqual(control.status_code, 200)
        self.assertIn('PRIVATE', control.text)
        attempt = str(uuid4())
        idem = dict(idempotency_key=str(uuid4()))
        for path, body, change in [('/models', None, dict(organization_id=ORG_B)),
                ('', None, dict(agent_id=AGENT_B)), ('/models', None, dict(profile_id=None)),
                ('/attempts/' + attempt, None, dict(profile_id='default')),
                ('/attempts/' + attempt + '/cancel', {}, dict(organization_id=None)),
                ('/model', idem | dict(model='choice', revision='a' * 64), dict(profile_id='bia')),
                ('/subscription', idem, dict(agent_id=AGENT_B)),
                ('/api-key', idem | dict(provider='openai', model='choice', api_key='sk-PRIVATE'), {})]:
            with self.subTest(path=path, change=change):
                reply = valid | change | dict(attempt={'id': attempt, 'challenge': 'PRIVATE'})
                if not change:
                    del reply['profile_id']
                client.request.return_value = reply
                response = self.client.request('GET' if body is None else 'POST', self.base + path,
                                               params=params, headers=self.origin, json=body)
                self.assertEqual(response.status_code, 503, response.text)
                self.assertNotIn('PRIVATE', response.text)
                self.assertNotIn(attempt, response.text)

    def test_provider_writes_reject_duplicate_targets(self):
        client = self.office_client()
        def reply(*args, **kwargs):
            result = disabled() | dict(profile_id=kwargs['profile_id'])
            if 'revision' in kwargs.get('body', {}):
                result.update(status='saved', provider='openai', model='choice', previous_revision='a' * 64,
                              revision='b' * 64, idempotency_key=kwargs['body']['idempotency_key'])
            if 'attempt_id' in kwargs:
                result['attempt'] = {'id': kwargs['attempt_id']}
            return result
        client.request.side_effect = reply
        target = dict(organization_id=ORG_A, profile_id='ana')
        idem = dict(idempotency_key=str(uuid4()))
        for path, body in [('/model', idem | dict(model='choice', revision='a' * 64)), ('/subscription', idem),
                           ('/api-key', idem | dict(provider='openai', model='choice', api_key='sk-PRIVATE')),
                           (f'/attempts/{uuid4()}/cancel', {})]:
            with self.subTest(path=path, control=True):
                response = self.client.post(self.base + path, params=target, headers=self.origin, json=body)
                self.assertEqual(response.status_code, 200, response.text)
                client.request.assert_called_once()
                self.assertEqual(client.request.call_args.kwargs['profile_id'], 'ana')
            client.request.reset_mock()
            for key, other in [('profile_id', 'default'), ('organization_id', ORG_B)]:
                for values in ([target[key], other], [other, target[key]], [target[key], target[key]]):
                    with self.subTest(path=path, key=key, values=values):
                        response = self.client.post(self.base + path, params=target | {key: values},
                                                    headers=self.origin, json=body)
                        self.assertEqual(response.status_code, 400)
            with self.subTest(path=path, duplicate_calls=True):
                client.request.assert_not_called()
            client.request.reset_mock()

    def test_office_explicit_write_target_and_subscription_policy(self):
        client = self.office_client('operator')
        client.request.side_effect = lambda *a, **kw: disabled() | dict(profile_id=kw['profile_id'])
        params = dict(organization_id=ORG_A)
        def save(query):
            return self.client.post(self.base + '/subscription', params=params | query, headers=self.origin,
                                    json=dict(idempotency_key=str(uuid4())))
        for query in ({}, {'profile_id': ''}, {'profile_id': '  '}):
            with self.subTest(query=query):
                self.assertEqual(save(query).status_code, 400)
        client.request.assert_not_called()
        self.assertEqual(save({'profile_id': 'default'}).status_code, 200)
        self.assertEqual(client.request.call_args.kwargs['profile_id'], 'default')
        self.bindings.provider_subscription_only = lambda *args: True
        self.assertEqual(save({'profile_id': 'ana'}).status_code, 403)
        self.assertEqual(client.request.call_count, 1)

    def test_isolated_policy_wire_and_legacy_read_filter(self):
        client = self.office_client()
        client.supports_profiles = False
        params = dict(organization_id=ORG_A, profile_id='default')
        for policy, expected in [(True, 'v2_subscription'), (False, 'subscription')]:
            self.bindings.provider_subscription_only = lambda *args: policy
            client.request.return_value = disabled()
            result = self.client.post(self.base + '/subscription', params=params, headers=self.origin,
                                      json=dict(idempotency_key=str(uuid4())))
            self.assertEqual(result.status_code, 200)
            client.request.assert_called_once()
            self.assertEqual(client.request.call_args.args, (expected, ORG_A, AGENT_A))
            self.assertNotIn('profile_id', client.request.call_args.kwargs)
            client.request.reset_mock()
        self.bindings.provider_subscription_only = lambda *args: None
        client.request.return_value = disabled() | dict(capabilities=dict(subscription=True, api_key=True),
                                                       attempt=dict(challenge='PRIVATE'))
        result = self.client.get(self.base, params=params, headers=self.origin)
        self.assertEqual(result.status_code, 200)
        self.assertNotIn('PRIVATE', result.text)
        self.assertFalse(any(result.json()['capabilities'].values()))

    def test_old_broker_rejection_never_retries_v1(self):
        client = self.office_client()
        client.request.side_effect = ProviderError('invalid_change', 400)
        params = dict(organization_id=ORG_A, profile_id='ana')
        self.bindings.provider_subscription_only = lambda *args: True
        aid = str(uuid4())
        for op, path, body in [('subscription', '/subscription', {}), ('model', '/model', {'model':'after', 'revision':'a' * 64}),
                               ('attempt', '/attempts/' + aid, None), ('cancel', '/attempts/' + aid + '/cancel', {})]:
            if body is not None and op in ('subscription', 'model'):
                body['idempotency_key'] = str(uuid4())
            response = self.client.request('GET' if body is None else 'POST', self.base + path,
                                           params=params, headers=self.origin, json=body)
            self.assertEqual(response.status_code, 400)
            client.request.assert_called_once()
            self.assertEqual(client.request.call_args.args[0], 'v2_' + op)
            client.request.reset_mock()
        self.bindings.provider_subscription_only = lambda *args: None
        response = self.client.post(self.base + '/subscription', params=params, headers=self.origin,
                                    json=dict(idempotency_key=str(uuid4())))
        self.assertEqual(response.status_code, 503)
        client.request.assert_not_called()

    def test_authenticated_http_to_broker_flow_and_revocation(self):
        native=Native()
        home=self.root/'private-provider-home'
        home.mkdir(mode=0o700)
        broker=ProviderBroker([{'organization_id':ORG_A,'agent_id':AGENT_A,'hermes_home':str(home),'allow_provider_changes':True,'provider_subscription_only':False}],self.root/'provider.sqlite',native=native,gateway=self.gateway)
        def owner_transport(request):
            response=self.upstream(request)
            if request.url.path=='/rest/v1/memberships' and response.status_code==200:
                return httpx.Response(200,json=[row|{'role':'owner'} for row in response.json()])
            return response
        self.gateway.transport=httpx.MockTransport(owner_transport)
        self.client_with(broker)
        base=f'/api/agents/{AGENT_A}/provider'
        headers=self.headers()|{'Origin':'http://127.0.0.1:4187'}
        params={'organization_id':ORG_A}
        try:
            response=self.client.post(base+'/subscription',params=params,headers=headers,json={'idempotency_key':str(uuid4())})
            self.assertEqual(response.status_code,200,response.text)
            aid=response.json()['attempt']['id']
            self.assertTrue(native.ready.wait(1))
            response=self.client.get(base+'/attempts/'+aid,params=params,headers=headers)
            self.assertEqual(response.json()['attempt']['challenge']['user_code'],'ABCD-EFGH')
            self.assertNotIn('PRIVATE',response.text)
            self.revoked=True
            response=self.client.post(base+'/attempts/'+aid+'/cancel',params=params,headers=headers,json={})
            self.assertEqual(response.status_code,404)
            # Re-authorized cancellation must win before the late native result.
            self.revoked=False
            response=self.client.post(base+'/attempts/'+aid+'/cancel',params=params,headers=headers,json={})
            self.assertEqual(response.json()['attempt']['status'],'cancelled')
            native.release.set()
            time.sleep(.05)
            self.assertEqual(native.committed,[])
        finally:
            native.release.set()
            time.sleep(.05)
            broker.audit.close()

    def test_disabled_no_fallback(self):
        path=f'/api/agents/{AGENT_A}/provider?organization_id={ORG_A}'
        response=self.client.get(path,headers=self.headers())
        self.assertFalse(response.json()['enabled'])
        self.assertEqual(response.headers['cache-control'],'no-store')

    def test_viewer_sanitized_and_write_boundary(self):
        class Stub:
            def __init__(self): self.calls=[]
            def request(self,*args,**kwargs):
                self.calls.append((args,kwargs))
                return disabled() | {'enabled':True,'capabilities':{'subscription':True,'api_key':True},'attempt':{'challenge':{'user_code':'PRIVATE'}}}
        broker=Stub()
        self.client_with(broker)
        path=f'/api/agents/{AGENT_A}/provider'
        query={'organization_id':ORG_A}
        response=self.client.get(path,params=query,headers=self.headers())
        self.assertNotIn('attempt',response.json())
        self.assertFalse(response.json()['capabilities']['subscription'])
        broker.calls.clear()
        write=path+'/subscription'
        body={'idempotency_key':str(uuid4())}
        self.assertEqual(self.client.post(write,params=query,headers=self.headers(),json=body).status_code,400)
        headers=self.headers()|{'Origin':'http://127.0.0.1:4187'}
        self.assertEqual(self.client.post(write,params=query,headers=headers,json=body).status_code,403)
        self.assertEqual(self.client.get(path+'/attempts/'+str(uuid4()),params=query,headers=headers).status_code,403)
        self.assertEqual(self.client.post(write,params=query,headers=headers|{'Origin':'https://evil.test'},json=body).status_code,403)
        self.assertEqual(self.client.post(write,params=query,headers=headers|{'Sec-Fetch-Site':'cross-site'},json=body).status_code,403)
        self.assertEqual(broker.calls,[])
        with patch.object(self.gateway,'require_operator') as check:
            response=self.client.post(write,params=query,headers=headers,json=body)
            self.assertEqual(response.status_code,200)
            check.assert_called_once()
        self.assertEqual(broker.calls[-1],(('subscription',ORG_A,AGENT_A),{'actor_id':USER_A,'requester_token':'token-a','body':body}))
        broker.calls.clear()
        self.revoked=True
        self.assertEqual(self.client.post(write,params=query,headers=headers,json=body).status_code,404)
        self.assertEqual(broker.calls,[])

    def test_invalid_bodies_sessions_and_tenants_never_reach_broker(self):
        class Stub:
            def request(self,*args,**kwargs): raise AssertionError('must not reach')
        self.client_with(Stub())
        path=f'/api/agents/{AGENT_A}/provider/api-key?organization_id={ORG_A}'
        headers=self.headers()|{'Origin':'http://127.0.0.1:4187'}
        with patch.object(self.gateway,'require_operator'):
            for body in [None,[],{}, {'provider':'openai','api_key':'sk-PRIVATE','model':'gpt-4.1','idempotency_key':str(uuid4()),'path':'/PRIVATE'}]:
                response=self.client.post(path,headers=headers,json=body)
                self.assertEqual(response.status_code,400)
                self.assertNotIn('PRIVATE',response.text)
        self.assertEqual(self.client.get(path.replace('/api-key',''),headers=self.headers('token-b')).status_code,404)
        self.assertEqual(self.client.get(path.replace('/api-key',''),headers={'X-Doers-Client':'panel'}).status_code,401)


class ProviderWireTests(unittest.TestCase):
    def test_office_identity_before_projection_and_legacy_control(self):
        from backend.office_provider_service import OfficeProviderClient
        office = OfficeProviderClient('/fixture.sock')
        with patch('backend.operations.OperationClient.request') as wire:
            wire.return_value = disabled()
            self.assertNotIn('profile_id', ProviderClient('/fixture.sock').request('snapshot', ORG_A, AGENT_A))
            valid = disabled() | dict(profile_id='ana')
            wire.return_value = valid
            self.assertEqual(office.request('snapshot', ORG_A, AGENT_A, profile_id='ana')['profile_id'], 'ana')
            for reply in (disabled(), valid | dict(profile_id='bia'), valid | dict(organization_id=ORG_B),
                          valid | dict(agent_id=AGENT_B)):
                wire.return_value = reply
                with self.subTest(reply=reply), self.assertRaises(ProviderError):
                    office.request('snapshot', ORG_A, AGENT_A, profile_id='ana')

    def test_real_unix_client_projection_removes_untrusted_fields(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=str(Path(tmp)/'provider.sock')
            server=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
            server.bind(path)
            server.listen()
            def reply():
                stream,_=server.accept()
                with stream:
                    request=stream.recv(16384)
                    self.assertNotIn(b'PRIVATE',request)
                    stream.sendall(json.dumps({'data':disabled()|{'debug':'PRIVATE','connection':{'provider':'openai','method':'api_key','status':'credential_validated','model':'gpt-4.1','api_key':'PRIVATE'}}}).encode()+b'\n')
            worker=threading.Thread(target=reply)
            worker.start()
            result=ProviderClient(path).request('snapshot',ORG_A,AGENT_A,actor_id=USER_A)
            worker.join(1)
            server.close()
            self.assertNotIn('PRIVATE',json.dumps(result))
            self.assertFalse(result['connection']['inference_verified'])


if __name__=='__main__':
    unittest.main()
