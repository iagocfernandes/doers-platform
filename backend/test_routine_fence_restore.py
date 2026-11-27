"""Synthetic pre-cutover restore tests; no scheduler or transport starts."""
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from backend.routine_delivery_fence import FenceError, FenceStore, Scope

SCOPE = Scope('00000000-0000-4000-8000-000000000001',
              '00000000-0000-4000-8000-000000000002', 'default',
              '00000000-0000-4000-8000-000000000003')
ATTEST = '00000000-0000-4000-8000-000000000004'
OTHER = '00000000-0000-4000-8000-000000000005'

class RestoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'fence.sqlite'
        self.store = FenceStore(self.path)
        self.addCleanup(self.store.close)
        self.store.register(SCOPE)

    def error(self, code, method, *args):
        with self.assertRaises(FenceError) as caught:
            method(*args)
        self.assertEqual(caught.exception.code, code)

    def test_restore_requires_reconciled_drain_and_survives_restart(self):
        row = self.store.admit(SCOPE, 'legacy', 'a' * 64, '2030-01-01T00:00:00Z', 'b' * 64)
        self.store.begin_drain(SCOPE)
        self.error('drain_pending', self.store.restore_legacy, SCOPE, ATTEST)
        self.store.reconcile(SCOPE, row['occurrence_id'], 'waived', OTHER)
        self.assertEqual(self.store.restore_legacy(SCOPE, ATTEST), {'authority': 'legacy'})
        reopened = FenceStore(self.path)
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.restore_legacy(SCOPE, ATTEST), {'authority': 'legacy'})
        self.assertEqual(reopened.receipt(SCOPE, row['occurrence_id'])['status'], 'waived')
        reopened.begin_drain(SCOPE)
        self.error('attestation_reused', reopened.restore_legacy, SCOPE, ATTEST)
        self.assertEqual(reopened.restore_legacy(SCOPE, OTHER), {'authority': 'legacy'})

    def test_cutover_cannot_be_undone_by_legacy_restore(self):
        self.store.begin_drain(SCOPE)
        self.store.authorize_cutover(SCOPE, ATTEST)
        self.error('authority_conflict', self.store.restore_legacy, SCOPE, OTHER)

    def test_restore_and_cutover_serialize_across_connections(self):
        self.store.begin_drain(SCOPE)
        second = FenceStore(self.path)
        self.addCleanup(second.close)
        barrier = threading.Barrier(2)
        def attempt(fn, attestation):
            barrier.wait()
            try:
                return fn(SCOPE, attestation)['authority']
            except FenceError as exc:
                return exc.code
        with ThreadPoolExecutor(max_workers=2) as pool:
            one = pool.submit(attempt, self.store.restore_legacy, ATTEST)
            two = pool.submit(attempt, second.authorize_cutover, OTHER)
            results = [one.result(), two.result()]
        self.assertIn('authority_conflict', results)
        winner = next(value for value in results if value != 'authority_conflict')
        self.assertIn(winner, ('legacy', 'hermes'))
        self.assertEqual(self.store.drain_status(SCOPE)['state'], winner)

if __name__ == '__main__':
    unittest.main()
