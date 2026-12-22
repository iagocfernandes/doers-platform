"""Private subprocess protocol for the installed Hermes native authentication flow.

Run by provider_native, never as an HTTP endpoint. stdin contains secrets; stdout
contains ONLY fixed-schema public events. Native output and tracebacks are discarded.
"""
from contextlib import contextmanager
import hashlib
import secrets
import json
import os
from pathlib import Path
import re
import sys
import urllib.error
import urllib.request

# The adapter runs this file with python -I. Import only from the trusted
# application tree, then restore isolation before importing native modules.
if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from backend.profile_config_lock import profile_config_lock
finally:
    if __name__ == '__main__':
        sys.path.pop(0)

ENDPOINTS = {
    'openai': ('https://api.openai.com/v1', 'OPENAI_API_KEY'),
    'openrouter': ('https://openrouter.ai/api/v1', 'OPENROUTER_API_KEY'),
}


class WorkerError(Exception):
    def __init__(self, code):
        self.code = code


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _get_json(url, api_key):
    # Ignore ambient proxy configuration and never forward Authorization on redirects.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
    request = urllib.request.Request(url, headers={'Authorization': 'Bearer ' + api_key,
                                                  'Accept': 'application/json'})
    try:
        with opener.open(request, timeout=15) as response:
            raw = response.read(2 * 1024 * 1024 + 1)
            if len(raw) > 2 * 1024 * 1024:
                raise WorkerError('catalog_unavailable')
            return json.loads(raw)
    except urllib.error.HTTPError as exc:
        raise WorkerError('api_key_rejected' if exc.code in (401, 403) else 'catalog_unavailable') from None
    except (OSError, ValueError, urllib.error.URLError):
        raise WorkerError('catalog_unavailable') from None


def validate_api(provider, api_key, model, fetch=None):
    fetch = fetch or _get_json
    if provider not in ENDPOINTS or not isinstance(api_key, str) or not 8 <= len(api_key) <= 4096 or any(
            ord(char) < 33 or ord(char) > 126 for char in api_key):
        raise WorkerError('api_key_rejected')
    base, _ = ENDPOINTS[provider]
    if provider == 'openrouter':
        identity = fetch(base + '/key', api_key)
        if not isinstance(identity, dict) or not isinstance(identity.get('data'), dict):
            raise WorkerError('api_key_rejected')
    catalog = fetch(base + '/models', api_key)
    rows = catalog.get('data') if isinstance(catalog, dict) else None
    if not isinstance(rows, list):
        raise WorkerError('catalog_unavailable')
    if not isinstance(model, str) or not 1 <= len(model) <= 200 or not any(
            isinstance(row, dict) and row.get('id') == model for row in rows):
        raise WorkerError('model_unavailable')
    return base


def _read_own_auth(home):
    path = home / 'auth.json'
    if not path.exists():
        return {}
    with path.open('rb') as stream:
        raw = stream.read(2 * 1024 * 1024 + 1)
    if len(raw) > 2 * 1024 * 1024:
        raise WorkerError('native_runtime_incompatible')
    data = json.loads(raw)
    if not isinstance(data, dict):
        raise WorkerError('native_runtime_incompatible')
    return data


def status(home, auth, config, office_profile=None):
    # Read only this binding's store; never call runtime resolution, token refresh,
    # external CLI discovery, or helpers that can repair malformed auth files.
    cfg = config.read_raw_config_readonly()
    model_cfg = cfg.get('model', {})
    model_cfg = model_cfg if isinstance(model_cfg, dict) else {}
    provider = model_cfg.get('provider')
    provider = provider if provider in ('openai-codex', 'openai', 'openrouter') else None
    model = model_cfg.get('default')
    model = model if isinstance(model, str) and re.fullmatch(r'[A-Za-z0-9_.:/@+-]{1,200}', model) else None
    state = 'not_configured'
    if provider == 'openai-codex':
        providers = _read_own_auth(home).get('providers', {})
        entry = providers.get(provider, {}) if isinstance(providers, dict) else {}
        tokens = entry.get('tokens', {}) if isinstance(entry, dict) else {}
        if isinstance(tokens, dict) and tokens.get('access_token') and tokens.get('refresh_token'):
            state = 'needs_reauthentication' if auth._codex_access_token_is_expiring(
                tokens['access_token'], 0) else 'configured'
    elif provider in ENDPOINTS:
        # load_env reads the active Hermes .env only. The child inherited no API keys.
        state = 'configured' if config.load_env().get(ENDPOINTS[provider][1]) else 'not_configured'
    result = {'event': 'result', 'provider': provider,
            'method': 'subscription' if provider == 'openai-codex' else 'api_key' if provider else None,
            'status': state, 'model': model}
    if office_profile is not None:
        own = state in ('configured', 'needs_reauthentication')
        result['credential_scope'] = 'own' if own else 'inherited' if office_profile != 'default' and provider else 'not_configured'
        result['inheritance_status'] = 'pending' if not own and office_profile != 'default' else 'none'
        if provider and not own and office_profile != 'default':
            # Native root fallback may apply, but no root credentials are read, refreshed,
            # copied or claimed authenticated by this status projection.
            result['status'] = 'inherited_pending'
    return result


