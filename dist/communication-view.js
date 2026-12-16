import {escapeHTML as esc, icon} from './ui.js';

const base = '#communication';
export const destination = conversation => `${base}/${conversation.kind}/${encodeURIComponent(conversation.id)}`;
export const navSection = route => route.section || (['dm', 'compose'].includes(route.kind) ? 'dms' : route.kind === 'channel' ? 'home' : route.kind);
const channelType = conversation => conversation.archived ? 'archived' : conversation.visibility;
const channelTypes = {public: 'Público', private: 'Privado', archived: 'Arquivado'};
export const channelStatus = conversation => conversation.kind === 'channel' ? channelTypes[channelType(conversation)] : undefined;
const canCompose = snapshot => snapshot.role !== 'viewer' && snapshot.capabilities?.post !== false;
const name = conversation => (conversation.kind === 'channel' ? '# ' : '') + conversation.name;
const initials = name => name.trim().split(/\s+/).slice(0, 2).map(part => part[0]).join('');
const tone = actor => [...String(actor.id)].reduce((sum, char) => sum + char.charCodeAt(0), 0) % 5;
const avatar = actor => `<span class="comm-avatar" data-tone="${tone(actor)}" aria-hidden="true">${esc(initials(actor.name))}</span>`;
const button = (action, label, glyph, extra = '') => `<button class="comm-icon" type="button" data-action="${action}" aria-label="${label}" title="${label}" ${extra}>${icon(glyph)}</button>`;
const link = (href, label, glyph, current = false) => `<a href="${esc(href)}"${current ? ' aria-current="page"' : ''}>${icon(glyph)}<span>${esc(label)}</span></a>`;

function top(snapshot, route, shortcut) {
  const section = navSection(route);
  const moreCurrent = !['home', 'dms', 'activity'].includes(section);
  return `<header class="comm-top">
    <a class="comm-space" href="${base}/home" title="Início de Comunicação">
      <span class="comm-space-icon">${icon('chat')}</span><span><strong>${esc(snapshot.organization.name)}</strong><small>Comunicação</small></span>
    </a>
    <nav class="comm-destinations" aria-label="Destinos de Comunicação">
      ${link(base + '/home', 'Início', 'overview', section === 'home')}
      ${link(base + '/dms', 'Diretas', 'chat', section === 'dms')}
      ${link(base + '/activity', 'Atividade', 'bell', section === 'activity')}
      <button type="button" data-action="more" aria-haspopup="dialog" ${moreCurrent ? 'aria-current="page"' : ''}>${icon('more')}<span>Mais</span></button>
    </nav>
    <div class="comm-search" role="search" aria-label="Busca de Comunicação">
      <button type="button" data-action="search" aria-label="Buscar em Comunicação (${shortcut})" aria-haspopup="dialog">
        ${icon('search')}<span>Buscar em Comunicação</span><kbd>${shortcut}</kbd>
      </button>
    </div>
    ${canCompose(snapshot) ? button('create', 'Criar', 'plus', 'aria-haspopup="dialog"') : ''}
    <span class="comm-self" title="${esc(snapshot.actor.name)}">${avatar(snapshot.actor)}</span>
  </header>`;
}

function sidebarRow(conversation, current) {
  const {kind, unread_from, mention_count} = conversation;
  const unread = Boolean(unread_from);
  return `<li><a class="comm-side-row" href="${destination(conversation)}" ${current ? 'aria-current="page"' : ''} data-unread="${unread}">
    <span class="comm-destination-icon" aria-hidden="true">${kind === 'channel' ? '#' : avatar(conversation.members.find(member => member.name === conversation.name) || conversation.members[0] || conversation)}</span>
    <span class="comm-side-name">${esc(conversation.name)}</span>
    ${unread ? '<span class="comm-dot" aria-hidden="true"></span><span class="comm-sr">, não lida</span>' : ''}
    ${mention_count ? `<span class="comm-badge" aria-label="${Number(mention_count)} menções">${Number(mention_count)}</span>` : ''}
  </a></li>`;
}

