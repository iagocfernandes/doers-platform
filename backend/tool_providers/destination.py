"""Bounded destination identifiers and field mapping for tool preferences."""
import re

FIELDS = {'title': 'title', 'assignee': 'people', 'status': 'status',
          'due_at': 'date', 'description': 'rich_text'}
UUID_PATTERN = r'[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}'
DESTINATION_PATTERNS = {
    'notion': UUID_PATTERN,
    'clickup': r'[0-9]{1,24}',
    'slack': r'[CG][A-Z0-9]{2,31}',
    'microsoft_teams': r'19:[A-Za-z0-9_-]{1,96}@thread\.(?:tacv2|skype)',
}
CONNECTION = re.compile(UUID_PATTERN)
TASK_STATES = ('todo', 'in_progress', 'waiting', 'completed', 'cancelled')
ASSIGNEE_PATTERNS = {'notion': UUID_PATTERN, 'clickup': r'[1-9][0-9]{0,14}'}


def field_name(value):
    return (isinstance(value, str) and 1 <= len(value) <= 120
            and value == value.strip() and value.isprintable())


def validate_destination(provider, config):
    if not isinstance(config, dict) or provider not in DESTINATION_PATTERNS:
        raise ValueError('destination')
    destination = config.get('destination_id')
    if not isinstance(destination, str) or not re.fullmatch(DESTINATION_PATTERNS[provider], destination):
        raise ValueError('destination')
    keys = {'destination_id'}
    if provider == 'notion':
        keys.add('fields')
        fields = config.get('fields')
        if (not isinstance(fields, dict) or fields.keys() != FIELDS.keys()
                or not all(map(field_name, fields.values()))
                or len(set(fields.values())) != len(FIELDS)):
            raise ValueError('fields')
    if provider in ASSIGNEE_PATTERNS:
        if 'assignee_id' in config:
            keys.add('assignee_id')
            assignee = config['assignee_id']
            if not isinstance(assignee, str) or not re.fullmatch(ASSIGNEE_PATTERNS[provider], assignee):
                raise ValueError('assignee')
        if 'status_map' in config:
            keys.add('status_map')
            mapping = config['status_map']
            if (not isinstance(mapping, dict) or not mapping or mapping.keys() - set(TASK_STATES)
                    or not all(map(field_name, mapping.values()))):
                raise ValueError('status mapping')
    if provider == 'microsoft_teams' or provider == 'slack' and 'team_id' in config:
        keys.add('team_id')
        pattern = UUID_PATTERN if provider == 'microsoft_teams' else r'T[A-Z0-9]{2,31}'
        if not isinstance(config.get('team_id'), str) or not re.fullmatch(pattern, config['team_id']):
            raise ValueError('team')
    if config.keys() != keys:
        raise ValueError('destination fields')
    return config
