"""Acceptance fixture for confirmed Notion writes from an Office/Hermes turn."""
import json
from datetime import timedelta
from types import ModuleType
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
import httpx

from backend import integration_capabilities as access
from backend import notion_office as notion
from backend.app import create_app
from backend.guided_integration_service import GuidedIntegrationService
from backend.integration_configuration_service import IntegrationConfigurationService
from backend.office_actions import OfficeActions
from backend.office_connected_tools import OfficeConnectedTools, _execute
from backend.operations import BrokerError
from backend.test_integration_capabilities import OfficeCapabilitiesFixture, ORG, AGENT, PROFILE
from backend.test_office_actions import FakeNative
from backend.tenant_integrations import utc_now


CREATE = 'notion_create_item'
UPDATE = 'notion_update_item_status'
READ_SOURCE = 'notion_read_source'
DATABASE_ID = '11111111-1111-1111-1111-111111111111'
DATA_SOURCE_ID = '22222222-2222-2222-2222-222222222222'
PAGE_ID = '33333333-3333-3333-3333-333333333333'
TITLE_PROPERTY = 'Name'
STATUS_PROPERTY = 'Status'
DATABASE_NAME = 'Planejamento'


class NotionOfficeAcceptanceTests(OfficeCapabilitiesFixture):
    """Exercise the normal Office run and Hermes handler without external writes."""

    def setUp(self):
        self.base = __import__('backend.test_platform', fromlist=['PlatformTests']).PlatformTests()
        self.base.setUp()
        self.addCleanup(self.base.tearDown)
        self.role, self.scopes, self.accounts = 'owner', 'read,update', {}
        self.account_number, self.notion_writes, self.pages = 0, 0, {}
        self.fail_readback = False
        self.base.gateway.transport = httpx.MockTransport(self.upstream)
        root, office_db = self.base.root.resolve(), self.base.root.resolve() / 'office.sqlite'
        binding = dict(organization_id=ORG, agent_id=AGENT, profile_id='default', profiles=['default', PROFILE],
                       composio={'auth_configs': {'notion': 'ac_notion_fixture'},
                                 'notion_sources': {PROFILE: [DATA_SOURCE_ID]}})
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
        self.notion_account = self.connect_notion()

    def provider(self, request):
        path = request.url.path.removeprefix('/api/v3.1')
        payload = json.loads(request.content) if request.content else {}
        if path == '/toolkits/notion':
            return httpx.Response(200, json={'slug': 'notion', 'name': 'Notion', 'auth_schemes': ['OAUTH2'],
                                              'composio_managed_auth_schemes': ['OAUTH2']})
        if path == '/connected_accounts/link':
            self.account_number += 1
            account = f'ca_fixture{self.account_number}'
            self.accounts[account] = dict(id=account, user_id=payload['user_id'], toolkit={'slug': 'notion'},
                                          auth_config={'id': 'ac_notion_fixture'}, status='PENDING')
            return httpx.Response(200, json={'redirect_url': 'https://connect.composio.dev/link/notion_fixture',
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
        self.assertIn({'name': 'Notion-Version', 'value': '2025-09-03', 'type': 'header'},
                      payload.get('parameters', []))
        if method == 'POST' and endpoint.endswith('/search'):
            return httpx.Response(200, json={'status': 200, 'data': {'results': [
                {'object': 'data_source', 'id': DATA_SOURCE_ID, 'title': [{'plain_text': 'Projetos'}],
                 'last_edited_time': '2026-11-26T12:00:00Z'}], 'has_more': False}})
        if method == 'GET' and endpoint.endswith('/data_sources/' + DATA_SOURCE_ID):
            return httpx.Response(200, json={'status': 200, 'data': self.data_source()})
        if method == 'POST' and endpoint.endswith('/pages'):
            self.notion_writes += 1
            properties = payload['body']['properties']
            page = self.page(PAGE_ID, self.title(properties), self.status(properties))
            self.pages[PAGE_ID] = page
            return httpx.Response(200, json={'status': 200, 'data': page})
        page_id = endpoint.rsplit('/', 1)[-1]
        page = self.pages.get(page_id)
        if method == 'PATCH' and endpoint.endswith('/pages/' + PAGE_ID) and page:
            self.notion_writes += 1
            status = self.status(payload['body']['properties'])
            page['properties'][STATUS_PROPERTY]['status']['name'] = status
            return httpx.Response(200, json={'status': 200, 'data': page})
        if method == 'GET' and endpoint.endswith('/pages/' + page_id) and page:
            if self.fail_readback:
                return httpx.Response(503)
            return httpx.Response(200, json={'status': 200, 'data': page})
        return httpx.Response(404, json={'status': 404, 'data': {}})

    @staticmethod
    def data_source():
        return {'object': 'data_source', 'id': DATA_SOURCE_ID,
                'parent': {'type': 'database_id', 'database_id': DATABASE_ID}, 'title': [{'plain_text': DATABASE_NAME}],
                'properties': {TITLE_PROPERTY: {'id': 'title', 'name': TITLE_PROPERTY, 'type': 'title', 'title': {}},
                               STATUS_PROPERTY: {'id': 'status', 'name': STATUS_PROPERTY, 'type': 'status',
                                                 'status': {'options': [{'id': 'todo', 'name': 'A fazer', 'color': 'default'},
                                                                        {'id': 'done', 'name': 'Concluída', 'color': 'green'}]}}}}

    @staticmethod
    def title(properties):
        return next(value.get('text', {}).get('content') or value.get('plain_text')
                    for value in properties[TITLE_PROPERTY]['title'])

    @staticmethod
    def status(properties):
        return properties[STATUS_PROPERTY]['status']['name']

    @staticmethod
    def page(page_id, title, status):
        return {'object': 'page', 'id': page_id, 'url': 'https://www.notion.so/' + page_id.replace('-', ''),
                'parent': {'type': 'data_source_id', 'data_source_id': DATA_SOURCE_ID,
                           'database_id': DATABASE_ID},
                'properties': {TITLE_PROPERTY: {'id': 'title', 'type': 'title',
                                                 'title': [{'type': 'text', 'plain_text': title,
                                                            'text': {'content': title}}]},
                               STATUS_PROPERTY: {'id': 'status', 'type': 'status', 'status': {'name': status}}}}

    def connect_notion(self):
        self.request('POST', '/integrations/notion/connect', json={'idempotency_key': str(uuid4())})
        account = f'ca_fixture{self.account_number}'
        self.accounts[account]['status'] = 'ACTIVE'
        return account

    def notion_capability(self):
        return self.request('GET', '/integrations/notion/capabilities', params={'context': access.OFFICE_CHAT})

    def approve_notion(self, run, request_id, command):
        self.native.runs[run['native_run']].update(status='waiting_for_approval', execution_generation=3,
            pending_controls=[dict(kind='approval', prompt_id=request_id, command=command, description=notion.DESCRIPTION)])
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

    def approved_tool(self, run, name, arguments, approvals):
        writes_before = self.notion_writes
        def approve(request_id, command, description=None):
            approvals.append((request_id, command, description))
            self.assertEqual(self.notion_writes, writes_before)
            self.approve_notion(run, request_id, command)
            return True
        return self.hermes_tool(run, approve, arguments, name)

    @staticmethod
    def create_args(title='Criar proposta', status='A fazer'):
        return {'database_id': DATABASE_ID, 'data_source_id': DATA_SOURCE_ID, 'title_property': TITLE_PROPERTY,
                'status_property': STATUS_PROPERTY, 'title': title, 'status': status}

    @staticmethod
    def update_args(status='Concluída'):
        return {'database_id': DATABASE_ID, 'data_source_id': DATA_SOURCE_ID, 'page_id': PAGE_ID,
                'title_property': TITLE_PROPERTY, 'status_property': STATUS_PROPERTY, 'status': status}

    def test_create_update_confirm_readback_and_repeat(self):
        run = self.turn()
        capability = self.notion_capability()
        writes = [item for item in capability['actions'] if item['id'] in (CREATE, UPDATE)]
        self.assertEqual([item['id'] for item in writes], [CREATE, UPDATE])
        self.assertTrue(all(item['requires_confirmation'] for item in writes))
        self.assertTrue({CREATE, UPDATE} <= set(self.tools_list(run)))

        found = self.hermes_tool(run, lambda *_: self.fail('a busca não pede confirmação'),
                                 {'consulta': 'Projetos'}, 'notion_search_pages')
        self.assertEqual(found['results'][0]['id'], DATA_SOURCE_ID)
        source = self.hermes_tool(run, lambda *_: self.fail('a leitura não pede confirmação'),
                                  {'data_source_id': DATA_SOURCE_ID}, READ_SOURCE)
        self.assertEqual(source['id'], DATA_SOURCE_ID)
        self.assertEqual(source['database_id'], DATABASE_ID)
        self.assertEqual(source['title_properties'], [TITLE_PROPERTY])
        status = next(item for item in source['status_properties'] if item['name'] == STATUS_PROPERTY)
        self.assertIn('A fazer', status['options'])

        approvals = []
        created = self.approved_tool(run, CREATE, self.create_args(), approvals)
        self.assertEqual(created['id'], PAGE_ID)
        self.assertEqual(created['title'], 'Criar proposta')
        self.assertEqual(created['status'], 'A fazer')
        self.assertEqual(created['data_source_id'], DATA_SOURCE_ID)
        self.assertTrue(created['url'].endswith(PAGE_ID.replace('-', '')))
        self.assertEqual(self.notion_writes, 1)
        self.assertIn(DATABASE_NAME, approvals[0][1])

        updated = self.approved_tool(run, UPDATE, self.update_args(), [])
        self.assertEqual(updated['id'], PAGE_ID)
        self.assertEqual(updated['status'], 'Concluída')
        self.assertEqual(updated['data_source_id'], DATA_SOURCE_ID)
        self.assertEqual(self.notion_writes, 2)

        args = self.update_args('A fazer')
        prepared = self.tools.request(access.PREPARE_OPERATION, None, None, session_id=run['native_session'],
                                      profile_id=PROFILE, tool_name=UPDATE, arguments=args)
        self.assertEqual(json.loads(prepared['sender'])['data_source_id'], DATA_SOURCE_ID)
        request_id = str(uuid4())
        self.approve_notion(run, request_id,
                            notion.confirmation_text(prepared['sender'], prepared['account_ref'], UPDATE, args))
        kwargs = dict(session_id=run['native_session'], profile_id=PROFILE, tool_name=UPDATE, arguments=args,
                      account_ref=prepared['account_ref'], sender=prepared['sender'], request_id=request_id)
        first = self.tools.request(access.WRITE_OPERATION, None, None, **kwargs)
        self.assertEqual(self.tools.request(access.WRITE_OPERATION, None, None, **kwargs), first)
        self.assertEqual(self.notion_writes, 3)

    def test_revocation_between_confirmation_and_write_blocks_notion(self):
        run = self.turn()
        def revoke(request_id, command, description=None):
            self.accounts[self.notion_account]['status'] = 'REVOKED'
            self.approve_notion(run, request_id, command)
            return True
        result = self.hermes_tool(run, revoke, self.create_args('Não criar'), CREATE)
        self.assertIn('permissões', result['error'])
        self.assertEqual(self.notion_writes, 0)
        self.assertEqual(self.notion_capability()['actions'], [])
        self.assertNotIn(CREATE, self.tools_list(run))

    def test_disallowed_data_source_and_other_profile_are_never_authorized(self):
        run = self.turn()
        blocked = self.create_args('Bloqueada') | {'data_source_id': '44444444-4444-4444-4444-444444444444'}
        with self.assertRaises(BrokerError) as disallowed:
            self.tools.request(access.PREPARE_OPERATION, None, None, session_id=run['native_session'],
                profile_id=PROFILE, tool_name=CREATE, arguments=blocked)
        self.assertEqual(disallowed.exception.code, 'integration_access_denied')
        with self.assertRaises(BrokerError) as profile:
            self.tools.request(access.PREPARE_OPERATION, None, None, session_id=run['native_session'],
                profile_id='default', tool_name=CREATE, arguments=self.create_args('Bloqueada'))
        self.assertEqual(profile.exception.code, 'not_found')

    def test_lost_readback_stays_uncertain_on_replay(self):
        run = self.turn()
        args = self.create_args('Resultado incerto')
        prepared = self.tools.request(access.PREPARE_OPERATION, None, None, session_id=run['native_session'],
                                      profile_id=PROFILE, tool_name=CREATE, arguments=args)
        key = str(uuid4())
        self.approve_notion(run, key, notion.confirmation_text(prepared['sender'], prepared['account_ref'], CREATE, args))
        kwargs = dict(session_id=run['native_session'], profile_id=PROFILE, tool_name=CREATE, arguments=args,
                      account_ref=prepared['account_ref'], sender=prepared['sender'], request_id=key)
        self.fail_readback = True
        for _ in range(2):
            with self.assertRaises(BrokerError) as raised:
                self.tools.request(access.WRITE_OPERATION, None, None, **kwargs)
            self.assertEqual(raised.exception.code, 'integration_execution_uncertain')
        self.assertEqual(self.notion_writes, 1)
