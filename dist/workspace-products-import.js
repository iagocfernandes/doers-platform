const ORG = 'f962982e-bb37-4799-9313-237e7f0a62fa';
const STEVE = 'ba3b1d33-14d9-4b60-b155-5f915c1dc08c';
const PAYLOAD_SHA256 = 'dc50a1cc18f6251b9e9468db73a84ed03cd712d0fb13ea475a9fa89ed0e644c0';
const DBS = '/workspace-databases';
const PAGES = '/workspace-pages';
const WRITERS = new Set(['owner', 'operator']);
const idPattern = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;

function assert(condition, message) {
  if (!condition) throw new Error(message);
}

function id(value) {
  assert(typeof value === 'string' && idPattern.test(value), 'A resposta contém um UUID inválido.');
  return value;
}

function titleIs(value, title) {
  return typeof value === 'string' && value.trim().toLowerCase() === title.toLowerCase();
}

function ordered(value) {
  if (Array.isArray(value)) return value.map(ordered);
  if (value && typeof value === 'object') {
    return Object.fromEntries(Object.keys(value).sort().map(key => [key, ordered(value[key])]));
  }
  return value;
}

const equal = (left, right) => JSON.stringify(ordered(left)) === JSON.stringify(ordered(right));

function cleanDoc(node) {
  const result = {...node};
  if (node.attrs) {
    const {blockId, ...attrs} = node.attrs;
    if (Object.keys(attrs).length) result.attrs = attrs;
    else delete result.attrs;
  }
  if (node.content) result.content = node.content.map(cleanDoc);
  return result;
}

function linkedViews(document) {
  if (document.type === 'linkedWorkView') return [document.attrs];
  return (document.content || []).flatMap(linkedViews);
}

export async function readProductsImportFile(input, crypto = globalThis.crypto) {
  assert(typeof input === 'string' && input.length <= 200000, 'Escolha o JSON privado do piloto Products.');
  let payload;
  try {
    payload = JSON.parse(input);
  } catch {
    throw new Error('Não foi possível ler o arquivo JSON do piloto.');
  }
  const bytes = new TextEncoder().encode(JSON.stringify(payload));
  const digest = await crypto.subtle.digest('SHA-256', bytes);
  const hex = Array.from(new Uint8Array(digest), value => value.toString(16).padStart(2, '0')).join('');
  assert(hex === PAYLOAD_SHA256, 'O arquivo diverge da captura aprovada dos oito Products.');
  return payload;
}

function databaseDraft(plan, fields) {
  return {...plan.database, properties: plan.database.properties.map(field => ({...field, id: fields[field.id]}))};
}

function fieldMap(plan, database) {
  const expected = new Map(plan.database.properties.map(field => [field.name, field]));
  const existing = database?.properties || [];
  const byName = new Map();
  for (const field of existing) {
    const source = expected.get(field.name);
    assert(source && !byName.has(field.name) && equal(field, {...source, id: id(field.id)}),
      'A base existente tem um campo, tipo ou opções diferentes da captura.');
    byName.set(field.name, field.id);
  }
  const bindings = Object.fromEntries(plan.database.properties.map(field => [field.id, byName.get(field.name) || field.id]));
  assert(new Set(Object.values(bindings)).size === plan.database.properties.length, 'O mapeamento de campos é ambíguo.');
  return bindings;
}

function sameDatabase(actual, expected) {
  const sortFields = fields => fields.slice().sort((left, right) => left.id.localeCompare(right.id));
  return actual.name === expected.name && (actual.description || '') === (expected.description || '') &&
    equal(actual.field_labels, expected.field_labels) && equal(sortFields(actual.properties), sortFields(expected.properties));
}

function viewDraft(source, fields) {
  const {name, layout, config} = source;
  const field = key => fields[key] || key;
  const mapped = {
    ...config,
    visible_properties: config.visible_properties.map(field),
    filters: config.filters.map(rule => ({...rule, field: field(rule.field)})),
    sort: config.sort.map(rule => ({...rule, field: field(rule.field)})),
  };
  for (const name of ['group_by', 'calendar_date_field', 'timeline_end_field']) {
    if (mapped[name] != null) mapped[name] = field(mapped[name]);
  }
  return {name, layout, config: mapped};
}

