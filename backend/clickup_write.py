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
    },
    'required': ['name'], 'additionalProperties': False,
}

UPDATE_TOOL = 'clickup_prepare_task_update'
AGENDA_PAIR_TOOL = 'clickup_create_agenda_pair'
GUSTAVO_AGENDA_LIST = '901406648836'
AGENDA_PAIR_PARAMETERS = {
    'type': 'object',
    'properties': {
        'appointments': {
            'type': 'array', 'minItems': 2, 'maxItems': 2,
            'items': {
                'type': 'object', 'additionalProperties': False, 'required': ['name', 'due_date'],
                'properties': {
                    'name': CREATE_TASK_PARAMETERS['properties']['name'],
                    'due_date': CREATE_TASK_PARAMETERS['properties']['due_date'],
                },
            },
        },
    },
    'required': ['appointments'], 'additionalProperties': False,
}
_DESCRIPTION_LIMIT = 8000
_MARKDOWN_PARAMETERS = [{'name': 'include_markdown_description', 'value': 'true', 'type': 'query'}]
UPDATE_TASK_PARAMETERS = {
    'type': 'object',
    'properties': {
        'task_id': {'type': 'string', 'pattern': '^[A-Za-z0-9_-]{1,180}$',
                    'description': 'ID nativo da tarefa no link do ClickUp ou retornado em uma consulta.'},
        'name': CREATE_TASK_PARAMETERS['properties']['name'],
        'description': {'type': 'string', 'maxLength': _DESCRIPTION_LIMIT,
                        'description': 'Use somente se a pessoa pediu para substituir ou limpar toda a descrição.'},
        'description_append': {'type': 'string', 'minLength': 1, 'maxLength': _DESCRIPTION_LIMIT,
                               'description': 'Trecho a acrescentar ao fim, mantendo o conteúdo existente. Aceita Markdown.'},
        'description_patch': {
            'type': 'object', 'additionalProperties': False, 'required': ['old_text', 'new_text'],
            'description': 'Substitui um único trecho exato do Markdown atual, preservando o restante.',
            'properties': {'old_text': {'type': 'string', 'minLength': 1, 'maxLength': _DESCRIPTION_LIMIT},
                           'new_text': {'type': 'string', 'maxLength': _DESCRIPTION_LIMIT}},
        },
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
        return {**target, 'name': name, **_validated_schedule_fields(args)}
    except (TypeError, ValueError, AttributeError):
        raise BrokerError('invalid_change', 400) from None


def validate_agenda_pair(args):
    appointments = args.get('appointments') if isinstance(args, dict) and set(args) == {'appointments'} else None
    if not isinstance(appointments, list) or len(appointments) != 2:
        raise BrokerError('invalid_change', 400)
    result = []
    for item in appointments:
        if (not isinstance(item, dict) or set(item) != {'name', 'due_date'}
                or not isinstance(item['due_date'], str) or not _TIMED_DATE.fullmatch(item['due_date'])):
            raise BrokerError('invalid_change', 400)
        appointment = validate_create_task({**item, 'list_id': GUSTAVO_AGENDA_LIST})
        appointment['due_date'] = datetime.fromisoformat(appointment['due_date']).astimezone(_ZONE).isoformat()
        result.append(appointment)
    if result[0] == result[1]:
        raise BrokerError('invalid_change', 400)
    return result


def _response(proxy, account_id, user_id, endpoint, method, *, body=None, statuses=(200,), parameters=None):
    response = proxy('POST', '/tools/execute/proxy', {
        'connected_account_id': account_id, 'user_id': user_id,
        'endpoint': endpoint, 'method': method, **({'body': body} if body is not None else {}),
        **({'parameters': parameters} if parameters else {}),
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
    if 'due_date' in fields:
        date, timed = _deadline(fields['due_date'])
        body.update(due_date=int(date.timestamp() * 1000), due_date_time=timed)
    return body


def _description_text(value):
    if (not isinstance(value, str) or len(value) > _DESCRIPTION_LIMIT or
            any(ord(char) < 32 and char not in '\r\n\t' for char in value)):
        raise ValueError
    return value.replace('\r\n', '\n').replace('\r', '\n')


def validate_update_task(args):
    try:
        if not isinstance(args, dict) or len(args) < 2 or args.keys() - UPDATE_TASK_PARAMETERS['properties'].keys():
            raise ValueError
        values = {**args, 'task_id': _task_id(args['task_id'])}
        for key, limit in (('name', 240), ('status', 100)):
            if key not in args:
                continue
            value = args[key]
            if not isinstance(value, str) or len(value) > limit:
                raise ValueError
            if not value.strip() or any(ord(char) < 32 for char in value):
                raise ValueError
            values[key] = ' '.join(value.split())
        edit_fields = args.keys() & {'description', 'description_append', 'description_patch'}
        if len(edit_fields) > 1:
            raise ValueError
        if 'description' in edit_fields:
            values['description'] = _description_text(args['description']).strip() or ' '
        if 'description_append' in edit_fields:
            addition = _description_text(args['description_append']).strip('\n')
            if not addition.strip():
                raise ValueError
            values['description_append'] = addition
        if 'description_patch' in edit_fields:
            patch = args['description_patch']
            if not isinstance(patch, dict) or set(patch) != {'old_text', 'new_text'}:
                raise ValueError
            previous, replacement = (_description_text(patch[key]) for key in ('old_text', 'new_text'))
            if not previous.strip():
                raise ValueError
            values['description_patch'] = {'old_text': previous, 'new_text': replacement}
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
            actual = task['markdown_description' if key == 'markdown_content' else key]
            if key == 'status':
                if actual['status'].casefold() != value.casefold():
                    return False
            elif key == 'description':
                if (actual or '').strip() != value.strip():
                    return False
            elif key == 'markdown_content':
                if (not isinstance(actual, str) or
                        _markdown_lines(actual).rstrip('\n') != _markdown_lines(value).rstrip('\n')):
                    return False
            elif key == 'priority':
                if int(actual['id']) != value:
                    return False
            elif key == 'due_date':
                date, timed = _deadline(value)
                persisted = datetime.fromtimestamp(int(actual) / 1000, date.tzinfo)
                if (persisted != date if timed else persisted.date() != date.date()):
                    return False
            elif actual != value:
                return False
        return True
    except (KeyError, TypeError, ValueError, AttributeError, OverflowError, OSError):
        return False


def _markdown_lines(value):
    return value.replace('\r\n', '\n').replace('\r', '\n')


def _edit_description(proxy, account_id, user_id, task_id, addition, patch):
    try:
        task = _response(proxy, account_id, user_id, _endpoint(task_id), 'GET', parameters=_MARKDOWN_PARAMETERS)
        if _task_id(task['id']) != task_id:
            raise ValueError
    except BrokerError as exc:
        if exc.code == 'integration_authorization_required':
            raise
        raise BrokerError('clickup_description_unavailable', 409) from None
    except (KeyError, TypeError, ValueError):
        raise BrokerError('clickup_description_unavailable', 409) from None
    if task.get('archived') is True:
        raise BrokerError('clickup_task_archived', 409)
    markdown = task.get('markdown_description')
    if markdown is None and 'description' in task and task['description'] in (None, ''):
        markdown = ''
    if (not isinstance(markdown, str) or
            not markdown.strip() and bool(task.get('description'))):
        raise BrokerError('clickup_description_unavailable', 409)
    markdown = _markdown_lines(markdown)
    if patch is not None:
        previous = patch['old_text']
        start = markdown.find(previous)
        if start < 0 or markdown.find(previous, start + 1) >= 0:
            raise BrokerError('clickup_description_changed', 409)
        return markdown[:start] + patch['new_text'] + markdown[start + len(previous):]
    if not markdown:
        return addition
    trailing_newlines = len(markdown) - len(markdown.rstrip('\n'))
    return markdown + '\n' * max(0, 2 - trailing_newlines) + addition


def update_task(proxy, account_id, user_id, args):
    values = validate_update_task(args)
    task_id = values.pop('task_id')
    addition = values.pop('description_append', None)
    patch = values.pop('description_patch', None)
    partial = addition is not None or patch is not None
    if partial:
        markdown = _edit_description(proxy, account_id, user_id, task_id, addition, patch)
        if markdown.strip():
            values['markdown_content'] = markdown
        else:
            values['description'] = ' '
    body = _task_body(values)
    endpoint = _endpoint(task_id)
    data = _response(proxy, account_id, user_id, endpoint, 'PUT', body=body)
    if partial or not _matches_update(data, task_id, values):
        # The write may have succeeded even when its acknowledgement was partial.
        # Failure of the read-back must preserve an uncertain write, including a 4xx.
        try:
            data = _response(proxy, account_id, user_id, endpoint, 'GET',
                             parameters=_MARKDOWN_PARAMETERS if partial else None)
        except BrokerError:
            raise BrokerError('integration_response_invalid', 503) from None
    if not _matches_update(data, task_id, values):
        raise BrokerError('integration_response_invalid', 503)
    try:
        return {'id': task_id, 'name': _name(data['name']), 'url': f'https://app.clickup.com/t/{task_id}',
                'updated_fields': sorted('description' if key == 'markdown_content' else key for key in values)}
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
    schedule = {key: values[key] for key in ('due_date', 'priority') if key in values}
    if schedule and not _matches_update(data, task_id, schedule):
        try:
            data = _response(proxy, account_id, user_id, _endpoint(task_id), 'GET')
        except BrokerError:
            raise BrokerError('integration_response_invalid', 503) from None
        if not _matches_update(data, task_id, schedule):
            raise BrokerError('integration_response_invalid', 503)
    return {'id': task_id, 'name': name, 'url': f'https://app.clickup.com/t/{task_id}', **schedule}
