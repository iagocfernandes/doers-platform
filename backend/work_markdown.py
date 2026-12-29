"""Text with the usual marks, as an agent writes it, turned into the blocks of a page.

Every step reads the text a fixed number of times: this runs inside the panel, and a long line must not hold it.
What is not a mark stays as written, so nothing the agent wrote disappears; only the language of a code block does.
"""
import re

from backend.work_document import safe_link

MAX_LISTS = 4  # Deeper lists would pass the depth a page accepts.
MAX_CELLS = 20
FENCE = re.compile(r' *(`{3,}|~{3,}) *[\w+#.-]*$')
HEADING = re.compile(r' {0,3}(#{1,6}) +(\S.*)$')
QUOTE = re.compile(r' {0,3}> ?(.*)$')
ITEM = re.compile(r' *([-*+]|\d{1,4}[.)]) +(\S.*)$')
CHECK = re.compile(r'\[([ xX])\] +(\S.*)$')
DASHES = re.compile(r':?-+:?')
# Only the short address, the one the cards of this panel have: a complete one may be of another place.
PAGE = re.compile(r' *(?:\[[^\[\]]+\]\(#work/pages/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})\)|#work/pages/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})) *$')
TOKEN = re.compile(r'\\(?P<plain>[\\`*_~\[\]()#|>+.!-])|(?P<ticks>`{2,3})(?P<inner>[^`]+(?:`[^`]+)*)(?P=ticks)(?!`)|`(?P<code>[^`]+)`(?!`)'
                   r'|\[(?P<label>[^\[\]]+)\]\((?P<url>[^\s()]+(?:\([^\s()]*\)[^\s()]*)*)\)'
                   r'|(?P<address>https?://[^\s<>]+)|(?P<mark>\*{1,3}|~~|_+)')
MARKS = {'***': ('bold', 'italic'), '**': ('bold',), '*': ('italic',), '_': ('italic',), '~~': ('strike',)}


def mark_of(kind):
    return {'type': kind} if isinstance(kind, str) else {'type': kind[0], 'attrs': {'href': kind[1]}}


def without_links(node):
    """The same blocks with each address written beside its words: a page has room for more text than links."""
    found = {**node, **({'content': [without_links(child) for child in node['content']]} if 'content' in node else {})}
    link = next((mark for mark in node.get('marks', ()) if mark['type'] == 'link'), None)
    if link:
        href, marks = link['attrs']['href'], [mark for mark in node['marks'] if mark is not link]
        found['text'] = node['text'] if node['text'] == href else f"{node['text']} ({href})"
        found.pop('marks')
        found |= {'marks': marks} if marks else {}
    return found


def inline(value):
    """Text nodes of one line. An address that a page does not accept as a link stays readable beside its words."""
    pieces, marks, position = [], [], 0  # (text, own marks), and (piece, mark, may open, may close)
    while match := TOKEN.search(value, position):
        if match.start() > position:
            pieces.append((value[position:match.start()], ()))
        position, kind = match.end(), match.lastgroup
        if kind == 'plain':
            pieces.append((match['plain'], ()))
        elif code := match['code'] or match['inner']:
            pieces.append((code, ('code',)))
        elif match['url'] is not None:
            if safe_link(match['url']):
                pieces.append((match['label'], (('link', match['url']),)))
            else:
                pieces.append((match['label'] if match['label'] == match['url'] else f"{match['label']} ({match['url']})", ()))
        elif match['address'] is not None:
            address = match['address'].rstrip('*_~.,;:!?)"\'')
            position = match.start() + len(address)
            pieces.append((address, (('link', address),) if safe_link(address) else ()))
        else:
            before, after = value[match.start() - 1:match.start()], value[position:position + 1]
            if match['mark'] in MARKS:
                marks.append((len(pieces), match['mark'], bool(after.strip()) and not before.isalnum(), bool(before.strip()) and not after.isalnum()))
            pieces.append((match['mark'], ()))
    pieces.append((value[position:], ()))
    # Each mark has at most one start waiting. The end of one drops the starts that came after it: they stay as text.
    opened, starts, ends = [], {}, {}
    for index, mark, opens, closes in marks:
        waiting = next((n for n, (_, kind) in enumerate(opened) if kind == mark), None)
        if closes and waiting is not None and index > opened[waiting][0] + 1:
            starts[opened[waiting][0]] = ends[index] = mark
            del opened[waiting:]
        elif opens:
            if waiting is not None:
                del opened[waiting]
            opened.append((index, mark))
    found, active = [], []
    for index, (text, own) in enumerate(pieces):
        if index in starts:
            active.append(starts[index])
        elif index in ends:
            active.remove(ends[index])
        elif text:
            kinds = list(dict.fromkeys([kind for mark in active for kind in MARKS[mark]] + list(own)))
            if found and found[-1][1] == kinds:
                found[-1][0].append(text)
            else:
                found.append(([text], kinds))
    return [{'type': 'text', 'text': ''.join(texts)} | ({'marks': [mark_of(kind) for kind in kinds]} if kinds else {}) for texts, kinds in found]


