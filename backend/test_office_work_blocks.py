"""Stable legacy block identity, scoped linked views and real agent authority."""
import copy
import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch
from uuid import uuid4

from backend import test_office_work_files as fixtures
from backend import test_work_api as api_fixtures
from backend.office_actions import OfficeActions
from backend.operations import BrokerError
from backend.test_platform import ORG_A, ORG_B, AGENT_A, AGENT_B, USER_A, USER_B
from backend.work_document import block_index, document, without_block_ids, plain_text
from backend.work_view import select_rows


def paragraph(value):
    return {'type': 'paragraph', 'content': [{'type': 'text', 'text': value}]}


class WorkBlockTests(unittest.TestCase):
    setUp = fixtures.WorkFilesTests.setUp
    tearDown = fixtures.WorkFilesTests.tearDown
    request = fixtures.WorkFilesTests.request
    create = fixtures.WorkFilesTests.create
    item = fixtures.WorkFilesTests.item
    execute = fixtures.WorkFilesTests.execute
    restart = fixtures.WorkFilesTests.restart
    assert_error = fixtures.WorkFilesTests.assert_error
    begin = fixtures.WorkFilesTests.begin
    chunks = fixtures.WorkFilesTests.chunks
    upload = fixtures.WorkFilesTests.upload

    def page(self, task):
        return self.request('page_get', work_id=task['id'])

    def change(self, task, operations, key=None):
        body = {'expected_revision': task['revision'], 'idempotency_key': key or str(uuid4()), 'operations': operations}
        return self.request('blocks_patch', work_id=task['id'], body=body)

    def view(self, **extra):
        return self.request('views_create', body={'name': 'Vinculada', 'layout': 'table', 'config': {},
                            'idempotency_key': str(uuid4())} | extra)['item']

    def test_the_new_formats_are_accepted_as_they_are_and_nothing_else_is(self):
        def words(*marks, **attrs):
            text = {'type': 'text', 'text': 'aqui'} | ({'marks': list(marks)} if marks else {})
            return {'type': 'doc', 'content': [{'type': 'paragraph', 'content': [text]} | ({'attrs': attrs} if attrs else {})]}

        def link(href):
            return {'type': 'link', 'attrs': {'href': href}}
        page = '11111111-1111-4111-8111-111111111111'
        for value in (words({'type': 'underline'}, {'type': 'bold'}, link('https://exemplo.test/a?b=(c)#d')), words(link('mailto:a@exemplo.test')),
                      words(link('#work/pages/' + page)), words(link(f'#work/pages/{page}/{page}')), words(link('#work/tasks/' + page)),
                      words({'type': 'textColor', 'attrs': {'color': 'red_background'}}), words(color='blue')):
            with self.subTest(value=value):
                self.assertIs(document(value), value)
        for value in ([words(link(href)) for href in ('javascript:alert(1)', 'data:text/html,x', '//exemplo.test', '/api/x', '#admin', 'https://a b', 'HTTPS', '', None, 7,
                                                      'https://x.test/' + 'a' * 2000, 'https://x.test/\n', f'#work/pages/{page}/x')]
                      + [words({'type': 'link'}), words({'type': 'link', 'attrs': {'href': 'https://x.test', 'target': '_blank'}}),
                         words({'type': 'underline', 'attrs': {}}), words({'type': 'underline'}, {'type': 'underline'}), words({'type': 'textColor', 'attrs': {'color': '#f00'}}),
                         words({'type': 'textColor', 'attrs': {'color': ['red']}}), words({'type': ['link']}), words(color='rebeccapurple'), words(color=None),
                         {'type': 'doc', 'content': [{'type': 'horizontalRule', 'attrs': {'color': 'red'}}]}]):
            with self.subTest(value=value), self.assertRaises(BrokerError):
                document(value)

    def test_the_blocks_of_a_page_are_accepted_as_they_are_and_nothing_else_is(self):
        file_id = '11111111-1111-4111-8111-111111111111'
        line = {'type': 'paragraph', 'content': [{'type': 'text', 'text': 'aqui'}]}
        code = {'type': 'text', 'text': 'a\n\tb'}

        def column(*blocks, **attrs):
            return {'type': 'workspaceColumn', 'content': list(blocks) or [line]} | ({'attrs': attrs} if attrs else {})

        def columns(*inside):
            return {'type': 'workspaceColumns', 'content': list(inside)}

        def one(kind, content=None, **attrs):
            return {'type': kind} | ({'content': content} if content is not None else {}) | ({'attrs': attrs} if attrs else {})
        accepted = [one('heading', level=4), one('workspaceCallout', [line, line], emoji='💡', color='gray_background'), one('workspaceCallout', [line]),
                    one('codeBlock', [code], language='c++'), one('codeBlock'), one('codeBlock', language=None), one('workspaceToc'),
                    one('workspaceImage', attachmentId=file_id, width=50), one('workspaceImage', line['content'], attachmentId=file_id),
                    one('workspaceBookmark', url='https://exemplo.test/a?b=1', title='Exemplo'), columns(column(width=30), column(one('workspaceToc'), width=70)),
                    columns(*[column()] * 5)]
        for block in accepted:
            with self.subTest(block=block):
                value = {'type': 'doc', 'content': [block]}
                self.assertIs(document(value), value)
        refused = [one('heading', level=5), one('workspaceCallout'), one('workspaceCallout', [one('horizontalRule')]), one('workspaceCallout', [line], emoji=''),
                   one('workspaceCallout', [line], emoji='a\nb'), one('codeBlock', [code | {'marks': [{'type': 'bold'}]}]), one('codeBlock', [{'type': 'hardBreak'}]),
                   one('codeBlock', language='<script>'), one('codeBlock', color='red'), one('workspaceToc', [line]), one('workspaceImage'), one('workspaceImage', attachmentId='x'),
                   one('workspaceImage', attachmentId=file_id, width=5), one('workspaceImage', attachmentId=file_id, src='https://exemplo.test/a.png'),
                   one('workspaceBookmark'), one('workspaceBookmark', url='javascript:alert(1)'), one('workspaceBookmark', url='https://a.test', title=['x']),
                   columns(column()), columns(*[column()] * 6), columns(column(columns(column(), column())), column()), columns(line, line), column(),
                   one('blockquote', [columns(column(), column())]), columns(column(width=101), column())]
        for block in refused:
            with self.subTest(block=block), self.assertRaises(BrokerError):
                document({'type': 'doc', 'content': [block]})
        self.assertEqual(plain_text({'type': 'doc', 'content': [accepted[1], accepted[3], one('workspaceToc'), *accepted[7:11]]}),
                         '💡 aqui\naqui\na\n\tb\n[Imagem]\n[Imagem: aqui]\nExemplo (https://exemplo.test/a?b=1)\naqui\n')
        self.assertEqual(plain_text(one('doc', [accepted[9], one('workspaceBookmark', url='https://a.test/chave')]), addresses=False), 'Exemplo\n[Marcador de site]')

    def test_the_address_of_a_link_can_be_read(self):
        def text(value, href=None, *others):
            return {'type': 'text', 'text': value} | ({'marks': [{'type': 'link', 'attrs': {'href': href}}, *others]} if href else {})
        line = [text('veja '), text('o ', 'https://a.test'), text('plano', 'https://a.test', {'type': 'bold'}), text(' e '), text('https://b.test', 'https://b.test'),
                {'type': 'hardBreak'}, text('a@c.test', 'mailto:a@c.test'), text('fim', 'https://d.test')]
        self.assertEqual(plain_text({'type': 'doc', 'content': [{'type': 'paragraph', 'content': line}]}),
                         'veja o plano (https://a.test) e https://b.test\na@c.testfim (https://d.test)')

    def test_legacy_ids_are_deterministic_read_only_and_persist_only_on_patch(self):
        original = {'type': 'doc', 'content': [paragraph('Um'), paragraph('Dois')]}
        task = self.create(document=original)
        before = self.office.db.total_changes
        first = self.page(task)
        self.assertEqual(self.page(task), first)
        self.assertEqual(self.office.db.total_changes, before)
        self.assertEqual(self.item(task['id'])['document'], original)
        self.restart()
        self.assertEqual(self.page(task), first)
        first_id = first['document']['content'][0]['attrs']['blockId']
        result = self.change(task, [{'op': 'replace', 'block_id': first_id, 'block': paragraph('Editado')}])
        self.assertEqual(result['revision'], task['revision'] + 1)
        self.assertEqual(result['document']['content'][0]['attrs']['blockId'], first_id)
        self.assertEqual(result['document']['content'][1], first['document']['content'][1])
        self.assertEqual(result['item']['document'], result['document'])

    def test_insert_move_remove_preserve_nested_ids_and_whole_batch_increments_once(self):
        task = self.create(document={'type': 'doc', 'content': [paragraph('Primeiro'),
            {'type': 'blockquote', 'content': [paragraph('Dentro')]}]})
        page = self.page(task)
        first, quote = page['document']['content']
        first_id, quote_id = first['attrs']['blockId'], quote['attrs']['blockId']
        inner_id = quote['content'][0]['attrs']['blockId']
        result = self.change(task, [{'op': 'move', 'block_id': inner_id, 'parent_id': None, 'after_id': first_id},
            {'op': 'remove', 'block_id': quote_id},
            {'op': 'insert', 'parent_id': None, 'after_id': inner_id, 'block': paragraph('Novo')}])
        self.assertEqual(result['revision'], task['revision'] + 1)
        self.assertEqual([node['content'][0]['text'] for node in result['document']['content']], ['Primeiro', 'Dentro', 'Novo'])
        self.assertEqual(result['document']['content'][1]['attrs']['blockId'], inner_id)
        self.assertEqual(len(block_index(result['document'])), 3)

    def test_atomic_rollback_invalid_move_duplicates_and_replay_after_intervening_edit(self):
        task = self.create(document={'type': 'doc', 'content': [{'type': 'blockquote', 'content': [paragraph('Original')]}]})
        quote = self.page(task)['document']['content'][0]
        block_id, inner = quote['attrs']['blockId'], quote['content'][0]['attrs']['blockId']
        self.assert_error('invalid_change', self.change, task, [{'op': 'move', 'block_id': block_id, 'parent_id': inner, 'after_id': None}])
        self.assert_error('invalid_change', self.change, task, [{'op': 'insert', 'parent_id': None, 'after_id': None, 'block': quote}])
        self.assert_error('work_block_not_found', self.change, task, [{'op': 'replace', 'block_id': inner, 'block': paragraph('Não salvar')}, {'op': 'remove', 'block_id': str(uuid4())}])
        self.assertEqual(self.item(task['id'])['revision'], task['revision'])
        key = str(uuid4())
        ops = [{'op': 'replace', 'block_id': inner, 'block': paragraph('Salvo')}]
        saved = self.change(task, ops, key)['item']
        changed = self.request('update', work_id=task['id'], body={'title': 'Novo título', 'expected_revision': saved['revision'], 'idempotency_key': str(uuid4())})['item']
        before = self.office.db.total_changes
        self.assertEqual(self.change(task, ops, key)['revision'], changed['revision'])
        self.assertEqual(self.office.db.total_changes, before)
        self.assert_error('idempotency_conflict', self.change, task, [{'op': 'remove', 'block_id': inner}], key)
        self.assert_error('work_revision_conflict', self.change, task, ops)
        with patch.object(self.office.work_registry, 'audit', side_effect=RuntimeError('rollback')):
            with self.assertRaises(RuntimeError):
                self.change(changed, [{'op': 'remove', 'block_id': block_id}])
        self.assertEqual(self.item(task['id'])['revision'], changed['revision'])

    def test_final_empty_page_gets_a_paragraph_and_active_execution_blocks_mutation(self):
        task = self.create()
        block_id = self.page(task)['document']['content'][0]['attrs']['blockId']
        changed = self.change(task, [{'op': 'remove', 'block_id': block_id}])['item']
        self.assertEqual(changed['document']['content'][0]['type'], 'paragraph')
        _, pending = self.execute(changed)
        self.assertFalse(self.page(task)['capabilities']['patch_blocks'])
        self.assert_error('work_execution_active', self.change, pending, [{'op': 'insert', 'parent_id': None, 'after_id': None, 'block': paragraph('Bloqueado')}])
        self.office.tick()
        submission = next(call for call in self.native.calls if call[1] == 'POST' and call[2] is None)
        self.assertIn(changed['document']['content'][0]['attrs']['blockId'], submission[4]['input'])
        self.assertIn('Página estruturada aprovada', submission[4]['input'])

    def test_legacy_description_remains_the_body_for_reads_patches_and_execution(self):
        task = self.create(description='Briefing antigo\nSegunda linha com <texto> literal.')
        before = self.office.db.total_changes
        page = self.page(task)
        self.assertEqual(plain_text(page['document']), task['description'])
        self.assertEqual(self.office.db.total_changes, before)
        last_id = page['document']['content'][-1]['attrs']['blockId']
        result = self.change(task, [{'op': 'insert', 'parent_id': None, 'after_id': last_id, 'block': paragraph('Complemento')}])
        self.assertEqual(plain_text(result['document']), task['description'] + '\nComplemento')
        self.assertEqual(result['item']['description'], task['description'])
        legacy = self.create(description='Instrução legada preservada na execução')
        self.execute(legacy)
        saved = self.office.db.execute('SELECT document FROM office_work_execution_documents').fetchone()
        self.assertEqual(plain_text(json.loads(saved['document'])), legacy['description'])

    def test_quick_views_and_legacy_human_filter_match_current_actor_and_sao_paulo_day(self):
        for choice in ('today', 'mine', 'review'):
            self.view(config={'filters': [{'field': 'quick_view', 'operator': 'equals', 'value': choice}]})
        self.assert_error('invalid_change', self.view, config={'filters': [{'field': 'quick_view', 'operator': 'equals', 'value': 'everything'}]})
        rows = [dict(id='a', status='waiting', assignee_profile_id=None, assignee_user_id=USER_A,
                     due_at='2026-11-18T02:30:00+00:00', execute_at=None),
                dict(id='b', status='todo', assignee_profile_id=None, assignee_user_id=USER_B,
                     due_at='2026-11-18T03:30:00+00:00', execute_at=None),
                dict(id='c', status='completed', assignee_profile_id='default', assignee_user_id=None,
                     due_at='2026-11-18T02:30:00+00:00', execute_at=None),
                dict(id='d', status='todo', assignee_profile_id='default', assignee_user_id=None,
                     due_at=None, execute_at='2026-11-18T02:30:00+00:00', _execution_state='pending')]
        now = datetime(2026, 11, 18, 1, tzinfo=timezone.utc)
        def selected(field, value, actor=USER_A):
            config = {'filters': [{'field': field, 'operator': 'equals', 'value': value}], 'sort': []}
            return [row['id'] for row in select_rows(copy.deepcopy(rows), config, actor_id=actor, now=now)]
        self.assertEqual(selected('quick_view', 'today'), ['a', 'd'])
        self.assertEqual(selected('quick_view', 'mine'), ['a'])
        self.assertEqual(selected('quick_view', 'mine', USER_B), ['b'])
        self.assertEqual(selected('quick_view', 'review'), ['a'])
        self.assertEqual(selected('assignee_profile_id', 'user:' + USER_B), ['b'])
        self.assertEqual(selected('assignee_profile_id', 'agent:default'), ['c', 'd'])
        view = self.view(config={'filters': [{'field': 'quick_view', 'operator': 'equals', 'value': 'mine'}]})
        mine = self.create(assignee_profile_id=None)
        page = self.create(document={'type': 'doc', 'content': [{'type': 'linkedWorkView', 'attrs': {'viewId': view['id']}}]})
        block = self.page(page)['document']['content'][0]['attrs']['blockId']
        a = self.request('block_rows', work_id=page['id'], block_id=block)
        b = self.office.request('office_work_block_rows', ORG_A, AGENT_A, actor_id=USER_B, work_id=page['id'], block_id=block)
        self.assertEqual([row['id'] for row in a['rows']], [mine['id']])
        self.assertEqual(b['rows'], [])

    def test_identifiers_are_validated_without_shrinking_legacy_content_budget(self):
        legacy = {'type': 'doc', 'content': [paragraph('x') for _ in range(300)]}
        task = self.create(document=legacy)
        normalized = self.page(task)['document']
        self.assertGreater(len(json.dumps(normalized)), 32768)
        self.assertEqual(without_block_ids(normalized), {'type': 'doc', 'content': [paragraph('x') | {'attrs': {}} for _ in range(300)]})
        document(normalized)
        invalid = copy.deepcopy(normalized)
        invalid['content'][1]['attrs']['blockId'] = invalid['content'][0]['attrs']['blockId']
        self.assert_error('invalid_change', document, invalid)
        for bad in ('not-uuid', [], None):
            invalid = {'type': 'doc', 'content': [paragraph('x') | {'attrs': {'blockId': bad}}]}
            self.assert_error('invalid_change', document, invalid)

    def test_linked_view_queries_live_source_with_filter_sort_pagination_and_no_private_fields(self):
        config = {'filters': [{'field': 'status', 'operator': 'equals', 'value': 'waiting'}],
                  'sort': [{'field': 'title', 'direction': 'asc'}], 'group_by': 'priority',
                  'visible_properties': ['title', 'priority']}
        view = self.view(config=config)
        saved = self.request('views_update', entity_id=view['id'], body={'layout': 'list',
            'expected_revision': view['revision'], 'idempotency_key': str(uuid4())})['item']
        self.assertEqual(saved['config'], config)
        a, b = self.create(title='B', status='waiting', outcome='não expor'), self.create(title='A', status='waiting')
        task = self.create(document={'type': 'doc', 'content': [{'type': 'linkedWorkView', 'attrs': {'viewId': view['id']}}]})
        block_id = self.page(task)['document']['content'][0]['attrs']['blockId']
        self.restart()
        listing = self.request('list')
        self.assertIn('list', listing['capabilities']['layouts'])
        self.assertEqual(listing['views'], [saved])
        result = self.request('block_rows', work_id=task['id'], block_id=block_id, limit=1)
        self.assertEqual(result['view'], saved)
        self.assertEqual([row['id'] for row in result['rows']], [b['id']])
        self.assertEqual(result['total'], 2)
        self.assertTrue(result['has_more'])
        self.assertEqual(result['next_offset'], 1)
        self.assertFalse(set(result['rows'][0]) & {'document', 'description', 'outcome', 'conversation_id', 'result_id', 'execution'})
        self.request('update', work_id=a['id'], body={'status': 'todo', 'expected_revision': a['revision'], 'idempotency_key': str(uuid4())})
        before = self.office.db.total_changes
        refreshed = self.request('block_rows', work_id=task['id'], block_id=block_id)
        self.assertEqual(refreshed['total'], 1)
        self.assertEqual(self.office.db.total_changes, before)
        self.assertEqual(self.item(task['id'])['document']['content'][0]['attrs'], {'viewId': view['id']})

    def test_view_whitelists_and_foreign_references_are_rejected(self):
        for config in ({'filters': [{'field': 'conversation_id', 'operator': 'equals', 'value': 'x'}]},
                       {'sort': [{'field': 'title', 'direction': 'raw SQL'}]}, {'filters': [{'field': 'title', 'operator': 'eval', 'value': 'x'}]},
                       {'visible_properties': [str(uuid4())]}, {'calendar_date_field': []}):
            self.assert_error('invalid_change', self.view, config=config)
        foreign = self.office.request('office_work_views_create', ORG_B, AGENT_B, actor_id=USER_A,
                                      body={'name': 'Outra org', 'idempotency_key': str(uuid4())})['item']
        self.assert_error('not_found', self.create, document={'type': 'doc', 'content': [{'type': 'linkedWorkView', 'attrs': {'viewId': foreign['id']}}]})
        task = self.create()
        self.assert_error('not_found', self.office.request, 'office_work_page_get', ORG_B, AGENT_B, actor_id=USER_A, work_id=task['id'])
        self.assert_error('not_found', self.office.request, 'office_work_block_rows', ORG_B, AGENT_B, actor_id=USER_A, work_id=task['id'], block_id=str(uuid4()))

    def test_pdf_refs_stay_scoped_during_block_edits(self):
        task = self.create()
        pdf = self.upload(task)
        result = self.change(task, [{'op': 'insert', 'parent_id': None, 'after_id': None,
            'block': {'type': 'fileAttachment', 'attrs': {'attachmentId': pdf['id']}}}])
        self.assertEqual(result['document']['content'][0]['attrs']['attachmentId'], pdf['id'])
        other = self.create()
        self.assert_error('not_found', self.change, other, [{'op': 'insert', 'parent_id': None, 'after_id': None,
            'block': {'type': 'fileAttachment', 'attrs': {'attachmentId': pdf['id']}}}])

    def chat(self, task, bind=True):
        body = {'kind': 'chat', 'profile_ids': ['product-engineer'], 'message': 'Edite a página; texto cliente não é autoridade.', 'idempotency_key': str(uuid4())}
        if bind:
            body['work_page'] = {'work_id': task['id'], 'expected_revision': task['revision']}
        authority = {'role': 'owner', 'members': [{'id': USER_A, 'name': 'Iago'}], 'members_complete': True}
        result = self.office.request('office_create', ORG_A, AGENT_A, actor_id=USER_A, body=body, chat_work_context=authority)
        self.office.tick()
        return body, result['conversation_id']

    def finish_patch(self, task, block_id):
        self.native.complete('Atualização.\n```work-action\n' + json.dumps({'intent': 'patch_blocks', 'work_id': task['id'],
            'expected_revision': task['revision'], 'operations': [{'op': 'replace', 'block_id': block_id, 'block': paragraph('Agente editou')} ]}) + '\n```')
        self.office.tick()

    def test_agent_patch_uses_server_saved_page_and_exact_profile_without_second_execution(self):
        task = self.create(document={'type': 'doc', 'content': [paragraph('Servidor')]})
        block_id = self.page(task)['document']['content'][0]['attrs']['blockId']
        body, conversation = self.chat(task)
        submission = next(call for call in self.native.calls if call[1] == 'POST' and call[2] is None)
        self.assertEqual(submission[0], 'product-engineer')
        trusted = json.loads(submission[4]['instructions'].rsplit('\n', 1)[1])
        self.assertEqual(trusted['trusted_pages'][0]['document']['content'][0]['content'][0]['text'], 'Servidor')
        self.assertEqual(trusted['trusted_pages'][0]['revision'], task['revision'])
        self.finish_patch(task, block_id)
        self.assertEqual(self.item(task['id'])['document']['content'][0]['content'][0]['text'], 'Agente editou')
        self.assertEqual(len(self.native.runs), 1)
        self.restart()
        self.office.tick()
        self.assertEqual(self.item(task['id'])['revision'], task['revision'] + 1)
        authority = {'role': 'owner', 'members': [], 'members_complete': True}
        self.assertEqual(self.office.request('office_create', ORG_A, AGENT_A, actor_id=USER_A, body=body, chat_work_context=authority)['conversation_id'], conversation)

    def test_agent_linked_rows_are_current_scoped_filtered_bounded_and_not_extra_authority(self):
        view = self.view(config={'filters': [{'field': 'quick_view', 'operator': 'equals', 'value': 'mine'},
            {'field': 'status', 'operator': 'equals', 'value': 'waiting'}], 'sort': [{'field': 'title', 'direction': 'asc'}]})
        unavailable, omitted = self.view(name='PRIVATE MOVED VIEW'), self.view(name='Omitted third view')
        tasks = [self.create(title='A' + str(index).zfill(2), status='waiting', assignee_profile_id=None,
                             outcome='PRIVATE OUTCOME', document={'type': 'doc', 'content': [paragraph('PRIVATE BODY')]}) for index in range(12)]
        current = self.request('update', work_id=tasks[0]['id'], body={'title': 'A00 current source',
            'expected_revision': tasks[0]['revision'], 'idempotency_key': str(uuid4())})['item']
        teammate = self.office.request('office_work_create', ORG_A, AGENT_A, actor_id=USER_B,
            body={'title': 'Other member', 'status': 'waiting', 'idempotency_key': str(uuid4())})['item']
        self.office.request('office_work_create', ORG_B, AGENT_B, actor_id=USER_A,
            body={'title': 'PRIVATE OTHER ORG', 'status': 'waiting', 'idempotency_key': str(uuid4())})
        page = self.create(document={'type': 'doc', 'content': [{'type': 'linkedWorkView', 'attrs': {'viewId': row['id']}} for row in (view, unavailable, omitted)]})
        self.office.db.execute('UPDATE office_work_catalog SET organization=? WHERE id=?', (ORG_B, unavailable['id']))
        self.chat(page)
        submission = next(call for call in self.native.calls if call[1] == 'POST' and call[2] is None)
        trusted = json.loads(submission[4]['instructions'].rsplit('\n', 1)[1])
        snapshot = trusted['trusted_pages'][0]
        self.assertEqual(snapshot['linked_views_total'], 3)
        self.assertTrue(snapshot['linked_views_has_more'])
        self.assertEqual(len(snapshot['linked_views']), 2)
        first, missing = snapshot['linked_views']
        self.assertEqual((first['total'], len(first['rows']), first['has_more'], first['truncated']), (12, 10, True, True))
        self.assertEqual(first['rows'][0]['title'], current['title'])
        self.assertFalse(missing['available'])
        self.assertEqual(missing['error'], 'unavailable')
        self.assertIsNone(missing['name'])
        encoded = json.dumps(snapshot['linked_views'])
        for private in ('PRIVATE OTHER ORG', 'PRIVATE MOVED VIEW', 'PRIVATE OUTCOME', 'PRIVATE BODY', 'Other member'):
            self.assertNotIn(private, encoded)
        authority = {'role': 'owner', 'members': [], 'members_complete': True, 'actor_id': USER_B}
        other_context = self.office.chat_work.bind_page((ORG_A, AGENT_A, USER_B), authority,
            {'work_id': page['id'], 'expected_revision': page['revision']})
        self.assertEqual([row['id'] for row in other_context['pages'][0]['linked_views'][0]['rows']], [teammate['id']])
        # Seeing a row does not authorize editing its document.
        row_block = self.page(current)['document']['content'][0]['attrs']['blockId']
        self.finish_patch(current, row_block)
        action = self.office.db.execute('SELECT * FROM office_chat_work_actions ORDER BY created DESC LIMIT 1').fetchone()
        self.assertEqual((action['state'], action['error']), ('failed', 'work_revision_conflict'))

    def test_linked_context_serialized_budget_includes_metadata_and_whole_rows(self):
        definitions = [self.request('properties_create', body={'name': 'Text ' + str(index), 'type': 'text',
            'idempotency_key': str(uuid4())})['item'] for index in range(8)]
        large = self.create(title='L' * 160, status='waiting', property_values={prop['id']: 'x' * 1900 for prop in definitions})
        view = self.view(name='V' * 160, config={'filters': [{'field': 'status', 'operator': 'equals', 'value': 'waiting'}]})
        empty = self.view(name='E' * 160, config={'filters': [{'field': 'status', 'operator': 'equals', 'value': 'cancelled'}]})
        task = self.create(document={'type': 'doc', 'content': [{'type': 'linkedWorkView', 'attrs': {'viewId': row['id']}} for row in (view, empty)]})
        result = self.office.work_blocks.linked_context((ORG_A, AGENT_A, USER_A), self.page(task))
        self.assertLessEqual(len(json.dumps(result, ensure_ascii=True).encode()), 16384)
        self.assertEqual(result['linked_views'][0]['total'], 1)
        self.assertEqual(result['linked_views'][0]['rows'], [])
        self.assertTrue(result['linked_views'][0]['has_more'])
        self.assertTrue(result['linked_views'][0]['truncated'])
        self.assertTrue(result['linked_views'][1]['available'])
        self.assertFalse(result['linked_views'][1]['has_more'])
        self.assertEqual(self.item(large['id'])['property_values'], {prop['id']: 'x' * 1900 for prop in definitions})
        canonical = self.page(task)
        resolver = self.office.work_blocks.rows
        def changed_page(*args, **kwargs):
            return resolver(*args, **kwargs) | {'revision': task['revision'] + 1}
        with patch.object(self.office.work_blocks, 'rows', side_effect=changed_page):
            changed = self.office.work_blocks.linked_context((ORG_A, AGENT_A, USER_A), canonical)
        self.assertTrue(all(not view['available'] and not view['rows'] and view['name'] is None for view in changed['linked_views']))


    def test_agent_without_bound_page_or_with_concurrent_changes_cannot_patch(self):
        for bind in (False, True):
            task = self.create(document={'type': 'doc', 'content': [paragraph('Original')]})
            block_id = self.page(task)['document']['content'][0]['attrs']['blockId']
            self.chat(task, bind=bind)
            if bind:
                self.request('update', work_id=task['id'], body={'title': 'Outro membro', 'expected_revision': task['revision'], 'idempotency_key': str(uuid4())})
            self.finish_patch(task, block_id)
            self.assertEqual(self.item(task['id'])['document']['content'][0]['content'][0]['text'], 'Original')
            action = self.office.db.execute('SELECT * FROM office_chat_work_actions ORDER BY created DESC LIMIT 1').fetchone()
            self.assertEqual((action['state'], action['error']), ('failed', 'work_revision_conflict'))


