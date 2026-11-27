"""Synthetic cutover model. Never imports a gateway or sends a real message.

The legacy fence/inflight registry and sink idempotency below are REQUIRED
assumptions, not features of the existing WhatsApp broker or transport.
The stores are separate to exercise the create-before-mapping crash window.
"""
import hashlib
import hmac
import json
import sqlite3
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4


def digest(key, source):
    canonical = json.dumps(source, ensure_ascii=False, separators=(',', ':')).encode()
    return hmac.new(key, canonical, hashlib.sha256).hexdigest()


def canonical_occurrence(value):
    instant = datetime.fromisoformat(value)
    if instant.tzinfo is None or instant.utcoffset() is None:
        raise ValueError('occurrence must have a timezone')
    return instant.astimezone(timezone.utc).isoformat()


class FixtureCutover:
    """Only a model; it has no API to the real legacy scheduler or Hermes."""
    def __init__(self, root):
        self.cutover_at = '2030-01-02T11:00:00+00:00'
        self.control = sqlite3.connect(root / 'control.sqlite')
        self.legacy = sqlite3.connect(root / 'legacy.sqlite')
        self.hermes = sqlite3.connect(root / 'hermes.sqlite')
        self.sink = sqlite3.connect(root / 'sink.sqlite')
        self.control.executescript('''
            CREATE TABLE authority (profile TEXT PRIMARY KEY, state TEXT NOT NULL);
            CREATE TABLE mapping (profile TEXT, fingerprint TEXT, job_id TEXT, PRIMARY KEY(profile, fingerprint));
        ''')
        self.legacy.executescript('''
            CREATE TABLE routine (profile TEXT, fingerprint TEXT, next_at TEXT, payload TEXT, PRIMARY KEY(profile, fingerprint));
            CREATE TABLE inflight (profile TEXT, fingerprint TEXT, occurrence TEXT, state TEXT,
                                   PRIMARY KEY(profile, fingerprint, occurrence));
        ''')
        self.hermes.executescript('''
            CREATE TABLE job (id TEXT PRIMARY KEY, profile TEXT, marker TEXT, enabled INTEGER,
                              next_at TEXT, payload TEXT);
            CREATE TABLE migration_resume (job_id TEXT PRIMARY KEY, calls INTEGER NOT NULL);
            CREATE TABLE booked (profile TEXT, marker TEXT, occurrence TEXT,
                                 PRIMARY KEY(profile, marker, occurrence));
        ''')
        self.sink.execute('CREATE TABLE delivery (profile TEXT, marker TEXT, occurrence TEXT, payload_digest TEXT NOT NULL, PRIMARY KEY(profile, marker, occurrence))')
        for db in (self.control, self.legacy, self.hermes, self.sink):
            db.commit()

    @classmethod
    def open_existing(cls, root):
        instance = cls.__new__(cls)
        instance.cutover_at = '2030-01-02T11:00:00+00:00'
        for name in ('control', 'legacy', 'hermes', 'sink'):
            setattr(instance, name, sqlite3.connect(root / (name + '.sqlite'), timeout=5))
        return instance

    def close(self):
        for db in (self.control, self.legacy, self.hermes, self.sink):
            db.close()

    def seed(self, profile, source, when, payload):
        marker = digest(b'fixture-only-key', [profile, *source])
        self.control.execute('INSERT OR IGNORE INTO authority VALUES (?,?)', (profile, 'legacy'))
        self.control.commit()
        self.legacy.execute('INSERT INTO routine VALUES (?,?,?,?)', (profile, marker, canonical_occurrence(when), payload))
        self.legacy.commit()
        return marker

    def legacy_claim(self, profile, marker, occurrence, following_at):
        # Model of a NEW admission fence and durable inflight record. The real
        # legacy implementation does not yet have either of these guarantees.
        occurrence = canonical_occurrence(occurrence)
        following_at = canonical_occurrence(following_at)
        if following_at <= occurrence:
            raise ValueError('next occurrence must advance')
        self.control.execute('BEGIN IMMEDIATE')
        try:
            if self.control.execute('SELECT state FROM authority WHERE profile=?', (profile,)).fetchone()[0] != 'legacy':
                self.control.rollback()
                return False
            advanced = self.legacy.execute('UPDATE routine SET next_at=? WHERE profile=? AND fingerprint=? AND next_at=?',
                                           (following_at, profile, marker, occurrence)).rowcount
            if not advanced:
                self.legacy.rollback()
                self.control.rollback()
                return False
            inserted = self.legacy.execute('INSERT OR IGNORE INTO inflight VALUES (?,?,?,?)',
                                           (profile, marker, occurrence, 'inflight')).rowcount
            if not inserted:
                raise ValueError('duplicate inflight record')
            self.legacy.commit()
            self.control.commit()
            return bool(inserted)
        except Exception:
            self.legacy.rollback()
            self.control.rollback()
            raise

    def freeze(self, profile):
        self.control.execute("UPDATE authority SET state='frozen' WHERE profile=? AND state='legacy'", (profile,))
        self.control.commit()

    def resolve_legacy(self, profile, marker, occurrence, result):
        self.legacy.execute('UPDATE inflight SET state=? WHERE profile=? AND fingerprint=? AND occurrence=?',
                            (result, profile, marker, canonical_occurrence(occurrence)))
        self.legacy.commit()

    def stage(self, profile, marker, crash_after_create=False):
        # BEGIN IMMEDIATE stands for a durable, exclusive migration-coordinator
        # fence. It is not provided by the current production broker.
        self.control.execute('BEGIN IMMEDIATE')
        try:
            state = self.control.execute('SELECT state FROM authority WHERE profile=?', (profile,)).fetchone()[0]
            if state not in ('frozen', 'hermes_pending', 'hermes'):
                raise ValueError('legacy authority not fenced')
            unresolved = self.legacy.execute("SELECT count(*) FROM inflight WHERE profile=? AND state!='confirmed'", (profile,)).fetchone()[0]
            if unresolved:
                raise ValueError('legacy outcome unresolved')
            row = self.legacy.execute('SELECT next_at,payload FROM routine WHERE profile=? AND fingerprint=?', (profile, marker)).fetchone()
            if row is None:
                raise ValueError('unknown legacy record')
            next_run, cutover = datetime.fromisoformat(row[0]), datetime.fromisoformat(self.cutover_at)
            if next_run.tzinfo is None or cutover.tzinfo is None or next_run <= cutover:
                raise ValueError('boundary occurrence requires review')
            mapped = self.control.execute('SELECT job_id FROM mapping WHERE profile=? AND fingerprint=?', (profile, marker)).fetchone()
            candidates = self.hermes.execute('SELECT id,enabled,next_at,payload FROM job WHERE profile=? AND marker=?', (profile, marker)).fetchall()
            if len(candidates) > 1:
                raise ValueError('ambiguous marker')
            if candidates:
                job_id, enabled, next_at, payload = candidates[0]
                if (next_at, payload) != row or (state == 'frozen' and enabled):
                    raise ValueError('destination mismatch')
                if mapped and mapped[0] != job_id:
                    raise ValueError('mapping mismatch')
            else:
                if mapped or state != 'frozen':
                    raise ValueError('missing mapped job')
                job_id = 'fixture-' + uuid4().hex[:12]  # Hermes also assigns a new random ID.
                self.hermes.execute('INSERT INTO job VALUES (?,?,?,?,?,?)', (job_id, profile, marker, 0, *row))
                self.hermes.commit()
                if crash_after_create:
                    raise RuntimeError('simulated crash after native create')
            if not mapped:
                self.control.execute('INSERT INTO mapping VALUES (?,?,?)', (profile, marker, job_id))
            self.control.commit()
            return job_id
        except Exception:
            self.control.rollback()
            raise

    def activate(self, profile, marker, crash_before_resume=False, crash_after_resume=False):
        # Transfer authority first while Hermes remains paused; an interruption
        # here leaves neither side able to send and can safely resume.
        state = self.control.execute('SELECT state FROM authority WHERE profile=?', (profile,)).fetchone()[0]
        if state == 'hermes':
            # A retry after cutover must not undo a later user pause.
            mapped = self.control.execute('SELECT job_id FROM mapping WHERE profile=? AND fingerprint=?', (profile, marker)).fetchone()
            if not mapped:
                raise ValueError('missing mapped job')
            candidates = self.hermes.execute('SELECT id FROM job WHERE profile=? AND marker=?', (profile, marker)).fetchall()
            if candidates != [(mapped[0],)]:
                raise ValueError('mapping mismatch')
            return mapped[0]
        job = self.stage(profile, marker)
        self.control.execute("UPDATE authority SET state='hermes_pending' WHERE profile=? AND state='frozen'", (profile,))
        self.control.commit()
        if crash_before_resume:
            raise RuntimeError('simulated crash before resume')
        changed = self.hermes.execute('UPDATE job SET enabled=1 WHERE id=? AND enabled=0', (job,)).rowcount
        if changed:
            self.hermes.execute('INSERT INTO migration_resume VALUES (?,1) ON CONFLICT(job_id) DO UPDATE SET calls=calls+1', (job,))
        self.hermes.commit()
        if crash_after_resume:
            raise RuntimeError('simulated crash after resume')
        self.control.execute("UPDATE authority SET state='hermes' WHERE profile=? AND state='hermes_pending'", (profile,))
        self.control.commit()
        return job

    def pause(self, profile, marker):
        if self.control.execute('SELECT state FROM authority WHERE profile=?', (profile,)).fetchone()[0] != 'hermes':
            raise ValueError('cutover still pending')
        self.hermes.execute('UPDATE job SET enabled=0 WHERE profile=? AND marker=?', (profile, marker))
        self.hermes.commit()

    def resume(self, profile, marker):
        if self.control.execute('SELECT state FROM authority WHERE profile=?', (profile,)).fetchone()[0] != 'hermes':
            raise ValueError('wrong authority')
        self.hermes.execute('UPDATE job SET enabled=1 WHERE profile=? AND marker=?', (profile, marker))
        self.hermes.commit()

    def fire(self, profile, marker, occurrence, crash_after_delivery=False):
        occurrence = canonical_occurrence(occurrence)
        state = self.control.execute('SELECT state FROM authority WHERE profile=?', (profile,)).fetchone()[0]
        row = self.hermes.execute('SELECT enabled,payload FROM job WHERE profile=? AND marker=?', (profile, marker)).fetchone()
        if state != 'hermes' or row is None or not row[0]:
            return False
        if self.hermes.execute('SELECT 1 FROM booked WHERE profile=? AND marker=? AND occurrence=?', (profile, marker, occurrence)).fetchone():
            return False
        # Explicit assumption: sink atomically deduplicates the same occurrence
        # and gives a stable receipt, including on a lost response/retry.
        payload_digest = hashlib.sha256(row[1].encode()).hexdigest()
        self.sink.execute('INSERT OR IGNORE INTO delivery VALUES (?,?,?,?)', (profile, marker, occurrence, payload_digest))
        self.sink.commit()
        stored = self.sink.execute('SELECT payload_digest FROM delivery WHERE profile=? AND marker=? AND occurrence=?',
                                   (profile, marker, occurrence)).fetchone()[0]
        if stored != payload_digest:
            raise ValueError('receipt payload mismatch')
        if crash_after_delivery:
            raise RuntimeError('simulated lost response after sink receipt')
        self.hermes.execute('INSERT OR IGNORE INTO booked VALUES (?,?,?)', (profile, marker, occurrence))
        self.hermes.commit()
        return True


class CutoverFixtureTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='doers-transition-fixture-')
        self.model = FixtureCutover(Path(self.temp.name))
        self.source = ['org-fixture', 'agent-fixture', 'person-fixture', 'chat-fixture', 'Mensagem sintética', 9, 0, True]
        self.slot = '2030-01-02T12:00:00+00:00'
        self.next_slot = '2030-01-03T12:00:00+00:00'
        self.payload = '09:00|America/Sao_Paulo|dias-uteis|destino-fixture|Mensagem sintética'
        self.marker = self.model.seed('default', self.source, self.slot, self.payload)

    def tearDown(self):
        self.model.close()
        self.temp.cleanup()

    def test_cutover_retry_pause_resume_and_exactly_one_simulated_delivery(self):
        m = self.model
        prior = '2030-01-01T12:00:00+00:00'
        m.legacy.execute('UPDATE routine SET next_at=? WHERE profile=? AND fingerprint=?', (prior, 'default', self.marker))
        m.legacy.commit()
        self.assertTrue(m.legacy_claim('default', self.marker, prior, self.slot))
        m.freeze('default')
        self.assertFalse(m.legacy_claim('default', self.marker, self.slot, self.next_slot))
        with self.assertRaisesRegex(ValueError, 'unresolved'):
            m.stage('default', self.marker)
        m.resolve_legacy('default', self.marker, '2030-01-01T12:00:00+00:00', 'confirmed')
        with self.assertRaisesRegex(RuntimeError, 'simulated crash'):
            m.stage('default', self.marker, crash_after_create=True)
        job = m.stage('default', self.marker)
        self.assertEqual(m.stage('default', self.marker), job)
        self.assertEqual(m.hermes.execute('SELECT count(*) FROM job').fetchone()[0], 1)
        self.assertEqual(m.hermes.execute('SELECT next_at,payload FROM job WHERE id=?', (job,)).fetchone(),
                         (self.slot, self.payload))
        self.assertFalse(m.fire('default', self.marker, self.slot))
        with self.assertRaisesRegex(RuntimeError, 'before resume'):
            m.activate('default', self.marker, crash_before_resume=True)
        self.assertFalse(m.legacy_claim('default', self.marker, self.slot, self.next_slot))
        self.assertFalse(m.fire('default', self.marker, self.slot))
        m.activate('default', self.marker)
        m.pause('default', self.marker)
        m.activate('default', self.marker)  # Cutover retry must never undo the user's pause.
        self.assertFalse(m.fire('default', self.marker, self.slot))
        self.assertEqual(m.sink.execute('SELECT count(*) FROM delivery').fetchone()[0], 0)
        m.resume('default', self.marker)
        with self.assertRaisesRegex(RuntimeError, 'lost response'):
            m.fire('default', self.marker, self.slot, crash_after_delivery=True)
        self.assertTrue(m.fire('default', self.marker, self.slot))
        self.assertFalse(m.fire('default', self.marker, '2030-01-02T09:00:00-03:00'))
        with self.assertRaisesRegex(ValueError, 'timezone'):
            m.fire('default', self.marker, '2030-01-02T09:00:00')
        self.assertEqual(m.sink.execute('SELECT count(*) FROM delivery').fetchone()[0], 1)
        self.assertEqual(m.hermes.execute('SELECT count(*) FROM booked').fetchone()[0], 1)
        self.assertFalse(m.legacy_claim('default', self.marker, self.slot, self.next_slot))

    def test_interruption_after_resume_is_reconciled_once(self):
        m = self.model
        m.freeze('default')
        job = m.stage('default', self.marker)
        with self.assertRaisesRegex(RuntimeError, 'after resume'):
            m.activate('default', self.marker, crash_after_resume=True)
        self.assertFalse(m.legacy_claim('default', self.marker, self.slot, self.next_slot))
        with self.assertRaisesRegex(ValueError, 'cutover still pending'):
            m.pause('default', self.marker)
        self.assertEqual(m.activate('default', self.marker), job)
        self.assertEqual(m.hermes.execute('SELECT calls FROM migration_resume WHERE job_id=?', (job,)).fetchone()[0], 1)
        self.assertEqual(m.hermes.execute('SELECT count(*) FROM job').fetchone()[0], 1)
        self.assertTrue(m.fire('default', self.marker, self.slot))
        self.assertFalse(m.fire('default', self.marker, self.slot))
        self.assertEqual(m.sink.execute('SELECT count(*) FROM delivery').fetchone()[0], 1)

    def test_competing_coordinators_create_only_one_staged_job(self):
        self.model.freeze('default')
        root = Path(self.temp.name)
        def worker():
            peer = FixtureCutover.open_existing(root)
            try:
                return peer.stage('default', self.marker)
            finally:
                peer.close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: worker(), range(2)))
        self.assertEqual(results[0], results[1])
        self.assertEqual(self.model.hermes.execute('SELECT count(*) FROM job').fetchone()[0], 1)

    def test_simultaneous_retries_share_one_sink_receipt(self):
        m = self.model
        m.freeze('default')
        m.stage('default', self.marker)
        m.activate('default', self.marker)
        barrier = threading.Barrier(2)
        root = Path(self.temp.name)
        def worker():
            peer = FixtureCutover.open_existing(root)
            try:
                barrier.wait(timeout=5)
                return peer.fire('default', self.marker, self.slot)
            finally:
                peer.close()
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: worker(), range(2)))
        self.assertIn(True, results)
        self.assertEqual(m.sink.execute('SELECT count(*) FROM delivery').fetchone()[0], 1)
        self.assertEqual(m.hermes.execute('SELECT count(*) FROM booked').fetchone()[0], 1)

    def test_unknown_outcome_or_ambiguous_destination_blocks_cutover(self):
        m = self.model
        self.assertTrue(m.legacy_claim('default', self.marker, self.slot, self.next_slot))
        m.freeze('default')
        m.resolve_legacy('default', self.marker, self.slot, 'unknown')
        with self.assertRaisesRegex(ValueError, 'unresolved'):
            m.activate('default', self.marker)
        self.assertEqual(m.sink.execute('SELECT count(*) FROM delivery').fetchone()[0], 0)
        m.resolve_legacy('default', self.marker, self.slot, 'confirmed')
        m.stage('default', self.marker)
        m.hermes.execute('INSERT INTO job VALUES (?,?,?,?,?,?)', ('other', 'default', self.marker, 0, self.slot, 'other'))
        m.hermes.commit()
        with self.assertRaisesRegex(ValueError, 'ambiguous'):
            m.activate('default', self.marker)
        self.assertEqual(m.control.execute('SELECT state FROM authority').fetchone()[0], 'frozen')

    def test_past_boundary_or_destination_mismatch_requires_review(self):
        m = self.model
        m.freeze('default')
        m.cutover_at = self.slot
        with self.assertRaisesRegex(ValueError, 'boundary'):
            m.stage('default', self.marker)
        self.assertEqual(m.hermes.execute('SELECT count(*) FROM job').fetchone()[0], 0)
        m.cutover_at = '2030-01-02T11:00:00+00:00'
        m.stage('default', self.marker)
        m.hermes.execute("UPDATE job SET payload='destino-alterado' WHERE marker=?", (self.marker,))
        m.hermes.commit()
        with self.assertRaisesRegex(ValueError, 'destination mismatch'):
            m.activate('default', self.marker)
        self.assertEqual(m.control.execute('SELECT state FROM authority').fetchone()[0], 'frozen')

    def test_changed_payload_after_lost_receipt_is_not_replayed(self):
        m = self.model
        m.freeze('default')
        m.stage('default', self.marker)
        m.activate('default', self.marker)
        with self.assertRaisesRegex(RuntimeError, 'lost response'):
            m.fire('default', self.marker, self.slot, crash_after_delivery=True)
        m.hermes.execute("UPDATE job SET payload='mensagem-alterada' WHERE marker=?", (self.marker,))
        m.hermes.commit()
        with self.assertRaisesRegex(ValueError, 'payload mismatch'):
            m.fire('default', self.marker, self.slot)
        self.assertEqual(m.sink.execute('SELECT count(*) FROM delivery').fetchone()[0], 1)
        self.assertEqual(m.hermes.execute('SELECT count(*) FROM booked').fetchone()[0], 0)

    def test_profile_scope_and_fingerprint_are_distinct(self):
        m = self.model
        other = m.seed('specialist', self.source, self.slot, 'perfil-especialista')
        self.assertNotEqual(self.marker, other)
        m.freeze('default')
        m.stage('default', self.marker)
        m.activate('default', self.marker)
        self.assertTrue(m.fire('default', self.marker, self.slot))
        self.assertFalse(m.fire('specialist', other, self.slot))
        self.assertTrue(m.legacy_claim('specialist', other, self.slot, self.next_slot))
        self.assertEqual(m.sink.execute('SELECT profile FROM delivery').fetchall(), [('default',)])


if __name__ == '__main__':
    unittest.main()
