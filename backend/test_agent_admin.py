"""Agent administration: memory add/remove, routine create/remove, process activation.

Isolated fixtures only: no Hermes runtime, scheduler, gateway, messages or network.
"""
import contextlib
import json
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import yaml
from fastapi.testclient import TestClient

from backend.agent_admin import (native_cron_create, native_cron_remove, skills_revision, toggled_skills,
                                 validate_routine_create)
from backend.app import create_app
from backend.broker import ControlBroker
from backend.memory_view import DELIMITER, MemoryError, MemoryView, _native_write, native_memory_capabilities
from backend.operations import BrokerError
from backend.test_controls import ControlsHTTPTests
from backend.test_platform import AGENT_A, ORG_A, ORG_B, USER_A

ALL = {'add': True, 'delete': True}


def key():
    return str(uuid4())


class FileMemoryWriter:
    """Simulates Hermes' locked writer on the fixture files."""
    def __init__(self):
        self.calls = []

    def __call__(self, home, action, section, text=None, node_id=None, current=None):
        self.calls.append((action, section, text, node_id))
        path = home / 'memories' / ('MEMORY.md' if section == 'memory' else 'USER.md')
        rows = [r.strip() for r in (path.read_text() if path.exists() else '').split(DELIMITER) if r.strip()]
        if action == 'add':
            rows.append(text)
        else:
            rows.remove(current)
        path.write_text(DELIMITER.join(rows))
        return {'ok': True}


class MemoryAdminTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name)
        (self.home / 'memories').mkdir()
        (self.home / 'memories/MEMORY.md').write_text('Prefere respostas curtas.' + DELIMITER + 'Projeto: Doers.')
        self.writer = FileMemoryWriter()

    def tearDown(self):
        self.temp.cleanup()

    def view(self, capabilities=ALL, writer=None):
        return MemoryView(self.home, native_writer=writer or self.writer, capabilities=capabilities)

    def test_capabilities_are_advertised_only_when_native_supports_them(self):
        self.assertEqual(MemoryView(self.home).snapshot(editable=True)['capabilities'], {'edit': True, 'add': False, 'delete': False})
        result = self.view().snapshot(editable=True)
        self.assertEqual(result['capabilities'], {'edit': True, 'add': True, 'delete': True})
        self.assertTrue(all(entry['removable'] for entry in result['entries']))
        self.assertFalse(self.view().snapshot()['capabilities']['add'])

    def test_add_to_each_section_with_readback(self):
        result = self.view().add('profile', '  Nome preferido: Iago.  ')
        self.assertIn(('profile', 'Nome preferido: Iago.'), [(e['section'], e['text']) for e in result['entries']])
        result = self.view().add('memory', 'Reunião semanal às segundas.')
        self.assertEqual([e['text'] for e in result['entries'] if e['section'] == 'memory'][-1], 'Reunião semanal às segundas.')

    def test_add_refuses_unsupported_duplicate_secret_delimiter_and_bad_section(self):
        cases = [(self.view(capabilities={}), 'memory', 'Novo', 'memory_unsupported'),
                 (self.view(), 'memory', 'Projeto: Doers.', 'memory_duplicate'),
                 (self.view(), 'memory', 'senha=abc123', 'memory_sensitive'),
                 (self.view(), 'memory', 'A' + DELIMITER + 'B', 'invalid_change'),
                 (self.view(), 'other', 'Texto', 'invalid_change'),
                 (self.view(), 'memory', '   ', 'invalid_change')]
        for view, section, text, code in cases:
            with self.subTest(code=code), self.assertRaises(MemoryError) as caught:
                view.add(section, text)
            self.assertEqual(caught.exception.code, code)
        self.assertEqual(self.writer.calls, [])

    def test_add_without_readback_is_rejected(self):
        with self.assertRaises(MemoryError) as caught:
            self.view(writer=lambda *a, **k: {'ok': True}).add('memory', 'Nunca gravado.')
        self.assertEqual(caught.exception.code, 'memory_rejected')

    def test_remove_by_fingerprint_and_stale_revision(self):
        entry = self.view().snapshot(editable=True)['entries'][0]
        result = self.view().remove(entry['id'], entry['revision'])
        self.assertEqual([e['text'] for e in result['entries']], ['Projeto: Doers.'])
        with self.assertRaises(MemoryError) as caught:
            self.view().remove(entry['id'], entry['revision'])
        self.assertEqual(caught.exception.status, 409)
        with self.assertRaises(MemoryError):
            self.view().remove(entry['id'], 'memory:memory:0:000000000000')

    def test_remove_one_of_two_identical_entries(self):
        (self.home / 'memories/MEMORY.md').write_text('Igual.' + DELIMITER + 'Igual.')
        entry = self.view().snapshot(editable=True)['entries'][0]
        self.assertEqual(len(self.view().remove(entry['id'], entry['revision'])['entries']), 1)

    def test_native_refusals_are_mapped(self):
        entry = self.view().snapshot(editable=True)['entries'][0]
        for message, code in [('entry not found', 'stale_revision'), ('duplicate entry', 'memory_duplicate'), ('limit', 'memory_rejected')]:
            with self.subTest(message=message), self.assertRaises(MemoryError) as caught:
                self.view(writer=lambda *a, **k: {'ok': False, 'message': message}).remove(entry['id'], entry['revision'])
            self.assertEqual(caught.exception.code, code)

    def test_native_adapter_prefers_learning_mutations_and_scopes_home(self):
        calls = []
        modules = {
            'hermes_constants': types.SimpleNamespace(get_hermes_home=lambda: self.home),
            'tools.memory_tool_store': types.SimpleNamespace(_scan_memory_content=lambda text: 'x' if text == 'bad' else None),
            'agent': types.SimpleNamespace(),
            'agent.learning_mutations': types.SimpleNamespace(
                add_node=lambda section, text: calls.append(('add', section, text)) or {'ok': True},
                remove_node=lambda node: calls.append(('remove', node)) or {'ok': True}),
        }
        modules['agent'].learning_mutations = modules['agent.learning_mutations']
        with patch.dict(sys.modules, modules):
            self.assertEqual(native_memory_capabilities(), ALL)
            self.assertTrue(_native_write(self.home, 'add', 'profile', text='ok')['ok'])
            self.assertTrue(_native_write(self.home, 'remove', 'memory', node_id='n1', current='x')['ok'])
            with self.assertRaises(MemoryError):
                _native_write(self.home, 'add', 'memory', text='bad')
            with self.assertRaises(MemoryError):
                _native_write(self.home / 'other', 'add', 'memory', text='ok')
        self.assertEqual(calls, [('add', 'profile', 'ok'), ('remove', 'n1')])

    def test_native_adapter_falls_back_to_memory_store_with_user_target(self):
        calls = []
        class Store:
            def load_from_disk(self):
                calls.append('load')
            def add(self, target, content):
                calls.append(('add', target, content)); return json.dumps({'success': True})
            def remove(self, target, old_text):
                calls.append(('remove', target, old_text)); return {'success': False, 'error': 'No entry matched'}
        modules = {
            'hermes_constants': types.SimpleNamespace(get_hermes_home=lambda: self.home),
            'tools.memory_tool_store': types.SimpleNamespace(_scan_memory_content=lambda text: None, MemoryStore=Store),
            'agent': types.SimpleNamespace(),
            'agent.learning_mutations': types.SimpleNamespace(edit_node=lambda *a: None),
        }
        modules['agent'].learning_mutations = modules['agent.learning_mutations']
        with patch.dict(sys.modules, modules):
            self.assertEqual(native_memory_capabilities(), ALL)
            self.assertTrue(_native_write(self.home, 'add', 'profile', text='Nome: Iago')['ok'])
            self.assertFalse(_native_write(self.home, 'remove', 'memory', node_id='n', current='Old')['ok'])
        self.assertEqual(calls, ['load', ('add', 'user', 'Nome: Iago'), 'load', ('remove', 'memory', 'Old')])

    def test_capabilities_probe_without_hermes_is_closed(self):
        with patch.dict(sys.modules, {'agent': None, 'agent.learning_mutations': None, 'tools': None,
                                      'tools.memory_tool_store': None, 'tools.memory_tool': None}):
            self.assertEqual(native_memory_capabilities(), {'add': False, 'delete': False})


class FixtureCron:
    def __init__(self, home):
        self.home, self.created, self.removed = home.resolve(), [], []

    @contextlib.contextmanager
    def locked(self, home):
        assert home == self.home
        yield

    def _rw(self, change):
        path = self.home / 'cron/jobs.json'
        data = json.loads(path.read_text()) if path.exists() else {'jobs': []}
        result = change(data['jobs'])
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(data))
        return result

    def create(self, spec):
        job_id = 'job-' + str(len(self.created) + 1)
        self.created.append(spec)
        self._rw(lambda jobs: jobs.append({'id': job_id, 'name': spec['name'].strip(), 'enabled': True, 'state': 'scheduled',
                                           'schedule': {'kind': 'cron', 'expr': spec['schedule']['expression']},
                                           'timezone': spec['schedule']['timezone'], 'prompt': spec['prompt'],
                                           'skills': spec['skills'], 'deliver': 'local'}))
        return job_id

    def remove(self, job_id):
        self.removed.append(job_id)
        self._rw(lambda jobs: jobs.__setitem__(slice(None), [j for j in jobs if j['id'] != job_id]))


