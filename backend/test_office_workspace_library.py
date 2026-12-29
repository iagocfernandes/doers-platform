"""Home, favorites, order, trash, copies, who sees each item and search of the workspace."""
import base64
import hashlib
import json
import unittest
from unittest.mock import patch
from uuid import uuid4

from backend import test_office_work as fixtures, test_office_workspace_pages as pages_fixtures
from backend.office_actions import OfficeActions
from backend.office_work_reading import EVERYONE
from backend.office_workspace_access import WorkspaceAccess
from backend.office_workspace_library import snippet
from backend.office_workspace_pages import MAX_PARENT_DEPTH
from backend.test_platform import AGENT_A, ORG_A, USER_A

PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aV1cAAAAASUVORK5CYII=')


def doc(*blocks):
    return {'type': 'doc', 'content': [*blocks] or [{'type': 'paragraph'}]}


def words(value, href=None):
    marks = {'marks': [{'type': 'link', 'attrs': {'href': href}}]} if href else {}
    return {'type': 'paragraph', 'content': [{'type': 'text', 'text': value} | marks]}


def page_link(page_id):
    return {'type': 'workspacePageLink', 'attrs': {'pageId': page_id}}


def view_block(view_id, **config):
    return {'type': 'linkedWorkView', 'attrs': {'viewId': view_id} | ({'config': config} if config else {})}


class LibraryCase(unittest.TestCase):
    setUp = fixtures.OfficeWorkTests.setUp
    tearDown = fixtures.OfficeWorkTests.tearDown
    error = fixtures.OfficeWorkTests.error

    def call(self, operation, actor=None, **kwargs):
        return self.office.request('office_work_workspace_' + operation, self.org, self.agent, actor_id=actor or self.actor, **kwargs)

    def library(self, action, actor=None, **body):
        return self.call('library_' + action, actor, body=body)

    def page(self, title, parent=None, *blocks, actor=None, **more):
        body = {'title': title, 'parent_id': parent and parent['id'], 'idempotency_key': str(uuid4())} | more
        return self.call('pages_create', actor, body=body | ({'document': doc(*blocks)} if blocks else {}))['item']

    def change(self, item, actor=None, **fields):
        return self.call('pages_update', actor, page_id=item['id'], body={
            'expected_revision': item['revision'], 'idempotency_key': str(uuid4())} | fields)['item']

    def read(self, item, actor=None):
        return self.call('pages_get', actor, page_id=item['id'])['item']

    def base(self, name='Base', properties=(), **more):
        return self.call('databases_create', body={'name': name, 'properties': list(properties), 'idempotency_key': str(uuid4())} | more)['item']

    def record(self, base, title, actor=None, **more):
        return self.call('databases_record_create', actor, database_id=base['id'], body={'title': title, 'idempotency_key': str(uuid4())} | more)['item']

    def view(self, base, name='Quadro', **more):
        return self.call('databases_view_create', database_id=base['id'], body={'name': name, 'idempotency_key': str(uuid4())} | more)['item']

    def rows(self, page, position=0, actor=None):
        block = self.read(page, actor)['document']['content'][position]['attrs']['blockId']
        return [row['title'] for row in self.call('pages_block_rows', actor, page_id=page['id'], block_id=block)['rows']]

    def titles(self, actor=None):
        return [page['title'] for page in self.call('pages_list', actor)['pages']]

    def only(self, *people, editors=None):
        return {'readers': [*people], 'editors': [*(editors or people)]}

    def image(self, page):
        files = lambda action, **more: self.office.request('office_workspace_' + action, self.org, self.agent, actor_id=self.actor, page_id=page['id'], **more)  # noqa: E731
        file_id = files('files_begin', body={'filename': 'capa.png', 'mime_type': 'image/png', 'size_bytes': len(PNG),
                                             'sha256': hashlib.sha256(PNG).hexdigest(), 'idempotency_key': str(uuid4())})['file']['id']
        files('file_chunk', file_id=file_id, body={'offset': 0, 'data_base64': base64.b64encode(PNG).decode()})
        files('file_complete', file_id=file_id, body={})
        return file_id


class HomeTests(LibraryCase):
    def test_a_company_without_a_home_gets_one_empty_page_with_its_name(self):
        self.page('Outra página')
        self.assertIsNone(self.call('pages_list')['home_id'])
        home = self.library('home', name='Empresa Fictícia')['item']
        self.assertEqual((home['title'], home['parent_id']), ('Empresa Fictícia', None))
        self.assertEqual(self.library('home', self.other_actor, name='Empresa Fictícia')['item']['id'], home['id'])
        self.assertEqual(self.call('pages_list', self.other_actor)['home_id'], home['id'])
        self.assertEqual(self.titles().count('Empresa Fictícia'), 1)

    def test_a_page_that_already_carries_the_name_becomes_the_home(self):
        self.page('empresa fictícia', access=self.only(self.actor))
        self.page('Empresa Fictícia e parceiros')
        imported = self.page('Empresa Ficticia Workspace')
        self.assertEqual(self.library('home', name='Empresa Fictícia')['item']['id'], imported['id'])

    def test_another_home_can_be_chosen_only_among_pages_everyone_sees(self):
        first, second = self.library('home', name='Empresa')['item'], self.page('Painel central')
        closed = self.page('Fechada', access=self.only(self.actor))
        self.error('workspace_home_shared', self.library, 'home', page_id=closed['id'])
        self.library('home', page_id=second['id'])
        self.assertEqual(self.call('pages_list')['home_id'], second['id'])
        self.error('workspace_home_shared', self.library, 'share', kind='page', id=second['id'], access=self.only(self.actor))
        self.error('workspace_home_required', self.library, 'trash', kind='page', id=second['id'])
        self.library('trash', kind='page', id=first['id'])
        self.error('invalid_change', self.library, 'home', name='Empresa', page_id=second['id'])

    def test_each_company_has_its_own(self):
        self.library('home', name='Empresa')
        other = self.office.request('office_work_workspace_library_home', self.other_org, self.agent, actor_id=self.actor, body={'name': 'Outra'})['item']
        self.assertEqual(self.titles(), ['Empresa'])
        self.error('not_found', self.library, 'home', page_id=other['id'])


