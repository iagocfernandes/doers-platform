import {escapeHTML as esc, icon} from './ui.js';
import {destination, dialogHeading, draftKey, filterDestinations, memberRows, renderCommunication} from './communication-view.js';

const base = '#communication';
const sections = new Set(['home', 'dms', 'activity', 'threads', 'unread', 'drafts', 'directory', 'search']);
export const isCommunicationLocation = hash => /^#communication(?:[/?]|$)/.test(hash);

function parseLocation(hash) {
  const [path, query] = hash.split('?');
  const [, kind = 'home', id, extra] = path.split('/');
  const params = new URLSearchParams(query);
  if ((kind === 'channel' || kind === 'dm') && id && !extra) {
    try {
      const tab = params.get('tab');
      return {kind, id: decodeURIComponent(id), thread: params.get('thread'), message: params.get('message'), tab: ['pins', 'links'].includes(tab) ? tab : 'messages'};
    } catch {
      return {kind: 'invalid'};
    }
  }
  if (sections.has(kind) && (!id || (kind === 'directory' && id === 'channels' && !extra))) {
    return {kind, tab: 'messages', query: params.get('q') || ''};
  }
  return {kind: 'invalid'};
}

export function communicationSession() {
  const scopes = new Map();
  return {
    forActor(organization, actor) {
      const key = JSON.stringify([organization, actor]);
      if (!scopes.has(key)) scopes.set(key, {
        drafts: new Map(), scroll: new Map(), intents: new Map(), recent: [], last: '', conversation: ''
      });
      return scopes.get(key);
    },
    clear() { scopes.clear(); }
  };
}

