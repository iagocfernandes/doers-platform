import os
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import Mock

from backend.integration_profile_registry import start_registry
from backend.operations import BrokerError, OperationClient


@unittest.skipUnless(hasattr(socket, 'SO_PEERCRED'), 'Linux peer credentials required')
class ProfileRegistryTests(unittest.TestCase):
    def test_only_bound_identity_can_read_live_nonsecret_inventory(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'broker.sock'
            control = Mock()
            control.request.return_value = dict(profiles=['default', 'agent-two'], api_keys={'default': 'fixture'})
            server = start_registry(path, control, ('org', 'parent'), [os.getuid()])
            try:
                client = OperationClient(path)
                expected = dict(organization_id='org', agent_id='parent', profiles=['default', 'agent-two'])
                self.assertEqual(client.request('profiles_integration_registry', 'org', 'parent'), expected)
                for args in [('profiles_runtime', 'org', 'parent'), ('profiles_integration_registry', 'other', 'parent')]:
                    with self.assertRaises(BrokerError):
                        client.request(*args)
                control.request.assert_called_once_with('profiles_provider_registry', 'org', 'parent')
                control.request.return_value = dict(profiles=['default'])
                self.assertEqual(client.request('profiles_integration_registry', 'org', 'parent')['profiles'], ['default'])
            finally:
                server.shutdown()
                server.server_close()
