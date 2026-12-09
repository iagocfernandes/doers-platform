"""Control protocol checks through the real handler, with simulated Unix transport."""
from io import BytesIO
import json
import os
import socket
import struct
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.broker import ControlBroker, serve
from backend.operations import BrokerError, OperationClient
from backend.platform import HermesBindings, Settings
from backend.service_protocol import CONTROL_OPERATIONS, CONTROL_PROTOCOL, CONTROL_WRITE_OPERATIONS
from backend.test_controls import FixtureNative
from backend.test_platform import AGENT_A, AGENT_B, ORG_A, ORG_B
from backend import test_platform as fixtures


class ServiceProtocolTests(unittest.TestCase):
    def start_broker(self, broker, peer_uid=None):
        tmp = self.enterContext(tempfile.TemporaryDirectory(dir='/tmp'))
        path = tmp + '/control.sock'
        self.enterContext(patch.object(socket, 'SO_PEERCRED', 17, create=True))
        with patch('backend.broker.socketserver.UnixStreamServer') as server, patch('backend.broker.Path') as socket_file:
            socket_file.return_value.exists.return_value = False
            serve(broker, path, os.getuid() if peer_uid is None else peer_uid)
        handler = server.call_args.args[1]

        def exchange(payload):
            peer = Mock()
            peer.getsockopt.return_value = struct.pack('3i', os.getpid(), os.getuid(), os.getgid())
            output = BytesIO()
            handler.handle(SimpleNamespace(request=peer, rfile=BytesIO(payload), wfile=output))
            peer.getsockopt.assert_called_once_with(socket.SOL_SOCKET, socket.SO_PEERCRED, 12)
            output.seek(0)
            return output

        def connect(*_args):
            stream = Mock()
            stream.connect.side_effect = lambda destination: self.assertEqual(destination, path)

            def send(payload):
                stream.recv.side_effect = exchange(payload).read

            stream.sendall.side_effect = send
            manager = Mock(__enter__=Mock(return_value=stream), __exit__=Mock(return_value=False))
            return manager

        self.transport = self.enterContext(patch('backend.operations.socket',
                                                 AF_UNIX=socket.AF_UNIX, SOCK_STREAM=socket.SOCK_STREAM))
        self.transport.socket.side_effect = connect
        return path, exchange

    def test_service_info_accepts_a_request_without_binding(self):
        broker = ControlBroker([], ':memory:')
        self.addCleanup(broker.audit.close)
        _path, exchange = self.start_broker(broker)
        response = exchange(b'{"operation":"service_info"}\n')
        self.assertEqual(json.loads(response.readline()), {'data': {
            'service': 'control', 'protocol': CONTROL_PROTOCOL,
            'operations': sorted(CONTROL_OPERATIONS),
        }})

    def test_service_info_is_denied_for_a_different_peer(self):
        broker = ControlBroker([], ':memory:')
        self.addCleanup(broker.audit.close)
        path, _exchange = self.start_broker(broker, peer_uid=os.getuid() + 1)
        with patch.object(broker, 'request', wraps=broker.request) as dispatch:
            with self.assertRaises(BrokerError) as failure:
                OperationClient(path).service_info()
            self.assertEqual(failure.exception.code, 'broker_unavailable')
            dispatch.assert_not_called()

    def test_cache_is_shared_by_socket_and_refreshes_after_sixty_seconds_or_connection_failure(self):
        broker = ControlBroker([], ':memory:')
        self.addCleanup(broker.audit.close)
        path, _exchange = self.start_broker(broker)
        first, second = OperationClient(path), OperationClient(path)
        with patch.object(broker, 'request', wraps=broker.request) as dispatch, patch('backend.operations.time') as clock:
            clock.monotonic.return_value = 1
            self.assertEqual(first.service_info()['protocol'], CONTROL_PROTOCOL)
            clock.monotonic.return_value = 60
            self.assertEqual(second.service_info()['protocol'], CONTROL_PROTOCOL)
            self.assertEqual(dispatch.call_count, 1)
            clock.monotonic.return_value = 61
            self.assertEqual(second.service_info()['protocol'], CONTROL_PROTOCOL)
            self.assertEqual(dispatch.call_count, 2)
            connect = self.transport.socket.side_effect
            self.transport.socket.side_effect = ConnectionRefusedError
            with self.assertRaises(BrokerError) as failure:
                first.request('snapshot', ORG_A, AGENT_A)
            self.assertEqual(failure.exception.code, 'broker_unavailable')
            self.transport.socket.side_effect = connect
            self.assertEqual(second.service_info()['protocol'], CONTROL_PROTOCOL)
            self.assertEqual(dispatch.call_count, 3)

    def panel(self, version):
        fixture = fixtures.PlatformTests()
        fixture.setUp()
        self.addCleanup(fixture.tearDown)

        def upstream(request):
            response = fixture.upstream(request)
            if request.url.path == '/rest/v1/memberships':
                return httpx.Response(200, json=[dict(row, role='operator') for row in response.json()])
            return response

        fixture.gateway.transport = httpx.MockTransport(upstream)
        broker = ControlBroker([{'organization_id': ORG_A, 'agent_id': AGENT_A,
                                 'hermes_home': str(fixture.homes[ORG_A])}], ':memory:',
                               FixtureNative(fixture.homes[ORG_A]))
        self.addCleanup(broker.audit.close)
        dispatch = broker.request
        calls = []

        def request(operation, organization_id=None, agent_id=None, **kwargs):
            calls.append(operation)
            if operation == 'service_info':
                if version is None:
                    raise BrokerError('not_found', 404)
                return dispatch(operation) | {'protocol': version}
            return dispatch(operation, organization_id, agent_id, **kwargs)

        broker.request = request
        path, _exchange = self.start_broker(broker)
        bindings = HermesBindings(entries=[{'organization_id': ORG_A, 'agent_id': AGENT_A, 'broker_socket': path}])
        base_url = 'http://127.0.0.1:4187'
        client = self.enterContext(TestClient(create_app(settings=fixture.settings, gateway=fixture.gateway,
                                                         bindings=bindings), base_url=base_url))
        headers = fixture.headers() | {'Origin': base_url}
        return client, headers, calls

    def check_panel(self, version):
        client, headers, calls = self.panel(version)
        base = f'/api/agents/{AGENT_A}/routines'
        query = f'?organization_id={ORG_A}'
        before = client.get(base + query, headers=headers)
        self.assertEqual(before.status_code, 200)
        self.assertEqual(calls, ['snapshot'])
        routine = before.json()['routines'][0]
        change = {'enabled': False, 'revision': routine['revision'], 'idempotency_key': str(uuid4())}
        result = client.patch(f'{base}/{routine["id"]}{query}', headers=headers, json=change)
        compatible = version == CONTROL_PROTOCOL
        if compatible:
            self.assertEqual(result.status_code, 200, result.text)
            self.assertEqual(calls, ['snapshot', 'service_info', 'mutate'])
        else:
            self.assertEqual(result.status_code, 503, result.text)
            self.assertEqual(result.json()['detail'], {
                'code': 'service_version_mismatch',
                'message': 'O painel e o serviço de controle estão em versões diferentes. Conclua a publicação antes de alterar.',
            })
            self.assertEqual(calls, ['snapshot', 'service_info'])
        after = client.get(base + query, headers=headers)
        self.assertEqual(after.status_code, 200)
        self.assertEqual(after.json()['routines'][0]['enabled'], not compatible)
        status = client.get('/api/health', headers={'X-Doers-Client': 'panel'})
        self.assertEqual(status.status_code, 200)
        self.assertEqual(status.json()['control_protocol'], {
            'expected': CONTROL_PROTOCOL, 'found': version, 'compatible': compatible,
        })
        self.assertEqual(calls.count('service_info'), 1)

    def test_health_without_a_control_broker(self):
        for mode, health_mode in [('local', 'local-read-only'), ('supabase', 'supabase')]:
            with self.subTest(mode=mode):
                app = create_app(reader=Mock(), settings=Settings(mode=mode), bindings=HermesBindings(entries=[]))
                with TestClient(app, base_url='http://127.0.0.1:4187') as client:
                    status = client.get('/api/health', headers={'X-Doers-Client': 'panel'})
                self.assertEqual(status.status_code, 200)
                self.assertEqual(status.json()['mode'], health_mode)
                self.assertEqual(status.json()['control_protocol'], {
                    'expected': CONTROL_PROTOCOL, 'found': None, 'compatible': None,
                })

    def test_health_with_all_control_brokers_compatible(self):
        bindings = HermesBindings(entries=[
            {'organization_id': ORG_A, 'agent_id': AGENT_A, 'broker_socket': '/tmp/control-fixture-a.sock'},
            {'organization_id': ORG_B, 'agent_id': AGENT_B, 'broker_socket': '/tmp/control-fixture-b.sock'},
        ])
        app = create_app(settings=Settings(mode='supabase'), bindings=bindings)
        with (
            TestClient(app, base_url='http://127.0.0.1:4187') as client,
            patch.object(OperationClient, 'service_info', return_value={'protocol': CONTROL_PROTOCOL}) as service_info,
        ):
            status = client.get('/api/health', headers={'X-Doers-Client': 'panel'})
        self.assertEqual(status.status_code, 200)
        self.assertEqual(status.json()['control_protocol'], {
            'expected': CONTROL_PROTOCOL, 'found': CONTROL_PROTOCOL, 'compatible': True,
        })
        self.assertEqual(service_info.call_count, 2)

    def test_panel_writes_with_matching_protocol(self):
        self.check_panel(CONTROL_PROTOCOL)

    def test_panel_blocks_writes_but_reads_with_incompatible_protocol(self):
        self.check_panel(CONTROL_PROTOCOL + 1)

    def test_panel_blocks_writes_but_reads_with_legacy_broker(self):
        self.check_panel(None)

    def test_all_control_write_verbs_fail_before_opening_a_write_connection(self):
        client = OperationClient('/tmp/unused-protocol-fixture.sock')
        with patch.object(client, 'service_info', return_value=None), patch('backend.operations.socket.socket') as connection:
            for operation in CONTROL_WRITE_OPERATIONS:
                with self.subTest(operation=operation), self.assertRaises(BrokerError) as failure:
                    client.request(operation, ORG_A, AGENT_A)
                self.assertEqual(failure.exception.code, 'service_version_mismatch')
            connection.assert_not_called()
