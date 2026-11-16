"""Separate organizations must never inherit an environment's global sockets."""
import unittest
from backend.platform import HermesBindings, Settings
from backend.app import create_app
from backend import test_platform as fixtures
from backend.test_platform import ORG_A, ORG_B, AGENT_A, AGENT_B
from fastapi.testclient import TestClient


class TenantRoutingTests(unittest.TestCase):
    def test_legacy_provider_omits_profile_selector_and_rejects_named_profiles(self):
        fixture = fixtures.PlatformTests()
        fixture.setUp()
        calls = []
        class LegacyProvider:
            def request(self, operation, org, agent, **kwargs):
                if 'profile_id' in kwargs:
                    raise AssertionError('Legacy provider does not accept profiles')
                calls.append((operation, org, agent))
                return {'enabled': False, 'connection': {}, 'capabilities': {}}
        try:
            fixture.bindings._providers[(ORG_A, AGENT_A)] = LegacyProvider()
            with TestClient(create_app(settings=fixture.settings, gateway=fixture.gateway,
                                      bindings=fixture.bindings), base_url='http://127.0.0.1:4187') as client:
                url = f'/api/agents/{AGENT_A}/provider?organization_id={ORG_A}'
                self.assertEqual(client.get(url + '&profile_id=default', headers=fixture.headers()).status_code, 200)
                self.assertEqual(client.get(url + '&profile_id=other', headers=fixture.headers()).status_code, 503)
                self.assertEqual(len(calls), 1)
        finally:
            fixture.tearDown()

    def test_service_and_home_reuse_across_organizations_is_rejected(self):
        for field in ('broker_socket', 'office_socket', 'provider_socket', 'integration_socket'):
            entries = [{'organization_id': org, 'agent_id': agent,
                        'broker_socket': '/run/' + org + '/control.sock',
                        field: '/run/shared/service.sock'}
                       for org, agent in ((ORG_A, AGENT_A), (ORG_B, AGENT_B))]
            with self.subTest(field=field):
                binding = HermesBindings(entries=entries)
                self.assertFalse(binding.valid)
                self.assertIsNone(binding.office_client(ORG_A, AGENT_A))
                self.assertIsNone(binding.integration_client(ORG_B, AGENT_B))
        entries = [{'organization_id': org, 'agent_id': agent,
                    'broker_socket': '/run/' + org + '/control.sock',
                    'hermes_home': home}
                   for org, agent, home in ((ORG_A, AGENT_A, '/srv/tenant-a'),
                                             (ORG_B, AGENT_B, '/srv/tenant-a/nested'))]
        self.assertFalse(HermesBindings(entries=entries).valid)

    def test_office_routes_choose_only_the_authorized_binding(self):
        fixture = fixtures.PlatformTests()
        fixture.setUp()
        calls = []
        class PrivateOffice:
            def __init__(self, expected): self.expected = expected
            def request(self, operation, org, agent, **kwargs):
                self_expected = self.expected
                calls.append((self_expected, org, agent))
                if self_expected != (org, agent):
                    raise AssertionError('Cross-organization office request')
                return {'enabled': True, 'conversations': [], 'capabilities': {}}
        try:
            binding = HermesBindings(entries=[{'organization_id': org, 'agent_id': agent,
                'broker_socket': '/run/' + org + '/control.sock',
                'office_socket': '/run/' + org + '/office.sock'}
                for org, agent in ((ORG_A, AGENT_A), (ORG_B, AGENT_B))])
            for key in ((ORG_A, AGENT_A), (ORG_B, AGENT_B)):
                binding._offices[key] = PrivateOffice(key)
            settings = Settings(mode='supabase', supabase_url=fixture.settings.supabase_url,
                supabase_key=fixture.settings.supabase_key, office_socket='/run/global.sock')
            with TestClient(create_app(settings=settings, gateway=fixture.gateway, bindings=binding),
                            base_url='http://127.0.0.1:4187') as client:
                for org, agent, token in ((ORG_A, AGENT_A, 'token-a'), (ORG_B, AGENT_B, 'token-b')):
                    result = client.get(f'/api/agents/{agent}/office/conversations?organization_id={org}',
                                        headers=fixture.headers(token))
                    self.assertEqual(result.status_code, 200, result.text)
                binding._offices.pop((ORG_B, AGENT_B))
                result = client.get(f'/api/agents/{AGENT_B}/office/conversations?organization_id={ORG_B}',
                                    headers=fixture.headers('token-b'))
                self.assertEqual(result.status_code, 200, result.text)
                self.assertFalse(result.json()['enabled'])
                self.assertEqual(len(calls), 2)
                denied = client.get(f'/api/agents/{AGENT_B}/office/conversations?organization_id={ORG_B}',
                                    headers=fixture.headers('token-a'))
                self.assertEqual(denied.status_code, 404)
                self.assertEqual(len(calls), 2)
        finally:
            fixture.tearDown()