function sidebar(snapshot, route, conversation, drafts) {
  const section = navSection(route);
  const list = kind => snapshot.conversations.filter(item => item.kind === kind)
    .map(item => sidebarRow(item, item.id === conversation?.id)).join('');
  const unread = snapshot.conversations.filter(item => item.unread_from).length;
  return `<aside class="comm-sidebar" aria-label="Navegação de conversas">
    <div class="comm-sidebar-head"><h2>${section === 'dms' ? 'Diretas' : 'Início'}</h2>${canCompose(snapshot) ? button('create', 'Criar', 'plus', 'aria-haspopup="dialog"') : ''}</div>
    <div class="comm-sidebar-scroll" data-scroll="sidebar">
      <nav aria-label="Conversas">
        ${section === 'dms' ? '' : `<div class="comm-shortcuts">
          ${link(base + '/threads', 'Threads', 'chat', section === 'threads')}
          <a href="${base}/unread"${section === 'unread' ? ' aria-current="page"' : ''}>${icon('list')}<span>Não lidas</span>${unread ? `<small>${unread}</small>` : ''}</a>
          <a href="${base}/drafts"${section === 'drafts' ? ' aria-current="page"' : ''}>${icon('edit')}<span>Rascunhos</span>${drafts.size ? `<small>${drafts.size}</small>` : ''}</a>
          ${link(base + '/directory/channels', 'Diretório', 'group', section === 'directory')}
        </div>
        <section class="comm-side-section"><h3>Canais</h3><ul>${list('channel')}</ul></section>`}
        <section class="comm-side-section"><h3>Mensagens diretas</h3><ul>${list('dm')}</ul></section>
      </nav>
    </div>
  </aside>`;
}

function reactionChip(message, reaction, root, readOnly) {
  return `<button class="comm-reaction" type="button" data-action="react" data-message="${esc(message.id)}" data-root="${esc(root || '')}"
    data-emoji="${esc(reaction.emoji)}" ${readOnly ? 'disabled' : ''} aria-pressed="${Boolean(reaction.active)}" aria-label="Reação ${esc(reaction.emoji)}, ${Number(reaction.count)}">
    <span>${esc(reaction.emoji)}</span><span>${Number(reaction.count)}</span>
  </button>`;
}

