import {icon} from './ui.js';
import {createWorkAutosave, sameWorkValue} from './work-autosave.js';
import {viewLayouts} from './work-view-config.js';
import {mountWorkspaceDatabases} from './workspace-databases.js';

const databaseResource = '/workspace-databases';
const NO_DATABASE = '';

const resource = '/workspace-pages';
const maxParentDepth = 8;
const pagePath = id => resource + '/' + encodeURIComponent(id);
const uuid = /^[\da-f]{8}-[\da-f]{4}-[1-5][\da-f]{3}-[89ab][\da-f]{3}-[\da-f]{12}$/i;
const list = value => Array.isArray(value) ? value : [];
const titleOrder = new Intl.Collator('pt-BR', {numeric: true, sensitivity: 'base'});
const fields = page => ({title: page.title.trim(), parent_id: page.parent_id ?? null, document: page.document ?? null});
const changesFrom = (values, base) => Object.fromEntries(Object.entries(values).filter(([key, value]) => !sameWorkValue(value, base?.[key])));
const confirmedPage = (page, id = page?.id) => Boolean(id && page?.id === id && typeof page.title === 'string' && Number.isInteger(page.revision));

function linkedViewId(node, blockId) {
  if (node?.type === 'linkedWorkView' && node.attrs?.blockId === blockId) return node.attrs.viewId;
  for (const child of list(node?.content)) {
    const id = linkedViewId(child, blockId);
    if (id) return id;
  }
  return null;
}

