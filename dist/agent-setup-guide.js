import {escapeHTML as esc, icon} from './ui.js';
import {renderAgentPortrait,hydrateAgentPortraits} from './agent-portrait.js';
import {messageContentMarkup, USER_CONTEXT_MARKER} from './message-content.js';

const array = value => Array.isArray(value) ? value : [];
const text = (value, max) => typeof value === 'string' ? value.slice(0, max) : '';
const limits = {name: 120, role: 180, department: 120, soul: 12000};
const working = new Set(['pending', 'queued', 'running', 'working', 'in_progress', 'starting', 'submitted', 'waiting_approval', 'waiting_for_approval', 'awaiting_approval', 'stopping']);
const busy = conversation => working.has(conversation?.status) || array(conversation?.runs).some(run => working.has(run.status) || run.approval);
const uuid = () => globalThis.crypto.randomUUID();
const suggestions = [
  ['Organizar minha rotina', 'Quero um agente para organizar minha rotina. Me ajude a definir o que delegar.'],
  ['Cuidar do comercial', 'Quero um agente para ajudar no comercial. O que precisamos definir primeiro?'],
  ['Transformar uma ideia', 'Tenho uma ideia de agente. Me ajude a transformá-la em uma função clara.'],
];

/** A dedicated, explicitly started Office conversation. The caller owns API scope and draft saving.
 * request(action, payload, {signal}) supports create/get/message. Mounting never contacts the API.
 */
