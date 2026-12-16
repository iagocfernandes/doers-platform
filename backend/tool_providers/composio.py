"""Destination verification inside the existing profile-scoped Composio broker."""
from datetime import datetime, timezone
import hashlib
import json
import time
from urllib.parse import quote
from uuid import NAMESPACE_URL, uuid5

from backend.gmail_connected_read import _authorized_account
from backend.operations import BrokerError
from backend.tool_providers.external import EXECUTE
from backend.tool_providers.destination import CONNECTION, DESTINATION_PATTERNS, FIELDS, validate_destination
from backend.tool_providers.discovery import DISCOVER_OPERATION, discover, require_selection, validate_discovery

CONNECTION_OPERATION = 'composio_tool_connection'
VERIFY_OPERATION = 'composio_tool_verify'
PREPARE_OPERATION = 'composio_tool_verify_prepare'
STATUS_OPERATION = 'composio_tool_status'
OPERATIONS = frozenset((CONNECTION_OPERATION, PREPARE_OPERATION, VERIFY_OPERATION, EXECUTE, DISCOVER_OPERATION, STATUS_OPERATION))
AUTHORIZATION_ERRORS = frozenset(('integration_not_connected', 'integration_authorization_required',
                                  'integration_access_denied'))
PROBE_TEXT = 'Doers · verificação de leitura e escrita'
NOTION_HEADER = [{'type': 'header', 'name': 'Notion-Version', 'value': '2025-09-03'}]
DESTINATION_ERRORS = frozenset(('tool_destination_invalid', 'tool_destination_denied', 'tool_destination_not_found'))
SLACK_DENIALS = frozenset(('account_inactive', 'channel_not_found', 'is_archived', 'invalid_auth',
                           'missing_scope', 'no_permission', 'not_authed', 'not_in_channel',
                           'restricted_action', 'token_expired', 'token_revoked'))
STATUS_TTL = 120


def _timestamp(value):
    if not isinstance(value, str) or not 20 <= len(value) <= 40:
        raise ValueError('timestamp')
    moment = datetime.fromisoformat(value)
    if moment.utcoffset() is None:
        raise ValueError('timezone')
    return moment.astimezone(timezone.utc).isoformat()


def validate_request(operation, key, arguments):
    from backend.tenant_integration_broker import canonical_uuid

    provider = arguments.get('integration_id')
    if not isinstance(provider, str) or provider not in DESTINATION_PATTERNS:
        raise BrokerError('invalid_change', 400)
    if operation == DISCOVER_OPERATION:
        if key is not None or set(arguments) != {'integration_id', 'scope', 'cursor'}:
            raise BrokerError('invalid_change', 400)
        try:
            validate_discovery(provider, arguments['scope'], arguments['cursor'])
        except ValueError:
            raise BrokerError('invalid_change', 400) from None
        return
    if operation in (STATUS_OPERATION, CONNECTION_OPERATION):
        if key is not None or set(arguments) != {'integration_id', 'connection_ref', 'config', 'verified_at'}:
            raise BrokerError('invalid_change', 400)
        canonical_uuid(arguments['connection_ref'])
        try:
            validate_destination(provider, arguments['config'])
            _timestamp(arguments['verified_at'])
        except ValueError:
            raise BrokerError('invalid_change', 400) from None
        return
    if operation == EXECUTE:
        from backend.tool_providers.executor import InvalidOperation, OPERATIONS as AGENT_OPERATIONS, _arguments
        name, values = arguments.get('tool_name'), arguments.get('arguments')
        if (set(arguments) != {'integration_id', 'connection_ref', 'config', 'verified_at', 'tool_name', 'arguments'}
                or not isinstance(name, str) or name not in AGENT_OPERATIONS
                or not isinstance(values, dict) or 'idempotency_key' in values):
            raise BrokerError('invalid_change', 400)
        spec = AGENT_OPERATIONS[name]
        if (provider in ('notion', 'clickup')) != (spec.kind == 'tasks'):
            raise BrokerError('invalid_change', 400)
        if spec.mutation != (key is not None):
            raise BrokerError('invalid_change', 400)
        canonical_uuid(arguments['connection_ref'])
        try:
            validate_destination(provider, arguments['config'])
            _timestamp(arguments['verified_at'])
            return _arguments(spec, values | ({'idempotency_key': key} if spec.mutation else {}))
        except (InvalidOperation, ValueError):
            raise BrokerError('invalid_change', 400) from None
    if set(arguments) != {'integration_id', 'config', 'expected_updated_at', 'selection_token'}:
        raise BrokerError('invalid_change', 400)
    canonical_uuid(key)
    canonical_uuid(arguments['selection_token'])
    try:
        _timestamp(arguments['expected_updated_at'])
        validate_destination(provider, arguments['config'])
        if provider == 'slack' and 'team_id' not in arguments['config']:
            raise ValueError('workspace')
    except (TypeError, ValueError):
        raise BrokerError('invalid_change', 400) from None


