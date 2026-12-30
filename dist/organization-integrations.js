import {escapeHTML as esc} from './ui.js';
import {agentIdentity, agentResourceURL} from './agent-context.js';
import {renderIntegrationBrand} from './integration-brand.js';

const connectionsURL = '/api/assistant-connections';
const scopeQuery = organization => '?' + new URLSearchParams({organization_id: organization});
const list = new Intl.ListFormat('pt-BR');
const calendar = new Intl.DateTimeFormat('pt-BR', {dateStyle: 'short', timeStyle: 'short'});
const canWrite = organization => ['owner', 'operator'].includes(organization?.role);
const profileKey = ({agent_id, profile_id}) => JSON.stringify([agent_id, profile_id]);

const clients = {
  claude: {name: 'Claude', mark: '✳', guide: 'https://support.claude.com/en/articles/11175166-get-started-with-custom-connectors-using-remote-mcp'},
  codex: {name: 'Codex', mark: '>_', guide: 'https://developers.openai.com/codex/mcp/'},
  other: {name: 'Outro cliente MCP', mark: '↗'}
};
const statuses = {authorized: 'Autorizado', connected: 'Conectado', revoked: 'Revogado', expired: 'Autorização expirada'};
const grantStatus = grant => grant.status === 'authorized' && grant.last_used_at ? 'connected' :
  Object.hasOwn(statuses, grant.status) ? grant.status : 'unknown';

function clientKind(name) {
  const normalized = String(name || '').toLowerCase();
  if (normalized.includes('claude')) return 'claude';
  if (normalized.includes('codex')) return 'codex';
  return 'other';
}

function mark(kind) {
  return `<span class="org-integration-mark" data-client="${kind}" aria-hidden="true">${esc(clients[kind].mark)}</span>`;
}

function publicMcpURL(value) {
  try {
    const url = new URL(value);
    if (url.protocol !== 'https:' || !/^[a-z0-9.-]+$/i.test(url.hostname) ||
        url.pathname !== '/mcp' || url.username || url.password || url.search || url.hash) return '';
    return url.href;
  } catch { return ''; }
}

function dateText(value) {
  const date = value ? new Date(typeof value === 'number' ? value * 1000 : value) : null;
  return date && !Number.isNaN(date.getTime()) ? calendar.format(date) : 'Sem utilização registrada';
}

function sameProfileScope(result, organization, parentId, profileId) {
  return result?.organization_id === organization && result?.agent_id === parentId && result?.profile_id === profileId;
}

async function readProfileTools(request, organization, agent, agents) {
  const {parentId, profileId} = agentIdentity(agent.id, agents);
  const url = suffix => agentResourceURL('integrations' + suffix, agent.id, organization, agents);
  const checked = (response, key) => {
    if (!sameProfileScope(response, organization, parentId, profileId) || !Array.isArray(response[key])) {
      throw new Error('Resposta de outro perfil');
    }
    return response;
  };
  const result = checked(await request(url('')), 'integrations');
  const hosted = result.integrations.filter(row => row.kind === 'composio' && row.state === 'connected' &&
    row.account?.verified === true && row.account.state === 'verified' && typeof row.id === 'string');
  const rows = hosted.map(row => ({
    agent, id: row.id, kind: 'hosted', name: row.name || row.id, brand: row,
    state: row.agent_access?.verified === true ? 'Disponível' : 'Conta autorizada',
    access: row.agent_access?.verified === true ? 'Acesso verificado' : row.agent_access?.state === 'available' ? 'O agente pode usar a seu pedido' :
      row.agent_access?.reason_code === 'connected_by_someone_else' ? 'Só a pedido de quem conectou' : 'Uso pelo agente não verificado',
    permissions: Array.isArray(row.account.permissions) ? row.account.permissions : []
  }));
  if (result.runtime_setup?.available !== true) return {rows, incomplete: false};
  try {
    const [runtime, configurations] = await Promise.all([
      request(url('/runtime')).then(value => checked(value, 'connections')),
      request(url('/configurations')).then(value => checked(value, 'configurations'))
    ]);
    if (runtime.runtime_available !== true || configurations.available !== true) return {rows, incomplete: false};
    for (const config of configurations.configurations) {
      const verified = runtime.connections.some(row => row.id === config.id && row.revision === config.revision &&
        row.state === 'verified' && row.verification === 'verified');
      if (verified && typeof config.id === 'string' && typeof config.name === 'string') {
        rows.push({agent, id: config.id, kind: 'custom', name: config.name, brand: {kind: config.kind},
          state: 'Conexão verificada', access: 'Conexão verificada neste agente', permissions: []});
      }
    }
    return {rows, incomplete: false};
  } catch (error) {
    if (error?.status === 401) throw error;
    return {rows, incomplete: true};
  }
}

