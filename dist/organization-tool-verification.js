import {organizationToolPreferencesPath, readVerifiedOrganizationTool} from './organization-tools.js';
import {escapeHTML as esc} from './ui.js';

const fields = {
  title: ['Título', 'title'],
  assignee: ['Responsável', 'people'],
  status: ['Situação', 'status'],
  due_at: ['Prazo', 'date'],
  description: ['Descrição', 'rich_text'],
};

const option = item => `<option value="${esc(item.id)}">${esc(item.label)}</option>`;
const placeholder = '<option value="">Selecione</option>';
const isItem = item => typeof item?.id === 'string' && item.id.length > 0
  && typeof item.label === 'string' && item.label.length > 0;
const discoveryMessages = {
  tool_connection_required: 'Autorize a conta neste perfil e tente novamente.',
  tool_destination_cursor_expired: 'Esta página expirou. Recarregue a lista para continuar.',
  tool_destination_unavailable: 'Confira se a conta neste perfil tem acesso à seleção.',
  tool_preference_changed: 'A escolha da equipe mudou. Volte às ferramentas da equipe e abra Integrações novamente.',
};

export function watchOrganizationToolProofs({
  choices, organizationId, agentId, profileId, signal, isCurrent, request, onChange, onSessionExpired,
}) {
  const checks = new Map();
  const query = new URLSearchParams({organization_id: organizationId, agent_id: agentId, profile_id: profileId});
  function set(tool, state) {
    tool.verification = state;
    onChange();
  }
  async function check(tool, automatic) {
    const ticket = Symbol();
    checks.set(tool.kind, ticket);
    const active = () => isCurrent() && checks.get(tool.kind) === ticket;
    if (!automatic) set(tool, 'checking');
    try {
      const proof = await request(`${organizationToolPreferencesPath}/${tool.kind}/status?${query}`, {
        signal: AbortSignal.any([signal, AbortSignal.timeout(15000)]),
      });
      if (!active()) return;
      if (proof?.organization_id !== organizationId || proof.agent_id !== agentId || proof.profile_id !== profileId
          || !['verified', 'reconnect', 'verification_pending', 'native'].includes(proof.connection_state)) {
        set(tool, 'unavailable');
        return;
      }
      const current = proof.provider === tool.provider && proof.updated_at === tool.revision;
      set(tool, current ? proof.connection_state : 'changed');
    } catch (error) {
      if (!active()) return;
      if (error.status === 401) onSessionExpired();
      else set(tool, 'unavailable');
    } finally {
      if (checks.get(tool.kind) === ticket) checks.delete(tool.kind);
    }
  }
  return {
    revalidate({automatic}) {
      for (const tool of choices) {
        if (tool.recorded && tool.verification !== 'changed' && !checks.has(tool.kind)) void check(tool, automatic);
      }
    },
    verified(tool, preference) {
      checks.delete(tool.kind);
      tool.recorded = true;
      tool.revision = preference.updated_at;
      tool.recordedDestination = preference.config;
      set(tool, 'verified');
    },
    reconnect(tool) {
      checks.delete(tool.kind);
      set(tool, 'reconnect');
    },
  };
}

