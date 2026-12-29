import {Node} from '@tiptap/core';
import {NodeSelection} from '@tiptap/pm/state';
import {CodeBlock} from '@tiptap/extension-code-block';
import {Document} from '@tiptap/extension-document';
import {icon} from '../dist/ui.js';
import {anyOf, emojiIn, pageEmojis} from '../dist/workspace-appearance.js';

/** The blocks beyond text: columns, callout, code, image, bookmark of a site and table of contents.
 *  Names and attributes are the ones of backend/work_document.py. */
export const maxColumns = 5;
export const languages = [
  [null, 'Texto simples'], ['bash', 'Bash'], ['css', 'CSS'], ['html', 'HTML'], ['java', 'Java'], ['javascript', 'JavaScript'], ['json', 'JSON'],
  ['markdown', 'Markdown'], ['php', 'PHP'], ['python', 'Python'], ['ruby', 'Ruby'], ['rust', 'Rust'], ['sql', 'SQL'], ['swift', 'Swift'],
  ['typescript', 'TypeScript'], ['xml', 'XML'], ['yaml', 'YAML'],
];
const languageName = value => languages.find(([id]) => id === (value || null))?.[1] || value;
const web = /^https?:\/\/[^\s<>"\\]+$/;
export const isSite = value => typeof value === 'string' && value.length <= 2000 && web.test(value);
const hostOf = url => {
  try {
    return new URL(url).hostname.replace(/^www\./, '');
  } catch {
    return url;
  }
};
const plain = text => String(text || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
const share = value => {
  const number = Math.round(Number(value));
  return number >= 10 && number <= 100 ? number : null;
};

/** `doc` is asked for because the first blocks are drawn before the editor has its view. `files` gives the files of the page; `menu` the floating menus, for who can change it. */
export function workspaceBlocks(doc, {files = () => null, menu = () => null, columns = true} = {}) {
  const make = (tag, className = '', text = '') => {
    const node = doc.createElement(tag);
    node.className = className;
    node.textContent = text;
    if (tag === 'button') node.type = 'button';
    return node;
  };
  const patch = (editor, getPos, attrs) => {
    const pos = getPos(), node = typeof pos === 'number' && editor.state.doc.nodeAt(pos);
    if (node && editor.isEditable) editor.view.dispatch(editor.state.tr.setNodeMarkup(pos, null, {...node.attrs, ...attrs}));
  };
  const named = (dom, node) => {
    dom.dataset.blockId = node.attrs.blockId;
    if (node.attrs.color) dom.dataset.color = node.attrs.color;
    else delete dom.dataset.color;
  };

  const Columns = Node.create({
    name: 'workspaceColumns', content: 'workspaceColumn{2,' + maxColumns + '}', isolating: true, selectable: false,
    parseHTML: () => [{tag: 'div[data-workspace-columns]'}],
    renderHTML: ({HTMLAttributes}) => ['div', {...HTMLAttributes, 'data-workspace-columns': '', class: 'workspace-columns'}, 0],
  });

  const Column = Node.create({
    name: 'workspaceColumn', content: 'block+', isolating: true, selectable: false,
    addAttributes: () => ({width: {default: null, parseHTML: el => share(el.dataset.width),
      renderHTML: ({width}) => width ? {'data-width': width, style: 'flex-grow: ' + width} : {}}}),
    parseHTML: () => [{tag: 'div[data-workspace-column]'}],
    renderHTML: ({HTMLAttributes}) => ['div', {...HTMLAttributes, 'data-workspace-column': '', class: 'workspace-column'}, 0],
    addNodeView: () => ({node, editor, getPos}) => {
      const dom = make('div', 'workspace-column'), contentDOM = make('div', 'workspace-column__content');
      const edge = make('div', 'workspace-column__edge');
      edge.contentEditable = 'false';
      edge.setAttribute('role', 'separator');
      edge.setAttribute('aria-orientation', 'vertical');
      edge.setAttribute('aria-label', 'Largura das colunas');
      const sync = model => {
        named(dom, model);
        dom.style.flexGrow = model.attrs.width || '';
      };
      sync(node);
      dom.append(edge, contentDOM);
      const place = () => {
        const pos = getPos(), at = typeof pos === 'number' && editor.state.doc.resolve(pos);
        return at && {parent: at.parent, index: at.index(), start: at.start()};
      };
      const boxes = () => [...dom.parentElement.children].filter(child => child.classList.contains('workspace-column'));
      /** Moves the edge between this column and the one before it, by a part of the whole width. */
      const sizes = by => {
        const all = boxes().map(box => box.offsetWidth), whole = all.reduce((sum, size) => sum + size, 0), at = boxes().indexOf(dom);
        const parts = all.map(size => size / whole * 100), pair = parts[at - 1] + parts[at];
        parts[at - 1] = Math.max(10, Math.min(pair - 10, parts[at - 1] + by));
        parts[at] = pair - parts[at - 1];
        return parts.map(size => Math.max(10, Math.min(100, Math.round(size))));
      };
      const save = parts => {
        const now = place();
        if (!now || !editor.isEditable || parts.length !== now.parent.childCount) return;
        const {tr} = editor.state;
        now.parent.forEach((column, offset, index) => tr.setNodeMarkup(now.start + offset, null, {...column.attrs, width: parts[index]}));
        editor.view.dispatch(tr);
      };
      edge.addEventListener('pointerdown', event => {
        if (event.button || !editor.isEditable) return;
        event.preventDefault();
        event.stopPropagation();
        const from = event.clientX, whole = boxes().reduce((sum, box) => sum + box.offsetWidth, 0);
        const before = boxes().map(box => box.style.flexGrow), start = sizes(0);
        let parts = start;
        edge.setPointerCapture(event.pointerId);
        edge.classList.add('is-moving');
        const at = boxes().indexOf(dom), pair = start[at - 1] + start[at];
        const move = each => {
          parts = [...start];
          parts[at - 1] = Math.round(Math.max(10, Math.min(pair - 10, start[at - 1] + (each.clientX - from) / whole * 100)));
          parts[at] = pair - parts[at - 1];
          boxes().forEach((box, index) => {box.style.flexGrow = parts[index];});
        };
        const end = each => {
          edge.removeEventListener('pointermove', move);
          edge.classList.remove('is-moving');
          if (each.type === 'pointerup' && parts !== start) save(parts);
          else boxes().forEach((box, index) => {box.style.flexGrow = before[index];});
        };
        edge.addEventListener('pointermove', move);
        for (const name of ['pointerup', 'pointercancel']) edge.addEventListener(name, end, {once: true});
      });
      edge.addEventListener('keydown', event => {
        const by = {ArrowLeft: -5, ArrowRight: 5}[event.key];
        if (!by) return;
        event.preventDefault();
        event.stopPropagation();
        save(sizes(by));
      });
      edge.tabIndex = editor.isEditable ? 0 : -1;
      return {
        dom, contentDOM,
        update(model) {
          if (model.type !== node.type) return false;
          sync(model);
          return true;
        },
        stopEvent: event => edge.contains(event.target),
        ignoreMutation: change => change.type !== 'selection' && !contentDOM.contains(change.target),
      };
    },
  });

  const Callout = Node.create({
    name: 'workspaceCallout', group: 'block', content: 'paragraph block*', defining: true,
    addAttributes: () => ({emoji: {default: null, parseHTML: el => emojiIn(el.dataset.emoji || '') || null, renderHTML: ({emoji}) => emoji ? {'data-emoji': emoji} : {}}}),
    parseHTML: () => [{tag: 'aside[data-workspace-callout]'}],
    renderHTML: ({HTMLAttributes}) => ['aside', {...HTMLAttributes, 'data-workspace-callout': '', class: 'workspace-callout'}, ['div', 0]],
    addNodeView: () => ({node, editor, getPos}) => {
      const dom = make('aside', 'workspace-callout'), contentDOM = make('div', 'workspace-callout__content');
      const face = make('button', 'workspace-callout__icon');
      face.contentEditable = 'false';
      let model = node;
      const sync = () => {
        named(dom, model);
        face.textContent = model.attrs.emoji || '';
        face.hidden = !model.attrs.emoji;
        face.disabled = !editor.isEditable || !menu();
        face.setAttribute('aria-label', 'Ícone do destaque: ' + (model.attrs.emoji || 'nenhum'));
      };
      sync();
      dom.append(face, contentDOM);
      face.addEventListener('mousedown', event => event.preventDefault());
      face.addEventListener('click', () => {
        if (editor.isEditable) openEmoji(menu(), face, model.attrs.emoji, emoji => patch(editor, getPos, {emoji}), () => editor.view.focus());
      });
      return {
        dom, contentDOM,
        update(next) {
          if (next.type !== node.type) return false;
          model = next;
          sync();
          return true;
        },
        stopEvent: event => face.contains(event.target),
        ignoreMutation: change => change.type !== 'selection' && !contentDOM.contains(change.target),
      };
    },
  });

  const Code = CodeBlock.extend({
    marks: '',
    addAttributes: () => ({language: {default: null, rendered: false, parseHTML: el => {
      const found = [...(el.querySelector('code') || el).classList].find(name => name.startsWith('language-'))?.slice(9).toLowerCase();
      return found && /^[a-z0-9][a-z0-9+#.-]{0,29}$/.test(found) ? found : null;
    }}}),
    addInputRules: () => [],
    addKeyboardShortcuts() {
      const {Tab, 'Shift-Tab': back, Enter, ArrowDown} = this.parent?.() || {};
      return {...(Tab && {Tab}), ...(back && {'Shift-Tab': back}), ...(Enter && {Enter}), ...(ArrowDown && {ArrowDown})};
    },
    addNodeView: () => ({node, editor, getPos}) => {
      const dom = make('div', 'workspace-code'), pre = make('pre'), contentDOM = make('code');
      const tools = make('div', 'workspace-code__tools'), language = make('button'), copy = make('button', '', 'Copiar');
      let model = node;
      tools.contentEditable = 'false';
      pre.spellcheck = false;
      const sync = () => {
        named(dom, model);
        const name = languageName(model.attrs.language);
        language.textContent = name;
        language.disabled = !editor.isEditable || !menu();
        language.setAttribute('aria-label', 'Linguagem: ' + name);
      };
      sync();
      tools.append(language, copy);
      pre.append(contentDOM);
      dom.append(tools, pre);
      for (const button of [language, copy]) button.addEventListener('mousedown', event => event.preventDefault());
      language.addEventListener('click', () => menu()?.open(language, {
        label: 'Linguagem', find: 'Buscar linguagem…', width: 220, restore: () => editor.view.focus(),
        items: languages.map(([value, label]) => ({label, checked: value === model.attrs.language, run: () => patch(editor, getPos, {language: value})})),
      }));
      copy.addEventListener('click', async () => {
        let done = true;
        try {
          await doc.defaultView.navigator.clipboard.writeText(model.textContent);
        } catch {
          done = false;
        }
        copy.textContent = done ? 'Copiado' : 'Não copiou';
        doc.defaultView.setTimeout(() => {copy.textContent = 'Copiar';}, 1500);
      });
      return {
        dom, contentDOM,
        update(next) {
          if (next.type !== node.type) return false;
          model = next;
          sync();
          return true;
        },
        stopEvent: event => tools.contains(event.target),
        ignoreMutation: change => change.type !== 'selection' && !contentDOM.contains(change.target),
      };
    },
  }).configure({enableTabIndentation: true, tabSize: 2});

  const Image = Node.create({
    name: 'workspaceImage', group: 'block', content: 'inline*', isolating: true, defining: true,
    addAttributes: () => ({
      attachmentId: {default: null, parseHTML: el => el.dataset.workspaceImage, renderHTML: ({attachmentId}) => ({'data-workspace-image': attachmentId})},
      width: {default: null, parseHTML: el => share(el.dataset.width), renderHTML: ({width}) => width ? {'data-width': width} : {}},
    }),
    parseHTML: () => [{tag: 'figure[data-workspace-image]', contentElement: 'figcaption'}],
    renderHTML: ({HTMLAttributes}) => ['figure', HTMLAttributes, ['figcaption', 0]],
    addNodeView: () => ({node, editor, getPos}) => {
      const dom = make('figure', 'workspace-image'), frame = make('div', 'workspace-image__frame');
      const picture = make('img'), contentDOM = make('figcaption'), wait = make('p', '', 'Carregando imagem…');
      let model = node, dead = false, url = '';
      const abort = new AbortController();
      frame.contentEditable = 'false';
      picture.hidden = true;
      picture.draggable = false;
      wait.setAttribute('role', 'status');
      const resize = width => width ? dom.style.setProperty('--ws-width', width + '%') : dom.style.removeProperty('--ws-width');
      const sync = () => {
        named(dom, model);
        resize(model.attrs.width);
        dom.classList.toggle('has-caption', Boolean(model.content.size));
        picture.alt = model.textContent || 'Imagem sem legenda';
      };
      sync();
      frame.append(wait, picture);
      dom.append(frame, contentDOM);
      const load = async () => {
        const source = files();
        try {
          if (!source) throw Error('Imagem indisponível aqui.');
          const blob = await source.fetch(model.attrs.attachmentId, {signal: abort.signal});
          if (dead) return;
          if (!/^image\/(png|jpeg)$/.test(blob.type.split(';')[0].toLowerCase())) throw Error('Este arquivo não é uma imagem.');
          url = URL.createObjectURL(blob);
          picture.src = url;
          picture.hidden = false;
          wait.remove();
        } catch (error) {
          if (dead) return;
          wait.textContent = error?.message || 'Não deu para abrir a imagem.';
          const again = make('button', '', 'Tentar de novo');
          again.addEventListener('click', () => {
            wait.textContent = 'Carregando imagem…';
            void load();
          });
          if (source) wait.append(again);
        }
      };
      void load();
      const writing = () => dom.classList.toggle('is-writing', editor.isFocused && editor.state.selection.$from.parent === model);
      editor.on('selectionUpdate', writing);
      for (const side of ['left', 'right']) {
        const edge = make('span', 'workspace-image__edge is-' + side);
        frame.append(edge);
        edge.addEventListener('pointerdown', event => {
          if (event.button || !editor.isEditable) return;
          event.preventDefault();
          event.stopPropagation();
          const whole = dom.clientWidth, from = event.clientX, start = frame.offsetWidth;
          let width = null;
          edge.setPointerCapture(event.pointerId);
          // The image is in the middle: what one side moves, the other does too.
          const move = each => {
            width = Math.max(10, Math.min(100, Math.round((start + (each.clientX - from) * (side === 'left' ? -2 : 2)) / whole * 100)));
            resize(width);
          };
          const end = each => {
            edge.removeEventListener('pointermove', move);
            if (each.type === 'pointerup' && width !== null) patch(editor, getPos, {width});
            else sync();
          };
          edge.addEventListener('pointermove', move);
          for (const name of ['pointerup', 'pointercancel']) edge.addEventListener(name, end, {once: true});
        });
      }
      // A click on the image picks it: Enter then goes to the caption.
      picture.addEventListener('mousedown', event => {
        const pos = getPos();
        if (event.button || !editor.isEditable || typeof pos !== 'number') return;
        event.preventDefault();
        editor.view.dispatch(editor.state.tr.setSelection(NodeSelection.create(editor.state.doc, pos)));
        editor.view.focus();
      });
      picture.addEventListener('dblclick', () => showWhole(picture));
      picture.addEventListener('click', () => {if (!editor.isEditable) showWhole(picture);});
      return {
        dom, contentDOM,
        update(next) {
          if (next.type !== node.type || next.attrs.attachmentId !== model.attrs.attachmentId) return false;
          model = next;
          sync();
          return true;
        },
        stopEvent: event => event.target?.classList?.contains('workspace-image__edge') || wait.contains(event.target) || event.target === picture && !event.type.startsWith('drag'),
        ignoreMutation: change => change.type !== 'selection' && !contentDOM.contains(change.target),
        destroy() {
          dead = true;
          editor.off('selectionUpdate', writing);
          abort.abort();
          if (url) URL.revokeObjectURL(url);
        },
      };
    },
  });

  const Bookmark = Node.create({
    name: 'workspaceBookmark', group: 'block', atom: true,
    addAttributes: () => ({
      url: {default: null, parseHTML: el => el.dataset.workspaceBookmark, renderHTML: ({url}) => ({'data-workspace-bookmark': url})},
      title: {default: null, parseHTML: el => el.dataset.title || null, renderHTML: ({title}) => title ? {'data-title': title} : {}},
    }),
    parseHTML: () => [{tag: 'div[data-workspace-bookmark]', getAttrs: el => isSite(el.dataset.workspaceBookmark) ? null : false}],
    renderHTML: ({HTMLAttributes, node}) => ['div', HTMLAttributes, node.attrs.title || node.attrs.url || ''],
    addNodeView: () => ({node, editor}) => {
      const dom = make('div', 'workspace-bookmark'), link = make('a');
      dom.contentEditable = 'false';
      const sync = model => {
        named(dom, model);
        const {url, title} = model.attrs;
        link.replaceChildren(make('strong', '', title || hostOf(url)), make('span', '', url));
        if (isSite(url)) link.href = url;
        else link.removeAttribute('href');
      };
      link.target = '_blank';
      link.rel = 'noopener noreferrer nofollow';
      link.draggable = false;
      sync(node);
      dom.append(link);
      return {
        dom,
        update(next) {
          if (next.type !== node.type) return false;
          sync(next);
          return true;
        },
        stopEvent: event => event.type === 'click',
        ignoreMutation: () => true,
      };
    },
  });

  const Contents = Node.create({
    name: 'workspaceToc', group: 'block', atom: true,
    parseHTML: () => [{tag: 'nav[data-workspace-toc]'}],
    renderHTML: ({HTMLAttributes}) => ['nav', {...HTMLAttributes, 'data-workspace-toc': ''}],
    addNodeView: () => ({node, editor}) => {
      const dom = make('nav', 'workspace-toc');
      let drawn = null;
      dom.contentEditable = 'false';
      dom.setAttribute('aria-label', 'Sumário');
      named(dom, node);
      const draw = () => {
        const found = [];
        editor.state.doc.descendants((each, pos) => {
          const level = each.type.name === 'heading' ? each.attrs.level : each.type.name === 'workspaceToggle' ? each.attrs.level : 0;
          const words = level && (each.type.name === 'heading' ? each : each.firstChild).textContent.trim();
          if (words) found.push({level, words, id: each.attrs.blockId, pos});
          return !each.isTextblock;
        });
        const now = JSON.stringify(found.map(({level, words, id}) => [level, words, id]));
        if (now === drawn) return;
        drawn = now;
        // The first step to the right is of the highest title there is, whatever it is.
        const levels = [...new Set(found.map(({level}) => level))].sort();
        dom.replaceChildren(...found.map(({level, words, id}) => {
          const button = make('button', '', words);
          button.style.setProperty('--ws-depth', levels.indexOf(level));
          button.addEventListener('mousedown', event => event.preventDefault());
          button.addEventListener('click', () => {
            const still = doc.defaultView.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
            editor.view.dom.querySelector(`[data-block-id="${id}"]`)?.scrollIntoView({block: 'start', behavior: still ? 'auto' : 'smooth'});
          });
          return button;
        }));
        if (!found.length) dom.append(make('p', '', 'Os títulos da página aparecem aqui.'));
      };
      doc.defaultView.queueMicrotask(draw);
      editor.on('update', draw);
      return {
        dom,
        update(next) {
          if (next.type !== node.type) return false;
          named(dom, next);
          return true;
        },
        stopEvent: event => event.type === 'click', ignoreMutation: () => true, destroy: () => editor.off('update', draw),
      };
    },
  });

  return [Document.extend({content: columns ? '(block | workspaceColumns)+' : 'block+'}), Columns, Column, Callout, Code, Image, Bookmark, Contents];
}

export function openEmoji(menu, anchor, now, pick, restore) {
  if (!menu) return;
  const cells = found => ({columns: 9, grid: found.map(([emoji, words]) => ({label: words, text: emoji, run: () => pick(emoji)}))});
  const items = query => {
    const typed = emojiIn(query), found = pageEmojis.filter(([, words]) => plain(words).includes(plain(query.trim())));
    return [
      ...(typed ? [{label: 'Usar ' + typed, run: () => pick(typed)}] : []),
      ...(!query ? [{label: 'Ícone ao acaso', glyph: 'refresh', run: () => pick(anyOf(pageEmojis)[0])}] : []),
      ...(!query && now ? [{label: 'Tirar o ícone', glyph: 'trash', run: () => pick(null)}] : []),
      ...(found.length ? [cells(found)] : []),
    ];
  };
  menu.open(anchor, {label: 'Ícone do destaque', find: 'Buscar ou colar um emoji…', width: 350, items: items(''), onQuery: items, chosen: true, restore});
}

/** The image alone, over the page. */
export function showWhole(picture) {
  if (!picture?.src || picture.hidden) return;
  const doc = picture.ownerDocument, dialog = doc.createElement('dialog'), image = doc.createElement('img'), close = doc.createElement('button');
  dialog.className = 'ws-lightbox';
  dialog.setAttribute('aria-label', picture.alt || 'Imagem');
  image.src = picture.src;
  image.alt = picture.alt;
  close.type = 'button';
  close.innerHTML = icon('close');
  close.setAttribute('aria-label', 'Fechar');
  dialog.append(image, close);
  dialog.addEventListener('click', () => dialog.close());
  dialog.addEventListener('close', () => dialog.remove());
  (picture.closest('.workspace-pages') || doc.body).append(dialog);
  dialog.showModal();
}