class OrderTests(LibraryCase):
    def test_pages_and_bases_keep_the_order_people_give(self):
        one, two, three = (self.page(name) for name in ('Um', 'Dois', 'Três'))
        self.library('arrange', scope='pages', id=three['id'], before=one['id'])
        self.assertEqual(self.titles(self.other_actor), ['Três', 'Um', 'Dois'])
        self.library('arrange', scope='pages', id=three['id'], after=one['id'])
        self.assertEqual(self.titles(), ['Um', 'Três', 'Dois'])
        self.library('arrange', scope='pages', id=one['id'], before=None)
        self.assertEqual(self.titles(), ['Três', 'Dois', 'Um'])
        self.page('Nova')
        self.assertEqual(self.titles()[-1], 'Nova')
        children = [self.page(name, two) for name in ('A', 'B')]
        self.library('arrange', scope=two['id'], id=children[1]['id'], before=children[0]['id'])
        inside = lambda: [page['title'] for page in self.call('pages_list')['pages'] if page['parent_id'] == two['id']]
        self.assertEqual(inside(), ['B', 'A'])
        bases = [self.base(name) for name in ('Primeira', 'Segunda')]
        self.library('arrange', scope='databases', id=bases[1]['id'], before=bases[0]['id'])
        self.assertEqual([base['name'] for base in self.call('databases_list')['databases']], ['Segunda', 'Primeira'])
        self.error('not_found', self.library, 'arrange', scope='pages', id=children[0]['id'], before=None)
        self.error('not_found', self.library, 'arrange', scope='pages', id=one['id'], before=children[0]['id'])
        for body in ({'scope': 'pages', 'id': one['id']}, {'scope': 'pages', 'id': one['id'], 'after': None}, {'scope': 'x', 'id': one['id'], 'before': None}):
            self.error('invalid_change', self.library, 'arrange', **body)

    def test_until_somebody_arranges_them_pages_follow_the_text_above(self):
        link = lambda page: {'type': 'workspacePageLink', 'attrs': {'pageId': page['id']}}
        for parent in (self.page('Guia'), self.record(self.base('Clientes'), 'Aurora')):
            with self.subTest(parent=parent['title']):
                children = [self.page(name, parent) for name in ('A', 'B', 'C', 'D')]
                inside = lambda: [page['title'] for page in self.call('pages_list')['pages'] if page['parent_id'] == parent['id']]
                self.assertEqual(inside(), ['A', 'B', 'C', 'D'])
                parent = self.change(parent, document=doc(link(children[3]), link(children[1]), link(children[3])))
                self.assertEqual(inside(), ['D', 'B', 'A', 'C'])
                self.library('arrange', scope=parent['id'], id=children[0]['id'], before=children[1]['id'])
                self.assertEqual(inside(), ['D', 'A', 'B', 'C'])
                self.change(parent, document=doc(link(children[2]), link(children[1])))
                self.assertEqual(inside(), ['D', 'A', 'B', 'C'])

    def test_each_view_has_its_order_and_a_rule_still_wins(self):
        base = self.base(properties=[{'name': 'Ordem', 'type': 'number'}])
        prop = base['properties'][0]['id']
        records = [self.record(base, name, values={prop: value}) for name, value in (('A', 1), ('B', 1), ('C', 0))]
        board, sorted_view = self.view(base), self.view(base, 'Por número', config={'sort': [{'field': prop, 'direction': 'asc'}]})
        page = self.page('Com visões', None, view_block(board['id']), view_block(sorted_view['id']))
        self.assertEqual((self.rows(page), self.rows(page, 1)), (['A', 'B', 'C'], ['C', 'A', 'B']))
        self.library('arrange', scope=board['id'], id=records[2]['id'], before=records[0]['id'])
        self.assertEqual((self.rows(page), self.rows(page, 1)), (['C', 'A', 'B'], ['C', 'A', 'B']))
        self.library('arrange', scope=sorted_view['id'], id=records[1]['id'], before=records[0]['id'])
        self.assertEqual((self.rows(page), self.rows(page, 1)), (['C', 'A', 'B'], ['C', 'B', 'A']))
        listed = lambda **options: [row['title'] for row in self.call('databases_record_list', database_id=base['id'], **options)['rows']]  # noqa: E731
        self.assertEqual((listed(view_id=board['id']), listed(view_id=board['id'], limit=2, offset=1)), (['C', 'A', 'B'], ['A', 'B']))
        self.assertEqual(listed(), ['A', 'B', 'C'])
        self.error('not_found', listed, view_id=base['id'])
        self.library('arrange', scope=base['id'], id=records[1]['id'], before=records[0]['id'])
        self.assertEqual(self.rows(page), ['C', 'A', 'B'])

    def test_a_view_keeps_the_width_of_its_columns(self):
        base = self.base(properties=[{'name': 'Dono', 'type': 'text'}])
        prop = base['properties'][0]
        widths = {'title': 320, prop['id']: 120}
        view = self.view(base, config={'column_widths': widths})
        self.assertEqual(view['config']['column_widths'], widths)
        page = self.page('Painel', None, view_block(view['id'], column_widths={'title': 200}))
        block = self.read(page)['document']['content'][0]['attrs']['blockId']
        self.assertEqual(self.call('pages_block_rows', page_id=page['id'], block_id=block)['view']['config']['column_widths'], {'title': 200})
        self.call('databases_update', database_id=base['id'], body={'properties': [], 'expected_revision': 1, 'idempotency_key': str(uuid4())})
        self.assertEqual(self.office.workspace_databases.view((self.org, self.agent, self.actor), view['id'])['config']['column_widths'], widths)
        self.assertEqual(self.view(base, config={'column_widths': widths})['config']['column_widths'], {'title': 320})
        for wrong in ({'title': 10}, {'title': 1300}, {'title': '100'}, [100]):
            self.error('invalid_change', self.view, base, config={'column_widths': wrong})

    def test_favorites_belong_to_each_person_and_follow_the_item(self):
        page, base = self.page('Guia', appearance={'emoji': '📘'}), self.base('Clientes')
        record = self.record(base, 'Cliente fictício')
        for kind, item in (('page', page), ('database', base), ('record', record)):
            self.library('favorite', kind=kind, id=item['id'], favorite=True)
        self.library('arrange', scope='favorites', id=record['id'], before=page['id'])
        found = self.call('pages_list')['favorites']
        self.assertEqual([(item['kind'], item['title']) for item in found], [('record', 'Cliente fictício'), ('page', 'Guia'), ('database', 'Clientes')])
        self.assertEqual((found[0]['database_id'], found[1]['appearance']), (base['id'], {'emoji': '📘'}))
        self.assertEqual(self.call('pages_list', self.other_actor)['favorites'], [])
        self.library('trash', kind='page', id=page['id'])
        self.assertEqual(len(self.call('pages_list')['favorites']), 2)
        self.library('restore', kind='page', id=page['id'])
        self.assertEqual(self.call('pages_list')['favorites'], found)
        self.assertEqual(len(self.library('favorite', kind='page', id=page['id'], favorite=False)['favorites']), 2)
        closed = self.page('Fechada', access=self.only(self.actor))
        self.error('not_found', self.library, 'favorite', self.other_actor, kind='page', id=closed['id'], favorite=True)


