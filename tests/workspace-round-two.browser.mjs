import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {mkdir} from 'node:fs/promises';
import {createServer} from 'node:net';
import {setTimeout as wait} from 'node:timers/promises';

const captures = 'notes/modulos/notion/capturas/rodada-02';
const scope = {
  organization_id: 'a1000000-0000-0000-0000-000000000001',
  agent_id: 'a2000000-0000-0000-0000-000000000001',
  profile_id: 'default',
};
const uuid = '[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}';
const focused = locator => locator.evaluate(node => node === document.activeElement);
const scrollLeft = locator => locator.evaluate(node => node.scrollLeft);
const scrollTop = locator => locator.evaluate(node => node.scrollTop);

function scrollTo(locator, axis, amount) {
  return locator.evaluate((node, {axis, amount}) => new Promise(resolve => {
    const [property, size, clientSize] = axis === 'x' ? ['scrollLeft', 'scrollWidth', 'clientWidth'] : ['scrollTop', 'scrollHeight', 'clientHeight'];
    if (node[size] <= node[clientSize]) throw Error(`O conteúdo precisa rolar no eixo ${axis}.`);
    node.addEventListener('scroll', () => resolve(node[property]), {once: true});
    node[property] = amount;
  }), {axis, amount});
}

async function signIn(page) {
  await page.locator('#login-email').fill('operator@example.test');
  await page.locator('#login-password').fill('Fixture-Only-123');
  await page.locator('#login-form button[type=submit]').click();
}

async function screenshot(page, name) {
  if (!process.env.DOERS_CAPTURE_WORKSPACE) return;
  await mkdir(captures, {recursive: true});
  await page.screenshot({path: `${captures}/${name}-${page.viewportSize().width}.png`, animations: 'disabled', scale: 'css'});
}

function assertCanonicalPage(href, origin) {
  const url = new URL(href);
  assert.equal(url.origin, origin);
  assert.equal(url.pathname, '/');
  assert.deepEqual(Object.fromEntries(url.searchParams), scope);
  assert.match(url.hash, new RegExp(`^#work/pages/${uuid}$`));
}

