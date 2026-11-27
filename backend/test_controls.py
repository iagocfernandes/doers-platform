"""Isolated mutations: no real Hermes home, scheduler, messages, or network."""
import contextlib
import copy
import json
import os
from pathlib import Path
import tempfile
import unittest
from uuid import uuid4
from unittest.mock import patch

from fastapi.testclient import TestClient
from backend.broker import ControlBroker, NativeCron
from backend.operations import BrokerError, validate_change
from backend.processes import process_payload
from backend.test_platform import PlatformTests, ORG_A, AGENT_A, USER_A
from backend.app import create_app


class FixtureNative:
    def __init__(self, home):
        self.home, self.calls = home.resolve(), 0
    @contextlib.contextmanager
    def locked(self, home):
        assert home == self.home
        yield
    def mutate(self, job_id, change):
        self.calls += 1
        path = self.home / 'cron/jobs.json'
        data = json.loads(path.read_text())
        job = next(j for j in data['jobs'] if j['id'] == job_id)
        if 'enabled' in change:
            job.update(enabled=change['enabled'], state='scheduled' if change['enabled'] else 'paused')
        if 'name' in change:
            job['name'] = change['name'].strip()
        if 'schedule' in change:
            job.update(schedule={'kind': 'cron', 'expr': change['schedule']['expression']}, timezone=change['schedule']['timezone'])
        path.write_text(json.dumps(data))


class BrokerTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name)
        (self.home/'cron').mkdir()
        (self.home/'cron/jobs.json').write_text(json.dumps({'jobs': [{'id': 'abc-123', 'name': 'Daily', 'enabled': True,
            'state': 'scheduled', 'schedule': {'kind': 'cron', 'expr': '0 8 * * *'}, 'prompt': 'PRIVATE_PROMPT'}]}))
        self.native = FixtureNative(self.home)
        self.broker = ControlBroker([{'organization_id': ORG_A, 'agent_id': AGENT_A, 'hermes_home': str(self.home)}], ':memory:', self.native)
    def tearDown(self):
        self.broker.audit.close()
        self.temp.cleanup()
    def change(self, **values):
        return dict(revision=self.broker.request('snapshot', ORG_A, AGENT_A)['routines'][0]['revision'], idempotency_key=str(uuid4()), **values)
    def mutate(self, change):
        return self.broker.request('mutate', ORG_A, AGENT_A, job_id='abc-123', actor_id=USER_A, change=change)
    def test_pause_readback_replay_and_private_audit(self):
        change = self.change(enabled=False)
        data = self.mutate(change)
        self.assertFalse(data['routines'][0]['enabled'])
        self.assertNotIn('PRIVATE_', json.dumps(data))
        self.assertFalse(data['command']['replayed'])
        self.assertTrue(self.mutate(change)['command']['replayed'])
        self.assertEqual(self.native.calls, 1)
        row = self.broker.audit.execute('SELECT actor,organization,agent,job,before_json,after_json,status FROM commands').fetchone()
        self.assertEqual(row[:4], (USER_A, ORG_A, AGENT_A, 'abc-123'))
        self.assertEqual(row[-1], 'done')
        self.assertNotIn('PRIVATE_', str(row))
    def test_stale_revision_and_idempotency_conflict(self):
        old = self.change(enabled=False)
        self.mutate(self.change(name='Changed'))
        with self.assertRaises(BrokerError) as error:
            self.mutate(old)
        self.assertEqual(error.exception.code, 'stale_revision')
        change = self.change(enabled=False)
        self.mutate(change)
        with self.assertRaises(BrokerError) as error:
            self.mutate(change | {'enabled': True})
        self.assertEqual(error.exception.code, 'idempotency_conflict')
        self.assertEqual(self.native.calls, 2)
    def test_edit_schedule_and_reject_mixed_lifecycle(self):
        data = self.mutate(self.change(name='New name', schedule={'expression': '0 9 * * 1-5', 'timezone': 'UTC'}))
        self.assertEqual(data['routines'][0]['name'], 'New name')
        self.assertEqual(data['routines'][0]['schedule']['timezone'], 'UTC')
        with self.assertRaises(ValueError):
            validate_change(self.change(enabled=True, name='Mixed'))
    def test_scope_unsupported_operation_and_job_path_rejected(self):
        for operation in ('run', 'shell', 'delete'):
            with self.assertRaises(BrokerError):
                self.broker.request(operation, ORG_A, AGENT_A)
        with self.assertRaises(BrokerError):
            self.broker.request('snapshot', str(uuid4()), AGENT_A)
        with self.assertRaises(BrokerError):
            self.broker.request('mutate', ORG_A, AGENT_A, job_id='../jobs.json', actor_id=USER_A, change=self.change(enabled=False))
        self.assertEqual(self.native.calls, 0)
    def test_processes_sections_frontmatter_secrets_and_symlink(self):
        root = self.home/'skills'
        (root/'first').mkdir(parents=True)
        (root/'first/SKILL.md').write_text('---\nname: First\ndescription: Daily process\nenv:\n  SECRET: PRIVATE_FRONTMATTER\n---\n# Purpose\nDo the useful thing.\n## Steps\n1. Check status.\napi_key=PRIVATE_BODY\n')
        (root/'escape').symlink_to(self.home/'cron', target_is_directory=True)
        (root/'second').mkdir()
        (root/'second/SKILL.md').symlink_to(root/'first/SKILL.md')
        (self.home/'config.yaml').write_text('skills:\n  disabled: [First]\n')
        data = process_payload(self.home)
        self.assertEqual(len(data['processes']), 1)
        self.assertFalse(data['processes'][0]['enabled'])
        self.assertEqual(data['processes'][0]['sections'][0]['title'], 'Purpose')
        self.assertNotIn('PRIVATE_', json.dumps(data))
        self.assertFalse(data['capabilities']['toggle'])
    def test_runtime_recent_channels_only(self):
        from datetime import datetime, timezone
        # The test runner can itself be PID 1 in Docker. Use a deterministic
        # gateway PID and stub only its liveness probe, retaining production's
        # PID > 1, home, freshness and connected-state checks.
        gateway_pid = 32101
        state = {'hermes_home': str(self.home), 'pid': gateway_pid, 'updated_at': datetime.now(timezone.utc).isoformat(),
                 'platforms': {'whatsapp': {'state': 'connected', 'private': 'PRIVATE_PHONE'}}}
        (self.home/'gateway_state.json').write_text(json.dumps(state))
        with patch('backend.broker.os.kill', return_value=None) as probe:
            data = self.broker.request('runtime', ORG_A, AGENT_A)
            probe.assert_called_once_with(gateway_pid, 0)
            self.assertEqual(data['connections'][1]['status'], 'observed')
            self.assertNotIn('PRIVATE_', json.dumps(data))
            state['updated_at'] = '2000-01-01T00:00:00+00:00'
            (self.home/'gateway_state.json').write_text(json.dumps(state))
            self.assertEqual(self.broker.request('runtime', ORG_A, AGENT_A)['connections'][1]['status'], 'unknown')
        state['updated_at'] = datetime.now(timezone.utc).isoformat()
        (self.home/'gateway_state.json').write_text(json.dumps(state))
        with patch('backend.broker.os.kill', side_effect=ProcessLookupError):
            self.assertEqual(self.broker.request('runtime', ORG_A, AGENT_A)['connections'][1]['status'], 'unknown')
        state['pid'] = 1
        (self.home/'gateway_state.json').write_text(json.dumps(state))
        with patch('backend.broker.os.kill', return_value=None) as probe:
            self.assertEqual(self.broker.request('runtime', ORG_A, AGENT_A)['connections'][1]['status'], 'unknown')
            probe.assert_not_called()
    def test_noop_enable_does_not_reschedule(self):
        data = self.mutate(self.change(enabled=True))
        self.assertTrue(data['routines'][0]['enabled'])
        self.assertEqual(self.native.calls, 0)

    def test_corrupt_process_does_not_hide_valid_process(self):
        root = self.home/'skills'
        (root/'good').mkdir(parents=True)
        (root/'broken').mkdir()
        (root/'good/SKILL.md').write_text('# Good\nUseful steps.')
        (root/'broken/SKILL.md').write_text('---\nname: [broken\n---\nNo.')
        (self.home/'config.yaml').write_text('skills: [broken')
        data = process_payload(self.home)
        self.assertEqual(len(data['processes']), 1)
        self.assertEqual(data['omitted'], 1)
        self.assertIsNone(data['processes'][0]['enabled'])

    def test_incomplete_audit_prevents_second_native_call(self):
        change = self.change(enabled=False)
        def fail(job_id, values):
            self.native.calls += 1
            raise RuntimeError('Simulated process crash')
        with patch.object(self.native, 'mutate', side_effect=fail):
            with self.assertRaises(RuntimeError):
                self.mutate(change)
        with self.assertRaises(BrokerError) as error:
            self.mutate(change)
        self.assertEqual(error.exception.code, 'pending_command')
        self.assertEqual(self.native.calls, 1)

    def test_native_lock_rejects_timeout_and_open_failure(self):
        from types import SimpleNamespace
        @contextlib.contextmanager
        def lock():
            fake._acquire_flock(None, 30)
            yield
        fake = SimpleNamespace(_acquire_flock=lambda fd, timeout: False, _jobs_lock=lock, use_cron_store=lambda _: contextlib.nullcontext())
        native = object.__new__(NativeCron)
        native.jobs = fake
        with self.assertRaises(BrokerError):
            with native.locked(self.home):
                self.fail('Cannot enter without OS lock')
        fake._jobs_lock = contextlib.nullcontext
        with self.assertRaises(BrokerError):
            with native.locked(self.home):
                self.fail('Cannot enter if native swallowed open error')