class TrashTests(LibraryCase):
    def test_a_page_goes_and_comes_back_with_its_subpages(self):
        root = self.page('Raiz')
        child, other = self.page('Filha', root), self.page('Outra filha', root)
        grandchild = self.page('Neta', child, words('Texto da neta'))
        self.library('trash', kind='page', id=other['id'])
        self.library('trash', kind='page', id=root['id'])
        self.library('trash', kind='page', id=root['id'])
        self.assertEqual(self.titles(), [])
        for item in (root, child, grandchild):
            self.error('not_found', self.read, item)
            self.error('not_found', self.change, item, title='Mudada')
        self.error('not_found', self.page, 'Dentro', child)
        found = self.call('library_trash_list', self.other_actor)['items']
        self.assertEqual([(item['title'], item['pages'], item['deleted_by'], item['can_edit']) for item in found],
                         [('Raiz', 2, self.actor, True), ('Outra filha', 0, self.actor, True)])
        self.library('restore', self.other_actor, kind='page', id=root['id'])
        self.library('restore', self.other_actor, kind='page', id=root['id'])
        self.assertEqual(sorted(self.titles()), ['Filha', 'Neta', 'Raiz'])
        self.assertEqual(self.read(grandchild)['document'], self.call('pages_get', page_id=grandchild['id'])['item']['document'])
        self.assertEqual(self.read(child)['parent_id'], root['id'])
        self.library('restore', kind='page', id=other['id'])
        self.assertEqual(self.read(other)['parent_id'], root['id'])
        self.assertEqual(self.call('library_trash_list')['items'], [])

    def test_what_comes_back_without_the_page_above_becomes_a_page_of_its_own(self):
        root = self.page('Raiz')
        child = self.page('Filha', root)
        grandchild = self.page('Neta', child)
        self.library('trash', kind='page', id=root['id'])
        self.library('restore', kind='page', id=child['id'])
        self.assertEqual((self.read(child)['parent_id'], self.read(grandchild)['parent_id']), (None, child['id']))
        self.library('restore', kind='page', id=root['id'])
        self.assertIsNone(self.read(child)['parent_id'])

        deep, above = [self.page('Nível 1')], self.page('Curta')
        for level in range(2, MAX_PARENT_DEPTH + 1):
            deep.append(self.page(f'Nível {level}', deep[-1]))
        leaf = self.page('Folha', self.page('Meio', above))
        self.library('trash', kind='page', id=leaf['id'])
        self.change(self.read(above), parent_id=deep[-2]['id'])
        self.library('restore', kind='page', id=leaf['id'])
        self.assertIsNone(self.read(leaf)['parent_id'])

    def test_a_base_goes_and_comes_back_with_records_views_and_pages(self):
        base = self.base('Projetos', [{'name': 'Situação', 'type': 'select', 'options': ['Aberto', 'Fechado']}])
        prop, view = base['properties'][0]['id'], self.view(base, config={'group_by': base['properties'][0]['id']})
        record, gone = self.record(base, 'Fica', values={prop: 'Aberto'}, document=doc(words('Contrato'))), self.record(base, 'Vai antes')
        under = self.page('Dentro do registro', record)
        page = self.page('Painel', None, view_block(view['id'], sort=[{'field': 'title', 'direction': 'asc'}]), words('Texto'))
        self.library('trash', kind='record', id=gone['id'])
        self.assertEqual(self.rows(page), ['Fica'])
        self.library('trash', kind='database', id=base['id'])
        self.assertEqual(self.call('databases_list'), {'databases': [], 'views': []})
        self.error('not_found', self.read, under)
        self.error('workspace_view_trashed', self.rows, page)
        self.error('workspace_restore_base', self.library, 'restore', kind='record', id=gone['id'])
        self.error('workspace_restore_base', self.library, 'restore', kind='view', id=view['id'])

        # The page that shows the base goes on being saved, but does not receive another block of it.
        saved = self.read(page)
        saved = self.change(saved, document=saved['document'] | {'content': [*saved['document']['content'], words('Mais texto')]})
        self.error('not_found', self.change, saved, document=doc(view_block(view['id'])))
        self.error('not_found', self.page, 'Outra', None, view_block(view['id']))

        items = self.call('library_trash_list')['items']
        self.assertEqual([(item['kind'], item['title'], item.get('database')) for item in items], [('database', 'Projetos', None), ('record', 'Vai antes', 'Projetos')])
        self.library('restore', kind='database', id=base['id'])
        self.assertEqual((self.rows(page), self.read(record)['values'], self.read(under)['parent_id']), (['Fica'], {prop: 'Aberto'}, record['id']))
        self.library('restore', kind='record', id=gone['id'])
        self.assertEqual(self.rows(page), ['Fica', 'Vai antes'])

    def test_records_and_views_come_back_fitted_to_the_columns_of_now(self):
        columns = [{'name': 'Situação', 'type': 'select', 'options': ['Aberto', 'Fechado']}, {'name': 'Dono', 'type': 'text'}, {'name': 'Prazo', 'type': 'date'}]
        base = self.base('Projetos', columns)
        status, owner, due = (prop['id'] for prop in base['properties'])
        record = self.record(base, 'Antigo', values={status: 'Fechado', owner: 'Ana'})
        view = self.view(base, config={'group_by': status, 'sort': [{'field': due, 'direction': 'asc'}, {'field': owner, 'direction': 'asc'}],
                                       'filters': [{'field': status, 'operator': 'equals', 'value': 'Fechado'}], 'calendar_date_field': due})
        update = lambda properties: self.call('databases_update', database_id=base['id'], body={  # noqa: E731
            'properties': properties, 'expected_revision': self.call('databases_list')['databases'][0]['revision'], 'idempotency_key': str(uuid4())})
        self.error('workspace_database_schema_conflict', update, base['properties'][1:2])
        for kind, item in (('record', record), ('view', view)):
            self.library('trash', kind=kind, id=item['id'])
        update(base['properties'][1:2])
        for kind, item in (('record', record), ('view', view)):
            self.library('restore', kind=kind, id=item['id'])
        self.assertEqual(self.read(record)['values'], {owner: 'Ana'})
        config = self.call('databases_list')['views'][0]['config']
        self.assertEqual((config['group_by'], config['filters'], config['sort'], config['calendar_date_field']),
                         (None, [], [{'field': owner, 'direction': 'asc'}], 'created_at'))

    def related(self):
        target, column = self.base('Clientes'), str(uuid4())
        base = self.base('Pedidos', [{'id': column, 'name': 'Cliente', 'type': 'relation', 'target_database_id': target['id']}])
        people = [self.record(target, name) for name in ('Ana', 'Bia', 'Caio')]
        order = self.record(base, 'Pedido', values={column: [each['id'] for each in people[:2]]})

        def read():
            return self.call('databases_record_get', database_id=base['id'], record_id=order['id'])['item']

        def write(value):
            self.call('databases_record_update', database_id=base['id'], record_id=order['id'],
                      body={'values': {column: value}, 'expected_revision': read()['revision'], 'idempotency_key': str(uuid4())})
        return target, column, order, [each['id'] for each in people], read, write

    def test_changing_a_relation_keeps_what_the_person_does_not_see(self):
        _target, column, _order, (ana, bia, caio), read, write = self.related()
        self.library('trash', kind='record', id=bia)
        self.assertEqual(read()['values'][column], [ana])
        write([ana, caio])
        write([caio])
        self.library('restore', kind='record', id=bia)
        self.assertEqual(read()['values'][column], [caio, bia])
        self.library('trash', kind='record', id=bia)
        write(None)
        self.library('restore', kind='record', id=bia)
        self.assertEqual(read()['values'][column], [bia])
        write(None)
        self.assertNotIn(column, read()['values'])

    def test_a_link_closed_meanwhile_does_not_hold_the_others(self):
        target, column, _order, (ana, bia, caio), read, write = self.related()
        extra, mine = self.record(target, 'Davi')['id'], WorkspaceAccess(frozenset({self.actor}), frozenset({self.actor}))
        for each in (ana, bia):
            self.office.workspace_access.change('record', each, mine)
        write([ana, bia, caio])
        self.assertEqual(read()['values'][column], [ana, bia, caio])
        self.office.workspace_access.change('record', extra, mine)
        with self.assertRaises(Exception) as caught:
            write([ana, bia, caio, extra])
        self.assertEqual(caught.exception.code, 'workspace_access_conflict')

    def test_links_out_of_sight_count_in_the_limit(self):
        target, column, _order, (ana, bia, _caio), read, write = self.related()
        for each in (ana, bia):
            self.library('trash', kind='record', id=each)
        more = [self.record(target, str(number))['id'] for number in range(49)]
        write(more[:48])
        with self.assertRaises(Exception) as caught:
            write(more)
        self.assertEqual(caught.exception.code, 'invalid_change')
        self.assertEqual(len(read()['values'][column]), 48)

    def test_a_record_comes_back_with_links_closed_meanwhile(self):
        target, column, order, (ana, bia, _caio), read, _write = self.related()
        self.library('trash', kind='record', id=order['id'])
        self.library('share', kind='database', id=target['id'], access=self.only(self.actor))
        self.library('restore', kind='record', id=order['id'])
        self.assertEqual(read()['values'][column], [ana, bia])

    def test_a_target_in_the_trash_holds_neither_the_columns_nor_the_text(self):
        people = self.base('Pessoas')
        ana = self.record(people, 'Ana')
        tasks = self.base('Tarefas', [{'name': 'Pessoa', 'type': 'relation', 'target_database_id': people['id']}])
        prop = tasks['properties'][0]
        record = self.record(tasks, 'Ligar', values={prop['id']: [ana['id']]})
        guide = self.page('Guia')
        page = self.page('Com link', None, page_link(guide['id']))
        for kind, item in (('record', ana), ('page', guide)):
            self.library('trash', kind=kind, id=item['id'])
        renamed = lambda name: self.call('databases_update', database_id=tasks['id'], body={'properties': [prop | {'name': name}],  # noqa: E731
            'expected_revision': next(base for base in self.call('databases_list')['databases'] if base['id'] == tasks['id'])['revision'], 'idempotency_key': str(uuid4())})
        renamed('Responsável')
        self.library('trash', kind='database', id=people['id'])
        renamed('Quem')
        saved = self.read(page)
        self.change(saved, document=saved['document'] | {'content': [*saved['document']['content'], words('Depois do link')]})
        self.error('not_found', self.page, 'Outra', None, page_link(guide['id']))
        self.assertEqual(self.read(record)['values'], {prop['id']: []})
        self.library('restore', kind='database', id=people['id'])
        self.library('restore', kind='record', id=ana['id'])
        self.assertEqual(self.read(record)['values'], {prop['id']: [ana['id']]})

    def test_only_who_can_change_an_item_throws_it_away_and_only_who_sees_it_finds_it_there(self):
        outsider = str(uuid4())
        page = self.page('Fechada', access=self.only(self.actor, self.other_actor, editors=[self.actor]))
        self.error('workspace_access_read_only', self.library, 'trash', self.other_actor, kind='page', id=page['id'])
        self.error('not_found', self.library, 'trash', outsider, kind='page', id=page['id'])
        self.library('trash', kind='page', id=page['id'])
        self.assertEqual([item['can_edit'] for item in self.call('library_trash_list', self.other_actor)['items']], [False])
        self.assertEqual(self.call('library_trash_list', outsider)['items'], [])
        self.error('workspace_access_read_only', self.library, 'restore', self.other_actor, kind='page', id=page['id'])
        self.error('not_found', self.library, 'restore', outsider, kind='page', id=page['id'])
        cards = lambda actor: self.office.request('office_work_cards_get', self.org, self.agent, actor_id=actor, refs=['page:' + page['id']])['cards'][0]['unavailable']  # noqa: E731
        self.assertEqual([cards(actor) for actor in (self.actor, self.other_actor, outsider)], ['trashed', 'trashed', 'restricted'])
        reading = lambda actor: self.office.work_reading.read((self.org, self.agent, actor), 'page', page['id'], {})['aviso']  # noqa: E731
        self.assertIn('lixeira', reading(self.actor))
        self.assertIn('restrito', reading(EVERYONE))
        self.error('invalid_change', self.library, 'trash', kind='task', id=page['id'])

    def test_limits_count_what_is_out_of_the_trash(self):
        with patch('backend.office_workspace_pages.MAX_PAGES', 2), patch('backend.office_workspace_library.MAX_PAGES', 2):
            first = self.page('Um')
            self.page('Dois')
            self.error('work_limit', self.page, 'Três')
            self.library('trash', kind='page', id=first['id'])
            self.page('Três')
            self.error('work_limit', self.library, 'restore', kind='page', id=first['id'])
            self.assertEqual(self.titles(), ['Dois', 'Três'])
            self.assertEqual(len(self.call('library_trash_list')['items']), 1)

    def test_the_trash_survives_a_restart(self):
        page = self.page('Guardada')
        self.library('trash', kind='page', id=page['id'])
        self.office.db.close()
        self.office = OfficeActions(self.config, self.path, native=fixtures.NoRuntime())
        self.assertEqual(self.titles(), [])
        self.library('restore', kind='page', id=page['id'])
        self.assertEqual(self.titles(), ['Guardada'])