export function mountWorkspacePages(host, {
  request, readOnly = false, storageScope = {}, onOpenTask = () => {}, onNavigate = () => {},
  listViews = () => [], properties = () => [], projectName, assigneeName, projects = () => [],
  createLinkedView, subscribeRows, loadEditor, onAuth = () => {},
} = {}) {
  const doc = host.ownerDocument;
  const win = doc.defaultView;
  const records = new Map();
  const expanded = new Set();
  let started = false, visible = false, destroyed = false, indexReady = false, indexLoading = false;
  let indexError = '', selected = null, current = null, editor = null, modal = null, mobileTreeOpen = false;
  let activeLoad = 0, autosave, composing = false;
  let shell, sidebar, tree, treeToggle, refresh, breadcrumbs, actions, content;
  let titleField, editorSlot, insertion, statusLine, recovery, subpages, subpageCreate;

  let pageMain, databaseArea, databaseMount, databasesLink, returnToPage, databaseManager;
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
      databases = result.databases;
      databaseViews = result.views;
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
    });
    return databaseManager;
  }

  async function openLinkedRecord(databaseId, row) {
    const page = selected;
    try {
      if (await getDatabaseManager().openRecord(databaseId, row.id, row)) return;
    } catch (error) {
      if (error?.status === 401 && !destroyed) onAuth();
    }
    if (selected === page && visible && !destroyed) openDatabases(databaseId);
  }

  function openDatabases(databaseId) {
    if (!visible || destroyed) return;
    if (!databaseMode) databaseOrigin = doc.activeElement;
    databaseMode = true;
    shell.classList.add('is-database-mode');
    const manager = getDatabaseManager();
    pageMain.hidden = true;
    databaseArea.hidden = false;
    databasesLink.setAttribute('aria-current', 'page');
    showMobileTree(false);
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
    return view.id;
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
  function navButton(id, label, glyph, className = '') {
    const node = button(label, () => navigate(id, {announce: true, focus: true}), {glyph, className});
    if (id) node.dataset.workspacePage = id;
    if (selected === id) node.setAttribute('aria-current', 'page');
    node.title = label;
    return node;
  }
  function message(error, fallback) {
    if (error?.status === 401 && !destroyed) onAuth();
    return error?.name === 'AbortError' ? fallback : error?.message || fallback;
  }
  function mergeRecord(page) {
    const previous = records.get(page.id);
    if (!previous || previous.revision <= page.revision) {
      records.set(page.id, {id: page.id, title: page.title, parent_id: page.parent_id ?? null, revision: page.revision});
    }
  }
  const ordered = pages => Array.from(pages).sort((a, b) => titleOrder.compare(a.title, b.title) || a.id.localeCompare(b.id));
  function ancestors(id) {
    const path = [], seen = new Set();
    while (id && records.has(id) && !seen.has(id)) {
      seen.add(id);
      const item = records.get(id);
      path.unshift(item);
      id = item.parent_id;
    }
    return path;
  }
  function expandAncestors(id) {
    for (const parent of ancestors(id).slice(0, -1)) expanded.add(parent.id);
  }
  function childrenOf(id) {
    return ordered([...records.values()].filter(page => (page.parent_id && records.has(page.parent_id) ? page.parent_id : null) === id));
  }
  function showMobileTree(open) {
    mobileTreeOpen = open;
    sidebar.classList.toggle('is-open', open);
    treeToggle.setAttribute('aria-expanded', String(open));
  }

  function renderTree() {
    const oldFocus = tree.contains(doc.activeElement) ? doc.activeElement.dataset : null;
    tree.replaceChildren();
    if (!records.size) {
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
            else expanded.add(page.id);
            renderTree();
          }, {glyph: 'chevron', iconOnly: true, className: 'workspace-pages__expand'});
          expand.dataset.workspaceExpand = page.id;
          expand.setAttribute('aria-expanded', String(expanded.has(page.id)));
          row.append(expand);
        } else row.append(el('span', 'workspace-pages__indent'));
        row.append(navButton(page.id, page.title, 'document', 'workspace-pages__tree-link'));
        li.append(row);
        if (children.length && expanded.has(page.id)) li.append(branch(children, new Set([...parents, page.id]), depth + 1));
        ul.append(li);
      }
      return ul;
    }
    tree.append(branch(childrenOf(null)));
    if (oldFocus) {
      const match = [...tree.querySelectorAll('button')].find(node =>
        oldFocus.workspaceExpand ? node.dataset.workspaceExpand === oldFocus.workspaceExpand : node.dataset.workspacePage === oldFocus.workspacePage);
      (match || treeToggle).focus({preventScroll: true});
    }
  }

  function renderBreadcrumbs() {
    const path = el('ol');
    const trail = [navButton(null, 'Páginas'), ...ancestors(selected).map(page => page.id === selected
      ? el('span', 'workspace-pages__current-crumb', page.title)
      : navButton(page.id, page.title))];
    for (const item of trail) {
      const li = el('li');
      if (path.childElementCount) li.insertAdjacentHTML('beforeend', icon('chevron'));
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
    if (!subpages || !current) return;
    const children = childrenOf(current.form.id);
    if (subpageCreate) {
      subpageCreate.disabled = ancestors(current.form.id).length > maxParentDepth;
      subpageCreate.title = subpageCreate.disabled ? 'Limite de níveis atingido' : '';
    }
    subpages.replaceChildren();
    subpages.hidden = !children.length;
    if (!children.length) return;
    subpages.append(el('h2', '', 'Subpáginas'));
    const links = el('ul');
    for (const child of children) {
      const li = el('li');
      li.append(navButton(child.id, child.title, 'document', 'workspace-pages__subpage-link'));
      links.append(li);
    }
    subpages.append(links);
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
    } else if (!records.size) {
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
    expandAncestors(selected);
    renderTree();
    renderBreadcrumbs();
    renderSubpages();
  }

  async function refreshIndex() {
    if (indexLoading || destroyed) return;
    indexLoading = true;
    indexError = '';
    refresh.disabled = true;
    renderTree();
    if (!selected) renderIndex();
    try {
      const result = await request(resource);
      if (destroyed) return;
      if (!Array.isArray(result?.pages)) throw Error('Não foi possível conferir a lista de páginas.');
      for (const row of result.pages) if (confirmedPage(row)) mergeRecord(row);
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
  }

  function makeSaveBody(entry) {
    const patch = changesFrom(fields(entry.form), entry.form._base);
    if (Object.keys(patch).length) return {...patch, expected_revision: entry.form.revision};
    return null;
  }

  function rebase(entry, saved, snapshot) {
    const local = fields(entry.form);
    for (const [key, value] of Object.entries(fields(saved))) {
      if (sameWorkValue(local[key], snapshot[key])) {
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
      const patch = keepDraft ? changesFrom(fields(entry.form), entry.form._base) : {};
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
    editorSlot = titleField = insertion = statusLine = recovery = subpages = subpageCreate = null;
  }

  function change(entry, patch) {
    if (readOnly || destroyed || current !== entry) return;
    Object.assign(entry.form, patch);
    autosave.changed(entry);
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
      subscribe(callback) {
        databaseListeners.add(callback);
        const unsubscribe = subscribeRows?.(callback);
        return () => {databaseListeners.delete(callback);unsubscribe?.();};
      },
      openDatabase: id => {if (stillOpen()) openDatabases(id);},
      async rows(blockId, {limit = 20, offset = 0, signal} = {}) {
        await Promise.resolve();
        if (!stillOpen() || signal?.aborted) throw new DOMException('A página mudou.', 'AbortError');
        if (!uuid.test(String(blockId)) || !Number.isInteger(limit) || limit < 1 || limit > 50 ||
            !Number.isInteger(offset) || offset < 0 || offset > 100000) {
          throw Error('Não foi possível abrir esta visualização.');
        }
        const viewId = linkedViewId(entry.form.document, blockId);
        if (!viewId) throw Error('Esta visualização foi removida da página.');
        while (viewId !== linkedViewId(entry.form._base?.document, blockId)) {
          if (!stillOpen() || signal?.aborted) throw new DOMException('A página mudou.', 'AbortError');
          if (readOnly || composing || !entry.form.title.trim() || !['dirty', 'saving'].includes(entry.state)) {
            throw Error('Salve a página para abrir esta visualização.');
          }
          await save(entry);
          if (viewId !== linkedViewId(entry.form.document, blockId)) throw Error('Esta visualização mudou na página.');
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
        if (view?.database_id && row) void openLinkedRecord(view.database_id, row);
        else onOpenTask(recordId);
      },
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
        document: entry.form.document, readOnly, fileAttachments: false, linkedViews: linkedSource(entry),
        onChange: document => change(entry, {document}),
      });
      if (insertion) insertion.disabled = !editor?.insertLinkedView;
    }).catch(() => {
      if (destroyed || current !== entry || editorSlot !== target) return;
      const error = el('p', 'workspace-pages__message', 'Não foi possível abrir o editor.');
      error.setAttribute('role', 'alert');
      target.replaceChildren(error, button('Tentar novamente', () => mountEditor(entry, target), {className: 'workspace-pages__button'}));
    });
  }

  function renderDocument(entry, focus) {
    shutdownEditor();
    const article = el('article', 'workspace-pages__document');
    const heading = el('h1');
    heading.tabIndex = -1;
    heading.setAttribute('aria-label', entry.form.title);
    statusLine = el('span', 'workspace-pages__save-status');
    statusLine.setAttribute('role', 'status');
    actions.replaceChildren(statusLine);
    if (readOnly) {
      heading.textContent = entry.form.title;
    } else {
      const menu = el('details', 'workspace-pages__menu');
      const summary = el('summary');
      summary.innerHTML = icon('more');
      summary.setAttribute('aria-label', 'Ações da página');
      summary.title = 'Ações da página';
      const menuBody = el('div');
      const action = (label, glyph, handler) => button(label, () => {
        menu.open = false;
        summary.focus({preventScroll: true});
        handler();
      }, {glyph});
      menuBody.append(
        action('Renomear página', 'edit', () => {titleField.focus(); titleField.select();}),
        action('Mover página', 'folder', () => openMovePage(entry)),
      );
      menu.append(summary, menuBody);
      actions.append(menu);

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
        titleField.blur();
        editorSlot?.querySelector('[role=textbox]')?.focus();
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
    if (!readOnly) {
      insertion = button('Inserir visualização', () => openInsertView(entry), {glyph: 'table', className: 'workspace-pages__insert'});
      insertion.disabled = true;
    }
    editorSlot = el('div', 'workspace-pages__editor');
    editorSlot.dataset.workspacePageEditor = '';
    article.addEventListener('compositionstart', () => {composing = true;});
    article.addEventListener('compositionend', () => {composing = false;});
    subpages = el('section', 'workspace-pages__subpages');
    article.append(heading, recovery);
    if (insertion) {
      const pageActions = el('div', 'workspace-pages__document-actions');
      subpageCreate = button('Nova subpágina', () => openCreatePage(entry.form.id), {
        glyph: 'plus', className: 'workspace-pages__insert',
      });
      pageActions.append(insertion, subpageCreate);
      article.append(pageActions);
    }
    article.append(editorSlot, subpages);
    content.replaceChildren(article);
    renderSubpages();
    describeSave(entry);
    mountEditor(entry, editorSlot);
    if (focus && visible) heading.focus({preventScroll: true});
  }

  function entryFor(record) {
    const server = {...fields(record), id: record.id, revision: record.revision};
    const cached = autosave.get(record.id);
    if (!cached || readOnly) return autosave.attach(record.id, {...server, _base: fields(record)});
    if (!autosave.hasPending(cached)) {
      Object.assign(cached.form, server, {_base: fields(record)});
    } else if (cached.state === 'dirty' && cached.form.revision !== record.revision && !cached.operation) {
      cached.state = 'conflict';
      autosave.persist();
    }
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
      const response = await request(pagePath(id));
      if (destroyed || activeLoad !== ticket) return;
      const record = response?.item;
      if (!confirmedPage(record, id)) throw Error('Não foi possível conferir a página.');
      current = entryFor(record);
      mergeRecord(record);
      refreshNavigation();
      renderDocument(current, focus);
      if (!readOnly && current.state === 'dirty') void save(current);
    } catch (error) {
      if (destroyed || activeLoad !== ticket) return;
      const warning = el('p', 'workspace-pages__message', message(error, 'Não foi possível carregar a página.'));
      warning.setAttribute('role', 'alert');
      body.replaceChildren(warning, button('Tentar novamente', () => void loadPage(id, true), {className: 'workspace-pages__button'}));
    }
  }

  function navigate(id, {announce = false, focus = false} = {}) {
    id = id || null;
    if (destroyed) return;
    closeDatabases();
    if (selected === id) return;
    selected = id;
    if (announce) onNavigate(id);
    if (!started) return;
    if (modal && !modal.busy) modal.close();
    const previous = current;
    current = null;
    activeLoad++;
    if (previous?.state === 'dirty' && !composing) void save(previous);
    shutdownEditor();
    actions.replaceChildren();
    if (mobileTreeOpen) showMobileTree(false);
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
      content, submitButton, close, get busy() {return busy;},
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

  function openCreatePage(parentId) {
    const title = textField('Título', 160);
    const sourcePage = selected;
    const form = openForm(parentId ? 'Nova subpágina' : 'Nova página', 'Criar página', async modal => {
      const titleValue = title.control.value.trim();
      if (!titleValue) throw Error('Informe um título para a página.');
      const body = {title: titleValue, parent_id: parentId};
      const response = await request(resource, {method: 'POST', body: {...body, idempotency_key: modal.keyFor(body)}});
      if (destroyed) return;
      const page = response?.item;
      if (!confirmedPage(page)) throw Error('A resposta não confirmou a criação.');
      mergeRecord(page);
      if (parentId) expanded.add(parentId);
      modal.close();
      if (visible && selected === sourcePage) navigate(page.id, {announce: true, focus: true});
      else {
        refreshNavigation();
        if (!selected) renderIndex();
      }
    });
    if (!form) return;
    form.content.append(title.wrapper);
    if (parentId && records.has(parentId)) {
      form.content.append(el('p', 'workspace-pages__form-help', 'Dentro de ' + records.get(parentId).title));
    }
    form.show();
  }

  function openMovePage(entry) {
    const paths = ordered(records.values()).map(page => ancestors(page.id));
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

  function openInsertView(entry) {
    const layoutNames = new Map(viewLayouts);
    const source = selectField('Base de dados', [[NO_DATABASE, 'Tarefas']]);
    const existing = selectField('Visualização', []);
    const name = textField('Nome', 160);
    const layout = selectField('Formato', viewLayouts, 'table');
    const project = selectField('Projeto', [['', 'Todos os projetos'], ...list(projects()).map(row => [row.id, row.name])]);
    const group = selectField('Agrupar por', []);
    const date = selectField('Coluna de data', []);
    const choice = el('div', 'workspace-pages__view-choice');
    const existingFields = el('div', 'workspace-pages__view-fields');
    const createFields = el('div', 'workspace-pages__view-fields');
    const sourceStatus = el('p', 'workspace-pages__form-help');
    sourceStatus.hidden = true;
    const targetEditor = editor;
    let creating = false, form;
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
      date.wrapper.hidden = !database || layoutId !== 'calendar';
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
      fillOptions(existing.control, [['', availableViews.length ? 'Selecione uma visualização' : 'Nenhuma visualização salva'],
        ...availableViews.map(view => [view.id, view.name + (layoutNames.has(view.layout) ? ' · ' + layoutNames.get(view.layout) : '')])],
      existing.control.value);
      const properties = list(database?.properties);
      const groupColumns = properties.filter(prop => ['select','multi_select','checkbox'].includes(prop.type));
      const dateColumns = properties.filter(prop => prop.type === 'date');
      fillOptions(group.control, [['', 'Escolha uma propriedade'], ...groupColumns.map(prop => [prop.id, prop.name])], group.control.value);
      fillOptions(date.control, [...dateColumns.map(prop => [prop.id, prop.name]), ['created_at', 'Criação'], ['updated_at', 'Última atualização']], date.control.value);
      const board = layout.control.querySelector('[value=board]');
      board.disabled = Boolean(database && !groupColumns.length);
      if (board.disabled && layout.control.value === 'board') layout.control.value = 'table';
      if (!availableViews.length && (createLinkedView || database)) creating = true;
      update();
    }
    form = openForm('Inserir visualização', 'Inserir visualização', async modal => {
      if (!visible || current !== entry || editor !== targetEditor) throw Error('Abra a página para inserir a visualização.');
      let id = existing.control.value;
      if (creating) {
        const nameValue = name.control.value.trim();
        const layoutId = layout.control.value;
        const database = databaseById(source.control.value);
        if (!nameValue) throw Error('Informe um nome para a visualização.');
        if (database) {
          const config = {};
          if (layoutId === 'board') config.group_by = group.control.value;
          if (layoutId === 'calendar') config.calendar_date_field = date.control.value;
          const body = {name: nameValue, layout: layoutId, config};
          id = await saveDatabaseView(database, body, modal.keyFor([database.id, body]));
        } else {
          const body = {name: nameValue, layout: layoutId, projectId: project.control.value || null};
          id = (await createLinkedView({...body, idempotencyKey: modal.keyFor(body)}))?.id;
        }
      }
      if (!visible || destroyed || current !== entry || editor !== targetEditor || !id) {
        throw Error('Abra a página para inserir a visualização.');
      }
      if (!editor.insertLinkedView(id)) throw Error('Não foi possível inserir a visualização neste ponto.');
      modal.close();
      editorSlot?.querySelector('[role=textbox]')?.focus({preventScroll: true});
    });
    if (!form) return;
    choice.append(existingButton, createButton);
    existingFields.append(existing.wrapper);
    createFields.append(name.wrapper, layout.wrapper, project.wrapper, group.wrapper, date.wrapper);
    form.content.append(source.wrapper, sourceStatus, choice, existingFields, createFields);
    for (const control of [existing.control, layout.control, group.control, date.control]) control.addEventListener('change', update);
    source.control.addEventListener('change', () => {creating = false;updateSource();});
    name.control.addEventListener('input', update);
    const displaySources = () => fillOptions(source.control, [
      [NO_DATABASE, 'Tarefas'], ...databases.map(database => [database.id, database.name]),
    ], source.control.value);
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
    const menu = actions.querySelector('details[open]');
    if (menu && !menu.contains(event.target)) menu.open = false;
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
    sidebar = el('aside', 'workspace-pages__sidebar');
    sidebar.setAttribute('aria-label', 'Páginas do workspace');
    const head = el('div', 'workspace-pages__sidebar-head');
    treeToggle = button('Páginas', () => showMobileTree(!mobileTreeOpen), {glyph: 'chevron', className: 'workspace-pages__tree-toggle'});
    treeToggle.setAttribute('aria-expanded', 'false');
    refresh = button('Atualizar páginas', refreshIndex, {glyph: 'refresh', iconOnly: true, className: 'workspace-pages__icon-button'});
    head.append(el('strong', 'workspace-pages__sidebar-label', 'Páginas'), treeToggle, refresh);
    if (!readOnly) head.append(button('Nova página', () => openCreatePage(null), {glyph: 'plus', iconOnly: true, className: 'workspace-pages__icon-button'}));
    tree = el('nav', 'workspace-pages__tree');
    tree.setAttribute('aria-label', 'Hierarquia de páginas');
    databasesLink = button('Bases de dados', () => openDatabases(), {glyph:'table',className:'workspace-pages__databases'});
    sidebar.append(head, databasesLink, tree);
    pageMain = el('div', 'workspace-pages__main');
    databaseArea = el('section', 'workspace-pages__database-area');
    databaseArea.hidden = true;
    returnToPage = button('Voltar às páginas', () => closeDatabases(true), {className:'workspace-pages__button'});
    databaseMount = el('div');
    databaseArea.append(returnToPage, databaseMount);
    const bar = el('header', 'workspace-pages__toolbar');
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
    bar.append(breadcrumbs, actions);
    content = el('div', 'workspace-pages__content');
    pageMain.append(bar, content);
    shell.append(sidebar, pageMain, databaseArea);
    host.replaceChildren(shell);
    doc.addEventListener('pointerdown', dismissMenu);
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
      if (databaseMode) databaseManager?.setVisible(visible);
      if (!visible && modal && !modal.busy) modal.close();
      if (!visible && current?.state === 'dirty' && !composing) void save(current);
    },
    openPage(id) {
      navigate(id);
    },
    destroy() {
      if (destroyed) return;
      destroyed = true;
      modal?.close();
      shutdownEditor();
      databaseManager?.destroy();
      databaseListeners.clear();
      autosave?.dispose();
      doc.removeEventListener('pointerdown', dismissMenu);
      doc.removeEventListener('visibilitychange', refreshLinkedBases);
      win?.removeEventListener('beforeunload', guardDrafts);
      host.replaceChildren();
    },
  };
}
