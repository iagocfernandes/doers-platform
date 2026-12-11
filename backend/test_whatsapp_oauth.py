import unittest

from backend.whatsapp_oauth import (
    active_integrations_request, direct_request, natural_additional_disconnect_request,
    oauth_provider_clarification, parse_oauth_provider_reply, voice_connection_needs_clarification,
)


class WhatsAppOAuthRequestsTests(unittest.TestCase):
    def test_audio_connection_asks_for_written_details_when_the_transcript_is_uncertain(self):
        for transcript in (
            'E se vi, quero conectar um novo jemeio com a pelido TSE Ago.',
            'Estive, quero integrar o Noção.',
            'Quero conectar Sléqui.',
            'Conectar outro Gmail com a pelido Trabalho.',
            'Conectar Gmail com apelido TSE Ago.',
            'que era o Conector Unotion.',
            'que era o Connictar Unosion.',
        ):
            with self.subTest(transcript=transcript):
                self.assertTrue(voice_connection_needs_clarification(transcript))
        self.assertIsNone(direct_request('E se vi, quero conectar um novo jemeio com a pelido TSE Ago.'))
        self.assertIsNone(direct_request('que era o Conector Unotion.'))

    def test_audio_connection_leaves_unambiguous_requests_and_other_topics_on_their_path(self):
        for transcript in (
            'Quero conectar Gmail com apelido teste iago.',
            'Quero conectar o Google Drive.',
            'Quero conectar uma ferramenta.',
            'Quero conectar Slack ou Notion.',
            'Como faço para conectar Google Drive?',
            'E se vi, não quero conectar jemeio.',
            'Estive, quero criar uma nova tarefa no ClickUp.',
            'E se vi, quero conectar jemeio com token exemplo.',
            'Quero adicionar um novo bolo.',
            'Queria conectar um novo fone.',
            'que era o Conector Unotion?',
            'Que era o conector Notion.',
            'Qual era o Conector Unotion?',
            'Que era o conector Ethernet.',
            'Que era o conector HDMI.',
        ):
            with self.subTest(transcript=transcript):
                self.assertFalse(voice_connection_needs_clarification(transcript))

    def test_natural_connection_requests_keep_the_provider_and_explicit_alias(self):
        original = 'fala steve, quero conectar um novo gmail com apelido “teste iago” pra gente poder fazer alguns teste'
        cases = {
            original: ('add', 'gmail', 'teste-iago'),
            'fala steve  quero conectar um novo gmail com apelido teste iago pra gente poder fazer alguns teste':
                ('add', 'gmail', 'teste-iago'),
            'Olá Steve! Eu queria vincular outra conta do Slack com o apelido “Área de Criação”.':
                ('add', 'slack', 'area-de-criacao'),
            'Você consegue adicionar uma conta extra de Microsoft Teams chamada Vendas_Norte?':
                ('add', 'microsoft_teams', 'vendas_norte'),
            'Quero conectar mais um Gmail': ('add', 'gmail', None),
            'Quero conectar outro Gmail como teste iago': ('add', 'gmail', 'teste-iago'),
            'Conectar uma nova conta Gmail': ('add', 'gmail', None),
            'Gostaria de conectar outra conta de Microsoft Teams': ('add', 'microsoft_teams', None),
            'Fala Steve, gostaria de conectar o Slack para testar.': ('link', 'slack'),
            'Conecta a ferramenta Figma ao Steve': ('link', 'Figma'),
            'Quero integrar o Steve com o Pipedrive': ('link', 'Pipedrive'),
            'Adiciona o Trello ao Steve': ('link', 'Trello'),
        }
        for message, expected in cases.items():
            with self.subTest(message=message):
                self.assertEqual(direct_request(message), expected)
        self.assertIsNone(direct_request(original, natural_connections=False))

    def test_natural_connections_do_not_turn_conversation_into_a_provider_or_alias(self):
        for message in (
            'Como posso conectar Gmail?',
            'Dá para conectar Gmail?',
            'Quero saber como conectar Gmail.',
            'Conectar Gmail funciona?',
            'Conectar Slack que uso no trabalho.',
            'Fala Steve quero conectar um novo Gmail com apelido teste mas só depois.',
            'Fala Steve, não quero conectar Gmail.',
            'Conectar Gmail e me manda os e-mails de hoje.',
            'Quero conectar uma impressora',
            'Oi Steve, quero criar uma tarefa no ClickUp.',
            'Adicionar Drive com o meu token',
        ):
            with self.subTest(message=message):
                self.assertIsNone(direct_request(message))
                self.assertFalse(oauth_provider_clarification(message))
        self.assertEqual(direct_request('Quero conectar um novo Gmail com apelido teste e outro'),
                         ('add', 'gmail', None))

    def test_only_genuine_provider_clarifications_can_be_completed_by_a_short_reply(self):
        for message in (
            'Fala Steve, quero conectar.',
            'Quero integrar uma nova ferramenta ao Steve.',
            'Quero adicionar uma integração.',
            'Conectar meu e-mail',
            'Conectar Slack ou Notion',
        ):
            with self.subTest(message=message):
                self.assertEqual(direct_request(message), ('link', None))
                self.assertTrue(oauth_provider_clarification(message))
        for message in (
            'Conectar sk-example-secret-12345',
            'Conectar minha conta conta@example.org',
            'Conectar minha conta https://example.org',
            'Conectar um novo Gmail com apelido conta@example.org',
            'Quero conectar uma ferramenta para usar meu token',
        ):
            with self.subTest(message=message):
                self.assertFalse(oauth_provider_clarification(message))

        replies = {'gmail': 'gmail', 'O Google Agenda.': 'googlecalendar', 'Pipedrive': 'pipedrive',
                   'Microsoft Teams': 'microsoft_teams', 'Zendesk': 'zendesk', 'Freshdesk': 'freshdesk',
                   'OneDrive': 'OneDrive', 'google_tasks': 'google_tasks', 'Google Super': 'googlesuper'}
        for message, expected in replies.items():
            with self.subTest(message=message):
                self.assertEqual(parse_oauth_provider_reply(message), expected)

        for message in ('sim', 'Oi!', 'cancelar', '12345', '1', 'Gmail?', 'Slack ou Gmail', 'Não Gmail',
                        'Me mostra o Gmail', 'Gmail para ler e-mails', 'Slack token', 'pessoa@gmail.com',
                        'https://example.org'):
            with self.subTest(message=message):
                self.assertIsNone(parse_oauth_provider_reply(message))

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
                self.assertEqual(natural_additional_disconnect_request(message), (True, (alias,), ('googlesuper',)))

    def test_recognizes_when_the_user_has_yet_to_name_the_alias_or_provider(self):
        for message in (
            'Pode remover o Google Super?',
            'Quero desconectar a minha conta do Google Super.',
            'Google Super que quero desvincular.',
            'Quero desconectar a conta principal do Google Super.',
        ):
            with self.subTest(message=message):
                self.assertEqual(natural_additional_disconnect_request(message), (True, (), ('googlesuper',)))
        for message in ('Pode desconectar ele?', 'Quero desvincular essa conta.'):
            with self.subTest(message=message):
                self.assertEqual(natural_additional_disconnect_request(message), (False, (), ()))

    def test_recognizes_a_natural_email_account_disconnect_with_a_greeting_and_short_alias(self):
        mail = ('gmail', 'googlesuper')
        cases = {
            'fala steve, quero desconectar meu email teste': (True, ('teste',), mail),
            'Oi Steve! Pode desvincular o e-mail “teste-iago”?': (True, ('teste-iago',), mail),
            'Quero desconectar minha conta de email teste': (True, ('teste',), mail),
            'Quero desconectar meu e-mail': (True, (), mail),
            'Steve, desconecta o Gmail teste-iago': (True, ('teste-iago',), ('gmail',)),
            'Desconectar minha conta pessoal do Gmail.': (True, ('pessoal',), ('gmail',)),
            'Quero remover a conta teste do Gmail': (True, ('teste',), ('gmail',)),
            'fala steve, quero desconectar o Google Super pessoal': (True, ('pessoal',), ('googlesuper',)),
        }
        for message, expected in cases.items():
            with self.subTest(message=message):
                self.assertEqual(natural_additional_disconnect_request(message), expected)
        for message in (
            'Remova o email spam',
            'Remover o email do João',
            'Não quero desconectar meu email teste',
            'Como faço para desconectar meu email teste?',
            'Quero desconectar o e-mail teste e apagar a planilha',
            'fala steve, quero desconectar o ClickUp',
        ):
            with self.subTest(message=message):
                self.assertIsNone(natural_additional_disconnect_request(message))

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
            'Confirmo desconectar a conta pessoal do Google Super.',
        ):
            with self.subTest(message=message):
                self.assertIsNone(natural_additional_disconnect_request(message))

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