class CopyTests(LibraryCase):
    def copy(self, kind, item, actor=None, **more):
        return self.library('duplicate', actor, **{'kind': kind, 'id': item['id'], 'idempotency_key': str(uuid4())} | more)['item']

    def test_a_copy_of_a_page_has_its_own_pages_links_blocks_and_files(self):
        root = self.page('Guia')
        child = self.page('Capítulo', root, words('Primeiro bloco'))
        block = self.read(child)['document']['content'][0]['attrs']['blockId']
        other, file_id = self.page('Fora'), self.image(root)
        self.page('Só minha', root, access=self.only(self.actor))
        root = self.change(root, appearance={'cover_file': file_id, 'cover_y': 30, 'emoji': '📘'}, document=doc(
            page_link(child['id']), page_link(other['id']), words('Vai ao bloco', f'#work/pages/{child["id"]}/{block}'),
            {'type': 'fileAttachment', 'attrs': {'attachmentId': file_id}}))
        self.library('trash', kind='page', id=self.page('Jogada fora', root)['id'])
        body = {'kind': 'page', 'id': root['id'], 'idempotency_key': str(uuid4())}
        copied = self.library('duplicate', self.other_actor, **body)['item']
        self.assertEqual(self.library('duplicate', self.other_actor, **body)['item'], copied)
        self.error('idempotency_conflict', self.library, 'duplicate', self.other_actor, **body | {'id': other['id']})
        self.assertEqual([page['title'] for page in self.call('pages_list')['pages'] if page['parent_id'] is None], ['Guia', 'Cópia de Guia', 'Fora'])
        inside = [page for page in self.call('pages_list')['pages'] if page['parent_id'] == copied['id']]
        self.assertEqual([page['title'] for page in inside], ['Capítulo'])
        content = self.read(copied)['document']['content']
        copied_block = self.read(inside[0])['document']['content'][0]['attrs']['blockId']
        self.assertNotEqual(copied_block, block)
        self.assertEqual([content[0]['attrs']['pageId'], content[1]['attrs']['pageId'], content[2]['content'][0]['marks'][0]['attrs']['href']],
                         [inside[0]['id'], other['id'], f'#work/pages/{inside[0]["id"]}/{copied_block}'])
        copied_file = content[3]['attrs']['attachmentId']
        self.assertNotEqual(copied_file, file_id)
        self.assertEqual(copied['appearance'], {'cover_file': copied_file, 'cover_y': 30, 'emoji': '📘'})
        part = self.office.request('office_workspace_file_download', self.org, self.agent, actor_id=self.actor, page_id=copied['id'], attachment_id=copied_file)
        self.assertEqual(base64.b64decode(part['data_base64']), PNG)
        self.change(self.read(copied), document=doc(*content, words('A cópia continua editável')))
        self.assertFalse({block['attrs']['blockId'] for block in content} & {block['attrs']['blockId'] for block in self.read(root)['document']['content']})

    def test_a_copy_of_a_base_points_to_itself(self):
        base = self.base('Etapas', [{'name': 'Situação', 'type': 'select', 'options': ['Aberta']}])
        base = self.call('databases_update', database_id=base['id'], body={'expected_revision': 1, 'idempotency_key': str(uuid4()), 'properties': [
            *base['properties'], {'name': 'Depende de', 'type': 'relation', 'target_database_id': base['id']}]})['item']
        status, depends = (prop['id'] for prop in base['properties'])
        first = self.record(base, 'Primeira', document=doc(words('Como fazer')))
        second = self.record(base, 'Segunda', values={status: 'Aberta', depends: [first['id']]})
        view = self.view(base, config={'filters': [{'field': depends, 'operator': 'contains', 'value': first['id']}]})
        self.page('Nota', first)
        for scope in (view['id'], base['id']):
            self.library('arrange', scope=scope, id=second['id'], before=first['id'])
        copied = self.copy('database', base)
        self.assertEqual([base['name'] for base in self.call('databases_list')['databases']], ['Etapas', 'Cópia de Etapas'])
        listing = self.call('databases_list')
        schema = listing['databases'][1]['properties']
        self.assertEqual(schema[1]['target_database_id'], copied['id'])
        records = {record['title']: record for record in self.call('databases_record_list', database_id=copied['id'])['rows']}
        self.assertEqual(records['Segunda']['values'], {status: 'Aberta', depends: [records['Primeira']['id']]})
        self.assertNotIn(first['id'], json.dumps(listing['views'][1]))
        self.assertEqual(self.read(records['Primeira'])['document']['content'][0]['content'][0]['text'], 'Como fazer')
        self.assertEqual([page['parent_id'] for page in self.call('pages_list')['pages']], [first['id'], records['Primeira']['id']])
        self.assertEqual([row['title'] for row in self.office.workspace_databases.in_order((self.org, self.agent, self.actor), copied['id'], listing['views'][1]['id'])
                          for row in [json.loads(row['data'])]], ['Segunda', 'Primeira'])

    def test_copies_of_records_and_views_stay_in_the_base_beside_the_original(self):
        base = self.base()
        first, view = self.record(base, 'A', appearance={'cover': 'mar'}), self.view(base, 'Quadro', layout='board')
        self.record(base, 'B')
        page = self.page('Painel', None, view_block(view['id']))
        self.library('arrange', scope=view['id'], id=first['id'], after=first['id'])
        copied = self.copy('record', first)
        self.assertEqual((self.rows(page), copied['appearance']), (['A', 'Cópia de A', 'B'], {'cover': 'mar'}))
        self.assertEqual(self.copy('view', view)['title'], 'Cópia de Quadro')
        copied_view = self.call('databases_list')['views'][1]
        self.assertEqual((copied_view['layout'], copied_view['database_id']), ('board', base['id']))

    def test_copies_respect_who_sees_the_place(self):
        page = self.page('Fechada', access=self.only(self.actor, self.other_actor, editors=[self.actor]))
        child = self.page('Dentro', page)
        self.error('workspace_access_read_only', self.copy, 'page', child, self.other_actor)
        copied = self.copy('page', page, self.other_actor)
        self.assertTrue(self.read(copied, self.other_actor)['can_edit'])
        self.error('not_found', self.copy, 'page', page, str(uuid4()))
        self.error('not_found', self.read, copied, str(uuid4()))


