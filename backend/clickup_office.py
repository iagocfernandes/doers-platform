"""ClickUp task actions and bounded, human-readable destination confirmation."""
import json
from backend.clickup_write import (get_list, _response, _endpoint, _matches_update,
                                   create_task, update_task, validate_create_task, validate_update_task)
from backend.operations import BrokerError

CREATE = 'clickup_create_task'
UPDATE = 'clickup_update_task'
TITLE = 'Alterar tarefa no ClickUp'
DESCRIPTION = 'Confira a conta, a lista, a tarefa e a alteração antes de confirmar.'
LIST = {'type': 'string', 'pattern': '^[0-9]{1,24}$', 'description': 'ID da lista do ClickUp escolhida pela pessoa.'}
NAME = {'type': 'string', 'minLength': 1, 'maxLength': 240}
CREATE_PARAMETERS = {'type': 'object', 'additionalProperties': False, 'required': ['list_id', 'name'],
                     'properties': {'list_id': LIST, 'name': NAME}}
UPDATE_PARAMETERS = {'type': 'object', 'additionalProperties': False, 'required': ['list_id', 'task_id', 'name'],
                     'properties': {'list_id': LIST, 'task_id': {'type': 'string', 'pattern': '^[A-Za-z0-9_-]{1,180}$'}, 'name': NAME}}


def validate(name, args):
    if not isinstance(args, dict):
        raise BrokerError('invalid_change', 400)
    if name == CREATE:
        return validate_create_task(args)
    if name == UPDATE and set(args) == {'list_id', 'task_id', 'name'}:
        list_id = validate_create_task({'list_id': args['list_id'], 'name': 'x'})['list_id']
        return {'list_id': list_id, **validate_update_task({'task_id': args['task_id'], 'name': args['name']})}
    raise BrokerError('invalid_change', 400)


def destination(proxy, account, user, name, args):
    args = validate(name, args)
    target = get_list(proxy, account, user, args['list_id'])
    if name == UPDATE:
        task = _response(proxy, account, user, _endpoint(args['task_id']), 'GET')
        if (task.get('id') != args['task_id'] or not isinstance(task.get('list'), dict)
                or str(task['list'].get('id')) != args['list_id'] or task.get('archived') is True
                or not isinstance(task.get('name'), str) or not 1 <= len(task['name']) <= 240):
            raise BrokerError('clickup_destination_mismatch', 409)
        target['task_id'] = args['task_id']
        target['task_name'] = task['name']
    return json.dumps(target, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def confirmation_text(sender, ref, name, args):
    values = validate(name, args)
    try:
        target = json.loads(sender)
        if not isinstance(target, dict) or target.get('id') != values['list_id']:
            raise ValueError
    except (ValueError, TypeError):
        raise BrokerError('invalid_change', 400) from None
    text = TITLE + '\nConta ' + ref[:16] + '\n' + json.dumps(
        {'operação': 'Criar' if name == CREATE else 'Editar', 'destino': target, 'alteração': values},
        ensure_ascii=False, indent=2)
    if len(text) > 3000:
        raise BrokerError('invalid_change', 400)
    return text


def execute(proxy, account, user, name, args):
    values = validate(name, args)
    try:
        if name == CREATE:
            result = create_task(proxy, account, user, values)
        else:
            result = update_task(proxy, account, user, {k: v for k, v in values.items() if k != 'list_id'})
        task = _response(proxy, account, user, _endpoint(result['id']), 'GET')
        if (not isinstance(task.get('list'), dict) or str(task['list'].get('id')) != values['list_id'] or
                not _matches_update(task, result['id'], {'name': values['name']})):
            raise ValueError('readback mismatch')
        return {**result, 'list_id': values['list_id']}
    except (BrokerError, ValueError):
        # The provider may have accepted the write even if the read-back failed.
        raise BrokerError('integration_execution_uncertain', 409) from None
