import json
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from backend.office_actions import OfficeActions
from backend.operations import BrokerError


class NoRuntime:
    def request(self, *args, **kwargs):
        raise AssertionError('Work registry must never invoke native runtime')


class OfficeWorkTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.temp.name) / 'office.sqlite')
        self.org, self.agent, self.actor = [str(uuid4()) for _ in range(3)]
        self.other_org, self.other_agent, self.other_actor = [str(uuid4()) for _ in range(3)]
        self.config = {'bindings': [{'organization_id': org, 'agent_id': agent, 'profiles': ['default', 'writer']}
                                    for org, agent in [(self.org, self.agent), (self.other_org, self.agent), (self.org, self.other_agent)]]}
        self.office = OfficeActions(self.config, self.path, native=NoRuntime())
        self.assertTrue(callable(self.office.work), 'Registry must not shadow the background worker')

    def tearDown(self):
        self.office.db.close()
        self.temp.cleanup()

    def request(self, operation, **kwargs):
        return self.office.request('office_work_' + operation, self.org, self.agent, actor_id=self.actor, **kwargs)

    def create(self, **fields):
        body = {'title': 'Enviar proposta revisada', 'idempotency_key': str(uuid4()), **fields}
        return body, self.request('create', body=body)

    def update(self, item, **fields):
        body = {'expected_revision': item['revision'], 'idempotency_key': str(uuid4()), **fields}
        return body, self.request('update', work_id=item['id'], body=body)

    def error(self, code, callable, *args, **kwargs):
        with self.assertRaises(BrokerError) as caught:
            callable(*args, **kwargs)
        self.assertEqual(caught.exception.code, code)

    def conversation(self, actor=None):
        identifier, now = str(uuid4()), time.time()
        self.office.db.execute('INSERT INTO office_conversations(id,organization,agent,actor,kind,title,profiles,status,created,updated) VALUES(?,?,?,?,?,?,?,?,?,?)',
                              (identifier, self.org, self.agent, actor or self.actor, 'chat', 'Conversa privada', '["default"]', 'completed', now, now))
        return identifier

    def completed_run(self, conversation, status='completed', output='Resultado registrado'):
        identifier, now = str(uuid4()), time.time()
        self.office.db.execute('''INSERT INTO office_runs
            (id,conversation,profile,native_session,input,status,output,created,updated,phase,round)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)''',
            (identifier, conversation, 'default', 'private-native-session', 'prompt', status, output, now, now, 'answer', str(uuid4())))
        return identifier

    def test_human_assignees_are_verified_mutually_exclusive_and_durable(self):
        _, created = self.create()
        legacy = created['item']
        self.assertEqual(legacy['assignee_user_id'], self.actor)
        self.error('invalid_change', self.create, assignee_user_id=self.other_actor)
        self.error('invalid_change', self.create, assignee_user_id='bad')
        self.error('invalid_change', self.create, assignee_user_id=self.other_actor, assignee_user_ids=[self.other_actor])
        body = {'expected_revision': legacy['revision'], 'assignee_user_id': self.other_actor,
                'idempotency_key': str(uuid4())}
        assigned = self.request('update', work_id=legacy['id'], body=body,
                                assignee_user_ids=[self.other_actor])['item']
        self.assertEqual((assigned['assignee_user_id'], assigned['assignee_profile_id'], assigned['creator_id']),
                         (self.other_actor, None, self.actor))
        self.assertEqual(self.request('update', work_id=legacy['id'], body=body,
                                      assignee_user_ids=[self.other_actor])['item']['revision'], 2)
        # A previously valid target needs fresh verification even on idempotent replay.
        self.error('invalid_change', self.request, 'update', work_id=legacy['id'], body=body,
                   assignee_user_ids=[])
        self.error('invalid_change', self.request, 'update', work_id=legacy['id'],
                   body={**body, 'expected_revision': 2, 'assignee_profile_id': 'writer', 'idempotency_key': str(uuid4())},
                   assignee_user_ids=[self.other_actor])
        _, edited = self.update(assigned, title='Keeps human owner', document={'type': 'doc', 'content': [{'type': 'paragraph', 'content': []}]})
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=NoRuntime())
        restored = self.request('get', work_id=legacy['id'])['item']
        self.assertEqual(restored['assignee_user_id'], self.other_actor)
        self.assertEqual(restored['document'], edited['item']['document'])
        self.assertEqual(len(self.office.db.execute('PRAGMA table_info(office_work_items)').fetchall()), 15)
        _, agent = self.update(restored, assignee_profile_id='writer')
        self.assertIsNone(agent['item']['assignee_user_id'])
        _, creator = self.update(agent['item'], assignee_user_id=None)
        self.assertEqual((creator['item']['assignee_user_id'], creator['item']['assignee_profile_id']), (self.actor, None))
        self.error('invalid_change', self.request, 'list', assignee_user_ids=[self.other_actor])

    def test_persistence_manual_create_update_reopen_and_no_runtime(self):
        _, created = self.create(description='Texto humano', assignee_profile_id='writer', due_at='2026-11-15')
        item = created['item']
        self.assertEqual((item['revision'], item['status'], item['description']), (1, 'todo', 'Texto humano'))
        self.assertEqual(item['due_at'], '2026-11-16T02:59:59+00:00')
        self.assertEqual(created['counts']['todo'], 1)
        self.assertEqual(item['reminder_channel'], 'in_app')
        _, changed = self.update(item, status='completed', outcome='Proposta salva para revisão humana')
        self.assertEqual(changed['item']['revision'], 2)
        self.assertFalse(changed['item']['evidence']['external_delivery_verified'])
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=NoRuntime())
        fetched = self.request('get', work_id=item['id'])['item']
        self.assertEqual(fetched['status'], 'completed')
        _, reopened = self.update(fetched, status='todo')
        self.assertEqual(reopened['item']['revision'], 3)
        self.assertEqual(reopened['item']['status'], 'todo')
        self.assertEqual(self.office.db.execute('SELECT COUNT(*) FROM office_runs').fetchone()[0], 0)
        self.assertEqual(self.office.db.execute('SELECT COUNT(*) FROM office_conversations').fetchone()[0], 0)

    def test_replay_returns_fresh_snapshot_digest_conflict_and_stale_revision(self):
        body, data = self.create()
        item = data['item']
        update_body, changed = self.update(item, status='waiting')
        self.create(title='Outra tarefa')
        replay = self.request('create', body=body)
        self.assertEqual(replay['item']['revision'], 2)
        self.assertEqual(replay['counts']['total'], 2)
        replay_update = self.request('update', work_id=item['id'], body=update_body)
        self.assertEqual(replay_update['item']['revision'], 2)
        self.assertEqual(replay_update['counts']['total'], 2)
        self.error('idempotency_conflict', self.request, 'create', body={**body, 'title': 'Outra descrição'})
        self.error('work_revision_conflict', self.request, 'update', work_id=item['id'],
                   body={**update_body, 'idempotency_key': str(uuid4()), 'status': 'todo'})
        self.error('idempotency_conflict', self.request, 'update', work_id=item['id'],
                   body={**update_body, 'status': 'todo'})
        self.assertEqual(self.request('get', work_id=item['id'])['item']['status'], 'waiting')

    def test_org_agent_isolation_shared_members_and_private_source_links(self):
        _, data = self.create()
        identifier = data['work_id']
        for org, agent, actor in [(self.other_org, self.agent, self.actor),
                                  (self.org, self.other_agent, self.actor)]:
            self.assertEqual(self.office.request('office_work_list', org, agent, actor_id=actor)['work_items'], [])
            for op, kwargs in [('office_work_get', {'work_id': identifier}),
                               ('office_work_update', {'work_id': identifier, 'body': {'expected_revision': 1, 'title': 'Forjado', 'idempotency_key': str(uuid4())}})]:
                self.error('not_found', self.office.request, op, org, agent, actor_id=actor, **kwargs)
        shared = self.office.request('office_work_get', self.org, self.agent, actor_id=self.other_actor, work_id=identifier)['item']
        self.assertEqual(shared['creator_id'], self.actor)
        edited = self.office.request('office_work_update', self.org, self.agent, actor_id=self.other_actor,
            work_id=identifier, body={'expected_revision': 1, 'title': 'Equipe', 'idempotency_key': str(uuid4())})['item']
        self.assertEqual((edited['title'], edited['creator_id']), ('Equipe', self.actor))
        foreign = self.conversation(self.other_actor)
        self.error('not_found', self.create, conversation_id=foreign)
        self.error('invalid_change', self.create, assignee_profile_id='foreign-profile')
        self.error('invalid_change', self.create, actor=self.other_actor)

    def test_validated_conversation_results_and_completion_evidence(self):
        conv, another = self.conversation(), self.conversation()
        result, unrelated = self.completed_run(conv), self.completed_run(another)
        self.error('work_outcome_required', self.create, status='completed')
        self.error('invalid_change', self.create, result_id=result)
        self.error('not_found', self.create, conversation_id=conv, result_id=unrelated)
        self.error('invalid_change', self.create, conversation_id=conv, result_id=self.completed_run(conv, status='running'))
        self.error('invalid_change', self.create, conversation_id=conv, result_id=self.completed_run(conv, output='  '))
        _, data = self.create(conversation_id=conv, result_id=result, status='completed')
        item = data['item']
        self.assertEqual(item['evidence'], {'kind': 'completed_run', 'external_delivery_verified': False})
        self.assertNotIn('output', json.dumps(data))
        self.assertNotIn('private-native-session', json.dumps(data))
        self.error('not_found', self.update, item, conversation_id=another)
        self.error('work_outcome_required', self.update, item, result_id=None)
        _, detached = self.update(item, conversation_id=None, result_id=None, outcome='Conclusão confirmada por mim')
        self.assertEqual(detached['item']['evidence']['kind'], 'user_recorded')

    def test_strict_inputs_filters_counts_and_in_app_only(self):
        for values in [{'title': ''}, {'title': 'x' * 161}, {'description': 'x' * 8001}, {'outcome': 'x' * 8001},
                       {'status': 'running'}, {'status': []}, {'due_at': '2026-99-01'}, {'due_at': '2026-11-15T12:00:00'},
                       {'due_at': False}, {'conversation_id': 'bad'}, {'result_id': 'bad'}, {'assignee_profile_id': []},
                       {'revision': 9}, {'idempotency_key': 'bad'}]:
            self.error('invalid_change', self.create, **values)
        _, data = self.create(title='Ligação comercial', status='waiting', due_at='2000-01-01T12:00:00Z')
        self.create(title='Documento pronto', status='completed', outcome='Arquivo disponível')
        result = self.request('list', status='waiting', q='COMERCIAL', limit=1)
        self.assertEqual(len(result['work_items']), 1)
        self.assertEqual(result['counts']['total'], 2)
        self.assertEqual(result['counts']['attention'], 1)
        self.assertEqual(result['counts']['overdue'], 1)
        self.assertFalse(result['reminders']['external_notifications'])
        self.assertEqual(result['reminders']['channel'], 'in_app')
        for kwargs in [{'limit': True}, {'limit': 101}, {'q': 'x' * 161}, {'status': []}, {'unknown': 'x'}]:
            self.error('invalid_change', self.request, 'list', **kwargs)
        self.error('invalid_change', self.request, 'update', work_id=data['work_id'],
                   body={'expected_revision': True, 'idempotency_key': str(uuid4()), 'title': 'A'})
        self.error('invalid_change', self.request, 'update', work_id=data['work_id'],
                   body={'expected_revision': 1, 'idempotency_key': str(uuid4())})

    def test_additive_schema_preserves_named_inserts_and_scope_key_reuse(self):
        conversation = self.conversation()
        self.assertTrue(conversation)
        body, data = self.create()
        foreign = self.office.request('office_work_create', self.org, self.agent, actor_id=self.other_actor, body=body)
        self.assertNotEqual(data['work_id'], foreign['work_id'])
        # Creating a Work item does not modify old conversation requests or runs.
        self.assertEqual(self.office.db.execute('SELECT COUNT(*) FROM office_requests').fetchone()[0], 0)
        self.assertEqual(len(self.office.db.execute('PRAGMA table_info(office_conversations)').fetchall()), 11)

    def test_due_today_uses_sao_paulo_date_across_utc_midnight(self):
        self.create(due_at='2026-11-14T23:30:00-03:00')
        # UTC November 15 is still November 14 for the people using this registry.
        with patch('backend.office_work.datetime', wraps=datetime) as clock:
            clock.now.return_value = datetime(2026, 11, 15, 1, 0, tzinfo=timezone.utc)
            snapshot = self.request('list')
        self.assertEqual(snapshot['counts']['due_today'], 1)
        self.assertEqual(snapshot['counts']['overdue'], 0)
        self.assertEqual(snapshot['timezone'], 'America/Sao_Paulo')


if __name__ == '__main__':
    unittest.main()