class FixtureSkillConfig:
    def __init__(self, home):
        self.path, self.writes = home / 'config.yaml', 0

    def read(self):
        return yaml.safe_load(self.path.read_text()) or {}

    def write(self, config):
        self.writes += 1
        self.path.write_text(yaml.safe_dump(config))


def skill(home, directory, name):
    path = home / 'skills' / directory
    path.mkdir(parents=True)
    (path / 'SKILL.md').write_text(f'---\nname: {name}\ndescription: Processo {name}\n---\n# Passos\nFaça.')


class BrokerAdminTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.home = Path(self.temp.name).resolve()
        (self.home / 'cron').mkdir()
        (self.home / 'cron/jobs.json').write_text(json.dumps({'jobs': [{'id': 'abc-123', 'name': 'Daily', 'enabled': True,
            'state': 'scheduled', 'schedule': {'kind': 'cron', 'expr': '0 8 * * *'}, 'prompt': 'PRIVATE_PROMPT'}]}))
        (self.home / 'memories').mkdir()
        (self.home / 'memories/MEMORY.md').write_text('Prefere respostas curtas.')
        (self.home / 'config.yaml').write_text(yaml.safe_dump({'model': {'default': 'x'}, 'skills': {'disabled': ['legacy'], 'platform_disabled': {'whatsapp': ['research']}}}))
        skill(self.home, 'research', 'research')
        skill(self.home, 'ops/report', 'report')
        skill(self.home, 'i-have-adhd', 'i-have-adhd')
        self.cron, self.skills = FixtureCron(self.home), FixtureSkillConfig(self.home)
        self.broker = ControlBroker([{'organization_id': ORG_A, 'agent_id': AGENT_A, 'hermes_home': str(self.home)}],
                                    ':memory:', self.cron, skill_config=self.skills)
        self.broker.memory_native = ALL
        self.writer = FileMemoryWriter()
        patcher = patch('backend.memory_view._native_write', self.writer)
        patcher.start()
        self.addCleanup(patcher.stop)

    def tearDown(self):
        self.broker.audit.close()
        self.temp.cleanup()

    def call(self, operation, **kwargs):
        return self.broker.request(operation, ORG_A, AGENT_A, **kwargs)

    def routine(self, **values):
        return dict(dict(name='Resumo diário', prompt='Resuma as tarefas abertas.\nUse tópicos.',
                         schedule={'expression': '0 9 * * 1-5', 'timezone': 'America/Sao_Paulo'}, skills=['report'],
                         idempotency_key=key()), **values)

    def audit_text(self):
        return json.dumps(self.broker.audit.execute('SELECT * FROM commands').fetchall())

    # Memory -----------------------------------------------------------------
    def test_memory_add_replay_conflict_and_private_audit(self):
        change = {'section': 'profile', 'text': 'Nome preferido: Iago.', 'idempotency_key': key()}
        result = self.call('memory_add', actor_id=USER_A, change=change)
        self.assertFalse(result['command']['replayed'])
        self.assertIn('Nome preferido: Iago.', [e['text'] for e in result['entries']])
        self.assertTrue(self.call('memory_add', actor_id=USER_A, change=change)['command']['replayed'])
        self.assertEqual(len(self.writer.calls), 1)
        with self.assertRaises(BrokerError) as caught:
            self.call('memory_add', actor_id=USER_A, change=dict(change, text='Outro'))
        self.assertEqual(caught.exception.code, 'idempotency_conflict')
        self.assertNotIn('Iago', self.audit_text())

    def test_memory_remove_and_refusal_is_recorded_not_pending(self):
        entry = self.call('memory')['entries'][0]
        change = {'revision': entry['id'], 'idempotency_key': key()}
        self.assertEqual(self.call('memory_remove', node_id=entry['id'], actor_id=USER_A, change=change)['entries'], [])
        stale = {'revision': entry['id'], 'idempotency_key': key()}
        with self.assertRaises(Exception):
            self.call('memory_remove', node_id=entry['id'], actor_id=USER_A, change=stale)
        status = self.broker.audit.execute('SELECT status FROM commands WHERE key=?', (stale['idempotency_key'],)).fetchone()
        self.assertEqual(status, ('rejected',))

    def test_memory_invalid_bodies_never_reach_writer(self):
        entry = self.call('memory')['entries'][0]
        bad = [('memory_add', {'actor_id': USER_A, 'change': {'section': 'x', 'text': 'a', 'idempotency_key': key()}}),
               ('memory_add', {'actor_id': USER_A, 'change': {'section': 'memory', 'text': 'a', 'idempotency_key': 'nope'}}),
               ('memory_add', {'actor_id': 'nope', 'change': {'section': 'memory', 'text': 'a', 'idempotency_key': key()}}),
               ('memory_remove', {'node_id': entry['id'], 'actor_id': USER_A, 'change': {'revision': 'other', 'idempotency_key': key()}}),
               ('memory_remove', {'node_id': '../x', 'actor_id': USER_A, 'change': {'revision': '../x', 'idempotency_key': key()}})]
        for operation, kwargs in bad:
            with self.subTest(kwargs=kwargs), self.assertRaises(BrokerError):
                self.call(operation, **kwargs)
        self.assertEqual(self.writer.calls, [])

    # Routines ---------------------------------------------------------------
    def test_routine_create_readback_replay_and_prompt_never_in_audit_or_snapshot(self):
        change = self.routine()
        result = self.call('routine_create', actor_id=USER_A, change=change)
        created = next(r for r in result['routines'] if r['id'] == result['command']['routine_id'])
        self.assertEqual((created['name'], created['schedule']['expression'], created['schedule']['timezone'], created['skills'], created['destination_kind']),
                         ('Resumo diário', '0 9 * * 1-5', 'America/Sao_Paulo', ['report'], 'local'))
        self.assertNotIn('Resuma', json.dumps(result))
        self.assertNotIn('Resuma', self.audit_text())
        self.assertTrue(self.call('routine_create', actor_id=USER_A, change=change)['command']['replayed'])
        self.assertEqual(len(self.cron.created), 1)

    def test_routine_create_refuses_unknown_disabled_secret_and_bad_schedule(self):
        cases = [self.routine(skills=['missing']), self.routine(skills=['legacy']), self.routine(prompt='use api_key=sk-abcdefabcdefabcdef'),
                 self.routine(schedule={'expression': '0 9 * *', 'timezone': 'America/Sao_Paulo'}),
                 self.routine(schedule={'expression': '0 9 * * *', 'timezone': 'Mars/Base'}), self.routine(name='')]
        for change in cases:
            with self.subTest(change=change), self.assertRaises(BrokerError):
                self.call('routine_create', actor_id=USER_A, change=change)
        self.assertEqual(self.cron.created, [])

    def test_routine_remove_requires_current_revision(self):
        revision = self.call('snapshot')['routines'][0]['revision']
        with self.assertRaises(BrokerError) as caught:
            self.call('routine_remove', job_id='abc-123', actor_id=USER_A, change={'revision': 'f' * 64, 'idempotency_key': key()})
        self.assertEqual(caught.exception.code, 'stale_revision')
        result = self.call('routine_remove', job_id='abc-123', actor_id=USER_A, change={'revision': revision, 'idempotency_key': key()})
        self.assertEqual(result['routines'], [])
        self.assertEqual(self.cron.removed, ['abc-123'])
        with self.assertRaises(BrokerError) as caught:
            self.call('routine_remove', job_id='abc-123', actor_id=USER_A, change={'revision': revision, 'idempotency_key': key()})
        self.assertEqual(caught.exception.code, 'not_found')

    # Processes --------------------------------------------------------------
    def processes(self):
        return {p['name']: p for p in self.call('processes')['processes']}

    def test_process_toggle_changes_only_skills_disabled(self):
        report = self.processes()['report']
        self.assertTrue(report['capabilities']['toggle'])
        change = {'enabled': False, 'revision': report['revision'], 'idempotency_key': key()}
        result = self.call('process_activation', profile_id='default', process_id=report['id'], actor_id=USER_A, change=change)
        self.assertFalse(next(p for p in result['processes'] if p['name'] == 'report')['enabled'])
        config = yaml.safe_load((self.home / 'config.yaml').read_text())
        self.assertEqual(config['skills'], {'disabled': ['legacy', 'report'], 'platform_disabled': {'whatsapp': ['research']}})
        self.assertEqual(config['model'], {'default': 'x'})
        self.assertTrue(self.call('process_activation', profile_id='default', process_id=report['id'], actor_id=USER_A, change=change)['command']['replayed'])
        enable = {'enabled': True, 'revision': result['revision'], 'idempotency_key': key()}
        self.call('process_activation', profile_id='default', process_id=report['id'], actor_id=USER_A, change=enable)
        self.assertEqual(yaml.safe_load((self.home / 'config.yaml').read_text())['skills']['disabled'], ['legacy'])
        self.assertEqual(self.skills.writes, 2)

    def test_process_protected_stale_and_native_drift(self):
        rows = self.processes()
        self.assertFalse(rows['i-have-adhd']['capabilities']['toggle'])
        with self.assertRaises(BrokerError) as caught:
            self.call('process_activation', profile_id='default', process_id=rows['i-have-adhd']['id'], actor_id=USER_A,
                      change={'enabled': False, 'revision': rows['i-have-adhd']['revision'], 'idempotency_key': key()})
        self.assertEqual(caught.exception.code, 'process_protected')
        with self.assertRaises(BrokerError) as caught:
            self.call('process_activation', profile_id='default', process_id=rows['report']['id'], actor_id=USER_A,
                      change={'enabled': False, 'revision': 'e' * 64, 'idempotency_key': key()})
        self.assertEqual(caught.exception.code, 'stale_revision')
        with patch.object(self.skills, 'read', return_value={'skills': {'disabled': ['other']}}), self.assertRaises(BrokerError) as caught:
            self.call('process_activation', profile_id='default', process_id=rows['report']['id'], actor_id=USER_A,
                      change={'enabled': False, 'revision': rows['report']['revision'], 'idempotency_key': key()})
        self.assertEqual(caught.exception.code, 'stale_revision')
        self.assertEqual(self.skills.writes, 0)
        with self.assertRaises(BrokerError):
            self.call('process_activation', profile_id='default', process_id='0' * 24, actor_id=USER_A,
                      change={'enabled': False, 'revision': rows['report']['revision'], 'idempotency_key': key()})

    def test_profile_scope_wraps_every_write(self):
        profile = self.home / 'profiles' / 'alpha'
        (profile / 'memories').mkdir(parents=True)
        (profile / 'memories/MEMORY.md').write_text('Nota do alpha.')
        broker = ControlBroker([dict(organization_id=ORG_A, agent_id=AGENT_A, hermes_home=str(self.home),
                                     office_profiles=[dict(id='alpha', name='Alpha', role='R', department='D')])],
                               ':memory:', FixtureCron(profile), skill_config=self.skills)
        broker.memory_native = ALL
        scopes = []
        @contextlib.contextmanager
        def scope(key_, profile_id):
            scopes.append(profile_id)
            yield
        with patch.object(broker, 'profile_scope', side_effect=scope):
            result = broker.request('memory_add', ORG_A, AGENT_A, profile_id='alpha', actor_id=USER_A,
                                    change={'section': 'memory', 'text': 'Só do alpha.', 'idempotency_key': key()})
            broker.request('routine_create', ORG_A, AGENT_A, profile_id='alpha', actor_id=USER_A, change=self.routine(skills=[]))
        self.assertEqual(scopes, ['alpha', 'alpha'])
        self.assertEqual([e['text'] for e in result['entries']], ['Nota do alpha.', 'Só do alpha.'])
        self.assertEqual(self.call('memory')['entries'][0]['text'], 'Prefere respostas curtas.')
        self.assertTrue((profile / 'cron/jobs.json').exists())
        broker.audit.close()


