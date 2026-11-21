import {escapeHTML as esc} from './ui.js';

const endpoint = '/api/assistant-connections/consent';
const scopeRead = 'agents:read';
const scopeWrite = 'agents:write';
const canWrite = organization => ['owner', 'operator'].includes(organization?.role);

/** The opaque OAuth request stays in the address while the panel signs in. */
export function assistantConsentRoute(href) {
  const url = new URL(href);
  const [area, search = ''] = url.hash.slice(1).split('?');
  const hash = new URLSearchParams(search);
  const query = url.searchParams;
  const identifier = area === 'assistant-consent' ? hash.get('request_id') || query.get('request_id') :
    query.get('assistant_request') || query.get('request_id');
  if (area !== 'assistant-consent' && identifier === null) return null;
  return {requestId: typeof identifier === 'string' && /^[a-zA-Z0-9_-]{32,128}$/.test(identifier) ? identifier : ''};
}

function callbackURL(value) {
  const url = new URL(value);
  const loopback = ['127.0.0.1', '[::1]', 'localhost'].includes(url.hostname);
  if (url.username || url.password || url.hash || (loopback ? url.protocol !== 'http:' : url.protocol !== 'https:')) {
    throw new Error('Destino inválido');
  }
  return url;
}

function confirmedRedirect(value, registered, approved) {
  const url = callbackURL(value);
  if (url.origin !== registered.origin || url.pathname !== registered.pathname ||
      [...registered.searchParams.keys()].some(key =>
        JSON.stringify(url.searchParams.getAll(key)) !== JSON.stringify(registered.searchParams.getAll(key)))) {
    throw new Error('Destino diferente do pedido');
  }
  if (approved ? url.searchParams.getAll('code').length !== 1 || !url.searchParams.get('code') || url.searchParams.has('error') :
    url.searchParams.get('error') !== 'access_denied' || url.searchParams.has('code')) {
    throw new Error('Retorno inválido');
  }
  return url.href;
}

