"""O que a sala de trabalho de um agente pode: tudo está no comando que cria o container."""
import importlib.util
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest

SPEC = importlib.util.spec_from_file_location('sala_do_agente', Path(__file__).parent / 'ops/sala-do-agente.py')
rooms = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(rooms)
PROFILE = 'agent-0123456789abcdef'


class AgentRoomTest(unittest.TestCase):
    def test_the_container_has_no_network_no_privileges_and_sees_only_its_own_folders(self):
        command = rooms.container(PROFILE, Path('/base'), Path('/midias'), 987)
        pairs = list(zip(command, command[1:]))
        for pair in (('--network', 'none'), ('--cap-drop', 'ALL'), ('--security-opt', 'no-new-privileges'), ('--user', '10999:987'),
                     ('--memory', '1g'), ('--memory-swap', '1g'), ('--pids-limit', '256')):
            self.assertIn(pair, pairs)
        self.assertIn('--read-only', command)
        self.assertFalse({'--privileged', '--cap-add', '--publish', '-p', '--device', '--pid', '--ipc', '--env', '--env-file'} & set(command))
        self.assertEqual([value for name, value in pairs if name == '--volume'],
                         [f'/base/{PROFILE}/porta:/run/sala', f'/base/{PROFILE}/regras:/etc/sala:ro',
                          f'/midias/salas/{PROFILE}:/midias/salas/{PROFILE}'])
        self.assertEqual(command[-1], rooms.image())

    def test_hermes_enters_by_the_socket_with_the_key_of_this_room(self):
        text = rooms.ssh_config(PROFILE, Path('/base') / PROFILE)
        self.assertIn(f'Host sala-{PROFILE}\n', text)
        # O que vem da sala é cortado do lado do servidor, onde o agente não alcança.
        self.assertIn(f'  ProxyCommand /usr/bin/python3 -I /base/{PROFILE}/porta.py /base/{PROFILE}/porta/porta.sock 268435456\n', text)
        self.assertIn('ForwardAgent no', text)
        server = (rooms.SOURCE / 'sshd_config').read_text()
        for rule in ('AllowTcpForwarding no', 'AllowAgentForwarding no', 'PasswordAuthentication no', 'PermitUserEnvironment no'):
            self.assertIn(rule, server)
        self.assertNotIn('AcceptEnv', server)

    def connection(self, limit):
        folder = tempfile.TemporaryDirectory(dir='/tmp')
        self.addCleanup(folder.cleanup)
        server = socket.socket(socket.AF_UNIX)
        self.addCleanup(server.close)
        server.bind(folder.name + '/s')
        server.listen()
        server.settimeout(20)
        process = subprocess.Popen([sys.executable, '-I', rooms.SOURCE / 'porta.py', folder.name + '/s', str(limit)],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        self.addCleanup(process.stdout.close)
        self.addCleanup(process.stdin.close)
        self.addCleanup(process.wait)
        self.addCleanup(process.kill)
        room = server.accept()[0]
        room.settimeout(20)
        self.addCleanup(room.close)
        return process, room

    def test_the_connection_carries_exactly_the_limit_and_then_closes_by_itself(self):
        process, room = self.connection(10_000)
        # Many small pieces: what counts is the bytes, not the reads. Hermes still has its side open.
        for _ in range(9_000):
            room.send(b'x')
        self.assertEqual(len(process.stdout.read(9_000)), 9_000)
        room.sendall(b'y' * 5_000)
        self.assertEqual(process.stdout.read(), b'y' * 1_000)
        self.assertEqual(process.wait(20), 0)

    def test_both_ways_work_and_hermes_leaving_ends_the_connection(self):
        process, room = self.connection(10_000)
        process.stdin.write(b'pedido')
        process.stdin.flush()
        self.assertEqual(room.recv(100), b'pedido')
        room.sendall(b'resposta')
        self.assertEqual(process.stdout.read(8), b'resposta')
        process.stdin.close()
        self.assertEqual(process.wait(20), 0)
        self.assertEqual(room.recv(100), b'')

    def test_only_agents_made_by_the_panel_have_a_room(self):
        for name in ('default', 'agent-ana', PROFILE + 'a', '../' + PROFILE, PROFILE + '\n'):
            self.assertIsNone(rooms.PROFILE.fullmatch(name))
        self.assertIsNotNone(rooms.PROFILE.fullmatch(PROFILE))


if __name__ == '__main__':
    unittest.main()
