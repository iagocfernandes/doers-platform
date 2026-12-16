"""Provider-specific operations restricted to the already verified destination."""
from datetime import datetime
from html import escape
import re
from urllib.parse import parse_qs, urlsplit

from backend.operations import BrokerError
from backend.tool_providers.composio import NOTION_HEADER, _teams_channel
from backend.tool_providers.destination import UUID_PATTERN


def _denied():
    return BrokerError('tool_provider_permission_denied', 403)


def _unavailable():
    return BrokerError('tool_provider_unavailable', 503)


def _id(value, pattern):
    if not isinstance(value, str) or not re.fullmatch(pattern, value):
        raise _denied()
    return value


def _text(value):
    if not isinstance(value, str):
        raise _unavailable()
    return value


def _date(value):
    try:
        date = datetime.fromisoformat(value)
        if date.tzinfo is None:
            raise ValueError()
        return date
    except (ValueError, TypeError, OverflowError):
        raise _denied() from None


def _query(**kwargs):
    return [{'type': 'query', 'name': name, 'value': str(value)} for name, value in kwargs.items() if value is not None]


def _page(items, next_cursor=None):
    if next_cursor is not None and (not isinstance(next_cursor, str) or len(next_cursor) > 1024):
        raise _unavailable()
    return {'items': items, 'next_cursor': next_cursor}


def _rich(text):
    return [{'type': 'text', 'text': {'content': text[i:i+2000]}} for i in range(0, len(text), 2000)]


def _task(row, title, revision):
    return {'id': _text(row['id']), 'title': _text(title), 'revision': _text(revision)}


def _message(identifier, text):
    return {'id': _text(identifier), 'text': _text(text)}


class Target:
    def __init__(self, call, config):
        self.call, self.config = call, config
        self.destination = config['destination_id']

    def check_destination(self, identifier):
        if identifier not in (None, self.destination):
            raise _denied()

    def one_destination(self, cursor, label):
        return _page([{'id': self.destination, 'label': _text(label)}] if not cursor else [])

    def task_status(self, value, *, default=False):
        mapping = self.config.get('status_map', {})
        if value:
            return mapping.get(value, value)
        return mapping.get('todo') if default else None


class Notion(Target):
    def api(self, method, path, **kwargs):
        return self.call(method, 'https://api.notion.com/v1' + path, parameters=NOTION_HEADER, **kwargs)

    def source(self, suffix=''):
        return '/data_sources/' + self.destination + suffix

    def list_projects(self, cursor=None, limit=50):
        result = self.api('GET', self.source())
        name = ''.join(_text(part['plain_text']) for part in result.get('title', []))
        return self.one_destination(cursor, name or self.destination)

    def task(self, row):
        parent = row.get('parent')
        if not isinstance(parent, dict) or parent.get('data_source_id') != self.destination:
            raise _denied()
        field = self.config['fields']['title']
        title = ''.join(_text(part['plain_text']) for part in row['properties'][field]['title'])
        return _task(row, title, row['last_edited_time'])

    def list_tasks(self, project_id=None, query=None, filters=None, cursor=None, limit=50):
        self.check_destination(project_id)
        if filters and (filters.keys() != {'status'} or not isinstance(filters['status'], str)):
            raise _denied()
        fields = self.config['fields']
        predicates = []
        if query:
            predicates.append({'property': fields['title'], 'title': {'contains': query}})
        if filters:
            predicates.append({'property': fields['status'], 'status': {'equals': self.task_status(filters['status'])}})
        body = {'page_size': limit}
        if predicates:
            body['filter'] = {'and': predicates} if len(predicates) > 1 else predicates[0]
        if cursor:
            body['start_cursor'] = _id(cursor, UUID_PATTERN)
        result = self.api('POST', self.source('/query'), body=body)
        return _page([self.task(row) for row in result['results']], result.get('next_cursor'))

    def get_task(self, task_id):
        return self.task(self.api('GET', '/pages/' + _id(task_id, UUID_PATTERN)))

    def create_task(self, draft, idempotency_key):
        self.check_destination(draft.get('project_id'))
        fields = self.config['fields']
        properties = {fields['title']: {'title': _rich(draft['title'])}}
        if assignee := draft.get('assignee_id') or self.config.get('assignee_id'):
            properties[fields['assignee']] = {'people': [{'id': _id(assignee, UUID_PATTERN)}]}
        if status := self.task_status(draft.get('status'), default=True):
            properties[fields['status']] = {'status': {'name': status}}
        if draft.get('due_at'):
            properties[fields['due_at']] = {'date': {'start': _date(draft['due_at']).isoformat()}}
        if draft.get('description'):
            properties[fields['description']] = {'rich_text': _rich(draft['description'])}
        return self.task(self.api('POST', '/pages', body={
            'parent': {'type': 'data_source_id', 'data_source_id': self.destination}, 'properties': properties,
        }))

    def comment_task(self, task_id, text, mentions=(), idempotency_key=None):
        self.get_task(task_id)
        rich_text = _rich(text) + [
            {'type': 'mention', 'mention': {'type': 'user', 'user': {'id': _id(user, UUID_PATTERN)}}}
            for user in mentions
        ]
        result = self.api('POST', '/comments', body={'parent': {'page_id': task_id}, 'rich_text': rich_text})
        return _message(result['id'], text)


