import assert from 'node:assert/strict';
import test from 'node:test';
import {JSDOM} from 'jsdom';
import {mountOrganizationTools, organizationToolConnections} from '../dist/organization-tools.js';
import {mountOrganizationToolVerification, watchOrganizationToolProofs} from '../dist/organization-tool-verification.js';
import {mountTenantIntegrations} from '../dist/tenant-integrations.js';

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
  const dom = new JSDOM('<section></section>', {url: 'https://doers.test/'});
  const root = dom.window.document.querySelector('section');
  const calls = [];
  const view = mountOrganizationToolVerification(root, {
    organizationId: organization.id, agentId: 'ag-1', profileId: 'comercial',
    request: async (url, options) => {
      if (url.includes('/discover?')) {
        assert.deepEqual(options.body, {agent_id: 'ag-1', profile_id: 'comercial', provider: 'slack'});
        return {items: [{id: 'C012345', label: '#geral', team_id: 'T012345', selection_token: 'slack-geral'}],
          next_cursor: null};
      }
      calls.push([url, options]);
      if (calls.length === 1) throw Object.assign(httpError(403), {code: 'tool_verification_write_denied'});
      return {preference: {...preference('communication', 'slack', revision), connection_state: 'verified',
        config: options.body.config}};
    },
  });
  t.after(() => {view.destroy();dom.window.close()});
  view.open({kind: 'communication', provider: 'slack', label: 'Slack', revision});
  await wait();
  const destination = root.querySelector('[name=destination_id]');
  const submit = root.querySelector('[type=submit]');
  submit.click();
  assert.equal(calls.length, 0);
  root.querySelector('[name=confirm]').checked = true;
  destination.value = 'C012345';
  destination.dispatchEvent(new dom.window.Event('change', {bubbles: true}));
  assert.equal(root.querySelector('[name=confirm]').checked, false);
  root.querySelector('[name=confirm]').checked = true;
  submit.click();
  assert.equal(dom.window.document.activeElement, submit);
  submit.click();
  assert.equal(calls.length, 1);
  await wait();
  assert.match(root.querySelector('[data-verification-status]').textContent, /recusou a gravação/);
  assert.equal(root.querySelector('[data-resolve]').hidden, true);
  submit.click();
  await wait();
  const [url, {body}] = calls[0];
  assert.equal(url, '/api/organization/tool-preferences/communication/verify?organization_id=org-a');
  assert.deepEqual(body, {
    agent_id: 'ag-1', profile_id: 'comercial', provider: 'slack', expected_updated_at: revision,
    config: {destination_id: 'C012345', team_id: 'T012345'}, confirm_write: true, selection_token: 'slack-geral',
    idempotency_key: calls[1][1].body.idempotency_key,
  });
  assert.match(body.idempotency_key, /^[0-9a-f-]{36}$/);
  const result = root.querySelector('[data-verification-status]');
  assert.match(result.textContent, /Leitura e escrita verificadas em #geral/);
  assert.equal(dom.window.document.activeElement, result);
});

