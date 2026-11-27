"""Real-run review threads: explicit membership, provenance and durable decisions."""
import time
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.operations import BrokerError
from backend import test_office_work_deliveries as fixtures
from backend import test_office_actions as api_fixtures
from backend.test_platform import ORG_A, ORG_B, AGENT_A, AGENT_B, USER_A, USER_B


class OfficeReviewTests(unittest.TestCase):
    tearDown = fixtures.WorkDeliveryTests.tearDown
    request = fixtures.WorkDeliveryTests.request
    create = fixtures.WorkDeliveryTests.create
    execute = fixtures.WorkDeliveryTests.execute
    item = fixtures.WorkDeliveryTests.item
    restart = fixtures.WorkDeliveryTests.restart
    delivered = fixtures.WorkDeliveryTests.delivered
    assert_error = fixtures.WorkDeliveryTests.assert_error

    def setUp(self):
        fixtures.WorkDeliveryTests.setUp(self)
        self.config['bindings'][0]['shared_channels'] = ['marketing']
        self.office.shared_channels[(ORG_A, AGENT_A)] = frozenset(('marketing',))

    def call(self, operation, actor=USER_A, **kwargs):
        return self.office.request(operation, ORG_A, AGENT_A, actor_id=actor, **kwargs)

    def submit(self, task, **changes):
        run = self.office.db.execute('SELECT * FROM office_runs ORDER BY created DESC LIMIT 1').fetchone()
        body = {'task_id': task['id'], 'conversation_id': run['conversation'], 'run_id': run['id'],
                'reviewer_id': USER_B, 'idempotency_key': str(uuid4())} | changes
        return body, self.call('office_review_create', body=body, reviewer_ids=[USER_B])['review']

    def next_run(self, review, output='Versão corrigida e conferível.'):
        source = dict(self.office.db.execute('SELECT * FROM office_runs WHERE id=?',
                                             (review['versions'][-1]['source_run_id'],)).fetchone())
        source.update(id=str(uuid4()), native_run=None, input='Ajustar peça', output=output,
                      status='completed', approval=None, created=time.time(), updated=time.time(),
                      round=str(uuid4()), error=None, attempts=1, native_generation=None)
        self.office.db.execute('INSERT INTO office_runs (' + ','.join(source) + ') VALUES(' +
                               ','.join('?' for _ in source) + ')', tuple(source.values()))
        return source

    def test_real_run_becomes_isolated_shared_thread_linked_to_task(self):
        task = self.delivered()
        body, submitted = self.submit(task)
        self.assertEqual(submitted['task']['id'], task['id'])
        self.assertEqual(submitted['status'], 'pending')
        self.assertEqual(submitted['revision'], 1)
        self.assertEqual(submitted['submitter']['actor_id'], USER_A)
        self.assertEqual(submitted['submitter']['profile_id'], 'product-engineer')
        self.assertEqual(submitted['reviewer_id'], USER_B)
        self.assertEqual(submitted['latest_version']['text'], task['outcome'])
        self.assertEqual(submitted['latest_version']['version'], 1)
        self.assertEqual(len(submitted['latest_version']['attachments']), 1)
        self.assertTrue(submitted['source_thread']['accessible'])
        self.assertEqual(submitted['source_thread']['id'], body['conversation_id'])

        reviewer = self.call('office_review_get', actor=USER_B, review_id=submitted['id'])['review']
        self.assertFalse(reviewer['source_thread']['accessible'])
        self.assertIsNone(reviewer['source_thread']['id'])
        self.assertNotIn('source_run_id', reviewer['latest_version'])
        self.assertTrue(reviewer['capabilities']['approve'])
        self.assertFalse(reviewer['capabilities']['submit_revision'])

        stranger = str(uuid4())
        self.assert_error('not_found', self.call, 'office_review_get', actor=stranger, review_id=submitted['id'])
        self.assert_error('not_found', self.office.request, 'office_review_get', ORG_B, AGENT_B,
                          actor_id=USER_B, review_id=submitted['id'])

        attachment = submitted['latest_version']['attachments'][0]
        downloaded = self.call('office_review_attachment_download', actor=USER_B,
                               review_id=submitted['id'], attachment_id=attachment['id'])
        self.assertTrue(downloaded['data_base64'])
        self.assert_error('not_found', self.call, 'office_review_attachment_download', actor=stranger,
                          review_id=submitted['id'], attachment_id=attachment['id'])

    def test_only_designated_reviewer_decides_and_submitter_revises_same_origin(self):
        task = self.delivered()
        _body, submitted = self.submit(task)
        decision = {'decision': 'request_changes', 'feedback': 'Ajuste a conclusão.',
                    'expected_revision': 1, 'idempotency_key': str(uuid4())}
        self.assert_error('review_reviewer_required', self.call, 'office_review_decide',
                          review_id=submitted['id'], body=decision)
        changed = self.call('office_review_decide', actor=USER_B,
                            review_id=submitted['id'], body=decision)['review']
        self.assertEqual(changed['status'], 'changes_requested')
        self.assertEqual(changed['events'][-1]['actor_id'], USER_B)
        self.assertEqual(changed['events'][-1]['feedback'], 'Ajuste a conclusão.')
        submitter_view = self.call('office_review_get', review_id=submitted['id'])['review']
        self.assertTrue(submitter_view['capabilities']['submit_revision'])
        self.assertEqual(self.call('office_reviews_list', queue='attention')['reviews'][0]['id'], submitted['id'])
        self.assert_error('review_submitter_required', self.call, 'office_review_revision', actor=USER_B,
                          review_id=submitted['id'], body={'run_id': str(uuid4()), 'expected_revision': 2,
                                                          'idempotency_key': str(uuid4())})

        run = self.next_run(submitter_view)
        revision_body = {'run_id': run['id'], 'expected_revision': 2,
                         'idempotency_key': str(uuid4())}
        revised = self.call('office_review_revision', review_id=submitted['id'],
                            body=revision_body)['review']
        self.assertEqual(revised['status'], 'pending')
        self.assertEqual(revised['revision'], 3)
        self.assertEqual([version['version'] for version in revised['versions']], [2, 1])
        self.assertEqual(revised['latest_version']['text'], 'Versão corrigida e conferível.')
        self.assertEqual(self.call('office_review_revision', review_id=submitted['id'],
                                   body=revision_body)['review'], revised)

        approval = {'decision': 'approve', 'expected_revision': 3,
                    'idempotency_key': str(uuid4())}
        approved = self.call('office_review_decide', actor=USER_B,
                             review_id=submitted['id'], body=approval)['review']
        self.assertEqual(approved['status'], 'approved')
        self.assertEqual(approved['capabilities'], {'submit_revision': False, 'approve': False,
                                                    'request_changes': False, 'pin': True})
        self.assertEqual(self.call('office_review_decide', actor=USER_B,
                                   review_id=submitted['id'], body=approval)['review'], approved)
        audit = self.office.db.execute("SELECT actor,action FROM office_work_audit WHERE entity_id=? AND kind='review' ORDER BY created,id",
                                       (task['id'],)).fetchall()
        self.assertEqual([tuple(row) for row in audit], [(USER_A, 'submit'), (USER_B, 'request_changes'),
                                                        (USER_A, 'submit_revision'), (USER_B, 'approve')])
        # Reopen the persisted store and inspect the same decision from both participants.
        self.restart()
        for actor in (USER_A, USER_B):
            reopened = self.call('office_review_get', actor=actor, review_id=submitted['id'])['review']
            self.assertEqual(reopened['status'], 'approved')
            self.assertEqual([v['version'] for v in reopened['versions']], [2, 1])
            self.assertEqual(reopened['submitter']['profile_id'], 'product-engineer')
            self.assertEqual(reopened['reviewer_id'], USER_B)
            self.assertEqual(reopened['events'][-1]['actor_id'], USER_B)
        self.assert_error('not_found', self.call, 'office_review_get', actor=str(uuid4()), review_id=submitted['id'])

    def test_idempotency_state_conflicts_listing_and_actor_local_pin(self):
        task = self.delivered()
        body, submitted = self.submit(task)
        self.assertEqual([(row['actor'], row['action']) for row in self.office.db.execute(
            "SELECT actor,action FROM office_work_audit WHERE entity_id=? AND kind='review'", (task['id'],))],
            [(USER_A, 'submit')])
        self.restart()
        before = self.office.db.total_changes
        replay = self.call('office_review_create', body=body, reviewer_ids=[])['review']
        self.assertEqual(replay, submitted)
        self.assertEqual(self.office.db.total_changes, before)
        self.assert_error('idempotency_conflict', self.call, 'office_review_create',
                          body=body | {'reviewer_id': str(uuid4())}, reviewer_ids=[])
        self.assert_error('review_state_conflict', self.call, 'office_review_revision',
                          review_id=submitted['id'], body={'run_id': body['run_id'], 'expected_revision': 1,
                                                          'idempotency_key': str(uuid4())})
        self.assertEqual(self.call('office_reviews_list', actor=USER_B, queue='attention')['reviews'][0]['id'], submitted['id'])
        self.assertEqual(self.call('office_reviews_list', queue='submitted')['reviews'][0]['id'], submitted['id'])
        self.assertEqual(self.call('office_reviews_list', actor=str(uuid4()), queue='all')['reviews'], [])

        pin = {'pinned': True, 'idempotency_key': str(uuid4())}
        pinned = self.call('office_review_pin', actor=USER_B, review_id=submitted['id'], body=pin)['review']
        self.assertTrue(pinned['pinned'])
        self.assertFalse(self.call('office_review_get', review_id=submitted['id'])['review']['pinned'])
        self.assertEqual(self.call('office_review_pin', actor=USER_B, review_id=submitted['id'], body=pin)['review'], pinned)

    def test_rejects_fabricated_incomplete_foreign_and_wrong_profile_sources(self):
        task = self.delivered()
        run = self.office.db.execute('SELECT * FROM office_runs').fetchone()
        base = {'task_id': task['id'], 'conversation_id': run['conversation'], 'run_id': run['id'],
                'reviewer_id': USER_B, 'idempotency_key': str(uuid4())}
        self.office.db.execute("UPDATE office_runs SET status='running' WHERE id=?", (run['id'],))
        self.assert_error('not_found', self.call, 'office_review_create', body=base, reviewer_ids=[USER_B])
        self.office.db.execute("UPDATE office_runs SET status='completed' WHERE id=?", (run['id'],))
        self.assert_error('review_reviewer_unavailable', self.call, 'office_review_create',
                          body=base | {'idempotency_key': str(uuid4())}, reviewer_ids=[])
        self.assert_error('not_found', self.call, 'office_review_create',
                          body=base | {'conversation_id': str(uuid4()), 'idempotency_key': str(uuid4())},
                          reviewer_ids=[USER_B])

    def test_marketing_channel_has_real_general_messages_and_restricted_review_replies(self):
        task = self.delivered()
        _body, review = self.submit(task)
        general_body = {'text': 'Pauta geral do marketing.', 'parent_id': None,
                        'idempotency_key': str(uuid4())}
        general = self.call('office_channel_message_create', channel='marketing',
                            body=general_body)['message']
        self.assertIsNone(general['review_id'])
        event = next(message for message in review['messages'] if message['kind'] == 'review_event')
        self.assertEqual(review['thread_id'], event['id'])
        reply_body = {'text': 'Vou conferir esta versão.', 'parent_id': review['thread_id'],
                      'idempotency_key': str(uuid4())}
        reply = self.call('office_channel_message_create', actor=USER_B, channel='marketing',
                          body=reply_body)['message']
        self.assertEqual(reply['review_id'], review['id'])

        submitter_messages = self.call('office_channel_messages_list', channel='marketing')['messages']
        reviewer_messages = self.call('office_channel_messages_list', actor=USER_B, channel='marketing')['messages']
        stranger = str(uuid4())
        public_messages = self.call('office_channel_messages_list', actor=stranger, channel='marketing')['messages']
        self.assertEqual({message['id'] for message in submitter_messages},
                         {general['id'], event['id'], reply['id']})
        self.assertEqual({message['id'] for message in reviewer_messages},
                         {general['id'], event['id'], reply['id']})
        self.assertEqual([message['id'] for message in public_messages], [general['id']])
        self.assert_error('not_found', self.call, 'office_channel_message_create', actor=stranger,
                          channel='marketing', body=reply_body | {'idempotency_key': str(uuid4())})
        self.assertEqual(self.call('office_channel_message_create', channel='marketing',
                                   body=general_body)['message'], general)

        self.office.shared_channels[(ORG_A, AGENT_A)] = frozenset()
        self.assertEqual(self.call('office_channels_list')['channels'], [])
        self.assert_error('not_found', self.call, 'office_reviews_list')


