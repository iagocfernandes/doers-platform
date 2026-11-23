"""Focused tests for the isolated fixed ClickUp task writer."""
import unittest

from backend.clickup_write import CREATE_TASK_PARAMETERS, create_task, get_list, validate_create_task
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