function recordDraft(source, fields) {
  return {
    title: source.title,
    values: Object.fromEntries(Object.entries(source.values).map(([key, value]) => [fields[key], value])),
    document: source.document,
  };
}

function sameRecord(item, draft) {
  return item.title === draft.title && equal(item.values, draft.values) &&
    equal(cleanDoc(item.document), draft.document);
}

function sameList(rows, ids) {
  return rows.total === ids.size && rows.has_more === false && rows.rows.length === ids.size &&
    rows.rows.every(item => ids.has(item.id)) && new Set(rows.rows.map(item => item.id)).size === ids.size;
}

function productsPages(pages, databaseId) {
  return pages.filter(item => titleIs(item.title, 'Products') ||
    (databaseId != null && item.database_source_id === databaseId));
}

export function createProductsImporter({request, scope, stateStorage, signal, locks, onProgress = () => {}}) {
  assert(scope?.organizationId === ORG && scope.agentId === STEVE && WRITERS.has(scope.role),
    'Abra Trabalho na organização Doers, no vínculo Steve, com permissão de edição.');
  const actor = id(scope.actorId);
  const storageKey = ['doers-products-import-v1', ORG, STEVE, actor].join(':');
  let running = false;

  async function call(path, method, body) {
    signal?.throwIfAborted();
    const result = await request(path, {method, body, signal});
    signal?.throwIfAborted();
    assert(result?.organization_id === ORG && result.agent_id === STEVE && result.role === scope.role,
      'A resposta do painel saiu do escopo autorizado da carga.');
    if (method !== 'GET') {
      assert(result.capabilities?.[method === 'PATCH' ? 'update' : 'create'] === true,
        'A resposta deixou de confirmar permissão de edição.');
    }
    return result;
  }

  function loadState(source) {
    const raw = stateStorage.getItem(storageKey);
    if (!raw) return null;
    const state = JSON.parse(raw);
    assert(state.version === 1 && state.source === source && state.actor === actor && state.operations,
      'O estado pertence a outra conta ou captura.');
    return state;
  }

  function saveState(state) {
    signal?.throwIfAborted();
    stateStorage.setItem(storageKey, JSON.stringify(state));
  }

  async function survey(plan, state) {
    const catalog = await call(DBS, 'GET');
    const pages = (await call(PAGES, 'GET')).pages;
    const bases = catalog.databases.filter(item => titleIs(item.name, 'Products'));
    assert(bases.length <= 1, 'Há mais de uma base Products no destino.');
    const database = bases[0];
    const roots = pages.filter(item => item.parent_id == null && titleIs(item.title, 'Doers Workspace'));
    assert(roots.length <= 1, 'Há mais de uma página raiz Doers Workspace.');
    const parentId = roots.length ? id(roots[0].id) : null;
    const candidates = productsPages(pages, database?.id);
    assert(candidates.length <= 1, 'Há mais de uma página Products no destino.');

    if (state) {
      assert(parentId === state.parentId, 'O destino da página mudou desde o início da carga.');
      assert(!state.databaseId || database?.id === state.databaseId, 'A base mapeada mudou desde o início da carga.');
      assert(!candidates.length || 'page' in state.operations, 'Já existe uma página Products sem mapeamento.');
      if (database && !state.databaseId) {
        assert('database' in state.operations && sameDatabase(database, databaseDraft(plan, state.fields)),
          'Uma base preexistente fora do mapeamento apareceu durante a carga.');
      }
    } else {
      assert(!candidates.length, 'Já existe uma página Products sem mapeamento.');
      if (database) {
        const rows = await call(DBS + '/' + id(database.id) + '/records', 'GET');
        assert(database.name === 'Products' && sameList(rows, new Set()) &&
          !catalog.views.some(view => view.database_id === database.id),
          'A adoção inicial exige Products sem registros ou visualizações.');
        assert((database.description || '') === (plan.database.description || '') &&
          equal(database.field_labels || {}, database.field_labels?.title ? plan.database.field_labels : {}),
          'A descrição ou os rótulos da base existente divergem da captura.');
      }
    }
    const fields = fieldMap(plan, database);
    assert(!state || equal(fields, state.fields), 'O mapeamento dos campos da base mudou durante a carga.');
    return {database, fields, parentId, views: catalog.views};
  }

  async function entity(state, apply, operation, path, key, draft, candidate, matches) {
    const mapped = state.operations[operation];
    if (mapped) {
      assert(candidate?.id === mapped && matches(candidate), 'Uma entidade mapeada diverge da captura.');
      return mapped;
    }
    if (candidate) {
      assert(apply && operation in state.operations && matches(candidate),
        'Uma entidade existente não corresponde a uma criação pendente da carga.');
      state.operations[operation] = id(candidate.id);
      saveState(state);
      return candidate.id;
    }
    assert(apply && !state.complete, 'O lote tem operações pendentes.');
    state.operations[operation] = null;
    saveState(state);
    const {item} = await call(path, 'POST', {...draft, idempotency_key: key});
    assert(matches(item), 'A validação da entidade gravada divergiu da captura.');
    state.operations[operation] = id(item.id);
    saveState(state);
    return item.id;
  }

  async function useDatabase(plan, state, status, expected, apply) {
    let database = status.database;
    let databaseId = state.databaseId;
    if (!databaseId) {
      databaseId = await entity(state, apply, 'database', DBS, plan.keys.database, expected, database,
        item => sameDatabase(item, expected));
      state.databaseId = databaseId;
      saveState(state);
      return databaseId;
    }
    if (sameDatabase(database, expected)) {
      if (apply && state.operations.schema === null) {
        state.operations.schema = databaseId;
        saveState(state);
      }
      return databaseId;
    }
    assert(apply && !state.complete && !state.operations.schema, 'A base mapeada mudou ou tem esquema incompleto.');
    const records = await call(DBS + '/' + id(databaseId) + '/records', 'GET');
    assert(sameList(records, new Set()) && !status.views.some(view => view.database_id === databaseId),
      'A base incompleta já contém registros ou visualizações.');
    assert((database.description || '') === (expected.description || '') &&
      equal(database.field_labels || {}, database.field_labels?.title ? expected.field_labels : {}),
      'A descrição ou os rótulos existentes mudaram desde a inspeção.');
    const existing = new Set(database.properties.map(field => field.id));
    const fields = [...database.properties, ...expected.properties.filter(field => !existing.has(field.id))];
    assert(Number.isInteger(database.revision) && database.revision >= 1, 'A revisão da base é inválida.');
    state.operations.schema = null;
    saveState(state);
    ({item: database} = await call(DBS + '/' + databaseId, 'PATCH', {
      properties: fields, field_labels: expected.field_labels, expected_revision: database.revision,
      idempotency_key: plan.keys.schema,
    }));
    assert(database.id === databaseId && sameDatabase(database, expected) && equal(database.properties, fields),
      'O esquema salvo divergiu da captura.');
    state.operations.schema = databaseId;
    saveState(state);
    return databaseId;
  }

  async function perform(plan, apply) {
    let state = loadState(plan.source);
    const status = await survey(plan, state);
    if (!state) {
      assert(apply, 'A verificação requer o mapeamento iniciado no app.');
      state = {
        version: 1, source: plan.source, actor, parentId: status.parentId, fields: status.fields,
        databaseId: status.database ? id(status.database.id) : null, operations: {}, complete: false,
      };
      saveState(state);
    }
    const database = databaseDraft(plan, state.fields);
    onProgress('Conferindo o esquema de Products…');
    const databaseId = await useDatabase(plan, state, status, database, apply);
    const recordPath = DBS + '/' + databaseId + '/records';
    const listing = await call(recordPath, 'GET');
    const wanted = new Set(plan.records.map(row => row.title));
    assert(listing.has_more === false && listing.total === listing.rows.length && listing.total <= wanted.size &&
      listing.rows.every(row => wanted.has(row.title)) && new Set(listing.rows.map(row => row.title)).size === listing.total,
    'A base contém registros fora da captura ou em duplicidade.');
    const refreshed = await call(DBS, 'GET');
    const confirmedBase = refreshed.databases.find(item => item.id === databaseId);
    assert(confirmedBase && sameDatabase(confirmedBase, database), 'O esquema mudou enquanto a carga estava aberta.');
    const currentViews = refreshed.views.filter(view => view.database_id === databaseId);
    assert(currentViews.every(view => plan.views.some(source => source.name === view.name)) &&
      new Set(currentViews.map(view => view.name)).size === currentViews.length,
    'A base contém visualizações fora da captura ou em duplicidade.');

    onProgress('Conferindo as três visualizações…');
    const views = [];
    for (const source of plan.views) {
      const draft = viewDraft(source, state.fields);
      const candidate = currentViews.find(view => view.name === draft.name);
      const viewId = await entity(state, apply, 'view/' + source.sourceId, DBS + '/' + databaseId + '/views',
        source.key, draft, candidate, view => view.database_id === databaseId && view.name === draft.name &&
        view.layout === draft.layout && equal(view.config, draft.config));
      views.push({id: viewId, draft});
    }

    const records = [];
    for (const [index, source] of plan.records.entries()) {
      onProgress('Conferindo registro ' + (index + 1) + ' de ' + plan.records.length + '…');
      const draft = recordDraft(source, state.fields);
      const summary = listing.rows.find(row => row.title === draft.title);
      const current = summary ? (await call(recordPath + '/' + id(summary.id), 'GET')).item : null;
      const recordId = await entity(state, apply, 'record/' + source.sourceId, recordPath, source.key,
        draft, current, item => item.database_id === databaseId && sameRecord(item, draft));
      records.push({id: recordId, draft});
    }
    const recordIds = new Set(records.map(row => row.id));
    const reread = await call(recordPath, 'GET');
    assert(sameList(reread, recordIds), 'A releitura da base divergiu dos oito registros.');
    for (const record of records) {
      const summary = reread.rows.find(row => row.id === record.id);
      const detail = (await call(recordPath + '/' + record.id, 'GET')).item;
      const page = (await call(PAGES + '/' + record.id, 'GET')).item;
      assert(summary.title === record.draft.title && equal(summary.values, record.draft.values) &&
        detail.id === record.id && page.id === record.id && detail.database_id === databaseId && page.database_id === databaseId &&
        sameRecord(detail, record.draft) && sameRecord(page, record.draft),
      'Um registro ou seu corpo divergiu na releitura.');
    }
    const catalog = await call(DBS, 'GET');
    const bases = catalog.databases.filter(item => titleIs(item.name, 'Products'));
    const liveViews = catalog.views.filter(item => item.database_id === databaseId);
    assert(bases.length === 1 && bases[0].id === databaseId && sameDatabase(bases[0], database) &&
      liveViews.length === views.length && views.every(({id, draft}) => liveViews.some(view => view.id === id &&
        view.name === draft.name && view.layout === draft.layout && equal(view.config, draft.config))),
    'A releitura do catálogo divergiu da base ou das visualizações.');

    onProgress('Conferindo a página de Products…');
    const document = {type: 'doc', content: [{type: 'workspaceViewTabs', content:
      views.map(view => ({type: 'linkedWorkView', attrs: {viewId: view.id}})),
    }]};
    const draft = {title: 'Products', parent_id: state.parentId, database_source_id: databaseId, document};
    const candidatePages = productsPages((await call(PAGES, 'GET')).pages, databaseId);
    assert(candidatePages.length <= 1, 'Há mais de uma página Products no destino.');
    const current = candidatePages.length ? (await call(PAGES + '/' + id(candidatePages[0].id), 'GET')).item : null;
    const pageMatches = item => item.title === draft.title && item.parent_id === draft.parent_id &&
      item.database_source_id === databaseId && equal(cleanDoc(item.document), document);
    const pageId = await entity(state, apply, 'page', PAGES, plan.keys.page, draft, current, pageMatches);
    const page = (await call(PAGES + '/' + pageId, 'GET')).item;
    const pages = productsPages((await call(PAGES, 'GET')).pages, databaseId);
    assert(pages.length === 1 && pages[0].id === pageId && pageMatches(page),
      'A página Products não ficou única ou íntegra.');
    for (const block of linkedViews(page.document)) {
      const rows = await call(PAGES + '/' + pageId + '/blocks/' + id(block.blockId) + '/rows', 'GET');
      assert(sameList(rows, recordIds), 'Uma aba não mostra os oito Products.');
    }
    if (apply && !state.complete) {
      state.complete = true;
      saveState(state);
    }
    assert(state.complete, 'A conferência requer a conclusão da carga.');
    return {pageId, databaseId, registros: records.length, visualizacoes: views.length};
  }

  async function execute(plan, apply) {
    assert(!running, 'Já há uma operação em andamento.');
    running = true;
    try {
      if (!locks?.request) return await perform(plan, apply);
      return await locks.request(storageKey, {ifAvailable: true}, lock => {
        assert(lock, 'A carga já está aberta em outra janela.');
        return perform(plan, apply);
      });
    } finally {
      running = false;
    }
  }

  return {
    async inspect(plan) {
      const state = loadState(plan.source);
      const current = await survey(plan, state);
      return {
        databaseId: current.database?.id || null, parentId: current.parentId,
        fields: current.database?.properties.length || 0, complete: Boolean(state?.complete),
      };
    },
    apply: plan => execute(plan, true),
    verify: plan => execute(plan, false),
  };
}

