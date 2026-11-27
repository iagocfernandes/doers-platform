"""Bounded Notion item operations for the Office/Hermes confirmation flow.

Public contract: ``read_source`` discovers a data source schema. ``validate``,
``destination``, ``confirmation_text`` and ``execute`` mirror
``clickup_office``. Callers own account/profile authorization, confirmation and
idempotency.

Assumptions: Notion API 2025-09-03; pages have an explicit data-source parent;
writes use explicitly named ``title`` and ``status`` properties; status options
must already exist. This module never changes a schema or creates an option.
"""
import json
import re
from uuid import UUID

from backend.operations import BrokerError


CREATE = 'notion_create_item'
UPDATE = 'notion_update_item_status'
TITLE = 'Alterar item no Notion'
DESCRIPTION = 'Confira a conta, a base, a fonte de dados, o item e a alteração antes de confirmar.'
NOTION_VERSION = '2025-09-03'
MAX_DISCOVERED_SOURCES = 8

_UUID = re.compile(r'(?:[0-9A-Fa-f]{32}|[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12})\Z')
_COMMON = {
    'database_id': {'type': 'string', 'format': 'uuid'},
    'data_source_id': {'type': 'string', 'format': 'uuid'},
    'title_property': {'type': 'string', 'minLength': 1, 'maxLength': 200},
    'status_property': {'type': 'string', 'minLength': 1, 'maxLength': 200},
    'status': {'type': 'string', 'minLength': 1, 'maxLength': 100},
}
READ_SOURCE_PARAMETERS = {'type': 'object', 'additionalProperties': False, 'required': ['data_source_id'],
                          'properties': {'data_source_id': _COMMON['data_source_id']}}
CREATE_PARAMETERS = {
    'type': 'object', 'additionalProperties': False,
    'required': ['database_id', 'data_source_id', 'title_property', 'status_property', 'title', 'status'],
    'properties': {**_COMMON, 'title': {'type': 'string', 'minLength': 1, 'maxLength': 2000}},
}
UPDATE_PARAMETERS = {
    'type': 'object', 'additionalProperties': False,
    'required': ['database_id', 'data_source_id', 'page_id', 'title_property', 'status_property', 'status'],
    'properties': {**_COMMON, 'page_id': {'type': 'string', 'format': 'uuid'}},
}


def _id(value):
    if not isinstance(value, str) or not _UUID.fullmatch(value):
        raise ValueError
    return str(UUID(value))


def _text(value, limit):
    if not isinstance(value, str) or any(ord(character) < 32 for character in value):
        raise ValueError
    value = ' '.join(value.split())
    if not 1 <= len(value) <= limit:
        raise ValueError
    return value


def validate(name, args):
    """Validate and normalize the stable write payload used for idempotency."""
    try:
        expected = (set(CREATE_PARAMETERS['required']) if name == CREATE else
                    set(UPDATE_PARAMETERS['required']) if name == UPDATE else None)
        if expected is None or not isinstance(args, dict) or set(args) != expected:
            raise ValueError
        values = {
            'database_id': _id(args['database_id']), 'data_source_id': _id(args['data_source_id']),
            'title_property': _text(args['title_property'], 200),
            'status_property': _text(args['status_property'], 200), 'status': _text(args['status'], 100),
        }
        if values['title_property'] == values['status_property']:
            raise ValueError
        if name == CREATE:
            values['title'] = _text(args['title'], 2000)
        else:
            values['page_id'] = _id(args['page_id'])
        return values
    except (KeyError, TypeError, ValueError, AttributeError):
        raise BrokerError('invalid_change', 400) from None


def _parameters():
    return [{'name': 'Notion-Version', 'value': NOTION_VERSION, 'type': 'header'}]


