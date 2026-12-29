/** Who only reads opens pages, records and bases, sees no control that changes them and writes nothing. */
import assert from 'node:assert/strict';
import {openWork} from './support/work-browser.mjs';

const app = await openWork({args: ['--viewer']});
const {page, workspace, sidebar, tree, button, shot, wait, writes, errors, elsewhere, failed} = app;
const changing = ['Nova página', 'Nova base', 'Nova visualização', 'Adicionar capa', 'Adicionar ícone', 'Novo', 'Nova opção', 'Mover ou abrir ações do bloco', 'Adicionar bloco'];
const none = async where => {
  for (const name of changing) assert.equal(await workspace.getByRole('button', {name, exact: true}).count(), 0, `${where}: ${name}`);
};

await workspace.getByRole('heading', {name: 'Início da equipe', level: 1}).waitFor();
await workspace.locator('.ws-card').first().waitFor();
assert.equal(await workspace.locator('.tiptap').first().getAttribute('contenteditable'), 'false');
await workspace.locator('.tiptap p').first().hover();
await none('início');
await shot('leitor-inicio');

await workspace.locator('.task-linked-view').getByRole('button', {name: /ações|opções|mais/i}).last().click();
await shot('leitor-visao');
await page.keyboard.press('Escape');

// A card opens the record beside, with values that do not change.
await workspace.locator('.ws-card').first().click();
const beside = workspace.locator('.workspace-peek');
await beside.getByText('Em revisão', {exact: true}).waitFor();
await beside.getByText('Em revisão', {exact: true}).click();
await wait(200);
assert.equal(await workspace.locator('.ws-menu:visible, .ws-write:visible').count(), 0);
await none('registro');
await shot('leitor-registro');
await button('Fechar', beside).click();

await sidebar.getByRole('navigation', {name: 'Lista de bases'}).getByRole('button', {name: 'Processos', exact: true}).click();
const cell = workspace.locator('.ws-screen .ws-table__row').nth(1).locator('.ws-table__cell').nth(1);
await cell.click();
await page.keyboard.press('Enter');
await page.keyboard.type('x');
await wait(200);
assert.equal(await workspace.locator('.ws-write:visible').count(), 0);
await none('base');
await shot('leitor-base');

// The menu of a page only opens and copies.
const projects = button('Projetos', tree);
await projects.click({button: 'right'});
await wait(200);
for (const name of ['Mover para a lixeira', 'Duplicar', 'Renomear', 'Mover para']) assert.equal(await workspace.getByRole('menuitem', {name, exact: true}).count(), 0, name);
await shot('leitor-menu');
await page.keyboard.press('Escape');

const kept = writes.filter(request => !/favorites|visit|recent|search/.test(request.url())).map(request => request.method() + ' ' + request.url());
assert.deepEqual([kept, errors, elsewhere, failed], [[], [], [], []]);
await app.end();
console.log('ok who only reads');