export function mountOrganizationIntegrations(root, {
  organization, agents, actor, request, onOpenTool, onSessionExpired
}) {
  const doc = root.ownerDocument;
  const {AbortController, AbortSignal} = doc.defaultView;
  const controller = new AbortController();
  const signal = controller.signal;
  const org = organization.id;
  const write = canWrite(organization);
  let active = true, readingGrants = false, readingTools = false, saving = false, grants = [], tools = [];
  let endpoint = '', triggeringControl = null, selectedTool = null;
  let grantsState = 'Consultando assistentes…', toolsState = 'Consultando ferramentas…';
  let grantsFailed = false, toolsFailed = false;
  const ask = (path, options) => request(path, {
    ...options, signal: AbortSignal.any([signal, AbortSignal.timeout(15000)]),
    expectedActor: actor.id, isCurrent: () => active
  });
  const query = scopeQuery(org);

  root.innerHTML = `
    <section class="org-integration-section" aria-labelledby="org-assistants-title">
      <header class="org-integration-heading">
        <div><h2 id="org-assistants-title">Assistentes externos</h2><p>Use seu assistente para gerenciar os agentes desta organização.</p></div>
        <button class="btn btn-primary" type="button" data-connect disabled>Conectar assistente</button>
      </header>
      <p class="org-integration-status" role="status" data-assistant-status></p>
      <div class="org-integration-list" data-assistant-list></div>
    </section>
    <section class="org-integration-section" aria-labelledby="org-tools-title">
      <header class="org-integration-heading">
        <div><h2 id="org-tools-title">Ferramentas dos agentes</h2><p>Confira as contas e escolha quais agentes podem usar cada ferramenta.</p></div>
        ${write ? '<button class="btn btn-secondary" type="button" data-add-tool>Adicionar ferramenta</button>' : ''}
      </header>
      <p class="org-integration-status" role="status" data-tools-status></p>
      <div class="org-integration-list" data-tools-list></div>
    </section>
    <dialog class="org-integration-dialog" aria-labelledby="org-integration-dialog-title">
      <header><h2 id="org-integration-dialog-title"></h2><button type="button" class="icon-btn" aria-label="Fechar" data-dialog-close>×</button></header>
      <div class="org-integration-dialog-body" data-dialog-content></div>
    </dialog>`;
  const dialog = root.querySelector('dialog');
  const dialogTitle = dialog.querySelector('h2');
  const body = dialog.querySelector('[data-dialog-content]');
  const connect = root.querySelector('[data-connect]');
  const add = root.querySelector('[data-add-tool]');
  const grantsList = root.querySelector('[data-assistant-list]');
  const toolsList = root.querySelector('[data-tools-list]');

  const labels = new Map(agents.map(agent => {
    const {parentId, profileId} = agentIdentity(agent.id, agents);
    return [profileKey({agent_id: parentId, profile_id: profileId}), agent.name];
  }));
  const names = profiles => profiles === null ? 'Todos os meus agentes' :
    list.format(profiles.map(target => labels.get(profileKey(target)) || 'Agente indisponível'));

  function paint() {
    if (!active) return;
    const focus = doc.activeElement?.closest('[data-grant], [data-tool]');
    connect.disabled = !endpoint || readingGrants;
    if (add) add.disabled = !agents.length;
    root.querySelector('[data-assistant-status]').textContent = grantsState;
    root.querySelector('[data-tools-status]').textContent = toolsState;
    grantsList.innerHTML = grants.map(grant => {
      const state = grantStatus(grant);
      const reconnect = state === 'expired' && endpoint;
      return `<article class="org-integration-row org-assistant-row">
        <div class="org-integration-identity">${mark(clientKind(grant.client_name))}
          <div><h3>${esc(grant.client_name)}</h3><p>${esc(names(grant.profiles))}</p></div>
        </div>
        <div class="org-access-status" data-state="${state}">${statuses[state] || 'Estado não confirmado'}</div>
        <button class="btn btn-secondary" type="button" data-grant="${esc(grant.id)}" aria-haspopup="dialog">${reconnect ? 'Reconectar' : 'Gerenciar'}</button>
      </article>`;
    }).join('') || (!readingGrants && !grantsFailed ? `<div class="org-integration-empty"><strong>Nenhum assistente conectado</strong>${endpoint ? '<p>Depois de conectar, experimente pedir “Liste meus agentes”.</p>' : ''}</div>` : '');
    toolsList.innerHTML = tools.map((tool, index) => `<article class="org-integration-row">
      <div class="org-integration-identity"><span class="org-integration-mark" aria-hidden="true">${renderIntegrationBrand(tool.brand)}</span>
        <div><h3>${esc(tool.name)}</h3><p>${esc(tool.state)} · ${esc(tool.agent.name)}</p></div>
      </div>
      <button class="btn btn-secondary" type="button" data-tool="${index}" aria-haspopup="dialog">${write ? 'Configurar' : 'Ver detalhes'}</button>
    </article>`).join('') || (!readingTools && !toolsFailed ? '<div class="org-integration-empty"><strong>Nenhuma ferramenta autorizada</strong></div>' : '');
    if (grantsFailed) grantsList.insertAdjacentHTML('beforeend', '<button class="btn btn-secondary" type="button" data-retry>Atualizar integrações</button>');
    if (toolsFailed) toolsList.insertAdjacentHTML('beforeend', '<button class="btn btn-secondary" type="button" data-retry>Atualizar ferramentas</button>');
    if (focus && !focus.isConnected) {
      const attribute = focus.hasAttribute('data-grant') ? 'data-grant' : 'data-tool';
      [...root.querySelectorAll('[' + attribute + ']')].find(
        item => item.getAttribute(attribute) === focus.getAttribute(attribute)
      )?.focus();
    }
  }

  async function refresh() {
    if (!active || readingGrants || readingTools) return;
    readingGrants = readingTools = true;
    grantsState = 'Consultando assistentes…';
    toolsState = 'Consultando ferramentas…';
    grantsFailed = toolsFailed = false;
    grants = [];
    tools = [];
    endpoint = '';
    paint();
    const readGrants = async () => {
      try {
        const result = await ask(connectionsURL + query);
        if (!Array.isArray(result?.connections) || (result.organization_id && result.organization_id !== org) ||
            result.connections.some(grant => grant.organization_id !== org || grant.user_id !== actor.id || typeof grant.id !== 'string' ||
              typeof grant.client_name !== 'string' || !Array.isArray(grant.scopes) ||
              (grant.profiles !== null && (!Array.isArray(grant.profiles) || grant.profiles.some(profile => !profile || typeof profile.agent_id !== 'string' || typeof profile.profile_id !== 'string'))))) {
          throw new Error('Resposta de outra organização');
        }
        if (!active) return;
        grants = result.connections;
        endpoint = publicMcpURL(result.mcp_url);
        grantsState = endpoint ? '' : 'O endereço do conector não está disponível neste ambiente.';
      } catch (error) {
        if (!active) return;
        if (error?.status === 401) { onSessionExpired(); return; }
        grantsFailed = true;
        grantsState = error?.status === 404 ? 'Conexões de assistentes ainda não estão disponíveis neste ambiente.' :
          'Não foi possível consultar as autorizações.';
      } finally {
        readingGrants = false;
        paint();
      }
    };
    const readTools = async () => {
      for (let start = 0; start < agents.length && active; start += 6) {
        const results = await Promise.allSettled(agents.slice(start, start + 6).map(agent => readProfileTools(ask, org, agent, agents)));
        if (!active) return;
        if (results.some(result => result.status === 'rejected' && result.reason?.status === 401)) { onSessionExpired(); return; }
        for (const result of results) {
          if (result.status === 'fulfilled') tools.push(...result.value.rows);
          toolsFailed ||= result.status === 'rejected' || result.value.incomplete;
        }
      }
      tools.sort((left, right) => left.name.localeCompare(right.name, 'pt-BR') || left.agent.name.localeCompare(right.agent.name, 'pt-BR'));
      toolsState = toolsFailed ? 'Não foi possível consultar os vínculos de todos os agentes.' : '';
    };
    await Promise.all([readGrants(), readTools().finally(() => { readingTools = false; paint(); })]);
  }

  function open(title, markup, trigger) {
    dialogTitle.textContent = title;
    body.innerHTML = markup;
    if (dialog.open) {
      (body.querySelector('button, input, select, a') || dialog.querySelector('[data-dialog-close]')).focus();
      return;
    }
    triggeringControl = trigger;
    if (typeof dialog.showModal === 'function') dialog.showModal();
    else dialog.setAttribute('open', '');
  }

  function close() {
    if (saving || !dialog.open) return;
    if (typeof dialog.close === 'function') dialog.close();
    else dialog.removeAttribute('open');
    if (triggeringControl?.isConnected) triggeringControl.focus();
    else (connect.disabled ? add : connect)?.focus();
  }

  function selectClient(trigger) {
    open('Conectar assistente',
      `<div class="org-client-options">${Object.entries(clients).map(([kind, client]) =>
        `<button class="btn btn-secondary" type="button" data-client-guide="${kind}">${mark(kind)}${esc(client.name)}</button>`
      ).join('')}</div>`, trigger);
  }

  function formatCopy(content, label, multiline = false) {
    return `<div class="org-copy-field"><label for="org-copy-value">${label}</label>
      ${multiline ? `<textarea id="org-copy-value" rows="2" readonly>${esc(content)}</textarea>` : `<input id="org-copy-value" value="${esc(content)}" readonly>`}
      <button class="btn btn-secondary" type="button" data-copy>Copiar</button></div>
      <p role="status" data-dialog-status></p>`;
  }

  function clientGuide(kind, trigger, reconnect = false) {
    if (!endpoint || !Object.hasOwn(clients, kind)) return;
    const client = clients[kind];
    let instructions;
    if (kind === 'claude') {
      instructions = `<ol><li>No Claude, abra <strong>Personalizar → Conectores</strong> e adicione um conector personalizado com o nome Doers.</li>
        <li>Cole a URL abaixo e selecione o registro automático do cliente OAuth, se solicitado.</li>
        <li>Conecte e autorize o acesso na Doers.</li></ol>${formatCopy(endpoint, 'URL do servidor MCP')}`;
    } else if (kind === 'codex') {
      const login = 'codex mcp login doers';
      instructions = `<p>${reconnect ? 'Execute o comando no terminal e revise o acesso na Doers.' : 'Execute os comandos no terminal, um de cada vez, e revise o acesso na Doers.'}</p>
        ${formatCopy(reconnect ? login : 'codex mcp add doers --url ' + endpoint + '\n' + login, 'Comandos para o Codex', !reconnect)}`;
    } else {
      instructions = `<p>Adicione um servidor MCP remoto compatível com Streamable HTTP e OAuth. Cole a URL abaixo e inicie o login pelo seu cliente.</p>
        ${formatCopy(endpoint, 'URL do servidor MCP')}`;
    }
    open(client.name, instructions + (client.guide ? `<p><a class="text-link" href="${client.guide}" target="_blank" rel="noopener noreferrer">Instruções do ${client.name}</a></p>` : '') +
      (!reconnect ? '<button class="btn btn-secondary" type="button" data-client-picker>Escolher outro assistente</button>' : ''), trigger);
  }

  function grantDetails(grant) {
    const who = grant.authorized_by?.name || grant.authorized_by?.email ||
      actor.user_metadata?.full_name || actor.user_metadata?.name || actor.email || 'Sua conta';
    const permissions = grant.scopes.includes('agents:read') ? ['Consultar configurações'] : [];
    if (grant.scopes.includes('agents:write')) permissions.push('Personalizar agentes');
    return `<dl class="org-integration-details">
      <div><dt>Autorizado por</dt><dd>${esc(who)}</dd></div>
      <div><dt>Alcance</dt><dd>${esc(names(grant.profiles))}</dd></div>
      <div><dt>Ações permitidas</dt><dd>${esc(list.format(permissions) || 'Não informadas')}</dd></div>
      <div><dt>Última utilização</dt><dd>${esc(dateText(grant.last_used_at))}</dd></div>
      <div><dt>Estado</dt><dd>${statuses[grantStatus(grant)] || 'Estado não confirmado'}</dd></div>
    </dl>`;
  }

  function manage(grant, trigger) {
    if (grant.status === 'expired' && endpoint) { clientGuide(clientKind(grant.client_name), trigger, true); return; }
    open(grant.client_name, grantDetails(grant) + (grant.status === 'authorized' ?
      `<p>Para reduzir o alcance, revogue e autorize novamente com a nova seleção.</p>
      <button class="btn btn-secondary" type="button" data-revoke-confirm="${esc(grant.id)}">Revogar acesso</button>` : ''), trigger);
  }

  async function revoke(grant) {
    if (saving) return;
    saving = true;
    const controls = [...dialog.querySelectorAll('button')];
    controls.forEach(control => { control.disabled = true; });
    const feedback = body.querySelector('[data-dialog-status]');
    try {
      const result = await ask(connectionsURL + '/' + encodeURIComponent(grant.id) + '/revoke', {method: 'POST', body: {}});
      if (!active) return;
      if (result?.revoked !== true) throw new Error('Revogação sem confirmação');
      grants = grants.map(row => row.id === grant.id ? {...row, status: 'revoked'} : row);
      paint();
      open(grant.client_name, '<p role="status">Acesso revogado.</p>');
      void refresh();
    } catch (error) {
      if (!active) return;
      if (error?.status === 401) onSessionExpired();
      else feedback.textContent = 'A revogação não foi confirmada. Tente novamente.';
    } finally {
      saving = false;
      controls.forEach(control => { control.disabled = false; });
    }
  }

  function toolDetails(tool, trigger) {
    selectedTool = tool;
    const permissions = tool.permissions.filter(value => typeof value === 'string');
    open(tool.name, `<dl class="org-integration-details">
      <div><dt>Agente vinculado</dt><dd>${esc(tool.agent.name)}</dd></div>
      <div><dt>Conta</dt><dd>${esc(tool.state)}</dd></div>
      <div><dt>Acesso do agente</dt><dd>${esc(tool.access)}</dd></div>
      ${permissions.length ? `<div><dt>Permissões da conta</dt><dd><ul>${permissions.map(label => `<li>${esc(label)}</li>`).join('')}</ul></dd></div>` : ''}
    </dl><button class="btn btn-primary" type="button" data-go-tool>Abrir integrações de ${esc(tool.agent.name)}</button>`, trigger);
  }

  function addTool(trigger) {
    open('Adicionar ferramenta', `<form data-tool-agent-form>
      <label for="org-tool-agent">Qual agente vai usar a ferramenta?</label>
      <select id="org-tool-agent" required>
        <option value="">Selecione um agente</option>
        ${agents.map((agent, index) => `<option value="${index}">${esc(agent.name)}${agent.role ? ' · ' + esc(agent.role) : ''}</option>`).join('')}
      </select>
      <button class="btn btn-primary" type="submit">Abrir catálogo</button>
    </form>`, trigger);
  }

  dialog.addEventListener('cancel', event => { event.preventDefault(); close(); }, {signal});
  dialog.addEventListener('click', event => { if (event.target === dialog) close(); }, {signal});
  root.addEventListener('submit', event => {
    const form = event.target.closest('[data-tool-agent-form]');
    if (!form) return;
    event.preventDefault();
    const selection = form.querySelector('select').value;
    const agent = selection === '' ? null : agents[Number(selection)];
    if (active && write && agent) onOpenTool(agent.id, {kind: 'catalog'});
  }, {signal});
  root.addEventListener('click', async event => {
    const button = event.target.closest('button');
    if (!active || !button || button.disabled) return;
    const action = button.dataset;
    const grant = grants.find(row => row.id === (action.grant || action.revokeConfirm || action.revoke));
    if (action.dialogClose !== undefined) close();
    else if (action.retry !== undefined) void refresh();
    else if (action.connect !== undefined || action.clientPicker !== undefined) selectClient(button);
    else if (action.clientGuide) clientGuide(action.clientGuide, button);
    else if (action.copy !== undefined) {
      const field = body.querySelector('input,textarea'), feedback = body.querySelector('[data-dialog-status]');
      try { await doc.defaultView.navigator.clipboard.writeText(field.value); feedback.textContent = 'Copiado.'; }
      catch { field.focus(); field.select(); feedback.textContent = 'Use o comando de copiar do seu dispositivo.'; }
    } else if (grant && action.grant) manage(grant, button);
    else if (grant && action.revokeConfirm) open('Revogar acesso', `<p>Revogar a autorização de ${esc(grant.client_name)} para ${esc(organization.name)}?</p>
      <div class="org-dialog-actions"><button class="btn btn-secondary" type="button" data-dialog-close>Cancelar</button>
        <button class="btn btn-primary" type="button" data-revoke="${esc(grant.id)}">Revogar acesso</button></div><p role="status" data-dialog-status></p>`, button);
    else if (grant && action.revoke) void revoke(grant);
    else if (action.addTool !== undefined) addTool(button);
    else if (action.tool !== undefined && tools[Number(action.tool)]) toolDetails(tools[Number(action.tool)], button);
    else if (action.goTool !== undefined) {
      const tool = selectedTool;
      if (tool) onOpenTool(tool.agent.id, {kind: tool.kind, id: tool.id});
    }
  }, {signal});
  void refresh();
  return {refresh, busy: () => saving, destroy() { active = false; controller.abort(); root.replaceChildren(); }};
}
