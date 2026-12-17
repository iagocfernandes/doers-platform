"""Reconcile the original Steve's owner-confirmed pairing, without panel privileges."""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import tempfile
import time

from backend.operations import BrokerError
from backend.whatsapp_account import paired_number
from backend.whatsapp_native_policy import NativePolicyObservation
from deploy import whatsapp_native_pairing_cutover as cutover
from deploy.whatsapp_activation_removal import removed_at
from deploy.whatsapp_activation_workload import BINDING, STEVE_HOME, Workload, timestamp

NATIVE_SOURCE = Path('/srv/doers/steve-runtime/source')
NATIVE_NODE = Path('/srv/doers/steve-runtime/tools/node-26.12.1-linux-x64/bin/node')
STATE = Path('/var/lib/doers-whatsapp-native-activation')
TOKEN = re.compile('[a-f0-9]{32}')
PREFIX = '.doers-whatsapp-ready-'
GATEWAY, PAIRING = cutover.GATEWAY_UNIT, cutover.PAIRING_UNIT
need = cutover.need


def write_json(path, data, mode, *, exclusive=False):
    # Build complete bytes on the same mount. link excludes somebody else's drain marker.
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        temporary = Path(stream.name)
        try:
            stream.write(json.dumps(data, separators=(',', ':')).encode() + b'\n')
            stream.flush()
            os.fchmod(stream.fileno(), mode)
            os.fsync(stream.fileno())
            if exclusive:
                os.link(temporary, path)
            else:
                os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)
        cutover.fsync_directory(path.parent)


def fixed_service(action, unit):
    need(unit in (PAIRING, GATEWAY) and (action in ('start', 'stop') or action == 'reset-failed' and unit == GATEWAY),
         'unexpected_service_action')
    subprocess.run(['/usr/bin/systemctl', action, unit], stdin=subprocess.DEVNULL,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True,
                   timeout=125, env={'PATH': '/usr/bin:/bin', 'LC_ALL': 'C'})


def running(state):
    return (state['LoadState'] == 'loaded' and state['ActiveState'] == 'active'
            and state['SubState'] == 'running' and type(state['MainPID']) is int and state['MainPID'] > 1)


def verify_owner(handoff):
    # Import from the immutable application release; the executor never receives the host key.
    from backend.whatsapp_pairing_ticket import load_host_secret, verify_ticket
    return verify_ticket(handoff['owner_ticket'], load_host_secret(), (*BINDING, 'default'),
                  attempt_token=handoff['attempt_token'], attempt_started_at=handoff['attempt_started_at'],
                  confirmed_at=handoff['confirmed_at'])


class ConfirmedCutover(cutover.Cutover):
    """Bind the cutover's own final validation to the broker's confirmed directory identities."""
    handoff = None

    def validate_recovery_receipt(self, record):
        # The broker attests the verified owner's start time before displaying any QR.
        # A remote unlink can precede the ready directory rename after scanning.
        record['ready_at'] = self.handoff['attempt_started_at']
        super().validate_recovery_receipt(record)

    def record(self, candidate, old_identity, new_identity, number):
        h = self.handoff
        need(h and self.token(candidate) == h['attempt_token'] and old_identity == h['official_identity']
             and new_identity == h['ready_identity'], 'unexpected_cutover_candidate')
        return super().record(candidate, old_identity, new_identity, number)


