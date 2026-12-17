// DOERS_UI_DOM_MODULE=/absolute/path/to/jsdom/lib/api.js node scripts/check-agent-setup-guide.mjs
import assert from 'node:assert/strict';
import {mountAgentSetupGuide} from '../dist/agent-setup-guide.js';
import {USER_CONTEXT_MARKER} from '../dist/message-content.js';
const {JSDOM} = await import(process.env.DOERS_UI_DOM_MODULE || 'jsdom');
const dom = new JSDOM('<div id="host"></div>', {url: 'https://office.test', pretendToBeVisual: true});
global.document = dom.window.document; global.window = dom.window;
const timers = new Map(); let nextTimer = 0;
global.setTimeout = (fn, delay) => {timers.set(++nextTimer, {fn, delay}); return nextTimer;};
global.clearTimeout = id => timers.delete(id);
const flush = async () => {for (let index = 0; index < 40; index++) await Promise.resolve();};
const host = document.querySelector('#host');
const $ = selector => host.querySelector(selector);
const submit = () => $('form').dispatchEvent(new dom.window.Event('submit', {bubbles: true, cancelable: true}));
const input = value => {$('textarea').value = value; $('textarea').dispatchEvent(new dom.window.Event('input', {bubbles: true}));};
const key = (value, options = {}) => $('textarea').dispatchEvent(new dom.window.KeyboardEvent('keydown', {key: value, bubbles: true, cancelable: true, ...options}));
const poll = async () => {const entry = [...timers].find(([, timer]) => timer.delay === 2000); assert(entry, 'active runs schedule a two-second poll'); timers.delete(entry[0]); entry[1].fn(); await flush();};
const thread = (extra = {}) => ({id: 'setup-1', purpose: 'agent_setup', kind: 'chat', profile_ids: ['default'], status: 'queued', messages: [], runs: [], agent_proposal: null, ...extra});
const snapshot = conversation => ({enabled: true, capabilities: {chat: true}, conversation_id: conversation.id, conversations: [{id: 'unrelated-newer', kind: 'chat', profile_ids: ['default'], messages: [{role: 'assistant', text: 'Never borrow this conversation'}]}, conversation]});
const calls = [], applied = [];
let current = thread(), deferred = null, shouldFail = false, closes = 0;
const request = async (action, payload, options) => {
  calls.push({action, payload, options});
  if (deferred) return new Promise(resolve => {deferred.resolve = resolve;});
  if (shouldFail) throw new Error('transport lost');
  if (action !== 'get') current = {...current, messages: [...current.messages, {id: 'message-' + calls.length, role: 'user', text: payload.message}]};
  return snapshot(current);
};
let form = {name: '<img src=x onerror=bad()>', role: 'Organizar', department: 'Operações', soul: 'Priorize minhas tarefas.', provider: {token: 'NEVER_SEND'}, integrations: [{secret: 'ALSO_NEVER_SEND'}]};
const ui = mountAgentSetupGuide(host, {request, getDraft: () => form, onApply: fields => applied.push(fields), onClose: () => closes++});
assert.equal(calls.length, 0, 'mount never lists, resumes or creates conversations');
assert(host.textContent.includes('A conversa começa quando você envia'));
assert.equal($('img'), null, 'form context is escaped');
$('[data-suggestion]').click();
assert.equal(calls.length, 0, 'suggestions only fill the composer');
assert($('textarea').value.includes('organizar minha rotina'));
key('Enter', {shiftKey: true}); await flush(); assert.equal(calls.length, 0, 'shift-enter does not send');
deferred = {};
key('Enter'); await flush();
const first = calls[0];
assert.equal(first.action, 'create');
assert.equal(first.payload.purpose, 'agent_setup'); assert.equal(first.payload.kind, 'chat');
assert.deepEqual(first.payload.profile_ids, ['default']); assert.equal(first.payload.title, 'Criar agente com Steve');
assert.match(first.payload.idempotency_key, /^[\da-f-]{36}$/);
assert(first.payload.message.includes(USER_CONTEXT_MARKER));
assert(first.payload.message.includes('Organizar')); assert(!first.payload.message.includes('NEVER_SEND'));
assert($('textarea').disabled); submit(); await flush(); assert.equal(calls.length, 1, 'overlapping writes are blocked');
current = thread({messages: [{id: 'first', role: 'user', text: first.payload.message}]});
deferred.resolve(snapshot(current)); deferred = null; await flush();
assert.equal(applied.length, 0); assert($('textarea').disabled, 'running response prevents another turn');
assert(!host.textContent.includes('Never borrow'));
assert($('.asg-thread .from-user details'), 'draft context is a disclosure, not an opaque payload');
const proposal = {name: 'Clara <script>bad()</script>', role: 'Organizadora', department: 'Operações', soul: 'Priorize demandas e peça confirmação antes de executar.'};
current = thread({status: 'completed', messages: [...current.messages, {id: 'answer', role: 'assistant', text: 'Definimos uma organizadora <img src=x>.'}], agent_proposal: proposal});
await poll();
assert.equal(calls.at(-1).action, 'get'); assert.deepEqual(calls.at(-1).payload, {conversation_id: 'setup-1'});
assert.equal($('img,script'), null, 'agent replies and proposals are escaped');
assert(!$('.asg-feedback').textContent.includes('preparando')); assert(!$('textarea').disabled);
assert.equal(applied.length, 0, 'receiving a proposal does not mutate the draft');
form = {...form, name: 'Minha edição manual'}; ui.setDraft(form);
assert($('.asg-context').textContent.includes('Minha edição manual')); assert.equal(applied.length, 0);
$('[data-asg="apply"]').click(); assert.deepEqual(applied, [(({department, ...rest}) => rest)(proposal)], 'department is not editable in the current editor');
assert($('[data-asg="apply"]').disabled, 'same proposal cannot repeatedly overwrite manual edits');
assert(host.textContent.includes('Revise os campos'));
input('Ajuste para uma função de assistente executiva.'); submit(); await flush();
assert.equal(calls.at(-1).action, 'message');
assert(calls.at(-1).payload.message.startsWith('Ajuste para uma função de assistente executiva.'));
assert(calls.at(-1).payload.message.includes('Minha edição manual'), 'each explicit message carries the current edited form');
assert.equal(calls.at(-1).payload.conversation_id, 'setup-1');
assert(!('purpose' in calls.at(-1).payload)); assert.equal(applied.length, 1, 'polling never reapplies a proposal');
assert.equal([...timers.values()].filter(timer => timer.delay === 2000).length, 0, 'completed conversations do not idle-poll');
$('[data-asg="close"]').click(); assert.equal(closes, 1); assert($('section').hidden);
ui.setVisible(true); await flush(); assert.equal(calls.at(-1).action, 'get', 'reopen resumes the dedicated conversation only');
ui.destroy(); assert.equal(host.innerHTML, ''); assert.equal(timers.size, 0);

