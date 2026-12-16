"""Read-only destination catalog for the profile's authorized Composio account."""
import hashlib
import json
import re
import time
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

from backend.operations import BrokerError
from backend.tool_providers.destination import ASSIGNEE_PATTERNS, DESTINATION_PATTERNS, FIELDS, UUID_PATTERN, field_name
from backend.tool_providers.task_fields import clickup_members, clickup_statuses

DISCOVER_OPERATION = 'composio_tool_discover'
PAGE_SIZE = 25
SELECTION_TTL = 900
MAX_SELECTIONS = 4096
CLICKUP = 'https://api.clickup.com/api/v2'
GRAPH = 'https://graph.microsoft.com'
SCOPE_FIELDS = {
    'notion': ({'destination_id': UUID_PATTERN},),
    'clickup': tuple(dict.fromkeys(keys, DESTINATION_PATTERNS['clickup']) for keys in (
        ('workspace_id',), ('workspace_id', 'space_id'), ('workspace_id', 'space_id', 'folder_id'),
    )),
    'slack': (),
    'microsoft_teams': ({'team_id': UUID_PATTERN},),
}


def _matches(value, pattern):
    return isinstance(value, str) and re.fullmatch(pattern, value) is not None


def validate_discovery(provider, scope, cursor):
    if not isinstance(scope, dict) or provider not in SCOPE_FIELDS:
        raise ValueError('scope')
    shapes = SCOPE_FIELDS[provider]
    if provider in ASSIGNEE_PATTERNS:
        destination = {'destination_id': DESTINATION_PATTERNS[provider]}
        shapes += (destination, destination | {'resource': 'assignees'})
    if scope and not any(scope.keys() == shape.keys() and all(_matches(scope[key], pattern)
                        for key, pattern in shape.items()) for shape in shapes):
        raise ValueError('scope')
    if cursor is not None and not _matches(cursor, UUID_PATTERN):
        raise ValueError('cursor')


def _response_error():
    return BrokerError('integration_response_invalid', 503)


def _rows(result, key):
    rows = result[key]
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise _response_error()
    return rows


def _label(value):
    if not isinstance(value, str):
        return ''
    return ' '.join(''.join(char for char in value if char.isprintable() or char.isspace()).split())[:160]


def _item(identifier, label, pattern, **details):
    if not _matches(identifier, pattern) or not isinstance(label, str):
        raise _response_error()
    return dict(id=identifier, label=_label(label) or identifier, **details)


def _parameter(name, value):
    return {'type': 'query', 'name': name, 'value': str(value)}


def _notion(call, scope, cursor):
    from backend.tool_providers.composio import NOTION_HEADER

    base = 'https://api.notion.com/v1'
    if scope:
        source = scope['destination_id']
        result = call('GET', base + '/data_sources/' + source, parameters=NOTION_HEADER)
        if result['id'] != source or not isinstance(result['properties'], dict):
            raise _response_error()
        if result.get('archived') or result.get('in_trash'):
            raise BrokerError('tool_destination_denied', 409)
        if scope.get('resource') == 'assignees':
            parameters = [*NOTION_HEADER, _parameter('page_size', PAGE_SIZE)]
            if cursor:
                parameters.append(_parameter('start_cursor', cursor))
            users = call('GET', base + '/users', parameters=parameters)
            people = [_item(user['id'], user.get('name') or user['id'], UUID_PATTERN)
                      for user in _rows(users, 'results') if user.get('type') == 'person']
            return people, users['next_cursor'] if users['has_more'] else None
        items = []
        for name, prop in result['properties'].items():
            if not field_name(name) or prop['type'] not in FIELDS.values():
                continue
            kind = prop['type']
            item = dict(id=name, label=name, type=kind)
            if kind == 'status':
                item['options'] = [dict(id=option['id'], label=option['name'])
                                   for option in _rows(prop[kind], 'options')
                                   if _matches(option.get('id'), r'[A-Za-z0-9_%:-]{1,120}')
                                   and field_name(option.get('name'))]
            items.append(item)
        return sorted(items, key=lambda item: item['label'].casefold()), None
    body = {'filter': {'property': 'object', 'value': 'data_source'}, 'page_size': PAGE_SIZE}
    if cursor:
        body['start_cursor'] = cursor
    result = call('POST', base + '/search', parameters=NOTION_HEADER, body=body)
    items = [_item(row['id'], ''.join(part['plain_text'] for part in _rows(row, 'title')), UUID_PATTERN)
             for row in _rows(result, 'results') if row['object'] == 'data_source'
             and not row.get('archived') and not row.get('in_trash')]
    next_page = result['next_cursor'] if result['has_more'] else None
    if cursor is None:
        try:
            identity = call('GET', base + '/users/me', parameters=NOTION_HEADER)
            bot = identity.get('bot')
            if identity.get('type') == 'bot' and isinstance(bot, dict):
                label = _label(bot.get('workspace_name')) or _label(identity.get('name'))
                if label:
                    return items, next_page, label
        except BrokerError:
            # Display metadata is optional even when the connection can read sources.
            pass
    return items, next_page


