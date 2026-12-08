"""Runtime fixtures use temporary SQLite, a fake vault and injected protocols only."""
import base64
import copy
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
from pathlib import Path
import socket
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from backend.integration_configurations import IntegrationConfigurationStore, FileCredentialVault
from backend.integration_runtime import IntegrationRuntime
from backend.integration_protocols import IntegrationProtocols, IntegrationProtocolError, Response
from backend.operations import BrokerError

ORG, AGENT, ACTOR, OTHER = [str(uuid4()) for _ in range(4)]
SCOPE = (ORG, AGENT, 'sales')
FAKE_SECRET = 'LOCAL_TEST_CREDENTIAL_ONLY'
FAKE_TOKEN = 'LOCAL_TEST_OAUTH_ACCESS_ONLY'
FAKE_REFRESH = 'LOCAL_TEST_OAUTH_REFRESH_ONLY'
REDIRECT = 'https://panel.example.com/integrations/oauth/callback'
SCHEMA = {'type': 'object', 'properties': {'text': {'type': 'string', 'minLength': 1, 'maxLength': 40}},
          'required': ['text'], 'additionalProperties': False}


class MemoryVault:
    def __init__(self):
        self.values = {}
    def put(self, value):
        reference = str(uuid4())
        self.values[reference] = copy.deepcopy(value)
        return reference
    def get(self, reference):
        return copy.deepcopy(self.values[reference])
    def delete(self, reference):
        self.values.pop(reference, None)


class FakeProtocols:
    def __init__(self):
        self.calls = []
        self.proof = {'tools': [{'name': 'fixture.read', 'description': 'Local fixture read', 'input_schema': copy.deepcopy(SCHEMA)}]}
        self.result = {'content': [{'type': 'text', 'text': 'local result'}]}
        self.token = {'access_token': FAKE_TOKEN, 'refresh_token': FAKE_REFRESH, 'token_type': 'Bearer', 'expires_in': 120}
        self.on_probe = self.on_execute = self.on_token = None
    def probe(self, config, credentials):
        self.calls.append(('probe', copy.deepcopy(config), copy.deepcopy(credentials)))
        if self.on_probe:
            self.on_probe()
        return copy.deepcopy(self.proof)
    def execute(self, config, credentials, name, arguments):
        self.calls.append(('execute', copy.deepcopy(config), copy.deepcopy(credentials), name, copy.deepcopy(arguments)))
        if self.on_execute:
            self.on_execute()
        return copy.deepcopy(self.result)
    def oauth_token(self, url, form, client_secret=None):
        self.calls.append(('token', url, copy.deepcopy(form), client_secret))
        if self.on_token:
            self.on_token()
        return copy.deepcopy(self.token)


class FakeTransport:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), []
    def request(self, method, url, **kwargs):
        self.calls.append((method, url, copy.deepcopy(kwargs)))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


def response(value, status=200):
    return Response(status, {'Content-Type': 'application/json'}, json.dumps(value).encode())


