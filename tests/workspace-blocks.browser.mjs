/** The blocks beyond text: title 4, callout, code, image, bookmark, table of contents and columns, each made, moved, kept and read again. */
import assert from 'node:assert/strict';
import {Buffer} from 'node:buffer';
import {openWork} from './support/work-browser.mjs';

const app = await openWork();
const {page, button, errors, elsewhere, writes, failed, workspace, saved, shot} = app;
// A drawing of one green point, enough to be an image.
const point = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR4nGNgaPjfAAADQgGAeWqR6QAAAABJRU5ErkJggg==', 'base64');
const text = workspace.getByRole('textbox', {name: 'Conteúdo da página'});
const option = name => workspace.getByRole('option', {name, exact: true}).or(workspace.getByRole('menuitem', {name, exact: true}));
const press = async (...keys) => {for (const key of keys) await page.keyboard.press(key);};
const type = words => page.keyboard.type(words);
const mod = await page.evaluate(() => /Mac/.test(navigator.platform)) ? 'Meta' : 'Control';
const document = () => page.evaluate(() => globalThis.document.querySelector('.tiptap').editor.getJSON());
/** The page in a line: each block and what is inside, without names or widths. */
const brief = node => node.type === 'text' ? node.text : ({paragraph: 'p', heading: 'h' + node.attrs?.level, workspaceColumns: 'cols', workspaceColumn: 'col', workspaceCallout: 'callout',
  codeBlock: 'code', workspaceImage: 'image', workspaceBookmark: 'site', workspaceToc: 'toc', hardBreak: '/'}[node.type] || node.type) + (node.content ? '(' + node.content.map(brief).join(' ') + ')' : '');
const shape = async () => (await document()).content.map(brief);
const make = async words => {
  await type('/' + words);
  await workspace.locator('.ws-menu').waitFor().catch(async error => {throw Error(words + ' em ' + (await shape()).join(' | '), {cause: error});});
  await press('Enter');
};
const block = words => text.locator('p, h4').filter({hasText: new RegExp('^' + words + '$')});
const hold = async words => {
  // In the middle of the screen: near its ends, dragging also scrolls.
  await block(words).evaluate(node => node.scrollIntoView({block: 'center'}));
  await block(words).hover();
  await page.waitForFunction(node => {
    const grip = globalThis.document.querySelector('.ws-gutter.is-visible')?.getBoundingClientRect(), box = node.getBoundingClientRect();
    return grip && grip.top + 12 > box.top && grip.top + 12 < box.bottom && Math.abs(box.left - grip.right) < 30;
  }, await block(words).elementHandle());
  return button('Ações do bloco');
};
const dropAt = async (words, place, to) => {
  const box = await (await hold(words)).boundingBox(), [x, y] = to(await place.boundingBox());
  await page.mouse.move(box.x + 8, box.y + 12);
  await page.mouse.down();
  await page.mouse.move(box.x + 30, box.y + 20);
  await page.mouse.move(x, y, {steps: 6});
  await page.mouse.up();
};

await button('Nova página').first().click();
await page.waitForFunction(() => globalThis.document.activeElement?.matches?.('textarea[aria-label="Título da página"]'));
await type('Blocos');
await press('Enter');
await page.waitForFunction(() => globalThis.document.activeElement?.matches?.('.tiptap'));

// Table of contents and title 4.
await make('sumario');
await workspace.getByText('Os títulos da página aparecem aqui.').waitFor();
await type('#### Detalhes');
await press('Enter');
await workspace.getByRole('navigation', {name: 'Sumário'}).getByRole('button', {name: 'Detalhes'}).waitFor();
assert.equal(await text.locator('h4').evaluate(node => getComputedStyle(node).fontSize), '16px');

// Callout: with an icon that changes, and with more than one line.
await make('destaque');
await type('Atenção');
await press('Enter');
await type('com calma');
await button('Ícone do destaque: 💡').click();
await workspace.getByRole('combobox').fill('foguete');
await press('Enter');
await button('Ícone do destaque: 🚀').waitFor();
await press('Enter', 'Enter');

// Code: three ` make it, Tab and Enter are of it, and nothing is a shortcut inside.
await type('```');
await type('se x:');
await press('Enter', 'Tab');
await type('# /nada');
assert.equal(await workspace.locator('.ws-menu').count(), 0, (await shape()).join(' | '));
await button('Linguagem: Texto simples').click();
await workspace.getByRole('combobox').fill('pyth');
await press('Enter');
await button('Linguagem: Python').waitFor();
await press(mod + '+ArrowDown', 'ArrowDown');
assert.deepEqual((await shape()).slice(0, 4), ['toc', 'h4(Detalhes)', 'callout(p(Atenção) p(com calma))', 'code(se x:\n  # /nada)']);

// Bookmark: only an address of the web.
await page.evaluate(() => {
  const {editor} = globalThis.document.querySelector('.tiptap');
  editor.commands.focus('end');
});
if ((await shape()).at(-1) !== 'p') await press('Enter');
await make('marcador');
await workspace.getByRole('combobox', {name: 'Cole o endereço do site…'}).fill('javascript:alert(1)');
assert.equal(await workspace.getByRole('option').count(), 0);
await workspace.getByRole('combobox').fill('exemplo.test/guia');
await press('Enter');
await workspace.getByRole('link', {name: /exemplo\.test/}).waitFor();

