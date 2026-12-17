const ORG = 'f962982e-bb37-4799-9313-237e7f0a62fa';
const STEVE = 'ba3b1d33-14d9-4b60-b155-5f915c1dc08c';
const DATABASES = '/workspace-databases';
const PAGES = '/workspace-pages';
const MAX_FILE = 50 * 1024 * 1024;
const MAX_CATALOG = 500000;
const MAX_PAGES = 500;
const MAX_ATTACHMENT = 20 * 1024 * 1024;
const ATTACHMENT_TYPES = {pdf: 'application/pdf', png: 'image/png', jpg: 'image/jpeg', jpeg: 'image/jpeg', json: 'application/json'};
const BASE_FIELDS = new Set(['title', 'created_at', 'updated_at']);
const DATES = ['created_at', 'updated_at'];
const TYPES = new Set(['text', 'number', 'select', 'multi_select', 'date', 'checkbox', 'url', 'email', 'phone_number', 'relation']);
const LAYOUTS = new Set(['table', 'board', 'calendar', 'list', 'gallery', 'timeline']);
const FILTERS = new Set(['equals', 'not_equals', 'contains', 'is_any_of']);
const UUID = /^[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}$/;
const BLOCKED = new Set([
  '3b3d44c5-93d8-8048-b6c0-000bd2e11a07', '3b3d44c5-93d8-808b-9bf7-000cd0687f6b',
  '3b3d44c5-93d8-8064-945b-d3a4a57136ff', '3c7d44c5-93d8-8029-82b3-d0501d5bf328',
  '3c7d44c5-93d8-8083-b191-feab5af3daa3', '3c7d44c5-93d8-808e-ae60-c95459b2def3',
]);
const EMPTY = {type: 'doc', content: [{type: 'paragraph'}]};
const BLOCKS = ['paragraph', 'heading', 'bulletList', 'orderedList', 'taskList', 'table', 'blockquote',
  'horizontalRule', 'linkedWorkView', 'workspacePageLink', 'workspaceToggle', 'workspaceViewTabs'];
const INLINE = ['text', 'hardBreak'];
const CHILDREN = {
  doc: BLOCKS, workspaceToggle: BLOCKS, blockquote: BLOCKS, listItem: BLOCKS, taskItem: BLOCKS,
  tableCell: BLOCKS, tableHeader: BLOCKS, paragraph: INLINE, heading: INLINE,
  bulletList: ['listItem'], orderedList: ['listItem'], taskList: ['taskItem'], table: ['tableRow'],
  tableRow: ['tableCell', 'tableHeader'], workspaceViewTabs: ['linkedWorkView'],
};
const NODE_ATTRS = {
  heading: ['level'], orderedList: ['start', 'type'], taskItem: ['checked'], workspaceToggle: ['level'],
  tableCell: ['colspan', 'rowspan', 'colwidth', 'align'], tableHeader: ['colspan', 'rowspan', 'colwidth', 'align'],
  workspacePageLink: ['pageId'], linkedWorkView: ['viewId', 'config'],
};
const MARKS = new Set(['bold', 'italic', 'strike', 'code']);
const ENCODER = new TextEncoder();
const NAMESPACE = Uint8Array.from('6ba7b8119dad11d180b400c04fd430c8'.match(/../g), octet => parseInt(octet, 16));
const used = (object, key) => Object.hasOwn(object, key);
const object = value => value != null && typeof value === 'object' && !Array.isArray(value);
const folded = name => name.trim().toLowerCase();

function require(condition, message) {
  if (!condition) throw new Error(message);
}

function uuid(value) {
  require(typeof value === 'string' && UUID.test(value), 'O plano ou a resposta contém um UUID inválido.');
  return value;
}

function shape(value, required, optional = []) {
  require(object(value) && required.every(key => used(value, key)) &&
    Object.keys(value).every(key => required.includes(key) || optional.includes(key)),
  'O plano contém chaves ausentes ou fora do contrato.');
}

function array(value, maximum) {
  require(Array.isArray(value) && value.length <= maximum, 'Uma coleção do plano é inválida ou excede o limite do app.');
  return value;
}

function text(value, maximum = 160, nonempty = true) {
  require(typeof value === 'string' && value === value.trim() && [...value].length <= maximum &&
    (!nonempty || value.length) && !/[\x00-\x08\x0b\x0c\x0e-\x1f]/.test(value),
  'O plano contém texto não normalizado ou acima do limite do app.');
}

function distinct(values) {
  require(new Set(values).size === values.length, 'Há títulos, opções ou chaves duplicados no mesmo escopo.');
}

function orderJson(value) {
  if (Array.isArray(value)) return value.map(orderJson);
  if (!object(value)) return value;
  return Object.fromEntries(Object.entries(value).sort(([a], [b]) => a < b ? -1 : a > b ? 1 : 0)
    .map(([key, child]) => [key, orderJson(child)]));
}

const serialized = value => JSON.stringify(orderJson(value));
const equal = (left, right) => serialized(left) === serialized(right);
const size = value => ENCODER.encode(JSON.stringify(value)).byteLength;
const hex = bytes => Array.from(bytes, byte => byte.toString(16).padStart(2, '0')).join('');

function backendSize(value, ascii = true) {
  const json = JSON.stringify(value);
  let spaces = 0;
  let quoted = false;
  let escape = false;
  for (const character of json) {
    if (escape) escape = false;
    else if (character === '\\' && quoted) escape = true;
    else if (character === '"') quoted = !quoted;
    else if (!quoted && (character === ',' || character === ':')) spaces++;
  }
  return spaces + (ascii ? json.replace(/[^\x00-\x7f]/g, '......').length : ENCODER.encode(json).byteLength);
}

async function digest(crypto, string) {
  return hex(new Uint8Array(await crypto.subtle.digest('SHA-256', ENCODER.encode(string))));
}

async function stable(crypto, operation) {
  const name = ENCODER.encode('doers-notion-workspace-v1/' + operation);
  const bytes = new Uint8Array(NAMESPACE.length + name.length);
  bytes.set(NAMESPACE);
  bytes.set(name, NAMESPACE.length);
  const hash = new Uint8Array(await crypto.subtle.digest('SHA-1', bytes));
  hash[6] = (hash[6] & 15) | 80;
  hash[8] = (hash[8] & 63) | 128;
  const value = hex(hash.slice(0, 16));
  return [value.slice(0, 8), value.slice(8, 12), value.slice(12, 16), value.slice(16, 20), value.slice(20)].join('-');
}

function validDate(value) {
  return typeof value === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(value) &&
    !value.startsWith('0000-') && Number.isFinite(Date.parse(value + 'T00:00:00Z')) &&
    new Date(value + 'T00:00:00Z').toISOString().slice(0, 10) === value;
}

function number(value) { return typeof value === 'number' && Number.isFinite(value) && Math.abs(value) <= 1e15; }
function without(value, keys) { return Object.fromEntries(Object.entries(value).filter(([key]) => !keys.includes(key))); }
function matches(item, data) { return Object.entries(data).every(([key, value]) => equal(item[key], value)); }

function validateValue(field, value) {
  const kind = field.type;
  if (['text', 'url', 'email', 'phone_number'].includes(kind)) text(value, 2000, kind !== 'text' && kind !== 'phone_number');
  if (kind === 'url') {
    let url;
    try { url = new URL(value); } catch { throw new Error('Há uma URL inválida no plano.'); }
    require(['https:', 'http:'].includes(url.protocol) && !!url.hostname && !/\s/.test(value) && !url.username && !url.password,
      'Uma URL do plano é inválida ou contém credenciais na autoridade.');
  }
  if (kind === 'email') require(/^[^@\s]+@[^@\s]+$/.test(value), 'Há um e-mail inválido no plano.');
  if (kind === 'number') require(number(value), 'Há um número inválido no plano.');
  if (kind === 'checkbox') require(typeof value === 'boolean', 'Há um checkbox com valor inválido.');
  if (kind === 'date') require(validDate(value), 'Há uma data inválida no plano.');
  if (kind === 'select') require(field.options.includes(value), 'Há um valor fora das opções da propriedade.');
  if (kind === 'multi_select') {
    require(array(value, 50).every(option => field.options.includes(option)), 'Há valores fora das opções da propriedade.');
    distinct(value);
  }
}

function stripIds(node) {
  const output = {...node};
  if (node.attrs) {
    const attrs = without(node.attrs, ['blockId']);
    if (Object.keys(attrs).length) output.attrs = attrs;
    else delete output.attrs;
  }
  if (node.content) output.content = node.content.map(stripIds);
  return output;
}

function validateAttrs(type, attrs) {
  shape(attrs, [], ['blockId', ...(NODE_ATTRS[type] || [])]);
  if (used(attrs, 'blockId')) {
    require(type !== 'doc' && !INLINE.includes(type), 'Um elemento do documento contém identificador de bloco inválido.');
    uuid(attrs.blockId);
  }
  if (type === 'heading' || type === 'workspaceToggle') {
    require(Number.isInteger(attrs.level) && attrs.level >= (type === 'heading' ? 1 : 0) && attrs.level <= 3,
      'Um nível do documento é incompatível.');
  }
  if (used(attrs, 'start')) require(Number.isInteger(attrs.start) && attrs.start > 0 && attrs.start <= 10000, 'Uma lista numerada é incompatível.');
  if (used(attrs, 'checked')) require(typeof attrs.checked === 'boolean', 'Uma lista de tarefas é incompatível.');
  for (const key of ['colspan', 'rowspan']) {
    if (used(attrs, key)) require(attrs[key] === 1, 'Uma célula combinada é incompatível.');
  }
  if (used(attrs, 'colwidth')) {
    const width = attrs.colwidth;
    require(width === null || Array.isArray(width) && width.length === 1 && Number.isInteger(width[0]) &&
      width[0] >= 1 && width[0] <= 10000, 'Uma largura de célula é incompatível.');
  }
  for (const key of ['type', 'align']) {
    if (used(attrs, key)) require(attrs[key] === null, 'Um atributo do documento é incompatível.');
  }
}

