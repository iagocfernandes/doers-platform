/** Mount the owner-only name editor. request has the same contract as live.js api(). */
export function mountOrganizationSettings(container, {organization, request, onSaved}) {
  container.replaceChildren();
  if (!organization || organization.role !== 'owner') return () => {};
  let original = organization.name;
  const form = document.createElement('form');
  form.className = 'organization-settings';
  const label = document.createElement('label');
  label.textContent = 'Nome do espaço';
  const input = document.createElement('input');
  input.type = 'text'; input.required = true; input.value = original;
  input.autocomplete = 'organization';
  label.append(input);
  const button = document.createElement('button');
  button.className = 'btn btn-primary';
  button.type = 'submit'; button.textContent = 'Salvar nome';
  const status = document.createElement('p');
  status.setAttribute('role', 'status'); status.setAttribute('aria-live', 'polite');
  form.append(label, button, status); container.append(form);
  let active = true, saving = false;
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const name = input.value.trim();
    if (!name || Array.from(name).length > 120 || /[\x00-\x1f\x7f]/.test(name)) {
      status.textContent = 'Informe um nome de 1 a 120 caracteres, sem quebras de linha.'; return;
    }
    if (saving) return;
    saving = true; button.disabled = true; input.disabled = true; status.textContent = 'Salvando…';
    try {
      const result = await request('/api/organizations/' + encodeURIComponent(organization.id),
        {method: 'PATCH', body: {name, expected_name: original}});
      if (!active) return;
      original = result.organization.name; input.value = original;
      status.textContent = 'Nome salvo.'; onSaved?.(result.organization);
    } catch (error) {
      if (active) status.textContent = error?.message || 'Não foi possível salvar o nome.';
    } finally {
      saving = false; if (active) {button.disabled = false; input.disabled = false;}
    }
  });
  return () => { active = false; container.replaceChildren(); };
}
