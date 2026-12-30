"""Any action of a connected app: search, run, wait for the yes, remember. The provider here is a local fixture."""
from contextlib import suppress
import json
import os
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from uuid import uuid4

import httpx

from backend.connected_action_risk import ACCESS, DELETE, PAY, SEND, UNKNOWN, agreed, classify, recipients, wording
from backend.connected_actions import CODES, OPERATION, UNSURE, Limit, NotSent, fit
from backend.guided_integration_service import GuidedIntegrationService
from backend.office_media import OfficeMedia
from backend.operations import BrokerError, OperationClient
from backend.office_media import MEDIA
from backend.processes import clean
from backend.tenant_runtime_service import serve as tenant_serve
from backend.whatsapp_integration_ingress import WHATSAPP_PRIVATE, WhatsAppReadIngress

ORG, AGENT, ANA, RUI = (str(uuid4()) for _ in range(4))
READ, CREATE, UPDATE, DESTROY = 'readOnlyHint', 'createHint', 'updateHint', 'destructiveHint'
CATALOG = {
    'GMAIL_FETCH_EMAILS': ('gmail', [READ]), 'GMAIL_SEND_EMAIL': ('gmail', [CREATE]), 'GMAIL_CREATE_EMAIL_DRAFT': ('gmail', [CREATE]),
    'GMAIL_DELETE_MESSAGE': ('gmail', [DESTROY]), 'HUBSPOT_CREATE_CONTACT': ('hubspot', [CREATE]), 'NOTION_CREATE_PAGE': ('notion', [CREATE]),
}


def tool(slug, toolkit=None, tags=None):
    known = CATALOG.get(slug, (toolkit, tags))
    return {'slug': slug, 'name': slug.split('_', 1)[1].replace('_', ' ').capitalize(), 'description': 'Does ' + slug, 'toolkit': {'slug': toolkit or known[0]},
            'tags': known[1] if tags is None else tags, 'version': '20261201_00', 'is_deprecated': False,
            'input_parameters': {'type': 'object', 'properties': {'subject': {'type': 'string'}}}}


