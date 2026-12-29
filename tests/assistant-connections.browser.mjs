// Real browser and app shell with synthetic organizations, OAuth and agent endpoints.
import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';

const {chromium} = await import(process.env.DOERS_BROWSER_MODULE || 'playwright');
const base = process.env.DOERS_FIXTURE_BASE_URL || 'http://127.0.0.1:8892';
const output = process.env.DOERS_SCREENSHOT_DIR || '/tmp/doers-assistant-connections-review';
const first = '11111111-1111-4111-8111-111111111111';
const second = '22222222-2222-4222-8222-222222222222';
const parent = '33333333-3333-4333-8333-333333333333';
const actor = '44444444-4444-4444-8444-444444444444';
const handle = 'abcdefghijklmnopqrstuvwxyz0123456789ABCDEFG';
const mcpURL = 'https://doers.example.test/mcp';
const profiles = [
  {id: 'default', name: 'Steve', role: 'Operações', visible: true},
  {id: 'ana', name: 'Ana', role: 'Comercial', visible: true},
];
await mkdir(output, {recursive: true});
const browser = await chromium.launch({headless: true, executablePath: process.env.DOERS_BROWSER_EXECUTABLE || undefined});

async function fixture(width) {
  const page = await browser.newPage({viewport: {width, height: width < 650 ? 844 : 1012}, reducedMotion: 'reduce'});
  const errors = [], calls = [], decisions = [];
  const client = width < 650 ? 'Claude' : 'Codex';
  const callback = client === 'Claude' ? 'https://claude.example.test/doers/callback' : 'http://127.0.0.1:47727/doers/callback';
  let revoked = false, signedIn = false, changedCallback = false;
  page.on('pageerror', error => errors.push(error.message));
  await page.route('**/vendor/supabase.js', route => route.fulfill({contentType: 'text/javascript', body: `
    export function createClient() {
      const user = {id: '${actor}', email: 'iago@example.test'};
      const session = {user, access_token: 'fixture'};
      return {auth: {
        initialize: async () => ({error: null}),
        getSession: async () => ({data: {session: sessionStorage.getItem('fixture-user') ? session : null}}),
        signInWithPassword: async () => {
          sessionStorage.setItem('fixture-user', 'yes');
          return {data: {session, user}};
        },
        onAuthStateChange: () => ({data: {subscription: {unsubscribe() {}}}})
      }};
    }`
  }));
  await page.route(callback + '?**', route => route.fulfill({body: 'A solicitação voltou ao assistente.'}));
  await page.route('https://invalid.example.test/**', route => route.abort());
  await page.route('**/api/**', async route => {
    const request = route.request(), url = new URL(request.url()), path = url.pathname;
    const organization_id = url.searchParams.get('organization_id');
    const profile_id = url.searchParams.get('profile_id');
    const json = value => route.fulfill({json: value});
    calls.push(path);
    if (path === '/api/config') return json({mode: 'supabase', configured: true, auth: {url: 'https://auth.example.test', publishable_key: 'fixture'}});
    if (path === '/api/session') {
      signedIn = true;
      return json({user: {id: actor, email: 'iago@example.test'}});
    }
    if (!signedIn) return route.fulfill({status: 401});
    if (path === '/api/organizations') return json({organizations: [{id: first, name: 'Doers', slug: 'doers', role: 'owner'},
      {id: second, name: 'Outra operação', slug: 'outra', role: 'viewer'}]});
    if (path === '/api/agents') return json({agents: organization_id === first ? [{id: parent, name: 'Steve'}] : []});
    if (path.endsWith('/profiles')) return json({profiles, revision: 'fixture'});
    if (path === '/api/assistant-connections/consent' && request.method() === 'GET') {
      assert.equal(url.searchParams.get('request_id'), handle);
      return json({request_id: handle, client_name: client, redirect_uri: callback, scopes: ['agents:read', 'agents:write']});
    }
    if (path === '/api/assistant-connections/consent') {
      const body = request.postDataJSON();
      decisions.push(body);
      assert.equal(body.request_id, handle);
      assert.equal(body.organization_id, first);
      assert.equal(body.approved, true);
      return json({redirect_uri: (changedCallback ? 'https://invalid.example.test/doers/callback' : callback) + '?code=fixture'});
    }
    if (path === '/api/assistant-connections/targets') return json({organization_id, agents: organization_id === first ?
      profiles.map(profile => ({agent_id: parent, profile_id: profile.id, name: profile.name})) : []});
    if (path === '/api/assistant-connections/grant-codex/revoke') {
      assert.equal(request.method(), 'POST');
      revoked = true;
      return json({revoked});
    }
    if (path === '/api/assistant-connections') return json({organization_id, mcp_url: mcpURL, connections: organization_id === first ?
      [{id: 'grant-claude', client_name: 'Claude', user_id: actor, organization_id, profiles: null,
        scopes: ['agents:read', 'agents:write'], status: 'authorized', last_used_at: 1795218300},
      {id: 'grant-codex', client_name: 'Codex', user_id: actor, organization_id, profiles: [{agent_id: parent, profile_id: 'ana'}],
        scopes: ['agents:read'], status: revoked ? 'revoked' : 'authorized', last_used_at: 1795218400}] : []});
    if (path.endsWith('/integrations')) return json({organization_id, agent_id: parent, profile_id, read_only: false,
      integrations: [{id: profile_id === 'ana' ? 'slack' : 'googlecalendar', name: profile_id === 'ana' ? 'Slack' : 'Google Agenda',
        state: 'connected', kind: 'composio', account: {state: 'verified', verified: true}, agent_access: {verified: false}}]});
    if (path.endsWith('/integrations/catalog')) return json({organization_id, agent_id: parent, profile_id, items: [{id: 'trello', name: 'Trello', kind: 'composio', suggested: true}],
      connection_setup: {configured: false, state: 'required'}});
    errors.push('Unexpected API ' + path);
    return route.fulfill({status: 404});
  });
  return {page, client, callback, calls, decisions, errors, changeCallback: () => { changedCallback = true; }};
}