class Activation:
    def __init__(self, executor, *, directory=STATE, home=STEVE_HOME, workload=None, service=fixed_service,
                 sleep=time.sleep, clock=time.time, authorize=verify_owner):
        self.cut, self.authorize = executor, authorize
        self.directory, self.home = directory, home
        self.work = workload or Workload()
        self.service, self.sleep, self.clock = service, sleep, clock
        self.transaction = directory / 'transaction.json'
        self.status = directory / 'status.json'
        self.request_digest = None
        self.profiles = None
        self.removal_time = None
        self.last_queue = None
        self.marker = home / '.drain_request.json'

    def private(self, path):
        return cutover.load_json(path, self.cut.root_uid, private=True)

    def publish(self, handoff, phase):
        row = dict(schema=1, attempt_token=handoff['attempt_token'], phase=phase)
        if phase == 'connected':
            row['session_identity'] = handoff['ready_identity']
        write_json(self.status, row, 0o644)

    def confirmed(self, candidate):
        token = self.cut.token(candidate)
        need(TOKEN.fullmatch(token), 'unexpected_attempt_token')
        path = self.cut.parent / ('.doers-whatsapp-pairing-handoff-' + token + '.json')
        if not os.path.lexists(path):
            return None
        handoff = cutover.load_json(path, self.cut.service_uid, private=True)
        observations = {'bridge_pid', 'bridge_log_identity', 'bridge_log_offset', 'bridge_queue_observed_at',
                        'bridge_queue_length', 'gateway_idle_observed_at', 'served_profiles'}
        supplied = set(handoff) & observations
        need(not supplied or supplied == observations, 'invalid_removal_evidence')
        need(set(handoff) - supplied == {'schema', 'attempt_token', 'organization_id', 'agent_id', 'profile_id',
                              'owner_ticket', 'official_identity', 'ready_identity', 'attempt_started_at', 'confirmed_at', 'gateway_pid'} and
             type(handoff['schema']) is int and handoff['schema'] == 1 and handoff['attempt_token'] == token
             and (handoff['organization_id'], handoff['agent_id'], handoff['profile_id']) == (*BINDING, 'default')
             and type(handoff['attempt_started_at']) is int and type(handoff['confirmed_at']) is int
             and 0 < handoff['attempt_started_at'] <= handoff['confirmed_at'] <= self.clock()
             and type(handoff['gateway_pid']) is int and handoff['gateway_pid'] > 1, 'invalid_pairing_handoff')
        for key in ('official_identity', 'ready_identity'):
            need(isinstance(handoff[key], list) and len(handoff[key]) == 2
                 and all(type(n) is int and n > 0 for n in handoff[key]), 'invalid_pairing_handoff')
        if supplied:
            self.work.profiles(handoff['served_profiles'])
            need(type(handoff['bridge_pid']) is int and handoff['bridge_pid'] > 1
                 and type(handoff['bridge_queue_length']) is int and handoff['bridge_queue_length'] == 0
                 and type(handoff['bridge_log_offset']) is int and handoff['bridge_log_offset'] >= 0
                 and isinstance(handoff['bridge_log_identity'], list) and len(handoff['bridge_log_identity']) == 2
                 and all(type(n) is int and n > 0 for n in handoff['bridge_log_identity'])
                 and type(handoff['bridge_queue_observed_at']) is int
                 and handoff['attempt_started_at'] <= handoff['bridge_queue_observed_at'] <= handoff['confirmed_at']
                 and type(handoff['gateway_idle_observed_at']) is int
                 and -5 <= handoff['bridge_queue_observed_at'] - handoff['gateway_idle_observed_at'] <= 75,
                 'invalid_removal_evidence')
        need(self.clock() - handoff['confirmed_at'] <= 900, 'owner_request_admission_expired')
        claims = self.authorize(handoff)
        # A lost-response retry can have a fresh signed nonce while referring to the same action.
        request = json.dumps([*BINDING, 'default', claims['actor_id'], claims['idempotency_key']], separators=(',', ':'))
        self.request_digest = hashlib.sha256(request.encode()).hexdigest()
        self.check_pair(handoff)
        return handoff

    def check_pair(self, h):
        candidate = self.cut.candidate()
        need(self.cut.token(candidate) == h['attempt_token'] and
             cutover.private_session_identity(candidate, self.cut.service_uid) == h['ready_identity'] and
             cutover.private_session_identity(self.cut.config.session, self.cut.service_uid) == h['official_identity'] and
             h['ready_identity'] != h['official_identity'], 'pairing_session_changed')
        number = paired_number(self.cut.config.session, uid=self.cut.service_uid)
        need(number and paired_number(candidate, uid=self.cut.service_uid) == number, 'candidate_phone_mismatch')
        return number

    def archive(self, h, phase):
        path = self.cut.parent / ('.doers-whatsapp-cutover-' + h['attempt_token'] + '.' + phase + '.json')
        if not os.path.lexists(path):
            return None
        record = self.private(path)
        need(record['phase'] == phase, 'unexpected_cutover_receipt')
        self.check_record(h, dict(record, phase='rolling_back' if phase == 'rolled-back' else phase))
        return record

    def check_record(self, h, record):
        self.cut.validate_record(record)
        need(record['old_identity'] == h['official_identity'] and record['new_identity'] == h['ready_identity']
             and Path(record['candidate']).name == PREFIX + h['attempt_token'], 'unexpected_cutover_journal')

    def drain_principal(self, h):
        return 'doers-whatsapp-activation-' + h['attempt_token']

    def owns_drain(self, h):
        if not os.path.lexists(self.marker):
            return False
        marker = cutover.load_json(self.marker, self.cut.root_uid)
        need(marker.get('action') == 'drain' and marker.get('principal') == self.drain_principal(h),
             'foreign_drain_request')
        return True

    def release_drain(self, h):
        try:
            own = self.owns_drain(h)
        except cutover.CutoverError:
            return  # Another owner replaced our marker.
        if own:
            self.marker.unlink()
            cutover.fsync_directory(self.home)

    def bridge_log_cursor(self, pid):
        # This observer reads fixed /proc metadata only; it never imports tenant-owned Hermes.
        observer = NativePolicyObservation(self.home, NATIVE_SOURCE, NATIVE_NODE,
                                            self.cut.config.session, self.cut.config.port, uid=self.cut.service_uid)
        try:
            bridge = observer.bridge(observer.process(pid))
            path = cutover.safe_absolute(self.cut.parent / 'bridge.log')
            info = path.lstat()
            out = (observer.proc / str(bridge['pid']) / 'fd' / '1').stat()
            if (stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and (info.st_dev, info.st_ino) == (out.st_dev, out.st_ino)
                    and info.st_uid == self.cut.service_uid and not info.st_mode & 0o022):
                return dict(bridge_pid=bridge['pid'], bridge_log_identity=[info.st_dev, info.st_ino],
                            bridge_log_offset=info.st_size)
        except (BrokerError, OSError, ValueError, IndexError):
            pass
        return None

    def save_queue(self, h, data):
        write_json(self.directory / 'last-queue.json', dict(attempt_token=h['attempt_token'],
                   identity=h['official_identity'], observation=data), 0o600)

    def queue_snapshot(self, h):
        path = self.directory / 'last-queue.json'
        if path.exists():
            row = self.private(path)
            if row['attempt_token'] == h['attempt_token'] and row['identity'] == h['official_identity']:
                return row['observation']
        if 'bridge_queue_observed_at' in h:
            return {key: h[key] for key in ('bridge_queue_observed_at', 'gateway_idle_observed_at',
                    'bridge_pid', 'bridge_log_identity', 'bridge_log_offset', 'served_profiles')}
        return None

    def gateway(self, h, *, draining, identity, original, before_stop=False):
        unit = self.cut.state_reader(GATEWAY)
        need(running(unit), 'gateway_not_running')
        state = cutover.load_json(self.cut.config.gateway_state, self.cut.service_uid)
        if original and type(state.get('active_agents')) is int and state['active_agents'] > 0:
            self.save_queue(h, None)
        need(state.get('hermes_home') == str(self.home) and state.get('pid') == unit['MainPID'] and
             -5 <= self.clock() - timestamp(state['updated_at']) <= 75 and
             state.get('restart_requested') is False and type(state.get('active_agents')) is int and
             state['active_agents'] == 0 and state.get('active_work') in (None, []) and isinstance(state.get('served_profiles'), list),
             'gateway_not_idle')
        allowed_states = ('draining',) if draining else ('running', 'degraded')
        need(state.get('gateway_state') in allowed_states, 'gateway_not_idle')
        session = self.cut.config.session
        need(cutover.private_session_identity(session, self.cut.service_uid) == identity and
             paired_number(session, uid=self.cut.service_uid), 'gateway_session_changed')
        cursor = self.bridge_log_cursor(unit['MainPID']) if original else None
        health = self.cut.probe.health()
        if health is None and original:
            self.removed(h, unit)
        else:
            if original and health and health.get('session') == str(session) and health.get('queueLength') != 0:
                self.save_queue(h, None)
            need(health and state['platforms']['whatsapp']['state'] == 'connected' and
                 health.get('session') == str(session) and health.get('status') == 'connected' and
                 health.get('authenticated', True) is True and
                 health.get('scriptHash') == self.cut.config.bridge_script_hash and
                 type(health.get('queueLength')) is int and health['queueLength'] == 0,
                 'gateway_transport_not_idle')
            if cursor and original and unit['MainPID'] == h['gateway_pid']:
                after = self.bridge_log_cursor(unit['MainPID'])
                if after and (after['bridge_pid'], after['bridge_log_identity']) == (cursor['bridge_pid'], cursor['bridge_log_identity']):
                    now = int(self.clock())
                    self.save_queue(h, dict(**cursor, bridge_queue_observed_at=now, served_profiles=self.work.profiles(state['served_profiles']),
                                            gateway_idle_observed_at=int(timestamp(state['updated_at']))))
        profiles = self.work.profiles(state['served_profiles'])
        need(self.profiles is None or profiles == self.profiles, 'gateway_profiles_changed')
        self.work.check(profiles, before_stop=before_stop)
        self.profiles = profiles
        need(self.cut.state_reader(GATEWAY) == unit, 'gateway_process_changed')

    def removed(self, h, unit):
        stopped = unit == cutover.FAILED_GATEWAY or self.is_inactive(unit)
        self.last_queue = self.queue_snapshot(h)
        need(self.last_queue and (stopped or running(unit) and unit['MainPID'] == h['gateway_pid'])
             and self.cut.free_port(self.cut.config.port), 'gateway_removal_unverified')
        event = removed_at(self.cut.parent / 'bridge.log', self.cut.service_uid, h, self.last_queue, int(self.clock()))
        need(0 <= event - self.last_queue['gateway_idle_observed_at'] <= cutover.MAX_DRAIN_AGE,
             'pre_removal_gateway_observation_stale')
        if self.removal_time is not None:
            need(self.removal_time == event, 'gateway_removal_event_changed')
        self.removal_time = event

    @staticmethod
    def is_inactive(unit):
        return unit == {'LoadState': 'loaded', 'ActiveState': 'inactive', 'SubState': 'dead', 'MainPID': 0}

    def recovery_proof(self, h):
        # The last real bridge queue sample predates removal. The workload check
        # here is current and covers durable inbox, gateway, Office and all served cron ledgers.
        data = dict(schema=1, session=str(self.cut.config.session), candidate=str(self.cut.parent / (PREFIX + h['attempt_token'])),
                    old_identity=h['official_identity'], new_identity=h['ready_identity'],
                    bridge_script_hash=self.cut.config.bridge_script_hash, status_code=401, reason='device_removed',
                    removed_at=self.removal_time, bridge_queue_observed_at=self.last_queue['bridge_queue_observed_at'],
                    queues_drained_at=int(self.clock()), queues={key: 0 for key in cutover.RECOVERY_QUEUE_KEYS})
        write_json(self.cut.recovery_receipt, data, 0o600)

    def engage_drain(self, h):
        if not self.owns_drain(h):
            write_json(self.marker, dict(action='drain', principal=self.drain_principal(h),
                       requested_at=datetime.now(timezone.utc).isoformat(), suppress_notification=True),
                       0o644, exclusive=True)

    def clear_failed_stop(self):
        # systemctl stop can complete while ExecMainStatus leaves the exact unit failed.
        # Only normalize that terminal bookkeeping after proving the process and port are gone.
        if self.cut.state_reader(GATEWAY) != cutover.FAILED_GATEWAY:
            return
        h = self.cut.handoff
        identity = cutover.private_session_identity(self.cut.config.session, self.cut.service_uid)
        need(h and identity in (h['official_identity'], h['ready_identity']) and
             self.cut.free_port(self.cut.config.port) and self.cut.state_reader(GATEWAY) == cutover.FAILED_GATEWAY,
             'failed_gateway_not_quiescent')
        self.service('reset-failed', GATEWAY)
        self.cut.inactive(GATEWAY)

    def gateway_service(self, action, unit):
        need(unit == GATEWAY and action in ('stop', 'start'), 'unexpected_service_action')
        self.service(action, unit)
        if action == 'stop':
            self.clear_failed_stop()

    def stop_idle_gateway(self, h, *, journal=False):
        session = self.cut.config.session
        identity = cutover.private_session_identity(session, self.cut.service_uid)
        original = identity == h['official_identity']
        need(original or journal and identity == h['ready_identity'], 'gateway_session_changed')
        if not self.owns_drain(h):
            self.gateway(h, draining=False, identity=identity, original=original)
            self.engage_drain(h)
        # The upstream marker is polled. Require explicit acknowledgement and fresh workload checks.
        for _ in range(10):
            try:
                self.gateway(h, draining=True, identity=identity, original=original)
                break
            except cutover.CutoverError as error:
                if str(error) != 'gateway_not_idle':
                    raise
                self.sleep(1)
        else:
            raise cutover.CutoverError('drain_not_acknowledged')
        if not journal:
            self.check_pair(h)
        self.service('stop', PAIRING)
        self.cut.inactive(PAIRING)
        self.gateway(h, draining=True, identity=identity, original=original, before_stop=True)
        need(self.owns_drain(h), 'drain_marker_lost')
        self.persist(h, 'applying' if journal else 'stopping')
        self.gateway_service('stop', GATEWAY)
        self.cut.inactive(GATEWAY)

    def persist(self, h, stage):
        write_json(self.transaction, dict(handoff=h, request_digest=self.request_digest, stage=stage, profiles=self.profiles, removal_time=self.removal_time, last_queue=self.last_queue), 0o600)

    def journal_present(self):
        return any(os.path.lexists(path) for path in (self.cut.journal.path,
                   self.cut.journal.path.with_name(self.cut.journal.path.name + '.new')))

    def verified(self, number):
        state = self.cut.state_reader(GATEWAY)
        if not running(state):
            return False
        native = cutover.load_json(self.cut.config.gateway_state, self.cut.service_uid)
        return (native.get('pid') == state['MainPID'] and native.get('hermes_home') == str(self.home)
                and self.cut.probe.connected(number) and self.cut.state_reader(GATEWAY) == state)

    def restored(self, h):
        record = self.archive(h, 'rolled-back')
        if record is None:
            return False
        need(self.cut.mapping(record) in ('rolled_back', 'original') and self.verified(record['number']),
             'restored_health_not_confirmed')
        return True

    def start_pairing(self):
        if not running(self.cut.state_reader(PAIRING)):
            self.service('start', PAIRING)

    def spent(self, token):
        return self.directory / ('consumed-' + token + '.json')

    def request_receipt(self):
        need(isinstance(self.request_digest, str) and re.fullmatch('[0-9a-f]{64}', self.request_digest),
             'owner_request_identity_missing')
        return self.directory / ('consumed-request-' + self.request_digest + '.json')

    def finish(self, h, phase):
        self.start_pairing()
        self.publish(h, phase)
        receipt = self.request_receipt()
        if os.path.lexists(receipt):
            need(self.private(receipt)['handoff']['attempt_token'] == h['attempt_token'], 'owner_request_replayed')
        else:
            os.link(self.transaction, receipt)
            cutover.fsync_directory(self.directory)
        os.replace(self.transaction, self.spent(h['attempt_token']))
        cutover.fsync_directory(self.directory)
        return phase

    def reconcile(self):
        cut = self.cut
        cut.check_parent()
        info = cutover.safe_absolute(self.directory).stat()
        need(stat.S_ISDIR(info.st_mode) and info.st_uid == cut.root_uid and not info.st_mode & 0o022,
             'activation_directory_untrusted')
        if not self.transaction.exists():
            if self.journal_present() or any(cut.parent.glob('.doers-whatsapp-pair-*')):
                return 'untouched'
            candidates = list(cut.parent.glob(PREFIX + '*'))
            if len(candidates) != 1:
                return 'untouched'
            token = cut.token(candidates[0])
            if TOKEN.fullmatch(token) and os.path.lexists(self.spent(token)):
                return 'already_processed'
            h = self.confirmed(candidates[0])
            if not h:
                return 'untouched'
            if os.path.lexists(self.request_receipt()):
                return 'already_processed'
            # A reverted, still-present .ready cannot be submitted a second time with the same proof.
            if self.archive(h, 'rolled-back') or self.archive(h, 'committed'):
                return 'already_processed'
            need(not os.path.lexists(cut.arm), 'legacy_arm_present')
            self.persist(h, 'admitted')
            stage = 'admitted'
        else:
            record = self.private(self.transaction)
            self.request_digest = record['request_digest']
            self.last_queue, self.removal_time = record['last_queue'], record['removal_time']
            self.profiles = None if record['stage'] == 'admitted' else self.work.profiles(record['profiles'])
            h, stage = record['handoff'], record['stage']
            need(stage in ('admitted', 'prepared', 'stopping', 'applying'), 'invalid_activation_transaction')
        cut.handoff = h
        cut.service_action = self.gateway_service
        self.publish(h, 'activating')
        if stage == 'admitted':
            unit = cut.state_reader(GATEWAY)
            if running(unit):
                self.gateway(h, draining=False, identity=h['official_identity'], original=True)
            else:
                self.removed(h, unit)
                self.profiles = self.work.profiles(self.last_queue['served_profiles'])
                self.work.check(self.profiles)
                need(cut.state_reader(GATEWAY) == unit, 'gateway_process_changed')
            self.persist(h, 'prepared')
            stage = 'prepared'

        try:
            committed = self.archive(h, 'committed')
            if committed:
                need(cut.mapping(committed) == 'committed' and self.verified(committed['number']),
                     'committed_health_not_confirmed')
                return self.finish(h, 'connected')
            if self.restored(h):
                return self.finish(h, 'failed')
            journal = self.journal_present()
            if journal:
                need(stage == 'applying', 'unexpected_cutover_journal')
                native = cut.journal.read()
                self.check_record(h, native)
                mapping = cut.mapping(native)
                if mapping == 'rolled_back' and running(cut.state_reader(GATEWAY)):
                    need(self.verified(native['number']), 'restored_health_not_confirmed')
                    cut.archive(native, 'rolled-back')
                    return self.finish(h, 'failed')
            else:
                self.check_pair(h)
            unit = cut.state_reader(GATEWAY)
            resume_serving = (journal and self.removal_time is not None and mapping in ('committed', 'exchanged')
                              and cut.recovery_connected(native['number']))
            if not running(unit) and not journal and self.removal_time is None and stage == 'prepared':
                self.removed(h, unit)
                self.persist(h, 'prepared')
            if resume_serving:
                self.service('stop', PAIRING)
            elif running(unit):
                self.stop_idle_gateway(h, journal=journal)
            else:
                if self.removal_time is not None:
                    need(self.is_inactive(unit) or unit == cutover.FAILED_GATEWAY, 'gateway_state_unverified')
                else:
                    need(stage in ('stopping', 'applying'), 'unexpected_gateway_stop')
                    self.clear_failed_stop()
                    cut.inactive(GATEWAY)
                self.service('stop', PAIRING)
            cut.inactive(PAIRING)
            self.release_drain(h)
            self.work.check(self.profiles)
            if not journal:
                self.check_pair(h)
            self.persist(h, 'applying')
            if self.removal_time is not None:
                self.recovery_proof(h)
                if not journal:
                    cut.check_recovery()
                cut.apply_recovery()
            else:
                cut.apply()
            committed = self.archive(h, 'committed')
            if committed:
                need(cut.mapping(committed) == 'committed' and self.verified(committed['number']),
                     'committed_health_not_confirmed')
                return self.finish(h, 'connected')
            need(self.restored(h), 'cutover_receipt_missing')
            return self.finish(h, 'failed')
        except Exception:
            # A crash/SIGKILL leaves the write-ahead record for the timer. A normal refusal
            # returns the gateway to service, including loss of a workload gate after stop.
            self.release_drain(h)
            if not self.journal_present() and not self.archive(h, 'committed'):
                if self.removal_time is None and cut.state_reader(GATEWAY)['ActiveState'] == 'inactive' and (
                        self.private(self.transaction)['stage'] in ('stopping', 'applying')):
                    self.service('start', GATEWAY)
                if self.restored(h):
                    return self.finish(h, 'failed')
            self.start_pairing()
            self.publish(h, 'recovery_required' if self.journal_present() else 'activating')
            raise


def main():
    try:
        need(sys.platform == 'linux' and os.geteuid() == 0 and len(sys.argv) == 1, 'host_only')
        config = cutover.load_manifest()
        need((config.organization_id, config.agent_id) == BINDING and config.port == 3000 and
             config.session == STEVE_HOME / 'platforms/whatsapp/session' and
             config.gateway_state == STEVE_HOME / 'gateway_state.json', 'unexpected_activation_scope')
        cut = ConfirmedCutover(config, recovery_receipt=STATE / 'recovery.json')
        if not os.path.lexists(STATE / 'transaction.json'):
            candidates = list(cut.parent.glob(PREFIX + '*'))
            if len(candidates) != 1:
                return 0
            token = candidates[0].name.removeprefix(PREFIX)
            if not TOKEN.fullmatch(token) or not os.path.lexists(cut.parent / ('.doers-whatsapp-pairing-handoff-' + token + '.json')):
                return 0
        with cutover.locked(cut.parent / '.doers-whatsapp-cutover.lock'):
            Activation(cut).reconcile()
        return 0
    except Exception as error:
        print(str(error) if isinstance(error, cutover.CutoverError) else 'activation_check_failed',
              file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
