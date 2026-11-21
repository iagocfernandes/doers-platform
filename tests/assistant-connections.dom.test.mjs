import assert from 'node:assert/strict';
import test from 'node:test';
import {JSDOM} from 'jsdom';
import {assistantConsentRoute, mountAssistantConsent} from '../dist/assistant-consent.js';
import {mountOrganizationIntegrations} from '../dist/organization-integrations.js';

const org = {id: 'doers', name: 'Doers', role: 'owner'};
const other = {id: 'outra', name: 'Outra operação', role: 'viewer'};
const actor = {id: 'member', email: 'member@example.com'};
const agents = [
  {id: 'binding', parent_id: 'binding', profile_id: 'default', name: 'Steve'},
  {id: 'binding~ana', parent_id: 'binding', profile_id: 'ana', name: 'Ana'}
];
const handle = 'abcdefghijklmnopqrstuvwxyz0123456789ABCDEFG';
const callback = 'http://127.0.0.1:43210/callback';
const askURL = '/api/assistant-connections/consent?request_id=' + handle;
const mcpURL = 'https://doers.example.com/mcp';
const nextTurn = () => new Promise(resolve => setTimeout(resolve, 0));

function fixture(t) {
  const dom = new JSDOM('<main></main>', {url: 'https://doers.example.com/'});
  t.after(() => dom.window.close());
  const root = dom.window.document.querySelector('main');
  return {dom, root, by: selector => root.querySelector(selector)};
}
function change(dom, element, value) {
  if (value !== undefined) element.value = value;
  else element.checked = true;
  element.dispatchEvent(new dom.window.Event('change', {bubbles: true}));
}
function submit(dom, form) {
  form.dispatchEvent(new dom.window.Event('submit', {bubbles: true, cancelable: true}));
}
function consentFixture(t, {request, loadProfiles, approvedURL = callback + '?code=granted'} = {}) {
  const base = fixture(t), redirects = [], calls = [];
  const view = mountAssistantConsent(base.root, {
    requestId: handle, actor, organizations: [org, other],
    request: async (path, options) => {
      calls.push({path, options});
      if (request) return request(path, options);
      if (path === askURL) return {request_id: handle, client_name: 'Codex', redirect_uri: callback, scopes: ['agents:read', 'agents:write']};
      return {redirect_uri: options.body.approved ? approvedURL : callback + '?error=access_denied'};
    },
    loadProfiles: loadProfiles ?? (async () => ({
      pending: ['Steve'],
      profiles: [{agent_id: 'binding', profile_id: 'ana', name: 'Ana'}]
    })),
    onSessionExpired: () => assert.fail('Unexpected session expiration'), onRedirect: url => redirects.push(url)
  });
  t.after(() => view.destroy());
  return {...base, redirects, calls};
}
const select = '#assistant-consent-organization';
const all = '[name="reach"][value="all"]';
const fixed = '[name="reach"][value="selected"]';
const writes = '[name="permissions"][value="write"]';

test('finds the pending request in hash and query without mistaking a tab for consent', () => {
  const base = 'https://doers.example.com/';
  assert.equal(assistantConsentRoute(base + '#organization/integrations'), null);
  assert.deepEqual(assistantConsentRoute(base + '#assistant-consent?request_id=' + handle), {requestId: handle});
  assert.deepEqual(assistantConsentRoute(base + '?request_id=' + handle + '#organization'), {requestId: handle});
  assert.deepEqual(assistantConsentRoute(base + '?assistant_request=' + handle), {requestId: handle});
  assert.deepEqual(assistantConsentRoute(base + '#assistant-consent?request_id=invalid'), {requestId: ''});
});

test('requires explicit organization, profiles and action approval before redirecting to the registered callback', async t => {
  const {dom, by, redirects, calls} = consentFixture(t);
  await nextTurn();
  assert.match(by('h1').textContent, /Codex/);
  assert.match(by('.org-consent-destination').textContent, /127\.0\.0\.1:43210/);
  submit(dom, by('form'));
  assert.equal(calls.length, 1);
  change(dom, by(select), org.id);
  await nextTurn();
  change(dom, by(fixed));
  assert.match(by('[data-target-summary]').textContent, /Aguardando ambiente isolado.*Steve/s);
  assert.equal(by('[name="profile"]').closest('label').textContent.trim(), 'Ana');
  assert.equal(by('[data-approve]').disabled, true);
  change(dom, by('[name="profile"]'));
  change(dom, by(writes));
  assert.equal(by('[data-approve]').disabled, false);
  assert.equal(calls.length, 1);
  submit(dom, by('form'));
  await nextTurn();
  assert.deepEqual(calls[1].options.body, {
    request_id: handle, organization_id: org.id, profiles: [{agent_id: 'binding', profile_id: 'ana'}],
    scopes: ['agents:read', 'agents:write'], approved: true
  });
  assert.deepEqual(redirects, [callback + '?code=granted']);
});

