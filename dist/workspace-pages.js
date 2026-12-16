import {icon} from './ui.js';
import {createWorkAutosave, sameWorkValue} from './work-autosave.js';
import {viewLayouts} from './work-view-config.js';
import {mountWorkspaceDatabases, workspaceViewLayouts} from './workspace-databases.js';
import {mountWorkspaceResize, workspaceLocation, workspaceNavigationPositions, workspaceNavigationPreferences, workspacePageHref} from './workspace-navigation.js';
import {desktopPageCommand, isEditingShortcutTarget} from './desktop-shortcuts.js';

const databaseResource = '/workspace-databases';
const NO_DATABASE = '';

const resource = '/workspace-pages';
const maxParentDepth = 8;
const notionIcon = /^[a-z0-9][a-z0-9_-]{0,79}$/;
const notionCover = /^[a-z0-9][a-z0-9_-]{0,119}\.(?:jpe?g|png|webp|gif|avif)$/i;
const pageEmoji = /^[\p{Emoji}\p{Emoji_Component}‍️]{1,16}$/u;
const pagePath = id => resource + '/' + encodeURIComponent(id);
const uuid = /^[\da-f]{8}-[\da-f]{4}-[1-5][\da-f]{3}-[89ab][\da-f]{3}-[\da-f]{12}$/i;
const list = value => Array.isArray(value) ? value : [];
const titleOrder = new Intl.Collator('pt-BR', {numeric: true, sensitivity: 'base'});
const fields = page => ({
  title: page.title.trim(), document: page.document ?? null,
  ...(page.database_id ? {values: page.values ?? {}} : {parent_id: page.parent_id ?? null}),
});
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

function pageChanges(form, base) {
  const values = fields(form);
  const patch = changesFrom(values, base);
  if (patch.values) patch.values = changedValues(values.values, base.values);
  return patch;
}

