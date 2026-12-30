"""No real provider calls. Auth/RLS transport and Unix protocol are exercised locally."""
import base64
import copy
import json
import socket
import tempfile
import threading
import time
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

from backend import test_platform as fixtures
from backend.integration_oauth_permissions import granted_permissions
from backend.operations import BrokerError, OperationClient
from backend.platform import failure
from backend.tenant_integrations import (ComposioConnectStore, public_snapshot,
    register_integrations_routes, utc_now, public_catalog, connection_setup)

ORG_A, ORG_B = fixtures.ORG_A, fixtures.ORG_B
AGENT_A, AGENT_B = fixtures.AGENT_A, fixtures.AGENT_B
USER_A, USER_B = fixtures.USER_A, fixtures.USER_B
SCOPE = (ORG_A, AGENT_A, 'default')
# Real one-pixel PNG; no QR credential or real account data.
PNG = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aWQAAAABJRU5ErkJggg=='


def row(state='disconnected', **extra):
    return {'id': 'whatsapp', 'state': state, 'configured': True,
        'observed_at': utc_now().isoformat(), 'expires_at': None, 'qr_data_url': None,
        'can_connect': state in ('disconnected', 'expired'), 'can_disconnect': state != 'disconnected', **extra}


def payload(item=None, scope=SCOPE):
    return dict(zip(('organization_id', 'agent_id', 'profile_id'), scope), integrations=[item or row()])


def toolkit(slug='gmail', **changes):
    return {'slug': slug, 'name': slug.title(), 'type': 'native', 'access': 'all',
            'enabled': True, 'auth_schemes': ['oauth2'], 'composio_managed_auth_schemes': ['oauth2'],
            'meta': {'description': 'A public description'}, **changes}


class ProjectionTests(unittest.TestCase):
    def test_google_capabilities_show_only_known_actions_for_the_connected_service(self):
        active = row('connected', id='googlecalendar', catalog_verified=True,
                     agent_whatsapp_google_actions=['google_calendar_create_event',
                                                    'google_sheets_update_range', 'PRIVATE_TOOL'])
        snapshot = public_snapshot(payload(active), SCOPE, 'owner')
        calendar = next(item for item in snapshot['integrations'] if item['id'] == 'googlecalendar')
        self.assertEqual(calendar['agent_access']['capabilities'],
                         ['Criar eventos com Google Meet pelo WhatsApp'])
        self.assertFalse(calendar['agent_access']['verified'])
        active['state'] = 'disconnected'
        snapshot = public_snapshot(payload(active), SCOPE, 'owner')
        calendar = next(item for item in snapshot['integrations'] if item['id'] == 'googlecalendar')
        self.assertFalse(calendar['agent_access']['capabilities'])

    def test_connected_number_requires_current_whatsapp_connection_and_operator_access(self):
        number = '+12025550123'
        now = utc_now()
        item = row('connected', observed_at=now.isoformat(), connected_number=number)
        for role in ('owner', 'operator'):
            self.assertEqual(public_snapshot(payload(item), SCOPE, role, now)['integrations'][0]['connected_number'], number)
        self.assertNotIn('connected_number', public_snapshot(payload(item), SCOPE, 'viewer', now)['integrations'][0])
        stale = public_snapshot(payload(item), SCOPE, 'owner', now + timedelta(seconds=121))
        self.assertNotIn('connected_number', stale['integrations'][0])
        for unverified in (dict(item, state='disconnected'), dict(item, connected_number='12025550123@lid')):
            self.assertNotIn('connected_number', public_snapshot(payload(unverified), SCOPE, 'owner', now)['integrations'][0])

    def test_account_proof_never_grants_agent_access_or_leaks_account_metadata(self):
        now = utc_now()
        item = row('connected', id='gmail', observed_at=now.isoformat(),
                   account={'email': 'PRIVATE_EMAIL', 'token': 'PRIVATE_TOKEN'},
                   agent_access={'state': 'ready', 'verified': True, 'capabilities': ['send_mail']})
        data = dict(payload(item), connection_setup=connection_setup(True), runtime_setup={'available': True})
        for role in ('owner', 'viewer'):
            result = public_snapshot(data, SCOPE, role, now)
            gmail = result['integrations'][1]
            self.assertEqual(gmail['account'], {'state': 'verified', 'verified': True,
                                               'observed_at': now.isoformat()})
            self.assertEqual(gmail['agent_access']['state'], 'not_verified')
            self.assertFalse(gmail['agent_access']['verified'])
            self.assertEqual(gmail['agent_access']['capabilities'], [])
            self.assertEqual(gmail['next_step'], 'verify_agent_access')
            self.assertNotIn('PRIVATE_', json.dumps(result))
            self.assertNotIn('send_mail', json.dumps(result))
        stale = public_snapshot(data, SCOPE, 'owner', now + timedelta(seconds=121))['integrations'][1]
        self.assertFalse(stale['account']['verified'])
        self.assertIsNone(stale['account']['observed_at'])
        self.assertEqual(stale['next_step'], 'retry_status')

    def test_guidance_tracks_consent_expiry_missing_service_and_pending_commands(self):
        now = utc_now()
        for state, extra, setup, expected in (
            ('not_configured', {'configured': False}, False, 'activate_service'),
            ('disconnected', {}, True, 'authorize_account'),
            ('connecting', {'connect_url': 'https://connect.composio.dev/link/ln_test',
                            'expires_at': (now + timedelta(seconds=30)).isoformat()}, True, 'complete_authorization'),
            ('connecting', {'expires_at': (now - timedelta(seconds=1)).isoformat()}, True, 'authorize_account'),
            ('error', {'reason_code': 'pending_command'}, True, 'contact_admin'),
            ('unsupported', {}, True, 'contact_admin'),
        ):
            with self.subTest(state=state, extra=extra):
                data = dict(payload(row(state, id='gmail', **extra)), connection_setup=connection_setup(setup))
                item = public_snapshot(data, SCOPE, 'owner', now)['integrations'][1]
                self.assertFalse(item['account']['verified'])
                self.assertEqual(item['next_step'], expected)
        fallback = public_snapshot(payload(), SCOPE, 'owner')['integrations'][1]
        self.assertEqual(fallback['next_step'], 'activate_service')
        partial = dict(payload(), connection_setup=connection_setup(True))
        missing = public_snapshot(partial, SCOPE, 'owner')['integrations'][1]
        self.assertEqual(missing['next_step'], 'retry_status')
        self.assertFalse(missing['setup_required'])
        self.assertFalse(missing['account']['verified'])
        self.assertFalse(missing['can_connect'])

    def test_permission_labels_require_fresh_connected_catalog_status_and_match_provider(self):
        now = utc_now()
        item = row('connected', id='gmail', observed_at=now.isoformat(), catalog_verified=True,
                   account_permissions=['Ler e-mails', 'Ler e-mails'], account_permissions_partial=True)
        data = dict(payload(item), connection_setup=connection_setup(True))
        gmail = public_snapshot(data, SCOPE, 'viewer', now)['integrations'][1]
        self.assertEqual(gmail['account']['permissions'], ['Ler e-mails'])
        self.assertIs(gmail['account']['permissions_partial'], True)
        self.assertFalse(gmail['agent_access']['verified'])

        invalid = (
            {'observed_at': (now - timedelta(seconds=121)).isoformat()},
            {'state': 'disconnected'},
            {'catalog_verified': False},
            {'account_permissions': ['Ler e-mails', 'PRIVATE_SCOPE']},
            {'account_permissions': ['Consultar organizações e equipes']},
            {'account_permissions_partial': 'PRIVATE_TOKEN'},
        )
        for changes in invalid:
            with self.subTest(changes=changes):
                data['integrations'] = [item | changes]
                snapshot = public_snapshot(data, SCOPE, 'viewer', now)
                self.assertNotIn('permissions', snapshot['integrations'][1]['account'])
                self.assertNotIn('PRIVATE_', json.dumps(snapshot))

    def test_verified_connected_is_not_changed_by_credential_fields(self):
        data = payload(row('connected', token='DO_NOT_RETURN', auth={'key': 'DO_NOT_RETURN'}, qr_data_url=PNG))
        data['private_path'] = '/private/not-public'
        result = public_snapshot(data, SCOPE, 'owner')
        self.assertEqual(result['integrations'][0]['state'], 'connected')
        self.assertIsNone(result['integrations'][0]['qr_data_url'])
        self.assertNotIn('DO_NOT_RETURN', json.dumps(result))
        self.assertNotIn('/private', json.dumps(result))
        self.assertTrue(all(not item['configured'] for item in result['integrations'][1:]))

    def test_scope_mismatch_and_duplicate_rows_fail_closed(self):
        for key, value in [('organization_id', ORG_B), ('agent_id', AGENT_B), ('profile_id', 'other')]:
            data = payload()
            data[key] = value
            with self.assertRaises(BrokerError):
                public_snapshot(data, SCOPE, 'owner')
        data = payload()
        data['integrations'] *= 2
        with self.assertRaises(BrokerError):
            public_snapshot(data, SCOPE, 'owner')

    def test_qr_only_pending_fresh_bounded_and_operator(self):
        now = utc_now()
        data = payload(row('qr_pending', qr_data_url=PNG, expires_at=(now + timedelta(seconds=60)).isoformat()))
        self.assertEqual(public_snapshot(data, SCOPE, 'owner', now)['integrations'][0]['qr_data_url'], PNG)
        viewer = public_snapshot(data, SCOPE, 'viewer', now)['integrations'][0]
        self.assertIsNone(viewer['qr_data_url'])
        self.assertFalse(viewer['can_disconnect'])
        expired = public_snapshot(data, SCOPE, 'owner', now + timedelta(seconds=61))['integrations'][0]
        self.assertEqual(expired['state'], 'expired')
        self.assertIsNone(expired['qr_data_url'])
        stale = public_snapshot(data, SCOPE, 'owner', now + timedelta(seconds=180))['integrations'][0]
        self.assertEqual(stale['reason_code'], 'stale_status')
        self.assertFalse(stale['can_connect'])
        for value in ('https://private/qr', 'data:image/svg+xml;base64,' + base64.b64encode(b'<svg/>').decode(), PNG + '<script>'):
            data['integrations'][0]['qr_data_url'] = value
            with self.assertRaises(BrokerError):
                public_snapshot(data, SCOPE, 'owner', now)

    def test_qr_requires_expiry_and_unconfigured_cannot_be_connected(self):
        for item in (row('qr_pending', qr_data_url=PNG), row('connected', configured=False),
                     row('qr_pending', qr_data_url=PNG, expires_at=(utc_now() + timedelta(hours=1)).isoformat())):
            with self.assertRaises(BrokerError):
                public_snapshot(payload(item), SCOPE, 'owner')

    def test_composio_link_allowlist_and_expiry(self):
        item = row('connecting', id='gmail', connect_url='https://connect.composio.dev/link/ln_fixture',
                   expires_at=(utc_now() + timedelta(minutes=5)).isoformat())
        self.assertIsNotNone(public_snapshot(payload(item), SCOPE, 'owner')['integrations'][1]['connect_url'])
        self.assertIsNone(public_snapshot(payload(item), SCOPE, 'viewer')['integrations'][1]['connect_url'])
        for url in ('https://evil.example/link/id', 'javascript:alert(1)', 'https://connect.composio.dev@evil.example/link/id',
                    'https://connect.composio.dev:444/link/id', 'https://connect.composio.dev/not-link/id'):
            item['connect_url'] = url
            with self.assertRaises(BrokerError):
                public_snapshot(payload(item), SCOPE, 'owner')


