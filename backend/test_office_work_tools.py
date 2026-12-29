"""The agent finds, reads and creates in the Espaço de trabalho with the access of who asked, never more."""
import json
import time
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

from backend import office_work_tools as tools, test_office_channels as channel_fixtures, test_office_chat_work as chat_fixtures
from backend.member_access import REVOKED
from backend.office_connected_tools import OfficeConnectedTools
from backend.operations import BrokerError
from backend.test_office_work_reading import Work, paragraph
from backend.test_platform import AGENT_A, ORG_A, USER_A, USER_B
from backend.work_document import document, plain_text
from backend.work_markdown import from_markdown


class Tool(Work):
    def ready(self):
        self.sut = OfficeConnectedTools(self.office.db.execute('PRAGMA database_list').fetchone()['file'], Mock(), None, tools.OfficeWorkTools(self.office))

    def running(self):
        """The request the agent is answering now."""
        self.office.tick()
        return self.office.db.execute("SELECT * FROM office_runs WHERE attempts>0 AND status IN ('queued','running') ORDER BY created DESC").fetchone()

    def use(self, action=None, session=None, profile=None, **arguments):
        run = self.run_now
        return self.sut.request('workspace_tool', None, None, session_id=session or run['native_session'], profile_id=profile or run['profile'],
                                action=action, arguments=arguments)

    def count(self, table='office_workspace_pages'):
        return self.office.db.execute(f'SELECT count(*) FROM {table}').fetchone()[0]

    def page(self, title, text='', actor=USER_A, **body):
        content = {'document': {'type': 'doc', 'content': [paragraph(text)]}} if text else {}
        return self.make('workspace_pages_create', {'title': title} | content | body, actor)

    def titles(self, result):
        return [item['cartao'][1:].split(']')[0] for item in result['encontrados']]


def card(kind, item):
    return tools.card(kind, item['id'], item.get('title') or item['name'])


