/** The lines of a page: every way of changing them keeps the words, the names and the shape of what was not touched. */
import assert from 'node:assert/strict';
import test from 'node:test';
import {getSchema} from '@tiptap/core';
import {TaskItem, TaskList} from '@tiptap/extension-list';
import {TableKit} from '@tiptap/extension-table';
import {EditorState} from '@tiptap/pm/state';
import StarterKit from '@tiptap/starter-kit';
import {pageFormats} from '../src/page-formats.js';
import {PageBlockIdentity, identifyBlocks} from '../src/task-page-blocks.js';
import {applyRows, changes, endOf, kindOf, readRows} from '../src/workspace-rows.js';
import {WorkspaceToggle} from '../src/workspace-sections.js';

const schema = getSchema([PageBlockIdentity, WorkspaceToggle, ...pageFormats({authoring: true}),
  StarterKit.configure({link: false, underline: false, code: false, codeBlock: false}), TaskList, TaskItem.configure({nested: true}), TableKit]);
const p = (text = '') => ({type: 'paragraph', ...(text && {content: [{type: 'text', text}]})});
const h = (level, text) => ({...p(text), type: 'heading', attrs: {level}});
const item = (text, ...inside) => ({type: 'listItem', content: [p(text), ...inside]});
const ul = (...content) => ({type: 'bulletList', content}), ol = (...content) => ({type: 'orderedList', attrs: {start: 3}, content});
const todo = (...content) => ({type: 'taskList', content: content.map(node => ({...node, type: 'taskItem', attrs: {checked: true}}))});
const toggle = (text, ...inside) => ({type: 'workspaceToggle', content: [p(text), ...inside]});
const quote = (...content) => ({type: 'blockquote', content});
const table = {type: 'table', content: [{type: 'tableRow', content: [{type: 'tableCell', content: [p('célula')]}]}]};
const page = (...content) => schema.nodeFromJSON(identifyBlocks({type: 'doc', content}));
const words = row => (row.node.isTextblock ? row.node : row.node.firstChild || row.node).textContent;
const shape = doc => readRows(doc).map(row => '.'.repeat(row.level) + (kindOf(row) || row.node.type.name) + ' ' + words(row)).join('\n');
const at = (doc, text) => readRows(doc).findIndex(row => words(row) === text);
function change(doc, name, text, ...rest) {
  const rows = changes[name](readRows(doc), at(doc, text), ...rest);
  if (!rows) return null;
  const tr = EditorState.create({doc}).tr;
  assert.equal(applyRows(tr, rows), true);
  tr.doc.check();
  return tr.doc;
}
const after = (doc, name, text, ...rest) => {
  const found = change(doc, name, text, ...rest);
  return found && shape(found);
};

test('reads lists as their items, at their levels', () => {
  const doc = page(p('a'), ul(item('b', ul(item('c')), p('d')), item('e')), quote(p('f'), p('g')), toggle('h', todo(item('i'))), table, {type: 'horizontalRule'});
  assert.equal(shape(doc), 'text a\nbullet b\n.bullet c\n.text d\nbullet e\nquote f\n.text g\ntoggle h\n.task i\ntable célula\nhorizontalRule ');
});

test('moves with what is inside, and by level', () => {
  const doc = page(p('a'), ul(item('b', ul(item('c'))), item('d')), h(1, 'e'));
  assert.equal(after(doc, 'up', 'b'), 'bullet b\n.bullet c\ntext a\nbullet d\nh1 e');
  assert.equal(after(doc, 'down', 'b'), 'text a\nbullet d\nbullet b\n.bullet c\nh1 e');
  assert.equal(after(doc, 'down', 'c'), 'text a\nbullet b\nbullet c\nbullet d\nh1 e');
  assert.equal(after(doc, 'up', 'c'), 'text a\nbullet c\nbullet b\nbullet d\nh1 e');
  assert.equal(after(doc, 'up', 'a'), null);
  assert.equal(after(doc, 'down', 'e'), null);
  const {id} = readRows(doc)[at(doc, 'c')];
  assert.equal(after(doc, 'move', 'e', {after: id, level: 1}), 'text a\nbullet b\n.bullet c\n.h1 e\nbullet d');
  assert.equal(after(doc, 'move', 'e', {after: null, level: 0}), 'h1 e\ntext a\nbullet b\n.bullet c\nbullet d');
});