class AudienceTests(LibraryCase):
    def seen(self, item, *actors):
        found = []
        for actor in actors:
            try:
                found.append(bool(self.read(item, actor)))
            except Exception:
                found.append(False)
        return found

    def test_what_is_inside_follows_and_nobody_gains_what_was_closed_to_them(self):
        third = str(uuid4())
        root = self.page('Raiz')
        follows, mine = self.page('Acompanha', root), self.page('Só minha', root, access=self.only(self.actor))
        theirs = self.page('Só de outra pessoa', root, access=self.only(self.other_actor), actor=self.other_actor)
        inside = self.page('Dentro da outra', theirs, actor=self.other_actor)
        self.library('trash', kind='page', id=(gone := self.page('Na lixeira', root))['id'])
        everyone = (self.actor, self.other_actor, third)
        changed = self.library('share', kind='page', id=root['id'], access=self.only(self.actor, third, editors=[self.actor]))
        self.assertEqual((changed['apart'], changed['access'], changed['limit']), (1, {'readers': sorted([self.actor, third]), 'editors': [self.actor]}, None))
        self.assertEqual([self.seen(item, *everyone) for item in (root, follows, mine, theirs, inside)],
                         [[True, False, True], [True, False, True], [True, False, False], [False, True, False], [False, True, False]])
        self.assertIsNone(self.read(theirs, self.other_actor)['parent_id'])
        self.library('restore', kind='page', id=gone['id'])
        self.assertEqual(self.seen(gone, *everyone), [True, False, True])
        self.library('share', kind='page', id=root['id'], access=None)
        self.assertEqual([self.seen(item, *everyone) for item in (root, follows, gone, mine)], [[True] * 3, [True] * 3, [True] * 3, [True, False, False]])

    def test_a_page_never_opens_wider_than_the_place_where_it_is(self):
        root = self.page('Raiz', access=self.only(self.actor, self.other_actor))
        child = self.page('Filha', root)
        self.error('workspace_access_above', self.library, 'share', kind='page', id=child['id'], access=None)
        self.library('share', kind='page', id=child['id'], access=self.only(self.actor))
        self.assertEqual(self.call('library_audience', kind='page', item_id=child['id'], owner=False), {
            'access': self.only(self.actor), 'limit': {'readers': sorted([self.actor, self.other_actor]), 'editors': sorted([self.actor, self.other_actor])},
            'can_change': True, 'home': False, 'pages': 0, 'others': 0})
        self.error('workspace_access_conflict', self.library, 'share', kind='page', id=root['id'], access=self.only(self.other_actor))
        self.error('invalid_change', self.library, 'share', kind='record', id=root['id'], access=None)

    def test_closing_what_everyone_sees_is_for_who_made_it_or_the_owner(self):
        page = self.page('De todos')
        self.error('workspace_access_not_yours', self.library, 'share', self.other_actor, kind='page', id=page['id'], access=self.only(self.other_actor))
        self.assertFalse(self.call('library_audience', self.other_actor, kind='page', item_id=page['id'], owner=False)['can_change'])
        self.call('library_share', self.other_actor, body={'kind': 'page', 'id': page['id'], 'access': self.only(self.other_actor)}, owner=True)
        self.error('not_found', self.read, page)
        self.library('share', self.other_actor, kind='page', id=page['id'], access=None)
        self.assertTrue(self.read(page))

    def test_closing_a_page_does_not_take_the_open_pages_of_others(self):
        other = str(uuid4())
        folder, theirs = self.page('Pasta'), self.page('De outra pessoa', actor=other)
        mine, inside = self.page('Minha', folder), self.page('Dentro da outra', theirs, actor=other)
        self.change(theirs, parent_id=folder['id'])
        seen = self.call('library_audience', kind='page', item_id=folder['id'])
        self.assertEqual((seen['pages'], seen['others']), (1, 2))
        self.assertEqual(self.library('share', kind='page', id=folder['id'], access=self.only(self.actor))['apart'], 1)
        self.assertEqual(sorted(self.titles(other)), ['De outra pessoa', 'Dentro da outra'])
        self.assertIsNone(self.read(theirs, other)['parent_id'])
        self.assertEqual(self.read(inside, other)['parent_id'], theirs['id'])
        self.assertEqual(self.read(mine)['parent_id'], folder['id'])

    def test_what_is_under_a_page_that_leaves_is_told_as_leaving(self):
        other = str(uuid4())
        folder, theirs = self.page('Pasta'), self.page('De outra pessoa', actor=other)
        self.page('Minha, dentro da outra', theirs)
        self.change(theirs, parent_id=folder['id'])
        seen = self.call('library_audience', kind='page', item_id=folder['id'])
        self.assertEqual((seen['pages'], seen['others']), (0, 2))

    def test_the_owner_of_the_company_closes_everything_inside(self):
        folder = self.page('Pasta', actor=str(uuid4()))
        self.page('Dentro', folder, actor=str(uuid4()))
        self.assertEqual(self.call('library_share', body={'kind': 'page', 'id': folder['id'], 'access': self.only(self.actor)}, owner=True)['apart'], 0)
        self.assertEqual(self.titles(str(uuid4())), [])

    def test_closing_a_page_does_not_take_the_home_inside_it(self):
        folder = self.page('Pasta')
        home = self.page('Início', folder)
        self.library('home', page_id=home['id'])
        with self.assertRaises(Exception) as caught:
            self.library('share', kind='page', id=folder['id'], access=self.only(self.actor))
        self.assertEqual(caught.exception.code, 'workspace_home_shared')
        self.assertEqual(self.call('pages_list')['home_id'], home['id'])

    def test_what_leaves_a_page_in_the_trash_is_in_the_trash_on_its_own(self):
        other = str(uuid4())
        above = self.page('Acima', access=self.only(self.actor, other))
        page = self.page('Página', above)
        child = self.page('Só da outra', page, actor=other, access=self.only(other))
        self.library('trash', kind='page', id=page['id'])
        self.library('share', kind='page', id=above['id'], access=self.only(self.actor))
        self.library('restore', kind='page', id=page['id'])
        self.assertEqual([item['id'] for item in self.call('library_trash_list', other)['items']], [child['id']])
        self.library('restore', other, kind='page', id=child['id'])
        self.assertEqual(self.titles(other), ['Só da outra'])

    def test_no_count_tells_of_a_page_closed_to_who_asks(self):
        page = self.page('Página')
        other = str(uuid4())
        self.page('Fechada', page, access=self.only(other), actor=other)
        seen = self.call('library_audience', kind='page', item_id=page['id'])
        self.assertEqual((seen['pages'], seen['others']), (0, 0))
        self.library('trash', kind='page', id=page['id'])
        self.assertEqual(self.call('library_trash_list')['items'][0]['pages'], 0)

    def test_a_base_changes_with_its_views_and_records(self):
        base = self.base('Clientes', access=self.only(self.actor, self.other_actor))
        record, view = self.record(base, 'Um'), self.view(base)
        self.page('Nota', record)
        self.library('share', kind='database', id=base['id'], access=None)
        self.assertEqual([len(self.call('databases_list', str(uuid4()))[kind]) for kind in ('databases', 'views')], [1, 1])
        self.library('share', kind='database', id=base['id'], access=self.only(self.actor))
        self.assertEqual(self.call('databases_list', self.other_actor), {'databases': [], 'views': []})
        self.assertEqual(self.titles(self.other_actor), [])
        page = self.page('Painel de todos')
        self.error('workspace_access_conflict', self.change, page, document=doc(view_block(view['id'])))

        closed = self.base('Com registro fechado', access=self.only(self.actor, self.other_actor, editors=[self.actor]))
        self.record(closed, 'Só meu', access=self.only(self.actor))
        self.error('workspace_access_records', self.library, 'share', kind='database', id=closed['id'], access=None)

    def test_a_page_closed_later_does_not_hold_the_pages_that_point_to_it(self):
        target = self.page('Vai fechar')
        page = self.page('Aponta', None, page_link(target['id']))
        self.library('share', kind='page', id=target['id'], access=self.only(self.actor))
        saved = self.read(page, self.other_actor)
        saved = self.change(saved, self.other_actor, document=saved['document'] | {'content': [*saved['document']['content'], words('Segue')]})
        self.error('workspace_access_conflict', self.page, 'Outra', None, page_link(target['id']))