def _connection_ref(store, provider, account):
    return str(uuid5(NAMESPACE_URL, f'doers-tool:{store.scope_key}:{provider}:{account}'))


def _proxy(store, account, method, endpoint, *, body=None, parameters=()):
    request = dict(connected_account_id=account, user_id=store.user_id, method=method, endpoint=endpoint)
    if body is not None:
        request['body'] = body
    if parameters:
        request['parameters'] = list(parameters)
    result = store._http('POST', '/tools/execute/proxy', request)
    status, data = result.get('status'), result.get('data')
    if status == 204:
        return {}
    slack_error = data.get('error') if endpoint.startswith('https://slack.com/api/') and isinstance(data, dict) and data.get('ok') is False else None
    if slack_error == 'invalid_cursor' and endpoint.endswith('/conversations.list'):
        raise BrokerError('tool_destination_cursor_expired', 409)
    if status == 429 or slack_error == 'ratelimited':
        raise BrokerError('tool_connection_rate_limited', 429)
    if status == 404:
        raise BrokerError('tool_destination_not_found', 409)
    if status in (401, 403) or isinstance(slack_error, str) and slack_error in SLACK_DENIALS:
        raise BrokerError('tool_destination_denied', 409)
    if status in (400, 405, 409, 422):
        raise BrokerError('tool_destination_rejected', 409)
    if (type(status) is not int or not 200 <= status < 300 or not isinstance(data, dict)
            or data.get('ok') is False):
        raise BrokerError('integration_response_invalid', 503)
    return data


def _require(condition):
    if not condition:
        raise BrokerError('tool_destination_invalid', 409)


def _notion_read(call, config):
    from backend.tool_providers.task_fields import check_mapping

    destination, fields = config['destination_id'], config['fields']
    source = call('GET', f'https://api.notion.com/v1/data_sources/{destination}', parameters=NOTION_HEADER)
    properties = source.get('properties')
    _require(source.get('id') == destination and isinstance(properties, dict)
             and not source.get('archived') and not source.get('in_trash'))
    for name, property_type in FIELDS.items():
        prop = properties.get(fields[name])
        _require(isinstance(prop, dict) and prop.get('type') == property_type)
    check_mapping(call, 'notion', config, properties[fields['status']], notion_headers=NOTION_HEADER)


def _notion_write(call, config):
    source = config['destination_id']
    fields = config['fields']
    properties = {fields['title']: {'title': [{'text': {'content': PROBE_TEXT}}]}}
    if assignee := config.get('assignee_id'):
        properties[fields['assignee']] = {'people': [{'id': assignee}]}
    status = config.get('status_map', {}).get('todo')
    if status:
        properties[fields['status']] = {'status': {'name': status}}
    created = call('POST', 'https://api.notion.com/v1/pages', parameters=NOTION_HEADER, body={
        'parent': {'type': 'data_source_id', 'data_source_id': source},
        'properties': properties,
    })
    parent = created.get('parent')
    _require(isinstance(parent, dict) and parent.get('data_source_id') == source
             and isinstance(created.get('id'), str) and CONNECTION.fullmatch(created['id']))
    values = created.get('properties', {})
    if assignee:
        _require(any(user.get('id') == assignee for user in values.get(fields['assignee'], {}).get('people', [])))
    if status:
        _require((values.get(fields['status'], {}).get('status') or {}).get('name') == status)


def _clickup_read(call, config):
    from backend.tool_providers.task_fields import check_mapping

    result = call('GET', f"https://api.clickup.com/api/v2/list/{config['destination_id']}")
    _require(str(result.get('id')) == config['destination_id'] and not result.get('archived'))
    check_mapping(call, 'clickup', config, result)