class DirectToolTests(Tool, unittest.TestCase):
    tearDown = chat_fixtures.ChatWorkTests.tearDown
    request = chat_fixtures.ChatWorkTests.request
    authority = chat_fixtures.ChatWorkTests.authority
    create = chat_fixtures.ChatWorkTests.create

    def setUp(self):
        chat_fixtures.ChatWorkTests.setUp(self)
        self.ready()
        self.create(message='Organize os documentos')
        self.run_now = self.running()

    def test_without_an_action_it_tells_what_exists(self):
        told = self.use()
        self.assertEqual([action['acao'] for action in told['acoes']], list(tools.ACTIONS))
        self.assertIn('desconhecida', self.use('excluir')['erro'])
        self.assertIn('não aceita: cor', self.use('procurar', cor='azul')['erro'])
        # The agent hears of the tool in the instructions of the request.
        self.assertIn(tools.HINT, next(call[4] for call in self.native.calls if call[1] == 'POST')['instructions'])

    def test_finds_by_title_first_and_then_by_text_only_what_the_person_sees(self):
        area = self.page('Áreas')
        self.page('Guia', 'Regras de reembolso de viagem', parent_id=area['id'])
        self.page('Política de Reembolso')
        self.closed('Reembolso da diretoria', USER_B)
        self.closed('Reembolso meu')
        self.make('create', {'title': 'Conferir valores', 'description': 'Ver o reembolso de maio'})
        base = self.make('workspace_databases_create', {'name': 'Despesas', 'properties': [{'id': str(uuid4()), 'name': 'Tipo', 'type': 'text', 'options': []}]})
        prop = base['properties'][0]['id']
        self.make('workspace_databases_record_create', {'title': 'Hotel', 'values': {prop: 'Reembolso parcial'}}, database_id=base['id'])
        found = self.use('procurar', texto='REEMBOLSO')
        self.assertEqual(self.titles(found), ['Reembolso meu', 'Política de Reembolso', 'Hotel', 'Conferir valores', 'Guia'])
        self.assertEqual(found['encontrados'][4]['fica_em'], ['Áreas'])
        self.assertEqual(found['encontrados'][3]['situacao'], 'A fazer')
        self.assertEqual(self.titles(self.use('procurar', texto='reembolso politica')), ['Política de Reembolso'])
        self.assertEqual(self.titles(self.use('procurar', texto='reembolso', tipo='tarefa')), ['Conferir valores'])
        self.assertEqual(self.titles(self.use('procurar', texto='tipo', tipo='base')), ['Despesas'])
        self.assertEqual(self.titles(self.use('procurar', tipo='pagina'))[0], 'Hotel')
        self.assertIn('Nada encontrado', self.use('procurar', texto='diretoria xyz')['aviso'])
        with patch.object(tools, 'MAX_FOUND', 2):
            self.assertIn('mais resultados', self.use('procurar', texto='reembolso')['aviso'])
        # With little room, the newest texts are the ones opened, whatever their kind.
        with patch.object(tools, 'MAX_SCAN', 1):
            found = self.use('procurar', texto='reembolso')
            self.assertEqual((self.titles(found)[2:], 'mais antigos' in found['aviso']), (['Hotel'], True))

    def test_reads_an_item_by_its_card(self):
        page = self.page('Guia', 'Chegar às 8h')
        read = self.use('ler', item=card('page', page))
        self.assertEqual((read['titulo'], read['texto'], read['cartao']), ('Guia', 'Chegar às 8h', f"[Guia](#work/pages/{page['id']})"))
        for closed in (self.closed('Contratos', USER_B), {'id': str(uuid4()), 'title': 'Nada'}):
            refused = self.use('ler', item=card('page', closed))
            self.assertEqual(refused, {'erro': tools.REASONS['not_found']})
        for wrong in (None, 'Guia', page['id'], card('page', page) * 2 + card('page', area := self.page('Outra')), 7):
            self.assertIn('cartao', self.use('ler', item=wrong)['erro'])
        self.assertTrue(area)

    def test_reads_a_long_database_in_parts(self):
        base = self.make('workspace_databases_create', {'name': 'Lista', 'description': 'Tudo'})
        for index in range(53):
            self.make('workspace_databases_record_create', {'title': f'Item {index}'}, database_id=base['id'])
        first = self.use('ler', item=card('database', base))
        rest = self.use('ler', item=card('database', base), inicio=first['proximo_inicio'])
        self.assertEqual((len(first['registros']), [row['titulo'] for row in rest['registros']], 'proximo_inicio' in rest),
                         (50, ['Item 50', 'Item 51', 'Item 52'], False))
        self.assertEqual(self.use('ler', item=rest['registros'][0]['cartao'])['fica_em'], ['Lista'])
        self.assertIn('inicio', self.use('ler', item=card('database', base), inicio=-1)['erro'])

    def test_creates_a_page_for_the_company_or_only_for_who_asked(self):
        for missing in ({}, {'quem_ve': 'todos'}):
            self.assertIn('quem_ve', self.use('criar_pagina', titulo='Guia', **missing)['erro'])
        self.assertEqual(self.count(), 0)
        made = self.use('criar_pagina', titulo='Guia [2027]', texto='# Chegada\n- [ ] Crachá\n\n| Dia | Hora |\n|---|---|\n| 1 | 8h |', quem_ve='empresa')
        self.assertEqual((made['criado'], made['quem_ve']), ('Guia [2027]', 'toda a empresa'))
        self.assertRegex(made['cartao'], r'^\[Guia 2027\]\(#work/pages/[0-9a-f-]{36}\)$')
        page = made['cartao'].rpartition('/')[2][:-1]
        saved = self.office.workspace_pages.get((ORG_A, AGENT_A, USER_B), page)['item']
        self.assertEqual([block['type'] for block in saved['document']['content']], ['heading', 'taskList', 'table'])
        mine = self.use('criar_pagina', titulo='Folha', dentro_de=made['cartao'], quem_ve='so_quem_pediu')
        self.assertEqual(mine['quem_ve'], 'só quem pediu')
        with self.assertRaises(BrokerError):
            self.office.workspace_pages.get((ORG_A, AGENT_A, USER_B), mine['cartao'].rpartition('/')[2][:-1])
        # Under a restricted page nothing becomes open.
        below = self.use('criar_pagina', titulo='Anexo', dentro_de=mine['cartao'], quem_ve='empresa')
        self.assertEqual(below['quem_ve'], 'só quem pediu')
        shared = self.make('workspace_pages_create', {'title': 'Dupla', 'access': {'readers': [USER_A, USER_B], 'editors': [USER_B]}}, USER_B)
        self.assertEqual(self.use('criar_pagina', titulo='X', dentro_de=card('page', shared), quem_ve='empresa')['erro'], tools.REASONS['workspace_access_read_only'])
        # A page for everyone may not point to one that not everyone opens.
        self.assertEqual(self.use('criar_pagina', titulo='Índice', texto=mine['cartao'], quem_ve='empresa')['erro'], tools.REASONS['workspace_access_conflict'])
        self.assertEqual(self.count(), 4)

    def test_the_same_call_in_the_same_request_creates_once(self):
        call = dict(titulo='Guia', texto='Oi', quem_ve='empresa')
        self.assertEqual(self.use('criar_pagina', **call), self.use('criar_pagina', **call))
        self.assertEqual(self.count(), 1)
        self.use('criar_pagina', **call | {'texto': 'Outro'})
        self.assertEqual(self.count(), 2)

    def test_creates_a_database_with_its_records(self):
        columns = [{'nome': 'Situação', 'tipo': 'opcao', 'opcoes': ['Ideia']}, {'nome': 'Dia', 'tipo': 'data'}, {'nome': 'Valor', 'tipo': 'numero'},
                   {'nome': 'Áreas', 'tipo': 'opcoes'}, {'nome': 'Pago', 'tipo': 'caixa'}]
        records = [{'titulo': 'Feira', 'campos': {'situacao': 'Confirmado', 'Dia': '2027-03-01', 'Valor': 10.5, 'Áreas': ['Vendas', 'RH'], 'Pago': False}, 'texto': '**Levar** crachá'},
                   {'titulo': 'Jantar', 'campos': {'Dia': 'amanhã'}}, {'titulo': 'Café', 'campos': {'Cor': 'azul'}}, {'titulo': 'Almoço', 'campos': {'Dia': None}}]
        made = self.use('criar_base', nome='Eventos', descricao='De 2027', colunas=columns, registros=records, quem_ve='empresa')
        self.assertEqual((made['registros_criados'], made['quem_ve']), (2, 'toda a empresa'))
        self.assertEqual([(item['registro'], item['motivo']) for item in made['registros_recusados']],
                         [('Jantar', 'A coluna "Dia" espera uma data como 2027-01-31.'),
                          ('Café', 'A base não tem a coluna "Cor". Colunas: Situação, Dia, Valor, Áreas, Pago.')])
        read = self.use('ler', item=made['cartao'])
        self.assertEqual(read['registros'][0]['campos'], {'Situação': 'Confirmado', 'Dia': '2027-03-01', 'Valor': 10.5, 'Áreas': ['Vendas', 'RH'], 'Pago': False})
        self.assertEqual(read['colunas'][0], {'nome': 'Situação', 'opcoes': ['Ideia', 'Confirmado']})
        self.assertEqual(self.use('ler', item=made['cartoes_dos_registros'][0])['texto'], 'Levar crachá')
        self.use('criar_base', nome='Eventos', descricao='De 2027', colunas=columns, registros=records, quem_ve='empresa')
        self.assertEqual(self.count('office_workspace_database_items'), 3)
        more = self.use('adicionar_registros', base=made['cartao'], registros=[{'titulo': 'Palestra', 'campos': {'Situação': 'Ideia'}}, {'titulo': 'Show', 'campos': {'Situação': 'Talvez'}}])
        self.assertEqual((more['registros_criados'], more['registros_recusados'][0]['motivo']), (1, 'A coluna "Situação" espera uma destas opções: Ideia, Confirmado.'))

    def test_wrong_fields_are_explained_and_nothing_is_created(self):
        page = dict(titulo='Guia', quem_ve='empresa')
        base = dict(nome='Base', quem_ve='empresa')
        for action, given, said in (
                ('criar_pagina', page | {'titulo': ' '}, 'titulo'), ('criar_pagina', page | {'titulo': 'x' * 161}, '160'),
                ('criar_pagina', page | {'texto': 'palavra ' * 2500}, 'grande demais'), ('criar_pagina', page | {'texto': 'x' * 33000}, '32000'),
                ('criar_pagina', page | {'texto': ['a']}, 'texto'), ('criar_pagina', page | {'titulo': 'a\x00'}, 'inválidos'), ('criar_pagina', page | {'titulo': '\ud800'}, 'inválidos'),
                ('criar_pagina', page | {'dentro_de': 'Áreas'}, 'cartao'),
                ('criar_base', base | {'colunas': [{'nome': 'A', 'tipo': 'cor'}]}, 'Tipos'), ('criar_base', base | {'colunas': [{'nome': 'A', 'tipo': 'texto'}, {'nome': 'á', 'tipo': 'data'}]}, 'repetida'),
                ('criar_base', base | {'colunas': [{'nome': 'A', 'tipo': 'texto', 'opcoes': ['x']}]}, 'opcoes'), ('criar_base', base | {'registros': [{'nome': 'x'}]}, 'registro 1'),
                ('criar_base', base | {'registros': [{'titulo': 'x'}] * 101}, '100'), ('adicionar_registros', {'base': '#work/databases/1', 'registros': []}, 'cartao')):
            with self.subTest(said=said, action=action):
                self.assertIn(said, self.use(action, **given)['erro'])
        self.assertEqual((self.count(), self.count('office_workspace_database_items')), (0, 0))

    def test_only_the_running_request_of_this_agent_opens_it(self):
        for wrong in ({'session': 'office_' + 'f' * 64}, {'session': 'outra'}, {'profile': 'default' if self.run_now['profile'] != 'default' else 'comercial'}):
            with self.assertRaises(BrokerError):
                self.use(**wrong)
        with self.assertRaises(BrokerError):
            self.sut.request('workspace_tool', ORG_A, AGENT_A, session_id=self.run_now['native_session'], profile_id=self.run_now['profile'], action=None, arguments={})
        # Without the workspace, as in an older panel, the operation does not exist.
        with self.assertRaises(BrokerError):
            OfficeConnectedTools('x', Mock()).request('workspace_tool', None, None, session_id=self.run_now['native_session'], profile_id=self.run_now['profile'])
        self.office.db.execute("UPDATE office_runs SET status='cancelled'")
        with self.assertRaises(BrokerError):
            self.use('procurar')

    def test_who_lost_the_access_uses_nothing(self):
        self.office.member_access = Mock(role=Mock(return_value='viewer'))
        self.assertEqual(self.use('criar_pagina', titulo='Guia', quem_ve='empresa'), {'erro': tools.REASONS[REVOKED]})
        self.assertEqual(self.use(), {'erro': tools.REASONS[REVOKED]})
        self.office.member_access.role.assert_called_with(ORG_A, AGENT_A, USER_A)
        self.office.member_access.role.return_value = 'operator'
        self.assertIn('criado', self.use('criar_pagina', titulo='Guia', quem_ve='empresa'))

    def test_stopping_the_request_stops_what_is_left_to_create(self):
        saved, office = self.office.workspace_databases.mutate, self.office

        def mutate(context, kind, body, *args):
            result = saved(context, kind, body, *args)
            if body.get('title') == 'Item 1':
                office.db.execute("UPDATE office_runs SET status='cancelled'")
            return result
        with patch.object(self.office.workspace_databases, 'mutate', mutate):
            self.assertEqual(self.use('criar_base', nome='Lista', registros=[{'titulo': f'Item {n}'} for n in range(5)], quem_ve='empresa'), {'erro': 'O pedido foi encerrado.'})
        self.assertEqual(self.count('office_workspace_database_items'), 3)

    def test_an_unexpected_failure_tells_nothing_of_the_inside(self):
        with patch.object(self.office.workspace_pages, 'mutate', side_effect=ValueError('segredo')), patch('sys.stderr') as log:
            self.assertEqual(self.use('criar_pagina', titulo='Guia', quem_ve='empresa'), {'erro': 'Não foi possível concluir agora.'})
        said = ''.join(call.args[0] for call in log.write.call_args_list)
        self.assertIn('ValueError', said)
        self.assertNotIn('segredo', said)


