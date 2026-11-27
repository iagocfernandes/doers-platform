#!/usr/bin/env python3
"""Root-only cutover for a confirmed native WhatsApp staging session.

Runbook (operator, never the panel or the phone owner):

1. Before arming or scanning, run ``--check-qr`` while the original gateway is
   live.  This read-only gate requires its session directory to be exactly
   ``0700`` and the installed pairing unit to be inactive; it does not require
   or create a staging candidate.
2. After the scan, stop the pairing executor and leave exactly one sibling
   ``.doers-whatsapp-ready-*`` directory.  While the original gateway is still
   live, run ``--check``; it verifies the pinned bridge, empty native queue,
   exact session and same phone without mutating either session.
3. Stop ``steve-gateway.service``, remove the expired pairing arm, then run
   ``whatsapp_native_pairing_cutover.py --apply --maintenance-approved``.
4. The executor compares the old and candidate phone identities, atomically
   exchanges the complete session directories, starts the gateway and accepts
   only fresh native state plus exact-session ``/health`` from the pinned bridge.

The previous complete session is retained as ``.doers-whatsapp-rollback-*``.
The normal cutover restores and verifies the previous session on failure.
For a previously validated staging session followed by 401/device_removed,
use --check-recovery and then --apply --maintenance-approved
--recover-device-removed with the root-owned recovery receipt. That path
preserves both directories and resumes toward the candidate without restarting
a revoked device. The fsynced journal binds both modes to directory identities.
"""
import argparse
import ctypes
import errno
import fcntl
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import signal
import socket
import stat
import subprocess
import sys
import time

from backend.whatsapp_account import paired_number
from backend.whatsapp_status_service import ExistingWhatsAppStatus


MANIFEST = Path('/etc/doers/whatsapp-native-pairing-cutover.json')
GATEWAY_UNIT = 'steve-gateway.service'
PAIRING_UNIT = 'doers-whatsapp-native-pairing.service'
PAIRING_ARM = Path('/run/doers-whatsapp-pairing-arm.json')
RECOVERY_RECEIPT = Path('/run/doers-whatsapp-cutover-recovery.json')
RECOVERY_MODE = 'device_removed'
RECOVERY_QUEUE_KEYS = frozenset(('bridge', 'hermes', 'office', 'cron', 'deliveries'))
MAX_DRAIN_AGE = 600
FAILED_GATEWAY = {'LoadState': 'loaded', 'ActiveState': 'failed', 'SubState': 'failed', 'MainPID': 0}
SERVICE_UID = 999
READY = re.compile(r'\.doers-whatsapp-ready-([a-z0-9][a-z0-9-]{7,63})')
SHA256 = re.compile(r'[a-f0-9]{64}')
BRIDGE_HASH = re.compile(r'[a-f0-9]{16}')
MAX_JSON = 32_768
MAX_VERSION_BYTES = 128 * 1024
VERIFY_SECONDS = 90
RENAME_NOREPLACE = 1
RENAME_EXCHANGE = 2


class CutoverError(RuntimeError):
    """A stable, non-secret operational failure code."""


def need(condition, code):
    if not condition:
        raise CutoverError(code)


def safe_absolute(path):
    path = Path(path)
    need(path.is_absolute() and '..' not in path.parts, 'unsafe_path')
    need(not any(item.is_symlink() for item in (path, *path.parents)), 'symlink_path_rejected')
    return path


def secure_regular(path, owner_uid, *, private=False, maximum=MAX_JSON):
    path = safe_absolute(path)
    descriptor = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        info = os.fstat(descriptor)
        need(stat.S_ISREG(info.st_mode) and info.st_uid == owner_uid, 'untrusted_file')
        need(not info.st_mode & 0o022, 'writable_trusted_file')
        if private:
            need(not info.st_mode & 0o077, 'private_file_permissions')
        need(0 < info.st_size <= maximum, 'invalid_file_size')
        raw = os.read(descriptor, maximum + 1)
        need(len(raw) <= maximum, 'invalid_file_size')
        return raw
    finally:
        os.close(descriptor)


