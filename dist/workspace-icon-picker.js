import {icon as glyph} from './ui.js';
import {emojiIn} from './workspace-appearance.js';
import {iconTones, inventory, shape} from './workspace-icons.js';

const memory = 'doers.work.icons.v1', kept = 24;
const skinNames = ['Tom padrão', 'Pele clara', 'Pele morena clara', 'Pele morena', 'Pele morena escura', 'Pele escura'];
const plain = text => String(text).normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
const toneOf = value => /_([a-z]+)$/.exec(value || '')?.[1];

function remembered(win) {
  let saved = {};
  try {saved = JSON.parse(win.localStorage.getItem(memory)) || {};} catch {}
  return {tab: saved.tab === 'icons' ? 'icons' : 'emojis', skin: Number.isInteger(saved.skin) && saved.skin >= 0 && saved.skin < 6 ? saved.skin : 0,
    tone: iconTones.some(([tone]) => tone === saved.tone) ? saved.tone : 'gray',
    emojis: Array.isArray(saved.emojis) ? saved.emojis.filter(each => emojiIn(each) === each).slice(0, kept) : [],
    icons: Array.isArray(saved.icons) ? saved.icons.filter(each => /^[a-z0-9-]{1,48}$/.test(each)).slice(0, kept) : []};
}

/** The whole inventory of icons, with search, categories and what was used last. `pick` gets {emoji} or {icon}: "rocket_blue".
 *  Without `icons`, only emojis; with `sendImage`, an image of the person; with `remove`, the way out of having an icon. */
