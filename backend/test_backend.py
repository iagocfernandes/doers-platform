import json
import tempfile
import time
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from backend.app import create_app
from backend.hermes import HermesReader, SourceError


class ReadOnlyIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name)
        (self.home / 'cron').mkdir()
        self.store = self.home / 'cron' / 'jobs.json'
        self.jobs = [dict(id='r1', name='Rotina de teste', enabled=True, state='scheduled',
                         schedule={'kind': 'cron', 'expr': '30 8 * * 1-5'},
                         next_run_at='2026-11-12T08:30:00-03:00', last_status='blocked_config',
                         prompt='PRIVATE_PROMPT', origin={'chat_id': 'PRIVATE_PHONE'},
                         provider_snapshot={'api_key': 'PRIVATE_KEY'}, last_error='PRIVATE_ERROR')]
        self.write()
        self.reader = HermesReader(self.home)
        self.client = TestClient(create_app(self.reader), base_url='http://127.0.0.1:4187')
        self.headers = {'X-Doers-Client': 'panel'}

    def tearDown(self):
        self.client.close()
        self.temp.cleanup()

    def write(self):
        self.store.write_text(json.dumps({'jobs': self.jobs, 'updated_at': '2026-11-11T01:00:00-03:00'}))

    def test_real_projection_and_no_private_fields(self):
        original = self.store.read_bytes()
        result = self.client.get('/api/agents/steve/routines', headers=self.headers)
        self.assertEqual(result.status_code, 200)
        payload = result.json()
        self.assertTrue(payload['read_only'])
        self.assertEqual(payload['routines'][0]['schedule']['display'], 'Dias úteis, às 08:30')
        self.assertTrue(payload['routines'][0]['needs_attention'])
        self.assertEqual(payload['routines'][0]['status_label'], 'Configuração bloqueada')
        self.assertNotIn('PRIVATE_', result.text)
        self.assertEqual(original, self.store.read_bytes())
        self.assertEqual(result.headers['cache-control'], 'no-store')

    def test_refresh_rereads_source(self):
        self.assertEqual(self.reader.agents()['agents'][0]['routines_total'], 1)
        self.jobs.append(dict(id='r2', name='Segunda rotina', enabled=False, state='paused'))
        self.write()
        agent = self.reader.agents()['agents'][0]
        self.assertEqual((agent['routines_total'], agent['routines_enabled'], agent['routines_paused']), (2, 1, 1))

    def test_paused_does_not_show_old_next_run(self):
        self.jobs[0].update(enabled=False, state='paused')
        self.write()
        self.assertIsNone(self.reader.snapshot()['routines'][0]['next_run_at'])

    def test_inconsistent_flags_are_visible(self):
        self.jobs[0]['paused_at'] = '2026-11-10T01:00:00-03:00'
        self.write()
        job = self.reader.snapshot()['routines'][0]
        self.assertEqual(job['state'], 'inconsistent')
        self.assertIsNone(job['next_run_at'])
        self.assertTrue(job['needs_attention'])

    def test_source_failure_is_not_empty_success(self):
        self.store.write_text('{broken')
        result = self.client.get('/api/agents', headers=self.headers)
        self.assertEqual(result.status_code, 503)
        self.assertNotIn(str(self.home), result.text)
        self.store.unlink()
        self.assertEqual(self.client.get('/api/agents', headers=self.headers).status_code, 503)

    def test_empty_store_is_valid(self):
        self.jobs = []
        self.write()
        self.assertEqual(self.reader.snapshot()['routines'], [])

    def test_mutation_and_browser_cross_origin_blocked(self):
        original = self.store.read_bytes()
        self.assertEqual(self.client.post('/api/agents/steve/routines', headers=self.headers).status_code, 405)
        self.assertEqual(self.client.get('/api/agents').status_code, 403)
        cross = dict(self.headers, Origin='https://example.com')
        self.assertEqual(self.client.get('/api/agents', headers=cross).status_code, 403)
        rebound = dict(self.headers, Host='attacker.example')
        self.assertEqual(self.client.get('/api/agents', headers=rebound).status_code, 400)
        self.assertEqual(original, self.store.read_bytes())

    def test_only_registered_agent_and_static_root_accessible(self):
        for route in ['/api/agents/eduardo/routines', '/api/agents/steve/routines/../../auth.json', '/backend/hermes.py', '/.env', '/auth.json']:
            self.assertEqual(self.client.get(route, headers=self.headers).status_code, 404)
        self.assertEqual(self.client.get('/').status_code, 200)

    def test_heartbeat_is_observation_not_online(self):
        self.assertEqual(self.reader.agents()['agents'][0]['runtime_status'], 'unknown')
        (self.home / 'cron' / 'ticker_heartbeat').write_text(f'{time.time()} 1')
        self.assertEqual(self.reader.agents()['agents'][0]['runtime_status'], 'observed')
        (self.home / 'cron' / 'ticker_heartbeat').write_text('nan')
        self.assertEqual(self.reader.agents()['agents'][0]['runtime_status'], 'unknown')

    def test_unsupported_schema_fails_closed(self):
        self.store.write_text('{"jobs": {"other": {}}}')
        with self.assertRaises(SourceError):
            self.reader.snapshot()


if __name__ == '__main__':
    unittest.main()