def _response(proxy, account, user, endpoint, method, *, body=None, statuses=(200,)):
    request = {'connected_account_id': account, 'user_id': user, 'endpoint': endpoint, 'method': method,
               'parameters': _parameters()}
    if body is not None:
        request['body'] = body
    response = proxy('POST', '/tools/execute/proxy', request)
    if not isinstance(response, dict) or type(response.get('status')) is not int:
        raise BrokerError('integration_response_invalid', 503)
    if response['status'] in (401, 403):
        raise BrokerError('integration_authorization_required', 409)
    if response['status'] in (400, 404, 409, 422):
        raise BrokerError('notion_item_rejected', 400)
    if response['status'] not in statuses or not isinstance(response.get('data'), dict):
        raise BrokerError('integration_response_invalid', 503)
    return response['data']


def _rich_text(items, limit):
    if not isinstance(items, list) or not 1 <= len(items) <= 100:
        raise ValueError
    parts = []
    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get('plain_text'), str):
            raise ValueError
        parts.append(item['plain_text'])
    value = ''.join(parts)
    if not value or len(value) > limit or any(ord(character) < 32 for character in value):
        raise ValueError
    return value


def _source_projection(data):
    """Validate provider data and project only the schema fields Steve needs."""
    try:
        parent, properties = data['parent'], data['properties']
        source_id, database_id = _id(data['id']), _id(parent.get('database_id'))
        if (data.get('object') != 'data_source' or not isinstance(parent, dict) or
                parent.get('type') != 'database_id' or not isinstance(properties, dict) or
                not 1 <= len(properties) <= 200):
            raise ValueError
        for flag in ('in_trash', 'archived'):
            if flag in data and type(data[flag]) is not bool:
                raise ValueError
            if data.get(flag) is True:
                raise BrokerError('notion_destination_mismatch', 409)
        source_name = _rich_text(data['title'], 240)
        titles, statuses = [], []
        for key, prop in properties.items():
            if (not isinstance(key, str) or not isinstance(prop, dict) or prop.get('name') != key or
                    prop.get('type') not in ('title', 'status')):
                continue
            if prop['type'] == 'title':
                if not isinstance(prop.get('title'), dict):
                    raise ValueError
                titles.append(key)
                continue
            options = prop.get('status', {}).get('options')
            if not isinstance(options, list) or len(options) > 100:
                raise ValueError
            if not options:
                raise BrokerError('notion_source_incompatible', 409)
            names = [_text(option['name'], 100) for option in options if isinstance(option, dict)]
            if len(names) != len(options) or len(set(names)) != len(names):
                raise ValueError
            statuses.append({'name': key, 'options': names})
        if len(titles) != 1 or not statuses:
            raise BrokerError('notion_source_incompatible', 409)
        return {'id': source_id, 'database_id': database_id, 'name': source_name,
                'title_properties': titles, 'status_properties': statuses}
    except BrokerError:
        raise
    except (KeyError, TypeError, ValueError, AttributeError):
        raise BrokerError('integration_response_invalid', 503) from None


def read_source(proxy, account, user, args):
    """Read a selected data source and return its bounded title/status schema."""
    try:
        if not isinstance(args, dict) or set(args) != {'data_source_id'}:
            raise ValueError
        source_id = _id(args['data_source_id'])
    except (KeyError, TypeError, ValueError):
        raise BrokerError('invalid_change', 400) from None
    data = _response(proxy, account, user, f'https://api.notion.com/v1/data_sources/{source_id}', 'GET')
    projected = _source_projection(data)
    if projected['id'] != source_id:
        raise BrokerError('notion_destination_mismatch', 409)
    return projected


def configured_source(value, *, origin):
    """Project one verified source into the bounded configuration contract."""
    try:
        if not isinstance(value, dict) or set(value) != {
                'id', 'database_id', 'name', 'title_properties', 'status_properties'}:
            raise ValueError
        titles, statuses = value['title_properties'], value['status_properties']
        if not isinstance(titles, list) or len(titles) != 1 or titles != [_text(titles[0], 200)]:
            raise ValueError
        if not isinstance(statuses, list) or not 1 <= len(statuses) <= 200:
            raise ValueError
        projected_statuses = []
        for item in statuses:
            if not isinstance(item, dict) or set(item) != {'name', 'options'}:
                raise ValueError
            name, options = _text(item['name'], 200), item['options']
            if (not isinstance(options, list) or not 1 <= len(options) <= 100 or
                    len(set(options)) != len(options)):
                raise ValueError
            projected_statuses.append({'name': name, 'options': [_text(option, 100) for option in options]})
        if origin not in ('binding', 'owner'):
            raise ValueError
        return {'source_id': _id(value['id']), 'database_id': _id(value['database_id']),
                'name': _text(value['name'], 240), 'title_property': titles[0],
                'status_properties': projected_statuses, 'origin': origin}
    except (KeyError, IndexError, TypeError, ValueError, AttributeError):
        raise BrokerError('integration_response_invalid', 503) from None


