"""Destination verification inside the existing profile-scoped Composio broker."""
from datetime import datetime, timezone
import hashlib
import json
from urllib.parse import quote
from uuid import NAMESPACE_URL, uuid5

from backend.gmail_connected_read import _authorized_account
from backend.operations import BrokerError
from backend.tool_providers.external import EXECUTE
from backend.tool_providers.destination import CONNECTION, DESTINATION_PATTERNS, FIELDS, validate_destination
from backend.tool_providers.discovery import DISCOVER_OPERATION, discover, validate_discovery

CONNECTION_OPERATION = 'composio_tool_connection'
VERIFY_OPERATION = 'composio_tool_verify'
STATUS_OPERATION = 'composio_tool_status'
OPERATIONS = frozenset((CONNECTION_OPERATION, VERIFY_OPERATION, EXECUTE, DISCOVER_OPERATION, STATUS_OPERATION))
AUTHORIZATION_ERRORS = frozenset(('integration_not_connected', 'integration_authorization_required',
                                  'integration_access_denied'))
PROBE_TEXT = 'Doers · verificação de leitura e escrita'
NOTION_HEADER = [{'type': 'header', 'name': 'Notion-Version', 'value': '2025-09-03'}]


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
    if operation == STATUS_OPERATION:
        if key is not None or set(arguments) != {'integration_id', 'connection_ref', 'config'}:
            raise BrokerError('invalid_change', 400)
        canonical_uuid(arguments['connection_ref'])
        try:
            validate_destination(provider, arguments['config'])
        except ValueError:
            raise BrokerError('invalid_change', 400) from None
        return
    if operation == CONNECTION_OPERATION:
        if key is not None or set(arguments) != {'integration_id', 'connection_ref'}:
            raise BrokerError('invalid_change', 400)
        canonical_uuid(arguments['connection_ref'])
        return
    if operation == EXECUTE:
        from backend.tool_providers.executor import InvalidOperation, OPERATIONS as AGENT_OPERATIONS, _arguments
        name, values = arguments.get('tool_name'), arguments.get('arguments')
        if (set(arguments) != {'integration_id', 'connection_ref', 'config', 'tool_name', 'arguments'}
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
            return _arguments(spec, values | ({'idempotency_key': key} if spec.mutation else {}))
        except (InvalidOperation, ValueError):
            raise BrokerError('invalid_change', 400) from None
    if set(arguments) != {'integration_id', 'config', 'expected_updated_at'}:
        raise BrokerError('invalid_change', 400)
    canonical_uuid(key)
    revision = arguments['expected_updated_at']
    try:
        if not isinstance(revision, str) or not 20 <= len(revision) <= 40 or datetime.fromisoformat(revision).utcoffset() is None:
            raise ValueError('revision')
        validate_destination(provider, arguments['config'])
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
    if status in (401, 403, 404) or isinstance(data, dict) and data.get('ok') is False:
        raise BrokerError('tool_destination_denied', 409)
    if type(status) is not int or not 200 <= status < 300 or not isinstance(data, dict):
        raise BrokerError('integration_response_invalid', 503)
    return data


def _require(condition):
    if not condition:
        raise BrokerError('tool_destination_invalid', 409)


def _notion_read(call, config):
    destination, fields = config['destination_id'], config['fields']
    source = call('GET', f'https://api.notion.com/v1/data_sources/{destination}', parameters=NOTION_HEADER)
    properties = source.get('properties')
    _require(source.get('id') == destination and isinstance(properties, dict))
    for name, property_type in FIELDS.items():
        prop = properties.get(fields[name])
        _require(isinstance(prop, dict) and prop.get('type') == property_type)


def _notion_write(call, config):
    source = config['destination_id']
    created = call('POST', 'https://api.notion.com/v1/pages', parameters=NOTION_HEADER, body={
        'parent': {'type': 'data_source_id', 'data_source_id': source},
        'properties': {config['fields']['title']: {'title': [{'text': {'content': PROBE_TEXT}}]}},
    })
    parent = created.get('parent')
    _require(isinstance(parent, dict) and parent.get('data_source_id') == source
             and isinstance(created.get('id'), str) and CONNECTION.fullmatch(created['id']))


def _clickup_read(call, config):
    result = call('GET', f"https://api.clickup.com/api/v2/list/{config['destination_id']}")
    _require(result.get('id') == config['destination_id'])


def _clickup_write(call, config):
    destination = config['destination_id']
    created = call('POST', f'https://api.clickup.com/api/v2/list/{destination}/task', body={'name': PROBE_TEXT})
    target = created.get('list')
    _require(isinstance(target, dict) and target.get('id') == destination
             and isinstance(created.get('id'), str) and bool(created['id']))


def _slack_read(call, config):
    if 'team_id' in config:
        result = call('POST', 'https://slack.com/api/auth.test')
        _require(result.get('ok') is True and result.get('team_id') == config['team_id'])
    result = call('GET', 'https://slack.com/api/conversations.history', parameters=[
        {'type': 'query', 'name': 'channel', 'value': config['destination_id']},
        {'type': 'query', 'name': 'limit', 'value': '1'},
    ])
    _require(result.get('ok') is True and isinstance(result.get('messages'), list))


def _slack_write(call, config):
    destination = config['destination_id']
    result = call('POST', 'https://slack.com/api/chat.postMessage', body={'channel': destination, 'text': PROBE_TEXT})
    _require(result.get('ok') is True and result.get('channel') == destination
             and isinstance(result.get('ts'), str) and bool(result['ts']))


def _teams_channel(config):
    channel = quote(config['destination_id'], safe='')
    return f"https://graph.microsoft.com/v1.0/teams/{config['team_id']}/channels/{channel}"


def _teams_read(call, config):
    target = _teams_channel(config)
    channel = call('GET', target)
    _require(channel.get('id') == config['destination_id'])
    messages = call('GET', target + '/messages', parameters=[{'type': 'query', 'name': '$top', 'value': '1'}])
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


def request(store, operation, actor, key, arguments):
    values = validate_request(operation, key, arguments)
    if store is None:
        raise BrokerError('integration_setup_required', 503)
    provider = arguments['integration_id']
    with store._locked():
        scope = dict(zip(('organization_id', 'agent_id', 'profile_id'), store.scope))
        try:
            account = _authorized_account(store, actor, provider)
        except BrokerError as error:
            if operation == STATUS_OPERATION and error.code in AUTHORIZATION_ERRORS:
                return dict(scope, authorized=False)
            raise
        reference = _connection_ref(store, provider, account)

        def call(method, endpoint, **kwargs):
            return _proxy(store, account, method, endpoint, **kwargs)

        if operation == DISCOVER_OPERATION:
            page = discover(store, call, actor, account, provider, arguments['scope'], arguments['cursor'])
            return dict(scope, **page)
        if operation == STATUS_OPERATION:
            config = arguments['config']
            if reference != arguments['connection_ref'] or not _has_verified_destination(store, actor, reference, config):
                return dict(scope, authorized=False)
            try:
                PROBES[provider][0](call, config)
            except BrokerError as error:
                if error.code in ('tool_destination_invalid', 'tool_destination_denied'):
                    return dict(scope, authorized=False)
                raise
            return dict(scope, authorized=True)
        if operation in (CONNECTION_OPERATION, EXECUTE) and reference != arguments['connection_ref']:
            raise BrokerError('integration_authorization_required', 409)
        if operation == CONNECTION_OPERATION:
            return dict(scope, authorized=True)
        if operation == EXECUTE:
            return dict(scope, result=_execute(store, actor, key, arguments, account, reference, values))
        proof = _verify(store, actor, key, arguments, account, reference)
        return dict(scope, connection_ref=reference, verified_at=proof)


def _verify(store, actor, key, arguments, account, reference):
    write_id = (store.scope_key, actor, key)
    config = arguments['config']
    digest = hashlib.sha256(json.dumps([arguments, reference], sort_keys=True).encode()).hexdigest()
    _prepare_journal(store)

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

    def call(method, endpoint, **kwargs):
        return _proxy(store, account, method, endpoint, **kwargs)

    read, write = PROBES[arguments['integration_id']]
    read(call, config)
    # Reserve durably before a side effect. Lost or ambiguous replies cannot repeat the write.
    reserved = store.db.execute('INSERT OR IGNORE INTO composio_tool_verifications VALUES(?,?,?,?,NULL)',
                                (*write_id, digest))
    if reserved.rowcount != 1:
        return replay()
    try:
        write(call, config)
    except BrokerError:
        raise BrokerError('tool_verification_uncertain', 409) from None
    verified_at = datetime.now(timezone.utc).isoformat()
    store.db.execute('BEGIN IMMEDIATE')
    try:
        store.db.execute('UPDATE composio_tool_verifications SET verified_at=? WHERE scope=? AND actor=? AND key=?',
                         (verified_at, *write_id))
        store.db.execute('INSERT OR IGNORE INTO composio_tool_destinations VALUES(?,?,?,?)',
                         (store.scope_key, actor, reference, _destination_digest(config)))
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
        CREATE TABLE IF NOT EXISTS composio_tool_commands (
          scope TEXT NOT NULL, actor TEXT NOT NULL, key TEXT NOT NULL, digest TEXT NOT NULL,
          response TEXT, PRIMARY KEY(scope, actor, key));
    ''')


def _has_verified_destination(store, actor, reference, config):
    _prepare_journal(store)
    return store.db.execute('''SELECT 1 FROM composio_tool_destinations
        WHERE scope=? AND actor=? AND reference=? AND destination=?''',
        (store.scope_key, actor, reference, _destination_digest(config))).fetchone() is not None


def _execute(store, actor, key, arguments, account, reference, values):
    from backend.tool_providers.executor import MAX_RESULT, OPERATIONS as AGENT_OPERATIONS
    from backend.tool_providers.external_targets import TARGETS

    config = arguments['config']
    scope = (store.scope_key, actor)
    if not _has_verified_destination(store, actor, reference, config):
        raise BrokerError('integration_authorization_required', 409)
    spec = AGENT_OPERATIONS[arguments['tool_name']]

    def call(method, endpoint, **kwargs):
        return _proxy(store, account, method, endpoint, **kwargs)

    target = TARGETS[arguments['integration_id']](call, config)
    operation = getattr(target, spec.method, None)
    if operation is None:
        raise BrokerError('tool_provider_unavailable', 503)

    digest = hashlib.sha256(json.dumps([reference, arguments], sort_keys=True).encode()).hexdigest()
    if key is not None:
        reservation = store.db.execute('INSERT OR IGNORE INTO composio_tool_commands VALUES(?,?,?,?,NULL)',
                                       (*scope, key, digest))
        if not reservation.rowcount:
            record = store.db.execute('SELECT digest,response FROM composio_tool_commands WHERE scope=? AND actor=? AND key=?',
                                      (*scope, key)).fetchone()
            if record['digest'] != digest:
                raise BrokerError('idempotency_conflict', 409)
            if record['response'] is None:
                raise BrokerError('tool_verification_uncertain', 409)
            return json.loads(record['response'])
    try:
        response = operation(**values)
        encoded = json.dumps(response, ensure_ascii=False, allow_nan=False)
        if len(encoded.encode()) > MAX_RESULT:
            raise ValueError('response limit')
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
                              integration_id=preference.provider, connection_ref=preference.connection_ref)
    except BrokerError as error:
        if error.status in (400, 403, 404, 409):
            return False
        from backend.tool_providers.base import ProviderUnavailable
        raise ProviderUnavailable('Não foi possível conferir a autorização desta conexão.') from None
    return data == dict(organization_id=ctx.organization_id, agent_id=ctx.agent_id,
                        profile_id=ctx.profile_id, authorized=True)
