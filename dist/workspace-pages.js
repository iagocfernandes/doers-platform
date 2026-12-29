import {icon} from './ui.js';
import {createWorkAutosave, sameWorkValue} from './work-autosave.js';
import {mountWorkspaceFiles} from './work-task-files.js';
import {viewLayouts} from './work-view-config.js';
import {anyOf, coverNames, coverOf, iconOf, pageEmojis} from './workspace-appearance.js';
import {mountWorkspaceDatabases, workspaceViewLayouts} from './workspace-databases.js';
import {createWorkspaceMenu} from './workspace-menu.js';

const databaseResource = '/workspace-databases';
const NO_DATABASE = '';

const resource = '/workspace-pages';
const maxParentDepth = 8;
const blankTitle = 'Nova página';
const sidebarKey = 'doers.work.sidebar';
const pagePath = id => resource + '/' + encodeURIComponent(id);
const uuid = /^[\da-f]{8}-[\da-f]{4}-[1-5][\da-f]{3}-[89ab][\da-f]{3}-[\da-f]{12}$/i;
const list = value => Array.isArray(value) ? value : [];
const titleOrder = new Intl.Collator('pt-BR', {numeric: true, sensitivity: 'base'});
// A draft from before icons and covers could be chosen has no appearance: it never takes away the one the page has.
const fields = page => ({
  title: page.title.trim(), document: page.document ?? null,
  ...(page.database_id ? {values: page.values ?? {}} : {parent_id: page.parent_id ?? null}),
  ...(!page.database_id && page.appearance && {appearance: page.appearance}),
});
const savedFields = page => fields(page.database_id ? page : {...page, appearance: page.appearance ?? {}});
const changesFrom = (values, base) => Object.fromEntries(Object.entries(values).filter(([key, value]) => !sameWorkValue(value, base?.[key])));
const confirmedPage = (page, id = page?.id) => Boolean(id && page?.id === id && typeof page.title === 'string' && Number.isInteger(page.revision));

function* documentBlocks(node, type) {
  if (node?.type === type) yield node.attrs;
  for (const child of list(node?.content)) yield* documentBlocks(child, type);
}

function linkedView(node, blockId) {
  for (const attrs of documentBlocks(node, 'linkedWorkView')) {
    if (attrs?.blockId === blockId) return {id: attrs.viewId, config: attrs.config ?? null};
  }
}

function changedValues(values = {}, base = {}) {
  const ids = new Set([...Object.keys(base), ...Object.keys(values)]);
  return Object.fromEntries([...ids].filter(id => !sameWorkValue(base[id], values[id]))
    .map(id => [id, values[id] ?? null]));
}

function mergeValues(base, patch) {
  return Object.fromEntries(Object.entries({...base, ...patch}).filter(([, value]) => value !== null));
}

const wordsIn = node => [node?.text ? node.text.split(/\s+/).filter(Boolean).length : 0,
  ...list(node?.content).map(wordsIn)].reduce((total, count) => total + count, 0);

function editedText(at) {
  const minutes = Math.floor((Date.now() - at) / 60000), day = {day: 'numeric', month: 'short'};
  if (!Number.isFinite(minutes)) return 'Salvo';
  if (minutes < 1) return 'Editado agora';
  if (minutes < 60) return `Editado há ${minutes} min`;
  if (minutes < 1440) return `Editado há ${Math.floor(minutes / 60)} h`;
  return 'Editado em ' + new Date(at).toLocaleDateString('pt-BR',
    new Date(at).getFullYear() === new Date().getFullYear() ? day : {...day, year: 'numeric'});
}

function pageChanges(form, base) {
  const values = fields(form);
  const patch = changesFrom(values, base);
  if (patch.values) patch.values = changedValues(values.values, base.values);
  return patch;
}

