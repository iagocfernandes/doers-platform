"""Stage pairing for the original Steve gateway during an operator-armed window."""
import argparse
import base64
import ctypes
from dataclasses import dataclass, field
from datetime import datetime, timezone
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import selectors
import signal
import stat
import subprocess
import sys
from threading import Event, Lock, Thread
from uuid import uuid4
import time

from backend.operations import BrokerError
from backend.whatsapp_account import paired_number
from backend.whatsapp_pairing_contract import CANCEL, START, STATUS
from backend.whatsapp_status_service import ExistingWhatsAppStatus, identifier, server


QR_SECONDS = 20
ATTEMPT_SECONDS = 120
MAX_LINE_BYTES = 16_384
STAGING_PREFIX = '.doers-whatsapp-pair-'
READY_PREFIX = '.doers-whatsapp-ready-'
READY_TOKEN = re.compile(r'[a-z0-9][a-z0-9-]{7,63}')
CUTOVER_JOURNALS = ('.doers-whatsapp-cutover.json', '.doers-whatsapp-cutover.json.new')
GATEWAY_UNIT = 'steve-gateway.service'
LIBATOMIC = Path(__file__).absolute().parents[1] / 'vendor' / 'libatomic.so.1.2.0'
LIBATOMIC_SHA256 = '9d8a34468e614a71a6427dbabb0ac24eb8cb1e324dc6aa3bf95eb6f59201f000'


def stamp(value):
    return datetime.fromtimestamp(value, timezone.utc).isoformat()


def qr_png(value):
    import qrcode
    from qrcode.image.pure import PyPNGImage

    buffer = io.BytesIO()
    qrcode.make(value, image_factory=PyPNGImage).save(buffer)
    return 'data:image/png;base64,' + base64.b64encode(buffer.getvalue()).decode('ascii')


def absolute(path):
    path = Path(path)
    if not path.is_absolute() or '..' in path.parts or any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError('Invalid host path')
    return path


def verify_digest(path, digest, *, executable=False, root_owned=False):
    if not re.fullmatch(r'[a-f0-9]{64}', digest):
        raise ValueError('Invalid release digest')
    path = absolute(path)
    if root_owned:
        # The loader expands or splits some characters in LD_PRELOAD.
        if not re.fullmatch(r'/[A-Za-z0-9_./-]+', str(path)):
            raise ValueError('Invalid pairing library path')
        for parent in path.parents:
            info = parent.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o022:
                raise ValueError('Untrusted pairing library directory')
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(descriptor, 'rb') as stream:
        info = os.fstat(stream.fileno())
        owners = (0,) if root_owned else (0, os.geteuid())
        writable = 0o022 if root_owned or executable else 0o002
        if (not stat.S_ISREG(info.st_mode) or info.st_uid not in owners or info.st_mode & writable or
                executable and not os.access(path, os.X_OK)):
            raise ValueError('Invalid pairing release metadata')
        if hashlib.file_digest(stream, 'sha256').hexdigest() != digest:
            raise ValueError('Pairing release changed')


def exclusive_rename(source, target):
    # Linux renameat2 avoids replacing even an empty directory created concurrently.
    libc = ctypes.CDLL(None, use_errno=True)
    rename = libc.renameat2
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(-100, os.fsencode(source), -100, os.fsencode(target), 1) != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


