"""Profile selection never crosses homes or bypasses parent authorization."""
import contextlib
import json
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
        self.assertEqual(empty['coverage'], 'unavailable')
        self.assertFalse(empty['capabilities']['edit'])
        self.assertEqual(self.call('runtime', 'empty')['scheduler']['status'], 'unknown')
    def test_memory_mutation_is_scoped_even_with_same_node_id(self):
        alpha = self.call('memory', 'alpha')['entries'][0]
        beta = self.call('memory', 'beta')['entries'][0]
        self.assertEqual(alpha['id'], beta['id'])
        self.assertEqual(self.call('memory', 'alpha')['profile_id'], 'alpha')
        self.assertEqual(self.call('memory', 'beta')['profile_id'], 'beta')
        @contextlib.contextmanager
        def scope(key, profile):
            self.assertEqual(profile, 'alpha')
            yield
        def edit(home, node, text):
            (home / 'memories/MEMORY.md').write_text(text)
            return {'ok': True}
        with patch.object(self.broker, 'profile_scope', side_effect=scope), patch('backend.broker.native_memory_status', return_value={'memory': 'enabled', 'profile': 'enabled'}), patch('backend.memory_view._native_edit', side_effect=edit):
            self.call('memory_mutate', 'alpha', node_id=alpha['id'], actor_id=USER_A, change={'text': 'Alpha changed', 'revision': alpha['id'], 'idempotency_key': str(uuid4())})
        self.assertEqual(self.call('memory', 'alpha')['entries'][0]['text'], 'Alpha changed')
        self.assertEqual(self.call('memory', 'beta')['entries'][0]['text'], 'Identical note')
    def test_inventory_identifiers_states_and_unavailable_source(self):
        # Synthetic Steve/default and specialist fixtures. Write directly to the
        # stores to represent items created outside Doers; no scheduler runs.
        homes = {'default': self.home, 'alpha': self.home / 'profiles/alpha'}
        for profile, home in homes.items():
            (home / 'skills/external-created').mkdir(parents=True)
            (home / 'skills/external-created/SKILL.md').write_text('---\nname: external-created\n---\n# Fixture\n')
            (home / 'config.yaml').write_text('skills:\n  disabled: [external-created]\n' if profile == 'default' else 'skills: {}\n')
            (home / 'cron').mkdir(exist_ok=True)
            (home / 'cron/jobs.json').write_text(json.dumps({'jobs': [
                {'id': 'outside-' + profile, 'name': profile, 'enabled': profile != 'default',
                 'state': 'scheduled'}]}))
        for profile in homes:
            processes = self.call('processes', profile)
            self.assertEqual(processes['coverage'], 'partial')
            self.assertEqual([(p['source_identifier'], p['enabled']) for p in processes['processes']],
                             [('external-created', profile != 'default')])
            routines = self.call('snapshot', profile)
            self.assertEqual([(r['id'], r['state']) for r in routines['routines']],
                             [('outside-' + profile, 'scheduled' if profile != 'default' else 'paused')])
            self.assertEqual(routines['routines'][0]['source_state'], 'scheduled')
        self.assertEqual(self.call('snapshot', 'empty')['coverage'], 'unavailable')
    def test_unknown_traversal_symlink_and_private_registry(self):
        for profile in ('unknown', '../alpha', 'alpha/..'):
            with self.assertRaises(BrokerError) as exc:
                self.call('snapshot', profile)
            self.assertEqual(exc.exception.status, 404)
        self.assertEqual(set(self.broker.request('profiles_provider_registry', ORG_A, AGENT_A)['profiles']), {'default', 'alpha', 'beta', 'empty'})

    def test_cron_symlink_cannot_read_another_profile(self):
        from backend.hermes import SourceError
        home = self.home / 'profiles/empty'
        (home / 'cron').symlink_to(self.home / 'profiles/alpha/cron', target_is_directory=True)
        with self.assertRaises(SourceError):
            self.call('snapshot', 'empty')


class ProfileScopeHTTPTests(ControlsHTTPTests):
    def test_memory_profile_forwarded_and_viewer_cannot_write(self):
        node = 'memory:memory:0:' + 'a' * 12
        payload = {'profile_id': 'alpha', 'entries': [{'id': node, 'editable': True}], 'capabilities': {'edit': True}}
        path = f'/api/agents/{AGENT_A}/memory?organization_id={ORG_A}&profile_id=alpha'
        with patch.object(self.ops, 'request', return_value=payload) as call:
            self.operator = False
            result = self.client.get(path, headers=self.headers())
            self.assertEqual(result.status_code, 200)
            self.assertEqual(call.call_args.kwargs['profile_id'], 'alpha')
            self.assertFalse(result.json()['entries'][0]['editable'])
            body = {'text': 'Nova preferência', 'revision': node, 'idempotency_key': str(uuid4())}
            path = f'/api/agents/{AGENT_A}/memory/{node}?organization_id={ORG_A}&profile_id=alpha'
            self.assertEqual(self.client.patch(path, headers=self.mutation_headers(), json=body).status_code, 403)
            self.assertEqual(call.call_count, 1)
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