def _clickup_groups(call, scope):
    def get(path, collection):
        rows = _rows(call('GET', CLICKUP + path, parameters=[_parameter('archived', 'false')]
                          if collection != 'teams' else ()), collection)
        return [row for row in rows if not row.get('archived')]

    workspace, space, folder = (scope.get(key) for key in ('workspace_id', 'space_id', 'folder_id'))
    groups = []
    if not workspace:
        groups = [(get('/team', 'teams'), 'workspace')]
    else:
        spaces = get(f'/team/{workspace}/space', 'spaces')
        if not space:
            groups = [(spaces, 'space')]
        elif not any(str(row['id']) == space for row in spaces):
            raise BrokerError('tool_destination_denied', 409)
        else:
            folders = get(f'/space/{space}/folder', 'folders')
            if not folder:
                groups = [(folders, 'folder'), (get(f'/space/{space}/list', 'lists'), 'list')]
            elif not any(str(row['id']) == folder for row in folders):
                raise BrokerError('tool_destination_denied', 409)
            else:
                groups = [(get(f'/folder/{folder}/list', 'lists'), 'list')]
    return groups


def _clickup(call, scope, cursor):
    if destination := scope.get('destination_id'):
        result = call('GET', CLICKUP + '/list/' + destination)
        if str(result.get('id')) != destination or result.get('archived'):
            raise BrokerError('tool_destination_denied', 409)
        if scope.get('resource') != 'assignees':
            return [dict(id=name, label=name, type='status') for name in clickup_statuses(result)], None
        members = clickup_members(call, destination)
        members.sort(key=lambda member: (_label(member.get('username')).casefold(), str(member['id'])))
        offset = int(cursor or 0)
        end = offset + PAGE_SIZE
        items = [_item(str(member['id']), member.get('username') or str(member['id']), ASSIGNEE_PATTERNS['clickup'])
                 for member in members[offset:end]]
        return items, str(end) if len(members) > end else None
    items = [_item(str(row['id']), row['name'], DESTINATION_PATTERNS['clickup'], type=kind)
             for rows, kind in _clickup_groups(call, scope) for row in rows]
    items.sort(key=lambda item: (item['label'].casefold(), item['id'], item['type']))
    offset = int(cursor or 0)
    end = offset + PAGE_SIZE
    return items[offset:end], str(end) if len(items) > end else None


def _slack(call, scope, cursor):
    base = 'https://slack.com/api'
    identity = call('POST', base + '/auth.test')
    team = identity.get('team_id')
    if identity.get('ok') is not True or not _matches(team, r'T[A-Z0-9]{2,31}'):
        raise _response_error()
    query = dict(team_id=team, limit=PAGE_SIZE, exclude_archived='true', types='public_channel,private_channel')
    if cursor:
        query['cursor'] = cursor
    result = call('GET', base + '/conversations.list', parameters=[_parameter(k, v) for k, v in query.items()])
    if result.get('ok') is not True:
        raise _response_error()
    items = [_item(row['id'], '#' + row['name'], DESTINATION_PATTERNS['slack'], team_id=team)
             for row in _rows(result, 'channels') if not row.get('is_archived')]
    return items, result.get('response_metadata', {}).get('next_cursor') or None, _label(identity.get('team')) or team


def _teams(call, scope, cursor):
    team = scope.get('team_id')
    path = f'/v1.0/teams/{team}/channels' if team else '/v1.0/me/joinedTeams'
    pattern = DESTINATION_PATTERNS['microsoft_teams'] if team else UUID_PATTERN
    params = parse_qs(cursor, strict_parsing=True) if cursor else {}
    if team and not cursor:
        params = {'$select': ['id,displayName']}
    result = call('GET', GRAPH + path, parameters=[_parameter(k, v[0]) for k, v in params.items()])
    items = [_item(row['id'], row['displayName'], pattern) for row in _rows(result, 'value')
             if not row.get('isArchived') and _matches(row['id'], pattern)]
    link = result.get('@odata.nextLink')
    if link is None:
        return items, None
    next_url = urlsplit(link)
    paging = parse_qs(next_url.query, strict_parsing=True)
    if (next_url.scheme != 'https' or next_url.netloc != 'graph.microsoft.com' or next_url.path != path
            or next_url.fragment or set(paging) - {'$select', '$skiptoken', '$skip', '$top'}
            or not {'$skiptoken', '$skip'}.intersection(paging)
            or any(len(values) != 1 for values in paging.values())):
        raise _response_error()
    return items, next_url.query


