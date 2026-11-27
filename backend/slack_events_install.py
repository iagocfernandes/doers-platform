"""Private, opt-in process configuration for the Slack Events receiver.

This module deliberately knows nothing about reverse proxies or public routes.
The tenant supervisor may start the receiver only on loopback after this local
configuration passes validation.
"""
import json
import re
import stat
from pathlib import Path
from uuid import UUID

CONFIG_NAME = 'slack-events.json'
OFFICE_SOCKET = '/tenant/sockets/office/broker.sock'
LOOPBACK_HOST = '127.0.0.1'
PORT = '8662'
SLACK_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z')


def _private_config(value):
    """Validate startup metadata without importing the Office/Hermes stack."""
    if not isinstance(value, dict) or set(value) != {
            'organization_id', 'agent_id', 'app_id', 'team_id',
            'signing_secret', 'office_socket'}:
        raise ValueError()
    for field in ('organization_id', 'agent_id'):
        parsed = str(UUID(value[field]))
        if parsed != value[field]:
            raise ValueError()
    if not all(isinstance(value[field], str) and SLACK_ID.fullmatch(value[field])
               for field in ('app_id', 'team_id')):
        raise ValueError()
    secret = value['signing_secret']
    if (not isinstance(secret, str) or not 16 <= len(secret) <= 256
            or any(ord(character) < 33 or ord(character) > 126 for character in secret)):
        raise ValueError()
    if value['office_socket'] != OFFICE_SOCKET:
        raise ValueError()


def receiver_command(base, config_root, managed):
    """Return the fixed local command, or ``None`` while ingress is disabled."""
    if managed != '1':
        return None
    root = Path(config_root)
    config = root / CONFIG_NAME
    try:
        metadata = config.lstat()
        if (not stat.S_ISREG(metadata.st_mode) or stat.S_ISLNK(metadata.st_mode)
                or metadata.st_mode & 0o077):
            raise ValueError()
        value = json.loads(config.read_text(encoding='utf-8'))
        _private_config(value)
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        raise ValueError('Invalid private Slack ingress configuration') from None
    return list(base) + ['backend.slack_events_http', '--config', str(config),
                         '--host', LOOPBACK_HOST, '--port', PORT]
