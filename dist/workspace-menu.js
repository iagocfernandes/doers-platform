import {icon} from './ui.js';

const plain = text => String(text || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();

/** The floating menu of the workspace. One at a time, above everything, whole by keyboard, and a sheet from below on a phone.
 *  Items: {label, glyph | mark, detail, danger, checked, run}, {heading}, {line} or {grid: [{label, text | cover, run}], columns}. */
export function createWorkspaceMenu(host) {
  const doc = host.ownerDocument, win = doc.defaultView;
  let menu = null;
  const el = (tag, className = '', text = '') => {
    const node = doc.createElement(tag);
    node.className = className;
    node.textContent = text;
    return node;
  };

  function close(restoreFocus = true) {
    if (!menu) return;
    const {root, opener, returnTo} = menu;
    const held = root.contains(doc.activeElement) || doc.activeElement === doc.body;
    menu = null;
    doc.removeEventListener('pointerdown', outside, true);
    doc.removeEventListener('keydown', escape, true);
    win.removeEventListener('scroll', place, true);
    win.removeEventListener('resize', place);
    root.remove();
    opener?.setAttribute('aria-expanded', 'false');
    if (restoreFocus && held) (opener?.isConnected ? opener : returnTo?.())?.focus({preventScroll: true});
  }

  function outside(event) {
    if (!menu.root.contains(event.target) && !menu.opener?.contains(event.target)) close(false);
  }

  function escape(event) {
    if (event.key !== 'Escape' || event.isComposing) return;
    event.preventDefault();
    event.stopPropagation();
    close();
  }

  function place(event) {
    if (!menu || event?.target?.nodeType && menu.root.contains(event.target)) return;
    const {root, opener, align} = menu;
    if (opener?.isConnected) menu.rect = opener.getBoundingClientRect();
    const {rect} = menu, width = root.offsetWidth, gap = 8;
    root.style.maxHeight = '';
    const left = align === 'end' ? rect.right - width : rect.left;
    root.style.left = Math.max(gap, Math.min(left, win.innerWidth - width - gap)) + 'px';
    const below = win.innerHeight - gap - (rect.bottom + 4), height = root.offsetHeight;
    if (height <= below || below > 240) {
      root.style.maxHeight = Math.min(height, below) + 'px';
      root.style.top = rect.bottom + 4 + 'px';
    } else root.style.top = Math.max(gap, rect.top - height - 4) + 'px';
  }

  function mark(index, focus = true) {
    const {acts, input} = menu;
    menu.index = index;
    acts.forEach(({node}, i) => {
      node.classList.toggle('is-active', i === index);
      if (input) node.setAttribute('aria-selected', String(i === index));
      else node.tabIndex = i === index ? 0 : -1;
    });
    const active = acts[index]?.node;
    if (input) {
      if (active) input.setAttribute('aria-activedescendant', active.id);
      else input.removeAttribute('aria-activedescendant');
      active?.scrollIntoView?.({block: 'nearest'});
    } else if (focus) active?.focus({preventScroll: false});
  }

  function run(index) {
    const act = menu?.acts[index];
    if (!act) return;
    close();
    act.item.run();
  }

  function draw() {
    const {list, input, items} = menu, query = plain(input?.value);
    menu.acts = [];
    list.replaceChildren();
    const act = (item, node) => {
      const index = menu.acts.push({item, node}) - 1;
      node.type = 'button';
      node.id = menu.id + '-' + index;
      node.tabIndex = -1;
      node.setAttribute('role', input ? 'option' : 'menuitem');
      node.addEventListener('pointermove', () => {if (menu && menu.index !== index) mark(index, false);});
      node.addEventListener('click', () => run(index));
      return node;
    };
    // What starts with the words comes first, then what has them in the name, then in the path.
    const rank = item => [plain(item.label).startsWith(query), plain(item.label).includes(query),
      plain([item.label, item.detail].join(' ')).includes(query)].indexOf(true);
    const shown = query ? items.filter(item => rank(item) >= 0).sort((a, b) => rank(a) - rank(b)) : items;
    for (const item of shown) {
      if (item.line || item.heading) {
        if (query) continue;
        const part = el('div', item.line ? 'ws-menu__line' : 'ws-menu__heading', item.heading);
        part.setAttribute('role', item.line ? 'separator' : 'presentation');
        list.append(part);
      } else if (item.grid) {
        const grid = el('div', 'ws-menu__grid');
        grid.setAttribute('role', 'presentation');
        grid.style.setProperty('--ws-columns', item.columns);
        for (const cell of item.grid) {
          const node = act(cell, el('button', cell.cover ? 'ws-menu__cover' : 'ws-menu__emoji', cell.text));
          if (cell.cover) node.dataset.cover = cell.cover;
          node.dataset.columns = item.columns;
          node.setAttribute('aria-label', cell.label);
          node.title = cell.label;
          grid.append(node);
        }
        list.append(grid);
      } else {
        const node = act(item, el('button', 'ws-menu__item'));
        node.classList.toggle('is-danger', Boolean(item.danger));
        if (item.mark) node.append(item.mark);
        else if (item.glyph) node.insertAdjacentHTML('beforeend', icon(item.glyph));
        node.append(el('span', 'ws-menu__label', item.label));
        if (item.detail) node.append(el('small', '', item.detail));
        if (item.checked) node.insertAdjacentHTML('beforeend', icon('check'));
        list.append(node);
      }
    }
    if (!menu.acts.length) {
      const none = el('p', 'ws-menu__heading', 'Nenhum resultado');
      none.setAttribute('role', 'presentation');
      list.append(none);
    }
  }

  function keys(event) {
    if (event.isComposing) return;
    const {acts, index, input} = menu, count = acts.length;
    const columns = Number(acts[index]?.node.dataset.columns) || 1;
    const step = {ArrowDown: columns, ArrowUp: -columns, ...(!input && {ArrowRight: 1, ArrowLeft: -1})}[event.key];
    if (step && count) {
      event.preventDefault();
      let next = index + step;
      // Leaving a grid by its last line reaches the first item after it.
      if (columns > 1 && step > 0 && !acts[next]?.node.dataset.columns) next = acts.findIndex(({node}) => !node.dataset.columns);
      mark(Math.max(0, (next + count) % count));
    } else if (!input && ['Home', 'End'].includes(event.key)) {
      event.preventDefault();
      mark(event.key === 'Home' ? 0 : count - 1);
    } else if (event.key === 'Enter' && input) {
      event.preventDefault();
      run(index);
    } else if (event.key === 'Tab') {
      event.preventDefault();
      close();
    }
    event.stopPropagation();
  }

  /** `anchor` is the control that opened it, or a rectangle. Asking again from the same control closes it. */
  function open(anchor, {label, items, find = '', foot = [], width = 265, align = 'start', returnTo = null}) {
    const opener = anchor?.nodeType === 1 ? anchor : null, same = opener && menu?.opener === opener;
    close(same);
    if (same) return;
    const root = el('div', 'ws-menu'), id = 'ws-menu-' + crypto.randomUUID();
    root.setAttribute('popover', 'manual');
    root.setAttribute('role', find ? 'dialog' : 'menu');
    root.setAttribute('aria-label', label);
    root.style.width = width + 'px';
    const list = el('div', 'ws-menu__list');
    list.id = id;
    let input = null;
    if (find) {
      input = el('input');
      input.type = 'text';
      input.placeholder = find;
      input.setAttribute('role', 'combobox');
      input.setAttribute('aria-label', find);
      input.setAttribute('aria-controls', id);
      input.setAttribute('aria-expanded', 'true');
      input.setAttribute('aria-autocomplete', 'list');
      input.addEventListener('input', () => {draw(); mark(0); place();});
      list.setAttribute('role', 'listbox');
      list.setAttribute('aria-label', label);
      root.append(input);
    }
    root.append(list);
    if (foot.length) {
      const last = el('div', 'ws-menu__foot');
      last.append(...foot.map(text => el('span', '', text)));
      root.append(last);
    }
    menu = {root, list, input, items, id, opener, returnTo, align, acts: [], index: 0, rect: opener ? null : anchor};
    host.append(root);
    root.showPopover?.();
    opener?.setAttribute('aria-expanded', 'true');
    root.addEventListener('keydown', keys);
    draw();
    place();
    mark(0, false);
    if (!input) menu.acts[0]?.node.focus({preventScroll: true});
    // On a touch screen the keyboard only comes up when the person asks for it.
    else if (!win.matchMedia?.('(pointer: coarse)').matches) input.focus({preventScroll: true});
    doc.addEventListener('pointerdown', outside, true);
    doc.addEventListener('keydown', escape, true);
    win.addEventListener('scroll', place, true);
    win.addEventListener('resize', place);
  }

  return {open, close, get isOpen() {return Boolean(menu);}};
}
