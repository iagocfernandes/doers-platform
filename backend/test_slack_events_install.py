"""The Slack receiver remains local and disabled until a private opt-in exists."""
import json
from pathlib import Path
import tempfile
import unittest

from backend.slack_events_install import OFFICE_SOCKET, receiver_command

ORG_A = '11111111-1111-4111-8111-111111111111'
AGENT_A = '22222222-2222-4222-8222-222222222222'


class SlackEventsInstallTests(unittest.TestCase):
    def config(self, root, **changes):
        value = dict(organization_id=ORG_A, agent_id=AGENT_A, app_id='A_DOERS',
                     team_id='T_DOERS', signing_secret='fixture-signing-secret',
                     office_socket=OFFICE_SOCKET) | changes
        path = Path(root) / 'slack-events.json'
        path.write_text(json.dumps(value), encoding='utf-8')
        path.chmod(0o600)
        return path

    def test_disabled_does_not_read_or_start_receiver(self):
        with tempfile.TemporaryDirectory() as temporary:
            self.assertIsNone(receiver_command(['python', '-S', '-m'], temporary, None))
            self.assertIsNone(receiver_command(['python', '-S', '-m'], temporary, '0'))

    def test_enabled_uses_only_fixed_loopback_and_office_socket(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = self.config(temporary)
            command = receiver_command(['python', '-S', '-m'], temporary, '1')
            self.assertEqual(command, ['python', '-S', '-m', 'backend.slack_events_http',
                                       '--config', str(path), '--host', '127.0.0.1', '--port', '8662'])

    def test_enabled_rejects_missing_permissive_symlink_or_wrong_socket_config(self):
        with tempfile.TemporaryDirectory() as temporary:
            with self.assertRaisesRegex(ValueError, 'private Slack'):
                receiver_command(['python'], temporary, '1')
            path = self.config(temporary)
            path.chmod(0o640)
            with self.assertRaisesRegex(ValueError, 'private Slack'):
                receiver_command(['python'], temporary, '1')
            path.chmod(0o600)
            self.config(temporary, office_socket='/other/office.sock')
            with self.assertRaisesRegex(ValueError, 'private Slack'):
                receiver_command(['python'], temporary, '1')
            path.unlink()
            target = Path(temporary) / 'private.json'
            target.write_text('{}', encoding='utf-8')
            target.chmod(0o600)
            path.symlink_to(target)
            with self.assertRaisesRegex(ValueError, 'private Slack'):
                receiver_command(['python'], temporary, '1')


if __name__ == '__main__':
    unittest.main()
