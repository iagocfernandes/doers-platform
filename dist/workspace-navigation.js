const idPattern = /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i;

export function workspaceLocation(hash) {
  if (hash === '#workspace') return {kind: 'last'};
  const [, path, id] = /^#work\/(pages|bases)(?:\/([^/]+))?$/.exec(hash) || [];
  if (!path || (id && !idPattern.test(id))) return null;
  return {kind: path === 'bases' ? 'base' : 'page', id: id || null};
}

export function workspaceHash(kind, id) {
  return '#work/' + (kind === 'base' ? 'bases' : 'pages') + (id ? '/' + id : '');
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
  };
  return {
    state,
    save({expanded = state.expanded, destination = state.destination}) {
      Object.assign(state, {expanded, destination});
      if (!key) return;
      try {
        window.localStorage.setItem(key, JSON.stringify({
          expanded, destination: destination && workspaceHash(destination.kind, destination.id),
        }));
      } catch {}
    },
  };
}
