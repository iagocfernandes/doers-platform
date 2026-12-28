"""The agent reads what a linked task, page or database says, without opening an address and without more access than who asks."""
import json
import unittest
import unittest.mock
from uuid import uuid4

from backend import test_office_channels as channel_fixtures, test_office_chat_work as chat_fixtures, test_office_steering as steer_fixtures
from backend import office_work_reading as reading
from backend.operations import BrokerError
from backend.test_platform import AGENT_A, ORG_A, USER_A, USER_B

KINDS = {'task': 'tasks', 'page': 'pages', 'database': 'databases'}


def link(kind, item):
    return f"https://painel.example/?a=1#work/{KINDS[kind]}/{item['id']}"


def items(given):
    """The items as the agent gets them, after the words of the person."""
    return json.loads(given.partition(reading.HEAD)[2] or '[]')


def paragraph(text):
    return {'type': 'paragraph', 'content': [{'type': 'text', 'text': text}]}


class Work:
    def make(self, operation, body, actor=USER_A, **scope):
        return self.office.request('office_work_' + operation, ORG_A, AGENT_A, actor_id=actor, body={'idempotency_key': str(uuid4())} | body, **scope)['item']

    def closed(self, title='Salários', actor=USER_A):
        return self.make('workspace_pages_create', {'title': title, 'access': {'readers': [actor], 'editors': [actor]},
                                                    'document': {'type': 'doc', 'content': [paragraph('Só da diretoria')]}}, actor)


