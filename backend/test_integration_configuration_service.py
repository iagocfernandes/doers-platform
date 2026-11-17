"""Offline configuration companion tests: temporary private data, synthetic secrets."""
import copy
import json
import os
from pathlib import Path
import stat
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from backend.integration_configuration_service import (
    IntegrationConfigurationService, MAX_BINDINGS, MAX_BINDINGS_BYTES, checked_bindings, load_bindings,
)
from backend.operations import BrokerError

SYNTHETIC_SECRET = 'NOT_A_REAL_CREDENTIAL_LOCAL_TEST_ONLY'


def identifier():
    return str(uuid4())


def configuration():
    return dict(id=None, name='Private test configuration', kind='api', auth_type='api_key',
        settings={'base_url': 'https://api.example.com/v1'}, credentials={'api_key': SYNTHETIC_SECRET})


def change(value=None, revision=0):
    return dict(idempotency_key=identifier(), expected_revision=revision, configuration=value or configuration())


class FakeLegacy:
    def __init__(self, path):
        self.path, self.calls = path, []

    def request(self, operation, organization_id, agent_id, **kwargs):
        self.calls.append((operation, organization_id, agent_id, copy.deepcopy(kwargs)))
        scope = dict(organization_id=organization_id, agent_id=agent_id, profile_id=kwargs['profile_id'])
        if operation == 'integration_catalog':
            return dict(scope, items=[], next_cursor=None,
                        connection_setup={'configured': True, 'state': 'ready', 'reason_code': None})
        return dict(scope, integrations=[{'id': 'whatsapp', 'state': 'connected', 'configured': True}],
                    connection_setup={'configured': True, 'state': 'ready', 'reason_code': None},
                    configuration_setup={'available': False}, runtime_setup={'available': True})


class ConfigurationServiceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.org, self.agent, self.actor = identifier(), identifier(), identifier()
        self.other_org, self.other_agent = identifier(), identifier()
        self.entries = [dict(organization_id=self.org, agent_id=self.agent,
                             legacy_socket='/run/doers-legacy-test/broker.sock'),
                        dict(organization_id=self.org, agent_id=self.other_agent),
                        dict(organization_id=self.other_org, agent_id=self.agent)]
        self.clients = []
        def legacy_factory(path):
            client = FakeLegacy(path); self.clients.append(client); return client
        self.factory = legacy_factory
        # Any accidental activation, HTTP/DNS, or native process fails offline.
        for target in ('socket.socket.connect', 'socket.getaddrinfo', 'subprocess.Popen',
                       'http.client.HTTPConnection', 'http.client.HTTPSConnection',
                       'backend.tenant_integrations.ComposioConnectStore',
                       'backend.integration_runtime.IntegrationRuntime'):
            patcher = patch(target, side_effect=AssertionError('External/native effects forbidden'))
            patcher.start(); self.addCleanup(patcher.stop)
        self.service = IntegrationConfigurationService(self.entries, self.root / 'private', self.factory)
        self.addCleanup(self.service.close)

    def request(self, operation='integration_configurations', **kwargs):
        scope = dict(organization_id=self.org, agent_id=self.agent, actor_id=self.actor)
        scope.update(kwargs)
        return self.service.request(operation, **scope)

    def assert_error(self, code, operation='integration_configurations', **kwargs):
        with self.assertRaises(BrokerError) as error:
            self.request(operation, **kwargs)
        self.assertEqual(error.exception.code, code)

    def test_init_crud_and_runtime_do_not_touch_legacy_or_external_transports(self):
        self.assertEqual(self.clients[0].calls, [])
        self.assertEqual(self.request()['configurations'], [])
        created = self.request('integration_configuration_save', body=change())
        row = created['configurations'][0]
        self.assertEqual((row['state'], row['verification'], row['revision']), ('configured', 'not_verified', 1))
        self.assertEqual(row['secret_fields_set'], ['api_key'])
        self.assertNotIn(SYNTHETIC_SECRET, json.dumps(created))
        value = configuration(); value.update(id=row['id'], name='Edited privately', credentials={})
        edited = self.request('integration_configuration_save', body=change(value, revision=1))
        self.assertEqual(edited['configurations'][0]['revision'], 2)
        runtime = self.request('integration_runtime_snapshot')
        self.assertEqual(runtime['connections'], [])
        self.assertIs(runtime['runtime_available'], False)
        for operation in ('status', 'authorize', 'complete', 'verify', 'execute', 'disconnect'):
            kwargs = {'configuration_id': row['id']}
            if operation != 'status': kwargs['body'] = {}
            self.assert_error('integration_runtime_unavailable', 'integration_runtime_' + operation, **kwargs)
        removed = self.request('integration_configuration_remove', configuration_id=row['id'],
            body={'idempotency_key': identifier(), 'expected_revision': 2})
        self.assertEqual(removed['configurations'], [])
        self.assertEqual(self.clients[0].calls, [])

    def test_configuration_service_never_reads_environment_or_native_home(self):
        with patch.object(os.environ, 'get', side_effect=AssertionError('No process credentials')), \
                patch('pathlib.Path.home', side_effect=AssertionError('No native home')), \
                patch('pathlib.Path.read_text', side_effect=AssertionError('No home or dotenv reads')):
            service = IntegrationConfigurationService([dict(organization_id=self.org, agent_id=self.agent)],
                                                       self.root / 'without-native-home')
            try:
                result = service.request('integration_configuration_save', self.org, self.agent,
                                         actor_id=self.actor, body=change())
                self.assertEqual(len(result['configurations']), 1)
                result = service.request('integration_status', self.org, self.agent, actor_id=self.actor)
                self.assertEqual(result['runtime_setup'], {'available': False})
            finally:
                service.close()

    def test_multiple_bindings_are_isolated_and_persist_across_restart(self):
        body = change()
        created = self.request('integration_configuration_save', body=body)
        row = created['configurations'][0]
        for kwargs in ({'organization_id': self.other_org}, {'agent_id': self.other_agent}):
            self.assertEqual(self.request(**kwargs)['configurations'], [])
            self.assert_error('not_found', 'integration_configuration_remove', configuration_id=row['id'],
                body={'idempotency_key': identifier(), 'expected_revision': 1}, **kwargs)
        self.assert_error('not_found', organization_id=identifier())
        self.service.close()
        self.service = IntegrationConfigurationService(self.entries, self.root / 'private', self.factory)
        self.addCleanup(self.service.close)
        self.assertEqual(self.request('integration_configuration_save', body=body), created)
        self.assertEqual(self.clients[-1].calls, [])
        self.assertEqual(len(list((self.root / 'private').iterdir())), 3)

    def test_reject_scope_actor_profile_and_fields_before_any_legacy_io(self):
        for operation in ('integration_configurations', 'integration_status', 'integration_catalog',
                          'integration_runtime_snapshot', 'whatsapp_connect'):
            for profile in ('sales', '../default', '', None):
                self.assert_error('profile_unsupported', operation, profile_id=profile)
            for actor in (None, 'bad', '../actor', self.actor.upper(), 42):
                if actor == self.actor: continue
                self.assert_error('invalid_change', operation, actor_id=actor)
            self.assert_error('not_found', operation, organization_id=identifier())
        for field in ({'home': '/home/hermes'}, {'url': 'https://example.com'}, {'legacy_socket': '/run/x/broker.sock'}):
            for operation in ('integration_configurations', 'integration_status', 'integration_catalog',
                              'integration_runtime_snapshot'):
                self.assert_error('invalid_change', operation, **field)
        for kwargs in ({'query': 1}, {'cursor': 'invalid'}, {'query': 'x' * 101}, {'idempotency_key': identifier()}):
            self.assert_error('invalid_change', 'integration_catalog', **kwargs)
        self.assert_error('invalid_change', 'integration_status', idempotency_key=identifier())
        self.assert_error('invalid_change', 'composio_connect', integration_id='../service', idempotency_key=identifier())
        self.assert_error('invalid_change', 'whatsapp_connect', idempotency_key='invalid')
        self.assert_error('invalid_change', 'shell', command='true')
        self.assertEqual(self.clients[0].calls, [])

    def test_no_legacy_status_and_catalog_report_safe_defaults(self):
        result = self.request('integration_status', agent_id=self.other_agent)
        self.assertEqual(result['configuration_setup'], {'available': True})
        self.assertEqual(result['runtime_setup'], {'available': False})
        self.assertFalse(result['connection_setup']['configured'])
        whatsapp = result['integrations'][0]
        self.assertEqual(whatsapp['state'], 'not_configured')
        self.assertFalse(whatsapp['configured']); self.assertFalse(whatsapp['can_connect'])
        self.assertFalse(whatsapp['can_disconnect']); self.assertIsNone(whatsapp['qr_data_url'])
        catalog = self.request('integration_catalog', agent_id=self.other_agent, query='gmail', cursor=None)
        self.assertEqual([row['id'] for row in catalog['items']], ['gmail'])
        self.assertEqual(catalog['connection_setup']['state'], 'required')
        self.assert_error('integration_not_configured', 'whatsapp_connect', agent_id=self.other_agent, idempotency_key=identifier())
        self.assert_error('integration_setup_required', 'composio_connect', agent_id=self.other_agent,
                          integration_id='gmail', idempotency_key=identifier())
        self.assertEqual(self.clients[0].calls, [])

    def test_legacy_reads_preserve_results_and_merge_readiness(self):
        result = self.request('integration_status')
        self.assertEqual(result['integrations'][0]['state'], 'connected')
        self.assertEqual(result['configuration_setup'], {'available': True})
        self.assertEqual(result['runtime_setup'], {'available': False})
        catalog = self.request('integration_catalog', query='mail', cursor=None)
        self.assertTrue(catalog['connection_setup']['configured'])
        self.assertEqual([call[0] for call in self.clients[0].calls], ['integration_status', 'integration_catalog'])
        self.assertEqual(self.clients[0].calls[1][3]['query'], 'mail')

    def test_only_explicit_legacy_mutations_are_forwarded_once_with_full_scope(self):
        for operation in ('whatsapp_connect', 'whatsapp_disconnect', 'composio_connect', 'composio_disconnect'):
            kwargs = {'integration_id': 'gmail'} if operation.startswith('composio') else {}
            key = identifier()
            result = self.request(operation, idempotency_key=key, **kwargs)
            call = self.clients[0].calls[-1]
            self.assertEqual(call, (operation, self.org, self.agent,
                dict(profile_id='default', actor_id=self.actor, idempotency_key=key, **kwargs)))
            self.assertEqual(result['runtime_setup'], {'available': False})
        self.assertEqual(len(self.clients[0].calls), 4)

    def test_invalid_legacy_scope_and_transport_failure_fail_closed(self):
        with patch.object(self.clients[0], 'request', return_value={'integrations': []}):
            self.assert_error('integration_response_invalid', 'integration_status')
        with patch.object(self.clients[0], 'request', side_effect=BrokerError('broker_unavailable', 503)):
            self.assert_error('broker_unavailable', 'integration_status')
        self.assertEqual(self.request()['configurations'], [])

    def test_private_permissions_and_no_secrets_in_databases(self):
        self.request('integration_configuration_save', body=change())
        root = self.root / 'private'
        for path in (root, *root.rglob('*')):
            expected = 0o700 if path.is_dir() else 0o600
            self.assertEqual(stat.S_IMODE(path.stat().st_mode), expected, path)
            if path.is_file() and path.parent.name != 'vault':
                self.assertNotIn(SYNTHETIC_SECRET.encode(), path.read_bytes())
        for broker in self.service.brokers.values():
            self.assertIsNone(broker.composio); self.assertIsNone(broker.integration_runtime)


class BindingValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name).resolve()
        self.entry = dict(organization_id=identifier(), agent_id=identifier())

    def test_binding_shape_and_paths_are_bounded_nonsecret_and_no_aliases(self):
        valid = dict(self.entry, legacy_socket='/run/doers-integration-legacy/broker.sock')
        self.assertEqual(len(checked_bindings([valid])), 1)
        invalid = [None, {}, [], [self.entry, self.entry], [self.entry] * (MAX_BINDINGS + 1),
                   [dict(self.entry, api_key='forbidden')], [dict(self.entry, profile_id='sales')],
                   [dict(self.entry, hermes_home='/home/hermes')], [dict(self.entry, agent_id='invalid')]]
        for path in (None, 'relative/broker.sock', '/tmp/legacy/broker.sock', '/run/broker.sock',
                     '/run/x/other.sock', '/run/x/../y/broker.sock', '/run//x/broker.sock', '/run/x\n/broker.sock'):
            invalid.append([dict(self.entry, legacy_socket=path)])
        for value in invalid:
            with self.subTest(value=value), self.assertRaises((ValueError, TypeError)):
                checked_bindings(value)

    def test_bindings_file_is_bounded_and_symlink_is_rejected(self):
        path = self.root / 'bindings.json'; path.write_text(json.dumps([self.entry]))
        self.assertEqual(load_bindings(path), [self.entry])
        link = self.root / 'link.json'; link.symlink_to(path)
        with self.assertRaises(ValueError): load_bindings(link)
        path.write_bytes(b' ' * (MAX_BINDINGS_BYTES + 1))
        with self.assertRaises(ValueError): load_bindings(path)
        with self.assertRaises(ValueError): load_bindings(self.root)

    def test_symlinked_state_and_database_paths_are_rejected_before_open(self):
        target = self.root / 'target'; target.mkdir()
        alias = self.root / 'alias'; alias.symlink_to(target, target_is_directory=True)
        with self.assertRaises(ValueError): IntegrationConfigurationService([self.entry], alias)
        with self.assertRaises(ValueError): IntegrationConfigurationService([self.entry], alias / 'nested')
        service = IntegrationConfigurationService([self.entry], target)
        directory = next(target.iterdir()); service.close()
        database = directory / 'configurations.sqlite'
        database.unlink(); database.symlink_to(self.root / 'unrelated.sqlite')
        with self.assertRaises(ValueError): IntegrationConfigurationService([self.entry], target)
        self.assertFalse((self.root / 'unrelated.sqlite').exists())

    def test_cli_uses_existing_unix_server_without_native_or_runtime_startup(self):
        from backend.integration_configuration_service import main
        bindings = self.root / 'bindings.json'; bindings.write_text(json.dumps([self.entry]))
        argv = ['configuration-service', '--bindings', str(bindings), '--data-directory', str(self.root / 'private'),
                '--socket', str(self.root / 'broker.sock')]
        previous_umask = os.umask(0o077); os.umask(previous_umask)
        try:
            with patch('sys.argv', argv), patch('backend.broker.serve') as serve:
                main()
            broker, path, peer = serve.call_args.args
            self.assertEqual((path, peer), (str(self.root / 'broker.sock'), 999))
            self.assertEqual(broker.brokers, {})  # closed when the server exits
        finally:
            os.umask(previous_umask)


if __name__ == '__main__':
    unittest.main()
