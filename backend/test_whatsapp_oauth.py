import unittest

from backend.whatsapp_oauth import active_integrations_request, direct_request, natural_google_super_disconnect_request


class WhatsAppOAuthRequestsTests(unittest.TestCase):
    def test_recognizes_only_standalone_active_integration_questions(self):
        for message in (
            'Quais integrações estão ativas?',
            'QUAIS INTEGRACOES ESTAO ATIVAS?',
            'Steve, quais são as minhas integrações conectadas, por favor?',
            'Por favor, pode me mostrar as integrações que estão ativas?',
            'Quais integrações eu tenho conectadas?',
            'Integrações ativas',
        ):
            with self.subTest(message=message):
                self.assertTrue(active_integrations_request(message))
                self.assertIsNone(direct_request(message))
        for message in (
            'Quais integrações posso conectar?',
            'Listar contas do Google Super',
            'Quais integrações estão ativas? Desconecte o Gmail.',
            'Explique como ver minhas integrações ativas.',
        ):
            with self.subTest(message=message):
                self.assertFalse(active_integrations_request(message))

    def test_recognizes_a_natural_google_super_disconnect_with_a_literal_alias(self):
        cases = {
            'o google super “pessoal” que quero desconectar': 'pessoal',
            'quero desconectar o Google Super pessoal': 'pessoal',
            'consegue desconectar a minha conta pessoal do Google Super? foi um teste': 'pessoal',
            'Steve, por favor, desvincule o Google Workspace conta com o apelido “Trabalho-2”.': 'trabalho-2',
            "Você pode remover a conexão 'trabalho_2' do GoogleSuper, por favor?": 'trabalho_2',
            'A minha conta pessoal do Google Super que eu preciso desvincular.': 'pessoal',
            'Quero remover a conta de apelido principal do Google Super.': 'principal',
            'Pode desconectar a conta “principal” do Google Super?': 'principal',
        }
        for message, alias in cases.items():
            with self.subTest(message=message):
                self.assertEqual(natural_google_super_disconnect_request(message), (True, (alias,)))

    def test_recognizes_when_the_user_has_yet_to_name_the_alias_or_provider(self):
        for message in (
            'Pode remover o Google Super?',
            'Quero desconectar a minha conta do Google Super.',
            'Google Super que quero desvincular.',
            'Quero desconectar a conta principal do Google Super.',
        ):
            with self.subTest(message=message):
                self.assertEqual(natural_google_super_disconnect_request(message), (True, ()))
        for message in ('Pode desconectar ele?', 'Quero desvincular essa conta.'):
            with self.subTest(message=message):
                self.assertEqual(natural_google_super_disconnect_request(message), (False, ()))

    def test_natural_disconnect_ignores_negations_instructions_reports_and_other_tasks(self):
        for message in (
            'Não quero desconectar o Google Super pessoal.',
            'Desconecta o Google Super nao.',
            'Quero desconectar o Google Super pessoal? não, deixa conectado.',
            'Como faço para desconectar o Google Super pessoal?',
            'Me ensine a desconectar o Google Super pessoal.',
            'Já desconectei o Google Super pessoal.',
            'Era o Google Super pessoal que quero desconectar?',
            'Anote: desconectar a conta pessoal do Google Super amanhã.',
            'Quero remover uma tarefa da conta pessoal do Google Super.',
            'Quero remover ele.',
            'Quero remover Google Super tarefa.',
            'Desconectar Google Super pessoal e apagar a planilha.',
            'Desconectar Google Super pessoal ou trabalho.',
            'Desconectar Google Super pessoal e Gmail.',
            'Desconectar Google Super contato@example.org.',
            'Desconectar Google Super https://example.org.',
            'Desconectar Google Super “token”.',
            'Desconectar minha conta pessoal do Gmail.',
            'Confirmo desconectar a conta pessoal do Google Super.',
        ):
            with self.subTest(message=message):
                self.assertIsNone(natural_google_super_disconnect_request(message))

    def test_explicit_additional_account_commands_keep_their_alias(self):
        cases = {
            'Steve, quero adicionar outra conta do Google Super com o apelido Trabalho_2.':
                ('add', 'googlesuper', 'trabalho_2'),
            'Conecte uma conta adicional no Google Workspace como pessoal': ('add', 'googlesuper', 'pessoal'),
            'Adicionar outra conta do Google Super': ('add', 'googlesuper', None),
            'Adicionar outra conta do Gmail como contato@example.org': ('add', 'gmail', None),
            'Listar contas do Google Super': ('list_accounts', 'googlesuper', None),
            'Status da conta trabalho_2 do Google Super': ('status_account', 'googlesuper', 'trabalho_2'),
            'Status da conta “trabalho_2” do Google Super': ('status_account', 'googlesuper', 'trabalho_2'),
            'Já autorizei a conta trabalho_2 do Google Super.': ('status_account', 'googlesuper', 'trabalho_2'),
            'Desconectar a conta trabalho_2 do Google Super': ('ask_disconnect_account', 'googlesuper', 'trabalho_2'),
            'Confirmo desconectar a conta trabalho_2 do Google Super?':
                ('ask_disconnect_account', 'googlesuper', 'trabalho_2'),
            'Confirmo desconectar a conta trabalho_2 do Google Super.':
                ('disconnect_account', 'googlesuper', 'trabalho_2'),
            'Confirmo desconectar a conta trabalho_2 do Google Super e do Gmail':
                ('disconnect_account', None, 'trabalho_2'),
            'Status da conta principal do https://example.org': ('status_account', None, 'principal'),
        }
        for message, expected in cases.items():
            with self.subTest(message=message):
                self.assertEqual(direct_request(message), expected)

    def test_catalog_names_and_slugs_keep_the_typed_reference(self):
        cases = {
            'Steve, conecta o OneDrive': ('link', 'OneDrive'),
            'Quero conectar Todoist.': ('link', 'Todoist'),
            'Quero integrar o _1password': ('link', '_1password'),
            'Quero adicionar uma integração com C++': ('link', 'C++'),
            'Quero conectar X (Twitter)': ('link', 'X (Twitter)'),
            'Quero conectar Monday.com': ('link', 'monday'),
            'Pode me enviar o link de conexão com Microsoft Teams?': ('link', 'Microsoft Teams'),
            'Me manda o link para conectar o microsoft_teams': ('link', 'microsoft_teams'),
            'Já autorizei o Todoist': ('status', 'Todoist'),
            'Verifique a autorização do microsoft_teams': ('status', 'microsoft_teams'),
            'Status da conexão com Todoist': ('status', 'Todoist'),
            'O Microsoft Teams já está conectado?': ('status', 'Microsoft Teams'),
            'Verifica se o OneDrive tá conectado?': ('status', 'OneDrive'),
            'Desconecta o Todoist': ('ask_disconnect', 'Todoist'),
            'Quero trocar de conta no OneDrive': ('ask_disconnect', 'OneDrive'),
            'Confirmo desconectar Microsoft Teams.': ('disconnect', 'Microsoft Teams'),
            'Confirmo desconectar “microsoft_teams”': ('disconnect', 'microsoft_teams'),
        }
        for message, expected in cases.items():
            with self.subTest(message=message):
                self.assertEqual(direct_request(message), expected)

    def test_keeps_existing_alias_and_clarification_tuples(self):
        cases = {
            'Me manda o link para conectar o ClickUp': ('link', 'clickup'),
            'Por favor, conecte planilhas do Google': ('link', 'googlesheets'),
            'Quero conectar a minha conta do Calendário': ('link', 'googlecalendar'),
            'Confira a conexão do Git Hub': ('status', 'github'),
            'Quero reconectar meu Google Mail, por favor': ('link', 'gmail'),
            'Quero conectar ClickUp e Gmail': ('link', None),
            'Já autorizei o Slack e o Notion': ('ask_status', None),
            'Já autorizei.': ('status', None),
            'Confirme a conexão.': ('status', None),
            'Confirmo desconectar o ClickUp': ('disconnect', 'clickup'),
            'Quero conectar Google Super': ('link', 'Google Super'),
        }
        for message, expected in cases.items():
            with self.subTest(message=message):
                self.assertEqual(direct_request(message), expected)

    def test_distinguishes_new_email_from_an_explicit_drive_request(self):
        self.assertEqual(direct_request('steve quero te conectar a um novo email'), ('link', None))
        self.assertEqual(
            direct_request('quero adicionar um email adicional o drive dele, para acessar tudo que esta nele'),
            ('link', 'googledrive'),
        )
        self.assertEqual(
            direct_request('Quero adicionar o Drive de outra conta Google'), ('link', 'googledrive'),
        )

    def test_filters_account_addresses_urls_and_obvious_credentials_from_references(self):
        cases = {
            'Conectar Google Drive da conta pessoa@example.com': ('link', 'googledrive'),
            'Conectar Microsoft Teams com o e-mail pessoa@example.com': ('link', 'Microsoft Teams'),
            'Quero conectar pessoa@gmail.com': ('link', None),
            'Quero conectar https://example.com': ('link', None),
            'Quero conectar example.com': ('link', None),
            'Quero conectar https://monday.com': ('link', None),
            'Quero conectar sk-example-secret-123456789': ('link', None),
            'Quero conectar a1b2c3d4e5f678901234abcd': ('link', None),
            'Quero conectar Todoist token example': ('link', None),
            'Quero conectar Todoist (token example)': ('link', None),
            'Quero conectar ' + 'x' * 101: ('link', None),
            'Já autorizei pessoa@example.com': None,
            'Confirmo desconectar microsoft_teams token=example': None,
            'Confirmo desconectar Todoist e OneDrive': None,
            'Confirmo desconectar Todoist?': None,
        }
        for message, expected in cases.items():
            with self.subTest(message=message):
                self.assertEqual(direct_request(message), expected)

    def test_leaves_task_requests_and_unrelated_authorizations_to_the_agent(self):
        for message in (
            'Já autorizei a compra',
            'Já autorizei o pagamento',
            'Mande o link da tarefa do ClickUp',
            'Crie uma tarefa no Todoist',
            'Quero adicionar uma tarefa no Google Drive',
            'Conecta a tarefa no ClickUp',
            'Conectar ClickUp e mover uma tarefa',
            'Reconectei o ClickUp, consegue criar uma tarefa?',
            'Confira a tarefa conectada ao Todoist',
            'Já autorizei o Slack, envie a mensagem',
        ):
            with self.subTest(message=message):
                self.assertIsNone(direct_request(message))