class ClickUp(Target):
    def api(self, method, path, **kwargs):
        return self.call(method, 'https://api.clickup.com/api/v2' + path, **kwargs)

    def task(self, row):
        if str(row.get('list', {}).get('id')) != self.destination:
            raise _denied()
        return _task(row, row['name'], row['date_updated'])

    def list_projects(self, cursor=None, limit=50):
        result = self.api('GET', '/list/' + self.destination)
        return self.one_destination(cursor, result['name'])

    def list_tasks(self, project_id=None, query=None, filters=None, cursor=None, limit=50):
        self.check_destination(project_id)
        if filters and (filters.keys() != {'status'} or not isinstance(filters['status'], str)):
            raise _denied()
        page, offset = (map(int, _id(cursor, r'[0-9]{1,6}:[0-9]{1,3}').split(':')) if cursor else (0, 0))
        params = _query(page=page, **{'statuses[]': self.task_status(filters['status'])} if filters else {})
        result = self.api('GET', '/list/' + self.destination + '/task', parameters=params)
        matches = [self.task(row) for row in result['tasks']
                   if not query or query.casefold() in _text(row['name']).casefold()]
        next_cursor = None
        if offset + limit < len(matches):
            next_cursor = f'{page}:{offset + limit}'
        elif result.get('last_page') is False:
            next_cursor = f'{page + 1}:0'
        return _page(matches[offset:offset + limit], next_cursor)

    def get_task(self, task_id):
        return self.task(self.api('GET', '/task/' + _id(task_id, r'[A-Za-z0-9_-]{1,64}')))

    def create_task(self, draft, idempotency_key):
        self.check_destination(draft.get('project_id'))
        body = {'name': draft['title']}
        if draft.get('description') is not None:
            body['description'] = draft['description']
        if status := self.task_status(draft.get('status'), default=True):
            body['status'] = status
        if assignee := draft.get('assignee_id') or self.config.get('assignee_id'):
            body['assignees'] = [int(_id(assignee, r'[0-9]{1,15}'))]
        if draft.get('due_at'):
            body['due_date'] = int(_date(draft['due_at']).timestamp() * 1000)
        return self.task(self.api('POST', '/list/' + self.destination + '/task', body=body))

    def comment_task(self, task_id, text, mentions=(), idempotency_key=None):
        self.get_task(task_id)
        comments = [{'text': text}]
        comments.extend({'type': 'tag', 'user': {'id': int(_id(user, r'[0-9]{1,15}'))}} for user in mentions)
        result = self.api('POST', '/task/' + task_id + '/comment', body={'comment': comments, 'notify_all': False})
        return _message(str(result['id']), text)


