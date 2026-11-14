import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.broker import ControlBroker
from backend.office_view import OfficeView, profiles_config, iso
from backend.operations import BrokerError
from backend import test_platform as fixtures
from backend.test_platform import ORG_A, ORG_B, AGENT_A, AGENT_B


PROFILES = [dict(id='default', name='Steve', role='Operador estratégico', department='Direção'),
            dict(id='product-engineer', name='Product Engineer', role='Engenharia', department='Produto')]


class OfficeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name)
        (self.home / 'cron').mkdir()
        (self.home / 'profiles' / 'product-engineer' / 'cron').mkdir(parents=True)
        (self.home / 'profiles' / 'marina').mkdir()
        self.calls = []
        self.pid = 32101
        self.alive_patch = patch('backend.office_view.os.kill', return_value=None)
        self.alive = self.alive_patch.start()
        self.addCleanup(self.alive_patch.stop)
        self.state()
        jobs = {'jobs': [{'id': 'x', 'enabled': True, 'state': 'scheduled', 'prompt': 'PRIVATE_PROMPT',
                          'name': 'PRIVATE_NAME', 'deliver': 'whatsapp:PRIVATE_PHONE', 'last_error': 'PRIVATE_ERROR',
                          'last_run_at': '2026-10-01T09:00:00+00:00', 'next_run_at': '2026-12-01T09:00:00+00:00'}]}
        (self.home / 'cron' / 'jobs.json').write_text(json.dumps(jobs))
        (self.home / 'profiles' / 'product-engineer' / 'cron' / 'jobs.json').write_text('{"jobs":[]}')

    def tearDown(self):
        self.temp.cleanup()

    def state(self, **values):
        import time
        state = dict(pid=self.pid, hermes_home=str(self.home), updated_at=iso(time.time()), gateway_state='running',
                     served_profiles=['default', 'product-engineer', 'marina'], active_agents=100, argv=['PRIVATE_ARG'])
        state.update(values)
        (self.home / 'gateway_state.json').write_text(json.dumps(state))

    def query(self, home, profile, pid, timeout):
        self.calls.append((home, profile, pid, timeout))
        units = [{'kind': 'chat', 'session': 'agent:main:whatsapp:PRIVATE_PHONE', 'elapsed_s': 3,
                  'goal': 'PRIVATE_GOAL', 'current_tool': 'PRIVATE_TOOL'}] if profile == 'default' else []
        return dict(profile=profile, pid=pid, active_agents=len(units), active_work=units)

    def test_live_scope_metadata_projection_and_cache(self):
        files = {str(p): p.read_bytes() for p in self.home.rglob('*') if p.is_file()}
        view = OfficeView(self.home, PROFILES, query=self.query)
        data = view.snapshot()
        self.assertEqual([p['id'] for p in data['profiles']], ['default', 'product-engineer'])
        self.assertEqual([p['status'] for p in data['profiles']], ['working', 'idle'])
        self.assertEqual(data['summary']['active_work_count'], 1)
        self.assertEqual(data['freshness'], 'fresh')
        self.assertEqual(data['profiles'][0]['routines']['total'], 1)
        self.assertEqual(data['profiles'][1]['routines']['total'], 0)
        self.assertEqual(data['profiles'][0]['last_activity_at'], '2026-10-01T09:00:00+00:00')
        self.assertNotIn('PRIVATE_', json.dumps(data))
        self.assertNotIn('marina', json.dumps(data))
        self.assertNotIn(str(self.home), json.dumps(data))
        self.assertTrue(all(0 < c[3] <= .45 for c in self.calls))
        data['profiles'][0]['status'] = 'corrupt'
        self.assertEqual(view.snapshot()['profiles'][0]['status'], 'working')
        self.assertEqual(len(self.calls), 2)
        self.alive.assert_called_once_with(self.pid, 0)
        self.assertEqual(files, {str(p): p.read_bytes() for p in self.home.rglob('*') if p.is_file()})

    def test_stale_dead_foreign_and_unserved_never_claim_idle(self):
        for state in [dict(updated_at='2000-01-01T00:00:00+00:00'), dict(hermes_home='/other'),
                      dict(served_profiles=[]), dict(pid=1)]:
            self.state(**state)
            data = OfficeView(self.home, PROFILES, query=self.query).snapshot()
            self.assertTrue(all(p['status'] == 'unknown' for p in data['profiles']))
            self.assertIsNone(data['summary']['active_work_count'])
        self.assertEqual(self.calls, [])
        self.state()
        with patch('backend.office_view.os.kill', side_effect=ProcessLookupError):
            self.assertEqual(OfficeView(self.home, PROFILES, query=self.query).snapshot()['freshness'], 'unknown')
        self.assertEqual(self.calls, [])

    def test_scope_mismatch_malformed_or_timeout_is_unknown(self):
        valid = dict(profile='default', pid=self.pid, active_agents=0, active_work=[])
        for answer in [None, valid | {'profile': 'marina'}, valid | {'pid': 2}, valid | {'active_agents': 1},
                       valid | {'active_agents': 1, 'active_work': [{'kind': 'chat', 'session': 'agent:marina:private'}]},
                       valid | {'active_agents': 1, 'active_work': [{'kind': 'shell'}]}]:
            data = OfficeView(self.home, PROFILES[:1], query=lambda *_: answer).snapshot()
            self.assertEqual(data['freshness'], 'unknown')
            self.assertEqual(data['profiles'][0]['status'], 'unknown')
            self.assertIsNone(data['profiles'][0]['active_work_count'])

    def test_symlink_store_and_profile_do_not_escape(self):
        home = self.home / 'profiles' / 'product-engineer'
        (home / 'cron' / 'jobs.json').unlink()
        (home / 'cron' / 'jobs.json').symlink_to(self.home / 'cron' / 'jobs.json')
        view = OfficeView(self.home, PROFILES, query=self.query)
        self.assertFalse(view.snapshot()['profiles'][1]['routines']['available'])
        (home / 'cron' / 'jobs.json').unlink()
        (home / 'cron').rmdir()
        home.rmdir()
        home.symlink_to(self.home / 'profiles' / 'marina', target_is_directory=True)
        self.calls.clear()
        data = OfficeView(self.home, PROFILES, query=self.query).snapshot()
        self.assertEqual(data['profiles'][1]['status'], 'unknown')
        self.assertEqual(len(self.calls), 1)

    def test_private_allowlist_validation_and_no_discovery_fallback(self):
        self.assertEqual(OfficeView(self.home, [], query=self.query).snapshot()['profiles'], [])
        for entries in [[PROFILES[0], PROFILES[0]], [PROFILES[0] | {'id': '../marina'}],
                        [PROFILES[0] | {'home': '/other'}], [PROFILES[0] | {'name': 'bad\nlabel'}]]:
            with self.assertRaises(ValueError):
                profiles_config(entries)

    def test_broker_operation_bound_and_extra_fields_rejected(self):
        broker = ControlBroker([dict(organization_id=ORG_A, agent_id=AGENT_A, hermes_home=str(self.home),
                                     office_profiles=PROFILES)], ':memory:')
        try:
            broker.offices[(ORG_A, AGENT_A)].query = self.query
            self.assertEqual(len(broker.request('office', ORG_A, AGENT_A)['profiles']), 2)
            for org, agent, kwargs in [(ORG_B, AGENT_A, {}), (ORG_A, AGENT_B, {}), (ORG_A, AGENT_A, {'profile': 'marina'})]:
                with self.assertRaises(BrokerError):
                    broker.request('office', org, agent, **kwargs)
        finally:
            broker.audit.close()


