import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock
from uuid import uuid4

import httpx

from backend.google_calendar_read import ENDPOINT, TOOLKIT
from backend.office_actions import OfficeActions
from backend.office_calendar_tool import OfficeCalendarTool
from backend.operations import BrokerError
from backend.tenant_integrations import ComposioConnectStore
from backend.tenant_integration_broker import IntegrationBroker


ORG, AGENT, ACTOR, OTHER = (str(uuid4()) for _ in range(4))
SCOPE = (ORG, AGENT, 'default')
AUTH_CONFIG = 'ac_fixture'
ACCOUNT = 'ca_calendar'


class CalendarBrokerTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name)
        self.requests = []
        self.account = {'id': ACCOUNT, 'status': 'ACTIVE', 'auth_config': {'id': AUTH_CONFIG},
                        'toolkit': {'slug': TOOLKIT}}
        self.google = {'status': 200, 'data': {'items': [
            {'summary': 'Planejamento', 'start': {'dateTime': '2026-11-23T12:00:00Z'},
             'end': {'dateTime': '2026-11-23T13:00:00Z'}, 'description': 'PRIVATE_PAYLOAD'},
            {'start': {'date': '2026-11-23'}, 'end': {'date': '2026-11-24'}},
        ]}}
        self.store = ComposioConnectStore(self.path / 'composio.sqlite', SCOPE, api_key='fixture',
                                          auth_configs={TOOLKIT: AUTH_CONFIG},
                                          transport=httpx.MockTransport(self.provider))
        self.addCleanup(self.store.close)
        self.account['user_id'] = self.store.user_id
        self.store.db.execute('INSERT INTO composio_connections VALUES(?,?,?,?,NULL,NULL)',
                              (self.store.scope_key, TOOLKIT, ACCOUNT, AUTH_CONFIG))
        self.store.db.execute('INSERT INTO composio_consent_actors VALUES(?,?,?,?)',
                              (self.store.scope_key, TOOLKIT, ACCOUNT, ACTOR))
        self.broker = IntegrationBroker(dict(organization_id=ORG, agent_id=AGENT), self.path / 'broker.sqlite',
                                        bridge=None, composio=self.store)
        self.addCleanup(self.broker.db.close)

    def provider(self, request):
        self.requests.append(request)
        if request.method == 'GET' and request.url.path == '/api/v3.1/connected_accounts/' + ACCOUNT:
            return httpx.Response(200, json=self.account)
        if request.method == 'POST' and request.url.path == '/api/v3.1/tools/execute/proxy':
            return httpx.Response(200, json=self.google)
        raise AssertionError('Unexpected upstream operation')

    def list_events(self, actor_id=ACTOR, arguments=None, profile_id='default'):
        return self.broker.request('calendar_events', ORG, AGENT, actor_id=actor_id, profile_id=profile_id,
                                   arguments={'data': '2026-11-23'} if arguments is None else arguments)

    def test_existing_consent_reads_only_primary_events_and_projects_fields(self):
        result = self.list_events()
        call = json.loads(self.requests[-1].content)
        self.assertEqual((call['endpoint'], call['method'], call['connected_account_id'], call['user_id']),
                         (ENDPOINT, 'GET', ACCOUNT, self.store.user_id))
        query = {param['name']: param['value'] for param in call['parameters']}
        self.assertEqual((query['timeMin'], query['timeMax']),
                         ('2026-11-23T00:00:00-03:00', '2026-11-24T00:00:00-03:00'))
        self.assertEqual(result['events'][0]['start'], '2026-11-23T09:00:00-03:00')
        self.assertEqual(result['events'][1]['end_exclusive'], '2026-11-24')
        self.assertNotIn('PRIVATE_PAYLOAD', json.dumps(result))

    def test_another_actor_or_profile_cannot_read_or_probe_the_account(self):
        for actor, profile in ((OTHER, 'default'), (ACTOR, 'other')):
            with self.assertRaises(BrokerError):
                self.list_events(actor, profile_id=profile)
        self.assertFalse(self.broker.request('calendar_access', ORG, AGENT, actor_id=OTHER)['available'])
        self.store.db.execute('DELETE FROM composio_consent_actors')
        with self.assertRaises(BrokerError):
            self.list_events()
        self.assertFalse(self.requests)

    def test_rejects_unbound_or_revoked_account_and_untrusted_parameters(self):
        self.account['user_id'] = 'another-connected-user'
        with self.assertRaises(BrokerError):
            self.list_events()
        self.assertEqual(len(self.requests), 1)
        self.account.update(user_id=self.store.user_id, status='REVOKED')
        with self.assertRaises(BrokerError):
            self.list_events()
        self.account['status'] = 'ACTIVE'
        for args in ({'data': '2026-11-23', 'calendar_id': 'someone_else'},
                     {'data': '2026-11-23', 'data_final': '2027-11-23'}):
            with self.assertRaises(BrokerError):
                self.list_events(arguments=args)
        self.assertTrue(all(request.method == 'GET' for request in self.requests))

    def test_google_rejection_is_distinct_from_empty_agenda(self):
        self.google = {'status': 403, 'data': {'private': 'FORBIDDEN_TEXT'}}
        with self.assertRaises(BrokerError) as raised:
            self.list_events()
        self.assertEqual(raised.exception.code, 'calendar_authorization_required')
        self.google = {'status': 200, 'data': {'items': [], 'nextPageToken': 'private-page'}}
        result = self.list_events()
        self.assertTrue(result['truncated'])
        self.assertEqual(result['events'], [])
        self.assertNotIn('private-page', json.dumps(result))


