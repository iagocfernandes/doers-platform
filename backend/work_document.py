"""Validation and plain-text rendering for bounded task documents."""
import copy
import json
import re
from uuid import UUID, uuid4, uuid5

from backend.operations import BrokerError

BLOCKS = {'paragraph', 'heading', 'bulletList', 'orderedList', 'taskList',
          'table', 'blockquote', 'horizontalRule', 'fileAttachment', 'linkedWorkView', 'workspacePageLink', 'workspaceToggle', 'workspaceViewTabs',
          'workspaceCallout', 'codeBlock', 'workspaceImage', 'workspaceBookmark', 'workspaceToc'}
INLINE = {'text', 'hardBreak'}
MAX_COLUMNS = 5
CHILDREN = {
    'workspaceToggle': BLOCKS, 'workspaceViewTabs': {'linkedWorkView'}, 'workspaceCallout': BLOCKS,
    # Columns split the page, never another block: they never nest.
    'doc': BLOCKS | {'workspaceColumns'}, 'workspaceColumns': {'workspaceColumn'}, 'workspaceColumn': BLOCKS,
    'codeBlock': {'text'}, 'workspaceImage': INLINE, 'blockquote': BLOCKS, 'listItem': BLOCKS, 'taskItem': BLOCKS,
    'tableCell': BLOCKS, 'tableHeader': BLOCKS, 'paragraph': INLINE, 'heading': INLINE,
    'bulletList': {'listItem'}, 'orderedList': {'listItem'}, 'taskList': {'taskItem'},
    'table': {'tableRow'}, 'tableRow': {'tableCell', 'tableHeader'},
}
EDITABLE = (set(CHILDREN) | BLOCKS) - {'doc', 'text', 'hardBreak'}
# Blocks that are only their words.
WORDS = {'paragraph', 'heading', 'codeBlock', 'workspaceImage'}
MARKS = {'bold', 'italic', 'strike', 'code', 'underline', 'link', 'textColor'}
HUES = ('gray', 'brown', 'orange', 'yellow', 'green', 'blue', 'purple', 'pink', 'red')
COLORS = {*HUES, *(hue + '_background' for hue in HUES)}
COLORED = {'paragraph', 'heading', 'blockquote', 'listItem', 'taskItem', 'workspaceToggle', 'workspaceCallout'}
MAX_LINK = 2000
LANGUAGE = re.compile(r'[a-z0-9][a-z0-9+#.-]{0,29}')
WEB = re.compile(r'https?://[^\s<>"\\]+')
# The web, an e-mail or a page of this panel. Nothing else: an address here becomes a link somebody clicks.
LINK = re.compile(r'(?:https?://[^\s<>"\\]+|mailto:[^\s<>"\\]+@[^\s<>"\\]+'
                  r'|#work/(?:pages|tasks|databases)/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}(?:/[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})?)')


def safe_link(value):
    return isinstance(value, str) and len(value) <= MAX_LINK and LINK.fullmatch(value) is not None


def valid_emoji(value):
    # The flags of England, Scotland and Wales are written with letters that do not print.
    return isinstance(value, str) and 1 <= len(value) <= 16 and all(
        char.isprintable() or char == '\u200d' or '\U000e0020' <= char <= '\U000e007f' for char in value) and not '\U000e0020' <= value[0] <= '\U000e007f'


def valid_mark(mark):
    if not isinstance(mark, dict) or not isinstance(mark.get('type'), str) or mark['type'] not in MARKS:
        return False
    if mark['type'] not in ('link', 'textColor'):
        return set(mark) == {'type'}
    attrs = mark.get('attrs')
    if set(mark) != {'type', 'attrs'} or not isinstance(attrs, dict):
        return False
    if mark['type'] == 'link':
        return set(attrs) == {'href'} and safe_link(attrs['href'])
    return set(attrs) == {'color'} and isinstance(attrs['color'], str) and attrs['color'] in COLORS


