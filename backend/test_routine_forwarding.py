"""Exercise real fence and forwarding glue with synthetic, in-process adapters."""
import hashlib
import hmac
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

from backend.routine_delivery_fence import FenceError, FenceStore, Scope, legacy_payload
from backend.routine_forwarding import GuardedRoutineForwarder, TransportResult


class GuardedForwarderTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='doers-forwarder-test-')
        self.addCleanup(self.temp.cleanup)
        self.store = FenceStore(Path(self.temp.name) / 'fence.sqlite')
        self.addCleanup(self.store.close)
        self.scope = Scope(str(uuid4()), str(uuid4()), 'default', str(uuid4()))
        self.store.register(self.scope)
        self.secret = b'only-test-secret-not-production!!'
        self.ref = hmac.new(self.secret, b'only-synthetic-source', hashlib.sha256).hexdigest()
        self.when = '2030-01-02T09:00:00-03:00'
        self.payload = b'only-synthetic-message'

    def make(self, adapter):
        return GuardedRoutineForwarder(self.store, adapter, self.secret)

    def prepare_legacy_claim(self):
        self.store.db.execute('CREATE TABLE wa_dm_routines (scope TEXT,person TEXT,chat TEXT,message TEXT,hour INTEGER,minute INTEGER,weekdays INTEGER,next_run REAL,PRIMARY KEY(scope,person,chat,message,hour,minute,weekdays))')
        from datetime import datetime
        epoch = datetime.fromisoformat(self.when).timestamp()
        self.store.legacy_create(self.scope, 'chat-fixture', 'Mensagem sintética', 9, 0, True, epoch)
        claimed = self.store.claim_legacy(self.scope, 1, epoch, epoch + 86400, self.secret, now_epoch=epoch)
        self.ref = claimed['source_ref']
        self.payload = legacy_payload('chat-fixture', 'Mensagem sintética')
        return claimed

    def test_receipt_is_persisted_without_plaintext_and_replay_does_not_send(self):
        self.prepare_legacy_claim()
        calls = []
        def fake(payload, occurrence_id):
            calls.append((payload, occurrence_id))
            return TransportResult('accepted', 'synthetic-provider-id')
        worker = self.make(fake)
        first = worker.forward(self.scope, 'legacy', self.ref, self.when, self.payload)
        self.assertEqual(first['status'], 'accepted')
        self.assertTrue(first['forwarded'])
        replay = worker.forward(self.scope, 'legacy', self.ref, '2030-01-02T12:00:00Z', self.payload)
        self.assertEqual(replay['occurrence_id'], first['occurrence_id'])
        self.assertEqual(replay['status'], 'accepted')
        self.assertFalse(replay['forwarded'])
        self.assertEqual(len(calls), 1)
        receipt = self.store.receipt(self.scope, first['occurrence_id'])
        self.assertEqual(receipt['status'], 'accepted')
        self.assertRegex(receipt['receipt_digest'], r'^[0-9a-f]{64}$')
        self.assertNotEqual(receipt['receipt_digest'], 'synthetic-provider-id')
        with self.assertRaises(FenceError) as error:
            worker.forward(self.scope, 'legacy', self.ref, self.when, b'changed-message')
        self.assertEqual(error.exception.code, 'payload_conflict')
        stored = b''.join(path.read_bytes() for path in Path(self.temp.name).iterdir() if path.is_file())
        # The original legacy table intentionally contains the reminder. The
        # new ledger and audit tables must not copy its plaintext.
        for private in (b'synthetic-provider-id', self.secret, b'only-synthetic-source'):
            self.assertNotIn(private, stored)
        ledger = repr([tuple(row) for row in self.store.db.execute('SELECT * FROM routine_fence_occurrences')])
        self.assertNotIn('Mensagem sintética', ledger)

    def test_timeout_or_missing_receipt_remains_unknown_without_resend(self):
        self.prepare_legacy_claim()
        calls = []
        def timeout(payload, occurrence_id):
            calls.append(occurrence_id)
            raise TimeoutError('private upstream detail')
        worker = self.make(timeout)
        first = worker.forward(self.scope, 'legacy', self.ref, self.when, self.payload)
        self.assertEqual(first['status'], 'unknown')
        self.assertFalse(worker.forward(self.scope, 'legacy', self.ref, self.when, self.payload)['forwarded'])
        self.assertEqual(len(calls), 1)
        self.store.begin_drain(self.scope)
        with self.assertRaises(FenceError) as blocked:
            self.store.authorize_cutover(self.scope, str(uuid4()))
        self.assertEqual(blocked.exception.code, 'drain_pending')
        receipt_digest = hmac.new(self.secret, b'independent-evidence', hashlib.sha256).hexdigest()
        self.store.reconcile(self.scope, first['occurrence_id'], 'accepted', str(uuid4()), receipt_digest)
        self.assertEqual(self.store.authorize_cutover(self.scope, str(uuid4()))['authority'], 'hermes')

        other = Scope(self.scope.org_id, self.scope.agent_id, 'specialist', self.scope.owner_id)
        self.store.register(other, authority='hermes')
        unverified = self.make(lambda *_: TransportResult('accepted'))
        result = unverified.forward(other, 'hermes', self.ref, self.when, self.payload)
        self.assertEqual(result['status'], 'unknown')
        self.assertFalse(unverified.forward(other, 'hermes', self.ref, self.when, self.payload)['forwarded'])

    def test_receipt_storage_failure_never_replays_an_inflight_send(self):
        claimed = self.prepare_legacy_claim()
        calls = []
        worker = self.make(lambda *_: calls.append(1) or TransportResult('accepted', 'upstream-fixture'))
        with patch.object(self.store, 'settle', side_effect=FenceError('unavailable')):
            with self.assertRaises(FenceError) as error:
                worker.forward(self.scope, 'legacy', self.ref, self.when, self.payload)
            self.assertEqual(error.exception.code, 'unavailable')
        restarted = FenceStore(Path(self.temp.name) / 'fence.sqlite')
        self.addCleanup(restarted.close)
        retry = GuardedRoutineForwarder(restarted, lambda *_: calls.append(2), self.secret)
        self.assertEqual(retry.forward(self.scope, 'legacy', self.ref, self.when, self.payload)['status'], 'forwarding')
        self.assertEqual(calls, [1])
        restarted.mark_unknown(self.scope, claimed['occurrence_id'], str(uuid4()))
        self.assertEqual(restarted.receipt(self.scope, claimed['occurrence_id'])['status'], 'unknown')

    def test_proven_not_sent_requires_explicit_retry(self):
        self.prepare_legacy_claim()
        calls = []
        def fake(*_):
            calls.append(1)
            return TransportResult('not_sent') if len(calls) == 1 else TransportResult('accepted', 'receipt-2')
        worker = self.make(fake)
        first = worker.forward(self.scope, 'legacy', self.ref, self.when, self.payload)
        self.assertEqual(first['status'], 'not_sent')
        self.assertFalse(worker.forward(self.scope, 'legacy', self.ref, self.when, self.payload)['forwarded'])
        self.store.retry_not_sent(self.scope, first['occurrence_id'])
        self.assertEqual(worker.forward(self.scope, 'legacy', self.ref, self.when, self.payload)['status'], 'accepted')
        self.assertEqual(len(calls), 2)

    def test_drain_waits_for_forwarder_in_flight(self):
        self.prepare_legacy_claim()
        started, release = threading.Event(), threading.Event()
        def fake(*_):
            started.set()
            self.assertTrue(release.wait(timeout=5))
            return TransportResult('accepted', 'inflight-receipt')
        worker = self.make(fake)
        with ThreadPoolExecutor(max_workers=1) as pool:
            future = pool.submit(worker.forward, self.scope, 'legacy', self.ref, self.when, self.payload)
            self.assertTrue(started.wait(timeout=5))
            self.assertEqual(self.store.begin_drain(self.scope)['pending_forwarding'], 1)
            with self.assertRaises(FenceError) as blocked:
                self.store.authorize_cutover(self.scope, str(uuid4()))
            self.assertEqual(blocked.exception.code, 'drain_pending')
            release.set()
            self.assertEqual(future.result(timeout=5)['status'], 'accepted')
        self.assertEqual(self.store.drain_status(self.scope)['pending_forwarding'], 0)
        self.assertEqual(self.store.authorize_cutover(self.scope, str(uuid4()))['authority'], 'hermes')

    def test_unclaimed_legacy_occurrence_never_reaches_adapter(self):
        calls = []
        worker = self.make(lambda *args: calls.append(args))
        with self.assertRaises(FenceError) as error:
            worker.forward(self.scope, 'legacy', self.ref, self.when, self.payload)
        self.assertEqual(error.exception.code, 'legacy_claim_required')
        self.assertEqual(calls, [])
        self.assertEqual(self.store.drain_status(self.scope)['pending_held'], 0)

    def test_accepted_occurrence_is_not_forwarded_again_after_cutover(self):
        self.prepare_legacy_claim()
        calls = []
        worker = self.make(lambda *_: calls.append(1) or TransportResult('accepted', 'same-occurrence-receipt'))
        old = worker.forward(self.scope, 'legacy', self.ref, self.when, self.payload)
        self.assertEqual(old['status'], 'accepted')
        self.store.begin_drain(self.scope)
        self.store.authorize_cutover(self.scope, str(uuid4()))
        new = worker.forward(self.scope, 'hermes', self.ref, '2030-01-02T12:00:00Z', self.payload)
        self.assertEqual(new['occurrence_id'], old['occurrence_id'])
        self.assertEqual(new['status'], 'accepted')
        self.assertFalse(new['forwarded'])
        self.assertEqual(calls, [1])

    def test_atomic_legacy_claim_then_fake_forward_and_replay(self):
        self.store.db.execute('CREATE TABLE wa_dm_routines (scope TEXT,person TEXT,chat TEXT,message TEXT,hour INTEGER,minute INTEGER,weekdays INTEGER,next_run REAL,PRIMARY KEY(scope,person,chat,message,hour,minute,weekdays))')
        scope = ':'.join((self.scope.org_id, self.scope.agent_id, self.scope.profile_id))
        self.store.db.execute('INSERT INTO wa_dm_routines VALUES (?,?,?,?,?,?,?,?)',
                              (scope, self.scope.owner_id, 'chat-fixture', 'private-fixture-text', 9, 0, 1, 1893585600.0))
        calls = []
        def adapter(payload, occurrence_id):
            calls.append((payload, occurrence_id))
            return TransportResult('accepted', 'fixture-upstream-receipt')
        claimed = self.store.claim_legacy(self.scope, 1, 1893585600.0, 1893672000.0, self.secret, now_epoch=1893585600.0)
        self.assertEqual(self.store.db.execute('SELECT next_run FROM wa_dm_routines').fetchone()[0], 1893672000.0)
        payload = legacy_payload('chat-fixture', 'private-fixture-text')
        from datetime import datetime, timezone
        scheduled = datetime.fromtimestamp(1893585600.0, timezone.utc).isoformat()
        result = self.make(adapter).forward(self.scope, 'legacy', claimed['source_ref'], scheduled, payload)
        self.assertEqual((result['occurrence_id'], result['status']), (claimed['occurrence_id'], 'accepted'))
        replay = self.store.claim_legacy(self.scope, 1, 1893585600.0, 1893672000.0, self.secret, now_epoch=1893586500.0)
        self.assertEqual(replay['status'], 'accepted')
        with self.assertRaises(FenceError) as changed_key:
            self.store.claim_legacy(self.scope, 1, 1893585600.0, 1893672000.0, b'different-fixture-secret-value!!!!', now_epoch=1893586500.0)
        self.assertEqual(changed_key.exception.code, 'key_conflict')
        self.assertFalse(self.make(adapter).forward(self.scope, 'legacy', claimed['source_ref'], scheduled, payload)['forwarded'])
        self.assertEqual(len(calls), 1)
        ledger_rows = [tuple(row) for row in self.store.db.execute('SELECT * FROM routine_fence_occurrences')]
        audit_rows = [tuple(row) for row in self.store.db.execute('SELECT * FROM routine_fence_audit')]
        self.assertNotIn('private-fixture-text', repr((ledger_rows, audit_rows)))
        self.assertNotIn('chat-fixture', repr((ledger_rows, audit_rows)))

    def test_legacy_create_cancel_are_owner_scoped_and_fenced(self):
        self.store.db.execute('CREATE TABLE wa_dm_routines (scope TEXT,person TEXT,chat TEXT,message TEXT,hour INTEGER,minute INTEGER,weekdays INTEGER,next_run REAL,PRIMARY KEY(scope,person,chat,message,hour,minute,weekdays))')
        other = Scope(self.scope.org_id, self.scope.agent_id, 'default', str(uuid4()))
        self.store.register(other)
        args = ('chat-fixture', 'Mensagem sintética', 9, 0, True, 1893585600.0)
        self.assertTrue(self.store.legacy_create(self.scope, *args)['created'])
        self.assertFalse(self.store.legacy_create(self.scope, *args)['created'])
        self.assertTrue(self.store.legacy_create(other, *args)['created'])
        self.assertEqual(self.store.legacy_cancel(self.scope, 'chat-fixture')['cancelled'], 1)
        rows = self.store.db.execute('SELECT person FROM wa_dm_routines').fetchall()
        self.assertEqual([row[0] for row in rows], [other.owner_id])
        self.store.begin_drain(self.scope)
        for operation, parameters in ((self.store.legacy_create, (other, *args)),
                                      (self.store.legacy_cancel, (other, 'chat-fixture'))):
            with self.assertRaises(FenceError) as blocked:
                operation(*parameters)
            self.assertEqual(blocked.exception.code, 'admission_fenced')
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM wa_dm_routines').fetchone()[0], 1)

    def test_cancel_is_blocked_while_send_is_unresolved(self):
        self.store.db.execute('CREATE TABLE wa_dm_routines (scope TEXT,person TEXT,chat TEXT,message TEXT,hour INTEGER,minute INTEGER,weekdays INTEGER,next_run REAL,PRIMARY KEY(scope,person,chat,message,hour,minute,weekdays))')
        self.store.legacy_create(self.scope, 'chat-fixture', 'Lembrete', 9, 0, True, 1893585600.0)
        claimed = self.store.claim_legacy(self.scope, 1, 1893585600.0, 1893672000.0, self.secret, now_epoch=1893585600.0)
        self.store.begin_forward(self.scope, claimed['occurrence_id'], claimed['token'])
        with self.assertRaises(FenceError) as blocked:
            self.store.legacy_cancel(self.scope, 'chat-fixture')
        self.assertEqual(blocked.exception.code, 'drain_pending')
        self.store.settle(self.scope, claimed['occurrence_id'], claimed['token'], 'accepted', self.ref)
        self.assertEqual(self.store.legacy_cancel(self.scope, 'chat-fixture')['cancelled'], 1)

    def test_incompatible_legacy_schema_is_never_mutated(self):
        self.store.db.execute('CREATE TABLE wa_dm_routines (scope TEXT,person TEXT,chat TEXT,message TEXT,hour INTEGER,minute INTEGER,weekdays INTEGER,next_run REAL)')
        with self.assertRaises(FenceError) as error:
            self.store.legacy_create(self.scope, 'chat-fixture', 'Lembrete', 9, 0, True, 1893585600.0)
        self.assertEqual(error.exception.code, 'legacy_schema')
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM wa_dm_routines').fetchone()[0], 0)

    def test_legacy_table_with_trigger_is_refused(self):
        self.store.db.execute('CREATE TABLE wa_dm_routines (scope TEXT,person TEXT,chat TEXT,message TEXT,hour INTEGER,minute INTEGER,weekdays INTEGER,next_run REAL,PRIMARY KEY(scope,person,chat,message,hour,minute,weekdays))')
        self.store.db.execute('CREATE TRIGGER side_effect AFTER INSERT ON wa_dm_routines BEGIN SELECT 1; END')
        with self.assertRaises(FenceError) as error:
            self.store.legacy_create(self.scope, 'chat-fixture', 'Lembrete', 9, 0, True, 1893585600.0)
        self.assertEqual(error.exception.code, 'legacy_schema')
        self.assertEqual(self.store.db.execute('SELECT count(*) FROM wa_dm_routines').fetchone()[0], 0)


if __name__ == '__main__':
    unittest.main()
