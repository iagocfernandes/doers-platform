"""Hosted consent service with fake account responses and disposable private files."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4
from datetime import timedelta

import httpx

from backend.guided_integration_service import GuidedIntegrationService, checked_binding, load_binding, main
from backend.operations import BrokerError
from backend.test_tenant_integrations import ORG_A, ORG_B, AGENT_A, USER_A, USER_B, SCOPE, toolkit
from backend.tenant_integrations import utc_now, public_snapshot


class GuidedServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix='guided-', dir='/tmp')
        self.addCleanup(self.temp.cleanup)
        # Resolve macOS's /tmp alias; production paths must have no symlinks.
        self.root = Path(self.temp.name).resolve()
        self.binding = dict(zip(('organization_id', 'agent_id', 'profile_id'), SCOPE))
        self.calls, self.active = [], False

    def service(self, key='PRIVATE_TEST_KEY'):
        service = GuidedIntegrationService(self.binding, self.root / 'data', api_key=key,
                                           transport=httpx.MockTransport(self.upstream))
        self.addCleanup(service.close)
        return service

    def upstream(self, request):
        self.calls.append(request)
        if '/toolkits/' in request.url.path:
            return httpx.Response(200, json=toolkit())
        if request.url.path.endswith('/auth_configs'):
            return httpx.Response(201, json={'id': 'ac_test', 'toolkit': {'slug': 'gmail'},
                                           'auth_scheme': 'OAUTH2'})
        if request.url.path.endswith('/link'):
            return httpx.Response(201, json={'connected_account_id': 'ca_test',
                'redirect_url': 'https://connect.composio.dev/link/ln_test',
                'expires_at': (utc_now() + timedelta(minutes=10)).isoformat()})
        return httpx.Response(200, json={'id': 'ca_test', 'user_id': self.current.composio.user_id,
            'toolkit': {'slug': 'gmail'}, 'auth_config': {'id': 'ac_test'},
            'status': 'ACTIVE' if self.active else 'INITIATED',
            'state': {'access_token': 'PRIVATE_ACCOUNT_TOKEN'}})

    def request(self, service, operation='integration_status', **changes):
        return service.request(operation, **dict(organization_id=ORG_A, agent_id=AGENT_A,
            profile_id='default', actor_id=USER_A, **changes))

    def test_initialization_and_unconfigured_status_do_not_touch_provider_or_native_home(self):
        service = self.service('')
        self.assertFalse(self.calls)
        result = self.request(service)
        self.assertFalse(result['connection_setup']['configured'])
        self.assertFalse(result['runtime_setup']['available'])
        self.assertFalse(result['configuration_setup']['available'])
        self.assertEqual(result['integrations'][0]['state'], 'not_configured')
        self.assertFalse(self.calls)
        self.assertEqual((self.root / 'data').stat().st_mode & 0o777, 0o700)
        for path in (self.root / 'data').glob('*.sqlite'):
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)

    def test_consent_flow_reuses_private_store_without_enabling_agent_execution(self):
        self.binding['composio'] = {'auth_configs': {'gmail': 'ac_test'}}
        self.current = service = self.service()
        self.assertFalse(self.calls)
        key = str(uuid4())
        result = self.request(service, 'composio_connect', integration_id='gmail', idempotency_key=key)
        gmail = next(item for item in result['integrations'] if item['id'] == 'gmail')
        self.assertEqual(gmail['state'], 'connecting')
        self.assertEqual(gmail['connect_url'], 'https://connect.composio.dev/link/ln_test')
        # The broker forwards the authenticated actor into both POST and GET snapshots.
        for operation, extra in (
            ('integration_status', {}),
            ('composio_connect', {'integration_id': 'gmail', 'idempotency_key': str(uuid4())}),
        ):
            result = service.request(operation, ORG_A, AGENT_A, profile_id='default', actor_id=USER_B, **extra)
            other = public_snapshot(result, SCOPE, 'operator')['integrations'][1]
            self.assertEqual(other['state'], 'connecting')
            self.assertIsNone(other['connect_url'])
        owner = public_snapshot(self.request(service), SCOPE, 'owner')['integrations'][1]
        self.assertIsNotNone(owner['connect_url'])
        self.active = True
        result = self.request(service, 'composio_connect', integration_id='gmail', idempotency_key=key)
        gmail = public_snapshot(result, SCOPE, 'owner')['integrations'][1]
        self.assertTrue(gmail['account']['verified'])
        self.assertFalse(gmail['agent_access']['verified'])
        self.assertEqual(sum(call.url.path.endswith('/link') for call in self.calls), 1)
        self.assertNotIn('PRIVATE_', json.dumps(result))
        self.assertNotIn('PRIVATE_', str(list(service.composio.db.iterdump())))

    def test_unknown_scope_profile_executor_and_whatsapp_are_rejected_without_network(self):
        service = self.service()
        for values in (
            {'organization_id': ORG_B}, {'agent_id': str(uuid4())},
            {'profile_id': 'sales'}, {'profile_id': None},
        ):
            with self.subTest(values=values), self.assertRaises(BrokerError):
                service.request('integration_status', **dict(
                    {'organization_id': ORG_A, 'agent_id': AGENT_A, 'profile_id': 'default', 'actor_id': USER_A}, **values))
        for operation in ('whatsapp_connect', 'whatsapp_disconnect', 'integration_runtime_execute',
                          'integration_configuration_save', 'shell'):
            with self.subTest(operation=operation), self.assertRaises(BrokerError):
                self.request(service, operation)
        with self.assertRaises(BrokerError):
            self.request(service, idempotency_key=str(uuid4()))
        self.assertFalse(self.calls)

    def test_binding_rejects_secret_paths_profiles_and_unknown_configuration(self):
        for changes in ({'profile_id': 'sales'}, {'profile_id': None}, {'hermes_home': '/private'},
                        {'organization_id': 'invalid'}, {'composio': {'api_key': 'PRIVATE'}}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                checked_binding(dict(self.binding, **changes))
        path = self.root / 'binding.json'
        path.write_text(json.dumps(self.binding))
        self.assertEqual(load_binding(path), self.binding)
        link = self.root / 'link.json'
        link.symlink_to(path)
        with self.assertRaises(ValueError):
            load_binding(link)
        path.write_text(' ' * 16385)
        with self.assertRaises(ValueError):
            load_binding(path)

    def test_supabase_binding_lists_only_configured_projects_without_provider_calls(self):
        projects = [{'project_ref': 'a' * 20, 'name': 'One'}, {'project_ref': 'b' * 20, 'name': 'Two'}]
        self.binding['supabase_projects'] = projects
        service = GuidedIntegrationService(
            self.binding, self.root / 'data', supabase_redirect_uri='https://doers.example.com/integrations/supabase/callback')
        self.addCleanup(service.close)
        self.assertEqual(self.request(service, 'supabase_mcp_status')['projects'], projects)
        for row in projects:
            selected = self.request(service, 'supabase_mcp_status', project_ref=row['project_ref'])
            self.assertEqual((selected['project_ref'], selected['state'], selected['read_only']),
                             (row['project_ref'], 'disconnected', True))
        for operation, kwargs in (
            ('supabase_mcp_authorize', {'project_ref': 'c' * 20}),
            ('supabase_mcp_tables', {}),
            ('supabase_mcp_complete', {'state': 'attempt', 'code': 'fixture'}),
        ):
            with self.subTest(operation=operation), self.assertRaises(BrokerError):
                self.request(service, operation, **kwargs)
        with self.assertRaises(ValueError):
            checked_binding(dict(self.binding, supabase_projects=projects + projects))

    def test_entrypoint_uses_fixed_binding_environment_and_peer_uid(self):
        path = self.root / 'binding.json'
        path.write_text(json.dumps(self.binding))
        args = ['guided', '--binding', str(path), '--data-directory', str(self.root / 'data'),
                '--socket', str(self.root / 'broker.sock'), '--peer-uid', '1234']
        previous_umask = os.umask(0o077)
        try:
            with patch('sys.argv', args), patch.dict('os.environ', {'DOERS_COMPOSIO_API_KEY': 'PRIVATE_TEST_KEY'}), \
                    patch('backend.broker.serve') as serve:
                main()
                service, socket, peer = serve.call_args.args
                self.assertEqual(service.composio.scope, SCOPE)
                self.assertEqual(service.composio.api_key, 'PRIVATE_TEST_KEY')
                self.assertEqual((socket, peer), (str(self.root / 'broker.sock'), 1234))
                self.assertIsNone(service.broker.integration_runtime)
        finally:
            os.umask(previous_umask)


if __name__ == '__main__':
    unittest.main()
