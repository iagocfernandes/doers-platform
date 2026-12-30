"""Troca dos serviços de integração: o que dá para provar sem o servidor."""
import importlib.util
import os
from pathlib import Path
import socket
import sqlite3
from tempfile import TemporaryDirectory
import threading
import time
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('trocar_integracoes', Path(__file__).with_name('ops') / 'trocar-integracoes.py')
ops = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ops)
OLD, NEW = (f'ghcr.io/iagocfernandes/doers-platform@sha256:{digit * 64}' for digit in 'ab')


def line(unit, image=OLD):
    return (f'ExecStart=/usr/bin/docker run --rm --name {unit} --mount type=bind,src={ops.STATE[unit]},dst=/private/state '
            f'--mount type=bind,src={ops.RUN[ops.GUIDED]},dst=/run/guided,readonly --mount type=bind,src={ops.RUN[unit]},dst=/run/own {image} python -m backend.x')


class SwitchTests(unittest.TestCase):
    def test_only_the_image_of_the_command_in_use_changes(self):
        text = 'ExecStart=/usr/bin/docker run antigo python -m backend.x\nExecStart=\n' + line(ops.GUIDED) + '\n'
        found = ops.current(text)
        self.assertEqual(ops.with_image(found, NEW), line(ops.GUIDED, NEW))
        for wrong in (OLD, 'outra/imagem@sha256:' + 'b' * 64, NEW + ' --privileged'):
            with self.assertRaises(ops.Stop):
                ops.with_image(found, wrong)
        with self.assertRaises(ops.Stop):
            ops.current('ExecStart=/usr/bin/docker run antigo python -m backend.x\n')

    def test_the_new_file_wins_over_the_ones_already_there(self):
        for names in ([], ['80-x.conf', '97-main-4b90cf2.conf'], ['99-20261230T160500-main-4b90cf2.conf', '99-z.conf.voltando']):
            with patch.object(ops.time, 'gmtime', return_value=time.gmtime(1798900000)):
                chosen = ops.drop_in(names, 'c' * 40)
            self.assertRegex(chosen, r'^99-2027[0-9]{4}T[0-9]{6}-main-ccccccc\.conf$')
            self.assertEqual(max([*(name for name in names if name.endswith('.conf')), chosen]), chosen)
        for names in (['99-x.conf'], ['97-x.conf', 'override.conf']):
            with self.subTest(names), self.assertRaises(ops.Stop):
                ops.drop_in(names, 'c' * 40)

    def test_the_rehearsal_never_touches_the_real_state_or_addresses(self):
        states, sockets = ({unit: Path('/copia') / kind / unit for unit in ops.STATE} for kind in ('estado', 'porta'))
        for unit in ops.STATE:
            command = ' '.join(ops.rehearsal(line(unit, NEW), unit, states, sockets))
            self.assertIn(f'--name ensaio-{unit} ', command)
            for real in (*ops.STATE.values(), *ops.RUN.values()):
                self.assertNotIn(f'src={real},', command)
        real, run = ops.STATE[ops.GUIDED], ops.RUN[ops.GUIDED]
        for extra in (f'--mount  type=bind,source={real},dst=/x', f'-v {real}:/x', f'--volume={real}:/x', f'--mount type=bind,source={real},dst=/x', f'--mount type=bind,dst=/x,src={real}',
                      f'--mount type=bind,src={real}/vault,dst=/x', f'--mount type=bind,src={run}/broker.sock,dst=/x,readonly',
                      f'--mount type=bind,src={real.parent},dst=/x,readonly', '--mount type=bind,src=/outra,dst=/x', '--mount type=bind,dst=/x'):
            with self.subTest(extra), self.assertRaises(ops.Stop):
                ops.rehearsal(line(ops.GUIDED).replace('--rm ', f'--rm {extra} '), ops.GUIDED, states, sockets)
        ops.rehearsal(line(ops.GUIDED).replace('--rm ', f'--rm --mount type=bind,src=/config.json,dst={run},readonly '), ops.GUIDED, states, sockets)
        with self.assertRaises(ops.Stop):
            ops.rehearsal(line(ops.GUIDED).replace('--name ', '--name='), ops.GUIDED, states, sockets)

    def test_an_address_left_behind_is_not_a_service_that_is_ready(self):
        with TemporaryDirectory(prefix='ti-', dir='/tmp') as directory:
            path = Path(directory) / 's.sock'
            with socket.socket(socket.AF_UNIX) as gone:
                gone.bind(str(path))
            self.assertTrue(path.is_socket())
            with self.assertRaises(ops.Stop):
                ops.wait(path, .6)
            opened = []

            def open_later():
                time.sleep(.8)
                path.unlink()
                server = socket.socket(socket.AF_UNIX)
                self.addCleanup(server.close)
                server.bind(str(path))
                server.listen()
                opened.append(time.monotonic())
            threading.Thread(target=open_later).start()
            ops.wait(path, 10)
            self.assertTrue(opened)

    def test_the_copy_has_what_was_still_in_the_journal(self):
        with TemporaryDirectory() as directory:
            source, target = Path(directory) / 'a', Path(directory) / 'b'
            (source / 'vault').mkdir(parents=True)
            (source / 'vault/k').write_text('x')
            os.chmod(source / 'vault/k', 0o600)
            db = sqlite3.connect(source / 'c.sqlite')
            self.addCleanup(db.close)
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE t(v)')
            db.execute('INSERT INTO t VALUES(7)')
            db.commit()
            saving = sqlite3.connect(source / 'd.sqlite', isolation_level=None)
            self.addCleanup(saving.close)
            for step in ('CREATE TABLE t(v)', 'INSERT INTO t VALUES(1)', 'BEGIN IMMEDIATE', 'INSERT INTO t VALUES(2)'):
                saving.execute(step)
            self.assertTrue((source / 'd.sqlite-journal').exists())
            ops.copy_state(source, target)
            self.assertFalse((target / 'd.sqlite-journal').exists())
            half = sqlite3.connect(target / 'd.sqlite')
            self.addCleanup(half.close)
            self.assertEqual(half.execute('SELECT v FROM t').fetchall(), [(1,)])
            copy = sqlite3.connect(target / 'c.sqlite')
            self.addCleanup(copy.close)
            self.assertEqual(copy.execute('SELECT v FROM t').fetchall(), [(7,)])
            self.assertEqual((target / 'vault/k').stat().st_mode & 0o777, 0o600)

    def server(self):
        """Um servidor de mentira: guarda os pedidos e sabe qual imagem está no ar pelo arquivo que vence."""
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root, calls, broken = Path(directory.name), [], set()
        state, commands = {unit: root / 'state' / unit for unit in ops.STATE}, {unit: line(unit) for unit in ops.STATE}
        for unit, path in state.items():
            path.mkdir(parents=True)
            (root / 'units' / f'{unit}.service.d').mkdir(parents=True)
        (root / 'backups').mkdir()
        release = root / 'release.json'
        release.write_text(f'{{"commit": "{"c" * 40}", "panel_image": "{NEW}"}}')
        up = dict.fromkeys(ops.STATE, OLD)

        def run(*command, check=True):
            calls.append(command)
            if command[1] == 'cat':
                return commands[command[2]]
            if command[1] == 'restart':
                if command[2] in broken:
                    raise ops.Stop('não reiniciou')
                files = sorted((root / 'units' / f'{command[2]}.service.d').glob('*.conf'))
                up[command[2]] = NEW if files and NEW in files[-1].read_text() else OLD
            if command[:2] == ('docker', 'inspect'):
                return up[command[4]]
            return 'sha256:x' if command[1] == 'image' else ''
        patcher = patch.multiple(ops, UNITS=root / 'units', BACKUPS=root / 'backups', RELAYS=root / 'relays', STATE=state, run=run,
                                 wait=lambda *_: None, calm=lambda: None)
        patcher.start()
        self.addCleanup(patcher.stop)
        return ops.Switch(release), calls, broken, up, root

    def test_a_failed_check_puts_the_previous_version_back(self):
        switch, calls, _, up, root = self.server()
        with patch.object(ops, 'checked', return_value=False), self.assertRaisesRegex(ops.Stop, 'conferência'):
            switch.switch()
        self.assertEqual((switch.mine(), set(up.values())), ([], {OLD}))
        self.assertEqual([call[2] for call in calls if call[1] == 'restart'], [ops.GUIDED, ops.SETTINGS, ops.RELAY] * 2)
        with patch.multiple(ops, checked=lambda *_: True, BACKUPS=root):
            switch.switch()
        self.assertEqual((len(switch.mine()), up[ops.GUIDED], up[ops.SETTINGS]), (3, NEW, NEW))
        with self.assertRaisesRegex(ops.Stop, 'já foi trocada'):
            switch.switch()
        switch.undo()
        self.assertEqual((switch.mine(), up[ops.GUIDED], up[ops.SETTINGS]), ([], OLD, OLD))

    def test_the_way_back_does_not_need_who_is_watching(self):
        switch, _, _, up, _ = self.server()
        reader, writer = os.pipe()
        os.close(reader)
        with os.fdopen(writer, 'w') as gone, patch('sys.stdout', gone), patch('sys.stderr', gone), \
                patch.object(ops, 'checked', return_value=False), self.assertRaises(ops.Stop):
            switch.switch()
        self.assertEqual((switch.mine(), up[ops.GUIDED], up[ops.SETTINGS]), ([], OLD, OLD))

    def test_a_way_back_that_stumbles_goes_on_and_can_be_repeated(self):
        switch, calls, broken, up, _ = self.server()
        with patch.object(ops, 'checked', return_value=True):
            switch.switch()
        broken.add(ops.GUIDED)
        calls.clear()
        with self.assertRaisesRegex(ops.Stop, 'rode voltar de novo'):
            switch.undo()
        self.assertEqual([call[2] for call in calls if call[1] == 'restart'], [ops.GUIDED, ops.SETTINGS, ops.RELAY])
        self.assertEqual((up[ops.SETTINGS], len(switch.mine())), (OLD, 3))
        broken.clear()
        switch.undo()
        self.assertEqual((switch.mine(), up[ops.GUIDED]), ([], OLD))

    def test_a_refused_name_restarts_nothing(self):
        switch, calls, _, _, root = self.server()
        (root / 'units' / f'{ops.SETTINGS}.service.d' / 'override.conf').write_text('')
        with self.assertRaisesRegex(ops.Stop, 'venceria'):
            switch.switch()
        self.assertEqual((switch.mine(), [call for call in calls if call[1] == 'restart']), ([], []))

    def test_the_image_in_use_must_be_the_one_of_the_release(self):
        switch, _, _, _, _ = self.server()
        with patch.object(ops, 'checked', return_value=True), patch.object(switch, 'running', return_value=[OLD, NEW]), self.assertRaises(ops.Stop):
            switch.switch()


if __name__ == '__main__':
    unittest.main()