function pageAppearance(value) {
  shape(value, [], ['emoji', 'notion_icon', 'notion_cover']);
  if (used(value, 'emoji')) {
    require(typeof value.emoji === 'string' && [...value.emoji].length >= 1 && [...value.emoji].length <= 16 &&
      !used(value, 'notion_icon') && !/[\p{Cc}\p{Zl}\p{Zp}]/u.test(value.emoji), 'O ícone da página é incompatível.');
  }
  if (used(value, 'notion_icon')) require(/^[a-z0-9-]{1,80}_[a-z]{1,16}$/.test(value.notion_icon), 'O ícone da página é incompatível.');
  if (used(value, 'notion_cover')) require(/^[a-zA-Z0-9_-]{1,120}\.(?:jpg|jpeg|png|webp)$/.test(value.notion_cover), 'A capa da página é incompatível.');
  return value;
}

class WorkspacePlan {
  constructor(raw, crypto, hash) {
    shape(raw, ['version', 'placement', 'databases', 'pages']);
    require(raw.version === 1 && equal(raw.placement, {organization: 'Doers', agent: 'Steve'}),
      'O plano precisa declarar Doers e Steve como destino.');
    this.crypto = crypto;
    this.hash = hash;
    this.databases = new Map();
    this.views = new Map();
    this.records = new Map();
    this.pages = new Map();
    this.sources = new Set();
    this.fields = new Map();
    this.fieldIds = new Map();
    this.keys = new Map();
    for (const db of array(raw.databases, 50)) {
      shape(db, ['id', 'name', 'properties', 'views', 'records'], ['description', 'field_labels']);
      this.add(this.databases, db.id, db.name, db);
      if (used(db, 'description')) text(db.description, 8000, false);
      if (used(db, 'field_labels')) {
        shape(db.field_labels, [], [...BASE_FIELDS]);
        for (const label of Object.values(db.field_labels)) text(label);
      }
      for (const view of array(db.views, 50)) {
        shape(view, ['id', 'name', 'layout', 'config']);
        require(LAYOUTS.has(view.layout), 'Uma visualização tem layout incompatível.');
        this.add(this.views, view.id, view.name, {db, view});
      }
      distinct(db.views.map(view => folded(view.name)));
      for (const row of array(db.records, 500)) {
        shape(row, ['id', 'title', 'values'], ['document']);
        this.add(this.records, row.id, row.title, {db, row});
      }
    }
    distinct(raw.databases.map(db => folded(db.name)));
    for (const page of array(raw.pages, MAX_PAGES)) {
      shape(page, ['id', 'title'], ['parent_id', 'database_source_id', 'appearance', 'document']);
      this.add(this.pages, page.id, page.title, page);
      if (page.database_source_id != null) require(this.databases.has(page.database_source_id), 'Uma página cita uma base fora do plano.');
      if (used(page, 'appearance')) pageAppearance(page.appearance);
    }
    distinct(raw.pages.map(page => JSON.stringify([page.parent_id ?? null, folded(page.title)])));
    require(this.databases.size || this.pages.size, 'O plano está vazio.');
  }

  add(index, key, name, value) {
    uuid(key);
    text(name);
    require(!BLOCKED.has(key) && !folded(name).replace(/[^a-z0-9]/g, '').startsWith('loginsesenhas'),
      'O plano inclui uma fonte de credenciais excluída desta carga.');
    require(!this.sources.has(key), 'O plano reutiliza um UUID de origem.');
    this.sources.add(key);
    index.set(key, value);
  }

  async initialize() {
    const depth = new Map();
    const pending = new Set();
    const visit = item => {
      if (depth.has(item.id)) return depth.get(item.id);
      require(!pending.has(item.id) && pending.size <= 8, 'A hierarquia contém ciclo ou excede oito níveis.');
      pending.add(item.id);
      const parent = item.parent_id;
      require(parent == null || this.pages.has(parent) || this.records.has(parent), 'Um pai de página está fora do plano.');
      const result = this.pages.has(parent) ? visit(this.pages.get(parent)) + 1 : Number(parent != null);
      require(result <= 8, 'A hierarquia excede oito níveis.');
      depth.set(item.id, result);
      pending.delete(item.id);
      return result;
    };
    for (const item of this.pages.values()) visit(item);
    this.pageOrder = [...depth.keys()];
    for (const [key, db] of this.databases) {
      const fields = new Map();
      const ids = new Map([...BASE_FIELDS].map(name => [name, name]));
      for (const prop of array(db.properties, 50)) {
        shape(prop, ['id', 'name', 'type'], ['options', 'target_database_id']);
        text(prop.id);
        text(prop.name);
        const options = array(used(prop, 'options') ? prop.options : [], 50);
        options.forEach(option => text(option));
        distinct(options);
        require(!ids.has(prop.id) && TYPES.has(prop.type), 'A definição de propriedade é duplicada ou incompatível.');
        require(!options.length || ['select', 'multi_select'].includes(prop.type), 'A propriedade possui opções incompatíveis.');
        require(prop.type === 'relation' ? this.databases.has(prop.target_database_id) : !used(prop, 'target_database_id'),
          'Uma relação de propriedade aponta para uma base fora do plano.');
        fields.set(prop.id, {...prop, options});
        ids.set(prop.id, await stable(this.crypto, 'property/' + key + '/' + prop.id));
      }
      distinct([...fields.values()].map(field => folded(field.name)));
      this.fields.set(key, fields);
      this.fieldIds.set(key, ids);
    }
    const local = new Map([...this.sources].map(key => [key, key]));
    for (const {db, row} of this.records.values()) {
      const values = {...this.values(db.id, row.values, local, false), ...this.values(db.id, row.values, local, true)};
      require(backendSize(values) <= 16000, 'Um registro excede o limite das propriedades.');
    }
    this.catalogSize = 0;
    for (const [source] of this.databases) this.catalogSize += backendSize(this.database(source, local)) + 256;
    for (const [source] of this.views) this.catalogSize += backendSize(this.view(source, local)) + 256;
    require(this.catalogSize <= MAX_CATALOG, 'O plano excede o limite do catálogo.');
    for (const step of this.steps(local)) {
      require(size({...step.body, idempotency_key: step.source || STEVE}) <= 131072, 'Uma operação excede o limite do painel.');
      this.keys.set(step.operation, await stable(this.crypto, step.operation));
    }
    this.counts = {bases: this.databases.size, registros: this.records.size, visualizacoes: this.views.size,
      paginas: this.pages.size, operacoesPlanejadas: this.keys.size};
  }

  database(source, mapped, shell = false) {
    const db = this.databases.get(source);
    const output = without(db, ['id', 'properties', 'records', 'views', 'description']);
    if (db.description) output.description = db.description;
    output.properties = shell ? [] : [...this.fields.get(source)].map(([key, value]) => {
      const field = {...value, id: this.fieldIds.get(source).get(key)};
      if (field.type === 'relation') field.target_database_id = mapped.get(field.target_database_id);
      return field;
    });
    return output;
  }

  relation(db, key, values, mapped) {
    const destination = this.fields.get(db).get(key).target_database_id;
    array(values, 50);
    distinct(values);
    return values.map(value => {
      require(this.records.get(value)?.db.id === destination && mapped.has(value), 'Uma relação cita registro ausente ou de outra base.');
      return mapped.get(value);
    });
  }

  values(db, values, mapped, relations) {
    require(object(values), 'As propriedades de um registro são inválidas.');
    const fields = this.fields.get(db);
    const result = [];
    for (const [key, value] of Object.entries(values)) {
      const field = fields.get(key);
      require(field, 'O registro cita uma propriedade ausente do esquema.');
      if (value == null || (field.type === 'relation') !== relations) continue;
      if (!relations) validateValue(field, value);
      result.push([this.fieldIds.get(db).get(key), relations ? this.relation(db, key, value, mapped) : value]);
    }
    return Object.fromEntries(result);
  }