def _clickup_write(call, config):
    destination = config['destination_id']
    body = {'name': PROBE_TEXT}
    if assignee := config.get('assignee_id'):
        body['assignees'] = [int(assignee)]
    if status := config.get('status_map', {}).get('todo'):
        body['status'] = status
    created = call('POST', f'https://api.clickup.com/api/v2/list/{destination}/task', body=body)
    target = created.get('list')
    _require(isinstance(target, dict) and str(target.get('id')) == destination
             and isinstance(created.get('id'), str) and bool(created['id']))
    if assignee:
        _require(any(str(user.get('id')) == assignee for user in created.get('assignees', [])))
    if status:
        _require((created.get('status') or {}).get('status') == status)


def _slack_workspace(call, config):
    if 'team_id' in config:
        result = call('POST', 'https://slack.com/api/auth.test')
        _require(result.get('ok') is True and result.get('team_id') == config['team_id'])


def _slack_read(call, config):
    _slack_workspace(call, config)
    result = call('GET', 'https://slack.com/api/conversations.history', parameters=[
        {'type': 'query', 'name': 'channel', 'value': config['destination_id']},
        {'type': 'query', 'name': 'limit', 'value': '1'},
    ])
    _require(result.get('ok') is True and isinstance(result.get('messages'), list))


def _slack_status(call, config):
    _slack_workspace(call, config)
    result = call('GET', 'https://slack.com/api/conversations.info', parameters=[
        {'type': 'query', 'name': 'channel', 'value': config['destination_id']},
    ])
    channel = result.get('channel')
    _require(result.get('ok') is True and isinstance(channel, dict)
             and channel.get('id') == config['destination_id'] and not channel.get('is_archived')
             and not (channel.get('is_private') and channel.get('is_member') is False))


def _slack_write(call, config):
    destination = config['destination_id']
    result = call('POST', 'https://slack.com/api/chat.postMessage', body={'channel': destination, 'text': PROBE_TEXT})
    _require(result.get('ok') is True and result.get('channel') == destination
             and isinstance(result.get('ts'), str) and bool(result['ts']))


def _teams_channel(config):
    channel = quote(config['destination_id'], safe='')
    return f"https://graph.microsoft.com/v1.0/teams/{config['team_id']}/channels/{channel}"


def _teams_status(call, config):
    target = _teams_channel(config)
    channel = call('GET', target)
    _require(channel.get('id') == config['destination_id'] and not channel.get('isArchived'))


def _teams_read(call, config):
    _teams_status(call, config)
    messages = call('GET', _teams_channel(config) + '/messages', parameters=[{'type': 'query', 'name': '$top', 'value': '1'}])
    _require(isinstance(messages.get('value'), list))


def _teams_write(call, config):
    result = call('POST', _teams_channel(config) + '/messages', body={'body': {'content': PROBE_TEXT}})
    target = result.get('channelIdentity')
    _require(isinstance(target, dict) and target.get('teamId') == config['team_id']
             and target.get('channelId') == config['destination_id']
             and isinstance(result.get('id'), str) and bool(result['id']))


PROBES = {
    'notion': (_notion_read, _notion_write),
    'clickup': (_clickup_read, _clickup_write),
    'slack': (_slack_read, _slack_write),
    'microsoft_teams': (_teams_read, _teams_write),
}
STATUS_READS = {'notion': _notion_read, 'clickup': _clickup_read,
                'slack': _slack_status, 'microsoft_teams': _teams_status}