class DirectTests(Work, unittest.TestCase):
    setUp = chat_fixtures.ChatWorkTests.setUp
    tearDown = chat_fixtures.ChatWorkTests.tearDown
    request = chat_fixtures.ChatWorkTests.request
    detail = chat_fixtures.ChatWorkTests.detail
    complete = chat_fixtures.ChatWorkTests.complete
    authority = chat_fixtures.ChatWorkTests.authority
    create = chat_fixtures.ChatWorkTests.create
    send = chat_fixtures.ChatWorkTests.send

    def submitted(self):
        return [call[4] for call in self.native.calls if call[1] == 'POST' and call[2] is None]

    def test_a_task_goes_with_what_is_written_in_it(self):
        project = self.make('projects_create', {'name': 'Evento'})
        task = self.make('create', {'title': 'Prova de saída', 'description': 'Conferir a lista.', 'expected_delivery': 'Lista revisada',
                                    'project_id': project['id'], 'status': 'waiting', 'outcome': 'Lista conferida.'})
        cid = self.create(message='revise essa tarefa\n' + link('task', task))
        self.office.tick()
        given = self.submitted()[0]['input']
        self.assertTrue(given.startswith('revise essa tarefa\n' + link('task', task) + reading.HEAD))
        self.assertEqual(items(given), [{'tipo': 'tarefa', 'titulo': 'Prova de saída', 'situacao': 'Para revisar', 'projeto': 'Evento', 'responsavel': 'Iago',
                                         'descricao': 'Conferir a lista.', 'entrega_esperada': 'Lista revisada', 'o_que_foi_realizado': 'Lista conferida.'}])
        # The person sees only what they wrote.
        self.assertEqual(self.detail(cid)['messages'][0]['text'], 'revise essa tarefa\n' + link('task', task))

    def test_the_last_delivery_goes_with_the_task(self):
        cid = self.create(message='Faça o resumo.', profile='comercial')
        self.complete(chat_fixtures.action('run_now', 'Resumo pronto.', assignee_profile_id='comercial'))
        task = {'id': self.detail(cid)['work_actions'][0]['work_id']}
        self.create(message=link('task', task))
        self.office.tick()
        self.assertEqual(items(self.submitted()[-1]['input'])[0]['ultima_entrega'], {'versao': 1, 'texto': 'Resumo pronto.'})

    def test_a_page_and_a_database_go_with_their_content(self):
        area = self.make('workspace_pages_create', {'title': 'Áreas'})
        page = self.make('workspace_pages_create', {'title': 'Guia', 'parent_id': area['id'], 'document': {'type': 'doc', 'content': [paragraph('Chegar às 8h')]}})
        status = {'id': str(uuid4()), 'name': 'Situação', 'type': 'select', 'options': ['Ideia', 'Confirmado']}
        base = self.make('workspace_databases_create', {'name': 'Eventos', 'properties': [status]})
        record = self.make('workspace_databases_record_create', {'title': 'Feira', 'values': {status['id']: 'Ideia'}}, database_id=base['id'])
        self.make('workspace_databases_record_create', {'title': 'Jantar'}, database_id=base['id'])
        self.create(message=' '.join([link('page', page), link('database', base), link('page', record), link('page', page)]))
        self.office.tick()
        self.assertEqual(items(self.submitted()[0]['input']), [
            {'tipo': 'página', 'titulo': 'Guia', 'fica_em': ['Áreas'], 'texto': 'Chegar às 8h'},
            {'tipo': 'base de dados', 'titulo': 'Eventos', 'total_de_registros': 2, 'registros': [{'titulo': 'Feira', 'campos': {'Situação': 'Ideia'}}, {'titulo': 'Jantar'}]},
            {'tipo': 'página', 'titulo': 'Feira', 'fica_em': ['Eventos'], 'campos': {'Situação': 'Ideia'}}])

    def test_the_agent_reads_no_more_than_who_asks(self):
        mine, theirs = self.closed(), self.closed('Contratos', USER_B)
        self.create(message=link('page', mine) + ' ' + link('page', theirs) + ' ' + link('page', {'id': str(uuid4())}))
        self.office.tick()
        given = self.submitted()[0]['input']
        self.assertEqual(items(given)[0]['texto'], 'Só da diretoria')
        self.assertEqual([set(item) for item in items(given)[1:]], [{'tipo', 'aviso'}] * 2)
        self.assertIn('não tem acesso', items(given)[1]['aviso'])
        self.assertNotIn('Contratos', given)

    def test_a_repeated_submission_carries_the_same_text(self):
        page = self.make('workspace_pages_create', {'title': 'Guia'})
        self.native.lose_acceptance = True
        self.create(message=link('page', page))
        self.office.tick()
        self.make('workspace_pages_update', {'title': 'Outro nome', 'expected_revision': page['revision']}, page_id=page['id'])
        self.office.db.execute('UPDATE office_runs SET updated=0')
        self.office.tick()
        first, again = self.submitted()
        self.assertEqual((first['input'], items(again['input'])[0]['titulo']), (again['input'], 'Guia'))

    def test_a_message_without_items_goes_as_it_is(self):
        self.create(message='Veja https://docs.google.com/document/d/1 e #work/notas/1')
        self.office.tick()
        self.assertEqual(self.submitted()[0]['input'], 'Veja https://docs.google.com/document/d/1 e #work/notas/1')

    def test_a_linked_task_can_be_edited_in_this_and_in_later_messages(self):
        task = self.make('create', {'title': 'Prova de saída'})
        cid = self.create(message='mude o título ' + link('task', task))
        update = lambda title, revision: 'Feito.\n```work-action\n' + json.dumps({'intent': 'update', 'work_id': task['id'], 'expected_revision': revision, 'changes': {'title': title}}) + '\n```'  # noqa: E731
        self.complete(update('Lista de saída', 1))
        self.send(cid, 'agora outro')
        self.complete(update('Lista final', 2))
        self.assertEqual([card['state'] for card in self.detail(cid)['work_actions']], ['updated', 'updated'])
        trusted = json.loads(self.submitted()[1]['instructions'].rsplit('\n', 1)[1])['trusted_tasks']
        self.assertEqual([(item['id'], item['revision']) for item in trusted], [(task['id'], 2)])
        self.assertEqual(self.office.db.execute('SELECT title FROM office_work_items').fetchone()[0], 'Lista final')

    def test_a_linked_task_that_is_gone_does_not_stop_the_message(self):
        self.create(message='e esta? ' + link('task', {'id': str(uuid4())}))
        self.office.tick()
        given = self.submitted()[0]
        self.assertEqual(items(given['input']), [{'tipo': 'tarefa', 'aviso': 'Não existe mais.'}])
        self.assertEqual(json.loads(given['instructions'].rsplit('\n', 1)[1])['trusted_tasks'], [])

    def test_an_item_that_cannot_be_read_does_not_hold_the_message(self):
        broken, page = (self.make('workspace_pages_create', {'title': title}) for title in ('Quebrada', 'Guia'))
        self.office.db.execute("UPDATE office_workspace_pages SET document='{' WHERE id=?", (broken['id'],))
        self.create(message=link('page', broken) + ' ' + link('page', page))
        self.office.tick()
        first, second = items(self.submitted()[0]['input'])
        self.assertEqual((first, second['titulo']), ({'tipo': 'página', 'aviso': 'Não foi possível ler este item agora.'}, 'Guia'))

    def test_long_content_is_cut_and_says_so(self):
        blocks = [paragraph('a' * 1000) for _ in range(15)]
        pages = [self.make('workspace_pages_create', {'title': f'P{n}', 'document': {'type': 'doc', 'content': blocks}}) for n in range(4)]
        self.create(message=' '.join(link('page', page) for page in pages))
        self.office.tick()
        given = self.submitted()[0]['input']
        self.assertLess(len(given), reading.MAX_TOTAL + 2000)
        self.assertEqual(['texto' in item for item in items(given)], [True, True, False, False])
        self.assertEqual(items(given)[3]['titulo'], 'P3')
        self.assertIn('enviar este item sozinho', items(given)[3]['aviso'])
        self.assertEqual(reading.cut('abc', 2), 'ab' + reading.CUT)

    def test_a_long_database_says_how_much_came(self):
        base = self.make('workspace_databases_create', {'name': 'Eventos'})
        for n in range(reading.MAX_ROWS + 1):
            self.make('workspace_databases_record_create', {'title': f'R{n}'}, database_id=base['id'])
        self.create(message=link('database', base))
        self.office.tick()
        item = items(self.submitted()[0]['input'])[0]
        self.assertEqual((item['total_de_registros'], len(item['registros']), item['aviso']), (51, 50, 'Vieram só os 50 primeiros registros.'))


