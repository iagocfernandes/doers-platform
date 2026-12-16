// Run against scripts/serve-ui-fixture.py only. This flow changes synthetic accounts and tools.
import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';

const {chromium} = await import(process.env.DOERS_BROWSER_MODULE || 'playwright');
const base = new URL(process.env.DOERS_FIXTURE_BASE_URL || 'http://127.0.0.1:4199');
assert.equal(base.hostname, '127.0.0.1', 'Use the disposable loopback fixture.');
const output = process.env.DOERS_SCREENSHOT_DIR || '/tmp/doers-onboarding-review';
const org = 'a1000000-0000-0000-0000-000000000001';
const otherOrg = 'b1000000-0000-0000-0000-000000000001';
const path = '/api/organization/tool-preferences';
const email = 'operator@example.test';
const password = 'Fixture-Only-123';
const signupPassword = 'Fixture-New-456';
const executablePath = process.env.DOERS_BROWSER_EXECUTABLE;
const args = process.env.DOERS_BROWSER_SINGLE_PROCESS === '1'
  ? ['--single-process', '--in-process-gpu', '--enable-features=NetworkServiceInProcess', '--disable-gpu']
  : [];
await mkdir(output, {recursive: true});

const auth = await fetch(new URL('/auth/v1/token?grant_type=password', base), {
  method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify({email, password}),
});
assert.equal(auth.status, 200, 'Start a clean disposable fixture before running the browser flow.');
const account = await auth.json();
assert.ok(account.refresh_token.startsWith('fixture-refresh-'));
const headers = {'X-Doers-Client': 'panel', Origin: base.origin, 'Content-Type': 'application/json',
  Authorization: 'Bearer ' + account.access_token};

async function read() {
  const response = await fetch(new URL(path + '?organization_id=' + org, base), {headers});
  assert.equal(response.status, 200);
  return (await response.json()).preferences;
}

async function resetTools() {
  for (const {kind, provider, updated_at} of await read()) {
    if (provider === 'doers') continue;
    const response = await fetch(new URL(path + '/' + kind + '?organization_id=' + org, base), {
      method: 'PUT', headers, body: JSON.stringify({
        provider: 'doers', expected_updated_at: updated_at, idempotency_key: crypto.randomUUID(),
      }),
    });
    assert.equal(response.status, 200);
  }
}

async function login(page, secret = password) {
  await page.getByLabel('E-mail', {exact: true}).fill(email);
  await page.getByLabel('Senha', {exact: true}).fill(secret);
  await page.getByRole('button', {name: 'Entrar', exact: true}).click();
}

async function checkLayout(page, width) {
  const geometry = await page.locator('#organization-tools-root').evaluate(element => {
    const box = element.getBoundingClientRect();
    const gap = getComputedStyle(element.querySelector('fieldset')).rowGap;
    return {width: box.width, left: box.left, right: innerWidth - box.right, gap,
      overflow: document.documentElement.scrollWidth > innerWidth,
      minRow: Math.min(...Array.from(element.querySelectorAll('.org-tools-choice'), row => row.offsetHeight))};
  });
  assert.equal(geometry.overflow, false);
  assert.equal(geometry.gap, '8px');
  assert(geometry.minRow >= 64);
  if (width === 1440) assert.equal(geometry.width, 560);
  else assert(geometry.left >= 16 && geometry.right >= 16);
}

async function captureVerification(page, name, width) {
  const form = page.locator('.org-tools-verification');
  const geometry = await form.evaluate(card => {
    const box = card.getBoundingClientRect();
    return {width: box.width, left: box.left, right: innerWidth - box.right,
      overflow: document.documentElement.scrollWidth > innerWidth,
      selects: [...card.querySelectorAll('select')].filter(select => select.offsetHeight)
        .map(select => [select.offsetHeight, parseFloat(getComputedStyle(select).fontSize)])};
  });
  assert.equal(geometry.overflow, false);
  assert.ok(geometry.selects.every(([height, size]) => height >= 44 && size >= 16));
  if (width === 1440) assert.equal(geometry.width, 560);
  else assert.ok(geometry.left >= 16 && geometry.right >= 16);
  await form.evaluate(card => card.scrollIntoView({block: 'start'}));
  await page.screenshot({path: `${output}/${name}-${width}.png`});
}

