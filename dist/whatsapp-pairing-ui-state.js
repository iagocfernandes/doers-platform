const uuid = /^[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}$/;
const generation = row => uuid.test(row?.activation_generation || '') ? row.activation_generation : null;
const mode = row => row.connection_mode === 'native' ? 'native' : 'managed';
const pending = row => row.state === 'connecting' || row.state === 'qr_pending';

export function trackWhatsAppPairing(window, scope) {
  const storageKey = scope.actorId && 'doers-whatsapp-pairing:' + [scope.actorId, scope.organizationId, scope.agentId, scope.profileId].join(':');
  let attempt = null;
  try {
    const saved = storageKey && JSON.parse(window.sessionStorage.getItem(storageKey));
    if (saved && ['native', 'managed'].includes(saved.mode) &&
        [saved.key, saved.generation, saved.previousGeneration].every(value => value === null || uuid.test(value))) {
      attempt = saved;
    }
  } catch {}

  function save(value) {
    attempt = value;
    if (!storageKey) return;
    try {
      if (value) window.sessionStorage.setItem(storageKey, JSON.stringify(value));
      else window.sessionStorage.removeItem(storageKey);
    } catch {}
  }

  function current(row) {
    return attempt?.mode === mode(row) ? attempt : null;
  }

  function confirmed(row) {
    if (row.state !== 'connected') return false;
    if (mode(row) === 'managed') return true;
    const id = generation(row);
    if (row.reason_code !== 'native_activation_confirmed' || !id) return false;
    const waiting = current(row);
    return waiting?.generation ? waiting.generation === id : waiting?.previousGeneration !== id;
  }

  return {
    start(row) {
      const waiting = current(row);
      if (waiting?.key) return waiting.key;
      const key = crypto.randomUUID();
      save({mode: mode(row), key, generation: null, previousGeneration: generation(row)});
      return key;
    },
    observe(row, onboarding) {
      const waiting = current(row), id = generation(row);
      if (confirmed(row)) {
        if (waiting) save(null);
        return Boolean(waiting || onboarding);
      }
      if (pending(row)) {
        if (mode(row) === 'native' && id && !waiting) {
          save({mode: 'native', key: null, generation: id, previousGeneration: null});
        } else if (waiting && (waiting.mode === 'managed' || id && id !== waiting.previousGeneration && (!waiting.generation || waiting.generation === id))) {
          save({...waiting, key: null, generation: id});
        }
      }
      if (waiting && row.can_connect === true && (row.state === 'expired' || row.state === 'error') &&
          (!waiting.generation || waiting.generation === id)) save(null);
      return false;
    },
    hidesOldSession(row, onboarding) {
      return mode(row) === 'native' && row.state === 'connected' && !confirmed(row) && Boolean(current(row) || onboarding);
    },
    waiting(row) {
      return Boolean(current(row));
    },
    inProgress() {
      return Boolean(attempt);
    },
    cancel() {
      save(null);
    },
  };
}
