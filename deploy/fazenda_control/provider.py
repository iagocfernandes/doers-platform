"""Read the active Fazenda model selected by the Doers native provider service."""

import os
from pathlib import Path
import re
import stat


PROVIDER_HOME = Path('/provider')
PROVIDER = 'openai-codex'
MODEL_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:/@+\-]{0,159}')
MAX_CONFIG_BYTES = 512 * 1024


def _read_model_config(path):
    try:
        from hermes_yaml import YAMLError, safe_load
    except ImportError:
        return None

    try:
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, 'rb') as stream:
            info = os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_CONFIG_BYTES:
                return None
            document = stream.read(MAX_CONFIG_BYTES + 1)
        if len(document) <= MAX_CONFIG_BYTES:
            return safe_load(document)
    except (OSError, ValueError, YAMLError, RecursionError):
        return None


def read_provider_config(provider_home=PROVIDER_HOME):
    """Project the only supported provider and an explicit native model selection."""
    config = _read_model_config(Path(provider_home) / 'config.yaml')
    settings = config.get('model') if isinstance(config, dict) else None
    model = None
    if isinstance(settings, dict) and settings.get('provider') == PROVIDER:
        candidate = settings.get('default')
        if isinstance(candidate, str) and MODEL_ID.fullmatch(candidate):
            model = candidate
    return {'provider': PROVIDER, 'model': model}


def provider_status(provider_home=PROVIDER_HOME):
    """Check auth file metadata without reading credentials or assuming inference."""
    home = Path(provider_home)
    config = read_provider_config(home)
    try:
        auth_present = stat.S_ISREG((home / 'auth.json').lstat().st_mode)
    except OSError:
        auth_present = False
    state = 'authorization_required'
    if auth_present:
        state = 'configured_unverified' if config['model'] else 'model_required'
    return {**config, 'state': state, 'inference_verified': False}
