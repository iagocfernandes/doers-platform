"""Offline protocol tests: all DNS, connections and upstreams are injected doubles."""
import io
import json
import socket
import ssl
import threading
import unittest
from unittest.mock import patch

from backend.integration_protocols import (BoundedHTTPSTransport, IntegrationProtocols,
    IntegrationProtocolError, Response, MAX_BYTES, MAX_REQUEST, _PinnedHTTPSConnection)

ORIGIN = 'https://api.example.org'
SECRET = 'fixture-secret-DO-NOT-ECHO'


def response(value=None, status=200, headers=None, raw=None):
    return Response(status, headers or {'Content-Type': 'application/json'},
                    raw if raw is not None else json.dumps(value).encode())


def config(kind='api', auth='bearer', **settings):
    base = {'base_url': ORIGIN + '/v1'} if kind == 'api' else {'resource_url': ORIGIN + '/v1'} if kind == 'oauth2' else {'url': ORIGIN + '/mcp', 'transport': 'streamable_http'}
    return {'kind': kind, 'auth_type': auth, 'settings': dict(base, **settings)}


class FakeTransport:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), []

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        value = self.responses.pop(0)
        if isinstance(value, Exception):
            raise value
        return value


class TestCase(unittest.TestCase):
    def assertCode(self, code, function, *args, **kwargs):
        with self.assertRaises(IntegrationProtocolError) as caught:
            function(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)
        self.assertNotIn(SECRET, str(caught.exception))

    def setUp(self):
        # A mistake in a test must not accidentally contact the network.
        self.net = patch('socket.socket', side_effect=AssertionError('network forbidden'))
        self.dns = patch('socket.getaddrinfo', side_effect=AssertionError('DNS forbidden'))
        self.net.start(); self.dns.start()
        self.addCleanup(self.net.stop); self.addCleanup(self.dns.stop)


