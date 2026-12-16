import {icon} from './ui.js';

const VIEW_REFRESH_MS = 3000;
const CONTROL_REFRESH_MS = 500;
const INPUT_REFRESH_MS = 120;
const HEARTBEAT_MS = 5000;
const CONTROL_TIMEOUT_MS = 8000;
const MAX_INPUT_QUEUE = 256;
const MAX_INPUT_BATCH = 32;
const NAMED_KEYS = new Set([
  'Enter', 'Tab', 'Backspace', 'Delete', 'Escape', 'Home', 'End', 'PageUp', 'PageDown',
  'ArrowLeft', 'ArrowUp', 'ArrowRight', 'ArrowDown',
  ...Array.from({length:12}, (_,index) => 'F' + (index + 1)),
]);
const MODIFIERS = [['ctrlKey','Control'], ['altKey','Alt'], ['shiftKey','Shift'], ['metaKey','Meta']];
const isCharacter = key => [...key].length === 1 && (key === ' ' || !/[\p{C}\p{Z}]/u.test(key));

function screenPoint(image, clientX, clientY) {
  const rect = image.getBoundingClientRect();
  if (!image.naturalWidth || !image.naturalHeight || !rect.width || !rect.height) return null;
  // The displayed image is centered with object-fit: contain.
  const scale = Math.min(rect.width / image.naturalWidth, rect.height / image.naturalHeight);
  const width = image.naturalWidth * scale;
  const height = image.naturalHeight * scale;
  const x = (clientX - rect.left - (rect.width - width) / 2) / width;
  const y = (clientY - rect.top - (rect.height - height) / 2) / height;
  if (x < 0 || y < 0 || x > 1 || y > 1) return null;
  return {x:Math.round(x * 10000), y:Math.round(y * 10000)};
}

function keyInput(event) {
  const key = event.key;
  if (event.isComposing || (!NAMED_KEYS.has(key) && !isCharacter(key))) return null;
  const altGraph = event.getModifierState('AltGraph');
  const modifiers = MODIFIERS.filter(([property, name]) =>
    event[property] && !(altGraph && (name === 'Control' || name === 'Alt'))).map(([,name]) => name);
  return {type:'key', key, modifiers};
}