test('steps in and out', () => {
  const doc = page(ul(item('a'), item('b'), item('c')), toggle('t'), p('x'), p('y'));
  const inside = change(doc, 'indent', 'b');
  assert.equal(shape(inside), 'bullet a\n.bullet b\nbullet c\ntoggle t\ntext x\ntext y');
  assert.equal(after(change(inside, 'indent', 'c'), 'outdent', 'b'), 'bullet a\nbullet b\n.bullet c\ntoggle t\ntext x\ntext y');
  assert.equal(after(doc, 'indent', 'a'), null);
  assert.equal(after(doc, 'indent', 'y'), null);
  assert.equal(after(change(change(doc, 'indent', 'x'), 'indent', 'y'), 'outdent', 'x'), 'bullet a\nbullet b\nbullet c\ntoggle t\n.text y\ntext x');
});

test('turns one kind into another without losing what is inside', () => {
  const doc = page(ol(item('a'), item('b', ul(item('c'))), item('d')), quote(p('f'), p('g')));
  assert.equal(after(doc, 'turn', 'b', 'h2'), 'ordered a\nh2 b\nbullet c\nordered d\nquote f\n.text g');
  assert.equal(after(doc, 'turn', 'b', 'toggle'), 'ordered a\ntoggle b\n.bullet c\nordered d\nquote f\n.text g');
  assert.equal(after(doc, 'turn', 'f', 'text'), 'ordered a\nordered b\n.bullet c\nordered d\ntext f\ntext g');
  const split = change(doc, 'turn', 'b', 'text');
  assert.deepEqual([split.firstChild.attrs.start, split.child(3).attrs.start], [3, 1]);
  assert.equal(readRows(split)[1].id, readRows(doc)[1].id);
  assert.equal(change(page(table), 'turn', 'célula', 'text'), null);
  const red = change(doc, 'color', 'a', 'red');
  assert.equal(change(red, 'turn', 'a', 'h1').firstChild.attrs.color, 'red');
});

test('neighbour lists stay apart until something brings them together', () => {
  const doc = page(ul(item('a')), ul(item('b')), p('x'), ul(item('c')));
  assert.equal(change(doc, 'color', 'x', 'blue').childCount, 4);
  assert.equal(change(doc, 'remove', 'x').childCount, 2);
});

test('removing the last line leaves an empty one', () => {
  const doc = change(page(ul(item('a', p('b')))), 'remove', 'a');
  assert.equal(shape(doc), 'text ');
});

test('refuses what a page could not be saved with', () => {
  let list = ul(item('5'));
  for (const text of ['4', '3', '2', '1']) list = ul(item(text, list));
  const doc = page(list, ul(item('x', p('y'))));
  const tr = EditorState.create({doc}).tr, rows = readRows(doc);
  assert.equal(applyRows(tr, changes.move(rows, 5, {after: rows[4].id, level: 5})), false);
  assert.equal(tr.docChanged, false);
});

test('any sequence keeps words, names and the rest of the page as they were, and undoes', () => {
  let seed = 7;
  const random = n => (seed = seed * 48271 % 2147483647) % n;
  const kinds = ['text', 'h1', 'h2', 'h3', 'bullet', 'ordered', 'task', 'toggle', 'quote'];
  let done = 0;
  for (let round = 0; round < 60; round++) {
    let doc = page(p('a'), ul(item('b', ul(item('c'), item('d')), p('e')), item('f')), ol(item('g'), item('h')), ol(item('i')),
      toggle('j', p('k'), toggle('l', todo(item('m')))), quote(p('n'), p('o')), table, h(2, 'q'), {type: 'horizontalRule'}, todo(item('r', table)));
    for (let step = 0; step < 25; step++) {
      const rows = readRows(doc), index = random(rows.length), end = endOf(rows, index);
      const name = ['move', 'up', 'down', 'indent', 'outdent', 'turn', 'color'][random(7)];
      const others = rows.filter((_, i) => i < index || i >= end), above = others[random(others.length)];
      const next = changes[name](rows, index, name === 'move' ? {after: above?.id ?? null, level: random(3)} : name === 'turn' ? kinds[random(9)] : ['red', null][random(2)]);
      if (!next) continue;
      const tr = EditorState.create({doc}).tr;
      if (!applyRows(tr, next)) continue;
      tr.doc.check();
      const now = readRows(tr.doc), key = row => `${row.id} ${words(row)}`;
      assert.deepEqual(now.map(key).sort(), rows.map(key).sort(), name);
      assert(tr.steps.length < 2);
      const back = tr.steps.length ? tr.steps[0].invert(doc).apply(tr.doc).doc : doc;
      assert(back.eq(doc), name + ' volta atrás');
      doc = tr.doc;
      done++;
    }
  }
  assert(done > 700, 'gestos feitos: ' + done);
});