class Slack(Target):
    TIMESTAMP = r'[0-9]{1,18}[.][0-9]{6}'

    def api(self, method, path, **kwargs):
        return self.call(method, 'https://slack.com/api/' + path, **kwargs)

    def list_channels(self, cursor=None, limit=100):
        result = self.api('GET', 'conversations.info', parameters=_query(channel=self.destination))
        channel = result['channel']
        if channel['id'] != self.destination:
            raise _denied()
        return self.one_destination(cursor, channel.get('name', self.destination))

    def read_messages(self, channel_id, thread_id=None, cursor=None, limit=50):
        self.check_destination(channel_id)
        ts = _id(thread_id, self.TIMESTAMP) if thread_id else None
        result = self.api('GET', 'conversations.replies' if ts else 'conversations.history',
                          parameters=_query(channel=self.destination, ts=ts, cursor=cursor, limit=limit))
        return _page([_message(row['ts'], row.get('text', '')) for row in result['messages']],
                     result.get('response_metadata', {}).get('next_cursor') or None)

    def post_message(self, channel_id, text, thread_id=None, mentions=(), idempotency_key=None):
        self.check_destination(channel_id)
        escape_slack = text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
        if mentions:
            escape_slack += ' ' + ' '.join('<@' + _id(user, r'[UW][A-Z0-9]{2,31}') + '>' for user in mentions)
        body = {'channel': self.destination, 'text': escape_slack, 'unfurl_links': False, 'unfurl_media': False}
        if thread_id:
            body['thread_ts'] = _id(thread_id, self.TIMESTAMP)
        result = self.api('POST', 'chat.postMessage', body=body)
        if result.get('ok') is not True or result.get('channel') != self.destination:
            raise _unavailable()
        return _message(result['ts'], text)

    def react(self, channel_id, message_id, emoji, idempotency_key):
        self.check_destination(channel_id)
        result = self.api('POST', 'reactions.add', body=dict(channel=self.destination,
                          timestamp=_id(message_id, self.TIMESTAMP), name=_id(emoji, r'[a-z0-9_+-]{1,64}')))
        if result.get('ok') is not True:
            raise _unavailable()

    def search_messages(self, query, cursor=None, limit=20):
        page = self.read_messages(self.destination, cursor=cursor, limit=limit)
        return _page([row for row in page['items'] if query.casefold() in row['text'].casefold()], page['next_cursor'])


class Teams(Target):
    def api(self, method, path='', **kwargs):
        return self.call(method, _teams_channel(self.config) + path, **kwargs)

    def list_channels(self, cursor=None, limit=100):
        row = self.api('GET')
        if row['id'] != self.destination:
            raise _denied()
        return self.one_destination(cursor, row['displayName'])

    def messages_path(self, thread_id):
        return '/messages/' + _id(thread_id, r'[0-9]{1,24}') + '/replies' if thread_id else '/messages'

    def read_messages(self, channel_id, thread_id=None, cursor=None, limit=50):
        self.check_destination(channel_id)
        path = self.messages_path(thread_id)
        result = self.api('GET', path, parameters=_query(**{'$top': min(limit, 50), '$skiptoken': cursor}))
        token = None
        if isinstance(result.get('@odata.nextLink'), str):
            # Accept a token, never a caller- or provider-controlled URL.
            query = parse_qs(urlsplit(result['@odata.nextLink']).query)
            token = next(iter(query.get('$skiptoken', [])), None)
        return _page([_message(row['id'], row['body']['content']) for row in result['value']], token)

    def post_message(self, channel_id, text, thread_id=None, mentions=(), idempotency_key=None):
        self.check_destination(channel_id)
        body = {'body': {'contentType': 'html', 'content': escape(text)}}
        if mentions:
            body['mentions'] = [{'id': index, 'mentionText': user, 'mentioned': {'user': {'id': _id(user, UUID_PATTERN)}}}
                                for index, user in enumerate(mentions)]
            body['body']['content'] += ' ' + ' '.join(f'<at id="{index}">{user}</at>' for index, user in enumerate(mentions))
        row = self.api('POST', self.messages_path(thread_id), body=body)
        return _message(row['id'], text)

    def react(self, channel_id, message_id, emoji, idempotency_key):
        self.check_destination(channel_id)
        self.api('POST', '/messages/' + _id(message_id, r'[0-9]{1,24}') + '/setReaction',
                 body={'reactionType': emoji})

    def search_messages(self, query, cursor=None, limit=20):
        page = self.read_messages(self.destination, cursor=cursor, limit=limit)
        return _page([row for row in page['items'] if query.casefold() in row['text'].casefold()], page['next_cursor'])


TARGETS = {'notion': Notion, 'clickup': ClickUp, 'slack': Slack, 'microsoft_teams': Teams}