export function mountAgentSetupGuide(host, {request, steve = {}, primaryProfileId = '', onApply = () => {}, onClose = () => {}, readOnly = false, getDraft = () => ({})} = {}) {
  const doc = host.ownerDocument;
  const primaryId = text(primaryProfileId, 128) || 'default', agentName = text(steve.name, 100) || 'Agente principal';
  if (primaryProfileId && text(steve.id, 128) !== primaryId) throw new Error('O agente principal não foi confirmado para este espaço.');
  let disposed = false, visible = true, epoch = 0, timer = null, controller = null;
  let snapshot = null, conversation = null, conversationId = '', draft = '', pending = null;
  let sending = false, reading = false, problem = '', notice = '', localDraft = null, applied = '';
  const panel = doc.createElement('section');
  panel.className = 'agent-setup-guide';
  panel.setAttribute('aria-label', 'Criar agente com Steve');
  panel.innerHTML = `<header class="asg-header"><div class="asg-person"><span class="asg-portrait" aria-hidden="true">${renderAgentPortrait(steve.appearance)}</span><div><strong>Steve</strong><span>Seu parceiro de criação</span></div></div><button type="button" class="asg-icon-button" data-asg="close" aria-label="Fechar ajuda do Steve">${icon('close')}</button></header><div class="asg-context" aria-label="Rascunho em edição"></div><div class="asg-scroll"><div class="asg-thread" role="log" aria-label="Conversa de criação com Steve" aria-live="polite" aria-relevant="additions text" tabindex="0"></div><div class="asg-proposal"></div></div><div class="asg-feedback" role="status" aria-live="polite"></div><div class="asg-suggestions" aria-label="Ideias para começar"></div><form class="asg-compose"><label for="asg-message-${uuid()}">Conte sua ideia</label><textarea rows="3" maxlength="6000" placeholder="O que você quer delegar?" aria-label="Mensagem para Steve"></textarea><div class="asg-compose-actions"><small>Enter envia · Shift + Enter quebra a linha</small><button type="submit" class="asg-send" aria-label="Enviar mensagem para Steve">${icon('arrow')}Enviar</button></div></form><p class="asg-footnote">Steve sugere. Você revisa o rascunho antes de criar.</p>`;
  const field = panel.querySelector('textarea');
  field.id = panel.querySelector('label').htmlFor;
  host.append(panel);
  void hydrateAgentPortraits(panel);
  const allowed = () => !readOnly && snapshot?.read_only !== true && snapshot?.enabled !== false && snapshot?.capabilities?.chat !== false;
  const active = ticket => !disposed && visible && ticket === epoch;
  const currentDraft = () => localDraft || getDraft() || {};
  const draftFields = () => Object.fromEntries(Object.entries(limits).map(([key, maximum]) => [key, text(currentDraft()[key], key === 'soul' ? 1400 : maximum)]));
  function proposalFields() {
    const value = conversation?.agent_proposal;
    if (!value || typeof value !== 'object' || Array.isArray(value) || typeof value.name !== 'string' || !value.name.trim()) return null;
    if (Object.entries(limits).some(([key, maximum]) => typeof value[key] !== 'string' || value[key].length > maximum) || !value.role.trim()) return null;
    return Object.fromEntries(Object.keys(limits).map(key => [key, value[key]]));
  }
  function cancel() {
    epoch++;
    clearTimeout(timer); timer = null;
    controller?.abort(); controller = null;
    sending = false; reading = false;
  }
  async function call(action, payload) {
    const ownController = new AbortController();
    controller = ownController;
    const timeout = setTimeout(() => ownController.abort(), 20000);
    try { return await request(action, payload, {signal: ownController.signal}); }
    finally { clearTimeout(timeout); if (controller === ownController) controller = null; }
  }
  function merge(result, creating = false) {
    if (!result || typeof result !== 'object') throw new Error('invalid_snapshot');
    const returnedId = typeof result.conversation_id === 'string' ? result.conversation_id : '';
    if (creating && !returnedId) throw new Error('missing_conversation');
    if (returnedId && conversationId && returnedId !== conversationId) throw new Error('wrong_conversation');
    const selectedId = conversationId || returnedId;
    const records = array(result.conversations).concat(result.conversation && typeof result.conversation === 'object' ? [result.conversation] : []);
    const selected = records.find(item => item.id === selectedId);
    // Never borrow another thread, even if a list response contains a newer chat.
    if (!selected || selected.purpose !== 'agent_setup' || selected.kind !== 'chat' || JSON.stringify(selected.profile_ids) !== JSON.stringify([primaryId])) throw new Error('wrong_conversation');
    conversationId = selectedId;
    conversation = {...conversation, ...selected};
    snapshot = {...snapshot, ...result};
  }
  function failure(error, write = false) {
    if (error?.status === 403) snapshot = {...snapshot, read_only: true};
    problem = error?.status === 401 ? 'Sua sessão expirou. Entre novamente para continuar.'
      : error?.status === 403 ? 'Seu acesso permite apenas consultar esta conversa.'
      : write ? 'Não foi possível confirmar o envio. Tente novamente: o pedido não será duplicado.'
      : 'Não foi possível atualizar a conversa. Tente novamente.';
  }
  function updateCompose() {
    const disabled = !allowed() || sending || reading || busy(conversation);
    field.disabled = disabled;
    panel.querySelector('[type="submit"]').disabled = disabled || !draft.trim() || draft.length > 6000;
    panel.querySelectorAll('[data-suggestion]').forEach(button => {button.disabled = disabled;});
  }
  function drawContext() {
    const fields = draftFields();
    panel.querySelector('.asg-context').innerHTML = `<span>Com você neste rascunho</span><strong>${esc(fields.name || 'Novo agente')}</strong><small>${esc(fields.role || 'Função por definir')}${fields.department ? ' · ' + esc(fields.department) : ''}</small>`;
  }
  function workFeedback() {
    const runs = array(conversation?.runs), states = [conversation?.status, ...runs.map(run => run.status)];
    if (runs.some(run => run.approval) || states.some(status => ['waiting_approval', 'waiting_for_approval', 'awaiting_approval'].includes(status))) return 'Steve aguarda uma aprovação no Escritório.';
    if (states.includes('stopping')) return 'A interrupção de Steve está em andamento…';
    if (busy(conversation)) return 'Steve está preparando a resposta…';
    if (conversation?.status === 'failed') return 'Steve não conseguiu concluir a resposta. Você pode enviar uma nova mensagem.';
    if (['cancelled', 'interrupted'].includes(conversation?.status)) return 'A resposta foi interrompida. Você pode continuar a conversa.';
    return notice;
  }
  function draw() {
    if (disposed) return;
    panel.hidden = !visible;
    drawContext();
    const messages = array(conversation?.messages);
    const rendered = messages.map(message => `<article class="asg-message ${message.role === 'user' ? 'from-user' : 'from-steve'}"><strong>${message.role === 'user' ? 'Você' : 'Steve'}</strong>${message.role === 'user' ? messageContentMarkup(message.text) : `<p>${esc(text(message.text, 18000))}</p>`}</article>`).join('');
    const outputs = array(conversation?.runs).filter(run => run.output && !messages.some(message => message.role !== 'user' && message.text === run.output)).map(run => `<article class="asg-message from-steve"><strong>Steve</strong><p>${esc(text(run.output, 18000))}</p></article>`).join('');
    const thread = panel.querySelector('.asg-thread');
    const markup = rendered + outputs || '<div class="asg-welcome"><span>VAMOS CRIAR JUNTOS</span><h2>O que você quer delegar?</h2><p>Conte sua ideia para Steve. Ele ajuda a definir a função, as responsabilidades e o jeito de trabalhar do seu próximo agente.</p><small>A conversa começa quando você envia sua primeira mensagem.</small></div>';
    if (thread.innerHTML !== markup) {
      const scroll = panel.querySelector('.asg-scroll'), bottom = scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 80;
      thread.innerHTML = markup;
      if (bottom) scroll.scrollTop = scroll.scrollHeight;
    }
    const proposal = proposalFields(), identity = JSON.stringify(proposal);
    const proposalMarkup = proposal ? `<section class="asg-proposal-card" aria-label="Sugestão de agente"><span>SUGESTÃO DO STEVE</span><h3>${esc(proposal.name)}</h3><p>${esc(proposal.role)}</p>${proposal.department ? `<small>${esc(proposal.department)}</small>` : ''}<details><summary>Ver instruções do agente</summary><p>${esc(proposal.soul)}</p></details><button type="button" data-asg="apply" ${!allowed() || sending || busy(conversation) || applied === identity ? 'disabled' : ''}>${applied === identity ? 'Aplicado ao rascunho' : 'Aplicar ao rascunho'}</button><small>Revise os campos ao lado. O agente só é criado quando você clicar em Criar agente.</small></section>` : '';
    const proposalHost = panel.querySelector('.asg-proposal');
    if (proposalHost.innerHTML !== proposalMarkup) proposalHost.innerHTML = proposalMarkup;
    const feedback = problem || (sending ? 'Enviando sua mensagem…' : readOnly || snapshot?.read_only ? 'Seu acesso permite apenas consultar.' : !allowed() ? 'A conversa com Steve está indisponível.' : workFeedback());
    panel.querySelector('.asg-feedback').innerHTML = `${esc(feedback)}${problem && allowed() && !sending && !reading ? `<button type="button" data-asg="retry">${pending ? 'Tentar envio novamente' : 'Atualizar conversa'}</button>` : ''}`;
    panel.querySelector('.asg-suggestions').hidden = !!conversationId || sending;
    if (!panel.querySelector('[data-suggestion]')) panel.querySelector('.asg-suggestions').innerHTML = suggestions.map(([label], index) => `<button type="button" data-suggestion="${index}">${esc(label)}</button>`).join('');
    if (field.value !== draft) field.value = draft;
    updateCompose();
  }
  function schedule() {
    clearTimeout(timer); timer = null;
    if (!disposed && visible && conversationId && busy(conversation) && !problem) timer = setTimeout(() => {timer = null; void read();}, 2000);
  }
  async function read() {
    if (disposed || !visible || !conversationId || sending || reading) return;
    const ticket = epoch;
    reading = true;
    try {
      const result = await call('get', {conversation_id: conversationId});
      if (!active(ticket)) return;
      merge(result);
      problem = '';
    } catch (error) { if (active(ticket)) failure(error); }
    finally { if (active(ticket)) {reading = false; draw(); schedule();} }
  }
  async function submit(event) {
    event?.preventDefault();
    if (disposed || !visible || !allowed() || sending || reading || busy(conversation)) return;
    draft = field.value;
    if (!draft.trim() || draft.length > 6000) return;
    // Capture this context once: a failed send retries exactly the same content and key.
    const identity = JSON.stringify({conversationId, draft: draft.trim()});
    if (pending?.identity !== identity) {
      const contextFields = draftFields();
      const context = {title: 'Rascunho do novo agente', label: 'Campos do formulário, para referência', reference: {kind: 'agent_setup', id: 'new-agent'}, excerpt: JSON.stringify(contextFields)};
      while (JSON.stringify(context).length > 1800) {
        const longest = Object.keys(contextFields).sort((a, b) => contextFields[b].length - contextFields[a].length)[0];
        contextFields[longest] = contextFields[longest].slice(0, Math.floor(contextFields[longest].length * .7));
        context.excerpt = JSON.stringify(contextFields);
      }
      const message = `${draft.trim()}${USER_CONTEXT_MARKER}${JSON.stringify(context)}`;
      pending = {identity, action: conversationId ? 'message' : 'create', payload: {message, idempotency_key: uuid(), ...(conversationId ? {conversation_id: conversationId} : {kind: 'chat', purpose: 'agent_setup', profile_ids: [primaryId], title: 'Criar agente com '+agentName})}};
    }
    const attempt = pending, ticket = epoch;
    clearTimeout(timer); timer = null;
    sending = true; problem = ''; notice = ''; draw();
    try {
      const result = await call(attempt.action, attempt.payload);
      if (!active(ticket)) return;
      merge(result, attempt.action === 'create');
      draft = ''; pending = null; problem = '';
    } catch (error) { if (active(ticket)) failure(error, true); }
    finally { if (active(ticket)) {sending = false; draw(); schedule();} }
  }
  function setVisible(value) {
    if (disposed || visible === !!value) return;
    cancel(); visible = !!value; draw();
    if (visible && conversationId) void read();
  }
  function click(event) {
    const button = event.target.closest('button');
    if (!button || !panel.contains(button)) return;
    if (button.dataset.suggestion !== undefined && allowed() && !sending && !reading && !busy(conversation)) {
      draft = suggestions[Number(button.dataset.suggestion)]?.[1] || ''; field.value = draft; updateCompose(); field.focus(); return;
    }
    if (button.dataset.asg === 'close') {setVisible(false); onClose();}
    if (button.dataset.asg === 'retry') {if (pending) void submit(); else void read();}
    if (button.dataset.asg === 'apply' && allowed() && !sending && !busy(conversation)) {
      const proposal = proposalFields();
      if (!proposal || applied === JSON.stringify(proposal)) return;
      try {
        onApply({...proposal}); applied = JSON.stringify(proposal);
        notice = 'Sugestão aplicada. Revise os campos antes de criar o agente.';
      } catch {problem = 'Não foi possível aplicar a sugestão. Seu rascunho foi preservado.';}
      draw();
    }
  }
  function input() {draft = field.value; updateCompose();}
  function keydown(event) {
    if (event.key === 'Enter' && !event.shiftKey && !event.isComposing) {event.preventDefault(); void submit();}
  }
  function escape(event) {if (event.key === 'Escape') {event.preventDefault(); setVisible(false); onClose();}}
  panel.addEventListener('click', click); panel.addEventListener('submit', submit); panel.addEventListener('keydown', escape);
  field.addEventListener('input', input); field.addEventListener('keydown', keydown);
  draw();
  return {
    setDraft(value) {if (disposed) return; localDraft = value && typeof value === 'object' ? value : null; drawContext();},
    setVisible,
    destroy() {
      if (disposed) return;
      cancel(); disposed = true; pending = null; conversation = null; snapshot = null; localDraft = null;
      panel.removeEventListener('click', click); panel.removeEventListener('submit', submit); panel.removeEventListener('keydown', escape);
      field.removeEventListener('input', input); field.removeEventListener('keydown', keydown); panel.remove();
    },
  };
}