def request(store, operation, actor, key, arguments):
    values = validate_request(operation, key, arguments)
    if store is None:
        raise BrokerError('integration_setup_required', 503)
    provider = arguments['integration_id']
    with store._locked():
        scope = dict(zip(('organization_id', 'agent_id', 'profile_id'), store.scope))
        if operation != DISCOVER_OPERATION:
            _prepare_journal(store)
        try:
            account = _authorized_account(store, actor, provider)
        except BrokerError as error:
            if operation in (STATUS_OPERATION, CONNECTION_OPERATION, EXECUTE) and error.code in AUTHORIZATION_ERRORS:
                _invalidate_proof(store, actor, arguments)
                if operation != EXECUTE:
                    return dict(scope, authorized=False)
            raise
        reference = _connection_ref(store, provider, account)

        def call(method, endpoint, **kwargs):
            return _proxy(store, account, method, endpoint, **kwargs)

        if operation == DISCOVER_OPERATION:
            page = discover(store, call, actor, account, provider, arguments['scope'], arguments['cursor'])
            return dict(scope, **page)
        if operation in (STATUS_OPERATION, CONNECTION_OPERATION, EXECUTE):
            if reference != arguments['connection_ref']:
                _invalidate_proof(store, actor, arguments)
            if reference != arguments['connection_ref'] or not _has_verified_destination(store, actor, arguments):
                if operation == EXECUTE:
                    raise BrokerError('integration_authorization_required', 409)
                return dict(scope, authorized=False)
        if operation == STATUS_OPERATION:
            return dict(scope, authorized=_status(store, call, actor, arguments))
        if operation == CONNECTION_OPERATION:
            return dict(scope, authorized=True)
        if operation == EXECUTE:
            return dict(scope, result=_execute(store, actor, key, arguments, account, reference, values))
        proof = _verify(store, call, actor, key, arguments, account, reference, prepare=operation == PREPARE_OPERATION)
        return dict(scope, connection_ref=reference, verified_at=proof)


def _verify(store, call, actor, key, arguments, account, reference, *, prepare):
    write_id = (store.scope_key, actor, key)
    config = arguments['config']
    provider = arguments['integration_id']
    digest = _destination_digest([{k: v for k, v in arguments.items() if k != 'selection_token'}, reference])

    def replay():
        row = store.db.execute('''SELECT digest, verified_at FROM composio_tool_verifications
            WHERE scope=? AND actor=? AND key=?''', write_id).fetchone()
        if row is None:
            return None
        if row['digest'] != digest:
            raise BrokerError('idempotency_conflict', 409)
        if row['verified_at'] is None:
            raise BrokerError('tool_verification_uncertain', 409)
        return row['verified_at']

    if (previous := replay()) is not None:
        return previous

    read, write = PROBES[provider]
    now = time.time()
    if prepare:
        require_selection(store, call, actor, account, provider, config, arguments['selection_token'])
        read(call, config)
        store.db.execute('DELETE FROM composio_tool_preparations WHERE scope=? AND expires<=?', (store.scope_key, now))
        store.db.execute('INSERT OR REPLACE INTO composio_tool_preparations VALUES(?,?,?,?,?,?)',
                         (*write_id, digest, arguments['selection_token'], now + 90))
        return None
    check = store.db.execute('''SELECT 1 FROM composio_tool_preparations
        WHERE scope=? AND actor=? AND key=? AND digest=? AND token=? AND expires>?''',
        (*write_id, digest, arguments['selection_token'], now)).fetchone()
    if check is None:
        raise BrokerError('tool_destination_selection_expired', 409)
    # Reserve durably before a side effect. Lost or ambiguous replies cannot repeat the write.
    reserved = store.db.execute('INSERT OR IGNORE INTO composio_tool_verifications VALUES(?,?,?,?,NULL)',
                                (*write_id, digest))
    if reserved.rowcount != 1:
        return replay()
    try:
        write(call, config)
    except BrokerError as error:
        if error.code in ('tool_destination_denied', 'tool_destination_not_found', 'tool_destination_rejected',
                          'tool_connection_rate_limited'):
            store.db.execute('DELETE FROM composio_tool_verifications WHERE scope=? AND actor=? AND key=?', write_id)
            if error.code in ('tool_destination_denied', 'tool_destination_not_found'):
                _invalidate_destination(store, actor, reference, config)
            raise BrokerError('tool_verification_write_denied', 409) from None
        raise BrokerError('tool_verification_uncertain', 409) from None
    verified_at = datetime.now(timezone.utc).isoformat()
    store.db.execute('BEGIN IMMEDIATE')
    try:
        store.db.execute('UPDATE composio_tool_verifications SET verified_at=? WHERE scope=? AND actor=? AND key=?',
                         (verified_at, *write_id))
        store.db.execute('INSERT OR IGNORE INTO composio_tool_proofs VALUES(?,?,?,?,?)',
                         (store.scope_key, actor, reference, _destination_digest(config), verified_at))
        store.db.execute('DELETE FROM composio_tool_preparations WHERE scope=? AND actor=? AND key=?', write_id)
        store.db.execute('COMMIT')
    except Exception:
        store.db.execute('ROLLBACK')
        raise
    return verified_at