CATALOGS = {'notion': _notion, 'clickup': _clickup, 'slack': _slack, 'microsoft_teams': _teams}


def _selection_identity(actor, account, provider, destination, team):
    return hashlib.sha256(json.dumps([actor, account, provider, destination, team]).encode()).hexdigest()


def _destination_items(provider, scope, items):
    if ('destination_id' in scope or provider == 'microsoft_teams' and not scope):
        return []
    if provider == 'clickup':
        return [item for item in items if item['type'] == 'list']
    return items


def require_selection(store, call, actor, account, provider, config, token):
    identity = _selection_identity(actor, account, provider, config['destination_id'], config.get('team_id'))
    row = store.db.execute('''SELECT upstream FROM composio_catalog_cursors
        WHERE id=? AND scope=? AND query=? AND expires>?''',
        (token, 'selections:' + store.scope_key, identity, time.time())).fetchone()
    if row is None:
        raise BrokerError('tool_destination_selection_expired', 409)
    if provider == 'clickup':
        try:
            groups = _clickup_groups(call, json.loads(row['upstream']))
            if not any(str(item['id']) == config['destination_id'] for rows, kind in groups
                       if kind == 'list' for item in rows):
                raise BrokerError('tool_destination_denied', 409)
        except (KeyError, TypeError, ValueError, AttributeError):
            raise _response_error() from None


def discover(store, call, actor, account, provider, scope, cursor):
    # Keep upstream pagination opaque and bind it to this exact connection and parent.
    namespace = 'destinations:' + store.scope_key
    query = hashlib.sha256(json.dumps([actor, account, provider, scope], sort_keys=True).encode()).hexdigest()
    now = time.time()
    db = store.db
    upstream = None
    if cursor:
        row = db.execute('''SELECT upstream FROM composio_catalog_cursors
            WHERE id=? AND scope=? AND query=? AND expires>?''', (cursor, namespace, query, now)).fetchone()
        if row is None:
            raise BrokerError('tool_destination_cursor_expired', 409)
        upstream = row['upstream']
    try:
        items, next_page, *account_label = CATALOGS[provider](call, scope, upstream)
        if next_page is not None and (not isinstance(next_page, str) or not 1 <= len(next_page) <= 8192
                                      or not next_page.isprintable() or next_page == upstream):
            raise _response_error()
    except (KeyError, TypeError, ValueError, AttributeError):
        raise _response_error() from None

    next_cursor = None
    if next_page is not None:
        next_cursor = str(uuid4())
        db.execute('DELETE FROM composio_catalog_cursors WHERE scope=? AND expires<=?', (namespace, now))
        db.execute('INSERT INTO composio_catalog_cursors VALUES(?,?,?,?,?)',
                   (next_cursor, namespace, query, next_page, now + 600))
        db.execute('''DELETE FROM composio_catalog_cursors WHERE id IN
            (SELECT id FROM composio_catalog_cursors WHERE scope=? ORDER BY expires DESC LIMIT -1 OFFSET 128)''',
                   (namespace,))
    selectable = _destination_items(provider, scope, items)
    if selectable:
        selection_namespace = 'selections:' + store.scope_key
        db.execute('DELETE FROM composio_catalog_cursors WHERE scope=? AND expires<=?', (selection_namespace, now))
        for item in selectable:
            item['selection_token'] = token = str(uuid4())
            identity = _selection_identity(actor, account, provider, item['id'], scope.get('team_id', item.get('team_id')))
            db.execute('INSERT INTO composio_catalog_cursors VALUES(?,?,?,?,?)',
                       (token, selection_namespace, identity, json.dumps(scope), now + SELECTION_TTL))
        db.execute('''DELETE FROM composio_catalog_cursors WHERE id IN
            (SELECT id FROM composio_catalog_cursors WHERE scope=? ORDER BY expires DESC LIMIT -1 OFFSET ?)''',
            (selection_namespace, MAX_SELECTIONS))
    return dict(items=items, next_cursor=next_cursor, **({'account_label': account_label[0]} if account_label else {}))
