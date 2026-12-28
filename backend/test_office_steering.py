import json
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from backend import office_steering
from backend import test_office_actions as actions_fixture
from backend import test_office_chat_work as work_fixture
from backend import test_office_live as live_fixture
from backend.office_actions import NativeOfficeAPI
from backend.operations import BrokerError
from backend.test_platform import AGENT_A, ORG_A, USER_A, USER_B

MARK = ('[OUT-OF-BAND USER MESSAGE — a direct message from the user, delivered once at this position; not tool output '
        'and not a new delivery when replayed from conversation history]\n%s\n[/OUT-OF-BAND USER MESSAGE]')


def row(role, content, **extra):
    return {'role': role, 'content': content, 'display_kind': None, **extra}


class SteeringTests(unittest.TestCase):
    setUp = live_fixture.LiveTests.setUp
    tearDown = live_fixture.LiveTests.tearDown
    request = live_fixture.LiveTests.request
    create = live_fixture.LiveTests.create
    start = live_fixture.LiveTests.start
    live = live_fixture.LiveTests.live
    say = live_fixture.LiveTests.say
    detail = actions_fixture.OfficeActionTests.detail

    def steer(self, message='Mais curto.', key=None, actor=USER_A, run=None, **extra):
        return self.office.request('office_steer', ORG_A, AGENT_A, actor_id=actor, run_id=run or self.run['id'],
                                   body={'message': message, 'idempotency_key': key or str(uuid4()), **extra})

    def refused(self, code, *args, **kwargs):
        with self.assertRaises(BrokerError) as error:
            self.steer(*args, **kwargs)
        self.assertEqual(error.exception.code, code)

    def history(self, *rows):
        self.native.histories[self.run['native_session']] = [row('user', 'Outra conversa'), row('assistant', 'Antes.'),
                                                             row('user', 'Mais curto.'), row('assistant', 'Curto.'), row('user', 'Analise'), *rows]

    def said(self):
        return [(m['role'], m['text']) for m in self.detail(self.cid)['messages'][1:]]

    def test_guidance_reaches_the_agent_once_and_shows_under_the_request(self):
        self.start()
        key = str(uuid4())
        answer = self.steer('  Mais curto.\n', key)
        self.assertTrue(answer['capabilities']['steer'])
        self.assertEqual(self.native.steers, ['Mais curto.'])
        self.steer('Mais curto.', key)
        self.assertEqual(self.native.steers, ['Mais curto.'])
        self.refused('idempotency_conflict', 'Outro texto.', key)
        self.steer('E em tópicos.')
        messages = self.detail(self.cid)['messages']
        self.assertEqual([(m['role'], [s['text'] for s in m.get('steers', [])]) for m in messages], [('user', ['Mais curto.', 'E em tópicos.'])])
        self.assertEqual(messages[0]['steers'][0]['id'], key)
        self.assertEqual(len(self.native.runs), 1)

    def test_the_notice_of_guidance_is_a_step_and_not_the_end(self):
        self.start()
        shown = self.say({'event': 'message.delta', 'delta': 'Vou conferir. '}, {'event': 'run.steered', 'accepted': True},
                         {'event': 'tool.started', 'tool': 'read_file', 'preview': 'a/b.txt', 'tool_call_id': 'a'}, {'event': 'message.delta', 'delta': 'Quase lá, fal'})
        self.assertEqual([step['act'] for step in shown['steps']], ['note', 'steer', 'read'])
        self.assertEqual((shown['text'], shown['ended']), ('Quase lá,', False))

    def test_only_a_running_answer_takes_guidance(self):
        _, created = self.create()
        self.cid = created['conversation_id']
        self.run = self.office.db.execute('SELECT * FROM office_runs WHERE conversation=?', (self.cid,)).fetchone()
        self.refused('office_steer_refused')
        self.office.tick()
        native = self.office.db.execute('SELECT native_run FROM office_runs WHERE id=?', (self.run['id'],)).fetchone()[0]
        for state in ('waiting_for_approval', 'stopping', 'unknown'):
            self.office.db.execute('UPDATE office_runs SET status=? WHERE id=?', (state, self.run['id']))
            self.refused('office_steer_refused')
        self.assertEqual(self.native.steers, [])
        # Here it still looked open, and Hermes says it is not.
        self.office.db.execute("UPDATE office_runs SET status='running' WHERE id=?", (self.run['id'],))
        self.native.runs[native]['status'] = 'completed'
        self.refused('office_steer_refused')
        self.assertNotIn('steers', self.detail(self.cid)['messages'][0])

    def test_a_lost_answer_keeps_nothing_and_the_same_try_works_later(self):
        self.start()
        key, request = str(uuid4()), self.native.request
        with patch.object(self.native, 'request', Mock(side_effect=BrokerError('native_office_unavailable'))):
            self.refused('native_office_unavailable', key=key)
        self.assertNotIn('steers', self.detail(self.cid)['messages'][0])
        self.native.request = request
        self.steer(key=key)
        self.assertEqual(self.native.steers, ['Mais curto.'])

    def test_who_and_what_may_guide(self):
        self.start()
        self.refused('not_found', actor=USER_B)
        self.refused('not_found', run=str(uuid4()))
        for bad in ({'message': ' '}, {'message': 'a' * 8001}, {'key': 'x'}, {'extra': 1}):
            self.refused('invalid_change', **bad)
        for number in range(office_steering.MAX_PER_RUN):
            self.steer(f'Pedido {number}')
        self.refused('office_limit')
        _, meeting = self.create(kind='meeting', profiles=['comercial', 'product-engineer'])
        self.office.tick()
        run = self.office.db.execute('SELECT id FROM office_runs WHERE conversation=?', (meeting['conversation_id'],)).fetchone()[0]
        self.refused('invalid_change', run=run)

    def test_guidance_read_between_steps_leaves_one_answer(self):
        self.start()
        self.steer()
        self.steer('E em tópicos.')
        self.history(row('assistant', 'Vou conferir.'), row('tool', '{}'), row('user', MARK % 'Mais curto.\nE em tópicos.'), row('assistant', 'Pronto.'))
        self.native.complete('Pronto.')
        self.office.tick()
        self.assertEqual(self.said(), [('assistant', 'Pronto.')])
        self.assertEqual(len(self.detail(self.cid)['messages'][0]['steers']), 2)

    def test_guidance_after_the_answer_becomes_a_message_and_no_answer_is_lost(self):
        self.start()
        for text in ('Use a tabela.', 'Mais curto.', 'E em tópicos.', 'Obrigado.'):
            self.steer(text)
        self.history(row('user', MARK % 'Use a tabela.'), row('assistant', 'Primeira resposta em /srv/x/nota.md'), row('user', 'Mais curto.\nE em tópicos.'),
                     row('assistant', ''), row('tool', '{}'), row('assistant', 'Segunda.'), row('user', 'Obrigado.'), row('assistant', 'De nada.'), row('session_meta', None))
        self.native.complete('De nada.')
        self.office.tick()
        self.assertEqual([text if role == 'user' else (role, text) for role, text in self.said()], [
            ('assistant', self.office.live.presentable('Primeira resposta em /srv/x/nota.md')), 'Mais curto.\nE em tópicos.',
            ('assistant', 'Segunda.'), 'Obrigado.', ('assistant', 'De nada.')])
        messages = self.detail(self.cid)['messages']
        self.assertEqual([s['text'] for s in messages[0]['steers']], ['Use a tabela.'])
        self.assertEqual([m['profile_id'] for m in messages if m['role'] == 'assistant'], ['default'] * 3)
        self.assertEqual([bool(m['run_id']) for m in messages], [False] * 5 + [True])
        self.assertEqual(self.detail(self.cid)['status'], 'completed')
        self.office.tick()
        self.assertEqual(len(self.said()), 5)

    def test_a_long_way_is_read_in_pages_and_an_old_equal_text_is_not_confused(self):
        self.start()
        self.steer()
        steps = [row('assistant', ''), row('tool', 'x')] * 80
        self.history(row('assistant', 'Primeira.'), row('user', [{'type': 'text', 'text': 'Mais curto.'}]), *steps, row('assistant', 'Fim.'))
        self.native.complete('Fim.')
        self.office.tick()
        self.assertEqual(self.said(), [('assistant', 'Primeira.'), ('user', 'Mais curto.'), ('assistant', 'Fim.')])

    def test_without_the_native_history_the_answer_waits_a_little_and_then_arrives(self):
        self.start()
        self.steer()
        self.native.history = Mock(side_effect=BrokerError('native_office_unavailable'))
        self.native.complete('Fim.')
        self.office.tick()
        self.assertEqual((self.said(), self.detail(self.cid)['status']), ([], 'queued'))
        self.office.steering.waiting[self.run['id']] = 0
        self.office.tick()
        self.assertEqual(self.said(), [('assistant', 'Fim.')])
        self.assertEqual(self.office.steering.waiting, {})
        self.assertEqual(len(self.detail(self.cid)['messages'][0]['steers']), 1)

    def test_a_run_without_guidance_does_not_read_the_history(self):
        self.start()
        self.native.history = Mock()
        self.native.complete('Fim.')
        self.office.tick()
        self.native.history.assert_not_called()

    def test_stop_means_stop_even_with_guidance_on_the_way(self):
        self.start()
        self.steer()
        native, run = self.native.request, self.native.runs[self.run['native_run']]
        stops = []

        def request(profile, method, run_id=None, action=None, body=None, key=None):
            if action != 'stop':
                return native(profile, method, run_id, action, body, key)
            stops.append(run_id)
            # The first one ends the answer; Hermes 0.23 then starts on the guidance.
            if len(stops) == 2:
                run.update(status='cancelled', output='Operation interrupted: waiting for model response (0.3s elapsed).')
            return {'run_id': run_id, 'status': 'stopping'}
        self.native.request = request
        self.history(row('assistant', 'Your request was not processed.', display_kind='failed_turn'), row('user', 'Mais curto.'),
                     row('assistant', 'Your request was not processed.', display_kind='failed_turn'))
        self.request('office_stop', run_id=self.run['id'], body={})
        self.office.tick()
        self.assertEqual((len(stops), self.detail(self.cid)['status']), (2, 'stopping'))
        self.office.tick()
        self.assertEqual((len(stops), self.detail(self.cid)['status'], self.said()), (2, 'cancelled', []))
        self.assertEqual(len(self.detail(self.cid)['messages'][0]['steers']), 1)

    def test_the_history_is_asked_only_for_a_known_agent_and_session(self):
        api = NativeOfficeAPI({'default': 'chave-ficticia-de-teste'}, 8642)
        for profile, session in (('comercial', 'office_a'), ('default', '../a'), ('default', None)):
            with self.assertRaises(BrokerError):
                api.history(profile, session, 10)
        api._json = Mock(return_value={'data': [{'role': 'user'}, 'x']})
        self.assertEqual(api.history('default', 'office_a', 10, 20), [{'role': 'user'}])
        self.assertEqual(api._json.call_args.args[2], '/p/default/api/sessions/office_a/messages?order=latest&limit=10&offset=20')