class OfficeReviewApiTests(unittest.TestCase):
    headers = api_fixtures.OfficeActionApiTests.headers
    upstream = api_fixtures.OfficeActionApiTests.upstream
    tearDown = api_fixtures.OfficeActionApiTests.tearDown

    def setUp(self):
        api_fixtures.OfficeActionApiTests.setUp(self)
        outer = self
        class Bridge:
            def request(self, *args, **kwargs):
                outer.action_calls.append((args, kwargs))
                if args[0] == 'office_channels_list':
                    return {'channels': [{'id': 'marketing', 'name': '#marketing',
                                          'capabilities': {'read': True, 'post': True}}]}
                if args[0] == 'office_channel_messages_list':
                    return {'messages': [], 'capabilities': {'post': True}}
                if args[0] == 'office_channel_message_create':
                    return {'message': {'id': str(uuid4()), 'text': kwargs['body']['text']}}
                if args[0] == 'office_review_attachment_download':
                    return {'attachment': {'size': 3, 'name': 'piece.txt', 'mime_type': 'text/plain'},
                            'data_base64': 'YWJj', 'offset': 0, 'eof': True}
                review = {'id': kwargs.get('review_id', str(uuid4())),
                          'capabilities': {'submit_revision': True, 'approve': True,
                                           'request_changes': True, 'pin': True}}
                return {'reviews': [review], 'review': review, 'total': 1, 'limit': 20,
                        'offset': 0, 'has_more': False, 'next_offset': None}
        self.client.close()
        self.client = TestClient(create_app(settings=self.settings, gateway=self.gateway,
            bindings=self.bindings, office_operations=Bridge()), base_url='http://127.0.0.1:4187')

    def path(self, suffix=''):
        return f'/api/agents/{AGENT_A}/office/reviews{suffix}?organization_id={ORG_A}'

    def test_read_is_actor_scoped_and_viewer_capabilities_are_removed(self):
        response = self.client.get(self.path() + '&queue=attention', headers=self.headers())
        self.assertEqual(response.status_code, 200)
        self.assertFalse(any(response.json()['reviews'][0]['capabilities'].values()))
        self.assertEqual(self.action_calls[-1], (('office_reviews_list', ORG_A, AGENT_A),
            {'actor_id': USER_A, 'queue': 'attention', 'limit': 20, 'offset': 0}))
        review_id = str(uuid4())
        self.client.get(self.path('/' + review_id), headers=self.headers())
        self.assertEqual(self.action_calls[-1], (('office_review_get', ORG_A, AGENT_A),
            {'actor_id': USER_A, 'review_id': review_id}))

        conversation_id = str(uuid4())
        self.client.get(self.path() + '&queue=submitted&conversation_id=' + conversation_id,
                        headers=self.headers())
        self.assertEqual(self.action_calls[-1], (('office_reviews_list', ORG_A, AGENT_A),
            {'actor_id': USER_A, 'queue': 'submitted', 'limit': 20, 'offset': 0,
             'conversation_id': conversation_id}))

    def test_channel_capability_and_message_contract(self):
        response = self.client.get(f'/api/agents/{AGENT_A}/office/channels?organization_id={ORG_A}',
                                   headers=self.headers())
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.json()['channels'][0]['capabilities']['post'])
        headers = self.headers() | {'Origin': 'http://127.0.0.1:4187'}
        body = {'text': 'Mensagem geral', 'parent_id': None, 'idempotency_key': str(uuid4())}
        with patch.object(self.gateway, 'require_operator'):
            response = self.client.post(f'/api/agents/{AGENT_A}/office/channels/marketing/messages?organization_id={ORG_A}',
                                        headers=headers, json=body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.action_calls[-1], (('office_channel_message_create', ORG_A, AGENT_A),
            {'actor_id': USER_A, 'channel': 'marketing', 'body': body}))

    def test_review_attachment_stream_keeps_review_scope(self):
        review_id, attachment_id = str(uuid4()), str(uuid4())
        response = self.client.get(self.path('/' + review_id + '/attachments/' + attachment_id + '/content'),
                                   headers=self.headers())
        self.assertEqual((response.status_code, response.content), (200, b'abc'))
        self.assertEqual(self.action_calls[-1], (('office_review_attachment_download', ORG_A, AGENT_A),
            {'actor_id': USER_A, 'attachment_id': attachment_id, 'offset': 0, 'review_id': review_id}))

    def test_same_origin_write_forwards_verified_reviewer_directory(self):
        body = {'task_id': str(uuid4()), 'conversation_id': str(uuid4()), 'run_id': str(uuid4()),
                'reviewer_id': USER_B, 'idempotency_key': str(uuid4())}
        headers = self.headers() | {'Origin': 'http://127.0.0.1:4187'}
        self.assertEqual(self.client.post(self.path(), headers=self.headers(), json=body).status_code, 400)
        self.assertEqual(self.client.post(self.path(), headers=headers, json=body).status_code, 403)
        members = [{'id': USER_B, 'name': 'Diego', 'role': 'operator'}]
        with patch.object(self.gateway, 'require_operator'), patch.object(self.gateway, 'work_members', return_value=members):
            response = self.client.post(self.path(), headers=headers, json=body)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.action_calls[-1], (('office_review_create', ORG_A, AGENT_A),
            {'actor_id': USER_A, 'body': body, 'reviewer_ids': [USER_B]}))

        review_id = str(uuid4())
        decision = {'decision': 'request_changes', 'feedback': 'Ajuste.',
                    'expected_revision': 1, 'idempotency_key': str(uuid4())}
        with patch.object(self.gateway, 'require_operator'):
            response = self.client.post(self.path('/' + review_id + '/decision'), headers=headers, json=decision)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.action_calls[-1], (('office_review_decide', ORG_A, AGENT_A),
            {'actor_id': USER_A, 'body': decision, 'review_id': review_id}))


if __name__ == '__main__':
    unittest.main()
