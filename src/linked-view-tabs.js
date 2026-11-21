export const maxViewTabs = 50;
const viewIdPattern = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/;

export function linkedViewLocation(editor, getPos, blockId) {
  if (editor.isDestroyed) return null;
  const pos = getPos();
  if (typeof pos !== 'number') return null;
  const doc = editor.state.doc;
  const node = doc.nodeAt(pos);
  if (node?.type.name !== 'linkedWorkView' || node.attrs.blockId !== blockId) return null;

  const $pos = doc.resolve(pos);
  const group = $pos.parent.type.name === 'workspaceViewTabs' ? $pos.parent : null;
  return {
    pos, node, group,
    groupId: group?.attrs.blockId ?? null,
    groupPos: group ? $pos.before() : null,
    index: $pos.index(),
  };
}

function focusView(editor, id) {
  queueMicrotask(() => {
    if (editor.isDestroyed) return;
    const surface = editor.view.dom;
    const tab = surface.ownerDocument.getElementById('view-tab-' + id);
    if (tab && surface.contains(tab)) {
      tab.click();
      tab.focus({preventScroll: true});
      return;
    }
    const panel = [...surface.querySelectorAll('.task-linked-view')].find(node => node.dataset.blockId === id);
    panel?.querySelector('.task-linked-view__add-tab')?.focus({preventScroll: true});
  });
}

export function appendLinkedViewTab(editor, getPos, origin, viewId, config) {
  if (!editor.isEditable || typeof viewId !== 'string' || !viewIdPattern.test(viewId)) return false;
  const current = linkedViewLocation(editor, getPos, origin.node.attrs.blockId);
  if (!current || current.groupId !== origin.groupId || current.node.attrs.viewId !== origin.node.attrs.viewId ||
      current.group?.childCount >= maxViewTabs) return false;

  const id = crypto.randomUUID();
  const next = current.node.type.create({blockId: id, viewId, config: structuredClone(config)});
  const tr = editor.state.tr;
  if (current.group) {
    tr.insert(current.groupPos + current.group.nodeSize - 1, next);
  } else {
    const type = editor.schema.nodes.workspaceViewTabs;
    if (!type) return false;
    const group = type.create({blockId: crypto.randomUUID()}, [current.node, next]);
    tr.replaceWith(current.pos, current.pos + current.node.nodeSize, group);
  }
  if (!tr.docChanged) return false;
  editor.view.dispatch(tr);
  focusView(editor, id);
  return true;
}

export function removeLinkedViewTab(editor, getPos, blockId) {
  if (!editor.isEditable) return false;
  const current = linkedViewLocation(editor, getPos, blockId);
  if (!current?.group || current.group.childCount < 2) return false;
  const {group, groupPos, pos, node, index} = current;
  const next = group.child(index + 1 < group.childCount ? index + 1 : index - 1);
  const tr = editor.state.tr;
  if (group.childCount === 2) tr.replaceWith(groupPos, groupPos + group.nodeSize, next);
  else tr.delete(pos, pos + node.nodeSize);
  if (!tr.docChanged) return false;
  editor.view.dispatch(tr);
  focusView(editor, next.attrs.blockId);
  return true;
}