function messageMarkup(message, conversation, {thread, anchor, showReplies = true, compact = false, first = false} = {}) {
  const replies = message.replies || [];
  const replyCount = message.reply_count ?? replies.length;
  const canThread = showReplies && (!conversation._readOnlyReply || replyCount > 0);
  const threadLabel = conversation._readOnlyReply ? 'Abrir thread' : 'Responder na thread';
  const threadLink = `${destination(conversation)}?thread=${encodeURIComponent(message.id)}`;
  const count = replyCount === 1 ? '1 resposta' : `${replyCount} respostas`;
  const lastReplyTime = message.last_reply_time || replies.at(-1)?.time;
  return `<article class="comm-message${message.mention ? ' comm-mention' : ''}${compact ? ' comm-grouped' : ''}"
    data-message-id="${esc(message.id)}" tabindex="${first ? '0' : '-1'}" ${anchor === message.id ? 'data-anchored' : ''} aria-label="${esc(message.author.name)} · ${esc(message.time)}">
    ${compact ? `<time class="comm-group-time">${esc(message.time)}</time>` : avatar(message.author)}
    <div class="comm-message-body">
      ${compact ? '' : `<header><strong>${esc(message.author.name)}</strong> <time>${esc(message.time)}</time>
        ${message.mention ? '<span class="comm-mention-label">Menção a você</span>' : ''}</header>`}
      <p>${esc(message.text)}</p>
      <div class="comm-reactions">${(message.reactions || []).map(reaction => reactionChip(message, reaction, thread, conversation._readOnlyReaction)).join('')}</div>
      ${showReplies && replyCount ? `<a class="comm-thread-link" data-thread-trigger="${esc(message.id)}" href="${threadLink}">
        ${replies.length ? `<span class="comm-facepile">${[...new Map(replies.map(reply => [reply.author.id, reply.author])).values()].slice(0, 3).map(avatar).join('')}</span>` : ''}
        <strong>${count}</strong>${lastReplyTime ? `<span>Última às ${esc(lastReplyTime)}</span>` : ''}
      </a>` : ''}
    </div>
    <div class="comm-message-actions">
      ${conversation._readOnlyReaction ? '' : button('emoji', 'Adicionar reação', 'plus', `data-message="${esc(message.id)}" data-root="${esc(thread || '')}" aria-haspopup="dialog"`)}
      ${canThread ? `<a class="comm-icon" data-thread-trigger="${esc(message.id)}" href="${threadLink}" title="${threadLabel}" aria-label="${threadLabel}">${icon('chat')}</a>` : ''}
    </div>
    ${canThread || !conversation._readOnlyReaction ? `<div class="comm-mobile-message-menu">
      ${button('message-menu', 'Ações da mensagem', 'more',
        `data-message="${esc(message.id)}" data-thread-trigger="${esc(message.id)}" data-root="${esc(thread || '')}" data-can-thread="${canThread}" aria-haspopup="dialog"`)}
    </div>` : ''}
  </article>`;
}

function grouped(previous, message, unread) {
  if (!previous || unread || previous.mention || message.mention || previous.author.id !== message.author.id || previous.day !== message.day) return false;
  const minutes = value => {
    const [hour, minute] = value.split(':').map(Number);
    return hour * 60 + minute;
  };
  const interval = minutes(message.time) - minutes(previous.time);
  return interval >= 0 && interval <= 5;
}

const draftKey = (conversation, root) => root ? `${conversation.id}/${root.id}` :
  conversation.kind === 'compose' ? destination(conversation) : conversation.id;
export {draftKey};

function composer(conversation, root, drafts, pending) {
  const key = draftKey(conversation, root);
  if (root ? conversation._readOnlyReply : conversation._readOnly) {
    const reason = conversation.archive_reason ? ' ' + esc(conversation.archive_reason) : '';
    const detail = conversation.archived ? 'Este canal está arquivado.' + reason :
      conversation._viewer ? 'Você tem acesso somente para leitura.' : 'O envio ainda está indisponível.';
    return `<p class="comm-reading-state">${detail}</p>`;
  }
  const busy = pending === key;
  const preview = conversation.kind === 'compose';
  const placeholder = root ? 'Responder na thread' : conversation.kind === 'channel' ? `Mensagem em #${conversation.name}` : `Mensagem para ${conversation.name}`;
  return `<form class="comm-composer" data-draft="${esc(key)}" ${preview ? 'data-preview' : ''}>
    <label class="comm-sr" for="${root ? 'comm-reply' : 'comm-message'}">${esc(placeholder)}</label>
    <textarea maxlength="4000" rows="1" placeholder="${esc(placeholder)}" id="${root ? 'comm-reply' : 'comm-message'}" required ${busy ? 'readonly' : ''} ${preview ? 'aria-describedby="comm-preview-detail"' : ''}>
${esc(drafts.get(key) || '')}</textarea>
    <footer>${preview ? '' : '<span class="comm-compose-hint"><kbd>Shift</kbd> + <kbd>Enter</kbd> para quebrar linha</span>'}
      <button class="comm-send" type="submit" aria-label="${root ? 'Enviar resposta' : 'Enviar mensagem'}" ${busy || preview ? 'disabled' : ''}>${icon('arrow')}<span>Enviar</span></button>
    </footer>
  </form>`;
}

