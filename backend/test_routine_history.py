"""Read-only Hermes routine projection and history contract.

All fixtures live below TemporaryDirectory. The suite creates no scheduler
and never references a user Hermes home.
"""
import json
import os
from datetime import datetime
from pathlib import Path
import sqlite3
import tempfile
import unittest

from backend.hermes import HermesReader


def _instant(value):
    return datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp()


class RoutineHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)

    def tearDown(self):
        self.temp.cleanup()

    def make_profile(self, identifier, *, enabled=True, timezone='America/Sao_Paulo'):
        home = self.root / identifier
        cron = home / 'cron'
        cron.mkdir(parents=True)
        (cron / 'jobs.json').write_text(json.dumps({'jobs': [{
            'id': 'same-job-id', 'name': identifier + ' routine', 'enabled': enabled,
            'state': 'scheduled' if enabled else 'paused',
            'schedule': {'kind': 'cron', 'expr': '0 9 * * *'},
            # These must not escape through routine history either.
            'prompt': 'PRIVATE_PROMPT_' + identifier,
            'origin': {'chat_id': 'PRIVATE_ORIGIN_' + identifier},
        }]}), encoding='utf-8')
        return home, HermesReader(home, timezone)

    def write_ledger(self, home, executions=(), incidents=(), *, extra_columns=False):
        database = home / 'cron' / 'executions.db'
        with sqlite3.connect(database) as connection:
            secret = ', private_payload TEXT' if extra_columns else ''
            connection.execute(
                'CREATE TABLE executions (id TEXT, job_id TEXT, claimed_at TEXT, '
                'started_at TEXT, finished_at TEXT, status TEXT, delivery_outcome TEXT' + secret + ')')
            connection.execute(
                'CREATE TABLE cron_incidents (id TEXT, job_id TEXT, state TEXT, '
                'failure_type TEXT, first_seen_at TEXT, last_seen_at TEXT' + secret + ')')
            connection.executemany(
                'INSERT INTO executions (id,job_id,claimed_at,started_at,finished_at,status,delivery_outcome' +
                (',private_payload' if extra_columns else '') + ') VALUES (' +
                ','.join('?' for _ in range(8 if extra_columns else 7)) + ')', executions)
            connection.executemany(
                'INSERT INTO cron_incidents (id,job_id,state,failure_type,first_seen_at,last_seen_at' +
                (',private_payload' if extra_columns else '') + ') VALUES (' +
                ','.join('?' for _ in range(7 if extra_columns else 6)) + ')', incidents)
        return database

    @staticmethod
    def routine(snapshot):
        return snapshot['routines'][0]

    def test_only_enabled_scheduled_jobs_have_a_confirmed_next_time(self):
        home, reader = self.make_profile('steve')
        scheduled_time = '2026-11-27T12:00:00+00:00'
        jobs = [
            {'id': 'active', 'enabled': True, 'state': 'scheduled'},
            {'id': 'disabled', 'enabled': False, 'state': 'scheduled'},
            {'id': 'paused', 'enabled': False, 'state': 'paused'},
            {'id': 'half-paused', 'enabled': True, 'state': 'paused'},
            {'id': 'cancelled', 'enabled': False, 'state': 'cancelled'},
            {'id': 'cancelled-conflict', 'enabled': True, 'state': 'cancelled', 'paused_at': scheduled_time},
            {'id': 'completed', 'enabled': True, 'state': 'completed'},
            {'id': 'error', 'enabled': True, 'state': 'error'},
            {'id': 'error-with-pause', 'enabled': True, 'state': 'error', 'paused_at': scheduled_time},
            {'id': 'future-state', 'enabled': True, 'state': 'future-version'},
            {'id': 'bad-time', 'enabled': True, 'state': 'scheduled'},
        ]
        for job in jobs:
            job['next_run_at'] = scheduled_time if job['id'] != 'bad-time' else '2026-11-27T12:00:00'
        (home / 'cron' / 'jobs.json').write_text(json.dumps({'jobs': jobs}), encoding='utf-8')

        rows = {row['id']: row for row in reader.snapshot()['routines']}
        self.assertEqual({key: row['state'] for key, row in rows.items()}, {
            'active': 'scheduled', 'disabled': 'paused', 'paused': 'paused',
            'half-paused': 'inconsistent', 'cancelled': 'cancelled', 'cancelled-conflict': 'cancelled',
            'completed': 'completed', 'error': 'error', 'error-with-pause': 'error',
            'future-state': 'future-version', 'bad-time': 'scheduled',
        })
        self.assertEqual({key: row['next_run_at'] for key, row in rows.items() if row['next_run_at']},
                         {'active': scheduled_time})
        self.assertTrue(rows['cancelled-conflict']['needs_attention'])
        self.assertEqual(rows['disabled']['source_state'], 'scheduled')

    def test_job_summary_keeps_execution_and_delivery_signals_independent(self):
        home, reader = self.make_profile('steve')
        jobs = [
            {'id': 'failed-delivery', 'last_status': 'delivery_failed', 'last_delivery_error': 'PRIVATE_ERROR'},
            {'id': 'queued-delivery', 'last_status': 'delivery_queued'},
            {'id': 'unverified-delivery', 'last_status': 'ok', 'last_delivery_unverified': ['PRIVATE_TARGET']},
            {'id': 'unknown-execution', 'last_status': 'unknown'},
            {'id': 'missing-evidence', 'last_status': 'ok'},
        ]
        (home / 'cron' / 'jobs.json').write_text(json.dumps({'jobs': jobs}), encoding='utf-8')

        rows = {row['id']: row for row in reader.snapshot()['routines']}
        self.assertEqual(rows['failed-delivery']['status_label'], 'Concluída')
        self.assertEqual(rows['failed-delivery']['last_delivery_status'], 'failed')
        self.assertEqual(rows['queued-delivery']['status_label'], 'Concluída')
        self.assertEqual(rows['queued-delivery']['last_delivery_status'], 'queued')
        self.assertEqual(rows['unverified-delivery']['last_delivery_status'], 'unverified')
        self.assertEqual(rows['unknown-execution']['status_label'], 'Resultado da execução não confirmado')
        self.assertIsNone(rows['missing-evidence']['last_delivery_status'])
        self.assertEqual(rows['missing-evidence']['last_delivery_label'], 'Sem confirmação de entrega')
        self.assertNotIn('PRIVATE_', json.dumps(rows))

    def test_same_job_id_isolated_per_profile_and_paused_job_keeps_history(self):
        steve_home, steve = self.make_profile('steve', enabled=False)
        specialist_home, specialist = self.make_profile('specialist')
        self.write_ledger(steve_home, [
            ('s1', 'same-job-id', '2026-11-26T10:00:00-03:00', '2026-11-26T10:01:00-03:00',
             '2026-11-26T10:02:00-03:00', 'completed', 'delivered'),
        ], [('i1', 'same-job-id', 'open', 'timeout', '2026-11-26T10:00:00-03:00', '2026-11-26T10:02:00-03:00')])
        self.write_ledger(specialist_home, [
            ('p1', 'same-job-id', '2026-11-26T10:00:00+00:00', '2026-11-26T10:01:00+00:00',
             '2026-11-26T10:02:00+00:00', 'failed', 'failed'),
        ], [('i2', 'same-job-id', 'closed', 'delivery_failed', '2026-11-26T10:00:00+00:00', '2026-11-26T10:02:00+00:00')])

        paused, active = self.routine(steve.snapshot()), self.routine(specialist.snapshot())
        self.assertFalse(paused['enabled'])
        self.assertEqual(paused['state'], 'paused')
        self.assertEqual(paused['history']['coverage'], 'available')
        self.assertEqual(paused['history']['executions'][0]['status'], 'completed')
        self.assertEqual(paused['history']['incidents_coverage'], 'available')
        self.assertEqual(paused['history']['incidents'][0]['failure_type'], 'timeout')
        self.assertEqual(active['history']['executions'][0]['status'], 'failed')
        self.assertEqual(active['history']['incidents'][0]['failure_type'], 'unknown')

    def test_history_is_ordered_by_timestamp_and_maps_only_allowlisted_fields(self):
        home, reader = self.make_profile('steve')
        self.write_ledger(home, [
            # Lexicographic ordering would put 10:00+03 before 08:00Z, even
            # though it is an hour earlier in absolute time.
            ('earlier', 'same-job-id', '2026-11-26T10:00:00+03:00', '2026-11-26T10:00:00+03:00',
             '2026-11-26T10:02:00+03:00', 'failed', 'failed', 'PRIVATE_EXECUTION_PAYLOAD'),
            ('later', 'same-job-id', '2026-11-26T08:00:00Z', '2026-11-26T08:03:00Z',
             '2026-11-26T08:04:00Z', 'completed', 'delivered', 'PRIVATE_EXECUTION_PAYLOAD'),
        ], [('incident', 'same-job-id', 'alerted', 'timeout', '2026-11-26T09:00:00-03:00',
             '2026-11-26T09:04:00-03:00', 'PRIVATE_INCIDENT_PAYLOAD')], extra_columns=True)

        item = self.routine(reader.snapshot())
        rows = item['history']['executions']
        self.assertEqual([row['status'] for row in rows], ['completed', 'failed'])
        self.assertEqual(sorted((_instant(row['started_at']) for row in rows), reverse=True),
                         [_instant(row['started_at']) for row in rows])
        self.assertEqual(set(rows[0]), {'started_at', 'finished_at', 'claimed_at', 'status',
                                        'status_label', 'delivery_status', 'delivery_label'})
        self.assertEqual(set(item['history']['incidents'][0]), {'state', 'state_label', 'failure_type',
                                                                'first_seen_at', 'last_seen_at'})
        self.assertEqual(rows[0]['status_label'], 'Concluída')
        self.assertEqual(rows[0]['delivery_status'], 'delivered')
        self.assertEqual(rows[0]['delivery_label'], 'Envio registrado pelo Hermes')
        self.assertEqual(rows[1]['delivery_label'], 'Falha ou resultado de envio incerto')
        self.assertEqual(item['history']['incidents'][0]['state_label'], 'Alerta registrado pelo Hermes')
        self.assertNotIn('PRIVATE_', json.dumps(item))

    def test_history_keeps_unknown_outcomes_unconfirmed(self):
        home, reader = self.make_profile('steve')
        self.write_ledger(home, [
            ('e', 'same-job-id', '2026-11-26T10:00:00Z', None, None, 'future-version', 'future-version'),
        ])

        execution = self.routine(reader.snapshot())['history']['executions'][0]
        self.assertEqual(execution['status'], 'unknown')
        self.assertEqual(execution['status_label'], 'Resultado da execução não confirmado')
        self.assertIsNone(execution['delivery_status'])
        self.assertEqual(execution['delivery_label'], 'Sem confirmação de entrega')

    def test_history_and_incidents_are_bounded_and_report_truncation(self):
        home, reader = self.make_profile('steve')
        executions = [('e' + str(index), 'same-job-id', '2026-11-26T00:00:00Z',
                       f'2026-11-26T{index % 24:02}:00:00Z', '2026-11-26T23:59:00Z', 'completed', 'delivered')
                      for index in range(256)]
        incidents = [('i' + str(index), 'same-job-id', 'open', 'timeout',
                      '2026-11-26T00:00:00Z', '2026-11-26T23:59:00Z') for index in range(256)]
        self.write_ledger(home, executions, incidents)

        item = self.routine(reader.snapshot())
        self.assertTrue(item['history']['truncated'])
        self.assertLess(len(item['history']['executions']), len(executions))
        self.assertTrue(item['history']['incidents_truncated'])
        self.assertLess(len(item['history']['incidents']), len(incidents))

    def test_unavailable_ledger_never_turns_into_empty_confirmed_history(self):
        for condition in ('missing', 'corrupt', 'missing_tables'):
            with self.subTest(condition=condition):
                home, reader = self.make_profile(condition)
                database = home / 'cron' / 'executions.db'
                if condition == 'corrupt':
                    database.write_bytes(b'not a sqlite database')
                elif condition == 'missing_tables':
                    with sqlite3.connect(database) as connection:
                        connection.execute('CREATE TABLE unrelated (value TEXT)')

                item = self.routine(reader.snapshot())
                self.assertEqual(item['history']['coverage'], 'unavailable')
                self.assertEqual(item['history']['executions'], [])
                self.assertEqual(item['history']['incidents_coverage'], 'unavailable')
                self.assertEqual(item['history']['incidents'], [])
                self.assertFalse(item['history']['truncated'])
                self.assertFalse(item['history']['incidents_truncated'])

    @unittest.skipUnless(hasattr(os, 'symlink'), 'symlinks unsupported on this platform')
    def test_ledger_symlink_is_rejected_and_cannot_cross_profile_boundary(self):
        outside_home, _ = self.make_profile('outside')
        self.write_ledger(outside_home, [('secret', 'same-job-id', '2026-11-26T00:00:00Z',
                                          '2026-11-26T00:00:00Z', '2026-11-26T00:01:00Z', 'completed', 'delivered')])
        home, reader = self.make_profile('steve')
        (home / 'cron' / 'executions.db').symlink_to(outside_home / 'cron' / 'executions.db')

        item = self.routine(reader.snapshot())
        self.assertEqual(item['history']['coverage'], 'unavailable')
        self.assertEqual(item['history']['executions'], [])
        self.assertEqual(item['history']['incidents_coverage'], 'unavailable')
        self.assertEqual(item['history']['incidents'], [])

    def test_missing_incident_table_does_not_hide_execution_history(self):
        home, reader = self.make_profile('without-incidents')
        with sqlite3.connect(home / 'cron' / 'executions.db') as connection:
            connection.execute('CREATE TABLE executions (id TEXT, job_id TEXT, claimed_at TEXT, started_at TEXT, finished_at TEXT, status TEXT)')
            connection.execute('INSERT INTO executions VALUES (?, ?, ?, ?, ?, ?)',
                               ('one', 'same-job-id', '2026-11-26T00:00:00Z', None, None, 'claimed'))
        history = self.routine(reader.snapshot())['history']
        self.assertEqual(history['coverage'], 'available')
        self.assertEqual(history['executions'][0]['status'], 'claimed')
        self.assertEqual(history['incidents_coverage'], 'unavailable')

    def test_open_wal_ledger_is_read_without_mutating_jobs_or_database(self):
        home, reader = self.make_profile('steve')
        database = home / 'cron' / 'executions.db'
        writer = sqlite3.connect(database)
        try:
            writer.execute('PRAGMA journal_mode=WAL')
            writer.execute('PRAGMA wal_autocheckpoint=0')
            writer.execute('CREATE TABLE executions (id TEXT, job_id TEXT, claimed_at TEXT, started_at TEXT, finished_at TEXT, status TEXT, delivery_outcome TEXT)')
            writer.execute('CREATE TABLE cron_incidents (id TEXT, job_id TEXT, state TEXT, failure_type TEXT, first_seen_at TEXT, last_seen_at TEXT)')
            writer.commit()
            writer.execute('INSERT INTO executions VALUES (?,?,?,?,?,?,?)',
                           ('live', 'same-job-id', '2026-11-26T12:00:00Z', '2026-11-26T12:00:00Z',
                            '2026-11-26T12:01:00Z', 'completed', 'delivered'))
            writer.commit()  # The open connection keeps the native WAL live.
            jobs = home / 'cron' / 'jobs.json'
            before = ((jobs.read_bytes(), jobs.stat().st_mtime_ns),
                      (database.read_bytes(), database.stat().st_mtime_ns))

            item = self.routine(reader.snapshot())

            after = ((jobs.read_bytes(), jobs.stat().st_mtime_ns),
                     (database.read_bytes(), database.stat().st_mtime_ns))
            self.assertEqual(item['history']['coverage'], 'available')
            self.assertEqual(item['history']['executions'][0]['status'], 'completed')
            self.assertEqual(after, before)
        finally:
            writer.close()


if __name__ == '__main__':
    unittest.main()
