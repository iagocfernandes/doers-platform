from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from backend.agent_behavior import (TEMPLATES, default_soul, install_agent_behavior,
                                    behavior_prompt, runtime_soul, persona_soul, behavior_context_limit)


class AgentBehaviorTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name) / 'home'

    def test_fresh_default_has_own_complete_instructions_and_skill(self):
        install_agent_behavior(self.home, soul=default_soul(organization_name='Acme'))
        soul = (self.home / 'SOUL.md').read_text()
        self.assertIn('Você é Steve.', soul)
        self.assertIn('organização Acme.', soul)
        self.assertNotIn('Gustavo', soul)
        self.assertIn('contexto', soul)
        instructions = (self.home / 'AGENTS.md').read_text()
        self.assertIn('independentemente do canal', instructions)
        self.assertIn('stop adhd mode', instructions)
        self.assertIn('normal mode', instructions)
        self.assertIn('identidade verificada', instructions)
        self.assertIn('não grave a escolha de uma pessoa como regra global', instructions)
        skill = self.home / 'skills/i-have-adhd/SKILL.md'
        self.assertEqual(skill.read_bytes(), (TEMPLATES / 'i-have-adhd.md').read_bytes())
        self.assertFalse(skill.is_symlink())
        self.assertEqual(skill.stat().st_mode & 0o777, 0o600)
        self.assertEqual({p.name for p in self.home.iterdir()}, {'SOUL.md', 'AGENTS.md', 'skills', 'locales', 'status_phrases.yaml'})
        messages=json.loads((self.home/'locales/pt.yaml').read_text())
        self.assertNotIn('No home channel',messages['gateway.notify.no_home_channel'])
        self.assertNotIn('{error_detail}',messages['gateway.notify.turn_error_detailed'])
        phrases=json.loads((self.home/'status_phrases.yaml').read_text())
        self.assertEqual(phrases['mode'],'replace')
        self.assertEqual(phrases['status'][0],'Continuo trabalhando no seu pedido.')

    def test_native_soul_contains_complete_rules_and_persona_roundtrips_without_truncation(self):
        persona = 'Minha persona e limites.\n' + 'a' * (12000 - len('Minha persona e limites.\n'))
        rendered = runtime_soul(persona)
        self.assertEqual(persona_soul(rendered), persona)
        self.assertIn(behavior_prompt(), rendered)
        self.assertIn('### 10. No preamble', rendered)
        self.assertLessEqual(len(rendered), behavior_context_limit())
        self.assertEqual(persona_soul('SOUL privado legado.\n'), 'SOUL privado legado.\n')

    def test_retry_preserves_existing_persona_instructions_and_skill_edits(self):
        install_agent_behavior(self.home, soul='Minha persona escolhida.\n')
        edits = {'SOUL.md': 'Minha persona escolhida.\n',
                 'AGENTS.md': 'Minhas instruções.\n',
                 'skills/i-have-adhd/SKILL.md': 'Minha skill completa.\n' * 3000,
                 'locales/pt.yaml':'{"custom":"Minha tradução"}\n',
                 'status_phrases.yaml':'{"mode":"replace","status":["Meu estilo"]}\n'}
        for name, content in edits.items():
            (self.home / name).write_text(content)
        before = {name: (self.home / name).stat().st_mtime_ns for name in edits}
        install_agent_behavior(self.home, soul=default_soul())
        for name, content in edits.items():
            self.assertEqual((self.home / name).read_text(), content)
            self.assertEqual((self.home / name).stat().st_mtime_ns, before[name])

    def test_failed_publish_leaves_no_truncated_instruction_and_retry_recovers(self):
        with patch('backend.agent_behavior.os.link', side_effect=OSError('fixture interruption')):
            with self.assertRaises(OSError):
                install_agent_behavior(self.home, soul=default_soul())
        self.assertFalse((self.home / 'AGENTS.md').exists())
        self.assertFalse(list(self.home.rglob('.agent-instructions-*')))
        install_agent_behavior(self.home, soul=default_soul())
        self.assertEqual((self.home / 'AGENTS.md').read_bytes(), (TEMPLATES / 'AGENTS.md').read_bytes())

    def test_symlinked_skill_cannot_change_another_agents_files(self):
        other = Path(self.temp.name) / 'other'
        other.mkdir()
        (other / 'SKILL.md').write_text('Private instructions')
        self.home.mkdir()
        (self.home / 'skills').mkdir()
        (self.home / 'skills/i-have-adhd').symlink_to(other, target_is_directory=True)
        with self.assertRaises(ValueError):
            install_agent_behavior(self.home)
        self.assertEqual((other / 'SKILL.md').read_text(), 'Private instructions')

    def test_tenant_compatibility_templates_match_packaged_backend_baseline(self):
        tenant = Path(__file__).resolve().parents[1] / 'deploy/tenants'
        if not tenant.exists():
            self.skipTest('Panel-only image packages the canonical backend templates')
        self.assertEqual((tenant / 'agent-instructions.md').read_bytes(), (TEMPLATES / 'AGENTS.md').read_bytes())
        self.assertEqual((tenant / 'i-have-adhd.md').read_bytes(), (TEMPLATES / 'i-have-adhd.md').read_bytes())
        self.assertEqual((tenant / 'native_messages.pt.json').read_bytes(), (TEMPLATES / 'native_messages.pt.json').read_bytes())
