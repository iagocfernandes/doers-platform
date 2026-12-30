"""Stage owner-initiated pairing for the original Steve gateway."""
import argparse
import base64
import ctypes
from dataclasses import dataclass, field
from datetime import datetime, timezone
import fcntl
import hashlib
import http.client
import io
import json
import os
from pathlib import Path
import re
import selectors
import signal
import sqlite3
import stat
import subprocess
import sys
from threading import Event, Lock, Thread
import time

from backend.operations import BrokerError
from backend.whatsapp_account import paired_number
from backend.whatsapp_native_policy import PINS_108, NativePolicyObservation, bridge_script_hash, installed_path
from backend.whatsapp_pairing_contract import (
    ACTIVATION_STATUS, ATTEMPT_TOKEN, CANCEL, CUTOVER_JOURNALS, HANDOFF_PREFIX, READY_PREFIX,
    STAGING_PREFIX, START, STATUS, activation_generation, activation_status, session_identity,
)
from backend.whatsapp_status_service import ExistingWhatsAppStatus, identifier, server
from backend.whatsapp_pairing_ticket import MAX_TICKET_BYTES, inspect_start_ticket, protect_process_from_same_uid


QR_SECONDS = 20
ATTEMPT_SECONDS = 120
EVIDENCE_INTERVAL_SECONDS = 5
MAX_LINE_BYTES = 16_384
MAX_HANDOFF_BYTES = 8192
HANDOFF_FIELDS = frozenset(('schema', 'attempt_token', 'organization_id', 'agent_id', 'profile_id',
                            'official_identity', 'ready_identity', 'gateway_pid', 'attempt_started_at', 'confirmed_at',
                            'owner_ticket'))
EVIDENCE_FIELDS = frozenset(('bridge_pid', 'bridge_queue_observed_at', 'bridge_queue_length', 'served_profiles',
                            'gateway_idle_observed_at', 'bridge_log_identity', 'bridge_log_offset'))
GATEWAY_UNIT = 'steve-gateway.service'
ACTIVATION_TIMER = 'doers-whatsapp-native-activation.timer'
PROFILE_NAME = re.compile(r'[a-z0-9][a-z0-9_-]{0,63}')
SETTINGS_CGROUP = re.compile(rb'0::/doerswhatsappsettings\.slice/docker-[a-f0-9]{64}\.scope\n')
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


