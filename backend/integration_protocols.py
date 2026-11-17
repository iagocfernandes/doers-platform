"""Bounded integration clients. Network is opt-in with a private origin allowlist.

No environment proxies, redirects, subprocesses, or stdio transports are used.
MCP negotiates 2025-03-26, accepting the compatible 2025-06-18 response.
Legacy SSE additionally needs transport.open_sse(); its channel is closed per operation.
"""
import base64
from dataclasses import dataclass
import http.client
import ipaddress
import json
import math
import re
import socket
import queue
import threading
import ssl
import time
from urllib.parse import urlencode, urlsplit, urlunsplit, unquote, urljoin, quote

MAX_BYTES = 262144
MAX_REQUEST = 65536
MAX_PUBLIC_BYTES = 8192
_DNS_SLOTS = threading.BoundedSemaphore(4)
MAX_TOOLS = 128
MAX_PAGES = 8
MAX_EVENTS = 64
PROTOCOLS = ('2025-03-26', '2025-06-18')


class IntegrationProtocolError(Exception):
    """Only fixed, public codes cross the private transport boundary."""
    def __init__(self, code='integration_failed'):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class Response:
    status: int
    headers: dict
    body: bytes


def fail(code='invalid_configuration'):
    raise IntegrationProtocolError(code) from None


def _text(value, maximum=2048, empty=False):
    if (not isinstance(value, str) or len(value) > maximum or
            (not empty and not value) or any(ord(c) < 32 or ord(c) == 127 for c in value)):
        fail('invalid_input')
    return value


def _bearer(value, code='invalid_input'):
    # Bearer tokens are header credentials: reject whitespace and non-ASCII
    # before a token can enter a vault or be passed to an HTTP implementation.
    if (not isinstance(value, str) or not 1 <= len(value) <= 2048 or
            any(ord(c) < 33 or ord(c) > 126 for c in value)):
        fail(code)
    return value


def _url(url):
    _text(url)
    try:
        p = urlsplit(url)
        if (p.scheme != 'https' or not p.hostname or p.username is not None or p.password is not None
                or p.fragment or '#' in url or '\\' in url or any(c.isspace() for c in url)
                or '%' in p.netloc or not 1 <= (443 if p.port is None else p.port) <= 65535):
            fail('destination_blocked')
        host = p.hostname.lower().rstrip('.')
        if not host or host == 'localhost' or host.endswith(('.localhost', '.local', '.internal')):
            fail('destination_blocked')
        return p, ('https', host, p.port or 443)
    except (ValueError, TypeError):
        fail('destination_blocked')


def _public_result(value):
    _json_bytes(value, MAX_PUBLIC_BYTES)
    return value


def _origin(url):
    return _url(url)[1]


def _json_bytes(value, maximum=MAX_REQUEST):
    try:
        data = json.dumps(value, ensure_ascii=True, allow_nan=False, separators=(',', ':')).encode()
    except (ValueError, TypeError, RecursionError):
        fail('invalid_input')
    if len(data) > maximum:
        fail('payload_too_large')
    return data


def _json(data):
    if not isinstance(data, bytes) or len(data) > MAX_BYTES:
        fail('payload_too_large')
    try:
        def pairs(items):
            result = {}
            for key, item in items:
                if key in result:
                    fail('invalid_response')
                result[key] = item
            return result
        value = json.loads(data, object_pairs_hook=pairs, parse_constant=lambda _: fail('invalid_response'))
        _json_bytes(value, MAX_BYTES)
        return value
    except (ValueError, UnicodeError, RecursionError):
        fail('invalid_response')


def _headers(headers):
    if not isinstance(headers, dict) or len(headers) > 24:
        fail('invalid_input')
    out = {}
    for k, v in headers.items():
        _text(k, 128); _text(v, 8192)
        if not re.fullmatch(r'[A-Za-z][A-Za-z0-9-]*', k) or k.lower() in (
                'host', 'content-length', 'transfer-encoding', 'connection', 'proxy-authorization',
                'proxy-connection', 'upgrade', 'cookie', 'set-cookie', 'accept-encoding'):
            fail('invalid_input')
        if k.lower() in (key.lower() for key in out):
            fail('invalid_input')
        out[k] = v
    return out


