from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from deploy.fazenda_control import provider

try:
    from hermes_yaml import safe_load
except ImportError:
    safe_load = None


class ProviderTest(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        self.config = self.home / 'config.yaml'
        self.auth = self.home / 'auth.json'

    def test_missing_config_has_no_legacy_model_fallback(self):
        (self.home / 'provider-settings.json').write_text('{"model":"legacy"}')
        self.assertEqual(provider.provider_status(self.home), {
            'provider': 'openai-codex', 'model': None,
            'state': 'authorization_required', 'inference_verified': False,
        })
        self.auth.touch()
        self.assertEqual(provider.provider_status(self.home)['state'], 'model_required')

    def test_auth_file_is_only_checked_as_metadata(self):
        self.auth.write_text('invalid credential file')
        with patch.object(provider, '_read_model_config', return_value={
            'model': {'provider': 'openai-codex', 'default': 'gpt-test'},
        }), patch.object(provider.os, 'open', side_effect=AssertionError('auth file opened')), \
             patch.object(Path, 'open', side_effect=AssertionError('auth file opened')):
            self.assertEqual(provider.provider_status(self.home), {
                'provider': 'openai-codex', 'model': 'gpt-test',
                'state': 'configured_unverified', 'inference_verified': False,
            })
            self.auth.rename(self.home / 'other-auth')
            self.auth.symlink_to(self.home / 'other-auth')
            self.assertEqual(provider.provider_status(self.home)['state'], 'authorization_required')

    @unittest.skipIf(safe_load is None, 'requires native Hermes YAML runtime')
    def test_reads_native_model_changes_without_expanding_other_config(self):
        original = b'model:\n  provider: openai-codex\n  default: "gpt-test"\nunrelated: private\n'
        self.config.write_bytes(original)
        self.assertEqual(provider.read_provider_config(self.home), {'provider': 'openai-codex', 'model': 'gpt-test'})
        self.assertEqual(self.config.read_bytes(), original)
        new_config = self.home / 'next.yaml'
        new_config.write_bytes(original.replace(b'gpt-test', b'gpt-next'))
        new_config.replace(self.config)
        self.assertEqual(provider.read_provider_config(self.home)['model'], 'gpt-next')

    @unittest.skipIf(safe_load is None, 'requires native Hermes YAML runtime')
    def test_rejects_invalid_or_unsupported_config(self):
        documents = (
            b'model: gpt-scalar',
            b'model: {provider: openai, default: gpt-other-provider}',
            b'model: {default: gpt-no-provider}',
            b'model: {provider: openai-codex, default: 123}',
            b'model: {provider: openai-codex, default: [gpt-test]}',
            b'model: {provider: openai-codex, default: "${MODEL}"}',
            b'model: {provider: openai-codex, default: " gpt-test "}',
            b'model: {provider: openai-codex, default: gpt-first, default: gpt-second}',
            b'model: [',
        )
        for document in documents:
            with self.subTest(document=document):
                self.config.write_bytes(document)
                self.assertIsNone(provider.read_provider_config(self.home)['model'])

    @unittest.skipIf(safe_load is None, 'requires native Hermes YAML runtime')
    def test_rejects_symlink_and_oversized_config(self):
        valid = b'model: {provider: openai-codex, default: gpt-test}'
        self.config.write_bytes(valid + b'\n#' + b'x' * provider.MAX_CONFIG_BYTES)
        self.assertIsNone(provider.read_provider_config(self.home)['model'])
        self.config.unlink()
        target = self.home / 'other-profile.yaml'
        target.write_bytes(valid)
        self.config.symlink_to(target)
        self.assertIsNone(provider.read_provider_config(self.home)['model'])