def settings_peer(pid, proc=Path('/proc')):
    if type(pid) is not int or pid <= 1:
        return False
    try:
        descriptor = os.open(proc / str(pid), os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
        try:
            group = os.open('cgroup', os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=descriptor)
            with os.fdopen(group, 'rb') as stream:
                return SETTINGS_CGROUP.fullmatch(stream.read(4097)) is not None
        finally:
            os.close(descriptor)
    except OSError:
        return False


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
    def __init__(self, session, node, source, node_digest, bridge_digest, observer,
                 activation_file=ACTIVATION_STATUS):
        self.session, self.activation_file = map(absolute, (session, activation_file))
        # The gateway may name its files through the version link or by their real path.
        self.node, self.source = (absolute(installed_path(path)[0]) for path in (node, source))
        self.bridge = absolute(self.source / 'scripts/whatsapp-bridge/bridge.js')
        self.node_digest, self.bridge_digest = node_digest, bridge_digest
        self.observer = observer
        self.processes = NativePolicyObservation(observer.gateway_state.parent, source, node, self.session,
                                                  observer.port, uid=os.geteuid())
        self.verify_release()

    def verify_release(self):
        verify_digest(self.node, self.node_digest, executable=True)
        verify_digest(self.bridge, self.bridge_digest)
        helper = self.bridge.with_name('bridge_auth.js')
        if os.path.lexists(helper):
            verify_digest(helper, PINS_108['scripts/whatsapp-bridge/bridge_auth.js'])
        verify_digest(LIBATOMIC, LIBATOMIC_SHA256, root_owned=True)

    def activation(self):
        return activation_status(self.activation_file)

    def activation_available(self):
        try:
            timer = subprocess.run(['/usr/bin/systemctl', 'show', '-p', 'ActiveState', '--value', ACTIVATION_TIMER],
                                   stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   timeout=1, check=True, env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'})
            return timer.stdout.strip() == b'active'
        except (OSError, subprocess.SubprocessError):
            return False

    def metadata_ready(self):
        try:
            session, parent = self.session.lstat(), self.session.parent.lstat()
            uid = os.geteuid()
            return (stat.S_ISDIR(session.st_mode) and session.st_uid == uid and stat.S_IMODE(session.st_mode) == 0o700 and
                    stat.S_ISDIR(parent.st_mode) and parent.st_uid == uid and not parent.st_mode & 0o022 and
                    os.access(self.session.parent, os.W_OK | os.X_OK))
        except OSError:
            return False

    def active_gateway(self):
        try:
            service = subprocess.run(['/usr/bin/systemctl', 'show', '-p', 'ActiveState', '-p', 'MainPID', GATEWAY_UNIT],
                                     stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                     timeout=1, check=True, env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'})
            values = dict(line.split('=', 1) for line in service.stdout.decode('ascii').splitlines())
            pid = int(values['MainPID'])
            if values['ActiveState'] != 'active' or pid <= 1:
                return None
        except (OSError, ValueError, KeyError, subprocess.SubprocessError):
            return None
        status = self.observer.status()
        if status['state'] == 'connected' and status['connected_number']:
            return status['connected_number'], pid

    def gateway_witness(self, gateway_pid):
        data, observed_at = self.observer.gateway_snapshot()
        profiles = data.get('served_profiles')
        if (data.get('gateway_state') != 'running' or type(data.get('pid')) is not int or
                data['pid'] != gateway_pid or data.get('hermes_home') != str(self.observer.gateway_state.parent) or
                type(data.get('active_agents')) is not int or
                data.get('platforms', {}).get('whatsapp', {}).get('state') != 'connected' or
                not isinstance(profiles, list) or not 1 <= len(profiles) <= 64 or
                not all(isinstance(profile, str) and PROFILE_NAME.fullmatch(profile) for profile in profiles) or
                'default' not in profiles or len(profiles) != len(set(profiles))):
            return None
        idle = data.get('restart_requested') is False and data['active_agents'] == 0 and data.get('active_work') in (None, [])
        return profiles, observed_at, idle

    def bridge_log(self, bridge_pid):
        path = absolute(self.session.parent / 'bridge.log')
        descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        try:
            info = os.fstat(descriptor)
            linked = (self.processes.proc / str(bridge_pid) / 'fd' / '1').stat()
            identity = [info.st_dev, info.st_ino]
            if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or
                    info.st_mode & 0o022 or info.st_nlink != 1 or identity != [linked.st_dev, linked.st_ino]):
                raise ValueError('Invalid original bridge log')
            return identity, info.st_size
        finally:
            os.close(descriptor)

    def activation_evidence(self, gateway_pid):
        """Capture optional pre-drop evidence without stopping the live gateway."""
        try:
            first = self.gateway_witness(gateway_pid)
            if first is None:
                return None
            gateway = self.processes.process(gateway_pid)
            bridge = self.processes.bridge(gateway)
            log_identity, offset = self.bridge_log(bridge['pid'])
            health = self.observer.connected_health()
            queue_observed = int(self.observer.clock())
            current = self.gateway_witness(gateway_pid)
            current_log, current_offset = self.bridge_log(bridge['pid'])
            if (health is None or type(health.get('queueLength')) is not int or
                    current is None or current[0] != first[0] or self.processes.process(gateway_pid) != gateway or
                    log_identity != current_log or current_offset < offset or
                    self.processes.process(bridge['pid']) != bridge):
                return None
            if not first[2] or not current[2] or health['queueLength'] != 0:
                return {}
            return dict(bridge_pid=bridge['pid'], bridge_queue_observed_at=queue_observed, bridge_queue_length=0,
                        served_profiles=current[0], gateway_idle_observed_at=current[1],
                        bridge_log_identity=log_identity, bridge_log_offset=offset)
        except (BrokerError, OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError,
                http.client.HTTPException):
            return None

    def ready_candidate(self, scope):
        parent = self.session.parent
        try:
            if not self.metadata_ready() or self.unreconciled():
                return None
            candidates = list(parent.glob(READY_PREFIX + '*'))
            if len(candidates) != 1:
                return None
            candidate = candidates[0]
            token = candidate.name.removeprefix(READY_PREFIX)
            if not ATTEMPT_TOKEN.fullmatch(token):
                return None
            descriptor = os.open(parent / (HANDOFF_PREFIX + token + '.json'),
                                 os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(descriptor, 'rb') as stream:
                info = os.fstat(stream.fileno())
                uid = os.geteuid()
                if (not stat.S_ISREG(info.st_mode) or info.st_uid != uid or
                        stat.S_IMODE(info.st_mode) != 0o600 or info.st_size > MAX_HANDOFF_BYTES):
                    return None
                raw = stream.read(MAX_HANDOFF_BYTES + 1)
                if len(raw) > MAX_HANDOFF_BYTES:
                    return None
                receipt = json.loads(raw)
            if (not isinstance(receipt, dict) or set(receipt) not in (HANDOFF_FIELDS, HANDOFF_FIELDS | EVIDENCE_FIELDS) or
                    type(receipt['schema']) is not int or receipt['schema'] != 1 or receipt['attempt_token'] != token or
                    tuple(receipt.get(key) for key in ('organization_id', 'agent_id', 'profile_id')) != scope or
                    type(receipt['gateway_pid']) is not int or receipt['gateway_pid'] <= 1 or
                    any(type(receipt[field]) is not int or receipt[field] <= 0
                        for field in ('attempt_started_at', 'confirmed_at')) or
                    receipt['attempt_started_at'] > receipt['confirmed_at'] or
                    not isinstance(receipt['owner_ticket'], str) or len(receipt['owner_ticket']) > MAX_TICKET_BYTES or
                    receipt.get('official_identity') != session_identity(self.session, uid) or
                    receipt.get('ready_identity') != session_identity(candidate, uid)):
                return None
        except (OSError, ValueError, TypeError, RecursionError):
            return None

        # The receipt ties the two persisted identities to this scope even if
        # the official bridge has since stopped.
        number = paired_number(candidate)
        if number and number == paired_number(self.session):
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


def sync_directory(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def write_handoff(candidate, scope, attempt, confirmed_at, evidence=None):
    receipt = dict(zip(('organization_id', 'agent_id', 'profile_id'), scope),
                   schema=1, attempt_token=attempt.token, official_identity=attempt.official_identity,
                   ready_identity=session_identity(candidate, os.geteuid()), gateway_pid=attempt.gateway_pid,
                   attempt_started_at=attempt.started_at, confirmed_at=int(confirmed_at),
                   owner_ticket=attempt.owner_ticket)
    if evidence:
        receipt.update(evidence)
    path = candidate.parent / (HANDOFF_PREFIX + attempt.token + '.json')
    temporary = path.with_suffix('.json.new')
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    with os.fdopen(descriptor, 'w') as stream:
        json.dump(receipt, stream, separators=(',', ':'))
        stream.flush()
        os.fsync(stream.fileno())
    # The random token is unique. Link without replacing an existing receipt.
    os.link(temporary, path, follow_symlinks=False)
    temporary.unlink()
    sync_directory(candidate.parent)

@dataclass
class Attempt:
    actor: str
    id: str
    token: str
    started_at: int
    deadline: float
    expected_number: str
    gateway_pid: int
    official_identity: list[int]
    owner_ticket: str
    evidence: dict = field(default_factory=dict)
    stop: Event = field(default_factory=Event)
    qr: str | None = None
    qr_expires: float = 0
    confirming: bool = False
    finished: bool = False
    outcome: str | None = None


class NativePairingService:
    def __init__(self, organization_id, agent_id, host, *, render=qr_png, promote=exclusive_rename,
                 wall_clock=time.time, monotonic=time.monotonic, replay_path=':memory:'):
        self.scope = identifier(organization_id), identifier(agent_id), 'default'
        self.host, self.render, self.promote = host, render, promote
        self.wall_clock, self.monotonic = wall_clock, monotonic
        self.lock = Lock()
        self.attempt = None
        self.replay = sqlite3.connect(replay_path, check_same_thread=False)
        with self.replay:
            self.replay.execute('''CREATE TABLE IF NOT EXISTS commands (
                key TEXT PRIMARY KEY, actor TEXT NOT NULL, action TEXT NOT NULL, attempt_id TEXT
            )''')
        self.worker = None

    def activation(self):
        try:
            return self.host.activation()
        except (OSError, ValueError, TypeError, RecursionError):
            return {'phase': 'recovery_required', 'attempt_token': None}

    def readiness(self, activation):
        if activation and activation['phase'] == 'activating':
            return 'native_activation_in_progress', None
        if (activation and activation['phase'] == 'recovery_required') or self.host.recovery_required():
            return 'native_pairing_recovery', None
        if not self.host.metadata_ready():
            return 'native_session_metadata_required', None
        if not self.host.activation_available():
            return 'native_activation_unavailable', None
        gateway = self.host.active_gateway()
        return (None, gateway) if gateway else ('native_session_preserved', None)

    def row(self, actor):
        current = self.attempt
        row = dict(id='whatsapp', state='disconnected', configured=True, observed_at=stamp(self.wall_clock()),
                   expires_at=None, qr_data_url=None, can_connect=False, can_disconnect=False, reason_code=None)
        if current and not current.finished:
            row['state'] = 'connecting'
            if current.actor != actor:
                row['reason_code'] = 'pending_command'
                return row
            row['activation_generation'] = activation_generation(current.token)
            if current.stop.is_set():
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
        activation = self.activation()
        candidate = self.host.ready_candidate(self.scope)
        candidate_token = candidate.name.removeprefix(READY_PREFIX) if candidate else None
        known_candidate = candidate_token and self.replay.execute(
            'SELECT 1 FROM commands WHERE action = ? AND attempt_id = ? LIMIT 1', (START, candidate_token)).fetchone()
        reason, _ = self.readiness(activation)
        if reason == 'native_activation_in_progress':
            row.update(state='connecting', reason_code=reason,
                       activation_generation=activation_generation(activation['attempt_token']))
        elif known_candidate and (not activation or activation['phase'] != 'recovery_required'):
            row.update(state='connecting', reason_code='native_activation_pending',
                       activation_generation=activation_generation(candidate_token))
        elif current and current.outcome in ('native_pairing_number_mismatch', 'native_passkey_required'):
            row.update(state='error', reason_code=current.outcome)
        elif reason is not None:
            row.update(state='error' if reason in ('native_pairing_recovery', 'native_session_metadata_required',
                                                   'native_activation_unavailable')
                       else 'disconnected', reason_code=reason)
        elif current and current.outcome and current.outcome != 'native_activation_pending':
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
            token = None
            if operation == STATUS and idempotency_key is None and not kwargs:
                pass
            elif operation == START and set(kwargs) == {'owner_ticket'}:
                token = self.start(actor, identifier(idempotency_key), kwargs['owner_ticket'])
            elif operation == CANCEL and set(kwargs) == {'attempt_id'}:
                self.cancel(actor, identifier(idempotency_key), identifier(kwargs['attempt_id']))
            else:
                raise BrokerError('invalid_change', 400)
            row = self.row(actor)
            if token:
                generation = activation_generation(token)
                if row.get('activation_generation', generation) != generation:
                    row.update(state='error', reason_code='connection_failed', can_connect=False, can_disconnect=False,
                               qr_data_url=None, expires_at=None)
                    row.pop('pairing_attempt_id', None)
                row['activation_generation'] = generation
            return dict(organization_id=organization_id, agent_id=agent_id, profile_id=profile_id,
                        integrations=[row])

    def applied_command(self, key, actor, action):
        previous = self.replay.execute('SELECT actor, action, attempt_id FROM commands WHERE key = ?', (key,)).fetchone()
        if previous and previous[:2] != (actor, action):
            raise BrokerError('idempotency_conflict', 409)
        return previous

    def remember(self, key, actor, action, attempt_id=None):
        with self.replay:
            self.replay.execute('INSERT INTO commands VALUES (?, ?, ?, ?)', (key, actor, action, attempt_id))

    def start(self, actor, key, owner_ticket):
        started_at = int(self.wall_clock())
        try:
            token = inspect_start_ticket(owner_ticket, self.scope, actor, key, started_at=started_at)
        except ValueError:
            raise BrokerError('invalid_change', 400) from None
        previous = self.applied_command(key, actor, START)
        if previous:
            return previous[2]
        if self.attempt and not self.attempt.finished:
            if self.attempt.actor != actor:
                raise BrokerError('pending_command', 409)
            self.remember(key, actor, START, self.attempt.token)
            return self.attempt.token
        if self.attempt and self.attempt.outcome == 'native_passkey_required':
            raise BrokerError('native_passkey_required', 409)
        reason, gateway = self.readiness(self.activation())
        if reason:
            raise BrokerError(reason, 409)
        number, pid = gateway
        official_identity = session_identity(self.host.session, os.geteuid())
        self.remember(key, actor, START, token)
        self.attempt = Attempt(actor, key, token, started_at, self.monotonic() + ATTEMPT_SECONDS,
                               number, pid, official_identity, owner_ticket)
        self.worker = Thread(target=self.run, args=(self.attempt,), daemon=True)
        try:
            self.worker.start()
        except RuntimeError:
            self.worker = None
            self.attempt.finished, self.attempt.outcome = True, 'connection_failed'
        return token

    def cancel(self, actor, key, attempt_id):
        previous = self.applied_command(key, actor, CANCEL)
        if previous:
            if previous[2] != attempt_id:
                raise BrokerError('idempotency_conflict', 409)
            return
        current = self.attempt
        if not current or current.id != attempt_id or current.actor != actor:
            raise BrokerError('pending_command', 409)
        if current.confirming:
            raise BrokerError('pending_command', 409)
        self.remember(key, actor, CANCEL, attempt_id)
        if not current.finished:
            current.stop.set()
            current.qr = None

    def run(self, attempt):
        staging, process = None, None
        outcome = 'connection_failed'
        try:
            reason, gateway = self.readiness(self.activation())
            expected = (attempt.expected_number, attempt.gateway_pid)
            if reason or gateway != expected or attempt.stop.is_set():
                return
            self.refresh_evidence(attempt)
            directory = self.host.session.parent / (STAGING_PREFIX + attempt.token)
            directory.mkdir(mode=0o700)
            staging = directory
            process = self.host.spawn(staging)
            outcome = self.consume(attempt, process, staging)
            if outcome == 'native_activation_pending':
                number = paired_number(staging)
                if number and number != attempt.expected_number:
                    outcome = 'native_pairing_number_mismatch'
                elif (not number or not self.host.metadata_ready() or paired_number(self.host.session) != number or
                      session_identity(self.host.session, os.geteuid()) != attempt.official_identity):
                    outcome = 'native_pairing_recovery'
                else:
                    original_online = self.host.active_gateway() == expected
                    if original_online:
                        self.refresh_evidence(attempt)
                    if original_online or attempt.evidence:
                        confirmed_at = self.wall_clock()
                        candidate = staging.with_name(READY_PREFIX + attempt.token)
                        self.promote(staging, candidate)
                        sync_directory(candidate.parent)
                        write_handoff(candidate, self.scope, attempt, confirmed_at, attempt.evidence)
                    else:
                        outcome = 'native_pairing_recovery'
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

    def refresh_evidence(self, attempt):
        evidence = self.host.activation_evidence(attempt.gateway_pid)
        if evidence is not None:
            attempt.evidence = evidence

    def consume(self, attempt, process, staging):
        started = False
        pending = b''
        next_observation = self.monotonic() + EVIDENCE_INTERVAL_SECONDS
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            while not attempt.stop.is_set():
                now = self.monotonic()
                with self.lock:
                    if attempt.qr and attempt.qr_expires <= now:
                        attempt.qr = None
                remaining = attempt.deadline - now
                if remaining <= 0:
                    return 'qr_expired'
                if now >= next_observation and attempt.qr and not attempt.confirming:
                    self.refresh_evidence(attempt)
                    next_observation = self.monotonic() + EVIDENCE_INTERVAL_SECONDS
                if not selector.select(min(0.5, remaining)):
                    continue
                chunk = os.read(process.stdout.fileno(), 4096)
                if not chunk:
                    code = process.wait(timeout=min(2, max(0.1, remaining)))
                    if self.monotonic() >= attempt.deadline:
                        return 'qr_expired'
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
        self.replay.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for key in ('organization-id', 'agent-id', 'session', 'node', 'source', 'socket', 'gateway-state', 'replay-db'):
        parser.add_argument('--' + key, required=True)
    parser.add_argument('--port', type=int, default=3000)
    parser.add_argument('--peer-uid', type=int, default=999)
    args = parser.parse_args()
    if sys.platform != 'linux' or not 1 <= args.port <= 65535:
        parser.error('The executor requires Linux and an explicit valid port')
    os.umask(0o077)
    protect_process_from_same_uid()
    bridge_digest = os.environ.get('DOERS_PAIRING_BRIDGE_SHA256', '')
    script_hash = bridge_script_hash(installed_path(args.source)[0] / 'scripts/whatsapp-bridge/bridge.js')
    observer = ExistingWhatsAppStatus(args.organization_id, args.agent_id, args.gateway_state,
                                     args.session, args.port, state_uid=os.geteuid(), bridge_hash=script_hash)
    host = NativePairingHost(args.session, args.node, args.source,
                            os.environ.get('DOERS_PAIRING_NODE_SHA256', ''), bridge_digest, observer)
    # Check the PNG dependency before exposing the service.
    from qrcode.image.pure import PyPNGImage  # noqa: F401
    socket_path = absolute(args.socket)
    replay_path = absolute(args.replay_db)
    lock_path = absolute(replay_path.with_name('executor.lock'))
    with os.fdopen(os.open(lock_path, os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600), 'wb') as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        pairing = NativePairingService(args.organization_id, args.agent_id, host, replay_path=replay_path)
        def stop(*_):
            raise SystemExit(0)
        signal.signal(signal.SIGTERM, stop)
        try:
            with server(pairing, socket_path, args.peer_uid, identify_peer=settings_peer) as listener:
                listener.serve_forever()
        finally:
            pairing.close()


if __name__ == '__main__':
    main()
