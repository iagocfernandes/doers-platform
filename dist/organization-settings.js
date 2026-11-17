import {prepareOrganizationLogo, renderOrganizationMark} from './organization-logo.js';

/** Owner-only identity editor. request has the same contract as live.js api(). */
export function mountOrganizationSettings(container, {organization, request, onSaved}) {
  container.replaceChildren();
  if (!organization || organization.role !== 'owner') return () => {};
  let current = {...organization}, original = organization.name;
  let active = true, saving = false, preparing = false, selection = 0;
  let photo = current.logo_data_url || null;
  const events = new container.ownerDocument.defaultView.AbortController(), {signal} = events;
  const photoForm = document.createElement('form');
  photoForm.className = 'organization-settings organization-photo-settings';
  photoForm.innerHTML = `<h3>Foto da organização</h3>
    <p class="organization-settings-hint" id="organization-photo-hint">Aparece na barra lateral para toda a equipe. PNG, JPG ou WebP de até 5 MB.</p>
    <div class="organization-photo-row"><span class="workspace-mark organization-photo-preview" role="img" aria-label="Prévia da foto da organização"></span>
    <div class="organization-photo-controls"><input type="file" accept="image/png,image/jpeg,image/webp" aria-label="Escolher foto da organização" aria-describedby="organization-photo-hint" hidden>
    <button type="button" class="btn btn-secondary" data-photo-choose>Trocar foto</button>
    <button type="button" class="organization-settings-link" data-photo-remove>Remover foto</button></div></div>
    <div class="organization-photo-actions"><button type="submit" class="btn btn-primary" data-photo-save>Salvar foto</button>
    <button type="button" class="btn btn-secondary" data-photo-cancel>Cancelar</button></div>
    <p role="status" aria-live="polite" data-photo-status></p>`;
  const preview = photoForm.querySelector('.organization-photo-preview');
  const fileInput = photoForm.querySelector('input');
  const photoStatus = photoForm.querySelector('[data-photo-status]');
  const photoSave = photoForm.querySelector('[data-photo-save]');
  const photoCancel = photoForm.querySelector('[data-photo-cancel]');
  const photoRemove = photoForm.querySelector('[data-photo-remove]');
  const form = document.createElement('form');
  form.className = 'organization-settings organization-name-settings';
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
  form.append(label, button, status); container.append(photoForm, form);
  function paintPhoto() {
    preview.innerHTML = renderOrganizationMark({...current, logo_data_url: photo});
    const dirty = photo !== (current.logo_data_url || null);
    container.querySelectorAll('button,input').forEach(control => {control.disabled = saving || preparing});
    photoSave.disabled ||= !dirty;
    photoCancel.disabled ||= !dirty;
    photoRemove.hidden = !photo;
  }
  photoForm.querySelector('[data-photo-choose]').addEventListener('click', () => fileInput.click(), {signal});
  fileInput.addEventListener('change', async () => {
    const file = fileInput.files?.[0];
    if (!file || saving || preparing) return;
    const ticket = ++selection;
    preparing = true; photoStatus.textContent = 'Preparando imagem…'; paintPhoto();
    try {
      const result = await prepareOrganizationLogo(file, container.ownerDocument);
      if (!active || ticket !== selection) return;
      photo = result; photoStatus.textContent = 'Confira a prévia e clique em Salvar foto.';
    } catch (error) {
      if (active && ticket === selection) photoStatus.textContent = error?.message || 'Não foi possível preparar a imagem.';
    } finally {
      if (active && ticket === selection) {preparing = false; fileInput.value = ''; paintPhoto()}
    }
  }, {signal});
  photoRemove.addEventListener('click', () => {
    if (saving || preparing) return;
    photo = null; fileInput.value = ''; photoStatus.textContent = 'Clique em Salvar foto para usar o ícone padrão.'; paintPhoto();
  }, {signal});
  photoCancel.addEventListener('click', () => {
    if (saving || preparing) return;
    photo = current.logo_data_url || null; fileInput.value = ''; photoStatus.textContent = ''; paintPhoto();
  }, {signal});
  photoForm.addEventListener('submit', async event => {
    event.preventDefault();
    if (saving || preparing || photo === (current.logo_data_url || null)) return;
    saving = true; photoStatus.textContent = 'Salvando foto…'; paintPhoto();
    try {
      const result = await request('/api/organizations/' + encodeURIComponent(organization.id) + '/logo',
        {method: 'PATCH', body: {logo_data_url: photo, expected_logo_version: current.logo_version || null}, signal});
      if (!active) return;
      current = {...current, ...result.organization};
      photo = current.logo_data_url || null;
      photoStatus.textContent = photo ? 'Foto salva.' : 'Foto removida. O ícone padrão está em uso.';
      onSaved?.(current);
    } catch (error) {
      if (active) photoStatus.textContent = error?.message || 'Não foi possível salvar a foto. Tente novamente.';
    } finally {
      saving = false; if (active) paintPhoto();
    }
  }, {signal});
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const name = input.value.trim();
    if (!name || Array.from(name).length > 120 || /[\x00-\x1f\x7f]/.test(name)) {
      status.textContent = 'Informe um nome de 1 a 120 caracteres, sem quebras de linha.'; return;
    }
    if (saving || preparing) return;
    saving = true; status.textContent = 'Salvando…'; paintPhoto();
    try {
      const result = await request('/api/organizations/' + encodeURIComponent(organization.id),
        {method: 'PATCH', body: {name, expected_name: original}, signal});
      if (!active) return;
      current = {...current, ...result.organization};
      original = current.name; input.value = original;
      status.textContent = 'Nome salvo.'; onSaved?.(current);
    } catch (error) {
      if (active) status.textContent = error?.message || 'Não foi possível salvar o nome.';
    } finally {
      saving = false; if (active) paintPhoto();
    }
  }, {signal});
  paintPhoto();
  return () => { active = false; selection++; events.abort(); container.replaceChildren(); };
}
