"""Read-only panel integrations for an admitted turn of Steve's native WhatsApp."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import asdict, dataclass, field
from functools import cache, partial
import json
import os
from pathlib import Path
import re
import socket
import struct
from threading import Lock


CONTEXT = 'whatsapp_private'
TOOLS = 'integration_action_tools'
READ = 'integration_action_read'
CONNECTED_ACTION = 'connected_action'
PREFIX = 'doers_whatsapp_panel_'
PROFILE = 'default'
SOCKET = '/run/doers-chief-whatsapp/relay.sock'
PN = re.compile(r'[1-9][0-9]{6,14}@s\.whatsapp\.net')
LID = re.compile(r'[0-9]{4,40}@lid')
ACTION = re.compile(r'[a-z][a-z0-9_]{0,42}')
MAX_REQUEST = 16384
MAX_ACTION_REQUEST = 393216
MAX_RESPONSE = 2 * 1024 * 1024
UNAVAILABLE = 'Esta consulta do painel está indisponível nesta conversa.'


class RelayError(Exception):
    def __init__(self, code='integration_unavailable', status=503):
        super().__init__(code)
        self.code = code
        self.status = status


@dataclass(frozen=True)
class NativeMessage:
    chat: str
    sender: str
    profile: str
    session: str
    message: str


@dataclass
class TurnLease:
    message: NativeMessage
    active: bool = True
    advertised: frozenset = field(default_factory=frozenset)


def is_identifier(value):
    return isinstance(value, str) and 0 < len(value) <= 256 and value.isascii() and all(
        33 <= ord(character) <= 126 for character in value)


def direct_route(chat, sender):
    return (isinstance(chat, str) and isinstance(sender, str) and PN.fullmatch(sender) is not None
            and (chat == sender or LID.fullmatch(chat) is not None))


def native_route(chat, sender):
    # Baileys sends the LID itself when a DM has no alternate phone JID.
    # The relay then resolves only the explicitly provisioned LID/phone pair.
    return direct_route(chat, sender) or (isinstance(chat, str) and chat == sender and LID.fullmatch(chat) is not None)


def native_message(event, source, session):
    original = getattr(event, 'source', None)
    raw = getattr(event, 'raw_message', None)
    receipt = raw.get('readReceiptKey') if isinstance(raw, dict) else None
    message = getattr(event, 'message_id', None)
    profile = getattr(source, 'profile', None) or PROFILE
    chat, sender = getattr(source, 'chat_id', None), getattr(source, 'user_id', None)
    platform = getattr(source, 'platform', None)
    if (getattr(platform, 'value', platform) != 'whatsapp' or getattr(source, 'chat_type', None) != 'dm'
            or getattr(original, 'platform', None) != platform or getattr(original, 'chat_type', None) != 'dm'
            or getattr(original, 'chat_id', None) != chat or getattr(original, 'user_id', None) != sender
            or getattr(event, 'internal', True) or getattr(event, 'inherit_channel_pin', False)
            or getattr(source, 'is_bot', False) or getattr(source, 'profile_route_rejected', False)
            or getattr(source, 'shared_session', False) or profile != PROFILE
            or getattr(original, 'profile', None) not in (None, '', PROFILE)
            or not native_route(chat, sender) or not is_identifier(session) or not is_identifier(message)
            or not isinstance(raw, dict) or raw.get('isGroup') is not False or raw.get('fromOwner') is not False
            or raw.get('fromMe') is True or not isinstance(receipt, dict) or receipt.get('fromMe') is not False
            or (raw.get('chatId'), raw.get('senderId'), raw.get('messageId')) != (chat, sender, message)
            or (receipt.get('remoteJid'), receipt.get('id')) != (chat, message)):
        return None
    return NativeMessage(chat, sender, profile, session, message)


def request_unix(path, payload, timeout, *, peer_uid=None):
    """One bounded frame in each direction. The service derives claims itself."""
    try:
        frame = json.dumps(payload, separators=(',', ':'), allow_nan=False).encode() + b'\n'
        if len(frame) > (MAX_ACTION_REQUEST if payload.get('operation') == CONNECTED_ACTION else MAX_REQUEST):
            raise RelayError('invalid_change', 400)
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(timeout)
            connection.connect(os.fspath(path))
            if peer_uid is not None:
                if not hasattr(socket, 'SO_PEERCRED'):
                    raise RelayError()
                _, uid, _ = struct.unpack('3i', connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                if uid != peer_uid:
                    raise RelayError()
            connection.sendall(frame)
            with connection.makefile('rb') as response:
                result = response.readline(MAX_RESPONSE + 1)
        if len(result) > MAX_RESPONSE or not result.endswith(b'\n'):
            raise RelayError()
        value = json.loads(result)
        if isinstance(value, dict) and set(value) == {'data'} and isinstance(value['data'], dict):
            return value['data']
        if isinstance(value, dict) and set(value) == {'error'} and isinstance(error := value['error'], dict):
            code, status = error.get('code'), error.get('status')
            if isinstance(code, str) and re.fullmatch(r'[a-z0-9_]{1,64}', code) and type(status) is int:
                raise RelayError(code, status)
    except (OSError, ValueError, TypeError, RecursionError, struct.error):
        raise RelayError() from None
    raise RelayError()


@cache
def read_catalog():
    # An immutable release asset generated from C's curated READ_ACTIONS.
    with Path(__file__).with_name('read_catalog.json').open(encoding='utf-8') as asset:
        value = json.load(asset)
    if not isinstance(value, dict) or len(value) > 128:
        raise ValueError('Invalid connected read catalog')
    for name, definition in value.items():
        if (not ACTION.fullmatch(name) or not isinstance(definition, dict)
                or set(definition) != {'description', 'parameters'}
                or not isinstance(definition['description'], str) or not definition['description']
                or not isinstance(definition['parameters'], dict)
                or definition['parameters'].get('type') != 'object'):
            raise ValueError('Invalid connected read catalog')
    return value


def checked_inventory(value, catalog):
    names = value.get('tools') if isinstance(value, dict) else None
    coverage = value.get('coverage') if isinstance(value, dict) else None
    if (coverage not in ('confirmed', 'partial', 'unavailable') or not isinstance(names, list)
            or len(names) > 128 or any(not isinstance(name, str) or not ACTION.fullmatch(name) for name in names)
            or len(set(names)) != len(names) or coverage == 'unavailable' and names):
        raise RelayError('integration_response_invalid', 503)
    return tuple(name for name in names if name in catalog)


_TURN = ContextVar('doers_chief_whatsapp_turn', default=None)
_REGISTRY_LOCK = Lock()
_REGISTERED = set()


@contextmanager
def admitted(event, source, session):
    message = native_message(event, source, session)
    lease = TurnLease(message) if message else None
    token = _TURN.set(lease)
    try:
        yield
    finally:
        if lease is not None:
            lease.active = False  # Invalidate copied contexts from this turn too.
        _TURN.reset(token)


def _gateway_request(message, operation, **fields):
    path = os.environ.get('DOERS_CHIEF_WHATSAPP_SOCKET')
    if path != SOCKET:
        raise RelayError()
    return request_unix(path, {'operation': operation, 'message': asdict(message), **fields},
                        7 if operation == TOOLS else 16)


def _session_matches(message):
    from agent.delegation_context import is_delegated_child_context
    from gateway.session_context import get_session_env

    return (not is_delegated_child_context()
            and get_session_env('HERMES_SESSION_PLATFORM') == 'whatsapp'
            and get_session_env('HERMES_SESSION_ID') == message.session
            and (get_session_env('HERMES_SESSION_PROFILE') or PROFILE) == message.profile
            and get_session_env('HERMES_SESSION_CHAT_ID') == message.chat
            and get_session_env('HERMES_SESSION_USER_ID') == message.sender
            and get_session_env('HERMES_SESSION_ACTOR_ID') == message.sender)


def _execute(name, arguments, *, session_id=None, **_):
    lease = _TURN.get()
    if (lease is None or not lease.active or name not in lease.advertised or not isinstance(arguments, dict)
            or session_id not in (None, lease.message.session)
            or not _session_matches(lease.message)):
        return json.dumps({'error': UNAVAILABLE}, ensure_ascii=False)
    try:
        result = _gateway_request(lease.message, READ, tool_name=name, arguments=arguments)
    except RelayError as error:
        result = {'error': {
            'invalid_change': 'Confira os parâmetros da consulta.',
            'integration_authorization_required': 'Confira as permissões de leitura em Integrações.',
        }.get(error.code, UNAVAILABLE)}
    return json.dumps(result if lease.active else {'error': UNAVAILABLE}, ensure_ascii=False)


def _tool_advertised(name):
    lease = _TURN.get()
    return bool(lease and lease.active and name in lease.advertised and _session_matches(lease.message))


def _register(name, definition):
    from tools.registry import no_cache_check_fn, registry

    tool = PREFIX + name
    with _REGISTRY_LOCK:
        if tool not in _REGISTERED:
            description = 'Consulta pela conta conectada no painel Doers. ' + definition['description']
            registry.register(tool, tool, {
                'name': tool, 'description': description, 'parameters': definition['parameters'],
            }, partial(_execute, name), check_fn=no_cache_check_fn(partial(_tool_advertised, name)),
                description=description, scope=registry.current_scope_key())
            _REGISTERED.add(tool)
    return tool


def explicit_panel_toolsets(enabled):
    return {name for name in (enabled or ()) if name.startswith(PREFIX)}


def filter_tool_names(names, enabled):
    """Keep dynamic schemas out of implicit, unrelated and delegated sets."""
    explicit = explicit_panel_toolsets(enabled)
    allowed = {name for name in explicit if _tool_advertised(name.removeprefix(PREFIX))}
    return {name for name in names if not name.startswith(PREFIX) or name in allowed}


def add_toolsets(native, session_id, inbound_message_id):
    if native is None:
        return None  # Hermes owns implicit toolset selection.
    native = [name for name in native if not name.startswith(PREFIX)]
    lease = _TURN.get()
    if lease is None or not lease.active:
        return native
    lease.advertised = frozenset()
    message = lease.message
    if (message.session, message.message) != (session_id, inbound_message_id) or not _session_matches(message):
        return native
    try:
        catalog = read_catalog()
        names = checked_inventory(_gateway_request(message, TOOLS), catalog)
        toolsets = [_register(name, catalog[name]) for name in names]
    except (RelayError, OSError, ValueError, TypeError):
        return native
    if not lease.active:
        return native
    lease.advertised = frozenset(names)
    return native + toolsets
