import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {mkdir} from 'node:fs/promises';
import {join} from 'node:path';

const child = spawn(process.env.DOERS_TEST_PYTHON || 'python3', ['-m', 'tests.serve-work-members-fixture'], {
  stdio: ['ignore', 'pipe', 'inherit'],
});
let browser;
try {
  const [port] = await Promise.race([
    once(child.stdout, 'data'),
    once(child, 'exit').then(([code]) => { throw Error('Fixture stopped with code ' + code); }),
  ]);
  const base = 'http://127.0.0.1:' + String(port).trim();
  const {chromium} = await import(process.env.DOERS_BROWSER_MODULE || 'playwright');
  browser = await chromium.launch({
    headless: true,
    ...(process.env.DOERS_BROWSER_EXECUTABLE && {executablePath: process.env.DOERS_BROWSER_EXECUTABLE}),
  });
  const page = await browser.newPage({viewport: {width: 1440, height: 940}, colorScheme: 'dark'});
  const screenshotDir = process.env.DOERS_WORK_VIEW_SCREENSHOTS;
  if (screenshotDir) await mkdir(screenshotDir, {recursive: true});
  const capture = async name => { if (screenshotDir) await page.screenshot({path: join(screenshotDir, name + '.png')}); };
  const errors = [];
  page.on('pageerror', error => errors.push(error.stack || error.message));
  page.setDefaultTimeout(7000);

  await page.route('**/fixture.html', route => route.fulfill({contentType: 'text/html', body: `
    <!doctype html><html lang="pt-BR" data-color-scheme="dark"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
    <style>body{margin:0;font-family:Arial,sans-serif}</style>
    <link rel="stylesheet" href="/dist/work-ui.css"><link rel="stylesheet" href="/dist/work-board-calendar-appearance.css">
    <link rel="stylesheet" href="/dist/work-page-appearance.css"><link rel="stylesheet" href="/dist/work-date-picker.css">
    <link rel="stylesheet" href="/dist/task-page-editor.css"><main class="app-shell"></main>
    <script type="module">
      import {mountWork} from '/dist/work-ui.js';
      const actorId = '00000000-0000-4000-8000-000000000003';
      window.api = async (path, options = {}) => {
        if (path.includes('/deliveries?')) return {deliveries: [], capabilities: {}};
        if (path.includes('/comments?')) return {comments: []};
        const response = await fetch(path, {...options, headers: {'Content-Type': 'application/json'}, body: options.body && JSON.stringify(options.body)});
        const result = await response.json();
        if (!response.ok) throw Object.assign(Error(result.detail?.message || 'Erro'), {status: response.status});
        return result;
      };
      const root = '/fixture-work';
      window.work = mountWork(document.querySelector('main'), {api, url: suffix => root + suffix, actorId, storageScope: 'fixture', loadMembers: () => api(root + '/members')});
    </script>
  `}));
  await page.goto(base + '/fixture.html');
  await page.waitForFunction(() => window.work);

  const fixture = await page.evaluate(async () => {
    const create = async (path, body) => (await api('/fixture-work' + path, {
      method: 'POST', body: {...body, idempotency_key: crypto.randomUUID()},
    })).item;
    const channel = await create('/properties', {type: 'select', name: 'Canal', options: ['Site', 'Email']});
    const date = await create('/properties', {type: 'date', name: 'Publicação'});
    const score = await create('/properties', {type: 'number', name: 'Esforço'});
    const a = await create('', {title: 'Campanha A', priority: 'high', property_values: {[channel.id]: 'Site', [score.id]: 10}});
    const b = await create('', {title: 'Campanha B', priority: 'high', property_values: {[channel.id]: 'Email', [score.id]: 2}});
    const c = await create('', {title: 'Manutenção', priority: 'urgent'});
    return {channel, date, score, a, b, c};
  });
  await page.evaluate(() => work.refresh());
  const {channel, date, score, a, b} = fixture;
  const q = selector => page.locator(selector);
  const button = (name, within = page) => within.getByRole('button', {name, exact: true});
  const tab = name => page.getByRole('tab', {name, exact: true});
  const dialog = () => q('.wk-dialog');
  const save = () => button('Salvar', dialog()).click();
  const writeView = async (name, copy = false) => {
    await q('.wk-toolbar-actions > .wk-view-menu summary').click();
    await button('Salvar visualização').click();
    await dialog().getByLabel('Nome da visualização').fill(name);
    if (copy) await dialog().getByLabel('Salvar como nova visualização').check();
    await save();
    await tab(name).waitFor();
  };

  assert.equal(await q('.wk').evaluate(el => getComputedStyle(el).backgroundColor), 'rgb(25, 25, 25)');
  await capture('tabela-escuro');
  await tab('Tabela').focus();
  await page.keyboard.press('ArrowRight');
  await q('.wk-task-list').waitFor();
  assert.equal(await tab('Lista').getAttribute('aria-selected'), 'true');
  await button('Buscar').click();
  assert.equal(await page.getByRole('searchbox').evaluate(el => el === document.activeElement), true);
  await page.getByRole('searchbox').fill('manutenção');
  assert.equal(await q('.wk-task-list li').count(), 1);
  await button('Buscar').click();
  await button('Filtros').click();
  await button('+ Filtrar por propriedade').click();
  await dialog().getByLabel('Valor').fill('campanha');
  await save();
  assert.equal(await q('.wk-task-list li').count(), 2);

  await button('Configurar').click();
  await q('[name=sort_field]').selectOption('priority');
  await q('[name="sort_direction"]').selectOption('desc');
  await q('[name="sort_field:1"]').selectOption(score.id);
  await dialog().getByLabel('Projeto', {exact: true}).uncheck();
  await dialog().getByLabel('Canal', {exact: true}).check();
  await save();
  assert.deepEqual(await q('.wk-task-list .wk-title').allTextContents(), ['Campanha B', 'Campanha A']);
  await writeView('Campanhas');
  await writeView('Campanhas em cópia', true);
  await writeView('Campanhas revisadas');
  await page.reload();
  await tab('Campanhas revisadas').waitFor();
  assert.equal(await tab('Campanhas revisadas').getAttribute('aria-selected'), 'true');
  assert.deepEqual(await q('.wk-task-list .wk-title').allTextContents(), ['Campanha B', 'Campanha A']);
  assert.equal(await q('.wk-task-list [data-property-field=project_id]').count(), 0);
  assert.equal(await q('.wk-task-list [data-property-field="prop:' + channel.id + '"]').count(), 2);
  const savedViews = await page.evaluate(async () => (await api('/fixture-work')).views);
  assert.equal(savedViews.length, 2);
  assert.deepEqual(savedViews.find(view => view.name === 'Campanhas revisadas').config.sort, [
    {field: 'priority', direction: 'desc'}, {field: score.id, direction: 'asc'},
  ]);

  await button('Filtros').click();
  await button('+ Filtrar por propriedade').click();
  await dialog().getByLabel('Propriedade').selectOption(channel.id);
  await dialog().getByLabel('Condição').selectOption('equals');
  await dialog().getByLabel('Valor').selectOption('Site');
  await save();
  assert.deepEqual(await q('.wk-task-list .wk-title').allTextContents(), ['Campanha A']);
  await button('Adicionar tarefa à visualização').click();
  assert.equal(await page.evaluate(id => work.getAssistantContext().task.property_values[id], channel.id), 'Site');
  await button('Fechar', dialog()).click();
  await button('Remover filtro: Canal é igual a Site').click();

  await q('.wk-toolbar-actions > .wk-view-menu summary').click();
  await button('Salvar visualização').click();
  await dialog().getByLabel('Nome da visualização').fill('Cópia recuperada');
  await page.evaluate(view => api('/fixture-work/views/' + view.id, {
    method: 'PATCH', body: {
      config: {...view.config, group_by: 'priority'},
      expected_revision: view.revision, idempotency_key: crypto.randomUUID(),
    },
  }), savedViews.find(view => view.name === 'Campanhas revisadas'));
  await save();
  await dialog().getByRole('alert').filter({hasText: /Outra pessoa alterou/}).waitFor();
  assert.equal(await dialog().getByLabel('Nome da visualização').inputValue(), 'Cópia recuperada');
  await dialog().getByLabel('Salvar como nova visualização').check();
  await save();
  await tab('Cópia recuperada').waitFor();

  await tab('Quadro').click();
  await button('Configurar').click();
  await dialog().getByLabel('Agrupar quadro por').selectOption(channel.id);
  await save();
  await capture('quadro-escuro');
  const handle = q('[data-work-drag="' + a.id + '"]');
  await handle.focus();
  await page.keyboard.press('Space');
  await page.keyboard.press('ArrowRight');
  await page.keyboard.press('Enter');
  await page.waitForFunction(async ([id, property]) => (await api('/fixture-work/' + id)).item.property_values[property] === 'Email', [a.id, channel.id]);
  assert.equal(await q('.wk-column[aria-label=Email] [data-work-card]').count(), 2);

  await tab('Calendário').click();
  await button('Configurar').click();
  await dialog().getByLabel('Data do calendário').selectOption(date.id);
  await save();
  await q('.wk-calendar-undated summary').click();
  assert.equal(await q('.wk-calendar-undated li').count(), 3);
  assert.equal(await q('.wk-calendar-undated [data-date-open]').count(), 3);
  await page.keyboard.press('Escape');
  assert.equal(await q('.wk-calendar-undated').getAttribute('open'), null);
  const day = q('.wk-day').filter({has: q('time[aria-current=date]')});
  const localDate = await day.locator('time').getAttribute('datetime');
  await day.locator('[data-action=new-on-date]').click();
  await dialog().getByRole('textbox', {name: 'Título', exact: true}).fill('Novo pelo calendário');
  await page.waitForFunction(async ([property, localDate]) => {
    const {work_items: items} = await api('/fixture-work');
    return items.some(task => task.title === 'Novo pelo calendário' && task.property_values[property] === localDate + 'T12:00:00Z');
  }, [date.id, localDate]);
  await dialog().getByText('Todas as alterações salvas').waitFor();
  await button('Fechar', dialog()).click();
  await day.getByRole('button', {name: 'Novo pelo calendário'}).waitFor();
  await capture('calendario-escuro');
  await tab('Campanhas').click();
  await q('[data-open="' + b.id + '"]').click();
  await q('.wk-overlay--peek').waitFor();
  await q('.tiptap').waitFor();
  await capture('pagina-escuro');
  await tab('Calendário').click();
  assert.equal(await q('.wk-overlay--peek').count(), 1);
  await button('Fechar', dialog()).click();

  await page.emulateMedia({colorScheme: 'light'});
  await page.evaluate(() => {document.documentElement.dataset.colorScheme = 'light';});
  assert.equal(await q('.wk').evaluate(el => getComputedStyle(el).backgroundColor), 'rgb(255, 255, 255)');
  await tab('Tabela').click();
  await capture('tabela-claro');
  await page.setViewportSize({width: 390, height: 844});
  await tab('Campanhas revisadas').click();
  await q('.wk-task-list').waitFor();
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth), 390);
  await capture('lista-mobile');
  assert.deepEqual(errors, []);
  console.log('PASS: database filter, multi-sort, column visibility, view creation/update/copy, reload, grouped drag, custom calendar creation, side peek and mobile.');
} finally {
  await browser?.close();
  child.kill();
}