class CalendarOfficeTests(unittest.TestCase):
    def test_resolves_only_private_chat_runs_and_uses_the_recorded_actor(self):
        with TemporaryDirectory() as directory:
            database = str(Path(directory) / 'office.sqlite')
            office = OfficeActions({'bindings': [dict(organization_id=ORG, agent_id=AGENT,
                                                       profiles=['default', 'alternate'])]}, database, native=Mock())
            self.addCleanup(office.db.close)
            calendar = Mock(scope=SCOPE)
            calendar.available.side_effect = lambda actor: actor == ACTOR
            calendar.events.return_value = {'events': []}
            tool = OfficeCalendarTool(calendar, database)
            for actor, kind, profile, purpose, allowed in (
                (ACTOR, 'chat', 'default', 'panel_assistant', False),
                (ACTOR, 'chat', 'default', None, True),
                (OTHER, 'chat', 'default', None, False),
                (ACTOR, 'chat', 'alternate', None, False),
                (ACTOR, 'chat', 'default', 'agent_setup', False),
                (ACTOR, 'task', 'default', None, False),
            ):
                with self.subTest(actor=actor, kind=kind, profile=profile, purpose=purpose):
                    body = {'kind': kind, 'profile_ids': [profile], 'message': 'Agenda amanhã?',
                            'idempotency_key': str(uuid4())}
                    if purpose:
                        body['purpose'] = purpose
                    conversation = office.create((ORG, AGENT, actor), body)['conversation_id']
                    session = office.db.execute('SELECT native_session FROM office_runs WHERE conversation=?',
                                               (conversation,)).fetchone()[0]
                    self.assertFalse(tool.available(session))
                    office.db.execute('UPDATE office_runs SET attempts=1 WHERE conversation=?', (conversation,))
                    self.assertEqual(tool.available(session), allowed)
                    if allowed:
                        result = tool.events(session, {'data': 'amanhã'})
                        self.assertEqual(result, {'events': []})
                        calendar.events.assert_called_with(ACTOR, {'data': 'amanhã'})
                    office.db.execute("UPDATE office_runs SET status='completed' WHERE conversation=?", (conversation,))
                    self.assertIsNone(tool.actor(session))
