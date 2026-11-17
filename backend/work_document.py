"""Validation and plain-text rendering for bounded task documents."""
import json
from uuid import UUID

from backend.operations import BrokerError

BLOCKS = {'paragraph', 'heading', 'bulletList', 'orderedList', 'taskList',
          'table', 'blockquote', 'horizontalRule', 'fileAttachment'}
INLINE = {'text', 'hardBreak'}
CHILDREN = {
    'doc': BLOCKS, 'blockquote': BLOCKS, 'listItem': BLOCKS, 'taskItem': BLOCKS,
    'tableCell': BLOCKS, 'tableHeader': BLOCKS, 'paragraph': INLINE, 'heading': INLINE,
    'bulletList': {'listItem'}, 'orderedList': {'listItem'}, 'taskList': {'taskItem'},
    'table': {'tableRow'}, 'tableRow': {'tableCell', 'tableHeader'},
}
MARKS = {'bold', 'italic', 'strike', 'code'}


def document(value):
    if value is None:
        return None
    try:
        if len(json.dumps(value, ensure_ascii=False, allow_nan=False).encode()) > 32768:
            raise ValueError()
        count = [0]
        def visit(node, depth, expected):
            count[0] += 1
            if count[0] > 1000 or depth > 12 or not isinstance(node, dict):
                raise ValueError()
            kind = node.get('type')
            if not isinstance(kind, str) or kind not in expected or set(node) - {'type', 'content', 'text', 'marks', 'attrs'}:
                raise ValueError()
            attrs = node.get('attrs', {})
            if not isinstance(attrs, dict):
                raise ValueError()
            permitted = {'fileAttachment': {'attachmentId'}, 'heading': {'level'}, 'orderedList': {'start', 'type'}, 'taskItem': {'checked'},
                         'tableCell': {'colspan', 'rowspan', 'colwidth', 'align'}, 'tableHeader': {'colspan', 'rowspan', 'colwidth', 'align'}}.get(kind, set())
            if set(attrs) - permitted:
                raise ValueError()
            for key, val in attrs.items():
                if key == 'attachmentId':
                    if not isinstance(val, str) or str(UUID(val)) != val: raise ValueError()
                elif key in ('type', 'align'):
                    if val is not None: raise ValueError()
                elif key == 'checked':
                    if type(val) is not bool: raise ValueError()
                elif key == 'colwidth':
                    if val is not None and (not isinstance(val, list) or len(val) != 1 or any(type(n) is not int or not 1 <= n <= 10000 for n in val)): raise ValueError()
                elif key in ('colspan', 'rowspan'):
                    if type(val) is not int or val != 1: raise ValueError()
                elif type(val) is not int or not 1 <= val <= (3 if key == 'level' else 10000 if key == 'start' else 20):
                    raise ValueError()
            if kind == 'fileAttachment' and set(attrs) != {'attachmentId'}:
                raise ValueError()
            if kind == 'heading' and 'level' not in attrs:
                raise ValueError()
            if kind == 'text':
                if not isinstance(node.get('text'), str) or not node['text'] or any(ord(c) < 32 and c not in '\n\r\t' for c in node['text']): raise ValueError()
            elif 'text' in node:
                raise ValueError()
            if kind in ('text', 'hardBreak'):
                marks = node.get('marks', [])
                if not isinstance(marks, list) or len(marks) > len(MARKS): raise ValueError()
                seen = set()
                for mark in marks:
                    if not isinstance(mark, dict) or set(mark) != {'type'} or mark['type'] not in MARKS or mark['type'] in seen: raise ValueError()
                    seen.add(mark['type'])
            elif 'marks' in node:
                raise ValueError()
            if kind in CHILDREN:
                content = node.get('content', [])
                if not isinstance(content, list): raise ValueError()
                if kind not in ('paragraph', 'heading') and not content: raise ValueError()
                if kind in ('listItem', 'taskItem') and (not isinstance(content[0], dict) or content[0].get('type') != 'paragraph'): raise ValueError()
                if kind in ('table', 'tableRow') and len(content) > 20: raise ValueError()
                if kind == 'table':
                    lengths = [len(row.get('content', [])) if isinstance(row, dict) and isinstance(row.get('content', []), list) else -1 for row in content]
                    if len(set(lengths)) != 1: raise ValueError()
                for child in content: visit(child, depth + 1, CHILDREN[kind])
            elif 'content' in node:
                raise ValueError()
        visit(value, 0, {'doc'})
    except (ValueError, TypeError, RecursionError, OverflowError, UnicodeError):
        raise BrokerError('invalid_change', 400) from None
    if len(plain_text(value)) > 16000:
        raise BrokerError('invalid_change', 400)
    return value


def plain_text(value):
    if not value:
        return ''
    def render(node):
        if node['type'] == 'text': return node['text']
        if node['type'] == 'hardBreak': return '\n'
        if node['type'] == 'fileAttachment': return '[PDF anexado à tarefa]'
        children = node.get('content', [])
        separator = '' if node['type'] in ('paragraph', 'heading') else ' | ' if node['type'] == 'tableRow' else '\n'
        result = separator.join(render(child) for child in children)
        if node['type'] == 'taskItem':
            return ('[x] ' if node.get('attrs', {}).get('checked', False) else '[ ] ') + result
        return result
    return render(value)


def file_ids(value):
    if not value:
        return []
    ids = []
    def visit(node):
        if node.get('type') == 'fileAttachment':
            attachment_id = node.get('attrs', {}).get('attachmentId')
            if attachment_id not in ids:
                ids.append(attachment_id)
        for child in node.get('content', []):
            visit(child)
    visit(value)
    return ids