export function mountWorkspacePages(host, {
  request, requestFile, readOnly = false, migrationScope = null, storageScope = {}, onOpenTask = () => {}, onNavigate = () => {},
  listViews = () => [], properties = () => [], projectName, assigneeName, projects = () => [],
  createLinkedView, subscribeRows, loadEditor, onBackToTasks, onAuth = () => {},
  // Beside a conversation only the open item shows; whoever mounted it draws the header and the way back.
  beside = false, onOpenDatabase = () => {}, onChanged = () => {}, spaceName = '',
} = {}) {
  const doc = host.ownerDocument;
  const win = doc.defaultView;
  const records = new Map();
  const recordPages = new Map();
  const loadingParents = new Set();
  const pageListeners = new Set();
  const expanded = new Set();
  let started = false, visible = false, destroyed = false, indexReady = false, indexLoading = false;
  let indexError = '', selected = null, current = null, editor = null, editorFiles = null, modal = null;
  let activeLoad = 0, autosave, composing = false, lost = false;
  let shell, sidebar, tree, bases, openNavigation, closeNavigation, breadcrumbs, actions, content, toast, menus;
  let coverSlot, iconSlot, controlSlot, article;
  // The sidebar has three ways of being: the one the person left, a drawer on a phone, and out of the way of a full-page database.
  let sidebarClosed = false, drawerOpen = false, fullPageOpen = false, narrow = null, clock = 0, toastTimer = 0;
  let creating = false, titleToSelect = null, blockToShow = null;
  const sending = new WeakSet();
  const blankKeys = new Map(), closedSections = new Set(), edited = new Map();
  let titleField, descriptionLine, editorSlot, statusLine, recovery, legacyLinks;

  let pageMain, databaseArea, databaseMount, databasesLink, returnToPage, databaseManager;
  let databaseMode = false, catalogLoad = null, databases = [], databaseViews = [], databaseOrigin;
  const importPanels = new Map();
  const databaseListeners = new Set();
  const allViews = () => [
    ...list(listViews()),
    ...databaseViews.map(view => ({
      ...view, label: [databaseById(view.database_id)?.name, view.name].filter(Boolean).join(' · '),
    })),
  ];
  const canEdit = item => !readOnly && item?.can_edit !== false;
  const actorId = typeof storageScope === 'string' ? '' : storageScope?.actor || '';
  const ownAccess = /^[\da-f]{8}(-[\da-f]{4}){3}-[\da-f]{12}$/i.test(actorId) ? {readers: [actorId], editors: [actorId]} : null;
  const databaseById = id => databases.find(database => database.id === id);
  const databasePath = id => databaseResource + '/' + encodeURIComponent(id);

  function loadDatabaseCatalog() {
    if (catalogLoad) return catalogLoad;
    catalogLoad = (async () => {
      const result = await request(databaseResource);
      if (destroyed) return;
      if (!Array.isArray(result?.databases) || !Array.isArray(result?.views)) {
        throw Error('Não foi possível conferir as bases deste espaço.');
      }
      databases = result.databases;
      databaseViews = result.views;
      renderBases();
      if (current?.form.database_source_id && descriptionLine) {
        descriptionLine.textContent = databaseById(current.form.database_source_id)?.description || '';
      }
    })().finally(() => {catalogLoad = null;});
    return catalogLoad;
  }

  function databaseChanged() {
    void loadDatabaseCatalog().catch(() => {});
    for (const listener of databaseListeners) listener();
    onChanged();
  }

  function refreshLinkedBases() {
    if (!visible || destroyed || doc.hidden) return;
    databaseChanged();
    void refreshIndex();
  }

  async function toggleImport({trigger, area, mount, panel}) {
    if (readOnly || !migrationScope || destroyed || !visible || trigger.disabled) return;
    area.hidden = !area.hidden;
    trigger.setAttribute('aria-expanded', String(!area.hidden));
    if (area.hidden || panel) return;
    trigger.disabled = true;
    try {
      const mountPanel = await mount();
      if (!destroyed) importPanels.get(trigger).panel = mountPanel(area, {
        request, scope: migrationScope, onAuth,
        onImported() {
          if (destroyed) return;
          databaseChanged();
          void refreshIndex();
          if (databaseMode) void databaseManager?.refresh();
        },
      });
    } catch {
      area.textContent = 'Não foi possível carregar a importação. Feche e abra novamente para tentar.';
    } finally {
      if (!destroyed) trigger.disabled = false;
    }
  }

  function addImport(label, suffix, mount) {
    const area = el('section', 'workspace-pages__import');
    area.id = `${sidebar.id}-${suffix}`;
    area.hidden = true;
    const trigger = button(label, () => void toggleImport(importPanels.get(trigger)), {className:'workspace-pages__button'});
    trigger.setAttribute('aria-controls', area.id);
    trigger.setAttribute('aria-expanded', 'false');
    importPanels.set(trigger, {trigger, area, mount, panel: null});
    databaseArea.append(trigger, area);
  }

  function getDatabaseManager() {
    if (!databaseManager) databaseManager = mountWorkspaceDatabases(databaseMount, {
      request, readOnly, onChange: databaseChanged, onAuth, beside,
      onOpenRecord: row => navigate(row.id, {announce: true, focus: true}),
    });
    return databaseManager;
  }

  function openDatabases(databaseId) {
    if (!visible || destroyed) return;
    if (!databaseMode) databaseOrigin = doc.activeElement;
    databaseMode = true;
    if (databaseId) onOpenDatabase(databaseId);
    shell.classList.add('is-database-mode');
    const manager = getDatabaseManager();
    pageMain.hidden = true;
    databaseArea.hidden = false;
    databasesLink.setAttribute('aria-current', 'page');
    menus.close(false);
    drawerOpen = false;
    syncNavigation();
    manager.setVisible(true);
    returnToPage.focus({preventScroll: true});
    if (databaseId) void manager.openDatabase(databaseId);
  }

  function closeDatabases(restoreFocus = false) {
    if (!databaseMode) return;
    databaseMode = false;
    shell.classList.remove('is-database-mode');
    databaseManager?.setVisible(false);
    databaseArea.hidden = true;
    pageMain.hidden = false;
    databasesLink.removeAttribute('aria-current');
    if (restoreFocus) (databaseOrigin?.isConnected ? databaseOrigin : databasesLink).focus({preventScroll: true});
  }

  async function saveDatabaseView(database, values, idempotencyKey) {
    const response = await request(databasePath(database.id) + '/views', {
      method: 'POST', body: {...values, idempotency_key: idempotencyKey},
    });
    const view = response?.item;
    if (!view?.id) throw Error('A resposta não confirmou a visualização.');
    databaseViews = [...databaseViews.filter(existing => existing.id !== view.id), {...view, database_id: database.id}];
    return view;
  }

  const el = (tag, className = '', text = '') => {
    const node = doc.createElement(tag);
    node.className = className;
    node.textContent = text;
    return node;
  };
  function button(label, action, {glyph, iconOnly = false, className = ''} = {}) {
    const node = el('button', className);
    node.type = 'button';
    if (glyph) node.innerHTML = icon(glyph);
    if (iconOnly) {
      node.setAttribute('aria-label', label);
      node.title = label;
    } else {
      node.append(el('span', '', label));
    }
    node.addEventListener('click', action);
    return node;
  }
  function pageIcon(appearance) {
    const known = iconOf(appearance);
    if (!known) return null;
    const mark = el('span', 'workspace-page-icon', known.emoji || '');
    mark.setAttribute('aria-hidden', 'true');
    if (known.tone) {
      mark.dataset.tone = known.tone;
      mark.innerHTML = icon('document');
    }
    return mark;
  }
  function pageMark(page) {
    const known = pageIcon(page?.appearance);
    if (known) return known;
    const mark = el('span', 'workspace-page-icon');
    mark.setAttribute('aria-hidden', 'true');
    mark.innerHTML = icon('document');
    return mark;
  }
  /** A short notice. With an action (`{label, run}`), it stays longer and has a button. */
  function say(text, action = null) {
    const hide = () => toast.classList.remove('is-visible');
    toast.replaceChildren(el('span', '', text), ...(action ? [button(action.label, () => {
      hide();
      action.run();
    })] : []));
    toast.classList.toggle('has-action', Boolean(action));
    toast.classList.add('is-visible');
    win.clearTimeout(toastTimer);
    toastTimer = win.setTimeout(hide, action ? 8000 : 2600);
  }
  const addressOf = (id, block) => new URL('#work/pages/' + [id, block].filter(Boolean).map(encodeURIComponent).join('/'), doc.location.href).href;
  async function copyAddress(id, block = null) {
    try {
      await win.navigator.clipboard.writeText(addressOf(id, block));
      say('Link copiado');
      return true;
    } catch {
      say('O navegador não deixou copiar o link.');
      return false;
    }
  }
  function navButton(id, label, className = '') {
    const node = button(label, () => navigate(id, {announce: true, focus: true}), {className});
    if (id) {
      node.prepend(pageMark(knownPage(id)));
      node.dataset.workspacePage = id;
    }
    if (selected === id) node.setAttribute('aria-current', 'page');
    node.title = label;
    return node;
  }
  function message(error, fallback) {
    if (error?.status === 401 && !destroyed) onAuth();
    return error?.name === 'AbortError' ? fallback : error?.message || fallback;
  }
  function mergeRecord(page) {
    const target = page.database_id ? recordPages : records;
    const previous = target.get(page.id);
    if (!previous || previous.revision <= page.revision) {
      target.set(page.id, {id: page.id, title: page.title, parent_id: page.parent_id ?? null,
        database_id: page.database_id, revision: page.revision,
        restricted: page.restricted === true, private: page.private === true, can_edit: page.can_edit,
        childOrder: page.document ? [...new Set([...documentBlocks(page.document, 'workspacePageLink')].map(attrs => attrs.pageId))]
          : previous?.revision === page.revision ? previous.childOrder : undefined,
        appearance: page.appearance});
      const at = Date.parse(page.updated_at);
      if (at) edited.set(page.id, at);
    }
  }
  const knownPage = id => records.get(id) || recordPages.get(id);
  const ordered = pages => Array.from(pages).sort((a, b) => titleOrder.compare(a.title, b.title) || a.id.localeCompare(b.id));
  function ancestors(id) {
    const path = [], seen = new Set();
    while (id && knownPage(id) && !seen.has(id)) {
      seen.add(id);
      const item = knownPage(id);
      path.unshift(item);
      id = item.parent_id;
    }
    return path;
  }
  function expandAncestors(id) {
    for (const parent of ancestors(id).slice(0, -1)) expanded.add(parent.id);
  }
  function childrenOf(id) {
    const children = ordered([...records.values()].filter(page => page.parent_id === id));
    const order = knownPage(id)?.childOrder;
    if (!order?.length) return children;
    const ranks = new Map(order.map((child, index) => [child, index]));
    return children.sort((a, b) => (ranks.get(a.id) ?? order.length) - (ranks.get(b.id) ?? order.length));
  }
  const isFullPage = () => shell.classList.contains('is-full-database-page');
  const navigationOpen = () => narrow?.matches ? drawerOpen : isFullPage() ? fullPageOpen : !sidebarClosed;

  function syncNavigation() {
    const open = navigationOpen();
    shell.classList.toggle('is-navigation-open', open);
    sidebar.inert = !open;
    openNavigation.hidden = open;
    for (const control of [openNavigation, closeNavigation]) control.setAttribute('aria-expanded', String(open));
  }

  function setNavigation(open, focus = false) {
    if (narrow?.matches) drawerOpen = open;
    else if (isFullPage()) fullPageOpen = open;
    else {
      sidebarClosed = !open;
      try {win.localStorage.setItem(sidebarKey, open ? 'open' : 'closed');} catch {}
    }
    menus.close(false);
    syncNavigation();
    if (focus) (open ? tree.querySelector('[aria-current="page"]') || closeNavigation : openNavigation).focus({preventScroll: true});
  }

  function shortcuts(event) {
    if (event.defaultPrevented || !visible || modal || databaseMode || beside || doc.querySelector('#sidebar.open')) return;
    if (event.key === 'Escape' && navigationOpen() && (narrow?.matches || isFullPage())) {
      event.preventDefault();
      setNavigation(false, true);
      return;
    }
    if (!(event.metaKey || event.ctrlKey) || event.altKey || event.shiftKey || event.isComposing) return;
    if (event.key === '\\') {
      event.preventDefault();
      setNavigation(!navigationOpen(), true);
    } else if (event.key.toLowerCase() === 'k') {
      event.preventDefault();
      openSearch();
    }
  }

  const placeOf = page => ancestors(page.id).slice(0, -1).map(parent => parent.title).join(' / ');

  function openSearch() {
    const width = Math.min(560, win.innerWidth - 32), left = (win.innerWidth - width) / 2;
    menus.open({left, right: left + width, top: 86, bottom: 86}, {
      label: 'Buscar páginas', find: 'Buscar páginas', width,
      items: ordered(records.values()).map(page => ({
        label: page.title, detail: placeOf(page), mark: pageMark(page),
        run: () => navigate(page.id, {announce: true, focus: true}),
      })),
    });
  }

  /** A blank page right away, as somebody who just wants to write expects. A second try after a lost answer does not make two. */
  async function createBlank(parentId, {alone = false, insert = null} = {}) {
    if (readOnly || creating || destroyed) return;
    creating = true;
    const body = {title: blankTitle, parent_id: parentId, ...(alone && {access: ownAccess})}, same = JSON.stringify(body);
    if (!blankKeys.has(same)) blankKeys.set(same, crypto.randomUUID());
    try {
      const page = (await request(resource, {method: 'POST', body: {...body, idempotency_key: blankKeys.get(same)}}))?.item;
      if (!confirmedPage(page)) throw Error('A resposta não confirmou a criação.');
      blankKeys.delete(same);
      if (destroyed) return;
      mergeRecord(page);
      if (parentId) expanded.add(parentId);
      onChanged();
      // Without the link in its text, the parent still lists the page under it.
      insert?.(page.id);
      if (visible) {
        titleToSelect = page.id;
        navigate(page.id, {announce: true, focus: true});
      } else refreshNavigation();
    } catch (error) {
      if (error?.status) blankKeys.delete(same);
      if (!destroyed) say(message(error, 'Não deu para criar a página. Tente de novo.'));
    } finally {
      creating = false;
    }
  }

  /** Inside the page that is open, the new one also enters the text, as when it is made with "/". */
  function createInside(id) {
    if (current?.form.id !== id || !editor?.openWorkspacePagePickerAtEnd) return void createBlank(id);
    editor.openWorkspacePagePickerAtEnd();
  }

  function renamePage(id) {
    if (current?.form.id === id && titleField) {
      titleField.focus();
      titleField.select();
      return;
    }
    titleToSelect = id;
    navigate(id, {announce: true, focus: true});
  }

  const canNest = page => canEdit(page) && ancestors(page.id).length <= maxParentDepth;

  function pageActions(page, opener) {
    const open = current?.form.id === page.id, editable = canEdit(open ? current.form : page), record = Boolean(page.database_id);
    const at = edited.get(page.id), words = open ? wordsIn(current.form.document) : 0;
    menus.open(opener, {
      label: 'Ações de ' + page.title, find: 'Buscar ações…', width: 257, align: opener.closest('nav') ? 'start' : 'end',
      returnTo: () => tree.querySelector(`[data-workspace-actions="${page.id}"]`),
      items: [
        {label: 'Copiar link', glyph: 'link', run: () => void copyAddress(page.id)},
        ...(editable ? [
          {label: 'Renomear', glyph: 'edit', run: () => renamePage(page.id)},
          ...(canNest(page) ? [{label: 'Nova página dentro', glyph: 'plus', run: () => createInside(page.id)}] : []),
          ...(record ? [] : [{label: 'Mover para', glyph: 'move', run: () => openMove(page, opener)}]),
          ...(open && editor?.openLinkedViewPicker ? [{line: true},
            {label: 'Inserir visualização', glyph: 'table', run: () => editor?.openLinkedViewPicker()}] : []),
        ] : []),
      ],
      foot: [at && 'Última edição: ' + new Date(at).toLocaleString('pt-BR', {dateStyle: 'medium', timeStyle: 'short'}),
        open && words + (words === 1 ? ' palavra' : ' palavras')].filter(Boolean),
    });
  }

  function section(name, pages, {add, hint} = {}) {
    const group = el('section', 'workspace-pages__section'), head = el('div', 'workspace-pages__section-head');
    const open = !closedSections.has(name);
    const toggle = button(name, () => {
      if (open) closedSections.add(name);
      else closedSections.delete(name);
      renderTree();
    }, {className: 'workspace-pages__section-name'});
    toggle.dataset.workspaceSection = name;
    toggle.setAttribute('aria-expanded', String(open));
    head.append(toggle);
    if (add) head.append(button('Nova página em ' + name, add, {glyph: 'plus', iconOnly: true, className: 'workspace-pages__row-button'}));
    group.append(head);
    if (open) group.append(pages.length ? branch(pages) : el('p', 'workspace-pages__tree-message', hint));
    return group;
  }

  function toggleBranch(page) {
    if (expanded.has(page.id)) expanded.delete(page.id);
    else {
      expanded.add(page.id);
      if (!page.childOrder) void request(pagePath(page.id)).then(response => {
        if (destroyed || !confirmedPage(response?.item, page.id)) return;
        mergeRecord(response.item);
        if (expanded.has(page.id)) renderTree();
      }).catch(() => {});
    }
    renderTree();
  }

  function branch(pages, parents = new Set(), depth = 0) {
    const ul = el('ul');
    for (const page of pages) {
      if (parents.has(page.id)) continue;
      const children = childrenOf(page.id).filter(child => child.id !== page.id && !parents.has(child.id));
      const li = el('li'), row = el('div', 'workspace-pages__tree-row'), open = expanded.has(page.id);
      row.style.setProperty('--ws-depth', Math.min(depth, 8));
      row.classList.toggle('has-children', children.length > 0);
      row.classList.toggle('is-current', page.id === selected);
      const expand = button((open ? 'Recolher ' : 'Expandir ') + page.title, () => toggleBranch(page),
        {glyph: 'chevron', iconOnly: true, className: 'workspace-pages__expand'});
      expand.dataset.workspaceExpand = page.id;
      expand.setAttribute('aria-expanded', String(open));
      const more = button('Ações de ' + page.title, () => pageActions(page, more),
        {glyph: 'more', iconOnly: true, className: 'workspace-pages__row-button'});
      more.dataset.workspaceActions = page.id;
      more.setAttribute('aria-haspopup', 'dialog');
      row.append(navButton(page.id, page.title, 'workspace-pages__tree-link'), expand, more);
      if (canNest(page)) row.append(button('Nova página dentro de ' + page.title, () => createInside(page.id),
        {glyph: 'plus', iconOnly: true, className: 'workspace-pages__row-button'}));
      li.append(row);
      if (open) {
        if (children.length) li.append(branch(children, new Set([...parents, page.id]), depth + 1));
        else {
          const none = el('p', 'workspace-pages__tree-none', 'Nenhuma página dentro');
          none.style.setProperty('--ws-depth', Math.min(depth + 1, 8));
          li.append(none);
        }
      }
      ul.append(li);
    }
    return ul;
  }

  function renderTree() {
    const held = tree.contains(doc.activeElement) ? {...doc.activeElement.dataset} : null, top = tree.scrollTop;
    tree.replaceChildren();
    if (!records.size && !indexReady) {
      tree.append(el('p', 'workspace-pages__tree-message', indexLoading ? 'Carregando páginas…' : indexError));
      if (!indexLoading && indexError) tree.append(button('Tentar novamente', refreshIndex, {className: 'workspace-pages__button'}));
      return;
    }
    const roots = childrenOf(null), alone = roots.filter(page => page.private);
    const few = roots.filter(page => page.restricted && !page.private);
    tree.append(section('Empresa', roots.filter(page => !page.restricted),
      {add: !readOnly && (() => void createBlank(null)), hint: 'Nenhuma página ainda.'}));
    if (few.length) tree.append(section('Compartilhadas', few));
    if (alone.length || !readOnly && ownAccess) tree.append(section('Só para você', alone,
      {add: !readOnly && ownAccess && (() => void createBlank(null, {alone: true})), hint: 'Nenhuma página ainda.'}));
    tree.scrollTop = top;
    if (held) {
      const key = Object.keys(held)[0];
      ([...tree.querySelectorAll('button')].find(node => key && node.dataset[key] === held[key]) || closeNavigation).focus({preventScroll: true});
    }
  }

  function renderBases() {
    if (!bases) return;
    const held = bases.contains(doc.activeElement) ? doc.activeElement.dataset.workspaceBase : null;
    const row = (label, key, action) => {
      const node = button(label, action, {glyph: 'table', className: 'workspace-pages__tree-link'});
      node.dataset.workspaceBase = key;
      node.title = label;
      const line = el('div', 'workspace-pages__tree-row');
      line.append(node);
      return line;
    };
    bases.replaceChildren(...(onBackToTasks ? [row('Tarefas', 'tasks', onBackToTasks)] : []),
      ...databases.map(database => row(database.name, database.id, () => openDatabases(database.id))));
    if (held) [...bases.querySelectorAll('button')].find(node => node.dataset.workspaceBase === held)?.focus({preventScroll: true});
  }

  function renderBreadcrumbs() {
    const path = el('ol'), trail = selected ? [] : [el('span', 'workspace-pages__current-crumb', 'Páginas')];
    for (const page of ancestors(selected)) {
      const databaseId = page.database_id;
      if (databaseId) trail.push(button(databaseById(databaseId)?.name || 'Base de dados', () => openDatabases(databaseId)));
      if (page.id !== selected) {
        const crumb = navButton(page.id, page.title);
        if (!iconOf(page.appearance)) crumb.querySelector('.workspace-page-icon').remove();
        trail.push(crumb);
        continue;
      }
      const crumb = el('span', 'workspace-pages__current-crumb'), mark = pageIcon(page.appearance);
      if (mark) crumb.append(mark);
      crumb.append(el('span', '', page.title));
      trail.push(crumb);
    }
    for (const item of trail) {
      const li = el('li');
      if (item.tagName === 'SPAN') {
        item.setAttribute('aria-current', 'page');
        item.title = item.textContent;
      }
      li.append(item);
      path.append(li);
    }
    breadcrumbs.replaceChildren(path);
  }

  function renderSubpages() {
    if (!legacyLinks || !current) return;
    const linked = new Set(Array.from(documentBlocks(current.form.document, 'workspacePageLink'), attrs => attrs?.pageId));
    const children = childrenOf(current.form.id).filter(child => !linked.has(child.id));
    const focused = legacyLinks.contains(doc.activeElement) ? doc.activeElement.dataset.pageId : null;
    legacyLinks.replaceChildren();
    legacyLinks.hidden = !children.length;
    for (const child of children) {
      const li = el('li');
      const link = el('a', 'workspace-page-link', child.title);
      link.prepend(pageMark(child));
      link.href = '#work/pages/' + child.id;
      link.dataset.pageId = child.id;
      link.dataset.workspaceLegacyPageLink = '';
      link.addEventListener('click', event => {
        if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        event.preventDefault();
        navigate(child.id, {announce: true, focus: true});
      });
      li.append(link);
      legacyLinks.append(li);
      if (child.id === focused) link.focus({preventScroll: true});
    }
  }

  function renderIndex() {
    const page = el('section', 'workspace-pages__index');
    const heading = el('h1', '', 'Páginas');
    heading.tabIndex = -1;
    page.append(heading);
    if (!indexReady) {
      const text = el('p', 'workspace-pages__message', indexError || 'Carregando páginas…');
      text.setAttribute('role', indexError ? 'alert' : 'status');
      page.append(text);
      if (indexError) page.append(button('Tentar novamente', refreshIndex, {className: 'workspace-pages__button'}));
    } else if (!childrenOf(null).length) {
      const empty = el('div', 'workspace-pages__empty');
      const mark = el('div', 'workspace-pages__empty-icon');
      mark.innerHTML = icon('document');
      empty.append(mark, el('h2', '', 'Nenhuma página ainda'));
      empty.append(el('p', '', readOnly ? 'As páginas compartilhadas vão aparecer aqui.' : 'Crie uma página para reunir conteúdo, subpáginas e visualizações de tarefas.'));
      if (!readOnly) empty.append(button(blankTitle, () => void createBlank(null), {glyph: 'plus', className: 'workspace-pages__primary'}));
      page.append(empty);
    } else {
      const roots = el('ul', 'workspace-pages__root-links');
      for (const row of childrenOf(null)) {
        const li = el('li'), link = navButton(row.id, row.title, 'workspace-pages__root-link');
        link.insertAdjacentHTML('beforeend', icon('chevron'));
        li.append(link);
        roots.append(li);
      }
      page.append(roots);
    }
    content.replaceChildren(page);
    return heading;
  }

  function refreshNavigation() {
    expandAncestors(selected);
    renderTree();
    renderBreadcrumbs();
    renderSubpages();
    for (const listener of pageListeners) listener();
    const missingParent = ancestors(selected)[0]?.parent_id;
    if (indexReady && missingParent && !knownPage(missingParent) && !loadingParents.has(missingParent)) {
      loadingParents.add(missingParent);
      void request(pagePath(missingParent)).then(async response => {
        if (destroyed || !confirmedPage(response?.item, missingParent)) return;
        mergeRecord(response.item);
        if (response.item.database_id && !databaseById(response.item.database_id)) await loadDatabaseCatalog();
        if (!destroyed) refreshNavigation();
      }).catch(() => {}).finally(() => loadingParents.delete(missingParent));
    }
  }

  async function refreshIndex() {
    if (indexLoading || destroyed) return;
    indexLoading = true;
    indexError = '';
    renderTree();
    if (!selected) renderIndex();
    try {
      const result = await request(resource);
      if (destroyed) return;
      if (!Array.isArray(result?.pages)) throw Error('Não foi possível conferir a lista de páginas.');
      const listed = new Set(result.pages.map(row => row.id));
      for (const [id, row] of records) {
        if (row.restricted && !listed.has(id)) records.delete(id);
      }
      for (const row of result.pages) if (confirmedPage(row)) mergeRecord(row);
      if (current?.form.restricted && !current.form.database_id && !listed.has(current.form.id)) {
        navigate(null, {announce: true, focus: true});
      }
      indexReady = true;
    } catch (error) {
      if (!destroyed) indexError = message(error, 'Não foi possível carregar as páginas.');
    } finally {
      if (!destroyed) {
        indexLoading = false;
        refreshNavigation();
        if (!selected) renderIndex();
      }
    }
  }

  function describeSave(entry, storageError = autosave.storageError) {
    if (destroyed || current !== entry || !statusLine) return;
    let text = {
      saved: editedText(edited.get(entry.form.id)),
      dirty: 'Salvando…',
      saving: 'Salvando…',
      conflict: 'Conflito de versão',
      error: 'Falha ao salvar',
    }[entry.state];
    if (!canEdit(entry.form)) text = 'Somente leitura';
    else if (!entry.form.title.trim() && entry.state === 'dirty') text = 'Informe um título para salvar.';
    else if (entry.state === 'error' && !storageError && !entry.form.restricted) text = 'Rascunho guardado neste navegador';
    // The time since the last edit moves on by itself: only what the person needs to know is announced.
    statusLine.setAttribute('aria-live', entry.state === 'saved' ? 'off' : 'polite');
    if (statusLine.textContent !== text) statusLine.textContent = text;
    statusLine.dataset.state = entry.state;
    recovery.hidden = !['conflict', 'error'].includes(entry.state) && (!storageError || entry.state === 'saved');
    if (recovery.hidden) {
      recovery.replaceChildren();
      return;
    }
    const mode = entry.state + ':' + storageError;
    if (recovery.dataset.mode === mode && recovery.childNodes.length) return;
    recovery.dataset.mode = mode;
    recovery.replaceChildren();
    const storageNotice = 'O navegador não pôde guardar este rascunho. Mantenha a página aberta até salvar.';
    if (entry.state === 'conflict') {
      recovery.append(el('p', '', 'Esta página mudou. Escolha qual versão usar para os campos que você editou.'));
      recovery.append(button('Carregar versão atual', e => void resolveConflict(entry, false, e.currentTarget), {className: 'workspace-pages__button'}));
      recovery.append(button('Salvar minhas alterações', e => void resolveConflict(entry, true, e.currentTarget), {className: 'workspace-pages__button'}));
    } else if (entry.state === 'error') {
      recovery.append(el('p', '', 'Não foi possível salvar esta página.'));
      recovery.append(button('Tentar salvar novamente', () => void save(entry, {retry: true}), {className: 'workspace-pages__button'}));
    }
    if (storageError) recovery.append(el('p', '', storageNotice));
  }

  function acceptSaved(saved) {
    mergeRecord(saved);
    refreshNavigation();
    if (saved.database_id) databaseChanged();
    else onChanged();
  }

  function makeSaveBody(entry) {
    if (!canEdit(entry.form)) return null;
    const patch = pageChanges(entry.form, entry.form._base);
    if (Object.keys(patch).length) return {...patch, expected_revision: entry.form.revision};
    return null;
  }

  function rebase(entry, saved, snapshot) {
    if (saved.database_id) entry.form.relation_titles = saved.relation_titles || {};
    const local = fields(entry.form);
    for (const [key, value] of Object.entries(savedFields(saved))) {
      if (key === 'values') {
        entry.form.values = mergeValues(value, changedValues(local.values, snapshot.values));
      } else if (sameWorkValue(local[key], snapshot[key])) {
        if (key !== 'title' || entry.form.title.trim() !== value) entry.form[key] = value;
      }
    }
    if (entry === current && titleField && doc.activeElement !== titleField) titleField.value = entry.form.title;
    if (entry === current) renderAppearance(entry);
    return true;
  }

  async function resolveConflict(entry, keepDraft, control) {
    if (current !== entry || entry.state !== 'conflict') return;
    const controls = recovery.querySelectorAll('button');
    controls.forEach(node => {node.disabled = true;});
    try {
      const response = await request(pagePath(entry.form.id));
      if (destroyed || entry !== current) return;
      const saved = response?.item;
      if (!confirmedPage(saved, entry.form.id)) throw Error('Não foi possível conferir a versão atual.');
      const patch = keepDraft ? pageChanges(entry.form, entry.form._base) : {};
      if (patch.values) patch.values = mergeValues(saved.values, patch.values);
      Object.assign(entry.form, savedFields(saved), patch, {revision: saved.revision, _base: savedFields(saved)});
      entry.origin = {};
      autosave.resolved(entry);
      acceptSaved(saved);
      renderDocument(entry, true);
      if (keepDraft) await save(entry);
    } catch (error) {
      if (destroyed || entry !== current) return;
      recovery.append(el('p', '', message(error, 'Não foi possível carregar a versão atual.')));
      controls.forEach(node => {node.disabled = false;});
      control.focus();
    }
  }

  async function save(entry, options) {
    if (!entry || !canEdit(entry.form) || destroyed) return false;
    return autosave.flush(entry, options);
  }

  function shutdownEditor() {
    editor?.destroy();
    editorFiles?.dispose();
    editor = editorFiles = null;
    composing = false;
    editorSlot = titleField = descriptionLine = statusLine = recovery = legacyLinks = null;
    coverSlot = iconSlot = controlSlot = article = null;
  }

  function change(entry, patch) {
    if (!canEdit(entry.form) || destroyed || current !== entry) return;
    Object.assign(entry.form, patch);
    autosave.changed(entry);
    if ('document' in patch) renderSubpages();
  }

  function linkedSource(entry) {
    const id = entry.form.id;
    const stillOpen = () => !destroyed && current === entry && selected === id;
    return {
      list: allViews,
      insertLabel: 'Visualização vinculada',
      properties,
      projectName,
      assigneeName,
      openInsert: (insert, options) => openInsertView(entry, insert, options),
      configure: (attrs, apply, view, section) => openViewOptions(entry, attrs, apply, view, section),
      subscribe(callback) {
        databaseListeners.add(callback);
        const unsubscribe = subscribeRows?.(callback);
        return () => {databaseListeners.delete(callback);unsubscribe?.();};
      },
      openDatabase: id => {if (stillOpen()) openDatabases(id);},
      createRecord: !canEdit(entry.form) ? undefined : async view => {
        if (!visible || !stillOpen() || !view?.database_id) return;
        await loadDatabaseCatalog();
        if (!visible || !stillOpen()) return;
        const database = databaseById(view.database_id);
        if (!database) throw Error('Não foi possível encontrar a base desta visualização.');
        getDatabaseManager().createRecord(database, view.config, row => {
          if (visible && stillOpen()) navigate(row.id, {announce: true, focus: true});
        });
      },
      async rows(blockId, {limit = 20, offset = 0, signal} = {}) {
        await Promise.resolve();
        if (!stillOpen() || signal?.aborted) throw new DOMException('A página mudou.', 'AbortError');
        if (!uuid.test(String(blockId)) || !Number.isInteger(limit) || limit < 1 || limit > 50 ||
            !Number.isInteger(offset) || offset < 0 || offset > 100000) {
          throw Error('Não foi possível abrir esta visualização.');
        }
        const view = linkedView(entry.form.document, blockId);
        if (!view) throw Error('Esta visualização foi removida da página.');
        while (!sameWorkValue(view, linkedView(entry.form._base?.document, blockId))) {
          if (!stillOpen() || signal?.aborted) throw new DOMException('A página mudou.', 'AbortError');
          if (!canEdit(entry.form) || composing || !entry.form.title.trim() || !['dirty', 'saving'].includes(entry.state)) {
            throw Error('Salve a página para abrir esta visualização.');
          }
          await save(entry);
          if (!sameWorkValue(view, linkedView(entry.form.document, blockId))) {
            throw new DOMException('A visualização mudou.', 'AbortError');
          }
        }
        if (!stillOpen() || signal?.aborted) throw new DOMException('A página mudou.', 'AbortError');
        try {
          return await request(pagePath(id) + '/blocks/' + encodeURIComponent(blockId) + '/rows?limit=' + limit + '&offset=' + offset, {signal});
        } catch (error) {
          if (error?.status === 401 && stillOpen()) onAuth();
          throw error;
        }
      },
      open: (recordId, view, row) => {
        if (!visible || !stillOpen()) return;
        if (view?.database_id && row) navigate(recordId, {announce: true, focus: true});
        else onOpenTask(recordId);
      },
    };
  }

  function pageLinks(entry) {
    return {
      href: id => uuid.test(id) ? '#work/pages/' + id : '',
      title: id => knownPage(id)?.title,
      icon: id => pageMark(knownPage(id)),
      subscribe(listener) {
        pageListeners.add(listener);
        return () => pageListeners.delete(listener);
      },
      open: (id, block = null) => {
        if (visible && current === entry && uuid.test(id)) navigate(id, {announce: true, focus: true, block});
      },
      create: canHold(entry) ? insert => void createBlank(entry.form.id, {insert}) : undefined,
    };
  }
  const canHold = entry => canEdit(entry.form) && ancestors(entry.form.id).length <= maxParentDepth;

  /** What the blocks of the page that is open need from the pages around it. */
  function blockWays(entry) {
    const {id, database_id: databaseId} = entry.form;
    return {
      menu: menus, say, edited: () => editedText(edited.get(id)), copyBlock: block => void copyAddress(id, block),
      // Every page can have a link to it; blocks only go to a page this person can edit, and not out of a record.
      targets: (forLink = false) => forLink || !databaseId ? ordered(records.values())
        .filter(page => forLink || page.id !== id && canEdit(page))
        .map(page => ({id: page.id, label: page.title, detail: placeOf(page), mark: pageMark(page)})) : [],
      hasBases: () => databaseViews.length > 0,
      createPageFrom: canHold(entry) ? insert => openCreatePage(id, insert) : null,
      makePage: canHold(entry) ? (title, blocks) => makePage(entry, title, blocks) : null,
      transfer: (transfer, documentNow) => transferBlocks(entry, transfer, documentNow),
    };
  }

  async function makePage(entry, title, blocks) {
    const body = {title: title || blankTitle, parent_id: entry.form.id, ...(blocks.length && {document: {type: 'doc', content: blocks}}),
      idempotency_key: crypto.randomUUID()};
    try {
      const page = (await persistently(() => request(resource, {method: 'POST', body})))?.item;
      if (!confirmedPage(page)) throw Error('A resposta não confirmou a criação.');
      if (destroyed) return null;
      mergeRecord(page);
      expanded.add(entry.form.id);
      refreshNavigation();
      onChanged();
      return page.id;
    } catch (error) {
      if (!destroyed) say(message(error, 'Não deu para criar a página. O bloco continua aqui.'));
      return null;
    }
  }

  /** The same request again when there was no answer. Its key makes the server do it only once. */
  async function persistently(send) {
    for (let turn = 1; ; turn++) {
      try {
        return await send();
      } catch (error) {
        if (destroyed || turn === 3 || error?.status && error.status < 500) throw error;
        await new Promise(resolve => win.setTimeout(resolve, 600 * turn));
      }
    }
  }

  /** Blocks go to another page, or come back, in one change of the server: either both pages have it or none does.
   *  True only when it is confirmed, and then the text here can follow. */
  async function transferBlocks(entry, transfer, documentNow) {
    if (destroyed || sending.has(entry) || !canEdit(entry.form)) return false;
    const {id} = entry.form, other = autosave.get(transfer.page_id);
    // What was typed goes first, here and there: the change is made over what is already kept.
    for (const page of [entry, other]) {
      for (let turn = 0; page && autosave.hasPending(page) && turn < 5; turn++) await save(page);
      if (page && autosave.hasPending(page)) {
        say('Espere a página terminar de salvar e tente de novo.');
        return false;
      }
    }
    if (destroyed || current !== entry) return false;
    sending.add(entry);
    try {
      const document = documentNow();
      if (!document) return false;
      const body = {document, transfer, expected_revision: entry.form.revision, idempotency_key: crypto.randomUUID()};
      const saved = (await persistently(() => request(pagePath(id), {method: 'PATCH', body})))?.item;
      if (!confirmedPage(saved, id)) throw Error('A resposta não confirmou a mudança.');
      if (destroyed) return false;
      Object.assign(entry.form, {revision: saved.revision, _base: savedFields(saved), ...(current !== entry && {document})});
      acceptSaved(saved);
      return true;
    } catch (error) {
      if (!destroyed) say(error?.code === 'workspace_access_conflict' ? 'Nem todos que veem a outra página podem abrir o que este bloco mostra.' : error?.status === 409 ? 'Uma das páginas mudou. Confira e tente de novo.' : error?.status === 400 ? 'Este bloco não pode ir para essa página.'
        : message(error, 'Não deu para mover o bloco. Ele continua onde estava.'));
      return false;
    } finally {
      sending.delete(entry);
      // What was typed meanwhile waited for the answer.
      if (!destroyed && entry.state === 'dirty') void save(entry);
    }
  }

  function mountEditor(entry, target) {
    const wait = el('p', 'workspace-pages__message', 'Carregando conteúdo…');
    wait.setAttribute('role', 'status');
    target.replaceChildren(wait);
    Promise.resolve().then(loadEditor).then(({mountTaskEditor}) => {
      if (destroyed || current !== entry || editorSlot !== target) return;
      target.replaceChildren();
      editorFiles = requestFile ? mountWorkspaceFiles({request, requestFile, pageId: entry.form.id}) : null;
      const pageReadOnly = !canEdit(entry.form);
      editor = mountTaskEditor(target, {
        document: entry.form.document, readOnly: pageReadOnly, files: editorFiles,
        fileAttachments: Boolean(editorFiles), workspaceAttachments: true,
        gestures: blockWays(entry), linkedViews: linkedSource(entry),
        workspacePages: pageLinks(entry),
        onChange: document => change(entry, {document}),
      });
      renderSubpages();
      showBlock();
      if (doc.activeElement?.dataset.next === 'text') target.querySelector('[role=textbox]')?.focus();
    }).catch(() => {
      if (destroyed || current !== entry || editorSlot !== target) return;
      const error = el('p', 'workspace-pages__message', 'Não foi possível abrir o editor.');
      error.setAttribute('role', 'alert');
      target.replaceChildren(error, button('Tentar novamente', () => mountEditor(entry, target), {className: 'workspace-pages__button'}));
    });
  }

  function recordProperties(entry) {
    const database = databaseById(entry.form.database_id);
    if (!list(database?.properties).length) return null;
    const properties = el('fieldset', 'workspace-pages__record-properties');
    properties.append(el('legend', '', 'Propriedades'));
    const manager = getDatabaseManager();
    for (const property of database.properties) {
      const value = entry.form.values[property.id];
      const links = property.type === 'relation' ? el('div', 'workspace-pages__relation-links') : null;
      function showLinks(ids, titles) {
        if (!links) return;
        links.replaceChildren();
        for (const id of list(ids)) {
          const link = el('a', '', titles?.[id] || 'Registro vinculado');
          link.href = '#work/pages/' + encodeURIComponent(id);
          links.append(link);
        }
      }
      showLinks(value, entry.form.relation_titles);
      if (!canEdit(entry.form)) {
        const item = el('div', 'workspace-db__field');
        item.append(el('span', '', property.name), links?.childElementCount ? links : el('span', '', manager.formatValue(value, property.type, entry.form.relation_titles) || '—'));
        properties.append(item);
      } else {
        const field = manager.valueControl(property, value, property.name, entry.form.relation_titles);
        const event = ['text', 'number'].includes(property.type) ? 'input' : 'change';
        field.control.addEventListener(event, () => {
          if (!field.control.validity.valid) return;
          if (links) showLinks(field.get(), Object.fromEntries([...field.control.selectedOptions].map(option => [option.value, option.textContent])));
          change(entry, {values: mergeValues(entry.form.values, {[property.id]: field.get()})});
        });
        properties.append(field.row);
        if (links) properties.append(links);
      }
    }
    return properties;
  }

  /** What the page wears. It is saved with the rest of the page, and shows in the sidebar at once. */
  function dress(entry, changes) {
    if (current !== entry || !canEdit(entry.form)) return;
    const next = Object.fromEntries(Object.entries({...entry.form.appearance, ...changes}).filter(([, value]) => value));
    change(entry, {appearance: next});
    const known = records.get(entry.form.id);
    if (known) known.appearance = next;
    renderAppearance(entry);
    refreshNavigation();
  }

  function openIcons(entry, opener) {
    const pick = emoji => dress(entry, {emoji, notion_icon: null});
    menus.open(opener, {
      label: 'Ícone da página', width: 350, returnTo: () => iconSlot?.querySelector('button') || controlSlot?.querySelector('button'),
      items: [
        {columns: 9, grid: pageEmojis.map(emoji => ({label: 'Usar ' + emoji, text: emoji, run: () => pick(emoji)}))},
        {line: true},
        {label: 'Sortear um ícone', glyph: 'smile', run: () => pick(anyOf(pageEmojis))},
        {label: 'Remover ícone', glyph: 'trash', danger: true, run: () => dress(entry, {emoji: null, notion_icon: null})},
      ],
    });
  }

  function openCovers(entry, opener) {
    menus.open(opener, {
      label: 'Capa da página', width: 360, align: 'end', returnTo: () => coverSlot?.querySelector('button'),
      items: [{heading: 'Cores e texturas'}, {columns: 4, grid: coverNames.map(([cover, name]) => (
        {label: 'Capa ' + name, cover, run: () => dress(entry, {cover, notion_cover: null})}))}],
    });
  }

  function renderAppearance(entry) {
    if (!coverSlot || current !== entry) return;
    const {appearance} = entry.form, edit = canEdit(entry.form) && !entry.form.database_id;
    const drawn = JSON.stringify([appearance, edit]);
    if (article.dataset.appearance === drawn) return;
    article.dataset.appearance = drawn;
    const mark = pageIcon(appearance), coverName = coverOf(appearance);
    article.classList.toggle('has-icon', Boolean(mark));
    article.classList.toggle('has-cover', Boolean(coverName));
    iconSlot.replaceChildren();
    if (mark && edit) {
      const change = button('Trocar ícone', () => openIcons(entry, change), {iconOnly: true, className: 'workspace-pages__title-icon'});
      change.setAttribute('aria-haspopup', 'menu');
      change.append(mark);
      iconSlot.append(change);
    } else if (mark) {
      const still = el('span', 'workspace-pages__title-icon');
      still.append(mark);
      iconSlot.append(still);
    }
    coverSlot.hidden = !coverName;
    coverSlot.replaceChildren();
    if (coverName) {
      coverSlot.dataset.cover = coverName;
      if (edit) {
        const tools = el('div'), change = button('Trocar capa', () => openCovers(entry, change));
        change.setAttribute('aria-haspopup', 'menu');
        tools.append(change, button('Remover', () => {
          dress(entry, {cover: null, notion_cover: null});
          controlSlot?.querySelector('button:last-child')?.focus({preventScroll: true});
        }));
        coverSlot.append(tools);
      }
    }
    controlSlot.replaceChildren();
    controlSlot.hidden = !edit;
    if (!edit) return;
    if (!mark) controlSlot.append(button('Adicionar ícone', () => {
      dress(entry, {emoji: anyOf(pageEmojis), notion_icon: null});
      iconSlot?.querySelector('button')?.focus({preventScroll: true});
    }, {glyph: 'smile'}));
    if (!coverName) controlSlot.append(button('Adicionar capa', () => {
      dress(entry, {cover: anyOf(coverNames)[0], notion_cover: null});
      coverSlot?.querySelector('button')?.focus({preventScroll: true});
    }, {glyph: 'image'}));
  }

  function shareControl(entry) {
    const share = el('details', 'workspace-pages__share'), trigger = el('summary');
    trigger.innerHTML = icon('group');
    trigger.append(el('span', '', 'Compartilhar'));
    trigger.setAttribute('aria-label', 'Compartilhar link da página');
    const popover = el('div'), url = el('input'), feedback = el('span'), known = knownPage(entry.form.id);
    const who = el('p');
    who.innerHTML = icon('group');
    who.append(el('span', '', known?.private ? 'Só você' : entry.form.restricted ? 'Algumas pessoas' : 'Todos da empresa'));
    url.readOnly = true;
    url.value = addressOf(entry.form.id);
    url.setAttribute('aria-label', 'Endereço da página');
    feedback.setAttribute('role', 'status');
    const copy = button('Copiar link', async () => {
      if (await copyAddress(entry.form.id)) return;
      url.focus();
      url.select();
      feedback.textContent = 'Use o comando de copiar do navegador.';
    }, {glyph: 'link'});
    share.addEventListener('toggle', () => {feedback.textContent = '';});
    popover.append(el('strong', '', 'Quem pode abrir'), who, url, copy, feedback);
    share.append(trigger, popover);
    return share;
  }

  function showBlock() {
    if (blockToShow && editor && !editor.showBlock(blockToShow)) say('Este bloco não está mais na página.');
    blockToShow = null;
  }

  function renderDocument(entry, focus) {
    shutdownEditor();
    menus.close(false);
    article = el('article', 'workspace-pages__document');
    const page = article, id = entry.form.id, edit = canEdit(entry.form);
    const heading = el('h1');
    heading.tabIndex = -1;
    heading.setAttribute('aria-label', entry.form.title);
    statusLine = el('span', 'workspace-pages__save-status');
    statusLine.setAttribute('role', 'status');
    statusLine.classList.toggle('is-read-only', !edit);
    actions.replaceChildren(statusLine, shareControl(entry),
      button('Copiar link da página', () => void copyAddress(id), {glyph: 'link', iconOnly: true, className: 'workspace-pages__icon-button'}));
    if (!edit) {
      heading.textContent = entry.form.title;
    } else {
      const more = button('Ações da página', () => pageActions(knownPage(id), more),
        {glyph: 'more', iconOnly: true, className: 'workspace-pages__icon-button'});
      more.setAttribute('aria-haspopup', 'dialog');
      actions.append(more);

      titleField = el('textarea', 'workspace-pages__title');
      titleField.rows = 1;
      titleField.maxLength = 160;
      titleField.placeholder = blankTitle;
      titleField.value = entry.form.title;
      titleField.setAttribute('aria-label', 'Título da página');
      titleField.addEventListener('input', () => {
        const title = titleField.value.replace(/[\r\n]+/g, ' ');
        heading.setAttribute('aria-label', title.trim() || blankTitle);
        change(entry, {title});
        // The sidebar and the path follow what is being typed.
        for (const node of [...tree.querySelectorAll(`[data-workspace-page="${id}"] > span:last-child`),
          ...breadcrumbs.querySelectorAll('.workspace-pages__current-crumb > span:last-child')]) node.textContent = title.trim() || blankTitle;
      });
      titleField.addEventListener('blur', () => {if (entry.state === 'dirty' && !composing) void save(entry);});
      titleField.addEventListener('keydown', e => {
        if (e.key !== 'Enter' || e.isComposing) return;
        e.preventDefault();
        const surface = editorSlot?.querySelector('[role=textbox]');
        // The text may still be loading: it takes the cursor as soon as it is there.
        if (surface) surface.focus();
        else titleField.dataset.next = 'text';
      });
      heading.append(titleField);
    }
    page.addEventListener('keydown', e => {
      if (canEdit(entry.form) && !composing && (e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 's') {
        e.preventDefault();
        void save(entry, {retry: true});
      }
    });
    recovery = el('div', 'workspace-pages__recovery');
    recovery.setAttribute('aria-live', 'polite');
    const editorRegion = el('div', 'workspace-pages__editor');
    editorRegion.dataset.workspacePageEditor = '';
    editorSlot = el('div');
    legacyLinks = el('ul', 'workspace-pages__legacy-links');
    legacyLinks.setAttribute('aria-label', 'Subpáginas existentes');
    editorRegion.append(editorSlot, legacyLinks);
    page.addEventListener('compositionstart', () => {composing = true;});
    page.addEventListener('compositionend', () => {composing = false;});
    const head = el('div', 'workspace-pages__head');
    coverSlot = el('div', 'workspace-pages__cover');
    iconSlot = el('div');
    controlSlot = el('div', 'workspace-pages__controls');
    head.append(iconSlot, controlSlot, heading);
    page.append(head);
    if (entry.form.database_source_id) {
      descriptionLine = el('p', 'workspace-pages__database-description', databaseById(entry.form.database_source_id)?.description || '');
      page.append(descriptionLine);
    }
    page.append(recovery);
    const properties = recordProperties(entry);
    if (properties) page.append(properties);
    page.append(editorRegion);
    content.replaceChildren(coverSlot, page);
    renderAppearance(entry);
    renderSubpages();
    describeSave(entry);
    mountEditor(entry, editorSlot);
    const naming = titleToSelect === id;
    titleToSelect = null;
    if (naming && titleField && visible) {
      titleField.focus({preventScroll: true});
      titleField.select();
    } else if (focus && visible) heading.focus({preventScroll: true});
  }

  function entryFor(record) {
    const server = {...savedFields(record), id: record.id, revision: record.revision, database_id: record.database_id, database_source_id: record.database_source_id, relation_titles: record.relation_titles,
      restricted: record.restricted === true, can_edit: record.can_edit};
    const cached = autosave.get(record.id);
    if (!cached) return autosave.attach(record.id, {...server, _base: savedFields(record)});
    if (!autosave.hasPending(cached)) {
      Object.assign(cached.form, server, {_base: savedFields(record)});
    } else if (cached.state === 'dirty' && cached.form.revision !== record.revision && !cached.operation) {
      cached.state = 'conflict';
      autosave.persist();
    }
    if (!record.database_id) cached.form.appearance ??= record.appearance ?? {};
    cached.form.database_source_id = record.database_source_id;
    cached.form.restricted = server.restricted;
    cached.form.can_edit = server.can_edit;
    return cached;
  }

  async function loadPage(id, focus) {
    const ticket = ++activeLoad;
    const loading = el('p', 'workspace-pages__message', 'Carregando página…');
    loading.setAttribute('role', 'status');
    const body = el('div', 'workspace-pages__document');
    body.append(loading);
    content.replaceChildren(body);
    try {
      // The same page may have a draft in the panel beside a conversation, or the other way round.
      await autosave.adopt(id);
      if (destroyed || activeLoad !== ticket) return;
      const response = await request(pagePath(id));
      if (destroyed || activeLoad !== ticket) return;
      const record = response?.item;
      if (!confirmedPage(record, id)) throw Error('Não foi possível conferir a página.');
      const databaseId = record.database_id || record.database_source_id;
      if (databaseId && !databaseById(databaseId)) await loadDatabaseCatalog();
      if (destroyed || activeLoad !== ticket) return;
      current = entryFor(record);
      mergeRecord(record);
      shell.classList.toggle('is-full-database-page', Boolean(record.database_source_id));
      syncNavigation();
      refreshNavigation();
      renderDocument(current, focus);
      if (canEdit(current.form) && current.state === 'dirty') void save(current);
    } catch (error) {
      if (destroyed || activeLoad !== ticket) return;
      const warning = el('p', 'workspace-pages__message', message(error, 'Não foi possível carregar a página.'));
      warning.setAttribute('role', 'alert');
      body.replaceChildren(warning, button('Tentar novamente', () => void loadPage(id, true), {className: 'workspace-pages__button'}));
    }
  }

  /** The page went on in another panel: here it leaves the screen, so that nobody writes over what is newer. */
  function loseDraft(entry) {
    if (destroyed || current !== entry) return;
    lost = true;
    current = null;
    activeLoad++;
    shutdownEditor();
    actions.replaceChildren();
    const notice = el('p', 'workspace-pages__message', 'Esta página foi aberta em outro lugar do painel.');
    notice.setAttribute('role', 'status');
    content.replaceChildren(notice, button('Abrir aqui', reopen, {className: 'workspace-pages__button'}));
  }

  function reopen() {
    lost = false;
    void refreshIndex();
    void loadPage(selected, false);
  }

  function navigate(id, {announce = false, focus = false, block = null} = {}) {
    id = id || null;
    if (destroyed) return;
    closeDatabases();
    if (selected !== id || block) blockToShow = block;
    if (selected === id) {
      if (editor) showBlock();
      return;
    }
    // What a notice offers to undo is of the page being left.
    if (toast.classList.contains('has-action')) toast.classList.remove('is-visible');
    lost = false;
    fullPageOpen = drawerOpen = false;
    shell?.classList.remove('is-full-database-page');
    if (titleToSelect !== id) titleToSelect = null;
    selected = id;
    if (announce) onNavigate(id);
    if (!started) return;
    if (modal && !modal.busy) modal.close();
    menus.close(false);
    syncNavigation();
    const previous = current;
    current = null;
    activeLoad++;
    if (previous?.state === 'dirty' && !composing) void save(previous);
    shutdownEditor();
    actions.replaceChildren();
    refreshNavigation();
    if (id) void loadPage(id, focus);
    else {
      const heading = renderIndex();
      if (focus && visible) heading.focus({preventScroll: true});
    }
  }

  function textField(label, max) {
    const control = el('input');
    control.type = 'text';
    control.maxLength = max;
    control.required = true;
    return field(label, control);
  }
  function field(label, control) {
    const wrapper = el('label', 'workspace-pages__field');
    wrapper.append(el('span', '', label), control);
    return {wrapper, control};
  }
  function selectField(label, choices, value = '') {
    const control = el('select');
    for (const [id, name] of choices) {
      const opt = el('option', '', name);
      opt.value = id;
      control.append(opt);
    }
    control.value = value;
    return field(label, control);
  }

  function openForm(title, submitLabel, submit) {
    if (modal || readOnly || destroyed) return null;
    const opener = doc.activeElement;
    const dialog = el('dialog', 'workspace-pages__dialog');
    dialog.setAttribute('aria-label', title);
    const form = el('form'), content = el('div', 'workspace-pages__form-fields');
    const alert = el('p', 'workspace-pages__form-error');
    alert.setAttribute('role', 'alert');
    let busy = false, closed = false;
    const operationKeys = new Map();
    const close = () => {
      if (closed) return;
      closed = true;
      if (dialog.open) dialog.close?.();
      dialog.remove();
      modal = null;
      if (visible && opener?.isConnected) opener.focus({preventScroll: true});
    };
    const cancel = button('Cancelar', close, {className: 'workspace-pages__button'});
    const submitButton = el('button', 'workspace-pages__primary', submitLabel);
    submitButton.type = 'submit';
    const foot = el('div', 'workspace-pages__form-actions');
    foot.append(cancel, submitButton);
    form.append(el('h2', '', title), content, alert, foot);
    dialog.append(form);
    const handle = {
      dialog, content, submitButton, close, get busy() {return busy;},
      keyFor(values) {
        const signature = JSON.stringify(values);
        if (!operationKeys.has(signature)) operationKeys.set(signature, crypto.randomUUID());
        return operationKeys.get(signature);
      },
      show() {
        shell.append(dialog);
        if (typeof dialog.showModal === 'function') dialog.showModal();
        else dialog.setAttribute('open', '');
        const control = [...content.querySelectorAll('input, select')]
          .find(node => !node.disabled && !node.closest('[hidden]'));
        (control || cancel).focus();
      },
    };
    form.addEventListener('submit', async e => {
      e.preventDefault();
      if (busy || destroyed || submitButton.disabled) return;
      busy = true;
      const controls = [...form.querySelectorAll('select, input, button')].filter(node => !node.disabled);
      controls.forEach(node => {node.disabled = true;});
      alert.textContent = '';
      try {
        await submit(handle);
        close();
      } catch (error) {
        if (!destroyed && !closed) alert.textContent = message(error, 'Não foi possível concluir a alteração.');
      } finally {
        busy = false;
        controls.forEach(node => {node.disabled = false;});
      }
    });
    dialog.addEventListener('cancel', e => {e.preventDefault(); if (!busy) close();});
    dialog.addEventListener('click', e => {if (e.target === dialog && !busy) close();});
    modal = handle;
    return handle;
  }

  function openCreatePage(parentId, insertPage) {
    const title = textField('Título', 160);
    const sourcePage = selected;
    const initialView = selectField('Conteúdo inicial', [['', 'Página em branco']]);
    const showViews = () => {
      for (const database of databases) {
        const group = el('optgroup');
        group.label = database.name;
        for (const view of databaseViews.filter(view => view.database_id === database.id)) {
          const option = el('option', '', view.name);
          option.value = view.id;
          group.append(option);
        }
        if (group.childElementCount) initialView.control.append(group);
      }
      initialView.wrapper.hidden = initialView.control.options.length < 2;
    };
    initialView.control.addEventListener('change', () => {
      const view = databaseViews.find(view => view.id === initialView.control.value);
      if (view && !title.control.value.trim()) title.control.value = databaseById(view.database_id).name;
    });
    const form = openForm(parentId ? 'Nova subpágina' : 'Nova página', 'Criar página', async modal => {
      const titleValue = title.control.value.trim();
      if (!titleValue) throw Error('Informe um título para a página.');
      const body = {title: titleValue, parent_id: parentId};
      if (initialView.control.value) {
        const view = databaseViews.find(view => view.id === initialView.control.value);
        if (!view) throw Error('Escolha uma visualização disponível.');
        body.database_source_id = view.database_id;
        body.document = {type: 'doc', content: [{type: 'linkedWorkView', attrs: {viewId: view.id}}]};
      }
      const response = await request(resource, {method: 'POST', body: {...body, idempotency_key: modal.keyFor(body)}});
      if (destroyed) return;
      const page = response?.item;
      if (!confirmedPage(page)) throw Error('A resposta não confirmou a criação.');
      mergeRecord(page);
      if (parentId) expanded.add(parentId);
      refreshNavigation();
      if (visible && selected === sourcePage) {
        if (insertPage) {
          if (!insertPage(page.id)) throw Error('A subpágina foi criada. Atualize a seleção para inserir o link.');
          modal.close();
          editorSlot?.querySelector('[role=textbox]')?.focus({preventScroll: true});
        } else {
          modal.close();
          navigate(page.id, {announce: true, focus: true});
        }
      } else if (!selected) {
        renderIndex();
      }
    });
    if (!form) return;
    initialView.wrapper.hidden = true;
    if (databases.length) showViews();
    else void loadDatabaseCatalog().then(showViews).catch(() => {});
    form.content.append(title.wrapper, initialView.wrapper);
    if (parentId && knownPage(parentId)) {
      form.content.append(el('p', 'workspace-pages__form-help', 'Dentro de ' + knownPage(parentId).title));
    }
    form.show();
  }

  function openMove(page, opener) {
    const paths = ordered([...records.values(), ...recordPages.values()]).map(row => ancestors(row.id));
    let subtreeDepth = 0;
    const targets = paths.filter(path => {
      const index = path.findIndex(row => row.id === page.id);
      if (index < 0) return true;
      subtreeDepth = Math.max(subtreeDepth, path.length - index - 1);
      return false;
    });
    const parent = (current?.form.id === page.id ? current.form : page).parent_id;
    // What everybody sees does not fit inside what only some people see.
    const fits = path => path.length + subtreeDepth <= maxParentDepth && canEdit(path.at(-1)) && (page.restricted || !path.at(-1).restricted);
    menus.open(opener, {
      label: 'Mover ' + page.title, find: 'Mover para…', width: 320, align: opener?.closest?.('nav') ? 'start' : 'end',
      returnTo: () => tree.querySelector(`[data-workspace-actions="${page.id}"]`),
      items: [
        {label: 'Nível principal', glyph: 'folder', checked: !parent, run: () => void movePage(page, null)},
        ...targets.filter(fits).map(path => ({
          label: path.at(-1).title, detail: path.slice(0, -1).map(row => row.title).join(' / '), mark: pageMark(path.at(-1)),
          checked: path.at(-1).id === parent, run: () => void movePage(page, path.at(-1).id),
        })),
      ],
    });
  }

  async function movePage(page, destination) {
    if (destination === page.parent_id || destroyed) return;
    try {
      if (current?.form.id === page.id) await moveCurrent(current, destination);
      else {
        const pending = autosave.get(page.id);
        if (pending && autosave.hasPending(pending)) throw Error('Esta página ainda está sendo salva. Abra a página e tente de novo.');
        const saved = (await request(pagePath(page.id), {method: 'PATCH',
          body: {parent_id: destination, expected_revision: page.revision, idempotency_key: crypto.randomUUID()}}))?.item;
        if (destroyed) return;
        if (!confirmedPage(saved, page.id)) throw Error('A resposta não confirmou a mudança.');
        mergeRecord(saved);
        onChanged();
      }
      if (destination) expanded.add(destination);
      refreshNavigation();
      say(destination ? 'Movida para ' + knownPage(destination).title : 'Movida para o nível principal');
    } catch (error) {
      if (destroyed) return;
      if (error?.status) void refreshIndex();
      say(error?.status === 409 ? 'A página mudou ou não cabe nesse lugar. Confira a lista e tente de novo.'
        : message(error, 'Não deu para mover a página. Tente de novo.'));
    }
  }

  async function moveCurrent(entry, destination) {
    if (destination === entry.form._base.parent_id && destination === entry.form.parent_id) return;
    if (destination !== entry.form.parent_id) change(entry, {parent_id: destination});
    await save(entry, {retry: true});
    while (entry.form._base.parent_id !== destination && current === entry && !composing &&
        entry.form.title.trim() && ['dirty', 'saving'].includes(entry.state)) {
      await save(entry);
    }
    if (entry.form._base.parent_id === destination) return;
    if (entry.state === 'error' && [400, 403, 404, 422].includes(entry.errorStatus)) {
      entry.form.parent_id = entry.form._base.parent_id;
      autosave.resolved(entry);
      throw Error('Não foi possível mover para esta página. Atualize a lista e escolha outro destino.');
    }
    throw Error('Confira se a página foi salva antes de mover de novo.');
  }

  function fillOptions(control, options, selected = '') {
    control.replaceChildren();
    for (const [id, title] of options) {
      const option = el('option', '', title);
      option.value = id;
      control.append(option);
    }
    if (options.some(([id]) => id === selected)) control.value = selected;
  }

  function openViewOptions(entry, attrs, apply, view, section) {
    if (destroyed || !visible || current !== entry || view?.id !== attrs.viewId || !view.database_id) return;
    const options = getDatabaseManager().viewFields({properties: view.properties}, {
      layout: attrs.config?.layout || view.layout, config: {...view.config, ...attrs.config},
    });
    const form = openForm('Opções da visualização', 'Salvar visualização', async () => {
      if (current !== entry) throw Error('A página mudou.');
      const {layout, config} = options.get();
      if (!apply({...config, layout})) throw Error('Esta visualização mudou na página.');
      await save(entry);
    });
    if (!form) return;
    form.dialog.classList.add('workspace-pages__view-options');
    form.content.append(...options.controls);
    form.show();
    options.focusSection(section);
  }

  function openInsertView(entry, insertView, {databaseId = null} = {}) {
    const layoutNames = new Map(workspaceViewLayouts);
    const source = selectField('Base de dados', [[NO_DATABASE, 'Tarefas']]);
    const existing = selectField('Visualização', []);
    const name = textField('Nome', 160);
    const layout = selectField('Formato', viewLayouts, 'table');
    const project = selectField('Projeto', [['', 'Todos os projetos'], ...list(projects()).map(row => [row.id, row.name])]);
    const group = selectField('Agrupar por', []);
    const date = selectField('Coluna de data', []);
    const end = selectField('Coluna de fim', []);
    const choice = el('div', 'workspace-pages__view-choice');
    const existingFields = el('div', 'workspace-pages__view-fields');
    const createFields = el('div', 'workspace-pages__view-fields');
    const sourceStatus = el('p', 'workspace-pages__form-help');
    sourceStatus.hidden = true;
    const targetEditor = editor;
    const insert = insertView || ((id, config) => targetEditor?.insertLinkedView(id, config));
    let creating = false, form, preferredDatabase = databaseId;
    const available = () => allViews().filter(view => (view.database_id || NO_DATABASE) === source.control.value);
    const update = () => {
      const database = databaseById(source.control.value);
      const layoutId = layout.control.value;
      existingFields.hidden = creating;
      createFields.hidden = !creating;
      existingButton.setAttribute('aria-pressed', String(!creating));
      createButton.setAttribute('aria-pressed', String(creating));
      createButton.hidden = !database && !createLinkedView;
      project.wrapper.hidden = Boolean(database);
      group.wrapper.hidden = !database || layoutId !== 'board';
      date.wrapper.hidden = !database || !['calendar', 'timeline'].includes(layoutId);
      end.wrapper.hidden = !database || layoutId !== 'timeline';
      name.control.required = creating;
      const missingField = !group.wrapper.hidden && !group.control.value || !date.wrapper.hidden && !date.control.value;
      form.submitButton.disabled = creating ? !name.control.value.trim() || missingField : !existing.control.value;
      form.submitButton.textContent = creating ? 'Criar e inserir' : 'Inserir visualização';
    };
    const existingButton = button('Usar existente', () => {creating = false; update();});
    const createButton = button('Criar nova', () => {creating = true; update();});
    function updateSource() {
      const availableViews = available();
      const database = databaseById(source.control.value);
      fillOptions(layout.control, database ? workspaceViewLayouts : viewLayouts, layout.control.value);
      fillOptions(existing.control, [['', availableViews.length ? 'Selecione uma visualização' : 'Nenhuma visualização salva'],
        ...availableViews.map(view => [view.id, view.name + (layoutNames.has(view.layout) ? ' · ' + layoutNames.get(view.layout) : '')])],
      existing.control.value);
      const properties = list(database?.properties);
      const groupColumns = properties.filter(prop => ['select','multi_select','checkbox'].includes(prop.type));
      const dateColumns = properties.filter(prop => prop.type === 'date');
      fillOptions(group.control, [['', 'Escolha uma propriedade'], ...groupColumns.map(prop => [prop.id, prop.name])], group.control.value);
      const dates = [...dateColumns.map(prop => [prop.id, prop.name]), ['created_at', 'Criação'], ['updated_at', 'Última atualização']];
      fillOptions(date.control, dates, date.control.value);
      fillOptions(end.control, [['', 'Sem data de fim'], ...dates], end.control.value);
      const board = layout.control.querySelector('[value=board]');
      board.disabled = Boolean(database && !groupColumns.length);
      if (board.disabled && layout.control.value === 'board') layout.control.value = 'table';
      if (!availableViews.length && (createLinkedView || database)) creating = true;
      update();
    }
    form = openForm('Inserir visualização', 'Inserir visualização', async modal => {
      if (!visible || current !== entry || editor !== targetEditor) throw Error('Abra a página para inserir a visualização.');
      let id = existing.control.value;
      let sourceView = available().find(view => view.id === id);
      if (creating) {
        const nameValue = name.control.value.trim();
        const layoutId = layout.control.value;
        const database = databaseById(source.control.value);
        if (!nameValue) throw Error('Informe um nome para a visualização.');
        if (database) {
          const config = {};
          if (layoutId === 'board') config.group_by = group.control.value;
          if (['calendar', 'timeline'].includes(layoutId)) config.calendar_date_field = date.control.value;
          if (layoutId === 'timeline' && end.control.value) config.timeline_end_field = end.control.value;
          const body = {name: nameValue, layout: layoutId, config};
          sourceView = await saveDatabaseView(database, body, modal.keyFor([database.id, body]));
          id = sourceView.id;
        } else {
          const body = {name: nameValue, layout: layoutId, projectId: project.control.value || null};
          id = (await createLinkedView({...body, idempotencyKey: modal.keyFor(body)}))?.id;
        }
      }
      if (!visible || destroyed || current !== entry || editor !== targetEditor || !id) {
        throw Error('Abra a página para inserir a visualização.');
      }
      const config = sourceView?.database_id ? {...sourceView.config, layout: sourceView.layout} : null;
      if (!insert(id, config)) throw Error('Não foi possível inserir a visualização neste ponto.');
      modal.close();
      editorSlot?.querySelector('[role=textbox]')?.focus({preventScroll: true});
    });
    if (!form) return;
    choice.append(existingButton, createButton);
    existingFields.append(existing.wrapper);
    createFields.append(name.wrapper, layout.wrapper, project.wrapper, group.wrapper, date.wrapper, end.wrapper);
    form.content.append(source.wrapper, sourceStatus, choice, existingFields, createFields);
    for (const control of [existing.control, layout.control, group.control, date.control]) control.addEventListener('change', update);
    source.control.addEventListener('change', () => {
      creating = false;
      preferredDatabase = null;
      updateSource();
    });
    name.control.addEventListener('input', update);
    const displaySources = () => {
      const selectedSource = databaseById(preferredDatabase) ? preferredDatabase : source.control.value;
      fillOptions(source.control, [
        [NO_DATABASE, 'Tarefas'], ...databases.map(database => [database.id, database.name]),
      ], selectedSource);
      if (preferredDatabase && selectedSource === preferredDatabase) preferredDatabase = null;
    };
    displaySources();
    updateSource();
    form.show();
    void loadDatabaseCatalog().then(() => {
      if (modal !== form || destroyed) return;
      displaySources();
      updateSource();
    }).catch(error => {
      if (modal !== form || destroyed) return;
      sourceStatus.hidden = false;
      sourceStatus.textContent = message(error, 'Não foi possível carregar outras bases deste espaço.');
    });
  }

  function guardDrafts(event) {
    if (autosave.entries().some(entry => (entry.form.restricted || autosave.storageError) && autosave.hasPending(entry))) {
      event.preventDefault();
      event.returnValue = '';
    }
  }

  function dismissMenu(event) {
    const menu = actions.querySelector('details[open]');
    if (menu && !menu.contains(event.target)) menu.open = false;
    if (drawerOpen && event.target.closest?.('.workspace-pages__shade')) setNavigation(false, true);
  }

  function start() {
    started = true;
    const {scope = '', actor = ''} = storageScope || {};
    const localStorageScope = [typeof storageScope === 'string' ? storageScope : scope, 'workspace-pages'].join(':');
    autosave = createWorkAutosave({
      scope: !readOnly && (scope || typeof storageScope === 'string' && storageScope) ? localStorageScope : '',
      actor: actor || (typeof storageScope === 'string' ? storageScope : ''),
      storage: {getItem: key => win.localStorage.getItem(key), setItem: (key, value) => win.localStorage.setItem(key, value)},
      request: (path, options) => request(resource + path, options), win, values: fields, makeBody: makeSaveBody,
      persistEntry: entry => !entry.form.restricted, baseFromSaved: savedFields, onRebase: rebase, isDeferred: entry => entry === current && composing || sending.has(entry),
      onSaved: (_entry, saved) => acceptSaved(saved), onConflict: () => {}, onStatus: describeSave, onAuth, onLost: loseDraft,
    });

    shell = el('div', beside ? 'workspace-pages is-beside' : 'workspace-pages');
    sidebar = el('aside', 'workspace-pages__sidebar');
    sidebar.id = 'workspace-pages-navigation-' + crypto.randomUUID();
    sidebar.setAttribute('aria-label', 'Páginas do workspace');
    const inside = el('div', 'workspace-pages__sidebar-body'), head = el('div', 'workspace-pages__sidebar-head');
    closeNavigation = button('Recolher navegação', () => setNavigation(false, true), {glyph: 'sidebar', iconOnly: true, className: 'workspace-pages__icon-button'});
    head.append(el('strong', '', spaceName || 'Páginas'), closeNavigation);
    if (!readOnly) head.append(button(blankTitle, () => void createBlank(null), {glyph: 'edit', iconOnly: true, className: 'workspace-pages__icon-button'}));
    const search = button('Buscar', openSearch, {glyph: 'search', className: 'workspace-pages__search'});
    search.append(el('kbd', '', /Mac|iP/.test(win.navigator.platform) ? '⌘K' : 'Ctrl K'));
    search.setAttribute('aria-label', 'Buscar páginas');
    const scroller = el('div', 'workspace-pages__sidebar-scroll');
    tree = el('nav', 'workspace-pages__tree');
    tree.setAttribute('aria-label', 'Hierarquia de páginas');
    const baseArea = el('nav', 'workspace-pages__tree workspace-pages__section'), baseHead = el('div', 'workspace-pages__section-head');
    baseArea.setAttribute('aria-label', 'Lista de bases');
    databasesLink = button('Bases de dados', () => openDatabases(), {className: 'workspace-pages__section-name'});
    baseHead.append(databasesLink);
    if (!readOnly) baseHead.append(button('Nova página a partir de uma base', () => openCreatePage(null), {glyph: 'plus', iconOnly: true, className: 'workspace-pages__row-button'}));
    bases = el('div');
    baseArea.append(baseHead, bases);
    scroller.append(tree, baseArea);
    inside.append(head, search, scroller);
    sidebar.append(inside);
    pageMain = el('div', 'workspace-pages__main');
    databaseArea = el('section', 'workspace-pages__database-area');
    databaseArea.hidden = true;
    returnToPage = button('Voltar às páginas', () => closeDatabases(true), {className:'workspace-pages__button'});
    databaseMount = el('div');
    databaseArea.append(returnToPage);
    if (!readOnly && migrationScope) {
      addImport('Importar Products', 'products-import', async () => (await import('./workspace-products-import.js')).mountProductsImport);
      addImport('Importar lote do Notion', 'workspace-import', async () => (await import('./workspace-plan-import.js')).mountWorkspacePlanImport);
    }
    databaseArea.append(databaseMount);
    const bar = el('header', 'workspace-pages__toolbar');
    openNavigation = button('Abrir navegação', () => setNavigation(true, true),
      {glyph: 'sidebar', iconOnly: true, className: 'workspace-pages__icon-button workspace-pages__navigation-toggle'});
    for (const control of [openNavigation, closeNavigation]) control.setAttribute('aria-controls', sidebar.id);
    breadcrumbs = el('nav', 'workspace-pages__breadcrumbs');
    breadcrumbs.setAttribute('aria-label', 'Caminho da página');
    actions = el('div', 'workspace-pages__actions');
    actions.addEventListener('keydown', e => {
      const menu = actions.querySelector('details[open]');
      if (e.key === 'Escape' && menu) {
        e.stopPropagation();
        menu.open = false;
        menu.querySelector('summary').focus();
      }
    });
    bar.append(openNavigation, breadcrumbs, actions);
    content = el('div', 'workspace-pages__content');
    pageMain.append(bar, content);
    toast = el('p', 'workspace-pages__toast');
    toast.setAttribute('role', 'status');
    const shade = el('div', 'workspace-pages__shade');
    shell.append(sidebar, shade, pageMain, databaseArea, toast);
    menus = createWorkspaceMenu(shell);
    host.replaceChildren(shell);
    try {sidebarClosed = win.localStorage.getItem(sidebarKey) === 'closed';} catch {}
    narrow = win.matchMedia?.('(max-width: 760px)') || null;
    narrow?.addEventListener?.('change', syncNavigation);
    syncNavigation();
    renderBases();
    doc.addEventListener('pointerdown', dismissMenu);
    doc.addEventListener('keydown', shortcuts);
    doc.addEventListener('visibilitychange', refreshLinkedBases);
    if (!readOnly) win?.addEventListener('beforeunload', guardDrafts);
    refreshNavigation();
    void refreshIndex();
    void loadDatabaseCatalog().catch(() => {});
    if (selected) void loadPage(selected, false);
  }

  host.hidden = true;
  return {
    setVisible(show) {
      if (destroyed) return;
      visible = Boolean(show);
      host.hidden = !visible;
      if (visible && !started) start();
      else if (visible && lost) reopen();
      win.clearInterval(clock);
      if (visible) clock = win.setInterval(() => {if (current?.state === 'saved') describeSave(current);}, 60000);
      else {
        menus?.close(false);
        fullPageOpen = drawerOpen = false;
        if (shell) syncNavigation();
      }
      if (databaseMode) databaseManager?.setVisible(visible);
      if (!visible && modal && !modal.busy) modal.close();
      if (!visible && current?.state === 'dirty' && !composing) void save(current);
    },
    openPage(id, block = null) {
      navigate(id, {block});
    },
    openDatabase(id) {
      openDatabases(id);
    },
    destroy() {
      if (destroyed) return;
      destroyed = true;
      modal?.close();
      shutdownEditor();
      databaseManager?.destroy();
      for (const entry of importPanels.values()) entry.panel?.destroy();
      importPanels.clear();
      databaseListeners.clear();
      pageListeners.clear();
      autosave?.dispose();
      doc.removeEventListener('pointerdown', dismissMenu);
      doc.removeEventListener('keydown', shortcuts);
      narrow?.removeEventListener?.('change', syncNavigation);
      win?.clearInterval(clock);
      win?.clearTimeout(toastTimer);
      menus?.close(false);
      doc.removeEventListener('visibilitychange', refreshLinkedBases);
      win?.removeEventListener('beforeunload', guardDrafts);
      host.replaceChildren();
    },
  };
}
