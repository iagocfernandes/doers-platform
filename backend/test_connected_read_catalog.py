"""Focused fixtures for the fixed Composio read catalog; never use the network."""
import json
import unittest

from backend.connected_read_catalog import ACTIONS, GMAIL_RESULTS, MAX_RESULTS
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
        'notion_read_source': ({'object': 'data_source', 'id': '11111111-1111-4111-8111-111111111111',
             'parent': {'type': 'database_id', 'database_id': '22222222-2222-4222-8222-222222222222'},
             'title': [{'plain_text': 'Equipe'}], 'private': 'PRIVATE',
             'properties': {'Nome': {'name': 'Nome', 'type': 'title', 'title': {}},
                            'Status': {'name': 'Status', 'type': 'status', 'status': {'options': [{'name': 'Aberto'}]}}}},
             {'id': '11111111-1111-4111-8111-111111111111', 'database_id': '22222222-2222-4222-8222-222222222222',
              'name': 'Equipe', 'title_properties': ['Nome'], 'status_properties': [{'name': 'Status', 'options': ['Aberto']}]}),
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
        'notion_read_source': {'data_source_id': '11111111-1111-4111-8111-111111111111'},
        'clickup_list_workspaces': {},
        'clickup_list_tasks': {'workspace_id': '123', 'data_inicial': '2026-11-01',
                               'data_final': '2026-11-22', 'incluir_concluidas': False},
    }

    def assert_code(self, code, function):
        with self.assertRaises(BrokerError) as raised:
            function()
        self.assertEqual(raised.exception.code, code)

    def test_catalog_metadata_is_immutable(self):
        self.assertEqual(set(ACTIONS), set(self.provider_results))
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
        self.assertEqual(len(endpoints), len(ACTIONS))

    def test_gmail_empty_and_metadata_header_filters(self):
        from urllib.parse import parse_qs, urlsplit
        action = ACTIONS['gmail_search_messages']
        result = action.execute(Proxy({'resultSizeEstimate': 0}), ACCOUNT, USER, {'consulta': 'vazio'})
        self.assertEqual(result['messages'], [])
        self.assert_code('integration_response_invalid', lambda: action.execute(
            Proxy({'resultSizeEstimate': 1}), ACCOUNT, USER, {'consulta': 'vazio'}))
        proxy = Proxy(self.provider_results['gmail_search_messages'][0])
        action.execute(proxy, ACCOUNT, USER, {'consulta': 'teste'})
        self.assertEqual(parse_qs(urlsplit(proxy.calls[1][2]['endpoint']).query)['metadataHeaders'],
                         ['Subject', 'From', 'Date'])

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