  viewConfig(db, input, mapped, override = false) {
    shape(input, [], ['filters', 'sort', 'group_by', 'visible_properties', 'calendar_date_field', 'timeline_end_field',
      ...(override ? ['layout'] : [])]);
    const fields = this.fields.get(db);
    const ids = this.fieldIds.get(db);
    const result = {...input};
    const field = key => {
      require(ids.has(key), 'Uma configuração de visualização cita um campo ausente.');
      return ids.get(key);
    };
    if (used(input, 'layout')) require(LAYOUTS.has(input.layout), 'Um bloco usa layout incompatível.');
    if (input.group_by != null) result.group_by = field(input.group_by);
    for (const key of ['calendar_date_field', 'timeline_end_field']) {
      if (input[key] == null) continue;
      require(DATES.includes(input[key]) || fields.get(input[key])?.type === 'date', 'A visualização cita um campo de data incompatível.');
      result[key] = field(input[key]);
    }
    if (used(input, 'visible_properties')) result.visible_properties = array(input.visible_properties, ids.size).map(field);
    if (used(input, 'sort')) {
      result.sort = array(input.sort, 3).map(rule => {
        shape(rule, ['field', 'direction']);
        require(['asc', 'desc'].includes(rule.direction), 'Uma ordenação da visualização é inválida.');
        return {...rule, field: field(rule.field)};
      });
    }
    if (used(input, 'filters')) {
      result.filters = array(input.filters, 20).map(rule => {
        shape(rule, ['field', 'operator', 'value']);
        const target = field(rule.field);
        let value = rule.value;
        require(FILTERS.has(rule.operator), 'Um filtro tem operador incompatível.');
        if (rule.operator === 'is_any_of') {
          require(array(value, 50).length && value.every(item => typeof item === 'string'),
            'Os valores de um filtro são incompatíveis.');
        } else {
          require(value === null || typeof value === 'boolean' || typeof value === 'string' || number(value),
            'O valor de um filtro é incompatível.');
        }
        for (const item of Array.isArray(value) ? value : [value]) {
          if (typeof item === 'string') require([...item].length <= 2000, 'O valor de um filtro é longo demais.');
        }
        if (value != null && fields.get(rule.field)?.type === 'relation') {
          value = Array.isArray(value) ? this.relation(db, rule.field, value, mapped) :
            this.relation(db, rule.field, [value], mapped)[0];
        }
        return {...rule, field: target, value};
      });
    }
    if (!override) {
      result.filters ??= [];
      result.sort ??= [];
      result.group_by ??= null;
      result.visible_properties ??= [];
      result.calendar_date_field ??= 'created_at';
      if (result.timeline_end_field == null) delete result.timeline_end_field;
    }
    require(backendSize(result) <= 12000, 'Uma configuração de visualização é longa demais.');
    return result;
  }

  view(source, mapped) {
    const {db, view} = this.views.get(source);
    return {name: view.name, layout: view.layout, config: this.viewConfig(db.id, view.config, mapped)};
  }

  document(document, mapped) {
    if (document == null) return EMPTY;
    let count = 0;
    const blockIds = new Set();
    const visit = (input, allowed, depth) => {
      shape(input, ['type'], ['attrs', 'text', 'content', 'marks']);
      require(++count <= 1000 && depth <= 12 && allowed.includes(input.type), 'Um documento contém um bloco incompatível ou excede os limites do app.');
      const {type} = input;
      const attrs = input.attrs ?? {};
      validateAttrs(type, attrs);
      if (attrs.blockId) {
        require(!blockIds.has(attrs.blockId), 'Um documento reutiliza o UUID de um bloco.');
        blockIds.add(attrs.blockId);
      }
      const node = {type};
      const mappedAttrs = without(attrs, ['blockId']);
      if (type === 'workspacePageLink') {
        require(this.pages.has(attrs.pageId) || this.records.has(attrs.pageId), 'O documento cita uma página fora do plano.');
        mappedAttrs.pageId = mapped.get(attrs.pageId);
      }
      if (type === 'linkedWorkView') {
        require(this.views.has(attrs.viewId), 'O documento cita uma visualização fora do plano.');
        mappedAttrs.viewId = mapped.get(attrs.viewId);
        if (attrs.config != null) mappedAttrs.config = this.viewConfig(this.views.get(attrs.viewId).db.id, attrs.config, mapped, true);
      }
      if (Object.keys(mappedAttrs).length) node.attrs = mappedAttrs;
      let plain = '';
      if (type === 'text') {
        require(typeof input.text === 'string' && input.text.length && !/[\x00-\x08\x0b\x0c\x0e-\x1f]/.test(input.text),
          'Um trecho do documento é incompatível.');
        node.text = plain = input.text;
      } else {
        require(!used(input, 'text'), 'Um trecho de texto está no tipo de bloco errado.');
      }
      if (used(input, 'marks')) {
        require(INLINE.includes(type), 'Um bloco possui marcas incompatíveis.');
        array(input.marks, 4).forEach(mark => {
          shape(mark, ['type']);
          require(MARKS.has(mark.type), 'Uma marca de texto é incompatível.');
        });
        distinct(input.marks.map(mark => mark.type));
        node.marks = input.marks;
      }
      if (CHILDREN[type]) {
        const children = array(input.content ?? [], type === 'table' || type === 'tableRow' ? 20 : type === 'workspaceViewTabs' ? 50 : 1000);
        require(children.length || ['paragraph', 'heading'].includes(type), 'Um bloco obrigatório está vazio.');
        if (['listItem', 'taskItem', 'workspaceToggle'].includes(type)) require(children[0]?.type === 'paragraph', 'Um bloco de lista é incompatível.');
        const nested = children.map(child => visit(child, CHILDREN[type], depth + 1));
        if (type === 'table') require(new Set(nested.map(([row]) => row.content.length)).size === 1, 'Uma tabela possui linhas incompatíveis.');
        if (used(input, 'content')) node.content = nested.map(([block]) => block);
        const separator = INLINE.includes(CHILDREN[type][0]) ? '' : type === 'tableRow' ? ' | ' : '\n';
        plain = nested.map(([, value]) => value).join(separator);
        if (type === 'taskItem') plain = (attrs.checked ? '[x] ' : '[ ] ') + plain;
      } else {
        require(!used(input, 'content'), 'Um bloco contém filhos incompatíveis.');
      }
      if (type === 'workspacePageLink') plain = '[Página vinculada]';
      if (type === 'linkedWorkView') plain = '[Visualização vinculada de tarefas]';
      if (type === 'hardBreak') plain = '\n';
      return [node, plain];
    };
    const [result, plain] = visit(document, ['doc'], 0);
    require([...plain].length <= 16000 && backendSize(result, false) <= 32768, 'Um documento excede o limite de texto ou tamanho do app.');
    return result;
  }

  page(source, mapped) {
    const page = this.pages.get(source);
    const body = {title: page.title, parent_id: mapped.get(page.parent_id) ?? null};
    if (page.database_source_id != null) body.database_source_id = mapped.get(page.database_source_id);
    if (page.appearance && Object.keys(page.appearance).length) body.appearance = page.appearance;
    return body;
  }

  *steps(mapped) {
    const create = (kind, source, path, body) => ({operation: kind + '/' + source, source, path, body, method: 'POST'});
    const patch = (kind, source, path, body) => ({operation: kind + '/' + source, path, body: {...body, expected_revision: 1}, method: 'PATCH'});
    for (const [source] of this.databases) yield create('database', source, DATABASES, this.database(source, mapped, true));
    for (const [source] of this.databases) {
      const {properties} = this.database(source, mapped);
      if (properties.length) yield patch('schema', source, DATABASES + '/' + mapped.get(source), {properties});
    }
    for (const [source, {db, row}] of this.records) {
      yield create('record', source, DATABASES + '/' + mapped.get(db.id) + '/records',
        {title: row.title, values: this.values(db.id, row.values, mapped, false)});
    }
    for (const [source, {db}] of this.views) {
      yield create('view', source, DATABASES + '/' + mapped.get(db.id) + '/views', this.view(source, mapped));
    }
    for (const source of this.pageOrder) yield create('page', source, PAGES, this.page(source, mapped));
    for (const [source, {db, row}] of this.records) {
      const values = this.values(db.id, row.values, mapped, true);
      const document = this.document(row.document, mapped);
      if (Object.keys(values).length || !equal(document, EMPTY)) {
        yield patch('record-content', source, DATABASES + '/' + mapped.get(db.id) + '/records/' + mapped.get(source), {values, document});
      }
    }
    for (const [source, page] of this.pages) {
      const document = this.document(page.document, mapped);
      if (!equal(document, EMPTY)) yield patch('page-content', source, PAGES + '/' + mapped.get(source), {document});
    }
  }
}

export async function readWorkspacePlan(input, crypto = globalThis.crypto) {
  require(typeof input === 'string' && ENCODER.encode(input).byteLength <= MAX_FILE, 'Escolha o plano JSON privado (até 50 MiB).');
  let raw;
  try { raw = JSON.parse(input); } catch { throw new Error('O arquivo contém JSON inválido.'); }
  const plan = new WorkspacePlan(raw, crypto, await digest(crypto, serialized(raw)));
  await plan.initialize();
  return plan;
}

function assertPlan(plan) {
  require(plan instanceof WorkspacePlan && plan.counts, 'Valide o arquivo do plano antes de continuar.');
}

class RestrictedSupplement {
  constructor(original, composed) {
    this.original = original;
    this.composed = composed;
    this.hash = composed.hash;
    for (const [id, db] of original.databases) {
      require(equal(db, composed.databases.get(id)), 'A carga adicional não pode alterar nem acrescentar registros em uma base antiga.');
    }
    for (const [id, page] of original.pages) {
      require(equal(page, composed.pages.get(id)), 'A carga adicional não pode alterar páginas antigas.');
    }
    this.allowlist = new Set([...composed.sources].filter(id => !original.sources.has(id)));
    require(this.allowlist.size > 0, 'A carga adicional não contém itens novos.');
    for (const [id, {db}] of [...composed.records, ...composed.views]) {
      require(!this.allowlist.has(id) || this.allowlist.has(db.id), 'Registros e visualizações novos exigem uma base nova.');
    }
    const count = index => [...index.keys()].filter(id => this.allowlist.has(id)).length;
    const identity = new Map([...composed.sources].map(id => [id, id]));
    this.counts = {bases: count(composed.databases), registros: count(composed.records),
      visualizacoes: count(composed.views), paginas: count(composed.pages),
      operacoesPlanejadas: [...this.steps(identity)].length};
  }