def load_json(path, owner_uid, *, private=False):
    try:
        value = json.loads(secure_regular(path, owner_uid, private=private))
    except (OSError, ValueError, TypeError, RecursionError) as error:
        raise CutoverError('invalid_json_file') from error
    need(isinstance(value, dict), 'invalid_json_file')
    return value


def load_manifest(path=MANIFEST, *, root_uid=0):
    data = load_json(path, root_uid, private=True)
    expected = {
        'schema', 'organization_id', 'agent_id', 'session', 'gateway_state', 'port',
        'bridge_script_hash', 'version_file', 'version_sha256',
    }
    need(set(data) == expected and data['schema'] == 1, 'invalid_manifest')
    for key in ('organization_id', 'agent_id'):
        need(isinstance(data[key], str), 'invalid_manifest')
    session = safe_absolute(data['session'])
    gateway_state = safe_absolute(data['gateway_state'])
    version_file = safe_absolute(data['version_file'])
    need(type(data['port']) is int and 1 <= data['port'] <= 65535, 'invalid_manifest')
    need(isinstance(data['bridge_script_hash'], str) and BRIDGE_HASH.fullmatch(data['bridge_script_hash']),
         'invalid_manifest')
    digest = data['version_sha256']
    need(isinstance(digest, str) and SHA256.fullmatch(digest), 'invalid_manifest')
    need(hashlib.sha256(secure_regular(version_file, root_uid, maximum=MAX_VERSION_BYTES)).hexdigest() == digest,
         'release_version_changed')
    return Config(data['organization_id'], data['agent_id'], session, gateway_state,
                  data['port'], data['bridge_script_hash'])


class Config:
    def __init__(self, organization_id, agent_id, session, gateway_state, port, bridge_script_hash):
        self.organization_id = organization_id
        self.agent_id = agent_id
        self.session = Path(session)
        self.gateway_state = Path(gateway_state)
        self.port = port
        self.bridge_script_hash = bridge_script_hash


def private_session_identity(session, expected_uid):
    session = safe_absolute(session)
    info = session.stat()
    need(stat.S_ISDIR(info.st_mode) and info.st_uid == expected_uid and
         stat.S_IMODE(info.st_mode) == 0o700,
         'private_session_metadata_invalid')
    return [info.st_dev, info.st_ino]


def renameat2(source, target, flag):
    need(sys.platform == 'linux', 'linux_renameat2_required')
    libc = ctypes.CDLL(None, use_errno=True)
    try:
        rename = libc.renameat2
    except AttributeError as error:
        raise CutoverError('linux_renameat2_required') from error
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    rename.restype = ctypes.c_int
    if rename(-100, os.fsencode(source), -100, os.fsencode(target), flag) != 0:
        code = ctypes.get_errno()
        raise OSError(code, os.strerror(code))


def exchange_directories(source, target):
    renameat2(source, target, RENAME_EXCHANGE)


def rename_noreplace(source, target):
    renameat2(source, target, RENAME_NOREPLACE)


def fsync_directory(path):
    descriptor = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(descriptor)
    finally:
        os.close(descriptor)


def systemd_state(unit):
    need(unit in (GATEWAY_UNIT, PAIRING_UNIT), 'unexpected_unit')
    result = subprocess.run(
        ['/usr/bin/systemctl', 'show', unit, '--property=LoadState', '--property=ActiveState',
         '--property=SubState', '--property=MainPID', '--no-pager'],
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        timeout=5, check=False, env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'},
    )
    need(result.returncode == 0, 'unit_state_unavailable')
    try:
        values = dict(line.split('=', 1) for line in result.stdout.decode('ascii').splitlines())
        values['MainPID'] = int(values['MainPID'])
    except (UnicodeError, ValueError, KeyError) as error:
        raise CutoverError('unit_state_unavailable') from error
    need(set(values) == {'LoadState', 'ActiveState', 'SubState', 'MainPID'}, 'unit_state_unavailable')
    return values


