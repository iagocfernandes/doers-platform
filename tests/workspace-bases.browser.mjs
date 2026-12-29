/** The bases: values change in their own cell, records open beside, cards move between columns, and filters, order and widths stay. */
import assert from 'node:assert/strict';
import {openWork} from './support/work-browser.mjs';

const w = await openWork();
const {page, workspace, sidebar, tree, button, titled, shot} = w;
const base = workspace.locator('.ws-screen');
const row = name => base.locator('.ws-table__row').filter({has: page.locator('.ws-table__title', {hasText: name})});
const cell = (name, index) => row(name).locator('.ws-table__cell').nth(index);
const names = (scope = base) => scope.locator('.ws-table__title').allInnerTexts();
const option = name => workspace.locator('.ws-menu').getByRole('option', {name, exact: true}).or(workspace.locator('.ws-menu').getByRole('menuitem', {name, exact: true}));
const kept = () => page.waitForLoadState('networkidle');
const until = (check, message) => page.waitForFunction(check, undefined, {timeout: 5000}).catch(() => assert.fail(message));
/** The cell has the focus, also when an answer has just drawn the table again. */
const held = locator => locator.and(page.locator(':focus')).waitFor();
const first = 'Conferir fechamento operacional', second = 'Publicar material de campanha';
try {
  await titled('Início da equipe');
  await sidebar.getByRole('navigation', {name: 'Lista de bases'}).getByRole('button', {name: 'Processos', exact: true}).click();
  await row(second).waitFor();
  assert.deepEqual(await names(), [first, second]);
  assert.equal(await base.getByRole('textbox', {name: 'Nome da base'}).inputValue(), 'Processos');
  assert.equal(w.writes.length, 0, 'abrir uma base não grava nada');
  await shot('base');

  // Writing in the cell: Enter keeps, Escape gives up, Tab keeps and goes on, and typing starts at once.
  await cell(first, 3).click();
  await page.locator('.ws-write').fill('Bruna · teste');
  await page.keyboard.press('Enter');
  await cell(first, 3).getByText('Bruna · teste').waitFor();
  await held(cell(first, 3));
  await page.keyboard.type('Outra');
  assert.equal(await page.locator('.ws-write').inputValue(), 'O' + 'utra');
  await page.keyboard.press('Escape');
  assert.equal(await cell(first, 3).innerText(), 'Bruna · teste');
  await page.keyboard.press('Enter');
  await page.keyboard.press('Tab');
  await held(cell(first, 4));
  await page.keyboard.press('ArrowDown');
  await held(cell(second, 4));

  // A date by the calendar, and typed.
  await page.keyboard.press('Enter');
  const date = workspace.getByRole('textbox', {name: 'Próxima revisão de ' + second});
  await date.fill('09/03/2027');
  await page.getByRole('button', {name: 'terça-feira, 9 de março de 2027'}).waitFor();
  await shot('base-data');
  await page.keyboard.press('Enter');
  await cell(second, 4).getByText('09/03/2027').waitFor();
  await cell(second, 4).click();
  await page.getByRole('button', {name: 'quarta-feira, 10 de março de 2027'}).click();
  await cell(second, 4).getByText('10/03/2027').waitFor();

  // An option that did not exist is created from the cell.
  await cell(first, 1).click();
  await workspace.locator('.ws-menu input').fill('Financeiro');
  await option('Criar “Financeiro”').click();
  await cell(first, 1).getByText('Financeiro').waitFor();
  await cell(first, 5).click();
  await cell(first, 5).getByRole('img', {name: 'Sim'}).waitFor();
  await kept();
  await page.reload();
  await row(first).waitFor();
  assert.deepEqual((await row(first).locator('.ws-table__cell').allInnerTexts()).map(text => text.trim()).slice(1, 4), ['Financeiro', 'Em revisão', 'Bruna · teste']);
  assert(await cell(first, 5).getByRole('img', {name: 'Sim'}).isVisible());

  // The width of a column, with the mouse and with the arrows, stays in the view.
  const edge = base.getByRole('separator', {name: 'Largura de Área'}), box = await edge.boundingBox();
  await page.mouse.move(box.x + 4, box.y + 10);
  await page.mouse.down();
  await page.mouse.move(box.x + 64, box.y + 10, {steps: 4});
  await page.mouse.up();
  assert.equal(await edge.getAttribute('aria-valuenow'), '260');
  await base.getByRole('separator', {name: 'Largura de Área'}).focus();
  await page.keyboard.press('ArrowRight');
  await page.waitForTimeout(700);
  await kept();
  await page.reload();
  await row(first).waitFor();
  assert.equal(await base.getByRole('separator', {name: 'Largura de Área'}).getAttribute('aria-valuenow'), '270');

  // The record opens beside, whole, and what changes there shows in the table.
  await row(first).hover();
  await base.getByRole('button', {name: 'Abrir ' + first}).click();
  const beside = page.getByRole('complementary', {name: 'Registro aberto ao lado'});
  const name = beside.getByRole('textbox', {name: 'Título da página'});
  await name.waitFor();
  await shot('base-ao-lado');
  assert(await w.place().then(hash => hash.startsWith('#work/databases/')), 'o endereço continua o da base');
  await beside.getByRole('button', {name: /^Estado:/}).click();
  await beside.locator('.ws-menu').getByRole('option', {name: 'Ativo', exact: true}).click();
  await cell(first, 2).getByText('Ativo').waitFor();
  await name.fill('Conferir caixa');
  await cell('Conferir caixa', 0).click({position: {x: 60, y: 18}});
  await page.locator('.ws-write').fill('Conferir fechamento');
  await page.keyboard.press('Enter');
  await until(() => document.querySelector('.workspace-peek textarea')?.value === 'Conferir fechamento', 'o que muda na tabela aparece ao lado');
  await beside.getByRole('button', {name: 'Fechar', exact: true}).click();
  await beside.waitFor({state: 'hidden'});

  // A new record is named where it is.
  await base.getByRole('button', {name: 'Nova página', exact: true}).click();
  await page.locator('.ws-write').waitFor();
  await page.locator('.ws-write').fill('Arquivar contratos');
  await page.keyboard.press('Enter');
  await row('Arquivar contratos').waitFor();
  await kept();

  // A board: the card goes to another column, and stays where it was let go.
  await button('Nova visualização', base).click();
  await option('Quadro').click();
  await base.locator('.ws-board').waitFor();
  await workspace.locator('.ws-screen__tabs [aria-pressed=true]').filter({hasText: 'Quadro'}).waitFor();
  await button('Opções da visualização', base).click();
  const panel = workspace.getByRole('dialog', {name: 'Opções da visualização'});
  await panel.getByLabel('Agrupar por').selectOption({label: 'Estado'});
  await page.keyboard.press('Escape');
  const lane = title => base.getByRole('region', {name: title, exact: true}), card = title => base.locator('.ws-card').filter({hasText: title});
  await lane('Rascunho').waitFor();
  await kept();
  await w.drag(card('Arquivar contratos'), lane('Rascunho'));
  await lane('Rascunho').locator('.ws-card').filter({hasText: 'Arquivar contratos'}).waitFor();
  await w.drag(card(second), card('Conferir fechamento'), {part: .1});
  const cards = title => lane(title).locator('.ws-card__title').allInnerTexts();
  assert.deepEqual(await cards('Ativo'), [second, 'Conferir fechamento']);
  await kept();
  await shot('base-quadro');
  await page.reload();
  await base.locator('.ws-screen__tabs button').filter({hasText: 'Quadro'}).click();
  await lane('Rascunho').locator('.ws-card').waitFor();
  assert.deepEqual([await cards('Ativo'), await cards('Rascunho')], [[second, 'Conferir fechamento'], ['Arquivar contratos']]);
  await lane('Em revisão').hover();
  await button('Nova página em Em revisão', base).click();
  await beside.getByRole('button', {name: 'Estado: Em revisão'}).waitFor();
  await page.keyboard.type('Rever contratos');
  await lane('Em revisão').locator('.ws-card').filter({hasText: 'Rever contratos'}).waitFor();
  await beside.getByRole('button', {name: 'Fechar', exact: true}).click();

  // Filters and order apply as they are chosen, and stay.
  await button('Filtros', base).click();
  const rules = workspace.getByRole('dialog', {name: 'Filtros'});
  await rules.getByRole('button', {name: 'Adicionar filtro'}).click();
  await rules.getByLabel('Propriedade do filtro').selectOption({label: 'Nome'});
  await rules.getByLabel('Valor do filtro').fill('contratos');
  await until(() => document.querySelectorAll('.ws-screen .ws-card').length === 2, 'o filtro vale na hora');
  await shot('base-filtro');
  await page.keyboard.press('Escape');
  await button('Ordem', base).click();
  await workspace.getByRole('dialog', {name: 'Ordem'}).getByRole('button', {name: 'Adicionar ordem'}).click();
  await page.keyboard.press('Escape');
  await button('Opções da visualização', base).click();
  await panel.getByRole('radio', {name: 'Tabela'}).click();
  await base.locator('.ws-table').waitFor();
  await page.keyboard.press('Escape');
  await kept();
  assert.deepEqual(await names(), ['Arquivar contratos', 'Rever contratos']);

  // To the trash and back, a record and then the view.
  await row('Rever contratos').hover();
  await button('Ações de Rever contratos', base).click();
  await option('Mover para a lixeira').click();
  await until(() => document.querySelectorAll('.ws-screen .ws-table__title').length === 1, 'o registro sai da lista');
  await workspace.locator('.workspace-pages__toast').getByRole('button', {name: 'Desfazer'}).click();
  await row('Rever contratos').waitFor();
  await base.locator('.ws-screen__tabs [aria-pressed=true]').click();
  await option('Mover para a lixeira').click();
  await until(() => ![...document.querySelectorAll('.ws-screen__tabs button')].some(node => node.innerText.trim() === 'Quadro'), 'a visão sai das abas');

  // A new property, and one that changes its name.
  await base.locator('.ws-screen__tabs button').filter({hasText: 'Todos os processos'}).click();
  await base.locator('.ws-table__head.is-add button').click();
  const form = workspace.getByRole('dialog', {name: 'Nova propriedade'});
  await form.getByLabel('Nome').fill('Valor');
  await form.getByLabel('Tipo').selectOption('number');
  await form.getByRole('button', {name: 'Salvar'}).click();
  await base.getByRole('columnheader', {name: 'Valor'}).waitFor();
  await cell(second, 6).click();
  await page.locator('.ws-write').fill('abc');
  await page.keyboard.press('Enter');
  await page.getByText('Escreva só o número.').waitFor();
  await page.locator('.ws-write').fill('1.250,5');
  await page.keyboard.press('Enter');
  await cell(second, 6).getByText('1.250,5').waitFor();
  await kept();

  // The same records in the text of a page: they change there, and the settings are only of that page.
  await tree.getByRole('button', {name: 'Projetos', exact: true}).click();
  await titled('Projetos');
  const linked = workspace.locator('.task-linked-view');
  await linked.locator('.ws-table').waitFor();
  assert.deepEqual(await names(linked), [], 'nenhum registro de Operações restou');
  await button('Filtros', linked).click();
  await rules.getByRole('button', {name: 'Remover todos'}).click();
  await until(() => document.querySelectorAll('.task-linked-view .ws-table__title').length === 4, 'sem filtro aparecem todos');
  await page.keyboard.press('Escape');
  await linked.locator('.ws-table__row').filter({hasText: 'Arquivar contratos'}).locator('.ws-table__cell').nth(3).click();
  await page.locator('.ws-write').fill('Dora · teste');
  await page.keyboard.press('Enter');
  await linked.getByText('Dora · teste').waitFor();
  await w.saved();
  await shot('base-na-pagina');
  await page.reload();
  await linked.getByText('Dora · teste').waitFor();
  assert.equal((await names(linked)).length, 4);

  // A base of its own.
  await sidebar.locator('[data-workspace-section="Bases"]').hover();
  await button('Nova base', sidebar).click();
  await base.getByRole('textbox', {name: 'Nome da base'}).waitFor();
  await until(() => document.activeElement?.getAttribute('aria-label') === 'Nome da base', 'o nome espera ser escrito');
  await page.keyboard.type('Contatos');
  await page.keyboard.press('Enter');
  await sidebar.getByRole('button', {name: 'Contatos', exact: true}).first().waitFor();
  await kept();
  assert.deepEqual([w.errors, w.failed, w.elsewhere], [[], [], []]);
  console.log('ok bases');
} catch (error) {
  await shot('failed-bases');
  console.error(w.errors, w.failed);
  throw error;
} finally {
  await w.end();
}
