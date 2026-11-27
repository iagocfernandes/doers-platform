"""ClickUp task actions and bounded, human-readable destination confirmation."""
import json
import re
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
MAX_DISCOVERED_LISTS = 100
# Composio proxy calls are sequential. Keep discovery inside the broker's 9s
# budget even on a slow upstream; ``truncated`` tells the panel to refine search.
MAX_DISCOVERY_REQUESTS = 8
_ID = re.compile(r'[0-9]{1,24}\Z')
_ORIGINS = frozenset(('binding', 'owner'))


def _text(value, limit=240):
    if not isinstance(value, str):
        raise ValueError
    value = ' '.join(value.split())
    if not value or len(value) > limit or any(ord(char) < 32 for char in value):
        raise ValueError
    return value


def checked_configured_list(value):
    """Project one list without accepting arbitrary provider fields."""
    try:
        if not isinstance(value, dict) or set(value) - {
                'list_id', 'name', 'workspace_id', 'workspace_name', 'space_id', 'space_name',
                'folder_id', 'folder_name', 'origin'}:
            raise ValueError
        result = {'list_id': str(value['list_id']), 'name': _text(value['name']),
                  'origin': value['origin']}
        if not _ID.fullmatch(result['list_id']) or result['origin'] not in _ORIGINS:
            raise ValueError
        for prefix in ('workspace', 'space', 'folder'):
            identifier, name = value.get(prefix + '_id'), value.get(prefix + '_name')
            if (identifier is None) != (name is None):
                raise ValueError
            if identifier is not None:
                identifier = str(identifier)
                if not _ID.fullmatch(identifier):
                    raise ValueError
                result[prefix + '_id'] = identifier
                result[prefix + '_name'] = _text(name)
        if 'folder_id' in result and 'space_id' not in result:
            raise ValueError
        return result
    except (KeyError, TypeError, ValueError, AttributeError):
        raise BrokerError('integration_response_invalid', 503) from None


def configured_list(value, *, origin):
    projected = dict(value, origin=origin)
    return checked_configured_list(projected)


def read_configured_list(proxy, account, user, list_id, *, origin='owner'):
    """Revalidate one exact list on the connected account, independent of discovery truncation."""
    if not isinstance(list_id, str) or not _ID.fullmatch(list_id):
        raise BrokerError('invalid_change', 400)
    data = _response(proxy, account, user, f'https://api.clickup.com/api/v2/list/{list_id}', 'GET')
    try:
        if ('archived' in data and type(data['archived']) is not bool or
                str(data['id']) != list_id or data.get('archived') is True):
            raise ValueError
        result = {'list_id': list_id, 'name': _text(data['name'])}
        for prefix in ('space', 'folder'):
            row = data.get(prefix)
            if not isinstance(row, dict) or prefix == 'folder' and 'space_id' not in result:
                continue
            try:
                identifier, name = str(row['id']), _text(row['name'])
                if not _ID.fullmatch(identifier):
                    raise ValueError
            except (KeyError, TypeError, ValueError, AttributeError):
                # Hierarchy metadata differs between folderless and legacy lists.
                # It is display-only; the exact list id remains the authority.
                continue
            result[prefix + '_id'], result[prefix + '_name'] = identifier, name
        return configured_list(result, origin=origin)
    except (BrokerError, KeyError, TypeError, ValueError, AttributeError):
        raise BrokerError('integration_response_invalid', 503) from None


def _collection(proxy, account, user, endpoint, key, *, active_only=False):
    parameters = (('archived', 'false', 'query'),) if active_only else ()
    data = _response(proxy, account, user, endpoint, 'GET', parameters=parameters)
    rows = data.get(key)
    if not isinstance(rows, list):
        raise BrokerError('integration_response_invalid', 503)
    return rows


