"""Only temporary storage and MockTransport; no remote systems or credentials."""
import copy
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import socket
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from backend.app import create_app
from backend import test_platform as fixtures
from backend.integration_configurations import (FileCredentialVault, IntegrationConfigurationStore,
    MAX_BODY, MAX_CONFIGURATIONS, MAX_VAULT_BYTES, change_body, public_snapshot, public_url)
from backend.operations import BrokerError
from backend.tenant_integration_broker import IntegrationBroker

SCOPE = (fixtures.ORG_A, fixtures.AGENT_A, 'default')
SECRET = 'FAKE_SECRET_FOR_LOCAL_TESTS_ONLY'


class MemoryVault:
    def __init__(self): self.values = {}
    def put(self, value):
        key = str(uuid4()); self.values[key] = copy.deepcopy(value); return key
    def get(self, key): return copy.deepcopy(self.values[key])
    def delete(self, key): self.values.pop(key, None)


def config(kind='api', auth='api_key', **changes):
    settings = {'base_url': 'https://api.example.com/v1', 'header_name': 'X-API-Key'}
    credentials = {'api_key': SECRET}
    if auth == 'none': credentials = {}; settings.pop('header_name')
    if auth == 'bearer': credentials = {'token': SECRET}; settings.pop('header_name')
    if auth == 'basic': credentials = {'username': 'fake-user', 'password': SECRET}; settings.pop('header_name')
    if kind == 'mcp': settings = {'url': 'https://mcp.example.com/tools', 'transport': 'streamable_http'}
    if auth == 'oauth2':
        settings = {} if kind == 'oauth2' else settings
        settings.update(authorization_url='https://auth.example.com/authorize', token_url='https://auth.example.com/token',
                        client_id='public-client-id', scopes='read write', redirect_uri='https://panel.example.com/callback')
        credentials = {'client_secret': SECRET}
    return dict(id=None, name='Local fixture', kind=kind, auth_type=auth, settings=settings, credentials=credentials, **changes)


