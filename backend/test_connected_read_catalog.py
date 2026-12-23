"""Focused fixtures for the fixed Composio read catalog; never use the network."""
from base64 import urlsafe_b64encode
from datetime import datetime, timezone
import json
import unittest
from threading import Barrier
from time import monotonic, sleep
from unittest.mock import patch

from backend.connected_read_catalog import (ACTIONS, CLICKUP_RECENT_TASKS, CLICKUP_TASK_DESCRIPTION_BYTES,
                                            CLICKUP_TASK_DETAIL_TOOL, GMAIL_BODY_BYTES, GMAIL_RESULTS,
                                            MAX_RESULTS, PARALLEL_READS, SHEETS_MAX_COLUMNS,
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
        CLICKUP_TASK_DETAIL_TOOL: ({'id': 'task_1', 'name': 'Revisar proposta',
                                    'status': {'status': 'aberta', 'private': 'PRIVATE'},
                                    'description': 'Entrega\n\n  1. Revisão',
                                    'markdown_description': '## Entrega\n\n  1. **Revisão**',
                                    'attachments': ['PRIVATE'], 'custom_fields': ['PRIVATE'],
                                    'assignees': ['PRIVATE'], 'url': 'https://evil.invalid/PRIVATE'},
                                   {'task': {'id': 'task_1', 'name': 'Revisar proposta', 'status': 'aberta',
                                             'url': 'https://app.clickup.com/t/task_1',
                                             'description': 'Entrega\n\n  1. Revisão',
                                             'markdown_description': '## Entrega\n\n  1. **Revisão**'},
                                    'truncated': False}),
        'clickup_list_tasks': ({'tasks': [{'id': 'task_1', 'name': 'Revisar proposta',
                                           'status': {'status': 'aberta', 'private': 'PRIVATE'},
                                           'due_date': '1795489200000', 'description': 'PRIVATE'}]},
                               {'workspace_id': '123', 'tasks': [{'id': 'task_1', 'name': 'Revisar proposta',
                                                                  'status': 'aberta',
                                                                  'due_at': '2026-11-24T00:00:00-03:00'}],
                                'truncated': False}),
        'clickup_list_due_list_tasks': ({'tasks': [
            {'id': 'overdue_1', 'name': 'Cobrar retorno',
             'status': {'status': 'aberta', 'type': 'Open', 'private': 'PRIVATE'},
             'start_date': None, 'start_date_time': False, 'due_date': '1795723200000',
             'due_date_time': False, 'description': 'PRIVATE'},
            {'id': 'today_1', 'name': 'Enviar resumo', 'status': {'status': 'em andamento', 'type': 'custom'},
             'start_date': '1795802400000', 'start_date_time': True, 'due_date': '1795813200000',
             'due_date_time': True},
        ], 'last_page': True},
            {'list_id': '1800730000001114', 'overdue': [{
                'id': 'overdue_1', 'name': 'Cobrar retorno', 'url': 'https://app.clickup.com/t/overdue_1',
                'status': 'aberta', 'due_at': '2026-11-26T17:00:00-03:00', 'due_date_time': False}],
             'due_today': [{
                'id': 'today_1', 'name': 'Enviar resumo', 'url': 'https://app.clickup.com/t/today_1',
                'status': 'em andamento', 'due_at': '2026-11-27T18:00:00-03:00',
                'due_date_time': True}], 'truncated': False}),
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
        CLICKUP_TASK_DETAIL_TOOL: {'task_id': 'task_1'},
        'clickup_list_tasks': {'workspace_id': '123', 'data_inicial': '2026-11-01',
                               'data_final': '2026-11-22', 'incluir_concluidas': False},
        'clickup_list_due_list_tasks': {},
    }

    def assert_code(self, code, function):
        with self.assertRaises(BrokerError) as raised:
            function()
        self.assertEqual(raised.exception.code, code)

    def test_catalog_metadata_is_immutable(self):
        self.assertEqual(set(ACTIONS), set(self.provider_results) |
                         {'google_drive_analyze_xlsx', 'google_sheets_analyze_workbook',
                          'clickup_list_spaces', 'clickup_find_lists', 'clickup_list_shared_lists',
                          'clickup_list_recent_tasks', 'clickup_list_due_list_tasks', 'clickup_list_today_appointments',
                          'gmail_list_recent_messages', 'gmail_read_message'})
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
                if name == 'clickup_list_due_list_tasks':
                    with patch('backend.connected_read_catalog.datetime', wraps=datetime) as clock:
                        clock.now.side_effect = lambda zone: datetime(2026, 11, 27, 8, tzinfo=timezone.utc).astimezone(zone)
                        result = ACTIONS[name].execute(proxy, ACCOUNT, USER, arguments)
                else:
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

    def test_gmail_empty_list_accepts_an_omitted_messages_field_only_with_zero_estimate(self):
        action = ACTIONS['gmail_search_messages']
        proxy = Proxy({'resultSizeEstimate': 0})
        self.assertEqual(action.execute(proxy, ACCOUNT, USER, {'consulta': 'cliente'}),
                         {'messages': [], 'result_count_estimate': 0, 'truncated': False})
        self.assertEqual(len(proxy.calls), 1)
        for data in ({}, {'resultSizeEstimate': '0'}, {'resultSizeEstimate': False},
                     {'resultSizeEstimate': 1}, {'resultSizeEstimate': 0, 'nextPageToken': 'cursor'},
                     {'resultSizeEstimate': 0, 'messages': None}):
            with self.subTest(data=data):
                self.assert_code('integration_response_invalid', lambda: action.execute(
                    Proxy(data), ACCOUNT, USER, {'consulta': 'cliente'}))

    def test_gmail_recent_lists_todays_inbox_and_accepts_an_inclusive_local_date_range(self):
        action = ACTIONS['gmail_list_recent_messages']
        proxy = Proxy({'resultSizeEstimate': 0})
        with patch('backend.connected_read_catalog.datetime', wraps=datetime) as clock:
            clock.now.side_effect = lambda zone: datetime(2026, 11, 25, 1, tzinfo=timezone.utc).astimezone(zone)
            result = action.execute(proxy, ACCOUNT, USER, {})
        self.assertEqual(result['messages'], [])
        params = {item['name']: item['value'] for item in proxy.calls[0][2]['parameters']}
        self.assertEqual((params['q'], params['labelIds'], params['includeSpamTrash'], params['maxResults']),
                         ('after:1795489200 before:1795575600', 'INBOX', 'false', str(GMAIL_RESULTS)))

        proxy = Proxy(self.provider_results['gmail_search_messages'][0])
        result = action.execute(proxy, ACCOUNT, USER, {
            'data_inicial': '2026-11-22', 'data_final': '2026-11-24', 'somente_caixa_entrada': False})
        self.assertEqual(result, self.provider_results['gmail_search_messages'][1])
        params = {item['name']: item['value'] for item in proxy.calls[0][2]['parameters']}
        self.assertEqual(params['q'], 'after:1795316400 before:1795575600')
        self.assertNotIn('labelIds', params)
        for args in (
            {'data_final': '2026-11-24'}, {'data_inicial': '2026-02-30'},
            {'data_inicial': '2026-11-24', 'data_final': '2026-11-22'},
            {'data_inicial': '2026-11-01', 'data_final': '2026-12-02'},
            {'somente_caixa_entrada': 1}, {'consulta': 'in:sent'},
        ):
            with self.subTest(args=args):
                invalid = Proxy()
                self.assert_code('invalid_change', lambda: action.execute(invalid, ACCOUNT, USER, args))
                self.assertFalse(invalid.calls)

    def test_gmail_list_reads_messages_side_by_side_and_keeps_their_order(self):
        self.assertGreater(PARALLEL_READS, 1)
        together = Barrier(PARALLEL_READS, timeout=2)  # breaks unless the reads overlap
        ids = [f'm_{index}' for index in range(GMAIL_RESULTS)]

        def proxy(method, path, body):
            message_id = body['endpoint'].split('?')[0].rsplit('/', 1)[1]
            if message_id == 'messages':
                data = {'messages': [{'id': value, 'threadId': 't_1'} for value in ids], 'resultSizeEstimate': 10}
            else:
                together.wait()
                data = {'id': message_id, 'threadId': 't_1', 'internalDate': '1795489200000'}
            return {'status': 200, 'data': data}

        result = ACTIONS['gmail_list_recent_messages'].execute(proxy, ACCOUNT, USER, {})
        self.assertEqual([message['id'] for message in result['messages']], ids)

    def test_gmail_list_stops_reading_after_an_error(self):
        details = []

        def proxy(method, path, body):
            if body['endpoint'].endswith('/messages'):
                return {'status': 200, 'data': {'messages': [
                    {'id': f'm_{index}', 'threadId': 't_1'} for index in range(GMAIL_RESULTS)], 'resultSizeEstimate': 10}}
            details.append(body['endpoint'])
            if '/m_0?' in body['endpoint']:
                return {'status': 401, 'data': {}}
            sleep(0.05)
            return {'status': 200, 'data': {}}

        with self.assertRaises(BrokerError) as raised:
            ACTIONS['gmail_list_recent_messages'].execute(proxy, ACCOUNT, USER, {})
        self.assertEqual(raised.exception.code, 'integration_authorization_required')
        self.assertLess(len(details), GMAIL_RESULTS)

    def test_gmail_reads_only_the_selected_messages_plain_text_and_metadata(self):
        action = ACTIONS['gmail_read_message']
        plain_body = urlsafe_b64encode('Olá\r\nProposta aprovada'.encode('latin-1')).decode().rstrip('=')
        detail = {**self.provider_results['gmail_search_messages'][0][1], 'raw': 'PRIVATE_RAW'}
        detail['payload'] = {
            **detail['payload'],
            'mimeType': 'multipart/mixed',
            'parts': [
                {'mimeType': 'multipart/alternative', 'parts': [
                    {'mimeType': 'text/html', 'body': {'data': 'PRIVATE_HTML'}},
                    {'mimeType': 'text/plain', 'headers': [
                        {'name': 'Content-Type', 'value': 'text/plain; charset=iso-8859-1'}],
                     'body': {'data': plain_body}},
                ]},
                {'mimeType': 'text/plain', 'filename': 'PRIVATE_FILENAME',
                 'body': {'attachmentId': 'PRIVATE_ATTACHMENT'}},
                {'mimeType': 'text/plain', 'headers': [
                    {'name': 'Content-Disposition', 'value': 'attachment'}], 'body': {'data': 'PRIVATE_INLINE'}},
                {'mimeType': 'message/rfc822', 'parts': [
                    {'mimeType': 'text/plain', 'body': {'data': 'PRIVATE_FORWARDED'}},
                ]},
            ],
        }
        proxy = Proxy(detail)
        result = action.execute(proxy, ACCOUNT, USER, {'message_id': 'm_1'})
        metadata = self.provider_results['gmail_search_messages'][1]['messages'][0]
        self.assertEqual(result, {'message': {**metadata, 'text': 'Olá\nProposta aprovada'}, 'truncated': False})
        self.assertEqual(len(proxy.calls), 1)
        request = proxy.calls[0][2]
        self.assertEqual(request['endpoint'], 'https://gmail.googleapis.com/gmail/v1/users/me/messages/m_1')
        self.assertEqual(request['method'], 'GET')
        self.assertIn({'name': 'format', 'value': 'full', 'type': 'query'}, request['parameters'])
        self.assertNotIn('PRIVATE', json.dumps(result))
        for args in ({}, {'message_id': '../m_1'}, {'message_id': '..'},
                     {'message_id': 'm_1?sensitive=1'}, {'message_id': 'm_1', 'account_id': 'other'}):
            with self.subTest(args=args):
                invalid = Proxy()
                self.assert_code('invalid_change', lambda: action.execute(invalid, ACCOUNT, USER, args))
                self.assertFalse(invalid.calls)
        self.assert_code('integration_response_invalid', lambda: action.execute(
            Proxy({**detail, 'id': 'm_2'}), ACCOUNT, USER, {'message_id': 'm_1'}))

    def test_gmail_bounds_the_body_and_reports_unavailable_plain_text(self):
        action = ACTIONS['gmail_read_message']
        detail = self.provider_results['gmail_search_messages'][0][1]
        long_text = urlsafe_b64encode(('😊' * GMAIL_BODY_BYTES).encode()).decode()
        for mime_type, body, expected in (
            ('text/plain', {'data': long_text}, ('😊' * (GMAIL_BODY_BYTES // 4), True)),
            ('text/plain', {'attachmentId': 'PRIVATE_ATTACHMENT'}, ('', True)),
            ('text/html', {'data': 'PRIVATE_HTML'}, ('', False)),
        ):
            with self.subTest(mime_type=mime_type, expected_truncated=expected[1]):
                proxy = Proxy({**detail, 'payload': {**detail['payload'], 'mimeType': mime_type, 'body': body}})
                result = action.execute(proxy, ACCOUNT, USER, {'message_id': 'm_1'})
                self.assertEqual((result['message']['text'], result['truncated']), expected)
                self.assertEqual(len(proxy.calls), 1)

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

    def test_clickup_task_detail_checks_link_workspace_and_custom_id(self):
        action = ACTIONS[CLICKUP_TASK_DETAIL_TOOL]
        detail, expected = self.provider_results[CLICKUP_TASK_DETAIL_TOOL]
        detail = {**detail, 'team_id': '123', 'custom_id': 'CRM-9'}
        for arguments, reference, extra_parameters in (
            ({'task_id': 'task_1'}, 'task_1', {}),
            ({'task_url': 'https://app.clickup.com/t/task_1?comment=123#thread'}, 'task_1', {}),
            ({'task_url': 'https://app.clickup.com/t/123/task_1'}, 'task_1', {}),
            ({'task_url': 'https://app.clickup.com/123/v/t/task_1'}, 'task_1', {}),
            ({'task_url': 'https://app.clickup.com/t/123/CRM-9'}, 'CRM-9',
             {'custom_task_ids': 'true', 'team_id': '123'}),
            ({'task_id': 'CRM-9', 'workspace_id': '123'}, 'CRM-9',
             {'custom_task_ids': 'true', 'team_id': '123'}),
        ):
            with self.subTest(arguments=arguments):
                proxy = Proxy(detail)
                self.assertEqual(action.execute(proxy, ACCOUNT, USER, arguments), expected)
                self.assertEqual(len(proxy.calls), 1)
                body = proxy.calls[0][2]
                self.assertEqual(body['endpoint'], f'https://api.clickup.com/api/v2/task/{reference}')
                self.assertEqual(body['method'], 'GET')
                self.assertEqual({entry['name']: entry['value'] for entry in body['parameters']},
                                 {'include_markdown_description': 'true', **extra_parameters})
                self.assertTrue(all(entry['type'] == 'query' for entry in body['parameters']))

        for changes in ({'team_id': '555'}, {'custom_id': 'CRM-10'}, {'id': '../task'}):
            with self.subTest(changes=changes):
                proxy = Proxy({**detail, **changes})
                args = {'task_url': 'https://app.clickup.com/t/123/CRM-9'}
                self.assert_code('integration_response_invalid', lambda: action.execute(proxy, ACCOUNT, USER, args))
        self.assert_code('integration_response_invalid', lambda: action.execute(
            Proxy({**detail, 'id': 'other_task'}), ACCOUNT, USER, {'task_id': 'task_1'}))
        self.assert_code('integration_authorization_required', lambda: action.execute(
            Proxy(status=403), ACCOUNT, USER, {'task_id': 'task_1'}))

    def test_clickup_task_detail_rejects_unsafe_targets_before_calling_the_proxy(self):
        action = ACTIONS[CLICKUP_TASK_DETAIL_TOOL]
        for arguments in (
            {}, {'task_id': '../task'}, {'task_id': 'task%2Fother'}, {'task_id': 'task_1\n'},
            {'task_id': 'task_1', 'account_id': 'other'}, {'task_id': 'CRM-9'},
            {'task_id': 'task_1', 'task_url': 'https://app.clickup.com/t/task_1'},
            {'task_url': 'https://app.clickup.com/t/CRM-9', 'workspace_id': '123'},
            {'task_url': 'https://app.clickup.com/t/CRM-9'},
            {'task_url': 'http://app.clickup.com/t/task_1'},
            {'task_url': 'https://app.clickup.com.evil.invalid/t/task_1'},
            {'task_url': 'https://app.clickup.com@evil.invalid/t/task_1'},
            {'task_url': 'https://other@app.clickup.com/t/task_1'},
            {'task_url': 'https://app.clickup.com:443/t/task_1'},
            {'task_url': 'https://app.clickup.com/t/task_1/extra'},
            {'task_url': 'https://app.clickup.com/t/task_1%2fextra'},
        ):
            with self.subTest(arguments=arguments):
                proxy = Proxy()
                self.assert_code('invalid_change', lambda: action.execute(proxy, ACCOUNT, USER, arguments))
                self.assertEqual(proxy.calls, [])

    def test_clickup_task_detail_preserves_text_within_its_utf8_limit(self):
        action = ACTIONS[CLICKUP_TASK_DETAIL_TOOL]
        detail, _ = self.provider_results[CLICKUP_TASK_DETAIL_TOOL]
        args = {'task_id': 'task_1'}
        start = ' ' + 'á' * (CLICKUP_TASK_DESCRIPTION_BYTES // 2)
        proxy = Proxy({**detail, 'description': None, 'text_content': 'Texto simples\n  Com recuo',
                       'markdown_description': start + ' excedente'})
        result = action.execute(proxy, ACCOUNT, USER, args)
        self.assertEqual(result['task']['description'], 'Texto simples\n  Com recuo')
        self.assertEqual(result['task']['markdown_description'], start[:-2])
        self.assertTrue(result['truncated'])
        escaped = '\\"\n\t' * CLICKUP_TASK_DESCRIPTION_BYTES
        result = action.execute(Proxy({**detail, 'description': escaped, 'markdown_description': escaped}),
                                ACCOUNT, USER, args)
        for field in ('description', 'markdown_description'):
            self.assertLessEqual(len(json.dumps(result['task'][field]).encode()), CLICKUP_TASK_DESCRIPTION_BYTES)
            self.assertTrue(escaped.startswith(result['task'][field]))
        self.assertTrue(result['truncated'])
        proxy = Proxy({**detail, 'description': '', 'markdown_description': None})
        result = action.execute(proxy, ACCOUNT, USER, args)
        self.assertEqual((result['task']['description'], result['task']['markdown_description']), ('', None))
        self.assertFalse(result['truncated'])

    def test_clickup_agenda_paginates_and_distinguishes_appointments_from_deadlines(self):
        def when(hour):
            return str(int(datetime(2026, 12, 3, hour, tzinfo=timezone.utc).timestamp() * 1000))

        meeting = {'id': 'meeting', 'name': 'Reunião', 'status': {'status': 'reunião'}, 'due_date': when(14)}
        another = {'id': 'another', 'name': 'Pessoal', 'status': {'status': 'pessoal'},
                   'start_date': when(11), 'due_date': when(12)}
        deadline = {**meeting, 'id': 'deadline', 'status': {'status': 'a fazer'}}
        proxy = Proxy(({'tasks': [meeting, deadline], 'last_page': False},
                       {'tasks': [another, meeting], 'last_page': True}))
        action = ACTIONS['clickup_list_today_appointments']
        with patch('backend.connected_read_catalog.datetime', wraps=datetime) as clock:
            clock.now.return_value = datetime(2026, 12, 3, 10, tzinfo=timezone.utc)
            result = action.execute(proxy, ACCOUNT, USER, {})

        self.assertFalse(result['truncated'])
        self.assertEqual([item['name'] for item in result['appointments']], ['Pessoal', 'Reunião'])
        self.assertTrue(result['appointments'][0]['end_at'].endswith('09:00:00-03:00'))
        self.assertTrue(result['appointments'][1]['start_at'].endswith('11:00:00-03:00'))
        self.assertIsNone(result['appointments'][1]['end_at'])
        for page, (_, _, request) in enumerate(proxy.calls):
            self.assertEqual(request['endpoint'], 'https://api.clickup.com/api/v2/list/901406648836/task')
            self.assertIn({'name': 'page', 'type': 'query', 'value': str(page)}, request['parameters'])

    def test_clickup_agenda_keeps_confirmed_appointments_after_a_page_failure(self):
        action = ACTIONS['clickup_list_today_appointments']
        meeting = {'id': 'meeting', 'name': 'Reunião confirmada', 'status': {'status': 'reunião'},
                   'due_date': '1796317200000'}
        first_page = {'tasks': [meeting], 'last_page': False}
        with patch('backend.connected_read_catalog.datetime', wraps=datetime) as clock:
            clock.now.return_value = datetime(2026, 12, 3, 10, tzinfo=timezone.utc)
            for status, data in ((503, {}), (200, {'tasks': [], 'last_page': 'true'})):
                with self.subTest(status=status):
                    proxy = Proxy((first_page, data))
                    proxy.responses[1]['status'] = status
                    result = action.execute(proxy, ACCOUNT, USER, {})
                    self.assertEqual([item['name'] for item in result['appointments']], ['Reunião confirmada'])
                    self.assertTrue(result['truncated'])
                    self.assertEqual(len(proxy.calls), 2)

            self.assert_code('integration_authorization_required', lambda: action.execute(
                Proxy(status=403), ACCOUNT, USER, {}))

    def test_clickup_agenda_uses_sao_paulo_day_and_only_confirmed_times(self):
        def task(name, due, start=None, **flags):
            def millis(stamp):
                return str(int(datetime.fromisoformat(stamp).timestamp() * 1000)) if stamp else None

            return {'id': name, 'name': name, 'status': {'status': 'Pessoal'},
                    'due_date': millis(due), 'start_date': millis(start), **flags}

        tasks = [
            task('midnight', '2026-12-03T00:00:00-03:00'),
            task('no-time', '2026-12-03T04:00:00-03:00'),
            task('explicit-four', '2026-12-03T04:00:00-03:00', due_date_time=True),
            task('previous-start', '2026-12-03T10:00:00-03:00', '2026-12-02T18:00:00-03:00'),
            task('explicit-date-only', '2026-12-03T11:00:00-03:00', '2026-12-03T09:00:00-03:00',
                 start_date_time=False),
            task('no-valid-end', '2026-12-03T14:00:00-03:00', '2026-12-03T15:00:00-03:00'),
            task('same-local-day', '2026-12-04T01:30:00+00:00'),
            task('next-midnight', '2026-12-04T00:00:00-03:00'),
            task('previous-day', '2026-12-02T23:59:59-03:00'),
            task('no-date', None),
        ]
        proxy = Proxy({'tasks': tasks, 'last_page': True})
        with patch('backend.connected_read_catalog.datetime', wraps=datetime) as clock:
            clock.now.side_effect = lambda zone: datetime(2026, 12, 4, 1, tzinfo=timezone.utc).astimezone(zone)
            result = ACTIONS['clickup_list_today_appointments'].execute(proxy, ACCOUNT, USER, {})

        self.assertEqual(result['date'], '2026-12-03')
        self.assertFalse(result['truncated'])
        self.assertEqual({item['name']: (item['start_at'], item['end_at']) for item in result['appointments']}, {
            'midnight': ('2026-12-03T00:00:00-03:00', None),
            'explicit-four': ('2026-12-03T04:00:00-03:00', None),
            'no-valid-end': ('2026-12-03T15:00:00-03:00', None),
            'same-local-day': ('2026-12-03T22:30:00-03:00', None),
            'explicit-date-only': (None, None), 'no-time': (None, None), 'previous-start': (None, None),
        })
        parameters = {item['name']: item['value'] for item in proxy.calls[0][2]['parameters']}
        self.assertEqual((parameters['due_date_gt'], parameters['due_date_lt']), ('1796266799999', '1796353200000'))

    def test_clickup_agenda_keeps_valid_rows_when_an_appointment_is_malformed(self):
        meeting = {'id': 'meeting', 'name': 'Reunião confirmada', 'status': {'status': 'reunião'},
                   'due_date': '1796317200000'}
        invalid = {**meeting, 'id': 'invalid', 'due_date': 'invalid'}
        proxy = Proxy({'tasks': [invalid, meeting], 'last_page': True})
        with patch('backend.connected_read_catalog.datetime', wraps=datetime) as clock:
            clock.now.return_value = datetime(2026, 12, 3, 10, tzinfo=timezone.utc)
            result = ACTIONS['clickup_list_today_appointments'].execute(proxy, ACCOUNT, USER, {})
        self.assertEqual([item['name'] for item in result['appointments']], ['Reunião confirmada'])
        self.assertTrue(result['truncated'])

    def test_clickup_due_digest_is_fixed_to_gustavos_list_and_separates_today_from_overdue(self):
        action = ACTIONS['clickup_list_due_list_tasks']
        with patch('backend.connected_read_catalog.datetime', wraps=datetime) as clock:
            clock.now.side_effect = lambda zone: datetime(2026, 11, 27, 8, tzinfo=timezone.utc).astimezone(zone)
            result = action.execute(Proxy(self.provider_results['clickup_list_due_list_tasks'][0]), ACCOUNT, USER, {})
        self.assertEqual(result, self.provider_results['clickup_list_due_list_tasks'][1])
        proxy = Proxy({'tasks': [], 'last_page': True})
        with patch('backend.connected_read_catalog.datetime', wraps=datetime) as clock:
            clock.now.side_effect = lambda zone: datetime(2026, 11, 27, 8, tzinfo=timezone.utc).astimezone(zone)
            action.execute(proxy, ACCOUNT, USER, {})
        request = proxy.calls[0][2]
        self.assertEqual(request['endpoint'], 'https://api.clickup.com/api/v2/list/1800730000001114/task')
        self.assertEqual({item['name']: item['value'] for item in request['parameters']}, {
            'page': '0', 'order_by': 'due_date', 'reverse': 'true', 'subtasks': 'false',
            'include_closed': 'false', 'include_timl': 'true', 'due_date_lt': '1795834800000'})
        self.assertNotIn('due_date_gt', {item['name'] for item in request['parameters']})
        for args in ({'list_id': 'other'}, {'data': '2026-11-27'}, {'incluir_concluidas': False}):
            with self.subTest(args=args):
                denied = Proxy()
                self.assert_code('invalid_change', lambda args=args: action.execute(denied, ACCOUNT, USER, args))
                self.assertEqual(denied.calls, [])

    def test_clickup_due_digest_honestly_reports_unread_or_capped_tasks(self):
        action = ACTIONS['clickup_list_due_list_tasks']
        task = {'id': 'task', 'name': 'Pendente', 'status': {'status': 'aberta', 'type': 'open'},
                'start_date': None, 'start_date_time': False, 'due_date': '1795813200000', 'due_date_time': False}
        with patch('backend.connected_read_catalog.datetime', wraps=datetime) as clock:
            clock.now.side_effect = lambda zone: datetime(2026, 11, 27, 8, tzinfo=timezone.utc).astimezone(zone)
            capped = action.execute(Proxy({'tasks': [task] * 21, 'last_page': True}), ACCOUNT, USER, {})
            unread = action.execute(Proxy({'tasks': [], 'last_page': False}), ACCOUNT, USER, {})
        self.assertEqual((len(capped['overdue']), len(capped['due_today']), capped['truncated']), (0, 20, True))
        self.assertTrue(unread['truncated'])

    def test_clickup_due_digest_accepts_unset_flags_and_skips_undated_or_finished_tasks(self):
        action = ACTIONS['clickup_list_due_list_tasks']
        task = {'id': 'scheduled', 'name': 'Pendente', 'status': {'status': 'aberta', 'type': 'open'},
                'due_date': 1795813200000}
        tasks = [task, {**task, 'id': 'undated', 'due_date': None},
                 {**task, 'id': 'completed', 'date_done': '1795813200000'}]
        with patch('backend.connected_read_catalog.datetime', wraps=datetime) as clock:
            clock.now.side_effect = lambda zone: datetime(2026, 11, 27, 8, tzinfo=timezone.utc).astimezone(zone)
            result = action.execute(Proxy({'tasks': tasks, 'last_page': True}), ACCOUNT, USER, {})
        self.assertEqual([item['id'] for item in result['due_today']], ['scheduled'])
        self.assertTrue(result['due_today'][0]['due_date_time'])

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
        self.assertIn({'name': 'order_by', 'value': 'created', 'type': 'query'}, proxy.calls[0][2]['parameters'])

    def test_clickup_lists_the_exact_status_in_descending_update_order(self):
        action = ACTIONS['clickup_list_recent_tasks']
        records = [
            {'id': 't1', 'name': 'Primeira criada', 'status': {'status': 'proposta'}, 'date_updated': '1795474800000'},
            {'id': 't2', 'name': 'Outro status', 'status': {'status': 'Proposta enviada'}, 'date_updated': '1795574800000'},
            {'id': 't3', 'name': 'Última atualizada', 'description': 'PRIVATE_CONTENT',
             'status': {'status': 'Proposta'}, 'date_updated': '1795489200000'},
        ]
        proxy = Proxy({'tasks': records, 'last_page': True})
        result = action.execute(proxy, ACCOUNT, USER, {'list_id': '789', 'status': 'Proposta', 'ordenar_por': 'updated'})
        request = proxy.calls[0][2]
        self.assertEqual((request['endpoint'], request['method']), ('https://api.clickup.com/api/v2/list/789/task', 'GET'))
        self.assertEqual({item['name']: item['value'] for item in request['parameters']}, {
            'page': '0', 'order_by': 'updated', 'reverse': 'true', 'include_closed': 'true',
            'include_timl': 'true', 'statuses[]': 'Proposta'})
        self.assertEqual([item['id'] for item in result['tasks']], ['t3', 't1'])
        self.assertEqual(result['tasks'][0]['updated_at'], '2026-11-24T00:00:00-03:00')
        self.assertEqual(result['tasks'][0]['url'], 'https://app.clickup.com/t/t3')
        self.assertNotIn('PRIVATE', json.dumps(result))
        self.assertFalse(result['truncated'])

    def test_clickup_counts_matching_results_and_marks_an_unread_page(self):
        action = ACTIONS['clickup_list_recent_tasks']
        args = {'list_id': '789', 'status': 'Proposta', 'ordenar_por': 'updated'}
        proposal = {'id': 't1', 'name': 'Proposta', 'status': {'status': 'Proposta'}}
        other = {**proposal, 'status': {'status': 'Proposta enviada'}}
        for records, last_page, expected_count, truncated in (
            ([proposal] + [other] * 80, True, 1, False),
            ([proposal] * 20, True, CLICKUP_RECENT_TASKS, True),
            ([other], False, 0, True),
            ([other] * 100, None, 0, True),
        ):
            with self.subTest(expected_count=expected_count, last_page=last_page):
                fixture = {'tasks': records}
                if last_page is not None:
                    fixture['last_page'] = last_page
                result = action.execute(Proxy(fixture), ACCOUNT, USER, args)
                self.assertEqual((len(result['tasks']), result['truncated']), (expected_count, truncated))
        for args in ({'list_id': '789', 'ordenar_por': 'desc'}, {'list_id': '789', 'status': '  '},
                     {'list_id': '789', 'status': 'x\n'}, {'list_id': '789', 'page': 1}):
            with self.subTest(args=args):
                proxy = Proxy()
                self.assert_code('invalid_change', lambda: action.execute(proxy, ACCOUNT, USER, args))
                self.assertFalse(proxy.calls)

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