class IntegrationAPI(unittest.TestCase):
    def setUp(self):
        self.base = fixtures.PlatformTests()
        self.base.setUp()
        original = self.base.upstream
        def upstream(request):
            result = original(request)
            if request.url.path == '/rest/v1/memberships' and result.status_code == 200 and request.headers['authorization'] == 'Bearer token-a':
                return httpx.Response(200, json=[dict(value, role='owner') for value in result.json()])
            return result
        self.base.gateway.transport = httpx.MockTransport(upstream)
        self.calls = []
        self.item = row()
        self.response_scope = None
        self.catalog_rows = []
        self.missing = False
        fixture = self
        class Client:
            def request(self, operation, org, agent, **kwargs):
                fixture.calls.append((operation, org, agent, kwargs))
                if kwargs['profile_id'] not in ('default', 'sales'):
                    raise BrokerError('not_found', 404)
                if operation == 'integration_clickup_test_task':
                    scoped = fixture.response_scope or (org, agent, kwargs['profile_id'])
                    return dict(zip(('organization_id', 'agent_id', 'profile_id'), scoped),
                                task={'name': 'Teste de integração do Doers', 'url': 'https://app.clickup.com/t/task123'})
                if operation == 'integration_catalog':
                    return dict(payload(scope=fixture.response_scope or (org, agent, kwargs['profile_id'])),
                        items=fixture.catalog_rows, next_cursor=None, connection_setup=connection_setup(True))
                return payload(fixture.item, fixture.response_scope or (org, agent, kwargs['profile_id']))
        class Bindings:
            def integration_client(self, org, agent):
                return None if fixture.missing else Client()
        def context(request, org, agent, mutate=False):
            user, token = fixture.base.gateway.verify(request.headers.get('authorization'))
            rows = fixture.base.gateway.agents(user, token, org, agent)
            if len(rows) != 1:
                raise failure(404, 'not_found', 'Not found')
            if mutate:
                fixture.base.gateway.require_operator(user, token, org)
            return user, token, rows[0]['organization_id'], rows[0]['id']
        def role(user, token, org):
            return fixture.base.gateway.memberships(user, token, org)[0]['role']
        app = FastAPI()
        register_integrations_routes(app, agent_context=context, member_role=role, bindings=Bindings())
        self.client = TestClient(app, base_url='http://127.0.0.1:4187')
        self.path = '/api/agents/' + AGENT_A + '/integrations'
        self.query = '?organization_id=' + ORG_A + '&profile_id=default'
        self.headers = self.base.headers() | {'Origin': 'http://127.0.0.1:4187'}

    def tearDown(self):
        self.client.close()
        self.base.tearDown()

    def test_owner_read_and_mutation_keep_full_scope_and_idempotency(self):
        response = self.client.get(self.path + self.query, headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers['cache-control'], 'no-store')
        self.assertEqual(self.calls[-1], ('integration_status', ORG_A, AGENT_A, {'profile_id': 'default', 'actor_id': USER_A}))
        key = str(uuid4())
        for action in ('connect', 'disconnect'):
            response = self.client.post(self.path + '/whatsapp/' + action + self.query.replace('default', 'sales'),
                json={'idempotency_key': key}, headers=self.headers)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(self.calls[-1], ('whatsapp_' + action, ORG_A, AGENT_A,
                {'profile_id': 'sales', 'actor_id': USER_A, 'idempotency_key': key}))

    def test_clickup_panel_test_requires_operator_and_preserves_scope(self):
        url = self.path + '/clickup/test-task' + self.query
        key = str(uuid4())
        body = {'idempotency_key': key, 'list_id': '123'}
        response = self.client.post(url, headers=self.headers, json=body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()['task']['url'], 'https://app.clickup.com/t/task123')
        self.assertEqual(self.calls[-1], ('integration_clickup_test_task', ORG_A, AGENT_A, {
            'profile_id': 'default', 'actor_id': USER_A, 'idempotency_key': key,
            'integration_id': 'clickup', 'list_id': '123'}))
        for bad in ('../123', 'https://clickup.com', None, 123):
            self.assertEqual(self.client.post(url, headers=self.headers,
                json={**body, 'list_id': bad}).status_code, 400)
        viewer_url = url.replace(ORG_A, ORG_B).replace(AGENT_A, AGENT_B)
        viewer_headers = self.base.headers('token-b') | {'Origin': 'http://127.0.0.1:4187'}
        self.assertEqual(self.client.post(viewer_url, headers=viewer_headers, json=body).status_code, 403)
        self.response_scope = (ORG_B, AGENT_B, 'default')
        self.assertEqual(self.client.post(url, headers=self.headers, json=body).status_code, 503)

    def test_viewer_sees_status_without_pairing_material_or_mutation(self):
        self.item = row('qr_pending', qr_data_url=PNG, expires_at=(utc_now() + timedelta(seconds=60)).isoformat())
        path = (self.path + self.query).replace(ORG_A, ORG_B).replace(AGENT_A, AGENT_B)
        headers = self.base.headers('token-b') | {'Origin': 'http://127.0.0.1:4187'}
        result = self.client.get(path, headers=headers)
        self.assertEqual(result.status_code, 200)
        self.assertIsNone(result.json()['integrations'][0]['qr_data_url'])
        before = len(self.calls)
        result = self.client.post(path.replace('/integrations?', '/integrations/whatsapp/connect?'), headers=headers, json={'idempotency_key': str(uuid4())})
        self.assertEqual(result.status_code, 403)
        self.assertEqual(len(self.calls), before)

    def test_cross_tenant_unknown_profile_and_scope_mismatch_fail_closed(self):
        for path in ((self.path + self.query).replace(ORG_A, ORG_B), (self.path + self.query).replace(AGENT_A, AGENT_B)):
            self.assertEqual(self.client.get(path, headers=self.headers).status_code, 404)
        self.assertFalse(self.calls)
        self.assertEqual(self.client.get(self.path + self.query.replace('default', 'unknown'), headers=self.headers).status_code, 404)
        self.response_scope = (ORG_B, AGENT_B, 'default')
        result = self.client.get(self.path + self.query, headers=self.headers)
        self.assertEqual(result.status_code, 503)
        self.assertNotIn(ORG_B, result.text)

    def test_revocation_auth_same_origin_and_untrusted_fields(self):
        url = self.path + '/whatsapp/connect' + self.query
        body = {'idempotency_key': str(uuid4())}
        self.assertEqual(self.client.get(self.path + self.query, headers={'X-Doers-Client': 'panel'}).status_code, 401)
        self.assertEqual(self.client.post(url, headers=self.headers | {'Origin': 'https://evil.example'}, json=body).status_code, 403)
        self.assertEqual(self.client.post(url, headers=self.base.headers(), json=body).status_code, 400)
        for extra in ({'profile_id': 'default'}, {'socket': '/private'}, {'organization_id': ORG_B}, {'url': 'https://evil'}, {'actor_id': USER_B}):
            self.assertEqual(self.client.post(url, headers=self.headers, json=body | extra).status_code, 400)
        self.assertEqual(self.client.post(url, headers=self.headers, json={'idempotency_key': 'wrong'}).status_code, 400)
        self.assertEqual(self.client.post(url, headers=self.headers, json={'idempotency_key': 'x' * 2000}).status_code, 413)
        self.assertEqual(self.client.get(self.path + '?organization_id=' + ORG_A, headers=self.headers).status_code, 400)
        self.base.revoked = True
        self.assertEqual(self.client.get(self.path + self.query, headers=self.headers).status_code, 404)

    def test_absent_binding_never_falls_back_or_claims_connected(self):
        self.missing = True
        result = self.client.get(self.path + self.query, headers=self.headers)
        self.assertEqual(result.status_code, 200)
        self.assertTrue(all(item['state'] == 'not_configured' for item in result.json()['integrations']))
        self.assertFalse(result.json()['integrations'][0]['can_connect'])
        self.assertTrue(all(item['can_connect'] for item in result.json()['integrations'][1:]))
        self.assertEqual(result.json()['connection_setup']['state'], 'required')
        result = self.client.post(self.path + '/whatsapp/connect' + self.query, headers=self.headers, json={'idempotency_key': str(uuid4())})
        self.assertEqual(result.status_code, 503)
        self.assertFalse(self.calls)

    def test_curated_composio_operation_and_single_status(self):
        result = self.client.post(self.path + '/gmail/connect' + self.query, headers=self.headers, json={'idempotency_key': str(uuid4())})
        self.assertEqual(result.status_code, 200)
        self.assertEqual(self.calls[-1][0], 'composio_connect')
        self.assertEqual(self.calls[-1][3]['integration_id'], 'gmail')
        result = self.client.get(self.path + '/whatsapp' + self.query, headers=self.headers)
        self.assertEqual([item['id'] for item in result.json()['integrations']], ['whatsapp'])
        self.assertEqual(self.client.post(self.path + '/arbitrary/connect' + self.query, headers=self.headers, json={}).status_code, 400)

    def test_catalog_route_scope_viewer_and_query_bounds(self):
        self.catalog_rows = [{'id': 'linear', 'name': 'Linear', 'kind': 'composio', 'description': 'Issues',
                              'auth_schemes': ['OAUTH2'], 'managed_auth_schemes': ['OAUTH2'], 'can_connect': True}]
        result = self.client.get(self.path + '/catalog' + self.query + '&query=issues', headers=self.headers)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()['items'][0]['id'], 'linear')
        self.assertEqual(self.calls[-1][0], 'integration_catalog')
        self.assertEqual(self.calls[-1][3]['query'], 'issues')
        before = len(self.calls)
        for query in ('x' * 101, '%00', 'ok&cursor=not-a-cursor'):
            self.assertEqual(self.client.get(self.path + '/catalog' + self.query + '&query=' + query, headers=self.headers).status_code, 400)
        self.assertEqual(len(self.calls), before)
        path = (self.path + '/catalog' + self.query).replace(ORG_A, ORG_B).replace(AGENT_A, AGENT_B)
        result = self.client.get(path, headers=self.base.headers('token-b'))
        self.assertEqual(result.status_code, 200)
        self.assertFalse(result.json()['items'][0]['can_connect'])
        self.response_scope = (ORG_A, AGENT_A, 'other')
        self.assertEqual(self.client.get(self.path + '/catalog' + self.query, headers=self.headers).status_code, 503)

    def test_missing_service_has_connect_entry_and_explicit_setup_error(self):
        self.missing = True
        result = self.client.get(self.path + '/catalog' + self.query + '&query=gmail', headers=self.headers)
        self.assertEqual([row['id'] for row in result.json()['items']], ['gmail'])
        self.assertTrue(result.json()['items'][0]['setup_required'])
        self.assertFalse(result.json()['items'][0]['can_connect'], 'suggestions cannot authorize accounts')
        result = self.client.post(self.path + '/gmail/connect' + self.query, headers=self.headers, json={'idempotency_key': str(uuid4())})
        self.assertEqual(result.status_code, 503)
        self.assertEqual(result.json()['detail']['code'], 'integration_setup_required')


