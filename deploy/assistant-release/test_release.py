import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('assistant_release', Path(__file__).with_name('release.py'))
r = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r)


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def git(self, *args):
        return subprocess.run(['git', '-C', str(self.root), *args], check=True, capture_output=True, text=True).stdout.strip()

    def commits(self, name='backend/assistant_example.py'):
        self.git('init', '-q')
        self.git('config', 'user.name', 'Fixture')
        self.git('config', 'user.email', 'fixture@example.invalid')
        (self.root / 'backend').mkdir()
        (self.root / 'backend/app.py').write_text('baseline\n')
        self.git('add', '.')
        self.git('commit', '-qm', 'base')
        base = self.git('rev-parse', 'HEAD')
        target = self.root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text('approved delta\n')
        self.git('add', '.')
        self.git('commit', '-qm', 'candidate')
        return base, self.git('rev-parse', 'HEAD')

    def test_preparation_uses_commit_bytes_and_complete_manifest(self):
        base, commit = self.commits()
        (self.root / 'backend/assistant_example.py').write_text('uncommitted not shipped\n')
        with patch.object(r, 'BASE', base):
            r.prepare(self.root, commit, self.root / 'package')
        manifest = json.loads((self.root / 'package/manifest.json').read_text())
        self.assertEqual(manifest['base_commit'], base)
        self.assertEqual(manifest['commit'], commit)
        self.assertEqual((self.root / 'package/source/SOURCE_COMMIT').read_text().strip(), commit)
        self.assertIn('backend/assistant_example.py', json.loads((self.root / 'package/source/publication-manifest.json').read_text()))
        self.assertEqual(set(manifest['delta']), {'backend/assistant_example.py'})
        source = self.root / 'package/source/backend/assistant_example.py'
        self.assertEqual(source.read_text(), 'approved delta\n')
        self.assertEqual(manifest['files']['backend/assistant_example.py'], r.sha(source.read_bytes()))

    def test_preparation_refuses_unknown_delta_and_abbreviated_sha(self):
        base, commit = self.commits('backend/broker.py')
        with patch.object(r, 'BASE', base), self.assertRaisesRegex(RuntimeError, 'unexpected_release_delta'):
            r.prepare(self.root, commit, self.root / 'package')
        with self.assertRaisesRegex(RuntimeError, 'full_commit_required'):
            r.prepare(self.root, commit[:8], self.root / 'package')
        self.assertFalse((self.root / 'package').exists())

    def test_preparation_refuses_symlink_source(self):
        base, _ = self.commits()
        (self.root / 'backend/assistant_link.py').symlink_to('/etc/passwd')
        self.git('add', '.')
        self.git('commit', '-qm', 'symlink')
        with patch.object(r, 'BASE', base), self.assertRaisesRegex(RuntimeError, 'unsupported_git_entry'):
            r.prepare(self.root, self.git('rev-parse', 'HEAD'), self.root / 'package')

    def test_candidate_cannot_add_privileges_services_or_change_existing_mounts(self):
        before = {'services': {'panel': {'image': 'old', 'read_only': True, 'user': '999:987',
                  'environment': {'BASE': 'keep'}, 'volumes': [{'target': '/run/control', 'source': '/run/control', 'read_only': True}]}}}
        proposed = copy.deepcopy(before)
        proposed['services']['panel']['image'] = 'new'
        proposed['services']['panel']['environment']['DOERS_ASSISTANT_DB'] = '/var/lib/doers-assistants/connections.sqlite'
        proposed['services']['panel']['volumes'].append({'target': '/var/lib/doers-assistants', 'source': '/srv/doers/platform/assistants'})
        r.validate_candidate(before, proposed, {'image_tag': 'new'}, {})
        for key, value in (('privileged', True), ('read_only', False), ('user', 'root')):
            invalid = copy.deepcopy(proposed)
            invalid['services']['panel'][key] = value
            with self.assertRaisesRegex(RuntimeError, 'panel_only_scope'):
                r.validate_candidate(before, invalid, {'image_tag': 'new'}, {})
        proposed['services']['extra'] = {'image': 'other'}
        with self.assertRaisesRegex(RuntimeError, 'panel_only_scope'):
            r.validate_candidate(before, proposed, {'image_tag': 'new'}, {})

    def test_health_failure_restores_only_panel_and_preserves_database(self):
        approval = {'commit': 'a' * 40, 'image_id': 'new', 'previous_image_id': 'old', 'previous_release': '/old'}
        with patch.object(r, 'atomic') as write, patch.object(r, 'point') as point, patch.object(r, 'panel_up') as up, \
                patch.object(r, 'public_health', side_effect=RuntimeError('health_failed')):
            with self.assertRaisesRegex(RuntimeError, 'health_failed'):
                r.switch_panel(b'new compose', b'old compose', approval, {}, self.root, {})
        self.assertEqual(up.call_args_list[0].args, ('new',))
        self.assertEqual(up.call_args_list[1].args, ('old',))
        self.assertEqual(point.call_args_list[0].args, (self.root / 'source',))
        self.assertEqual(point.call_args_list[1].args, (Path('/old'),))
        self.assertEqual(write.call_args_list[1].args, (r.COMPOSE, b'old compose'))
        self.assertEqual(write.call_args_list[-1].args[0], self.root / 'ROLLED_BACK')
        self.assertFalse(any('sqlite' in str(call.args[0]) for call in write.call_args_list))

    def test_protected_service_change_rolls_back(self):
        approval = {'commit': 'a' * 40, 'image_id': 'new', 'previous_image_id': 'old', 'previous_release': '/old'}
        with patch.object(r, 'atomic'), patch.object(r, 'point'), patch.object(r, 'panel_up') as up, patch.object(r, 'public_health'), \
                patch.object(r, 'PROTECTED', ('gateway',)), patch.object(r, 'state', return_value='changed'):
            with self.assertRaisesRegex(RuntimeError, 'protected_service_changed'):
                r.switch_panel(b'new', b'old', approval, {}, self.root, {'gateway': 'old'})
        self.assertEqual(up.call_args_list[-1].args, ('old',))


    def test_pilot_binding_append_only_and_fixed_socket(self):
        pilot = {'organization_id': '10000000-0000-0000-0000-000000000001',
                 'agent_id': '20000000-0000-0000-0000-000000000001',
                 'broker_socket': r.PILOT_CONTROL + '/broker.sock'}
        approval = {'pilot_binding': pilot, 'container_bindings': pilot['organization_id'] + '/' + pilot['agent_id'] + '=' + pilot['broker_socket']}
        old = [{'organization_id': 'old-org', 'agent_id': 'old-agent', 'broker_socket': '/run/legacy.sock'}]
        r.validate_pilot_bindings(json.dumps(old), json.dumps(old + [pilot]), approval)
        for candidate in ([pilot], old + [pilot, pilot], [dict(old[0], broker_socket='/run/changed.sock'), pilot]):
            with self.assertRaisesRegex(RuntimeError, 'append_only'):
                r.validate_pilot_bindings(json.dumps(old), json.dumps(candidate), approval)
        invalid = dict(approval, pilot_binding=dict(pilot, hermes_home='/root'))
        with self.assertRaisesRegex(RuntimeError, 'unexpected_pilot_binding_fields'):
            r.validate_pilot_bindings(json.dumps(old), json.dumps(old + [pilot]), invalid)

    def test_pilot_mount_must_be_exact_read_only(self):
        baseline = {'services': {'panel': {'image': 'old', 'volumes': [], 'environment': {}}}}
        candidate = copy.deepcopy(baseline)
        candidate['services']['panel']['image'] = 'new'
        mount = {'type': 'bind', 'target': r.PILOT_CONTROL, 'source': r.PILOT_CONTROL, 'read_only': True}
        candidate['services']['panel']['volumes'] = [mount]
        r.validate_candidate(baseline, candidate, {'image_tag': 'new'}, {'pilot_binding': {}})
        mount['read_only'] = False
        with self.assertRaisesRegex(RuntimeError, 'invalid_pilot_socket_mount'):
            r.validate_candidate(baseline, candidate, {'image_tag': 'new'}, {'pilot_binding': {}})

    def test_failed_cut_restores_added_binding(self):
        approval = {'commit': 'a' * 40, 'image_id': 'new', 'previous_image_id': 'old', 'previous_release': '/old'}
        with patch.object(r, 'atomic') as write, patch.object(r, 'point'), patch.object(r, 'panel_up'), \
                patch.object(r, 'public_health', side_effect=RuntimeError('health_failed')):
            with self.assertRaisesRegex(RuntimeError, 'health_failed'):
                r.switch_panel(b'new', b'old', approval, {}, self.root, {}, (b'old bindings', b'new bindings'))
        bindings = [call.args for call in write.call_args_list if call.args[0] == r.BINDINGS]
        self.assertEqual(bindings, [(r.BINDINGS, b'new bindings'), (r.BINDINGS, b'old bindings')])

    def test_nonadministrator_cannot_apply(self):
        with patch.object(r.os, 'geteuid', return_value=999), patch.object(r, 'regular') as read:
            with self.assertRaisesRegex(RuntimeError, 'administrator_execution_required'):
                r.apply_approved()
        read.assert_not_called()


if __name__ == '__main__':
    unittest.main()
