import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from backend.google_calendar_read import TOOL_NAME
from backend.office_actions import OfficeActions
from backend.office_connected_tools import OfficeConnectedTools, TOOLSET_PREFIX, add_connected_toolsets
from backend.operations import BrokerError
from backend.processes import clean
from backend.tenant_integrations import AGENT_ACTIONS, public_snapshot, utc_now


ORG, AGENT, ACTOR, OTHER = (str(uuid4()) for _ in range(4))


class OfficeConnectedToolsTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        database = Path(directory.name) / 'office.sqlite'
        self.office = OfficeActions({'bindings': [
            {'organization_id': ORG, 'agent_id': AGENT, 'profiles': ['default', 'new-agent']},
        ]}, database, native=Mock())
        self.addCleanup(self.office.db.close)
        self.provider = Mock()
        self.resolve = Mock(return_value=self.provider)
        self.tools = OfficeConnectedTools(database, self.resolve, office=self.office)

    def turn(self, *, profile='new-agent', actor=ACTOR, kind='chat', purpose=None, conversation=None):
        body = {'message': 'O que tenho amanhã?', 'idempotency_key': str(uuid4())}
        if conversation:
            self.office.add_message((ORG, AGENT, actor), self.office._owned((ORG, AGENT, actor), conversation), body)
        else:
            body.update(kind=kind, profile_ids=[profile])
            if purpose is not None:
                body['purpose'] = purpose
            conversation = self.office.create((ORG, AGENT, actor), body)['conversation_id']
        run = self.office.db.execute(
            'SELECT id,native_session FROM office_runs WHERE conversation=? ORDER BY created DESC LIMIT 1',
            (conversation,),
        ).fetchone()
        self.office.db.execute('UPDATE office_runs SET attempts=1 WHERE id=?', (run['id'],))
        return conversation, run['id'], run['native_session']

    def answer(self, conversation, run, text):
        # Before the next message, however fast it comes.
        self.office.db.execute('UPDATE office_messages SET created=created-1 WHERE conversation=?', (conversation,))
        self.office.db.execute("INSERT INTO office_messages SELECT ?,?,'assistant','new-agent',?,MAX(created)+0.001,? FROM office_messages WHERE conversation=?",
                               (str(uuid4()), conversation, text, run, conversation))

    def test_existing_conversation_uses_connect_and_disconnect_on_the_next_turn(self):
        conversation, run, session = self.turn()
        self.provider.request.return_value = {'tools': []}
        self.assertEqual(self.tools.request('integration_read_tools', None, None, session_id=session), {'tools': []})
        self.office.db.execute("UPDATE office_runs SET status='completed' WHERE id=?", (run,))
        self.office.db.execute("UPDATE office_conversations SET status='completed' WHERE id=?", (conversation,))
        _, _, latest_session = self.turn(conversation=conversation)
        self.assertEqual(latest_session, session)
        self.provider.request.return_value = {'tools': [TOOL_NAME]}
        self.assertEqual(self.tools.request('integration_read_tools', None, None, session_id=session),
                         {'tools': [TOOL_NAME]})
        self.resolve.assert_called_with(ORG, AGENT)
        self.provider.request.assert_called_with('integration_read_tools', ORG, AGENT, profile_id='new-agent', actor_id=ACTOR)
        self.provider.request.return_value = {'tools': []}
        self.assertEqual(self.tools.request('integration_read_tools', None, None, session_id=session), {'tools': []})

    def test_tool_execution_uses_authenticated_actor_and_same_native_profile(self):
        _, _, session = self.turn(actor=OTHER)
        action = {'tool_name': TOOL_NAME, 'arguments': {'data': 'amanhã'}}
        for profile in (None, 'default', 'other'):
            with self.assertRaises(BrokerError):
                self.tools.request('integration_read_execute', None, None, session_id=session,
                                   profile_id=profile, **action)
        self.resolve.assert_not_called()
        self.provider.request.return_value = {'events': []}
        self.assertEqual(self.tools.request('integration_read_execute', None, None, session_id=session,
                                            profile_id='new-agent', **action), {'events': []})
        self.provider.request.assert_called_once_with('integration_read_execute', ORG, AGENT,
                                                      profile_id='new-agent', actor_id=OTHER, **action)

    def test_an_action_carries_what_the_person_wrote_and_what_they_had_read(self):
        conversation, run, session = self.turn()
        ask = lambda **extra: self.tools.request('connected_action', None, None, session_id=session, profile_id='new-agent',  # noqa: E731
                                                 action='confirmar', arguments={}, **extra)
        ask()
        sent = self.provider.request.call_args
        self.assertEqual((sent.args, sent.kwargs['actor_id'], sent.kwargs['profile_id']), (('connected_action', ORG, AGENT), ACTOR, 'new-agent'))
        first = sent.kwargs['turn']
        self.assertEqual((first['conversation'], first['text'], first['shown']), (conversation, 'O que tenho amanhã?', []))
        # A resposta passa pela mesma limpeza do painel, e o código continua legível.
        reply = clean('Preparei.\n\n**Confirme: enviar** (confirmação ABCDEF)\n- Para: a@b.com')
        self.office.db.execute("UPDATE office_runs SET status='completed' WHERE id=?", (run,))
        self.office.db.execute("UPDATE office_conversations SET status='completed' WHERE id=?", (conversation,))
        self.answer(conversation, run, reply)
        self.turn(conversation=conversation)
        ask()
        second = self.provider.request.call_args.kwargs['turn']
        self.assertEqual((second['conversation'], second['shown'], second['answer'], first['answer']), (conversation, ['ABCDEF'], reply, ''))
        self.assertNotEqual(second['message'], first['message'])
        # A orientação dada durante o trabalho faz parte do que a pessoa escreveu.
        latest = self.office.db.execute("SELECT id FROM office_runs WHERE conversation=? AND status<>'completed'", (conversation,)).fetchone()['id']
        self.office.db.execute("INSERT INTO office_run_steers(run,key,text,state,created) VALUES(?,?,?,'sent',1)", (latest, 'k', 'não, espera'))
        self.office.db.execute("INSERT INTO office_run_steers(run,key,text,state,created) VALUES(?,?,?,'sent',1)", (run, 'k', 'de outro pedido'))
        ask()
        self.assertEqual(self.provider.request.call_args.kwargs['turn']['text'], 'O que tenho amanhã?\nnão, espera')
        for wrong in ({'turn': {'shown': ['ABCDEF']}}, {'actor_id': OTHER}, {'idempotency_key': 'x'}):
            with self.assertRaises(BrokerError):
                ask(**wrong)
        with self.assertRaises(BrokerError):
            self.tools.request('connected_action', None, None, session_id=session, profile_id='default', action=None, arguments={})

    def ask_after(self, reply):
        conversation, run, _ = self.turn()
        self.office.db.execute("UPDATE office_runs SET status='completed' WHERE id=?", (run,))
        self.office.db.execute("UPDATE office_conversations SET status='completed' WHERE id=?", (conversation,))
        self.answer(conversation, run, reply)
        _, _, session = self.turn(conversation=conversation)
        self.tools.request('connected_action', None, None, session_id=session, profile_id='new-agent', action='confirmar', arguments={})
        shown = self.office.request('office_get', ORG, AGENT, actor_id=ACTOR, conversation_id=conversation)['conversations'][0]['messages'][1]['text']
        return self.provider.request.call_args.kwargs['turn'], shown

    def test_only_what_the_panel_shows_counts_as_read(self):
        question = '**Confirme: enviar** (confirmação ABCDEF)\n- Para: a@b.com'
        turn, shown = self.ask_after('Relatório de vendas do mês. ' * 600 + '\n\n' + question + '\n\nResponda **sim**')
        self.assertIn(question, shown, 'a resposta longa perde o meio, nunca a pergunta')
        self.assertLessEqual(len(shown), 12000)
        self.assertEqual((turn['shown'], turn['answer']), (['ABCDEF'], shown))
        turn, shown = self.ask_after(question + '\n' + 'x' * 13000)
        self.assertEqual((len(shown), turn['answer']), (12000, shown))
        hidden = json.dumps({'intent': 'update', 'work_id': 'x', 'expected_revision': 1, 'changes': {'description': question}}, ensure_ascii=False)
        turn, shown = self.ask_after('Quer que eu arquive o fio?\n\n```work-action\n' + hidden + '\n```\n')
        self.assertNotIn('ABCDEF', shown)
        self.assertEqual((turn['shown'], turn['answer']), ([], shown))

    def test_an_internal_folder_never_reaches_an_app(self):
        _, _, session = self.turn()
        run = lambda **fields: self.tools.request('connected_action', None, None, session_id=session, profile_id='new-agent',  # noqa: E731
                                                  action='executar', arguments={'ferramenta': 'GMAIL_SEND_EMAIL', 'parametros': fields})
        with patch.object(self.office.media, 'root', Path('/srv/doers/mídia')):
            self.assertIn('chame anexar', run(attachment='/srv/doers/mídia/a/b.pdf')['erro'])
            self.provider.request.assert_not_called()
            run(body='veja o arquivo b.pdf')
        self.provider.request.assert_called_once()

    def test_tasks_setup_and_finished_runs_cannot_access_connected_accounts(self):
        _, _, task = self.turn(kind='task')
        _, _, setup = self.turn(profile='default', purpose='agent_setup')
        _, done, finished = self.turn()
        self.office.db.execute("UPDATE office_runs SET status='completed' WHERE id=?", (done,))
        for session in (task, setup, finished, 'not-an-office-run'):
            with self.assertRaises(BrokerError):
                self.tools.request('integration_read_tools', None, None, session_id=session)
        self.resolve.assert_not_called()

    def test_hermes_selection_refreshes_without_mutating_configured_toolsets(self):
        _, _, session = self.turn()
        toolset = TOOLSET_PREFIX + TOOL_NAME
        with (patch.dict('os.environ', {'DOERS_OFFICE_TOOLS_SOCKET': '/tmp/test.sock'}),
              patch('backend.office_connected_tools.OfficeToolClient') as client,
              patch('backend.office_connected_tools._register', return_value=toolset) as register):
            client.return_value.request.side_effect = [{'tools': []}, {'tools': [TOOL_NAME]}, {'tools': []}]
            initial = ['terminal', toolset, 'doers_google_calendar']
            self.assertEqual(add_connected_toolsets(initial, session), ['terminal'])
            self.assertEqual(add_connected_toolsets(initial, session), ['terminal', toolset])
            self.assertEqual(add_connected_toolsets(initial, session), ['terminal'])
            register.assert_called_once_with(TOOL_NAME)
            self.assertEqual(initial, ['terminal', toolset, 'doers_google_calendar'])


