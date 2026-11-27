"""Local acceptance through the panel API, Office control, and Hermes tool handler."""
from base64 import urlsafe_b64decode
from datetime import timedelta
from email import policy
from email.parser import BytesParser
import json
from types import ModuleType
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
import httpx

from backend import integration_capabilities as access
from backend.app import create_app
from backend.broker import ControlBroker
from backend.gmail_send import CONFIRMATION_DESCRIPTION, SEND_TOOL, confirmation_text
from backend.guided_integration_service import GuidedIntegrationService
from backend.integration_configuration_service import IntegrationConfigurationService
from backend.office_actions import OfficeActions
from backend.office_connected_tools import (
    CAPABILITY_TOOL, OfficeConnectedTools, _confirm, _execute, add_connected_toolsets,
)
from backend.operations import BrokerError
from backend.tenant_integrations import utc_now
from backend.test_agent_profiles import FakeNative as FakeProfileNative
from backend.test_office_actions import FakeNative
from backend import test_platform as auth

ORG, AGENT, ACTOR = auth.ORG_A, auth.AGENT_A, auth.USER_A
PROFILE = 'sales'
SENDER = 'sender@example.test'
READ_TOOL = 'gmail_search_messages'
ARGUMENTS = {'to': ['recipient@example.test'], 'bcc': ['audit@example.test'],
             'subject': 'Mensagem de teste', 'body': 'Olá!\nCaixa local.'}


