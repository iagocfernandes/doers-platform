import importlib.util
import io
import json
import os
from pathlib import Path
import tempfile
import unittest
from contextlib import redirect_stderr
from unittest.mock import patch


spec = importlib.util.spec_from_file_location(
    'whatsapp_native_pairing_cutover', Path(__file__).with_name('whatsapp_native_pairing_cutover.py'))
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)


NUMBER = '+5511999999999'


def credentials(path, number=NUMBER):
    path.mkdir(mode=0o700)
    (path / 'creds.json').write_text(json.dumps({'me': {'id': number[1:] + ':4@s.whatsapp.net'}}))
    (path / 'creds.json').chmod(0o600)
    (path / 'marker').write_text(path.name)


def fixture_exchange(left, right):
    temporary = left.with_name('.fixture-exchange')
    os.rename(left, temporary)
    os.rename(right, left)
    os.rename(temporary, right)


def fixture_move(source, target):
    if target.exists():
        raise FileExistsError(target)
    os.rename(source, target)


class Probe:
    def __init__(self, session, services, fail_new=False):
        self.session = session
        self.services = services
        self.fail_new = fail_new

    def connected(self, number):
        if self.services[c.GATEWAY_UNIT]['ActiveState'] != 'active':
            return False
        marker = (self.session / 'marker').read_text()
        return number == NUMBER and not (self.fail_new and marker.startswith('.doers-whatsapp-ready-'))


class CutoverTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        # macOS exposes /var as a symlink; production correctly rejects path
        # aliases, so fixtures use the canonical /private/var location.
        self.root = Path(self.temp.name).resolve()
        self.session = self.root / 'session'
        self.ready = self.root / '.doers-whatsapp-ready-abcdef12'
        credentials(self.session)
        credentials(self.ready)
        self.state = self.root / 'gateway_state.json'
        self.state.write_text('{}')
        self.config = c.Config('11111111-1111-1111-1111-111111111111',
                               '22222222-2222-2222-2222-222222222222',
                               self.session, self.state, 3000, 'a' * 16)
        self.services = {
            c.GATEWAY_UNIT: self.unit('inactive', 'dead', 0),
            c.PAIRING_UNIT: self.unit('inactive', 'dead', 0),
        }
        self.actions = []
        self.recovery_receipt = self.root / 'recovery-receipt.json'
        self.now = int(self.ready.stat().st_ctime) + 60

    @staticmethod
    def unit(active, sub, pid):
        return {'LoadState': 'loaded', 'ActiveState': active, 'SubState': sub, 'MainPID': pid}

    def state_reader(self, unit):
        return dict(self.services[unit])

    def action(self, action, unit):
        self.actions.append((action, unit))
        if action == 'start':
            self.services[unit] = self.unit('active', 'running', 123)
        else:
            self.services[unit] = self.unit('inactive', 'dead', 0)

    def executor(self, *, probe=None, exchange=fixture_exchange):
        return c.Cutover(
            self.config, service_uid=os.geteuid(), root_uid=os.geteuid(),
            state_reader=self.state_reader, service_action=self.action, free_port=lambda _: True,
            exchange=exchange, move=fixture_move,
            probe=probe or Probe(self.session, self.services), arm=self.root / 'pairing-arm.json',
            sleep=lambda _: None, recovery_receipt=self.recovery_receipt, clock=lambda: self.now,
        )

    def recovery_evidence(self, **changes):
        receipt = dict(
            schema=1, session=str(self.session), candidate=str(self.ready),
            old_identity=c.private_session_identity(self.session, os.geteuid()),
            new_identity=c.private_session_identity(self.ready, os.geteuid()),
            bridge_script_hash=self.config.bridge_script_hash, status_code=401, reason='device_removed',
            removed_at=self.now - 30, bridge_queue_observed_at=self.now - 40,
            queues_drained_at=self.now - 10, queues=dict.fromkeys(c.RECOVERY_QUEUE_KEYS, 0),
        )
        self.recovery_receipt.write_text(json.dumps(dict(receipt, **changes)))
        self.recovery_receipt.chmod(0o600)

    def test_device_removed_after_ready_stops_failed_unit_and_verifies_only_candidate(self):
        self.services[c.GATEWAY_UNIT] = dict(c.FAILED_GATEWAY)
        self.recovery_evidence()
        old_inode, new_inode = self.session.stat().st_ino, self.ready.stat().st_ino
        executor = self.executor()
        with self.assertRaisesRegex(c.CutoverError, 'gateway_not_running_for_check'):
            executor.check_live()
        with self.assertRaisesRegex(c.CutoverError, 'gateway_not_stopped'):
            executor.apply()
        self.assertEqual(executor.check_recovery(), 'device_removed_recovery_preflight_verified')
        self.assertEqual(self.actions, [])
        self.assertFalse(executor.journal_pending())

        result = executor.apply_recovery()

        self.assertEqual(result, 'device_removed_recovery_verified_previous_session_preserved')
        self.assertEqual(self.actions, [('stop', c.GATEWAY_UNIT), ('start', c.GATEWAY_UNIT)])
        self.assertEqual(self.session.stat().st_ino, new_inode)
        rollback = self.root / '.doers-whatsapp-rollback-abcdef12'
        self.assertEqual(rollback.stat().st_ino, old_inode)
        self.assertEqual((rollback / 'marker').read_text(), 'session')
        record = json.loads(next(self.root.glob('*.committed.json')).read_text())
        self.assertEqual(record['mode'], 'device_removed')

    def test_recovery_rejects_ambiguous_revocation_scope_and_queue_evidence_before_action(self):
        self.services[c.GATEWAY_UNIT] = dict(c.FAILED_GATEWAY)
        executor = self.executor()
        for changes, error in (
            ({'reason': 'connection_lost'}, 'device_removed_not_confirmed'),
            ({'status_code': 403}, 'device_removed_not_confirmed'),
            ({'bridge_script_hash': 'b' * 16}, 'device_removed_not_confirmed'),
            ({'candidate': str(self.session)}, 'device_removed_receipt_scope_mismatch'),
            ({'new_identity': [1, 2]}, 'device_removed_receipt_scope_mismatch'),
            ({'removed_at': self.now - 61}, 'device_removed_evidence_stale_or_unordered'),
            ({'removed_at': self.now - 1000, 'queues_drained_at': self.now - 601},
             'device_removed_evidence_stale_or_unordered'),
            ({'bridge_queue_observed_at': self.now - 700}, 'device_removed_evidence_stale_or_unordered'),
            ({'queues': dict.fromkeys(c.RECOVERY_QUEUE_KEYS, False)}, 'recovery_queues_not_drained'),
            ({'queues': dict(dict.fromkeys(c.RECOVERY_QUEUE_KEYS, 0), deliveries=1)}, 'recovery_queues_not_drained'),
        ):
            with self.subTest(changes=changes):
                self.recovery_evidence(**changes)
                with self.assertRaisesRegex(c.CutoverError, error):
                    executor.apply_recovery()
        self.recovery_evidence()
        self.recovery_receipt.chmod(0o644)
        with self.assertRaisesRegex(c.CutoverError, 'private_file_permissions'):
            executor.apply_recovery()
        self.assertEqual(self.actions, [])
        self.assertTrue(self.ready.is_dir())
        self.assertFalse(executor.journal_pending())

    def test_recovery_requires_exact_terminal_failed_state_and_confirmed_stop(self):
        self.recovery_evidence()
        executor = self.executor()
        for state in (self.unit('failed', 'failed', 123), self.unit('activating', 'auto-restart', 0)):
            self.services[c.GATEWAY_UNIT] = state
            with self.assertRaisesRegex(c.CutoverError, 'gateway_not_stopped'):
                executor.apply_recovery()
        self.services[c.GATEWAY_UNIT] = dict(c.FAILED_GATEWAY)
        executor.free_port = lambda _: False
        with self.assertRaisesRegex(c.CutoverError, 'gateway_port_not_free'):
            executor.apply_recovery()
        self.assertEqual(self.actions, [])
        executor.free_port = lambda _: True
        with patch.object(executor, 'service_action') as stop:
            with self.assertRaisesRegex(c.CutoverError, 'gateway_not_stopped'):
                executor.apply_recovery()
        stop.assert_called_once_with('stop', c.GATEWAY_UNIT)
        self.assertTrue(self.ready.is_dir())
        self.assertFalse(executor.journal_pending())

    def test_failed_recovery_keeps_both_sessions_and_retries_the_candidate(self):
        self.services[c.GATEWAY_UNIT] = dict(c.FAILED_GATEWAY)
        self.recovery_evidence()
        old_inode, new_inode = self.session.stat().st_ino, self.ready.stat().st_ino
        executor = self.executor(probe=Probe(self.session, self.services, fail_new=True))
        clock = iter([0, 91])
        executor.monotonic = lambda: next(clock)
        with self.assertRaisesRegex(c.CutoverError, 'gateway_verification_timeout'):
            executor.apply_recovery()
        self.assertEqual(self.actions, [('stop', c.GATEWAY_UNIT), ('start', c.GATEWAY_UNIT), ('stop', c.GATEWAY_UNIT)])
        self.assertEqual(self.session.stat().st_ino, new_inode)
        self.assertEqual(self.ready.stat().st_ino, old_inode)
        self.assertTrue(executor.journal_pending())
        with self.assertRaisesRegex(c.CutoverError, 'device_removed_recovery_mode_required'):
            self.executor().apply()

        result = self.executor().apply_recovery()

        self.assertEqual(result, 'device_removed_recovery_verified_previous_session_preserved')
        self.assertEqual(self.actions[-1], ('start', c.GATEWAY_UNIT))
        self.assertEqual(self.session.stat().st_ino, new_inode)
        self.assertEqual((self.root / '.doers-whatsapp-rollback-abcdef12').stat().st_ino, old_inode)

    def test_interruption_after_candidate_verified_finishes_without_another_restart(self):
        self.services[c.GATEWAY_UNIT] = dict(c.FAILED_GATEWAY)
        self.recovery_evidence()
        executor = self.executor()
        executor.move = lambda *_: (_ for _ in ()).throw(OSError('fixture archive interrupted'))
        with self.assertRaisesRegex(OSError, 'fixture archive interrupted'):
            executor.apply_recovery()
        self.assertEqual(self.actions, [('stop', c.GATEWAY_UNIT), ('start', c.GATEWAY_UNIT)])

        self.assertEqual(self.executor().apply_recovery(), 'device_removed_recovery_verified_previous_session_preserved')

        self.assertEqual(self.actions, [('stop', c.GATEWAY_UNIT), ('start', c.GATEWAY_UNIT)])
        self.assertEqual((self.session / 'marker').read_text(), self.ready.name)

    def test_recovery_requires_same_persisted_number_before_start(self):
        self.services[c.GATEWAY_UNIT] = dict(c.FAILED_GATEWAY)
        self.recovery_evidence()
        (self.ready / 'creds.json').write_text(json.dumps({'me': {'id': '5511888888888@s.whatsapp.net'}}))
        with self.assertRaisesRegex(c.CutoverError, 'candidate_phone_mismatch'):
            self.executor().apply_recovery()
        self.assertEqual(self.actions, [])
        self.assertTrue(self.ready.is_dir())

    def test_verified_same_number_cutover_preserves_entire_previous_directory(self):
        old_inode = self.session.stat().st_ino
        new_inode = self.ready.stat().st_ino

        result = self.executor().apply()

        rollback = self.root / '.doers-whatsapp-rollback-abcdef12'
        self.assertEqual(result, 'cutover_verified_previous_session_preserved')
        self.assertEqual(self.session.stat().st_ino, new_inode)
        self.assertEqual(rollback.stat().st_ino, old_inode)
        self.assertEqual((rollback / 'marker').read_text(), 'session')
        self.assertEqual(self.actions, [('start', c.GATEWAY_UNIT)])
        self.assertFalse((self.root / '.doers-whatsapp-cutover.json').exists())
        receipts = list(self.root.glob('.doers-whatsapp-cutover-*.committed.json'))
        self.assertEqual(len(receipts), 1)

    def test_failed_new_gateway_is_stopped_and_previous_session_is_verified(self):
        old_inode = self.session.stat().st_ino
        new_inode = self.ready.stat().st_ino
        probe = Probe(self.session, self.services, fail_new=True)
        clock = iter([0, 0, 91, 91, 91])
        executor = self.executor(probe=probe)
        executor.monotonic = lambda: next(clock)

        with self.assertRaisesRegex(c.CutoverError, 'gateway_verification_timeout'):
            executor.apply()

        failed = self.root / '.doers-whatsapp-failed-abcdef12'
        self.assertEqual(self.session.stat().st_ino, old_inode)
        self.assertEqual(failed.stat().st_ino, new_inode)
        self.assertEqual(self.actions, [('start', c.GATEWAY_UNIT), ('stop', c.GATEWAY_UNIT),
                                        ('start', c.GATEWAY_UNIT)])
        self.assertTrue(Probe(self.session, self.services).connected(NUMBER))
        self.assertEqual(len(list(self.root.glob('.doers-whatsapp-cutover-*.rolled-back.json'))), 1)

    def test_phone_mismatch_never_mutates_and_restores_original_gateway(self):
        (self.ready / 'creds.json').write_text(json.dumps({'me': {'id': '5511888888888@s.whatsapp.net'}}))
        (self.ready / 'creds.json').chmod(0o600)
        old_inode = self.session.stat().st_ino

        with self.assertRaisesRegex(c.CutoverError, 'candidate_phone_mismatch'):
            self.executor().apply()

        self.assertEqual(self.session.stat().st_ino, old_inode)
        self.assertTrue(self.ready.exists())
        self.assertEqual(self.actions, [('start', c.GATEWAY_UNIT)])

    def test_requires_exactly_one_private_ready_candidate_and_stopped_units(self):
        credentials(self.root / '.doers-whatsapp-ready-fedcba98')
        with self.assertRaisesRegex(c.CutoverError, 'ready_candidate_count_invalid'):
            self.executor().apply()
        (self.root / '.doers-whatsapp-ready-fedcba98' / 'creds.json').unlink()
        (self.root / '.doers-whatsapp-ready-fedcba98' / 'marker').unlink()
        (self.root / '.doers-whatsapp-ready-fedcba98').rmdir()
        self.services[c.PAIRING_UNIT] = self.unit('active', 'running', 456)
        with self.assertRaisesRegex(c.CutoverError, 'pairing_unit_not_stopped'):
            self.executor().apply()

    def test_interrupted_exchange_is_diagnosed_by_inode_and_rolled_back(self):
        executor = self.executor()
        old_number = c.paired_number(self.session, uid=os.geteuid())
        record = executor.record(self.ready, c.private_session_identity(self.session, os.geteuid()),
                                 c.private_session_identity(self.ready, os.geteuid()), old_number)
        executor.journal.write(record)
        fixture_exchange(self.session, self.ready)  # interruption before phase update

        result = executor.apply()

        self.assertEqual(result, 'recovered_previous_session')
        self.assertEqual((self.session / 'marker').read_text(), 'session')
        self.assertEqual((self.root / '.doers-whatsapp-failed-abcdef12' / 'marker').read_text(),
                         '.doers-whatsapp-ready-abcdef12')
        self.assertEqual(self.actions, [('start', c.GATEWAY_UNIT)])

    def test_orphan_new_journal_is_promoted_then_recovered(self):
        executor = self.executor()
        number = c.paired_number(self.session, uid=os.geteuid())
        record = executor.record(self.ready, c.private_session_identity(self.session, os.geteuid()),
                                 c.private_session_identity(self.ready, os.geteuid()), number)
        temporary = executor.journal.path.with_name(executor.journal.path.name + '.new')
        temporary.write_text(json.dumps(record))
        temporary.chmod(0o600)
        fixture_exchange(self.session, self.ready)

        result = executor.apply()

        self.assertEqual(result, 'recovered_previous_session')
        self.assertEqual((self.session / 'marker').read_text(), 'session')
        self.assertFalse(temporary.exists())

    def test_committed_interruption_restarts_and_reverifies_new_session(self):
        executor = self.executor()
        number = c.paired_number(self.session, uid=os.geteuid())
        record = executor.record(self.ready, c.private_session_identity(self.session, os.geteuid()),
                                 c.private_session_identity(self.ready, os.geteuid()), number)
        executor.journal.write(record)
        fixture_exchange(self.session, self.ready)
        fixture_move(self.ready, Path(record['rollback']))
        record['phase'] = 'committed'
        executor.journal.write(record)

        result = executor.apply()

        self.assertEqual(result, 'recovered_committed_session')
        self.assertEqual((self.session / 'marker').read_text(), '.doers-whatsapp-ready-abcdef12')
        self.assertEqual(self.actions, [('start', c.GATEWAY_UNIT)])
        self.assertEqual(len(list(self.root.glob('.doers-whatsapp-cutover-*.committed.json'))), 1)

    def test_interrupted_rollback_from_ready_finishes_quarantine(self):
        self.run_interrupted_rollback_after_exchange('candidate')

    def test_interrupted_rollback_from_archive_finishes_quarantine(self):
        self.run_interrupted_rollback_after_exchange('rollback')

    def run_interrupted_rollback_after_exchange(self, previous_location):
        executor = self.executor()
        number = c.paired_number(self.session, uid=os.geteuid())
        record = executor.record(self.ready, c.private_session_identity(self.session, os.geteuid()),
                                 c.private_session_identity(self.ready, os.geteuid()), number)
        executor.journal.write(record)
        fixture_exchange(self.session, self.ready)
        if previous_location == 'rollback':
            fixture_move(self.ready, Path(record['rollback']))
        record['phase'] = 'rolling_back'
        executor.journal.write(record)
        fixture_exchange(self.session, Path(record[previous_location]))

        result = executor.apply()

        self.assertEqual(result, 'recovered_previous_session')
        self.assertEqual((self.session / 'marker').read_text(), 'session')
        self.assertEqual((Path(record['failed']) / 'marker').read_text(), self.ready.name)
        self.assertEqual(self.actions, [('start', c.GATEWAY_UNIT)])

    def test_interrupted_rollback_after_candidate_quarantine_finishes_restore(self):
        executor = self.executor()
        number = c.paired_number(self.session, uid=os.geteuid())
        record = executor.record(self.ready, c.private_session_identity(self.session, os.geteuid()),
                                 c.private_session_identity(self.ready, os.geteuid()), number)
        executor.journal.write(record)
        fixture_exchange(self.session, self.ready)
        record['phase'] = 'rolling_back'
        executor.journal.write(record)
        fixture_exchange(self.session, self.ready)
        fixture_move(self.ready, Path(record['failed']))

        result = executor.apply()

        self.assertEqual(result, 'recovered_previous_session')
        self.assertEqual((self.session / 'marker').read_text(), 'session')
        self.assertEqual(self.actions, [('start', c.GATEWAY_UNIT)])

    def test_live_check_is_read_only_for_running_empty_exact_gateway(self):
        self.services[c.GATEWAY_UNIT] = self.unit('active', 'running', 123)
        old_inode = self.session.stat().st_ino
        new_inode = self.ready.stat().st_ino

        result = self.executor().check_live()

        self.assertEqual(result, 'live_preflight_verified')
        self.assertEqual(self.session.stat().st_ino, old_inode)
        self.assertEqual(self.ready.stat().st_ino, new_inode)
        self.assertEqual(self.actions, [])

    def test_qr_check_needs_no_candidate_and_rejects_session_mode_0755(self):
        (self.ready / 'creds.json').unlink()
        (self.ready / 'marker').unlink()
        self.ready.rmdir()
        self.services[c.GATEWAY_UNIT] = self.unit('active', 'running', 123)

        self.assertEqual(self.executor().check_qr(), 'qr_preflight_verified')
        self.assertFalse((self.root / '.doers-whatsapp-cutover.lock').exists())

        self.session.chmod(0o755)
        with self.assertRaisesRegex(c.CutoverError, 'private_session_metadata_invalid'):
            self.executor().check_qr()
        self.assertEqual(self.actions, [])

    def test_arm_must_be_removed_before_check_or_cutover(self):
        arm = self.root / 'pairing-arm.json'
        arm.write_text('{}')
        self.services[c.GATEWAY_UNIT] = self.unit('active', 'running', 123)
        with self.assertRaisesRegex(c.CutoverError, 'pairing_arm_not_removed'):
            self.executor().check_live()
        self.services[c.GATEWAY_UNIT] = self.unit('inactive', 'dead', 0)
        with self.assertRaisesRegex(c.CutoverError, 'pairing_arm_not_removed'):
            self.executor().apply()
        self.assertEqual(self.actions, [])

    def test_gateway_probe_requires_zero_queue_and_exact_connected_number(self):
        probe = object.__new__(c.GatewayProbe)
        probe.config = self.config
        probe.service_uid = os.geteuid()

        class Observer:
            def status(_self):
                return {'state': 'connected', 'connected_number': NUMBER}

        probe.observer = Observer()
        health = {'status': 'connected', 'session': str(self.session), 'scriptHash': 'a' * 16,
                  'queueLength': 0, 'authenticated': True}
        probe.health = lambda: dict(health)
        self.assertTrue(probe.connected(NUMBER))
        health['queueLength'] = 1
        self.assertFalse(probe.connected(NUMBER))
        health['queueLength'] = 0
        self.assertFalse(probe.connected('+5511888888888'))

    def test_free_port_accepts_only_explicit_loopback_refusal(self):
        class Socket:
            def __init__(_self, result):
                _self.result = result
            def __enter__(_self):
                return _self
            def __exit__(_self, *_):
                return False
            def settimeout(_self, _timeout):
                pass
            def connect_ex(_self, address):
                self.assertEqual(address, ('127.0.0.1', 3000))
                return _self.result

        with patch.object(c.socket, 'socket', return_value=Socket(c.errno.ECONNREFUSED)):
            self.assertTrue(c.port_is_free(3000))
        with patch.object(c.socket, 'socket', return_value=Socket(c.errno.ETIMEDOUT)):
            self.assertFalse(c.port_is_free(3000))

    def test_manifest_pins_release_bytes_and_has_no_runtime_path_arguments(self):
        version = self.root / 'release-manifest.json'
        version.write_bytes(Path(c.__file__).read_bytes())
        version.chmod(0o600)
        manifest = self.root / 'cutover.json'
        data = {
            'schema': 1,
            'organization_id': self.config.organization_id,
            'agent_id': self.config.agent_id,
            'session': str(self.session),
            'gateway_state': str(self.state),
            'port': 3000,
            'bridge_script_hash': 'a' * 16,
            'version_file': str(version),
            'version_sha256': c.hashlib.sha256(version.read_bytes()).hexdigest(),
        }
        manifest.write_text(json.dumps(data))
        manifest.chmod(0o600)

        loaded = c.load_manifest(manifest, root_uid=os.geteuid())
        self.assertEqual(loaded.session, self.session)
        version.write_text('{"commit":"changed"}\n')
        with self.assertRaisesRegex(c.CutoverError, 'release_version_changed'):
            c.load_manifest(manifest, root_uid=os.geteuid())

        with patch.object(c.sys, 'platform', 'linux'), patch.object(c.os, 'geteuid', return_value=0):
            with redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                c.main(['--apply', '--maintenance-approved', '--session', str(self.session)])


if __name__ == '__main__':
    unittest.main()
