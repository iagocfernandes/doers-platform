"""Exercise the assembled panel, OAuth and MCP across the tenant boundary."""
import base64
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.platform import HermesBindings, Settings, SupabaseGateway
from backend.test_platform import AGENT_A, AGENT_B, ORG_A, USER_A, KEY

ORIGIN = 'https://panel.example'
CALLBACK = 'http://127.0.0.1:5008/callback'


class AssistantConnectionsTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        socket = '/run/test-container/control/broker.sock'
        settings = Settings(mode='supabase', supabase_url='https://test.supabase.co',
                            supabase_key=KEY, allowed_hosts=('panel.example',))
        self.fingerprint = None
        self.role = 'owner'
        self.parents = [dict(id=parent, organization_id=ORG_A, name='Steve', role='Assistant', status='active')
                        for parent in (AGENT_A, AGENT_B)]
        def upstream(req):
            if req.url.path.endswith('/assistant_lookup_directory'):
                self.assertNotIn('authorization', req.headers)
                data = json.loads(req.content)
                self.assertEqual((data['actor'],data['target_org']), (USER_A, ORG_A))
                self.assertEqual(hashlib.sha256(data['proof'].encode()).hexdigest(), self.fingerprint)
                return httpx.Response(200, content=json.dumps(dict(role=self.role, agents=self.parents) if self.role else None))
            self.assertEqual(req.headers['authorization'], 'Bearer fixture')
            if req.url.path.endswith('/assistant_bind_directory'):
                self.fingerprint = json.loads(req.content)['fingerprint']
                return httpx.Response(200, json=True)
            if req.url.path.endswith('/user'):
                return httpx.Response(200, json={'id': USER_A})
            if req.url.path.endswith('/memberships'):
                return httpx.Response(200, json=[{'organization_id': ORG_A, 'role': self.role}])
            if req.url.path.endswith('/agents'):
                return httpx.Response(200, json=self.parents)
            raise AssertionError(req.url.path)
        bindings = HermesBindings(entries=[{'organization_id': ORG_A, 'agent_id': AGENT_A, 'broker_socket': socket},
                                           {'organization_id': ORG_A, 'agent_id': AGENT_B, 'broker_socket': '/run/legacy.sock'}])
        test = self
        class Broker:
            def request(self, name, org, parent, **kwargs):
                test.assertEqual((org, parent, name), (ORG_A, AGENT_A, 'profiles_list'))
                return {'profiles': [{'id': 'default', 'name': 'Steve', 'role':'Operador', 'department':'',
                                      'visible':True, 'available':True}]}
        env = dict(DOERS_ASSISTANT_PUBLIC_ORIGIN=ORIGIN, DOERS_ASSISTANT_DB=str(Path(folder.name)/'db'),
                   DOERS_ASSISTANT_CONTAINER_BINDINGS=ORG_A+'/'+AGENT_A+'='+socket)
        with patch.dict(os.environ, env):
            self.client = TestClient(create_app(settings=settings, gateway=SupabaseGateway(settings,httpx.MockTransport(upstream)),
                                                bindings=bindings, operations=Broker()), base_url=ORIGIN)
        self.addCleanup(self.client.close)
        self.panel = {'Authorization':'Bearer fixture', 'Origin':ORIGIN, 'X-Doers-Client':'panel'}


    def test_public_openapi_has_seven_operations_oauth_and_unbound_target_schemas(self):
        # The real public route must work before consent and with no WhatsApp binding.
        response = self.client.get('/assistant/v1/openapi.json')
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertEqual(data['openapi'], '3.1.0')
        operations = [operation for path in data['paths'].values() for operation in path.values()]
        self.assertEqual({op['operationId'] for op in operations}, {
            'doers_list_agents', 'doers_read_agent', 'doers_customize_agent', 'doers_list_routines',
            'doers_update_routine', 'doers_read_whatsapp_access', 'doers_update_whatsapp_access'})
        self.assertEqual(len(operations), 7)
        oauth = data['components']['securitySchemes']['doersOAuth']
        self.assertEqual(oauth['type'], 'oauth2')
        flow = oauth['flows']['authorizationCode']
        self.assertEqual(flow['authorizationUrl'], ORIGIN + '/oauth/authorize')
        self.assertEqual(flow['tokenUrl'], ORIGIN + '/oauth/token')
        self.assertEqual(set(flow['scopes']), {'agents:read', 'agents:write'})
        for operation in operations:
            self.assertIn('doersOAuth', operation['security'][0])
            for parameter in operation['parameters']:
                self.assertEqual(parameter['in'], 'path')
                self.assertNotIn('enum', parameter['schema'])
                self.assertNotIn('example', parameter['schema'])
                if parameter['name'] == 'agent_id':
                    self.assertEqual(parameter['schema'], {'type': 'string', 'format': 'uuid'})
        self.assertNotIn(AGENT_A, response.text)
        self.assertNotIn(AGENT_B, response.text)
        self.assertNotIn(ORG_A, response.text)
        # A scoped MCP catalog must not contaminate later public schema generation.
        from backend.assistant_mcp import tools_for
        tools = tools_for({'grant': {'scopes': ['agents:read', 'agents:write']}, 'role': 'owner', 'whatsapp_agents': {AGENT_A}})
        whatsapp = next(t for t in tools if t['name'] == 'doers_read_whatsapp_access')
        self.assertEqual(whatsapp['inputSchema']['properties']['agent_id']['enum'], [AGENT_A])
        self.assertEqual(self.client.get('/assistant/v1/openapi.json').json(), data)

    def test_consent_external_use_and_revocation(self):
        c = self.client
        targets = c.get('/api/assistant-connections/targets', params={'organization_id':ORG_A}, headers=self.panel)
        self.assertEqual(targets.json()['agents'], [{'agent_id':AGENT_A,'profile_id':'default','name':'Steve'}])
        self.assertEqual(targets.json()['pending_containers'], [{'agent_id': AGENT_B, 'name': 'Steve'}])
        verifier = 'A' * 64
        client_id = c.post('/oauth/register',json={'client_name':'Codex','redirect_uris':[CALLBACK]}).json()['client_id']
        auth = c.get('/oauth/authorize',params=dict(client_id=client_id, redirect_uri=CALLBACK, response_type='code',
            state='opaque', scope='agents:read agents:write', code_challenge_method='S256',
            code_challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip('=')),
            follow_redirects=False)
        pending = parse_qs(urlsplit(auth.headers['location']).fragment.split('?',1)[1])['request_id'][0]
        form = dict(request_id=pending, organization_id=ORG_A, approved=True, profiles=None, scopes=['agents:read'])
        self.assertEqual(c.post('/api/assistant-connections/consent', json=form,
                                headers={**self.panel,'Origin':'https://other.example'}).status_code,403)
        fixed = dict(form,profiles=[{'agent_id':AGENT_B,'profile_id':'default'}])
        self.assertEqual(c.post('/api/assistant-connections/consent',json=fixed,headers=self.panel).status_code,403)
        consent = c.post('/api/assistant-connections/consent',json=form,headers=self.panel)
        self.assertEqual(consent.status_code,200,consent.text)
        code = parse_qs(urlsplit(consent.json()['redirect_uri']).query)['code'][0]
        token = c.post('/oauth/token',data=dict(client_id=client_id,grant_type='authorization_code',
            code=code,code_verifier=verifier,redirect_uri=CALLBACK)).json()['access_token']
        bearer = {'Authorization':'Bearer '+token,'Accept':'application/json, text/event-stream'}
        rpc = dict(jsonrpc='2.0',id=1,method='tools/call',params={'name':'doers_list_agents','arguments':{}})
        response = c.post('/mcp',json=rpc,headers=bearer)
        self.assertEqual(response.status_code,200,response.text)
        self.assertIn(AGENT_A,response.text)
        self.assertNotIn(AGENT_B,response.text)
        self.assertFalse(response.json()['result']['structuredContent']['agents'][0]['whatsapp_available'])
        tools = c.post('/mcp', json=dict(jsonrpc='2.0', id=2, method='tools/list'), headers=bearer)
        self.assertFalse(any('whatsapp' in tool['name'] for tool in tools.json()['result']['tools']))
        unavailable = c.post('/mcp', json=dict(jsonrpc='2.0', id=3, method='tools/call',
            params={'name': 'doers_read_whatsapp_access', 'arguments': {'agent_id': AGENT_A, 'profile_id': 'default'}}), headers=bearer)
        self.assertTrue(unavailable.json()['result']['isError'])
        self.assertIn('policy_runtime_pending', unavailable.text)
        self.role = None
        self.assertEqual(c.get('/assistant/v1/agents',headers=bearer).status_code,403)
        self.role = 'owner'
        connection = c.get('/api/assistant-connections',params={'organization_id':ORG_A},headers=self.panel).json()['connections'][0]
        revoke = c.post('/api/assistant-connections/'+connection['id']+'/revoke',json={},headers=self.panel)
        self.assertEqual(revoke.status_code,200,revoke.text)
        self.assertEqual(c.get('/assistant/v1/agents',headers=bearer).status_code,401)
