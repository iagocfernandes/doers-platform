import {workspaceCalendar} from './workspace-calendar.js';
import {icon} from './ui.js';
import {sameWorkValue} from './work-autosave.js';
import {toneOf} from './work-cards.js';
import {matchesViewRule, sortViewTasks, viewLayouts} from './work-view-config.js';
import {workspaceTimeline} from './workspace-timeline.js';

export const workspaceViewLayouts = [...viewLayouts, ['gallery', 'Galeria'], ['timeline', 'Linha do tempo']];

const basePath = '/workspace-databases';
const pathTo = id => basePath + '/' + encodeURIComponent(id);
const types = [
  ['text', 'Texto'], ['number', 'Número'], ['select', 'Seleção'], ['multi_select', 'Seleção múltipla'],
  ['date', 'Data'], ['checkbox', 'Caixa de seleção'], ['relation', 'Relação'], ['url', 'URL'], ['email', 'E-mail'], ['phone_number', 'Telefone'],
];
const operators = [['equals', 'É igual a'], ['not_equals', 'É diferente de'], ['contains', 'Contém'], ['is_any_of', 'É uma das opções']];
const titleColumn = {id: 'title', name: 'Título', type: 'text'};
const systemColumns = [
  {id: 'created_at', name: 'Criado em', type: 'date'},
  {id: 'updated_at', name: 'Atualizado em', type: 'date'},
];
const pageSize = 50;
const array = value => Array.isArray(value) ? value : [];
const isChoice = type => type === 'select' || type === 'multi_select';
const fieldValue = (row, id) => row[id] ?? (row.values ?? row.property_values)?.[id];
const nameOrder = new Intl.Collator('pt-BR', {numeric: true, sensitivity: 'base'});
const titlesInOrder = rows => [...rows].sort((a, b) => nameOrder.compare(a.name, b.name));
const workspaceDate = new Intl.DateTimeFormat('sv-SE', {
  timeZone: 'America/Sao_Paulo', year: 'numeric', month: '2-digit', day: '2-digit',
});
const cleanDate = value => {
  if (typeof value !== 'string') return '';
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return value;
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '' : workspaceDate.format(date);
};
const makeMonth = date => new Date(workspaceDate.format(date).slice(0, 7) + '-01T12:00:00Z');
const shortDate = new Intl.DateTimeFormat('pt-BR', {dateStyle: 'short', timeZone: 'UTC'});
const columnsFor = db => [titleColumn, ...array(db.properties), ...systemColumns].map(column =>
  db.field_labels?.[column.id] ? {...column, name: db.field_labels[column.id]} : column);
const customProperty = (db, id) => array(db.properties).some(column => column.id === id);
const defaultConfig = db => ({
  filters: [], sort: [], visible_properties: ['title', ...array(db.properties).map(column => column.id)],
  group_by: null, calendar_date_field: null,
});

function formatValue(value, type, relationTitles = {}) {
  if (type === 'relation') return array(value).map(id => relationTitles[id] || 'Registro vinculado').join(', ');
  if (value === null || value === undefined || value === '') return '';
  if (type === 'checkbox') return value ? 'Sim' : 'Não';
  if (type === 'date') {
    const date = new Date(cleanDate(value) + 'T12:00:00Z');
    return Number.isNaN(date.getTime()) ? '' : shortDate.format(date);
  }
  return Array.isArray(value) ? value.join(', ') : String(value);
}

function valuesFromFilters(database, config) {
  const columns = new Map(array(database.properties).map(column => [column.id, column]));
  const values = new Map(), conflicts = new Set();
  for (const rule of array(config?.filters)) {
    if (rule?.operator !== 'equals') continue;
    const column = columns.get(rule.field), value = rule.value;
    if (!column) continue;
    const compatible = column.type === 'checkbox' ? typeof value === 'boolean'
      : column.type === 'number' ? typeof value === 'number' && Number.isFinite(value)
      : column.type === 'select' ? array(column.options).includes(value)
      : column.type === 'date' ? typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value)
      : ['text', 'email', 'url', 'phone_number'].includes(column.type) && typeof value === 'string';
    if (!compatible) continue;
    if (values.has(column.id) && !sameWorkValue(values.get(column.id), value)) conflicts.add(column.id);
    values.set(column.id, value);
  }
  return Object.fromEntries([...values].filter(([id]) => !conflicts.has(id)));
}

