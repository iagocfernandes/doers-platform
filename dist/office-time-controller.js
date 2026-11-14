/** Pure clock/preferences. Safe in the initial live.js graph, without Three. */
export const OFFICE_TIME_ZONE = 'America/Sao_Paulo';
export const OFFICE_TIME_KEY = 'doers-office-lighting-v2';
const LEGACY_KEY = 'doers-office-lighting-v1';
const MODES = ['auto', 'day', 'night', 'preview'];
export const normalizeOfficeHour = hour => Number.isFinite(hour) ? ((hour % 24) + 24) % 24 : 12;
export const officeLightingDelta = seconds => Number.isFinite(seconds) ? Math.max(0, Math.min(seconds, .25)) : 0;

/** IANA conversion, independent of OS/browser TZ; h23 keeps midnight at 00. */
export function officeHourAt(date, timeZone = OFFICE_TIME_ZONE) {
  const parts = new Intl.DateTimeFormat('en-GB', {
    timeZone, hourCycle:'h23', hour:'2-digit', minute:'2-digit', second:'2-digit',
  }).formatToParts(date);
  const value = type => Number(parts.find(part => part.type === type).value);
  return value('hour') + value('minute')/60 + value('second')/3600 + date.getMilliseconds()/3600000;
}
// Compatibility name: "local" now means local to the explicit office zone.
export const officeLocalHour = officeHourAt;

export function officeTimePeriod(hour) {
  hour = normalizeOfficeHour(hour);
  return hour < 6 || hour >= 20 ? 'Noite' : hour < 10 ? 'Manhã' : hour < 17 ? 'Dia' : hour < 20 ? 'Entardecer' : 'Noite';
}

export function readOfficeTimePreference(storage) {
  try {
    const raw = storage?.getItem(OFFICE_TIME_KEY);
    const value = JSON.parse(raw ?? storage?.getItem(LEGACY_KEY) ?? 'null');
    const version = raw == null ? 1 : 2;
    if (value?.version === version && MODES.includes(value.mode) && typeof value.hour === 'number' && Number.isFinite(value.hour) && value.hour >= 0 && value.hour < 24) {
      const preference = {mode:value.mode,hour:value.hour};
      // Never persist/restore a browser zone. Legacy auto immediately uses Brasília.
      if (version === 1) {
        try { storage?.setItem(OFFICE_TIME_KEY, JSON.stringify({version:2,...preference})); } catch {}
      }
      return preference;
    }
  } catch { /* Private browsing / disabled or corrupt storage: auto still works. */ }
  return {mode:'auto',hour:14};
}

/** One low-frequency clock; no animation loop. Dependencies injectable for tests. */
export function createOfficeTimeController({
  storage, now = () => new Date(), document:doc = document, timeZone = OFFICE_TIME_ZONE,
  schedule = (fn,ms) => setTimeout(fn,ms), cancel = id => clearTimeout(id),
  onChange = () => {},
} = {}) {
  let preference = readOfficeTimePreference(storage), timer = null, disposed = false;
  function snapshot() {
    const hour = preference.mode === 'auto' ? officeHourAt(now(), timeZone) : preference.mode === 'day' ? 14 : preference.mode === 'night' ? 22 : preference.hour;
    return {...preference,hour,period:officeTimePeriod(hour)};
  }
  function clear() { if (timer !== null) cancel(timer); timer = null; }
  function tick() {
    clear();
    if (disposed || doc.hidden) return;
    onChange(snapshot());
    if (preference.mode === 'auto') timer = schedule(tick, 30000);
  }
  function set(mode, hour = preference.hour) {
    if (disposed || !MODES.includes(mode)) return;
    if (typeof hour !== 'number' || !Number.isFinite(hour)) return;
    preference = {mode,hour:normalizeOfficeHour(hour)};
    try { storage?.setItem(OFFICE_TIME_KEY, JSON.stringify({version:2,...preference})); } catch {}
    tick();
  }
  const visibility = () => doc.hidden ? clear() : tick();
  doc.addEventListener('visibilitychange', visibility);
  tick();
  return {snapshot,set,destroy() {
    if (disposed) return;
    disposed = true; clear(); doc.removeEventListener('visibilitychange', visibility);
  }};
}
