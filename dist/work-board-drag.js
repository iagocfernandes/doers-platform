const LABELS = {todo:'A fazer', in_progress:'Em andamento', waiting:'Aguardando', completed:'Concluído', cancelled:'Cancelado'};
const DROP_SELECTOR = '[data-work-drop], [data-status-drop]';

function dropKey(column) {
  if (!column) return null;
  const {workDrop, statusDrop} = column.dataset;
  if (workDrop !== undefined) return workDrop;
  return Object.hasOwn(LABELS, statusDrop) ? statusDrop : null;
}

/** Attach board interactions; the caller owns rendering and persistence. */
export function mountWorkBoardDrag(host, {getItem, getGroup = item => item.status, onMove, onAnnounce = () => {}}) {
  const doc = host.ownerDocument;
  let gesture = null, busy = false, destroyed = false, suppressed = null, clickTimer;
  const announce = text => onAnnounce(text);
  const columns = () => [...host.querySelectorAll(DROP_SELECTOR)].filter(el => dropKey(el) !== null);
  const restore = (el, name, value) => value === null ? el.removeAttribute(name) : el.setAttribute(name, value);
  function clean() {
    if (!gesture) return;
    const {card, handle, ghost, grabbed} = gesture;
    card.classList.remove('is-dragging');
    restore(handle, 'aria-pressed', grabbed);
    columns().forEach(col => col.classList.remove('is-drop-target'));
    ghost?.remove();
    gesture = null;
  }
  function cancel(message = true) {
    const active = gesture?.active;
    clean();
    if (active && message) announce('Movimentação cancelada.');
  }
  function target(col) {
    if (!gesture) return;
    columns().forEach(el => el.classList.toggle('is-drop-target', el === col));
    gesture.target = col;
  }
  function begin(handle, mode, x = 0, y = 0, pointerId = null) {
    if (busy || destroyed || gesture) return;
    const card = handle.closest('[data-work-card]'), id = handle.dataset.workDrag;
    if (!card || !host.contains(card) || card.dataset.workCard !== id) return;
    const item = getItem(id);
    if (!item) return;
    gesture = {card, handle, id, revision:item.revision, source:getGroup(item), mode, x, y, pointerId, active:false, grabbed:handle.getAttribute('aria-pressed'), target:null};
  }
  function activate() {
    if (!gesture || gesture.active) return;
    const g = gesture;
    g.active = true;
    g.card.classList.add('is-dragging');
    g.handle.setAttribute('aria-pressed', 'true');
    if (g.mode === 'pointer') {
      g.ghost = g.card.cloneNode(true);
      g.ghost.classList.remove('is-dragging');
      g.ghost.classList.add('wk-drag-ghost');
      g.ghost.setAttribute('aria-hidden', 'true');
      g.ghost.setAttribute('inert', '');
      [g.ghost, ...g.ghost.querySelectorAll('[id]')].forEach(el => el.removeAttribute('id'));
      doc.getSelection()?.removeAllRanges();
      Object.assign(g.ghost.style, {position:'fixed', zIndex:'2147483647', pointerEvents:'none', width:`${g.card.getBoundingClientRect().width}px`, margin:'0', opacity:'0.88'});
      doc.body.append(g.ghost);
    } else {
      const list = columns();
      target(list.find(col => dropKey(col) === g.source) || list[0] || null);
    }
    announce('Movimentação iniciada. Use as setas para escolher a coluna, Enter para confirmar ou Escape para cancelar.');
  }
  function suppressNextClick(g) {
    suppressed = {card:g.card, origin:g.origin};
    clearTimeout(clickTimer);
    clickTimer = setTimeout(() => {suppressed = null;}, 500);
  }
  async function commit() {
    const g = gesture;
    if (!g?.active) { clean(); return; }
    const key = g.target?.isConnected && host.contains(g.target) ? dropKey(g.target) : null;
    clean();
    if (key === null) { announce('Movimentação cancelada.'); return; }
    if (key === g.source) { announce('A tarefa permanece na mesma coluna.'); return; }
    busy = true;
    try { await onMove(g.id, key, {revision:g.revision}); }
    catch { announce('Não foi possível mover a tarefa.'); }
    finally { busy = false; }
  }
  function pointerdown(event) {
    if (event.button !== 0 || !event.isPrimary) return;
    suppressed = null; clearTimeout(clickTimer);
    const card = event.target.closest?.('[data-work-card]');
    if (!card || !host.contains(card)) return;
    const handle = card.querySelector('[data-work-drag]');
    if (!handle) return;
    begin(handle, 'pointer', event.clientX, event.clientY, event.pointerId);
    if (gesture) gesture.origin = event.target;
  }
  function pointermove(event) {
    const g = gesture;
    if (!g || g.mode !== 'pointer' || g.pointerId !== event.pointerId) return;
    if (!g.card.isConnected || !g.handle.isConnected) { cancel(); return; }
    if (!g.active && Math.hypot(event.clientX-g.x, event.clientY-g.y) < 5) return;
    activate();
    event.preventDefault();
    Object.assign(g.ghost.style, {left:`${event.clientX+12}px`, top:`${event.clientY+12}px`});
    const hit = doc.elementFromPoint(event.clientX,event.clientY)?.closest(DROP_SELECTOR);
    target(hit && host.contains(hit) && dropKey(hit) !== null ? hit : null);
  }
  function pointerup(event) {
    const g = gesture;
    if (!g || g.mode !== 'pointer' || g.pointerId !== event.pointerId) return;
    if (g.active) { suppressNextClick(g); void commit(); } else clean();
  }
  function pointercancel(event) {
    if (gesture?.mode === 'pointer' && gesture.pointerId === event.pointerId) cancel();
  }
  function keydown(event) {
    if (event.key === 'Escape' && gesture) { event.preventDefault(); if (gesture.active && gesture.mode === 'pointer') suppressNextClick(gesture); cancel(); return; }
    const handle = event.target.closest?.('[data-work-drag]');
    if (!handle || !host.contains(handle)) return;
    if (!gesture && (event.key === ' ' || event.key === 'Enter')) {
      event.preventDefault(); begin(handle, 'keyboard'); activate(); return;
    }
    if (!gesture || gesture.mode !== 'keyboard' || gesture.handle !== handle) return;
    if (event.key === 'ArrowLeft' || event.key === 'ArrowRight') {
      event.preventDefault();
      const list = columns(), index = list.indexOf(gesture.target);
      const next = list[Math.max(0, Math.min(list.length - 1, index + (event.key === 'ArrowRight' ? 1 : -1)))];
      if (next) {
        target(next);
        next.scrollIntoView({block:'nearest', inline:'nearest'});
        const key = dropKey(next);
        const label = next.getAttribute('aria-label') || (next.hasAttribute('data-work-drop') ? key || 'Sem grupo' : LABELS[key]);
        announce(`Coluna ${label}.`);
      }
    } else if (event.key === ' ' || event.key === 'Enter') { event.preventDefault(); void commit(); }
  }
  function click(event) {
    if (!suppressed) return;
    const {card, origin} = suppressed;
    if (event.target === origin || card.contains(event.target) || event.target.contains?.(card)) {
      suppressed = null; clearTimeout(clickTimer); event.preventDefault(); event.stopImmediatePropagation();
    }
  }
  const Observer = doc.defaultView?.MutationObserver || globalThis.MutationObserver;
  const observer = Observer && new Observer(() => {
    if (gesture && (!host.isConnected || !gesture.card.isConnected || !gesture.handle.isConnected || (gesture.target && !gesture.target.isConnected))) cancel();
  });
  observer?.observe(doc.documentElement, {childList:true, subtree:true});
  function nativeDrag(event) { if (gesture?.mode === 'pointer') event.preventDefault(); }
  host.addEventListener('dragstart', nativeDrag);
  host.addEventListener('pointerdown', pointerdown);
  host.addEventListener('keydown', keydown);
  doc.addEventListener('pointermove', pointermove, {passive:false});
  doc.addEventListener('pointerup', pointerup);
  doc.addEventListener('pointercancel', pointercancel);
  doc.addEventListener('keydown', escapeOutside);
  doc.addEventListener('click', click, true);
  function escapeOutside(event) { if (event.key === 'Escape' && gesture && !host.contains(event.target)) { event.preventDefault(); if (gesture.active && gesture.mode === 'pointer') suppressNextClick(gesture); cancel(); } }
  return {
    isDragging: () => Boolean(gesture?.active),
    destroy() {
      destroyed = true; cancel(false); observer?.disconnect(); clearTimeout(clickTimer);
      host.removeEventListener('dragstart', nativeDrag); host.removeEventListener('pointerdown', pointerdown); host.removeEventListener('keydown', keydown);
      doc.removeEventListener('pointermove', pointermove); doc.removeEventListener('pointerup', pointerup);
      doc.removeEventListener('pointercancel', pointercancel); doc.removeEventListener('keydown', escapeOutside); doc.removeEventListener('click', click, true);
    }
  };
}
