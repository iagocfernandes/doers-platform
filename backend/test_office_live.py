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
        self.assertEqual([(s['act'], s.get('detail')) for s in shown['steps'][1:]], [('run', None), ('tool', 'notion search')])
        for tool, act, preview, expected in (
                ('terminal', 'run', 'cat /srv/doers/x/notas.txt', 'cat notas.txt'), ('web_extract', 'fetch', 'https://a.com/b/c?chave=1#d', 'https://a.com/b/c'),
                ('browser_click', 'browse', '@e12', ''), ('memory', 'memory', 'algo pessoal', ''), ('read_file', 'read', None, ''),
                ('terminal', 'run', 'psql postgres://u:segredo@host/db', '')):
            self.assertEqual(detail_of(act, tool, preview), expected)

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
        self.assertEqual(self.say({'event': 'message.delta', 'delta': 'Rascunho do agente '})['text'], '')
        self.office.db.execute('INSERT INTO office_run_activity VALUES(?,?,?,?,NULL)', (self.run['id'], 90, 'tool_started', 'Lendo um arquivo autorizado'))
        self.assertEqual(self.live()['steps'], [{'seq': 90, 'act': 'read', 'state': 'running'}])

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
        self.answer = Mock(side_effect=BrokerError('not_found', 404))
        self.assertEqual(self.client.get(path, params={'organization_id': ORG_A}, headers=self.headers()).status_code, 404)
        calls.clear()
        self.answer = answer
        self.assertEqual(self.client.get(path, headers=self.headers()).status_code, 400)
        self.assertIn(self.client.get(path, params={'organization_id': ORG_A}).status_code, (401, 403))
        self.assertEqual(calls, [])


if __name__ == '__main__':
    unittest.main()