function destinationPicker(host, tool, discover, onDestination) {
  const verified = tool.verification === 'verified' ? tool.recordedDestination : null;

  function picker(parent, name, label, scope, onSelect, {nested = false, groupTypes = false} = {}) {
    const holder = host.ownerDocument.createElement('div');
    holder.className = 'org-tools-picker';
    holder.innerHTML = `<div class="org-tools-field"><label for="tool-destination-${name}">${label}</label>
      <select id="tool-destination-${name}" name="${name}" required disabled>${placeholder}</select></div>
      <p role="status" aria-atomic="true"></p>
      <button type="button" class="btn btn-secondary" hidden></button>
      ${nested ? '<div class="org-tools-destination"></div>' : ''}`;
    parent.append(holder);
    const select = holder.querySelector('select');
    const status = holder.querySelector('[role=status]');
    const button = holder.querySelector('button');
    const child = holder.querySelector('.org-tools-destination');
    const items = new Map();
    const loadedCursors = new Set();
    let cursor, loading = false, restart = false;

    async function load() {
      if (loading) return;
      if (restart) {
        restart = false;
        cursor = undefined;
        items.clear();
        loadedCursors.clear();
        select.innerHTML = placeholder;
        select.disabled = true;
        child?.replaceChildren();
        onDestination(null);
      }
      loading = true;
      button.setAttribute('aria-disabled', 'true');
      status.textContent = 'Consultando catálogo…';
      try {
        const page = await discover(scope, cursor);
        if (!holder.isConnected) return;
        if (!Array.isArray(page?.items) || !page.items.every(isItem)
            || page.next_cursor !== null && (typeof page.next_cursor !== 'string' || !page.next_cursor
              || page.next_cursor === cursor || loadedCursors.has(page.next_cursor))) {
          throw new Error('Catálogo incompleto.');
        }
        for (const item of page.items) {
          const id = groupTypes ? item.type + ':' + item.id : item.id;
          let label = groupTypes ? item.label + (item.type === 'folder' ? ' · Pasta' : ' · Lista') : item.label;
          const destination = name === 'destination_id' || groupTypes && item.type === 'list';
          if (destination && verified?.destination_id === item.id
              && (!verified.team_id || verified.team_id === (scope?.team_id ?? item.team_id))) {
            label += ' · Último destino verificado neste perfil';
          }
          if (items.has(id)) continue;
          items.set(id, item);
          select.insertAdjacentHTML('beforeend', option({id, label}));
        }
        loadedCursors.add(cursor);
        cursor = page.next_cursor;
        select.disabled = items.size === 0;
        status.textContent = items.size === 0
          ? cursor ? 'Nenhuma opção nesta página.' : 'Nenhuma opção disponível com esta autorização.'
          : items.size === 1 ? '1 opção disponível.' : `${items.size} opções disponíveis.`;
        if (!cursor && holder.ownerDocument.activeElement === button) select.disabled ? status.focus() : select.focus();
        button.hidden = !cursor;
        button.textContent = 'Carregar mais';
      } catch (error) {
        if (!holder.isConnected || error.name === 'AbortError') return;
        restart = error.code === 'tool_destination_cursor_expired';
        status.textContent = discoveryMessages[error.code] || 'Não foi possível consultar o catálogo.';
        button.textContent = restart ? 'Recarregar lista' : 'Tentar novamente';
        button.hidden = false;
      } finally {
        loading = false;
        button.removeAttribute('aria-disabled');
      }
    }
    status.tabIndex = -1;
    button.addEventListener('click', () => void load());
    select.addEventListener('change', () => {
      child?.replaceChildren();
      onDestination(null);
      const item = items.get(select.value);
      if (item) onSelect(item, child);
    });
    void load();
  }

  function notionFields(item, parent) {
    const region = host.ownerDocument.createElement('div');
    region.className = 'org-tools-verification-fields';
    region.innerHTML = '<p role="status" aria-atomic="true"></p><button type="button" class="btn btn-secondary" hidden>Tentar novamente</button>';
    parent.append(region);
    const status = region.querySelector('[role=status]');
    const retry = region.querySelector('button');
    let loading = false;

    async function loadFields() {
      if (loading) return;
      loading = true;
      retry.setAttribute('aria-disabled', 'true');
      status.textContent = 'Consultando propriedades…';
      try {
        const page = await discover({destination_id: item.id});
        if (!region.isConnected) return;
        if (page?.next_cursor !== null || !Array.isArray(page.items) || !page.items.every(isItem)) {
          throw new Error('Propriedades indisponíveis.');
        }
        const choices = Object.entries(fields).map(([name, [label, type]]) =>
          ({name, label, matches: page.items.filter(field => field.type === type)}));
        const missing = choices.filter(field => !field.matches.length).map(field => field.label);
        if (missing.length) {
          status.textContent = `Adicione ao banco do Notion propriedades compatíveis com ${missing.join(', ')} e consulte novamente.`;
          retry.textContent = 'Atualizar propriedades';
          retry.hidden = false;
          return;
        }
        for (const {name, label, matches} of choices) {
          region.insertAdjacentHTML('beforeend', `<div class="org-tools-field"><label for="tool-destination-${name}">${label}</label>
            <select id="tool-destination-${name}" name="${name}" required>${placeholder}${matches.map(option).join('')}</select></div>`);
          if (name === 'status') region.insertAdjacentHTML('beforeend', '<div data-status-options hidden></div>');
        }
        const options = region.querySelector('[data-status-options]');
        const selects = [...region.querySelectorAll('select')];
        region.addEventListener('change', () => {
          const mapping = Object.fromEntries(selects.map(select => [select.name, select.value]));
          const property = page.items.find(field => field.type === 'status' && field.id === mapping.status);
          const values = Array.isArray(property?.options) ? property.options.filter(isItem) : [];
          options.hidden = values.length === 0;
          options.innerHTML = values.length
            ? `<p>Opções de situação disponíveis</p><ul>${values.map(value => `<li>${esc(value.label)}</li>`).join('')}</ul>` : '';
          onDestination(Object.values(mapping).every(Boolean) ? {destination_id: item.id, fields: mapping} : null);
        });
        status.textContent = 'Selecione as propriedades usadas nas tarefas.';
        status.classList.add('sr-only');
        if (region.ownerDocument.activeElement === retry) selects[0].focus();
        retry.remove();
      } catch (error) {
        if (!region.isConnected || error.name === 'AbortError') return;
        status.textContent = error.code === 'tool_destination_unavailable'
          ? 'Confira se a conta neste perfil pode consultar as propriedades deste banco do Notion.'
          : discoveryMessages[error.code] || 'Não foi possível consultar as propriedades do Notion.';
        retry.textContent = 'Tentar novamente';
        retry.hidden = false;
      } finally {
        loading = false;
        retry.removeAttribute('aria-disabled');
      }
    }
    retry.addEventListener('click', () => void loadFields());
    void loadFields();
  }

  const chooseList = item => onDestination({destination_id: item.id});
  if (tool.provider === 'notion') {
    picker(host, 'destination_id', 'Banco de dados do Notion', undefined, notionFields, {nested: true});
  } else if (tool.provider === 'slack') {
    picker(host, 'destination_id', 'Canal do Slack', undefined, item => {
      if (typeof item.team_id === 'string' && item.team_id) {
        onDestination({destination_id: item.id, team_id: item.team_id});
      }
    });
  } else if (tool.provider === 'microsoft_teams') {
    picker(host, 'team_id', 'Time', undefined, (team, child) => {
      picker(child, 'destination_id', 'Canal do Microsoft Teams', {team_id: team.id},
        channel => onDestination({destination_id: channel.id, team_id: team.id}));
    }, {nested: true});
  } else if (tool.provider === 'clickup') {
    picker(host, 'workspace_id', 'Workspace do ClickUp', undefined, (workspace, child) => {
      picker(child, 'space_id', 'Espaço', {workspace_id: workspace.id}, (space, lists) => {
        const scope = {workspace_id: workspace.id, space_id: space.id};
        picker(lists, 'folder_or_list', 'Pasta ou lista', scope, (item, folder) => {
          if (item.type === 'list') chooseList(item);
          if (item.type === 'folder') picker(folder, 'destination_id', 'Lista', {...scope, folder_id: item.id}, chooseList);
        }, {nested: true, groupTypes: true});
      }, {nested: true});
    }, {nested: true});
  }
}