test('Notion mantém propriedades e opções da fonte selecionada após resposta anterior atrasada', async t => {
  const dom = new JSDOM('<section></section>', {url: 'https://doers.test/'});
  const root = dom.window.document.querySelector('section');
  const page = items => ({items, next_cursor: null});
  let release;
  let verification;
  const view = mountOrganizationToolVerification(root, {
    organizationId: organization.id, agentId: 'ag-1', profileId: 'comercial',
    request: async (url, {body}) => {
      if (url.includes('/verify?')) {
        verification = body;
        return {preference: {...preference('tasks', 'notion', revision), connection_state: 'verified'}};
      }
      if (!body.scope) return page([{id: 'source-a', label: 'Projetos', selection_token: 'token-a'},
        {id: 'source-b', label: 'Operações', selection_token: 'token-b'}]);
      if (body.scope.destination_id === 'source-a') return new Promise(resolve => {release = resolve;});
      if (body.scope.resource === 'assignees') return page([{id: 'person-2', label: '<Rita>'}]);
      return page([
        {id: 'Nome', label: 'Nome', type: 'title'},
        {id: 'Equipe', label: 'Equipe', type: 'people'},
        {id: 'Estado', label: 'Estado', type: 'status', options: [{id: 'todo', label: 'A fazer'}]},
        {id: 'Fluxo', label: 'Fluxo', type: 'status', options: [{id: 'open', label: 'Aberto'}]},
        {id: 'Entrega', label: 'Entrega', type: 'date'},
        {id: 'Detalhes', label: 'Detalhes', type: 'rich_text'},
      ]);
    },
  });
  t.after(() => {view.destroy();dom.window.close()});
  view.open({kind: 'tasks', provider: 'notion', label: 'Notion', revision});
  await wait();
  const choose = (name, value) => {
    const select = root.querySelector(`[name=${name}]`);
    select.value = value;
    select.dispatchEvent(new dom.window.Event('change', {bubbles: true}));
  };
  choose('destination_id', 'source-a');
  assert.match(root.textContent, /Consultando propriedades/);
  choose('destination_id', 'source-b');
  await wait();
  release(page([{id: 'Nome antigo', label: 'Nome antigo', type: 'title'}]));
  await wait();
  assert.doesNotMatch(root.textContent, /Nome antigo/);
  const confirm = root.querySelector('[name=confirm]');
  assert.equal(confirm.disabled, true);
  const fields = {title: 'Nome', assignee: 'Equipe', status: 'Estado', due_at: 'Entrega', description: 'Detalhes'};
  for (const [name, value] of Object.entries(fields)) choose(name, value);
  assert.match(root.querySelector('[data-status-options]').textContent, /A fazer/);
  assert.equal(confirm.disabled, false);
  choose('assignee_id', 'person-2');
  choose('todo', 'A fazer');
  assert.match(root.querySelector('[data-confirm-text]').textContent, /atribuída a <Rita>.*situação será A fazer/);
  assert.equal(root.querySelector('[data-confirm-text] rita'), null);
  confirm.click();
  choose('status', 'Fluxo');
  assert.equal(root.querySelector('[name=todo]').value, '');
  assert.equal(confirm.checked, false);
  choose('status', 'Estado');
  choose('todo', 'A fazer');
  confirm.click();
  root.querySelector('[type=submit]').click();
  await wait();
  assert.deepEqual(verification.config, {destination_id: 'source-b', fields, assignee_id: 'person-2', status_map: {todo: 'A fazer'}});
  assert.equal(verification.selection_token, 'token-b');
});

