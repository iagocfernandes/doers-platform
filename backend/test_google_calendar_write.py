"""Focused tests for bounded Google Calendar writes."""
import unittest

from backend.google_calendar_write import (
    ACTIONS, CALENDAR_LIST_ENDPOINT, CREATE_EVENT_PARAMETERS, READ_ACTIONS,
    create_event, list_calendars, validate_create_event,
)
from backend.operations import BrokerError


class Proxy:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, method, path, body):
        self.calls.append((method, path, body))
        if not self.responses:
            raise AssertionError('unexpected proxy call')
        return self.responses.pop(0)


def event_data(body, **changes):
    data = {
        'id': body['id'], 'summary': body['summary'],
        'start': body['start'], 'end': body['end'], 'status': 'confirmed',
        'htmlLink': 'https://www.google.com/calendar/event?eid=safe',
        'extendedProperties': body['extendedProperties'],
    }
    data.update(changes)
    return data


class GoogleCalendarWriteTests(unittest.TestCase):
    def assert_code(self, code, callback):
        with self.assertRaises(BrokerError) as raised:
            callback()
        self.assertEqual(raised.exception.code, code)

    def test_catalog_contract_excludes_trusted_operation_id(self):
        action = ACTIONS['google_calendar_create_event']
        self.assertEqual(action.toolkit, 'googlecalendar')
        self.assertNotIn('operation_id', action.parameters['properties'])
        copy = action.parameters
        copy['properties'].clear()
        self.assertIn('title', action.parameters['properties'])
        self.assertFalse(CREATE_EVENT_PARAMETERS['additionalProperties'])
        self.assertIn('google_calendar_list_calendars', READ_ACTIONS)

    def test_create_event_uses_fixed_post_deterministic_ids_and_safe_projection(self):
        responses = []
        proxy = Proxy(responses)

        def provider(method, path, payload):
            proxy.calls.append((method, path, payload))
            data = event_data(payload['body'], creator={'email': 'PRIVATE'}, description='Nota')
            return {'status': 201, 'data': data, 'headers': {'authorization': 'PRIVATE'}}

        args = {
            'title': '  Reuniao   semanal ', 'starts_at': '2026-11-24T09:00:00-03:00',
            'ends_at': '2026-11-24T10:00:00-03:00', 'description': 'Nota',
            'calendar_id': 'team@example.com',
        }
        result = create_event(provider, 'ca_1', 'user_1', args, operation_id='op-123')
        call = proxy.calls[0][2]
        self.assertEqual((call['method'], call['endpoint']), (
            'POST', 'https://www.googleapis.com/calendar/v3/calendars/team%40example.com/events'))
        self.assertEqual(call['body']['summary'], 'Reuniao semanal')
        self.assertRegex(call['body']['id'], r'^doers[0-9a-f]{64}$')
        self.assertNotIn('parameters', call)
        self.assertEqual(result['calendar_id'], 'team@example.com')
        self.assertEqual(result['meet_status'], 'not_requested')
        self.assertNotIn('creator', result)
        self.assertNotIn('PRIVATE', str(result))

    def test_meet_request_uses_version_one_and_reports_success_or_pending(self):
        calls = []

        def success(method, path, payload):
            calls.append(payload)
            conference = {
                'createRequest': {'status': {'statusCode': 'success'}},
                'entryPoints': [{'entryPointType': 'video', 'uri': 'https://meet.google.com/abc-defg-hij'}],
            }
            return {'status': 200, 'data': event_data(payload['body'], conferenceData=conference)}

        args = {'title': 'Meet', 'starts_at': '2026-11-24T12:00:00Z',
                'ends_at': '2026-11-24T13:00:00Z', 'create_meet': True}
        result = ACTIONS['google_calendar_create_event'].execute(
            success, 'ca', 'user', args, operation_id='operation.1')
        self.assertEqual(result['meet_url'], 'https://meet.google.com/abc-defg-hij')
        self.assertEqual(result['meet_status'], 'success')
        self.assertEqual(calls[0]['parameters'], [
            {'name': 'conferenceDataVersion', 'value': '1', 'type': 'query'}])
        request_id = calls[0]['body']['conferenceData']['createRequest']['requestId']
        self.assertEqual(len(request_id), 64)

        def pending(method, path, payload):
            conference = {'createRequest': {'status': {'statusCode': 'pending'}}}
            if payload['method'] == 'POST':
                pending.body = payload['body']
                return {'status': 201, 'data': event_data(pending.body, conferenceData=conference)}
            self.assertTrue(payload['endpoint'].endswith('/' + pending.body['id']))
            return {'status': 200, 'data': event_data(pending.body, conferenceData=conference)}

        result = create_event(pending, 'ca', 'user', args, operation_id='operation.2')
        self.assertEqual(result['meet_status'], 'pending')
        self.assertNotIn('meet_url', result)

    def test_retry_conflict_gets_deterministic_event_and_checks_payload_marker(self):
        calls = []

        def retry(method, path, payload):
            calls.append(payload)
            if len(calls) == 1:
                return {'status': 409, 'data': {'private': 'ignored'}}
            inserted = calls[0]['body']
            return {'status': 200, 'data': event_data(inserted)}

        args = {'title': 'Retry', 'starts_at': '2026-11-24T12:00:00Z',
                'ends_at': '2026-11-24T13:00:00Z'}
        result = create_event(retry, 'ca', 'user', args, operation_id='same-op')
        self.assertEqual(result['id'], calls[0]['body']['id'])
        self.assertEqual(calls[1]['method'], 'GET')
        self.assertTrue(calls[1]['endpoint'].endswith('/' + result['id']))

        def collision(method, path, payload):
            if payload['method'] == 'POST':
                collision.body = payload['body']
                return {'status': 409, 'data': {}}
            data = event_data(collision.body)
            data['extendedProperties']['private']['doersPayloadHash'] = 'different'
            return {'status': 200, 'data': data}

        self.assert_code('idempotency_conflict', lambda: create_event(
            collision, 'ca', 'user', args, operation_id='same-op'))

        proxy = Proxy([
            {'status': 409, 'data': {}},
            {'status': 404, 'data': {}},
        ])
        self.assert_code('integration_response_invalid', lambda: create_event(
            proxy, 'ca', 'user', args, operation_id='same-op'))

    def test_validation_rejects_unbounded_or_offsetless_changes(self):
        valid = {'title': 'Evento', 'starts_at': '2026-11-24T09:00:00-03:00',
                 'ends_at': '2026-11-24T10:00:00-03:00'}
        self.assertEqual(validate_create_event(valid)['calendar_id'], 'primary')
        invalid = (
            {**valid, 'starts_at': '2026-11-24T09:00:00'},
            {**valid, 'ends_at': '2027-01-24T10:00:00-03:00'},
            {**valid, 'ends_at': valid['starts_at']},
            {**valid, 'calendar_id': '../private'},
            {**valid, 'endpoint': 'https://evil.invalid'},
            {**valid, 'create_meet': 1},
            {**valid, 'title': 'bad\nname'},
        )
        for args in invalid:
            with self.subTest(args=args):
                self.assert_code('invalid_change', lambda args=args: validate_create_event(args))
        self.assert_code('invalid_change', lambda: create_event(
            lambda *_: None, 'ca', 'user', valid, operation_id='bad operation'))

    def test_list_calendars_is_bounded_to_writable_calendars_and_projects_fields(self):
        proxy = Proxy([{'status': 200, 'data': {'items': [
            {'id': 'owner@example.com', 'summary': ' Principal ', 'primary': True,
             'accessRole': 'owner', 'timeZone': 'America/Sao_Paulo', 'description': 'PRIVATE'},
            {'id': 'team@group.calendar.google.com', 'summary': 'Time',
             'accessRole': 'writer'},
        ], 'nextPageToken': 'PRIVATE_TOKEN'}}])
        result = list_calendars(proxy, 'ca', 'user', {})
        call = proxy.calls[0][2]
        self.assertEqual((call['endpoint'], call['method']), (CALENDAR_LIST_ENDPOINT, 'GET'))
        query = {item['name']: item['value'] for item in call['parameters']}
        self.assertEqual((query['minAccessRole'], query['maxResults']), ('writer', '50'))
        self.assertEqual(result['calendars'][0]['name'], 'Principal')
        self.assertTrue(result['truncated'])
        self.assertNotIn('PRIVATE', str(result))

    def test_provider_errors_and_malformed_confirmations_are_rejected(self):
        args = {'title': 'Evento', 'starts_at': '2026-11-24T09:00:00-03:00',
                'ends_at': '2026-11-24T10:00:00-03:00'}
        for status, code in ((401, 'integration_authorization_required'),
                             (403, 'integration_authorization_required'),
                             (400, 'google_calendar_event_rejected'),
                             (404, 'google_calendar_event_rejected'),
                             (500, 'integration_response_invalid')):
            with self.subTest(status=status):
                self.assert_code(code, lambda status=status: create_event(
                    Proxy([{'status': status, 'data': {}}]), 'ca', 'user', args,
                    operation_id='operation-1'))

        def wrong_id(method, path, payload):
            data = event_data(payload['body'])
            data['id'] = 'someoneelse'
            return {'status': 201, 'data': data}

        self.assert_code('integration_response_invalid', lambda: create_event(
            wrong_id, 'ca', 'user', args, operation_id='operation-1'))

        def false_meet(method, path, payload):
            conference = {'createRequest': {'status': {'statusCode': 'success'}}}
            return {'status': 201, 'data': event_data(
                payload['body'], conferenceData=conference,
                hangoutLink='https://evil.invalid/abc-defg-hij')}

        self.assert_code('integration_response_invalid', lambda: create_event(
            false_meet, 'ca', 'user', {**args, 'create_meet': True},
            operation_id='operation-2'))


if __name__ == '__main__':
    unittest.main()