for (const width of [1440, 390]) {
  await resetTools();
  const browser = await chromium.launch({headless: true, executablePath, args});
  try {
    const page = await browser.newPage({viewport: {width, height: width === 1440 ? 900 : 844}, reducedMotion: 'reduce'});
    page.setDefaultTimeout(8000);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(base.href);
    await login(page);
    if (width === 390) await page.locator('#mobile-menu').click();
    await page.getByRole('button', {name: 'Abrir menu da conta'}).click();
    const settingsLink = page.getByRole('menuitem', {name: 'Configurações da organização'});
    assert.equal(await settingsLink.evaluate(node => node === document.activeElement), true);
    await settingsLink.press('Enter');
    await page.getByRole('link', {name: 'Escolher ferramentas'}).waitFor();
    await page.screenshot({path: `${output}/configuracoes-${width}.png`});
    await page.getByRole('link', {name: 'Escolher ferramentas'}).click();

    const tasks = page.getByRole('heading', {name: 'Onde sua equipe organiza tarefas?'});
    await tasks.waitFor();
    assert.equal(await tasks.evaluate(node => node === document.activeElement), true);
    assert.equal(await page.getByRole('radio', {name: /Espaço de trabalho Doers/}).isChecked(), true);
    await checkLayout(page, width);
    await page.screenshot({path: `${output}/tarefas-${width}.png`});

    await page.keyboard.press('Tab');
    assert.equal(await page.getByRole('radio', {name: /Espaço de trabalho Doers/})
      .evaluate(node => node === document.activeElement), true);
    await page.keyboard.press('ArrowDown');
    assert.equal(await page.getByRole('radio', {name: /Notion/}).isChecked(), true);
    await page.getByRole('link', {name: 'Pular para depois'}).click();
    await page.getByRole('link', {name: 'Escolher ferramentas'}).click();
    assert.equal(await page.getByRole('radio', {name: /Espaço de trabalho Doers/}).isChecked(), true);

    await page.getByRole('radio', {name: /Notion/}).check();
    await page.getByText('Conexão pendente', {exact: true}).waitFor();
    const attempts = [];
    let releaseSave;
    const blocked = new Promise(resolve => {releaseSave = resolve;});
    await page.route('**/api/organization/tool-preferences/tasks?*', async route => {
      attempts.push(route.request().postDataJSON());
      if (attempts.length === 1) {
        await blocked;
        await route.fulfill({status: 503, json: {detail: {message: 'Erro sintético'}}});
      } else {
        await route.continue();
      }
    });
    const continueButton = page.getByRole('button', {name: 'Continuar', exact: true});
    await continueButton.press('Enter');
    const busyButton = page.getByRole('button', {name: 'Salvando…'});
    await busyButton.waitFor();
    assert.equal(await busyButton.evaluate(node => node === document.activeElement), true);
    assert.equal(await busyButton.evaluate(node => getComputedStyle(node).outlineStyle), 'solid');
    await page.keyboard.press('Enter');
    assert.equal(attempts.length, 1);
    await page.screenshot({path: `${output}/salvando-${width}.png`});
    releaseSave();
    await page.getByText('Não foi possível confirmar a escolha. Tente novamente.', {exact: true}).waitFor();
    await page.screenshot({path: `${output}/erro-${width}.png`});
    const continued = page.waitForResponse(response => response.request().method() === 'PUT' &&
      new URL(response.url()).pathname === path + '/tasks');
    await continueButton.press('Enter');
    assert.equal((await continued).status(), 200);
    assert.deepEqual(attempts[0], attempts[1]);
    const communication = page.getByRole('heading', {name: 'Onde sua equipe conversa?'});
    await communication.waitFor();
    assert.equal(await communication.evaluate(node => node === document.activeElement), true);
    await checkLayout(page, width);
    await page.getByRole('radio', {name: /Slack/}).check();
    await page.screenshot({path: `${output}/comunicacao-${width}.png`});
    await page.getByRole('button', {name: 'Concluir'}).click();
    await page.getByRole('heading', {name: 'Ferramentas escolhidas'}).waitFor();
    assert.equal(await page.getByText('Conexão pendente', {exact: true}).count(), 2);
    const openIntegrations = page.getByRole('link', {name: 'Abrir integrações'});
    await openIntegrations.waitFor();
    await page.screenshot({path: `${output}/resumo-${width}.png`});

    const integrationScopes = [];
    const discoveryCalls = [];
    const statusReads = [];
    const verificationWrites = [];
    const proofs = new Map();
    let slackVerificationAttempt = 0;
    let slackPageAttempt = 0;
    let slackRevoked = false;
    const notionFields = [
      {id: 'Nome', label: 'Nome', type: 'title'},
      {id: 'Pessoa', label: 'Pessoa', type: 'people'},
      {id: 'Estado', label: 'Estado', type: 'status', options: [{id: 'todo', label: 'A fazer'}]},
      {id: 'Data de entrega', label: 'Data de entrega', type: 'date'},
      {id: 'Detalhes', label: 'Detalhes', type: 'rich_text'},
    ];
    const teamId = '10000000-0000-0000-0000-000000000103';
    const notionAssignee = '10000000-0000-0000-0000-000000000104';
    function clickupCatalog(scope) {
      if (scope?.resource === 'assignees') return [{id: '81', label: 'Rita Costa'}];
      if (scope?.destination_id) return [{id: 'backlog', label: 'Backlog', type: 'status'},
        {id: 'done', label: 'Pronto', type: 'status'}];
      if (scope?.folder_id === '43') return [{id: '44', label: 'Entregas', type: 'list'}];
      if (scope?.space_id === '42') return [{id: '43', label: 'Planejamento', type: 'folder'},
        {id: '45', label: 'Demandas rápidas', type: 'list'}];
      if (scope?.workspace_id === '41') return [{id: '42', label: 'Produto', type: 'space'}];
      return [{id: '41', label: 'Empresa A', type: 'workspace'}];
    }
    let slackAuthorized = false;
    let notionAuthorized = false;
    let notionAuthorization = 'idle';
    const oauthWrites = [];
    const notionLink = 'https://connect.composio.dev/link/fixture-notion';
    const catalog = {
      slack: {
        first: {items: [{id: 'C123456', label: '#produto', team_id: 'T12345', team_label: 'Doers Workspace'}], next_cursor: '11111111-1111-1111-1111-111111111111'},
        second: {items: [{id: 'C123457', label: '#lancamento', team_id: 'T12345', team_label: 'Doers Workspace'}], next_cursor: null},
      },
      notion: {
        first: {items: [{id: '10000000-0000-0000-0000-000000000101', label: 'Roadmap de produto'}],
          account_label: 'Estúdio de operações',
          next_cursor: '22222222-2222-2222-2222-222222222222'},
        second: {items: [{id: '10000000-0000-0000-0000-000000000102', label: 'Playbook de operações'}],
          next_cursor: null},
      },
    };
    await page.route('**/api/organization/tool-preferences/*/discover*', async route => {
      const request = route.request();
      const url = new URL(request.url());
      const body = request.postDataJSON();
      const provider = body.provider;
      const cursor = body.cursor || 'first';
      assert.equal(body.agent_id, 'a2000000-0000-0000-0000-000000000001');
      assert.equal(body.profile_id, 'default');
      discoveryCalls.push({kind: url.pathname.split('/').at(-2), provider, cursor, scope: body.scope || null});
      if (provider === 'slack' && cursor !== 'first' && ++slackPageAttempt === 1) {
        await route.fulfill({status: 409, json: {detail: {code: 'tool_destination_cursor_expired'}}});
        return;
      }
      const withTokens = result => ({...result, items: result.items.map(item => ({...item,
        selection_token: crypto.randomUUID()}))});
      if (provider === 'clickup' || provider === 'microsoft_teams') {
        const items = provider === 'clickup' ? clickupCatalog(body.scope) :
          body.scope?.team_id === teamId ? [{id: '19:produto@thread.skype', label: 'Produto'}] :
            [{id: teamId, label: 'Operações'}];
        await route.fulfill({json: withTokens({items, next_cursor: null})});
        return;
      }
      const result = provider === 'notion' && body.scope?.destination_id
        ? body.scope.resource === 'assignees'
          ? {items: [{id: notionAssignee, label: 'Marina Alves'}], next_cursor: null}
          : {items: notionFields, next_cursor: null}
        : catalog[provider][cursor === 'first' ? 'first' : 'second'];
      await route.fulfill({json: withTokens(provider === 'slack' ? {...result, account_label: 'Doers Workspace'} : result)});
    });
    await page.route('**/api/organization/tool-preferences/*/status*', async route => {
      const url = new URL(route.request().url());
      const kind = url.pathname.split('/').at(-2);
      statusReads.push({kind, organization_id: url.searchParams.get('organization_id'),
        agent_id: url.searchParams.get('agent_id'), profile_id: url.searchParams.get('profile_id')});
      const proof = proofs.get(kind);
      await route.fulfill({json: {organization_id: org, agent_id: 'a2000000-0000-0000-0000-000000000001',
        profile_id: 'default', provider: proof.provider, updated_at: proof.updated_at,
        connection_state: kind === 'communication' && slackRevoked ? 'reconnect' : 'verified'}});
    });
    async function integrationSnapshot(route) {
      const url = new URL(route.request().url());
      const organization_id = url.searchParams.get('organization_id');
      const profile_id = url.searchParams.get('profile_id') || 'default';
      const agent_id = url.pathname.split('/')[3];
      integrationScopes.push({organization_id, agent_id, profile_id});
      const names = {gmail: 'Gmail', slack: 'Slack', notion: 'Notion', clickup: 'ClickUp', microsoft_teams: 'Microsoft Teams'};
      const integrations = Object.entries(names).map(([id, name]) => {
        const row = {id, name, kind: 'composio'};
        if (id === 'notion' && !notionAuthorized && notionAuthorization !== 'idle') {
          if (notionAuthorization === 'expired') return {...row, state: 'expired', can_connect: true,
            can_disconnect: true, reason_code: 'authorization_expired'};
          return {...row, state: 'connecting', connect_url: notionLink, can_connect: false, can_disconnect: true,
            expires_at: new Date(Date.now() + 60000).toISOString()};
        }
        if (id === 'slack' && slackAuthorized || id === 'notion' && notionAuthorized ||
            id === 'clickup' || id === 'microsoft_teams') {
          return {...row, state: 'connected', account: {verified: true, state: 'verified'}};
        }
        return {...row, can_connect: true, state: id === 'slack' && slackRevoked ? 'disconnected' : 'not_configured'};
      });
      await route.fulfill({json: {organization_id, agent_id, profile_id, read_only: false, integrations}});
    }
    await page.route('**/api/agents/*/integrations?*', integrationSnapshot);
    await page.route('**/api/agents/*/integrations/notion/*?*', async route => {
      const request = route.request();
      assert.equal(request.method(), 'POST');
      const url = new URL(request.url());
      assert.equal(url.searchParams.get('organization_id'), org);
      assert.equal(url.pathname.split('/')[3], 'a2000000-0000-0000-0000-000000000001');
      assert.equal(url.searchParams.get('profile_id') || 'default', 'default');
      const key = request.postDataJSON().idempotency_key;
      assert.match(key, /^[0-9a-f-]{36}$/);
      const action = url.pathname.split('/').at(-1);
      oauthWrites.push({action, key});
      notionAuthorization = action === 'connect' ? 'connecting' : 'idle';
      await integrationSnapshot(route);
    });
    await page.route('**/api/organization/tool-preferences/*/verify?*', async route => {
      const request = route.request();
      const url = new URL(request.url());
      const body = request.postDataJSON();
      verificationWrites.push({kind: url.pathname.split('/').at(-2), body});
      assert.equal(body.agent_id, 'a2000000-0000-0000-0000-000000000001');
      assert.equal(body.profile_id, 'default');
      assert.equal(body.confirm_write, true);
      assert.match(body.selection_token, /^[0-9a-f-]{36}$/);
      const kind = url.pathname.split('/').at(-2);
      if (body.provider === 'slack') {
        slackVerificationAttempt++;
        if (slackVerificationAttempt === 1) {
          await route.fulfill({status: 403, json: {detail: {code: 'tool_verification_write_denied'}}});
          return;
        }
        if (slackVerificationAttempt <= 3) {
          await route.fulfill({status: 409, json: {detail: {code: 'tool_verification_uncertain'}}});
          return;
        }
      }
      const pending = (await read()).find(item => item.kind === kind);
      const preference = {...pending, config: body.config, connection_state: 'verified',
        updated_at: new Date().toISOString()};
      proofs.set(kind, preference);
      await route.fulfill({json: {preference}});
    });
    await openIntegrations.click();
    await page.getByRole('heading', {name: 'Integrações das ferramentas da equipe'}).waitFor();
    await page.getByRole('heading', {name: 'Notion', exact: true}).waitFor();
    assert.deepEqual(await page.locator('.tenant-integrations-grid h4').allTextContents(), ['Notion', 'Slack']);
    assert.match(await page.locator('#page-content').textContent(), /Empresa A.*páginas.*workspace/s);
    assert.deepEqual(integrationScopes[0], {organization_id: org, agent_id: 'a2000000-0000-0000-0000-000000000001', profile_id: 'default'});
    assert.equal(await page.getByRole('button', {name: 'Conectar conta'}).count(), 2);
    await page.screenshot({path: `${output}/destino-integracoes-${width}.png`});
    await page.reload();
    await page.getByRole('heading', {name: 'Notion', exact: true}).waitFor();
    assert.deepEqual(integrationScopes.at(-1), integrationScopes[0]);
    let firstProfile;
    if (width === 390) {
      firstProfile = new URL(page.url()).hash;
      await page.locator('#mobile-menu').click();
      const agents = page.locator('#agent-picker');
      await agents.locator('.shell-picker-trigger').click();
      await agents.getByRole('option', {name: /Diretor Comercial/}).click();
      await page.getByRole('heading', {name: 'Notion', exact: true}).waitFor();
      assert.equal(integrationScopes.at(-1).profile_id, 'comercial');
      const profileScope = page.url();
      await page.reload();
      await page.getByRole('heading', {name: 'Slack', exact: true}).waitFor();
      assert.equal(page.url(), profileScope);
      assert.equal(integrationScopes.at(-1).profile_id, 'comercial');
      await page.evaluate(hash => {location.hash = hash;}, firstProfile);
      await page.getByText('Agente selecionado · Steve', {exact: true}).waitFor();
      await page.evaluate(hash => {location.hash = hash;}, new URL(profileScope).hash);
      await page.getByText('Agente selecionado · Diretor Comercial', {exact: true}).waitFor();
      await page.getByRole('heading', {name: 'Slack', exact: true}).waitFor();
      assert.equal(integrationScopes.at(-1).profile_id, 'comercial');
      assert.equal(await page.getByRole('button', {name: 'Configurar e verificar destino'}).count(), 0);
    }
    if (width === 390) {
      await page.evaluate(hash => {location.hash = hash;}, firstProfile);
      await page.getByText('Agente selecionado · Steve', {exact: true}).waitFor();
      await page.getByRole('heading', {name: 'Notion', exact: true}).waitFor();
    }
    const notionCard = page.locator('[data-integration=notion]');
    await notionCard.getByRole('button', {name: 'Conectar conta'}).press('Enter');
    const authorizeNotion = notionCard.getByRole('link', {name: 'Continuar autorização de Notion em nova aba'});
    await authorizeNotion.waitFor();
    assert.equal(await authorizeNotion.evaluate(node => node === document.activeElement), true);
    assert.equal(await notionCard.getByRole('button', {name: 'Configurar e verificar destino'}).count(), 0);
    await notionCard.getByRole('button', {name: 'Cancelar conexão'}).click();
    await notionCard.getByRole('button', {name: 'Conectar conta'}).press('Enter');
    await authorizeNotion.waitFor();
    notionAuthorization = 'expired';
    await page.getByRole('button', {name: 'Atualizar', exact: true}).click();
    const renew = notionCard.getByRole('button', {name: 'Gerar novo link'});
    await renew.waitFor();
    assert.equal(await notionCard.getByRole('button', {name: 'Cancelar conexão'}).count(), 1);
    await notionCard.scrollIntoViewIfNeeded();
    await page.screenshot({path: `${output}/autorizacao-expirada-${width}.png`});
    await renew.press('Enter');
    await authorizeNotion.waitFor();
    await notionCard.scrollIntoViewIfNeeded();
    await page.screenshot({path: `${output}/autorizacao-pendente-${width}.png`});
    assert.equal(await authorizeNotion.getAttribute('href'), notionLink);
    assert.equal(await authorizeNotion.getAttribute('target'), '_blank');
    assert.equal(await authorizeNotion.getAttribute('rel'), 'noopener noreferrer');
    await page.context().route('https://connect.composio.dev/**', route => route.abort());
    const simulatedConsent = new URL('/fixture/notion-consent', base).href;
    await authorizeNotion.evaluate((link, url) => {link.href = url;}, simulatedConsent);
    const returnURL = page.url();
    const [popup] = await Promise.all([page.waitForEvent('popup'), authorizeNotion.click()]);
    await popup.getByRole('heading', {name: 'Autorização simulada do Notion'}).waitFor({timeout: 5000});
    await popup.close();
    assert.equal(page.url(), returnURL);
    assert.equal(await notionCard.getByRole('button', {name: 'Configurar e verificar destino'}).count(), 0);
    notionAuthorized = true;
    slackAuthorized = true;
    await page.evaluate(() => document.dispatchEvent(new Event('visibilitychange')));
    await notionCard.getByRole('button', {name: 'Configurar e verificar destino'}).waitFor();
    assert.equal(await notionCard.getByText('Destino verificado', {exact: true}).count(), 0);
    assert.deepEqual(oauthWrites.map(write => write.action), ['connect', 'disconnect', 'connect', 'connect']);
    assert.equal(new Set(oauthWrites.map(write => write.key)).size, oauthWrites.length);
    const slackCard = page.locator('[data-integration=slack]');
    await slackCard.getByRole('button', {name: 'Configurar e verificar destino'}).press('Enter');
    const slackHeading = page.getByRole('heading', {name: 'Verificar destino no Slack'});
    await slackHeading.waitFor();
    assert.equal(await slackHeading.evaluate(node => node === document.activeElement), true);
    await slackHeading.press('Escape');
    await slackHeading.waitFor({state: 'hidden'});
    const openSlack = slackCard.getByRole('button', {name: 'Configurar e verificar destino'});
    assert.equal(await openSlack.evaluate(node => node === document.activeElement), true);
    await openSlack.press('Enter');
    await page.getByText('Conta conectada · Doers Workspace', {exact: true}).waitFor();
    const slackDestination = page.getByLabel('Canal do Slack', {exact: true});
    await slackDestination.selectOption({label: '#produto'});
    const channelSearch = page.getByRole('searchbox', {name: 'Buscar canal pelo nome'});
    await channelSearch.fill('lançamento');
    await channelSearch.press('Enter');
    await page.getByText('Esta página expirou. Recarregue a lista para continuar.', {exact: true}).waitFor();
    await page.getByRole('button', {name: 'Recarregar lista', exact: true}).press('Enter');
    await page.getByRole('button', {name: 'Buscar em mais páginas', exact: true}).waitFor();
    assert.equal(await slackDestination.inputValue(), 'C123456');
    await channelSearch.press('Enter');
    await slackDestination.selectOption({label: '#lancamento'});
    await captureVerification(page, 'destino-slack', width);
    const verify = page.getByRole('button', {name: 'Verificar leitura e escrita'});
    await verify.click();
    assert.equal(verificationWrites.length, 0);
    await page.getByRole('checkbox', {name: /Autorizo/}).check();
    await verify.press('Enter');
    await page.getByText(/O serviço recusou a gravação de teste/).waitFor();
    assert.equal(await verify.evaluate(node => node === document.activeElement), true);
    await verify.press('Enter');
    const uncertain = page.getByText(/A tentativa anterior pode ter criado um registro/);
    await uncertain.waitFor();
    await page.reload();
    await openSlack.press('Enter');
    await page.getByRole('button', {name: 'Carregar mais', exact: true}).click();
    await slackDestination.selectOption({label: '#lancamento'});
    await uncertain.waitFor();
    const confirmTest = page.getByRole('checkbox', {name: /Autorizo.*#lancamento/});
    await confirmTest.check();
    await page.getByRole('button', {name: 'Retomar tentativa anterior'}).press('Enter');
    await uncertain.waitFor();
    await page.getByRole('button', {name: 'Conferi o destino e quero autorizar outro teste'}).press('Enter');
    assert.equal(await confirmTest.isChecked(), false);
    await confirmTest.check();
    await verify.press('Enter');
    await page.getByText('Leitura e escrita verificadas em #lancamento. O registro de teste foi criado.').waitFor();
    await slackCard.getByText('Destino verificado', {exact: true}).waitFor();
    const slackWrites = verificationWrites.filter(item => item.body.provider === 'slack');
    assert.equal(slackWrites.length, 4);
    assert.deepEqual(slackWrites[0], slackWrites[1]);
    assert.equal(slackWrites[1].body.idempotency_key, slackWrites[2].body.idempotency_key);
    assert.notEqual(slackWrites[1].body.selection_token, slackWrites[2].body.selection_token);
    assert.notEqual(slackWrites[2].body.idempotency_key, slackWrites[3].body.idempotency_key);
    assert.deepEqual(slackWrites[3].body.config, {destination_id: 'C123457', team_id: 'T12345'});
    await page.keyboard.press('Escape');
    await slackHeading.waitFor({state: 'hidden'});
    await slackCard.getByRole('button', {name: 'Alterar destino', exact: true}).click();
    await page.getByRole('button', {name: 'Carregar mais', exact: true}).click();
    await slackDestination.locator('option', {hasText: 'Último destino verificado neste perfil'}).waitFor({state: 'attached'});
    const latestSlack = await slackDestination.inputValue();
    assert.equal(latestSlack, '', 'Rever o destino exige nova seleção e confirmação.');
    await page.getByRole('button', {name: 'Cancelar', exact: true}).click();

    await notionCard.getByRole('button', {name: 'Configurar e verificar destino'}).click();
    await page.getByRole('heading', {name: 'Verificar destino no Notion'}).waitFor();
    await page.getByText('Conta conectada · Estúdio de operações', {exact: true}).waitFor();
    await page.getByRole('button', {name: 'Carregar mais', exact: true}).click();
    await page.getByLabel('Banco de dados do Notion', {exact: true}).selectOption({label: 'Playbook de operações'});
    for (const [label, value] of [['Título', 'Nome'], ['Responsável', 'Pessoa'], ['Situação', 'Estado'],
      ['Prazo', 'Data de entrega'], ['Descrição', 'Detalhes']]) {
      await page.getByLabel(label, {exact: true}).selectOption({label: value});
    }
    await page.getByRole('listitem').filter({hasText: /^A fazer$/}).waitFor();
    await page.getByLabel('Responsável padrão', {exact: true}).selectOption({label: 'Marina Alves'});
    await page.locator('summary', {hasText: 'Mapear situações da Doers'}).press('Enter');
    await page.getByLabel('A fazer', {exact: true}).selectOption('A fazer');
    await captureVerification(page, 'mapeamento-notion', width);
    await page.getByRole('checkbox', {name: /Autorizo/}).check();
    assert.match(await page.locator('[data-confirm-text]').textContent(), /atribuída a Marina Alves.*situação será A fazer/);
    await page.locator('[data-confirm-text]').scrollIntoViewIfNeeded();
    await page.screenshot({path: `${output}/confirmacao-notion-${width}.png`});
    await verify.click();
    await page.getByText('Leitura e escrita verificadas em Playbook de operações. O registro de teste foi criado.').waitFor();
    const notionWrite = verificationWrites.find(item => item.body.provider === 'notion');
    assert.deepEqual(notionWrite.body.config, {destination_id: '10000000-0000-0000-0000-000000000102',
      fields: {title: 'Nome', assignee: 'Pessoa', status: 'Estado', due_at: 'Data de entrega', description: 'Detalhes'},
      assignee_id: notionAssignee, status_map: {todo: 'A fazer'}});
    assert(discoveryCalls.some(item => item.provider === 'slack' && item.cursor === '11111111-1111-1111-1111-111111111111'));
    assert(discoveryCalls.some(item => item.provider === 'notion' && item.cursor === '22222222-2222-2222-2222-222222222222'));
    await captureVerification(page, 'destino-verificado', width);
    await page.getByRole('button', {name: 'Fechar', exact: true}).click();

    slackRevoked = true;
    slackAuthorized = false;
    await page.getByRole('button', {name: 'Atualizar', exact: true}).click();
    await slackCard.getByText('Reconecte a conta neste perfil e verifique o destino novamente.').waitFor();
    assert.equal(await slackCard.getByText('Destino verificado', {exact: true}).count(), 0);
    await slackCard.scrollIntoViewIfNeeded();
    await page.screenshot({path: `${output}/reconexao-${width}.png`});
    assert(statusReads.some(item => item.kind === 'communication'));
    assert(statusReads.every(item => item.organization_id === org &&
      item.agent_id === 'a2000000-0000-0000-0000-000000000001' && item.profile_id === 'default'));
    slackRevoked = false;
    slackAuthorized = true;
    await page.getByRole('button', {name: 'Atualizar', exact: true}).click();
    await slackCard.getByRole('button', {name: 'Verificar novamente', exact: true}).waitFor();
    assert.equal(await slackCard.getByText('Destino verificado', {exact: true}).count(), 0);
    if (width === 390) {
      const scope = page.url();
      await page.route('**/api/agents?*', route => route.fulfill({json: {organization_id: org, agents: []}}));
      await page.reload();
      assert.equal(page.url(), scope);
      await page.getByText('Cadastre um agente nesta organização para conectar as ferramentas. As escolhas estão salvas.').waitFor();
      assert.deepEqual(await page.locator('.org-tools-pending li').allTextContents(), ['Notion', 'Slack']);
      await page.screenshot({path: `${output}/integracoes-sem-agentes-${width}.png`});
      await page.unroute('**/api/agents?*');
    }
    await page.route('**/api/organization/tool-preferences?*', async route => {
      const response = await route.fetch();
      const result = await response.json();
      await route.fulfill({response, json: {...result, preferences:
        result.preferences.map(item => proofs.get(item.kind) ?? item)}});
    }, {times: 1});
    await page.getByRole('link', {name: 'Voltar às ferramentas da equipe'}).click();
    await page.getByText('Última verificação registrada', {exact: true}).first().waitFor();
    assert.equal(await page.getByText('Última verificação registrada', {exact: true}).count(), 2);
    await page.screenshot({path: `${output}/resumo-verificacao-${width}.png`});
    await page.reload();
    await page.getByRole('link', {name: 'Escolher ferramentas'}).waitFor();
    assert.deepEqual((await read()).map(item => item.provider), ['notion', 'slack']);
    await page.getByRole('link', {name: 'Escolher ferramentas'}).click();
    assert.equal(await page.getByRole('radio', {name: /Notion/}).isChecked(), true);

    await page.getByRole('radio', {name: 'ClickUp'}).check();
    await page.getByRole('button', {name: 'Continuar', exact: true}).click();
    await page.getByRole('radio', {name: 'Microsoft Teams'}).check();
    await page.getByRole('button', {name: 'Concluir', exact: true}).click();
    await page.getByRole('link', {name: 'Abrir integrações'}).click();
    await page.locator('[data-integration=clickup]').getByRole('button', {name: 'Configurar e verificar destino'}).click();
    await page.getByLabel('Workspace do ClickUp', {exact: true}).selectOption('41');
    await page.getByLabel('Espaço', {exact: true}).selectOption('42');
    await page.getByLabel('Pasta ou lista', {exact: true}).selectOption('folder:43');
    await page.getByLabel('Lista', {exact: true}).selectOption('44');
    await page.getByLabel('Responsável padrão', {exact: true}).selectOption('81');
    await page.locator('summary', {hasText: 'Mapear situações da Doers'}).press('Enter');
    await page.getByLabel('A fazer', {exact: true}).selectOption('Backlog');
    await page.getByLabel('Concluído', {exact: true}).selectOption('Pronto');
    await captureVerification(page, 'destino-clickup', width);
    await page.getByRole('checkbox', {name: /Autorizo/}).check();
    await page.locator('[data-confirm-text]').scrollIntoViewIfNeeded();
    await page.screenshot({path: `${output}/confirmacao-clickup-${width}.png`});
    await verify.click();
    await page.getByText('Leitura e escrita verificadas em Entregas. O registro de teste foi criado.').waitFor();
    await page.getByRole('button', {name: 'Fechar', exact: true}).click();
    assert.deepEqual(verificationWrites.find(item => item.body.provider === 'clickup').body.config,
      {destination_id: '44', assignee_id: '81', status_map: {todo: 'Backlog', completed: 'Pronto'}});
    assert.deepEqual(discoveryCalls.filter(item => item.provider === 'clickup' && !item.scope?.destination_id).map(item => item.scope), [
      null, {workspace_id: '41'}, {workspace_id: '41', space_id: '42'},
      {workspace_id: '41', space_id: '42', folder_id: '43'},
    ]);
    assert(discoveryCalls.some(item => item.provider === 'clickup' && item.scope?.resource === 'assignees' && item.scope.destination_id === '44'));

    await page.locator('[data-integration=microsoft_teams]').getByRole('button', {name: 'Configurar e verificar destino'}).click();
    await page.getByLabel('Time', {exact: true}).selectOption(teamId);
    await page.getByLabel('Canal do Microsoft Teams', {exact: true}).selectOption({label: 'Produto'});
    await captureVerification(page, 'destino-teams', width);
    await page.getByRole('checkbox', {name: /Autorizo/}).check();
    await verify.click();
    await page.getByText('Leitura e escrita verificadas em Produto. O registro de teste foi criado.').waitFor();
    await page.getByRole('button', {name: 'Fechar', exact: true}).click();
    assert.deepEqual(verificationWrites.find(item => item.body.provider === 'microsoft_teams').body.config,
      {destination_id: '19:produto@thread.skype', team_id: teamId});
    assert.deepEqual(discoveryCalls.filter(item => item.provider === 'microsoft_teams').map(item => item.scope),
      [null, {team_id: teamId}]);
    await page.getByRole('link', {name: 'Voltar às ferramentas da equipe'}).click();
    await page.getByRole('link', {name: 'Escolher ferramentas'}).click();

    if (width === 390) await page.locator('#mobile-menu').click();
    const picker = page.locator('#workspace-picker');
    await picker.locator('.shell-picker-trigger').click();
    await picker.getByRole('option', {name: /Empresa B/}).click();
    await page.getByText('Somente o titular pode alterar as ferramentas.', {exact: true}).waitFor();
    assert.equal(await page.locator('#page-content').evaluate(node => node.inert), false);
    assert.equal(await page.getByRole('radio').count(), 0);
    assert.equal(await page.getByText('Conexão pendente', {exact: true}).count(), 0);
    const reads = [];
    page.on('request', request => {
      const url = new URL(request.url());
      if (url.pathname === path) reads.push(url.searchParams.get('organization_id'));
    });
    await page.reload();
    await page.getByText('Somente o titular pode alterar as ferramentas.', {exact: true}).waitFor();
    assert.match(await page.locator('#breadcrumb-agent').textContent(), /Empresa B/);
    assert.deepEqual(reads, [otherOrg]);
    assert.equal(await page.getByRole('radio').count(), 0);
    await page.screenshot({path: `${output}/somente-leitura-${width}.png`});
    if (width === 390) {
      await page.route('**/api/organizations', async route => {
        const response = await route.fetch();
        const result = await response.json();
        await route.fulfill({response, json: {
          ...result, organizations: result.organizations.filter(item => item.id !== otherOrg),
        }});
      });
      await page.reload();
      await page.getByRole('heading', {name: 'Onde sua equipe organiza tarefas?'}).waitFor();
      assert.match(await page.locator('#breadcrumb-agent').textContent(), /Empresa A/);
      assert.deepEqual(reads, [otherOrg, org]);
    }
    assert.deepEqual(errors, []);
    console.log(`PASS ${width}px: escolha, catálogo paginado, seleção, verificação/retry, escopo e captura.`);
  } finally {
    await browser.close();
  }
}

await resetTools();
const inviteBrowser = await chromium.launch({headless: true, executablePath, args});
try {
  const page = await inviteBrowser.newPage({viewport: {width: 390, height: 844}});
  await page.goto(new URL('/test-inbox', base).href);
  await page.getByRole('link', {name: 'Abrir convite válido fictício'}).click();
  await page.getByLabel('Nova senha', {exact: true}).fill(signupPassword);
  await page.getByLabel('Confirme a nova senha').fill(signupPassword);
  await page.getByRole('button', {name: 'Concluir cadastro'}).click();
  await page.getByText(/Convite aceito/).waitFor();
  await login(page, signupPassword);
  await page.getByRole('heading', {name: 'Onde sua equipe organiza tarefas?'}).waitFor();
  assert.equal(new URL(page.url()).hash, '#organization-tools');
  await page.reload();
  await page.getByRole('heading', {name: 'Onde sua equipe organiza tarefas?'}).waitFor();
  assert.equal(await page.getByRole('link', {name: 'Pular para depois'}).getAttribute('href'), '#overview');
  await page.getByRole('link', {name: 'Pular para depois'}).click();
  await page.getByRole('heading', {name: 'Visão geral'}).waitFor();
  await page.goto(new URL('/#organization-tools', base).href);
  assert.equal(await page.getByRole('link', {name: 'Pular para depois'}).getAttribute('href'), '#organization');
  console.log('PASS convite: titular abre o onboarding e pode pular para a visão geral.');
} finally {
  await inviteBrowser.close();
  const restored = await fetch(new URL('/auth/v1/user', base), {
    method: 'PUT', headers, body: JSON.stringify({password}),
  });
  assert([200, 422].includes(restored.status));
}