def configuration(oauth=False, mcp=False):
    settings = {'url': 'https://mcp.example.com/tools', 'transport': 'streamable_http'} if mcp else {'base_url': 'https://api.example.com/v1'}
    if oauth:
        settings = settings if mcp else {}
        settings.update(authorization_url='https://auth.example.com/authorize', token_url='https://auth.example.com/token',
                        redirect_uri=REDIRECT, client_id='local-public-client', scopes='read write')
    return dict(id=None, name='Temporary test integration', kind='mcp' if mcp else 'oauth2' if oauth else 'api',
                auth_type='oauth2' if oauth else 'bearer', settings=settings,
                credentials={'client_secret': FAKE_SECRET} if oauth else {'token': FAKE_SECRET})


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.network = patch.object(socket, 'getaddrinfo', side_effect=AssertionError('network forbidden'))
        self.network.start(); self.addCleanup(self.network.stop)
        connect = patch.object(socket.socket, 'connect', side_effect=AssertionError('network forbidden'))
        connect.start(); self.addCleanup(connect.stop)
        self.database = Path(self.temp.name) / 'runtime.sqlite'
        self.vault = MemoryVault()
        self.store = IntegrationConfigurationStore(self.database, SCOPE, self.vault)
        self.addCleanup(self.store.db.close)
        self.protocols = FakeProtocols()
        self.now = 1000
        self.runtime = IntegrationRuntime(self.store, self.protocols, clock=lambda: self.now, allowed_redirect_uris=[REDIRECT])

    def save(self, config=None, revision=0):
        rows = self.store.mutate(ACTOR, dict(configuration=config or configuration(), expected_revision=revision, idempotency_key=str(uuid4())))['configurations']
        return next(row for row in rows if row['revision'] == revision + 1)

    def add(self, **kwargs):
        return self.save(configuration(**kwargs))['id']

    def call(self, method, identifier, **kwargs):
        return getattr(self.runtime, method)(ACTOR, identifier, 1, idempotency_key=str(uuid4()), **kwargs)

    def authorized(self, **kwargs):
        identifier = self.add(**kwargs)
        auth = self.call('authorize', identifier)
        if kwargs.get('oauth'):
            self.complete(identifier, auth)
        return identifier

    def verified(self, **kwargs):
        identifier = self.authorized(**kwargs)
        self.call('verify', identifier)
        return identifier

    def complete(self, identifier, auth, actor=ACTOR, **kwargs):
        authorization = auth['authorization']
        parameters = parse_qs(urlsplit(authorization['url']).query)
        body = dict(attempt_id=authorization['attempt_id'], state=parameters['state'][0], code='LOCAL_ONE_USE_CODE', idempotency_key=str(uuid4()))
        body.update(kwargs)
        return self.runtime.complete_authorization(actor, identifier, 1, **body)

    def assertError(self, code, callback):
        with self.assertRaises(BrokerError) as error:
            callback()
        self.assertEqual(error.exception.code, code)

    def test_opt_in_states_scope_and_local_disconnect(self):
        identifier = self.add()
        self.assertEqual(self.protocols.calls, [])
        initial = self.runtime.status(ACTOR, identifier)
        self.assertEqual(initial['connection']['state'], 'configured')
        self.assertEqual(tuple(initial[key] for key in ('organization_id', 'agent_id', 'profile_id')), SCOPE)
        self.call('authorize', identifier)
        self.assertEqual(self.runtime.status(ACTOR, identifier)['connection']['state'], 'authorized')
        self.call('verify', identifier)
        self.assertEqual(self.runtime.status(ACTOR, identifier)['connection']['state'], 'verified')
        self.assertEqual(self.runtime.snapshot(ACTOR)['connections'][0]['tool_count'], 1)
        self.assertEqual(self.runtime.snapshot(ACTOR)['connections'][0]['tools'], [])
        result = self.call('disconnect', identifier)
        self.assertEqual(result['connection']['state'], 'disconnected')
        self.assertEqual(result['connection']['tools'], [])
        self.assertEqual(result['revocation'], 'local_only')
        self.assertEqual([call[0] for call in self.protocols.calls], ['probe'])

    def test_no_cross_organization_parent_or_profile_access(self):
        identifier = self.add()
        for scope in ((str(uuid4()), AGENT, 'sales'), (ORG, str(uuid4()), 'sales'), (ORG, AGENT, 'default')):
            store = IntegrationConfigurationStore(self.database, scope, self.vault)
            self.addCleanup(store.db.close)
            runtime = IntegrationRuntime(store, self.protocols)
            self.assertEqual(runtime.snapshot(ACTOR)['connections'], [])
            self.assertError('not_found', lambda: runtime.status(ACTOR, identifier))
        self.assertEqual(self.protocols.calls, [])

    def test_api_and_mcp_dispatch_only_credentials_of_the_configuration_owner(self):
        scopes = [SCOPE, (ORG, AGENT, 'default'), (str(uuid4()), AGENT, SCOPE[2])]
        for mcp in (False, True):
            connections = []
            for idx, scope in enumerate(scopes):
                store = IntegrationConfigurationStore(self.database, scope, self.vault)
                self.addCleanup(store.db.close)
                runtime = IntegrationRuntime(store, self.protocols, clock=lambda: self.now)
                config = configuration(mcp=mcp)
                config['credentials']['token'] = f'LOCAL_FIXTURE_{mcp}_{idx}'
                rows = store.mutate(ACTOR, dict(configuration=config, expected_revision=0,
                                               idempotency_key=str(uuid4())))['configurations']
                identifier = next(row['id'] for row in rows if row['kind'] == config['kind'])
                runtime.authorize(ACTOR, identifier, 1, str(uuid4()))
                runtime.verify(ACTOR, identifier, 1, str(uuid4()))
                connections.append((runtime, identifier, config['credentials']['token']))
            for runtime, owned, secret in connections:
                for _, identifier, _ in connections:
                    def execute():
                        return runtime.execute(ACTOR, identifier, 1, tool_name='fixture.read',
                                               arguments={'text': 'fixture'}, approved=True, idempotency_key=str(uuid4()))
                    calls = len(self.protocols.calls)
                    if identifier != owned:
                        self.assertError('not_found', execute)
                        self.assertEqual(len(self.protocols.calls), calls)
                    else:
                        execute()
                        self.assertEqual(self.protocols.calls[-1][2]['token'], secret)

    def test_oauth_pkce_state_actor_and_single_use(self):
        identifier = self.add(oauth=True)
        auth = self.call('authorize', identifier)
        self.assertEqual(auth['connection']['state'], 'authorization_pending')
        query = parse_qs(urlsplit(auth['authorization']['url']).query)
        self.assertEqual(set(query), {'response_type', 'client_id', 'redirect_uri', 'scope', 'state', 'code_challenge', 'code_challenge_method'})
        self.assertEqual(query['code_challenge_method'], ['S256'])
        self.assertGreaterEqual(len(query['state'][0]), 40)
        self.assertNotIn('verifier', json.dumps(auth))
        self.assertError('integration_authorization_invalid', lambda: self.complete(identifier, auth, actor=OTHER))
        self.assertError('integration_authorization_invalid', lambda: self.complete(identifier, auth, state='x' * 43))
        self.assertEqual(self.protocols.calls, [])
        result = self.complete(identifier, auth)
        token_call = self.protocols.calls[0]
        form = token_call[2]
        challenge = base64.urlsafe_b64encode(hashlib.sha256(form['code_verifier'].encode()).digest()).decode().rstrip('=')
        self.assertEqual(query['code_challenge'], [challenge])
        self.assertEqual(form['redirect_uri'], REDIRECT)
        self.assertEqual(token_call[3], FAKE_SECRET)
        self.assertEqual(result['connection']['state'], 'authorized')
        self.assertError('integration_authorization_invalid', lambda: self.complete(identifier, auth))
        self.assertEqual(len(self.protocols.calls), 1)
        public = json.dumps(result) + '\n'.join(self.store.db.iterdump())
        for secret in (FAKE_SECRET, FAKE_TOKEN, FAKE_REFRESH, form['code_verifier'], form['code'], query['state'][0]):
            self.assertNotIn(secret, public)

    def test_oauth_redirect_deny_by_default_and_expiry(self):
        identifier = self.add(oauth=True)
        runtime = IntegrationRuntime(self.store, self.protocols)
        self.assertError('integration_redirect_not_allowed', lambda: runtime.authorize(ACTOR, identifier, 1, str(uuid4())))
        auth = self.call('authorize', identifier)
        self.now += 601
        self.assertError('integration_authorization_invalid', lambda: self.complete(identifier, auth))
        self.assertEqual(self.protocols.calls, [])

    def test_mcp_resource_binding_in_authorize_exchange_and_refresh(self):
        identifier = self.add(oauth=True, mcp=True)
        auth = self.call('authorize', identifier)
        query = parse_qs(urlsplit(auth['authorization']['url']).query)
        self.assertEqual(query['resource'], ['https://mcp.example.com/tools'])
        self.complete(identifier, auth)
        self.assertEqual(self.protocols.calls[-1][2]['resource'], 'https://mcp.example.com/tools')
        self.now += 121
        self.call('verify', identifier)
        refresh = next(call for call in self.protocols.calls if call[0] == 'token' and call[2]['grant_type'] == 'refresh_token')
        self.assertEqual(refresh[2]['resource'], 'https://mcp.example.com/tools')
        self.assertEqual(self.protocols.calls[-1][2]['access_token'], FAKE_TOKEN)

    def test_failed_code_exchange_consumes_attempt_and_hides_provider_error(self):
        identifier = self.add(oauth=True)
        auth = self.call('authorize', identifier)
        def fail():
            raise BrokerError(FAKE_SECRET, 500)
        self.protocols.on_token = fail
        self.assertError('integration_authorization_failed', lambda: self.complete(identifier, auth))
        self.assertError('integration_authorization_invalid', lambda: self.complete(identifier, auth))
        self.assertEqual(len(self.protocols.calls), 1)
        self.assertNotIn(FAKE_SECRET, json.dumps(self.runtime.snapshot(ACTOR)))

    def test_execution_approval_known_catalog_schema_and_idempotency(self):
        identifier = self.verified()
        self.assertError('integration_approval_required', lambda: self.call('execute', identifier, tool_name='fixture.read', arguments={'text': 'ok'}))
        self.assertError('integration_unknown_tool', lambda: self.call('execute', identifier, tool_name='fixture.other', arguments={'text': 'ok'}, approved=True))
        for arguments in ({}, {'text': ''}, {'text': 'ok', 'extra': True}, {'text': 1}):
            self.assertError('integration_invalid_arguments', lambda: self.call('execute', identifier, tool_name='fixture.read', arguments=arguments, approved=True))
        key = str(uuid4())
        result = self.runtime.execute(ACTOR, identifier, 1, 'fixture.read', {'text': 'ok'}, key, approved=True)
        replay = self.runtime.execute(ACTOR, identifier, 1, 'fixture.read', {'text': 'ok'}, key, approved=True)
        self.assertEqual(result, replay)
        self.assertEqual(result['execution']['status'], 'complete')
        self.assertEqual([call[0] for call in self.protocols.calls], ['probe', 'execute'])
        self.assertError('idempotency_conflict', lambda: self.runtime.execute(ACTOR, identifier, 1, 'fixture.read', {'text': 'changed'}, key, approved=True))
        self.call('disconnect', identifier)
        replay = self.runtime.execute(ACTOR, identifier, 1, 'fixture.read', {'text': 'ok'}, key, approved=True)
        self.assertEqual(replay['connection']['state'], 'disconnected')
        self.assertEqual(replay['connection']['tools'], [])

    def test_ambiguous_execution_never_retries_with_same_or_new_key_after_restart(self):
        identifier = self.verified()
        key = str(uuid4())
        def timeout():
            raise TimeoutError(FAKE_SECRET)
        self.protocols.on_execute = timeout
        run = lambda key: self.runtime.execute(ACTOR, identifier, 1, 'fixture.read', {'text': 'ok'}, key, approved=True)
        self.assertError('integration_execution_uncertain', lambda: run(key))
        self.assertError('integration_execution_uncertain', lambda: run(key))
        self.assertError('integration_execution_uncertain', lambda: run(str(uuid4())))
        self.call('disconnect', identifier)
        self.call('authorize', identifier)
        self.call('verify', identifier)
        restarted = IntegrationConfigurationStore(self.database, SCOPE, self.vault)
        self.addCleanup(restarted.db.close)
        runtime = IntegrationRuntime(restarted, self.protocols)
        self.assertError('integration_execution_uncertain', lambda: runtime.execute(ACTOR, identifier, 1, 'fixture.read', {'text': 'ok'}, str(uuid4()), approved=True))
        self.assertEqual(len([call for call in self.protocols.calls if call[0] == 'execute']), 1)
        self.assertNotIn(FAKE_SECRET, '\n'.join(self.store.db.iterdump()))

    def test_catalog_rejects_unsupported_schema_names_and_secrets(self):
        identifier = self.authorized()
        for change in ({'name': FAKE_SECRET}, {'name': 'bad tool'}, {'input_schema': {'type': 'object', '$ref': 'https://schema.example.com/schema'}},
                       {'input_schema': {'type': 'object', 'description': FAKE_SECRET}},
                       {'input_schema': {'type': 'string', 'properties': {}}}):
            self.protocols.proof = {'tools': [dict(name='fixture.read', description='fixture', input_schema=SCHEMA, **{})]}
            self.protocols.proof['tools'][0].update(change)
            self.assertError('integration_invalid_catalog', lambda: self.call('verify', identifier))
            self.assertEqual(self.runtime.status(ACTOR, identifier)['connection']['tools'], [])
        self.protocols.proof = {'tools': [dict(name='fixture.read', description='contains ' + FAKE_SECRET, input_schema=SCHEMA)]}
        result = self.call('verify', identifier)
        self.assertNotIn(FAKE_SECRET, json.dumps(result))

    def test_result_redacts_nested_keys_values_metadata_and_oauth(self):
        identifier = self.verified(oauth=True)
        self.protocols.result = {'token': 'unknown-private-value', 'metadata': {'echo': FAKE_SECRET + ' ' + FAKE_TOKEN + ' ' + FAKE_REFRESH},
                                 'content': [{'text': 'Authorization: Bearer arbitrary-private-token'}]}
        result = self.call('execute', identifier, tool_name='fixture.read', arguments={'text': 'ok'}, approved=True)
        serialized = json.dumps(result)
        for secret in (FAKE_SECRET, FAKE_TOKEN, FAKE_REFRESH, 'unknown-private-value', 'arbitrary-private-token'):
            self.assertNotIn(secret, serialized)
            self.assertNotIn(secret, '\n'.join(self.store.db.iterdump()))

    def test_changed_revision_discards_late_probe_and_tokens(self):
        identifier = self.authorized(oauth=True)
        other = IntegrationConfigurationStore(self.database, SCOPE, self.vault)
        self.addCleanup(other.db.close)
        def change():
            value = configuration(oauth=True); value.update(id=identifier, credentials={})
            other.mutate(ACTOR, dict(configuration=value, expected_revision=1, idempotency_key=str(uuid4())))
        self.protocols.on_probe = change
        self.assertError('revision_conflict', lambda: self.call('verify', identifier))
        current = self.runtime.status(ACTOR, identifier)['connection']
        self.assertEqual((current['revision'], current['state'], current['tools']), (2, 'configured', []))
        self.assertError('revision_conflict', lambda: self.call('execute', identifier, tool_name='fixture.read', arguments={'text': 'ok'}, approved=True))
        # A second configuration changes during token exchange; late tokens stay unpublished.
        second = self.add(oauth=True)
        auth = self.call('authorize', second)
        def change_second():
            value = configuration(oauth=True); value.update(id=second, credentials={})
            other.mutate(ACTOR, dict(configuration=value, expected_revision=1, idempotency_key=str(uuid4())))
        self.protocols.on_token = change_second
        self.assertError('revision_conflict', lambda: self.complete(second, auth))
        self.assertEqual(self.runtime.status(ACTOR, second)['connection']['state'], 'configured')

    def test_configuration_removed_during_execution_reports_uncertain(self):
        identifier = self.verified()
        other = IntegrationConfigurationStore(self.database, SCOPE, self.vault)
        self.addCleanup(other.db.close)
        self.protocols.on_execute = lambda: other.mutate(ACTOR, dict(expected_revision=1, idempotency_key=str(uuid4())), identifier)
        self.assertError('integration_execution_uncertain', lambda: self.call('execute', identifier, tool_name='fixture.read', arguments={'text': 'ok'}, approved=True))
        self.assertEqual(self.runtime.snapshot(ACTOR)['connections'], [])

    def test_refresh_serializes_across_runtime_instances(self):
        identifier = self.verified(oauth=True)
        self.now += 121
        other_store = IntegrationConfigurationStore(self.database, SCOPE, self.vault)
        self.addCleanup(other_store.db.close)
        other = IntegrationRuntime(other_store, self.protocols, clock=lambda: self.now)
        entered, release = threading.Event(), threading.Event()
        def block():
            entered.set()
            self.assertTrue(release.wait(5))
        self.protocols.on_token = block
        with ThreadPoolExecutor(max_workers=2) as executor:
            future = executor.submit(self.runtime.verify, ACTOR, identifier, 1, str(uuid4()))
            self.assertTrue(entered.wait(5))
            self.assertError('integration_operation_pending', lambda: other.verify(ACTOR, identifier, 1, str(uuid4())))
            release.set()
            self.assertEqual(future.result(5)['connection']['state'], 'verified')
        self.assertEqual(len([call for call in self.protocols.calls if call[0] == 'token' and call[2]['grant_type'] == 'refresh_token']), 1)

    def test_oversize_and_deep_arguments_and_oversize_catalog_are_bounded(self):
        identifier = self.verified()
        self.assertError('integration_invalid_input', lambda: self.call('execute', identifier, tool_name='fixture.read', arguments={'text': 'x' * 5000}, approved=True))
        self.protocols.proof = {'tools': [{'name': 'tool' + str(index), 'description': 'x' * 1000, 'input_schema': SCHEMA} for index in range(6)]}
        self.assertError('integration_invalid_input', lambda: self.call('verify', identifier))
        schema = {'type': 'object', 'properties': {}}
        child = schema
        for index in range(10):
            child['properties']['deep'] = {'type': 'object', 'properties': {}}
            child = child['properties']['deep']
        self.protocols.proof = {'tools': [{'name': 'fixture.deep', 'input_schema': schema}]}
        self.assertError('integration_invalid_catalog', lambda: self.call('verify', identifier))

    def test_file_vault_permissions_and_sqlite_are_secret_free(self):
        vault = FileCredentialVault(Path(self.temp.name) / 'private')
        store = IntegrationConfigurationStore(Path(self.temp.name) / 'file-runtime.sqlite', SCOPE, vault)
        self.addCleanup(store.db.close)
        runtime = IntegrationRuntime(store, self.protocols, clock=lambda: self.now, allowed_redirect_uris=[REDIRECT])
        item = store.mutate(ACTOR, dict(configuration=configuration(oauth=True), expected_revision=0, idempotency_key=str(uuid4())))['configurations'][0]
        auth = runtime.authorize(ACTOR, item['id'], 1, str(uuid4()))
        state = parse_qs(urlsplit(auth['authorization']['url']).query)['state'][0]
        runtime.complete_authorization(ACTOR, item['id'], 1, auth['authorization']['attempt_id'], state, 'LOCAL_ONE_USE_CODE', str(uuid4()))
        runtime.verify(ACTOR, item['id'], 1, str(uuid4()))
        serialized = '\n'.join(store.db.iterdump())
        for secret in (FAKE_SECRET, FAKE_TOKEN, FAKE_REFRESH, state, 'LOCAL_ONE_USE_CODE'):
            self.assertNotIn(secret, serialized)
            self.assertNotIn(secret.encode(), (Path(self.temp.name) / 'file-runtime.sqlite').read_bytes())
        runtime.disconnect(ACTOR, item['id'], 1, str(uuid4()))
        for path in vault.directory.iterdir():
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertNotIn(FAKE_TOKEN, path.read_text())
            self.assertNotIn(FAKE_REFRESH, path.read_text())

    def test_real_protocol_api_catalog_query_body_and_execution(self):
        fake = FakeTransport([response({'healthy': True}), response({'created': True, 'token': 'PRIVATE_RESULT'})])
        self.runtime = IntegrationRuntime(self.store, IntegrationProtocols(fake))
        identifier = self.authorized()
        verified = self.call('verify', identifier)
        self.assertEqual(verified['connection']['tools'][0]['name'], 'request')
        result = self.call('execute', identifier, tool_name='request', approved=True,
                           arguments={'method': 'POST', 'path': 'things', 'query': {'q': ['a', 'b']}, 'body': {'x': 1}})
        self.assertEqual(result['execution']['status'], 'complete')
        self.assertEqual(fake.calls[0][0], 'GET')
        self.assertEqual(fake.calls[1][0:2], ('POST', 'https://api.example.com/v1/things?q=a&q=b'))
        self.assertEqual(fake.calls[1][2]['json_body'], {'x': 1})
        self.assertEqual(fake.calls[1][2]['headers']['Authorization'], 'Bearer ' + FAKE_SECRET)
        self.assertNotIn('PRIVATE_RESULT', json.dumps(result))

    def test_real_protocol_oauth_token_probe_and_execution_use_access_token(self):
        fake = FakeTransport([response({'access_token': FAKE_TOKEN, 'refresh_token': FAKE_REFRESH, 'token_type': 'Bearer', 'expires_in': 120}),
                              response({'healthy': True}), response({'records': [1, 2]})])
        self.runtime = IntegrationRuntime(self.store, IntegrationProtocols(fake), allowed_redirect_uris=[REDIRECT], clock=lambda: self.now)
        value = configuration(oauth=True)
        value['settings']['resource_url'] = 'https://api.example.com/v1'
        identifier = self.save(value)['id']
        auth = self.call('authorize', identifier)
        self.complete(identifier, auth)
        self.call('verify', identifier)
        result = self.call('execute', identifier, tool_name='request', approved=True,
                           arguments={'method': 'GET', 'path': 'records', 'query': {'page': 1}})
        self.assertEqual(result['execution']['result']['data']['records'], [1, 2])
        self.assertEqual(fake.calls[0][1], 'https://auth.example.com/token')
        for call in fake.calls[1:]:
            self.assertEqual(call[2]['headers']['Authorization'], 'Bearer ' + FAKE_TOKEN)
        for secret in (FAKE_SECRET, FAKE_TOKEN, FAKE_REFRESH):
            self.assertNotIn(secret, json.dumps(result))

    def test_real_protocol_probe_auth_failures_require_authorization(self):
        for status in (401, 403, 500):
            fake = FakeTransport([response({'error': FAKE_SECRET}, status)])
            self.runtime = IntegrationRuntime(self.store, IntegrationProtocols(fake))
            identifier = self.authorized()
            expected = 'integration_authorization_required' if status in (401, 403) else 'integration_verification_failed'
            self.assertError(expected, lambda: self.call('verify', identifier))
            current = self.runtime.status(ACTOR, identifier)['connection']
            self.assertEqual(current['verification'], 'not_verified')
            self.assertEqual(current['tools'], [])
            self.assertEqual(current['error'], expected)

    def test_wildcard_empty_and_boolean_schema_are_strict_and_bounded(self):
        identifier = self.authorized()
        schema = {'type': 'object', 'properties': {'body': {}, 'anything': True, 'denied': False},
                  'additionalProperties': False}
        self.protocols.proof = {'tools': [{'name': 'fixture.read', 'input_schema': schema}]}
        self.call('verify', identifier)
        self.assertError('integration_invalid_arguments', lambda: self.call('execute', identifier, tool_name='fixture.read',
                         arguments={'denied': None}, approved=True))
        result = self.call('execute', identifier, tool_name='fixture.read', arguments={'body': {'nested': [1, True, None]}, 'anything': 'ok'}, approved=True)
        self.assertEqual(result['execution']['status'], 'complete')
        for unsupported in ({'description': 'missing type'}, {'minLength': 1}, {'type': 'object', '$ref': 'https://schema.example.com/spec'}):
            self.protocols.proof = {'tools': [{'name': 'fixture.read', 'input_schema': {'type': 'object', 'properties': {'body': unsupported}}}]}
            self.assertError('integration_invalid_catalog', lambda: self.call('verify', identifier))
        self.protocols.proof = {'tools': [{'name': 'fixture.read', 'input_schema': True}]}
        self.call('verify', identifier)
        deep = {}
        cursor = deep
        for _ in range(15):
            cursor['next'] = {}
            cursor = cursor['next']
        self.assertError('integration_invalid_input', lambda: self.call('execute', identifier, tool_name='fixture.read', arguments=deep, approved=True))


if __name__ == '__main__':
    unittest.main()
