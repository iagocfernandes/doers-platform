import base64
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from backend.operations import BrokerError
from backend.integration_protocols import Response
from backend.supabase_mcp import (SupabaseMCP, ISSUER, AUTHORIZE, TOKEN, REGISTER,
    METADATA, MCP, RESOURCE_METADATA, SCOPES)

ACTOR = '11111111-1111-4111-8111-111111111111'
OTHER = '22222222-2222-4222-8222-222222222222'
SCOPE = ('33333333-3333-4333-8333-333333333333', '44444444-4444-4444-8444-444444444444', 'steve')
PROJECT = 'abcdefghijklmnopqrst'
SECOND_PROJECT = 'zyxwvutsrqponmlkjihg'
PROJECTS = {PROJECT: 'doers-agents', SECOND_PROJECT: 'fazenda-tijao'}
CALLBACK = 'https://doers.example.org/integrations/oauth/callback'
ACCESS = 'private-access-token'
REFRESH = 'private-refresh-token'
CLIENT_SECRET = 'private-client-secret'


class FakeTransport:
    def __init__(self):
        self.calls = []
        self.access = ACCESS
        self.refresh = REFRESH
        self.bad_scope = False
        self.registration_scope = SCOPES
        self.minimal_registration = False
        self.omit_token_scope = False
        self.bad_resource = False
        self.bad_issuer = False
        self.audience = None
        self.read_error = False
        self.reject_token = False
        self.reject_mcp = False
        self.sse = False
        self.rows = [{'name': 'public.todos', 'rows': 50, 'columns': [{'secret': 'not public'}], 'comment': 'private comment'}]
        self.refresh_count = 0

    def request(self, method, url, **kwargs):
        self.calls.append((method, url, kwargs))
        status = 200
        headers = {'Content-Type': 'application/json'}
        if url.startswith(RESOURCE_METADATA + '?'):
            result = {'resource': url.replace(RESOURCE_METADATA, MCP) if not self.bad_resource else MCP,
                'authorization_servers': [ISSUER], 'scopes_supported': ['database:read', 'secrets:read']}
        elif url == METADATA:
            result = {'issuer': 'https://evil.example' if self.bad_issuer else ISSUER,
                'authorization_endpoint': AUTHORIZE, 'token_endpoint': TOKEN, 'registration_endpoint': REGISTER,
                'code_challenge_methods_supported': ['S256'], 'token_endpoint_auth_methods_supported': ['client_secret_post']}
        elif url == REGISTER:
            result = dict(kwargs['json_body'], client_id='client-id', client_secret=CLIENT_SECRET, scope=self.registration_scope)
            if self.minimal_registration:
                # Actual public Supabase DCR response observed 2026-11-18, redacted.
                result = {'client_id': 'client-id', 'client_secret': CLIENT_SECRET,
                    'client_secret_expires_at': 0, 'id': 'registration-id', 'redirect_uris': [CALLBACK]}
            status = 201
        elif url == TOKEN:
            if self.reject_token:
                return Response(401, headers, b'{"error":"private failure secret"}')
            if kwargs['form_body']['grant_type'] == 'refresh_token':
                self.refresh_count += 1
            result = {'token_type': 'bearer', 'access_token': self.access, 'refresh_token': self.refresh + str(self.refresh_count),
                'expires_in': 3600, 'scope': SCOPES + ' secrets:read' if self.bad_scope else SCOPES}
            if self.omit_token_scope:
                del result['scope']
            if self.audience:
                result['aud'] = self.audience
        elif url.startswith(MCP + '?'):
            if self.reject_mcp:
                return Response(401, headers, b'{}')
            request = kwargs['json_body']
            if request['method'] == 'initialize':
                value = {'protocolVersion': '2025-03-26', 'capabilities': {'tools': {}}}
            elif request['method'] == 'notifications/initialized':
                return Response(202, {}, b'')
            elif request['method'] == 'tools/call':
                if request['params'] != {'name': 'list_tables', 'arguments': {'schemas': ['public'], 'verbose': False}}:
                    raise AssertionError('unexpected tool')
                value = {'structuredContent': {'tables': self.rows}, 'isError': self.read_error}
            else:
                raise AssertionError('unexpected MCP method')
            result = {'jsonrpc': '2.0', 'id': request['id'], 'result': value}
            if self.sse:
                return Response(200, {'Content-Type': 'text/event-stream'}, ('event: message\ndata: ' + json.dumps(result) + '\n\n').encode())
        else:
            raise AssertionError('unexpected URL')
        return Response(status, headers, json.dumps(result).encode())


class SupabaseMCPTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.clock = [1000.0]
        self.transport = FakeTransport()
        self.service = self.make()

    def make(self, scope=SCOPE, projects=None):
        return SupabaseMCP(self.temp.name, scope, CALLBACK, projects=projects, transport=self.transport, clock=lambda: self.clock[0])

    def tearDown(self):
        self.service.close()
        self.temp.cleanup()

    def start(self):
        result = self.service.authorize(ACTOR, PROJECT)
        return result, parse_qs(urlsplit(result['authorization_url']).query)

    def connect(self):
        _, params = self.start()
        return self.service.complete(ACTOR, params['state'][0], 'one-use-code', iss=ISSUER)

    def assert_code(self, code, function, *args, **kwargs):
        with self.assertRaises(BrokerError) as caught:
            function(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def test_constructor_and_status_do_not_contact_network(self):
        self.assertEqual(self.service.status(ACTOR), {'state': 'disconnected'})
        self.assertEqual(self.transport.calls, [])

    def test_authorization_fixed_endpoints_minimal_scopes_pkce_private_storage(self):
        result, params = self.start()
        self.assertEqual(result['state'], 'authorization_pending')
        self.assertEqual(params['scope'], ['database:read'])
        self.assertEqual(params['resource'], [MCP + '?project_ref=' + PROJECT + '&read_only=true&features=database'])
        self.assertEqual(params['code_challenge_method'], ['S256'])
        private = self.service._load(ACTOR)
        expected = base64.urlsafe_b64encode(hashlib.sha256(private['verifier'].encode()).digest()).decode().rstrip('=')
        self.assertEqual(params['code_challenge'], [expected])
        self.assertNotIn(CLIENT_SECRET, json.dumps(result))
        self.assertEqual(self.service.authorize(ACTOR, PROJECT), result)
        self.assertEqual(len(self.transport.calls), 3)
        self.assertEqual(self.service.status(OTHER), {'state': 'disconnected'})
        self.assertNotIn(CLIENT_SECRET.encode(), (self.service.directory / 'state.sqlite3').read_bytes())
        for file in self.service.directory.rglob('*'):
            self.assertEqual(file.stat().st_mode & 0o777, 0o700 if file.is_dir() else 0o600)

    def test_success_requires_official_read_and_returns_only_names(self):
        self.assertEqual(self.connect(), {'state': 'connected', 'project_ref': PROJECT})
        result = self.service.tables(ACTOR)
        self.assertEqual(result['tables'], [{'schema': 'public', 'name': 'todos'}])
        public = json.dumps(result)
        for secret in (ACCESS, REFRESH, CLIENT_SECRET, 'private comment', 'columns', 'rows'):
            self.assertNotIn(secret, public)
        methods = [kwargs['json_body']['method'] for _, url, kwargs in self.transport.calls if url.startswith(MCP + '?')]
        self.assertEqual(methods, ['initialize', 'notifications/initialized', 'tools/call'] * 2)

    def test_sse_responses(self):
        self.transport.sse = True
        self.connect()
        self.assertEqual(len(self.service.tables(ACTOR)['tables']), 1)

    def test_other_actor_and_profile_cannot_consume_callback(self):
        _, params = self.start()
        state = params['state'][0]
        self.assert_code('supabase_mcp_invalid_callback', self.service.complete, OTHER, state, 'code')
        other = self.make((*SCOPE[:2], 'other'))
        try:
            self.assertEqual(other.status(ACTOR), {'state': 'disconnected'})
            self.assert_code('supabase_mcp_invalid_callback', other.complete, ACTOR, state, 'code')
        finally:
            other.close()
        self.assertEqual(self.service.complete(ACTOR, state, 'code')['state'], 'connected')

    def test_callback_replay_and_wrong_issuer(self):
        _, params = self.start()
        state = params['state'][0]
        self.assert_code('supabase_mcp_invalid_callback', self.service.complete, ACTOR, state, 'code', iss='https://evil.example')
        self.service.complete(ACTOR, state, 'code')
        count = len(self.transport.calls)
        self.assert_code('supabase_mcp_invalid_callback', self.service.complete, ACTOR, state, 'code')
        self.assertEqual(len(self.transport.calls), count)

    def test_expired_pending_cleans_url_and_cannot_complete(self):
        _, params = self.start()
        self.clock[0] += 601
        self.assertEqual(self.service.status(ACTOR), {'state': 'expired', 'project_ref': PROJECT})
        self.assert_code('supabase_mcp_invalid_callback', self.service.complete, ACTOR, params['state'][0], 'code')

    def test_failed_read_consumes_callback_without_publishing_connection(self):
        _, params = self.start()
        self.transport.read_error = True
        self.assert_code('supabase_mcp_read_failed', self.service.complete, ACTOR, params['state'][0], 'code')
        self.assertEqual(self.service.status(ACTOR)['state'], 'expired')
        self.assert_code('supabase_mcp_invalid_callback', self.service.complete, ACTOR, params['state'][0], 'code')

    def test_scope_escalation_rejected_registration_and_token(self):
        self.transport.registration_scope = 'database:read secrets:read'
        self.assert_code('supabase_mcp_scope_rejected', self.service.authorize, ACTOR, PROJECT)
        self.transport.registration_scope = SCOPES
        _, params = self.start()
        self.transport.bad_scope = True
        self.assert_code('supabase_mcp_scope_rejected', self.service.complete, ACTOR, params['state'][0], 'code')
        self.assertFalse(any(url.startswith(MCP + '?') for _, url, _ in self.transport.calls))

    def test_discovery_rejects_wrong_resource_and_issuer(self):
        self.transport.bad_resource = True
        self.assert_code('supabase_mcp_discovery_rejected', self.service.authorize, ACTOR, PROJECT)
        self.transport.bad_resource = False
        self.transport.bad_issuer = True
        self.assert_code('supabase_mcp_discovery_rejected', self.service.authorize, ACTOR, PROJECT)

    def test_observable_audience_mismatch_rejected(self):
        _, params = self.start()
        self.transport.audience = 'https://evil.example'
        self.assert_code('supabase_mcp_audience_rejected', self.service.complete, ACTOR, params['state'][0], 'code')

    def test_refresh_rotation_persisted_and_local_disconnect(self):
        self.connect()
        self.clock[0] += 3590
        self.service.tables(ACTOR)
        self.assertEqual(self.transport.refresh_count, 1)
        self.assertEqual(self.service._load(ACTOR)['token']['refresh_token'], REFRESH + '1')
        self.service.close()
        self.service = self.make()
        self.assertEqual(self.service.status(ACTOR)['state'], 'connected')
        count = len(self.transport.calls)
        self.assertEqual(self.service.disconnect(ACTOR), {'state': 'disconnected'})
        self.assertEqual(len(self.transport.calls), count)
        self.assert_code('supabase_mcp_authorization_required', self.service.tables, ACTOR)

    def test_refresh_rejection_expires_private_session(self):
        self.connect()
        self.clock[0] += 3590
        self.transport.reject_token = True
        self.assert_code('supabase_mcp_authorization_required', self.service.tables, ACTOR)
        self.assertEqual(self.service.status(ACTOR)['state'], 'expired')
        self.assertNotIn('token', self.service._load(ACTOR))

    def test_invalid_targets_inputs_do_not_send_network(self):
        for project in ('evil', PROJECT + '&read_only=false', '../' + PROJECT, PROJECT.upper()):
            self.assert_code('supabase_mcp_invalid_input', self.service.authorize, ACTOR, project)
        self.assert_code('supabase_mcp_invalid_input', self.service.status, '../actor')
        self.assertEqual(self.transport.calls, [])

    def test_nonpublic_schema_fails_closed(self):
        self.transport.rows = [{'schema': 'auth', 'name': 'users'}]
        _, params = self.start()
        self.assert_code('supabase_mcp_invalid_response', self.service.complete, ACTOR, params['state'][0], 'code')

    def test_cross_instance_callback_consumption(self):
        _, params = self.start()
        other = self.make()
        try:
            other.complete(ACTOR, params['state'][0], 'code')
            self.assert_code('supabase_mcp_invalid_callback', self.service.complete, ACTOR, params['state'][0], 'code')
        finally:
            other.close()

    def test_deadline_after_token_consumes_callback_without_retry(self):
        _, params = self.start()
        elapsed = [0.0]
        original = self.transport.request
        def request(method, url, **kwargs):
            response = original(method, url, **kwargs)
            if url == TOKEN:
                elapsed[0] += 9.1
            return response
        self.transport.request = request
        with patch('backend.supabase_mcp.time.monotonic', side_effect=lambda: elapsed[0]):
            self.assert_code('supabase_mcp_timeout', self.service.complete, ACTOR, params['state'][0], 'code')
        self.assertEqual(self.service.status(ACTOR)['state'], 'expired')
        self.assert_code('supabase_mcp_invalid_callback', self.service.complete, ACTOR, params['state'][0], 'code')
        self.assertEqual(sum(url == TOKEN for _, url, _ in self.transport.calls), 1)
        self.assertFalse(any(url.startswith(MCP + '?') for _, url, _ in self.transport.calls))

    def test_secret_in_table_name_never_leaks(self):
        self.connect()
        self.transport.rows = [{'name': 'public.' + CLIENT_SECRET}]
        self.assert_code('supabase_mcp_invalid_response', self.service.tables, ACTOR)

    def test_mcp_revocation_expires_connection(self):
        self.connect()
        self.transport.reject_mcp = True
        self.assert_code('supabase_mcp_authorization_required', self.service.tables, ACTOR)
        self.assertEqual(self.service.status(ACTOR)['state'], 'expired')

    def test_total_operation_budget_is_shared_by_discovery_and_registration(self):
        elapsed = [0.0]
        original = self.transport.request
        def request(method, url, **kwargs):
            response = original(method, url, **kwargs)
            elapsed[0] += 3.1
            return response
        self.transport.request = request
        with patch('backend.supabase_mcp.time.monotonic', side_effect=lambda: elapsed[0]):
            self.assert_code('supabase_mcp_timeout', self.service.authorize, ACTOR, PROJECT)
        self.assertEqual(self.service.status(ACTOR), {'state': 'disconnected'})
        self.assertEqual(len(self.transport.calls), 3)

    def test_dcr_cache_reused_after_disconnect_and_for_another_actor(self):
        self.connect()
        self.service.disconnect(ACTOR)
        self.start()
        self.service.authorize(OTHER, PROJECT)
        self.assertEqual(sum(url == REGISTER for _, url, _ in self.transport.calls), 1)

    def test_connected_account_requires_explicit_disconnect(self):
        self.connect()
        count = len(self.transport.calls)
        self.assert_code('supabase_mcp_already_connected', self.service.authorize, ACTOR, 'zyxwvutsrqponmlkjihg')
        self.assertEqual(len(self.transport.calls), count)
        self.assertEqual(self.service.status(ACTOR), {'state': 'connected', 'project_ref': PROJECT})

    def test_mcp_revocation_preserves_project_and_pending_expiry_integer(self):
        result, params = self.start()
        self.assertIs(type(result['expires_at']), int)
        self.service.complete(ACTOR, params['state'][0], 'code')
        self.transport.reject_mcp = True
        self.assert_code('supabase_mcp_authorization_required', self.service.tables, ACTOR)
        self.assertEqual(self.service.status(ACTOR), {'state': 'expired', 'project_ref': PROJECT})

    def enable_projects(self):
        self.service.close()
        self.service = self.make(projects=PROJECTS)

    def test_two_projects_keep_callbacks_tokens_refresh_and_disconnect_independent(self):
        self.enable_projects()
        states = {}
        for project in PROJECTS:
            pending = self.service.authorize(ACTOR, project)
            states[project] = parse_qs(urlsplit(pending['authorization_url']).query)['state'][0]
            self.assertEqual(self.service.status(ACTOR, project), pending)
        count = len(self.transport.calls)
        self.assert_code('supabase_mcp_invalid_callback', self.service.complete,
            ACTOR, states[PROJECT], 'code', project_ref=SECOND_PROJECT)
        self.assert_code('supabase_mcp_invalid_callback', self.service.complete,
            OTHER, states[SECOND_PROJECT], 'code', project_ref=SECOND_PROJECT)
        self.assertEqual(len(self.transport.calls), count)

        for project in reversed(PROJECTS):
            self.transport.access, self.transport.refresh = ACCESS + project, REFRESH + project
            result = self.service.complete(ACTOR, states[project], 'code', ISSUER, project)
            self.assertEqual(result, {'state': 'connected', 'project_ref': project})

        self.enable_projects()
        for project in PROJECTS:
            count = len(self.transport.calls)
            result = self.service.tables(ACTOR, project)
            self.assertEqual(result['project_ref'], project)
            for _, url, kwargs in self.transport.calls[count:]:
                self.assertEqual(url, f'{MCP}?project_ref={project}&read_only=true&features=database')
                self.assertEqual(kwargs['headers']['Authorization'], 'Bearer ' + ACCESS + project)

        self.clock[0] += 3590
        self.transport.access, self.transport.refresh = ACCESS + '-rotated', REFRESH + '-rotated'
        self.service.tables(ACTOR, PROJECT)
        self.assertEqual(self.transport.calls[-1][2]['headers']['Authorization'], 'Bearer ' + ACCESS + '-rotated')
        refresh = next(kwargs['form_body'] for _, url, kwargs in reversed(self.transport.calls) if url == TOKEN)
        self.assertEqual(refresh['refresh_token'], REFRESH + PROJECT + '0')
        self.assertEqual(refresh['scope'], SCOPES)
        self.assertEqual(refresh['resource'], f'{MCP}?project_ref={PROJECT}&read_only=true&features=database')
        self.transport.reject_token = True
        self.assert_code('supabase_mcp_authorization_required', self.service.tables, ACTOR, SECOND_PROJECT)
        self.assertEqual(self.service.status(ACTOR, SECOND_PROJECT)['state'], 'expired')
        self.assertEqual(self.service.disconnect(ACTOR, SECOND_PROJECT), {'state': 'disconnected'})
        self.assertEqual(self.service.tables(ACTOR, PROJECT)['project_ref'], PROJECT)
        self.assertEqual(self.service.status(ACTOR, SECOND_PROJECT)['state'], 'disconnected')

    def test_configured_projects_require_an_explicit_allowlisted_project(self):
        self.enable_projects()
        foreign = 'a' * 20
        calls = (self.service.status, self.service.tables, self.service.disconnect)
        for project in (None, foreign):
            for method in calls:
                self.assert_code('supabase_mcp_invalid_project', method, ACTOR, project)
            self.assert_code('supabase_mcp_invalid_project', self.service.complete,
                ACTOR, 'a' * 40, 'code', project_ref=project)
        self.assert_code('supabase_mcp_invalid_project', self.service.authorize, ACTOR, foreign)
        self.assertEqual(self.transport.calls, [])

    def test_preexisting_pending_grant_only_works_for_original_project(self):
        _, params = self.start()
        self.enable_projects()
        self.assertEqual(self.service.status(ACTOR, SECOND_PROJECT), {'state': 'disconnected'})
        self.service.authorize(ACTOR, SECOND_PROJECT)
        self.service.complete(ACTOR, params['state'][0], 'code', project_ref=PROJECT)
        self.assertEqual(self.service.tables(ACTOR, PROJECT)['state'], 'connected')
        self.assertEqual(self.service.status(ACTOR, SECOND_PROJECT)['state'], 'authorization_pending')

    def test_scoped_read_checks_stored_resource_before_refresh_or_rpc(self):
        self.connect()
        data = self.service._load(ACTOR)
        data['resource'] = data['resource'].replace(PROJECT, SECOND_PROJECT)
        self.service._save(ACTOR, data)
        self.enable_projects()
        self.clock[0] += 3590
        count = len(self.transport.calls)
        self.assert_code('supabase_mcp_invalid_project', self.service.tables, ACTOR, PROJECT)
        self.assertEqual(len(self.transport.calls), count)

    def test_actual_supabase_dcr_shape_and_rfc_optional_token_scope(self):
        self.transport.minimal_registration = True
        self.transport.omit_token_scope = True
        self.assertEqual(self.connect()['state'], 'connected')
        self.clock[0] += 3590
        self.assertEqual(self.service.tables(ACTOR)['tables'], [{'schema': 'public', 'name': 'todos'}])
        registration = next(kwargs['json_body'] for _, url, kwargs in self.transport.calls if url == REGISTER)
        self.assertEqual(registration['scope'], 'database:read')


if __name__ == '__main__':
    unittest.main()
