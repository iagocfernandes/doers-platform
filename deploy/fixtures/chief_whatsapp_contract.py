"""Executable contract for the original Steve's native WhatsApp integration handoff."""

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
import re

from backend.operations import BrokerError


CONTEXT = 'whatsapp_private'
TOOLS = 'integration_action_tools'
READ = 'integration_action_read'
PREFIX = 'doers_whatsapp_panel_'
PROFILE = re.compile(r'[a-z0-9][a-z0-9_-]{0,63}')
PN = re.compile(r'[1-9][0-9]{6,14}@s\.whatsapp\.net')
LID = re.compile(r'[0-9]{4,40}@lid')


@dataclass(frozen=True)
class Peer:
    uid: int
    pid: int
    started: int


@dataclass(frozen=True)
class Binding:
    organization: str
    agent: str
    profile: str
    actor: str


@dataclass(frozen=True)
class NativeMessage:
    chat: str
    sender: str
    profile: str
    session: str
    message: str


def _nonempty(value):
    return isinstance(value, str) and 0 < len(value) <= 256


def _matches(pattern, value):
    return isinstance(value, str) and pattern.fullmatch(value) is not None


def _direct_route(chat, sender):
    # A PN chat must name that exact number. A LID chat needs a verified PN from
    # the native bridge plus an explicit binding for that exact LID/PN pair.
    return _matches(PN, sender) and (chat == sender or _matches(LID, chat))


def native_message(event, source, session):
    """Use the event admitted by the native gateway, never message text or display names."""
    original = getattr(event, 'source', None)
    raw = getattr(event, 'raw_message', None)
    message = getattr(event, 'message_id', None)
    profile = getattr(source, 'profile', None)
    profile = 'default' if profile is None or profile == '' else profile
    chat, sender = getattr(source, 'chat_id', None), getattr(source, 'user_id', None)
    platform = getattr(source, 'platform', None)
    if (getattr(platform, 'value', platform) != 'whatsapp' or getattr(source, 'chat_type', None) != 'dm'
            or getattr(original, 'platform', None) != platform or getattr(original, 'chat_type', None) != 'dm'
            or getattr(original, 'chat_id', None) != chat or getattr(original, 'user_id', None) != sender
            or getattr(event, 'internal', True) or getattr(source, 'is_bot', False)
            or getattr(source, 'profile_route_rejected', False) or getattr(source, 'shared_session', False)
            or not _matches(PROFILE, profile) or not _direct_route(chat, sender)
            or not _nonempty(session) or not _nonempty(message) or not isinstance(raw, dict)
            or raw.get('isGroup') is not False or raw.get('fromOwner') is not False or raw.get('fromMe') is True
            or (raw.get('chatId'), raw.get('senderId'), raw.get('messageId')) != (chat, sender, message)):
        return None
    declared = getattr(original, 'profile', None)
    if declared not in (None, '', profile):
        return None
    return NativeMessage(chat, sender, profile, session, message)


class Relay:
    """Translate a verified native sender to C's actor scope on every request.

    The transport supplies peer credentials separately from the request frame.
    resolve_binding must read current host-owned identity and membership policy.
    """

    def __init__(self, gateway_peer, resolve_binding, settings, read_actions):
        self.gateway_peer = gateway_peer
        self.resolve_binding = resolve_binding
        self.settings = settings
        self.read_actions = frozenset(read_actions)

    def request(self, peer, message, operation, **fields):
        expected = self.gateway_peer()
        if not isinstance(expected, Peer) or expected.pid < 2 or expected.started < 1 or peer != expected:
            raise BrokerError('integration_access_denied', 403)
        if (not isinstance(message, NativeMessage) or not _direct_route(message.chat, message.sender)
                or not _matches(PROFILE, message.profile) or not _nonempty(message.session)
                or not _nonempty(message.message)):
            raise BrokerError('integration_access_denied', 403)
        binding = self.resolve_binding(message.profile, message.chat, message.sender)
        if not isinstance(binding, Binding) or binding.profile != message.profile:
            raise BrokerError('integration_access_denied', 403)
        scope = {'context': CONTEXT, 'actor_id': binding.actor, 'profile_id': binding.profile}
        target = (binding.organization, binding.agent)
        if operation == TOOLS and not fields:
            result = self.settings.request(TOOLS, *target, **scope)
            names = result.get('tools') if isinstance(result, dict) else None
            coverage = result.get('coverage') if isinstance(result, dict) else None
            if (coverage not in ('confirmed', 'partial', 'unavailable') or not isinstance(names, list)
                    or len(names) > 256 or any(not _matches(PROFILE, name) for name in names)
                    or len(names) != len(set(names)) or coverage == 'unavailable' and names):
                raise BrokerError('integration_response_invalid', 503)
            # This slice exposes reads. Writes require a native approval receipt
            # recognized and consumed by C before an action can be advertised.
            return {'tools': [name for name in names if name in self.read_actions], 'coverage': coverage}
        if operation == READ and fields.keys() == {'tool_name', 'arguments'}:
            name, arguments = fields['tool_name'], fields['arguments']
            if isinstance(name, str) and name in self.read_actions and isinstance(arguments, dict):
                return self.settings.request(READ, *target, **scope, tool_name=name, arguments=arguments)
        raise BrokerError('integration_context_unsupported', 403)


@dataclass
class TurnLease:
    message: NativeMessage
    active: bool = True


class NativeTurns:
    """Per-turn gateway context shared by discovery and the native tool handler."""

    def __init__(self, request):
        self.request = request
        self.active = ContextVar('chief_whatsapp_panel_turn', default=None)

    @contextmanager
    def from_admitted_event(self, event, source, session):
        message = native_message(event, source, session)
        lease = TurnLease(message) if message else None
        marker = self.active.set(lease)
        try:
            yield
        finally:
            if lease:
                lease.active = False  # also invalidate copies already in worker threads
            self.active.reset(marker)

    def _message(self, session, inbound_message):
        lease = self.active.get()
        if lease and lease.active and (lease.message.session, lease.message.message) == (session, inbound_message):
            return lease.message

    def toolsets(self, native, session, inbound_message):
        # None retains Hermes's own default behavior. Resolve it in Hermes
        # before attempting to append dynamic toolsets.
        if native is None:
            return None
        existing = [name for name in native if not name.startswith(PREFIX)]
        message = self._message(session, inbound_message)
        if message is None:
            return existing
        try:
            inventory = self.request(message, TOOLS)
            return existing + [PREFIX + name for name in inventory['tools']]
        except (BrokerError, OSError, KeyError, TypeError):
            return existing

    def execute(self, name, arguments, *, session, inbound_message):
        message = self._message(session, inbound_message)
        if message is None or not isinstance(name, str) or not name.startswith(PREFIX):
            raise BrokerError('integration_access_denied', 403)
        # C checks the current actor's account and capability again here.
        return self.request(message, READ, tool_name=name.removeprefix(PREFIX), arguments=arguments)
