from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import json
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

TOOL_NAME = 'gmail_search_messages'
from backend.office_actions import OfficeActions
from backend.office_connected_tools import OfficeConnectedTools, TOOLSET_PREFIX, WORKSPACE_PREFIX, add_connected_toolsets
from backend.operations import BrokerError
from backend.tenant_integrations import public_snapshot, utc_now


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
        self.tools = OfficeConnectedTools(database, self.resolve)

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
        action = {'tool_name': TOOL_NAME, 'arguments': {'consulta': 'Piloto'}}
        for profile in (None, 'default', 'other'):
            with self.assertRaises(BrokerError):
                self.tools.request('integration_read_execute', None, None, session_id=session,
                                   profile_id=profile, **action)
        self.resolve.assert_not_called()
        self.provider.request.return_value = {'messages': []}
        self.assertEqual(self.tools.request('integration_read_execute', None, None, session_id=session,
                                            profile_id='new-agent', **action), {'messages': []})
        self.provider.request.assert_called_once_with('integration_read_execute', ORG, AGENT,
                                                      profile_id='new-agent', actor_id=OTHER, **action)

    def test_private_tool_socket_uses_gateway_uid_and_panel_keeps_its_own_uid(self):
        import json
        from backend.office_actions import main
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            config = root / 'config.json'
            config.write_text(json.dumps({'bindings':[{'organization_id':ORG, 'agent_id':AGENT, 'profiles':['default']}]}))
            args = ['office', '--config', str(config), '--database', str(root/'office.sqlite'),
                    '--socket', str(root/'panel.sock'), '--peer-uid', '901',
                    '--connected-tools-socket', str(root/'tools.sock'), '--connected-tools-peer-uid', '902',
                    '--integration-socket', str(root/'integrations.sock')]
            with (patch('sys.argv', args), patch('os.umask'), patch('backend.office_actions.OfficeActions') as actions,
                  patch('backend.office_actions.serve') as serve, patch('threading.Thread') as thread):
                actions.return_value.bindings = {(ORG,AGENT): ['default']}
                main()
            tools = next(call.kwargs for call in thread.call_args_list if call.kwargs['name']=='office-connected-tools')
            self.assertEqual(tools['args'][1:], (str(root/'tools.sock'), 902))
            self.assertEqual(serve.call_args.args[1:], (str(root/'panel.sock'), 901))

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
            initial = ['terminal', toolset]
            self.assertEqual(add_connected_toolsets(initial, session), ['terminal'])
            self.assertEqual(add_connected_toolsets(initial, session), ['terminal', toolset])
            self.assertEqual(add_connected_toolsets(initial, session), ['terminal'])
            register.assert_called_once_with(TOOL_NAME)
            self.assertEqual(initial, ['terminal', toolset])

    def test_workspace_registry_uses_the_runtime_profile_only(self):
        _, _, session = self.turn()
        name = 'doers_workspace_create_page'
        toolset = WORKSPACE_PREFIX + name
        state = {'HERMES_SESSION_PLATFORM': 'api_server', 'HERMES_SESSION_PROFILE': 'new-agent'}
        registry = Mock()
        modules = {'tools.registry': SimpleNamespace(registry=registry),
                   'gateway.session_context': SimpleNamespace(get_session_env=state.get)}
        with (patch.dict('sys.modules', modules), patch.dict('os.environ', {'DOERS_OFFICE_TOOLS_SOCKET': '/tmp/test.sock'}),
              patch('backend.office_connected_tools.OfficeToolClient') as client):
            client.return_value.request.side_effect = [{'tools': [name]}, {'revision': 1}]
            self.assertEqual(add_connected_toolsets([toolset, 'terminal'], session), ['terminal', toolset])
            _, _, schema, execute = registry.register.call_args.args
            self.assertEqual(set(schema['parameters']['required']), {'target', 'args', 'expected_revision', 'idempotency_key'})
            args = {'target': None, 'args': {'title': 'Manual'}, 'expected_revision': 1, 'idempotency_key': str(uuid4())}
            self.assertEqual(json.loads(execute(args, session_id=session)), {'revision': 1})
            client.return_value.request.assert_called_with('workspace_execute', None, None, session_id=session,
                                                         profile_id='new-agent', tool_name=name, arguments=args)
            state.pop('HERMES_SESSION_PROFILE')
            self.assertEqual(json.loads(execute(args, session_id=session))['code'], 'not_found')
            self.assertEqual(client.return_value.request.call_count, 2)


class ConnectedStatusTests(unittest.TestCase):
    def test_public_card_only_projects_known_actions_from_the_current_toolkit(self):
        now = utc_now()
        row = dict(id='gmail', state='connected', observed_at=now.isoformat(), configured=True,
                   can_connect=False, can_disconnect=True, catalog_verified=True,
                   agent_read_actions=[TOOL_NAME, 'private-token', TOOL_NAME])
        scope = (ORG, AGENT, 'new-agent')
        data = dict(zip(('organization_id', 'agent_id', 'profile_id'), scope), integrations=[row])

        def card():
            return next(item for item in public_snapshot(data, scope, 'owner', now)['integrations']
                        if item['id'] == 'gmail')

        self.assertEqual(card()['agent_access'], {'state': 'available', 'verified': False,
                         'capabilities': ['Buscar e-mails no Gmail'], 'reason_code': None})
        self.assertEqual(card()['next_step'], 'ask_agent')
        row['state'] = 'disconnected'
        self.assertEqual(card()['agent_access']['capabilities'], [])
