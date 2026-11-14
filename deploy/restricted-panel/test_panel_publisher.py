"""Synthetic filesystem/command tests. These do NOT deploy or simulate evidence of production."""
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).with_name('install-panel-publisher.py')
spec = importlib.util.spec_from_file_location('publisher', SOURCE)
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


class PayloadTests(unittest.TestCase):
    def test_exact_seven_public_assets_have_pinned_hashes(self):
        data = p.approved_payload()
        self.assertEqual(set(data), set(p.FILES))
        self.assertIn(b'America/Sao_Paulo', data['dist/office-time-controller.js'])
        self.assertTrue(all(name.startswith('dist/') and '..' not in name for name in data))

    def test_modified_payload_is_rejected(self):
        bad = dict(p.PAYLOAD)
        key = next(iter(bad))
        bad[key] = dict(bad[key], sha256='0' * 64)
        with patch.object(p, 'PAYLOAD', bad), self.assertRaises(RuntimeError):
            p.approved_payload()

    def test_missing_or_extra_payload_path_is_rejected(self):
        with patch.object(p, 'PAYLOAD', {**p.PAYLOAD, '../../etc/passwd': {}}), self.assertRaises(RuntimeError):
            p.approved_payload()

    def test_compose_replace_changes_one_image_only(self):
        for quote in ('', "'", '"'):
            original = (f'services:\n  panel:\n    image: {quote}{p.BASE_IMAGE}{quote}\n'
                        '    env_file: /private/unchanged.env\n    read_only: true\n').encode()
            changed = p.new_compose(original)
            self.assertIn(p.NEW_IMAGE.encode(), changed)
            self.assertIn(b'env_file: /private/unchanged.env', changed)
            self.assertNotIn(p.BASE_IMAGE.encode(), changed)

    def test_ambiguous_or_different_compose_is_rejected(self):
        for original in [b'services: {}', b'    image: different:image\n',
                         (f'    image: {p.BASE_IMAGE}\n    image: {p.BASE_IMAGE}\n').encode()]:
            with self.subTest(original=original), self.assertRaises(RuntimeError):
                p.new_compose(original)

    def test_nonroot_cannot_install_or_execute_worker(self):
        with patch.object(os, 'geteuid', return_value=999):
            with self.assertRaises(PermissionError):
                p.install()
            with self.assertRaises(PermissionError):
                p.process_request()


    def test_compose_command_targets_only_panel_without_dependencies(self):
        with patch.object(p, 'docker', return_value='') as command:
            p.compose_up()
        command.assert_called_once_with('compose', '-f', str(p.COMPOSE), 'up', '-d',
                                        '--no-deps', '--force-recreate', 'panel', timeout=90)

    def test_command_environment_cannot_inherit_caller_docker_host_or_path(self):
        from types import SimpleNamespace
        with patch.dict(os.environ, {'DOCKER_HOST': 'tcp://untrusted:2375', 'PATH': '/untrusted'}), \
             patch.object(p.subprocess, 'run', return_value=SimpleNamespace(returncode=0, stdout='ok', stderr='')) as command:
            self.assertEqual(p.run(['/usr/bin/true']), 'ok')
        environment = command.call_args.kwargs['env']
        self.assertNotIn('DOCKER_HOST', environment)
        self.assertEqual(environment['PATH'], '/usr/sbin:/usr/bin:/sbin:/bin')


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.base = self.root / 'releases/base'
        self.new = self.root / 'releases/new'
        self.base.mkdir(parents=True)
        (self.base / 'dist').mkdir()
        (self.base / 'backend').mkdir()
        (self.base / 'backend/app.py').write_text('immutable_backend = True\n')
        for name in p.BASE_HASHES:
            (self.base / name).write_text('original ' + name)
        self.app = self.root / 'app'
        self.app.symlink_to(self.base)
        self.compose = self.root / 'compose.yml'
        self.original = f'services:\n  panel:\n    image: {p.BASE_IMAGE}\n    read_only: true\n'.encode()
        self.compose.write_bytes(self.original)
        self.state = self.root / 'publisher'
        self.private = self.state / 'private'
        self.requests = self.state / 'requests'
        self.private.mkdir(parents=True)
        self.requests.mkdir()
        (self.private / 'compose.before.yml').write_bytes(self.original)
        self.patches = []
        for key, value in {'PLATFORM': self.root, 'BASE_RELEASE': self.base, 'NEW_RELEASE': self.new,
                           'APP': self.app, 'COMPOSE': self.compose, 'STATE': self.state,
                           'PRIVATE': self.private, 'REQUESTS': self.requests,
                           'STATUS': self.state / 'status.json'}.items():
            item = patch.object(p, key, value)
            item.start()
            self.patches.append(item)
        self.image = p.BASE_IMAGE
        self.calls = []

    def tearDown(self):
        for item in reversed(self.patches):
            item.stop()
        self.temp.cleanup()

    def fake_docker(self, *args, **kwargs):
        self.calls.append(args)
        if args[:2] == ('inspect', 'doers-platform'):
            if '.State.Health' in args[-1]:
                return 'healthy'
            if args[-1] == '{{.Image}}':
                return 'sha256:synthetic-new-id' if self.image == p.NEW_IMAGE else p.BASE_IMAGE_ID
            return self.image
        if args[:2] == ('image', 'inspect'):
            return 'sha256:synthetic-new-id' if args[2] == p.NEW_IMAGE else p.BASE_IMAGE_ID
        if args and args[0] == 'build':
            self.assertEqual(args[1:3], ('--pull=false', '--network=none'))
            dockerfile = self.private / 'build/Dockerfile'
            self.assertEqual(dockerfile.read_text(), f'FROM {p.BASE_IMAGE}\nCOPY dist/ /app/dist/\n')
            self.assertNotIn('RUN ', dockerfile.read_text())
            return 'synthetic image build result'
        if args and args[0] == 'compose':
            self.assertEqual(args[-6:], ('up', '-d', '--no-deps', '--force-recreate', 'panel')[-6:])
            self.image = p.NEW_IMAGE if p.NEW_IMAGE.encode() in self.compose.read_bytes() else p.BASE_IMAGE
            return 'synthetic panel restart only'
        raise AssertionError(('unexpected command', args))

    def fake_compose_up(self):
        self.calls.append(('compose-panel-only',))
        self.image = p.NEW_IMAGE if p.NEW_IMAGE.encode() in self.compose.read_bytes() else p.BASE_IMAGE

    def mocks(self):
        from contextlib import ExitStack
        stack = ExitStack()
        # Root ownership and live preflight are not impersonated as real execution;
        # these tests exercise only rollout logic against this temporary fake tree.
        stack.enter_context(patch.object(p, 'trusted'))
        stack.enter_context(patch.object(p, 'check_base'))
        stack.enter_context(patch.object(p, 'docker', side_effect=self.fake_docker))
        stack.enter_context(patch.object(p, 'compose_up', side_effect=self.fake_compose_up))
        stack.enter_context(patch.object(p, 'service_snapshot', return_value={'protected': 'same-pid'}))
        stack.enter_context(patch.object(p, 'verify_public'))
        return stack

    def test_deploy_is_static_only_and_idempotent(self):
        before = p.backend_hashes(self.base)
        with self.mocks():
            result = p.deploy()
            self.assertEqual(result['state'], 'deployed')
            self.assertEqual(p.backend_hashes(self.new), before)
            self.assertEqual(self.app.resolve(), self.new)
            self.assertTrue(all((self.new / n).read_bytes() == b for n, b in p.approved_payload().items()))
            again = p.deploy()
            self.assertTrue(again['idempotent'])
            self.assertEqual(sum(call[0] == 'build' for call in self.calls), 1)
            self.assertEqual(sum(call[0] == 'compose-panel-only' for call in self.calls), 1)

    def test_public_verification_failure_restores_compose_and_panel(self):
        self.compose.chmod(0o600)
        with self.mocks(), patch.object(p, 'verify_public', side_effect=RuntimeError('synthetic public mismatch')):
            with self.assertRaisesRegex(RuntimeError, 'synthetic public mismatch'):
                p.deploy()
        self.assertEqual(self.compose.read_bytes(), self.original)
        self.assertEqual(self.image, p.BASE_IMAGE)
        self.assertEqual(self.app.resolve(), self.base)
        self.assertEqual(self.compose.stat().st_mode & 0o777, 0o600)

    def test_rollback_only_restores_the_approved_previous_release(self):
        self.compose.chmod(0o600)
        with self.mocks():
            p.deploy()
            result = p.rollback()
            self.assertEqual(result['state'], 'rolled_back')
            self.assertEqual(self.compose.read_bytes(), self.original)
            self.assertEqual(self.app.resolve(), self.base)
            self.assertEqual(self.image, p.BASE_IMAGE)
            self.assertTrue(p.rollback()['idempotent'])
            self.assertEqual(self.compose.stat().st_mode & 0o777, 0o600)

    def test_external_change_blocks_both_overwrite_and_rollback(self):
        with self.mocks():
            self.compose.write_bytes(self.original + b'# administrator change\n')
            with self.assertRaisesRegex(RuntimeError, 'Compose changed'):
                p.deploy()
            with self.assertRaisesRegex(RuntimeError, 'administrator review'):
                p.rollback()
        self.assertFalse(self.new.exists())
        self.assertFalse(self.calls)

    def test_colliding_release_or_symlink_is_never_overwritten(self):
        sentinel = self.root / 'sentinel'
        sentinel.mkdir()
        self.new.symlink_to(sentinel)
        with self.assertRaisesRegex(RuntimeError, 'already exists'):
            p.stage_release(p.approved_payload())
        self.assertTrue(self.new.is_symlink())

    def test_symlink_in_source_is_rejected_before_copy(self):
        (self.base / 'dist/unsafe').symlink_to('/etc/passwd')
        with self.assertRaisesRegex(RuntimeError, 'symlink'):
            p.stage_release(p.approved_payload())
        self.assertFalse(self.new.exists())

    def test_markers_select_fixed_actions_without_reading_contents(self):
        for action in ('deploy', 'rollback'):
            (self.requests / (action + '.request')).write_text('not interpreted as commands or paths')
            self.assertEqual(p.take_request(), action)
        (self.requests / 'anything-else.request').write_text('ignored')
        self.assertIsNone(p.take_request())

    def test_symlink_marker_cannot_read_or_remove_target(self):
        target = self.root / 'private-target'
        target.write_text('synthetic secret fixture')
        (self.requests / 'deploy.request').symlink_to(target)
        with self.assertRaisesRegex(RuntimeError, 'Invalid request'):
            p.take_request()
        self.assertEqual(target.read_text(), 'synthetic secret fixture')
        self.assertFalse((self.requests / 'deploy.request').exists())

    def test_multiple_markers_are_rejected_not_sequenced(self):
        for action in ('deploy', 'rollback'):
            (self.requests / (action + '.request')).touch()
        with self.assertRaisesRegex(RuntimeError, 'Ambiguous'):
            p.take_request()

    def test_oversized_marker_is_rejected_without_interpreting_content(self):
        (self.requests / 'deploy.request').write_text('x' * 129)
        with self.assertRaisesRegex(RuntimeError, 'Invalid request'):
            p.take_request()

    def test_process_dispatch_uses_filename_not_marker_contents(self):
        (self.requests / 'deploy.request').write_text('rollback; arbitrary text')
        with patch.object(os, 'geteuid', return_value=0), patch.object(p, 'trusted'), \
             patch.object(p, 'deploy', return_value={'state': 'deployed'}) as deploy, \
             patch.object(p, 'rollback') as rollback:
            p.process_request()
        deploy.assert_called_once_with()
        rollback.assert_not_called()

    def test_status_is_atomic_json_and_contains_no_request_content(self):
        p.write_status(state='ready')
        import json
        value = json.loads(p.STATUS.read_text())
        self.assertEqual(value['state'], 'ready')
        self.assertEqual(value['release_commit'], p.COMMIT)
        self.assertEqual(p.STATUS.stat().st_mode & 0o777, 0o644)


if __name__ == '__main__':
    unittest.main(verbosity=2)