def _destination_digest(config):
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()


def _prepare_journal(store):
    store.db.executescript('''
        CREATE TABLE IF NOT EXISTS composio_tool_verifications (
          scope TEXT NOT NULL, actor TEXT NOT NULL, key TEXT NOT NULL, digest TEXT NOT NULL,
          verified_at TEXT, PRIMARY KEY(scope, actor, key));
        CREATE TABLE IF NOT EXISTS composio_tool_destinations (
          scope TEXT NOT NULL, actor TEXT NOT NULL, reference TEXT NOT NULL, destination TEXT NOT NULL,
          PRIMARY KEY(scope, actor, reference, destination));
        CREATE TABLE IF NOT EXISTS composio_tool_proofs (
          scope TEXT NOT NULL, actor TEXT NOT NULL, reference TEXT NOT NULL, destination TEXT NOT NULL, verified_at TEXT NOT NULL,
          PRIMARY KEY(scope, actor, reference, destination, verified_at));
        CREATE TABLE IF NOT EXISTS composio_tool_preparations (
          scope TEXT NOT NULL, actor TEXT NOT NULL, key TEXT NOT NULL, digest TEXT NOT NULL, token TEXT NOT NULL,
          expires REAL NOT NULL, PRIMARY KEY(scope, actor, key));
        CREATE TABLE IF NOT EXISTS composio_tool_status (
          scope TEXT NOT NULL, actor TEXT NOT NULL, reference TEXT NOT NULL, destination TEXT NOT NULL,
          error TEXT, expires REAL NOT NULL, PRIMARY KEY(scope, actor, reference, destination));
        CREATE TABLE IF NOT EXISTS composio_tool_commands (
          scope TEXT NOT NULL, actor TEXT NOT NULL, key TEXT NOT NULL, digest TEXT NOT NULL,
          response TEXT, PRIMARY KEY(scope, actor, key));
    ''')


def _proof_scope(store, actor, reference, config):
    return (store.scope_key, actor, reference, _destination_digest(config))


def _has_verified_destination(store, actor, arguments):
    scope = _proof_scope(store, actor, arguments['connection_ref'], arguments['config'])
    # Older receipts predate the fingerprint of the exact proof timestamp.
    return store.db.execute('''SELECT 1 FROM composio_tool_proofs
        WHERE scope=? AND actor=? AND reference=? AND destination=? AND verified_at=?
        UNION ALL SELECT 1 FROM composio_tool_destinations
        WHERE scope=? AND actor=? AND reference=? AND destination=? LIMIT 1''',
        (*scope, _timestamp(arguments['verified_at']), *scope)).fetchone() is not None


def _invalidate_destination(store, actor, reference, config):
    scope = _proof_scope(store, actor, reference, config)
    store.db.execute('BEGIN IMMEDIATE')
    try:
        for table in ('composio_tool_proofs', 'composio_tool_destinations', 'composio_tool_status'):
            store.db.execute(f'DELETE FROM {table} WHERE scope=? AND actor=? AND reference=? AND destination=?', scope)
        store.db.execute('COMMIT')
    except Exception:
        store.db.execute('ROLLBACK')
        raise


def _invalidate_proof(store, actor, arguments):
    _invalidate_destination(store, actor, arguments['connection_ref'], arguments['config'])


def _status(store, call, actor, arguments):
    config = arguments['config']
    scope = _proof_scope(store, actor, arguments['connection_ref'], config)
    now = time.time()
    cached = store.db.execute('''SELECT error FROM composio_tool_status
        WHERE scope=? AND actor=? AND reference=? AND destination=? AND expires>?''', (*scope, now)).fetchone()
    if cached is not None:
        if cached['error']:
            raise BrokerError(cached['error'], 429)
        return True
    try:
        STATUS_READS[arguments['integration_id']](call, config)
    except BrokerError as error:
        if error.code in DESTINATION_ERRORS:
            _invalidate_proof(store, actor, arguments)
            return False
        if error.code == 'tool_connection_rate_limited':
            store.db.execute('INSERT OR REPLACE INTO composio_tool_status VALUES(?,?,?,?,?,?)',
                             (*scope, error.code, time.time() + STATUS_TTL))
        raise
    store.db.execute('DELETE FROM composio_tool_status WHERE scope=? AND expires<=?', (store.scope_key, now))
    store.db.execute('INSERT OR REPLACE INTO composio_tool_status VALUES(?,?,?,?,NULL,?)', (*scope, time.time() + STATUS_TTL))
    return True


