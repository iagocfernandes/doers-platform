import {icon} from './ui.js';
import {createWorkAutosave, sameWorkValue} from './work-autosave.js';
import {mountWorkspaceFiles} from './work-task-files.js';
import {viewLayouts} from './work-view-config.js';
import {dressed, iconOf} from './workspace-appearance.js';
import {arranged, asRecord, baseLayouts, blankRecord, createBaseView} from './workspace-base-view.js';
import {createBaseTools} from './workspace-base-tools.js';
import {mountWorkspaceDatabases} from './workspace-databases.js';
import {createPageHead} from './workspace-head.js';
import {createImageStore, fitImage, pickImage} from './workspace-images.js';
import {createWorkspaceMenu} from './workspace-menu.js';
import {drawIcon} from './workspace-icons.js';
import {openWorkspaceSearch} from './workspace-search.js';
import {openShare} from './workspace-share.js';
import {createWorkspaceSidebar} from './workspace-sidebar.js';
import {openTrash} from './workspace-trash.js';
import {createValues, typeGlyph} from './workspace-values.js';

const databaseResource = '/workspace-databases';
const NO_DATABASE = '';

const resource = '/workspace-pages';
const maxParentDepth = 8;
const blankTitle = 'Nova página';
const sidebarKey = 'doers.work.sidebar';
const lastPlace = 1e9;
const pagePath = id => resource + '/' + encodeURIComponent(id);
const uuid = /^[\da-f]{8}-[\da-f]{4}-[1-5][\da-f]{3}-[89ab][\da-f]{3}-[\da-f]{12}$/i;
const list = value => Array.isArray(value) ? value : [];
const titleOrder = new Intl.Collator('pt-BR', {numeric: true, sensitivity: 'base'});
// A draft from before icons and covers could be chosen has no appearance: it never takes away the one the page has.
const fields = page => ({
  title: page.title.trim(), document: page.document ?? null,
  ...(page.database_id ? {values: page.values ?? {}} : {parent_id: page.parent_id ?? null}),
  ...(page.appearance && {appearance: page.appearance}),
});
const savedFields = page => fields({...page, appearance: page.appearance ?? {}});
const changesFrom = (values, base) => Object.fromEntries(Object.entries(values).filter(([key, value]) => !sameWorkValue(value, base?.[key])));
const confirmedPage = (page, id = page?.id) => Boolean(id && page?.id === id && typeof page.title === 'string' && Number.isInteger(page.revision));
// What a link says about a page that does not open.
const outOfReach = {trashed: ['Na lixeira', 'trash'], restricted: ['Página restrita', 'lock'], missing: ['Página não encontrada', 'document']};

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

/** Icons being saved for pages that are not open: opening one of them waits, so it is never read as it was before. */
const dressing = new Map();

