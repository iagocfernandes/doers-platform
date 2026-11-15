import copy
import json
from pathlib import Path
import sqlite3
import tempfile
import types
import unittest
from unittest.mock import patch
from uuid import uuid4

from backend.agent_profiles import AgentProfiles, NativeAgentProfiles, DEFAULT_APPEARANCE, APPEARANCE_OPTIONS, appearance, digest, read_private
from backend.operations import BrokerError

ACTOR = '00000000-0000-0000-0000-000000000001'
SEEDS = [dict(id='default', name='Steve', role='Direção', department='Direção'),
         dict(id='engineer', name='Engenheiro', role='Engenharia', department='Produto')]


class FakeNative:
    def __init__(self):
        self.profiles = {p['id']: dict(soul='SOUL ' + p['id'], native_revision='1', integrations=[]) for p in SEEDS}
        self.calls = []
        self.fail = False

    def observe(self, pid):
        return copy.deepcopy(self.profiles[pid])

    def catalog(self, ids):
        return [dict(source_profile_id='default', server_name='github', label='github', importable=True)]

    def create(self, pid, record, allowed):
        self.calls.append(('create', pid, copy.deepcopy(record), set(allowed)))
        if self.fail:
            raise RuntimeError('PRIVATE_NATIVE_ERROR')
        self.profiles[pid] = dict(soul=record['soul'], native_revision='1', integrations=record['integrations'])

    def apply(self, pid, record, changed, allowed):
        self.calls.append(('apply', pid, copy.deepcopy(record), set(changed)))
        if self.fail:
            raise RuntimeError('PRIVATE_NATIVE_ERROR')
        if 'soul' in changed:
            self.profiles[pid]['soul'] = record['soul']
            self.profiles[pid]['native_revision'] += '1'

    def verify(self, pid):
        return dict(builtin_policy='pending', mcp_connections='not_verified')

    def profile_key(self, pid):
        return 'PRIVATE_NATIVE_KEY_FOR_' + pid


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name) / 'home'
        self.home.mkdir()
        self.database = Path(self.temp.name) / 'profiles.sqlite'
        self.native = FakeNative()
        self.manager = AgentProfiles(self.home, self.database, SEEDS, native=self.native)
        self.addCleanup(self.manager.db.close)

    def body(self, pid=None, **values):
        rev = self.manager.get(pid)['revision'] if pid else self.manager.list()['revision']
        return dict(revision=rev, idempotency_key=str(uuid4()), **values)

    def assert_code(self, code, call):
        with self.assertRaises(BrokerError) as caught:
            call()
        self.assertEqual(caught.exception.code, code)

    def test_identity_changes_do_not_touch_legacy_tool_policy_and_persist(self):
        old = self.manager.get('engineer')
        self.assertTrue(old['legacy'])
        result = self.manager.patch('engineer', self.body('engineer', name='Ada', role='Tecnologia',
                                    soul='Age com clareza.', appearance=dict(DEFAULT_APPEARANCE, shirt='#AABBCC')), ACTOR)
        self.assertEqual(result['soul'], 'Age com clareza.')
        self.assertEqual(result['appearance']['shirt'], '#aabbcc')
        self.assertEqual(self.native.calls[-1][3], {'name', 'role', 'soul', 'appearance'})
        self.assertEqual(result['integration_status'], 'legacy')
        reopened = AgentProfiles(self.home, self.database, SEEDS, native=self.native)
        self.addCleanup(reopened.db.close)
        self.assertEqual(reopened.get('engineer')['name'], 'Ada')
        self.assertNotIn('soul', reopened.summary()[0])

    def test_legacy_appearance_gains_optional_defaults_without_changing_saved_colors(self):
        legacy = dict(DEFAULT_APPEARANCE, shirt='#ABCDEF')
        legacy.pop('headwear')
        legacy.pop('beard')
        normalized = appearance(legacy)
        self.assertEqual(normalized['shirt'], '#abcdef')
        self.assertEqual(normalized['headwear'], 'none')
        self.assertEqual(normalized['beard'], 'none')
        self.assertNotIn('headwear', legacy, 'normalization never mutates a stored record')

    def test_extended_wardrobe_choices_persist_independently_and_combined(self):
        combined = dict(DEFAULT_APPEARANCE, outfit='overalls', hairstyle='curly',
                        accessory='glasses', headwear='cap', beard='full')
        result = self.manager.patch('engineer', self.body('engineer', appearance=combined), ACTOR)
        self.assertEqual(result['appearance'], combined)
        self.assertEqual(self.manager.get('default')['appearance'], DEFAULT_APPEARANCE,
                         'editing one character never edits Steve')
        reopened = AgentProfiles(self.home, self.database, SEEDS, native=self.native)
        self.addCleanup(reopened.db.close)
        self.assertEqual(reopened.get('engineer')['appearance'], combined)
        for key, choices in APPEARANCE_OPTIONS.items():
            for value in choices:
                with self.subTest(key=key, value=value):
                    self.assertEqual(appearance({key: value})[key], value)

    def test_extended_wardrobe_rejects_unknown_fields_and_unbounded_options(self):
        for value in ({'headwear': 'https://untrusted.invalid/model'}, {'beard': ['full']},
                      {'outfit': {'path': '/private'}}, {'mesh_url': 'https://untrusted.invalid'}):
            with self.subTest(value=value):
                self.assert_code('invalid_change', lambda: self.manager.patch(
                    'engineer', self.body('engineer', appearance=value), ACTOR))
        self.assertEqual(self.native.calls, [])

    def test_create_has_new_server_id_restricts_integrations_and_idempotency(self):
        command = self.body(name='Ana', role='Pesquisa', soul='Pesquisa com fontes.',
                            integrations=[dict(source_profile_id='default', server_name='github')])
        result = self.manager.create(command, ACTOR)
        repeated = self.manager.create(command, ACTOR)
        self.assertEqual(result['id'], repeated['id'])
        self.assertTrue(result['id'].startswith('agent-'))
        self.assertEqual(len(self.native.calls), 1)
        self.assertTrue(result['managed'])
        self.assertEqual(result['integration_status'], 'pending')
        self.assertEqual(result['verification']['mcp_connections'], 'not_verified')
        self.assertEqual(set(self.manager.private_keys()), {result['id']})
        self.assertNotIn('PRIVATE_', json.dumps(self.manager.list()))
        self.assertNotIn('PRIVATE_', self.database.read_bytes().decode('latin-1'))
        self.assert_code('idempotency_conflict', lambda: self.manager.create(dict(command, name='Outra'), ACTOR))

    def test_revisions_include_external_soul_edit_and_stale_never_writes(self):
        command = self.body('engineer', soul='Novo SOUL')
        self.native.profiles['engineer']['native_revision'] = 'externally-changed'
        self.assert_code('stale_revision', lambda: self.manager.patch('engineer', command, ACTOR))
        self.assertEqual(self.native.calls, [])

    def test_steve_only_changes_only_display_and_all_restores(self):
        old = copy.deepcopy(self.native.profiles)
        command = dict(mode='steve_only', **self.body())
        result = self.manager.set_visibility(command, ACTOR)
        self.assertEqual(result['team_mode'], 'steve_only')
        self.assertEqual(self.manager.ids(visible_only=True), ['default'])
        self.assertEqual(len(result['profiles']), 2)
        self.assertEqual(self.native.profiles, old)
        self.assertEqual(self.native.calls, [])
        self.manager.set_visibility(command, ACTOR)
        self.manager.set_visibility(dict(mode='all', **self.body()), ACTOR)
        self.assertEqual(self.manager.list()['team_mode'], 'all')
        self.assertEqual(set(self.manager.ids(visible_only=True)), {'default', 'engineer'})
        self.assert_code('invalid_change', lambda: self.manager.patch('default', self.body('default', visible=False), ACTOR))
        self.assert_code('invalid_change', lambda: self.manager.patch('default', self.body('default', integrations=[]), ACTOR))

    def test_paths_native_configs_unknown_sources_and_malformed_appearance_rejected(self):
        invalid = [dict(home='/private'), dict(name='x\x00'), dict(appearance={'url': 'https://evil.invalid'}),
                   dict(appearance={'shirt': 'red'}), dict(appearance={'hairstyle': 'unknown'}),
                   dict(integrations=[dict(source_profile_id='not-bound', server_name='github')]),
                   dict(integrations=[dict(source_profile_id='default', server_name='../secret')]),
                   dict(integrations=[dict(source_profile_id='default', server_name='github', config={})])]
        for value in invalid:
            with self.subTest(value=value):
                with self.assertRaises(BrokerError):
                    self.manager.patch('engineer', self.body('engineer', **value), ACTOR)
        self.assertEqual(self.native.calls, [])
        self.assert_code('not_found', lambda: self.manager.get('../outside'))

    def test_integration_edit_only_selected_handles_and_no_raw_audit(self):
        command = self.body('engineer', integrations=[dict(source_profile_id='default', server_name='github')])
        result = self.manager.patch('engineer', command, ACTOR)
        self.assertEqual(self.native.calls[-1][3], {'integrations'})
        self.assertEqual(result['integration_status'], 'pending')
        self.manager.patch('engineer', command, ACTOR)
        self.assertEqual(len(self.native.calls), 1)
        audit = dict(self.manager.db.execute('SELECT * FROM agent_profile_commands').fetchone())
        self.assertEqual(set(audit), {'scope', 'key', 'digest', 'actor', 'operation', 'profile', 'status', 'updated'})
        self.assertNotIn('SOUL', json.dumps(audit))

    def test_partial_native_operation_is_pending_and_retry_cannot_duplicate(self):
        self.native.fail = True
        command = self.body(name='Ana', role='Pesquisa', soul='Meu SOUL')
        self.assert_code('profile_unavailable', lambda: self.manager.create(command, ACTOR))
        self.assert_code('pending_command', lambda: self.manager.create(command, ACTOR))
        self.assertEqual(len(self.native.calls), 1)
        self.assertNotIn('PRIVATE_NATIVE_ERROR', json.dumps(self.manager.list()))

    def test_maximum_visible_slots_enforced_without_losing_hidden_profiles(self):
        for index in range(8):
            self.manager.create(self.body(name=f'A{index}', role='Pesquisa', soul=''), ACTOR)
        self.assert_code('profile_limit', lambda: self.manager.create(self.body(name='Overflow', role='Pesquisa', soul=''), ACTOR))
        self.manager.set_visibility(dict(mode='steve_only', **self.body()), ACTOR)
        result = self.manager.create(self.body(name='Novo', role='Pesquisa', soul=''), ACTOR)
        self.assertEqual(self.manager.list()['team_mode'], 'steve_only')
        self.assertEqual(len(self.manager.ids()), 11)
        self.assertEqual(len(self.manager.ids(visible_only=True)), 2)
        self.manager.set_visibility(dict(mode='all', **self.body()), ACTOR)
        self.assertEqual(len(self.manager.ids(visible_only=True)), 10)
        self.assertNotIn(result['id'], self.manager.ids(visible_only=True))
        self.assert_code('profile_limit', lambda: self.manager.set_visibility(dict(mode='all', **self.body()), ACTOR))

    def test_database_home_scope_prevents_shared_db_registry_leak(self):
        other = AgentProfiles(Path(self.temp.name) / 'other', self.database, [SEEDS[0]], native=FakeNative())
        self.addCleanup(other.db.close)
        self.assertEqual(other.ids(), ['default'])
        self.assert_code('not_found', lambda: other.get('engineer'))


class NativePolicyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.adapter = NativeAgentProfiles(self.home)

    def test_file_and_profile_symlinks_fail_closed(self):
        outside = self.home / 'outside'
        outside.mkdir()
        (self.home / 'profiles').mkdir()
        (self.home / 'profiles' / 'escape').symlink_to(outside, target_is_directory=True)
        with self.assertRaises(BrokerError):
            self.adapter.path('escape')
        target = self.home / 'SOUL.md'
        target.symlink_to(outside / 'secret')
        with self.assertRaises(OSError):
            read_private(target)
        with self.assertRaises(BrokerError):
            self.adapter.path('default')

    def test_exact_api_policy_rejects_native_auto_enable_and_reserved_aliases(self):
        fake = types.ModuleType('hermes_cli.tools_config')
        fake._get_effective_configurable_toolsets = lambda: [('terminal', 'Terminal', '')]
        fake._get_plugin_toolset_keys = lambda: set()
        fake._get_platform_tools = lambda cfg, platform: set(cfg['platform_toolsets'][platform]) - {'no_mcp'}
        toolsets = types.ModuleType('toolsets')
        toolsets.TOOLSETS = {'terminal': {}}
        with patch.dict('sys.modules', {'hermes_cli': types.ModuleType('hermes_cli'), 'hermes_cli.tools_config': fake, 'toolsets': toolsets}):
            original = dict(platform_toolsets=dict(whatsapp=['hermes-whatsapp']), model=dict(provider='kept'), mcp_servers={'old': {}})
            result = self.adapter._policy(original, {})
            self.assertEqual(result['platform_toolsets']['api_server'], ['no_mcp'])
            self.assertEqual(result['platform_toolsets']['whatsapp'], ['hermes-whatsapp'])
            self.assertNotIn('agent', result)
            self.assertEqual(result['model'], original['model'])
            self.assertNotIn('api_server', original['platform_toolsets'])
            self.assertEqual(self.adapter._policy(original, {'github': {}})['platform_toolsets']['api_server'], ['github'])
            with self.assertRaises(BrokerError):
                self.adapter._policy(original, {'terminal': {}})
            fake._get_platform_tools = lambda *_: {'unexpected-terminal'}
            with self.assertRaises(BrokerError):
                self.adapter._policy(original, {})

    def test_import_reads_only_selected_env_refs_and_namespaces_private_values(self):
        agent = types.ModuleType('agent')
        secrets_scope = types.ModuleType('agent.secret_scope')
        secrets_scope.load_env_file = lambda _: {'GITHUB_TOKEN': 'fixture-secret', 'OTHER_TOKEN': 'must-not-copy'}
        with patch.dict('sys.modules', {'agent': agent, 'agent.secret_scope': secrets_scope}):
            self.adapter.config = lambda _: {'mcp_servers': {'github': {'url': 'https://example.invalid/mcp',
                'headers': {'Authorization': 'Bearer ${GITHUB_TOKEN}'}, 'cwd': '${workspaceFolder}'}}}
            servers, values = self.adapter._imports('target', [dict(source_profile_id='source', server_name='github')], {'source'})
            self.assertEqual(list(values.values()), ['fixture-secret'])
            self.assertNotIn('GITHUB_TOKEN', json.dumps(servers))
            self.assertNotIn('fixture-secret', json.dumps(servers))
            self.assertIn('${workspaceFolder}', json.dumps(servers))
            with self.assertRaises(BrokerError):
                self.adapter._imports('target', [dict(source_profile_id='outside', server_name='github')], {'source'})


if __name__ == '__main__':
    unittest.main()
