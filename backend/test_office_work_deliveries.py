"""Delivery provenance, membership boundaries and durable atomic review requests."""
import base64
import json
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from backend import test_office_work_execution as execution_fixtures
from backend import test_work_api as api_fixtures
from backend.test_platform import ORG_A, ORG_B, AGENT_A, AGENT_B, USER_A, USER_B


class WorkDeliveryTests(unittest.TestCase):
    setUp = execution_fixtures.OfficeWorkExecutionTests.setUp
    tearDown = execution_fixtures.OfficeWorkExecutionTests.tearDown
    request = execution_fixtures.OfficeWorkExecutionTests.request
    create = execution_fixtures.OfficeWorkExecutionTests.create
    item = execution_fixtures.OfficeWorkExecutionTests.item
    execute = execution_fixtures.OfficeWorkExecutionTests.execute
    restart = execution_fixtures.OfficeWorkExecutionTests.restart
    assert_error = execution_fixtures.OfficeWorkExecutionTests.assert_error

    def delivered(self):
        task = self.create()
        self.execute(task)
        self.office.tick()
        run = self.office.db.execute('SELECT * FROM office_runs').fetchone()
        _, outbox = self.office.media.run_directories(run['id'])
        (outbox / 'entrega.txt').write_text('Dados da entrega', encoding='utf-8')
        self.native.complete('Entrega completa para revisão.')
        self.office.tick()
        return self.item(task['id'])

    def list(self, task, actor=USER_A):
        return self.office.request('office_work_deliveries_list', ORG_A, AGENT_A, actor_id=actor, work_id=task['id'])['deliveries']

    def comment_body(self, task, **extra):
        return {'text': '@Steve ajuste a conclusão.', 'mentions': ['default'], 'expected_revision': task['revision'],
                'idempotency_key': str(uuid4())} | extra

    def test_summary_follows_the_delivery_until_it_is_approved(self):
        context = (ORG_A, AGENT_A, USER_A)
        row = lambda task: self.office.work_registry.owned(context, task['id'])
        task = self.create()
        self.assertIsNone(self.office.work_deliveries.summary(context, row(task)))
        self.office.db.execute('DELETE FROM office_work_items')
        task = self.delivered()
        first = self.office.work_deliveries.summary(context, row(task))
        self.assertEqual((first['version'], first['approved'], first['can_approve'], first['can_adjust'], first['adjustment']), (1, False, True, True, None))
        self.assertNotIn('text', first)
        self.request('comment_create', work_id=task['id'], body=self.comment_body(task))
        self.office.tick()
        working = self.office.work_deliveries.summary(context, row(task))
        self.assertEqual((working['can_approve'], working['can_adjust'], working['adjustment']), (False, False, None))
        self.office.db.execute("UPDATE office_work_executions SET state='failed' WHERE state NOT IN ('completed')")
        failed = self.office.work_deliveries.summary(context, row(task))
        self.assertEqual(failed['adjustment'], {'text': '@Steve ajuste a conclusão.', 'profile_id': 'default'})
        self.assertTrue(failed['can_adjust'])
        self.office.work_deliveries.approve(context, task['id'], failed['id'], {'expected_revision': self.item(task['id'])['revision'], 'idempotency_key': str(uuid4())})
        done = self.office.work_deliveries.summary(context, row(task))
        self.assertEqual((done['approved'], done['approved_by_you'], done['can_approve'], done['can_adjust']), (True, True, False, False))
        self.assertFalse(self.office.work_deliveries.summary((ORG_A, AGENT_A, USER_B), row(task))['approved_by_you'])

    def test_media_only_completion_creates_delivery_and_allows_review(self):
        task = self.create()
        self.execute(task)
        self.office.tick()
        run = self.office.db.execute('SELECT * FROM office_runs').fetchone()
        _, outbox = self.office.media.run_directories(run['id'])
        attachment_path = outbox / 'entrega.txt'
        attachment_path.write_text('Entrega sem prosa', encoding='utf-8')
        self.native.complete('MEDIA:' + str(attachment_path))
        self.office.tick()
        task = self.item(task['id'])
        self.assertEqual(task['execution']['state'], 'completed')
        self.assertEqual(task['status'], 'waiting')
        self.assertEqual(task['outcome'], '')
        delivery = self.list(task)[0]
        self.assertEqual(delivery['text'], '')
        self.assertEqual([m['name'] for m in delivery['attachments']], ['entrega.txt'])
        comment = self.request('comment_create', work_id=task['id'], body=self.comment_body(task))
        self.assertEqual(comment['execution']['state'], 'pending')

    def test_another_run_attachment_does_not_complete_empty_delivery(self):
        first = self.delivered()
        first_media = self.list(first)[0]['attachments'][0]
        task = self.create()
        self.execute(task)
        self.office.tick()
        run = self.office.db.execute('SELECT * FROM office_runs ORDER BY created DESC LIMIT 1').fetchone()
        # An unrelated assistant turn in this same conversation is still not
        # evidence for the target run. Neither its media nor incoming files count.
        unrelated_message = str(uuid4())
        self.office.db.execute('INSERT INTO office_messages VALUES(?,?,?,?,?,?,?)',
                               (unrelated_message, run['conversation'], 'assistant', run['profile'], '', run['created'], str(uuid4())))
        source = dict(self.office.db.execute('SELECT * FROM office_media WHERE id=?', (first_media['id'],)).fetchone())
        source.update(id=str(uuid4()), conversation=run['conversation'], message=unrelated_message, native_ref='unrelated:file')
        self.office.db.execute('INSERT INTO office_media (' + ','.join(source) + ') VALUES(' + ','.join('?' for _ in source) + ')', tuple(source.values()))
        self.native.complete('MEDIA:/not-an-output-of-this-run.txt')
        self.office.tick()
        self.assertEqual(self.item(task['id'])['execution']['state'], 'failed')
        self.assertEqual(self.item(task['id'])['execution']['error'], 'work_execution_output_missing')
        self.assertEqual(self.list(task), [])

    def test_task_text_preserves_32k_and_reports_overflow_after_sanitizing(self):
        for content, truncated in [('a' * 15000 + ' fim', False), ('b' * 32000, False),
                                   ('c' * 32000 + ' ' + 'fim após limite', True)]:
            with self.subTest(length=len(content)):
                task = self.create()
                self.execute(task)
                self.office.tick()
                # A long private MEDIA marker cannot consume public text capacity.
                self.native.complete('MEDIA:/' + 'private/' * 2000 + 'file.txt\n' + content)
                self.office.tick()
                delivery = self.list(task)[0]
                self.assertEqual(delivery['text'], content[:32000])
                self.assertEqual(delivery['text_truncated'], truncated)
                run = self.office.db.execute('SELECT r.* FROM office_runs r JOIN office_work_executions e ON e.run_id=r.id WHERE e.work_id=?', (task['id'],)).fetchone()
                self.assertLessEqual(len(run['output']), 32001)

    def test_delivery_and_media_are_shared_but_chat_and_unlinked_media_remain_private(self):
        task = self.delivered()
        versions = self.list(task, USER_B)
        self.assertEqual(len(versions), 1)
        delivery = versions[0]
        self.assertEqual(delivery['version'], 1)
        self.assertEqual(delivery['profile_id'], 'product-engineer')
        self.assertEqual(delivery['text'], task['outcome'])
        self.assertEqual(len(delivery['attachments']), 1)
        media = delivery['attachments'][0]
        result = self.office.request('office_work_attachment_download', ORG_A, AGENT_A, actor_id=USER_B,
                                    work_id=task['id'], attachment_id=media['id'])
        self.assertEqual(base64.b64decode(result['data_base64']), b'Dados da entrega')
        self.assert_error('not_found', self.office.request, 'office_media_download', ORG_A, AGENT_A,
                          actor_id=USER_B, attachment_id=media['id'])
        other = self.create()
        self.assert_error('not_found', self.request, 'attachment_download', work_id=other['id'], attachment_id=media['id'])
        self.assert_error('not_found', self.office.request, 'office_work_deliveries_list', ORG_B, AGENT_B,
                          actor_id=USER_A, work_id=task['id'])
        self.assertNotIn('conversation_id', delivery)
        self.assertNotIn('run_id', delivery)

    def test_revision_exact_profile_keeps_original_snapshot_and_passes_only_previous_delivery(self):
        task = self.delivered()
        original = self.list(task)[0]
        body = self.comment_body(task)
        result = self.request('comment_create', work_id=task['id'], body=body)
        self.assertEqual(result['execution']['profile_id'], 'default')
        self.assertEqual(result['execution']['state'], 'pending')
        self.assertEqual(result['comment']['author_id'], USER_A)
        self.assertEqual(result['comment']['delivery_id'], original['id'])
        replay = self.request('comment_create', work_id=task['id'], body=body)
        self.assertEqual(replay['comment'], result['comment'])
        self.restart()
        self.office.tick()
        submissions = [call for call in self.native.calls if call[1] == 'POST' and call[2] is None]
        self.assertEqual(len(submissions), 2)
        self.assertEqual(submissions[-1][0], 'default')
        self.assertIn('ajuste a conclusão', submissions[-1][4]['input'])
        self.assertIn('Entrega completa para revisão.', submissions[-1][4]['input'])
        self.assertIn('entrega.txt', submissions[-1][4]['input'])
        self.native.complete('Segunda versão corrigida.')
        self.office.tick()
        versions = self.list(task)
        self.assertEqual([v['version'] for v in versions], [2, 1])
        self.assertEqual(versions[1], original)
        self.assertEqual(self.item(task['id'])['status'], 'waiting')
        self.assertEqual(self.item(task['id'])['assignee_profile_id'], 'product-engineer')

    def test_comment_only_does_not_run_and_get_never_writes(self):
        task = self.delivered()
        self.request('comment_create', work_id=task['id'], body=self.comment_body(task, text='Conferi os números.', mentions=[]))
        before = self.office.db.total_changes
        for _ in range(2):
            self.list(task)
            result = self.request('comments_list', work_id=task['id'])
        self.assertEqual(result['comments'][0]['text'], 'Conferi os números.')
        self.assertIsNone(result['comments'][0]['execution_id'])
        self.assertEqual(self.office.db.total_changes, before)
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_work_executions').fetchone()[0], 1)

    def test_conflicts_and_failure_roll_back_comment_and_execution(self):
        task = self.delivered()
        body = self.comment_body(task)
        self.assert_error('work_revision_conflict', self.request, 'comment_create', work_id=task['id'], body=body | {'expected_revision': 1})
        self.assert_error('work_execution_profile_required', self.request, 'comment_create', work_id=task['id'], body=body | {'mentions': ['unknown']})
        self.assert_error('work_mention_required', self.request, 'comment_create', work_id=task['id'], body=body | {'text': 'corrija'})
        with patch.object(self.office.work_registry, 'audit', side_effect=RuntimeError('rollback')):
            with self.assertRaises(RuntimeError):
                self.request('comment_create', work_id=task['id'], body=body)
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_work_comments').fetchone()[0], 0)
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_work_executions').fetchone()[0], 1)
        self.assertEqual(self.item(task['id'])['revision'], task['revision'])
        self.request('comment_create', work_id=task['id'], body=body)
        self.assert_error('idempotency_conflict', self.request, 'comment_create', work_id=task['id'], body=body | {'text': '@Steve outra revisão'})
        self.assert_error('work_execution_active', self.request, 'comment_create', work_id=task['id'], body=self.comment_body(self.item(task['id'])))
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_work_comments').fetchone()[0], 1)

    def test_startup_backfills_proven_execution_but_not_source_proposal(self):
        task = self.delivered()
        original = self.list(task)
        self.office.db.execute('DELETE FROM office_work_delivery_media')
        self.office.db.execute('DELETE FROM office_work_deliveries')
        run = self.office.db.execute('SELECT * FROM office_runs').fetchone()
        source_task = self.create(conversation_id=run['conversation'], result_id=run['id'], status='waiting', outcome='Resumo que não prova execução própria')
        self.assertEqual(self.list(source_task), [])
        self.restart()
        self.assertEqual(self.list(task), original)
        self.assertEqual(self.list(source_task), [])
        self.assertEqual(len(self.native.runs), 1)

    def test_media_from_another_turn_in_same_source_conversation_is_not_published(self):
        task = self.delivered()
        original = self.list(task)[0]
        media = self.office.db.execute('SELECT * FROM office_media').fetchone()
        unrelated = str(uuid4())
        values = dict(media) | {'id': unrelated, 'message': str(uuid4()), 'native_ref': 'other:document', 'filename': 'privado.txt'}
        self.office.db.execute('INSERT INTO office_media (' + ','.join(values) + ') VALUES(' + ','.join('?' for _ in values) + ')', tuple(values.values()))
        self.assert_error('not_found', self.request, 'attachment_download', work_id=task['id'], attachment_id=unrelated)
        self.assertEqual(self.list(task)[0], original)


