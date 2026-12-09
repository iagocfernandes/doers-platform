import {organizationToolPreferencesPath, readVerifiedOrganizationTool} from './organization-tools.js';
import {escapeHTML as esc} from './ui.js';

const destinationLabels = {
  notion: 'ID da fonte de dados do Notion',
  clickup: 'ID da lista do ClickUp',
  slack: 'ID do canal do Slack',
  microsoft_teams: 'ID do canal do Microsoft Teams',
};
const fields = {
  title: 'Título', assignee: 'Responsável', status: 'Situação', due_at: 'Prazo', description: 'Descrição',
};
const textField = (name, label, required = false) =>
  `<label>${label}<input name="${name}" type="text" maxlength="128" autocomplete="off" ${required ? 'required' : ''}></label>`;

export function mountOrganizationToolVerification(root, {
  organizationId, agentId, profileId, request, onSessionExpired, onVerified,
}) {
  const attempts = new Map();
  let disposed = false, busy = false, controller;

  function open(tool, returnFocus) {
    if (disposed || busy) return;
    root.innerHTML = `<section class="card live-panel org-tools-verification">
      <h3 tabindex="-1">Verificar destino no ${esc(tool.label)}</h3>
      <p>Informe o destino que sua equipe vai usar. A Doers confere o acesso do agente a esse destino.</p>
      <form>
        <fieldset>
          ${textField('destination_id', destinationLabels[tool.provider], true)}
          ${tool.provider === 'slack' ? textField('team_id', 'ID do workspace (opcional)') : ''}
          ${tool.provider === 'microsoft_teams' ? textField('team_id', 'ID do time', true) : ''}
          ${tool.provider === 'notion' ? `<div class="org-tools-verification-fields">
            <p>Informe os nomes exatos das propriedades na base.</p>
            ${Object.entries(fields).map(([name, label]) => textField(name, label, true)).join('')}
          </div>` : ''}
          <label class="org-tools-verification-confirm"><input type="checkbox" name="confirm" required>
            <span>Autorizo a Doers a criar ${tool.kind === 'tasks' ? 'uma tarefa' : 'uma mensagem'} de teste no destino acima. O registro ficará no serviço.</span>
          </label>
        </fieldset>
        <p role="status" aria-atomic="true"></p>
        <div class="org-tools-actions">
          <button type="submit" class="btn btn-primary">Verificar leitura e escrita</button>
          <button type="button" class="btn btn-secondary">Cancelar</button>
        </div>
      </form>
    </section>`;
    const form = root.querySelector('form');
    const fieldset = form.querySelector('fieldset');
    const submit = form.querySelector('[type=submit]');
    const cancel = form.querySelector('[type=button]');
    const status = form.querySelector('[role=status]');
    const read = name => form.elements.namedItem(name)?.value.trim();
    form.oninput = event => {
      if (event.target.name !== 'confirm') form.elements.namedItem('confirm').checked = false;
    };
    cancel.onclick = () => {
      root.replaceChildren();
      returnFocus?.();
    };
    form.onsubmit = async event => {
      event.preventDefault();
      if (disposed || busy || !form.checkValidity() || !read('destination_id')) return;
      const config = {destination_id: read('destination_id')};
      const teamId = read('team_id');
      if (teamId) config.team_id = teamId;
      if (tool.provider === 'notion') {
        config.fields = Object.fromEntries(Object.keys(fields).map(name => [name, read(name)]));
      }
      const values = {agent_id: agentId, profile_id: profileId, provider: tool.provider,
        expected_updated_at: tool.revision, config, confirm_write: true};
      const fingerprint = JSON.stringify(values);
      if (!attempts.has(fingerprint)) attempts.set(fingerprint, crypto.randomUUID());
      const body = {...values, idempotency_key: attempts.get(fingerprint)};
      controller = new AbortController();
      busy = true;
      fieldset.disabled = true;
      cancel.disabled = true;
      submit.setAttribute('aria-disabled', 'true');
      submit.textContent = 'Verificando…';
      submit.focus({preventScroll: true});
      status.textContent = 'Conferindo o acesso ao destino…';
      try {
        const path = organizationToolPreferencesPath + '/' + tool.kind + '/verify?organization_id=' + encodeURIComponent(organizationId);
        const response = await request(path, {method: 'POST', body, signal: controller.signal});
        if (disposed) return;
        readVerifiedOrganizationTool(response, organizationId, tool);
        root.innerHTML = `<p class="card live-panel" tabindex="-1" role="status">Leitura e escrita verificadas no destino de ${esc(tool.label)}.</p>`;
        root.firstElementChild.focus();
        onVerified?.(tool);
      } catch (error) {
        if (disposed) return;
        if (error.status === 401) onSessionExpired();
        else status.textContent = error.status && error.message || 'Não foi possível confirmar a verificação. Tente novamente.';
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
    controller?.abort();
    root.replaceChildren();
  }};
}
