import {escapeHTML as esc, icon} from './ui.js';

const MAX_TEXT_BYTES = 1024 * 1024;
const MAX_IMAGE_BYTES = 20 * 1024 * 1024;
const imageType = value => /^image\/(png|jpeg|gif|webp)$/.test(value);

/** Views only attachment IDs already present in this conversation. Downloads keep using Office authorization. */
export function createChatFilePreview(host, {onAction, context, attachments, renderText, renderControls = () => '', onOpen = () => {}}) {
 let pane = null, file = null, focused = false, loadedContext = '', generation = 0, dead = false;
 let invoker = null, imageURL = '', bodyText = '', message = '', pending = false;
 const disposeURL = () => {if (imageURL) URL.revokeObjectURL(imageURL); imageURL = '';};
 function close(restoreFocus = false) {
  generation++; file = null; focused = false; pending = false; bodyText = ''; message = ''; disposeURL();
  pane?.remove(); pane = null;
  const hub = host.querySelector('.oa-hub');
  hub?.classList.remove('has-file-document', 'is-file-focused');
  if (restoreFocus) (invoker?.isConnected ? invoker : host.querySelector('[name="work-prompt"]'))?.focus({preventScroll: true});
 }
 function sync() {
  if (dead) return;
  if (file && loadedContext !== context()) close();
  if (!file) return;
  const container = host.querySelector('.oa-conversation-work'), hub = host.querySelector('.oa-hub');
  if (!container || !hub) return;
  if (!pane) {pane = document.createElement('section'); pane.className = 'oa-file-document'; pane.setAttribute('aria-label', 'Prévia do arquivo');}
  hub.classList.add('has-file-document'); hub.classList.toggle('is-file-focused', focused);
  const name = String(file.name || file.filename || 'Arquivo');
  const markup = `<header class="oa-document-bar"><span>${icon('document')}<strong>${esc(name)}</strong></span><div><button type="button" data-file-action="focus" aria-pressed="false" aria-label="Focar arquivo" title="Focar arquivo">${icon('external')}</button><button type="button" data-file-action="close" aria-label="Fechar prévia" title="Fechar prévia">${icon('close')}</button></div></header><div class="oa-file-body" tabindex="0" role="region" aria-label="Conteúdo de ${esc(name)}">${pending ? '<p class="oa-file-notice" role="status">Abrindo arquivo…</p>' : message ? `<p class="oa-file-notice" role="status">${esc(message)}</p>` : imageURL ? `<img src="${esc(imageURL)}" alt="${esc(name)}">` : `<article class="oa-document-paper"><h3>${esc(name)}</h3>${/\.md$/i.test(name) && renderText ? renderText(bodyText) : `<pre class="oa-file-text">${esc(bodyText)}</pre>`}</article>`}</div><footer class="oa-document-footer"><span>Arquivo desta conversa</span><div><span class="oa-file-run"></span>${!pending && !message && !imageURL ? '<button type="button" data-file-action="copy">Copiar</button>' : ''}<button type="button" data-media-open="${esc(file.id)}" data-media-type="file" data-media-name="${esc(name)}">Baixar arquivo</button></div></footer>`;
  // Polling must not replace an open image, reset document scroll or move focus.
  if (pane._source !== markup) {
   const scroll = pane.querySelector('.oa-file-body')?.scrollTop || 0;
   const active = pane.contains(document.activeElement) ? document.activeElement.dataset.fileAction : null;
   pane.innerHTML = markup; pane._source = markup;
   pane.querySelector('.oa-file-body').scrollTop = scroll;
   if (active) pane.querySelector(`[data-file-action="${active}"]`)?.focus({preventScroll: true});
  }
  const runSlot = pane.querySelector('.oa-file-run'), controls = renderControls();
  if (runSlot._source !== controls) {runSlot.innerHTML = controls; runSlot._source = controls;}
  const focusButton = pane.querySelector('[data-file-action="focus"]');
  focusButton.setAttribute('aria-pressed', String(focused));
  focusButton.setAttribute('aria-label', focused ? 'Voltar à conversa' : 'Focar arquivo');
  focusButton.title = focused ? 'Voltar à conversa' : 'Focar arquivo';
  if (pane.parentElement !== container) container.append(pane);
 }
 async function open(identifier, button) {
  const selected = attachments().find(item => item && item.id === identifier);
  if (!selected || !onAction) return;
  close(); file = selected; invoker = button; loadedContext = context(); pending = true;
  const ticket = ++generation;
  onOpen(); sync(); pane?.querySelector('[data-file-action="close"]')?.focus({preventScroll: true});
  try {
   const blob = await onAction('media', {attachment_id: identifier});
   if (dead || generation !== ticket || context() !== loadedContext) return;
   if (!(blob instanceof Blob)) throw Error('O arquivo não está disponível.');
   const mime = String(file.mime_type || file.content_type || '').split(';')[0].toLowerCase();
   if (imageType(mime)) {
    if (blob.size > MAX_IMAGE_BYTES) throw Error('Esta imagem é grande demais para a prévia. Baixe o arquivo para abrir.');
    imageURL = URL.createObjectURL(blob);
   } else {
    if (!/^(text\/|application\/json$)/.test(mime) && !/\.(txt|md|csv|json)$/i.test(String(file.name || file.filename || ''))) throw Error('Baixe este formato de arquivo para abrir.');
    if (blob.size > MAX_TEXT_BYTES) throw Error('A prévia aceita textos de até 1 MiB. Baixe o arquivo completo para ler.');
    const content = await blob.text();
    if (dead || generation !== ticket || context() !== loadedContext) return;
    bodyText = content;
   }
  } catch (error) {
   if (dead || generation !== ticket || context() !== loadedContext) return;
   message = error?.message || 'Não foi possível abrir o arquivo.';
  }
  if (dead || generation !== ticket || context() !== loadedContext) return;
  pending = false; sync();
 }
 const click = event => {
  const preview = event.target.closest('[data-media-preview]');
  if (preview) {void open(preview.dataset.mediaPreview, preview); return;}
  const button = event.target.closest('[data-file-action]');
  if (!button || !pane?.contains(button)) return;
  if (button.dataset.fileAction === 'close') close(true);
  if (button.dataset.fileAction === 'focus') {focused = !focused; sync();}
  if (button.dataset.fileAction === 'copy') {
   Promise.resolve().then(() => navigator.clipboard.writeText(bodyText)).then(() => {
    if (button.isConnected) {button.textContent = 'Copiado'; setTimeout(() => {if (button.isConnected) button.textContent = 'Copiar';}, 1500);}
   }).catch(() => {if (button.isConnected) button.textContent = 'Selecione o texto para copiar';});
  }
 };
 const keydown = event => {if (event.key === 'Escape' && file) {event.preventDefault(); event.stopPropagation(); close(true);}};
 host.addEventListener('click', click); host.addEventListener('keydown', keydown, true);
 return {sync, close, isOpen: () => !!file, destroy() {dead = true; close(); host.removeEventListener('click', click); host.removeEventListener('keydown', keydown, true);}};
}
