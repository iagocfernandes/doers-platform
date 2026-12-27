"""Learnings: read the native Skill history, undo one change, archive, restore. No Hermes runtime here;
`native_admin_smoke` repeats the same steps on a real install."""
import contextlib
import hashlib
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.agent_learnings import SUPPORT_DIRS, Learnings, validate_learning_action
from backend.app import create_app
from backend.broker import ControlBroker
from backend.operations import BrokerError
from backend.processes import clean_document
from backend.test_controls import ControlsHTTPTests
from backend.test_platform import AGENT_A, ORG_A, USER_A


def key():
    return str(uuid4())


class FakeHistory:
    """The behaviour of Hermes' ledger the panel relies on, over files of a temporary home."""
    def __init__(self, home):
        self.home, self.rows, self.blobs, self.locks, self.pins, self.held = Path(home), [], {}, set(), set(), []
        self.refuse = False

    def store(self, raw):
        digest = hashlib.sha256(raw).hexdigest()
        self.blobs[digest] = raw
        return digest

    def files(self, skill):
        root = self.home / 'skills' / skill
        return [{'path': str(p), 'sha256': self.store(p.read_bytes())} for p in sorted(root.rglob('*')) if p.is_file()]

    def add(self, action, skill, before, after, actor='agent', **evidence):
        self.rows.insert(0, dict(id=uuid4().hex[:12], ts='2026-12-20T10:00:00+00:00', actor=actor, action=action, skill=skill,
                                 evidence=evidence, before=before, after=after))
        return self.rows[0]['id']

    def learn(self, skill, text, name='SKILL.md', **options):
        before = self.files(skill)
        path = self.home / 'skills' / skill / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return self.add('patch' if before else 'create', skill, before, self.files(skill), **options)

    def recording(self):
        return True

    def entries(self):
        return list(self.rows)

    def blob(self, digest):
        return self.blobs.get(digest)

    def archived(self):
        root = self.home / 'skills/.archive'
        return sorted(p.name for p in root.iterdir()) if root.exists() else []

    def active(self, home):
        def name(path):
            line = path.read_bytes().decode('utf-8', 'replace').partition('name: ')[2].partition('\n')[0]
            return line or path.parent.name
        return [(name(p), p.parent) for p in sorted((home / 'skills').rglob('SKILL.md')) if '.archive' not in p.parts and
                not any(d.name in SUPPORT_DIRS and (d.parent / 'SKILL.md').exists() for d in p.parents)]

    def locked(self, skill):
        return skill in self.locks

    def pinned(self, skill):
        return skill in self.pins

    @contextlib.contextmanager
    def writing(self, skill):
        self.held.append(skill)
        yield

    def rollback(self, entry_id):
        row = next(r for r in self.rows if r['id'] == entry_id)
        if self.refuse:
            return False, 'missing blob /private/path'
        current = [{'path': i['path'], 'sha256': self.store(Path(i['path']).read_bytes())}
                   for i in {i['path']: i for i in row['before'] + row['after']}.values() if Path(i['path']).is_file()]
        self.add('pre-rollback', row['skill'], current, current, 'user', rollback_target=entry_id)
        for item in row['before']:
            Path(item['path']).parent.mkdir(parents=True, exist_ok=True)
            Path(item['path']).write_bytes(self.blobs[item['sha256']])
        for item in row['after']:
            if item['path'] not in {i['path'] for i in row['before']}:
                Path(item['path']).unlink()
        self.add('rollback', row['skill'], current, row['before'], 'user', rollback_target=entry_id)
        return True, 'ok'

    def move(self, action, skill, source, target):
        before = self.files(source)
        (self.home / 'skills' / target).parent.mkdir(parents=True, exist_ok=True)
        (self.home / 'skills' / source).rename(self.home / 'skills' / target)
        self.add(action, skill, before, self.files(target), 'user')
        return True, 'ok'

    def archive(self, skill):
        source = next(folder for name, folder in self.active(self.home) if name == skill)
        return self.move('archive', skill, str(source.relative_to(self.home / 'skills')), '.archive/' + skill)

    def restore(self, skill):
        return self.move('restore', skill, '.archive/' + skill, skill)


class LearningsTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.native = FakeHistory(self.home)
        self.created = self.native.learn('proposta', 'Passo um\nPasso dois\n')
        self.edited = self.native.learn('proposta', 'Passo um\nPasso novo\n')

    def view(self):
        return Learnings(self.home, self.native)

    def first(self):
        return self.view().snapshot()['learnings'][0]

    def text(self, skill='proposta'):
        return (self.home / 'skills' / skill / 'SKILL.md').read_text()

    def apply(self, action, entry=None, skill=None):
        target = {'skill': skill} if skill else {'learning_id': entry}
        return self.view().apply({'action': action, 'idempotency_key': key()} | target)

    def assertRefused(self, code, action, entry=None, skill=None):
        with self.assertRaises(BrokerError) as caught:
            self.apply(action, entry, skill)
        self.assertEqual(caught.exception.code, code)

    def test_undo_then_redo_and_only_the_latest_change_can_move(self):
        rows = self.view().snapshot()['learnings']
        self.assertEqual([(r['id'], r['kind'], r['action'], r['reason']) for r in rows],
                         [(self.edited, 'edited', 'undo', None), (self.created, 'created', None, 'older')])
        self.assertRefused('learning_stale', 'archive', self.created)
        _, entry = self.apply('undo', self.edited)
        self.assertEqual(self.text(), 'Passo um\nPasso dois\n')
        row = self.first()
        self.assertEqual((row['id'], row['kind'], row['action'], row['origin']), (entry, 'undone', 'redo', 'person'))
        self.assertRefused('learning_stale', 'undo', self.edited)
        self.apply('redo', entry)
        self.assertEqual(self.text(), 'Passo um\nPasso novo\n')
        self.assertEqual((self.first()['kind'], self.first()['action']), ('redone', 'undo'))
        self.apply('undo', self.first()['id'])
        self.assertEqual((self.text(), self.first()['action']), ('Passo um\nPasso dois\n', 'redo'))
        self.apply('redo', self.first()['id'])
        self.assertEqual((self.text(), self.first()['action']), ('Passo um\nPasso novo\n', 'undo'))

    def test_created_skill_is_archived_and_brought_back(self):
        entry = self.native.learn('nova', 'Olá\n')
        self.assertEqual(self.first()['action'], 'archive')
        self.apply('archive', entry)
        snapshot = self.view().snapshot()
        self.assertEqual([r['skill'] for r in snapshot['archived']], ['nova'])
        self.assertEqual((snapshot['learnings'][0]['kind'], snapshot['learnings'][0]['reason']), ('archived', 'archived'))
        self.apply('restore', skill='nova')
        self.assertEqual(self.text('nova'), 'Olá\n')
        self.assertEqual((self.first()['kind'], self.first()['action']), ('restored', 'archive'))
        self.assertRefused('learning_stale', 'restore', skill='nova')

    def test_an_archived_copy_never_replaces_the_skill_the_agent_created_again(self):
        self.apply('archive', self.native.learn('nova', 'velha\n'))
        self.native.learn('categoria/nova', 'atual\n')
        snapshot = self.view().snapshot()
        self.assertEqual((snapshot['archived'], snapshot['learnings'][0]['reason']), ([], 'ambiguous'))
        self.assertRefused('learning_stale', 'restore', skill='nova')
        self.assertRefused('learning_ambiguous', 'archive', snapshot['learnings'][0]['id'])
        edited = self.native.learn('categoria/nova', 'errada\n')
        self.apply('undo', edited)
        self.assertEqual(self.text('categoria/nova'), 'atual\n')
        (self.home / 'skills/categoria/nova/SKILL.md').unlink()
        (self.home / 'skills/.archive/nova-20261224101010').mkdir()
        (archived,) = self.view().snapshot()['archived']
        self.assertEqual((archived['reason'], archived['capabilities']['act']), ('ambiguous', False))
        self.assertRefused('learning_ambiguous', 'restore', skill='nova')

    def test_a_deleted_newer_version_wins_over_the_archived_copy(self):
        self.apply('archive', self.native.learn('nova', 'velha\n'))
        self.native.learn('nova', 'atual\n')
        before = self.native.files('nova')
        Path(before[0]['path']).unlink()
        entry = self.native.add('delete', 'nova', before, [])
        snapshot = self.view().snapshot()
        self.assertEqual((snapshot['learnings'][0]['action'], snapshot['archived'][0]['reason']), ('recover', 'newer'))
        self.assertRefused('learning_stale', 'restore', skill='nova')
        self.apply('recover', entry)
        self.assertEqual(self.text('nova'), 'atual\n')

    def test_a_name_that_differs_from_the_folder_is_not_archived_and_keeps_its_lock(self):
        self.native.learn('pasta', 'name: visivel\na\n')
        self.assertEqual(self.first()['reason'], 'ambiguous')
        self.native.learn('pasta', 'name: visivel\nb\n')
        self.native.rows[0]['skill'] = 'visivel'
        self.assertEqual(self.first()['action'], 'undo')
        self.native.locks.add('pasta')
        self.assertEqual(self.first()['reason'], 'locked')

    def test_the_newest_change_of_each_skill_survives_the_limit(self):
        quiet = self.native.learn('quieta', 'x\n')
        for number in range(30):
            self.native.learn('proposta', f'{number}\n')
        with patch('backend.agent_learnings.MAX_ROWS', 10):
            snapshot = self.view().snapshot()
        self.assertEqual((len(snapshot['learnings']), snapshot['total']), (10, 33))
        self.assertEqual((snapshot['learnings'][-1]['id'], snapshot['learnings'][-1]['action']), (quiet, 'archive'))

    def test_deleted_skill_is_recovered(self):
        before = self.native.files('proposta')
        Path(before[0]['path']).unlink()
        entry = self.native.add('delete', 'proposta', before, [])
        self.assertEqual(self.first()['action'], 'recover')
        self.apply('recover', entry)
        self.assertEqual(self.text(), 'Passo um\nPasso novo\n')
        self.assertEqual((self.first()['kind'], self.first()['action']), ('recovered', 'archive'))

    def test_archived_state_wins_over_a_deletion_recorded_by_the_review(self):
        self.native.archive('proposta')
        self.native.rows[0] |= {'action': 'delete', 'actor': 'curator', 'evidence': {'archived': True, 'session_id': 's'}}
        row = self.first()
        self.assertEqual((row['origin'], row['action'], row['reason']), ('review', None, 'archived'))

    def test_a_locked_protected_pinned_or_touched_skill_is_refused(self):
        self.native.locks.add('proposta')
        self.assertEqual(self.first()['reason'], 'locked')
        self.assertRefused('learning_locked', 'undo', self.edited)
        self.native.locks.clear()
        entry = self.native.learn('i-have-adhd', 'x')
        self.assertRefused('learning_locked', 'archive', entry)
        entry = self.native.learn('fixa', 'x')
        self.native.pins.add('fixa')
        self.assertRefused('learning_locked', 'archive', entry)
        (self.home / 'skills/proposta/SKILL.md').write_text('Editado por fora\n')
        self.assertRefused('learning_stale', 'undo', self.edited)
        self.assertEqual(self.text(), 'Editado por fora\n')

    def test_history_from_another_home_or_without_content_is_only_counted(self):
        self.native.add('patch', 'antiga', [{'path': '/Users/x/.hermes/skills/antiga/SKILL.md', 'sha256': 'a' * 64}], [])
        gone = self.native.learn('perdida', 'x')
        del self.native.blobs[hashlib.sha256(b'x').hexdigest()]
        snapshot = self.view().snapshot()
        self.assertEqual((snapshot['unavailable'], snapshot['total']), (2, 2))
        self.assertNotIn('/Users', json.dumps(snapshot))
        with self.assertRaises(BrokerError):
            self.view().detail(gone)
        self.assertRefused('not_found', 'archive', gone)

    def test_origin_separates_review_from_maintenance(self):
        self.native.learn('proposta', 'a\n', actor='curator', session_id='s1')
        self.assertEqual(self.first()['origin'], 'review')
        self.native.learn('proposta', 'b\n', actor='curator')
        self.assertEqual(self.first()['origin'], 'maintenance')

    def test_detail_shows_the_difference_without_secrets_or_paths(self):
        entry = self.native.learn('proposta', 'Passo um\nPasso novo\nsenha=abc123\n')
        self.native.learn('proposta', 'guia\n', name='references/guia.md')
        (added,) = self.view().detail(entry)['files']
        self.assertEqual(added['lines'][-1], ['added', '[Informação de acesso ocultada]'])
        detail = self.view().detail(self.edited)
        self.assertIn(['removed', 'Passo dois'], detail['files'][0]['lines'])
        self.assertIn(['added', 'Passo novo'], detail['files'][0]['lines'])
        names = {f['name']: f['state'] for f in self.view().detail(self.native.rows[0]['id'])['files']}
        self.assertEqual(names, {'SKILL.md': 'changed', 'references/guia.md': 'added'})
        self.assertNotIn(str(self.home), json.dumps(detail))

    def test_other_forms_of_credentials_are_hidden(self):
        hidden = ['-----BEGIN PRIVATE KEY-----\nMIIqwz\nxyz\n-----END PRIVATE KEY-----', '{"token": "kwv123"}', 'AKIA' + 'A' * 16,
                  'aws_secret_access_key = zkq', 'https://ana:segredo@exemplo.com']
        entry = self.native.learn('proposta', 'Passo um\n' + '\n'.join(hidden) + '\nVeja https://exemplo.com:8080/a\n')
        text = json.dumps(self.view().detail(entry), ensure_ascii=False)
        # None of these can appear by chance: the answer also carries a random id, made of 0-9 and a-f.
        for value in ('MIIqwz', 'xyz', 'kwv', 'zkq', 'AKIA', 'segredo'):
            self.assertNotIn(value, text)
        self.assertIn('https://exemplo.com:8080/a', text)

    def test_mentioning_a_key_header_keeps_the_document_and_the_filter_stays_fast(self):
        text = clean_document('-----BEGIN PRIVATE KEY-----\n' + 'A' * 64 + '\n\n## Passos\nLer o contrato\n')
        self.assertNotIn('AAAA', text)
        self.assertIn('## Passos\nLer o contrato', text)
        started = time.monotonic()
        clean_document('secret' * 16_000 + '\n' + '-----BEGIN PRIVATE KEY-----' * 3_000)
        self.assertLess(time.monotonic() - started, 3)

    def test_long_or_binary_content_is_cut_or_not_shown(self):
        entry = self.native.learn('proposta', '\n'.join('linha %d' % n for n in range(5000)))
        (file,) = self.view().detail(entry)['files']
        self.assertTrue(file['truncated'])
        self.assertLessEqual(len(file['lines']), 400)
        entry = self.native.learn('proposta', 'x' * 200_000)
        self.assertTrue(self.view().detail(entry)['files'][0]['truncated'])
        entry = self.native.learn('proposta', 'a\x00b')
        self.assertFalse(self.view().detail(entry)['files'][0]['readable'])

    def test_native_refusal_changes_nothing_and_hides_the_native_text(self):
        self.native.refuse = True
        self.assertRefused('learning_rejected', 'undo', self.edited)
        self.assertEqual(self.text(), 'Passo um\nPasso novo\n')

    def test_command_shape(self):
        good = {'action': 'undo', 'learning_id': 'a' * 12, 'idempotency_key': key()}
        self.assertEqual(validate_learning_action(good), good)
        for bad in (good | {'extra': 1}, good | {'action': 'purge'}, good | {'learning_id': '../x'}, [],
                    good | {'action': 'restore'}, {'action': 'restore', 'skill': '../x', 'idempotency_key': key()},
                    good | {'idempotency_key': 'x'}):
            with self.subTest(bad=bad), self.assertRaises((ValueError, TypeError, AttributeError)):
                validate_learning_action(bad)


class LearningBrokerTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name).resolve()
        self.broker = ControlBroker([{'organization_id': ORG_A, 'agent_id': AGENT_A, 'hermes_home': str(self.home)}],
                                    str(self.home / 'audit.sqlite'))
        self.native = self.broker.skill_history = FakeHistory(self.home)
        self.native.learn('proposta', 'antes\n')
        self.edited = self.native.learn('proposta', 'depois\n')

    def request(self, operation, **kwargs):
        return self.broker.request(operation, ORG_A, AGENT_A, **kwargs)

    def test_undo_is_recorded_repeatable_and_attributed(self):
        change = {'action': 'undo', 'learning_id': self.edited, 'idempotency_key': key()}
        result = self.request('learning_action', actor_id=USER_A, change=change)
        self.assertEqual((result['organization_id'], result['agent_id'], result['profile_id']), (ORG_A, AGENT_A, 'default'))
        self.assertEqual(result['command'], {'id': change['idempotency_key'], 'status': 'applied', 'replayed': False})
        self.assertEqual((result['learnings'][0]['kind'], result['learnings'][0]['actor']), ('undone', USER_A))
        self.assertEqual(self.native.held, ['proposta'])
        rows = len(self.native.rows)
        self.assertTrue(self.request('learning_action', actor_id=USER_A, change=change)['command']['replayed'])
        self.assertEqual(len(self.native.rows), rows)
        with self.assertRaises(BrokerError) as caught:
            self.request('learning_action', actor_id=USER_A, change=change | {'idempotency_key': key()})
        self.assertEqual(caught.exception.code, 'learning_stale')

    def test_unknown_fields_and_old_hermes_are_refused(self):
        for operation, kwargs in (('learning_detail', {'learning_id': '../x'}), ('learnings', {'extra': 1}),
                                  ('learning_action', {'actor_id': USER_A, 'change': {}})):
            with self.subTest(operation=operation), self.assertRaises(BrokerError) as caught:
                self.request(operation, **kwargs)
            self.assertEqual(caught.exception.status, 400)
        self.broker.skill_history = None
        with patch.dict('sys.modules', {'tools': None}), self.assertRaises(BrokerError) as caught:
            self.request('learnings')
        self.assertEqual((caught.exception.code, caught.exception.status), ('learning_unsupported', 501))


