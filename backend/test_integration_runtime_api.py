"""Full authenticated HTTP → private broker → runtime → protocol tests. No network."""
import copy
import hashlib
import base64
import json
import socket
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from backend import test_integration_configurations as config_fixture
from backend.test_integration_configurations import config, body, SCOPE, SECRET
from backend.integration_runtime import IntegrationRuntime
from backend.integration_protocols import IntegrationProtocols, Response
from backend.integration_runtime_routes import public_runtime
from backend.operations import BrokerError

REDIRECT = 'https://panel.example.com/integrations/oauth/callback'
TOKEN = 'SYNTHETIC_ACCESS_NOT_A_REAL_TOKEN'
REFRESH = 'SYNTHETIC_REFRESH_NOT_A_REAL_TOKEN'


class SyntheticTransport:
    """Deterministic in-memory provider; never opens sockets or resolves hosts."""
    def __init__(self):
        self.calls = []
        self.fail = False

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, copy.deepcopy(kwargs)))
        if self.fail:
            raise TimeoutError('synthetic provider timeout')
        def result(value, status=200):
            return Response(status, {'Content-Type': 'application/json'}, json.dumps(value).encode())
        if url == 'https://auth.example.com/token':
            form = kwargs['form_body']
            if form['grant_type'] == 'authorization_code':
                assert form['code'] == 'LOCAL_ONE_USE_CODE'
                assert len(form['code_verifier']) >= 43
                assert form['redirect_uri'] == REDIRECT
            return result(dict(access_token=TOKEN, refresh_token=REFRESH, expires_in=300, token_type='Bearer'))
        if url.startswith('https://mcp.example.com/'):
            payload = kwargs['json_body']; operation = payload['method']
            if operation == 'notifications/initialized': return result({}, 202)
            if operation == 'initialize':
                value = dict(protocolVersion=payload['params']['protocolVersion'], capabilities={'tools': {}}, serverInfo={'name':'Local fixture','version':'1'})
            elif operation == 'tools/list':
                value = {'tools': [{'name':'fixture.echo','description':'Eco fictício local', 'inputSchema': {'type':'object','properties':{'text':{'type':'string'}},'required':['text'],'additionalProperties':False}}]}
            elif operation == 'tools/call':
                value = {'content':[{'type':'text','text':payload['params']['arguments']['text']}]}
            else: raise AssertionError(operation)
            return result(dict(jsonrpc='2.0', id=payload['id'], result=value))
        assert url.startswith('https://api.example.com/'), url
        return result({'ok': True, 'method': method, 'path': urlsplit(url).path, 'data': kwargs.get('json_body'), 'authorization': TOKEN, 'nested': 'credential '+SECRET})


def enable_synthetic_runtime(fixture):
    transport = SyntheticTransport()
    fixture.broker.integration_runtime = IntegrationRuntime(fixture.store, IntegrationProtocols(transport), allowed_redirect_uris=[REDIRECT])
    return transport


