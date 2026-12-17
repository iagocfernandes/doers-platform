const projectRefPattern = /^[a-z0-9]{20}$/;
const attemptStatePattern = /^[A-Za-z0-9_-]{32,128}$/;
const authorizationEndpoint = 'https://api.supabase.com/v1/oauth/authorize';
const oauthChannel = 'doers-supabase-mcp';
const stateLabels = {
  disconnected: 'Desconectado',
  authorization_pending: 'Aguardando autorização',
  connected: 'Conectado',
  expired: 'Autorização expirada',
};

export function supabaseProjectRef(value) {
  const input = value.trim();
  if (projectRefPattern.test(input)) return input;
  try {
    const url = new URL(input);
    if (url.origin === 'https://supabase.com' && !url.username && !url.password) {
      return url.pathname.match(/^\/dashboard\/project\/([a-z0-9]{20})(?:\/|$)/)?.[1] || null;
    }
  } catch { /* Neither a project reference nor a dashboard URL. */ }
  return null;
}

function authorizationAttempt(result, expectedProject) {
  try {
    const url = new URL(result.authorization_url);
    const [state, duplicate] = url.searchParams.getAll('state');
    const expiresAt = result.expires_at * 1000;
    if (result.state === 'authorization_pending' && result.project_ref === expectedProject &&
        url.origin + url.pathname === authorizationEndpoint && !url.username && !url.password && !url.hash &&
        !duplicate && typeof state === 'string' && attemptStatePattern.test(state) &&
        Number.isFinite(result.expires_at) && expiresAt > Date.now()) {
      return {href:url.href,state,expiresAt};
    }
  } catch { /* The server did not return a usable authorization link. */ }
  return null;
}

const normalizeText = value => value.normalize('NFD').replace(/\p{Diacritic}/gu,'').toLowerCase().trim();
const words = value => ' ' + normalizeText(value).replace(/[^\p{Letter}\p{Number}]+/gu,' ').trim() + ' ';

function chatIntent(value) {
  const text = normalizeText(value);
  const tables = /\btabelas\b/.test(text) && /\b(?:liste|listar|lista|mostre|mostrar|consultar|consulte|veja|ver|quais)\b/.test(text) &&
    !/\bnao (?:quero |preciso |pode )?(?:que )?(?:liste|listar|mostre|mostrar|consultar|consulte|veja|ver)\b/.test(text);
  const connect = /^(?:(?:steve|por favor)[, ]+)?(?:(?:(?:eu )?(?:quero|gostaria de|preciso)|pode(?:ria)?|me ajud[ae] a|vamos) +)?(?:conectar|conecte|integrar|integre|autorizar|autorize|vincular|vincule|gerenciar|gerencie)\b/.test(text) &&
    !/\b(?:como|qual|quais|onde|por que|o que|quando|cancelar|desconectar|nao|explique|liste|analise)\b/.test(text);
  if (!tables && !connect) return null;
  const mentionsSupabase = /\bsupabase\b/.test(text);
  const allProjects = /\b(?:ambos|dois|todos os)\b/.test(text) && /\bprojetos\b/.test(text) && (mentionsSupabase || /\bamr\b/.test(text));
  return {text:words(value),tables,mentionsSupabase,allProjects};
}

function projectCatalog(value) {
  if (!Array.isArray(value) || !value.length) return null;
  const projects = new Map();
  for (const row of value) {
    if (typeof row?.project_ref !== 'string' || !projectRefPattern.test(row.project_ref) ||
        projects.has(row.project_ref) || typeof row.name !== 'string' || !row.name.trim() || row.name.length > 120) return null;
    projects.set(row.project_ref,connection(row.project_ref,row.name));
  }
  return projects;
}

function connection(projectRef = null, name = '') {
  return {projectRef,name,snapshot:null,attempt:null,queuedReturn:null,controller:null,timer:null,busy:'',notice:'',tables:[],wantsTables:false};
}

