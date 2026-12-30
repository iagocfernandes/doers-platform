import {closeHistory} from '@tiptap/pm/history';
import {Fragment, Slice} from '@tiptap/pm/model';
import {NodeSelection, Plugin, TextSelection} from '@tiptap/pm/state';
import {hues, linkFrom, storedDocument} from './page-formats.js';
import {isSite, maxColumns, openEmoji, showWhole} from './workspace-blocks.js';
import {applyRows, changes, columnOf, endOf, isFrame, kindOf, readRows, rowAt, selectRow, startOf, turned, wordsOf, writeRows} from './workspace-rows.js';
import {mountHandle} from './workspace-handle.js';
import {mountWriting} from './workspace-writing.js';

/** What a line can be, in the order of the shortcuts: ⌘⌥0 is the first. */
export const kinds = [
  {kind: 'text', label: 'Texto', glyph: 'typeText', also: 'paragrafo text'},
  {kind: 'h1', label: 'Título 1', glyph: 'typeH1', hint: '#', also: 'h1 heading'},
  {kind: 'h2', label: 'Título 2', glyph: 'typeH2', hint: '##', also: 'h2 heading'},
  {kind: 'h3', label: 'Título 3', glyph: 'typeH3', hint: '###', also: 'h3 heading'},
  {kind: 'h4', label: 'Título 4', glyph: 'typeH4', hint: '####', also: 'h4 heading'},
  {kind: 'task', label: 'Lista de tarefas', glyph: 'typeTask', hint: '[]', also: 'todo checkbox'},
  {kind: 'bullet', label: 'Lista com marcadores', glyph: 'typeBullet', hint: '-', also: 'bullet'},
  {kind: 'ordered', label: 'Lista numerada', glyph: 'typeOrdered', hint: '1.', also: 'numeros'},
  {kind: 'toggle', label: 'Lista recolhível', glyph: 'typeToggle', hint: '>', also: 'toggle'},
  {kind: 'quote', label: 'Citação', glyph: 'typeQuote', hint: '"', also: 'quote'},
  {kind: 'callout', label: 'Destaque', glyph: 'callout', also: 'callout aviso caixa'},
  {kind: 'code', label: 'Código', glyph: 'codeMark', hint: '```', also: 'code programa'},
];
export const listed = ['text', 'h1', 'h2', 'h3', 'h4', 'bullet', 'ordered', 'task', 'toggle', 'quote', 'callout', 'code'].map(kind => kinds.find(item => item.kind === kind));
const marks = {'#': 'h1', '##': 'h2', '###': 'h3', '####': 'h4', '```': 'code', '-': 'bullet', '*': 'bullet', '+': 'bullet', '1.': 'ordered', '[]': 'task', '[ ]': 'task', '>': 'toggle', '"': 'quote', '“': 'quote'};
const hueNames = {gray: 'cinza', brown: 'marrom', orange: 'laranja', yellow: 'amarelo', green: 'verde', blue: 'azul', purple: 'roxo', pink: 'rosa', red: 'vermelho'};

/** The items of the two groups of colors. One color at a time: of the words or behind them. */
export function colorItems(doc, current, run) {
  const item = (color, label, letter) => {
    const mark = doc.createElement('b');
    mark.className = 'ws-swatch';
    mark.textContent = letter;
    if (color) mark.dataset.color = color;
    return {label, mark, checked: (current || null) === color && Boolean(color || letter), run: () => run(color)};
  };
  const capital = text => text[0].toUpperCase() + text.slice(1);
  return [
    {heading: 'Cor do texto'}, item(null, 'Texto padrão', 'A'), ...hues.map(hue => item(hue, capital(hueNames[hue]), 'A')),
    {heading: 'Cor do fundo'}, item(null, 'Fundo padrão', ''), ...hues.map(hue => item(hue + '_background', 'Fundo ' + hueNames[hue], '')),
  ];
}

/** Everything a person does with the blocks of a workspace page: the handle, the keys, the "/" and the bar over the words.
 *  `ways` is what only the page around knows: the menus, the notices, the other pages and how to send blocks to them. */
