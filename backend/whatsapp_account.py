"""Read the phone identity of an already verified Baileys session."""
import json
import os
from pathlib import Path
import re
import stat


_PHONE = re.compile(r'\+[1-9][0-9]{6,14}')
_PHONE_JID = re.compile(r'([1-9][0-9]{6,14})(?::[0-9]+)?@s\.whatsapp\.net')
_MAX_CREDENTIAL_BYTES = 32_768


def verified_number(value):
    return value if isinstance(value, str) and _PHONE.fullmatch(value) else None


def paired_number(session, *, uid=None):
    """Use only the phone JID, never a linked ID or any key material."""
    uid = os.geteuid() if uid is None else uid
    credentials = Path(session) / 'creds.json'
    try:
        if any(parent.is_symlink() for parent in credentials.parents):
            return None
        descriptor = os.open(credentials, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        with os.fdopen(descriptor, 'rb') as stream:
            info = os.fstat(stream.fileno())
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != uid or info.st_mode & 0o077 or
                    info.st_size > _MAX_CREDENTIAL_BYTES):
                return None
            raw = stream.read(_MAX_CREDENTIAL_BYTES + 1)
        if len(raw) > _MAX_CREDENTIAL_BYTES:
            return None
        identity = json.loads(raw).get('me')
        jid = identity.get('id') if isinstance(identity, dict) else None
    except (OSError, ValueError, AttributeError, RecursionError):
        return None
    match = _PHONE_JID.fullmatch(jid) if isinstance(jid, str) else None
    return '+' + match.group(1) if match else None
