from contextlib import redirect_stderr, redirect_stdout
import io
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

if __package__:
    from . import verify_native_whatsapp as verifier
else:
    import verify_native_whatsapp as verifier


IMAGE = 'doers-gustavo-runtime:fixture'
IMAGE_ID = 'sha256:' + 'a' * 64
PHONE = '15550100001'
GROUP = '123456@g.us'
SECRET = 'private-fixture-secret'
ENV = f'''DOERS_WHATSAPP_ACCESS_MANAGED=0
DOERS_WHATSAPP_NATIVE_PRIVATE=0
WHATSAPP_DM_POLICY=allowlist
WHATSAPP_GROUP_POLICY=allowlist
WHATSAPP_ALLOW_ALL_USERS=true
WHATSAPP_ALLOWED_USERS={PHONE}
WHATSAPP_GROUP_ALLOWED_USERS={GROUP}
WHATSAPP_REQUIRE_MENTION=true
'''
NATIVE_YAML = f'''platforms:
  whatsapp:
    enabled: true
    extra:
      bridge_script: {verifier.IMAGE_BRIDGE}
      dm_policy: allowlist
      allow_from: ['{PHONE}']
      group_policy: allowlist
      group_allow_from: ['{GROUP}']
      require_mention: true
whatsapp:
  dm_policy: allowlist
  allow_from: ['{PHONE}']
'''
MCP_YAML = '''mcp_servers:
  composio:
    url: https://backend.composio.dev/mcp/session-fixture
    headers:
      x-api-key: "${DOERS_COMPOSIO_API_KEY}"
    tools:
      include: ["*CLICKUP_*"]
platform_toolsets:
  whatsapp: [hermes-whatsapp, mcp-composio]
'''
COMPOSIO_ENV = ENV + f'DOERS_COMPOSIO_API_KEY={SECRET}\n'
STDIO = '''  fixture-stdio:
    command: fixture-tool
    args: [serve]
'''


class VerifyNativeWhatsAppTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.profile = SimpleNamespace(root=self.root / 'live', container='doers-gustavo-runtime',
                                       uid=22001, gid=987)
        self.staged = self.root / 'staged'

    def write_fixture(self, runtime=ENV, home=ENV, config=NATIVE_YAML):
        for relative, data in zip(verifier.CONFIG_FILES, (runtime, home, config)):
            if data is None:
                continue
            destination = self.staged / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            destination.write_text(data)

    def test_native_uses_staged_files_and_offline_image_id(self):
        self.write_fixture(home=ENV + f'UNRELATED_SECRET={SECRET}\n')
        with (patch.object(verifier.subprocess, 'check_output', return_value=IMAGE_ID) as inspect,
              patch.object(verifier.subprocess, 'run') as run):
            verifier.verify(IMAGE, self.profile, config_root=self.staged)

        self.assertEqual(inspect.call_args.args[0], ['docker', 'image', 'inspect', '--format', '{{.Id}}', IMAGE])
        self.assertEqual(inspect.call_args.kwargs['stderr'], subprocess.PIPE)
        args = run.call_args.args[0]
        self.assertEqual(args[args.index('--network') + 1], 'none')
        self.assertEqual(args[args.index('--pull') + 1], 'never')
        self.assertIn('--read-only', args)
        self.assertTrue({'--volume', '-v', '--mount', '--env-file'}.isdisjoint(args))
        self.assertIn(IMAGE_ID, args)
        self.assertNotIn(IMAGE, args)
        self.assertIn('DOERS_WHATSAPP_ACCESS_MANAGED=0', args)
        self.assertIn('DOERS_WHATSAPP_NATIVE_PRIVATE=0', args)
        self.assertEqual(args[-1], verifier.NATIVE_PROBE)
        self.assertTrue(run.call_args.kwargs['capture_output'])
        self.assertFalse(self.profile.root.exists())

    def test_legacy_uses_released_probe_without_requiring_home_files(self):
        self.write_fixture(runtime='DOERS_WHATSAPP_ACCESS_MANAGED=1\nDOERS_WHATSAPP_NATIVE_PRIVATE=1\n',
                           home=None, config=None)
        compose_env = self.profile.root / 'config/compose.env'
        compose_env.parent.mkdir(parents=True)
        compose_env.write_text(f'TENANT_IMAGE={IMAGE}\n')
        with (patch.object(verifier.subprocess, 'check_output', return_value=IMAGE_ID) as inspect,
              patch.object(verifier.subprocess, 'run') as run):
            verifier.verify(None, self.profile, config_root=self.staged)
        self.assertEqual(inspect.call_args.args[0][-1], IMAGE)
        self.assertEqual(run.call_args.args[0][-1], verifier.PROBE)
        self.assertIn('DOERS_WHATSAPP_NATIVE_PRIVATE=1', run.call_args.args[0])

    def test_native_refuses_invalid_composio_before_image_inspect(self):
        cases = (
            (COMPOSIO_ENV, MCP_YAML.replace('${DOERS_COMPOSIO_API_KEY}', SECRET), 'literal MCP credential'),
            (COMPOSIO_ENV, MCP_YAML.replace('backend.composio.dev', 'composio.dev.invalid'), 'invalid Composio MCP URL'),
            (COMPOSIO_ENV, MCP_YAML.replace('https:', 'http:'), 'invalid Composio MCP URL'),
            (COMPOSIO_ENV, MCP_YAML.replace('"*CLICKUP_*"', ''), 'missing Composio MCP tool filter'),
            (COMPOSIO_ENV, MCP_YAML.replace(', mcp-composio', ''), 'does not include the Composio MCP toolset'),
            (COMPOSIO_ENV, MCP_YAML.replace('mcp-composio]', 'mcp-composio, no_mcp]'),
             'does not include the Composio MCP toolset'),
            (COMPOSIO_ENV, MCP_YAML.replace('    tools:', '      extra-header: value\n    tools:'), 'invalid Composio MCP server'),
            (ENV, MCP_YAML, 'missing from runtime.env'),
            (ENV + 'DOERS_COMPOSIO_API_KEY= # empty\n', MCP_YAML, 'missing from runtime.env'),
            (ENV + f'OTHER="fixture\nDOERS_COMPOSIO_API_KEY={SECRET}\n"\n', MCP_YAML, 'missing from runtime.env'),
        )
        for runtime, config, reason in cases:
            with self.subTest(reason=reason), patch.object(verifier.subprocess, 'check_output') as inspect:
                self.write_fixture(runtime=runtime, config=NATIVE_YAML + config)
                with self.assertRaisesRegex(ValueError, reason) as error:
                    verifier.verify(IMAGE, self.profile, config_root=self.staged)
                self.assertNotIn(SECRET, str(error.exception))
                inspect.assert_not_called()

    def test_staged_native_rejects_new_and_changed_stdio_and_preserves_existing_stdio(self):
        live = self.profile.root / 'home/config.yaml'
        live.parent.mkdir(parents=True)
        staged_config = NATIVE_YAML + MCP_YAML.replace('platform_toolsets:', STDIO + 'platform_toolsets:')
        self.write_fixture(runtime=COMPOSIO_ENV, config=staged_config)
        for original in (NATIVE_YAML, NATIVE_YAML + 'mcp_servers:\n' + STDIO.replace('serve', 'different')):
            live.write_text(original)
            with patch.object(verifier.subprocess, 'check_output') as inspect:
                with self.assertRaisesRegex(ValueError, 'new or changed stdio MCP server'):
                    verifier.verify(IMAGE, self.profile, config_root=self.staged)
                inspect.assert_not_called()
        live.write_text(NATIVE_YAML + 'mcp_servers:\n' + STDIO)
        with (patch.object(verifier.subprocess, 'check_output', return_value=IMAGE_ID),
              patch.object(verifier.subprocess, 'run') as probe):
            verifier.verify(IMAGE, self.profile, config_root=self.staged)
        probe.assert_called_once()

    def test_legacy_still_requires_both_flags(self):
        self.write_fixture(runtime='DOERS_WHATSAPP_ACCESS_MANAGED=1\n', home=None, config=None)
        with patch.object(verifier.subprocess, 'check_output') as inspect:
            with self.assertRaisesRegex(ValueError, 'DOERS_WHATSAPP_NATIVE_PRIVATE must be enabled'):
                verifier.verify(IMAGE, self.profile, config_root=self.staged)
        inspect.assert_not_called()

    def test_invalid_native_policy_is_refused_before_image_inspect(self):
        invalid_fixtures = (
            (ENV, ENV, NATIVE_YAML.replace(PHONE, '*')),
            (ENV, ENV.replace('true', 'false'), NATIVE_YAML),
            (ENV, ENV, NATIVE_YAML.replace(verifier.IMAGE_BRIDGE, '/tenant/home/bridge.js')),
            (ENV, ENV, NATIVE_YAML.replace('group_policy: allowlist', 'group_policy: open')),
            (ENV, ENV, NATIVE_YAML + '  allowFrom: ["*"]\n'),
            (ENV, ENV, NATIVE_YAML + f'  free_response_chats: ["{GROUP}"]\n'),
            (ENV, ENV, NATIVE_YAML + '  dm_policy: open\n'),
        )
        for number, (runtime, home, config) in enumerate(invalid_fixtures):
            with self.subTest(case=number), patch.object(verifier.subprocess, 'check_output') as inspect:
                self.write_fixture(runtime, home, config)
                with self.assertRaises(ValueError) as error:
                    verifier.verify(IMAGE, self.profile, config_root=self.staged)
                self.assertNotIn(PHONE, str(error.exception))
                self.assertNotIn(GROUP, str(error.exception))
                inspect.assert_not_called()

    def test_native_accepts_closed_groups_and_yaml_only_policy(self):
        env = verifier.read_policy_env('DOERS_WHATSAPP_ACCESS_MANAGED=0\n')
        config = verifier.parse_yaml(NATIVE_YAML.replace('group_policy: allowlist', 'group_policy: disabled'))
        verifier.validate_native(env, env, config)

    def test_native_rejects_global_allow_all_when_groups_use_sender_list(self):
        env = verifier.read_policy_env(ENV.replace('WHATSAPP_ALLOW_ALL_USERS=true', 'WHATSAPP_ALLOW_ALL_USERS=false')
                                       + 'GATEWAY_ALLOW_ALL_USERS=true\n')
        with self.assertRaisesRegex(ValueError, 'gateway allow-all conflicts'):
            verifier.validate_native(env, env, verifier.parse_yaml(NATIVE_YAML))

    def test_reads_quoted_env_and_comments_without_collecting_secrets(self):
        env = verifier.read_policy_env(
            f'PRIVATE_TEST="{SECRET}\nDOERS_WHATSAPP_ACCESS_MANAGED=1\n"\n'
            '  export DOERS_WHATSAPP_ACCESS_MANAGED = "0" # comment\n'
            "WHATSAPP_MODE='bot'\nWHATSAPP_FREE_RESPONSE_CHATS= # comment\n"
        )
        self.assertEqual(env, {'DOERS_WHATSAPP_ACCESS_MANAGED': '0', 'WHATSAPP_MODE': 'bot',
                               'WHATSAPP_FREE_RESPONSE_CHATS': ''})
        with self.assertRaisesRegex(ValueError, 'duplicate'):
            verifier.read_policy_env(f'{ENV} export WHATSAPP_ALLOWED_USERS = "{SECRET}"\n')

    def test_unknown_tenant_is_rejected_before_verify(self):
        out, err = io.StringIO(), io.StringIO()
        with (redirect_stdout(out), redirect_stderr(err), patch.object(verifier, 'verify') as verify,
              self.assertRaises(SystemExit) as error):
            verifier.main(['--tenant', SECRET, '--config-root', str(self.staged)])
        self.assertEqual(error.exception.code, 1)
        self.assertIn('Unknown or invalid tenant profile', err.getvalue())
        self.assertNotIn(SECRET, out.getvalue() + err.getvalue())
        verify.assert_not_called()

    def test_cli_does_not_print_docker_or_invalid_yaml_content(self):
        out, err = io.StringIO(), io.StringIO()
        docker_error = subprocess.CalledProcessError(1, ['docker', SECRET], output=PHONE, stderr=SECRET)
        with patch.object(verifier, 'load_profile', return_value=self.profile):
            self.write_fixture(config=f'{SECRET}: [{PHONE}')
            with redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit):
                verifier.main(['--config-root', str(self.staged), '--image', IMAGE])
            self.write_fixture()
            with (redirect_stdout(out), redirect_stderr(err), self.assertRaises(SystemExit),
                  patch.object(verifier.subprocess, 'check_output', return_value=IMAGE_ID),
                  patch.object(verifier.subprocess, 'run', side_effect=docker_error)):
                verifier.main(['--config-root', str(self.staged), '--image', IMAGE])
        self.assertEqual(out.getvalue(), '')
        self.assertIn('invalid YAML', err.getvalue())
        self.assertIn('image did not pass', err.getvalue())
        self.assertNotIn(SECRET, err.getvalue())
        self.assertNotIn(PHONE, err.getvalue())


if __name__ == '__main__':
    unittest.main()
