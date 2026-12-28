"""Troca dos ajustes pelo plugin, em uma raiz de teste com arquivos fictícios."""
import contextlib
import importlib.util
import io
from pathlib import Path
import tempfile
import unittest
from unittest import mock

import yaml

SPEC = importlib.util.spec_from_file_location('plugin_doers_switch', Path(__file__).parent / 'ops/plugin-doers.py')
switch = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(switch)
CONFIG = 'model:\n    default: x   # comentário\nplugins:\n    enabled:\n        - roteador\n    disabled: []\noutro: 1\n'


class SwitchTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.sut, patched = switch.Switch(self.root), {}
        for name, (_, _, block) in switch.PATCHED.items():
            clean = f'# {name}\nantes = 1\ndepois = 2\n'
            dirty = clean.replace('depois', block + 'depois')
            self.write(self.sut.code / name, dirty)
            patched[name] = (switch.sha(dirty.encode()), switch.sha(clean.encode()), block)
        self.enterContext(mock.patch.object(switch, 'PATCHED', patched))
        self.write(self.sut.drop_in, switch.DROP_IN_BEFORE)
        self.write(self.sut.home / 'config.yaml', CONFIG)
        self.write(self.sut.home / 'profiles/agente/config.yaml', 'model: y\n')
        self.before = self.files()

    @staticmethod
    def write(path, text):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        path.chmod(0o600)

    def files(self):
        return {str(p.relative_to(self.root)): (p.read_bytes(), p.stat().st_mode) for p in self.root.rglob('*')
                if p.is_file() and 'private-backups' not in p.parts}

    def quiet(self, call):
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            return call()

    def test_install_and_undo(self):
        self.sut.install()
        self.assertEqual(self.sut.state(), 'plugin')
        self.assertEqual((self.sut.home / 'config.yaml').read_text(),
                         CONFIG.replace('- roteador\n', '- roteador\n        - doers-painel\n'))
        for home in self.sut.homes().values():
            self.assertTrue((home / 'plugins/doers-painel/plugin.yaml').is_file())
        self.assertNotIn('BindReadOnlyPaths', self.sut.drop_in.read_text())
        self.assertIn('DOERS_CHIEF_WHATSAPP_SOCKET', self.sut.drop_in.read_text())
        with self.assertRaises(switch.Stop):
            self.sut.install()
        self.sut.undo()
        self.assertEqual(self.files(), self.before)
        self.sut.install()  # A volta libera uma nova instalação.

    def test_failure_at_any_write_undoes_everything(self):
        real, writes = switch.replace, 5
        for failing in range(writes):
            count = iter(range(100))

            def fragile(path, raw, count=count, failing=failing):
                if next(count) == failing:
                    raise OSError('disco cheio')
                real(path, raw)
            with self.subTest(failing=failing), mock.patch.object(switch, 'replace', fragile):
                with self.assertRaises(OSError):
                    self.quiet(self.sut.install)
                self.assertEqual(self.files(), self.before)

    def test_undo_keeps_later_configuration_changes(self):
        self.sut.install()
        for home in self.sut.homes().values():
            config = home / 'config.yaml'
            config.write_text('novo: true\n' + config.read_text())
        self.quiet(self.sut.undo)
        self.assertEqual((self.sut.home / 'config.yaml').read_text(), 'novo: true\n' + CONFIG)
        self.assertEqual((self.sut.home / 'profiles/agente/config.yaml').read_text(), 'novo: true\nmodel: y\n')

    def test_undo_refuses_after_a_hermes_update(self):
        self.sut.install()
        (self.sut.code / next(iter(switch.PATCHED))).write_text('# versão nova\n')
        updated = self.files()
        with self.assertRaises(switch.Stop):
            self.sut.undo()
        self.assertEqual(self.files(), updated)

    def test_undo_when_hermes_rewrote_the_configuration(self):
        self.sut.install()
        config = self.sut.home / 'profiles/agente/config.yaml'
        config.write_text('model: y\nplugins:\n    enabled:\n        - doers-painel\n')
        self.quiet(self.sut.undo)
        self.assertEqual(config.read_text(), 'model: y\nplugins:\n    enabled: []\n')

    def test_undo_checks_every_agent_before_writing(self):
        self.sut.install()
        (self.sut.home / 'profiles/agente/config.yaml').write_text('a: [\n')
        before = self.files()
        with self.assertRaises(switch.Stop):
            self.quiet(self.sut.undo)
        self.assertEqual(self.files(), before)

    def test_stops_before_writing_where_the_agent_cannot(self):
        folder = (self.sut.code / next(iter(switch.PATCHED))).parent
        for step in (self.sut.install, self.sut.undo):
            before = self.files()
            folder.chmod(0o555)
            with self.subTest(step=step.__name__), self.assertRaisesRegex(switch.Stop, 'não pode gravar'):
                self.quiet(step)
            folder.chmod(0o755)
            self.assertEqual(self.files(), before)
            self.quiet(step)
        homes, info = self.sut.homes(), mock.Mock(st_uid=-1, st_gid=-1)
        with mock.patch.object(switch.Path, 'lstat', return_value=info), self.assertRaisesRegex(switch.Stop, 'dono diferente'):
            self.sut.writable(homes)

    def test_stops_before_writing_when_plugin_folders_are_closed(self):
        self.write(self.sut.home / 'plugins/outro/plugin.yaml', 'name: outro\n')
        before = self.files()
        for step, name in ((self.sut.install, ''), (self.sut.undo, 'doers-painel/__pycache__')):
            folder = self.sut.home / 'plugins' / name
            folder.mkdir(exist_ok=True)
            now = self.files()
            folder.chmod(0o555)
            with self.subTest(step=step.__name__), self.assertRaisesRegex(switch.Stop, 'não pode gravar'):
                self.quiet(step)
            folder.chmod(0o755)
            self.assertEqual(self.files(), now)
            self.quiet(step)
        self.assertEqual(self.files(), before)

    def test_full_disk_with_nothing_changed_undoes_cleanly(self):
        with mock.patch.object(switch, 'replace', side_effect=OSError('disco cheio')), self.assertRaises(OSError):
            self.quiet(self.sut.install)
        self.assertEqual(self.files(), self.before)
        self.assertFalse(self.sut.backup.exists())
        self.quiet(self.sut.install)

    def test_refuses_links_made_by_the_agent(self):
        outside, home = self.root / 'fora', self.sut.home
        self.write(outside / 'config.yaml', 'segredo: 1\n')
        for path, target in ((home / 'plugins', outside), (home / 'profiles/outro', outside),
                             (home / 'profiles/agente/config.yaml', outside / 'config.yaml')):
            kept = path.read_text() if path.is_file() else None
            path.unlink(missing_ok=True)
            path.symlink_to(target)
            with self.subTest(path=path.name), self.assertRaises(switch.Stop):
                self.sut.install()
            self.assertEqual([p.name for p in outside.iterdir()], ['config.yaml'])
            path.unlink()
            if kept is not None:
                self.write(path, kept)
        self.assertEqual((outside / 'config.yaml').read_text(), 'segredo: 1\n')

    def test_interrupted_write_leaves_nothing_behind(self):
        self.sut.install()
        for folder in (self.sut.home, self.sut.drop_in.parent):
            self.write(folder / (switch.TEMPORARY + 'x'), 'sobra')
        self.sut.undo()
        self.assertEqual(self.files(), self.before)
        self.assertFalse((self.sut.home / 'plugins').exists())

    def test_refuses_what_it_does_not_know(self):
        name = next(iter(switch.PATCHED))
        for path in (self.sut.code / name, self.sut.drop_in):
            original = path.read_text()
            path.write_text(original + '# outra versão\n')
            with self.subTest(path=path.name), self.assertRaises(switch.Stop):
                self.sut.install()
            path.write_text(original)
        self.assertEqual(self.files(), self.before)
        self.assertFalse(self.sut.backup.exists())

    def test_running_gateway_blocks_the_real_server(self):
        self.sut.real = True
        answer = mock.Mock(stdout='active\n')
        with mock.patch.object(switch.subprocess, 'run', return_value=answer), self.assertRaises(switch.Stop):
            self.sut.install()
        self.assertEqual(self.files(), self.before)

    def older(self):
        """Todos os agentes com uma versão anterior do plugin, com um arquivo que a nova não tem."""
        self.sut.install()
        for home in self.sut.homes().values():
            self.write(home / 'plugins/doers-painel/__init__.py', 'versao = 1\n')
            self.write(home / 'plugins/doers-painel/extra/antigo.txt', 'x')
        return self.files()

    def test_interrupted_swap_leaves_nothing_where_hermes_looks_for_plugins(self):
        self.older()
        rename, calls = switch.Path.rename, []

        def stop(path, target):
            calls.append(path)
            if len(calls) == 2:
                raise KeyboardInterrupt
            return rename(path, target)
        with mock.patch.object(switch.Path, 'rename', stop), self.assertRaises(KeyboardInterrupt):
            self.sut.swap(self.sut.homes(), self.sut.files)
        left = [name for name in self.files() if switch.TEMPORARY in name]
        self.assertTrue(left)
        self.assertFalse([name for name in left if 'plugins/' + switch.TEMPORARY in name])
        self.sut.swap(self.sut.homes(), self.sut.files)
        self.assertFalse([name for name in self.files() if switch.TEMPORARY in name])

    def test_update_changes_only_the_plugin_and_can_be_undone(self):
        with self.assertRaises(switch.Stop):
            self.quiet(self.sut.update)  # Ainda não instalado.
        before = self.older()
        with self.assertRaises(switch.Stop):
            self.sut.undo_update()
        self.sut.update()
        self.assertEqual(self.sut.state(), 'plugin')
        after, inside = self.files(), lambda name: 'plugins/doers-painel' in name
        self.assertEqual({k: v for k, v in after.items() if not inside(k)}, {k: v for k, v in before.items() if not inside(k)})
        self.assertFalse(any('antigo' in name or switch.TEMPORARY in name for name in after))
        with self.assertRaises(switch.Stop):
            self.sut.update()
        self.sut.undo_update()
        self.assertEqual(self.files(), before)
        self.sut.update()
        self.sut.undo()  # Desinstalar continua valendo depois de atualizar.
        self.assertEqual(self.files(), self.before)

    def test_update_that_fails_midway_puts_the_old_version_back(self):
        before, real = self.older(), Path.rename
        for failing in range(4):
            count = iter(range(100))

            def fragile(path, target, count=count, failing=failing):
                if next(count) == failing:
                    raise OSError('disco cheio')
                return real(path, target)
            with self.subTest(failing=failing), mock.patch.object(switch.Path, 'rename', fragile), self.assertRaises(OSError):
                self.quiet(self.sut.update)
            self.assertEqual(self.files(), before)

    def test_update_refuses_links_mixed_versions_and_a_running_gateway(self):
        before = self.older()
        folder = self.sut.home / 'profiles/agente/plugins/doers-painel'
        self.write(folder / '__init__.py', 'versao = 0\n')
        with self.assertRaises(switch.Stop):
            self.sut.update()
        self.write(folder / '__init__.py', 'versao = 1\n')
        (folder / 'atalho').symlink_to(self.sut.home / 'config.yaml')
        with self.assertRaises(switch.Stop):
            self.sut.update()
        (folder / 'atalho').unlink()
        self.sut.real = True
        with mock.patch.object(switch.subprocess, 'run', return_value=mock.Mock(stdout='active\n')), self.assertRaises(switch.Stop):
            self.sut.update()
        self.assertEqual(self.files(), before)

    def test_activation_changes_only_the_list(self):
        for text in (CONFIG, '', 'a: 1\n', 'a: 1', 'plugins:\n  enabled:\n  - um\n'):
            with self.subTest(text=text):
                on = switch.activate(text, True)
                self.assertIn('doers-painel', yaml.safe_load(on)['plugins']['enabled'])
                self.assertEqual(switch.activate(on, True), on)
                self.assertEqual(switch.activate(on, False).rstrip('\n'), text.rstrip('\n'))
        self.assertEqual(switch.activate('plugins:\n  enabled: []\n  disabled: []\n', True),
                         'plugins:\n  enabled:\n  - doers-painel\n  disabled: []\n')
        for text in ('plugins: {enabled: [um]}\n', 'plugins:\n  disabled: []\n', 'a: [\n', '- lista\n', 'plugins:\n  enabled: 5\n', CONFIG.replace('\n', '\r\n')):
            with self.subTest(text=text), self.assertRaises(switch.Stop):
                switch.activate(text, True)


if __name__ == '__main__':
    unittest.main()
