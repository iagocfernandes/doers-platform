import json
import threading
import time
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend import app as panel
from backend import test_office_actions as actions_fixture
from backend import test_platform as fixtures
from backend.office_actions import OfficeActions
from backend.office_live import detail_of
from backend.operations import BrokerError
from backend.test_platform import AGENT_A, ORG_A, USER_A, USER_B


class LiveTests(unittest.TestCase):
    setUp = actions_fixture.OfficeActionTests.setUp
    tearDown = actions_fixture.OfficeActionTests.tearDown
    request = actions_fixture.OfficeActionTests.request
    create = actions_fixture.OfficeActionTests.create

    def start(self, **extra):
        _, created = self.create(**extra)
        self.office.tick()
        self.cid = created['conversation_id']
        self.run = self.office.db.execute('SELECT * FROM office_runs WHERE conversation=?', (self.cid,)).fetchone()
        self.events = self.native.events.setdefault(self.run['native_run'], [])

    def live(self, actor=USER_A):
        return self.office.request('office_live', ORG_A, AGENT_A, actor_id=actor, conversation_id=self.cid, run_id=self.run['id'])

    def say(self, *events):
        for event in events:
            self.events.append({'seq': len(self.events), **event})
        self.live()
        self.office.live.read_watched()
        return self.live()

    def test_text_grows_word_by_word_and_steps_say_what_was_done(self):
        self.start()
        shown = self.say({'event': 'message.delta', 'delta': 'Vou conferir o arqu'})
        self.assertEqual((shown['text'], shown['steps'], shown['ended']), ('Vou conferir o', [], False))
        shown = self.say({'event': 'message.delta', 'delta': 'ivo.'},
                         {'event': 'tool.started', 'tool': 'read_file', 'preview': '/srv/cliente/projeto/site/contato.html', 'tool_call_id': 'a'},
                         {'event': 'tool.started', 'tool': 'terminal', 'preview': 'npm test -- contato', 'tool_call_id': 'b'},
                         {'event': 'tool.completed', 'tool': 'terminal', 'duration': 12.34, 'error': True, 'preview': 'saída', 'tool_call_id': 'b'})
        self.assertEqual(shown['text'], '')
        self.assertEqual(shown['steps'], [
            {'seq': 1, 'act': 'note', 'text': 'Vou conferir o arquivo.'},
            {'seq': 2, 'act': 'read', 'state': 'running', 'detail': 'site/contato.html'},
            {'seq': 3, 'act': 'run', 'state': 'failed', 'detail': 'npm test -- contato', 'seconds': 12.3}])
        shown = self.say({'event': 'reasoning.available', 'text': 'Falta o campo.'}, {'event': 'message.delta', 'delta': 'Pronto, corrigi '})
        self.assertEqual(shown['text'], 'Pronto, corrigi')
        self.assertEqual(shown['steps'][-1], {'seq': 5, 'act': 'thought', 'text': 'Falta o campo.'})

    def test_a_restart_in_the_middle_recovers_the_text_and_repeats_nothing(self):
        self.start()
        before = self.say({'event': 'message.delta', 'delta': 'Um momento. '},
                          {'event': 'tool.started', 'tool': 'web_search', 'preview': 'frete', 'tool_call_id': 'a'},
                          {'event': 'message.delta', 'delta': 'Achei três '})
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=self.native)
        self.assertEqual(self.live()['text'], '')
        self.office.live.read_watched()
        after = self.live()
        self.assertEqual((after['text'], after['steps']), (before['text'], before['steps']))
        self.assertEqual(self.native.activity_cursors[-1], -1)
        self.office.live.read_watched()
        self.assertEqual(self.native.activity_cursors[-1], 2)

    def test_credentials_server_paths_and_panel_blocks_never_show(self):
        self.start()
        shown = self.say({'event': 'message.delta', 'delta': 'Use password=abcdef12 '})
        self.assertNotIn('abcdef12', json.dumps(shown))
        shown = self.say({'event': 'tool.started', 'tool': 'terminal', 'preview': 'curl -H "Authorization: Bearer abcdef123456"', 'tool_call_id': 'a'},
                         {'event': 'tool.started', 'tool': 'mcp_notion_search', 'preview': 'conteúdo do cliente', 'tool_call_id': 'b'},
                         {'event': 'message.delta', 'delta': 'Registrei.\n```work-action\n{"intent":"create"} '})
        self.assertEqual(shown['text'], 'Registrei.')
        self.assertNotIn('abcdef12', json.dumps(shown))
        self.assertEqual([(s['act'], s.get('detail')) for s in shown['steps'][1:]], [('run', 'curl'), ('tool', 'notion search')])
        for tool, act, preview, expected in (
                ('terminal', 'run', 'cat /srv/doers/x/notas.txt', 'cat notas.txt'), ('web_extract', 'fetch', 'https://a.com/b/c?chave=1#d', 'https://a.com/b/c'),
                ('browser_click', 'browse', '@e12', ''), ('memory', 'memory', 'algo pessoal', ''), ('read_file', 'read', None, ''),
                ('terminal', 'run', 'psql postgres://u:segredo@host/db', 'psql')):
            self.assertEqual(detail_of(act, tool, preview), expected)

    def test_a_command_shows_only_what_cannot_carry_a_secret(self):
        for command, expected in (
                ('npm test -- contato', 'npm test -- contato'), ('git commit -m "Ajusta o formulário"', 'git commit -m "Ajusta o formulário"'),
                ('cd /srv/doers/app && git status', 'cd app && git status'), ('docker cp x:/srv/doers/a.txt b.txt', 'docker cp x:a.txt b.txt'),
                ('curl -u admin:SENHA https://x.com', 'curl'), ('cd x && mysql -pSENHA db', 'mysql'), ('sshpass -p SENHA ssh a@b', 'sshpass'),
                ('tool --token abc', 'tool'), ('tool --chave=abc', 'tool'), ('enviar AIzaSyA1b2C3d4E5f6G7h8I9', 'enviar'),
                ('FOO=SENHA npm run build', 'npm run build'), ("FOO='a SENHA' npm test", 'npm test'), ('echo SENHA | sudo -S ls', 'echo'),
                ('git clone https://u:SENHA@github.com/a/b.git', 'git'), ('scp host:/srv/a/b .', 'scp'), ('docker login -u a -p SENHA', 'docker login'),
                ('cp file:///srv/a/b.txt x', 'cp b.txt x'), ("cat > .env <<'E'\nX=SENHA", "cat > .env <<'E' …"), ('git fetch https://a.com/x?chave=SENHA', 'git fetch https://a.com/x'),
                ('unzip -P SENHA a.zip', 'unzip'), ('ldapsearch -w SENHA', 'ldapsearch'), ('smbclient -U ana%SENHA', 'smbclient'), ('sudo useradd -p SENHA ana', 'useradd'),
                ('cmd -H "X-Api: SENHA"', 'cmd'), ('su ana <<< SENHA', 'su'), ('python -c "login(\'a\', \'SENHA\')"', 'python'),
                ('python manage.py changepassword ana', 'python'), ('net use x: SENHA', 'net'), ('mkdir -p site/novo', 'mkdir -p site/novo'),
                ('xoxb-1234-abcdef', ''), ('sk-abcdef123456', ''), ('AIzaSyA1b2C3d4E5f6G7h8I9', ''), ('', '')):
            with self.subTest(command=command):
                self.assertEqual(detail_of('run', 'terminal', command), expected)
        for address, expected in (('https://hooks.slack.com/services/T0/B0/xYz9', 'https://hooks.slack.com'), ('file:///srv/a/b', ''),
                                  ('https://a.com/d/1AbCdEfGhIjKlMnOpQrStUvWx/edit', 'https://a.com'), ('https://u:SENHA@a.com/b', 'https://a.com/b')):
            self.assertEqual(detail_of('fetch', 'web_extract', address), expected)
        secret = 'aB3dE5fG7hJ9kL1m'
        self.assertEqual(detail_of('run', 'terminal', 'A=' + 'x' * 980 + ' node envia.js ' + secret), 'node')
        self.assertEqual(detail_of('find', 'search_files', 'AIzaSyA1b2C3d4E5f6G7h8I9'), '')
        self.assertEqual(detail_of('code', 'execute_code', 'x = 1'), '')
        self.assertEqual(detail_of('delegate', 'delegate_task', 'Entrar no painel com a senha X'), '')
        self.assertEqual(detail_of('read', 'read_file', 'src/auth/token.js'), 'auth/token.js')

    def test_a_huge_step_does_not_hold_the_office(self):
        started = time.monotonic()
        for tool, act in (('terminal', 'run'), ('search_files', 'find'), ('web_extract', 'fetch'), ('read_file', 'read'), ('delegate_task', 'delegate')):
            for piece in ('a', 'a1', 'http://a', '/a', 'A=', '-', 'aB3', 'x: '):
                self.assertLessEqual(len(detail_of(act, tool, piece * (200000 // len(piece)))), 162)
        self.assertLess(time.monotonic() - started, 1.5)

    def test_remarks_and_text_do_not_tell_where_the_server_keeps_things(self):
        self.start()
        shown = self.say({'event': 'message.delta', 'delta': 'Abri /srv/doers/clientes/a/nota.md e /contato/novo, rota /data/users/new '}, {'event': 'reasoning.available', 'text': 'Ler /home/x/y.txt'},
                         {'event': 'tool.started', 'tool': 'read_file', 'preview': 'a', 'tool_call_id': 'a'}, {'event': 'message.delta', 'delta': 'Em file:///srv/doers/b/c.md há '})
        self.assertEqual([step.get('text') for step in shown['steps'][:2]], ['Abri nota.md e /contato/novo, rota /data/users/new', 'Ler y.txt'])
        self.assertEqual(shown['text'], 'Em c.md há')

    def test_a_long_answer_is_recovered_in_more_than_one_reading(self):
        self.start()
        self.say(*({'event': 'message.delta', 'delta': word + ' '} for word in ('um', 'dois', 'três', 'quatro', 'cinco', 'seis')))
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=self.native)
        self.native.activity_limit = 2
        for expected in ('um dois', 'um dois três quatro', 'um dois três quatro cinco seis'):
            self.live()
            self.office.live.read_watched()
            self.assertEqual(self.live()['text'], expected)

    def test_without_the_beginning_no_half_text_shows(self):
        self.start()
        self.events += [{'event': 'replay.truncated', 'oldest_retained_seq': 40}, {'event': 'message.delta', 'seq': 40, 'delta': 'abcdef12 é a nova '}]
        self.live()
        self.office.live.read_watched()
        self.assertEqual(self.live()['text'], '')
        self.events += [{'event': 'tool.started', 'seq': 41, 'tool': 'read_file', 'preview': 'a.md', 'tool_call_id': 'a'}, {'event': 'message.delta', 'seq': 42, 'delta': 'Pronto. '}]
        self.office.live.read_watched()
        shown = self.live()
        self.assertEqual((shown['text'], [step['act'] for step in shown['steps']]), ('Pronto.', ['gap', 'read']))

    def test_the_same_event_or_remark_twice_counts_once(self):
        self.start()
        self.say({'event': 'message.delta', 'delta': 'Vou ver. '}, {'event': 'tool.started', 'tool': 'read_file', 'preview': 'a', 'tool_call_id': 'a'},
                 {'event': 'message.interim', 'text': 'Vou ver.', 'already_streamed': True}, {'event': 'message.delta', 'delta': 'Fim '})
        self.office.live.take(self.run, {'event': 'message.delta', 'seq': 3, 'delta': 'Fim '})
        shown = self.live()
        self.assertEqual((shown['text'], [step['act'] for step in shown['steps']]), ('Fim', ['note', 'read']))

    def test_memory_and_turns_have_a_limit(self):
        self.start()
        for index in range(40):
            self.office.live.follow({'id': str(index), 'conversation': self.cid})
        self.assertEqual(len(self.office.live.texts), 32)
        read = []
        with patch.object(self.office, '_sync_activity', side_effect=lambda run: read.append(run['id'])):
            self.office.live.watched = {str(index): time.monotonic() + 9 for index in range(8)}
            self.live()
            self.office.live.read_watched()
            self.assertEqual(read, [])
            self.office.live.read_watched()
            self.assertEqual(read, [self.run['id']])
            self.office.db.execute("UPDATE office_runs SET status='waiting_for_approval'")
            self.office.live.watched = {self.run['id']: time.monotonic() + 9}
            self.office.live.read_watched()
            self.office.live.read_watched()
            self.assertEqual(len(read), 2)

    def test_the_end_wakes_the_office_and_the_saved_answer_takes_over(self):
        self.start()
        self.office.wake.clear()
        self.say({'event': 'tool.started', 'tool': 'read_file', 'preview': 'a.md', 'tool_call_id': 'a'}, {'event': 'message.delta', 'delta': 'Fim'})
        self.assertFalse(self.office.wake.is_set())
        shown = self.say({'event': 'run.completed', 'output': 'Fim'})
        self.assertEqual(shown['text'], 'Fim')
        self.assertTrue(self.office.wake.is_set())
        self.native.complete('Fim')
        self.office.tick()
        shown = self.live()
        self.assertEqual((shown['ended'], shown['status'], shown['text'], shown['steps'][0]['state']), (True, 'completed', '', 'done'))
        conversation = self.request('office_get', conversation_id=self.cid)['conversations'][0]
        self.assertEqual(conversation['messages'][-1]['work']['steps'], 1)
        self.assertEqual(conversation['runs'][0]['work']['steps'], 1)
        self.assertNotIn('a.md', json.dumps(conversation))
        reads = len(self.native.activity_cursors)
        self.assertEqual(self.office.live.read_watched(), 0)
        self.assertEqual(len(self.native.activity_cursors), reads)

    def test_only_the_owner_looks_and_nobody_looking_reads_nothing(self):
        self.start()
        with self.assertRaises(BrokerError) as error:
            self.live(actor=USER_B)
        self.assertEqual(error.exception.code, 'not_found')
        self.assertEqual(self.office.live.read_watched(), 0)
        mine = self.run
        self.start()
        self.run = mine
        with self.assertRaises(BrokerError):
            self.live()

    def test_a_channel_keeps_no_way_there(self):
        self.start()
        self.office.db.execute("UPDATE office_conversations SET kind='channel'")
        self.events.append({'event': 'tool.started', 'seq': 0, 'tool': 'read_file', 'preview': 'x/y.md'})
        self.office.tick()
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_run_step_details').fetchone()[0], 0)
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_run_activity').fetchone()[0], 1)
        self.office.tick()
        self.assertEqual(self.native.activity_cursors[-1], 0)

    def test_old_steps_and_agent_setup(self):
        self.start(purpose='agent_setup')
        shown = self.say({'event': 'message.delta', 'delta': 'Rascunho do agente '}, {'event': 'reasoning.available', 'text': 'Pensando no rascunho'},
                         {'event': 'tool.started', 'tool': 'todo_list', 'preview': 'x', 'tool_call_id': 'a'}, {'event': 'message.delta', 'delta': 'Mais rascunho '})
        self.assertEqual((shown['text'], [step['act'] for step in shown['steps']]), ('', ['plan']))
        self.office.db.execute('INSERT INTO office_run_activity VALUES(?,?,?,?,NULL)', (self.run['id'], 90, 'tool_started', 'Lendo um arquivo autorizado'))
        self.assertEqual(self.live()['steps'][-1], {'seq': 90, 'act': 'read', 'state': 'running'})

    def test_following_starts_when_somebody_looks_and_stops(self):
        self.start()
        self.events.append({'event': 'message.delta', 'seq': 0, 'delta': 'Olá, tudo '})
        worker = threading.Thread(target=self.office.live.follow_forever)
        worker.start()
        try:
            until = time.monotonic() + 3
            while not self.live()['text'] and time.monotonic() < until:
                time.sleep(.02)
            self.assertEqual(self.live()['text'], 'Olá, tudo')
        finally:
            self.office.stopped.set()
            self.office.live.asked.set()
            worker.join(3)
        self.assertFalse(worker.is_alive())


class LiveRouteTests(unittest.TestCase):
    def setUp(self):
        fixtures.PlatformTests.setUp(self)
        self.client.close()
        self.answer = lambda *_args, **_kwargs: {}

        class Office:
            def request(inner, *args, **kwargs):
                return self.answer(*args, **kwargs)
        self.client = TestClient(panel.create_app(settings=self.settings, gateway=self.gateway, bindings=self.bindings,
                                                  office_operations=Office()), base_url='http://127.0.0.1:4187')

    tearDown = actions_fixture.OfficeActionApiTests.tearDown
    headers = actions_fixture.OfficeActionApiTests.headers
    upstream = actions_fixture.OfficeActionApiTests.upstream
    RUN = '99999999-9999-4999-8999-999999999999'

    def test_the_line_carries_only_what_is_new(self):
        first = {'run_id': 'r', 'status': 'running', 'ended': False, 'seconds': 1, 'steps': [], 'text': 'Olá'}
        self.assertEqual(panel.live_change(None, first), first)
        self.assertEqual(panel.live_change(first, first | {'seconds': 2}), {})
        self.assertEqual(panel.live_change(first, first | {'seconds': 2, 'text': 'Olá, Bia'}), {'add': ', Bia', 'seconds': 2})
        self.assertEqual(panel.live_change(first, first | {'text': ''}), {'text': '', 'seconds': 1})
        self.assertEqual(panel.live_change(first, first | {'steps': [1]}), {'steps': [1], 'seconds': 1})

    def test_the_route_streams_until_the_end_for_this_person_only(self):
        base = {'run_id': self.RUN, 'status': 'running', 'ended': False, 'seconds': 1, 'steps': []}
        frames = [base | {'text': 'Olá'}, base | {'text': 'Olá'}, base | {'text': 'Olá, Bia'}, base | {'status': 'completed', 'ended': True, 'text': ''}]
        calls = []

        def answer(operation, *scope, **kwargs):
            calls.append((operation, scope, kwargs))
            return frames[min(len(calls), len(frames)) - 1]
        cid = str(uuid4())
        path = f'/api/agents/{AGENT_A}/office/conversations/{cid}/runs/{self.RUN}/live'
        self.answer = answer
        with patch.object(panel, 'LIVE_PAUSE_SECONDS', 0):
            response = self.client.get(path, params={'organization_id': ORG_A}, headers=self.headers())
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        lines = [json.loads(line) for line in response.text.splitlines()]
        self.assertEqual([line.get('text', line.get('add')) for line in lines], ['Olá', ', Bia', ''])
        self.assertTrue(lines[-1]['ended'])
        self.assertEqual(calls[0], ('office_live', (ORG_A, AGENT_A), {'actor_id': USER_A, 'conversation_id': cid, 'run_id': self.RUN}))
        # Losing the access in the middle ends the reading at the next look.
        self.answer = Mock(side_effect=[frames[0], BrokerError('not_found', 404)])
        with patch.object(panel, 'LIVE_PAUSE_SECONDS', 0):
            response = self.client.get(path, params={'organization_id': ORG_A}, headers=self.headers())
        self.assertEqual((response.status_code, len(response.text.splitlines()), self.answer.call_count), (200, 1, 2))
        self.answer = Mock(side_effect=BrokerError('not_found', 404))
        self.assertEqual(self.client.get(path, params={'organization_id': ORG_A}, headers=self.headers()).status_code, 404)
        calls.clear()
        self.answer = answer
        self.assertEqual(self.client.get(path, headers=self.headers()).status_code, 400)
        self.assertIn(self.client.get(path, params={'organization_id': ORG_A}).status_code, (401, 403))
        self.assertEqual(calls, [])


if __name__ == '__main__':
    unittest.main()
