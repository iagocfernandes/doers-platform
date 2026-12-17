import hashlib
from pathlib import Path
import runpy
import tempfile
import unittest
from unittest.mock import patch


DIRECTORY = Path(__file__).parent
BUILDER = runpy.run_path(str(DIRECTORY / 'make-steve-whatsapp-bundle.py'))
INSTALLER = runpy.run_path(str(DIRECTORY / 'steve-whatsapp-release.py'))
Overlay = BUILDER['onboarding_overlay']
Release = INSTALLER['OnboardingRelease']
GLOBALS = Release.apply.__globals__


class BundleTest(unittest.TestCase):
    def test_live_changes_survive_and_inventory_rejects_tampering(self):
        filename = 'backend/tenant_integrations.py'
        before = b'live_option = "git"\n\n\n\ndef approved():\n    return "old"\n'
        live = before.replace(b'"git"', b'"installed"')
        new = before.replace(b'"old"', b'"new"')
        digest = hashlib.sha256(live).hexdigest()
        inventory = {'files': {'panel': {filename: digest}}}
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            captured = root / 'panel' / filename
            captured.parent.mkdir(parents=True)
            captured.write_bytes(live)
            with patch.dict(Overlay.__globals__, dict(
                ONBOARDING_SURFACES={'panel': (filename,)},
                blob=lambda ref, *_: before if ref == BUILDER['ONBOARDING_BASE'] else new,
            )):
                payload, entries = Overlay('candidate', inventory, root)
                self.assertEqual(payload[f'panel/{filename}'], live.replace(b'"old"', b'"new"'))
                self.assertEqual(entries['panel'][filename]['before'], digest)
                captured.write_bytes(b'changed')
                with self.assertRaisesRegex(ValueError, 'não corresponde.*panel/backend/tenant_integrations.py'):
                    Overlay('candidate', inventory, root)


class HostTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.release = Release.__new__(Release)
        self.release.root_source = root / 'observer-code'
        self.release.release = root
        self.release.state = root / 'state.json'
        self.release.commit = 'a' * 40
        self.release.approved_sha = 'b' * 64
        self.release.bases = INSTALLER['BASES']
        self.release.tags = {'settings': 'doers-platform:new-settings', 'panel': 'doers-platform:new-panel'}
        self.release.groups = {INSTALLER['TICKET_GROUP']: 921, INSTALLER['REPLAY_GROUP']: 922}
        self.release.observer_base = root / 'old-observer'
        self.release.pairing_unit = b'[Service]\n'
        self.release.cutover_manifest = b'{}\n'
        self.release.host = {
            INSTALLER['HOST_SOURCES'][INSTALLER['OBSERVER_FILE']]:
                b' --activation-status /var/lib/doers-whatsapp-native-activation/status.json\n',
            INSTALLER['HOST_SOURCES'][INSTALLER['TMPFILES']]:
                b'd /run/doers-whatsapp-pairing 0750 999 987 -\n',
            INSTALLER['ACTIVATION']: b'WorkingDirectory=/usr/local/lib/doers-whatsapp-activation\n',
            INSTALLER['ACTIVATION_TIMER']: b'[Timer]\n',
        }
        self.compose = root / 'compose.yml'
        self.slice = root / INSTALLER['SETTINGS_SLICE']
        self.settings = root / 'settings.conf'
        self.observer = root / 'observer.conf'
        self.observer_unit = root / INSTALLER['OBSERVER']
        pairing_dropin = root / 'pairing-before.conf'
        self.before = {
            self.compose: b'services:\n  panel:\n    image: doers-platform:gustavo-screen-0e4d3c0355fc\n'
                          b'    volumes:\n      - /base:/here:ro\n  unrelated:\n    image: doers-platform:other\n',
            self.settings: (b'[Service]\nExecStartPre=/usr/bin/install -d -m 0750 -o 999 -g 987 '
                            b'/run/doers-whatsapp-pairing\nExecStart=/usr/bin/docker run '
                            b'--mount=type=bind,src=/run/doers-whatsapp-pairing,dst=/run/doers-whatsapp-pairing,readonly '
                            b'doers-platform:original-whatsapp-number-bb7239e83597 backend.settings\n'),
            self.observer: f'[Service]\nWorkingDirectory={self.release.observer_base}\n'.encode(),
            self.observer_unit: b'ExecStart=/usr/bin/python3 -B -m backend.whatsapp_status_service --fixture\n',
            root / INSTALLER['PAIRING_UNIT']: b'[Service]\n# old\n',
            pairing_dropin: b'[Service]\nEnvironment=LD_PRELOAD=old\n',
            root / 'cutover.json': b'{"old": true}\n',
            root / INSTALLER['ACTIVATION']: None,
            root / INSTALLER['ACTIVATION_TIMER']: None,
            root / INSTALLER['TMPFILES'].name: None,
            self.slice: None,
        }
        self.release.config_hashes = {}
        for path, content in self.before.items():
            self.release.config_hashes[path] = None if content is None else INSTALLER['sha'](content)
            if content is not None:
                path.write_bytes(content)
                path.chmod(0o600)
                self.release.backup(path).write_bytes(content)
        self.events = []
        self.timer = 'inactive'
        self.pairing = 'inactive'
        test_globals = dict(COMPOSE=self.compose, SETTINGS_DROPIN=self.settings, OBSERVER_DROPIN=self.observer,
                            OBSERVER_FILE=self.observer_unit, PAIRING_FILE=root / INSTALLER['PAIRING_UNIT'],
                            PAIRING_PREDECESSOR_DROPIN=pairing_dropin,
                            CUTOVER_MANIFEST=root / 'cutover.json', SYSTEMD=root, TMPFILES=root / INSTALLER['TMPFILES'].name,
                            SETTINGS_SLICE_FILE=self.slice, check_path=lambda *args: None, trusted=lambda *args, **kwargs: None,
                            systemctl=self.systemctl, docker=lambda *args: '',
                            image_id=lambda ref: next(base[2] for base in self.release.bases.values() if base[1] == ref),
                            service_snapshot=lambda: {'gateway': 'fixture-start'})
        test_globals['HOST_SOURCES'] = {
            self.observer_unit: INSTALLER['HOST_SOURCES'][INSTALLER['OBSERVER_FILE']],
            root / INSTALLER['TMPFILES'].name: INSTALLER['HOST_SOURCES'][INSTALLER['TMPFILES']],
        }
        self.addCleanup(patch.stopall)
        patch.dict(GLOBALS, test_globals).start()
        for method in ('verify_staged', 'check', 'host_prerequisites', 'binding_base',
                       'no_pending_work', 'migrate_runtime', 'verify_isolation', 'verify_pairing_idle'):
            patch.object(self.release, method).start()
        self.switch = patch.object(self.release, 'switch', side_effect=lambda target, *_: self.events.append(('switch', target))).start()
        self.release.save(
            {'commit': self.release.commit, 'manifest_sha256': self.release.approved_sha, 'status': 'staged',
             'images': {'panel': 'fixture-panel', 'settings': 'fixture-settings'},
             'modes': {str(path): 0o600 for path, content in self.before.items() if content is not None}},
        )

    def systemctl(self, *args, **kwargs):
        if args[0] == 'show':
            if args[3] in ('MainPID', 'ControlPID'):
                return '0'
            if args[1] == INSTALLER['PAIRING_UNIT']:
                return self.pairing
            return self.timer if args[1] == INSTALLER['ACTIVATION_TIMER'] else 'inactive'
        self.events.append(args)
        if args[-1] == INSTALLER['ACTIVATION_TIMER']:
            self.timer = 'inactive' if args[0] == 'stop' else 'active'

    def assert_base(self):
        for path, before in self.before.items():
            actual = path.read_bytes() if path.exists() else None
            self.assertEqual(actual, before)

    def test_apply_checks_before_timer_and_rollback_preserves_previous_bytes(self):
        self.release.verify_isolation.side_effect = lambda: self.events.append(('verified',))
        self.assertEqual(self.release.apply()['status'], 'applied')
        compose = self.compose.read_text()
        panel, other = compose.split('  unrelated:')
        self.assertIn('group_add: ["921"]', panel)
        self.assertIn('/run/secrets/doers-whatsapp-owner-ticket:ro', panel)
        self.assertEqual(other, '\n    image: doers-platform:other\n')
        self.assertIn('--cgroup-parent=doerswhatsappsettings.slice', self.settings.read_text())
        self.assertLess(self.events.index(('verified',)), self.events.index(('enable', '--now', INSTALLER['ACTIVATION_TIMER'])))
        self.assertEqual(self.release.rollback()['status'], 'rolled_back')
        self.assertLess(self.events.index(('stop', INSTALLER['ACTIVATION_TIMER'])), self.events.index(('switch', False)))
        self.assert_base()

    def test_indentless_compose_volumes_and_restaging_after_rollback(self):
        raw = self.before[self.compose].replace(b'      - /base', b'    - /base')
        result = self.release.panel_compose(raw)
        self.assertIn(b'    volumes:\n    - /etc/doers/', result)
        self.assertIn(b':ro\n    - /base', result)
        self.release.apply()
        self.release.rollback()
        self.assertEqual(self.release.stage()['status'], 'staged')
        self.assertFalse(self.release.records()['arming'])
        self.assert_base()

    def test_failed_switch_restores_before_timer_opens(self):
        self.switch.side_effect = [RuntimeError('fixture-switch-failed'), None]
        with self.assertRaisesRegex(RuntimeError, 'fixture-switch-failed'):
            self.release.apply()
        self.assertEqual(self.release.records()['status'], 'rolled_back')
        self.assertFalse(any(event[0] == 'enable' for event in self.events))
        self.assert_base()

    def test_rollback_clears_an_executor_failure_without_a_running_process(self):
        def fail_pairing(target, *_):
            if target:
                self.pairing = 'failed'
                raise RuntimeError('fixture-pairing-failed')
        self.switch.side_effect = fail_pairing
        with self.assertRaisesRegex(RuntimeError, 'fixture-pairing-failed'):
            self.release.apply()
        self.assertIn(('reset-failed', INSTALLER['PAIRING_UNIT']), self.events)
        self.assertEqual(self.release.records()['status'], 'rolled_back')
        self.assert_base()

    def test_rollback_declines_concurrent_setup_or_pending_activation(self):
        self.release.apply()
        original = self.settings.read_bytes()
        self.settings.write_bytes(b'concurrent-settings')
        with self.assertRaisesRegex(RuntimeError, 'fora da publicação'):
            self.release.rollback()
        self.assertEqual(self.settings.read_bytes(), b'concurrent-settings')
        self.settings.write_bytes(original)
        self.release.no_pending_work.side_effect = RuntimeError('pending-activation')
        with self.assertRaisesRegex(RuntimeError, 'pending-activation'):
            self.release.rollback()
        self.assertEqual(self.timer, 'active')


if __name__ == '__main__':
    unittest.main()