def checked_configured_source(value):
    """Revalidate a stored/public destination without accepting provider extras."""
    try:
        if not isinstance(value, dict) or set(value) != {
                'source_id', 'database_id', 'name', 'title_property', 'status_properties', 'origin'}:
            raise ValueError
        source = {'id': value['source_id'], 'database_id': value['database_id'], 'name': value['name'],
                  'title_properties': [value['title_property']], 'status_properties': value['status_properties']}
        return configured_source(source, origin=value['origin'])
    except BrokerError:
        raise
    except (KeyError, TypeError, ValueError, AttributeError):
        raise BrokerError('integration_response_invalid', 503) from None


def discover_sources(proxy, account, user, query=''):
    """Search real Notion data sources and verify at most eight writable schemas."""
    try:
        query = '' if query is None else _text(query, 200) if query else ''
    except (TypeError, ValueError, AttributeError):
        raise BrokerError('invalid_change', 400) from None
    body = {'page_size': 20, 'filter': {'property': 'object', 'value': 'data_source'},
            'sort': {'direction': 'descending', 'timestamp': 'last_edited_time'}}
    if query:
        body['query'] = query
    data = _response(proxy, account, user, 'https://api.notion.com/v1/search', 'POST', body=body)
    try:
        rows = data['results']
        if not isinstance(rows, list) or len(rows) > 20 or type(data.get('has_more', False)) is not bool:
            raise ValueError
        identifiers = []
        for row in rows:
            if not isinstance(row, dict) or row.get('object') != 'data_source':
                raise ValueError
            identifier = _id(row['id'])
            if identifier not in identifiers:
                identifiers.append(identifier)
        selected = identifiers[:MAX_DISCOVERED_SOURCES]
    except (KeyError, TypeError, ValueError, AttributeError):
        raise BrokerError('integration_response_invalid', 503) from None
    sources = []
    for identifier in selected:
        try:
            sources.append(configured_source(
                read_source(proxy, account, user, {'data_source_id': identifier}), origin='owner'))
        except BrokerError as exc:
            if exc.code != 'notion_source_incompatible':
                raise
    return {'sources': sources, 'truncated': data.get('has_more', False) or len(identifiers) > len(selected)}


def _data_source(proxy, account, user, values):
    source = read_source(proxy, account, user, {'data_source_id': values['data_source_id']})
    if source['database_id'] != values['database_id']:
        raise BrokerError('notion_destination_mismatch', 409)
    matching_status = [item for item in source['status_properties'] if item['name'] == values['status_property']]
    if (source['title_properties'] != [values['title_property']] or len(matching_status) != 1 or
            values['status'] not in matching_status[0]['options']):
        raise BrokerError('notion_destination_mismatch', 409)
    return {'database_id': values['database_id'], 'data_source_id': values['data_source_id'],
            'data_source_title': source['name'], 'title_property': values['title_property'],
            'status_property': values['status_property'], 'status': values['status']}