def document(value):
    if value is None:
        return None
    try:
        if len(json.dumps(value, ensure_ascii=False, allow_nan=False).encode()) > 131072 or len(json.dumps(without_block_ids(value), ensure_ascii=False, allow_nan=False).encode()) > 32768:
            raise ValueError()
        count, block_ids = [0], set()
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
            permitted = {'linkedWorkView': {'viewId', 'config'}, 'workspacePageLink': {'pageId'},
                         'workspaceCallout': {'emoji'}, 'codeBlock': {'language'}, 'workspaceImage': {'attachmentId', 'width'},
                         'workspaceBookmark': {'url', 'title'}, 'workspaceColumn': {'width'},
                         'fileAttachment': {'attachmentId'}, 'workspaceToggle': {'level'}, 'heading': {'level'}, 'orderedList': {'start', 'type'}, 'taskItem': {'checked'},
                         'tableCell': {'colspan', 'rowspan', 'colwidth', 'align'}, 'tableHeader': {'colspan', 'rowspan', 'colwidth', 'align'}}.get(kind, set())
            if kind in EDITABLE:
                permitted = permitted | {'blockId'}
            if kind in COLORED:
                permitted = permitted | {'color'}
            if set(attrs) - permitted:
                raise ValueError()
            for key, val in attrs.items():
                if key in ('attachmentId', 'blockId', 'viewId', 'pageId'):
                    if not isinstance(val, str) or str(UUID(val)) != val: raise ValueError()
                    if key == 'blockId':
                        if val in block_ids: raise ValueError()
                        block_ids.add(val)
                elif key == 'config':
                    if val is not None and (not isinstance(val, dict) or len(json.dumps(val, allow_nan=False)) > 12000):
                        raise ValueError()
                elif key == 'color':
                    if not isinstance(val, str) or val not in COLORS: raise ValueError()
                elif key == 'emoji':
                    if not valid_emoji(val): raise ValueError()
                elif key == 'language':
                    if val is not None and (not isinstance(val, str) or not LANGUAGE.fullmatch(val)): raise ValueError()
                elif key == 'url':
                    if not isinstance(val, str) or len(val) > MAX_LINK or not WEB.fullmatch(val): raise ValueError()
                elif key == 'title':
                    if not isinstance(val, str) or len(val) > 300 or any(ord(c) < 32 for c in val): raise ValueError()
                elif key == 'width':
                    # Of the page for an image, of the row for a column, in hundredths.
                    if val is not None and (type(val) is not int or not 10 <= val <= 100): raise ValueError()
                elif key in ('type', 'align'):
                    if val is not None: raise ValueError()
                elif kind == 'workspaceToggle' and key == 'level':
                    if type(val) is not int or not 0 <= val <= 3: raise ValueError()
                elif key == 'checked':
                    if type(val) is not bool: raise ValueError()
                elif key == 'colwidth':
                    if val is not None and (not isinstance(val, list) or len(val) != 1 or any(type(n) is not int or not 1 <= n <= 10000 for n in val)): raise ValueError()
                elif key in ('colspan', 'rowspan'):
                    if type(val) is not int or val != 1: raise ValueError()
                elif type(val) is not int or not 1 <= val <= (4 if key == 'level' else 10000 if key == 'start' else 20):
                    raise ValueError()
            if kind in ('fileAttachment', 'workspaceImage') and 'attachmentId' not in attrs:
                raise ValueError()
            if kind == 'workspaceBookmark' and 'url' not in attrs:
                raise ValueError()
            if kind == 'linkedWorkView' and 'viewId' not in attrs:
                raise ValueError()
            if kind == 'workspacePageLink' and 'pageId' not in attrs:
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
                    if not valid_mark(mark) or mark['type'] in seen: raise ValueError()
                    seen.add(mark['type'])
            elif 'marks' in node:
                raise ValueError()
            if kind in CHILDREN:
                content = node.get('content', [])
                if not isinstance(content, list): raise ValueError()
                if kind not in WORDS and not content: raise ValueError()
                if kind == 'codeBlock' and any(isinstance(child, dict) and 'marks' in child for child in content): raise ValueError()
                if kind == 'workspaceColumns' and not 2 <= len(content) <= MAX_COLUMNS: raise ValueError()
                if kind in ('listItem', 'taskItem', 'workspaceToggle', 'workspaceCallout') and (not isinstance(content[0], dict) or content[0].get('type') != 'paragraph'): raise ValueError()
                if kind == 'workspaceViewTabs' and len(content) > 50: raise ValueError()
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


