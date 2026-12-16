import {organizationToolPreferencesPath, readVerifiedOrganizationTool} from './organization-tools.js';
import {escapeHTML as esc} from './ui.js';

const fields = {
  title: ['Título', 'title'],
  assignee: ['Responsável', 'people'],
  status: ['Situação', 'status'],
  due_at: ['Prazo', 'date'],
  description: ['Descrição', 'rich_text'],
};
const taskStates = {
  todo: 'A fazer', in_progress: 'Em andamento', waiting: 'Para revisar',
  completed: 'Concluído', cancelled: 'Cancelado',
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
  tool_connection_rate_limited: 'O serviço limitou as consultas. Aguarde e tente consultar o catálogo novamente.',
};
const verifyMessages = {
  tool_verification_write_denied: 'O serviço recusou a gravação de teste. Corrija a permissão e tente novamente.',
  tool_verification_written_preference_changed: 'O registro de teste foi criado, mas a escolha da equipe mudou antes de salvar a verificação. Consulte o registro no serviço e atualize a página.',
  tool_destination_selection_expired: 'A seleção expirou. Recarregue o catálogo e selecione o destino novamente.',
  tool_preference_changed: 'A escolha da equipe mudou antes do teste. Atualize a página para carregar a escolha atual.',
  tool_connection_rate_limited: 'O serviço limitou as consultas. Aguarde antes de retomar a verificação.',
  tool_verification_written_save_pending: 'O registro de teste foi criado. Retome a tentativa para salvar a verificação com a mesma chave.',
};
const safeRetryCodes = new Set([
  'tool_verification_write_denied', 'tool_destination_selection_expired',
  'tool_connection_required', 'tool_preference_changed', 'tool_destination_unavailable',
  'invalid_tool_destination',
]);
const pendingText = 'A tentativa anterior pode ter criado um registro de teste. Retomar mantém a mesma chave. Confira o destino antes de autorizar outro teste.';
const searchText = value => value.toLocaleLowerCase('pt-BR').normalize('NFD').replace(/\p{M}/gu, '').trim();

export function watchOrganizationToolProofs({
  choices, organizationId, agentId, profileId, signal, isCurrent, request, onChange, onSessionExpired,
}) {
  const checks = new Map();
  const invalidated = new Set();
  const retryAfter = new Map();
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
      if (current && proof.connection_state === 'reconnect') invalidated.add(tool.kind);
      set(tool, !current ? 'changed' : invalidated.has(tool.kind) ? 'reconnect' : proof.connection_state);
    } catch (error) {
      if (!active()) return;
      if (error.status === 401) onSessionExpired();
      else if (error.status === 429 || error.code === 'tool_connection_rate_limited') {
        retryAfter.set(tool.kind, Date.now() + Math.max(120_000, error.retryAfterMs || 0));
        set(tool, 'rate_limited');
      } else set(tool, 'unavailable');
    } finally {
      if (checks.get(tool.kind) === ticket) checks.delete(tool.kind);
    }
  }
  return {
    revalidate({automatic}) {
      for (const tool of choices) {
        if (tool.recorded && tool.verification !== 'changed' && !checks.has(tool.kind)
            && Date.now() >= (retryAfter.get(tool.kind) ?? 0)) void check(tool, automatic);
      }
    },
    verified(tool, preference) {
      checks.delete(tool.kind);
      invalidated.delete(tool.kind);
      retryAfter.delete(tool.kind);
      tool.recorded = true;
      tool.revision = preference.updated_at;
      tool.recordedDestination = preference.config;
      set(tool, 'verified');
    },
    reconnect(tool) {
      checks.delete(tool.kind);
      invalidated.add(tool.kind);
      set(tool, 'reconnect');
    },
  };
}

