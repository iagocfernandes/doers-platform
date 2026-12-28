"""Cards of tasks, pages and databases: always current, and closed to who may not see the item."""
import json
import unittest
from unittest.mock import patch
from uuid import uuid4

from backend import test_office_work as fixtures, test_office_workspace_pages as page_fixtures
from backend.office_work_cards import without_links
from backend.test_platform import AGENT_A, ORG_A, USER_A


class WorkCardsTests(unittest.TestCase):
    setUp = fixtures.OfficeWorkTests.setUp
    tearDown = fixtures.OfficeWorkTests.tearDown
    error = fixtures.OfficeWorkTests.error

    def call(self, operation, actor=None, **kwargs):
        return self.office.request('office_work_' + operation, self.org, self.agent, actor_id=actor or self.actor, **kwargs)

    def make(self, operation, body, **scope):
        return self.call(operation, body={'idempotency_key': str(uuid4())} | body, **scope)['item']

    def cards(self, *refs, actor=None):
        return self.call('cards_get', actor=actor, refs=[f"{kind}:{item['id']}" for kind, item in refs])['cards']

    def test_a_task_card_follows_the_task(self):
        project = self.make('projects_create', {'name': 'Evento'})
        task = self.make('create', {'title': 'Enviar proposta', 'due_at': '2026-12-30', 'project_id': project['id']})
        card = self.cards(('task', task))[0]
        self.assertEqual((card['title'], card['status'], card['project'], card['assignee_user_id'], card['needs_outcome'], card['running']),
                         ('Enviar proposta', 'todo', 'Evento', self.actor, True, False))
        self.make('update', {'title': 'Proposta enviada', 'status': 'completed', 'outcome': 'Enviada.', 'expected_revision': 1}, work_id=task['id'])
        card = self.cards(('task', task), ('task', task), actor=self.other_actor)
        self.assertEqual([(c['title'], c['status'], c['revision'], c['needs_outcome']) for c in card], [('Proposta enviada', 'completed', 2, False)])
        # What was written in the task is not part of the card.
        self.assertFalse({'outcome', 'description', 'conversation_id'} & set(card[0]))

    def test_a_restricted_item_says_nothing_but_that(self):
        access = {'readers': [self.actor], 'editors': [self.actor]}
        page = self.make('workspace_pages_create', {'title': 'Salários', 'access': access})
        child = self.make('workspace_pages_create', {'title': 'Dezembro', 'parent_id': page['id']})
        base = self.make('workspace_databases_create', {'name': 'Folha', 'access': access})
        record = self.make('workspace_databases_record_create', {'title': 'Ana'}, database_id=base['id'])
        refs = [('page', page), ('page', child), ('database', base), ('page', record)]
        self.assertEqual([(c['title'], c['restricted']) for c in self.cards(*refs)],
                         [('Salários', True), ('Dezembro', True), ('Folha', True), ('Ana', True)])
        self.assertEqual(self.cards(*refs, actor=self.other_actor),
                         [{'kind': kind, 'id': item['id'], 'unavailable': 'restricted'} for kind, item in refs])
        for kind in ('page', 'database'):
            self.assertEqual(self.call('cards_find', actor=self.other_actor, kind=kind, q='')['cards'], [])

    def test_an_item_of_another_place_is_only_missing(self):
        page = self.make('workspace_pages_create', {'title': 'Daqui'})
        task = self.make('create', {'title': 'Daqui'})
        elsewhere = str(uuid4())
        self.office.db.execute('UPDATE office_workspace_pages SET organization=?', (elsewhere,))
        self.office.db.execute('UPDATE office_work_items SET organization=?', (elsewhere,))
        gone = {'id': str(uuid4())}
        self.assertEqual({c['unavailable'] for c in self.cards(('page', page), ('task', task), ('page', gone), ('database', gone))}, {'missing'})

    def test_a_page_shows_where_it_is_as_far_as_the_person_sees(self):
        area = self.make('workspace_pages_create', {'title': 'Áreas'})
        event = self.make('workspace_pages_create', {'title': 'Eventos', 'parent_id': area['id']})
        guide = self.make('workspace_pages_create', {'title': 'Guia', 'parent_id': event['id'], 'appearance': {'emoji': '📘'}})
        card = self.cards(('page', guide))[0]
        self.assertEqual((card['path'], card['emoji']), (['Áreas', 'Eventos'], '📘'))
        self.office.db.execute("INSERT INTO office_workspace_access VALUES('page',?,?,?)", (area['id'], json.dumps([self.actor]), json.dumps([self.actor])))
        self.assertEqual(self.cards(('page', guide), actor=self.other_actor)[0]['path'], ['Eventos'])

    def test_a_database_shows_its_first_records_that_the_person_sees(self):
        status, date = ({'id': str(uuid4()), 'name': name, 'type': kind, 'options': options}
                        for name, kind, options in (('Situação', 'select', ['Ideia', 'Confirmado']), ('Data', 'date', [])))
        both = {'readers': [self.actor, self.other_actor], 'editors': [self.actor]}
        base = self.make('workspace_databases_create', {'name': 'Eventos 2027', 'properties': [status, date], 'access': both})
        closed = {'readers': [self.actor], 'editors': [self.actor]}
        self.make('workspace_databases_record_create', {'title': 'Reservado', 'access': closed}, database_id=base['id'])
        for name in 'ABCD':
            self.make('workspace_databases_record_create', {'title': name, 'values': {status['id']: 'Ideia'}}, database_id=base['id'])
        self.assertEqual(self.cards(('database', base))[0]['total'], 5)
        card = self.cards(('database', base), actor=self.other_actor)[0]
        self.assertEqual((card['title'], card['total'], card['rows']),
                         ('Eventos 2027', 4, [{'title': name, 'status': 'Ideia', 'date': None} for name in 'ABC']))

    def test_search_ignores_accents_and_leaves_closed_tasks_last(self):
        done = self.make('create', {'title': 'Reunião antiga'})
        self.make('update', {'status': 'cancelled', 'expected_revision': 1}, work_id=done['id'])
        self.make('create', {'title': 'Preparar REUNIAO'})
        self.make('create', {'title': 'Outra coisa'})
        self.assertEqual([c['title'] for c in self.call('cards_find', kind='task', q='reunião')['cards']], ['Preparar REUNIAO', 'Reunião antiga'])
        for index in range(21):
            self.make('workspace_databases_create', {'name': f'Base {index}'})
        found = self.call('cards_find', kind='database', q='base')
        self.assertEqual((len(found['cards']), found['has_more']), (20, True))

    def test_the_address_of_an_item_does_not_name_a_conversation(self):
        link = f'https://doers.test/#work/tasks/{uuid4()}'
        self.assertEqual(without_links(f'Veja isto\n{link}\nhoje'), 'Veja isto hoje')
        self.assertEqual(without_links('Leia https://docs.google.com/document/d/abc/edit antes'), 'Leia antes')
        self.assertEqual(without_links(link), '')
        for text in ('Duas\nlinhas', 'Abra https://exemplo.test/#work/outra'):
            self.assertEqual(without_links(text), text)

    def test_only_known_references_are_accepted(self):
        one = str(uuid4())
        for refs in ([], 'task:' + one, [1], ['task'], ['conversation:' + one], ['get:' + one], ['task:' + one.upper().replace('-', '')],
                     ['task:' + str(uuid4()) for _ in range(41)]):
            with self.subTest(refs=str(refs)[:40]):
                self.error('invalid_change', self.call, 'cards_get', refs=refs)
        self.error('invalid_change', self.call, 'cards_find', kind='exists', q='')
        self.error('invalid_change', self.call, 'cards_find', kind='task', q='a' * 161)


