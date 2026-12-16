import assert from 'node:assert/strict';
import test from 'node:test';
import {JSDOM} from 'jsdom';
import {communicationSession, mountCommunication} from '../dist/communication.js';

const person = {id: 'person', name: 'Lia Martins'};
const channel = '#communication/channel/geral';
const thread = channel + '?thread=root';
const home = '#communication/home';
const tick = () => new Promise(resolve => setImmediate(resolve));
const deferred = () => {
  let resolve;
  const promise = new Promise(settle => { resolve = settle; });
  return {promise, resolve};
};

function payload(organization = 'org-a') {
  return {
    organization: {id: organization, name: organization === 'org-a' ? 'Estúdio A' : 'Estúdio B'},
    actor: person,
    recipients: [{id: 'caio', name: 'Caio Mendes'}, {id: 'marina-person', name: 'Marína'}],
    conversations: [
      {id: 'geral', kind: 'channel', name: 'geral', topic: 'Um lugar para conversar', members: [person],
        revision: 2, unread_from: 'root', mention_count: 1, messages: [
          {id: 'root', author: person, day: 'Hoje', time: '09:20', mention: true, revision: 4, text: '<img src=x onerror=alert(1)>', replies: [], reactions: []}
        ]},
      {id: 'marina', kind: 'dm', name: 'Marína', topic: 'Conversa direta', members: [person, {id: 'marina-person', name: 'Marína'}], revision: 1, messages: []}
    ]
  };
}

function harness(hash = channel) {
  const {window} = new JSDOM('<main></main>', {url: 'https://doers.test/' + hash});
  const {document} = window;
  const host = document.querySelector('main');
  const session = communicationSession(window);
  const find = selector => document.querySelector(selector);
  const key = (target, value, options) => target.dispatchEvent(new window.KeyboardEvent('keydown', {key: value, bubbles: true, cancelable: true, ...options}));
  const write = (input, value) => {
    input.value = value;
    input.dispatchEvent(new window.Event('input', {bubbles: true}));
  };
  const open = (request, options = {}) => {
    const organizationId = options.organizationId || 'org-a';
    return mountCommunication(host, {organizationId, request, session: session.forActor(organizationId, person.id), ...options});
  };
  return {window, document, host, session, find, key, write, open};
}

test('localizador, criação, histórico e retorno de foco mantêm o rascunho e o texto escapado', async () => {
  const {window, document, find, key, write, open} = harness();
  const module = open(async () => payload());
  try {
    await tick();
    assert.equal(find('article p').textContent, '<img src=x onerror=alert(1)>');
    assert.equal(find('article img'), null);
    assert(find('[data-unread-divider]'));
    assert.equal(find('.comm-side-row[aria-current="page"]').dataset.unread, 'true');
    const compose = find('textarea');
    write(compose, 'Meu rascunho');
    compose.focus();
    key(compose, 'k', {ctrlKey: true, isComposing: true});
    assert.equal(find('dialog').open, false);
    key(compose, 'k', {metaKey: true});
    assert.equal(find('dialog').open, true);
    assert.equal(document.activeElement.id, 'comm-locator-input');
    key(document.activeElement, 'Escape');
    assert.equal(document.activeElement, compose);
    find('.comm-top [data-action="create"]').click();
    find('[data-action="new-dm"]').click();
    const input = find('#comm-locator-input');
    write(input, 'MARINA');
    assert.equal(input.getAttribute('aria-activedescendant'), 'comm-option-0');
    input.form.requestSubmit();
    assert.equal(window.location.hash, '#communication/dm/marina');
    window.history.replaceState(null, '', channel);
    window.dispatchEvent(new window.PopStateEvent('popstate'));
    assert.equal(find('textarea').value, 'Meu rascunho');
  } finally {
    module.destroy();
    window.close();
  }
});

function typedChannels() {
  const result = payload();
  const [general] = result.conversations;
  general.visibility = 'public';
  result.conversations.push(
    {...general, id: 'criacao', name: 'Criação', visibility: 'private'},
    {...general, id: 'arquivo', name: 'Criação 2025', archived: true});
  return result;
}