def require_inactive(unit, state_reader=systemd_state):
    state = state_reader(unit)
    need(state == {'LoadState': 'loaded', 'ActiveState': 'inactive', 'SubState': 'dead', 'MainPID': 0},
         'pairing_unit_not_stopped' if unit == PAIRING_UNIT else 'gateway_not_stopped')


def systemctl(action, unit):
    need(action in ('start', 'stop') and unit == GATEWAY_UNIT, 'unexpected_service_action')
    result = subprocess.run(
        ['/usr/bin/systemctl', action, unit], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL, timeout=120, check=False,
        env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'},
    )
    need(result.returncode == 0, 'gateway_' + action + '_failed')


def port_is_free(port):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as stream:
            stream.settimeout(0.5)
            return stream.connect_ex(('127.0.0.1', port)) == errno.ECONNREFUSED
    except OSError:
        return False


class GatewayProbe:
    def __init__(self, config, service_uid=SERVICE_UID, *, connection_factory=http.client.HTTPConnection):
        self.config = config
        self.service_uid = service_uid
        self.connection_factory = connection_factory
        self.observer = ExistingWhatsAppStatus(
            config.organization_id, config.agent_id, config.gateway_state, str(config.session),
            config.port, state_uid=service_uid, bridge_hash=config.bridge_script_hash,
        )

    def health(self):
        connection = self.connection_factory('127.0.0.1', self.config.port, timeout=1.5)
        try:
            connection.request('GET', '/health')
            response = connection.getresponse()
            raw = response.read(16_385)
            if response.status != 200 or len(raw) > 16_384:
                return None
            value = json.loads(raw)
            return value if isinstance(value, dict) else None
        except (OSError, ValueError, TypeError, http.client.HTTPException):
            return None
        finally:
            connection.close()

    def connected(self, expected_number):
        status = self.observer.status()
        if status.get('state') != 'connected' or status.get('connected_number') != expected_number:
            return False
        health = self.health()
        return bool(
            health and health.get('status') == 'connected' and
            health.get('session') == str(self.config.session) and
            health.get('scriptHash') == self.config.bridge_script_hash and
            type(health.get('queueLength')) is int and health['queueLength'] == 0 and
            ('authenticated' not in health or health['authenticated'] is True) and
            paired_number(self.config.session, uid=self.service_uid) == expected_number
        )


class Journal:
    def __init__(self, path, owner_uid=0):
        self.path = path
        self.owner_uid = owner_uid

    def read(self):
        temporary = self.path.with_name(self.path.name + '.new')
        if temporary.exists() or temporary.is_symlink():
            try:
                pending = load_json(temporary, self.owner_uid, private=True)
            except (CutoverError, OSError, ValueError, TypeError) as error:
                raise CutoverError('cutover_journal_temporary_invalid') from error
            if self.path.exists():
                current = load_json(self.path, self.owner_uid, private=True)
                stable = lambda row: {key: value for key, value in row.items() if key != 'phase'}
                need(stable(pending) == stable(current), 'cutover_journal_temporary_conflict')
            os.replace(temporary, self.path)
            fsync_directory(self.path.parent)
        return load_json(self.path, self.owner_uid, private=True)

    def write(self, value):
        raw = (json.dumps(value, sort_keys=True, separators=(',', ':')) + '\n').encode()
        temporary = self.path.with_name(self.path.name + '.new')
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        try:
            with os.fdopen(descriptor, 'wb') as stream:
                os.fchown(stream.fileno(), self.owner_uid, -1)
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(temporary, self.path)
            fsync_directory(self.path.parent)
        finally:
            temporary.unlink(missing_ok=True)

