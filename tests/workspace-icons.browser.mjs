/** The inventory of icons: every emoji and the icons of one colour, by category, search, skin and colour, on a page, in the bar, on a record and in a callout. */
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {openWork} from './support/work-browser.mjs';
import {emojiIn, iconOf} from '../dist/workspace-appearance.js';

const from = async name => (await import(`../dist/vendor/page-icons/${name}.js`)).default;
const emojis = (await from('emojis')).flatMap(([, , found]) => found), icons = (await from('icons')).flatMap(([, , found]) => found);
// Everything on offer can be drawn, and is accepted by who reads it.
assert(emojis.length > 1800 && icons.length > 1400);
for (const [face, , , skins] of emojis) for (const each of [face, ...(skins ? skins.split(' ') : [])]) assert.equal(emojiIn(each), each, each);
assert.equal(new Set(icons.map(([name]) => name)).size, icons.length);
for (const [name] of icons) {
  assert((await from(name[0]))[name], name);
  assert.deepEqual(iconOf({icon: name + '_blue'}), {icon: name, tone: 'blue'});
}
assert(readFileSync('dist/vendor/page-icons/LICENSE.txt', 'utf8').includes('MIT'));

async function run(options, name, whole) {
  const app = await openWork(options);
  const {page, workspace, sidebar, button, title, titled, saved, shot, errors, elsewhere, failed} = app;
  const panel = workspace.locator('.ws-icons'), input = panel.getByRole('combobox', {name: 'Buscar um ícone'}), cells = panel.getByRole('option');
  const top = workspace.locator('.workspace-pages__title-icon'), heading = text => panel.locator('.ws-menu__heading').filter({hasText: text}).first();
  const tab = text => panel.getByRole('button', {name: text, exact: true}).click();
  await titled('Início da equipe');
  if (!options.touch) await title.hover();
  await button('Adicionar ícone').click();
  await cells.nth(1800).waitFor({state: 'attached'});
  await page.waitForTimeout(200);
  await shot(name + '-emojis');
  if (options.touch) assert.equal(await input.evaluate(node => node === document.activeElement), false, 'o teclado não sobe sozinho');
  await tab('Ícones');
  await heading('Escritório').waitFor();
  assert.equal(await cells.count(), icons.length);
  assert.equal(await panel.locator('.ws-icons__grid button:not(:has(path))').count(), 0, 'todo ícone tem desenho');
  await panel.getByRole('button', {name: 'Azul', exact: true}).click();
  await shot(name + '-icones');
  await input.fill('foguete');
  await cells.first().waitFor();
  assert.equal(await cells.first().getAttribute('aria-label'), 'Foguete');
  await input.press('Enter');
  await panel.waitFor({state: 'detached'});
  await top.locator('[data-tone="blue"] svg path').waitFor();
  assert.equal(await top.locator('[data-tone="blue"]').evaluate(node => getComputedStyle(node).color), 'rgb(56, 125, 201)');
  await shot(name + '-pagina');
  if (whole) {
    await saved();
    await sidebar.locator('.workspace-pages__tree-row').filter({hasText: 'Início da equipe'}).first().locator('.workspace-page-icon[data-tone="blue"] svg.ws-shape').waitFor();
    // Drawn again from what was saved, asking only for the letter it wears.
    const asked = [];
    page.on('request', request => {if (request.url().includes('page-icons')) asked.push(request.url().split('/').pop());});
    await page.reload();
    await titled('Início da equipe');
    await top.locator('[data-tone="blue"] svg path').waitFor();
    assert.deepEqual(asked, ['r.js']);
    // Opens where the person was; the words without accents, and the ones of the work, find it too.
    await button('Trocar ícone').click();
    await heading('Recentes').waitFor();
    assert.equal(await cells.first().getAttribute('aria-label'), 'Foguete');
    await input.fill('calendario');
    await cells.first().waitFor();
    assert.match(await cells.first().getAttribute('aria-label'), /^Calendário/);
    await input.fill('nadaquexista');
    await heading('Nenhum resultado').waitFor();
    await input.fill('');
    // The categories lead to their place, and the arrows walk the grid.
    await heading('Setas').waitFor({state: 'attached'});
    await panel.getByRole('navigation', {name: 'Categorias'}).getByRole('button', {name: 'Natureza'}).click();
    const [box, place] = [await panel.locator('.ws-icons__list').boundingBox(), await heading('Natureza').boundingBox()];
    assert(Math.abs(place.y - box.y) < 4, 'a categoria sobe para o alto');
    await tab('Emojis');
    await heading('Bandeiras').waitFor({state: 'attached'});
    await input.press('ArrowDown');
    const start = await panel.locator('.is-active').boundingBox();
    await input.press('ArrowDown');
    const below = await panel.locator('.is-active').boundingBox();
    assert(below.y > start.y && Math.abs(below.x - start.x) < 2, 'a seta desce uma linha');
    // A skin, kept for the next time.
    await panel.getByRole('button', {name: /^Tom de pele/}).click();
    await input.fill('mão acenando');
    await cells.first().filter({hasText: '👋🏻'}).click();
    await top.filter({hasText: '👋🏻'}).waitFor();
    await saved();
    // An emoji that is pasted, whole.
    await button('Trocar ícone').click();
    await input.fill('🏴󠁧󠁢󠁥󠁮󠁧󠁿');
    await panel.getByRole('option', {name: /^Usar/}).waitFor();
    await input.press('Enter');
    await saved();
    await page.reload();
    await top.filter({hasText: '🏴󠁧󠁢󠁥󠁮󠁧󠁿'}).waitFor();
    // The same inventory for a callout, where only emojis fit.
    await workspace.locator('.tiptap > p').first().click();
    await page.keyboard.press('End');
    await page.keyboard.press('Enter');
    await page.keyboard.type('/destaque');
    await page.waitForTimeout(250);
    await page.keyboard.press('Enter');
    await workspace.locator('.workspace-callout__icon').first().click();
    await cells.nth(1800).waitFor({state: 'attached'});
    assert.equal(await panel.getByRole('button', {name: 'Ícones', exact: true}).count(), 0);
    await input.fill('financeiro');
    await cells.first().click();
    await workspace.locator('.workspace-callout__icon').filter({hasText: '💰'}).waitFor();
    await saved();
    // Out of having one.
    await button('Trocar ícone').click();
    await tab('Remover ícone');
    await top.waitFor({state: 'detached'});
    await saved();
    // Esc closes and gives the focus back.
    await title.hover();
    await button('Adicionar ícone').click();
    await panel.waitFor();
    await page.keyboard.press('Escape');
    await panel.waitFor({state: 'detached'});
    assert.equal(await page.evaluate(() => document.activeElement.className.includes('title-icon')), true);
  }
  assert.deepEqual([errors, elsewhere, failed], [[], [], []]);
  await app.end();
}

