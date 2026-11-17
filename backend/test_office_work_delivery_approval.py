"""Explicit human approval completes only current evidence, never launches work."""
import threading
import unittest
from unittest.mock import patch
from uuid import uuid4

from fastapi.testclient import TestClient
from backend.app import create_app
from backend.office_actions import OfficeActions
from backend.operations import BrokerError
from backend import test_office_work_deliveries as fixtures
from backend import test_work_api as api_fixtures
from backend.test_platform import ORG_A, ORG_B, AGENT_A, AGENT_B, USER_A, USER_B


class DeliveryApprovalTests(unittest.TestCase):
    setUp = fixtures.WorkDeliveryTests.setUp
    tearDown = fixtures.WorkDeliveryTests.tearDown
    request = fixtures.WorkDeliveryTests.request
    create = fixtures.WorkDeliveryTests.create
    item = fixtures.WorkDeliveryTests.item
    execute = fixtures.WorkDeliveryTests.execute
    restart = fixtures.WorkDeliveryTests.restart
    assert_error = fixtures.WorkDeliveryTests.assert_error
    delivered = fixtures.WorkDeliveryTests.delivered
    list = fixtures.WorkDeliveryTests.list
    comment_body = fixtures.WorkDeliveryTests.comment_body

    def approve(self, task, delivery_id=None, body=None, actor=USER_A):
        delivery_id = delivery_id or self.list(task)[0]['id']
        body = body or {'expected_revision': task['revision'], 'idempotency_key': str(uuid4())}
        return self.office.request('office_work_delivery_approve', ORG_A, AGENT_A, actor_id=actor,
                                   work_id=task['id'], delivery_id=delivery_id, body=body)

    def listing(self, task):
        return self.request('deliveries_list', work_id=task['id'])

    def test_approval_records_actor_version_and_preserves_output_without_runtime_calls(self):
        task = self.delivered()
        original = self.list(task)
        before = len(self.native.calls)
        self.assertTrue(self.listing(task)['capabilities']['approve_delivery'])
        self.assertIsNone(self.listing(task)['approval'])
        result = self.approve(task, actor=USER_B)
        self.assertEqual(result['item']['status'], 'completed')
        self.assertEqual(result['revision'], task['revision'] + 1)
        self.assertEqual(result['item']['outcome'], task['outcome'])
        self.assertEqual(result['approval']['approved_by'], USER_B)
        self.assertEqual(result['approval']['version'], 1)
        self.assertEqual(result['approval']['delivery_id'], original[0]['id'])
        self.assertTrue(result['approval']['approved_at'])
        self.assertEqual(self.list(task), original)
        self.assertEqual(len(self.native.calls), before)
        audit = self.office.db.execute("SELECT * FROM office_work_audit WHERE entity_id=? AND kind='delivery'", (task['id'],)).fetchone()
        self.assertEqual((audit['action'], audit['actor'], audit['revision']), ('approve', USER_B, result['revision']))
        self.assertEqual(self.listing(task)['approval'], result['approval'])
        self.assertFalse(self.listing(task)['capabilities']['approve_delivery'])

    def test_file_only_delivery_can_be_approved_without_fabricating_outcome(self):
        task = self.create()
        self.execute(task)
        self.office.tick()
        run = self.office.db.execute('SELECT * FROM office_runs').fetchone()
        _, outbox = self.office.media.run_directories(run['id'])
        path = outbox / 'entrega.txt'
        path.write_text('Arquivo completo', encoding='utf-8')
        self.native.complete('MEDIA:' + str(path))
        self.office.tick()
        task = self.item(task['id'])
        result = self.approve(task)
        self.assertEqual(result['item']['status'], 'completed')
        self.assertEqual(result['item']['outcome'], '')
        self.assertEqual(len(self.list(task)[0]['attachments']), 1)
        edited = self.request('update', work_id=task['id'], body={'title': 'Título conferido',
            'expected_revision': result['revision'], 'idempotency_key': str(uuid4())})['item']
        self.assertEqual(edited['status'], 'completed')
        self.assertEqual(edited['outcome'], '')
        reopened = self.request('update', work_id=task['id'], body={'status': 'waiting',
            'expected_revision': edited['revision'], 'idempotency_key': str(uuid4())})['item']
        self.assert_error('work_outcome_required', self.request, 'update', work_id=task['id'], body={'status': 'completed',
            'expected_revision': reopened['revision'], 'idempotency_key': str(uuid4())})

    def test_durable_replay_never_completes_reopened_task(self):
        task = self.delivered()
        body = {'expected_revision': task['revision'], 'idempotency_key': str(uuid4())}
        first = self.approve(task, body=body)
        self.restart()
        replay = self.approve(task, body=body)
        self.assertEqual(replay, first)
        reopened = self.request('update', work_id=task['id'], body={'status': 'waiting',
            'expected_revision': first['revision'], 'idempotency_key': str(uuid4())})['item']
        before = self.office.db.total_changes
        replay = self.approve(task, body=body)
        self.assertEqual(replay['item']['status'], 'waiting')
        self.assertEqual(replay['revision'], reopened['revision'])
        self.assertEqual(replay['approval'], first['approval'])
        self.assertEqual(self.office.db.total_changes, before)
        self.assertEqual(self.office.db.execute('SELECT count(*) FROM office_work_delivery_approvals').fetchone()[0], 1)
        self.assert_error('idempotency_conflict', self.approve, task, body=body | {'expected_revision': reopened['revision']})

    def test_only_latest_version_can_be_approved_and_stale_revision_conflicts(self):
        task = self.delivered()
        older = self.list(task)[0]['id']
        self.request('comment_create', work_id=task['id'], body=self.comment_body(task))
        self.office.tick()
        self.native.complete('Segunda entrega atualizada.')
        self.office.tick()
        current = self.item(task['id'])
        self.assert_error('work_revision_conflict', self.approve, task)
        self.assert_error('work_delivery_stale', self.approve, current, delivery_id=older)
        result = self.approve(current)
        self.assertEqual(result['approval']['version'], 2)
        self.assertEqual(len(self.list(task)), 2)

    def test_pending_scheduled_running_or_older_active_execution_blocks_approval(self):
        task = self.delivered()
        _, pending = self.execute(task, 'schedule', execute_at='2099-01-01T00:00:00+00:00', timezone='UTC')
        self.assertFalse(self.listing(task)['capabilities']['approve_delivery'])
        self.assert_error('work_execution_active', self.approve, pending)
        self.execute(pending, 'run_now')
        self.office.tick()
        current = self.item(task['id'])
        self.assert_error('work_execution_active', self.approve, current)
        # Defensive check considers all active executions, even if a newer terminal
        # record exists. Latest-only checks would silently miss this pending run.
        rows = self.office.db.execute('SELECT * FROM office_work_executions ORDER BY schedule_revision').fetchall()
        self.office.db.execute("UPDATE office_work_executions SET state='pending' WHERE id=?", (rows[0]['id'],))
        self.office.db.execute("UPDATE office_work_executions SET state='failed' WHERE id=?", (rows[-1]['id'],))
        self.assertFalse(self.listing(task)['capabilities']['approve_delivery'])
        self.assert_error('work_execution_active', self.approve, current)

    def test_missing_or_changed_provenance_and_foreign_task_are_rejected(self):
        task = self.delivered()
        delivery_id = self.list(task)[0]['id']
        other = self.create()
        self.assert_error('not_found', self.approve, other, delivery_id=delivery_id)
        self.assert_error('not_found', self.office.request, 'office_work_delivery_approve', ORG_B, AGENT_B,
            actor_id=USER_A, work_id=task['id'], delivery_id=delivery_id,
            body={'expected_revision': task['revision'], 'idempotency_key': str(uuid4())})
        self.office.db.execute("UPDATE office_runs SET output='Resultado substituído' WHERE id=(SELECT run_id FROM office_work_deliveries WHERE id=?)", (delivery_id,))
        self.assertFalse(self.listing(task)['capabilities']['approve_delivery'])
        self.assert_error('work_delivery_stale', self.approve, task)
        self.office.db.execute("UPDATE office_runs SET status='failed'")
        self.assertFalse(self.listing(task)['capabilities']['approve_delivery'])
        self.assert_error('work_delivery_stale', self.approve, task)

    def test_audit_failure_rolls_back_approval_status_revision_and_replay_key(self):
        task = self.delivered()
        body = {'expected_revision': task['revision'], 'idempotency_key': str(uuid4())}
        with patch.object(self.office.work_registry, 'audit', side_effect=RuntimeError('failed audit')):
            with self.assertRaises(RuntimeError):
                self.approve(task, body=body)
        self.assertEqual(self.item(task['id'])['status'], task['status'])
        self.assertEqual(self.item(task['id'])['revision'], task['revision'])
        for table in ('office_work_delivery_approvals', 'office_work_delivery_approval_requests'):
            self.assertEqual(self.office.db.execute('SELECT count(*) FROM ' + table).fetchone()[0], 0)
        self.assertEqual(self.approve(task, body=body)['item']['status'], 'completed')

    def test_review_and_approval_race_has_exactly_one_effect_across_bridges(self):
        task = self.delivered()
        delivery_id = self.list(task)[0]['id']
        other = OfficeActions(self.config, self.path, native=self.native)
        barrier, outcomes = threading.Barrier(2), []
        def call(office, operation, **kwargs):
            try:
                barrier.wait()
                office.request(operation, ORG_A, AGENT_A, actor_id=USER_A, work_id=task['id'], **kwargs)
                outcomes.append('ok')
            except BrokerError as exc:
                outcomes.append(exc.code)
            except Exception as exc:
                outcomes.append(type(exc).__name__)
        workers = [threading.Thread(target=call, args=(self.office, 'office_work_delivery_approve'), kwargs={
            'delivery_id': delivery_id, 'body': {'expected_revision': task['revision'], 'idempotency_key': str(uuid4())}}),
            threading.Thread(target=call, args=(other, 'office_work_comment_create'), kwargs={'body': self.comment_body(task)})]
        try:
            for worker in workers:
                worker.start()
            for worker in workers:
                worker.join(5)
                self.assertFalse(worker.is_alive())
            self.assertCountEqual(outcomes, ['ok', 'work_revision_conflict'])
            approvals = self.office.db.execute('SELECT count(*) FROM office_work_delivery_approvals').fetchone()[0]
            comments = self.office.db.execute('SELECT count(*) FROM office_work_comments').fetchone()[0]
            self.assertEqual(approvals + comments, 1)
            self.assertEqual(self.item(task['id'])['revision'], task['revision'] + 1)
        finally:
            other.db.close()

    def test_revision_capability_matches_terminal_and_pending_rejections(self):
        task = self.delivered()
        self.assertTrue(self.listing(task)['capabilities']['request_revision'])
        pending = self.request('comment_create', work_id=task['id'], body=self.comment_body(task))
        self.assertFalse(pending['capabilities']['request_revision'])
        self.assertFalse(self.listing(task)['capabilities']['request_revision'])
        self.assertTrue(self.listing(task)['capabilities']['comment'])
        self.office.tick()
        self.native.complete('Revisão terminada.')
        self.office.tick()
        self.approve(self.item(task['id']))
        self.assertFalse(self.listing(task)['capabilities']['request_revision'])
        self.assertTrue(self.listing(task)['capabilities']['comment'])
        self.office.db.execute("UPDATE office_work_items SET status='cancelled' WHERE id=?", (task['id'],))
        self.assertFalse(self.listing(task)['capabilities']['request_revision'])

    def test_listing_approval_is_read_only_and_terminal_task_cannot_be_approved_again(self):
        task = self.delivered()
        completed = self.approve(task)['item']
        before = self.office.db.total_changes
        self.listing(task)
        self.assertEqual(self.office.db.total_changes, before)
        self.assert_error('work_execution_terminal', self.approve, completed)


