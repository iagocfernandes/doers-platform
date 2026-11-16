import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';
import {mountOrganizationSettings} from '../dist/organization-settings.js';

const dom = new JSDOM('<main></main>', {url: 'https://panel.test'});
globalThis.document = dom.window.document;
const host = document.querySelector('main');
const org = {id: 'id-1', name: 'Antigo', role: 'owner'};
const calls = [];
let saved;
const dispose = mountOrganizationSettings(host, {organization: org,
  request: async (url, options) => {calls.push({url, options}); return {organization: {...org, name: options.body.name}}},
  onSaved: result => {saved = result}});
const input = host.querySelector('input');
input.value = '  Novo  ';
host.querySelector('form').dispatchEvent(new dom.window.Event('submit', {bubbles: true, cancelable: true}));
await new Promise(resolve => setTimeout(resolve, 0));
assert.equal(calls[0].url, '/api/organizations/id-1');
assert.deepEqual(calls[0].options.body, {name: 'Novo', expected_name: 'Antigo'});
assert.equal(saved.name, 'Novo');
assert.equal(host.querySelector('[role=status]').textContent, 'Nome salvo.');
dispose();
assert.equal(host.children.length, 0);
mountOrganizationSettings(host, {organization: {...org, role: 'viewer'}, request: () => {throw new Error('denied')}});
assert.equal(host.children.length, 0);
console.log('organization settings DOM: ok');
