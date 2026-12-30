/** A base with more than one view on a page: its tools stay beside the tabs, and the mark of a base that was picked goes away when somebody uses it. */
import assert from 'node:assert/strict';
import {mkdtemp, rm, writeFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {openWork} from './support/work-browser.mjs';

const sandbox = await mkdtemp(join(tmpdir(), 'doers-tabs-')), manifest = join(sandbox, 'structure.json');
try {
  await writeFile(manifest, JSON.stringify({
    pages: [{key: 'catalog', title: 'Catálogo da equipe', parent_key: null, blocks: [{type: 'database', database: 'items'}]}],
    databases: [{key: 'items', title: 'Itens', description: '', fields: ['Fase', 'Faixa', 'Frente', 'Resumo', 'Marco'].map(name => ({key: name.toLowerCase(), name, type: 'text'})),
      views: [{key: 'a', name: 'Tabela', layout: 'table'}, {key: 'b', name: 'Lista', layout: 'list'}]}],
  }), {mode: 0o600});
  for (const [width, scheme] of [[1440, 'light'], [1000, 'light'], [1000, 'dark']]) {
    const app = await openWork({width, height: 700, scheme, args: ['--workspace-structure', manifest]});
    const {page, workspace, tree, titled, saved, shot, errors, elsewhere, failed} = app;
    if (await tree.isVisible()) await tree.getByRole('button', {name: 'Catálogo da equipe', exact: true}).click();
    else {
      await workspace.locator('.tiptap').waitFor();
      await page.keyboard.press('ControlOrMeta+k');
      await page.keyboard.type('Catálogo da equipe');
      await workspace.getByRole('option', {name: /Catálogo da equipe/}).first().waitFor();
      await page.keyboard.press('Enter');
    }
    await titled('Catálogo da equipe');
    await workspace.locator('.workspace-page-link').filter({hasText: 'Itens'}).click();
    await titled('Itens');
    const group = workspace.locator('.workspace-view-tabs'), tabs = group.getByRole('tablist'), panel = group.locator('.task-linked-view').first();
    const create = panel.getByRole('button', {name: 'Novo registro', exact: true}), table = panel.locator('.ws-table');
    await create.waitFor();
    await page.waitForTimeout(400);
    const above = async when => {
      const [tools, head, names] = [await create.boundingBox(), await table.boundingBox(), await tabs.boundingBox()];
      assert(tools.y + tools.height <= head.y + 1, `${width}: a barra fica acima da tabela, ${when}`);
      assert(Math.abs(tools.y + tools.height / 2 - names.y - names.height / 2) < 8, `${width}: a barra fica ao lado das abas, ${when}`);
    };
    const marked = () => group.evaluate(node => [node, ...node.querySelectorAll('.task-linked-view')].some(each => getComputedStyle(each, '::after').content !== 'none'));
    await above('ao abrir');
    await create.click();
    await workspace.locator('.ws-write').waitFor();
    const [box, cell] = [await workspace.locator('.ws-write__box').boundingBox(), await table.locator('.ws-table__row .ws-table__cell').first().boundingBox()];
    assert(Math.abs(box.x - cell.x) < 3, `${width}: o nome se escreve no lugar dele`);
    await page.keyboard.press('Escape');
    assert.equal(await marked(), false);
    // Picked by its handle: the tools stay where they were.
    await tabs.hover();
    const handle = workspace.locator('.ws-gutter button').last();
    await handle.click();
    await workspace.getByRole('option', {name: 'Duplicar', exact: true}).or(workspace.getByRole('option', {name: /^Duplicar/})).first().waitFor();
    await page.keyboard.press('Escape');
    await page.waitForFunction(() => document.querySelector('.ProseMirror-selectednode'));
    assert.equal(await marked(), true, `${width}: a alça seleciona a base`);
    await above('com a base selecionada');
    await shot(`abas-${width}-${scheme}`);
    // Back to the table, the mark goes away and nothing is lost.
    await table.locator('.ws-table__row .ws-table__cell').nth(1).click();
    await page.keyboard.press('Escape');
    assert.equal(await marked(), false, `${width}: usar a tabela desfaz a seleção`);
    await above('depois de usar a tabela');
    assert.equal(await group.count(), 1);
    assert.deepEqual([errors, elsewhere, failed], [[], [], []]);
    await app.end();
  }
} finally {
  await rm(sandbox, {recursive: true, force: true});
}
console.log('ok tabs of a base');
