import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {mkdir} from 'node:fs/promises';
import {createServer} from 'node:net';
import {setTimeout as wait} from 'node:timers/promises';

const captures = 'notes/modulos/notion/capturas/rodada-01';
const screenshot = async (page, name) => {
  if (!process.env.DOERS_CAPTURE_WORKSPACE) return;
  await mkdir(captures, {recursive: true});
  await page.screenshot({path: captures + '/' + name + '.png', animations: 'disabled', scale: 'css'});
};
const near = (actual, expected) => assert(Math.abs(actual - expected) <= 2, actual + ' fora da tolerância de ' + expected);
const focused = locator => locator.evaluate(node => node === document.activeElement);
async function verifyViewport(viewport, chromium) {
  const port = await new Promise((resolve, reject) => {
    const probe = createServer();
    probe.once('error', reject);
    probe.listen(0, '127.0.0.1', () => {
      const {port} = probe.address();
      probe.close(error => error ? reject(error) : resolve(port));
    });
  });
  const url = 'http://127.0.0.1:' + port;
  const fixture = spawn(process.env.DOERS_TEST_PYTHON || 'python3', [
    'scripts/serve-ui-fixture.py', '--work-preview', '--workspace-round-one', '--port', String(port),
  ], {stdio: ['ignore', 'ignore', 'pipe']});
  let startup = '';
  fixture.stderr.setEncoding('utf8').on('data', chunk => {startup += chunk;});
  let browser;
  try {
    let ready = false;
    for (let attempt = 0; attempt < 40 && !ready && fixture.exitCode === null; attempt++) {
      ready = await fetch(url + '/api/config', {headers: {'X-Doers-Client': 'panel'}})
        .then(response => response.ok).catch(() => false);
      if (!ready) await wait(150);
    }
    assert(ready, startup);
    browser = await chromium.launch({
      headless: true,
      ...(process.env.DOERS_BROWSER_EXECUTABLE && {executablePath: process.env.DOERS_BROWSER_EXECUTABLE}),
    });

    const mobile = viewport.width < 600;
    const tag = String(viewport.width);
    const page = await browser.newPage({viewport, hasTouch: mobile, deviceScaleFactor: 1, reducedMotion: 'reduce'});
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    page.setDefaultTimeout(10000);
    const workspace = page.locator('[data-workspace-pages-host]');
    const sidebar = workspace.locator('.workspace-pages__sidebar');
    const tree = sidebar.getByRole('navigation', {name: 'Hierarquia de páginas'});
    const title = workspace.getByRole('textbox', {name: 'Título da página'});
    const editor = workspace.getByRole('textbox', {name: 'Conteúdo da página'});
    const button = (name, scope = workspace) => scope.getByRole('button', {name, exact: true});
    const pageLink = name => tree.getByRole('link', {name, exact: true});
    const showTree = async () => {
      if (mobile && !await sidebar.isVisible()) await button('Navegação do espaço').tap();
    };

    await page.goto(url + '/#work');
    await page.locator('#login-email').fill('operator@example.test');
    await page.locator('#login-password').fill('Fixture-Only-123');
    await page.locator('#login-form button[type=submit]').click();
    await button('Páginas', page.locator('.wk-heading')).waitFor();
    if (mobile) await page.locator('#mobile-menu').tap();
    await page.getByRole('link', {name: 'Espaço de trabalho', exact: true}).click();
    await showTree();
    if (!mobile) near((await sidebar.boundingBox()).width, 248);
    await button('Expandir Projetos', tree).click();
    await button('Expandir Lançamento', tree).click();
    await pageLink('Calendário editorial').waitFor();
    assert.match(await button('Recolher Lançamento', tree).getAttribute('aria-description'), /^2 subpáginas/);
    await button('Recolher Lançamento', tree).press('Enter');
    assert.equal(await pageLink('Calendário editorial').count(), 0);
    await page.reload();
    await showTree();
    await button('Expandir Lançamento', tree).waitFor();
    await button('Expandir Lançamento', tree).click();

    const draftName = 'Sem título';
    const finalName = 'Guia editorial';
    const form = workspace.getByRole('dialog', {name: 'Nova subpágina'});

    // Lose the first response after the real fixture has committed and retry the same intent.
    const submitted = [];
    await page.route('**/workspace-pages?*', async route => {
      if (route.request().method() !== 'POST') return route.continue();
      submitted.push(route.request().postDataJSON());
      if (submitted.length === 1) {
        const committed = await route.fetch();
        assert.equal(committed.status(), 200);
        await route.abort('failed');
      } else await route.continue();
    });
    await button('Criar subpágina em Lançamento', tree).click();
    await form.getByRole('alert').filter({hasText: /.+/}).waitFor();
    assert(await focused(form.getByRole('textbox', {name: 'Título'})));
    assert.equal(await form.getByLabel('Título', {exact: true}).inputValue(), draftName);
    await screenshot(page, 'nova-pagina-' + tag);
    await button('Criar página', form).click();
    await title.waitFor();
    assert(await focused(title));
    assert.equal(await title.inputValue(), draftName);
    assert.equal(submitted.length, 2);
    assert(Number.isInteger(submitted[0].expected_revision));
    assert.deepEqual(submitted[0], submitted[1]);

    await title.pressSequentially(finalName);
    assert.equal(await title.inputValue(), finalName);
    await title.press('Enter');
    await editor.waitFor();
    await editor.pressSequentially('Acompanhe a revisão do material antes de publicar.');
    await editor.press('End');
    await editor.press('Enter');
    await editor.pressSequentially('/título');
    await workspace.getByRole('option', {name: 'Título 2', exact: true}).waitFor();
    await editor.press('ArrowDown');
    await screenshot(page, 'menu-blocos-' + tag);
    await editor.press('Enter');
    await editor.pressSequentially('Etapas da publicação');
    const addBlock = button('Adicionar bloco');
    if (mobile) await addBlock.tap();
    else await addBlock.press('Enter');
    await workspace.getByRole('option', {name: 'Lista de tarefas', exact: true}).click();
    await editor.pressSequentially('Conferir links e texto final');
    await workspace.getByRole('status').filter({hasText: /^Salvo$/}).waitFor();
    await page.reload();
    await editor.getByText('Conferir links e texto final', {exact: true}).waitFor();
    assert.equal(await title.inputValue(), finalName);
    assert.equal(await editor.getByRole('heading', {name: 'Etapas da publicação', exact: true, level: 2}).count(), 1);
    assert.match(await workspace.getByRole('navigation', {name: 'Caminho da página'}).innerText(), /Lançamento\s+Guia editorial/);
    near((await workspace.locator('.workspace-pages__main > header').boundingBox()).height, 48);
    near(await title.evaluate(node => parseFloat(getComputedStyle(node).fontSize)), mobile ? 30 : 38);
    near((await title.boundingBox()).width, mobile ? 358 : 704);
    await screenshot(page, 'documento-' + tag);

    await showTree();
    const child = pageLink(finalName);
    assert.equal(await child.count(), 1);
    assert.equal(await child.getAttribute('aria-current'), 'page');
    const treeTop = await sidebar.evaluate(node => node.scrollTop);
    if (mobile) await screenshot(page, 'arvore-' + tag);
    await button('Processos', sidebar.getByRole('group', {name: 'Bases disponíveis'})).click();
    const database = workspace.locator('.workspace-pages__database-area');
    const table = database.getByRole('table');
    await table.getByRole('row').nth(12).waitFor();
    near((await table.locator('thead tr').boundingBox()).height, 32);
    near((await table.locator('tbody tr').first().boundingBox()).height, 34);
    const columnWidths = await table.getByRole('columnheader').evaluateAll(nodes =>
      nodes.map(node => node.getBoundingClientRect().width));
    near(columnWidths[0], 180);
    for (const width of columnWidths.slice(1)) near(width, 112);
    assert.equal(await sidebar.isVisible(), !mobile);
    await screenshot(page, 'tabela-' + tag);

    const firstRecord = button('Abrir Publicar material de campanha', table);
    await table.getByText('Publicar material de campanha', {exact: true}).click();
    assert.equal(await page.locator('.workspace-db__peek[open]').count(), 0);
    const tableScroll = database.locator('.workspace-db__scroll');
    await tableScroll.evaluate((node, left) => {node.scrollLeft = left;}, mobile ? 28 : 0);
    await firstRecord.evaluate(node => node.addEventListener('click', () => {
      const scroll = node.closest('.workspace-db__scroll');
      scroll.dataset.beforePeek = String(scroll.scrollLeft);
    }, {once: true, capture: true}));
    if (mobile) {
      const box = await firstRecord.boundingBox();
      await page.touchscreen.tap(box.x + box.width / 2, box.y + box.height / 2);
    } else await firstRecord.press('Enter');
    const scroll = Number(await tableScroll.getAttribute('data-before-peek'));
    if (mobile) assert(scroll > 0);
    const peek = page.locator('.workspace-db__peek[open]');
    await peek.getByText('Revise o material, confirme os canais e acompanhe a publicação.').waitFor();
    near((await peek.boundingBox()).width, mobile ? 390 : 480);
    assert.equal(await peek.getAttribute('aria-modal'), String(mobile));
    if (!mobile) {
      const scrollBox = await tableScroll.boundingBox();
      assert(scrollBox.x + scrollBox.width <= (await peek.boundingBox()).x);
      await tableScroll.focus();
      await tableScroll.press('ArrowRight');
      await page.waitForFunction(() => document.querySelector('.workspace-db__scroll')?.scrollLeft > 0);
      const offset = await tableScroll.evaluate(node => {
        node.scrollLeft = node.scrollWidth;
        return node.scrollLeft;
      });
      assert(offset > scroll, 'a última propriedade deve ser alcançável com a prévia aberta');
      const lastColumn = table.getByRole('columnheader').last();
      assert(await lastColumn.evaluate(node => {
        const {x, y, width, height} = node.getBoundingClientRect();
        return node.contains(document.elementFromPoint(x + width / 2, y + height / 2));
      }));
    }
    await screenshot(page, 'registro-' + tag);
    if (mobile) await button('Fechar registro', peek).tap();
    else await page.keyboard.press('Escape');
    await peek.waitFor({state: 'hidden'});
    assert(await focused(firstRecord));
    assert.equal(await tableScroll.evaluate(node => node.scrollLeft), scroll);

    await page.goto(url + '/#work');
    await button('Páginas', page.locator('.wk-heading')).waitFor();
    if (mobile) await page.locator('#mobile-menu').tap();
    await page.getByRole('link', {name: 'Espaço de trabalho', exact: true}).click();
    await table.getByRole('row').nth(12).waitFor();

    await showTree();
    if (!mobile) assert.equal(await sidebar.evaluate(node => node.scrollTop), treeTop);
    await child.click();
    assert.equal(await title.inputValue(), finalName);
    assert(await focused(workspace.getByRole('heading', {name: finalName, exact: true})));
    await page.goto(url + '/#work');
    await page.getByRole('button', {name: 'Páginas', exact: true}).waitFor();
    if (mobile) await page.locator('#mobile-menu').tap();
    await page.getByRole('link', {name: 'Espaço de trabalho', exact: true}).click();
    await title.waitFor();
    assert.equal(await title.inputValue(), finalName);
    const forbiddenPage = new URL(page.url()).hash.split('/').at(-1);
    await page.route('**/workspace-pages/' + forbiddenPage + '?*', route => route.fulfill({
      status: 404, json: {detail: {code: 'not_found', message: 'Página indisponível'}},
    }));
    await page.route('**/workspace-pages?*', async route => {
      const response = await route.fetch();
      const payload = await response.json();
      await route.fulfill({response, json: {...payload, pages: payload.pages.filter(row => row.id !== forbiddenPage)}});
    });
    await page.reload();
    await page.waitForURL(url + '/#work/pages');
    await workspace.getByRole('heading', {name: 'Páginas', exact: true, level: 1}).waitFor();
    await workspace.locator('.workspace-pages__content[aria-busy="false"]').waitFor();
    assert.equal(new URL(page.url()).hash, '#work/pages');
    const savedDestinations = await page.evaluate(() => Object.entries(localStorage)
      .filter(([key]) => key.startsWith('doers.workspace.navigation:'))
      .map(([, value]) => JSON.parse(value).destination));
    assert.deepEqual(savedDestinations, ['#work/pages']);
    await page.goto(url + '/#work');
    if (mobile) await page.locator('#mobile-menu').tap();
    await page.getByRole('link', {name: 'Espaço de trabalho', exact: true}).click();
    await page.waitForURL(url + '/#work/pages');
    assert.equal(await title.count(), 0);
    await showTree();
    assert.equal(await child.count(), 0);
    await page.unrouteAll({behavior: 'wait'});
    await button('Processos', sidebar.getByRole('group', {name: 'Bases disponíveis'})).click();
    await firstRecord.press('Enter');
    await button('Abrir página inteira', peek).click();
    await editor.waitFor();
    await workspace.getByLabel('Ações da página').click();
    await button('Nova subpágina').click();
    await form.getByRole('textbox', {name: 'Título'}).fill('Filha do registro');
    await button('Criar página', form).click();
    const daughterLink = editor.getByRole('link', {name: 'Filha do registro', exact: true});
    await daughterLink.waitFor();
    await workspace.getByRole('status').filter({hasText: /^Salvo$/}).waitFor();
    await page.reload();
    await editor.waitFor();
    await showTree();
    await button('Recolher Publicar material de campanha', tree).click();
    const expandRecord = button('Expandir Publicar material de campanha', tree);
    assert.equal(await expandRecord.getAttribute('aria-description'), '1 subpágina');
    await expandRecord.click();
    await pageLink('Filha do registro').click();
    await title.waitFor();
    assert.equal(await title.inputValue(), 'Filha do registro');
    assert.match(await workspace.getByRole('navigation', {name: 'Caminho da página'}).getAttribute('aria-description'),
      /Processos \/ Publicar material de campanha \/ Filha do registro/);
    if (!mobile) {
      const current = new URL(page.url());
      current.search = new URLSearchParams({
        organization_id: 'a1000000-0000-0000-0000-000000000001',
        agent_id: 'a2000000-0000-0000-0000-000000000001',
        profile_id: 'doers-marketing',
      });
      await page.goto(current.href);
      await title.waitFor();
      assert.equal(await title.inputValue(), 'Filha do registro');
      const picker = page.locator('#agent-picker > button');
      assert.equal(await picker.getAttribute('aria-label'), 'Escolher agente: Marketing');
      await page.goto(current.href.replace(/#.*$/, '#work'));
      await picker.click();
      await page.getByRole('option', {name: /Steve/}).click();
      assert.equal(new URL(page.url()).search, '');
      await page.goBack();
      await title.waitFor();
      assert.equal(await picker.getAttribute('aria-label'), 'Escolher agente: Marketing');
      assert.equal(await title.inputValue(), 'Filha do registro');
      const pageReads = [];
      page.on('request', request => {
        if (/^\/api\/agents\/[^/]+\/work\/workspace-pages(?:\/|$)/.test(new URL(request.url()).pathname)) {
          pageReads.push(request.url());
        }
      });
      current.searchParams.set('profile_id', 'perfil-indisponivel');
      await page.goto(current.href);
      await page.getByText('O agente deste link está indisponível.', {exact: true}).waitFor();
      assert.equal(await title.count(), 0);
      assert.deepEqual(pageReads, []);

      current.search = new URLSearchParams({
        organization_id: 'b1000000-0000-0000-0000-000000000001',
        agent_id: 'b2000000-0000-0000-0000-000000000001',
        profile_id: 'doers-marketing',
      });
      await page.goto(current.href);
      current.hash = '#work/pages';
      await page.waitForURL(current.href);
      assert.equal(await title.count(), 0);
      assert(pageReads.some(url => new URL(url).pathname.includes('/agents/b2000000-0000-0000-0000-000000000001/')));
      assert(pageReads.every(url => new URL(url).searchParams.get('organization_id') === current.searchParams.get('organization_id')));
    }
    assert.deepEqual(errors, []);
    console.log('PASS: árvore, criação idempotente, blocos, tabela, peek e retorno em ' + viewport.width + '×' + viewport.height);
  } finally {
    await browser?.close();
    fixture.kill();
  }
}

const {chromium} = await import(process.env.DOERS_BROWSER_MODULE || 'playwright');
for (const viewport of [{width: 1440, height: 900}, {width: 390, height: 844}]) {
  await verifyViewport(viewport, chromium);
}
