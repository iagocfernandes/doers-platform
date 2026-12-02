"""Focused tests for the isolated fixed ClickUp task writer."""
from datetime import datetime
import unittest
from unittest.mock import Mock

from backend.clickup_write import (CREATE_TASK_PARAMETERS, create_task, get_list, get_task_target, update_task,
                                  validate_create_task, validate_update_task)
from backend.operations import BrokerError


class Proxy:
    def __init__(self, data=None, status=201):
        self.data, self.status, self.calls = data or {'id': 'task_42', 'name': 'Tarefa criada'}, status, []

    def __call__(self, method, path, body):
        self.calls.append((method, path, body))
        return {'status': self.status, 'data': self.data, 'headers': {'authorization': 'PRIVATE'}}


class ClickUpWriteTests(unittest.TestCase):
    def assert_code(self, code, callback):
        with self.assertRaises(BrokerError) as raised:
            callback()
        self.assertEqual(raised.exception.code, code)

    def test_create_task_uses_one_fixed_post_and_projects_only_safe_fields(self):
        proxy = Proxy({'id': 'task_42', 'name': 'Tarefa criada', 'url': 'https://evil.invalid', 'creator': 'PRIVATE'})
        result = create_task(proxy, 'ca_1', 'user_1', {'list_id': '123', 'name': '  Preparar   reunião  '})
        self.assertEqual(result, {'id': 'task_42', 'name': 'Tarefa criada', 'url': 'https://app.clickup.com/t/task_42'})
        self.assertEqual(proxy.calls[0][2], {'connected_account_id': 'ca_1', 'user_id': 'user_1',
            'endpoint': 'https://api.clickup.com/api/v2/list/123/task', 'method': 'POST',
            'body': {'name': 'Preparar reunião'}})

    def test_create_sends_due_date_and_priority_in_the_same_post(self):
        due = '2026-11-28'
        millis = int(datetime.fromisoformat('2026-11-28T04:00:00-03:00').timestamp() * 1000)
        proxy = Mock(side_effect=[
            {'status': 201, 'data': {'id': 'task_42', 'name': 'Tarefa criada'}},
            {'status': 200, 'data': {'id': 'task_42', 'due_date': str(millis), 'priority': {'id': '2'}}},
        ])
        result = create_task(proxy, 'ca', 'user',
            {'list_id': '123', 'name': 'Tarefa criada', 'due_date': due, 'priority': 2})
        self.assertEqual((result['due_date'], result['priority']), (due, 2))
        self.assertEqual(proxy.call_args_list[0].args[2]['body'],
            {'name': 'Tarefa criada', 'due_date': millis, 'due_date_time': False, 'priority': 2})
        self.assertEqual([call.args[2]['method'] for call in proxy.call_args_list], ['POST', 'GET'])

    def test_get_list_is_fixed_and_rejects_archived(self):
        proxy = Proxy({'id': 123, 'name': '  Operação  ', 'archived': False}, status=200)
        self.assertEqual(get_list(proxy, 'ca', 'user', '123'), {'id': '123', 'name': 'Operação'})
        self.assertEqual(proxy.calls[0][2]['endpoint'], 'https://api.clickup.com/api/v2/list/123')
        self.assertEqual(proxy.calls[0][2]['method'], 'GET')
        self.assert_code('integration_response_invalid', lambda: get_list(
            Proxy({'id': '123', 'name': 'Old', 'archived': True}, status=200), 'ca', 'user', '123'))

    def test_validation_is_strict_and_stable_for_idempotency(self):
        self.assertEqual(validate_create_task({'list_id': '123', 'name': ' A  tarefa '}),
                         {'list_id': '123', 'name': 'A tarefa'})
        self.assertFalse(CREATE_TASK_PARAMETERS['additionalProperties'])
        for args in ({}, {'list_id': '../x', 'name': 'ok'}, {'list_id': '12x', 'name': ''},
                     {'list_id': '123', 'name': 'ok', 'url': 'https://evil.invalid'},
                     {'list_id': '123', 'name': 'bad\nname'}):
            with self.subTest(args=args):
                self.assert_code('invalid_change', lambda args=args: validate_create_task(args))

    def test_only_success_statuses_and_valid_response_shape_are_accepted(self):
        for status, code in ((200, None), (201, None), (401, 'integration_authorization_required'),
                             (403, 'integration_authorization_required'), (202, 'integration_response_invalid'),
                             (500, 'integration_response_invalid')):
            with self.subTest(status=status):
                proxy = Proxy(status=status)
                if code is None:
                    self.assertEqual(create_task(proxy, 'ca', 'user', {'list_id': '123', 'name': 'Task'})['id'], 'task_42')
                else:
                    self.assert_code(code, lambda proxy=proxy: create_task(proxy, 'ca', 'user', {'list_id': '123', 'name': 'Task'}))

    def test_update_sends_only_requested_fields_and_confirms_the_exact_target(self):
        due = '2026-11-25T09:00:00-03:00'
        millis = int(datetime.fromisoformat(due).timestamp() * 1000)
        proxy = Proxy({'id': 'target', 'name': 'Novo título', 'description': 'Texto',
                       'status': {'status': 'em andamento'}, 'priority': {'id': '2'}, 'due_date': str(millis),
                       'private': 'private'}, status=200)
        updated = update_task(proxy, 'ca', 'user', {'task_id': 'target', 'name': 'Novo título',
                              'description': 'Texto', 'status': 'Em andamento', 'priority': 2, 'due_date': due})
        self.assertEqual(updated, {'id': 'target', 'name': 'Novo título', 'url': 'https://app.clickup.com/t/target',
                                   'updated_fields': ['description', 'due_date', 'name', 'priority', 'status']})
        self.assertEqual(proxy.calls, [('POST', '/tools/execute/proxy', {
            'connected_account_id': 'ca', 'user_id': 'user', 'endpoint': 'https://api.clickup.com/api/v2/task/target',
            'method': 'PUT', 'body': {'name': 'Novo título', 'description': 'Texto', 'status': 'Em andamento',
                                     'priority': 2, 'due_date': millis, 'due_date_time': True},
        })])

    def test_update_reads_back_an_incomplete_receipt_without_repeating_the_put(self):
        proxy = Mock(side_effect=[{'status': 200, 'data': {}},
                                  {'status': 200, 'data': {'id': 'target', 'name': 'Tarefa', 'description': ''}}])
        result = update_task(proxy, 'ca', 'user', {'task_id': 'target', 'description': ''})
        self.assertEqual(result['updated_fields'], ['description'])
        self.assertEqual([call.args[2]['method'] for call in proxy.call_args_list], ['PUT', 'GET'])
        self.assertEqual(proxy.call_args_list[0].args[2]['body'], {'description': ' '})
        proxy = Mock(side_effect=[{'status': 200, 'data': {}}, {'status': 404, 'data': {}}])
        self.assert_code('integration_response_invalid', lambda: update_task(
            proxy, 'ca', 'user', {'task_id': 'target', 'description': ''}))

    def test_append_preserves_markdown_and_confirms_it_with_a_fresh_read(self):
        previous = '## Acessos\n\n- **Gmail**\n  - [Grupo](https://example.com/grupo)\n'
        saved = previous + '\n- ClickUp'
        proxy = Mock(side_effect=[
            {'status': 200, 'data': {'id': 'target', 'name': 'Tarefa', 'description': 'Acessos',
                                     'markdown_description': previous}},
            {'status': 200, 'data': {'id': 'target', 'name': 'Tarefa'}},
            {'status': 200, 'data': {'id': 'target', 'name': 'Tarefa', 'markdown_description': saved + '\n'}},
        ])
        result = update_task(proxy, 'ca', 'user', {'task_id': 'target', 'description_append': '- ClickUp'})
        self.assertEqual(result['updated_fields'], ['description'])
        requests = [call.args[2] for call in proxy.call_args_list]
        self.assertEqual([item['method'] for item in requests], ['GET', 'PUT', 'GET'])
        self.assertEqual(requests[1]['body'], {'markdown_content': saved})
        for request in requests[::2]:
            self.assertEqual(request['parameters'],
                             [{'name': 'include_markdown_description', 'value': 'true', 'type': 'query'}])

    def test_patch_uses_the_latest_markdown_and_edits_only_a_unique_span(self):
        previous = '## Status\n\n**Meta:** quinta\n\nNota revisada pelo Gustavo.'
        saved = previous.replace('**Meta:** quinta', '**Meta:** sexta')
        proxy = Mock(side_effect=[
            {'status': 200, 'data': {'id': 'target', 'markdown_description': previous}},
            {'status': 200, 'data': {'id': 'target'}},
            {'status': 200, 'data': {'id': 'target', 'name': 'Tarefa', 'markdown_description': saved}},
        ])
        arguments = {'task_id': 'target', 'description_patch': {'old_text': '**Meta:** quinta',
                                                                 'new_text': '**Meta:** sexta'}}
        self.assertEqual(update_task(proxy, 'ca', 'user', arguments)['updated_fields'], ['description'])
        self.assertEqual(proxy.call_args_list[1].args[2]['body'], {'markdown_content': saved})
        for markdown in ('**Meta:** sábado', '**Meta:** quinta\n\n**Meta:** quinta'):
            with self.subTest(markdown=markdown):
                proxy = Mock(return_value={'status': 200, 'data': {'id': 'target', 'markdown_description': markdown}})
                self.assert_code('clickup_description_changed', lambda: update_task(proxy, 'ca', 'user', arguments))
                self.assertEqual([call.args[2]['method'] for call in proxy.call_args_list], ['GET'])

    def test_edit_rejects_unavailable_description_and_does_not_retry_a_failed_readback(self):
        arguments = {'task_id': 'target', 'description_append': '- ClickUp'}
        proxy = Mock(return_value={'status': 200, 'data': {'id': 'target', 'description': 'Existing'}})
        self.assert_code('clickup_description_unavailable', lambda: update_task(proxy, 'ca', 'user', arguments))
        proxy.assert_called_once()
        proxy = Mock(side_effect=[
            {'status': 200, 'data': {'id': 'target', 'description': ''}},
            {'status': 200, 'data': {'id': 'target'}},
            {'status': 200, 'data': {'id': 'target', 'markdown_description': ''}},
        ])
        self.assert_code('integration_response_invalid', lambda: update_task(proxy, 'ca', 'user', arguments))
        self.assertEqual([call.args[2]['method'] for call in proxy.call_args_list], ['GET', 'PUT', 'GET'])
        self.assertEqual(proxy.call_args_list[1].args[2]['body'], {'markdown_content': '- ClickUp'})

    def test_update_rejects_archived_and_unbounded_targets_and_fields(self):
        self.assert_code('clickup_task_archived', lambda: get_task_target(
            Proxy({'id': 'target', 'name': 'Old', 'archived': True}, status=200), 'ca', 'user', 'target'))
        for values in ({}, {'task_id': 'target'}, {'task_id': '../target', 'name': 'Title'},
                       {'task_id': 'target', 'priority': True}, {'task_id': 'target', 'name': 'new\nname'},
                       {'task_id': 'target', 'due_date': '2026-11-25T09:00'}, {'task_id': 'target', 'archived': True}):
            with self.subTest(values=values):
                self.assert_code('invalid_change', lambda: validate_update_task(values))