test('rejects a changed redirect and ignores stale targets after switching organization', async t => {
  let completeOld;
  const {dom, by, redirects, calls} = consentFixture(t, {
    approvedURL: 'https://invalid.example.com/callback?code=unexpected',
    loadProfiles: id => id === org.id ? new Promise(resolve => { completeOld = resolve; }) : Promise.resolve({profiles: []})
  });
  await nextTurn();
  change(dom, by(select), org.id);
  change(dom, by(select), other.id);
  await nextTurn();
  completeOld({profiles: [{agent_id: 'binding', profile_id: 'ana', name: 'Ana'}]});
  await nextTurn();
  assert.match(by('[data-target-summary]').textContent, /Nenhum agente/);
  assert.equal(by('[name="profile"]'), null);
  assert.equal(by(writes).disabled, true);
  change(dom, by(all));
  submit(dom, by('form'));
  await nextTurn();
  assert.deepEqual(calls[1].options.body, {
    request_id: handle, organization_id: other.id, profiles: null, scopes: ['agents:read'], approved: true
  });
  assert.deepEqual(redirects, []);
  assert.match(by('[data-consent-status]').textContent, /Não foi possível confirmar/);
});

test('denies a request without assigning an organization or granting access', async t => {
  const {by, redirects, calls} = consentFixture(t);
  await nextTurn();
  by('[data-deny]').click();
  await nextTurn();
  assert.deepEqual(calls[1].options.body, {request_id: handle, approved: false});
  assert.deepEqual(redirects, [callback + '?error=access_denied']);
});

test('lists only confirmed account links, opens the selected profile, and revokes after confirmation', async t => {
  const {root, by} = fixture(t), opened = [], calls = [];
  let revoked = false;
  const view = mountOrganizationIntegrations(root, {
    organization: org, agents, actor,
    request: async (path, options) => {
      const url = new URL(path, 'https://doers.example.com');
      calls.push({url, options});
      if (url.pathname === '/api/assistant-connections') {
        assert.equal(url.searchParams.get('organization_id'), org.id);
        return {organization_id: org.id, mcp_url: mcpURL, connections: [{
          id: 'grant', client_name: 'Codex', organization_id: org.id, user_id: actor.id, profiles: null,
          scopes: ['agents:read'], last_used_at: 1795218300, status: revoked ? 'revoked' : 'authorized'
        }]};
      }
      if (url.pathname.endsWith('/revoke')) { revoked = true; return {revoked: true}; }
      const profile = url.searchParams.get('profile_id');
      assert.equal(url.searchParams.get('organization_id'), org.id);
      return {
        organization_id: org.id, agent_id: 'binding', profile_id: profile,
        integrations: [{id: profile === 'default' ? 'slack' : 'googlecalendar',
          name: profile === 'default' ? 'Slack' : 'Google Agenda', kind: 'composio',
          state: 'connected', account: {state: 'verified', verified: profile === 'ana'},
          agent_access: {verified: false}}]
      };
    },
    onOpenTool: (...args) => opened.push(args), onSessionExpired: () => assert.fail('Unexpected session expiration')
  });
  t.after(() => view.destroy());
  await nextTurn();
  assert.match(by('[data-assistant-list]').textContent, /Codex[\s\S]*Todos os meus agentes[\s\S]*Conectado/);
  assert.match(by('[data-tools-list]').textContent, /Google Agenda[\s\S]*Conta autorizada · Ana/);
  assert.doesNotMatch(by('[data-tools-list]').textContent, /Slack/);
  by('[data-tool]').click();
  assert.match(by('dialog').textContent, /Uso pelo agente não verificado/);
  by('[data-go-tool]').click();
  assert.deepEqual(opened, [['binding~ana', {kind: 'hosted', id: 'googlecalendar'}]]);
  by('[data-dialog-close]').click();
  by('[data-connect]').click();
  by('[data-client-guide="codex"]').click();
  assert.equal(by('textarea').value, 'codex mcp add doers --url ' + mcpURL + '\ncodex mcp login doers');
  by('[data-dialog-close]').click();
  by('[data-grant]').click();
  assert.match(by('dialog').textContent, /member@example.com/);
  assert.doesNotMatch(by('dialog').textContent, /1970/);
  by('[data-revoke-confirm]').click();
  assert.equal(calls.filter(call => call.url.pathname.endsWith('/revoke')).length, 0);
  by('[data-revoke]').click();
  await nextTurn();
  assert.equal(calls.filter(call => call.url.pathname.endsWith('/revoke')).length, 1);
  assert.match(by('[data-assistant-list]').textContent, /Revogado/);
});
