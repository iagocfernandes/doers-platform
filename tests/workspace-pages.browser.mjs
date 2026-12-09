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
  const page = await browser.newPage({viewport: {width: 1440, height: 920}});
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  page.setDefaultTimeout(8000);
  const workspace = page.locator('[data-workspace-pages-host]');
  const tree = workspace.getByRole('navigation', {name: 'Hierarquia de páginas'});
  const breadcrumb = workspace.getByRole('navigation', {name: 'Caminho da página'});
  const body = workspace.locator('[data-workspace-page-editor]');
  const title = workspace.getByRole('textbox', {name: 'Título da página'});
  const button = (name, scope = page) => scope.getByRole('button', {name, exact: true});
  const pageLink = name => tree.getByRole('link', {name, exact: true});
  const form = name => workspace.getByRole('dialog', {name, exact: true});
  const childPage = name => body.getByRole('link', {name, exact: true});
  const editor = body.getByRole('textbox', {name: 'Conteúdo da página'});
  const addBlock = body.getByRole('button', {name: 'Adicionar bloco', exact: true});
  const openViewPicker = async () => {
    await addBlock.click();
    await body.getByRole('option', {name: 'Visualização vinculada', exact: true}).click();
  };
  const checkTitle = value => page.waitForFunction(name =>
    document.querySelector('textarea[aria-label="Título da página"]')?.value === name, value);

  await page.goto(url + '/#work');
  await page.locator('#login-email').fill('operator@example.test');
  await page.locator('#login-password').fill('Fixture-Only-123');
  await page.locator('#login-form button[type=submit]').click();
  await button('Páginas', page.locator('.wk-heading')).waitFor();
  await button('Páginas', page.locator('.wk-heading')).click();
  await pageLink('Projetos').click();
  await checkTitle('Projetos');
  await childPage('Lançamento').click();
  await checkTitle('Lançamento');
  await button('Alinhar pauta do lançamento', body).waitFor();
  await childPage('Checklist de publicação').click();
  await checkTitle('Checklist de publicação');
  assert.match(await breadcrumb.innerText(), /Projetos\s+Lançamento\s+Checklist de publicação/);
  const checklistUrl = page.url();
  assert.match(checklistUrl, /#work\/pages\/[\da-f-]{36}$/);

  await page.reload();
  await checkTitle('Checklist de publicação');
  await editor.waitFor();
  assert.equal(await addBlock.evaluate(button => Number(getComputedStyle(button.parentElement).opacity)), 1);
  for (const action of ['Inserir visualização', 'Nova subpágina', 'Inserir e formatar conteúdo']) {
    assert.equal(await button(action, workspace).count(), 0);
  }
  await title.focus();
  await title.press('Enter');
  assert.equal(await editor.evaluate(node => node === document.activeElement), true);
  await editor.fill('Revise as entregas de cada canal.');
  await workspace.getByRole('status').filter({hasText: /^Salvo$/}).waitFor();
  await editor.press('End');
  await editor.press('Enter');
  await editor.pressSequentially('/visualização');
  await body.getByRole('option', {name: 'Visualização vinculada', exact: true}).waitFor();
  await editor.press('Enter');
  const insert = form('Inserir visualização');
  await insert.getByRole('combobox', {name: 'Visualização', exact: true}).selectOption({label: 'Por canal · Quadro'});
  await button('Inserir visualização', insert).click();
  await button('Alinhar pauta do lançamento', body).waitFor();

  await openViewPicker();
  await button('Criar nova', insert).click();
  await insert.getByLabel('Nome', {exact: true}).fill('Tarefas do lançamento');
  await insert.getByRole('combobox', {name: 'Formato', exact: true}).selectOption('list');
  await insert.getByRole('combobox', {name: 'Projeto', exact: true}).selectOption({label: 'Lançamento · teste'});
  await button('Criar e inserir', insert).click();
  await body.getByText('Tarefas do lançamento', {exact: true}).waitFor();
  assert.equal(await body.locator('.task-linked-view').count(), 2);

  await button('Alinhar pauta do lançamento', body).first().click();
  const peek = page.locator('.wk-overlay--peek .wk-dialog');
  await peek.getByRole('textbox', {name: 'Título', exact: true}).fill('Pauta ajustada no painel lateral');
  await peek.getByText('Todas as alterações salvas', {exact: true}).waitFor();
  await button('Fechar', peek).click();
  await page.waitForFunction(() => [...document.querySelectorAll('[data-workspace-page-editor] .task-linked-view')]
    .every(view => view.textContent.includes('Pauta ajustada no painel lateral')));
  await page.reload();
  await checkTitle('Checklist de publicação');
  assert.equal(page.url(), checklistUrl);
  await body.getByText('Revise as entregas de cada canal.', {exact: true}).waitFor();
  await button('Pauta ajustada no painel lateral', body).last().waitFor();

  await button('Lançamento', breadcrumb).click();
  await checkTitle('Lançamento');
  const beforeBlockMenu = await editor.evaluate(surface => surface.editor.getJSON());
  await addBlock.focus();
  await addBlock.press('Enter');
  await body.getByRole('option', {name: 'Página', exact: true}).waitFor();
  await editor.press('Escape');
  assert.equal(await addBlock.evaluate(node => node === document.activeElement), true);
  assert.equal(await addBlock.getAttribute('aria-expanded'), 'false');
  assert.deepEqual(await editor.evaluate(surface => surface.editor.getJSON()), beforeBlockMenu);
  await addBlock.press('Enter');
  await body.getByRole('option', {name: 'Página', exact: true}).waitFor();
  await editor.press('End');
  await editor.press('ArrowUp');
  await editor.press('ArrowUp');
  await editor.press('Enter');
  const create = form('Nova subpágina');
  await create.getByLabel('Título', {exact: true}).fill('Sequência editorial');
  await button('Criar página', create).click();
  const newLink = childPage('Sequência editorial');
  await newLink.waitFor();
  assert.equal(await newLink.count(), 1);
  const pageAddress = new URL(await newLink.getAttribute('href'), page.url());
  assert.match(pageAddress.hash, /^#work\/pages\/[\da-f-]{36}$/);
  assert.deepEqual(Object.fromEntries(pageAddress.searchParams), {
    organization_id: 'a1000000-0000-0000-0000-000000000001',
    agent_id: 'a2000000-0000-0000-0000-000000000001',
    profile_id: 'default',
  });
  assert.equal(await body.locator('[data-workspace-legacy-page-link]').filter({hasText: 'Sequência editorial'}).count(), 0);
  await newLink.focus();
  await newLink.press('Enter');
  await checkTitle('Sequência editorial');
  assert.equal(await workspace.getByRole('heading', {name: 'Sequência editorial', exact: true})
    .evaluate(heading => heading === document.activeElement), true);
  await title.fill('Sequência editorial · revisada');
  await workspace.getByRole('status').filter({hasText: /^Salvo$/}).waitFor();
  assert.match(await breadcrumb.innerText(), /Lançamento/);

  await workspace.getByLabel('Ações da página', {exact: true}).click();
  await button('Mover página', workspace).click();
  const move = form('Mover página');
  await move.getByRole('combobox', {name: 'Mover para', exact: true}).selectOption({label: 'Áreas / Marketing'});
  await button('Mover página', move).click();
  await page.waitForFunction(() =>
    document.querySelector('nav[aria-label="Caminho da página"]')?.textContent.includes('Marketing'));
  await button('Marketing', breadcrumb).click();
  await childPage('Sequência editorial · revisada').waitFor();
  await page.goBack();
  await checkTitle('Sequência editorial · revisada');

  await pageLink('Processos').click();
  await checkTitle('Processos');
  await body.getByText('Todos os processos', {exact: true}).waitFor();
  await button('Publicar material de campanha', body).waitFor();
  await button('Conferir fechamento operacional', body).waitFor();
  await pageLink('Áreas').click();
  await body.getByRole('link', {name: 'Marketing', exact: true}).click();
  await checkTitle('Marketing');
  const marketing = body.locator('.task-linked-view').filter({hasText: 'Todos os processos'});
  await button('Publicar material de campanha', marketing).waitFor();
  assert.equal(await button('Conferir fechamento operacional', marketing).count(), 0);
  await pageLink('Processos').click();
  await checkTitle('Processos');

  await button('Bases de dados', workspace).click();
  const manager = workspace.locator('.workspace-pages__database-area');
  const databaseForm = label => page.getByRole('dialog', {name: label, exact: true});
  await button('Nova base', manager).click();
  await databaseForm('Nova base').getByLabel('Nome', {exact: true}).fill('Manuais internos');
  await button('Criar base', databaseForm('Nova base')).click();
  await manager.getByRole('heading', {name: 'Manuais internos', exact: true}).waitFor();

  await button('Adicionar propriedade', manager).click();
  const column = databaseForm('Adicionar propriedade');
  await column.getByLabel('Nome', {exact: true}).fill('Etapa');
  await column.getByRole('combobox', {name: 'Tipo', exact: true}).selectOption('select');
  await column.getByLabel('Opções (uma por linha)', {exact: true}).fill('Ativo\nRascunho');
  await button('Salvar propriedade', column).click();
  await manager.getByRole('button', {name: 'Editar propriedade Etapa', exact: true}).waitFor();

  for (const [name, stage] of [['Publicação de catálogo', 'Ativo'], ['Conferência de dados', 'Rascunho']]) {
    await button('Novo registro', manager).click();
    const record = databaseForm('Novo registro');
    await record.getByLabel('Título', {exact: true}).fill(name);
    await record.getByRole('combobox', {name: 'Etapa', exact: true}).selectOption({label: stage});
    await button('Criar registro', record).click();
    await button('Abrir ' + name, manager).waitFor();
  }

  await button('Nova visualização', manager).click();
  const settings = databaseForm('Nova visualização');
  await settings.getByLabel('Nome', {exact: true}).fill('Manuais ativos');
  await button('Adicionar filtro', settings).click();
  await settings.getByRole('combobox', {name: 'Propriedade do filtro', exact: true}).selectOption({label: 'Etapa'});
  await settings.getByRole('combobox', {name: 'Valor do filtro', exact: true}).selectOption({label: 'Ativo'});
  await button('Criar visualização', settings).click();
  await manager.locator('[data-workspace-database-view][aria-pressed=true]').getByText('Manuais ativos', {exact: true}).waitFor();
  assert.equal(await button('Abrir Conferência de dados', manager).count(), 0);
  await button('Voltar às páginas', manager).click();

  const insertDatabase = async () => {
    await openViewPicker();
    await insert.getByRole('combobox', {name: 'Base de dados', exact: true}).selectOption({label: 'Manuais internos'});
  };
  await insertDatabase();
  await insert.getByRole('combobox', {name: 'Visualização', exact: true}).selectOption({label: 'Manuais ativos · Tabela'});
  await button('Inserir visualização', insert).click();
  const activeView = body.locator('.task-linked-view').filter({hasText: 'Manuais ativos'});
  await button('Publicação de catálogo', activeView).waitFor();
  assert.equal(await button('Conferência de dados', activeView).count(), 0);

  await page.goto(checklistUrl);
  await checkTitle('Checklist de publicação');
  await insertDatabase();
  await button('Criar nova', insert).click();
  await insert.getByLabel('Nome', {exact: true}).fill('Todos os manuais');
  await insert.getByRole('combobox', {name: 'Formato', exact: true}).selectOption('list');
  await button('Criar e inserir', insert).click();
  const manuals = body.locator('.task-linked-view').filter({hasText: 'Todos os manuais'});
  await button('Conferência de dados', manuals).waitFor();
  await button('Publicação de catálogo', manuals).click();
  await checkTitle('Publicação de catálogo');
  await title.fill('Publicação revisada');
  await workspace.getByRole('status').filter({hasText: /^Salvo$/}).waitFor();
  await page.goBack();
  await checkTitle('Checklist de publicação');
  await button('Publicação revisada', manuals).waitFor();
  await pageLink('Processos').click();
  await checkTitle('Processos');
  await button('Publicação revisada', activeView).waitFor();
  assert.equal(await button('Conferência de dados', activeView).count(), 0);

  await page.setViewportSize({width: 390, height: 844});
  await page.goto(checklistUrl);
  await checkTitle('Checklist de publicação');
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  assert.deepEqual(errors, []);
  console.log('PASS: hierarchy, custom databases, typed columns, filtered views, edits across linked pages, reload and mobile.');
} finally {
  await browser?.close();
  child.kill();
}
