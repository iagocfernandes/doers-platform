/** Writing on a workspace page as on Notion: the handle, dragging, "/", the bar over the words, links, the keys and blocks that change pages. */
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
  await page.emulateMedia({reducedMotion: 'reduce'});
  const errors = [], elsewhere = [], writes = [];
  page.on('pageerror', error => errors.push(error.message));
  page.on('request', request => {
    if (/^https?:/.test(request.url()) && !request.url().startsWith(url)) elsewhere.push(request.url());
    if (request.url().includes('/workspace-pages') && request.method() !== 'GET') writes.push(request);
  });
  await page.context().grantPermissions(['clipboard-read', 'clipboard-write']);
  const workspace = page.locator('[data-workspace-pages-host]');
  const tree = workspace.getByRole('navigation', {name: 'Hierarquia de páginas'});
  const button = (name, scope = workspace) => scope.getByRole('button', {name, exact: true});
  const option = name => workspace.getByRole('option', {name, exact: true});
  const item = name => workspace.getByRole('menuitem', {name, exact: true});
  const text = workspace.getByRole('textbox', {name: 'Conteúdo da página'});
  const title = workspace.getByRole('textbox', {name: 'Título da página'});
  const bar = workspace.getByRole('toolbar', {name: 'Formatação do texto'});
  const grip = button('Ações do bloco'), plus = button('Adicionar bloco');
  const mod = await page.evaluate(() => /Mac/.test(navigator.platform)) ? 'Meta' : 'Control';
  const press = (...keys) => keys.reduce((before, key) => before.then(() => page.keyboard.press(key)), Promise.resolve());
  const line = words => text.locator('p, h1, h2, h3').filter({hasText: new RegExp('^' + words + '$')});
  const shape = () => text.evaluate(root => {
    // The lines as a person sees them: the kind, how far to the right and the words.
    const base = root.getBoundingClientRect().left;
    return [...root.querySelectorAll('p, h1, h2, h3, hr, table, .workspace-page-link')].filter(node => !node.closest('table table, td, th')).map(node => {
      const holder = node.closest('li, .workspace-toggle, blockquote');
      const kind = !holder || holder.contains(root) ? node.localName
        : holder.matches('blockquote') ? 'quote' : holder.matches('.workspace-toggle') ? (node.matches(':first-child') ? 'toggle' : 'p')
          : !node.matches(':first-child') ? 'p' : holder.dataset.checked ? (holder.dataset.checked === 'true' ? 'done' : 'task') : holder.parentElement.localName;
      return kind + ':' + (node.localName === 'table' ? '' : node.innerText.trim());
    }).filter((value, index, all) => all.slice(index).some(other => other !== 'p:'));
  });
  /** The mouse over a line, until the handle is beside it. */
  const over = async words => {
    await line(words).first().hover();
    await page.waitForFunction(node => {
      const handle = document.querySelector('.ws-gutter.is-visible')?.getBoundingClientRect(), box = node.getBoundingClientRect();
      return handle && handle.top + 12 > box.top && handle.top + 12 < box.bottom;
    }, await line(words).first().elementHandle());
  };
  /** The cursor at the end of a line, once the editor knows it: a browser tells of the click a little later. */
  const cursorAt = async words => {
    await line(words).click();
    await page.waitForFunction(words => {
      const {selection} = document.querySelector('.tiptap').editor.state;
      return !selection.node && selection.$from.parent.textContent === words;
    }, words);
  };
  const saved = () => page.waitForFunction(() => /^Editado/.test(document.querySelector('.workspace-pages__save-status')?.textContent || ''));
  const newPage = async name => {
    await button('Nova página').first().click();
    await page.waitForFunction(() => document.activeElement?.matches?.('textarea[aria-label="Título da página"]'));
    await page.keyboard.type(name);
    await press('Enter');
    // Enter in the title goes to the text, even when it is still loading.
    await page.waitForFunction(() => document.activeElement?.matches?.('.tiptap'));
  };
  const stored = async () => {
    await saved();
    const request = writes.findLast(entry => entry.method() === 'PATCH');
    return JSON.parse(request.postData()).document;
  };

  await page.goto(url + '/#work/pages');
  await page.locator('#login-email').fill('operator@example.test');
  await page.locator('#login-password').fill('Fixture-Only-123');
  await page.locator('#login-form button[type=submit]').click();
  await button('Projetos', tree).waitFor();

  // "/": filters as the words come, and Enter turns the line.
  await newPage('Gestos');
  await page.keyboard.type('/');
  await workspace.getByRole('listbox', {name: 'Tipos de bloco'}).waitFor();
  const [slashMenu, slashLine] = await Promise.all([workspace.locator('.ws-menu').boundingBox(), text.locator('p').first().boundingBox()]);
  assert(Math.abs(slashMenu.width - 324) <= 1 && slashMenu.y - slashLine.y - slashLine.height < 8, 'the menu is right below the line');
  await page.keyboard.type('titulo 2');
  assert.deepEqual(await workspace.getByRole('option').allInnerTexts().then(all => all.map(name => name.split('\n')[0])), ['Título 2']);
  await press('Enter');
  await page.keyboard.type('Plano');
  assert.deepEqual(await shape(), ['h2:Plano']);

  // The shortcuts of the beginning of a line, and Enter and Backspace in lists.
  await press('Enter');
  await page.keyboard.type('- um');
  await press('Enter');
  await page.keyboard.type('dois');
  await press('Enter', 'Tab');
  await page.keyboard.type('dentro');
  await press('Enter', 'Shift+Tab', 'Backspace');
  await page.keyboard.type('[] fazer');
  await press(mod + '+Enter', 'Enter', 'Backspace');
  await page.keyboard.type('1. primeiro');
  await press('Enter', 'Backspace');
  await page.keyboard.type('" dito');
  await press('Enter', 'Backspace');
  assert.deepEqual(await shape(), ['h2:Plano', 'ul:um', 'ul:dois', 'ul:dentro', 'done:fazer', 'ol:primeiro', 'quote:dito']);

  // Escape leaves the "/" as text, and does not ask again for the same one.
  await page.keyboard.type('a /x');
  await press('Escape');
  await page.keyboard.type('y');
  assert.equal(await workspace.locator('.ws-menu').count(), 0);
  await press(...Array(5).fill('Backspace'));

  // A table and a divider come in the place of the empty line, with a line after them.
  await page.keyboard.type('/divisor');
  await press('Enter');
  await page.keyboard.type('fim');
  assert.deepEqual((await shape()).slice(-2), ['hr:', 'p:fim']);

  // The handle: beside the line under the mouse, with the measures of the plan.
  await over('Plano');
  const [handleBox, plusBox, wordsBox] = await Promise.all([grip.boundingBox(), plus.boundingBox(), line('Plano').boundingBox()]);
  assert(Math.abs(handleBox.width - 18) <= 1 && Math.abs(handleBox.height - 24) <= 1 && Math.abs(plusBox.width - 24) <= 1);
  assert(Math.abs(wordsBox.x - plusBox.x - 42) <= 1 && Math.abs(plusBox.x + 24 - handleBox.x) <= 1, 'the handle is 42px to the left');
  const middle = wordsBox.y + wordsBox.height - 8 - 31.2 / 2;
  assert(Math.abs(handleBox.y + 12 - middle) <= 1, 'the handle is at the middle of the line');

  // Its menu: colors, copies, and one undo for each gesture.
  await grip.click();
  await workspace.getByRole('dialog', {name: 'Ações do bloco'}).waitFor();
  assert.equal(await grip.getAttribute('aria-expanded'), 'true');
  await page.keyboard.type('fundo azul');
  await press('Enter');
  assert.equal(await line('Plano').getAttribute('data-color'), 'blue_background');
  await grip.click();
  await option('Duplicar').click();
  assert.equal(await line('Plano').count(), 2);
  await press(mod + '+z');
  assert.equal(await line('Plano').count(), 1);
  await press(mod + '+z');
  assert.equal(await line('Plano').getAttribute('data-color'), null);

  // The submenu by keyboard: right goes in, left comes back.
  await over('dito');
  await grip.click();
  await press('ArrowRight');
  await item('Título 3').waitFor();
  await press('ArrowLeft');
  assert.equal(await item('Título 3').count(), 0);
  await press('ArrowRight');
  await item('Título 3').click();
  assert.equal(await text.locator('h3').innerText(), 'dito');

  // Dragging: to another place, inside another line, and given up with Escape.
  const drag = async (from, to, {x = 0, y = 0.9, drop = true} = {}) => {
    await over(from);
    const start = await grip.boundingBox(), base = await text.boundingBox(), end = await line(to).boundingBox();
    await page.mouse.move(start.x + 9, start.y + 12);
    await page.mouse.down();
    await page.mouse.move(start.x + 16, start.y + 24, {steps: 3});
    await page.mouse.move(base.x + 14 + x, end.y + end.height * y, {steps: 6});
    assert(await workspace.locator('.ws-drop').isVisible() && await workspace.locator('.ws-ghost').isVisible());
    if (drop) await page.mouse.up();
  };
  await drag('primeiro', 'Plano');
  assert.deepEqual((await shape()).slice(0, 3), ['h2:Plano', 'ol:primeiro', 'ul:um']);
  await drag('fim', 'um', {x: 26});
  assert.deepEqual((await shape()).slice(2, 5), ['ul:um', 'p:fim', 'ul:dois']);
  assert.equal(await text.locator('li', {hasText: 'um'}).first().locator('p').count(), 2, 'it is inside the item');
  await drag('dois', 'primeiro', {drop: false});
  await press('Escape');
  await page.mouse.up();
  assert.equal(await workspace.locator('.ws-ghost').count(), 0);
  assert.deepEqual((await shape()).slice(0, 6), ['h2:Plano', 'ol:primeiro', 'ul:um', 'p:fim', 'ul:dois', 'ul:dentro']);

  // By keyboard: Escape picks the line, the arrows walk, and the line moves, copies, turns and leaves.
  await cursorAt('Plano');
  await press('Escape');
  await text.locator('h2.ProseMirror-selectednode').waitFor();
  await press('ArrowDown', mod + '+Shift+ArrowUp');
  assert.deepEqual((await shape()).slice(0, 2), ['ol:primeiro', 'h2:Plano']);
  await press(mod + '+Shift+ArrowDown', mod + '+d');
  assert.deepEqual((await shape()).slice(0, 3), ['h2:Plano', 'ol:primeiro', 'ol:primeiro']);
  await press('Delete');
  assert.deepEqual((await shape()).slice(0, 3), ['h2:Plano', 'ol:primeiro', 'ul:um']);
  await press(mod === 'Meta' ? 'Meta+Alt+Digit1' : 'Control+Shift+Digit1');
  assert.deepEqual((await shape()).slice(0, 2), ['h2:Plano', 'h1:primeiro']);
  await press(mod + '+Slash');
  await workspace.getByRole('dialog', {name: 'Ações do bloco'}).waitFor();
  await press('Escape');

  // The bar over the words, by mouse and by keyboard.
  await line('dentro').dblclick({position: {x: 24, y: 14}});
  await bar.waitFor();
  assert(Math.abs((await bar.boundingBox()).width - 192) <= 1);
  await button('Negrito', bar).click();
  assert.equal(await line('dentro').locator('strong').innerText(), 'dentro');
  assert.equal(await button('Negrito', bar).getAttribute('aria-pressed'), 'true');
  await button('Cor', bar).click();
  await item('Vermelho').click();
  assert.equal(await line('dentro').locator('[data-color=red]').innerText(), 'dentro');
  await press(mod + '+Slash', 'ArrowRight', 'ArrowRight', 'ArrowRight', 'ArrowRight', 'Enter');
  assert.equal(await line('dentro').locator('u').innerText(), 'dentro');
  await button('Limpar formatação', bar).click();
  assert.equal(await line('dentro').locator('strong, u, [data-color]').count(), 0);

  // A collapsible list: Enter goes inside, an empty line leaves, and it stays closed wherever it goes.
  await cursorAt('dito');
  await press('Enter');
  await page.keyboard.type('> guarda');
  await press('Enter');
  await page.keyboard.type('segredo');
  await press('Enter', 'Enter');
  await page.keyboard.type('fora');
  assert.deepEqual((await shape()).slice(-5), ['h3:dito', 'toggle:guarda', 'p:segredo', 'p:fora', 'hr:']);
  await cursorAt('guarda');
  await press(mod + '+Enter');
  await line('segredo').waitFor({state: 'hidden'});
  await press(mod + '+Shift+ArrowUp');
  assert.deepEqual((await shape()).slice(-5), ['toggle:guarda', 'p:segredo', 'h3:dito', 'p:fora', 'hr:']);
  assert.equal(await line('segredo').isVisible(), false);
  await line('dentro').dblclick({position: {x: 24, y: 14}});
  await bar.waitFor();

  // Links: an address without https, a page of the workspace, and what is not an address.
  await press(mod + '+k');
  await workspace.getByRole('combobox', {name: 'Cole um endereço ou busque uma página'}).waitFor();
  await page.keyboard.type('javascript:alert(1)');
  assert.equal(await workspace.getByRole('option').count(), 0);
  await page.keyboard.press(mod + '+a');
  await page.keyboard.type('exemplo.com/a');
  await press('Enter');
  assert.equal(await line('dentro').locator('a').getAttribute('href'), 'https://exemplo.com/a');
  await press(mod + '+k');
  await page.keyboard.type('lancamento');
  await press('Enter');
  assert.match(await line('dentro').locator('a').getAttribute('href'), /^#work\/pages\/[\da-f-]{36}$/);
  const kept = JSON.stringify(await stored());
  assert.match(kept, /"type":"link","attrs":\{"href":"#work\/pages\//);
  assert(!/"color":null|"target"|"rel"/.test(kept), 'only what the server knows is stored');

  // Turning a line into a page takes what is inside it.
  await over('um');
  await grip.click();
  await page.keyboard.type('pagina');
  await workspace.getByRole('option', {name: /^Página/}).first().click();
  await workspace.locator('.workspace-page-link', {hasText: 'um'}).waitFor();
  assert(!(await shape()).includes('p:fim'));
  await workspace.locator('.workspace-page-link', {hasText: 'um'}).click();
  await page.waitForFunction(() => document.querySelector('textarea[aria-label="Título da página"]')?.value === 'um');
  assert.deepEqual(await shape(), ['p:fim']);

  // A page whose first block is a page opens with nothing marked; the mark comes when somebody picks the block.
  await newPage('Começo');
  await page.keyboard.type('primeira');
  await over('primeira');
  await grip.click();
  await page.keyboard.type('pagina');
  await workspace.getByRole('option', {name: /^Página/}).first().click();
  const first = workspace.locator('.workspace-page-link', {hasText: 'primeira'});
  const marked = () => first.evaluate(node => getComputedStyle(node, '::after').content !== 'none');
  await first.waitFor();
  await saved();
  await button('Gestos', tree).click();
  await line('Plano').waitFor();
  await button('Começo', tree).click();
  await first.waitFor();
  assert.equal(await marked(), false, 'nothing is marked before somebody picks');
  await first.hover();
  await grip.click();
  assert.equal(await marked(), true, 'the picked block is marked');
  await press('Escape');

  // A block goes to another page and comes back, whole, with both pages kept.
  await newPage('Origem');
  await page.keyboard.type('- vai');
  await press('Enter', 'Tab');
  await page.keyboard.type('junto');
  await saved();
  await over('vai');
  await grip.click();
  await page.keyboard.type('mover para');
  await press('ArrowRight');
  await item('Projetos').first().click();
  await workspace.locator('.workspace-pages__toast.is-visible', {hasText: 'Bloco movido para Projetos'}).waitFor();
  assert.deepEqual(await shape(), []);
  await button('Projetos', tree).click();
  await line('junto').waitFor();
  assert.equal(await workspace.locator('.workspace-pages__toast.is-visible').count(), 0, 'nothing to undo in another page');
  await button('Origem', tree).click();
  await page.waitForFunction(() => document.querySelector('textarea[aria-label="Título da página"]')?.value === 'Origem');
  assert.deepEqual(await shape(), []);
  await text.click();
  await page.keyboard.type('volta');
  await saved();
  const row = tree.locator('.workspace-pages__tree-row', {has: page.getByRole('button', {name: 'Projetos', exact: true})});
  await over('volta');
  const from = await grip.boundingBox(), place = await row.boundingBox();
  await page.mouse.move(from.x + 9, from.y + 12);
  await page.mouse.down();
  await page.mouse.move(from.x - 30, from.y, {steps: 4});
  await page.mouse.move(place.x + 40, place.y + 14, {steps: 6});
  assert(await row.evaluate(node => node.classList.contains('is-drop-target')));
  await page.mouse.up();
  await workspace.locator('.workspace-pages__toast.is-visible', {hasText: 'Bloco movido para Projetos'}).waitFor();
  assert.deepEqual(await shape(), []);
  await button('Desfazer').click();
  await line('volta').waitFor();
  await button('Projetos', tree).click();
  await line('junto').waitFor();
  assert.equal(await line('volta').count(), 0);

  // The address of a block opens the page at it.
  await over('junto');
  await grip.click();
  await option('Copiar link do bloco').click();
  const address = await page.evaluate(() => navigator.clipboard.readText());
  assert.match(address, /#work\/pages\/[\da-f-]{36}\/[\da-f-]{36}$/);
  await button('Gestos', tree).click();
  await line('Plano').waitFor();
  await page.goto(address);
  const reached = text.locator('.ProseMirror-selectednode', {hasText: 'junto'});
  await reached.waitFor();
  assert.notEqual(await reached.evaluate(node => getComputedStyle(node, '::after').content), 'none', 'the block of the address is marked');

  // On a phone the handle is at the foot of the screen, for the line with the cursor.
  await page.setViewportSize({width: 390, height: 844});
  await cursorAt('junto');
  const phone = await grip.boundingBox();
  assert(phone.y > 700 && phone.y < 780 && phone.x < 120 && phone.height >= 40, JSON.stringify(phone));
  await grip.click();
  await option('Excluir').click();
  assert.equal(await line('junto').count(), 0);
  await saved();
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);

  assert.deepEqual(errors, []);
  assert.deepEqual(elsewhere, []);
  console.log('PASS: gestures of a workspace page');
} finally {
  await browser?.close();
  child.kill();
}
