"""Options projected from the connected account's task destination."""
import re

from backend.operations import BrokerError
from backend.tool_providers.destination import ASSIGNEE_PATTERNS, field_name


def notion_statuses(property_schema):
    return [option['name'] for option in property_schema.get('status', {}).get('options', [])
            if field_name(option.get('name'))]


def clickup_statuses(list_schema):
    return [option['status'] for option in list_schema.get('statuses', [])
            if field_name(option.get('status'))]


def clickup_members(call, destination):
    result = call('GET', f'https://api.clickup.com/api/v2/list/{destination}/member')
    if not isinstance(result.get('members'), list):
        raise BrokerError('integration_response_invalid', 503)
    return [member for member in result['members']
            if isinstance(member, dict) and re.fullmatch(ASSIGNEE_PATTERNS['clickup'], str(member.get('id')))]


def check_mapping(call, provider, config, schema, *, notion_headers=()):
    mapping = config.get('status_map')
    if mapping:
        statuses = notion_statuses(schema) if provider == 'notion' else clickup_statuses(schema)
        if set(mapping.values()) - set(statuses):
            raise BrokerError('tool_destination_invalid', 409)
    assignee = config.get('assignee_id')
    if not assignee:
        return
    if provider == 'notion':
        user = call('GET', f'https://api.notion.com/v1/users/{assignee}', parameters=notion_headers)
        allowed = user.get('id') == assignee and user.get('type') == 'person'
    else:
        allowed = any(str(member['id']) == assignee for member in clickup_members(call, config['destination_id']))
    if not allowed:
        raise BrokerError('tool_destination_invalid', 409)
