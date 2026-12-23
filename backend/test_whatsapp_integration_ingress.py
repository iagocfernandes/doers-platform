"""Trusted WhatsApp ingress and the existing guided account store, with local fixtures."""
from datetime import timedelta
import json
import os
from pathlib import Path
import socket
import struct
from tempfile import TemporaryDirectory
from threading import Thread
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx

from backend.broker import broker_listener
from backend.guided_integration_service import GuidedIntegrationService
from backend.operations import BrokerError, OperationClient
from backend.tenant_integrations import utc_now
from backend.test_tenant_integrations import toolkit
from backend.whatsapp_integration_ingress import READ, TOOLS, WHATSAPP_PRIVATE, WhatsAppReadIngress, relay_settings

ORG, AGENT, ACTOR, OTHER = (str(uuid4()) for _ in range(4))
IDENTITY = {'organization_id': ORG, 'agent_id': AGENT, 'profile_id': 'default', 'actor_id': ACTOR}
READ_NAME, RECENT = 'gmail_search_messages', 'gmail_list_recent_messages'
GMAIL = [READ_NAME, RECENT, 'gmail_read_message']


class WhatsAppGuidedIntegrationTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.active = self.offline = False
        self.reads = 0
        self.denied = False
        binding = dict(organization_id=ORG, agent_id=AGENT, profile_id='default',
                       composio={'auth_configs': {'gmail': 'ac_fixture'}})
        self.guided = GuidedIntegrationService(binding, self.root / 'data', api_key='LOCAL_FIXTURE',
                                               transport=httpx.MockTransport(self.upstream))
        self.addCleanup(self.guided.close)
        self.membership = Mock(side_effect=lambda org, agent, actor: (org, agent, actor) == (ORG, AGENT, ACTOR))
        self.relay = WhatsAppReadIngress(self.guided, self.membership)

    def upstream(self, request):
        path = request.url.path
        if path.endswith('/toolkits/gmail'):
            return httpx.Response(200, json=toolkit())
        if path.endswith('/link'):
            return httpx.Response(201, json={'connected_account_id': 'ca_fixture',
                'redirect_url': 'https://connect.composio.dev/link/ln_fixture',
                'expires_at': (utc_now() + timedelta(minutes=1)).isoformat()})
        if path.endswith('/revoke'):
            self.active = False
            return httpx.Response(200, json={'connected_account': {'id': 'ca_fixture', 'status': 'REVOKED'}})
        if path.endswith('/connected_accounts/ca_fixture'):
            if self.offline:
                return httpx.Response(503)
            return httpx.Response(200, json={'id': 'ca_fixture', 'user_id': self.guided.composio.user_id,
                'toolkit': {'slug': 'gmail'}, 'auth_config': {'id': 'ac_fixture'}, 'status': 'ACTIVE' if self.active else 'PENDING',
                'state': {'authScheme': 'OAUTH2', 'val': {'scope': 'https://www.googleapis.com/auth/gmail.readonly'}}})
        self.assertTrue(path.endswith('/tools/execute/proxy'))
        body = json.loads(request.content)
        self.assertEqual((body['connected_account_id'], body['method']), ('ca_fixture', 'GET'))
        self.assertTrue(body['endpoint'].endswith('/messages'))
        if self.denied:
            return httpx.Response(200, json={'status': 403, 'data': {}})
        self.reads += 1
        self.last = {item['name']: item['value'] for item in body['parameters']}
        return httpx.Response(200, json={'status': 200, 'data': {'resultSizeEstimate': 0}})

    def panel(self, operation, **kwargs):
        return self.guided.request(operation, **IDENTITY, **kwargs)

    def call(self, operation=TOOLS, **kwargs):
        return self.relay.request(operation, **({'context': WHATSAPP_PRIVATE} | IDENTITY | kwargs))

    def read(self):
        return self.call(READ, tool_name=READ_NAME, arguments={'consulta': 'cobrança'})

    def assert_code(self, code, callback):
        with self.assertRaises(BrokerError) as out:
            callback()
        self.assertEqual(out.exception.code, code)

    def test_same_panel_consent_refreshed_and_revoked_for_relay_reads(self):
        self.assertEqual(self.call(), {'tools': [], 'coverage': 'confirmed'})
        self.panel('composio_connect', integration_id='gmail', idempotency_key=str(uuid4()))
        # The account waits for the person's authorization, so the list says that something is missing.
        self.assertEqual(self.call(), {'tools': [], 'coverage': 'partial'})
        self.active = True
        self.assertEqual(self.call(), {'tools': GMAIL, 'coverage': 'confirmed'})
        self.assertEqual(self.read()['messages'], [])
        self.membership.assert_called_with(ORG, AGENT, ACTOR)
        self.denied = True
        self.assert_code('integration_authorization_required', self.read)
        self.denied = False
        self.guided.composio.status_cache.clear()
        self.offline = True
        self.assertEqual(self.call(), {'tools': [], 'coverage': 'partial'})
        self.assertEqual(self.reads, 1)
        self.offline = False
        self.panel('composio_disconnect', integration_id='gmail', idempotency_key=str(uuid4()))
        self.assertEqual(self.call()['tools'], [])
        self.assert_code('integration_not_connected', self.read)
        self.assertEqual(self.reads, 1)

    def test_missing_service_key_never_lists_a_remembered_account(self):
        self.panel('composio_connect', integration_id='gmail', idempotency_key=str(uuid4()))
        self.active = True
        self.assertEqual(self.call()['tools'], GMAIL)
        self.guided.composio.api_key = ''
        self.assertEqual(self.call(), {'tools': [], 'coverage': 'unavailable'})

    def test_latest_inbox_messages_can_be_listed_without_a_search_text(self):
        self.panel('composio_connect', integration_id='gmail', idempotency_key=str(uuid4()))
        self.active = True
        self.assertIn(RECENT, self.call()['tools'])
        self.assertEqual(self.call(READ, tool_name=RECENT, arguments={})['messages'], [])
        self.assertEqual(self.last['labelIds'], 'INBOX')

    def test_office_search_requires_exact_consent_and_profile_even_after_warming_status(self):
        def discover(**scope):
            return self.guided.request('integration_read_tools', **(IDENTITY | scope))

        def search(**scope):
            return self.guided.request('integration_read_execute', **(IDENTITY | scope),
                                       tool_name=READ_NAME, arguments={'consulta': 'Piloto Steve'})

        def gmail_actions(actor):
            rows = self.guided.request('integration_status', **(IDENTITY | {'actor_id': actor}))['integrations']
            return next(row for row in rows if row['id'] == 'gmail').get('agent_read_actions', [])

        self.assertEqual(discover(), {'tools': []})
        self.panel('composio_connect', integration_id='gmail', idempotency_key=str(uuid4()))
        self.active = True
        self.assertEqual(gmail_actions(ACTOR), GMAIL)
        self.assertEqual(gmail_actions(OTHER), [])
        self.assertEqual(discover(), {'tools': GMAIL})
        self.assertEqual(discover(actor_id=OTHER), {'tools': []})
        self.assertEqual(search()['messages'], [])
        self.assert_code('integration_access_denied', lambda: search(actor_id=OTHER))
        self.assert_code('not_found', lambda: discover(profile_id='snoop'))
        self.assert_code('not_found', lambda: search(profile_id='snoop'))
        self.assert_code('not_found', lambda: search(organization_id=OTHER))
        self.assert_code('integration_access_denied', lambda: discover(context=WHATSAPP_PRIVATE))
        self.assert_code('invalid_change', lambda: discover(context='office_chat'))
        self.assert_code('invalid_change', lambda: self.panel(
            'integration_read_execute', tool_name='gmail_send_message', arguments={}))
        self.panel('composio_disconnect', integration_id='gmail', idempotency_key=str(uuid4()))
        self.assertEqual(discover(), {'tools': []})
        self.assert_code('integration_not_connected', search)
        self.assertEqual(self.reads, 1)

    def test_office_gmail_search_preserves_requested_headers_through_proxy(self):
        from urllib.parse import parse_qs, urlsplit
        from backend.connected_read_catalog import ACTIONS

        def proxy(method, path, body):
            url = urlsplit(body['endpoint'])
            if url.path.endswith('/messages'):
                data = {'messages': [{'id': 'm', 'threadId': 't'}]}
            else:
                self.assertEqual(parse_qs(url.query)['metadataHeaders'], ['Subject', 'From', 'Date'])
                self.assertEqual({p['name'] for p in body['parameters']}, {'format', 'fields'})
                data = {'id': 'm', 'threadId': 't', 'internalDate': '1000',
                        'payload': {'headers': [{'name': 'Subject', 'value': 'Piloto Steve 1234'}]}}
            return {'status': 200, 'data': data}

        result = ACTIONS[READ_NAME].execute(proxy, 'fixture', 'fixture', {'consulta': 'Piloto Steve'})
        self.assertEqual(result['messages'][0]['subject'], 'Piloto Steve 1234')

    def test_membership_and_scope_are_checked_for_every_operation(self):
        self.panel('composio_connect', integration_id='gmail', idempotency_key=str(uuid4()))
        self.active = True
        self.assertEqual(self.call()['tools'], GMAIL)
        self.assert_code('integration_access_denied', lambda: self.call(actor_id=OTHER))
        self.assert_code('not_found', lambda: self.call(profile_id='wrong-profile'))
        self.membership.return_value = False
        self.membership.side_effect = None
        self.assert_code('integration_access_denied', self.read)
        self.assert_code('integration_access_denied', self.call)
        self.assertEqual(self.reads, 0)

    def test_context_and_operations_cannot_fall_back_or_write(self):
        self.assert_code('integration_access_denied', lambda: self.panel(TOOLS, context=WHATSAPP_PRIVATE))
        self.assert_code('integration_access_denied', lambda: self.panel(READ, context=WHATSAPP_PRIVATE,
                         tool_name=READ_NAME, arguments={}))
        for operation in ('integration_action_prepare', 'integration_action_write',
                          'integration_read_execute', 'integration_action_capabilities', 'composio_disconnect'):
            self.assert_code('integration_context_unsupported', lambda: self.call(operation))
        self.assert_code('integration_context_unsupported', lambda: self.call(context='office_chat'))
        self.assert_code('invalid_change', lambda: self.call(READ, tool_name='gmail_send_message', arguments={}))
        self.assert_code('invalid_change', lambda: self.call(READ, tool_name=READ_NAME, arguments={}, approved=True))
        self.assertEqual(self.reads, 0)


