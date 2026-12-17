"""Private operations for the original gateway's single pairing executor."""
import json
import os
from pathlib import Path
import re
import stat
from uuid import UUID

STATUS = 'whatsapp_native_pairing_status'
START = 'whatsapp_native_pairing_start'
CANCEL = 'whatsapp_native_pairing_cancel'
OPERATIONS = frozenset((STATUS, START, CANCEL))
MAX_BODY_BYTES = 1024
REASONS = frozenset((
    'native_maintenance_required', 'native_session_preserved', 'native_session_metadata_required', 'native_activation_pending',
    'native_activation_in_progress', 'native_activation_confirmed', 'native_activation_failed',
    'native_activation_unconfirmed', 'native_activation_unavailable',
    'native_qr_refreshing', 'native_pairing_confirming', 'native_pairing_cancelling', 'native_pairing_recovery',
    'native_passkey_required', 'native_pairing_number_mismatch', 'pending_command', 'qr_expired', 'connection_failed',
    'service_unavailable',
))
STATES = frozenset(('disconnected', 'connecting', 'qr_pending', 'expired', 'error'))

ACTIVATION_STATUS = '/var/lib/doers-whatsapp-native-activation/status.json'
ACTIVATION_PHASES = frozenset(('activating', 'connected', 'failed', 'recovery_required'))
STAGING_PREFIX = '.doers-whatsapp-pair-'
READY_PREFIX = '.doers-whatsapp-ready-'
HANDOFF_PREFIX = '.doers-whatsapp-pairing-handoff-'
CUTOVER_JOURNALS = ('.doers-whatsapp-cutover.json', '.doers-whatsapp-cutover.json.new')
ATTEMPT_TOKEN = re.compile(r'[a-f0-9]{32}')


def activation_generation(token):
    if not isinstance(token, str) or not ATTEMPT_TOKEN.fullmatch(token):
        raise ValueError('Invalid activation generation')
    return str(UUID(hex=token))


def session_identity(path, uid):
    path = Path(path)
    if any(parent.is_symlink() for parent in path.parents):
        raise ValueError('Invalid session path')
    info = path.lstat()
    if (not stat.S_ISDIR(info.st_mode) or info.st_uid != uid or
            stat.S_IMODE(info.st_mode) != 0o700):
        raise ValueError('Invalid session directory')
    return [info.st_dev, info.st_ino]


def activation_status(path):
    """Read the fixed host receipt with symlinks and untrusted writers excluded."""
    path = Path(path)
    if not path.is_absolute() or '..' in path.parts:
        raise ValueError('Invalid activation status path')
    try:
        for parent in reversed(path.parents):
            info = parent.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
                raise ValueError('Untrusted activation status directory')
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except FileNotFoundError:
        return None
    with os.fdopen(descriptor, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or
                stat.S_IMODE(info.st_mode) != 0o644 or info.st_size > 1024):
            raise ValueError('Invalid activation status metadata')
        raw = stream.read(1025)
    if len(raw) > 1024:
        raise ValueError('Invalid activation status size')
    result = json.loads(raw)
    if (not isinstance(result, dict) or type(result.get('schema')) is not int or result['schema'] != 1 or
            result.get('phase') not in ACTIVATION_PHASES):
        raise ValueError('Invalid activation status')
    activation_generation(result.get('attempt_token'))
    fields = {'schema', 'attempt_token', 'phase'}
    if result['phase'] == 'connected':
        fields.add('session_identity')
        identity = result.get('session_identity')
        if (not isinstance(identity, list) or len(identity) != 2 or
                any(type(value) is not int or value <= 0 for value in identity)):
            raise ValueError('Invalid activated session identity')
    if set(result) != fields:
        raise ValueError('Invalid activation status fields')
    return result