export function mountAssistantConsent(root, {
  requestId, actor, organizations, request, loadProfiles, onSessionExpired, onExit, onRedirect
}) {
  const {AbortController, AbortSignal} = root.ownerDocument.defaultView;
  const controller = new AbortController();
  const signal = controller.signal;
  let active = true, saving = false, requestInfo, organization, profiles = [], profilesReady = false, profileEpoch = 0;
  const isCurrent = () => active;
  const settings = () => ({
    signal: AbortSignal.any([signal, AbortSignal.timeout(15000)]), expectedActor: actor.id, isCurrent
  });
  root.innerHTML = `<section class="org-consent-card" aria-labelledby="assistant-consent-title">
    <h1 id="assistant-consent-title">Autorizar assistente</h1>
    <div data-consent-content><p role="status">Validando o pedido de autorização…</p></div>
  </section>`;
  const title = root.querySelector('h1');
  const body = root.querySelector('[data-consent-content]');
  const exitButton = '<button class="btn btn-secondary" type="button" data-exit>Voltar à Doers</button>';

  function unavailable(message, retry = false) {
    body.innerHTML = `<p role="status">${esc(message)}</p><div class="org-dialog-actions">${exitButton}
      ${retry ? '<button class="btn btn-primary" type="button" data-consent-retry>Tentar novamente</button>' : ''}</div>`;
  }

  async function fetchRequest() {
    if (!requestId) { unavailable('Abra um novo pedido pelo assistente. Este link de autorização é inválido.'); return; }
    body.innerHTML = '<p role="status">Validando o pedido de autorização…</p>';
    try {
      const info = await request(endpoint + '?' + new URLSearchParams({request_id: requestId}), settings());
      if (!active) return;
      if (info?.request_id !== requestId || typeof info.client_name !== 'string' || !Array.isArray(info.scopes) ||
          !info.scopes.includes(scopeRead)) throw new Error('Pedido inválido');
      requestInfo = {...info, redirect: callbackURL(info.redirect_uri)};
      render();
    } catch (error) {
      if (!active) return;
      if (error?.status === 401) { onSessionExpired(); return; }
      const invalid = [400, 403, 404, 409].includes(error?.status);
      unavailable(invalid ? 'O pedido expirou, já foi usado ou pertence a outra conta. Inicie novamente no assistente.' :
        'Não foi possível consultar o pedido de autorização.', !invalid);
    }
  }

  function render() {
    title.textContent = 'Autorizar ' + requestInfo.client_name;
    body.innerHTML = `<p>Escolha a operação, os agentes e o que este aplicativo poderá fazer na Doers.</p>
      <p class="org-consent-destination">Aplicativo de destino <strong>${esc(requestInfo.redirect.host)}</strong></p>
      <form data-consent-form>
        <label for="assistant-consent-organization">Organização</label>
        <select id="assistant-consent-organization" required>
          <option value="">Selecione uma organização</option>
          ${organizations.map(org => `<option value="${esc(org.id)}">${esc(org.name)}</option>`).join('')}
        </select>
        ${organizations.length ? '' : '<p>Sua conta ainda não tem acesso a uma organização.</p>'}
        <div class="org-target-summary" role="status" data-target-summary></div>
        <fieldset data-agent-scope disabled>
          <legend>Agentes autorizados</legend>
          <label class="org-consent-option"><input type="radio" name="reach" value="all"> <span>Todos os meus agentes<small>Inclui agentes atuais e futuros habilitados para assistentes nesta organização, conforme seu acesso.</small></span></label>
          <label class="org-consent-option"><input type="radio" name="reach" value="selected"> Selecionar agentes</label>
          <div data-consent-profiles hidden></div>
        </fieldset>
        <fieldset data-action-scope disabled>
          <legend>Ações permitidas</legend>
          <label class="org-consent-option"><input type="radio" name="permissions" value="read" checked> <span>Somente consulta<small>O assistente pode ler configurações autorizadas, como instruções e rotinas.</small></span></label>
          <label class="org-consent-option" data-write-option hidden><input type="radio" name="permissions" value="write"> <span>Consulta e personalização<small>Também permite alterar as configurações disponíveis para personalização.</small></span></label>
        </fieldset>
        <p class="org-consent-destination">Os dados enviados ao assistente podem aparecer na conversa externa.</p>
        <div class="org-dialog-actions">
          <button class="btn btn-secondary" type="button" data-deny>Negar acesso</button>
          <button class="btn btn-primary" type="submit" data-approve disabled>Autorizar</button>
        </div>
        <p role="status" data-consent-status></p>
      </form>`;
  }

  function formState(form) {
    const reach = form.querySelector('[name="reach"]:checked')?.value;
    const selected = [...form.querySelectorAll('[name="profile"]:checked')].map(input => profiles[Number(input.value)]).filter(Boolean);
    return {reach, selected};
  }

  function controls(form) {
    const {reach, selected} = formState(form);
    const write = canWrite(organization) && requestInfo.scopes.includes(scopeWrite);
    form.querySelector('[data-agent-scope]').disabled = saving || !organization || !profilesReady;
    form.querySelector('[data-action-scope]').disabled = saving || !organization;
    form.querySelector('[data-write-option]').hidden = !write;
    form.querySelector('[name="permissions"][value="write"]').disabled = !write;
    form.querySelector('select').disabled = saving;
    form.querySelector('[data-deny]').disabled = saving;
    form.querySelector('[data-approve]').disabled = saving || !organization || !profilesReady || (!reach || (reach === 'selected' && !selected.length));
    if (!write) form.querySelector('[name="permissions"][value="read"]').checked = true;
    form.querySelector('[data-consent-profiles]').hidden = reach !== 'selected';
  }

  async function fetchProfiles(form) {
    const area = form.querySelector('[data-consent-profiles]');
    if (!organization) return;
    const summary = form.querySelector('[data-target-summary]');
    profilesReady = false;
    const selectedOrg = organization;
    const epoch = ++profileEpoch;
    profiles = [];
    area.replaceChildren();
    summary.textContent = 'Consultando os agentes habilitados…';
    controls(form);
    try {
      const result = await loadProfiles(selectedOrg.id, settings());
      if (!active || epoch !== profileEpoch) return;
      profiles = result.profiles;
      profilesReady = true;
      summary.textContent = result.incomplete ? 'Parte do catálogo está indisponível.' : profiles.length ? '' :
        'Nenhum agente em ambiente isolado está habilitado nesta organização.';
      if (result.pending?.length) {
        summary.textContent = 'Aguardando ambiente isolado';
        const names = root.ownerDocument.createElement('ul');
        for (const name of result.pending) {
          const item = root.ownerDocument.createElement('li');
          item.textContent = name;
          names.append(item);
        }
        summary.append(names);
      }
      if (result.incomplete) summary.insertAdjacentHTML('beforeend', ' <button class="btn btn-secondary" type="button" data-retry-profiles>Atualizar agentes</button>');
      area.innerHTML = profiles.map((profile, index) => `<label class="org-consent-option">
        <input type="checkbox" name="profile" value="${index}"><span>${esc(profile.name)}
        ${profile.description ? `<small>${esc(profile.description)}</small>` : ''}</span>
      </label>`).join('') || (result.incomplete ? '' : '<p>Nenhum agente está disponível para seleção.</p>');

    } catch (error) {
      if (!active || epoch !== profileEpoch) return;
      if (error?.status === 401) onSessionExpired();
      else summary.innerHTML = 'Não foi possível consultar os agentes. <button class="btn btn-secondary" type="button" data-retry-profiles>Tentar novamente</button>';
    } finally {
      if (active && epoch === profileEpoch) controls(form);
    }
  }

  async function finish(form, approved) {
    if (!active || saving || !requestInfo) return;
    const payload = {request_id: requestId, approved};
    if (approved) {
      const {reach, selected} = formState(form);
      if (!organization || !profilesReady || !reach || (reach === 'selected' && !selected.length)) return;
      const permissions = form.querySelector('[name="permissions"]:checked')?.value;
      const write = permissions === 'write' && canWrite(organization) && requestInfo.scopes.includes(scopeWrite);
      Object.assign(payload, {organization_id: organization.id,
        profiles: reach === 'all' ? null : selected.map(({agent_id, profile_id}) => ({agent_id, profile_id})),
        scopes: write ? [scopeRead, scopeWrite] : [scopeRead]});
    }
    saving = true;
    controls(form);
    const feedback = form.querySelector('[data-consent-status]');
    feedback.textContent = 'Confirmando sua escolha…';
    let redirected = false;
    try {
      const result = await request(endpoint, {...settings(), method: 'POST', body: payload});
      if (!active) return;
      const redirect = confirmedRedirect(result?.redirect_uri, requestInfo.redirect, approved);
      feedback.textContent = 'Voltando ao assistente…';
      onRedirect(redirect);
      redirected = true;
    } catch (error) {
      if (!active) return;
      if (error?.status === 401) { onSessionExpired(); return; }
      feedback.textContent = error?.status === 403 ? 'Esta seleção não está autorizada para sua conta. Confira as permissões da operação.' :
        [400, 404, 409].includes(error?.status) ? 'Não foi possível concluir. Inicie um novo pedido pelo assistente.' :
        'Não foi possível confirmar sua escolha. Tente novamente.';
    } finally {
      if (active && !redirected) { saving = false; controls(form); }
    }
  }

  root.addEventListener('change', event => {
    const form = event.target.closest('[data-consent-form]');
    if (!form || saving) return;
    const field = event.target;
    if (field.tagName === 'SELECT') {
      organization = organizations.find(org => org.id === field.value);
      profileEpoch++;
      profiles = [];
      profilesReady = false;
      form.querySelector('[data-target-summary]').replaceChildren();
      form.querySelector('[data-consent-profiles]').replaceChildren();
      form.querySelectorAll('[name="reach"]').forEach(input => { input.checked = false; });
      form.querySelector('[name="permissions"][value="read"]').checked = true;
      if (organization) void fetchProfiles(form);
    }
    controls(form);
  }, {signal});
  root.addEventListener('submit', event => {
    event.preventDefault();
    if (event.target.matches('[data-consent-form]')) void finish(event.target, true);
  }, {signal});
  root.addEventListener('click', event => {
    const button = event.target.closest('button');
    if (!button) return;
    if (button.hasAttribute('data-deny')) void finish(button.form, false);
    if (button.hasAttribute('data-retry-profiles')) void fetchProfiles(button.form);
    if (button.hasAttribute('data-consent-retry')) void fetchRequest();
    if (button.hasAttribute('data-exit')) onExit();
  }, {signal});
  void fetchRequest();
  return {busy: () => saving, destroy() { active = false; controller.abort(); root.replaceChildren(); }};
}