export function mountGestures(editor, container, ways) {
  const doc = container.ownerDocument, win = doc.defaultView, {view} = editor;
  const mac = /Mac|iP/.test(win.navigator.platform);
  const keys = (...names) => names.map(name => mac ? {mod: '⌘', shift: '⇧', alt: '⌥'}[name] || name : {mod: 'Ctrl', shift: 'Shift', alt: 'Shift'}[name] || name).join(mac ? '' : '+');
  let known = null, sent = null, dead = false;

  const rows = () => {
    if (known?.doc !== editor.state.doc) known = {doc: editor.state.doc, rows: readRows(editor.state.doc)};
    return known.rows;
  };
  const find = id => rows().find(row => row.id === id);
  const domOf = row => {
    const dom = view.nodeDOM(row.pos);
    return dom?.nodeType === 1 ? dom : null;
  };
  const isClosed = row => row.node.type.name === 'workspaceToggle' && domOf(row)?.dataset.open === 'false';
  const isShown = row => !isFrame(row.node) && Boolean(domOf(row)?.getClientRects().length);
  const picked = () => {
    const {selection} = editor.state;
    return selection instanceof NodeSelection ? rows().find(row => row.pos === selection.from) : null;
  };
  const current = () => picked() || rowAt(rows(), editor.state.selection.from);
  const pick = row => {
    if (row) view.dispatch(selectRow(editor.state.tr, row));
  };
  const write = (row, offset = Infinity) => {
    if (!row) return;
    view.dispatch(selectRow(editor.state.tr, row, offset).scrollIntoView());
    view.focus();
  };
  const setOpen = (row, open) => {
    if (row && isClosed(row) === open) domOf(row).querySelector(':scope > button').click();
  };

  /** One gesture, one undo. `make` gets the lines and gives the new ones; `after` says where the cursor goes. */
  function commit(make, after, tr = editor.state.tr) {
    if (!editor.isEditable) return false;
    const next = make(readRows(tr.doc));
    if (!next && !tr.docChanged) return false;
    if (next && !applyRows(tr, next)) {
      ways.say('A página não aceita um bloco tão para dentro.');
      return false;
    }
    after?.(tr, readRows(tr.doc));
    if (tr.docChanged) view.dispatch(closeHistory(tr).scrollIntoView());
    return tr.docChanged;
  }

  /** A change to one line, that keeps the cursor in its words or the line picked. */
  function change(name, row, ...rest) {
    if (!row) return false;
    const {selection} = editor.state, inside = !picked() && wordsOf(row) && rowAt(rows(), selection.from)?.id === row.id;
    const from = selection.from - startOf(row), to = selection.to - startOf(row);
    return commit(all => {
      const index = all.findIndex(({id}) => id === row.id);
      return index < 0 ? null : changes[name](all, index, ...rest);
    }, (tr, all) => {
      const now = all.find(({id}) => id === row.id);
      if (!now) return;
      if (!inside) return selectRow(tr, now);
      selectRow(tr, now, from);
      if (to > from && to <= wordsOf(now).content.size) tr.setSelection(TextSelection.create(tr.doc, startOf(now) + from, startOf(now) + to));
    });
  }

  function remove(row) {
    const all = rows(), index = all.indexOf(row), above = all.slice(0, index).findLast(isShown);
    return commit(lines => changes.remove(lines, index), (tr, lines) => {
      const to = lines.find(({id}) => id === above?.id) || lines.find(({frame}) => !frame);
      if (to) selectRow(tr, to, Infinity);
    });
  }

  function duplicate(row) {
    const all = rows(), index = all.indexOf(row), size = endOf(all, index) - index;
    return commit(lines => changes.duplicate(lines, index), (tr, lines) => {selectRow(tr, lines[index + size], picked() ? null : Infinity);});
  }

  /** The kind for a line or for every line that has selected words. */
  function turn(kind, row = null) {
    const {from, to, empty} = editor.state.selection;
    const chosen = row || picked() || empty ? [row || current()]
      : rows().filter(item => wordsOf(item) && startOf(item) <= to && startOf(item) + wordsOf(item).content.size >= from);
    if (chosen.length === 1) return change('turn', chosen[0], kind);
    const {anchor, head} = editor.state.selection, first = rowAt(rows(), Math.min(anchor, head)), last = rowAt(rows(), Math.max(anchor, head));
    return commit(all => {
      for (const {id} of chosen) all = changes.turn(all, all.findIndex(item => item.id === id), kind) || all;
      return all;
    }, (tr, all) => {
      const start = all.find(({id}) => id === first.id), end = all.find(({id}) => id === last.id);
      if (start && end) tr.setSelection(TextSelection.create(tr.doc, startOf(start) + from - startOf(first), startOf(end) + to - startOf(last)));
    });
  }

  function turnIntoPage(row) {
    const all = rows(), index = all.indexOf(row), text = wordsOf(row).textContent.trim();
    const taken = all.slice(index, endOf(all, index)), inside = writeRows(lifted(taken.slice(1))), {nodes} = editor.schema;
    if ([row.node].some(hasFile)) return ways.say('Este bloco tem um arquivo, que ainda não pode ir para outra página.');
    // A title has room for 160 letters: what is longer also goes in the text, whole.
    if (text.length > 160) inside.unshift(nodes.paragraph.create(null, wordsOf(row).content));
    void ways.makePage(text.slice(0, 160), stored(inside)).then(pageId => {
      if (!pageId || dead || !editor.isEditable) return;
      commit(lines => {
        const at = lines.findIndex(({id}) => id === row.id);
        if (at < 0) return null;
        const link = nodes.workspacePageLink.create({pageId, blockId: crypto.randomUUID()}), end = endOf(lines, at);
        // What was typed before the answer is not in the new page: the block stays, and the link goes below it.
        const same = unchanged(taken, lines.slice(at, end));
        return lines.toSpliced(same ? at : end, same ? end - at : 0, {id: link.attrs.blockId, node: link, level: lines[at].level, list: null});
      }, (tr, lines) => {
        const link = lines.find(({node}) => node.attrs.pageId === pageId);
        if (link) selectRow(tr, link);
      });
    });
  }

  const lifted = lines => lines.map(line => ({...line, level: line.level - lines[0].level, apart: null}));
  const unchanged = (before, after) => before.length === after.length && before.every(({node, level}, index) => node.eq(after[index].node) && level === after[index].level);
  const stored = nodes => nodes.map(node => storedDocument(node.toJSON()));
  const hasFile = node => {
    let found = 'attachmentId' in node.attrs;
    node.descendants(child => {found ||= 'attachmentId' in child.attrs;});
    return found;
  };

  /** To another page and back. The server changes both pages or neither, and only then the block leaves this one. */
  function send(row, page) {
    if (hasFile(row.node)) return ways.say('Este bloco tem um arquivo, que ainda não pode ir para outra página.');
    const place = () => rows().findIndex(({id}) => id === row.id);
    const here = () => rows().slice(place(), endOf(rows(), place())), transfer = {page_id: page.id};
    let taken = [];
    const without = () => {
      const {tr} = editor.state;
      applyRows(tr, changes.remove(rows(), place()));
      return tr;
    };
    void ways.transfer(transfer, () => {
      // The words of now: some may have come while the pages were saved.
      if (place() < 0) return null;
      taken = here();
      transfer.blocks = stored(writeRows(lifted(taken)));
      return storedDocument(without().doc.toJSON());
    }).then(done => {
      if (!done || dead || place() < 0) return;
      if (!unchanged(taken, here())) return ways.say('O bloco foi para ' + page.label + ', mas mudou no caminho. O texto novo continua aqui.');
      const above = rows()[place() - 1]?.id ?? null;
      // It is in the other page now: an ordinary undo would leave it in both.
      view.dispatch(without().setMeta('addToHistory', false));
      const back = () => {
        if (dead || !editor.isEditable) return;
        sent = null;
        const lines = () => {
          const at = above ? rows().findIndex(({id}) => id === above) + 1 : 0;
          return rows().toSpliced(at || (above ? rows().length : 0), 0, ...taken);
        };
        const restored = () => {
          const {tr} = editor.state;
          return applyRows(tr, lines()) ? tr : null;
        };
        void ways.transfer({page_id: page.id, block_ids: transfer.blocks.map(block => block.attrs.blockId)}, () => {
          const tr = restored();
          return tr && storedDocument(tr.doc.toJSON());
        }).then(undone => {
          const tr = undone && !dead && restored();
          if (tr) view.dispatch(tr.setMeta('addToHistory', false));
        });
      };
      sent = {doc: editor.state.doc, back};
      ways.say('Bloco movido para ' + page.label, {label: 'Desfazer', run: back});
    });
  }

  /** New blocks where the person asked: in the place of an empty line, or below a line that has words. */
  function insert(target, nodes, {tr = editor.state.tr, cursor = 0} = {}) {
    const made = nodes.map(node => ({id: node.attrs.blockId, node, level: 0, list: null}));
    return commit(all => {
      const found = all.findIndex(({id}) => id === target), index = found < 0 ? all.length - 1 : found, row = all[index];
      const blank = kindOf(row) === 'text' && !row.node.content.size, end = blank ? index : endOf(all, index);
      const placed = made.map(item => ({...item, level: row.level})), next = all[blank ? index + 1 : end];
      // There is always a line to go on writing after something that is not text.
      if ((!wordsOf(made.at(-1)) || !kindOf(made.at(-1))) && !(next?.level === row.level && kindOf(next) === 'text' && !next.node.content.size)) {
        placed.push({...placed[0], id: null, node: editor.schema.nodes.paragraph.create({blockId: crypto.randomUUID()})});
      }
      return all.toSpliced(end, blank ? 1 : 0, ...placed);
    }, (now, all) => {
      const at = all.findIndex(({id}) => id === made[0].id);
      if (at < 0) return;
      if (made[0].node.type.name === 'table') now.setSelection(TextSelection.near(now.doc.resolve(all[at].pos + 3)));
      else if (all[at + cursor]) selectRow(now, all[at + cursor], Infinity);
    }, tr);
  }

  function create(kind, target, tr = editor.state.tr) {
    const all = readRows(tr.doc), row = all.find(({id}) => id === target) || all.at(-1);
    const empty = editor.schema.nodes.paragraph.create({blockId: crypto.randomUUID()});
    const made = turned({id: empty.attrs.blockId, node: empty, level: row.level, list: null}, kind);
    return commit(lines => {
      const index = lines.findIndex(({id}) => id === row.id);
      return lines.toSpliced(endOf(lines, index), 0, made);
    }, (lines, now) => {selectRow(lines, now.find(({id}) => id === made.id), 0);}, tr);
  }

  /** What the "/" and the "+" offer. `target` is the line, and `words` the "/…" that leaves the text. */
  function offers(target, words = null) {
    const cleared = () => words ? editor.state.tr.delete(...words()) : editor.state.tr;
    const node = (name, ...rest) => editor.schema.nodes[name].createAndFill({blockId: crypto.randomUUID()}, ...rest);
    const kindItem = ({kind, ...item}) => ({...item, run: () => {
      const tr = cleared(), row = readRows(tr.doc).find(({id}) => id === target);
      if (!words && (!row || !kindOf(row) || wordsOf(row).content.size)) create(kind, target, tr);
      else {
        commit(all => {
          const index = all.findIndex(({id}) => id === target);
          return index < 0 ? null : changes.turn(all, index, kind);
        }, (lines, all) => {
          const now = all.find(({id}) => id === target);
          if (now && wordsOf(now)) selectRow(lines, now, words ? words()[0] - startOf(find(target)) : 0);
        }, tr);
      }
      view.focus();
    }});
    const add = (make, options) => () => {
      insert(target, make(), {...options, tr: cleared()});
      view.focus();
    };
    // What asks something first takes the "/…" away now, and comes in when there is an answer.
    const ask = start => () => {
      const tr = cleared();
      if (tr.docChanged) view.dispatch(tr);
      start((name, attrs) => {
        if (dead || !editor.isEditable) return false;
        const done = insert(target, [editor.schema.nodes[name].create({...attrs, blockId: crypto.randomUUID()})], {cursor: 1});
        view.focus();
        return done;
      });
    };
    const table = () => {
      const {tableRow, tableHeader, tableCell, table: whole} = editor.schema.nodes;
      const line = type => tableRow.create(null, [0, 1, 2].map(() => type.createAndFill()));
      return [whole.create({blockId: crypto.randomUUID()}, [line(tableHeader), line(tableCell), line(tableCell)])];
    };
    const split = count => () => {
      const {workspaceColumns, workspaceColumn, paragraph} = editor.schema.nodes, id = () => ({blockId: crypto.randomUUID()});
      return [workspaceColumns.create(id(), Array.from({length: count}, () => workspaceColumn.create(id(), paragraph.create(id()))))];
    };
    const site = done => ways.menu.open(() => rectOf(find(target) || current()), {
      label: 'Marcador de site', find: 'Cole o endereço do site…', width: 320, items: [{heading: 'O endereço começa com https://'}], restore: () => view.focus(),
      onQuery(query) {
        const url = linkFrom(query, doc);
        return isSite(url) ? [{label: 'Criar marcador', detail: url, glyph: 'link', run: () => done('workspaceBookmark', {url})}] : [{heading: 'O endereço começa com https://'}];
      },
    });
    const {createPage, createPageFrom, insertView, attachFile, attachImage} = ways;
    const more = listed.slice(-3), fromBase = createPageFrom && ways.hasBases?.();
    return [
      {heading: 'Blocos básicos'}, ...listed.slice(0, -3).map(kindItem),
      ...(createPage ? [{label: 'Página', glyph: 'document', also: 'subpagina page', run: ask(done => createPage(pageId => done('workspacePageLink', {pageId})))}] : []),
      kindItem(more[0]), kindItem(more[1]),
      {label: 'Tabela simples', glyph: 'table', also: 'table', run: add(table)},
      {label: 'Divisor', glyph: 'typeRule', hint: '---', also: 'linha', run: add(() => [node('horizontalRule')], {cursor: 1})},
      ...(insertView || fromBase ? [{heading: 'Bases de dados'}] : []),
      ...(insertView ? [{label: 'Visualização vinculada', glyph: 'board', also: 'tabela quadro lista calendario galeria', run: ask(done => insertView((viewId, config) => done('linkedWorkView', {viewId, config})))}] : []),
      ...(fromBase ? [{label: 'Página de uma base', glyph: 'folder', run: ask(done => createPageFrom(pageId => done('workspacePageLink', {pageId})))}] : []),
      ...(attachFile ? [{heading: 'Mídia'}] : []),
      ...(attachImage ? [{label: 'Imagem', glyph: 'image', also: 'foto png jpg', run: ask(done => attachImage(attachmentId => done('workspaceImage', {attachmentId})))}] : []),
      ...(attachFile ? [{label: 'Arquivo', glyph: 'fileIn', also: 'pdf json anexo', run: ask(done => attachFile(attachmentId => done('fileAttachment', {attachmentId})))}] : []),
      {label: 'Marcador de site', glyph: 'bookmark', also: 'bookmark endereco link web', run: ask(site)},
      {heading: 'Mais blocos'}, kindItem(more[2]),
      {label: 'Sumário', glyph: 'summary', also: 'indice toc titulos', run: add(() => [node('workspaceToc')], {cursor: 1})},
      ...(find(target)?.level ? [] : [2, 3, 4, 5].map(count => ({label: count + ' colunas', glyph: 'columns', also: 'columns lado', run: add(split(count), {cursor: 2})}))),
    ];
  }

  function turnItems(row, page = true) {
    const now = row && kindOf(row);
    return [...listed.map(({kind, hint, ...item}) => ({...item, checked: kind === now, run: () => {
      turn(kind, row);
      view.focus();
    }})), ...(page && ways.makePage && row ? [{label: 'Página', glyph: 'document', run: () => turnIntoPage(row)}] : [])];
  }

  function tableItems(row) {
    // The cell that has the cursor, or the last one.
    const {from} = editor.state.selection, inside = !picked() && rowAt(rows(), from)?.id === row.id;
    const cell = inside ? from : row.pos + row.node.nodeSize - 4;
    const item = (label, glyph, command) => ({label, glyph, run: () => {editor.chain().focus().setTextSelection(cell)[command]().run();}});
    return [item('Adicionar linha abaixo', 'plus', 'addRowAfter'), item('Adicionar coluna à direita', 'plus', 'addColumnAfter'),
      item('Remover linha', 'close', 'deleteRow'), item('Remover coluna', 'close', 'deleteColumn'), {line: true}];
  }

  /** What only some blocks have in their menu. */
  function ownItems(row) {
    const {name} = row.node.type, {attrs} = row.node;
    const set = values => () => {
      const now = find(row.id);
      if (now) view.dispatch(closeHistory(editor.state.tr.setNodeMarkup(now.pos, null, {...now.node.attrs, ...values})));
      view.focus();
    };
    if (name === 'table') return tableItems(row);
    if (name === 'workspaceCallout') return [{label: 'Ícone', glyph: 'smile', run: () => openEmoji(ways.menu, () => rectOf(find(row.id) || current()), attrs.emoji, emoji => set({emoji})(), () => view.focus())}, {line: true}];
    if (name === 'workspaceImage') return [
      {label: 'Ver imagem inteira', glyph: 'image', run: () => showWhole(domOf(row)?.querySelector('img'))},
      {label: 'Escrever legenda', glyph: 'edit', run: () => write(find(row.id))},
      {label: 'Largura', glyph: 'columns', sub: () => [[null, 'Da página'], [75, 'Três quartos'], [50, 'Metade'], [25, 'Um quarto']]
        .map(([width, label]) => ({label, checked: width === (attrs.width ?? null), run: set({width})}))}, {line: true},
    ];
    if (name === 'workspaceBookmark') return [
      {label: 'Abrir site', glyph: 'external', run: () => win.open(attrs.url, '_blank', 'noopener')},
      {label: 'Mudar o título', glyph: 'edit', run: () => ways.menu.open(() => rectOf(find(row.id) || current()), {
        label: 'Título do marcador', find: attrs.title || 'Título do marcador', width: 320, items: [{heading: 'Escreva o novo título'}], restore: () => view.focus(),
        onQuery: query => query.trim() ? [{label: 'Usar “' + query.trim().slice(0, 300) + '”', glyph: 'check', run: set({title: query.trim().slice(0, 300)})}] : [{heading: 'Escreva o novo título'}],
      })}, {line: true},
    ];
    return [];
  }

  /** Columns by the menu: beside the block above, to the column beside. */
  function columnItems(row) {
    const all = rows(), index = all.indexOf(row), step = by => changes.across(all, index, by) && {
      label: by < 0 ? 'Levar à coluna da esquerda' : 'Levar à coluna da direita', glyph: 'move', run: () => change('across', find(row.id), by),
    };
    if (columnOf(all, index) >= 0) return [step(-1), step(1)].filter(Boolean);
    const above = row.level ? null : all.slice(0, index).findLast(({level, frame}) => !level || frame && level === 1);
    const target = above?.frame ? all[all.indexOf(above) + 1] : above;
    return target && changes.beside(all, index, target.id, limits) ? [{label: 'Pôr ao lado do de cima', glyph: 'columns', run: () => change('beside', find(row.id), target.id, limits)}] : [];
  }
  const limits = {most: maxColumns, schema: editor.schema};

  function openMenu(row, anchor) {
    if (!row || !editor.isEditable) return;
    const id = row.id, act = run => () => {
      const now = find(id);
      if (now) run(now);
      view.focus();
    };
    pick(row);
    // The first pick may bring a line of text to the end of the page: the block is read again where it is now.
    row = find(id);
    if (!row) return;
    const extra = ownItems(row), canSend = Boolean(ways.targets?.().length);
    ways.menu.open(anchor, {
      label: 'Ações do bloco', find: 'Buscar ações…', foot: ways.edited ? [ways.edited()] : [], restore: () => view.focus(),
      items: [
        ...extra,
        ...(kindOf(row) ? [{label: 'Transformar em', glyph: 'turnInto', sub: () => turnItems(find(id))}] : []),
        ...('color' in row.node.attrs ? [{label: 'Cor', glyph: 'paint', sub: () => colorItems(doc, row.node.attrs.color, color => act(now => change('color', now, color))())}] : []),
        ...(kindOf(row) ? [{line: true}] : []),
        ...(ways.copyBlock ? [{label: 'Copiar link do bloco', glyph: 'link', run: () => ways.copyBlock(id)}] : []),
        {label: 'Duplicar', glyph: 'copy', hint: keys('mod', 'D'), run: act(duplicate)},
        ...(canSend ? [{label: 'Mover para', glyph: 'move', hint: keys('mod', 'shift', 'P'), width: 280,
          sub: () => ways.targets().map(page => ({...page, run: act(now => send(now, page))}))}] : []),
        {label: 'Mover para cima', glyph: 'arrowUp', hint: keys('mod', 'shift', '↑'), run: act(now => change('up', now))},
        {label: 'Mover para baixo', glyph: 'arrowDown', hint: keys('mod', 'shift', '↓'), run: act(now => change('down', now))},
        ...columnItems(row),
        ...(win.matchMedia?.('(pointer: coarse)').matches ? [{label: 'Desfazer', glyph: 'refresh', run: undo}] : []),
        {label: 'Excluir', glyph: 'trash', hint: mac ? '⌫' : 'Del', danger: true, run: act(remove)},
      ],
    });
  }

  function openTargets(row, rect) {
    const targets = ways.targets?.() || [];
    if (row && targets.length) ways.menu.open(rect, {label: 'Mover bloco para', find: 'Mover bloco para…', width: 320, restore: () => view.focus(),
      items: targets.map(page => ({...page, run: () => {
        send(find(row.id), page);
        view.focus();
      }}))});
  }

  function undo() {
    if (sent?.doc === editor.state.doc) sent.back();
    else editor.commands.undo();
  }

  const rectOf = row => {
    const {left, right, top, bottom} = domOf(row).getBoundingClientRect();
    return {left, right, top, bottom: Math.min(bottom, top + 40)};
  };

  function step(from, by) {
    const shown = rows().filter(isShown), at = shown.findIndex(({id}) => id === from.id) + by;
    if (!shown[at]) return;
    pick(shown[at]);
    domOf(shown[at]).scrollIntoView({block: 'nearest'});
  }

  function press(event) {
    if (event.isComposing || !editor.isEditable) return false;
    if (ways.menu.key(event)) return true;
    const {selection} = editor.state, row = current(), held = picked(), {key} = event;
    const mod = mac ? event.metaKey && !event.ctrlKey : event.ctrlKey && !event.metaKey;
    if (!row) return false;
    const digit = /^(?:Digit|Numpad)([0-8])$/.exec(event.code)?.[1];
    if (digit && (mac ? mod && event.altKey : mod && event.shiftKey)) {
      const order = ['text', 'h1', 'h2', 'h3', 'task', 'bullet', 'ordered', 'toggle', 'quote'];
      return turn(order[digit]) || true;
    }
    if (mod && !event.altKey) {
      if (event.shiftKey) {
        if (key === 'ArrowUp' || key === 'ArrowDown') return change(key === 'ArrowUp' ? 'up' : 'down', row) || true;
        if (key.toLowerCase() === 'p' && ways.targets) return openTargets(row, rectOf(row)) || true;
        return false;
      }
      if (key.toLowerCase() === 'd') return duplicate(row) || true;
      if (key.toLowerCase() === 'z' && sent?.doc === editor.state.doc) return sent.back() || true;
      if (key === '/') {
        if (!writing.focusBar()) openMenu(row, rectOf(row));
        return true;
      }
      if (key.toLowerCase() === 'k' && !held && editor.state.doc.textBetween(selection.from, selection.to).trim()) return writing.openLink() || true;
      if (key === 'Enter') {
        const {name} = row.node.type;
        if (name === 'taskItem') view.dispatch(editor.state.tr.setNodeMarkup(row.pos, null, {...row.node.attrs, checked: !row.node.attrs.checked}));
        else if (name === 'workspaceToggle') setOpen(row, isClosed(row));
        else return false;
        return true;
      }
      return false;
    }
    if (event.altKey || event.ctrlKey || event.metaKey) return false;
    if (key === 'Escape') {
      if (held) return false;
      event.stopPropagation();
      if (!writing.hideBar()) pick(row);
      return true;
    }
    // In a code, Tab and Enter are of the code.
    if (key === 'Tab' && !held && kindOf(row) === 'code') return false;
    if (key === 'Tab' && (held || wordsOf(row))) {
      if (!event.shiftKey) {
        const all = rows(), above = all.slice(0, all.indexOf(row)).findLast(({level}) => level <= row.level);
        if (above?.level === row.level) setOpen(above, true);
      }
      // With the line picked and nowhere to step, Tab goes on to the next control, as in the rest of the panel.
      return change(event.shiftKey ? 'outdent' : 'indent', row) || !held;
    }
    if (held) return pressPicked(event, held);
    if (!selection.empty || !wordsOf(row)) return false;
    const kind = kindOf(row), start = selection.from === startOf(row);
    if (key === 'Backspace' && start && row.node.type.name === 'workspaceImage') return pick(row) || true;
    if (key === 'Enter' && row.node.type.name === 'workspaceImage') return create('text', row.id) || true;
    if (key === 'Backspace' && start && kind === 'text') {
      const all = rows(), index = all.indexOf(row);
      if (row.level === 2 && all[index - 1]?.frame) return row.node.content.size ? true : remove(row) || true;
    }
    if (key === 'Backspace' && start && kind && kind !== 'text') return change('turn', row, 'text');
    if (key === 'Enter' && !event.shiftKey && kind === 'toggle') {
      if (!wordsOf(row).content.size) return change('turn', row, 'text');
      if (isClosed(row)) return splitClosed(row, selection.from);
    }
    return false;
  }

  /** Enter in a closed list opens another one below, with the words after the cursor. */
  function splitClosed(row, from) {
    const words = wordsOf(row), offset = from - startOf(row), rest = words.content.cut(offset);
    const next = turned({id: crypto.randomUUID(), level: row.level, list: null, node: editor.schema.nodes.paragraph.create(null, rest)}, 'toggle');
    next.node = next.node.type.create({...next.node.attrs, blockId: next.id}, next.node.content);
    return commit(all => {
      const index = all.findIndex(({id}) => id === row.id), end = endOf(all, index);
      const inner = row.node.firstChild.copy(words.content.cut(0, offset));
      const kept = {...all[index], node: row.node.copy(row.node.content.replaceChild(0, inner))};
      return [...all.slice(0, index), kept, ...all.slice(index + 1, end), next, ...all.slice(end)];
    }, (tr, all) => {selectRow(tr, all.find(({id}) => id === next.id), 0);});
  }

  function pressPicked(event, row) {
    const {key} = event;
    if (key === 'ArrowUp' || key === 'ArrowDown') step(row, key === 'ArrowUp' ? -1 : 1);
    else if (key === 'Backspace' || key === 'Delete') remove(row);
    else if (key === 'Enter') {
      if (wordsOf(row)) write(row);
      else if (row.node.type.name === 'workspacePageLink') domOf(row).click();
      else if (row.node.type.name === 'workspaceBookmark') win.open(row.node.attrs.url, '_blank', 'noopener');
      else if (row.node.type.name === 'table') editor.commands.setTextSelection(row.pos + 4);
    } else return key.length === 1 || key === 'ArrowLeft' || key === 'ArrowRight';
    return true;
  }

  function typed(text) {
    if (picked()) return true;
    const {selection} = editor.state, row = current(), words = row && wordsOf(row);
    if (!' `'.includes(text) || !text || !selection.empty || !words || selection.$from.parent !== words) return false;
    // The third ` is enough for a code.
    const before = words.textBetween(0, selection.from - startOf(row), '', '\ufffc'), kind = marks[text === ' ' ? before : before === '``' ? '```' : ''];
    if (!kind || !kindOf(row) || kindOf(row) === 'code' || kind === kindOf(row) || editor.isActive('code')) return false;
    return commit(all => {
      const index = all.findIndex(({id}) => id === row.id);
      return changes.turn(all, index, kind);
    }, (tr, all) => {selectRow(tr, all.find(({id}) => id === row.id), 0);}, editor.state.tr.delete(startOf(row), selection.from));
  }

  const imagesIn = data => ways.attachImage ? [...data?.files || []].filter(file => /^image\/(png|jpeg)$/.test(file.type)) : [];
  function placeImages(images, row) {
    if (!editor.isEditable || !row) return false;
    void (async () => {
      let after = row.id;
      for (const file of images) {
        await ways.attachImage(attachmentId => {
          if (dead || !editor.isEditable) return;
          const node = editor.schema.nodes.workspaceImage.create({attachmentId, blockId: crypto.randomUUID()});
          insert(find(after) ? after : rows().at(-1).id, [node], {cursor: 1});
          after = node.attrs.blockId;
        }, file);
      }
    })();
    return true;
  }

  // A file belongs to its page. What this page has, also what was just cut from it, can be pasted; what comes from another one cannot.
  const files = new Set();
  const learn = () => editor.state.doc.descendants(({attrs}) => {if (attrs.attachmentId) files.add(attrs.attachmentId);});
  const ownFiles = fragment => {
    const kept = [];
    fragment.forEach(node => {
      const away = node.attrs.attachmentId && !files.has(node.attrs.attachmentId);
      kept.push(away ? editor.schema.nodes.paragraph.create(null, node.inlineContent ? node.content : null) : node.isText ? node : node.copy(ownFiles(node.content)));
    });
    return Fragment.from(kept);
  };
  learn();
  editor.on('update', learn);

  const plugin = new Plugin({props: {
    transformPasted(slice) {
      const content = ownFiles(slice.content);
      if (content.eq(slice.content)) return slice;
      ways.say('Imagens e arquivos de outra página não vêm junto. Envie o arquivo aqui.');
      return new Slice(content, slice.openStart, slice.openEnd);
    },
    handleKeyDown: (_view, event) => press(event),
    handleTextInput: (_view, _from, _to, text) => typed(text),
    handleDrop(_view, event) {
      const images = imagesIn(event.dataTransfer);
      if (!images.length) return false;
      const at = view.posAtCoords({left: event.clientX, top: event.clientY});
      return placeImages(images, at && rowAt(rows(), at.pos) || current());
    },
    handlePaste(_view, event, slice) {
      const images = imagesIn(event.clipboardData);
      // A copy from a text editor also brings a picture of the words: the words win.
      if (images.length && !event.clipboardData.getData('text/plain')) return placeImages(images, current());
      const row = picked();
      if (!row) return false;
      const end = row.pos + row.node.nodeSize;
      view.dispatch(closeHistory(editor.state.tr.replaceRange(end, end, slice)).scrollIntoView());
      return true;
    },
    handleDOMEvents: {cut(_view, event) {
      const row = picked();
      if (!row || !editor.isEditable || !event.clipboardData) return false;
      const {dom, text} = view.serializeForClipboard(editor.state.selection.content());
      event.preventDefault();
      event.clipboardData.clearData();
      event.clipboardData.setData('text/html', dom.innerHTML);
      event.clipboardData.setData('text/plain', text);
      remove(row);
      return true;
    }},
  }});
  editor.registerPlugin(plugin, (own, others) => [own, ...others]);

  const tools = {doc, win, view, ways, keys, rows, find, domOf, isClosed, isShown, current, picked, pick, change, limits, send, offers, turnItems, openMenu, colorItems};
  const writing = mountWriting(editor, container, tools);
  const handle = mountHandle(editor, container, tools);
  return {
    refresh() {
      handle.refresh();
      writing.refresh();
    },
    /** Shows the block a link points to. */
    show(id) {
      const row = find(id);
      if (!row) return false;
      for (const above of rows()) if (above.pos < row.pos && above.pos + above.node.nodeSize > row.pos) setOpen(above, true);
      domOf(row)?.scrollIntoView({block: 'center'});
      pick(row);
      return true;
    },
    destroy() {
      dead = true;
      handle.destroy();
      writing.destroy();
    },
  };
}
