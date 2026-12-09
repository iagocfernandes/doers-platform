import assert from 'node:assert/strict';
import test from 'node:test';
import {JSDOM} from 'jsdom';
import {mountOrganizationTools, organizationToolConnections} from '../dist/organization-tools.js';
import {mountOrganizationToolVerification} from '../dist/organization-tool-verification.js';

const wait = () => new Promise(resolve => setImmediate(resolve));
const organization = {id: 'org-a', role: 'owner'};
const revision = '2026-12-09T12:00:00Z';
const preference = (kind, provider = 'doers', updated_at = null) => ({
  organization_id: organization.id, kind, provider, updated_at,
  connection_state: provider === 'doers' ? 'native' : 'pending',
});
const snapshot = (role = 'owner', tasks = preference('tasks'), communication = preference('communication')) => ({
  organization_id: organization.id, role, preferences: [tasks, communication],
});
const httpError = status => Object.assign(new Error('fixture'), {status});

function fixture(t, request, options = {}) {
  const dom = new JSDOM('<section></section>', {url: 'http://localhost/#organization-tools'});
  const root = dom.window.document.querySelector('section');
  const dispose = mountOrganizationTools(root, {organization, request, wizard: true, ...options});
  t.after(() => { dispose(); dom.window.close(); });
  return {root, dom, dispose, find: selector => root.querySelector(selector)};
}

test('duas perguntas, seleção recomendada, voltar e avançar com foco no título', async t => {
  const calls = [];
  let completed = 0;
  const {root, dom, find} = fixture(t, async (url, options) => {
    if (options.method !== 'PUT') return snapshot();
    calls.push([url, options.body]);
    const kind = url.includes('/tasks?') ? 'tasks' : 'communication';
    return {preference: preference(kind, options.body.provider, revision)};
  }, {onFinish: () => { completed++; }});
  await wait();
  assert.match(root.textContent, /Etapa 1 de 2/);
  assert.equal(find('input:checked').value, 'doers');
  assert.equal(dom.window.document.activeElement, find('h1'));
  assert.equal(find('[data-consequence]').hidden, true);
  find('input[value=notion]').click();
  assert.equal(find('[data-consequence]').hidden, false);
  find('[type=submit]').click();
  await wait();
  assert.match(root.textContent, /Etapa 2 de 2/);
  assert.equal(dom.window.document.activeElement, find('h1'));
  assert.match(calls[0][0], /\/tasks\?organization_id=org-a$/);
  assert.equal(calls[0][1].expected_updated_at, null);
  assert.match(calls[0][1].idempotency_key, /^[0-9a-f-]{36}$/);
  find('[data-step-back]').click();
  assert.equal(find('input:checked').value, 'notion');
  find('[type=submit]').click();
  await wait();
  assert.equal(calls.length, 2);
  assert.equal(calls[1][1].expected_updated_at, revision);
  find('input[value=microsoft_teams]').click();
  find('[type=submit]').click();
  await wait();
  assert.equal(find('h1').textContent, 'Ferramentas escolhidas');
  assert.match(find('dl').textContent, /Notion.*Conexão pendente/);
  assert.match(find('dl').textContent, /Microsoft Teams.*Conexão pendente/);
  assert.equal(find('a[href="#integrations/tools/org-a"]').textContent, 'Abrir integrações');
  assert.equal(completed, 1);
});

test('adiar abandona rascunho sem mutação e respeita origem', async t => {
  let writes = 0;
  let exits = 0;
  const {dom, find} = fixture(t, async (_url, options) => {
    if (options.method === 'PUT') writes++;
    return snapshot();
  }, {returnHref: '#overview', onFinish: () => { exits++; }});
  await wait();
  find('input[value=clickup]').click();
  find('a[href="#overview"]').click();
  await wait();
  assert.equal(dom.window.location.hash, '#overview');
  assert.equal(writes, 0);
  assert.equal(exits, 1);
});

