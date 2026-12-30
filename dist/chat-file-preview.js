import {escapeHTML as esc, icon} from './ui.js';
import {describeFile, gridMarkup, readCSV, readWord, readWorkbook} from './office-files.js';
import {expandIcon, expandLabel, grip} from './side-panel.js';

const MAX_TEXT_BYTES = 1024 * 1024;
const DOWNLOAD = '<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 4v11m-4.5-4 4.5 4.5 4.5-4.5M5 19.5h14"/></svg>';
const CHANGE = '<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14.5 5.5l4 4L8 20H4v-4L14.5 5.5Z"/></svg>';
const BACK = '<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m14 5-7 7 7 7"/></svg>';
const notes = list => list.map(text => `<p class="fv-note">${esc(text)}</p>`).join('');

/** The files of one conversation, opened beside it. Only attachments already listed in it can be asked for.
 *  A channel is a `stage` of its own: the file stands over the topic, wide or not like it, and goes back to it. */
export function createChatFilePreview(host, {onAction, context, attachments, renderText, renderControls = () => '', onOpen = () => {}, onAsk = null, canAsk = () => false, stage = null, origin = () => null, onSwitch = () => {}}) {
 let pane = null, file = null, focused = false, loadedContext = '', generation = 0, dead = false;
 let invoker = null, bodyText = '', view = null;
 const sources = new WeakMap();
 const files = (identifier = file?.id) => attachments(identifier).filter(item => item?.id && describeFile(item).kind !== 'audio');
 const put = (selector, html) => {const part = pane.querySelector(selector); if (sources.get(part) !== html) {part.innerHTML = html; sources.set(part, html); return true;} return false;};
 const release = () => {view?.destroy?.(); view = null; bodyText = '';};
 function close(restoreFocus = false) {
  generation++; file = null; focused = false; release();
  pane?.remove(); pane = null;
  (stage ? stage.hub : host.querySelector('.oa-hub'))?.classList.remove('has-file-document', 'is-file-focused');
  marks(); stage?.onClose();
  if (restoreFocus) (invoker?.isConnected ? invoker : host.querySelector(`[data-media-preview="${CSS.escape(invoker?.dataset.mediaPreview || '')}"]`) || host.querySelector('[data-files-open]') || host.querySelector('[name="work-prompt"]'))?.focus({preventScroll: true});
 }
 /** Which card is open, and whether the conversation has files at all, is said after every repaint. */
 function marks() {
  for (const card of host.querySelectorAll('[data-media-preview]')) card.setAttribute('aria-pressed', String(!!file && card.dataset.mediaPreview === file.id));
  for (const button of host.querySelectorAll('[data-files-open]')) {button.hidden = !file && !files().length; button.setAttribute('aria-expanded', String(!!file));}
 }
 function tabs() {
  const list = files(), seen = new Map();
  if (list.length < 2) return '';
  return list.map(item => {
   const {name} = describeFile(item), count = (seen.get(name) || 0) + 1, open = item.id === file.id; seen.set(name, count);
   return `<button type="button" role="tab" data-file-tab="${esc(item.id)}" aria-selected="${open}" tabindex="${open ? 0 : -1}">${esc(name)}${count > 1 ? ` (${count})` : ''}</button>`;
  }).join('');
 }
 function sync() {
  if (dead) return;
  if (file && loadedContext !== context()) close();
  marks();
  if (!file) return;
  const hub = stage ? stage.hub : host.querySelector('.oa-hub'), paged = !!stage || !!hub?.classList.contains('oa-page');
  // In the page the file stands beside the whole conversation; in the Office it shares the space below its header.
  const container = stage ? hub : host.querySelector(paged ? '.oa-workspace' : '.oa-conversation-work');
  if (!container || !hub) return;
  const about = describeFile(file), wide = stage ? stage.wide() : focused, before = origin(), from = before ? {icon: BACK, always: true, label: before.label} : stage?.from();
  if (!pane) {
   pane = document.createElement('section'); pane.className = stage ? 'oa-file-document ch-thread' : 'oa-file-document'; pane.setAttribute('aria-label', 'Arquivos desta conversa');
   pane.innerHTML = `${paged ? grip : ''}<header class="oa-file-head"></header><div class="oa-file-tabs" role="tablist" aria-label="Arquivos desta conversa"></div><div class="oa-file-body" tabindex="0" role="region"></div><footer class="oa-file-foot"><span class="oa-file-run"></span><button type="button" class="oa-file-ask" data-file-action="ask">${CHANGE}Pedir mudança</button><button type="button" class="oa-file-ask" data-file-action="copy">${icon('copy')}<span>Copiar texto</span></button></footer>`;
  }
  hub.classList.add('has-file-document'); hub.classList.toggle('is-file-focused', wide);
  const held = pane.contains(document.activeElement) ? document.activeElement.dataset : null;
  const drawn = [
   put('.oa-file-head', `${from ? `<button type="button" class="cv-icon ${from.always ? '' : 'ch-back'}" data-file-action="back" aria-label="${from.label}" title="${from.label}">${from.icon}</button>` : ''}<div><h2>${esc(about.name)}</h2><p>${esc(about.detail)}</p></div><button type="button" class="cv-icon" data-media-open="${esc(file.id)}" data-media-type="file" data-media-name="${esc(about.name)}" aria-label="Baixar arquivo" title="Baixar arquivo">${DOWNLOAD}</button><button type="button" class="cv-icon oa-file-expand" data-file-action="focus" aria-pressed="${wide}" aria-label="${expandLabel(wide, stage?.name)}" title="${expandLabel(wide, stage?.name)}">${expandIcon(wide)}</button><button type="button" class="cv-icon${stage ? ' ch-close' : ''}" data-file-action="close" aria-label="Fechar arquivo" title="Fechar arquivo">${icon('close')}</button>`),
   put('.oa-file-tabs', tabs())
  ].some(Boolean);
  if (drawn && held && !pane.contains(document.activeElement)) (held.fileTab ? pane.querySelector('[role="tab"][aria-selected="true"]') : held.mediaOpen ? pane.querySelector('.oa-file-head [data-media-open]') : pane.querySelector(`[data-file-action="${held.fileAction}"]`))?.focus({preventScroll: true});
  pane.querySelector('.oa-file-tabs').hidden = files().length < 2;
  put('.oa-file-run', renderControls());
  pane.querySelector('[data-file-action="ask"]').hidden = !onAsk || !canAsk();
  pane.querySelector('[data-file-action="copy"]').hidden = !bodyText;
  pane.querySelector('.oa-file-foot').hidden = ![...pane.querySelector('.oa-file-foot').children].some(item => item.matches('button') ? !item.hidden : item.childElementCount);
  if (pane.parentElement !== container) container.append(pane);
 }
 const say = (body, text) => {body.innerHTML = `<p class="oa-file-notice" role="status">${esc(text)}</p>`;};
 /** Draws one kind of file into the reading area. Returns what has to be let go when it leaves. */
 async function show(body, blob, about, current) {
  if (about.kind === 'image') {
   const url = URL.createObjectURL(blob);
   body.innerHTML = `<img src="${esc(url)}" alt="${esc(about.name)}">`;
   return {destroy: () => URL.revokeObjectURL(url)};
  }
  if (about.kind === 'pdf') {const {showPDF} = await import('./pdf-view.js'); return current() ? showPDF(body, await blob.arrayBuffer(), current) : null;}
  if (about.kind === 'word') {
   const {html, notes: more, free} = await readWord(await blob.arrayBuffer());
   if (current()) body.innerHTML = `<article class="fv-paper">${html || '<p>Este documento não tem texto.</p>'}</article>${notes(['Leitura simplificada. Margens e páginas aparecem no arquivo baixado.', ...more])}`;
   return {destroy: free};
  }
  if (about.kind === 'sheet') {
   const sheets = await readWorkbook(await blob.arrayBuffer());
   if (!current()) return null;
   let turn = 0;
   body.innerHTML = `<div class="fv-sheets" role="group" aria-label="Abas da planilha" ${sheets.length < 2 ? 'hidden' : ''}>${sheets.map((sheet, index) => `<button type="button" data-file-sheet="${index}">${esc(sheet.name)}</button>`).join('')}</div><div class="fv-sheet"></div>`;
   const pick = async index => {
    const mine = ++turn, place = body.querySelector('.fv-sheet');
    for (const button of body.querySelectorAll('[data-file-sheet]')) button.setAttribute('aria-pressed', String(Number(button.dataset.fileSheet) === index));
    try {const {rows, notes: more} = await sheets[index].load(); if (current() && mine === turn) place.innerHTML = gridMarkup(rows, sheets[index].name) + notes(more);}
    catch {if (current() && mine === turn) say(place, 'Não deu para ler esta aba. Baixe para abrir no seu computador.');}
   };
   await pick(0);
   return {pick};
  }
  if (about.kind === 'slides') throw Error('Apresentações ainda não abrem aqui. Baixe para ver no seu computador.');
  if (!['csv', 'text'].includes(about.kind)) throw Error('Este tipo de arquivo não abre aqui. Baixe para ver no seu computador.');
  if (blob.size > MAX_TEXT_BYTES) throw Error('Este texto é longo demais para abrir aqui. Baixe para ler inteiro.');
  const text = await blob.text();
  if (!current()) return null;
  bodyText = text;
  if (about.kind === 'csv') {const {rows, notes: more} = readCSV(text); body.innerHTML = gridMarkup(rows, about.name) + notes(more);}
  else body.innerHTML = /\.md$/i.test(about.name) && renderText ? `<article class="fv-text cv-said">${renderText(text)}</article>` : `<pre class="oa-file-text">${esc(text)}</pre>`;
  return null;
 }
 async function open(identifier, button = null) {
  // Another card touched with a file already open: the new one did not come from where the first did.
  if (file && button) onSwitch();
  const selected = files(identifier).find(item => item.id === identifier);
  if (!selected || !onAction) return;
  const fresh = !file; release();
  file = selected; if (button) invoker = button; loadedContext = context();
  const ticket = ++generation, current = () => !dead && generation === ticket && context() === loadedContext;
  if (fresh) onOpen();
  sync();
  const body = pane?.querySelector('.oa-file-body'); if (!body) return;
  body.setAttribute('aria-label', `Conteúdo de ${describeFile(file).name}`); body.scrollTop = 0; say(body, 'Abrindo arquivo…');
  if (fresh) {pane.classList.add('is-opening'); pane.querySelector('[data-file-action="close"]').focus({preventScroll: true});}
  pane.querySelector('[role="tab"][aria-selected="true"]')?.scrollIntoView?.({block: 'nearest', inline: 'nearest'});
  try {
   const blob = await onAction('media', {attachment_id: identifier});
   if (!current()) return;
   if (!(blob instanceof Blob)) throw Error('O arquivo não está disponível.');
   const made = await show(body, blob, describeFile(file), current);
   if (current()) view = made; else made?.destroy?.();
  } catch (error) {if (current()) say(body, error?.message || 'Não foi possível abrir o arquivo.');}
  if (current()) sync();
 }
 function expand() {if (stage) stage.widen(!stage.wide()); else {focused = !focused; sync();}}
 const click = event => {
  const preview = event.target.closest('[data-media-preview]');
  if (preview) {if (file?.id === preview.dataset.mediaPreview) close(); else void open(preview.dataset.mediaPreview, preview); return;}
  const all = event.target.closest('[data-files-open]');
  if (all) {if (file) close(true); else void open(files().at(-1)?.id, all); return;}
  if (!pane?.contains(event.target)) return;
  const tab = event.target.closest('[data-file-tab]'), sheet = event.target.closest('[data-file-sheet]'), button = event.target.closest('[data-file-action]');
  if (tab && tab.dataset.fileTab !== file.id) {void open(tab.dataset.fileTab); return;}
  if (sheet) {void view?.pick?.(Number(sheet.dataset.fileSheet)); return;}
  if (!button) return;
  if (button.dataset.fileAction === 'back') {const before = origin(); close(!before); before?.back();}
  if (button.dataset.fileAction === 'close') {close(true); stage?.leave();}
  if (button.dataset.fileAction === 'focus') expand();
  if (button.dataset.fileAction === 'ask') {
   const {name} = describeFile(file);
   if (stage) {const {id} = file; close(); onAsk(name, id); return;}
   // The message is written in the conversation, so it has to be in sight: where the file covers it, the file closes.
   focused = false; sync();
   if (!host.querySelector('[name="work-prompt"]')?.getClientRects().length) close();
   onAsk(name);
  }
  if (button.dataset.fileAction === 'copy') {
   const label = button.querySelector('span');
   Promise.resolve().then(() => navigator.clipboard.writeText(bodyText)).then(() => {label.textContent = 'Copiado'; setTimeout(() => {label.textContent = 'Copiar texto';}, 1500);})
    .catch(() => {label.textContent = 'Selecione o texto para copiar';});
  }
 };
 const keydown = event => {
  if (!file || event.target.closest?.('.cwa-form')) return;
  if (event.key === 'Escape' && !host.querySelector('.oa-pick-panel, .ch-menu')) {event.preventDefault(); event.stopPropagation(); if (stage ? stage.wide() : focused) expand(); else close(true); return;}
  const tab = event.target.closest?.('[data-file-tab]'), list = tab && [...pane.querySelectorAll('[data-file-tab]')], to = tab && {ArrowRight: list.indexOf(tab) + 1, ArrowLeft: list.indexOf(tab) - 1, Home: 0, End: list.length - 1}[event.key];
  if (to === undefined || to === null) return;
  event.preventDefault(); void open(list.at(to % list.length).dataset.fileTab);
 };
 host.addEventListener('click', click); host.addEventListener('keydown', keydown, true);
 return {sync, close, isOpen: () => !!file, current: () => file?.id || '', destroy() {dead = true; close(); host.removeEventListener('click', click); host.removeEventListener('keydown', keydown, true);}};
}
