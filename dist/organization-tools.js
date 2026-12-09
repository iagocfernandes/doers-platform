const STEPS = [
  {
    kind: 'tasks',
    label: 'Tarefas',
    question: 'Onde sua equipe organiza tarefas?',
    description: 'Escolha onde seus agentes vão consultar e organizar o trabalho.',
    choices: [
      ['doers', 'Espaço de trabalho Doers', 'Tarefas, projetos e responsáveis no seu espaço.'],
      ['notion', 'Notion', 'Use uma base de dados da sua equipe.'],
      ['clickup', 'ClickUp', 'Use uma lista da sua equipe.'],
    ],
  },
  {
    kind: 'communication',
    label: 'Comunicação',
    question: 'Onde sua equipe conversa?',
    description: 'Escolha onde seus agentes vão acompanhar as conversas da equipe.',
    choices: [
      ['doers', 'Comunicação Doers', 'Conversas da equipe no seu espaço.'],
      ['slack', 'Slack', 'Use um canal da sua equipe.'],
      ['microsoft_teams', 'Microsoft Teams', 'Use um canal de um time.'],
    ],
  },
];

const choice = (step, provider) => step.choices.find(([id]) => id === provider);
const statusLabels = {native: 'Nativo', pending: 'Conexão pendente', verified: 'Verificado'};

function readPreferences(result, orgId) {
  if (result?.organization_id !== orgId || !['owner', 'operator', 'viewer'].includes(result.role)
      || !Array.isArray(result.preferences) || result.preferences.length !== STEPS.length) {
    throw new Error('Resposta de ferramentas incompleta.');
  }
  return STEPS.map(step => readPreference(result.preferences.find(item => item?.kind === step.kind), orgId, step));
}

function readPreference(item, orgId, step) {
  if (item?.organization_id !== orgId || item.kind !== step.kind || !choice(step, item.provider)
      || (item.provider === 'doers' ? item.connection_state !== 'native' : !['pending', 'verified'].includes(item.connection_state))
      || (item.updated_at !== null && (typeof item.updated_at !== 'string' || !Number.isFinite(Date.parse(item.updated_at))))) {
    throw new Error('Resposta de ferramentas incompleta.');
  }
  return item;
}

function summary(preferences) {
  return `<dl class="org-tools-summary">${STEPS.map((step, index) => {
    const item = preferences[index];
    return `<div><dt>${step.label}</dt><dd><strong>${choice(step, item.provider)[1]}</strong><span class="org-tools-state" data-state="${item.connection_state}">${statusLabels[item.connection_state]}</span></dd></div>`;
  }).join('')}</dl>`;
}

const ownerMessage = 'Somente o titular pode alterar as ferramentas.';
const element = (root, selector) => root.querySelector(selector);

