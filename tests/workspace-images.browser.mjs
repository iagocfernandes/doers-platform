/** Images of the company: the icon and the cover of a page and of a record, kept here and shown in the sidebar and in the gallery. With many records, a base stays quick and whole. */
import assert from 'node:assert/strict';
import {deflateSync, crc32} from 'node:zlib';
import {openWork} from './support/work-browser.mjs';

/** A plain PNG of one color, made here. */
function png(width, height, color) {
  const part = (name, data) => {
    const body = Buffer.concat([Buffer.from(name), data]), size = Buffer.alloc(4), sum = Buffer.alloc(4);
    size.writeUInt32BE(data.length);
    sum.writeUInt32BE(crc32(body));
    return Buffer.concat([size, body, sum]);
  };
  const head = Buffer.alloc(13);
  head.writeUInt32BE(width);
  head.writeUInt32BE(height, 4);
  head.set([8, 2], 8);
  const line = Buffer.concat([Buffer.from([0]), ...Array(width).fill(Buffer.from(color))]);
  return Buffer.concat([Buffer.from([137, 80, 78, 71, 13, 10, 26, 10]), part('IHDR', head), part('IDAT', deflateSync(Buffer.concat(Array(height).fill(line)))), part('IEND', Buffer.alloc(0))]);
}

const app = await openWork({args: ['--records', '498']});
const {page, workspace, sidebar, button, title, titled, saved, shot, errors, elsewhere, failed} = app;
const option = name => workspace.getByRole('option', {name, exact: true}).or(workspace.getByRole('menuitem', {name, exact: true}));
const send = async (name, color, width = 1200, height = 600) => {
  const [chooser] = await Promise.all([page.waitForEvent('filechooser'), option('Enviar imagem').click()]);
  await chooser.setFiles({name, mimeType: 'image/png', buffer: png(width, height, color)});
};
const loaded = selector => page.waitForFunction(selector => {
  const image = document.querySelector(selector);
  return image?.complete && image.naturalWidth > 0;
}, selector);

await titled('Início da equipe');
await title.hover();
await button('Adicionar capa').click();
await workspace.locator('.workspace-pages__cover').hover({position: {x: 40, y: 40}});
await button('Trocar capa').click();
await send('capa.png', [52, 104, 110]);
await loaded('.workspace-pages__cover img');
await title.hover();
await button('Adicionar ícone').click();
await send('icone.png', [214, 108, 74], 200, 200);
await loaded('.workspace-pages__title-icon img');
await saved();
await loaded('.workspace-pages__tree-row img');
assert.equal((await workspace.locator('.workspace-pages__title-icon').first().boundingBox()).width, 78);

// What is not an image is refused, and the cover stays.
await workspace.locator('.workspace-pages__cover').hover({position: {x: 40, y: 40}});
await button('Trocar capa').click();
const [wrong] = await Promise.all([page.waitForEvent('filechooser'), option('Enviar imagem').click()]);
await wrong.setFiles({name: 'falsa.png', mimeType: 'image/png', buffer: Buffer.from('nada')});
await workspace.locator('.workspace-pages__toast.is-visible').waitFor();
await loaded('.workspace-pages__cover img');

await page.reload();
await titled('Início da equipe');
await loaded('.workspace-pages__cover img');
await loaded('.workspace-pages__title-icon img');

// The cover of a record is the one of its card.
const gallery = workspace.locator('.ws-gallery');
await gallery.locator('.ws-card').first().waitFor();
await gallery.getByText('Conferir fechamento operacional', {exact: true}).click();
const beside = workspace.locator('.workspace-peek');
await beside.getByRole('textbox', {name: 'Título da página'}).hover();
await button('Adicionar capa', beside).click();
await beside.locator('.workspace-pages__cover').hover({position: {x: 40, y: 40}});
await button('Trocar capa', beside).click();
await send('registro.png', [120, 96, 160]);
await loaded('.workspace-peek .workspace-pages__cover img');
await loaded('.ws-gallery .ws-card__cover img');
await button('Fechar', beside).click();
await shot('home-com-imagens');