export function mountWorkspaceDatabases(host, {request, readOnly = false, onChange = () => {}, onAuth = () => {}, onOpenRecord, onOpenDatabase = null, beside = false} = {}) {
  const doc = host.ownerDocument;
  const databases = new Map(), views = new Map();
  let selected = null, selectedView = null, visible = false, started = false, destroyed = false;
  let loadingCatalog = false, catalogReady = false, catalogError = '';
  let rows = [], fetching = false, fetchOffset = 0, nextOffset = null, recordsError = '';
  let recordEpoch = 0, month = makeMonth(new Date()), dialog = null;
  let rail, main, live;
  const canEdit = item => !readOnly && item?.can_edit !== false;

  function element(tag, className = '', text = '') {
    const node = doc.createElement(tag);
    if (className) node.className = className;
    if (text) node.textContent = text;
    return node;
  }

  function button(label, action, {glyph, className = '', iconOnly = false} = {}) {
    const node = element('button', className);
    node.type = 'button';
    if (glyph) node.innerHTML = icon(glyph);
    if (iconOnly) {
      node.title = label;
      node.setAttribute('aria-label', label);
    } else node.append(element('span', '', label));
    node.addEventListener('click', action);
    return node;
  }

  function fail(error, fallback) {
    if (error?.status === 401 && !destroyed) onAuth();
    return error?.message || fallback;
  }

  function track(row, target) {
    if (!row?.id || !Number.isInteger(row.revision)) throw Error('A resposta não confirmou a alteração.');
    if ((target.get(row.id)?.revision || 0) <= row.revision) target.set(row.id, row);
    return row;
  }

  function consumeCatalog(result) {
    if (!Array.isArray(result?.databases) || !Array.isArray(result.views)) throw Error('Não foi possível conferir as bases de dados.');
    for (const [catalog, items] of [[databases, result.databases], [views, result.views]]) {
      const listed = new Set(items.map(item => item.id));
      for (const [id, item] of catalog) {
        if (item.restricted && !listed.has(id)) catalog.delete(id);
      }
    }
    for (const db of result.databases) track(db, databases);
    for (const view of result.views) track(view, views);
  }

  async function getCatalog({refresh = false} = {}) {
    if (loadingCatalog || destroyed || (catalogReady && !refresh)) return;
    loadingCatalog = true;
    catalogError = '';
    renderRail();
    if (!databases.has(selected)) render();
    try {
      const result = await request(basePath);
      if (destroyed) return;
      consumeCatalog(result);
      catalogReady = true;
    } catch (error) {
      if (!destroyed) catalogError = fail(error, 'Não foi possível carregar as bases de dados.');
    } finally {
      if (!destroyed) {
        loadingCatalog = false;
        renderRail();
        render();
      }
    }
  }

  function recordQuery(dbId, offset = 0) {
    return request(pathTo(dbId) + '/records?limit=' + pageSize + '&offset=' + offset);
  }

  async function fetchRecords(offset = 0) {
    const dbId = selected;
    if (!dbId || destroyed) return;
    const ticket = ++recordEpoch;
    fetching = true;
    fetchOffset = offset;
    recordsError = '';
    render();
    try {
      const result = await recordQuery(dbId, offset);
      if (destroyed || ticket !== recordEpoch || dbId !== selected) return;
      if (!Array.isArray(result?.rows)) throw Error('Não foi possível conferir os registros.');
      rows = [...new Map([...(offset ? rows : []), ...result.rows].map(row => [row.id, row])).values()];
      nextOffset = result.has_more && Number.isInteger(result.next_offset) && result.next_offset > offset ? result.next_offset : null;
    } catch (error) {
      if (!destroyed && ticket === recordEpoch) recordsError = fail(error, 'Não foi possível carregar os registros.');
    } finally {
      if (!destroyed && ticket === recordEpoch) {
        fetching = false;
        render();
        if (selectedView && nextOffset !== null && !recordsError) queueMicrotask(fetchViewRecords);
      }
    }
  }

  /** The person asked for a base: whoever has the navigation takes them there. */
  function go(id) {
    if (onOpenDatabase) onOpenDatabase(id);
    else if (visible) browse(id, true);
  }

  function browse(id, focus = false) {
    if (destroyed || selected === id) return;
    selected = id || null;
    selectedView = null;
    rows = [];
    nextOffset = null;
    fetching = false;
    recordsError = '';
    recordEpoch++;
    if (!started) return;
    renderRail();
    render();
    if (focus) main.querySelector('h1')?.focus({preventScroll: true});
    if (id) void fetchRecords();
  }

  function renderRail() {
    const current = rail.contains(doc.activeElement) ? doc.activeElement.dataset.workspaceDatabase : null;
    rail.replaceChildren();
    const list = element('ul');
    for (const db of titlesInOrder(databases.values())) {
      const li = element('li');
      const link = button(db.name, () => go(db.id), {glyph: 'table', className: 'workspace-db__rail-link'});
      link.dataset.workspaceDatabase = db.id;
      link.title = db.name;
      if (db.id === selected) link.setAttribute('aria-current', 'page');
      li.append(link);
      list.append(li);
    }
    if (list.childElementCount) rail.append(list);
    else rail.append(element('p', 'workspace-db__hint', loadingCatalog ? 'Carregando…' : 'Nenhuma base ainda.'));
    if (current) [...rail.querySelectorAll('button')].find(node => node.dataset.workspaceDatabase === current)?.focus({preventScroll: true});
  }

  function titleRoot(page, name) {
    const title = element('h1', '', name);
    title.tabIndex = -1;
    page.append(title);
  }

  function renderLanding(page) {
    titleRoot(page, 'Bases de dados');
    if (catalogError) {
      const error = element('p', 'workspace-db__notice', catalogError);
      error.setAttribute('role', 'alert');
      page.append(error, button('Tentar novamente', () => getCatalog({refresh: true}), {className: 'workspace-db__button'}));
      return;
    }
    if (loadingCatalog) {
      const loading = element('p', 'workspace-db__hint', 'Carregando bases de dados…');
      loading.setAttribute('role', 'status');
      page.append(loading);
      return;
    }
    if (selected) {
      page.append(element('p', 'workspace-db__hint', 'Esta base de dados está indisponível.'));
      return;
    }
    if (databases.size) {
      const items = element('ul', 'workspace-db__overview');
      for (const db of titlesInOrder(databases.values())) {
        const item = element('li');
        item.append(button(db.name, () => go(db.id), {glyph: 'table', className: 'workspace-db__overview-link'}));
        items.append(item);
      }
      page.append(items);
    } else {
      const empty = element('div', 'workspace-db__empty');
      const glyph = element('div', 'workspace-db__mark');
      glyph.innerHTML = icon('table');
      empty.append(glyph, element('h2', '', 'Nenhuma base de dados ainda'));
      empty.append(element('p', '', readOnly ? 'As bases compartilhadas vão aparecer aqui.' : 'Crie uma base com as propriedades e visualizações que seus registros precisam.'));
      page.append(empty);
    }
  }

  function selectView(id) {
    selectedView = id;
    month = makeMonth(new Date());
    render();
    [...main.querySelectorAll('[data-workspace-database-view]')].find(node => node.dataset.workspaceDatabaseView === (id || ''))?.focus({preventScroll: true});
    if (id && nextOffset !== null) void fetchViewRecords();
  }

  async function fetchViewRecords() {
    // Saved rules apply to every page of the same collection, including records beyond the first request.
    if (visible && selectedView && nextOffset !== null && !fetching && !recordsError) {
      await fetchRecords(nextOffset);
    }
  }

  function renderViewBar(page, db) {
    const toolbar = element('div', 'workspace-db__viewbar');
    const nav = element('nav', 'workspace-db__views');
    nav.setAttribute('aria-label', 'Visualizações da base');
    const tab = (id, title, glyph) => {
      const node = button(title, () => selectView(id), {glyph, className: 'workspace-db__tab'});
      node.dataset.workspaceDatabaseView = id || '';
      node.setAttribute('aria-pressed', String(selectedView === id));
      return node;
    };
    nav.append(tab(null, 'Todos os registros', 'table'));
    const dbViews = [...views.values()].filter(view => view.database_id === db.id);
    for (const view of titlesInOrder(dbViews)) nav.append(tab(view.id, view.name, ({gallery: 'table', timeline: 'calendar'})[view.layout] || view.layout));
    toolbar.append(nav);
    if (canEdit(db)) {
      const actions = element('div', 'workspace-db__view-actions');
      if (selectedView) actions.append(button('Editar visualização', () => editView(db, views.get(selectedView)), {glyph: 'sliders', className: 'workspace-db__button'}));
      if (!beside) actions.append(button('Nova visualização', () => editView(db), {glyph: 'plus', className: 'workspace-db__button'}));
      toolbar.append(actions);
    }
    page.append(toolbar);
  }

  function recordTitle(db, row) {
    if (readOnly && !onOpenRecord) return element('span', 'workspace-db__record-title', row.title);
    const open = onOpenRecord ? () => onOpenRecord(row, db) : () => editRecord(db, row);
    const node = button(row.title, open, {glyph: 'document', className: 'workspace-db__record-title'});
    node.dataset.workspaceRecord = row.id;
    return node;
  }

  /** Beside a conversation a choice changes in its own cell, without opening the record. */
  function choiceCell(db, row, column) {
    const value = fieldValue(row, column.id) || '';
    const {row: label, control} = select(column.name + ' de ' + row.title, [['', '—'], ...array(column.options).map(name => [name, name])], value);
    label.className = 'workspace-db__choice';
    if (value) label.classList.add('wc-pill', 'is-' + toneOf(value));
    control.dataset.workspaceChoice = row.id + ':' + column.id;
    control.addEventListener('change', async () => {
      const values = {[column.id]: control.value || null}, key = crypto.randomUUID();
      control.disabled = true;
      try {
        const {item} = await request(pathTo(db.id) + '/records/' + encodeURIComponent(row.id), {
          method: 'PATCH', body: {values, expected_revision: row.revision, idempotency_key: key},
        });
        if (destroyed) return;
        if (!item?.id || !Number.isInteger(item.revision)) throw Error('A resposta não confirmou o registro.');
        rows = rows.map(other => other.id === item.id ? item : other);
        recordMutation({kind: 'record', item});
        announce('Registro atualizado.');
      } catch (error) {
        if (destroyed) return;
        render();
        announce(error?.status === 409 ? 'Este registro mudou. Confira o valor atual e tente de novo.' : fail(error, 'Não foi possível salvar.'));
        if (error?.status === 409) void fetchRecords();
      }
      [...main.querySelectorAll('[data-workspace-choice]')].find(node => node.dataset.workspaceChoice === control.dataset.workspaceChoice)?.focus({preventScroll: true});
    });
    return label;
  }

  function showTable(viewport, db, columns, shown) {
    const wrap = element('div', 'workspace-db__scroll');
    const table = element('table', 'workspace-db__table');
    const heading = table.createTHead().insertRow();
    for (const column of columns) {
      const head = element('th');
      head.scope = 'col';
      if (!beside && canEdit(db) && customProperty(db, column.id)) {
        const action = button(column.name, () => editProperty(db, column), {glyph: 'edit', className: 'workspace-db__property'});
        action.setAttribute('aria-label', 'Editar propriedade ' + column.name);
        head.append(action);
      } else head.textContent = column.name;
      heading.append(head);
    }
    const body = table.createTBody();
    for (const row of shown) {
      const tr = body.insertRow();
      for (const column of columns) {
        const cell = tr.insertCell();
        if (column.id === 'title') cell.append(recordTitle(db, row));
        else if (beside && column.type === 'select' && canEdit(db) && canEdit(row)) cell.append(choiceCell(db, row, column));
        else cell.textContent = formatValue(fieldValue(row, column.id), column.type, row.relation_titles) || '—';
      }
    }
    wrap.append(table);
    viewport.append(wrap);
  }

  function showList(db, columns, shown, gallery = false) {
    const list = element('ul', 'workspace-db__list' + (gallery ? ' workspace-db__gallery' : ''));
    for (const row of shown) {
      const li = element('li');
      li.append(recordTitle(db, row));
      const fields = element('div', 'workspace-db__meta');
      for (const column of columns) {
        if (column.id === 'title') continue;
        const value = formatValue(fieldValue(row, column.id), column.type, row.relation_titles);
        if (value !== '') fields.append(element('span', '', column.name + ' · ' + value));
      }
      if (fields.childElementCount) li.append(fields);
      list.append(li);
    }
    return list;
  }

  function showBoard(viewport, db, view, columns, shown) {
    const column = columnsFor(db).find(prop => prop.id === view.config?.group_by);
    if (!column) {
      viewport.append(showList(db, columns, shown));
      return;
    }
    const groups = new Map((column.type === 'select' ? array(column.options) : []).map(option => [option, []]));
    for (const row of shown) {
      const key = formatValue(fieldValue(row, column.id), column.type, row.relation_titles) || 'Sem valor';
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(row);
    }
    const board = element('div', 'workspace-db__board');
    for (const [name, group] of groups) {
      const lane = element('section');
      lane.append(element('h2', '', name), showList(db, columns.filter(prop => prop.id !== column.id), group));
      board.append(lane);
    }
    viewport.append(board);
  }

  function showCalendar(viewport, db, view, columns, shown) {
    const dateField = view.config?.calendar_date_field || 'created_at';
    if (!columnsFor(db).some(prop => prop.id === dateField && prop.type === 'date')) {
      viewport.append(showList(db, columns, shown));
      return;
    }
    viewport.append(workspaceCalendar(doc, shown, {
      month, onMonthChange: updated => {month = updated;},
      dateOf: row => fieldValue(row, dateField),
      renderRecord(row) {
        const entry = element('div', 'workspace-db__calendar-record');
        entry.append(recordTitle(db, row));
        for (const column of columns) {
          if (column.id === 'title' || column.id === dateField) continue;
          const value = formatValue(fieldValue(row, column.id), column.type, row.relation_titles);
          if (value) entry.append(element('span', '', value));
        }
        return entry;
      },
    }));
  }

  function recordsPanel(page, db, view) {
    const box = element('div', 'workspace-db__records');
    const visibleFields = array(view?.config?.visible_properties);
    const definitions = new Map(columnsFor(db).map(column => [column.id, column]));
    const columns = [...new Set(['title', ...(visibleFields.length ? visibleFields : array(db.properties).map(column => column.id))])]
      .map(id => definitions.get(id)).filter(Boolean);
    const rules = array(view?.config?.filters), order = array(view?.config?.sort);
    const eligible = row => rules.every(rule => matchesViewRule({...row, property_values: row.values ?? row.property_values}, rule));
    const visibleRows = rows.filter(eligible);
    let shown = visibleRows;
    if (order.length) {
      const sorted = sortViewTasks(visibleRows.map(row => ({...row, property_values: row.values ?? row.property_values})), order);
      shown = sorted;
    }
    if (!fetching || shown.length) {
      if (view?.layout === 'list' || view?.layout === 'gallery') box.append(showList(db, columns, shown, view.layout === 'gallery'));
      else if (view?.layout === 'board') showBoard(box, db, view, columns, shown);
      else if (view?.layout === 'calendar') showCalendar(box, db, view, columns, shown);
      else if (view?.layout === 'timeline') box.append(workspaceTimeline(doc, shown, {
        startField: view.config?.calendar_date_field || 'created_at', endField: view.config?.timeline_end_field,
        valueOf: fieldValue, recordLabel: row => recordTitle(db, row),
      }));
      else showTable(box, db, columns, shown);
    }
    if (!shown.length && !fetching && !recordsError && (nextOffset === null || !view)) {
      box.append(element('p', 'workspace-db__hint workspace-db__no-records', view ? 'Nenhum registro nesta visualização.' : 'Nenhum registro ainda.'));
    }
    if (fetching) {
      const loading = element('p', 'workspace-db__hint', 'Carregando registros…');
      loading.setAttribute('role', 'status');
      box.append(loading);
    } else if (recordsError) {
      const warning = element('p', 'workspace-db__notice', recordsError);
      warning.setAttribute('role', 'alert');
      box.append(warning, button('Tentar novamente', async () => {
        await fetchRecords(nextOffset || 0);
        if (selectedView) await fetchViewRecords();
      }, {className: 'workspace-db__button'}));
    } else if (nextOffset !== null && !view) box.append(button('Mostrar mais', () => fetchRecords(nextOffset), {className: 'workspace-db__button'}));
    page.append(box);
  }

  function render() {
    const page = element('section', 'workspace-db__page');
    const db = databases.get(selected);
    if (!db) {
      renderLanding(page);
      main.replaceChildren(page);
      return;
    }
    const header = element('div', 'workspace-db__header');
    const heading = element('div');
    heading.append(button('Bases de dados', () => go(null), {className: 'workspace-db__crumb'}));
    titleRoot(heading, db.name);
    if (db.description) heading.append(element('p', 'workspace-pages__database-description', db.description));
    header.append(heading);
    if (canEdit(db)) header.append(button('Renomear base', () => editDatabase(db), {glyph: 'edit', iconOnly: true, className: 'workspace-db__button'}));
    page.append(header);

    renderViewBar(page, db);
    if (canEdit(db)) {
      const controls = element('div', 'workspace-db__record-actions');
      // The shape of the base changes in the workspace; beside a conversation there is only its content.
      if (!beside) controls.append(button('Adicionar propriedade', () => editProperty(db), {glyph: 'plus', className: 'workspace-db__button'}));
      controls.append(
        button('Novo registro', () => editRecord(db), {glyph: 'plus', className: 'workspace-db__primary'}),
      );
      page.append(controls);
    } else page.append(element('p', 'workspace-db__hint workspace-db__readonly', 'Somente leitura'));
    recordsPanel(page, db, views.get(selectedView));
    main.replaceChildren(page);
  }

  function controlField(label, control) {
    const row = element('label', 'workspace-db__field');
    row.append(element('span', '', label), control);
    return {row, control};
  }

  function input(label, value = '', {type = 'text', maxLength, required = false} = {}) {
    const field = element('input');
    field.type = type;
    field.value = value ?? '';
    field.required = required;
    if (maxLength) field.maxLength = maxLength;
    if (type === 'number') field.step = 'any';
    return controlField(label, field);
  }

  function select(label, choices, value = '', {required = false, multiple = false} = {}) {
    const field = element('select');
    field.required = required;
    field.multiple = multiple;
    for (const [id, name] of choices) {
      const option = element('option', '', name);
      option.value = id;
      option.selected = multiple ? array(value).includes(id) : id === value;
      field.append(option);
    }
    if (multiple) field.size = Math.min(Math.max(2, choices.length), 5);
    return controlField(label, field);
  }

  function valueControl(column, value, label = column.name, relationTitles = {}) {
    if (column.type === 'relation') {
      const ids = array(value);
      const result = select(label, ids.map(id => [id, relationTitles[id] || 'Registro vinculado']), ids, {multiple: true});
      const status = element('span', 'workspace-db__hint');
      status.setAttribute('role', 'status');
      result.row.append(status);
      let loading = false, loaded = false;
      async function load() {
        if (loading || loaded || destroyed) return;
        loading = true;
        status.textContent = 'Carregando registros…';
        try {
          const choices = new Map();
          let offset = 0;
          do {
            const page = await recordQuery(column.target_database_id, offset);
            if (destroyed || !result.row.isConnected) return;
            for (const row of page.rows) choices.set(row.id, row.title);
            if (!page.has_more) break;
            if (!Number.isInteger(page.next_offset) || page.next_offset <= offset) throw Error('Paginação inválida.');
            offset = page.next_offset;
          } while (true);
          const chosen = new Set([...result.control.selectedOptions].map(option => option.value));
          result.control.replaceChildren(...Array.from(choices, ([id, title]) => {
            const option = element('option', '', title);
            option.value = id;
            option.selected = chosen.has(id);
            return option;
          }));
          result.control.size = Math.min(5, Math.max(2, choices.size));
          status.textContent = choices.size ? '' : 'A base relacionada ainda está vazia.';
          loaded = true;
        } catch (error) {
          status.textContent = fail(error, 'Falha ao carregar registros. Selecione o campo para tentar novamente.');
        } finally { loading = false; }
      }
      result.control.addEventListener('focus', load);
      result.control.addEventListener('click', load);
      return {...result, get: () => [...result.control.selectedOptions].map(option => option.value)};
    }
    if (column.type === 'checkbox') {
      const field = element('input');
      field.type = 'checkbox';
      field.checked = Boolean(value);
      const result = controlField(label, field);
      result.row.classList.add('workspace-db__check-field');
      return {...result, get: () => field.checked};
    }
    if (isChoice(column.type)) {
      const choices = array(column.options).map(choice => [choice, choice]);
      const multi = column.type === 'multi_select';
      const result = select(label, multi ? choices : [['', 'Sem valor'], ...choices], value || '', {multiple: multi});
      return {...result, get: () => multi ? [...result.control.selectedOptions].map(option => option.value) : result.control.value || null};
    }
    const type = ({date: 'date', number: 'number', url: 'url', email: 'email', phone_number: 'tel'})[column.type] || 'text';
    const shown = type === 'date' ? cleanDate(value) : value;
    const result = input(label, shown, {type, maxLength: type === 'text' ? 2000 : undefined});
    return {...result, get: () => {
      const raw = result.control.value.trim();
      if (!raw) return null;
      return type === 'number' ? Number(raw) : raw;
    }};
  }

  function announce(text) {
    live.textContent = text;
  }

  function openForm(title, submitLabel, {submit, updateBasis, initial, afterSubmit}) {
    if (dialog || destroyed || readOnly) return null;
    const previousFocus = doc.activeElement;
    const modal = element('dialog', 'workspace-db__dialog');
    modal.setAttribute('aria-label', title);
    const form = element('form');
    const fields = element('fieldset', 'workspace-db__fields');
    const status = element('p', 'workspace-db__form-status');
    status.setAttribute('role', 'alert');
    const footer = element('div', 'workspace-db__form-actions');
    const operationKeys = new Map();
    let pending = false, conflict = false, closed = false;
    const close = () => {
      if (closed) return;
      closed = true;
      if (modal.open) modal.close?.();
      modal.remove();
      dialog = null;
      if (previousFocus?.isConnected) previousFocus.focus({preventScroll: true});
      else if (visible) {
        const labels = ['workspaceRecord', 'workspaceDatabaseView', 'workspaceDatabase'];
        const field = labels.find(key => previousFocus?.dataset[key] !== undefined);
        const target = [...host.querySelectorAll('button')].find(node => field
          ? node.dataset[field] === previousFocus.dataset[field]
          : (node.getAttribute('aria-label') || node.textContent) === (previousFocus?.getAttribute('aria-label') || previousFocus?.textContent));
        (target || main.querySelector('h1'))?.focus({preventScroll: true});
      }
    };
    const cancel = button('Cancelar', close, {className: 'workspace-db__button'});
    const confirm = element('button', 'workspace-db__primary', submitLabel);
    confirm.type = 'submit';
    const rebase = button('Usar versão atual como base', async () => {
      if (pending || !updateBasis) return;
      setPending(true);
      try {
        await updateBasis();
        conflict = false;
        status.textContent = 'Versão atual carregada. Revise seu rascunho e salve novamente.';
      } catch (error) {
        if (!destroyed) status.textContent = fail(error, 'Não foi possível carregar a versão atual.');
      } finally {setPending(false);}
    }, {className: 'workspace-db__button'});
    rebase.hidden = true;
    function setPending(value) {
      pending = value;
      fields.disabled = cancel.disabled = rebase.disabled = value;
      confirm.disabled = value || conflict;
      rebase.hidden = !conflict;
      confirm.textContent = value ? 'Salvando…' : submitLabel;
    }
    const send = (path, method, values) => {
      const signature = JSON.stringify([path, method, values]);
      if (!operationKeys.has(signature)) operationKeys.set(signature, crypto.randomUUID());
      return request(path, {method, body: {...values, idempotency_key: operationKeys.get(signature)}});
    };
    footer.append(cancel, confirm);
    form.append(element('h2', '', title), fields, status, rebase, footer);
    modal.append(form);
    form.addEventListener('submit', async event => {
      event.preventDefault();
      if (pending || conflict || destroyed) return;
      setPending(true);
      status.textContent = '';
      try {
        const done = await submit(send);
        close();
        if (!destroyed && done) announce(done);
        if (!destroyed) afterSubmit?.();
      } catch (error) {
        if (destroyed || closed) return;
        const schemaConflict = error?.code === 'workspace_database_schema_conflict';
        conflict = Boolean(error?.status === 409 && updateBasis && !schemaConflict);
        status.textContent = schemaConflict ? 'Esta alteração é incompatível com valores ou visualizações existentes.'
          : conflict ? 'Este item mudou. Atualize a versão antes de aplicar o rascunho.' : fail(error, 'Não foi possível salvar.');
      } finally {setPending(false);}
    });
    modal.addEventListener('cancel', event => {
      event.preventDefault();
      if (!pending) close();
    });
    modal.addEventListener('click', event => {if (event.target === modal && !pending) close();});
    dialog = {close, get pending() {return pending;}};
    fields.append(...initial);
    (visible ? host : doc.body).append(modal);
    if (typeof modal.showModal === 'function') modal.showModal();
    else modal.setAttribute('open', '');
    fields.querySelector('input:not([type=checkbox]), select, textarea')?.focus();
    return dialog;
  }

  async function latestCatalog(target, map) {
    const result = await request(basePath);
    if (destroyed) throw Error('O espaço mudou.');
    consumeCatalog(result);
    if (!map.has(target)) throw Error('O item está indisponível.');
    return map.get(target);
  }

  async function latestRecord(dbId, rowId) {
    let offset = 0;
    while (!destroyed) {
      const result = await recordQuery(dbId, offset);
      const row = array(result.rows).find(item => item.id === rowId);
      if (row) return row;
      if (!result.has_more || !Number.isInteger(result.next_offset) || result.next_offset <= offset) break;
      offset = result.next_offset;
    }
    throw Error('O registro está indisponível.');
  }

  function recordMutation(action) {
    if (destroyed) return;
    onChange(action);
    renderRail();
    render();
  }

  function editDatabase(db) {
    const name = input('Nome', db?.name, {required: true, maxLength: 160});
    const description = controlField('Descrição', element('textarea'));
    description.control.value = db?.description || '';
    description.control.maxLength = 8000;
    description.control.rows = 3;
    let basis = db;
    openForm(db ? 'Renomear base' : 'Nova base', db ? 'Salvar base' : 'Criar base', {
      initial: [name.row, description.row],
      updateBasis: db ? async () => {basis = await latestCatalog(db.id, databases);} : null,
      submit: async send => {
        const title = name.control.value.trim();
        if (!title) throw Error('Informe um nome para a base.');
        const text = description.control.value.trim();
        const values = {};
        if (title !== db?.name) values.name = title;
        if (text !== (db?.description || '')) values.description = text || null;
        if (!Object.keys(values).length) return;
        if (basis) values.expected_revision = basis.revision;
        const {item} = await send(basis ? pathTo(basis.id) : basePath, basis ? 'PATCH' : 'POST', values);
        if (destroyed) return;
        track(item, databases);
        recordMutation({kind: 'database', item});
        if (!db) go(item.id);
        return db ? 'Base atualizada.' : 'Base criada.';
      },
    });
  }

  function editProperty(db, column) {
    const name = input('Nome', column?.name, {required: true, maxLength: 160});
    const type = select('Tipo', types, column?.type || 'text');
    const options = controlField('Opções (uma por linha)', element('textarea'));
    options.control.value = array(column?.options).join('\n');
    options.control.rows = 4;
    const target = select('Base relacionada', titlesInOrder(databases.values()).map(item => [item.id, item.name]), column?.target_database_id || db.id);
    const update = () => {
      options.row.hidden = !isChoice(type.control.value);
      target.row.hidden = type.control.value !== 'relation';
    };
    type.control.addEventListener('change', update);
    update();
    let basis = db;
    const id = column?.id || crypto.randomUUID();
    openForm(column ? 'Editar propriedade' : 'Adicionar propriedade', 'Salvar propriedade', {
      initial: [name.row, type.row, options.row, target.row],
      updateBasis: async () => {basis = await latestCatalog(db.id, databases);},
      submit: async send => {
        const newName = name.control.value.trim();
        if (!newName) throw Error('Informe um nome para a propriedade.');
        const newType = type.control.value;
        const choices = isChoice(newType) ? [...new Set(options.control.value.split(/\r?\n/).map(value => value.trim()).filter(Boolean))] : [];
        const property = {id, name: newName, type: newType, options: choices};
        if (newType === 'relation') property.target_database_id = target.control.value;
        const current = array(basis.properties).find(prop => prop.id === id);
        if (column && !current) throw Error('Esta propriedade está indisponível.');
        const patch = column ? Object.fromEntries(Object.entries(property).filter(([key, value]) => !sameWorkValue(value, column[key]))) : property;
        if (!Object.keys(patch).length) return;
        const merged = {...current, ...patch};
        if (merged.type !== 'relation') delete merged.target_database_id;
        const updated = current ? basis.properties.map(pr => pr.id === id ? merged : pr) : [...array(basis.properties), property];
        const {item} = await send(pathTo(db.id), 'PATCH', {expected_revision: basis.revision, properties: updated});
        if (destroyed) return;
        track(item, databases);
        recordMutation({kind: 'database', item});
        return 'Propriedade salva.';
      },
    });
  }

  function editRecord(db, record, {prefill = {}, onCreated} = {}) {
    let created;
    const title = input('Título', record?.title, {required: true, maxLength: 160});
    const properties = array(db.properties).map(column => ({
      column, field: valueControl(column, record ? fieldValue(record, column.id) : prefill[column.id], column.name, record?.relation_titles),
    }));
    const initialValues = Object.fromEntries(properties.map(({column, field}) => [column.id, field.get()]));
    let basis = record;
    return openForm(record ? 'Editar registro' : 'Novo registro', record ? 'Salvar registro' : 'Criar registro', {
      initial: [title.row, ...properties.map(({field}) => field.row)],
      afterSubmit: () => {if (created) onCreated?.(created);},
      updateBasis: record ? async () => {basis = await latestRecord(db.id, record.id);} : null,
      submit: async send => {
        const titleValue = title.control.value.trim();
        if (!titleValue) throw Error('Informe um título para o registro.');
        const values = {};
        for (const {column, field} of properties) {
          const value = field.get();
          if (record ? !sameWorkValue(value, initialValues[column.id]) : value !== null) values[column.id] = value;
        }
        const body = record ? {} : {title: titleValue};
        if (record && titleValue !== record.title) body.title = titleValue;
        if (Object.keys(values).length) body.values = values;
        if (record && !Object.keys(body).length) return;
        if (record) body.expected_revision = basis.revision;
        const path = pathTo(db.id) + '/records' + (record ? '/' + encodeURIComponent(record.id) : '');
        const {item} = await send(path, record ? 'PATCH' : 'POST', body);
        if (destroyed) return;
        if (!item?.id || !Number.isInteger(item.revision)) throw Error('A resposta não confirmou o registro.');
        if (selected === db.id) {
          rows = record ? rows.map(row => row.id === item.id ? item : row) : [item, ...rows.filter(row => row.id !== item.id)];
          if (fetching) void fetchRecords(fetchOffset);
        }
        if (!record) created = item;
        recordMutation({kind: 'record', item});
        return record ? 'Registro atualizado.' : 'Registro criado.';
      },
    });
  }

  function ruleEditor(columns, rule, remove) {
    const fields = columns.map(column => [column.id, column.name]);
    const field = select('Propriedade do filtro', fields, rule?.field || columns[0].id);
    const operator = select('Operador', operators, rule?.operator || 'equals');
    const ruleRow = element('div', 'workspace-db__rule');
    const target = element('div', 'workspace-db__rule-value');
    const erase = button('Remover filtro', remove, {glyph: 'close', iconOnly: true, className: 'workspace-db__button'});
    let value;
    const update = initial => {
      const column = columns.find(col => col.id === field.control.value) || columns[0];
      const anyOf = operator.control.querySelector('[value="is_any_of"]');
      anyOf.disabled = column.type !== 'select';
      if (anyOf.disabled && operator.control.value === 'is_any_of') operator.control.value = 'equals';
      const canContain = ['text', 'url', 'email', 'phone_number', 'multi_select'].includes(column.type);
      operator.control.querySelector('[value="contains"]').disabled = !canContain;
      if (!canContain && operator.control.value === 'contains') operator.control.value = 'equals';
      const type = operator.control.value === 'is_any_of' ? 'multi_select' : operator.control.value === 'contains'
        ? (column.type === 'multi_select' ? 'select' : 'text') : column.type;
      const shown = ['multi_select', 'relation'].includes(type) && typeof initial === 'string' ? initial.split(',') : initial;
      value = valueControl({...column, type}, shown, 'Valor do filtro');
      target.replaceChildren(value.row);
    };
    field.control.addEventListener('change', () => update(null));
    operator.control.addEventListener('change', () => update(null));
    update(rule?.value);
    ruleRow.append(field.row, operator.row, target, erase);
    return {row: ruleRow, get() {
      const expected = value.get();
      if (operator.control.value === 'contains' && !expected) throw Error('Informe o valor que o filtro deve procurar.');
      if (operator.control.value === 'is_any_of') {
        if (!expected.length) throw Error('Escolha pelo menos uma opção para o filtro.');
        return {field: field.control.value, operator: 'is_any_of', value: expected};
      }
      const normalized = Array.isArray(expected) ? expected.join(',') : expected;
      return {field: field.control.value, operator: operator.control.value, value: normalized};
    }};
  }

  function sortEditor(columns, sort, remove) {
    const field = select('Propriedade da ordenação', columns.map(column => [column.id, column.name]), sort?.field || columns[0].id);
    const direction = select('Direção', [['asc', 'Crescente'], ['desc', 'Decrescente']], sort?.direction || 'asc');
    const ruleRow = element('div', 'workspace-db__rule workspace-db__sort');
    ruleRow.append(field.row, direction.row, button('Remover ordenação', remove, {
      glyph: 'close', iconOnly: true, className: 'workspace-db__button',
    }));
    return {row: ruleRow, get: () => ({field: field.control.value, direction: direction.control.value})};
  }

  function ruleSection(label, addLabel, editor, initial) {
    const section = element('section', 'workspace-db__rule-section');
    const items = element('div', 'workspace-db__rule-items');
    const rows = [];
    function add(config) {
      const field = editor(config, () => {
        rows.splice(rows.indexOf(field), 1);
        field.row.remove();
      });
      rows.push(field);
      items.append(field.row);
      return field;
    }
    section.append(element('h3', '', label), items, button(addLabel, () => {
      add().row.querySelector('select')?.focus();
    }, {glyph: 'plus', className: 'workspace-db__button'}));
    for (const config of initial) add(config);
    return {section, get: () => rows.map(row => row.get())};
  }

  function viewFields(db, view) {
    const config = {...defaultConfig(db), ...view?.config};
    if (!array(config.visible_properties).length) config.visible_properties = defaultConfig(db).visible_properties;
    const columns = columnsFor(db);
    const layout = select('Formato', workspaceViewLayouts, view?.layout || 'table');
    const groupOptions = columns.map(({id, name}) => [id, name]);
    const calendarOptions = columns.filter(column => column.type === 'date').map(({id, name}) => [id, name]);
    const group = select('Agrupar por', [['', 'Selecione uma propriedade'], ...groupOptions], config.group_by || '');
    const date = select('Propriedade de data', calendarOptions, config.calendar_date_field || 'created_at');
    const end = select('Propriedade de fim', [['', 'Sem data de fim'], ...calendarOptions], config.timeline_end_field || '');
    const update = () => {
      group.row.hidden = !(group.control.required = layout.control.value === 'board');
      date.row.hidden = !(date.control.required = ['calendar', 'timeline'].includes(layout.control.value));
      end.row.hidden = layout.control.value !== 'timeline';
    };
    layout.control.addEventListener('change', update);
    update();

    const visibility = element('fieldset', 'workspace-db__visibility');
    visibility.append(element('legend', '', 'Propriedades visíveis'));
    const visibilityChecks = columns.filter(column => column.id !== 'title').map(column => {
      const input = element('input');
      input.type = 'checkbox';
      input.checked = !array(config.visible_properties).length || config.visible_properties.includes(column.id);
      const field = controlField('Mostrar ' + column.name, input);
      field.row.classList.add('workspace-db__check-field');
      visibility.append(field.row);
      return {column, input};
    });
    if (!visibilityChecks.length) visibility.hidden = true;
    const filterColumns = columns.map(column => systemColumns.some(system => system.id === column.id) ? {...column, type: 'text'} : column);
    const filters = ruleSection('Filtros', 'Adicionar filtro', (rule, remove) => ruleEditor(filterColumns, rule, remove), array(config.filters));
    const sort = ruleSection('Ordenação', 'Adicionar ordenação', (rule, remove) => sortEditor(columns, rule, remove), array(config.sort));
    return {
      config,
      controls: [layout.row, group.row, date.row, end.row, visibility, filters.section, sort.section],
      focusSection(section) {
        const target = {filters: filters.section, sort: sort.section}[section];
        target?.querySelector(':scope > button')?.focus();
      },
      get() {
        const viewLayout = layout.control.value;
        const conditions = filters.get();
        const order = sort.get();
        if (conditions.length > 20) throw Error('Use até 20 filtros por visualização.');
        if (order.length > 3) throw Error('Use até três propriedades na ordenação.');
        if (new Set(order.map(item => item.field)).size !== order.length) throw Error('Use cada propriedade apenas uma vez na ordenação.');
        return {
          layout: viewLayout,
          config: {
            filters: conditions, sort: order,
            visible_properties: ['title', ...visibilityChecks.filter(item => item.input.checked).map(item => item.column.id)],
            group_by: viewLayout === 'board' ? group.control.value : null,
            calendar_date_field: ['calendar', 'timeline'].includes(viewLayout) ? date.control.value : 'created_at',
            ...(viewLayout === 'timeline' ? {timeline_end_field: end.control.value || null} : {}),
          },
        };
      },
    };
  }

  function editView(db, view) {
    const fields = viewFields(db, view);
    const name = input('Nome', view?.name, {required: true, maxLength: 160});
    let basis = view;
    openForm(view ? 'Editar visualização' : 'Nova visualização', view ? 'Salvar visualização' : 'Criar visualização', {
      initial: [name.row, ...fields.controls],
      updateBasis: view ? async () => {basis = await latestCatalog(view.id, views);} : null,
      submit: async send => {
        const viewName = name.control.value.trim();
        if (!viewName) throw Error('Informe um nome para a visualização.');
        const {layout: viewLayout, config: nextConfig} = fields.get();
        const {config} = fields;
        const values = {name: viewName, layout: viewLayout, config: nextConfig};
        if (view) {
          if (viewName === view.name) delete values.name;
          if (viewLayout === view.layout) delete values.layout;
          const custom = Object.fromEntries(Object.entries(nextConfig).filter(([key, value]) => !sameWorkValue(value, config[key])));
          if (Object.keys(custom).length) values.config = {...(basis.config || config), ...custom};
          else delete values.config;
          if (!Object.keys(values).length) return;
          values.expected_revision = basis.revision;
        }
        if (values.config && sameWorkValue(values.config.visible_properties, defaultConfig(db).visible_properties)) {
          values.config.visible_properties = [];
        }
        const path = pathTo(db.id) + '/views' + (view ? '/' + encodeURIComponent(view.id) : '');
        const {item} = await send(path, view ? 'PATCH' : 'POST', values);
        if (destroyed) return;
        track(item, views);
        if (selected === db.id) selectedView = item.id;
        recordMutation({kind: 'view', item});
        void fetchViewRecords();
        return view ? 'Visualização atualizada.' : 'Visualização criada.';
      },
    });
  }

  function start() {
    started = true;
    const shell = element('div', beside ? 'workspace-db is-beside' : 'workspace-db');
    const sidebar = element('aside', 'workspace-db__sidebar');
    const header = element('div', 'workspace-db__sidebar-head');
    header.append(element('strong', '', 'Bases de dados'));
    header.append(button('Atualizar bases', () => getCatalog({refresh: true}), {
      glyph: 'refresh', iconOnly: true, className: 'workspace-db__icon-button',
    }));
    if (!readOnly) header.append(button('Nova base', () => editDatabase(), {
      glyph: 'plus', iconOnly: true, className: 'workspace-db__icon-button',
    }));
    rail = element('nav', 'workspace-db__rail');
    rail.setAttribute('aria-label', 'Bases de dados');
    sidebar.append(header, rail);
    main = element('div', 'workspace-db__main');
    live = element('p', 'workspace-db__saved');
    live.setAttribute('role', 'status');
    shell.append(sidebar, main, live);
    host.replaceChildren(shell);
  }

  host.hidden = true;
  return {
    setVisible(show) {
      if (destroyed) return;
      const opening = Boolean(show) && !visible;
      visible = Boolean(show);
      host.hidden = !visible;
      if (visible && !started) start();
      if (visible) {
        void getCatalog({refresh: opening});
        if (selected && (opening || !rows.length) && !fetching) void fetchRecords();
        else if (selectedView) void fetchViewRecords();
      }
    },
    openDatabase(id) {
      browse(id || null, true);
    },
    createDatabase() {
      if (destroyed || readOnly) return;
      if (!started) start();
      editDatabase();
    },
    async editDatabase(id) {
      if (destroyed || readOnly) return;
      if (!started) start();
      if (!databases.has(id)) await getCatalog({refresh: true});
      if (canEdit(databases.get(id))) editDatabase(databases.get(id));
    },
    async refresh() {
      if (destroyed || !visible) return;
      await getCatalog({refresh: true});
      if (selected) await fetchRecords(fetchOffset);
    },
    createRecord(database, config, onCreated) {
      if (destroyed || !canEdit(database) || dialog) return false;
      if (!started) start();
      track(database, databases);
      return Boolean(editRecord(database, null, {prefill: valuesFromFilters(database, config), onCreated}));
    },
    viewFields,
    valueControl,
    formatValue,
    destroy() {
      if (destroyed) return;
      destroyed = true;
      dialog?.close();
      host.replaceChildren();
    },
  };
}