export function mountOrganizationTools(root, {
  organization, request, wizard = false, returnHref = '#organization', integrationHref = '#integrations',
  onSessionExpired = () => {},
}) {
  const query = '?organization_id=' + encodeURIComponent(organization.id);
  const path = '/api/organization/tool-preferences';
  let current = true;
  let controller;
  let preferences = [];
  let selected = '';
  let attempt;
  let stepIndex = 0;
  let conflict = false;
  let busy = false;
  let role = organization.role;
  const focusTitle = () => element(root, '[data-tools-title]')?.focus();
  const links = `<a class="org-tools-link" href="${returnHref}">Voltar</a>`;

  function renderSummary(complete = false) {
    const title = complete ? 'Ferramentas escolhidas' : 'Ferramentas da equipe';
    const tag = wizard ? 'h1' : 'h2';
    const pending = preferences.some(item => item.connection_state === 'pending');
    root.innerHTML = `<${tag} data-tools-title tabindex="-1">${title}</${tag}>
      ${complete ? '' : '<p>Veja onde sua equipe organiza tarefas e conversas.</p>'}
      ${summary(preferences)}
      ${role !== 'owner' ? `<p>${ownerMessage}</p>` : ''}
      <div class="org-tools-actions">
        ${wizard ? `<a class="btn ${pending ? 'btn-secondary' : 'btn-primary'}" href="${returnHref}">${complete ? 'Voltar ao painel' : 'Voltar'}</a>` : ''}
        ${!wizard && role === 'owner' ? '<a class="btn btn-secondary" href="#organization-tools">Escolher ferramentas</a>' : ''}
        ${complete && pending ? `<a class="btn btn-primary" href="${integrationHref}">Abrir integrações</a>` : ''}
      </div>`;
  }

  function startStep(index, message = '') {
    stepIndex = index;
    selected = preferences[index].provider;
    attempt = null;
    conflict = false;
    const step = STEPS[index];
    root.innerHTML = `
      <div class="org-tools-progress">
        <p>Etapa ${index + 1} de 2</p>
        <div aria-hidden="true"><span data-active></span><span ${index ? 'data-active' : ''}></span></div>
      </div>
      <h1 data-tools-title tabindex="-1">${step.question}</h1>
      <p>${step.description}</p>
      <form class="org-tools-form">
        <fieldset aria-label="${step.label}">
          ${step.choices.map(([id, label, description]) => `
            <label class="org-tools-choice">
              <input type="radio" name="tool" value="${id}" ${id === selected ? 'checked' : ''}>
              <span><strong>${label}</strong><small>${description}</small></span>
              ${id === 'doers' ? '<span class="org-tools-recommended">Recomendado</span>' : ''}
            </label>`).join('')}
        </fieldset>
        <div class="org-tools-consequence" hidden data-consequence>
          <strong>Conexão pendente</strong>
          <p>Finalize a integração para seus agentes usarem esta ferramenta. Seus dados existentes continuam disponíveis.</p>
        </div>
        <p class="org-tools-feedback" role="status" aria-atomic="true"></p>
        <div class="org-tools-actions">
          <button class="btn btn-primary" type="submit">${index ? 'Concluir' : 'Continuar'}</button>
          ${index ? '<button class="btn btn-secondary" type="button" data-step-back>Voltar</button>' : ''}
          <button class="btn btn-secondary" type="button" data-tools-refresh hidden>Recarregar escolha</button>
          <a class="org-tools-link" href="${returnHref}">Pular para depois</a>
        </div>
      </form>`;
    const form = element(root, 'form');
    const showConsequence = () => {
      element(root, '[data-consequence]').hidden =
        selected === 'doers' || selected === preferences[index].provider && preferences[index].connection_state === 'verified';
    };
    showConsequence();
    element(root, '[role=status]').textContent = message;
    form.addEventListener('change', event => {
      selected = event.target.value;
      attempt = null;
      showConsequence();
      if (!conflict) element(root, '[role=status]').textContent = '';
    });
    form.addEventListener('submit', save);
    element(root, '[data-step-back]')?.addEventListener('click', () => startStep(index - 1));
    element(root, '[data-tools-refresh]').addEventListener('click', () => void load(index));
    focusTitle();
  }

  function setBusy(value) {
    busy = value;
    element(root, 'fieldset').disabled = value || conflict;
    element(root, '[type=submit]').disabled = value || conflict;
    const back = element(root, '[data-step-back]');
    if (back) back.disabled = value;
    element(root, '[data-tools-refresh]').hidden = !conflict;
    element(root, '[type=submit]').textContent = value ? 'Salvando…' : stepIndex ? 'Concluir' : 'Continuar';
    const skip = element(root, '.org-tools-actions a');
    if (value) skip.setAttribute('aria-disabled', 'true');
    else skip.removeAttribute('aria-disabled');
    skip.onclick = value ? event => event.preventDefault() : null;
  }

  async function save(event) {
    event.preventDefault();
    if (!current || role !== 'owner' || busy || conflict) return;
    const step = STEPS[stepIndex], stored = preferences[stepIndex];
    const submit = element(root, '[type=submit]');
    const feedback = element(root, '[role=status]');
    attempt ??= {provider: selected, expected_updated_at: stored.updated_at, idempotency_key: crypto.randomUUID()};
    setBusy(true);
    feedback.textContent = 'Salvando sua escolha…';
    try {
      const result = await request(path + '/' + step.kind + query, {method: 'PUT', body: attempt});
      if (!current) return;
      const saved = readPreference(result?.preference, organization.id, step);
      if (saved.provider !== selected || saved.updated_at === null) throw new Error('Escolha não confirmada.');
      preferences[stepIndex] = saved;
    } catch (error) {
      if (!current) return;
      if (error.status === 401) {
        onSessionExpired();
        return;
      }
      if (error.status === 403) {
        await load(stepIndex, 'A alteração não foi autorizada. Confira o acesso deste espaço.');
        return;
      }
      conflict = error.status === 409;
      feedback.textContent = conflict
        ? 'Outra edição mudou a escolha. Recarregue a versão atual antes de salvar.'
        : 'Não foi possível confirmar a escolha. Tente novamente.';
      setBusy(false);
      (conflict ? element(root, '[data-tools-refresh]') : submit).focus();
      return;
    }
    busy = false;
    if (stepIndex === 0) startStep(1);
    else {
      renderSummary(true);
      focusTitle();
    }
  }

  async function load(index = 0, message = '') {
    busy = false;
    controller?.abort();
    controller = new AbortController();
    const signal = controller.signal;
    root.innerHTML = `<${wizard ? 'h1' : 'h2'} data-tools-title tabindex="-1">Ferramentas da equipe</${wizard ? 'h1' : 'h2'}>
      <p role="status">Consultando ferramentas…</p>`;
    try {
      const result = await request(path + query, {signal});
      if (!current || signal.aborted) return;
      preferences = readPreferences(result, organization.id);
      role = result.role;
      if (wizard && role === 'owner') startStep(index, message);
      else {
        renderSummary();
        if (wizard) focusTitle();
      }
    } catch (error) {
      if (!current || signal.aborted) return;
      if (error.status === 401) {
        onSessionExpired();
        return;
      }
      element(root, '[role=status]').textContent = 'Não foi possível consultar as ferramentas deste espaço.';
      element(root, '[role=status]').insertAdjacentHTML('afterend',
        `<div class="org-tools-actions"><button type="button" class="btn btn-secondary">Tentar novamente</button>${wizard ? links : ''}</div>`);
      element(root, 'button').addEventListener('click', () => void load(index));
      if (wizard) focusTitle();
    }
  }

  root.classList.add('org-tools', wizard ? 'org-tools-wizard' : 'org-tools-settings');
  void load();
  return () => {
    current = false;
    controller.abort();
  };
}