def link_of(node):
    return next((mark['attrs']['href'] for mark in node.get('marks', []) if mark['type'] == 'link'), None)


def line_text(nodes, addresses=True):
    """The words of one line. The address of a link comes after its words, unless they already are the address."""
    found, words, address = [], '', None
    for node in [*nodes, {}]:
        href = link_of(node) if addresses else None
        if href != address:
            found.append(f'{words} ({address})' if address and words not in (address, address.removeprefix('mailto:')) else words)
            words, address = '', href
        words += '\n' if node.get('type') == 'hardBreak' else node.get('text', '')
    return ''.join(found) + words


def plain_text(value, addresses=True):
    """What a page says. Without `addresses` for what leaves the panel: a link may carry a key."""
    if not value:
        return ''
    def render(node):
        if node['type'] == 'linkedWorkView': return '[Visualização vinculada de tarefas]'
        if node['type'] == 'workspacePageLink': return '[Página vinculada]'
        if node['type'] == 'fileAttachment': return '[PDF anexado à tarefa]'
        if node['type'] == 'workspaceToc': return ''
        children, attrs = node.get('content', []), node.get('attrs', {})
        if node['type'] == 'workspaceBookmark':
            title = attrs.get('title', '')
            return ' '.join(filter(None, [title, (f'({attrs["url"]})' if title else attrs['url']) if addresses else ''])) or '[Marcador de site]'
        if node['type'] == 'workspaceImage':
            caption = line_text(children, addresses)
            return f'[Imagem: {caption}]' if caption else '[Imagem]'
        if node['type'] in WORDS: return line_text(children, addresses)
        separator = ' | ' if node['type'] == 'tableRow' else '\n'
        result = separator.join(render(child) for child in children if child['type'] != 'workspaceToc')
        if node['type'] == 'workspaceCallout' and 'emoji' in attrs: return attrs['emoji'] + ' ' + result
        if node['type'] == 'taskItem':
            return ('[x] ' if node.get('attrs', {}).get('checked', False) else '[ ] ') + result
        return result
    return render(value)


def file_ids(value, kinds=('fileAttachment', 'workspaceImage')):
    if not value:
        return []
    ids = []
    def visit(node):
        if node.get('type') in kinds:
            attachment_id = node.get('attrs', {}).get('attachmentId')
            if attachment_id not in ids:
                ids.append(attachment_id)
        for child in node.get('content', []):
            visit(child)
    visit(value)
    return ids


def without_block_ids(value):
    if isinstance(value, list):
        return [without_block_ids(item) for item in value]
    if isinstance(value, dict):
        return {key: ({name: without_block_ids(item) for name, item in child.items() if name != 'blockId'}
                      if key == 'attrs' and isinstance(child, dict) else without_block_ids(child)) for key, child in value.items()}
    return value


def canonical_document(value, work_id, random_missing=False, legacy_text=''):
    document(value)
    lines = re.split(r'\r\n|\r|\n', legacy_text or '')
    if len(lines) > 100:
        lines = [legacy_text]
    fallback = {'type': 'doc', 'content': [dict(type='paragraph', **({'content': [{'type': 'text', 'text': line}]} if line else {})) for line in lines]}
    result = copy.deepcopy(value) if value is not None else fallback
    def visit(node, path):
        if node['type'] in EDITABLE:
            attrs = node.setdefault('attrs', {})
            if 'blockId' not in attrs:
                attrs['blockId'] = str(uuid4() if random_missing else uuid5(UUID(work_id), 'block:' + '.'.join(map(str, path))))
        for index, child in enumerate(node.get('content', [])):
            visit(child, (*path, index))
    visit(result, ())
    document(result)
    return result


def block_index(value):
    found = {}
    def visit(node, parent=None):
        block_id = node.get('attrs', {}).get('blockId')
        if block_id:
            found[block_id] = (node, parent)
        for child in node.get('content', []):
            visit(child, node)
    visit(value)
    return found
