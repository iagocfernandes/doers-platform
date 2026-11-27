"""Unit tests for bounded Notion Office writes; the proxy is fully simulated."""
import json
import unittest
from unittest.mock import patch

from backend import notion_office as notion
from backend.operations import BrokerError


DATABASE = '11111111-1111-4111-8111-111111111111'
SOURCE = '22222222-2222-4222-8222-222222222222'
PAGE = '33333333-3333-4333-8333-333333333333'


def schema(statuses=('Backlog', 'Doing', 'Done')):
    return {'object': 'data_source', 'id': SOURCE, 'title': [{'plain_text': 'Tasks'}],
        'parent': {'type': 'database_id', 'database_id': DATABASE}, 'in_trash': False,
        'properties': {
            'Name': {'id': 'title', 'name': 'Name', 'type': 'title', 'title': {}},
            'Status': {'id': 'stat', 'name': 'Status', 'type': 'status',
                'status': {'options': [{'id': str(index), 'name': value}
                                       for index, value in enumerate(statuses)]}},
        }}


def page(title='Draft proposal', status='Doing', page_id=PAGE):
    return {'object': 'page', 'id': page_id, 'in_trash': False,
        'parent': {'type': 'data_source_id', 'data_source_id': SOURCE, 'database_id': DATABASE},
        'properties': {
            'Name': {'id': 'title', 'type': 'title', 'title': [{'plain_text': title}]},
            'Status': {'id': 'stat', 'type': 'status', 'status': {'id': '1', 'name': status}},
        }}


class Proxy:
    def __init__(self, responses):
        self.responses, self.calls = list(responses), []

    def __call__(self, method, path, body):
        self.calls.append((method, path, body))
        response = self.responses.pop(0)
        return response if isinstance(response, dict) and 'status' in response else {'status': 200, 'data': response}


def create_args(**changes):
    return {'database_id': DATABASE, 'data_source_id': SOURCE, 'title_property': 'Name',
            'status_property': 'Status', 'title': 'Draft proposal', 'status': 'Doing'} | changes


def update_args(**changes):
    return {'database_id': DATABASE, 'data_source_id': SOURCE, 'page_id': PAGE,
            'title_property': 'Name', 'status_property': 'Status', 'status': 'Done'} | changes


