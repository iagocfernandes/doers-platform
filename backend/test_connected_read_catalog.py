"""Focused fixtures for the fixed Composio read catalog; never use the network."""
import json
import unittest
from time import monotonic
from unittest.mock import patch

from backend.connected_read_catalog import (ACTIONS, GMAIL_RESULTS, MAX_RESULTS, SHEETS_MAX_COLUMNS,
                                            SHEETS_MAX_OUTPUT_BYTES, SHEETS_MAX_ROWS, XLSX_MIME, _download_xlsx,
                                            single_clickup_list)
from backend.google_calendar_read import TOOL_NAME as CALENDAR_TOOL
from backend.operations import BrokerError


ACCOUNT, USER = 'ca_fixture', 'doers_fixture'


class Proxy:
    def __init__(self, data=None, status=200):
        values = data if isinstance(data, tuple) else ({} if data is None else data,)
        self.responses = [{'status': status, 'data': value,
                           'headers': {'authorization': 'PRIVATE_HEADER'}} for value in values]
        self.calls = []

    def __call__(self, method, path, body):
        self.calls.append((method, path, body))
        return self.responses[min(len(self.calls) - 1, len(self.responses) - 1)]


class ConnectedReadCatalogTests(unittest.TestCase):
    provider_results = {
        CALENDAR_TOOL: ({'items': []}, {'calendar': 'primary', 'time_zone': 'America/Sao_Paulo',
                                       'start_date': '2026-11-22', 'end_date': '2026-11-22',
                                       'events': [], 'truncated': False}),
        'gmail_search_messages': (({'messages': [{'id': 'm_1', 'threadId': 't_1', 'body': 'PRIVATE'}],
                                    'resultSizeEstimate': 9, 'nextPageToken': 'PRIVATE_CURSOR'},
                                   {'id': 'm_1', 'threadId': 't_1', 'internalDate': '1795388400000',
                                    'snippet': 'Resumo útil', 'payload': {'headers': [
                                        {'name': 'Subject', 'value': 'Planejamento'},
                                        {'name': 'From', 'value': 'Ana <ana@example.com>'},
                                        {'name': 'Date', 'value': 'Sun, 22 Nov 2026 12:00:00 -0300'},
                                        {'name': 'X-Private', 'value': 'PRIVATE'}]}}),
                                  {'messages': [{'id': 'm_1', 'thread_id': 't_1', 'subject': 'Planejamento',
                                                 'from': 'Ana <ana@example.com>',
                                                 'date': 'Sun, 22 Nov 2026 12:00:00 -0300',
                                                 'received_at': '2026-11-22T20:00:00-03:00',
                                                 'snippet': 'Resumo útil'}],
                                   'result_count_estimate': 9, 'truncated': True}),
        'google_drive_search_files': ({'files': [{'id': 'f_1', 'name': 'Plano', 'mimeType': 'text/plain',
                                                  'modifiedTime': '2026-11-22T12:00:00Z', 'owners': ['PRIVATE']}],
                                       'nextPageToken': 'PRIVATE_CURSOR'},
                                      {'files': [{'id': 'f_1', 'name': 'Plano', 'mime_type': 'text/plain',
                                                  'modified_at': '2026-11-22T12:00:00Z'}], 'truncated': True}),
        'google_sheets_read_values': ({'range': 'Dados!A1:C2', 'values': [
            ['Cliente', 'Status', 'Total'], ['Ana', 'Ativo', '42']]},
            {'planilha_id': '1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-', 'intervalo': 'Dados!A1:C2',
             'valores': [['Cliente', 'Status', 'Total'], ['Ana', 'Ativo', '42']], 'truncated': False}),
        'slack_search_messages': ({'ok': True, 'messages': {'matches': [
            {'text': 'Status', 'ts': '1763812800.000001', 'username': 'Ana',
             'channel': {'name': 'geral', 'id': 'PRIVATE'}, 'permalink': 'PRIVATE'}],
            'paging': {'pages': 2}}},
                                  {'messages': [{'text': 'Status', 'timestamp': '1763812800.000001',
                                                 'channel': 'geral', 'author': 'Ana'}], 'truncated': True}),
        'notion_search_pages': ({'results': [{'object': 'page', 'id': 'page-1',
                                              'last_edited_time': '2026-11-22T12:00:00.000Z',
                                              'properties': {'Name': {'type': 'title', 'title': [
                                                  {'plain_text': 'Planejamento', 'private': 'PRIVATE'}]}}}],
                                 'has_more': False, 'next_cursor': 'PRIVATE_CURSOR'},
                                {'results': [{'id': 'page-1', 'type': 'page', 'title': 'Planejamento',
                                              'last_edited_at': '2026-11-22T12:00:00.000Z'}],
                                 'truncated': False}),
        'github_search_issues': ({'items': [{'number': 7, 'title': 'Falha no login', 'state': 'open',
                                             'updated_at': '2026-11-22T12:00:00Z',
                                             'repository_url': 'https://api.github.com/repos/acme/app',
                                             'body': 'PRIVATE'}], 'total_count': 3, 'incomplete_results': False},
                                  {'issues': [{'repository': 'acme/app', 'number': 7, 'title': 'Falha no login',
                                               'state': 'open', 'updated_at': '2026-11-22T12:00:00Z'}],
                                   'total_count': 3, 'truncated': True}),
        'clickup_list_workspaces': ({'teams': [{'id': '123', 'name': 'Operações', 'members': ['PRIVATE']}]},
                                    {'workspaces': [{'id': '123', 'name': 'Operações'}]}),
        'clickup_list_tasks': ({'tasks': [{'id': 'task_1', 'name': 'Revisar proposta',
                                           'status': {'status': 'aberta', 'private': 'PRIVATE'},
                                           'due_date': '1795489200000', 'description': 'PRIVATE'}]},
                               {'workspace_id': '123', 'tasks': [{'id': 'task_1', 'name': 'Revisar proposta',
                                                                  'status': 'aberta',
                                                                  'due_at': '2026-11-24T00:00:00-03:00'}],
                                'truncated': False}),
        'hubspot_search_contacts': ({'results': [{'id': '17', 'properties': {
            'firstname': 'Ana', 'lastname': 'Silva', 'company': 'Exemplo', 'email': 'ana@example.com',
            'lifecyclestage': 'lead', 'phone': 'PRIVATE'}}], 'paging': {'next': {'after': 'PRIVATE_CURSOR'}}},
            {'contacts': [{'id': '17', 'firstname': 'Ana', 'lastname': 'Silva', 'company': 'Exemplo',
                           'email': 'ana@example.com', 'lifecyclestage': 'lead'}], 'truncated': True}),
    }

    args = {
        CALENDAR_TOOL: {'data': '2026-11-22'},
        'google_sheets_read_values': {'planilha_id': '1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-',
                                      'intervalo': 'Dados!A1:C2'},
        'clickup_list_workspaces': {},
        'clickup_list_tasks': {'workspace_id': '123', 'data_inicial': '2026-11-01',
                               'data_final': '2026-11-22', 'incluir_concluidas': False},
    }

    def assert_code(self, code, function):
        with self.assertRaises(BrokerError) as raised:
            function()
        self.assertEqual(raised.exception.code, code)

    def test_catalog_metadata_is_immutable(self):
        self.assertEqual(set(ACTIONS), set(self.provider_results) |
                         {'google_drive_analyze_xlsx', 'google_sheets_analyze_workbook',
                          'clickup_list_spaces', 'clickup_find_lists', 'clickup_list_shared_lists', 'clickup_list_recent_tasks'})
        for action in ACTIONS.values():
            self.assertTrue(action.toolkit)
            self.assertTrue(action.label)
            self.assertIn('dados externos', action.description.lower())
            self.assertFalse(action.parameters['additionalProperties'])
            schema = action.parameters
            self.assertIsInstance(json.dumps(schema), str)
            schema['type'] = 'string'
            self.assertEqual(action.parameters['type'], 'object')
        with self.assertRaises(TypeError):
            ACTIONS['unsafe'] = next(iter(ACTIONS.values()))

    def test_every_action_uses_only_fixed_bounded_proxy_requests_and_projects_private_fields_out(self):
        endpoints = set()
        for name, (provider_data, expected) in self.provider_results.items():
            with self.subTest(action=name):
                proxy = Proxy(provider_data)
                arguments = self.args.get(name, {'consulta': 'planejamento'})
                result = ACTIONS[name].execute(proxy, ACCOUNT, USER, arguments)
                self.assertEqual(result, expected)
                self.assertNotIn('PRIVATE', json.dumps(result))
                self.assertEqual(len(proxy.calls), 2 if name == 'gmail_search_messages' else 1)
                endpoints.add(proxy.calls[0][2]['endpoint'])
                for method, path, body in proxy.calls:
                    self.assertEqual((method, path), ('POST', '/tools/execute/proxy'))
                    self.assertEqual((body['connected_account_id'], body['user_id']), (ACCOUNT, USER))
                    self.assertIn(body['method'], ('GET', 'POST'))
                    self.assertTrue(body['endpoint'].startswith('https://'))
                    serialized = json.dumps(body).lower()
                    self.assertNotIn('authorization', serialized)
                    self.assertNotIn('credential', serialized)
        # ClickUp actions deliberately share the official API host but not a path.
        self.assertEqual(len(endpoints), len(self.provider_results))

    def test_search_arguments_cannot_select_endpoint_account_slug_or_pagination(self):
        invalid = (None, {}, {'consulta': ''}, {'consulta': 'x' * 201},
                   {'consulta': 'ok', 'endpoint': 'https://evil.invalid'},
                   {'consulta': 'ok', 'account_id': 'other'}, {'consulta': 'ok', 'channel': 'private'},
                   {'consulta': 'ok', 'page': 2}, {'consulta': 'bad\x00query'})
        for name in ('gmail_search_messages', 'google_drive_search_files', 'slack_search_messages',
                     'notion_search_pages', 'github_search_issues', 'hubspot_search_contacts'):
            for arguments in invalid:
                proxy = Proxy()
                with self.subTest(action=name, arguments=arguments):
                    self.assert_code('invalid_change', lambda: ACTIONS[name].execute(proxy, ACCOUNT, USER, arguments))
                    self.assertEqual(proxy.calls, [])

    def test_search_queries_and_result_counts_are_bounded(self):
        for name in ('gmail_search_messages', 'google_drive_search_files', 'slack_search_messages',
                     'notion_search_pages', 'github_search_issues', 'hubspot_search_contacts'):
            provider_data = self.provider_results[name][0]
            proxy = Proxy(provider_data)
            ACTIONS[name].execute(proxy, ACCOUNT, USER, {'consulta': '  status:open  "urgente"  '})
            body = proxy.calls[0][2]
            query_values = [part['value'] for part in body.get('parameters', []) if part['type'] == 'query']
            query_values.append(json.dumps(body.get('body', {})))
            self.assertTrue(any('status:open' in str(value) for value in query_values))
            self.assertLess(len(json.dumps(body)), 1600)
            self.assertTrue(any(str(size) in str(value) for size in (GMAIL_RESULTS, MAX_RESULTS) for value in query_values))

    def test_clickup_workspace_and_date_range_are_strict_and_bounded(self):
        action = ACTIONS['clickup_list_tasks']
        invalid = (
            {},
            {'workspace_id': '../other', 'data_inicial': '2026-11-01', 'data_final': '2026-11-02'},
            {'workspace_id': '123', 'data_inicial': '2026-11-01', 'data_final': '2027-11-02'},
            {'workspace_id': '123', 'data_inicial': '2026-11-10', 'data_final': '2026-11-01'},
            {'workspace_id': '123', 'data_inicial': '2026-11-01', 'data_final': '2026-11-02',
             'incluir_concluidas': 1},
            {'workspace_id': '123', 'data_inicial': '2026-11-01', 'data_final': '2026-11-02',
             'url': 'https://evil.invalid'},
        )
        for arguments in invalid:
            proxy = Proxy()
            self.assert_code('invalid_change', lambda arguments=arguments: action.execute(proxy, ACCOUNT, USER, arguments))
            self.assertEqual(proxy.calls, [])
        proxy = Proxy(self.provider_results['clickup_list_tasks'][0])
        action.execute(proxy, ACCOUNT, USER, self.args['clickup_list_tasks'])
        body = proxy.calls[0][2]
        self.assertEqual(body['endpoint'], 'https://api.clickup.com/api/v2/team/123/task')
        params = {item['name']: item['value'] for item in body['parameters']}
        self.assertEqual((params['page'], params['subtasks'], params['include_closed']), ('0', 'false', 'false'))

    def test_google_sheets_accepts_only_a_strict_id_and_small_explicit_a1_range(self):
        action = ACTIONS['google_sheets_read_values']
        invalid = (
            {},
            {'planilha_id': 'https://docs.google.com/spreadsheets/d/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-',
             'intervalo': 'Dados!A1:C2'},
            {'planilha_id': 'short', 'intervalo': 'Dados!A1:C2'},
            {'planilha_id': '1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-', 'intervalo': 'A:A'},
            {'planilha_id': '1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-', 'intervalo': 'Dados!A1:C21'},
            {'planilha_id': '1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-', 'intervalo': 'Dados!A1:K20'},
            {'planilha_id': '1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-', 'intervalo': 'Dados!A:A'},
            {'planilha_id': '1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-', 'intervalo': 'Dados!A1:C2',
             'url': 'https://evil.invalid'},
        )
        for arguments in invalid:
            proxy = Proxy()
            with self.subTest(arguments=arguments):
                self.assert_code('invalid_change', lambda arguments=arguments: action.execute(proxy, ACCOUNT, USER, arguments))
                self.assertEqual(proxy.calls, [])
        proxy = Proxy(self.provider_results['google_sheets_read_values'][0])
        result = action.execute(proxy, ACCOUNT, USER, self.args['google_sheets_read_values'])
        self.assertEqual(result, self.provider_results['google_sheets_read_values'][1])
        body = proxy.calls[0][2]
        self.assertEqual(body['endpoint'], 'https://sheets.googleapis.com/v4/spreadsheets/1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-/values/Dados!A1:C2')
        self.assertEqual(body['method'], 'GET')
        self.assertEqual({item['name']: item['value'] for item in body['parameters']}, {
            'majorDimension': 'ROWS', 'valueRenderOption': 'FORMATTED_VALUE', 'fields': 'values'})
        single = action.execute(Proxy({'values': [['Ana']]}), ACCOUNT, USER, {
            'planilha_id': '1AbCdEfGhIjKlMnOpQrStUvWxYz0123456789_-', 'intervalo': "'Dados 2026'!A1"})
        self.assertEqual(single['valores'], [['Ana']])
        self.assertFalse(single['truncated'])

    def test_clickup_discovery_uses_fixed_paths_to_find_the_confirmation_target(self):
        spaces = Proxy({'spaces': [{'id': '456', 'name': 'Space'}]})
        result = ACTIONS['clickup_list_spaces'].execute(spaces, ACCOUNT, USER, {'workspace_id': '123'})
        self.assertEqual(result['spaces'], [{'id': '456', 'name': 'Space'}])
        self.assertEqual(spaces.calls[0][2]['endpoint'], 'https://api.clickup.com/api/v2/team/123/space')
        locations = Proxy(({'lists': [{'id': '789', 'name': 'List'}]}, {'folders': []}))
        result = ACTIONS['clickup_find_lists'].execute(locations, ACCOUNT, USER, {'space_id': '456'})
        self.assertEqual(result['lists'], [{'id': '789', 'name': 'List'}])
        self.assertEqual(len(locations.calls), 2)
        self.assertTrue(all(call[2]['method'] == 'GET' for call in locations.calls))

    def test_clickup_default_checks_folder_lists_before_selecting_a_destination(self):
        hierarchy = (
            {'teams': [{'id': '123', 'name': 'Workspace'}]},
            {'spaces': [{'id': '456', 'name': 'Space'}]},
            {'lists': [{'id': '789', 'name': 'List'}]},
        )
        proxy = Proxy((*hierarchy, {'folders': []}, {'shared': {'lists': [], 'folders': []}}))
        self.assertEqual(single_clickup_list(proxy, ACCOUNT, USER), '789')
        self.assertTrue(all(call[2]['method'] == 'GET' for call in proxy.calls))

        proxy = Proxy((*hierarchy, {'folders': [
            {'id': '300', 'name': 'Pasta', 'lists': [{'id': '790', 'name': 'Outra lista'}]}]}))
        with self.assertRaises(BrokerError) as raised:
            single_clickup_list(proxy, ACCOUNT, USER)
        self.assertEqual(raised.exception.code, 'clickup_list_ambiguous')

    def test_clickup_shared_lists_and_recent_tasks_without_due_date(self):
        proxy = Proxy({'shared': {'lists': [{'id': '789', 'name': 'CRM Comercial 2'}], 'folders': [], 'tasks': []}})
        result = ACTIONS['clickup_list_shared_lists'].execute(proxy, ACCOUNT, USER, {'workspace_id': '123'})
        self.assertEqual(result['lists'], [{'id': '789', 'name': 'CRM Comercial 2'}])
        self.assertTrue(proxy.calls[0][2]['endpoint'].endswith('/team/123/shared'))

        proxy = Proxy({'tasks': [{'id': 'task1', 'name': 'Proposta', 'status': {'status': 'Aberta'},
                                  'date_created': '1795474800000', 'due_date': None}], 'last_page': True})
        result = ACTIONS['clickup_list_recent_tasks'].execute(proxy, ACCOUNT, USER, {'list_id': '789'})
        self.assertEqual(result['tasks'][0]['url'], 'https://app.clickup.com/t/task1')
        self.assertIsNone(result['tasks'][0]['due_at'])
        self.assertFalse(result['truncated'])

    def test_google_sheets_reads_first_visible_tab_without_requiring_its_name(self):
        args = {**self.args['google_sheets_read_values'], 'intervalo': 'A1:C2'}
        proxy = Proxy({'values': [['Cliente', 'Status']]})
        action = ACTIONS['google_sheets_read_values']
        self.assertEqual(action.execute(proxy, ACCOUNT, USER, args)['valores'], [['Cliente', 'Status']])
        self.assertTrue(proxy.calls[0][2]['endpoint'].endswith('/values/A1:C2'))

    def test_google_sheets_workbook_uses_all_visible_tabs_and_counts_rows_beyond_samples(self):
        metadata = {'properties': {'title': 'Operação'}, 'sheets': [
            {'properties': {'title': "Novembro  d'Água"}},
            {'properties': {'title': 'Resumo'}},
            {'properties': {'title': 'Oculta', 'hidden': True}},
        ]}
        proxy = Proxy((metadata, {'valueRanges': [{'values': [['Cliente'], ['Ana'], [],
                         ['Bia'], ['Carla', '42']]}, {'values': [['Status'], ['Ativo']]}]}))
        action = ACTIONS['google_sheets_analyze_workbook']
        data = action.execute(proxy, ACCOUNT, USER,
                              {'planilha_id': self.args['google_sheets_read_values']['planilha_id']})
        self.assertTrue(data['complete'])
        self.assertEqual(data['abas_ocultas'], 1)
        self.assertEqual([sheet['linhas_preenchidas'] for sheet in data['abas']], [4, 2])
        self.assertEqual([sheet['celulas_preenchidas'] for sheet in data['abas']], [5, 2])
        query_ranges = [part['value'] for part in proxy.calls[1][2]['parameters'] if part['name'] == 'ranges']
        self.assertEqual(query_ranges, ["'Novembro  d''Água'", "'Resumo'"])
        self.assertEqual(len(data['abas'][0]['amostra']), 3)

    def test_drive_xlsx_download_is_bound_to_the_authorized_file_and_signature_stays_private(self):
        file_id = 'file_id_42'
        proxy = Proxy({'id': file_id, 'name': 'Disparos.xlsx', 'mimeType': XLSX_MIME,
                       'size': '3', 'capabilities': {'canDownload': True}})
        proxy.responses.append({'status': 200, 'binary_data': {'url': 'PRIVATE_SIGNED_URL'}})
        action = ACTIONS['google_drive_analyze_xlsx']
        with patch('backend.connected_read_catalog._download_xlsx', return_value=b'abc') as download:
            with patch('backend.xlsx_preview.summarize_xlsx', return_value={'complete': True, 'sheets': []}):
                result = action.execute(proxy, ACCOUNT, USER, {'arquivo_id': file_id})
        self.assertEqual(result, {'arquivo': 'Disparos.xlsx', 'complete': True, 'sheets': [], 'truncated': False})
        download.assert_called_once()
        self.assertEqual(download.call_args.args[:2], ({'url': 'PRIVATE_SIGNED_URL'}, 3))
        self.assertEqual([call[2]['endpoint'] for call in proxy.calls],
                         ['https://www.googleapis.com/drive/v3/files/file_id_42'] * 2)
        self.assertIn({'name': 'alt', 'value': 'media', 'type': 'query'}, proxy.calls[1][2]['parameters'])
        proxy = Proxy({'id': file_id, 'name': 'Documento', 'mimeType': 'text/plain',
                       'size': '3', 'capabilities': {'canDownload': True}})
        with patch('backend.connected_read_catalog._download_xlsx') as download:
            self.assertIn('error', action.execute(proxy, ACCOUNT, USER, {'arquivo_id': file_id}))
            download.assert_not_called()
        self.assertEqual(len(proxy.calls), 1)
        with patch('backend.connected_read_catalog.httpx.Client') as client:
            self.assert_code('integration_response_invalid', lambda: _download_xlsx(
                {'url': 'https://s3.amazonaws.com.evil.invalid/archive.xlsx'}, 3, 100))
            client.assert_not_called()

    def test_drive_download_accepts_signed_temporary_r2_and_rejects_lookalikes(self):
        host = 'temp.' + 'a' * 32 + '.r2.cloudflarestorage.com'
        query = '?X-Amz-Algorithm=AWS4-HMAC-SHA256&X-Amz-Signature=' + 'f' * 64
        with patch('backend.connected_read_catalog.httpx.Client') as client:
            request = client.return_value.__enter__.return_value
            response = request.stream.return_value.__enter__.return_value
            response.status_code = 200
            response.headers = {}
            response.iter_raw.return_value = iter([b'abc'])
            url = 'https://' + host + '/arquivo.xlsx' + query
            self.assertEqual(_download_xlsx({'url': url}, 3, monotonic() + 5), b'abc')
            request.stream.assert_called_once_with('GET', url, headers={'Accept-Encoding': 'identity'})
        for disallowed in (host + '.example.org', 'private.' + host):
            with patch('backend.connected_read_catalog.httpx.Client') as client:
                self.assert_code('integration_response_invalid', lambda: _download_xlsx(
                    {'url': 'https://' + disallowed + '/arquivo.xlsx' + query}, 3, monotonic() + 5))
                client.assert_not_called()

    def test_google_sheets_rejects_unbounded_provider_values(self):
        action = ACTIONS['google_sheets_read_values']
        arguments = self.args['google_sheets_read_values']
        for values in ([['x']] * (SHEETS_MAX_ROWS + 1), [['x'] * (SHEETS_MAX_COLUMNS + 1)], [[{'private': 'PRIVATE'}]]):
            with self.subTest(values=values):
                self.assert_code('integration_response_invalid', lambda values=values: action.execute(
                    Proxy({'values': values}), ACCOUNT, USER, arguments))

    def test_google_sheets_truncates_multibyte_output_below_whatsapp_limit(self):
        action = ACTIONS['google_sheets_read_values']
        values = [['😀' * 200 for _ in range(SHEETS_MAX_COLUMNS)] for _ in range(SHEETS_MAX_ROWS)]
        result = action.execute(Proxy({'values': values}), ACCOUNT, USER, self.args['google_sheets_read_values'])
        self.assertTrue(result['truncated'])
        self.assertLessEqual(len(json.dumps(result, ensure_ascii=False, separators=(',', ':')).encode('utf-8')),
                             SHEETS_MAX_OUTPUT_BYTES)

    def test_authorization_and_malformed_provider_responses_fail_closed(self):
        action = ACTIONS['gmail_search_messages']
        for status, code in ((401, 'integration_authorization_required'),
                             (403, 'integration_authorization_required'),
                             (429, 'integration_response_invalid'), (500, 'integration_response_invalid')):
            self.assert_code(code, lambda status=status: action.execute(
                Proxy(status=status), ACCOUNT, USER, {'consulta': 'x'}))
        malformed = (None, {}, {'status': True, 'data': {}}, {'status': 200, 'data': []})
        for response in malformed:
            proxy = Proxy()
            proxy.responses = [response]
            self.assert_code('integration_response_invalid', lambda proxy=proxy: action.execute(
                proxy, ACCOUNT, USER, {'consulta': 'x'}))
        for data in ({'messages': [{}]},
                     {'messages': [{'id': 'x', 'threadId': 'y'}] * (GMAIL_RESULTS + 1)}):
            self.assert_code('integration_response_invalid', lambda data=data: action.execute(
                Proxy(data), ACCOUNT, USER, {'consulta': 'x'}))

    def test_slack_auth_errors_inside_http_200_are_not_exposed(self):
        action = ACTIONS['slack_search_messages']
        for error in ('invalid_auth', 'missing_scope', 'token_revoked'):
            self.assert_code('integration_authorization_required', lambda error=error: action.execute(
                Proxy({'ok': False, 'error': error, 'detail': 'PRIVATE'}), ACCOUNT, USER, {'consulta': 'x'}))


if __name__ == '__main__':
    unittest.main()
