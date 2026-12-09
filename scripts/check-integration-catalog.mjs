import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';
import {mountIntegrationCatalog} from '../dist/integration-catalog.js';

const dom = new JSDOM('<div id="backdrop"><section><div data-catalog-body></div></section></div>', {
  url: 'https://panel.example/',
  pretendToBeVisual: true,
});
const root = dom.window.document.querySelector('#backdrop');
const scope = {organizationId: 'organization-a', agentId: 'agent-a', profileId: 'sales'};
const calls = [];
const connected = [];
const viewed = [];
const help = [];
const advanced = [];
let available = true;
let rows = [];
let view;
let expired = 0;
const response = (items, extra = {}) => ({
  organization_id: scope.organizationId,
  agent_id: scope.agentId,
  profile_id: scope.profileId,
  items,
  next_cursor: null,
  connection_setup: {state: 'ready'},
  ...extra,
});
const item = (id, extra = {}) => ({
  id,
  name: id[0].toUpperCase() + id.slice(1),
  kind: 'composio',
  auth_schemes: ['OAUTH2'],
  managed_auth_schemes: ['OAUTH2'],
  can_connect: true,
  setup_required: false,
  ...extra,
});
const query = selector => root.querySelector(selector);
const byItem = id => query(`[data-catalog-item="${id}"]`);
const click = selector => {
  const control = query(selector);
  assert.ok(control, selector);
  control.click();
};
const set = (selector, value, event = 'change') => {
  const control = query(selector);
  control.value = value;
  control.dispatchEvent(new dom.window.Event(event, {bubbles: true}));
};
const flush = async () => { await new Promise(resolve => setImmediate(resolve)); };
const mount = options => mountIntegrationCatalog(root, {
  api: suffix => new Promise((resolve, reject) => calls.push({suffix, resolve, reject})),
  url: suffix => '/integrations' + suffix,
  ...scope,
  getRows: () => rows,
  canWrite: () => available,
  hasAdvanced: () => true,
  onConnect: selection => connected.push(selection),
  onViewConnection: selection => viewed.push(selection),
  onHelp: selection => help.push(selection),
  onAdvanced: (selection, kind) => advanced.push([selection, kind]),
  onSessionExpired: () => { expired += 1; },
  ...options,
});
const finish = async (items, options) => {
  calls.at(-1).resolve(response(items, options));
  await flush();
};
const stripe = item('stripe', {auth_schemes: ['API_KEY'], managed_auth_schemes: [], categories: ['finance']});
const trello = item('trello', {categories: ['productivity']});