class NotionOfficeTests(unittest.TestCase):
    def assert_code(self, code, callback):
        with self.assertRaises(BrokerError) as raised:
            callback()
        self.assertEqual(raised.exception.code, code)

    def test_contract_and_validation_are_strict_and_stable(self):
        compact = DATABASE.replace('-', '')
        self.assertEqual(notion.validate(notion.CREATE, create_args(
            database_id=compact, title=' Draft   proposal ')), create_args())
        self.assertFalse(notion.CREATE_PARAMETERS['additionalProperties'])
        self.assertFalse(notion.UPDATE_PARAMETERS['additionalProperties'])
        for name, values in ((notion.CREATE, create_args(extra=True)),
                             (notion.CREATE, create_args(data_source_id='../source')),
                             (notion.CREATE, create_args(title='bad\nname')),
                             (notion.UPDATE, update_args(page_id='not-a-uuid')),
                             (notion.UPDATE, update_args(title_property='Status')),
                             ('notion_unknown', create_args())):
            with self.subTest(name=name, values=values):
                self.assert_code('invalid_change', lambda name=name, values=values: notion.validate(name, values))

    def test_read_source_projects_only_bounded_schema(self):
        proxy = Proxy([schema()])
        self.assertEqual(notion.read_source(proxy, 'ca', 'user', {'data_source_id': SOURCE}), {
            'id': SOURCE, 'database_id': DATABASE, 'name': 'Tasks', 'title_properties': ['Name'],
            'status_properties': [{'name': 'Status', 'options': ['Backlog', 'Doing', 'Done']}],
        })
        request = proxy.calls[0][2]
        self.assertEqual((request['method'], request['endpoint']),
                         ('GET', 'https://api.notion.com/v1/data_sources/' + SOURCE))
        self.assertEqual(request['parameters'], [
            {'name': 'Notion-Version', 'value': '2025-09-03', 'type': 'header'}])

    def test_destination_checks_schema_option_and_previews_page(self):
        proxy = Proxy([schema(), page(status='Doing')])
        target = json.loads(notion.destination(proxy, 'ca', 'user', notion.UPDATE, update_args()))
        self.assertEqual(target, {'database_id': DATABASE, 'data_source_id': SOURCE,
            'data_source_title': 'Tasks', 'title_property': 'Name', 'status_property': 'Status',
            'status': 'Done', 'page_id': PAGE, 'page_title': 'Draft proposal', 'current_status': 'Doing'})
        preview = notion.confirmation_text(json.dumps(target), 'ca_12345678901234567890', notion.UPDATE, update_args())
        for expected in ('Alterar item no Notion', 'Tasks', PAGE, 'Editar status'):
            self.assertIn(expected, preview)

    def test_create_rechecks_schema_writes_fixed_body_and_reads_same_page(self):
        proxy = Proxy([schema(), {'status': 201, 'data': {'object': 'page', 'id': PAGE}}, page()])
        result = notion.execute(proxy, 'ca', 'user', notion.CREATE, create_args())
        self.assertEqual(result, {'id': PAGE, 'title': 'Draft proposal', 'status': 'Doing',
            'url': 'https://www.notion.so/' + PAGE.replace('-', ''),
            'database_id': DATABASE, 'data_source_id': SOURCE})
        self.assertEqual([call[2]['method'] for call in proxy.calls], ['GET', 'POST', 'GET'])
        self.assertEqual(proxy.calls[1][2]['body'], {
            'parent': {'type': 'data_source_id', 'data_source_id': SOURCE},
            'properties': {
                'Name': {'title': [{'type': 'text', 'text': {'content': 'Draft proposal'}}]},
                'Status': {'status': {'name': 'Doing'}},
            }})

    def test_update_checks_same_item_patches_only_status_and_reads_back(self):
        proxy = Proxy([schema(), page(status='Doing'), {'object': 'page', 'id': PAGE}, page(status='Done')])
        result = notion.execute(proxy, 'ca', 'user', notion.UPDATE, update_args())
        self.assertEqual((result['id'], result['title'], result['status']), (PAGE, 'Draft proposal', 'Done'))
        self.assertEqual([call[2]['method'] for call in proxy.calls], ['GET', 'GET', 'PATCH', 'GET'])
        self.assertEqual(proxy.calls[2][2]['body'], {'properties': {
            'Status': {'status': {'name': 'Done'}}}})
        self.assertEqual(proxy.calls[1][2]['endpoint'], proxy.calls[3][2]['endpoint'])

    def test_bad_destination_or_option_stops_before_write(self):
        wrong = schema()
        wrong['parent']['database_id'] = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
        for response in (wrong, schema(('Backlog', 'Done'))):
            with self.subTest(response=response):
                proxy = Proxy([response])
                self.assert_code('notion_destination_mismatch',
                    lambda proxy=proxy: notion.execute(proxy, 'ca', 'user', notion.CREATE, create_args()))
                self.assertEqual([call[2]['method'] for call in proxy.calls], ['GET'])

    def test_wrong_page_parent_stops_before_patch(self):
        wrong = page()
        wrong['parent']['data_source_id'] = 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa'
        proxy = Proxy([schema(), wrong])
        self.assert_code('notion_destination_mismatch',
                         lambda: notion.execute(proxy, 'ca', 'user', notion.UPDATE, update_args()))
        self.assertEqual([call[2]['method'] for call in proxy.calls], ['GET', 'GET'])

    def test_post_write_mismatch_or_lost_readback_is_uncertain(self):
        for final in (page(title='Different'), {'status': 503, 'data': {}}):
            with self.subTest(final=final):
                proxy = Proxy([schema(), {'status': 201, 'data': {'object': 'page', 'id': PAGE}}, final])
                self.assert_code('integration_execution_uncertain',
                    lambda proxy=proxy: notion.execute(proxy, 'ca', 'user', notion.CREATE, create_args()))
                self.assertEqual([call[2]['method'] for call in proxy.calls], ['GET', 'POST', 'GET'])

    def test_authorization_and_tampered_preview_are_rejected(self):
        proxy = Proxy([{'status': 403, 'data': {}}])
        self.assert_code('integration_authorization_required',
                         lambda: notion.execute(proxy, 'ca', 'user', notion.CREATE, create_args()))
        target = {'database_id': DATABASE, 'data_source_id': 'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa',
            'data_source_title': 'Tasks', 'title_property': 'Name', 'status_property': 'Status',
            'status': 'Done', 'page_id': PAGE, 'page_title': 'Draft proposal', 'current_status': 'Doing'}
        self.assert_code('invalid_change', lambda: notion.confirmation_text(
            json.dumps(target), 'ca', notion.UPDATE, update_args()))

    def test_broker_text_limits_fail_closed(self):
        oversized = update_args(title_property='T' * 200, status_property='S' * 200, status='X' * 100)
        target = {'database_id': DATABASE, 'data_source_id': SOURCE, 'data_source_title': 'D' * 240,
            'title_property': oversized['title_property'], 'status_property': oversized['status_property'],
            'status': oversized['status'], 'page_id': PAGE, 'page_title': 'P' * 2000,
            'current_status': 'C' * 100}
        self.assert_code('invalid_change', lambda: notion.confirmation_text(
            json.dumps(target), 'ca', notion.UPDATE, oversized))
        with patch('backend.notion_office.json.dumps', return_value='x' * 1501):
            self.assert_code('integration_response_invalid', lambda: notion.destination(
                Proxy([schema()]), 'ca', 'user', notion.CREATE, create_args()))


if __name__ == '__main__':
    unittest.main()
