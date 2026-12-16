import multiprocessing
import tempfile
import time
import unittest
from pathlib import Path

from fastapi import HTTPException

from backend.office_chat import OfficeChat


ORG = '10000000-0000-4000-8000-000000000001'
OTHER_ORG = '10000000-0000-4000-8000-000000000002'
HUMAN_ID = '20000000-0000-4000-8000-000000000001'
OTHER_HUMAN_ID = '20000000-0000-4000-8000-000000000002'
BINDING_ID = '30000000-0000-4000-8000-000000000001'
OTHER_BINDING_ID = '30000000-0000-4000-8000-000000000002'

HUMAN = {'kind': 'human', 'id': HUMAN_ID, 'role': 'owner'}
OTHER_HUMAN = {'kind': 'human', 'id': OTHER_HUMAN_ID, 'role': 'viewer'}
HERMES_OPERATIONS = {'kind': 'hermes', 'binding_id': BINDING_ID, 'profile_id': 'operacoes', 'role': 'operator'}
HERMES_EDITORIAL = {'kind': 'hermes', 'binding_id': BINDING_ID, 'profile_id': 'editorial', 'role': 'operator'}


def _poll_in_process(database_path, cursor, result):
    chat = OfficeChat(database_path, ORG, 'partition-a', poll_wait=3)
    try:
        value = chat.request('chat_events', HUMAN, 1, cursor=cursor)
        result.put(('ok', value))
    except HTTPException as exc:
        result.put(('error', exc.status_code, exc.detail['code']))


class OfficeChatTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.database = str(Path(self.temporary.name) / 'chat.sqlite3')
        self.chat = OfficeChat(self.database, ORG, 'partition-a', poll_wait=0.06)
        self.addCleanup(self.chat.close)
        self.assertEqual(self.chat.configure(1, True), {
            'protocol': 1, 'organization_id': ORG, 'partition_id': 'partition-a',
            'gate_generation': 1, 'config_generation': 1, 'enabled': True,
        })
        self.chat.seed_organization(name='Doers Studio', slug='doers-studio')
        self.chat.seed_principal(HUMAN, principal_id='lia', name='Lia')
        self.chat.seed_principal(OTHER_HUMAN, principal_id='caio', name='Caio')
        self.chat.seed_principal(HERMES_OPERATIONS, principal_id='ari-operacoes', name='Ari')
        self.chat.seed_principal(HERMES_EDITORIAL, principal_id='ari-editorial', name='Ari')
        self.chat.seed_conversation({
            'id': 'geral', 'kind': 'channel', 'name': 'geral', 'topic': 'Combinados',
            'unread_from': 'boas-vindas', 'mention_count': 1,
        }, members=['lia', 'caio', 'ari-operacoes', 'ari-editorial'])
        self.chat.seed_conversation({
            'id': 'privado', 'kind': 'private_channel', 'name': 'planejamento', 'archived': False,
        }, members=['lia', 'ari-operacoes'])
        self.chat.seed_message({
            'id': 'boas-vindas', 'text': 'Bom dia.', 'time': '08:40', 'day': 'Hoje',
            'reactions': [{'emoji': '👍', 'count': 1, 'active': False}],
        }, conversation_id='geral', author_principal_id='caio')
        self.chat.seed_message({
            'id': 'resposta', 'text': 'Tudo certo.', 'time': '08:42', 'day': 'Hoje',
        }, conversation_id='geral', author_principal_id='lia', thread_root_id='boas-vindas')
        self.chat.seed_message({
            'id': 'plano', 'text': 'Plano privado.', 'time': '09:00', 'day': 'Hoje',
        }, conversation_id='privado', author_principal_id='ari-operacoes')

    def assert_failure(self, code, call, status=None):
        with self.assertRaises(HTTPException) as raised:
            call()
        self.assertEqual(raised.exception.detail['code'], code)
        if status is not None:
            self.assertEqual(raised.exception.status_code, status)

    def test_service_info_persists_and_partition_identity_is_fixed(self):
        reopened = OfficeChat(self.database, ORG, 'partition-a')
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.poll_wait, 8)
        self.assertEqual(reopened.service_info(), self.chat.service_info())
        self.assert_failure('partition_mismatch',
                            lambda: OfficeChat(self.database, OTHER_ORG, 'partition-a'), 503)
        self.assert_failure('partition_mismatch',
                            lambda: OfficeChat(self.database, ORG, 'partition-b'), 503)
        self.assert_failure('invalid_request', lambda: self.chat.configure(0, False), 422)
        self.chat.configure(2, True)
        self.assert_failure('resync_required', lambda: self.chat.configure(1, True), 409)
        self.assertEqual(self.chat.configure(2, True), self.chat.service_info())

    def test_context_matches_ui_projection_and_role_is_not_identity(self):
        context = self.chat.request('chat_context', dict(HUMAN, role='viewer'), 1)
        self.assertEqual(context['organization'], {
            'id': ORG, 'name': 'Doers Studio', 'slug': 'doers-studio', 'role': 'viewer',
        })
        self.assertEqual((context['role'], context['capabilities']),
                         ('viewer', {'post': False, 'reply': False, 'react': False}))
        self.assertEqual(context['actor']['id'], 'lia')
        self.assertEqual(context['gate_generation'], 1)
        self.assertNotIn('lia', {recipient['id'] for recipient in context['recipients']})
        general = next(item for item in context['conversations'] if item['id'] == 'geral')
        private = next(item for item in context['conversations'] if item['id'] == 'privado')
        self.assertEqual((general['kind'], general['visibility'], general['archived']), ('channel', 'public', False))
        self.assertEqual((private['kind'], private['visibility']), ('channel', 'private'))
        self.assertEqual({member['id'] for member in general['members']},
                         {'lia', 'caio', 'ari-operacoes', 'ari-editorial'})
        self.assertNotIn('messages', general)
        self.assertEqual(context['feed']['threads'][0]['message_id'], 'boas-vindas')
        page = self.chat.request('chat_read_messages', HUMAN, 1, target={'conversation_id': 'geral'})
        root = page['items'][0]
        self.assertEqual((root['time'], root['day'], root['reply_count']), ('08:40', 'Hoje', 1))
        self.assertEqual(root['replies'], [])
        self.assertEqual(root['reactions'], [{'emoji': '👍', 'count': 1, 'active': False}])
        self.assertIsInstance(context['event_cursor'], str)
        self.assertNotIn(HUMAN_ID, context['event_cursor'])

    def test_exact_principal_tuple_has_no_profile_or_binding_fallback(self):
        self.assertEqual(self.chat.request('chat_context', HERMES_OPERATIONS, 1)['actor']['id'], 'ari-operacoes')
        self.assertEqual(self.chat.request('chat_context', HERMES_EDITORIAL, 1)['actor']['id'], 'ari-editorial')
        invalid = dict(HERMES_OPERATIONS, profile_id='default')
        self.assert_failure('not_found', lambda: self.chat.request('chat_context', invalid, 1), 404)
        invalid = dict(HERMES_OPERATIONS, binding_id=OTHER_BINDING_ID)
        self.assert_failure('not_found', lambda: self.chat.request('chat_context', invalid, 1), 404)
        self.assert_failure('invalid_request',
                            lambda: self.chat.request('chat_context', dict(HUMAN, organization_id=ORG), 1), 422)

    def test_authorized_read_pages_scope_cursor_to_actor_operation_and_target(self):
        channels = self.chat.request('chat_list_channels', HUMAN, 1, limit=1)
        self.assertEqual(len(channels['items']), 1)
        self.assertIsNotNone(channels['cursor'])
        second = self.chat.request('chat_list_channels', HUMAN, 1, limit=1, cursor=channels['cursor'])
        self.assertEqual(len(second['items']), 1)
        self.assertNotEqual(channels['items'][0]['id'], second['items'][0]['id'])
        self.assert_failure('resync_required', lambda: self.chat.request(
            'chat_list_channels', HERMES_OPERATIONS, 1, limit=1, cursor=channels['cursor']), 409)
        self.assert_failure('resync_required', lambda: self.chat.request(
            'chat_list_channels', HUMAN, 1, limit=2, cursor=channels['cursor']), 409)

        messages = self.chat.request('chat_read_messages', HUMAN, 1, limit=1,
                                     target={'conversation_id': 'geral', 'thread_id': 'boas-vindas'})
        self.assertEqual((messages['items'][0]['id'], messages['revision']),
                         ('boas-vindas', {'conversation': 1, 'root': 1}))
        self.assertIsNotNone(messages['cursor'])
        reply = self.chat.request('chat_read_messages', HUMAN, 1, limit=1, cursor=messages['cursor'],
                                  target={'conversation_id': 'geral', 'thread_id': 'boas-vindas'})
        self.assertEqual(reply['items'][0]['id'], 'resposta')
        self.assert_failure('resync_required', lambda: self.chat.request(
            'chat_read_messages', HUMAN, 1, limit=1, cursor=messages['cursor'],
            target={'conversation_id': 'privado'}), 409)

        roster = self.chat.request('chat_list_members', HERMES_EDITORIAL, 1, limit=10,
                                   target={'conversation_id': 'geral'})
        self.assertEqual(len(roster['items']), 4)
        self.assertEqual(roster['revision'], {'conversation': 1, 'roster': 4})
        self.assert_failure('not_found', lambda: self.chat.request(
            'chat_list_members', HERMES_EDITORIAL, 1, target={'conversation_id': 'privado'}), 404)

    def test_event_cursor_advances_over_invisible_high_water(self):
        context = self.chat.request('chat_context', HUMAN, 1)
        self.chat.record_test_event(kind='message.changed', entity_id='foreign', visible_to='caio')
        empty = self.chat.request('chat_events', HUMAN, 1, cursor=context['event_cursor'])
        self.assertEqual(empty['events'], [])
        self.assertNotEqual(empty['cursor'], context['event_cursor'])
        self.chat.record_test_event(kind='message.changed', entity_id='boas-vindas', conversation_id='geral',
                                    visible_to='lia', payload={'conversation_id': 'geral'})
        delivered = self.chat.request('chat_events', HUMAN, 1, cursor=empty['cursor'])
        self.assertEqual([(event['kind'], event['entity_id']) for event in delivered['events']],
                         [('message.changed', 'boas-vindas')])
        self.assertEqual(delivered['gate_generation'], 1)

    def test_gate_revocation_wakes_real_other_process_and_invalidates_lease(self):
        context = self.chat.request('chat_context', HUMAN, 1)
        lease = self.chat.acquire_delivery_lease(HUMAN, 1, source_id='boas-vindas', target_id='geral')
        process_context = multiprocessing.get_context('spawn')
        result = process_context.Queue()
        process = process_context.Process(target=_poll_in_process,
                                          args=(self.database, context['event_cursor'], result))
        process.start()
        self.addCleanup(lambda: process.is_alive() and process.terminate())
        self.assertIsNotNone(self.chat.wait_for_poll(timeout=2))
        disabled = self.chat.configure(2, False)
        self.assertEqual((disabled['gate_generation'], disabled['enabled']), (2, False))
        self.assertEqual(result.get(timeout=2), ('error', 404, 'module_disabled'))
        process.join(timeout=2)
        self.assertFalse(process.is_alive())
        self.assertFalse(self.chat.commit_delivery_lease(lease['token'], event={'text': 'late'}))
        self.assertEqual(self.chat.delivery_commit_count(), 0)
        self.assert_failure('module_disabled', lambda: self.chat.request('chat_context', HUMAN, 2), 404)

        enabled = self.chat.configure(3, True)
        self.assertEqual((enabled['gate_generation'], enabled['enabled']), (3, True))
        fresh = self.chat.request('chat_context', HUMAN, 3)
        self.assertEqual({item['id'] for item in fresh['conversations']}, {'geral', 'privado'})
        self.assert_failure('resync_required', lambda: self.chat.request(
            'chat_events', HUMAN, 3, cursor=context['event_cursor']), 409)

    def test_delivery_commit_revalidates_and_persists_when_generation_is_current(self):
        lease = self.chat.acquire_delivery_lease(HERMES_OPERATIONS, 1, source_id='boas-vindas', target_id='geral')
        self.assertTrue(self.chat.commit_delivery_lease(lease['token'], event={'entity_id': 'reply'}))
        self.assertEqual(self.chat.delivery_commit_count(), 1)
        self.assertFalse(self.chat.commit_delivery_lease(lease['token'], event={'entity_id': 'duplicate'}))
        reopened = OfficeChat(self.database, ORG, 'partition-a', poll_wait=0)
        self.addCleanup(reopened.close)
        self.assertEqual(reopened.delivery_commit_count(), 1)

    def test_request_surface_remains_read_only_and_schema_is_closed(self):
        self.assert_failure('invalid_request', lambda: self.chat.request('message.post', HUMAN, 1), 422)
        self.assert_failure('invalid_request',
                            lambda: self.chat.request('chat_context', HUMAN, 1, target={}), 422)
        self.assert_failure('invalid_request', lambda: self.chat.request(
            'chat_read_messages', HUMAN, 1, target={'conversation_id': 'geral'}, limit=0), 422)


if __name__ == '__main__':
    unittest.main()