export function openIconPicker(menus, anchor, {doc, label, now = {}, icons = true, pick, sendImage, remove, removeLabel = 'Remover ícone', ...place}) {
  const win = doc.defaultView, state = remembered(win);
  if (now.icon) Object.assign(state, {tab: 'icons', tone: toneOf(now.icon) || state.tone});
  else if (now.emoji || !icons) state.tab = 'emojis';
  let cells = [], active = null, turn = 0, ready = Promise.resolve();
  const el = (tag, name = '', text = '') => {
    const node = doc.createElement(tag);
    if (name) node.className = name;
    if (text) node.textContent = text;
    return node;
  };
  const control = (name, action, {mark, text} = {}) => {
    const node = el('button', '', text);
    node.type = 'button';
    if (mark) node.innerHTML = glyph(mark);
    if (!text) {
      node.setAttribute('aria-label', name);
      node.title = name;
    }
    node.addEventListener('click', action);
    return node;
  };
  const root = el('div', 'ws-icons'), head = el('div', 'ws-icons__head'), tabs = el('div', 'ws-icons__tabs'), find = el('div', 'ws-icons__find'), input = el('input');
  const tones = el('div', 'ws-icons__tones'), list = el('div', 'ws-icons__list'), places = el('nav', 'ws-icons__places');
  const id = 'ws-icons-' + crypto.randomUUID();
  list.id = id;
  list.setAttribute('role', 'listbox');
  list.setAttribute('aria-label', label);
  places.setAttribute('aria-label', 'Categorias');
  tones.setAttribute('role', 'group');
  tones.setAttribute('aria-label', 'Cor do ícone');
  input.type = 'text';
  // On a touch screen the keyboard only comes up when the person asks for it.
  const touch = win.matchMedia?.('(pointer: coarse)').matches, write = () => {if (!touch) input.focus({preventScroll: true});};
  input.autofocus = !touch;
  for (const [name, value] of Object.entries({role: 'combobox', 'aria-label': 'Buscar um ícone', 'aria-controls': id, 'aria-expanded': 'true', 'aria-autocomplete': 'list', autocomplete: 'off', spellcheck: 'false'})) input.setAttribute(name, value);

  const remember = () => {try {win.localStorage.setItem(memory, JSON.stringify(state));} catch {}};
  const done = action => {
    menus.close();
    action();
  };
  /** Nothing of the last kind can be chosen while the other one comes. */
  function clear(...nodes) {
    cells = [];
    mark(null);
    list.replaceChildren(...nodes);
  }
  function choose(cell) {
    const kind = cell.picture ? 'icons' : 'emojis';
    state[kind] = [cell.value, ...state[kind].filter(each => each !== cell.value)].slice(0, kept);
    remember();
    done(() => pick(cell.picture ? {icon: `${cell.value}_${state.tone}`} : {emoji: cell.value}));
  }

  for (const [name, text] of icons ? [['emojis', 'Emojis'], ['icons', 'Ícones']] : [['emojis', 'Emojis']]) {
    const tab = control(text, () => {
      if (state.tab === name) return;
      state.tab = name;
      remember();
      input.value = '';
      clear();
      void draw();
      write();
    }, {text});
    tab.dataset.tab = name;
    tabs.append(tab);
  }
  if (sendImage) tabs.append(control('Enviar imagem', () => done(sendImage), {text: 'Enviar imagem'}));
  head.append(tabs);
  if (remove) head.append(control(removeLabel, () => done(remove), {text: removeLabel}));
  const shuffle = control('Sortear um ícone', () => {
    const all = cells.filter(cell => !cell.again);
    if (all.length) choose(all[Math.floor(Math.random() * all.length)]);
  }, {mark: 'refresh'});
  const skin = control('Tom de pele', () => {
    state.skin = (state.skin + 1) % 6;
    remember();
    void draw(true);
  }, {text: '✋'});
  find.append(input, shuffle, skin);
  for (const [tone, name] of iconTones) {
    const dot = control(name, () => {
      state.tone = tone;
      remember();
      root.dataset.tone = tone;
      for (const each of tones.children) each.setAttribute('aria-pressed', String(each === dot));
    });
    dot.dataset.tone = tone;
    dot.append(el('span'));
    tones.append(dot);
  }

  function mark(cell, show = true) {
    active?.node.classList.remove('is-active');
    active?.node.setAttribute('aria-selected', 'false');
    active = cell || null;
    if (!active) return input.removeAttribute('aria-activedescendant');
    active.node.classList.add('is-active');
    active.node.setAttribute('aria-selected', 'true');
    input.setAttribute('aria-activedescendant', active.node.id);
    if (show) active.node.scrollIntoView({block: 'nearest'});
  }

  const worn = (emoji, skins) => state.skin && skins ? skins.split(' ')[state.skin - 1] : emoji;
  async function draw(keep = false) {
    const mine = ++turn, top = list.scrollTop, query = plain(input.value.trim()), pictures = state.tab === 'icons';
    for (const tab of tabs.querySelectorAll('[data-tab]')) tab.setAttribute('aria-pressed', String(tab.dataset.tab === state.tab));
    input.placeholder = pictures ? 'Buscar um ícone…' : 'Buscar ou colar um emoji…';
    tones.hidden = !pictures;
    skin.hidden = pictures;
    skin.textContent = state.skin ? '✋' + '🏻🏼🏽🏾🏿'.match(/./gu)[state.skin - 1] : '✋';
    skin.setAttribute('aria-label', 'Tom de pele: ' + skinNames[state.skin]);
    skin.title = skinNames[state.skin];
    root.dataset.tone = state.tone;
    for (const dot of tones.children) dot.setAttribute('aria-pressed', String(dot.dataset.tone === state.tone));
    let groups;
    try {
      const wait = win.setTimeout(() => {if (mine === turn) clear(el('p', 'ws-menu__heading', 'Carregando…'));}, 150);
      try {
        groups = await inventory(state.tab);
        if (pictures) await Promise.all([...new Set(groups.flatMap(([, , found]) => found.map(([name]) => name[0])))].map(inventory));
      } finally {win.clearTimeout(wait);}
    } catch {
      if (mine === turn) clear(el('p', 'ws-menu__heading', 'Não deu para carregar os ícones.'), control('Tentar de novo', () => void draw(), {text: 'Tentar de novo'}));
      return;
    }
    if (mine !== turn || !root.isConnected) return;
    const all = groups.map(([name, face, found]) => [name, face, found.map(([value, title, words, skins]) => ({value: pictures ? value : worn(value, skins), base: value, title, words}))]);
    let shown;
    if (query) {
      // Every word has to be there; what starts with them comes first.
      const parts = query.split(/\s+/), typed = pictures ? null : emojiIn(input.value), found = all.flatMap(([, , each]) => each).map(cell => {
        const title = plain(cell.title), text = ' ' + title + ' ' + plain(cell.words);
        return parts.every(part => text.includes(part)) && {cell, rank: title === query ? 0 : title.startsWith(query) ? 1 : parts.every(part => text.includes(' ' + part)) ? 2 : 3};
      }).filter(Boolean).sort((a, b) => a.rank - b.rank).map(({cell}) => cell);
      shown = [['Resultados', '', typed ? [{value: typed, title: 'Usar ' + typed}] : found]];
    } else {
      const known = new Map(all.flatMap(([, , each]) => each).map(cell => [cell.value, cell]));
      const last = state[state.tab].map(value => known.get(value) || !pictures && {value, title: value}).filter(Boolean).map(cell => ({...cell, again: true}));
      shown = [...(last.length ? [['Recentes', '', last]] : []), ...all];
    }
    cells = [];
    const parts = shown.filter(([, , each]) => each.length).map(([name, , each]) => {
      const part = el('div', 'ws-icons__part'), grid = el('div', 'ws-icons__grid'), title = el('p', 'ws-menu__heading', name);
      part.setAttribute('role', 'group');
      part.setAttribute('aria-label', name);
      title.setAttribute('role', 'presentation');
      grid.setAttribute('role', 'presentation');
      for (const cell of each) {
        cell.picture = pictures;
        const node = cell.node = el('button', '', pictures ? '' : cell.value);
        if (pictures) node.innerHTML = shape(cell.value);
        node.type = 'button';
        node.tabIndex = -1;
        node.id = id + '-' + cells.length;
        node.title = cell.title;
        node.setAttribute('role', 'option');
        node.setAttribute('aria-selected', 'false');
        node.setAttribute('aria-label', cell.title);
        node.dataset.cell = cells.push(cell) - 1;
        grid.append(node);
      }
      part.append(title, grid);
      return part;
    });
    list.replaceChildren(...(parts.length ? parts : [el('p', 'ws-menu__heading', 'Nenhum resultado')]));
    places.hidden = Boolean(query);
    places.replaceChildren(...(query ? [] : all.map(([name, face]) => {
      const part = parts.find(each => each.getAttribute('aria-label') === name);
      const go = control(name, () => {
        list.scrollTop = part.offsetTop;
        write();
      }, pictures ? {} : {text: face});
      if (pictures) go.innerHTML = shape(face);
      go.setAttribute('aria-label', name);
      go.title = name;
      return go;
    })));
    active = null;
    mark(query ? cells[0] : null, false);
    list.scrollTop = keep ? top : 0;
  }

  /** The one above or below, by where they are: the lines of each group end in different places. */
  function beside(down) {
    const here = active.node.getBoundingClientRect(), from = cells.indexOf(active);
    let line = null, best = null;
    for (let at = from + (down ? 1 : -1); cells[at]; at += down ? 1 : -1) {
      const box = cells[at].node.getBoundingClientRect();
      if (Math.abs(box.top - here.top) < 2) continue;
      line ??= box.top;
      if (Math.abs(box.top - line) > 1) break;
      if (!best || Math.abs(box.left - here.left) < Math.abs(best.left - here.left)) best = {left: box.left, cell: cells[at]};
    }
    return best?.cell || active;
  }
  input.addEventListener('input', () => {ready = draw();});
  input.addEventListener('keydown', event => {
    if (event.isComposing) return;
    const side = {ArrowRight: 1, ArrowLeft: -1}[event.key], line = {ArrowDown: true, ArrowUp: false}[event.key];
    if (event.key === 'Enter') {
      // Who types fast may be ahead of the list: the choice is of what was typed, when it comes.
      const typed = input.value;
      if (!typed.trim()) {
        if (active) choose(active);
      } else void ready.then(() => {if (root.isConnected && input.value === typed && active) choose(active);});
    } else if (line !== undefined) mark(active ? beside(line) : cells[0]);
    else if (side && active && (!input.value || active !== cells[0])) mark(cells[Math.max(0, Math.min(cells.length - 1, cells.indexOf(active) + side))]);
    else return;
    event.preventDefault();
  });
  list.addEventListener('mousedown', event => event.preventDefault());
  list.addEventListener('pointerover', event => {
    const cell = event.pointerType !== 'touch' && cells[event.target.closest('[data-cell]')?.dataset.cell];
    if (cell && cell !== active) mark(cell, false);
  });
  list.addEventListener('click', event => {
    const cell = cells[event.target.closest('[data-cell]')?.dataset.cell];
    if (cell) choose(cell);
  });

  root.append(head, find, tones, list, places);
  menus.open(anchor, {label, width: 408, content: root, ...place});
  if (root.isConnected) void draw();
}