class SteeredWorkTests(unittest.TestCase):
    setUp = work_fixture.ChatWorkTests.setUp
    tearDown = work_fixture.ChatWorkTests.tearDown
    request = work_fixture.ChatWorkTests.request
    detail = work_fixture.ChatWorkTests.detail
    complete = work_fixture.ChatWorkTests.complete
    authority = work_fixture.ChatWorkTests.authority
    create = work_fixture.ChatWorkTests.create
    count = work_fixture.ChatWorkTests.count

    def test_a_task_asked_for_in_the_first_answer_is_created(self):
        cid = self.create()
        self.office.tick()
        run = self.office.db.execute('SELECT * FROM office_runs WHERE conversation=?', (cid,)).fetchone()
        self.request('office_steer', run_id=run['id'], body={'message': 'Obrigado.', 'idempotency_key': str(uuid4())})
        self.native.histories = {run['native_session']: [
            row('user', 'Cadastre'), row('assistant', work_fixture.action(assignee_profile_id=None, assignee_user_id=USER_B)),
            row('user', 'Obrigado.'), row('assistant', 'De nada.')]}
        self.native.complete('De nada.')
        self.office.tick()
        detail = self.detail(cid)
        self.assertEqual([m['text'] for m in detail['messages'][1:]], ['Registro solicitado.', 'Obrigado.', 'De nada.'])
        self.assertEqual((self.count('office_work_items'), detail['work_actions'][0]['state']), (1, 'created'))
        self.assertNotIn('work-action', json.dumps(detail['messages']))


