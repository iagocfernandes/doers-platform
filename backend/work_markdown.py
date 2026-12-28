"""Text with the usual marks, as an agent writes it, turned into the blocks of a page."""
import re

MAX_LISTS = 4  # Deeper lists would pass the depth a page accepts.
MAX_CELLS = 20
UUID = '[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}'
FENCE = re.compile(r'\s*(```|~~~)')
HEADING = re.compile(r'\s{0,3}(#{1,6})\s+(.+?)\s*#*\s*$')
RULE = re.compile(r'\s{0,3}([-*_])(?:\s*\1){2,}\s*$')
QUOTE = re.compile(r'\s{0,3}>\s?(.*)$')
ITEM = re.compile(r'(\s*)([-*+]|\d{1,4}[.)])\s+(.*)$')
CHECK = re.compile(r'\[([ xX])\]\s+(.*)$')
TABLE = re.compile(r'\s*\|?\s*:?-+:?\s*(?:\|\s*:?-+:?\s*)*\|?\s*$')
PAGE = re.compile(rf'\s*(?:\[[^\[\]\n]+\]\(\S*#work/pages/({UUID})\)|\S*#work/pages/({UUID}))\s*$')
INLINE = re.compile(r'\\(?P<plain>[\\`*_~\[\]()#|>+.!-])|`(?P<code>[^`]+)`|\[(?P<label>[^\[\]\n]+)\]\((?P<url>[^\s()]+(?:\([^\s()]*\)[^\s()]*)*)\)'
                    r'|\*\*(?=\S)(?P<bold>.+?)(?<=\S)\*\*|~~(?=\S)(?P<strike>.+?)(?<=\S)~~'
                    r'|(?<![\w*])\*(?=[^\s*])(?P<star>[^*]+?)(?<=\S)\*(?![\w*])|(?<!\w)_(?=[^\s_])(?P<line>[^_]+?)(?<=\S)_(?!\w)')


def inline(value, marks=()):
    """Text nodes of one line. A page has no mark for links, so the address stays readable beside its words."""
    found, last = [], 0

    def add(text, kinds=marks):
        if text:
            found.append({'type': 'text', 'text': text} | ({'marks': [{'type': kind} for kind in kinds]} if kinds else {}))
    for match in INLINE.finditer(value):
        add(value[last:match.start()])
        last, kind = match.end(), match.lastgroup
        if kind == 'plain':
            add(match['plain'])
        elif kind == 'code':
            add(match['code'], (*marks, 'code') if 'code' not in marks else marks)
        elif kind == 'url':
            add(match['label'] if match['label'] == match['url'] else f"{match['label']} ({match['url']})")
        else:
            mark = {'star': 'italic', 'line': 'italic'}.get(kind, kind)
            found.extend(inline(match[kind], marks if mark in marks else (*marks, mark)))
    add(value[last:])
    return found


def paragraph(lines, kind='paragraph', **attrs):
    content = []
    for index, line in enumerate(lines):
        content += ([{'type': 'hardBreak'}] if index else []) + (line if isinstance(line, list) else inline(line.strip()))
    return {'type': kind} | ({'attrs': attrs} if attrs else {}) | ({'content': content} if content else {})


def cells(line):
    return [cell.strip().replace('\\|', '|') for cell in re.split(r'(?<!\\)\|', re.sub(r'(?<!\\)\|$', '', line.strip().removeprefix('|')))]


def table(rows):
    """One table, or several with the same header when there are more rows than a page accepts in one."""
    width = len(rows[0])
    rows = [(row + [''] * width)[:width] for row in rows]
    line = lambda row, kind: {'type': 'tableRow', 'content': [{'type': kind, 'content': [paragraph([cell])]} for cell in row]}
    body = rows[1:] or [[''] * width]
    return [{'type': 'table', 'content': [line(rows[0], 'tableHeader'), *(line(row, 'tableCell') for row in body[start:start + MAX_CELLS - 1])]}
            for start in range(0, len(body), MAX_CELLS - 1)]


def starts_table(lines, index):
    return ('|' in lines[index] and index + 1 < len(lines) and '|' in lines[index + 1] and TABLE.match(lines[index + 1]) is not None
            and len(cells(lines[index])) == len(cells(lines[index + 1])) <= MAX_CELLS)


def starts_block(lines, index):
    line = lines[index]
    return any(shape.match(line) for shape in (FENCE, HEADING, RULE, QUOTE, ITEM, PAGE)) or starts_table(lines, index)