test('localizador anuncia os tipos antes de escolher', async () => {
  const {document, find, write, open} = harness();
  const module = open(async () => typedChannels());
  try {
    await tick();
    find('[data-action="search"]').click();
    const input = find('#comm-locator-input');
    write(input, 'geral');
    assert.match(find('#comm-option-0').textContent, /geral\s+Público/);
    write(input, 'criação');
    assert.match(find('#comm-option-0').textContent, /Criação\s+Privado/);
    assert(find('#comm-option-0 svg'));
    assert.match(find('#comm-option-1').textContent, /Criação 2025\s+Arquivado/);
  } finally {
    module.destroy();
    document.defaultView.close();
  }
});

test('localizador preserva consulta, opção e foco durante o poll', async () => {
  const {document, find, write, key, open} = harness();
  const event = deferred();
  const result = typedChannels();
  result.gate_generation = 1;
  result.event_cursor = 'initial';
  let polls = 0;
  const module = open(url => url.includes('/events?') ? ++polls === 1 ? event.promise : new Promise(() => {}) : result);
  try {
    await tick();
    const trigger = find('[data-action="search"]');
    trigger.click();
    const input = find('#comm-locator-input');
    write(input, 'criação');
    key(input, 'ArrowDown');
    event.resolve({events: [{id: 'novo'}], cursor: 'updated', gate_generation: 1});
    await tick();
    assert.equal(find('dialog').open, true);
    assert.equal(document.activeElement, input);
    assert.equal(input.value, 'criação');
    assert.equal(input.getAttribute('aria-activedescendant'), 'comm-option-1');
    key(input, 'Escape');
    assert.equal(document.activeElement, trigger);
  } finally {
    module.destroy();
    document.defaultView.close();
  }
});

test('diretório filtra descrição e tipo, e o rodapé explica o arquivo para viewer', async () => {
  const {document, find, write, open} = harness('#communication/directory/channels');
  const result = payload();
  result.role = 'viewer';
  const [general] = result.conversations;
  general.visibility = 'public';
  result.conversations.push({...general, id: 'arquivo', name: 'Entregas 2025',
    topic: 'Relatório de vendas', archived: true, archive_reason: 'Ciclo concluído.'});
  const module = open(async () => result);
  try {
    await tick();
    write(find('#comm-directory-query'), 'relatorio');
    assert.equal(find('.comm-aux-list a').hash, '#communication/channel/arquivo');
    assert.equal(find('.comm-aux-list').textContent.includes('geral'), false);
    const filter = find('#comm-directory-type');
    filter.value = 'public';
    filter.dispatchEvent(new document.defaultView.Event('change', {bubbles: true}));
    assert.equal(find('.comm-aux-list a'), null);
    filter.value = 'archived';
    filter.dispatchEvent(new document.defaultView.Event('change', {bubbles: true}));
    find('.comm-aux-list a').click();
    assert.match(find('.comm-reading-state').textContent, /Este canal está arquivado. Ciclo concluído./);
  } finally {
    module.destroy();
    document.defaultView.close();
  }
});

test('troca de organização cancela requisição anterior e valida destino salvo com snapshot fresco', async () => {
  const {window, host, find, write, session, open} = harness();
  const late = deferred();
  let oldSignal;
  const old = open((_, options) => {
    oldSignal = options.signal;
    return late.promise;
  });
  old.destroy();
  assert.equal(oldSignal.aborted, true);
  session.forActor('org-b', person.id).last = '#communication/dm/marina';
  window.history.replaceState(null, '', '#communication');
  const orgB = open(async () => payload('org-b'), {organizationId: 'org-b'});
  try {
    await tick();
    late.resolve(payload());
    await tick();
    assert.match(host.textContent, /Estúdio B/);
    assert.doesNotMatch(host.textContent, /Estúdio A/);
    assert.equal(window.location.hash, '#communication/dm/marina');
    write(find('textarea'), 'Rascunho B');
    assert.equal(session.forActor('org-a', person.id).drafts.size, 0);
    assert.equal(session.forActor('org-b', person.id).drafts.get('marina'), 'Rascunho B');
    assert.equal(session.forActor('org-b', 'outro-ator').drafts.size, 0);
  } finally {
    orgB.destroy();
    window.close();
  }
});