class DeliveryApprovalApiTests(unittest.TestCase):
    tearDown = api_fixtures.WorkApiTests.tearDown
    headers = api_fixtures.WorkApiTests.headers
    upstream = api_fixtures.WorkApiTests.upstream
    path = api_fixtures.WorkApiTests.path

    def setUp(self):
        api_fixtures.WorkApiTests.setUp(self)
        outer = self
        class Bridge:
            def request(self, *args, **kwargs):
                outer.action_calls.append((args, kwargs))
                return {'capabilities': {'approve_delivery': True}, 'approval': None}
        self.client.close()
        self.client = TestClient(create_app(settings=self.settings, gateway=self.gateway, bindings=self.bindings,
                                           office_operations=Bridge()), base_url='http://127.0.0.1:4187')

    def test_owner_and_operator_can_approve_and_viewer_is_read_only(self):
        work_id, delivery_id = str(uuid4()), str(uuid4())
        path = self.path('/' + work_id + '/deliveries/' + delivery_id + '/approve')
        body = {'expected_revision': 5, 'idempotency_key': str(uuid4())}
        headers = self.headers() | {'Origin': 'http://127.0.0.1:4187'}
        for role in ('viewer', 'operator', 'owner'):
            with self.subTest(role=role), patch.object(self.gateway, 'memberships', return_value=[{'organization_id': ORG_A, 'role': role}]):
                self.action_calls.clear()
                read = self.client.get(self.path('/' + work_id + '/deliveries'), headers=self.headers())
                self.assertEqual(read.json()['capabilities']['approve_delivery'], role != 'viewer')
                self.action_calls.clear()
                response = self.client.post(path, headers=headers, json=body)
                self.assertEqual(response.status_code, 403 if role == 'viewer' else 200)
                if role == 'viewer':
                    self.assertEqual(self.action_calls, [])
                else:
                    self.assertEqual(self.action_calls[-1], (('office_work_delivery_approve', ORG_A, AGENT_A), {
                        'actor_id': USER_A, 'work_id': work_id, 'delivery_id': delivery_id, 'body': body}))

    def test_origin_auth_and_foreign_org_never_reach_bridge(self):
        path = self.path('/' + str(uuid4()) + '/deliveries/' + str(uuid4()) + '/approve')
        body = {'expected_revision': 1, 'idempotency_key': str(uuid4())}
        headers = self.headers() | {'Origin': 'http://127.0.0.1:4187'}
        for request_headers, expected in [(self.headers(), 400), (headers | {'Origin': 'https://foreign.test'}, 403),
                                          ({'X-Doers-Client': 'panel', 'Origin': 'http://127.0.0.1:4187'}, 401),
                                          (self.headers('token-b') | {'Origin': 'http://127.0.0.1:4187'}, 404)]:
            self.assertEqual(self.client.post(path, headers=request_headers, json=body).status_code, expected)
        self.assertEqual(self.action_calls, [])
