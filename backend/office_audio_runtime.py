"""Private CLI bridge to Hermes' unchanged STT/TTS implementations.

Run with the optional Hermes audio environment and its source on PYTHONPATH.
The CLI is invoked by the native agent, never by the public HTTP process.
"""
import os
import sys

# UUID itself imports platform on Python 3.12, so remove this directory
# before importing any other standard-library modules. backend/platform.py
# must never shadow Python's platform module during direct CLI execution.
_HELPER_DIRECTORY = os.path.realpath(os.path.dirname(__file__))
sys.path[:] = [entry for entry in sys.path
               if os.path.realpath(entry or os.curdir) != _HELPER_DIRECTORY]

import argparse
import contextlib
import io
import json
from pathlib import Path
import re
import stat
import tempfile
from uuid import UUID


AUDIO_EXTENSIONS = {'.mp3', '.mp4', '.m4a', '.wav', '.webm', '.ogg', '.oga', '.opus', '.aac', '.flac'}
MEDIA_ROOT = '/srv/doers/platform/office/media'
HERMES_HOME = '/srv/doers/steve'
HERMES_SOURCE = '/srv/doers/steve-runtime/source'
OPERATOR_CONFIG = '/srv/doers/platform/config/office-actions.json'


def approved_tts_provider(provider):
    if provider is None:
        return None
    if provider != 'edge':
        raise ValueError('invalid_audio_provider')
    with open(OPERATOR_CONFIG, encoding='utf-8') as handle:
        if json.load(handle).get('audio_tts_provider') != provider:
            raise ValueError('invalid_audio_provider')
    return provider


@contextlib.contextmanager
def edge_voice_context():
    """A voice-only native configuration; never edit the agent's profile."""
    from hermes_cli.config import atomic_config_write, load_config
    from hermes_cli.web_server_profiles import _config_profile_scope
    from hermes_constants import set_hermes_home_override, reset_hermes_home_override
    configured = load_config().get('tts') or {}
    edge = configured.get('edge') or {}
    public = {key: edge[key] for key in ('voice', 'rate', 'volume', 'pitch')
              if isinstance(edge.get(key), str)}
    with tempfile.TemporaryDirectory(prefix='doers-office-tts-') as temporary:
        atomic_config_write(Path(temporary) / 'config.yaml', {'tts': {'provider': 'edge', 'edge': public}})
        token = set_hermes_home_override(temporary)
        try:
            with _config_profile_scope(None):
                yield
        finally:
            reset_hermes_home_override(token)


def private_audio_path(value, root, direction, *, must_exist):
    """Accept one regular audio file inside a canonical run's inbox/outbox."""
    path, root = Path(value), Path(root)
    if not path.is_absolute() or not root.is_absolute() or '..' in path.parts or '..' in root.parts:
        raise ValueError('invalid_audio_path')
    for component in (root, *root.parents, path, *path.parents):
        if component.is_symlink():
            raise ValueError('invalid_audio_path')
    try:
        parts = path.relative_to(root).parts
        if len(parts) != 3 or str(UUID(parts[0])) != parts[0] or parts[1] != direction:
            raise ValueError('invalid_audio_path')
    except (ValueError, IndexError):
        raise ValueError('invalid_audio_path') from None
    if path.suffix.lower() not in AUDIO_EXTENSIONS or not path.parent.is_dir():
        raise ValueError('invalid_audio_path')
    if path.exists():
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 20 * 1024 * 1024:
            raise ValueError('invalid_audio_path')
        if not must_exist:
            raise ValueError('audio_output_exists')
    elif must_exist:
        raise ValueError('audio_input_missing')
    return path


def native_audio(operation, *, profile, media_root, hermes_home, hermes_source=HERMES_SOURCE, path=None, text=None, output=None, provider=None):
    if not re.fullmatch(r'[a-z0-9][a-z0-9_-]{0,63}', profile):
        raise ValueError('invalid_audio_profile')
    home = Path(hermes_home) if profile == 'default' else Path(hermes_home) / 'profiles' / profile
    if not home.is_dir() or any(part.is_symlink() for part in (home, *home.parents)):
        raise ValueError('invalid_audio_profile')
    if operation == 'transcribe':
        source = private_audio_path(path, media_root, 'inbox', must_exist=True)
    else:
        target = private_audio_path(output, media_root, 'outbox', must_exist=False)
        if not isinstance(text, str) or not text.strip():
            raise ValueError('audio_text_required')
        provider = approved_tts_provider(provider)
    # This is a fresh, single-profile CLI process: bind its launch home before
    # importing Hermes, then let the official scope resolve config and secrets.
    os.environ['HERMES_HOME'] = str(home)
    # Share downloaded public model weights across Office profiles. The
    # deployment prepares this cache for the native gateway's service user.
    os.environ['HF_HOME'] = str(Path(hermes_home) / 'cache' / 'office-audio-models')
    source_root = Path(hermes_source)
    if not source_root.is_absolute() or not (source_root / 'tools' / 'transcription_tools.py').is_file():
        raise ValueError('invalid_audio_runtime')
    sys.path.insert(0, str(source_root))
    from hermes_cli.web_server_profiles import _config_profile_scope
    with _config_profile_scope(None):
        if operation == 'transcribe':
            from tools.voice_mode import transcribe_recording
            return transcribe_recording(str(source))
        from tools.tts_tool import text_to_speech_tool
        # Hermes deliberately ignores provider= when its configured provider
        # differs. The operator-approved Office choice uses an ephemeral native
        # config instead, retaining Hermes' full chunking and delivery pipeline.
        with edge_voice_context() if provider == 'edge' else contextlib.nullcontext():
            result = text_to_speech_tool(text, output_path=str(target), provider=provider)
        result = json.loads(result) if isinstance(result, str) else result
    if result.get('success'):
        paths = result.get('file_paths') or [result.get('file_path')]
        for produced in paths:
            checked = private_audio_path(produced, media_root, 'outbox', must_exist=True)
            if checked.parent != target.parent:
                raise ValueError('invalid_audio_output')
            checked.chmod(0o640)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description='Use native Hermes audio for private Office attachments')
    parser.add_argument('--profile', default='default')
    parser.add_argument('--media-root', default=MEDIA_ROOT)
    parser.add_argument('--hermes-home', default=HERMES_HOME)
    parser.add_argument('--hermes-source', default=HERMES_SOURCE)
    commands = parser.add_subparsers(dest='operation', required=True)
    commands.add_parser('transcribe').add_argument('path')
    speak = commands.add_parser('speak')
    speak.add_argument('--text', required=True)
    speak.add_argument('--output', required=True)
    speak.add_argument('--provider', choices=['edge'])
    args = vars(parser.parse_args(argv))
    try:
        # Native provider diagnostics belong to their own logs; only the
        # bounded result envelope may enter the terminal/agent transcript.
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            result = native_audio(**args)
        if not result.get('success'):
            # Provider errors can include URLs or credentials. The CLI does not
            # copy those into the agent transcript or its eventual public reply.
            result = {'success': False, 'error': 'native_audio_failed'}
    except ValueError as exc:
        result = {'success': False, 'error': str(exc) if str(exc).startswith(('invalid_audio_', 'audio_')) else 'native_audio_failed'}
    except Exception:
        result = {'success': False, 'error': 'native_audio_unavailable'}
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get('success') else 1


if __name__ == '__main__':
    raise SystemExit(main())