class ChannelToolTests(Tool, unittest.TestCase):
    ask, post, view = (getattr(channel_fixtures.ChannelTests, name) for name in ('ask', 'post', 'view'))
    tearDown = channel_fixtures.ChannelTests.tearDown

    def setUp(self):
        channel_fixtures.ChannelTests.setUp(self)
        self.ready()
        self.post('Organize', mentions=['default'])
        self.run_now = self.running()

    def test_in_a_channel_only_what_the_whole_company_sees(self):
        mine, opened = self.closed('Salários'), self.page('Guia', 'Sobre salários')
        self.assertEqual(self.titles(self.use('procurar', texto='salarios')), ['Guia'])
        for action, given in (('ler', {'item': card('page', mine)}), ('criar_pagina', {'titulo': 'X', 'dentro_de': card('page', mine)})):
            refused = self.use(action, **given)
            self.assertIn('restrito', refused['erro'])
            self.assertNotIn('Salários', json.dumps(refused, ensure_ascii=False))
        self.assertIn('toda a empresa', self.use('criar_pagina', titulo='X', quem_ve='so_quem_pediu')['erro'])
        made = self.use('criar_pagina', titulo='Resumo', dentro_de=card('page', opened))
        self.assertEqual((made['quem_ve'], self.count()), ('toda a empresa', 3))
        self.assertIn(tools.HINT, next(call[4] for call in self.native.calls if call[1] == 'POST')['instructions'])
        closed = self.make('workspace_databases_create', {'name': 'Folha', 'access': {'readers': [USER_A], 'editors': [USER_A]}})
        self.assertIn('restrito', self.use('adicionar_registros', base=card('database', closed), registros=[{'titulo': 'x'}])['erro'])

    def test_the_accounts_stay_out_of_the_channel(self):
        with self.assertRaises(BrokerError):
            self.sut.request('integration_read_tools', None, None, session_id=self.run_now['native_session'], profile_id='default')


