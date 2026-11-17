"""Behavioral tests: no WhatsApp network, pairing, credentials or account data."""
import copy
import json
from pathlib import Path
import tempfile
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from backend.whatsapp_defaults import whatsapp_defaults, whatsapp_environment
from backend.tenant_integration_broker import WhatsAppBridge
from backend.operations import BrokerError


class WhatsAppDefaultsTests(unittest.TestCase):
    def test_fresh_tenant_uses_open_bot_with_explicit_wildcard(self):
        config = {'platforms': {'whatsapp': {'enabled': False}}, 'model': {'provider': 'own'}}
        original = copy.deepcopy(config)
        result = whatsapp_defaults(config)
        env = whatsapp_environment(result, {})
        self.assertEqual(config, original)
        self.assertEqual(result['model'], original['model'])
        self.assertEqual(env['WHATSAPP_MODE'], 'bot')
        self.assertEqual(env['WHATSAPP_DM_POLICY'], 'open')
        self.assertEqual(env['WHATSAPP_GROUP_POLICY'], 'open')
        self.assertEqual(env['WHATSAPP_REQUIRE_MENTION'], 'true')
        self.assertEqual(env['WHATSAPP_FORWARD_OWNER_MESSAGES'], 'true')
        self.assertTrue(result['whatsapp']['observe_unmentioned_groups'])
        self.assertEqual(env['WHATSAPP_ALLOWED_USERS'], '*')
        self.assertEqual(env['WHATSAPP_ALLOW_ALL_USERS'], 'true')
        self.assertFalse(result['platforms']['whatsapp']['enabled'])

    def test_private_choices_lists_and_explicit_self_chat_survive(self):
        channel = dict(enabled=True, mode='self-chat', dm_policy='allowlist',
            group_policy='allowlist', allow_from=['fixture-owner'],
            group_allow_from=['fixture-group'], require_mention=False,
            observe_unmentioned_groups=True, forward_owner_messages=True)
        config = {'platforms': {'whatsapp': channel}, 'auth': {'private': 'untouched'}}
        result = whatsapp_defaults(config)
        self.assertEqual(result['platforms']['whatsapp'], channel)
        self.assertEqual(result['auth'], config['auth'])
        env = whatsapp_environment(result, {})
        self.assertEqual(env['WHATSAPP_MODE'], 'self-chat')
        self.assertEqual(env['WHATSAPP_ALLOWED_USERS'], 'fixture-owner')
        self.assertEqual(env['WHATSAPP_GROUP_ALLOWED_USERS'], 'fixture-group')
        self.assertEqual(env['WHATSAPP_REQUIRE_MENTION'], 'false')
        self.assertEqual(env['WHATSAPP_FORWARD_OWNER_MESSAGES'], 'true')

    def test_extra_and_environment_precedence_match_native_adapter(self):
        config = whatsapp_defaults({'platforms': {'whatsapp': {'extra': {
            'mode': 'self-chat', 'dm_policy': 'disabled', 'allow_from': []}}}})
        self.assertEqual(whatsapp_environment(config, {})['WHATSAPP_MODE'], 'self-chat')
        env = whatsapp_environment(config, {'WHATSAPP_MODE': 'bot', 'WHATSAPP_DM_POLICY': 'allowlist',
            'WHATSAPP_ALLOWED_USERS': 'private-fixture'})
        self.assertEqual(env['WHATSAPP_MODE'], 'bot')
        self.assertEqual(env['WHATSAPP_DM_POLICY'], 'allowlist')
        self.assertEqual(env['WHATSAPP_ALLOWED_USERS'], '')

    def test_native_open_optin_preserves_explicit_private_false(self):
        config = whatsapp_defaults({})
        self.assertEqual(whatsapp_environment(config, {'WHATSAPP_ALLOW_ALL_USERS': 'false'})[
            'WHATSAPP_ALLOW_ALL_USERS'], 'false')
        restricted = whatsapp_defaults({'platforms': {'whatsapp': {'dm_policy': 'pairing'}}})
        self.assertNotIn('WHATSAPP_ALLOW_ALL_USERS', whatsapp_environment(restricted, {}))

    def test_existing_private_lists_including_empty_remain_authoritative(self):
        for values in ([], ['fixture-owner']):
            config = {'platforms': {'whatsapp': {'allow_from': values}}}
            result = whatsapp_defaults(config)
            self.assertEqual(result['platforms']['whatsapp']['allow_from'], values)
        alias_config = whatsapp_defaults({'platforms': {'whatsapp': {'extra': {'allowFrom': []}}}})
        self.assertEqual(whatsapp_environment(alias_config, {'WHATSAPP_ALLOWED_USERS': '*'})['WHATSAPP_ALLOWED_USERS'], '')
        for key in ('WHATSAPP_ALLOWED_USERS', 'WHATSAPP_ALLOW_FROM'):
            result = whatsapp_defaults({}, {key: 'private-fixture'})
            self.assertNotIn('allow_from', result['platforms']['whatsapp'])
        restricted = whatsapp_defaults({'platforms': {'whatsapp': {'dm_policy': 'pairing'}}})
        self.assertNotIn('allow_from', restricted['platforms']['whatsapp'])

    def test_invalid_mode_rejected_before_subprocess(self):
        with self.assertRaisesRegex(ValueError, 'invalid_whatsapp_mode'):
            whatsapp_defaults({'platforms': {'whatsapp': {'mode': 'typo'}}})
        with self.assertRaisesRegex(ValueError, 'invalid_whatsapp_mode'):
            whatsapp_environment(whatsapp_defaults({}), {'WHATSAPP_MODE': 'typo'})
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            (home/'config.yaml').write_text(json.dumps({'platforms': {'whatsapp': {'mode': 'typo'}}}))
            bridge = WhatsAppBridge(home, home, '/fixture/node')
            with patch.object(bridge, '_health', return_value=None), patch('subprocess.Popen') as spawn:
                with self.assertRaises(BrokerError):
                    bridge.connect()
                spawn.assert_not_called()

    def test_connect_passes_effective_mode_without_resetting_policies(self):
        for mode in ('bot', 'self-chat'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as directory:
                home = Path(directory)
                config = {'platforms': {'whatsapp': {'mode': mode, 'dm_policy': 'allowlist',
                    'group_policy': 'disabled', 'allow_from': ['fixture-owner']}}}
                (home/'config.yaml').write_text(json.dumps(config))
                bridge = WhatsAppBridge(home, home, '/fixture/node')
                with patch.object(bridge, '_health', return_value=None), \
                        patch.object(bridge, '_environment', side_effect=lambda c: whatsapp_environment(c, {})), \
                        patch('subprocess.Popen') as spawn, patch('threading.Thread'):
                    bridge.connect()
                    env = spawn.call_args.kwargs['env']
                    self.assertEqual(env['WHATSAPP_MODE'], mode)
                    self.assertEqual(env['WHATSAPP_DM_POLICY'], 'allowlist')
                    self.assertEqual(env['WHATSAPP_ALLOWED_USERS'], 'fixture-owner')

    def test_private_native_getter_mode_wins_over_config(self):
        fixture = SimpleNamespace(get_scoped_secret=lambda name, default, **kwargs:
            'self-chat' if name == 'WHATSAPP_MODE' else default)
        bridge = WhatsAppBridge('/fixture/home', '/fixture/source', '/fixture/node')
        with patch.dict(sys.modules, {'gateway.platforms._shared': fixture}), patch.dict('os.environ', {}, clear=True):
            env = bridge._environment(whatsapp_defaults({}))
        self.assertEqual(env['WHATSAPP_MODE'], 'self-chat')

    def test_channel_updates_are_idempotent_and_preserve_choices(self):
        with tempfile.TemporaryDirectory() as directory:
            home = Path(directory)
            config = dict(platforms={'whatsapp': dict(enabled=True, mode='self-chat',
                dm_policy='allowlist', allow_from=['fixture-owner'], group_policy='disabled')},
                model={'provider': 'own'})
            (home/'config.yaml').write_text(json.dumps(config))
            bridge = WhatsAppBridge(home, home, '/fixture/node')
            bridge._private_environment = lambda: {}
            bridge._channel(True)
            first = (home/'config.yaml').read_text()
            bridge._channel(True)
            self.assertEqual((home/'config.yaml').read_text(), first)
            result = json.loads(first)
            self.assertEqual(result['model'], config['model'])
            for key in ('mode', 'dm_policy', 'allow_from', 'group_policy'):
                self.assertEqual(result['platforms']['whatsapp'][key], config['platforms']['whatsapp'][key])
            bridge._channel(False)
            self.assertFalse(json.loads((home/'config.yaml').read_text())['platforms']['whatsapp']['enabled'])

if __name__ == '__main__':
    unittest.main()