def paragraph(lines, kind='paragraph', **attrs):
    content = []
    for index, line in enumerate(lines):
        content += ([{'type': 'hardBreak'}] if index else []) + (line if isinstance(line, list) else inline(line.strip()))
    return {'type': kind} | ({'attrs': attrs} if attrs else {}) | ({'content': content} if content else {})


def cells(line):
    line = line.strip().removeprefix('|')
    line = line[:-1] if line.endswith('|') and not line.endswith('\\|') else line
    return [cell.strip().replace('\\|', '|') for cell in re.split(r'(?<!\\)\|', line)]


def table(rows):
    """One table, or several with the same header when there are more rows than a page accepts in one."""
    width = min(len(rows[0]), MAX_CELLS)  # A longer row keeps what is left over in its last cell.
    rows = [row + [''] * (width - len(row)) if len(row) <= width else [*row[:width - 1], ' | '.join(row[width - 1:])] for row in rows]
    line = lambda row, kind: {'type': 'tableRow', 'content': [{'type': kind, 'content': [paragraph([cell])]} for cell in row]}
    body = rows[1:] or [[''] * width]
    return [{'type': 'table', 'content': [line(rows[0], 'tableHeader'), *(line(row, 'tableCell') for row in body[start:start + MAX_CELLS - 1])]}
            for start in range(0, len(body), MAX_CELLS - 1)]


def starts_table(lines, index):
    if '|' not in lines[index] or index + 1 == len(lines) or '|' not in lines[index + 1]:
        return False
    rule = cells(lines[index + 1])
    return all(DASHES.fullmatch(cell) for cell in rule) and len(rule) == len(cells(lines[index]))


def is_rule(line):
    signs = ''.join(line.split())
    return len(signs) >= 3 and signs[0] in '-*_' and not signs.strip(signs[0]) and indent(line) < 4


def starts_block(lines, index):
    line = lines[index]
    return is_rule(line) or any(shape.match(line) for shape in (FENCE, HEADING, QUOTE, ITEM, PAGE)) or starts_table(lines, index)


def indent(line):
    return len(line) - len(line.lstrip())


def list_kind(found):
    return 'orderedList' if found[1][0].isdigit() else 'taskList' if CHECK.match(found[2]) else 'bulletList'