def _page(proxy, account, user, values, page_id, *, expected_title=None, expected_status=None):
    data = _response(proxy, account, user, f'https://api.notion.com/v1/pages/{page_id}', 'GET')
    try:
        parent, properties = data['parent'], data['properties']
        if (data.get('object') != 'page' or _id(data['id']) != page_id or
                not isinstance(parent, dict) or parent.get('type') != 'data_source_id' or
                _id(parent.get('data_source_id')) != values['data_source_id'] or
                _id(parent.get('database_id')) != values['database_id'] or
                not isinstance(properties, dict) or not 1 <= len(properties) <= 200):
            raise ValueError
        for flag in ('in_trash', 'archived'):
            if flag in data and (type(data[flag]) is not bool or data[flag]):
                raise ValueError
        title, status = properties[values['title_property']], properties[values['status_property']]
        if (not isinstance(title, dict) or not isinstance(status, dict) or
                title.get('type') != 'title' or status.get('type') != 'status'):
            raise ValueError
        title_value = _rich_text(title['title'], 2000)
        status_value = _text(status['status']['name'], 100)
        if ((expected_title is not None and title_value != expected_title) or
                (expected_status is not None and status_value != expected_status)):
            raise ValueError
        return {'id': page_id, 'title': title_value, 'status': status_value,
                'url': f"https://www.notion.so/{page_id.replace('-', '')}",
                'database_id': values['database_id'], 'data_source_id': values['data_source_id']}
    except (KeyError, TypeError, ValueError, AttributeError):
        raise BrokerError('notion_destination_mismatch', 409) from None


def destination(proxy, account, user, name, args):
    """Read and freeze the explicit Notion destination used in the preview."""
    values = validate(name, args)
    target = _data_source(proxy, account, user, values)
    if name == UPDATE:
        item = _page(proxy, account, user, values, values['page_id'])
        target.update(page_id=item['id'], page_title=item['title'], current_status=item['status'])
    sender = json.dumps(target, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    if len(sender) > 1500:
        raise BrokerError('integration_response_invalid', 503)
    return sender


def confirmation_text(sender, ref, name, args):
    values = validate(name, args)
    try:
        target = json.loads(sender)
        if not isinstance(target, dict) or not isinstance(ref, str):
            raise ValueError
        for key in ('database_id', 'data_source_id', 'title_property', 'status_property', 'status'):
            if target.get(key) != values[key]:
                raise ValueError
        if name == UPDATE and target.get('page_id') != values['page_id']:
            raise ValueError
    except (TypeError, ValueError, json.JSONDecodeError):
        raise BrokerError('invalid_change', 400) from None
    change = {'status': values['status']}
    if name == CREATE:
        change['title'] = values['title']
    text = TITLE + '\nConta ' + ref[:16] + '\n' + json.dumps({
        'operação': 'Criar' if name == CREATE else 'Editar status',
        'destino': target, 'alteração': change,
    }, ensure_ascii=False, indent=2)
    if len(text) > 3000:
        raise BrokerError('invalid_change', 400)
    return text


def execute(proxy, account, user, name, args):
    """Execute one confirmed write and prove its result with a fresh page GET."""
    values = validate(name, args)
    _data_source(proxy, account, user, values)  # Re-check schema/options immediately before writing.
    if name == UPDATE:
        _page(proxy, account, user, values, values['page_id'])
    try:
        if name == CREATE:
            receipt = _response(proxy, account, user, 'https://api.notion.com/v1/pages', 'POST', body={
                'parent': {'type': 'data_source_id', 'data_source_id': values['data_source_id']},
                'properties': {
                    values['title_property']: {'title': [
                        {'type': 'text', 'text': {'content': values['title']}},
                    ]},
                    values['status_property']: {'status': {'name': values['status']}},
                },
            }, statuses=(200, 201))
            page_id = _id(receipt['id'])
            if receipt.get('object') != 'page':
                raise ValueError
            title = values['title']
        else:
            page_id, title = values['page_id'], None
            receipt = _response(proxy, account, user, f'https://api.notion.com/v1/pages/{page_id}', 'PATCH',
                                body={'properties': {
                                    values['status_property']: {'status': {'name': values['status']}},
                                }})
            if receipt.get('object') != 'page' or _id(receipt['id']) != page_id:
                raise ValueError
        return _page(proxy, account, user, values, page_id,
                     expected_title=title, expected_status=values['status'])
    except (BrokerError, KeyError, TypeError, ValueError, AttributeError):
        # After POST/PATCH starts, a provider error cannot prove that no write occurred.
        raise BrokerError('integration_execution_uncertain', 409) from None
