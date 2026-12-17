import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import uuid4
from backend.connected_read_catalog import GUSTAVO_AGENDA_TOOL
from backend.operations import BrokerError
from backend.tenant_integration_broker import HostedIntegrationService, IntegrationBroker, ProfileInventory

class FakeBridge:
    def __init__(self): self.calls=[]
    def status(self): return dict(state='disconnected',configured=True,expires_at=None,qr_data_url=None,can_connect=True,can_disconnect=False)
    def connect(self): self.calls.append('connect')
    def disconnect(self): self.calls.append('disconnect')

class IntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.org,self.agent,self.actor=map(str,(uuid4(),uuid4(),uuid4()))
        self.binding=dict(organization_id=self.org,agent_id=self.agent)
        self.bridge=FakeBridge();self.path=Path(self.temp.name)/'audit.sqlite'
        self.broker=IntegrationBroker(self.binding,self.path,self.bridge)
        self.addCleanup(self.broker.db.close)
    def request(self,operation='integration_status',**kw):
        return self.broker.request(operation,self.org,self.agent,actor_id=self.actor,**kw)
    def test_real_state_only_and_no_credentials(self):
        result=self.request();self.assertEqual(result['integrations'][0]['state'],'disconnected')
        self.assertIsNone(result['integrations'][0]['qr_data_url'])
        self.assertEqual(self.bridge.calls,[])
    def test_cross_tenant_profile_and_extra_paths_rejected(self):
        for kw in ({'profile_id':'../default'},{'profile_id':'other'},{'home':'/etc'},{'url':'http://host'}):
            with self.assertRaises(BrokerError): self.request(**kw)
        with self.assertRaises(BrokerError): self.broker.request('integration_status',str(uuid4()),self.agent,actor_id=self.actor)
    def test_idempotence_survives_restart_and_conflicting_verb(self):
        key=str(uuid4());self.request('whatsapp_connect',idempotency_key=key)
        self.request('whatsapp_connect',idempotency_key=key)
        self.assertEqual(self.bridge.calls,['connect'])
        other=IntegrationBroker(self.binding,self.path,self.bridge)
        self.addCleanup(other.db.close)
        other.request('whatsapp_connect',self.org,self.agent,actor_id=self.actor,idempotency_key=key)
        self.assertEqual(self.bridge.calls,['connect'])
        with self.assertRaises(BrokerError) as error:self.request('whatsapp_disconnect',idempotency_key=key)
        self.assertEqual(error.exception.status,409)
    def test_failed_command_replay_keeps_error_without_reexecuting(self):
        def fail():
            self.bridge.calls.append('connect')
            raise BrokerError('integration_unavailable',503)
        self.bridge.connect=fail
        key=str(uuid4())
        for _ in range(2):
            with self.assertRaises(BrokerError) as error:
                self.request('whatsapp_connect',idempotency_key=key)
            self.assertEqual(error.exception.status,503)
            self.assertEqual(error.exception.code,'integration_unavailable')
        self.assertEqual(self.bridge.calls,['connect'])

    def test_mutations_require_actor_and_uuid(self):
        for key in (None,'test','../'):
            with self.assertRaises(BrokerError):self.request('whatsapp_connect',idempotency_key=key)

    def test_catalog_without_key_is_read_only_setup_not_fake_connection(self):
        result=self.request('integration_catalog',query='gmail',cursor=None)
        self.assertEqual(result['connection_setup']['state'],'required')
        self.assertEqual([item['id'] for item in result['items']],['gmail'])
        self.assertEqual(self.bridge.calls,[])
        with self.assertRaises(BrokerError) as error:
            self.request('composio_connect',integration_id='gmail',idempotency_key=str(uuid4()))
        self.assertEqual(error.exception.code,'integration_setup_required')

    def test_catalog_and_dynamic_connect_are_wired_after_scope_authorization(self):
        calls=[]
        class Composio:
            def catalog(self,query,cursor):
                calls.append(('catalog',query,cursor))
                return dict(items=[],next_cursor=None,connection_setup=self.setup())
            def mutate(self,*args): calls.append(args)
            def snapshot(self, actor_id=None):
                self.last_actor = actor_id
                return []
            def setup(self): return dict(configured=True,state='ready',reason_code=None)
        self.broker.composio=Composio()
        result=self.request('integration_catalog',query='issue',cursor=None)
        self.assertEqual(result['organization_id'],self.org)
        self.assertEqual(calls,[('catalog','issue',None)])
        key=str(uuid4())
        self.request('composio_connect',integration_id='linear',idempotency_key=key)
        self.assertEqual(calls[-1],('connect','linear',self.actor,key))
        self.assertEqual(self.broker.composio.last_actor, self.actor)
        before=len(calls)
        for extra in ({'profile_id':'another'},{'query':'x','url':'https://evil'}, {'idempotency_key':key}):
            with self.assertRaises(BrokerError):self.request('integration_catalog',**extra)
        self.assertEqual(len(calls),before)

    def test_oauth_notice_operations_require_the_private_pilot_and_default_profile(self):
        other = str(uuid4())
        binding = dict(self.binding, whatsapp_shared_agent_access=True,
                       whatsapp_additional_account_people=[self.actor, other],
                       whatsapp_oauth_notice_people=[self.actor])
        inventory = ProfileInventory((self.org, self.agent), ['default', 'sales'])
        service = HostedIntegrationService(binding, self.path, self.path.with_name('composio.sqlite'),
                                           self.bridge, inventory, api_key='FAKE_TEST_KEY')
        self.addCleanup(service.close)

        def request(operation, actor=None, **kwargs):
            return service.request(operation, self.org, self.agent, actor_id=actor or self.actor, **kwargs)

        listing, status = 'whatsapp_oauth_notice_rows', 'whatsapp_oauth_notice_status'
        self.assertEqual(request(listing), {'accounts': []})
        notice = dict(toolkit='notion', alias='empresa', notice_id='a' * 64)
        self.assertEqual(request(status, **notice), dict(notice, state='not_found', name='Notion'))
        for operation, args, code in (
                (listing, {'actor': other}, 'policy_access_denied'),
                (status, dict(notice, actor=other), 'policy_access_denied'),
                (listing, {'profile_id': 'sales'}, 'not_found'),
                (listing, {'toolkit': 'notion'}, 'invalid_change'),
                (listing, {'idempotency_key': str(uuid4())}, 'invalid_change'),
                (status, dict(notice, url='https://example.org/'), 'invalid_change'),
                (status, dict(notice, notice_id='b'), 'invalid_change'),
                (status, dict(notice, alias='../empresa'), 'invalid_change')):
            with self.subTest(operation=operation, args=args), self.assertRaises(BrokerError) as error:
                request(operation, **args)
            self.assertEqual(error.exception.code, code)
        wrong_binding = dict(binding, whatsapp_additional_account_people=[other])
        with self.assertRaises(ValueError):
            IntegrationBroker(wrong_binding, self.path, self.bridge)

    def test_agenda_read_requires_the_bound_actor_on_the_private_channel(self):
        other = str(uuid4())
        composio = Mock(spec=['read_tools', 'read_execute'])
        agenda = GUSTAVO_AGENDA_TOOL
        due = 'clickup_list_due_list_tasks'
        composio.read_tools.side_effect = lambda *args, **kwargs: {'tools': [agenda, due]}
        composio.read_execute.return_value = {'appointments': []}
        listing, execute = 'whatsapp_agent_read_tools', 'whatsapp_agent_read_execute'
        binding = dict(self.binding, whatsapp_shared_agent_access=True, whatsapp_agenda_read_pilot_person=self.actor)
        self.broker = IntegrationBroker(binding, self.path, self.bridge, composio)
        self.addCleanup(self.broker.db.close)
        args = dict(tool_name=agenda, arguments={})

        self.assertEqual(self.request(listing), {'tools': [due]})
        with self.assertRaises(BrokerError) as denied:
            self.request(execute, **args)
        self.assertEqual(denied.exception.code, 'policy_access_denied')
        with patch('backend.connected_read_catalog.GUSTAVO_ORG', self.org):
            self.assertEqual(self.request(listing), {'tools': [agenda, due]})
            self.assertEqual(self.broker.request(listing, self.org, self.agent, actor_id=other), {'tools': [due]})
            self.assertEqual(self.request('integration_read_tools'), {'tools': [due]})
            for operation, actor in ((execute, other), ('integration_read_execute', self.actor)):
                with self.assertRaises(BrokerError) as denied:
                    self.broker.request(operation, self.org, self.agent, actor_id=actor, **args)
                self.assertEqual(denied.exception.code, 'policy_access_denied')
            with self.assertRaises(BrokerError):
                self.request(execute, profile_id='sales', **args)
            composio.read_execute.assert_not_called()
            self.assertEqual(self.request(execute, **args), {'appointments': []})
        composio.read_execute.assert_called_once_with(self.actor, agenda, {}, shared=True)

    def test_active_integrations_require_shared_default_and_additional_account_access(self):
        operation = 'whatsapp_active_integrations'
        binding = dict(self.binding, whatsapp_shared_agent_access=True,
                       whatsapp_additional_account_people=[self.actor])
        inventory = ProfileInventory((self.org, self.agent), ['default', 'sales'])
        service = HostedIntegrationService(binding, self.path, self.path.with_name('composio.sqlite'),
                                           self.bridge, inventory, api_key='FAKE_TEST_KEY')
        self.addCleanup(service.close)
        self.assertEqual(service.request(operation, self.org, self.agent, actor_id=self.actor),
                         {'complete': True, 'integrations': []})
        for args, code in (
                ({'actor_id': str(uuid4())}, 'policy_access_denied'),
                ({'profile_id': 'sales'}, 'not_found'),
                ({'toolkit': 'gmail'}, 'invalid_change'),
                ({'idempotency_key': str(uuid4())}, 'invalid_change')):
            with self.subTest(args=args), self.assertRaises(BrokerError) as error:
                service.request(operation, self.org, self.agent, **({'actor_id': self.actor} | args))
            self.assertEqual(error.exception.code, code)
        isolated = IntegrationBroker(dict(binding, whatsapp_shared_agent_access=False), self.path,
                                     self.bridge, service.composio)
        self.addCleanup(isolated.db.close)
        with self.assertRaises(BrokerError) as error:
            isolated.request(operation, self.org, self.agent, actor_id=self.actor)
        self.assertEqual(error.exception.code, 'not_found')