def _status(response):
    if not isinstance(response, Response) or type(response.status) is not int:
        fail('invalid_response')
    if response.status in (401, 403, 429):
        fail({401: 'authentication_failed', 403: 'access_denied', 429: 'rate_limited'}[response.status])
    if 300 <= response.status < 400:
        fail('redirect_blocked')
    if response.status >= 500:
        fail('upstream_unavailable')
    if not 200 <= response.status < 300:
        fail('upstream_rejected')
    if not isinstance(response.body, bytes) or len(response.body) > MAX_BYTES:
        fail('payload_too_large')
    if not isinstance(response.headers, dict):
        fail('invalid_response')
    return {str(k).lower(): v for k, v in response.headers.items()}


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    def __init__(self, host, port, ip, timeout, context):
        super().__init__(host, port, timeout=timeout, context=context)
        self.pinned_ip = ip

    def connect(self):
        # Numeric address with explicit family: no second DNS lookup after validation.
        family = socket.AF_INET6 if ':' in self.pinned_ip else socket.AF_INET
        raw = socket.socket(family, socket.SOCK_STREAM)
        raw.settimeout(self.timeout)
        self.sock = raw
        try:
            raw.connect((self.pinned_ip, self.port))
            self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
        except Exception:
            raw.close()
            raise


class _SSEChannel:
    def __init__(self, connection, response, timeout, deadline):
        self.connection, self.response = connection, response
        self.timeout, self.deadline = timeout, deadline
        self.size = 0

    def read_event(self):
        event, data = 'message', []
        try:
            while True:
                remaining = self.deadline - time.monotonic()
                if remaining <= 0:
                    fail('transport_timeout')
                if getattr(self.connection, 'sock', None):
                    self.connection.sock.settimeout(min(self.timeout, remaining))
                line = self.response.readline(MAX_BYTES - self.size + 1)
                self.size += len(line)
                if self.size > MAX_BYTES:
                    fail('payload_too_large')
                if not line:
                    fail('invalid_response')
                line = line.decode('utf-8').rstrip('\r\n')
                if not line:
                    if data:
                        return event, '\n'.join(data)
                    continue
                if line.startswith('event:'):
                    event = line[6:].lstrip(' ')
                elif line.startswith('data:'):
                    data.append(line[5:].lstrip(' '))
        except IntegrationProtocolError:
            raise
        except (TimeoutError, socket.timeout):
            fail('transport_timeout')
        except Exception:
            fail('transport_failed')

    def close(self):
        try:
            self.response.close()
        finally:
            _close_connection(self.connection)


def _close_connection(connection):
    timer = getattr(connection, '_integration_timer', None)
    if timer is not None:
        timer.cancel()
    connection.close()


def _watch_connection(connection, end):
    def abort():
        # shutdown interrupts buffered reads even when a peer trickles bytes.
        sock = getattr(connection, 'sock', None)
        if sock is not None:
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except Exception:
                pass
        connection.close()
    remaining = end - time.monotonic()
    if remaining <= 0:
        connection.close()
        fail('transport_timeout')
    timer = threading.Timer(remaining, abort)
    timer.daemon = True
    connection._integration_timer = timer
    timer.start()


