// Run against scripts/serve-ui-fixture.py only. This flow changes synthetic accounts and tools.
import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';

const {chromium} = await import(process.env.DOERS_BROWSER_MODULE || 'playwright');
const base = new URL(process.env.DOERS_FIXTURE_BASE_URL || 'http://127.0.0.1:4199');
assert.equal(base.hostname, '127.0.0.1', 'Use the disposable loopback fixture.');
const output = process.env.DOERS_SCREENSHOT_DIR || '/tmp/doers-onboarding-review';
const org = 'a1000000-0000-0000-0000-000000000001';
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

for (const width of [1440, 390]) {
  await resetTools();
  const browser = await chromium.launch({headless: true, executablePath, args});
  try {
    const page = await browser.newPage({viewport: {width, height: width === 1440 ? 900 : 844}, reducedMotion: 'reduce'});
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
    await page.route('**/api/organization/tool-preferences/tasks?*', async route => {
      attempts.push(route.request().postDataJSON());
      if (attempts.length === 1) {
        await route.fulfill({status: 503, json: {detail: {message: 'Erro sintético'}}});
      } else {
        await route.continue();
      }
    });
    const continueButton = page.getByRole('button', {name: 'Continuar', exact: true});
    await continueButton.press('Enter');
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
    await page.getByRole('link', {name: 'Abrir integrações'}).waitFor();
    await page.screenshot({path: `${output}/resumo-${width}.png`});

    await page.getByRole('link', {name: 'Voltar ao painel'}).click();
    await page.reload();
    await page.getByRole('link', {name: 'Escolher ferramentas'}).waitFor();
    assert.deepEqual((await read()).map(item => item.provider), ['notion', 'slack']);
    await page.getByRole('link', {name: 'Escolher ferramentas'}).click();
    assert.equal(await page.getByRole('radio', {name: /Notion/}).isChecked(), true);

    if (width === 390) await page.locator('#mobile-menu').click();
    const picker = page.locator('#workspace-picker');
    await picker.locator('.shell-picker-trigger').click();
    await picker.getByRole('option', {name: /Empresa B/}).click();
    await page.getByText('Somente o titular pode alterar as ferramentas.', {exact: true}).waitFor();
    assert.equal(await page.locator('#page-content').evaluate(node => node.inert), false);
    assert.equal(await page.getByRole('radio').count(), 0);
    assert.equal(await page.getByText('Conexão pendente', {exact: true}).count(), 0);
    await page.screenshot({path: `${output}/somente-leitura-${width}.png`});
    assert.deepEqual(errors, []);
    console.log(`PASS ${width}px: escolha, teclado, adiar, persistência, escopo e leitura.`);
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
  await page.getByRole('link', {name: 'Pular para depois'}).click();
  await page.getByRole('heading', {name: 'Visão geral'}).waitFor();
  console.log('PASS convite: titular abre o onboarding e pode pular para a visão geral.');
} finally {
  await inviteBrowser.close();
  const restored = await fetch(new URL('/auth/v1/user', base), {
    method: 'PUT', headers, body: JSON.stringify({password}),
  });
  assert([200, 422].includes(restored.status));
}
