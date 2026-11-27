"""Offline configuration companion tests: temporary private data, synthetic secrets."""
import copy
from datetime import datetime, timedelta, timezone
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
from backend.operations import BrokerError, OperationClient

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

    def test_default_forwarding_timeouts_preserve_composio_when_observer_stalls(self):
        entries = [dict(self.entries[0], whatsapp_status_socket='/run/doers-observer-test/broker.sock')]
        service = IntegrationConfigurationService(entries, self.root / 'bounded-forwarding')
        self.addCleanup(service.close)
        scope = dict(organization_id=self.org, agent_id=self.agent, profile_id='default')
        gmail = dict(id='gmail', state='connected', configured=True)
        base = dict(scope, integrations=[gmail], connection_setup={'configured': True})
        with patch('backend.operations.socket.socket') as factory:
            stream = factory.return_value.__enter__.return_value
            stream.recv.side_effect = [(json.dumps({'data': base}) + '\n').encode(), TimeoutError()]
            result = service.request('integration_status', self.org, self.agent, actor_id=self.actor)
            self.assertEqual([call.args[0] for call in stream.settimeout.call_args_list], [9.5, 2])
            self.assertEqual(result['integrations'][0]['reason_code'], 'service_unavailable')
            self.assertEqual(result['integrations'][1], gmail)
        with patch('backend.operations.socket.socket') as factory:
            stream = factory.return_value.__enter__.return_value
            stream.recv.side_effect = TimeoutError()
            with self.assertRaises(BrokerError):
                service.request('integration_status', self.org, self.agent, actor_id=self.actor)
            stream.settimeout.assert_called_once_with(9.5)
        with patch('backend.operations.socket.socket') as factory:
            stream = factory.return_value.__enter__.return_value
            stream.recv.side_effect = TimeoutError()
            with self.assertRaises(BrokerError):
                service.request('whatsapp_native_policy', self.org, self.agent, actor_id=self.actor)
            stream.settimeout.assert_called_once_with(2)
        # Other application sockets retain their existing timeout behavior.
        self.assertEqual(OperationClient.operation_timeouts, {})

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
        self.assertEqual(len([path for path in (self.root / 'private').iterdir() if path.is_dir()]), 3)

    def test_reject_scope_actor_profile_and_fields_before_any_legacy_io(self):
        for operation in ('integration_configurations', 'integration_status', 'integration_catalog',
                          'integration_runtime_snapshot', 'whatsapp_connect'):
            for profile in ('sales', '../default', '', None):
                self.assert_error('not_found', operation, profile_id=profile)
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

    def observer_service(self, legacy=False):
        class Observer:
            def __init__(inner, path):
                inner.path, inner.calls, inner.error = path, [], None
                inner.row = dict(id='whatsapp', state='connected', configured=True,
                    observed_at=datetime.now(timezone.utc).isoformat(), expires_at=None, qr_data_url=None,
                    can_connect=False, can_disconnect=False, reason_code=None, private=SYNTHETIC_SECRET)
                inner.result = None
            def request(inner, operation, organization_id, agent_id, **kwargs):
                inner.calls.append((operation, organization_id, agent_id, copy.deepcopy(kwargs)))
                if inner.error: raise inner.error
                if inner.result is not None: return copy.deepcopy(inner.result)
                return dict(organization_id=organization_id, agent_id=agent_id, profile_id=kwargs['profile_id'],
                            integrations=[copy.deepcopy(inner.row)], private=SYNTHETIC_SECRET)
        observers = []
        def factory(path):
            observer = Observer(path); observers.append(observer); return observer
        entry = dict(organization_id=self.org, agent_id=self.agent,
                     whatsapp_status_socket='/run/doers-whatsapp-status/broker.sock')
        if legacy: entry['legacy_socket'] = '/run/doers-legacy-test/broker.sock'
        other = dict(organization_id=self.other_org, agent_id=self.other_agent)
        service = IntegrationConfigurationService([entry, other], self.root / ('observed-legacy' if legacy else 'observed'),
                                                 self.factory, whatsapp_status_client_factory=factory)
        self.addCleanup(service.close)
        return service, observers[0]

    def test_status_observer_overlays_only_whatsapp_preserves_local_catalog_and_scope(self):
        service, observer = self.observer_service()
        observer.row['connected_number'] = '+12025550123'
        request = lambda operation='integration_status', **kwargs: service.request(operation, self.org, self.agent,
            actor_id=self.actor, **kwargs)
        result = request()
        row = result['integrations'][0]
        self.assertEqual((row['id'], row['state'], row['configured']), ('whatsapp', 'connected', True))
        self.assertEqual(row['connected_number'], '+12025550123')
        self.assertFalse(row['can_connect']); self.assertFalse(row['can_disconnect'])
        self.assertNotIn(SYNTHETIC_SECRET, json.dumps(result))
        self.assertEqual(result['connection_setup']['state'], 'required')
        self.assertEqual(result['configuration_setup'], {'available': True})
        self.assertEqual(result['runtime_setup'], {'available': False})
        self.assertEqual(observer.calls, [('integration_status', self.org, self.agent,
            dict(profile_id='default', actor_id=self.actor))])
        catalog = request('integration_catalog', query='gmail', cursor=None)
        self.assertEqual([row['id'] for row in catalog['items']], ['gmail'])
        self.assertEqual(catalog['connection_setup']['state'], 'required')
        request('integration_configurations'); request('integration_runtime_snapshot')
        other = service.request('integration_status', self.other_org, self.other_agent, actor_id=self.actor)
        self.assertEqual(other['integrations'][0]['state'], 'not_configured')
        for operation in ('whatsapp_connect', 'whatsapp_disconnect'):
            with self.assertRaises(BrokerError) as error: request(operation, idempotency_key=identifier())
            self.assertEqual(error.exception.code, 'integration_unsupported')
        for kwargs in ({'profile_id': 'other'}, {'actor_id': 'bad'}, {'url': 'http://host'}):
            arguments = dict(actor_id=self.actor, **({'profile_id': kwargs['profile_id']} if 'profile_id' in kwargs else {}))
            arguments.update(kwargs)
            with self.assertRaises(BrokerError): service.request('integration_status', self.org, self.agent, **arguments)
        self.assertEqual(len(observer.calls), 1)

    def test_status_observer_preserves_legacy_composio_and_never_receives_mutations(self):
        service, observer = self.observer_service(legacy=True)
        legacy = self.clients[-1]
        base = dict(organization_id=self.org, agent_id=self.agent, profile_id='default',
            integrations=[dict(id='gmail', state='connected', configured=True),
                          dict(id='whatsapp', state='disconnected', configured=True)],
            connection_setup={'configured': True, 'state': 'ready', 'reason_code': None})
        with patch.object(legacy, 'request', return_value=base) as call:
            result = service.request('integration_status', self.org, self.agent, actor_id=self.actor)
            self.assertEqual(result['integrations'][0]['state'], 'connected')
            self.assertEqual(result['integrations'][1], base['integrations'][0])
            self.assertEqual(result['connection_setup'], base['connection_setup'])
            self.assertEqual(base['integrations'][1]['state'], 'disconnected')
            observer.error = BrokerError('broker_unavailable', 503)
            result = service.request('integration_status', self.org, self.agent, actor_id=self.actor)
            self.assertEqual(result['integrations'][0]['reason_code'], 'service_unavailable')
            self.assertEqual(result['integrations'][1], base['integrations'][0])
            for operation in ('whatsapp_connect', 'whatsapp_disconnect'):
                with self.assertRaises(BrokerError):
                    service.request(operation, self.org, self.agent, actor_id=self.actor, idempotency_key=identifier())
            self.assertEqual(call.call_count, 2)
        service.request('integration_catalog', self.org, self.agent, actor_id=self.actor, query='gmail')
        service.request('composio_connect', self.org, self.agent, actor_id=self.actor,
                        integration_id='gmail', idempotency_key=identifier())
        self.assertEqual([call[0] for call in legacy.calls], ['integration_catalog', 'composio_connect'])
        self.assertEqual(len(observer.calls), 2)

    def test_status_observer_rejects_malformed_cross_scope_stale_and_unsafe_payloads(self):
        service, observer = self.observer_service()
        request = lambda: service.request('integration_status', self.org, self.agent, actor_id=self.actor)
        scope = dict(organization_id=self.org, agent_id=self.agent, profile_id='default')
        invalid = [None, {}, dict(scope, integrations=[]), dict(scope, integrations=[observer.row] * 2),
                   dict(scope, integrations=[dict(observer.row, id='gmail')]),
                   dict(scope, organization_id=self.other_org, integrations=[observer.row])]
        for changes in ({'configured': False}, {'state': 'not_configured'}, {'state': 'qr_pending'},
                        {'state': 'unbounded'}, {'can_connect': 1}, {'can_disconnect': None},
                        {'qr_data_url': SYNTHETIC_SECRET}, {'expires_at': '2099-01-01T00:00:00Z'},
                        {'observed_at': 'invalid'}, {'observed_at': datetime.now().isoformat()},
                        {'observed_at': (datetime.now(timezone.utc) - timedelta(minutes=3)).isoformat()},
                        {'reason_code': SYNTHETIC_SECRET}):
            invalid.append(dict(scope, integrations=[dict(observer.row, **changes)]))
        for value in invalid:
            # None is deliberately malformed rather than the fake's normal default.
            observer.result = value if value is not None else []
            with self.subTest(value=value):
                row = request()['integrations'][0]
                self.assertEqual((row['state'], row['configured'], row['reason_code']),
                                 ('error', True, 'service_unavailable'))
                self.assertFalse(row['can_connect']); self.assertFalse(row['can_disconnect'])
                self.assertNotIn(SYNTHETIC_SECRET, json.dumps(row))
        observer.result = None
        for error in (BrokerError('broker_unavailable', 503), OSError('private path')):
            observer.error = error
            self.assertEqual(request()['integrations'][0]['reason_code'], 'service_unavailable')
        observer.error = None
        for state in ('connected', 'disconnected', 'error'):
            observer.row.update(state=state, can_connect=True, can_disconnect=True)
            row = request()['integrations'][0]
            self.assertEqual(row['state'], state)
            self.assertFalse(row['can_connect']); self.assertFalse(row['can_disconnect'])

    def test_native_policy_is_scoped_read_only_and_never_a_configuration_or_legacy_mutation(self):
        service, observer = self.observer_service()
        scope = dict(organization_id=self.org, agent_id=self.agent, profile_id='default')
        observer.result = dict(scope, mode='native', native={}, capabilities={})
        before = service.brokers[(self.org, self.agent)].configuration_store.snapshot()
        result = service.request('whatsapp_native_policy', self.org, self.agent, actor_id=self.actor)
        self.assertEqual(result['mode'], 'native')
        self.assertEqual(observer.calls[-1][0], 'whatsapp_native_policy')
        self.assertEqual(service.brokers[(self.org, self.agent)].configuration_store.snapshot(), before)
        for options in ({'body': {}}, {'idempotency_key': identifier()}):
            with self.assertRaises(BrokerError):
                service.request('whatsapp_native_policy', self.org, self.agent, actor_id=self.actor, **options)
        observer.result['organization_id'] = self.other_org
        with self.assertRaises(BrokerError):
            service.request('whatsapp_native_policy', self.org, self.agent, actor_id=self.actor)
        with self.assertRaises(BrokerError):
            self.request('whatsapp_native_policy')  # No observer configured on this separate service.

    def test_native_group_change_uses_only_the_bound_observer(self):
        service, observer = self.observer_service(legacy=True)
        operation = 'whatsapp_native_group_change'
        body = dict(revision='a' * 64, group_id='120363001234567890@g.us',
                    action='revoke', restrict_groups=False)
        scope = dict(organization_id=self.org, agent_id=self.agent, profile_id='default')
        observer.result = dict(scope, state='pending_restart')
        result = service.request(operation, self.org, self.agent, actor_id=self.actor, body=body)
        self.assertEqual(result, observer.result)
        self.assertEqual(observer.calls, [(operation, self.org, self.agent,
            dict(actor_id=self.actor, profile_id='default', body=body))])
        self.assertEqual(self.clients[-1].calls, [])
        with self.assertRaises(BrokerError):
            service.request(operation, self.other_org, self.other_agent, actor_id=self.actor, body=body)
        self.assertEqual(len(observer.calls), 1)

    def test_contact_change_reaches_only_the_bound_legacy_observer(self):
        service, observer = self.observer_service(legacy=True)
        operation = 'whatsapp_native_contact_change'
        body = dict(revision='a' * 64, phone_number='+5511999990001', action='allow')
        observer.result = dict(organization_id=self.org, agent_id=self.agent, profile_id='default',
                               state='pending_restart')
        for options in ({'body': dict(body, phone_number='*')}, {'body': body, 'idempotency_key': identifier()}):
            with self.assertRaises(BrokerError):
                service.request(operation, self.org, self.agent, actor_id=self.actor, **options)
        self.assertEqual(observer.calls, [])
        self.assertEqual(service.request(operation, self.org, self.agent, actor_id=self.actor, body=body),
                         observer.result)
        self.assertEqual(observer.calls, [(operation, self.org, self.agent,
            dict(actor_id=self.actor, profile_id='default', body=body))])
        self.assertEqual(self.clients[-1].calls, [])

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
        expected = {(self.entry['organization_id'], self.entry['agent_id']): valid['legacy_socket']}
        self.assertEqual(checked_bindings([valid]), expected)
        self.assertEqual(checked_bindings([dict(valid, whatsapp_status_socket='/run/doers-status/broker.sock')]), expected)
        invalid = [None, {}, [], [self.entry, self.entry], [self.entry] * (MAX_BINDINGS + 1),
                   [dict(self.entry, api_key='forbidden')], [dict(self.entry, profile_id='sales')],
                   [dict(self.entry, hermes_home='/home/hermes')], [dict(self.entry, agent_id='invalid')]]
        for path in (None, 'relative/broker.sock', '/tmp/legacy/broker.sock', '/run/broker.sock',
                     '/run/x/other.sock', '/run/x/../y/broker.sock', '/run//x/broker.sock', '/run/x\n/broker.sock'):
            for field in ('legacy_socket', 'whatsapp_status_socket'):
                invalid.append([dict(self.entry, **{field: path})])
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
        directory = next(path for path in target.iterdir() if path.is_dir()); service.close()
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