export function mountWorkspacePages(host, {
  request, readOnly = false, storageScope = {}, workspaceScope, onOpenTask = () => {}, onNavigate = () => {},
  listViews = () => [], properties = () => [], projectName, assigneeName, projects = () => [],
  createLinkedView, subscribeRows, loadEditor, onBackToTasks, onAuth = () => {},
} = {}) {
  const doc = host.ownerDocument;
  const win = doc.defaultView;
  const records = new Map();
  const recordPages = new Map();
  const loadingParents = new Set();
  const pageListeners = new Set();
  const preferences = workspaceNavigationPreferences(win, storageScope?.scope || storageScope, storageScope?.actor);
  const expanded = new Set(preferences.state.expanded);
  let rootCollectionRevision, navigationEpoch = 0, indexGeneration = 0;
  let started = false, visible = false, destroyed = false, indexReady = false, indexLoading = false;
  let indexError = '', selected = null, current = null, editor = null, modal = null, mobileTreeOpen = false;
  let activeLoad = 0, autosave, composing = false;
  let shell, sidebar, tree, treeToggle, fullNavigationToggle, refresh, breadcrumbs, actions, content;
  let titleField, descriptionLine, editorSlot, insertion, statusLine, recovery, legacyLinks, subpageCreate;
  let copyPageLink;

  let pageMain, databaseArea, databaseMount, databasesLink, databaseTree, databaseBreadcrumb, databaseTreeToggle, returnToPage, databaseManager;
  let mobileBackdrop, treeClose, treeFocus, treeScroll = 0, activeEntry;
  const positions = workspaceNavigationPositions(win, storageScope?.scope || storageScope, storageScope?.actor);
  const databaseScroller = '.workspace-db__scroll, .workspace-db__board, .workspace-timeline__viewport';
  const narrow = win.matchMedia?.('(max-width: 899px)');
  const pageHref = id => workspacePageHref(win, id, workspaceScope);
  let databaseMode = false, catalogLoad = null, databases = [], databaseViews = [], databaseOrigin;
  const databaseListeners = new Set();
  const allViews = () => [
    ...list(listViews()),
    ...databaseViews.map(view => ({
      ...view, label: [databaseById(view.database_id)?.name, view.name].filter(Boolean).join(' · '),
    })),
  ];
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
      const previousDatabases = databases;
      databases = result.databases;
      databaseViews = result.views;
      renderDatabaseTree();
      if (ancestors(selected).some(({database_id: id}) => id &&
          previousDatabases.find(database => database.id === id)?.name !== databaseById(id)?.name)) renderBreadcrumbs();
      if (current?.form.database_source_id && descriptionLine) {
        descriptionLine.textContent = databaseById(current.form.database_source_id)?.description || '';
      }
    })().finally(() => {catalogLoad = null;});
    return catalogLoad;
  }

  function databaseChanged() {
    void loadDatabaseCatalog().catch(() => {});
    for (const listener of databaseListeners) listener();
  }

  function refreshLinkedBases() {
    if (visible && !destroyed && !doc.hidden) databaseChanged();
  }

  function getDatabaseManager() {
    if (!databaseManager) databaseManager = mountWorkspaceDatabases(databaseMount, {
      request, readOnly, onChange: databaseChanged, onAuth,
      onOpenRecord: row => navigate(row.id, {announce: true, focus: true}),
      onSelectDatabase: selectDatabase,
      onRender: restorePosition,
      renderRecordDocument(target, row) {
        let preview, cancelled = false;
        Promise.resolve().then(loadEditor).then(({mountTaskEditor}) => {
          if (!cancelled && !destroyed) preview = mountTaskEditor(target, {
            document: row.document, readOnly: true, fileAttachments: false, blockFirst: true,
          });
        }).catch(() => {
          if (!cancelled) target.textContent = 'Não foi possível abrir o conteúdo do registro.';
        });
        return () => {cancelled = true; preview?.destroy();};
      },
    });
    return databaseManager;
  }

  let selectedDatabase = null, selectedView = null, pendingDatabase;
  function remember(kind, id, viewId) {
    preferences.save({destination: {kind, id, viewId}});
  }

  function scrollSurface(event) {
    if (!activeEntry || !visible || pendingDatabase || content.getAttribute('aria-busy') === 'true' && !databaseMode) return;
    const scroller = event.target;
    const area = databaseMode ? databaseArea : pageMain;
    const key = scroller === area ? 'area' : databaseMode && databaseMount.contains(scroller) && scroller.matches(databaseScroller) ? 'inner' : null;
    if (!key) return;
    const position = positions.get(activeEntry) || {};
    position[key] = [scroller.scrollLeft, scroller.scrollTop];
    positions.set(activeEntry, position);
  }

  function restorePosition() {
    if (pendingDatabase) return;
    const position = positions.get(activeEntry);
    const area = databaseMode ? databaseArea : pageMain;
    if (!area) return;
    if (position?.area) [area.scrollLeft, area.scrollTop] = position.area;
    const inner = databaseMode && databaseMount.querySelector(databaseScroller);
    if (inner && position?.inner) [inner.scrollLeft, inner.scrollTop] = position.inner;
  }

  function selectDatabase(id, database = databaseById(id), viewId = null) {
    if (!databaseMode || (id && !database) || (pendingDatabase && pendingDatabase.id !== id)) return;
    const known = databaseById(id);
    if (database && (!known || known.revision < database.revision)) {
      databases = [...databases.filter(row => row.id !== id), database];
    }
    const changed = selectedDatabase !== id || selectedView !== viewId;
    const destination = pendingDatabase;
    pendingDatabase = null;
    selectedDatabase = id;
    selectedView = viewId;
    databaseBreadcrumb.textContent = database?.name || 'Bases de dados';
    databaseBreadcrumb.title = databaseBreadcrumb.textContent;
    if (id) databasesLink.removeAttribute('aria-current');
    else databasesLink.setAttribute('aria-current', 'page');
    renderDatabaseTree();
    remember('base', id, viewId);
    if (destination?.entry && destination.viewId === viewId) activeEntry = destination.entry;
    else if (changed || destination) activeEntry = onNavigate(id, 'base', {viewId, replace: Boolean(destination?.entry)});
    if (changed || destination) databaseArea.scrollTop = 0;
    restorePosition();
  }

  function renderDatabaseTree() {
    if (!databaseTree) return;
    const scroll = sidebar.scrollTop;
    const focused = doc.activeElement?.dataset.workspaceDatabase;
    databaseTree.replaceChildren();
    for (const database of ordered(databases.map(row => ({...row, title: row.name})))) {
      const item = button(database.name, () => openDatabases(database.id, {focus: true}), {
        glyph: 'table', className: 'workspace-pages__tree-link workspace-pages__base-link',
      });
      item.title = database.name;
      item.dataset.workspaceDatabase = database.id;
      if (databaseMode && database.id === selectedDatabase) item.setAttribute('aria-current', 'page');
      databaseTree.append(item);
      if (focused === database.id && !sidebar.inert) item.focus({preventScroll: true});
    }
    sidebar.scrollTop = scroll;
  }

  function openDatabases(databaseId = null, {focus = false, viewId = null, entry} = {}) {
    if (!visible || destroyed) return;
    if (databaseMode && entry && (entry === pendingDatabase?.entry || entry === activeEntry && databaseId === selectedDatabase && viewId === selectedView)) return;
    navigationEpoch++;
    if (!databaseMode) databaseOrigin = doc.activeElement;
    if (focus && !entry) entry = onNavigate(databaseId, 'base', {viewId});
    pendingDatabase = {id: databaseId, viewId, entry};
    databaseMode = true;
    syncTreeSelection();
    shell.classList.add('is-database-mode');
    const manager = getDatabaseManager();
    pageMain.hidden = true;
    databaseArea.hidden = false;
    databasesLink.setAttribute('aria-current', 'page');
    showMobileTree(false);
    manager.openDatabase(databaseId, {viewId, focus: false});
    manager.setVisible(true);
    if (focus) returnToPage.focus({preventScroll: true});
    if (!databaseId && pendingDatabase) selectDatabase(null);
  }

  function closeDatabases() {
    if (!databaseMode) return;
    databaseMode = false;
    shell.classList.remove('is-database-mode');
    databaseManager?.setVisible(false);
    pendingDatabase = selectedDatabase = selectedView = null;
    databaseArea.hidden = true;
    pageMain.hidden = false;
    databasesLink.removeAttribute('aria-current');
    syncTreeSelection();
    renderDatabaseTree();
  }

  function restoreDestination() {
    const destination = preferences.state.destination;
    if (destination?.kind === 'base') {
      openDatabases(destination.id, {viewId: destination.viewId});
    } else {
      navigate(destination?.id || null, {announce: true, restore: true, recheck: true});
    }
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
  function appearanceImage(path, name, className) {
    const image = el('img', className);
    image.alt = '';
    image.setAttribute('aria-hidden', 'true');
    image.referrerPolicy = 'no-referrer';
    image.decoding = 'async';
    image.src = 'https://www.notion.so/' + path + '/' + encodeURIComponent(name);
    return image;
  }
  function pageIcon(appearance) {
    if (typeof appearance?.emoji === 'string' && pageEmoji.test(appearance.emoji)) {
      const emoji = el('span', 'workspace-page-icon', appearance.emoji);
      emoji.setAttribute('aria-hidden', 'true');
      return emoji;
    }
    if (typeof appearance?.notion_icon !== 'string' || !notionIcon.test(appearance.notion_icon)) return null;
    const image = appearanceImage('icons', appearance.notion_icon + '.svg', 'workspace-page-icon');
    image.addEventListener('error', () => {image.hidden = true;}, {once: true});
    return image;
  }
  function navButton(id, label, glyph, className = '') {
    const image = glyph === 'document' ? pageIcon(knownPage(id)?.appearance) : null;
    const node = button(label, () => navigate(id, {announce: true, focus: true}), {glyph, className});
    if (image) {
      node.classList.add('workspace-pages__with-icon');
      node.prepend(image);
    }
    if (id) node.dataset.workspacePage = id;
    if (selected === id) node.setAttribute('aria-current', 'page');
    node.title = label;
    return node;
  }
  function interceptPageLink(link, id) {
    link.href = pageHref(id);
    if (workspaceScope) link.rel = 'opener';
    link.addEventListener('click', event => {
      if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      navigate(id, {announce: true, focus: true});
    });
  }
  function treeLink(page) {
    const link = el('a', 'workspace-pages__tree-link');
    const image = pageIcon(knownPage(page.id)?.appearance);
    link.innerHTML = icon('document');
    if (image) {
      link.classList.add('workspace-pages__with-icon');
      link.prepend(image);
    }
    link.append(el('span', '', page.title));
    link.dataset.workspacePage = page.id;
    link.title = page.title;
    if (selected === page.id && !databaseMode) link.setAttribute('aria-current', 'page');
    interceptPageLink(link, page.id);
    return link;
  }
  function syncTreeSelection() {
    for (const link of tree.querySelectorAll('[data-workspace-page]')) {
      if (!databaseMode && link.dataset.workspacePage === selected) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    }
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
        collectionRevision: Math.max(page.collection_revision ?? 0, previous?.collectionRevision ?? 0) || undefined,
        childOrder: page.document ? [...new Set([...documentBlocks(page.document, 'workspacePageLink')].map(attrs => attrs.pageId))]
          : previous?.revision === page.revision ? previous.childOrder : undefined,
        appearance: Object.hasOwn(page, 'appearance') ? page.appearance : previous?.appearance});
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
    persistExpansion();
  }
  const persistExpansion = () => preferences.save({expanded: [...expanded]});
  function childrenOf(id) {
    const children = ordered([...records.values()].filter(page => page.parent_id === id));
    const order = knownPage(id)?.childOrder;
    if (!order?.length) return children;
    const ranks = new Map(order.map((child, index) => [child, index]));
    return children.sort((a, b) => (ranks.get(a.id) ?? order.length) - (ranks.get(b.id) ?? order.length));
  }
  function showMobileTree(open) {
    if (open === mobileTreeOpen) return;
    if (!open) treeScroll = sidebar.scrollTop;
    mobileTreeOpen = open;
    sidebar.classList.toggle('is-open', open);
    if (!databaseMode && shell.classList.contains('is-full-database-page')) {
      shell.classList.toggle('is-full-database-navigation-open', open);
    }
    mobileBackdrop.hidden = !open;
    pageMain.inert = databaseArea.inert = open;
    if (open) {
      sidebar.setAttribute('role', 'dialog');
      sidebar.setAttribute('aria-modal', 'true');
      sidebar.scrollTop = treeScroll;
    } else {
      sidebar.removeAttribute('role');
      sidebar.removeAttribute('aria-modal');
    }
    syncTreeToggles();
  }

  function syncTreeToggles() {
    const expanded = narrow?.matches ? mobileTreeOpen : !preferences.state.collapsed;
    for (const toggle of [treeToggle, databaseTreeToggle]) {
      toggle.setAttribute('aria-expanded', String(expanded));
      toggle.title = expanded ? 'Recolher navegação' : 'Abrir navegação';
    }
    if (narrow?.matches) {
      const label = mobileTreeOpen ? 'Recolher navegação' : 'Abrir navegação';
      fullNavigationToggle.setAttribute('aria-expanded', String(mobileTreeOpen));
      fullNavigationToggle.setAttribute('aria-label', label);
      fullNavigationToggle.title = label;
    }
  }

  function activeTreeToggle() {
    if (databaseMode) return databaseTreeToggle;
    return shell.classList.contains('is-full-database-page') ? fullNavigationToggle : treeToggle;
  }

  function focusTree() {
    const previous = treeFocus && [...sidebar.querySelectorAll(`[${treeFocus.name}]`)]
      .find(node => node.getAttribute(treeFocus.name) === treeFocus.value);
    (previous || sidebar.querySelector('.workspace-pages__tree-link[aria-current="page"]') ||
      (narrow?.matches ? treeClose : databasesLink)).focus({preventScroll: true});
  }

  function toggleMobileTree() {
    if (mobileTreeOpen) return dismissMobileTree();
    if (workspaceLocation(win.location.hash) && !win.history.state?.doersWorkspaceDrawer) {
      win.history.pushState({...win.history.state, doersWorkspaceDrawer: true}, '');
    }
    showMobileTree(true);
    focusTree();
  }

  function dismissMobileTree() {
    if (win.history.state?.doersWorkspaceDrawer) win.history.back();
    showMobileTree(false);
    activeTreeToggle().focus({preventScroll: true});
  }

  function reconcileMobileTree({state}) {
    if (!visible || !narrow?.matches || !workspaceLocation(win.location.hash)) return;
    const open = Boolean(state?.doersWorkspaceDrawer);
    if (open === mobileTreeOpen) return;
    showMobileTree(open);
    if (open) focusTree();
    else activeTreeToggle().focus({preventScroll: true});
  }

  function toggleTree() {
    if (narrow?.matches) return toggleMobileTree();
    const collapsed = !preferences.state.collapsed;
    if (collapsed) treeScroll = sidebar.scrollTop;
    preferences.save({collapsed});
    shell.classList.toggle('is-sidebar-collapsed', collapsed);
    syncTreeToggles();
    if (collapsed) activeTreeToggle().focus({preventScroll: true});
    else {
      sidebar.scrollTop = treeScroll;
      focusTree();
    }
  }

  function setFullDatabaseNavigation(open, focus = false) {
    if (!fullNavigationToggle) return;
    const wasOpen = shell.classList.contains('is-full-database-navigation-open');
    if (open === wasOpen) return;
    const label = open ? 'Recolher navegação' : 'Abrir navegação';
    shell.classList.toggle('is-full-database-navigation-open', open);
    fullNavigationToggle.setAttribute('aria-expanded', String(open));
    fullNavigationToggle.setAttribute('aria-label', label);
    fullNavigationToggle.title = label;
    if (focus) {
      if (open) focusTree();
      else fullNavigationToggle.focus({preventScroll: true});
    }
  }

  function handleNavigationKeys(event) {
    if (event.defaultPrevented || !visible || host.closest('[inert]') || modal || composing || event.isComposing ||
        event.keyCode === 229 || doc.querySelector('#sidebar.open, .office-nav-open, dialog[open], .workspace-db__peek[open], .workspace-pages__menu[open], .task-block-menu:not([hidden])')) return;
    if (event.key === 'Escape' && mobileTreeOpen) {
      event.preventDefault();
      dismissMobileTree();
      return;
    }
    if (event.key === 'Escape' && !databaseMode && shell.classList.contains('is-full-database-navigation-open')) {
      event.preventDefault();
      setFullDatabaseNavigation(false, true);
      return;
    }
    if (event.key === 'Tab' && mobileTreeOpen) {
      const controls = [...sidebar.querySelectorAll('button:not(:disabled), a[href]')].filter(node => node.getClientRects().length);
      const active = doc.activeElement;
      if (!sidebar.contains(active) || active === (event.shiftKey ? controls[0] : controls.at(-1))) {
        event.preventDefault();
        (event.shiftKey ? controls.at(-1) : controls[0])?.focus();
      }
      return;
    }
    if (mobileTreeOpen || (!shell.contains(event.target) && event.target !== doc.body) ||
        isEditingShortcutTarget(event.target)) return;
    const mod = /Mac|iPhone|iPad/.test(win.navigator.platform) ? event.metaKey && !event.ctrlKey : event.ctrlKey && !event.metaKey;
    if (!mod || event.altKey) return;
    if (!event.shiftKey && (event.key === '\\' || event.code === 'Backslash')) {
      if (!databaseMode && shell.classList.contains('is-full-database-page') && !narrow?.matches) fullNavigationToggle.click();
      else toggleTree();
    } else if (!event.shiftKey && event.key === '[' && win.__DOERS_DESKTOP__ !== true) win.history.back();
    else if (!event.shiftKey && event.key === ']' && win.__DOERS_DESKTOP__ !== true) win.history.forward();
    else if (event.shiftKey && event.key.toLowerCase() === 'u' && !databaseMode && selected) {
      const page = knownPage(selected);
      if (page?.parent_id && knownPage(page.parent_id)) navigate(page.parent_id, {announce: true, focus: true});
      else if (page?.database_id && databaseById(page.database_id)) openDatabases(page.database_id, {focus: true});
      else return;
    } else return;
    event.preventDefault();
  }

  function handleDesktopPageCommand(event) {
    if (event.defaultPrevented || !visible || host.closest('[inert]') || modal || composing || mobileTreeOpen) return;
    if (event.detail === 'new-page' && !readOnly) openCreatePage(null);
    else if (event.detail === 'copy-page-link' && !databaseMode && copyPageLink) void copyPageLink();
    else return;
    event.preventDefault();
  }

  function renderTree() {
    const oldFocus = tree.contains(doc.activeElement) ? doc.activeElement.dataset : null;
    const scroll = sidebar.scrollTop;
    tree.replaceChildren();
    const recordBranches = [...recordPages.values()].filter(page => childrenOf(page.id).length);
    const roots = ordered([...childrenOf(null), ...recordBranches]);
    if (!roots.length) {
      const text = indexLoading ? 'Carregando páginas…' : indexError || 'Nenhuma página ainda.';
      tree.append(el('p', 'workspace-pages__tree-message', text));
      return;
    }
    function branch(pages, parents = new Set(), depth = 0) {
      const ul = el('ul');
      for (const page of pages) {
        if (parents.has(page.id)) continue;
        const children = childrenOf(page.id).filter(child => child.id !== page.id && !parents.has(child.id));
        const li = el('li'), row = el('div', 'workspace-pages__tree-row');
        row.style.setProperty('--workspace-depth', depth);
        if (children.length) {
          const expand = button(expanded.has(page.id) ? 'Recolher ' + page.title : 'Expandir ' + page.title, () => {
            if (expanded.has(page.id)) expanded.delete(page.id);
            else {
              expanded.add(page.id);
              if (!page.childOrder) void request(pagePath(page.id)).then(response => {
                if (destroyed || !confirmedPage(response?.item, page.id)) return;
                mergeRecord(response.item);
                if (expanded.has(page.id)) renderTree();
              }).catch(() => {});
            }
            persistExpansion();
            renderTree();
          }, {glyph: 'chevron', iconOnly: true, className: 'workspace-pages__expand'});
          expand.dataset.workspaceExpand = page.id;
          expand.setAttribute('aria-description', `${children.length} ${children.length === 1 ? 'subpágina' : 'subpáginas'}`);
          expand.setAttribute('aria-expanded', String(expanded.has(page.id)));
          row.append(expand);
        } else row.append(el('span', 'workspace-pages__indent'));
        row.append(treeLink(page));
        if (children.length && !expanded.has(page.id)) {
          const count = el('span', 'workspace-pages__child-count', String(children.length));
          count.setAttribute('aria-hidden', 'true');
          row.append(count);
        }
        if (!readOnly && depth < maxParentDepth) {
          const create = button('Criar subpágina em ' + page.title, () => openCreatePage(page.id, null, {quick: true}), {
            glyph: 'plus', iconOnly: true, className: 'workspace-pages__icon-button workspace-pages__tree-create',
          });
          create.dataset.workspaceCreate = page.id;
          row.append(create);
        }
        li.append(row);
        if (children.length && expanded.has(page.id)) li.append(branch(children, new Set([...parents, page.id]), depth + 1));
        ul.append(li);
      }
      return ul;
    }
    tree.append(branch(roots));
    if (oldFocus) {
      const match = [...tree.querySelectorAll('button, a')].find(node => ['workspaceExpand', 'workspacePage', 'workspaceCreate']
        .some(key => oldFocus[key] && node.dataset[key] === oldFocus[key]));
      (match || treeToggle).focus({preventScroll: true});
    }
    sidebar.scrollTop = scroll;
  }

  function renderBreadcrumbs() {
    const path = el('ol');
    const fullDatabase = shell.classList.contains('is-full-database-page');
    const trail = fullDatabase ? [] : [navButton(null, 'Páginas')];
    for (const page of ancestors(selected)) {
      const databaseId = page.database_id;
      if (databaseId) trail.push(button(databaseById(databaseId)?.name || 'Base de dados', () => openDatabases(databaseId)));
      const crumb = page.id === selected ? el('span', 'workspace-pages__current-crumb', page.title) : navButton(page.id, page.title);
      const image = fullDatabase && pageIcon(page.appearance);
      if (image) crumb.prepend(image);
      trail.push(crumb);
    }
    for (const item of trail) {
      const li = el('li');
      if (path.childElementCount) {
        if (fullDatabase) {
          const slash = el('span', 'workspace-pages__crumb-separator', '/');
          slash.setAttribute('aria-hidden', 'true');
          li.append(slash);
        } else li.insertAdjacentHTML('beforeend', icon('chevron'));
      }
      if (item.tagName === 'SPAN') {
        item.setAttribute('aria-current', 'page');
        item.title = item.textContent;
      }
      li.append(item);
      path.append(li);
    }
    breadcrumbs.setAttribute('aria-description', trail.map(item => item.textContent).join(' / '));
    breadcrumbs.replaceChildren(path);
  }

  function renderSubpages() {
    if (!legacyLinks || !current) return;
    const linked = new Set(Array.from(documentBlocks(current.form.document, 'workspacePageLink'), attrs => attrs?.pageId));
    const children = childrenOf(current.form.id).filter(child => !linked.has(child.id));
    if (subpageCreate) {
      const atLimit = ancestors(current.form.id).length > maxParentDepth;
      subpageCreate.disabled = !editor || atLimit;
      subpageCreate.title = atLimit ? 'Limite de níveis atingido' : '';
    }
    const focused = legacyLinks.contains(doc.activeElement) ? doc.activeElement.dataset.pageId : null;
    legacyLinks.replaceChildren();
    legacyLinks.hidden = !children.length;
    for (const child of children) {
      const li = el('li');
      const link = el('a', 'workspace-page-link', child.title);
      const image = pageIcon(child.appearance);
      if (image) link.prepend(image);
      link.dataset.pageId = child.id;
      link.dataset.workspaceLegacyPageLink = '';
      interceptPageLink(link, child.id);
      li.append(link);
      legacyLinks.append(li);
      if (child.id === focused) link.focus({preventScroll: true});
    }
  }

  function renderIndex() {
    content.setAttribute('aria-busy', String(indexLoading));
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
      if (!readOnly) empty.append(button('Nova página', () => openCreatePage(null), {glyph: 'plus', className: 'workspace-pages__primary'}));
      page.append(empty);
    } else {
      const roots = el('ul', 'workspace-pages__root-links');
      for (const row of childrenOf(null)) {
        const li = el('li'), link = navButton(row.id, row.title, 'document', 'workspace-pages__root-link');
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
    const generation = indexGeneration;
    indexLoading = true;
    indexError = '';
    refresh.disabled = true;
    renderTree();
    if (!selected) renderIndex();
    try {
      const result = await request(resource);
      if (destroyed) return;
      if (!Array.isArray(result?.pages)) throw Error('Não foi possível conferir a lista de páginas.');
      if (generation !== indexGeneration) return;
      rootCollectionRevision = result.root_collection_revision;
      const available = new Set(result.pages.map(row => row?.id));
      for (const id of records.keys()) if (!available.has(id)) records.delete(id);
      for (const row of result.pages) if (confirmedPage(row)) mergeRecord(row);
      const recordParents = list(result.record_parents).filter(row => confirmedPage(row) && row.database_id);
      const availableParents = new Set(recordParents.map(row => row.id));
      for (const id of recordPages.keys()) {
        if (id !== selected && !availableParents.has(id)) recordPages.delete(id);
      }
      for (const row of recordParents) mergeRecord(row);
      indexReady = true;
    } catch (error) {
      if (!destroyed) indexError = message(error, 'Não foi possível carregar as páginas.');
    } finally {
      if (!destroyed) {
        indexLoading = false;
        refresh.disabled = false;
        refresh.title = indexError || 'Atualizar páginas';
        refreshNavigation();
        if (!selected) renderIndex();
      }
    }
  }

  function describeSave(entry, storageError = autosave.storageError) {
    if (destroyed || current !== entry || !statusLine) return;
    let text = {
      saved: 'Salvo',
      dirty: 'Alterações pendentes',
      saving: 'Salvando…',
      conflict: 'Conflito de versão',
      error: 'Falha ao salvar',
    }[entry.state];
    if (readOnly) text = 'Somente leitura';
    else if (!entry.form.title.trim() && entry.state === 'dirty') text = 'Informe um título para salvar.';
    else if (entry.state === 'error' && !storageError) text = 'Rascunho guardado neste navegador';
    if (statusLine.textContent !== text) {
      statusLine.textContent = text;
      statusLine.title = text;
    }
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
  }

  function makeSaveBody(entry) {
    const patch = pageChanges(entry.form, entry.form._base);
    if (Object.keys(patch).length) return {...patch, expected_revision: entry.form.revision};
    return null;
  }

  function rebase(entry, saved, snapshot) {
    if (saved.database_id) entry.form.relation_titles = saved.relation_titles || {};
    const local = fields(entry.form);
    for (const [key, value] of Object.entries(fields(saved))) {
      if (key === 'values') {
        entry.form.values = mergeValues(value, changedValues(local.values, snapshot.values));
      } else if (sameWorkValue(local[key], snapshot[key])) {
        if (key !== 'title' || entry.form.title.trim() !== value) entry.form[key] = value;
      }
    }
    if (entry === current && titleField && doc.activeElement !== titleField) titleField.value = entry.form.title;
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
      Object.assign(entry.form, fields(saved), patch, {revision: saved.revision, _base: fields(saved)});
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
    if (readOnly || destroyed || !entry) return false;
    return autosave.flush(entry, options);
  }

  function shutdownEditor() {
    editor?.destroy();
    editor = null;
    composing = false;
    editorSlot = titleField = descriptionLine = insertion = statusLine = recovery = legacyLinks = subpageCreate = null;
    copyPageLink = null;
  }

  function change(entry, patch) {
    if (readOnly || destroyed || current !== entry) return;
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
      createRecord: readOnly ? undefined : async view => {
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
          if (readOnly || composing || !entry.form.title.trim() || !['dirty', 'saving'].includes(entry.state)) {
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
      href: pageHref,
      title: id => knownPage(id)?.title,
      icon: id => pageIcon(knownPage(id)?.appearance),
      subscribe(listener) {
        pageListeners.add(listener);
        return () => pageListeners.delete(listener);
      },
      open: id => {
        if (visible && current === entry && uuid.test(id)) navigate(id, {announce: true, focus: true});
      },
      create: ancestors(entry.form.id).length > maxParentDepth ? undefined
        : insert => openCreatePage(entry.form.id, insert),
    };
  }

  function mountEditor(entry, target) {
    const wait = el('p', 'workspace-pages__message', 'Carregando conteúdo…');
    wait.setAttribute('role', 'status');
    target.replaceChildren(wait);
    Promise.resolve().then(loadEditor).then(({mountTaskEditor}) => {
      if (destroyed || current !== entry || editorSlot !== target) return;
      target.replaceChildren();
      editor = mountTaskEditor(target, {
        document: entry.form.document, readOnly, fileAttachments: false, blockFirst: true, linkedViews: linkedSource(entry),
        workspacePages: pageLinks(entry),
        onChange: document => change(entry, {document}),
      });
      if (insertion) insertion.disabled = !editor?.openLinkedViewPicker && !editor?.insertLinkedView;
      renderSubpages();
      if (!databaseMode) restorePosition();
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
          interceptPageLink(link, id);
          links.append(link);
        }
      }
      showLinks(value, entry.form.relation_titles);
      if (readOnly) {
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

  function renderDocument(entry, focus) {
    shutdownEditor();
    const article = el('article', 'workspace-pages__document');
    const heading = el('h1');
    heading.tabIndex = -1;
    heading.setAttribute('aria-label', entry.form.title);
    statusLine = el('span', 'workspace-pages__save-status');
    statusLine.setAttribute('role', 'status');
    statusLine.classList.toggle('is-read-only', readOnly);
    actions.replaceChildren(statusLine);
    {
      const linkAction = el('details', 'workspace-pages__menu workspace-pages__page-link');
      const trigger = el('summary');
      trigger.innerHTML = icon('group');
      trigger.append(el('span', '', 'Compartilhar'));
      trigger.setAttribute('aria-label', 'Compartilhar link da página');
      trigger.title = 'Compartilhar link da página';
      const popover = el('div');
      const url = el('textarea');
      url.rows = 4;
      url.readOnly = true;
      url.value = new URL(pageHref(entry.form.id), win.location.href).href;
      url.setAttribute('aria-label', 'Endereço da página');
      const shortcutFeedback = el('span', 'sr-only');
      shortcutFeedback.setAttribute('role', 'status');
      copyPageLink = async () => {
        try {
          await doc.defaultView.navigator.clipboard.writeText(url.value);
          (linkAction.open ? feedback : shortcutFeedback).textContent = 'Link copiado';
        } catch {
          if (!linkAction.isConnected) return;
          linkAction.open = true;
          url.focus();
          url.select();
          feedback.textContent = 'Use o comando de copiar do navegador.';
        }
      };
      const copy = button('Copiar link', copyPageLink, {glyph: 'link'});
      const feedback = el('span');
      feedback.setAttribute('role', 'status');
      linkAction.addEventListener('toggle', () => {
        if (!linkAction.open) feedback.textContent = '';
      });
      linkAction.addEventListener('keydown', event => {
        if (event.key === 'Escape') {linkAction.open = false; trigger.focus();}
      });
      popover.append(url, copy, feedback);
      linkAction.append(trigger, popover);
      actions.append(linkAction, shortcutFeedback);
    }
    const menu = el('details', 'workspace-pages__menu');
    const summary = el('summary');
    summary.innerHTML = icon('more');
    summary.setAttribute('aria-label', 'Ações da página');
    summary.title = 'Ações da página';
    const menuBody = el('div');
    const newTab = el('a');
    newTab.href = pageHref(entry.form.id);
    newTab.target = '_blank';
    newTab.rel = workspaceScope ? 'opener' : 'noopener';
    newTab.innerHTML = icon('expand');
    newTab.append(el('span', '', 'Abrir em nova aba'));
    newTab.addEventListener('click', () => {
      menu.open = false;
      summary.focus({preventScroll: true});
    });
    menuBody.append(newTab);
    menu.append(summary, menuBody);
    actions.append(menu);
    if (readOnly) heading.textContent = entry.form.title;
    else {
      const action = (label, glyph, handler) => button(label, () => {
        menu.open = false;
        summary.focus({preventScroll: true});
        handler();
      }, {glyph});
      insertion = action('Inserir visualização', 'table', () => {
        if (editor?.openLinkedViewPicker) editor.openLinkedViewPicker();
        else openInsertView(entry);
      });
      insertion.disabled = true;
      subpageCreate = action('Nova subpágina', 'plus', () => {
        if (editor?.openWorkspacePagePicker) editor.openWorkspacePagePicker();
        else if (editor) openCreatePage(entry.form.id);
      });
      subpageCreate.disabled = true;
      menuBody.append(insertion, subpageCreate, action('Renomear página', 'edit', () => {titleField.focus(); titleField.select();}));
      if (!entry.form.database_id) menuBody.append(action('Mover página', 'folder', () => openMovePage(entry)));
      titleField = el('textarea', 'workspace-pages__title');
      titleField.rows = 1;
      titleField.maxLength = 160;
      titleField.placeholder = 'Sem título';
      titleField.value = entry.form.title;
      titleField.setAttribute('aria-label', 'Título da página');
      titleField.addEventListener('input', () => {
        const title = titleField.value.replace(/[\r\n]+/g, ' ');
        heading.setAttribute('aria-label', title.trim() || 'Sem título');
        change(entry, {title});
      });
      titleField.addEventListener('blur', () => {if (entry.state === 'dirty' && !composing) void save(entry);});
      titleField.addEventListener('keydown', e => {
        if (e.key !== 'Enter' || e.isComposing) return;
        e.preventDefault();
        const surface = editorSlot?.querySelector('[role=textbox]');
        if (surface) surface.focus();
      });
      heading.append(titleField);
    }
    article.addEventListener('keydown', e => {
      if (!readOnly && !composing && (e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 's') {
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
    article.addEventListener('compositionstart', () => {composing = true;});
    article.addEventListener('compositionend', () => {composing = false;});
    const appearance = knownPage(entry.form.id)?.appearance;
    const titleIcon = pageIcon(appearance);
    if (titleIcon) {
      titleIcon.classList.add('workspace-pages__title-icon');
      article.append(titleIcon);
    }
    article.append(heading);
    if (entry.form.database_source_id) {
      descriptionLine = el('p', 'workspace-pages__database-description', databaseById(entry.form.database_source_id)?.description || '');
      article.append(descriptionLine);
    }
    article.append(recovery);
    const properties = recordProperties(entry);
    if (properties) article.append(properties);
    article.append(editorRegion);
    const coverName = appearance?.notion_cover;
    if (typeof coverName === 'string' && notionCover.test(coverName)) {
      const cover = appearanceImage('images/page-cover', coverName, 'workspace-pages__cover');
      article.classList.add('has-cover');
      cover.addEventListener('error', () => {
        cover.remove();
        article.classList.remove('has-cover');
      }, {once: true});
      content.replaceChildren(cover, article);
    } else {
      content.replaceChildren(article);
    }
    renderSubpages();
    describeSave(entry);
    mountEditor(entry, editorSlot);
    if (focus && visible) {
      if (focus === 'title' && !readOnly) {
        titleField.focus({preventScroll: true});
        titleField.select();
      } else heading.focus({preventScroll: true});
    }
  }

  function entryFor(record) {
    const server = {...fields(record), id: record.id, revision: record.revision, database_id: record.database_id, database_source_id: record.database_source_id, relation_titles: record.relation_titles};
    const cached = autosave.get(record.id);
    if (!cached || readOnly) return autosave.attach(record.id, {...server, _base: fields(record)});
    if (!autosave.hasPending(cached)) {
      Object.assign(cached.form, server, {_base: fields(record)});
    } else if (cached.state === 'dirty' && cached.form.revision !== record.revision && !cached.operation) {
      cached.state = 'conflict';
      autosave.persist();
    }
    cached.form.database_source_id = record.database_source_id;
    return cached;
  }

  async function loadPage(id, focus, restore = false) {
    const ticket = ++activeLoad;
    content.setAttribute('aria-busy', 'true');
    const loading = el('p', 'workspace-pages__message', 'Carregando página…');
    loading.setAttribute('role', 'status');
    const body = el('div', 'workspace-pages__document');
    body.append(loading);
    content.replaceChildren(body);
    try {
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
      if (!databaseMode) {
        remember('page', id);
        if (restore && !activeEntry) activeEntry = onNavigate(id);
      }
      refreshNavigation();
      renderDocument(current, focus);
      if (!databaseMode) restorePosition();
      if (!readOnly && current.state === 'dirty') void save(current);
    } catch (error) {
      if (destroyed || activeLoad !== ticket) return;
      if (restore && [403, 404].includes(error?.status)) {
        if (!databaseMode) navigate(null, {announce: true, replace: true});
        return;
      }
      const warning = el('p', 'workspace-pages__message', message(error, 'Não foi possível carregar a página.'));
      warning.setAttribute('role', 'alert');
      body.replaceChildren(warning, button('Tentar novamente', () => void loadPage(id, true, restore), {className: 'workspace-pages__button'}));
    } finally {
      if (!destroyed && activeLoad === ticket) content.setAttribute('aria-busy', 'false');
    }
  }

  function navigate(id, {announce = false, focus = false, restore = false, recheck = false, replace = false, entry} = {}) {
    id = id || null;
    if (destroyed) return;
    const wasDatabase = databaseMode;
    recheck ||= Boolean(wasDatabase && entry && entry !== activeEntry);
    if (wasDatabase || selected !== id || (id && (!current || recheck))) navigationEpoch++;
    closeDatabases();
    if (entry) activeEntry = entry;
    else if (announce && (!restore || !id)) {
      activeEntry = replace ? onNavigate(id, 'page', {replace: true}) : onNavigate(id);
    } else if (restore) activeEntry = null;
    if (selected === id && (!id || (current && !recheck))) {
      if (wasDatabase || announce || restore) {
        remember('page', id);
        if (!activeEntry && restore && id) activeEntry = onNavigate(id);
      }
      if (focus) {
        if (mobileTreeOpen) showMobileTree(false);
        content.querySelector('h1')?.focus({preventScroll: true});
      }
      restorePosition();
      return;
    }
    setFullDatabaseNavigation(false);
    shell.classList.remove('is-full-database-page');
    selected = id;
    if (!started) return;
    if (modal && !modal.busy) modal.close();
    const previous = current;
    current = null;
    activeLoad++;
    if (previous?.state === 'dirty' && !composing) void save(previous);
    shutdownEditor();
    actions.replaceChildren();
    if (mobileTreeOpen) showMobileTree(false);
    pageMain.scrollTop = 0;
    if (id) expandAncestors(id);
    refreshNavigation();
    if (id) void loadPage(id, focus, restore);
    else {
      remember('page', null);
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
      dialog, content, submitButton, close, submit: submitForm, get busy() {return busy;},
      keyFor(values) {
        const signature = JSON.stringify(values);
        if (!operationKeys.has(signature)) operationKeys.set(signature, crypto.randomUUID());
        return operationKeys.get(signature);
      },
      show() {
        host.append(dialog);
        if (typeof dialog.showModal === 'function') dialog.showModal();
        else dialog.setAttribute('open', '');
        const control = [...content.querySelectorAll('input, select')]
          .find(node => !node.disabled && !node.closest('[hidden]'));
        (control || cancel).focus();
      },
    };
    async function submitForm(showOnFailure) {
      if (busy || destroyed || submitButton.disabled) return;
      busy = true;
      if (showOnFailure) opener?.setAttribute('aria-busy', 'true');
      const controls = [...form.querySelectorAll('select, input, button')].filter(node => !node.disabled);
      controls.forEach(node => {node.disabled = true;});
      alert.textContent = '';
      try {
        await submit(handle);
        close();
      } catch (error) {
        if (destroyed || closed) return;
        alert.textContent = message(error, 'Não foi possível concluir a alteração.');
        if (showOnFailure) {
          if (showOnFailure()) handle.show();
          else close();
        }
      } finally {
        busy = false;
        controls.forEach(node => {node.disabled = false;});
        if (showOnFailure) {
          opener?.removeAttribute('aria-busy');
          if (dialog.open) content.querySelector('input')?.focus();
        }
      }
    }
    form.addEventListener('submit', e => {
      e.preventDefault();
      void submitForm();
    });
    dialog.addEventListener('cancel', e => {e.preventDefault(); if (!busy) close();});
    dialog.addEventListener('click', e => {if (e.target === dialog && !busy) close();});
    modal = handle;
    return handle;
  }

  function openCreatePage(parentId, insertPage, {quick = false} = {}) {
    const title = textField('Título', 160);
    if (quick) title.control.value = 'Sem título';
    const sourcePage = selected;
    const sourceNavigation = navigationEpoch;
    let expectedRevision = parentId ? knownPage(parentId)?.collectionRevision : rootCollectionRevision;
    const fetchRevision = async () => {
      const fresh = await request(parentId ? pagePath(parentId) : resource);
      return parentId ? fresh?.item?.collection_revision ?? fresh?.collection_revision : fresh?.root_collection_revision;
    };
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
      if (!Number.isInteger(expectedRevision)) expectedRevision = await fetchRevision();
      if (Number.isInteger(expectedRevision)) body.expected_revision = expectedRevision;
      if (initialView.control.value) {
        const view = databaseViews.find(view => view.id === initialView.control.value);
        if (!view) throw Error('Escolha uma visualização disponível.');
        body.database_source_id = view.database_id;
        body.document = {type: 'doc', content: [{type: 'linkedWorkView', attrs: {viewId: view.id}}]};
      }
      let response;
      try {
        response = await request(resource, {method: 'POST', body: {...body, idempotency_key: modal.keyFor(body)}});
      } catch (error) {
        if (error?.code !== 'workspace_page_collection_conflict') throw error;
        expectedRevision = await fetchRevision();
        void refreshIndex();
        throw Error('A lista de páginas mudou. Confira o título e tente criar novamente.');
      }
      if (destroyed) return;
      const page = response?.item;
      if (!confirmedPage(page)) throw Error('A resposta não confirmou a criação.');
      indexGeneration++;
      mergeRecord(page);
      if (Number.isInteger(response.collection_revision)) {
        if (parentId && knownPage(parentId)) knownPage(parentId).collectionRevision = response.collection_revision;
        if (!parentId) rootCollectionRevision = response.collection_revision;
      }
      if (parentId) {
        expanded.add(parentId);
        persistExpansion();
      }
      refreshNavigation();
      if (visible && selected === sourcePage && navigationEpoch === sourceNavigation) {
        if (insertPage) {
          if (!insertPage(page.id)) throw Error('A subpágina foi criada. Atualize a seleção para inserir o link.');
          modal.close();
          editorSlot?.querySelector('[role=textbox]')?.focus({preventScroll: true});
        } else {
          modal.close();
          navigate(page.id, {announce: true, focus: 'title'});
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
    if (quick) void form.submit(() => visible && navigationEpoch === sourceNavigation);
    else form.show();
  }

  function openMovePage(entry) {
    const paths = ordered([...records.values(), ...recordPages.values()]).map(page => ancestors(page.id));
    let subtreeDepth = 0;
    const targets = paths.filter(path => {
      const index = path.findIndex(page => page.id === entry.form.id);
      if (index < 0) return true;
      subtreeDepth = Math.max(subtreeDepth, path.length - index - 1);
      return false;
    });
    const candidates = targets
      .filter(path => path.length + subtreeDepth <= maxParentDepth)
      .map(path => [path.at(-1).id, path.map(page => page.title).join(' / ')]);
    const parent = selectField('Mover para', [['', 'Nível principal'], ...candidates], entry.form.parent_id || '');
    const form = openForm('Mover página', 'Mover página', async () => {
      const destination = parent.control.value || null;
      if (destination === entry.form._base.parent_id && destination === entry.form.parent_id) return;
      if (current !== entry) throw Error('A página mudou.');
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
      throw Error('Confira o estado de salvamento da página antes de tentar mover novamente.');
    });
    if (!form) return;
    form.content.append(parent.wrapper);
    form.show();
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
    if (autosave.storageError && autosave.hasPendingDrafts()) {
      event.preventDefault();
      event.returnValue = '';
    }
  }

  function dismissMenu(event) {
    for (const menu of actions.querySelectorAll('details[open]')) {
      if (!menu.contains(event.target)) menu.open = false;
    }
  }

  function resetMobileTree() {
    if (mobileTreeOpen) dismissMobileTree();
    if (shell.classList.contains('is-full-database-navigation-open')) setFullDatabaseNavigation(false, true);
    syncTreeToggles();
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
      baseFromSaved: fields, onRebase: rebase, isDeferred: entry => entry === current && composing,
      onSaved: (_entry, saved) => acceptSaved(saved), onConflict: () => {}, onStatus: describeSave, onAuth,
    });

    shell = el('div', 'workspace-pages');
    shell.classList.toggle('is-sidebar-collapsed', preferences.state.collapsed);
    sidebar = el('aside', 'workspace-pages__sidebar');
    sidebar.id = 'workspace-pages-navigation-' + crypto.randomUUID();
    sidebar.setAttribute('aria-label', 'Navegação do espaço de trabalho');
    const head = el('div', 'workspace-pages__sidebar-head');
    refresh = button('Atualizar páginas', refreshIndex, {glyph: 'refresh', iconOnly: true, className: 'workspace-pages__icon-button'});
    refresh.dataset.workspaceControl = 'refresh';
    treeClose = button('Fechar navegação', dismissMobileTree, {glyph: 'close', iconOnly: true, className: 'workspace-pages__icon-button workspace-pages__tree-close'});
    head.append(el('strong', 'workspace-pages__sidebar-label', 'Espaço de trabalho'), treeClose, refresh);
    if (!readOnly) {
      const create = button('Nova página', () => openCreatePage(null), {glyph: 'plus', iconOnly: true, className: 'workspace-pages__icon-button'});
      create.dataset.workspaceControl = 'new';
      head.append(create);
    }
    tree = el('nav', 'workspace-pages__tree');
    tree.setAttribute('aria-label', 'Hierarquia de páginas');
    databasesLink = button('Bases de dados', () => openDatabases(null, {focus: true}), {glyph:'table',className:'workspace-pages__databases'});
    databasesLink.dataset.workspaceControl = 'bases';
    databaseTree = el('div', 'workspace-pages__base-tree');
    databaseTree.setAttribute('role', 'group');
    databaseTree.setAttribute('aria-label', 'Bases disponíveis');
    sidebar.append(head);
    if (onBackToTasks) {
      const tasks = button('Tarefas', onBackToTasks, {glyph: 'table', className: 'workspace-pages__databases'});
      tasks.dataset.workspaceControl = 'tasks';
      sidebar.append(tasks);
    }
    sidebar.append(el('h2', 'workspace-pages__section-label', 'Páginas'), tree, databasesLink, databaseTree);
    sidebar.addEventListener('focusin', event => {
      const names = ['data-workspace-expand', 'data-workspace-page', 'data-workspace-create', 'data-workspace-database', 'data-workspace-control'];
      const name = names.find(key => event.target.hasAttribute(key));
      if (name) treeFocus = {name, value: event.target.getAttribute(name)};
    });
    pageMain = el('div', 'workspace-pages__main');
    databaseArea = el('section', 'workspace-pages__database-area');
    databaseArea.hidden = true;
    const back = () => {
      const focusTarget = databaseOrigin;
      navigate(selected, {announce: true});
      const target = focusTarget?.isConnected && !focusTarget.closest('[hidden]')
        ? focusTarget : content.querySelector('h1') || treeToggle;
      target.focus({preventScroll: true});
    };
    returnToPage = button('Voltar às páginas', back, {glyph:'document', className:'workspace-pages__button'});
    databaseMount = el('div');
    const makeTreeToggle = () => {
      const toggle = button('Navegação do espaço', toggleTree, {
        glyph: 'menu', iconOnly: true, className: 'workspace-pages__icon-button workspace-pages__tree-toggle',
      });
      toggle.setAttribute('aria-expanded', 'false');
      toggle.setAttribute('aria-controls', sidebar.id);
      return toggle;
    };
    treeToggle = makeTreeToggle();
    databaseTreeToggle = makeTreeToggle();
    databaseBreadcrumb = el('span', 'workspace-pages__current-crumb', 'Bases de dados');
    const databaseBar = el('header', 'workspace-pages__toolbar workspace-pages__database-toolbar');
    databaseBar.append(databaseTreeToggle, databaseBreadcrumb, returnToPage);
    databaseArea.append(databaseBar, databaseMount);
    const bar = el('header', 'workspace-pages__toolbar');
    fullNavigationToggle = button('Abrir navegação', () => {
      if (narrow?.matches) toggleMobileTree();
      else setFullDatabaseNavigation(!shell.classList.contains('is-full-database-navigation-open'), true);
    }, {glyph: 'menu', iconOnly: true, className: 'workspace-pages__icon-button workspace-pages__navigation-toggle'});
    fullNavigationToggle.setAttribute('aria-expanded', 'false');
    fullNavigationToggle.setAttribute('aria-controls', [sidebar.id, doc.getElementById('sidebar')?.id].filter(Boolean).join(' '));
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
    bar.append(treeToggle, fullNavigationToggle, breadcrumbs, actions);
    content = el('div', 'workspace-pages__content');
    pageMain.append(bar, content);
    mobileBackdrop = el('div', 'workspace-pages__navigation-backdrop');
    mobileBackdrop.hidden = true;
    mobileBackdrop.addEventListener('click', dismissMobileTree);
    shell.append(sidebar, mountWorkspaceResize(shell, sidebar, preferences), pageMain, databaseArea, mobileBackdrop);
    syncTreeToggles();
    shell.addEventListener('scroll', scrollSurface, true);
    host.replaceChildren(shell);
    doc.addEventListener('pointerdown', dismissMenu);
    doc.addEventListener('keydown', handleNavigationKeys);
    doc.addEventListener(desktopPageCommand, handleDesktopPageCommand);
    win.addEventListener('popstate', reconcileMobileTree);
    win.addEventListener('pagehide', positions.persist);
    doc.addEventListener('visibilitychange', refreshLinkedBases);
    narrow?.addEventListener('change', resetMobileTree);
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
      if (!visible && started) {
        setFullDatabaseNavigation(false);
        showMobileTree(false);
      }
      if (databaseMode) databaseManager?.setVisible(visible);
      if (!visible && modal && !modal.busy) modal.close();
      if (!visible && current?.state === 'dirty' && !composing) void save(current);
    },
    openPage(id, options) {
      navigate(id, options);
      if (options?.entry) reconcileMobileTree(win.history);
    },
    openDatabases(id, options) {
      openDatabases(id, options);
      if (options?.entry) reconcileMobileTree(win.history);
    },
    restoreDestination,
    destroy() {
      if (destroyed) return;
      destroyed = true;
      modal?.close();
      shutdownEditor();
      databaseManager?.destroy();
      databaseListeners.clear();
      pageListeners.clear();
      autosave?.dispose();
      doc.removeEventListener('pointerdown', dismissMenu);
      doc.removeEventListener('keydown', handleNavigationKeys);
      doc.removeEventListener(desktopPageCommand, handleDesktopPageCommand);
      win.removeEventListener('popstate', reconcileMobileTree);
      win.removeEventListener('pagehide', positions.persist);
      positions.persist();
      doc.removeEventListener('visibilitychange', refreshLinkedBases);
      narrow?.removeEventListener('change', resetMobileTree);
      win?.removeEventListener('beforeunload', guardDrafts);
      host.replaceChildren();
    },
  };
}
