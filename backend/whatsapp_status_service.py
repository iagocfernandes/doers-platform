"""Status and optional native access configuration of the existing host gateway.

Only the root-owned unit selects the binding, state file and expected session.
The Unix caller cannot select a URL, port, file, profile, command or credential.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import hmac
import http.client
import json
import math
import os
from pathlib import Path
import secrets
import socket
import socketserver
import stat
import struct
import time
from uuid import UUID

from backend.operations import BrokerError
from backend.whatsapp_account import paired_number
from backend.whatsapp_native_contacts import NativeContactRules
from backend.whatsapp_native_groups import NativeGroupRules
from backend.whatsapp_native_policy import read_regular
from backend import whatsapp_pairing_contract as pairing


def identifier(value):
    try:
        if not isinstance(value, str) or str(UUID(value)) != value:
            raise ValueError()
    except (ValueError, TypeError, AttributeError):
        raise BrokerError('invalid_change', 400) from None
    return value


def bridge_token(session, uid):
    """The secret Hermes 1.0 and later keeps beside this session; None for an earlier bridge."""
    path = Path(session) / '.bridge-token'
    if not os.path.lexists(path):
        return None
    raw, _ = read_regular(path, 512, uid)
    token = raw.decode('ascii').strip()
    if path.lstat().st_mode & 0o077 or len(token) < 32 or not token.isprintable() or ' ' in token:
        raise ValueError('Invalid bridge token')
    return token


def bridge_health(connection, session, uid):
    """GET /health. The listener proves it already holds the session's secret before receiving it."""
    def get(path, headers):
        connection.request('GET', path, headers=headers)
        response = connection.getresponse()
        raw = response.read(16385)
        return response.status, json.loads(raw) if response.status == 200 and len(raw) <= 16384 else None

    headers, token = {}, bridge_token(session, uid)
    if token is not None:
        challenge = secrets.token_urlsafe(24)
        status, answer = get('/auth-proof', {'X-Hermes-Bridge-Challenge': challenge})
        if status == 200:
            proof = answer.get('authProof') if isinstance(answer, dict) else None
            expected = hmac.new(token.encode(), challenge.encode(), hashlib.sha256).hexdigest()
            if not isinstance(proof, str) or not hmac.compare_digest(proof.encode(), expected.encode()):
                return None
            headers = {'Authorization': 'Bearer ' + token}
        elif status != 404:  # After a rollback the file stays, but the earlier bridge has no such route.
            return None
    _, data = get('/health', headers)
    return data if isinstance(data, dict) else None