// A transport failure retries the exact accepted request even if the form changes meanwhile.
calls.length = 0; current = thread(); shouldFail = true;
const retry = mountAgentSetupGuide(host, {request, getDraft: () => form});
input('Preciso de ajuda no comercial.'); submit(); await flush();
const failed = calls.at(-1); assert(host.textContent.includes('pedido não será duplicado'));
retry.setDraft({...form, name: 'Editado depois da falha'}); shouldFail = false;
$('[data-asg="retry"]').click(); await flush();
assert.deepEqual(calls.at(-1).payload, failed.payload, 'retry preserves key and first-send context');
assert.equal(calls.at(-1).action, 'create'); retry.destroy(); assert.equal(timers.size, 0);

// Arbitrarily escaped form fields still fit the backend's 8,000-character message contract.
calls.length = 0; current = thread();
const bounded = mountAgentSetupGuide(host, {request, getDraft: () => ({name: '\u0001'.repeat(120), role: '\u0001'.repeat(180), department: '\u0001'.repeat(120), soul: '\u0001'.repeat(12000)})});
input('x'.repeat(6000)); submit(); await flush();
assert(calls[0].payload.message.length <= 8000); bounded.destroy();

// Read-only mode has neither network effects nor active draft application.
calls.length = 0;
const readOnly = mountAgentSetupGuide(host, {request, readOnly: true});
assert($('textarea').disabled); assert($('[data-suggestion]').disabled); input('No'); submit(); await flush();
assert.equal(calls.length, 0); readOnly.destroy();

// A malicious or unrelated returned thread cannot be adopted, rendered or polled.
for (const extra of [{purpose: 'other'}, {profile_ids: ['default', 'comercial']}, {kind: 'task'}]) {
  const invalidCalls = [];
  const invalid = mountAgentSetupGuide(host, {request: async (action, payload) => {invalidCalls.push({action, payload}); return snapshot(thread({...extra, messages: [{role: 'assistant', text: 'WRONG_THREAD'}]}));}});
  input('Criar'); submit(); await flush();
  assert(!host.textContent.includes('WRONG_THREAD')); assert(host.textContent.includes('Não foi possível confirmar'));
  assert.equal([...timers.values()].filter(timer => timer.delay === 2000).length, 0);
  invalid.destroy();
}

// Hiding or destroying aborts pending requests and ignores a late response.
calls.length = 0; current = thread(); deferred = {};
const late = mountAgentSetupGuide(host, {request}); input('Minha ideia'); submit(); await flush();
const write = calls.at(-1), outstanding = deferred;
late.setVisible(false); assert(write.options.signal.aborted); assert($('section').hidden);
outstanding.resolve(snapshot(thread({messages: [{role: 'assistant', text: 'LATE_RESPONSE'}]}))); deferred = null; await flush();
assert(!host.textContent.includes('LATE_RESPONSE'));
late.setVisible(true); assert.equal(calls.length, 1, 'no unrelated lookup after hidden, unresolved create');
submit(); await flush(); assert.equal(calls.at(-1).payload.idempotency_key, write.payload.idempotency_key);
deferred = {}; await poll(); const read = calls.at(-1), outstandingRead = deferred;
late.destroy(); assert(read.options.signal.aborted);
outstandingRead.resolve(snapshot(thread({messages: [{role: 'assistant', text: 'DESTROYED_RESPONSE'}]}))); deferred = null; await flush();
assert.equal(host.innerHTML, ''); assert.equal(timers.size, 0);
console.log('PASS: inert mount, dedicated purpose/profile, explicit send, contextual form allowlist/8k bound, no overlap, two-second run polling, explicit draft application, escaped output, stable idempotent retry, readonly, visibility and late-response cancellation.');