class OfficeCapabilitiesFixture(unittest.TestCase):
    def setUp(self):
        self.base = auth.PlatformTests()
        self.base.setUp()
        self.addCleanup(self.base.tearDown)
        self.role = 'owner'
        self.scopes = 'https://www.googleapis.com/auth/gmail.modify'
        self.accounts = {}
        self.sent = []
        self.read_accounts = []
        self.lose_receipt = False
        self.unavailable_accounts = set()
        self.account_number = 0
        self.base.gateway.transport = httpx.MockTransport(self.upstream)
        root = self.base.root.resolve()
        office_db = root / 'office.sqlite'
        profiles = [dict(id=profile, name=profile, role='Teste', department='Fixture') for profile in ('default', PROFILE)]
        controls = ControlBroker([dict(organization_id=ORG, agent_id=AGENT, hermes_home=str(root / 'A'),
                                       office_profiles=profiles, profile_management=True)], ':memory:')
        self.addCleanup(controls.audit.close)
        manager = controls.profile_managers[(ORG, AGENT)]
        self.addCleanup(manager.db.close)
        manager.native = FakeProfileNative()
        manager.native.profiles[PROFILE] = dict(soul='Teste', native_revision='1', integrations=[])
        binding = dict(organization_id=ORG, agent_id=AGENT, profile_id='default',
                       profiles=['default', PROFILE], composio={'auth_configs': {'gmail': 'ac_fixture'}})
        self.hosted = GuidedIntegrationService(binding, root / 'guided', api_key='LOCAL_TEST_KEY',
                                               transport=httpx.MockTransport(self.provider), approval_database=office_db,
                                               profile_source=controls)
        self.addCleanup(self.hosted.close)
        entry = dict(organization_id=ORG, agent_id=AGENT, profiles=['default', PROFILE],
                     legacy_socket='/run/doers-fixture/broker.sock',
                     profile_control_socket='/run/doers-fixture-control/broker.sock')
        self.integrations = IntegrationConfigurationService([entry], root / 'config', lambda _: self.hosted,
                                                              profile_source_factory=lambda _: controls)
        self.addCleanup(self.integrations.close)
        self.native = FakeNative()
        self.native.keys.update({profile: 'LOCAL_FIXTURE_' + profile for profile in ('default', PROFILE)})
        self.office = OfficeActions({'bindings': [entry]}, office_db, native=self.native)
        self.office.profile_controls = controls
        self.controls = controls
        self.addCleanup(self.office.db.close)
        self.tools = OfficeConnectedTools(office_db, lambda org, agent: self.integrations)
        self.base.bindings.integration_configuration_client = lambda *_: self.integrations
        self.base.bindings.office_client = lambda *_: self.office
        self.client = TestClient(create_app(settings=self.base.settings, gateway=self.base.gateway,
                                           bindings=self.base.bindings, operations=controls), base_url='http://127.0.0.1:4187')
        self.addCleanup(self.client.close)
        self.headers = self.base.headers() | {'Origin': 'http://127.0.0.1:4187'}
        self.base_path = '/api/agents/' + AGENT
        self.account = self.connect()

    def upstream(self, request):
        if request.url.path == '/rest/v1/rpc/organization_work_members':
            return httpx.Response(200, json=[{'id': ACTOR, 'name': 'Operador de teste', 'role': self.role}])
        result = self.base.upstream(request)
        if request.url.path == '/rest/v1/memberships' and request.headers['authorization'] == 'Bearer token-a':
            return httpx.Response(200, json=[dict(row, role=self.role) for row in result.json()])
        return result

    def provider(self, request):
        path = request.url.path.removeprefix('/api/v3.1')
        payload = json.loads(request.content) if request.content else {}
        if path == '/toolkits/gmail':
            return httpx.Response(200, json={'slug': 'gmail', 'name': 'Gmail', 'auth_schemes': ['OAUTH2'],
                                              'composio_managed_auth_schemes': ['OAUTH2']})
        if path == '/connected_accounts/link':
            self.account_number += 1
            account = f'ca_fixture{self.account_number}'
            self.accounts[account] = dict(id=account, user_id=payload['user_id'], toolkit={'slug': 'gmail'},
                                          auth_config={'id': 'ac_fixture'}, status='PENDING')
            data = {'redirect_url': 'https://connect.composio.dev/link/local_fixture',
                    'connected_account_id': account, 'expires_at': (utc_now() + timedelta(minutes=5)).isoformat()}
            return httpx.Response(200, json=data)
        if path.startswith('/connected_accounts/'):
            account_id = path.split('/')[2]
            account = self.accounts[account_id]
            if path.endswith('/revoke'):
                account['status'] = 'REVOKED'
                return httpx.Response(200, json={'connected_account': account})
            if account_id in self.unavailable_accounts:
                return httpx.Response(503)
            return httpx.Response(200, json=dict(account, state={'authScheme': 'OAUTH2',
                'val': {'scope': self.scopes, 'access_token': 'PRIVATE_TOKEN_FIXTURE'}}))
        self.assertEqual(path, '/tools/execute/proxy')
        account = self.accounts[payload['connected_account_id']]
        self.assertEqual(account['user_id'], payload['user_id'])
        self.assertEqual(account['status'], 'ACTIVE')
        method, endpoint = payload['method'], payload['endpoint']
        if method == 'GET' and endpoint.endswith('/profile'):
            return httpx.Response(200, json={'status': 200, 'data': {'emailAddress': SENDER}})
        if method == 'GET' and endpoint.endswith('/messages'):
            self.read_accounts.append(account['id'])
            return httpx.Response(200, json={'status': 200, 'data': {'messages': []}})
        self.assertEqual((method, endpoint), ('POST', 'https://gmail.googleapis.com/gmail/v1/users/me/messages/send'))
        message = BytesParser(policy=policy.default).parsebytes(urlsafe_b64decode(payload['body']['raw']))
        self.sent.append(message)
        if self.lose_receipt:
            return httpx.Response(503)
        return httpx.Response(200, json={'status': 200, 'data': {'id': 'fixture_message'}})

    def request(self, method, path, *, profile=PROFILE, **kwargs):
        response = self.client.request(method, self.base_path + path, headers=self.headers,
            params={'organization_id': ORG, 'profile_id': profile, **kwargs.pop('params', {})}, **kwargs)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def connect(self, profile=PROFILE):
        self.request('POST', '/integrations/gmail/connect', profile=profile, json={'idempotency_key': str(uuid4())})
        account = f'ca_fixture{self.account_number}'
        self.accounts[account]['status'] = 'ACTIVE'
        return account

    def disconnect(self, profile=PROFILE):
        return self.request('POST', '/integrations/gmail/disconnect', profile=profile, json={'idempotency_key': str(uuid4())})

    def turn(self, purpose=None, *, profile=PROFILE, actor=ACTOR, message='Consulte a caixa de teste.'):
        body = {'kind': 'chat', 'profile_ids': [profile], 'message': message,
                'idempotency_key': str(uuid4())}
        if purpose:
            body['purpose'] = purpose
        if actor == ACTOR:
            result = self.request('POST', '/office/conversations', json=body)
        else:
            result = self.office.request('office_create', ORG, AGENT, actor, body=body)
        self.office.tick()
        return self.office.db.execute('SELECT * FROM office_runs WHERE conversation=?',
                                      (result['conversation_id'],)).fetchone()

    def choose_primary(self, profile):
        revision = self.request('GET', '/profiles')['revision']
        return self.request('POST', '/profiles/primary', json={
            'profile_id': profile, 'revision': revision, 'idempotency_key': str(uuid4()),
        })

    def panel_query_response(self, profile):
        return self.client.get(self.base_path + '/integrations/gmail/capabilities', headers=self.headers,
            params={'organization_id': ORG, 'profile_id': profile, 'context': access.PANEL_ASSISTANT})

    def query(self, context=access.OFFICE_CHAT, **kwargs):
        data = self.request('GET', '/integrations/gmail/capabilities', params={'context': context}, **kwargs)
        self.assertNotIn('PRIVATE_TOKEN_FIXTURE', str(data))
        self.assertNotIn(self.account, str(data))
        return data

    def show_approval(self, run, request_id, command):
        self.native.runs[run['native_run']].update(status='waiting_for_approval', execution_generation=3,
            pending_controls=[dict(kind='approval', prompt_id=request_id, command=command, description=CONFIRMATION_DESCRIPTION)])
        self.office.tick()

    def approve(self, run, request_id, command, choice):
        self.show_approval(run, request_id, command)
        return self.request('POST', '/office/runs/' + run['id'] + '/approval',
                            json={'choice': choice, 'request_id': request_id})

    def tool(self, run, confirmation, arguments=ARGUMENTS, *, name=SEND_TOOL, profile=None):
        gateway = ModuleType('gateway.session_context')
        environment = {'HERMES_SESSION_PROFILE': run['profile'] if profile is None else profile, 'HERMES_SESSION_PLATFORM': 'api_server'}
        gateway.get_session_env = lambda name, default: environment.get(name, default)
        with (patch.dict('sys.modules', {'gateway.session_context': gateway}),
              patch.dict('os.environ', {'DOERS_OFFICE_TOOLS_SOCKET': '/tmp/fixture.sock'}),
              patch('backend.office_connected_tools.OfficeToolClient', return_value=self.tools),
              patch('backend.office_connected_tools._confirm', side_effect=confirmation)):
            return json.loads(_execute(name, arguments, session_id=run['native_session']))

    def tools_list(self, run):
        return self.tools.request(access.TOOLS_OPERATION, None, None, session_id=run['native_session'])['tools']


