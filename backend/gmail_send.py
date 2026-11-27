"""Send a bounded plain-text email through the authenticated Gmail mailbox."""
from base64 import urlsafe_b64encode
from contextlib import closing
from email.headerregistry import Address
from email.message import EmailMessage
from email.policy import SMTP
import hashlib
import json
import re
import sqlite3
import time
import unicodedata

from backend.operations import BrokerError


SEND_TOOL = 'gmail_send_message'
GMAIL_USER = 'https://gmail.googleapis.com/gmail/v1/users/me'
_MAILBOX = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_MESSAGE_ID = re.compile(r'[A-Za-z0-9_-]{1,128}\Z')
_RECIPIENTS = {'type': 'array', 'minItems': 1, 'maxItems': 10, 'uniqueItems': True,
               'items': {'type': 'string', 'minLength': 3, 'maxLength': 254}}
PARAMETERS = {
    'type': 'object', 'additionalProperties': False, 'required': ['to', 'subject', 'body'],
    'properties': {'to': _RECIPIENTS, 'cc': _RECIPIENTS, 'bcc': _RECIPIENTS,
                   'subject': {'type': 'string', 'minLength': 1, 'maxLength': 200},
                   'body': {'type': 'string', 'minLength': 1, 'maxLength': 1200}},
}


def _mailbox(value):
    if not isinstance(value, str) or len(value) > 254 or not _MAILBOX.fullmatch(value):
        raise ValueError('invalid mailbox')
    return Address(addr_spec=value)


def _gmail(proxy, account_id, user_id, endpoint, method, *, body=None):
    request = dict(connected_account_id=account_id, user_id=user_id, endpoint=endpoint, method=method)
    if body is not None:
        request['body'] = body
    response = proxy('POST', '/tools/execute/proxy', request)
    if not isinstance(response, dict) or type(response.get('status')) is not int:
        raise BrokerError('integration_response_invalid', 503)
    if response['status'] in (401, 403):
        raise BrokerError('integration_authorization_required', 409)
    if response['status'] in (400, 404, 422):
        raise BrokerError('gmail_send_rejected', 400)
    if response['status'] != 200 or not isinstance(response.get('data'), dict):
        raise BrokerError('integration_response_invalid', 503)
    return response['data']


def build_message(args):
    message = EmailMessage(policy=SMTP)
    addresses = []
    try:
        if not isinstance(args, dict) or args.keys() - {'to', 'cc', 'bcc', 'subject', 'body'}:
            raise ValueError
        for key in ('to', 'cc', 'bcc'):
            if key != 'to' and key not in args:
                continue
            values = args[key]
            if not isinstance(values, list) or not 1 <= len(values) <= 10:
                raise ValueError
            parsed = [_mailbox(value) for value in values]
            addresses.extend(address.addr_spec for address in parsed)
            message[key] = tuple(parsed)
        if len(addresses) > 10 or len(set(value.casefold() for value in addresses)) != len(addresses):
            raise ValueError
        subject, body = args['subject'], args['body']
        if (not isinstance(subject, str) or not 1 <= len(subject) <= 200 or not subject.strip()
                or any(unicodedata.category(char).startswith('C') for char in subject) or not isinstance(body, str)
                or not 1 <= len(body) <= 1200 or not body.strip()
                or any(unicodedata.category(char).startswith('C') and char not in '\n\t' for char in body)):
            raise ValueError
        message['Subject'] = subject.strip()
        message.set_content(body)
    except (KeyError, TypeError, ValueError):
        raise BrokerError('invalid_change', 400) from None

    return message


CONFIRMATION_TITLE = 'Enviar e-mail pelo Gmail'
CONFIRMATION_DESCRIPTION = 'Confira o remetente, os destinatários, o assunto e a mensagem antes de enviar.'
CONFIRMATION_MAX = 3000