def items(lines, index, level):
    """The list that starts here, with what is written under each item, and the line after it."""
    indent = lambda line: len(line) - len(line.lstrip())
    base, order = indent(lines[index]), ITEM.match(lines[index])[2]
    kind = 'taskList' if not order[0].isdigit() and CHECK.match(ITEM.match(lines[index])[3]) else 'orderedList' if order[0].isdigit() else 'bulletList'
    content = []
    while index < len(lines):
        found = ITEM.match(lines[index])
        if not found or indent(lines[index]) > base + 1 or indent(lines[index]) < base or RULE.match(lines[index]):
            break
        check = CHECK.match(found[3])
        if kind != ('taskList' if check and not found[2][0].isdigit() else 'orderedList' if found[2][0].isdigit() else 'bulletList'):
            break
        index += 1
        under = []
        while index < len(lines):
            line, after = lines[index], next((n for n in range(index, len(lines)) if lines[n].strip()), None)
            if after is None or indent(lines[after]) <= base + (after == index and bool(ITEM.match(line))):
                break
            under.append(line)
            index += 1
        while index < len(lines) and not lines[index].strip():
            after = next((n for n in range(index, len(lines)) if lines[n].strip()), None)
            if after is None or not ITEM.match(lines[after]) or indent(lines[after]) != base:
                break
            index = after
        least = min((indent(line) for line in under if line.strip()), default=0)
        under = [line[least:] for line in under]
        text = check[2] if kind == 'taskList' else found[3]
        below = [] if not any(line.strip() for line in under) else (
            blocks(under, level + 1) if level < MAX_LISTS else [paragraph([line for line in under if line.strip()])])
        content.append({'type': 'taskItem' if kind == 'taskList' else 'listItem', 'content': [paragraph([text]), *below]} |
                       ({'attrs': {'checked': check[1] != ' '}} if kind == 'taskList' else {}))
    start = int(order[:-1]) if kind == 'orderedList' else 1
    return {'type': kind, 'content': content} | ({'attrs': {'start': start}} if start > 1 else {}), index


def blocks(lines, level=1):
    found, index = [], 0
    while index < len(lines):
        line = lines[index]
        if not line.strip():
            index += 1
        elif fence := FENCE.match(line):
            end = next((n for n in range(index + 1, len(lines)) if lines[n].strip().startswith(fence[1])), len(lines))
            code = [[{'type': 'text', 'text': row, 'marks': [{'type': 'code'}]}] if row else [] for row in lines[index + 1:end]]
            found += [paragraph(code)] if code else []
            index = end + 1
        elif page := PAGE.match(line):
            found.append({'type': 'workspacePageLink', 'attrs': {'pageId': page[1] or page[2]}})
            index += 1
        elif heading := HEADING.match(line):
            found.append(paragraph([heading[2]], 'heading', level=min(len(heading[1]), 3)))
            index += 1
        elif RULE.match(line):
            found.append({'type': 'horizontalRule'})
            index += 1
        elif starts_table(lines, index):
            end = next((n for n in range(index + 2, len(lines)) if '|' not in lines[n]), len(lines))
            found += table([cells(row) for row in (line, *lines[index + 2:end])])
            index = end
        elif QUOTE.match(line):
            end = next((n for n in range(index, len(lines)) if not QUOTE.match(lines[n])), len(lines))
            inside = [QUOTE.match(row)[1] for row in lines[index:end]]
            inside = blocks(inside, level + 1) if level < MAX_LISTS else [paragraph(inside)]
            found += [{'type': 'blockquote', 'content': inside}] if inside else []
            index = end
        elif ITEM.match(line):
            block, index = items(lines, index, level)
            found.append(block)
        else:
            end = next((n for n in range(index + 1, len(lines)) if not lines[n].strip() or starts_block(lines, n)), len(lines))
            found.append(paragraph(lines[index:end]))
            index = end
    return found


def from_markdown(value):
    """The document of a page, or None for an empty text."""
    clean = ''.join(char for char in value.replace('\r\n', '\n').replace('\r', '\n').expandtabs(4)
                    if (ord(char) >= 32 or char == '\n') and not 0xD800 <= ord(char) <= 0xDFFF)
    content = blocks(clean.split('\n'))
    return {'type': 'doc', 'content': content} if content else None