function backLink(route) {
  return `<a class="comm-icon comm-mobile-back" href="${base}/${navSection(route) === 'dms' ? 'dms' : 'home'}" aria-label="Voltar às conversas">${icon('arrow')}</a>`;
}

const older = (pane, label) => `<button class="comm-history-older" type="button" data-action="older" data-pane="${pane}">${label}</button>`;

function conversationPane(conversation, route, drafts, pending) {
  let day;
  const tab = route.tab;
  const unreadFrom = conversation.unread_from;
  const channelType = channelStatus(conversation);
  const messages = conversation.messages.map((message, index) => {
    const newDay = index === 0 || message.day !== day;
    day = message.day;
    const unread = message.id === unreadFrom;
    return `${newDay && day ? `<div class="comm-divider comm-day"><span>${esc(day)}</span></div>` : ''}
      ${unread ? '<div class="comm-divider comm-unread" data-unread-divider><span>Novas mensagens</span></div>' : ''}
      ${messageMarkup(message, conversation, {anchor: !route.thread && route.message, compact: grouped(conversation.messages[index - 1], message, unread), first: index === 0})}`;
  }).join('');
  return `<section class="comm-conversation" aria-labelledby="comm-conversation-title">
    <header class="comm-conversation-head">
      ${backLink(route)}
      <div class="comm-conversation-identity">
        ${conversation.kind === 'channel' ? '<span class="comm-hash" aria-hidden="true">#</span>' : ''}
        <div><div class="comm-conversation-title"><h2 id="comm-conversation-title" tabindex="-1">${esc(conversation.name)}</h2>
        ${channelType ? `<span class="comm-channel-status">${channelType}</span>` : ''}</div>
        ${conversation.topic ? `<p>${esc(conversation.topic)}</p>` : ''}</div>
      </div>
      <button class="comm-member-button" type="button" data-action="members" aria-haspopup="dialog" aria-label="Ver membros, ${conversation.members.length}">
        <span class="comm-facepile">${conversation.members.slice(0, 3).map(avatar).join('')}</span><span>${conversation.members.length}</span>
      </button>
      ${button('channel-menu', 'Opções da conversa', 'more', 'aria-haspopup="dialog"')}
    </header>
    <nav class="comm-tabs" aria-label="Abas da conversa">
      ${[['messages', 'Mensagens', 'chat'], ['pins', 'Fixadas', 'check'], ['links', 'Links', 'link']].map(([id, label, glyph]) =>
        link(destination(conversation) + (id === 'messages' ? '' : '?tab=' + id), label, glyph, tab === id)).join('')}
    </nav>
    ${tab === 'messages' ? `<div class="comm-timeline" data-scroll="conversation" role="region" aria-label="Histórico de mensagens">
      ${conversation.historyCursor ? older('conversation', 'Mensagens anteriores') : ''}
      ${messages || `<p class="comm-empty">${conversation.historyLoading ? 'Carregando mensagens…' : 'Esta conversa ainda está vazia.'}</p>`}
    </div>${composer(conversation, null, drafts, pending)}` : '<p class="comm-empty">Esta aba está indisponível na prévia.</p>'}
  </section>`;
}

function composePane(recipient, route, drafts, readOnly) {
  return `<section class="comm-conversation" aria-labelledby="comm-conversation-title">
    <header class="comm-conversation-head">
      ${backLink(route)}
      <h2 id="comm-conversation-title" tabindex="-1">Nova mensagem para ${esc(recipient.name)}</h2>
    </header>
    <div class="comm-timeline">
      <p class="comm-empty" id="comm-preview-detail">O envio para um novo destinatário está indisponível na prévia.</p>
    </div>
    ${composer({...recipient, kind: 'compose', _readOnly: readOnly}, null, drafts)}
  </section>`;
}