// The icon of any page changes from its line in the navigation, and what is open stays open.
const more = async name => {
  await sidebar.locator('.workspace-pages__tree-row').filter({hasText: name}).first().hover();
  await button('Ações de ' + name, sidebar).first().click();
};
const lineIcon = name => sidebar.locator('.workspace-pages__tree-row').filter({hasText: name}).first().locator('.workspace-page-icon');
await more('Projetos');
await shot('menu-da-barra');
await option('Adicionar ícone').click();
await workspace.getByRole('combobox', {name: 'Buscar ou colar um emoji…'}).or(workspace.getByPlaceholder('Buscar ou colar um emoji…')).first().waitFor();
await shot('icone-pela-barra');
await option('Alvo, meta').click();
await lineIcon('Projetos').filter({hasText: '🎯'}).waitFor();
assert.equal(await title.inputValue(), 'Início da equipe');
await more('Áreas');
await option('Adicionar ícone').click();
await send('area.png', [60, 140, 90], 200, 200);
await page.waitForFunction(() => [...document.querySelectorAll('.workspace-pages__tree-row')].find(row => row.innerText.trim() === 'Áreas')?.querySelector('img')?.naturalWidth > 0);
await more('Início da equipe');
await option('Trocar ícone').click();
await option('Casa, início').click();
await workspace.locator('.workspace-pages__title-icon').filter({hasText: '🏠'}).first().waitFor();
await saved();
await page.reload();
await titled('Início da equipe');
await lineIcon('Projetos').filter({hasText: '🎯'}).waitFor();
await lineIcon('Início da equipe').filter({hasText: '🏠'}).waitFor();
await more('Projetos');
await option('Trocar ícone').click();
await option('Remover ícone').click();
await lineIcon('Projetos').filter({hasText: '🎯'}).waitFor({state: 'detached'});

// The same for a record among the favourites, also while it is open beside.
await gallery.getByText('Conferir fechamento operacional', {exact: true}).click();
await button('Adicionar aos favoritos', beside).click();
const kept = () => sidebar.locator('.workspace-pages__tree-row', {has: page.locator('[data-workspace-favorite]')});
await kept().first().waitFor();
for (const [name, emoji] of [['Foguete, lançamento', '🚀'], ['Estrela', '⭐️']]) {
  await kept().first().hover();
  await kept().first().locator('[data-workspace-actions]').click();
  await option(emoji === '🚀' ? 'Adicionar ícone' : 'Trocar ícone').click();
  await option(name).click();
  await kept().first().locator('.workspace-page-icon').filter({hasText: emoji}).waitFor();
  if (emoji === '🚀') {
    await beside.locator('.workspace-pages__title-icon').filter({hasText: emoji}).first().waitFor();
    await button('Fechar', beside).click();
  }
}

// With the page scrolled, the record opens whole on the screen and stays there while the page behind it goes on.
const whole = async (width, height) => {
  await page.waitForTimeout(260);
  const box = await beside.boundingBox();
  assert.deepEqual([box.y, box.height, box.x + box.width], [0, height, width], 'o registro ao lado ocupa a altura da tela');
  assert.equal(await button('Fechar', beside).evaluate(node => {
    const {x, y, width, height} = node.getBoundingClientRect();
    return node.contains(document.elementFromPoint(x + width / 2, y + height / 2));
  }), true, 'o botão de fechar fica à mão');
};
for (const [width, height] of [[1440, 420], [1024, 420]]) {
  await page.setViewportSize({width, height});
  await page.evaluate(() => scrollTo(0, 300));
  await page.waitForFunction(() => scrollY > 100);
  await gallery.getByText('Conferir fechamento operacional', {exact: true}).click();
  await beside.getByRole('textbox', {name: 'Título da página'}).waitFor();
  await whole(width, height);
  await page.evaluate(() => scrollBy(0, 160));
  await whole(width, height);
  await shot('registro-com-rolagem-' + width);
  // A window made narrow with the record open: the bar at the foot covers nothing of it.
  await page.setViewportSize({width: 574, height: 600});
  await page.waitForTimeout(100);
  const box = await beside.boundingBox(), foot = await page.locator('.tab-bar').boundingBox();
  assert.deepEqual([box.x, box.y, box.width, box.y + box.height], [0, 0, 574, foot.y]);
  await button('Fechar', beside).click();
}
await page.setViewportSize({width: 1440, height: 900});

// Five hundred records: the most a base has. The last one is reached and one changes in place.
const began = Date.now();
await sidebar.getByRole('navigation', {name: 'Lista de bases'}).getByRole('button', {name: 'Processos', exact: true}).click();
const base = workspace.locator('.workspace-pages__database-area');
await base.locator('.ws-table__title').first().waitFor();
await page.waitForFunction(() => document.querySelectorAll('.workspace-pages__database-area .ws-table__title').length === 500, null, {timeout: 20000});
const took = Date.now() - began;
const last = base.locator('.ws-table__row').filter({hasText: 'Processo 498'});
await last.locator('.ws-table__cell').nth(3).click();
const typing = Date.now();
await page.locator('.ws-write').fill('Outra pessoa');
await page.keyboard.press('Enter');
await last.getByText('Outra pessoa').waitFor();
const cell = Date.now() - typing;
assert(cell < 1500, 'uma célula entre quinhentas em ' + cell + ' ms');

assert.deepEqual([errors, elsewhere, failed], [[], [], []]);
await app.end();
console.log(`ok images and many records: ${took} ms para os 500, ${cell} ms para uma célula`);