def items(lines, written, index, level):
    """The list that starts here, with what is written under each item, and the line after it.

    `written` has, for each line, the first one from it on that is not empty.
    """
    base, first = indent(lines[index]), ITEM.match(lines[index])
    kind, content, end = list_kind(first), [], len(lines)
    while index < end:
        found = ITEM.match(lines[index])
        if not found or not base <= indent(lines[index]) <= base + 1 or is_rule(lines[index]) or list_kind(found) != kind:
            break
        index += 1
        under = []
        while index < end and written[index] < end:
            line = lines[written[index]]
            # Right below, one space more is still the same list; after an empty line, any space belongs to the item.
            if indent(line) <= base + (written[index] == index and ITEM.match(line) is not None):
                break
            under += lines[index:written[index] + 1]
            index = written[index] + 1
        if index < end and written[index] < end and ITEM.match(lines[written[index]]) and indent(lines[written[index]]) == base:
            index = written[index]
        least = min((indent(line) for line in under if line.strip()), default=0)
        under = [line[least:] for line in under]
        check = CHECK.match(found[2]) if kind == 'taskList' else None
        below = [] if not under else blocks(under, level + 1) if level < MAX_LISTS else [paragraph([line for line in under if line.strip()])]
        content.append({'type': 'taskItem' if check else 'listItem', 'content': [paragraph([check[2] if check else found[2]]), *below]} |
                       ({'attrs': {'checked': check[1] != ' '}} if check else {}))
    start = int(first[1][:-1]) if kind == 'orderedList' else 1
    return {'type': kind, 'content': content} | ({'attrs': {'start': start}} if start > 1 else {}), index


def heading(found):
    words = found[2].rstrip()
    bare = words.rstrip('#')  # Closing signs come after a space: "C#" is a name.
    words = bare.rstrip() if bare.endswith(' ') else words
    return paragraph([words], 'heading', level=min(len(found[1]), 3))


def blocks(lines, level=1):
    found, index, end = [], 0, len(lines)
    written = [end] * end
    for n in range(end - 1, -1, -1):
        written[n] = n if lines[n].strip() else written[n + 1] if n + 1 < end else end
    until = lambda start, stop: next((n for n in range(start, end) if stop(n)), end)  # noqa: E731
    while index < end:
        line = lines[index]
        if not line.strip():
            index = written[index]
        elif fence := FENCE.match(line):
            close = until(index + 1, lambda n: lines[n].strip().startswith(fence[1]) and not lines[n].strip().strip(fence[1][0]))
            code = [[{'type': 'text', 'text': row, 'marks': [{'type': 'code'}]}] if row else [] for row in lines[index + 1:close]]
            found += [paragraph(code)] if code else []
            index = close + 1
        elif page := PAGE.match(line):
            found.append({'type': 'workspacePageLink', 'attrs': {'pageId': page[1] or page[2]}})
            index += 1
        elif title := HEADING.match(line):
            found.append(heading(title))
            index += 1
        elif is_rule(line):
            found.append({'type': 'horizontalRule'})
            index += 1
        elif starts_table(lines, index):
            close = until(index + 2, lambda n: '|' not in lines[n])
            found += table([cells(row) for row in (line, *lines[index + 2:close])])
            index = close
        elif QUOTE.match(line):
            close = until(index, lambda n: not QUOTE.match(lines[n]))
            inside = [QUOTE.match(row)[1] for row in lines[index:close]]
            inside = blocks(inside, level + 1) if level < MAX_LISTS else [paragraph(inside)]
            found += [{'type': 'blockquote', 'content': inside}] if inside else []
            index = close
        elif ITEM.match(line):
            block, index = items(lines, written, index, level)
            found.append(block)
        else:
            close = until(index + 1, lambda n: not lines[n].strip() or starts_block(lines, n))
            found.append(paragraph(lines[index:close]))
            index = close
    return found


def from_markdown(value):
    """The document of a page, or None for an empty text."""
    clean = ''.join(char for char in value.replace('\r\n', '\n').replace('\r', '\n').expandtabs(4)
                    if (ord(char) >= 32 or char == '\n') and not 0xD800 <= ord(char) <= 0xDFFF)
    content = blocks(clean.split('\n'))
    return {'type': 'doc', 'content': content} if content else None
