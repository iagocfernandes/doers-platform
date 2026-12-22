"""Isolated Hermes provider setup; bindings are server-owned, never request paths.

No Hermes module is imported into the threaded broker. Secrets travel only over a
private child stdin pipe; the child stdout protocol is an allowlisted projection.
"""
from contextlib import nullcontext
import json
import os
from pathlib import Path
import queue
import re
import stat
import subprocess
import threading
import time


class NativeProviderError(Exception):
    def __init__(self, code, message='Não foi possível concluir a conexão nativa do Hermes.'):
        self.code, self.message = code, message
        super().__init__(message)


def _cancelled(check):
    if check is None:
        return False
    return check.is_set() if hasattr(check, 'is_set') else bool(check())


class NativeProviderAdapter:
    def __init__(self, hermes_source=None, python_executable=None, *, exclusive_model_writer=False):
        # Opt in only after proving every writer participates. No production opt-in here.
        self.exclusive_model_writer = exclusive_model_writer is True
        self.source = Path(hermes_source or os.environ.get('DOERS_PROVIDER_HERMES_SOURCE',
                                                          '/srv/doers/steve-runtime/source'))
        self.python = str(python_executable or os.environ.get('DOERS_PROVIDER_PYTHON') or
                          self.source / '.venv' / 'bin' / 'python')

    def _home(self, binding):
        value = binding.get('hermes_home') if isinstance(binding, dict) else getattr(binding, 'hermes_home', None)
        if not isinstance(value, (str, Path)) or not Path(value).is_absolute():
            raise NativeProviderError('provider_binding_invalid')
        home = Path(value)
        if '..' in home.parts or home != home.resolve() or home.parent == Path('/'):
            raise NativeProviderError('provider_binding_invalid')
        office = isinstance(binding, dict) and binding.get('home_mode') == 'office_profile'
        if office:
            # This descriptor is constructed by OfficeProviderBroker from its private registry,
            # never accepted in the public request protocol. It is not tenant isolation.
            if set(binding) != {'hermes_home', 'home_mode', 'hermes_root', 'profile_id'}:
                raise NativeProviderError('provider_binding_invalid')
            root, profile = Path(binding['hermes_root']), binding['profile_id']
            if (not root.is_absolute() or root != root.resolve() or root.is_symlink() or not root.is_dir() or not home.is_dir() or
                    not isinstance(profile, str) or not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', profile) or
                    home != (root if profile == 'default' else root / 'profiles' / profile) or
                    (root / 'profiles').is_symlink()):
                raise NativeProviderError('provider_binding_invalid')
            if root.stat().st_uid != os.geteuid() or root.stat().st_mode & 0o022:
                raise NativeProviderError('provider_home_not_private')
        # Named profiles remain forbidden for the original isolated-provider service.
        elif 'profiles' in home.parts or home == Path.home() / '.hermes':
            raise NativeProviderError('provider_binding_not_isolated')
        if home.exists():
            info = home.stat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & (0o022 if office else 0o077):
                raise NativeProviderError('provider_home_not_private')
            for filename in ('auth.json', '.env', 'config.yaml'):
                path = home / filename
                if path.is_symlink():
                    raise NativeProviderError('provider_home_not_private')
        return home

    def status(self, binding):
        return self._run(binding, 'status')

    def models(self, binding):
        return self._run(binding, 'models', {'scope': binding['model_scope']})

    def model_proof(self, binding):
        return self._run(binding, 'proof', {'scope': binding['model_scope']})

    def set_model(self, binding, model, activation_lock, *, revision, operation_id):
        if not self.exclusive_model_writer:
            raise NativeProviderError('native_runtime_incompatible')
        if not isinstance(model, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:/@+\-]{0,159}', model):
            raise NativeProviderError('model_invalid')
        return self._run(binding, 'model', {'model': model, 'revision': revision,
                         'operation_id': operation_id, 'scope': binding['model_scope']}, activation_lock=activation_lock)

    def start_subscription(self, binding, cancelled, progress, activation_lock=None):
        return self._run(binding, 'subscription', cancelled=cancelled, progress=progress,
                         activation_lock=activation_lock)

    def connect_api(self, binding, provider, api_key, model, cancelled=None, activation_lock=None):
        if provider not in ('openai', 'openrouter'):
            raise NativeProviderError('provider_not_supported')
        if not isinstance(api_key, str) or not 8 <= len(api_key) <= 4096 or any(
                ord(char) < 33 or ord(char) > 126 for char in api_key):
            raise NativeProviderError('api_key_invalid')
        if not isinstance(model, str) or not model or len(model) > 200:
            raise NativeProviderError('model_invalid')
        return self._run(binding, 'api', {'provider': provider, 'api_key': api_key, 'model': model},
                         cancelled=cancelled, activation_lock=activation_lock)

    def _run(self, binding, action, payload=None, cancelled=None, progress=None, activation_lock=None):
        if action in ('models', 'model', 'proof'):
            binding = dict(binding)
            binding.pop('model_scope', None)
        home = self._home(binding)
        if not self.source.is_absolute() or not (self.source / 'hermes_cli' / 'auth_codex.py').is_file():
            raise NativeProviderError('native_runtime_unavailable')
        if _cancelled(cancelled):
            raise NativeProviderError('cancelled')
        worker = Path(__file__).with_name('provider_native_worker.py')
        # Deliberately do not inherit credentials, profile selectors, provider URL overrides,
        # Python injection variables, or proxy routing from the broker process.
        env = {key: os.environ[key] for key in ('PATH', 'LANG', 'LC_ALL', 'SYSTEMROOT') if key in os.environ}
        env.update(HERMES_HOME=str(home), PYTHONUNBUFFERED='1', PYTHONDONTWRITEBYTECODE='1')
        argv = [self.python, '-I', str(worker), str(self.source), str(home)]
        if isinstance(binding, dict) and binding.get('home_mode') == 'office_profile':
            argv += ['office_profile', binding['hermes_root'], binding['profile_id']]
        try:
            process = subprocess.Popen(argv,
                                       stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                       stderr=subprocess.DEVNULL, text=True, bufsize=1,
                                       env=env, cwd=str(self.source), start_new_session=True)
        except OSError:
            raise NativeProviderError('native_runtime_unavailable') from None
        lines = queue.Queue()
        max_line = 512 * 1024 if action in ('models', 'model') else 8192

        def read_lines():
            try:
                while True:
                    line = process.stdout.readline(max_line + 1)
                    if not line:
                        break
                    lines.put(line if len(line) <= max_line else None)
            finally:
                lines.put(None)

        reader = threading.Thread(target=read_lines, daemon=True)
        reader.start()
        deadline = time.monotonic() + (960 if action == 'subscription' else 30 if action in ('models', 'model') else 90)
        committed = False
        try:
            process.stdin.write(json.dumps({'action': action, **(payload or {})}) + '\n')
            process.stdin.flush()
            while True:
                if _cancelled(cancelled) and not committed:
                    raise NativeProviderError('cancelled')
                if time.monotonic() >= deadline:
                    raise NativeProviderError('provider_timeout')
                try:
                    line = lines.get(timeout=0.1)
                except queue.Empty:
                    continue
                if line is None:
                    raise NativeProviderError('native_protocol_error')
                try:
                    event = json.loads(line)
                except (ValueError, TypeError):
                    raise NativeProviderError('native_protocol_error') from None
                if not isinstance(event, dict):
                    raise NativeProviderError('native_protocol_error')
                kind = event.get('event')
                if kind == 'challenge' and action == 'subscription':
                    # URL is a fixed part of Hermes' native flow, never upstream input.
                    code = event.get('user_code')
                    interval = event.get('interval')
                    if not isinstance(code, str) or not 1 <= len(code) <= 80 or not isinstance(interval, int):
                        raise NativeProviderError('native_protocol_error')
                    if progress:
                        progress({'verification_uri': 'https://auth.openai.com/codex/device',
                                  'user_code': code, 'expires_in': 900, 'interval': max(3, min(interval, 60))})
                elif kind == 'ready' and action not in ('status', 'models', 'proof'):
                    if action == 'model' and event.get('protocol') != 'model-cas-1':
                        raise NativeProviderError('native_runtime_incompatible')
                    # Broker cancel takes this same lock. A cancel that wins prevents any save;
                    # a commit that wins is allowed to finish and must be reported as succeeded.
                    with activation_lock if activation_lock is not None else nullcontext():
                        if _cancelled(cancelled):
                            raise NativeProviderError('cancelled')
                        process.stdin.write('{"commit":true}\n')
                        process.stdin.flush()
                        committed = True
                        try:
                            final_line = lines.get(timeout=min(30, max(0.1, deadline - time.monotonic())))
                            final_event = json.loads(final_line) if final_line else {}
                        except (queue.Empty, ValueError, TypeError):
                            raise NativeProviderError('native_commit_unconfirmed') from None
                        return self._result(final_event)
                elif kind in ('result', 'error'):
                    if action not in ('status', 'models', 'proof') and kind == 'result' and not committed:
                        raise NativeProviderError('native_protocol_error')
                    return self._result(event)
                else:
                    raise NativeProviderError('native_protocol_error')
        except (BrokenPipeError, OSError):
            raise NativeProviderError('native_runtime_unavailable') from None
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=2)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=2)
            process.stdin.close()
            process.stdout.close()

    @staticmethod
    def _result(event):
        if event.get('event') == 'error':
            allowed = {'model_conflict', 'native_runtime_incompatible', 'native_runtime_unavailable', 'provider_home_not_private',
                       'provider_binding_not_isolated', 'api_key_rejected', 'catalog_unavailable', 'model_unavailable',
                       'device_code_timeout', 'codex_login_rate_limited', 'native_login_failed', 'native_save_failed'}
            code = event.get('code')
            raise NativeProviderError(code if code in allowed else 'native_provider_failed')
        if event.get('event') != 'result':
            raise NativeProviderError('native_commit_unconfirmed')
        provider = event.get('provider')
        method = event.get('method')
        status = event.get('status')
        model = event.get('model')
        if provider not in (None, 'openai-codex', 'openai', 'openrouter') or method not in (None, 'subscription', 'api_key'):
            raise NativeProviderError('native_protocol_error')
        if status not in ('configured', 'authenticated', 'credential_validated', 'not_configured', 'needs_reauthentication', 'inherited_pending'):
            raise NativeProviderError('native_protocol_error')
        result = {'provider': provider, 'method': method, 'status': status,
                'model': model[:200] if isinstance(model, str) else None,
                'inference_verified': False, 'requires_new_session': status in ('configured', 'authenticated', 'credential_validated')}
        if event.get('credential_scope') in ('own', 'inherited', 'not_configured'):
            result['credential_scope'] = event['credential_scope']
            result['inheritance_status'] = 'pending' if event.get('inheritance_status') == 'pending' else 'none'
        for field, size in [('revision', 64), ('operation_id', 32)]:
            value = event.get(field)
            if isinstance(value, str) and len(value) == size and re.fullmatch('[0-9a-f]+', value):
                result[field] = value
        if 'models' in event:
            from backend.provider_service import safe_models
            try:
                result['models'] = safe_models(event['models'])
            except ValueError:
                raise NativeProviderError('native_protocol_error') from None
        return result