class SearchTests(LibraryCase):
    def find(self, q, actor=None):
        return self.call('library_search', actor, q=q)

    def test_titles_come_first_then_texts_with_the_stretch_found(self):
        parent = self.page('Contratos', appearance={'emoji': '📄'})
        self.page('Modelo', parent, words('A cláusula de rescisão fica no fim. ' + 'Texto comum. ' * 30 + 'Aqui a Rescisão volta.'))
        base = self.base('Clientes', [{'name': 'Situação', 'type': 'text'}])
        self.record(base, 'Rescisao pedida', appearance={'emoji': '🧾'})
        self.record(base, 'Padaria', values={base['properties'][0]['id']: 'Em rescisão'})
        self.page('Fechada sobre rescisão', access=self.only(self.other_actor), actor=self.other_actor)
        self.library('trash', kind='page', id=self.page('Rescisão antiga')['id'])
        found = self.find('rescisao')
        self.assertEqual([(item['title'], item['path'], bool(item.get('text'))) for item in found['results']],
                         [('Rescisao pedida', ['Clientes'], False), ('Padaria', ['Clientes'], True), ('Modelo', ['Contratos'], True)])
        self.assertEqual(found['results'][0]['appearance'], {'emoji': '🧾'})
        self.assertEqual(found['results'][1]['text'], 'Em rescisão')
        self.assertTrue(found['results'][2]['text'].startswith('A cláusula de rescisão'))
        self.assertEqual((found['has_more'], found['partial']), (False, False))
        self.assertEqual([item['title'] for item in self.find('fechada', self.other_actor)['results']], ['Fechada sobre rescisão'])
        self.assertEqual(self.find('palavra que não existe')['results'], [])
        self.assertTrue(self.find('')['results'])

    def test_the_stretch_starts_near_the_word_whatever_the_accents(self):
        value = 'é' * 5 + ' ' + 'palavra ' * 40 + 'Ação decisiva ' + 'fim ' * 60
        found = snippet(value, ['acao'])
        self.assertTrue(found.startswith('… ') and found.endswith(' …') and 'Ação decisiva' in found)
        self.assertEqual(snippet('curto', ['outro']), '')