test('gravação concluída com salvamento pendente retoma pela mesma chave e bloqueia nova escrita em revisão antiga', async t => {
  const dom = new JSDOM('<section></section>', {url: 'https://doers.test/'});
  const root = dom.window.document.querySelector('section');
  const writes = [];
  const tool = {kind: 'communication', provider: 'slack', label: 'Slack', revision};
  const options = {
    organizationId: organization.id, agentId: 'ag-1', profileId: 'comercial', actorId: 'owner-1',
    request: async (url, {body}) => {
      if (url.includes('/discover?')) return {
        items: [{id: 'C012345', label: '#geral', team_id: 'T012345', selection_token: crypto.randomUUID()}],
        next_cursor: null,
      };
      writes.push(body);
      const savePending = writes.length === 1;
      throw Object.assign(httpError(savePending ? 503 : 409), {
        code: savePending ? 'tool_verification_written_save_pending' : 'tool_preference_changed',
      });
    },
  };
  let view = mountOrganizationToolVerification(root, options);
  t.after(() => {view.destroy();dom.window.close()});
  async function select() {
    view.open(tool);
    await wait();
    const destination = root.querySelector('[name=destination_id]');
    destination.value = 'C012345';
    destination.dispatchEvent(new dom.window.Event('change'));
  }
  function confirm() {
    root.querySelector('[name=confirm]').click();
    root.querySelector('[type=submit]').click();
  }
  await select();
  confirm();
  await wait();
  assert.match(root.querySelector('[data-verification-status]').textContent, /registro de teste foi criado/);
  assert.equal(root.querySelector('[data-resolve]').hidden, true);
  view.destroy();
  view = mountOrganizationToolVerification(root, options);
  await select();
  assert.equal(root.querySelector('[type=submit]').textContent, 'Retomar tentativa anterior');
  confirm();
  await wait();
  assert.equal(writes[0].idempotency_key, writes[1].idempotency_key);
  assert.notEqual(writes[0].selection_token, writes[1].selection_token);
  assert.match(root.querySelector('[data-verification-status]').textContent, /registro de teste foi criado, mas a escolha/);
  assert.equal(root.querySelector('[type=submit]').hidden, true);
  assert.equal(root.querySelector('[data-resolve]').hidden, true);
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

test('a prova atual só vale na identidade e revisão da tela', async () => {
  const scope = {organizationId: organization.id, agentId: 'ag-1', profileId: 'comercial'};
  const verified = {...preference('communication', 'slack', revision), connection_state: 'verified'};
  const [tool] = organizationToolConnections([verified]);
  const controller = new AbortController();
  let release;
  const proof = {organization_id: organization.id, agent_id: 'ag-1', profile_id: 'comercial',
    provider: 'slack', updated_at: revision};
  const watcher = watchOrganizationToolProofs({
    ...scope, choices: [tool], signal: controller.signal, isCurrent: () => !controller.signal.aborted,
    request: url => {
      const query = new URL(url, 'https://example.test').searchParams;
      assert.deepEqual(Object.fromEntries(query), {organization_id: organization.id, agent_id: 'ag-1',
        profile_id: 'comercial'});
      return new Promise(resolve => {release = resolve;});
    },
    onChange: () => {}, onSessionExpired: () => {},
  });
  watcher.revalidate({automatic: false});
  assert.equal(tool.verification, 'checking');
  release({...proof, profile_id: 'default', connection_state: 'verified'});
  await wait();
  assert.equal(tool.verification, 'unavailable');
  watcher.revalidate({automatic: true});
  release({...proof, connection_state: 'reconnect'});
  await wait();
  assert.equal(tool.verification, 'reconnect');
  watcher.revalidate({automatic: true});
  release({...proof, connection_state: 'verified'});
  await wait();
  assert.equal(tool.verification, 'reconnect');
  watcher.revalidate({automatic: true});
  watcher.verified(tool, {updated_at: '2026-12-09T12:01:00Z', config: {destination_id: 'C123'}});
  release({...proof, connection_state: 'reconnect'});
  await wait();
  assert.equal(tool.verification, 'verified');
  assert.equal(tool.recordedDestination.destination_id, 'C123');
  controller.abort();
});

test('limite de taxa da conferência preserva o histórico e adia novas consultas', async () => {
  const recorded = {...preference('communication', 'slack', revision),
    connection_state: 'verified', config: {destination_id: 'C123'}};
  const [tool] = organizationToolConnections([recorded]);
  let reads = 0;
  const watch = watchOrganizationToolProofs({
    organizationId: organization.id, agentId: 'ag-1', profileId: 'comercial', choices: [tool],
    signal: new AbortController().signal, isCurrent: () => true, onChange() {},
    request: async () => {
      reads++;
      throw Object.assign(httpError(429), {code: 'tool_connection_rate_limited', retryAfterMs: 180_000});
    },
  });
  watch.revalidate({automatic: true});
  await wait();
  assert.equal(tool.verification, 'rate_limited');
  assert.deepEqual(tool.recordedDestination, recorded.config);
  watch.revalidate({automatic: true});
  watch.revalidate({automatic: false});
  assert.equal(reads, 1);
});

test('atualização rápida acompanha OAuth sem consultar prova até a conta ser autorizada', async t => {
  const dom = new JSDOM('<section></section>', {url: 'https://doers.test/', pretendToBeVisual: true});
  const original = {document: globalThis.document, setTimeout: globalThis.setTimeout, clearTimeout: globalThis.clearTimeout};
  const timers = new Map();
  let lastTimer = 0;
  globalThis.document = dom.window.document;
  globalThis.setTimeout = (callback, delay) => {
    timers.set(++lastTimer, {callback, delay});
    return lastTimer;
  };
  globalThis.clearTimeout = id => timers.delete(id);
  let connected = false;
  const revalidations = [];
  const [tool] = organizationToolConnections([
    {...preference('communication', 'slack', revision), connection_state: 'verified'},
  ]);
  const view = mountTenantIntegrations(document.querySelector('section'), {
    mode: 'tools', toolChoices: [tool], organizationId: organization.id, agentId: 'ag-1', profileId: 'comercial',
    url: suffix => '/integrations' + suffix,
    api: async () => ({organization_id: organization.id, agent_id: 'ag-1', profile_id: 'comercial',
      read_only: false, integrations: [{id: 'slack', name: 'Slack', kind: 'composio',
        state: connected ? 'connected' : 'connecting', account: connected ? {verified: true, state: 'verified'} : null}]}),
    onToolSnapshot: ({automatic}) => revalidations.push(automatic),
  });
  t.after(() => {
    view.destroy();
    Object.assign(globalThis, original);
    dom.window.close();
  });
  await wait();
  async function advance(delay) {
    assert.deepEqual([...timers.values()].map(timer => timer.delay), [delay]);
    const [id, {callback}] = timers.entries().next().value;
    timers.delete(id);
    callback();
    await wait();
  }
  assert.deepEqual(revalidations, [false]);
  await advance(3000);
  assert.deepEqual(revalidations, [false], 'polling de OAuth mantém a prova em espera');
  connected = true;
  await advance(3000);
  assert.deepEqual(revalidations, [false, true]);
  await advance(120_000);
  assert.deepEqual(revalidations, [false, true, true]);
});
