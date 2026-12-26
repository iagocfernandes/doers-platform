"""Official rules over files of a temporary home. `native_admin_smoke` repeats the steps on a real install."""
import contextlib
import json
import os
import shutil
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.broker import ControlBroker, broker_listener
from backend.official_rules import MAX_CONTENT, NativeRules, create_tables, validate_rule_action
from backend.operations import BrokerError, OperationClient
from backend.test_agent_learnings import FakeHistory, key
from backend.test_controls import ControlsHTTPTests
from backend.test_platform import AGENT_A, ORG_A, USER_A

FRONT = '---\nname: {0}\ndescription: Como fazer.\n---\n\n'
OTHER = 'a0000000-0000-0000-0000-0000000000ff'


class FakeRules(FakeHistory):
    transient = frozenset(('__pycache__',))

    def set_lock(self, skill, locked):
        (self.locks.add if locked else self.locks.discard)(skill)

    def is_set(self, skill):
        return skill in self.locks

    @contextlib.contextmanager
    def recorded(self, skill, folder):
        before, result = self.files(folder.relative_to(self.home / 'skills')), {}
        yield result
        result['entry'] = self.add('edit', skill, before, self.files(folder.relative_to(self.home / 'skills')), 'user')

    def edit(self, skill, content):
        if self.refuse:
            return False
        next(folder for name, folder in self.active(self.home) if folder.name == skill).joinpath('SKILL.md').write_text(content)
        return True


def install(test):
    temp = tempfile.TemporaryDirectory()
    test.addCleanup(temp.cleanup)
    test.home = Path(temp.name).resolve()
    test.broker = ControlBroker([{'organization_id': ORG_A, 'agent_id': AGENT_A, 'hermes_home': str(test.home)}],
                                str(test.home / 'audit.sqlite'))
    test.native = test.broker.rule_native = test.broker.skill_history = FakeRules(test.home)
    (test.home / 'config.yaml').write_text('skills:\n  disabled: []\n')
    for name in ('proposta', 'livre'):
        test.native.learn(name, FRONT.format(name) + 'Passo um\n')
    test.native.learn('proposta', 'Prezado\n', 'modelos/carta.md')