class OfficeApiTests(unittest.TestCase):
    headers = fixtures.PlatformTests.headers
    upstream = fixtures.PlatformTests.upstream
    tearDown = fixtures.PlatformTests.tearDown

    def setUp(self):
        fixtures.PlatformTests.setUp(self)
        self.office_calls = []
        class Operations:
            def request(inner, name, org, agent, **kwargs):
                self.office_calls.append((name, org, agent, kwargs))
                return {'source': 'hermes-server', 'read_only': True, 'profiles': [], 'capabilities': {'chat': False, 'run': False}}
        self.client.close()
        self.client = TestClient(create_app(settings=self.settings, gateway=self.gateway, bindings=self.bindings, operations=Operations()),
                                 base_url='http://127.0.0.1:4187')

    def test_office_auth_membership_and_same_origin_precede_broker(self):
        path = f'/api/agents/{AGENT_A}/office'
        for headers, org, status in [({}, ORG_A, 403), ({'X-Doers-Client': 'panel'}, ORG_A, 401),
                                     (self.headers(), ORG_B, 404), (self.headers(), None, 400)]:
            self.assertEqual(self.client.get(path, params={'organization_id': org} if org else {}, headers=headers).status_code, status)
        self.assertEqual(self.office_calls, [])
        response = self.client.get(path, params={'organization_id': ORG_A}, headers=self.headers())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.office_calls, [('office', ORG_A, AGENT_A, {})])
        self.assertEqual(response.json()['organization_id'], ORG_A)
        self.assertEqual(response.json()['role'], 'viewer')
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertFalse(response.json()['capabilities']['chat'])
        self.revoked = True
        self.assertEqual(self.client.get(path, params={'organization_id': ORG_A}, headers=self.headers()).status_code, 404)
        self.assertEqual(len(self.office_calls), 1)


if __name__ == '__main__':
    unittest.main()
