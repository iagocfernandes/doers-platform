"""Send a bounded plain-text email through the authenticated Gmail mailbox."""
from base64 import urlsafe_b64encode
from email.headerregistry import Address
from email.message import EmailMessage
from email.policy import SMTP
import re

from backend.google_sheets_write import WriteAction
from backend.operations import BrokerError


SEND_TOOL = 'gmail_send_message'
GMAIL_USER = 'https://gmail.googleapis.com/gmail/v1/users/me'
_MAILBOX = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+")
_MESSAGE_ID = re.compile(r'[A-Za-z0-9_-]{1,128}\Z')
_RECIPIENTS = {'type': 'array', 'minItems': 1, 'maxItems': 10, 'uniqueItems': True,
               'items': {'type': 'string', 'minLength': 3, 'maxLength': 254}}
_PARAMETERS = {
    'type': 'object', 'additionalProperties': False, 'required': ['to', 'subject', 'body'],
    'properties': {'to': _RECIPIENTS, 'cc': _RECIPIENTS, 'bcc': _RECIPIENTS,
                   'subject': {'type': 'string', 'minLength': 1, 'maxLength': 200},
                   'body': {'type': 'string', 'minLength': 1, 'maxLength': 8000}},
}


def mentioned_recipients(message):
    return frozenset(match.group().casefold() for match in _MAILBOX.finditer(message))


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


def send_message(proxy, account_id, user_id, args):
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
        if (not isinstance(subject, str) or not 1 <= len(subject.strip()) <= 200
                or any(ord(char) < 32 for char in subject) or not isinstance(body, str)
                or not 1 <= len(body.strip()) <= 8000 or '\x00' in body):
            raise ValueError
        message['Subject'] = subject.strip()
        message.set_content(body)
    except (KeyError, TypeError, ValueError):
        raise BrokerError('invalid_change', 400) from None

    profile = _gmail(proxy, account_id, user_id, GMAIL_USER + '/profile', 'GET')
    try:
        message['From'] = _mailbox(profile.get('emailAddress'))
    except ValueError:
        raise BrokerError('integration_response_invalid', 503) from None
    raw = urlsafe_b64encode(message.as_bytes()).decode('ascii')
    receipt = _gmail(proxy, account_id, user_id, GMAIL_USER + '/messages/send', 'POST', body={'raw': raw})
    message_id = receipt.get('id')
    if not isinstance(message_id, str) or not _MESSAGE_ID.fullmatch(message_id):
        raise BrokerError('integration_response_invalid', 503)
    return {'id': message_id, 'to': args['to'], 'subject': subject.strip()}


ACTIONS = {SEND_TOOL: WriteAction(
    'gmail', 'Envia um e-mail pela conta Gmail conectada, por pedido explícito atual. '
    'Use apenas endereços fornecidos no pedido e confirme com a pessoa se faltar destinatário, assunto ou conteúdo.',
    _PARAMETERS, 'Enviar e-mail pelo Gmail', send_message,
)}