class Cutover:
    def __init__(self, config, *, service_uid=SERVICE_UID, root_uid=0, state_reader=systemd_state,
                 service_action=systemctl, free_port=port_is_free, exchange=exchange_directories,
                 move=rename_noreplace, probe=None, arm=PAIRING_ARM,
                 monotonic=time.monotonic, sleep=time.sleep, recovery_receipt=RECOVERY_RECEIPT,
                 clock=time.time):
        self.config = config
        self.service_uid = service_uid
        self.root_uid = root_uid
        self.state_reader = state_reader
        self.service_action = service_action
        self.free_port = free_port
        self.exchange = exchange
        self.move = move
        self.probe = probe or GatewayProbe(config, service_uid)
        self.arm = Path(arm)
        self.monotonic = monotonic
        self.sleep = sleep
        self.recovery_receipt = Path(recovery_receipt)
        self.clock = clock
        self.parent = config.session.parent
        self.journal = Journal(self.parent / '.doers-whatsapp-cutover.json', root_uid)

    def inactive(self, unit):
        require_inactive(unit, self.state_reader)

    def check_parent(self):
        info = safe_absolute(self.parent).stat()
        need(stat.S_ISDIR(info.st_mode) and info.st_uid == self.service_uid and
             info.st_mode & 0o300 == 0o300 and not info.st_mode & 0o022, 'session_parent_metadata_invalid')

    def check_disarmed(self):
        self.check_parent()
        need(not self.arm.exists() and not self.arm.is_symlink(), 'pairing_arm_not_removed')
        self.inactive(PAIRING_UNIT)

    def preflight(self, *, allow_failed=False):
        self.check_disarmed()
        failed = allow_failed and self.state_reader(GATEWAY_UNIT) == FAILED_GATEWAY
        if not failed:
            self.inactive(GATEWAY_UNIT)
        need(self.free_port(self.config.port), 'gateway_port_not_free')
        return failed

    def validate_recovery_receipt(self, record):
        receipt = load_json(self.recovery_receipt, self.root_uid, private=True)
        expected = {'schema', 'session', 'candidate', 'old_identity', 'new_identity',
                    'bridge_script_hash', 'status_code', 'reason', 'removed_at',
                    'bridge_queue_observed_at', 'queues_drained_at', 'queues'}
        need(set(receipt) == expected and type(receipt['schema']) is int and receipt['schema'] == 1,
             'invalid_device_removed_receipt')
        need(receipt['status_code'] == 401 and type(receipt['status_code']) is int and
             receipt['reason'] == RECOVERY_MODE and receipt['bridge_script_hash'] == self.config.bridge_script_hash,
             'device_removed_not_confirmed')
        need(all(receipt[key] == record[key] for key in ('session', 'candidate')),
             'device_removed_receipt_scope_mismatch')
        for key in ('old_identity', 'new_identity'):
            identity = receipt[key]
            need(isinstance(identity, list) and identity == record[key] and
                 all(type(part) is int for part in identity), 'device_removed_receipt_scope_mismatch')
        removed, bridge_seen, drained = (receipt[key] for key in
                                          ('removed_at', 'bridge_queue_observed_at', 'queues_drained_at'))
        need(all(type(epoch) is int and epoch > 0 for epoch in (removed, bridge_seen, drained)) and
             record['ready_at'] <= removed <= drained and 0 <= removed - bridge_seen <= MAX_DRAIN_AGE and
             0 <= self.clock() - drained <= MAX_DRAIN_AGE, 'device_removed_evidence_stale_or_unordered')
        queues = receipt['queues']
        need(isinstance(queues, dict) and set(queues) == RECOVERY_QUEUE_KEYS and
             all(type(count) is int and count == 0 for count in queues.values()), 'recovery_queues_not_drained')

    def new_recovery_record(self):
        self.preflight(allow_failed=True)
        old_number = paired_number(self.config.session, uid=self.service_uid)
        need(old_number is not None, 'official_number_unverified')
        candidate = self.candidate()
        candidate_number = paired_number(candidate, uid=self.service_uid)
        need(candidate_number is not None, 'candidate_number_unverified')
        need(candidate_number == old_number, 'candidate_phone_mismatch')
        record = self.record(candidate, private_session_identity(self.config.session, self.service_uid),
                             private_session_identity(candidate, self.service_uid), old_number)
        record.update(mode=RECOVERY_MODE, ready_at=int(candidate.stat().st_ctime))
        self.validate_recovery_receipt(record)
        return record

    def check_recovery(self):
        need(not self.journal_pending(), 'cutover_journal_already_pending')
        self.new_recovery_record()
        return 'device_removed_recovery_preflight_verified'

    def journal_pending(self):
        temporary = self.journal.path.with_name(self.journal.path.name + '.new')
        return any(path.exists() or path.is_symlink() for path in (self.journal.path, temporary))

    def recovery_stopped(self):
        if self.preflight(allow_failed=True):
            self.service_action('stop', GATEWAY_UNIT)
            self.preflight()

    def recovery_connected(self, number):
        state = self.state_reader(GATEWAY_UNIT)
        return (state.get('LoadState') == 'loaded' and state.get('ActiveState') == 'active' and
                state.get('SubState') == 'running' and type(state.get('MainPID')) is int and
                state['MainPID'] > 1 and self.probe.connected(number))

    def apply_recovery(self):
        if self.journal_pending():
            self.check_disarmed()
            record = self.journal.read()
            self.validate_record(record)
            need(record.get('mode') == RECOVERY_MODE, 'normal_cutover_journal_pending')
            self.validate_recovery_receipt(record)
        else:
            record = self.new_recovery_record()
            self.recovery_stopped()
            self.journal.write(record)

        mapping = self.mapping(record)
        need(mapping in ('original', 'exchanged', 'committed'), 'device_removed_recovery_mapping_invalid')
        candidate = Path(record['candidate'])
        if mapping == 'original':
            self.recovery_stopped()
            self.validate_recovery_receipt(record)
            need(self.mapping(record) == 'original', 'session_identity_changed')
            need(all(paired_number(path, uid=self.service_uid) == record['number']
                     for path in (self.config.session, candidate)), 'candidate_phone_mismatch')
            self.exchange(self.config.session, candidate)
            fsync_directory(self.parent)
            need(self.mapping(record) == 'exchanged', 'exchange_identity_mismatch')
            record['phase'] = 'exchanged'
            self.journal.write(record)
            mapping = 'exchanged'

        # A connected candidate may already be serving after an interruption.
        # Keep it running only with the same normal connection proof.
        number = record['number']
        need(paired_number(self.config.session, uid=self.service_uid) == number, 'candidate_phone_mismatch')
        if not self.recovery_connected(number):
            self.recovery_stopped()
            try:
                self.service_action('start', GATEWAY_UNIT)
                self.wait_connected(number, probe=self.recovery_connected)
            except BaseException:
                self.stop_gateway_and_check_port()
                raise
        if mapping == 'exchanged':
            self.move(candidate, Path(record['rollback']))
            fsync_directory(self.parent)
        need(self.mapping(record) == 'committed', 'rollback_archive_identity_mismatch')
        self.archive(record, 'committed')
        return 'device_removed_recovery_verified_previous_session_preserved'

    def check_live(self):
        self.check_parent()
        need(not self.arm.exists() and not self.arm.is_symlink(), 'pairing_arm_not_removed')
        self.inactive(PAIRING_UNIT)
        state = self.state_reader(GATEWAY_UNIT)
        need(state.get('LoadState') == 'loaded' and state.get('ActiveState') == 'active' and
             state.get('SubState') == 'running' and type(state.get('MainPID')) is int and
             state['MainPID'] > 1, 'gateway_not_running_for_check')
        old_number = paired_number(self.config.session, uid=self.service_uid)
        need(old_number is not None, 'official_number_unverified')
        private_session_identity(self.config.session, self.service_uid)
        candidate = self.candidate()
        need(paired_number(candidate, uid=self.service_uid) == old_number, 'candidate_phone_mismatch')
        need(self.probe.connected(old_number), 'live_preflight_not_confirmed')
        return 'live_preflight_verified'

    def check_qr(self):
        """Read-only gate before the operator arms or starts a QR attempt."""
        self.check_parent()
        if any(path.name.startswith(('.doers-whatsapp-pair-', '.doers-whatsapp-ready-')) for path in self.parent.iterdir()):
            raise CutoverError('pairing_staging_needs_reconciliation')
        need(not self.arm.exists() and not self.arm.is_symlink(), 'pairing_arm_not_removed')
        self.inactive(PAIRING_UNIT)
        state = self.state_reader(GATEWAY_UNIT)
        need(state.get('LoadState') == 'loaded' and state.get('ActiveState') == 'active' and
             state.get('SubState') == 'running' and type(state.get('MainPID')) is int and
             state['MainPID'] > 1, 'gateway_not_running_for_check')
        number = paired_number(self.config.session, uid=self.service_uid)
        need(number is not None, 'official_number_unverified')
        private_session_identity(self.config.session, self.service_uid)
        need(self.probe.connected(number), 'live_preflight_not_confirmed')
        return 'qr_preflight_verified'

    def candidate(self):
        matches = []
        for path in self.parent.iterdir():
            if READY.fullmatch(path.name):
                matches.append(path)
        need(len(matches) == 1, 'ready_candidate_count_invalid')
        private_session_identity(matches[0], self.service_uid)
        return matches[0]

    @staticmethod
    def token(candidate):
        match = READY.fullmatch(candidate.name)
        need(match is not None, 'invalid_ready_candidate')
        return match.group(1)

    def wait_connected(self, number, *, probe=None):
        probe = probe or self.probe.connected
        deadline = self.monotonic() + VERIFY_SECONDS
        while self.monotonic() < deadline:
            try:
                if probe(number):
                    return
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                pass
            self.sleep(1)
        raise CutoverError('gateway_verification_timeout')

    def mapping(self, record):
        official = private_session_identity(self.config.session, self.service_uid)
        candidate = Path(record['candidate'])
        rollback = Path(record['rollback'])
        candidate_identity = private_session_identity(candidate, self.service_uid) if candidate.exists() else None
        rollback_identity = private_session_identity(rollback, self.service_uid) if rollback.exists() else None
        failed = Path(record['failed'])
        failed_identity = private_session_identity(failed, self.service_uid) if failed.exists() else None
        old, new = record['old_identity'], record['new_identity']
        if official == old and candidate_identity == new and rollback_identity is None and failed_identity is None:
            return 'original'
        if official == new and candidate_identity == old and rollback_identity is None and failed_identity is None:
            return 'exchanged'
        if official == new and candidate_identity is None and rollback_identity == old and failed_identity is None:
            return 'committed'
        if official == old and candidate_identity is None and rollback_identity == new and failed_identity is None:
            return 'rollback_swapped'
        if (official == old and candidate_identity is None and rollback_identity is None and
                failed_identity == new):
            return 'rolled_back'
        raise CutoverError('cutover_mapping_unknown')

    def record(self, candidate, old_identity, new_identity, number):
        token = self.token(candidate)
        return {
            'schema': 1,
            'phase': 'prepared',
            'session': str(self.config.session),
            'candidate': str(candidate),
            'rollback': str(self.parent / ('.doers-whatsapp-rollback-' + token)),
            'failed': str(self.parent / ('.doers-whatsapp-failed-' + token)),
            'old_identity': old_identity,
            'new_identity': new_identity,
            'number': number,
        }

    def validate_record(self, record):
        expected = {'schema', 'phase', 'session', 'candidate', 'rollback', 'failed',
                    'old_identity', 'new_identity', 'number'}
        recovery = record.get('mode') == RECOVERY_MODE
        if recovery:
            expected |= {'mode', 'ready_at'}
        need(set(record) == expected and record['schema'] == 1 and
             (not recovery or type(record['ready_at']) is int and record['ready_at'] > 0), 'invalid_cutover_journal')
        candidate = Path(record['candidate'])
        token = self.token(candidate)
        need(record['session'] == str(self.config.session), 'invalid_cutover_journal')
        need(candidate.parent == self.parent and
             record['rollback'] == str(self.parent / ('.doers-whatsapp-rollback-' + token)) and
             record['failed'] == str(self.parent / ('.doers-whatsapp-failed-' + token)),
             'invalid_cutover_journal')
        need(record['phase'] in ('prepared', 'exchanged', 'verifying', 'committed', 'rolling_back'),
             'invalid_cutover_journal')
        need(all(isinstance(value, list) and len(value) == 2 and
                 all(type(item) is int and item > 0 for item in value)
                 for value in (record['old_identity'], record['new_identity'])), 'invalid_cutover_journal')
        need(isinstance(record['number'], str) and record['number'].startswith('+'), 'invalid_cutover_journal')

    def archive(self, record, outcome):
        record['phase'] = outcome
        self.journal.write(record)
        target = self.parent / ('.doers-whatsapp-cutover-' + self.token(Path(record['candidate'])) +
                                '.' + outcome + '.json')
        self.move(self.journal.path, target)
        fsync_directory(self.parent)

    def start_and_verify(self, number):
        self.service_action('start', GATEWAY_UNIT)
        self.wait_connected(number)

    def stop_gateway_and_check_port(self):
        state = self.state_reader(GATEWAY_UNIT)
        if state.get('ActiveState') != 'inactive' or state.get('MainPID') != 0:
            self.service_action('stop', GATEWAY_UNIT)
        self.inactive(GATEWAY_UNIT)
        need(self.free_port(self.config.port), 'gateway_port_not_free_after_stop')

    def restore(self, record, mapping):
        record['phase'] = 'rolling_back'
        self.journal.write(record)
        self.stop_gateway_and_check_port()
        old_location = Path(record['candidate'] if mapping in ('original', 'exchanged') else record['rollback'])
        if mapping in ('exchanged', 'committed'):
            self.exchange(self.config.session, old_location)
            fsync_directory(self.parent)
        need(private_session_identity(self.config.session, self.service_uid) == record['old_identity'],
             'rollback_identity_mismatch')
        failed = Path(record['failed'])
        if old_location.exists():
            self.move(old_location, failed)
            fsync_directory(self.parent)
        self.start_and_verify(record['number'])
        self.archive(record, 'rolled-back')

    def recover(self):
        if not self.journal_pending():
            return None
        record = self.journal.read()
        self.validate_record(record)
        need(record.get('mode') is None, 'device_removed_recovery_mode_required')
        self.preflight()
        mapping = self.mapping(record)
        if record['phase'] == 'committed' and mapping == 'committed':
            self.start_and_verify(record['number'])
            self.archive(record, 'committed')
            return 'recovered_committed_session'
        if mapping == 'rolled_back' or mapping == 'original' and record['phase'] != 'rolling_back':
            self.start_and_verify(record['number'])
            self.archive(record, 'rolled-back')
            return 'recovered_previous_session'
        self.restore(record, mapping)
        return 'recovered_previous_session'

    def apply(self):
        recovery = self.recover()
        if recovery is not None:
            return recovery
        self.preflight()
        old_number = paired_number(self.config.session, uid=self.service_uid)
        record = None
        try:
            need(old_number is not None, 'official_number_unverified')
            old_identity = private_session_identity(self.config.session, self.service_uid)
            candidate = self.candidate()
            candidate_number = paired_number(candidate, uid=self.service_uid)
            need(candidate_number is not None, 'candidate_number_unverified')
            need(candidate_number == old_number, 'candidate_phone_mismatch')
            new_identity = private_session_identity(candidate, self.service_uid)
            record = self.record(candidate, old_identity, new_identity, old_number)
            self.journal.write(record)
            # Revalidate immediately before the only mutation.
            self.preflight()
            need(private_session_identity(self.config.session, self.service_uid) == old_identity and
                 private_session_identity(candidate, self.service_uid) == new_identity,
                 'session_identity_changed')
            self.exchange(self.config.session, candidate)
            fsync_directory(self.parent)
            need(self.mapping(record) == 'exchanged', 'exchange_identity_mismatch')
            record['phase'] = 'exchanged'
            self.journal.write(record)
            self.start_and_verify(old_number)
            record['phase'] = 'verifying'
            self.journal.write(record)
            self.move(candidate, Path(record['rollback']))
            fsync_directory(self.parent)
            need(self.mapping(record) == 'committed', 'rollback_archive_identity_mismatch')
            self.archive(record, 'committed')
            return 'cutover_verified_previous_session_preserved'
        except BaseException as error:
            try:
                if record is None:
                    # The operator already stopped a healthy gateway.  Candidate
                    # validation must not turn a no-op into unnecessary downtime.
                    self.service_action('start', GATEWAY_UNIT)
                    if old_number is not None:
                        self.wait_connected(old_number)
                else:
                    mapping = self.mapping(record)
                    if mapping == 'original':
                        self.start_and_verify(old_number)
                        self.archive(record, 'rolled-back')
                    else:
                        self.restore(record, mapping)
            except BaseException as rollback_error:
                raise CutoverError('automatic_rollback_failed:' + type(rollback_error).__name__) from error
            raise


