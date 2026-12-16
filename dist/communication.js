import {escapeHTML as esc, icon} from './ui.js';
import {channelStatus, destination, dialogHeading, directoryRows, draftKey, filterDestinations, memberRows, navSection, renderCommunication} from './communication-view.js';

const base = '#communication';
const sections = new Set(['home', 'dms', 'activity', 'threads', 'unread', 'drafts', 'directory', 'search']);
export const isCommunicationLocation = hash => /^#communication(?:[/?]|$)/.test(hash);

function parseLocation(hash) {
  const [path, query] = hash.split('?');
  const [, kind = 'home', id, extra] = path.split('/');
  const params = new URLSearchParams(query);
  if (['channel', 'dm', 'compose'].includes(kind) && id && !extra) {
    try {
      if (kind === 'compose') return {kind, id: decodeURIComponent(id)};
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

export function communicationSession(win) {
  const prefix = 'doers:communication:';
  const scopes = new Map();
  function read(key) {
    try { return JSON.parse(win?.sessionStorage.getItem(prefix + key) || 'null'); } catch { return null; }
  }
  function write(key, value) {
    try {
      if (value === null) win?.sessionStorage.removeItem(prefix + key);
      else win?.sessionStorage.setItem(prefix + key, JSON.stringify(value));
    } catch {
      // The current page still keeps drafts in memory if storage is unavailable.
    }
  }
  return {
    forActor(organization, actor) {
      const key = 'scope:' + JSON.stringify([organization, actor]);
      if (!scopes.has(key)) {
        const stored = read(key);
        scopes.set(key, {
          drafts: new Map(Object.entries(stored?.drafts || {}).filter(([, value]) => typeof value === 'string')),
          scroll: new Map(), intents: new Map(), recent: [],
          last: typeof stored?.last === 'string' ? stored.last : '',
          conversation: typeof stored?.conversation === 'string' ? stored.conversation : '',
          section: stored?.section === 'home' ? 'home' : undefined,
          save() {
            const {drafts, last, conversation, section} = this;
            write(key, {drafts: Object.fromEntries(drafts), last, conversation, section});
          },
          clear() {
            this.drafts.clear();
            this.scroll.clear();
            this.intents.clear();
            this.recent = [];
            this.last = this.conversation = '';
            this.section = undefined;
            write(key, null);
          }
        });
      }
      return scopes.get(key);
    },
    selectOrganization(actor, organization) { write('organization:' + actor, organization); },
    selectedOrganization(actor) { return read('organization:' + actor) || undefined; },
    clear() {
      for (const scope of scopes.values()) scope.clear();
      scopes.clear();
      try {
        const storage = win?.sessionStorage;
        if (!storage) return;
        for (let index = storage.length - 1; index >= 0; index--) {
          const key = storage.key(index);
          if (key?.startsWith(prefix)) storage.removeItem(key);
        }
      } catch {
        // Storage may be blocked by the browser.
      }
    }
  };
}

export function mountCommunication(host, {organizationId, request, session, onExit = '#office', onSessionExpired, onPilotChange}) {
  const doc = host.ownerDocument;
  const win = doc.defaultView;
  const mac = /Mac|iPhone|iPad/.test(win.navigator.platform);
  const shortcut = mac ? '⌘ K' : 'Ctrl K';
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
  let snapshot, route, conversation, thread, currentHash, pending, dialogTrigger, dialogMode;
  let accessVersion = 0, refreshVersion = 0;
  let eventController, eventTimer;
  let historyController;
  const historyPages = new Map();
  const directory = {query: '', type: ''};
  let lastThreadTrigger;
  let searchOptions = [], searchIndex = -1;

  function announce(message = '', visible = false) {
    status.textContent = message;
    status.dataset.visible = String(visible);
  }

  function showState(title, detail, retry = false) {
    closeDialog(false);
    body.innerHTML = `<div class="comm-state" ${retry ? '' : 'role="status"'}>
      <span class="comm-state-icon">${icon('chat')}</span><h2>${title}</h2>${detail ? `<p>${detail}</p>` : ''}
      ${retry ? '<button class="comm-send" type="button" data-action="retry">Tentar novamente</button>' : ''}
      ${title === 'Comunicação indisponível' ? `<a class="comm-text-link" href="${esc(onExit)}">Voltar ao app</a>` : ''}
    </div>`;
  }

  function stopEvents() {
    eventController?.abort();
    eventController = null;
    win.clearTimeout(eventTimer);
  }

  function resetHistory() {
    historyController?.abort();
    historyPages.clear();
    conversation = thread = null;
  }

  function watchEvents(result) {
    stopEvents();
    if (result.event_cursor == null || result.gate_generation == null || lifetime.signal.aborted) return;
    const controller = new win.AbortController();
    eventController = controller;
    const version = accessVersion;
    let cursor = result.event_cursor;
    const poll = async () => {
      if (controller.signal.aborted || lifetime.signal.aborted || version !== accessVersion) return;
      try {
        const params = new URLSearchParams({organization_id: organizationId, cursor: String(cursor)});
        const batch = await request('/api/communication/events?' + params, {signal: controller.signal});
        if (controller.signal.aborted || lifetime.signal.aborted || version !== accessVersion) return;
        if (batch.gate_generation !== result.gate_generation) {
          accessVersion++;
          pending = null;
          stopEvents();
          void refresh({recover: true});
          return;
        }
        cursor = batch.cursor;
        if (batch.events?.length) {
          stopEvents();
          void refresh();
        } else eventTimer = win.setTimeout(poll, 250);
      } catch (failure) {
        if (controller.signal.aborted || lifetime.signal.aborted || version !== accessVersion) return;
        stopEvents();
        if (failure.status === 409 && failure.code === 'resync_required') {
          accessVersion++;
          pending = null;
          void refresh({recover: true});
        } else handleError(failure, true);
      }
    };
    void poll();
  }

  const pilotDisabled = failure => failure.status === 404 && failure.code === 'module_disabled';
  function handleError(failure, context = false) {
    if (lifetime.signal.aborted) return;
    rememberScroll();
    const httpStatus = failure.status;
    if (context || httpStatus === 401 || httpStatus === 503 || !httpStatus) resetHistory();
    if (httpStatus === 401) {
      accessVersion++;
      refreshVersion++;
      stopEvents();
      pending = null;
      snapshot = conversation = thread = null;
      searchOptions = [];
      scope.clear();
      showState('Sessão expirada', 'Entre novamente para abrir Comunicação.');
      onSessionExpired?.();
    } else if (pilotDisabled(failure) || (context && [403, 404].includes(httpStatus))) {
      accessVersion++;
      refreshVersion++;
      stopEvents();
      pending = null;
      snapshot = conversation = thread = null;
      searchOptions = [];
      scope.clear();
      announce();
      showState('Comunicação indisponível', 'Este espaço não tem acesso ao módulo.');
      if (pilotDisabled(failure)) onPilotChange?.(false);
    } else if (context || !snapshot || httpStatus === 503 || !httpStatus) {
      accessVersion++;
      refreshVersion++;
      stopEvents();
      pending = null;
      snapshot = conversation = thread = null;
      searchOptions = [];
      announce();
      showState('Comunicação temporariamente indisponível', 'A conexão com o serviço falhou.', true);
    } else {
      announce(failure.message || 'A ação falhou.', true);
    }
  }

  async function refresh({recover = false} = {}) {
    const version = ++refreshVersion;
    if (recover) stopEvents();
    if (!snapshot || recover) {
      rememberScroll();
      snapshot = null;
      resetHistory();
      showState('Carregando comunicação…');
    }
    try {
      const result = await request(url('context'), {signal: lifetime.signal});
      if (lifetime.signal.aborted || version !== refreshVersion) return;
      rememberScroll();
      acceptSnapshot(result);
      onPilotChange?.(true);
      updateLocation({force: true, recover, reloadHistory: true, saveScroll: false});
      watchEvents(result);
    } catch (failure) {
      if (version === refreshVersion) handleError(failure, true);
    }
  }

  const find = (id, kind) => snapshot.conversations.find(item => item.id === id && (!kind || item.kind === kind));
  const recipient = id => snapshot.recipients?.find(item => item.id === id);
  const preview = id => destination({kind: 'compose', id});

  function acceptSnapshot(result) {
    if (result.organization.id !== organizationId) throw new Error('A projeção pertence a outro espaço.');
    if (snapshot && result.access_revision !== snapshot.access_revision) resetHistory();
    snapshot = result;
    const available = new Set((result.recipients || []).map(item => preview(item.id)));
    const scroll = new Set();
    for (const item of result.conversations) {
      available.add(draftKey(item));
      scroll.add('conversation:' + item.id);
      for (const message of item.messages || []) {
        const key = draftKey(item, message);
        available.add(key);
        scroll.add('thread:' + key);
      }
    }
    function authorizedLocalKey(key) {
      return available.has(key) || (result.history === 'paged' && key.includes('/') && find(key.split('/')[0]));
    }
    for (const key of scope.drafts.keys()) if (!authorizedLocalKey(key)) scope.drafts.delete(key);
    for (const key of scope.scroll.keys()) {
      if (/^(conversation|thread):/.test(key) && !scroll.has(key) &&
          !(key.startsWith('thread:') && authorizedLocalKey(key.slice(7)))) scope.scroll.delete(key);
    }
    for (const [key, {target}] of scope.intents) {
      const item = find(target.conversation_id);
      const root = item?.messages?.find(message => message.id === (target.root_id || target.message_id));
      const visible = target.root_id ? root?.replies.some(reply => reply.id === target.message_id) : root;
      if (!item || (target.message_id && !visible)) scope.intents.delete(key);
    }
    scope.recent = scope.recent.filter(hash => find(parseLocation(hash).id));
    for (const [key, value] of historyPages) if (!find(value.conversationId)) historyPages.delete(key);
    if (!find(scope.conversation)) scope.conversation = '';
    if (scope.last) scope.last = authorizedHash(scope.last) || base + '/home';
    scope.save();
  }

  function authorizedHash(hash) {
    const {kind, id, thread: rootId, message, tab} = parseLocation(hash);
    if (kind === 'compose') return recipient(id) ? hash : null;
    if (!id) return kind === 'invalid' ? null : hash;
    const item = find(id, kind);
    if (!item) return null;
    if (snapshot.history === 'paged') return hash;
    const root = rootId && item.messages.find(row => row.id === rootId);
    const params = new URLSearchParams();
    if (tab !== 'messages') params.set('tab', tab);
    if (root) params.set('thread', rootId);
    if (message && (!rootId || root) && (root ? [root, ...root.replies] : item.messages).some(row => row.id === message)) {
      params.set('message', message);
    }
    return destination(item) + (params.size ? '?' + params : '');
  }

  const byId = (selector, key, id, tree = body) => [...tree.querySelectorAll(selector)].find(element => element.dataset[key] === id);
  const messageNode = (area, id) => byId('[data-message-id]', 'messageId', id, area);
  const historyEntry = () => {
    const entry = win.history.state?.communication;
    return entry?.hash === win.location.hash ? entry : null;
  };
  function writeLocation(hash, {replace = false, from, section} = {}) {
    const state = {communication: {organizationId, hash, from, section}};
    if (replace) win.history.replaceState(state, '', hash);
    else win.history.pushState(state, '', hash);
  }

  const scrollKey = area => {
    switch (area.dataset.scroll) {
      case 'conversation': return 'conversation:' + conversation?.id;
      case 'thread': return 'thread:' + conversation?.id + '/' + thread?.id;
      case 'auxiliary': return 'auxiliary:' + currentHash;
      default: return 'sidebar:' + (route && navSection(route) === 'dms' ? 'dms' : 'home');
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
    const composingFor = route.kind === 'compose' ? recipient(route.id) : null;
    const missing = route.kind === 'invalid' || (route.id && !conversation && !composingFor) ||
      (route.thread && !thread && snapshot.history !== 'paged') || historyPage('thread')?.missing || historyPage('conversation')?.missing;
    const markup = renderCommunication(snapshot, route, {
      conversation: missing ? null : conversation, composingFor, thread, missing, drafts: scope.drafts,
      pending: pending?.draft, shortcut, animateThread: options?.animateThread
    });
    if (dialogMode === 'search' && body.querySelector('.comm-top')) {
      const view = doc.createElement('template');
      view.innerHTML = markup;
      body.querySelector('.comm-grid').replaceWith(view.content.querySelector('.comm-grid'));
      if (!dialogTrigger?.isConnected) dialogTrigger = body.querySelector('[data-action="search"]');
      updateSearch({keepSelection: true});
    } else {
      body.innerHTML = markup;
    }
    restoreScroll(options);
  }

  function historyTarget(pane) {
    if (snapshot?.history !== 'paged' || !conversation) return null;
    const threadId = pane === 'thread' ? route.thread : null;
    if ((pane === 'thread' && !threadId) || (pane === 'conversation' && route.tab !== 'messages')) return null;
    const anchor = pane === 'thread' || !route.thread ? route.message : null;
    return {conversationId: conversation.id, threadId, anchor, key: JSON.stringify([conversation.id, threadId, anchor])};
  }
  function historyPage(pane) {
    return historyPages.get(historyTarget(pane)?.key);
  }

  function projectHistory() {
    const timeline = historyPage('conversation');
    const replies = historyPage('thread');
    conversation = {...conversation, messages: timeline?.items || [], historyCursor: timeline?.cursor,
      historyLoading: !timeline};
    thread = replies?.root ? {...replies.root, replies: replies.items, historyCursor: replies.cursor} : null;
  }

  async function loadHistory(pane, controller, {older = false, focusAnchor = false} = {}) {
    const target = historyTarget(pane);
    if (!target || !controller || controller.signal.aborted) return;
    const previous = historyPages.get(target.key);
    if (older && (!previous?.cursor || previous.loadingOlder)) return;
    if (older) previous.loadingOlder = true;
    const query = new URLSearchParams({order: 'latest', limit: '50'});
    if (target.threadId) query.set('thread_id', target.threadId);
    if (target.anchor) query.set('anchor_id', target.anchor);
    if (older) query.set('cursor', previous.cursor);
    try {
      const page = await request(url(`conversations/${encodeURIComponent(target.conversationId)}/messages`) + '&' + query,
        {signal: controller.signal});
      if (controller.signal.aborted || lifetime.signal.aborted) return;
      if (page.access_revision !== snapshot.access_revision || page.gate_generation !== snapshot.gate_generation) {
        void refresh({recover: true});
        return;
      }
      const retainedCount = !older && previous?.items && page.items.length
        ? previous.items.findIndex(row => row.id === page.items[0].id) : 0;
      if (retainedCount > 0) {
        page.items = [...previous.items.slice(0, retainedCount), ...page.items];
        page.cursor = previous.cursor;
      }
      rememberScroll();
      const continueButton = older && doc.activeElement?.matches('[data-action="older"]');
      historyPages.set(target.key, {...page, ...target, items: older ? [...page.items, ...previous.items] : page.items});
      projectHistory();
      paint({forceAnchor: focusAnchor});
      if (!dialog.open && focusAnchor) {
        const area = body.querySelector(`[data-scroll="${pane}"]`);
        const focus = (area && route.message && messageNode(area, route.message)) ||
          (pane === 'thread' && body.querySelector('#comm-thread-title'));
        focus?.focus({preventScroll: true});
      } else if (continueButton) {
        const area = body.querySelector(`[data-scroll="${pane}"]`);
        const focus = area?.querySelector('[data-action="older"]') ||
          (area && page.items.length && messageNode(area, page.items.at(-1).id));
        focus?.focus({preventScroll: true});
      }
    } catch (failure) {
      if (controller.signal.aborted || lifetime.signal.aborted) return;
      if (failure.status === 409 && failure.code === 'resync_required') {
        void refresh({recover: true});
      } else if (failure.status === 404 && failure.code === 'not_found') {
        historyPages.set(target.key, {...target, missing: true});
        if (dialogMode !== 'search') closeDialog(false);
        projectHistory();
        paint();
      } else handleError(failure);
    } finally {
      if (previous) previous.loadingOlder = false;
    }
  }

  function updateLocation({force = false, focus = false, recover = false, reloadHistory = false, saveScroll = true} = {}) {
    if (!snapshot || !isCommunicationLocation(win.location.hash)) return;
    const entry = historyEntry();
    if (win.location.hash === base || (entry && entry.organizationId !== organizationId)) {
      writeLocation(scope.last || base + '/home', {replace: true, section: scope.section});
    } else if (recover && snapshot.history !== 'paged') {
      const allowed = authorizedHash(win.location.hash) || base + '/home';
      if (allowed !== win.location.hash) writeLocation(allowed, {replace: true, section: entry?.section});
    }
    if (!historyEntry()) writeLocation(win.location.hash, {replace: true});
    if (!force && currentHash === win.location.hash && route.section === historyEntry()?.section) return;
    const previousConversation = conversation;
    const previousThread = thread;
    const previousHash = currentHash;
    if (saveScroll) rememberScroll();
    const searchOpen = dialogMode === 'search' && currentHash === win.location.hash;
    if (!searchOpen) closeDialog(false);
    historyController?.abort();
    historyController = new win.AbortController();
    currentHash = win.location.hash;
    route = parseLocation(currentHash);
    route.section = historyEntry()?.section;
    route.directory = directory;
    conversation = route.id && route.kind !== 'compose' ? find(route.id, route.kind) : route.kind === 'home'
      ? find(scope.conversation) || snapshot.conversations[0] : null;
    const paged = snapshot.history === 'paged' && conversation;
    if (paged) {
      projectHistory();
      const controller = historyController;
      const moved = previousHash !== currentHash;
      const load = (pane, focusAnchor) => reloadHistory || !historyPage(pane)
        ? loadHistory(pane, controller, {focusAnchor: moved && focusAnchor}) : undefined;
      void Promise.resolve(load('conversation', Boolean(route.message && !route.thread)))
        .then(() => load('thread', true));
    } else thread = route.thread ? conversation?.messages.find(message => message.id === route.thread) : null;
    if (conversation && (!route.thread || thread)) {
      scope.conversation = conversation.id;
      const href = destination(conversation);
      scope.recent = [href, ...scope.recent.filter(item => item !== href)].slice(0, 8);
    }
    const allowed = authorizedHash(currentHash);
    if (allowed) {
      scope.last = allowed;
      scope.section = route.section;
    }
    scope.save();
    announce();
    paint({forceAnchor: currentHash !== previousHash, animateThread: thread && previousThread?.id !== thread.id});
    if (searchOpen) return;
    if (!focus && !previousHash && !thread && !route.message) return;
    if (previousThread && !thread && previousConversation?.id === conversation?.id) {
      const area = body.querySelector('.comm-conversation');
      const selector = lastThreadTrigger?.root === previousThread.id ? lastThreadTrigger.selector : '.comm-thread-link';
      const trigger = byId(selector, 'threadTrigger', previousThread.id, area || body);
      for (const candidate of [trigger, area && messageNode(area, previousThread.id)]) {
        candidate?.focus({preventScroll: true});
        if (doc.activeElement === candidate) return;
      }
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

  function go(hash, {replace = false, focusComposer = false} = {}) {
    if (hash !== win.location.hash) {
      const next = parseLocation(hash);
      const section = ['dm', 'compose'].includes(next.kind) && navSection(route) === 'home' ? 'home' : undefined;
      writeLocation(hash, {replace, from: currentHash, section});
    }
    updateLocation({focus: true});
    if (focusComposer) body.querySelector('textarea')?.focus({preventScroll: true});
  }

  function closeThread() {
    if (!thread || !conversation) return;
    const from = historyEntry()?.from;
    const origin = from && parseLocation(from);
    if (origin?.id === conversation.id && origin.kind === conversation.kind && !origin.thread) win.history.back();
    else go(destination(conversation), {replace: true});
  }

  function stepHistory(direction) {
    closeDialog();
    win.history.go(direction);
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

  function updateSearch({keepSelection = false} = {}) {
    const input = dialog.querySelector('input');
    const lastSelection = keepSelection ? searchOptions[searchIndex]?.href : null;
    const direct = dialog.querySelector('form').dataset.direct === 'true';
    const candidates = snapshot.conversations.filter(item => !direct || item.kind === 'dm')
      .map(item => ({...item, href: destination(item)}));
    if (direct) {
      const addressed = new Set(candidates.filter(item => item.members.length === 2)
        .flatMap(item => item.members.map(member => member.id)));
      for (const item of snapshot.recipients || []) {
        if (!addressed.has(item.id)) candidates.push({...item, href: preview(item.id)});
      }
    }
    searchOptions = filterDestinations(candidates, input.value);
    if (!input.value.trim()) {
      const recents = scope.recent.map(href => searchOptions.find(item => item.href === href)).filter(Boolean);
      searchOptions = [...recents, ...searchOptions.filter(item => !recents.includes(item))];
    }
    searchOptions = searchOptions.slice(0, 12);
    searchIndex = -1;
    dialog.querySelector('#comm-results').innerHTML = searchOptions.map((item, index) => `
      <a role="option" tabindex="-1" aria-selected="false" id="comm-option-${index}" href="${esc(item.href)}">
        <span aria-hidden="true">${item.kind !== 'channel' ? icon('chat') : item.visibility === 'private' ? icon('lock') : '#'}</span>
        <span>${esc(item.name)}</span> ${channelStatus(item) ? `<small class="comm-channel-status">${channelStatus(item)}</small>` : ''}
      </a>`).join('') || '<p class="comm-empty">Nenhum destino encontrado.</p>';
    input.setAttribute('aria-expanded', String(searchOptions.length > 0));
    input.removeAttribute('aria-activedescendant');
    const retained = searchOptions.findIndex(item => item.href === lastSelection);
    if (retained >= 0) selectSearch(retained);
    else if (searchOptions.length && input.value.trim()) selectSearch(0);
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
      const historyKeys = mac ? ['Meta+[', 'Meta+]'] : ['Alt+ArrowLeft', 'Alt+ArrowRight'];
      openDialog('menu', 'Mais', `<div class="comm-options"><a href="${base}/directory/channels">${icon('group')}Diretório</a>
      <a href="${base}/drafts">${icon('edit')}Rascunhos</a>
      <button type="button" data-action="history-back" aria-keyshortcuts="${historyKeys[0]}">Voltar no histórico</button>
      <button type="button" data-action="history-forward" aria-keyshortcuts="${historyKeys[1]}">Avançar no histórico</button></div>`, trigger);
    } else if (action === 'create') {
      if (snapshot.role === 'viewer' || snapshot.capabilities?.post === false) return;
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
    if (pending || snapshot?.role === 'viewer' || snapshot?.capabilities?.[{'message.post': 'post', 'thread.reply': 'reply', 'reaction.set': 'react'}[operation]] === false) return;
    const fingerprint = JSON.stringify([operation, target, payload, expectedRevision]);
    const intentScope = draft || JSON.stringify(target);
    const savedIntent = scope.intents.get(intentScope);
    const key = savedIntent?.fingerprint === fingerprint ? savedIntent.key : win.crypto.randomUUID();
    const attempt = {draft};
    const version = accessVersion;
    const release = () => {
      if (pending !== attempt) return;
      pending = null;
      if (draft) {
        const form = byId('form[data-draft]', 'draft', draft);
        if (form) {
          form.querySelector('textarea').readOnly = false;
          form.querySelector('button[type="submit"]').disabled = false;
        }
      }
      trigger?.removeAttribute('aria-busy');
    };
    if (draft) {
      trigger.disabled = true;
      trigger.form.querySelector('textarea').readOnly = true;
    } else trigger?.setAttribute('aria-busy', 'true');
    scope.intents.set(intentScope, {fingerprint, key, target});
    pending = attempt;
    const sentFrom = currentHash;
    const insideThread = Boolean(trigger?.closest('.comm-thread'));
    announce('Enviando…');
    try {
      const result = await request(url('commands/' + operation), {
        method: 'POST', signal: lifetime.signal, body: {target, payload, expected_revision: expectedRevision, idempotency_key: key}
      });
      if (lifetime.signal.aborted || version !== accessVersion) return;
      if (result.organization.id !== organizationId) throw new Error('A projeção pertence a outro espaço.');
      refreshVersion++;
      scope.intents.delete(intentScope);
      if (draft) scope.drafts.delete(draft);
      const editor = doc.activeElement.matches?.('.comm-composer textarea') ? doc.activeElement : null;
      const focusedDraft = editor?.form.dataset.draft;
      const selection = editor ? [editor.selectionStart, editor.selectionEnd] : null;
      rememberScroll();
      acceptSnapshot(result);
      watchEvents(result);
      conversation = conversation && find(conversation.id, conversation.kind);
      thread = thread && conversation?.messages.find(message => message.id === thread.id);
      release();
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
      if (lifetime.signal.aborted || version !== accessVersion) return;
      const missing = failure.status === 404 && !pilotDisabled(failure);
      const conflict = failure.status === 409;
      if (missing || conflict) {
        await refresh({recover: true});
        if (!lifetime.signal.aborted && version === accessVersion && snapshot) announce(missing ?
          'O recurso solicitado não está disponível. A conversa foi atualizada.' :
          'A conversa mudou. Confira a versão atual e tente novamente.', true);
      } else handleError(failure);
    } finally {
      release();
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
      if (target.classList.contains('comm-mobile-back')) {
        if (historyEntry()?.from === target.hash) win.history.back();
        else go(target.hash, {replace: true});
        return;
      }
      if (target.dataset.threadTrigger) {
        const selector = dialog.contains(target) ? '.comm-mobile-message-menu button' :
          target.classList.contains('comm-thread-link') ? '.comm-thread-link' : '.comm-message-actions a';
        lastThreadTrigger = {root: target.dataset.threadTrigger, selector};
      }
      go(target.hash, {
        focusComposer: dialog.contains(target) && dialog.querySelector('form')?.dataset.direct === 'true'
      });
      return;
    }
    const action = target.dataset.action;
    switch (action) {
      case 'retry': void refresh(); break;
      case 'search': showSearch(target); break;
      case 'older': void loadHistory(target.dataset.pane, historyController, {older: true}); break;
      case 'new-dm': showSearch(dialogTrigger, true); break;
      case 'more': case 'create': case 'members': case 'channel-menu': showMenu(action, dialog.contains(target) ? dialogTrigger : target); break;
      case 'about': openDialog('about', 'Sobre a conversa', `<p class="comm-about">${esc(conversation.topic || conversation.name)}</p>`, dialogTrigger); break;
      case 'close-dialog': closeDialog(); break;
      case 'close-thread': closeThread(); break;
      case 'history-back': stepHistory(-1); break;
      case 'history-forward': stepHistory(1); break;
      case 'message-menu': {
        const id = target.dataset.message;
        openDialog('menu', 'Ações da mensagem', `<div class="comm-options">${snapshot.role === 'viewer' || snapshot.capabilities?.react === false ? '' : `<button type="button" data-action="emoji">${icon('plus')}Adicionar reação</button>`}
          ${target.dataset.canThread === 'true' ? `<a data-thread-trigger="${esc(id)}" href="${destination(conversation)}?thread=${encodeURIComponent(id)}">${icon('chat')}${snapshot.role === 'viewer' || snapshot.capabilities?.reply === false ? 'Abrir thread' : 'Responder na thread'}</a>` : ''}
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
    if (target.id === 'comm-directory-query' || target.id === 'comm-directory-type') {
      directory[target.id === 'comm-directory-query' ? 'query' : 'type'] = target.value;
      body.querySelector('.comm-aux-list').innerHTML = directoryRows(snapshot.conversations, directory);
      return;
    }
    const key = target.closest('form')?.dataset.draft;
    if (!key) return;
    if (target.value) scope.drafts.set(key, target.value);
    else scope.drafts.delete(key);
    scope.save();
  }

  function onSubmit(event) {
    event.preventDefault();
    const form = event.target;
    if (form.classList.contains('comm-search-form')) {
      const choice = searchOptions[searchIndex];
      if (choice) go(choice.href, {focusComposer: form.dataset.direct === 'true'});
      else if (form.dataset.direct !== 'true') go(base + '/search?' + new URLSearchParams({q: form.querySelector('input').value}));
      return;
    }
    if (form.hasAttribute('data-preview')) return;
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
    const historyKey = event.metaKey && !event.ctrlKey && !event.altKey ? ['[', ']'] :
      event.altKey && !event.metaKey && !event.ctrlKey ? ['ArrowLeft', 'ArrowRight'] : [];
    const direction = historyKey.indexOf(key);
    if (snapshot && !event.shiftKey && direction >= 0 && !dialog.open && !target.matches?.('textarea, input, [contenteditable="true"]')) {
      event.preventDefault();
      stepHistory(direction === 0 ? -1 : 1);
      return;
    }
    if (dialogMode === 'search' && target.id === 'comm-locator-input' && (key === 'ArrowDown' || key === 'ArrowUp')) {
      event.preventDefault();
      selectSearch(key === 'ArrowDown' ? searchIndex + 1 : searchIndex < 0 ? searchOptions.length - 1 : searchIndex - 1);
    } else if (key === 'Enter' && !event.shiftKey && target.matches?.('.comm-composer:not([data-preview]) textarea')) {
      event.preventDefault();
      target.form.requestSubmit();
    } else if (target.matches?.('.comm-message') && (key === 'ArrowUp' || key === 'ArrowDown')) {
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
  root.addEventListener('change', event => {
    if (event.target.id === 'comm-directory-type') onInput(event);
  });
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
      stopEvents();
      resetHistory();
      lifetime.abort();
      win.removeEventListener('hashchange', onLocation);
      win.removeEventListener('popstate', onLocation);
      win.removeEventListener('keydown', onKey);
      closeDialog(false);
      root.remove();
    }
  };
}