class APITests(TestCase):
    def test_probe_get_only_and_execution_redacts_tokens_and_response_headers(self):
        fake = FakeTransport([response({'healthy': True}), response({'ok': True,
            'authorization': SECRET, 'nested': ['Bearer ' + SECRET], 'access_token': 'other'},
            headers={'Set-Cookie': SECRET})])
        client = IntegrationProtocols(fake)
        self.assertEqual(client.probe(config(), {'token': SECRET})['tools'][0]['name'], 'request')
        result = client.execute(config(), {'token': SECRET}, 'request',
            {'method': 'POST', 'path': 'things', 'query': {'q': ['a', 'b']}, 'body': {'x': 1}})
        self.assertEqual(result['status'], 200)
        self.assertNotIn(SECRET, json.dumps(result))
        self.assertNotIn('other', json.dumps(result))
        self.assertEqual(fake.calls[0][0], 'GET')
        self.assertEqual(fake.calls[1][1], ORIGIN + '/v1/things?q=a&q=b')
        self.assertEqual(fake.calls[1][2]['json_body'], {'x': 1})
        self.assertEqual(fake.calls[1][2]['headers']['Authorization'], 'Bearer ' + SECRET)
        self.assertNotIn('headers', result)

    def test_auth_variants_and_oauth_resource_only(self):
        for auth, credentials, expected in [('none', {}, {}), ('api_key', {'api_key': SECRET}, {'X-API-Key': SECRET}),
                ('basic', {'username': 'alice', 'password': SECRET}, {'Authorization': 'Basic '}),
                ('oauth2', {'access_token': SECRET}, {'Authorization': 'Bearer ' + SECRET})]:
            fake = FakeTransport([response({})])
            cfg = config('oauth2' if auth == 'oauth2' else 'api', auth)
            cfg['settings']['token_url'] = 'https://auth.example.org/token'
            IntegrationProtocols(fake).probe(cfg, credentials)
            self.assertTrue(fake.calls[0][1].startswith(ORIGIN))
            for key, value in expected.items():
                self.assertTrue(fake.calls[0][2]['headers'][key].startswith(value))

    def test_reject_path_traversal_authority_absolute_and_argument_headers(self):
        for path in ('https://evil.org', '//evil.org', '../secret', '/a/%2e%2e/secret',
                     '%252e%252e/secret', 'a\\b', '/%2f%2fevil.org', '/x?key=a', '/x#frag', '/..;/secret', '/%2e%2e%3b/secret', '%252525252e%252525252e/secret'):
            fake = FakeTransport([])
            self.assertCode('invalid_arguments', IntegrationProtocols(fake).execute, config(), {'token': SECRET},
                'request', {'method': 'GET', 'path': path})
            self.assertEqual(fake.calls, [])
        self.assertCode('invalid_arguments', IntegrationProtocols(FakeTransport([])).execute,
            config(), {'token': SECRET}, 'request', {'method': 'GET', 'path': '', 'headers': {'Authorization': 'bad'}})

    def test_auth_header_injection_and_transport_headers_rejected(self):
        for header in ('Host', 'Content-Length', 'Connection', 'Proxy-Authorization', 'Cookie', 'Accept', 'Content-Type', 'Mcp-Session-Id', 'MCP-Protocol-Version', 'Bad\r\nName'):
            self.assertCode('invalid_input', IntegrationProtocols(FakeTransport([])).probe,
                            config(auth='api_key', header_name=header), {'api_key': SECRET})
        self.assertCode('invalid_input', IntegrationProtocols(FakeTransport([])).probe,
                        config(), {'token': SECRET + '\r\nX-Evil: yes'})

    def test_upstream_errors_corrupt_and_large_payload(self):
        for status, code in ((401, 'authentication_failed'), (403, 'access_denied'),
                             (429, 'rate_limited'), (500, 'upstream_unavailable'), (302, 'redirect_blocked')):
            self.assertCode(code, IntegrationProtocols(FakeTransport([response({'error': SECRET}, status)])).probe,
                            config(), {'token': SECRET})
        for raw, code in ((b'{broken', 'invalid_response'), (b'{"value":NaN}', 'invalid_response'),
                          (b'x' * (MAX_BYTES + 1), 'payload_too_large')):
            self.assertCode(code, IntegrationProtocols(FakeTransport([response(raw=raw)])).execute,
                            config(), {'token': SECRET}, 'request', {'method': 'GET', 'path': ''})
        self.assertCode('transport_failed', IntegrationProtocols(FakeTransport([RuntimeError(SECRET)])).probe,
                        config(), {'token': SECRET})

    def test_oversized_input_and_unknown_tools_never_request(self):
        fake = FakeTransport([])
        client = IntegrationProtocols(fake)
        self.assertCode('payload_too_large', client.execute, config(), {'token': SECRET}, 'request',
                        {'method': 'POST', 'path': '', 'body': 'a' * MAX_REQUEST})
        self.assertCode('tool_not_found', client.execute, config(), {'token': SECRET}, 'shell', {})
        self.assertEqual(fake.calls, [])

    def test_public_output_is_bounded_and_schema_is_not_mutable(self):
        fake = FakeTransport([response({'large': 'x' * 8192})])
        self.assertCode('payload_too_large', IntegrationProtocols(fake).execute, config(), {'token': SECRET},
                        'request', {'method': 'GET', 'path': ''})
        client = IntegrationProtocols(FakeTransport([response({}), response({})]))
        first = client.probe(config(), {'token': SECRET})
        first['tools'][0]['input_schema']['required'] = []
        second = client.probe(config(), {'token': SECRET})
        self.assertEqual(second['tools'][0]['input_schema']['required'], ['method', 'path'])

    def test_duplicate_json_fields_and_secret_keys_are_safe(self):
        self.assertCode('invalid_response', IntegrationProtocols(FakeTransport([
            response(raw=b'{"x":1,"x":2}')])).execute, config(), {'token': SECRET},
            'request', {'method': 'GET', 'path': ''})
        result = IntegrationProtocols(FakeTransport([response({SECRET: 'echo'})])).execute(
            config(), {'token': SECRET}, 'request', {'method': 'GET', 'path': ''})
        self.assertNotIn(SECRET, json.dumps(result))


