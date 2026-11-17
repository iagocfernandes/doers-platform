"""Organization work sharing keeps verified membership, roles and private Office sessions separate."""
import json
import multiprocessing
import os
import time
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from backend.broker import serve
from backend.operations import OperationClient
from backend.app import create_app
from backend.office_actions import OfficeActions
from backend.platform import HermesBindings, Settings, SupabaseGateway
from backend.operations import BrokerError
from backend.test_office_actions import FakeNative
from backend.test_platform import ORG_A, ORG_B, AGENT_A, AGENT_B, USER_A, USER_B, KEY

DOC = {'type': 'doc', 'content': [{'type': 'paragraph', 'content': [{'type': 'text', 'text': 'Approved shared document'}]}]}
VIEWER, OUTSIDER = str(uuid4()), str(uuid4())


class SharedCatalogSocketBroker:
    """Construct SQLite handles inside the spawned broker, never pickle live connections or locks."""
    def __init__(self, config, path):
        self.config, self.path, self.office = config, path, None

    def request(self, **kwargs):
        if self.office is None:
            self.office = OfficeActions(self.config, self.path, native=FakeNative())
        return self.office.request(**kwargs)


class SharedWorkTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.temp.name) / 'office.sqlite')
        self.native = FakeNative()
        self.config = {'bindings': [
            {'organization_id': ORG_A, 'agent_id': AGENT_A, 'profiles': ['default', 'writer']},
            {'organization_id': ORG_B, 'agent_id': AGENT_B, 'profiles': ['default']},
            {'organization_id': ORG_A, 'agent_id': AGENT_B, 'profiles': ['default']}]}
        self.office = OfficeActions(self.config, self.path, native=self.native)
        self.members = {'owner': (USER_A, ORG_A, AGENT_A, 'owner'),
                        'operator': (USER_B, ORG_A, AGENT_A, 'operator'),
                        'viewer': (VIEWER, ORG_A, AGENT_A, 'viewer'),
                        'foreign': (OUTSIDER, ORG_B, AGENT_B, 'owner')}
        self.revoked = set()
        self.settings = Settings(mode='supabase', supabase_url='https://test.supabase.co', supabase_key=KEY)
        self.gateway = SupabaseGateway(self.settings, httpx.MockTransport(self.upstream))
        self.client = TestClient(create_app(settings=self.settings, gateway=self.gateway,
            bindings=HermesBindings(entries=[]), office_operations=self.office), base_url='http://127.0.0.1:4187')

    def tearDown(self):
        self.client.close()
        self.office.db.close()
        self.temp.cleanup()

    def upstream(self, request):
        token = request.headers['authorization'].removeprefix('Bearer ')
        if token not in self.members:
            return httpx.Response(401, json={})
        actor, org, agent, role = self.members[token]
        if request.url.path == '/auth/v1/user':
            return httpx.Response(200, json={'id': actor, 'is_anonymous': False,
                'user_metadata': {'role': 'owner', 'organization_id': ORG_A}})
        if request.url.path == '/rest/v1/memberships':
            self.assertEqual(request.url.params['user_id'], 'eq.' + actor)
            self.assertEqual(request.url.params['status'], 'eq.active')
            allowed = token not in self.revoked and request.url.params.get('organization_id', 'eq.' + org) == 'eq.' + org
            return httpx.Response(200, json=[{'organization_id': org, 'role': role}] if allowed else [])
        if request.url.path == '/rest/v1/rpc/organization_work_members':
            self.assertEqual(request.url.params['target_organization_id'], org)
            self.assertEqual(request.url.params['page_offset'], '0')
            return httpx.Response(200, json=[{'id': member, 'name': 'Membro ' + token, 'role': member_role}
                for member_token, (member, member_org, _, member_role) in self.members.items()
                if member_org == org and member_token not in self.revoked])
        if request.url.path == '/rest/v1/agents':
            allowed = request.url.params.get('organization_id') == 'eq.' + org and request.url.params.get('id', 'eq.' + agent) == 'eq.' + agent
            return httpx.Response(200, json=[{'id': agent, 'organization_id': org, 'name': 'Agent', 'status': 'active'}] if allowed else [])
        self.fail('Unexpected endpoint ' + request.url.path)

    def http(self, token, method='get', suffix='', body=None, org=ORG_A, agent=AGENT_A):
        headers = {'X-Doers-Client': 'panel', 'Authorization': 'Bearer ' + token}
        if method != 'get':
            headers['Origin'] = 'http://127.0.0.1:4187'
        return self.client.request(method, f'/api/agents/{agent}/work{suffix}?organization_id={org}', headers=headers, json=body)

    def direct(self, actor, operation, org=ORG_A, agent=AGENT_A, **kwargs):
        return self.office.request('office_work_' + operation, org, agent, actor_id=actor, **kwargs)

    def create(self, actor=USER_A, **fields):
        return self.direct(actor, 'create', body={'title': 'Shared task', 'idempotency_key': str(uuid4()), **fields})['item']

    def update(self, actor, item, **fields):
        return self.direct(actor, 'update', work_id=item['id'], body={
            'expected_revision': item['revision'], 'idempotency_key': str(uuid4()), **fields})['item']

    def test_http_human_assignment_revalidates_active_organization_members(self):
        directory = self.http('viewer', suffix='/members')
        self.assertEqual(directory.status_code, 200, directory.text)
        self.assertEqual({member['id'] for member in directory.json()['members']}, {USER_A, USER_B, VIEWER})
        self.assertTrue(all(set(member) == {'id', 'name', 'role'} for member in directory.json()['members']))
        self.assertEqual(self.http('foreign', suffix='/members').status_code, 404)
        body = {'title': 'Human task', 'assignee_user_id': USER_B, 'idempotency_key': str(uuid4())}
        assigned = self.http('owner', 'post', body=body)
        self.assertEqual(assigned.status_code, 200, assigned.text)
        task = assigned.json()['item']
        self.assertEqual((task['assignee_user_id'], task['assignee_profile_id']), (USER_B, None))
        self.assertEqual(self.http('viewer', 'post', body=body).status_code, 403)
        for forged in (OUTSIDER, str(uuid4()), [], 'bad'):
            response = self.http('owner', 'patch', '/' + task['id'],
                {'assignee_user_id': forged, 'expected_revision': task['revision'], 'idempotency_key': str(uuid4())})
            self.assertEqual(response.status_code, 400, response.text)
        injected = self.http('owner', 'post', body={**body, 'assignee_user_ids': [OUTSIDER], 'assignee_user_id': OUTSIDER})
        self.assertEqual(injected.status_code, 400)
        self.revoked.add('operator')
        # Reusing the request after target revocation cannot authorize that target again.
        replay = self.http('owner', 'post', body=body)
        self.assertEqual(replay.status_code, 400, replay.text)
        update = self.http('owner', 'patch', '/' + task['id'],
            {'title': 'Retained history', 'expected_revision': task['revision'], 'idempotency_key': str(uuid4())})
        self.assertEqual(update.status_code, 200, update.text)
        self.assertEqual(update.json()['item']['assignee_user_id'], USER_B)
        execution = self.http('owner', 'post', '/' + task['id'] + '/execution',
            {'action': 'run_now', 'expected_revision': update.json()['item']['revision'], 'idempotency_key': str(uuid4())})
        self.assertEqual(execution.status_code, 409, execution.text)
        self.assertEqual(execution.json()['detail']['code'], 'work_execution_profile_required')

    def test_http_owner_operator_share_records_viewers_read_only_and_revocation_is_live(self):
        created = self.http('owner', 'post', body={'title': 'Organization task', 'document': DOC, 'idempotency_key': str(uuid4())})
        self.assertEqual(created.status_code, 200, created.text)
        task = created.json()['item']
        self.assertEqual(task['creator_id'], USER_A)
        for token in ('owner', 'operator', 'viewer'):
            snapshot = self.http(token).json()
            self.assertEqual([row['id'] for row in snapshot['work_items']], [task['id']])
            self.assertEqual(snapshot['sharing']['mode'], 'organization')
            self.assertEqual(snapshot['scope']['actor_id'], self.members[token][0])
            self.assertEqual(snapshot['work_items'][0]['document'], DOC)
            self.assertEqual(snapshot['capabilities']['update'], token != 'viewer')
        changed = self.http('operator', 'patch', '/' + task['id'], {'title': 'Edited by teammate', 'expected_revision': 1, 'idempotency_key': str(uuid4())})
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertEqual((changed.json()['item']['revision'], changed.json()['item']['creator_id']), (2, USER_A))
        for suffix, method, body in [('/' + task['id'], 'patch', {'expected_revision': 2, 'title': 'No'}),
                                    ('', 'post', {'title': 'No'}), ('/projects', 'post', {'name': 'No'}),
                                    ('/' + task['id'] + '/execution', 'post', {'action': 'run_now', 'expected_revision': 2})]:
            denied = self.http('viewer', method, suffix, body | {'idempotency_key': str(uuid4())})
            self.assertEqual(denied.status_code, 403, denied.text)
        self.assertEqual(self.http('foreign', suffix='/' + task['id']).status_code, 404)
        self.revoked.add('operator')
        self.assertEqual(self.http('operator', suffix='/' + task['id']).status_code, 404)
        self.assertEqual(self.http('operator', 'patch', '/' + task['id'], {'expected_revision': 2, 'title': 'Revoked', 'idempotency_key': str(uuid4())}).status_code, 404)
        current = self.direct(USER_A, 'get', work_id=task['id'])['item']
        self.assertEqual(current['title'], 'Edited by teammate')
        audit = self.office.db.execute("SELECT actor,action,revision FROM office_work_audit WHERE entity_id=? AND kind='task' ORDER BY revision", (task['id'],)).fetchall()
        self.assertEqual([tuple(row) for row in audit], [(USER_A, 'create', 1), (USER_B, 'update', 2)])

    def test_catalog_hierarchy_properties_and_idempotency_share_only_the_authorized_binding(self):
        project = self.direct(USER_A, 'projects_create', body={'name': 'Team project', 'idempotency_key': str(uuid4())})['item']
        prop = self.direct(USER_B, 'properties_create', body={'name': 'Channel', 'type': 'select', 'options': ['Site', 'Email'], 'idempotency_key': str(uuid4())})['item']
        parent = self.create(project_id=project['id'], property_values={prop['id']: 'Site'}, document=DOC)
        child = self.create(USER_B, parent_id=parent['id'], project_id=project['id'])
        self.assertEqual(child['creator_id'], USER_B)
        snapshot = self.direct(USER_B, 'list')
        self.assertEqual(snapshot['projects'][0]['creator_id'], USER_A)
        self.assertEqual(snapshot['property_definitions'][0]['creator_id'], USER_B)
        body = {'expected_revision': parent['revision'], 'priority': 'high', 'idempotency_key': str(uuid4())}
        first = self.direct(USER_B, 'update', work_id=parent['id'], body=body)['item']
        replay = self.direct(USER_B, 'update', work_id=parent['id'], body=body)['item']
        self.assertEqual((first['revision'], replay['revision']), (2, 2))
        self.assertEqual(first['document'], DOC)
        self.assertEqual(self.office.db.execute("SELECT count(*) FROM office_work_audit WHERE entity_id=? AND actor=? AND kind='task'", (parent['id'], USER_B)).fetchone()[0], 1)
        # Definitions must remain valid for tasks created by every teammate.
        with self.assertRaises(BrokerError):
            self.direct(USER_B, 'properties_update', entity_id=prop['id'], body={'expected_revision': 1, 'options': ['Email'], 'idempotency_key': str(uuid4())})
        for org, agent in ((ORG_B, AGENT_B), (ORG_A, AGENT_B)):
            self.assertEqual(self.direct(USER_A, 'list', org=org, agent=agent)['work_items'], [])
            for operation, kwargs in [('get', {'work_id': parent['id']}), ('projects_update', {'entity_id': project['id'], 'body': {'name': 'Foreign', 'expected_revision': 1, 'idempotency_key': str(uuid4())}}), ('create', {'body': {'title': 'Cross scope', 'parent_id': parent['id'], 'idempotency_key': str(uuid4())}})]:
                with self.assertRaises(BrokerError) as error:
                    self.direct(USER_A, operation, org=org, agent=agent, **kwargs)
                self.assertEqual(error.exception.code, 'not_found')

    def test_private_origin_is_not_transitively_shared_or_required_to_edit_existing_task(self):
        source = self.office.request('office_create', ORG_A, AGENT_A, actor_id=USER_A,
            body={'kind': 'chat', 'profile_ids': ['default'], 'message': 'PRIVATE SOURCE INPUT', 'idempotency_key': str(uuid4())})['conversation_id']
        self.office.tick()
        self.native.complete('PRIVATE SOURCE OUTPUT')
        self.office.tick()
        run = self.office.db.execute('SELECT id FROM office_runs WHERE conversation=?', (source,)).fetchone()['id']
        task = self.create(conversation_id=source, result_id=run, status='completed', outcome='Explicitly shared summary')
        shared = self.direct(USER_B, 'get', work_id=task['id'])['item']
        self.assertEqual(shared['outcome'], 'Explicitly shared summary')
        self.assertTrue(shared['source_private'])
        self.assertIsNone(shared['conversation_id'])
        self.assertIsNone(shared['result_id'])
        self.assertNotIn('PRIVATE SOURCE', json.dumps(shared))
        edited = self.update(USER_B, shared, title='Team edit')
        self.assertEqual((edited['title'], edited['creator_id']), ('Team edit', USER_A))
        owner = self.direct(USER_A, 'get', work_id=task['id'])['item']
        self.assertEqual((owner['conversation_id'], owner['result_id']), (source, run))
        with self.assertRaises(BrokerError) as error:
            self.office.request('office_get', ORG_A, AGENT_A, actor_id=USER_B, conversation_id=source)
        self.assertEqual(error.exception.code, 'not_found')
        with self.assertRaises(BrokerError):
            self.create(USER_B, conversation_id=source, result_id=run)
        # A teammate's own private source can replace the existing one explicitly.
        own = self.office.request('office_create', ORG_A, AGENT_A, actor_id=USER_B,
            body={'kind': 'chat', 'profile_ids': ['default'], 'message': 'Another source', 'idempotency_key': str(uuid4())})['conversation_id']
        current = self.update(USER_B, edited, conversation_id=own, result_id=None, status='todo')
        self.assertEqual(current['conversation_id'], own)
        after = self.update(USER_A, self.direct(USER_A, 'get', work_id=task['id'])['item'], priority='high')
        self.assertIsNone(after['conversation_id'])

    def test_legacy_rows_documents_and_links_share_after_additive_restart_without_rewriting_creators(self):
        project = self.direct(USER_A, 'projects_create', body={'name': 'Legacy project', 'idempotency_key': str(uuid4())})['item']
        task = self.create(project_id=project['id'], document=DOC)
        child = self.create(USER_B, parent_id=task['id'])
        # Simulate a database written before sharing/audit support existed.
        self.office.db.execute('DROP TABLE office_work_audit')
        self.office.db.execute('DROP INDEX office_work_shared')
        self.office.db.execute('DROP INDEX office_work_catalog_shared')
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=self.native)
        before = self.direct(USER_B, 'get', work_id=task['id'])['item']
        self.assertEqual((before['creator_id'], before['document'], before['project_id']), (USER_A, DOC, project['id']))
        self.assertEqual(self.direct(USER_A, 'get', work_id=child['id'])['item']['parent_id'], task['id'])
        after = self.update(USER_B, before, priority='high')
        self.assertEqual((after['creator_id'], after['revision']), (USER_A, 2))
        self.assertEqual(len(self.office.db.execute('PRAGMA table_info(office_work_items)').fetchall()), 15)
        self.assertEqual(self.office.db.execute('SELECT actor FROM office_work_items WHERE id=?', (task['id'],)).fetchone()[0], USER_A)

    def test_execution_approval_identity_survives_teammate_access_restart_and_cancellation(self):
        task = self.create(assignee_profile_id='writer', document=DOC)
        # A new approval belongs to the operator who actually issued it, not to the task creator.
        body = {'action': 'run_now', 'expected_revision': task['revision'], 'idempotency_key': str(uuid4())}
        approved = self.direct(USER_B, 'execute', work_id=task['id'], body=body)['item']
        self.assertEqual(approved['execution']['approved_by'], USER_B)
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=self.native)
        self.office.tick()
        owner_view = self.direct(USER_A, 'get', work_id=task['id'])['item']
        operator_view = self.direct(USER_B, 'get', work_id=task['id'])['item']
        self.assertEqual(owner_view['execution']['profile_id'], 'writer')
        self.assertIsNone(owner_view['execution']['conversation_id'])
        self.assertIsNone(owner_view['execution']['run_id'])
        self.assertIsNone(owner_view['execution']['evidence']['run_id'])
        self.assertTrue(operator_view['execution']['conversation_id'])
        conv = self.office.db.execute('SELECT actor,profiles FROM office_conversations WHERE id=?', (operator_view['execution']['conversation_id'],)).fetchone()
        self.assertEqual((conv['actor'], json.loads(conv['profiles'])), (USER_B, ['writer']))
        # Cross-member cancellation is explicitly authorized work management; native control retains the original actor.
        with patch.object(self.office, 'control', wraps=self.office.control) as control:
            cancelled = self.direct(USER_A, 'execute', work_id=task['id'], body={'action': 'cancel', 'expected_revision': owner_view['revision'], 'idempotency_key': str(uuid4())})['item']
            self.assertEqual(control.call_args.args[0], (ORG_A, AGENT_A, USER_B))
        self.assertTrue(cancelled['execution']['cancel_requested'])
        persisted = self.office.db.execute('SELECT actor FROM office_work_executions WHERE work_id=?', (task['id'],)).fetchone()
        self.assertEqual(persisted['actor'], USER_B)
        audits = self.office.db.execute("SELECT actor,action FROM office_work_audit WHERE entity_id=? AND kind='execution' ORDER BY revision", (task['id'],)).fetchall()
        self.assertEqual([tuple(row) for row in audits], [(USER_B, 'run_now'), (USER_A, 'cancel')])
        submissions = [call for call in self.native.calls if call[1] == 'POST' and call[2] is None]
        self.assertEqual(len(submissions), 1)

    def test_existing_approval_keeps_original_actor_when_another_member_reschedules_pending_work(self):
        task = self.create(assignee_profile_id='writer')
        when = '2099-01-01T12:00:00+00:00'
        body = {'action': 'schedule', 'expected_revision': 1, 'idempotency_key': str(uuid4()), 'execute_at': when, 'timezone': 'UTC'}
        first = self.direct(USER_A, 'execute', work_id=task['id'], body=body)['item']
        second = self.direct(USER_B, 'execute', work_id=task['id'], body={**body, 'expected_revision': first['revision'], 'idempotency_key': str(uuid4())})['item']
        old, new = self.office.db.execute('SELECT actor,state FROM office_work_executions WHERE work_id=? ORDER BY schedule_revision', (task['id'],)).fetchall()
        self.assertEqual(tuple(old), (USER_A, 'superseded'))
        self.assertEqual(tuple(new), (USER_B, 'pending'))
        self.assertEqual(second['execution']['approved_by'], USER_B)

    def test_legacy_aggregate_over_creation_quota_is_fully_pageable_and_catalog_edits_can_reduce_excess(self):
        # Named legacy inserts remain compatible; sharing does not truncate old records at the creation quota.
        rows = [(str(uuid4()), ORG_A, AGENT_A, USER_A if index < 350 else USER_B,
                 'Legacy ' + str(index), '', None, 'todo', None, None, None, '', 1, float(index), float(index))
                for index in range(701)]
        self.office.db.executemany('INSERT INTO office_work_items VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)', rows)
        seen, offset = set(), 0
        while True:
            response = self.client.get(
                f'/api/agents/{AGENT_A}/work?organization_id={ORG_A}&offset={offset}',
                headers={'X-Doers-Client': 'panel', 'Authorization': 'Bearer operator'})
            self.assertEqual(response.status_code, 200, response.text)
            snapshot = response.json()
            seen.update(row['id'] for row in snapshot['work_items'])
            self.assertTrue(all(row['assignee_user_id'] == row['creator_id'] for row in snapshot['work_items']))
            if not snapshot['has_more']:
                break
            offset = snapshot['next_offset']
        self.assertEqual(len(seen), 701)
        with self.assertRaises(BrokerError) as error:
            self.create()
        self.assertEqual(error.exception.code, 'office_work_limit')
        catalog = []
        for index in range(70):
            data = json.dumps({'name': 'Legacy project ' + str(index), 'description': 'x' * 7900, 'status': 'active', 'due_at': None})
            catalog.append((str(uuid4()), ORG_A, AGENT_A, USER_A if index < 35 else USER_B, 'projects', data, 1, float(index), float(index)))
        self.office.db.executemany('INSERT INTO office_work_catalog VALUES(?,?,?,?,?,?,?,?,?)', catalog)
        item = catalog[0][0]
        changed = self.direct(USER_B, 'projects_update', entity_id=item, body={
            'description': 'x' * 7800, 'expected_revision': 1, 'idempotency_key': str(uuid4())})['item']
        self.assertEqual(changed['revision'], 2)
        with self.assertRaises(BrokerError) as error:
            self.direct(USER_B, 'projects_update', entity_id=item, body={
                'description': 'x' * 7900, 'expected_revision': 2, 'idempotency_key': str(uuid4())})
        self.assertEqual(error.exception.code, 'office_work_limit')

    def test_teammate_receives_only_safe_execution_error_codes(self):
        task = self.create(assignee_profile_id='writer')
        self.direct(USER_A, 'execute', work_id=task['id'], body={'action': 'run_now', 'expected_revision': 1, 'idempotency_key': str(uuid4())})
        self.office.db.execute("UPDATE office_work_executions SET error='PRIVATE ERROR DETAILS' WHERE work_id=?", (task['id'],))
        shared = self.direct(USER_B, 'get', work_id=task['id'])['item']
        self.assertEqual(shared['execution']['error'], 'work_execution_failed')
        self.assertNotIn('PRIVATE ERROR', json.dumps(shared))
        own = self.direct(USER_A, 'get', work_id=task['id'])['item']
        self.assertEqual(own['execution']['error'], 'PRIVATE ERROR DETAILS')

    def test_large_legacy_catalogs_page_through_real_private_broker_without_oversized_responses(self):
        rows, expected = [], {}
        for kind, count in [('projects', 50), ('properties', 50), ('views', 40)]:
            ids = set()
            for person in range(6):
                actor, actor_bytes = str(uuid4()), 0
                for index in range(count):
                    data = {'name': kind + str(person) + '-' + str(index)}
                    if kind == 'projects':
                        data.update(description='x' * 8000, status='active', due_at=None)
                    elif kind == 'properties':
                        data.update(type='multi_select', options=[str(i).zfill(3) + 'x' * 157 for i in range(50)])
                    else:
                        data.update(layout='table', config={'filters': [{'field': 'title', 'operator': 'equals', 'value': 'x' * 1800} for _ in range(6)]})
                    self.office.work_registry.validate_catalog((ORG_A, AGENT_A, actor), kind, data)
                    encoded, entity = json.dumps(data), str(uuid4())
                    actor_bytes += len(encoded.encode())
                    rows.append((entity, ORG_A, AGENT_A, actor, kind, encoded, 1, float(person * count + index), float(person * count + index)))
                    ids.add(entity)
                self.assertLess(actor_bytes, 500000, 'each original private catalog was below its creation budget')
            expected[kind] = ids
        self.office.db.executemany('INSERT INTO office_work_catalog VALUES(?,?,?,?,?,?,?,?,?)', rows)
        self.assertGreater(sum(len(row[5].encode()) for row in rows if row[4] == 'projects'), 2 * 1024 * 1024)
        socket_path = '/tmp/doers-work-' + uuid4().hex + '.sock'
        process = multiprocessing.get_context('spawn').Process(target=serve,
            args=(SharedCatalogSocketBroker(self.config, self.path), socket_path, os.getuid()), daemon=True)
        process.start()
        try:
            # Python 3.14 forkserver/spawn imports the full app in this fixture.
            # Readiness is independent of the RPC deadline and host CPU budget.
            deadline = time.monotonic() + 15
            while not os.path.exists(socket_path):
                if not process.is_alive():
                    self.fail(f"Fixture broker exited before readiness: {process.exitcode}")
                if time.monotonic() >= deadline:
                    self.fail("Fixture broker did not create its socket within 15 seconds")
                time.sleep(.01)
            transport = OperationClient(socket_path)
            snapshot = transport.request('office_work_list', ORG_A, AGENT_A, actor_id=USER_B)
            self.assertLess(len(json.dumps(snapshot, ensure_ascii=True).encode()), 1500000)
            for kind, field in [('projects', 'projects'), ('properties', 'property_definitions'), ('views', 'views')]:
                seen = {item['id'] for item in snapshot[field]}
                pagination = snapshot['catalog_pagination'][kind]
                self.assertTrue(pagination['has_more'])
                while pagination['has_more']:
                    offset = pagination['next_offset']
                    page = transport.request('office_work_' + kind + '_list', ORG_A, AGENT_A,
                        actor_id=USER_B, limit=100, offset=offset)
                    self.assertNotIn('work_items', page)
                    self.assertLess(len(json.dumps(page, ensure_ascii=True).encode()), 250000)
                    self.assertFalse(seen.intersection(item['id'] for item in page[field]))
                    seen.update(item['id'] for item in page[field])
                    if page['has_more']:
                        self.assertGreater(page['next_offset'], offset)
                    pagination = page
                self.assertEqual(seen, expected[kind])
            denied = self.client.get(f'/api/agents/{AGENT_A}/work/projects?organization_id={ORG_A}&offset=100',
                headers={'X-Doers-Client': 'panel', 'Authorization': 'Bearer foreign'})
            self.assertEqual(denied.status_code, 404)
            for options in ({'offset': -1}, {'offset': True}, {'limit': 101}, {'q': 'unsupported'}):
                with self.assertRaises(BrokerError) as error:
                    transport.request('office_work_projects_list', ORG_A, AGENT_A, actor_id=USER_B, **options)
                self.assertEqual(error.exception.code, 'invalid_change')
        finally:
            process.terminate()
            process.join(timeout=5)
            if os.path.exists(socket_path):
                os.unlink(socket_path)

    def test_catalog_http_pagination_forwards_only_valid_bounded_options_and_preserves_roles(self):
        for token in ('owner', 'operator', 'viewer'):
            for kind, field in [('projects', 'projects'), ('properties', 'property_definitions'), ('views', 'views')]:
                response = self.client.get(f'/api/agents/{AGENT_A}/work/{kind}?organization_id={ORG_A}&limit=1&offset=1',
                    headers={'X-Doers-Client': 'panel', 'Authorization': 'Bearer ' + token})
                self.assertEqual(response.status_code, 200, response.text)
                page = response.json()
                self.assertEqual((page['limit'], page['offset']), (1, 1))
                self.assertIn(field, page)
                self.assertNotIn('work_items', page)
                self.assertEqual(page['capabilities']['update'], token != 'viewer')
        for query in ('offset=-1', 'offset=2147483648', 'limit=0', 'limit=101'):
            response = self.client.get(f'/api/agents/{AGENT_A}/work/projects?organization_id={ORG_A}&{query}',
                headers={'X-Doers-Client': 'panel', 'Authorization': 'Bearer operator'})
            self.assertEqual(response.status_code, 422)