class ProcessFixture(unittest.TestCase):
    def setup_processes(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        roots = {org: Path(temp.name).resolve() / org for org in (ORG_A, ORG_B)}
        self.root = self.active = roots[ORG_A]
        self.paths = {}
        self.writes = []
        profiles = [dict(id=p, name=p, role='R', department='D') for p in ('alpha', 'beta')]
        for org, root in roots.items():
            for profile in ('default', 'alpha', 'beta'):
                home = root if profile == 'default' else root / 'profiles' / profile
                skill(home, 'ops/report', 'report')
                path = self.paths[org, profile] = home / 'config.yaml'
                path.write_text('skills:\n  platform_disabled: {api_server: [report]}\n')
        self.before = self.files()
        self.broker = ControlBroker([dict(organization_id=org, agent_id=AGENT_A, hermes_home=str(root),
                                          office_profiles=profiles) for org, root in roots.items()], ':memory:')
        self.addCleanup(self.broker.audit.close)

        def override(home):
            old, self.active = self.active, home
            return old

        def write(path, config):
            self.writes.append(path)
            path.write_text(yaml.safe_dump(config))

        constants = types.SimpleNamespace(get_process_hermes_home=lambda: self.root,
                                          set_hermes_home_override=override, reset_hermes_home_override=override)
        self.native = types.SimpleNamespace(get_config_path=lambda: self.active / 'config.yaml',
            read_raw_config_readonly=lambda: yaml.safe_load(self.native.get_config_path().read_text()),
            atomic_config_replace=write)
        self.enterContext(patch.dict(sys.modules, {'hermes_constants': constants, 'hermes_cli.config': self.native}))

    def files(self):
        return {key: path.read_bytes() for key, path in self.paths.items()}


class ProcessIsolationTests(ProcessFixture):
    def setUp(self):
        self.setup_processes()

    def row(self, org=ORG_A, profile='alpha'):
        return self.broker.request('processes', org, AGENT_A, profile_id=profile)['processes'][0]

    def activate(self, row, org=ORG_A, profile='alpha', command=None, enabled=False):
        return self.broker.request('process_activation', org, AGENT_A, profile_id=profile,
            process_id=row['id'], actor_id=USER_A,
            change=dict(enabled=enabled, revision=row['revision'], idempotency_key=command or key()))

    def test_only_selected_home_changes_and_replay_is_scoped(self):
        row, command = self.row(), key()
        result = self.activate(row, command=command)
        self.assertEqual(result['profile_id'], 'alpha')
        self.assertFalse(result['processes'][0]['enabled'])
        self.assertEqual(result['processes'][0]['platform_restrictions'], ['api_server'])
        self.assertIs(self.active, self.root)
        replay = self.activate(row, command=command)
        self.assertTrue(replay['command']['replayed'])
        self.assertEqual(replay['profile_id'], 'alpha')
        for org, profile in ((ORG_A, 'beta'), (ORG_A, 'default'), (ORG_B, 'alpha')):
            self.root = self.active = self.paths[org, 'default'].parent
            with self.assertRaises(BrokerError) as caught:
                self.activate(row, org, profile, command)
            self.assertEqual(caught.exception.code, 'idempotency_conflict')
        self.assertEqual(self.writes, [self.paths[ORG_A, 'alpha']])
        self.assertEqual([k for k, data in self.files().items() if data != self.before[k]], [(ORG_A, 'alpha')])
        self.root = self.active = self.paths[ORG_A, 'default'].parent
        for target in self.paths:
            self.assertEqual(self.row(*target)['enabled'], target != (ORG_A, 'alpha'))
        self.activate(self.row(), enabled=True)
        self.assertTrue(all(self.row(*target)['enabled'] for target in self.paths))
        self.assertEqual(self.writes, [self.paths[ORG_A, 'alpha']] * 2)
        self.assertEqual(self.row()['platform_restrictions'], ['api_server'])

    def test_parallel_reads_required_by_process_page_confirm_profile(self):
        self.broker.memory_native = ALL
        for operation in ('snapshot', 'memory', 'processes', 'runtime'):
            with self.subTest(operation=operation):
                data = self.broker.request(operation, ORG_A, AGENT_A, profile_id='alpha')
                self.assertEqual(data['profile_id'], 'alpha')

    def test_native_path_changes_between_read_and_write(self):
        def read():
            config = yaml.safe_load(self.native.get_config_path().read_text())
            self.native.get_config_path = lambda: self.paths[ORG_A, 'beta']
            return config
        self.native.read_raw_config_readonly = read
        with self.assertRaises(BrokerError):
            self.activate(self.row())
        self.assertEqual(self.writes, [])

    def test_unregistered_profile_and_foreign_binding_rejected(self):
        for profile in ('', 'missing', '../default'):
            with self.assertRaises(BrokerError):
                self.activate(self.row(), profile=profile)
        with self.assertRaises(BrokerError):
            self.activate(self.row(), org=key())
        self.assertEqual(self.files(), self.before)

    def test_equal_yaml_does_not_make_revisions_interchangeable(self):
        for org, profile in ((ORG_A, 'beta'), (ORG_A, 'default'), (ORG_B, 'alpha')):
            with self.subTest(org=org, profile=profile):
                with self.assertRaises(BrokerError) as caught:
                    self.activate(self.row(org, profile))
                self.assertEqual(caught.exception.code, 'stale_revision')
        self.assertEqual(self.writes, [])

    def test_missing_profile_never_selects_root(self):
        with self.assertRaises(BrokerError):
            self.activate(self.row(profile='default'), profile=None)
        self.assertEqual(self.files(), self.before)

    def test_wrong_native_path_rejected_before_write_even_with_identical_yaml(self):
        self.native.get_config_path = lambda: self.paths[ORG_A, 'default']
        with self.assertRaises(BrokerError):
            self.activate(self.row())
        self.assertEqual(self.writes, [])
        self.assertEqual(self.files(), self.before)


class NativeHelpersTests(unittest.TestCase):
    def test_cron_create_uses_known_signature_and_fails_closed(self):
        calls = []
        def create_job(prompt, schedule, name=None, repeat=None, deliver=None, origin=None, skills=None):
            calls.append(dict(prompt=prompt, schedule=schedule, name=name, deliver=deliver, skills=skills))
            return {'id': 'n1'}
        jobs = types.SimpleNamespace(create_job=create_job, parse_schedule=lambda e: {'kind': 'cron', 'expr': e},
                                     update_job=lambda job_id, updates: calls.append((job_id, updates)),
                                     remove_job=lambda job_id: job_id == 'n1')
        spec = validate_routine_create(dict(name=' R ', prompt='P', schedule={'expression': '0 9 * * *', 'timezone': 'UTC'},
                                            skills=['a'], idempotency_key=key()))
        self.assertEqual(native_cron_create(jobs, spec), 'n1')
        self.assertEqual(calls, [dict(prompt='P', schedule='0 9 * * *', name='R', deliver='local', skills=['a']),
                                 ('n1', {'schedule': {'kind': 'cron', 'expr': '0 9 * * *'}, 'timezone': 'UTC'})])
        native_cron_remove(jobs, 'n1')
        with self.assertRaises(BrokerError):
            native_cron_remove(jobs, 'other')
        legacy = types.SimpleNamespace(create_job=lambda prompt, schedule, name=None: {'id': 'x'})
        with self.assertRaises(BrokerError) as caught:
            native_cron_create(legacy, spec)
        self.assertEqual(caught.exception.code, 'routine_unsupported')
        with self.assertRaises(BrokerError):
            native_cron_remove(types.SimpleNamespace(), 'n1')

    def test_toggled_skills_preserves_everything_else(self):
        config = {'skills': {'disabled': 'one', 'external_dirs': ['/x']}, 'other': 1}
        disabled = toggled_skills(config, 'two', 'cat/two', False)
        self.assertEqual(disabled, {'skills': {'disabled': ['one', 'two'], 'external_dirs': ['/x']}, 'other': 1})
        self.assertEqual(config['skills']['disabled'], 'one')
        self.assertEqual(toggled_skills({'skills': {'disabled': ['two', 'cat/two']}}, 'two', 'cat/two', True)['skills']['disabled'], [])
        self.assertEqual(toggled_skills({}, 'two', 'two', False)['skills'], {'disabled': ['two']})
        with self.assertRaises(BrokerError):
            toggled_skills({'skills': ['bad']}, 'two', 'two', False)
        self.assertNotEqual(skills_revision({'disabled': []}), skills_revision({'disabled': ['a']}))


class AdminHTTPTests(ControlsHTTPTests, ProcessFixture):
    """Edge validation, role enforcement and same-origin rules for every new route."""
    def setUp(self):
        super().setUp()
        self.ops = type('Ops', (), {'request': lambda _self, operation, *args, **kwargs: {
            'organization_id': args[0], 'agent_id': args[1], 'profile_id': kwargs.get('profile_id', 'default'),
            'operation': operation, 'entries': [{'id': 'm', 'editable': True, 'removable': True}],
            'processes': [{'id': 'p', 'capabilities': {'toggle': True}}],
            'routines': [{'id': 'test', 'capabilities': {'toggle': True, 'edit': True, 'run': False}}], 'capabilities': {'add': True, 'toggle': True}}})()
        self.client.close()
        self.client = TestClient(create_app(settings=self.settings, gateway=self.gateway, bindings=self.bindings, operations=self.ops),
                                 base_url='http://127.0.0.1:4187')

    def routes(self):
        node = 'memory:memory:0:abcdefabcdef'
        base = f'/api/agents/{AGENT_A}'
        query = f'?organization_id={ORG_A}&profile_id=alpha'
        return [
            (base + '/memory' + query, {'section': 'memory', 'text': 'Nova nota', 'idempotency_key': key()}, 'memory_add', {}),
            (base + f'/memory/{node}/remove' + query, {'revision': node, 'idempotency_key': key()}, 'memory_remove', {'node_id': node}),
            (base + '/routines' + query, dict(name='R', prompt='P', schedule={'expression': '0 9 * * *', 'timezone': 'UTC'}, skills=[], idempotency_key=key()), 'routine_create', {}),
            (base + '/routines/abc-123/remove' + query, {'revision': 'a' * 64, 'idempotency_key': key()}, 'routine_remove', {'job_id': 'abc-123'}),
            (base + '/processes/' + 'a' * 24 + '/activation' + query, {'enabled': False, 'revision': 'b' * 64, 'idempotency_key': key()}, 'process_activation', {'process_id': 'a' * 24}),
        ]

    def test_process_route_with_broker_and_explicit_profiles(self):
        self.setup_processes()
        base = f'/api/agents/{AGENT_A}/processes'
        legacy = base + f'?organization_id={ORG_A}'
        with patch.object(self.ops, 'request', side_effect=self.broker.request):
            for profile in ('alpha', 'default'):
                query = f'?organization_id={ORG_A}&profile_id={profile}'
                row = self.client.get(base + query, headers=self.headers()).json()['processes'][0]
                self.assertTrue(row['enabled'])
                response = self.client.post(base + '/' + row['id'] + '/activation' + query,
                    headers=self.mutation_headers(), json=dict(enabled=False, revision=row['revision'], idempotency_key=key()))
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()['profile_id'], profile)
                self.assertFalse(self.client.get(base + query, headers=self.headers()).json()['processes'][0]['enabled'])
                root = self.client.get(legacy, headers=self.headers()).json()
                self.assertEqual(root['profile_id'], 'default')
                self.assertEqual(root['processes'][0]['enabled'], profile != 'default')
        self.assertEqual(self.writes, [self.paths[ORG_A, p] for p in ('alpha', 'default')])

    def test_process_get_requires_full_broker_identity_before_scoping(self):
        base = f'/api/agents/{AGENT_A}/processes?organization_id={ORG_A}'
        for profile in ('alpha', 'default', None):
            url = base + (f'&profile_id={profile}' if profile else '')
            scope = dict(organization_id=ORG_A, agent_id=AGENT_A, profile_id=profile or 'default')
            wrong = dict(organization_id=ORG_B, agent_id=key(), profile_id='default' if profile == 'alpha' else 'alpha')
            for field in scope:
                for value in (wrong[field], None):
                    payload = dict(scope, processes=[{'name': 'PRIVATE_PROCESS'}])
                    if value is None:
                        del payload[field]
                    else:
                        payload[field] = value
                    with self.subTest(profile=profile, field=field, value=value), patch.object(self.ops, 'request', return_value=payload):
                        response = self.client.get(url, headers=self.headers())
                        self.assertEqual(response.status_code, 503)
                        self.assertNotIn('PRIVATE_PROCESS', response.text)
                        self.assertNotIn('processes', response.json())

    def test_process_activation_does_not_relabel_wrong_broker_scope(self):
        path, body, *_ = self.routes()[-1]
        for mismatch in ({'profile_id': 'default'}, {'organization_id': ORG_B}, {'agent_id': key()}):
            data = dict(organization_id=ORG_A, agent_id=AGENT_A, profile_id='alpha') | mismatch
            with self.subTest(mismatch=mismatch), patch.object(self.ops, 'request', return_value=data):
                response = self.client.post(path, headers=self.mutation_headers(), json=body)
                self.assertEqual(response.status_code, 503)

    def test_process_activation_requires_unambiguous_scope(self):
        path, body, *_ = self.routes()[-1]
        base = path.split('&')[0]
        with patch.object(self.ops, 'request', wraps=self.ops.request) as call:
            for suffix in ('', '&profile_id=', '&profile_id=alpha&profile_id=default',
                           f'&profile_id=alpha&organization_id={ORG_A}'):
                with self.subTest(suffix=suffix):
                    response = self.client.post(base + suffix, headers=self.mutation_headers(), json=body)
                    self.assertEqual(response.status_code, 400)
            call.assert_not_called()

    def test_operator_writes_forward_profile_and_viewer_is_denied(self):
        for path, body, operation, extra in self.routes():
            with self.subTest(operation=operation), patch.object(self.ops, 'request', wraps=self.ops.request) as call:
                self.operator = True
                response = self.client.post(path, headers=self.mutation_headers(), json=body)
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(call.call_args.args[0], operation)
                self.assertEqual(call.call_args.kwargs['profile_id'], 'alpha')
                self.assertEqual(call.call_args.kwargs['change'], body)
                for name, value in extra.items():
                    self.assertEqual(call.call_args.kwargs[name], value)
                self.operator = False
                self.assertEqual(self.client.post(path, headers=self.mutation_headers(), json=body).status_code, 403)
                self.assertEqual(call.call_count, 1)

    def test_invalid_bodies_cross_origin_and_missing_json_are_rejected(self):
        for path, body, operation, _extra in self.routes():
            with self.subTest(operation=operation), patch.object(self.ops, 'request', wraps=self.ops.request) as call:
                self.assertEqual(self.client.post(path, headers=self.mutation_headers(), json=body | {'path': '/etc'}).status_code, 400)
                self.assertEqual(self.client.post(path, headers=self.headers(), json=body).status_code, 400)
                self.assertEqual(self.client.post(path, headers=dict(self.headers(), Origin='https://evil.test'), json=body).status_code, 403)
                self.assertEqual(self.client.post(path, headers=self.mutation_headers(), content='x').status_code, 400)
                call.assert_not_called()
        base = f'/api/agents/{AGENT_A}'
        for path in (base + '/processes/../activation', base + '/routines/bad%2Fid/remove', base + '/memory/nope/remove'):
            self.assertIn(self.client.post(path + f'?organization_id={ORG_A}', headers=self.mutation_headers(),
                                           json={'revision': 'a' * 64, 'idempotency_key': key()}).status_code, (400, 404, 405))

    def test_viewer_reads_lose_process_and_removal_capabilities(self):
        self.operator = False
        processes = self.client.get(f'/api/agents/{AGENT_A}/processes?organization_id={ORG_A}', headers=self.headers()).json()
        self.assertFalse(processes['processes'][0]['capabilities']['toggle'])
        memory = self.client.get(f'/api/agents/{AGENT_A}/memory?organization_id={ORG_A}', headers=self.headers()).json()
        self.assertFalse(memory['entries'][0]['removable'])
        self.assertFalse(memory['capabilities']['add'])


if __name__ == '__main__':
    unittest.main()