function destinationPicker(host, tool, discover, onDestination) {
  const verified = tool.verification === 'verified' ? tool.recordedDestination : null;

  function picker(parent, name, label, scope, onSelect, {
    nested = false, groupTypes = false, searchable = false, emptyLabel = '',
  } = {}) {
    const holder = host.ownerDocument.createElement('div');
    holder.className = 'org-tools-picker';
    const emptyOption = emptyLabel ? option({id: '', label: emptyLabel}) : placeholder;
    holder.innerHTML = `${searchable ? `<div class="org-tools-field"><label for="tool-search-${name}">${searchable}</label>
      <input id="tool-search-${name}" type="search" autocomplete="off"></div>` : ''}
      <div class="org-tools-field"><label for="tool-destination-${name}">${label}</label>
      <select id="tool-destination-${name}" name="${name}" ${emptyLabel ? '' : 'required'} disabled>${emptyOption}</select></div>
      <p role="status" aria-atomic="true"></p>
      <button type="button" class="btn btn-secondary" hidden></button>
      ${nested ? '<div class="org-tools-destination"></div>' : ''}`;
    parent.append(holder);
    const select = holder.querySelector('select');
    const status = holder.querySelector('[role=status]');
    const button = holder.querySelector('button');
    const search = holder.querySelector('input');
    const child = holder.querySelector('.org-tools-destination');
    const items = new Map();
    const loadedCursors = new Set();
    let cursor, loading = false, restart = false, previousChoice = '';

    function matches(item) {
      return searchText(item.label).includes(searchText(search?.value || ''));
    }

    function renderOptions(selected = select.value) {
      const visible = [...items].filter(([id, item]) => id === selected || matches(item));
      select.innerHTML = emptyOption + visible.map(([id, item]) => {
        let label = groupTypes ? item.label + (item.type === 'folder' ? ' · Pasta' : ' · Lista') : item.label;
        const destination = name === 'destination_id' || groupTypes && item.type === 'list';
        if (destination && verified?.destination_id === item.id
            && (!verified.team_id || verified.team_id === (scope?.team_id ?? item.team_id))) {
          label += ' · Último destino verificado neste perfil';
        }
        return option({id, label});
      }).join('');
      select.value = items.has(selected) ? selected : '';
      select.disabled = visible.length === 0;
    }

    function reportOptions() {
      const count = [...items.values()].filter(matches).length;
      status.textContent = count === 0
        ? cursor ? 'Nenhuma opção encontrada nas páginas consultadas.' : 'Nenhuma opção encontrada com esta autorização.'
        : count === 1 ? '1 opção disponível.' : `${count} opções disponíveis.`;
      button.hidden = !cursor;
      button.textContent = search?.value ? 'Buscar em mais páginas' : 'Carregar mais';
    }

    async function loadPage() {
      const page = await discover(scope, cursor);
      if (!holder.isConnected) return;
      if (!Array.isArray(page?.items) || !page.items.every(isItem)
          || page.next_cursor !== null && (typeof page.next_cursor !== 'string' || !page.next_cursor
            || page.next_cursor === cursor || loadedCursors.has(page.next_cursor))) {
        throw new Error('Catálogo incompleto.');
      }
      for (const item of page.items) {
        const id = groupTypes ? item.type + ':' + item.id : item.id;
        items.set(id, item);
      }
      loadedCursors.add(cursor);
      cursor = page.next_cursor;
    }

    async function load() {
      if (loading) return;
      if (restart) {
        restart = false;
        previousChoice ||= select.value;
        cursor = undefined;
        items.clear();
        loadedCursors.clear();
        if (emptyLabel) onSelect(null);
        else onDestination(null);
      }
      const query = searchText(search?.value || '');
      loading = true;
      button.setAttribute('aria-disabled', 'true');
      status.textContent = previousChoice ? 'Recarregando catálogo…' : 'Consultando catálogo…';
      try {
        let pages = 0;
        do {
          await loadPage();
          pages++;
        } while (holder.isConnected && cursor && (previousChoice ? !items.has(previousChoice)
          : query && query === searchText(search.value)
            && ![...items.values()].some(matches) && pages < 5));
        if (!holder.isConnected) return;
        const restore = previousChoice;
        previousChoice = '';
        renderOptions(restore || select.value);
        if (restore) {
          const item = items.get(restore);
          child?.replaceChildren();
          if (!emptyLabel) onDestination(null);
          if (item || emptyLabel) onSelect(item, child);
        }
        reportOptions();
        if (!cursor && holder.ownerDocument.activeElement === button) select.disabled ? status.focus() : select.focus();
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
    search?.addEventListener('input', () => {
      if (restart || previousChoice) return;
      renderOptions();
      if (!loading) reportOptions();
    });
    search?.addEventListener('keydown', event => {
      if (event.key !== 'Enter') return;
      event.preventDefault();
      if (!button.hidden) void load();
    });
    select.addEventListener('change', () => {
      previousChoice = '';
      child?.replaceChildren();
      if (!emptyLabel) onDestination(null);
      const item = items.get(select.value);
      if (item || emptyLabel) onSelect(item, child);
    });
    void load();
  }

  function taskMapping(parent, item, initialFields, statusAnchor) {
    const region = host.ownerDocument.createElement('div');
    region.className = 'org-tools-verification-fields';
    region.innerHTML = `<div data-task-assignee></div><div data-status-options></div>
      <p data-task-options-status role="status" hidden></p>
      <button type="button" class="btn btn-secondary" data-task-options-retry hidden>Tentar novamente</button>`;
    parent.append(region);
    const options = region.querySelector('[data-status-options]');
    statusAnchor?.replaceWith(options);
    const status = region.querySelector('[data-task-options-status]');
    const retry = region.querySelector('[data-task-options-retry]');
    const scope = {destination_id: item.id};
    let mapping = initialFields, assignee, statusField;

    function emit() {
      const values = Object.fromEntries([...options.querySelectorAll('select')]
        .filter(select => select.value).map(select => [select.name, select.value]));
      const config = mapping && {destination_id: item.id,
        ...(tool.provider === 'notion' ? {fields: mapping} : {}),
        ...(assignee ? {assignee_id: assignee.id} : {}),
        ...(Object.keys(values).length ? {status_map: values} : {})};
      onDestination(config, item, assignee?.label);
    }

    function showStatuses(values) {
      const names = [...new Set(values.filter(isItem).map(value => value.label))];
      const wasOpen = options.querySelector('details')?.open;
      options.innerHTML = names.length ? `<div class="org-tools-status-values">
        <p>Opções de situação disponíveis</p>
        <ul>${names.map(name => `<li>${esc(name)}</li>`).join('')}</ul>
        </div><details ${wasOpen ? 'open' : ''}>
        <summary>Mapear situações da Doers</summary>
        <div class="org-tools-verification-fields">${Object.entries(taskStates).map(([key, label]) =>
          `<div class="org-tools-field"><label for="tool-state-${key}">${label}</label>
          <select id="tool-state-${key}" name="${key}">${option({id: '', label: 'Sem mapeamento'})}
          ${names.map(name => option({id: name, label: name})).join('')}</select></div>`).join('')}</div>
      </details>` : '';
    }

    async function loadStatuses() {
      if (retry.disabled) return;
      retry.disabled = true;
      status.hidden = false;
      status.textContent = 'Consultando situações da lista…';
      try {
        const page = await discover(scope);
        if (!region.isConnected) return;
        if (page.next_cursor !== null || !Array.isArray(page.items) || !page.items.every(isItem)) throw new Error('Invalid options');
        showStatuses(page.items);
        const focused = retry === region.ownerDocument.activeElement;
        status.textContent = page.items.length ? '' : 'A lista não retornou situações disponíveis.';
        status.hidden = !!page.items.length;
        if (focused) (options.querySelector('summary') || region.querySelector('select:not(:disabled)'))?.focus();
        retry.hidden = true;
      } catch (error) {
        if (!region.isConnected || error.name === 'AbortError') return;
        status.textContent = discoveryMessages[error.code] || 'Não foi possível consultar as situações da lista.';
        retry.hidden = false;
      } finally {
        retry.disabled = false;
      }
    }

    options.addEventListener('change', emit);
    retry.addEventListener('click', () => void loadStatuses());
    picker(region.querySelector('[data-task-assignee]'), 'assignee_id', 'Responsável padrão',
      {...scope, resource: 'assignees'}, person => { assignee = person; emit(); },
      {emptyLabel: 'Sem responsável padrão'});
    if (tool.provider === 'clickup') void loadStatuses();
    emit();
    return (fields, property, values) => {
      if (property !== statusField) showStatuses(values);
      statusField = property;
      mapping = fields;
      emit();
    };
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
          if (name === 'status') region.insertAdjacentHTML('beforeend', '<div data-notion-status-anchor></div>');
        }
        const selects = [...region.querySelectorAll('select')];
        const updateMapping = taskMapping(parent, item, null, region.querySelector('[data-notion-status-anchor]'));
        region.addEventListener('change', event => {
          if (!selects.includes(event.target)) return;
          const mapping = Object.fromEntries(selects.map(select => [select.name, select.value]));
          const property = page.items.find(field => field.type === 'status' && field.id === mapping.status);
          const values = Array.isArray(property?.options) ? property.options.filter(isItem) : [];
          updateMapping(Object.values(mapping).every(Boolean) ? mapping : null, mapping.status, values);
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

  const chooseList = (item, child) => taskMapping(child, item, {});
  if (tool.provider === 'notion') {
    picker(host, 'destination_id', 'Banco de dados do Notion', undefined, notionFields, {nested: true});
  } else if (tool.provider === 'slack') {
    picker(host, 'destination_id', 'Canal do Slack', undefined, item => {
      if (typeof item.team_id === 'string' && item.team_id) {
        onDestination({destination_id: item.id, team_id: item.team_id}, item);
      }
    }, {searchable: 'Buscar canal pelo nome'});
  } else if (tool.provider === 'microsoft_teams') {
    picker(host, 'team_id', 'Time', undefined, (team, child) => {
      picker(child, 'destination_id', 'Canal do Microsoft Teams', {team_id: team.id},
        channel => onDestination({destination_id: channel.id, team_id: team.id}, channel));
    }, {nested: true});
  } else if (tool.provider === 'clickup') {
    picker(host, 'workspace_id', 'Workspace do ClickUp', undefined, (workspace, child) => {
      picker(child, 'space_id', 'Espaço', {workspace_id: workspace.id}, (space, lists) => {
        const scope = {workspace_id: workspace.id, space_id: space.id};
        picker(lists, 'folder_or_list', 'Pasta ou lista', scope, (item, folder) => {
          if (item.type === 'list') chooseList(item, folder);
          if (item.type === 'folder') picker(folder, 'destination_id', 'Lista', {...scope, folder_id: item.id}, chooseList, {nested: true});
        }, {nested: true, groupTypes: true});
      }, {nested: true});
    }, {nested: true});
  }
}

export function mountOrganizationToolVerification(root, {
  organizationId, agentId, profileId, actorId, request, onSessionExpired = () => {}, onVerified, onAuthorizationRequired,
}) {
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
    let config, selection, storageKey, fingerprint, attempt, assigneeLabel;
    root.innerHTML = `<section class="card live-panel org-tools-verification">
      <h3 tabindex="-1">Verificar destino no ${esc(tool.label)}</h3>
      <p>Escolha o destino que sua equipe vai usar.</p>
      <p data-verification-account hidden></p>
      <form>
        <fieldset>
          <div class="org-tools-destination"></div>
          <label class="org-tools-verification-confirm"><input type="checkbox" name="confirm" required disabled>
            <span data-confirm-text></span>
          </label>
        </fieldset>
        <p data-verification-status role="status" aria-atomic="true"></p>
        <div class="org-tools-actions">
          <button type="submit" class="btn btn-primary">Verificar leitura e escrita</button>
          <button type="button" class="btn btn-secondary" data-resolve hidden>Conferi o destino e quero autorizar outro teste</button>
          <button type="button" class="btn btn-secondary" data-reload-selection hidden>Recarregar seleção</button>
          <button type="button" class="btn btn-secondary" data-cancel>Cancelar</button>
        </div>
      </form>
    </section>`;
    const form = root.querySelector('form');
    const fieldset = form.querySelector('fieldset');
    const submit = form.querySelector('[type=submit]');
    const cancel = form.querySelector('[data-cancel]');
    const resolve = form.querySelector('[data-resolve]');
    const reload = form.querySelector('[data-reload-selection]');
    const status = form.querySelector('[data-verification-status]');
    const account = root.querySelector('[data-verification-account]');
    const confirm = form.elements.namedItem('confirm');
    const confirmText = form.querySelector('[data-confirm-text]');
    const destination = form.querySelector('.org-tools-destination');
    const storage = () => root.ownerDocument.defaultView.localStorage;

    function showAttempt() {
      const uncertain = attempt?.state === 'pending';
      const written = attempt?.state === 'written';
      const savePending = attempt?.state === 'save-pending';
      const different = attempt && attempt.fingerprint !== fingerprint;
      confirm.disabled = !config || written || !!((uncertain || savePending) && different);
      submit.textContent = uncertain || savePending ? 'Retomar tentativa anterior' : 'Verificar leitura e escrita';
      submit.hidden = written || !!((uncertain || savePending) && different);
      resolve.hidden = !uncertain;
      if (uncertain) status.textContent = pendingText;
      if (written) status.textContent = verifyMessages.tool_verification_written_preference_changed;
      if (savePending) status.textContent = verifyMessages.tool_verification_written_save_pending;
    }

    function setDestination(value, item, person = assigneeLabel) {
      if (busy) return;
      config = value && typeof item?.selection_token === 'string' && item.selection_token ? value : null;
      selection = config ? item : null;
      assigneeLabel = config?.assignee_id ? person : undefined;
      storageKey = config && 'doers:tool-verification:' + JSON.stringify([
        organizationId, agentId, profileId, actorId, tool.kind, tool.provider, revision,
        config.team_id ?? null, config.destination_id,
      ]);
      fingerprint = config && JSON.stringify(config);
      attempt = null;
      confirm.checked = false;
      reload.hidden = true;
      status.textContent = '';
      const target = selection ? 'em ' + selection.label : 'no destino selecionado';
      const assignment = assigneeLabel ? ` Ela será atribuída a ${assigneeLabel}.` : '';
      const initialStatus = config?.status_map?.todo ? ` A situação será ${config.status_map.todo}.` : '';
      confirmText.textContent = `Autorizo a Doers a criar ${tool.kind === 'tasks' ? 'uma tarefa' : 'uma mensagem'} de teste ${target}.${assignment}${initialStatus} O registro ficará no serviço.`;
      try {
        if (storageKey) attempt = JSON.parse(storage().getItem(storageKey));
      } catch {
        config = null;
        status.textContent = 'Habilite o armazenamento local para recuperar tentativas após recarregar a página.';
      }
      if (value && !selection) {
        status.textContent = 'Não foi possível confirmar a seleção no catálogo.';
        reload.hidden = false;
      }
      showAttempt();
    }
    setDestination(null);

    async function discover(parent, cursor) {
      try {
        const result = await request(path + '/discover' + orgQuery, {
          method: 'POST', signal: AbortSignal.any([signal, AbortSignal.timeout(15000)]),
          body: {...scope, ...(parent ? {scope: parent} : {}), ...(cursor ? {cursor} : {})},
        });
        if (signal.aborted) throw new DOMException('A seleção mudou.', 'AbortError');
        if (typeof result?.account_label === 'string' && result.account_label.trim()) {
          account.hidden = false;
          account.textContent = 'Conta conectada · ' + result.account_label;
        }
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
    reload.onclick = () => open(tool, returnFocus);
    resolve.onclick = () => {
      if (busy || !storageKey || attempt?.state !== 'pending') return;
      try {
        const current = JSON.parse(storage().getItem(storageKey));
        if (current?.key !== attempt.key || current.state !== 'pending') {
          setDestination(config, selection);
          return;
        }
        storage().removeItem(storageKey);
      } catch {
        status.textContent = 'Não foi possível liberar uma nova tentativa no armazenamento local.';
        return;
      }
      attempt = null;
      confirm.checked = false;
      status.textContent = 'Confirme a autorização abaixo da seleção para iniciar outro teste.';
      showAttempt();
      confirm.focus();
    };
    root.firstElementChild.addEventListener('keydown', event => {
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
      let recovering = false, savePending = false;
      try {
        // Persist before sending. A reload or a lost response can happen while the request is in flight.
        attempt = JSON.parse(storage().getItem(storageKey));
        recovering = attempt?.state === 'pending';
        savePending = attempt?.state === 'save-pending';
        if (attempt?.state === 'written' || (recovering || savePending) && attempt.fingerprint !== fingerprint) {
          showAttempt();
          return;
        }
        attempt = {
          key: attempt?.fingerprint === fingerprint ? attempt.key : crypto.randomUUID(),
          fingerprint, state: savePending ? 'save-pending' : 'pending',
        };
        storage().setItem(storageKey, JSON.stringify(attempt));
      } catch {
        status.textContent = 'Não foi possível salvar a chave da tentativa. Habilite o armazenamento local e tente novamente.';
        return;
      }
      const body = {...scope, expected_updated_at: revision, config, confirm_write: true,
        selection_token: selection.selection_token, idempotency_key: attempt.key};
      busy = true;
      fieldset.disabled = true;
      resolve.disabled = true;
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
        try { storage().removeItem(storageKey); } catch {}
        attempt = null;
        status.textContent = `Leitura e escrita verificadas em ${selection.label}. O registro de teste foi criado.`;
        status.tabIndex = -1;
        status.focus();
        fieldset.hidden = true;
        submit.hidden = true;
        resolve.hidden = true;
        cancel.textContent = 'Fechar';
        onVerified?.(tool, verified);
      } catch (error) {
        if (signal.aborted) return;
        if (!recovering && !savePending && (error.status === 401 || safeRetryCodes.has(error.code))) {
          attempt.state = 'ready';
          try { storage().setItem(storageKey, JSON.stringify(attempt)); } catch {}
        }
        const written = error.code === 'tool_verification_written_preference_changed'
          || savePending && error.code === 'tool_preference_changed';
        if (written) {
          attempt.state = 'written';
          try { storage().setItem(storageKey, JSON.stringify(attempt)); } catch {}
        } else if (error.code === 'tool_verification_written_save_pending') {
          attempt.state = 'save-pending';
          try { storage().setItem(storageKey, JSON.stringify(attempt)); } catch {}
        }
        showAttempt();
        if (error.status === 401) onSessionExpired();
        else {
          const message = verifyMessages[error.code];
          if (attempt.state === 'ready') status.textContent = message || error.message;
          else if (attempt.state === 'pending' && message) status.textContent = `${message} ${pendingText}`;
          else if (attempt.state === 'save-pending' && message && error.code !== 'tool_verification_written_save_pending') {
            status.textContent += ' ' + message;
          }
          reload.hidden = error.code !== 'tool_destination_selection_expired';
          if (error.code === 'tool_connection_required') onAuthorizationRequired?.(tool);
        }
        if (submit.hidden) {
          status.tabIndex = -1;
          status.focus();
        }
      } finally {
        busy = false;
        fieldset.disabled = false;
        resolve.disabled = false;
        cancel.disabled = false;
        submit.removeAttribute('aria-disabled');
      }
    };
    root.querySelector('h3').focus();
  }

  return {open, busy: () => busy, destroy() {
    disposed = true;
    close();
  }};
}