class ExistingWhatsAppStatus:
    def __init__(self, organization_id, agent_id, gateway_state, expected_session, port=3000,
                 *, clock=time.time, state_uid=999, connection_factory=http.client.HTTPConnection,
                 native_policy=None, group_rules=None, contact_rules=None, bridge_hash=None, activation_status_file=None):
        self.scope = (identifier(organization_id), identifier(agent_id), 'default')
        self.gateway_state, self.expected_session = Path(gateway_state), str(expected_session)
        if (not self.gateway_state.is_absolute() or '..' in self.gateway_state.parts or
                not Path(expected_session).is_absolute() or '..' in Path(expected_session).parts or
                type(port) is not int or not 1 <= port <= 65535):
            raise ValueError('Invalid operator status configuration')
        self.port, self.clock, self.state_uid = port, clock, state_uid
        self.connection_factory = connection_factory
        self.native_policy = native_policy
        self.group_rules = group_rules
        self.contact_rules = contact_rules
        self.bridge_hash = bridge_hash
        self.activation_status_file = activation_status_file

    def gateway_snapshot(self):
        for path in (self.gateway_state, *self.gateway_state.parents):
            if path.is_symlink():
                raise ValueError('Invalid state path')
        descriptor = os.open(self.gateway_state, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            info = os.fstat(descriptor)
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != self.state_uid or
                    info.st_mode & 0o022 or info.st_size > 32768):
                raise ValueError('Invalid state metadata')
            with os.fdopen(descriptor, 'rb', closefd=False) as stream:
                raw = stream.read(32769)
            if len(raw) > 32768:
                raise ValueError('Invalid state size')
            data = json.loads(raw)
        finally:
            os.close(descriptor)
        updated = datetime.fromisoformat(data['updated_at'].replace('Z', '+00:00'))
        if updated.tzinfo is None:
            raise ValueError('Unknown state age')
        age = self.clock() - updated.timestamp()
        if not math.isfinite(age) or not -5 <= age <= 75:
            raise ValueError('Unknown state age')
        return data, int(updated.timestamp())

    def gateway(self):
        data, _ = self.gateway_snapshot()
        if data.get('gateway_state') != 'running':
            return 'disconnected'
        return data['platforms']['whatsapp']['state']

    def connected_health(self):
        connection = self.connection_factory('127.0.0.1', self.port, timeout=1.5)
        try:
            data = bridge_health(connection, self.expected_session, self.state_uid)
            if (data is not None and data.get('session') == self.expected_session and
                    data.get('status') == 'connected' and
                    (self.bridge_hash is None or data.get('scriptHash') == self.bridge_hash) and
                    ('authenticated' not in data or data['authenticated'] is True)):
                return data
        finally:
            connection.close()

    def bridge_connected(self):
        return self.connected_health() is not None

    def status(self):
        state, reason = 'error', 'service_unavailable'
        try:
            native = self.gateway()
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            reason = 'stale_status'
        else:
            if native in ('disabled', 'disconnected', 'stopped'):
                state, reason = 'disconnected', None
            elif native == 'connected':
                try:
                    connected = self.bridge_connected()
                except (BrokerError, OSError, ValueError, TypeError, http.client.HTTPException):
                    connected = False
                state, reason = ('connected', None) if connected else ('error', 'bridge_unavailable')
        return dict(id='whatsapp', state=state, configured=True,
                    observed_at=datetime.fromtimestamp(self.clock(), timezone.utc).isoformat(),
                    expires_at=None, qr_data_url=None, can_connect=False, can_disconnect=False,
                    reason_code=reason, connected_number=paired_number(self.expected_session, uid=self.state_uid) if state == 'connected' else None)

    def integration_status(self):
        if self.activation_status_file is None:
            return self.status()
        session = Path(self.expected_session)
        try:
            before = pairing.activation_status(self.activation_status_file)
            identity = pairing.session_identity(session, self.state_uid) if before and before['phase'] == 'connected' else None
        except (OSError, ValueError, TypeError, RecursionError):
            before, identity = None, None
        row = self.status()
        try:
            current = pairing.activation_status(self.activation_status_file)
            if current is None:
                return row
            phase = current['phase']
            if phase == 'connected':
                # The host receipt proves the cutover. Check the promoted inode and
                # current health around the observation before claiming success now.
                if (any(session.parent.glob(pairing.STAGING_PREFIX + '*')) or
                        any(session.parent.glob(pairing.READY_PREFIX + '*'))):
                    return row
                try:
                    official = pairing.session_identity(session, self.state_uid)
                except (OSError, ValueError):
                    official = None
                if (current != before or identity != current['session_identity'] or identity != official or
                        row['state'] != 'connected' or not row['connected_number']):
                    phase = 'unconfirmed'
            row['native_activation'] = dict(phase=phase, generation=pairing.activation_generation(current['attempt_token']))
        except (OSError, ValueError, TypeError, RecursionError):
            row['native_activation'] = dict(phase='recovery_required', generation=None)
        return row

    def request(self, operation, organization_id, agent_id, profile_id='default', actor_id=None,
                idempotency_key=None, **kwargs):
        identifier(actor_id)
        if (organization_id, agent_id, profile_id) != self.scope:
            raise BrokerError('not_found', 404)
        if idempotency_key is not None:
            raise BrokerError('invalid_change', 400)
        scope = dict(zip(('organization_id', 'agent_id', 'profile_id'), self.scope))
        if operation == 'whatsapp_native_group_change' and set(kwargs) == {'body'}:
            if self.group_rules is None or self.status()['state'] != 'connected':
                raise BrokerError('policy_native_groups_unsupported', 409)
            return dict(scope, state=self.group_rules.change(kwargs['body']))
        if operation == 'whatsapp_native_contact_change' and set(kwargs) == {'body'}:
            if (self.contact_rules is None or not self.contact_rules.edits_enabled or
                    self.status()['state'] != 'connected'):
                raise BrokerError('policy_native_contacts_unsupported', 409)
            return dict(scope, state=self.contact_rules.change(kwargs['body']))
        if operation == 'whatsapp_native_policy' and not kwargs:
            if self.native_policy is None or self.status()['state'] != 'connected':
                raise BrokerError('policy_native_unavailable', 503)
            contacts = None
            if self.contact_rules:
                observation = self.native_policy.observe()
                native = observation[0]
                rules = self.group_rules.current(observation)[1] if self.group_rules else None
                contacts = self.contact_rules.current(observation)[0]
            else:
                native, rules = self.group_rules.read() if self.group_rules else (self.native_policy.read(), None)
            result = dict(scope, mode='native', source_state='confirmed', native=native,
                observed_at=datetime.fromtimestamp(self.clock(), timezone.utc).isoformat(),
                capabilities=dict(managed=False, can_edit=False, hot_reload=False))
            if rules is not None:
                result['group_rules'] = rules
            if contacts is not None:
                result['contact_rules'] = contacts
            return result
        if operation == 'integration_status' and not kwargs:
            return dict(scope, integrations=[self.integration_status()])
        raise BrokerError('invalid_change', 400)


