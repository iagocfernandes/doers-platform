"""Fixed, narrowly scoped ClickUp task operations.

This module intentionally is not part of the read ACTIONS catalog. Callers must
apply their own authorization, confirmation and idempotency controls first.
"""
import re
from datetime import datetime
from zoneinfo import ZoneInfo

from backend.operations import BrokerError


CREATE_TASK_PARAMETERS = {
    'type': 'object',
    'properties': {
        'list_id': {'type': 'string', 'pattern': '^[0-9]{1,24}$',
                    'description': 'ID da lista indicada. Omita apenas quando a pessoa não indicou um destino.'},
        'name': {'type': 'string', 'minLength': 1, 'maxLength': 240,
                 'description': 'Título curto da tarefa.'},
        'priority': {'type': 'integer', 'minimum': 1, 'maximum': 4,
                     'description': '1 urgente, 2 alta, 3 normal e 4 baixa.'},
        'due_date': {'type': 'string', 'minLength': 10, 'maxLength': 35,
                     'description': 'Prazo YYYY-MM-DD, ou data e hora ISO 8601 com fuso se foi pedido horário.'},
        'start_date': {'type': 'string', 'minLength': 17, 'maxLength': 35,
                       'description': 'Início de um bloco da agenda em ISO 8601 com fuso. Informe due_date como fim com hora.'},
    },
    'required': ['name'], 'additionalProperties': False,
}

UPDATE_TOOL = 'clickup_prepare_task_update'
UPDATE_TASK_PARAMETERS = {
    'type': 'object',
    'properties': {
        'task_id': {'type': 'string', 'pattern': '^[A-Za-z0-9_-]{1,180}$',
                    'description': 'ID nativo da tarefa no link do ClickUp ou retornado em uma consulta.'},
        'name': CREATE_TASK_PARAMETERS['properties']['name'],
        'description': {'type': 'string', 'maxLength': 8000, 'description': 'Nova descrição completa.'},
        'status': {'type': 'string', 'minLength': 1, 'maxLength': 100},
        'priority': CREATE_TASK_PARAMETERS['properties']['priority'],
        'due_date': CREATE_TASK_PARAMETERS['properties']['due_date'],
    },
    'required': ['task_id'], 'additionalProperties': False,
}

_LIST_ID = re.compile(r'[0-9]{1,24}\Z')
_TASK_ID = re.compile(r'[A-Za-z0-9_-]{1,180}\Z')
_DATE = re.compile(r'\d{4}-\d{2}-\d{2}\Z')
_TIMED_DATE = re.compile(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2})?(?:Z|[+-]\d{2}:\d{2})\Z')
_ZONE = ZoneInfo('America/Sao_Paulo')


def _list_id(value):
    if not isinstance(value, str) or not _LIST_ID.fullmatch(value):
        raise ValueError
    return value


def _task_id(value):
    if type(value) is int and value >= 0:
        value = str(value)
    if not isinstance(value, str) or not _TASK_ID.fullmatch(value):
        raise ValueError
    return value


def validate_create_task(args, *, allow_default=False):
    """Validate and normalize the stable idempotency payload."""
    try:
        if not isinstance(args, dict) or ('name' not in args or args.keys() - CREATE_TASK_PARAMETERS['properties'].keys()):
            raise ValueError
        target = {}
        if 'list_id' in args:
            target['list_id'] = _list_id(args['list_id'])
        elif not allow_default:
            raise ValueError
        name = args['name']
        if not isinstance(name, str) or any(ord(character) < 32 for character in name):
            raise ValueError
        name = ' '.join(name.split())
        if not 1 <= len(name) <= 240:
            raise ValueError
        schedule = _validated_schedule_fields(args)
        if 'start_date' in args:
            start, start_timed = _deadline(args['start_date'])
            end, end_timed = _deadline(schedule.get('due_date'))
            if not start_timed or not end_timed or start >= end:
                raise ValueError
            schedule['start_date'] = args['start_date']
        return {**target, 'name': name, **schedule}
    except (TypeError, ValueError, AttributeError):
        raise BrokerError('invalid_change', 400) from None


def _response(proxy, account_id, user_id, endpoint, method, *, body=None, statuses=(200,)):
    response = proxy('POST', '/tools/execute/proxy', {
        'connected_account_id': account_id, 'user_id': user_id,
        'endpoint': endpoint, 'method': method, **({'body': body} if body is not None else {}),
    })
    if not isinstance(response, dict) or type(response.get('status')) is not int:
        raise BrokerError('integration_response_invalid', 503)
    if response['status'] in (401, 403):
        raise BrokerError('integration_authorization_required', 409)
    if response['status'] in (400, 404, 409, 422):
        raise BrokerError('clickup_task_rejected', 400)
    if response['status'] not in statuses or not isinstance(response.get('data'), dict):
        raise BrokerError('integration_response_invalid', 503)
    return response['data']


def _name(value):
    if not isinstance(value, str):
        raise ValueError
    value = ' '.join(value.split())
    if not value or len(value) > 240:
        raise ValueError
    return value


def _deadline(value):
    if not isinstance(value, str):
        raise ValueError
    if _DATE.fullmatch(value):
        return datetime.fromisoformat(value).replace(hour=4, tzinfo=_ZONE), False
    if not _TIMED_DATE.fullmatch(value):
        raise ValueError
    return datetime.fromisoformat(value), True


def _validated_schedule_fields(args):
    result = {}
    if 'priority' in args:
        value = args['priority']
        if type(value) is not int or not 1 <= value <= 4:
            raise ValueError
        result['priority'] = value
    if 'due_date' in args:
        _deadline(args['due_date'])
        result['due_date'] = args['due_date']
    return result


