import { createOfficeTimeController, readOfficeTimePreference } from './office-time-controller.js';

/** Browser-only preference: no transport, backend action or global interface theme. */
export function mountOfficeTimeControls(surface, {onChange = () => {}} = {}) {
  const node = document.createElement('details');
  node.className = 'ol-time-controls';
  node.innerHTML = `<summary><span>Luz do cenário</span><strong class="ol-time-summary"></strong></summary>
    <div class="ol-time-panel">
      <label>Iluminação<select class="ol-time-mode" aria-label="Iluminação do cenário">
        <option value="auto">Automático (Brasília)</option>
        <option value="day">Dia</option><option value="night">Noite</option>
        <option value="preview">Prévia de horário</option>
      </select></label>
      <label class="ol-time-preview" hidden>Horário da prévia
        <input class="ol-time-hour" aria-label="Horário da prévia" type="range" min="0" max="23.75" step="0.25" value="14">
      </label>
      <output class="ol-time-readout"></output>
      <p class="ol-time-local">Automático: horário de Brasília (BRT · America/Sao_Paulo), independente do fuso do dispositivo. Não consulta localização.</p>
      <p class="ol-time-help">Ciclo visual aproximado, sem astronomia real ou geolocalização. Preferência só neste navegador; não muda a interface.</p>
      <p class="ol-time-fallback" hidden>Vista superior: iluminação original preservada. A luz por horário está disponível na perspectiva.</p>
    </div>`;
  surface.append(node);
  const mode = node.querySelector('.ol-time-mode'), range = node.querySelector('.ol-time-hour');
  let storage;
  try { storage=window.localStorage; } catch {}
  // snapshot().hour is effective (e.g. 22 in night mode), not the saved preview.
  range.value = String(readOfficeTimePreference(storage).hour);
  function render(state) {
    mode.value = state.mode;
    node.querySelector('.ol-time-summary').textContent = state.mode === 'auto' ? 'Automático (Brasília)' : state.mode === 'preview' ? state.period : state.mode === 'day' ? 'Dia' : 'Noite';
    node.querySelector('.ol-time-preview').hidden = state.mode !== 'preview';
    if (state.mode === 'preview') range.value = String(state.hour);
    const minutes = Math.floor(state.hour*60 + 1e-8);
    node.querySelector('.ol-time-readout').textContent = `${state.period} · ${String(Math.floor(minutes/60)).padStart(2,'0')}:${String(minutes%60).padStart(2,'0')}${state.mode === 'auto' ? ' BRT · Brasília' : ' · prévia'}`;
    onChange(state);
  }
  const controller = createOfficeTimeController({storage,onChange:render});
  const change = () => controller.set(mode.value);
  const input = () => controller.set('preview',Number(range.value));
  mode.addEventListener('change',change);
  range.addEventListener('input',input);
  return {
    snapshot:controller.snapshot,
    setAvailable(available) {
      mode.disabled = !available; range.disabled = !available;
      node.querySelector('.ol-time-fallback').hidden = available;
    },
    destroy() {
      controller.destroy(); mode.removeEventListener('change',change); range.removeEventListener('input',input); node.remove();
    },
  };
}