def _execute(store, actor, key, arguments, account, reference, values):
    from backend.tool_providers.executor import MAX_RESULT, OPERATIONS as AGENT_OPERATIONS
    from backend.tool_providers.external_targets import TARGETS

    config = arguments['config']
    scope = (store.scope_key, actor)
    spec = AGENT_OPERATIONS[arguments['tool_name']]

    def call(method, endpoint, **kwargs):
        return _proxy(store, account, method, endpoint, **kwargs)

    target = TARGETS[arguments['integration_id']](call, config)
    operation = getattr(target, spec.method, None)
    if operation is None:
        raise BrokerError('tool_provider_unavailable', 503)

    digest = _destination_digest([reference, {k: v for k, v in arguments.items() if k != 'verified_at'}])

    def existing_result(record):
        if record['digest'] != digest:
            raise BrokerError('idempotency_conflict', 409)
        if record['response'] is None:
            raise BrokerError('tool_verification_uncertain', 409)
        return json.loads(record['response'])

    query = 'SELECT digest,response FROM composio_tool_commands WHERE scope=? AND actor=? AND key=?'
    if key is not None:
        record = store.db.execute(query, (*scope, key)).fetchone()
        if record is not None:
            return existing_result(record)
    provider = arguments['integration_id']
    check_fields = provider == 'notion' or provider == 'clickup' and ('assignee_id' in config or 'status_map' in config)
    if check_fields and spec.method == 'create_task':
        try:
            PROBES[provider][0](call, config)
        except BrokerError as error:
            if error.code in DESTINATION_ERRORS:
                _invalidate_proof(store, actor, arguments)
                raise BrokerError('integration_authorization_required', 409) from None
            raise
    if key is not None:
        reservation = store.db.execute('INSERT OR IGNORE INTO composio_tool_commands VALUES(?,?,?,?,NULL)',
                                       (*scope, key, digest))
        if not reservation.rowcount:
            return existing_result(store.db.execute(query, (*scope, key)).fetchone())
    try:
        response = operation(**values)
        encoded = json.dumps(response, ensure_ascii=False, allow_nan=False)
        if len(encoded.encode()) > MAX_RESULT:
            raise ValueError('response limit')
    except BrokerError as error:
        if error.code in DESTINATION_ERRORS and spec.method in (
                'list_tasks', 'create_task', 'read_messages', 'post_message'):
            _invalidate_proof(store, actor, arguments)
            raise BrokerError('integration_authorization_required', 409) from None
        raise
    except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
        raise BrokerError('integration_response_invalid', 503) from None
    if key is not None:
        store.db.execute('UPDATE composio_tool_commands SET response=? WHERE scope=? AND actor=? AND key=?',
                         (encoded, *scope, key))
    return response


def authorize_composio_connection(client, ctx, preference):
    """Check today's authorization for the exact profile and verified reference."""
    if client is None or not ctx.agent_id or not ctx.profile_id or preference.organization_id != ctx.organization_id:
        return False
    try:
        data = client.request(CONNECTION_OPERATION, ctx.organization_id, ctx.agent_id,
                              profile_id=ctx.profile_id, actor_id=ctx.actor_id,
                              integration_id=preference.provider, connection_ref=preference.connection_ref,
                              config=preference.config, verified_at=preference.verified_at)
    except BrokerError as error:
        if error.status in (400, 403, 404, 409):
            return False
        from backend.tool_providers.base import ProviderUnavailable
        raise ProviderUnavailable('Não foi possível conferir a autorização desta conexão.') from None
    return data == dict(organization_id=ctx.organization_id, agent_id=ctx.agent_id,
                        profile_id=ctx.profile_id, authorized=True)