class MarkdownTests(unittest.TestCase):
    def types(self, text):
        return [block['type'] for block in document(from_markdown(text))['content']]

    def test_the_usual_marks_become_blocks(self):
        self.assertEqual(self.types('# A\ntexto\n- a\n1. b\n- [x] c\n> d\n\n---\n```\ne\n```\n#work/pages/11111111-1111-4111-8111-111111111111'),
                         ['heading', 'paragraph', 'bulletList', 'orderedList', 'taskList', 'blockquote', 'horizontalRule', 'codeBlock', 'workspacePageLink'])
        self.assertIsNone(from_markdown(' \n '))
        self.assertEqual(plain_text(from_markdown('a **b** _c_ ~~d~~ `e*` [f](https://g.test) 2*3*4 nome_do_campo')), 'a b c d e* f (https://g.test) 2*3*4 nome_do_campo')

    def test_code_notices_summary_and_the_fourth_title(self):
        found = document(from_markdown('#### Quarto\n[TOC]\n```Python\nif a:\n    b()\n\n# fim\n```\n> [!WARNING] Cuidado\n> com isto\n\n> 💡 Uma ideia\n> - a\n\n> [!TIP]\n> # Título\n\n> citação'))['content']
        self.assertEqual([(block['type'], block.get('attrs')) for block in found], [
            ('heading', {'level': 4}), ('workspaceToc', None), ('codeBlock', {'language': 'python'}), ('workspaceCallout', {'emoji': '⚠️', 'color': 'yellow_background'}),
            ('workspaceCallout', {'emoji': '💡', 'color': 'gray_background'}), ('workspaceCallout', {'emoji': '✅', 'color': 'green_background'}), ('blockquote', None)])
        self.assertEqual(found[2]['content'], [{'type': 'text', 'text': 'if a:\n    b()\n\n# fim'}])
        self.assertEqual([[block['type'] for block in found[index]['content']] for index in (3, 4, 5)], [['paragraph'], ['paragraph', 'bulletList'], ['paragraph', 'heading']])
        self.assertEqual(plain_text({'type': 'doc', 'content': found}),
                         'Quarto\nif a:\n    b()\n\n# fim\n⚠️ Cuidado\ncom isto\n💡 Uma ideia\na\n✅ \nTítulo\ncitação')
        self.assertEqual(self.types('```\n```\n[toc] no meio'), ['codeBlock', 'paragraph'])

    def test_addresses_become_links_when_a_page_accepts_them(self):
        page = '#work/pages/11111111-1111-4111-8111-111111111111'
        found = document(from_markdown(f'veja [o **guia**](https://g.test/a) e https://x.test/b. [aqui]({page}) [nao](javascript:alert)'))['content'][0]['content']
        self.assertEqual([(node['text'], node['marks'][0]['attrs']['href']) for node in found if node.get('marks')],
                         [('o **guia**', 'https://g.test/a'), ('https://x.test/b', 'https://x.test/b'), ('aqui', page)])
        self.assertEqual(found[-1]['text'], ' nao (javascript:alert)')
        self.assertEqual([mark['type'] for mark in document(from_markdown('**[a](https://g.test)**'))['content'][0]['content'][0]['marks']], ['bold', 'link'])

    def test_a_text_with_too_many_links_keeps_the_addresses_as_words(self):
        text = '\n\n'.join(f'[a](https://g.test/{n})' for n in range(260))
        self.assertRaises(BrokerError, document, from_markdown(text))
        found = tools.body_of(text)
        self.assertNotIn('"link"', json.dumps(found))
        self.assertIn('a (https://g.test/259)', plain_text(found))

    def test_nothing_written_disappears(self):
        for text, said in (('## Curso de C#', 'Curso de C#'), ('## Fim ##', 'Fim'), ('```rm -rf``` apaga tudo\nfim', 'rm -rf apaga tudo\nfim'),
                           ('``` isto é texto', '``` isto é texto'), ('|a|b|\n|-|-|\n|1|2|3 extra|', 'a | b\n1 | 2 | 3 extra'), ('use ``x`y`` ok', 'use x`y ok'), ('https://x.test/_next_/*a*', 'https://x.test/_next_/*a'),
                           ('2**10 ou 3**2', '2**10 ou 3**2'), ('__init__ e *.py e *.js', '__init__ e *.py e *.js'), ('**https://x.test/a**, **a *b* c**', 'https://x.test/a, a b c'),
                           ('***a*** **b _c** d_', 'a b _c d_'), ('5 * 3 * 2 ** 2', '5 * 3 * 2 ** 2'), ('~~a **b~~ c**', 'a **b c**')):
            with self.subTest(text=text):
                self.assertEqual(plain_text(document(from_markdown(text))), said + ('*' if said.endswith('*a') else ''))
        wide = '|'.join(f'c{n}' for n in range(30))
        said = plain_text(document(from_markdown(f'{wide}\n{"|".join(["-"] * 30)}\n{wide}')))
        self.assertEqual([said.count(f'c{n}') for n in range(10, 30)], [2] * 20)
        page = '11111111-1111-4111-8111-111111111111'
        self.assertEqual(plain_text(from_markdown(f'[Outro](https://outro.test/#work/pages/{page})')), f'Outro (https://outro.test/#work/pages/{page})')
        self.assertEqual(from_markdown('**a *b***x')['content'][0]['content'], [{'type': 'text', 'text': '**a *b***x'}])

    def test_no_text_holds_the_panel(self):
        size = 32000
        worst = ['# a' + ' ' * size + 'b', '# a' + ' ' * size + '#', '- a\n' + '\n' * size + '  b', ' ' * size + '|\n' + ' ' * size + '|x', '---' + ' ' * size + 'b', '| ' * (size // 2) + '\n' + '|-' * (size // 2),
                 ' ' * size + '- a', '- [ ]' + ' ' * size, '1.' + ' ' * size, '`' * size, '\\' * size, '#work/pages/' * (size // 12)]
        worst += [piece * (size // len(piece)) for piece in ('**a ', '~~a ', '*a ', '_a ', '***a ', '[a](', '[a](b(c)', '[', '> ', '- ', ' - a\n', 'a**', '**a** ', '`a', '``a', 'https://', 'a|', '|a\n|-\n', '```\n', '``a`b ', '``a`', '- a\n\n', '- a\n  - b\n')]
        start = time.process_time()
        for text in worst:
            from_markdown(text)
        # Milliseconds each. The old shapes took from seconds to hours.
        self.assertLess(time.process_time() - start, 10)

    def test_deep_lists_and_long_tables_fit_what_a_page_accepts(self):
        deep = '\n'.join('  ' * level + f'- n{level}' for level in range(12))
        self.assertEqual([word in plain_text(document(from_markdown(deep))) for word in ('n0', 'n11')], [True, True])
        rows = '|A|B|\n|-|-|\n' + '\n'.join(f'|{n}|x|' for n in range(45))
        found = document(from_markdown(rows))['content']
        self.assertEqual([len(table['content']) for table in found], [20, 20, 8])
        self.assertIn('44 | x', plain_text({'type': 'doc', 'content': found}))


if __name__ == '__main__':
    unittest.main()
