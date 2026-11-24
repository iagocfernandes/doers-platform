from base64 import urlsafe_b64decode
from email import policy
from email.parser import BytesParser
import unittest
from unittest.mock import Mock

from backend.connected_google_actions import permits_write, requested_toolkit
from backend.gmail_send import GMAIL_USER, send_message
from backend.operations import BrokerError


class GmailSendTests(unittest.TestCase):
    def test_sends_mime_from_connected_mailbox(self):
        proxy = Mock(side_effect=[
            {'status': 200, 'data': {'emailAddress': 'sender@example.com'}},
            {'status': 200, 'data': {'id': 'gmail_id', 'raw': 'provider-internal'}},
        ])
        args = {'to': ['recipient@example.com'], 'cc': ['copy@example.com'],
                'bcc': ['private@example.com'], 'subject': 'Olá, João', 'body': 'Confirme a revisão.'}
        receipt = send_message(proxy, 'account', 'agent', args)
        self.assertEqual(receipt, {'id': 'gmail_id', 'to': args['to'], 'subject': args['subject']})
        profile, sent = [call.args[2] for call in proxy.call_args_list]
        self.assertEqual((profile['method'], profile['endpoint']), ('GET', GMAIL_USER + '/profile'))
        self.assertEqual((sent['method'], sent['endpoint']), ('POST', GMAIL_USER + '/messages/send'))
        self.assertEqual(sent['connected_account_id'], 'account')
        message = BytesParser(policy=policy.default).parsebytes(urlsafe_b64decode(sent['body']['raw']))
        self.assertEqual(message['From'].addresses[0].addr_spec, 'sender@example.com')
        for header in ('to', 'cc', 'bcc'):
            self.assertEqual([address.addr_spec for address in message[header].addresses], args[header])
        self.assertEqual(message['Subject'], args['subject'])
        self.assertEqual(message.get_content().strip(), args['body'])

    def test_rejects_injected_or_duplicate_headers_before_provider(self):
        args = {'to': ['recipient@example.com'], 'subject': 'Assunto', 'body': 'Texto'}
        proxy = Mock()
        for change in ({'subject': 'Assunto\r\nBcc: other@example.com'}, {'to': ['a@example.com, b@example.com']},
                       {'bcc': ['RECIPIENT@example.com']}, {'from': 'forged@example.com'}):
            with self.subTest(change=change), self.assertRaises(BrokerError) as err:
                send_message(proxy, 'account', 'agent', dict(args, **change))
            self.assertEqual(err.exception.code, 'invalid_change')
        proxy.assert_not_called()

    def test_send_scope_and_current_explicit_intent(self):
        cases = [('https://mail.google.com/', True), ('https://www.googleapis.com/auth/gmail.readonly', False),
                 ('https://www.googleapis.com/auth/gmail.readonly https://www.googleapis.com/auth/gmail.send', True)]
        for scope, expected in cases:
            account = {'state': {'authScheme': 'OAUTH2', 'val': {'scope': scope}}}
            self.assertEqual(permits_write('gmail', account), expected)
        self.assertEqual(requested_toolkit('Steve, envie um e-mail para a@example.com.'), 'gmail')
        for text in ('Leia o e-mail', 'Escreva um rascunho de e-mail', 'Não mande e-mail',
                     'Mande um rascunho de e-mail aqui sem enviar pelo Gmail',
                     'Mande um relatório no WhatsApp com os e-mails recebidos'):
            with self.subTest(text=text):
                self.assertIsNone(requested_toolkit(text))