class OAuthTests(TestCase):
    def test_private_token_exchange(self):
        fake = FakeTransport([response({'access_token': SECRET, 'token_type': 'bearer', 'expires_in': 3600,
                                       'refresh_token': 'refresh-fixture', 'scope': 'read', 'extra': 'ignored'})])
        form = {'grant_type': 'authorization_code', 'code': 'fixture-code', 'client_id': 'fixture-client',
                'code_verifier': 'fixture-verifier', 'redirect_uri': 'https://doers.example.org/callback'}
        result = IntegrationProtocols(fake).oauth_token('https://auth.example.org/token', form, SECRET)
        self.assertEqual(result['access_token'], SECRET)
        self.assertEqual(result['token_type'], 'Bearer')
        self.assertNotIn('extra', result)
        method, url, kwargs = fake.calls[0]
        self.assertEqual(method, 'POST')
        self.assertNotIn('Authorization', kwargs['headers'])
        self.assertEqual(kwargs['form_body']['client_secret'], SECRET)
        self.assertNotIn('client_secret', form)

    def test_invalid_tokens_and_upstream_errors_safe(self):
        for value in ({'token_type': 'Basic', 'access_token': SECRET}, {'token_type': 'Bearer', 'access_token': ''},
                {'token_type': 'Bearer', 'access_token': SECRET, 'expires_in': -1},
                {'token_type': 'Bearer', 'access_token': SECRET, 'expires_in': True}):
            with self.assertRaises(IntegrationProtocolError) as caught:
                IntegrationProtocols(FakeTransport([response(value)])).oauth_token(ORIGIN + '/token',
                    {'grant_type': 'refresh_token', 'refresh_token': SECRET})
            self.assertNotIn(SECRET, str(caught.exception))
        for status in (401, 403, 429, 502):
            with self.assertRaises(IntegrationProtocolError):
                IntegrationProtocols(FakeTransport([response({'error': SECRET}, status)])).oauth_token(
                    ORIGIN + '/token', {'grant_type': 'refresh_token', 'refresh_token': SECRET})

    def test_invalid_bearer_bytes_rejected_before_vault_or_http(self):
        for token in (' ', 'token with spaces', 'token\tvalue', 'é-token', 'x' * 2049):
            fake = FakeTransport([response({'token_type': 'Bearer', 'access_token': token})])
            self.assertCode('invalid_token_response', IntegrationProtocols(fake).oauth_token,
                            ORIGIN + '/token', {'grant_type': 'refresh_token', 'refresh_token': SECRET})
            fake = FakeTransport([])
            self.assertCode('invalid_input', IntegrationProtocols(fake).probe,
                            config(), {'token': token})
            self.assertEqual(fake.calls, [])

    def test_oauth_metadata_is_accepted_for_resource_but_never_forwarded(self):
        tokens = {'access_token': SECRET, 'token_type': 'Bearer', 'expires_in': 3600}
        fake = FakeTransport([response({})])
        IntegrationProtocols(fake).probe(config('oauth2', 'oauth2'), tokens)
        self.assertEqual(fake.calls[0][2]['headers']['Authorization'], 'Bearer ' + SECRET)
        self.assertNotIn('expires_in', fake.calls[0][2]['headers'])
        self.assertNotIn('token_type', fake.calls[0][2]['headers'])
        self.assertCode('invalid_input', IntegrationProtocols(FakeTransport([])).oauth_token,
                        ORIGIN + '/token', {'grant_type': 'refresh_token'})


TOOL = {'name': 'lookup', 'description': 'Find a record.', 'inputSchema': {'type': 'object',
    'properties': {'id': {'type': 'integer', 'minimum': 1}}, 'required': ['id'], 'additionalProperties': False}}


class MCPFake:
    def __init__(self, sse=False, legacy=False):
        self.calls, self.events, self.closed = [], [('endpoint', '/messages?session=fixture')], False
        self.sse, self.legacy = sse, legacy
        self.mismatch, self.next_cursor, self.tool = False, False, TOOL
        self.version = '2025-03-26'

    def open_sse(self, url, headers=None):
        self.calls.append(('GET', url, {'headers': headers}))
        return self

    def read_event(self):
        return self.events.pop(0)

    def close(self):
        self.closed = True

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        payload = kwargs['json_body']
        name = payload['method']
        if name == 'notifications/initialized':
            return response(raw=b'', status=202)
        if name == 'initialize':
            result = {'protocolVersion': self.version, 'capabilities': {'tools': {}}, 'serverInfo': {'name': 'Fixture'}}
        elif name == 'tools/list':
            result = {'tools': [self.tool]}
            if self.next_cursor:
                result = {'tools': [], 'nextCursor': 'same'}
        elif name == 'tools/call':
            result = {'content': [{'type': 'text', 'text': 'Result ' + SECRET}], 'access_token': SECRET}
        else:
            raise AssertionError(name)
        envelope = {'jsonrpc': '2.0', 'id': payload['id'] + (1 if self.mismatch else 0), 'result': result}
        if self.legacy:
            self.events.append(('message', json.dumps(envelope)))
            return response(raw=b'', status=202)
        if self.sse:
            return response(raw=('event: message\ndata: ' + json.dumps(envelope) + '\n\n').encode(),
                            headers={'Content-Type': 'text/event-stream', 'Mcp-Session-Id': 'fixture-session'})
        return response(envelope, headers={'Mcp-Session-Id': 'fixture-session'})