export function mountCommunication(host, {organizationId, request, session, restore = false, onExit = '#office', onSessionExpired}) {
  const doc = host.ownerDocument;
  const win = doc.defaultView;
  const shortcut = /Mac|iPhone|iPad/.test(win.navigator.platform) ? '⌘ K' : 'Ctrl K';
  const scope = session;
  const lifetime = new win.AbortController();
  const root = doc.createElement('section');
  root.className = 'comm';
  root.setAttribute('aria-label', 'Comunicação');
  root.innerHTML = `<div class="comm-content"></div><div class="comm-status" role="status"></div>
    <dialog class="comm-dialog" aria-labelledby="comm-dialog-title"></dialog>`;
  host.replaceChildren(root);
  const body = root.querySelector('.comm-content');
  const status = root.querySelector('.comm-status');
  const dialog = root.querySelector('dialog');
  const url = path => '/api/communication/' + path + '?' + new URLSearchParams({organization_id: organizationId});
  let snapshot, route, conversation, thread, currentHash, pending, error, dialogTrigger, dialogMode;
  let loaded = false;
  let restoreOnLoad = restore || win.location.hash === base;
  let lastThreadTrigger;
  let searchOptions = [], searchIndex = -1;

  function announce(message = '', visible = false) {
    status.textContent = message;
    status.dataset.visible = String(visible);
  }

  function invalidate() {
    scope.drafts.clear();
    scope.scroll.clear();
    scope.intents.clear();
    scope.recent = [];
    scope.last = '';
    scope.conversation = '';
  }

  function showState(title, detail, retry = false) {
    closeDialog(false);
    body.innerHTML = `<div class="comm-state" ${retry ? '' : 'role="status"'}>
      <span class="comm-state-icon">${icon('chat')}</span><h2>${title}</h2>${detail ? `<p>${detail}</p>` : ''}
      ${retry ? '<button class="comm-send" type="button" data-action="retry">Tentar novamente</button>' : ''}
      ${title === 'Comunicação indisponível' ? `<a class="comm-text-link" href="${esc(onExit)}">Voltar ao app</a>` : ''}
    </div>`;
  }

  function handleError(failure) {
    if (lifetime.signal.aborted) return;
    rememberScroll();
    error = failure.status;
    if (error === 401) {
      snapshot = null;
      invalidate();
      showState('Sessão expirada', 'Entre novamente para abrir Comunicação.');
      onSessionExpired?.();
    } else if (error === 404) {
      snapshot = null;
      invalidate();
      announce();
      showState('Comunicação indisponível', 'Este espaço não tem acesso ao módulo.');
    } else if (!snapshot || error === 503 || !error) {
      snapshot = null;
      announce();
      showState('Comunicação temporariamente indisponível', 'A conexão com o serviço falhou.', true);
    } else {
      announce(error === 409 ? 'A conversa mudou. Confira a versão atual e tente novamente.' : failure.message || 'A ação falhou.', true);
    }
  }

  async function refresh() {
    error = null;
    if (!snapshot) showState('Carregando comunicação…');
    try {
      const result = await request(url('context'), {signal: lifetime.signal});
      if (lifetime.signal.aborted) return;
      if (result.organization.id !== organizationId) {
        handleError({status: 404});
        return;
      }
      snapshot = result;
      const draftsAvailable = new Set(result.conversations.flatMap(item => [item.id, ...item.messages.map(message => `${item.id}/${message.id}`)]));
      for (const key of scope.drafts.keys()) if (!draftsAvailable.has(key)) scope.drafts.delete(key);
      const previous = parseLocation(scope.last);
      const accessible = previous.id ? find(previous.id, previous.kind) : previous.kind !== 'invalid';
      const remembered = scope.last && accessible ? scope.last : base + '/home';
      if (restoreOnLoad && (restore || win.location.hash === base)) {
        win.history.replaceState(null, '', remembered);
      }
      restoreOnLoad = false;
      loaded = true;
      updateLocation({force: true});
    } catch (failure) {
      handleError(failure);
    }
  }

  const find = (id, kind) => snapshot.conversations.find(item => item.id === id && (!kind || item.kind === kind));
  const byId = (selector, key, id, tree = body) => [...tree.querySelectorAll(selector)].find(element => element.dataset[key] === id);
  const messageNode = (area, id) => byId('[data-message-id]', 'messageId', id, area);
  const scrollKey = area => {
    switch (area.dataset.scroll) {
      case 'conversation': return 'conversation:' + conversation?.id;
      case 'thread': return 'thread:' + conversation?.id + '/' + thread?.id;
      case 'auxiliary': return 'auxiliary:' + currentHash;
      default: return 'sidebar:' + (route?.kind === 'dm' || route?.kind === 'dms' ? 'dms' : 'home');
    }
  };

  function rememberScroll() {
    for (const area of body.querySelectorAll('[data-scroll]')) {
      if (!area.getClientRects().length) continue;
      const top = area.scrollTop;
      const item = [...area.querySelectorAll('[data-message-id]')].find(row => row.offsetTop + row.offsetHeight > top);
      scope.scroll.set(scrollKey(area), {top, message: item?.dataset.messageId, offset: item ? top - item.offsetTop : 0});
    }
  }

  function restoreScroll({forceAnchor = false, follow = false} = {}) {
    for (const area of body.querySelectorAll('[data-scroll]')) {
      const key = scrollKey(area);
      const isThread = area.dataset.scroll === 'thread';
      const isConversation = area.dataset.scroll === 'conversation';
      const anchor = route.message && (isThread || (isConversation && !thread)) ? messageNode(area, route.message) : null;
      const unread = area.querySelector('[data-unread-divider]');
      const saved = scope.scroll.get(key);
      const firstVisible = saved?.message ? messageNode(area, saved.message) : null;
      if (follow && (isThread || (isConversation && !thread))) area.scrollTop = area.scrollHeight;
      else if (anchor && (forceAnchor || !scope.scroll.has(key))) area.scrollTop = anchor.offsetTop - 20;
      else if (saved) area.scrollTop = firstVisible ? firstVisible.offsetTop + saved.offset : saved.top;
      else if (isConversation) area.scrollTop = unread ? unread.offsetTop : area.scrollHeight;
    }
  }

  function paint(options) {
    const missing = route.kind === 'invalid' || (route.id && !conversation) || (route.thread && !thread);
    body.innerHTML = renderCommunication(snapshot, route, {
      conversation: missing ? null : conversation, thread, missing, drafts: scope.drafts,
      pending: pending?.draft, shortcut, animateThread: options?.animateThread
    });
    restoreScroll(options);
  }

  function updateLocation({force = false, focus = false} = {}) {
    if (!loaded || !snapshot || !isCommunicationLocation(win.location.hash)) return;
    if (!force && currentHash === win.location.hash) return;
    const previousConversation = conversation;
    const previousThread = thread;
    const previousHash = currentHash;
    rememberScroll();
    closeDialog(false);
    currentHash = win.location.hash;
    route = parseLocation(currentHash);
    conversation = route.id ? find(route.id, route.kind) : route.kind === 'home'
      ? find(scope.conversation) || snapshot.conversations[0] : null;
    thread = route.thread ? conversation?.messages.find(message => message.id === route.thread) : null;
    if (conversation && (!route.thread || thread)) {
      scope.conversation = conversation.id;
      const href = destination(conversation);
      scope.recent = [href, ...scope.recent.filter(item => item !== href)].slice(0, 8);
      scope.last = currentHash;
    } else if (!route.id && route.kind !== 'invalid') scope.last = currentHash;
    announce();
    paint({forceAnchor: currentHash !== previousHash, animateThread: thread && previousThread?.id !== thread.id});
    if (!focus && !previousHash && !thread && !route.message) return;
    if (previousThread && !thread && previousConversation?.id === conversation?.id) {
      const area = body.querySelector('.comm-conversation');
      const selector = lastThreadTrigger?.root === previousThread.id ? lastThreadTrigger.selector : '.comm-thread-link';
      const trigger = byId(selector, 'threadTrigger', previousThread.id, area || body);
      (trigger || area?.querySelector('h2'))?.focus({preventScroll: true});
      return;
    }
    const heading = body.querySelector(thread ? '#comm-thread-title' : '#comm-conversation-title, #comm-aux-title');
    const area = body.querySelector(thread ? '[data-scroll="thread"]' : '[data-scroll="conversation"]');
    const anchored = area && route.message ? messageNode(area, route.message) : null;
    const mobile = root.getBoundingClientRect().width > 0 && root.getBoundingClientRect().width < 768;
    const target = mobile && route.kind === 'home' ? body.querySelector('.comm-sidebar-head h2') : anchored || heading;
    if (target) {
      if (!target.hasAttribute('tabindex')) target.tabIndex = -1;
      target.focus({preventScroll: true});
    }
  }

  function go(hash, {replace = false, fromThread = false, focusComposer = false} = {}) {
    if (hash !== win.location.hash) {
      const state = fromThread ? {communicationFrom: currentHash} : null;
      if (replace) win.history.replaceState(state, '', hash);
      else win.history.pushState(state, '', hash);
    }
    updateLocation({focus: true});
    if (focusComposer) body.querySelector('.comm-conversation textarea')?.focus({preventScroll: true});
  }

  function closeThread() {
    if (!thread || !conversation) return;
    if (win.history.state?.communicationFrom === destination(conversation)) win.history.back();
    else go(destination(conversation), {replace: true});
  }

  function openDialog(mode, title, content, trigger) {
    closeDialog(false);
    dialog.removeAttribute('style');
    dialogMode = mode;
    dialogTrigger = trigger || doc.activeElement;
    if (dialogTrigger?.hasAttribute('aria-haspopup')) dialogTrigger.setAttribute('aria-expanded', 'true');
    dialog.dataset.mode = mode;
    dialog.innerHTML = dialogHeading(title) + content;
    if (dialog.showModal) dialog.showModal();
    else dialog.setAttribute('open', '');
    if ((mode === 'emoji' || mode === 'menu') && root.clientWidth >= 768 && dialogTrigger) {
      const anchor = dialogTrigger.getBoundingClientRect();
      const left = Math.min(Math.max(12, anchor.left), win.innerWidth - dialog.offsetWidth - 12);
      const top = anchor.bottom + dialog.offsetHeight + 8 < win.innerHeight ? anchor.bottom + 4 : Math.max(8, anchor.top - dialog.offsetHeight - 4);
      Object.assign(dialog.style, {margin: '0', left: left + 'px', top: top + 'px'});
    }
    (dialog.querySelector('[autofocus], .comm-options a, .comm-options button') || dialog.querySelector('button')).focus();
  }

  function closeDialog(restoreFocus = true) {
    if (!dialog.hasAttribute('open')) return;
    if (dialog.close) dialog.close();
    else dialog.removeAttribute('open');
    dialogTrigger?.removeAttribute('aria-expanded');
    if (restoreFocus) dialogTrigger?.focus({preventScroll: true});
    dialogTrigger = null;
    dialogMode = null;
  }

  function showSearch(trigger, direct = false) {
    openDialog('search', direct ? 'Nova mensagem' : 'Buscar em Comunicação', `
      <form class="comm-search-form" data-direct="${direct}">
        <label class="comm-sr" for="comm-locator-input">${direct ? 'Pessoa ou direta' : 'Buscar destino'}</label>
        <input id="comm-locator-input" role="combobox" aria-autocomplete="list" aria-controls="comm-results"
          aria-expanded="false" placeholder="${direct ? 'Buscar uma pessoa' : 'Digite o nome de um canal ou pessoa'}" autocomplete="off" autofocus>
      </form>
      <div class="comm-options" id="comm-results" role="listbox" aria-label="Destinos"></div>`, trigger);
    updateSearch();
  }

  function updateSearch() {
    const input = dialog.querySelector('input');
    const direct = dialog.querySelector('form').dataset.direct === 'true';
    const candidates = direct ? snapshot.conversations.filter(item => item.kind === 'dm') : snapshot.conversations;
    searchOptions = filterDestinations(candidates, input.value);
    if (!input.value.trim()) {
      const recents = scope.recent.filter(href => searchOptions.some(item => destination(item) === href));
      const recentDestinations = recents.map(href => searchOptions.find(item => destination(item) === href));
      searchOptions = [...recentDestinations, ...searchOptions.filter(item => !recents.includes(destination(item)))];
    }
    searchOptions = searchOptions.slice(0, 12);
    searchIndex = -1;
    dialog.querySelector('#comm-results').innerHTML = searchOptions.map((item, index) => `
      <a role="option" tabindex="-1" aria-selected="false" id="comm-option-${index}" href="${destination(item)}">
        <span aria-hidden="true">${item.kind === 'channel' ? '#' : icon('chat')}</span>${esc(item.name)}
      </a>`).join('') || '<p class="comm-empty">Nenhum destino encontrado.</p>';
    input.setAttribute('aria-expanded', String(searchOptions.length > 0));
    input.removeAttribute('aria-activedescendant');
    if (searchOptions.length && input.value.trim()) selectSearch(0);
  }

  function selectSearch(index) {
    if (!searchOptions.length) return;
    searchIndex = (index + searchOptions.length) % searchOptions.length;
    const selected = dialog.querySelector('#comm-option-' + searchIndex);
    dialog.querySelector('[aria-selected="true"]')?.setAttribute('aria-selected', 'false');
    selected.setAttribute('aria-selected', 'true');
    dialog.querySelector('input').setAttribute('aria-activedescendant', selected.id);
    selected.scrollIntoView?.({block: 'nearest'});
  }

  function showMenu(action, trigger) {
    if (action === 'more') {
      openDialog('menu', 'Mais', `<div class="comm-options"><a href="${base}/directory/channels">${icon('group')}Diretório</a>
      <a href="${base}/drafts">${icon('edit')}Rascunhos</a></div>`, trigger);
    } else if (action === 'create') {
      openDialog('menu', 'Criar', `<div class="comm-options"><button type="button" data-action="new-dm">${icon('edit')}Nova mensagem</button></div>`, trigger);
    } else if (action === 'members') {
      openDialog('members', 'Membros da conversa', `<ul class="comm-people">${memberRows(conversation.members)}</ul>`, trigger);
    } else {
      openDialog('menu', 'Opções da conversa', `<div class="comm-options">
        <button type="button" data-action="about">${icon('info')}Sobre</button>
        <button type="button" data-action="members">${icon('group')}Ver membros</button>
      </div>`, trigger);
    }
  }

  async function execute(operation, target, payload, expectedRevision, {draft, trigger} = {}) {
    if (pending) return;
    const fingerprint = JSON.stringify([operation, target, payload, expectedRevision]);
    const intentScope = draft || JSON.stringify(target);
    const savedIntent = scope.intents.get(intentScope);
    const key = savedIntent?.fingerprint === fingerprint ? savedIntent.key : win.crypto.randomUUID();
    if (draft) {
      trigger.disabled = true;
      trigger.closest('form').querySelector('textarea').readOnly = true;
    } else trigger?.setAttribute('aria-busy', 'true');
    scope.intents.set(intentScope, {fingerprint, key});
    pending = {draft};
    const sentFrom = currentHash;
    const insideThread = Boolean(trigger?.closest('.comm-thread'));
    announce('Enviando…');
    try {
      const result = await request(url('commands/' + operation), {
        method: 'POST', signal: lifetime.signal, body: {target, payload, expected_revision: expectedRevision, idempotency_key: key}
      });
      if (lifetime.signal.aborted) return;
      if (result.organization.id !== organizationId) {
        handleError({status: 404});
        return;
      }
      scope.intents.delete(intentScope);
      if (draft) scope.drafts.delete(draft);
      const editor = doc.activeElement.matches?.('.comm-composer textarea') ? doc.activeElement : null;
      const focusedDraft = editor?.form.dataset.draft;
      const selection = editor ? [editor.selectionStart, editor.selectionEnd] : null;
      rememberScroll();
      snapshot = result;
      conversation = conversation && find(conversation.id);
      thread = thread && conversation?.messages.find(message => message.id === thread.id);
      pending = null;
      paint({follow: Boolean(draft && currentHash === sentFrom)});
      if (focusedDraft && focusedDraft !== draft) {
        const updatedEditor = byId('form[data-draft]', 'draft', focusedDraft)?.querySelector('textarea');
        updatedEditor?.focus({preventScroll: true});
        updatedEditor?.setSelectionRange(...selection);
      } else if (currentHash === sentFrom) {
        if (draft) byId('form[data-draft]', 'draft', draft)?.querySelector('textarea').focus({preventScroll: true});
        else {
          const pane = body.querySelector(insideThread ? '.comm-thread' : '.comm-conversation');
          const match = [...(pane?.querySelectorAll('[data-action="react"]') || [])].find(element =>
            element.dataset.message === target.message_id && element.dataset.emoji === payload.emoji && element.dataset.root === (target.root_id || ''));
          const fallback = [...(pane?.querySelectorAll(trigger?.matches('[data-action="message-menu"]') ? '[data-action="message-menu"]' : '[data-action="emoji"]') || [])].find(element =>
            element.dataset.message === target.message_id && element.dataset.root === (target.root_id || ''));
          (match || fallback)?.focus({preventScroll: true});
        }
      }
      announce(draft ? 'Mensagem enviada.' : 'Reação atualizada.');
    } catch (failure) {
      handleError(failure);
      if (error === 409 && snapshot) {
        pending = null;
        await refresh();
        if (!lifetime.signal.aborted && snapshot) announce('A conversa mudou. Confira a versão atual e tente novamente.', true);
      }
    } finally {
      pending = null;
      if (trigger?.isConnected && draft) {
        trigger.disabled = false;
        trigger.closest('form').querySelector('textarea').readOnly = false;
      }
      trigger?.removeAttribute('aria-busy');
    }
  }

  function reaction(element, emoji, active) {
    const rootMessage = element.dataset.root ? conversation.messages.find(message => message.id === element.dataset.root) : null;
    const message = (rootMessage?.replies || conversation.messages).find(item => item.id === element.dataset.message);
    if (!message) return;
    const target = {conversation_id: conversation.id, message_id: message.id};
    const revisions = {conversation: {id: conversation.id, revision: conversation.revision}, message: {id: message.id, revision: message.revision}};
    if (rootMessage) {
      target.root_id = rootMessage.id;
      revisions.root = {id: rootMessage.id, revision: rootMessage.revision};
    }
    void execute('reaction.set', target, {emoji, active}, revisions, {trigger: element});
  }

  function onClick(event) {
    const target = event.target.closest('button, a');
    if (!target) {
      if (event.target === dialog) closeDialog();
      return;
    }
    if (target.tagName === 'A' && isCommunicationLocation(target.hash)) {
      if (event.button || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      if (target.dataset.threadTrigger) {
        const selector = dialog.contains(target) ? '.comm-mobile-message-menu button' :
          target.classList.contains('comm-thread-link') ? '.comm-thread-link' : '.comm-message-actions a';
        lastThreadTrigger = {root: target.dataset.threadTrigger, selector};
      }
      go(target.hash, {
        fromThread: Boolean(target.dataset.threadTrigger),
        focusComposer: dialog.contains(target) && dialog.querySelector('form')?.dataset.direct === 'true'
      });
      return;
    }
    const action = target.dataset.action;
    switch (action) {
      case 'retry': void refresh(); break;
      case 'search': showSearch(target); break;
      case 'new-dm': showSearch(dialogTrigger, true); break;
      case 'more': case 'create': case 'members': case 'channel-menu': showMenu(action, dialog.contains(target) ? dialogTrigger : target); break;
      case 'about': openDialog('about', 'Sobre a conversa', `<p class="comm-about">${esc(conversation.topic || conversation.name)}</p>`, dialogTrigger); break;
      case 'close-dialog': closeDialog(); break;
      case 'close-thread': closeThread(); break;
      case 'message-menu': {
        const id = target.dataset.message;
        openDialog('menu', 'Ações da mensagem', `<div class="comm-options"><button type="button" data-action="emoji">${icon('plus')}Adicionar reação</button>
          ${target.dataset.canThread === 'true' ? `<a data-thread-trigger="${esc(id)}" href="${destination(conversation)}?thread=${encodeURIComponent(id)}">${icon('chat')}Responder na thread</a>` : ''}
        </div>`, target);
        break;
      }
      case 'emoji':
        openDialog('emoji', 'Adicionar reação', `<div class="comm-options comm-emoji">${['👍', '🙌', '❤️', '🎉', '👀'].map(emoji =>
          `<button type="button" data-action="pick-emoji" data-emoji="${emoji}" aria-label="Reagir com ${emoji}">${emoji}</button>`).join('')}</div>`, dialog.contains(target) ? dialogTrigger : target);
        break;
      case 'pick-emoji': {
        const opener = dialogTrigger;
        closeDialog();
        reaction(opener, target.dataset.emoji, true);
        break;
      }
      case 'react': reaction(target, target.dataset.emoji, target.getAttribute('aria-pressed') !== 'true'); break;
    }
  }

  function onInput({target}) {
    if (target.id === 'comm-locator-input') {
      updateSearch();
      return;
    }
    const key = target.closest('form')?.dataset.draft;
    if (!key) return;
    if (target.value) scope.drafts.set(key, target.value);
    else scope.drafts.delete(key);
  }

  function onSubmit(event) {
    event.preventDefault();
    const form = event.target;
    if (form.classList.contains('comm-search-form')) {
      const choice = searchOptions[searchIndex];
      if (choice) go(destination(choice), {focusComposer: form.dataset.direct === 'true'});
      else if (form.dataset.direct !== 'true') go(base + '/search?' + new URLSearchParams({q: form.querySelector('input').value}));
      return;
    }
    const editor = form.querySelector('textarea');
    const text = editor.value.trim();
    if (!text) {
      announce('Digite uma mensagem para enviar.', true);
      editor.focus();
      return;
    }
    const rootMessage = thread && form.dataset.draft === draftKey(conversation, thread) ? thread : null;
    const target = {conversation_id: conversation.id};
    const revisions = {conversation: {id: conversation.id, revision: conversation.revision}};
    if (rootMessage) {
      target.message_id = rootMessage.id;
      revisions.root = {id: rootMessage.id, revision: rootMessage.revision};
    }
    void execute(rootMessage ? 'thread.reply' : 'message.post', target, {text}, revisions, {
      draft: form.dataset.draft, trigger: form.querySelector('button[type="submit"]')
    });
  }

  function onKey(event) {
    const {target, key} = event;
    if (event.isComposing || event.keyCode === 229) return;
    if (snapshot && (event.metaKey || event.ctrlKey) && !event.altKey && !event.shiftKey && key.toLowerCase() === 'k') {
      event.preventDefault();
      if (!dialog.hasAttribute('open')) showSearch(doc.activeElement);
      return;
    }
    if (key === 'Escape' && dialog.hasAttribute('open')) {
      event.preventDefault();
      closeDialog();
      return;
    }
    if (key === 'Escape' && thread && root.contains(target)) {
      event.preventDefault();
      closeThread();
      return;
    }
    if (dialogMode === 'search' && target.id === 'comm-locator-input' && (key === 'ArrowDown' || key === 'ArrowUp')) {
      event.preventDefault();
      selectSearch(key === 'ArrowDown' ? searchIndex + 1 : searchIndex < 0 ? searchOptions.length - 1 : searchIndex - 1);
    } else if (key === 'Enter' && !event.shiftKey && target.matches('.comm-composer textarea')) {
      event.preventDefault();
      target.form.requestSubmit();
    } else if (target.matches('.comm-message') && (key === 'ArrowUp' || key === 'ArrowDown')) {
      const messages = [...target.closest('[data-scroll]').querySelectorAll('.comm-message')];
      const next = messages[messages.indexOf(target) + (key === 'ArrowUp' ? -1 : 1)];
      if (!next) return;
      event.preventDefault();
      target.tabIndex = -1;
      next.tabIndex = 0;
      next.focus();
    }
  }

  root.addEventListener('click', onClick);
  root.addEventListener('input', onInput);
  root.addEventListener('submit', onSubmit);
  win.addEventListener('keydown', onKey);
  const onLocation = () => updateLocation({focus: true});
  win.addEventListener('hashchange', onLocation);
  win.addEventListener('popstate', onLocation);
  void refresh();
  return {
    refresh,
    destroy() {
      rememberScroll();
      lifetime.abort();
      win.removeEventListener('hashchange', onLocation);
      win.removeEventListener('popstate', onLocation);
      win.removeEventListener('keydown', onKey);
      closeDialog(false);
      root.remove();
    }
  };
}