class ImageTests(LibraryCase):
    def test_a_cover_and_an_icon_are_images_of_the_page_itself(self):
        page, other = self.page('Home'), self.page('Outra')
        file_id = self.image(page)
        style = {'cover_file': file_id, 'cover_y': 40, 'icon_file': file_id}
        self.assertEqual(self.change(page, appearance=style)['appearance'], style)
        self.error('not_found', self.change, other, appearance={'cover_file': file_id})
        self.error('not_found', self.page, 'Nova', appearance={'cover_file': file_id})
        for wrong in ({'cover_file': file_id, 'cover': 'mar'}, {'icon_file': file_id, 'emoji': '🏠'}, {'cover_y': 10}, {'cover_file': file_id, 'cover_y': 101},
                      {'cover_file': 'https://exemplo.test/capa.png'}):
            self.error('invalid_change', self.change, other, appearance=wrong)

    def test_an_image_in_the_text_is_an_image_of_the_page(self):
        page, other = self.page('Com imagem'), self.page('Outra')
        file_id = self.image(page)
        block = doc({'type': 'workspaceImage', 'attrs': {'attachmentId': file_id, 'width': 50}, 'content': [{'type': 'text', 'text': 'Legenda'}]})
        saved = self.change(page, document=block)
        self.error('not_found', self.change, other, document=block)
        self.library('duplicate', kind='page', id=saved['id'], idempotency_key=str(uuid4()))
        body = b'{"a":1}'
        files = lambda action, **more: self.office.request('office_workspace_' + action, self.org, self.agent, actor_id=self.actor, page_id=page['id'], **more)  # noqa: E731
        json_id = files('files_begin', body={'filename': 'a.json', 'mime_type': 'application/json', 'size_bytes': len(body),
                                             'sha256': hashlib.sha256(body).hexdigest(), 'idempotency_key': str(uuid4())})['file']['id']
        files('file_chunk', file_id=json_id, body={'offset': 0, 'data_base64': base64.b64encode(body).decode()})
        files('file_complete', file_id=json_id, body={})
        for wrong in ({'document': doc({'type': 'workspaceImage', 'attrs': {'attachmentId': json_id}})}, {'appearance': {'cover_file': json_id}}):
            self.error('media_incomplete', self.change, saved, **wrong)

    def test_records_have_an_icon_and_a_cover_too(self):
        base = self.base()
        record = self.record(base, 'Post', appearance={'emoji': '🎬'})
        file_id = self.image(record)
        saved = self.change(record, appearance={'cover_file': file_id})
        self.assertEqual(saved['appearance'], {'cover_file': file_id})
        view = self.view(base, layout='gallery')
        page = self.page('Painel', None, view_block(view['id']))
        block = self.read(page)['document']['content'][0]['attrs']['blockId']
        self.assertEqual(self.call('pages_block_rows', page_id=page['id'], block_id=block)['rows'][0]['appearance'], {'cover_file': file_id})
        self.assertNotIn('appearance', self.change(saved, appearance={}))
        self.error('invalid_change', self.record, base, 'Outro', appearance={'cover_file': file_id})