class ChannelTests(Work, unittest.TestCase):
    setUp = channel_fixtures.ChannelTests.setUp
    tearDown = channel_fixtures.ChannelTests.tearDown
    ask = channel_fixtures.ChannelTests.ask
    post = channel_fixtures.ChannelTests.post
    submitted = channel_fixtures.ChannelTests.submitted

    def test_the_topic_brings_its_items_and_nothing_restricted(self):
        task, page = self.make('create', {'title': 'Enviar proposta'}), self.closed()
        root = self.post('Falta isto ' + link('task', task), USER_B)['post_id']
        self.post('Steve, revise com ' + link('page', page), mentions=['default'], thread=root)
        self.office.tick()
        given = self.submitted()[0][4]['input']
        self.assertEqual([item['tipo'] for item in items(given)], ['página', 'tarefa'])
        self.assertEqual(items(given)[1]['titulo'], 'Enviar proposta')
        # Who asks may read the page, but the answer is for the whole channel.
        self.assertIn('conversa direta', items(given)[0]['aviso'])
        self.assertNotIn('Salários', given)
        self.assertNotIn('diretoria', given)


class GuidanceTests(Work, unittest.TestCase):
    setUp = steer_fixtures.SteeringTests.setUp
    tearDown = steer_fixtures.SteeringTests.tearDown
    request = steer_fixtures.SteeringTests.request
    create = steer_fixtures.SteeringTests.create
    start = steer_fixtures.SteeringTests.start
    live = steer_fixtures.SteeringTests.live
    say = steer_fixtures.SteeringTests.say
    detail = steer_fixtures.SteeringTests.detail
    steer = steer_fixtures.SteeringTests.steer
    history = steer_fixtures.SteeringTests.history
    said = steer_fixtures.SteeringTests.said

    def test_guidance_with_an_item_goes_with_it_and_shows_only_the_words(self):
        page = self.make('workspace_pages_create', {'title': 'Guia'})
        self.start()
        text, key = 'use ' + link('page', page), str(uuid4())
        with unittest.mock.patch.object(self.native, 'request', side_effect=BrokerError('native_office_unavailable')), self.assertRaises(BrokerError):
            self.steer(text, key)
        self.make('workspace_pages_update', {'title': 'Outro nome', 'expected_revision': page['revision']}, page_id=page['id'])
        refused = str(uuid4())
        with unittest.mock.patch.object(self.native, 'request', side_effect=BrokerError('native_office_rejected', 409)), self.assertRaises(BrokerError):
            self.steer(text, refused)
        self.assertEqual([row['key'] for row in self.office.db.execute('SELECT key FROM office_run_steer_items')], [key])
        self.steer(text, key)
        given = self.native.steers[0]
        self.assertEqual((given.startswith(text), items(given)[0]['titulo']), (True, 'Guia'))
        self.steer('Mais curto.')
        self.history(steer_fixtures.row('assistant', 'Primeira.'), steer_fixtures.row('user', given + '\nMais curto.'), steer_fixtures.row('assistant', 'Segunda.'))
        self.native.complete('Segunda.')
        self.office.tick()
        self.assertEqual(self.said(), [('assistant', 'Primeira.'), ('user', text + '\nMais curto.'), ('assistant', 'Segunda.')])


if __name__ == '__main__':
    unittest.main()