class MCPTests(TestCase):
    def test_complete_http_and_sse_handshake_execution(self):
        for sse in (False, True):
            fake = MCPFake(sse=sse)
            result = IntegrationProtocols(fake).execute(config('mcp'), {'token': SECRET}, 'lookup', {'id': 2})
            self.assertNotIn(SECRET, json.dumps(result))
            methods = [call[2]['json_body']['method'] for call in fake.calls]
            self.assertEqual(methods, ['initialize', 'notifications/initialized', 'tools/list', 'tools/call'])
            self.assertEqual(fake.calls[0][2]['json_body']['params']['protocolVersion'], '2025-03-26')
            self.assertNotIn('Mcp-Session-Id', fake.calls[0][2]['headers'])
            self.assertEqual(fake.calls[2][2]['headers']['Mcp-Session-Id'], 'fixture-session')

    def test_probe_catalog_version_and_no_mutating_tool_call(self):
        fake = MCPFake()
        fake.version = '2025-06-18'
        result = IntegrationProtocols(fake).probe(config('mcp'), {'token': SECRET})
        self.assertEqual(result['tools'][0]['input_schema'], TOOL['inputSchema'])
        self.assertEqual(result['server'], 'Fixture')
        self.assertEqual(len(fake.calls), 3)

    def test_schema_and_exact_tool_names(self):
        for name, args, code in [('lookup', {'id': '2'}, 'invalid_arguments'),
                ('lookup', {'id': 0}, 'invalid_arguments'), ('lookup', {'id': True}, 'invalid_arguments'),
                ('lookup', {'id': 2, 'cmd': 'x'}, 'invalid_arguments'), ('LOOKUP', {'id': 2}, 'tool_not_found')]:
            fake = MCPFake()
            self.assertCode(code, IntegrationProtocols(fake).execute, config('mcp'), {'token': SECRET}, name, args)
            self.assertEqual(len(fake.calls), 3)
        fake = MCPFake()
        fake.tool = dict(TOOL, inputSchema={'type': 'object', 'patternProperties': {'.*': {}}})
        self.assertCode('unsupported_tool_schema', IntegrationProtocols(fake).execute,
                        config('mcp'), {'token': SECRET}, 'lookup', {})

    def test_mismatch_corrupt_pagination_and_stdio_rejected(self):
        fake = MCPFake(); fake.mismatch = True
        self.assertCode('invalid_response', IntegrationProtocols(fake).probe, config('mcp'), {'token': SECRET})
        fake = MCPFake(); fake.next_cursor = True
        self.assertCode('invalid_response', IntegrationProtocols(fake).probe, config('mcp'), {'token': SECRET})
        for transport in ('stdio', 'shell'):
            self.assertCode('transport_unsupported', IntegrationProtocols(FakeTransport([])).probe,
                            config('mcp', transport=transport), {'token': SECRET})
        fake = FakeTransport([response(raw=b'garbage')])
        self.assertCode('invalid_response', IntegrationProtocols(fake).probe, config('mcp'), {'token': SECRET})

    def test_legacy_sse_complete_and_foreign_endpoint_blocked(self):
        fake = MCPFake(legacy=True)
        result = IntegrationProtocols(fake).execute(config('mcp', transport='sse'), {'token': SECRET}, 'lookup', {'id': 1})
        self.assertIn('content', result)
        self.assertTrue(fake.closed)
        self.assertTrue(all(call[1].startswith(ORIGIN) for call in fake.calls))
        for endpoint in ('https://evil.org/message', '//evil.org/message', 'https://user:pass@api.example.org/message'):
            fake = MCPFake(legacy=True); fake.events = [('endpoint', endpoint)]
            self.assertCode('destination_blocked', IntegrationProtocols(fake).probe,
                            config('mcp', transport='sse'), {'token': SECRET})
            self.assertTrue(fake.closed)
            self.assertEqual(len(fake.calls), 1)

    def test_catalog_bounds_no_call_and_sessions_not_shared(self):
        fake = MCPFake()
        fake.tool = dict(TOOL, inputSchema={'type': 'object', 'description': 'x' * 8192})
        self.assertCode('payload_too_large', IntegrationProtocols(fake).execute,
                        config('mcp'), {'token': SECRET}, 'lookup', {'id': 1})
        self.assertEqual(len(fake.calls), 3)
        fake = MCPFake()
        client = IntegrationProtocols(fake)
        client.probe(config('mcp'), {'token': SECRET})
        client.probe(config('mcp'), {'token': 'different-fixture'})
        self.assertNotIn('Mcp-Session-Id', fake.calls[3][2]['headers'])
        self.assertEqual(fake.calls[3][2]['headers']['Authorization'], 'Bearer different-fixture')

    def test_rpc_error_session_header_injection_and_unsupported_version(self):
        fake = FakeTransport([response({'jsonrpc': '2.0', 'id': 1, 'error': {'message': SECRET}})])
        self.assertCode('mcp_rejected', IntegrationProtocols(fake).probe, config('mcp'), {'token': SECRET})
        fake = FakeTransport([response({}, headers={'Mcp-Session-Id': 'bad\r\nX-Leak: ' + SECRET})])
        self.assertCode('invalid_input', IntegrationProtocols(fake).probe, config('mcp'), {'token': SECRET})
        fake = MCPFake(); fake.version = 'unsupported'
        self.assertCode('protocol_unsupported', IntegrationProtocols(fake).probe, config('mcp'), {'token': SECRET})

    def test_multiline_tool_descriptions_and_bounded_pagination(self):
        fake = MCPFake(); fake.tool = dict(TOOL, description='First line.\nSecond line.')
        result = IntegrationProtocols(fake).probe(config('mcp'), {'token': SECRET})
        self.assertIn('\n', result['tools'][0]['description'])
        replies = [response({'jsonrpc': '2.0', 'id': 1, 'result': {
            'protocolVersion': '2025-03-26', 'capabilities': {}}}), response(raw=b'', status=202),
            response({'jsonrpc': '2.0', 'id': 3, 'result': {'tools': [], 'nextCursor': 'page2'}}),
            response({'jsonrpc': '2.0', 'id': 4, 'result': {'tools': [TOOL]}})]
        fake = FakeTransport(replies)
        self.assertEqual(len(IntegrationProtocols(fake).probe(config('mcp'), {'token': SECRET})['tools']), 1)
        self.assertEqual(fake.calls[-1][2]['json_body']['params'], {'cursor': 'page2'})


