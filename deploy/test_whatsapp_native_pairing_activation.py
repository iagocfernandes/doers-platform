"""Offline fixtures only. No real session, unit, queue or phone is used."""
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from unittest.mock import Mock, patch

from deploy import whatsapp_native_pairing_activation as a
from deploy.test_whatsapp_native_pairing_cutover import credentials, fixture_exchange, fixture_move, NUMBER
from deploy.whatsapp_activation_workload import BINDING, Workload


def stamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).isoformat()


class Fixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.uid = os.geteuid()
        self.now = 1700000100
        self.home = self.root / 'home'
        self.home.mkdir(mode=0o700)
        self.services = {}
        self.actions = []
        self.service('start', a.GATEWAY)
        self.service('start', a.PAIRING)
        self.actions.clear()
        self.parent = self.home / 'whatsapp'
        self.parent.mkdir(mode=0o700)
        self.token = 'a' * 32
        self.session = self.parent / 'session'
        self.ready = self.parent / (a.PREFIX + self.token)
        credentials(self.session)
        credentials(self.ready)
        self.directory = self.root / 'state'
        self.directory.mkdir(mode=0o755)
        self.config = a.cutover.Config(*BINDING, self.session, self.home / 'gateway_state.json', 3000, 'a' * 16)
        self.probe = Mock()
        self.probe.health.side_effect = lambda: dict(queueLength=0, status='connected', authenticated=True,
                                                    scriptHash='a' * 16, session=str(self.session))
        self.probe.connected.side_effect = lambda number: a.running(self.units(a.GATEWAY)) and number == NUMBER
        self.log = self.parent / 'bridge.log'
        self.log.write_bytes(b'old log\n')
        self.cut = a.ConfirmedCutover(self.config, service_uid=self.uid, root_uid=self.uid, state_reader=self.units,
                                     service_action=self.service, free_port=lambda port: True,
                                     arm=self.root / 'no-arm', exchange=fixture_exchange, move=fixture_move,
                                     probe=self.probe, recovery_receipt=self.directory / 'recovery.json', clock=lambda: self.now)
        self.work = Mock()
        self.work.profiles.side_effect = sorted
        self.actor = a.Activation(self.cut, directory=self.directory, home=self.home, workload=self.work,
                                  service=self.service, authorize=self.authorize, sleep=lambda _: self.state(), clock=lambda: self.now)
        self.h = dict(schema=1, attempt_token=self.token, organization_id=BINDING[0], agent_id=BINDING[1],
                      profile_id='default', official_identity=self.identity(self.session),
                      ready_identity=self.identity(self.ready), owner_ticket='fixture-ticket', attempt_started_at=self.now - 30,
                      confirmed_at=self.now - 5, gateway_pid=178, bridge_pid=222,
                      bridge_log_offset=self.log.stat().st_size,
                      bridge_log_identity=[self.log.stat().st_dev, self.log.stat().st_ino],
                      bridge_queue_length=0, bridge_queue_observed_at=self.now - 20,
                      gateway_idle_observed_at=self.now - 20, served_profiles=['default','office'])
        self.handoff = self.parent / ('.doers-whatsapp-pairing-handoff-' + self.token + '.json')
        a.write_json(self.handoff, self.h, 0o600)
        self.state()

    def authorize(self, h):
        a.need(h['owner_ticket'] == 'fixture-ticket', 'invalid_owner_ticket')
        return {'actor_id': 'owner-fixture', 'idempotency_key': 'action-fixture'}

    def identity(self, path):
        return a.cutover.private_session_identity(path, self.uid)

    def state(self):
        data = dict(hermes_home=str(self.home), updated_at=stamp(self.now), pid=178,
                    restart_requested=False, active_agents=0, served_profiles=['default', 'office'],
                    gateway_state='draining' if self.actor.marker.exists() else 'running',
                    platforms={'whatsapp': {'state': 'connected'}})
        a.write_json(self.config.gateway_state, data, 0o600)

    def units(self, unit):
        return dict(self.services[unit])

    def service(self, action, unit):
        self.actions.append((action, unit))
        self.services[unit] = dict(LoadState='loaded', ActiveState='active' if action == 'start' else 'inactive',
                                   SubState='running' if action == 'start' else 'dead', MainPID=178 if action == 'start' else 0)

    def test_end_to_end_and_timer_replay(self):
        self.assertEqual(self.actor.reconcile(), 'connected')
        self.assertEqual(self.identity(self.session), self.h['ready_identity'])
        self.assertEqual(self.identity(self.parent / ('.doers-whatsapp-rollback-' + self.token)),
                         self.h['official_identity'])
        row = json.loads(self.actor.status.read_text())
        self.assertEqual(row, dict(schema=1, attempt_token=self.token, phase='connected', session_identity=self.h['ready_identity']))
        self.assertFalse(self.actor.marker.exists())
        self.assertFalse(self.actor.transaction.exists())
        before = self.actions.copy()
        self.assertEqual(self.actor.reconcile(), 'untouched')
        self.assertEqual(self.actions, before)

    def test_legacy_staging_no_receipt_and_foreign_receipt_cannot_stop_gateway(self):
        self.handoff.unlink()
        self.assertEqual(self.actor.reconcile(), 'untouched')
        for change in ({'owner_ticket': 'wrong'}, {'agent_id': BINDING[0]}, {'profile_id': 'other'}, {'ready_identity': [1, 1]}):
            a.write_json(self.handoff, {**self.h, **change}, 0o600)
            with self.assertRaises(a.cutover.CutoverError):
                self.actor.reconcile()
        self.assertEqual(self.actions, [])
        self.assertFalse(self.actor.transaction.exists())

    def test_refuses_busy_gateway_before_any_drain_or_service_stop(self):
        self.work.check.side_effect = a.cutover.CutoverError('cron_job_due')
        with self.assertRaisesRegex(a.cutover.CutoverError, 'cron_job_due'):
            self.actor.reconcile()
        self.assertEqual(self.actions, [])
        self.assertFalse(self.actor.marker.exists())

    def test_rechecks_work_after_drain_and_restores_admission(self):
        self.work.check.side_effect = [None, None, a.cutover.CutoverError('office_run_pending')]
        with self.assertRaisesRegex(a.cutover.CutoverError, 'office_run_pending'):
            self.actor.reconcile()
        self.assertNotIn(('stop', a.GATEWAY), self.actions)
        self.assertFalse(self.actor.marker.exists())

    def test_refusal_after_stop_restarts_gateway_and_next_tick_finishes(self):
        def workload(_, **_options):
            if not a.running(self.units(a.GATEWAY)):
                raise a.cutover.CutoverError('cron_execution_pending')
        self.work.check.side_effect = workload
        with self.assertRaisesRegex(a.cutover.CutoverError, 'cron_execution_pending'):
            self.actor.reconcile()
        self.assertTrue(a.running(self.units(a.GATEWAY)))
        self.assertEqual(self.identity(self.session), self.h['official_identity'])
        self.work.check.side_effect = None
        self.state()
        self.assertEqual(self.actor.reconcile(), 'connected')

    def test_real_owner_ticket_is_required_for_host_cutover(self):
        from backend import whatsapp_pairing_ticket as tickets
        from uuid import uuid4
        secret, actor, key = b't' * 32, str(uuid4()), str(uuid4())
        scope = (*BINDING, 'default')
        ticket = tickets.issue_ticket(secret, scope, actor, key, now=self.now - 30)
        token = tickets.inspect_start_ticket(ticket, scope, actor, key, started_at=self.now - 29)
        candidate = self.parent / (a.PREFIX + token)
        self.ready.rename(candidate)
        self.handoff.unlink()
        path = self.parent / ('.doers-whatsapp-pairing-handoff-' + token + '.json')
        a.write_json(path, {**self.h, 'attempt_token': token, 'owner_ticket': ticket}, 0o600)
        self.actor.authorize = a.verify_owner
        with patch.object(tickets, 'load_host_secret', return_value=b'x' * 32):
            with self.assertRaises(ValueError):
                self.actor.reconcile()
        self.assertFalse(self.actor.transaction.exists())
        self.assertEqual(self.actions, [])
        with patch.object(tickets, 'load_host_secret', return_value=secret):
            self.assertEqual(self.actor.reconcile(), 'connected')

    def test_fresh_owner_ticket_consumed_once_in_root_directory(self):
        self.assertEqual(self.actor.reconcile(), 'connected')
        spent = self.actor.spent(self.token)
        self.assertEqual(spent.stat().st_mode & 0o777, 0o600)
        # Even when the gateway user creates a new candidate and removes its local
        # cutover receipts, the independent root ledger has already consumed this nonce.
        for path in self.parent.glob('.doers-whatsapp-cutover-*.committed.json'):
            path.unlink()
        credentials(self.ready)
        a.write_json(self.handoff, {**self.h, 'ready_identity': self.identity(self.ready),
                                   'official_identity': self.identity(self.session)}, 0o600)
        self.actions.clear()
        self.assertEqual(self.actor.reconcile(), 'already_processed')
        self.assertEqual(self.actions, [])

    def test_signed_retry_with_new_nonce_cannot_repeat_consumed_operation(self):
        self.assertEqual(self.actor.reconcile(), 'connected')
        token = 'b' * 32
        candidate = self.parent / (a.PREFIX + token)
        credentials(candidate)
        a.write_json(self.parent / ('.doers-whatsapp-pairing-handoff-' + token + '.json'),
                     {**self.h, 'attempt_token': token, 'ready_identity': self.identity(candidate),
                      'official_identity': self.identity(self.session)}, 0o600)
        self.actions.clear()
        self.assertEqual(self.actor.reconcile(), 'already_processed')
        self.assertEqual(self.actions, [])

    def test_expiry_is_checked_on_admission_but_does_not_wedge_an_admitted_owner_request(self):
        self.now += 901
        with self.assertRaisesRegex(a.cutover.CutoverError, 'owner_request_admission_expired'):
            self.actor.reconcile()
        self.assertFalse(self.actor.transaction.exists())
        self.now -= 901
        self.work.check.side_effect = a.cutover.CutoverError('cron_job_claimed')
        with self.assertRaisesRegex(a.cutover.CutoverError, 'cron_job_claimed'):
            self.actor.reconcile()
        self.assertEqual(json.loads(self.actor.transaction.read_text())['stage'], 'admitted')
        self.work.check.side_effect = None
        self.now += 901
        self.state()
        self.assertEqual(self.actor.reconcile(), 'connected')

    def test_a_later_nonempty_queue_revokes_earlier_zero_proof(self):
        self.probe.health.side_effect = lambda: dict(queueLength=2, status='connected', authenticated=True,
                                                    scriptHash='a' * 16, session=str(self.session))
        with self.assertRaisesRegex(a.cutover.CutoverError, 'gateway_transport_not_idle'):
            self.actor.reconcile()
        self.probe.health.side_effect = lambda: None
        self.removal_event()
        with self.assertRaisesRegex(a.cutover.CutoverError, 'gateway_removal_unverified'):
            self.actor.reconcile()
        self.assertNotIn(('stop', a.GATEWAY), self.actions)

    def test_foreign_marker_is_preserved(self):
        a.write_json(self.actor.marker, dict(principal='external', action='drain'), 0o644)
        with self.assertRaisesRegex(a.cutover.CutoverError, 'foreign_drain_request'):
            self.actor.reconcile()
        self.assertEqual(json.loads(self.actor.marker.read_text())['principal'], 'external')
        self.assertNotIn(('stop', a.GATEWAY), self.actions)

    def test_reconciles_crash_after_stopping_gateway_before_cutover(self):
        self.actor.confirmed(self.ready)
        self.actor.profiles = ['default', 'office']
        self.actor.persist(self.h, 'stopping')
        self.actor.engage_drain(self.h)
        self.service('stop', a.GATEWAY)
        self.assertEqual(self.actor.reconcile(), 'connected')

    def test_reconciles_crash_after_commit_without_another_exchange_or_stop(self):
        self.test_end_to_end_and_timer_replay()
        self.actor.persist(self.h, 'applying')
        self.actions.clear()
        self.assertEqual(self.actor.reconcile(), 'connected')
        self.assertNotIn(('stop', a.GATEWAY), self.actions)

    def test_network_failure_restores_original_and_has_no_connected_receipt(self):
        self.probe.connected.side_effect = lambda n: n == NUMBER and self.identity(self.session) == self.h['official_identity']
        self.cut.monotonic = iter([0, 91, 92, 93]).__next__
        self.assertEqual(self.actor.reconcile(), 'failed')
        self.assertEqual(json.loads(self.actor.status.read_text())['phase'], 'failed')
        self.assertEqual(self.identity(self.session), self.h['official_identity'])

    def test_device_removed_requires_positive_correlated_evidence_not_free_port(self):
        self.probe.health.side_effect = lambda: None
        with self.assertRaisesRegex(ValueError, 'correlated_device_removed'):
            self.actor.reconcile()
        self.assertEqual(self.actions, [])
        self.removal_event()
        self.assertEqual(self.actor.reconcile(), 'connected')
        receipt = json.loads(self.cut.recovery_receipt.read_text())
        self.assertEqual(receipt['bridge_queue_observed_at'], self.now - 20)
        self.assertEqual(receipt['removed_at'], self.now - 10)

    def removal_event(self, *, pid=222, at=None):
        reason = dict(tag='conflict', attrs={'type': 'device_removed'})
        event = dict(pid=pid, time=(at or self.now-10)*1000, reasonNode=reason,
                     fullErrorNode=dict(tag='stream:error', attrs={'code': '401'}, content=[reason]))
        with self.log.open('a') as stream:
            stream.write(json.dumps(event) + '\n')

    def test_stop_that_leaves_failed_is_normalized_without_restarting_revoked_gateway(self):
        self.probe.health.side_effect = lambda: None
        self.removal_event()
        starts = []
        def service(action, unit):
            self.service(action, unit)
            if unit == a.GATEWAY and action == 'stop':
                self.services[unit] = dict(a.cutover.FAILED_GATEWAY)
            if unit == a.GATEWAY and action == 'start':
                starts.append(self.identity(self.session))
        self.actor.service = service
        self.assertEqual(self.actor.reconcile(), 'connected')
        self.assertIn(('reset-failed', a.GATEWAY), self.actions)
        self.assertEqual(starts, [self.h['ready_identity']])

    def test_401_before_first_tick_with_dead_original_never_restarts_revoked_session(self):
        self.probe.health.side_effect = lambda: None
        self.services[a.GATEWAY] = dict(a.cutover.FAILED_GATEWAY)
        self.removal_event()
        starts = []
        def service(action, unit):
            if unit == a.GATEWAY and action == 'start':
                starts.append(self.identity(self.session))
            self.service(action, unit)
        self.actor.service = self.cut.service_action = service
        self.assertEqual(self.actor.reconcile(), 'connected')
        self.assertEqual(starts, [self.h['ready_identity']])

    def test_no_recovery_for_rotated_log_wrong_pid_or_event_before_owner_attempt(self):
        self.probe.health.side_effect = lambda: None
        self.removal_event(pid=999)
        self.removal_event(at=self.now - 40)
        with self.assertRaisesRegex(ValueError, 'correlated_device_removed'):
            self.actor.reconcile()
        os.rename(self.log, self.parent / 'archive')
        self.removal_event()
        with self.assertRaisesRegex(a.cutover.CutoverError, 'bridge_log_rotated'):
            self.actor.reconcile()
        self.assertEqual(self.actions, [])


class WorkloadTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.office = self.home / 'office.sqlite'
        self.uid = os.geteuid()
        self.now = 1800000000
        self.guard = Workload(self.home, self.office, uid=self.uid, clock=lambda: self.now)
        self.sql(self.office, """CREATE TABLE office_runs(conversation TEXT,status TEXT);
                 CREATE TABLE office_conversations(id TEXT,organization TEXT,agent TEXT);
                 CREATE TABLE office_work_executions(organization TEXT,agent TEXT,state TEXT,execute_at REAL);""")
        self.cron = self.home / 'cron'
        self.cron.mkdir()
        a.write_json(self.cron / 'jobs.json', {'jobs': []}, 0o600)
        self.sql(self.cron / 'executions.db', 'CREATE TABLE executions(handoff_pending INT,status TEXT);')
        self.sql(self.cron / 'deliveries.db', 'CREATE TABLE deliveries(status TEXT);')
        self.secondary = self.home / 'profiles' / 'second'
        self.secondary.mkdir(parents=True)
        self.profiles = ['default', 'second']

    def sql(self, path, script):
        db = sqlite3.connect(path)
        try:
            db.executescript(script)
        finally:
            db.close()

    def test_quiet_profiles_optional_secondary_and_archived_claim(self):
        a.write_json(self.cron / 'jobs.json', {'jobs': [{'enabled': False, 'fire_claim': {'at': stamp(self.now-301)}}]}, 0o600)
        self.guard.check(self.profiles)
        self.assertRaises(a.cutover.CutoverError, self.guard.check, ['../other', 'default'])
        self.assertRaises(FileNotFoundError, self.guard.check, ['default', 'missing'])

    def test_live_wal_work_in_another_served_profile_blocks(self):
        cron = self.secondary / 'cron'
        cron.mkdir()
        db = sqlite3.connect(cron / 'deliveries.db')
        self.addCleanup(db.close)
        db.execute('PRAGMA journal_mode=WAL')
        db.executescript("CREATE TABLE deliveries(status TEXT); INSERT INTO deliveries VALUES ('delivering');")
        with self.assertRaisesRegex(a.cutover.CutoverError, 'cron_delivery_pending'):
            self.guard.check(self.profiles)

    def test_clean_wal_mode_database_without_sidecars_in_readonly_directory(self):
        path = self.cron / 'executions.db'
        db = sqlite3.connect(path)
        db.execute('PRAGMA journal_mode=WAL')
        db.close()
        self.assertFalse(Path(str(path) + '-wal').exists())
        self.cron.chmod(0o555)
        self.addCleanup(self.cron.chmod, 0o755)
        self.guard.check(self.profiles)
        if os.geteuid() != 0:
            self.assertFalse(Path(str(path) + '-shm').exists())

    def test_frequent_future_job_survives_final_stop_gate_and_live_inbox_blocks(self):
        a.write_json(self.cron / 'jobs.json', {'jobs': [{'enabled': True, 'next_run_at': stamp(self.now + 18)}]}, 0o600)
        self.guard.check(self.profiles, before_stop=True)
        (self.secondary / 'state').mkdir()
        self.sql(self.secondary / 'state/whatsapp-access.sqlite',
                 "CREATE TABLE wa_inbox(state TEXT); INSERT INTO wa_inbox VALUES ('running');")
        with self.assertRaisesRegex(a.cutover.CutoverError, 'whatsapp_inbox_pending'):
            self.guard.check(self.profiles, before_stop=True)

    def test_jobs_handoffs_claims_and_due_soon(self):
        cases = [
            ({'enabled': True, 'next_run_at': stamp(self.now + 2)}, 'cron_job_due'),
            ({'enabled': False, 'fire_claim': {'at': stamp(self.now - 1)}}, 'cron_job_claimed'),
            ({'enabled': True, 'next_run_at': None}, 'cron_job_due')]
        for job, code in cases:
            a.write_json(self.cron / 'jobs.json', {'jobs': [job]}, 0o600)
            with self.assertRaisesRegex(a.cutover.CutoverError, code):
                self.guard.check(self.profiles, before_stop=True)
        a.write_json(self.cron / 'jobs.json', {'jobs': []}, 0o600)
        self.sql(self.cron / 'executions.db', "INSERT INTO executions VALUES (1,'completed')")
        with self.assertRaisesRegex(a.cutover.CutoverError, 'cron_execution_pending'):
            self.guard.check(self.profiles)

    def test_office_scope_scheduled_work_and_active_runs(self):
        with sqlite3.connect(self.office) as db:
            db.execute('INSERT INTO office_work_executions VALUES (?,?,?,?)', (*BINDING, 'pending', self.now + 600))
            db.execute('INSERT INTO office_work_executions VALUES (?,?,?,?)', ('other', 'other', 'running', self.now))
        self.guard.check(self.profiles)
        with sqlite3.connect(self.office) as db:
            db.execute('INSERT INTO office_conversations VALUES (?,?,?)', ('c', *BINDING))
            db.execute("INSERT INTO office_runs VALUES ('c','running')")
        with self.assertRaisesRegex(a.cutover.CutoverError, 'office_run_pending'):
            self.guard.check(self.profiles)


if __name__ == '__main__':
    unittest.main()
