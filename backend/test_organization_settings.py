import json
import unittest

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.organization_settings import register_organization_routes
from backend.platform import Settings, SupabaseGateway

ORG = 'a1000000-0000-0000-0000-000000000001'
OTHER = 'b1000000-0000-0000-0000-000000000001'
USER = 'a0000000-0000-0000-0000-000000000001'


class OrganizationSettingsTests(unittest.TestCase):
    def setUp(self):
        self.role, self.name, self.calls = 'owner', 'Original', []
        self.onboarding = 'pending'
        settings = Settings(mode='supabase', supabase_url='https://test.supabase.co',
                            supabase_key='sb_publishable_testing_only')
        gateway = SupabaseGateway(settings, httpx.MockTransport(self.upstream))
        app = FastAPI()
        register_organization_routes(app, lambda request: ({'id': USER}, 'user-jwt'), gateway)
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()

    def upstream(self, req):
        self.calls.append(req)
        self.assertEqual(req.headers['authorization'], 'Bearer user-jwt')
        if req.url.path.endswith('/memberships'):
            return httpx.Response(200, json=([{'organization_id': ORG, 'role': self.role}]
                if req.url.params.get('organization_id') == 'eq.' + ORG and self.role else []))
        if req.url.path.endswith('/organizations'):
            if req.url.params.get('select') == 'id,whatsapp_onboarding':
                if req.method == 'PATCH':
                    if self.role != 'owner' or ('whatsapp_onboarding' in req.url.params and self.onboarding == 'done'):
                        return httpx.Response(200, json=[])
                    self.onboarding = json.loads(req.content)['whatsapp_onboarding']
                return httpx.Response(200, json=[{'id': ORG, 'whatsapp_onboarding': self.onboarding}])
            if req.method == 'PATCH':
                self.assertEqual(json.loads(req.content).keys(), {'name'})
                if self.role != 'owner' or req.url.params['name'] != 'eq.' + self.name:
                    return httpx.Response(200, json=[])
                self.name = json.loads(req.content)['name']
            return httpx.Response(200, json=[{'id': ORG, 'name': self.name, 'slug': 'original'}])
        self.fail('Unexpected request')

    def rename(self, name='Novo', expected='Original', org=ORG):
        return self.client.patch('/api/organizations/' + org, json={'name': name, 'expected_name': expected})

    def test_owner_success_retry_and_conflict(self):
        result = self.rename('  Novo  ')
        self.assertEqual(result.status_code, 200)
        self.assertEqual(result.json()['organization'], {'id': ORG, 'name': 'Novo', 'slug': 'original', 'role': 'owner'})
        self.assertEqual(self.rename('Novo').status_code, 200)
        self.assertEqual(self.rename('Outro').status_code, 409)
        self.assertEqual(self.name, 'Novo')

    def test_workspace_onboarding_retries_and_cross_workspace(self):
        url = '/api/organizations/' + ORG + '/whatsapp-onboarding'
        for requested, effective in [('deferred','deferred'), ('done','done'), ('deferred','done')]:
            self.assertEqual(self.client.patch(url, json={'state': requested}).json(),
                             {'organization_id': ORG, 'whatsapp_onboarding': effective})
        self.assertEqual(self.client.patch(url, json={'state': 'pending'}).status_code, 400)
        self.assertEqual(self.client.patch(url.replace(ORG, OTHER), json={'state':'done'}).status_code, 404)
        self.role = 'operator'
        self.assertEqual(self.client.patch(url, json={'state': 'done'}).status_code, 403)

    def test_roles_and_other_tenant_denied(self):
        for role in ('viewer', 'operator', None):
            self.role = role
            self.assertEqual(self.rename().status_code, 403 if role else 404)
        self.role = 'owner'
        self.assertEqual(self.rename(org=OTHER).status_code, 404)
        self.assertFalse(any(req.method == 'PATCH' for req in self.calls))

    def test_invalid_names_and_fields(self):
        for value in (' ', 'a' * 121, 'Hello\nworld', None):
            self.assertEqual(self.rename(value).status_code, 400)
        self.assertEqual(self.client.patch('/api/organizations/' + ORG,
            json={'name': 'X', 'expected_name': 'Original', 'slug': 'new'}).status_code, 400)
        self.assertFalse(any(req.method == 'PATCH' for req in self.calls))

    def test_rls_rejects_a_revoked_owner_at_write(self):
        upstream = self.upstream
        def revoked(req):
            if req.method == 'PATCH':
                return httpx.Response(200, json=[])
            if req.url.path.endswith('/organizations'):
                return httpx.Response(200, json=[])
            return upstream(req)
        # Transport simulates a revocation between membership check and UPDATE.
        settings = Settings(mode='supabase', supabase_url='https://test.supabase.co', supabase_key='sb_publishable_testing_only')
        app = FastAPI(); register_organization_routes(app, lambda request: ({'id': USER}, 'user-jwt'),
                                                       SupabaseGateway(settings, httpx.MockTransport(revoked)))
        with TestClient(app) as client:
            self.assertEqual(client.patch('/api/organizations/' + ORG,
                json={'name': 'Novo', 'expected_name': 'Original'}).status_code, 409)


if __name__ == '__main__':
    unittest.main()
