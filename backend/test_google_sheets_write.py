"""Mocked contract tests for bounded Google Sheets reads and writes."""
import inspect
import json
import unittest

from backend.google_sheets_write import (ACTIONS, MAX_SEARCH_RESULTS, MAX_WRITE_COLUMNS,
                                         MAX_WRITE_ROWS, READ_ACTIONS, VALUES_PARAMETERS)
from backend.operations import BrokerError


ACCOUNT = 'ca_sheets'
USER = 'user_fixture'
SPREADSHEET_ID = '1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-'


class Proxy:
    def __init__(self, *responses):
        self.responses = list(responses) or [{}]
        self.calls = []

    def __call__(self, method, path, body):
        self.calls.append((method, path, body))
        value = self.responses[min(len(self.calls) - 1, len(self.responses) - 1)]
        if isinstance(value, tuple):
            status, data = value
        else:
            status, data = 200, value
        return {'status': status, 'data': data, 'headers': {'authorization': 'PRIVATE'}}


class GoogleSheetsWriteTests(unittest.TestCase):
    def assert_code(self, code, callback):
        with self.assertRaises(BrokerError) as raised:
            callback()
        self.assertEqual(raised.exception.code, code)

    def test_catalog_contracts_are_immutable_and_have_final_names(self):
        self.assertEqual(set(READ_ACTIONS), {
            'google_sheets_find_spreadsheets', 'google_sheets_list_tabs',
        })
        self.assertEqual(set(ACTIONS), {
            'google_sheets_create_spreadsheet', 'google_sheets_update_range',
            'google_sheets_append_rows', 'google_sheets_add_tab',
        })
        for catalog in (READ_ACTIONS, ACTIONS):
            for action in catalog.values():
                self.assertEqual(action.toolkit, 'googlesheets')
                self.assertTrue(action.description)
                self.assertTrue(action.label)
                self.assertFalse(action.parameters['additionalProperties'])
                schema = action.parameters
                schema['type'] = 'string'
                self.assertEqual(action.parameters['type'], 'object')
            with self.assertRaises(TypeError):
                catalog['unsafe'] = next(iter(catalog.values()))
        self.assertIn('operation_id', inspect.signature(
            ACTIONS['google_sheets_update_range'].execute).parameters)
        self.assertEqual(VALUES_PARAMETERS['properties']['valores']['maxItems'], MAX_WRITE_ROWS)
        row = VALUES_PARAMETERS['properties']['valores']['items']
        self.assertEqual(row['maxItems'], MAX_WRITE_COLUMNS)
        self.assertEqual(row['items']['type'], ['string', 'number', 'boolean', 'null'])

    def test_find_spreadsheets_uses_drive_scope_on_same_sheets_account(self):
        proxy = Proxy({'files': [{
            'id': SPREADSHEET_ID, 'name': 'Plano 2027',
            'modifiedTime': '2026-11-23T12:00:00.000Z', 'owners': ['PRIVATE'],
        }], 'nextPageToken': 'PRIVATE_CURSOR'})
        result = READ_ACTIONS['google_sheets_find_spreadsheets'].execute(
            proxy, ACCOUNT, USER, {'consulta': "  plano d'ação  "})
        self.assertEqual(result, {'planilhas': [{
            'planilha_id': SPREADSHEET_ID, 'titulo': 'Plano 2027',
            'modificada_em': '2026-11-23T12:00:00.000Z',
        }], 'truncated': True})
        self.assertNotIn('PRIVATE', json.dumps(result))
        method, path, request = proxy.calls[0]
        self.assertEqual((method, path), ('POST', '/tools/execute/proxy'))
        self.assertEqual((request['connected_account_id'], request['user_id']), (ACCOUNT, USER))
        self.assertEqual(request['endpoint'], 'https://www.googleapis.com/drive/v3/files')
        self.assertEqual(request['method'], 'GET')
        parameters = {item['name']: item['value'] for item in request['parameters']}
        self.assertIn("mimeType = 'application/vnd.google-apps.spreadsheet'", parameters['q'])
        self.assertIn("fullText contains 'plano d\\'ação'", parameters['q'])
        self.assertEqual(parameters['pageSize'], str(MAX_SEARCH_RESULTS))

    def test_tab_inspection_returns_headers_and_safe_target_ranges(self):
        metadata = {
            'spreadsheetId': SPREADSHEET_ID,
            'properties': {'title': 'Pipeline'},
            'sheets': [
                {'properties': {'sheetId': 7, 'title': "Vendas d'Hoje",
                                'gridProperties': {'rowCount': 5000, 'columnCount': 3,
                                                   'frozenRowCount': 1}}},
                {'properties': {'sheetId': 8, 'title': 'Arquivo', 'index': 1,
                                'hidden': True, 'sheetType': 'OBJECT'}},
            ],
        }
        proxy = Proxy(metadata, {'valueRanges': [{'values': [['Cliente', 'Status', '']]}]})
        result = READ_ACTIONS['google_sheets_list_tabs'].execute(
            proxy, ACCOUNT, USER, {'planilha_id': SPREADSHEET_ID})
        self.assertEqual(result['titulo'], 'Pipeline')
        visible, hidden = result['abas']
        self.assertEqual(visible['cabecalhos'], ['Cliente', 'Status'])
        self.assertEqual(visible['intervalo_cabecalho'], "'Vendas d''Hoje'!A1:B1")
        self.assertEqual(visible['intervalo_tabela'], "'Vendas d''Hoje'!A1:B1000")
        self.assertEqual((visible['linhas_congeladas'], hidden['oculta'], hidden['tipo']), (1, True, 'OBJECT'))
        self.assertNotIn('cabecalhos', hidden)
        self.assertEqual(len(proxy.calls), 2)
        first = proxy.calls[0][2]
        self.assertEqual(first['endpoint'], f'https://sheets.googleapis.com/v4/spreadsheets/{SPREADSHEET_ID}')
        second = proxy.calls[1][2]
        self.assertTrue(second['endpoint'].endswith('/values:batchGet'))
        ranges = [part['value'] for part in second['parameters'] if part['name'] == 'ranges']
        self.assertEqual(ranges, ["'Vendas d''Hoje'!A1:C1"])

    def test_create_spreadsheet_posts_only_safe_fields_and_derives_url(self):
        proxy = Proxy({
            'spreadsheetId': SPREADSHEET_ID, 'properties': {'title': 'Plano anual'},
            'sheets': [{'properties': {'sheetId': 0, 'title': 'Dados', 'private': 'PRIVATE'}}],
            'spreadsheetUrl': 'https://evil.invalid/PRIVATE',
        })
        result = ACTIONS['google_sheets_create_spreadsheet'].execute(
            proxy, ACCOUNT, USER, {'titulo': '  Plano  anual ', 'primeira_aba': ' Dados '},
            operation_id='trusted-op')
        self.assertEqual(result, {
            'planilha_id': SPREADSHEET_ID, 'titulo': 'Plano anual',
            'url': f'https://docs.google.com/spreadsheets/d/{SPREADSHEET_ID}/edit',
            'primeira_aba': {'sheet_id': 0, 'titulo': 'Dados'},
        })
        request = proxy.calls[0][2]
        self.assertEqual(request['endpoint'], 'https://sheets.googleapis.com/v4/spreadsheets')
        self.assertEqual(request['method'], 'POST')
        self.assertEqual(request['body'], {
            'properties': {'title': 'Plano anual'},
            'sheets': [{'properties': {'title': 'Dados'}}],
        })
        self.assertNotIn('operation', json.dumps(request).lower())

    def test_update_range_uses_raw_and_projects_counts(self):
        response = {
            'spreadsheetId': SPREADSHEET_ID, 'updatedRange': "'Dados'!A2:C3",
            'updatedRows': 2, 'updatedColumns': 3, 'updatedCells': 6,
            'updatedData': {'values': [['PRIVATE']]},
        }
        proxy = Proxy(response)
        args = {'planilha_id': SPREADSHEET_ID, 'intervalo': "'Dados'!A2:C3",
                'valores': [['Ana', 42, True], ['=SUM(A1:A2)', None, 3.5]]}
        result = ACTIONS['google_sheets_update_range'].execute(
            proxy, ACCOUNT, USER, args, operation_id='op-update')
        self.assertEqual(result, {
            'planilha_id': SPREADSHEET_ID, 'intervalo_atualizado': "'Dados'!A2:C3",
            'linhas_atualizadas': 2, 'colunas_atualizadas': 3, 'celulas_atualizadas': 6,
        })
        request = proxy.calls[0][2]
        self.assertEqual(request['method'], 'PUT')
        self.assertTrue(request['endpoint'].endswith('/values/%27Dados%27!A2:C3'))
        parameters = {item['name']: item['value'] for item in request['parameters']}
        self.assertEqual(parameters, {'valueInputOption': 'RAW', 'includeValuesInResponse': 'false'})
        self.assertEqual(request['body']['values'][1][0], '=SUM(A1:A2)')

    def test_append_rows_uses_insert_rows_and_requires_matching_width(self):
        proxy = Proxy({
            'spreadsheetId': SPREADSHEET_ID, 'tableRange': "'Dados'!A1:C10",
            'updates': {'spreadsheetId': SPREADSHEET_ID, 'updatedRange': "'Dados'!A11:C11",
                        'updatedRows': 1, 'updatedColumns': 3, 'updatedCells': 3},
        })
        args = {'planilha_id': SPREADSHEET_ID, 'intervalo': "'Dados'!A1:C1",
                'valores': [['Bia', 'Ativo', 10]]}
        result = ACTIONS['google_sheets_append_rows'].execute(
            proxy, ACCOUNT, USER, args, operation_id='op-append')
        self.assertEqual(result['intervalo_tabela_anterior'], "'Dados'!A1:C10")
        request = proxy.calls[0][2]
        self.assertTrue(request['endpoint'].endswith('/values/%27Dados%27!A1:C1:append'))
        parameters = {item['name']: item['value'] for item in request['parameters']}
        self.assertEqual(parameters['valueInputOption'], 'RAW')
        self.assertEqual(parameters['insertDataOption'], 'INSERT_ROWS')

        invalid = {**args, 'valores': [['Bia', 'Ativo']]}
        rejected = Proxy()
        self.assert_code('invalid_change', lambda: ACTIONS['google_sheets_append_rows'].execute(
            rejected, ACCOUNT, USER, invalid, operation_id='op'))
        self.assertEqual(rejected.calls, [])

    def test_add_tab_uses_one_atomic_add_sheet_request(self):
        proxy = Proxy({'spreadsheetId': SPREADSHEET_ID, 'replies': [
            {'addSheet': {'properties': {'sheetId': 12, 'title': 'Novembro', 'private': 'PRIVATE'}}},
        ]})
        result = ACTIONS['google_sheets_add_tab'].execute(
            proxy, ACCOUNT, USER, {'planilha_id': SPREADSHEET_ID, 'titulo': ' Novembro '},
            operation_id='op-tab')
        self.assertEqual(result, {'planilha_id': SPREADSHEET_ID,
                                  'aba': {'sheet_id': 12, 'titulo': 'Novembro'}})
        request = proxy.calls[0][2]
        self.assertEqual(request['endpoint'],
                         f'https://sheets.googleapis.com/v4/spreadsheets/{SPREADSHEET_ID}:batchUpdate')
        self.assertEqual(request['body'], {
            'requests': [{'addSheet': {'properties': {'title': 'Novembro'}}}],
        })

    def test_invalid_inputs_never_reach_proxy(self):
        valid_values = {'planilha_id': SPREADSHEET_ID, 'intervalo': "'Dados'!A1:C2",
                        'valores': [['a', 'b', 'c']]}
        invalid = (
            {},
            {**valid_values, 'planilha_id': 'https://docs.google.com/spreadsheets/d/' + SPREADSHEET_ID},
            {**valid_values, 'intervalo': 'A1:C2'},
            {**valid_values, 'intervalo': "'Dados'!A1:AA1"},
            {**valid_values, 'intervalo': "'Dados'!A1:C101"},
            {**valid_values, 'valores': [['a'], ['b', 'c']]},
            {**valid_values, 'valores': [[{'unsafe': True}]]},
            {**valid_values, 'valores': [[float('nan')]]},
            {**valid_values, 'valores': [['x' * 2001]]},
            {**valid_values, 'endpoint': 'https://evil.invalid'},
        )
        for args in invalid:
            proxy = Proxy()
            with self.subTest(args=args):
                self.assert_code('invalid_change', lambda args=args: ACTIONS[
                    'google_sheets_update_range'].execute(proxy, ACCOUNT, USER, args, operation_id='op'))
                self.assertEqual(proxy.calls, [])

        for action, args in (
            ('google_sheets_create_spreadsheet', {'titulo': 'x', 'url': 'https://evil.invalid'}),
            ('google_sheets_add_tab', {'planilha_id': SPREADSHEET_ID, 'titulo': 'Bad/Name'}),
        ):
            proxy = Proxy()
            self.assert_code('invalid_change', lambda action=action, args=args: ACTIONS[action].execute(
                proxy, ACCOUNT, USER, args, operation_id='op'))
            self.assertEqual(proxy.calls, [])

    def test_provider_errors_and_malformed_successes_are_rejected(self):
        args = {'planilha_id': SPREADSHEET_ID, 'intervalo': "'Dados'!A1:B1",
                'valores': [['a', 'b']]}
        for status, code in ((401, 'integration_authorization_required'),
                             (403, 'integration_authorization_required'),
                             (400, 'google_sheets_change_rejected'),
                             (404, 'google_sheets_change_rejected'),
                             (429, 'integration_response_invalid'),
                             (500, 'integration_response_invalid')):
            with self.subTest(status=status):
                proxy = Proxy((status, {}))
                self.assert_code(code, lambda proxy=proxy: ACTIONS['google_sheets_update_range'].execute(
                    proxy, ACCOUNT, USER, args, operation_id='op'))
        malformed = Proxy({'spreadsheetId': SPREADSHEET_ID, 'updatedRange': "'Dados'!A1:B1",
                           'updatedRows': 1, 'updatedColumns': 2, 'updatedCells': 5000})
        self.assert_code('integration_response_invalid', lambda: ACTIONS[
            'google_sheets_update_range'].execute(malformed, ACCOUNT, USER, args, operation_id='op'))


if __name__ == '__main__':
    unittest.main()
