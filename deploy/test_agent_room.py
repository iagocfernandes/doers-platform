"""O que a sala de trabalho de um agente pode: tudo está no comando que cria o container."""
import importlib.util
from pathlib import Path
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
        self.assertIn(f'  ProxyCommand /usr/bin/nc -N -U /base/{PROFILE}/porta/porta.sock | /usr/bin/dd bs=65536 '
                      'count=268435456 iflag=count_bytes status=none\n', text)
        self.assertIn('ForwardAgent no', text)
        server = (rooms.SOURCE / 'sshd_config').read_text()
        for rule in ('AllowTcpForwarding no', 'AllowAgentForwarding no', 'PasswordAuthentication no', 'PermitUserEnvironment no'):
            self.assertIn(rule, server)
        self.assertNotIn('AcceptEnv', server)

    def test_only_agents_made_by_the_panel_have_a_room(self):
        for name in ('default', 'agent-ana', PROFILE + 'a', '../' + PROFILE, PROFILE + '\n'):
            self.assertIsNone(rooms.PROFILE.fullmatch(name))
        self.assertIsNotNone(rooms.PROFILE.fullmatch(PROFILE))


if __name__ == '__main__':
    unittest.main()