  *steps(mapped) {
    for (const step of this.composed.steps(mapped)) {
      const source = step.source || step.operation.split('/')[1];
      if (this.allowlist.has(source)) yield {...step, entity: source};
    }
  }
}

export async function readRestrictedWorkspaceSupplement(input, crypto = globalThis.crypto) {
  require(typeof input === 'string' && ENCODER.encode(input).byteLength <= MAX_FILE, 'Escolha o complemento JSON privado (até 50 MiB).');
  let raw;
  try { raw = JSON.parse(input); } catch { throw new Error('O arquivo contém JSON inválido.'); }
  shape(raw, ['kind', 'original', 'composed']);
  require(raw.kind === 'restricted-supplement', 'O arquivo não é uma carga adicional protegida.');
  const original = await readWorkspacePlan(serialized(raw.original), crypto);
  const composed = await readWorkspacePlan(serialized(raw.composed), crypto);
  return new RestrictedSupplement(original, composed);
}

class RestrictedAttachments {
  constructor(supplement, files, hash) {
    this.supplement = supplement;
    this.files = files;
    this.hash = hash;
    this.counts = {arquivos: files.length, paginas: new Set(files.map(file => file.page_id)).size,
      bytes: files.reduce((total, file) => total + file.bytes.length, 0)};
  }
}

export async function readRestrictedWorkspaceAttachments(input, crypto = globalThis.crypto) {
  require(typeof input === 'string' && ENCODER.encode(input).byteLength <= MAX_FILE, 'Escolha o pacote privado de anexos (até 50 MiB).');
  let raw;
  try { raw = JSON.parse(input); } catch { throw new Error('O arquivo contém JSON inválido.'); }
  shape(raw, ['kind', 'original', 'composed', 'files']);
  require(raw.kind === 'restricted-attachments', 'O arquivo não é um pacote de anexos restritos.');
  const supplement = await readRestrictedWorkspaceSupplement(serialized({kind: 'restricted-supplement',
    original: raw.original, composed: raw.composed}), crypto);
  const files = [];
  for (const file of array(raw.files, 100)) {
    shape(file, ['page_id', 'filename', 'mime_type', 'sha256', 'data_base64']);
    require(supplement.allowlist.has(file.page_id) && supplement.composed.pages.has(file.page_id),
      'Anexos só podem ser enviados às páginas novas desta carga restrita.');
    text(file.filename, 240);
    require(ENCODER.encode(file.filename).length <= 240 && !/[\\/\x00-\x1f\x7f]/.test(file.filename), 'Nome de arquivo incompatível.');
    require(ATTACHMENT_TYPES[file.filename.split('.').at(-1).toLowerCase()] === file.mime_type, 'Tipo de arquivo incompatível.');
    require(typeof file.sha256 === 'string' && /^[a-f0-9]{64}$/.test(file.sha256), 'SHA-256 inválido no pacote.');
    const encoded = file.data_base64;
    require(typeof encoded === 'string' && encoded.length > 0 && encoded.length <= Math.ceil(MAX_ATTACHMENT / 3) * 4 &&
      encoded.length % 4 === 0 && !/[^A-Za-z0-9+/=]/.test(encoded) && !encoded.replace(/={1,2}$/, '').includes('='), 'Base64 inválido ou arquivo acima de 20 MiB.');
    let bytes;
    try { bytes = Uint8Array.from(atob(encoded), character => character.charCodeAt(0)); }
    catch { throw new Error('Base64 inválido no pacote.'); }
    require(bytes.length > 0 && bytes.length <= MAX_ATTACHMENT &&
      hex(new Uint8Array(await crypto.subtle.digest('SHA-256', bytes))) === file.sha256, 'O tamanho ou SHA-256 do arquivo diverge.');
    const starts = prefix => prefix.every((value, index) => bytes[index] === value);
    if (file.mime_type === 'image/png') require(starts([137,80,78,71,13,10,26,10]), 'Assinatura PNG inválida.');
    if (file.mime_type === 'image/jpeg') require(starts([255,216,255]), 'Assinatura JPEG inválida.');
    if (file.mime_type === 'application/pdf') require(starts([37,80,68,70,45]), 'Assinatura PDF inválida.');
    if (file.mime_type === 'application/json') {
      try { const decoded = new TextDecoder('utf-8', {fatal: true}).decode(bytes); require(!decoded.includes('\0'), 'JSON inválido.'); JSON.parse(decoded); }
      catch { throw new Error('Conteúdo JSON inválido.'); }
    }
    files.push({...without(file, ['data_base64']), bytes});
  }
  require(files.length > 0, 'O pacote não contém anexos.');
  distinct(files.map(file => serialized([file.page_id, file.filename, file.sha256])));
  for (const id of new Set(files.map(file => file.page_id))) {
    const group = files.filter(file => file.page_id === id);
    require(group.length <= 50 && group.reduce((sum, file) => sum + file.bytes.length, 0) <= 100 * 1024 * 1024,
      'Os anexos excedem o limite por página.');
  }
  const hash = await digest(crypto, serialized({supplement: supplement.hash,
    files: files.map(file => ({...without(file, ['bytes']), size: file.bytes.length}))}));
  return new RestrictedAttachments(supplement, files, hash);
}

function attachedIds(document) {
  const ids = new Set();
  const visit = node => { if (node.type === 'fileAttachment') ids.add(uuid(node.attrs?.attachmentId)); node.content?.forEach(visit); };
  visit(document);
  return ids;
}

function appendAttachments(document, ids) {
  const present = attachedIds(document);
  const desired = {...document, content: [...document.content,
    ...ids.filter(id => !present.has(id)).map(id => ({type: 'fileAttachment', attrs: {attachmentId: id}}))]};
  let count = 0;
  const visit = (node, depth) => { require(++count <= 1000 && depth <= 12, 'O documento com anexos excede os limites de blocos.'); node.content?.forEach(child => visit(child, depth + 1)); };
  visit(desired, 0);
  const plain = node => {
    if (node.type === 'text') return node.text;
    if (node.type === 'hardBreak') return '\n';
    if (node.type === 'linkedWorkView') return '[Visualização vinculada de tarefas]';
    if (node.type === 'workspacePageLink') return '[Página vinculada]';
    if (node.type === 'fileAttachment') return '[PDF anexado à tarefa]';
    const result = (node.content || []).map(plain).join(['paragraph', 'heading'].includes(node.type) ? '' : node.type === 'tableRow' ? ' | ' : '\n');
    return node.type === 'taskItem' ? (node.attrs?.checked ? '[x] ' : '[ ] ') + result : result;
  };
  require(backendSize(stripIds(desired), false) <= 32768 && backendSize(desired, false) <= 131072 &&
    [...plain(desired)].length <= 16000 &&
    size({document: desired, expected_revision: 1, idempotency_key: STEVE}) <= 131072,
  'O documento com anexos excede o limite do app; os arquivos não foram removidos.');
  return desired;
}

async function readWorkspaceImport(input, crypto) {
  require(typeof input === 'string' && ENCODER.encode(input).byteLength <= MAX_FILE,
    'Escolha o plano JSON privado (até 50 MiB).');
  let raw;
  try { raw = JSON.parse(input); } catch { throw new Error('O arquivo contém JSON inválido.'); }
  if (raw?.kind === 'restricted-attachments') return {attachments: await readRestrictedWorkspaceAttachments(input, crypto)};
  if (raw?.kind === 'restricted-supplement') return {supplement: await readRestrictedWorkspaceSupplement(input, crypto)};
  if (raw?.kind !== 'document-repair') return {plan: await readWorkspacePlan(input, crypto)};
  shape(raw, ['kind', 'original', 'documents']);
  const plan = await readWorkspacePlan(serialized(raw.original), crypto);
  const targets = array(raw.documents, 1000);
  const ids = new Map([...plan.sources].map(id => [id, id]));
  for (const target of targets) {
    shape(target, ['id', 'document']);
    require(plan.records.has(target.id) || plan.pages.has(target.id), 'A correção cita um documento de outro lote.');
    plan.document(target.document, ids);
  }
  distinct(targets.map(target => target.id));
  return {plan, targets};
}

function repairDocumentContent(document) {
  const normalized = stripIds(document);
  const cleanEditorDefaults = node => {
    if (node.type === 'linkedWorkView' && node.attrs?.config === null) delete node.attrs.config;
    node.content?.forEach(cleanEditorDefaults);
  };
  cleanEditorDefaults(normalized);
  const content = normalized.content.slice();
  while (content.length > 1) {
    const block = content.at(-1);
    // The editor adds an empty paragraph after terminal embeds so the user can keep typing.
    if (block.type !== 'paragraph' || block.content?.length || block.attrs) break;
    content.pop();
  }
  return content;
}

class Journal {
  constructor(storage, key, hash) {
    this.storage = storage;
    this.key = key;
    this.hash = hash;
    this.current = this.get('');
    require(!this.current || this.current.version === 1 && this.current.plan === hash,
      'Já existe uma carga de outro plano neste escopo.');
  }

  get(key) {
    const raw = this.storage.getItem(this.key + key);
    return raw == null ? null : JSON.parse(raw);
  }