/** A slow net and a broken one: what is on the screen is never taken for the other kind, and a new try asks again. */
async function weakNet() {
  const app = await openWork({}), {page, workspace, button, title, titled, saved, errors} = app;
  const panel = workspace.locator('.ws-icons'), input = panel.getByRole('combobox'), cells = panel.getByRole('option'), sent = [];
  page.on('request', request => {if (request.method() === 'PATCH') sent.push(request.postDataJSON().appearance);});
  await titled('Início da equipe');
  await title.hover();
  // The list is late: Enter waits for what was typed.
  let come, late = new Promise(resolve => {come = resolve;});
  await page.route(/page-icons\/emojis\.js/, async route => {
    await late;
    return route.continue();
  });
  await button('Adicionar ícone').click();
  await input.fill('foguete');
  await input.press('Enter');
  come();
  await workspace.locator('.workspace-pages__title-icon').filter({hasText: '🚀'}).waitFor();
  await panel.waitFor({state: 'detached'});
  await saved();
  await button('Trocar ícone').click();
  await cells.nth(1800).waitFor({state: 'attached'});
  sent.length = 0;
  let go, held = new Promise(resolve => {go = resolve;}), broken = false;
  await page.route(/page-icons\/(icons|[a-z])\.js/, async route => {
    await held;
    return broken ? route.abort() : route.continue();
  });
  await input.press('ArrowDown');
  // The three ways of choosing, at once after the change of kind and with the notice on.
  await panel.getByRole('button', {name: 'Ícones', exact: true}).click();
  assert.equal(await cells.count(), 0);
  for (const wait of [0, 300]) {
    await page.waitForTimeout(wait);
    await panel.getByRole('button', {name: 'Sortear um ícone'}).click();
    await input.press('Enter');
    assert(await panel.isVisible());
  }
  broken = true;
  go();
  const again = panel.getByRole('button', {name: 'Tentar de novo'});
  await again.waitFor();
  await panel.getByRole('button', {name: 'Sortear um ícone'}).click();
  assert.deepEqual(sent, []);
  broken = false;
  await again.click();
  await cells.nth(1400).waitFor({state: 'attached'});
  await panel.getByRole('button', {name: 'Sortear um ícone'}).click();
  await saved();
  assert.match(sent.at(-1).icon, /^[a-z0-9-]+_gray$/);
  // A name that is not in the inventory is drawn as any page.
  assert.equal(await page.evaluate(async () => {
    const {drawIcon, inventory} = await import(performance.getEntriesByType('resource').find(({name}) => name.endsWith('/workspace-icons.js')).name), node = document.createElement('span');
    await inventory('c');
    drawIcon(node, 'constructor', 'comum');
    return node.innerHTML;
  }), 'comum');
  assert.deepEqual(errors.filter(text => !/ERR_FAILED/.test(text)), []);
  await app.end();
}

await run({}, 'icones-1440', true);
await Promise.all([weakNet(), run({scheme: 'dark'}, 'icones-1440-escuro'), run({width: 390, height: 844, touch: true, scheme: 'dark'}, 'icones-390-escuro')]);
console.log('ok inventory: ' + emojis.length + ' emojis, ' + icons.length + ' icons');
