"""Offline contract tests for the routine delivery handoff fence.

The suite uses only synthetic HMAC digests and temporary SQLite files.  It
does not start either scheduler, call a transport, or claim that this ledger
is a distributed lock between the legacy scheduler and Hermes.  The caller is
responsible for supplying an already-authorized :class:`Scope`; an external
coordinator is also responsible for the truth of each attestation UUID.

``accepted`` means that an upstream sink returned a durable receipt.  It does
not mean that a person read the message, nor even that the final channel
delivered it.
"""
import hashlib
import hmac
import os
import stat
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path

from backend.routine_delivery_fence import FenceError, FenceStore, Scope


ORG = "00000000-0000-4000-8000-000000000001"
AGENT = "00000000-0000-4000-8000-000000000002"
OWNER = "00000000-0000-4000-8000-000000000003"
ATTESTATION = "00000000-0000-4000-8000-000000000004"
OTHER_ATTESTATION = "00000000-0000-4000-8000-000000000005"
WHEN = "2030-01-02T12:00:00Z"
CLAIM_SECRET = b"fixture-claim-secret-never-store-32+"
CLAIM_EPOCH = 1893456000.0
CLAIM_NEXT = 1893542400.0


def opaque(value):
    """Create a fixture HMAC without ever giving plaintext to FenceStore."""
    return hmac.new(b"fixture-key-never-store", value.encode(), hashlib.sha256).hexdigest()


class RoutineDeliveryFenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="doers-delivery-fence-")
        self.addCleanup(self.temp.cleanup)
        self.database = Path(self.temp.name) / "fence.sqlite"
        self.scope = Scope(ORG, AGENT, "default", OWNER)
        self.store = FenceStore(self.database)
        self.addCleanup(self.store.close)
        self.store.register(self.scope)
        self.source = opaque("legacy-reminder-fixture")
        self.payload = opaque("synthetic-payload-fixture")

    def assert_fence_error(self, code, operation, *args, **kwargs):
        with self.assertRaises(FenceError) as caught:
            operation(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)
        return caught.exception

    def open_store(self):
        store = FenceStore(self.database)
        self.addCleanup(store.close)
        return store

    def gate_first_transaction(self, store):
        """Pause the first transaction after its SQLite write lock is held."""
        original = store._transaction
        acquired, release = threading.Event(), threading.Event()
        first = True

        @contextmanager
        def gated():
            nonlocal first
            with original():
                if first:
                    first = False
                    acquired.set()
                    self.assertTrue(release.wait(timeout=5))
                yield

        store._transaction = gated
        return acquired, release

    def install_legacy_schema(self):
        self.store.db.execute('''
            CREATE TABLE IF NOT EXISTS wa_dm_routines (
                scope TEXT, person TEXT, chat TEXT, message TEXT,
                hour INTEGER, minute INTEGER, weekdays INTEGER, next_run REAL,
                PRIMARY KEY(scope,person,chat,message,hour,minute,weekdays))
        ''')

    def seed_legacy(self, scope=None, *, label="one", epoch=CLAIM_EPOCH):
        scope = scope or self.scope
        cursor = self.store.db.execute(
            'INSERT INTO wa_dm_routines VALUES (?,?,?,?,?,?,?,?)',
            (':'.join((scope.org_id, scope.agent_id, "default")),
             scope.owner_id, "synthetic-chat-" + label,
             "synthetic-message-" + label, 9, 0, 1, epoch))
        return cursor.lastrowid

    def admit(self, *, store=None, scope=None, origin="legacy", source=None,
              scheduled_at=WHEN, payload=None):
        return (store or self.store).admit(
            scope or self.scope, origin, source or self.source, scheduled_at,
            payload or self.payload)

    def begin(self, admitted, *, store=None, scope=None):
        return (store or self.store).begin_forward(
            scope or self.scope, admitted["occurrence_id"], admitted["token"])

    def test_scope_isolation_covers_org_agent_profile_and_owner(self):
        variants = [
            self.scope,
            Scope("00000000-0000-4000-8000-000000000011", AGENT, "default", OWNER),
            Scope(ORG, "00000000-0000-4000-8000-000000000012", "default", OWNER),
            Scope(ORG, AGENT, "specialist", OWNER),
            Scope(ORG, AGENT, "default", "00000000-0000-4000-8000-000000000013"),
        ]
        rows = []
        for scope in variants:
            self.store.register(scope)
            rows.append(self.admit(scope=scope))

        self.assertEqual(len({row["occurrence_id"] for row in rows}), len(variants))
        foreign = variants[-1]
        self.assert_fence_error(
            "not_found", self.store.begin_forward, foreign,
            rows[0]["occurrence_id"], rows[0]["token"])
        self.begin(rows[0])
        # An identical source and scheduled instant in another complete scope
        # is independent and remains admissible.
        self.assertEqual(rows[-1]["status"], "admitted")
        self.assertEqual(self.begin(rows[-1], scope=foreign), {"status": "forwarding"})

    def test_admission_and_settlement_replays_are_immutable(self):
        admitted = self.admit()
        self.assertEqual(admitted["status"], "admitted")
        self.assertEqual(self.admit(), admitted)
        self.assert_fence_error(
            "payload_conflict", self.admit,
            payload=opaque("changed-payload-for-same-occurrence"))

        self.assertEqual(self.begin(admitted), {"status": "forwarding"})
        replay = self.admit()
        self.assertEqual(replay, {
            "occurrence_id": admitted["occurrence_id"], "status": "forwarding"
        })
        receipt = opaque("upstream-receipt")
        self.assert_fence_error(
            "receipt_required", self.store.settle, self.scope,
            admitted["occurrence_id"], admitted["token"], "accepted")
        settled = self.store.settle(
            self.scope, admitted["occurrence_id"], admitted["token"],
            "accepted", receipt)
        self.assertEqual(settled, {"status": "accepted"})
        self.assertEqual(
            self.store.settle(self.scope, admitted["occurrence_id"],
                              admitted["token"], "accepted", receipt),
            settled)
        restarted = self.open_store()
        self.assertEqual(restarted.receipt(self.scope, admitted["occurrence_id"]), {
            "occurrence_id": admitted["occurrence_id"],
            "status": "accepted",
            "authority": "legacy",
            "receipt_digest": receipt,
        })
        other_owner = Scope(
            ORG, AGENT, "default", "00000000-0000-4000-8000-000000000013")
        restarted.register(other_owner)
        self.assert_fence_error(
            "not_found", restarted.receipt, other_owner,
            admitted["occurrence_id"])
        self.assert_fence_error(
            "result_conflict", self.store.settle, self.scope,
            admitted["occurrence_id"], admitted["token"], "accepted",
            opaque("different-receipt"))

    def test_two_store_instances_allow_only_one_begin_winner(self):
        admitted = self.admit()
        peer = self.open_store()
        barrier = threading.Barrier(2)

        def compete(store):
            barrier.wait(timeout=5)
            try:
                return store.begin_forward(
                    self.scope, admitted["occurrence_id"], admitted["token"])
            except FenceError as error:
                return {"error": error.code}

        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(compete, (self.store, peer)))
        self.assertCountEqual(
            results, [{"status": "forwarding"}, {"error": "already_forwarding"}])
        self.assertEqual(
            peer.settle(self.scope, admitted["occurrence_id"], admitted["token"],
                        "accepted", opaque("concurrent-receipt")),
            {"status": "accepted"})

    def test_begin_forward_and_drain_race_has_no_untracked_interleaving(self):
        def prepared(profile):
            scope = Scope(ORG, AGENT, profile, OWNER)
            self.store.register(scope)
            admitted = self.admit(
                scope=scope, source=opaque("race-" + profile))
            return scope, admitted

        # begin wins: drain waits for the write transaction and then sees the
        # durable forwarding occurrence as pending.
        scope, admitted = prepared("race_begin")
        begin_store, drain_store = self.open_store(), self.open_store()
        acquired, release = self.gate_first_transaction(begin_store)
        drain_started = threading.Event()

        def begin_first():
            return begin_store.begin_forward(
                scope, admitted["occurrence_id"], admitted["token"])

        def drain_after_begin():
            drain_started.set()
            return drain_store.begin_drain(scope)

        with ThreadPoolExecutor(max_workers=2) as executor:
            begin_future = executor.submit(begin_first)
            self.assertTrue(acquired.wait(timeout=5))
            drain_future = executor.submit(drain_after_begin)
            self.assertTrue(drain_started.wait(timeout=5))
            release.set()
            self.assertEqual(begin_future.result(timeout=5),
                             {"status": "forwarding"})
            drained = drain_future.result(timeout=5)
        self.assertEqual((drained["pending_forwarding"],
                          drained["pending_held"]), (1, 0))

        # drain wins: it changes admitted to held while owning the write
        # transaction; begin then fails closed after it acquires the lock.
        scope, admitted = prepared("race_drain")
        drain_store, begin_store = self.open_store(), self.open_store()
        acquired, release = self.gate_first_transaction(drain_store)
        begin_started = threading.Event()

        def drain_first():
            return drain_store.begin_drain(scope)

        def begin_after_drain():
            begin_started.set()
            try:
                return begin_store.begin_forward(
                    scope, admitted["occurrence_id"], admitted["token"])
            except FenceError as error:
                return {"error": error.code}

        with ThreadPoolExecutor(max_workers=2) as executor:
            drain_future = executor.submit(drain_first)
            self.assertTrue(acquired.wait(timeout=5))
            begin_future = executor.submit(begin_after_drain)
            self.assertTrue(begin_started.wait(timeout=5))
            release.set()
            drained = drain_future.result(timeout=5)
            begun = begin_future.result(timeout=5)
        self.assertEqual((drained["pending_forwarding"],
                          drained["pending_held"]), (0, 1))
        self.assertEqual(begun, {"error": "admission_fenced"})
        self.assertEqual(
            self.store.receipt(scope, admitted["occurrence_id"])["status"],
            "held")

    def test_one_owner_cannot_reuse_a_receipt_for_two_occurrences(self):
        first = self.admit(source=opaque("receipt-first"))
        second = self.admit(source=opaque("receipt-second"))
        self.begin(first)
        self.begin(second)
        receipt = opaque("one-upstream-receipt")
        self.store.settle(
            self.scope, first["occurrence_id"], first["token"],
            "accepted", receipt)
        self.assert_fence_error(
            "receipt_conflict", self.store.settle, self.scope,
            second["occurrence_id"], second["token"], "accepted", receipt)

        # The rejected UPDATE rolls back. The second occurrence stays pending
        # with no copied receipt and therefore still blocks cutover.
        self.assertEqual(self.store.receipt(
            self.scope, second["occurrence_id"]), {
                "occurrence_id": second["occurrence_id"],
                "status": "forwarding",
                "authority": "legacy",
            })
        drained = self.store.begin_drain(self.scope)
        self.assertEqual(drained["pending_forwarding"], 1)
        self.assert_fence_error(
            "drain_pending", self.store.authorize_cutover,
            self.scope, ATTESTATION)

    def test_legacy_claim_replay_scope_cas_and_opaque_source(self):
        self.install_legacy_schema()
        row_id = self.seed_legacy()
        audit_before = self.store.db.execute(
            'SELECT count(*) FROM routine_fence_audit').fetchone()[0]
        claimed = self.store.claim_legacy(
            self.scope, row_id, CLAIM_EPOCH, CLAIM_NEXT, CLAIM_SECRET,
            now_epoch=CLAIM_EPOCH)

        self.assertEqual(claimed["status"], "admitted")
        self.assertEqual(len(claimed["source_ref"]), 64)
        int(claimed["source_ref"], 16)
        self.assertNotIn("synthetic-chat", str(claimed))
        self.assertNotIn("synthetic-message", str(claimed))
        self.assertEqual(self.store.db.execute(
            'SELECT next_run FROM wa_dm_routines WHERE rowid=?',
            (row_id,)).fetchone()[0], CLAIM_NEXT)
        self.assertEqual(self.store.db.execute(
            'SELECT count(*) FROM routine_fence_audit').fetchone()[0],
            audit_before + 1)

        # Replay is resolved from the durable claim before CAS. It returns the
        # same token/source and never advances next_run a second time.
        self.assertEqual(self.store.claim_legacy(
            self.scope, row_id, CLAIM_EPOCH, CLAIM_NEXT, CLAIM_SECRET,
            now_epoch=CLAIM_EPOCH), claimed)
        self.assertEqual(self.store.claim_legacy(
            self.scope, row_id, CLAIM_EPOCH, CLAIM_NEXT, CLAIM_SECRET,
            now_epoch=CLAIM_EPOCH + 900), claimed)
        self.assertEqual(self.store.db.execute(
            'SELECT next_run FROM wa_dm_routines WHERE rowid=?',
            (row_id,)).fetchone()[0], CLAIM_NEXT)
        self.assert_fence_error(
            "claim_conflict", self.store.claim_legacy, self.scope, row_id,
            CLAIM_EPOCH, CLAIM_NEXT + 86400, CLAIM_SECRET,
            now_epoch=CLAIM_EPOCH)

        other_owner = Scope(
            ORG, AGENT, "default", "00000000-0000-4000-8000-000000000013")
        self.store.register(other_owner)
        self.assert_fence_error(
            "not_found", self.store.claim_legacy, other_owner, row_id,
            CLAIM_EPOCH, CLAIM_NEXT, CLAIM_SECRET, now_epoch=CLAIM_EPOCH)
        specialist = Scope(ORG, AGENT, "specialist", OWNER)
        self.store.register(specialist)
        self.assert_fence_error(
            "profile_unsupported", self.store.claim_legacy, specialist,
            row_id, CLAIM_EPOCH, CLAIM_NEXT, CLAIM_SECRET,
            now_epoch=CLAIM_EPOCH)
        self.assert_fence_error(
            "invalid_input", self.store.claim_legacy, self.scope, row_id,
            CLAIM_EPOCH, CLAIM_NEXT, b"short", now_epoch=CLAIM_EPOCH)

        stored = b"".join(
            path.read_bytes() for path in Path(self.temp.name).iterdir()
            if path.is_file())
        self.assertNotIn(CLAIM_SECRET, stored)

    def test_legacy_claim_time_window_and_stale_cas_never_advance(self):
        self.install_legacy_schema()
        future = self.seed_legacy(label="future")
        expired = self.seed_legacy(label="expired")
        stale = self.seed_legacy(label="stale")
        cases = (
            (future, CLAIM_EPOCH - 1, "not_due"),
            (expired, CLAIM_EPOCH + 900, "occurrence_expired"),
        )
        for row_id, now_epoch, code in cases:
            with self.subTest(code=code):
                self.assert_fence_error(
                    code, self.store.claim_legacy, self.scope, row_id,
                    CLAIM_EPOCH, CLAIM_NEXT, CLAIM_SECRET,
                    now_epoch=now_epoch)
                self.assertEqual(self.store.db.execute(
                    'SELECT next_run FROM wa_dm_routines WHERE rowid=?',
                    (row_id,)).fetchone()[0], CLAIM_EPOCH)

        self.assert_fence_error(
            "stale_occurrence", self.store.claim_legacy, self.scope, stale,
            CLAIM_EPOCH - 1, CLAIM_NEXT, CLAIM_SECRET,
            now_epoch=CLAIM_EPOCH)
        self.assertEqual(self.store.db.execute(
            'SELECT next_run FROM wa_dm_routines WHERE rowid=?',
            (stale,)).fetchone()[0], CLAIM_EPOCH)

    def test_legacy_claim_rolls_back_next_run_and_occurrence_if_audit_fails(self):
        self.install_legacy_schema()
        row_id = self.seed_legacy(label="audit-rollback")
        before_occurrences = self.store.db.execute(
            'SELECT count(*) FROM routine_fence_occurrences').fetchone()[0]
        before_claims = self.store.db.execute(
            'SELECT count(*) FROM routine_fence_legacy_claims').fetchone()[0]
        self.store.db.executescript('''
            CREATE TRIGGER fixture_fail_legacy_claim_audit
            BEFORE INSERT ON routine_fence_audit
            WHEN NEW.action='legacy_claimed'
            BEGIN SELECT RAISE(ABORT, 'fixture audit failure'); END;
        ''')

        self.assert_fence_error(
            "unavailable", self.store.claim_legacy, self.scope, row_id,
            CLAIM_EPOCH, CLAIM_NEXT, CLAIM_SECRET, now_epoch=CLAIM_EPOCH)
        self.assertEqual(self.store.db.execute(
            'SELECT next_run FROM wa_dm_routines WHERE rowid=?',
            (row_id,)).fetchone()[0], CLAIM_EPOCH)
        self.assertEqual(self.store.db.execute(
            'SELECT count(*) FROM routine_fence_occurrences').fetchone()[0],
            before_occurrences)
        self.assertEqual(self.store.db.execute(
            'SELECT count(*) FROM routine_fence_legacy_claims').fetchone()[0],
            before_claims)

        self.store.db.execute('DROP TRIGGER fixture_fail_legacy_claim_audit')
        claimed = self.store.claim_legacy(
            self.scope, row_id, CLAIM_EPOCH, CLAIM_NEXT, CLAIM_SECRET,
            now_epoch=CLAIM_EPOCH)
        self.assertEqual(claimed["status"], "admitted")

    def test_legacy_claim_and_drain_race_is_atomic_across_store_instances(self):
        self.install_legacy_schema()

        def prepared(agent_id, label):
            scope = Scope(ORG, agent_id, "default", OWNER)
            self.store.register(scope)
            return scope, self.seed_legacy(scope, label=label)

        # claim wins, commits its CAS/occurrence/audit, then drain holds it.
        scope, row_id = prepared(
            "00000000-0000-4000-8000-000000000021", "claim-wins")
        claim_store, drain_store = self.open_store(), self.open_store()
        acquired, release = self.gate_first_transaction(claim_store)
        drain_started = threading.Event()

        def claim_first():
            return claim_store.claim_legacy(
                scope, row_id, CLAIM_EPOCH, CLAIM_NEXT, CLAIM_SECRET,
                now_epoch=CLAIM_EPOCH)

        def drain_after_claim():
            drain_started.set()
            return drain_store.begin_drain(scope)

        with ThreadPoolExecutor(max_workers=2) as executor:
            claim_future = executor.submit(claim_first)
            self.assertTrue(acquired.wait(timeout=5))
            drain_future = executor.submit(drain_after_claim)
            self.assertTrue(drain_started.wait(timeout=5))
            release.set()
            claimed = claim_future.result(timeout=5)
            drained = drain_future.result(timeout=5)
        self.assertEqual(claimed["status"], "admitted")
        self.assertEqual(drained["pending_held"], 1)
        self.assertEqual(self.store.receipt(
            scope, claimed["occurrence_id"])["status"], "held")
        self.assertEqual(self.store.db.execute(
            'SELECT next_run FROM wa_dm_routines WHERE rowid=?',
            (row_id,)).fetchone()[0], CLAIM_NEXT)

        # drain wins, so the claim fails before CAS and next_run is untouched.
        scope, row_id = prepared(
            "00000000-0000-4000-8000-000000000022", "drain-wins")
        drain_store, claim_store = self.open_store(), self.open_store()
        acquired, release = self.gate_first_transaction(drain_store)
        claim_started = threading.Event()

        def drain_first():
            return drain_store.begin_drain(scope)

        def claim_after_drain():
            claim_started.set()
            try:
                return claim_store.claim_legacy(
                    scope, row_id, CLAIM_EPOCH, CLAIM_NEXT, CLAIM_SECRET,
                    now_epoch=CLAIM_EPOCH)
            except FenceError as error:
                return {"error": error.code}

        with ThreadPoolExecutor(max_workers=2) as executor:
            drain_future = executor.submit(drain_first)
            self.assertTrue(acquired.wait(timeout=5))
            claim_future = executor.submit(claim_after_drain)
            self.assertTrue(claim_started.wait(timeout=5))
            release.set()
            drained = drain_future.result(timeout=5)
            claim_result = claim_future.result(timeout=5)
        self.assertEqual(drained["pending_held"], 0)
        self.assertEqual(claim_result, {"error": "admission_fenced"})
        self.assertEqual(self.store.db.execute(
            'SELECT next_run FROM wa_dm_routines WHERE rowid=?',
            (row_id,)).fetchone()[0], CLAIM_EPOCH)

    def test_unknown_requires_explicit_reconciliation_and_never_auto_retries(self):
        admitted = self.admit()
        self.begin(admitted)
        self.assertEqual(
            self.store.settle(self.scope, admitted["occurrence_id"],
                              admitted["token"], "unknown"),
            {"status": "unknown"})
        self.assert_fence_error(
            "retry_forbidden", self.store.retry_not_sent,
            self.scope, admitted["occurrence_id"])
        self.assert_fence_error(
            "receipt_required", self.store.reconcile, self.scope,
            admitted["occurrence_id"], "accepted", ATTESTATION)

        receipt = opaque("receipt-found-by-human-reconciliation")
        reconciled = self.store.reconcile(
            self.scope, admitted["occurrence_id"], "accepted", ATTESTATION,
            receipt)
        self.assertEqual(reconciled, {"status": "accepted"})
        self.assertEqual(
            self.store.reconcile(self.scope, admitted["occurrence_id"],
                                 "accepted", ATTESTATION, receipt),
            reconciled)
        self.assert_fence_error(
            "result_conflict", self.store.reconcile, self.scope,
            admitted["occurrence_id"], "waived", OTHER_ATTESTATION)

        waived = self.admit(source=opaque("second-unknown"))
        self.begin(waived)
        self.store.settle(
            self.scope, waived["occurrence_id"], waived["token"], "unknown")
        self.assertEqual(
            self.store.reconcile(self.scope, waived["occurrence_id"],
                                 "waived", OTHER_ATTESTATION),
            {"status": "waived"})
        self.assert_fence_error(
            "retry_forbidden", self.store.retry_not_sent,
            self.scope, waived["occurrence_id"])

    def test_not_sent_retry_issues_a_new_token_and_is_safe(self):
        admitted = self.admit()
        self.begin(admitted)
        self.assertEqual(
            self.store.settle(self.scope, admitted["occurrence_id"],
                              admitted["token"], "not_sent"),
            {"status": "not_sent"})
        retried = self.store.retry_not_sent(self.scope, admitted["occurrence_id"])
        self.assertEqual(retried["status"], "admitted")
        self.assertNotEqual(retried["token"], admitted["token"])
        self.assertEqual(self.store.retry_not_sent(
            self.scope, admitted["occurrence_id"]), retried)
        self.assert_fence_error(
            "not_found", self.store.begin_forward, self.scope,
            admitted["occurrence_id"], admitted["token"])
        self.assertEqual(self.begin(retried), {"status": "forwarding"})
        self.assertEqual(
            self.store.settle(self.scope, admitted["occurrence_id"],
                              retried["token"], "accepted",
                              opaque("retry-receipt")),
            {"status": "accepted"})
        self.assert_fence_error(
            "retry_forbidden", self.store.retry_not_sent,
            self.scope, admitted["occurrence_id"])

    def test_drain_holds_admitted_and_blocks_cutover_until_every_case_is_final(self):
        other_owner = Scope(
            ORG, AGENT, "default", "00000000-0000-4000-8000-000000000013")
        self.store.register(other_owner)
        held = self.admit(scope=other_owner, source=opaque("held-at-drain"))
        unknown = self.admit(source=opaque("forwarding-at-drain"))
        not_sent = self.admit(source=opaque("not-sent-at-drain"))
        self.begin(unknown)
        self.begin(not_sent)
        self.store.settle(
            self.scope, not_sent["occurrence_id"], not_sent["token"],
            "not_sent")
        self.store.begin_drain(self.scope)

        status = self.store.drain_status(self.scope)
        self.assertEqual(
            {key: status[key] for key in (
                "pending_forwarding", "pending_unknown", "pending_held",
                "pending_not_sent")},
            {"pending_forwarding": 1, "pending_unknown": 0,
             "pending_held": 1, "pending_not_sent": 1})
        self.assert_fence_error(
            "admission_fenced", self.admit, source=opaque("new-after-fence"))
        self.assert_fence_error(
            "admission_fenced", self.admit, scope=other_owner,
            source=opaque("other-owner-after-fence"))
        self.assert_fence_error(
            "drain_pending", self.store.authorize_cutover,
            self.scope, ATTESTATION)

        self.store.settle(
            self.scope, unknown["occurrence_id"], unknown["token"], "unknown")
        status = self.store.drain_status(self.scope)
        self.assertEqual((status["pending_forwarding"], status["pending_unknown"]),
                         (0, 1))
        self.store.reconcile(
            self.scope, unknown["occurrence_id"], "waived", ATTESTATION)
        self.assert_fence_error(
            "not_found", self.store.reconcile, self.scope,
            held["occurrence_id"], "waived", ATTESTATION)
        self.store.reconcile(
            other_owner, held["occurrence_id"], "waived", ATTESTATION)
        self.store.reconcile(
            self.scope, not_sent["occurrence_id"], "waived", ATTESTATION)
        status = self.store.drain_status(self.scope)
        self.assertEqual(
            [status[key] for key in ("pending_forwarding", "pending_unknown",
                                     "pending_held", "pending_not_sent")],
            [0, 0, 0, 0])

        cutover = self.store.authorize_cutover(self.scope, ATTESTATION)
        self.assertEqual(cutover, {"authority": "hermes"})
        self.assertEqual(self.store.authorize_cutover(self.scope, ATTESTATION),
                         cutover)
        self.assert_fence_error(
            "admission_fenced", self.admit,
            source=opaque("legacy-after-cutover"))
        self.assert_fence_error(
            "admission_fenced", self.admit, scope=other_owner,
            source=opaque("other-owner-legacy-after-cutover"))
        hermes = self.admit(
            scope=other_owner, origin="hermes",
            source=opaque("hermes-after-cutover"))
        self.assertEqual(hermes["status"], "admitted")

    def test_verified_restart_can_mark_forwarding_unknown_without_a_token(self):
        admitted = self.admit()
        self.begin(admitted)
        restarted = self.open_store()
        other_owner = Scope(
            ORG, AGENT, "default", "00000000-0000-4000-8000-000000000013")
        restarted.register(other_owner)
        self.assert_fence_error(
            "not_found", restarted.mark_unknown, other_owner,
            admitted["occurrence_id"], ATTESTATION)
        marked = restarted.mark_unknown(
            self.scope, admitted["occurrence_id"], ATTESTATION)
        self.assertEqual(marked, {"status": "unknown"})
        self.assertEqual(restarted.mark_unknown(
            self.scope, admitted["occurrence_id"], ATTESTATION), marked)
        self.assert_fence_error(
            "result_conflict", restarted.mark_unknown, self.scope,
            admitted["occurrence_id"], OTHER_ATTESTATION)
        self.assert_fence_error(
            "retry_forbidden", restarted.retry_not_sent,
            self.scope, admitted["occurrence_id"])
        restarted.begin_drain(self.scope)
        self.assert_fence_error(
            "drain_pending", restarted.authorize_cutover,
            self.scope, ATTESTATION)
        restarted.reconcile(
            self.scope, admitted["occurrence_id"], "waived", ATTESTATION)
        self.assertEqual(restarted.authorize_cutover(self.scope, ATTESTATION),
                         {"authority": "hermes"})

    def test_restart_invalid_inputs_unavailable_database_and_no_plaintext(self):
        admitted = self.admit()
        restarted = self.open_store()
        self.assertEqual(self.admit(store=restarted), admitted)

        for field, value in (("origin", "other"),
                             ("source", "not-a-hmac"),
                             ("scheduled_at", "2030-01-02T12:00:00"),
                             ("payload", "A" * 64)):
            with self.subTest(field=field):
                options = {field: value}
                self.assert_fence_error("invalid_input", self.admit, **options)
        self.assert_fence_error(
            "invalid_input", Scope, "not-a-uuid", AGENT, "default", OWNER)
        self.assert_fence_error(
            "invalid_input", self.store.authorize_cutover,
            self.scope, "not-an-attestation-uuid")

        # The store sees only opaque HMACs.  Scan every SQLite sidecar too.
        private_values = (
            b"fixture-key-never-store", b"legacy-reminder-fixture",
            b"synthetic-payload-fixture")
        stored = b"".join(path.read_bytes() for path in Path(self.temp.name).iterdir()
                          if path.is_file())
        for value in private_values:
            self.assertNotIn(value, stored)

        unavailable = Path(self.temp.name) / "directory-not-a-database"
        unavailable.mkdir()
        error = self.assert_fence_error("unavailable", FenceStore, unavailable)
        self.assertNotIn("sqlite", str(error).lower())

    @unittest.skipUnless(hasattr(os, "symlink"), "symlinks unsupported")
    def test_database_rejects_symlink_and_unsafe_permissions(self):
        root = Path(self.temp.name) / "unsafe-paths"
        root.mkdir()
        target = root / "target.sqlite"
        target.write_bytes(b"fixture-target-must-not-be-opened")
        target.chmod(0o600)
        link = root / "linked.sqlite"
        link.symlink_to(target)
        error = self.assert_fence_error("unavailable", FenceStore, link)
        self.assertNotIn(str(target), str(error))
        self.assertEqual(target.read_bytes(), b"fixture-target-must-not-be-opened")

        permissive = root / "permissive.sqlite"
        permissive.write_bytes(b"")
        permissive.chmod(0o640)
        error = self.assert_fence_error("unavailable", FenceStore, permissive)
        self.assertNotIn(str(permissive), str(error))
        self.assertEqual(stat.S_IMODE(permissive.stat().st_mode), 0o640)

        safe = root / "safe.sqlite"
        safe_store = FenceStore(safe)
        self.addCleanup(safe_store.close)
        self.assertEqual(stat.S_IMODE(safe.stat().st_mode), 0o600)


if __name__ == "__main__":
    unittest.main()
