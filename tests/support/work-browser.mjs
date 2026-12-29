/** Opens the local fixture in a real browser, signed in. It only has invented data and closes with `end()`.
 *  Environment: DOERS_TEST_PYTHON, DOERS_BROWSER_MODULE and DOERS_BROWSER_EXECUTABLE. With DOERS_BROWSER_SHOTS, `shot` keeps pictures there. */
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {createServer} from 'node:net';
import {setTimeout as wait} from 'node:timers/promises';

export async function openWork({hash = '#work', width = 1440, height = 900, scheme = 'light', touch = false, args = []} = {}) {
  const port = await new Promise((resolve, reject) => {
    const probe = createServer();
    probe.once('error', reject);
    probe.listen(0, '127.0.0.1', () => {
      const {port} = probe.address();
      probe.close(error => error ? reject(error) : resolve(port));
    });
  });
  const url = 'http://127.0.0.1:' + port;
  let said = '';
  const child = spawn(process.env.DOERS_TEST_PYTHON || 'python3', ['scripts/serve-ui-fixture.py', '--work-preview', '--port', String(port), ...args],
    {stdio: ['ignore', 'ignore', 'pipe']});
  process.once('exit', () => child.kill());
  child.stderr.setEncoding('utf8').on('data', chunk => {said += chunk;});
  let ready = false;
  for (let attempt = 0; attempt < 60 && !ready && child.exitCode === null; attempt++) {
    ready = await fetch(url + '/api/config', {headers: {'X-Doers-Client': 'panel'}}).then(response => response.ok).catch(() => false);
    if (!ready) await wait(150);
  }
  assert(ready, said);
  const {chromium} = await import(process.env.DOERS_BROWSER_MODULE || 'playwright');
  const browser = await chromium.launch({headless: true,
    ...(process.env.DOERS_BROWSER_EXECUTABLE && {executablePath: process.env.DOERS_BROWSER_EXECUTABLE})});
  const page = await browser.newPage({viewport: {width, height}, colorScheme: scheme, hasTouch: touch});
  page.setDefaultTimeout(8000);
  const errors = [], elsewhere = [], writes = [], failed = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('request', request => {
    if (/^https?:/.test(request.url()) && !request.url().startsWith(url)) elsewhere.push(request.url());
    if (request.method() !== 'GET' && request.url().includes('/work')) writes.push(request);
  });
  page.on('response', response => {if (response.status() >= 400) failed.push(response.status() + ' ' + response.url().replace(url, ''));});
  await page.goto(url + '/' + hash);
  await page.locator('#login-email').fill('operator@example.test');
  await page.locator('#login-password').fill('Fixture-Only-123');
  await page.locator('#login-form button[type=submit]').click();
  const workspace = page.locator('[data-workspace-pages-host]');
  return {
    page, url, errors, elsewhere, writes, failed, wait, workspace,
    sidebar: workspace.getByRole('complementary', {name: 'Páginas do workspace'}),
    tree: workspace.getByRole('navigation', {name: 'Hierarquia de páginas'}),
    path: workspace.getByRole('navigation', {name: 'Caminho da página'}),
    title: workspace.getByRole('textbox', {name: 'Título da página'}),
    button: (name, scope = workspace) => scope.getByRole('button', {name, exact: true}),
    place: () => page.evaluate(() => location.hash),
    titled: value => page.waitForFunction(name => document.querySelector('textarea[aria-label="Título da página"]')?.value === name, value),
    saved: () => workspace.locator('.workspace-pages__save-status').filter({hasText: /^Editado agora$/}).waitFor(),
    async shot(name) {
      if (process.env.DOERS_BROWSER_SHOTS) await page.screenshot({path: process.env.DOERS_BROWSER_SHOTS + '/' + name + '.png'});
    },
    async drag(from, to, {part = .5, steps = 8} = {}) {
      // The navigation is drawn again when an answer comes: a line may be gone for an instant.
      const boxOf = async locator => {
        for (let attempt = 0; attempt < 20; attempt++) {
          const box = await locator.boundingBox().catch(() => null);
          if (box) return box;
          await wait(50);
        }
        throw Error('Sem lugar na tela: ' + locator);
      };
      await wait(120);
      const a = await boxOf(from), b = await boxOf(to);
      await page.mouse.move(a.x + Math.min(60, a.width / 2), a.y + a.height / 2);
      await page.mouse.down();
      await page.mouse.move(b.x + Math.min(70, b.width / 2), b.y + b.height * part, {steps});
      await page.mouse.up();
    },
    async end() {
      await browser.close().catch(() => {});
      child.kill();
    },
  };
}
