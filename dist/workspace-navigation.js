const idPattern = /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i;
export const workspaceWidth = {initial: 248, min: 208, max: 352};
export const clampWorkspaceWidth = width => Math.min(workspaceWidth.max, Math.max(workspaceWidth.min, Math.round(width)));

export function workspaceLocation(hash) {
  if (hash === '#workspace') return {kind: 'last'};
  const [, path, id, viewId] = /^#work\/(pages|bases)(?:\/([^/?]+))?(?:\?view=([^/?&]+))?$/.exec(hash) || [];
  if (!path || (id && !idPattern.test(id)) || (viewId && (path !== 'bases' || !id || !idPattern.test(viewId)))) return null;
  return {kind: path === 'bases' ? 'base' : 'page', id: id || null, ...(viewId && {viewId})};
}

export function workspaceHash(kind, id, viewId) {
  return '#work/' + (kind === 'base' ? 'bases' : 'pages') + (id ? '/' + id : '') +
    (kind === 'base' && id && viewId ? '?view=' + viewId : '');
}

export function workspacePageHref(window, id, scope) {
  if (!idPattern.test(id)) return '';
  const hash = workspaceHash('page', id);
  if (!scope?.organization_id || !scope.agent_id || !scope.profile_id) return hash;
  const url = new URL('/', window.location.href);
  url.search = new URLSearchParams({
    organization_id: scope.organization_id, agent_id: scope.agent_id, profile_id: scope.profile_id,
  });
  url.hash = hash;
  return url.pathname + url.search + url.hash;
}

export function mountWorkspaceResize(shell, sidebar, preferences) {
  const separator = shell.ownerDocument.createElement('div');
  separator.className = 'workspace-pages__resize';
  separator.tabIndex = 0;
  separator.setAttribute('role', 'separator');
  separator.setAttribute('aria-label', 'Largura da navegação');
  separator.setAttribute('aria-orientation', 'vertical');
  separator.setAttribute('aria-controls', sidebar.id);
  separator.setAttribute('aria-valuemin', workspaceWidth.min);
  separator.setAttribute('aria-valuemax', workspaceWidth.max);
  let width, drag;
  function apply(next) {
    width = clampWorkspaceWidth(next);
    shell.style.setProperty('--workspace-sidebar-width', `${width}px`);
    separator.setAttribute('aria-valuenow', width);
    separator.setAttribute('aria-valuetext', `${width} pixels`);
  }
  apply(preferences.state.width);
  separator.addEventListener('pointerdown', event => {
    if (event.button !== 0 || drag) return;
    event.preventDefault();
    separator.focus({preventScroll: true});
    separator.setPointerCapture(event.pointerId);
    drag = {id: event.pointerId, x: event.clientX, width};
    separator.classList.add('is-dragging');
  });
  separator.addEventListener('pointermove', event => {
    if (drag?.id === event.pointerId) apply(drag.width + event.clientX - drag.x);
  });
  function finish(commit) {
    const previous = drag;
    drag = null;
    separator.classList.remove('is-dragging');
    if (separator.hasPointerCapture(previous.id)) separator.releasePointerCapture(previous.id);
    if (commit) preferences.save({width});
    else apply(previous.width);
  }
  separator.addEventListener('pointerup', event => {if (drag?.id === event.pointerId) finish(true);});
  for (const eventName of ['pointercancel', 'lostpointercapture']) {
    separator.addEventListener(eventName, event => {if (drag?.id === event.pointerId) finish(false);});
  }
  separator.addEventListener('keydown', event => {
    if (event.altKey || event.metaKey || event.ctrlKey || event.isComposing) return;
    const step = event.shiftKey ? 32 : 16;
    const next = {ArrowLeft: width - step, ArrowRight: width + step, Home: workspaceWidth.min, End: workspaceWidth.max}[event.key];
    if (event.key === 'Escape' && drag) finish(false);
    else if (Number.isFinite(next) && !drag) {
      apply(next);
      preferences.save({width});
    } else return;
    event.preventDefault();
  });
  return separator;
}

export function workspaceNavigationPreferences(window, scope, actor) {
  const key = scope && actor && `doers.workspace.navigation:${JSON.stringify([scope, actor])}`;
  let saved = {};
  try {
    if (key) saved = JSON.parse(window.localStorage.getItem(key)) || {};
  } catch {}
  const destination = workspaceLocation(saved.destination);
  const state = {
    expanded: Array.isArray(saved.expanded) ? saved.expanded.filter(id => idPattern.test(id)) : [],
    destination: destination?.kind === 'last' ? null : destination,
    width: Number.isFinite(saved.width) ? clampWorkspaceWidth(saved.width) : workspaceWidth.initial,
    collapsed: saved.collapsed === true,
  };
  return {
    state,
    save({expanded = state.expanded, destination = state.destination, width = state.width, collapsed = state.collapsed}) {
      Object.assign(state, {expanded, destination, width: clampWorkspaceWidth(width), collapsed});
      if (!key) return;
      try {
        window.localStorage.setItem(key, JSON.stringify({
          expanded, destination: destination && workspaceHash(destination.kind, destination.id, destination.viewId),
          width: state.width, collapsed,
        }));
      } catch {}
    },
  };
}

export function workspaceNavigationPositions(window, scope, actor) {
  const key = scope && actor && `doers.workspace.positions:${JSON.stringify([scope, actor])}`;
  const limit = 100;
  let positions = new Map(), dirty = false;
  try {
    if (key) positions = new Map(JSON.parse(window.sessionStorage.getItem(key)).slice(-limit));
  } catch {}
  return {
    get: entry => positions.get(entry),
    set(entry, position) {
      positions.delete(entry);
      positions.set(entry, position);
      if (positions.size > limit) positions.delete(positions.keys().next().value);
      dirty = true;
    },
    persist() {
      if (!key || !dirty) return;
      try {
        window.sessionStorage.setItem(key, JSON.stringify([...positions]));
        dirty = false;
      } catch {}
    },
  };
}
