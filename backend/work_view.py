"""Allowlisted saved-view semantics shared by linked task pages and catalog writes."""
import json
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from backend.operations import BrokerError

FIELDS = frozenset(('title', 'status', 'priority', 'due_at', 'project_id', 'assignee_profile_id',
                    'assignee_user_id', 'execute_at', 'created_at', 'updated_at'))


def view_config(registry, context, config):
    definitions = {row['id']: json.loads(row['data']) for row in registry.db.execute(
        "SELECT id,data FROM office_work_catalog WHERE organization=? AND agent=? AND kind='properties'", context[:2])}
    fields = FIELDS | definitions.keys()
    if not isinstance(config, dict) or set(config) - {'filters', 'sort', 'group_by', 'visible_properties', 'calendar_date_field'}:
        raise BrokerError('invalid_change', 400)
    filters = config.get('filters', [])
    if isinstance(filters, dict):
        filters = [{'field': key, 'operator': 'equals', 'value': value} for key, value in filters.items()]
    if not isinstance(filters, list) or len(filters) > 20:
        raise BrokerError('invalid_change', 400)
    for rule in filters:
        if (not isinstance(rule, dict) or set(rule) != {'field', 'operator', 'value'} or
                not isinstance(rule['field'], str) or rule['field'] not in (fields | {'quick_view'}) or
                rule['operator'] not in ('equals', 'not_equals', 'contains') or
                type(rule['value']) not in (str, bool, int, float, type(None))):
            raise BrokerError('invalid_change', 400)
        if rule['field'] == 'quick_view' and (rule['operator'] != 'equals' or rule['value'] not in ('today', 'mine', 'review')):
            raise BrokerError('invalid_change', 400)
        registry.bounded_json(rule['value'])
    order = config.get('sort', [])
    if isinstance(order, str):
        order = [{'field': order, 'direction': 'asc'}] if order else []
    if isinstance(order, dict):
        order = [order]
    if not isinstance(order, list) or len(order) > 3:
        raise BrokerError('invalid_change', 400)
    for sort in order:
        if (not isinstance(sort, dict) or set(sort) != {'field', 'direction'} or not isinstance(sort['field'], str)
                or sort['field'] not in fields or sort['direction'] not in ('asc', 'desc')):
            raise BrokerError('invalid_change', 400)
    columns = config.get('visible_properties', [])
    if not isinstance(columns, list) or len(columns) > 50 or any(not isinstance(field, str) or field not in fields for field in columns):
        raise BrokerError('invalid_change', 400)
    group = config.get('group_by')
    date = config.get('calendar_date_field', 'due_at')
    if group is not None and (not isinstance(group, str) or group not in fields):
        raise BrokerError('invalid_change', 400)
    dates = {'due_at', 'execute_at'} | {key for key, definition in definitions.items() if definition['type'] == 'date'}
    if not isinstance(date, str) or date not in dates:
        raise BrokerError('invalid_change', 400)
    return {'filters': filters, 'sort': order, 'group_by': group, 'visible_properties': columns, 'calendar_date_field': date}


def value(row, field):
    return row[field] if field in row else row.get('property_values', {}).get(field)


def comparable(value):
    if value is None:
        return ''
    if isinstance(value, bool):
        return 'true' if value else 'false'
    if isinstance(value, list):
        return ','.join(comparable(item) for item in value)
    return str(value)


def select_rows(rows, config, actor_id=None, now=None):
    zone = ZoneInfo('America/Sao_Paulo')
    today = (now or datetime.now(timezone.utc)).astimezone(zone).date()
    def is_today(value):
        try:
            return bool(value) and datetime.fromisoformat(value).astimezone(zone).date() == today
        except (ValueError, TypeError):
            return False
    for rule in config['filters']:
        def matches(row):
            if rule['field'] == 'quick_view':
                if rule['value'] == 'mine':
                    return not row.get('assignee_profile_id') and row.get('assignee_user_id') == actor_id
                if rule['value'] == 'review':
                    return row['status'] == 'waiting'
                return row['status'] not in ('completed', 'cancelled') and (is_today(row.get('due_at')) or
                    row.get('_execution_state') != 'cancelled' and is_today(row.get('execute_at')))
            field, wanted = rule['field'], rule['value']
            if field == 'assignee_profile_id' and isinstance(wanted, str):
                if wanted.startswith('user:'):
                    field, wanted = 'assignee_user_id', wanted[5:]
                elif wanted.startswith('agent:'):
                    wanted = wanted[6:]
            actual, expected = comparable(value(row, field)), comparable(wanted)
            return expected.casefold() in actual.casefold() if rule['operator'] == 'contains' else (actual != expected if rule['operator'] == 'not_equals' else actual == expected)
        rows = [row for row in rows if matches(row)]
    rows.sort(key=lambda row: row['id'])
    for sort in reversed(config['sort']):
        def key(row):
            item = value(row, sort['field'])
            if sort['field'] == 'priority':
                item = {'low': 0, 'normal': 1, 'high': 2, 'urgent': 3}.get(item, -1)
            return (0, item) if type(item) in (int, float) else (1, comparable(item).casefold())
        rows.sort(key=key, reverse=sort['direction'] == 'desc')
    return rows