class BoundedHTTPSTransport:
    """Enable only from private server configuration, never caller-supplied origins.

    resolver(host, port, type=SOCK_STREAM) follows socket.getaddrinfo's contract.
    connection_factory(host, port, validated_ip, timeout, verified_tls_context) is
    injectable for offline tests; the default pins a numeric IP with original SNI.
    """
    def __init__(self, allowed_origins=(), *, enabled=False, resolver=None,
                 connection_factory=None, timeout=8, deadline=20):
        if not isinstance(enabled, bool) or not 0 < timeout <= 15 or not timeout <= deadline <= 30:
            fail('invalid_configuration')
        self.allowed_origins = frozenset(_origin(url) for url in allowed_origins)
        self.enabled, self.timeout, self.deadline = enabled, timeout, deadline
        self.resolver = resolver or socket.getaddrinfo
        self.connection_factory = connection_factory or _PinnedHTTPSConnection
        self.context = ssl.create_default_context()

    def _resolve(self, host, port):
        # libc DNS has no per-call timeout. Bound waiting and concurrent daemon
        # lookups so a stuck resolver cannot exhaust request workers or threads.
        if not _DNS_SLOTS.acquire(blocking=False):
            fail('transport_busy')
        result = queue.Queue(maxsize=1)
        def resolve():
            try:
                result.put((True, self.resolver(host, port, type=socket.SOCK_STREAM)))
            except Exception:
                result.put((False, None))
            finally:
                _DNS_SLOTS.release()
        threading.Thread(target=resolve, daemon=True).start()
        try:
            ok, addresses = result.get(timeout=self.timeout)
        except queue.Empty:
            fail('transport_timeout')
        if not ok:
            fail('transport_failed')
        return addresses

    def _connect(self, url):
        if not self.enabled:
            fail('transport_disabled')
        p, origin = _url(url)
        if origin not in self.allowed_origins:
            fail('destination_blocked')
        host, port = origin[1:]
        try:
            addresses = self._resolve(host, port)
            if not addresses or len(addresses) > 32:
                fail('destination_blocked')
            ips = []
            for entry in addresses:
                address = ipaddress.ip_address(entry[4][0])
                if (not address.is_global or address.is_multicast or address.is_reserved
                        or address.is_unspecified or getattr(address, 'ipv4_mapped', None)
                        or getattr(address, 'sixtofour', None) or getattr(address, 'teredo', None)):
                    fail('destination_blocked')
                ips.append(str(address))
            connection = self.connection_factory(host, port, ips[0], self.timeout, self.context)
            path = urlunsplit(('', '', p.path or '/', p.query, ''))
            return connection, path
        except IntegrationProtocolError:
            raise
        except Exception:
            raise IntegrationProtocolError('transport_failed') from None

    def _start(self, method, url, headers, data=None, end=None):
        _text(method, 12)
        if method not in ('GET', 'POST', 'PUT', 'PATCH', 'DELETE'):
            fail('invalid_input')
        headers = _headers(headers)
        end = end or time.monotonic() + self.deadline
        connection, path = self._connect(url)
        try:
            _watch_connection(connection, end)
            connection.request(method, path, body=data, headers=headers)
            response = connection.getresponse()
            response_headers = dict(response.getheaders())
            if sum(len(str(k)) + len(str(v)) for k, v in response_headers.items()) > 32768:
                fail('payload_too_large')
            if 300 <= response.status < 400:
                fail('redirect_blocked')
            if any(str(k).lower() == 'content-encoding' and str(v).lower() != 'identity'
                   for k, v in response_headers.items()):
                fail('invalid_response')
            return connection, response, response_headers
        except Exception:
            _close_connection(connection)
            raise

    def request(self, method, url, headers=None, json_body=None, form_body=None):
        connection = None
        end = time.monotonic() + self.deadline
        try:
            if json_body is not None and form_body is not None:
                fail('invalid_input')
            headers = dict(headers or {})
            data = None
            if json_body is not None:
                data = _json_bytes(json_body)
                headers['Content-Type'] = 'application/json'
            if form_body is not None:
                if not isinstance(form_body, dict) or len(form_body) > 24:
                    fail('invalid_input')
                for k, v in form_body.items():
                    _text(k, 128); _text(v, 8192, empty=True)
                data = urlencode(form_body).encode()
                if len(data) > MAX_REQUEST:
                    fail('payload_too_large')
                headers['Content-Type'] = 'application/x-www-form-urlencoded'
            connection, response, response_headers = self._start(method, url, headers, data, end)
            lower = {str(k).lower(): str(v) for k, v in response_headers.items()}
            if 'text/event-stream' in lower.get('content-type', ''):
                channel = _SSEChannel(connection, response, self.timeout, end)
                chunks = []
                for _ in range(MAX_EVENTS):
                    event, payload = channel.read_event()
                    chunks.append(('event: ' + event + '\ndata: ' + payload.replace('\n', '\ndata: ') + '\n\n').encode())
                    value = _json(payload.encode())
                    if isinstance(value, dict) and isinstance(json_body, dict) and value.get('id') == json_body.get('id'):
                        return Response(response.status, response_headers, b''.join(chunks))
                fail('invalid_response')
            chunks, size = [], 0
            while True:
                remaining = end - time.monotonic()
                if remaining <= 0:
                    fail('transport_timeout')
                if getattr(connection, 'sock', None):
                    connection.sock.settimeout(min(self.timeout, remaining))
                chunk = response.read1(min(16384, MAX_BYTES - size + 1))
                if not chunk:
                    return Response(response.status, response_headers, b''.join(chunks))
                size += len(chunk)
                if size > MAX_BYTES:
                    fail('payload_too_large')
                chunks.append(chunk)
        except IntegrationProtocolError:
            raise
        except (TimeoutError, socket.timeout):
            raise IntegrationProtocolError('transport_timeout') from None
        except Exception:
            raise IntegrationProtocolError('transport_failed') from None
        finally:
            if connection is not None:
                _close_connection(connection)

    def open_sse(self, url, headers=None):
        connection = None
        end = time.monotonic() + self.deadline
        try:
            connection, response, response_headers = self._start('GET', url, _headers(headers or {}), end=end)
            lower = _status(Response(response.status, response_headers, b''))
            if 'text/event-stream' not in str(lower.get('content-type', '')):
                fail('invalid_response')
            return _SSEChannel(connection, response, self.timeout, end)
        except IntegrationProtocolError:
            if connection:
                _close_connection(connection)
            raise
        except Exception:
            if connection:
                _close_connection(connection)
            raise IntegrationProtocolError('transport_failed') from None