class ControlsHTTPTests(unittest.TestCase):
    """Reuse tenant Auth fixture; never invoke a production operation."""
    def setUp(self):
        PlatformTests.setUp(self)
        self.operator = True
        self.ops = type('Ops', (), {'request': lambda _self, *args, **kwargs: {'routines': [{'id': 'test', 'capabilities': {'toggle': True, 'edit': True, 'run': False}}], 'capabilities': {'toggle': True}}})()
        self.client.close()
        self.client = TestClient(create_app(settings=self.settings, gateway=self.gateway, bindings=self.bindings, operations=self.ops), base_url='http://127.0.0.1:4187')
    def upstream(self, request):
        response = PlatformTests.upstream(self, request)
        if request.url.path == '/rest/v1/memberships' and self.operator:
            return __import__('httpx').Response(200, json=[dict(row, role='operator') for row in response.json()])
        return response
    headers = PlatformTests.headers
    tearDown = PlatformTests.tearDown

    def mutation_headers(self):
        return dict(self.headers(), Origin='http://127.0.0.1:4187')
    def test_mutation_owner_validation_and_viewer_denied(self):
        path = f'/api/agents/{AGENT_A}/routines/test?organization_id={ORG_A}'
        body = {'enabled': False, 'revision': 'a'*64, 'idempotency_key': str(uuid4())}
        with patch.object(self.ops, 'request', wraps=self.ops.request) as call:
            response = self.client.patch(path, headers=self.mutation_headers(), json=body)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(call.call_args.args[0], 'mutate')
            self.operator = False
            response = self.client.patch(path, headers=self.mutation_headers(), json=body)
            self.assertEqual(response.status_code, 403)
            self.assertEqual(call.call_count, 1)
    def test_create_is_scoped_and_requires_operator(self):
        path = f'/api/agents/{AGENT_A}/routines?organization_id={ORG_A}&profile_id=default'
        body = {'name': 'Conferir cron', 'idempotency_key': str(uuid4()),
                'schedule': {'expression': '0 9 1 1 *', 'timezone': 'America/Sao_Paulo'}}
        with patch.object(self.ops, 'request', wraps=self.ops.request) as call:
            response = self.client.post(path, headers=self.mutation_headers(), json=body)
            self.assertEqual(response.status_code, 201, response.text)
            self.assertEqual(call.call_args.args, ('routine_create', ORG_A, AGENT_A))
            self.assertEqual(call.call_args.kwargs, {'profile_id': 'default', 'body': body, 'actor_id': USER_A})
            self.operator = False
            self.assertEqual(self.client.post(path, headers=self.mutation_headers(), json=body).status_code, 403)
            self.assertEqual(call.call_count, 1)

    def test_mutation_same_origin_json_and_unknown_fields(self):
        path = f'/api/agents/{AGENT_A}/routines/test?organization_id={ORG_A}'
        body = {'enabled': False, 'revision': 'a'*64, 'idempotency_key': str(uuid4())}
        self.assertEqual(self.client.patch(path, headers=self.headers(), json=body).status_code, 400)
        self.assertEqual(self.client.patch(path, headers=dict(self.headers(), Origin='https://evil.test'), json=body).status_code, 403)
        self.assertEqual(self.client.patch(path, headers=self.mutation_headers(), json=body | {'prompt': 'bad'}).status_code, 400)
        self.assertEqual(self.client.patch(path, headers=self.mutation_headers(), content='x').status_code, 400)

    def test_gustavo_policy_rejects_direct_panel_writes_before_any_broker_call(self):
        scope = f'?organization_id={ORG_A}'
        routine = {'enabled': False, 'revision': 'a'*64, 'idempotency_key': str(uuid4())}
        profile = {'revision': 'a'*64, 'idempotency_key': str(uuid4()), 'mode': 'steve_only'}
        headers = self.mutation_headers()
        with patch('backend.app.GUSTAVO_ORGANIZATION_ID', ORG_A), patch.object(self.ops, 'request', wraps=self.ops.request) as call:
            # The authorized roster remains available, but Hermes-backed reads
            # and every direct command are denied before a broker call.
            self.assertEqual(self.client.get('/api/agents' + scope, headers=self.headers()).status_code, 200)
            before = call.call_count
            for response in (
                self.client.get(f'/api/agents/{AGENT_A}/routines{scope}', headers=self.headers()),
                self.client.get(f'/api/agents/{AGENT_A}/office/computer/frame{scope}&profile_id=default', headers=self.headers()),
            ):
                self.assertEqual(response.status_code, 403, response.text)
                self.assertEqual(response.json()['detail']['code'], 'organization_read_only')
            self.assertEqual(call.call_count, before)
            for response in (
                self.client.patch(f'/api/agents/{AGENT_A}/routines/test{scope}', headers=headers, json=routine),
                self.client.post(f'/api/agents/{AGENT_A}/profiles/visibility{scope}', headers=headers, json=profile),
                self.client.post(f'/api/agents/{AGENT_A}/office/conversations{scope}', headers=headers, json={}),
                self.client.post(f'/api/agents/{AGENT_A}/office/computer/input{scope}&profile_id=default', headers=headers, json={}),
            ):
                self.assertEqual(response.status_code, 403, response.text)
                self.assertEqual(response.json()['detail']['code'], 'organization_read_only')
            self.assertEqual(call.call_count, before)
    def test_viewer_capabilities_and_revoked_reads(self):
        self.operator = False
        response = self.client.get(f'/api/agents/{AGENT_A}/routines?organization_id={ORG_A}', headers=self.headers())
        self.assertFalse(response.json()['routines'][0]['capabilities']['toggle'])
        self.revoked = True
        with patch.object(self.ops, 'request', wraps=self.ops.request) as call:
            self.assertEqual(self.client.get(f'/api/agents/{AGENT_A}/processes?organization_id={ORG_A}', headers=self.headers()).status_code, 404)
            call.assert_not_called()

if __name__ == '__main__':
    unittest.main()