class WorkCardsApiTests(unittest.TestCase):
    headers = page_fixtures.WorkspacePagesApiTests.headers
    setUp = page_fixtures.WorkspacePagesApiTests.setUp
    tearDown = page_fixtures.WorkspacePagesApiTests.tearDown
    upstream = page_fixtures.WorkspacePagesApiTests.upstream

    def get(self, suffix, token=None):
        return self.client.get(f'/api/agents/{AGENT_A}/work/cards{suffix}&organization_id={ORG_A}', headers=self.headers(token) if token else self.headers())

    def test_a_viewer_reads_cards_and_names_come_only_when_needed(self):
        colleague = str(uuid4())
        mine, theirs = (self.office.request('office_work_create', ORG_A, AGENT_A, actor_id=actor,
                        body={'title': title, 'idempotency_key': str(uuid4())})['item'] for actor, title in ((USER_A, 'Minha'), (colleague, 'Dela')))
        with patch.object(self.gateway, 'work_members', return_value=[{'id': colleague, 'name': 'Marina', 'role': 'operator'}]) as members:
            alone = self.get(f"?ref=task:{mine['id']}")
            self.assertEqual((alone.status_code, members.call_count), (200, 0))
            both = self.get(f"?ref=task:{mine['id']}&ref=task:{theirs['id']}").json()
        self.assertEqual([(c['title'], c.get('assignee_name')) for c in both['cards']], [('Minha', None), ('Dela', 'Marina')])
        self.assertEqual((both['viewer_id'], both['capabilities']['update']), (USER_A, False))
        self.assertEqual([c['title'] for c in self.get('/search?kind=task&q=min').json()['cards']], ['Minha'])

    def test_outside_the_organization_or_malformed_is_refused(self):
        self.assertEqual(self.get(f'?ref=task:{uuid4()}', 'token-b').status_code, 404)
        self.assertEqual(self.get('?ref=nada').status_code, 400)
        self.assertIn(self.get('?x=1').status_code, (400, 422))
        self.revoked = True
        self.assertEqual(self.get(f'?ref=task:{uuid4()}').status_code, 404)


if __name__ == '__main__':
    unittest.main()
