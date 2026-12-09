import assert from 'node:assert/strict';
import {test} from 'node:test';

const {chromium} = await import(process.env.DOERS_BROWSER_MODULE || 'playwright');
const base = process.env.DOERS_FIXTURE_BASE_URL || 'http://127.0.0.1:8879';

async function fixture(t, width, paragraphs) {
  const mobile = width < 600;
  const browser = await chromium.launch({
    headless: true,
    executablePath: process.env.DOERS_BROWSER_EXECUTABLE || undefined,
  });
  t.after(() => browser.close());
  const page = await browser.newPage({viewport: {width, height: mobile ? 844 : 900}, hasTouch: mobile, reducedMotion: 'reduce'});
  page.setDefaultTimeout(3000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  t.after(() => assert.deepEqual(errors, []));
  await page.route(base + '/dist/block-tools-fixture.html', route => route.fulfill({
    contentType: 'text/html; charset=utf-8',
    body: `<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1">
      <link rel="stylesheet" href="/dist/workspace-pages.css">
      <link rel="stylesheet" href="/dist/task-page-editor.css">
      <style>body {margin: 0} .workspace-pages {display: block; height: 100dvh} .workspace-pages__main {height: 100%}</style>
      <div class="workspace-pages"><main class="workspace-pages__main">
        <header class="workspace-pages__toolbar">Espaço de trabalho</header>
        <article class="workspace-pages__document"><h1>Página de teste</h1><div class="workspace-pages__editor"></div></article>
      </main></div>`,
  }));
  await page.goto(base + '/dist/block-tools-fixture.html');
  await page.evaluate(async paragraphs => {
    const {mountTaskEditor} = await import('/dist/vendor/task-page-editor.js');
    window.fixture = mountTaskEditor(document.querySelector('.workspace-pages__editor'), {
      description: paragraphs.join('\n'),
      fileAttachments: false,
      blockFirst: true,
      workspacePages: {create: () => {}},
    });
  }, paragraphs);
  return {page, editor: page.getByRole('textbox', {name: 'Conteúdo da página'})};
}

for (const width of [1440, 390]) {
  test(`aliases e teclado em ${width}px`, async t => {
    const {page, editor} = await fixture(t, width, ['']);
    const menu = page.getByRole('listbox', {name: 'Tipos de bloco'});
    const labels = [
      ['h1', 'Título 1'], ['h2', 'Título 2'], ['h3', 'Título 3'],
      ['#', 'Título 1'], ['##', 'Título 2'], ['###', 'Título 3'],
      ['text', 'Texto'], ['plain', 'Texto'], ['page', 'Página'],
      ['bullet', 'Lista com marcadores'], ['num', 'Lista numerada'], ['todo', 'Lista de tarefas'],
      ['toggle', 'Lista recolhível'], ['div', 'Divisor'], ['quote', 'Citação'],
    ];
    for (const [alias, label] of labels) {
      await editor.fill('/' + alias);
      await menu.getByRole('option', {name: label, exact: true}).waitFor();
      assert.deepEqual(await menu.getByRole('option').allTextContents(), [label]);
    }
    await editor.fill('/título');
    await menu.getByRole('option', {name: 'Título 1', exact: true}).waitFor();
    await editor.press('ArrowDown');
    assert.equal(await menu.locator('[aria-selected="true"]').textContent(), 'Título 2');
    await editor.press('Escape');
    assert.equal(await editor.innerText(), '/título');
    assert.equal(await menu.isVisible(), false);
    await editor.fill('');
    for (const [alias, level] of [['/h1', 1], ['/##', 2], ['/###', 3]]) {
      await editor.pressSequentially(alias);
      await menu.getByRole('option', {name: 'Título ' + level, exact: true}).waitFor();
      await editor.press('Enter');
      await editor.pressSequentially('Título selecionado');
      await editor.getByRole('heading', {level, name: 'Título selecionado'}).waitFor();
      await editor.press('End');
      await editor.press('Enter');
    }
  });
}

test('controles de toque acompanham o bloco em um documento longo', async t => {
  const paragraphs = Array.from({length: 50}, (_, index) => `Parágrafo ${index + 1}. Trecho longo para editar com toque no final da página.`);
  const {page, editor} = await fixture(t, 390, paragraphs);
  const last = editor.getByText(paragraphs.at(-1), {exact: true});
  await last.tap();
  const scroller = page.locator('.workspace-pages__main');
  const scroll = () => scroller.evaluate(node => node.scrollTop);
  const originalScroll = await scroll();
  assert(originalScroll > 1000);
  const add = page.getByRole('button', {name: 'Adicionar bloco', exact: true});
  const actions = page.getByRole('button', {name: 'Ações do bloco', exact: true});
  async function tapControl(control, block) {
    await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
    const blockBox = await block.boundingBox();
    const box = await control.boundingBox();
    assert(box && box.y >= 48 && box.y + box.height <= 844, 'controle deve estar visível na viewport');
    assert(Math.abs(box.y - blockBox.y) < 95, 'controle deve estar junto do bloco tocado');
    const point = {x: box.x + box.width / 2, y: box.y + box.height / 2};
    assert(await control.evaluate((node, {x, y}) => node === document.elementFromPoint(x, y), point),
      'controle deve receber o toque');
    await page.touchscreen.tap(point.x, point.y);
  }
  await tapControl(actions, last);
  const duplicate = page.getByRole('option', {name: 'Duplicar bloco', exact: true});
  await duplicate.waitFor();
  assert.equal(await scroll(), originalScroll, 'abrir ações preserva a rolagem');
  await duplicate.tap();
  assert.deepEqual(await page.evaluate(() => window.fixture.getText().split('\n')), [...paragraphs, paragraphs.at(-1)]);

  await last.last().tap();
  const scrollAfterDuplicate = await scroll();
  await tapControl(add, last.last());
  const heading = page.getByRole('option', {name: 'Título 1', exact: true});
  await heading.waitFor();
  assert.equal(await scroll(), scrollAfterDuplicate, 'abrir inserção preserva a rolagem');
  await heading.tap();
  await editor.pressSequentially('Novo bloco');
  const blocks = await page.evaluate(() => window.fixture.getJSON().content);
  assert.deepEqual(blocks.slice(0, 51).map(block => block.content[0].text), [...paragraphs, paragraphs.at(-1)]);
  assert.equal(blocks[51].type, 'heading');
  assert.equal(blocks[51].content[0].text, 'Novo bloco');
});