class UnixProtocol(unittest.TestCase):
    def test_jsonline_uses_only_private_socket_and_preserves_scope(self):
        with tempfile.TemporaryDirectory() as temp:
            path = str(Path(temp) / 'integrations.sock')
            received = []
            server = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            server.bind(path)
            server.listen(1)
            def serve():
                with server.accept()[0] as connection:
                    stream = connection.makefile('rb')
                    received.append(json.loads(stream.readline()))
                    connection.sendall(json.dumps({'data': payload()}).encode() + b'\n')
            thread = threading.Thread(target=serve)
            thread.start()
            try:
                data = OperationClient(path).request('integration_status', ORG_A, AGENT_A, profile_id='default', actor_id=USER_A)
                self.assertEqual(data['organization_id'], ORG_A)
            finally:
                thread.join(timeout=3)
                server.close()
            self.assertEqual(received, [{'operation': 'integration_status', 'organization_id': ORG_A, 'agent_id': AGENT_A, 'profile_id': 'default', 'actor_id': USER_A}])


class FazendaChannelAPI(unittest.TestCase):
    def setUp(self):
        self.base = fixtures.PlatformTests()
        self.base.setUp()
        self.addCleanup(self.base.tearDown)
        self.role = 'owner'
        self.calls = []
        original = self.base.upstream

        def upstream(request):
            result = original(request)
            if request.url.path == '/rest/v1/memberships' and result.status_code == 200:
                return httpx.Response(200, json=[dict(value, role=self.role) for value in result.json()])
            return result

        self.base.gateway.transport = httpx.MockTransport(upstream)
        self.base.bindings._whatsapp_controls[(ORG_A, AGENT_A)] = self
        self.headers = self.base.headers() | {'Origin': 'http://127.0.0.1:4187'}
        self.prefix = '/api/agents/' + AGENT_A
        self.scope = '?organization_id=' + ORG_A + '&profile_id=default'

    def request(self, operation, org, agent, **kwargs):
        self.calls.append((operation, org, agent, kwargs))
        if operation == 'fazenda_whatsapp_policy':
            return {'organization_id': org, 'agent_id': agent, 'profile_id': kwargs['profile_id'], 'revision': 'a' * 64,
                    'policy': {'direct_messages': True, 'group_mode': 'mention_or_reply', 'groups': [],
                               'senders': [{'id': '5511999999999@s.whatsapp.net', 'enabled': True, 'secret': 'omit'}]}}
        return payload(row('qr_pending', qr_data_url=PNG, expires_at=(utc_now()+timedelta(seconds=30)).isoformat()))

    def test_owner_can_pair_and_other_roles_cannot_receive_qr(self):
        path = self.prefix + '/integrations'
        result = self.base.client.post(path + '/whatsapp/connect' + self.scope, headers=self.headers,
                                       json={'idempotency_key': str(uuid4())})
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(result.json()['integrations'][0]['qr_data_url'], PNG)
        self.assertTrue(self.calls[-1][3]['include_qr'])
        self.role = 'operator'
        result = self.base.client.get(path + self.scope, headers=self.headers)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertIsNone(result.json()['integrations'][0]['qr_data_url'])
        self.assertFalse(self.calls[-1][3]['include_qr'])
        before = len(self.calls)
        result = self.base.client.post(path + '/whatsapp/connect' + self.scope, headers=self.headers,
                                       json={'idempotency_key': str(uuid4())})
        self.assertEqual(result.status_code, 403)
        self.assertEqual(len(self.calls), before)

    def test_policy_is_owner_only_profile_scoped_and_same_origin(self):
        url = self.prefix + '/whatsapp/fazenda-policy' + self.scope
        result = self.base.client.get(url, headers=self.headers)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertNotIn('secret', result.text)
        body = {'revision': 'a'*64, 'idempotency_key': str(uuid4()), 'policy': {'senders': [], 'groups': [],
                'direct_messages': False, 'group_mode': 'mention_or_reply'}}
        result = self.base.client.put(url, headers=self.headers, json=body)
        self.assertEqual(result.status_code, 200, result.text)
        self.assertEqual(self.calls[-1][3]['policy'], body['policy'])
        before = len(self.calls)
        self.assertEqual(self.base.client.put(url, headers=self.headers | {'Origin': 'https://other.example'}, json=body).status_code, 403)
        self.assertEqual(self.base.client.get(url.replace('profile_id=default', 'profile_id=financeiro'), headers=self.headers).status_code, 404)
        self.role = 'operator'
        self.assertEqual(self.base.client.get(url, headers=self.headers).status_code, 403)
        self.assertEqual(self.base.client.put(url, headers=self.headers, json=body).status_code, 403)
        self.assertEqual(len(self.calls), before)


class ComposioTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.database = str(Path(self.temp.name) / 'connections.sqlite')
        self.calls, self.state, self.override = [], 'INITIATED', {}
        self.fail_post = False
        self.store = self.make_store()

    def make_store(self, scope=SCOPE):
        return ComposioConnectStore(self.database, scope, api_key='PRIVATE_TEST_KEY',
                                    auth_configs={'gmail': 'ac_test'}, transport=httpx.MockTransport(self.upstream))

    def upstream(self, request):
        self.calls.append(request)
        self.assertEqual(request.url.host, 'backend.composio.dev')
        self.assertEqual(request.headers['x-api-key'], 'PRIVATE_TEST_KEY')
        if request.url.path.startswith('/api/v3.1/toolkits/'):
            return httpx.Response(200, json=toolkit(request.url.path.rsplit('/', 1)[1]))
        if request.method == 'POST' and self.fail_post:
            raise httpx.ReadTimeout('private server detail')
        if request.url.path.endswith('/link'):
            self.assertEqual(json.loads(request.content), {'auth_config_id': 'ac_test', 'user_id': self.store.user_id})
            return httpx.Response(201, json={'connected_account_id': 'ca_test', 'link_token': 'DO_NOT_SAVE',
                'redirect_url': 'https://connect.composio.dev/link/ln_test', 'expires_at': (utc_now() + timedelta(minutes=10)).isoformat(), **self.override})
        if request.url.path.endswith('/revoke'):
            self.state = 'REVOKED'
            return httpx.Response(200, json={'connected_account': {'id': 'ca_test', 'status': self.state}})
        return httpx.Response(200, json={'id': 'ca_test', 'user_id': self.store.user_id, 'toolkit': {'slug': 'gmail'},
            'auth_config': {'id': 'ac_test'}, 'status': self.state, 'is_disabled': False,
            'state': {'val': {'access_token': 'DO_NOT_SAVE', 'refresh_token': 'DO_NOT_SAVE'}}, **self.override})

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_hosted_link_real_status_no_tokens_and_idempotent_restart(self):
        key = str(uuid4())
        result = self.store.mutate('connect', 'gmail', USER_A, key)
        self.assertEqual(result['state'], 'connecting')
        self.assertEqual(result['connect_url'], 'https://connect.composio.dev/link/ln_test')
        self.store.close()
        self.store = self.make_store()
        self.store.mutate('connect', 'gmail', USER_A, key)
        self.assertEqual(sum(request.url.path.endswith('/link') for request in self.calls), 1)
        self.state = 'ACTIVE'
        result = self.store.status('gmail')
        self.assertEqual(result['state'], 'connected')
        self.assertIsNone(result['connect_url'])
        self.assertNotIn('DO_NOT_SAVE', json.dumps(result))
        self.assertNotIn('DO_NOT_SAVE', str(list(self.store.db.iterdump())))
        self.store.mutate('connect', 'gmail', USER_B, str(uuid4()))
        self.assertEqual(sum(request.url.path.endswith('/link') for request in self.calls), 1)
        with self.assertRaises(BrokerError) as error:
            self.store.mutate('disconnect', 'gmail', USER_A, key)
        self.assertEqual(error.exception.code, 'idempotency_conflict')

    def test_granted_scope_projection_uses_the_verified_active_account(self):
        self.store.mutate('connect', 'gmail', USER_A, str(uuid4()))
        self.state = 'ACTIVE'
        self.override = {
            'authScheme': 'OAUTH2',
            'requested_scopes': ['https://mail.google.com/'],
            'state': {'authScheme': 'OAUTH2', 'val': {
                'status': 'ACTIVE', 'access_token': 'DO_NOT_SAVE',
                'scope': 'openid https://www.googleapis.com/auth/gmail.send PRIVATE_SCOPE',
            }},
        }
        before = len(self.calls)
        status = self.store.status('gmail')
        self.assertEqual(len(self.calls), before + 1)
        self.assertEqual(status['account_permissions'], ['Enviar e-mails'])
        self.assertIs(status['account_permissions_partial'], True)
        data = dict(payload(status), connection_setup=connection_setup(True))
        snapshot = public_snapshot(data, SCOPE, 'owner')
        self.assertEqual(snapshot['integrations'][1]['account']['permissions'], ['Enviar e-mails'])
        self.assertFalse(snapshot['integrations'][1]['agent_access']['verified'])
        for secret in ('DO_NOT_SAVE', 'PRIVATE_SCOPE', 'googleapis.com', 'mail.google.com', 'ca_test', 'ac_test'):
            self.assertNotIn(secret, json.dumps(status))
            self.assertNotIn(secret, json.dumps(snapshot))
        self.assertNotIn('PRIVATE_SCOPE', str(list(self.store.db.iterdump())))

        active = copy.deepcopy(self.override)
        for changes in (
            {'toolkit': {'slug': 'googledrive'}}, {'user_id': 'other-user'}, {'id': 'ca_other'},
            {'auth_config': {'id': 'ac_other'}}, {'status': 'EXPIRED'}, {'is_disabled': True},
            {'auth_config': {'id': 'ac_test', 'auth_scheme': 'API_KEY'}},
            {'state': {'authScheme': 'API_KEY', 'val': active['state']['val']}},
            {'state': {'authScheme': 'OAUTH2', 'val': {'status': 'EXPIRED', 'scope': 'PRIVATE_SCOPE'}}},
            {'state': {'authScheme': 'OAUTH2', 'val': {'scope': None}}},
        ):
            with self.subTest(changes=changes):
                self.override = active | changes
                self.assertNotIn('account_permissions', self.store.status('gmail'))

    def test_scope_labels_are_exact_and_keep_provider_specific_reach(self):
        for provider, scope, labels, partial in (
            ('gmail', 'https://www.googleapis.com/auth/gmail.readonly', ['Ler e-mails'], False),
            ('googlecalendar', 'https://www.googleapis.com/auth/calendar.events.owned.readonly',
             ['Ler eventos de agendas próprias'], False),
            ('googledrive', 'https://www.googleapis.com/auth/drive.file https://www.googleapis.com/auth/drive.file.bad',
             ['Criar arquivos e gerenciar arquivos compartilhados com o app'], True),
            ('slack', 'chat:write, channels:history', ['Enviar mensagens', 'Ler mensagens de canais públicos'], False),
            ('github', 'public_repo,read:org', ['Ler e gerenciar repositórios públicos', 'Consultar organizações e equipes'], False),
            ('hubspot', 'oauth crm.objects.contacts.read', ['Consultar contatos do CRM'], False),
            ('supabase', 'projects:write, projects:read storage:read database:write',
             ['Projetos (leitura e escrita)', 'Banco de dados (escrita)', 'Configuração do Storage (leitura)'], False),
            ('gmail', 'repo', [], True),
        ):
            with self.subTest(provider=provider, scope=scope):
                account = {'auth_config': {}, 'state': {'authScheme': 'OAUTH2', 'val': {'scope': scope}}}
                self.assertEqual(granted_permissions(provider, account),
                                 {'account_permissions': labels, 'account_permissions_partial': partial})
        for invalid in (' ', None, ['repo'], 'repo\n', 'repo' + 'a' * 4096, 'a ' * 129):
            account = {'auth_config': {}, 'state': {'authScheme': 'OAUTH2', 'val': {'scope': invalid}}}
            self.assertEqual(granted_permissions('github', account), {})

    def test_pending_consent_link_is_durable_and_only_visible_to_initiating_actor(self):
        key_a, key_b = str(uuid4()), str(uuid4())
        first = self.store.mutate('connect', 'gmail', USER_A, key_a)
        self.assertIsNotNone(first['connect_url'])
        self.assertIsNone(self.store.status('gmail')['connect_url'])
        second = self.store.mutate('connect', 'gmail', USER_B, key_b)
        self.assertEqual(second['state'], 'connecting')
        self.assertIsNone(second['connect_url'])
        self.assertFalse(second['can_connect'])
        self.store.close()
        self.store = self.make_store()
        # Replays and reads after a process restart cannot transfer consent.
        self.assertEqual(self.store.mutate('connect', 'gmail', USER_A, key_a)['connect_url'], first['connect_url'])
        self.assertIsNone(self.store.mutate('connect', 'gmail', USER_B, key_b)['connect_url'])
        for actor in (USER_A, USER_B, None):
            snapshot = self.store.snapshot(actor_id=actor)
            gmail = next(item for item in snapshot if item['id'] == 'gmail')
            self.assertEqual(gmail['state'], 'connecting')
            self.assertEqual(gmail['connect_url'], first['connect_url'] if actor == USER_A else None)
        self.assertEqual(sum(request.url.path.endswith('/link') for request in self.calls), 1)
        self.state = 'ACTIVE'
        for actor in (USER_A, USER_B):
            item = self.store.status('gmail', actor)
            self.assertEqual(item['state'], 'connected')
            self.assertIsNone(item['connect_url'])

    def test_legacy_consent_without_initiator_does_not_reveal_link_or_duplicate(self):
        self.store.mutate('connect', 'gmail', USER_A, str(uuid4()))
        self.store.db.execute('DROP TABLE composio_consent_actors')
        self.store.close()
        self.store = self.make_store()
        # Additive table migration does not guess an owner from historical commands.
        for actor in (USER_A, USER_B):
            result = self.store.mutate('connect', 'gmail', actor, str(uuid4()))
            self.assertEqual(result['state'], 'connecting')
            self.assertIsNone(result['connect_url'])
        self.assertEqual(sum(request.url.path.endswith('/link') for request in self.calls), 1)

    def test_inactive_pending_consent_reuse_does_not_replace_another_actors_link(self):
        first = self.store.mutate('connect', 'gmail', USER_A, str(uuid4()))
        self.state = 'INACTIVE'
        result = self.store.mutate('connect', 'gmail', USER_B, str(uuid4()))
        self.assertEqual(result['state'], 'connecting')
        self.assertIsNone(result['connect_url'])
        self.assertEqual(self.store.status('gmail', USER_A)['connect_url'], first['connect_url'])
        self.assertEqual(sum(request.url.path.endswith('/link') for request in self.calls), 1)

    def test_cross_tenant_profile_and_remote_identity_not_reused(self):
        self.store.mutate('connect', 'gmail', USER_A, str(uuid4()))
        for scope in ((ORG_B, AGENT_B, 'default'), (ORG_A, AGENT_A, 'sales')):
            other = self.make_store(scope)
            try:
                self.assertNotEqual(self.store.user_id, other.user_id)
                before = len(self.calls)
                self.assertEqual(other.status('gmail')['state'], 'disconnected')
                self.assertEqual(len(self.calls), before)
            finally:
                other.close()
        self.state = 'ACTIVE'
        for override in ({'user_id': 'other-user'}, {'toolkit': {'slug': 'slack'}}, {'auth_config': {'id': 'ac_other'}}):
            self.override = override
            result = self.store.status('gmail')
            self.assertEqual(result['state'], 'error')
            self.assertFalse(result['can_connect'])

    def test_absent_config_does_not_call_provider(self):
        store = ComposioConnectStore(':memory:', SCOPE)
        try:
            self.assertTrue(all(row['state'] == 'not_configured' for row in store.snapshot()))
            with self.assertRaises(BrokerError):
                store.mutate('connect', 'gmail', USER_A, str(uuid4()))
            self.assertFalse(self.calls)
        finally:
            store.close()

    def test_uncertain_post_durable_barrier_no_auto_duplicate(self):
        self.fail_post = True
        key = str(uuid4())
        with self.assertRaises(BrokerError):
            self.store.mutate('connect', 'gmail', USER_A, key)
        before = len(self.calls)
        self.store.close()
        self.store = self.make_store()
        for new_key in (key, str(uuid4())):
            with self.assertRaises(BrokerError) as error:
                self.store.mutate('connect', 'gmail', USER_A, new_key)
            self.assertEqual(error.exception.code, 'pending_command')
        self.assertEqual(len(self.calls), before)
        self.assertEqual(self.store.status('gmail')['reason_code'], 'pending_command')

    def test_bad_link_and_expired_link_never_claim_connection(self):
        self.override = {'redirect_url': 'https://evil.example/link/id'}
        with self.assertRaises(BrokerError):
            self.store.mutate('connect', 'gmail', USER_A, str(uuid4()))
        self.assertIsNone(self.store._row('gmail'))

    def test_disconnect_revokes_real_account_and_is_idempotent(self):
        self.store.mutate('connect', 'gmail', USER_A, str(uuid4()))
        self.state = 'ACTIVE'
        key = str(uuid4())
        self.assertEqual(self.store.mutate('disconnect', 'gmail', USER_A, key)['state'], 'disconnected')
        self.store.mutate('disconnect', 'gmail', USER_A, key)
        self.assertEqual(sum(request.url.path.endswith('/revoke') for request in self.calls), 1)


class ComposioCatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.database = str(Path(self.temp.name) / 'catalog.sqlite')
        self.calls, self.accounts, self.overrides = [], {}, {}
        self.pages = [[toolkit('linear'), toolkit('airtable')], [toolkit('asana')]]
        self.lost_response = None
        self.clickup_link_count = 0
        self.store = self.new_store()

    def tearDown(self):
        self.store.close()

    def new_store(self, scope=SCOPE, **kwargs):
        return ComposioConnectStore(self.database, scope, api_key='FAKE_TEST_KEY', transport=httpx.MockTransport(self.upstream), **kwargs)

    def upstream(self, request):
        self.calls.append(request)
        path = request.url.path.removeprefix('/api/v3.1')
        self.assertEqual(request.url.host, 'backend.composio.dev')
        if path == '/toolkits':
            self.assertEqual(request.method, 'GET')
            if 'search' in request.url.params and not request.url.params['search']:
                return httpx.Response(400, json={'error': {'errors': ['Search query must be at least 1 character long']}})
            self.assertEqual(request.url.params['limit'], '24')
            self.assertEqual(request.url.params['type'], 'native')
            index = 1 if request.url.params.get('cursor') else 0
            return httpx.Response(200, json={'items': self.pages[index], 'next_cursor': 'private-page-two' if index == 0 else None})
        if path.startswith('/toolkits/'):
            slug = path.rsplit('/', 1)[1]
            if slug == 'missing':
                return httpx.Response(404, json={})
            return httpx.Response(200, json=self.overrides.get(slug, toolkit(slug)))
        if path == '/auth_configs':
            body = json.loads(request.content)
            slug = body['toolkit']['slug']
            if self.lost_response == 'config':
                raise httpx.ReadTimeout('Unknown creation outcome')
            scheme = 'API_KEY' if body['auth_config']['type'] == 'use_custom_auth' else 'OAUTH2'
            return httpx.Response(201, json={'toolkit': {'slug': slug}, 'auth_config': {
                'id': 'ac_' + slug, 'auth_scheme': scheme, 'is_composio_managed': scheme != 'API_KEY'}})
        if path == '/connected_accounts/link':
            body = json.loads(request.content)
            slug = body['auth_config_id'].removeprefix('ac_')
            account = 'ca_' + slug
            if slug == 'clickup':
                self.clickup_link_count += 1
                account = f'{account}_{self.clickup_link_count}'
            if 'alias' in body:
                account += '_' + body['alias']
            self.accounts[account] = {'id': account, 'user_id': body['user_id'],
                'toolkit': {'slug': slug}, 'auth_config': {'id': body['auth_config_id']}, 'status': 'INITIATED'}
            if self.lost_response == 'link':
                raise httpx.ReadTimeout('Unknown link outcome')
            return httpx.Response(201, json={'connected_account_id': account,
                'redirect_url': 'https://connect.composio.dev/link/ln_' + (account if 'alias' in body else slug),
                'expires_at': (utc_now() + timedelta(minutes=10)).isoformat(), 'link_token': 'NEVER_PUBLIC'})
        if path.startswith('/connected_accounts/') and path.endswith('/status'):
            self.assertEqual(request.method, 'PATCH')
            self.assertEqual(json.loads(request.content), {'enabled': False})
            if self.lost_response == 'disable':
                raise httpx.ReadTimeout('Unknown disable outcome')
            self.accounts[path.split('/')[2]]['is_disabled'] = True
            return httpx.Response(200, json={'success': True})
        if path == '/tools/execute/GOOGLESUPER_GET_ABOUT':
            body = json.loads(request.content)
            account = self.accounts[body['connected_account_id']]
            self.assertEqual(body['user_id'], account['user_id'])
            return httpx.Response(200, json={'successful': True, 'error': None, 'data': {
                'user': {'emailAddress': account['email']}}})
        if path == '/tools/execute/proxy':
            body = json.loads(request.content)
            self.assertEqual(body['endpoint'], 'https://slack.com/api/search.messages')
            account = self.accounts[body['connected_account_id']]
            self.assertEqual(body['user_id'], account['user_id'])
            return httpx.Response(200, json={'status': 200, 'data': {'ok': True, 'messages': {'matches': [
                {'text': account['fixture_message'], 'ts': '1764811800', 'channel': {'name': 'geral'}, 'user': 'U01'},
            ]}}})
        if path.startswith('/connected_accounts/ca_clickup_') or path.removesuffix('/revoke') == '/connected_accounts/ca_googlesheets':
            if path.endswith('/revoke'):
                return httpx.Response(400, json={})
            if request.method == 'DELETE':
                if self.lost_response == 'delete':
                    raise httpx.ReadTimeout('Unknown delete outcome')
                account = path.rsplit('/', 1)[1]
                del self.accounts[account]
                return httpx.Response(200, json={'success': True})
        if path.startswith('/connected_accounts/') and path.endswith('/revoke'):
            account = path.split('/')[2]
            self.accounts[account]['status'] = 'REVOKED'
            return httpx.Response(200, json={'connected_account': self.accounts[account]})
        if path.startswith('/connected_accounts/'):
            return httpx.Response(200, json=self.accounts[path.rsplit('/', 1)[1]])
        self.fail('Unexpected private API request: ' + path)

    def posts(self, suffix):
        return [request for request in self.calls if request.method == 'POST' and request.url.path.endswith(suffix)]

    def test_clickup_requested_actions_are_checked_first_after_reconnect(self):
        for toolkit in ('gmail', 'clickup'):
            self.store.mutate('connect', toolkit, USER_A, str(uuid4()))
            self.accounts[self.store._row(toolkit)['account']]['status'] = 'ACTIVE'
        self.store.mutate('disconnect', 'clickup', USER_A, str(uuid4()))
        self.store.mutate('connect', 'clickup', USER_A, str(uuid4()))
        new_account = self.store._row('clickup')['account']
        self.accounts[new_account]['status'] = 'ACTIVE'
        self.store.status_cache.clear()
        self.calls.clear()
        self.assertIn('clickup_list_workspaces',
                      self.store.read_tools(USER_B, shared=True, preferred_toolkit='clickup')['tools'])
        self.assertTrue(self.calls[0].url.path.endswith('/' + new_account))

    def test_clickup_disconnect_removes_the_account_when_revocation_is_unsupported(self):
        self.store.mutate('connect', 'clickup', USER_A, str(uuid4()))
        account = self.store._row('clickup')['account']
        self.accounts[account]['status'] = 'ACTIVE'
        self.assertIn('clickup_list_workspaces', self.store.read_tools(USER_A, shared=True)['tools'])
        status = next(row for row in self.store.snapshot(actor_id=USER_B, whatsapp_shared_agent=True)
                      if row['id'] == 'clickup')
        self.assertEqual(status['clickup_task_creation'], 'available')
        self.assertFalse(status['clickup_task_creation_verified'])
        self.assertIs(status['agent_actions'], False)
        self.assertIs(next(row for row in self.store.snapshot(actor_id=USER_A) if row['id'] == 'clickup')['agent_actions'], True)
        self.assertNotIn('agent_read_actions', status)  # WhatsApp availability follows the agent, not the panel viewer.

        key = str(uuid4())
        self.assertEqual(self.store.mutate('disconnect', 'clickup', USER_A, key)['state'], 'disconnected')
        self.assertEqual(self.store.mutate('disconnect', 'clickup', USER_A, key)['state'], 'disconnected')
        deleted = [call.url.path for call in self.calls if call.method == 'DELETE']
        self.assertEqual(deleted, ['/api/v3.1/connected_accounts/' + account])
        self.assertNotIn('clickup_list_workspaces', self.store.read_tools(USER_A, shared=True)['tools'])
        with self.assertRaises(BrokerError) as blocked:
            self.store.read_execute(USER_A, 'clickup_list_workspaces', {}, shared=True)
        self.assertEqual(blocked.exception.code, 'integration_not_connected')

        self.assertEqual(self.store.mutate('connect', 'clickup', USER_A, str(uuid4()))['state'], 'connecting')
        self.assertNotEqual(self.store._row('clickup')['account'], account)
        self.assertEqual(self.store.mutate('disconnect', 'clickup', USER_A, key)['state'], 'connecting')
        self.assertEqual(sum(call.method == 'DELETE' for call in self.calls), 1)
        self.accounts[self.store._row('clickup')['account']]['status'] = 'ACTIVE'
        status = next(row for row in self.store.snapshot(actor_id=USER_B, whatsapp_shared_agent=True)
                      if row['id'] == 'clickup')
        self.assertEqual(status['clickup_task_creation'], 'available')
        self.assertFalse(status['clickup_task_creation_verified'])
        self.assertIn('clickup_list_workspaces', self.store.read_tools(USER_B, shared=True)['tools'])

    def test_disconnect_removes_expired_google_link_if_revocation_is_unsupported(self):
        self.store.mutate('connect', 'googlesheets', USER_A, str(uuid4()))
        account = self.store._row('googlesheets')['account']
        self.accounts[account]['status'] = 'ACTIVE'
        with self.assertRaises(BrokerError) as result:
            self.store.mutate('disconnect', 'googlesheets', USER_A, str(uuid4()))
        self.assertEqual(result.exception.code, 'integration_revocation_unsupported')
        self.assertTrue(account in self.accounts)

        self.accounts[account]['status'] = 'EXPIRED'
        result = self.store.mutate('disconnect', 'googlesheets', USER_A, str(uuid4()))
        self.assertEqual(result['state'], 'disconnected')
        self.assertNotIn(account, self.accounts)

    def test_uncertain_clickup_removal_blocks_tool_use_and_duplicate_mutation(self):
        self.store.mutate('connect', 'clickup', USER_A, str(uuid4()))
        account = self.store._row('clickup')['account']
        self.accounts[account]['status'] = 'ACTIVE'
        self.lost_response = 'delete'
        with self.assertRaises(BrokerError):
            self.store.mutate('disconnect', 'clickup', USER_A, str(uuid4()))
        self.assertEqual(self.store.status('clickup')['reason_code'], 'pending_command')
        with self.assertRaises(BrokerError) as blocked:
            self.store.read_execute(USER_A, 'clickup_list_workspaces', {}, shared=True)
        self.assertEqual(blocked.exception.code, 'integration_unavailable')
        with self.assertRaises(BrokerError) as pending:
            self.store.mutate('disconnect', 'clickup', USER_A, str(uuid4()))
        self.assertEqual(pending.exception.code, 'pending_command')
        self.assertEqual(sum(call.method == 'DELETE' for call in self.calls), 1)

    def test_catalog_read_only_cache_pagination_and_scope_bound_cursor(self):
        first = self.store.catalog('issue')
        self.assertEqual([item['id'] for item in first['items']], ['linear', 'airtable'])
        self.assertNotEqual(first['next_cursor'], 'private-page-two')
        self.assertEqual(self.store.catalog('issue'), first)
        self.assertEqual(len(self.calls), 1, 'same page is cached')
        for query in ('other', ''):
            with self.assertRaises(BrokerError):
                self.store.catalog(query, first['next_cursor'])
        for scope in ((ORG_B, AGENT_B, 'default'), (ORG_A, AGENT_A, 'sales')):
            other = self.new_store(scope)
            try:
                with self.assertRaises(BrokerError):
                    other.catalog('issue', first['next_cursor'])
            finally:
                other.close()
        second = self.store.catalog('issue', first['next_cursor'])
        self.assertEqual([item['id'] for item in second['items']], ['asana'])
        self.assertIsNone(second['next_cursor'])
        self.assertEqual(self.calls[-1].url.params['cursor'], 'private-page-two')
        self.store.db.execute('UPDATE composio_catalog_cursors SET expires=0')
        with self.assertRaises(BrokerError):
            self.store.catalog('issue', first['next_cursor'])
        self.assertFalse(any(request.method == 'POST' for request in self.calls))

    def test_opening_catalog_without_search_matches_provider_validation(self):
        result = self.store.catalog('   ')
        self.assertTrue(result['items'])
        self.assertNotIn('search', self.calls[-1].url.params)
        self.store.catalog('issue')
        self.assertEqual(self.calls[-1].url.params['search'], 'issue')

    def test_native_numeric_and_underscore_toolkits_can_be_listed_and_selected(self):
        self.pages[0] = [toolkit(identifier) for identifier in ('0codekit', '_1password', '_2chat')]
        page = self.store.catalog()
        self.assertEqual([item['id'] for item in page['items']], ['0codekit', '_1password', '_2chat'])
        result = self.store.mutate('connect', '_2chat', USER_A, str(uuid4()))
        self.assertEqual(result['id'], '_2chat')
        self.assertEqual(result['state'], 'connecting')
        self.assertEqual(json.loads(self.posts('/auth_configs')[0].content)['toolkit']['slug'], '_2chat')

    def test_metadata_is_bounded_no_private_fields_and_reserved_channel(self):
        self.pages[0] = [toolkit('linear', meta={'description': 'Long\n' * 1000, 'logo': 'https://private/secret'},
                                  access_token='NEVER_PUBLIC', base_url='https://private/secret'), toolkit('whatsapp')]
        result = self.store.catalog()
        self.assertEqual(len(result['items']), 1)
        self.assertLessEqual(len(result['items'][0]['description']), 600)
        self.assertNotIn('NEVER_PUBLIC', json.dumps(result))
        self.assertNotIn('https://private', str(list(self.store.db.iterdump())))
        self.pages[0] = [toolkit('../escape')]
        with self.assertRaises(BrokerError):
            self.store.catalog('new')

    def test_dynamic_connect_creates_one_config_and_link_survives_restart(self):
        key = str(uuid4())
        result = self.store.mutate('connect', 'linear', USER_A, key)
        self.assertEqual(result['state'], 'connecting')
        self.assertEqual(len(self.posts('/auth_configs')), 1)
        self.assertEqual(json.loads(self.posts('/auth_configs')[0].content),
                         {'toolkit': {'slug': 'linear'}, 'auth_config': {'type': 'use_composio_managed_auth'}})
        self.store.close()
        self.store = self.new_store()
        self.store.mutate('connect', 'linear', USER_A, key)
        self.store.mutate('connect', 'linear', USER_B, str(uuid4()))
        self.assertEqual(len(self.posts('/auth_configs')), 1)
        self.assertEqual(len(self.posts('/connected_accounts/link')), 1)
        self.accounts['ca_linear']['status'] = 'ACTIVE'
        rows = self.store.snapshot()
        data = dict(payload(), integrations=rows, connection_setup=self.store.setup())
        shown = public_snapshot(data, SCOPE, 'owner')
        item = next(item for item in shown['integrations'] if item['id'] == 'linear')
        self.assertEqual((item['name'], item['state']), ('Linear', 'connected'))
        self.assertIsNone(item['connect_url'])
        self.assertNotIn('NEVER_PUBLIC', str(list(self.store.db.iterdump())))

    def test_whatsapp_hosted_oauth_uses_provider_completion_and_private_status(self):
        self.store.callback_url = 'https://example.com/doers'
        url = 'https://connect.composio.dev/link/ln_clickup'
        self.assertEqual(self.store.whatsapp_oauth('link', 'clickup', USER_A, str(uuid4())),
                         {'toolkit': 'clickup', 'state': 'connecting', 'connect_url': url})
        self.assertNotIn('callback_url', json.loads(self.posts('/connected_accounts/link')[0].content))
        self.assertEqual(self.store.whatsapp_oauth('link', 'clickup', USER_B, str(uuid4())),
                         {'toolkit': 'clickup', 'state': 'connecting'})
        self.assertEqual(self.store.whatsapp_oauth('status', None, USER_A),
                         {'toolkit': 'clickup', 'state': 'connecting'})
        self.accounts['ca_clickup_1']['status'] = 'ACTIVE'
        active = {'toolkit': 'clickup', 'state': 'connected'}
        self.assertEqual(self.store.whatsapp_oauth('status', None, USER_A), active)
        self.assertEqual(self.store.whatsapp_oauth('link', 'clickup', USER_A, str(uuid4())), active)
        self.assertEqual(len(self.posts('/connected_accounts/link')), 1)

    def test_two_whatsapp_accounts_survive_restart_and_route_exactly_without_replacing_gmail(self):
        from backend.tenant_integration_broker import IntegrationBroker
        from backend.integration_configuration_service import DisabledBridge

        self.store.mutate('connect', 'gmail', USER_B, str(uuid4()))
        self.accounts['ca_gmail']['status'] = 'ACTIVE'
        keys = {alias: str(uuid4()) for alias in ('pessoal', 'empresa')}

        def broker_for_store():
            broker = IntegrationBroker(dict(organization_id=ORG_A, agent_id=AGENT_A,
                whatsapp_shared_agent_access=True, whatsapp_additional_account_people=[USER_A]),
                str(Path(self.temp.name) / 'commands.sqlite'), DisabledBridge(), composio=self.store)
            self.addCleanup(broker.db.close)
            return broker

        broker = broker_for_store()

        def request(action, alias=None, actor=USER_A, key=None, slug='googlesuper'):
            options = {'alias': alias} if alias is not None else {}
            return broker.request('whatsapp_oauth', *SCOPE[:2], actor_id=actor, action=action,
                                  toolkit=slug, idempotency_key=key, **options)

        emails = {'pessoal': 'pessoal@example.com', 'empresa': 'empresa@example.com'}
        urls, ids = {}, {}
        for alias, key in keys.items():
            item = request('add', alias, key=key)
            self.assertEqual(item['state'], 'connecting')
            urls[alias] = item['connect_url']
            self.assertEqual(request('add', alias, key=key), item)
            self.assertNotIn('connect_url', request('status_account', alias))
            ids[alias] = self.store._additional_row('googlesuper', USER_A, alias)['account']
            self.accounts[ids[alias]].update(status='ACTIVE', email=emails[alias])
            self.assertEqual(request('status_account', alias)['state'], 'connected')
        self.assertNotEqual(urls['pessoal'], urls['empresa'])
        self.assertNotEqual(self.accounts[ids['pessoal']]['user_id'], self.accounts['ca_gmail']['user_id'])
        self.assertEqual(len(self.posts('/connected_accounts/link')), 3)
        with self.assertRaises(BrokerError) as blocked:
            request('status_account', 'pessoal', actor=USER_B)
        self.assertEqual(blocked.exception.status, 403)
        self.assertEqual(self.store.whatsapp_oauth('status_account', 'googlesuper', USER_B, alias='pessoal')['state'],
                         'not_found')

        self.store.close()
        self.store = self.new_store()
        broker = broker_for_store()
        self.assertEqual(request('list_accounts')['accounts'],
                         [{'alias': 'empresa', 'state': 'registered'}, {'alias': 'pessoal', 'state': 'registered'}])
        for actor in (USER_A, USER_B):
            result = broker.request('whatsapp_agent_read_tools', *SCOPE[:2], actor_id=actor)
            self.assertIn('gmail_list_recent_messages', result['tools'])
            self.assertNotIn('google_super_account_identity', result['tools'])
        result = broker.request('whatsapp_agent_read_tools', *SCOPE[:2], actor_id=USER_A,
                                additional_accounts=True, preferred_toolkit='googlesuper')
        self.assertIn('google_super_account_identity', result['tools'])

        def identify(alias, actor=USER_A):
            return broker.request('whatsapp_agent_read_execute', *SCOPE[:2], actor_id=actor,
                                  tool_name='google_super_account_identity', arguments={'account_alias': alias})

        for alias in keys:
            self.assertIn(emails[alias], str(identify(alias)))
            self.assertEqual(json.loads(self.posts('/GOOGLESUPER_GET_ABOUT')[-1].content)['connected_account_id'],
                             ids[alias])
        with self.assertRaises(BrokerError):
            identify('empresa', actor=USER_B)
        self.assertEqual(request('disconnect_account', 'pessoal', key=str(uuid4()))['state'], 'disabled')
        with self.assertRaises(BrokerError):
            identify('pessoal')
        self.assertIn(emails['empresa'], str(identify('empresa')))
        self.assertEqual(self.store._row('gmail')['account'], 'ca_gmail')
        self.assertEqual(self.store.status('gmail', USER_B)['state'], 'connected')
        self.assertFalse(any(call.url.path.endswith('/revoke') for call in self.calls))

    def test_additional_account_uncertain_outcome_isolated_to_alias_and_actor(self):
        self.lost_response = 'link'
        with self.assertRaises(BrokerError):
            self.store.whatsapp_oauth('add', 'notion', USER_A, str(uuid4()), alias='pessoal')
        self.lost_response = None
        with self.assertRaises(BrokerError) as pending:
            self.store.whatsapp_oauth('add', 'notion', USER_A, str(uuid4()), alias='pessoal')
        self.assertEqual(pending.exception.code, 'pending_command')
        self.assertEqual(len(self.posts('/connected_accounts/link')), 1)
        for actor, alias in ((USER_A, 'empresa'), (USER_B, 'pessoal')):
            self.assertEqual(self.store.whatsapp_oauth('add', 'notion', actor, str(uuid4()), alias=alias)['state'],
                             'connecting')
        self.assertEqual(self.store.status('notion', USER_B)['state'], 'disconnected')

    def test_disconnect_confirmation_is_bound_to_the_account_checked_before_a_reconnect(self):
        from backend.integration_configuration_service import DisabledBridge
        from backend.tenant_integration_broker import IntegrationBroker

        broker = IntegrationBroker(dict(organization_id=ORG_A, agent_id=AGENT_A,
            whatsapp_shared_agent_access=True, whatsapp_additional_account_people=[USER_A]),
            str(Path(self.temp.name) / 'commands.sqlite'), DisabledBridge(), composio=self.store)
        self.addCleanup(broker.db.close)

        def oauth(action, alias, **options):
            return broker.request('whatsapp_oauth', *SCOPE[:2], actor_id=USER_A, action=action,
                                  toolkit='googlesuper', alias=alias, **options)

        self.store.mutate('connect', 'gmail', USER_B, str(uuid4()))
        self.accounts['ca_gmail']['status'] = 'ACTIVE'
        for alias in ('pessoal', 'empresa'):
            oauth('add', alias, idempotency_key=str(uuid4()))
            account = self.store._additional_row('googlesuper', USER_A, alias)['account']
            self.accounts[account]['status'] = 'ACTIVE'
        previous_status = oauth('status_account', 'pessoal')
        self.assertEqual(previous_status['state'], 'connected')
        previous = self.store._additional_row('googlesuper', USER_A, 'pessoal')['account']
        self.accounts[previous]['status'] = 'EXPIRED'
        oauth('add', 'pessoal', idempotency_key=str(uuid4()))
        new = self.store._additional_row('googlesuper', USER_A, 'pessoal')['account']
        self.accounts[new]['status'] = 'ACTIVE'

        def disconnect(revision):
            return oauth('disconnect_account', 'pessoal', idempotency_key=str(uuid4()),
                         expected_connection_revision=revision)

        with self.assertRaises(BrokerError) as stale:
            disconnect(previous_status['connection_revision'])
        self.assertEqual(stale.exception.code, 'integration_connection_changed')
        self.assertFalse(any(call.method == 'PATCH' for call in self.calls))
        current_status = oauth('status_account', 'pessoal')
        self.assertNotEqual(current_status['connection_revision'], previous_status['connection_revision'])
        self.assertEqual(disconnect(current_status['connection_revision'])['state'], 'disabled')
        self.assertEqual([call.url.path.rsplit('/', 2)[1] for call in self.calls if call.method == 'PATCH'], [new])
        self.assertEqual(oauth('status_account', 'empresa')['state'], 'connected')
        self.assertEqual(self.store.status('gmail', USER_B)['state'], 'connected')

    def test_oauth_notice_verifies_the_current_generation_without_exposing_consent(self):
        slug = 'googlesuper'
        self.store.whatsapp_oauth('add', slug, USER_A, str(uuid4()), alias='pessoal')
        self.store.whatsapp_oauth('add', slug, USER_A, str(uuid4()), alias='empresa')
        personal = self.store._additional_row(slug, USER_A, 'pessoal')
        business = self.store._additional_row(slug, USER_A, 'empresa')
        self.accounts[personal['account']]['status'] = 'ACTIVE'
        self.calls.clear()
        notices = self.store.whatsapp_oauth_notice_rows(USER_A)['accounts']
        self.assertEqual(self.calls, [])
        self.assertEqual({notice['alias'] for notice in notices}, {'empresa', 'pessoal'})
        for notice in notices:
            self.assertEqual(set(notice), {'toolkit', 'alias', 'notice_id'})
            self.assertRegex(notice['notice_id'], r'\A[0-9a-f]{64}\Z')
        business_notice, personal_notice = sorted(notices, key=lambda notice: notice['alias'])

        def status(notice, actor=USER_A):
            return self.store.whatsapp_oauth_notice_status(actor, **notice)

        self.assertEqual(status(personal_notice), dict(personal_notice, state='connected', name='Googlesuper'))
        self.assertTrue(self.calls[-1].url.path.endswith('/' + personal['account']))
        self.assertEqual(status(business_notice)['state'], 'connecting')
        self.assertTrue(self.calls[-1].url.path.endswith('/' + business['account']))
        self.assertEqual(status(personal_notice, actor=USER_B)['state'], 'not_found')
        self.assertEqual(status(dict(business_notice, notice_id=personal_notice['notice_id']))['state'], 'not_found')

        self.store.close()
        self.store = self.new_store()
        self.assertEqual(self.store.whatsapp_oauth_notice_rows(USER_A)['accounts'], notices)
        self.accounts[business['account']]['status'] = 'ACTIVE'
        self.assertEqual(status(business_notice)['state'], 'connected')
        self.accounts[business['account']]['user_id'] = 'foreign-principal'
        with self.assertRaises(BrokerError) as invalid:
            status(business_notice)
        self.assertEqual(invalid.exception.code, 'integration_response_invalid')
        self.accounts[business['account']]['user_id'] = self.store._additional_user_id(USER_A)

        self.store.whatsapp_oauth('disconnect_account', slug, USER_A, str(uuid4()), alias='empresa')
        self.store.whatsapp_oauth('add', slug, USER_A, str(uuid4()), alias='empresa')
        replaced = next(notice for notice in self.store.whatsapp_oauth_notice_rows(USER_A)['accounts']
                        if notice['alias'] == 'empresa')
        self.assertNotEqual(replaced['notice_id'], business_notice['notice_id'])
        self.calls.clear()
        self.assertEqual(status(business_notice)['state'], 'not_found')
        self.assertEqual(self.calls, [])
        self.assertEqual(status(replaced)['state'], 'connecting')
        self.assertNotIn(business['account'], self.calls[-1].url.path)

    def test_oauth_notice_list_is_bounded_and_includes_recently_expired_links(self):
        now = utc_now()
        for offset in range(10):
            created = now - timedelta(hours=offset)
            with patch('backend.tenant_integrations.utc_now', return_value=created), \
                    patch(__name__ + '.utc_now', return_value=created):
                self.store.whatsapp_oauth('add', 'notion', USER_A, str(uuid4()), alias=f'alias{offset}')
        self.store.whatsapp_oauth('add', 'notion', USER_B, str(uuid4()), alias='other-actor')
        self.store.mutate('connect', 'gmail', USER_A, str(uuid4()))
        with patch('backend.tenant_integrations.utc_now', return_value=now + timedelta(hours=20)):
            notices = self.store.whatsapp_oauth_notice_rows(USER_A)['accounts']
            self.assertEqual([notice['alias'] for notice in notices], ['alias0', 'alias1', 'alias2', 'alias3', 'alias4'])
            self.assertEqual(self.store.whatsapp_oauth_notice_status(USER_A, **notices[-1])['state'], 'expired')
            account = self.store._additional_row('notion', USER_A, 'alias4')['account']
            self.accounts[account]['status'] = 'ACTIVE'
            self.assertEqual(self.store.whatsapp_oauth_notice_status(USER_A, **notices[-1])['state'], 'connected')
            self.accounts[account]['status'] = 'EXPIRED'
            self.assertEqual(self.store.whatsapp_oauth_notice_status(USER_A, **notices[-1])['state'], 'expired')
        with patch('backend.tenant_integrations.utc_now', return_value=now + timedelta(hours=21)):
            self.assertEqual(self.store.whatsapp_oauth_notice_status(USER_A, **notices[-1])['state'], 'not_found')
        for offset in range(10, 65):
            self.store.whatsapp_oauth('add', 'notion', USER_A, str(uuid4()), alias=f'alias{offset}')
        self.assertEqual(len(self.store.whatsapp_oauth_notice_rows(USER_A)['accounts']), 64)
        sibling = self.new_store((*SCOPE[:2], 'sales'))
        self.addCleanup(sibling.close)
        self.assertEqual(sibling.whatsapp_oauth_notice_rows(USER_A), {'accounts': []})

    def test_oauth_notice_waits_for_an_uncertain_disconnect(self):
        self.store.whatsapp_oauth('add', 'notion', USER_A, str(uuid4()), alias='empresa')
        account = self.store._additional_row('notion', USER_A, 'empresa')['account']
        self.accounts[account]['status'] = 'ACTIVE'
        notice, = self.store.whatsapp_oauth_notice_rows(USER_A)['accounts']
        self.lost_response = 'disable'
        with self.assertRaises(BrokerError):
            self.store.whatsapp_oauth('disconnect_account', 'notion', USER_A, str(uuid4()), alias='empresa')
        self.calls.clear()
        with self.assertRaises(BrokerError) as pending:
            self.store.whatsapp_oauth_notice_status(USER_A, **notice)
        self.assertEqual(pending.exception.code, 'pending_command')
        self.assertEqual(self.calls, [])

    def test_account_selection_is_shared_by_other_integrations_with_read_actions(self):
        legacy = self.store.whatsapp_oauth('link', 'slack', USER_B, str(uuid4()))
        self.assertEqual(legacy['state'], 'connecting')
        self.accounts['ca_slack'].update(status='ACTIVE', fixture_message='Canal padrão')
        messages = {'empresa': 'Canal empresa', 'projeto': 'Canal projeto'}
        for alias, message in messages.items():
            self.store.whatsapp_oauth('add', 'slack', USER_A, str(uuid4()), alias=alias)
            account = self.store._additional_row('slack', USER_A, alias)['account']
            self.accounts[account].update(status='ACTIVE', fixture_message=message)
        result = self.store.read_tools(USER_A, shared=True, additional_accounts=True)
        self.assertIn('slack_search_messages', result['account_tools'])
        for alias, message in messages.items():
            response = self.store.read_execute(USER_A, 'slack_search_messages',
                {'consulta': 'Canal', 'account_alias': alias}, shared=True, additional_accounts=True)
            self.assertEqual(response['messages'][0]['text'], message)
        response = self.store.read_execute(USER_A, 'slack_search_messages', {'consulta': 'Canal'}, shared=True)
        self.assertEqual(response['messages'][0]['text'], 'Canal padrão')

    def test_whatsapp_connects_verifies_and_revokes_an_app_discovered_by_display_name(self):
        self.overrides['google_tasks'] = toolkit('google_tasks', name='Google Tasks')
        self.pages = [[toolkit('linear')], [self.overrides['google_tasks']]]
        link_key = str(uuid4())
        connected = self.store.whatsapp_oauth('link', 'Google Tasks', USER_A, link_key)
        self.assertEqual(connected, {'toolkit': 'google_tasks', 'name': 'Google Tasks', 'state': 'connecting',
                                     'connect_url': 'https://connect.composio.dev/link/ln_google_tasks'})
        self.assertEqual(self.store.whatsapp_oauth('link', 'google_tasks', USER_A, link_key), connected)
        self.assertNotIn('connect_url', self.store.whatsapp_oauth('link', 'Google Tasks', USER_B, str(uuid4())))
        self.accounts['ca_google_tasks']['status'] = 'ACTIVE'
        self.assertEqual(self.store.whatsapp_oauth('status', None, USER_A),
                         {'toolkit': 'google_tasks', 'name': 'Google Tasks', 'state': 'connected'})
        self.assertEqual(self.store.whatsapp_oauth('status', None, USER_B), {'state': 'provider_required'})
        with self.assertRaises(BrokerError) as other:
            self.store.whatsapp_oauth('disconnect', 'Google Tasks', USER_B, str(uuid4()))
        self.assertEqual(other.exception.code, 'integration_connection_owned')
        self.accounts['ca_google_tasks']['status'] = 'EXPIRED'
        with self.assertRaises(BrokerError) as replace:
            self.store.whatsapp_oauth('link', 'Google Tasks', USER_B, str(uuid4()))
        self.assertEqual(replace.exception.code, 'integration_connection_owned')
        disconnect_key = str(uuid4())
        for reference in ('Google Tasks', 'google_tasks'):
            self.assertEqual(self.store.whatsapp_oauth('disconnect', reference, USER_A, disconnect_key)['state'],
                             'disconnected')
        self.assertEqual(len(self.posts('/connected_accounts/link')), 1)
        self.assertEqual(sum(call.url.path.endswith('/revoke') for call in self.calls), 1)
        self.assertIsNone(self.store._row('google_tasks'))

    def test_whatsapp_catalog_asks_to_disambiguate_and_never_connects_a_similar_app(self):
        self.pages = [
            [toolkit('notes_app', name='Notes App'), toolkit('notes_work', name='Notes App')],
            [toolkit('other', name='Other App')],
        ]
        result = self.store.whatsapp_oauth('link', 'Notes App', USER_A, str(uuid4()))
        self.assertEqual(result, {'state': 'choose_toolkit', 'choices': [
            {'id': 'notes_app', 'name': 'Notes App'}, {'id': 'notes_work', 'name': 'Notes App'}]})
        result = self.store.whatsapp_oauth('link', 'Notes Ap', USER_A, str(uuid4()))
        self.assertEqual(result['state'], 'choose_toolkit')
        self.pages = [[], []]
        self.assertEqual(self.store.whatsapp_oauth('link', 'Missing Toolkit', USER_A, str(uuid4())),
                         {'state': 'toolkit_not_found', 'choices': []})
        with self.assertRaises(BrokerError):
            self.store.whatsapp_oauth('link', 'https://example.org/oauth', USER_A, str(uuid4()))
        self.assertFalse(self.posts('/connected_accounts/link'))

    def test_api_key_uses_hosted_auth_with_no_key_collected_here(self):
        self.overrides['airtable'] = toolkit('airtable', auth_schemes=['api_key'], composio_managed_auth_schemes=[],
            auth_config_details=[{'mode': 'API_KEY', 'fields': {'auth_config_creation': {'required': []}}}])
        result = self.store.whatsapp_oauth('link', 'airtable', USER_A, str(uuid4()))
        self.assertEqual(result['state'], 'connecting')
        body = json.loads(self.posts('/auth_configs')[0].content)
        self.assertEqual(body['auth_config'], {'type': 'use_custom_auth', 'auth_scheme': 'API_KEY', 'credentials': {}})
        self.assertNotIn('api_key', json.loads(self.posts('/connected_accounts/link')[0].content))

    def test_fresh_metadata_rechecks_support_before_any_creation(self):
        self.store.catalog()
        for slug, changed in [('linear', {'enabled': False}), ('airtable', {'type': 'custom'}),
                              ('github', {'is_local_toolkit': True}), ('asana', {'auth_schemes': ['basic'], 'composio_managed_auth_schemes': []})]:
            self.overrides[slug] = toolkit(slug, **changed)
            with self.assertRaises(BrokerError) as error:
                self.store.mutate('connect', slug, USER_A, str(uuid4()))
            self.assertEqual(error.exception.code, 'integration_unsupported')
        with self.assertRaises(BrokerError) as error:
            self.store.mutate('connect', 'missing', USER_A, str(uuid4()))
        self.assertEqual(error.exception.code, 'not_found')
        self.assertFalse(any(request.method == 'POST' for request in self.calls))

    def test_uncertain_auth_config_or_link_never_duplicates_with_new_key(self):
        for stage, slug in (('config', 'linear'), ('link', 'asana')):
            self.lost_response = stage
            key = str(uuid4())
            with self.assertRaises(BrokerError):
                self.store.mutate('connect', slug, USER_A, key)
            before = len(self.calls)
            self.store.close()
            self.store = self.new_store()
            for retry_key in (key, str(uuid4())):
                with self.assertRaises(BrokerError) as error:
                    self.store.mutate('connect', slug, USER_A, retry_key)
                self.assertEqual(error.exception.code, 'pending_command')
            self.assertEqual(len(self.calls), before)
        self.assertEqual(len(self.posts('/auth_configs')), 2)
        self.assertEqual(len(self.posts('/connected_accounts/link')), 1)

    def test_unknown_public_row_requires_validated_catalog_metadata(self):
        item = row('disconnected', id='linear', name='Linear', kind='composio')
        with self.assertRaises(BrokerError):
            public_snapshot(payload(item), SCOPE, 'owner')
        item.update(catalog_verified=True, description='', auth_schemes=['OAUTH2'], managed_auth_schemes=['OAUTH2'])
        self.assertEqual(public_snapshot(payload(item), SCOPE, 'owner')['integrations'][-1]['id'], 'linear')
        item['id'] = '../escape'
        with self.assertRaises(BrokerError):
            public_snapshot(payload(item), SCOPE, 'owner')

    def test_no_provider_key_is_setup_required_without_creating_config(self):
        other = ComposioConnectStore(':memory:', SCOPE)
        try:
            result = other.catalog('gmail')
            self.assertEqual(result['connection_setup']['state'], 'required')
            self.assertFalse(result['items'][0]['can_connect'], 'suggestions cannot authorize accounts')
            with self.assertRaises(BrokerError) as error:
                other.mutate('connect', 'gmail', USER_A, str(uuid4()))
            self.assertEqual(error.exception.code, 'integration_setup_required')
            self.assertFalse(self.calls)
        finally:
            other.close()

    def test_lock_contention_respects_request_budget_without_provider_effects(self):
        acquired, release = threading.Event(), threading.Event()
        def hold_lock():
            with self.store.lock:
                acquired.set()
                release.wait(3)
        worker = threading.Thread(target=hold_lock)
        worker.start()
        try:
            self.assertTrue(acquired.wait(1))
            start = time.monotonic()
            with self.store.budget(.05), self.assertRaises(BrokerError) as error:
                self.store.snapshot()
            self.assertEqual(error.exception.code, 'integration_upstream_unavailable')
            self.assertLess(time.monotonic() - start, .5)
            self.assertEqual(self.calls, [])
        finally:
            release.set()
            worker.join(1)
        # The context releases correctly, and nested acquisitions remain valid.
        with self.store.budget(), self.store._locked():
            self.assertEqual(len(self.store.snapshot()), 7)
        self.assertEqual(self.store.db.execute('PRAGMA busy_timeout').fetchone()[0], 1000)

    def test_snapshot_uses_no_seven_toolkit_reads_and_caches_verified_status(self):
        self.store.snapshot()
        self.assertEqual(self.calls, [], 'curated cards do not fetch the entire external catalog')
        self.store.mutate('connect', 'linear', USER_A, str(uuid4()))
        self.accounts['ca_linear']['status'] = 'ACTIVE'
        first = self.store.snapshot()
        before = len(self.calls)
        second = self.store.snapshot()
        self.assertEqual(len(self.calls), before)
        observed = lambda rows: next(row['observed_at'] for row in rows if row['id'] == 'linear')
        self.assertEqual(observed(first), observed(second), 'cached proof retains its real observation time')
        self.assertEqual(len(self.store.status_cache), 1)


