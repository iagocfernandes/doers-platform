import {createDrag} from './workspace-drag.js';

const maxDepth = 8;

/** The navigation of the workspace: the tasks, what is at hand, the pages as a tree, the bases and the trash.
 *  `model` tells what there is and `act` does what is asked; what the person opened, closed and hid stays with them in this browser. */
export function createWorkspaceSidebar({host, el, button, mark, model, act, readOnly = false, spaceName = '', storageKey = ''}) {
  const doc = host.ownerDocument, win = doc.defaultView;
  let kept = null, stale = false;
  try {kept = JSON.parse(win.localStorage.getItem(storageKey));} catch {}
  const closed = new Set(Array.isArray(kept?.closed) ? kept.closed : ['Recentes']);
  const expanded = new Set(Array.isArray(kept?.expanded) ? kept.expanded : []);

  const node = el('aside', 'workspace-pages__sidebar');
  node.id = 'workspace-pages-navigation-' + crypto.randomUUID();
  node.setAttribute('aria-label', 'Páginas do workspace');
  const inside = el('div', 'workspace-pages__sidebar-body'), head = el('div', 'workspace-pages__sidebar-head');
  const home = button(spaceName || 'Início', () => act.home(), {className: 'workspace-pages__home'});
  home.title = 'Abrir a página inicial';
  const closeNavigation = button('Recolher navegação', () => act.close(), {glyph: 'sidebar', iconOnly: true, className: 'workspace-pages__icon-button'});
  head.append(home, closeNavigation);
  if (!readOnly) head.append(button('Nova página', () => act.create(null), {glyph: 'edit', iconOnly: true, className: 'workspace-pages__icon-button'}));
  const search = button('Buscar', () => act.search(), {glyph: 'search', className: 'workspace-pages__search'});
  search.append(el('kbd', '', /Mac|iP/.test(win.navigator.platform) ? '⌘K' : 'Ctrl K'));
  search.setAttribute('aria-label', 'Buscar no Work');
  const scroller = el('div', 'workspace-pages__sidebar-scroll');
  const area = label => {
    const nav = el('nav', 'workspace-pages__tree');
    nav.setAttribute('aria-label', label);
    return nav;
  };
  const quick = area('Acesso rápido'), tree = area('Hierarquia de páginas'), bases = area('Lista de bases'), last = area('Itens excluídos');
  scroller.append(quick, tree, bases, last);
  inside.append(head, search, scroller);
  node.append(inside);

  function keep() {
    try {win.localStorage.setItem(storageKey, JSON.stringify({closed: [...closed], expanded: [...expanded].slice(-200)}));} catch {}
  }

  const rowButton = (label, glyph, run) => {
    const control = button(label, run, {glyph, iconOnly: true, className: 'workspace-pages__row-button'});
    return control;
  };

  function section(name, rows, {add, addLabel = 'Nova página em ' + name, more, hint = ''} = {}) {
    const group = el('section', 'workspace-pages__section'), top = el('div', 'workspace-pages__section-head');
    const open = !closed.has(name);
    const toggle = button(name, () => {
      if (open) closed.add(name);
      else closed.delete(name);
      keep();
      render();
    }, {className: 'workspace-pages__section-name'});
    toggle.dataset.workspaceSection = name;
    toggle.setAttribute('aria-expanded', String(open));
    top.append(toggle);
    if (more) {
      const control = rowButton('Mais ações em ' + name, 'more', () => more(control));
      control.setAttribute('aria-haspopup', 'menu');
      top.append(control);
    }
    if (add) top.append(rowButton(addLabel, 'plus', add));
    group.append(top);
    if (open) {
      const list = rows();
      group.append(list.childElementCount ? list : el('p', 'workspace-pages__tree-message', hint));
    }
    return group;
  }

  /** One line. What is in it depends on what the item allows; the rest of the line opens it. */
  function line({label, glyph, icon, open, current = false, depth = 0, data = {}, actions = [], drag = null}) {
    const row = el('div', 'workspace-pages__tree-row');
    row.style.setProperty('--ws-depth', Math.min(depth, maxDepth));
    row.classList.toggle('is-current', current);
    const link = button(label, open, {glyph, className: 'workspace-pages__tree-link'});
    if (icon) link.prepend(icon);
    Object.assign(link.dataset, data);
    link.title = label;
    if (current) link.setAttribute('aria-current', 'page');
    row.append(link, ...actions);
    if (drag) dragged.set(row, drag);
    return row;
  }

  function moreButton(item, control = rowButton('Ações de ' + item.title, 'more', () => act.menu(item, control))) {
    control.dataset.workspaceActions = item.id;
    control.setAttribute('aria-haspopup', 'dialog');
    return control;
  }

  const listOf = rows => {
    const ul = el('ul');
    for (const row of rows) {
      const li = el('li');
      li.append(row);
      ul.append(li);
    }
    return ul;
  };

  /** Favourites and recents: any kind of item, in one level. */
  const shelf = (items, group) => listOf(items.map(item => line({
    label: item.title, icon: mark(item), current: item.kind === 'record' && model.here(item.kind, item.id), open: () => act.open(item.kind, item.id),
    data: {['workspace' + group]: item.id}, actions: [moreButton(item)],
    drag: group === 'Favorite' ? {group: 'favorites', id: item.id} : null,
  })));

  function toggleBranch(page) {
    if (!expanded.delete(page.id)) expanded.add(page.id);
    keep();
    render();
  }

  function branch(pages, group, parents = new Set(), depth = 0) {
    const ul = el('ul');
    for (const page of pages) {
      if (parents.has(page.id)) continue;
      const children = model.children(page.id).filter(child => child.id !== page.id && !parents.has(child.id));
      const li = el('li'), open = expanded.has(page.id);
      const expand = button((open ? 'Recolher ' : 'Expandir ') + page.title, () => toggleBranch(page),
        {glyph: 'chevron', iconOnly: true, className: 'workspace-pages__expand'});
      expand.dataset.workspaceExpand = page.id;
      expand.setAttribute('aria-expanded', String(open));
      const row = line({
        label: page.title, icon: mark(page), depth, current: model.here('page', page.id), open: () => act.open('page', page.id),
        data: {workspacePage: page.id}, drag: {group, id: page.id, page, depth, children, open},
        actions: [expand, moreButton({...page, kind: 'page'}),
          ...(model.canNest(page) ? [rowButton('Nova página dentro de ' + page.title, 'plus', () => act.create(page.id))] : [])],
      });
      row.classList.toggle('has-children', children.length > 0);
      li.append(row);
      if (open && children.length) li.append(branch(children, group, new Set([...parents, page.id]), depth + 1));
      else if (open) {
        const none = el('p', 'workspace-pages__tree-none', 'Nenhuma página dentro');
        none.style.setProperty('--ws-depth', Math.min(depth + 1, maxDepth));
        li.append(none);
      }
      ul.append(li);
    }
    return ul;
  }

  const areas = [quick, tree, bases, last];
  function render() {
    if (drag.active) {
      stale = true;
      return;
    }
    stale = false;
    const holder = areas.find(nav => nav.contains(doc.activeElement)), held = holder && {...doc.activeElement.dataset}, top = scroller.scrollTop;
    dragged.clear();
    const {ready, loading, error} = model.status(), favorites = model.favorites(), recents = model.recents();
    quick.replaceChildren(line({label: 'Tarefas', glyph: 'typeTask', current: model.here('tasks'), open: () => act.open('tasks'), data: {workspaceBase: 'tasks'}}));
    if (favorites.length) quick.append(section('Favoritos', () => shelf(favorites, 'Favorite')));
    if (recents.length) quick.append(section('Recentes', () => shelf(recents, 'Recent')));

    tree.replaceChildren();
    if (!ready && !model.children(null).length) {
      tree.append(el('p', 'workspace-pages__tree-message', loading ? 'Carregando páginas…' : error));
      if (!loading && error) tree.append(button('Tentar novamente', () => act.retry(), {className: 'workspace-pages__button'}));
    } else {
      const roots = model.children(null), alone = roots.filter(page => page.private), few = roots.filter(page => page.restricted && !page.private);
      tree.append(section('Empresa', () => branch(roots.filter(page => !page.restricted), 'Empresa'),
        {add: !readOnly && (() => act.create(null)), hint: 'Nenhuma página ainda.'}));
      if (few.length) tree.append(section('Compartilhadas', () => branch(few, 'Compartilhadas')));
      if (alone.length || model.canKeepPrivate) tree.append(section('Só para você', () => branch(alone, 'Só para você'),
        {add: model.canKeepPrivate && (() => act.create(null, {alone: true})), hint: 'Nenhuma página ainda.'}));
    }

    bases.replaceChildren(section('Bases', () => listOf(model.bases().map(base => line({
      label: base.name, glyph: 'table', current: model.here('database', base.id), open: () => act.open('database', base.id),
      data: {workspaceBase: base.id}, actions: [moreButton({...base, kind: 'database', title: base.name})], drag: {group: 'databases', id: base.id},
    }))), {add: !readOnly && (() => act.createBase()), addLabel: 'Nova base', more: act.basesMenu, hint: 'Nenhuma base ainda.'}));
    const trash = line({label: 'Lixeira', glyph: 'trash', open: () => act.trash(trash.querySelector('button')), data: {workspaceTrash: ''}});
    trash.querySelector('button').setAttribute('aria-haspopup', 'dialog');
    last.replaceChildren(trash);
    scroller.scrollTop = top;
    if (held) {
      const [key, value] = Object.entries(held)[0] || [];
      ([...holder.querySelectorAll('button')].find(control => key && control.dataset[key] === value) || closeNavigation).focus({preventScroll: true});
    }
  }

  const dragged = new Map();
  const rowAt = (x, y) => dragged.get(doc.elementFromPoint(x, y)?.closest('.workspace-pages__tree-row'));
  const boxOf = item => [...dragged].find(([, each]) => each === item)[0].getBoundingClientRect();
  const drag = createDrag(scroller, {
    shell: host,
    scroller: () => scroller,
    grab(event) {
      const row = event.target.closest('.workspace-pages__tree-row'), data = dragged.get(row);
      if (!data || event.target.closest('.workspace-pages__row-button, .workspace-pages__expand')) return null;
      return data.group === 'favorites' || !readOnly && (!data.page || model.canEdit(data.page)) ? {node: row, data} : null;
    },
    aim(data, x, y) {
      const over = rowAt(x, y);
      if (!over || over === data) return null;
      const box = boxOf(over), part = (y - box.top) / box.height;
      const at = (bottom, depth = 0) => ({x: box.left + 8 + depth * 12, y: (bottom ? box.bottom : box.top) - 1, width: box.width - 12 - depth * 12, height: 3});
      if (!data.page) {
        if (over.group !== data.group) return null;
        return {line: at(part > .5), data: {scope: data.group, [part > .5 ? 'after' : 'before']: over.id}};
      }
      if (!over.page) return null;
      const first = over.open && over.children.find(child => child.id !== data.id);
      if (part > .7 && first && model.fits(data.page, over.id)) return {line: at(true, over.depth + 1), data: {parent: over.id, before: first.id}};
      if (part < .3 || part > .7) {
        const parent = over.page.parent_id || null;
        // The first level is one list for each group of people: changing who sees a page is another action.
        if (parent ? !model.fits(data.page, parent) : over.group !== data.group) return null;
        return {line: at(part > .5, over.depth), data: {parent, [part > .5 ? 'after' : 'before']: over.id}};
      }
      return model.fits(data.page, over.id) ? {over: [...dragged].find(([, each]) => each === over)[0], data: {parent: over.id}} : null;
    },
    drop(data, {scope, parent, ...spot}) {
      if (data.page) act.arrange(data.page, parent, spot);
      else act.place(scope, data.id, spot);
    },
    done: () => {if (stale) render();},
  });

  // The menu of a line also opens with the other button of the mouse.
  scroller.addEventListener('contextmenu', event => {
    const control = event.target.closest('.workspace-pages__tree-row')?.querySelector('[data-workspace-actions]');
    if (!control || drag.active) return;
    event.preventDefault();
    control.click();
  });

  return {
    node, tree, home, closeNavigation, render, expanded,
    current: () => scroller.querySelector('[aria-current="page"]'),
    actionsOf: id => scroller.querySelector(`[data-workspace-actions="${id}"]`),
    shows: name => !closed.has(name),
    destroy: () => drag.destroy(),
  };
}