_SENSITIVE = re.compile(r'(?i)^(authorization|proxy.authorization|cookie|set.cookie|password|client.secret|access.token|refresh.token|api.key|secret|token|credentials)$')


def _secret_values(credentials):
    values = [v for v in credentials.values() if isinstance(v, str) and v]
    if credentials.get('username') and credentials.get('password'):
        values.append(base64.b64encode((credentials['username'] + ':' + credentials['password']).encode()).decode())
    values += [quote(v, safe='') for v in list(values)]
    return sorted(set(values), key=len, reverse=True)


def _public(value, secrets, depth=0, redact_keys=True):
    if depth > 24:
        fail('invalid_response')
    if isinstance(value, dict):
        return {_public(str(k), secrets, depth + 1, False): '[redacted]' if redact_keys and _SENSITIVE.fullmatch(str(k)) else
                _public(v, secrets, depth + 1, redact_keys) for k, v in value.items()}
    if isinstance(value, list):
        return [_public(v, secrets, depth + 1, redact_keys) for v in value]
    if isinstance(value, str):
        for secret in secrets:
            value = value.replace(secret, '[redacted]')
        return value
    return value


def _validate_schema(schema, value, root=None, depth=0):
    """Fail-closed JSON Schema subset, no remote references or regex execution.

    Unsupported keywords are rejected instead of silently relaxing validation.
    Object/array/scalar constraints, enum/const, local refs and combinators cover
    the common MCP tool schemas. Patterns/format are deliberately unsupported.
    """
    if depth > 24:
        fail('unsupported_tool_schema')
    if schema is True:
        return
    if schema is False:
        fail('invalid_arguments')
    if not isinstance(schema, dict):
        fail('unsupported_tool_schema')
    supported = {'type', 'properties', 'required', 'additionalProperties', 'items', 'enum', 'const',
                 'minimum', 'maximum', 'exclusiveMinimum', 'exclusiveMaximum', 'minLength', 'maxLength',
                 'minItems', 'maxItems', 'uniqueItems', 'minProperties', 'maxProperties', 'allOf', 'anyOf',
                 'oneOf', 'not', '$ref', '$defs', 'definitions', 'description', 'title', 'default', 'examples',
                 '$schema', '$id', 'deprecated', 'readOnly', 'writeOnly'}
    if set(schema) - supported:
        fail('unsupported_tool_schema')
    root = schema if root is None else root
    if '$ref' in schema:
        ref = schema['$ref']
        if not isinstance(ref, str) or not ref.startswith('#/'):
            fail('unsupported_tool_schema')
        try:
            target = root
            for key in ref[2:].split('/'):
                target = target[key.replace('~1', '/').replace('~0', '~')]
        except (KeyError, TypeError):
            fail('unsupported_tool_schema')
        _validate_schema(target, value, root, depth + 1)
    types = {'object': isinstance(value, dict), 'array': isinstance(value, list),
             'string': isinstance(value, str), 'boolean': type(value) is bool,
             'integer': type(value) is int, 'number': type(value) in (float, int), 'null': value is None}
    if 'type' in schema:
        kinds = schema['type'] if isinstance(schema['type'], list) else [schema['type']]
        if not kinds or any(k not in types for k in kinds):
            fail('unsupported_tool_schema')
        if not any(types[k] for k in kinds):
            fail('invalid_arguments')
    if 'enum' in schema and _json_bytes(value) not in [_json_bytes(item) for item in schema['enum']]:
        fail('invalid_arguments')
    if 'const' in schema and _json_bytes(value) != _json_bytes(schema['const']):
        fail('invalid_arguments')
    if isinstance(value, dict):
        props = schema.get('properties', {})
        if not isinstance(props, dict) or not isinstance(schema.get('required', []), list):
            fail('unsupported_tool_schema')
        if any(k not in value for k in schema.get('required', [])):
            fail('invalid_arguments')
        for key, item in value.items():
            _validate_schema(props.get(key, schema.get('additionalProperties', True)), item, root, depth + 1)
        length_keys = ('minProperties', 'maxProperties')
    elif isinstance(value, list):
        for item in value:
            _validate_schema(schema.get('items', True), item, root, depth + 1)
        if schema.get('uniqueItems') and len({_json_bytes(v) for v in value}) != len(value):
            fail('invalid_arguments')
        length_keys = ('minItems', 'maxItems')
    elif isinstance(value, str):
        length_keys = ('minLength', 'maxLength')
    else:
        length_keys = ()
    if length_keys and (len(value) < schema.get(length_keys[0], 0) or len(value) > schema.get(length_keys[1], MAX_BYTES)):
        fail('invalid_arguments')
    if type(value) in (int, float):
        if not math.isfinite(value):
            fail('invalid_arguments')
        for key, valid in (('minimum', lambda x: value >= x), ('maximum', lambda x: value <= x),
                           ('exclusiveMinimum', lambda x: value > x), ('exclusiveMaximum', lambda x: value < x)):
            if key in schema and not valid(schema[key]):
                fail('invalid_arguments')
    for key in ('allOf', 'anyOf', 'oneOf', 'not'):
        if key not in schema:
            continue
        options = [schema[key]] if key == 'not' else schema[key]
        if not isinstance(options, list) or not 1 <= len(options) <= 32:
            fail('unsupported_tool_schema')
        matches = 0
        for option in options:
            try:
                _validate_schema(option, value, root, depth + 1)
                matches += 1
            except IntegrationProtocolError as error:
                if error.code != 'invalid_arguments':
                    raise
        if ((key == 'allOf' and matches != len(options)) or (key == 'anyOf' and not matches)
                or (key == 'oneOf' and matches != 1) or (key == 'not' and matches)):
            fail('invalid_arguments')


