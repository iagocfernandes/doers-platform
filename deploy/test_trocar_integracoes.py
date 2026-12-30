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
        self.assertEqual(ops.drop_in(['80-x.conf', '96-main-f4a4017.conf', '97-main-4b90cf2.conf'], 'c' * 40), '98-main-ccccccc.conf')
        self.assertEqual(ops.drop_in([], 'c' * 40), '01-main-ccccccc.conf')
        with self.assertRaises(ops.Stop):
            ops.drop_in(['99-x.conf'], 'c' * 40)

    def test_the_rehearsal_never_touches_the_real_state_or_addresses(self):
        states, sockets = ({unit: Path('/copia') / kind / unit for unit in ops.STATE} for kind in ('estado', 'porta'))
        for unit in ops.STATE:
            command = ' '.join(ops.rehearsal(line(unit, NEW), unit, states, sockets))
            self.assertIn(f'--name ensaio-{unit} ', command)
            for real in (*ops.STATE.values(), *ops.RUN.values()):
                self.assertNotIn(f'src={real},', command)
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
            ops.copy_state(source, target)
            copy = sqlite3.connect(target / 'c.sqlite')
            self.addCleanup(copy.close)
            self.assertEqual(copy.execute('SELECT v FROM t').fetchall(), [(7,)])
            self.assertEqual((target / 'vault/k').stat().st_mode & 0o777, 0o600)

    def test_a_failed_check_puts_the_previous_version_back(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            state = {unit: root / 'state' / unit for unit in ops.STATE}
            for unit, path in state.items():
                path.mkdir(parents=True)
                (root / 'units' / f'{unit}.service.d').mkdir(parents=True)
            (root / 'backups').mkdir()
            release = root / 'release.json'
            release.write_text(f'{{"commit": "{"c" * 40}", "panel_image": "{NEW}"}}')
            calls = []

            commands = {unit: line(unit) for unit in ops.STATE}

            def run(*command, check=True):
                calls.append(command)
                return commands[command[2]] if command[1] == 'cat' else ''
            with patch.multiple(ops, UNITS=root / 'units', BACKUPS=root / 'backups', RELAYS=root / 'relays', STATE=state, run=run, wait=lambda *_: None):
                switch = ops.Switch(release)
                with patch.object(ops, 'checked', return_value=False), self.assertRaisesRegex(ops.Stop, 'conferência'):
                    switch.switch()
                self.assertEqual(switch.mine(), [])
                self.assertEqual([call[2] for call in calls if call[1] == 'restart'], [ops.GUIDED, ops.SETTINGS, ops.RELAY] * 2)
                with patch.multiple(ops, checked=lambda *_: True, BACKUPS=root / 'units'):
                    switch.switch()
                self.assertEqual(len(switch.mine()), 3)
                self.assertIn(NEW, (root / 'units' / f'{ops.GUIDED}.service.d/01-main-ccccccc.conf').read_text())
                with self.assertRaisesRegex(ops.Stop, 'já foi trocada'):
                    switch.switch()
                switch.undo()
                self.assertEqual(switch.mine(), [])


if __name__ == '__main__':
    unittest.main()
