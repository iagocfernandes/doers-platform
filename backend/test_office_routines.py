"""Routines in a channel: who manages, what is published, what stays private and what survives a failure."""
import base64
import contextlib
import json
import os
import sqlite3
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from backend import test_office_actions as actions_fixture
from backend.broker import ControlBroker, broker_listener
from backend.agent_admin import validate_routine_create
from backend.office_actions import OfficeActions
from backend.operations import BrokerError, OperationClient, validate_change
from backend.routine_runs import MAX_ANSWER, answer_of
from backend.test_platform import AGENT_A, AGENT_B, ORG_A, ORG_B, USER_A, USER_B

WEEKLY = {'expression': '0 9 * * 1', 'timezone': 'America/Sao_Paulo'}


def document(answer, prompt='Resuma', status=''):
    if status:
        return f'# Cron Job: X\n\n**Job ID:** j\n{status}\n'
    return (f'# Cron Job: X\n\n**Job ID:** j\n\n**Prompt Characters:** {len(prompt)}\n## Prompt\n\n{prompt}\n\n'
            f'**Response Characters:** {len(answer)}\n## Response\n\n{answer}\n')


class Scheduler:
    """Stands for Hermes' job store and scheduler, with the same files the real one leaves."""
    def __init__(self, home):
        self.home = home
        (home / 'cron').mkdir(parents=True)
        self.save([])
        with contextlib.closing(sqlite3.connect(home / 'cron/executions.db')) as db:
            db.execute('CREATE TABLE executions(id TEXT PRIMARY KEY,job_id TEXT,status TEXT,claimed_at TEXT,started_at TEXT,finished_at TEXT)')

    def stored(self):
        return json.loads((self.home / 'cron/jobs.json').read_text())['jobs']

    def save(self, jobs):
        (self.home / 'cron/jobs.json').write_text(json.dumps({'jobs': jobs}))

    @contextlib.contextmanager
    def locked(self, _home):
        yield

    def create(self, spec):
        job = {'id': uuid4().hex[:12], 'name': spec['name'].strip(), 'prompt': spec['prompt'].strip(), 'enabled': True, 'state': 'scheduled', 'deliver': 'local',
               'schedule': {'kind': 'cron', 'expr': spec['schedule']['expression']}, 'timezone': spec['schedule']['timezone'], 'next_run_at': '2027-01-04T09:00:00-03:00'}
        self.save(self.stored() + [job])
        return job['id']

    def change(self, job_id, **values):
        self.save([job | values if job['id'] == job_id else job for job in self.stored()])

    def mutate(self, job_id, change):
        values = {key: change[key].strip() for key in ('name', 'prompt') if key in change}
        if 'schedule' in change:
            values |= {'schedule': {'kind': 'cron', 'expr': change['schedule']['expression']}, 'timezone': change['schedule']['timezone']}
        if 'enabled' in change:
            values |= {'enabled': change['enabled'], 'state': 'scheduled' if change['enabled'] else 'paused'}
        self.change(job_id, **values)

    def run(self, job_id):
        self.change(job_id, manual_run_at=datetime.now(timezone.utc).isoformat())

    def remove(self, job_id):
        self.save([job for job in self.stored() if job['id'] != job_id])

    def finish(self, job_id, text=None, status='completed', at=None, run=None):
        at = at or time.time()
        stamp = datetime.fromtimestamp(at, timezone.utc).isoformat()
        if text is not None:
            folder = self.home / 'cron/output' / job_id
            folder.mkdir(parents=True, exist_ok=True)
            path = folder / f'{uuid4()}.md'
            path.write_text(text)
            os.utime(path, (at, at))
        with contextlib.closing(sqlite3.connect(self.home / 'cron/executions.db')) as db, db:
            db.execute('INSERT INTO executions VALUES(?,?,?,?,?,?)', (run or uuid4().hex, job_id, status, stamp, stamp, stamp))
        self.change(job_id, manual_run_at=None)


class RoutineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name).resolve()
        self.hermes = Scheduler(root / 'hermes')
        self.control = ControlBroker([{'organization_id': ORG_A, 'agent_id': AGENT_A, 'hermes_home': str(self.hermes.home)}], str(root / 'audit.sqlite'), native=self.hermes)
        self.addCleanup(self.control.audit.close)
        self.config = {'bindings': [{'organization_id': ORG_A, 'agent_id': AGENT_A, 'profiles': ['default']},
                                    {'organization_id': ORG_B, 'agent_id': AGENT_B, 'profiles': ['default']}]}
        self.path = str(root / 'office.sqlite')
        self.start()
        self.addCleanup(lambda: self.office.db.close())
        quiet = patch('backend.routine_runs.silent', lambda text: text.strip() == '[SILENT]')
        quiet.start()
        self.addCleanup(quiet.stop)
        self.channel = self.ask('create', body={'name': 'marketing', 'idempotency_key': str(uuid4())})['channel_id']

    def start(self):
        self.office = OfficeActions(self.config, self.path, native=actions_fixture.FakeNative())
        self.office.profile_controls = self.control
        self.office._refresh_profiles = lambda _context: None

    def ask(self, action, user=USER_A, role='operator', org=ORG_A, agent=AGENT_A, **kwargs):
        return self.office.request('office_channel_' + action, org, agent, actor_id=user, role=role, **kwargs)

    def sync(self):
        return self.office.channels.routines.sync()

    def create(self, name='Relatório', prompt='Resuma a semana', **kwargs):
        body = {'profile_id': 'default', 'name': name, 'prompt': prompt, 'schedule': WEEKLY, 'idempotency_key': str(uuid4())}
        return self.ask('routine_create', channel_id=self.channel, body=body, **kwargs)['routine_id']

    def act(self, action, routine, user=USER_A, role='operator', channel=None, **body):
        return self.ask('routine_' + action, user, role, channel_id=channel or self.channel, routine_id=routine, body={'idempotency_key': str(uuid4())} | body)

    def view(self, user=USER_A, role='operator', **kwargs):
        return self.ask('get', user, role, channel_id=self.channel, **kwargs)

    def item(self, role='operator'):
        return self.view(role=role)['routines'][0]

    def job(self):
        return self.hermes.stored()[-1]['id']

    def refused(self, code, call, *args, **kwargs):
        with self.assertRaises(BrokerError) as error:
            call(*args, **kwargs)
        self.assertEqual(error.exception.code, code)

    def test_a_report_is_published_once_and_the_team_talks_under_it(self):
        self.hermes.create({'name': 'Outra', 'prompt': 'Não é deste canal', 'schedule': WEEKLY})
        other = self.job()
        routine, job = self.create(), self.job()
        self.assertEqual(self.hermes.stored()[-1]['deliver'], 'local')
        self.hermes.finish(job, document('**Subiu** 12%'))
        self.hermes.finish(other, document('segredo de outra rotina'))
        self.sync()
        self.sync()
        view = self.view(USER_B, 'viewer')
        self.assertEqual([(p['profile_id'], p['routine_id'], p['text']) for p in view['posts']], [('default', routine, '**Subiu** 12%')])
        self.assertTrue(view['channels'][0]['unread'])
        post = view['posts'][0]['id']
        self.ask('post', USER_B, channel_id=self.channel, author_name='Beto', profile_names={'default': 'Steve'},
                 body={'text': 'E em reais?', 'mentions': ['default'], 'thread_id': post, 'idempotency_key': str(uuid4())})
        self.office.tick()
        self.assertIn('> [Você, em uma publicação de rotina] **Subiu** 12%', self.office.native.calls[-1][4]['input'])
        self.assertEqual([(p['post_id'], p['replies']) for p in self.item()['publications']], [(post, 1)])

    def folder(self):
        """Where the routine was told to leave files, read from what Hermes stores."""
        return Path(self.hermes.stored()[-1]['prompt'].split('salve em ')[1].split(' e termine')[0])

    def test_the_files_of_a_routine_open_in_the_channel(self):
        routine = self.create()
        self.assertEqual(self.item()['prompt'], 'Resuma a semana', 'the person reads only what the person wrote')
        folder, now = self.folder(), time.time()
        for name, text in (('semana.md', '# Semana'), ('rascunho.md', 'não'), ('site.zip', 'x')):
            (folder / name).write_text(text)
        self.hermes.finish(self.job(), document(f'Segue\nMEDIA:{folder}/semana.md\nMEDIA:{folder}/site.zip\nMEDIA:/etc/passwd.txt'), at=now + 5)
        self.sync()
        self.sync()
        post, = self.view(USER_B, 'viewer')['posts']
        self.assertEqual((post['text'], [f['name'] for f in post['attachments']]), ('Segue', ['semana.md']))
        self.assertEqual(post['refused'], [{'name': 'site.zip', 'reason': 'type'}, {'name': 'passwd.txt', 'reason': 'outside'}])
        # The same name in the next run is another file, and an edit keeps the folder.
        self.act('update', routine, revision=self.item()['revision'], prompt='Outro texto')
        self.assertEqual((self.folder(), self.item()['prompt']), (folder, 'Outro texto'))
        (folder / 'semana.md').write_text('# Outra')
        self.hermes.finish(self.job(), document('a' * MAX_ANSWER + f'\nMEDIA:{folder}/semana.md'), at=now + 10)
        self.sync()
        view = self.view()
        opened = [self.ask('file', USER_B, 'viewer', channel_id=self.channel, attachment_id=p['attachments'][0]['id'])['data_base64'] for p in view['posts']]
        self.assertEqual([base64.b64decode(data) for data in opened], [b'# Semana', b'# Outra'])
        self.assertNotIn(str(folder), json.dumps(view))

    def test_a_long_report_keeps_the_files_it_names_however_they_are_written(self):
        self.create()
        folder = self.folder()
        for name in ('a.md', 'b.md', 'c.md'):
            (folder / name).write_text(name)
        lines = f'- MEDIA:{folder}/a.md\n**MEDIA:{folder}/b.md**\nArquivo: MEDIA:{folder}/c.md'
        # The first one is caught in the middle of the cut.
        self.hermes.finish(self.job(), document('a' * (MAX_ANSWER - 90) + '\n' + lines + '\n' + 'b' * 200))
        self.sync()
        post, = self.view()['posts']
        self.assertEqual(([f['name'] for f in post['attachments']], post['refused']), (['a.md', 'b.md', 'c.md'], []))
        self.assertNotIn('MEDIA', post['text'])

    def test_a_long_report_that_only_talks_about_deliveries_is_cut_as_usual(self):
        self.create()
        self.hermes.finish(self.job(), document('a' * (MAX_ANSWER - 70) + ' a linha `MEDIA:` diz o que entregar. ' + 'b' * 200))
        self.sync()
        post, = self.view()['posts']
        self.assertTrue(post['text'].endswith('foi cortado aqui.]'))
        self.assertEqual((post['attachments'], post['refused']), ([], []))

    def test_removing_a_report_leaves_what_the_routine_wrote_after_it(self):
        self.create()
        folder, now = self.folder(), time.time()
        for turn, text in enumerate(('# Um', '# Dois')):
            (folder / 'semana.md').write_text(text)
            self.hermes.finish(self.job(), document(f'Segue\nMEDIA:{folder}/semana.md'), at=now + turn + 1)
            self.sync()
        first, second = self.view()['posts']
        for post, kept in ((first, True), (second, False)):
            self.ask('remove', USER_A, 'owner', channel_id=self.channel, post_id=post['id'])
            self.assertEqual((folder / 'semana.md').exists(), kept)

    def test_only_the_channel_adds_to_the_limit_of_a_prompt(self):
        body = {'name': 'R', 'prompt': 'a' * 8001, 'schedule': WEEKLY, 'skills': [], 'idempotency_key': str(uuid4())}
        with self.assertRaises(ValueError):
            validate_routine_create(body)
        with self.assertRaises(ValueError):
            validate_change({'prompt': body['prompt'], 'revision': 'a' * 64, 'idempotency_key': body['idempotency_key']})

    def test_a_folder_that_was_changed_never_holds_the_report(self):
        self.create()
        folder = self.folder()
        folder.rmdir()
        folder.symlink_to('/etc')
        self.hermes.finish(self.job(), document(f'Segue\nMEDIA:{folder}/semana.md'))
        self.sync()
        post, = self.view()['posts']
        self.assertEqual((post['text'], post['attachments'], post['refused']), ('Segue', [], [{'name': 'semana.md', 'reason': 'unreadable'}]))

    def test_an_answer_with_only_a_file_is_published(self):
        self.create()
        (self.folder() / 'semana.md').write_text('# Semana')
        self.hermes.finish(self.job(), document(f'MEDIA:{self.folder()}/semana.md'))
        self.sync()
        post, = self.view()['posts']
        self.assertEqual((post['text'], [f['name'] for f in post['attachments']]), ('', ['semana.md']))

    def test_a_test_names_the_files_and_keeps_none(self):
        self.ask('routine_test', body={'profile_id': 'default', 'prompt': 'Resuma', 'idempotency_key': str(uuid4())})
        (self.folder() / 'semana.md').write_text('# Semana')
        self.hermes.finish(self.job(), document(f'Segue\nMEDIA:{self.folder()}/semana.md'))
        self.sync()
        test = self.office.db.execute('SELECT id FROM office_channel_routine_tests').fetchone()['id']
        self.assertEqual(self.ask('routine_test_get', test_id=test)['test']['text'], 'Segue\n\nArquivos que iriam para o canal: semana.md.')
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_media').fetchone()[0], 0)

    def test_what_finished_while_the_panel_was_out_is_still_published(self):
        self.create()
        job, now = self.job(), time.time()
        self.office.db.close()
        for index in range(3):
            self.hermes.finish(job, document(f'dia {index}'), at=now + 10 * (index + 1))
        self.start()
        with patch.object(self.control, 'request', side_effect=BrokerError('broker_unavailable')):
            self.assertFalse(self.sync())
        self.sync()
        self.assertEqual([p['text'] for p in self.view()['posts']], ['dia 0', 'dia 1', 'dia 2'])

    def test_nothing_new_and_failures_never_reach_the_channel(self):
        self.create()
        job, now = self.job(), time.time()
        for index, (text, status) in enumerate(((document('[SILENT]'), 'completed'), (document('', status='**Status:** silent (empty output)'), 'completed'))):
            self.hermes.finish(job, text, status, at=now + 10 * index + 5)
        self.sync()
        self.assertEqual((self.view()['posts'], self.item()['failed_at']), ([], None))
        self.assertIsNotNone(self.item()['quiet_at'])
        self.hermes.finish(job, '# Cron Job: X (FAILED)\n\n## Error\n\nchave privada', 'failed', at=now + 40)
        self.sync()
        self.assertEqual(self.view()['posts'], [])
        self.assertIsNotNone(self.item()['failed_at'])
        self.assertIsNone(self.item('viewer')['failed_at'], 'only who manages is told')
        self.assertNotIn('chave privada', json.dumps(self.view()))
        self.hermes.finish(job, document('Voltou'), at=now + 60)
        self.sync()
        self.assertEqual((self.item()['failed_at'], self.view()['posts'][0]['text']), (None, 'Voltou'))

    def test_a_result_that_cannot_be_read_is_a_failure_and_never_a_piece_of_the_file(self):
        self.create()
        self.hermes.finish(self.job(), document('Relatório inteiro')[:-6])
        self.sync()
        self.assertEqual(self.view()['posts'], [])
        self.assertIsNotNone(self.item()['failed_at'])

    def test_running_now_shows_as_busy_until_it_is_published(self):
        routine = self.create()
        self.assertTrue(self.act('run', routine)['routines'][0]['busy'])
        self.assertTrue(self.sync())
        self.assertTrue(self.item()['busy'])
        self.hermes.finish(self.job(), document('Pronto'), at=time.time() + 1)
        self.assertFalse(self.sync())
        self.assertEqual((self.item()['busy'], [p['text'] for p in self.view()['posts']]), (False, ['Pronto']))
        self.act('update', routine, enabled=False, revision=self.item()['revision'])
        self.refused('routine_off', self.act, 'run', routine)

    def test_only_owner_and_operator_manage_and_the_rest_read(self):
        routine = self.create()
        for action, body in (('run', {}), ('remove', {}), ('update', {'enabled': False, 'revision': self.item()['revision']})):
            self.refused('operator_required', self.act, action, routine, USER_B, 'viewer', **body)
        self.refused('operator_required', self.create, role='viewer')
        self.refused('operator_required', self.ask, 'routine_test', role='viewer', body={'profile_id': 'default', 'prompt': 'x', 'idempotency_key': str(uuid4())})
        view = self.view(USER_B, 'viewer')
        self.assertEqual((view['routines'][0]['name'], view['can_manage_routines']), ('Relatório', False))
        self.refused('not_found', self.ask, 'routine_run', org=ORG_B, agent=AGENT_B, channel_id=self.channel, routine_id=routine, body={'idempotency_key': str(uuid4())})

    def test_editing_text_time_and_channel_and_refusing_an_old_page(self):
        routine = self.create()
        old = self.item()['revision']
        self.act('update', routine, revision=old, prompt='Compare com o mês passado', name='Comparativo', schedule=WEEKLY | {'expression': '30 8 * * 1-5'})
        item = self.item()
        self.assertEqual((item['name'], item['prompt'], item['schedule']['expression']), ('Comparativo', 'Compare com o mês passado', '30 8 * * 1-5'))
        self.refused('stale_revision', self.act, 'update', routine, revision=old, name='Outro')
        self.refused('routine_sensitive', self.act, 'update', routine, revision=item['revision'], prompt='use a senha: abc12345')
        self.refused('invalid_change', self.act, 'update', routine, revision=item['revision'], enabled=False, name='x')
        self.assertNotIn(b'Compare com o m', Path(self.temp.name, 'audit.sqlite').read_bytes(), 'the audit never stores what a routine says')
        other = self.ask('create', body={'name': 'vendas', 'idempotency_key': str(uuid4())})['channel_id']
        moved = self.act('update', routine, revision=item['revision'], channel_id=other)
        self.assertEqual((moved['channel']['id'], self.view()['routines']), (other, []))
        self.hermes.finish(self.job(), document('No canal novo'), at=time.time() + 1)
        self.sync()
        self.assertEqual((self.view()['posts'], self.ask('get', channel_id=other)['posts'][0]['text']), ([], 'No canal novo'))

    def test_trying_again_creates_and_runs_only_once(self):
        body = {'profile_id': 'default', 'name': 'R', 'prompt': 'P', 'schedule': WEEKLY, 'idempotency_key': str(uuid4())}
        with patch.object(self.office.channels.routines, '_state', side_effect=BrokerError('broker_unavailable')):
            self.ask('routine_create', channel_id=self.channel, body=body)
        # The agent created it, so it is in the channel at once; the next reading brings the rest.
        self.assertEqual((self.item()['name'], self.item()['next_run_at']), ('R', None))
        self.sync()
        self.assertTrue(self.item()['revision'] and self.item()['next_run_at'])
        first = self.ask('routine_create', channel_id=self.channel, body=body)['routine_id']
        self.assertEqual(self.ask('routine_create', channel_id=self.channel, body=body)['routine_id'], first)
        self.assertEqual((len(self.hermes.stored()), len(self.view()['routines'])), (1, 1))

    def test_deleting_keeps_what_was_published(self):
        routine = self.create()
        self.hermes.finish(self.job(), document('Fica'))
        self.sync()
        self.assertEqual(self.act('remove', routine)['routines'], [])
        self.assertEqual((self.hermes.stored(), self.view()['posts'][0]['text']), ([], 'Fica'))
        routine = self.create()
        with patch.object(self.control, 'request', side_effect=BrokerError('not_found', 404)):  # The agent itself is gone.
            self.assertEqual(self.act('remove', routine)['routines'], [])
        self.create()
        self.hermes.remove(self.job())  # Deleted in the agent's own page.
        self.sync()
        self.assertEqual(self.view()['routines'], [])

    def test_an_archived_channel_receives_nothing_and_its_routines_stop(self):
        self.create()
        job = self.job()
        self.ask('update', channel_id=self.channel, body={'archived': True})
        self.hermes.finish(job, document('Ninguém lê'), at=time.time() + 1)
        self.sync()
        self.assertFalse(self.hermes.stored()[0]['enabled'])
        self.ask('update', channel_id=self.channel, body={'archived': False})
        self.sync()
        self.assertEqual((self.view()['posts'], self.item()['enabled']), ([], False))

    def test_one_archived_channel_that_cannot_stop_its_routine_does_not_hold_the_others(self):
        self.create()
        self.ask('update', channel_id=self.channel, body={'archived': True})
        self.channel = self.ask('create', body={'name': 'vendas', 'idempotency_key': str(uuid4())})['channel_id']
        self.create()
        self.hermes.finish(self.job(), document('Chegou'), at=time.time() + 1)
        with patch.object(self.hermes, 'mutate', side_effect=BrokerError('broker_unavailable')):
            self.sync()
        self.assertEqual([p['text'] for p in self.view()['posts']], ['Chegou'])

    def test_a_test_of_an_agent_that_is_gone_ends_and_another_may_start(self):
        body = {'profile_id': 'default', 'prompt': 'Resuma', 'idempotency_key': str(uuid4())}
        for code, status, age in (('not_found', 404, 0), ('broker_unavailable', 503, 3600)):
            test = self.ask('routine_test', body=body | {'idempotency_key': str(uuid4())})['test']['id']
            self.office.db.execute('UPDATE office_channel_routine_tests SET created=created-?', (age,))
            with patch.object(self.control, 'request', side_effect=BrokerError(code, status)):
                self.sync()
            self.assertEqual(self.ask('routine_test_get', test_id=test)['test']['status'], 'failed')
            self.assertEqual(len(self.hermes.stored()), 1)
            self.sync()  # The agent came back: the routine of the test does not stay behind.
            self.assertEqual(self.hermes.stored(), [])

    def test_a_long_request_with_accents_fits_and_a_slow_agent_does_not_hold_the_channel(self):
        path = self.temp.name + '/office.sock'
        started, answered = threading.Event(), threading.Event()
        slow = self.hermes.create

        def create(spec):
            started.set()
            answered.wait(10)
            return slow(spec)
        body = {'profile_id': 'default', 'name': 'Relatório', 'prompt': '—' * 8000, 'schedule': WEEKLY, 'idempotency_key': str(uuid4())}
        with patch.object(self.hermes, 'create', create), broker_listener(self.office, path, os.getuid()) as server:
            threading.Thread(target=server.serve_forever, kwargs={'poll_interval': .02}, daemon=True).start()
            client, result = OperationClient(path), []
            who = {'actor_id': USER_A, 'role': 'operator', 'channel_id': self.channel}
            work = threading.Thread(target=lambda: result.append(client.request('office_channel_routine_create', ORG_A, AGENT_A, body=body, **who)))
            work.start()
            try:
                self.assertTrue(started.wait(5))
                self.assertEqual(client.request('office_channel_get', ORG_A, AGENT_A, **who)['routines'], [])
                self.assertFalse(result)
            finally:
                answered.set()
                work.join(10)
                server.shutdown()
        self.assertEqual(result[0]['routines'][0]['prompt'], '—' * 8000)

    def test_a_test_is_read_only_by_who_asked_and_leaves_no_routine(self):
        body = {'profile_id': 'default', 'prompt': 'Resuma', 'idempotency_key': str(uuid4())}
        test = self.ask('routine_test', body=body)['test']
        self.assertEqual((test['status'], len(self.hermes.stored())), ('running', 1))
        self.assertEqual(self.ask('routine_test', body=body)['test']['id'], test['id'])
        self.refused('routine_test_busy', self.ask, 'routine_test', body=body | {'idempotency_key': str(uuid4())})
        self.assertTrue(self.sync())
        self.hermes.finish(self.job(), document('Só para mim'))
        self.assertFalse(self.sync())
        self.assertEqual(self.ask('routine_test_get', test_id=test['id'])['test']['text'], 'Só para mim')
        self.refused('not_found', self.ask, 'routine_test_get', USER_B, 'owner', test_id=test['id'])
        self.assertEqual((self.hermes.stored(), self.view()['posts'], self.view()['routines']), ([], [], []))

    def test_a_test_interrupted_halfway_goes_on_and_an_endless_one_is_removed(self):
        key = str(uuid4())
        with patch.object(self.hermes, 'run', side_effect=BrokerError('broker_unavailable')):
            test = self.ask('routine_test', body={'profile_id': 'default', 'prompt': 'Resuma', 'idempotency_key': key})['test']
        self.office.db.execute('UPDATE office_channel_routine_tests SET created=created-60')
        self.sync()
        self.assertEqual(self.ask('routine_test_get', test_id=test['id'])['test']['status'], 'running')
        self.office.db.execute('UPDATE office_channel_routine_tests SET created=created-3600')
        self.sync()
        self.assertEqual((self.ask('routine_test_get', test_id=test['id'])['test']['status'], self.hermes.stored()), ('failed', []))

    def test_without_the_control_service_the_channel_works_and_offers_no_routine(self):
        self.office.profile_controls = None
        self.assertFalse(self.view()['can_manage_routines'])
        self.refused('broker_unavailable', self.create)
        self.assertFalse(self.sync())

    def test_a_reading_that_began_before_a_change_does_not_undo_it(self):
        routine = self.create()
        rows = self.office.db.execute('SELECT * FROM office_channel_routines').fetchall()
        answer = self.control.request('routine_runs', ORG_A, AGENT_A, profile_id='default', jobs={self.job(): 0})
        self.act('update', routine, enabled=False, revision=self.item()['revision'])
        with patch.object(self.control, 'request', return_value=answer):
            self.office.channels.routines._collect((ORG_A, AGENT_A, 'default'), rows)
        self.assertFalse(self.item()['enabled'])


class AnswerTests(unittest.TestCase):
    def test_headings_quoted_in_the_prompt_or_in_the_answer_change_nothing(self):
        tricky = 'a\n\n**Response Characters:** 2\n## Response\n\nxx\n'
        self.assertEqual(answer_of(document('real ' + tricky + 'fim', prompt=tricky + '## Prompt\n\n')), 'real ' + tricky + 'fim')
        self.assertIsNone(answer_of('# Cron Job: X (FAILED)\n\n## Prompt\n\nx\n\n## Error\n\nsegredo'))
        self.assertIsNone(answer_of('qualquer texto'))

    def test_a_very_long_answer_says_that_it_was_cut(self):
        case = RoutineTests('test_deleting_keeps_what_was_published')
        case.setUp()
        try:
            case.create()
            case.hermes.finish(case.job(), document('a' * 20000))
            case.sync()
            text = case.view()['posts'][0]['text']
            self.assertTrue(len(text) == MAX_ANSWER and text.endswith('foi cortado aqui.]'))
        finally:
            case.doCleanups()


if __name__ == '__main__':
    unittest.main()
