"""Acceptance fixture for confirmed ClickUp writes from an Office/Hermes turn."""
import json
from datetime import timedelta
from types import ModuleType
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
import httpx

from backend import integration_capabilities as access
from backend import clickup_office as clickup
from backend.app import create_app
from backend.guided_integration_service import GuidedIntegrationService
from backend.integration_configuration_service import IntegrationConfigurationService
from backend.office_actions import OfficeActions
from backend.office_connected_tools import OfficeConnectedTools, _execute
from backend.operations import BrokerError
from backend.test_integration_capabilities import IntegrationCapabilitiesTests, ORG, AGENT, ACTOR, PROFILE
from backend.test_office_actions import FakeNative
from backend.tenant_integrations import utc_now


CREATE = 'clickup_create_task'
UPDATE = 'clickup_update_task'
LIST_ID = '123'
LIST_NAME = 'Equipe'


class ClickUpOfficeAcceptanceTests(IntegrationCapabilitiesTests):
    """The inherited helpers exercise the normal Office run and Hermes handler."""

    # This acceptance class borrows fixture helpers, not Gmail's test cases.
    test_capability_route_rejects_unresolved_identity_and_context = None
    test_disconnect_during_confirmation_blocks_the_old_account_after_reconnect = None
    test_gmail_validates_scopes_deny_and_human_approval_before_sending = None
    test_out_of_band_revocation_is_detected_before_a_send = None
    test_panel_and_agent_agree_by_profile_actor_role_and_context = None
    test_replays_and_changed_arguments_never_repeat_the_provider_write = None

    def setUp(self):
        # This is deliberately a separate binding: the target-list allowlist belongs
        # to the private tenant binding, never to Hermes arguments or panel input.
        self.base = __import__('backend.test_platform', fromlist=['PlatformTests']).PlatformTests()
        self.base.setUp()
        self.addCleanup(self.base.tearDown)
        self.role, self.scopes, self.accounts = 'owner', 'https://www.googleapis.com/auth/clickup', {}
        self.account_number, self.clickup_writes, self.clickup_tasks = 0, 0, {}
        self.fail_readback = False
        self.base.gateway.transport = httpx.MockTransport(self.upstream)
        root, office_db = self.base.root.resolve(), self.base.root.resolve() / 'office.sqlite'
        binding = dict(organization_id=ORG, agent_id=AGENT, profile_id='default', profiles=['default', PROFILE],
                       composio={'auth_configs': {'clickup': 'ac_clickup_fixture'},
                                 'clickup_lists': {PROFILE: [LIST_ID]}})
        self.hosted = GuidedIntegrationService(binding, root / 'guided', api_key='LOCAL_TEST_KEY',
                                               transport=httpx.MockTransport(self.provider), approval_database=office_db)
        self.addCleanup(self.hosted.close)
        entry = dict(organization_id=ORG, agent_id=AGENT, profiles=['default', PROFILE],
                     legacy_socket='/run/doers-fixture/broker.sock')
        self.integrations = IntegrationConfigurationService([entry], root / 'config', lambda _: self.hosted)
        self.addCleanup(self.integrations.close)
        self.native = FakeNative()
        self.office = OfficeActions({'bindings': [entry]}, office_db, native=self.native)
        self.addCleanup(self.office.db.close)
        self.tools = OfficeConnectedTools(office_db, lambda _org, _agent: self.integrations)
        self.base.bindings.integration_configuration_client = lambda *_: self.integrations
        self.base.bindings.office_client = lambda *_: self.office
        self.client = TestClient(create_app(settings=self.base.settings, gateway=self.base.gateway,
                                            bindings=self.base.bindings), base_url='http://127.0.0.1:4187')
        self.addCleanup(self.client.close)
        self.headers = self.base.headers() | {'Origin': 'http://127.0.0.1:4187'}
        self.base_path = '/api/agents/' + AGENT
        self.clickup_account = self.connect_clickup()

    def provider(self, request):
        path = request.url.path.removeprefix('/api/v3.1')
        payload = json.loads(request.content) if request.content else {}
        if path == '/toolkits/clickup':
            return httpx.Response(200, json={'slug': 'clickup', 'name': 'ClickUp', 'auth_schemes': ['OAUTH2'],
                                              'composio_managed_auth_schemes': ['OAUTH2']})
        if path == '/connected_accounts/link':
            self.account_number += 1
            account = f'ca_fixture{self.account_number}'
            self.accounts[account] = dict(id=account, user_id=payload['user_id'], toolkit={'slug': 'clickup'},
                                          auth_config={'id': 'ac_clickup_fixture'}, status='PENDING')
            return httpx.Response(200, json={'redirect_url': 'https://connect.composio.dev/link/clickup_fixture',
                'connected_account_id': account, 'expires_at': (utc_now() + timedelta(minutes=5)).isoformat()})
        if path.startswith('/connected_accounts/'):
            account = self.accounts[path.split('/')[2]]
            if path.endswith('/revoke'):
                account['status'] = 'REVOKED'
                return httpx.Response(200, json={'connected_account': account})
            return httpx.Response(200, json=dict(account, state={'authScheme': 'OAUTH2',
                'val': {'scope': self.scopes, 'access_token': 'PRIVATE_TOKEN_FIXTURE'}}))
        self.assertEqual(path, '/tools/execute/proxy')
        account = self.accounts[payload['connected_account_id']]
        self.assertEqual((account['user_id'], account['status']), (payload['user_id'], 'ACTIVE'))
        endpoint, method = payload['endpoint'], payload['method']
        if method == 'GET' and endpoint.endswith('/list/' + LIST_ID):
            return httpx.Response(200, json={'status': 200, 'data': {'id': LIST_ID, 'name': LIST_NAME}})
        if method == 'POST' and endpoint.endswith('/list/' + LIST_ID + '/task'):
            self.clickup_writes += 1
            task = {'id': 'task_1', 'name': payload['body']['name'], 'list': {'id': LIST_ID}}
            self.clickup_tasks[task['id']] = task
            return httpx.Response(201, json={'status': 201, 'data': task})
        task = self.clickup_tasks.get(endpoint.rsplit('/', 1)[-1])
        if method == 'PUT' and task:
            self.clickup_writes += 1
            task.update(payload['body'])
            return httpx.Response(200, json={'status': 200, 'data': task})
        if method == 'GET' and task:
            if self.fail_readback:
                return httpx.Response(503)
            return httpx.Response(200, json={'status': 200, 'data': task})
        return httpx.Response(404, json={'status': 404, 'data': {}})

    def connect_clickup(self):
        self.request('POST', '/integrations/clickup/connect', json={'idempotency_key': str(uuid4())})
        account = f'ca_fixture{self.account_number}'
        self.accounts[account]['status'] = 'ACTIVE'
        return account

    def clickup_capability(self):
        return self.request('GET', '/integrations/clickup/capabilities', params={'context': access.OFFICE_CHAT})

    def approved_tool(self, run, name, arguments, approvals):
        writes_before = self.clickup_writes
        def approve(request_id, command, description=None):
            approvals.append((request_id, command, description))
            self.assertEqual(self.clickup_writes, writes_before)
            self.approve_clickup(run, request_id, command)
            return True
        return self.hermes_tool(run, approve, arguments, name)

    def approve_clickup(self, run, request_id, command):
        self.native.runs[run['native_run']].update(status='waiting_for_approval', execution_generation=3,
            pending_controls=[dict(kind='approval', prompt_id=request_id, command=command,
                                   description=clickup.DESCRIPTION)])
        self.office.tick()
        return self.request('POST', '/office/runs/' + run['id'] + '/approval',
                            json={'choice': 'once', 'request_id': request_id})

    def hermes_tool(self, run, confirmation, arguments, name):
        gateway = ModuleType('gateway.session_context')
        environment = {'HERMES_SESSION_PROFILE': PROFILE, 'HERMES_SESSION_PLATFORM': 'api_server'}
        gateway.get_session_env = lambda key, default: environment.get(key, default)
        with (patch.dict('sys.modules', {'gateway.session_context': gateway}),
              patch.dict('os.environ', {'DOERS_OFFICE_TOOLS_SOCKET': '/tmp/fixture.sock'}),
              patch('backend.office_connected_tools.OfficeToolClient', return_value=self.tools),
              patch('backend.office_connected_tools._confirm', new=confirmation)):
            return json.loads(_execute(name, arguments, session_id=run['native_session']))

    def test_create_edit_confirm_readback_and_repeat(self):
        run = self.turn()
        capability = self.clickup_capability()
        writes = [item for item in capability['actions'] if item['id'] in (CREATE, UPDATE)]
        self.assertEqual([item['id'] for item in writes], [CREATE, UPDATE])
        self.assertTrue(all(item['requires_confirmation'] for item in writes))
        self.assertTrue({CREATE, UPDATE} <= set(self.tools_list(run)))

        create_approvals = []
        created = self.approved_tool(run, CREATE, {'list_id': LIST_ID, 'name': 'Criar proposta'}, create_approvals)
        self.assertEqual(created, {'id': 'task_1', 'name': 'Criar proposta', 'url': 'https://app.clickup.com/t/task_1',
                                   'list_id': LIST_ID})
        self.assertEqual(self.clickup_writes, 1)
        self.assertIn(LIST_NAME, create_approvals[0][1])

        update_approvals = []
        updated = self.approved_tool(run, UPDATE,
                                     {'list_id': LIST_ID, 'task_id': 'task_1', 'name': 'Proposta revisada'},
                                     update_approvals)
        self.assertEqual(updated['id'], 'task_1')
        self.assertEqual(updated['name'], 'Proposta revisada')
        self.assertEqual(updated['url'], 'https://app.clickup.com/t/task_1')
        self.assertEqual(updated['list_id'], LIST_ID)
        self.assertEqual(self.clickup_writes, 2)
        self.assertIn(LIST_NAME, update_approvals[0][1])

        arguments = {'list_id': LIST_ID, 'task_id': 'task_1', 'name': 'Proposta final'}
        prepared = self.tools.request(access.PREPARE_OPERATION, None, None, session_id=run['native_session'],
                                      profile_id=PROFILE, tool_name=UPDATE, arguments=arguments)
        self.assertEqual(json.loads(prepared['sender'])['name'], LIST_NAME)
        request_id = str(uuid4())
        self.approve_clickup(run, request_id,
                             clickup.confirmation_text(prepared['sender'], prepared['account_ref'], UPDATE, arguments))
        kwargs = dict(session_id=run['native_session'], profile_id=PROFILE, tool_name=UPDATE, arguments=arguments,
                      account_ref=prepared['account_ref'], sender=prepared['sender'], request_id=request_id)
        first = self.tools.request(access.WRITE_OPERATION, None, None, **kwargs)
        self.assertEqual(self.tools.request(access.WRITE_OPERATION, None, None, **kwargs), first)
        self.assertEqual(self.clickup_writes, 3)

    def test_revocation_between_confirmation_and_write_blocks_clickup(self):
        run = self.turn()

        def revoke(request_id, command, description=None):
            self.accounts[self.clickup_account]['status'] = 'REVOKED'
            self.approve_clickup(run, request_id, command)
            return True

        result = self.hermes_tool(run, revoke, {'list_id': LIST_ID, 'name': 'Não criar'}, CREATE)
        self.assertIn('permissões', result['error'])
        self.assertEqual(self.clickup_writes, 0)
        self.assertEqual(self.clickup_capability()['actions'], [])
        self.assertNotIn(CREATE, self.tools_list(run))

    def test_disallowed_list_and_other_profile_are_never_authorized(self):
        run = self.turn()
        with self.assertRaises(BrokerError) as disallowed:
            self.tools.request(access.PREPARE_OPERATION, None, None, session_id=run['native_session'],
                profile_id=PROFILE, tool_name=CREATE, arguments={'list_id': '999', 'name': 'Bloqueada'})
        self.assertEqual(disallowed.exception.code, 'integration_access_denied')
        with self.assertRaises(BrokerError) as profile:
            self.tools.request(access.PREPARE_OPERATION, None, None, session_id=run['native_session'],
                profile_id='default', tool_name=CREATE, arguments={'list_id': LIST_ID, 'name': 'Bloqueada'})
        self.assertEqual(profile.exception.code, 'not_found')


    def test_lost_readback_stays_uncertain_on_replay(self):
        run = self.turn()
        args = {'list_id': LIST_ID, 'name': 'Resultado incerto'}
        prepared = self.tools.request(access.PREPARE_OPERATION, None, None, session_id=run['native_session'],
                                      profile_id=PROFILE, tool_name=CREATE, arguments=args)
        key = str(uuid4())
        self.approve_clickup(run, key, clickup.confirmation_text(prepared['sender'], prepared['account_ref'], CREATE, args))
        kwargs = dict(session_id=run['native_session'], profile_id=PROFILE, tool_name=CREATE, arguments=args,
                      account_ref=prepared['account_ref'], sender=prepared['sender'], request_id=key)
        self.fail_readback = True
        for _ in range(2):
            with self.assertRaises(BrokerError) as raised:
                self.tools.request(access.WRITE_OPERATION, None, None, **kwargs)
            self.assertEqual(raised.exception.code, 'integration_execution_uncertain')
        self.assertEqual(self.clickup_writes, 1)
