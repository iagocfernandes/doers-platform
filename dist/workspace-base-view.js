import {icon} from './ui.js';
import {sameWorkValue} from './work-autosave.js';
import {matchesViewRule, sortViewTasks, viewLayouts} from './work-view-config.js';
import {coverOf} from './workspace-appearance.js';
import {workspaceCalendar} from './workspace-calendar.js';
import {createDrag} from './workspace-drag.js';
import {workspaceTimeline} from './workspace-timeline.js';
import {createValues, dayOf, toneOfOption, typeGlyph, valueText} from './workspace-values.js';

export const baseLayouts = [...viewLayouts, ['gallery', 'Galeria'], ['timeline', 'Linha do tempo']];
export const layoutGlyph = layout => ({table: 'table', list: 'list', board: 'board', calendar: 'calendar', gallery: 'gallery', timeline: 'timeline'})[layout] || 'table';
export const blankRecord = 'Nova página';

const list = value => Array.isArray(value) ? value : [];
const systemColumns = [{id: 'created_at', name: 'Criado em', type: 'date'}, {id: 'updated_at', name: 'Atualizado em', type: 'date'}];
export const columnsOf = database => [{id: 'title', name: 'Nome', type: 'title'}, ...list(database.properties), ...systemColumns]
  .map(column => database.field_labels?.[column.id] ? {...column, name: database.field_labels[column.id]} : column);
export const valueOf = (row, id) => row[id] ?? row.values?.[id];
/** A record as the screen uses it: the answers call its values by two names. */
export const asRecord = ({property_values: values, ...row}) => ({...row, values: row.values ?? values ?? {}});
const forRules = row => ({...row, property_values: row.values});

/** The columns a view shows, in its order. */
export function shownColumns(database, config) {
  const all = columnsOf(database), chosen = list(config?.visible_properties);
  const ids = chosen.length ? chosen : ['title', ...list(database.properties).map(column => column.id)];
  return [...new Set(ids.includes('title') ? ids : ['title', ...ids])].map(id => all.find(column => column.id === id)).filter(Boolean);
}

/** The values a new record starts with, so that it shows in the view where it was made. */
export function startingValues(database, config) {
  const values = {}, never = new Set();
  for (const {field, operator, value} of list(config?.filters)) {
    const property = list(database.properties).find(each => each.id === field);
    if (!property || operator !== 'equals') continue;
    const fits = {checkbox: typeof value === 'boolean', number: typeof value === 'number', select: list(property.options).includes(value),
      date: typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value)}[property.type] ?? (['text', 'email', 'url', 'phone_number'].includes(property.type) && typeof value === 'string' && value !== '');
    if (!fits) continue;
    if (field in values && !sameWorkValue(values[field], value)) never.add(field);
    values[field] = value;
  }
  return Object.fromEntries(Object.entries(values).filter(([field]) => !never.has(field)));
}

/** Applies the rules of a view to records that came without them. */
export function arranged(rows, config) {
  const rules = list(config?.filters), sort = list(config?.sort);
  const shown = rows.filter(row => rules.every(rule => matchesViewRule(forRules(row), rule)));
  return sort.length ? sortViewTasks(shown.map(forRules), sort, undefined, true) : shown;
}

/** The records of a base in one of its views. The same for a page that shows it and for the screen of the base.
 *  `ctx` has what the workspace shares (menus, images, requests, catalogue); `configure(changes)` keeps a change of the view, `scope()` says whose
 *  order the records follow, `reload()` reads them again and `ask(column, anchor, action)` opens what the tools have for a column. */