class BridgeStateTests(unittest.TestCase):
    def test_stale_connected_event_cannot_report_connected(self):
        from backend.tenant_integration_broker import WhatsAppBridge
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as temp:
            bridge=WhatsAppBridge(temp,temp,'node')
            bridge.state='connected';bridge.process=Mock();bridge.process.poll.return_value=None
            bridge._health=lambda:None
            self.assertEqual(bridge.status()['state'],'disconnected')
    def test_real_health_enables_channel_and_disconnect_requires_revocation(self):
        from backend.tenant_integration_broker import WhatsAppBridge
        from unittest.mock import Mock,patch
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp).resolve();(root/'config.yaml').write_text(json.dumps({'platforms':{'whatsapp':{'enabled':False}}}))
            bridge=WhatsAppBridge(root,root,'node');bridge._private_environment=lambda:{};bridge._health=lambda:'connected'
            bridge.session.mkdir(parents=True)
            credentials = bridge.session / 'creds.json'
            credentials.write_text(json.dumps({'me': {'id': '12025550123:4@s.whatsapp.net'},
                                               'registered': False, 'privateKey': 'SYNTHETIC_SECRET'}))
            credentials.chmod(0o600)
            from unittest.mock import patch
            with patch.object(bridge, '_gateway_serving', return_value=False):
                self.assertEqual(bridge.status()['state'], 'disconnected')
                self.assertFalse((root / 'doers-gateway-reload').exists())
                bridge.connect()
                self.assertEqual(bridge.status()['state'], 'connecting')
            bridge._gateway_serving=lambda: True
            status = bridge.status()
            self.assertEqual(status['state'], 'connected')
            self.assertEqual(status['connected_number'], '+12025550123')
            self.assertNotIn('SYNTHETIC_SECRET', json.dumps(status))
            credentials.write_text(json.dumps({'me': {'id': '12025550123:4@lid'}}))
            self.assertIsNone(bridge.status()['connected_number'])
            credentials.unlink()
            credentials.symlink_to(root / 'config.yaml')
            self.assertIsNone(bridge.status()['connected_number'])
            self.assertTrue(json.loads((root/'config.yaml').read_text())['platforms']['whatsapp']['enabled'])
            self.assertTrue((root/'doers-gateway-reload').exists())
            conn=Mock();response=conn.getresponse.return_value;response.status=200
            response.read.return_value=b'{"status":"disconnected"}'
            with patch('backend.tenant_integration_broker.http.client.HTTPConnection',return_value=conn):
                with self.assertRaises(BrokerError):bridge.disconnect()
            self.assertFalse(json.loads((root/'config.yaml').read_text())['platforms']['whatsapp']['enabled'])

    def test_scan_enables_without_browser_poll_and_survives_broker_restart(self):
        from backend.tenant_integration_broker import WhatsAppBridge
        from unittest.mock import Mock
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            (root / 'config.yaml').write_text('{}')
            bridge = WhatsAppBridge(root, root, 'node')
            bridge._private_environment = lambda: {}
            bridge._health = lambda: 'connected'
            bridge.activation_file.touch(mode=0o600)
            bridge.process = Mock(stdout=['{"event":"connected"}'])
            bridge._events(bridge.process)
            self.assertTrue(bridge._config()['platforms']['whatsapp']['enabled'])
            self.assertFalse(bridge.activation_file.exists())
            bridge._channel(False)
            bridge.activation_file.touch(mode=0o600)
            bridge.session.mkdir(parents=True)
            path = bridge.session / 'creds.json'
            path.write_text(json.dumps({'me': {'id': '12025550123:4@s.whatsapp.net'}}))
            path.chmod(0o600)
            recovered = WhatsAppBridge(root, root, 'node')
            recovered._private_environment = lambda: {}
            recovered.resume_activation()
            self.assertTrue(recovered._config()['platforms']['whatsapp']['enabled'])
            self.assertFalse(recovered.activation_file.exists())

    def test_connected_requires_the_gateway_started_for_this_generation(self):
        import sys
        from types import ModuleType
        from unittest.mock import patch
        from backend.tenant_integration_broker import WhatsAppBridge, stamp
        # A fixed fake PID: inside the CI container the test process itself is PID 1,
        # which the bridge rightly refuses as a gateway.
        pid = 4242
        with tempfile.TemporaryDirectory() as tmp, patch('backend.tenant_integration_broker.os.kill'):
            home = Path(tmp)
            bridge = WhatsAppBridge(home, home, 'node')
            state = dict(gateway_state='running', platforms={'whatsapp': {'state':'connected'}},
                         updated_at=stamp(), pid=pid, hermes_home=tmp)
            module = ModuleType('gateway.status')
            module.read_runtime_status = lambda path: state if path == home/'gateway_state.json' else None
            with patch.dict(sys.modules, {'gateway.status': module}):
                (home/'doers-gateway-reload').write_text('new-generation')
                ack = home/'doers-gateway-applied'
                ack.write_text(json.dumps({'pid': pid, 'generation':'old-generation'}))
                self.assertFalse(bridge._gateway_serving())
                ack.write_text(json.dumps({'pid': pid, 'generation':'new-generation'}))
                self.assertTrue(bridge._gateway_serving())
                state['updated_at'] = stamp(1)
                self.assertFalse(bridge._gateway_serving())

    def test_native_yaml_after_profile_edit(self):
        try: import hermes_yaml
        except ImportError: self.skipTest('Hermes native YAML is installed in the runtime image')
        from backend.tenant_integration_broker import WhatsAppBridge
        with tempfile.TemporaryDirectory() as temp:
            root=Path(temp)
            (root/'config.yaml').write_text('platforms:\n  whatsapp:\n    enabled: false\nmodel:\n  provider: openrouter\n')
            bridge=WhatsAppBridge(root,root,'node');bridge._private_environment=lambda:{};bridge._channel(True)
            config=json.loads((root/'config.yaml').read_text())
            self.assertTrue(config['platforms']['whatsapp']['enabled'])
            self.assertEqual(config['model']['provider'],'openrouter')