class OfficialRuleTests(unittest.TestCase):
    def setUp(self):
        install(self)

    def request(self, operation, **kwargs):
        return self.broker.request(operation, ORG_A, AGENT_A, **kwargs)

    def act(self, action, actor=USER_A, **fields):
        return self.request('rule_action', actor_id=actor, change={'action': action, 'idempotency_key': key()} | fields)

    def detail(self, skill='proposta', **kwargs):
        return self.request('rule_detail', skill=skill, **kwargs)

    def approve(self, skill='proposta', **fields):
        return self.act('approve', skill=skill, digest=self.detail(skill)['digest'], **fields)

    def rule(self):
        return self.request('rules')['rules'][0]

    def refused(self, code, call, *args, **kwargs):
        with self.assertRaises(BrokerError) as caught:
            call(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def file(self, name='SKILL.md', skill='proposta'):
        return self.home / 'skills' / skill / name

    def test_approval_locks_the_skill_and_the_others_keep_learning(self):
        before = self.request('rules')
        self.assertEqual((before['rules'], before['candidates']), ([], ['livre', 'proposta']))
        seen = self.detail()
        self.assertEqual((seen['text'], seen['files'], seen['version']), ('\nPasso um', 2, None))
        result = self.approve()
        self.assertEqual(result['candidates'], ['livre'])
        self.assertEqual({k: self.rule()[k] for k in ('skill', 'version', 'state', 'enabled', 'actor')},
                         dict(skill='proposta', version=1, state='current', enabled=True, actor=USER_A))
        self.assertEqual(self.native.locks, {'proposta'})
        rows = {r['skill']: r for r in self.request('learnings')['learnings'][::-1]}
        self.assertEqual((rows['proposta']['action'], rows['proposta']['reason']), (None, 'official'))
        self.assertEqual(rows['livre']['action'], 'archive')

    def test_text_that_changed_since_it_was_seen_is_not_approved(self):
        seen = self.detail()['digest']
        self.file().write_text(FRONT.format('proposta') + 'Outro\n')
        self.refused('rule_stale', self.act, 'approve', skill='proposta', digest=seen)
        self.assertEqual((self.native.locks, self.request('rules')['rules']), (set(), []))

    def test_undo_stays_refused_even_when_someone_unlocks_outside(self):
        entry = self.native.learn('proposta', FRONT.format('proposta') + 'Passo dois\n')
        self.approve()
        self.native.locks.clear()
        self.assertEqual(self.rule()['state'], 'unlocked')
        self.refused('learning_official', self.request, 'learning_action', actor_id=USER_A,
                     change={'action': 'undo', 'learning_id': entry, 'idempotency_key': key()})
        self.act('restore', skill='proposta', version=1)
        self.assertEqual((self.rule()['state'], self.rule()['version']), ('current', 1))

    def test_an_outside_change_shows_and_can_be_restored_or_approved(self):
        self.approve()
        self.file().write_text(FRONT.format('proposta') + 'Passo um\nPor fora\n')
        self.file('modelos/carta.md').unlink()
        self.file('extra.md').write_text('novo\n')
        self.assertEqual(self.rule()['state'], 'changed')
        changes = self.detail()['changes']['files']
        self.assertEqual([(f['name'], f['state']) for f in changes],
                         [('SKILL.md', 'changed'), ('extra.md', 'added'), ('modelos/carta.md', 'removed')])
        self.assertIn(['added', 'Por fora'], changes[0]['lines'])
        self.refused('rule_changed', self.act, 'publish', skill='proposta', version=1, content='Novo')
        self.act('restore', skill='proposta', version=1)
        self.assertEqual((self.rule()['state'], self.file('modelos/carta.md').read_text(), self.file('extra.md').exists()),
                         ('current', 'Prezado\n', False))
        self.file('extra.md').write_text('novo\n')
        self.approve()
        self.assertEqual((self.rule()['state'], self.rule()['version']), ('current', 2))

    def test_new_version_keeps_name_and_files_and_an_older_one_comes_back(self):
        self.approve()
        self.act('publish', skill='proposta', version=1, content='Passo novo')
        self.assertEqual(self.file().read_text(), FRONT.format('proposta') + 'Passo novo\n')
        self.assertEqual((self.native.rows[0]['action'], self.native.rows[0]['actor']), ('edit', 'user'))
        self.refused('rule_stale', self.act, 'publish', skill='proposta', version=1, content='Atrasado')
        self.refused('rule_unchanged', self.act, 'publish', skill='proposta', version=2, content='Passo novo')
        self.assertIn(['added', 'Passo um'], self.detail(version=1)['changes']['files'][0]['lines'])
        self.act('restore', skill='proposta', version=1)
        self.assertEqual((self.rule()['version'], self.file().read_text()), (3, FRONT.format('proposta') + 'Passo um\n'))
        self.assertEqual([v['version'] for v in self.detail()['versions']], [3, 2, 1])

    def test_a_missing_rule_comes_back_complete(self):
        self.file().chmod(0o755)
        self.approve()
        for name in ('SKILL.md', 'modelos/carta.md'):
            self.file(name).unlink()
        self.assertEqual(self.rule()['state'], 'missing')
        self.assertEqual(self.detail()['text'], '\nPasso um')
        self.act('restore', skill='proposta', version=1)
        self.assertEqual((self.rule()['state'], self.file().stat().st_mode & 0o777), ('current', 0o755))

    def test_retiring_unlocks_and_a_new_approval_continues_the_history(self):
        self.approve()
        self.act('retire', skill='proposta', version=1)
        self.assertEqual((self.native.locks, self.request('rules')['rules']), (set(), []))
        self.approve()
        self.assertEqual(self.rule()['version'], 2)

    def test_suggestions_wait_for_the_owner(self):
        self.act('suggest', actor=OTHER, skill='proposta')
        (new,) = self.request('rules')['suggestions']
        self.assertEqual((new['change'], new['actor'], self.native.locks), (False, OTHER, set()))
        self.approve(suggestion=new['id'])
        self.act('suggest', actor=OTHER, skill='proposta', content='Sugerido')
        (edit,) = self.request('rules')['suggestions']
        self.assertEqual(self.detail(suggestion=edit['id'])['suggestion']['content'], 'Sugerido')
        self.assertIn('Passo um', self.file().read_text())
        self.act('publish', skill='proposta', version=1, content='Sugerido', suggestion=edit['id'])
        self.assertEqual((self.request('rules')['suggestions'], self.rule()['version']), ([], 2))
        self.refused('rule_suggestion_closed', self.act, 'dismiss', suggestion=edit['id'])
        self.act('suggest', actor=OTHER, skill='proposta', content='Outra')
        change = {'action': 'dismiss', 'suggestion': self.request('rules')['suggestions'][0]['id'], 'idempotency_key': key()}
        self.request('rule_action', actor_id=USER_A, change=change)
        self.assertTrue(self.request('rule_action', actor_id=USER_A, change=change)['command']['replayed'])
        self.refused('rule_stale', self.act, 'suggest', skill='livre', content='Sem regra')

    def test_a_suggested_text_is_only_answered_by_publishing(self):
        self.approve()
        self.act('suggest', actor=OTHER, skill='proposta', content='Sugerido')
        (edit,) = self.request('rules')['suggestions']
        self.file().write_text(FRONT.format('proposta') + 'Por fora\n')
        self.refused('invalid_change', self.approve, suggestion=edit['id'])
        self.approve()
        self.assertEqual(self.detail(suggestion=edit['id'])['suggestion']['version'], 1)
        self.assertEqual((self.rule()['version'], len(self.request('rules')['suggestions'])), (2, 1))

    def test_undo_finds_the_rule_when_the_name_differs_from_the_folder(self):
        self.native.learn('pasta', FRONT.format('nome') + 'Um\n')
        before = self.native.files('pasta')
        self.file('references/x.md', 'pasta').parent.mkdir()
        self.file('references/x.md', 'pasta').write_text('novo\n')
        entry = self.native.add('write_file', 'nome', [], [f for f in self.native.files('pasta') if f not in before])
        self.approve('pasta')
        self.native.locks.clear()
        self.refused('learning_official', self.request, 'learning_action', actor_id=USER_A,
                     change={'action': 'undo', 'learning_id': entry, 'idempotency_key': key()})

    def test_another_skill_with_the_same_name_is_reported(self):
        self.approve()
        self.native.learn('sosia', FRONT.format('proposta') + 'Outro\n')
        self.assertEqual(self.rule()['state'], 'ambiguous')
        self.assertEqual(self.request('rules')['candidates'], ['livre'])
        self.refused('rule_ambiguous', self.act, 'restore', skill='proposta', version=1)
        self.act('retire', skill='proposta', version=1)

    def test_a_skill_inside_the_folder_keeps_learning(self):
        self.native.learn('proposta/filha', FRONT.format('filha') + 'Um\n')
        self.approve()
        self.native.learn('proposta/filha', FRONT.format('filha') + 'Dois\n')
        self.native.learn('proposta/nova', FRONT.format('nova') + 'Um\n')
        self.assertEqual((self.rule()['state'], self.detail()['files']), ('current', 2))
        self.file('extra.md').write_text('novo\n')
        self.act('restore', skill='proposta', version=1)
        self.assertIn('Dois', self.file('filha/SKILL.md').read_text())
        self.assertTrue(self.file('nova/SKILL.md').exists())

    def test_a_skill_file_in_a_support_folder_is_part_of_the_rule(self):
        self.native.learn('proposta', 'exemplo\n', 'templates/ex/SKILL.md')
        self.native.learn('proposta', 'guia\n', 'templates/ex/guia.md')
        self.approve()
        self.assertEqual(self.detail()['files'], 4)
        self.file('templates/ex/guia.md').write_text('outro\n')
        self.file('modelos/SKILL.md').write_text('solto\n')
        self.file('templates/SKILL.md').write_text('solto\n')
        self.assertEqual(self.rule()['state'], 'changed')
        self.file('modelos/SKILL.md').unlink()
        self.act('restore', skill='proposta', version=1)
        self.assertEqual((self.rule()['state'], self.file('templates/ex/guia.md').read_text(), self.file('templates/SKILL.md').exists()),
                         ('current', 'guia\n', False))

    def test_a_common_skill_near_a_rule_is_still_recovered(self):
        self.native.learn('geral/devops', FRONT.format('devops') + 'Um\n')
        for skill, folder in (('deploy', 'devops/deploy'), ('filha', 'geral/devops/filha')):
            with self.subTest(skill=skill):
                self.native.learn(folder, FRONT.format(skill) + 'Um\n')
                self.native.learn(folder, 'x\n', 'references/a.md')
                before = self.native.files(folder)
                shutil.rmtree(self.home / 'skills' / folder)
                self.native.add('delete', skill, before, [])
        self.approve('devops')
        rows = {r['skill']: r['action'] for r in self.request('learnings')['learnings'] if r['kind'] == 'removed'}
        self.assertEqual(rows, {'deploy': 'recover', 'filha': 'recover'})

    def test_a_change_that_stops_halfway_stays_in_the_history(self):
        records = []

        class Ledger:
            states = [['antes'], ['meio']]
            capture_before = lambda self, folder: self.states.pop(0)  # noqa: E731
            record_mutation = lambda self, *args, **kwargs: records.append(kwargs['before'])  # noqa: E731
        native = NativeRules.__new__(NativeRules)
        native.ledger = Ledger()
        with self.assertRaises(OSError), native.recorded('proposta', self.home):
            raise OSError
        self.assertEqual(records, [['antes']])

    def test_restore_when_a_file_and_a_folder_traded_places(self):
        self.file('nota').write_text('arquivo\n')
        self.approve()
        self.file('nota').unlink()
        self.file('nota/dentro.md').parent.mkdir()
        self.file('nota/dentro.md').write_text('x\n')
        self.file('modelos/carta.md').unlink()
        self.file('modelos').rmdir()
        self.file('modelos').write_text('x\n')
        self.act('restore', skill='proposta', version=1)
        self.assertEqual((self.rule()['state'], self.file('nota').read_text()), ('current', 'arquivo\n'))

    def test_a_lock_from_before_the_approval_stays_after_it(self):
        self.native.locks.add('proposta')
        self.approve()
        self.file('extra.md').write_text('novo\n')
        self.approve()
        self.act('retire', skill='proposta', version=2)
        self.assertEqual(self.native.locks, {'proposta'})

    def test_an_unreadable_lock_record_is_never_rewritten(self):
        written = []

        class Usage:
            def is_locked(self, skill):
                raise ValueError('corrupt')

            def set_locked(self, skill, locked):
                written.append(skill)
        native = NativeRules.__new__(NativeRules)
        native.usage = Usage()
        self.refused('rule_lock_unreadable', native.set_lock, 'proposta', True)
        self.assertEqual((written, native.is_set('proposta')), ([], False))

    def test_the_longest_accented_rule_crosses_the_real_socket(self):
        self.approve()
        path = tempfile.mktemp(dir='/tmp', suffix='.sock')
        with broker_listener(self.broker, path, os.getuid()) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                result = OperationClient(path).request('rule_action', ORG_A, AGENT_A, actor_id=USER_A, change={
                    'action': 'publish', 'skill': 'proposta', 'version': 1, 'content': 'ç' * (MAX_CONTENT - 1), 'idempotency_key': key()})
            finally:
                server.shutdown()
        os.unlink(path)
        self.assertEqual(result['rules'][0]['version'], 2)
        self.refused('invalid_change', self.detail, version=10 ** 30)

    def test_a_missing_rule_comes_back_even_when_a_support_folder_has_its_own_skill_file(self):
        self.file('modelos/exemplo/SKILL.md').parent.mkdir(parents=True)
        self.file('modelos/exemplo/SKILL.md').write_text(FRONT.format('exemplo') + 'Exemplo\n')
        self.approve()
        self.file().unlink()
        self.assertEqual(self.rule()['state'], 'missing')
        self.act('restore', skill='proposta', version=1)
        self.assertEqual((self.rule()['state'], self.file().exists()), ('current', True))

    def test_what_cannot_be_vouched_for_is_refused(self):
        self.native.learn('hermes-agent', 'essencial\n')
        self.refused('rule_protected', self.act, 'approve', skill='hermes-agent', digest='0' * 64)
        self.native.learn('grupo/livre', 'copia\n')
        self.refused('rule_ambiguous', self.detail, 'livre')
        self.assertEqual(self.request('rules')['candidates'], ['proposta'])
        self.file('atalho').symlink_to('/etc/hosts')
        self.refused('rule_unsupported_files', self.detail)
        self.refused('rule_missing', self.detail, 'nada')

    def test_text_with_a_credential_is_never_overwritten_by_its_filtered_copy(self):
        self.file().write_text(FRONT.format('proposta') + 'Passo um\npassword: abcdefgh1234\n')
        self.approve()
        shown = self.detail()
        self.assertFalse(shown['editable'])
        self.assertNotIn('abcdefgh1234', json.dumps(shown))
        self.refused('rule_sensitive', self.act, 'publish', skill='proposta', version=1, content='Novo')
        self.refused('rule_sensitive', self.act, 'suggest', skill='proposta', content='password: abcdefgh1234')

    def test_a_refusal_by_hermes_keeps_the_approved_version(self):
        self.approve()
        self.native.refuse = True
        self.refused('rule_rejected', self.act, 'publish', skill='proposta', version=1, content='Novo')
        self.assertEqual((self.rule()['version'], self.rule()['state']), (1, 'current'))

    def test_an_official_process_is_not_switched_off_but_can_be_switched_on(self):
        self.approve()
        listed = self.request('processes')
        item = next(p for p in listed['processes'] if p['name'] == 'proposta')
        self.assertEqual((item['official'], item['capabilities']['toggle']), (True, False))
        self.refused('learning_official', self.request, 'process_activation', profile_id='default', process_id=item['id'], actor_id=USER_A,
                     change={'enabled': False, 'revision': listed['revision'], 'idempotency_key': key()})
        (self.home / 'config.yaml').write_text('skills:\n  disabled: [proposta]\n')
        item = next(p for p in self.request('processes')['processes'] if p['name'] == 'proposta')
        self.assertEqual((self.rule()['enabled'], item['capabilities']['toggle']), (False, True))

    def test_replay_does_nothing_twice_and_audit_has_no_text(self):
        self.approve()
        change = {'action': 'publish', 'skill': 'proposta', 'version': 1, 'content': 'Frase marcada', 'idempotency_key': key()}
        self.request('rule_action', actor_id=USER_A, change=change)
        self.assertTrue(self.request('rule_action', actor_id=USER_A, change=change)['command']['replayed'])
        self.assertEqual(self.rule()['version'], 2)
        self.assertNotIn('Frase marcada', str(self.broker.audit.execute('SELECT * FROM commands').fetchall()))

    def test_only_known_fields(self):
        good = {'action': 'suggest', 'skill': 'proposta', 'idempotency_key': key()}
        self.assertEqual(validate_rule_action(good), good)
        for bad in ({}, good | {'action': 'purge'}, good | {'skill': '../x'}, good | {'content': ''}, good | {'content': 'x' * (MAX_CONTENT + 1)},
                    good | {'version': 1}, good | {'action': 'retire', 'version': True}, good | {'action': 'approve', 'digest': 'x'},
                    good | {'action': 'share', 'version': 1, 'profile': '../x'}, good | {'action': 'share', 'version': 1}):
            with self.subTest(bad=str(bad)[:90]), self.assertRaises((ValueError, TypeError, AttributeError)):
                validate_rule_action(bad)


class TwoAgents:
    """Hermes answers for the agent whose scope is open, like the real process does."""
    def __init__(self, agents):
        self.agents, self.current = agents, None

    @contextlib.contextmanager
    def scope(self, _, profile_id):
        assert self.current is None, 'one scope inside another'
        self.current = profile_id or 'default'
        try:
            yield
        finally:
            self.current = None

    def __getattr__(self, name):
        return getattr(self.agents[self.current or 'default'], name)


class SharedRuleTests(OfficialRuleTests):
    """Everything one agent does keeps working when a second one exists; the tests below use both."""
    def setUp(self):
        super().setUp()
        self.other = self.home / 'profiles/snoop'
        (self.other / 'skills').mkdir(parents=True)
        (self.other / 'config.yaml').write_text('skills:\n  disabled: []\n')
        self.broker = ControlBroker([{'organization_id': ORG_A, 'agent_id': AGENT_A, 'hermes_home': str(self.home), 'office_profiles': [
            {'id': 'snoop', 'name': 'Snoop', 'role': 'Apoio', 'department': 'Geral'}]}], str(self.home / 'dois.sqlite'))
        self.both = TwoAgents({'default': self.native, 'snoop': FakeRules(self.other)})
        self.broker.rule_native = self.broker.skill_history = self.both
        self.broker.profile_scope = self.both.scope
        self.snoop = self.both.agents['snoop']

    def share(self, version=1, skill='proposta', **kwargs):
        return self.act('share', skill=skill, version=version, profile='snoop', **kwargs)

    def there(self, name='SKILL.md', skill='proposta'):
        return self.other / 'skills' / skill / name

    def states(self):
        return self.rule()['state'], [(a['profile_id'], a['state']) for a in self.rule()['agents']]

    def in_snoop(self, operation='rules', **kwargs):
        return self.request(operation, profile_id='snoop', **kwargs)

    def act_there(self, action, **fields):
        return self.in_snoop('rule_action', actor_id=USER_A, change={'action': action, 'idempotency_key': key()} | fields)

    def test_the_other_agent_receives_the_approved_files_locked(self):
        self.approve()
        self.assertEqual(self.request('rules')['available_agents'], ['default', 'snoop'])
        self.share()
        self.assertEqual(self.there().read_bytes(), self.file().read_bytes())
        self.assertEqual(self.there('modelos/carta.md').read_text(), 'Prezado\n')
        self.assertEqual((self.snoop.locks, self.states()), ({'proposta'}, ('current', [('snoop', 'current')])))
        (rule,) = self.in_snoop()['rules']
        self.assertEqual((rule['version'], rule['origin'], rule['added'], rule['agents'][0]['profile_id']), (1, False, True, 'default'))
        self.assertEqual({r['skill']: r['reason'] for r in self.in_snoop('learnings')['learnings']}, {'proposta': 'official'})
        self.assertEqual([p['official'] for p in self.in_snoop('processes')['processes']], [True])

    def test_a_new_version_reaches_both_from_either_side(self):
        self.approve()
        self.share()
        self.act('publish', skill='proposta', version=1, content='Dois')
        self.assertIn('Dois', self.there().read_text())
        self.act_there('publish', skill='proposta', version=2, content='Tres')
        self.assertIn('Tres', self.file().read_text())
        self.act('restore', skill='proposta', version=1)
        self.assertEqual((self.there().read_text(), self.rule()['version']), (FRONT.format('proposta') + 'Passo um\n', 4))
        self.assertEqual(self.states(), ('current', [('snoop', 'current')]))
        rows = self.in_snoop('learnings')['learnings']
        self.assertEqual({r['actor'] for r in rows}, {USER_A})

    def test_open_conversations_are_told_only_when_the_text_changed_there(self):
        self.approve()
        self.assertIsNone(self.request('rules')['changed_at'])
        self.share()
        self.assertIsNone(self.request('rules')['changed_at'])
        first = self.in_snoop()['changed_at']
        self.assertIsNotNone(first)
        self.act('publish', skill='proposta', version=1, content='Dois')
        self.assertIsNotNone(self.request('rules')['changed_at'])
        self.assertGreater(self.in_snoop()['changed_at'], first)

    def test_an_outside_change_in_one_agent_waits_and_never_blocks_the_other(self):
        self.approve()
        self.share()
        self.there().write_text(FRONT.format('proposta') + 'Por fora\n')
        self.act('publish', skill='proposta', version=1, content='Dois')
        self.assertEqual(self.states(), ('current', [('snoop', 'changed')]))
        self.assertIn('Por fora', self.there().read_text())
        self.refused('rule_changed_there', self.share, version=2)
        self.act_there('restore', skill='proposta', version=2)
        self.assertEqual(self.states(), ('current', [('snoop', 'current')]))

    def test_an_agent_that_could_not_be_updated_shows_as_behind_and_catches_up(self):
        self.approve()
        self.share()
        held = self.snoop.set_lock
        self.snoop.set_lock = lambda *_: (_ for _ in ()).throw(BrokerError('rule_lock_unreadable', 409))
        self.act('publish', skill='proposta', version=1, content='Dois')
        self.assertEqual(self.states(), ('current', [('snoop', 'outdated')]))
        self.assertEqual(self.in_snoop()['rules'][0]['state'], 'outdated')
        self.snoop.set_lock = held
        self.share(version=2)
        self.assertEqual(self.states(), ('current', [('snoop', 'current')]))
        self.assertIn('Dois', self.there().read_text())

    def test_an_installation_that_stops_halfway_is_completed(self):
        self.approve()
        with patch('backend.official_rules.safe_write', side_effect=OSError):
            self.refused('readback_failed', self.share)
        self.assertEqual(self.states(), ('current', [('snoop', 'missing')]))
        self.share()
        self.assertEqual(self.states(), ('current', [('snoop', 'current')]))

    def test_the_other_agent_never_loses_its_own_process(self):
        self.approve()
        for folder, name in (('proposta', 'proposta'), ('outra', 'proposta'), ('grupo/proposta', 'x')):
            with self.subTest(folder=folder):
                self.snoop.learn(folder, FRONT.format(name) + 'Dele\n')
                self.refused('rule_agent_has_skill', self.share)
                self.assertIn('Dele', self.there(skill=folder).read_text())
                shutil.rmtree(self.other / 'skills' / folder)
        self.there('solto.txt').parent.mkdir()
        self.there('solto.txt').write_text('dele\n')
        self.refused('rule_agent_has_skill', self.share)
        self.assertEqual((self.snoop.locks, self.in_snoop()['rules']), (set(), []))

    def test_the_same_text_already_there_is_adopted_and_stays_when_the_rule_leaves(self):
        self.approve()
        for name, text in (('SKILL.md', self.file().read_text()), ('modelos/carta.md', 'Prezado\n')):
            self.snoop.learn('proposta', text, name)
        self.share()
        self.assertFalse(self.rule()['agents'][0]['added'])
        self.act('unshare', skill='proposta', version=1, profile='snoop')
        self.assertEqual((self.there().exists(), self.snoop.locks, self.states()), (True, set(), ('current', [])))

    def test_leaving_archives_what_the_panel_brought(self):
        self.approve()
        self.share()
        self.refused('rule_origin', self.act_there, 'unshare', skill='proposta', version=1, profile='default')
        self.act_there('unshare', skill='proposta', version=1, profile='snoop')
        self.assertEqual((self.there().exists(), self.snoop.archived(), self.snoop.locks), (False, ['proposta'], set()))
        self.assertEqual((self.states(), self.native.locks), (('current', []), {'proposta'}))
        self.share()
        self.assertEqual(self.states(), ('current', [('snoop', 'current')]))

    def test_retiring_from_any_agent_gives_the_text_back_to_all(self):
        self.approve()
        self.share()
        self.act_there('retire', skill='proposta', version=1)
        self.assertEqual((self.native.locks, self.snoop.locks), (set(), set()))
        self.assertTrue(self.file().exists() and self.there().exists())
        self.assertEqual((self.request('rules')['rules'], self.in_snoop()['rules']), ([], []))
        self.approve()
        self.assertEqual((self.rule()['version'], self.states()), (2, ('current', [])))

    def test_two_rules_with_the_same_name_stay_apart(self):
        self.approve()
        self.snoop.learn('proposta', FRONT.format('proposta') + 'Dele\n')
        self.act_there('approve', skill='proposta', digest=self.in_snoop('rule_detail', skill='proposta')['digest'])
        self.refused('rule_agent_has_skill', self.share)
        self.act('publish', skill='proposta', version=1, content='Dois')
        self.assertEqual((self.in_snoop()['rules'][0]['version'], self.states()), (1, ('current', [])))

    def test_a_suggestion_about_a_shared_rule_reaches_the_owner_in_both(self):
        self.approve()
        self.share()
        self.act_there('suggest', skill='proposta', content='Ideia')
        self.in_snoop('rule_action', actor_id=OTHER, change={'action': 'suggest', 'skill': 'proposta', 'content': 'Outra', 'idempotency_key': key()})
        ideas = {s['id'] for s in self.request('rules')['suggestions']}
        self.assertEqual(len(ideas), 2)
        first = next(s for s in ideas if self.detail(suggestion=s)['suggestion']['content'] == 'Ideia')
        self.act('publish', skill='proposta', version=1, content='Ideia', suggestion=first)
        self.assertEqual({s['id'] for s in self.in_snoop()['suggestions']}, ideas - {first})
        self.act_there('unshare', skill='proposta', version=2, profile='snoop')
        self.assertEqual(self.request('rules')['suggestions'], [])

    def test_a_credential_is_not_passed_to_another_agent(self):
        self.file('nota.md').write_text('password: abcdefgh1234\n')
        self.approve()
        self.refused('rule_sensitive', self.share)
        self.assertEqual((self.there().exists(), self.in_snoop()['rules']), (False, []))

    def test_sharing_needs_a_current_view_and_a_known_agent(self):
        self.refused('rule_stale', self.share)
        self.approve()
        self.refused('rule_stale', self.share, version=2)
        self.refused('invalid_change', self.act, 'share', skill='proposta', version=1, profile='default')
        self.refused('not_found', self.act, 'share', skill='proposta', version=1, profile='alheio')
        self.refused('rule_stale', self.act, 'unshare', skill='proposta', version=1, profile='snoop')

    def test_rules_approved_before_sharing_existed_are_kept(self):
        self.approve()
        self.broker.audit.execute('DROP TABLE official_installs')
        for _ in range(2):
            create_tables(self.broker.audit)
            self.assertEqual(self.states(), ('current', []))
        self.share()
        create_tables(self.broker.audit)
        self.assertEqual(self.states(), ('current', [('snoop', 'current')]))


class OfficialRuleHTTPTests(ControlsHTTPTests):
    def setUp(self):
        self.role = None
        super().setUp()
        install(self)
        self.panel = TestClient(create_app(settings=self.settings, gateway=self.gateway, bindings=self.bindings,
                                           operations=self.broker), base_url='http://127.0.0.1:4187')
        self.addCleanup(self.panel.close)

    def upstream(self, request):
        response = super().upstream(request)
        if self.role and request.url.path == '/rest/v1/memberships':
            return type(response)(200, json=[dict(row, role=self.role) for row in response.json()])
        return response

    def get(self, suffix='', **params):
        return self.panel.get(f'/api/agents/{AGENT_A}/rules{suffix}', headers=self.headers(),
                              params={'organization_id': ORG_A, 'profile_id': 'default'} | params)

    def post(self, **body):
        return self.panel.post(f'/api/agents/{AGENT_A}/rules/actions', headers=self.mutation_headers(), json=body | {'idempotency_key': key()},
                               params={'organization_id': ORG_A, 'profile_id': 'default'})

    def test_owner_decides_operator_suggests_viewer_reads(self):
        self.role = 'viewer'
        self.assertEqual(self.get().json()['capabilities'], {'manage': False, 'suggest': False})
        digest = self.get('/proposta').json()['digest']
        approval = {'action': 'approve', 'skill': 'proposta', 'digest': digest}
        self.assertEqual(self.post(action='suggest', skill='proposta').status_code, 403)
        self.role = 'operator'
        self.assertEqual(self.get().json()['capabilities'], {'manage': False, 'suggest': True})
        for body in (approval, {'action': 'publish', 'skill': 'proposta', 'version': 1, 'content': 'x'},
                     {'action': 'restore', 'skill': 'proposta', 'version': 1}, {'action': 'retire', 'skill': 'proposta', 'version': 1},
                     {'action': 'share', 'skill': 'proposta', 'version': 1, 'profile': 'snoop'},
                     {'action': 'unshare', 'skill': 'proposta', 'version': 1, 'profile': 'snoop'},
                     {'action': 'dismiss', 'suggestion': key()}):
            refused = self.post(**body)
            self.assertEqual((refused.status_code, refused.json()['detail']['code']), (403, 'owner_required'))
        self.assertEqual(self.native.held, [])
        suggested = self.post(action='suggest', skill='proposta').json()['suggestions'][0]
        self.assertEqual(suggested['by'], 'you')
        self.role = 'owner'
        response = self.post(**approval, suggestion=suggested['id'])
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual((response.json()['rules'][0]['state'], response.json()['suggestions']), ('current', []))
        self.assertNotIn(USER_A, response.text)
        detail = self.get('/proposta', version=1).json()
        self.assertEqual((detail['versions'][0]['by'], detail['changes']['files']), ('you', []))

    def test_a_long_rule_passes_and_a_bad_request_never_reaches_the_agent(self):
        self.role = 'owner'
        self.post(action='approve', skill='proposta', digest=self.get('/proposta').json()['digest'])
        held = len(self.native.held)
        self.assertEqual(self.post(action='publish', skill='proposta', version=1, content='ç' * (MAX_CONTENT + 1)).status_code, 400)
        self.assertEqual(self.get('/..%2fx').status_code, 404)
        self.assertEqual(self.get('/a b').status_code, 400)
        self.assertEqual(len(self.native.held), held)
        self.assertEqual(self.post(action='publish', skill='proposta', version=1, content='ç' * (MAX_CONTENT - 1)).status_code, 200)


if __name__ == '__main__':
    unittest.main()
