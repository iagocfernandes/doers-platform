/** The page and its sidebar: measures, icon and cover, private pages, read-only, dark, and what must never happen on open. */
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {createServer} from 'node:net';
import {setTimeout as wait} from 'node:timers/promises';

const port = await new Promise((resolve, reject) => {
  const probe = createServer();
  probe.once('error', reject);
  probe.listen(0, '127.0.0.1', () => {
    const {port} = probe.address();
    probe.close(error => error ? reject(error) : resolve(port));
  });
});
const url = 'http://127.0.0.1:' + port;
let startup = '';
const child = spawn(process.env.DOERS_TEST_PYTHON || 'python3', [
  'scripts/serve-ui-fixture.py', '--work-preview', '--port', String(port),
], {stdio: ['ignore', 'ignore', 'pipe']});
child.stderr.setEncoding('utf8').on('data', chunk => {startup += chunk;});
let browser;
try {
  let ready = false;
  for (let attempt = 0; attempt < 30 && !ready && child.exitCode === null; attempt++) {
    ready = await fetch(url + '/api/config', {headers: {'X-Doers-Client': 'panel'}})
      .then(response => response.ok).catch(() => false);
    if (!ready) await wait(150);
  }
  assert(ready, startup);
  const {chromium} = await import(process.env.DOERS_BROWSER_MODULE || 'playwright');
  browser = await chromium.launch({
    headless: true,
    ...(process.env.DOERS_BROWSER_EXECUTABLE && {executablePath: process.env.DOERS_BROWSER_EXECUTABLE}),
  });
  const page = await browser.newPage({viewport: {width: 1440, height: 900}});
  page.setDefaultTimeout(8000);
  const errors = [], elsewhere = [], writes = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('request', request => {
    if (/^https?:/.test(request.url()) && !request.url().startsWith(url)) elsewhere.push(request.url());
    if (request.url().includes('workspace-pages') && request.method() !== 'GET') writes.push(request);
  });
  const workspace = page.locator('[data-workspace-pages-host]');
  const sidebar = workspace.getByRole('complementary', {name: 'Páginas do workspace'});
  const tree = workspace.getByRole('navigation', {name: 'Hierarquia de páginas'});
  const breadcrumb = workspace.getByRole('navigation', {name: 'Caminho da página'});
  const title = workspace.getByRole('textbox', {name: 'Título da página'});
  const button = (name, scope = workspace) => scope.getByRole('button', {name, exact: true});
  const saved = () => workspace.getByRole('status').filter({hasText: /^Editado agora$/}).waitFor();
  const checkTitle = value => page.waitForFunction(name =>
    document.querySelector('textarea[aria-label="Título da página"]')?.value === name, value);
  const box = locator => locator.first().evaluate(node => {
    const {x, y, width, height} = node.getBoundingClientRect(), style = getComputedStyle(node);
    return {x, y, width, height, font: parseFloat(style.fontSize), line: parseFloat(style.lineHeight),
      weight: style.fontWeight, color: style.color, background: style.backgroundColor};
  });
  const near = (actual, expected, name) => assert(Math.abs(actual - expected) <= 1, `${name}: ${actual}, e não ${expected}`);
  const measure = async (locator, expected, name) => {
    const real = await box(locator);
    for (const [key, value] of Object.entries(expected)) {
      if (typeof value === 'number') near(real[key], value, name + ' ' + key);
      else assert.equal(real[key], value, name + ' ' + key);
    }
    return real;
  };
  const signIn = async () => {
    await page.locator('#login-email').fill('operator@example.test');
    await page.locator('#login-password').fill('Fixture-Only-123');
    await page.locator('#login-form button[type=submit]').click();
  };

  await page.goto(url + '/#work/pages');
  await signIn();
  await button('Projetos', tree).click();
  await checkTitle('Projetos');
  await workspace.locator('.tiptap').waitFor();
  // The panel's own menu gives way to this sidebar, and comes back when the person asks, only in this area.
  assert(await page.evaluate(() => document.body.classList.contains('sidebar-collapsed')));
  await page.locator('#sidebar-toggle').click();
  assert.equal(await page.evaluate(() => localStorage.getItem('doers-sidebar-collapsed')), null);
  assert.equal(await page.evaluate(() => localStorage.getItem('doers-sidebar-collapsed:work')), 'false');
  await page.locator('#sidebar-toggle').click();

  // Opening pages, also after a reload, writes nothing.
  for (const name of ['Áreas', 'Processos', 'Projetos']) {
    await button(name, tree).click();
    await checkTitle(name);
    await workspace.locator('.tiptap').waitFor();
  }
  await page.reload();
  await checkTitle('Projetos');
  await wait(1500);
  assert.deepEqual(writes.map(request => request.method() + ' ' + request.url()), []);

  // A private page straight from the sidebar, ready for its name.
  await tree.getByRole('button', {name: 'Só para você', exact: true}).hover();
  await button('Nova página em Só para você').click();
  await page.waitForFunction(() => document.activeElement?.value === 'Nova página');
  await page.keyboard.type('Notas da semana');
  await button('Notas da semana', tree).waitFor();
  await breadcrumb.getByText('Notas da semana', {exact: true}).waitFor();
  assert.equal(writes[0].postDataJSON().access.readers.length, 1);
  await page.keyboard.press('Enter');
  const write = async text => {
    await page.keyboard.type(text);
    await page.keyboard.press('Enter');
  };
  await write('Um parágrafo.');
  await write('## Decidir');
  await write('[ ] Aprovar');
  await write('Escolher');
  await page.keyboard.press('Enter');
  await write('### Frentes');
  await write('- Loja');
  await page.keyboard.type('Site');
  await saved();

  await page.mouse.move(1200, 850);
  const side = await measure(sidebar, {width: 270, height: 900, background: 'rgb(249, 248, 247)'}, 'barra lateral');
  await measure(sidebar.getByRole('button', {name: 'Buscar no Work'}), {width: 246, height: 32}, 'busca');
  const rows = tree.locator('.workspace-pages__tree-row');
  const first = await measure(rows, {height: 30, font: 14}, 'linha');
  near((await box(rows.nth(1))).y - first.y, 31, 'passo entre linhas');
  await measure(workspace.locator('.workspace-pages__toolbar'), {y: 0, height: 44, x: side.x + 270}, 'topo');
  await measure(title, {width: 704, height: 48, font: 40, line: 48, weight: '700', color: 'rgb(44, 44, 43)'}, 'título');
  const text = workspace.locator('.tiptap');
  await measure(text, {width: 720}, 'coluna de texto');
  await measure(text.locator(':scope > p'), {height: 40, font: 16, line: 24}, 'parágrafo');
  await measure(text.locator(':scope > h2'), {height: 67.2, font: 24, line: 31.2, weight: '600'}, 'título 2');
  await measure(text.locator(':scope > h3'), {height: 58, font: 20, line: 26, weight: '600'}, 'título 3');
  await measure(text.locator('li'), {height: 28, font: 16}, 'item de lista');
  await measure(text.locator('input[type=checkbox]'), {width: 16, height: 16}, 'caixa de tarefa');

  // Icon and cover, saved with the page.
  await title.hover();
  // A first icon comes at once, with the others open to choose from.
  await button('Adicionar ícone').click();
  await workspace.locator('.ws-icons__grid button').filter({hasText: '🚀'}).first().click();
  await title.hover();
  await button('Adicionar capa').click();
  await workspace.locator('.workspace-pages__cover').hover({position: {x: 40, y: 40}});
  await button('Trocar capa').click();
  await workspace.getByRole('menuitem', {name: 'Capa Mata', exact: true}).click();
  await saved();
  await page.reload();
  await checkTitle('Notas da semana');
  const cover = workspace.locator('.workspace-pages__cover');
  assert.equal(await cover.getAttribute('data-cover'), 'mata');
  await measure(cover, {y: 44, height: 270}, 'capa');
  await measure(button('Trocar ícone'), {width: 78, height: 78, y: 272}, 'ícone');
  for (const place of [button('Trocar ícone'), breadcrumb, button('Notas da semana', tree)]) {
    assert.match(await place.innerText(), /🚀/);
  }
  await workspace.locator('.workspace-pages__cover').hover({position: {x: 40, y: 40}});
  await button('Remover').click();
  await cover.waitFor({state: 'hidden'});
  await saved();

  // The page menu, by keyboard.
  await button('Ações da página').click();
  const menu = workspace.getByRole('dialog', {name: 'Ações de Notas da semana'});
  await menu.evaluate(node => Promise.all(node.getAnimations().map(motion => motion.finished)));
  await measure(menu, {width: 257}, 'menu');
  await measure(menu.getByRole('option'), {height: 28, font: 14}, 'item do menu');
  await page.keyboard.type('mover');
  assert.deepEqual((await menu.getByRole('option').allInnerTexts()).map(text => text.split('\n')[0]), ['Mover para', 'Mover para a lixeira']);
  await page.keyboard.press('Escape');
  await menu.waitFor({state: 'hidden'});
  assert(await button('Ações da página').evaluate(node => node === document.activeElement));
  await page.keyboard.press('ControlOrMeta+k');
  await page.keyboard.type('lanç');
  await page.keyboard.press('Enter');
  await checkTitle('Lançamento');
  await page.keyboard.press('ControlOrMeta+\\');
  await sidebar.waitFor({state: 'hidden'});
  await page.keyboard.press('ControlOrMeta+\\');
  await sidebar.waitFor();

  await page.emulateMedia({colorScheme: 'dark'});
  await page.waitForFunction(() => document.documentElement.dataset.colorScheme === 'dark');
  await measure(sidebar, {background: 'rgb(32, 32, 32)'}, 'barra no escuro');
  await measure(title, {color: 'rgb(240, 239, 237)'}, 'título no escuro');
  await measure(workspace.locator('.task-linked-groups .task-linked-list > li'), {background: 'rgb(32, 32, 32)'}, 'cartão no escuro');

  for (const width of [1024, 390]) {
    await page.setViewportSize({width, height: 844});
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), width);
  }

  // Somebody who can only read sees the page and nothing that would change it.
  await page.setViewportSize({width: 1440, height: 900});
  await page.route(/\/api\/.*workspace-pages/, async route => {
    const response = await route.fetch(), data = await response.json();
    for (const item of [data.item, ...(data.items || []), ...(data.item?.children || [])]) if (item) item.can_edit = false;
    await route.fulfill({response, json: data});
  });
  await page.reload();
  await workspace.getByRole('heading', {name: 'Lançamento', exact: true}).waitFor();
  await workspace.locator('.tiptap[contenteditable=false]').waitFor();
  for (const name of ['Ações da página', 'Adicionar ícone', 'Adicionar capa', 'Trocar ícone', 'Trocar capa', 'Adicionar bloco']) {
    assert.equal(await button(name).count(), 0, name);
  }
  assert.equal(await title.count(), 0);

  assert.deepEqual(elsewhere, []);
  assert.deepEqual(errors, []);
  console.log('PASS: measures, private page, icon and cover, menus, shortcuts, dark, narrow, read-only, nothing written on open, no outside request.');
} finally {
  await browser?.close();
  child.kill();
}