test('503 conserva rascunho e chave da resposta; gate confirmado apaga o estado da organização', async () => {
  const {window, host, find, key, write, session, open} = harness(thread);
  const attempts = [];
  let contextStatus = 200;
  let commandStatus = 503;
  const failure = status => Object.assign(new Error('Indisponível'), {status, code: status === 404 ? 'module_disabled' : undefined});
  const gate = [];
  const module = open(async (url, options) => {
    if (options.method === 'POST') {
      attempts.push(options.body);
      if (commandStatus !== 200) throw failure(commandStatus);
      const result = payload();
      result.conversations[0].messages[0].replies.push({
        id: 'reply', author: person, time: '09:30', text: options.body.payload.text, revision: 1, replies: [], reactions: []
      });
      return result;
    }
    if (contextStatus !== 200) throw failure(contextStatus);
    return payload();
  }, {onPilotChange: enabled => gate.push(enabled)});
  try {
    await tick();
    const reply = find('#comm-reply');
    write(reply, 'Uma resposta');
    key(reply, 'Enter', {isComposing: true});
    key(reply, 'Enter', {shiftKey: true});
    assert.equal(attempts.length, 0);
    key(reply, 'Enter');
    await tick();
    assert.equal(find('textarea'), null);
    assert.match(host.textContent, /temporariamente indisponível/);
    find('[data-action="retry"]').click();
    await tick();
    assert.equal(find('#comm-reply').value, 'Uma resposta');
    commandStatus = 200;
    find('.comm-thread form').requestSubmit();
    await tick();
    assert.equal(attempts.length, 2);
    assert.deepEqual(attempts[0], attempts[1]);
    assert.deepEqual(attempts[0].expected_revision, {conversation: {id: 'geral', revision: 2}, root: {id: 'root', revision: 4}});
    assert.match(find('.comm-thread').textContent, /Uma resposta/);
    assert.equal(find('#comm-reply').value, '');
    write(find('#comm-reply'), 'Deve desaparecer');
    contextStatus = 404;
    await module.refresh();
    assert.equal(find('textarea'), null);
    assert.match(host.textContent, /Comunicação indisponível/);
    assert.equal(session.forActor('org-a', person.id).drafts.size, 0);
    assert.equal(gate.at(-1), false);
    assert.equal(communicationSession(window).forActor('org-a', person.id).drafts.size, 0);
  } finally {
    module.destroy();
    window.close();
  }
});

test('link explícito durante a consulta vence restauração e destino salvo valida raiz e âncora', async () => {
  const {window, find, session, open} = harness('#communication');
  const scope = session.forActor('org-a', person.id);
  scope.last = thread;
  const result = deferred();
  const view = open(() => result.promise, {restore: true});
  try {
    window.history.replaceState(null, '', '#communication/dm/marina');
    result.resolve(payload());
    await tick();
    assert.equal(window.location.hash, '#communication/dm/marina');
    assert.equal(find('#comm-conversation-title').textContent, 'Marína');
  } finally {
    view.destroy();
  }
  for (const [hash, messages, expected] of [
    [thread, [], channel],
    [thread + '&message=missing', payload().conversations[0].messages, thread],
    ['#communication/channel/removed', [], home]
  ]) {
    scope.last = hash;
    window.history.replaceState(null, '', '#communication');
    const restored = open(async () => {
      const result = payload();
      result.conversations[0].messages = messages;
      return result;
    });
    await tick();
    assert.equal(window.location.hash, expected);
    assert.notEqual(find('#comm-aux-title')?.textContent, 'Conversa indisponível');
    restored.destroy();
  }
  window.close();
});

test('uma nova montagem lê seleção e rascunhos da aba somente após projeção autorizada', async () => {
  const {window, session, host, find, write, open} = harness();
  const view = open(async () => payload());
  await tick();
  const text = '\nPrimeira linha\nSegunda linha  ';
  write(find('#comm-message'), text);
  find('.comm-destinations a[href$="/home"]').click();
  view.destroy();
  session.selectOrganization(person.id, 'org-a');
  const restored = communicationSession(window);
  const scope = restored.forActor('org-a', person.id);
  assert.equal(restored.selectedOrganization(person.id), 'org-a');
  assert.equal(restored.selectedOrganization('outro-ator'), undefined);
  assert.equal(restored.forActor('org-b', person.id).drafts.size, 0);
  assert.equal(restored.forActor('org-a', 'outro-ator').drafts.size, 0);
  const result = deferred();
  const reloaded = mountCommunication(host, {organizationId: 'org-a', request: () => result.promise, session: scope});
  try {
    assert.equal(find('textarea'), null);
    const snapshot = payload();
    snapshot.conversations.reverse();
    result.resolve(snapshot);
    await tick();
    assert.equal(find('.comm-side-row[aria-current="page"]').hash, channel);
    assert.equal(find('#comm-message').value, text);
    restored.clear();
    assert.equal(communicationSession(window).forActor('org-a', person.id).drafts.size, 0);
  } finally {
    reloaded.destroy();
    window.close();
  }
});