export function mountWorkspacePages(host, options = {}) {
  const {
  request, requestFile, readOnly = false, migrationScope = null, storageScope = {}, onOpenTask = () => {}, onNavigate = () => {},
  listViews = () => [], properties = () => [], projectName, assigneeName, projects = () => [],
  createLinkedView, subscribeRows, loadEditor, onAuth = () => {}, people = () => [], onNavigationChange = () => {},
  // Beside a conversation only the open item shows; whoever mounted it draws the header and the way back.
  beside = false, onChanged = () => {}, spaceName = '',
  } = options;
  const doc = host.ownerDocument;
  const win = doc.defaultView;
  const records = new Map(), recordPages = new Map();
  // Where each page is among the others, and the pages this screen only knows by name.
  const places = new Map(), named = new Map(), asked = new Set();
  const loadingParents = new Set();
  const pageListeners = new Set();
  let started = false, visible = false, destroyed = false, indexReady = false, indexLoading = false, indexAgain = false;
  let indexError = '', selected = null, current = null, editor = null, editorFiles = null, modal = null;
  let activeLoad = 0, autosave, composing = false, lost = false, merges = 0;
  let shell, sidebar, openNavigation, breadcrumbs, pageTools, baseTools, content, toast, menus, head, article;
  // What fills the screen beside the navigation: a page, the bases or, in a surface of their own, the tasks.
  let area = 'page', openBase = null, homeId = null, wantsHome = false, makingHome = false, homeError = '';
  let favorites = [], recents = [], recentKey = '';
  // The sidebar has three ways of being: the one the person left, a drawer on a phone, and out of the way of a full-page database.
  let sidebarClosed = false, drawerOpen = false, fullPageOpen = false, narrow = null, clock = 0, toastTimer = 0, revealed = null;
  let creating = false, titleToSelect = null, blockToShow = null;
  const sending = new WeakSet();
  const blankKeys = new Map(), edited = new Map();
  let values, propertyRows = [], peek = null;
  let titleField, descriptionLine, editorSlot, statusLine, recovery, legacyLinks;

  let databaseArea, databaseMount, databaseManager, catalogLoad = null, databases = [], databaseViews = [];
  let catalogReady = false;
  const importPanels = new Map();
  const databaseListeners = new Set();
  const images = createImageStore({requestFile, win});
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
      sidebar?.render();
      catalogReady = true;
      if (area === 'databases') {
        showBase();
        databaseManager?.refresh({records: false});
      }
      if (current?.form.database_source_id && descriptionLine) {
        descriptionLine.textContent = databaseById(current.form.database_source_id)?.description || '';
      }
    })().finally(() => {catalogLoad = null;});
    return catalogLoad;
  }

  /** Something of a base changed. Everything on the screen that shows it reads it again, except where the change was made. */
  function basesChanged(event = {}) {
    // Who made the change here already has it in the catalogue.
    if (!event.from || event.from === peek) void loadDatabaseCatalog().catch(() => {});
    for (const listener of databaseListeners) listener(event);
    if (area === 'databases' && !databaseManager?.owns(event.from)) databaseManager?.refresh();
    if (event.from !== peek) peek?.refresh(event.id);
    onChanged(event.saved);
  }
  const databaseChanged = () => basesChanged();

  function refreshLinkedBases() {
    if (!visible || destroyed || doc.hidden) return;
    databaseChanged();
    void refreshIndex();
  }

  async function toggleImport({trigger, area: panelArea, mount, panel}) {
    if (readOnly || !migrationScope || destroyed || !visible || trigger.disabled) return;
    panelArea.hidden = !panelArea.hidden;
    trigger.setAttribute('aria-expanded', String(!panelArea.hidden));
    if (panelArea.hidden || panel) return;
    trigger.disabled = true;
    try {
      const mountPanel = await mount();
      if (!destroyed) importPanels.get(trigger).panel = mountPanel(panelArea, {
        request, scope: migrationScope, onAuth,
        onImported() {
          if (destroyed) return;
          databaseChanged();
          void refreshIndex();
        },
      });
    } catch {
      panelArea.textContent = 'Não foi possível carregar a importação. Feche e abra novamente para tentar.';
    } finally {
      if (!destroyed) trigger.disabled = false;
    }
  }

  function addImport(label, suffix, mount) {
    const panelArea = el('section', 'workspace-pages__import');
    panelArea.id = `workspace-${suffix}-${crypto.randomUUID()}`;
    panelArea.hidden = true;
    const trigger = button(label, () => void toggleImport(importPanels.get(trigger)), {className:'workspace-pages__button'});
    trigger.setAttribute('aria-controls', panelArea.id);
    trigger.setAttribute('aria-expanded', 'false');
    importPanels.set(trigger, {trigger, area: panelArea, mount, panel: null});
    databaseArea.append(trigger, panelArea);
  }

  function getDatabaseManager() {
    if (!databaseManager) databaseManager = mountWorkspaceDatabases(databaseMount, {ctx: bases, beside, onOpenDatabase: id => openDatabases(id, {announce: true})});
    return databaseManager;
  }

  const keepIn = (items, item) => items.some(each => each.id === item.id) ? items.map(each => each.id === item.id ? {...each, ...item} : each) : [...items, item];
  /** What everything that shows a base has in common, in a page, in its own screen or beside. */
  const bases = {
    host, el, button, get menus() {return menus;}, images, request, readOnly, canEdit, say, message, persistently, mark: page => pageMark(page),
    ready: () => catalogReady, loadCatalog: loadDatabaseCatalog,
    databases: () => databases, database: databaseById, view: id => databaseViews.find(view => view.id === id), viewsOf: id => databaseViews.filter(view => view.database_id === id),
    keepDatabase: item => {databases = keepIn(databases, item);}, keepView: item => {databaseViews = keepIn(databaseViews, item);},
    createView: (database, body) => saveDatabaseView(database, body, crypto.randomUUID()),
    recordPath: row => databasePath(row.database_id) + '/records/' + encodeURIComponent(row.id),
    /** Every record of a base, in the order of one of its views. */
    async records(id, viewId = null) {
      const rows = new Map();
      for (let offset = 0; ;) {
        const result = await persistently(() => request(databasePath(id) + '/records?limit=100&offset=' + offset + (viewId ? '&view_id=' + encodeURIComponent(viewId) : '')));
        if (!Array.isArray(result?.rows)) throw Error('Não deu para conferir os registros.');
        for (const row of result.rows) rows.set(row.id, {...row, database_id: id});
        if (!result.has_more || !(result.next_offset > offset)) return [...rows.values()];
        offset = result.next_offset;
      }
    },
    /** The names a relation may point to. The search of the menu asks for them at each letter. */
    recordsOf(id) {
      const known = recordNames.get(id);
      if (known && Date.now() - known.at < 15000) return known.rows;
      const rows = bases.records(id);
      recordNames.set(id, {rows, at: Date.now()});
      rows.catch(() => recordNames.delete(id));
      return rows;
    },
    async createRecord(database, values) {
      const body = {title: blankRecord, values, idempotency_key: crypto.randomUUID()};
      const row = (await persistently(() => request(databasePath(database.id) + '/records', {method: 'POST', body})))?.item;
      if (!row?.id) throw Error('A resposta não confirmou o registro.');
      recordNames.delete(database.id);
      return {...row, database_id: database.id};
    },
    /** A change of a base, made over its latest version. With `strict`, what goes wrong is told by who asked. */
    async saveDatabase(database, make, {strict = false} = {}) {
      try {
        for (let turn = 0; ; turn++) {
          const latest = databaseById(database.id) || database, body = {...make(latest), expected_revision: latest.revision, idempotency_key: crypto.randomUUID()};
          try {
            const saved = (await persistently(() => request(databasePath(database.id), {method: 'PATCH', body})))?.item;
            if (!saved?.id) throw Error('A resposta não confirmou a mudança.');
            bases.keepDatabase(saved);
            if (destroyed) return saved;
            sidebar?.render();
            basesChanged();
            return saved;
          } catch (error) {
            if (error?.code !== 'work_revision_conflict' || turn) throw error;
            await loadDatabaseCatalog();
          }
        }
      } catch (error) {
        if (strict) throw error;
        if (!destroyed) say(error?.code === 'workspace_database_schema_conflict' ? 'Há registros que usam a forma antiga desta propriedade.' : message(error, 'Não deu para mudar a base. Tente de novo.'));
        return null;
      }
    },
    open: (row, options) => openRecord(row, options),
    menu: (row, opener) => itemActions({kind: 'record', id: row.id, title: row.title, appearance: row.appearance, database_id: row.database_id, can_edit: row.can_edit}, opener),
    discard: item => void discard(item), changed: event => basesChanged(event),
  };
  const recordNames = new Map();

  /** A base inside the text of a page: its records and the panels of its view. */
  function linkedBase(slot, {configure, scope, reload, editable, filterButton}) {
    let state = null;
    const tools = createBaseTools(bases, {now: () => ({database: body.state?.database || state.database, view: state.view}), configure, filterButton});
    const body = createBaseView(slot, bases, {configure, scope, reload, editable, ask: tools.ask});
    return {
      ...tools, create: () => body.create(), destroy: () => body.destroy(), owns: from => from === body,
      /** With `arrange`, the rules are applied here while the server does not answer. */
      show({view, rows, more, arrange = false}) {
        const database = databaseById(view.database_id) || {id: view.database_id, name: view.name, properties: list(view.properties), field_labels: view.field_labels, can_edit: false};
        state = {database, view};
        const known = rows.map(row => ({...asRecord(row), database_id: view.database_id}));
        body.show({database, view, rows: arrange ? arranged(known, view.config) : known, more});
      },
    };
  }

  /** A record opens at the side of what is being seen. On a phone, and inside a conversation, it takes the whole place. */
  function openRecord(row, {name = false} = {}) {
    if (!row?.id) return;
    if (beside || narrow?.matches) {
      if (name) titleToSelect = row.id;
      navigate(row.id, {announce: true, focus: true});
      return;
    }
    peek ||= createPeek();
    peek.open(row.id, {name});
  }

  function createPeek() {
    const node = el('aside', 'workspace-peek'), bar = el('header', 'workspace-peek__bar'), slot = el('div', 'workspace-peek__body');
    let id = null, inner = null, opener = null;
    const grow = button('Abrir em página inteira', () => {
      const here = id;
      close(false);
      navigate(here, {announce: true, focus: true});
    }, {glyph: 'expand', iconOnly: true, className: 'workspace-pages__icon-button'});
    node.setAttribute('aria-label', 'Registro aberto ao lado');
    node.hidden = true;
    bar.append(button('Fechar', () => close(), {glyph: 'close', iconOnly: true, className: 'workspace-pages__icon-button'}), grow);
    node.append(bar, slot);
    shell.append(node);
    node.addEventListener('keydown', event => {
      if (event.key !== 'Escape' || event.defaultPrevented || event.target.closest('[contenteditable=true], input, textarea, select, dialog, [popover]')) return;
      event.preventDefault();
      close();
    });
    function close(focus = true) {
      if (!id) return;
      const last = id;
      id = null;
      inner?.setVisible(false);
      inner?.show({kind: 'home'});
      node.classList.remove('is-open');
      node.hidden = true;
      if (focus) (opener?.isConnected ? opener : shell.querySelector(`[data-record-open="${last}"], [data-cell="${last}:title"]`))?.focus({preventScroll: true});
    }
    const panel = {
      get id() {return id;}, close,
      open(next, {name}) {
        if (!id) opener = doc.activeElement;
        id = next;
        inner ||= mountWorkspacePages(slot, {...options, beside: true, onOpenTask,
          onNavigate(place) {
            if (place.kind === 'database') {
              close(false);
              openDatabases(place.id, {announce: true});
            } else if (place.kind === 'page') id = place.id;
            else close();
          },
          onChanged(saved) {
            // What was saved beside is newer than what this screen knows of it.
            if (saved) mergeRecord(saved);
            basesChanged({from: panel});
            void refreshIndex();
          }});
        node.hidden = false;
        win.requestAnimationFrame(() => node.classList.toggle('is-open', Boolean(id)));
        inner.setVisible(true);
        inner.show({kind: 'page', id, select: name});
        if (!name) node.querySelector('button').focus({preventScroll: true});
      },
      refresh(changed) {if (id && (!changed || changed === id)) inner.refresh();},
      dress: (target, changes) => id === target && inner.dress(target, changes),
      setVisible: show => {if (id) inner.setVisible(show);},
      destroy() {
        inner?.destroy();
        node.remove();
      },
    };
    return panel;
  }

  /** The page that is open, read again when it changed elsewhere and nothing here waits to be saved. */
  async function rereadOpen() {
    const entry = current;
    if (!entry || entry.state !== 'saved') return;
    try {
      const record = (await request(pagePath(entry.form.id)))?.item;
      if (destroyed || current !== entry || entry.state !== 'saved' || !confirmedPage(record, entry.form.id) || record.revision <= entry.form.revision) return;
      const before = fields(entry.form), text = !sameWorkValue(before.document, record.document ?? null);
      entryFor(record);
      mergeRecord(record);
      if (text) renderDocument(entry, false);
      else {
        if (titleField && doc.activeElement !== titleField) titleField.value = record.title;
        head.render(entry);
        propertyRows.forEach(row => row.draw());
        describeSave(entry);
      }
      refreshNavigation();
    } catch {}
  }

  /** The list of bases, or one of them, with the same navigation and the same path at the top as the pages. */
  function openDatabases(databaseId = null, {announce = false} = {}) {
    if (destroyed) return;
    const moved = area !== 'databases' || openBase !== databaseId;
    wantsHome = false;
    openBase = databaseId;
    if (moved) peek?.close(false);
    setArea('databases');
    if (databaseId) {
      visit('database', databaseId);
    }
    if (announce && moved) onNavigate(databaseId ? {kind: 'database', id: databaseId} : {kind: 'databases'});
    if (!started || !moved) return;
    const manager = getDatabaseManager();
    manager.setVisible(visible);
    void manager.openDatabase(databaseId);
    showBase();
  }

  /** The name of the open base and what can be done with it, at the top. */
  function showBase() {
    const base = openBase && databaseById(openBase);
    importPanels.forEach(({trigger, area: panelArea}) => {
      trigger.hidden = Boolean(openBase);
      if (openBase) panelArea.hidden = true;
    });
    baseTools.replaceChildren(...(base ? itemTools({kind: 'database', id: base.id, title: base.name}, canEdit(base)) : []));
    renderBreadcrumbs();
  }

  function setArea(next) {
    const before = area;
    area = next;
    if (!shell) return;
    if (before === 'page' && next !== 'page' && current?.state === 'dirty' && !composing) void save(current);
    shell.classList.toggle('is-tasks-mode', next === 'tasks');
    shell.classList.toggle('is-database-mode', next === 'databases');
    content.hidden = pageTools.hidden = next !== 'page';
    databaseArea.hidden = baseTools.hidden = next !== 'databases';
    if (next !== 'databases') databaseManager?.setVisible(false);
    menus.close(false);
    peek?.close(false);
    drawerOpen = false;
    syncNavigation();
    if (before === next) return;
    renderBreadcrumbs();
    sidebar?.render();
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

  function el(tag, className = '', text = '') {
    const node = doc.createElement(tag);
    node.className = className;
    node.textContent = text;
    return node;
  }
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
  function glyphMark(name) {
    const mark = el('span', 'workspace-page-icon');
    mark.setAttribute('aria-hidden', 'true');
    mark.innerHTML = icon(name);
    return mark;
  }
  function pageIcon(page) {
    const known = iconOf(page?.appearance);
    if (!known) return null;
    const mark = known.tone && !known.icon ? glyphMark('document') : el('span', 'workspace-page-icon', known.emoji || '');
    mark.setAttribute('aria-hidden', 'true');
    if (known.file) mark.append(images.draw(doc, page.id, known.file, {soon: true}));
    if (known.icon) drawIcon(mark, known.icon, icon('document'));
    if (known.tone) mark.dataset.tone = known.tone;
    return mark;
  }
  const pageMark = page => pageIcon(page) || glyphMark('document');
  const itemMark = item => item.kind === 'database' ? glyphMark('table') : item.kind === 'task' ? glyphMark('typeTask')
    : item.kind === 'view' ? glyphMark('list') : pageMark(item);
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
  const addressOf = (id, block, kind = 'page') => new URL(`#work/${kind === 'database' ? 'databases' : 'pages'}/`
    + [id, block].filter(Boolean).map(encodeURIComponent).join('/'), doc.location.href).href;
  async function copyAddress(id, block = null, kind = 'page') {
    try {
      await win.navigator.clipboard.writeText(addressOf(id, block, kind));
      say('Link copiado');
      return true;
    } catch {
      say('O navegador não deixou copiar o link.');
      return false;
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
        database_id: page.database_id, revision: page.revision, merge: ++merges,
        restricted: page.restricted === true, private: page.private === true, can_edit: page.can_edit,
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
  const childrenOf = id => [...records.values()].filter(page => page.parent_id === id)
    .sort((a, b) => (places.get(a.id) ?? lastPlace) - (places.get(b.id) ?? lastPlace));
  const depthUnder = (id, seen = new Set()) => seen.has(id) ? 0
    : Math.max(0, ...childrenOf(id).map(child => 1 + depthUnder(child.id, new Set([...seen, id]))));
  /** Whether a page can go inside another: not inside itself, not too deep, and never where what everybody sees would be closed to some. */
  function fits(page, parentId) {
    const path = ancestors(parentId), parent = path.at(-1);
    return Boolean(parent) && canEdit(parent) && !path.some(each => each.id === page.id)
      && path.length + depthUnder(page.id) <= maxParentDepth && (page.restricted || !parent.restricted);
  }
  const isFullPage = () => area === 'page' && shell.classList.contains('is-full-database-page');
  const navigationOpen = () => narrow?.matches ? drawerOpen : isFullPage() ? fullPageOpen : !sidebarClosed;

  function syncNavigation() {
    if (!sidebar) return;
    const open = navigationOpen();
    shell.classList.toggle('is-navigation-open', open);
    sidebar.node.inert = !open;
    openNavigation.hidden = open;
    for (const control of [openNavigation, sidebar.closeNavigation]) control.setAttribute('aria-expanded', String(open));
    onNavigationChange(open);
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
    if (focus) (open ? sidebar.current() || sidebar.closeNavigation : openNavigation).focus({preventScroll: true});
  }

  function shortcuts(event) {
    if (event.defaultPrevented || !visible || modal || beside || host.closest('[inert]') || doc.querySelector('#sidebar.open')) return;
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

  // What was open lately stays in this browser, only by its number: the names come from what the person may see now.
  function readRecents() {
    try {
      recents = list(JSON.parse(win.localStorage.getItem(recentKey)))
        .filter(item => uuid.test(item?.id) && ['page', 'record', 'database'].includes(item.kind)).slice(0, 12);
    } catch {}
  }
  function visit(kind, id) {
    if (beside || id === homeId) return;
    recents = [{kind, id}, ...recents.filter(item => item.id !== id)].slice(0, 12);
    try {win.localStorage.setItem(recentKey, JSON.stringify(recents));} catch {}
    sidebar?.render();
  }
  function resolved({kind, id}) {
    if (kind === 'database') return databaseById(id) && {kind, id, title: databaseById(id).name};
    const page = knownPage(id) || named.get(id);
    return page && {...page, kind: page.database_id ? 'record' : kind, id};
  }
  const lately = count => recents.map(resolved).filter(item => item && !item.unavailable).slice(0, count);

  /** The names of pages that are not in the list: records of a base, and what a text still links to after it went away. */
  async function learnNames(ids) {
    const wanted = [...new Set(ids)].filter(id => uuid.test(id) && !knownPage(id) && !asked.has(id)).slice(0, 40);
    if (!wanted.length) return;
    wanted.forEach(id => asked.add(id));
    try {
      const result = await request('/cards?' + wanted.map(id => 'ref=' + encodeURIComponent('page:' + id)).join('&'));
      if (destroyed) return;
      for (const card of list(result?.cards)) named.set(card.id, card);
      sidebar?.render();
      for (const listener of pageListeners) listener();
    } catch {
      wanted.forEach(id => asked.delete(id));
    }
  }

  const openItem = (kind, id) => {
    if (kind === 'tasks') goTasks();
    else if (kind === 'task') onOpenTask(id);
    else if (kind === 'database') openDatabases(id, {announce: true});
    else navigate(id, {announce: true, focus: true});
  };
  function goTasks() {
    wantsHome = false;
    setArea('tasks');
    onNavigate({kind: 'tasks'});
  }

  function openSearch() {
    openWorkspaceSearch({
      menus, doc, request, mark: itemMark, open: openItem, lately: () => lately(6),
      byName: query => ordered(records.values()).filter(page => !query || page.title.toLowerCase().includes(query.toLowerCase())).slice(0, 30)
        .map(page => ({...page, kind: 'page', detail: placeOf(page)})),
      create: readOnly ? null : title => void createBlank(null, {title: title.slice(0, 160)}),
    });
  }

  /** A blank page right away, as somebody who just wants to write expects. A second try after a lost answer does not make two. */
  async function createBlank(parentId, {alone = false, insert = null, title = blankTitle} = {}) {
    if (readOnly || creating || destroyed) return;
    creating = true;
    const body = {title, parent_id: parentId, ...(alone && {access: ownAccess})}, same = JSON.stringify(body);
    if (!blankKeys.has(same)) blankKeys.set(same, crypto.randomUUID());
    try {
      const page = (await request(resource, {method: 'POST', body: {...body, idempotency_key: blankKeys.get(same)}}))?.item;
      if (!confirmedPage(page)) throw Error('A resposta não confirmou a criação.');
      blankKeys.delete(same);
      if (destroyed) return;
      mergeRecord(page);
      if (parentId) sidebar?.expanded.add(parentId);
      onChanged();
      // Without the link in its text, the parent still lists the page under it.
      insert?.(page.id);
      if (visible) {
        if (title === blankTitle) titleToSelect = page.id;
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
    if (area !== 'page' || current?.form.id !== id || !editor?.openWorkspacePagePickerAtEnd) return void createBlank(id);
    editor.openWorkspacePagePickerAtEnd();
  }

  function renamePage(id) {
    if (area === 'page' && current?.form.id === id && titleField) {
      titleField.focus();
      titleField.select();
      return;
    }
    if (knownPage(id)?.database_id || area === 'databases') return void openRecord({id}, {name: true});
    titleToSelect = id;
    navigate(id, {announce: true, focus: true});
  }

  const canNest = page => canEdit(page) && ancestors(page.id).length <= maxParentDepth;

  // What can be done with a page, a record or a base, from the navigation, from the top of the page or from its menu.

  const isFavorite = id => favorites.some(item => item.id === id);
  function showFavorites() {
    sidebar?.render();
    for (const star of shell.querySelectorAll('[data-workspace-star]')) {
      const on = isFavorite(star.dataset.workspaceStar), label = on ? 'Remover dos favoritos' : 'Adicionar aos favoritos';
      star.innerHTML = icon(on ? 'starFilled' : 'star');
      star.classList.toggle('is-on', on);
      star.setAttribute('aria-pressed', String(on));
      star.setAttribute('aria-label', label);
      star.title = label;
    }
  }
  async function keepAtHand({kind, id, title, appearance}, favorite) {
    const before = favorites;
    favorites = favorite ? [...favorites, {kind, id, title, appearance}] : favorites.filter(item => item.id !== id);
    showFavorites();
    try {
      favorites = list((await persistently(() => request('/workspace/favorites', {method: 'POST', body: {kind, id, favorite}})))?.favorites);
      // Beside, the navigation is on the screen that opened this one.
      if (beside && !destroyed) onChanged();
    } catch (error) {
      favorites = before;
      if (!destroyed) say(message(error, 'Não deu para mudar os favoritos agora.'));
    }
    if (!destroyed) showFavorites();
  }

  function shareItem({kind, id}, opener) {
    const base = kind === 'record' && databaseById(knownPage(id)?.database_id);
    openShare(opener, {
      menus, el, button, request, people, actorId, kind, id, message, address: addressOf(id, null, kind), copy: () => copyAddress(id, null, kind),
      note: kind === 'record' ? `Quem vê a base${base ? ' ' + base.name : ''}` : '',
      onChange(result) {
        if (result.apart) say(result.apart === 1 ? 'Uma página de outra pessoa saiu daqui e continua com ela.' : `${result.apart} páginas de outras pessoas saíram daqui e continuam com elas.`);
        void refreshIndex();
        databaseChanged();
      },
    });
  }

  function itemTools(item, editable) {
    const star = readOnly ? null : button('Adicionar aos favoritos', () => void keepAtHand({...item, ...resolved(item)}, !isFavorite(item.id)),
      {glyph: 'star', iconOnly: true, className: 'workspace-pages__icon-button'});
    if (star) star.dataset.workspaceStar = item.id;
    const share = button('Compartilhar', () => shareItem(item, share), {glyph: 'group', className: 'workspace-pages__share'});
    const more = button(item.kind === 'database' ? 'Ações da base' : 'Ações da página', () => itemActions({...item, ...resolved(item)}, more),
      {glyph: 'more', iconOnly: true, className: 'workspace-pages__icon-button'});
    for (const control of [share, more]) control.setAttribute('aria-haspopup', 'dialog');
    queueMicrotask(showFavorites);
    return [share, button(item.kind === 'database' ? 'Copiar link da base' : 'Copiar link da página', () => void copyAddress(item.id, null, item.kind),
      {glyph: 'link', iconOnly: true, className: 'workspace-pages__icon-button workspace-pages__copy'}), ...(star ? [star] : []), ...(editable ? [more] : [])];
  }

  function itemActions(item, opener) {
    const {kind, id} = item, open = area === 'page' && current?.form.id === id, base = kind === 'database';
    const page = base ? null : knownPage(id) || item, editable = canEdit(base ? databaseById(id) : open ? current.form : page);
    // The line may be drawn again while its menu is open.
    const from = () => opener.isConnected ? opener : sidebar?.actionsOf(id) || opener;
    const at = edited.get(id), words = open ? wordsIn(current.form.document) : 0, kept = isFavorite(id);
    menus.open(opener, {
      label: 'Ações de ' + item.title, find: 'Buscar ações…', width: 257, align: opener.closest('nav') ? 'start' : 'end',
      returnTo: () => sidebar?.actionsOf(id),
      items: [
        ...(readOnly ? [] : [{label: kept ? 'Remover dos favoritos' : 'Adicionar aos favoritos', glyph: kept ? 'starFilled' : 'star',
          run: () => void keepAtHand(item, !kept)}, {line: true}]),
        {label: 'Copiar link', glyph: 'link', run: () => void copyAddress(id, null, kind)},
        ...(editable ? [
          ...(kind === 'record' && !open ? [{label: 'Abrir em página inteira', glyph: 'expand', run: () => navigate(id, {announce: true, focus: true})}] : []),
          {label: 'Duplicar', glyph: 'copy', run: () => void duplicate(item)},
          {label: 'Renomear', glyph: 'edit', run: () => base ? renameBase(id) : renamePage(id)},
          ...(base ? [] : [{label: iconOf((open ? current.form : page).appearance) ? 'Trocar ícone' : 'Adicionar ícone', glyph: 'smile', also: 'emoji imagem icone',
            run: () => openIcons(item, from())}]),
          ...(base || kind === 'record' && !open || !canNest(page) ? [] : [{label: 'Nova página dentro', glyph: 'plus', run: () => createInside(id)}]),
          ...(kind === 'page' ? [{label: 'Mover para', glyph: 'move', run: () => openMove(page, from())}] : []),
          ...(kind === 'page' && id !== homeId && !page.restricted ? [{label: 'Usar como página inicial', glyph: 'home', also: 'home', run: () => void makeHome(page)}] : []),
          ...(kind === 'record' ? [] : [{label: 'Quem pode abrir', glyph: 'group', also: 'compartilhar acesso privada', run: () => shareItem(item, from())}]),
          ...(open && editor?.openLinkedViewPicker ? [{line: true},
            {label: 'Inserir visualização', glyph: 'table', run: () => editor?.openLinkedViewPicker()}] : []),
          ...(id === homeId ? [] : [{line: true}, {label: 'Mover para a lixeira', glyph: 'trash', danger: true, also: 'excluir apagar remover', run: () => void discard(item)}]),
        ] : []),
      ],
      foot: [at && 'Última edição: ' + new Date(at).toLocaleString('pt-BR', {dateStyle: 'medium', timeStyle: 'short'}),
        open && words + (words === 1 ? ' palavra' : ' palavras')].filter(Boolean),
    });
  }

  /** The icon of any page or record, from its menu. The one that is open changes with the rest of it; for the others, only the icon is saved. */
  function openIcons(item, opener) {
    const {id, title} = item;
    const place = {align: opener.closest('nav') ? 'start' : 'end', returnTo: () => sidebar?.actionsOf(id)};
    if (area === 'page' && current?.form.id === id) return head.openIcons(opener, opener.closest('nav') ? place : {align: 'end'});
    head.chooseIcon(opener, {
      ...place, appearance: (knownPage(id) || item).appearance, change: changes => void dressAway(id, changes),
      async sendImage() {
        const picked = await pickImage(shell);
        if (!picked || destroyed) return;
        say(`Enviando o ícone de ${title}…`);
        try {
          const file = await fitImage(picked, {side: 280, doc});
          const sent = await uploadImage(id, file);
          images.put(sent.id, file);
          await dressAway(id, {icon_file: sent.id});
        } catch (error) {
          if (!destroyed) say(message(error, 'Não deu para enviar a imagem. Tente de novo.'));
        }
      },
    });
  }

  /** Changes the icon along with what this screen has of the page: the one that is open, or a draft still on its way. */
  function dressHere(id, changes) {
    if (current?.form.id === id) {
      dress(current, changes);
      return true;
    }
    const draft = autosave.get(id);
    if (!draft || !autosave.hasPending(draft) || !autosave.claim(draft)) return false;
    if (draft.state === 'conflict' || (draft.state === 'error' && !draft.autoRetry) || !draft.form.title.trim()) {
      throw Error('Esta página tem mudanças que ainda não foram salvas. Abra a página e tente de novo.');
    }
    dress(draft, changes);
    return true;
  }

  async function dressAway(id, changes) {
    await dressing.get(id);
    if (destroyed) return;
    try {
      if (dressHere(id, changes) || peek?.dress(id, changes)) return;
    } catch (error) {
      return say(error.message);
    }
    const work = dressClosed(id, changes);
    dressing.set(id, work);
    await work;
    if (dressing.get(id) === work) dressing.delete(id);
  }

  async function dressClosed(id, changes) {
    try {
      for (let turn = 0; ; turn++) {
        const now = (await persistently(() => request(pagePath(id))))?.item;
        if (destroyed) return;
        if (!confirmedPage(now, id)) throw Error('Não deu para conferir a página. Tente de novo.');
        const body = {appearance: dressed(now.appearance, changes), expected_revision: now.revision, idempotency_key: crypto.randomUUID()};
        try {
          const saved = (await persistently(() => request(pagePath(id), {method: 'PATCH', body})))?.item;
          if (destroyed) return;
          if (!confirmedPage(saved, id)) throw Error('A resposta não confirmou a mudança.');
          favorites = favorites.map(item => item.id === id ? {...item, appearance: saved.appearance} : item);
          acceptSaved(saved);
          return;
        } catch (error) {
          if (error?.status !== 409 || turn) throw error;
        }
      }
    } catch (error) {
      if (!destroyed) say(message(error, 'Não deu para trocar o ícone. Tente de novo.'));
    }
  }

  function renameBase(id) {
    openDatabases(id, {announce: true});
    getDatabaseManager().editDatabase(id);
  }

  /** To the trash, with the way back at once. What was typed in the page goes first, so that it comes back whole. */
  async function discard({kind, id, title}) {
    const inside = kind !== 'database' && ancestors(selected).some(page => page.id === id), above = knownPage(id)?.parent_id;
    if (inside && current?.state === 'dirty') await save(current);
    if (peek?.id === id) peek.close();
    try {
      await persistently(() => request('/workspace/trash', {method: 'POST', body: {kind, id}}));
    } catch (error) {
      if (!destroyed) say(message(error, 'Não deu para excluir agora. Tente de novo.'));
      return;
    }
    if (destroyed) return;
    const leave = parent => {
      for (const child of childrenOf(parent)) leave(child.id);
      records.delete(parent);
    };
    if (inside) navigate(above && knownPage(above) ? above : null, {announce: true, focus: true});
    if (kind !== 'database') leave(id);
    if (kind === 'view') databaseViews = databaseViews.filter(item => item.id !== id);
    if (kind === 'database') databases = databases.filter(item => item.id !== id);
    if (kind === 'database' && openBase === id && area === 'databases') openDatabases(null, {announce: true});
    favorites = favorites.filter(item => item.id !== id);
    refreshNavigation();
    void refreshIndex();
    if (kind !== 'page') databaseChanged();
    else onChanged();
    say(`${title} foi para a lixeira`, {label: 'Desfazer', run: () => void restore({kind, id, title}).catch(error => say(message(error, 'Não deu para restaurar agora.')))});
  }

  async function restore({kind, id, title}) {
    await persistently(() => request('/workspace/restore', {method: 'POST', body: {kind, id}}));
    if (destroyed) return;
    asked.clear();
    await Promise.all([refreshIndex(), kind === 'page' ? null : loadDatabaseCatalog().catch(() => {})]);
    if (destroyed) return;
    if (kind !== 'page') databaseChanged();
    say(`${title} voltou`, kind === 'view' ? null : {label: 'Abrir', run: () => openItem(kind, id)});
  }

  async function duplicate({kind, id, title}) {
    if (area === 'page' && current?.form.id === id && current.state === 'dirty') await save(current);
    const body = {kind, id, idempotency_key: crypto.randomUUID()};
    say('Duplicando…');
    try {
      const copy = (await persistently(() => request('/workspace/duplicate', {method: 'POST', body})))?.item;
      if (!copy?.id) throw Error('A resposta não confirmou a cópia.');
      if (destroyed) return;
      await refreshIndex();
      if (kind !== 'page') databaseChanged();
      if (visible && (kind !== 'record' || selected === id && area === 'page')) openItem(kind, copy.id);
      say(`Cópia de ${title} pronta`);
    } catch (error) {
      if (!destroyed) say(message(error, 'Não deu para duplicar agora. Tente de novo.'));
    }
  }

  async function makeHome(page) {
    try {
      const saved = (await persistently(() => request('/workspace/home', {method: 'POST', body: {page_id: page.id}})))?.item;
      if (!confirmedPage(saved, page.id)) throw Error('A resposta não confirmou a mudança.');
      if (destroyed) return;
      homeId = page.id;
      refreshNavigation();
      say(`${page.title} agora abre primeiro no Work, para toda a empresa`);
    } catch (error) {
      if (!destroyed) say(message(error, 'Não deu para mudar a página inicial agora.'));
    }
  }

  function renderBreadcrumbs() {
    const path = el('ol'), trail = [];
    if (area === 'databases') {
      const base = openBase && databaseById(openBase);
      if (openBase) trail.push(button('Bases', () => openDatabases(null, {announce: true})));
      trail.push(el('span', 'workspace-pages__current-crumb', openBase ? base?.name || 'Base' : 'Bases'));
    } else for (const page of ancestors(selected)) {
      const databaseId = page.database_id;
      if (databaseId) trail.push(button(databaseById(databaseId)?.name || 'Base', () => openDatabases(databaseId, {announce: true})));
      const mark = pageIcon(page);
      if (page.id !== selected) {
        const crumb = button(page.title, () => navigate(page.id, {announce: true, focus: true}));
        crumb.title = page.title;
        if (mark) crumb.prepend(mark);
        trail.push(crumb);
        continue;
      }
      const crumb = el('span', 'workspace-pages__current-crumb');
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

  /** The shape of a page while it comes. A quick answer never shows it. */
  function skeleton(text) {
    const node = el('div', 'workspace-pages__document workspace-pages__skeleton'), note = el('p', '', text);
    note.setAttribute('role', 'status');
    node.append(note, el('i'), el('i'), el('i'), el('i'));
    return node;
  }

  /** The home, on the way or missing. Each company has its own: who can edit makes it only by opening it. */
  function renderHomeless() {
    const problem = homeError || indexError;
    if (indexReady && readOnly && !problem) {
      const empty = el('section', 'workspace-pages__empty'), mark = el('div', 'workspace-pages__empty-icon');
      mark.innerHTML = icon('home');
      empty.append(mark, el('h1', '', spaceName || 'Work'), el('p', '', 'A página inicial ainda não foi criada. Quem edita o Work cria ao abrir esta tela.'));
      content.replaceChildren(empty);
    } else if (problem) {
      const failed = el('section', 'workspace-pages__empty'), note = el('p', '', problem);
      note.setAttribute('role', 'alert');
      failed.append(note, button('Tentar novamente', () => {
        homeError = '';
        if (indexReady) void ensureHome();
        else void refreshIndex();
        renderHomeless();
      }, {className: 'workspace-pages__button'}));
      content.replaceChildren(failed);
    } else if (!content.querySelector('.workspace-pages__skeleton')) content.replaceChildren(skeleton('Abrindo a página inicial…'));
  }

  async function ensureHome() {
    if (makingHome || homeId || destroyed || readOnly) return;
    makingHome = true;
    homeError = '';
    try {
      const page = (await persistently(() => request('/workspace/home', {method: 'POST', body: {name: (spaceName || 'Início').slice(0, 120)}})))?.item;
      if (!confirmedPage(page)) throw Error('A resposta não confirmou a página inicial.');
      if (destroyed) return;
      homeId = page.id;
      mergeRecord(page);
      if (wantsHome) navigate(homeId);
      void refreshIndex();
    } catch (error) {
      if (destroyed) return;
      homeError = message(error, 'Não deu para abrir a página inicial agora.');
      if (wantsHome) renderHomeless();
    } finally {
      makingHome = false;
    }
  }

  function refreshNavigation() {
    if (selected && revealed !== selected && indexReady && knownPage(selected)) {
      revealed = selected;
      for (const parent of ancestors(selected).slice(0, -1)) sidebar?.expanded.add(parent.id);
    }
    sidebar?.render();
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
        revealed = null;
        if (!destroyed) refreshNavigation();
      }).catch(() => {}).finally(() => loadingParents.delete(missingParent));
    }
  }

  async function refreshIndex() {
    if (destroyed) return;
    if (indexLoading) {
      indexAgain = true;
      return;
    }
    indexLoading = true;
    indexAgain = false;
    indexError = '';
    const before = merges;
    if (!indexReady) sidebar?.render();
    try {
      const result = await request(resource);
      if (destroyed) return;
      if (!Array.isArray(result?.pages)) throw Error('Não foi possível conferir a lista de páginas.');
      const listed = new Set(result.pages.map(row => row.id));
      // What is no longer in the list went to the trash or was closed to this person. A page made after the question stays.
      for (const [id, row] of records) if (!listed.has(id) && row.merge <= before) records.delete(id);
      for (const row of result.pages) if (confirmedPage(row)) mergeRecord(row);
      places.clear();
      result.pages.forEach((row, index) => places.set(row.id, index));
      homeId = result.home_id || null;
      favorites = list(result.favorites);
      // A record is not in the list of pages: its name and icon come with the favourites.
      for (const {id, title, appearance} of favorites) {
        const row = recordPages.get(id);
        if (row && row.merge <= before && current?.form.id !== id) Object.assign(row, {title, appearance});
      }
      for (const [id, card] of named) if (card.unavailable || knownPage(id)) {
        named.delete(id);
        asked.delete(id);
      }
      const {form} = current || {};
      if (form && !form.database_id && !records.has(form.id)) {
        navigate(null, {announce: true, focus: true});
        if (!beside) say('A página que estava aberta foi para a lixeira ou não está mais aberta para você.');
      }
      indexReady = true;
      void learnNames(recents.filter(item => item.kind !== 'database').map(item => item.id));
    } catch (error) {
      if (!destroyed) indexError = message(error, 'Não foi possível carregar as páginas.');
    } finally {
      if (!destroyed) {
        indexLoading = false;
        refreshNavigation();
        showFavorites();
        if (wantsHome) navigate(null);
        if (indexAgain) void refreshIndex();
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
    if (saved.database_id) basesChanged({saved});
    else onChanged(saved);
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
    if (entry === current) {
      head.render(entry);
      propertyRows.forEach(row => row.draw());
    }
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
    values?.settle();
    propertyRows = [];
    editor?.destroy();
    editorFiles?.dispose();
    editor = editorFiles = null;
    composing = false;
    editorSlot = titleField = descriptionLine = statusLine = recovery = legacyLinks = article = null;
    head?.leave();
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
      base: linkedBase,
      subscribe(callback) {
        databaseListeners.add(callback);
        const unsubscribe = subscribeRows?.(callback);
        return () => {databaseListeners.delete(callback);unsubscribe?.();};
      },
      openDatabase: id => {if (stillOpen()) openDatabases(id, {announce: true});},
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
      open: recordId => {
        if (!visible || !stillOpen()) return;
        onOpenTask(recordId);
      },
    };
  }

  function pageLinks(entry) {
    return {
      href: id => uuid.test(id) ? '#work/pages/' + id : '',
      title: id => {
        const page = knownPage(id) || named.get(id);
        if (!page && indexReady) queueMicrotask(() => void learnNames([id]));
        return page?.unavailable ? outOfReach[page.unavailable]?.[0] : page?.title;
      },
      icon: id => {
        const page = knownPage(id) || named.get(id);
        return page?.unavailable ? glyphMark(outOfReach[page.unavailable]?.[1] || 'document') : pageMark(page);
      },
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
      sidebar?.expanded.add(entry.form.id);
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

  /** The properties of a record: its name at the left and the value, which changes where it is, at the right. */
  function recordProperties(entry) {
    const database = databaseById(entry.form.database_id), edit = canEdit(entry.form);
    propertyRows = [];
    if (!list(database?.properties).length) return null;
    values ||= createValues({host: shell, el, button, menus, recordsOf: bases.recordsOf, openRecord: id => navigate(id, {announce: true, focus: true}),
      saveOptions: async (property, options) => Boolean(await bases.saveDatabase(databaseById(current.form.database_id), latest => ({properties: latest.properties.map(each => each.id === property.id ? {...each, options} : each)})))});
    const properties = el('div', 'ws-props');
    properties.setAttribute('role', 'group');
    properties.setAttribute('aria-label', 'Propriedades');
    for (const {id} of database.properties) {
      const row = el('div', 'ws-props__row'), name = el('span', 'ws-props__name'), value = el('div', 'ws-props__value');
      const property = () => databaseById(database.id)?.properties.find(each => each.id === id) || database.properties.find(each => each.id === id);
      const draw = () => {
        const now = property(), drawn = values.draw(now, entry.form.values[id], {titles: entry.form.relation_titles});
        name.innerHTML = icon(typeGlyph(now.type));
        name.append(el('span', '', now.name));
        value.replaceChildren(drawn || el('span', 'ws-props__empty', 'Vazio'));
        value.setAttribute('aria-label', now.name + ': ' + (value.textContent || ''));
      };
      if (edit) {
        const change_ = start => values.edit(value, property(), entry.form.values[id], {start, leave: next => next !== 'away' && value.focus({preventScroll: true}), commit(next, titles) {
          if (titles) entry.form.relation_titles = {...entry.form.relation_titles, ...titles};
          change(entry, {values: mergeValues(entry.form.values, {[id]: next})});
          draw();
        }});
        value.tabIndex = 0;
        value.setAttribute('role', 'button');
        value.dataset.property = id;
        value.addEventListener('click', event => {if (!event.target.closest('a, button')) change_();});
        value.addEventListener('keydown', event => {
          if (event.target !== value || !['Enter', ' '].includes(event.key)) return;
          event.preventDefault();
          change_();
        });
      }
      draw();
      propertyRows.push({draw});
      row.append(name, value);
      properties.append(row);
    }
    return properties;
  }

  const uploadImage = (pageId, file, onProgress) => mountWorkspaceFiles({request, requestFile, pageId}).upload(file, {onProgress});

  /** What the page wears. It is saved with the rest of the page, and shows in the sidebar at once. */
  function dress(entry, changes) {
    if (destroyed || !canEdit(entry.form)) return;
    entry.form.appearance = dressed(entry.form.appearance, changes);
    autosave.changed(entry);
    const known = knownPage(entry.form.id);
    if (known) known.appearance = entry.form.appearance;
    if (current !== entry) return;
    head.render(entry);
    refreshNavigation();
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
    pageTools.replaceChildren(statusLine, ...itemTools({kind: entry.form.database_id ? 'record' : 'page', id, title: entry.form.title}, edit));
    if (!edit) {
      heading.textContent = entry.form.title;
    } else {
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
        for (const node of [...(sidebar?.node.querySelectorAll(`:is([data-workspace-page="${id}"], [data-workspace-favorite="${id}"], [data-workspace-recent="${id}"]) > span:last-child`) || []),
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
    const top = el('div', 'workspace-pages__head');
    top.append(head.icon, head.controls, heading);
    page.append(top);
    if (entry.form.database_source_id) {
      descriptionLine = el('p', 'workspace-pages__database-description', databaseById(entry.form.database_source_id)?.description || '');
      page.append(descriptionLine);
    }
    page.append(recovery);
    const properties = recordProperties(entry);
    if (properties) page.append(properties);
    page.append(editorRegion);
    content.replaceChildren(head.cover, page);
    head.render(entry, page, edit);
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
    cached.form.appearance ??= record.appearance ?? {};
    cached.form.database_source_id = record.database_source_id;
    cached.form.restricted = server.restricted;
    cached.form.can_edit = server.can_edit;
    return cached;
  }

  async function loadPage(id, focus) {
    const ticket = ++activeLoad;
    const body = skeleton('Carregando página…');
    content.replaceChildren(body);
    try {
      // The same page may have a draft in the panel beside a conversation, or the other way round.
      await autosave.adopt(id);
      await dressing.get(id);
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
      visit(record.database_id ? 'record' : 'page', id);
      if (canEdit(current.form) && current.state === 'dirty') void save(current);
    } catch (error) {
      if (destroyed || activeLoad !== ticket) return;
      const warning = el('p', 'workspace-pages__message', message(error, 'Não foi possível carregar a página.'));
      warning.setAttribute('role', 'alert');
      body.classList.remove('workspace-pages__skeleton');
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
    pageTools.replaceChildren();
    const notice = el('p', 'workspace-pages__message', 'Esta página foi aberta em outro lugar do painel.');
    notice.setAttribute('role', 'status');
    content.replaceChildren(notice, button('Abrir aqui', reopen, {className: 'workspace-pages__button'}));
  }

  function reopen() {
    lost = false;
    void refreshIndex();
    void loadPage(selected, false);
  }

  /** Goes to a page. Without one, to the home of the company, or, beside a conversation, to nothing. */
  function navigate(id, {announce = false, focus = false, block = null} = {}) {
    if (destroyed) return;
    id = id || (beside ? null : homeId);
    wantsHome = !id && !beside;
    const moved = area !== 'page' || selected !== id;
    setArea('page');
    const tell = () => {if (announce && moved) onNavigate(!id || id === homeId && !beside ? {kind: 'home'} : {kind: 'page', id});};
    if (selected !== id || block) blockToShow = block;
    if (selected === id && id) {
      tell();
      if (editor) showBlock();
      return;
    }
    // What a notice offers to undo is of the page being left.
    if (toast?.classList.contains('has-action')) toast.classList.remove('is-visible');
    lost = false;
    peek?.close(false);
    fullPageOpen = drawerOpen = false;
    shell?.classList.remove('is-full-database-page');
    if (titleToSelect !== id) titleToSelect = null;
    selected = id;
    tell();
    if (!started) return;
    if (modal && !modal.busy) modal.close();
    menus.close(false);
    syncNavigation();
    const previous = current;
    current = null;
    activeLoad++;
    if (previous?.state === 'dirty' && !composing) void save(previous);
    shutdownEditor();
    pageTools.replaceChildren();
    refreshNavigation();
    if (id) void loadPage(id, focus);
    else if (beside) content.replaceChildren();
    else {
      renderHomeless();
      if (indexReady) void ensureHome();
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
      if (parentId) sidebar?.expanded.add(parentId);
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
    const parent = (current?.form.id === page.id ? current.form : page).parent_id;
    menus.open(opener, {
      label: 'Mover ' + page.title, find: 'Mover para…', width: 320, align: opener?.closest?.('nav') ? 'start' : 'end',
      returnTo: () => sidebar?.actionsOf(page.id),
      items: [
        {label: 'Nível principal', glyph: 'folder', checked: !parent, run: () => void movePage(page, null)},
        ...paths.filter(path => fits(page, path.at(-1).id)).map(path => ({
          label: path.at(-1).title, detail: path.slice(0, -1).map(row => row.title).join(' / '), mark: pageMark(path.at(-1)),
          checked: path.at(-1).id === parent, run: () => void movePage(page, path.at(-1).id),
        })),
      ],
    });
  }

  /** True when the page is there. The notice that says so offers the way back. */
  async function movePage(page, destination, {undoing = false} = {}) {
    const before = knownPage(page.id)?.parent_id ?? null;
    if (destination === before || destroyed) return destination === before;
    try {
      if (current?.form.id === page.id) await moveCurrent(current, destination);
      else {
        const pending = autosave.get(page.id);
        if (pending && autosave.hasPending(pending)) throw Error('Esta página ainda está sendo salva. Abra a página e tente de novo.');
        const saved = (await request(pagePath(page.id), {method: 'PATCH',
          body: {parent_id: destination, expected_revision: knownPage(page.id).revision, idempotency_key: crypto.randomUUID()}}))?.item;
        if (destroyed) return false;
        if (!confirmedPage(saved, page.id)) throw Error('A resposta não confirmou a mudança.');
        mergeRecord(saved);
        onChanged();
      }
      if (destination) sidebar?.expanded.add(destination);
      refreshNavigation();
      say(undoing ? 'De volta ao lugar' : destination ? 'Movida para ' + knownPage(destination).title : 'Movida para o nível principal',
        undoing ? null : {label: 'Desfazer', run: () => void movePage(page, before, {undoing: true})});
      return true;
    } catch (error) {
      if (destroyed) return false;
      if (error?.status) void refreshIndex();
      say(error?.status === 409 ? 'A página mudou ou não cabe nesse lugar. Confira a lista e tente de novo.'
        : message(error, 'Não deu para mover a página. Tente de novo.'));
      return false;
    }
  }

  /** Puts a page inside another one, or before or after one of its new neighbours. */
  async function arrange(page, parent, spot) {
    const at = spot.before || spot.after;
    if (!await movePage(page, parent) || destroyed || !at) return;
    places.set(page.id, (places.get(at) ?? lastPlace) + (spot.before ? -.5 : .5));
    await place(parent || 'pages', page.id, spot);
  }

  /** Keeps the place somebody gave to a page, a base or a favourite. */
  async function place(scope, id, spot) {
    const side = spot.before ? 0 : 1, move = items => {
      const rest = items.filter(item => item.id !== id), index = rest.findIndex(item => item.id === (spot.before || spot.after));
      rest.splice(index + side, 0, items.find(item => item.id === id));
      return rest;
    };
    if (scope === 'databases') databases = move(databases);
    if (scope === 'favorites') favorites = move(favorites);
    refreshNavigation();
    try {
      await persistently(() => request('/workspace/order', {method: 'POST', body: {scope, id, ...spot}}));
      if (!destroyed) onChanged();
    } catch (error) {
      if (destroyed) return;
      say(message(error, 'Não deu para guardar a ordem. Confira a lista e tente de novo.'));
      if (scope === 'databases') void loadDatabaseCatalog().catch(() => {});
    }
    if (!destroyed && scope !== 'databases') void refreshIndex();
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

  function openInsertView(entry, insertView, {databaseId = null} = {}) {
    const layoutNames = new Map(baseLayouts);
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
      fillOptions(layout.control, database ? baseLayouts : viewLayouts, layout.control.value);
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
    if (drawerOpen && event.target.closest?.('.workspace-pages__shade')) setNavigation(false, true);
  }

  /** Beside the title of the section of bases: every base, a page made from one and, only for who has it, what comes from elsewhere. */
  function basesMenu(opener) {
    menus.open(opener, {label: 'Bases', width: 257, items: [
      {label: 'Ver todas as bases', glyph: 'table', run: () => openDatabases(null, {announce: true})},
      ...(readOnly ? [] : [{label: 'Nova página a partir de uma base', glyph: 'document', run: () => openCreatePage(null)}]),
    ]});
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
    menus = createWorkspaceMenu(shell);
    bases.host = shell;
    head = createPageHead({host: shell, el, button, menus, images, mark: pageMark, dress, say,
      upload: uploadImage});
    const pageMain = el('div', 'workspace-pages__main'), bar = el('header', 'workspace-pages__toolbar');
    openNavigation = button('Abrir navegação', () => setNavigation(true, true),
      {glyph: 'sidebar', iconOnly: true, className: 'workspace-pages__icon-button workspace-pages__navigation-toggle'});
    breadcrumbs = el('nav', 'workspace-pages__breadcrumbs');
    breadcrumbs.setAttribute('aria-label', 'Caminho da página');
    pageTools = el('div', 'workspace-pages__actions');
    baseTools = el('div', 'workspace-pages__actions');
    bar.append(openNavigation, breadcrumbs, pageTools, baseTools);
    content = el('div', 'workspace-pages__content');
    databaseArea = el('section', 'workspace-pages__database-area');
    databaseMount = el('div');
    if (!readOnly && migrationScope) {
      addImport('Importar Products', 'products-import', async () => (await import('./workspace-products-import.js')).mountProductsImport);
      addImport('Importar lote do Notion', 'workspace-import', async () => (await import('./workspace-plan-import.js')).mountWorkspacePlanImport);
    }
    databaseArea.append(databaseMount);
    pageMain.append(bar, content, databaseArea);
    toast = el('p', 'workspace-pages__toast');
    toast.setAttribute('role', 'status');
    if (!beside) {
      recentKey = 'doers.work.recent:' + localStorageScope;
      readRecents();
      const canKeepPrivate = !readOnly && Boolean(ownAccess);
      sidebar = createWorkspaceSidebar({
        host: shell, el, button, mark: itemMark, readOnly, spaceName, storageKey: 'doers.work.tree:' + localStorageScope,
        model: {
          canKeepPrivate, canEdit, canNest, fits, children: childrenOf,
          status: () => ({ready: indexReady, loading: indexLoading, error: indexError}),
          favorites: () => favorites.map(item => ({...item, ...(resolved(item) || {}), kind: item.kind})), recents: () => lately(6), bases: () => databases,
          here: (kind, id) => kind === 'tasks' ? area === 'tasks' : kind === 'database' ? area === 'databases' && openBase === id : area === 'page' && selected === id,
        },
        act: {
          home: () => navigate(null, {announce: true, focus: true}), open: openItem, close: () => setNavigation(false, true), search: openSearch,
          create: (parentId, options) => parentId ? createInside(parentId) : void createBlank(null, options),
          createBase: () => getDatabaseManager().createDatabase(), basesMenu, retry: () => void refreshIndex(),
          menu: itemActions, arrange: (page, parent, spot) => void arrange(page, parent, spot), place: (scope, id, spot) => void place(scope, id, spot),
          trash: opener => openTrash(opener, {menus, el, button, request, people, actorId, mark: itemMark, restore, message, readOnly}),
        },
      });
      for (const control of [openNavigation, sidebar.closeNavigation]) control.setAttribute('aria-controls', sidebar.node.id);
      shell.append(sidebar.node, el('div', 'workspace-pages__shade'));
      try {sidebarClosed = win.localStorage.getItem(sidebarKey) === 'closed';} catch {}
    } else openNavigation.hidden = true;
    shell.append(pageMain, toast);
    host.replaceChildren(shell);
    narrow = win.matchMedia?.('(max-width: 760px)') || null;
    narrow?.addEventListener?.('change', syncNavigation);
    setArea(area);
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
      if (area === 'databases') databaseManager?.setVisible(visible);
      peek?.setVisible(visible);
      if (!visible && modal && !modal.busy) modal.close();
      if (!visible && current?.state === 'dirty' && !composing) void save(current);
    },
    /** Shows one place of the area, as its address says: {kind: 'home' | 'page' | 'databases' | 'database' | 'tasks', id, block}.
     *  With `select`, the name of the page is ready to be written. */
    show({kind, id = null, block = null, select = false}) {
      if (select) titleToSelect = id;
      if (kind === 'tasks') {
        wantsHome = false;
        setArea('tasks');
      } else if (kind === 'databases' || kind === 'database') openDatabases(id);
      else navigate(id, {block});
    },
    setNavigation: open => setNavigation(open, true),
    refresh: () => void rereadOpen(),
    dress: dressHere,
    destroy() {
      if (destroyed) return;
      destroyed = true;
      modal?.close();
      shutdownEditor();
      databaseManager?.destroy();
      peek?.destroy();
      sidebar?.destroy();
      images.destroy();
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
