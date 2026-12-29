/** A page as the person sees it: one line after the other, each at a level. A list is not a line, its items are.
 *  The gestures change the lines, and only the part of the document that became different is replaced, so one undo takes it all back. */
import {Fragment} from '@tiptap/pm/model';
import {NodeSelection, TextSelection} from '@tiptap/pm/state';
import {ReplaceStep} from '@tiptap/pm/transform';

const lists = {bulletList: 'listItem', orderedList: 'listItem', taskList: 'taskItem'};
// What backend/work_document.py accepts, from the page down to its words.
const deepest = 12;

/** A line that can have others inside. Its first paragraph is what is written on it. */
export const holds = node => ['listItem', 'taskItem', 'workspaceToggle', 'workspaceCallout'].includes(node.type.name)
  || node.type.name === 'blockquote' && node.firstChild?.type.name === 'paragraph';
/** Columns are lines too, without words: they are at the first two levels, and nobody picks or moves them, only what they keep. */
export const isFrame = node => ['workspaceColumns', 'workspaceColumn'].includes(node.type.name);
export const wordsOf = ({node}) => holds(node) ? node.firstChild : node.isTextblock ? node : null;
export const startOf = row => row.pos + (holds(row.node) ? 2 : 1);

export function kindOf({node, list}) {
  const name = node.type.name;
  if (name === 'paragraph') return 'text';
  if (name === 'heading') return 'h' + node.attrs.level;
  if (name === 'listItem') return list.type.name === 'orderedList' ? 'ordered' : 'bullet';
  return {taskItem: 'task', workspaceToggle: 'toggle', workspaceCallout: 'callout', codeBlock: 'code'}[name] || (name === 'blockquote' && holds(node) ? 'quote' : '');
}

export function readRows(doc) {
  const rows = [];
  const add = (node, pos, level, list) => {
    const row = {id: node.attrs.blockId, node, pos, level, list};
    rows.push(row);
    if (holds(node)) visit(node, pos + 1, level + 1, 1);
    if (isFrame(node)) {
      row.frame = true;
      visit(node, pos + 1, level + 1, 0);
    }
    return row;
  };
  function visit(parent, start, level, from) {
    let last = null, before = null;
    parent.forEach((node, offset, index) => {
      if (index < from) return;
      if (lists[node.type.name]) {
        node.forEach((item, inner, n) => {
          const row = add(item, start + offset + 1 + inner, level, node);
          // Two lists one after the other stay two for as long as they are neighbours.
          if (!n && before?.type === node.type) row.apart = last.id;
          last = row;
        });
      } else last = add(node, start + offset, level, null);
      before = node;
    });
  }
  visit(doc, 0, 0, 0);
  return rows;
}

/** A column that lost all it had is gone, and one column alone is only the page. */
function frameOf(node, inside) {
  if (node.type.name === 'workspaceColumn') return inside.length ? [node.copy(Fragment.from(inside))] : [];
  if (inside.length < 2) return inside.flatMap(column => column.content.content);
  const same = inside.length === node.childCount;
  return [node.copy(Fragment.from(same ? inside : inside.map(column => column.type.create({...column.attrs, width: null}, column.content))))];
}

/** The column that a line is directly or further inside of, or -1. */
export function columnOf(rows, index) {
  if (index < 0 || rows[index].level < 2) return -1;
  let top = index;
  while (top > 0 && rows[top].level) top--;
  return rows[top].frame ? rows.findLastIndex((row, i) => i < index && row.frame && row.level === 1) : -1;
}

/** The blocks that these lines make. */
export function writeRows(rows) {
  let next = 0;
  const used = new Set();
  function read(level) {
    const found = [];
    let open = null, last = null;
    const shut = () => {
      if (!open) return;
      const {type, attrs} = open.list;
      found.push(type.create(used.has(open.list) ? {...attrs, blockId: null, ...('start' in attrs && {start: 1})} : attrs, open.items));
      used.add(open.list);
      open = null;
    };
    while (next < rows.length && rows[next].level >= level) {
      const row = rows[next++], inside = rows[next]?.level > level ? read(level + 1) : [];
      if (row.frame) {
        shut();
        found.push(...frameOf(row.node, inside));
        last = row;
        continue;
      }
      const node = holds(row.node) ? row.node.copy(Fragment.from([row.node.firstChild, ...inside])) : row.node;
      if (!row.list) {
        shut();
        found.push(node);
      } else {
        if (open && (open.list.type !== row.list.type || row.apart && row.apart === last?.id)) shut();
        open ||= {list: row.list, items: []};
        open.items.push(node);
      }
      last = row;
    }
    shut();
    return found;
  }
  return read(0);
}

const depthOf = node => {
  let deep = 0;
  node.forEach(child => {deep = Math.max(deep, 1 + depthOf(child));});
  return deep;
};

