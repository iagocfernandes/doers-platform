"""Fixed Slack thread delivery through one effective Composio account.

The browser and Slack event payload never select an endpoint or connected account.
Office supplies an already-authorized destination and a durable idempotency key;
the tenant integration broker revalidates the account before the fixed Slack call.
"""
import re
import sqlite3
from uuid import UUID

from backend import integration_capabilities as access
from backend.operations import BrokerError, OperationClient


CHAT_POST_MESSAGE_ENDPOINT = 'https://slack.com/api/chat.postMessage'
SLACK_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._:-]{0,127}\Z')
SLACK_TS = re.compile(r'[0-9]{1,16}\.[0-9]{1,9}\Z')
PROFILE_ID = re.compile(r'[a-z0-9][a-z0-9_-]{0,63}\Z')
MAX_TEXT = 4000


def _uuid(value):
    try:
        canonical = str(UUID(value))
    except (ValueError, TypeError, AttributeError):
        return None
    return canonical if canonical == value else None


def _slack_id(value):
    return isinstance(value, str) and SLACK_ID.fullmatch(value) is not None


def _message(team_id, channel_id, thread_ts, text):
    if (not _slack_id(team_id) or not _slack_id(channel_id)
            or not isinstance(thread_ts, str) or SLACK_TS.fullmatch(thread_ts) is None
            or not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT
            or any(ord(character) < 32 and character not in '\n\r\t' for character in text)):
        raise BrokerError('invalid_change', 400)
    return {'team_id': team_id, 'channel_id': channel_id,
            'thread_ts': thread_ts, 'text': text}


def composio_slack_post_message(proxy, account_id, user_id, *, team_id,
                                channel_id, thread_ts, text):
    """Call only Slack ``chat.postMessage`` and project its delivery receipt."""
    message = _message(team_id, channel_id, thread_ts, text)
    response = proxy('POST', '/tools/execute/proxy', {
        'connected_account_id': account_id,
        'user_id': user_id,
        'endpoint': CHAT_POST_MESSAGE_ENDPOINT,
        'method': 'POST',
        'body': {
            'channel': message['channel_id'],
            'thread_ts': message['thread_ts'],
            'text': message['text'],
            'reply_broadcast': False,
        },
    })
    if not isinstance(response, dict) or type(response.get('status')) is not int:
        raise BrokerError('integration_response_invalid', 503)
    if response['status'] in (401, 403):
        raise BrokerError('integration_authorization_required', 409)
    if response['status'] in (400, 404, 409, 422):
        raise BrokerError('slack_message_rejected', 400)
    data = response.get('data')
    if response['status'] != 200 or not isinstance(data, dict):
        raise BrokerError('integration_response_invalid', 503)
    if data.get('ok') is not True:
        error = data.get('error')
        if error in ('not_authed', 'invalid_auth', 'token_revoked', 'account_inactive'):
            raise BrokerError('integration_authorization_required', 409)
        if error in ('channel_not_found', 'not_in_channel', 'is_archived'):
            raise BrokerError('integration_access_denied', 403)
        raise BrokerError('integration_response_invalid', 503)
    if data.get('channel') != message['channel_id']:
        raise BrokerError('integration_response_invalid', 503)
    timestamp = data.get('ts')
    if not isinstance(timestamp, str) or SLACK_TS.fullmatch(timestamp) is None:
        raise BrokerError('integration_response_invalid', 503)
    return {'ts': timestamp}


def office_delivery_proof(database_uri, scope, account_ref, idempotency_key,
                          *, team_id, channel_id, thread_ts, text):
    """Read the exact one-shot command reserved by Office before provider I/O."""
    if (database_uri is None or not isinstance(scope, (tuple, list)) or len(scope) != 4
            or any(_uuid(value) is None for value in scope[:3])
            or not isinstance(scope[3], str) or PROFILE_ID.fullmatch(scope[3]) is None
            or not isinstance(account_ref, str) or access.ACCOUNT_REF.fullmatch(account_ref) is None
            or _uuid(idempotency_key) is None):
        raise BrokerError('integration_unavailable', 503)
    message = _message(team_id, channel_id, thread_ts, text)
    db = None
    try:
        db = sqlite3.connect(database_uri, uri=True, timeout=0.5)
        db.row_factory = sqlite3.Row
        row = db.execute('''SELECT slack_user_id FROM office_slack_events
            WHERE organization=? AND agent=? AND actor=? AND profile=?
              AND account_ref=? AND delivery_key=? AND team_id=? AND channel_id=?
              AND thread_ts=? AND response_text=? AND status='sending' ''',
            (*scope, account_ref, idempotency_key, message['team_id'],
             message['channel_id'], message['thread_ts'], message['text'])).fetchone()
    except sqlite3.Error:
        raise BrokerError('integration_unavailable', 503) from None
    finally:
        if db is not None:
            db.close()
    if row is None or not _slack_id(row['slack_user_id']):
        raise BrokerError('integration_access_denied', 403)
    return {'slack_user_id': row['slack_user_id']}


class ComposioSlackTransport:
    """Office transport pinned to one actor, profile, account and Slack team."""

    def __init__(self, scope, account_ref, team_id, socket_path=None, *, client=None):
        if (not isinstance(scope, (tuple, list)) or len(scope) != 4
                or _uuid(scope[0]) is None or _uuid(scope[1]) is None
                or _uuid(scope[2]) is None or not isinstance(scope[3], str)
                or PROFILE_ID.fullmatch(scope[3]) is None
                or not isinstance(account_ref, str)
                or access.ACCOUNT_REF.fullmatch(account_ref) is None
                or not _slack_id(team_id)
                or (client is None) == (socket_path is None)
                or socket_path is not None and (not isinstance(socket_path, str)
                    or not socket_path.startswith('/') or len(socket_path) > 4096)):
            raise ValueError('Invalid Composio Slack transport')
        self.organization_id, self.agent_id, self.actor_id, self.profile_id = tuple(scope)
        self.account_ref, self.team_id = account_ref, team_id
        self.client = client if client is not None else OperationClient(socket_path)
        if not callable(getattr(self.client, 'request', None)):
            raise ValueError('Invalid Composio Slack transport')

    def post_message(self, *, team_id, channel_id, thread_ts, text, idempotency_key):
        message = _message(team_id, channel_id, thread_ts, text)
        if team_id != self.team_id or _uuid(idempotency_key) is None:
            raise BrokerError('integration_access_denied', 403)
        result = self.client.request(
            access.SLACK_POST_MESSAGE_OPERATION,
            self.organization_id, self.agent_id,
            profile_id=self.profile_id, actor_id=self.actor_id,
            idempotency_key=idempotency_key, account_ref=self.account_ref,
            **message)
        timestamp = result.get('ts') if isinstance(result, dict) else None
        if not isinstance(timestamp, str) or SLACK_TS.fullmatch(timestamp) is None:
            raise BrokerError('integration_response_invalid', 503)
        return {'ts': timestamp}

    def proof_account_ref(self, *, organization_id, agent_id, actor_id,
                          profile_id, team_id):
        if ((organization_id, agent_id, actor_id, profile_id) !=
                (self.organization_id, self.agent_id, self.actor_id, self.profile_id)
                or team_id != self.team_id):
            raise BrokerError('integration_access_denied', 403)
        return self.account_ref
