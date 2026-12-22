"""Composite provider identity, with no real provider requests or production state."""
import copy
import json
import os
from pathlib import Path
import tempfile
import threading
import time
import unittest
from unittest.mock import patch, Mock
from uuid import uuid4

from backend.office_provider_service import OfficeProviderBroker, ControlProfileRegistry
from backend.provider_service import ProviderError, safe_connection
from backend.provider_native import NativeProviderAdapter, NativeProviderError
from backend import provider_native_worker as worker
from backend.test_provider_service import MemoryGateway
from backend.test_platform import ORG_A, AGENT_A, USER_A, ORG_B, AGENT_B
from backend.test_provider_native import IsolatedProcessTests


class ScopedNative:
    def __init__(self):
        self.release = threading.Event()
        self.started = threading.Event()
        self.connections = {}
        self.committed = []

    def status(self, binding):
        return self.connections.get(binding['profile_id'], {})

    def start_subscription(self, binding, cancelled, progress, activation_lock):
        progress(dict(verification_uri='https://auth.openai.com/codex/device', user_code='ABCD-EFGH'))
        self.started.set()
        self.release.wait(2)
        with activation_lock:
            if cancelled():
                raise ProviderError('provider_cancelled')
            pid = binding['profile_id']
            self.committed.append(pid)
            self.connections[pid] = dict(provider='openai-codex', method='subscription', status='authenticated',
                                         model=pid + '-model', credential_scope='own', inheritance_status='none')

    def connect_api(self, binding, provider, api_key, model, cancelled, activation_lock):
        self.started.set()
        self.release.wait(2)
        with activation_lock:
            if cancelled():
                raise ProviderError('provider_cancelled')
            pid = binding['profile_id']
            self.committed.append(pid)
            self.connections[pid] = dict(provider=provider, method='api_key', status='credential_validated',
                                         model=model, credential_scope='own', inheritance_status='none')


class OfficeProviderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name).resolve() / 'root-home'
        self.home.mkdir(mode=0o700)
        for pid in ('ana', 'bia', 'not-registered'):
            (self.home / 'profiles' / pid).mkdir(mode=0o700, parents=True)
        self.audit = self.home.parent / 'state'
        self.audit.mkdir()
        self.allowed = {'default', 'ana', 'bia'}
        self.native = ScopedNative()
        self.gateway = MemoryGateway()
        self.broker = OfficeProviderBroker([dict(organization_id=ORG_A, agent_id=AGENT_A,
            hermes_home=str(self.home), allow_provider_changes=True, provider_subscription_only=False)], self.audit,
            registry=lambda org, parent: set(self.allowed), native=self.native, gateway=self.gateway)
        self.addCleanup(self.cleanup_broker)

    def cleanup_broker(self):
        self.native.release.set()
        for child in self.broker.children.values():
            deadline = time.time() + 2
            while any(a['status'] not in {'succeeded', 'failed', 'expired', 'cancelled'} for a in child.attempts.values()) and time.time() < deadline:
                time.sleep(.01)
        self.broker.close()

    def invoke(self, operation, profile='ana', **kwargs):
        if operation == 'subscription' and 'body' not in kwargs:
            kwargs['body'] = dict(idempotency_key=str(uuid4()))
        return self.broker.request(operation, ORG_A, AGENT_A, USER_A,
                                   requester_token='token-a', profile_id=profile, **kwargs)

    def wait(self, profile, attempt, status):
        deadline = time.time() + 2
        while time.time() < deadline:
            result = self.invoke('attempt', profile, attempt_id=attempt)
            if result['attempt']['status'] == status:
                return result
            time.sleep(.01)
        self.fail('Expected terminal provider state')

    def test_child_cannot_override_binding_or_attempt(self):
        child = self.broker._child((ORG_A, AGENT_A), 'ana')
        attempt = str(uuid4())
        for change in (dict(organization_id=ORG_B), dict(agent_id=AGENT_B), dict(profile_id='bia'),
                       dict(attempt={'id': str(uuid4())})):
            reply = {'attempt': {'id': attempt}} | change
            with patch.object(child, 'request', return_value=reply), self.subTest(change=change), self.assertRaises(ProviderError):
                self.invoke('attempt', attempt_id=attempt)

    def test_no_implicit_root_write(self):
        with self.assertRaises(ProviderError):
            self.broker.request('subscription', ORG_A, AGENT_A, USER_A, requester_token='token-a',
                                body=dict(idempotency_key=str(uuid4())))
        self.assertEqual(self.broker.children, {})

    def test_same_idempotency_in_two_profiles_is_independent_and_attempts_never_cross(self):
        idem = str(uuid4())
        a = self.invoke('subscription', 'ana', body=dict(idempotency_key=idem))
        b = self.invoke('subscription', 'bia', body=dict(idempotency_key=idem))
        self.assertNotEqual(a['attempt']['id'], b['attempt']['id'])
        for operation, extras in [('attempt', {}), ('cancel', {'body': {}})]:
            with self.assertRaises(ProviderError) as caught:
                self.invoke(operation, 'bia', attempt_id=a['attempt']['id'], **extras)
            self.assertEqual(caught.exception.code, 'not_found')
        self.invoke('cancel', 'ana', attempt_id=a['attempt']['id'], body={})
        self.native.release.set()
        self.wait('ana', a['attempt']['id'], 'cancelled')
        result = self.wait('bia', b['attempt']['id'], 'succeeded')
        self.assertEqual(result['connection']['model'], 'bia-model')
        self.assertEqual(result['connection']['credential_scope'], 'own')
        self.assertFalse(result['connection']['inference_verified'])
        self.assertEqual(self.native.committed, ['bia'])
        self.assertEqual(len(list(self.audit.glob('*.sqlite'))), 2)

    def test_exclusive_profile_demoted_while_pending(self):
        self.broker.close()
        entry = dict(organization_id=ORG_A, agent_id=AGENT_A, hermes_home=str(self.home),
                     allow_provider_changes=True, provider_subscription_only=True)
        self.broker = OfficeProviderBroker([entry], self.audit, lambda *args: self.allowed,
                                           native=self.native, gateway=self.gateway)
        entry['provider_subscription_only'] = False  # Cannot change this generation, even before child creation.
        body = dict(idempotency_key=str(uuid4()))
        with self.assertRaises(ProviderError):
            self.invoke('subscription', body=body)
        aid = self.invoke('v2_subscription', body=body)['attempt']['id']
        self.assertTrue(self.native.started.wait(1))
        child = self.broker.children[ORG_A, AGENT_A, 'ana']
        self.assertNotIn('provider_subscription_only', child.bindings[ORG_A, AGENT_A])
        self.assertNotIn('attempt', self.invoke('snapshot', 'bia'))
        self.gateway.role = 'operator'
        self.native.release.set()
        deadline = time.monotonic() + 2
        while child.attempts[aid]['status'] not in {'failed', 'succeeded'} and time.monotonic() < deadline:
            time.sleep(.01)
        self.assertEqual(self.native.committed, [])
        self.assertEqual(child.attempts[aid]['status'], 'failed')
        self.assertNotIn('challenge', child.attempts[aid])
        self.assertNotIn('attempt', self.invoke('snapshot'))

    def test_parent_jwt_and_profile_registry_reverified_at_activation(self):
        a = self.invoke('subscription')['attempt']['id']
        self.assertTrue(self.native.started.wait(1))
        self.allowed.remove('ana')
        self.native.release.set()
        child = self.broker.children[(ORG_A, AGENT_A, 'ana')]
        deadline = time.time() + 2
        while child.attempts[a]['status'] not in {'failed', 'succeeded'} and time.time() < deadline:
            time.sleep(.01)
        self.assertEqual(child.attempts[a]['status'], 'failed')
        self.assertEqual(self.native.committed, [])
        self.assertEqual(child.attempts[a]['error'], 'not_found')

    def test_registry_controls_dynamic_profiles_but_visibility_is_not_authorization(self):
        with self.assertRaises(ProviderError):
            self.invoke('snapshot', 'not-registered')
        self.allowed.add('not-registered')
        result = self.invoke('snapshot', 'not-registered')
        self.assertEqual(result['profile_id'], 'not-registered')
        self.assertTrue(result['enabled'])
        self.assertEqual(self.invoke('snapshot', 'default')['profile_id'], 'default')
        for pid in ('../ana', '/tmp', None):
            with self.assertRaises(ProviderError):
                self.invoke('snapshot', pid)
        with self.assertRaises(ProviderError):
            self.broker.request('snapshot', ORG_B, AGENT_B, USER_A, requester_token='token-a', profile_id='ana')

    def test_viewer_can_read_own_profile_status_but_cannot_start(self):
        self.gateway.viewer = True
        result = self.invoke('snapshot')
        self.assertFalse(result['capabilities']['subscription'])
        with self.assertRaises(ProviderError) as caught:
            self.invoke('subscription', body=dict(idempotency_key=str(uuid4())))
        self.assertEqual(caught.exception.code, 'operator_required')

    def test_profile_stores_only_sanitized_composite_metadata_and_hmac(self):
        self.native.release.set()
        result = self.invoke('api_key', body=dict(provider='openai', api_key='PRIVATE_FIXTURE_SECRET',
            model='ana-model', idempotency_key=str(uuid4())))
        result = self.wait('ana', result['attempt']['id'], 'succeeded')
        self.assertNotIn('PRIVATE_', json.dumps(result))
        child = self.broker.children[(ORG_A, AGENT_A, 'ana')]
        identity = json.loads(child.audit.execute("SELECT value FROM provider_meta WHERE key='office_identity'").fetchone()[0])
        self.assertEqual(identity, [ORG_A, AGENT_A, 'ana'])
        dump = '\n'.join(child.audit.iterdump())
        self.assertNotIn('PRIVATE_FIXTURE_SECRET', dump)
        self.assertNotIn('token-a', dump)
        self.assertNotIn(str(self.home), dump)

    def test_missing_directory_cannot_be_recreated_by_pending_grant(self):
        a = self.invoke('subscription')['attempt']['id']
        self.assertTrue(self.native.started.wait(1))
        (self.home / 'profiles' / 'ana').rmdir()
        self.native.release.set()
        child = self.broker.children[(ORG_A, AGENT_A, 'ana')]
        deadline = time.time() + 2
        while child.attempts[a]['status'] not in {'failed', 'succeeded'} and time.time() < deadline:
            time.sleep(.01)
        self.assertEqual(child.attempts[a]['status'], 'failed')
        self.assertFalse((self.home / 'profiles' / 'ana').exists())


