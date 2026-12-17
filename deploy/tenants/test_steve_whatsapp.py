import io
import json
import os
from pathlib import Path
from types import SimpleNamespace
import runpy
import tempfile
import unittest
from unittest.mock import patch

import steve_whatsapp as steve
from tenant_profile import load_profile


class SteveWhatsAppTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.source = self.root / 'host'
        for folder in ('config', 'home', 'host'):
            (self.root / folder).mkdir()
        self.profile = SimpleNamespace(root=self.root, slug='doers', container=load_profile('doers').container,
                                       uid=os.geteuid(), gid=os.getegid())
        self.policy = self.root / 'approved.json'
        self.policy.write_text(json.dumps({'people': ['15550100001'], 'groups': ['123456@g.us']}))
        self.policy.chmod(0o600)
        self.runtime = self.root / 'config/runtime.env'
        self.runtime.write_text('DOERS_WHATSAPP_ACCESS_MANAGED=1\nWHATSAPP_ALLOW_ALL_USERS=true\n'
                                'API_SERVER_KEY=tenant-key\nAPI_SERVER_HOST=127.0.0.1\nAPI_SERVER_PORT=8642\n')
        (self.root / 'config/compose.env').write_text('TENANT_IMAGE=doers-doers-runtime:v1\n')
        (self.root / 'home/config.yaml').write_text('{}')
        (self.source / '.env').write_text('API_SERVER_KEY=host-key\nUNRELATED=value\nWHATSAPP_ALLOW_FROM=*\n')
        (self.source / 'config.yaml').write_text(json.dumps({
            'platforms': {'whatsapp': {'enabled': True, 'allow_from': ['*'],
                                       'extra': {'session_path': '/srv/doers/steve/platforms/whatsapp/session'}}},
            'model': {'provider': 'fixture'},
        }))
        self.inspect = self.enterContext(patch.object(steve.verifier.subprocess, 'check_output',
                                                      return_value='sha256:' + 'a' * 64))
        self.probe = self.enterContext(patch.object(steve.verifier.subprocess, 'run'))

    def copy_home(self):
        for name in ('.env', 'config.yaml'):
            (self.root / 'home' / name).write_bytes((self.source / name).read_bytes())

    def test_stage_and_install_from_fresh_bootstrap_without_overlay_database(self):
        before = self.runtime.read_bytes()
        relative = steve.stage(self.profile, self.policy, self.source)
        self.assertEqual(self.runtime.read_bytes(), before)
        self.assertIn(steve.verifier.NATIVE_PROBE, self.probe.call_args.args[0])
        self.copy_home()
        steve.install(self.profile, relative)
        steve.install(self.profile, relative)
        runtime = steve.verifier.read_policy_env(self.runtime.read_text())
        home = (self.root / 'home/.env').read_text()
        self.assertEqual(runtime, steve.verifier.read_policy_env(home))
        self.assertEqual([runtime[key] for key in steve.verifier.FLAGS], ['0', '0'])
        self.assertEqual(runtime['WHATSAPP_ALLOW_ALL_USERS'], 'false')
        self.assertEqual(runtime['WHATSAPP_ALLOW_FROM'], '15550100001')
        self.assertIn('API_SERVER_KEY=tenant-key', home)
        self.assertIn('UNRELATED=value', home)
        self.assertNotIn('host-key', home)
        config = steve.verifier.parse_yaml((self.root / 'home/config.yaml').read_text())
        extra = config['platforms']['whatsapp']['extra']
        self.assertEqual(extra['session_path'], steve.SESSION)
        self.assertEqual(extra['allow_from'], ['15550100001'])
        self.assertEqual(extra['group_allow_from'], ['123456@g.us'])
        self.assertTrue(extra['require_mention'])
        self.assertEqual(config['model'], {'provider': 'fixture'})
        self.assertIn('host-key', (self.source / '.env').read_text())
        for name in steve.verifier.CONFIG_FILES:
            self.assertEqual((self.root / name).stat().st_mode & 0o777, 0o600)
        steve.verifier.verify(None, self.profile)

    def test_refuse_open_empty_or_malformed_policy_before_docker(self):
        for people in ([], ['*'], ['15550100001', '+15550100001'], ['15550100001\nX=1']):
            with self.subTest(people=people):
                self.policy.write_text(json.dumps({'people': people, 'groups': []}))
                with self.assertRaises(ValueError):
                    steve.stage(self.profile, self.policy, self.source)
        self.policy.chmod(0o644)
        with self.assertRaisesRegex(ValueError, 'permissions'):
            steve.stage(self.profile, self.policy, self.source)
        self.inspect.assert_not_called()

    def test_host_home_is_translated_but_another_profile_is_rejected(self):
        env = self.source / '.env'
        env.write_text('HERMES_HOME=/srv/doers/steve\n')
        relative = steve.stage(self.profile, self.policy, self.source)
        staged = (self.root / relative / 'staged/home/.env').read_text()
        self.assertIn('HERMES_HOME=/tenant/home\n', staged)
        env.write_text('HERMES_HOME=/srv/doers/tenants/other/home\n')
        with self.assertRaises(steve.migration.MigrationError):
            steve.stage(self.profile, self.policy, self.source)

    def test_drift_after_preflight_stops_before_first_write(self):
        relative = steve.stage(self.profile, self.policy, self.source)
        self.copy_home()
        (self.root / 'home/.env').write_text('CHANGED=1\n')
        before = steve.migration.read_config(self.root)
        with self.assertRaisesRegex(ValueError, 'changed'):
            steve.install(self.profile, relative)
        self.assertEqual(before, steve.migration.read_config(self.root))

    def test_live_smoke_only_reads_existing_connection_and_rejects_qr(self):
        def smoke(state, qr=None):
            replies = [
                {'profiles': [{'id': 'default', 'name': 'Steve'}]}, {},
                {'organization_id': 'org', 'agent_id': 'agent', 'profile_id': 'default',
                 'integrations': [{'id': 'whatsapp', 'state': state, 'qr_data_url': qr}]},
            ]
            args = ['smoke.py', '--tenant', 'doers', '--migrated-steve',
                    '--organization-id', 'org', '--agent-id', 'agent']
            with (patch('sys.argv', args), patch('sys.stdout', new_callable=io.StringIO),
                  patch('socket.socket') as socket, patch('tenant_profile.load_profile',
                  return_value=load_profile('doers')), patch.object(Path, 'open', side_effect=PermissionError)):
                stream = socket.return_value.__enter__.return_value
                stream.recv.side_effect = [(json.dumps({'data': reply}) + '\n').encode() for reply in replies]
                runpy.run_path(str(Path(__file__).with_name('smoke.py')))
                self.assertEqual([json.loads(call.args[0])['operation'] for call in stream.sendall.call_args_list],
                                 ['profiles_list', 'office_list', 'integration_status'])
                self.assertEqual(stream.connect.call_args.args[0], '/run/doers-doers/integration/broker.sock')

        smoke('connected')
        with self.assertRaisesRegex(AssertionError, 'not connected'):
            smoke('disconnected')
        with self.assertRaises(AssertionError):
            smoke('connected', 'unexpected-qr')

    def test_probes_must_pass_before_installation(self):
        relative = steve.stage(self.profile, self.policy, self.source)
        self.copy_home()
        before = steve.migration.read_config(self.root)
        self.probe.side_effect = OSError
        with self.assertRaises(OSError):
            steve.install(self.profile, relative)
        self.assertEqual(before, steve.migration.read_config(self.root))
