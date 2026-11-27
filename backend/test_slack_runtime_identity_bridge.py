"""Offline tests for the read-only Hermes Slack identity bridge."""
import asyncio
import hashlib
import importlib.util
import json
from pathlib import Path
import socketserver
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from backend.slack_runtime_identity_client import SlackRuntimeIdentityClient
from deploy.tenants import slack_runtime_identity_overlay as overlay


ORG = '11111111-1111-1111-1111-111111111111'
AGENT = '22222222-2222-2222-2222-222222222222'
TEAM, CHANNEL, ACTOR, BOT = 'T_FIXTURE', 'C_ALLOWED', 'U_ALLOWED', 'U_EXECUTOR'


def plugin_module():
    path = (Path(__file__).parents[1] / 'deploy/hermes-plugins/'
            'doers-slack-runtime-identity/__init__.py')
    spec = importlib.util.spec_from_file_location('doers_slack_runtime_identity_fixture', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ClientServer(socketserver.StreamRequestHandler):
    calls = []

    def handle(self):
        body = json.loads(self.rfile.readline(4097))
        self.calls.append(body)
        if body['operation'] == 'auth_test':
            data = {'ok': True, 'team_id': TEAM, 'user_id': BOT}
        else:
            data = {'ok': True, 'members': [ACTOR, BOT],
                    'response_metadata': {'next_cursor': ''}}
        self.wfile.write(json.dumps({'ok': True, 'data': data}).encode() + b'\n')


class FakeSlackClient:
    async def auth_test(self):
        return {'ok': True, 'team_id': TEAM, 'user_id': BOT, 'token': 'must-not-leak'}

    async def conversations_members(self, **kwargs):
        return {'ok': True, 'members': [ACTOR, BOT, 'U_UNBOUND'],
                'response_metadata': {'next_cursor': 'next'}, 'private': 'must-not-leak'}


class SlackRuntimeIdentityBridgeTests(unittest.TestCase):
    def binding(self):
        return {'organization_id': ORG, 'agent_id': AGENT, 'profile_id': 'sales',
                'team_id': TEAM, 'channel_id': CHANNEL, 'binding_id': 'sales-team'}

    def test_client_sends_only_fixed_binding_and_read_operations(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = str(Path(temporary) / 'identity.sock')
            ClientServer.calls = []
            server = socketserver.UnixStreamServer(path, ClientServer)
            worker = threading.Thread(target=server.serve_forever)
            worker.start()
            try:
                client = SlackRuntimeIdentityClient(path, [self.binding()])
                self.assertEqual(client.auth_test(
                    organization_id=ORG, agent_id=AGENT, profile_id='sales')['user_id'], BOT)
                members = client.conversations_members(
                    organization_id=ORG, agent_id=AGENT, profile_id='sales', team_id=TEAM,
                    channel_id=CHANNEL, cursor='', limit=200)
                self.assertEqual(members['members'], [ACTOR, BOT])
                self.assertEqual([call['operation'] for call in ClientServer.calls],
                                 ['auth_test', 'conversations_members'])
                self.assertNotIn('text', json.dumps(ClientServer.calls))
                with self.assertRaisesRegex(RuntimeError, 'scope_mismatch'):
                    client.conversations_members(
                        organization_id=ORG, agent_id=AGENT, profile_id='sales', team_id=TEAM,
                        channel_id='C_OTHER', cursor='', limit=200)
            finally:
                server.shutdown()
                worker.join()
                server.server_close()

    def test_plugin_filters_members_and_never_exposes_token_or_unbound_users(self):
        module = plugin_module()
        config = {'socket_path': '/tmp/not-started.sock', 'peer_uid': 1,
                  'socket_mode': 0o600, 'socket_gid': -1,
                  'bindings': {'sales-team': {'binding_id': 'sales-team', 'team_id': TEAM,
                                              'channel_id': CHANNEL,
                                              'allowed_user_ids': frozenset({ACTOR})}}}
        client = FakeSlackClient()
        adapter = SimpleNamespace(_get_client=lambda channel, team_id=None: client)
        bridge = module._Bridge(adapter, config)

        async def exercise():
            identity = await bridge._dispatch(
                {'v': 1, 'operation': 'auth_test', 'binding_id': 'sales-team'})
            members = await bridge._dispatch(
                {'v': 1, 'operation': 'conversations_members', 'binding_id': 'sales-team',
                 'cursor': '', 'limit': 200})
            return identity, members

        identity, members = asyncio.run(exercise())
        self.assertEqual(identity, {'ok': True, 'team_id': TEAM, 'user_id': BOT})
        self.assertEqual(members['members'], [ACTOR, BOT])
        self.assertNotIn('token', identity)
        self.assertNotIn('U_UNBOUND', members['members'])
        with self.assertRaises(ValueError):
            asyncio.run(bridge._dispatch(
                {'v': 1, 'operation': 'send', 'binding_id': 'sales-team', 'text': 'no'}))

    def test_plugin_registers_public_slack_handler_without_starting_when_disabled(self):
        module = plugin_module()
        registrations = []
        ctx = SimpleNamespace(register_platform_handler=lambda name, factory:
                              registrations.append((name, factory)))
        module.register(ctx)
        self.assertEqual(registrations[0][0], 'slack')
        adapter = SimpleNamespace(config=SimpleNamespace(extra={}))
        registrations[0][1](None, adapter)
        self.assertIsNone(module._bridge)

    def test_overlay_requires_native_inbound_channel_exclusion(self):
        module = plugin_module()
        config = {'bindings': {'sales-team': {'channel_id': CHANNEL}}}
        excluded = SimpleNamespace(_slack_allowed_channels=lambda: {'C_OTHER'})
        admitted = SimpleNamespace(_slack_allowed_channels=lambda: {CHANNEL})
        unbounded = SimpleNamespace(_slack_allowed_channels=lambda: set())
        self.assertTrue(module._native_inbound_blocked(excluded, config))
        self.assertFalse(module._native_inbound_blocked(admitted, config))
        self.assertFalse(module._native_inbound_blocked(unbounded, config))

    def test_overlay_requires_exact_snapshot_hashes_and_installs_only_plugin_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source, home, plugin = root / 'source', root / 'home', root / 'plugin'
            source.mkdir(); home.mkdir(); plugin.mkdir()
            files = {'one.py': b'one', 'two.yaml': b'two'}
            for name, content in files.items():
                (source / name).write_bytes(content)
            (plugin / 'plugin.yaml').write_text('name: fixture')
            (plugin / '__init__.py').write_text('def register(ctx): pass')
            hashes = {name: hashlib.sha256(content).hexdigest()
                      for name, content in files.items()}
            with patch.object(overlay, 'SOURCE_HASHES', hashes):
                target = overlay.install(source, home, plugin)
                self.assertEqual(sorted(path.name for path in target.iterdir()),
                                 ['__init__.py', 'plugin.yaml'])
            (source / 'one.py').write_text('changed')
            with patch.object(overlay, 'SOURCE_HASHES', hashes), self.assertRaisesRegex(
                    ValueError, 'unsupported Hermes'):
                overlay.verify_snapshot(source)


if __name__ == '__main__':
    unittest.main()