export function mountSupabaseMcp(doc, {request, scope, isCurrent, onSessionExpired}) {
  const win = doc.defaultView;
  const card = doc.createElement('details');
  card.className = 'pa-supabase';
  card.innerHTML = `
    <summary><strong>Supabase</strong><span class="pa-supabase-mode">Somente leitura</span></summary>
    <div class="pa-supabase-body">
      <label data-supabase-picker hidden>Projeto Supabase<select><option value="">Selecione um projeto</option></select></label>
      <p class="pa-supabase-state" hidden><strong data-supabase-state></strong><span data-supabase-project hidden></span></p>
      <form class="pa-supabase-form" novalidate>
        <label data-supabase-input>Projeto Supabase<input name="project_ref" required autocomplete="off" autocapitalize="none" spellcheck="false" maxlength="2048" aria-describedby="pa-supabase-project-hint"></label>
        <p id="pa-supabase-project-hint">Use a referência de 20 caracteres ou a URL do projeto no painel do Supabase.</p>
        <button type="submit" class="btn btn-primary">Gerar link de autorização</button>
      </form>
      <div class="pa-supabase-actions">
        <a class="btn btn-primary" target="_blank" rel="noopener noreferrer" aria-label="Autorizar no Supabase em uma nova aba" hidden>Autorizar no Supabase <span aria-hidden="true">↗</span></a>
        <button type="button" class="btn btn-secondary" data-supabase-tables hidden>Listar tabelas</button>
        <button type="button" class="btn btn-secondary" data-supabase-disconnect hidden>Desconectar</button>
      </div>
      <p class="pa-supabase-feedback" role="status" aria-live="polite"></p>
      <ul class="pa-supabase-tables" aria-label="Tabelas no esquema public" hidden></ul>
    </div>`;
  const $ = selector => card.querySelector(selector);
  const form = $('form'), input = $('input'), generate = $('button[type=submit]'), authorize = $('a');
  const disconnect = $('[data-supabase-disconnect]'), feedback = $('.pa-supabase-feedback');
  const listTables = $('[data-supabase-tables]'), tableList = $('.pa-supabase-tables');
  const picker = $('select'), stateLine = $('.pa-supabase-state'), projectLabel = $('[data-supabase-project]');
  const channel = typeof win.BroadcastChannel === 'function' ? new win.BroadcastChannel(oauthChannel) : null;
  const legacy = connection();
  let projects = null, selected = legacy, disposed = false, revealed = false, discovered = false, renderedTables = null;
  let awaitingProject = false, intentGeneration = 0;

  const active = () => !disposed && isCurrent();
  const entries = () => projects ? [...projects.values()] : [legacy];
  const available = entry => active() && entry?.snapshot?.available === true;
  const link = entry => available(entry) && entry.attempt && entry.attempt.expiresAt > Date.now() ? entry.attempt.href : null;
  const focusTarget = () => link(selected) ? authorize : projects ? picker : form.hidden ? $('summary') : input;

  function draw() {
    card.hidden = !revealed || !active();
    const {snapshot,busy,notice,tables,wantsTables} = selected || {};
    const state = available(selected) ? snapshot.state : null, connected = state === 'connected', pending = state === 'authorization_pending';
    const href = link(selected);
    $('[data-supabase-picker]').hidden = !projects;
    picker.value = selected?.projectRef || '';
    stateLine.hidden = !state;
    $('[data-supabase-state]').textContent = stateLabels[state] || '';
    projectLabel.hidden = !!projects || !(snapshot?.project_ref && (connected || pending));
    projectLabel.textContent = projectLabel.hidden ? '' : snapshot.project_ref;
    $('[data-supabase-input]').hidden = !!projects;
    $('#pa-supabase-project-hint').hidden = !!projects;
    form.hidden = !available(selected) || connected || !!href || busy === 'complete';
    input.readOnly = !!busy;
    generate.setAttribute('aria-disabled', String(!!busy));
    generate.textContent = busy === 'authorize' ? 'Gerando link…' : 'Gerar link de autorização';
    if (href) authorize.href = href; else authorize.removeAttribute('href');
    authorize.hidden = !href;
    listTables.hidden = !connected;
    listTables.setAttribute('aria-disabled', String(!!busy));
    listTables.textContent = busy === 'tables' ? 'Consultando tabelas…' : 'Listar tabelas';
    if (renderedTables !== tables) {
      renderedTables = tables;
      tableList.replaceChildren(...(tables || []).map(name => {
        const item = doc.createElement('li');
        item.textContent = name;
        return item;
      }));
    }
    tableList.hidden = !connected || !tables?.length;
    disconnect.hidden = !connected && !pending && state !== 'expired';
    disconnect.setAttribute('aria-disabled', String(!!busy));
    disconnect.textContent = busy === 'disconnect' ? 'Desconectando…' : pending ? 'Cancelar autorização' : 'Desconectar';
    let text = notice || '';
    if (busy === 'complete') text = 'Confirmando autorização…';
    else if (busy === 'status' && !state) text = 'Verificando conexão…';
    else if (awaitingProject) text = 'Selecione o projeto para listar as tabelas.';
    else if (!text && selected && !available(selected) && !busy) text = 'A conexão com o Supabase está indisponível para este agente.';
    else if (!text && wantsTables && !connected && !busy) text = 'Autorize este projeto para listar as tabelas.';
    if (feedback.textContent !== text) feedback.textContent = text;
  }

  function clearAttempt(entry) {
    entry.attempt = null;
    win.clearTimeout(entry.timer);
    entry.timer = null;
  }

  function expireAttempt(entry) {
    const moveFocus = entry === selected && doc.activeElement === authorize;
    clearAttempt(entry);
    entry.snapshot = {...entry.snapshot,state:'expired'};
    entry.notice = 'O link expirou. Gere outro para autorizar.';
    draw();
    if (moveFocus && available(entry)) focusTarget().focus();
  }

  function invalidate(entry) {
    entry.snapshot = null;
    entry.tables = [];
    clearAttempt(entry);
  }

  function renderCatalog() {
    picker.replaceChildren(picker.options[0],...entries().map(entry => {
      const option = doc.createElement('option');
      option.value = entry.projectRef;
      option.textContent = entry.name;
      return option;
    }));
  }

  function readRequestedTables(entry) {
    if (entry.wantsTables && !entry.busy && available(entry) && entry.snapshot.state === 'connected') {
      entry.wantsTables = false;
      void run(entry,'tables');
    }
  }

  async function run(entry, action = '', body) {
    if (!active() || entry.busy || (action && !available(entry))) return;
    const focused = doc.activeElement;
    let recheck = false;
    entry.busy = action || 'status';
    if (action) entry.notice = '';
    if (action === 'complete') clearAttempt(entry);
    const abort = new AbortController();
    entry.controller = abort;
    const timeout = win.setTimeout(() => abort.abort(),15000);
    draw();
    try {
      const options = {method:body === undefined ? 'GET' : 'POST',body,signal:abort.signal};
      if (entry.projectRef) {
        if (body === undefined) options.projectRef = entry.projectRef;
        else options.body = {...body,project_ref:entry.projectRef};
      }
      const result = await request(action ? '/' + action : '',options);
      if (!active()) return;
      if (result?.organization_id !== scope.organization_id || result?.agent_id !== scope.agent_id || result?.profile_id !== scope.profile_id ||
          result.read_only !== true || !Object.hasOwn(stateLabels,result.state) || (entry.projectRef && result.project_ref !== entry.projectRef) ||
          (result.project_ref != null && (typeof result.project_ref !== 'string' || !projectRefPattern.test(result.project_ref)))) {
        invalidate(entry);
        return;
      }
      if (!action && entry === legacy && Object.hasOwn(result,'projects')) {
        const configured = result.available === true && projectCatalog(result.projects);
        if (!configured) {invalidate(entry);return;}
        projects = configured;
        selected = null;
        invalidate(legacy);
        renderCatalog();
        entries().forEach(project => void run(project));
        return;
      }
      const previousState = entry.snapshot?.state;
      if (result.available !== true || result.state !== 'authorization_pending' || result.project_ref !== entry.snapshot?.project_ref) clearAttempt(entry);
      if (result.available !== true || result.state !== 'connected' || result.project_ref !== entry.snapshot?.project_ref) entry.tables = [];
      entry.snapshot = {available:result.available,state:result.state,project_ref:result.project_ref};
      if (!available(entry)) return;
      if (action === 'authorize' || !action && result.authorization_url) {
        const next = authorizationAttempt(result, entry.projectRef || (action ? body.project_ref : result.project_ref));
        clearAttempt(entry);
        if (next) {
          entry.attempt = next;
          entry.timer = win.setTimeout(() => expireAttempt(entry),Math.min(next.expiresAt - Date.now(), 2147483647));
          entry.notice = 'Abra o Supabase em uma nova aba. Volte aqui após autorizar.';
        } else {
          entry.notice = 'O link de autorização está indisponível. Gere outro link.';
        }
      } else if (action === 'complete') {
        entry.notice = result.state === 'connected' ? 'Projeto conectado em modo somente leitura.' : 'O Supabase ainda não confirmou o acesso. Gere outro link.';
      } else if (action === 'disconnect') {
        if (result.state === 'disconnected' && entry === legacy) input.value = '';
        entry.wantsTables = false;
        entry.notice = result.state === 'disconnected' ? 'Supabase desconectado.' : 'A desconexão ainda não foi confirmada.';
      } else if (action === 'tables') {
        if (!Array.isArray(result.tables)) throw new Error('Invalid table list');
        const names = result.tables.filter(row => row?.schema === 'public' && typeof row.name === 'string');
        entry.tables = names.map(row => 'public.' + row.name);
        entry.notice = names.length ? `${names.length} ${names.length === 1 ? 'tabela encontrada' : 'tabelas encontradas'} no esquema public.` : 'Nenhuma tabela encontrada no esquema public.';
      } else if (!action && previousState && previousState !== result.state && result.state === 'connected') {
        entry.notice = 'Projeto conectado em modo somente leitura.';
      }
    } catch (error) {
      if (!active()) return;
      if ([401,403,404].includes(error?.status)) {
        invalidate(entry);
        if (error.status === 401) onSessionExpired();
      } else if (action === 'complete') {
        entry.notice = 'Não foi possível confirmar a autorização. Gere outro link para tentar novamente.';
        recheck = true;
      } else if (action === 'authorize' && error?.code === 'supabase_mcp_already_connected') {
        entry.notice = entry.projectRef ? 'Este projeto já está conectado.' : 'Já existe um projeto conectado. Desconecte para escolher outro.';
        recheck = true;
      } else if (action === 'tables' && error?.code === 'supabase_mcp_authorization_required') {
        entry.snapshot = {...entry.snapshot,state:'expired'};
        entry.tables = [];
        entry.wantsTables = true;
        entry.notice = 'Autorize o projeto novamente para listar as tabelas.';
      } else entry.notice = action ? 'Não foi possível concluir a solicitação. Tente novamente.' : 'Não foi possível verificar a conexão com o Supabase.';
    } finally {
      win.clearTimeout(timeout);
      entry.controller = null;
      entry.busy = '';
      if (active()) {
        draw();
        if (entry === selected && available(entry) && card.open && card.isConnected && !card.closest('[hidden]') && (doc.activeElement === focused || doc.activeElement === doc.body)) {
          if (focused === generate || focused === input) {
            if (link(entry)) authorize.focus();
          } else if ((focused === authorize && !link(entry)) || (focused === disconnect && disconnect.hidden) || (focused === listTables && listTables.hidden)) {
            focusTarget().focus();
          }
        }
        const response = entry.queuedReturn;
        entry.queuedReturn = null;
        if (response) complete(response);
        else if (recheck) void run(entry);
        else readRequestedTables(entry);
      }
    }
  }

  function complete({data}) {
    const entry = entries().find(candidate => link(candidate) && data?.state === candidate.attempt.state);
    if (!entry) return;
    const refused = typeof data.error === 'string' && /^[a-z_]{1,80}$/.test(data.error);
    if (!refused && (typeof data.code !== 'string' || !/^[\x21-\x7e]{1,2048}$/.test(data.code) ||
        data.iss !== undefined && data.iss !== 'https://api.supabase.com')) return;
    if (entry.busy === 'status') {entry.queuedReturn = {data}; return;}
    if (entry.busy) return;
    if (entry === legacy) revealed = card.open = true;
    if (refused) {
      const moveFocus = entry === selected && doc.activeElement === authorize;
      clearAttempt(entry);
      entry.notice = data.error === 'access_denied' ? 'Autorização cancelada no Supabase. Gere um novo link para tentar novamente.' : 'O Supabase não concluiu a autorização. Gere outro link.';
      draw();
      if (moveFocus && available(entry)) focusTarget().focus();
      return;
    }
    const body = {state:data.state,code:data.code};
    if (data.iss) body.iss = data.iss;
    void run(entry,'complete',body);
  }

  channel?.addEventListener('message',complete);
  picker.addEventListener('change',() => {
    selected = projects?.get(picker.value) || null;
    if (selected && awaitingProject) {
      selected.wantsTables = true;
      awaitingProject = false;
    }
    if (selected && !selected.snapshot) void run(selected);
    if (selected) readRequestedTables(selected);
    draw();
  });
  form.addEventListener('submit',event => {
    event.preventDefault();
    if (!available(selected) || selected.busy || form.hidden) return;
    const projectRef = selected.projectRef || supabaseProjectRef(input.value);
    if (!projectRef) {
      legacy.notice = 'Informe uma referência de 20 caracteres ou uma URL válida do projeto no Supabase.';
      input.setAttribute('aria-invalid','true');
      draw();
      input.focus();
      return;
    }
    if (selected === legacy) input.value = projectRef;
    void run(selected,'authorize',{project_ref:projectRef});
  });
  input.addEventListener('input',() => {
    if (!input.hasAttribute('aria-invalid')) return;
    input.removeAttribute('aria-invalid');
    legacy.notice = '';
    draw();
  });
  authorize.addEventListener('click',event => {
    if (link(selected)) return;
    event.preventDefault();
    if (selected?.attempt) expireAttempt(selected);
  });
  disconnect.addEventListener('click',() => {
    if (selected && !disconnect.hidden) void run(selected,'disconnect',{});
  });
  listTables.addEventListener('click',() => {
    if (selected?.snapshot?.state === 'connected') void run(selected,'tables');
  });

  function handleIntent(intent) {
    if (!active() || !card.isConnected || card.parentElement.closest('[hidden]')) return false;
    const matches = projects ? entries().filter(entry => intent.text.includes(words(entry.name)) || intent.text.includes(words(entry.projectRef))) : [];
    if (!intent.mentionsSupabase && !matches.length && !(projects && intent.allProjects)) return false;
    const targets = projects && intent.allProjects ? entries() : matches;
    awaitingProject = !!projects && intent.tables && !targets.length;
    if (awaitingProject) selected = null;
    else if (projects && targets.length) selected = targets[0];
    if (intent.tables) {
      for (const entry of targets.length ? targets : selected ? [selected] : []) {
        entry.wantsTables = true;
        if (!entry.snapshot) void run(entry);
        readRequestedTables(entry);
      }
    }
    revealed = card.open = true;
    draw();
    focusTarget().focus();
    return true;
  }

  const discovery = run(legacy).finally(() => {discovered = true;});
  return {
    attach(target) {target.append(card); draw();},
    detach() {intentGeneration++;card.remove();},
    handleRequest(value) {
      const intent = chatIntent(value);
      if (!intent) return false;
      const generation = intentGeneration;
      return discovered ? handleIntent(intent) : discovery.then(() => generation === intentGeneration ? handleIntent(intent) : null);
    },
    reset() {
      intentGeneration++;
      awaitingProject = false;
      revealed = card.open = false;
      if (projects) selected = null;
      for (const entry of entries()) entry.wantsTables = false;
      draw();
    },
    refresh() {return Promise.all((selected ? [selected] : entries()).map(entry => run(entry)));},
    destroy() {
      disposed = true;
      for (const entry of entries()) {
        entry.controller?.abort();
        clearAttempt(entry);
        entry.queuedReturn = null;
      }
      channel?.close();
      card.remove();
    },
  };
}