export function createBaseView(host, ctx, {configure, scope, reload, ask, editable = () => true}) {
  const {el, button, menus} = ctx, doc = host.ownerDocument, win = doc.defaultView;
  const queues = new Map();
  let state = null, waiting = null, dead = false, month = null, focusOn = null, resizing = false;
  const body = el('div', 'ws-base');
  host.append(body);
  const canChange = row => !ctx.readOnly && row.can_edit !== false && ctx.canEdit(state.database);
  const canShape = () => !ctx.readOnly && ctx.canEdit(state.database) && editable();
  const live = () => !dead && state;

  const values = createValues({
    host: ctx.host, el, button, menus, recordsOf: ctx.recordsOf, openRecord: id => ctx.open({id}),
    saveOptions: async (property, options) => {
      const saved = await ctx.saveDatabase(state.database, latest => ({properties: latest.properties.map(each => each.id === property.id ? {...each, options} : each)}));
      if (saved && live()) state.database = saved;
      return Boolean(saved);
    },
  });

  // Saving.

  /** One change of one record. It shows at once; the ones of the same record go in turn, and what somebody else changed meanwhile is respected. */
  function change(row, {title, values: next = {}, titles = null}) {
    const before = {title: row.title, values: Object.fromEntries(Object.keys(next).map(id => [id, row.values[id] ?? null]))};
    const write = (target, from) => {
      if (title !== undefined) target.title = from.title;
      target.values = Object.fromEntries(Object.entries({...target.values, ...from.values}).filter(([, value]) => value !== null));
    };
    const current = () => state?.rows.find(each => each.id === row.id) || row;
    write(row, {title, values: next});
    if (titles) row.relation_titles = {...row.relation_titles, ...titles};
    redraw(row);
    const path = ctx.recordPath(row), sent = {...(title !== undefined && {title}), ...(Object.keys(next).length && {values: next})};
    const run = async () => {
      const key = crypto.randomUUID(), send = revision => ctx.persistently(() => ctx.request(path, {method: 'PATCH', body: {...sent, expected_revision: revision, idempotency_key: key}}));
      let saved;
      try {
        saved = await send(current().revision);
      } catch (error) {
        if (error?.code !== 'work_revision_conflict') throw error;
        const latest = asRecord((await ctx.request(path)).item);
        // Another part of the record changed: both changes stay. The same part changed: nobody's is thrown away in silence.
        if (title !== undefined && latest.title !== before.title || Object.keys(next).some(id => !sameWorkValue(latest.values[id] ?? null, before.values[id]))) {
          Object.assign(current(), latest);
          throw Object.assign(Error('Alguém mudou este valor agora há pouco. Confira e tente de novo.'), {settled: true});
        }
        saved = await send(latest.revision);
      }
      if (!saved?.item?.id) throw Error('A resposta não confirmou a mudança.');
      Object.assign(current(), {revision: saved.item.revision, updated_at: saved.item.updated_at});
    };
    const turn = (queues.get(row.id) || Promise.resolve()).then(run).then(() => {
      if (queues.get(row.id) === turn) {
        queues.delete(row.id);
        ctx.changed({kind: 'record', id: row.id, from: api});
        if (!dead) reload();
      }
      return true;
    }, error => {
      if (queues.get(row.id) === turn) queues.delete(row.id);
      if (dead) return false;
      if (!error.settled) write(current(), before);
      draw();
      ctx.say(ctx.message(error, 'Não deu para salvar esta mudança. Tente de novo.'));
      return false;
    });
    queues.set(row.id, turn);
    return turn;
  }

  /** A record right away. In a table it is named in its own line; elsewhere it opens beside. */
  async function create(extra = {}, {open = state.view.layout !== 'table'} = {}) {
    const {database, view} = state;
    try {
      const row = await ctx.createRecord(database, {...startingValues(database, view.config), ...extra});
      if (!row || dead) return;
      if (!open) focusOn = {id: row.id, write: true};
      await reload();
      if (dead) return;
      if (open || focusOn) {
        focusOn = null;
        ctx.open(row, {name: true});
      }
      ctx.changed({kind: 'record', id: row.id, from: api});
    } catch (error) {
      if (!dead) ctx.say(ctx.message(error, 'Não deu para criar o registro. Tente de novo.'));
    }
  }

  // Drawing.

  const glyphOf = column => column.id === 'title' ? 'textLines' : typeGlyph(column.type);
  const paint = (row, column, options) => values.draw(column, valueOf(row, column.id), {titles: row.relation_titles, ...options});

  function rowTools(row) {
    const tools = el('span', 'ws-base__row-tools'), open = button('Abrir', () => ctx.open(row), {glyph: 'peek', className: 'ws-base__open'});
    open.setAttribute('aria-label', 'Abrir ' + row.title);
    const more = button('Ações de ' + row.title, () => ctx.menu(row, more), {glyph: 'more', iconOnly: true, className: 'ws-base__more'});
    more.dataset.recordActions = row.id;
    more.setAttribute('aria-haspopup', 'dialog');
    tools.append(open, more);
    return tools;
  }

  /** The cells of a table, one stop of the Tab key: the arrows go around and Enter changes. */
  function table({database, view, rows}) {
    const columns = shownColumns(database, view.config), shape = canShape();
    const widths = columns.map(column => view.config?.column_widths?.[column.id] || (column.id === 'title' ? 308 : 200));
    const grid = el('div', 'ws-table'), head = el('div', 'ws-table__row is-head');
    const size = () => {
      grid.style.setProperty('--ws-columns', widths.map(width => width + 'px').join(' ') + (shape ? ' 40px' : ''));
      grid.style.width = widths.reduce((sum, width) => sum + width, shape ? 40 : 0) + 'px';
    };
    size();
    grid.setAttribute('role', 'grid');
    grid.setAttribute('aria-label', view.name || database.name);
    grid.setAttribute('aria-rowcount', String(rows.length + 1));
    head.setAttribute('role', 'row');
    columns.forEach((column, index) => {
      const cell = el('div', 'ws-table__head');
      cell.setAttribute('role', 'columnheader');
      const sorted = list(view.config?.sort).find(rule => rule.field === column.id);
      if (sorted) cell.setAttribute('aria-sort', sorted.direction === 'desc' ? 'descending' : 'ascending');
      const name = shape ? button(column.name, () => ask(column, name, 'column'), {glyph: glyphOf(column)}) : el('span');
      if (shape) {
        name.dataset.baseColumn = column.id;
        name.setAttribute('aria-haspopup', 'menu');
      } else {
        name.innerHTML = icon(glyphOf(column));
        name.append(el('span', '', column.name));
      }
      cell.append(name);
      if (shape) cell.append(sizer(column, widths, index, size));
      head.append(cell);
    });
    if (shape) {
      const add = button('Nova propriedade', () => ask(null, add, 'property'), {glyph: 'plus', iconOnly: true});
      const cell = el('div', 'ws-table__head is-add');
      cell.setAttribute('role', 'columnheader');
      cell.setAttribute('aria-label', 'Nova propriedade');
      cell.append(add);
      head.append(cell);
    }
    grid.append(head);
    rows.forEach(row => {
      const line = el('div', 'ws-table__row');
      line.setAttribute('role', 'row');
      line.dataset.record = row.id;
      for (const column of columns) line.append(cellOf(row, column));
      grid.append(line);
    });
    const first = grid.querySelector('.ws-table__cell');
    if (first) first.tabIndex = 0;
    const frame = el('div', 'ws-base__scroll');
    frame.append(grid);
    if (canCreate()) grid.append(newButton());
    return frame;
  }

  function cellOf(row, column) {
    const cell = el('div', 'ws-table__cell'), own = canChange(row) && !['created_at', 'updated_at'].includes(column.id);
    cell.setAttribute('role', 'gridcell');
    cell.tabIndex = -1;
    cell.dataset.cell = row.id + ':' + column.id;
    if (!own) cell.setAttribute('aria-readonly', 'true');
    fill(cell, row, column);
    return cell;
  }
  function fill(cell, row, column) {
    if (column.id === 'title') {
      cell.classList.add('is-title');
      const name = el('span', 'ws-table__title');
      name.append(ctx.mark(row), el('span', '', row.title));
      cell.replaceChildren(name, rowTools(row));
    } else {
      const drawn = paint(row, column);
      cell.replaceChildren(...(drawn ? [drawn] : []));
    }
  }

  function editCell(cell, {start = null, everything = false} = {}) {
    const [id, field] = splitCell(cell), row = state.rows.find(each => each.id === id), column = shownColumns(state.database, state.view.config).find(each => each.id === field);
    if (!row || !column) return;
    if (!canChange(row) || ['created_at', 'updated_at'].includes(field)) {
      if (field === 'title') ctx.open(row);
      return;
    }
    const leave = next => {
      if (next !== 'away') goFrom(id, field, next);
      flush();
    };
    if (field === 'title') {
      values.write(cell, {type: 'title', value: row.title, start, label: 'Nome', limit: 160, select: everything, leave, commit: title => title && void change(row, {title})});
    } else values.edit(cell, column, valueOf(row, field), {start, label: `${column.name} de ${row.title}`, leave, commit: (value, titles) => void change(row, {values: {[field]: value}, titles})});
  }

  const splitCell = cell => [cell.dataset.cell.slice(0, 36), cell.dataset.cell.slice(37)];
  const cellAt = (id, field) => body.querySelector(`[data-cell="${id}:${field}"]`);
  function focusCell(cell) {
    if (!cell) return;
    for (const other of body.querySelectorAll('.ws-table__cell[tabindex="0"]')) other.tabIndex = -1;
    cell.tabIndex = 0;
    cell.focus({preventScroll: true});
    cell.scrollIntoView?.({block: 'nearest', inline: 'nearest'});
  }
  function goFrom(id, field, next) {
    const cells = [...body.querySelectorAll('.ws-table__cell')], at = cells.findIndex(cell => cell.dataset.cell === id + ':' + field);
    focusCell(cells[at + ({on: 1, back: -1}[next] || 0)] || cells[at]);
  }

  /** The edge of a column. It moves with the hand, and with the arrows for who has the keyboard. */
  function sizer(column, widths, index, size) {
    const edge = el('div', 'ws-table__edge');
    edge.setAttribute('role', 'separator');
    edge.setAttribute('aria-orientation', 'vertical');
    edge.setAttribute('aria-label', 'Largura de ' + column.name);
    edge.setAttribute('aria-valuemin', '60');
    edge.setAttribute('aria-valuemax', '1200');
    edge.setAttribute('aria-valuenow', String(widths[index]));
    edge.tabIndex = 0;
    const set = width => {
      widths[index] = Math.round(Math.max(60, Math.min(1200, width)));
      edge.setAttribute('aria-valuenow', String(widths[index]));
      size();
    };
    const keep = () => configure({column_widths: {...state.view.config?.column_widths, [column.id]: widths[index]}});
    edge.addEventListener('pointerdown', event => {
      if (event.button !== 0) return;
      event.preventDefault();
      event.stopPropagation();
      const from = event.clientX, before = widths[index];
      edge.setPointerCapture(event.pointerId);
      edge.classList.add('is-moving');
      resizing = true;
      const move = next => set(before + next.clientX - from);
      const end = last => {
        edge.removeEventListener('pointermove', move);
        edge.classList.remove('is-moving');
        resizing = false;
        if (last.type === 'pointerup' && widths[index] !== before) keep();
        else if (last.type !== 'pointerup') set(before);
        flush();
      };
      edge.addEventListener('pointermove', move);
      for (const name of ['pointerup', 'pointercancel']) edge.addEventListener(name, end, {once: true});
    });
    let timer = 0;
    edge.addEventListener('keydown', event => {
      const step = {ArrowLeft: -10, ArrowRight: 10}[event.key];
      if (!step) return;
      event.preventDefault();
      event.stopPropagation();
      set(widths[index] + step);
      win.clearTimeout(timer);
      timer = win.setTimeout(keep, 500);
    });
    return edge;
  }

  const canCreate = () => !ctx.readOnly && ctx.canEdit(state.database);
  function newButton(extra = {}) {
    const control = button('Nova página', () => void create(extra), {glyph: 'plus', className: 'ws-base__new'});
    return control;
  }

  /** The values under a name, without the names of the columns: each one looks like what it is. */
  function details(row, columns, className) {
    const box = el('div', className);
    for (const column of columns) {
      if (column.id === 'title' || column.type === 'checkbox' && !valueOf(row, column.id)) continue;
      const drawn = paint(row, column, {still: true});
      if (!drawn) continue;
      const line = el('span', 'ws-base__detail');
      line.title = column.name;
      if (column.type === 'checkbox') line.append(drawn, el('span', '', column.name));
      else line.append(drawn);
      box.append(line);
    }
    return box.childElementCount ? box : null;
  }

  function card(row, columns, {cover = false} = {}) {
    const node = el('div', 'ws-card'), main = button('', () => ctx.open(row), {className: 'ws-card__main'});
    node.dataset.record = row.id;
    node.setAttribute('role', 'listitem');
    main.dataset.recordOpen = row.id;
    main.setAttribute('aria-label', row.title);
    main.replaceChildren();
    if (cover) {
      const top = el('span', 'ws-card__cover'), known = coverOf(row.appearance);
      if (known?.name) top.dataset.cover = known.name;
      else if (known?.file) {
        const image = ctx.images.draw(doc, row.id, known.file, {soon: true});
        image.style.objectPosition = `50% ${known.y ?? 50}%`;
        top.append(image);
      }
      main.append(top);
    }
    const name = el('span', 'ws-card__title');
    if (Object.keys(row.appearance || {}).some(key => /icon|emoji/.test(key))) name.append(ctx.mark(row));
    name.append(el('span', '', row.title));
    main.append(name);
    const under = details(row, columns, 'ws-card__details');
    if (under) main.append(under);
    const more = button('Ações de ' + row.title, () => ctx.menu(row, more), {glyph: 'more', iconOnly: true, className: 'ws-card__more'});
    more.dataset.recordActions = row.id;
    more.setAttribute('aria-haspopup', 'dialog');
    node.append(main, more);
    return node;
  }

  function lines({database, view, rows}) {
    const columns = shownColumns(database, view.config), box = el('div', 'ws-lines');
    box.setAttribute('role', 'list');
    for (const row of rows) {
      const line = el('div', 'ws-line'), main = button('', () => ctx.open(row), {className: 'ws-line__main'});
      line.dataset.record = row.id;
      line.setAttribute('role', 'listitem');
      main.dataset.recordOpen = row.id;
      main.setAttribute('aria-label', row.title);
      main.replaceChildren(ctx.mark(row), el('span', 'ws-line__title', row.title));
      const beside = details(row, columns, 'ws-line__details');
      if (beside) main.append(beside);
      line.append(main);
      const more = button('Ações de ' + row.title, () => ctx.menu(row, more), {glyph: 'more', iconOnly: true, className: 'ws-card__more'});
      more.dataset.recordActions = row.id;
      line.append(more);
      box.append(line);
    }
    if (canCreate()) box.append(newButton());
    return box;
  }

  function gallery({database, view, rows}) {
    const columns = shownColumns(database, view.config), box = el('div', 'ws-gallery');
    const cover = rows.some(row => coverOf(row.appearance));
    box.setAttribute('role', 'list');
    box.classList.toggle('has-covers', cover);
    box.append(...rows.map(row => card(row, columns, {cover})));
    if (canCreate()) box.append(newButton());
    return box;
  }

  function board({database, view, rows}) {
    const column = columnsOf(database).find(each => each.id === view.config?.group_by);
    if (!column) return lines({database, view, rows});
    const columns = shownColumns(database, view.config).filter(each => each.id !== column.id), groups = new Map(), select = column.type === 'select';
    const group = value => {
      const key = JSON.stringify(value ?? null);
      if (!groups.has(key)) groups.set(key, {value: value ?? null, rows: []});
      return groups.get(key);
    };
    if (select) list(column.options).forEach(group);
    if (column.type === 'checkbox') [false, true].forEach(group);
    for (const row of rows) {
      const value = valueOf(row, column.id);
      group(column.type === 'checkbox' ? Boolean(value) : Array.isArray(value) && !value.length ? null : value).rows.push(row);
    }
    if (select) group(null);
    const frame = el('div', 'ws-base__scroll'), box = el('div', 'ws-board');
    for (const {value, rows: mine} of groups.values()) {
      const lane = el('section', 'ws-board__column'), head = el('div', 'ws-board__head'), text = valueText(column, value, mine[0]?.relation_titles) || 'Sem ' + column.name.toLowerCase();
      lane.setAttribute('aria-label', text);
      lane.dataset.tone = select ? toneOfOption(column, value) : 'gray';
      const extra = value === null || value === false || ['title', 'created_at', 'updated_at'].includes(column.id) ? {} : {[column.id]: value};
      const drawn = value !== null && ['select', 'multi_select'].includes(column.type) ? values.draw(column, value) : el('span', 'ws-board__name', text);
      const count = el('span', 'ws-board__count', String(mine.length));
      count.setAttribute('aria-label', mine.length === 1 ? '1 registro' : mine.length + ' registros');
      head.append(drawn, count);
      if (canCreate()) head.append(button('Nova página em ' + text, () => void create(extra, {open: true}), {glyph: 'plus', iconOnly: true}));
      const cards = el('div', 'ws-board__cards');
      cards.setAttribute('role', 'list');
      cards.append(...mine.map(row => card(row, columns, {cover: Boolean(coverOf(row.appearance))})));
      if (canCreate()) cards.append(newButton(extra));
      lane.append(head, cards);
      lanes.set(lane, {column, value});
      box.append(lane);
    }
    frame.append(box);
    return frame;
  }

  function calendar({database, view, rows}) {
    const field = view.config?.calendar_date_field || 'created_at', columns = shownColumns(database, view.config).filter(column => column.id !== field);
    return workspaceCalendar(doc, rows, {month, onMonthChange: next => {month = next;}, dateOf: row => dayOf(valueOf(row, field)), renderRecord: row => card(row, columns)});
  }

  function timeline({view, rows}) {
    return workspaceTimeline(doc, rows, {startField: view.config?.calendar_date_field || 'created_at', endField: view.config?.timeline_end_field, valueOf,
      recordLabel(row) {
        const label = button(row.title, () => ctx.open(row), {className: 'ws-base__label'});
        label.prepend(ctx.mark(row));
        label.dataset.recordOpen = row.id;
        return label;
      }});
  }

  const layouts = {table, list: lines, gallery, board, calendar, timeline};
  const lanes = new Map();

  /** What the person is doing is never taken from under their hands: what arrived waits. */
  const busy = () => values.busy || resizing || drag.active || menus.isOpen && body.contains(menus.opener);
  function flush() {
    if (!waiting || busy()) return;
    const next = waiting;
    waiting = null;
    show(next);
  }

  function show(next) {
    if (dead) return;
    if (busy()) {
      waiting = next;
      win.setTimeout(flush, 400);
      return;
    }
    // A change still on its way is newer than what was read.
    const mine = new Map((state?.rows || []).filter(row => queues.has(row.id)).map(row => [row.id, row]));
    const before = state && drawn(state);
    state = {...next, rows: next.rows.map(row => mine.get(row.id) || asRecord(row))};
    // The usual answer brings what is already here: nothing moves under the person.
    if (before !== drawn(state)) draw();
  }
  /** What of a state shows on the screen. Only the number of the version and the time change with every save. */
  function drawn({database, view, rows, more}) {
    const times = list(view.config?.visible_properties).includes('updated_at') || [...list(view.config?.filters), ...list(view.config?.sort)].some(({field}) => field === 'updated_at');
    return JSON.stringify([ctx.canEdit(database), database.properties, database.field_labels, view.name, view.layout, view.config, more,
      rows.map(({revision, updated_at: at, property_values: _, document, ...row}) => [row, times ? at : 0])]);
  }

  /** Only the line of a record in a table, whose cells stay where they are: a menu may be open over one of them. */
  function redraw(row) {
    const cells = live() && state.view.layout === 'table' ? [...body.querySelectorAll('.ws-table__cell')].filter(cell => splitCell(cell)[0] === row.id) : [];
    if (!cells.length) return draw();
    const columns = shownColumns(state.database, state.view.config);
    for (const cell of cells) fill(cell, row, columns.find(column => column.id === splitCell(cell)[1]));
  }

  function draw() {
    if (!live()) return;
    const holder = body.contains(doc.activeElement) ? doc.activeElement : null, key = holder && ['cell', 'recordOpen', 'recordActions', 'baseColumn'].find(name => holder.dataset[name]);
    const scrolled = body.querySelector('.ws-base__scroll')?.scrollLeft || 0;
    lanes.clear();
    body.dataset.layout = state.view.layout;
    body.replaceChildren((layouts[state.view.layout] || table)(state));
    if (!state.rows.length && !state.more) body.append(el('p', 'ws-base__empty', state.view.config?.filters?.length ? 'Nenhum registro passa pelos filtros.' : 'Nenhum registro ainda.'));
    const frame = body.querySelector('.ws-base__scroll');
    if (frame) frame.scrollLeft = scrolled;
    if (key) {
      const same = [...body.querySelectorAll('[data-' + key.replace(/[A-Z]/g, letter => '-' + letter.toLowerCase()) + ']')].find(node => node.dataset[key] === holder.dataset[key]);
      if (key === 'cell') focusCell(same);
      else same?.focus({preventScroll: true});
    }
    if (focusOn) {
      const cell = cellAt(focusOn.id, 'title');
      if (cell) {
        focusOn = null;
        focusCell(cell);
        queueMicrotask(() => cell.isConnected && editCell(cell, {everything: true}));
      }
    }
  }

  // The hand and the keyboard.

  body.addEventListener('click', event => {
    const cell = event.target.closest('.ws-table__cell');
    if (!cell || event.target.closest('button, a')) return;
    focusCell(cell);
    // On a touch screen the name opens the record, as nothing else there can show what the mouse finds.
    if (cell.classList.contains('is-title') && win.matchMedia?.('(hover: none)').matches) ctx.open(state.rows.find(row => row.id === splitCell(cell)[0]));
    else editCell(cell);
  });
  body.addEventListener('keydown', event => {
    const cell = event.target.closest?.('.ws-table__cell');
    if (!cell || event.target !== cell) return;
    const row = cell.parentElement, cells = [...row.querySelectorAll('.ws-table__cell')], at = cells.indexOf(cell);
    const beside = {ArrowLeft: cells[at - 1], ArrowRight: cells[at + 1], Home: cells[0], End: cells.at(-1)};
    const other = {ArrowUp: row.previousElementSibling, ArrowDown: row.nextElementSibling}[event.key];
    if (event.key in beside || ['ArrowUp', 'ArrowDown'].includes(event.key)) {
      event.preventDefault();
      focusCell(beside[event.key] || other?.querySelectorAll?.('.ws-table__cell')[at]);
    } else if (event.key === 'Enter' && (event.metaKey || event.ctrlKey)) {
      event.preventDefault();
      ctx.open(state.rows.find(each => each.id === splitCell(cell)[0]));
    } else if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      editCell(cell);
    } else if (['Backspace', 'Delete'].includes(event.key)) {
      const [id, field] = splitCell(cell), found = state.rows.find(each => each.id === id);
      event.preventDefault();
      if (field in (found?.values || {}) && canChange(found)) void change(found, {values: {[field]: null}});
    } else if (event.key.length === 1 && !event.metaKey && !event.ctrlKey && !event.altKey && !event.isComposing) {
      const [, field] = splitCell(cell), column = columnsOf(state.database).find(each => each.id === field);
      if (!['title', 'text', 'number', 'url', 'email', 'phone_number'].includes(column?.type)) return;
      event.preventDefault();
      editCell(cell, {start: event.key});
    }
  });
  body.addEventListener('contextmenu', event => {
    const control = event.target.closest('[data-record]')?.querySelector('[data-record-actions]');
    if (!control || drag.active || event.target.closest('a')) return;
    event.preventDefault();
    const row = state.rows.find(each => each.id === control.dataset.recordActions);
    ctx.menu(row, control);
  });

  const drag = createDrag(body, {
    shell: ctx.host,
    scroller: () => body.querySelector('.ws-base__scroll'),
    grab(event) {
      const node = event.target.closest('[data-record]'), row = node && state?.rows.find(each => each.id === node.dataset.record);
      if (!row || !canChange(row) || event.target.closest('.ws-card__more, .ws-base__row-tools, a') || !['table', 'list', 'gallery', 'board'].includes(state.view.layout)) return null;
      if (state.view.layout === 'table' && !event.target.closest('.is-title')) return null;
      if (state.view.layout !== 'board' && list(state.view.config?.sort).length) return null;
      return {node, data: {row, node}};
    },
    aim({row}, x, y) {
      const under = doc.elementFromPoint(x, y), lane = under?.closest('.ws-board__column'), over = under?.closest('[data-record]');
      const where = lane && lanes.get(lane), sorted = list(state.view.config?.sort).length > 0;
      if (lane) {
        const same = sameWorkValue(valueOf(row, where.column.id) ?? (where.column.type === 'checkbox' ? false : null), where.value);
        const system = ['title', 'created_at', 'updated_at'].includes(where.column.id);
        if (system && !same || sorted && same) return null;
        const cards = [...lane.querySelectorAll('[data-record]')], next = cards.find(card => y < card.getBoundingClientRect().top + card.offsetHeight / 2);
        const near = next || cards.at(-1), box = (near || lane.querySelector('.ws-board__cards')).getBoundingClientRect();
        const spot = sorted || !near || near.dataset.record === row.id ? {} : {[next ? 'before' : 'after']: near.dataset.record};
        if (same && !spot.before && !spot.after) return null;
        return {over: lane, ...(!sorted && {line: {x: box.left, y: next || !near ? box.top - 5 : box.bottom + 2, width: box.width, height: 3}}), data: {...spot, ...(!same && {move: {[where.column.id]: where.value === false ? null : where.value}})}};
      }
      if (!over || over.dataset.record === row.id || !body.contains(over) || state.view.layout === 'board') return null;
      const box = over.getBoundingClientRect(), across = state.view.layout === 'gallery', late = across ? x > box.left + box.width / 2 : y > box.top + box.height / 2;
      return {data: {[late ? 'after' : 'before']: over.dataset.record},
        line: across ? {x: (late ? box.right + 5 : box.left - 8), y: box.top, width: 3, height: box.height} : {x: box.left, y: (late ? box.bottom : box.top) - 1, width: Math.min(box.width, body.clientWidth), height: 3}};
    },
    drop({row}, {move, before, after}) {
      const target = before || after;
      if (target) {
        const rows = state.rows.filter(each => each !== row);
        rows.splice(rows.findIndex(each => each.id === target) + (after ? 1 : 0), 0, row);
        state.rows = rows;
      }
      const placed = target ? ctx.persistently(() => ctx.request('/workspace/order', {method: 'POST', body: {scope: scope(), id: row.id, ...(before ? {before} : {after})}}))
        .catch(error => {
          if (!dead) ctx.say(ctx.message(error, 'Não deu para guardar a ordem. Tente de novo.'));
        }) : null;
      if (move) {
        // The order arrives first, so that what is read after the change has both.
        queues.set(row.id, Promise.resolve(placed));
        void change(row, {values: move});
      } else {
        draw();
        void placed.then(() => {
          if (dead) return;
          reload();
          ctx.changed({kind: 'order', from: api});
        });
      }
    },
    done: () => flush(),
  });

  const api = {
    show, create, change, write: values.write,
    get state() {return state;},
    focus: id => focusCell(cellAt(id, 'title')),
    destroy() {
      dead = true;
      values.settle();
      drag.destroy();
      body.remove();
    },
  };
  return api;
}