class IntegrationCapabilitiesTests(OfficeCapabilitiesFixture):
    def test_open_chief_chat_discovers_next_turn_and_drops_unconfirmed_tools(self):
        question = 'Busque a última mensagem de cobrança.'
        admissions = []
        native_request = self.native.request

        def select_for_native_turn(profile, method, run_id=None, action=None, body=None, key=None):
            if method == 'POST' and run_id is None:
                with (patch.dict('os.environ', {'DOERS_OFFICE_TOOLS_SOCKET': '/tmp/fixture.sock'}),
                      patch('backend.office_connected_tools.OfficeToolClient', return_value=self.tools),
                      patch('backend.office_connected_tools._register', side_effect=lambda name: name)):
                    selected = add_connected_toolsets([], body['session_id'])
                admissions.append((profile, body, selected))
            return native_request(profile, method, run_id, action, body, key)

        self.native.request = select_for_native_turn
        first = self.turn(profile='default', message=question)

        def next_turn(message=question):
            self.native.complete('Fim do turno anterior.')
            self.office.tick()
            self.request('POST', '/office/conversations/' + first['conversation'] + '/messages', profile='default',
                         json={'message': message, 'idempotency_key': str(uuid4())})
            self.office.tick()
            return self.office.db.execute(
                'SELECT * FROM office_runs WHERE conversation=? ORDER BY created DESC LIMIT 1',
                (first['conversation'],)).fetchone()

        def inventory(run, coverage, names):
            result = self.tool(run, self.fail, {}, name=CAPABILITY_TOOL)
            self.assertEqual(set(result), {'context', 'coverage', 'actions'})
            self.assertEqual(result['context'], access.OFFICE_CHAT)
            self.assertEqual(result['coverage'], coverage)
            self.assertEqual([action['id'] for action in result['actions']], names)
            self.assertEqual(admissions[-1][0], 'default')
            self.assertEqual(admissions[-1][1]['session_id'], first['native_session'])
            self.assertEqual(admissions[-1][2], names + [CAPABILITY_TOOL])
            return result['actions']

        inventory(first, 'confirmed', [])
        account = self.connect(profile='default')
        second = next_turn()
        actions = inventory(second, 'confirmed', [READ_TOOL, SEND_TOOL])
        panel = self.query(profile='default')['actions']
        self.assertEqual(actions, [dict(action, integration_id='gmail') for action in panel])
        self.assertFalse(actions[0]['requires_confirmation'])
        self.assertTrue(actions[1]['requires_confirmation'])
        self.assertEqual(admissions[-1][1]['input'], question)
        self.assertIn('doers_integration_capabilities sem argumentos', admissions[-1][1]['instructions'])
        self.assertIn('cobertura estiver parcial ou indisponível', admissions[-1][1]['instructions'])
        result = self.tool(second, self.fail, {'consulta': 'cobrança'}, name=READ_TOOL)
        self.assertEqual(result['messages'], [])
        self.assertEqual(self.read_accounts, [account])

        writing = next_turn('Envie a resposta aos destinatários de teste.')
        inventory(writing, 'confirmed', [READ_TOOL, SEND_TOOL])
        self.assertIn('confirmação humana', self.tool(writing, lambda *_: False)['error'])
        self.assertEqual(self.sent, [])
        receipt = self.tool(writing, lambda key, command: bool(self.approve(writing, key, command, 'once')))
        self.assertEqual(receipt, {'id': 'fixture_message'})
        self.assertEqual(len(self.sent), 1)

        self.unavailable_accounts.add(account)
        uncertain = next_turn()
        inventory(uncertain, 'unavailable', [])
        self.assertIn('Confira o estado em Integrações',
                      self.tool(uncertain, self.fail, {'consulta': 'cobrança'}, name=READ_TOOL)['error'])
        self.unavailable_accounts.clear()
        self.disconnect(profile='default')
        self.assertEqual(self.accounts[account]['status'], 'REVOKED')
        revoked = next_turn()
        inventory(revoked, 'confirmed', [])
        self.assertIn('Conecte a conta', self.tool(revoked, self.fail, {'consulta': 'cobrança'}, name=READ_TOOL)['error'])
        self.assertIn('Conecte a conta', self.tool(revoked, self.fail)['error'])
        self.assertEqual(self.read_accounts, [account])
        self.assertEqual(len(self.sent), 1)

    def test_panel_and_agent_agree_by_profile_actor_role_and_context(self):
        run = self.turn()
        card = next(row for row in self.request('GET', '/integrations')['integrations'] if row['id'] == 'gmail')
        proof = self.query()
        self.assertEqual(card['capability'], proof)
        self.assertEqual(self.tools_list(run), [row['id'] for row in proof['actions']])
        self.assertEqual(self.tool(run, self.fail, {'integration_id': 'gmail'}, name=CAPABILITY_TOOL), proof)
        self.assertEqual(proof['actions'][-1], {
            'id': SEND_TOOL, 'label': 'Enviar e-mail pelo Gmail', 'impact': 'high_impact', 'requires_confirmation': True,
        })
        self.assertIsNone(self.query(profile='default')['account']['ref'])
        self.assertEqual(self.panel_query_response(PROFILE).status_code, 404)
        for context in ('task_manager', 'slack'):
            self.assertEqual(self.query(context)['reason_code'], 'integration_context_unsupported')
            self.assertEqual(self.query(context)['actions'], [])
        self.connect(profile='default')
        assistant = self.turn(access.PANEL_ASSISTANT, profile='default')
        panel = self.query(access.PANEL_ASSISTANT, profile='default')
        self.assertEqual(self.tools_list(assistant), [action['id'] for action in panel['actions']])
        self.assertEqual(self.tools_list(assistant), ['gmail_search_messages'])
        self.role = 'viewer'
        self.assertEqual(self.query()['actions'], [])
        self.assertEqual(self.query()['reason_code'], 'integration_access_denied')
        self.assertEqual(self.query(access.PANEL_ASSISTANT, profile='default')['actions'], [])
        self.role = 'owner'
        other_actor = self.integrations.request(access.CAPABILITY_OPERATION, ORG, AGENT, profile_id=PROFILE,
            actor_id=auth.USER_B, context=access.OFFICE_CHAT, integration_id='gmail')
        self.assertEqual(other_actor['reason_code'], 'integration_access_denied')
        self.assertIsNone(other_actor['account']['ref'])

    def test_sidebar_tracks_primary_switch_and_revocation_in_panel_and_execution(self):
        former_account = self.connect(profile='default')
        former = self.turn(access.PANEL_ASSISTANT, profile='default')
        lookup = {'integration_id': 'gmail'}
        search = {'consulta': 'mensagem de teste'}
        former_proof = self.query(access.PANEL_ASSISTANT, profile='default')
        self.assertEqual(self.tool(former, self.fail, lookup, name=CAPABILITY_TOOL), former_proof)
        self.assertEqual(self.tools_list(former), [READ_TOOL])
        self.assertEqual(self.tool(former, self.fail, search, name=READ_TOOL)['messages'], [])
        self.assertEqual(self.read_accounts, [former_account])
        self.assertEqual(self.panel_query_response(PROFILE).status_code, 404)

        self.assertEqual(self.choose_primary(PROFILE)['primary_profile_id'], PROFILE)
        current = self.turn(access.PANEL_ASSISTANT, profile=PROFILE)
        self.assertEqual(self.native.runs[current['native_run']]['profile'], PROFILE)
        current_proof = self.query(access.PANEL_ASSISTANT)
        self.assertNotEqual(current_proof['account']['ref'], former_proof['account']['ref'])
        self.assertEqual(self.tool(current, self.fail, lookup, name=CAPABILITY_TOOL), current_proof)
        self.assertEqual(self.tools_list(current), [READ_TOOL])
        self.assertEqual(self.tool(current, self.fail, search, name=READ_TOOL)['messages'], [])
        self.assertEqual(self.read_accounts, [former_account, self.account])

        self.assertEqual(self.panel_query_response('default').status_code, 404)
        stale = self.client.post(self.base_path + '/office/conversations/' + former['conversation'] + '/messages',
            headers=self.headers, params={'organization_id': ORG},
            json={'message': 'Conversa antiga', 'idempotency_key': str(uuid4())})
        self.assertEqual(stale.status_code, 409)
        self.assertEqual(stale.json()['detail']['code'], 'profile_not_primary')
        history = self.request('GET', '/office/conversations/' + former['conversation'])
        self.assertEqual(history['conversations'][0]['profile_ids'], ['default'])
        self.assertIn('error', self.tool(former, self.fail, lookup, name=CAPABILITY_TOOL))
        self.assertIn('error', self.tool(former, self.fail, search, name=READ_TOOL))
        with self.assertRaises(BrokerError) as legacy:
            self.tools.request('integration_read_tools', None, None, session_id=former['native_session'])
        self.assertEqual(legacy.exception.code, 'not_found')
        for invalid_profile in ('default', ''):
            self.assertIn('error', self.tool(current, self.fail, search, name=READ_TOOL, profile=invalid_profile))
        self.assertIn('disponível em uma conversa do Escritório', self.tool(current, self.fail)['error'])
        with self.assertRaises(BrokerError):
            self.tools.request('integration_read_execute', None, None, session_id=current['native_session'],
                               profile_id=PROFILE, actor_id=auth.USER_B, tool_name=READ_TOOL, arguments=search)
        other = self.turn(access.PANEL_ASSISTANT, actor=auth.USER_B)
        self.assertEqual(self.tools_list(other), [])
        self.assertEqual(self.tool(other, self.fail, lookup, name=CAPABILITY_TOOL)['reason_code'],
                         'integration_access_denied')
        self.assertIn('error', self.tool(other, self.fail, search, name=READ_TOOL))
        self.assertEqual(self.read_accounts, [former_account, self.account])

        self.disconnect()
        self.assertEqual(self.accounts[self.account]['status'], 'REVOKED')
        revoked = self.query(access.PANEL_ASSISTANT)
        self.assertEqual(revoked['reason_code'], 'integration_not_connected')
        self.assertIsNone(revoked['account']['ref'])
        self.assertEqual(self.tool(current, self.fail, lookup, name=CAPABILITY_TOOL), revoked)
        self.assertEqual(self.tools_list(current), [])
        self.assertIn('Conecte a conta', self.tool(current, self.fail, search, name=READ_TOOL)['error'])
        self.assertEqual(self.read_accounts, [former_account, self.account])
        self.assertEqual(self.query(profile='default')['account']['state'], 'connected')
        self.assertEqual(self.sent, [])

    def test_sidebar_fails_closed_if_current_principal_cannot_be_verified(self):
        self.connect(profile='default')
        turn = self.turn(access.PANEL_ASSISTANT, profile='default')
        original = self.controls.request

        def invalid_source(operation, *args, **kwargs):
            if operation in ('profiles_primary_registry', 'profiles_runtime'):
                if wrong_scope and operation == 'profiles_primary_registry':
                    return dict(original(operation, *args, **kwargs), organization_id=auth.ORG_B)
                raise BrokerError('broker_unavailable', 503)
            return original(operation, *args, **kwargs)

        with patch.object(self.controls, 'request', side_effect=invalid_source):
            for wrong_scope in (False, True):
                self.assertEqual(self.panel_query_response('default').status_code, 503)
                self.assertIn('error', self.tool(turn, self.fail, {'consulta': 'teste'}, name=READ_TOOL))
                self.assertIn('error', self.tool(turn, self.fail, {'integration_id': 'gmail'}, name=CAPABILITY_TOOL))
            stale = self.client.post(self.base_path + '/office/conversations/' + turn['conversation'] + '/messages',
                headers=self.headers, params={'organization_id': ORG},
                json={'message': 'Sem autoridade', 'idempotency_key': str(uuid4())})
            self.assertEqual(stale.status_code, 503)
            self.assertEqual(stale.json()['detail']['code'], 'profile_unavailable')
        self.assertEqual(self.read_accounts, [])

    def test_capability_route_rejects_unresolved_identity_and_context(self):
        path = self.base_path + '/integrations/gmail/capabilities'
        params = {'organization_id': ORG, 'profile_id': PROFILE, 'context': access.OFFICE_CHAT}
        checks = (
            (path, params | {'organization_id': auth.ORG_B}, 404),
            (path.replace(AGENT, auth.AGENT_B), params, 404),
            (path, params | {'profile_id': 'forged-profile'}, 404),
            (path, params | {'context': 'unknown-surface'}, 400),
        )
        for url, query, expected in checks:
            with self.subTest(url=url, query=query):
                response = self.client.get(url, params=query, headers=self.headers)
                self.assertEqual(response.status_code, expected, response.text)


    def test_gmail_validates_scopes_deny_and_human_approval_before_sending(self):
        run = self.turn()
        self.scopes = 'https://www.googleapis.com/auth/gmail.readonly'
        self.assertNotIn(SEND_TOOL, [row['id'] for row in self.query()['actions']])
        self.assertNotIn(SEND_TOOL, self.tools_list(run))
        self.assertIn('permissões', self.tool(run, self.fail)['error'])
        self.scopes = 'https://www.googleapis.com/auth/gmail.send'
        self.assertEqual(self.query()['actions'], [])
        self.scopes += ' https://www.googleapis.com/auth/gmail.metadata'
        self.assertEqual([row['id'] for row in self.query()['actions']], [SEND_TOOL])
        self.assertIn('parâmetros', self.tool(run, self.fail, ARGUMENTS | {'approved': True})['error'])

        with self.assertRaises(BrokerError) as denied:
            self.tools.request(access.WRITE_OPERATION, None, None, session_id=run['native_session'],
                profile_id=PROFILE, tool_name=SEND_TOOL, arguments=ARGUMENTS, sender=SENDER,
                account_ref=self.query()['account']['ref'], request_id=str(uuid4()))
        self.assertEqual(denied.exception.code, 'integration_approval_required')
        with self.assertRaises(BrokerError) as direct:
            self.hosted.request(access.WRITE_OPERATION, ORG, AGENT, actor_id=ACTOR, profile_id=PROFILE,
                context=access.OFFICE_CHAT, tool_name=SEND_TOOL, arguments=ARGUMENTS, sender=SENDER,
                account_ref=self.query()['account']['ref'], approval_run_id=run['id'], idempotency_key=str(uuid4()))
        self.assertEqual(direct.exception.code, 'integration_approval_required')

        def deny(request_id, command):
            self.approve(run, request_id, command, 'deny')
            return False

        confirmed = []

        def approve(request_id, command):
            confirmed.append(request_id)
            self.assertEqual(command, confirmation_text(SENDER, self.query()['account']['ref'], ARGUMENTS))
            self.assertEqual(self.sent, [])
            self.approve(run, request_id, command, 'once')
            return True

        self.assertIn('confirmação humana', self.tool(run, deny)['error'])
        self.assertEqual(self.sent, [])
        self.assertEqual(self.tool(run, approve), {'id': 'fixture_message'})
        replay = self.tools.request(access.WRITE_OPERATION, None, None, session_id=run['native_session'],
            profile_id=PROFILE, tool_name=SEND_TOOL, arguments=ARGUMENTS, sender=SENDER,
            account_ref=self.query()['account']['ref'], request_id=confirmed[0])
        self.assertEqual(replay, {'id': 'fixture_message'})
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(str(self.sent[0]['From']), SENDER)
        self.assertEqual(str(self.sent[0]['To']), ARGUMENTS['to'][0])
        self.assertEqual(str(self.sent[0]['Bcc']), ARGUMENTS['bcc'][0])
        self.assertEqual(self.sent[0]['Subject'], ARGUMENTS['subject'])
        self.assertEqual(self.sent[0].get_content().strip().replace('\r\n', '\n'), ARGUMENTS['body'])

    def test_disconnect_during_confirmation_blocks_the_old_account_after_reconnect(self):
        run = self.turn()
        old_ref = self.query()['account']['ref']

        def swap(request_id, command):
            snapshot = self.disconnect()
            card = next(row for row in snapshot['integrations'] if row['id'] == 'gmail')
            self.assertEqual(card['capability'], self.query())
            self.assertEqual(self.accounts[self.account]['status'], 'REVOKED')
            self.assertEqual(self.tools_list(run), [])
            self.assertEqual(self.query()['reason_code'], 'integration_not_connected')
            self.assertEqual(self.tool(run, self.fail, {'integration_id': 'gmail'}, name=CAPABILITY_TOOL),
                             self.query())
            with (patch.dict('os.environ', {'DOERS_OFFICE_TOOLS_SOCKET': '/tmp/fixture.sock'}),
                  patch('backend.office_connected_tools.OfficeToolClient', return_value=self.tools),
                  patch('backend.office_connected_tools._register', side_effect=lambda name: name)):
                self.assertEqual(add_connected_toolsets([], run['native_session']), [CAPABILITY_TOOL])
            self.account = self.connect()
            self.assertNotEqual(self.query()['account']['ref'], old_ref)
            self.approve(run, request_id, command, 'once')
            return True

        self.assertIn('acesso à conta mudou', self.tool(run, swap)['error'])
        self.assertEqual(self.sent, [])
        self.assertEqual(self.tool(run, lambda key, command: bool(self.approve(run, key, command, 'once'))),
                         {'id': 'fixture_message'})
        self.assertEqual(len(self.sent), 1)

    def test_replays_and_changed_arguments_never_repeat_the_provider_write(self):
        run = self.turn()
        ref = self.query()['account']['ref']
        key = str(uuid4())
        self.approve(run, key, confirmation_text(SENDER, ref, ARGUMENTS), 'once')

        def execute(arguments):
            return self.tools.request(access.WRITE_OPERATION, None, None, session_id=run['native_session'],
                profile_id=PROFILE, tool_name=SEND_TOOL, arguments=arguments, sender=SENDER,
                account_ref=ref, request_id=key)

        with self.assertRaises(BrokerError) as modified:
            execute(ARGUMENTS | {'body': 'Conteúdo alterado'})
        self.assertEqual(modified.exception.code, 'integration_approval_required')
        self.lose_receipt = True
        for _ in range(2):
            with self.assertRaises(BrokerError) as uncertain:
                execute(ARGUMENTS)
            self.assertEqual(uncertain.exception.code, 'integration_execution_uncertain')
        self.assertEqual(len(self.sent), 1)

    def test_out_of_band_revocation_is_detected_before_a_send(self):
        run = self.turn()
        self.assertIn(SEND_TOOL, self.tools_list(run))

        def revoke(request_id, command):
            self.accounts[self.account]['status'] = 'REVOKED'
            self.approve(run, request_id, command, 'once')
            return True

        self.assertIn('permissões', self.tool(run, revoke)['error'])
        self.assertEqual(self.sent, [])
        self.assertEqual(self.tools_list(run), [])
        self.assertEqual(self.query()['actions'], [])