class HTTPResponseFake(io.BytesIO):
    status = 200
    def getheaders(self):
        return [('Content-Type', 'application/json')]


class ConnectionFake:
    def __init__(self, payload=b'{}', status=200, headers=None):
        self.response, self.closed, self.calls = HTTPResponseFake(payload), False, []
        self.response.status = status
        if headers is not None:
            self.response.getheaders = lambda: list(headers.items())

    def request(self, *args, **kwargs):
        self.calls.append((args, kwargs))

    def getresponse(self):
        return self.response

    def close(self):
        self.closed = True


def dns_fixture(ip='93.184.216.34'):
    return lambda *a, **k: [(socket.AF_INET, socket.SOCK_STREAM, 6, '', (ip, 443))]


class TransportTests(TestCase):
    def test_disabled_and_unallowlisted_never_resolve(self):
        def no_dns(*args, **kwargs):
            self.fail('resolver called')
        self.assertCode('transport_disabled', BoundedHTTPSTransport([ORIGIN], resolver=no_dns).request, 'GET', ORIGIN)
        self.assertCode('destination_blocked', BoundedHTTPSTransport([ORIGIN], enabled=True, resolver=no_dns).request,
                        'GET', 'https://other.example.org')

    def test_private_and_mixed_dns_blocked_before_connection(self):
        for ip in ('127.0.0.1', '10.1.2.3', '169.254.169.254', '192.168.1.1', '::1', 'fc00::1', 'ff02::1',
                   '::ffff:127.0.0.1', '100.64.0.1', '0.0.0.0'):
            transport = BoundedHTTPSTransport([ORIGIN], enabled=True, resolver=dns_fixture(ip),
                connection_factory=lambda *args: self.fail('connection created'))
            self.assertCode('destination_blocked', transport.request, 'GET', ORIGIN)
        mixed = lambda *a, **k: dns_fixture()() + dns_fixture('127.0.0.1')()
        self.assertCode('destination_blocked', BoundedHTTPSTransport([ORIGIN], enabled=True, resolver=mixed).request,
                        'GET', ORIGIN)

    def test_pins_first_validated_address_and_original_tls_hostname(self):
        created, resolved = [], []
        def resolver(*args, **kwargs):
            resolved.append(args)
            return dns_fixture()()
        def factory(*args):
            created.append(args)
            return ConnectionFake()
        transport = BoundedHTTPSTransport([ORIGIN], enabled=True, resolver=resolver, connection_factory=factory)
        self.assertEqual(transport.request('GET', ORIGIN + '/ok').status, 200)
        self.assertEqual(len(resolved), 1)
        self.assertEqual(created[0][:3], ('api.example.org', 443, '93.184.216.34'))
        self.assertTrue(created[0][4].check_hostname)
        self.assertEqual(created[0][4].verify_mode, ssl.CERT_REQUIRED)
        raw = unittest.mock.Mock()
        context = unittest.mock.Mock()
        connection = _PinnedHTTPSConnection('api.example.org', 443, '93.184.216.34', 8, context)
        with patch('socket.socket', return_value=raw):
            connection.connect()
        raw.connect.assert_called_once_with(('93.184.216.34', 443))
        context.wrap_socket.assert_called_once_with(raw, server_hostname='api.example.org')

    def test_redirects_payload_size_and_bad_urls(self):
        for url in ('http://api.example.org', 'https://u:p@api.example.org', ORIGIN + '/#x',
                    'https://api.example.org\\@evil.org', 'https://api.example.org:0'):
            with self.assertRaises(IntegrationProtocolError):
                BoundedHTTPSTransport([url], enabled=True)
        for status, payload, code in ((302, b'', 'redirect_blocked'), (200, b'a' * (MAX_BYTES + 1), 'payload_too_large')):
            connection = ConnectionFake(payload, status)
            transport = BoundedHTTPSTransport([ORIGIN], enabled=True, resolver=dns_fixture(),
                                              connection_factory=lambda *a: connection)
            self.assertCode(code, transport.request, 'GET', ORIGIN)
            self.assertTrue(connection.closed)

    def test_forms_no_proxy_and_exceptions_redacted(self):
        connection = ConnectionFake()
        transport = BoundedHTTPSTransport([ORIGIN], enabled=True, resolver=dns_fixture(),
                                          connection_factory=lambda *a: connection)
        with patch.dict('os.environ', {'HTTPS_PROXY': 'https://evil.org', 'ALL_PROXY': 'https://evil.org'}):
            transport.request('POST', ORIGIN, form_body={'code': 'fixture code', 'client_secret': SECRET})
        args, kwargs = connection.calls[0]
        self.assertEqual(args, ('POST', '/'))
        self.assertIn(b'code=fixture+code', kwargs['body'])
        self.assertNotIn('Proxy-Authorization', kwargs['headers'])
        transport.connection_factory = lambda *args: (_ for _ in ()).throw(ValueError(SECRET))
        self.assertCode('transport_failed', transport.request, 'GET', ORIGIN)

    def test_sse_transport_reads_until_correlated_response_without_eof(self):
        payload = b': heartbeat\n\nevent: message\ndata: {"jsonrpc":"2.0","id":7,"result":{}}\n\n'
        connection = ConnectionFake(payload, headers={'Content-Type': 'text/event-stream'})
        transport = BoundedHTTPSTransport([ORIGIN], enabled=True, resolver=dns_fixture(),
                                          connection_factory=lambda *a: connection)
        result = transport.request('POST', ORIGIN, json_body={'jsonrpc': '2.0', 'id': 7, 'method': 'tools/list'})
        self.assertIn(b'"id":7', result.body)
        self.assertTrue(connection.closed)

    def test_legacy_transport_channel_closes_and_dns_timeout_is_bounded(self):
        connection = ConnectionFake(b'event: endpoint\ndata: /messages\n\n',
                                    headers={'Content-Type': 'text/event-stream'})
        transport = BoundedHTTPSTransport([ORIGIN], enabled=True, resolver=dns_fixture(),
                                          connection_factory=lambda *a: connection)
        channel = transport.open_sse(ORIGIN)
        self.assertEqual(channel.read_event(), ('endpoint', '/messages'))
        channel.close()
        self.assertTrue(connection.closed)
        release = threading.Event()
        def stuck_resolver(*args, **kwargs):
            release.wait(1)
            return dns_fixture()()
        transport = BoundedHTTPSTransport([ORIGIN], enabled=True, resolver=stuck_resolver,
                                          timeout=.01, deadline=.02)
        try:
            self.assertCode('transport_timeout', transport.request, 'GET', ORIGIN)
        finally:
            release.set()


if __name__ == '__main__':
    unittest.main()
