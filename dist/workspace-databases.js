import {arranged, asRecord, baseLayouts, createBaseView, layoutGlyph} from './workspace-base-view.js';
import {createBaseTools} from './workspace-base-tools.js';

const nameOrder = new Intl.Collator('pt-BR', {numeric: true, sensitivity: 'base'});
const everything = {id: null, name: 'Todos os registros'};
const blankBase = 'Nova base';

/** The screen of the bases: the list of them, or one with its name, its views and its records.
 *  `ctx` is what the workspace shares with everything that shows a base. */
export function mountWorkspaceDatabases(host, {ctx, onOpenDatabase, beside = false}) {
  const {el, button, menus} = ctx, doc = host.ownerDocument;
  // The view each base was left in, and what was arranged in the one nobody saved.
  const chosen = new Map(), drafts = new Map(), saving = new Map();
  let selected = null, visible = false, destroyed = false, rows = [], loading = false, error = '', ticket = 0, naming = false;
  let screen = null;

  const database = () => ctx.database(selected);
  const views = () => ctx.viewsOf(selected);
  function view() {
    const own = views(), id = chosen.has(selected) ? chosen.get(selected) : own[0]?.id || null;
    return own.find(each => each.id === id) || {...everything, layout: 'table', config: {}, ...drafts.get(selected)};
  }

  /** A change of the view that is open. The one with all the records keeps it only here, until somebody saves it as a view. */
  function configure({layout, ...config}, target = view()) {
    const merge = base => ({layout: layout || base.layout, config: {...base.config, ...config}});
    const base = selected;
    if (!target.id) {
      drafts.set(base, merge(target));
      draw();
      return;
    }
    const reread = 'filters' in config || 'sort' in config;
    ctx.keepView({...target, ...merge(target)});
    draw();
    const run = async () => {
      try {
        for (let turn = 0; ; turn++) {
          const latest = ctx.view(target.id);
          if (!latest) return;
          try {
            const saved = await ctx.persistently(() => ctx.request(`/workspace-databases/${base}/views/${target.id}`, {method: 'PATCH',
              body: {...merge(latest), expected_revision: latest.revision, idempotency_key: crypto.randomUUID()}}));
            if (!saved?.item?.id) throw Error('A resposta não confirmou a mudança.');
            // What came after this one is still on its way: only the number of the version is taken.
            ctx.keepView({...ctx.view(target.id), revision: saved.item.revision});
            break;
          } catch (failure) {
            if (failure?.code !== 'work_revision_conflict' || turn) throw failure;
            await ctx.loadCatalog();
            ctx.keepView({...ctx.view(target.id), ...merge(ctx.view(target.id))});
          }
        }
        ctx.changed({kind: 'view', from: api});
      } catch (failure) {
        if (destroyed) return;
        ctx.say(ctx.message(failure, 'Não deu para guardar esta visualização. Tente de novo.'));
        await ctx.loadCatalog().catch(() => {});
        draw();
      }
      if (reread && !destroyed && selected === base) void load();
    };
    const turn = (saving.get(target.id) || Promise.resolve()).then(run);
    saving.set(target.id, turn);
  }

  async function load() {
    const id = selected, mine = ++ticket;
    if (!id || destroyed || !visible) return;
    loading = true;
    if (!rows.length) draw();
    try {
      const found = await ctx.records(id, view().id);
      if (destroyed || mine !== ticket) return;
      rows = found;
      error = '';
    } catch (failure) {
      if (destroyed || mine !== ticket) return;
      error = ctx.message(failure, 'Não deu para carregar os registros.');
    }
    loading = false;
    draw();
  }

  function select(id) {
    chosen.set(selected, id);
    draw();
    screen?.tabs.querySelector('[aria-pressed=true]')?.focus({preventScroll: true});
    void load();
  }

  async function createView({name, layout, config = {}}) {
    try {
      const saved = await ctx.createView(database(), {name, layout, config: {...config, ...screen.tools.forLayout(layout, config)}});
      if (!destroyed && saved.database_id === selected) select(saved.id);
      ctx.changed({kind: 'view', from: api});
    } catch (failure) {
      if (!destroyed) ctx.say(ctx.message(failure, 'Não deu para criar a visualização. Tente de novo.'));
    }
  }

  function viewMenu(target, opener) {
    menus.open(opener, {label: target.name, width: 240, items: target.id ? [
      {label: 'Renomear', glyph: 'edit', run: () => renameView(target, opener)},
      {label: 'Duplicar', glyph: 'copy', run: () => void createView({name: `Cópia de ${target.name}`.slice(0, 160), layout: target.layout, config: target.config})},
      {line: true}, {label: 'Mover para a lixeira', glyph: 'trash', danger: true, run: () => ctx.discard({kind: 'view', id: target.id, title: target.name})},
    ] : [{label: 'Salvar como visualização', glyph: 'plus', run: () => void createView({name: 'Nova visualização', layout: target.layout, config: target.config})}]});
  }

  function renameView(target, opener) {
    screen.write(opener, {type: 'title', value: target.name, label: 'Nome da visualização', limit: 160, select: true, commit: async name => {
      if (!name) return;
      ctx.keepView({...ctx.view(target.id), name});
      draw();
      try {
        const saved = await ctx.persistently(() => ctx.request(`/workspace-databases/${target.database_id}/views/${target.id}`, {method: 'PATCH',
          body: {name, expected_revision: ctx.view(target.id).revision, idempotency_key: crypto.randomUUID()}}));
        ctx.keepView({...ctx.view(target.id), revision: saved.item.revision});
        ctx.changed({kind: 'view', from: api});
      } catch (failure) {
        if (destroyed) return;
        ctx.say(ctx.message(failure, 'Não deu para mudar o nome. Tente de novo.'));
        await ctx.loadCatalog().catch(() => {});
        draw();
      }
    }});
  }

  // Drawing.

  /** The name and the description are written where they are read. */
  function line(className, label, {placeholder = '', limit, value, save}) {
    const field = el('textarea', className);
    let before = '';
    const fit = () => {
      field.style.height = 'auto';
      field.style.height = field.scrollHeight + 'px';
    };
    field.rows = 1;
    field.maxLength = limit;
    field.placeholder = placeholder;
    field.setAttribute('aria-label', label);
    const keep = () => {
      const next = field.value.trim();
      if (next === before || !next && className.includes('title')) {
        field.value = before;
        fit();
        return;
      }
      before = next;
      save(next);
    };
    field.addEventListener('input', fit);
    field.addEventListener('blur', keep);
    field.addEventListener('keydown', event => {
      if (event.isComposing) return;
      if (event.key === 'Escape') field.value = before;
      if (event.key === 'Enter' && !event.shiftKey || event.key === 'Escape') {
        event.preventDefault();
        event.stopPropagation();
        field.blur();
      }
    });
    return {field, fit, sync() {
      if (doc.activeElement === field) return;
      before = value() || '';
      field.value = before;
      fit();
    }};
  }

  function build() {
    const base = database(), edit = ctx.canEdit(base), root = el('div', 'ws-screen'), head = el('header', 'ws-screen__head'), bar = el('div', 'ws-screen__bar');
    const tabs = el('nav', 'ws-screen__tabs'), tools = el('div', 'ws-screen__tools'), slot = el('div', 'ws-screen__body'), note = el('p', 'ws-screen__note');
    const tooling = createBaseTools(ctx, {now: () => ({database: database(), view: view()}), configure, filterButton: () => tools.filter});
    const body = createBaseView(slot, ctx, {configure, scope: () => view().id || selected, reload: () => load(), ask: tooling.ask});
    const lines = [];
    tabs.setAttribute('aria-label', 'Visualizações da base');
    note.setAttribute('role', 'status');
    if (edit) {
      lines.push(line('ws-screen__title', 'Nome da base', {limit: 160, value: () => database()?.name, save: name => void ctx.saveDatabase(database(), () => ({name}))}));
      lines.push(line('ws-screen__description', 'Descrição da base', {limit: 8000, placeholder: 'Adicionar descrição', value: () => database()?.description, save: description => void ctx.saveDatabase(database(), () => ({description}))}));
      head.append(...lines.map(each => each.field));
      const control = (label, glyph, run) => {
        const node = button(label, () => run(node), {glyph, iconOnly: true, className: 'workspace-pages__icon-button'});
        node.setAttribute('aria-haspopup', 'dialog');
        return node;
      };
      const filter = control('Filtros', 'filter', node => tooling.filters(node)), sort = control('Ordem', 'sort', node => tooling.sorts(node));
      const add = button('Novo', () => void body.create(), {className: 'workspace-pages__primary ws-screen__new'});
      add.setAttribute('aria-label', 'Novo registro');
      tools.append(filter, sort, control('Opções da visualização', 'sliders', node => tooling.options(node)), add);
      Object.assign(tools, {filter, sort});
    } else {
      const title = el('h1', 'ws-screen__title', base.name);
      title.tabIndex = -1;
      head.append(title, el('p', 'ws-screen__description', base.description || ''));
    }
    bar.append(tabs, tools);
    root.append(head, bar, note, slot);
    host.replaceChildren(root);
    screen = {id: base.id, edit, tabs, tools: tooling, bar: tools, note, body, lines, head, write: (anchor, options) => body.write(anchor, options)};
  }

  function drawTabs(current) {
    const held = screen.tabs.contains(doc.activeElement) ? doc.activeElement.dataset.workspaceDatabaseView : null;
    const {scrollLeft} = screen.tabs;
    const tab = each => {
      const on = each.id === current.id, node = button(each.name, () => on && screen.edit ? viewMenu(current, node) : select(each.id), {glyph: layoutGlyph(on ? current.layout : each.layout || 'table')});
      node.dataset.workspaceDatabaseView = each.id || '';
      node.setAttribute('aria-pressed', String(on));
      if (on && screen.edit) node.setAttribute('aria-haspopup', 'menu');
      return node;
    };
    screen.tabs.replaceChildren(...[everything, ...views()].map(tab));
    if (screen.edit) {
      const add = button('Nova visualização', () => menus.open(add, {label: 'Nova visualização', width: 220,
        items: baseLayouts.map(([layout, name]) => ({label: name, glyph: layoutGlyph(layout), run: () => void createView({name, layout})}))}), {glyph: 'plus', iconOnly: true});
      add.setAttribute('aria-haspopup', 'menu');
      screen.tabs.append(add);
    }
    if (held !== null) [...screen.tabs.children].find(node => node.dataset.workspaceDatabaseView === held)?.focus({preventScroll: true});
    // The open one is always whole on the screen.
    screen.tabs.scrollLeft = 0;
    const strip = screen.tabs.getBoundingClientRect(), open = screen.tabs.querySelector('[aria-pressed=true]')?.getBoundingClientRect();
    screen.tabs.scrollLeft = scrollLeft;
    if (!open) return;
    const start = open.left - strip.left, end = open.right - strip.left;
    if (start < screen.tabs.scrollLeft) screen.tabs.scrollLeft = start;
    else if (end - strip.width > screen.tabs.scrollLeft) screen.tabs.scrollLeft = end - strip.width;
  }

  function draw() {
    if (destroyed || !visible) return;
    const base = database();
    if (!selected || !base) return drawList();
    if (screen?.id !== base.id || screen.edit !== ctx.canEdit(base)) {
      screen?.body.destroy();
      build();
    }
    const current = view(), {config = {}} = current;
    for (const each of screen.lines) each.sync();
    drawTabs(current);
    screen.bar.filter?.classList.toggle('is-active', Boolean(config.filters?.length));
    screen.bar.sort?.classList.toggle('is-active', Boolean(config.sort?.length));
    screen.note.replaceChildren(...(error ? [el('span', '', error), button('Tentar de novo', () => void load(), {className: 'workspace-pages__button'})] : loading && !rows.length ? [el('span', '', 'Carregando…')] : []));
    screen.body.show({database: base, view: {...current, name: current.id ? current.name : base.name}, rows: arranged(rows.map(asRecord), config), more: loading || Boolean(error)});
    if (naming) {
      naming = false;
      screen.lines[0]?.field.focus({preventScroll: true});
      screen.lines[0]?.field.select();
    }
  }

  function drawList() {
    screen?.body.destroy();
    screen = null;
    const root = el('div', 'ws-screen is-list'), title = el('h1', 'ws-screen__title', 'Bases'), known = [...ctx.databases()].sort((a, b) => nameOrder.compare(a.name, b.name));
    title.tabIndex = -1;
    root.append(title);
    if (selected) root.append(el('p', 'ws-screen__note', ctx.ready() ? 'Esta base está na lixeira ou não está aberta para você.' : 'Carregando…'));
    else if (!known.length) root.append(el('p', 'ws-screen__note', ctx.ready() ? 'Nenhuma base ainda. Uma base guarda registros em tabela, quadro, galeria ou calendário.' : 'Carregando…'));
    else {
      const items = el('ul', 'ws-screen__list');
      for (const each of known) {
        const item = el('li'), control = button(each.name, () => onOpenDatabase(each.id), {glyph: 'table'});
        control.dataset.workspaceDatabase = each.id;
        item.append(control);
        items.append(item);
      }
      root.append(items);
    }
    if (!ctx.readOnly && !beside && !selected) root.append(button('Nova base', () => void createDatabase(), {glyph: 'plus', className: 'ws-base__new'}));
    host.replaceChildren(root);
  }

  /** A base right away, already with a table: the name and the columns come as the person goes. */
  async function createDatabase() {
    if (destroyed || ctx.readOnly) return;
    try {
      const saved = (await ctx.persistently(() => ctx.request('/workspace-databases', {method: 'POST', body: createBody})))?.item;
      createBody = blankBody();
      if (!saved?.id) throw Error('A resposta não confirmou a base.');
      ctx.keepDatabase(saved);
      await ctx.createView(saved, {name: 'Tabela', layout: 'table', config: {}});
      ctx.changed({kind: 'database', from: api});
      naming = true;
      onOpenDatabase(saved.id);
    } catch (failure) {
      if (failure?.status) createBody = blankBody();
      if (!destroyed) ctx.say(ctx.message(failure, 'Não deu para criar a base. Tente de novo.'));
    }
  }
  const blankBody = () => ({name: blankBase, properties: [], idempotency_key: crypto.randomUUID()});
  let createBody = blankBody();

  const api = {
    setVisible(show) {
      if (destroyed) return;
      const opening = Boolean(show) && !visible;
      visible = Boolean(show);
      host.hidden = !visible;
      if (!opening) return;
      draw();
      void load();
    },
    openDatabase(id) {
      if (destroyed || selected === (id || null)) return;
      selected = id || null;
      rows = [];
      error = '';
      ticket++;
      draw();
      void load();
    },
    createDatabase,
    editDatabase(id) {
      naming = true;
      if (selected === id) draw();
    },
    /** The bases changed, or their records. */
    refresh({records = true} = {}) {
      draw();
      if (records) void load();
    },
    owns: from => from === api || Boolean(from) && from === screen?.body,
    destroy() {
      destroyed = true;
      screen?.body.destroy();
      host.replaceChildren();
    },
  };
  host.hidden = true;
  return api;
}
