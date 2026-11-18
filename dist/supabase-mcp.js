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

export function mountSupabaseMcp(host, {request, scope, isCurrent, onOpen, onSessionExpired}) {
  const doc = host.ownerDocument, win = doc.defaultView;
  const launch = doc.createElement('button');
  launch.type = 'button';
  launch.className = 'btn btn-secondary';
  launch.setAttribute('aria-haspopup','dialog');
  const card = doc.createElement('details');
  card.className = 'pa-supabase';
  card.innerHTML = `
    <summary><strong>Supabase</strong><span class="pa-supabase-mode">Somente leitura</span></summary>
    <div class="pa-supabase-body">
      <p class="pa-supabase-state"><strong data-supabase-state></strong><span data-supabase-project hidden></span></p>
      <form class="pa-supabase-form" novalidate>
        <label>Projeto Supabase<input name="project_ref" required autocomplete="off" autocapitalize="none" spellcheck="false" maxlength="2048" aria-describedby="pa-supabase-project-hint"></label>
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
  const channel = typeof win.BroadcastChannel === 'function' ? new win.BroadcastChannel(oauthChannel) : null;
  let snapshot = null, attempt = null, queuedReturn = null, busy = '', notice = '', timer = null, controller = null, disposed = false;
  host.append(launch);

  const active = () => !disposed && isCurrent();
  const available = () => active() && snapshot?.available === true;
  const link = () => available() && attempt && attempt.expiresAt > Date.now() ? attempt.href : null;

  function draw() {
    host.hidden = card.hidden = !available();
    const state = snapshot?.state;
    const href = link(), connected = state === 'connected', pending = state === 'authorization_pending';
    launch.textContent = connected || pending ? 'Gerenciar Supabase' : 'Conectar Supabase';
    $('[data-supabase-state]').textContent = stateLabels[state] || '';
    const project = $('[data-supabase-project]');
    project.hidden = !(snapshot?.project_ref && (connected || pending));
    project.textContent = project.hidden ? '' : snapshot.project_ref;
    form.hidden = connected || !!href || busy === 'complete';
    input.readOnly = !!busy;
    generate.setAttribute('aria-disabled', String(!!busy));
    generate.textContent = busy === 'authorize' ? 'Gerando link…' : 'Gerar link de autorização';
    if (href) authorize.href = href; else authorize.removeAttribute('href');
    authorize.hidden = !href;
    listTables.hidden = !connected;
    listTables.setAttribute('aria-disabled', String(!!busy));
    listTables.textContent = busy === 'tables' ? 'Consultando tabelas…' : 'Listar tabelas';
    tableList.hidden = !connected || !tableList.childElementCount;
    disconnect.hidden = !connected && !pending && state !== 'expired';
    disconnect.setAttribute('aria-disabled', String(!!busy));
    disconnect.textContent = busy === 'disconnect' ? 'Desconectando…' : pending ? 'Cancelar autorização' : 'Desconectar';
    const text = busy === 'complete' ? 'Confirmando autorização…' : notice;
    if (feedback.textContent !== text) feedback.textContent = text;
  }

  function clearAttempt() {
    attempt = null;
    win.clearTimeout(timer);
    timer = null;
  }

  function expireAttempt() {
    const moveFocus = doc.activeElement === authorize;
    clearAttempt();
    snapshot = {...snapshot,state:'expired'};
    notice = 'O link expirou. Gere outro para autorizar.';
    draw();
    if (moveFocus && available()) input.focus();
  }

  async function run(action = '', body) {
    if (!active() || busy || (action && !available())) return;
    const focused = doc.activeElement;
    let recheck = false;
    busy = action || 'status';
    if (action) notice = '';
    if (action === 'complete') clearAttempt();
    const abort = new AbortController();
    controller = abort;
    const timeout = win.setTimeout(() => abort.abort(),15000);
    draw();
    try {
      const result = await request(action ? '/' + action : '', {method:body === undefined ? 'GET' : 'POST',body,signal:abort.signal});
      if (!active()) return;
      if (result?.organization_id !== scope.organization_id || result?.agent_id !== scope.agent_id || result?.profile_id !== scope.profile_id ||
          result.read_only !== true || !Object.hasOwn(stateLabels,result.state) ||
          (result.project_ref != null && (typeof result.project_ref !== 'string' || !projectRefPattern.test(result.project_ref)))) {
        snapshot = null;
        clearAttempt();
        tableList.replaceChildren();
        return;
      }
      const previousState = snapshot?.state;
      if (result.available !== true || result.state !== 'authorization_pending' || result.project_ref !== snapshot?.project_ref) clearAttempt();
      if (result.available !== true || result.state !== 'connected' || result.project_ref !== snapshot?.project_ref) tableList.replaceChildren();
      snapshot = {available:result.available,state:result.state,project_ref:result.project_ref};
      if (!available()) return;
      if (action === 'authorize' || !action && result.authorization_url) {
        const next = authorizationAttempt(result, action ? body.project_ref : result.project_ref);
        if (next) {
          clearAttempt();
          attempt = next;
          timer = win.setTimeout(expireAttempt,Math.min(attempt.expiresAt - Date.now(), 2147483647));
          notice = 'Abra o Supabase em uma nova aba. Volte aqui após autorizar.';
        } else {
          clearAttempt();
          notice = 'O link de autorização está indisponível. Gere outro link.';
        }
      } else if (action === 'complete') {
        notice = result.state === 'connected' ? 'Projeto conectado em modo somente leitura.' : 'O Supabase ainda não confirmou o acesso. Gere outro link.';
      } else if (action === 'disconnect') {
        if (result.state === 'disconnected') input.value = '';
        notice = result.state === 'disconnected' ? 'Supabase desconectado.' : 'A desconexão ainda não foi confirmada.';
      } else if (action === 'tables') {
        if (!Array.isArray(result.tables)) throw new Error('Invalid table list');
        const names = result.tables.filter(row => row?.schema === 'public' && typeof row.name === 'string');
        tableList.replaceChildren(...names.map(row => {
          const item = doc.createElement('li');
          item.textContent = row.schema + '.' + row.name;
          return item;
        }));
        notice = names.length ? `${names.length} ${names.length === 1 ? 'tabela encontrada' : 'tabelas encontradas'} no esquema public.` : 'Nenhuma tabela encontrada no esquema public.';
      } else if (!action && previousState && previousState !== result.state && result.state === 'connected') {
        notice = 'Projeto conectado em modo somente leitura.';
      }
    } catch (error) {
      if (!active()) return;
      if ([401,403,404].includes(error?.status)) {
        snapshot = null;
        clearAttempt();
        tableList.replaceChildren();
        if (error.status === 401) onSessionExpired();
      } else if (action === 'complete') {
        notice = 'Não foi possível confirmar a autorização. Gere outro link para tentar novamente.';
        recheck = true;
      } else if (action === 'authorize' && error?.code === 'supabase_mcp_already_connected') {
        notice = 'Já existe um projeto conectado. Desconecte para escolher outro.';
        recheck = true;
      } else if (action === 'tables' && error?.code === 'supabase_mcp_authorization_required') {
        snapshot = {...snapshot,state:'expired'};
        tableList.replaceChildren();
        notice = 'Autorize o projeto novamente para listar as tabelas.';
      } else if (action) notice = 'Não foi possível concluir a solicitação. Tente novamente.';
    } finally {
      win.clearTimeout(timeout);
      if (controller === abort) controller = null;
      if (active()) {
        busy = '';
        draw();
        if (available() && card.open && !card.closest('[hidden]') && (doc.activeElement === focused || doc.activeElement === doc.body)) {
          if (focused === generate || focused === input) {
            if (link()) authorize.focus();
          } else if ((focused === authorize && !link()) || (focused === disconnect && disconnect.hidden) || (focused === listTables && listTables.hidden)) {
            (form.hidden ? $('summary') : input).focus();
          }
        }
        const response = queuedReturn;
        queuedReturn = null;
        if (response) complete(response);
        else if (recheck) void run();
      }
    }
  }

  function complete({data}) {
    if (!link() || data?.state !== attempt.state) return;
    const refused = typeof data.error === 'string' && /^[a-z_]{1,80}$/.test(data.error);
    if (!refused && (typeof data.code !== 'string' || !/^[\x21-\x7e]{1,2048}$/.test(data.code) ||
        data.iss !== undefined && data.iss !== 'https://api.supabase.com')) return;
    if (busy === 'status') {queuedReturn = {data}; return;}
    if (busy) return;
    if (refused) {
      const moveFocus = doc.activeElement === authorize;
      clearAttempt();
      notice = data.error === 'access_denied' ? 'Autorização cancelada no Supabase. Gere um novo link para tentar novamente.' : 'O Supabase não concluiu a autorização. Gere outro link.';
      draw();
      if (moveFocus && available()) input.focus();
      return;
    }
    const body = {state:data.state,code:data.code};
    if (data.iss) body.iss = data.iss;
    void run('complete',body);
  }

  channel?.addEventListener('message',complete);
  form.addEventListener('submit',event => {
    event.preventDefault();
    if (!available() || busy || form.hidden) return;
    const projectRef = supabaseProjectRef(input.value);
    if (!projectRef) {
      notice = 'Informe uma referência de 20 caracteres ou uma URL válida do projeto no Supabase.';
      input.setAttribute('aria-invalid','true');
      draw();
      input.focus();
      return;
    }
    input.value = projectRef;
    void run('authorize',{project_ref:projectRef});
  });
  input.addEventListener('input',() => {
    if (!input.hasAttribute('aria-invalid')) return;
    input.removeAttribute('aria-invalid');
    notice = '';
    draw();
  });
  authorize.addEventListener('click',event => {
    if (link()) return;
    event.preventDefault();
    if (attempt) expireAttempt();
  });
  disconnect.addEventListener('click',() => {
    if (!disconnect.hidden) void run('disconnect',{});
  });
  listTables.addEventListener('click',() => {
    if (snapshot?.state === 'connected') void run('tables');
  });
  function focus() {
    if (!available() || !card.isConnected || card.closest('[hidden]')) return false;
    card.open = true;
    (link() ? authorize : form.hidden ? $('summary') : input).focus();
    return true;
  }
  launch.addEventListener('click',() => {
    if (available() && onOpen(launch)) focus();
  });
  draw();
  void run();
  return {
    attach(target) {target.append(card); draw();},
    detach() {card.remove();},
    focus,
    refresh() {return run();},
    destroy() {disposed = true; controller?.abort(); clearAttempt(); queuedReturn = null; channel?.close(); card.remove(); launch.remove(); host.hidden = true;},
  };
}