test('consulta com erro, retry de escrita com a mesma chave e conflito que exige recarga', async t => {
  const attempts = [];
  let loads = 0;
  let release;
  const {dom, find} = fixture(t, async (_url, options) => {
    if (options.method !== 'PUT') {
      loads++;
      if (loads === 1) throw httpError(503);
      return loads === 2 ? snapshot() : snapshot('owner', preference('tasks', 'notion', revision));
    }
    attempts.push(options.body);
    if (attempts.length === 1) {
      await new Promise(resolve => {release = resolve;});
      throw httpError(503);
    }
    throw httpError(409);
  });
  await wait();
  assert.match(find('[role=status]').textContent, /Não foi possível consultar/);
  find('button').click();
  await wait();
  find('input[value=clickup]').click();
  const submit = find('[type=submit]');
  submit.focus();
  submit.click();
  assert.equal(dom.window.document.activeElement, submit);
  assert.equal(submit.disabled, false);
  assert.equal(submit.getAttribute('aria-disabled'), 'true');
  submit.click();
  assert.equal(attempts.length, 1);
  assert.match(find('[role=status]').textContent, /Salvando/);
  release();
  await wait();
  assert.equal(find('input:checked').value, 'clickup');
  assert.equal(dom.window.document.activeElement, submit);
  find('[type=submit]').click();
  await wait();
  assert.deepEqual(attempts[0], attempts[1]);
  assert.equal(find('[type=submit]').disabled, true);
  assert.match(find('[role=status]').textContent, /Outra edição/);
  assert.equal(dom.window.document.activeElement, find('[data-tools-refresh]'));
  find('[data-tools-refresh]').click();
  await wait();
  assert.equal(find('input:checked').value, 'notion');
  assert.equal(find('[type=submit]').disabled, false);
});

test('verificação confirma o destino e preserva agente, perfil, revisão e chave no retry', async t => {
  const dom = new JSDOM('<section></section>');
  const root = dom.window.document.querySelector('section');
  const calls = [];
  const view = mountOrganizationToolVerification(root, {
    organizationId: organization.id, agentId: 'ag-1', profileId: 'comercial',
    request: async (url, options) => {
      calls.push([url, options]);
      if (calls.length === 1) throw httpError(503);
      return {preference: {...preference('communication', 'slack', revision), connection_state: 'verified'}};
    },
  });
  t.after(() => {view.destroy();dom.window.close()});
  view.open({kind: 'communication', provider: 'slack', label: 'Slack', revision});
  const destination = root.querySelector('[name=destination_id]');
  destination.value = 'C012345';
  const submit = root.querySelector('[type=submit]');
  submit.click();
  assert.equal(calls.length, 0);
  root.querySelector('[name=confirm]').checked = true;
  destination.dispatchEvent(new dom.window.Event('input', {bubbles: true}));
  assert.equal(root.querySelector('[name=confirm]').checked, false);
  root.querySelector('[name=confirm]').checked = true;
  submit.click();
  assert.equal(dom.window.document.activeElement, submit);
  submit.click();
  assert.equal(calls.length, 1);
  await wait();
  submit.click();
  await wait();
  const [url, {body}] = calls[0];
  assert.equal(url, '/api/organization/tool-preferences/communication/verify?organization_id=org-a');
  assert.deepEqual(body, {
    agent_id: 'ag-1', profile_id: 'comercial', provider: 'slack', expected_updated_at: revision,
    config: {destination_id: 'C012345'}, confirm_write: true, idempotency_key: calls[1][1].body.idempotency_key,
  });
  assert.match(body.idempotency_key, /^[0-9a-f-]{36}$/);
  assert.match(root.querySelector('[role=status]').textContent, /Leitura e escrita verificadas/);
});

test('configurações e wizard só permitem gravar para o titular retornado pela API', async t => {
  const settings = fixture(t, async () => snapshot('owner'), {wizard: false});
  const readonly = fixture(t, async () => snapshot('viewer', preference('tasks', 'notion', revision)));
  await wait();
  assert.equal(settings.find('a[href="#organization-tools"]').textContent, 'Escolher ferramentas');
  assert.match(readonly.root.textContent, /Somente o titular pode alterar/);
  assert.match(readonly.find('dl').textContent, /Notion/);
  assert.equal(readonly.find('form'), null);
});

test('respostas de outra organização ou de montagem descartada não popularão o painel', async t => {
  let resolve;
  const old = fixture(t, () => new Promise(done => {resolve = done;}));
  const foreign = fixture(t, async () => ({...snapshot(), organization_id: 'other'}));
  old.dispose();
  resolve(snapshot());
  await wait();
  assert.equal(old.find('form'), null);
  assert.match(foreign.find('[role=status]').textContent, /Não foi possível consultar/);
  assert.equal(foreign.find('form'), null);
});


test('titular pode voltar à integração para conferir um destino verificado', async t => {
  const verified = {...preference('communication', 'slack', revision), connection_state: 'verified'};
  const native = preference('tasks');
  const {find} = fixture(t, async () => snapshot('owner', native, verified), {wizard: false});
  await wait();
  assert.equal(find('a[href="#integrations/tools/org-a"]').textContent, 'Abrir integrações');
  assert.deepEqual(organizationToolConnections([native, verified]).map(({provider, revision}) => [provider, revision]),
    [['slack', revision]]);
});