class WorkBlockApiTests(unittest.TestCase):
    setUp = api_fixtures.WorkApiTests.setUp
    tearDown = api_fixtures.WorkApiTests.tearDown
    headers = api_fixtures.WorkApiTests.headers
    upstream = api_fixtures.WorkApiTests.upstream
    path = api_fixtures.WorkApiTests.path

    def test_new_routes_preserve_actor_and_scope_and_viewer_cannot_patch(self):
        work_id, block_id = str(uuid4()), str(uuid4())
        for suffix, operation in [('/page', 'office_work_page_get'), ('/blocks/' + block_id + '/rows', 'office_work_block_rows')]:
            response = self.client.get(self.path('/' + work_id + suffix), headers=self.headers())
            self.assertEqual(response.status_code, 200)
            self.assertFalse(response.json()['capabilities']['patch_blocks'])
            self.assertEqual(self.action_calls[-1][0][0], operation)
            self.assertEqual(self.action_calls[-1][1]['work_id'], work_id)
        path = self.path('/' + work_id + '/blocks')
        headers = self.headers() | {'Origin': 'http://127.0.0.1:4187'}
        body = {'expected_revision': 1, 'idempotency_key': str(uuid4()), 'operations': [{'op': 'remove', 'block_id': block_id}]}
        self.assertEqual(self.client.patch(path, headers=headers, json=body).status_code, 403)
        with patch.object(self.gateway, 'require_operator'):
            self.assertEqual(self.client.patch(path, headers=headers, json=body).status_code, 200)
        self.assertEqual(self.action_calls[-1][0][0], 'office_work_blocks_patch')
        self.assertEqual(self.action_calls[-1][1]['body'], body)
        self.assertEqual(self.action_calls[-1][1]['actor_id'], USER_A)
        self.assertEqual(self.client.patch(path, headers=self.headers(), json=body).status_code, 400)
        self.assertEqual(self.client.get(self.path('/' + work_id + '/page'), headers=self.headers('token-b')).status_code, 404)
