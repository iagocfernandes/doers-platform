"""Exercise the panel against the real Unix listener and disposable SQLite."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest
from uuid import UUID

from fastapi import HTTPException
from fastapi.testclient import TestClient

from backend.app import create_app
from backend.broker import ControlBroker
from backend.communication_service import communication_listener
from backend.communication_protocol import READ_ARGUMENTS, READ_OPERATIONS
from backend.communication_transport import CommunicationClient, CommunicationManifest
from backend.platform import Settings, failure
from backend.tool_providers.base import ProviderContext, ProviderNotConnected, ProviderPermissionDenied, ProviderUnavailable


def uuid(number):
    return str(UUID(int=number))


ORG, OTHER, HUMAN, THIRD, BINDING, SECOND = map(uuid, range(1, 7))
HEADERS = {'X-Doers-Client': 'panel', 'Authorization': 'Bearer synthetic-viewer'}
VIEWER = {'kind': 'human', 'role': 'viewer', 'id': HUMAN}
PEER = {'kind': 'human', 'role': 'owner', 'id': THIRD}
ARI = {'kind': 'hermes', 'role': 'operator', 'binding_id': BINDING, 'profile_id': 'editorial'}
OTHER_ARI = dict(ARI, binding_id=SECOND)


class Gateway:
    role = 'viewer'
    active = True

    def verify(self, authorization):
        if authorization == 'Bearer synthetic-owner':
            return {'id': THIRD}, 'synthetic-owner'
        if authorization == HEADERS['Authorization']:
            return {'id': HUMAN}, 'synthetic-viewer'
        raise failure(401, 'session_invalid', 'Sessão inválida.')

    def memberships(self, user, token, organization_id):
        if not self.active or organization_id != ORG:
            return []
        return [{'organization_id': ORG, 'role': 'owner' if user['id'] == THIRD else self.role}]


class CommunicationTransportTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory(prefix='doers-chat-', dir='/tmp')
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.path = self.root / 'routes.json'
        self.database = self.root / 'chat.db'
        self.socket = self.root / 'chat.sock'
        self.document = {'protocol': 1, 'generation': 1, 'pilot_orgs': [ORG, OTHER], 'routes': [
            {'organization_id': ORG, 'partition_id': 'studio', 'database_path': str(self.database),
             'socket_path': str(self.socket), 'service_uid': os.geteuid(), 'allowed_peer_uids': [os.geteuid()]},
        ]}
        self.write(self.document)
        self.manifest = CommunicationManifest(self.path)
        self.client = CommunicationClient(self.manifest)
        self.route = self.manifest.load().route(ORG)
        self.gateway = Gateway()
        panel = create_app(settings=Settings(mode='supabase'), gateway=self.gateway, communication=self.client)
        self.http = TestClient(panel, base_url='http://127.0.0.1')
        self.addCleanup(self.http.close)

    def write(self, document):
        temp = self.path.with_suffix('.new')
        temp.write_text(json.dumps(document))
        temp.replace(self.path)

    def set_gate(self, generation, enabled):
        self.write(dict(self.document, generation=generation, pilot_orgs=[ORG, OTHER] if enabled else [OTHER]))

    @staticmethod
    def seed(store):
        for actor, name, key in ((VIEWER, 'Lia', 'lia'), (PEER, 'Caio', 'caio'),
                                 (ARI, 'Ari', 'ari-a'), (OTHER_ARI, 'Ari', 'ari-b')):
            store.seed_principal(actor, principal_id=key, name=name)
        store.seed_conversation({'id': 'geral', 'kind': 'channel', 'name': 'geral', 'revision': 7},
                                members=['lia', 'caio', 'ari-a', 'ari-b'])
        store.seed_conversation({'id': 'direta', 'kind': 'dm', 'name': 'Ari'}, members=['ari-a', 'ari-b'])
        store.seed_conversation({'id': 'privado', 'kind': 'private_channel', 'name': 'reservado'}, members=['ari-b'])
        store.seed_message({'id': 'primeira', 'text': 'Mensagem comum', 'time': '09:00', 'day': 'Hoje'},
                           conversation_id='geral', author_principal_id='ari-a')
        store.seed_message({'id': 'segunda', 'text': 'Mensagem em ordem', 'time': '09:01', 'day': 'Hoje'},
                           conversation_id='geral', author_principal_id='ari-b')
        store.seed_message({'id': 'privada', 'text': 'Trecho reservado'}, conversation_id='privado', author_principal_id='ari-b')

    @contextmanager
    def listener(self, seed=True):
        with communication_listener(CommunicationManifest(self.path), self.route,
                                    prepare=self.seed if seed else None) as server:
            thread = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05})
            thread.start()
            try:
                yield server
            finally:
                server.shutdown()
                thread.join()

    def get(self, path, *, org=ORG, headers=HEADERS, **args):
        return self.http.get('/api/communication/' + path, headers=headers, params={'organization_id': org, **args})

    def assert_error(self, response, status, code):
        self.assertEqual(response.status_code, status, response.text)
        self.assertEqual(response.json()['detail']['code'], code)

    def test_transport_and_authority_accept_only_the_shared_read_vocabulary(self):
        from backend import communication_transport, office_chat
        self.assertIs(communication_transport.READ_OPERATIONS, READ_OPERATIONS)
        self.assertIs(office_chat.READ_ARGUMENTS, READ_ARGUMENTS)
        self.assertEqual(frozenset(READ_ARGUMENTS), READ_OPERATIONS)
        with self.listener() as server:
            for operation in ('chat_read_message', 'chat_post_message'):
                for request in (
                    lambda: self.client.request(ORG, VIEWER, operation),
                    lambda: server.store.request(operation, VIEWER, 1),
                ):
                    with self.assertRaises(HTTPException) as rejected:
                        request()
                    self.assertEqual(rejected.exception.detail['code'], 'invalid_request')
            with self.assertRaises(HTTPException) as unexpected:
                self.client.request(ORG, VIEWER, 'chat_context', target={})
            self.assertEqual(unexpected.exception.detail['code'], 'invalid_request')

    def test_manifest_fails_closed_on_duplicates_regression_and_same_generation_changes(self):
        for document in (
            dict(self.document, generation=0),
            dict(self.document, pilot_orgs=[OTHER]),
            dict(self.document, generation=2, routes=[self.document['routes'][0]] * 2),
            dict(self.document, generation=2, routes=[dict(self.document['routes'][0], socket_path='relative.sock')]),
        ):
            with self.subTest(document=document):
                self.write(document)
                self.assert_error(self.get('context'), 503, 'transport_unavailable')
        self.write(self.document)
        self.assert_error(self.get('context'), 503, 'transport_unavailable')

    def test_reads_members_chronology_and_acl_for_both_bindings_and_viewer(self):
        self.assert_error(self.get('context'), 503, 'transport_unavailable')
        with self.listener() as server:
            context = self.get('context')
            self.assertEqual(context.status_code, 200, context.text)
            self.assertNotIn('reservado', context.text)
            self.assertNotIn('direta', context.text)
            self.assertEqual(context.json()['role'], 'viewer')
            self.assert_error(self.get('context', org=OTHER), 404, 'not_found')
            self.assert_error(self.get('conversations/privado/messages', headers={
                **HEADERS, 'Authorization': 'Bearer synthetic-owner'}), 404, 'not_found')
            self.assert_error(self.get('conversations/direta/members', headers={
                **HEADERS, 'Authorization': 'Bearer synthetic-owner'}), 404, 'not_found')
            self.assertEqual(self.http.post('/api/communication/commands/message.post', headers=HEADERS).status_code, 405)
            page = self.get('conversations/geral/messages', limit=1).json()
            self.assertEqual([msg['id'] for msg in page['items']], ['primeira'])
            next_page = self.get('conversations/geral/messages', limit=1, cursor=page['cursor']).json()
            self.assertEqual([msg['id'] for msg in next_page['items']], ['segunda'])
            for agent in (ARI, OTHER_ARI):
                roster = self.client.request(ORG, agent, 'chat_list_members', target={'conversation_id': 'direta'}, limit=1)
                self.assertEqual(roster['items'][0]['name'], 'Ari')
                page_two = self.client.request(ORG, agent, 'chat_list_members', target={'conversation_id': 'direta'},
                                               limit=1, cursor=roster['cursor'])
                self.assertEqual({roster['items'][0]['binding_id'], page_two['items'][0]['binding_id']}, {BINDING, SECOND})
                self.assertNotIn('messages', context.json()['conversations'][0])
                with self.assertRaises(HTTPException) as rejected:
                    self.client.request(ORG, dict(agent, profile_id='default'), 'chat_context')
                self.assertEqual(rejected.exception.detail['code'], 'not_found')
            for target, actor in (('privado', ARI), ('geral', ARI), ('direta', ARI)):
                with self.assertRaises(HTTPException):
                    self.client.request(ORG, actor, 'chat_list_members', target={'conversation_id': target},
                                        cursor=roster['cursor'], limit=1)
            with self.assertRaises(HTTPException) as partition:
                self.client._rpc(self.route, 'chat_service_info', organization_id=OTHER)
            self.assertEqual(partition.exception.detail['code'], 'not_found')
            self.assertEqual(server.store.service_info()['partition_id'], 'studio')

    def test_broker_tools_resolve_exact_profiles_through_socket_and_keep_read_revisions(self):
        entries = []
        for agent in (ARI, OTHER_ARI):
            binding = agent['binding_id']
            home = self.root / binding
            profile = agent['profile_id']
            (home / 'profiles' / profile).mkdir(parents=True)
            entries.append({'organization_id': ORG, 'agent_id': binding, 'hermes_home': str(home),
                            'office_profiles': [{'id': profile, 'name': 'Ari', 'role': 'Editor', 'department': 'Produto'}]})
        broker = ControlBroker(entries, ':memory:')
        self.addCleanup(broker.audit.close)
        sessions = {object(): ProviderContext(ORG, agent['binding_id'], 'operator', agent['binding_id'], agent['profile_id'])
                    for agent in (ARI, OTHER_ARI)}
        first, second = sessions
        selected = 'doers'

        def invoke(session, name, arguments):
            return broker.invoke_chat_tool(session, name, arguments, authenticate=sessions.get,
                                           resolve_provider=lambda _ctx: selected, client=self.client)

        listing = 'doers_chat_list_channels'
        query = 'doers_chat_query'
        target = {'conversation_id': 'direta'}
        with self.listener() as server:
            page_a = invoke(first, listing, {'limit': 1})
            page_b = invoke(first, listing, {'limit': 1, 'cursor': page_a['data']['next_cursor']})
            self.assertNotEqual(page_a['data']['items'][0]['id'], page_b['data']['items'][0]['id'])
            self.assertNotIn('reservado', str(page_a) + str(page_b))
            for page in (page_a, page_b):
                item = page['data']['items'][0]
                self.assertEqual(page['write_preconditions']['collection'], {'id': ORG, 'revision': 7})
                self.assertEqual(page['write_preconditions']['destinations'][item['id']], {
                    'conversation': {'id': item['id'], 'revision': item['revision']},
                    'roster': {'id': item['id'], 'revision': item['roster_revision']},
                })
            readonly = invoke(first, 'doers_chat_read_messages', {'channel_id': 'geral'})
            self.assertEqual(readonly['write_preconditions']['conversation'], {'id': 'geral', 'revision': 7})
            roster = invoke(second, query, {'operation': 'members.list', 'target': target, 'params': {'limit': 1}})
            self.assertGreater(roster['write_preconditions']['roster']['revision'], 0)
            cursor = roster['data']['next_cursor']
            next_page = invoke(second, query, {'operation': 'members.list', 'target': target,
                                               'params': {'limit': 1, 'cursor': cursor}})
            self.assertEqual({roster['data']['items'][0]['binding_id'], next_page['data']['items'][0]['binding_id']},
                             {BINDING, SECOND})
            with self.assertRaises(ProviderUnavailable) as crossed:
                invoke(first, query, {'operation': 'members.list', 'target': target, 'params': {'cursor': cursor}})
            self.assertEqual(crossed.exception.code, 'resync_required')
            with self.assertRaises(ProviderPermissionDenied):
                invoke(first, query, {'operation': 'members.list', 'target': {'conversation_id': 'privado'}})
            with self.assertRaises(ProviderUnavailable) as forged:
                invoke(first, listing, {'profile_id': 'editorial'})
            self.assertEqual(forged.exception.code, 'invalid_request')
            bad = object()
            sessions[bad] = ProviderContext(ORG, BINDING, 'operator', BINDING, 'inexistente')
            with self.assertRaises(ProviderPermissionDenied):
                invoke(bad, listing, {})
            selected = 'slack'
            with self.assertRaises(ProviderNotConnected):
                invoke(first, listing, {})
            selected = 'doers'
            cursor = invoke(second, query, {'operation': 'context.get'})['data']['event_cursor']
            with ThreadPoolExecutor(max_workers=1) as waiting:
                result = waiting.submit(invoke, second, query, {'operation': 'events.list', 'params': {'cursor': cursor}})
                self.assertTrue(server.store.wait_for_poll())
                self.set_gate(2, False)
                with self.assertRaises(ProviderUnavailable) as revoked:
                    result.result(timeout=3)
                self.assertEqual(revoked.exception.code, 'module_disabled')
            with self.assertRaises(ProviderUnavailable) as disabled:
                invoke(first, listing, {})
            self.assertEqual(disabled.exception.code, 'module_disabled')
        self.set_gate(3, True)
        with self.assertRaises(ProviderUnavailable) as missing:
            invoke(first, listing, {})
        self.assertEqual(missing.exception.code, 'transport_unavailable')

    def test_poll_discards_ineligible_event_and_advances_opaque_cursor_at_eight_seconds(self):
        with self.listener() as server:
            cursor = self.get('context').json()['event_cursor']
            first = time.monotonic()
            with ThreadPoolExecutor(max_workers=1) as waiting:
                result = waiting.submit(self.get, 'events', cursor=cursor)
                self.assertTrue(server.store.wait_for_poll())
                hidden = server.store.record_test_event(kind='message.update', entity_id='privada',
                                                        conversation_id='privado', payload={'secret': 'trecho'})
                response = result.result(timeout=12)
            self.assertEqual(response.status_code, 200, response.text)
            self.assertGreaterEqual(time.monotonic() - first, 7.8)
            self.assertEqual(response.json()['events'], [])
            updated = response.json()['cursor']
            self.assertNotEqual(updated, cursor)
            with sqlite3.connect(self.database) as db:
                position = db.execute('SELECT position FROM chat_cursors WHERE token=?', (updated,)).fetchone()
            self.assertEqual(position, (hidden,))

    def test_large_channel_and_thread_read_without_inflating_context(self):
        with self.listener() as server:
            for index in range(520):
                for prefix, thread_id in (('root', None), ('reply', 'primeira')):
                    server.store.seed_message({'id': f'{prefix}-{index}', 'text': '🙂' * 4000},
                        conversation_id='geral', author_principal_id='ari-a', thread_root_id=thread_id)
            context = self.get('context')
            self.assertEqual(context.status_code, 200, context.text[:400])
            self.assertLess(len(context.content), 20_000)
            self.assertNotIn('messages', context.json()['conversations'][0])
            path = 'conversations/geral/messages'
            recent = self.get(path, order='latest', limit=2).json()
            older = self.get(path, order='latest', limit=2, cursor=recent['cursor']).json()
            self.assertEqual([row['id'] for row in recent['items']], ['root-518', 'root-519'])
            self.assertEqual([row['id'] for row in older['items']], ['root-516', 'root-517'])
            anchored = self.get(path, order='latest', anchor_id='primeira').json()
            self.assertEqual(anchored['items'][0]['reply_count'], 520)
            self.assertEqual(anchored['items'][0]['replies'], [])
            all_replies = []
            cursor = None
            while True:
                args = {'cursor': cursor} if cursor else {}
                response = self.get(path, order='latest', limit=100, thread_id='primeira', **args)
                self.assertEqual(response.status_code, 200, response.text[:400])
                page = response.json()
                self.assertEqual(page['root']['id'], 'primeira')
                all_replies[:0] = [row['id'] for row in page['items']]
                cursor = page['cursor']
                if cursor is None:
                    break
            self.assertEqual(all_replies, [f'reply-{index}' for index in range(520)])

    def test_private_acl_changes_invalidate_an_admitted_poll_without_an_event(self):
        with self.listener() as server, ThreadPoolExecutor(max_workers=1) as workers:
            server.store.seed_conversation({'id': 'privado', 'kind': 'private_channel', 'name': 'reservado'},
                                           members=['lia'])
            before = self.get('context').json()
            self.assertIn('reservado', str(before))
            pending = workers.submit(self.get, 'events', cursor=before['event_cursor'])
            self.assertTrue(server.store.wait_for_poll())
            with sqlite3.connect(self.database) as db:
                db.execute("UPDATE chat_conversation_members SET active=0 WHERE conversation_id='privado' AND principal_id='lia'")
            self.assert_error(pending.result(timeout=3), 409, 'resync_required')
            after = self.get('context').json()
            self.assertEqual([row['id'] for row in after['conversations']], ['geral'])
            self.assert_error(self.get('conversations/privado/messages'), 404, 'not_found')
            self.assert_error(self.get('conversations/privado/members'), 404, 'not_found')

    def test_roster_revision_is_monotonic_and_cursor_rejects_the_previous_roster(self):
        with self.listener():
            path = 'conversations/geral/members'
            before = self.get(path, limit=1).json()
            for active in (0, 1, 0):
                with sqlite3.connect(self.database) as db:
                    db.execute("""UPDATE chat_conversation_members SET active=?,revision=revision+1
                        WHERE conversation_id='geral' AND principal_id='caio'""", (active,))
                self.assert_error(self.get(path, limit=1, cursor=before['cursor']), 409, 'resync_required')
                after = self.get(path, limit=1).json()
                context = self.get('context').json()['conversations'][0]
                channel = self.get('channels').json()['items'][0]
                self.assertGreater(after['revision']['roster'], before['revision']['roster'])
                self.assertEqual(after['revision']['roster'], context['roster_revision'])
                self.assertEqual(after['revision']['roster'], channel['roster_revision'])
                before = after

    def test_revocation_wakes_poll_blocks_leased_worker_and_reopens_same_database(self):
        with self.listener() as server, ThreadPoolExecutor(max_workers=2) as workers:
            context = self.get('context').json()
            gate = context['gate_generation']
            lease = server.store.acquire_delivery_lease(ARI, gate, source_id='primeira', target_id='geral')
            result = workers.submit(self.get, 'events', cursor=context['event_cursor'])
            self.assertTrue(server.store.wait_for_poll())
            self.set_gate(2, False)
            self.assert_error(result.result(timeout=3), 404, 'module_disabled')
            self.assert_error(self.get('context'), 404, 'module_disabled')
            self.assertFalse(server.store.commit_delivery_lease(lease['token'], event={'text': 'Resultado atrasado'}))
            self.assertEqual(server.store.delivery_commit_count(), 0)
            with self.assertRaises(HTTPException) as rejected:
                self.client.request(ORG, ARI, 'chat_context')
            self.assertEqual(rejected.exception.detail['code'], 'module_disabled')
        self.set_gate(3, True)
        self.assert_error(self.get('context'), 503, 'transport_unavailable')
        with self.listener(seed=False):
            self.assert_error(self.get('events', cursor=context['event_cursor']), 409, 'resync_required')
            fresh = self.get('context').json()
            self.assertGreater(fresh['gate_generation'], gate)
            self.assertEqual(fresh['conversations'], context['conversations'])

    def test_membership_is_checked_again_before_response_body(self):
        with self.listener() as server, ThreadPoolExecutor(max_workers=1) as waiting:
            cursor = self.get('context').json()['event_cursor']
            result = waiting.submit(self.get, 'events', cursor=cursor)
            self.assertTrue(server.store.wait_for_poll())
            self.gateway.active = False
            server.store.record_test_event(kind='message.update', entity_id='primeira', conversation_id='geral')
            self.assert_error(result.result(timeout=3), 404, 'not_found')
