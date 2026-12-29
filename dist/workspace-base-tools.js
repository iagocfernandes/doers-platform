import {sameWorkValue} from './work-autosave.js';
import {baseLayouts, columnsOf, layoutGlyph, shownColumns} from './workspace-base-view.js';
import {dayOf, propertyTypes, typeGlyph} from './workspace-values.js';

const list = value => Array.isArray(value) ? value : [];
const written = ['title', 'text', 'url', 'email', 'phone_number'];
const EMPTY = {operator: 'equals', value: ''}, FILLED = {operator: 'not_equals', value: ''};

/** What a rule may ask of each kind of column: [name, operator, what is given with it]. */
function questionsFor(type) {
  if (type === 'checkbox') return [['Está marcada', {operator: 'equals', value: true}], ['Não está marcada', {operator: 'not_equals', value: true}]];
  const ends = [['Está vazio', EMPTY], ['Não está vazio', FILLED]];
  if (written.includes(type)) return [['Contém', 'contains', 'text'], ['É', 'equals', 'text'], ['Não é', 'not_equals', 'text'], ...(type === 'title' ? [] : ends)];
  if (type === 'select') return [['É', 'equals', 'option'], ['Não é', 'not_equals', 'option'], ['É uma destas', 'is_any_of', 'options'], ...ends];
  if (type === 'multi_select') return [['Contém', 'contains', 'option'], ...ends];
  if (type === 'relation') return [['Contém', 'contains', 'record'], ...ends];
  if (type === 'number') return [['É igual a', 'equals', 'number'], ['É diferente de', 'not_equals', 'number'], ...ends];
  return [['É', 'equals', 'date'], ['Não é', 'not_equals', 'date'], ...ends];
}
const isQuestion = ([, ask], rule) => typeof ask === 'string' ? rule.operator === ask && rule.value !== '' : ask.operator === rule.operator && ask.value === rule.value;

/** What stands above a base: its filters, its order, its shape, its columns. Everything applies as it is chosen.
 *  `now()` gives {database, view} as they are, and `configure(changes)` keeps a change of the view: `layout` or any part of its settings.
 *  What is under the panels changes with them, so the filters of a column open from `filterButton()`, which stays. */
