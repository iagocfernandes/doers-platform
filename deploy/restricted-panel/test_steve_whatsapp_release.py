import runpy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

RELEASE = runpy.run_path(str(Path(__file__).with_name('steve-whatsapp-release.py')))
Release = RELEASE['Release']
GLOBALS = Release.apply.__globals__


class ReleaseTransitionsTest(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        root = Path(self.directory.name)
        platform = root / 'platform'
        systemd = root / 'systemd'
        self.compose = platform / 'compose.yml'
        self.settings = systemd / (RELEASE['SETTINGS'] + '.d/70-doers-number.conf')
        self.observer = systemd / (RELEASE['OBSERVER'] + '.d/70-doers-number.conf')
        self.base_observer = platform / 'base'
        self.base_config = {
            self.compose: b'services:\n  panel:\n    image: doers-platform:gustavo-screen-0e4d3c0355fc\n',
            self.settings: (b'[Service]\nExecStart=\nExecStart=/usr/bin/docker run '
                            b'doers-platform:original-whatsapp-number-bb7239e83597 backend.test\n'),
            self.observer: f'[Service]\nWorkingDirectory={self.base_observer}\n'.encode(),
        }
        for file, value in self.base_config.items():
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_bytes(value)
            file.chmod(0o600 if file == self.compose else 0o644)
        self.release = Release.__new__(Release)
        self.release.release = platform / 'releases/feature'
        self.release.release.mkdir(parents=True)
        self.release.state = self.release.release / 'state.json'
        self.release.commit = '1' * 40
        self.release.approved_sha = '2' * 64
        self.release.data = {'ready_to_apply': True}
        self.release.bases = RELEASE['BASES']
        self.release.config_hashes = {path: RELEASE['sha'](data) for path, data in self.base_config.items()}
        self.release.pairing_unit = b'[Service]\n'
        self.release.cutover_manifest = b'{"fixture":true}\n'
        self.release.tags = {'panel': 'doers-platform:new-panel', 'settings': 'doers-platform:new-settings'}
        self.state = {'commit': self.release.commit, 'manifest_sha256': self.release.approved_sha, 'status': 'staged',
                      'images': {'panel': 'test-panel-id', 'settings': 'test-settings-id'}}
        self.release.save(self.state)
        self.binding_entry = {'organization_id': RELEASE['ORG'], 'agent_id': RELEASE['AGENT'],
                              'whatsapp_status_socket': str(RELEASE['SOCKETS'][RELEASE['OBSERVER']])}
        self.binding = json.dumps([self.binding_entry]).encode()
        self.pairing_file = systemd / RELEASE['PAIRING_UNIT']
        self.cutover_manifest = root / 'etc' / RELEASE['CUTOVER_MANIFEST'].name
        for path, data in self.base_config.items():
            self.release.release.joinpath(path.parent.name + '-' + path.name).write_bytes(data)
        changes = dict(COMPOSE=self.compose, OBSERVER_DROPIN=self.observer, SETTINGS_DROPIN=self.settings,
                       OBSERVER_BASE=self.base_observer,
                       PAIRING_FILE=self.pairing_file,
                       CUTOVER_MANIFEST=self.cutover_manifest,
                       CONFIG_HASHES={path: RELEASE['sha'](data) for path, data in self.base_config.items()},
                       trusted=lambda path, **kwargs: path.stat(),
                       service_snapshot=lambda: {'steve-gateway.service': 'same'},
                       binding_contents=lambda: self.binding,
                       replace_binding=self.replace_binding,
                       docker=lambda *arguments, **kwargs: '',
                       image_id=lambda ref: next(base[2] for base in RELEASE['BASES'].values() if base[1] == ref))
        self.addCleanup(patch.stopall)
        patch.dict(GLOBALS, changes).start()
        patch.object(self.release, 'verify_base').start()
        patch.object(self.release, 'verify_staged').start()
        patch.object(self.release, 'pairing_idle').start()
        patch.object(self.release, 'binding_base', side_effect=lambda state: self.binding).start()
        binding_target = RELEASE['binding_patch'](self.binding)
        patch.object(self.release, 'binding_backup', return_value=(self.binding, binding_target)).start()
        self.activate = patch.object(self.release, 'activate').start()
        self.verify = patch.object(self.release, 'verify_transition').start()

    def assert_base_config(self):
        self.assertEqual({path: path.read_bytes() for path in self.base_config}, self.base_config)
        self.assertEqual(self.binding, json.dumps([self.binding_entry]).encode())
        self.assertFalse(self.pairing_file.exists())
        self.assertFalse(self.cutover_manifest.exists())

    def replace_binding(self, before, after):
        self.assertEqual(self.binding, before)
        self.binding = after

    def test_apply_and_rollback_restore_exact_config(self):
        self.assertEqual(self.release.apply()['status'], 'applied')
        self.assertIn(b'image: doers-platform:new-panel', self.compose.read_bytes())
        self.assertIn(b'doers-platform:new-settings backend.test', self.settings.read_bytes())
        self.assertIn(b'readonly', self.settings.read_bytes())
        self.assertEqual(json.loads(self.binding)[0]['whatsapp_pairing_socket'], RELEASE['PAIRING_SOCKET'])
        self.assertEqual(self.cutover_manifest.stat().st_mode & 0o777, 0o600)
        self.assertIn(str(self.release.release / 'observer').encode(), self.observer.read_bytes())
        self.assertEqual(self.release.rollback()['status'], 'rolled_back')
        self.assert_base_config()
        self.assertEqual([call.args[0] for call in self.activate.call_args_list], [True, False])
        self.assertEqual([call.args[0] for call in self.verify.call_args_list], [True, False])

    def test_failed_activation_restores_base(self):
        self.activate.side_effect = [RuntimeError('Fixture failed'), None]
        with self.assertRaisesRegex(RuntimeError, 'Fixture failed'):
            self.release.apply()
        self.assert_base_config()
        self.assertEqual(self.release.records()['status'], 'rolled_back')

    def test_preparation_and_drift_do_not_change_live_config(self):
        self.release.data['ready_to_apply'] = False
        with self.assertRaisesRegex(RuntimeError, 'falta incorporar'):
            self.release.apply()
        self.assert_base_config()
        self.release.data['ready_to_apply'] = True
        self.compose.write_bytes(b'changed by another operation')
        with self.assertRaisesRegex(RuntimeError, 'mudou'):
            self.release.apply()
        self.assertEqual(self.compose.read_bytes(), b'changed by another operation')
        self.activate.assert_not_called()

    def test_rollback_declines_to_overwrite_followup_changes(self):
        self.release.apply()
        self.settings.write_bytes(b'unrelated follow-up')
        with self.assertRaisesRegex(RuntimeError, 'fora da operação'):
            self.release.rollback()
        self.assertEqual(self.settings.read_bytes(), b'unrelated follow-up')
        self.assertEqual(self.activate.call_count, 1)

    def test_binding_patch_changes_only_original_scope(self):
        other = dict(self.binding_entry, agent_id='other')
        output = RELEASE['binding_patch'](json.dumps([other, self.binding_entry]).encode())
        actual_other, target = json.loads(output)
        self.assertEqual(actual_other, other)
        self.assertEqual(target, dict(self.binding_entry, whatsapp_pairing_socket=RELEASE['PAIRING_SOCKET']))
        with self.assertRaisesRegex(RuntimeError, 'identifica um único'):
            RELEASE['binding_patch'](json.dumps([self.binding_entry, self.binding_entry]).encode())


if __name__ == '__main__':
    unittest.main()