function threadPane(conversation, root, route, drafts, pending, animate) {
  const replyCount = root.reply_count ?? root.replies.length;
  return `<section class="comm-thread" aria-labelledby="comm-thread-title" ${animate ? "data-enter" : ""}>
    <header class="comm-thread-head">
      ${button('close-thread', 'Voltar à conversa', 'arrow')}
      <h2 id="comm-thread-title" tabindex="-1">Thread</h2>
      ${button('close-thread', 'Fechar thread', 'close')}
    </header>
    <div class="comm-timeline" data-scroll="thread" role="region" aria-label="Mensagens da thread">
      ${messageMarkup(root, conversation, {showReplies: false, first: true})}
      <div class="comm-divider comm-reply-count"><span>${replyCount} ${replyCount === 1 ? 'resposta' : 'respostas'}</span></div>
      ${root.historyCursor ? older('thread', 'Respostas anteriores') : ''}
      ${root.replies.map(reply => messageMarkup(reply, conversation, {thread: root.id, anchor: route.message, showReplies: false})).join('')}
    </div>
    ${composer(conversation, root, drafts, pending)}
  </section>`;
}

function auxiliary(snapshot, route, missing, drafts) {
  const conversations = snapshot.conversations;
  const labels = {activity: 'Atividade', dms: 'Diretas', threads: 'Threads', unread: 'Não lidas', drafts: 'Rascunhos', directory: 'Diretório', search: 'Resultados'};
  const feed = snapshot.feed?.[route.kind];
  const items = feed ? feed.flatMap(item => {
    const conversation = conversations.find(row => row.id === item.conversation_id);
    if (!conversation) return [];
    const activity = route.kind === 'activity';
    return [{href: destination(conversation) + (activity ? '?message=' : '?thread=') + encodeURIComponent(item.message_id),
      label: activity ? `Menção de ${item.author} · ${name(conversation)}` : name(conversation), detail: item.text}];
  }) : route.kind === 'activity' ? conversations.flatMap(conversation => (conversation.messages || []).filter(message => message.mention).map(message => ({
    href: destination(conversation) + '?message=' + encodeURIComponent(message.id), label: `Menção de ${message.author.name} · ${name(conversation)}`, detail: message.text
  }))) : route.kind === 'threads' ? conversations.flatMap(conversation => (conversation.messages || []).filter(message => message.replies.length).map(message => ({
    href: destination(conversation) + '?thread=' + encodeURIComponent(message.id), label: name(conversation), detail: message.text
  }))) : selectDestinations(conversations, route, drafts).map(conversation => ({
    href: destination(conversation), label: name(conversation),
    status: ['directory', 'search'].includes(route.kind) ? channelStatus(conversation) : undefined,
    detail: route.kind === 'drafts' ? drafts.get(conversation.id) : conversation.topic
  }));
  if (route.kind === 'drafts') {
    for (const recipient of snapshot.recipients || []) {
      const href = destination({...recipient, kind: 'compose'});
      if (drafts.has(href)) items.push({href, label: recipient.name, detail: drafts.get(href)});
    }
  }
  return `<section class="comm-auxiliary" aria-labelledby="comm-aux-title">
    <header class="comm-conversation-head"><h2 id="comm-aux-title" tabindex="-1">${missing ? 'Conversa indisponível' : labels[route.kind] || 'Início'}</h2></header>
    ${route.kind === 'directory' ? `<div class="comm-directory-controls" role="search" aria-label="Filtrar canais">
      <label for="comm-directory-query">Buscar canais</label>
      <input id="comm-directory-query" type="search" placeholder="Nome ou descrição" value="${esc(route.directory?.query || '')}">
      <label for="comm-directory-type">Tipo de canal</label>
      <select id="comm-directory-type"><option value="">Todos</option>${Object.entries(channelTypes).map(([type, label]) =>
        `<option value="${type}" ${route.directory?.type === type ? 'selected' : ''}>${label}</option>`).join('')}</select>
    </div>` : ''}
    <div data-scroll="auxiliary" class="comm-aux-list">
      ${missing ? `<a class="comm-text-link" href="${base}/home">Voltar a Início</a>` :
        route.kind === 'directory' ? directoryRows(conversations, route.directory) : auxiliaryRows(items, route.kind === 'search' ? 'Nenhum destino encontrado.' : 'Nenhum item para exibir.')}
    </div>
  </section>`;
}