try {
  view = mount();
  assert.equal(calls[0].suffix, '/integrations/catalog');
  assert.equal(dom.window.document.activeElement, query('[data-search]'));
  assert.match(query('[data-catalog-status]').textContent, /Buscando/);
  await finish([trello, stripe], {next_cursor: 'page-2'});
  assert.match(byItem('stripe').textContent, /Finanças/);
  assert.match(byItem('stripe').textContent, /Chave de API/);
  set('[data-auth-type]', 'oauth');
  assert.ok(byItem('trello'));
  assert.equal(byItem('stripe'), null);
  set('[data-auth-type]', 'api_key');
  assert.equal(byItem('trello'), null);
  assert.ok(byItem('stripe'));
  assert.equal(calls.length, 1, 'authentication filter does not change scoped server query');
  set('[data-auth-type]', 'all');

  query('[data-more]').focus();
  click('[data-more]');
  click('[data-more]');
  assert.equal(calls.length, 2, 'a pending page request cannot be triggered twice');
  assert.equal(calls.at(-1).suffix, '/integrations/catalog?cursor=page-2');
  calls.at(-1).reject(new Error('private_error'));
  await flush();
  assert.ok(byItem('trello'), 'append failure keeps the visible tools');
  assert.match(query('[data-catalog-status]').textContent, /Não foi possível carregar mais/);
  assert.equal(root.textContent.includes('private_error'), false);
  assert.equal(dom.window.document.activeElement, query('[data-more]'));
  click('[data-more]');
  assert.equal(calls.at(-1).suffix, '/integrations/catalog?cursor=page-2');
  await finish([trello, item('asana')], {next_cursor: 'page-2'});
  assert.equal(root.querySelectorAll('[data-catalog-item="trello"]').length, 1);
  assert.ok(byItem('asana'));
  assert.equal(query('[data-more]').hidden, true, 'a repeated cursor cannot make an infinite loop');
  assert.equal(dom.window.document.activeElement.closest('[data-catalog-item]'), byItem('asana'));

  set('[data-category]', 'finance');
  assert.equal(calls.at(-1).suffix, '/integrations/catalog?category=finance');
  const canceled = calls.at(-1);
  set('[data-search]', ' Planos & IA ', 'input');
  canceled.resolve(response([item('outsidesearch')]));
  await flush();
  assert.equal(byItem('outsidesearch'), null, 'input invalidates in-flight results before debounce fires');
  await new Promise(resolve => setTimeout(resolve, 270));
  assert.equal(calls.at(-1).suffix, '/integrations/catalog?query=Planos+%26+IA&category=finance');
  await finish([], {profile_id: 'default'});
  assert.match(query('[data-catalog-status]').textContent, /Não foi possível consultar/);
  click('[data-retry]');
  assert.equal(calls.at(-1).suffix, '/integrations/catalog?query=Planos+%26+IA&category=finance');

  await finish(
    [item('faked', {name: '<img src=x>', description: '<script>bad()</script>', suggested: true}), stripe],
    {connection_setup: {state: 'required'}},
  );
  assert.match(query('[data-catalog-setup]').textContent, /Sugestões/);
  assert.equal(query('[data-catalog-action="connect"]'), null, 'offline suggestions cannot start a connection');
  assert.match(byItem('faked').textContent, /<script>bad\(\)<\/script>/);
  assert.equal(root.querySelector('img[src="x"], script'), null);
  assert.match(byItem('faked').querySelector('img').getAttribute('src'), /^\.\/assets\/integrations\//);
  click('[data-catalog-action="help"][data-item="faked"]');
  assert.equal(help.at(-1).can_connect, false);
  click('[data-catalog-action="api"][data-item="faked"]');
  assert.equal(advanced.at(-1)[1], 'api');
  assert.equal(connected.length, 0);

  set('[data-category]', 'all');
  await finish([trello, stripe, item('asana', {suggested: true})]);
  assert.equal(byItem('asana').querySelector('[data-catalog-action="connect"]'), null, 'a suggested item stays blocked in a ready catalog');
  rows = [{...trello, state: 'connecting', can_connect: false}];
  click('[aria-label="Conectar Trello"]');
  assert.equal(connected.length, 0, 'a stale card cannot bypass a newer row state');
  click('[data-catalog-action="connection"][data-item="trello"]');
  assert.equal(viewed.at(-1).state, 'connecting');
  available = false;
  click('[aria-label="Conectar Stripe"]');
  assert.equal(connected.length, 0, 'read-only state takes effect before the old button can activate');
  available = true;
  view.refresh();
  click('[aria-label="Conectar Stripe"]');
  assert.equal(connected.at(-1).id, 'stripe');
  assert.equal(connected.at(-1).can_connect, true);

  set('[data-category]', 'ai');
  calls.at(-1).reject({status: 401});
  await flush();
  assert.equal(expired, 1);
  click('[data-retry]');
  const late = calls.at(-1);
  view.destroy();
  late.resolve(response([item('late')]));
  await flush();
  assert.equal(root.textContent, '');
  view = mount({selectedToolkit: 'microsoft_teams'});
  assert.equal(calls.at(-1).suffix, '/integrations/catalog?query=microsoft_teams');
  assert.equal(query('.integration-catalog-controls').hidden, true);
  assert.equal(dom.window.document.activeElement, query('[data-results]'));
  await finish([item('microsoft_teams'), stripe]);
  assert.equal(byItem('stripe'), null);
  click('[data-catalog-action="connect"][data-item="microsoft_teams"]');
  assert.equal(connected.at(-1).id, 'microsoft_teams');
  console.log('Integration catalog DOM checks passed.');
} finally {
  view?.destroy();
  dom.window.close();
}