  save(key, data) { this.storage.setItem(this.key + key, JSON.stringify(data)); }
  receipt(operation) { return this.current ? this.get('/' + operation) : null; }
  write(operation, data) { this.save('/' + operation, data); }

  begin() {
    if (!this.current) this.save('', this.current = {version: 1, plan: this.hash, complete: false});
  }

  done() { this.save('', this.current = {...this.current, complete: true}); }
}

function targetCandidates(items, property, name) {
  return items.filter(item => folded(item[property]) === folded(name));
}

function validateCandidates(journal, operation, candidates) {
  const receipt = journal.receipt(operation);
  if (receipt?.id) {
    require(candidates.length === 1 && candidates[0].id === receipt.id, 'Uma entidade mapeada mudou no destino.');
  } else {
    require(candidates.length <= (receipt ? 1 : 0), 'O destino contém uma entidade homônima fora do mapeamento.');
  }
}

export function createWorkspacePlanImporter({request, scope, stateStorage, signal, locks, onProgress = () => {}}) {
  require(scope?.organizationId === ORG && scope.agentId === STEVE && ['owner', 'operator'].includes(scope.role),
    'Abra Trabalho em Doers, no vínculo Steve, com permissão de edição.');
  const prefix = ['doers-workspace-import-v1', ORG, STEVE, uuid(scope.actorId)].join(':');
  let active = false;

  async function call(path, method = 'GET', body) {
    signal?.throwIfAborted();
    const result = await request(path, {method, body, signal});
    signal?.throwIfAborted();
    require(result?.organization_id === ORG && result.agent_id === STEVE && result.role === scope.role,
      'Uma resposta saiu do escopo autenticado do workspace.');
    if (method !== 'GET') {
      require(result.capabilities?.[method === 'PATCH' ? 'update' : 'create'] === true,
        'A resposta não confirmou permissão de edição.');
    }
    return result;
  }

  async function inventory(plan, journal, allowed = null, existing = new Map()) {
    const included = index => [...index].filter(([id]) => !allowed || allowed.has(id));
    const catalog = await call(DATABASES);
    const {pages} = await call(PAGES);
    const known = new Set();
    for (const [source, db] of included(plan.databases)) {
      const candidates = targetCandidates(catalog.databases, 'name', db.name);
      validateCandidates(journal, 'database/' + source, candidates);
      candidates.forEach(item => known.add(item.id));
      for (const view of db.views) {
        const receipt = journal.receipt('view/' + view.id);
        if (receipt?.id) known.add(receipt.id);
      }
    }
    for (const [source, page] of included(plan.pages)) {
      const parent = page.parent_id;
      const targetParent = parent == null ? null : existing.get(parent) ?? journal.receipt((plan.pages.has(parent) ? 'page/' : 'record/') + parent)?.id;
      if (targetParent === undefined) continue;
      const candidates = targetCandidates(pages.filter(item => item.parent_id === targetParent), 'title', page.title);
      validateCandidates(journal, 'page/' + source, candidates);
      candidates.forEach(item => known.add(item.id));
    }
    require(catalog.databases.filter(item => !known.has(item.id)).length + included(plan.databases).length <= 50 &&
      pages.filter(item => !known.has(item.id)).length + included(plan.pages).length <= MAX_PAGES,
    'As bases ou páginas atuais deixam capacidade insuficiente no destino.');
    const existingSize = [...catalog.databases, ...catalog.views].filter(item => !known.has(item.id))
      .reduce((total, item) => total + 256 + backendSize(without(item, ['id', 'database_id', 'revision', 'created_at', 'updated_at'])), 0);
    const identity = new Map([...plan.sources].map(id => [id, id]));
    const plannedSize = allowed ? included(plan.databases).reduce((sum, [id]) => sum + backendSize(plan.database(id, identity)) + 256, 0) +
      included(plan.views).reduce((sum, [id]) => sum + backendSize(plan.view(id, identity)) + 256, 0) : plan.catalogSize;
    require(existingSize + plannedSize <= MAX_CATALOG, 'O catálogo de destino ficaria acima do limite.');
  }

  async function allRecords(path) {
    const records = [];
    let offset = 0;
    while (true) {
      const response = await call(path + '?offset=' + offset + '&limit=100');
      records.push(...response.rows);
      if (!response.has_more) {
        require(records.length === response.total, 'O total de registros mudou durante a releitura.');
        return records;
      }
      require(response.next_offset === records.length && records.length > offset, 'A paginação do destino é inválida.');
      offset = response.next_offset;
    }
  }

  async function verify(plan, mapped, allowed = null) {
    const restricted = item => require(!allowed || item?.restricted === true && item.can_edit === true,
      'A releitura não confirmou acesso restrito e edição no item novo.');
    const catalog = await call(DATABASES);
    const bases = new Map(catalog.databases.map(item => [item.id, item]));
    for (const [source, db] of plan.databases) {
      if (allowed && !allowed.has(source)) continue;
      const databaseId = mapped.get(source);
      const actual = bases.get(databaseId);
      const expected = plan.database(source, mapped);
      restricted(actual);
      require(actual && matches(actual, expected) && actual.description === expected.description &&
        equal(actual.field_labels, expected.field_labels) &&
        targetCandidates(catalog.databases, 'name', db.name).length === 1,
      'A releitura encontrou uma base divergente ou duplicada.');
      const views = catalog.views.filter(view => view.database_id === databaseId);
      require(views.length === db.views.length, 'A releitura encontrou visualizações faltantes ou excedentes.');
      for (const view of db.views) {
        restricted(views.find(item => item.id === mapped.get(view.id)));
        require(views.some(item => item.id === mapped.get(view.id) && matches(item, plan.view(view.id, mapped))),
          'A releitura de uma visualização diverge do plano.');
      }
      const path = DATABASES + '/' + databaseId + '/records';
      const rows = await allRecords(path);
      const indexed = new Map(rows.map(row => [row.id, row]));
      require(rows.length === db.records.length && indexed.size === db.records.length,
        'A releitura de uma base encontrou registros faltantes, excedentes ou duplicados.');
      for (const row of db.records) {
        const target = mapped.get(row.id);
        const props = {...plan.values(source, row.values, mapped, false), ...plan.values(source, row.values, mapped, true)};
        require(matches(indexed.get(target) || {}, {title: row.title, values: props}), 'Um registro diverge na listagem.');
        const {item} = await call(path + '/' + target);
        restricted(item);
        require(item.id === target && item.database_id === databaseId && matches(item, {title: row.title, values: props}) &&
          equal(stripIds(item.document), plan.document(row.document, mapped)), 'O corpo ou os campos de um registro divergem na releitura.');
      }
    }
    const {pages} = await call(PAGES);
    for (const [source, page] of plan.pages) {
      if (allowed && !allowed.has(source)) continue;
      const target = mapped.get(source);
      const expected = plan.page(source, mapped);
      const siblings = targetCandidates(pages.filter(item => item.parent_id === expected.parent_id), 'title', page.title);
      const {item} = await call(PAGES + '/' + target);
      restricted(item);
      require(siblings.length === 1 && siblings[0].id === target && item.id === target && matches(item, expected) &&
        item.database_source_id === expected.database_source_id &&
        equal(stripIds(item.document), plan.document(page.document, mapped)), 'Uma página diverge na releitura ou está duplicada.');
    }
  }

  async function execute(plan, applying) {
    const journal = new Journal(stateStorage, prefix, plan.hash);
    await inventory(plan, journal);
    require(applying || journal.current?.complete, 'A verificação exige a conclusão da carga neste app.');
    if (applying) journal.begin();
    const mapped = new Map();
    const usedIds = new Set();
    let writes = 0;
    let completed = 0;
    for (const step of plan.steps(mapped)) {
      signal?.throwIfAborted();
      const payload = {...step.body, idempotency_key: plan.keys.get(step.operation)};
      const fingerprint = await digest(plan.crypto, serialized([step.method, step.path, payload]));
      const receipt = journal.receipt(step.operation);
      require(!receipt || receipt.fingerprint === fingerprint, 'Uma operação mudou desde o último envio.');
      let target = receipt?.id;
      if (!target) {
        require(applying && !journal.current.complete, 'O mapeamento ainda contém operações pendentes.');
        journal.write(step.operation, {fingerprint, id: null});
        const {item} = await call(step.path, step.method, payload);
        writes++;
        target = uuid(item.id);
        require(step.method !== 'PATCH' || step.path.endsWith('/' + target), 'Uma alteração retornou o UUID errado.');
        require(matches(item, without(step.body, ['document', 'values', 'expected_revision'])),
          'A gravação retornou metadados diferentes do plano.');
        if (step.body.values) require(matches(item.values, step.body.values), 'A gravação retornou campos diferentes do plano.');
        if (step.body.document) require(equal(stripIds(item.document), step.body.document), 'A gravação retornou um corpo diferente do plano.');
        journal.write(step.operation, {fingerprint, id: target});
      }
      if (step.source) {
        uuid(target);
        require(!usedIds.has(target), 'Duas entidades receberam o mesmo UUID no destino.');
        mapped.set(step.source, target);
        usedIds.add(target);
      }
      completed++;
      if (completed === 1 || completed % 10 === 0 || completed === plan.keys.size) {
        onProgress({stage: 'operations', completed, total: plan.keys.size});
      }
    }
    onProgress({stage: 'verify'});
    await verify(plan, mapped);
    if (applying && !journal.current.complete) journal.done();
    return {...plan.counts, escritas: writes, mapeamento: Object.fromEntries(mapped),
      propriedades: Object.fromEntries([...plan.fieldIds].map(([base, fields]) =>
        [base, Object.fromEntries([...fields].filter(([field]) => !BASE_FIELDS.has(field)))]))};
  }

  async function run(plan, applying) {
    assertPlan(plan);
    require(!active, 'Já há uma carga em andamento.');
    active = true;
    try {
      if (!locks?.request) return await execute(plan, applying);
      return await locks.request(prefix, {ifAvailable: true}, lock => {
        require(lock, 'A carga está aberta em outra janela.');
        return execute(plan, applying);
      });
    } finally {
      active = false;
    }
  }

  async function members() {
    signal?.throwIfAborted();
    const result = await request('/members', {method: 'GET', signal});
    signal?.throwIfAborted();
    require(result?.mention_agent_id === STEVE, 'A lista de membros saiu do vínculo Steve.');
    const list = array(result.members, 1000).map(member => {
      uuid(member.id);
      require(typeof member.name === 'string' && ['owner', 'operator', 'viewer'].includes(member.role),
        'A lista de membros ativos é incompatível.');
      return {id: member.id, name: member.name, role: member.role};
    });
    distinct(list.map(member => member.id));
    return list;
  }

  async function supplementContext(supplement, selected) {
    require(supplement instanceof RestrictedSupplement, 'Valide o complemento protegido antes de continuar.');
    const ids = array(selected, 2).map(uuid).sort();
    distinct(ids);
    require(ids.length === 2 && ids.includes(scope.actorId), 'Selecione as duas pessoas autorizadas, incluindo sua conta.');
    const activeMembers = await members();
    require(ids.every(id => activeMembers.some(member => member.id === id && ['owner', 'operator'].includes(member.role))),
      'As duas pessoas precisam ser membros ativos com permissão de edição.');
    const access = {readers: ids, editors: ids};
    const original = new Journal(stateStorage, prefix, supplement.original.hash);
    require(original.current?.complete, 'Use o navegador e a conta que concluíram o lote original.');
    const mapped = new Map();
    for (const [kind, index] of [['database', supplement.original.databases], ['record', supplement.original.records],
      ['view', supplement.original.views], ['page', supplement.original.pages]]) {
      for (const id of index.keys()) mapped.set(id, uuid(original.receipt(kind + '/' + id)?.id));
    }
    distinct([...mapped.values()]);
    const binding = await digest(supplement.composed.crypto, serialized({original: supplement.original.hash,
      composed: supplement.hash, allowlist: [...supplement.allowlist].sort(), access}));
    const journal = new Journal(stateStorage, prefix + '/restricted-supplement/' + supplement.hash, binding);
    return {mapped, journal, access, binding};
  }

  async function executeSupplement(supplement, selected, mode) {
    const {mapped, journal, access, binding} = await supplementContext(supplement, selected);
    const plan = supplement.composed;
    await inventory(plan, journal, supplement.allowlist, mapped);
    if (mode === 'inspect') return {...supplement.counts, completo: Boolean(journal.current?.complete), escritas: 0};
    const applying = mode === 'apply';
    require(applying || journal.current?.complete, 'Conclua a carga adicional antes de verificar.');
    if (applying) journal.begin();
    const oldIds = new Set(mapped.values());
    const usedIds = new Set(oldIds);
    let writes = 0, completed = 0;
    for (const step of supplement.steps(mapped)) {
      signal?.throwIfAborted();
      require(supplement.allowlist.has(step.entity) && !supplement.original.sources.has(step.entity),
        'Uma operação tentou alcançar um item antigo.');
      require(!step.path.split('/').some(part => oldIds.has(part)), 'A carga adicional tentou gravar em um destino antigo.');
      const restrictedCreate = step.method === 'POST' && [DATABASES, PAGES].includes(step.path);
      const payload = {...step.body, ...(restrictedCreate ? {access} : {}),
        idempotency_key: await stable(plan.crypto, 'restricted-supplement/' + binding + '/' + step.operation)};
      const fingerprint = await digest(plan.crypto, serialized([step.method, step.path, payload]));
      const receipt = journal.receipt(step.operation);
      require(!receipt || receipt.fingerprint === fingerprint, 'Uma operação ou sua lista de acesso mudou desde o último envio.');
      let target = receipt?.id;
      if (!target) {
        require(applying && !journal.current.complete, 'A carga adicional ainda tem operações pendentes.');
        journal.write(step.operation, {fingerprint, id: null});
        const {item} = await call(step.path, step.method, payload);
        writes++;
        target = uuid(item.id);
        require(!oldIds.has(target) && (step.method !== 'PATCH' || target === mapped.get(step.entity)),
          'A gravação retornou um destino antigo ou incorreto.');
        require(item.restricted === true && item.can_edit === true, 'A gravação não confirmou acesso restrito ao item.');
        require(matches(item, without(step.body, ['document', 'values', 'expected_revision'])),
          'A gravação retornou metadados diferentes do complemento.');
        if (step.body.values) require(matches(item.values, step.body.values), 'A gravação retornou campos diferentes do complemento.');
        if (step.body.document) require(equal(stripIds(item.document), step.body.document), 'A gravação retornou um corpo diferente do complemento.');
        journal.write(step.operation, {fingerprint, id: target});
      }
      uuid(target);
      require(!oldIds.has(target) && (step.method !== 'PATCH' || target === mapped.get(step.entity)),
        'O registro de retomada aponta para um destino antigo ou incorreto.');
      if (step.source) {
        require(!usedIds.has(target), 'Duas entidades receberam o mesmo UUID no destino.');
        mapped.set(step.source, target);
        usedIds.add(target);
      }
      completed++;
      if (completed === 1 || completed % 10 === 0 || completed === supplement.counts.operacoesPlanejadas) {
        onProgress({stage: 'operations', completed, total: supplement.counts.operacoesPlanejadas});
      }
    }
    onProgress({stage: 'verify'});
    await verify(plan, mapped, supplement.allowlist);
    if (applying && !journal.current.complete) journal.done();
    return {...supplement.counts, escritas: writes, restricted: true,
      mapeamento: Object.fromEntries([...mapped].filter(([id]) => supplement.allowlist.has(id)))};
  }

  async function runSupplement(supplement, selected, mode) {
    require(!active, 'Já há uma carga em andamento.');
    active = true;
    try {
      if (!locks?.request) return await executeSupplement(supplement, selected, mode);
      return await locks.request(prefix, {ifAvailable: true}, lock => {
        require(lock, 'A carga está aberta em outra janela.');
        return executeSupplement(supplement, selected, mode);
      });
    } finally { active = false; }
  }

  async function attachmentContext(batch, selected) {
    require(batch instanceof RestrictedAttachments, 'Valide o pacote privado de anexos.');
    const supplement = batch.supplement;
    const context = await supplementContext(supplement, selected);
    require(context.journal.current?.complete, 'Conclua a carga restrita antes de enviar anexos.');
    const oldIds = new Set(context.mapped.values());
    const usedIds = new Set(oldIds);
    for (const [kind, index] of [['database', supplement.composed.databases], ['record', supplement.composed.records],
      ['view', supplement.composed.views], ['page', supplement.composed.pages]]) {
      for (const source of index.keys()) if (supplement.allowlist.has(source)) {
        const target = uuid(context.journal.receipt(kind + '/' + source)?.id);
        require(!usedIds.has(target), 'O mapeamento de anexos repete um destino ou aponta para item antigo.');
        context.mapped.set(source, target); usedIds.add(target);
      }
    }
    for (const step of supplement.steps(context.mapped)) {
      const restricted = step.method === 'POST' && [DATABASES, PAGES].includes(step.path);
      const payload = {...step.body, ...(restricted ? {access: context.access} : {}),
        idempotency_key: await stable(supplement.composed.crypto, 'restricted-supplement/' + context.binding + '/' + step.operation)};
      const receipt = context.journal.receipt(step.operation);
      require(receipt?.id === context.mapped.get(step.entity) && receipt.fingerprint ===
        await digest(supplement.composed.crypto, serialized([step.method, step.path, payload])),
      'O journal da carga restrita não confirma o mapeamento completo.');
    }
    const binding = await digest(supplement.composed.crypto, serialized([context.binding, batch.hash]));
    return {...context, oldIds, binding,
      journal: new Journal(stateStorage, prefix + '/restricted-attachments/' + batch.hash, binding)};
  }

  async function executeAttachments(batch, selected, mode) {
    const {mapped, oldIds, journal, binding} = await attachmentContext(batch, selected);
    const crypto = batch.supplement.composed.crypto;
    const groups = [...new Set(batch.files.map(file => file.page_id))].map(source => ({source,
      target: mapped.get(source), files: batch.files.filter(file => file.page_id === source)}));
    const validFile = (actual, file) => actual && uuid(actual.id) && actual.name === file.filename &&
      actual.sha256 === file.sha256 && actual.size === file.bytes.length && actual.mime_type === file.mime_type &&
      actual.status === 'attached' && !!actual.finalized_at;
    const readPage = async target => {
      require(target && !oldIds.has(target), 'O anexo aponta para uma página antiga.');
      const {item} = await call(PAGES + '/' + target);
      require(item?.id === target && item.restricted === true && item.can_edit === true && Number.isInteger(item.revision) &&
        item.document?.type === 'doc' && Array.isArray(item.document.content), 'A página não confirmou identidade, documento e acesso restrito de edição.');
      return item;
    };
    const listFiles = async target => {
      const result = await call(PAGES + '/' + target + '/files?limit=50&offset=0');
      require(result.page_id === target && result.capabilities?.upload_files === true && Array.isArray(result.files) &&
        result.files.length <= 50 && result.total === result.files.length && result.has_more === false,
      'A listagem de anexos não confirmou contagem e permissão.');
      distinct(result.files.map(file => uuid(file.id)));
      return result.files;
    };
    let confirmed = 0;
    // Preflight every target before the first byte is uploaded.
    for (const group of groups) {
      const page = await readPage(group.target), files = await listFiles(group.target), present = attachedIds(page.document);
      const missing = group.files.filter(file => !files.some(actual => validFile(actual, file)));
      require(files.length + missing.length <= 50 && files.reduce((sum, file) => sum + file.size, 0) +
        missing.reduce((sum, file) => sum + file.bytes.length, 0) <= 100 * 1024 * 1024, 'A página excederia a cota de anexos.');
      appendAttachments(page.document, group.files.map((file, index) => files.find(actual => validFile(actual, file))?.id ||
        'ffffffff-ffff-4fff-8fff-' + index.toString(16).padStart(12, '0')));
      confirmed += group.files.filter(file => files.some(actual => validFile(actual, file) && present.has(actual.id))).length;
    }
    if (mode === 'inspect') return {...batch.counts, conferidos: confirmed, completo: confirmed === batch.files.length, escritas: 0};
    if (mode === 'verify') {
      require(confirmed === batch.files.length, 'Há arquivos ou blocos de anexo ausentes na releitura.');
      return {...batch.counts, conferidos: confirmed, completo: true, escritas: 0};
    }
    journal.begin();
    let writes = 0, completed = 0, uploaded = 0, reused = 0, cursor = 0, failure = null;
    const send = async (path, body, method = 'POST') => {
      for (let attempt = 0; ; attempt++) {
        try { writes++; return await call(path, method, body); }
        catch (error) { if (attempt || signal?.aborted || error.name === 'AbortError' || error.status && error.status < 500) throw error; }
      }
    };
    const processPage = async group => {
      await readPage(group.target);
      const path = PAGES + '/' + group.target + '/files';
      const files = await listFiles(group.target), page = await readPage(group.target), present = attachedIds(page.document), ids = [];
      for (const file of group.files) {
        if (failure) throw failure;
        signal?.throwIfAborted();
        const matches = files.filter(actual => validFile(actual, file));
        let metadata = matches.find(actual => present.has(actual.id)) || matches[0];
        if (metadata) reused++;
        else {
          let response = await send(path, {filename: file.filename, mime_type: file.mime_type,
            size_bytes: file.bytes.length, sha256: file.sha256,
            idempotency_key: await stable(crypto, 'restricted-attachments/' + binding + '/' + serialized([group.source, file.filename, file.sha256]))});
          metadata = response.file;
          const target = uuid(metadata?.id), chunkSize = response.chunk_size;
          require(metadata.name === file.filename && metadata.sha256 === file.sha256 && metadata.size === file.bytes.length &&
            metadata.mime_type === file.mime_type && Number.isInteger(chunkSize) && chunkSize > 0 && chunkSize <= 8192 &&
            Number.isInteger(metadata.received_bytes) && metadata.received_bytes >= 0 && metadata.received_bytes <= file.bytes.length,
          'O upload não confirmou identidade, hash e posição de retomada.');
          let offset = metadata.received_bytes;
          while (offset < file.bytes.length) {
            if (failure) throw failure;
            const chunk = file.bytes.subarray(offset, offset + chunkSize);
            response = await send(path + '/' + target + '/chunks', {offset, data_base64: btoa(String.fromCharCode(...chunk))});
            offset += chunk.length;
            require(response.file?.id === target && response.file.received_bytes === offset, 'O servidor não confirmou o chunk enviado.');
            onProgress({stage: 'attachments', completed, total: batch.files.length, bytes: offset, fileBytes: file.bytes.length});
          }
          metadata = (await send(path + '/' + target + '/complete', {})).file;
          require(validFile(metadata, file) && metadata.id === target, 'O arquivo finalizado diverge do pacote.');
          files.push(metadata); uploaded++;
        }
        ids.push(metadata.id);
        journal.write('file/' + group.source + '/' + file.sha256 + '/' + await digest(crypto, file.filename), {id: metadata.id});
        completed++;
        onProgress({stage: 'attachments', completed, total: batch.files.length});
      }
      for (let attempt = 0; attempt < 3; attempt++) {
        if (failure) throw failure;
        const current = await readPage(group.target), desired = appendAttachments(current.document, ids);
        if (equal(current.document, desired)) break;
        try {
          const {item} = await send(PAGES + '/' + group.target, {document: desired, expected_revision: current.revision,
            idempotency_key: await stable(crypto, 'restricted-attachments-document/' + binding + '/' + group.target + '/' +
              current.revision + '/' + await digest(crypto, serialized(desired)))}, 'PATCH');
          require(item?.id === group.target && item.restricted === true && item.can_edit === true &&
            equal(stripIds(item.document), stripIds(desired)), 'O documento retornado diverge; confira a página antes de repetir.');
          break;
        } catch (error) { if (error.status !== 409 || attempt === 2) throw error; }
      }
      const finalPage = await readPage(group.target), finalFiles = await listFiles(group.target), finalIds = attachedIds(finalPage.document);
      require(group.files.every((file, index) => finalIds.has(ids[index]) && finalFiles.some(actual => actual.id === ids[index] && validFile(actual, file))),
        'A releitura não confirmou todos os arquivos e blocos da página.');
    };
    const worker = async () => {
      while (!failure && cursor < groups.length) {
        const group = groups[cursor++];
        try { await processPage(group); } catch (error) { failure ||= error; }
      }
    };
    await Promise.all([worker(), worker()]);
    if (failure) throw failure;
    journal.done();
    return {...batch.counts, conferidos: completed, enviados: uploaded, reaproveitados: reused, completo: true, escritas: writes};
  }

  async function runAttachments(batch, selected, mode) {
    require(!active, 'Já há uma carga em andamento.'); active = true;
    try {
      if (!locks?.request) return await executeAttachments(batch, selected, mode);
      return await locks.request(prefix, {ifAvailable: true}, lock => {
        require(lock, 'A carga está aberta em outra janela.'); return executeAttachments(batch, selected, mode);
      });
    } finally { active = false; }
  }

  async function repair(plan, targets, applying) {
    assertPlan(plan);
    const journal = new Journal(stateStorage, prefix, plan.hash);
    require(journal.current?.complete, 'Abra a correção no navegador que concluiu a carga original.');
    const mapped = new Map();
    for (const [kind, items] of [['page', plan.pages], ['database', plan.databases],
      ['record', plan.records], ['view', plan.views]]) {
      for (const id of items.keys()) mapped.set(id, uuid(journal.receipt(kind + '/' + id)?.id));
    }
    distinct([...mapped.values()]);
    let eligible = 0, unchanged = 0, skipped = 0, updated = 0;
    for (const {id, document} of targets) {
      const original = plan.pages.get(id) || plan.records.get(id)?.row;
      const destination = mapped.get(id);
      // Records and pages both expose their editor through the workspace page route.
      const path = PAGES + '/' + destination;
      const {item} = await call(path);
      require(item?.id === destination && Number.isInteger(item.revision), 'O documento mudou de identidade no destino.');
      const existing = repairDocumentContent(item.document);
      const desired = plan.document(document, mapped);
      if (equal(existing, repairDocumentContent(desired))) {
        unchanged++;
        continue;
      }
      if (item.can_edit === false || !equal(existing, repairDocumentContent(plan.document(original.document, mapped)))) {
        skipped++;
        continue;
      }
      eligible++;
      if (!applying) continue;
      const update = {document: desired, expected_revision: item.revision,
        idempotency_key: await stable(plan.crypto, 'repair/' + destination + '/' + item.revision + '/' +
          await digest(plan.crypto, serialized(desired)))};
      try {
        await call(path, 'PATCH', update);
      } catch (error) {
        if (error.status !== 409) throw error;
        skipped++;
        continue;
      }
      const confirmed = (await call(path)).item;
      require(confirmed?.id === destination && equal(repairDocumentContent(confirmed.document), repairDocumentContent(desired)),
        'A releitura de um documento corrigido ficou diferente da versão esperada.');
      updated++;
      onProgress({stage: 'repair', completed: updated, total: targets.length});
    }
    return {eligible, unchanged, skipped, updated};
  }

  return {
    members,
    inspectAttachments: (batch, selected) => runAttachments(batch, selected, 'inspect'),
    verifyAttachments: (batch, selected) => runAttachments(batch, selected, 'verify'),
    applyAttachments(batch, selected, {confirmed} = {}) {
      require(confirmed === true, 'Confirme os anexos e as duas pessoas autorizadas.');
      return runAttachments(batch, selected, 'apply');
    },
    inspectSupplement: (supplement, selected) => runSupplement(supplement, selected, 'inspect'),
    applySupplement(supplement, selected, {confirmed} = {}) {
      require(confirmed === true, 'Confirme os itens novos e o acesso exclusivo das duas pessoas antes de importar.');
      return runSupplement(supplement, selected, 'apply');
    },
    verifySupplement: (supplement, selected) => runSupplement(supplement, selected, 'verify'),
    async inspect(plan) {
      assertPlan(plan);
      const journal = new Journal(stateStorage, prefix, plan.hash);
      await inventory(plan, journal);
      return {...plan.counts, completo: Boolean(journal.current?.complete), escritas: 0};
    },
    apply(plan, {confirmed} = {}) {
      require(confirmed === true, 'Confirme o inventário, o acesso compartilhado e o posicionamento antes de importar.');
      return run(plan, true);
    },
    verify: plan => run(plan, false),
    inspectRepair: (plan, targets) => repair(plan, targets, false),
    applyRepair(plan, targets) {
      if (!locks?.request) return repair(plan, targets, true);
      return locks.request(prefix, {ifAvailable: true}, lock => {
        require(lock, 'A carga está aberta em outra janela.');
        return repair(plan, targets, true);
      });
    },
  };
}

