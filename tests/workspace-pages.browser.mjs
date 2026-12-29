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
  const childPage = name => body.getByRole('link', {name, exact: true});
  const editor = body.getByRole('textbox', {name: 'Conteúdo da página'});
  const addBlock = body.getByRole('button', {name: 'Adicionar bloco', exact: true});
  const openViewPicker = async () => {
    // The controls show up beside the line under the mouse.
    await editor.locator(':scope > p').last().hover();
    await workspace.locator('.ws-gutter.is-visible').waitFor();
    await addBlock.click();
    await workspace.getByRole('option', {name: 'Visualização vinculada', exact: true}).click();
  };
  const checkTitle = value => page.waitForFunction(name =>
    document.querySelector('textarea[aria-label="Título da página"]')?.value === name, value);

  await page.goto(url + '/#work');
  await page.locator('#login-email').fill('operator@example.test');
  await page.locator('#login-password').fill('Fixture-Only-123');
  await page.locator('#login-form button[type=submit]').click();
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
  await editor.waitFor();
  await page.waitForFunction(button => getComputedStyle(button.parentElement).opacity === '1', await addBlock.elementHandle());
  for (const action of ['Inserir visualização', 'Nova subpágina', 'Inserir e formatar conteúdo']) {
    assert.equal(await button(action, workspace).count(), 0);
  }
  await title.focus();
  await title.press('Enter');
  assert.equal(await editor.evaluate(node => node === document.activeElement), true);
  await editor.fill('Revise as entregas de cada canal.');
  await workspace.getByRole('status').filter({hasText: /^Editado agora$/}).waitFor();
  await editor.press('End');
  await editor.press('Enter');
  await editor.pressSequentially('/visualização');
  await workspace.getByRole('option', {name: 'Visualização vinculada', exact: true}).waitFor();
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
  await workspace.getByRole('option', {name: 'Página', exact: true}).waitFor();
  await page.keyboard.press('Escape');
  assert.equal(await addBlock.evaluate(node => node === document.activeElement), true);
  assert.equal(await addBlock.getAttribute('aria-expanded'), 'false');
  assert.deepEqual(await editor.evaluate(surface => surface.editor.getJSON()), beforeBlockMenu);
  await addBlock.press('Enter');
  await workspace.getByRole('option', {name: 'Página', exact: true}).waitFor();
  await page.keyboard.type('página');
  await page.keyboard.press('Enter');
  // The new page opens with its name ready to be written, and the link stays where it was asked for.
  await checkTitle('Nova página');
  await page.waitForFunction(() => document.activeElement?.matches('textarea[aria-label="Título da página"]'));
  await page.keyboard.type('Sequência editorial');
  await workspace.getByRole('status').filter({hasText: /^Editado agora$/}).waitFor();
  await button('Lançamento', breadcrumb).click();
  await checkTitle('Lançamento');
  const newLink = childPage('Sequência editorial');
  await newLink.waitFor();
  assert.equal(await newLink.count(), 1);
  assert.match(await newLink.getAttribute('href'), /^#work\/pages\/[\da-f-]{36}$/);
  assert.equal(await body.locator('[data-workspace-legacy-page-link]').filter({hasText: 'Sequência editorial'}).count(), 0);
  await newLink.focus();
  await newLink.press('Enter');
  await checkTitle('Sequência editorial');
  assert.equal(await workspace.getByRole('heading', {name: 'Sequência editorial', exact: true})
    .evaluate(heading => heading === document.activeElement), true);
  await title.fill('Sequência editorial · revisada');
  await workspace.getByRole('status').filter({hasText: /^Editado agora$/}).waitFor();
  assert.match(await breadcrumb.innerText(), /Lançamento/);

  await workspace.getByLabel('Ações da página', {exact: true}).click();
  const actions = form('Ações de Sequência editorial · revisada');
  await actions.getByRole('option', {name: 'Mover para', exact: true}).click();
  await form('Mover Sequência editorial · revisada').getByRole('option', {name: 'Marketing Áreas'}).click();
  await page.waitForFunction(() =>
    document.querySelector('nav[aria-label="Caminho da página"]')?.textContent.includes('Marketing'));
  await button('Marketing', breadcrumb).click();
  await childPage('Sequência editorial · revisada').waitFor();
  await page.goBack();
  await checkTitle('Sequência editorial · revisada');

  await button('Processos', tree).click();
  await checkTitle('Processos');
  await body.getByText('Todos os processos', {exact: true}).waitFor();
  await body.getByText('Publicar material de campanha', {exact: true}).waitFor();
  await body.getByText('Conferir fechamento operacional', {exact: true}).waitFor();
  await button('Áreas', tree).click();
  await body.getByRole('link', {name: 'Marketing', exact: true}).click();
  await checkTitle('Marketing');
  const marketing = body.locator('.task-linked-view').filter({hasText: 'Todos os processos'});
  await marketing.getByText('Publicar material de campanha', {exact: true}).waitFor();
  assert.equal(await marketing.getByText('Conferir fechamento operacional', {exact: true}).count(), 0);
  await button('Processos', tree).click();
  await checkTitle('Processos');

  await page.setViewportSize({width: 390, height: 844});
  await page.goto(checklistUrl);
  await checkTitle('Checklist de publicação');
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  assert.deepEqual(errors, []);
  console.log('PASS: hierarchy, linked views, edits of a task across pages, new page from the text, moving, reload and mobile.');
} finally {
  await browser?.close();
  child.kill();
}