def discover_lists(proxy, account, user, query=''):
    """Enumerate a bounded account-owned ClickUp hierarchy for owner selection."""
    if not isinstance(query, str) or len(query) > 200:
        raise BrokerError('invalid_change', 400)
    needle = ' '.join(query.split()).casefold()
    found, truncated, requests = [], False, 0

    def fetch(endpoint, key, *, active_only=False):
        nonlocal requests, truncated
        if requests >= MAX_DISCOVERY_REQUESTS:
            truncated = True
            return None
        requests += 1
        return _collection(proxy, account, user, endpoint, key, active_only=active_only)

    def add(row, workspace, space, folder=None):
        nonlocal truncated
        if len(found) >= MAX_DISCOVERED_LISTS:
            truncated = True
            return
        try:
            item = configured_list({
                'list_id': str(row['id']), 'name': row['name'],
                'workspace_id': str(workspace['id']), 'workspace_name': workspace['name'],
                'space_id': str(space['id']), 'space_name': space['name'],
                **({} if folder is None else {
                    'folder_id': str(folder['id']), 'folder_name': folder['name']}),
            }, origin='owner')
            if row.get('archived') is True:
                return
            haystack = ' '.join(str(item.get(key, '')) for key in
                                ('name', 'workspace_name', 'space_name', 'folder_name')).casefold()
            if not needle or needle in haystack:
                found.append(item)
        except (BrokerError, KeyError, TypeError, ValueError, AttributeError):
            raise BrokerError('integration_response_invalid', 503) from None

    workspaces = fetch('https://api.clickup.com/api/v2/team', 'teams')
    if len(workspaces) > 20:
        workspaces, truncated = workspaces[:20], True
    for workspace in workspaces:
        try:
            workspace_id = str(workspace['id'])
            if not _ID.fullmatch(workspace_id):
                raise ValueError
            _text(workspace['name'])
        except (KeyError, TypeError, ValueError, AttributeError):
            raise BrokerError('integration_response_invalid', 503) from None
        spaces = fetch(f'https://api.clickup.com/api/v2/team/{workspace_id}/space', 'spaces', active_only=True)
        if spaces is None:
            break
        if len(spaces) > 50:
            spaces, truncated = spaces[:50], True
        for space in spaces:
            try:
                space_id = str(space['id'])
                if not _ID.fullmatch(space_id):
                    raise ValueError
                _text(space['name'])
            except (KeyError, TypeError, ValueError, AttributeError):
                raise BrokerError('integration_response_invalid', 503) from None
            folderless = fetch(f'https://api.clickup.com/api/v2/space/{space_id}/list', 'lists', active_only=True)
            if folderless is None:
                break
            for row in folderless:
                add(row, workspace, space)
            folders = fetch(f'https://api.clickup.com/api/v2/space/{space_id}/folder', 'folders', active_only=True)
            if folders is None:
                break
            if len(folders) > 100:
                folders, truncated = folders[:100], True
            for folder in folders:
                try:
                    folder_id = str(folder['id'])
                    if not _ID.fullmatch(folder_id):
                        raise ValueError
                    _text(folder['name'])
                except (KeyError, TypeError, ValueError, AttributeError):
                    raise BrokerError('integration_response_invalid', 503) from None
                rows = fetch(f'https://api.clickup.com/api/v2/folder/{folder_id}/list', 'lists', active_only=True)
                if rows is None:
                    break
                for row in rows:
                    add(row, workspace, space, folder)
                if len(found) >= MAX_DISCOVERED_LISTS:
                    truncated = True
                    break
            if requests >= MAX_DISCOVERY_REQUESTS or len(found) >= MAX_DISCOVERED_LISTS:
                truncated = True
                break
        if requests >= MAX_DISCOVERY_REQUESTS or len(found) >= MAX_DISCOVERED_LISTS:
            truncated = True
            break
    found.sort(key=lambda item: tuple(item.get(key, '').casefold() for key in
                                     ('workspace_name', 'space_name', 'folder_name', 'name')))
    return {'lists': found[:MAX_DISCOVERED_LISTS], 'truncated': truncated or len(found) > MAX_DISCOVERED_LISTS}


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
