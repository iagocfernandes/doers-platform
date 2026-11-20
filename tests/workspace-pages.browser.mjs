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
  const form = name => workspace.getByRole('dialog', {name, exact: true});
  const childPage = name => button(name, workspace.locator('.workspace-pages__subpages'));
  const checkTitle = value => page.waitForFunction(name =>
    document.querySelector('textarea[aria-label="Título da página"]')?.value === name, value);

  await page.goto(url + '/#work');
  await page.locator('#login-email').fill('operator@example.test');
  await page.locator('#login-password').fill('Fixture-Only-123');
  await page.locator('#login-form button[type=submit]').click();
  await button('Páginas', page.locator('.wk-heading')).waitFor();
  await button('Páginas', page.locator('.wk-heading')).click();
  await button('Projetos', tree).click();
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
  await body.locator('.tiptap').fill('Revise as entregas de cada canal.');
  await workspace.getByRole('status').filter({hasText: /^Salvo$/}).waitFor();

  await button('Inserir visualização', workspace).click();
  const insert = form('Inserir visualização');
  await insert.getByRole('combobox', {name: 'Visualização', exact: true}).selectOption({label: 'Por canal · Quadro'});
  await button('Inserir visualização', insert).click();
  await button('Alinhar pauta do lançamento', body).waitFor();

  await button('Inserir visualização', workspace).click();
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
  await button('Nova subpágina', workspace).click();
  const create = form('Nova subpágina');
  await create.getByLabel('Título', {exact: true}).fill('Sequência editorial');
  await button('Criar página', create).click();
  await checkTitle('Sequência editorial');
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

  await page.setViewportSize({width: 390, height: 844});
  await page.goto(checklistUrl);
  await checkTitle('Checklist de publicação');
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  assert.deepEqual(errors, []);
  console.log('PASS: nested pages, shared views, live linked rows, move, reload, history and mobile.');
} finally {
  await browser?.close();
  child.kill();
}