class LearningHTTPTests(ControlsHTTPTests):
    def setUp(self):
        super().setUp()
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        home = Path(temp.name).resolve()
        self.broker = ControlBroker([{'organization_id': ORG_A, 'agent_id': AGENT_A, 'hermes_home': str(home)}],
                                    str(home / 'audit.sqlite'))
        self.native = self.broker.skill_history = FakeHistory(home)
        self.native.learn('proposta', 'antes\n')
        self.edited = self.native.learn('proposta', 'depois\n')
        self.panel = TestClient(create_app(settings=self.settings, gateway=self.gateway, bindings=self.bindings,
                                           operations=self.broker), base_url='http://127.0.0.1:4187')
        self.addCleanup(self.panel.close)

    def url(self, suffix=''):
        return f'/api/agents/{AGENT_A}/learnings{suffix}?organization_id={ORG_A}&profile_id=default'

    def test_operator_undoes_and_viewer_only_sees(self):
        self.operator = False
        listed = self.panel.get(self.url(), headers=self.headers()).json()
        self.assertFalse(listed['capabilities']['act'])
        self.assertFalse(any(r['capabilities']['act'] for r in listed['learnings']))
        self.assertEqual(self.panel.get(self.url('/' + self.edited), headers=self.headers()).status_code, 200)
        body = {'action': 'undo', 'learning_id': self.edited, 'idempotency_key': key()}
        refused = self.panel.post(self.url('/actions'), headers=self.mutation_headers(), json=body)
        self.assertEqual(refused.status_code, 403)
        self.assertEqual(self.native.held, [])
        self.operator = True
        response = self.panel.post(self.url('/actions'), headers=self.mutation_headers(), json=body)
        self.assertEqual(response.status_code, 200, response.text)
        row = response.json()['learnings'][0]
        self.assertEqual((row['kind'], row['by']), ('undone', 'you'))
        self.assertNotIn(USER_A, response.text)

    def test_bad_requests_never_reach_the_agent(self):
        self.assertEqual(self.panel.get(self.url('/nope'), headers=self.headers()).status_code, 400)
        for body in ({}, {'action': 'undo'}, {'action': 'purge', 'learning_id': self.edited, 'idempotency_key': key()}):
            self.assertEqual(self.panel.post(self.url('/actions'), headers=self.mutation_headers(), json=body).status_code, 400)
        self.assertEqual(self.native.held, [])


if __name__ == '__main__':
    unittest.main()