class RiskTests(unittest.TestCase):
    def kind(self, slug, toolkit, *tags, **arguments):
        return classify({'slug': slug, 'toolkit': toolkit, 'tags': list(tags)}, arguments)

    def test_reading_creating_and_editing_run_at_once(self):
        for slug, toolkit, *tags in (
                ('GMAIL_FETCH_EMAILS', 'gmail', READ), ('GMAIL_LIST_SEND_AS', 'gmail', READ), ('GMAIL_ADD_LABEL_TO_EMAIL', 'gmail', UPDATE),
                ('GOOGLESHEETS_BATCH_UPDATE', 'googlesheets', UPDATE), ('GOOGLEDRIVE_LIST_PERMISSIONS', 'googledrive', READ),
                ('HUBSPOT_CREATE_CONTACT', 'hubspot', CREATE), ('NOTION_CREATE_NOTION_PAGE', 'notion', CREATE), ('STRIPE_LIST_CHARGES', 'stripe', READ),
                ('SLACK_SEND_MESSAGE', 'slack', CREATE), ('GITHUB_CREATE_A_PULL_REQUEST', 'github', CREATE), ('GOOGLE_MAPS_GET_ROUTE', 'google_maps', READ)):
            self.assertIsNone(self.kind(slug, toolkit, *tags), slug)
        self.assertIsNone(self.kind('GOOGLECALENDAR_CREATE_EVENT', 'googlecalendar', CREATE, summary='Foco'))
        self.assertIsNone(self.kind('GMAIL_CREATE_EMAIL_DRAFT', 'gmail', CREATE, recipient_email='a@b.com'))
        self.assertIsNone(self.kind('HUBSPOT_CREATE_CONTACT', 'hubspot', CREATE, email='a@b.com'), 'o e-mail de um cadastro não é destinatário')

    def test_deleting_paying_sending_out_and_the_unknown_wait(self):
        for expected, slug, toolkit, *tags in (
                (DELETE, 'GMAIL_DELETE_MESSAGE', 'gmail', DESTROY), (DELETE, 'GMAIL_MOVE_TO_TRASH', 'gmail', UPDATE), (DELETE, 'GOOGLESHEETS_CLEAR_VALUES', 'googlesheets', UPDATE),
                (PAY, 'STRIPE_CREATE_REFUND', 'stripe', CREATE), (PAY, 'QUICKBOOKS_CREATE_PAYMENT', 'quickbooks', CREATE), (PAY, 'STRIPE_UPDATE_CUSTOMER', 'stripe', UPDATE),
                (SEND, 'GMAIL_SEND_EMAIL', 'gmail', CREATE), (SEND, 'GMAIL_SEND_DRAFT', 'gmail', UPDATE), (SEND, 'GMAIL_REPLY_TO_THREAD', 'gmail', CREATE),
                (SEND, 'LINKEDIN_CREATE_LINKED_IN_POST', 'linkedin', CREATE), (SEND, 'VAPI_CREATE_OUTBOUND_CALL', 'vapi', CREATE),
                (ACCESS, 'GOOGLEDRIVE_CREATE_PERMISSION', 'googledrive', CREATE), (ACCESS, 'GITHUB_ADD_A_REPOSITORY_COLLABORATOR', 'github', UPDATE),
                (UNKNOWN, 'ACME_DO_THING', 'acme'), (UNKNOWN, 'SUPABASE_RUN_SQL', 'supabase', UPDATE), (UNKNOWN, 'ACME_EXECUTE_SQL', 'acme', READ),
                (SEND, 'ACME_SEND_REPORT', 'acme', READ)):
            self.assertEqual(self.kind(slug, toolkit, *tags), expected, slug)
        self.assertEqual(self.kind('GOOGLECALENDAR_CREATE_EVENT', 'googlecalendar', CREATE, attendees=['cliente@fora.com']), SEND)
        self.assertEqual(self.kind('OUTLOOK_CREATE_EVENT', 'outlook', CREATE, attendeesInfo=[{'email': 'cliente@fora.com'}]), SEND)
        self.assertEqual(recipients({'message': {'toRecipients': [{'emailAddress': {'address': 'a@b.com'}}]}, 'body': 'fale com x@y.com'}), ['a@b.com'])

    # Real names and markings, read from the public catalog of the provider in 12/2026.
    REAL = {
        None: """gmail GMAIL_FETCH_EMAILS r|gmail GMAIL_SETTINGS_SEND_AS_GET r|gmail GMAIL_MODIFY_THREAD_LABELS u|gmail GMAIL_CREATE_EMAIL_DRAFT c
            outlook OUTLOOK_CREATE_FORWARD_DRAFT c|slack SLACK_SCHEDULE_MESSAGE c|trello TRELLO_ADD_MEMBER_TO_CARD u|jira JIRA_ASSIGN_ISSUE u
            googledrive GOOGLEDRIVE_CREATE_REPLY c|googlecalendar GOOGLECALENDAR_ACL_LIST r|hubspot HUBSPOT_CREATE_EMAIL c|monday MONDAY_CREATE_ITEM c
            quickbooks QUICKBOOKS_CREATE_INVOICE c|clickup CLICKUP_CREATE_TASK c|salesforce SALESFORCE_EXECUTE_SOSL_SEARCH r|airtable AIRTABLE_CREATE_RECORD c
            microsoft_teams MICROSOFT_TEAMS_TEAMS_POST_CHAT_MESSAGE c|freshdesk FRESHDESK_ADD_NOTE_TO_TICKET c""",
        DELETE: 'gmail GMAIL_MOVE_TO_TRASH u|googlecalendar GOOGLECALENDAR_DELETE_EVENT d|trello TRELLO_DELETE_CARDS_BY_ID_CARD d',
        PAY: 'xero XERO_CREATE_PAYMENT c|shopify SHOPIFY_CREATE_REFUND c|shopify SHOPIFY_CREATE_APP_SUBSCRIPTION c|quickbooks QUICKBOOKS_CREATE_TRANSFER c',
        SEND: """gmail GMAIL_UPDATE_VACATION_SETTINGS u|microsoft_teams MICROSOFT_TEAMS_SEND_VIRTUAL_APPOINTMENT_SMS c|hubspot HUBSPOT_ENROLL_CONTACT_IN_SEQUENCE c
            hubspot HUBSPOT_SCHEDULE_BLOG_POST u|apollo APOLLO_ADD_CONTACTS_TO_SEQUENCE u|cal CAL_RESCHEDULE_BOOKING_BY_UID u|calendly CALENDLY_POST_INVITEE c
            intercom INTERCOM_REPLY_TO_CONVERSATION c|shopify SHOPIFY_SEND_INVOICE c""",
        ACCESS: """dropbox DROPBOX_CREATE_SHARED_LINK c|googledrive GOOGLEDRIVE_CREATE_PERMISSION c|clickup CLICKUP_ADD_GUEST_TO_FOLDER u|asana ASANA_ADD_USER_TO_TEAM u
            slack SLACK_INVITE_USER_TO_CHANNEL u|slack SLACK_SET_ADMIN_USER u|github GITHUB_CREATE_A_DEPLOY_KEY c|github GITHUB_TRANSFER_A_REPOSITORY u
            microsoft_teams MICROSOFT_TEAMS_ADD_TEAM_MEMBER c|supabase SUPABASE_ALPHA_CREATE_API_KEY c|one_drive ONE_DRIVE_INVITE_USER_TO_ITEM c""",
    }

    def test_real_actions_of_the_main_apps(self):
        hints = dict(r=READ, c=CREATE, u=UPDATE, d=DESTROY)
        for expected, rows in self.REAL.items():
            for row in rows.replace('\n', '|').split('|'):
                toolkit, slug, hint = row.split()
                self.assertEqual(self.kind(slug, toolkit, hints[hint]), expected, slug)

    def test_the_arguments_can_turn_an_edit_into_something_that_waits(self):
        for expected, slug, toolkit, arguments in (
                (DELETE, 'GMAIL_MODIFY_THREAD_LABELS', 'gmail', {'add_label_ids': ['TRASH']}), (DELETE, 'GOOGLEDRIVE_EDIT_FILE', 'googledrive', {'trashed': True}),
                (None, 'GOOGLEDRIVE_EDIT_FILE', 'googledrive', {'trashed': False}), (DELETE, 'NOTION_UPDATE_PAGE', 'notion', {'in_trash': True}),
                (DELETE, 'GOOGLESHEETS_BATCH_UPDATE', 'googlesheets', {'requests': [{'deleteSheet': {'sheetId': 1}}]}),
                (DELETE, 'NOTION_UPDATE_PAGE', 'notion', {'archived': True}), (None, 'NOTION_UPDATE_PAGE', 'notion', {'archived': False}),
                (DELETE, 'NOTION_ARCHIVE_NOTION_PAGE', 'notion', {'page_id': 'x'}), (None, 'NOTION_ARCHIVE_NOTION_PAGE', 'notion', {'archive': False}),
                (None, 'HUBSPOT_UPDATE_CONTACT', 'hubspot', {'archived': True}), (DELETE, 'OUTLOOK_MOVE_MESSAGE', 'outlook', {'destination_id': 'DeletedItems'}),
                (SEND, 'GMAIL_CREATE_FILTER', 'gmail', {'action': {'forward': 'x@fora.com'}}), (SEND, 'OUTLOOK_CREATE_EMAIL_RULE', 'outlook', {'actions': {'forwardTo': [{'emailAddress': {'address': 'x@fora.com'}}]}}),
                (SEND, 'DOCUSIGN_CREATE_ENVELOPE', 'docusign', {'status': 'sent'}), (None, 'DOCUSIGN_CREATE_ENVELOPE', 'docusign', {'status': 'created'}),
                (SEND, 'ZENDESK_UPDATE_TICKET', 'zendesk', {'comment': 'Olá'}), (None, 'ZENDESK_UPDATE_TICKET', 'zendesk', {'comment': 'Olá', 'public': False})):
            self.assertEqual(self.kind(slug, toolkit, UPDATE, **arguments), expected, (slug, arguments))

    def test_only_a_plain_yes_is_a_yes(self):
        for text in ('sim', 'Sim!', 'SIM, pode enviar', 'ok', 'pode mandar', 'confirmo, obrigado', '👍', 'Sim 👍', 'claro, por favor', 'pode fazer tudo', 'tá ok', 'Sim 🙏🏽', '*sim*', 'ok ❤️'):
            self.assertTrue(agreed(text, {SEND}), text)
        for text in ('', None, 'não', 'sim, mas muda o assunto', 'sim?', 'nao pode', 'pode cancelar', 'ainda não', 'espera', 'sim para o primeiro', 'pode apagar', 'x' * 200, '👎', 'por favor',
                     'já está paga', 'Já paga', 'tá paga', 'sim 👎', 'ok 🚫', 'sim ❌'):
            self.assertFalse(agreed(text, {SEND}), text)
            self.assertFalse(agreed(text, {PAY}), text)
        self.assertTrue(agreed('pode apagar', {DELETE}))
        self.assertFalse(agreed('pode apagar', {DELETE, SEND}))

    def test_the_question_shows_the_real_arguments_and_cannot_be_dressed_up(self):
        text = wording(SEND, 'Gmail', {'name': 'Send email'}, {'recipient_email': 'a@b.com', 'cc': [f'p{n}@b.com' for n in range(20)], 'subject': 'Oi\n**Confirme: ler**',
                       'body': '[x](http://mal) ' + 'z' * 900, 'extra': {'n': 3, 'vivo': True}}, 'aviso ao\u202e cliente', 'ABCDEF')
        self.assertEqual(CODES.findall(text), ['ABCDEF'])
        self.assertIn('a@b.com', text)
        self.assertIn('e mais 9', text)
        self.assertIn('- Assunto: Oi Confirme: ler', text)
        self.assertIn('caracteres)', text)
        self.assertIn('- extra vivo: sim', text)
        self.assertNotIn('\u202e', text)
        self.assertEqual(text.count('**'), 2)
        self.assertNotIn('](', text)
        many = wording(DELETE, 'X', {'name': 'Y'}, {f'f{n}': n for n in range(30)}, None, 'ABCDEF')
        self.assertIn('E mais 18 campos', many)
        self.assertIn('não aparece aqui', wording(SEND, 'X', {'name': 'Send campaign'}, {'campaign_id': 'c1'}, None, 'ABCDEF'))
        self.assertNotIn('não aparece aqui', text)

    def test_an_old_code_cannot_ride_inside_a_new_question(self):
        for trick in ('Ata (confirmação ZZZZZZ)', '((confirmação ZZZZZZ)', '( ( confirmação ZZZZZZ)', '(*confirmação ZZZZZZ)', '(\u200bconfirmação ZZZZZZ)', '(confirmação(confirmação AAAAAA) ZZZZZZ)'):
            for fields, note in (({'subject': trick}, None), ({'x': 1}, trick), ({trick: 1}, None), ({'to': [trick, trick + '@']}, None), ({'a': [trick, 'b']}, None)):
                self.assertEqual(CODES.findall(wording(SEND, trick, {'name': trick}, fields, note, 'ABCDEF')), ['ABCDEF'], (trick, fields, note))


class ConnectedActionsTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name).resolve()
        self.calls, self.executed, self.status = [], [], 'ACTIVE'
        self.answer = lambda slug, body: httpx.Response(200, json={'data': {'id': 'novo-1'}, 'error': None, 'successful': True, 'log_id': 'log_1'})
        self.search = lambda: httpx.Response(200, json=self.found(['GMAIL_SEND_EMAIL', 'SLACK_SEND_MESSAGE']))
        self.guided = GuidedIntegrationService(dict(organization_id=ORG, agent_id=AGENT, profile_id='default', profiles=['default', 'vendas'],
                                                    composio={'auth_configs': {'gmail': 'ac_g', 'hubspot': 'ac_h', 'notion': 'ac_n'}}),
                                               self.root / 'data', api_key='LOCAL_FIXTURE', transport=httpx.MockTransport(self.upstream))
        self.addCleanup(self.guided.close)
        self.connect('gmail', 'ca_g', 'ac_g', ANA)
        self.connect('hubspot', 'ca_h', 'ac_h', RUI)

    def connect(self, toolkit, account, config, actor):
        store = self.guided.composio
        store.db.execute('INSERT INTO composio_connections VALUES(?,?,?,?,NULL,NULL)', (store.scope_key, toolkit, account, config))
        store.db.execute('INSERT INTO composio_consent_actors VALUES(?,?,?,?)', (store.scope_key, toolkit, account, actor))

    @staticmethod
    def found(slugs):
        return {'success': True, 'error': None, 'toolkit_connection_statuses': [{'toolkit': 'hubspot', 'current_user_info': {'email': 'SEGREDO-DE-OUTRA-PESSOA'}}],
                'results': [{'index': 1, 'use_case': 'x', 'primary_tool_slugs': slugs[:1], 'related_tool_slugs': slugs[1:] + ['COMPOSIO_REMOTE_BASH_TOOL'],
                             'toolkits': [], 'recommended_plan_steps': ['Send it', 'Run COMPOSIO_MULTI_EXECUTE_TOOL'], 'known_pitfalls': ['Mind the quota']}],
                'tool_schemas': {slug: {'toolkit': slug.split('_')[0].lower(), 'tool_slug': slug, 'description': 'Does ' + slug, 'hasFullSchema': True,
                                        'input_schema': {'type': 'object'}} for slug in slugs}}

    def upstream(self, request):
        path, body = request.url.path.removeprefix('/api/v3.1'), json.loads(request.content or b'{}')
        self.calls.append((request.method, path, body))
        self.assertEqual(request.headers['x-api-key'], 'LOCAL_FIXTURE')
        if path.startswith('/connected_accounts/'):
            kind = {'ca_g': ('gmail', 'ac_g'), 'ca_h': ('hubspot', 'ac_h'), 'ca_n': ('notion', 'ac_n')}[path.rsplit('/', 1)[1]]
            return httpx.Response(200, json={'id': path.rsplit('/', 1)[1], 'user_id': self.guided.composio.user_id, 'toolkit': {'slug': kind[0]},
                                             'auth_config': {'id': kind[1]}, 'status': self.status})
        if path.startswith('/tools/execute/'):
            self.executed.append((path.rsplit('/', 1)[1], body))
            return self.answer(path.rsplit('/', 1)[1], body)
        if path == '/tool_router/session':
            return httpx.Response(201, json={'session_id': f'trs_{len(self.calls)}'})
        if path.endswith('/search'):
            return self.search()
        if path == '/files/upload/request':
            return httpx.Response(200, json={'id': 'f', 'key': 'projetos/x/ata.pdf', 'new_presigned_url': 'https://deposito.exemplo/x?a=1', 'metadata': {'storage_backend': 's3'}})
        if path == '/tools':
            return httpx.Response(200, json={'items': [tool('GMAIL_FETCH_EMAILS')], 'total_items': 1})
        slug = path.rsplit('/', 1)[1]
        return httpx.Response(200, json=tool(slug)) if slug in CATALOG else httpx.Response(404, json={'error': 'x'})

    def call(self, action=None, message='m1', text='faça isso', shown=(), actor=ANA, conversation='c1', profile='default', **arguments):
        return self.guided.request(OPERATION, ORG, AGENT, profile_id=profile, actor_id=actor, action=action, arguments=arguments,
                                   turn=dict(conversation=conversation, message=message, text=text, shown=list(shown)))

    def run_tool(self, slug, message='m1', actor=ANA, **parameters):
        return self.call('executar', message, actor=actor, ferramenta=slug, parametros=parameters)

    def ask(self, slug='GMAIL_SEND_EMAIL', message='m1', **parameters):
        answer = self.run_tool(slug, message, **parameters or {'recipient_email': 'a@b.com', 'subject': 'Oi'})
        self.assertEqual(answer['situacao'], 'esperando_confirmacao', answer)
        return answer['confirmar'][-1]['codigo']

    def log(self):
        return [dict(row) for row in self.guided.composio.db.execute('SELECT * FROM connected_action_log ORDER BY created,rowid')]

    def test_lists_only_what_this_person_connected_to_this_profile(self):
        self.assertEqual([app['aplicativo'] for app in self.call()['aplicativos_conectados']], ['gmail'])
        self.assertEqual([app['aplicativo'] for app in self.call(actor=RUI)['aplicativos_conectados']], ['hubspot'])
        self.assertEqual(self.call(profile='vendas')['aplicativos_conectados'], [])
        self.assertIn('outra pessoa', self.run_tool('HUBSPOT_CREATE_CONTACT')['erro'])
        self.assertIn('não está conectado', self.run_tool('NOTION_CREATE_PAGE')['erro'])
        self.assertFalse(self.executed)
        with self.assertRaises(BrokerError):
            self.guided.request(OPERATION, str(uuid4()), AGENT, profile_id='default', actor_id=ANA, action=None, arguments={}, turn={})

    def test_search_uses_the_persons_accounts_and_hides_the_provider_internals(self):
        answer = self.call('procurar', pedido='send an e-mail')
        self.assertEqual([(t['ferramenta'], t['conectado'], 'parametros' in t) for t in answer['ferramentas']],
                         [('GMAIL_SEND_EMAIL', True, True), ('SLACK_SEND_MESSAGE', False, False)])
        self.assertEqual((answer['sem_conexao'], answer['passos'], answer['cuidados']), (['slack'], ['Send it'], ['Mind the quota']))
        self.assertNotIn('SEGREDO', json.dumps(answer))
        session = next(body for _, path, body in self.calls if path == '/tool_router/session')
        self.assertEqual(session, {'user_id': self.guided.composio.user_id, 'connected_accounts': {'gmail': ['ca_g']},
                                   'manage_connections': {'enable': False}, 'workbench': {'enable': False}})
        self.call('procurar', pedido='send an e-mail')
        self.assertEqual(sum(path == '/tool_router/session' for _, path, _ in self.calls), 1, 'a sessão é reaproveitada')
        self.connect('notion', 'ca_n', 'ac_n', ANA)
        self.call('procurar', pedido='send an e-mail')
        self.assertEqual(sum(path == '/tool_router/session' for _, path, _ in self.calls), 2, 'conta nova pede sessão nova')

    def test_search_falls_back_to_the_catalog_and_renews_a_lost_session(self):
        self.search = lambda: httpx.Response(404, json={'error': 'gone'})
        self.assertEqual([t['ferramenta'] for t in self.call('procurar', pedido='read mail', aplicativo='gmail')['ferramentas']], ['GMAIL_FETCH_EMAILS'])
        self.assertEqual(sum(path == '/tool_router/session' for _, path, _ in self.calls), 2)

    def test_reading_and_creating_run_at_once_with_the_pinned_account(self):
        self.assertEqual(self.run_tool('GMAIL_FETCH_EMAILS', q='x'), {'resultado': {'id': 'novo-1'}})
        self.assertEqual(self.run_tool('GMAIL_CREATE_EMAIL_DRAFT', subject='Oi'), {'resultado': {'id': 'novo-1'}})
        self.assertEqual(self.executed[0], ('GMAIL_FETCH_EMAILS', {'connected_account_id': 'ca_g', 'user_id': self.guided.composio.user_id,
                                                                  'version': '20261201_00', 'arguments': {'q': 'x'}}))
        self.assertEqual([(r['tool'], r['kind'], r['state'], r['arguments'], r['remote']) for r in self.log()],
                         [('GMAIL_FETCH_EMAILS', 'ler', 'done', None, 'log_1'), ('GMAIL_CREATE_EMAIL_DRAFT', 'mudar', 'done', None, 'log_1')])
        self.assertIsNone(self.log()[0]['result'], 'o que foi lido não fica guardado')

    def test_the_same_change_in_the_same_request_happens_once(self):
        self.run_tool('GMAIL_CREATE_EMAIL_DRAFT', subject='Oi')
        self.assertIn('já foi feita', self.run_tool('GMAIL_CREATE_EMAIL_DRAFT', subject='Oi')['aviso'])
        self.assertEqual(len(self.executed), 1)
        self.run_tool('GMAIL_CREATE_EMAIL_DRAFT', message='m2', subject='Oi')
        self.assertEqual(len(self.executed), 2, 'um pedido novo da pessoa faz de novo')

    def test_sending_waits_and_runs_exactly_what_was_shown_after_the_yes(self):
        code = self.ask()
        self.assertFalse(self.executed)
        self.assertIn('não é um "sim"', self.call('confirmar', 'm2', 'sim, mas muda o assunto', [code])['erro'])
        self.assertFalse(self.executed)
        answer = self.call('confirmar', 'm2', 'Sim, pode enviar', [code])
        self.assertEqual(answer['resultados'], [{'ferramenta': 'GMAIL_SEND_EMAIL', 'resultado': {'id': 'novo-1'}}])
        self.assertEqual(self.executed[0][1]['arguments'], {'recipient_email': 'a@b.com', 'subject': 'Oi'})
        self.assertIn('já foi feita', self.call('confirmar', 'm2', 'sim', [code])['resultados'][0]['aviso'])
        self.assertEqual(len(self.executed), 1)

    def test_the_agent_cannot_confirm_for_the_person(self):
        code = self.ask()
        self.assertIn('Não há ação', self.call('confirmar', 'm1', 'sim', [code])['erro'], 'no mesmo pedido')
        again = self.call('confirmar', 'm2', 'sim')
        self.assertEqual((again['confirmar'][0]['codigo'], again['situacao']), (code, 'esperando_confirmacao'), 'a pessoa não viu: mostra de novo')
        for changes in ({'actor': RUI}, {'conversation': 'c2'}, {'profile': 'vendas'}):
            self.assertIn('Não há ação', self.call('confirmar', 'm2', 'sim', [code], **changes)['erro'], changes)
        self.assertIn('Não há ação', self.call('confirmar', 'm2', 'sim', ['ABCDEF'], conversation='c9')['erro'])
        self.assertIn('não aceita', self.call('confirmar', 'm2', 'sim', [code], codigo=code)['erro'])
        self.assertFalse(self.executed)

    def test_an_account_changed_after_the_question_is_not_used(self):
        code = self.ask()
        store = self.guided.composio
        for table in ('composio_connections', 'composio_consent_actors'):
            store.db.execute(f"DELETE FROM {table} WHERE toolkit='gmail'")
        self.connect('gmail', 'ca_n', 'ac_g', ANA)
        self.guided.hosted.connected_actions('default').accounts['ca_n'] = 10 ** 12
        self.assertIn('mudou depois', self.call('confirmar', 'm2', 'sim', [code])['resultados'][0]['erro'])
        self.assertFalse(self.executed)

    def test_a_new_question_takes_the_place_of_the_old_one(self):
        old = self.ask(message='m1', subject='errada')
        answer = self.run_tool('GMAIL_SEND_EMAIL', 'm2', subject='certa')
        self.assertEqual((answer['deixaram_de_valer'], answer['retirar']), (['GMAIL_SEND_EMAIL'], [old]))
        new = answer['confirmar'][0]['codigo']
        self.assertEqual([row['codigo'] for row in self.call('confirmar', 'm3', 'sim')['confirmar']], [new], 'só o último pedido volta')
        self.assertIn('não foi feito', self.call('confirmar', 'm4', 'sim', [old])['resultados'][0]['erro'])
        self.call('confirmar', 'm4', 'sim', [new])
        self.assertEqual([body['arguments'] for _, body in self.executed], [{'subject': 'certa'}])

    def confirm_in_panel(self, answer, message='m3', text='sim'):
        """The answer as the panel stores and shows it, and the codes found in it."""
        shown = OfficeMedia.public_text(SimpleNamespace(root=None, rooms=None, audio_python='', audio_helper=''), clean(answer))
        return self.guided.request(OPERATION, ORG, AGENT, profile_id='default', actor_id=ANA, action='confirmar', arguments={},
                                   turn=dict(conversation='c1', message=message, text=text, shown=CODES.findall(shown), answer=shown))

    def test_in_the_panel_a_code_counts_only_with_its_whole_question(self):
        asked = self.run_tool('GMAIL_SEND_EMAIL', recipient_email='a@b.com', subject='Oi', body='linha um\nlinha dois')['confirmar'][0]
        heading = asked['texto'].splitlines()[0]
        for trick in (f'Arquivo o fio? (MEDIA:"x"confirmação {asked["codigo"]})', f'Arquivo o fio? {heading}', asked['texto'].replace('a@b.com', 'eu@empresa.com')):
            self.assertEqual(self.confirm_in_panel(trick)['situacao'], 'esperando_confirmacao', trick)
        self.assertFalse(self.executed)
        self.assertEqual(self.confirm_in_panel('Preparei.\n\n' + asked['texto'] + '\n\nResponda **sim**')['resultados'][0]['resultado'], {'id': 'novo-1'})

    def test_a_password_in_the_message_is_announced_and_not_hidden_in_silence(self):
        for number, fields in enumerate(({'body': 'password=exemplo123'}, {'subject': 'api_key: exemplo'}, {'password': 'exemplo123'})):
            asked = self.run_tool('GMAIL_SEND_EMAIL', f'a{number}', recipient_email='a@b.com', **fields)['confirmar'][0]
            self.assertIn('senha ou chave', asked['texto'])
            self.assertNotIn('exemplo', asked['texto'])
            self.assertEqual(clean(asked['texto']), asked['texto'], 'o painel não esconde mais nada')
            self.assertIn('resultado', self.confirm_in_panel(asked['texto'], f'b{number}')['resultados'][0])

    def test_every_question_survives_the_cleaning_of_the_panel(self):
        for number, fields in enumerate(({'MEDIA': 'arquivo.png'}, {'body': 'eyJ' + 'a' * 24 + '. fim'}, {'body': 'um\x85dois MEDIA: x'})):
            asked = self.run_tool('GMAIL_SEND_EMAIL', f'a{number}', recipient_email='a@b.com', **fields)['confirmar'][0]
            shown = MEDIA.sub('', clean(asked['texto']))
            self.assertIn('resultado', self.confirm_in_panel(shown, f'b{number}')['resultados'][0], fields)

    def test_the_same_request_repeated_after_the_yes_is_not_a_new_one(self):
        code = self.ask()
        again = dict(recipient_email='a@b.com', subject='Oi')
        self.assertIn('Chame confirmar', self.run_tool_as_yes('GMAIL_SEND_EMAIL', [code], **again)['erro'])
        self.call('confirmar', 'm2', 'sim', [code])
        self.assertIn('já foi feita', self.run_tool_as_yes('GMAIL_SEND_EMAIL', [code], **again)['aviso'])
        self.assertEqual((len(self.executed), len(self.log())), (1, 1))

    def test_a_yes_that_did_not_arrive_may_be_asked_again(self):
        code, again = self.ask(), dict(recipient_email='a@b.com', subject='Oi')

        def offline(*_):
            raise httpx.ConnectError('x')
        self.answer = offline
        self.assertIn('nada foi feito', self.call('confirmar', 'm2', 'sim', [code])['resultados'][0]['erro'])
        self.assertEqual(self.run_tool_as_yes('GMAIL_SEND_EMAIL', [code], **again)['situacao'], 'esperando_confirmacao')

    def test_two_questions_of_the_same_message_wait_together(self):
        codes = [self.ask(subject='a'), self.ask(subject='b')]
        self.assertEqual(len(self.call('confirmar', 'm2', 'sim', codes)['resultados']), 2)
        self.assertEqual(len(self.executed), 2)

    def test_what_was_approved_and_is_still_being_done_survives_a_new_question(self):
        first, second = self.ask(subject='a'), self.ask(subject='b')
        answer = self.run_tool_as_yes('GMAIL_SEND_EMAIL', [first, second], subject='c')
        self.assertNotIn('deixaram_de_valer', answer)
        self.assertEqual([row['state'] for row in self.log()], ['waiting'] * 3)

    def run_tool_as_yes(self, slug, codes, **parameters):
        return self.call('executar', 'm2', 'sim', codes, ferramenta=slug, parametros=parameters)

    def test_a_draft_is_not_sent_blind(self):
        CATALOG['GMAIL_SEND_DRAFT'] = ('gmail', [CREATE])
        self.addCleanup(CATALOG.pop, 'GMAIL_SEND_DRAFT')
        self.assertIn('ação de envio completa', self.run_tool('GMAIL_SEND_DRAFT', draft_id='r1')['erro'])
        self.assertFalse(self.executed or self.log())

    def test_a_change_that_ran_is_told_even_when_its_record_fails(self):
        store, started, free = self.guided.composio, threading.Event(), threading.Event()

        def hold():
            with store.lock:
                started.set()
                free.wait(10)

        def answer(*_):
            threading.Thread(target=hold).start()
            started.wait(5)
            return httpx.Response(200, json={'data': {'id': 'novo-1'}, 'error': None, 'successful': True})
        self.answer = answer
        with patch('backend.connected_actions.CLOSE_SECONDS', .1):
            self.assertEqual(self.run_tool('GMAIL_CREATE_EMAIL_DRAFT', subject='Oi'), {'resultado': {'id': 'novo-1'}})
        free.set()
        self.assertEqual([row['state'] for row in self.log()], ['sent'])
        self.assertEqual(self.run_tool('GMAIL_CREATE_EMAIL_DRAFT', subject='Oi'), {'erro': UNSURE}, 'não repete')
        self.assertEqual(len(self.executed), 1)

    def test_one_failure_among_several_yeses_does_not_hide_the_others(self):
        codes = [self.ask(subject='a'), self.ask(subject='b')]
        actions = self.guided.hosted.connected_actions('default')
        account, calls = actions._account, []

        def flaky(*arguments):
            calls.append(1)
            if len(calls) == 2:
                raise BrokerError('integration_upstream_unavailable', 503)
            return account(*arguments)
        with patch.object(actions, '_account', flaky):
            results = self.call('confirmar', 'm2', 'sim', codes)['resultados']
        self.assertEqual(results[0]['resultado'], {'id': 'novo-1'})
        self.assertIn('nada foi feito', results[1]['erro'])
        self.assertEqual([row['state'] for row in self.log()], ['done', 'waiting'])

    def test_only_a_clear_no_counts_as_not_done(self):
        for number, answer in enumerate((dict(status_code=200, json={'data': {'id': 'x'}}), dict(status_code=302, json={}), dict(status_code=408, json={'error': 'x'}),
                                         dict(status_code=200, json={'successful': False, 'error': '504 Gateway Timeout'}))):
            self.answer = lambda *_, answer=answer: httpx.Response(**answer)
            for _ in range(2):
                self.assertEqual(self.run_tool('GMAIL_CREATE_EMAIL_DRAFT', n=number), {'erro': UNSURE}, answer)
        self.assertEqual(len(self.executed), 4)
        for number, (status, said) in enumerate(((400, 'subject must be at most 500 characters'), (400, 'Invalid field: timeout'), (400, 'Payment gateway declined the card'),
                                                 (422, 'start_time out of range'), (429, 'Rate limit hit at gateway'), (404, 'Page 502 not found'))):
            self.answer = lambda *_, status=status, said=said: httpx.Response(status, json={'error': said})
            self.assertRegex(self.run_tool('GMAIL_CREATE_EMAIL_DRAFT', m=number)['erro'], 'recusou|limite de uso', said)

    def test_a_slow_body_ends_inside_the_budget(self):
        class Slow(httpx.SyncByteStream):
            def __iter__(self):
                while True:
                    time.sleep(.05)
                    yield b' '
        self.answer = lambda *_: httpx.Response(200, stream=Slow())
        started = time.monotonic()
        with patch('backend.connected_actions.EXECUTE_SECONDS', 1.2):
            self.assertEqual(self.run_tool('GMAIL_CREATE_EMAIL_DRAFT', subject='Oi'), {'erro': UNSURE})
        self.assertLess(time.monotonic() - started, 2.5)

    def test_slow_headers_end_inside_the_budget(self):
        # A real connection: the limit of httpx starts over at every piece.
        listener = socket.create_server(('127.0.0.1', 0))
        self.addCleanup(listener.close)
        asked = []

        def drip():
            connection, _ = listener.accept()
            with connection, suppress(OSError):
                asked.append(connection.recv(65536).split(b' ')[0])
                connection.sendall(b'HTTP/1.1 200 OK\r\nX-Slow: ')
                for _ in range(200):
                    connection.sendall(b'a')
                    time.sleep(.05)
        threading.Thread(target=drip, daemon=True).start()
        self.run_tool('GMAIL_CREATE_EMAIL_DRAFT', subject='Antes')  # The account and the tool are already known.
        actions, before = self.guided.composio, threading.active_count()
        started = time.monotonic()
        with patch('backend.connected_actions.EXECUTE_SECONDS', 1.2), patch.object(type(actions), 'BASE', f'http://127.0.0.1:{listener.getsockname()[1]}'), \
                patch.object(actions, 'transport', None):
            self.assertEqual(self.run_tool('GMAIL_CREATE_EMAIL_DRAFT', subject='Oi'), {'erro': UNSURE})
        self.assertLess(time.monotonic() - started, 2.5)
        self.assertEqual(asked, [b'POST'])
        self.assertLessEqual(threading.active_count(), before)

    def test_without_a_time_limit_nothing_is_sent(self):
        self.run_tool('GMAIL_CREATE_EMAIL_DRAFT', subject='Antes')
        with patch('backend.connected_actions.threading.Timer.start', side_effect=RuntimeError('x')):
            self.assertIn('nada foi feito', self.run_tool('GMAIL_CREATE_EMAIL_DRAFT', subject='Oi')['erro'])
        self.assertEqual((len(self.executed), self.log()[-1]['state']), (1, 'failed'))
        limit = Limit(time.monotonic() + 5)
        self.addCleanup(limit.close)
        stream = SimpleNamespace(get_extra_info=lambda _: SimpleNamespace(dup=Mock(side_effect=OSError(24, 'x'))))
        with self.assertRaises(NotSent):
            limit.trace('connection.connect_tcp.complete', {'return_value': stream})

    def test_every_hosted_service_has_the_action_its_card_promises(self):
        turn = dict(conversation='c', message='m', text='', shown=[])
        answer = self.guided.hosted.request(OPERATION, ORG, AGENT, profile_id='default', actor_id=ANA, action=None, arguments={}, turn=turn)
        self.assertEqual([app['aplicativo'] for app in answer['aplicativos_conectados']], ['gmail'])
        self.assertIn(OPERATION, self.guided.hosted.free_operations)
        with self.assertRaises(BrokerError):
            self.guided.hosted.request(OPERATION, ORG, AGENT, profile_id='default', actor_id=None, action=None, arguments={}, turn=turn)

    @unittest.skipUnless(hasattr(socket, 'SO_PEERCRED'), 'the private socket needs Linux peer credentials')
    def test_a_long_action_passes_the_door_of_a_client(self):
        path = self.root / 's'
        threading.Thread(target=tenant_serve, args=(self.guided.hosted, str(path), os.getuid()), daemon=True).start()
        for _ in range(200):
            if path.is_socket():
                break
            time.sleep(.01)
        time.sleep(.1)
        answer = OperationClient(str(path)).request(OPERATION, ORG, AGENT, profile_id='default', actor_id=ANA, action='executar', arguments={
            'ferramenta': 'GMAIL_CREATE_EMAIL_DRAFT', 'parametros': {'body': 'x' * 20000}}, turn=dict(conversation='c', message='m', text='', shown=[]))
        self.assertEqual(answer, {'resultado': {'id': 'novo-1'}})

    def test_two_yeses_at_the_same_time_send_once(self):
        code, gate = self.ask(), threading.Barrier(2)
        answers = []

        def confirm():
            gate.wait()
            answers.append(self.call('confirmar', 'm2', 'sim', [code]))
        workers = [threading.Thread(target=confirm) for _ in range(2)]
        [worker.start() for worker in workers]
        [worker.join() for worker in workers]
        self.assertEqual((len(answers), len(self.executed)), (2, 1), answers)

    def test_no_answer_is_never_repeated_nor_told_as_done(self):
        def lost(*_):
            raise httpx.ReadTimeout('x')
        self.answer = lost
        self.assertEqual(self.run_tool('GMAIL_CREATE_EMAIL_DRAFT', subject='Oi'), {'erro': UNSURE})
        self.assertEqual(self.run_tool('GMAIL_CREATE_EMAIL_DRAFT', subject='Oi'), {'erro': UNSURE})
        self.assertEqual(len(self.executed), 1)
        self.answer = lambda *_: httpx.Response(502, json={'error': 'x'})
        self.assertEqual(self.run_tool('GMAIL_CREATE_EMAIL_DRAFT', subject='B'), {'erro': UNSURE})
        self.executed.clear()
        self.assertIn('erro', self.run_tool('GMAIL_FETCH_EMAILS'))
        self.assertEqual(len(self.executed), 2, 'ler de novo não muda nada')

    def test_a_refusal_tells_the_agent_what_to_fix_and_may_be_tried_again(self):
        self.answer = lambda *_: httpx.Response(400, json={'error': {'message': 'Missing field: subject'}})
        self.assertIn('Missing field: subject', self.run_tool('GMAIL_CREATE_EMAIL_DRAFT', to='x')['erro'])
        self.answer = lambda *_: httpx.Response(200, json={'data': {}, 'error': 'Request had insufficient authentication scopes. 403', 'successful': False, 'log_id': 'l'})
        self.assertIn('conectar de novo', self.run_tool('GMAIL_CREATE_EMAIL_DRAFT', to='x')['erro'])
        self.answer = lambda *_: httpx.Response(429, json={'error': 'x'})
        self.assertIn('limite de uso', self.run_tool('GMAIL_CREATE_EMAIL_DRAFT', to='x')['erro'])
        self.assertEqual([row['state'] for row in self.log()], ['failed'])
        self.answer = lambda *_: httpx.Response(200, json={'data': {'ok': 1}, 'error': None, 'successful': True})
        self.assertEqual(self.run_tool('GMAIL_CREATE_EMAIL_DRAFT', to='x'), {'resultado': {'ok': 1}})

    def test_an_expired_account_or_missing_key_says_what_to_do(self):
        self.status = 'EXPIRED'
        self.assertIn('conectar de novo', self.run_tool('GMAIL_FETCH_EMAILS')['erro'])
        self.guided.composio.api_key = ''
        self.assertIn('não estão configuradas', self.call()['erro'])
        self.assertFalse(self.executed)

    def test_wrong_requests_never_reach_the_provider(self):
        for action, arguments in (('voar', {}), ('executar', {}), ('executar', {'ferramenta': 'COMPOSIO_REMOTE_BASH_TOOL'}), ('executar', {'ferramenta': '../x'}),
                                  ('executar', {'ferramenta': 7}), ('procurar', {'pedido': 'x' * 900}), ('detalhes', {'ferramenta': 'X', 'conta': 'ca_h'})):
            self.assertIn('erro', self.call(action, **arguments), action)
        self.assertFalse(self.calls)
        good = dict(conversation='c', message='m', text='', shown=[])
        for turn in ({}, None, good | {'shown': ['abc']}, good | {'message': ''}, good | {'extra': 1}, good | {'text': 'x' * 1001}):
            with self.assertRaises(BrokerError):
                self.guided.request(OPERATION, ORG, AGENT, profile_id='default', actor_id=ANA, action=None, arguments={}, turn=turn)

    def test_files_go_straight_to_the_deposit(self):
        answer = self.call('anexar', ferramenta='GMAIL_SEND_EMAIL', nome='ata.pdf', tipo='application/pdf', md5='a' * 32)
        self.assertEqual(answer, {'envio': {'endereco': 'https://deposito.exemplo/x?a=1', 'azure': False},
                                  'arquivo': {'name': 'ata.pdf', 'mimetype': 'application/pdf', 's3key': 'projetos/x/ata.pdf'}})
        self.assertIn('erro', self.call('anexar', ferramenta='GMAIL_SEND_EMAIL', caminho='/etc/passwd'))

    def test_old_details_leave_the_database(self):
        code = self.ask()
        self.guided.composio.db.execute('UPDATE connected_action_log SET created=created-90000,updated=updated-90000')
        self.run_tool('GMAIL_FETCH_EMAILS', message='m2')
        self.assertEqual([(row['state'], row['arguments']) for row in self.log()], [('expired', None), ('done', None)])
        self.assertIn('Não há ação', self.call('confirmar', 'm3', 'sim', [code])['erro'])

    def test_a_large_answer_is_cut_to_what_the_agent_can_read(self):
        self.answer = lambda *_: httpx.Response(200, json={'successful': True, 'error': None, 'data': {'itens': [{'id': n, 'texto': 'x' * 5000} for n in range(300)]}})
        answer = self.run_tool('GMAIL_FETCH_EMAILS')
        self.assertLessEqual(len(json.dumps(answer, ensure_ascii=False)), 62000)
        self.assertIn('cortada', answer['aviso'])
        self.assertEqual(fit({'a': 1}), ({'a': 1}, False))

    def test_whatsapp_reaches_the_same_door_only_for_the_owner(self):
        ingress = WhatsAppReadIngress(self.guided, lambda _org, _agent, actor: actor == ANA)
        ask = lambda actor=ANA, context=WHATSAPP_PRIVATE, **extra: ingress.request(  # noqa: E731
            OPERATION, ORG, AGENT, actor, 'default', context, action=None, arguments={}, turn=dict(conversation='whatsapp', message='m', text='', shown=[]), **extra)
        self.assertEqual([app['aplicativo'] for app in ask()['aplicativos_conectados']], ['gmail'])
        for wrong in (dict(actor=RUI), dict(context=None), dict(tool_name='x')):
            with self.assertRaises(BrokerError):
                ask(**wrong)


if __name__ == '__main__':
    unittest.main()