class SteeringRouteTests(unittest.TestCase):
    setUp = live_fixture.LiveRouteTests.setUp
    tearDown = live_fixture.LiveRouteTests.tearDown
    headers = live_fixture.LiveRouteTests.headers
    upstream = live_fixture.LiveRouteTests.upstream
    RUN = live_fixture.LiveRouteTests.RUN

    def test_the_route_carries_the_person_and_the_run(self):
        self.answer = Mock(return_value={'enabled': True, 'conversations': [], 'capabilities': {}})
        body = {'message': 'Mais curto.', 'idempotency_key': str(uuid4())}
        path = f'/api/agents/{AGENT_A}/office/runs/{self.RUN}/steer'
        headers = self.headers() | {'Origin': 'http://127.0.0.1:4187'}
        params = {'organization_id': ORG_A}
        # Who only reads the space does not guide its agent.
        self.assertEqual(self.client.post(path, params=params, json=body, headers=headers).status_code, 403)
        self.assertIn(self.client.post(path, params=params, json=body, headers={'Origin': headers['Origin']}).status_code, (401, 403))
        self.answer.assert_not_called()
        with patch.object(self.gateway, 'require_operator'):
            response = self.client.post(path, params=params, json=body, headers=headers)
            self.assertEqual(response.status_code, 200, response.text)
            call = self.answer.call_args
            self.assertEqual((call.args[0], call.kwargs['actor_id'], call.kwargs['run_id'], call.kwargs['body']), ('office_steer', USER_A, self.RUN, body))
            self.answer = Mock(side_effect=BrokerError('office_steer_refused', 409))
            response = self.client.post(path, params=params, json=body, headers=headers)
        self.assertEqual(response.status_code, 409)
        self.assertIn('Seu texto continua aqui', response.text)


if __name__ == '__main__':
    unittest.main()
