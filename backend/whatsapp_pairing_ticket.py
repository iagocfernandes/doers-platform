"""One owner authorization for the original Steve's root activation worker."""
import base64
import binascii
import ctypes
import hmac
import json
import os
from pathlib import Path
import re
import stat
import sys
import time
from uuid import UUID, uuid4


HOST_TICKET_KEY = '/etc/doers/whatsapp-native-activation/owner-ticket.key'
PANEL_TICKET_KEY = '/run/secrets/doers-whatsapp-owner-ticket'
KEY_BYTES = 32
TICKET_START_SECONDS = 30
TICKET_CONFIRM_SECONDS = 150
MAX_TICKET_BYTES = 1024
_CLOCK_SKEW = 5
_PR_GET_DUMPABLE = 3
_PR_SET_DUMPABLE = 4
_DOMAIN = b'doers.whatsapp.native-pairing.owner.v1\0'
_FIELDS = {'organization_id', 'agent_id', 'profile_id', 'actor_id', 'idempotency_key', 'nonce', 'issued_at'}
_WIRE = re.compile(r'v1\.([A-Za-z0-9_-]+)\.([a-f0-9]{64})')


def protect_process_from_same_uid():
    """Keep the mounted key and open state files out of same-UID /proc access."""
    if sys.platform != 'linux':
        raise ValueError('Native pairing requires Linux process protection')
    prctl = ctypes.CDLL(None, use_errno=True).prctl
    prctl.argtypes = [ctypes.c_int, *(ctypes.c_ulong,) * 4]
    prctl.restype = ctypes.c_int
    if prctl(_PR_SET_DUMPABLE, 0, 0, 0, 0) != 0 or prctl(_PR_GET_DUMPABLE, 0, 0, 0, 0) != 0:
        raise OSError('Native pairing process protection is unavailable')


def _key_metadata(path, *, host):
    path = Path(path)
    if not path.is_absolute() or '..' in path.parts:
        raise ValueError('Invalid ticket key path')
    for parent in reversed(path.parents):
        info = parent.lstat()
        if (not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022 or
                host and parent == path.parent and (info.st_gid != 0 or stat.S_IMODE(info.st_mode) != 0o700)):
            raise ValueError('Invalid ticket key directory')
    return path


def _load_key(path, *, host):
    path = _key_metadata(path, host=host)
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, 'rb') as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_nlink != 1 or
                info.st_gid in (0, 987) or stat.S_IMODE(info.st_mode) != 0o440 or info.st_size != KEY_BYTES or
                not host and info.st_gid not in os.getgroups()):
            raise ValueError('Invalid ticket key metadata')
        secret = stream.read(KEY_BYTES + 1)
    if len(secret) != KEY_BYTES:
        raise ValueError('Invalid ticket key length')
    return secret


def load_host_secret(path=HOST_TICKET_KEY):
    return _load_key(path, host=True)


def load_panel_secret(path=PANEL_TICKET_KEY):
    protect_process_from_same_uid()
    return _load_key(path, host=False)


def _canonical(claims):
    return json.dumps(claims, separators=(',', ':'), sort_keys=True).encode('ascii')


def _validate_claims(claims):
    if (not isinstance(claims, dict) or set(claims) != _FIELDS or claims['profile_id'] != 'default' or
            type(claims['issued_at']) is not int or claims['issued_at'] <= 0 or
            not isinstance(claims['nonce'], str)):
        raise ValueError('Invalid owner ticket claims')
    nonce = UUID(hex=claims['nonce'])
    if nonce.version != 4 or nonce.hex != claims['nonce']:
        raise ValueError('Invalid owner ticket generation')
    for field in ('organization_id', 'agent_id', 'actor_id', 'idempotency_key'):
        value = claims[field]
        if not isinstance(value, str) or str(UUID(value)) != value:
            raise ValueError('Invalid owner ticket identity')


def _parse(ticket):
    if not isinstance(ticket, str) or len(ticket) > MAX_TICKET_BYTES or (match := _WIRE.fullmatch(ticket)) is None:
        raise ValueError('Invalid owner ticket')
    payload, signature = match.groups()
    try:
        raw = base64.urlsafe_b64decode(payload + '=' * (-len(payload) % 4))
        claims = json.loads(raw)
        _validate_claims(claims)
        if raw != _canonical(claims) or payload != base64.urlsafe_b64encode(raw).decode('ascii').rstrip('='):
            raise ValueError('Invalid owner ticket encoding')
    except (binascii.Error, TypeError, ValueError, AttributeError, RecursionError):
        raise ValueError('Invalid owner ticket claims') from None
    return claims, raw, signature


def _signature(secret, raw):
    if not isinstance(secret, bytes) or len(secret) != KEY_BYTES:
        raise ValueError('Invalid ticket key')
    return hmac.digest(secret, _DOMAIN + raw, 'sha256').hex()


def issue_ticket(secret, scope, actor_id, idempotency_key, *, now=None):
    claims = dict(zip(('organization_id', 'agent_id', 'profile_id'), scope), actor_id=actor_id,
                  idempotency_key=idempotency_key, nonce=uuid4().hex,
                  issued_at=int(time.time() if now is None else now))
    _validate_claims(claims)
    raw = _canonical(claims)
    payload = base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=')
    return 'v1.' + payload + '.' + _signature(secret, raw)


def _scope(claims):
    return tuple(claims[key] for key in ('organization_id', 'agent_id', 'profile_id'))


def inspect_start_ticket(ticket, scope, actor_id, idempotency_key, *, started_at):
    """Check the private wire context without distributing the HMAC key."""
    claims, _, _ = _parse(ticket)
    if (_scope(claims) != scope or claims['actor_id'] != actor_id or claims['idempotency_key'] != idempotency_key or
            not -_CLOCK_SKEW <= started_at - claims['issued_at'] <= TICKET_START_SECONDS):
        raise ValueError('Owner ticket does not match the start request')
    return claims['nonce']


def verify_ticket(ticket, secret, scope, *, attempt_token, attempt_started_at, confirmed_at):
    """Validate a root handoff before any stop or cutover is authorized."""
    claims, raw, signature = _parse(ticket)
    issued_at = claims['issued_at']
    if (not hmac.compare_digest(signature, _signature(secret, raw)) or _scope(claims) != scope or
            claims['nonce'] != attempt_token or type(attempt_started_at) is not int or type(confirmed_at) is not int or
            not -_CLOCK_SKEW <= attempt_started_at - issued_at <= TICKET_START_SECONDS or
            not attempt_started_at <= confirmed_at <= issued_at + TICKET_CONFIRM_SECONDS):
        raise ValueError('Invalid owner authorization for this handoff')
    return claims