export function openOfficeComputer(host, origin, readFrame, {control, canControl = false, canBatch = false} = {}) {
  const doc = host.ownerDocument;
  const win = doc.defaultView;
  const dialog = doc.createElement('dialog');
  dialog.className = 'ol-computer';
  dialog.setAttribute('aria-labelledby', 'ol-computer-title');
  dialog.innerHTML = `<header>
    <div class="ol-computer-title"><h2 id="ol-computer-title">Computador do Steve</h2><p class="ol-computer-mode" role="status">Somente leitura</p></div>
    <button class="ol-computer-control" type="button" hidden disabled>Assumir controle</button>
    <button class="ol-computer-close" type="button" autofocus aria-label="Fechar computador">${icon('close')}</button>
    </header>
    <div class="ol-computer-screen" role="group" aria-label="Tela remota">
      <img alt="Tela do ambiente gráfico do Steve" draggable="false" hidden>
      <div class="ol-computer-state"><p role="status"></p><button type="button" hidden>Tentar novamente</button></div>
      <span class="ol-computer-feedback" aria-hidden="true"></span>
    </div>
    <footer>
      <div class="ol-computer-input" hidden>
        <textarea rows="1" aria-label="Digitar no computador do Steve" placeholder="Digitar na tela" autocomplete="off" autocapitalize="off" spellcheck="false"></textarea>
        <small id="ol-computer-key-hint">Use o teclado com a tela focada. Ctrl + Alt + Esc devolve o controle.</small>
        <p role="status"></p>
      </div>
      <span class="ol-computer-time">Última imagem <time>—</time></span>
    </footer>`;
  host.append(dialog);
  const image = dialog.querySelector('img');
  const screen = dialog.querySelector('.ol-computer-screen');
  const mode = dialog.querySelector('.ol-computer-mode');
  const toggle = dialog.querySelector('.ol-computer-control');
  const status = dialog.querySelector('.ol-computer-state p');
  const retry = dialog.querySelector('.ol-computer-state button');
  const input = dialog.querySelector('.ol-computer-input');
  const textInput = input.querySelector('textarea');
  const inputStatus = input.querySelector('p');
  const feedback = dialog.querySelector('.ol-computer-feedback');
  const time = dialog.querySelector('time');
  let timer, pending, frameURL, frameStarted = 0, nextRefresh = Infinity, closed = false, suspended = false;
  let active, acquiring, returning, pressed, lastWheel = 0, composing = false, pulse;
  const visible = () => !closed && !suspended && !doc.hidden && win.navigator.onLine !== false;

  function controlUI(message) {
    if (message !== undefined) mode.textContent = message;
    toggle.hidden = !canControl || !control;
    toggle.disabled = !!acquiring || !!returning || (!active && (!frameURL || !visible()));
    toggle.textContent = active ? 'Devolver ao Steve' : 'Assumir controle';
    dialog.classList.toggle('is-controlling', !!active);
    input.hidden = !active;
    if (active) {
      screen.tabIndex = 0;
      screen.setAttribute('aria-describedby', 'ol-computer-key-hint');
    } else {
      screen.removeAttribute('tabindex');
      screen.removeAttribute('aria-describedby');
    }
  }

  function release(controlId) {
    return control('release', {control_id:controlId}, {signal:AbortSignal.timeout(CONTROL_TIMEOUT_MS)});
  }

  function endControl(message, focus = false) {
    if (acquiring) acquiring.cancelled = true;
    const session = active;
    active = null;
    pressed = null;
    composing = false;
    textInput.value = '';
    inputStatus.textContent = '';
    pulse?.cancel();
    if (!session) {
      controlUI(message);
      return;
    }
    clearTimeout(session.heartbeat);
    session.controller.abort();
    session.queue.length = 0;
    nextRefresh = Infinity;
    returning = session;
    controlUI(message || 'Devolvendo ao Steve…');
    void release(session.id).then(result => {
      if (result?.ok !== true) throw Error();
      return true;
    }).catch(error => error?.code === 'computer_control_lost').then(released => {
      if (returning !== session) return;
      returning = null;
      if (closed) return;
      controlUI(released ? (message || 'Somente leitura') :
        'Controle local encerrado. A sessão expira em até 30 s.');
      if (focus && !toggle.hidden && !toggle.disabled) toggle.focus({preventScroll:true});
    });
    if (frameURL) scheduleRefresh(VIEW_REFRESH_MS);
  }

  function controlError(error) {
    if (error?.code === 'computer_control_lost') return 'O controle expirou ou mudou. Assuma novamente.';
    if (error?.code === 'computer_control_busy') return 'O computador já está sob controle humano.';
    if (error?.status === 401) return 'Sua sessão expirou. Entre novamente.';
    return 'A conexão de controle foi interrompida.';
  }

  function controlRequest(session, action, body) {
    return control(action, {control_id:session.id, ...body}, {
      signal:AbortSignal.any([session.controller.signal, AbortSignal.timeout(CONTROL_TIMEOUT_MS)]),
    });
  }

  function heartbeat(session) {
    session.heartbeat = setTimeout(async () => {
      if (active !== session) return;
      try {
        const result = await controlRequest(session, 'heartbeat');
        if (active !== session) return;
        if (!(result?.expires_in > 0)) {
          endControl('O controle expirou. Assuma novamente.');
          return;
        }
        heartbeat(session);
      } catch (error) {
        if (active === session) endControl(controlError(error));
      }
    }, HEARTBEAT_MS);
  }

  async function takeControl() {
    if (!control || !canControl || !visible() || !frameURL || acquiring || returning || active) return;
    const attempt = {cancelled:false};
    acquiring = attempt;
    controlUI('Assumindo controle…');
    try {
      const result = await control('acquire', {request_id:win.crypto.randomUUID()}, {
        signal:AbortSignal.timeout(CONTROL_TIMEOUT_MS),
      });
      if (!/^[\w-]{43}$/.test(result?.control_id || '')) throw Error();
      if (attempt.cancelled || !visible() || !canControl || !(result.expires_in > 0)) {
        // The viewer may close or become hidden before the server confirms the grant.
        await release(result.control_id).catch(() => {});
        if (!attempt.cancelled && visible()) controlUI('O controle expirou. Assuma novamente.');
        return;
      }
      active = {id:result.control_id, seq:0, queue:[], sending:false, controller:new AbortController()};
      lastWheel = 0;
      controlUI('Você está no controle');
      screen.focus({preventScroll:true});
      heartbeat(active);
      scheduleRefresh(0);
    } catch (error) {
      if (!attempt.cancelled && visible()) controlUI(controlError(error));
    } finally {
      if (acquiring === attempt) acquiring = null;
      if (!closed) controlUI();
    }
  }

  async function sendInputs(session) {
    session.sending = true;
    try {
      while (active === session && session.queue.length) {
        const events = session.queue.splice(0, canBatch ? MAX_INPUT_BATCH : 1);
        const event = events.length === 1 ? events[0] : {type:'batch', events};
        const result = await controlRequest(session, 'input', {seq:++session.seq, event});
        if (active !== session) return;
        if (result?.ok !== true) throw Error();
        scheduleRefresh(Math.max(0, INPUT_REFRESH_MS - (performance.now() - frameStarted)));
      }
      if (active === session) inputStatus.textContent = '';
    } catch (error) {
      if (active === session) endControl(controlError(error));
    } finally {
      session.sending = false;
    }
  }

  function send(...events) {
    const session = active;
    if (!session || !visible() || !frameURL || !events.length) return false;
    if (session.queue.length + events.length > MAX_INPUT_QUEUE) {
      inputStatus.textContent = 'Envie até 256 caracteres por vez ou aguarde a digitação atual.';
      return false;
    }
    session.queue.push(...events);
    if (!session.sending) void sendInputs(session);
    return true;
  }

  function clearImage() {
    image.hidden = true;
    image.removeAttribute('src');
    if (frameURL) URL.revokeObjectURL(frameURL);
    frameURL = null;
    time.removeAttribute('datetime');
    time.textContent = '—';
    controlUI();
  }

  function pause() {
    clearTimeout(timer);
    nextRefresh = Infinity;
    pending?.abort();
    pending = null;
    clearImage();
  }

  function scheduleRefresh(delay) {
    if (!visible()) return;
    nextRefresh = Math.min(nextRefresh, performance.now() + delay);
    if (pending) return;
    clearTimeout(timer);
    timer = setTimeout(refresh, Math.max(0, nextRefresh - performance.now()));
  }

  async function refresh() {
    if (!visible() || pending) return;
    clearTimeout(timer);
    nextRefresh = Infinity;
    retry.hidden = true;
    if (!frameURL) status.textContent = 'Conectando à tela do Steve…';
    const controller = new AbortController();
    pending = controller;
    frameStarted = performance.now();
    const timeout = setTimeout(() => controller.abort(), 12000);
    let nextFrame, succeeded = false;
    try {
      const blob = await readFrame(controller.signal);
      if (!['image/png', 'image/jpeg'].includes(blob.type) || !blob.size) throw Error('O computador enviou uma imagem inválida.');
      if (pending !== controller) return;
      controller.signal.throwIfAborted();
      // Decode off screen so each update replaces the previous frame without a flash.
      nextFrame = URL.createObjectURL(blob);
      const decoded = doc.createElement('img');
      decoded.src = nextFrame;
      await decoded.decode();
      if (pending !== controller) return;
      controller.signal.throwIfAborted();
      image.src = nextFrame;
      if (frameURL) URL.revokeObjectURL(frameURL);
      frameURL = nextFrame;
      nextFrame = null;
      image.hidden = false;
      status.textContent = '';
      const now = new Date();
      time.dateTime = now.toISOString();
      time.textContent = now.toLocaleTimeString('pt-BR');
      controlUI();
      succeeded = true;
    } catch (error) {
      if (pending !== controller) return;
      if (active || acquiring) endControl('Conexão com a tela perdida. Assuma novamente quando voltar.');
      clearImage();
      status.textContent = controller.signal.aborted ? 'A tela demorou para responder.' :
        error instanceof TypeError ? 'A conexão com o computador foi interrompida.' : error.message || 'A tela está indisponível.';
      retry.hidden = false;
    } finally {
      clearTimeout(timeout);
      if (nextFrame) URL.revokeObjectURL(nextFrame);
      if (pending === controller) {
        pending = null;
        if (succeeded) scheduleRefresh(active ? Math.max(0, CONTROL_REFRESH_MS - (performance.now() - frameStarted)) : VIEW_REFRESH_MS);
      }
    }
  }

  function onPointerDown(event) {
    if (!active || !event.isPrimary) return;
    const point = screenPoint(image, event.clientX, event.clientY);
    if (!point) return;
    event.preventDefault();
    screen.focus({preventScroll:true});
    pressed = {id:event.pointerId, x:event.clientX, y:event.clientY, point};
    screen.setPointerCapture?.(event.pointerId);
  }

  function onPointerUp(event) {
    if (pressed?.id !== event.pointerId) return;
    const start = pressed;
    pressed = null;
    const buttons = ['left','middle','right'];
    const point = screenPoint(image, event.clientX, event.clientY);
    const dy = event.clientY - start.y;
    if (event.pointerType === 'touch' && Math.abs(dy) > 18 && Math.abs(dy) > Math.abs(event.clientX - start.x)) {
      const scroll = {type:'scroll', ...start.point, direction:dy > 0 ? 'up' : 'down'};
      send(...Array.from({length:Math.min(8, Math.ceil(Math.abs(dy) / 35))}, () => scroll));
      return;
    }
    if (!point || !buttons[event.button] || Math.hypot(event.clientX - start.x, dy) > 7) return;
    if (!send({type:'click', ...point, button:buttons[event.button]})) return;
    const rect = screen.getBoundingClientRect();
    feedback.style.left = (event.clientX - rect.left) / rect.width * 100 + '%';
    feedback.style.top = (event.clientY - rect.top) / rect.height * 100 + '%';
    pulse?.cancel();
    pulse = feedback.animate?.([{opacity:.8, scale:'.55'}, {opacity:0, scale:'1.55'}],
      {duration:win.matchMedia?.('(prefers-reduced-motion: reduce)').matches ? 80 : 220});
  }

  function onWheel(event) {
    if (!active || event.ctrlKey || !event.deltaY) return;
    const point = screenPoint(image, event.clientX, event.clientY);
    if (!point) return;
    event.preventDefault();
    const now = Date.now();
    if (now - lastWheel < 75) return;
    lastWheel = now;
    send({type:'scroll', ...point, direction:event.deltaY > 0 ? 'down' : 'up'});
  }

  function maybeReturn(event) {
    if (!active || event.key !== 'Escape' || !event.ctrlKey || !event.altKey) return false;
    event.preventDefault();
    event.stopPropagation();
    endControl(undefined, true);
    return true;
  }

  function onScreenKey(event) {
    if (!active || maybeReturn(event)) return;
    const key = keyInput(event);
    if (!key) return;
    event.preventDefault();
    event.stopPropagation();
    send(key);
  }

  function sendText() {
    if (!active || composing || !textInput.value) return;
    const value = textInput.value.replace(/\r\n?/g, '\n');
    if (value.length > MAX_INPUT_QUEUE * 2) {
      inputStatus.textContent = 'Envie até 256 caracteres por vez.';
      textInput.value = '';
      return;
    }
    const events = Array.from(value).flatMap(ch => {
      const key = ch === '\n' ? 'Enter' : ch === '\t' ? 'Tab' : /\p{Zs}/u.test(ch) ? ' ' : ch;
      return NAMED_KEYS.has(key) || isCharacter(key) ? [{type:'key', key, modifiers:[]}] : [];
    });
    textInput.value = '';
    send(...events);
  }

  function onVisibility() {
    if (doc.hidden || suspended) {
      endControl('Somente leitura');
      pause();
    } else void refresh();
  }

  function onPageHide() {
    suspended = true;
    onVisibility();
  }

  function onPageShow() {
    suspended = false;
    onVisibility();
  }

  function onOffline() {
    if (active || acquiring) endControl('A conexão de controle foi interrompida.');
    pause();
    status.textContent = 'A conexão com o computador foi interrompida.';
    retry.hidden = false;
  }

  function close() {
    if (closed) return;
    closed = true;
    endControl();
    pause();
    doc.removeEventListener('visibilitychange', onVisibility);
    win.removeEventListener('pagehide', onPageHide);
    win.removeEventListener('pageshow', onPageShow);
    win.removeEventListener('offline', onOffline);
    win.removeEventListener('online', onVisibility);
    if (dialog.open) dialog.close();
    dialog.remove();
    if (origin?.isConnected) origin.focus({preventScroll:true});
  }

  // Escape closes viewing immediately. While focused on the remote screen it is a remote key.
  dialog.addEventListener('cancel', event => { event.preventDefault(); close(); });
  dialog.addEventListener('close', close, {once:true});
  dialog.addEventListener('keydown', maybeReturn);
  retry.onclick = refresh;
  toggle.onclick = () => active ? endControl(undefined, true) : void takeControl();
  dialog.querySelector('.ol-computer-close').onclick = close;
  screen.addEventListener('pointerdown', onPointerDown);
  screen.addEventListener('pointerup', onPointerUp);
  screen.addEventListener('pointercancel', () => { pressed = null; });
  screen.addEventListener('contextmenu', event => { if (active) event.preventDefault(); });
  screen.addEventListener('wheel', onWheel, {passive:false});
  screen.addEventListener('keydown', onScreenKey);
  textInput.addEventListener('compositionstart', () => { composing = true; });
  textInput.addEventListener('compositionend', () => { composing = false; sendText(); });
  textInput.addEventListener('input', sendText);
  textInput.addEventListener('keydown', event => {
    if (!active || maybeReturn(event) || composing || event.isComposing || event.key === 'Tab') return;
    const key = keyInput(event);
    if (!key || (!NAMED_KEYS.has(key.key) && !key.modifiers.some(modifier => modifier !== 'Shift'))) return;
    if ((event.ctrlKey || event.metaKey) && key.key.toLowerCase() === 'v') return;
    event.preventDefault();
    event.stopPropagation();
    send(key);
  });
  doc.addEventListener('visibilitychange', onVisibility);
  win.addEventListener('pagehide', onPageHide);
  win.addEventListener('pageshow', onPageShow);
  win.addEventListener('offline', onOffline);
  win.addEventListener('online', onVisibility);
  controlUI();
  dialog.showModal();
  void refresh();
  return {
    close,
    isOpen: () => !closed,
    setControlAvailable(value, batch = false) {
      canBatch = batch;
      if (value === canControl) return;
      canControl = value;
      if (!canControl) endControl('Somente leitura');
      else controlUI();
    },
  };
}
