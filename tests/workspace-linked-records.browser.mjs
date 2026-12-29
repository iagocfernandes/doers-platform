/** Views of a base inside pages: each page has its own settings and tabs over the same records, and a record is also a page. */
import assert from 'node:assert/strict';
import {openWork} from './support/work-browser.mjs';

const app = await openWork();
const {page, workspace, button, path, titled, saved, errors, elsewhere, failed, shot} = app;
const body = workspace.locator('[data-workspace-page-editor]'), editor = body.locator('.tiptap');
const block = body.locator('section.task-linked-view'), view = body.locator('section.task-linked-view:not([hidden])');
const dialog = name => page.getByRole('dialog', {name, exact: true});
const combo = (scope, name) => scope.getByRole('combobox', {name, exact: true});
const names = scope => scope.locator('.ws-table__title').allInnerTexts().then(all => all.map(text => text.trim()));
const newPage = async name => {
  await button('Nova página').first().click();
  await page.waitForFunction(() => document.activeElement?.matches?.('textarea[aria-label="Título da página"]') && document.activeElement.value === 'Nova página');
  await page.keyboard.type(name);
  await page.keyboard.press('Enter');
  await page.waitForFunction(() => document.activeElement?.matches?.('.tiptap'));
};
const slash = async name => {
  await page.keyboard.type('/' + name);
  await workspace.getByRole('option', {name, exact: true}).waitFor();
  await page.keyboard.press('Enter');
};
const only = async option => {
  await button('Filtros', view).click();
  const rules = workspace.getByRole('dialog', {name: 'Filtros'});
  await rules.getByRole('button', {name: 'Adicionar filtro'}).click();
  await rules.getByLabel('Propriedade').selectOption({label: 'Área'});
  await rules.getByLabel('Valor').selectOption({label: option});
  await page.keyboard.press('Escape');
};

// A subpage in the middle of the text stays where it was asked for.
await newPage('Rotinas');
await page.keyboard.type('Antes');
await page.keyboard.press('Enter');
await slash('Página');
await titled('Nova página');
await page.waitForFunction(() => document.activeElement?.matches?.('textarea[aria-label="Título da página"]'));
await page.keyboard.type('Dentro');
await saved();
await button('Rotinas', path).click();
await titled('Rotinas');
const inner = editor.getByRole('link', {name: 'Dentro', exact: true});
await inner.waitFor();
assert.deepEqual((await editor.locator(':scope > *').allInnerTexts()).map(text => text.trim()).filter(Boolean), ['Antes', 'Dentro']);

// The same view in two pages, each with its filter.
const link = async () => {
  await page.evaluate(() => {document.querySelector('.tiptap').editor.commands.focus('end');});
  await page.waitForFunction(() => document.activeElement?.matches?.('.tiptap'));
  await slash('Visualização vinculada');
  const insert = dialog('Inserir visualização');
  await combo(insert, 'Base de dados').selectOption({label: 'Processos'});
  await combo(insert, 'Visualização').selectOption({label: 'Todos os processos · Tabela'});
  await insert.getByRole('button', {name: 'Inserir visualização', exact: true}).click();
  await block.locator('.ws-table').waitFor();
};
await link();
const all = await names(block), source = await block.getAttribute('data-linked-work-view'), own = await block.getAttribute('data-block-id');
assert(all.length >= 2);
await only('Marketing');
await page.waitForFunction(count => document.querySelectorAll('.task-linked-view .ws-table__title').length < count, all.length);
const marketing = await names(block);
await saved();
await newPage('Tudo');
await link();
assert.equal(await block.getAttribute('data-linked-work-view'), source);
assert.deepEqual(await names(block), all);
await button('Rotinas', app.tree).click();
await titled('Rotinas');
await block.locator('.ws-table').waitFor();
assert.deepEqual(await names(block), marketing);

// Tabs: another view beside this one, kept after a reload, and back to one block when it is the last.
const tabs = body.getByRole('tablist', {name: 'Visualizações da base', exact: true}), tab = name => tabs.getByRole('tab', {name, exact: true});
const more = async name => {
  await view.getByLabel('Mais ações da visualização', {exact: true}).click();
  await button(name, view).click();
};
await more('Adicionar aba');
const picker = dialog('Inserir visualização');
await picker.getByRole('button', {name: 'Criar nova', exact: true}).click();
await picker.getByLabel('Nome', {exact: true}).fill('Índice');
await combo(picker, 'Formato').selectOption('list');
await picker.getByRole('button', {name: 'Criar e inserir', exact: true}).click();
await tab('Índice').waitFor();
assert.equal(await tabs.getByRole('tab').count(), 2);
await saved();
await shot('abas-na-pagina');
await page.reload();
await tab('Índice').click();
await more('Remover aba');
await tabs.waitFor({state: 'hidden'});
await saved();
assert.equal(await block.getAttribute('data-block-id'), own);

// A record is a page: it has a place, and pages of its own.
await view.locator('.ws-table__row').nth(1).hover();
await view.getByRole('button', {name: 'Abrir ' + marketing[0], exact: true}).click();
const beside = workspace.locator('.workspace-peek');
await beside.getByRole('button', {name: 'Abrir em página inteira'}).first().click();
await titled(marketing[0]);
await workspace.getByRole('button', {name: 'Ações da página', exact: true}).click();
await workspace.getByRole('option', {name: 'Nova página dentro', exact: true}).click();
await page.waitForFunction(() => document.activeElement?.value === 'Nova página');
await page.keyboard.type('Lista de conferência');
await saved();
await page.reload();
await titled('Lista de conferência');
await button(marketing[0], path).waitFor();
assert.match(await path.innerText(), new RegExp('Processos\\s+' + marketing[0] + '\\s+Lista de conferência'));


assert.deepEqual([errors, elsewhere, failed], [[], [], []]);
await app.end();
console.log('ok linked records');
