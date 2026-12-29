/** Dragging with the mouse, or with a finger that waits a little. Something follows the hand, a line or a highlight shows where it will fall,
 *  and nothing changes until it is let go. Escape gives up.
 *  `grab(event)` gives {node, data} or null; `aim(data, x, y)` gives {data, line: {x, y, width, height}} or {data, over: node}, or null;
 *  `drop(data, target)` receives the data of both, and `done()` comes after any movement. `scroller(x, y)` is what runs by itself near its edges. */
export function createDrag(root, {grab, aim, drop, done = () => {}, shell = root, scroller = () => null}) {
  const doc = root.ownerDocument, win = doc.defaultView;
  let held = null, frame = 0;
  const line = doc.createElement('div');
  line.className = 'ws-drag-line';
  line.hidden = true;

  function show(target) {
    held.target?.over?.classList.remove('is-drop-target');
    held.target = target;
    target?.over?.classList.add('is-drop-target');
    line.hidden = !target?.line;
    if (target?.line) for (const [name, value] of Object.entries({left: target.line.x, top: target.line.y, width: target.line.width, height: target.line.height})) line.style[name] = value + 'px';
  }

  function begin() {
    const box = held.node.getBoundingClientRect(), ghost = doc.createElement('div');
    held.moving = true;
    held.shift = {x: held.x - box.left, y: held.y - box.top};
    ghost.className = 'ws-drag-ghost';
    ghost.style.width = box.width + 'px';
    const copy = held.node.cloneNode(true);
    copy.removeAttribute('id');
    copy.setAttribute('aria-hidden', 'true');
    ghost.append(copy);
    held.ghost = ghost;
    shell.append(line, ghost);
    shell.classList.add('is-dragging-block');
    held.node.classList.add('is-dragged');
    follow();
    frame = win.requestAnimationFrame(run);
  }

  function follow() {
    held.ghost.style.transform = `translate(${held.atX - held.shift.x}px, ${held.atY - held.shift.y}px)`;
    show(aim(held.data, held.atX, held.atY));
  }

  /** Near an edge of what scrolls, it goes on while the hand stays there. */
  function run() {
    if (!held?.moving) return;
    const area = scroller(held.atX, held.atY), box = area?.getBoundingClientRect(), edge = 44;
    if (box) {
      const pace = (at, start, end) => at < start + edge ? at - start - edge : at > end - edge ? at - end + edge : 0;
      const x = pace(held.atX, Math.max(0, box.left), Math.min(win.innerWidth, box.right)) / 4;
      const y = pace(held.atY, Math.max(0, box.top), Math.min(win.innerHeight, box.bottom)) / 4;
      const before = area.scrollLeft + area.scrollTop;
      if (x || y) area.scrollBy(x, y);
      if (area.scrollLeft + area.scrollTop !== before) follow();
    }
    frame = win.requestAnimationFrame(run);
  }

  function stop() {
    if (!held) return;
    win.clearTimeout(held.timer);
    win.cancelAnimationFrame(frame);
    const {moving} = held;
    if (moving) {
      show(null);
      held.ghost.remove();
      line.remove();
      shell.classList.remove('is-dragging-block');
      held.node.classList.remove('is-dragged');
    }
    held = null;
    for (const [name, listener] of Object.entries(listeners)) doc.removeEventListener(name, listener, true);
    if (moving) done();
  }

  const listeners = {
    pointermove(event) {
      if (event.pointerId !== held.pointerId) return;
      Object.assign(held, {atX: event.clientX, atY: event.clientY});
      if (held.moving) {
        event.preventDefault();
        follow();
      } else if (Math.hypot(held.atX - held.x, held.atY - held.y) > (held.touch ? 9 : 4)) {
        if (held.touch) stop();
        else begin();
      }
    },
    pointerup(event) {
      if (event.pointerId !== held.pointerId) return;
      const {moving, data, target} = held;
      stop();
      if (!moving) return;
      // The click that ends the movement opens nothing.
      const swallow = click => {click.preventDefault();click.stopPropagation();};
      doc.addEventListener('click', swallow, {capture: true, once: true});
      win.setTimeout(() => doc.removeEventListener('click', swallow, true));
      if (target) drop(data, target.data);
    },
    pointercancel: stop,
    keydown(event) {
      if (event.key !== 'Escape' || !held.moving) return;
      event.preventDefault();
      event.stopPropagation();
      stop();
    },
    touchmove(event) {if (held?.moving) event.preventDefault();},
    contextmenu(event) {if (held?.moving || held?.touch) event.preventDefault();},
  };

  function start(event) {
    if (event.button !== 0 || held || !event.isPrimary) return;
    const found = grab(event);
    if (!found) return;
    const touch = event.pointerType === 'touch';
    held = {...found, touch, pointerId: event.pointerId, x: event.clientX, y: event.clientY, atX: event.clientX, atY: event.clientY, moving: false,
      timer: touch ? win.setTimeout(begin, 380) : 0};
    for (const [name, listener] of Object.entries(listeners)) doc.addEventListener(name, listener, {capture: true, passive: false});
  }
  const still = event => {if (event.target.closest?.('a, img') && grab(event)) event.preventDefault();};
  root.addEventListener('pointerdown', start);
  root.addEventListener('dragstart', still);
  return {
    get active() {return Boolean(held?.moving);},
    destroy() {
      stop();
      root.removeEventListener('pointerdown', start);
      root.removeEventListener('dragstart', still);
    },
  };
}