function auxiliaryRows(items, empty) {
  return items.length ? items.map(item => `<a href="${esc(item.href)}"><strong>${esc(item.label)}${item.status ? ` <small class="comm-channel-status">${item.status}</small>` : ''}</strong>${item.detail ? `<span>${esc(item.detail)}</span>` : ''}${icon('chevron')}</a>`).join('') :
    `<p class="comm-empty">${empty}</p>`;
}

export function directoryRows(conversations, {query = '', type = ''} = {}) {
  const channels = conversations.filter(item => item.kind === 'channel' && (!type || channelType(item) === type));
  return auxiliaryRows(filterDestinations(channels, query, true).map(item => ({
    href: destination(item), label: name(item), status: channelStatus(item), detail: item.topic
  })), 'Nenhum canal encontrado.');
}

export function filterDestinations(conversations, query, includeTopic = false) {
  const normalize = value => value.toLocaleLowerCase('pt-BR').normalize('NFD').replace(/\p{Diacritic}/gu, '');
  const term = normalize(query.trim().replace(/^#\s*/, ''));
  return conversations.filter(conversation => normalize(conversation.name).includes(term) ||
    (includeTopic && normalize(conversation.topic || '').includes(term)));
}

function selectDestinations(conversations, route, drafts) {
  switch (route.kind) {
    case 'dms': return conversations.filter(item => item.kind === 'dm');
    case 'search': return filterDestinations(conversations, route.query);
    case 'unread': return conversations.filter(item => item.unread_from);
    case 'drafts': return conversations.filter(item => drafts.has(item.id));
    default: return [];
  }
}

export function renderCommunication(snapshot, route, {conversation, composingFor, thread, missing, drafts, pending, shortcut, animateThread}) {
  const readOnly = snapshot.role === 'viewer';
  if (conversation) {
    const blocked = readOnly || conversation.archived;
    conversation = {...conversation, _viewer: readOnly,
      _readOnly: blocked || snapshot.capabilities?.post === false,
      _readOnlyReply: blocked || snapshot.capabilities?.reply === false,
      _readOnlyReaction: blocked || snapshot.capabilities?.react === false};
  }
  return `${top(snapshot, route, shortcut)}
    <div class="comm-grid" data-view="${route.kind}" ${thread ? 'data-thread' : ''}>
      ${sidebar(snapshot, route, conversation, drafts)}
      ${composingFor ? composePane(composingFor, route, drafts, readOnly || snapshot.capabilities?.post === false) :
        conversation ? conversationPane(conversation, route, drafts, pending) : auxiliary(snapshot, route, missing, drafts)}
      ${thread ? threadPane(conversation, thread, route, drafts, pending, animateThread) : ''}
    </div>`;
}

export function dialogHeading(title) {
  return `<header class="comm-dialog-head"><h2 id="comm-dialog-title">${esc(title)}</h2>${button('close-dialog', 'Fechar', 'close')}</header>`;
}

export function memberRows(members) {
  return members.map(member => {
    const profiles = member.kind === 'hermes'
      ? members.filter(peer => peer.name === member.name && peer.profile_id === member.profile_id) : [];
    const binding = profiles.length > 1 ? ' · ' + member.binding_id.slice(-8) : '';
    return `<li>${avatar(member)}<span>${esc(member.name)}${member.kind === 'hermes' ?
      `<small class="comm-member-detail">${esc('Agente · ' + member.profile_id + binding)}</small>` : ''}</span></li>`;
  }).join('');
}
