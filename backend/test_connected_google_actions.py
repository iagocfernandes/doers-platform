import json
import unittest
from unittest.mock import Mock

from backend.connected_google_actions import GOOGLE_SUPER_READ_ACTIONS, GOOGLE_SUPER_TOOLKIT, READ_ACTIONS, provider_hint
from backend.operations import BrokerError


class GoogleSuperReadTests(unittest.TestCase):
    def call(self, name, slug, args, data, *, account_id='ca_iago', provider_args=None):
        http = Mock(return_value={'successful': True, 'data': data})
        result = GOOGLE_SUPER_READ_ACTIONS['google_super_' + name].execute(http, account_id, 'doers:iago', args)
        http.assert_called_once_with('POST', '/tools/execute/GOOGLESUPER_' + slug, {
            'connected_account_id': account_id, 'user_id': 'doers:iago', 'version': 'latest',
            'arguments': provider_args,
        })
        return result

    def test_pilot_catalog_requires_explicit_alias_and_keeps_legacy_reads_separate(self):
        self.assertTrue(GOOGLE_SUPER_READ_ACTIONS.keys().isdisjoint(READ_ACTIONS))
        for name, action in GOOGLE_SUPER_READ_ACTIONS.items():
            with self.subTest(name=name):
                schema = action.parameters
                self.assertEqual(action.toolkit, GOOGLE_SUPER_TOOLKIT)
                self.assertIn('account_alias', schema['properties'])
                self.assertIn('account_alias', schema['required'])
                self.assertFalse(schema['additionalProperties'])

    def test_explicit_google_super_mentions_preserve_legacy_provider_hints(self):
        self.assertEqual(provider_hint('Qual é o e-mail da conta Google Super?'), GOOGLE_SUPER_TOOLKIT)
        self.assertEqual(provider_hint('Qual é a conta Google Workspace?'), GOOGLE_SUPER_TOOLKIT)
        self.assertEqual(provider_hint('Busque no Gmail do Google Workspace.'), 'gmail')
        self.assertEqual(provider_hint('Mostre a planilha.'), 'googlesheets')

    def test_identity_returns_only_the_email_selected_by_the_connected_account(self):
        for account_id, address in (('ca_personal', 'iago@example.org'), ('ca_work', 'iago@empresa.example')):
            with self.subTest(account_id=account_id):
                data = {'user': {'emailAddress': address, 'displayName': 'Nome', 'permissionId': 'secret'}}
                result = self.call('account_identity', 'GET_ABOUT', {}, {'response_data': data},
                                   account_id=account_id, provider_args={'fields': 'user(emailAddress)'})
                self.assertEqual(result, {'email': address})

    def test_drive_search_keeps_query_literal_and_projects_metadata(self):
        result = self.call('search_files', 'FIND_FILE', {'consulta': "D'Ávila\\2026"}, {
            'files': [{'id': 'doc-1', 'name': 'Plano comercial', 'mimeType': 'application/vnd.google-apps.document',
                       'modifiedTime': '2026-12-01T15:00:00Z', 'owners': [{'emailAddress': 'outro@example.org'}]}],
            'incompleteSearch': True,
        }, provider_args={
            'q': "trashed = false and fullText contains 'D\\'Ávila\\\\2026'", 'pageSize': 20, 'spaces': 'drive',
            'fields': 'nextPageToken,incompleteSearch,files(id,name,mimeType,modifiedTime)',
        })
        self.assertEqual(result, {'files': [{'id': 'doc-1', 'name': 'Plano comercial',
            'mime_type': 'application/vnd.google-apps.document', 'modified_at': '2026-12-01T15:00:00Z'}],
            'truncated': True})

    def test_calendar_projects_primary_events_in_brasilia_time(self):
        result = self.call('list_events', 'EVENTS_LIST', {'data': '2026-12-02', 'data_final': '2026-12-03'}, {
            'items': [{'summary': 'Revisão', 'start': {'dateTime': '2026-12-02T17:00:00Z'},
                       'end': {'dateTime': '2026-12-02T18:00:00Z'}, 'description': 'Private notes'}],
        }, provider_args={
            'calendarId': 'primary', 'timeMin': '2026-12-02T00:00:00-03:00',
            'timeMax': '2026-12-04T00:00:00-03:00', 'timeZone': 'America/Sao_Paulo',
            'singleEvents': True, 'showDeleted': False, 'orderBy': 'startTime', 'maxResults': 30,
            'fields': 'nextPageToken,items(summary,start(date,dateTime),end(date,dateTime))',
        })
        self.assertEqual(result['events'], [{'title': 'Revisão', 'start': '2026-12-02T14:00:00-03:00',
                                             'end': '2026-12-02T15:00:00-03:00', 'all_day': False}])

    def test_sheets_accepts_json_data_and_limits_cell_output(self):
        spreadsheet_id = 'sheet_id_0123456789012345'
        result = self.call('read_sheet_values', 'GET_SPREADSHEET_VALUES', {
            'planilha_id': spreadsheet_id, 'intervalo': 'Dados!A1:A2',
        }, json.dumps({'range': 'Dados!A1:A2', 'majorDimension': 'ROWS', 'values': [['a'], ['á' * 200]]}),
            provider_args={'spreadsheet_id': spreadsheet_id, 'range': 'Dados!A1:A2',
                           'major_dimension': 'ROWS', 'value_render_option': 'FORMATTED_VALUE'})
        self.assertEqual(result['valores'][0], ['a'])
        self.assertLessEqual(len(result['valores'][1][0].encode('utf-8')), 300)
        self.assertTrue(result['truncated'])

    def test_docs_projects_body_text_including_a_table_without_provider_metadata(self):
        paragraph = {'paragraph': {'elements': [{'textRun': {'content': 'Primeira linha\n'}}]}}
        table_cell = {'paragraph': {'elements': [{'textRun': {'content': 'O' + 'ç' * 3_000}}]}}
        result = self.call('read_document', 'GET_DOCUMENT', {'documento_id': 'doc-1'}, {
            'documentId': 'doc-1', 'revisionId': 'private-rev', 'title': 'Ata', 'body': {'content': [
                paragraph, {'table': {'tableRows': [{'tableCells': [{'content': [table_cell]}]}]}},
            ]},
        }, provider_args={'document_id': 'doc-1', 'include_tabs_content': False})
        self.assertEqual(set(result), {'documento_id', 'titulo', 'texto', 'truncated'})
        self.assertTrue(result['texto'].startswith('Primeira linha\nOç'))
        self.assertLessEqual(len(result['texto'].encode('utf-8')), 6_000)
        self.assertTrue(result['truncated'])

    def test_invalid_args_do_not_execute_and_provider_error_stays_private(self):
        action = GOOGLE_SUPER_READ_ACTIONS['google_super_read_document']
        http = Mock()
        with self.assertRaises(BrokerError) as invalid:
            action.execute(http, 'ca_iago', 'owner', {'documento_id': 'https://example.com'})
        self.assertEqual(invalid.exception.code, 'invalid_change')
        http.assert_not_called()
        http.return_value = {'successful': False, 'data': {'error': {'code': 403}}, 'error': 'private upstream error'}
        with self.assertRaises(BrokerError) as denied:
            action.execute(http, 'ca_iago', 'owner', {'documento_id': 'doc-1'})
        self.assertEqual(denied.exception.code, 'integration_authorization_required')
        self.assertNotIn('private upstream error', str(denied.exception))