def body(value=None, revision=0, key=None):
    return dict(idempotency_key=key or str(uuid4()), expected_revision=revision, configuration=value or config())


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.database = Path(self.temp.name) / 'configuration.sqlite'
        self.vault = MemoryVault()
        self.store = IntegrationConfigurationStore(self.database, SCOPE, self.vault)
        self.addCleanup(self.store.db.close)

    def save(self, request=None):
        return self.store.mutate(fixtures.USER_A, request or body())

    def test_lifecycle_cas_idempotence_restart_and_no_sqlite_secrets(self):
        request = body()
        initial = self.save(request)
        item = initial['configurations'][0]
        self.assertEqual((item['state'], item['verification'], item['revision']), ('configured', 'not_verified', 1))
        self.assertEqual(item['secret_fields_set'], ['api_key'])
        self.assertNotIn(SECRET, json.dumps(initial))
        self.assertEqual(self.save(request), initial)
        restart = IntegrationConfigurationStore(self.database, SCOPE, self.vault); self.addCleanup(restart.db.close)
        self.assertEqual(restart.mutate(fixtures.USER_A, request), initial)
        changed = copy.deepcopy(request); changed['configuration']['credentials']['api_key'] = 'different-fake-secret'
        with self.assertRaises(BrokerError) as error: self.save(changed)
        self.assertEqual(error.exception.code, 'idempotency_conflict')
        edit = config(); edit.update(id=item['id'], name='Edited', credentials={})
        updated = self.save(body(edit, revision=1))['configurations'][0]
        self.assertEqual(updated['revision'], 2)
        self.assertEqual(updated['secret_fields_set'], ['api_key'])
        with self.assertRaises(BrokerError) as error: self.save(body(edit, revision=1))
        self.assertEqual(error.exception.code, 'revision_conflict')
        removal = {'idempotency_key': str(uuid4()), 'expected_revision': 2}
        self.assertEqual(self.store.mutate(fixtures.USER_A, removal, item['id'])['configurations'], [])
        self.assertEqual(self.store.mutate(fixtures.USER_A, removal, item['id'])['configurations'], [])
        self.assertNotIn(SECRET, '\n'.join(self.store.db.iterdump()))
        self.assertNotIn(SECRET.encode(), self.database.read_bytes())
        self.assertFalse(any(value.get('api_key') == SECRET for value in self.vault.values.values()))

    def test_all_auth_schemes_remain_unverified_and_public_oauth_client_supported(self):
        cases = [('api', 'none'), ('api', 'api_key'), ('api', 'bearer'), ('api', 'basic'), ('oauth2', 'oauth2'),
                 ('mcp', 'none'), ('mcp', 'api_key'), ('mcp', 'bearer'), ('mcp', 'oauth2')]
        for kind, auth in cases:
            with self.subTest(kind=kind, auth=auth):
                value = config(kind, auth)
                if auth == 'oauth2': value['credentials'] = {}
                result = self.save(body(value))
                row = next(row for row in result['configurations'] if row['name'] == value['name'] and row['kind'] == kind and row['auth_type'] == auth)
                self.assertEqual(row['state'], 'configured'); self.assertEqual(row['verification'], 'not_verified')
        self.assertNotIn(SECRET, json.dumps(self.store.snapshot()))

    def test_idempotent_replay_returns_current_snapshot_after_other_mutations(self):
        create = body()
        first = self.save(create)['configurations'][0]
        second = self.save(body(config(auth='none')))
        self.assertEqual(self.save(create), second)
        self.assertEqual(len(self.save(create)['configurations']), 2)
        edit = config(); edit.update(id=first['id'], name='Edited after create', credentials={})
        self.save(body(edit, revision=1))
        replay = self.save(create)
        self.assertEqual(next(row for row in replay['configurations'] if row['id'] == first['id'])['revision'], 2)
        remove = {'idempotency_key': str(uuid4()), 'expected_revision': 2}
        self.store.mutate(fixtures.USER_A, remove, first['id'])
        current = self.save(body(config(auth='bearer')))
        self.assertEqual(self.store.mutate(fixtures.USER_A, remove, first['id']), current)
        self.assertEqual(self.save(create), current)
        self.assertNotIn(first['id'], [row['id'] for row in current['configurations']])

    def test_scope_isolation_and_missing_vault_fail_closed(self):
        self.save()
        for scope in ((fixtures.ORG_B, fixtures.AGENT_A, 'default'), (fixtures.ORG_A, fixtures.AGENT_B, 'default'),
                      (fixtures.ORG_A, fixtures.AGENT_A, 'sales')):
            other = IntegrationConfigurationStore(self.database, scope, self.vault); self.addCleanup(other.db.close)
            self.assertEqual(other.snapshot()['configurations'], [])
        other = IntegrationConfigurationStore(self.database, SCOPE); self.addCleanup(other.db.close)
        self.assertFalse(other.snapshot()['available'])
        with self.assertRaises(BrokerError) as error: other.mutate(fixtures.USER_A, body())
        self.assertEqual(error.exception.code, 'configuration_unavailable')

    def test_cas_serializes_concurrent_store_instances(self):
        item = self.save()['configurations'][0]
        other = IntegrationConfigurationStore(self.database, SCOPE, self.vault)
        self.addCleanup(other.db.close)
        value = config(); value.update(id=item['id'], credentials={})
        def save(store):
            try:
                return store.mutate(fixtures.USER_A, body(value, revision=1))['configurations'][0]['revision']
            except BrokerError as error:
                return error.code
        with ThreadPoolExecutor(max_workers=2) as executor:
            results = list(executor.map(save, (self.store, other)))
        self.assertCountEqual(results, [2, 'revision_conflict'])
        self.assertEqual(self.store.snapshot()['configurations'][0]['revision'], 2)

    def test_missing_required_credentials_and_auth_switch_never_reuse_old_values(self):
        for auth in ('api_key', 'bearer', 'basic'):
            value = config(auth=auth); value['credentials'] = {}
            with self.assertRaises(BrokerError): self.save(body(value))
        item = self.save()['configurations'][0]
        value = config(auth='bearer'); value.update(id=item['id'], credentials={})
        with self.assertRaises(BrokerError): self.save(body(value, revision=1))
        self.assertEqual(self.store.snapshot()['configurations'][0]['revision'], 1)

    def test_destination_change_requires_new_mandatory_credentials(self):
        for kind, auth, destination in [('api', 'api_key', 'base_url'), ('api', 'bearer', 'base_url'),
                                        ('api', 'basic', 'base_url'), ('mcp', 'api_key', 'url')]:
            with self.subTest(kind=kind, auth=auth):
                value = config(kind, auth)
                result = self.save(body(value))
                item = next(row for row in result['configurations'] if row['kind'] == kind and row['auth_type'] == auth)
                value.update(id=item['id'], credentials={})
                value['settings'][destination] = 'https://different.example.com/v2'
                with self.assertRaises(BrokerError) as error: self.save(body(value, revision=1))
                self.assertEqual(error.exception.code, 'invalid_change')
                # Reentering credentials authorizes saving the new destination.
                value['credentials'] = config(kind, auth)['credentials']
                result = self.save(body(value, revision=1))
                updated = next(row for row in result['configurations'] if row['id'] == item['id'])
                self.assertEqual(updated['revision'], 2)
                self.assertEqual(updated['settings'][destination], 'https://different.example.com/v2')
        initial = self.save()['configurations']
        item = next(row for row in initial if row['kind'] == 'api' and row['auth_type'] == 'api_key' and row['revision'] == 1)
        value = config('mcp'); value.update(id=item['id'], credentials={})
        with self.assertRaises(BrokerError): self.save(body(value, revision=1))

    def test_oauth_destination_change_drops_optional_client_secret(self):
        for field in ('authorization_url', 'token_url', 'client_id', 'redirect_uri'):
            with self.subTest(field=field):
                value = config('oauth2', 'oauth2')
                before_ids = {row['id'] for row in self.store.snapshot()['configurations']}
                result = self.save(body(value))
                item = next(row for row in result['configurations'] if row['id'] not in before_ids)
                value.update(id=item['id'], credentials={})
                value['settings'][field] = 'other-public-client' if field == 'client_id' else 'https://different.example.com/oauth'
                result = self.save(body(value, revision=1))
                updated = next(row for row in result['configurations'] if row['id'] == item['id'])
                self.assertEqual(updated['secret_fields_set'], [])

    def test_nondestination_settings_changes_preserve_credentials(self):
        for kind, auth, changes in [('api', 'api_key', {'header_name': 'X-Other-Key'}),
                                    ('mcp', 'api_key', {'transport': 'sse', 'header_name': 'X-Other-Key'}),
                                    ('oauth2', 'oauth2', {'scopes': 'read write offline'})]:
            with self.subTest(kind=kind, auth=auth):
                value = config(kind, auth)
                result = self.save(body(value))
                item = next(row for row in result['configurations'] if row['kind'] == kind and row['auth_type'] == auth)
                value.update(id=item['id'], credentials={}); value['settings'].update(changes)
                result = self.save(body(value, revision=1))
                updated = next(row for row in result['configurations'] if row['id'] == item['id'])
                self.assertEqual(updated['secret_fields_set'], ['client_secret'] if auth == 'oauth2' else ['api_key'])

    def test_limit_and_private_vault_failure_are_atomic(self):
        for _ in range(MAX_CONFIGURATIONS): self.save()
        with self.assertRaises(BrokerError) as error: self.save()
        self.assertEqual(error.exception.code, 'configuration_limit')
        previous = self.store.snapshot()
        value = config(); value['id'] = previous['configurations'][0]['id']
        with patch.object(self.vault, 'put', side_effect=OSError(SECRET)):
            with self.assertRaises(BrokerError) as error: self.save(body(value, revision=1))
        self.assertNotIn(SECRET, str(error.exception))
        self.assertEqual(self.store.snapshot(), previous)

    def test_url_validation_and_unknown_fields_without_dns_or_network(self):
        invalid_urls = ['http://api.example.com', 'https://localhost', 'https://localhost.example', 'https://a.local',
            'https://127.0.0.1', 'https://10.1.1.1', 'https://169.254.169.254/latest', 'https://[::1]',
            'https://[fc00::1]', 'https://2130706433', 'https://127.1', 'https://0x7f000001',
            'https://api.example.com?token=fake', 'https://api.example.com#fragment',
            'https://user:fake@api.example.com', 'https://api.example.com\\@localhost', 'https://api.example.com/%0a',
            'https://api.example.com:99999']
        with patch.object(socket, 'getaddrinfo', side_effect=AssertionError('No DNS permitted')):
            for url in invalid_urls:
                with self.subTest(url=url), self.assertRaises(ValueError): public_url(url)
            self.assertEqual(public_url('https://api.example.com/v1'), 'https://api.example.com/v1')
        for mutate in (lambda v: v.update(command='shell'), lambda v: v['settings'].update(headers={'Authorization': SECRET}),
                       lambda v: v['credentials'].update(unknown=SECRET), lambda v: v.update(kind='shell'),
                       lambda v: v['settings'].update(base_url='https://localhost'), lambda v: v.update(name='bad\nname')):
            value = config(); mutate(value)
            with self.assertRaises(ValueError): change_body(body(value))
        for revision in (True, -1, 1.5, '0', 2147483648):
            with self.assertRaises(ValueError): change_body(body(revision=revision))
        value = config(); value['credentials']['api_key'] = '\U0001f680' * 2048
        with self.assertRaises(ValueError): change_body(body(value))

    def test_projection_rebuilds_allowlist_rejects_scope_state_and_invalid_public_fields(self):
        result = self.save()
        row = result['configurations'][0]
        row.update(credentials={'api_key': SECRET}, credential_ref='/private/vault', unexpected=SECRET)
        projected = public_snapshot(result, SCOPE, 'viewer')
        self.assertTrue(projected['read_only']); self.assertNotIn(SECRET, json.dumps(projected))
        self.assertNotIn('credential_ref', json.dumps(projected))
        for key, value in (('state', 'connected'), ('verification', 'verified'), ('revision', True), ('secret_fields_set', ['password'])):
            changed = copy.deepcopy(result); changed['configurations'][0][key] = value
            with self.assertRaises(BrokerError): public_snapshot(changed, SCOPE, 'owner')
        changed = copy.deepcopy(result); changed['profile_id'] = 'other'
        with self.assertRaises(BrokerError): public_snapshot(changed, SCOPE, 'owner')


