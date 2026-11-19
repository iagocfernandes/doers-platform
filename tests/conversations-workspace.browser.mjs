import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';

const {chromium} = await import(process.env.DOERS_BROWSER_MODULE || 'playwright');
const base = process.env.DOERS_CONVERSATIONS_FIXTURE || 'http://127.0.0.1:4206';
if (new URL(base).hostname !== '127.0.0.1') throw Error('Use a disposable loopback fixture.');
const output = path.resolve('test-results/conversations');
await fs.mkdir(output, {recursive: true});
const browser = await chromium.launch({
  executablePath: process.env.DOERS_BROWSER_EXECUTABLE,
  headless: true,
  args: ['--enable-unsafe-swiftshader'],
});

try {
  const context = await browser.newContext({viewport: {width: 1440, height: 900}});
  const page = await context.newPage();
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(base + '/#overview');
  await page.locator('#login-email').fill('operator@example.test');
  await page.locator('#login-password').fill('Fixture-Only-123');
  await page.locator('#login-form button[type="submit"]').click();

  await page.locator('a[data-page="conversations"]').click();
  await page.locator('[data-kind="group"]').click();
  await page.locator('input[name="work-title"]').fill('Operação da fazenda');
  await page.locator('input[name="group-profile"][value="default"]').check();
  await page.locator('input[name="group-profile"][value="ops-operator"]').check();
  await page.getByRole('button', {name: 'Criar grupo', exact: true}).click();

  const group = page.locator('.oa-hub[data-conversation-kind="group"]');
  const composer = group.locator('.oa-compose textarea');
  await composer.fill('Steve, delegue agora a Operações a tarefa de conferir o estoque de ração.');
  await composer.press('Enter');
  const receipt = group.locator('.cwa-result');
  await receipt.locator('summary').waitFor({timeout: 60000});
  await receipt.locator('summary').click();
  assert.match(await receipt.innerText(), /12 sacos/);
  assert.match(await group.locator('.cwa-card').first().innerText(), /Steve/);
  await page.screenshot({path: path.join(output, 'grupo-desktop.png')});

  await page.reload();
  await receipt.waitFor();
  await page.getByRole('button', {name: /ao Escritório|no escritório/i}).last().click();
  await page.locator('.ol-drawer:not([hidden]) .cwa-result').waitFor();
  await page.getByRole('button', {name: /Abrir em Conversas/i}).click();
  await page.locator('.conversations-page .cwa-result').waitFor();

  await page.setViewportSize({width: 390, height: 844});
  if (await receipt.getAttribute('open') === null) await receipt.locator('summary').click();
  assert.match(await receipt.innerText(), /12 sacos/);
  await page.screenshot({path: path.join(output, 'grupo-celular.png')});
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await page.setViewportSize({width: 1440, height: 900});
  await page.locator('#workspace-picker .shell-picker-trigger').click();
  await page.getByRole('option', {name: /Empresa B/}).click();
  await page.locator('body[data-area="office"] .ol-page').waitFor();
  assert.equal(await page.locator('a[data-page="conversations"]').isVisible(), false);
  assert.equal(await page.locator('.conversations-page').count(), 0);
  assert.equal(await page.getByRole('button', {name: 'Abrir em Conversas'}).count(), 0);
  assert.deepEqual(errors, []);
  console.log('PASS: sidebar, group handoff, inline delivery, reload, Office round trip and mobile.');
} finally {
  await browser.close();
}
