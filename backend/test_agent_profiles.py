import copy
import contextlib
import json
from pathlib import Path
import sqlite3
import tempfile
import types
import unittest
from unittest.mock import patch
from uuid import uuid4

from backend.agent_behavior import BASELINE_START, PERSONA_START
from backend.agent_profiles import BASIC_TOOLSETS, ROOM_COMMANDS, ROOM_TOOLSETS, AgentProfiles, NativeAgentProfiles, DEFAULT_APPEARANCE, APPEARANCE_OPTIONS, appearance, digest, read_private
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

    def create(self, pid, record, allowed, *, resume=False):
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

    def test_legacy_import_is_removed_from_target_once_with_own_connection_preserved(self):
        foreign = dict(source_profile_id='default', server_name='old')
        local = dict(source_profile_id='engineer', server_name='own')
        row = next(row for row in self.manager._rows() if row['id'] == 'engineer')
        meta = dict(json.loads(row['metadata']), integrations=[foreign, local])
        self.manager.db.execute('UPDATE agent_profile_records SET metadata=? WHERE scope=? AND id=?',
                                (json.dumps(meta), self.manager.scope_id, 'engineer'))
        self.native.profiles['engineer']['integrations'] = [dict(foreign, source_profile_id='engineer'), local]
        self.manager._remove_imported_connections()
        self.manager._remove_imported_connections()
        self.assertEqual(len(self.native.calls), 1)
        self.assertEqual(self.native.calls[0][1:4], ('engineer', {'integrations': [local]}, {'integrations'}))
        self.assertEqual(self.manager.get('engineer')['integrations'], [local])

    def test_interrupted_legacy_write_quarantines_only_affected_profile_until_cleanup(self):
        pid = 'engineer'
        self.manager.db.execute("DELETE FROM agent_profile_preferences WHERE key='mcp_ownership_v1'")
        self.manager.db.execute('INSERT INTO agent_profile_commands VALUES(?,?,?,?,?,?,?,?)',
                                (self.manager.scope_id, 'old-key', 'digest', ACTOR, 'patch', pid, 'pending', 0))
        self.native.fail = True
        with self.assertLogs('backend.agent_profiles', level='WARNING'):
            self.manager._remove_imported_connections()
        self.assertEqual(self.manager.ids(), ['default'])
        with self.assertRaises(BrokerError):
            self.manager.get(pid)
        self.native.fail = False
        self.manager._remove_imported_connections()
        self.assertIn(pid, self.manager.ids())
        self.assertEqual(self.native.calls[-1], ('apply', pid, {'integrations': []}, {'integrations'}))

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
        wardrobe = dict(sleeves='rolled', arm_accessory='bracelet', bottom='jeans', footwear='boots', shoe_color='#aabbcc')
        styled = dict(DEFAULT_APPEARANCE, outfit='denim', hairstyle='braids', accessory='glasses',
                      headwear='cap', beard='full', gender='feminine', makeup='eyeliner', jewelry='hoops')
        combined = styled | wardrobe
        command = self.body('engineer', appearance=combined | {'shirt': '#4E8D88', 'shoe_color': '#AABBCC'})
        result = self.manager.patch('engineer', command, ACTOR)
        self.assertEqual(result['appearance'], combined)
        self.assertEqual(self.manager.patch('engineer', command, ACTOR), result)
        self.assertEqual(result['soul'], 'SOUL engineer')
        self.assertEqual(self.native.calls[-1][3], {'appearance'})
        self.assertEqual(self.manager.get('default')['appearance'], DEFAULT_APPEARANCE,
                         'editing one character never edits Steve')
        reopened = AgentProfiles(self.home, self.database, SEEDS, native=self.native)
        self.addCleanup(reopened.db.close)
        stored = reopened.get('engineer')
        self.assertEqual(stored['appearance'], combined)
        self.assertTrue(stored['capabilities']['avatar_wardrobe'])
        roster = reopened.list()
        self.assertTrue(roster['capabilities']['avatar_styles'])
        self.assertTrue(roster['capabilities']['avatar_wardrobe'])

        legacy = styled | {'outfit': 'dress'}
        preserved = self.manager.patch('engineer', self.body('engineer', appearance=legacy), ACTOR)
        self.assertEqual(preserved['appearance'], legacy | wardrobe)
        defaults = dict(sleeves='original', arm_accessory='none', bottom='original', footwear='original', shoe_color='#454744')
        reset = self.manager.patch('engineer', self.body('engineer', appearance=legacy | defaults), ACTOR)
        self.assertEqual(reset['appearance'], legacy | defaults)
        for key, choices in APPEARANCE_OPTIONS.items():
            for value in choices:
                with self.subTest(key=key, value=value):
                    self.assertEqual(appearance({key: value})[key], value)

    def test_legacy_record_and_partial_style_updates_keep_saved_values(self):
        pid = 'engineer'
        row = self.manager.db.execute('SELECT metadata FROM agent_profile_records WHERE id=?', (pid,)).fetchone()
        existing = json.loads(row['metadata'])
        existing['appearance'].pop('beard')
        self.manager.db.execute('UPDATE agent_profile_records SET metadata=? WHERE id=?', (json.dumps(existing), pid))
        old_revision = digest([existing, False, 0, '1'])
        loaded = self.manager.get(pid)
        self.assertEqual(loaded['revision'], old_revision)
        self.assertEqual(loaded['appearance'], existing['appearance'])

        updated = self.manager.patch(pid, self.body(pid, name='Ada'), ACTOR)
        self.assertEqual(updated['appearance'], existing['appearance'])
        choose_styles = existing['appearance'] | {'gender': 'neutral', 'makeup': 'blush', 'jewelry': 'studs'}
        request = self.body(pid, appearance=choose_styles)
        styled = self.manager.patch(pid, request, ACTOR)
        self.assertEqual(self.manager.patch(pid, request, ACTOR), styled)

        older_client = existing['appearance'] | {'hair': '#AABBCC'}
        updated = self.manager.patch(pid, self.body(pid, appearance=older_client), ACTOR)
        self.assertEqual(updated['appearance'], choose_styles | {'hair': '#aabbcc', 'beard': 'none'})
        reset = older_client | {'gender': 'classic', 'makeup': 'none', 'jewelry': 'none'}
        updated = self.manager.patch(pid, self.body(pid, appearance=reset), ACTOR)
        self.assertEqual(updated['appearance'], appearance(reset))

    def test_extended_wardrobe_rejects_unknown_fields_and_unbounded_options(self):
        for value in ({'headwear': 'https://untrusted.invalid/model'}, {'beard': ['full']},
                      {'outfit': {'path': '/private'}}, {'mesh_url': 'https://untrusted.invalid'},
                      {'gender': 'other'}, {'makeup': None}, {'jewelry': ['hoops']}, {'shoe_color': '#123'},
                      {'shoe_color': None}, {'sleeves': 'extended'}, {'arm_accessory': 'belt'}, {'bottom': True},
                      {'footwear': 'sandals'}):
            with self.subTest(value=value):
                self.assert_code('invalid_change', lambda: self.manager.patch(
                    'engineer', self.body('engineer', appearance=value), ACTOR))
        self.assertEqual(self.native.calls, [])

    def test_create_can_set_style_separately_from_soul(self):
        avatar = {'outfit': 'knit', 'hairstyle': 'bun', 'gender': 'masculine', 'makeup': 'lipstick', 'jewelry': 'necklace',
                  'sleeves': 'long', 'footwear': 'high_tops'}
        command = self.body(name='Ana', role='Pesquisa', soul='Pesquisa com fontes.', appearance=avatar)
        result = self.manager.create(command, ACTOR)
        self.assertEqual(result['appearance'], appearance(avatar))
        self.assertEqual(result['soul'], 'Pesquisa com fontes.')
        self.assertEqual(next(p for p in self.manager.summary() if p['id'] == result['id'])['appearance'],
                         result['appearance'])

    def test_create_has_new_server_id_restricts_integrations_and_idempotency(self):
        command = self.body(name='Ana', role='Pesquisa', soul='Pesquisa com fontes.',
                            integrations=[dict(source_profile_id='default', server_name='github')])
        self.assert_code('integration_authorization_required', lambda: self.manager.create(command, ACTOR))
        command['integrations'] = []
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

    def test_new_empty_persona_gets_generic_baseline_but_explicit_persona_and_edits_survive(self):
        blank = self.manager.create(self.body(name='Lia', role='Pesquisa', soul=''), ACTOR)
        self.assertIn('Você é Lia. Sua função é Pesquisa.', blank['soul'])
        self.assertIn('AGENTS.md', blank['soul'])
        custom_body = self.body(name='Nico', role='Suporte', soul='Minha persona exata.\n')
        custom = self.manager.create(custom_body, ACTOR)
        self.assertEqual(custom['soul'], custom_body['soul'])
        edited = self.manager.patch(custom['id'], self.body(custom['id'], soul='Persona editada.\n'), ACTOR)
        repeated = self.manager.create(custom_body, ACTOR)
        self.assertEqual(repeated['id'], edited['id'])
        self.assertEqual(repeated['soul'], 'Persona editada.\n')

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
        self.assert_code('integration_authorization_required', lambda: self.manager.patch('engineer', command, ACTOR))
        command['integrations'][0]['source_profile_id'] = 'engineer'
        result = self.manager.patch('engineer', command, ACTOR)
        self.assertEqual(self.native.calls[-1][3], {'integrations'})
        self.assertEqual(result['integration_status'], 'pending')
        self.manager.patch('engineer', command, ACTOR)
        self.assertEqual(len(self.native.calls), 1)
        audit = dict(self.manager.db.execute('SELECT * FROM agent_profile_commands').fetchone())
        self.assertEqual(set(audit), {'scope', 'key', 'digest', 'actor', 'operation', 'profile', 'status', 'updated'})
        self.assertNotIn('SOUL', json.dumps(audit))

    def test_pending_create_resumes_only_exact_command_and_never_allocates_another_id(self):
        self.native.fail = True
        command = self.body(name='Ana', role='Pesquisa', soul='Meu SOUL')
        self.assert_code('profile_unavailable', lambda: self.manager.create(command, ACTOR))
        pending = dict(self.manager.db.execute('SELECT * FROM agent_profile_commands').fetchone())
        self.assertEqual(pending['status'], 'pending')
        self.assert_code('idempotency_conflict', lambda: self.manager.create(dict(command, name='Outra'), ACTOR))
        self.assert_code('idempotency_conflict', lambda: self.manager.create(command, str(uuid4())))
        self.assertEqual(len(self.native.calls), 1)
        self.assertNotIn('PRIVATE_NATIVE_ERROR', json.dumps(self.manager.list()))
        self.native.fail = False
        reopened = AgentProfiles(self.home, self.database, SEEDS, native=self.native)
        self.addCleanup(reopened.db.close)
        result = reopened.create(command, ACTOR)
        self.assertEqual(result['id'], pending['profile'])
        self.assertEqual(len(reopened.ids()), len(SEEDS) + 1)
        self.assertEqual({call[1] for call in self.native.calls}, {result['id']})
        self.assertEqual(reopened.create(command, ACTOR)['id'], result['id'])
        self.assertEqual(len(self.native.calls), 2)

    def test_pending_patch_remains_fail_closed(self):
        command = self.body('engineer', soul='Updated')
        self.native.fail = True
        self.assert_code('profile_unavailable', lambda: self.manager.patch('engineer', command, ACTOR))
        self.native.fail = False
        self.assert_code('pending_command', lambda: self.manager.patch('engineer', command, ACTOR))
        self.assertEqual(len(self.native.calls), 1)

    def test_pending_create_finishes_registered_row_without_reapplying_native(self):
        command = self.body(name='Ana', role='Pesquisa', soul='Meu SOUL', appearance=DEFAULT_APPEARANCE)
        with patch.object(self.manager, '_done', side_effect=RuntimeError('interrupted')):
            self.assert_code('profile_unavailable', lambda: self.manager.create(command, ACTOR))
        pid = next(pid for pid in self.manager.ids() if pid not in {'default', 'engineer'})
        self.assertEqual(len(self.native.calls), 1)
        self.assertEqual(self.manager.create(command, ACTOR)['id'], pid)
        self.assertEqual(len(self.native.calls), 1)
        self.assertEqual(self.manager.db.execute('SELECT status FROM agent_profile_commands').fetchone()[0], 'applied')

    def test_pending_create_never_overwrites_different_registered_metadata_or_soul(self):
        command = self.body(name='Ana', role='Pesquisa', soul='Meu SOUL', appearance=DEFAULT_APPEARANCE)
        with patch.object(self.manager, '_done', side_effect=RuntimeError('interrupted')):
            self.assert_code('profile_unavailable', lambda: self.manager.create(command, ACTOR))
        row = self.manager.db.execute('SELECT * FROM agent_profile_records WHERE managed=1').fetchone()
        metadata = json.loads(row['metadata'])
        metadata['name'] = 'Outra pessoa'
        self.manager.db.execute('UPDATE agent_profile_records SET metadata=? WHERE id=?', (json.dumps(metadata), row['id']))
        self.assert_code('pending_command', lambda: self.manager.create(command, ACTOR))
        self.assertEqual(self.manager.get(row['id'])['name'], 'Outra pessoa')
        self.manager.db.execute('UPDATE agent_profile_records SET metadata=? WHERE id=?', (row['metadata'], row['id']))
        self.native.profiles[row['id']]['soul'] = 'Changed externally'
        self.assert_code('profile_unavailable', lambda: self.manager.create(command, ACTOR))
        self.assertEqual(self.native.profiles[row['id']]['soul'], 'Changed externally')
        self.assertEqual(len(self.native.calls), 1)

    def test_pending_create_rechecks_capacity_but_preserves_id_after_roster_change(self):
        command = self.body(name='Ana', role='Pesquisa', soul='Meu SOUL', appearance=DEFAULT_APPEARANCE)
        self.native.fail = True
        self.assert_code('profile_unavailable', lambda: self.manager.create(command, ACTOR))
        pid = self.native.calls[-1][1]
        self.native.fail = False
        for index in range(8):
            self.manager.create(self.body(name=f'A{index}', role='Pesquisa', soul=''), ACTOR)
        self.assert_code('profile_limit', lambda: self.manager.create(command, ACTOR))
        self.assertNotIn(pid, self.manager.ids())
        self.manager.set_visibility(dict(mode='steve_only', **self.body()), ACTOR)
        self.assertEqual(self.manager.create(command, ACTOR)['id'], pid)

    def test_pending_create_requires_native_readback_before_registration(self):
        command = self.body(name='Ana', role='Pesquisa', soul='Meu SOUL')
        with patch.object(self.native, 'profile_key', return_value=None):
            self.assert_code('profile_unavailable', lambda: self.manager.create(command, ACTOR))
        self.assertEqual(len(self.manager.ids()), len(SEEDS))
        result = self.manager.create(command, ACTOR)
        self.assertTrue(result['available'])
        self.assertEqual(result['soul'], command['soul'])

    def test_pending_create_without_original_implicit_default_refuses_roster_drift(self):
        command = self.body(name='Ana', role='Pesquisa', soul='Meu SOUL')
        self.native.fail = True
        self.assert_code('profile_unavailable', lambda: self.manager.create(command, ACTOR))
        self.native.fail = False
        self.manager.create(self.body(name='Other', role='Pesquisa', soul=''), ACTOR)
        before = len(self.native.calls)
        self.assert_code('pending_command', lambda: self.manager.create(command, ACTOR))
        self.assertEqual(len(self.native.calls), before)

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


class ExistingNativeProfilesTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        self.agents = root / 'agents'
        self.agents.mkdir()
        self.home = self.agents / 'steve'
        self.homes = {'default': self.home} | {pid: self.agents / pid for pid in (
            'financeiro', 'manutencao', 'nutricao', 'producao-coleta', 'qualidade', 'rebanho-reproducao', 'veterinaria')}
        for path in self.homes.values():
            path.mkdir()
            (path / 'config.yaml').write_text('model: {provider: existing-provider}\n')
            (path / 'SOUL.md').write_text('Perfil de ' + path.name)
        self.database = root / 'profiles.sqlite'
        self.financeiro = self.homes['financeiro']
        self.baseline = BASELINE_START + 'Regras instaladas pelo operador.' + PERSONA_START
        (self.financeiro / 'SOUL.md').write_text(self.baseline + 'Você é o Financeiro.')
        self.files = {'config.yaml': 'model: {provider: existing-provider}\n', '.env': 'API_SERVER_KEY=PRIVATE_KEY\n',
                      'auth.json': '{"provider_session":"PRIVATE_AUTH"}', 'sessions.jsonl': 'HISTORICO',
                      'skills/financeiro/SKILL.md': 'Método local', 'AGENTS.md': 'Instruções originais'}
        for name, content in self.files.items():
            target = self.financeiro / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content)
        self.profile_meta = self.financeiro / 'profile.yaml'
        self.profile_meta.write_text(json.dumps({'display_name': 'Financeiro Nativo', 'description': 'Controle de caixa',
                                                 'previous_names': ['Contas'], 'ui_meta': {'bot_title': 'Tesouraria'}}))
        try:
            from hermes_yaml import roundtrip_yaml
            from utils import atomic_write_text
        except ImportError:
            # The CI control-broker tests can run without a full Hermes checkout.
            # The source-backed runtime paths are also exercised with Hermes on PYTHONPATH.
            def load(source):
                return json.loads(source) if source.strip() else None

            def write(path, content, **_):
                path.write_text(content)

            modules = {'hermes_yaml': types.ModuleType('hermes_yaml'), 'utils': types.ModuleType('utils')}
            modules['hermes_yaml'].roundtrip_yaml = lambda: types.SimpleNamespace(load=load, dump=json.dump)
            modules['utils'].atomic_write_text = write
            dependency_stubs = patch.dict('sys.modules', modules)
            dependency_stubs.start()
            self.addCleanup(dependency_stubs.stop)
        self.seeds = [SEEDS[0], dict(id='financeiro', name='Financeiro', role='Finanças',
                                    required_soul_marker='Financeiro')]

    def manager(self):
        result = AgentProfiles(self.home, self.database, self.seeds, existing_homes=self.homes)
        self.addCleanup(result.db.close)
        return result

    def test_lists_only_bound_profiles_and_edits_the_existing_identity_and_soul(self):
        # Historical registrations under the same primary home cannot enlarge this roster.
        previous = AgentProfiles(self.home, self.database, SEEDS, native=FakeNative())
        self.addCleanup(previous.db.close)
        manager = self.manager()
        roster = manager.list()
        self.assertEqual({p['id'] for p in roster['profiles']}, set(self.homes))
        self.assertEqual(roster['profiles'][0]['id'], 'default')
        self.assertTrue(all(p['available'] for p in roster['profiles']))
        self.assertTrue(all(roster['capabilities'][key] is False for key in ('create', 'visibility', 'chat', 'integrations')))
        self.assertEqual(manager.private_keys(), {})
        self.assertNotIn('PRIVATE', json.dumps(roster))
        old = manager.get('financeiro')
        self.assertEqual((old['name'], old['role'], old['soul'], old['required_soul_marker']),
                         ('Financeiro Nativo', 'Controle de caixa', 'Você é o Financeiro.', 'Financeiro'))
        self.assertEqual(manager.get('veterinaria')['role'], 'Assistente da organização')
        change = dict(revision=old['revision'], idempotency_key=str(uuid4()), name='Bia', role='Fechamento',
                      department='Administração', soul='Financeiro: acompanhe os pagamentos.', appearance={'outfit': 'knit'})
        result = manager.patch('financeiro', change, ACTOR)
        self.assertEqual(manager.patch('financeiro', change, ACTOR), result)
        self.assertEqual(self.manager().get('financeiro'), result)
        self.assertEqual((result['name'], result['role'], result['department'], result['appearance']['outfit']),
                         ('Bia', 'Fechamento', 'Administração', 'knit'))
        self.assertEqual((self.financeiro / 'SOUL.md').read_text(), self.baseline + change['soul'])
        _, metadata = manager.native._parse_existing_meta(self.profile_meta.read_text())
        self.assertEqual((metadata['previous_names'], metadata['ui_meta']['bot_title']), (['Contas'], 'Tesouraria'))
        for name, content in self.files.items():
            self.assertEqual((self.financeiro / name).read_text(), content, name)
        self.assertFalse((self.home / 'profiles').exists())

    def test_rejects_unbound_profiles_mutations_and_soul_without_native_name(self):
        manager = self.manager()
        old = manager.get('financeiro')
        for values, expected in (({'integrations': []}, 'invalid_change'), ({'visible': False}, 'invalid_change'),
                                 ({'soul': 'Você é Bia.'}, 'profile_soul_identity_required')):
            with self.subTest(values=values), self.assertRaises(BrokerError) as caught:
                manager.patch('financeiro', dict(revision=old['revision'], idempotency_key=str(uuid4()), **values), ACTOR)
            self.assertEqual(caught.exception.code, expected)
        for write in (manager.create, manager.set_visibility):
            with self.assertRaises(BrokerError):
                write({}, ACTOR)
        with self.assertRaises(BrokerError):
            manager.get('unbound')
        with self.assertRaises(BrokerError):
            manager.native.path('unbound')
        self.assertEqual(manager.get('financeiro'), old)

    def test_refuses_symlinked_homes_and_unreadable_metadata(self):
        manager = self.manager()
        self.profile_meta.write_text('description: [')
        broken = manager.get('financeiro')
        self.assertFalse(broken['available'])
        with self.assertRaises(BrokerError):
            manager.patch('financeiro', dict(revision=broken['revision'], idempotency_key=str(uuid4()), name='Nova'), ACTOR)
        self.assertEqual(self.profile_meta.read_text(), 'description: [')
        displaced = self.agents / 'mudou'
        self.financeiro.rename(displaced)
        self.financeiro.symlink_to(displaced, target_is_directory=True)
        with self.assertRaises(BrokerError):
            manager.native.path('financeiro')

    def test_restores_native_files_after_write_failure_and_accepts_an_identical_retry(self):
        from utils import atomic_write_text

        manager = self.manager()
        original_meta = self.profile_meta.read_bytes()
        original_soul = (self.financeiro / 'SOUL.md').read_bytes()
        old = manager.get('financeiro')
        change = dict(revision=old['revision'], idempotency_key=str(uuid4()), name='Bia', soul='Rotinas do Financeiro.')

        def write(target, content, **kwargs):
            if target.name == 'SOUL.md':
                raise OSError('Fault writing SOUL')
            atomic_write_text(target, content, **kwargs)

        with patch('utils.atomic_write_text', side_effect=write), self.assertRaises(BrokerError) as caught:
            manager.patch('financeiro', change, ACTOR)
        self.assertEqual(caught.exception.code, 'profile_unavailable')
        self.assertEqual(self.profile_meta.read_bytes(), original_meta)
        self.assertEqual((self.financeiro / 'SOUL.md').read_bytes(), original_soul)
        self.assertEqual(manager.get('financeiro'), old)
        self.assertEqual(manager.patch('financeiro', change, ACTOR)['name'], 'Bia')

    def test_does_not_publish_a_native_edit_without_confirming_the_native_result(self):
        manager = self.manager()
        old = manager.get('financeiro')
        change = dict(revision=old['revision'], idempotency_key=str(uuid4()), role='Planejamento')
        with patch('utils.atomic_write_text'), self.assertRaises(BrokerError) as caught:
            manager.patch('financeiro', change, ACTOR)
        self.assertEqual(caught.exception.code, 'profile_unavailable')
        self.assertEqual(manager.get('financeiro'), old)
        self.assertEqual(manager.patch('financeiro', change, ACTOR)['role'], 'Planejamento')


class NativePolicyTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.adapter = NativeAgentProfiles(self.home)

    def test_gateway_refresh_uses_short_bounded_timeout(self):
        gateway = types.ModuleType('hermes_cli.gateway_multiplex_served')
        calls = []
        gateway.notify_multiplexer_profiles_changed = lambda *args, **kwargs: calls.append((args, kwargs))
        self.adapter.scope = lambda _: contextlib.nullcontext()
        with patch.dict('sys.modules', {'hermes_cli': types.ModuleType('hermes_cli'),
                                       'hermes_cli.gateway_multiplex_served': gateway}):
            self.adapter.notify('agent-0123456789abcdef')
        self.assertEqual(calls, [(('agent-0123456789abcdef',), {'timeout': .5})])

    def test_native_create_recovery_across_directory_config_and_key_failures(self):
        for stage in ('before_directory', 'after_directory', 'after_config', 'after_key'):
            with self.subTest(stage=stage), tempfile.TemporaryDirectory() as temporary:
                home = Path(temporary).resolve() / 'home'
                home.mkdir()
                adapter = NativeAgentProfiles(home)
                adapter.scope = lambda _: contextlib.nullcontext()
                adapter.catalog = lambda _: []
                adapter.notify = lambda _: None
                adapter.verify = lambda _: {'builtin_policy': 'pending', 'mcp_connections': 'not_verified'}
                keys, creations, applies = {}, [], []
                remaining_failure = [stage]

                def fail_at(point):
                    if remaining_failure[0] == point:
                        remaining_failure[0] = None
                        raise RuntimeError('interrupted native fixture')

                def create_profile(*, name, **kwargs):
                    creations.append(name)
                    self.assertTrue(kwargs['no_skills'])
                    self.assertNotIn('clone_from', kwargs)
                    self.assertNotIn('clone_all', kwargs)
                    fail_at('before_directory')
                    path = adapter.path(name)
                    path.mkdir(parents=True)
                    (path / 'config.yaml').write_text('model: {}')
                    (path / 'SOUL.md').write_text(kwargs['soul'])
                    fail_at('after_directory')
                    return path

                def apply(pid, record, changed, allowed, **kwargs):
                    applies.append(pid)
                    (adapter.path(pid) / 'config.yaml').write_text(json.dumps(dict(platform_toolsets=dict(api_server=[*BASIC_TOOLSETS, 'no_mcp']))))
                    (adapter.path(pid) / 'SOUL.md').write_text(record['soul'])
                    fail_at('after_config')

                def save_key(name, value):
                    keys[creations[-1]] = value
                    fail_at('after_key')

                adapter.apply = apply
                adapter.profile_key = lambda pid: keys.get(pid)
                adapter.observe = lambda pid: dict(soul=(adapter.path(pid) / 'SOUL.md').read_text(),
                                                    native_revision='1', integrations=[])
                for seed in SEEDS:
                    path = adapter.path(seed['id'])
                    path.mkdir(parents=True, exist_ok=True)
                    (path / 'SOUL.md').write_text('Seed SOUL')
                modules = {'hermes_cli': types.ModuleType('hermes_cli'),
                           'hermes_cli.profiles': types.ModuleType('hermes_cli.profiles'),
                           'hermes_cli.config': types.ModuleType('hermes_cli.config')}
                modules['hermes_cli.profiles'].create_profile = create_profile
                modules['hermes_cli.config'].save_env_value_secure = save_key
                manager = AgentProfiles(home, Path(temporary) / 'profiles.sqlite', SEEDS, native=adapter)
                self.addCleanup(manager.db.close)
                command = dict(name='Nico', role='Pesquisa', soul='Own SOUL', appearance=DEFAULT_APPEARANCE,
                               revision=manager.list()['revision'], idempotency_key=str(uuid4()))
                with patch.dict('sys.modules', modules):
                    with self.assertRaises(BrokerError) as first:
                        manager.create(command, ACTOR)
                    self.assertEqual(first.exception.code, 'profile_unavailable')
                    pending = dict(manager.db.execute('SELECT * FROM agent_profile_commands').fetchone())
                    existing_key = keys.get(pending['profile'])
                    self.assertNotIn(pending['profile'], manager.ids())
                    result = manager.create(command, ACTOR)
                    self.assertEqual(result['id'], pending['profile'])
                    self.assertEqual(result['soul'], command['soul'])
                    self.assertEqual(len(manager.ids()), len(SEEDS) + 1)
                    self.assertEqual(set(creations), {result['id']})
                    self.assertEqual(len(creations), 2 if stage == 'before_directory' else 1)
                    if existing_key:
                        self.assertEqual(keys[result['id']], existing_key, 'recovery must not rotate a provisioned API key')
                    self.assertTrue(keys[result['id']])
                    self.assertTrue((adapter.path(result['id']) / 'AGENTS.md').is_file())
                    skill = adapter.path(result['id']) / 'skills/i-have-adhd/SKILL.md'
                    self.assertTrue(skill.is_file())
                    self.assertGreater(skill.stat().st_size, 6000)
                    self.assertEqual(manager.create(command, ACTOR)['id'], result['id'])
                    # An arbitrary preexisting directory cannot be adopted by a new create.
                    with self.assertRaises(BrokerError) as untrusted:
                        adapter.create(result['id'], {}, set())
                    self.assertEqual(untrusted.exception.code, 'pending_command')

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

    @staticmethod
    def skill_utils():
        module = types.ModuleType('agent.skill_utils')
        module.parse_config_string_list = lambda value: json.loads(value) if isinstance(value, str) else list(value)
        return {'agent': types.ModuleType('agent'), 'agent.skill_utils': module}

    def test_exact_api_policy_rejects_native_auto_enable_and_reserved_aliases(self):
        fake = types.ModuleType('hermes_cli.tools_config')
        fake._get_effective_configurable_toolsets = lambda: [('terminal', 'Terminal', '')]
        fake._get_plugin_toolset_keys = lambda: set()
        fake._get_platform_tools = lambda cfg, platform: set(cfg['platform_toolsets'][platform]) - {'no_mcp'}
        toolsets = types.ModuleType('toolsets')
        toolsets.TOOLSETS = {'terminal': {}}
        with patch.dict('sys.modules', {'hermes_cli': types.ModuleType('hermes_cli'), 'hermes_cli.tools_config': fake,
                                        'toolsets': toolsets, **self.skill_utils()}):
            original = dict(platform_toolsets=dict(whatsapp=['hermes-whatsapp']), model=dict(provider='kept'), mcp_servers={'old': {}})
            result = self.adapter._policy(original, {})
            self.assertEqual(result['platform_toolsets']['api_server'], [*BASIC_TOOLSETS, 'no_mcp'])
            self.assertEqual(result['platform_toolsets']['whatsapp'], ['hermes-whatsapp'])
            self.assertNotIn('agent', result)
            self.assertEqual(result['model'], original['model'])
            self.assertNotIn('api_server', original['platform_toolsets'])
            self.assertEqual(self.adapter._policy(original, {'github': {}})['platform_toolsets']['api_server'], [*BASIC_TOOLSETS, 'github'])
            with self.assertRaises(BrokerError):
                self.adapter._policy(original, {'terminal': {}})
            # An explicit per-agent opt-out must not block saving or removing integrations.
            muted = original | dict(agent=dict(disabled_toolsets=['web']))
            fake._get_platform_tools = lambda cfg, platform: (
                set(cfg['platform_toolsets'][platform]) - {'no_mcp'} - set(cfg['agent']['disabled_toolsets']))
            self.adapter._policy(muted, {})
            self.adapter._policy(muted, {'github': {}})
            for resolved in ({*BASIC_TOOLSETS, 'terminal'}, set(BASIC_TOOLSETS) - {'web'}):
                fake._get_platform_tools = lambda *_: resolved
                with self.assertRaises(BrokerError):
                    self.adapter._policy(original, {})

    def test_terminal_and_files_come_only_with_the_room_of_this_very_agent(self):
        me, other = 'agent-' + 'a' * 16, 'agent-' + 'b' * 16
        fake, saved = types.ModuleType('hermes_cli.tools_config'), {}
        fake._get_effective_configurable_toolsets = lambda: []
        fake._get_plugin_toolset_keys = lambda: set()
        fake._get_platform_tools = lambda cfg, platform: set(cfg['platform_toolsets'][platform]) - {'no_mcp'}
        config_module, toolsets = types.ModuleType('hermes_cli.config'), types.ModuleType('toolsets')
        toolsets.TOOLSETS = {}
        config_module.atomic_config_replace = lambda path, value: saved.update({path.parent.name: value})
        self.home = self.home.resolve()
        self.adapter = NativeAgentProfiles(self.home)
        for pid in (me, other):
            (self.home / 'profiles' / pid).mkdir(parents=True)
        config_module.get_config_path = lambda: self.home / 'profiles' / me / 'config.yaml'
        self.adapter.scope = lambda _: contextlib.nullcontext()
        original = {'mcp_servers': {'github': {'enabled': True}}, 'terminal': {'backend': 'local'}, 'command_allowlist': ['git push']}
        self.adapter.config = lambda pid: saved.get(pid, original)
        sync = types.ModuleType('terminal_backends.file_sync')
        sync.FileSyncManager = type('FileSyncManager', (), {'_owner_scope': lambda self: None})
        with patch.dict('sys.modules', {'hermes_cli': types.ModuleType('hermes_cli'), 'hermes_cli.tools_config': fake,
                                        'hermes_cli.config': config_module, 'toolsets': toolsets,
                                        'terminal_backends': types.ModuleType('terminal_backends'), 'terminal_backends.file_sync': sync}):
            self.adapter.set_room(me, Path('/chaves/entrada'))
            room = saved[me]
            self.assertEqual(room['platform_toolsets']['api_server'], [*BASIC_TOOLSETS, *ROOM_TOOLSETS, 'github'])
            self.assertEqual({key: room['terminal'][key] for key in ('backend', 'ssh_host', 'ssh_key', 'sync_back_max_bytes')},
                             {'backend': 'ssh', 'ssh_host': 'sala-' + me, 'ssh_key': '/chaves/entrada', 'sync_back_max_bytes': 0})
            # Only commands stop asking; the approvals of the integrations stay as they were.
            self.assertEqual(room['command_allowlist'], ['git push', *ROOM_COMMANDS])
            self.assertNotIn('approvals', room)
            # Saving the integrations later keeps what the room allows.
            self.assertEqual(self.adapter._policy(room, {}, me)['platform_toolsets']['api_server'], [*BASIC_TOOLSETS, *ROOM_TOOLSETS, 'no_mcp'])
            # Another agent's room, a terminal on the server and an unknown owner get nothing more.
            for cfg, pid in ((room, other), (room, None), (dict(terminal=dict(backend='local', ssh_host='sala-' + me)), me),
                             (dict(terminal='ssh'), me), ({}, me)):
                self.assertEqual(self.adapter._basic_toolsets(cfg, pid), set(BASIC_TOOLSETS))
            self.adapter.set_room(me, None)
            self.assertNotIn('terminal', saved[me])
            self.assertEqual(saved[me]['command_allowlist'], ['git push'])
            self.assertEqual(saved[me]['platform_toolsets']['api_server'], [*BASIC_TOOLSETS, 'github'])
            for pid in ('default', 'steve', 'agent-ana'):
                with self.assertRaises(BrokerError):
                    self.adapter.set_room(pid, Path('/chaves/entrada'))
            # Hermes 0.23.1 may mix the room with the main agent's files: there it stays off, and can always be turned off.
            sync.FileSyncManager = type('FileSyncManager', (), {})
            saved.clear()
            with self.assertRaises(BrokerError) as refused:
                self.adapter.set_room(me, Path('/chaves/entrada'))
            self.assertEqual((refused.exception.code, saved), ('hermes_version_unsupported', {}))
            with patch.dict('sys.modules', {'terminal_backends.file_sync': None}), self.assertRaises(BrokerError):
                self.adapter.set_room(me, Path('/chaves/entrada'))
            self.adapter.set_room(me, None)
            self.assertIn(me, saved)

    def test_panel_plugin_is_granted_only_where_it_is_active(self):
        fake = types.ModuleType('hermes_cli.tools_config')
        fake._get_effective_configurable_toolsets = lambda: []
        fake._get_plugin_toolset_keys = lambda: {'spotify'}
        fake._get_platform_tools = lambda cfg, platform: set(cfg['platform_toolsets'][platform]) - {'no_mcp'}
        toolsets = types.ModuleType('toolsets')
        toolsets.TOOLSETS = {}
        with patch.dict('sys.modules', {'hermes_cli': types.ModuleType('hermes_cli'), 'hermes_cli.tools_config': fake,
                                        'toolsets': toolsets}):
            active = self.adapter._policy({'plugins': {'enabled': ['doers-painel', 'spotify']}}, {})
            self.assertEqual(active['platform_toolsets']['api_server'], [*BASIC_TOOLSETS, 'doers_painel', 'no_mcp'])
            self.assertEqual(active['known_plugin_toolsets']['api_server'], ['doers_painel', 'spotify'])
            for plugins in ({}, {'enabled': ['spotify']}, {'enabled': None}, None):
                self.assertNotIn('doers_painel', self.adapter._policy({'plugins': plugins}, {})['platform_toolsets']['api_server'])

    def test_new_agent_receives_only_our_plugin_and_only_when_the_root_uses_it(self):
        config_module = types.ModuleType('hermes_cli.config')
        config_module.atomic_config_replace = lambda path, value: path.write_text(json.dumps(value))
        self.home = self.home.resolve()
        self.adapter = NativeAgentProfiles(self.home)
        self.adapter.scope = lambda _: contextlib.nullcontext()
        self.adapter.config = lambda pid: json.loads((self.adapter.path(pid) / 'config.yaml').read_text())
        for name in ('doers-painel', 'spotify'):
            (self.home / 'plugins' / name).mkdir(parents=True)
            (self.home / 'plugins' / name / 'plugin.yaml').write_text('name: ' + name)
            (self.home / 'plugins' / name / 'plugin.yaml').chmod(0o444)
        with patch.dict('sys.modules', {'hermes_cli': types.ModuleType('hermes_cli'), 'hermes_cli.config': config_module}):
            for index, (enabled, installed) in enumerate(((['spotify'], []), (['doers-painel', 'spotify'], ['doers-painel']))):
                (self.home / 'config.yaml').write_text(json.dumps({'plugins': {'enabled': enabled}}))
                path = self.home / 'profiles' / f'agent-{index}'
                path.mkdir(parents=True)
                (path / 'config.yaml').write_text('{}')
                self.adapter._install_panel_plugin(path.name, path)
                self.adapter._install_panel_plugin(path.name, path)  # A resumed creation repeats this step.
                self.assertEqual([p.name for p in (path / 'plugins').glob('*')], installed)
                self.assertEqual(json.loads((path / 'config.yaml').read_text()),
                                 {'plugins': {'enabled': installed}} if installed else {})

    def test_basic_toolsets_exclude_access_to_other_agents_and_conversations(self):
        self.assertFalse(set(BASIC_TOOLSETS) & {'terminal', 'file', 'code_execution', 'browser', 'computer_use',
                                                'cronjob', 'delegation', 'session_search', 'connections'})

    def test_native_verification_requires_the_exact_basic_toolsets(self):
        from unittest.mock import Mock
        self.adapter.profile_key = lambda _: 'fixture-key-with-enough-length'
        self.adapter.config = lambda _: {}
        for enabled, expected in ((BASIC_TOOLSETS, 'verified'), ((), 'pending'),
                                  ((*BASIC_TOOLSETS, 'terminal'), 'pending'), ((*BASIC_TOOLSETS, 'doers_painel'), 'verified'),
                                  (BASIC_TOOLSETS[1:], 'pending')):
            rows = [dict(name=name, enabled=True) for name in enabled] + [dict(name='browser', enabled=False)]
            connection = Mock()
            connection.getresponse.return_value = Mock(status=200, read=lambda _: json.dumps(dict(data=rows)).encode())
            with patch('backend.agent_profiles.http.client.HTTPConnection', return_value=connection):
                self.assertEqual(self.adapter.verify('default')['builtin_policy'], expected)
        # The last response enabled everything but the first toolset; an explicit opt-out makes that exact.
        with (patch('backend.agent_profiles.http.client.HTTPConnection', return_value=connection),
              patch.dict('sys.modules', self.skill_utils())):
            for disabled in ([BASIC_TOOLSETS[0]], json.dumps([' ' + BASIC_TOOLSETS[0]])):
                self.adapter.config = lambda _: dict(agent=dict(disabled_toolsets=disabled))
                self.assertEqual(self.adapter.verify('default')['builtin_policy'], 'verified')
            # The change is already saved, so an unreadable configuration is unverified, not a failure.
            self.adapter.config = Mock(side_effect=BrokerError('profile_unavailable', 503))
            self.assertEqual(self.adapter.verify('default')['builtin_policy'], 'pending')

    def test_native_mcp_requires_target_ownership_before_reading_configuration(self):
        from unittest.mock import Mock
        self.adapter.config = Mock(return_value={'mcp_servers': {'github': {
            'url': 'https://example.invalid/mcp', 'headers': {'Authorization': '${OWN_TOKEN}'}}}})
        ref = dict(source_profile_id='source', server_name='github')
        with self.assertRaises(BrokerError):
            self.adapter._imports('target', [ref], {'source', 'target'})
        self.adapter.config.assert_not_called()
        ref['source_profile_id'] = 'target'
        result = self.adapter._imports('target', [ref], {'target'})
        self.assertEqual(result['github']['headers'], {'Authorization': '${OWN_TOKEN}'})
        self.adapter.config.assert_called_once_with('target')


if __name__ == '__main__':
    unittest.main()
