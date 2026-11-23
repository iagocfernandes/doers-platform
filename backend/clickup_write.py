"""Fixed, narrowly scoped ClickUp task operations.

This module intentionally is not part of the read ACTIONS catalog. Callers must
apply their own authorization, confirmation and idempotency controls first.
"""
import re

from backend.operations import BrokerError


CREATE_TASK_PARAMETERS = {
    'type': 'object',
    'properties': {
        'list_id': {'type': 'string', 'pattern': '^[0-9]{1,24}$',
                    'description': 'ID da lista indicada. Omita apenas quando a pessoa não indicou um destino.'},
        'name': {'type': 'string', 'minLength': 1, 'maxLength': 240,
                 'description': 'Título curto da tarefa.'},
    },
    'required': ['name'], 'additionalProperties': False,
}

_LIST_ID = re.compile(r'[0-9]{1,24}\Z')
_TASK_ID = re.compile(r'[A-Za-z0-9_-]{1,180}\Z')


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
        if not isinstance(args, dict) or ('name' not in args or args.keys() - {'list_id', 'name'}):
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
        return {**target, 'name': name}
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
    data = _response(proxy, account_id, user_id,
                     f"https://api.clickup.com/api/v2/list/{values['list_id']}/task", 'POST',
                     body={'name': values['name']}, statuses=(200, 201))
    try:
        task_id, name = _task_id(data['id']), _name(data['name'])
        return {'id': task_id, 'name': name, 'url': f'https://app.clickup.com/t/{task_id}'}
    except (KeyError, TypeError, ValueError, AttributeError):
        raise BrokerError('integration_response_invalid', 503) from None