class WhatsAppSocketTests(unittest.TestCase):
    def test_socket_checks_kernel_peer_and_separates_contexts(self):
        endpoint = Mock()
        endpoint.request.return_value = {'tools': [], 'coverage': 'confirmed'}
        general_uid, relay_uid = 999, 10003
        peer_uid = relay_uid
        original = socket.socket.getsockopt
        option = getattr(socket, 'SO_PEERCRED', 17)

        def credentials(sock, level, name, size=0):
            if (level, name, size) == (socket.SOL_SOCKET, option, 12):
                return struct.pack('3i', 20, peer_uid, 987)
            return original(sock, level, name, size)

        with (TemporaryDirectory(prefix='wa-rpc-', dir='/tmp') as directory,
              patch.object(socket, 'SO_PEERCRED', option, create=True),
              patch.object(socket.socket, 'getsockopt', credentials)):
            general, private = (Path(directory) / name for name in ('general.sock', 'relay.sock'))

            def request(path, allowed, dedicated, context):
                with broker_listener(endpoint, path, allowed, whatsapp_relay=dedicated) as server:
                    server.timeout = 2
                    worker = Thread(target=server.handle_request)
                    worker.start()
                    try:
                        return OperationClient(path).request(TOOLS, ORG, AGENT, profile_id='default',
                                                             actor_id=ACTOR, context=context)
                    finally:
                        worker.join(2)

            self.assertEqual(request(private, relay_uid, True, WHATSAPP_PRIVATE)['coverage'], 'confirmed')
            peer_uid = general_uid
            for path, uid, dedicated, context, code in (
                (private, relay_uid, True, WHATSAPP_PRIVATE, 'broker_unavailable'),
                (general, general_uid, False, WHATSAPP_PRIVATE, 'integration_access_denied'),
            ):
                with self.assertRaises(BrokerError) as out:
                    request(path, uid, dedicated, context)
                self.assertEqual(out.exception.code, code)
            peer_uid = relay_uid
            with self.assertRaises(BrokerError) as out:
                request(private, relay_uid, True, 'office_chat')
            self.assertEqual(out.exception.code, 'integration_access_denied')
            endpoint.request.assert_called_once()

    def test_relay_cannot_reuse_existing_peer_uid_or_socket_path(self):
        path = Path('/run/guided/broker.sock')
        self.assertIsNone(relay_settings({}, path, 999))
        for relay_path, uid in ((str(path), '10003'), ('/run/guided/relay.sock', '999'),
                                ('/run/guided/relay.sock', str(os.getuid())), ('/tmp/relay.sock', '10003')):
            with self.assertRaises(ValueError):
                relay_settings({'DOERS_WHATSAPP_RELAY_SOCKET': relay_path, 'DOERS_WHATSAPP_RELAY_UID': uid}, path, 999)

    @unittest.skipUnless(hasattr(socket, 'SO_PEERCRED'), 'Linux kernel peer credentials required')
    def test_kernel_supplies_the_actual_uid(self):
        endpoint = Mock()
        with TemporaryDirectory(prefix='wa-rpc-', dir='/tmp') as directory:
            path = Path(directory) / 'relay.sock'
            with broker_listener(endpoint, path, os.getuid() + 1, whatsapp_relay=True) as server:
                server.timeout = 2
                worker = Thread(target=server.handle_request)
                worker.start()
                try:
                    with self.assertRaises(BrokerError) as out:
                        OperationClient(path).request(TOOLS, ORG, AGENT, context=WHATSAPP_PRIVATE)
                    self.assertEqual(out.exception.code, 'broker_unavailable')
                finally:
                    worker.join(2)
        endpoint.request.assert_not_called()
