import copy
import unittest
from uuid import uuid4
from fastapi import FastAPI
from fastapi.testclient import TestClient
from backend.operations import BrokerError
from backend.platform import HermesBindings, failure
from backend.whatsapp_access_routes import register_whatsapp_access_routes
from backend.test_platform import ORG_A, ORG_B, AGENT_A, AGENT_B


def snapshot():
    return {'organization_id': ORG_A, 'agent_id': AGENT_A, 'profile_id': 'steve', 'revision': '1',
        'policy': {'schema_version': 1, 'enabled': True, 'public_chat': True, 'people': [], 'groups': []},
        'people_catalog': [{'id': 'person', 'name': 'Nome', 'label': 'observado', 'private': 'SECRET'}],
        'groups_catalog': [], 'resources_catalog': [],
        'capabilities': {'runtime_ready': True, 'managed': True, 'can_edit': True, 'hot_reload': True, 'supported_actions': []},
        'observed_at': '2026-01-01T00:00:00Z', 'private': 'SECRET'}

class RouteTests(unittest.TestCase):
    def setUp(self):
        self.role='owner'; self.calls=[]; self.result=snapshot(); self.error=None
        outer=self
        class Client:
            def request(self, operation, org, agent, **kw):
                outer.calls.append((operation, org, agent, kw))
                if outer.error: raise BrokerError(outer.error, 409)
                return copy.deepcopy(outer.result)
        class Bindings:
            def whatsapp_access_client(self, org, agent): return Client()
        def context(request, org, agent, mutate=False):
            if org != ORG_A or agent != AGENT_A: raise failure(404, 'not_found', 'Não encontrado')
            return {'id': 'trusted-user'}, 'token', org, agent
        app=FastAPI(); register_whatsapp_access_routes(app, agent_context=context, member_role=lambda *a:self.role, bindings=Bindings())
        self.client=TestClient(app, base_url='http://testserver'); self.url=f'/api/agents/{AGENT_A}/whatsapp/access?organization_id={ORG_A}&profile_id=steve'
        self.headers={'X-Doers-Client':'panel', 'Origin':'http://testserver'}
        self.body={'revision':'1', 'idempotency_key':str(uuid4()), 'policy':snapshot()['policy']}
    def tearDown(self): self.client.close()
    def test_scope_projection_and_actor(self):
        result=self.client.get(self.url, headers=self.headers)
        self.assertEqual(result.status_code, 200, result.text); self.assertNotIn('SECRET', result.text)
        self.assertEqual(result.headers['cache-control'], 'no-store')
        self.assertEqual(self.calls[-1][3]['actor_id'], 'trusted-user')
        result=self.client.put(self.url, headers=self.headers, json=self.body)
        self.assertEqual(result.status_code, 200, result.text); self.assertEqual(self.calls[-1][0], 'whatsapp_access_save')
        self.assertEqual(self.calls[-1][3]['body'], self.body)
        self.assertEqual(self.client.get(self.url.replace(ORG_A,ORG_B),headers=self.headers).status_code,404)
        self.result['profile_id']='other'; self.assertEqual(self.client.get(self.url,headers=self.headers).status_code,503)
    def test_owner_and_browser_boundary(self):
        for role in ('operator','viewer'):
            self.role=role
            for method in ('get','put'):
                result=getattr(self.client,method)(self.url,headers=self.headers,**({'json':self.body} if method=='put' else {}))
                self.assertEqual(result.status_code,403);self.assertEqual(result.json()['detail']['code'],'owner_required')
        self.assertEqual(self.calls,[])
        self.assertEqual(self.client.get(self.url,headers={'X-Doers-Client':'panel','Origin':'https://evil.test'}).status_code,403)
    def test_invalid_body_and_conflict(self):
        for body in (dict(self.body,actor_id='forged'),dict(self.body,revision=1),dict(self.body,idempotency_key='bad')):
            self.assertEqual(self.client.put(self.url,headers=self.headers,json=body).status_code,400)
        self.error='policy_revision_conflict'; result=self.client.put(self.url,headers=self.headers,json=self.body)
        self.assertEqual(result.status_code,409);self.assertEqual(result.json()['detail']['code'],'policy_revision_conflict')
        self.error='policy_alias_conflict'; result=self.client.put(self.url,headers=self.headers,json=self.body)
        self.assertEqual(result.status_code,409);self.assertEqual(result.json()['detail']['code'],'policy_alias_conflict')
        self.assertEqual(self.client.get(self.url.replace('profile_id=steve','profile_id=OTHER'),headers=self.headers).status_code,400)

class BindingTests(unittest.TestCase):
    def test_scoped_socket_and_cross_org_collision(self):
        entries=[{'organization_id':ORG_A,'agent_id':AGENT_A,'broker_socket':'/run/a/control.sock','integration_socket':'/run/a/integration.sock'}]
        bindings=HermesBindings(entries=entries)
        self.assertEqual(bindings.whatsapp_access_client(ORG_A,AGENT_A).socket_path,'/run/a/access.sock')
        self.assertIsNone(bindings.whatsapp_access_client(ORG_B,AGENT_B))
        entries.append({'organization_id':ORG_B,'agent_id':AGENT_B,'broker_socket':'/run/b/control.sock','integration_socket':'/run/a/other.sock'})
        self.assertFalse(HermesBindings(entries=entries).valid)

class AppBoundaryTests(unittest.TestCase):
    def test_real_middleware_accepts_owner_put_and_rejects_cross_origin(self):
        from backend import test_platform as fixtures
        from backend.app import create_app
        fixture=fixtures.PlatformTests();fixture.setUp()
        try:
            fixture.gateway.memberships=lambda user, token, org: [{'organization_id':org,'role':'owner'}]
            fixture.gateway.require_operator=lambda *args: None
            class Client:
                def request(self, operation, org, agent, **kwargs):
                    result=snapshot();result['profile_id']=kwargs['profile_id'];return result
            fixture.bindings.whatsapp_access_client=lambda org, agent: Client()
            with TestClient(create_app(settings=fixture.settings,gateway=fixture.gateway,bindings=fixture.bindings),base_url='http://127.0.0.1:4187') as client:
                url=f'/api/agents/{AGENT_A}/whatsapp/access?organization_id={ORG_A}&profile_id=steve'
                headers={**fixture.headers(), 'Origin':'http://127.0.0.1:4187'}
                body={'revision':'1','idempotency_key':str(uuid4()),'policy':snapshot()['policy']}
                result=client.put(url,headers=headers,json=body)
                self.assertEqual(result.status_code,200,result.text)
                self.assertEqual(result.headers['x-content-type-options'],'nosniff')
                self.assertEqual(client.put(url,headers={**headers,'Origin':'https://evil.test'},json=body).status_code,403)
        finally: fixture.tearDown()