class WhatsAppActiveIntegrationsTests(unittest.TestCase):
    def setUp(self):
        self.calls, self.accounts = [], {}
        self.respond = self.filtered_page
        self.store = ComposioConnectStore(':memory:', SCOPE, api_key='FAKE_TEST_KEY',
                                         transport=httpx.MockTransport(self.upstream))
        self.addCleanup(self.store.close)

    def upstream(self, request):
        self.calls.append(request)
        self.assertEqual(request.method, 'GET')
        self.assertEqual(request.url.path, '/api/v3.1/connected_accounts')
        return self.respond(request.url.params)

    def filtered_page(self, params):
        ids = params.get_list('connected_account_ids')
        users = params.get_list('user_ids')
        accounts = [self.accounts[account] for account in ids if account in self.accounts
                    and self.accounts[account].get('user_id') in users]
        return self.page(accounts)

    def page(self, accounts, cursor=None, *, total=None):
        return httpx.Response(200, json={'items': accounts, 'next_cursor': cursor,
                                         'total_items': len(accounts) if total is None else total})

    def account(self, toolkit, *, alias=None, actor=USER_A, status='ACTIVE', disabled=False, scope_key=None):
        scope = scope_key or self.store.scope_key
        identifier = f'ca_{toolkit}_{len(self.accounts)}'
        config = 'ac_' + toolkit
        self.store.db.execute('INSERT OR IGNORE INTO composio_auth_configs VALUES(?,?,?,?)',
                              (scope, toolkit, config, 'OAUTH2'))
        link = 'https://connect.composio.dev/link/ln_private'
        expires = (utc_now() - timedelta(days=1)).isoformat()
        if alias is None:
            self.store.db.execute('INSERT INTO composio_connections VALUES(?,?,?,?,?,?)',
                                  (scope, toolkit, identifier, config, link, expires))
            user = self.store.user_id
        else:
            self.store.db.execute('INSERT INTO composio_additional_accounts VALUES(?,?,?,?,?,?,?,?,?)',
                                  (scope, actor, toolkit, alias, identifier, config, link, expires, disabled))
            user = self.store._additional_user_id(actor)
        account = {'id': identifier, 'user_id': user, 'status': status, 'is_disabled': False,
                   'toolkit': {'slug': toolkit}, 'auth_config': {'id': config, 'is_disabled': False},
                   'alias': 'external-alias', 'data': {'access_token': 'NEVER_PUBLIC', 'email': 'private@example.org'}}
        self.accounts[identifier] = account
        return account

    def test_reads_only_the_profiles_primary_accounts_and_the_actors_aliases(self):
        gmail = self.account('gmail')
        clickup = self.account('clickup')
        self.store._save_metadata({'id': 'clickup', 'name': 'ClickUp'})
        personal = self.account('gmail', alias='pessoal')
        company = self.account('gmail', alias='empresa')
        self.account('gmail', alias='local-disabled', disabled=True)
        remote_disabled = self.account('gmail', alias='remote-disabled')
        remote_disabled['is_disabled'] = True
        config_disabled = self.account('gmail', alias='config-disabled')
        config_disabled['auth_config']['is_disabled'] = True
        expired = self.account('gmail', alias='expired', status='EXPIRED')
        self.account('slack', alias='other-actor', actor=USER_B)
        self.account('github', scope_key='other-profile')
        self.store.db.execute('INSERT INTO composio_auth_configs VALUES(?,?,?,?)',
                              (self.store.scope_key, 'notion', 'ac_notion', 'OAUTH2'))
        self.store.db.execute('INSERT INTO composio_consent_actors VALUES(?,?,?,?)',
                              (self.store.scope_key, 'gmail', gmail['id'], USER_B))
        before = self.store.db.total_changes

        integrations = [dict(toolkit='clickup', name='ClickUp', primary=True, aliases=[]),
                        dict(toolkit='gmail', name='Gmail', primary=True, aliases=['empresa', 'pessoal'])]
        self.assertEqual(self.store.whatsapp_active_integrations(USER_A),
                         {'complete': True, 'integrations': integrations})
        self.assertEqual(len(self.calls), 1)
        params = self.calls[0].url.params
        self.assertCountEqual(params.get_list('connected_account_ids'), [account['id'] for account in
                              (gmail, clickup, personal, company, remote_disabled, config_disabled, expired)])
        self.assertCountEqual(params.get_list('user_ids'), [self.store.user_id, self.store._additional_user_id(USER_A)])
        gmail['status'] = 'EXPIRED'
        integrations[1]['primary'] = False
        self.assertEqual(self.store.whatsapp_active_integrations(USER_A),
                         {'complete': True, 'integrations': integrations})
        self.assertEqual(self.store._row('gmail')['account'], gmail['id'])
        self.assertEqual(self.store.db.total_changes, before)

    def test_ignores_wrong_remote_account_user_config_toolkit_and_missing_enable_proof(self):
        gmail = self.account('gmail')
        wrong_account = self.account('slack')
        wrong_account['id'] = 'ca_unrequested'
        wrong_actor = self.account('notion', alias='trabalho')
        wrong_actor['user_id'] = self.store._additional_user_id(USER_B)
        wrong_config = self.account('hubspot')
        wrong_config['auth_config']['id'] = 'ac_wrong'
        wrong_toolkit = self.account('github')
        wrong_toolkit['toolkit']['slug'] = 'notion'
        owner_missing = self.account('googledrive')
        del owner_missing['user_id']
        disabled_missing = self.account('googlecalendar')
        del disabled_missing['is_disabled']
        self.respond = lambda params: self.page(list(self.accounts.values()))
        self.assertEqual(self.store.whatsapp_active_integrations(USER_A),
                         {'complete': False, 'integrations': [dict(toolkit='gmail', name='Gmail', primary=True, aliases=[])]})
        self.assertIn(gmail['id'], self.calls[0].url.params.get_list('connected_account_ids'))

    def test_paginates_and_retains_verified_results_when_provider_stops_responding(self):
        gmail, slack = self.account('gmail'), self.account('slack')
        first = dict(toolkit='gmail', name='Gmail', primary=True, aliases=[])
        second = dict(toolkit='slack', name='Slack', primary=True, aliases=[])

        def paged(params):
            self.assertCountEqual(params.get_list('connected_account_ids'), [gmail['id'], slack['id']])
            if params.get('cursor') is None:
                return self.page([gmail], 'private-page-two', total=2)
            self.assertEqual(params['cursor'], 'private-page-two')
            return followup()

        self.respond = paged
        followup = lambda: self.page([slack], total=2)
        self.assertEqual(self.store.whatsapp_active_integrations(USER_A),
                         {'complete': True, 'integrations': [first, second]})
        for response in (lambda: httpx.Response(429), lambda: httpx.Response(200, json={'items': None}),
                         lambda: self.page([], 'private-page-two', total=2), lambda: self.page([], total=2)):
            with self.subTest(response=response):
                followup = response
                self.assertEqual(self.store.whatsapp_active_integrations(USER_A),
                                 {'complete': False, 'integrations': [first]})

    def test_batches_large_inventories_and_respects_the_request_deadline(self):
        accounts = [self.account('gmail', alias=f'conta-{index:02}') for index in range(17)]
        result = self.store.whatsapp_active_integrations(USER_A)
        self.assertEqual([len(call.url.params.get_list('connected_account_ids')) for call in self.calls], [16, 1])
        self.assertTrue(result['complete'])
        self.assertEqual(result['integrations'][0]['aliases'], [f'conta-{index:02}' for index in range(17)])
        with self.store.budget(0):
            self.assertEqual(self.store.whatsapp_active_integrations(USER_A), {'complete': False, 'integrations': []})
        self.assertEqual(len(self.calls), 2)

        del self.accounts[accounts[0]['id']]
        result = self.store.whatsapp_active_integrations(USER_A)
        self.assertEqual([len(call.url.params.get_list('connected_account_ids')) for call in self.calls], [16, 1, 16, 1])
        self.assertFalse(result['complete'])
        self.assertEqual(result['integrations'][0]['aliases'], [f'conta-{index:02}' for index in range(1, 17)])

    def test_does_not_report_an_account_disabled_during_the_provider_lookup(self):
        gmail = self.account('gmail', alias='pessoal')

        def disabled_during_read(params):
            self.store.db.execute('UPDATE composio_additional_accounts SET disabled=1 WHERE account=?', (gmail['id'],))
            return self.page([gmail])

        self.respond = disabled_during_read
        self.assertEqual(self.store.whatsapp_active_integrations(USER_A), {'complete': False, 'integrations': []})


if __name__ == '__main__':
    unittest.main()