export function mountOrganizationToolVerification(root, {
  organizationId, agentId, profileId, request, onSessionExpired = () => {}, onVerified, onAuthorizationRequired,
}) {
  const attempts = new Map();
  let disposed = false, busy = false, controller;

  function close(returnFocus) {
    controller?.abort();
    root.replaceChildren();
    returnFocus?.();
  }

  function open(tool, returnFocus) {
    if (disposed || busy) return;
    close();
    controller = new AbortController();
    const {signal} = controller;
    const scope = {agent_id: agentId, profile_id: profileId, provider: tool.provider};
    const orgQuery = '?organization_id=' + encodeURIComponent(organizationId);
    const path = organizationToolPreferencesPath + '/' + tool.kind;
    const revision = tool.revision;
    let config;
    root.innerHTML = `<section class="card live-panel org-tools-verification">
      <h3 tabindex="-1">Verificar destino no ${esc(tool.label)}</h3>
      <p>Escolha o destino que sua equipe vai usar.</p>
      <form>
        <fieldset>
          <div class="org-tools-destination"></div>
          <label class="org-tools-verification-confirm"><input type="checkbox" name="confirm" required disabled>
            <span>Autorizo a Doers a criar ${tool.kind === 'tasks' ? 'uma tarefa' : 'uma mensagem'} de teste no destino acima. O registro ficará no serviço.</span>
          </label>
        </fieldset>
        <p data-verification-status role="status" aria-atomic="true"></p>
        <div class="org-tools-actions">
          <button type="submit" class="btn btn-primary">Verificar leitura e escrita</button>
          <button type="button" class="btn btn-secondary" data-cancel>Cancelar</button>
        </div>
      </form>
    </section>`;
    const form = root.querySelector('form');
    const fieldset = form.querySelector('fieldset');
    const submit = form.querySelector('[type=submit]');
    const cancel = form.querySelector('[data-cancel]');
    const status = form.querySelector('[data-verification-status]');
    const confirm = form.elements.namedItem('confirm');
    const destination = form.querySelector('.org-tools-destination');

    function setDestination(value) {
      config = value;
      confirm.checked = false;
      confirm.disabled = !value;
      status.textContent = '';
    }
    setDestination(null);

    async function discover(parent, cursor) {
      try {
        const result = await request(path + '/discover' + orgQuery, {
          method: 'POST', signal: AbortSignal.any([signal, AbortSignal.timeout(15000)]),
          body: {...scope, ...(parent ? {scope: parent} : {}), ...(cursor ? {cursor} : {})},
        });
        if (signal.aborted) throw new DOMException('A seleção mudou.', 'AbortError');
        return result;
      } catch (error) {
        if (!signal.aborted && error.status === 401) onSessionExpired();
        if (!signal.aborted && error.code === 'tool_connection_required') {
          setDestination(null);
          onAuthorizationRequired?.(tool);
        }
        throw error;
      }
    }

    destinationPicker(destination, tool, discover, setDestination);
    cancel.onclick = () => close(returnFocus);
    form.addEventListener('keydown', event => {
      if (event.key === 'Escape' && !busy && event.target.tagName !== 'SELECT') {
        event.preventDefault();
        close(returnFocus);
      }
    });
    form.onsubmit = async event => {
      event.preventDefault();
      if (disposed || busy) return;
      if (!config) {
        status.textContent = 'Escolha um destino e preencha os campos disponíveis.';
        return;
      }
      if (!form.checkValidity()) return;
      const values = {...scope, expected_updated_at: revision, config, confirm_write: true};
      const fingerprint = JSON.stringify(values);
      if (!attempts.has(fingerprint)) attempts.set(fingerprint, crypto.randomUUID());
      const body = {...values, idempotency_key: attempts.get(fingerprint)};
      busy = true;
      fieldset.disabled = true;
      cancel.disabled = true;
      submit.setAttribute('aria-disabled', 'true');
      submit.textContent = 'Verificando…';
      submit.focus({preventScroll: true});
      status.textContent = 'Conferindo o acesso ao destino…';
      try {
        const response = await request(path + '/verify' + orgQuery, {
          method: 'POST', body, signal: AbortSignal.any([signal, AbortSignal.timeout(30000)]),
        });
        if (signal.aborted) return;
        const verified = readVerifiedOrganizationTool(response, organizationId, tool);
        status.textContent = `Leitura e escrita verificadas no destino de ${tool.label}.`;
        status.tabIndex = -1;
        status.focus();
        fieldset.hidden = true;
        submit.hidden = true;
        cancel.textContent = 'Fechar';
        onVerified?.(tool, verified);
      } catch (error) {
        if (signal.aborted) return;
        if (error.status === 401) onSessionExpired();
        else {
          status.textContent = error.status && error.message || 'Não foi possível confirmar a verificação. Tente novamente.';
          if (error.code === 'tool_connection_required') onAuthorizationRequired?.(tool);
        }
      } finally {
        busy = false;
        fieldset.disabled = false;
        cancel.disabled = false;
        submit.removeAttribute('aria-disabled');
        submit.textContent = 'Verificar leitura e escrita';
      }
    };
    root.querySelector('h3').focus();
  }

  return {open, busy: () => busy, destroy() {
    disposed = true;
    close();
  }};
}