export function createBaseTools(ctx, {now, configure, filterButton = () => null}) {
  const {el, button, menus} = ctx, doc = ctx.host.ownerDocument, win = doc.defaultView;
  const config = () => now().view.config || {};
  let last = 0;
  // Who is writing a value is not sent letter by letter.
  function soon(run) {
    win.clearTimeout(last);
    last = win.setTimeout(run, 350);
  }

  function choice(label, options, value) {
    const field = el('select', 'ws-rule__field');
    field.setAttribute('aria-label', label);
    for (const [id, name] of options) {
      const option = el('option', '', name);
      option.value = id;
      field.append(option);
    }
    field.value = value ?? options[0]?.[0] ?? '';
    return field;
  }

  function filters(anchor, {first = null} = {}) {
    const columns = columnsOf(now().database), panel = el('div', 'ws-rules'), rows = el('div'), none = el('p', 'ws-rules__none', 'Nenhum filtro. A visualização mostra todos os registros.');
    let rules = structuredClone(list(config().filters));
    // A rule still without its value waits here: only a finished one is applied.
    const finished = () => rules.filter(rule => !rule.waits);
    const apply = () => {
      const next = finished();
      if (!sameWorkValue(next, list(config().filters))) configure({filters: next});
    };
    const start = column => {
      const [, ask] = questionsFor(column.type)[0];
      return typeof ask === 'string' ? {field: column.id, operator: ask, value: '', waits: true} : {field: column.id, ...ask};
    };
    function row(rule, index) {
      const column = columns.find(each => each.id === rule.field) || columns[0], questions = questionsFor(column.type);
      const at = Math.max(0, questions.findIndex(question => isQuestion(question, rule) || rule.waits && question[1] === rule.operator)), [, ask, kind] = questions[at];
      const node = el('div', 'ws-rule'), field = choice('Propriedade do filtro', columns.map(each => [each.id, each.name]), column.id);
      const question = choice('Condição', questions.map(([name], place) => [String(place), name]), String(at));
      field.addEventListener('change', () => {
        rules[index] = start(columns.find(each => each.id === field.value));
        draw(index);
        apply();
      });
      question.addEventListener('change', () => {
        const [, chosen, next] = questions[question.value], keep = typeof chosen === 'string' && next === kind;
        rules[index] = typeof chosen !== 'string' ? {field: column.id, ...chosen} : keep ? {...rules[index], operator: chosen} : {field: column.id, operator: chosen, value: '', waits: true};
        draw(index);
        apply();
      });
      node.append(field, question);
      if (typeof ask === 'string') node.append(answer(column, kind, rule, value => {
        const ready = Array.isArray(value) ? value.length > 0 : value !== '' && value !== null && !Number.isNaN(value);
        rules[index] = {field: column.id, operator: ask, value, ...(!ready && {waits: true})};
        soon(apply);
      }));
      node.append(button('Remover filtro', () => {
        rules.splice(index, 1);
        draw();
        apply();
      }, {glyph: 'close', iconOnly: true, className: 'workspace-pages__icon-button'}));
      return node;
    }
    function answer(column, kind, rule, tell) {
      let field;
      if (kind === 'options') {
        field = el('div', 'ws-rule__many');
        field.setAttribute('role', 'group');
        field.setAttribute('aria-label', 'Valores do filtro');
        const chosen = new Set(list(rule.value));
        for (const option of list(column.options)) {
          const label = el('label'), box = el('input');
          box.type = 'checkbox';
          box.checked = chosen.has(option);
          box.addEventListener('change', () => {
            if (box.checked) chosen.add(option);
            else chosen.delete(option);
            tell([...chosen]);
          });
          label.append(box, el('span', '', option));
          field.append(label);
        }
        return field;
      }
      if (kind === 'option' || kind === 'record') {
        field = choice('Valor do filtro', [['', 'Escolha'], ...list(column.options).map(option => [option, option])], rule.waits ? '' : String(rule.value ?? ''));
        if (kind === 'record') void ctx.recordsOf(column.target_database_id).then(found => {
          for (const each of found) {
            const option = el('option', '', each.title);
            option.value = each.id;
            field.append(option);
          }
          field.value = rule.waits ? '' : String(rule.value ?? '');
        }).catch(() => {});
        field.addEventListener('change', () => tell(field.value));
        return field;
      }
      field = el('input', 'ws-rule__field');
      field.type = {number: 'number', date: 'date'}[kind] || 'text';
      if (kind === 'number') field.step = 'any';
      field.placeholder = 'Valor';
      field.maxLength = 500;
      field.setAttribute('aria-label', 'Valor do filtro');
      field.value = rule.waits ? '' : kind === 'date' ? dayOf(rule.value) : String(rule.value ?? '');
      field.addEventListener('input', () => tell(kind === 'number' ? field.value === '' ? '' : Number(field.value) : field.value));
      return field;
    }
    function draw(focus = null) {
      none.hidden = rules.length > 0;
      rows.replaceChildren(...rules.map(row));
      add.disabled = rules.length >= 20;
      clear.hidden = !rules.length;
      if (focus !== null) rows.children[focus]?.lastElementChild.previousElementSibling?.focus();
      menus.settle();
    }
    const foot = el('div', 'ws-rules__foot');
    const add = button('Adicionar filtro', () => {
      rules.push(start(columns.find(column => column.type === 'select') || columns[0]));
      draw(rules.length - 1);
      apply();
    }, {glyph: 'plus'}), clear = button('Remover todos', () => {
      rules = [];
      draw();
      apply();
      add.focus();
    });
    foot.append(add, clear);
    panel.append(el('h2', '', 'Filtros'), none, rows, foot);
    if (first) rules.push(start(first));
    menus.open(anchor, {label: 'Filtros', content: panel, width: 480, align: 'end'});
    draw(first ? rules.length - 1 : null);
    if (!rules.length) add.focus({preventScroll: true});
  }

  function sorts(anchor) {
    const columns = columnsOf(now().database), panel = el('div', 'ws-rules'), rows = el('div'), none = el('p', 'ws-rules__none', 'Sem regra de ordem: os registros ficam onde você os arrastar.');
    let rules = structuredClone(list(config().sort));
    const apply = () => configure({sort: rules});
    function draw(focus = null) {
      none.hidden = rules.length > 0;
      rows.replaceChildren(...rules.map((rule, index) => {
        const node = el('div', 'ws-rule is-sort'), taken = rules.filter(each => each !== rule).map(each => each.field);
        const field = choice('Propriedade da ordem', columns.filter(column => !taken.includes(column.id)).map(column => [column.id, column.name]), rule.field);
        const way = choice('Direção', [['asc', 'Crescente'], ['desc', 'Decrescente']], rule.direction);
        for (const control of [field, way]) control.addEventListener('change', () => {
          rules[index] = {field: field.value, direction: way.value};
          draw(index);
          apply();
        });
        node.append(field, way, button('Remover ordem', () => {
          rules.splice(index, 1);
          draw();
          apply();
        }, {glyph: 'close', iconOnly: true, className: 'workspace-pages__icon-button'}));
        return node;
      }));
      add.disabled = rules.length >= Math.min(3, columns.length);
      if (focus !== null) rows.children[focus]?.firstElementChild.focus();
      menus.settle();
    }
    const foot = el('div', 'ws-rules__foot'), add = button('Adicionar ordem', () => {
      const free = columns.find(column => !rules.some(rule => rule.field === column.id));
      rules = [...rules, {field: free.id, direction: 'asc'}];
      draw(rules.length - 1);
      apply();
    }, {glyph: 'plus'});
    foot.append(add);
    panel.append(el('h2', '', 'Ordem'), none, rows, foot);
    menus.open(anchor, {label: 'Ordem', content: panel, width: 380, align: 'end'});
    draw();
    if (!rules.length) add.focus({preventScroll: true});
  }

  /** The settings a layout needs to show something, from what the base has. */
  function forLayout(layout, current = config()) {
    const {database} = now(), columns = list(database.properties), dates = columns.filter(column => column.type === 'date');
    if (layout === 'board' && !columnsOf(database).some(column => column.id === current.group_by)) return {group_by: (columns.find(column => column.type === 'select') || columns.find(column => column.type === 'checkbox') || {}).id || null};
    if (['calendar', 'timeline'].includes(layout) && dates.length && [undefined, null, 'created_at'].includes(current.calendar_date_field)) return {calendar_date_field: dates[0].id};
    return {};
  }

  function options(anchor) {
    const {database, view} = now(), columns = columnsOf(database), panel = el('div', 'ws-options'), grid = el('div', 'ws-options__layouts');
    grid.setAttribute('role', 'radiogroup');
    grid.setAttribute('aria-label', 'Formato');
    const fields = el('div'), shown = el('div', 'ws-options__columns');
    function draw() {
      const {layout} = now().view, settings = config(), held = panel.contains(doc.activeElement) ? doc.activeElement.dataset.option : null;
      grid.replaceChildren(...baseLayouts.map(([id, name]) => {
        const control = button(name, () => {
          configure({layout: id, ...forLayout(id)});
          draw();
        }, {glyph: layoutGlyph(id)});
        control.dataset.option = id;
        control.setAttribute('role', 'radio');
        control.setAttribute('aria-checked', String(id === layout));
        return control;
      }));
      const field = (label, options, value, key) => {
        const line = el('label', 'ws-options__field'), control = choice(label, options, value ?? '');
        control.dataset.option = key;
        control.addEventListener('change', () => {
          configure({[key]: control.value || null});
          draw();
        });
        line.append(el('span', '', label), control);
        return line;
      };
      const dates = columns.filter(column => column.type === 'date').map(column => [column.id, column.name]);
      fields.replaceChildren(
        ...(layout === 'board' ? [field('Agrupar por', [...(settings.group_by ? [] : [['', 'Escolha']]), ...columns.map(column => [column.id, column.name])], settings.group_by, 'group_by')] : []),
        ...(['calendar', 'timeline'].includes(layout) ? [field(layout === 'timeline' ? 'Início' : 'Data', dates, settings.calendar_date_field || 'created_at', 'calendar_date_field')] : []),
        ...(layout === 'timeline' ? [field('Fim', [['', 'Sem data de fim'], ...dates], settings.timeline_end_field, 'timeline_end_field')] : []),
      );
      const visible = shownColumns(database, settings).map(column => column.id);
      shown.replaceChildren(el('h3', '', 'Propriedades à mostra'), ...columns.filter(column => column.id !== 'title').map(column => {
        const on = visible.includes(column.id), control = button(column.name, () => {
          configure({visible_properties: on ? visible.filter(id => id !== column.id) : [...visible, column.id]});
          draw();
        }, {glyph: typeGlyph(column.type), className: 'ws-switch'});
        control.dataset.option = column.id;
        control.setAttribute('role', 'switch');
        control.setAttribute('aria-checked', String(on));
        return control;
      }));
      if (held) panel.querySelector(`[data-option="${held}"]`)?.focus({preventScroll: true});
      menus.settle();
    }
    panel.append(el('h2', '', 'Visualização'), grid, fields, shown);
    menus.open(anchor, {label: 'Opções da visualização', content: panel, width: 300, align: 'end'});
    draw();
    panel.querySelector(`[data-option="${view.layout}"]`)?.focus({preventScroll: true});
  }

  /** The menu of a column, from its name. */
  function column(target, anchor) {
    const {database} = now(), ids = shownColumns(database, config()).map(each => each.id), at = ids.indexOf(target.id);
    const own = list(database.properties).some(each => each.id === target.id);
    const swap = step => {
      const next = [...ids];
      next.splice(at + step, 0, ...next.splice(at, 1));
      configure({visible_properties: next});
    };
    const sort = direction => configure({sort: [{field: target.id, direction}, ...list(config().sort).filter(rule => rule.field !== target.id)].slice(0, 3)});
    menus.open(anchor, {label: target.name, width: 240, items: [
      ...(own ? [{label: 'Editar propriedade', glyph: 'edit', run: () => property(target, anchor)}] : [{label: 'Renomear', glyph: 'edit', run: () => rename(target, anchor)}]), {line: true},
      {label: 'Ordem crescente', glyph: 'sort', run: () => sort('asc')}, {label: 'Ordem decrescente', glyph: 'sort', run: () => sort('desc')},
      {label: 'Filtrar por ' + target.name, glyph: 'filter', run: () => filters(filterButton() || anchor, {first: target})}, {line: true},
      ...(at > 1 || at === 1 && target.id !== 'title' ? [{label: 'Mover para a esquerda', glyph: 'move', run: () => swap(-1)}] : []),
      ...(at >= 0 && at < ids.length - 1 ? [{label: 'Mover para a direita', glyph: 'move', run: () => swap(1)}] : []),
      ...(target.id === 'title' ? [] : [{label: 'Esconder nesta visualização', glyph: 'hide', run: () => configure({visible_properties: ids.filter(id => id !== target.id)})}]),
    ]});
  }

  function form(anchor, label, fields, submit) {
    const panel = el('form', 'ws-form'), status = el('p', 'ws-share__error'), save = button('Salvar', () => {}, {className: 'workspace-pages__primary'});
    save.type = 'submit';
    status.setAttribute('role', 'alert');
    panel.append(el('h2', '', label), ...fields, status, save);
    panel.addEventListener('submit', async event => {
      event.preventDefault();
      if (save.disabled) return;
      save.disabled = true;
      status.textContent = '';
      try {
        await submit();
        if (panel.isConnected) menus.close();
      } catch (error) {
        status.textContent = error?.code === 'workspace_database_schema_conflict' ? 'Há registros ou visualizações que usam a forma antiga desta propriedade.' : ctx.message(error, 'Não deu para salvar. Tente de novo.');
        save.disabled = false;
        menus.settle();
      }
    });
    menus.open(anchor, {label, content: panel, width: 290});
    panel.querySelector('input')?.select();
  }
  function line(label, control) {
    const node = el('label', 'ws-form__field');
    node.append(el('span', '', label), control);
    return node;
  }
  function nameField(value = '') {
    const field = el('input');
    field.value = value;
    field.maxLength = 160;
    field.required = true;
    field.setAttribute('autofocus', '');
    return field;
  }

  function rename(target, anchor) {
    const name = nameField(target.name);
    form(anchor, 'Renomear ' + target.name, [line('Nome', name)], () => ctx.saveDatabase(now().database, latest => ({field_labels: {...latest.field_labels, [target.id]: name.value.trim()}}), {strict: true}));
  }

  /** A new property, or one that is there. The records keep what they have when the kind allows. */
  function property(target, anchor) {
    const {database} = now(), id = target?.id || crypto.randomUUID(), name = nameField(target?.name);
    const type = choice('Tipo', propertyTypes.map(([key, label]) => [key, label]), target?.type || 'text');
    const options = el('textarea'), base = choice('Base relacionada', ctx.databases().map(each => [each.id, each.name]), target?.target_database_id || database.id);
    options.rows = 4;
    options.value = list(target?.options).join('\n');
    const fields = [line('Nome', name), line('Tipo', type), line('Opções, uma por linha', options), line('Base relacionada', base)];
    const fit = () => {
      fields[2].hidden = !['select', 'multi_select'].includes(type.value);
      fields[3].hidden = type.value !== 'relation';
      menus.settle();
    };
    type.addEventListener('change', fit);
    form(anchor, target ? 'Editar propriedade' : 'Nova propriedade', fields, async () => {
      if (!name.value.trim()) throw Error('Dê um nome à propriedade.');
      const next = {id, name: name.value.trim(), type: type.value, options: fields[2].hidden ? [] : [...new Set(options.value.split(/\r?\n/).map(text => text.trim()).filter(Boolean))],
        ...(type.value === 'relation' && {target_database_id: base.value})};
      const saved = await ctx.saveDatabase(database, latest => {
        const known = list(latest.properties);
        if (target && !known.some(each => each.id === id)) throw Error('Esta propriedade não existe mais.');
        return {properties: target ? known.map(each => each.id === id ? next : each) : [...known, next]};
      }, {strict: true});
      // Where the columns were chosen one by one, the new one enters too.
      if (!target && saved && list(config().visible_properties).length) configure({visible_properties: [...config().visible_properties, id]});
    });
    fit();
  }

  return {filters, sorts, options, column, property, forLayout, ask: (target, anchor, action) => action === 'property' ? property(null, anchor) : column(target, anchor)};
}