def confirmation_text(sender, account_ref, args):
    message = build_message(args)
    try:
        sender = _mailbox(sender).addr_spec
    except ValueError:
        raise BrokerError('integration_response_invalid', 503) from None
    details = {label: ', '.join(address.addr_spec for address in message[key].addresses)
               for key, label in [('To', 'Para'), ('Cc', 'Cc'), ('Bcc', 'Cco')] if key in message}
    details['Assunto'] = str(message['Subject'])
    details['Mensagem'] = args['body']
    text = (f'{CONFIRMATION_TITLE}\nRemetente {sender}\nConta {account_ref[:16]}\n'
            + json.dumps(details, indent=2, ensure_ascii=False))
    if len(text) > CONFIRMATION_MAX:
        raise BrokerError('invalid_change', 400)
    return text


def approval_available(database_uri):
    if database_uri is None:
        return False
    try:
        with closing(sqlite3.connect(database_uri, uri=True, timeout=0.1)) as db:
            db.execute('SELECT 1 FROM office_connected_approvals LIMIT 0')
        return True
    except sqlite3.Error:
        return False


def verify_approval(database_uri, scope, actor_id, run_id, request_id, sender, account_ref, arguments):
    """Read the proof produced once by the authenticated Office approval action."""
    if database_uri is None:
        raise BrokerError('integration_unavailable', 503)
    return verify_command(database_uri, scope, actor_id, run_id, request_id,
                          confirmation_text(sender, account_ref, arguments))


def verify_command(database_uri, scope, actor_id, run_id, request_id, command):
    if database_uri is None:
        raise BrokerError('integration_unavailable', 503)
    digest = hashlib.sha256(command.encode()).hexdigest()
    # The Hermes tool can resume while the Office approval request is committing.
    deadline = time.monotonic() + 1.5
    db = None
    try:
        db = sqlite3.connect(database_uri, uri=True, timeout=0.5)
        while True:
            row = db.execute("""
                SELECT r.status, r.approval, a.digest, a.expires FROM office_runs AS r
                JOIN office_conversations AS c ON c.id=r.conversation
                LEFT JOIN office_connected_approvals AS a ON a.run=r.id AND a.request=?
                WHERE r.id=? AND c.organization=? AND c.agent=? AND r.profile=? AND c.actor=?
                  AND c.kind='chat' AND c.purpose IS NULL AND r.phase='participant'
            """, (request_id, run_id, *scope, actor_id)).fetchone()
            if not row:
                break
            status, pending, recorded, expires = row
            if status == 'running' and recorded == digest and expires > time.time():
                return
            if (time.monotonic() >= deadline or status != 'waiting_for_approval' or not pending
                    or json.loads(pending).get('request_id') != request_id):
                break
            time.sleep(0.04)
    except (sqlite3.Error, ValueError, AttributeError):
        raise BrokerError('integration_unavailable', 503) from None
    finally:
        if db is not None:
            db.close()
    raise BrokerError('integration_approval_required', 409)


def send_message(proxy, account_id, user_id, args, *, expected_sender):
    message = build_message(args)
    sender = mailbox(proxy, account_id, user_id)
    if sender != expected_sender:
        raise BrokerError('integration_access_denied', 403)
    message['From'] = sender
    raw = urlsafe_b64encode(message.as_bytes()).decode('ascii')
    receipt = _gmail(proxy, account_id, user_id, GMAIL_USER + '/messages/send', 'POST', body={'raw': raw})
    message_id = receipt.get('id')
    if not isinstance(message_id, str) or not _MESSAGE_ID.fullmatch(message_id):
        raise BrokerError('integration_response_invalid', 503)
    return {'id': message_id}


def mailbox(proxy, account_id, user_id):
    profile = _gmail(proxy, account_id, user_id, GMAIL_USER + '/profile', 'GET')
    try:
        return _mailbox(profile.get('emailAddress')).addr_spec
    except ValueError:
        raise BrokerError('integration_response_invalid', 503) from None
