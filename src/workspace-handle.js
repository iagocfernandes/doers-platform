import {icon} from '../dist/ui.js';
import {changes, columnOf, endOf, holds, startOf, wordsOf} from './workspace-rows.js';

const step = 26, farEnough = 4;

/** The "+" and the handle beside the line under the mouse, and dragging a block by it: to another place, another level or another page. */
export function mountHandle(editor, container, {doc, win, view, ways, rows, find, domOf, isClosed, isShown, current, change, limits, send, offers, openMenu, pick}) {
  const el = className => {
    const node = doc.createElement('div');
    node.className = className;
    return node;
  };
  const gutter = el('ws-gutter'), line = el('ws-drop');
  const control = (label, glyph) => {
    const node = doc.createElement('button');
    node.type = 'button';
    node.setAttribute('aria-label', label);
    node.setAttribute('aria-haspopup', 'dialog');
    node.setAttribute('aria-expanded', 'false');
    node.innerHTML = glyph;
    // The cursor stays where it is until the menu says what to do.
    node.addEventListener('mousedown', event => event.preventDefault());
    gutter.append(node);
    return node;
  };
  const plus = control('Adicionar bloco', icon('plus')), grip = control('Ações do bloco', '<i></i>');
  plus.title = 'Adicionar bloco';
  grip.title = 'Arraste para mover, clique para ver as ações';
  line.hidden = true;
  container.append(gutter, line);
  let over = null, drag = null, frame = 0, mouse = null, dead = false;

  const page = () => container.closest('.workspace-pages');
  const narrow = win.matchMedia?.('(max-width: 760px)');
  const target = () => find(over) || current() || rows()[0];

  function place(row) {
    over = row.id;
    if (narrow?.matches) return;
    const dom = domOf(row), words = wordsOf(row) && view.nodeDOM(startOf(row) - 1);
    if (!dom) return;
    const box = dom.getBoundingClientRect(), base = container.getBoundingClientRect(), style = win.getComputedStyle(dom);
    let {top} = box;
    if (words) {
      const inner = win.getComputedStyle(words);
      top = words.getBoundingClientRect().top + parseFloat(inner.paddingTop) + ((parseFloat(inner.lineHeight) || 24) - 24) / 2;
    } else top += Math.min(2, Math.max(0, (box.height - 24) / 2)) || (box.height - 24) / 2;
    gutter.style.top = top - base.top + 'px';
    gutter.style.left = box.left - (parseFloat(style.marginLeft) || 0) - base.left - 42 + 'px';
  }

  /** The column under the mouse. The space at its left, where its controls are, is of it too. */
  function columnAt(x, y) {
    for (const group of view.dom.querySelectorAll(':scope > .workspace-columns')) {
      const box = group.getBoundingClientRect();
      if (y < box.top || y > box.bottom) continue;
      const columns = [...group.children].filter(child => child.matches('.workspace-column'));
      return columns.find(child => {
        const {left, right, top, bottom} = child.getBoundingClientRect();
        return x >= left - 46 && x <= right && y >= top && y <= bottom;
      }) || (x > box.right ? columns.at(-1) : x < box.left ? columns[0] : null);
    }
    return null;
  }

  /** The line at this height, whatever is the side of the page the mouse is on. */
  function rowNear(x, y) {
    const all = rows(), column = columnAt(x, y), base = (column || view.dom).getBoundingClientRect();
    let node = doc.elementFromPoint(base.right - 12, y);
    if (column && !column.contains(node)) return null;
    if (!node || !view.dom.contains(node)) return null;
    for (; node !== view.dom; node = node.parentElement) {
      const {blockId} = node.dataset, row = blockId && all.find(({id}) => id === blockId);
      if (row) return row;
    }
    return null;
  }

  const show = visible => gutter.classList.toggle('is-visible', visible && editor.isEditable);

  function hover() {
    frame = 0;
    if (dead || drag || ways.menu.isOpen || !editor.isEditable || !mouse || narrow?.matches) return;
    const {x, y, inside} = mouse, base = container.getBoundingClientRect();
    if (!inside || x < base.left - 64 || x > base.right + 64 || y < base.top - 4 || y > base.bottom) return show(false);
    if (gutter.contains(mouse.target)) return;
    const row = rowNear(x, y);
    if (row) place(row);
    show(Boolean(row || over && find(over)));
  }

  function onMove(event) {
    if (event.pointerType === 'touch') return;
    mouse = {x: event.clientX, y: event.clientY, target: event.target, inside: page()?.querySelector('.workspace-pages__content')?.contains(event.target) || container.contains(event.target)};
    frame ||= win.requestAnimationFrame(hover);
  }

  /** The top and the bottom of the line alone, without what is inside it. */
  function band(row) {
    const box = domOf(row).getBoundingClientRect();
    if (!holds(row.node)) return box;
    const words = view.nodeDOM(startOf(row) - 1).getBoundingClientRect();
    return {top: Math.min(box.top, words.top), bottom: words.bottom, height: words.bottom - box.top};
  }

  function start(event) {
    const row = find(drag.id), all = rows(), index = all.indexOf(row);
    if (!row) return stop();
    drag.on = true;
    drag.own = new Set(all.slice(index, endOf(all, index)).map(({id}) => id));
    ways.menu.close(false);
    pick(row);
    page()?.classList.add('is-dragging-block');
    // The copy that follows the mouse wears the styles of the text.
    const ghost = drag.ghost = el('ws-ghost workspace-pages__editor'), inner = el('tiptap'), dom = domOf(row);
    ghost.setAttribute('aria-hidden', 'true');
    const parent = dom.parentElement.closest('ul, ol'), copy = dom.cloneNode(true);
    for (const node of [copy, ...copy.querySelectorAll('*')]) for (const name of ['id', 'data-block-id', 'contenteditable']) node.removeAttribute(name);
    copy.classList.remove('ProseMirror-selectednode');
    if (row.list && parent) {
      const list = parent.cloneNode(false);
      list.append(copy);
      inner.append(list);
    } else inner.append(copy);
    ghost.style.width = Math.min(704, dom.offsetWidth) + 'px';
    ghost.append(inner);
    page()?.append(ghost);
    drag.scroller = container.closest('.workspace-pages__content');
    for (let node = container; node && node !== doc.body; node = node.parentElement) {
      if (/auto|scroll/.test(win.getComputedStyle(node).overflowY) && node.scrollHeight > node.clientHeight) {drag.scroller = node; break;}
    }
    drag.timer = win.setInterval(scroll, 16);
    aim(event.clientX, event.clientY);
  }

  function scroll() {
    const whole = !drag.scroller || win.getComputedStyle(drag.scroller).overflowY === 'visible';
    const box = whole ? {top: 0, bottom: win.innerHeight} : drag.scroller.getBoundingClientRect();
    const by = drag.y < box.top + 48 ? -10 : drag.y > box.bottom - 64 ? 10 : 0;
    if (!by) return;
    (whole ? doc.scrollingElement : drag.scroller).scrollTop += by;
    aim(drag.x, drag.y);
  }

  function aim(x, y) {
    Object.assign(drag, {x, y, to: null, page: null});
    drag.ghost.style.transform = `translate(${x + 12}px, ${y - 8}px)`;
    for (const node of page()?.querySelectorAll('.is-drop-target') || []) node.classList.remove('is-drop-target');
    const place = doc.elementFromPoint(x, y)?.closest?.('.workspace-pages__tree-row');
    if (place) {
      const id = place.querySelector('[data-workspace-page]')?.dataset.workspacePage;
      drag.page = ways.targets?.().find(item => item.id === id) || null;
      place.classList.toggle('is-drop-target', Boolean(drag.page));
      line.hidden = true;
      return;
    }
    const all = rows(), box = container.getBoundingClientRect(), side = sideAt(x, y, all);
    if (side) {
      drag.to = {beside: side.id};
      line.hidden = false;
      line.classList.add('is-side');
      Object.assign(line.style, {top: side.box.top - box.top + 'px', left: side.box.right - box.left + 6 + 'px', width: '4px', height: side.box.height + 'px'});
      return;
    }
    line.classList.remove('is-side');
    line.style.height = '';
    // Inside a column only its lines count. From outside, the columns are one thing, to go above or below.
    const column = columnAt(x, y), frame = column && all.find(({id}) => id === column.dataset.blockId), first = frame ? all.indexOf(frame) : -1;
    const region = frame ? all.slice(first + 1, endOf(all, first)) : all.filter((row, i) => !row.level || columnOf(all, i) < 0 && !row.frame);
    const shown = region.filter(row => !drag.own.has(row.id) && (row.frame || isShown(row))), bands = shown.map(band);
    if (!shown.length) return void (line.hidden = true);
    const found = bands.findIndex(({top, bottom}) => y < (top + bottom) / 2), at = found < 0 ? shown.length : found;
    const above = shown[at - 1], below = shown[at], closed = above && isClosed(above);
    const most = above ? above.level + (holds(above.node) && !closed ? 1 : 0) : 0, floor = frame ? 2 : 0;
    const least = Math.max(floor, below ? Math.min(below.level, most) : 0), base = (column || view.dom).getBoundingClientRect();
    const level = Math.max(least, Math.min(Math.max(most, floor), floor + Math.floor((x - base.left - 8) / step)));
    // Below a closed list means below all that it keeps.
    drag.to = {after: !above ? frame?.id ?? null : closed || above.frame ? all[endOf(all, all.indexOf(above)) - 1].id : above.id, level};
    line.hidden = false;
    line.style.top = (above ? bands[at - 1].bottom : bands[at].top) - box.top - 2 + 'px';
    line.style.left = base.left - box.left + 8 + (level - floor) * step + 'px';
    line.style.width = base.width - 16 - (level - floor) * step + 'px';
  }

  /** The right edge of a block of the page, or of a column, where one more column fits. */
  function sideAt(x, y, all) {
    const page = view.dom.getBoundingClientRect(), index = all.findIndex(({id}) => id === drag.id), column = columnAt(x, y);
    if (narrow?.matches) return null;
    const node = column || [...view.dom.children].find(child => {
      const box = child.getBoundingClientRect();
      return y >= box.top && y <= box.bottom;
    });
    const box = node?.getBoundingClientRect();
    if (!box || x < box.right - 28 || !column && x > page.right + 64) return null;
    let id = node.dataset.blockId;
    if (column) id = all[all.findIndex(row => row.id === id) + 1]?.id;
    // A list is not a line: its item is.
    else if (!all.some(row => row.id === id)) id = rowNear(x, y)?.id;
    return id && changes.beside(all, index, id, limits) ? {id, box} : null;
  }

  function stop() {
    if (!drag) return null;
    const ended = drag;
    drag = null;
    win.clearInterval(ended.timer);
    ended.ghost?.remove();
    line.hidden = true;
    line.classList.remove('is-side');
    line.style.height = '';
    page()?.classList.remove('is-dragging-block');
    for (const node of page()?.querySelectorAll('.is-drop-target') || []) node.classList.remove('is-drop-target');
    if (grip.hasPointerCapture?.(ended.pointer)) grip.releasePointerCapture(ended.pointer);
    return ended;
  }

  grip.addEventListener('pointerdown', event => {
    if (event.button || !editor.isEditable || !target()) return;
    drag = {id: target().id, x: event.clientX, y: event.clientY, pointer: event.pointerId, on: false};
    grip.setPointerCapture?.(event.pointerId);
  });
  grip.addEventListener('pointermove', event => {
    if (!drag || drag.pointer !== event.pointerId) return;
    if (drag.on) aim(event.clientX, event.clientY);
    else if (Math.hypot(event.clientX - drag.x, event.clientY - drag.y) >= farEnough) start(event);
  });
  let dropped = false;
  grip.addEventListener('pointerup', event => {
    if (drag?.pointer !== event.pointerId) return;
    const {on, id, to, page: other} = stop(), row = find(id);
    dropped = on;
    win.setTimeout(() => {dropped = false;});
    if (!on || !row) return;
    if (other) send(row, other);
    else if (to?.beside) change('beside', row, to.beside, limits);
    else if (to) change('move', row, to);
    view.focus();
  });
  grip.addEventListener('pointercancel', stop);
  grip.addEventListener('click', () => {
    if (!dropped && target()) openMenu(target(), grip);
  });
  plus.addEventListener('click', () => {
    const row = target();
    if (row && editor.isEditable) ways.menu.open(plus, {label: 'Tipos de bloco', find: 'Buscar bloco…', width: 324, items: offers(row.id)});
  });
  // By keyboard, the controls speak of the line that has the cursor.
  gutter.addEventListener('focusin', event => {
    const row = event.target.matches(':focus-visible') && !ways.menu.isOpen && current();
    if (row) place(row);
  });

  function keydown(event) {
    if (event.key === 'Escape' && drag?.on) {
      event.preventDefault();
      event.stopPropagation();
      stop();
    } else if (view.dom.contains(event.target) && event.key.length === 1) show(false);
  }
  const outside = () => {
    mouse = null;
    if (!drag && !ways.menu.isOpen) show(false);
  };
  doc.addEventListener('pointermove', onMove);
  doc.addEventListener('keydown', keydown, true);
  doc.documentElement.addEventListener('pointerleave', outside);
  const follow = () => {
    if (over && !find(over)) over = null;
    if (narrow?.matches) over = current()?.id ?? over;
    if (!over || editor.isEmpty) {
      const row = current() || rows()[0];
      if (row) place(row);
    } else if (gutter.classList.contains('is-visible') && !drag) place(find(over));
  };
  editor.on('transaction', follow);
  // On a phone the controls stay above the keyboard, which covers the foot of the page without resizing it.
  const screen = win.visualViewport;
  const lift = () => gutter.style.setProperty('--ws-keyboard', screen && narrow?.matches ? Math.max(0, win.innerHeight - screen.height - screen.offsetTop) + 8 + 'px' : '0px');
  for (const name of ['resize', 'scroll']) screen?.addEventListener(name, lift);
  const refresh = () => {
    gutter.hidden = !editor.isEditable;
    if (!editor.isEditable) stop();
    follow();
  };
  refresh();
  return {
    refresh,
    destroy() {
      dead = true;
      stop();
      win.cancelAnimationFrame(frame);
      editor.off('transaction', follow);
      for (const name of ['resize', 'scroll']) screen?.removeEventListener(name, lift);
      doc.removeEventListener('pointermove', onMove);
      doc.removeEventListener('keydown', keydown, true);
      doc.documentElement.removeEventListener('pointerleave', outside);
      gutter.remove();
      line.remove();
    },
  };
}
