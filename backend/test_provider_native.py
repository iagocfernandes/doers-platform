import json
import os
from pathlib import Path
import tempfile
import threading
import types
import unittest
from unittest.mock import Mock, patch

from backend.provider_native import NativeProviderAdapter, NativeProviderError
from backend import provider_native_worker as worker


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name)
        self.auth = Mock()
        self.auth.DEFAULT_CODEX_BASE_URL = 'https://chatgpt.com/backend-api/codex'
        self.config = Mock()
        self.config.read_raw_config_readonly.return_value = {'model': {}}
        self.config.get_config_path.return_value = self.home / 'config.yaml'
        self.config.get_env_path.return_value = self.home / '.env'
        self.codex = Mock()
        self.events = []

    def tearDown(self):
        self.temp.cleanup()

    def native_flow(self):
        self.codex._codex_request_device_code.return_value = {
            'device_auth_id': 'PRIVATE_DEVICE', 'user_code': 'ABCD-1234', 'interval': 5}

        def flow():
            self.codex._codex_request_device_code('native-issuer', 'native-client')
            return {'tokens': {'access_token': 'PRIVATE_ACCESS', 'refresh_token': 'PRIVATE_REFRESH'},
                    'last_refresh': '2026-01-01T00:00:00Z'}

        self.codex._codex_device_code_login.side_effect = flow

    def test_subscription_uses_native_flow_and_saves_after_commit_only(self):
        self.native_flow()

        def commit():
            self.auth._save_codex_tokens.assert_not_called()
            self.config.atomic_config_replace.assert_not_called()
            return True

        worker.execute({'action': 'subscription'}, self.home, self.auth, self.config, self.codex,
                       self.events.append, commit)
        self.codex._codex_device_code_login.assert_called_once_with()
        self.auth._save_codex_tokens.assert_called_once()
        self.assertEqual([event['event'] for event in self.events], ['challenge', 'ready', 'result'])
        self.assertNotIn('PRIVATE_', json.dumps(self.events))
        config_saved = self.config.atomic_config_replace.call_args_list[0].args[1]
        self.assertFalse(config_saved['auth']['adopt_external_logins'])

    def test_cancelled_grant_never_persists(self):
        self.native_flow()
        worker.execute({'action': 'subscription'}, self.home, self.auth, self.config, self.codex,
                       self.events.append, lambda: False)
        self.auth._save_codex_tokens.assert_not_called()
        self.config.atomic_config_replace.assert_not_called()
        self.assertEqual(self.events[-1]['event'], 'ready')

    def test_api_catalog_validation_then_native_save(self):
        with patch.object(worker, '_get_json', return_value={'data': [{'id': 'gpt-test'}]}):
            worker.execute({'action': 'api', 'provider': 'openai', 'api_key': 'PRIVATE_KEY', 'model': 'gpt-test'},
                           self.home, self.auth, self.config, self.codex, self.events.append, lambda: True)
        self.config.save_env_value_secure.assert_called_once_with('OPENAI_API_KEY', 'PRIVATE_KEY')
        self.assertEqual(self.events[-1]['model'], 'gpt-test')
        self.assertNotIn('PRIVATE_KEY', json.dumps(self.events))

    def test_rejected_or_unavailable_model_never_saves(self):
        with patch.object(worker, '_get_json', return_value={'data': [{'id': 'another'}]}):
            with self.assertRaises(worker.WorkerError) as caught:
                worker.execute({'action': 'api', 'provider': 'openai', 'api_key': 'PRIVATE_KEY', 'model': 'missing'},
                               self.home, self.auth, self.config, self.codex, self.events.append, lambda: True)
        self.assertEqual(caught.exception.code, 'model_unavailable')
        self.config.save_env_value_secure.assert_not_called()
        self.assertEqual(self.events, [])

    def test_openrouter_requires_authenticated_key_endpoint(self):
        calls = []

        def fetch(url, key):
            calls.append((url, key))
            return {'data': {}} if url.endswith('/key') else {'data': [{'id': 'vendor/model'}]}

        self.assertEqual(worker.validate_api('openrouter', 'PRIVATE_KEY', 'vendor/model', fetch),
                         'https://openrouter.ai/api/v1')
        self.assertEqual([url for url, _ in calls], ['https://openrouter.ai/api/v1/key',
                                                   'https://openrouter.ai/api/v1/models'])
        with self.assertRaises(worker.WorkerError):
            worker.validate_api('https://evil.example', 'PRIVATE_KEY', 'model', fetch)
        self.assertEqual(len(calls), 2)

    def test_redirects_do_not_forward_keys(self):
        self.assertIsNone(worker.NoRedirect().redirect_request(None, None, 302, '', {}, 'https://evil.example'))

    def test_status_reads_only_owned_store_without_resolution_or_refresh(self):
        (self.home / 'auth.json').write_text(json.dumps({'providers': {'openai-codex': {
            'tokens': {'access_token': 'PRIVATE_ACCESS', 'refresh_token': 'PRIVATE_REFRESH'}}}}))
        self.config.read_raw_config_readonly.return_value = {'model': {'provider': 'openai-codex', 'default': 'gpt-test'}}
        self.auth._codex_access_token_is_expiring.return_value = False
        result = worker.status(self.home, self.auth, self.config)
        self.assertEqual(result['status'], 'configured')
        self.assertNotIn('PRIVATE_', json.dumps(result))
        self.auth.resolve_codex_runtime_credentials.assert_not_called()
        self.auth._save_codex_tokens.assert_not_called()
        self.auth._import_codex_cli_tokens.assert_not_called()


class AdapterTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.home = self.root / 'private-agent'
        self.home.mkdir(mode=0o700)
        self.source = self.root / 'source'
        (self.source / 'hermes_cli').mkdir(parents=True)
        (self.source / 'hermes_cli' / 'auth_codex.py').touch()
        self.adapter = NativeProviderAdapter(self.source, '/test/python')
        self.binding = {'hermes_home': str(self.home)}

    def tearDown(self):
        self.temp.cleanup()

    def test_untrusted_binding_and_shared_profiles_rejected(self):
        for value in ('relative', self.root / 'profiles' / 'agent', Path.home() / '.hermes'):
            with self.subTest(value=value), self.assertRaises(NativeProviderError):
                self.adapter.status({'hermes_home': str(value)})
        self.home.chmod(0o755)
        with self.assertRaises(NativeProviderError) as caught:
            self.adapter.status(self.binding)
        self.assertEqual(caught.exception.code, 'provider_home_not_private')

    def test_symlink_credentials_rejected(self):
        (self.home / 'auth.json').symlink_to(self.root / 'unrelated')
        with self.assertRaises(NativeProviderError):
            self.adapter.status(self.binding)

    def test_api_rejects_url_provider_and_header_injection_before_process(self):
        with patch('backend.provider_native.subprocess.Popen') as popen:
            for provider, key in [('http://evil.example', 'PRIVATE_KEY'), ('openai', 'secret\nheader')]:
                with self.assertRaises(NativeProviderError):
                    self.adapter.connect_api(self.binding, provider, key, 'model')
            popen.assert_not_called()

    def test_subprocess_protocol_environment_and_secret_boundary(self):
        import io
        process = Mock()
        process.stdout = io.StringIO('{"event":"ready"}\n{"event":"result","provider":"openai",'
                                     '"method":"api_key","status":"configured","model":"gpt-test",'
                                     '"access_token":"PRIVATE_LEAK"}\n')
        process.stdin = io.StringIO()
        process.poll.return_value = 0
        with patch.dict(os.environ, {'OPENAI_API_KEY': 'SHARED_SECRET', 'HERMES_PROFILE': 'steve',
                                     'HERMES_CODEX_BASE_URL': 'https://evil.example', 'PYTHONPATH': '/evil'}), \
                patch('backend.provider_native.subprocess.Popen', return_value=process) as popen:
            result = self.adapter.connect_api(self.binding, 'openai', 'PRIVATE_KEY', 'gpt-test',
                                              activation_lock=threading.RLock())
        kwargs = popen.call_args.kwargs
        env = kwargs['env']
        self.assertEqual(env['HERMES_HOME'], str(self.home))
        self.assertNotIn('PRIVATE_KEY', json.dumps(popen.call_args.args))
        self.assertFalse({'OPENAI_API_KEY', 'HERMES_PROFILE', 'HERMES_CODEX_BASE_URL', 'PYTHONPATH'} & env.keys())
        self.assertFalse(result['inference_verified'])
        self.assertNotIn('PRIVATE_', json.dumps(result))

    def test_cancel_before_spawn(self):
        with patch('backend.provider_native.subprocess.Popen') as popen:
            with self.assertRaises(NativeProviderError) as caught:
                self.adapter.start_subscription(self.binding, lambda: True, lambda event: None)
        self.assertEqual(caught.exception.code, 'cancelled')
        popen.assert_not_called()

    def test_unknown_upstream_errors_are_redacted(self):
        with self.assertRaises(NativeProviderError) as caught:
            self.adapter._result({'event': 'error', 'code': 'PRIVATE_TOKEN', 'message': 'PRIVATE_SECRET'})
        self.assertEqual(caught.exception.code, 'native_provider_failed')
        self.assertNotIn('PRIVATE_', str(caught.exception))