/** Puts the lines in the document of `tr`. False when the page would become deeper than it can be saved. */
export function applyRows(tr, rows) {
  let level = -1, above = null, within = false;
  const fitted = rows.map(row => {
    level = Math.min(row.level, above ? level + (holds(above.node) || isFrame(above.node)) : 0);
    // Between two columns there is no place for a line: it goes out of them.
    if (within && level === 1 && !row.frame) level = 0;
    if (!level) within = Boolean(row.frame);
    return above = level === row.level ? row : {...row, level};
  });
  const {schema} = tr.doc.type;
  const content = writeRows(fitted);
  const next = tr.doc.copy(Fragment.from(content.length ? content : [schema.nodes.paragraph.create({blockId: crypto.randomUUID()})]));
  if (depthOf(next) > Math.max(deepest, depthOf(tr.doc))) return false;
  const start = tr.doc.content.findDiffStart(next.content);
  if (start === null) return true;
  let {a, b} = tr.doc.content.findDiffEnd(next.content);
  const overlap = start - Math.min(a, b);
  if (overlap > 0) {
    a += overlap;
    b += overlap;
  }
  tr.step(new ReplaceStep(start, a, next.slice(start, b)));
  return true;
}

/** The line where a position is, the innermost one. */
export const rowAt = (rows, pos) => rows.findLast(row => row.pos <= pos && pos < row.pos + row.node.nodeSize);
export const endOf = (rows, index) => {
  const end = rows.findIndex((row, i) => i > index && row.level <= rows[index].level);
  return end < 0 ? rows.length : end;
};

export function selectRow(tr, row, offset = null) {
  const words = wordsOf(row);
  return tr.setSelection(offset === null || !words ? NodeSelection.create(tr.doc, row.pos)
    : TextSelection.create(tr.doc, startOf(row) + Math.min(offset, words.content.size)));
}

/** The same block again, with names of its own. */
export function copyOf(node) {
  const attrs = 'blockId' in node.attrs ? {...node.attrs, blockId: crypto.randomUUID()} : node.attrs;
  if (node.isText) return node;
  const children = [];
  node.forEach(child => children.push(copyOf(child)));
  return node.type.create(attrs, children, node.marks);
}

/** The line as another kind of block: same words, same name, same color. */
export function turned(row, kind) {
  const {schema} = row.node.type, {nodes} = schema, was = kindOf(row);
  let words = wordsOf(row);
  // A line break is a letter in a code, and a node everywhere else.
  if (kind === 'code' && was !== 'code') {
    const plain = words.textBetween(0, words.content.size, '', node => node.type.name === 'hardBreak' ? '\n' : ' ');
    words = nodes.codeBlock.create(null, plain ? schema.text(plain) : null);
  } else if (was === 'code' && kind !== 'code') {
    const parts = words.textContent.split('\n').flatMap((part, i) => [...(i ? [nodes.hardBreak.create()] : []), ...(part ? [schema.text(part)] : [])]);
    words = nodes.paragraph.create(null, parts);
  }
  const {blockId} = row.node.attrs, attrs = {blockId, color: row.node.attrs.color ?? words.attrs.color ?? null};
  // The gray of a callout is of the callout, not of the words.
  if (was === 'callout' && attrs.color === 'gray_background') attrs.color = null;
  if (kind === 'code') return {...row, list: null, node: nodes.codeBlock.create({blockId}, words.content)};
  if (kind === 'text') return {...row, list: null, node: nodes.paragraph.create(attrs, words.content)};
  if (/^h\d$/.test(kind)) return {...row, list: null, node: nodes.heading.create({...attrs, level: Number(kind[1])}, words.content)};
  const [type, list] = {
    bullet: ['listItem', 'bulletList'], ordered: ['listItem', 'orderedList'], task: ['taskItem', 'taskList'],
    toggle: ['workspaceToggle'], quote: ['blockquote'], callout: ['workspaceCallout'],
  }[kind];
  if (type === 'workspaceCallout') Object.assign(attrs, {emoji: '💡', color: attrs.color || 'gray_background'});
  const inner = nodes.paragraph.create({blockId: holds(row.node) ? words.attrs.blockId : crypto.randomUUID()}, words.content);
  return {...row, apart: null, list: list ? {type: nodes[list], attrs: {blockId: crypto.randomUUID()}} : null, node: nodes[type].create(attrs, inner)};
}