def _task_body(fields):
    body = dict(fields)
    for key in ('start_date', 'due_date'):
        if key in fields:
            date, timed = _deadline(fields[key])
            body[key] = int(date.timestamp() * 1000)
            body[f'{key}_time'] = timed
    return body


def validate_update_task(args):
    try:
        if not isinstance(args, dict) or len(args) < 2 or args.keys() - UPDATE_TASK_PARAMETERS['properties'].keys():
            raise ValueError
        values = {**args, 'task_id': _task_id(args['task_id'])}
        for key, limit in (('name', 240), ('description', 8000), ('status', 100)):
            if key not in args:
                continue
            value = args[key]
            if not isinstance(value, str) or len(value) > limit:
                raise ValueError
            if key == 'description':
                if any(ord(char) < 32 and char not in '\r\n\t' for char in value):
                    raise ValueError
                values[key] = value.replace('\r\n', '\n').replace('\r', '\n').strip() or ' '
            elif not value.strip() or any(ord(char) < 32 for char in value):
                raise ValueError
            else:
                values[key] = ' '.join(value.split())
        values.update(_validated_schedule_fields(args))
        return values
    except (KeyError, TypeError, ValueError):
        raise BrokerError('invalid_change', 400) from None


def _endpoint(task_id):
    return f'https://api.clickup.com/api/v2/task/{_task_id(task_id)}'


def get_task_target(proxy, account_id, user_id, task_id):
    data = _response(proxy, account_id, user_id, _endpoint(task_id), 'GET')
    try:
        if _task_id(data['id']) != task_id:
            raise ValueError
        if data.get('archived') is True:
            raise BrokerError('clickup_task_archived', 409)
        return {'id': task_id, 'name': _name(data['name'])}
    except (KeyError, TypeError, ValueError):
        raise BrokerError('integration_response_invalid', 503) from None


def _matches_update(task, task_id, changes):
    try:
        if _task_id(task['id']) != task_id:
            return False
        for key, value in changes.items():
            actual = task[key]
            if key == 'status':
                if actual['status'].casefold() != value.casefold():
                    return False
            elif key == 'description':
                if (actual or '').strip() != value.strip():
                    return False
            elif key == 'priority':
                if int(actual['id']) != value:
                    return False
            elif key in ('start_date', 'due_date'):
                date, timed = _deadline(value)
                persisted = datetime.fromtimestamp(int(actual) / 1000, date.tzinfo)
                if (persisted != date if timed else persisted.date() != date.date()):
                    return False
            elif actual != value:
                return False
        return True
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError, OSError):
        return False


def update_task(proxy, account_id, user_id, args):
    values = validate_update_task(args)
    task_id = values.pop('task_id')
    body = _task_body(values)
    endpoint = _endpoint(task_id)
    data = _response(proxy, account_id, user_id, endpoint, 'PUT', body=body)
    if not _matches_update(data, task_id, values):
        # The write may have succeeded even when its acknowledgement was partial.
        # Failure of the read-back must preserve an uncertain write, including a 4xx.
        try:
            data = _response(proxy, account_id, user_id, endpoint, 'GET')
        except BrokerError:
            raise BrokerError('integration_response_invalid', 503) from None
    if not _matches_update(data, task_id, values):
        raise BrokerError('integration_response_invalid', 503)
    try:
        return {'id': task_id, 'name': _name(data['name']), 'url': f'https://app.clickup.com/t/{task_id}',
                'updated_fields': sorted(values)}
    except (KeyError, TypeError, ValueError):
        raise BrokerError('integration_response_invalid', 503) from None


def get_list(proxy, account_id, user_id, list_id):
    """Read a selected list for confirmation; archived lists are never targets."""
    try:
        list_id = _list_id(list_id)
        data = _response(proxy, account_id, user_id, f'https://api.clickup.com/api/v2/list/{list_id}', 'GET')
        if 'archived' in data and type(data['archived']) is not bool:
            raise ValueError
        if data.get('archived') is True:
            raise ValueError
        if _list_id(str(data['id'])) != list_id:
            raise ValueError
        return {'id': list_id, 'name': _name(data['name'])}
    except BrokerError:
        raise
    except (KeyError, TypeError, ValueError, AttributeError):
        raise BrokerError('integration_response_invalid', 503) from None


def create_task(proxy, account_id, user_id, args):
    """Create one task in a previously discovered list and project safe fields."""
    values = validate_create_task(args)
    list_id = values.pop('list_id')
    data = _response(proxy, account_id, user_id,
                     f'https://api.clickup.com/api/v2/list/{list_id}/task', 'POST',
                     body=_task_body(values), statuses=(200, 201))
    try:
        task_id, name = _task_id(data['id']), _name(data['name'])
    except (KeyError, TypeError, ValueError, AttributeError):
        raise BrokerError('integration_response_invalid', 503) from None
    schedule = {key: values[key] for key in ('start_date', 'due_date', 'priority') if key in values}
    if schedule and not _matches_update(data, task_id, schedule):
        try:
            data = _response(proxy, account_id, user_id, _endpoint(task_id), 'GET')
        except BrokerError:
            raise BrokerError('integration_response_invalid', 503) from None
        if not _matches_update(data, task_id, schedule):
            raise BrokerError('integration_response_invalid', 503)
    return {'id': task_id, 'name': name, 'url': f'https://app.clickup.com/t/{task_id}', **schedule}