test('recusa após remontar editor libera a tentativa atual e permite reenviar', async () => {
  const {window, find, write, open} = harness();
  const pending = deferred();
  const attempts = [];
  const view = open(async (_, options) => {
    if (options.method !== 'POST') return payload();
    attempts.push(options.body);
    if (attempts.length === 1) {
      await pending.promise;
      throw Object.assign(new Error('Envio recusado.'), {status: 403});
    }
    return payload();
  });
  try {
    await tick();
    write(find('#comm-message'), 'Texto a manter');
    find('#comm-message').form.requestSubmit();
    find('.comm-destinations a[href$="/activity"]').click();
    find('.comm-side-row[href$="/geral"]').click();
    assert.equal(find('#comm-message').readOnly, true);
    pending.resolve();
    await tick();
    const editor = find('#comm-message');
    assert.equal(editor.readOnly, false);
    assert.equal(editor.form.querySelector('[type=submit]').disabled, false);
    assert.equal(editor.value, 'Texto a manter');
    assert.equal(find('.comm-status').textContent, 'Envio recusado.');
    editor.form.requestSubmit();
    await tick();
    assert.deepEqual(attempts[0], attempts[1]);
    assert.equal(find('#comm-message').value, '');
  } finally {
    view.destroy();
    window.close();
  }
});

test('404 de recurso revalida e remove apenas a conversa revogada e suas intenções', async () => {
  const {window, find, write, session, open} = harness();
  let removeChannel = false;
  let commands = 0;
  let reads = 0;
  const gate = [];
  const view = open(async (_, options) => {
    if (options.method === 'POST') {
      removeChannel = ++commands > 1;
      throw Object.assign(new Error('Recurso não disponível.'), {status: 404, code: 'not_found'});
    }
    reads++;
    const result = payload();
    if (removeChannel) result.conversations.shift();
    return result;
  }, {onPilotChange: enabled => gate.push(enabled)});
  try {
    await tick();
    const scope = session.forActor('org-a', person.id);
    find('.comm-side-row[href$="/marina"]').click();
    write(find('#comm-message'), 'Rascunho autorizado');
    window.history.pushState(null, '', channel);
    window.dispatchEvent(new window.PopStateEvent('popstate'));
    write(find('#comm-message'), 'Rascunho revogado');
    find('#comm-message').form.requestSubmit();
    await tick();
    assert.equal(reads, 2);
    assert.equal(window.location.hash, channel);
    assert.equal(find('#comm-message').value, 'Rascunho revogado');
    assert.equal(find('#comm-message').readOnly, false);
    find('#comm-message').form.requestSubmit();
    await tick();
    assert.equal(reads, 3);
    assert.equal(window.location.hash, home);
    assert.deepEqual([...scope.drafts], [['marina', 'Rascunho autorizado']]);
    assert.equal(scope.intents.size, 0);
    assert(!gate.includes(false));
    assert.equal(find('#comm-message').value, 'Rascunho autorizado');
  } finally {
    view.destroy();
    window.close();
  }
});

test('localizador mantém Início ao abrir uma direta', async () => {
  const {window, find, write, key, open} = harness();
  const view = open(async () => payload());
  try {
    await tick();
    key(find('#comm-message'), 'k', {metaKey: true});
    write(find('#comm-locator-input'), 'Marina');
    find('#comm-locator-input').form.requestSubmit();
    assert.match(find('.comm-destinations [aria-current="page"]').textContent, /Início/);
    assert(find('.comm-side-row[href$="/geral"]'));
  } finally {
    view.destroy();
    window.close();
  }
});