class RuntimeAPI(unittest.TestCase):
    def setUp(self):
        self.fixture = config_fixture.ConfigurationAPI(); self.fixture.setUp(); self.addCleanup(self.fixture.doCleanups)
        self.transport = enable_synthetic_runtime(self.fixture)
        self.runtime = self.fixture.broker.integration_runtime
        for target in ('socket.getaddrinfo', 'socket.socket.connect'):
            patcher = patch(target, side_effect=AssertionError('External network forbidden'))
            patcher.start(); self.addCleanup(patcher.stop)
        self.client, self.headers = self.fixture.client, self.fixture.headers
        self.path, self.query = self.fixture.path, self.fixture.query

    def add(self, kind='api', auth='api_key'):
        value = config(kind, auth)
        if auth == 'oauth2': value['settings']['redirect_uri'] = REDIRECT
        if kind == 'oauth2': value['settings']['resource_url'] = 'https://api.example.com/v1'
        response = self.fixture.post(body(value)); self.assertEqual(response.status_code,200,response.text)
        return next(row for row in response.json()['configurations'] if row['kind']==kind and row['auth_type']==auth)

    def action(self, row, action, *, headers=None, key=None, **fields):
        value = dict(expected_revision=row['revision'], idempotency_key=key or str(uuid4()), **fields)
        return self.client.post(self.path+'/'+row['id']+'/'+action+self.query, json=value, headers=headers or self.headers)

    def get(self, row=None):
        path = self.path+'/'+row['id']+'/runtime' if row else self.path.removesuffix('/configurations')+'/runtime'
        return self.client.get(path+self.query,headers=self.headers)

    def verified(self, kind='api', auth='api_key'):
        row=self.add(kind,auth)
        response=self.action(row,'authorize'); self.assertEqual(response.status_code,200,response.text)
        if auth == 'oauth2': self.complete(row,response.json())
        response=self.action(row,'verify'); self.assertEqual(response.status_code,200,response.text)
        return row

    def complete(self,row,authorization):
        auth=authorization['authorization']; state=parse_qs(urlsplit(auth['url']).query)['state'][0]
        response=self.action(row,'complete-authorization',attempt_id=auth['attempt_id'],state=state,code='LOCAL_ONE_USE_CODE')
        self.assertEqual(response.status_code,200,response.text)
        return response

    def test_api_full_execution_approval_idempotency_projection_and_disconnect(self):
        row=self.add(); self.assertEqual(self.transport.calls,[])
        self.assertEqual(self.get(row).json()['connection']['state'],'configured')
        self.assertEqual(self.action(row,'verify').status_code,409)
        self.assertEqual(self.action(row,'authorize').status_code,200)
        self.assertEqual(self.transport.calls,[])
        proof=self.action(row,'verify'); self.assertEqual(proof.status_code,200,proof.text)
        self.assertEqual(proof.json()['connection']['tools'][0]['name'],'request')
        args=dict(tool_name='request',arguments={'method':'POST','path':'items','query':{'page':2},'body':{'value':'local'}},approved=False)
        self.assertEqual(self.action(row,'execute',**args).status_code,409)
        self.assertEqual(len(self.transport.calls),1)
        args['approved']=True; key=str(uuid4())
        response=self.action(row,'execute',key=key,**args)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()['execution']['status'],'completed')
        self.assertEqual(self.transport.calls[-1][1],'https://api.example.com/v1/items?page=2')
        self.assertNotIn(TOKEN,response.text);self.assertNotIn(SECRET,response.text)
        self.assertEqual(self.action(row,'execute',key=key,**args).json(),response.json())
        self.assertEqual(len(self.transport.calls),2)
        self.assertEqual(self.action(row,'disconnect').json()['connection']['state'],'disconnected')
        self.assertEqual(self.get(row).json()['connection']['tools'],[])
        self.assertEqual(self.action(row,'execute',**args).status_code,409)
        self.assertNotIn(TOKEN,'\n'.join(self.fixture.store.db.iterdump()))

    def test_oauth_pkce_actor_state_one_use_no_browser_tokens(self):
        row=self.add('oauth2','oauth2')
        auth=self.action(row,'authorize').json(); state=parse_qs(urlsplit(auth['authorization']['url']).query)['state'][0]
        self.assertEqual(self.transport.calls,[])
        self.assertEqual(self.action(row,'complete-authorization',attempt_id=auth['authorization']['attempt_id'],state='x'*43,code='LOCAL_ONE_USE_CODE').status_code,409)
        self.complete(row,auth)
        form=self.transport.calls[-1][2]['form_body']
        challenge=base64.urlsafe_b64encode(hashlib.sha256(form['code_verifier'].encode()).digest()).rstrip(b'=').decode()
        self.assertEqual(challenge,parse_qs(urlsplit(auth['authorization']['url']).query)['code_challenge'][0])
        self.assertEqual(self.action(row,'complete-authorization',attempt_id=auth['authorization']['attempt_id'],state=state,code='LOCAL_ONE_USE_CODE').status_code,409)
        self.assertEqual(self.action(row,'verify').status_code,200)
        response=self.action(row,'execute',tool_name='request',arguments={'method':'GET','path':''},approved=True)
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(self.transport.calls[-1][2]['headers']['Authorization'],'Bearer '+TOKEN)
        for value in (response.text,self.get().text,self.get(row).text,'\n'.join(self.fixture.store.db.iterdump())):
            self.assertNotIn(TOKEN,value);self.assertNotIn(REFRESH,value);self.assertNotIn(SECRET,value)

    def test_api_resource_audience_empty_scope_and_invalid_input_are_bounded(self):
        row=self.add('oauth2','oauth2')
        auth=self.action(row,'authorize').json()
        self.assertEqual(parse_qs(urlsplit(auth['authorization']['url']).query)['resource'],['https://api.example.com/v1'])
        self.complete(row,auth)
        self.assertEqual(self.transport.calls[-1][2]['form_body']['resource'],'https://api.example.com/v1')
        private=self.runtime._record(self.runtime._configuration(row['id'])[0])[1]
        original=self.runtime.protocols.oauth_token
        self.runtime.protocols.oauth_token=lambda *args,**kwargs:dict(original(*args,**kwargs),scope='')
        token=self.runtime._token(self.runtime._configuration(row['id'])[0],{'grant_type':'refresh_token','refresh_token':REFRESH,'client_id':'public-client-id'})
        self.assertEqual(token['scope'],'')
        nested={}
        for _ in range(16):nested={'child':nested}
        self.assertEqual(self.action(row,'execute',tool_name='request',arguments=nested,approved=True).status_code,400)
        self.assertEqual(self.action(row,'execute',tool_name='request',arguments={'value':'x'*4100},approved=True).status_code,400)
        # Non-finite JSON is rejected before it can reach private storage/provider code.
        payload=json.dumps(dict(expected_revision=1,idempotency_key=str(uuid4()),tool_name='request',arguments={'value':float('nan')},approved=True))
        response=self.client.post(self.path+'/'+row['id']+'/execute'+self.query,content=payload,headers=self.headers|{'Content-Type':'application/json'})
        self.assertEqual(response.status_code,400,response.text)

    def test_mcp_handshake_catalog_execution(self):
        row=self.verified('mcp','bearer')
        methods=[call[2]['json_body']['method'] for call in self.transport.calls]
        self.assertEqual(methods,['initialize','notifications/initialized','tools/list'])
        response=self.action(row,'execute',tool_name='fixture.echo',arguments={'text':'Only local data'},approved=True)
        self.assertEqual(response.status_code,200,response.text)
        self.assertIn('Only local data',response.text)
        self.assertEqual(self.transport.calls[-1][2]['json_body']['method'],'tools/call')
        self.assertNotIn(SECRET,response.text)

    def test_scopes_roles_csrf_limits_and_unknown_action_never_reach_provider(self):
        row=self.add()
        self.fixture.owner=False
        self.assertTrue(self.get(row).json()['read_only'])
        for action in ('authorize','verify','disconnect'):
            self.assertEqual(self.action(row,action).status_code,403)
        self.fixture.owner=True
        self.assertEqual(self.action(row,'authorize',headers=self.fixture.base.headers()).status_code,400)
        self.assertEqual(self.action(row,'authorize',headers=self.headers|{'Origin':'https://evil.example.com'}).status_code,403)
        base=self.path+'/'+row['id']+'/authorize'
        for query,status in [(self.query.replace('default','sales'),409),(self.query.replace(SCOPE[0],str(uuid4())),404),('',400)]:
            response=self.client.post(base+query,json={'expected_revision':1,'idempotency_key':str(uuid4())},headers=self.headers)
            self.assertEqual(response.status_code,status,response.text)
        self.assertEqual(self.action(row,'activate').status_code,405)
        self.assertEqual(self.action(row,'execute',tool_name='request',arguments={'body':'x'*5000},approved=True).status_code,400)
        self.assertEqual(self.transport.calls,[])

    def test_revision_change_and_remove_purge_authorization_catalog_and_old_verifier(self):
        row=self.verified('oauth2','oauth2')
        private_refs=set(self.fixture.vault.values)
        value=config('oauth2','oauth2');value.update(id=row['id'],name='Changed',credentials={})
        value['settings'].update(redirect_uri=REDIRECT,resource_url='https://api.example.com/v1')
        edited=self.fixture.post(body(value,1));self.assertEqual(edited.status_code,200,edited.text)
        changed=edited.json()['configurations'][0]
        self.assertEqual(self.get(changed).json()['connection']['state'],'configured')
        self.assertEqual(self.action(row,'execute',tool_name='request',arguments={'method':'GET','path':''},approved=True).status_code,409)
        self.assertEqual(self.action(changed,'verify').status_code,409)
        self.assertFalse(any(TOKEN in json.dumps(v) for k,v in self.fixture.vault.values.items() if k not in private_refs))
        removed=self.fixture.post({'expected_revision':2,'idempotency_key':str(uuid4())},'/'+row['id']+'/remove')
        self.assertEqual(removed.status_code,200,removed.text)
        self.assertEqual(self.get(row).status_code,404)

    def test_opt_in_default_and_explicit_redirect_allowlist(self):
        row=self.add('oauth2','oauth2')
        self.runtime.allowed_redirect_uris=frozenset()
        self.assertEqual(self.action(row,'authorize').status_code,409)
        self.fixture.broker.integration_runtime=None
        self.assertFalse(self.get().json()['runtime_available'])
        self.assertEqual(self.action(row,'authorize').status_code,503)
        self.assertEqual(self.transport.calls,[])

    def test_unknown_outcome_cannot_be_retried_with_new_key(self):
        row=self.verified();self.transport.fail=True
        args=dict(tool_name='request',arguments={'method':'POST','path':'items'},approved=True)
        first=self.action(row,'execute',**args)
        self.assertEqual(first.status_code,409,first.text)
        self.assertEqual(first.json()['detail']['code'],'integration_execution_uncertain')
        count=len(self.transport.calls)
        second=self.action(row,'execute',**args)
        self.assertEqual(second.status_code,409,second.text);self.assertEqual(len(self.transport.calls),count)

    def test_callback_read_only_no_exchange_and_strict_public_projection(self):
        response=self.client.get('/integrations/oauth/callback?code=LOCAL_ONLY&state=FAKE_STATE')
        self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.headers['referrer-policy'],'no-referrer')
        self.assertNotIn('LOCAL_ONLY',response.text);self.assertEqual(self.transport.calls,[])
        native=dict(zip(('organization_id','agent_id','profile_id'),SCOPE),runtime_available=True,token=SECRET,connections=[])
        self.assertNotIn(SECRET,json.dumps(public_runtime(native,SCOPE,'owner')))
        native['profile_id']='other'
        with self.assertRaises(BrokerError):public_runtime(native,SCOPE,'owner')


if __name__=='__main__': unittest.main()