// Image: chosen, with a caption and another width.
await type('/imagem');
await workspace.locator('.ws-menu').waitFor();
await page.waitForFunction(() => document.querySelector('.ws-menu [aria-selected=true], .ws-menu .is-active')?.textContent.includes('Imagem'));
const [chooser] = await Promise.all([page.waitForEvent('filechooser'), press('Enter')]);
await chooser.setFiles({name: 'ponto.png', mimeType: 'image/png', buffer: point});
const image = text.locator('.workspace-image');
await image.locator('img').waitFor();
await image.click();
await press('Enter');
await type('Um ponto verde');
await image.locator('img').click();
await image.locator('img').hover();
await button('Ações do bloco').click();
await option('Largura').click();
await option('Metade').click();
await page.waitForFunction(() => {
  const frame = globalThis.document.querySelector('.workspace-image__frame');
  return Math.abs(frame.offsetWidth / frame.parentElement.clientWidth - .5) < .01;
});
await saved();
await shot('blocos-1');

// Columns by "/": Tab does not mix them, and each keeps its own.
await page.evaluate(() => {globalThis.document.querySelector('.tiptap').editor.commands.focus('end');});
await make('2 colunas');
await type('esquerda');
await press('Enter');
await type('mais');
await text.locator('.workspace-column').nth(1).locator('p').click();
await type('direita');
const columns = async () => {
  const all = await shape();
  return all.filter(line => line.startsWith('cols'));
};
assert.deepEqual(await columns(), ['cols(col(p(esquerda) p(mais)) col(p(direita)))']);
const [left, right] = await Promise.all([0, 1].map(at => text.locator('.workspace-column').nth(at).boundingBox()));
assert(Math.abs(left.y - right.y) <= 1 && Math.abs(right.x - left.x - left.width - 46) <= 1 && Math.abs(left.width - right.width) <= 1);

// Dragging: into the other column, and beside a block, that makes one more.
await dropAt('mais', block('direita'), ({x, y, height}) => [x + 20, y + height - 2]);
assert.deepEqual(await columns(), ['cols(col(p(esquerda)) col(p(direita) p(mais)))']);
await dropAt('mais', text.locator('.workspace-column').nth(1), ({x, y, width}) => [x + width - 6, y + 12]);
assert.deepEqual(await columns(), ['cols(col(p(esquerda)) col(p(direita)) col(p(mais)))']);
await press(mod + '+z');
assert.deepEqual(await columns(), ['cols(col(p(esquerda)) col(p(direita) p(mais)))']);

// The width, by mouse and by keyboard.
const edge = workspace.getByRole('separator', {name: 'Largura das colunas'});
const at = await edge.boundingBox();
await page.mouse.move(at.x + 6, at.y + 10);
await page.mouse.down();
await page.mouse.move(at.x + 106, at.y + 10, {steps: 4});
await page.mouse.up();
const widths = async () => (await document()).content.find(({type}) => type === 'workspaceColumns').content.map(({attrs}) => attrs.width);
const [wide, thin] = await widths();
assert(wide > 60 && wide < 70 && wide + thin === 100, 'widths ' + [wide, thin]);
await edge.focus();
await press('ArrowLeft');
assert.deepEqual(await widths(), [wide - 5, thin + 5]);

// By the menu, and out by the keys. What is left alone goes back to the page.
await (await hold('mais')).click();
await option('Levar à coluna da esquerda').click();
assert.deepEqual(await columns(), ['cols(col(p(esquerda) p(mais)) col(p(direita)))']);
await block('direita').click();
await page.waitForFunction(() => {
  const {selection} = globalThis.document.querySelector('.tiptap').editor.state;
  return !selection.node && selection.$from.parent.textContent === 'direita';
});
await press(mod + '+Shift+ArrowDown');
assert.deepEqual(await columns(), []);
assert.deepEqual((await shape()).filter(line => /esquerda|mais|direita/.test(line)), ['p(esquerda)', 'p(mais)', 'p(direita)']);
await (await hold('direita')).click();
await option('Pôr ao lado do de cima').click();
assert.deepEqual(await columns(), ['cols(col(p(mais)) col(p(direita)))']);

// Kept and read again, all equal; opening does not write.
await saved();
const before = await shape();
await shot('blocos-2');
await page.reload();
await image.locator('img').waitFor();
assert.deepEqual(await shape(), before);
await app.wait(900);
const count = writes.length;
await page.setViewportSize({width: 390, height: 844});
const boxes = await Promise.all([0, 1].map(n => text.locator('.workspace-column').nth(n).boundingBox()));
assert(boxes[1].y >= boxes[0].y + boxes[0].height - 1, 'on a phone the columns are one below the other');
await app.wait(300);
assert.equal(writes.length, count);
await shot('blocos-celular');

// A copied image: in its own page it comes again; from another page only its words do, and the page goes on being saved.
await page.setViewportSize({width: 1440, height: 900});
const paste = id => page.evaluate(id => {
  const {editor} = globalThis.document.querySelector('.tiptap'), data = new DataTransfer();
  data.setData('text/html', `<figure data-workspace-image="${id}"><figcaption>legenda colada</figcaption></figure>`);
  editor.commands.setTextSelection(editor.state.doc.content.size - 1);
  editor.view.dom.dispatchEvent(new ClipboardEvent('paste', {clipboardData: data, bubbles: true, cancelable: true}));
}, id);
const own = (await document()).content.find(({type}) => type === 'workspaceImage').attrs.attachmentId;
await paste('00000000-0000-4000-8000-000000000000');
await workspace.getByText('Imagens e arquivos de outra página não vêm junto. Envie o arquivo aqui.').waitFor();
assert.equal(JSON.stringify(await document()).includes('00000000-0000-4000-8000-000000000000'), false);
assert.equal(await text.locator('p').filter({hasText: 'legenda colada'}).count(), 1);
await app.wait(1200);
await saved();
await paste(own);
await page.waitForFunction(() => globalThis.document.querySelectorAll('.tiptap .workspace-image').length === 2);
await app.wait(1200);
await saved();

assert.deepEqual([errors, elsewhere, failed], [[], [], []]);
await app.end();
console.log('ok blocks');