class NativePairingHost:
    def __init__(self, session, arm, node, source, node_digest, bridge_digest, port, observer):
        self.session, self.arm, self.node, self.source = map(absolute, (session, arm, node, source))
        self.bridge = absolute(self.source / 'scripts/whatsapp-bridge/bridge.js')
        self.node_digest, self.bridge_digest, self.port = node_digest, bridge_digest, port
        self.observer = observer
        self.verify_release()

    def verify_release(self):
        verify_digest(self.node, self.node_digest, executable=True)
        verify_digest(self.bridge, self.bridge_digest)
        verify_digest(LIBATOMIC, LIBATOMIC_SHA256, root_owned=True)

    def arm_remaining(self):
        try:
            descriptor = os.open(self.arm, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(descriptor, 'rb') as stream:
                info = os.fstat(stream.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_uid != 0 or info.st_mode & 0o133 or info.st_size > 256:
                    return 0
                data = json.loads(stream.read(257))
            deadline = data['expires_at']
            remaining = deadline - time.time() if set(data) == {'expires_at'} and type(deadline) is int else 0
            return remaining if 0 < remaining <= 20 * 60 else 0
        except (OSError, ValueError, TypeError, KeyError, OverflowError):
            return 0

    def metadata_ready(self):
        try:
            session, parent = self.session.lstat(), self.session.parent.lstat()
            uid = os.geteuid()
            return (stat.S_ISDIR(session.st_mode) and session.st_uid == uid and stat.S_IMODE(session.st_mode) == 0o700 and
                    stat.S_ISDIR(parent.st_mode) and parent.st_uid == uid and not parent.st_mode & 0o022 and
                    os.access(self.session.parent, os.W_OK | os.X_OK))
        except OSError:
            return False

    def active_number(self):
        try:
            service = subprocess.run(['/usr/bin/systemctl', 'show', '-p', 'ActiveState', '--value', GATEWAY_UNIT],
                                     stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     timeout=1, check=True, env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'})
            if service.stdout.strip() != b'active':
                return None
        except (OSError, subprocess.SubprocessError):
            return None
        status = self.observer.status()
        return status['connected_number'] if status['state'] == 'connected' else None

    def ready_candidate(self):
        parent = self.session.parent
        try:
            if not self.metadata_ready() or self.unreconciled():
                return None
            candidates = list(parent.glob(READY_PREFIX + '*'))
            if len(candidates) != 1:
                return None
            candidate = candidates[0]
            info = candidate.lstat()
            if (not READY_TOKEN.fullmatch(candidate.name.removeprefix(READY_PREFIX)) or
                    not stat.S_ISDIR(info.st_mode) or info.st_uid != os.geteuid() or
                    stat.S_IMODE(info.st_mode) != 0o700):
                return None
        except OSError:
            return None

        # Only the verified pairing flow promotes to this name. Reconcile the
        # two persisted identities even if the official bridge has since stopped.
        number = paired_number(candidate)
        if number and number == paired_number(self.session) and self.active_number() in (None, number):
            return candidate
        return None

    def unreconciled(self):
        parent = self.session.parent
        return (any(parent.glob(STAGING_PREFIX + '*')) or
                any(os.path.lexists(parent / name) for name in CUTOVER_JOURNALS))

    def recovery_required(self):
        return (self.unreconciled() or
                any(self.session.parent.glob(READY_PREFIX + '*')))

    def spawn(self, staging):
        self.verify_release()
        child_options = dict(cwd=self.bridge.parent, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, start_new_session=True, umask=0o077, env={
                'PATH': '/usr/bin:/bin', 'HOME': str(staging), 'HERMES_HOME': str(staging), 'LANG': 'C.UTF-8',
                'LD_PRELOAD': str(LIBATOMIC),
                'WHATSAPP_DM_POLICY': 'disabled', 'WHATSAPP_GROUP_POLICY': 'disabled',
                'WHATSAPP_FORWARD_OWNER_MESSAGES': 'false', 'WHATSAPP_SEND_READ_RECEIPTS': 'false',
            })
        # The pinned Node can verify its loader without running JS or connecting to WhatsApp.
        version = subprocess.run([str(self.node), '--version'], check=True, timeout=5, **child_options)
        if not re.fullmatch(rb'v[0-9]+\.[0-9]+\.[0-9]+', version.stdout.strip()):
            raise ValueError('Invalid pairing Node version')
        return subprocess.Popen([str(self.node), str(self.bridge), '--pair-only', '--pair-json',
                                 '--session', str(staging), '--mode', 'bot'], **child_options)


@dataclass
class Attempt:
    actor: str
    id: str
    deadline: float
    expected_number: str
    stop: Event = field(default_factory=Event)
    qr: str | None = None
    qr_expires: float = 0
    confirming: bool = False
    finished: bool = False
    outcome: str | None = None


class NativePairingService:
    def __init__(self, organization_id, agent_id, host, *, render=qr_png, promote=exclusive_rename,
                 wall_clock=time.time, monotonic=time.monotonic):
        self.scope = identifier(organization_id), identifier(agent_id), 'default'
        self.host, self.render, self.promote = host, render, promote
        self.wall_clock, self.monotonic = wall_clock, monotonic
        self.lock = Lock()
        self.attempt = None
        self.seen = {}
        self.worker = None

    def readiness(self):
        if self.host.recovery_required():
            return 'native_pairing_recovery', None
        if not self.host.arm_remaining():
            return 'native_maintenance_required', None
        if not self.host.metadata_ready():
            return 'native_session_metadata_required', None
        number = self.host.active_number()
        return (None, number) if number else ('native_session_preserved', None)

    def row(self, actor):
        current = self.attempt
        row = dict(id='whatsapp', state='disconnected', configured=True, observed_at=stamp(self.wall_clock()),
                   expires_at=None, qr_data_url=None, can_connect=False, can_disconnect=False, reason_code=None)
        if current and not current.finished:
            row['state'] = 'connecting'
            if current.actor != actor:
                row['reason_code'] = 'pending_command'
            elif not self.host.arm_remaining() or current.stop.is_set():
                row['reason_code'] = 'native_pairing_cancelling'
            elif current.confirming:
                row['reason_code'] = 'native_pairing_confirming'
            else:
                row.update(can_disconnect=True, pairing_attempt_id=current.id)
                remaining = min(current.qr_expires, current.deadline) - self.monotonic()
                if current.qr and remaining > 0:
                    row.update(state='qr_pending', qr_data_url=current.qr,
                               expires_at=stamp(self.wall_clock() + remaining))
                elif current.qr_expires:
                    row['reason_code'] = 'native_qr_refreshing'
            return row
        reason, _ = self.readiness()
        if self.host.ready_candidate():
            row.update(state='connecting', reason_code='native_activation_pending')
        elif current and current.outcome in ('native_pairing_number_mismatch', 'native_passkey_required'):
            row.update(state='error', reason_code=current.outcome)
        elif reason is not None:
            row.update(state='error' if reason in ('native_pairing_recovery', 'native_session_metadata_required')
                       else 'disconnected', reason_code=reason)
        elif current and current.outcome:
            row.update(state='expired' if current.outcome == 'qr_expired' else 'error',
                       reason_code=current.outcome, can_connect=True)
        else:
            row['can_connect'] = True
        return row

    def request(self, operation, organization_id, agent_id, profile_id='default', actor_id=None,
                idempotency_key=None, **kwargs):
        actor = identifier(actor_id)
        if (organization_id, agent_id, profile_id) != self.scope:
            raise BrokerError('not_found', 404)
        with self.lock:
            if operation == STATUS and idempotency_key is None and not kwargs:
                pass
            elif operation == START and not kwargs:
                self.start(actor, identifier(idempotency_key))
            elif operation == CANCEL and set(kwargs) == {'attempt_id'}:
                identifier(idempotency_key)
                self.cancel(actor, identifier(kwargs['attempt_id']))
            else:
                raise BrokerError('invalid_change', 400)
            return dict(organization_id=organization_id, agent_id=agent_id, profile_id=profile_id,
                        integrations=[self.row(actor)])

    def start(self, actor, key):
        if key in self.seen:
            if self.seen[key] != actor:
                raise BrokerError('idempotency_conflict', 409)
            return
        if len(self.seen) == 128:
            raise BrokerError('pending_command', 409)
        if self.attempt and not self.attempt.finished:
            if self.attempt.actor != actor:
                raise BrokerError('pending_command', 409)
            self.seen[key] = actor
            return
        if self.attempt and self.attempt.outcome == 'native_passkey_required':
            raise BrokerError('native_passkey_required', 409)
        reason, number = self.readiness()
        if reason:
            raise BrokerError(reason, 409)
        duration = min(ATTEMPT_SECONDS, self.host.arm_remaining())
        if duration <= 1:
            raise BrokerError('native_maintenance_required', 409)
        self.attempt = Attempt(actor, key, self.monotonic() + duration, number)
        self.seen[key] = actor
        self.worker = Thread(target=self.run, args=(self.attempt,), daemon=True)
        self.worker.start()

    def cancel(self, actor, attempt_id):
        current = self.attempt
        if not current or current.id != attempt_id or current.actor != actor:
            raise BrokerError('pending_command', 409)
        if current.confirming:
            raise BrokerError('pending_command', 409)
        if not current.finished:
            current.stop.set()
            current.qr = None

    def run(self, attempt):
        staging, process = None, None
        outcome = 'connection_failed'
        try:
            reason, number = self.readiness()
            if reason or number != attempt.expected_number or attempt.stop.is_set():
                return
            directory = self.host.session.parent / (STAGING_PREFIX + uuid4().hex)
            directory.mkdir(mode=0o700)
            staging = directory
            process = self.host.spawn(staging)
            outcome = self.consume(attempt, process, staging)
            if outcome == 'native_activation_pending':
                number = paired_number(staging)
                if number and number != attempt.expected_number:
                    outcome = 'native_pairing_number_mismatch'
                elif (not number or not self.host.arm_remaining() or not self.host.metadata_ready() or
                      self.host.active_number() != attempt.expected_number):
                    outcome = 'native_pairing_recovery'
                else:
                    candidate = staging.with_name(READY_PREFIX + staging.name.removeprefix(STAGING_PREFIX))
                    self.promote(staging, candidate)
                    directory = os.open(self.host.session.parent, os.O_RDONLY | os.O_DIRECTORY)
                    try:
                        os.fsync(directory)
                    finally:
                        os.close(directory)
        except (OSError, ValueError, ImportError, AttributeError, subprocess.SubprocessError):
            outcome = 'connection_failed'
        finally:
            if process is not None and process.poll() is None:
                try:
                    process.kill()
                    process.wait(timeout=2)
                except (OSError, subprocess.SubprocessError):
                    outcome = 'native_pairing_recovery'
            if process is not None and process.stdout is not None:
                process.stdout.close()
            if staging is not None and staging.exists():
                try:
                    # Keep any partially written native credentials for reconciliation.
                    staging.rmdir()
                except OSError:
                    if outcome not in ('native_pairing_number_mismatch', 'native_passkey_required'):
                        outcome = 'native_pairing_recovery'
            with self.lock:
                attempt.qr = None
                attempt.finished = True
                attempt.outcome = outcome if not attempt.stop.is_set() or outcome == 'native_pairing_recovery' else None

    def consume(self, attempt, process, staging):
        started = False
        pending = b''
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            while not attempt.stop.is_set() and self.host.arm_remaining():
                now = self.monotonic()
                with self.lock:
                    if attempt.qr and attempt.qr_expires <= now:
                        attempt.qr = None
                remaining = attempt.deadline - now
                if remaining <= 0:
                    return 'qr_expired'
                if not selector.select(min(0.5, remaining)):
                    continue
                chunk = os.read(process.stdout.fileno(), 4096)
                if not chunk:
                    code = process.wait(timeout=min(2, max(0.1, remaining)))
                    return 'native_activation_pending' if code == 0 and attempt.confirming else 'connection_failed'
                lines = (pending + chunk).split(b'\n')
                pending = lines.pop()
                if len(pending) > MAX_LINE_BYTES:
                    return 'connection_failed'
                for line in lines:
                    if len(line) > MAX_LINE_BYTES:
                        return 'connection_failed'
                    try:
                        event = json.loads(line)
                    except (ValueError, RecursionError):
                        continue
                    if not isinstance(event, dict):
                        continue
                    kind = event.get('event')
                    if kind == 'started':
                        if started or event.get('session') != str(staging):
                            return 'connection_failed'
                        started = True
                    elif started and kind == 'error':
                        return 'native_passkey_required' if event.get('error') == 'passkey_required' else 'connection_failed'
                    elif started and kind == 'connected':
                        with self.lock:
                            if attempt.stop.is_set():
                                return 'connection_failed'
                            attempt.confirming = True
                            attempt.qr = None
                    elif started and kind == 'qr' and not attempt.confirming:
                        value = event.get('qr')
                        if not isinstance(value, str) or not 20 <= len(value) <= 1024 or not value.isascii():
                            return 'connection_failed'
                        expiry = self.monotonic() + QR_SECONDS
                        image = self.render(value)
                        with self.lock:
                            if not attempt.stop.is_set():
                                attempt.qr, attempt.qr_expires = image, expiry
        return 'connection_failed'

    def close(self):
        with self.lock:
            if self.attempt and not self.attempt.confirming:
                self.attempt.stop.set()
        if self.worker:
            self.worker.join(timeout=3)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ('organization-id', 'agent-id', 'session', 'arm', 'node', 'source', 'socket', 'gateway-state'):
        parser.add_argument('--' + key, required=True)
    parser.add_argument('--port', type=int, default=3000)
    parser.add_argument('--peer-uid', type=int, default=999)
    args = parser.parse_args()
    if sys.platform != 'linux' or not 1 <= args.port <= 65535:
        parser.error('The executor requires Linux and an explicit valid port')
    os.umask(0o077)
    bridge_digest = os.environ.get('DOERS_PAIRING_BRIDGE_SHA256', '')
    observer = ExistingWhatsAppStatus(args.organization_id, args.agent_id, args.gateway_state,
                                     args.session, args.port, state_uid=os.geteuid(), bridge_hash=bridge_digest[:16])
    host = NativePairingHost(args.session, args.arm, args.node, args.source,
                            os.environ.get('DOERS_PAIRING_NODE_SHA256', ''), bridge_digest, args.port, observer)
    # Check the PNG dependency before exposing the service.
    from qrcode.image.pure import PyPNGImage  # noqa: F401
    socket_path = absolute(args.socket)
    lock_path = absolute(socket_path.with_name('executor.lock'))
    with os.fdopen(os.open(lock_path, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600), 'wb') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        pairing = NativePairingService(args.organization_id, args.agent_id, host)
        def stop(*_):
            raise SystemExit(0)
        signal.signal(signal.SIGTERM, stop)
        try:
            with server(pairing, socket_path, args.peer_uid) as listener:
                listener.serve_forever()
        finally:
            pairing.close()


if __name__ == '__main__':
    main()