def server(observer, path, peer_uid, *, identify_peer=None):
    class Handler(socketserver.StreamRequestHandler):
        def handle(self):
            self.request.settimeout(3)
            pid, uid, _ = struct.unpack('3i', self.request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
            if uid != peer_uid or identify_peer is not None and not identify_peer(pid):
                return
            try:
                raw = self.rfile.readline(4097)
                if len(raw) > 4096 or not raw.endswith(b'\n'):
                    raise BrokerError('invalid_change', 400)
                body = json.loads(raw)
                if not isinstance(body, dict):
                    raise BrokerError('invalid_change', 400)
                result = dict(data=observer.request(**body))
            except BrokerError as error:
                result = dict(error=dict(code=error.code, status=error.status))
            except Exception:
                result = dict(error=dict(code='integration_unavailable', status=503))
            self.wfile.write(json.dumps(result, separators=(',', ':')).encode() + b'\n')
    path = Path(path)
    if not path.is_absolute() or any(parent.is_symlink() for parent in (path, *path.parents)):
        raise ValueError('Invalid observer socket')
    if path.exists():
        if not path.is_socket():
            raise ValueError('Observer socket occupied')
        path.unlink()
    listener = socketserver.UnixStreamServer(str(path), Handler)
    path.chmod(0o660)
    return listener


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ('organization-id', 'agent-id', 'gateway-state', 'expected-session', 'socket'):
        parser.add_argument('--' + name, required=True)
    parser.add_argument('--port', type=int, default=3000)
    parser.add_argument('--peer-uid', type=int, default=999)
    parser.add_argument('--native-home')
    parser.add_argument('--native-source')
    parser.add_argument('--native-node')
    parser.add_argument('--activation-status')
    args = parser.parse_args()
    edit_groups = os.environ.get('DOERS_WHATSAPP_NATIVE_GROUP_EDITS') == '1'
    edit_contacts = os.environ.get('DOERS_WHATSAPP_NATIVE_CONTACT_EDITS') == '1'
    os.umask(0o077)
    options = (args.native_home, args.native_source, args.native_node)
    if (edit_groups or edit_contacts or any(options)) and not all(options):
        parser.error('Native observation requires its explicit home, source and node')
    native = None
    if all(options):
        if Path(args.gateway_state) != Path(args.native_home) / 'gateway_state.json':
            parser.error('Native state and home must refer to the same gateway')
        from backend.whatsapp_native_policy import NativePolicyObservation
        native = NativePolicyObservation(*options, args.expected_session, args.port)
    contacts = NativeContactRules(native, edits_enabled=edit_contacts) if native else None
    observer = ExistingWhatsAppStatus(args.organization_id, args.agent_id,
                                     args.gateway_state, args.expected_session, args.port, native_policy=native,
                                     group_rules=NativeGroupRules(native) if edit_groups else None,
                                     contact_rules=contacts, activation_status_file=args.activation_status)
    with server(observer, args.socket, args.peer_uid) as listener:
        listener.serve_forever()


if __name__ == '__main__':
    main()
