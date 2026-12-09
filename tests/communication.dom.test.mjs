import assert from 'node:assert/strict';
import test from 'node:test';
import {JSDOM} from 'jsdom';
import {communicationSession, mountCommunication} from '../dist/communication.js';

const person = {id: 'person', name: 'Lia Martins'};
const channel = '#communication/channel/geral';
const thread = channel + '?thread=root';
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
    conversations: [
      {id: 'geral', kind: 'channel', name: 'geral', topic: 'Um lugar para conversar', members: [person],
        revision: 2, unread_from: 'root', mention_count: 1, messages: [
          {id: 'root', author: person, day: 'Hoje', time: '09:20', mention: true, revision: 4, text: '<img src=x onerror=alert(1)>', replies: [], reactions: []}
        ]},
      {id: 'marina', kind: 'dm', name: 'Marína', topic: 'Conversa direta', members: [person], revision: 1, messages: []}
    ]
  };
}

function harness(hash = channel) {
  const {window} = new JSDOM('<main></main>', {url: 'https://doers.test/' + hash});
  const {document} = window;
  const host = document.querySelector('main');
  const session = communicationSession();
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
  const orgB = open(async () => payload('org-b'), {organizationId: 'org-b', restore: true});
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

test('503 conserva rascunho e chave da resposta; 404 apaga projeções e estado associado', async () => {
  const {window, host, find, key, write, session, open} = harness(thread);
  const attempts = [];
  let contextStatus = 200;
  let commandStatus = 503;
  const failure = status => Object.assign(new Error('Indisponível'), {status});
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
  });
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
  } finally {
    module.destroy();
    window.close();
  }
});