export function mountWorkspacePlanImport(host, {request, scope, onImported = () => {}, onAuth = () => {}, stateStorage}) {
  const doc = host.ownerDocument;
  const win = doc.defaultView;
  const controller = new AbortController();
  const file = doc.createElement('input');
  file.type = 'file';
  file.accept = '.json,application/json';
  file.setAttribute('aria-label', 'Arquivo JSON do lote do workspace');
  const status = doc.createElement('p');
  status.setAttribute('role', 'status');
  const check = doc.createElement('input');
  check.type = 'checkbox';
  const label = doc.createElement('label');
  label.append(check, 'Confirmei o inventário, o acesso compartilhado e o posicionamento');
  const accessGroup = doc.createElement('fieldset');
  accessGroup.hidden = true;
  const accessTitle = doc.createElement('legend');
  accessTitle.textContent = 'Acesso exclusivo à carga adicional';
  const apply = doc.createElement('button');
  apply.type = 'button';
  apply.textContent = 'Importar lote do workspace';
  const verify = doc.createElement('button');
  verify.type = 'button';
  verify.textContent = 'Verificar lote do workspace';
  host.replaceChildren(file, accessGroup, label, apply, verify, status);
  const report = text => { if (!controller.signal.aborted) status.textContent = text; };
  const importer = createWorkspacePlanImporter({request, scope, stateStorage: stateStorage || win.localStorage,
    signal: controller.signal, locks: win.navigator.locks, onProgress: progress => {
      if (progress.stage === 'attachments') report(progress.completed + ' de ' + progress.total + ' arquivos conferidos' +
        (progress.fileBytes ? ' · arquivo atual ' + Math.round(progress.bytes / progress.fileBytes * 100) + '%' : '') + '.');
      else if (progress.stage === 'repair') report(progress.completed + ' documentos corrigidos e conferidos.');
      else if (progress.stage === 'verify') report('Conferindo a carga no destino…');
      else report(progress.completed + ' de ' + progress.total + ' operações conferidas.');
    }});
  let plan = null, targets = null, supplement = null, attachments = null, choices = [];
  let loaded = false;
  let complete = false;
  let busy = false;
  const selectedMembers = () => choices.filter(choice => choice.input.checked).map(choice => choice.member.id);
  function accessLabel() {
    const names = choices.filter(choice => choice.input.checked).map(choice => choice.member.name || choice.member.id);
    label.replaceChildren(check, 'Confirmei que somente ' + (names.join(' e ') || 'as duas pessoas selecionadas') +
      ' terão acesso de leitura e edição ' + (attachments ? 'aos anexos nas páginas restritas.' : 'aos itens novos.'));
  }
  function chooseAccess(members) {
    choices = members.filter(member => ['owner', 'operator'].includes(member.role)).map(member => {
      const input = doc.createElement('input');
      input.type = 'checkbox';
      input.value = member.id;
      const row = doc.createElement('label');
      row.title = member.id;
      row.append(input, (member.name || member.id) + ' · ' + member.role);
      input.addEventListener('change', () => {
        check.checked = complete = false;
        accessLabel();
        controls();
        if (selectedMembers().length !== 2 || !selectedMembers().includes(scope.actorId)) {
          report('Selecione Iago e Diego, conferindo as contas ativas; sua conta precisa estar entre as duas.');
          return;
        }
        void work(async () => {
          if (attachments) {
            const result = await importer.inspectAttachments(attachments, selectedMembers());
            complete = result.completo;
            report(result.arquivos + ' arquivos em ' + result.paginas + ' páginas restritas · ' + result.conferidos +
              ' já anexados. Os documentos atuais serão preservados; arquivos iguais serão reaproveitados.');
            return;
          }
          const result = await importer.inspectSupplement(supplement, selectedMembers());
          complete = result.completo;
          report([result.bases + ' bases novas', result.registros + ' registros novos',
            result.visualizacoes + ' visualizações novas', result.paginas + ' páginas novas'].join(' · ') +
            '. Itens anteriores serão preservados. Confirme as duas pessoas antes de importar.');
        });
      });
      return {input, row, member};
    });
    accessGroup.replaceChildren(accessTitle, ...choices.map(choice => choice.row));
    accessGroup.hidden = false;
    accessLabel();
  }
  function controls() {
    file.disabled = check.disabled = busy;
    choices.forEach(choice => { choice.input.disabled = busy; });
    const allowed = !(supplement || attachments) || selectedMembers().length === 2 && selectedMembers().includes(scope.actorId);
    apply.disabled = busy || !loaded || !check.checked || !allowed;
    verify.disabled = busy || !loaded || !complete;
  }
  async function work(fn) {
    if (busy || controller.signal.aborted) return;
    busy = true;
    controls();
    try { await fn(); }
    catch (error) {
      report(error.message || 'A operação não foi confirmada.');
      if (!controller.signal.aborted && error.status === 401) onAuth();
    } finally {
      busy = false;
      if (!controller.signal.aborted) controls();
    }
  }
  file.addEventListener('change', () => {
    const selected = file.files?.[0];
    if (!selected) return;
    void work(async () => {
      loaded = complete = check.checked = false;
      choices = [];
      accessGroup.hidden = true;
      require(selected.size <= MAX_FILE, 'O arquivo do plano excede 50 MiB.');
      report('Validando o plano e conferindo o destino…');
      ({plan = null, targets = null, supplement = null, attachments = null} = await readWorkspaceImport(await selected.text(), win.crypto));
      if (attachments) {
        apply.textContent = 'Anexar arquivos às páginas restritas';
        chooseAccess(await importer.members());
        loaded = true;
        report('Pacote validado: ' + attachments.counts.arquivos + ' arquivos em ' + attachments.counts.paginas +
          ' páginas novas. Selecione as mesmas duas contas da carga restrita.');
        return;
      }
      if (supplement) {
        apply.textContent = 'Importar itens novos com acesso restrito';
        chooseAccess(await importer.members());
        loaded = true;
        report('Complemento validado: ' + supplement.counts.bases + ' bases e ' + supplement.counts.registros +
          ' registros novos. Selecione Iago e Diego nas contas ativas e confirme o acesso exclusivo.');
        return;
      }
      label.replaceChildren(check, 'Confirmei o inventário, o acesso compartilhado e o posicionamento');
      apply.textContent = targets ? 'Corrigir documentos importados' : 'Importar lote do workspace';
      if (targets) {
        const result = await importer.inspectRepair(plan, targets);
        loaded = true;
        report(result.eligible + ' documentos para corrigir · ' + result.unchanged + ' já conferidos · ' +
          result.skipped + ' alterados após a migração ou sem edição disponível.');
        return;
      }
      const result = await importer.inspect(plan);
      loaded = true;
      complete = result.completo;
      report([result.bases + ' bases', result.registros + ' registros', result.visualizacoes + ' visualizações',
        result.paginas + ' páginas'].join(' · ') + '.');
    });
  });
  check.addEventListener('change', controls);
  apply.addEventListener('click', () => void work(async () => {
    if (attachments) {
      const result = await importer.applyAttachments(attachments, selectedMembers(), {confirmed: check.checked});
      complete = true;
      report(result.conferidos + ' arquivos conferidos · ' + result.enviados + ' enviados · ' + result.reaproveitados + ' reaproveitados.');
      onImported(result);
      return;
    }
    if (supplement) {
      const result = await importer.applySupplement(supplement, selectedMembers(), {confirmed: check.checked});
      complete = true;
      report('Itens novos conferidos no destino com acesso restrito.');
      onImported(result);
      return;
    }
    if (targets) {
      const result = await importer.applyRepair(plan, targets);
      report(result.updated + ' documentos corrigidos · ' + result.unchanged + ' já conferidos · ' +
        result.skipped + ' preservados para revisão.');
      onImported(result);
      return;
    }
    const result = await importer.apply(plan, {confirmed: check.checked});
    complete = true;
    report('Carga conferida no destino.');
    onImported(result);
  }));
  verify.addEventListener('click', () => void work(async () => {
    if (attachments) {
      const result = await importer.verifyAttachments(attachments, selectedMembers());
      report(result.conferidos + ' arquivos e blocos conferidos nas páginas restritas.');
      return;
    }
    if (supplement) await importer.verifySupplement(supplement, selectedMembers());
    else await importer.verify(plan);
    report(supplement ? 'Itens novos conferidos no destino com acesso restrito.' : 'Carga conferida no destino.');
  }));
  controls();
  return {destroy() { controller.abort(); plan = supplement = attachments = null; host.replaceChildren(); }};
}