class FileVaultTests(unittest.TestCase):
    def test_atomic_private_files_restart_and_remove(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / 'private-vault'
            vault = FileCredentialVault(root)
            reference = vault.put({'token': SECRET})
            self.assertEqual(root.stat().st_mode & 0o777, 0o700)
            self.assertEqual((root / reference).stat().st_mode & 0o777, 0o600)
            self.assertEqual(FileCredentialVault(root).get(reference), {'token': SECRET})
            self.assertEqual([path.name for path in root.iterdir()], [reference])
            vault.delete(reference); self.assertFalse(list(root.iterdir()))
            with self.assertRaises(ValueError): vault.get('../outside')
            link = Path(directory) / 'link'; link.symlink_to(root, target_is_directory=True)
            with self.assertRaises(BrokerError): FileCredentialVault(link)

    def test_file_symlinks_are_not_followed(self):
        with tempfile.TemporaryDirectory() as directory:
            vault = FileCredentialVault(Path(directory) / 'private-vault')
            reference = str(uuid4()); target = Path(directory) / 'fixture-secret'; target.write_text('{}')
            (vault.directory / reference).symlink_to(target)
            with self.assertRaises(OSError): vault.get(reference)

    def test_get_rejects_nonprivate_nonregular_and_oversized_files(self):
        with tempfile.TemporaryDirectory() as directory:
            vault = FileCredentialVault(Path(directory) / 'private-vault')
            reference = vault.put({'token': SECRET})
            path = vault.directory / reference
            for mode in (0o644, 0o640, 0o400, 0o1600):
                path.chmod(mode)
                with self.subTest(mode=mode), self.assertRaises(BrokerError): vault.get(reference)
            path.chmod(0o600)
            self.assertEqual(vault.get(reference), {'token': SECRET})
            path.write_bytes(b'x' * (MAX_VAULT_BYTES + 1))
            with self.assertRaises(BrokerError): vault.get(reference)
            path.unlink(); path.mkdir(mode=0o600)
            with self.assertRaises(BrokerError): vault.get(reference)
            path.rmdir(); os.mkfifo(path, mode=0o600)
            with self.assertRaises(BrokerError): vault.get(reference)
            with self.assertRaises(BrokerError): vault.put({'token': 'x' * MAX_VAULT_BYTES})


class ConfigurationAPI(unittest.TestCase):
    def setUp(self):
        self.base = fixtures.PlatformTests(); self.base.setUp(); self.addCleanup(self.base.tearDown)
        original = self.base.upstream
        self.owner = True
        def upstream(request):
            result = original(request)
            if request.url.path == '/rest/v1/memberships' and result.status_code == 200 and self.owner and request.headers['authorization'] == 'Bearer token-a':
                return httpx.Response(200, json=[dict(row, role='owner') for row in result.json()])
            return result
        self.base.gateway.transport = httpx.MockTransport(upstream)
        self.vault = MemoryVault()
        self.store = IntegrationConfigurationStore(Path(self.base.temp.name) / 'configs.sqlite', SCOPE, self.vault)
        self.addCleanup(self.store.db.close)
        class Bridge:
            def status(self):
                return dict(state='disconnected', configured=True, expires_at=None, qr_data_url=None, can_connect=True, can_disconnect=False)
            def connect(self): raise AssertionError('Activation forbidden')
            def disconnect(self): raise AssertionError('Activation forbidden')
        self.broker = IntegrationBroker(dict(zip(('organization_id', 'agent_id'), SCOPE)), Path(self.base.temp.name) / 'broker.sqlite', Bridge(), configuration_store=self.store)
        self.addCleanup(self.broker.db.close)
        self.calls = []
        fixture = self
        class Client:
            def request(self, operation, org, agent, **kwargs):
                fixture.calls.append((operation, org, agent, kwargs))
                return fixture.broker.request(operation, org, agent, **kwargs)
        self.missing = False
        class Bindings:
            def integration_client(self, org, agent): return None if fixture.missing else Client()
        self.client = TestClient(create_app(settings=self.base.settings, gateway=self.base.gateway, bindings=Bindings()), base_url='http://127.0.0.1:4187')
        self.addCleanup(self.client.close)
        self.path = '/api/agents/' + fixtures.AGENT_A + '/integrations/configurations'
        self.query = '?organization_id=' + fixtures.ORG_A + '&profile_id=default'
        self.headers = self.base.headers() | {'Origin': 'http://127.0.0.1:4187'}

    def post(self, value=None, suffix='', headers=None):
        return self.client.post(self.path + suffix + self.query, json=value or body(), headers=headers or self.headers)

    def test_full_app_save_get_edit_remove_and_idempotence(self):
        request = body()
        response = self.post(request)
        self.assertEqual(response.status_code, 200, response.text)
        item = response.json()['configurations'][0]
        self.assertFalse(response.json()['read_only']); self.assertTrue(response.json()['available'])
        self.assertEqual(self.post(request).json(), response.json())
        get = self.client.get(self.path + self.query, headers=self.headers)
        self.assertEqual(get.json(), response.json()); self.assertEqual(get.headers['cache-control'], 'no-store')
        self.assertNotIn(SECRET, get.text); self.assertNotIn('credential_ref', get.text)
        edit = config(); edit.update(id=item['id'], name='Edited', credentials={})
        self.assertEqual(self.post(body(edit, 1)).json()['configurations'][0]['revision'], 2)
        self.assertEqual(self.post(body(edit, 1)).status_code, 409)
        remove = {'idempotency_key': str(uuid4()), 'expected_revision': 2}
        self.assertEqual(self.post(remove, '/' + item['id'] + '/remove').json()['configurations'], [])
        self.assertEqual(self.post(remove, '/' + item['id'] + '/remove').status_code, 200)
        self.assertTrue(all(call[3]['profile_id'] == 'default' for call in self.calls))

    def test_roles_scope_named_profiles_and_missing_store(self):
        self.owner = False
        response = self.client.get(self.path + self.query, headers=self.headers)
        self.assertTrue(response.json()['read_only'])
        before = len(self.calls); self.assertEqual(self.post().status_code, 403); self.assertEqual(len(self.calls), before)
        self.owner = True
        for path in ((self.path + self.query).replace(fixtures.ORG_A, fixtures.ORG_B),
                     (self.path + self.query).replace(fixtures.AGENT_A, fixtures.AGENT_B)):
            self.assertEqual(self.client.get(path, headers=self.headers).status_code, 404)
        response = self.client.get(self.path + self.query.replace('default', 'sales'), headers=self.headers)
        self.assertEqual(response.status_code, 409); self.assertEqual(response.json()['detail']['code'], 'profile_unsupported')
        self.missing = True
        response = self.client.get(self.path + self.query, headers=self.headers)
        self.assertEqual((response.json()['configurations'], response.json()['available']), ([], False))
        self.assertEqual(self.post().status_code, 503)
        self.missing = False; self.broker.configuration_store = None
        self.assertFalse(self.client.get(self.path + self.query, headers=self.headers).json()['available'])

    def test_capability_is_explicit_and_validated_without_changing_connections(self):
        path = self.path.removesuffix('/configurations')
        result = self.client.get(path + self.query, headers=self.headers)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()['configuration_setup'], {'available': True})
        self.broker.configuration_store = None
        self.assertFalse(self.client.get(path + self.query, headers=self.headers).json()['configuration_setup']['available'])
        from backend.tenant_integrations import public_snapshot as connection_projection
        data = self.broker.request('integration_status', *SCOPE[:2], profile_id=SCOPE[2], actor_id=fixtures.USER_A)
        data.pop('configuration_setup')
        self.assertFalse(connection_projection(data, SCOPE, 'owner')['configuration_setup']['available'])
        data['configuration_setup'] = {'available': 'yes'}
        with self.assertRaises(BrokerError): connection_projection(data, SCOPE, 'owner')

    def test_full_app_boundary_exact_paths_limit_content_type_and_no_secret_errors(self):
        self.assertEqual(self.client.post(self.path + self.query, json=body(), headers=self.base.headers()).status_code, 400)
        self.assertEqual(self.client.post(self.path + self.query, content='{}', headers=self.headers | {'Content-Type': 'text/plain'}).status_code, 400)
        self.assertEqual(self.client.post(self.path + self.query, content='x' * (MAX_BODY + 1), headers=self.headers | {'Content-Type': 'application/json'}).status_code, 400)
        response = self.client.post(self.path + self.query, content='x' * (MAX_BODY + 1), headers=self.headers | {'Content-Type': 'application/json', 'Content-Length': '2'})
        self.assertEqual(response.status_code, 413)
        for suffix in ('/test', '/' + str(uuid4()) + '/activate', '/' + str(uuid4()) + '/remove/extra'):
            self.assertEqual(self.post(suffix=suffix).status_code, 405)
        value = config(); value['settings']['headers'] = {'Authorization': SECRET}
        response = self.post(body(value)); self.assertEqual(response.status_code, 400); self.assertNotIn(SECRET, response.text)
        value = config(); value['credentials'] = {'token': SECRET}
        response = self.post(body(value)); self.assertEqual(response.status_code, 400); self.assertNotIn(SECRET, response.text)
        self.assertEqual(self.calls, [])

    def test_broker_revalidates_scope_fields_before_storage(self):
        for kwargs in ({'profile_id': 'sales'}, {'url': 'https://api.example.com'}, {'body': body(), 'home': '/private'}):
            with self.assertRaises(BrokerError):
                self.broker.request('integration_configurations', *SCOPE[:2], actor_id=fixtures.USER_A, **kwargs)
        with self.assertRaises(BrokerError):
            self.broker.request('integration_configuration_save', fixtures.ORG_B, fixtures.AGENT_A, actor_id=fixtures.USER_A, body=body())
        self.assertEqual(self.store.snapshot()['configurations'], [])


if __name__ == '__main__':
    unittest.main()
