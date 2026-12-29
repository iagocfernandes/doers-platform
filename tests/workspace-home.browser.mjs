/** Work opens the home of the company, with the navigation beside it: favourites, recents, order, trash, copies, search and who sees each page. */
import assert from 'node:assert/strict';
import {openWork} from './support/work-browser.mjs';

const w = await openWork();
const {page, workspace, sidebar, tree, button, titled, place, shot} = w;
const rows = async name => (await workspace.locator('section', {has: page.locator(`[data-workspace-section="${name}"]`)}).locator('.workspace-pages__tree-link').allInnerTexts()).map(text => text.trim());
const option = name => workspace.locator('.ws-menu').getByRole('option', {name, exact: true});
const notice = text => workspace.locator('.workspace-pages__toast.is-visible').filter({hasText: text}).waitFor();
const menuOf = async name => {
  await tree.getByRole('button', {name, exact: true}).first().hover();
  await button('Ações de ' + name, tree).first().click();
};
try {
  await titled('Início da equipe');
  assert.equal(await place(), '#work');
  assert.equal(await page.getByRole('button', {name: 'Páginas', exact: true}).count(), 0);
  assert.deepEqual(await rows('Empresa'), ['Início da equipe', 'Projetos', 'Áreas', 'Processos']);
  assert.deepEqual(await rows('Bases'), ['Processos']);
  assert.equal(w.writes.length, 0, 'abrir a home não grava nada');
  await shot('home');

  // The tasks are a place of the same navigation, and the browser's own way back works.
  await button('Tarefas', sidebar).click();
  await page.getByRole('heading', {name: 'Tarefas', exact: true}).waitFor();
  assert.equal(await place(), '#work/tasks');
  assert(await sidebar.isVisible());
  await button('Recolher navegação', sidebar).click();
  await page.locator('.wk-strip').getByRole('button', {name: 'Abrir navegação'}).click();
  await button('Recolher navegação', sidebar).waitFor();
  await page.goBack();
  await titled('Início da equipe');
  assert.equal(await place(), '#work');

  // Closed stays closed after coming back.
  await button('Recolher navegação', sidebar).click();
  assert(await button('Abrir navegação').isVisible());
  await page.reload();
  await titled('Início da equipe');
  assert(await button('Abrir navegação').isVisible());
  await page.keyboard.press('ControlOrMeta+\\');
  await button('Recolher navegação', sidebar).waitFor();
  await page.waitForTimeout(260);

  // Favourites, by the star at the top and by the menu of a line.
  await tree.getByRole('button', {name: 'Áreas', exact: true}).click();
  await titled('Áreas');
  await button('Adicionar aos favoritos').click();
  await button('Remover dos favoritos').waitFor();
  await menuOf('Projetos');
  await option('Adicionar aos favoritos').click();
  await page.waitForFunction(() => document.querySelectorAll('[data-workspace-favorite]').length === 2);
  assert.deepEqual(await rows('Favoritos'), ['Áreas', 'Projetos']);
  const favorite = name => workspace.locator('[data-workspace-favorite]').filter({hasText: name});
  await w.drag(favorite('Projetos'), favorite('Áreas'), {part: .1});
  await page.waitForFunction(() => document.querySelector('[data-workspace-favorite]').innerText.trim() === 'Projetos');
  await button('Recentes', sidebar).click();
  assert.deepEqual(await rows('Recentes'), ['Áreas']);

  // Free order and moving inside, with the way back.
  await w.drag(tree.getByRole('button', {name: 'Processos', exact: true}), tree.getByRole('button', {name: 'Projetos', exact: true}), {part: .1});
  await page.waitForFunction(() => [...document.querySelectorAll('nav[aria-label="Hierarquia de páginas"] [data-workspace-page]')].map(node => node.innerText.trim())[1] === 'Processos');
  await w.drag(tree.getByRole('button', {name: 'Processos', exact: true}), tree.getByRole('button', {name: 'Áreas', exact: true}));
  await notice('Movida para Áreas');
  await button('Desfazer').click();
  await notice('De volta ao lugar');
  assert.deepEqual((await rows('Empresa')).filter(name => name !== 'Marketing'), ['Início da equipe', 'Processos', 'Projetos', 'Áreas']);
  await page.reload();
  await titled('Áreas');
  assert.deepEqual((await rows('Empresa')).filter(name => name !== 'Marketing'), ['Início da equipe', 'Processos', 'Projetos', 'Áreas'], 'a ordem fica guardada');
  assert.deepEqual(await rows('Favoritos'), ['Projetos', 'Áreas']);

  // The trash takes what is inside and gives it back.
  await tree.getByRole('button', {name: 'Projetos', exact: true}).click();
  await titled('Projetos');
  await button('Ações da página').click();
  await option('Mover para a lixeira').click();
  await notice('Projetos foi para a lixeira');
  await titled('Início da equipe');
  assert(!(await rows('Empresa')).includes('Projetos'));
  assert.deepEqual(await rows('Favoritos'), ['Áreas']);
  await button('Lixeira', sidebar).click();
  const trash = workspace.getByRole('dialog', {name: 'Lixeira'});
  await trash.getByText('com 2 páginas dentro').waitFor();
  await shot('trash');
  await button('Restaurar Projetos', trash).click();
  await notice('Projetos voltou');
  await trash.getByText('A lixeira está vazia').waitFor();
  await page.keyboard.press('Escape');
  await page.waitForFunction(() => [...document.querySelectorAll('[data-workspace-page]')].some(node => node.innerText.trim() === 'Projetos'));
  assert.deepEqual(await rows('Favoritos'), ['Projetos', 'Áreas'], 'volta também para os favoritos');
  await menuOf('Início da equipe');
  assert.equal(await option('Mover para a lixeira').count(), 0, 'a home não vai para a lixeira');
  await page.keyboard.press('Escape');

  // A copy opens beside the original.
  await menuOf('Áreas');
  await option('Duplicar').click();
  await titled('Cópia de Áreas');
  assert.deepEqual((await rows('Empresa')).slice(-2), ['Áreas', 'Cópia de Áreas']);

  // The search reads what is written, not only the titles.
  await page.keyboard.press('ControlOrMeta+k');
  const search = workspace.getByRole('dialog', {name: 'Buscar no Work'});
  await search.getByRole('combobox').fill('materiais de cada');
  await search.getByRole('option', {name: /^Áreas.*materiais de cada/}).locator('b').first().waitFor();
  await shot('search');
  await search.getByRole('combobox').fill('Alinhar pauta');
  await search.getByRole('option', {name: /^Alinhar pauta/}).waitFor();
  await search.getByRole('combobox').fill('marketing');
  await page.keyboard.press('Enter');
  await titled('Marketing');

  // Who sees a page, with what changes said before it happens.
  await tree.getByRole('button', {name: 'Processos', exact: true}).click();
  await titled('Processos');
  await button('Compartilhar').click();
  const share = workspace.getByRole('dialog', {name: 'Compartilhar'});
  await share.getByRole('radio', {name: /Só você/}).click();
  await share.getByText(/Marina · teste deixa de ver/).waitFor();
  await shot('share');
  await share.getByRole('button', {name: 'Aplicar'}).click();
  await page.waitForFunction(() => {
    const list = [...document.querySelectorAll('section')].find(node => node.querySelector(':scope > div > [data-workspace-section="Só para você"]'));
    return list?.innerText.includes('Processos');
  });
  await share.getByRole('radio', {name: /Pessoas escolhidas/}).click();
  await share.getByRole('combobox', {name: 'Acesso de Marina · teste'}).selectOption('read');
  await share.getByText(/Marina · teste passa a ver/).waitFor();
  await share.getByRole('button', {name: 'Aplicar'}).click();
  await page.waitForFunction(() => document.querySelector('[data-workspace-section="Compartilhadas"]'));
  await page.keyboard.press('Escape');

  // A page only for me, and a new page inside another.
  await sidebar.locator('[data-workspace-section="Só para você"]').hover();
  await button('Nova página em Só para você', sidebar).click();
  await titled('Nova página');
  await page.keyboard.type('Rascunho meu');
  await w.saved();
  assert.deepEqual(await rows('Só para você'), ['Rascunho meu']);

  // A second home, for a company that chooses another page.
  await menuOf('Projetos');
  await option('Usar como página inicial').click();
  await notice('Projetos agora abre primeiro no Work');
  await sidebar.locator('.workspace-pages__home').click();
  await titled('Projetos');
  assert.equal(await place(), '#work');

  // Inside a page shared with some people: closed to me, and then again to everyone of the page above.
  await tree.getByRole('button', {name: 'Processos', exact: true}).hover();
  await button('Nova página dentro de Processos', sidebar).click();
  await titled('Nova página');
  await page.keyboard.type('Detalhe');
  await w.saved();
  await button('Compartilhar').click();
  const chosen = name => share.getByRole('radio', {name}).and(page.locator('[aria-checked="true"]')).waitFor();
  await chosen(/Todos da página acima/);
  await share.getByRole('radio', {name: /Só você/}).click();
  await share.getByRole('button', {name: 'Aplicar'}).click();
  await share.getByRole('button', {name: 'Aplicar'}).waitFor({state: 'detached'});
  await chosen(/Só você/);
  await share.getByRole('radio', {name: /Todos da página acima/}).click();
  await share.getByText(/Marina · teste passa a ver/).waitFor();
  await share.getByRole('button', {name: 'Aplicar'}).click();
  await share.getByRole('button', {name: 'Aplicar'}).waitFor({state: 'detached'});
  await chosen(/Todos da página acima/);
  await page.keyboard.press('Escape');

  assert.deepEqual(w.errors, []);
  assert.deepEqual(w.failed, []);
  assert.deepEqual(w.elsewhere, []);
  console.log('home, navegação, favoritos, ordem, lixeira, cópia, busca e acesso: ok');
} catch (error) {
  await page.screenshot({path: (process.env.DOERS_BROWSER_SHOTS || '/tmp') + '/failed-home.png'}).catch(() => {});
  console.error(w.errors, w.failed);
  throw error;
} finally {
  await w.end();
}
