import {Plugin, PluginKey, TextSelection} from '@tiptap/pm/state';
import {Decoration, DecorationSet} from '@tiptap/pm/view';
import {icon} from '../dist/ui.js';
import {linkFrom} from './page-formats.js';
import {kindOf, startOf, wordsOf} from './workspace-rows.js';

/** What appears while writing: the "/" menu and the bar over the selected words. */
export function mountWriting(editor, container, {doc, win, view, ways, keys, current, picked, offers, turnItems, colorItems}) {
  const held = new PluginKey('workspaceHeldWords');
  const bar = doc.createElement('div');
  bar.className = 'ws-bar';
  bar.hidden = true;
  bar.setAttribute('role', 'toolbar');
  bar.setAttribute('aria-label', 'Formatação do texto');
  container.append(bar);
  let slash = null, refused = null, pressing = false, holding = false, put = false, dead = false;

  /* The "/" */

  function slashAt() {
    const {selection} = editor.state, row = current(), words = row && !picked() && wordsOf(row);
    if (!selection.empty || !words || selection.$from.parent !== words || editor.isActive('code') || editor.isActive('codeBlock')) return null;
    const before = words.textBetween(0, selection.from - startOf(row), '', '\ufffc');
    const found = /(?:^|\s)\/([^/\s][^/]{0,30})?$/.exec(before);
    return found && {row: row.id, from: selection.from - (found[1] || '').length - 1, to: selection.from, query: found[1] || ''};
  }

  function trackSlash(changed) {
    const found = editor.isEditable ? slashAt() : null;
    if (!found) refused = null;
    if (slash) {
      if (!found || found.from !== slash.from) return void ways.menu.close();
      slash = found;
      ways.menu.filter(found.query);
      // Words that find nothing are only words.
      if (!ways.menu.count && (found.query.length > 3 || /\s/.test(found.query))) {
        refused = found.from;
        ways.menu.close();
      }
    } else if (found && changed && refused !== found.from && view.hasFocus()) {
      ways.menu.open(() => {
        const {left, top, bottom} = view.coordsAtPos(Math.min(slash?.from ?? found.from, editor.state.doc.content.size));
        return {left, right: left, top, bottom};
      }, {
        label: 'Tipos de bloco', inline: view.dom, width: 324, foot: ['Digite para filtrar · esc fecha'],
        items: offers(found.row, () => [slash?.from ?? found.from, slash?.to ?? found.to]),
        onEscape: () => {refused = found.from;}, onClose: () => win.queueMicrotask(() => {slash = null;}),
      });
      slash = found;
      if (found.query) ways.menu.filter(found.query);
    }
  }

  /* The bar */

  const formats = [
    ['color', 'Cor', '<b class="ws-bar__color">A</b>'], ['bold', 'Negrito', '<b>N</b>', ['mod', 'B']], ['italic', 'Itálico', '<i>I</i>', ['mod', 'I']],
    ['underline', 'Sublinhado', '<u>S</u>', ['mod', 'U']], ['clear', 'Limpar formatação', icon('clearFormat')], ['link', 'Link', icon('link'), ['mod', 'K']],
    ['strike', 'Riscado', '<s>R</s>', ['mod', 'shift', 'S']], ['code', 'Código', icon('codeMark'), ['mod', 'E']],
  ];
  const kindButton = doc.createElement('button'), grid = doc.createElement('div');
  grid.className = 'ws-bar__grid';
  kindButton.className = 'ws-bar__kind';
  const act = {
    color: button => hold(button, {label: 'Cor', width: 220, items: colorItems(doc, editor.getAttributes('textColor').color, color => {
      const chain = editor.chain().focus();
      (color ? chain.setMark('textColor', {color}) : chain.unsetMark('textColor')).run();
    })}),
    link: () => openLink(),
    clear: () => editor.chain().focus().unsetAllMarks().run(),
  };
  const buttons = formats.map(([name, label, face, shortcut]) => {
    const button = doc.createElement('button');
    button.innerHTML = face;
    button.dataset.format = name;
    button.title = shortcut ? `${label}  ${keys(...shortcut)}` : label;
    button.setAttribute('aria-label', label);
    if (name === 'color') button.setAttribute('aria-haspopup', 'menu');
    button.addEventListener('click', () => act[name] ? act[name](button) : editor.chain().focus().toggleMark(name).run());
    grid.append(button);
    return button;
  });
  kindButton.setAttribute('aria-haspopup', 'menu');
  kindButton.addEventListener('click', () => hold(kindButton, {label: 'Transformar em', width: 220, items: turnItems(current(), false).map((item, index) => ({...item, run: () => {
    // Every line that has selected words turns, not only the first.
    turnItems(null, false)[index].run();
  }}))}));
  for (const button of [kindButton, ...buttons]) {
    button.type = 'button';
    button.tabIndex = -1;
  }
  bar.append(kindButton, grid);
  bar.addEventListener('mousedown', event => event.preventDefault());
  bar.addEventListener('keydown', event => {
    const all = [kindButton, ...buttons].filter(button => !button.hidden), at = all.indexOf(doc.activeElement);
    const by = {ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1}[event.key];
    if (by) all[(at + by + all.length) % all.length].focus();
    else if (event.key === 'Escape') {
      hideBar();
      view.focus();
    } else if (event.key === 'Tab') view.focus();
    else return;
    event.preventDefault();
    event.stopPropagation();
  });

  /** A menu that came from the bar: the words stay marked while it is open. */
  function hold(anchor, options) {
    holding = true;
    view.dispatch(editor.state.tr.setMeta(held, true));
    ways.menu.open(anchor, {...options, restore: () => view.focus(), onClose() {
      holding = false;
      if (dead) return;
      view.dispatch(editor.state.tr.setMeta(held, false));
      updateBar();
    }});
  }

  function hideBar() {
    if (bar.hidden) return false;
    bar.hidden = put = true;
    bar.hidePopover?.();
    return true;
  }

  const rectOfWords = () => {
    const range = doc.createRange(), {from, to} = editor.state.selection, start = view.domAtPos(from), end = view.domAtPos(to);
    range.setStart(start.node, start.offset);
    range.setEnd(end.node, end.offset);
    const box = range.getBoundingClientRect();
    return box.width || box.height ? box : view.coordsAtPos(from);
  };

  function updateBar() {
    const {selection} = editor.state, {from, to} = selection;
    const wanted = editor.isEditable && !editor.isActive('codeBlock') && selection instanceof TextSelection && !selection.empty && !pressing && !put && !slash
      && editor.state.doc.textBetween(from, to, ' ').trim() && (holding || view.hasFocus() || bar.contains(doc.activeElement));
    if (!wanted) {
      if (!bar.hidden) {
        bar.hidden = true;
        bar.hidePopover?.();
      }
      return;
    }
    const kind = turnItems(current(), false).find(item => item.checked);
    kindButton.hidden = !kind;
    if (kind) kindButton.innerHTML = icon(kind.glyph) + `<span>${kind.label}</span>` + icon('chevron');
    for (const button of buttons) {
      const mark = {color: 'textColor'}[button.dataset.format] || button.dataset.format;
      if (mark !== 'clear') button.setAttribute('aria-pressed', String(editor.isActive(mark)));
    }
    const face = buttons[0].firstChild, {color} = editor.getAttributes('textColor');
    if (color) face.dataset.color = color;
    else delete face.dataset.color;
    if (bar.hidden) {
      bar.setAttribute('popover', 'manual');
      bar.hidden = false;
      bar.showPopover?.();
    }
    placeBar();
  }

  function placeBar() {
    if (bar.hidden) return;
    const box = rectOfWords(), gap = 8, height = bar.offsetHeight;
    const below = box.bottom + 4 + height < win.innerHeight - gap;
    bar.style.left = Math.max(gap, Math.min(box.left, win.innerWidth - bar.offsetWidth - gap)) + 'px';
    bar.style.top = Math.max(gap, below ? box.bottom + 4 : box.top - height - 4) + 'px';
  }

  /* Links */

  function openLink() {
    if (editor.state.selection.empty) return;
    const now = editor.getAttributes('link').href || '';
    if (now) editor.chain().extendMarkRange('link').run();
    const set = href => editor.chain().focus().setLink({href}).run();
    const pages = (ways.targets?.(true) || []).map(page => ({...page, run: () => set('#work/pages/' + page.id)}));
    const shown = now.startsWith('#work/pages/') ? pages.find(page => now.startsWith('#work/pages/' + page.id))?.label || 'Página' : now;
    const items = [
      ...(now ? [{heading: shown}, {label: 'Abrir link', glyph: 'external', run: () => openAddress(now)},
        {label: 'Remover link', glyph: 'close', run: () => editor.chain().focus().unsetLink().run()}, {line: true}] : []),
      ...(pages.length ? [{heading: 'Páginas'}, ...pages] : []),
    ];
    hold(rectOfWords, {
      label: 'Link', find: 'Cole um endereço ou busque uma página', width: 320, items,
      onQuery(query) {
        const href = linkFrom(query, doc);
        return href ? [{label: query.trim(), detail: 'Criar link', glyph: 'link', run: () => set(href)}, ...items] : items;
      },
    });
  }

  function openAddress(href) {
    if (href.startsWith('#work/pages/')) ways.open(...href.slice('#work/pages/'.length).split('/'));
    else win.open(href, '_blank', 'noopener');
  }

  let words = '';
  editor.registerPlugin(new Plugin({
    key: held,
    state: {init: () => false, apply: (tr, on) => tr.getMeta(held) ?? (on && !tr.docChanged)},
    props: {decorations: state => held.getState(state) && !state.selection.empty
      ? DecorationSet.create(state.doc, [Decoration.inline(state.selection.from, state.selection.to, {class: 'ws-held'})]) : null},
    view: () => ({update(_view, before) {
      const changed = before.doc !== editor.state.doc, {from, to} = editor.state.selection, now = from + ':' + to;
      if (now !== words) put = false;
      words = now;
      if (changed || !before.selection.eq(editor.state.selection)) trackSlash(changed);
      updateBar();
    }}),
  }));

  const press = event => {
    if (view.dom.contains(event.target)) pressing = true;
  };
  const release = () => {
    if (!pressing) return;
    pressing = false;
    win.setTimeout(() => {if (!dead) updateBar();});
  };
  const left = () => win.setTimeout(() => {if (!dead && !holding) updateBar();});
  doc.addEventListener('pointerdown', press, true);
  doc.addEventListener('pointerup', release, true);
  doc.addEventListener('pointercancel', release, true);
  win.addEventListener('scroll', placeBar, true);
  win.addEventListener('resize', placeBar);
  editor.on('blur', left);
  editor.on('focus', left);

  return {
    openLink, hideBar, refresh: updateBar,
    focusBar() {
      if (editor.state.selection.empty || picked()) return false;
      put = false;
      updateBar();
      if (bar.hidden) return false;
      // While the focus moves, neither the text nor the bar has it.
      holding = true;
      [kindButton, ...buttons].find(button => !button.hidden).focus();
      holding = false;
      return true;
    },
    destroy() {
      dead = true;
      if (slash || holding) ways.menu.close(false);
      doc.removeEventListener('pointerdown', press, true);
      doc.removeEventListener('pointerup', release, true);
      doc.removeEventListener('pointercancel', release, true);
      win.removeEventListener('scroll', placeBar, true);
      win.removeEventListener('resize', placeBar);
      bar.remove();
    },
  };
}
