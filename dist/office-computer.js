import {icon} from './ui.js';

const REFRESH_MS = 3000;

// A new viewer owns one read at a time. Closing it discards the last frame too.
export function openOfficeComputer(host, origin, readFrame) {
  const doc = host.ownerDocument;
  const dialog = doc.createElement('dialog');
  dialog.className = 'ol-computer';
  dialog.setAttribute('aria-labelledby', 'ol-computer-title');
  dialog.innerHTML = `<header><div><h2 id="ol-computer-title">Computador do Steve</h2>
    <p>Somente leitura</p></div><button type="button" autofocus aria-label="Fechar computador">${icon('close')}</button></header>
    <div class="ol-computer-screen"><img alt="Tela do ambiente gráfico do Steve" draggable="false" hidden>
    <div class="ol-computer-state"><p role="status"></p><button type="button" hidden>Tentar novamente</button></div></div>
    <footer><span>Última imagem</span> <time>—</time></footer>`;
  host.append(dialog);
  const image = dialog.querySelector('img');
  const status = dialog.querySelector('[role=status]');
  const retry = dialog.querySelector('.ol-computer-state button');
  const time = dialog.querySelector('time');
  let timer, pending, frameURL, closed = false;

  function clearImage() {
    image.hidden = true;
    image.removeAttribute('src');
    if (frameURL) URL.revokeObjectURL(frameURL);
    frameURL = null;
    time.removeAttribute('datetime');
    time.textContent = '—';
  }
  function pause() {
    clearTimeout(timer);
    pending?.abort();
    pending = null;
    clearImage();
  }
  async function refresh() {
    if (closed || doc.hidden || pending) return;
    clearTimeout(timer);
    retry.hidden = true;
    if (!frameURL) status.textContent = 'Conectando à tela do Steve…';
    const controller = new AbortController();
    pending = controller;
    const timeout = setTimeout(() => controller.abort(), 12000);
    let nextFrame;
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
      timer = setTimeout(refresh, REFRESH_MS);
    } catch (error) {
      if (pending !== controller) return;
      clearImage();
      status.textContent = controller.signal.aborted ? 'A tela demorou para responder.' :
        error instanceof TypeError ? 'A conexão com o computador foi interrompida.' : error.message || 'A tela está indisponível.';
      retry.hidden = false;
    } finally {
      clearTimeout(timeout);
      if (nextFrame) URL.revokeObjectURL(nextFrame);
      if (pending === controller) pending = null;
    }
  }
  function visibility() {
    if (doc.hidden) pause();
    else void refresh();
  }
  function close() {
    if (closed) return;
    closed = true;
    pause();
    doc.removeEventListener('visibilitychange', visibility);
    if (dialog.open) dialog.close();
    dialog.remove();
    if (origin?.isConnected) origin.focus({preventScroll:true});
  }
  // Escape closes a native dialog asynchronously. Cancel the transport immediately.
  dialog.addEventListener('cancel', event => { event.preventDefault(); close(); });
  retry.onclick = refresh;
  dialog.querySelector('header button').onclick = close;
  dialog.addEventListener('close', close, {once:true});
  doc.addEventListener('visibilitychange', visibility);
  dialog.showModal();
  void refresh();
  return {close, isOpen: () => !closed};
}