class NativeOfficeProviderTests(unittest.TestCase):
    def test_trusted_mode_requires_exact_derived_home_and_old_isolated_mode_still_rejects(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            home = root / 'profiles' / 'ana'
            home.mkdir(parents=True)
            adapter = NativeProviderAdapter()
            descriptor = dict(hermes_home=str(home), hermes_root=str(root), profile_id='ana', home_mode='office_profile')
            self.assertEqual(adapter._home(descriptor), home)
            for altered in [dict(hermes_home=str(home)), dict(descriptor, profile_id='bia'),
                            dict(descriptor, hermes_root='/'), dict(descriptor, arbitrary='not-allowed')]:
                with self.assertRaises(NativeProviderError):
                    adapter._home(altered)

    def test_inherited_status_never_resolves_or_reads_root_credentials(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            config, auth = Mock(), Mock()
            config.read_raw_config_readonly.return_value = {'model': {'provider': 'openai-codex', 'default': 'fixture'}}
            result = worker.status(home, auth, config, office_profile='ana')
            self.assertEqual(result['status'], 'inherited_pending')
            self.assertEqual(result['credential_scope'], 'inherited')
            self.assertEqual(safe_connection(result)['inheritance_status'], 'pending')
            auth._load_global_auth_store.assert_not_called()
            auth.resolve_codex_runtime_credentials.assert_not_called()
            self.assertFalse(safe_connection(result)['inference_verified'])

    def test_new_office_oauth_login_explicitly_forbids_root_write_through(self):
        with tempfile.TemporaryDirectory() as temporary:
            home = Path(temporary)
            auth, config, codex = Mock(), Mock(), Mock()
            config.read_raw_config_readonly.return_value = {'model': {}}
            config.get_config_path.return_value = home / 'config.yaml'
            codex._codex_device_code_login.return_value = {'tokens': {'access_token': 'PRIVATE_A', 'refresh_token': 'PRIVATE_R'}}
            events = []
            worker.execute({'action': 'subscription'}, home, auth, config, codex, events.append, lambda: True, office_profile='ana')
            self.assertEqual(auth._save_codex_tokens.call_args.kwargs, {'write_through': False})
            saved = config.atomic_config_replace.call_args_list[0].args[1]
            self.assertEqual(saved['fallback_providers'], [])
            self.assertIsNone(saved['fallback_model'])
            self.assertEqual(events[-1]['credential_scope'], 'own')
            self.assertNotIn('PRIVATE_', json.dumps(events))


class NativeOfficeProcessTests(IsolatedProcessTests):
    """Exercise real child IPC with fixture Hermes modules, two homes, no network."""
    def setUp(self):
        super().setUp()
        (self.source / 'hermes_constants.py').write_text(
            "import os\nfrom pathlib import Path\ndef get_hermes_home(): return Path(os.environ['HERMES_HOME'])\n"
            "def get_default_hermes_root():\n h=get_hermes_home()\n return h.parent.parent if h.parent.name=='profiles' else h\n")
        agent = self.source / 'agent'
        agent.mkdir()
        (agent / '__init__.py').touch()
        (agent / 'secret_scope.py').write_text(
            "def set_multiplex_context(v): return None\ndef reset_multiplex_context(t): pass\n"
            "def set_secret_scope(v,profile_home=None): return None\ndef reset_secret_scope(t): pass\n"
            "def build_profile_secret_scope(h): return {}\n")
        auth_path = self.source / 'hermes_cli' / 'auth.py'
        source = auth_path.read_text().replace('def _save_codex_tokens(tokens,last_refresh):',
            'def _save_codex_tokens(tokens,last_refresh,write_through=False):')
        source = source.replace("cfg['model']={'provider':provider}", "cfg['model']={'provider':provider,'default':get_hermes_home().name+'-model'}")
        auth_path.write_text(source)
        codex = self.source / 'hermes_cli' / 'auth_codex.py'
        codex.write_text(codex.read_text().replace("'PRIVATE_ACCESS'", "'PRIVATE_ACCESS_'+__import__('hermes_constants').get_hermes_home().name"))

    def test_conditional_model_roundtrip_and_restart(self):
        from backend.test_platform import USER_B
        from backend.office_provider_service import OfficeProviderClient
        from backend.operations import OperationClient
        package = self.source / 'hermes_cli'
        (package / 'codex_models.py').write_text(
            "def _fetch_models_from_api(**kwargs): return ['base','second','third']\n")
        with (package / 'config.py').open('a') as f:
            f.write("def atomic_config_replace(path,data):\n"
                    " p=path.with_suffix('.tmp')\n p.write_text(json.dumps(data))\n p.replace(path)\n"
                    " with path.with_suffix('.writes').open('a') as log: log.write('x')\n")
        second = self.root / 'second'
        second.mkdir(mode=0o700)
        audit = self.root / 'audit'
        audit.mkdir()
        bindings, homes = [], []
        for root, org, agent in [(self.home, ORG_A, AGENT_A), (second, ORG_B, AGENT_B)]:
            bindings.append(dict(organization_id=org, agent_id=agent, hermes_home=str(root),
                                 allow_provider_changes=True, provider_subscription_only=True))
            named = root / 'profiles' / 'ana'
            named.mkdir(mode=0o700, parents=True)
            for home in (root, named):
                homes.append(home)
                (home / 'config.yaml').write_text(json.dumps(dict(model=dict(provider='openai-codex', default='base'), keep=12)))
                (home / 'auth.json').write_text(json.dumps({'providers': {'openai-codex': {'tokens':
                    {'access_token': 'fixture', 'refresh_token': 'fixture'}}}}))
        gateway = MemoryGateway()

        def boot():
            broker = OfficeProviderBroker(bindings, audit, lambda *args: ['default', 'ana'], self.adapter, gateway)
            self.addCleanup(broker.close)
            return broker

        broker = boot()
        client = OfficeProviderClient('unused')

        def call(op, index=1, **kwargs):
            args = (ORG_A, AGENT_A, USER_A, 'token-a') if index < 2 else (ORG_B, AGENT_B, USER_B, 'token-b')
            with patch.object(OperationClient, 'request', side_effect=broker.request):
                return client.request(op, *args[:2], actor_id=args[2], requester_token=args[3],
                                      profile_id='ana' if index % 2 else 'default', **kwargs)

        def change(index, rev, model):
            return call('v2_model', index, body=dict(model=model, revision=rev, idempotency_key=str(uuid4())))

        def verify(expected):
            for index, value in enumerate(expected):
                self.assertEqual(call('models', index)['connection']['model'], value)
                self.assertEqual(json.loads((homes[index] / 'config.yaml').read_text())['keep'], 12)

        self.assertFalse(call('models')['capabilities']['models'])
        self.adapter.exclusive_model_writer = True  # only writers are the isolated fixture processes
        initial = [call('models', i)['revision'] for i in range(4)]
        self.assertEqual(len(set(initial)), 4)
        a = change(1, initial[1], 'second')
        verify(['base', 'second', 'base', 'base'])
        b = change(0, initial[0], 'third')
        verify(['third', 'second', 'base', 'base'])
        for stale in (initial[1], initial[3]):
            with self.assertRaises(ProviderError) as exc:
                change(1, stale, 'third')
            self.assertEqual((exc.exception.status, exc.exception.code), (409, 'model_conflict'))
        change(0, b['revision'], 'base')
        verify(['base', 'second', 'base', 'base'])
        restored = change(1, a['revision'], 'base')
        verify(['base'] * 4)
        with self.assertRaises(ProviderError) as exc:
            change(1, initial[1], 'third')
        self.assertEqual(exc.exception.code, 'model_conflict')
        body = dict(model='third', revision=restored['revision'], idempotency_key=str(uuid4()))
        save = self.adapter.set_model

        def lose_commit(*args, **kwargs):
            save(*args, **kwargs)
            raise TimeoutError()

        with patch.object(self.adapter, 'set_model', lose_commit), self.assertRaises(ProviderError):
            call('v2_model', body=body)
        broker.close()
        broker = boot()
        self.assertFalse(call('models')['capabilities']['models'])
        with self.assertRaises(ProviderError):
            change(1, call('models')['revision'], 'base')
        key = body['idempotency_key']
        for index in (0, 3):
            with self.assertRaises(ProviderError) as exc:
                call('v2_model_change', index, idempotency_key=key)
            self.assertEqual(exc.exception.status, 404)
        gateway.role = 'operator'
        with self.assertRaises(ProviderError):
            call('v2_model_change', idempotency_key=key)
        with self.assertRaises(ProviderError):
            call('v2_model', body=body)
        gateway.role = 'owner'
        recovered = call('v2_model_change', idempotency_key=key)
        self.assertEqual(recovered['model'], 'third')
        change(1, recovered['revision'], 'base')
        broker.close()
        broker = boot()
        self.assertEqual(call('v2_model', body=body), recovered)
        self.assertEqual(call('v2_model_change', idempotency_key=key), recovered)
        lost = dict(model='second', revision=call('models')['revision'], idempotency_key=str(uuid4()))
        with patch.object(self.adapter, 'set_model', side_effect=TimeoutError), self.assertRaises(ProviderError):
            call('v2_model', body=lost)  # dies before the commit is released: proven not applied
        broker.close()
        broker = boot()
        self.assertTrue(call('models')['capabilities']['models'])
        with self.assertRaises(ProviderError) as exc:
            call('v2_model_change', idempotency_key=lost['idempotency_key'])
        self.assertEqual(exc.exception.code, 'model_not_applied')
        self.assertEqual([(h / 'config.writes').read_text() if (h / 'config.writes').exists() else ''
                          for h in homes], ['xx', 'xxxx', '', ''])

    def test_two_profile_logins_keep_root_and_sibling_credentials_unchanged(self):
        root = self.home
        (root / 'auth.json').write_text('ROOT_FIXTURE_SENTINEL')
        bindings = []
        for pid in ('ana', 'bia'):
            home = root / 'profiles' / pid
            home.mkdir(mode=0o700, parents=True)
            binding = dict(hermes_home=str(home), hermes_root=str(root), profile_id=pid, home_mode='office_profile')
            bindings.append(binding)
            result = self.adapter.start_subscription(binding, lambda: False, lambda _: None, threading.RLock())
            self.assertEqual(result['credential_scope'], 'own')
            self.assertEqual(self.adapter.status(binding)['model'], pid + '-model')
        self.assertNotEqual((root / 'profiles' / 'ana' / 'auth.json').read_bytes(), (root / 'profiles' / 'bia' / 'auth.json').read_bytes())
        self.assertEqual((root / 'auth.json').read_text(), 'ROOT_FIXTURE_SENTINEL')


if __name__ == '__main__':
    unittest.main()