REQUEST_SCHEMA = {'type': 'object', 'properties': {
    'method': {'type': 'string', 'enum': ['GET', 'POST', 'PUT', 'PATCH', 'DELETE']},
    'path': {'type': 'string', 'maxLength': 2048}, 'query': {'type': 'object', 'additionalProperties': True}, 'body': {}},
    'required': ['method', 'path'], 'additionalProperties': False}


def _relative(base, path):
    _text(path, 2048, empty=True)
    p = urlsplit(path)
    if p.scheme or p.netloc or p.query or p.fragment or '?' in path or '#' in path or ';' in path or '\\' in path or path.startswith('//'):
        fail('invalid_arguments')
    decoded = path
    for _ in range(4):
        changed = unquote(decoded)
        if changed == decoded:
            break
        decoded = changed
    if '%' in decoded:
        fail('invalid_arguments')
    if (any(part in ('.', '..') for part in decoded.split('/')) or ';' in decoded or '\\' in decoded or
            decoded.startswith('//') or any(ord(c) < 32 or ord(c) == 127 for c in decoded)):
        fail('invalid_arguments')
    b, origin = _url(base)
    if b.query:
        fail('invalid_configuration')
    result = urlunsplit((b.scheme, b.netloc, b.path.rstrip('/') + '/' + path.lstrip('/') if path else b.path or '/', '', ''))
    if _origin(result) != origin:
        fail('destination_blocked')
    return result