async function verifyViewport(viewport, chromium) {
  const port = await new Promise((resolve, reject) => {
    const probe = createServer();
    probe.once('error', reject);
    probe.listen(0, '127.0.0.1', () => {
      const {port} = probe.address();
      probe.close(error => error ? reject(error) : resolve(port));
    });
  });
  const origin = `http://127.0.0.1:${port}`;
  const fixture = spawn(process.env.DOERS_TEST_PYTHON || 'python3', [
    'scripts/serve-ui-fixture.py', '--work-preview', '--workspace-round-one', '--port', String(port),
  ], {stdio: ['ignore', 'ignore', 'pipe']});
  let startup = '';
  fixture.stderr.setEncoding('utf8').on('data', chunk => {startup += chunk;});
  const errors = [];
  let browser, page;
  try {
    let ready = false;
    for (let attempt = 0; attempt < 40 && !ready && fixture.exitCode === null; attempt++) {
      ready = await fetch(`${origin}/api/config`, {headers: {'X-Doers-Client': 'panel'}})
        .then(response => response.ok).catch(() => false);
      if (!ready) await wait(150);
    }
    assert(ready, startup);
    browser = await chromium.launch({
      headless: true,
      ...(process.env.DOERS_BROWSER_EXECUTABLE && {executablePath: process.env.DOERS_BROWSER_EXECUTABLE}),
    });
    const mobile = viewport.width < 900;
    page = await browser.newPage({viewport, hasTouch: mobile, deviceScaleFactor: 1, reducedMotion: 'reduce'});
    page.on('pageerror', error => errors.push(error.message));
    await page.addInitScript(() => {
      Object.defineProperty(navigator.clipboard, 'writeText', {
        value: async text => {window.fixtureClipboardText = text;},
      });
    });
    page.setDefaultTimeout(8000);

    const workspace = page.locator('[data-workspace-pages-host]');
    const sidebar = workspace.locator('.workspace-pages__sidebar');
    const tree = sidebar.getByRole('navigation', {name: 'Hierarquia de páginas'});
    const title = workspace.getByRole('textbox', {name: 'Título da página'});
    const button = (name, within = workspace) => within.getByRole('button', {name, exact: true});
    const link = name => tree.getByRole('link', {name, exact: true});
    const toggle = button('Navegação do espaço');
    const openTree = async () => {
      if (!await sidebar.isVisible()) await (mobile ? toggle.tap() : toggle.click());
      await sidebar.waitFor();
    };
    const isOnPage = async name => {
      await title.waitFor();
      await page.waitForFunction(expected => document.querySelector('[aria-label="Título da página"]')?.value === expected, name);
    };
    const href = locator => locator.evaluate(node => node.href);
    const selectPage = async name => {
      await openTree();
      const target = link(name);
      await target.waitFor();
      const url = await href(target);
      assertCanonicalPage(url, origin);
      await target.click();
      await isOnPage(name);
      assert.equal(new URL(page.url()).hash, new URL(url).hash);
      if (mobile) await sidebar.waitFor({state: 'hidden'});
      return url;
    };
    const copyPageLink = async (expected, captureName) => {
      const share = workspace.getByLabel('Compartilhar link da página', {exact: true});
      await share.click();
      const address = workspace.getByRole('textbox', {name: 'Endereço da página'});
      assert.equal(await address.inputValue(), expected);
      if (captureName) await screenshot(page, captureName);
      await button('Copiar link').click();
      await workspace.getByText('Link copiado', {exact: true}).waitFor();
      assert.equal(await page.evaluate(() => window.fixtureClipboardText), expected);
      await address.press('Escape');
      assert(await focused(share));
    };

    await page.goto(`${origin}/#work/pages`);
    await signIn(page);
    const mod = await page.evaluate(() => /Mac/.test(navigator.platform)) ? 'Meta' : 'Control';
    if (mobile) await openTree();
    else await sidebar.waitFor();
    await button('Expandir Projetos', tree).click();
    await button('Expandir Lançamento', tree).click();
    const projectUrl = await selectPage('Projetos');
    const projectLocation = page.url();

    if (mobile) {
      await toggle.tap();
      const panel = workspace.getByRole('dialog', {name: 'Navegação do espaço de trabalho'});
      await panel.waitFor();
      assert.equal(await panel.getAttribute('aria-modal'), 'true');
      await screenshot(page, 'navegacao-aberta');
      await page.goBack();
      await sidebar.waitFor({state: 'hidden'});
      assert.equal(page.url(), projectLocation);
      assert(await focused(toggle));
      await selectPage('Lançamento');
      await page.goBack();
      await isOnPage('Projetos');
      assert.equal(page.url(), projectLocation);
      await sidebar.waitFor({state: 'hidden'});
      await page.goForward();
      await isOnPage('Lançamento');
      await sidebar.waitFor({state: 'hidden'});
      const launchLocation = page.url();
      await toggle.tap();
      await panel.waitFor();
      await page.reload();
      await isOnPage('Lançamento');
      await panel.waitFor();
      assert(await panel.evaluate(node => node.contains(document.activeElement)));
      await page.goBack();
      await panel.waitFor({state: 'hidden'});
      assert.equal(page.url(), launchLocation);
      assert(await focused(toggle));
      await page.goBack();
      await isOnPage('Projetos');
      await page.goForward();
      await isOnPage('Lançamento');

      await toggle.tap();
      await panel.waitFor();
      const globalMenu = page.locator('#mobile-menu');
      const globalDialog = page.getByRole('dialog', {name: 'Navegação da plataforma'});
      await globalMenu.tap();
      await globalDialog.waitFor();
      await panel.waitFor({state: 'hidden'});
      await page.waitForFunction(() => !history.state?.doersWorkspaceDrawer);
      assert(await globalDialog.evaluate(node => node.contains(document.activeElement)));
      await page.keyboard.press('Escape');
      await globalDialog.waitFor({state: 'hidden'});
      assert(await focused(globalMenu));
      await page.goBack();
      await isOnPage('Projetos');
      await page.goForward();
      await isOnPage('Lançamento');
    } else {
      const separator = workspace.getByRole('separator', {name: 'Largura da navegação'});
      const assertWidth = async expected => {
        assert.equal(await separator.getAttribute('aria-valuenow'), String(expected));
        assert(Math.abs((await sidebar.boundingBox()).width - expected) <= 1, `largura visual esperada: ${expected}`);
      };
      await assertWidth(248);
      assert.equal(await separator.getAttribute('aria-valuemin'), '208');
      assert.equal(await separator.getAttribute('aria-valuemax'), '352');
      for (const [key, width] of [['ArrowRight', 264], ['Shift+ArrowRight', 296], ['ArrowLeft', 280],
        ['Shift+ArrowLeft', 248], ['Home', 208], ['End', 352]]) {
        await separator.press(key);
        await assertWidth(width);
      }
      const grip = await separator.boundingBox();
      const x = grip.x + grip.width / 2, y = grip.y + grip.height / 2;
      await page.mouse.move(x, y);
      await page.mouse.down();
      await page.mouse.move(x - 40, y, {steps: 4});
      await assertWidth(312);
      await page.mouse.up();
      await page.reload();
      await isOnPage('Projetos');
      await assertWidth(312);
      await screenshot(page, 'navegacao-redimensionada');

      // Exercise an overflowing tree with a shorter browser window and the same fixture.
      await page.setViewportSize({width: viewport.width, height: 340});
      await button('Expandir Áreas', tree).click();
      const last = link('Lançamento');
      await last.focus();
      const treeOffset = await sidebar.evaluate(node => {
        node.scrollTop = 64;
        return node.scrollTop;
      });
      assert(treeOffset > 0);
      await page.keyboard.press(`${mod}+\\`);
      await sidebar.waitFor({state: 'hidden'});
      assert.equal(await toggle.getAttribute('aria-expanded'), 'false');
      await toggle.click();
      await sidebar.waitFor();
      assert(await focused(last));
      assert.equal(await scrollTop(sidebar), treeOffset);
      assert.equal(await link('Projetos').getAttribute('aria-current'), 'page');
      await toggle.click();
      await sidebar.waitFor({state: 'hidden'});
      await page.setViewportSize(viewport);
      await screenshot(page, 'navegacao-recolhida');
      await page.keyboard.press(`${mod}+\\`);
      await sidebar.waitFor();

      await page.setViewportSize({width: viewport.width, height: 340});
      const originScroll = await scrollTo(sidebar, 'y', 64);
      assert(originScroll > 0);
      const launch = link('Lançamento');
      const launchUrl = await href(launch);
      const context = page.context();
      const openInNewTab = async (url, name, action) => {
        const [tab] = await Promise.all([context.waitForEvent('page', {timeout: 8000}), action()]);
        try {
          tab.setDefaultTimeout(8000);
          await tab.waitForURL(url);
          const tabTitle = tab.getByRole('textbox', {name: 'Título da página'});
          const loginEmail = tab.locator('#login-email');
          await loginEmail.or(tabTitle).waitFor();
          assert.equal(await loginEmail.isVisible(), false, 'A aba abre com a sessão autorizada');
          await tabTitle.waitFor();
          assert.equal(await tabTitle.inputValue(), name);
          assert(await tab.evaluate(() => window.opener === null));
          assert.equal(tab.url(), url);
          assert.equal(page.url(), projectLocation);
          assert.equal(await link('Projetos').getAttribute('aria-current'), 'page');
          assert.equal(await scrollTop(sidebar), originScroll);
        } finally {
          await tab.close();
        }
      };
      await openInNewTab(launchUrl, 'Lançamento', () => launch.click({modifiers: [mod]}));
      await workspace.getByLabel('Ações da página', {exact: true}).click();
      const newTab = workspace.getByRole('link', {name: 'Abrir em nova aba', exact: true});
      assert.equal(await href(newTab), projectUrl);
      await openInNewTab(projectUrl, 'Projetos', () => newTab.click());
      await page.setViewportSize(viewport);

      await selectPage('Lançamento');
      const launchLocation = page.url();
      await title.focus();
      for (const [key, shiftKey] of [['[', false], [']', false], ['U', true]]) {
        assert(await title.evaluate((node, options) => node.dispatchEvent(new KeyboardEvent('keydown', {
          bubbles: true, cancelable: true, ...options,
        })), {key, shiftKey, metaKey: mod === 'Meta', ctrlKey: mod === 'Control'}));
      }
      assert.equal(page.url(), launchLocation);
      await workspace.getByRole('heading', {name: 'Lançamento', exact: true}).focus();
      await page.keyboard.press(`${mod}+[`);
      await isOnPage('Projetos');
      await workspace.getByRole('heading', {name: 'Projetos', exact: true}).focus();
      await page.keyboard.press(`${mod}+]`);
      await isOnPage('Lançamento');
      await workspace.getByRole('heading', {name: 'Lançamento', exact: true}).focus();
      await page.keyboard.press(`${mod}+Shift+U`);
      await isOnPage('Projetos');
      await selectPage('Lançamento');
    }

    const documentArea = workspace.locator('.workspace-pages__main');
    const lastNote = documentArea.getByText('Nota de teste do lançamento 40', {exact: true});
    await lastNote.waitFor({state: 'attached'});
    const documentOffset = await scrollTo(documentArea, 'y', 220);
    assert(documentOffset > 0);
    await selectPage('Projetos');
    await page.goBack();
    await isOnPage('Lançamento');
    await lastNote.waitFor({state: 'attached'});
    assert.equal(await scrollTop(documentArea), documentOffset);
    await selectPage('Projetos');
    await page.reload();
    await isOnPage('Projetos');
    await page.goBack();
    await isOnPage('Lançamento');
    await lastNote.waitFor({state: 'attached'});
    assert.equal(await scrollTop(documentArea), documentOffset, 'Voltar após recarga restaura a rolagem');
    await scrollTo(documentArea, 'y', 0);
    await copyPageLink(new URL(new URL(page.url()).hash, projectUrl).href, 'compartilhar-link');
    await openTree();
    await button('Processos', sidebar.getByRole('group', {name: 'Bases disponíveis'})).click();
    const base = workspace.locator('.workspace-pages__database-area');
    const views = base.getByRole('navigation', {name: 'Visualizações da base'});
    const tableView = button('Todos os processos', views);
    const boardView = button('Por área', views);
    const tableRoute = async () => {
      await base.getByRole('table').getByRole('row').nth(12).waitFor();
      assert.equal(await tableView.getAttribute('aria-pressed'), 'true');
    };
    const board = base.locator('.workspace-db__board');
    const boardRoute = async () => {
      await board.getByRole('heading', {name: 'Marketing', exact: true}).waitFor();
      assert.equal(await boardView.getAttribute('aria-pressed'), 'true');
    };
    const assertViewRoute = async view => {
      const id = await view.getAttribute('data-workspace-database-view');
      assert.match(id, new RegExp(`^${uuid}$`));
      await page.waitForURL(url => new RegExp(`^#work/bases/${uuid}\\?view=${id}$`).test(url.hash));
    };
    await tableView.click();
    await assertViewRoute(tableView);
    await tableRoute();
    const tableLocation = page.url();
    const tableScroll = base.locator('.workspace-db__scroll');
    const tableOffset = mobile ? await scrollTo(tableScroll, 'x', 72) : 0;
    if (mobile) assert(tableOffset > 0);
    await boardView.click();
    await assertViewRoute(boardView);
    await boardRoute();
    const boardLocation = page.url();
    await screenshot(page, 'visualizacao-por-area');
    const boardOffset = mobile ? await scrollTo(board, 'x', 64) : 0;
    if (mobile) assert(boardOffset > 0);
    await page.goBack();
    await page.waitForURL(tableLocation);
    await tableRoute();
    assert.equal(await scrollLeft(tableScroll), tableOffset);
    await page.goForward();
    await page.waitForURL(boardLocation);
    await boardRoute();
    assert.equal(await scrollLeft(board), boardOffset);
    await page.reload();
    await boardRoute();
    assert.equal(page.url(), boardLocation);

    const legacyBase = new URL(boardLocation);
    legacyBase.hash = legacyBase.hash.split('?')[0];
    await page.goto(legacyBase.href);
    await page.reload();
    await base.getByRole('table').getByRole('row').nth(12).waitFor();
    await button('Abrir Publicar material de campanha', base).click();
    const record = page.locator('.workspace-db__peek[open]');
    await button('Abrir página inteira', record).click();
    await isOnPage('Publicar material de campanha');
    const recordLink = new URL(new URL(page.url()).hash, projectUrl).href;
    assertCanonicalPage(recordLink, origin);
    await copyPageLink(recordLink);

    await page.goto(`${origin}/${new URL(projectUrl).hash}`);
    await page.reload();
    await isOnPage('Projetos');
    await page.goto(`${origin}/#workspace`);
    await isOnPage('Projetos');
    assert.equal(new URL(page.url()).hash, new URL(projectUrl).hash);
    assert.deepEqual(errors, []);
    console.log(`PASS: navegação, links e histórico de views em ${viewport.width}×${viewport.height}`);
  } catch (error) {
    if (errors.length) console.error('Erros de JavaScript na página', errors);
    if (page && !page.isClosed()) console.error('URL no ponto da falha', page.url());
    throw error;
  } finally {
    await browser?.close();
    fixture.kill();
  }
}

const {chromium} = await import(process.env.DOERS_BROWSER_MODULE || 'playwright');
const failures = [];
for (const viewport of [{width: 1440, height: 900}, {width: 390, height: 844}]) {
  try {
    await verifyViewport(viewport, chromium);
  } catch (error) {
    console.error(`FAIL: ${viewport.width}×${viewport.height}`, error);
    failures.push(error);
  }
}
if (failures.length) process.exitCode = 1;