class LibraryApiTests(unittest.TestCase):
    setUp = pages_fixtures.WorkspacePagesApiTests.setUp
    tearDown = pages_fixtures.WorkspacePagesApiTests.tearDown
    headers = pages_fixtures.WorkspacePagesApiTests.headers
    upstream = pages_fixtures.WorkspacePagesApiTests.upstream

    def path(self, suffix, query=''):
        return f'/api/agents/{AGENT_A}/work/{suffix}?organization_id={ORG_A}{query}'

    def test_every_change_needs_the_panel_and_a_role_that_writes(self):
        read, write = self.headers(), self.headers() | {'Origin': 'http://127.0.0.1:4187'}
        self.role = 'operator'
        page = self.client.post(self.path('workspace-pages'), headers=write, json={'title': 'Guia', 'idempotency_key': str(uuid4())}).json()['item']
        item = {'kind': 'page', 'id': page['id']}
        bodies = [('favorites', item | {'favorite': True}), ('order', {'scope': 'pages', 'id': page['id'], 'before': None}),
                  ('duplicate', item | {'idempotency_key': str(uuid4())}), ('home', {'name': 'Empresa'}), ('trash', item), ('restore', item)]
        for role, code in (('viewer', 403), ('operator', 200)):
            self.role = role
            for path, body in bodies:
                self.assertEqual(self.client.post(self.path('workspace/' + path), headers=read, json=body).status_code, 400)
                answer = self.client.post(self.path('workspace/' + path), headers=write, json=body)
                self.assertEqual(answer.status_code, code, (path, answer.text))
        self.role = 'viewer'
        listing = self.client.get(self.path('workspace-pages'), headers=read).json()
        self.assertEqual(([page['title'] for page in listing['pages']], [item['title'] for item in listing['favorites']]),
                         (['Guia', 'Cópia de Guia', 'Empresa'], ['Guia']))
        self.assertEqual(self.client.get(self.path('workspace/trash'), headers=read).json()['items'], [])
        found = self.client.get(self.path('workspace/search', '&q=guia'), headers=read).json()
        self.assertEqual(len(found['results']), 2)
        self.assertEqual(self.client.get(self.path('workspace/search', '&q=' + 'x' * 161), headers=read).status_code, 422)
        self.revoked = True
        self.assertEqual(self.client.get(self.path('workspace/trash'), headers=read).status_code, 404)

    def test_who_sees_an_item_is_checked_against_the_people_of_now(self):
        write = self.headers() | {'Origin': 'http://127.0.0.1:4187'}
        self.role = 'operator'
        page = self.client.post(self.path('workspace-pages'), headers=write, json={'title': 'Guia', 'idempotency_key': str(uuid4())}).json()['item']
        foreign = str(uuid4())
        change = lambda access: self.client.post(self.path('workspace/access'), headers=write, json={'kind': 'page', 'id': page['id'], 'access': access})  # noqa: E731
        with patch.object(self.gateway, 'work_members', return_value=[{'id': USER_A, 'role': 'operator'}, {'id': foreign, 'role': 'viewer'}]):
            self.assertEqual(change({'readers': [USER_A, str(uuid4())], 'editors': [USER_A]}).json()['detail']['code'], 'workspace_access_members_invalid')
            self.assertEqual(change({'readers': [USER_A, foreign], 'editors': [USER_A, foreign]}).json()['detail']['code'], 'workspace_access_members_invalid')
            self.assertEqual(change({'readers': [USER_A, foreign], 'editors': [USER_A]}).status_code, 200)
        audience = self.client.get(self.path(f'workspace/access/page/{page["id"]}'), headers=self.headers()).json()
        self.assertEqual((sorted(audience['access']['readers']), audience['can_change']), (sorted([USER_A, foreign]), True))
        self.assertEqual(change(None).status_code, 200)
        self.assertEqual(self.client.get(self.path('workspace/access/nada/' + page['id']), headers=self.headers()).status_code, 400)


if __name__ == '__main__':
    unittest.main()