def _disable_external_adoption(config, office_profile=None):
    cfg = config.read_raw_config_readonly()
    auth_cfg = cfg.get('auth')
    auth_cfg = dict(auth_cfg) if isinstance(auth_cfg, dict) else {}
    auth_cfg['adopt_external_logins'] = False
    cfg['auth'] = auth_cfg
    # Invalidate old tabs before even a partial credential rotation.
    cfg['doers_model_generation'] = secrets.token_hex(16)
    if office_profile is not None:
        # Connecting this Office identity selects this provider explicitly. Never retain
        # another paid-provider chain implicitly from an older profile configuration.
        cfg['fallback_providers'] = []
        cfg['fallback_model'] = None
    config.atomic_config_replace(config.get_config_path(), cfg)


def _select_provider(auth, config, provider, base, model=None):
    auth._update_config_for_provider(provider, base, clear_default=True)
    if model:
        cfg = config.read_raw_config_readonly()
        cfg['model']['default'] = model
        config.atomic_config_replace(config.get_config_path(), cfg)


def model_catalog(home, auth, config, office_profile=None):
    """Use this profile's credential only; listing never refreshes or adopts auth."""
    result = status(home, auth, config, office_profile=office_profile)
    if result['status'] != 'configured':
        raise WorkerError('catalog_unavailable')
    provider = result['provider']
    if provider == 'openai-codex':
        # Use the live native picker fetcher. Its broader public wrapper can read
        # ~/.codex caches/config on failure, which are outside this profile's scope.
        from hermes_cli.codex_models import _fetch_models_from_api
        token = _read_own_auth(home)['providers'][provider]['tokens']['access_token']
        identifiers = _fetch_models_from_api(access_token=token, base_url=auth.DEFAULT_CODEX_BASE_URL)
    else:
        base, env_name = ENDPOINTS[provider]
        catalog = _get_json(base + '/models', config.load_env()[env_name])
        rows = catalog.get('data') if isinstance(catalog, dict) else None
        if not isinstance(rows, list):
            raise WorkerError('catalog_unavailable')
        identifiers = [row.get('id') for row in rows if isinstance(row, dict)]
    if not isinstance(identifiers, list):
        raise WorkerError('catalog_unavailable')
    identifiers = sorted({value for value in identifiers if isinstance(value, str) and
                          re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._:/@+\-]{0,159}', value)})
    if not identifiers or len(identifiers) > 2000:
        raise WorkerError('catalog_unavailable')
    return dict(result, models=[{'id': value, 'name': value} for value in identifiers])


@contextmanager
def _commit(home, config, emit, wait_commit):
    # Network/catalog work is done. Wait before ready so that the parent
    # reauthorizes after contention, not before it.
    with profile_config_lock(home):
        emit({'event': 'ready'})
        approved = wait_commit()
        if approved and (Path(config.get_config_path()) != home / 'config.yaml' or
                         (home / 'config.yaml').is_symlink()):
            raise WorkerError('provider_binding_not_isolated')
        yield approved


def revision(home, cfg, scope=''):
    model = cfg.get('model', {})
    identity = [scope, str(home), cfg.get('doers_model_generation'),
                model.get('provider'), model.get('default')]
    return hashlib.sha256(json.dumps(identity).encode()).hexdigest()


def _model(request, home, auth, config, emit, wait_commit, office_profile):
    scope = request.get('scope', '')
    with profile_config_lock(home):
        path = home / 'config.yaml'
        if Path(config.get_config_path()) != path or path.is_symlink():
            raise WorkerError('provider_binding_not_isolated')
        cfg = config.read_raw_config_readonly()
        current = revision(home, cfg, scope)
        action = request['action']
        if action == 'proof':
            result = status(home, auth, config, office_profile)
            emit(dict(result, revision=current, operation_id=cfg.get('doers_model_generation')))
            return
        if action == 'model' and request.get('revision') != current:
            raise WorkerError('model_conflict')
        result = model_catalog(home, auth, config, office_profile)
        if action == 'models':
            emit(dict(result, revision=current))
            return
        model = request.get('model')
        generation = request.get('operation_id')
        if not isinstance(generation, str) or not re.fullmatch('[0-9a-f]{32}', generation):
            raise WorkerError('native_runtime_incompatible')
        if not any(row['id'] == model for row in result['models']):
            raise WorkerError('model_unavailable')
        emit({'event': 'ready', 'protocol': 'model-cas-1'})
        if not wait_commit():
            return
        if config.read_raw_config_readonly() != cfg or path.is_symlink():
            raise WorkerError('model_conflict')
        cfg['model'] = dict(cfg['model'], default=model)
        cfg['doers_model_generation'] = generation
        config.atomic_config_replace(path, cfg)
        emit(dict(result, model=model, operation_id=generation, revision=revision(home, cfg, scope)))


def execute(request, home, auth, config, codex, emit, wait_commit, office_profile=None):
    action = request.get('action')
    if action == 'status':
        emit(status(home, auth, config, office_profile=office_profile))
        return
    if action in ('models', 'model', 'proof'):
        return _model(request, home, auth, config, emit, wait_commit, office_profile)
    if action == 'subscription':
        original_request = codex._codex_request_device_code

        def request_device_code(*args, **kwargs):
            challenge = original_request(*args, **kwargs)
            code, interval = challenge.get('user_code'), challenge.get('interval')
            if not isinstance(code, str) or not re.fullmatch(r'[A-Za-z0-9-]{1,80}', code):
                raise WorkerError('native_runtime_incompatible')
            if not isinstance(interval, int):
                raise WorkerError('native_runtime_incompatible')
            emit({'event': 'challenge', 'user_code': code, 'interval': interval})
            return challenge

        codex._codex_request_device_code = request_device_code
        try:
            # This IS Hermes' supported native flow, including its own registered
            # client, endpoints, retries and token exchange. No cloned OAuth client.
            credentials = codex._codex_device_code_login()
        finally:
            codex._codex_request_device_code = original_request
        tokens = credentials.get('tokens', {})
        if not isinstance(tokens, dict) or not tokens.get('access_token') or not tokens.get('refresh_token'):
            raise WorkerError('native_login_failed')
        with _commit(home, config, emit, wait_commit) as approved:
            if not approved:
                return
            _disable_external_adoption(config, office_profile=office_profile)
            if office_profile is not None:
                # A NEW login belongs to this profile. Never rotate/write through a root grant.
                auth._save_codex_tokens(tokens, credentials.get('last_refresh'), write_through=False)
            else:
                auth._save_codex_tokens(tokens, credentials.get('last_refresh'))
            _select_provider(auth, config, 'openai-codex', auth.DEFAULT_CODEX_BASE_URL)
        result = {'event': 'result', 'provider': 'openai-codex', 'method': 'subscription',
                  'status': 'authenticated', 'model': None}
        if office_profile is not None:
            result.update(credential_scope='own', inheritance_status='none')
        emit(result)
        return
    if action == 'api':
        provider, key, model = request.get('provider'), request.get('api_key'), request.get('model')
        base = validate_api(provider, key, model)
        with _commit(home, config, emit, wait_commit) as approved:
            if not approved:
                return
            _disable_external_adoption(config, office_profile=office_profile)
            config.save_env_value_secure(ENDPOINTS[provider][1], key)
            env_path = config.get_env_path()
            if env_path.is_file():
                env_path.chmod(0o600)
            _select_provider(auth, config, provider, base, model)
        result = {'event': 'result', 'provider': provider, 'method': 'api_key',
                  'status': 'credential_validated', 'model': model}
        if office_profile is not None:
            result.update(credential_scope='own', inheritance_status='none')
        emit(result)
        return
    raise WorkerError('native_runtime_incompatible')


def main():
    # Retain a private public-event descriptor; discard all third-party output at
    # the fd level before importing Hermes, including logs and uncaught tracebacks.
    protocol = os.fdopen(os.dup(sys.stdout.fileno()), 'w', buffering=1)
    with open(os.devnull, 'w') as sink:
        os.dup2(sink.fileno(), 1)
        os.dup2(sink.fileno(), 2)
    os.umask(0o077)

    def emit(event):
        protocol.write(json.dumps(event, separators=(',', ':')) + '\n')
        protocol.flush()

    def wait_commit():
        try:
            return json.loads(sys.stdin.readline(100)).get('commit') is True
        except (ValueError, AttributeError):
            return False

    phase = 'native_runtime_unavailable'
    try:
        source, home = Path(sys.argv[1]), Path(sys.argv[2])
        office_profile, office_root = None, None
        if len(sys.argv) == 6 and sys.argv[3] == 'office_profile':
            office_root, office_profile = Path(sys.argv[4]), sys.argv[5]
            if (not office_root.is_absolute() or office_root != office_root.resolve() or
                    not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', office_profile) or
                    home != (office_root if office_profile == 'default' else office_root / 'profiles' / office_profile) or
                    not home.is_dir() or home.is_symlink() or (office_root / 'profiles').is_symlink()):
                raise WorkerError('provider_binding_not_isolated')
        elif len(sys.argv) != 3:
            raise WorkerError('provider_binding_not_isolated')
        if home != home.resolve() or (office_profile is None and 'profiles' in home.parts) or os.environ.get('HERMES_HOME') != str(home):
            raise WorkerError('provider_binding_not_isolated')
        # Only the parent-selected trusted checkout is added, never an agent workspace.
        sys.path.insert(0, str(source))
        import hermes_constants
        if hermes_constants.get_hermes_home().resolve() != home or hermes_constants.get_default_hermes_root().resolve() != (office_root or home):
            raise WorkerError('provider_binding_not_isolated')
        from hermes_cli import auth, config, auth_codex
        phase = 'native_runtime_incompatible'
        for module, names in ((auth, ('_save_codex_tokens', '_update_config_for_provider')),
                              (config, ('save_env_value_secure', 'read_raw_config_readonly', 'atomic_config_replace')),
                              (auth_codex, ('_codex_device_code_login', '_codex_request_device_code'))):
            if not all(callable(getattr(module, name, None)) for name in names):
                raise WorkerError('native_runtime_incompatible')
        request = json.loads(sys.stdin.readline(16384))
        action = request.get('action')
        phase = ('native_login_failed' if action == 'subscription' else
                 'native_runtime_incompatible' if action in ('status', 'models') else 'native_save_failed')
        if action not in ('status', 'models'):
            home.mkdir(mode=0o700, parents=True, exist_ok=True)
            if home.stat().st_uid != os.geteuid() or home.stat().st_mode & (0o022 if office_profile is not None else 0o077):
                raise WorkerError('provider_home_not_private')
        if office_profile is not None:
            # Context-local secret isolation prevents publishing a profile's credential into
            # a shared process mapping; this helper remains a fresh private subprocess.
            from agent.secret_scope import (set_multiplex_context, reset_multiplex_context,
                set_secret_scope, reset_secret_scope, build_profile_secret_scope)
            multiplex = set_multiplex_context(True)
            scope = set_secret_scope(build_profile_secret_scope(home), profile_home=str(home))
            try:
                execute(request, home, auth, config, auth_codex, emit, wait_commit, office_profile=office_profile)
            finally:
                reset_secret_scope(scope)
                reset_multiplex_context(multiplex)
        else:
            execute(request, home, auth, config, auth_codex, emit, wait_commit)
    except WorkerError as exc:
        emit({'event': 'error', 'code': exc.code})
    except BaseException as exc:
        # Never expose upstream messages, response bodies, auth data or tracebacks.
        code = getattr(exc, 'code', None)
        emit({'event': 'error', 'code': code if code in ('device_code_timeout', 'codex_login_rate_limited') else phase})


if __name__ == '__main__':
    main()
