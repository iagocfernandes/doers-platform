import assert from 'node:assert/strict';
import test from 'node:test';
import {JSDOM} from 'jsdom';
import {mountOrganizationTools} from '../dist/organization-tools.js';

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
  const {root, dom, find} = fixture(t, async (url, options) => {
    if (options.method !== 'PUT') return snapshot();
    calls.push([url, options.body]);
    const kind = url.includes('/tasks?') ? 'tasks' : 'communication';
    return {preference: preference(kind, options.body.provider, revision)};
  });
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
  assert.equal(find('a[href="#integrations"]').textContent, 'Abrir integrações');
});

test('adiar abandona rascunho sem mutação e respeita origem', async t => {
  let writes = 0;
  const {dom, find} = fixture(t, async (_url, options) => {
    if (options.method === 'PUT') writes++;
    return snapshot();
  }, {returnHref: '#overview'});
  await wait();
  find('input[value=clickup]').click();
  find('a[href="#overview"]').click();
  await wait();
  assert.equal(dom.window.location.hash, '#overview');
  assert.equal(writes, 0);
});

test('consulta com erro, retry de escrita com a mesma chave e conflito que exige recarga', async t => {
  const attempts = [];
  let loads = 0;
  let release;
  const {find} = fixture(t, async (_url, options) => {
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
  find('[type=submit]').click();
  assert.equal(find('[type=submit]').disabled, true);
  assert.match(find('[role=status]').textContent, /Salvando/);
  release();
  await wait();
  assert.equal(find('input:checked').value, 'clickup');
  find('[type=submit]').click();
  await wait();
  assert.deepEqual(attempts[0], attempts[1]);
  assert.equal(find('[type=submit]').disabled, true);
  assert.match(find('[role=status]').textContent, /Outra edição/);
  find('[data-tools-refresh]').click();
  await wait();
  assert.equal(find('input:checked').value, 'notion');
  assert.equal(find('[type=submit]').disabled, false);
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