try {
  for (const width of [1440, 390]) {
    const {page, client, callback, calls, decisions, errors, changeCallback} = await fixture(width);
    if (width === 1440) await page.addInitScript(() => localStorage.setItem('doers-sidebar-collapsed', 'true'));
    const route = client === 'Claude' ? '?assistant_request=' + handle : '#assistant-consent?request_id=' + handle;
    await page.goto(base + '/dist/index.html' + route);
    const login = page.getByRole('heading', {name: 'Entre na sua conta'});
    await login.waitFor();
    assert.match(page.url(), new RegExp('#assistant-consent\\?request_id=' + handle));
    assert(!calls.includes('/api/assistant-connections/consent'));
    await page.getByLabel('E-mail', {exact: true}).fill('iago@example.test');
    await page.getByLabel('Senha', {exact: true}).fill('fixture-password');
    await page.getByRole('button', {name: 'Entrar', exact: true}).click();

    await page.getByRole('heading', {name: 'Autorizar ' + client, exact: true}).waitFor();
    assert.equal(decisions.length, 0);
    assert.match(await page.locator('.org-consent-destination').first().innerText(), new RegExp(new URL(callback).host));
    await page.getByLabel('Organização', {exact: true}).selectOption(first);
    if (client === 'Codex') {
      await page.getByRole('radio', {name: 'Selecionar agentes'}).check();
      await page.getByRole('checkbox', {name: /Ana/}).check();
      await page.getByRole('radio', {name: /Consulta e personalização/}).check();
    } else {
      await page.getByRole('radio', {name: /Todos os meus agentes/}).check();
    }
    await page.screenshot({path: output + '/consent-' + width + '.png', fullPage: true});
    await page.getByRole('button', {name: 'Autorizar', exact: true}).click();
    await page.waitForURL(callback + '?code=fixture');
    assert.deepEqual(decisions, [{
      approved: true, request_id: handle, organization_id: first,
      profiles: client === 'Codex' ? [{agent_id: parent, profile_id: 'ana'}] : null,
      scopes: client === 'Codex' ? ['agents:read', 'agents:write'] : ['agents:read'],
    }]);

    await page.goto(base + '/dist/index.html#organization');
    await page.getByRole('heading', {name: 'Foto da organização'}).waitFor();
    await page.getByRole('navigation', {name: 'Configurações da organização'}).getByRole('link', {name: 'Integrations'}).click();
    await page.getByRole('heading', {name: 'Assistentes externos'}).waitFor();
    await page.getByRole('heading', {name: 'Google Agenda'}).waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false);
    await page.screenshot({path: output + '/integrations-' + width + '.png', fullPage: true});
    await page.getByRole('button', {name: 'Conectar assistente'}).click();
    await page.getByRole('button', {name: client, exact: true}).click();
    const field = client === 'Claude' ? 'URL do servidor MCP' : 'Comandos para o Codex';
    assert.match(await page.getByLabel(field).inputValue(), /https:\/\/doers\.example\.test\/mcp/);
    await page.getByRole('button', {name: 'Fechar', exact: true}).click();

    await page.locator('[data-grant="grant-codex"]').click();
    await page.getByText(/Para reduzir o alcance/).waitFor();
    await page.getByRole('button', {name: 'Revogar acesso', exact: true}).click();
    await page.getByRole('button', {name: 'Revogar acesso', exact: true}).click();
    await page.getByText('Acesso revogado.', {exact: true}).waitFor();
    await page.getByRole('button', {name: 'Fechar', exact: true}).click();
    await page.getByText('Revogado', {exact: true}).waitFor();

    const slack = page.getByRole('article').filter({has: page.getByRole('heading', {name: 'Slack'})});
    await slack.getByRole('button', {name: 'Configurar', exact: true}).click();
    await page.getByRole('button', {name: 'Abrir integrações de Ana'}).click();
    await page.getByRole('heading', {name: 'Detalhes de Slack'}).waitFor();
    assert.equal(new URL(page.url()).hash, '#integrations');
    await page.goto(base + '/dist/index.html#organization/integrations');
    await page.getByRole('button', {name: 'Adicionar ferramenta', exact: true}).click();
    await page.getByLabel('Qual agente vai usar a ferramenta?').selectOption({label: 'Ana · Comercial'});
    const catalog = page.waitForRequest(request => new URL(request.url()).pathname.endsWith('/integrations/catalog'));
    await page.getByRole('button', {name: 'Abrir catálogo', exact: true}).click();
    assert.equal(new URL((await catalog).url()).searchParams.get('profile_id'), 'ana');
    await page.getByRole('heading', {name: 'Trello', exact: true}).waitFor();
    if (client === 'Codex') {
      changeCallback();
      await page.goto(base + '/dist/index.html#assistant-consent?request_id=' + handle);
      await page.getByLabel('Organização', {exact: true}).selectOption(first);
      await page.getByRole('radio', {name: /Todos os meus agentes/}).check();
      await page.getByRole('button', {name: 'Autorizar', exact: true}).click();
      await page.getByText(/Não foi possível confirmar sua escolha/).waitFor();
      assert.equal(new URL(page.url()).origin, base, 'Changing the destination cannot navigate away from the panel');
    }
    assert.deepEqual(errors, []);
    await page.close();
    console.log(`PASS ${width}px: preserve consent through login, ${client} callback, settings, setup, revoke, open exact profile.`);
  }
} finally {
  await browser.close();
}
