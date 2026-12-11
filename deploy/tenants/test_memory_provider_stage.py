import contextlib
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import memory_provider_stage as s
import native_whatsapp_migrate as m

SECRET = 'fixture-private-value-15550100099'


def native_fixture(root, memory=None, plugins=None):
    (root / 'config').mkdir()
    (root / 'home').mkdir()
    env = f'WHATSAPP_MODE=bot\nPRIVATE_KEY="{SECRET}"\n'
    (root / 'config/runtime.env').write_text('DOERS_WHATSAPP_ACCESS_MANAGED=0\n' + env)
    (root / 'home/.env').write_text(env)
    config = dict(
        model=dict(default='fixture-model'),
        memory=memory if memory is not None else dict(memory_enabled=True, provider='', nudge_interval=10),
        platforms=dict(whatsapp=dict(enabled=True, dm_policy='allowlist')),
        mcp_servers={'composio': {'headers': {'x-api-key': SECRET}}},
    )
    if plugins is not None:
        config['plugins'] = plugins
    if memory is False:
        del config['memory']
    (root / 'home/config.yaml').write_text(json.dumps(config))


class MemoryStageTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()

    def run_stage(self, *args):
        stdout, stderr = io.StringIO(), io.StringIO()
        code = 0
        with (patch.object(s, 'load_profile', return_value=SimpleNamespace(root=self.root, slug='gustavo')),
              contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr)):
            try:
                s.main(['--tenant', 'gustavo', *args])
            except SystemExit as exc:
                code = exc.code
        output = stdout.getvalue() + stderr.getvalue()
        self.assertNotIn(SECRET, output)
        return code, output

    def test_prepare_changes_only_memory_keys(self):
        native_fixture(self.root, plugins={'enabled': ['x'], 'entries': {'x': {'k': 1}}})
        original = m.read_config(self.root)
        prepared = s.prepare(original)
        self.assertEqual(prepared['config/runtime.env'], original['config/runtime.env'])
        self.assertEqual(prepared['home/.env'], original['home/.env'])
        before = m.parse_yaml(original['home/config.yaml'].decode())
        after = m.parse_yaml(prepared['home/config.yaml'].decode())
        self.assertEqual(after['memory']['provider'], 'holographic')
        self.assertEqual(after['memory']['nudge_interval'], 10)
        self.assertEqual(after['plugins']['hermes-memory-store'], s.SETTINGS)
        self.assertEqual(after['plugins']['enabled'], ['x'])
        for key in ('model', 'platforms', 'mcp_servers'):
            self.assertEqual(after[key], before[key])

    def test_creates_memory_section_with_only_the_provider(self):
        native_fixture(self.root, memory=False)
        after = m.parse_yaml(s.prepare(m.read_config(self.root))['home/config.yaml'].decode())
        self.assertEqual(after['memory'], {'provider': 'holographic'})
        self.assertEqual(after['plugins'], {'hermes-memory-store': s.SETTINGS})

    def test_settings_keep_memory_private_and_quiet(self):
        self.assertEqual(s.SETTINGS['scope'], 'user')
        self.assertIs(s.SETTINGS['recall_indicator'], False)
        self.assertIs(s.SETTINGS['auto_extract'], False)
        self.assertIs(s.SETTINGS['mirror_memory_writes'], True)
        self.assertNotIn('embeddings', s.SETTINGS)
        self.assertNotIn('rerank', s.SETTINGS)

    def test_keeps_existing_plugin_settings_not_overridden(self):
        native_fixture(self.root, plugins={'hermes-memory-store': {'min_trust_threshold': 0.4}})
        after = m.parse_yaml(s.prepare(m.read_config(self.root))['home/config.yaml'].decode())
        self.assertEqual(after['plugins']['hermes-memory-store']['min_trust_threshold'], 0.4)
        self.assertEqual(after['plugins']['hermes-memory-store']['scope'], 'user')

    def test_refuses_overlay_mode(self):
        native_fixture(self.root)
        raw = (self.root / 'config/runtime.env').read_text().replace('MANAGED=0', 'MANAGED=1')
        (self.root / 'config/runtime.env').write_text(raw)
        with self.assertRaisesRegex(m.MigrationError, 'whatsapp_nativo'):
            s.prepare(m.read_config(self.root))

    def test_refuses_other_provider(self):
        native_fixture(self.root, memory=dict(provider='honcho'))
        with self.assertRaisesRegex(m.MigrationError, 'outro_provedor'):
            s.prepare(m.read_config(self.root))

    def test_refuses_disabled_provider(self):
        native_fixture(self.root, plugins={'disabled': ['holographic']})
        with self.assertRaisesRegex(m.MigrationError, 'desativado'):
            s.prepare(m.read_config(self.root))

    def test_refuses_when_already_applied(self):
        native_fixture(self.root, memory=dict(provider='holographic'),
                       plugins={'hermes-memory-store': dict(s.SETTINGS)})
        with self.assertRaisesRegex(m.MigrationError, 'nada_a_mudar'):
            s.prepare(m.read_config(self.root))

    def test_simulation_prints_projection_only_and_writes_nothing(self):
        native_fixture(self.root)
        before = m.read_config(self.root)
        code, output = self.run_stage()
        self.assertEqual(code, 0)
        self.assertIn('Arquivos gravados: 0', output)
        self.assertIn('"memory.provider": "holographic"', output)
        self.assertIn('"env_inalterados": true', output)
        self.assertEqual(m.read_config(self.root), before)
        self.assertFalse((self.root / 'private-updates').exists())

    def test_stage_writes_reloadable_stage(self):
        native_fixture(self.root)
        with patch.object(s, 'require_root'):
            code, output = self.run_stage('--stage')
        self.assertEqual(code, 0)
        relative = Path(output.rsplit('Arquivos encenados em ', 1)[1].strip())
        staged, manifest, files = m.load_stage(self.root, 'gustavo', relative)
        self.assertEqual(manifest['original'], m.file_hashes(m.read_config(self.root)))
        self.assertEqual(m.parse_yaml(files['home/config.yaml'].decode())['memory']['provider'], 'holographic')

    def test_stage_requires_root(self):
        native_fixture(self.root)
        with patch.object(s, 'require_root', side_effect=m.MigrationError('encenamento_exige_root')):
            code, output = self.run_stage('--stage')
        self.assertEqual(code, 1)
        self.assertIn('encenamento_exige_root', output)


if __name__ == '__main__':
    unittest.main()