class WorkDeliveryApiTests(unittest.TestCase):
    setUp = api_fixtures.WorkApiTests.setUp
    tearDown = api_fixtures.WorkApiTests.tearDown
    headers = api_fixtures.WorkApiTests.headers
    upstream = api_fixtures.WorkApiTests.upstream
    path = api_fixtures.WorkApiTests.path

    def test_read_scoping_and_bounded_pagination(self):
        work = str(uuid4())
        for suffix, operation in [('deliveries', 'office_work_deliveries_list'), ('comments', 'office_work_comments_list')]:
            response = self.client.get(self.path('/' + work + '/' + suffix), headers=self.headers())
            self.assertEqual(response.status_code, 200)
            self.assertFalse(response.json()['capabilities']['comment'])
            args, kwargs = self.action_calls.pop()
            self.assertEqual(args[0], operation)
            self.assertEqual(kwargs, {'actor_id': USER_A, 'work_id': work, 'limit': 20, 'offset': 0})
            self.assertEqual(self.client.get(self.path('/' + work + '/' + suffix) + '&limit=51', headers=self.headers()).status_code, 422)

    def test_comment_requires_operator_origin_and_forwards_authority(self):
        work = str(uuid4())
        path = self.path('/' + work + '/comments')
        body = {'text': '@Steve ajuste', 'mentions': ['default'], 'expected_revision': 2, 'idempotency_key': str(uuid4())}
        self.assertEqual(self.client.post(path, json=body, headers=self.headers()).status_code, 400)
        headers = self.headers() | {'Origin': 'http://127.0.0.1:4187'}
        self.assertEqual(self.client.post(path, json=body, headers=headers).status_code, 403)
        with patch.object(self.gateway, 'require_operator'):
            self.assertEqual(self.client.post(path, json=body, headers=headers).status_code, 200)
        args, kwargs = self.action_calls.pop()
        self.assertEqual(args[0], 'office_work_comment_create')
        self.assertEqual(kwargs['body'], body)
        self.assertEqual(kwargs['actor_id'], USER_A)