def locked(path, owner_uid=0):
    path = safe_absolute(path)
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    stream = os.fdopen(descriptor, 'a')
    info = os.fstat(stream.fileno())
    need(stat.S_ISREG(info.st_mode) and info.st_uid == owner_uid and not info.st_mode & 0o077,
         'invalid_cutover_lock')
    try:
        fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        stream.close()
        raise CutoverError('cutover_already_running') from None
    return stream


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    actions = parser.add_mutually_exclusive_group(required=True)
    actions.add_argument('--check-qr', action='store_true')
    actions.add_argument('--check', action='store_true')
    actions.add_argument('--check-recovery', action='store_true')
    actions.add_argument('--apply', action='store_true')
    parser.add_argument('--maintenance-approved', action='store_true')
    parser.add_argument('--recover-device-removed', action='store_true')
    args = parser.parse_args(argv)
    if args.apply and not args.maintenance_approved:
        parser.error('cutover requires --apply --maintenance-approved from the root operator')
    if not args.apply and (args.maintenance_approved or args.recover_device_removed):
        parser.error('--maintenance-approved and --recover-device-removed require --apply')
    try:
        need(sys.platform == 'linux', 'linux_required')
        need(os.geteuid() == 0, 'root_operator_required')
        os.umask(0o077)
        config = load_manifest()
        executor = Cutover(config)
        if args.check_qr or args.check_recovery:
            # These gates are read-only, including no lock-file creation.
            result = executor.check_qr() if args.check_qr else executor.check_recovery()
        else:
            lock_path = config.session.parent / '.doers-whatsapp-cutover.lock'
            with locked(lock_path):
                def interrupted(*_):
                    raise CutoverError('cutover_interrupted')
                previous = {item: signal.signal(item, interrupted)
                            for item in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)}
                try:
                    if args.recover_device_removed:
                        result = executor.apply_recovery()
                    else:
                        result = executor.apply() if args.apply else executor.check_live()
                finally:
                    for item, handler in previous.items():
                        signal.signal(item, handler)
        print(json.dumps({'result': result, 'gateway_unit': GATEWAY_UNIT}, sort_keys=True))
        return 0
    except CutoverError as error:
        print(json.dumps({'error': str(error)}, sort_keys=True), file=sys.stderr)
        return 1
    except Exception:
        print(json.dumps({'error': 'cutover_failed'}, sort_keys=True), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