export function mountProductsImport(host, {request, scope, onImported = () => {}, onAuth = () => {}, stateStorage}) {
  const doc = host.ownerDocument;
  const win = doc.defaultView;
  const controller = new AbortController();
  const heading = doc.createElement('h2');
  heading.textContent = 'Importar Products';
  const file = doc.createElement('input');
  file.type = 'file';
  file.accept = '.json,application/json';
  file.setAttribute('aria-label', 'Arquivo JSON Products');
  const paste = doc.createElement('textarea');
  paste.setAttribute('aria-label', 'JSON Products');
  paste.rows = 3;
  const pasteControls = doc.createElement('details');
  const pasteToggle = doc.createElement('summary');
  pasteToggle.textContent = 'Colar JSON';
  const status = doc.createElement('p');
  status.setAttribute('role', 'status');

  function button(label) {
    const element = doc.createElement('button');
    element.type = 'button';
    element.textContent = label;
    return element;
  }
  const load = button('Conferir JSON colado');
  const apply = button('Importar Products');
  const verify = button('Verificar Products');
  apply.disabled = verify.disabled = true;
  pasteControls.append(pasteToggle, paste, load);
  host.replaceChildren(heading, file, pasteControls, apply, verify, status);
  const report = message => {
    if (!controller.signal.aborted) status.textContent = message;
  };
  const importer = createProductsImporter({
    request, scope, stateStorage: stateStorage || win.localStorage,
    signal: controller.signal, locks: win.navigator.locks, onProgress: report,
  });
  let plan = null;
  let working = false;
  let verified = false;

  async function work(task) {
    if (working || controller.signal.aborted) return;
    working = true;
    file.disabled = load.disabled = paste.disabled = apply.disabled = verify.disabled = true;
    try {
      await task();
    } catch (error) {
      if (!controller.signal.aborted) {
        report(error.message || 'A operação não foi confirmada.');
        if (error.status === 401) onAuth();
      }
    } finally {
      working = false;
      if (!controller.signal.aborted) {
        file.disabled = load.disabled = paste.disabled = false;
        apply.disabled = !plan;
        verify.disabled = !plan || !verified;
      }
    }
  }

  async function read(input) {
    plan = null;
    verified = false;
    const payload = await readProductsImportFile(input, win.crypto);
    const result = await importer.inspect(payload);
    plan = payload;
    verified = result.complete;
    const destination = result.parentId ? 'Doers Workspace' : 'raiz de Trabalho';
    const base = result.databaseId ? 'Base ' + result.databaseId + ' com ' + result.fields + ' campos personalizados.' :
      'Uma base Products será criada.';
    report(base + ' Destino da página: ' + destination + '. Lote com 8 registros e 3 visualizações.');
  }

  file.addEventListener('change', () => {
    const entry = file.files?.[0];
    if (entry) void work(async () => {
      assert(entry.size <= 200000, 'O arquivo do piloto excede o tamanho esperado.');
      await read(await entry.text());
    });
  });
  load.addEventListener('click', () => void work(async () => {
    const input = paste.value;
    paste.value = '';
    await read(input);
  }));
  apply.addEventListener('click', () => void work(async () => {
    const result = await importer.apply(plan);
    verified = true;
    report('Products conferida com 8 registros e 3 visualizações.');
    onImported(result);
  }));
  verify.addEventListener('click', () => void work(async () => {
    await importer.verify(plan);
    report('Products conferida com 8 registros e 3 visualizações.');
  }));

  return {
    destroy() {
      controller.abort();
      plan = null;
      host.replaceChildren();
    },
  };
}
