import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {mkdtemp, rm, writeFile} from 'node:fs/promises';
import {createServer} from 'node:net';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {setTimeout as wait} from 'node:timers/promises';

const sandbox = await mkdtemp(join(tmpdir(), 'doers-full-database-shell-'));
let child, browser;
try {
  const manifest = join(sandbox, 'structure.json');
  const linked = {type: 'view', database: 'processes', view: 'table'};
  await writeFile(manifest, JSON.stringify({
    pages: [{key: 'operations', title: 'Operações', parent_key: null,
      blocks: [linked, {type: 'database', database: 'processes'}]}],
    databases: [{key: 'processes', title: 'Processos', description: 'Procedimentos da equipe.', fields: [],
      views: [{key: 'table', name: 'Tabela', layout: 'table'}]}],
  }), {mode: 0o600});

  const port = await new Promise((resolve, reject) => {
    const probe = createServer();
    probe.once('error', reject);
    probe.listen(0, '127.0.0.1', () => {
      const {port} = probe.address();
      probe.close(error => error ? reject(error) : resolve(port));
    });
  });
  const base = 'http://127.0.0.1:' + port;
  let startup = '';
  child = spawn(process.env.DOERS_TEST_PYTHON || 'python3', [
    'scripts/serve-ui-fixture.py', '--work-preview', '--workspace-structure', manifest, '--port', String(port),
  ], {stdio: ['ignore', 'ignore', 'pipe']});
  child.stderr.setEncoding('utf8').on('data', chunk => { startup += chunk; });
  let ready = false;
  for (let attempt = 0; attempt < 30 && !ready && child.exitCode === null; attempt++) {
    ready = await fetch(base + '/api/config', {headers: {'X-Doers-Client': 'panel'}}).then(r => r.ok).catch(() => false);
    if (!ready) await wait(150);
  }
  assert(ready, startup);

  const {chromium} = await import(process.env.DOERS_BROWSER_MODULE || 'playwright');
  browser = await chromium.launch({
    headless: true,
    ...(process.env.DOERS_BROWSER_EXECUTABLE && {executablePath: process.env.DOERS_BROWSER_EXECUTABLE}),
  });
  for (const width of [1440, 390]) {
    const page = await browser.newPage({viewport: {width, height: 850}});
    page.setDefaultTimeout(8000);
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    const workspace = page.locator('[data-workspace-pages-host]');
    const editor = workspace.locator('.tiptap');
    const topbar = page.locator('.app-shell > .topbar');
    const doers = page.locator('#sidebar');
    const sidebar = workspace.getByRole(width < 900 ? 'dialog' : 'complementary', {name: 'Navegação do espaço de trabalho'});
    const compact = workspace.getByRole('button', {name: 'Navegação do espaço', exact: true});
    const verifyNormalSidebar = async () => {
      if (width < 900) {
        await sidebar.waitFor({state: 'hidden'});
        await compact.click();
        await sidebar.waitFor();
        await page.keyboard.press('Escape');
        await sidebar.waitFor({state: 'hidden'});
      } else await sidebar.waitFor();
    };
    const focused = locator => locator.evaluate(el => el === document.activeElement);

    await page.goto(base + '/#work/pages');
    await page.locator('#login-email').fill('operator@example.test');
    await page.locator('#login-password').fill('Fixture-Only-123');
    await page.locator('#login-form button[type=submit]').click();
    await workspace.locator('.workspace-pages__root-link').filter({hasText: /^Operações$/}).click();
    await editor.getByText('Tabela', {exact: true}).waitFor();
    await topbar.waitFor();
    await verifyNormalSidebar();
    const open = workspace.getByRole('button', {name: 'Abrir navegação', exact: true});
    await open.waitFor({state: 'hidden'});
    await editor.getByRole('link', {name: 'Processos', exact: true}).click();

    await open.waitFor();
    await workspace.getByText('Procedimentos da equipe.', {exact: true}).waitFor();
    await workspace.getByRole('columnheader').first().waitFor();
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
    const share = workspace.getByLabel('Compartilhar link da página');
    await share.click();
    const url = workspace.getByRole('textbox', {name: 'Endereço da página'});
    const canonical = new URL(page.url());
    canonical.search = new URLSearchParams({
      organization_id: 'a1000000-0000-0000-0000-000000000001',
      agent_id: 'a2000000-0000-0000-0000-000000000001',
      profile_id: 'default',
    });
    assert.equal(await url.inputValue(), canonical.href);
    const panel = workspace.locator('.workspace-pages__page-link > div');
    const bounds = await panel.boundingBox();
    assert.equal(bounds.width, Math.min(440, width - 24), `Largura de Compartilhar em ${width}px`);
    assert(bounds.x >= 12 && bounds.x + bounds.width <= width - 12);
    assert(await url.evaluate(node => node.scrollHeight === node.clientHeight && node.scrollWidth === node.clientWidth),
      'O endereço inteiro deve caber no campo com quebra de linha');
    await page.context().grantPermissions(['clipboard-read', 'clipboard-write']);
    await workspace.getByRole('button', {name: 'Copiar link', exact: true}).click();
    await panel.getByRole('status').getByText('Link copiado').waitFor();
    assert.equal(await page.evaluate(() => navigator.clipboard.readText()), canonical.href);
    await url.press('Escape');
    assert(await focused(share));
    assert.equal(await open.getAttribute('aria-expanded'), 'false');
    await Promise.all([sidebar, topbar, doers].map(loc => loc.waitFor({state: 'hidden'})));
    assert.equal(await page.locator('.app-shell').evaluate(el => getComputedStyle(el).marginInlineStart), '0px');
    await open.press('Enter');

    await sidebar.waitFor();
    const close = width < 900 ? sidebar.getByRole('button', {name: 'Fechar navegação', exact: true})
      : workspace.getByRole('button', {name: 'Recolher navegação', exact: true});
    if (width < 900) assert.equal(await sidebar.getAttribute('aria-modal'), 'true');
    else assert.equal(await close.getAttribute('aria-expanded'), 'true');
    if (width > 760) await doers.waitFor();
    else {
      const globalMenu = page.locator('#mobile-menu');
      await globalMenu.click();
      await doers.waitFor();
      await page.keyboard.press('Escape');
      await doers.waitFor({state: 'hidden'});
      assert(await focused(globalMenu));
      await close.focus();
    }
    await page.keyboard.press('Escape');
    await sidebar.waitFor({state: 'hidden'});
    assert(await focused(open));
    assert.equal(await open.getAttribute('aria-expanded'), 'false');

    await workspace.getByRole('navigation', {name: 'Caminho da página'})
      .getByRole('button', {name: 'Operações', exact: true}).click();
    await topbar.waitFor();
    await verifyNormalSidebar();
    await open.waitFor({state: 'hidden'});
    if (width === 1440) {
      await sidebar.getByRole('button', {name: 'Nova página', exact: true}).click();
      const form = workspace.getByRole('dialog', {name: 'Nova página', exact: true});
      await form.getByLabel('Conteúdo inicial').selectOption({label: 'Tabela'});
      assert.equal(await form.getByLabel('Título', {exact: true}).inputValue(), 'Processos');
      await form.getByLabel('Título', {exact: true}).fill('Rotinas de operações');
      await form.getByRole('button', {name: 'Criar página'}).click();
      await workspace.getByRole('heading', {name: 'Rotinas de operações'}).waitFor();
      await open.waitFor();
      await workspace.getByText('Procedimentos da equipe.', {exact: true}).waitFor();
      await page.reload();
      await workspace.getByRole('columnheader').first().waitFor();
      await open.waitFor();
    }
    assert.deepEqual(errors, []);
  }
  console.log('PASS: full-page database navigation, keyboard focus, mobile menu, and normal page shell.');
} finally {
  await browser?.close();
  child?.kill();
  await rm(sandbox, {recursive: true, force: true});
}
