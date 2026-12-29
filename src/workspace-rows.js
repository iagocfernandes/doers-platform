/** A page as the person sees it: one line after the other, each at a level. A list is not a line, its items are.
 *  The gestures change the lines, and only the part of the document that became different is replaced, so one undo takes it all back. */
import {Fragment} from '@tiptap/pm/model';
import {NodeSelection, TextSelection} from '@tiptap/pm/state';
import {ReplaceStep} from '@tiptap/pm/transform';

const lists = {bulletList: 'listItem', orderedList: 'listItem', taskList: 'taskItem'};
// What backend/work_document.py accepts, from the page down to its words.
const deepest = 12;

/** A line that can have others inside. Its first paragraph is what is written on it. */
export const holds = node => ['listItem', 'taskItem', 'workspaceToggle'].includes(node.type.name)
  || node.type.name === 'blockquote' && node.firstChild?.type.name === 'paragraph';
export const wordsOf = ({node}) => holds(node) ? node.firstChild : node.isTextblock ? node : null;
export const startOf = row => row.pos + (holds(row.node) ? 2 : 1);

export function kindOf({node, list}) {
  const name = node.type.name;
  if (name === 'paragraph') return 'text';
  if (name === 'heading') return 'h' + node.attrs.level;
  if (name === 'listItem') return list.type.name === 'orderedList' ? 'ordered' : 'bullet';
  return {taskItem: 'task', workspaceToggle: 'toggle'}[name] || (name === 'blockquote' && holds(node) ? 'quote' : '');
}

export function readRows(doc) {
  const rows = [];
  const add = (node, pos, level, list) => {
    const row = {id: node.attrs.blockId, node, pos, level, list};
    rows.push(row);
    if (holds(node)) visit(node, pos + 1, level + 1, 1);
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
  let level = -1, above = null;
  const fitted = rows.map(row => {
    level = Math.min(row.level, above ? level + holds(above.node) : 0);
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
  const words = wordsOf(row), {nodes} = row.node.type.schema;
  const {blockId} = row.node.attrs, attrs = {blockId, color: row.node.attrs.color ?? words.attrs.color ?? null};
  if (kind === 'text') return {...row, list: null, node: nodes.paragraph.create(attrs, words.content)};
  if (/^h\d$/.test(kind)) return {...row, list: null, node: nodes.heading.create({...attrs, level: Number(kind[1])}, words.content)};
  const [type, list] = {
    bullet: ['listItem', 'bulletList'], ordered: ['listItem', 'orderedList'], task: ['taskItem', 'taskList'],
    toggle: ['workspaceToggle'], quote: ['blockquote'],
  }[kind];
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
    return changes.move(rows, index, {after: rows[above - 1]?.id ?? null, level: rows[above].level});
  },

  down(rows, index) {
    const end = endOf(rows, index), {level} = rows[index];
    if (rows[end]?.level === level) return changes.move(rows, index, {after: rows[endOf(rows, end) - 1].id, level});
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
    if (!level) return null;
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
