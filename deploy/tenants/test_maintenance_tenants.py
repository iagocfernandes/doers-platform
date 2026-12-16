from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
import errno
from functools import partial
from io import StringIO
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import config_reload as reload
import enroll_whatsapp_access as enroll
from tenant_profile import PROFILES_DIR, load_profile
import transport_update as transport
import whatsapp_smoke as smoke


COMMIT = 'a' * 40
IMAGE_ID = 'sha256:' + 'b' * 64
ENROLL_ARGS = ['--commit', COMMIT, '--image-id', IMAGE_ID]
SMOKE_ARGS = ['--organization-id', 'fixture-org', '--agent-id', 'fixture-agent']


class MaintenanceTenantTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.work = Path(directory.name).resolve()
        profiles = self.work / 'profiles'
        profiles.mkdir()
        (profiles / 'gustavo.json').write_bytes((PROFILES_DIR / 'gustavo.json').read_bytes())
        (profiles / 'exemplo.json').write_text(json.dumps(dict(
            slug='exemplo', uid=22002, gid=987, subnet='172.31.241.0/24', base_image='fixture:example',
        )))
        self.load_profile = partial(load_profile, profiles_dir=profiles)
        self.addCleanup(reload.use_profile, self.load_profile('gustavo'))

    def cases(self):
        return (([], 'gustavo', 22001, '172.31.240.0/24'),
                (['--tenant', 'exemplo'], 'exemplo', 22002, '172.31.241.0/24'))

    def cli(self, module, args):
        with patch.object(sys, 'argv', [module.__file__, *args]), patch.object(
            module, 'load_profile', side_effect=self.load_profile,
        ), redirect_stdout(StringIO()):
            module.main()

    def assert_example_isolated(self, slug, values):
        if slug == 'exemplo':
            for default in ('gustavo', '22001', '172.31.240.0/24'):
                self.assertNotIn(default, str(values))

    def test_unknown_slugs_fail_before_host_operations(self):
        commands = ((reload, [], reload, 'bridge_state'), (transport, [], transport, 'bridge_state'),
                    (enroll, ENROLL_ARGS, enroll.os, 'geteuid'), (smoke, SMOKE_ARGS, smoke, 'integration_request'))
        for module, args, target, first_operation in commands:
            with self.subTest(module=module.__name__), patch.object(target, first_operation,
                 side_effect=AssertionError('unexpected operation')) as operation, redirect_stderr(StringIO()) as stderr:
                with self.assertRaises(SystemExit) as failure:
                    self.cli(module, ['--tenant', 'inexistente', *args])
                self.assertEqual(failure.exception.code, 2)
                self.assertIn('unknown tenant: inexistente', stderr.getvalue())
                operation.assert_not_called()

    def test_config_reload_uses_tenant_source_container_service_image_and_guardian(self):
        info = {'Id': 'container', 'Config': {'Image': 'current'}, 'Image': IMAGE_ID}
        for flags, slug, uid, subnet in self.cases():
            with self.subTest(slug=slug):
                script = Path(f'/srv/doers/tenants/{slug}/ops/config_reload.py')
                label = f'doers-{slug}-maint-reload-fixture'
                image = f'doers-{slug}-runtime:{COMMIT[:12]}-catalog'
                source = Path(f'/srv/doers/tenants/{slug}/releases/{COMMIT}')
                updater = Mock()
                updater.inspect.return_value = info

                def guardian(argv):
                    self.assertEqual(argv[2], label)
                    self.assertEqual(argv[-5:-1], [str(script), '--tenant', slug, '--worker'])
                    self.assertIn(f'--property=ExecStopPost={sys.executable} {script} --tenant {slug} --cleanup {argv[-1]}', argv)
                    self.assert_example_isolated(slug, argv)
                    return Mock(returncode=0)

                def launch(*args):
                    with patch.object(Path, 'mkdir'), patch.object(Path, 'chmod'), \
                         patch.object(Path, 'stat', return_value=SimpleNamespace(st_mode=0o750)), \
                         patch.object(Path, 'resolve', return_value=source), \
                         patch.object(Path, 'read_text', return_value='{"files": {}}'):
                        original_launch(*args)

                original_launch = reload.launch
                with patch.object(reload.os, 'geteuid', return_value=0), \
                     patch.object(reload.os, 'getxattr', return_value=None, create=True) as acl, \
                     patch.object(reload.secrets, 'token_hex', return_value='fixture'), \
                     patch.object(reload, 'launch', side_effect=launch), \
                     patch.object(reload, 'operator_script', return_value=script), \
                     patch.object(reload, 'bridge_state'), patch.object(reload, 'load', return_value={'success': True}), \
                     patch.object(transport, 'updater', return_value=updater) as load_updater, \
                     patch.object(transport, 'save') as save, patch.object(transport, 'idle_work'), \
                     patch.object(transport, 'connected_empty'), patch.object(transport, 'credentials_metadata'), \
                     patch.object(transport, 'policy_snapshot', return_value={}), \
                     patch.object(transport, 'run', side_effect=[json.dumps(info), IMAGE_ID, '', '', '']) as run, \
                     patch.object(reload.subprocess, 'run', side_effect=guardian) as spawned:
                    self.cli(reload, [*flags, '--apply', '--reload-config', '--target-image', image,
                                      '--target-image-id', IMAGE_ID, '--source-release', str(source), '--commit', COMMIT])
                    with patch.object(reload, 'service_state', return_value='inactive'):
                        reload.recover_intentional_stop({'stop_requested': True}, updater)
                source_suffix = 'releases/40e1f58997075c9be215fb473921c60d5e230fb1' if slug == 'gustavo' else 'release'
                load_updater.assert_called_once_with(Path(f'/srv/doers/tenants/{slug}/{source_suffix}'))
                acl.assert_called_once_with(Path(f'/run/doers-{slug}'), 'system.posix_acl_access')
                journal = save.call_args.args[1]
                self.assertEqual(journal['label'], label)
                self.assertEqual(journal['target_image'], image)
                commands = [call.args[0] for call in run.call_args_list]
                self.assertEqual(commands[0][:3], ['docker', 'inspect', f'doers-{slug}-runtime'])
                self.assertEqual(commands[1][:4], ['docker', 'image', 'inspect', image])
                self.assertEqual(commands[2][-4:], ['--tenant', slug, '--image', IMAGE_ID])
                self.assertEqual(commands[3][commands[3].index('--user') + 1], f'{uid}:987')
                self.assertEqual(commands[4], ['systemctl', 'start', f'doers-{slug}.service'])
                self.assertEqual(transport.rules(label)[0][7], subnet)
                self.assert_example_isolated(slug, (journal, commands, load_updater.call_args))
                spawned.assert_called_once()

    def test_transport_uses_tenant_process_subnet_image_and_guardian(self):
        for flags, slug, uid, subnet in self.cases():
            with self.subTest(slug=slug):
                script = Path(f'/srv/doers/tenants/{slug}/ops/transport_update.py')
                label = f'doers-{slug}-maint-fixture'
                source = Path(f'/srv/doers/tenants/{slug}/releases/{COMMIT}')
                updater = Mock()
                updater.inspect.return_value = {'Config': {'Image': 'current'}}
                original_launch = transport.launch

                def launch(*args):
                    with patch.object(Path, 'mkdir'), patch.object(Path, 'chmod'), \
                         patch.object(Path, 'stat', return_value=SimpleNamespace(st_mode=0o750)):
                        original_launch(*args)

                with patch.object(transport.os, 'geteuid', return_value=0), \
                     patch.object(transport.os, 'getxattr', side_effect=OSError(errno.ENODATA, 'fixture'), create=True) as acl, \
                     patch.object(transport.secrets, 'token_hex', return_value='fixture'), \
                     patch.object(Path, 'resolve', return_value=source), \
                     patch.object(transport, 'launch', side_effect=launch), \
                     patch.object(transport, 'operator_script', return_value=script), \
                     patch.object(transport, 'updater', return_value=updater), patch.object(transport, 'idle_work'), \
                     patch.object(transport, 'bridge_state', return_value={'present': True, 'queue': 0}), \
                     patch.object(transport, 'connected_empty'), patch.object(transport, 'credentials_metadata'), \
                     patch.object(transport, 'policy_snapshot', return_value={}), patch.object(transport, 'save') as save, \
                     patch.object(transport, 'read_journal', return_value={'success': True}), \
                     patch.object(transport.subprocess, 'run', return_value=Mock(returncode=0)) as spawned:
                    self.cli(transport, [*flags, '--apply', '--transport-restart', '--source-release', str(source), '--commit', COMMIT])
                    with patch.object(Path, 'stat', return_value=SimpleNamespace(st_uid=0, st_gid=0)), \
                         patch.object(Path, 'read_text', return_value=''), patch.object(transport, 'run') as run:
                        transport.rollback({'old_image': 'current'}, updater)
                        run.assert_called_once_with(['systemctl', 'restart', f'doers-{slug}.service'])
                process = dict(pid=42, uid=uid, ticks=100, own_command=True)
                transport.validate_process(process, process)
                other_process = dict(process, uid=22001 if uid == 22002 else 22002)
                with self.assertRaises(transport.MaintenanceError):
                    transport.validate_process(other_process, other_process)
                acl.assert_called_once_with(Path(f'/run/doers-{slug}'), 'system.posix_acl_access')
                self.assertEqual(transport.CONTAINER, f'doers-{slug}-runtime')
                journal = save.call_args.args[1]
                self.assertEqual(journal['label'], label)
                self.assertEqual(journal['target_image'], f'doers-{slug}-runtime:{COMMIT[:12]}-catalog')
                rules = transport.rules(label)
                self.assertEqual([rule[6:8] for rule in rules], [['-s', subnet], ['-d', subnet]])
                argv = spawned.call_args.args[0]
                self.assertEqual(argv[-5:-1], [str(script), '--tenant', slug, '--worker'])
                self.assertIn(f'--property=ExecStopPost={sys.executable} {script} --tenant {slug} --cleanup {argv[-1]}', argv)
                self.assert_example_isolated(slug, (journal, argv, process, rules, acl.call_args, run.call_args))

    def test_transport_configures_imported_updater_and_limits_legacy_to_default(self):
        source = self.work / 'deploy/tenants'
        source.mkdir(parents=True)
        updater = source / 'update-runtime.py'
        updater.write_text('def use_profile(profile):\n    global selected\n    selected = profile\n')
        example = self.load_profile('exemplo')
        transport.use_profile(example)
        self.assertEqual(transport.updater(self.work).selected, example)
        updater.write_text('legacy = True\n')
        with self.assertRaisesRegex(transport.MaintenanceError, 'updater_requires_tenant_support'):
            transport.updater(self.work)
        transport.use_profile(self.load_profile('gustavo'))
        self.assertTrue(transport.updater(self.work).legacy)

    def test_whatsapp_enrollment_uses_tenant_image_paths_and_permissions(self):
        for flags, slug, uid, _ in self.cases():
            with self.subTest(slug=slug):
                root = Path(f'/srv/doers/tenants/{slug}')
                socket = Path(f'/run/doers-{slug}/access')

                def check(path, owner, **options):
                    self.assertEqual(owner, uid)
                    return SimpleNamespace(st_uid=uid if path == socket else 0, st_gid=987, st_mode=0o750)

                def exists(path):
                    return False if path == socket else original_exists(path)

                def read_text(path, **options):
                    if path.parent == self.work / 'profiles':
                        return original_read_text(path, **options)
                    self.assertEqual(path, root/'releases'/COMMIT/'source-manifest.json')
                    return json.dumps(dict(commit=COMMIT, files={}))

                original_exists = Path.exists
                original_read_text = Path.read_text
                with patch.object(enroll.os, 'geteuid', return_value=0), patch.object(enroll.os, 'chown') as chown, \
                     patch.object(enroll.subprocess, 'check_output', return_value=IMAGE_ID) as docker, \
                     patch.object(enroll, 'check', side_effect=check) as permissions, patch.object(enroll, 'atomic') as atomic, \
                     patch.object(Path, 'exists', autospec=True, side_effect=exists), \
                     patch.object(Path, 'read_text', autospec=True, side_effect=read_text), \
                     patch.object(Path, 'read_bytes', return_value=b'FIXTURE=1\n'), \
                     patch.object(Path, 'mkdir'), patch.object(Path, 'chmod'), \
                     patch.object(Path, 'write_bytes'), patch.object(Path, 'write_text'):
                    self.cli(enroll, [*flags, *ENROLL_ARGS, '--apply'])
                image = f'doers-{slug}-runtime:{COMMIT[:12]}-catalog'
                docker.assert_called_once_with(['docker', 'image', 'inspect', image, '--format', '{{.Id}}'], text=True)
                chown.assert_called_once_with(socket, uid, 987)
                self.assertEqual([call.args[0] for call in atomic.call_args_list], [root/'config/runtime.env', root/'home/.env'])
                self.assert_example_isolated(slug, (docker.call_args, permissions.call_args_list, atomic.call_args_list))

    def test_whatsapp_smoke_uses_tenant_socket_and_preserves_broker_binding(self):
        def reply(**row):
            return (json.dumps({'data': {'integrations': [{'id': 'whatsapp', **row}]}}) + '\n').encode()

        for flags, slug, _, _ in self.cases():
            with self.subTest(slug=slug), patch.object(smoke.socket, 'socket') as socket:
                stream = socket.return_value.__enter__.return_value
                stream.recv.side_effect = [reply(state='disconnected'), reply(state='starting'), reply(
                    state='qr_pending', qr_data_url='data:image/png;base64,iVBORw0KGgo=',
                    expires_at=(datetime.now(timezone.utc) + timedelta(seconds=30)).isoformat(),
                ), reply(state='disconnected', qr_data_url=None)]
                self.cli(smoke, [*flags, *SMOKE_ARGS])
                self.assertEqual([call.args[0] for call in stream.connect.call_args_list],
                                 [f'/run/doers-{slug}/integration/broker.sock'] * 4)
                requests = [json.loads(call.args[0]) for call in stream.sendall.call_args_list]
                self.assertEqual([body['operation'] for body in requests],
                                 ['integration_status', 'whatsapp_connect', 'integration_status', 'whatsapp_disconnect'])
                for body in requests:
                    self.assertEqual((body['organization_id'], body['agent_id'], body['profile_id']),
                                     ('fixture-org', 'fixture-agent', 'default'))
                self.assert_example_isolated(slug, (stream.connect.call_args_list, requests))
