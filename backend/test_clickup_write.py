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

    def test_calendar_block_sends_and_verifies_start_and_end_times(self):
        start, end = '2026-11-28T10:00:00-03:00', '2026-11-28T11:00:00-03:00'
        start_ms, end_ms = (int(datetime.fromisoformat(value).timestamp() * 1000) for value in (start, end))
        proxy = Mock(side_effect=[
            {'status': 201, 'data': {'id': 'task_42', 'name': 'Revisar a proposta'}},
            {'status': 200, 'data': {'id': 'task_42', 'start_date': str(start_ms), 'due_date': str(end_ms)}},
        ])
        args = {'list_id': '123', 'name': 'Revisar a proposta', 'start_date': start, 'due_date': end}
        result = create_task(proxy, 'ca', 'user', args)
        self.assertEqual((result['start_date'], result['due_date']), (start, end))
        self.assertEqual(proxy.call_args_list[0].args[2]['body'], {
            'name': 'Revisar a proposta', 'start_date': start_ms, 'start_date_time': True,
            'due_date': end_ms, 'due_date_time': True,
        })
        self.assertEqual([call.args[2]['method'] for call in proxy.call_args_list], ['POST', 'GET'])
        for due in (None, '2026-11-28', start, '2026-11-28T09:00:00-03:00'):
            with self.subTest(due=due):
                self.assert_code('invalid_change', lambda: validate_create_task({**args, 'due_date': due}))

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

    def test_update_rejects_archived_and_unbounded_targets_and_fields(self):
        self.assert_code('clickup_task_archived', lambda: get_task_target(
            Proxy({'id': 'target', 'name': 'Old', 'archived': True}, status=200), 'ca', 'user', 'target'))
        for values in ({}, {'task_id': 'target'}, {'task_id': '../target', 'name': 'Title'},
                       {'task_id': 'target', 'priority': True}, {'task_id': 'target', 'name': 'new\nname'},
                       {'task_id': 'target', 'due_date': '2026-11-25T09:00'}, {'task_id': 'target', 'archived': True}):
            with self.subTest(values=values):
                self.assert_code('invalid_change', lambda: validate_update_task(values))
