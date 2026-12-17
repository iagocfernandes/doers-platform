import hashlib
import json
import os
from pathlib import Path
import stat
import subprocess
import tempfile
from threading import Event
from types import SimpleNamespace
import time
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.integration_configuration_service import IntegrationConfigurationService
from backend.operations import BrokerError
from backend.platform import Settings, SupabaseGateway
from backend.tenant_integrations import utc_now
from backend.test_tenant_integrations import AGENT_A, ORG_A, ORG_B, PNG, USER_A, USER_B
from backend.whatsapp_native_pairing_service import (
    LIBATOMIC, LIBATOMIC_SHA256, NativePairingHost, NativePairingService, settings_peer, verify_digest, write_handoff,
)
from backend.whatsapp_pairing_contract import CANCEL, HANDOFF_PREFIX, READY_PREFIX, STAGING_PREFIX, START, STATUS, session_identity
from backend.whatsapp_pairing_ticket import issue_ticket, verify_ticket

ACTIVE_PHONE = '+12025550123'
OTHER_PHONE = '+12025550456'
FIXTURE_TICKET_KEY = b'k' * 32


def credentials(session, number):
    path = session / 'creds.json'
    path.write_text(json.dumps({'me': {'id': number[1:] + ':3@s.whatsapp.net'}, 'fixture': True}))
    path.chmod(0o600)


class FakeProcess:
    def __init__(self, directory):
        reader, self.writer = os.pipe()
        self.stdout = os.fdopen(reader, 'rb')
        self.directory = directory
        self.code = None
        self.emit(event='started', session=str(directory))

    def emit(self, **event):
        os.write(self.writer, (json.dumps(event) + '\n').encode())

    def finish(self, code):
        if self.code is None:
            self.code = code
            os.close(self.writer)

    def finish_pairing(self, number):
        credentials(self.directory, number)
        self.emit(event='connected', user={'id': 'fixture-id', 'name': 'not returned'})
        self.finish(0)

    def wait(self, timeout=None):
        return self.code

    def poll(self):
        return self.code

    def kill(self):
        self.finish(-9)


class ActiveNativeHost:
    def __init__(self, root):
        self.session = root / 'session'
        self.session.mkdir(mode=0o700)
        credentials(self.session, ACTIVE_PHONE)
        self.active = ACTIVE_PHONE
        self.gateway_pid = 511
        self.timer_running = True
        self.activation_status = None
        self.evidence = None
        self.process_ready = Event()
        self.processes = []

    recovery_required = NativePairingHost.recovery_required
    ready_candidate = NativePairingHost.ready_candidate
    unreconciled = NativePairingHost.unreconciled

    def active_gateway(self):
        if self.active:
            return self.active, self.gateway_pid

    def activation_available(self):
        return self.timer_running

    def activation(self):
        return self.activation_status

    def activation_evidence(self, gateway_pid):
        return self.evidence if gateway_pid == self.gateway_pid else None

    metadata_ready = NativePairingHost.metadata_ready

    def spawn(self, directory):
        process = FakeProcess(directory)
        self.processes.append(process)
        self.process_ready.set()
        return process


class NativePairingTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.session_parent = self.root / 'wa'
        self.session_parent.mkdir()
        self.host = ActiveNativeHost(self.session_parent)
        self.native_time = time.monotonic()
        self.replay_path = self.root / 'commands.sqlite3'
        self.service = NativePairingService(ORG_A, AGENT_A, self.host, render=lambda value: PNG,
            promote=os.rename, monotonic=lambda: self.native_time, replay_path=self.replay_path)
        self.addCleanup(self.service.close)
        self.snapshot_before = (self.host.session / 'creds.json').read_bytes()
        self.scope = dict(organization_id=ORG_A, agent_id=AGENT_A, profile_id='default')
        self.key = str(uuid4())

    def wait_for(self, predicate):
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            result = predicate()
            if result:
                return result
            time.sleep(.01)
        self.fail('Synthetic pairing state did not arrive')

    def request(self, operation=STATUS, actor_id=USER_A, **kwargs):
        if operation == START and 'owner_ticket' not in kwargs:
            kwargs['owner_ticket'] = self.issue_ticket(kwargs['idempotency_key'], actor_id=actor_id)
        return self.service.request(operation, **self.scope, actor_id=actor_id, **kwargs)['integrations'][0]

    def issue_ticket(self, key, *, actor_id=USER_A):
        return issue_ticket(FIXTURE_TICKET_KEY, self.service.scope, actor_id, key)

    def start(self):
        self.assertTrue(self.request()['can_connect'])
        state = self.request(START, idempotency_key=self.key)
        self.assertEqual(state['pairing_attempt_id'], self.key)
        self.assertTrue(self.host.process_ready.wait(2))
        return self.host.processes[-1]

    def assert_original(self):
        self.assertEqual(self.host.active, ACTIVE_PHONE)
        self.assertEqual((self.host.session / 'creds.json').read_bytes(), self.snapshot_before)

    def test_expire_cancel_and_retry_while_preserving_original(self):
        process = self.start()
        self.request(START, idempotency_key=self.key)
        self.assertEqual(len(self.host.processes), 1)
        process.emit(event='qr', qr='synthetic pairing credential abcdefghijklmnop')
        state = self.wait_for(lambda: self.request() if self.request()['state'] == 'qr_pending' else None)
        self.assertEqual(state['qr_data_url'], PNG)
        self.assertNotIn('pairing_attempt_id', self.request(actor_id=USER_B))
        self.assertIsNone(self.request(actor_id=USER_B)['qr_data_url'])
        with self.assertRaises(BrokerError):
            self.request(CANCEL, actor_id=USER_B, attempt_id=self.key, idempotency_key=str(uuid4()))
        self.native_time += 21
        self.assertIsNone(self.request()['qr_data_url'])
        process.emit(event='qr', qr='synthetic renewed credential abcdefghijklmnop')
        self.wait_for(lambda: self.request()['qr_data_url'])
        self.request(CANCEL, attempt_id=self.key, idempotency_key=str(uuid4()))
        self.wait_for(lambda: self.request()['can_connect'])
        self.assert_original()
        self.assertIsNone(self.host.ready_candidate(self.service.scope))
        self.request(START, idempotency_key=self.key)
        self.assertEqual(len(self.host.processes), 1, 'a received retry cannot start a new process')
        self.key = str(uuid4())
        self.host.process_ready.clear()
        self.start()
        self.native_time += 121
        self.wait_for(lambda: self.request()['state'] == 'expired')
        self.assertEqual(len(self.host.processes), 2)
        self.assert_original()

    def test_wrong_number_requires_reconciliation(self):
        self.start().finish_pairing(OTHER_PHONE)
        state = self.wait_for(lambda: self.request() if self.request()['state'] == 'error' else None)
        self.assertEqual(state['reason_code'], 'native_pairing_number_mismatch')
        self.assertFalse(state['can_connect'])
        self.assertIsNone(self.host.ready_candidate(self.service.scope))
        self.assert_original()

    def test_ready_pairing_survives_offline_gateway_and_executor_restart(self):
        self.start().finish_pairing(ACTIVE_PHONE)
        self.wait_for(lambda: self.request()['reason_code'] == 'native_activation_pending')
        candidate = self.host.ready_candidate(self.service.scope)
        token = candidate.name.removeprefix(READY_PREFIX)
        handoff = candidate.parent / (HANDOFF_PREFIX + token + '.json')
        receipt = json.loads(handoff.read_text())
        self.assertEqual(stat.S_IMODE(handoff.stat().st_mode), 0o600)
        self.assertEqual(receipt, dict(schema=1, attempt_token=token, organization_id=ORG_A, agent_id=AGENT_A,
            profile_id='default', official_identity=session_identity(self.host.session, os.geteuid()),
            ready_identity=session_identity(candidate, os.geteuid()), gateway_pid=self.host.gateway_pid,
            attempt_started_at=receipt['attempt_started_at'], confirmed_at=receipt['confirmed_at'],
            owner_ticket=receipt['owner_ticket']))
        claims = verify_ticket(receipt['owner_ticket'], FIXTURE_TICKET_KEY, self.service.scope, attempt_token=token,
            attempt_started_at=receipt['attempt_started_at'], confirmed_at=receipt['confirmed_at'])
        self.assertEqual((claims['actor_id'], claims['idempotency_key']), (USER_A, self.key))
        self.assertLessEqual(abs(time.time() - receipt['confirmed_at']), 5)
        self.host.active = None
        self.host.timer_running = False
        restarted = NativePairingService(ORG_A, AGENT_A, self.host, replay_path=self.replay_path)
        self.addCleanup(restarted.close)

        for service in (self.service, restarted):
            self.assertEqual(self.host.ready_candidate(self.service.scope), candidate)
            state = service.request(STATUS, **self.scope, actor_id=USER_A)['integrations'][0]
            self.assertEqual((state['state'], state['reason_code']), ('connecting', 'native_activation_pending'))
            self.assertFalse(state['can_connect'])
            self.assertFalse(state['can_disconnect'])
            self.assertIsNone(state['qr_data_url'])
            new_ticket = self.issue_ticket(self.key)
            self.assertNotEqual(new_ticket, receipt['owner_ticket'])
            replay = service.request(START, **self.scope, actor_id=USER_A, idempotency_key=self.key, owner_ticket=new_ticket)
            self.assertEqual(replay['integrations'][0]['reason_code'], 'native_activation_pending')
            self.assertEqual(replay['integrations'][0]['activation_generation'], state['activation_generation'])
            self.assertEqual(json.loads(handoff.read_text())['owner_ticket'], receipt['owner_ticket'])
            with self.assertRaises(BrokerError) as error:
                different_key = str(uuid4())
                service.request(START, **self.scope, actor_id=USER_A, idempotency_key=different_key,
                                owner_ticket=self.issue_ticket(different_key))
            self.assertEqual(error.exception.code, 'native_pairing_recovery')
        self.assertEqual(len(self.host.processes), 1)
        self.assertEqual((self.host.session / 'creds.json').read_bytes(), self.snapshot_before)

    def test_gateway_must_still_be_confirmed_when_promoting_new_credentials(self):
        process = self.start()
        self.host.active = None
        process.finish_pairing(ACTIVE_PHONE)
        self.wait_for(lambda: self.request()['reason_code'] == 'native_pairing_recovery')
        self.assertIsNone(self.host.ready_candidate(self.service.scope))
        self.assertTrue(next(self.host.session.parent.glob(STAGING_PREFIX + '*')).is_dir())

    def test_positive_scan_can_preserve_candidate_after_drop_with_pre_scan_evidence(self):
        now = int(time.time())
        self.host.evidence = dict(bridge_pid=521, bridge_queue_observed_at=now, bridge_queue_length=0,
            served_profiles=['default', 'head'], gateway_idle_observed_at=now - 1,
            bridge_log_identity=[51, 98], bridge_log_offset=1024)
        process = self.start()
        expected = dict(self.host.evidence)
        self.host.active = None
        self.host.evidence = None
        process.finish_pairing(ACTIVE_PHONE)
        self.wait_for(lambda: self.request()['reason_code'] == 'native_activation_pending')
        candidate = self.host.ready_candidate(self.service.scope)
        token = candidate.name.removeprefix(READY_PREFIX)
        receipt = json.loads((candidate.parent / (HANDOFF_PREFIX + token + '.json')).read_text())
        self.assertEqual({key: receipt[key] for key in expected}, expected)
        self.assertLessEqual(receipt['attempt_started_at'], receipt['confirmed_at'])
        self.assertEqual((self.host.session / 'creds.json').read_bytes(), self.snapshot_before)
        self.assertIsNone(self.request()['qr_data_url'])

    def test_original_process_must_match_the_start_witness(self):
        process = self.start()
        self.host.gateway_pid += 1
        process.finish_pairing(ACTIVE_PHONE)
        self.wait_for(lambda: self.request()['reason_code'] == 'native_pairing_recovery')
        self.assertIsNone(self.host.ready_candidate(self.service.scope))
        self.assert_original()

    def test_pre_drop_evidence_requires_queue_health_idle_gateway_and_pinned_live_process(self):
        host = object.__new__(NativePairingHost)
        host.observer = Mock()
        host.observer.gateway_state = self.root / 'gateway_state.json'
        now = int(time.time())
        gateway = dict(pid=511, hermes_home=str(self.root), gateway_state='running', active_agents=0,
                       restart_requested=False, served_profiles=['default', 'other'],
                       platforms={'whatsapp': {'state': 'connected'}})
        host.observer.gateway_snapshot.return_value = (gateway, now - 1)
        host.observer.connected_health.return_value = {'queueLength': 0}
        host.observer.clock.return_value = now
        host.processes = Mock()
        host.processes.process.side_effect = lambda pid: dict(pid=pid, ticks=pid * 10)
        host.processes.bridge.return_value = dict(pid=521, ticks=5210)
        host.bridge_log = Mock(return_value=([51, 98], 1024))
        self.assertEqual(host.activation_evidence(511), dict(bridge_pid=521, bridge_queue_observed_at=now,
            bridge_queue_length=0, served_profiles=['default', 'other'], gateway_idle_observed_at=now - 1,
            bridge_log_identity=[51, 98], bridge_log_offset=1024))
        host.observer.connected_health.return_value['queueLength'] = 1
        self.assertEqual(host.activation_evidence(511), {})
        host.observer.connected_health.return_value['queueLength'] = 0
        gateway['active_agents'] = 1
        self.assertEqual(host.activation_evidence(511), {})
        gateway['active_agents'] = 0
        host.bridge_log.side_effect = [([51, 98], 1024), ([51, 99], 1025)]
        self.assertIsNone(host.activation_evidence(511), 'a rotated log cannot corroborate that bridge')

    def test_ready_requires_a_unique_private_candidate_and_matching_identity(self):
        parent = self.host.session.parent
        token = 'a' * 32
        candidate = parent / (READY_PREFIX + token)
        candidate.mkdir(mode=0o700)
        credentials(candidate, ACTIVE_PHONE)
        self.host.active = None
        self.assertIsNone(self.host.ready_candidate(self.service.scope))
        self.assertEqual(self.request()['reason_code'], 'native_pairing_recovery')
        write_handoff(candidate, self.service.scope, SimpleNamespace(token=token,
            official_identity=session_identity(self.host.session, os.geteuid()),
            gateway_pid=self.host.gateway_pid, started_at=int(time.time()), owner_ticket='fixture'), time.time())
        self.assertEqual(self.host.ready_candidate(self.service.scope), candidate)
        self.assertEqual(self.request()['reason_code'], 'native_pairing_recovery', 'a receipt alone is not a broker attempt')

        for name in (READY_PREFIX + 'bbbbbbbb', STAGING_PREFIX + 'bbbbbbbb',
                     '.doers-whatsapp-cutover.json', '.doers-whatsapp-cutover.json.new'):
            with self.subTest(artifact=name):
                artifact = parent / name
                artifact.mkdir()
                self.assertEqual(self.request()['reason_code'], 'native_pairing_recovery')
                artifact.rmdir()

        credentials(candidate, OTHER_PHONE)
        self.assertEqual(self.request()['reason_code'], 'native_pairing_recovery')
        credentials(candidate, ACTIVE_PHONE)
        credentials(self.host.session, OTHER_PHONE)
        self.assertEqual(self.request()['reason_code'], 'native_pairing_recovery')
        credentials(self.host.session, ACTIVE_PHONE)
        candidate.chmod(0o755)
        self.assertEqual(self.request()['reason_code'], 'native_pairing_recovery')
        candidate.chmod(0o700)
        target = parent / 'fixture-session'
        candidate.rename(target)
        candidate.symlink_to(target, target_is_directory=True)
        self.assertEqual(self.request()['reason_code'], 'native_pairing_recovery')
        candidate.unlink()
        target.rename(parent / (READY_PREFIX + 'invalid!'))
        self.assertEqual(self.request()['reason_code'], 'native_pairing_recovery')

    def test_approved_native_node_and_bridge_metadata_matches_host_inventory(self):
        fixture = self.root / 'approved-file'
        fixture.write_bytes(b'metadata fixture')
        digest = hashlib.sha256(fixture.read_bytes()).hexdigest()
        fixture.chmod(0o664)
        verify_digest(fixture, digest)
        with self.assertRaises(ValueError):
            verify_digest(fixture, digest, executable=True)
        fixture.chmod(0o755)
        # The hardened CI container mounts /tmp noexec, where nothing is executable.
        if not os.statvfs(fixture.parent).f_flag & getattr(os, 'ST_NOEXEC', 0):
            verify_digest(fixture, digest, executable=True)
        fixture.chmod(0o666)
        with self.assertRaises(ValueError):
            verify_digest(fixture, digest)

    def test_libatomic_pin_requires_root_owned_non_writable_path_and_exact_bytes(self):
        fixture = self.root / 'libatomic.so.1.2.0'
        fixture.write_bytes(b'library fixture')
        digest = hashlib.sha256(fixture.read_bytes()).hexdigest()
        directory = SimpleNamespace(st_mode=stat.S_IFDIR | 0o755, st_uid=0)
        library = SimpleNamespace(st_mode=stat.S_IFREG | 0o644, st_uid=0)
        with (patch('backend.whatsapp_native_pairing_service.absolute', return_value=fixture),
              patch.object(type(fixture), 'lstat', return_value=directory) as ancestor,
              patch('backend.whatsapp_native_pairing_service.os.fstat', return_value=library) as descriptor):
            verify_digest(fixture, digest, root_owned=True)
            with self.assertRaisesRegex(ValueError, 'release changed'):
                verify_digest(fixture, 'a' * 64, root_owned=True)
            for owner, mode in ((999, 0o755), (0, 0o775), (0, 0o777)):
                ancestor.return_value = SimpleNamespace(st_mode=stat.S_IFDIR | mode, st_uid=owner)
                with self.assertRaisesRegex(ValueError, 'Untrusted pairing library directory'):
                    verify_digest(fixture, digest, root_owned=True)
            ancestor.return_value = directory
            for owner, mode in ((999, 0o644), (0, 0o664)):
                descriptor.return_value = SimpleNamespace(st_mode=stat.S_IFREG | mode, st_uid=owner)
                with self.assertRaisesRegex(ValueError, 'Invalid pairing release metadata'):
                    verify_digest(fixture, digest, root_owned=True)
        symlink = self.root / 'aliased.so'
        symlink.symlink_to(fixture)
        with self.assertRaisesRegex(ValueError, 'Invalid host path'):
            verify_digest(symlink, digest, root_owned=True)

    def test_probe_and_bridge_use_same_clean_environment_after_verified_libatomic_pin(self):
        host = object.__new__(NativePairingHost)
        host.node = self.root / 'node'
        host.bridge = self.root / 'source' / 'bridge.js'
        host.node_digest, host.bridge_digest = 'a' * 64, 'b' * 64
        staging = self.root / 'staging'
        calls = Mock()
        calls.probe.return_value = subprocess.CompletedProcess([str(host.node), '--version'], 0, stdout=b'v26.12.1\n')
        with (patch.dict(os.environ, {'PATH': '/outside', 'HOME': '/outside', 'LD_PRELOAD': '/outside.so',
                                     'LD_LIBRARY_PATH': '/outside', 'NODE_OPTIONS': '--require /outside',
                                     'HERMES_SECRET_FIXTURE': 'private', 'HTTPS_PROXY': 'http://outside'}),
              patch('backend.whatsapp_native_pairing_service.verify_digest', calls.verify),
              patch('backend.whatsapp_native_pairing_service.subprocess.run', calls.probe),
              patch('backend.whatsapp_native_pairing_service.subprocess.Popen', calls.bridge)):
            self.assertIs(host.spawn(staging), calls.bridge.return_value)
            self.assertEqual([entry[0] for entry in calls.mock_calls], ['verify', 'verify', 'verify', 'probe', 'bridge'])
            calls.verify.assert_called_with(LIBATOMIC, LIBATOMIC_SHA256, root_owned=True)
            self.assertEqual(calls.probe.call_args.args[0], [str(host.node), '--version'])
            self.assertTrue(calls.probe.call_args.kwargs['check'])
            self.assertEqual(calls.probe.call_args.kwargs['timeout'], 5)
            self.assertEqual(calls.bridge.call_args.args[0], [str(host.node), str(host.bridge),
                '--pair-only', '--pair-json', '--session', str(staging), '--mode', 'bot'])
            child = calls.bridge.call_args.kwargs['env']
            self.assertEqual(calls.probe.call_args.kwargs['env'], child)
            self.assertEqual(child, {
                'PATH': '/usr/bin:/bin', 'HOME': str(staging), 'HERMES_HOME': str(staging), 'LANG': 'C.UTF-8',
                'LD_PRELOAD': str(LIBATOMIC),
                'WHATSAPP_DM_POLICY': 'disabled', 'WHATSAPP_GROUP_POLICY': 'disabled',
                'WHATSAPP_FORWARD_OWNER_MESSAGES': 'false', 'WHATSAPP_SEND_READ_RECEIPTS': 'false',
            })
            calls.bridge.reset_mock()
            calls.probe.side_effect = subprocess.CalledProcessError(127, [str(host.node), '--version'])
            with self.assertRaises(subprocess.CalledProcessError):
                host.spawn(staging)
            calls.bridge.assert_not_called()

    def test_existing_session_metadata_checked_before_start_without_changing_it(self):
        self.host.session.chmod(0o755)
        state = self.request()
        self.assertEqual(state['reason_code'], 'native_session_metadata_required')
        self.assertFalse(state['can_connect'])
        with self.assertRaises(BrokerError) as error:
            self.request(START, idempotency_key=self.key)
        self.assertEqual(error.exception.code, 'native_session_metadata_required')
        self.assertEqual(self.host.session.stat().st_mode & 0o777, 0o755)
        self.assertEqual(self.host.processes, [])
        self.host.session.chmod(0o700)
        self.assertTrue(self.request()['can_connect'])
        self.assert_original()

    def test_headless_passkey_failure_is_visible_and_blocks_retry(self):
        process = self.start()
        process.emit(event='error', error='passkey_required')
        process.finish(1)
        state = self.wait_for(lambda: self.request() if self.request()['state'] == 'error' else None)
        self.assertEqual(state['reason_code'], 'native_passkey_required')
        self.assertFalse(state['can_connect'])
        with self.assertRaises(BrokerError):
            self.request(START, idempotency_key=str(uuid4()))
        self.assert_original()

    def test_timer_and_connected_proof_are_required(self):
        self.host.timer_running = False
        self.assertFalse(self.request()['can_connect'])
        self.assertEqual(self.request()['reason_code'], 'native_activation_unavailable')
        with self.assertRaises(BrokerError) as error:
            self.request(START, idempotency_key=self.key)
        self.assertEqual(error.exception.code, 'native_activation_unavailable')
        self.host.timer_running = True
        self.host.active = None
        self.assertEqual(self.request()['reason_code'], 'native_session_preserved')
        self.assertEqual(self.host.processes, [])

    def test_start_requires_an_owner_ticket_bound_to_this_broker_command(self):
        ticket = self.issue_ticket(self.key, actor_id=USER_B)
        with self.assertRaises(BrokerError) as error:
            self.service.request(START, **self.scope, actor_id=USER_A, idempotency_key=self.key)
        self.assertEqual(error.exception.code, 'invalid_change')
        with self.assertRaises(BrokerError) as error:
            self.request(START, idempotency_key=self.key, owner_ticket=ticket)
        self.assertEqual(error.exception.code, 'invalid_change')
        self.assertEqual(self.host.processes, [])

    def test_same_uid_peer_needs_exact_reserved_docker_cgroup(self):
        proc = self.root / 'proc'
        process = proc / '511'
        process.mkdir(parents=True)
        group = process / 'cgroup'
        good = '0::/doerswhatsappsettings.slice/docker-' + 'a' * 64 + '.scope\n'
        group.write_text(good)
        self.assertTrue(settings_peer(511, proc))
        for value in (good.replace('doerswhatsappsettings', 'system'), '0::/system.slice/steve-gateway.service\n',
                      good.replace('.scope', '.scope/nested'), good + '0::/another\n', good * 1024):
            group.write_text(value)
            self.assertFalse(settings_peer(511, proc))
        self.assertFalse(settings_peer(512, proc))
        group.unlink()
        group.symlink_to(self.root / 'trusted')
        (self.root / 'trusted').write_text(good)
        self.assertFalse(settings_peer(511, proc))

    def test_http_channels_flow_keeps_active_account_and_limits_qr_to_initiating_owner(self):
        class Observer:
            def request(inner, *args, **kwargs):
                active = self.host.active is not None
                row = dict(id='whatsapp', configured=True,
                    state='connected' if active else 'error', observed_at=utc_now().isoformat(),
                    connected_number=self.host.active, reason_code=None if active else 'bridge_unavailable',
                    expires_at=None, qr_data_url=None, can_connect=False, can_disconnect=False)
                if self.host.activation_status:
                    source = self.host.activation_status
                    row['native_activation'] = dict(phase=source['phase'], generation=source['generation'])
                return dict(self.scope, integrations=[row])

        transport = Mock(wraps=self.service)
        configuration = IntegrationConfigurationService([
            dict(organization_id=ORG_A, agent_id=AGENT_A,
                 whatsapp_status_socket='/run/doers-status-fixture/broker.sock',
                 whatsapp_pairing_socket='/run/doers-pair-fixture/broker.sock')],
            self.root / 'configurations', whatsapp_status_client_factory=lambda path: Observer(),
            whatsapp_pairing_client_factory=lambda path: transport)
        self.addCleanup(configuration.close)

        class Bindings:
            def integration_configuration_client(inner, org, agent):
                return configuration

        self.actor, self.role = USER_A, 'owner'

        class Gateway:
            require_organization = SupabaseGateway.require_organization
            require_operator = SupabaseGateway.require_operator

            def verify(inner, authorization):
                self.assertEqual(authorization, 'Bearer pairing-fixture')
                return {'id': self.actor}, 'fixture'

            def agents(inner, user, token, org, agent):
                return [dict(organization_id=org, id=agent)] if (org, agent) == (ORG_A, AGENT_A) else []

            def memberships(inner, user, token, org):
                return [dict(organization_id=org, role=self.role)] if org == ORG_A else []

        origin = 'http://127.0.0.1:4187'
        app = create_app(settings=Settings(mode='supabase'), gateway=Gateway(), bindings=Bindings())
        path = f'/api/agents/{AGENT_A}/integrations'
        query = f'?organization_id={ORG_A}&profile_id=default'
        headers = {'X-Doers-Client': 'panel', 'Origin': origin, 'Authorization': 'Bearer pairing-fixture'}

        def row(response):
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.headers['cache-control'], 'no-store')
            return response.json()['integrations'][0]

        with (TestClient(app, base_url=origin) as client,
              patch('backend.tenant_integrations.load_panel_secret', return_value=FIXTURE_TICKET_KEY) as signer):
            initial = row(client.get(path + query, headers=headers))
            self.assertEqual((initial['state'], initial['connected_number'], initial['can_connect']),
                             ('connected', ACTIVE_PHONE, True))
            start = path + '/whatsapp/native-pairing/connect'
            cancel = path + '/whatsapp/native-pairing/disconnect'
            body = dict(idempotency_key=self.key)
            cancel_body = dict(idempotency_key=str(uuid4()), attempt_id=self.key)
            before = transport.request.call_count
            for role in ('viewer', 'operator'):
                self.role = role
                self.assertEqual(client.post(start + query, headers=headers, json=body).status_code, 403)
                self.assertEqual(client.post(cancel + query, headers=headers, json=cancel_body).status_code, 403)
            self.role = 'owner'
            for suffix in ('/whatsapp/native-pairing/rotate', '/gmail/native-pairing/connect',
                           '/whatsapp/native-pairing/connect/extra'):
                rejected = client.post(path + suffix + query, headers=headers, json=body)
                self.assertEqual(rejected.status_code, 405)
                self.assertEqual(rejected.json()['detail']['code'], 'read_only')
            self.assertEqual(client.post(start + query.replace(ORG_A, ORG_B), headers=headers, json=body).status_code, 404)
            self.assertEqual(client.post(start + query.replace('default', 'other'), headers=headers, json=body).status_code, 409)
            self.assertEqual(client.post(start + query, headers=dict(headers, Origin='https://evil.example'),
                                         json=body).status_code, 403)
            oversized = json.dumps(body) + ' ' * 1024
            json_headers = dict(headers, **{'Content-Type': 'application/json'})
            self.assertEqual(client.post(start + query, headers=json_headers, content=oversized).status_code, 400)
            self.assertEqual(client.post(start + query, headers=json_headers | {'Content-Length': '2'},
                                         content=oversized).status_code, 413)
            self.assertEqual(transport.request.call_count, before)
            self.assertEqual(client.post(start + query, headers=headers, json=body | {'owner_ticket': 'forged'}).status_code, 400)
            signer.assert_not_called()

            mutation = row(client.post(start + query, headers=headers, json=body))
            self.assertEqual(mutation['pairing_attempt_id'], self.key)
            ticket = transport.request.call_args.kwargs['owner_ticket']
            self.assertNotIn('owner_ticket', json.dumps(mutation))
            transport.request.assert_called_with(START, ORG_A, AGENT_A,
                profile_id='default', actor_id=USER_A, idempotency_key=self.key, owner_ticket=ticket)
            retry = row(client.post(start + query, headers=headers, json=body))
            self.assertNotEqual(transport.request.call_args.kwargs['owner_ticket'], ticket)
            self.assertEqual(retry['activation_generation'], mutation['activation_generation'])
            self.assertTrue(self.host.process_ready.wait(2))
            row(client.post(cancel + query, headers=headers, json=cancel_body))
            transport.request.assert_called_with(CANCEL, ORG_A, AGENT_A, profile_id='default', actor_id=USER_A,
                idempotency_key=cancel_body['idempotency_key'], attempt_id=self.key)
            self.wait_for(lambda: self.request()['can_connect'])
            self.assert_original()

            self.key = str(uuid4())
            self.host.process_ready.clear()
            row(client.post(start + query, headers=headers, json=dict(idempotency_key=self.key)))
            self.assertTrue(self.host.process_ready.wait(2))
            process = self.host.processes[-1]
            process.emit(event='qr', qr='synthetic pairing credential abcdefghijklmnop')
            self.wait_for(lambda: self.request()['qr_data_url'])
            active = row(client.get(path + query, headers=headers))
            self.assertEqual((active['state'], active['qr_data_url'], active['connected_number']),
                             ('qr_pending', PNG, ACTIVE_PHONE))
            self.assertTrue(active['active_session'])
            generation = active['activation_generation']
            self.role = 'operator'
            before = transport.request.call_count
            operator = row(client.get(path + query, headers=headers))
            self.assertEqual(transport.request.call_count, before)
            self.assertEqual(operator['state'], 'connected')
            self.assertIsNone(operator['qr_data_url'])
            self.assertFalse(operator['can_disconnect'])
            self.assertNotIn('activation_generation', operator)
            self.role, self.actor = 'owner', USER_B
            other_owner = row(client.get(path + query, headers=headers))
            self.assertEqual(other_owner['reason_code'], 'pending_command')
            self.assertIsNone(other_owner['qr_data_url'])
            self.assertNotIn('activation_generation', other_owner)
            self.actor = USER_A
            process.finish_pairing(ACTIVE_PHONE)
            self.wait_for(lambda: self.request()['reason_code'] == 'native_activation_pending')
            ready = row(client.get(path + query, headers=headers))
            self.assertEqual(ready['reason_code'], 'native_activation_pending')
            self.assertTrue(ready['active_session'])
            self.assertIsNone(ready['qr_data_url'])
            self.assertFalse(ready['can_disconnect'])
            self.assertEqual(ready['activation_generation'], generation)
            self.assert_original()
            self.host.active = None
            self.host.timer_running = False
            ready = row(client.get(path + query, headers=headers))
            self.assertEqual((ready['state'], ready['reason_code']), ('connecting', 'native_activation_pending'))
            self.assertFalse(ready['active_session'])
            self.assertNotIn('connected_number', ready)
            self.assertIsNone(ready['qr_data_url'])
            self.assertFalse(ready['can_connect'])
            self.assertFalse(ready['can_disconnect'])

            self.host.activation_status = dict(phase='activating', generation=generation,
                                              attempt_token=generation.replace('-', ''))
            transport.request.side_effect = BrokerError('broker_unavailable')
            self.host.active = ACTIVE_PHONE
            switching = row(client.get(path + query, headers=headers))
            self.assertEqual((switching['state'], switching['reason_code'], switching['activation_generation']),
                             ('connecting', 'native_activation_in_progress', generation))
            self.assertTrue(switching['active_session'], 'observing the old session is not activation proof')
            self.assertFalse(switching['can_connect'])

            self.host.active = None
            switching = row(client.get(path + query, headers=headers))
            self.assertEqual(switching['reason_code'], 'native_activation_in_progress')
            self.assertFalse(switching['active_session'])

            self.host.activation_status['phase'] = 'connected'
            unconfirmed = row(client.get(path + query, headers=headers))
            self.assertEqual((unconfirmed['state'], unconfirmed['reason_code']),
                             ('error', 'native_activation_unconfirmed'))

            self.host.active = ACTIVE_PHONE
            done = row(client.get(path + query, headers=headers))
            self.assertEqual((done['state'], done['reason_code'], done['activation_generation']),
                             ('connected', 'native_activation_confirmed', generation))

            self.host.activation_status['phase'] = 'failed'
            failed = row(client.get(path + query, headers=headers))
            self.assertEqual((failed['state'], failed['reason_code'], failed['activation_generation']),
                             ('error', 'native_activation_failed', generation))
            self.assertTrue(failed['active_session'])


if __name__ == '__main__':
    unittest.main()
