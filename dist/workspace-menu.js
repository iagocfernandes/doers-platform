import {icon} from './ui.js';
import {openIconPicker} from './workspace-icon-picker.js';

const plain = text => String(text || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

/** The floating menus of the workspace. One at a time, above everything, whole by keyboard, and a sheet from below on a phone.
 *  Items: {label, glyph | mark, detail, text, hint, danger, checked, disabled, tone, stay, also, run | sub}, {heading}, {line} or {grid: [{label, cover, run}], columns}.
 *  `sub` gives the items of the next menu, `hint` is the shortcut at the right, `text` is a second line, `tone` draws the name as an option,
 *  `also` has other words that find the item and `stay` leaves the menu open after it.
 *  With `content`, a node of the caller takes the place of the items: a small panel, placed and closed as the menus are.
 *  With `remote`, the items of each search come from it, already chosen and in order. `chosen` says the same of the ones from `onQuery`. */
export function createWorkspaceMenu(host) {
  const doc = host.ownerDocument, win = doc.defaultView;
  // The first is the menu; the ones after it came out of an item of the one before.
  let panels = [], hover = 0;
  const el = (tag, className = '', text = '') => {
    const node = doc.createElement(tag);
    node.className = className;
    node.textContent = text;
    return node;
  };
  const top = () => panels.at(-1);

  /** Closes the menus from this one on. */
  function drop(from) {
    win.clearTimeout(hover);
    for (const panel of panels.splice(from)) {
      win.clearTimeout(panel.wait);
      panel.root.remove();
      panel.source?.setAttribute('aria-expanded', 'false');
      if (panel.inline) for (const name of ['aria-controls', 'aria-activedescendant']) panel.holder.removeAttribute(name);
    }
  }

  function close(restoreFocus = true) {
    if (!panels.length) return;
    const [{opener, returnTo, restore, inline, onClose}] = panels;
    const held = panels.some(({root}) => root.contains(doc.activeElement)) || doc.activeElement === doc.body;
    drop(0);
    doc.removeEventListener('pointerdown', outside, true);
    doc.removeEventListener('keydown', escape, true);
    win.removeEventListener('scroll', follow, true);
    win.removeEventListener('resize', follow);
    opener?.setAttribute('aria-expanded', 'false');
    if (restoreFocus && held && !inline) {
      if (restore) restore();
      else (opener?.isConnected ? opener : returnTo?.())?.focus({preventScroll: true});
    }
    onClose?.();
  }

  function back() {
    if (panels.length < 2) return close();
    const {source} = top();
    drop(panels.length - 1);
    (top().input || source).focus({preventScroll: true});
  }

  function outside(event) {
    if (!panels.some(({root}) => root.contains(event.target)) && !panels[0].opener?.contains(event.target)) close(false);
  }

  function escape(event) {
    if (event.key !== 'Escape' || event.isComposing) return;
    event.preventDefault();
    event.stopPropagation();
    if (panels[0].inline) panels[0].onEscape?.();
    back();
  }

  function follow(event) {
    if (event?.target?.nodeType && panels.some(({root}) => root.contains(event.target))) return;
    if (panels.length > 1) drop(1);
    place(panels[0]);
  }

  let lastRect = null;
  function place(panel) {
    const {root, opener, source, align, rectNow} = panel, gap = 8;
    if (rectNow) panel.rect = rectNow();
    else if (opener?.isConnected) panel.rect = opener.getBoundingClientRect();
    if (panel.rect) lastRect = panel.rect;
    const rect = source ? source.getBoundingClientRect() : panel.rect, width = root.offsetWidth;
    root.style.maxHeight = '';
    const height = root.offsetHeight;
    if (source) {
      const right = rect.right - 2;
      root.style.left = Math.max(gap, right + width > win.innerWidth - gap ? rect.left - width + 2 : right) + 'px';
      root.style.top = Math.max(gap, Math.min(rect.top - 5, win.innerHeight - height - gap)) + 'px';
      return;
    }
    root.style.left = Math.max(gap, Math.min(align === 'end' ? rect.right - width : rect.left, win.innerWidth - width - gap)) + 'px';
    const below = win.innerHeight - gap - (rect.bottom + 4);
    if (height <= below || below > 240) {
      root.style.maxHeight = Math.min(height, below) + 'px';
      root.style.top = rect.bottom + 4 + 'px';
    } else root.style.top = Math.max(gap, rect.top - height - 4) + 'px';
  }

  function mark(panel, index, focus = true) {
    const {acts, holder} = panel;
    panel.index = index;
    acts.forEach(({node}, i) => {
      node.classList.toggle('is-active', i === index);
      if (holder) node.setAttribute('aria-selected', String(i === index));
      else node.tabIndex = i === index ? 0 : -1;
    });
    const active = acts[index]?.node;
    if (holder) {
      if (active) holder.setAttribute('aria-activedescendant', active.id);
      else holder.removeAttribute('aria-activedescendant');
      if (focus) active?.scrollIntoView?.({block: 'nearest'});
    } else if (focus) active?.focus({preventScroll: false});
  }

  function run(panel, index, focus = true) {
    const act = panel.acts[index], depth = panels.indexOf(panel) + 1;
    if (!act || act.item.disabled) return;
    if (act.item.stay) {
      act.item.run();
      refresh();
      return;
    }
    if (!act.item.sub) {
      close();
      act.item.run();
      return;
    }
    if (panels[depth]?.source !== act.node) {
      drop(depth);
      act.node.setAttribute('aria-expanded', 'true');
      show({label: act.item.label, items: act.item.sub(), width: act.item.width || 220, source: act.node});
    }
    if (focus) mark(top(), Math.max(0, top().acts.findIndex(({item}) => item.checked)));
  }

  function draw(panel) {
    const {list, holder, items, id} = panel, query = plain(panel.query);
    panel.acts = [];
    list.replaceChildren();
    const act = (item, node) => {
      const index = panel.acts.push({item, node}) - 1;
      node.type = 'button';
      node.id = id + '-' + index;
      node.tabIndex = -1;
      node.setAttribute('role', holder ? 'option' : 'menuitem');
      // The words stay selected and the cursor stays in the text while the menu is used.
      node.addEventListener('mousedown', event => event.preventDefault());
      node.addEventListener('pointermove', event => {
        if (event.pointerType === 'touch' || !panels.includes(panel) || panel.index === index && panel.pointed) return;
        panel.pointed = true;
        mark(panel, index, false);
        win.clearTimeout(hover);
        hover = win.setTimeout(() => {
          if (!panels.includes(panel)) return;
          if (item.sub) run(panel, index, false);
          else drop(panels.indexOf(panel) + 1);
        }, 90);
      });
      node.addEventListener('click', () => run(panel, index, false));
      return node;
    };
    // What starts with the words comes first, then what has them in the name, then in the path. What is one menu ahead is found too.
    const rank = item => [plain(item.label).startsWith(query), plain(item.label).includes(query),
      plain([item.label, item.detail, item.also].join(' ')).includes(query)].indexOf(true);
    const pool = !query ? items : items.flatMap(item => !item.label ? [] : [item,
      ...(item.sub ? item.sub().filter(inner => inner.label && !inner.sub).map(inner => ({...inner, from: item.label})) : [])]);
    const shown = query && !panel.remote && !panel.chosen ? pool.filter(item => rank(item) >= 0).sort((a, b) => rank(a) - rank(b)) : items;
    for (const item of shown) {
      if (item.line || item.heading) {
        const part = el('div', item.line ? 'ws-menu__line' : 'ws-menu__heading', item.heading);
        part.setAttribute('role', item.line ? 'separator' : 'presentation');
        list.append(part);
      } else if (item.grid) {
        const grid = el('div', 'ws-menu__grid');
        grid.setAttribute('role', 'presentation');
        grid.style.setProperty('--ws-columns', item.columns);
        for (const cell of item.grid) {
          const node = act(cell, el('button', 'ws-menu__cover'));
          node.dataset.cover = cell.cover;
          node.dataset.columns = item.columns;
          node.setAttribute('aria-label', cell.label);
          node.title = cell.label;
          grid.append(node);
        }
        list.append(grid);
      } else {
        const node = act(item, el('button', 'ws-menu__item'));
        node.classList.toggle('is-danger', Boolean(item.danger));
        if (item.mark) {
          item.mark.setAttribute('aria-hidden', 'true');
          node.append(item.mark);
        } else if (item.glyph) node.insertAdjacentHTML('beforeend', icon(item.glyph));
        const label = el('span', 'ws-menu__label', item.label);
        if (item.tone) {
          label.classList.add('ws-tag');
          label.dataset.tone = item.tone;
        }
        node.append(label);
        if (item.disabled) node.setAttribute('aria-disabled', 'true');
        if (item.text) {
          node.classList.add('has-text');
          const more = el('span', 'ws-menu__text');
          more.append(item.text);
          label.append(more);
        }
        if (item.detail || item.from) node.append(el('small', '', item.detail || item.from));
        if (item.checked) node.insertAdjacentHTML('beforeend', icon('check'));
        if (item.hint) {
          const hint = el('kbd', '', item.hint);
          hint.setAttribute('aria-hidden', 'true');
          node.append(hint);
        }
        if (item.sub) {
          node.insertAdjacentHTML('beforeend', icon('chevron', 'ws-menu__more'));
          node.setAttribute('aria-haspopup', 'menu');
          node.setAttribute('aria-expanded', 'false');
        }
        list.append(node);
      }
    }
    if (!panel.acts.length) {
      const none = el('p', 'ws-menu__heading', panel.waiting ? 'Buscando…' : panel.failed || 'Nenhum resultado');
      none.setAttribute('role', 'presentation');
      list.append(none);
    }
  }

  /** True when the key was for the menu. */
  function press(panel, event) {
    const {acts, index, holder, input} = panel, count = acts.length;
    const columns = Number(acts[index]?.node.dataset.columns) || 1;
    const step = {ArrowDown: columns, ArrowUp: -columns, ...((!holder || input && !input.value) && columns > 1 && {ArrowRight: 1, ArrowLeft: -1})}[event.key];
    const ends = {Home: 0, End: count - 1}[event.key];
    if (step) {
      if (!count) return true;
      let next = index + step;
      // Leaving a grid by its last line reaches the first item after it.
      if (columns > 1 && step > 0 && !acts[next]?.node.dataset.columns) next = acts.findIndex(({node}) => !node.dataset.columns);
      mark(panel, Math.max(0, (next + count) % count));
    } else if (!input && ends !== undefined) mark(panel, ends);
    else if (event.key === 'ArrowRight' && acts[index]?.item.sub && (!input || input.selectionStart === input.value.length)) run(panel, index);
    else if (event.key === 'ArrowLeft' && panels.length > 1) back();
    else if (event.key === 'Enter' && holder) {
      // Whoever types and presses Enter at once means what is being searched, not what was on the screen.
      if (panel.waiting) panel.enter = true;
      else run(panel, index);
    }
    else if (event.key === 'Tab') {
      if (panel.inline) run(panel, index);
      else close();
    } else return false;
    return true;
  }

  function show({label, items = [], find = '', foot = [], width = 265, source = null, inline = false, content = null, ...rest}) {
    const root = el('div', 'ws-menu'), id = 'ws-menu-' + crypto.randomUUID();
    root.setAttribute('popover', 'manual');
    root.setAttribute('role', find || content ? 'dialog' : inline ? 'presentation' : 'menu');
    root.setAttribute('aria-label', label);
    root.style.width = width + 'px';
    const list = el('div', 'ws-menu__list');
    list.id = id;
    const panel = {root, list, items, id, source, inline, content, acts: [], index: 0, query: '', input: null, holder: inline || null, ...rest};
    if (source) {
      // On a phone the menus cover each other: this is the way back.
      const last = el('button', 'ws-menu__back');
      last.type = 'button';
      last.tabIndex = -1;
      last.insertAdjacentHTML('beforeend', icon('chevron'));
      last.append(el('span', '', label));
      last.setAttribute('aria-label', 'Voltar');
      last.addEventListener('click', back);
      root.append(last);
    }
    if (find) {
      const input = panel.input = panel.holder = el('input');
      input.type = 'text';
      input.placeholder = find;
      input.setAttribute('role', 'combobox');
      input.setAttribute('aria-label', find);
      input.setAttribute('aria-expanded', 'true');
      input.setAttribute('aria-autocomplete', 'list');
      input.addEventListener('input', () => filter(panel, input.value));
      root.append(input);
    }
    if (panel.holder) {
      panel.holder.setAttribute('aria-controls', id);
      list.setAttribute('role', 'listbox');
      list.setAttribute('aria-label', label);
    }
    if (content) {
      root.classList.add('is-panel');
      root.append(content);
    } else root.append(list);
    if (foot.length) {
      const last = el('div', 'ws-menu__foot');
      last.append(...foot.map(text => el('span', '', text)));
      root.append(last);
    }
    root.addEventListener('keydown', event => {
      if (event.isComposing) return;
      if (!content && press(panel, event)) event.preventDefault();
      event.stopPropagation();
    });
    panels.push(panel);
    host.append(root);
    root.showPopover?.();
    if (panel.remote) void ask(panel);
    if (!content) draw(panel);
    place(panel);
    mark(panel, 0, false);
    return panel;
  }

  function filter(panel, query) {
    if (panels.length > 1) drop(1);
    panel.query = query;
    if (panel.remote) {
      Object.assign(panel, {waiting: true, enter: false});
      win.clearTimeout(panel.wait);
      panel.wait = win.setTimeout(() => void ask(panel), 140);
      return;
    }
    if (panel.onQuery) panel.items = panel.onQuery(query);
    draw(panel);
    mark(panel, 0);
    place(panel);
  }

  /** Asks for the items again, keeping what is written and where the person is. */
  function refresh() {
    const panel = panels[0];
    if (!panel) return;
    if (panel.remote) return void ask(panel);
    if (panel.onQuery) panel.items = panel.onQuery(panel.query);
    const {index} = panel;
    draw(panel);
    mark(panel, Math.min(index, panel.acts.length - 1));
    place(panel);
  }

  /** What was found stays on the screen until the next answer. An answer that is late for what is now written is left out. */
  async function ask(panel) {
    const {query} = panel;
    Object.assign(panel, {waiting: true, failed: ''});
    panel.list.setAttribute('aria-busy', 'true');
    let items = [], failed = '';
    try {
      items = await panel.remote(query);
    } catch (error) {
      failed = error?.message || 'Não deu para buscar agora.';
    }
    if (!panels.includes(panel) || panel.query !== query) return;
    Object.assign(panel, {items, failed, waiting: false});
    panel.list.removeAttribute('aria-busy');
    draw(panel);
    mark(panel, 0);
    place(panel);
    if (panel.enter) run(panel, 0);
  }

  /** `anchor` is the control that opened it, a rectangle, or a function that gives one, for what can move. Asking again from the same control closes it.
   *  With `inline`, the text that has the cursor: it keeps the focus and sends the keys (`key`) and the words (`filter`). */
  function open(anchor, options) {
    // What opened the panel may have been drawn again meanwhile: its new self takes the place, or where the last panel was.
    if (anchor?.nodeType === 1 && !anchor.isConnected) anchor = options.returnTo?.() || lastRect;
    const opener = anchor?.nodeType === 1 ? anchor : null, same = opener && panels[0]?.opener === opener;
    close(same);
    if (same) return;
    const rectNow = typeof anchor === 'function' ? anchor : null;
    // Before the measures: the buttons of a line only take their place while the pointer is there or their menu is open.
    opener?.setAttribute('aria-expanded', 'true');
    const panel = show({align: 'start', ...options, opener, rectNow, rect: opener || rectNow ? null : anchor});
    const {input, inline, content} = panel;
    if (content) (content.querySelector('[autofocus]') || content.querySelector('button, input, select') || content).focus({preventScroll: true});
    else if (!input && !inline) panel.acts[0]?.node.focus({preventScroll: true});
    // On a touch screen the keyboard only comes up when the person asks for it.
    else if (input && !win.matchMedia?.('(pointer: coarse)').matches) input.focus({preventScroll: true});
    doc.addEventListener('pointerdown', outside, true);
    doc.addEventListener('keydown', escape, true);
    win.addEventListener('scroll', follow, true);
    win.addEventListener('resize', follow);
  }

  const menus = {
    open, close, refresh,
    /** The inventory of icons, also for who writes the text (src/workspace-blocks.js). */
    icons: (anchor, options) => openIconPicker(menus, anchor, {doc, ...options}),
    key: event => panels[0]?.inline ? press(top(), event) : false,
    filter: query => panels[0] && filter(panels[0], query),
    /** A panel that changed its size goes back to its place. */
    settle: () => panels[0] && place(panels[0]),
    get isOpen() {return panels.length > 0;},
    get opener() {return panels[0]?.opener || null;},
    get count() {return panels[0]?.acts.length || 0;},
  };
  return menus;
}