class IntegrationProtocols:
    def __init__(self, transport):
        self.transport = transport

    def _request(self, method, url, **kwargs):
        _url(url)
        try:
            if 'headers' in kwargs:
                kwargs['headers'] = dict(kwargs['headers'])
            response = self.transport.request(method, url, **kwargs)
            _status(response)
            return response
        except IntegrationProtocolError:
            raise
        except Exception:
            raise IntegrationProtocolError('transport_failed') from None

    def _config(self, config, credentials):
        if not isinstance(config, dict) or not isinstance(credentials, dict):
            fail()
        if any(k in config or k in config.get('settings', {}) for k in ('command', 'args', 'stdio', 'shell')):
            fail('transport_unsupported')
        settings = config.get('settings', config)
        if not isinstance(settings, dict):
            fail()
        kind = config.get('kind')
        if kind not in ('api', 'oauth2', 'mcp'):
            fail()
        auth = config.get('auth_type', 'oauth2' if kind == 'oauth2' else 'none')
        if kind == 'oauth2' and auth != 'oauth2':
            fail('invalid_configuration')
        headers = {'Accept': 'application/json'}
        for key, value in credentials.items():
            if key == 'expires_in':
                if type(value) is not int or not 1 <= value <= 31536000:
                    fail('invalid_input')
            else:
                _text(value, 8192)
        if 'token_type' in credentials and str(credentials['token_type']).lower() != 'bearer':
            fail('invalid_input')
        if auth == 'api_key':
            name = _text(settings.get('header_name', 'X-API-Key'), 128)
            if name.lower() in ('accept', 'content-type', 'mcp-session-id', 'mcp-protocol-version'):
                fail('invalid_input')
            headers[name] = _text(credentials.get('api_key'), 8192)
        elif auth in ('bearer', 'oauth2'):
            headers['Authorization'] = 'Bearer ' + _bearer(credentials.get('access_token' if auth == 'oauth2' else 'token'))
        elif auth == 'basic':
            user, password = _text(credentials.get('username')), _text(credentials.get('password'))
            if ':' in user:
                fail('invalid_input')
            headers['Authorization'] = 'Basic ' + base64.b64encode((user + ':' + password).encode()).decode()
        elif auth != 'none':
            fail()
        return settings, _headers(headers), _secret_values(credentials)

    def probe(self, config, credentials):
        try:
            settings, headers, secrets = self._config(config, credentials)
            if config['kind'] == 'mcp':
                return self._mcp(settings, headers, secrets)
            base = settings.get('base_url') or settings.get('resource_url')
            _url(base)
            self._request('GET', _relative(base, settings.get('health_path', '')), headers=headers)
            return _public_result({'tools': [{'name': 'request', 'description': 'Make an authorized JSON API request.',
                               'input_schema': _json(_json_bytes(REQUEST_SCHEMA))}]})
        except IntegrationProtocolError:
            raise
        except Exception:
            raise IntegrationProtocolError('invalid_configuration') from None

    def execute(self, config, credentials, tool_name, arguments):
        try:
            settings, headers, secrets = self._config(config, credentials)
            _text(tool_name, 128)
            if not isinstance(arguments, dict):
                fail('invalid_arguments')
            _json_bytes(arguments)
            if config['kind'] == 'mcp':
                return self._mcp(settings, headers, secrets, tool_name, arguments)
            if tool_name != 'request':
                fail('tool_not_found')
            _validate_schema(REQUEST_SCHEMA, arguments)
            base = settings.get('base_url') or settings.get('resource_url')
            url = _relative(base, arguments['path'])
            query = arguments.get('query', {})
            if not isinstance(query, dict) or len(query) > 64:
                fail('invalid_arguments')
            for key, value in query.items():
                _text(key, 256)
                values = value if isinstance(value, list) else [value]
                if len(values) > 64 or any(type(v) not in (str, int, float, bool) for v in values):
                    fail('invalid_arguments')
                for v in values:
                    if isinstance(v, str):
                        _text(v, 2048, empty=True)
            encoded = urlencode(query, doseq=True)
            if len(encoded) > 8192:
                fail('invalid_arguments')
            if encoded:
                url += '?' + encoded
            response = self._request(arguments['method'], url, headers=headers, json_body=arguments.get('body'))
            data = _json(response.body) if response.body else None
            return _public_result({'status': response.status, 'data': _public(data, secrets)})
        except IntegrationProtocolError:
            raise
        except Exception:
            raise IntegrationProtocolError('invalid_arguments') from None

    def oauth_token(self, token_url, form, client_secret=None):
        """Return PRIVATE tokens; the caller must vault this result, never serialize it publicly."""
        try:
            if not isinstance(form, dict) or set(form) - {'grant_type', 'code', 'redirect_uri', 'client_id', 'resource',
                    'code_verifier', 'refresh_token', 'scope'}:
                fail('invalid_input')
            form = dict(form)
            if form.get('grant_type') not in ('authorization_code', 'refresh_token'):
                fail('invalid_input')
            _text(form.get('code' if form['grant_type'] == 'authorization_code' else 'refresh_token'), 8192)
            if 'resource' in form:
                _url(form['resource'])
            for k, v in form.items():
                _text(v, 8192, empty=k == 'scope')
            if client_secret is not None:
                form['client_secret'] = _text(client_secret, 8192)
            response = self._request('POST', token_url, headers={'Accept': 'application/json'}, form_body=form)
            value = _json(response.body)
            if not isinstance(value, dict) or str(value.get('token_type', '')).lower() != 'bearer':
                fail('invalid_token_response')
            result = {'token_type': 'Bearer', 'access_token': _bearer(value.get('access_token'), 'invalid_token_response')}
            if 'expires_in' in value:
                expires = value['expires_in']
                if type(expires) is not int or not 1 <= expires <= 31536000:
                    fail('invalid_token_response')
                result['expires_in'] = expires
            for key, maximum in (('scope', 4096), ('refresh_token', 8192)):
                if key in value:
                    result[key] = _text(value[key], maximum, empty=key == 'scope')
            return result
        except IntegrationProtocolError:
            raise
        except Exception:
            raise IntegrationProtocolError('invalid_token_response') from None

    def _mcp(self, settings, headers, secrets, tool_name=None, arguments=None):
        url = settings.get('url')
        _url(url)
        mode = settings.get('transport', 'streamable_http')
        if mode not in ('streamable_http', 'sse'):
            fail('transport_unsupported')
        headers = dict(headers, Accept='application/json, text/event-stream')
        channel, endpoint, counter = None, url, 0
        try:
            if mode == 'sse':
                if not hasattr(self.transport, 'open_sse'):
                    fail('transport_unsupported')
                try:
                    channel = self.transport.open_sse(url, headers=headers)
                    for _ in range(MAX_EVENTS):
                        event, data = channel.read_event()
                        if event == 'endpoint':
                            _text(data)
                            endpoint = urljoin(url, data)
                            if _origin(endpoint) != _origin(url):
                                fail('destination_blocked')
                            break
                    else:
                        fail('invalid_response')
                except IntegrationProtocolError:
                    raise
                except Exception:
                    raise IntegrationProtocolError('transport_failed') from None

            def rpc(method, params=None, notification=False):
                nonlocal counter
                counter += 1
                payload = {'jsonrpc': '2.0', 'method': method}
                if params is not None:
                    payload['params'] = params
                if not notification:
                    payload['id'] = counter
                response = self._request('POST', endpoint, headers=headers, json_body=payload)
                lower = _status(response)
                if 'mcp-session-id' in lower:
                    session = _text(lower['mcp-session-id'], 256)
                    if 'Mcp-Session-Id' in headers and session != headers['Mcp-Session-Id']:
                        fail('invalid_response')
                    headers['Mcp-Session-Id'] = session
                if notification:
                    return None
                if channel is not None:
                    for _ in range(MAX_EVENTS):
                        event, data = channel.read_event()
                        if event == 'message':
                            value = _json(data.encode())
                            if isinstance(value, dict) and 'id' in value:
                                break
                    else:
                        fail('invalid_response')
                elif 'text/event-stream' in str(lower.get('content-type', '')):
                    value = None
                    for event, data in _sse_events(response.body):
                        item = _json(data.encode())
                        if isinstance(item, dict) and 'id' in item:
                            value = item
                            break
                else:
                    value = _json(response.body)
                if (not isinstance(value, dict) or value.get('jsonrpc') != '2.0'
                        or type(value.get('id')) is not int or value['id'] != counter
                        or ('result' in value) == ('error' in value)):
                    fail('invalid_response')
                if 'error' in value:
                    fail('mcp_rejected')
                if not isinstance(value['result'], dict):
                    fail('invalid_response')
                return value['result']

            initialized = rpc('initialize', {'protocolVersion': PROTOCOLS[0], 'capabilities': {},
                'clientInfo': {'name': 'doers', 'version': '1.0'}})
            version = initialized.get('protocolVersion')
            if version not in PROTOCOLS or not isinstance(initialized.get('capabilities'), dict):
                fail('protocol_unsupported')
            headers['MCP-Protocol-Version'] = version
            rpc('notifications/initialized', notification=True)
            tools, cursors, cursor = [], set(), None
            for _ in range(MAX_PAGES):
                result = rpc('tools/list', {'cursor': cursor} if cursor else {})
                page = result.get('tools')
                if not isinstance(page, list) or len(tools) + len(page) > MAX_TOOLS:
                    fail('invalid_response')
                for tool in page:
                    if not isinstance(tool, dict):
                        fail('invalid_response')
                    name = _text(tool.get('name'), 128)
                    if any(t['name'] == name for t in tools):
                        fail('invalid_response')
                    schema = tool.get('inputSchema')
                    if not isinstance(schema, dict) or schema.get('type') != 'object':
                        fail('invalid_response')
                    description = tool.get('description', '')
                    if not isinstance(description, str) or len(description) > 4096:
                        fail('invalid_response')
                    tools.append({'name': name, 'description': description, 'input_schema': schema})
                    _public_result({'tools': _public(tools, secrets, redact_keys=False)})
                cursor = result.get('nextCursor')
                if cursor is None:
                    break
                _text(cursor, 2048)
                if cursor in cursors:
                    fail('invalid_response')
                cursors.add(cursor)
            else:
                fail('invalid_response')
            _json_bytes(tools, MAX_BYTES)
            if tool_name is not None:
                match = next((tool for tool in tools if tool['name'] == tool_name), None)
                if match is None:
                    fail('tool_not_found')
                _validate_schema(match['input_schema'], arguments)
                result = rpc('tools/call', {'name': tool_name, 'arguments': arguments})
                if result.get('isError') is True:
                    fail('tool_execution_failed')
                return _public_result(_public(result, secrets))
            result = {'tools': _public(tools, secrets, redact_keys=False)}
            if isinstance(initialized.get('serverInfo'), dict):
                name = initialized['serverInfo'].get('name')
                if isinstance(name, str):
                    result['server'] = _public(_text(name, 256), secrets)
            return _public_result(result)
        except IntegrationProtocolError:
            raise
        except Exception:
            raise IntegrationProtocolError('invalid_response') from None
        finally:
            if channel is not None:
                try:
                    channel.close()
                except Exception:
                    pass


def _sse_events(data):
    if not isinstance(data, bytes) or len(data) > MAX_BYTES:
        fail('payload_too_large')
    try:
        text = data.decode('utf-8').replace('\r\n', '\n').replace('\r', '\n')
    except UnicodeError:
        fail('invalid_response')
    count = 0
    for block in text.split('\n\n'):
        event, lines = 'message', []
        for line in block.split('\n'):
            if line.startswith('event:'):
                event = line[6:].lstrip(' ')
            elif line.startswith('data:'):
                lines.append(line[5:].lstrip(' '))
        if lines:
            count += 1
            if count > MAX_EVENTS:
                fail('invalid_response')
            yield event, '\n'.join(lines)