class IsolatedProcessTests(unittest.TestCase):
    def setUp(self):
        import sys
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name).resolve()
        self.home = self.root / 'agent-home'
        self.home.mkdir(mode=0o700)
        self.source = self.root / 'trusted-source'
        package = self.source / 'hermes_cli'
        package.mkdir(parents=True)
        (package / '__init__.py').touch()
        (self.source / 'hermes_constants.py').write_text(
            "import os\nfrom pathlib import Path\ndef get_hermes_home(): return Path(os.environ['HERMES_HOME'])\n"
            "def get_default_hermes_root(): return get_hermes_home()\n")
        (package / 'config.py').write_text(
            "import json\nfrom hermes_constants import get_hermes_home\n"
            "def get_config_path(): return get_hermes_home()/'config.yaml'\n"
            "def get_env_path(): return get_hermes_home()/'.env'\n"
            "def read_raw_config_readonly():\n"
            " p=get_config_path()\n return json.loads(p.read_text()) if p.exists() else {'model':{}}\n"
            "def atomic_config_replace(path,data): path.write_text(json.dumps(data))\n"
            "def save_env_value_secure(key,value): get_env_path().write_text(key+'='+value)\n"
            "def load_env(): return {}\n")
        (package / 'auth.py').write_text(
            "import json\nfrom hermes_constants import get_hermes_home\nfrom hermes_cli import config\n"
            "DEFAULT_CODEX_BASE_URL='https://chatgpt.com/backend-api/codex'\n"
            "def _save_codex_tokens(tokens,last_refresh):\n"
            " (get_hermes_home()/'auth.json').write_text(json.dumps({'providers':{'openai-codex':{'tokens':tokens}}}))\n"
            "def _update_config_for_provider(provider,base,clear_default=False):\n"
            " cfg=config.read_raw_config_readonly()\n cfg['model']={'provider':provider}\n"
            " config.atomic_config_replace(config.get_config_path(),cfg)\n"
            "def _codex_access_token_is_expiring(token,skew): return False\n")
        (package / 'auth_codex.py').write_text(
            "def _codex_request_device_code(*args): return {'user_code':'ABCD-1234','interval':5}\n"
            "def _codex_device_code_login():\n"
            " _codex_request_device_code('native','native')\n"
            " print('PRIVATE_NATIVE_OUTPUT')\n"
            " return {'tokens':{'access_token':'PRIVATE_ACCESS','refresh_token':'PRIVATE_REFRESH'}}\n")
        self.adapter = NativeProviderAdapter(self.source, sys.executable)
        self.binding = {'hermes_home': str(self.home)}

    def tearDown(self):
        self.temp.cleanup()

    def test_real_child_protocol_commits_and_status_remains_readonly(self):
        events = []
        result = self.adapter.start_subscription(self.binding, lambda: False, events.append,
                                                 threading.RLock())
        self.assertEqual(result['status'], 'authenticated')
        self.assertEqual(events[0]['verification_uri'], 'https://auth.openai.com/codex/device')
        self.assertNotIn('PRIVATE_', json.dumps(events + [result]))
        before = (self.home / 'auth.json').read_bytes()
        observed = self.adapter.status(self.binding)
        self.assertEqual(observed['status'], 'configured')
        self.assertEqual((self.home / 'auth.json').read_bytes(), before)
        self.assertEqual((self.home / 'auth.json').stat().st_mode & 0o777, 0o600)

    def test_real_child_cancel_on_challenge_discards_grant(self):
        cancel = threading.Event()
        with self.assertRaises(NativeProviderError) as caught:
            self.adapter.start_subscription(self.binding, cancel, lambda event: cancel.set(),
                                             threading.RLock())
        self.assertEqual(caught.exception.code, 'cancelled')
        self.assertFalse((self.home / 'auth.json').exists())
        self.assertFalse((self.home / 'config.yaml').exists())


if __name__ == '__main__':
    unittest.main()
