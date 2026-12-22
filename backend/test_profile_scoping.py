"""Profile selection never crosses homes or bypasses parent authorization."""
import contextlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from backend.broker import ControlBroker
from backend.operations import BrokerError
from backend.test_platform import ORG_A, AGENT_A, USER_A
from backend.test_controls import ControlsHTTPTests


class Native:
    @contextlib.contextmanager
    def locked(self, home):
        self.home = home
        yield
    def mutate(self, job_id, change):
        path = self.home / 'cron/jobs.json'
        data = json.loads(path.read_text())
        for job in data['jobs']:
            if job['id'] == job_id:
                job['name'] = change['name']
        path.write_text(json.dumps(data))


class ProfileScopeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name).resolve()
        profiles = [dict(id=p, name=p, role='Role', department='Team') for p in ('alpha', 'beta', 'empty')]
        for profile in ('alpha', 'beta', 'empty'):
            home = self.home / 'profiles' / profile
            (home / 'memories').mkdir(parents=True)
            (home / 'memories/MEMORY.md').write_text('Identical note')
            if profile != 'empty':
                (home / 'cron').mkdir()
                (home / 'cron/jobs.json').write_text(json.dumps({'jobs': [{'id': 'same-job', 'name': profile, 'enabled': True, 'state': 'scheduled'}]}))
        self.broker = ControlBroker([dict(organization_id=ORG_A, agent_id=AGENT_A, hermes_home=str(self.home), office_profiles=profiles)], ':memory:', Native())
    def tearDown(self):
        self.broker.audit.close(); self.temp.cleanup()
    def call(self, op, profile, **kw):
        return self.broker.request(op, ORG_A, AGENT_A, profile_id=profile, **kw)
    def test_routines_isolated_with_same_job_id(self):
        a = self.call('snapshot', 'alpha')['routines'][0]
        self.call('mutate', 'alpha', job_id='same-job', actor_id=USER_A, change={'name': 'Changed', 'revision': a['revision'], 'idempotency_key': str(uuid4())})
        self.assertEqual(self.call('snapshot', 'alpha')['routines'][0]['name'], 'Changed')
        self.assertEqual(self.call('snapshot', 'beta')['routines'][0]['name'], 'beta')
        empty = self.call('snapshot', 'empty')
        self.assertEqual(empty['routines'], []); self.assertTrue(empty['read_only'])
        self.assertFalse(empty['capabilities']['edit'])
        self.assertEqual(self.call('runtime', 'empty')['scheduler']['status'], 'unknown')
    def test_memory_mutation_is_scoped_even_with_same_node_id(self):
        alpha = self.call('memory', 'alpha')['entries'][0]
        beta = self.call('memory', 'beta')['entries'][0]
        self.assertEqual(alpha['id'], beta['id'])
        @contextlib.contextmanager
        def scope(key, profile):
            self.assertEqual(profile, 'alpha')
            yield
        def edit(home, node, text):
            (home / 'memories/MEMORY.md').write_text(text)
            return {'ok': True}
        with patch.object(self.broker, 'profile_scope', side_effect=scope), patch('backend.memory_view._native_edit', side_effect=edit):
            self.call('memory_mutate', 'alpha', node_id=alpha['id'], actor_id=USER_A, change={'text': 'Alpha changed', 'revision': alpha['id'], 'idempotency_key': str(uuid4())})
        self.assertEqual(self.call('memory', 'alpha')['entries'][0]['text'], 'Alpha changed')
        self.assertEqual(self.call('memory', 'beta')['entries'][0]['text'], 'Identical note')
    def test_run_model_reads_only_the_completed_run_of_the_selected_profile(self):
        ids = {name: 'run_' + str(n) * 32 for n, name in enumerate(('done', 'open', 'failed', 'other', 'odd', 'broken'))}
        receipts = [('done', 'api', 'terminal', 'completed', {'provider': 'openai-codex', 'model': 'model-b', 'final_response': 'PRIVATE'}),
                    ('open', 'api', 'started', None, {'provider': 'openai-codex', 'model': 'model-b'}),
                    ('failed', 'api', 'terminal', 'failed', {'provider': 'openai-codex', 'model': 'model-b'}),
                    ('other', 'telegram', 'terminal', 'completed', {'provider': 'openai-codex', 'model': 'model-b'}),
                    ('odd', 'api', 'terminal', 'completed', {'provider': None, 'model': ['model-b']}),
                    ('broken', 'api', 'terminal', 'completed', None)]
        with contextlib.closing(sqlite3.connect(self.home / 'profiles/alpha/state.db')) as db:
            db.execute('CREATE TABLE session_admissions(admission_id,request_id,principal_id,status,outcome)')
            db.execute('CREATE TABLE state_meta(key,value)')
            for name, principal, status, outcome, result in receipts:
                db.execute('INSERT INTO session_admissions VALUES(?,?,?,?,?)', (name, ids[name], principal, status, outcome))
                db.execute('INSERT INTO state_meta VALUES(?,?)', ('gateway.admission.result.v1.' + name,
                           json.dumps({'result': result}) if result else '{broken'))
            db.commit()
        self.assertEqual(self.call('profiles_run_model', 'alpha', native_run=ids['done']),
                         {'provider': 'openai-codex', 'model': 'model-b'})
        for name in ('open', 'failed', 'other', 'odd', 'broken'):
            self.assertEqual(self.call('profiles_run_model', 'alpha', native_run=ids[name]), {}, name)
        self.assertEqual(self.call('profiles_run_model', 'beta', native_run=ids['done']), {})
        self.assertFalse((self.home / 'profiles/beta/state.db').exists())
        (self.home / 'profiles/beta/state.db').symlink_to(self.home / 'profiles/alpha/state.db')
        self.assertEqual(self.call('profiles_run_model', 'beta', native_run=ids['done']), {})
        for profile, run in (('unknown', ids['done']), ('../alpha', ids['done']), ('alpha', "run_' OR 1=1"), ('alpha', None)):
            with self.assertRaises(BrokerError):
                self.call('profiles_run_model', profile, native_run=run)

    def test_unknown_traversal_symlink_and_private_registry(self):
        for profile in ('unknown', '../alpha', 'alpha/..'):
            with self.assertRaises(BrokerError) as exc:
                self.call('snapshot', profile)
            self.assertEqual(exc.exception.status, 404)
        self.assertEqual(set(self.broker.request('profiles_provider_registry', ORG_A, AGENT_A)['profiles']), {'default', 'alpha', 'beta', 'empty'})


class ProfileScopeHTTPTests(ControlsHTTPTests):
    def test_profile_parameter_forwarded_and_viewer_denied(self):
        path = f'/api/agents/{AGENT_A}/routines?organization_id={ORG_A}&profile_id=alpha'
        with patch.object(self.ops, 'request', wraps=self.ops.request) as call:
            self.assertEqual(self.client.get(path, headers=self.headers()).status_code, 200)
            self.assertEqual(call.call_args.kwargs['profile_id'], 'alpha')
            self.operator = False
            body = {'enabled': False, 'revision': 'a'*64, 'idempotency_key': str(uuid4())}
            path = f'/api/agents/{AGENT_A}/routines/test?organization_id={ORG_A}&profile_id=alpha'
            self.assertEqual(self.client.patch(path, headers=self.mutation_headers(), json=body).status_code, 403)
            self.assertEqual(call.call_count, 1)
