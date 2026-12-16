import json
import os
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx
from backend.guided_integration_service import GuidedIntegrationService
from backend.integration_configuration_service import IntegrationConfigurationService
from backend.office_actions import OfficeActions
from backend.office_connected_tools import OfficeConnectedTools
from backend.operations import BrokerError
from backend.tenant_integrations import utc_now
from backend.test_tenant_integrations import toolkit


class NamedIntegrationTests(unittest.TestCase):
    def test_profiles_have_distinct_accounts_and_execution_fails_closed(self):
        org, parent, actor = [str(uuid4()) for _ in range(3)]
        users = {}
        def provider(request):
            path = request.url.path
            if '/toolkits/' in path:
                return httpx.Response(200, json=toolkit())
            if path.endswith('/link'):
                account = 'ca_' + str(len(users))
                users[account] = json.loads(request.content)['user_id']
                return httpx.Response(201, json=dict(connected_account_id=account,
                    redirect_url='https://connect.composio.dev/link/fixture',
                    expires_at=(utc_now()+timedelta(minutes=10)).isoformat()))
            if '/connected_accounts/' in path:
                account = path.rsplit('/', 1)[1]
                return httpx.Response(200, json=dict(id=account, user_id=users[account],
                    auth_config={'id':'ac_fixture'}, toolkit={'slug':'gmail'}, status='ACTIVE'))
            self.assertTrue(path.endswith('/tools/execute/proxy'))
            data = json.loads(request.content)
            self.assertEqual(users[data['connected_account_id']], data['user_id'])
            box = 'Steve' if data['connected_account_id'] == 'ca_0' else 'Snoop'
            if data['endpoint'].endswith('/messages'):
                q = next(p['value'] for p in data['parameters'] if p['name']=='q')
                result = {'messages':[{'id':'m1','threadId':'t1'}]} if q.strip('"') == box else {'resultSizeEstimate':0}
            else:
                self.assertRegex(data['endpoint'], r'/messages/m1(\?|$)')
                result = dict(id='m1',threadId='t1',internalDate='1795388400000',snippet='fixture',
                              payload={'headers':[{'name':'Subject','value':box}]})
            return httpx.Response(200, json={'status':200,'data':result})
        identity = dict(organization_id=org, agent_id=parent)
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, DOERS_INTEGRATION_REGISTRY_SOCKET='/run/fixture'), patch(
                'backend.named_profile_integrations.OperationClient.request') as roster:
            roster.return_value = dict(identity, profiles=['default','sales'])
            guided = GuidedIntegrationService(dict(identity, profile_id='default', composio={'auth_configs':{'gmail':'ac_fixture'}}),
                                              Path(tmp).resolve()/'guided', api_key='fixture', transport=httpx.MockTransport(provider))
            service = IntegrationConfigurationService([dict(identity,legacy_socket='/run/fixture/broker.sock')],
                                                      Path(tmp).resolve()/'settings', legacy_client_factory=lambda _:guided)
            self.addCleanup(guided.close)
            self.addCleanup(service.close)
            for pid in ('default','sales'):
                service.request('composio_connect',org,parent,pid,actor,str(uuid4()),integration_id='gmail')
            self.assertEqual(len(set(users.values())), 2)
            database = Path(tmp) / 'office.sqlite'
            office = OfficeActions({'bindings':[dict(identity, profiles=['default', 'sales'])]}, database, native=Mock())
            self.addCleanup(office.db.close)
            office_tools = OfficeConnectedTools(database, lambda o, a: service if (o,a)==(org,parent) else None)
            for pid, own in [('default','Steve'),('sales','Snoop')]:
                chat = office.create((org,parent,actor), dict(kind='chat',profile_ids=[pid],
                                    message='Buscar e-mail de teste',idempotency_key=str(uuid4())))
                office.db.execute('UPDATE office_runs SET attempts=1 WHERE conversation=?', (chat['conversation_id'],))
                session = office.db.execute('SELECT native_session FROM office_runs WHERE conversation=?',
                                            (chat['conversation_id'],)).fetchone()[0]
                with self.assertRaises(BrokerError):
                    office_tools.request('integration_read_execute',None,None,session_id=session,
                                         profile_id='sales' if pid=='default' else 'default',
                                         tool_name='gmail_search_messages',arguments={'consulta':own})
                for query in ('Steve','Snoop'):
                    result=office_tools.request('integration_read_execute',None,None,session_id=session,profile_id=pid,
                                           tool_name='gmail_search_messages',arguments={'consulta':query})
                    self.assertEqual([r['subject'] for r in result['messages']], [own] if own == query else [])
            for profile in ('default', 'sales'):
                with self.assertRaises(BrokerError):
                    service.request('integration_read_execute',org,parent,profile,str(uuid4()),
                                    tool_name='gmail_search_messages',arguments={'consulta':'Steve'})
                with self.assertRaises(BrokerError):
                    service.request('integration_read_tools',str(uuid4()),parent,profile,actor)
            self.assertEqual(service.request('integration_configurations',org,parent,'sales',actor)['profile_id'],'sales')
            roster.return_value=dict(identity,profiles=['default'])
            with self.assertRaises(BrokerError):
                service.request('integration_read_tools',org,parent,'sales',actor)
            roster.return_value=dict(
                organization_id=actor,agent_id=parent,profiles=['default','sales'])
            with self.assertRaises(BrokerError):
                guided.request('integration_read_tools',org,parent,'sales',actor)