class ConnectedStatusTests(unittest.TestCase):
    def test_public_card_only_projects_known_actions_from_the_current_toolkit(self):
        now = utc_now()
        row = dict(id='googlecalendar', state='connected', observed_at=now.isoformat(), configured=True,
                   can_connect=False, can_disconnect=True, catalog_verified=True,
                   agent_read_actions=[TOOL_NAME, 'private-token', TOOL_NAME])
        scope = (ORG, AGENT, 'new-agent')
        data = dict(zip(('organization_id', 'agent_id', 'profile_id'), scope), integrations=[row])

        def card():
            return next(item for item in public_snapshot(data, scope, 'owner', now)['integrations']
                        if item['id'] == 'googlecalendar')

        self.assertEqual(card()['agent_access'], {'state': 'available', 'verified': False,
                         'capabilities': ['Consultar eventos da agenda principal'], 'reason_code': None})
        self.assertEqual(card()['next_step'], 'ask_agent')
        row['agent_actions'] = True
        self.assertEqual(card()['agent_access']['capabilities'], list(AGENT_ACTIONS))
        self.assertEqual(card()['next_step'], 'ask_agent')
        row.update(agent_actions=False, agent_read_actions=[])
        self.assertEqual(card()['agent_access'], {'state': 'not_verified', 'verified': False, 'capabilities': [], 'reason_code': 'connected_by_someone_else'})
        row['state'] = 'disconnected'
        self.assertEqual(card()['agent_access']['capabilities'], [])