class NativeApprovalAdapterTests(unittest.TestCase):
    def test_uses_the_current_approval_queue_and_accepts_only_once(self):
        approval = ModuleType('tools.approval')
        bridge = ModuleType('tools.approval_gateway_wait')
        notify = object()
        approval.get_current_session_key = lambda: 'active-run'
        approval._gateway_notify_cb = lambda key: notify if key == 'active-run' else None
        request_id = str(uuid4())

        def wait(key, callback, payload):
            self.assertEqual((key, callback), ('active-run', notify))
            self.assertEqual(payload['request_id'], request_id)
            self.assertEqual(payload['command'], 'Prévia exata')
            self.assertFalse(payload['allow_session'])
            self.assertFalse(payload['allow_permanent'])
            return decision

        bridge._await_gateway_decision = wait
        with patch.dict('sys.modules', {'tools.approval': approval, 'tools.approval_gateway_wait': bridge}):
            for choice in ('deny', 'session', 'always', None, 'once'):
                decision = {'resolved': choice is not None, 'choice': choice}
                self.assertEqual(_confirm(request_id, 'Prévia exata'), choice == 'once')
            decision = {'resolved': True, 'choice': 'once', 'cancelled': 'interrupted'}
            self.assertFalse(_confirm(request_id, 'Prévia exata'))
            approval._gateway_notify_cb = lambda _: None
            self.assertFalse(_confirm(request_id, 'Prévia exata'))
