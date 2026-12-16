"""Read Gustavo's commercial pipeline from its authorized ClickUp connection."""
import math
import re
import unicodedata

from backend.connected_read_catalog import (
    CLICKUP_TASK_PAGE_SIZE, _call, _clickup_task_id, _list, _millis_to_local_iso, _project,
)
from backend.operations import BrokerError


CRM_LIST_ID = '901407192032'
_LIST_URL = f'https://api.clickup.com/api/v2/list/{CRM_LIST_ID}'
_DEAL_VALUE = 'e9bf5ca6-a09b-45f2-83d9-742ca7501985'
_OWNER = '70cc384a-f6a8-4289-a7cf-43a2c4c6e598'
_NEXT_FIELDS = {'proximo passo', 'proximos passos', 'proxima acao', 'next step', 'next steps'}
_NEXT_LINE = re.compile(
    r'^\s*(?:[-*•]\s*)?(?:pr[oó]xim[oa]s?\s+(?:passos?|a[çc][aã]o)|next steps?)'
    r'[ \t]*(?::|[-–—])[ \t]*([^\r\n]+)', re.IGNORECASE | re.MULTILINE)


def _required_text(value):
    if not isinstance(value, str) or not value.strip():
        raise ValueError
    return value.strip()


def _field_label(name):
    label = unicodedata.normalize('NFKD', _required_text(name).casefold())
    return re.sub(r'^\d+\s*[.\-:]\s*', '', ''.join(c for c in label if not unicodedata.combining(c)))


def _currency(value):
    if value is None or value == '':
        return None
    if type(value) not in (str, int, float):
        raise ValueError
    raw = str(value).strip()
    number = float(raw)
    if not math.isfinite(number):
        raise ValueError
    # Excel retains at most 15 significant digits. Preserve oversized amounts as text.
    if len(raw.replace('.', '').lstrip('+-0')) > 15:
        return raw
    return number


def _row(task, task_id):
    fields = task.get('custom_fields', [])
    if not isinstance(fields, list):
        raise ValueError
    value, owner, next_step = None, None, None
    for field in fields:
        if field.get('value') in ('', None):
            continue
        if field.get('id') == _DEAL_VALUE:
            value = _currency(field['value'])
        elif field.get('id') == _OWNER:
            owner = _required_text(field['value'])
        elif field.get('type') in ('short_text', 'text') and _field_label(field['name']) in _NEXT_FIELDS:
            next_step = _required_text(field['value'])

    assignees = []
    for person in task.get('assignees', []):
        assignees.append(_required_text(person.get('username') or person.get('email') or str(person['id'])))
    for group in task.get('group_assignees', []):
        assignees.append(_required_text(group['name']))

    if not next_step:
        match = _NEXT_LINE.search(task.get('description') or task.get('text_content') or '')
        if match:
            next_step = match.group(1).strip() or None
    if not next_step:
        # Only an explicitly named next-step checklist designates an action as the next step.
        for checklist in task.get('checklists', []):
            if _field_label(checklist['name']) in _NEXT_FIELDS:
                next_step = next((_required_text(item['name']) for item in checklist['items']
                                  if item.get('resolved') is False), None)
                if next_step:
                    break
    return {
        'name': _required_text(task['name']), 'status': _required_text(task['status']['status']),
        'assignees': assignees, 'crm_contact': owner, 'value': value, 'updated_at': _millis_to_local_iso(task.get('date_updated')),
        'next_step': next_step, 'url': f'https://app.clickup.com/t/{task_id}',
    }


@_project
def read_commercial_pipeline(proxy, account_id, user_id):
    """Return live stages and all visible top-level opportunity cards, including closed/shared cards."""
    metadata = _call(proxy, account_id, user_id, _LIST_URL, 'GET')
    if str(metadata['id']) != CRM_LIST_ID or metadata.get('deleted') or metadata.get('archived'):
        raise ValueError
    configured = metadata['statuses']
    if not isinstance(configured, list) or not configured:
        raise ValueError
    stages = {}
    for status in sorted(configured, key=lambda item: int(item.get('orderindex', 0))):
        name = _required_text(status['status'])
        if name.casefold() in stages:
            raise ValueError
        stages[name.casefold()] = name

    rows, seen = [], set()
    page = 0
    while True:
        data = _call(proxy, account_id, user_id, _LIST_URL + '/task', 'GET', parameters=(
            ('page', str(page), 'query'), ('order_by', 'id', 'query'), ('archived', 'false', 'query'),
            ('include_closed', 'true', 'query'), ('include_timl', 'true', 'query'), ('subtasks', 'false', 'query'),
        ))
        tasks = _list(data, 'tasks', CLICKUP_TASK_PAGE_SIZE)
        last_page = data.get('last_page')
        if ('last_page' in data and type(last_page) is not bool) or (not tasks and last_page is False):
            raise BrokerError('integration_response_invalid', 503)
        for task in tasks:
            task_id = _clickup_task_id(task['id'])
            if task_id in seen:
                # A shifted or repeated page cannot establish that all opportunities were read.
                raise BrokerError('integration_response_invalid', 503)
            seen.add(task_id)
            row = _row(task, task_id)
            # Cards shared from another home list can have an additional status.
            row['status'] = stages.setdefault(row['status'].casefold(), row['status'])
            rows.append(row)
        if last_page is True or not tasks:
            return {'stages': list(stages.values()), 'rows': rows}
        page += 1
