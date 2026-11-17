import base64
import json
import struct
import unittest
import zlib

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend.organization_settings import register_organization_routes
from backend.platform import Settings, SupabaseGateway
from backend.test_organization_settings import ORG, OTHER, USER


def png(width=1, height=1):
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data))
    raw = (b'\0' + b'\xff\0\0\xff' * width) * height
    binary = (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 6, 0, 0, 0)) +
              chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))
    return 'data:image/png;base64,' + base64.b64encode(binary).decode()


class OrganizationLogoTests(unittest.TestCase):
    def setUp(self):
        self.role, self.logo, self.version, self.revoke_on_patch = 'owner', None, None, False
        self.patches = 0
        settings = Settings(mode='supabase', supabase_url='https://test.supabase.co', supabase_key='sb_publishable_testing_only')
        app = FastAPI()
        register_organization_routes(app, lambda request: ({'id': USER}, 'user-jwt'), SupabaseGateway(settings, httpx.MockTransport(self.upstream)))
        self.client = TestClient(app)

    def tearDown(self):
        self.client.close()

    def upstream(self, req):
        self.assertEqual(req.headers['authorization'], 'Bearer user-jwt')
        if req.url.path.endswith('/memberships'):
            return httpx.Response(200, json=[{'organization_id': ORG, 'role': self.role}]
                if req.url.params.get('organization_id') == 'eq.' + ORG and self.role else [])
        if req.url.path.endswith('/organizations'):
            if req.method == 'PATCH':
                self.patches += 1
                if self.revoke_on_patch:
                    self.role = None
                expected = 'is.null' if self.version is None else 'eq.' + self.version
                if self.role != 'owner' or req.url.params['logo_version'] != expected:
                    return httpx.Response(200, json=[])
                data = json.loads(req.content)
                self.logo, self.version = data['logo_data_url'], data['logo_version']
            if not self.role:
                return httpx.Response(200, json=[])
            return httpx.Response(200, json=[{'id': ORG, 'name': 'Original', 'slug': 'original',
                                             'logo_data_url': self.logo, 'logo_version': self.version}])
        self.fail('Unexpected request')

    def change(self, logo=None, version=None, org=ORG):
        return self.client.patch('/api/organizations/' + org + '/logo', json={'logo_data_url': logo, 'expected_logo_version': version})

    def test_success_retry_conflict_and_remove(self):
        first = self.change(png())
        self.assertEqual(first.status_code, 200)
        version = first.json()['organization']['logo_version']
        self.assertEqual(first.json()['organization']['logo_data_url'], png())
        self.assertEqual(self.change(png()).json()['organization']['logo_version'], version)
        self.assertEqual(self.change(png(2)).status_code, 409)
        removed = self.change(None, version)
        self.assertEqual(removed.status_code, 200)
        self.assertIsNone(removed.json()['organization']['logo_data_url'])
        self.assertNotEqual(removed.json()['organization']['logo_version'], version)
        self.assertEqual(self.change(None, version).status_code, 200)

    def test_access_and_revocation(self):
        for role in ('operator', 'viewer', None):
            self.role = role
            self.assertEqual(self.change(png()).status_code, 403 if role else 404)
        self.role = 'owner'
        self.assertEqual(self.change(png(), org=OTHER).status_code, 404)
        self.revoke_on_patch = True
        self.assertEqual(self.change(None).status_code, 403)

    def test_invalid_input_and_body_limit(self):
        for value in ('https://example.com/a.png', 'data:image/svg+xml;base64,AAAA', png(129), png()[:-4],
                      'data:image/png;base64,' + 'A' * 98304, 1):
            self.assertEqual(self.change(value).status_code, 400)
        self.assertEqual(self.change(png(), 'not-uuid').status_code, 400)
        self.assertEqual(self.client.patch('/api/organizations/' + ORG + '/logo', json={'logo_data_url': None}).status_code, 400)
        self.assertEqual(self.client.patch('/api/organizations/' + ORG + '/logo', content=b'x' * 100001).status_code, 413)
        self.assertEqual(self.patches, 0)