/** The ways of changing the lines. Each gives the new ones, or null when there is nothing to do. `index` is the line it starts from. */
export const changes = {
  remove: (rows, index) => rows.toSpliced(index, endOf(rows, index) - index),

  duplicate(rows, index) {
    const end = endOf(rows, index);
    return rows.toSpliced(end, 0, ...rows.slice(index, end).map(row => {
      const node = copyOf(row.node);
      return {...row, node, id: node.attrs.blockId, apart: null};
    }));
  },

  /** Puts the line beside another one of the page, in columns made for both, or in a new column after the one of `target`. */
  beside(rows, index, target, {most, schema}) {
    const at = rows.findIndex(({id}) => id === target), {workspaceColumns, workspaceColumn} = schema.nodes;
    const end = endOf(rows, index), taken = rows.slice(index, end);
    if (at < 0 || at >= index && at < end) return null;
    const frame = (type, level) => {
      const node = type.create({blockId: crypto.randomUUID()});
      return {id: node.attrs.blockId, node, level, list: null, frame: true};
    };
    const own = [frame(workspaceColumn, 1), ...taken.map(row => ({...row, level: row.level - taken[0].level + 2, apart: null}))];
    const column = columnOf(rows, at);
    if (column < 0) {
      let top = at;
      while (rows[top].level) top--;
      const last = endOf(rows, top);
      if (rows[top].frame || index > top && index < last) return null;
      const first = rows.slice(top, last).map(row => ({...row, level: row.level + 2}));
      const next = rows.toSpliced(top, last - top, frame(workspaceColumns, 0), frame(workspaceColumn, 1), ...first, ...own);
      return next.filter(row => !taken.includes(row));
    }
    let top = column;
    while (rows[top].level) top--;
    const last = endOf(rows, column), whole = rows.slice(top, endOf(rows, top));
    // A column that only has what is leaving is not counted: it goes away.
    const staying = whole.filter((row, i) => row.frame && row.level === 1 && whole.slice(i + 1, endOf(whole, i)).some(inner => !taken.includes(inner)));
    if (staying.length >= most) return null;
    return rows.toSpliced(last, 0, ...own).filter(row => !taken.includes(row));
  },

  /** To the end of the column beside, at the left (-1) or at the right (1). */
  across(rows, index, by) {
    const column = columnOf(rows, index);
    if (column < 0) return null;
    let next = column + by;
    while (rows[next]?.level > 1) next += by;
    if (rows[next]?.level !== 1 || !rows[next].frame) return null;
    return changes.move(rows, index, {after: rows[endOf(rows, next) - 1].id, level: 2});
  },

  /** `after` is the line above the new place, or null for the beginning. */
  move(rows, index, {after, level}) {
    const end = endOf(rows, index), taken = rows.slice(index, end), rest = rows.toSpliced(index, end - index);
    const at = after ? rest.findIndex(row => row.id === after) + 1 : 0;
    if (after && !at) return null;
    const step = level - rows[index].level;
    return rest.toSpliced(at, 0, ...taken.map(row => ({...row, level: row.level + step, apart: null})));
  },

  up(rows, index) {
    const {level} = rows[index];
    let above = index - 1;
    while (above >= 0 && rows[above].level > level) above--;
    if (above < 0) return null;
    if (rows[above].level < level && rows[above].frame) {
      // The first of a column goes out, to above all of them.
      const top = rows.findLastIndex((row, i) => i < index && !row.level);
      return changes.move(rows, index, {after: rows[top - 1]?.id ?? null, level: 0});
    }
    return changes.move(rows, index, {after: rows[above - 1]?.id ?? null, level: rows[above].level});
  },

  down(rows, index) {
    const end = endOf(rows, index), {level} = rows[index];
    if (rows[end]?.level === level) return changes.move(rows, index, {after: rows[endOf(rows, end) - 1].id, level});
    if (level === 2 && columnOf(rows, index) >= 0) {
      const top = rows.findLastIndex((row, i) => i < index && !row.level), last = rows[endOf(rows, top) - 1];
      return changes.move(rows, index, {after: last.id === rows[end - 1].id ? rows[index - 1].id : last.id, level: 0});
    }
    // The last one inside its parent leaves it, and goes right below it.
    return level ? changes.move(rows, index, {after: rows[index - 1].id, level: level - 1}) : null;
  },

  indent(rows, index) {
    const above = rows[index - 1], {level} = rows[index];
    if (!above || above.level < level || above.level === level && !holds(above.node)) return null;
    return rows.map((row, i) => i >= index && i < endOf(rows, index) ? {...row, level: row.level + 1, apart: null} : row);
  },

  outdent(rows, index) {
    const {level, node} = rows[index], end = endOf(rows, index);
    if (!level || level === 2 && columnOf(rows, index) >= 0) return null;
    let stop = end;
    while (rows[stop]?.level >= level) stop++;
    const taken = rows.slice(index, end).map(row => ({...row, level: row.level - 1, apart: null})), after = rows.slice(end, stop);
    // What came after it in the same parent goes inside it, or stays in the parent when nothing fits inside.
    return [...rows.slice(0, index), ...(holds(node) ? [...taken, ...after] : [...after, ...taken]), ...rows.slice(stop)];
  },

  turn(rows, index, kind) {
    const row = rows[index];
    if (!kindOf(row) || kindOf(row) === kind) return null;
    const made = turned(row, kind), step = holds(row.node) && !holds(made.node) ? 1 : 0;
    return rows.map((other, i) => i === index ? made : step && i > index && i < endOf(rows, index) ? {...other, level: other.level - 1} : other);
  },

  color(rows, index, color) {
    const row = rows[index];
    if (!('color' in row.node.attrs)) return null;
    return rows.with(index, {...row, node: row.node.type.create({...row.node.attrs, color}, row.node.content, row.node.marks)});
  },
};