test('Nova mensagem permite compor para destinatário sem direta', async () => {
  const {window, document, find, write, open} = harness();
  const operations = [];
  const view = open(async (_, options) => {
    operations.push(options.method);
    return payload();
  });
  try {
    await tick();
    find('.comm-top [data-action="create"]').click();
    find('[data-action="new-dm"]').click();
    const input = find('#comm-locator-input');
    write(input, 'Caio');
    input.form.requestSubmit();
    assert.equal(document.activeElement.getAttribute('placeholder'), 'Mensagem para Caio Mendes');
    assert.equal(find('[type=submit]').disabled, true);
    const editor = document.activeElement;
    write(editor, 'Rascunho da nova mensagem');
    editor.form.requestSubmit();
    assert.deepEqual(operations, [undefined]);
    assert.equal(find('.comm-side-row[href$="/caio"]'), null);
    find('.comm-destinations a[href$="/home"]').click();
    find('.comm-shortcuts a[href$="/drafts"]').click();
    assert.equal(find('.comm-aux-list a strong').textContent, 'Caio Mendes');
    find('.comm-aux-list a').click();
    assert.equal(find('#comm-message').value, 'Rascunho da nova mensagem');
  } finally {
    view.destroy();
    window.close();
  }
});

test('eventos atualizam a projeção e gate revogado bloqueia resposta tardia', async () => {
  const {window, host, find, write, open, session} = harness();
  const event = deferred(), command = deferred();
  let signal, contexts = 0;
  const module = open((url, options) => {
    if (url.includes('/events?')) { signal = options.signal; return event.promise; }
    if (options.method === 'POST') return command.promise;
    contexts++;
    return Promise.resolve({...payload(), event_cursor: 'cursor 1', gate_generation: 3});
  });
  try {
    await tick();
    write(find('textarea'), 'rascunho');
    find('form.comm-composer').requestSubmit();
    event.resolve(Promise.reject(Object.assign(new Error('gate'), {status: 404, code: 'module_disabled'})));
    await tick();
    assert.equal(signal.aborted, true);
    assert.match(host.textContent, /Comunicação indisponível/);
    command.resolve(payload());
    await tick();
    assert.doesNotMatch(host.textContent, /Estúdio A/);
    assert.equal(session.forActor('org-a', person.id).drafts.size, 0);
    assert.equal(contexts, 1);
  } finally { module.destroy(); window.close(); }
});

test('eventos exigem novo contexto e 409 descarta projeção antiga', async () => {
  const {window, host, open} = harness();
  const event = deferred(), next = deferred();
  let contexts = 0;
  const module = open(url => {
    if (url.includes('/events?')) return event.promise;
    contexts++;
    return contexts === 1 ? Promise.resolve({...payload(), event_cursor: 'c1', gate_generation: 2}) : next.promise;
  });
  try {
    await tick();
    event.resolve(Promise.reject(Object.assign(new Error('cursor'), {status: 409, code: 'resync_required'})));
    await tick();
    assert.equal(contexts, 2);
    assert.doesNotMatch(host.textContent, /Estúdio A/);
    const updated = payload();
    updated.organization.name = 'Atualizado';
    next.resolve(updated);
    await tick();
    assert.match(host.textContent, /Atualizado/);
  } finally { module.destroy(); window.close(); }
});

test('viewer lê mensagens sem composer ou ações de escrita', async () => {
  const {window, host, find, open} = harness();
  const module = open(async () => ({...payload(), role: 'viewer', capabilities: {post: false, reply: false, react: false}}));
  try {
    await tick();
    assert.match(host.textContent, /somente para leitura/);
    assert.equal(find('textarea'), null);
    assert.equal(find('[data-action="emoji"]'), null);
  } finally { module.destroy(); window.close(); }
});

test('lote de eventos busca contexto novo e erro 503 preserva rascunho para retry', async () => {
  const {window, host, find, write, open} = harness();
  const event = deferred(), unavailable = deferred();
  let contexts = 0, events = 0;
  const module = open(url => {
    if (url.includes('/events?')) return ++events === 1 ? event.promise : events === 2 ? unavailable.promise : new Promise(() => {});
    const result = payload();
    result.event_cursor = 'c' + ++contexts;
    result.gate_generation = 1;
    result.organization.name = 'Versão ' + contexts;
    return Promise.resolve(result);
  });
  try {
    await tick();
    write(find('textarea'), 'texto mantido');
    event.resolve({events: [{id: 'novo'}], cursor: 'c2', gate_generation: 1});
    await tick();
    assert.equal(contexts, 2);
    assert.match(host.textContent, /Versão 2/);
    assert.equal(find('textarea').value, 'texto mantido');
    unavailable.resolve(Promise.reject(Object.assign(new Error('falha'), {status: 503})));
    await tick();
    assert.match(host.textContent, /temporariamente indisponível/);
    find('[data-action="retry"]').click();
    await tick();
    assert.equal(find('textarea').value, 'texto mantido');
  } finally { module.destroy(); window.close(); }
});
