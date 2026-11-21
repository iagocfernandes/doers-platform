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
const child = spawn(process.env.DOERS_TEST_PYTHON || 'python3', [
  'scripts/serve-ui-fixture.py', '--work-preview', '--port', String(port),
], {stdio: ['ignore', 'ignore', 'pipe']});
let startup = '';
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
  page.setDefaultTimeout(8000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));

  const workspace = page.locator('[data-workspace-pages-host]');
  const body = workspace.locator('[data-workspace-page-editor]');
  const editor = body.locator('.tiptap');
  const block = body.locator('section.task-linked-view');
  const breadcrumb = workspace.getByRole('navigation', {name: 'Caminho da página'});
  const manager = workspace.locator('.workspace-pages__database-area');
  const button = (name, scope = page) => scope.getByRole('button', {name, exact: typeof name === 'string'});
  const dialog = name => page.getByRole('dialog', {name, exact: typeof name === 'string'});
  const combo = (scope, name) => scope.getByRole('combobox', {name, exact: true});
  const menu = body.getByRole('listbox', {name: 'Tipos de bloco'});
  const checkTitle = value => page.waitForFunction(name =>
    document.querySelector('textarea[aria-label="Título da página"]')?.value === name, value);
  const openPage = async (path, title) => {
    await page.goto(path);
    await checkTitle(title);
    await editor.waitFor();
  };
  const typeSlash = async command => {
    await editor.click();
    await editor.press('Control+End');
    await editor.pressSequentially(command);
  };
  const createPage = async title => {
    await button('Nova página', workspace).click();
    const form = dialog('Nova página');
    await form.getByLabel('Título', {exact: true}).fill(title);
    await button('Criar página', form).click();
    await checkTitle(title);
    await editor.waitFor();
    return page.url();
  };

  await page.goto(url + '/#work/pages');
  await page.locator('#login-email').fill('operator@example.test');
  await page.locator('#login-password').fill('Fixture-Only-123');
  await page.locator('#login-form button[type=submit]').click();
  await workspace.waitFor();
  const projectsUrl = await createPage('Projetos');
  const areasUrl = await createPage('Áreas');
  assert.notEqual(projectsUrl, areasUrl);

  const before = 'Páginas desta área';
  const after = 'Informações da equipe';
  await editor.fill(before);
  await editor.press('End');
  await editor.press('Enter');
  await editor.press('Enter');
  await page.keyboard.insertText(after);
  await editor.locator('p').nth(1).click();
  await page.keyboard.type('/página');
  await menu.getByRole('option', {name: /^(Subpágina|Página)$/}).click();
  const childForm = dialog(/subpágina|nova página/i);
  await childForm.getByLabel('Título', {exact: true}).fill('Marketing');
  await button('Criar página', childForm).click();
  await childForm.waitFor({state: 'hidden'});
  assert.equal(page.url(), areasUrl);
  const marketingLink = editor.getByRole('link', {name: 'Marketing', exact: true});
  await marketingLink.waitFor();
  await workspace.getByRole('status').filter({hasText: /^Salvo$/}).waitFor();
  await page.reload();
  await checkTitle('Áreas');
  await marketingLink.waitFor();
  const blockOrder = await editor.locator(':scope > *').allTextContents();
  const childPosition = blockOrder.indexOf('Marketing');
  assert(blockOrder.indexOf(before) >= 0 && blockOrder.indexOf(before) < childPosition
    && childPosition < blockOrder.indexOf(after), JSON.stringify(blockOrder));
  await marketingLink.click();
  await checkTitle('Marketing');
  assert.match(await breadcrumb.innerText(), /Áreas\s+Marketing/);
  const marketingUrl = page.url();
  assert.notEqual(marketingUrl, areasUrl);

  await button('Bases de dados', workspace).click();
  await button('Nova base', manager).click();
  const databaseForm = dialog('Nova base');
  await databaseForm.getByLabel('Nome', {exact: true}).fill('Processos');
  const createdDatabase = page.waitForResponse(response => response.ok() && response.request().method() === 'POST' &&
    new URL(response.url()).pathname.endsWith('/workspace-databases'));
  await button('Criar base', databaseForm).click();
  const {item: {id: databaseId}} = await (await createdDatabase).json();
  await manager.getByRole('heading', {name: 'Processos', exact: true}).waitFor();
  await button('Adicionar propriedade', manager).click();
  const column = dialog('Adicionar propriedade');
  await column.getByLabel('Nome', {exact: true}).fill('Etapa');
  await combo(column, 'Tipo').selectOption('select');
  await column.getByLabel('Opções (uma por linha)', {exact: true}).fill('Ativo\nRascunho');
  await button('Salvar propriedade', column).click();
  await button('Editar propriedade Etapa', manager).waitFor();

  const active = 'Publicação de catálogo';
  const draft = 'Conferência de dados';
  for (const [title, stage] of [[active, 'Ativo'], [draft, 'Rascunho']]) {
    await button('Novo registro', manager).click();
    const form = dialog('Novo registro');
    await form.getByLabel('Título', {exact: true}).fill(title);
    await combo(form, 'Etapa').selectOption({label: stage});
    await button('Criar registro', form).click();
    await button(title, manager).waitFor();
  }
  await button('Nova visualização', manager).click();
  const viewForm = dialog('Nova visualização');
  const viewName = 'Fluxo de processos';
  await viewForm.getByLabel('Nome', {exact: true}).fill(viewName);
  await button('Criar visualização', viewForm).click();
  await manager.locator('[data-workspace-database-view][aria-pressed=true]').getByText(viewName, {exact: true}).waitFor();
  await button('Voltar às páginas', manager).click();

  const linkView = async () => {
    await typeSlash('/visualização');
    await menu.getByRole('option', {name: /^Visualização vinculada/}).click();
    const insert = dialog('Inserir visualização');
    await combo(insert, 'Base de dados').selectOption(databaseId);
    await combo(insert, 'Visualização').selectOption({label: viewName + ' · Tabela'});
    await button('Inserir visualização', insert).click();
    await block.getByText(viewName, {exact: true}).waitFor();
    await button(active, block).waitFor();
    await button(draft, block).waitFor();
  };
  const setOptions = async (filter, direction) => {
    await button('Opções da visualização', block).click();
    const options = dialog(/Opções da visualização|Configurar visualização/);
    await button('Adicionar filtro', options).click();
    await combo(options, 'Propriedade do filtro').selectOption({label: 'Etapa'});
    await combo(options, 'Valor do filtro').selectOption({label: filter});
    await button('Adicionar ordenação', options).click();
    await combo(options, 'Propriedade da ordenação').selectOption({label: 'Título'});
    await combo(options, 'Direção').selectOption(direction);
    await button('Salvar visualização', options).click();
    await options.waitFor({state: 'hidden'});
  };

  await linkView();
  const sharedViewId = await block.getAttribute('data-linked-work-view');
  assert(sharedViewId);
  await setOptions('Ativo', 'asc');
  await button(active, block).waitFor();
  await button(draft, block).waitFor({state: 'hidden'});
  await openPage(projectsUrl, 'Projetos');
  await linkView();
  assert.equal(await block.getAttribute('data-linked-work-view'), sharedViewId);
  await setOptions('Rascunho', 'desc');
  await button(draft, block).waitFor();
  await button(active, block).waitFor({state: 'hidden'});

  await page.reload();
  await checkTitle('Projetos');
  await button(draft, block).waitFor();
  assert.equal(await button(active, block).count(), 0);
  await openPage(marketingUrl, 'Marketing');
  await button(active, block).waitFor();
  assert.equal(await button(draft, block).count(), 0);

  await button(active, block).click();
  await checkTitle(active);
  const content = 'Documentação para publicar o catálogo em todos os canais.';
  await editor.fill(content);
  await combo(workspace, 'Etapa').selectOption({label: 'Rascunho'});
  await workspace.getByRole('status').filter({hasText: /^Salvo$/}).waitFor();
  await openPage(marketingUrl, 'Marketing');
  await button(active, block).waitFor({state: 'hidden'});
  await block.getByText('Nenhum registro nesta visualização.', {exact: true}).waitFor();

  await openPage(projectsUrl, 'Projetos');
  await button(draft, block).waitFor();
  await button(active, block).waitFor();
  assert.deepEqual(await block.locator('tbody button').allTextContents(), [active, draft]);
  await page.reload();
  await checkTitle('Projetos');
  await button(active, block).click();
  await checkTitle(active);
  await editor.getByText(content, {exact: true}).waitFor();
  assert.equal(await combo(workspace, 'Etapa').locator('option:checked').innerText(), 'Rascunho');
  await button('Nova subpágina', workspace).click();
  await childForm.getByLabel('Título', {exact: true}).fill('Checklist do processo');
  await button('Criar página', childForm).click();
  await childForm.waitFor({state: 'hidden'});
  await workspace.getByRole('status').filter({hasText: /^Salvo$/}).waitFor();
  await editor.getByRole('link', {name: 'Checklist do processo', exact: true}).click();
  await checkTitle('Checklist do processo');
  await page.reload();
  await checkTitle('Checklist do processo');
  await button(active, breadcrumb).waitFor();
  assert.match(await breadcrumb.innerText(), /Processos\s+Publicação de catálogo\s+Checklist do processo/);
  assert.deepEqual(errors, []);
  console.log('PASS: inline subpage, linked source, independent persisted settings, and shared record document edits.');
} finally {
  await browser?.close();
  child.kill();
}
