import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { readFile } from 'node:fs/promises';
const { chromium } = await import(process.env.DOERS_BROWSER_MODULE || 'playwright');

const bundle = await readFile(new URL('../dist/vendor/task-page-editor.js', import.meta.url));
const css = await readFile(new URL('../dist/task-page-editor.css', import.meta.url));
const server = createServer((req, res) => {
  if (req.url === '/editor.js') { res.writeHead(200, { 'content-type': 'text/javascript' }); res.end(bundle); }
  else if (req.url === '/editor.css') { res.writeHead(200, { 'content-type': 'text/css' }); res.end(css); }
  else { res.writeHead(200, { 'content-type': 'text/html' }); res.end('<!doctype html><html><head><link rel="stylesheet" href="/editor.css"></head><body><div id="host"></div><script type="module">import { mountTaskEditor } from "/editor.js"; window.mountTaskEditor = mountTaskEditor;</script></body></html>'); }
});
await new Promise(resolve => server.listen(0, '127.0.0.1', resolve));
const browser = await chromium.launch({ headless: true, ...(process.env.DOERS_BROWSER_EXECUTABLE ? { executablePath: process.env.DOERS_BROWSER_EXECUTABLE } : {}) });
try {
  const page = await browser.newPage({ viewport: { width: 320, height: 800 } });
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(`http://127.0.0.1:${server.address().port}`);
  await page.waitForFunction(() => window.mountTaskEditor);
  await page.evaluate(() => { window.changes = []; window.instance = mountTaskEditor(document.querySelector('#host'), { description: '<img src=x onerror=alert(1)>', onChange: (...args) => changes.push(args) }); });
  assert.equal(await page.locator('.tiptap img').count(), 0);
  assert.equal(await page.getByRole('button', { name: 'Adicionar linha' }).count(), 0);
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
  const trigger = page.getByRole('button', { name: 'Inserir e formatar conteúdo' });
  await trigger.focus();
  await page.keyboard.press('Enter');
  assert.equal(await trigger.getAttribute('aria-expanded'), 'true');
  await page.keyboard.press('Escape');
  assert.equal(await trigger.getAttribute('aria-expanded'), 'false');
  assert.equal(await page.evaluate(() => instance.getText()), '<img src=x onerror=alert(1)>');
  assert.equal(await page.evaluate(() => changes.length), 0);
  await page.locator('.tiptap').click();
  await page.keyboard.press('ControlOrMeta+A');
  await page.keyboard.type('Item');
  await trigger.click();
  await page.getByRole('button', { name: 'Lista de tarefas' }).click();
  assert.equal(await page.locator('.tiptap input[type=checkbox]').count(), 1);
  await page.locator('.tiptap input[type=checkbox]').check();
  assert.equal(await page.evaluate(() => instance.getJSON().content[0].content[0].attrs.checked), true);
  const saved = await page.evaluate(() => instance.getJSON());
  await page.locator('.tiptap').click();
  const selection = await page.evaluate(() => instance.getSelection());
  assert.ok(selection);
  await page.evaluate(snapshot => { const host = document.querySelector('#host'); host.remove(); document.body.append(host); instance.restoreSelection(snapshot); }, selection);
  await page.waitForFunction(() => instance.getSelection() !== null);
  assert.deepEqual(await page.evaluate(() => instance.getSelection()), selection);
  await page.evaluate(() => instance.setReadOnly(true));
  assert.equal(await page.locator('.tiptap').getAttribute('contenteditable'), 'false');
  await page.evaluate(() => instance.setReadOnly(false));
  assert.equal(await page.locator('.tiptap').getAttribute('contenteditable'), 'true');
  await page.evaluate(doc => { instance.destroy(); instance = mountTaskEditor(document.querySelector('#host'), { document: doc }); }, saved);
  assert.deepEqual(await page.evaluate(() => instance.getJSON()), saved);
  await page.locator('.tiptap').click();
  await page.keyboard.press('ControlOrMeta+End');
  await page.keyboard.press('Enter');
  await page.keyboard.press('Enter');
  await trigger.click();
  await page.getByRole('button', { name: 'Inserir tabela' }).click();
  await trigger.click();
  assert.equal(await page.locator('.tiptap table tr').count(), 3);
  assert.equal(await page.getByRole('button', { name: 'Adicionar linha' }).count(), 1);
  assert.equal(await page.locator('.tiptap table tr').first().locator('th').count(), 3);
  await page.getByRole('button', { name: 'Adicionar linha' }).click();
  assert.equal(await page.locator('.tiptap table tr').count(), 4);
  const tableDoc = await page.evaluate(() => instance.getJSON());
  await page.evaluate(doc => { instance.destroy(); instance = mountTaskEditor(document.querySelector('#host'), { document: doc, readOnly: true }); }, tableDoc);
  assert.deepEqual(await page.evaluate(() => instance.getJSON()), tableDoc);
  assert.equal(await page.locator('.tiptap').getAttribute('contenteditable'), 'false');
  assert.equal(await page.getByRole('button', { name: 'Inserir e formatar conteúdo' }).count(), 0);
  await page.locator('.tiptap input[type=checkbox]').last().click({ force: true });
  assert.deepEqual(await page.evaluate(() => instance.getJSON()), tableDoc);
  await page.evaluate(() => { instance.destroy(); instance = mountTaskEditor(document.querySelector('#host')); });
  assert.equal(await page.locator('.task-page-editor.is-empty').count(), 1);
  assert.match(await page.locator('.tiptap > p').evaluate(el => getComputedStyle(el, '::before').content), /Escreva aqui/);
  await page.locator('.tiptap').click();
  await page.locator('.tiptap').evaluate(el => { const data = new DataTransfer(); data.setData('text/html', '<p>safe <strong>bold</strong><img src=x onerror="alert(1)"><script>alert(2)</script></p>'); el.dispatchEvent(new ClipboardEvent('paste', { bubbles: true, cancelable: true, clipboardData: data })); });
  assert.equal(await page.locator('.tiptap img, .tiptap script').count(), 0);
  assert.match(await page.evaluate(() => instance.getText()), /safe bold/);

  // Links, underline and colors come from pages and agents: they are read and kept, but nothing here makes them.
  const id = n => `${n}`.repeat(8) + '-1111-4111-8111-111111111111';
  const words = (text, ...marks) => ({ type: 'text', text, ...(marks.length && { marks }) });
  const link = href => ({ type: 'link', attrs: { href } });
  const rich = { type: 'doc', content: [
    { type: 'paragraph', attrs: { blockId: id(1), color: 'red_background' }, content: [
      words('Site', link('https://exemplo.test/a')), words(' e '), words('página', link('#work/pages/' + id(5))),
      words(' com '), words('código', { type: 'bold' }, { type: 'textColor', attrs: { color: 'blue' } }, { type: 'code' }), words(' e '), words('traço', { type: 'underline' }),
    ] },
    { type: 'heading', attrs: { blockId: id(2), level: 2 }, content: [words('Ruim', link('javascript:alert(1)'))] },
    { type: 'bulletList', attrs: { blockId: id(3) }, content: [
      { type: 'listItem', attrs: { blockId: id(4), color: 'green' }, content: [{ type: 'paragraph', attrs: { blockId: id(6) }, content: [words('Item')] }] },
    ] },
  ] };
  await page.evaluate(doc => { instance.destroy(); changes.length = 0; instance = mountTaskEditor(document.querySelector('#host'), { document: doc, onChange: (...args) => changes.push(args) }); }, rich);
  const sorted = value => JSON.parse(JSON.stringify(value, (key, item) => key === 'marks' ? [...item].sort((a, b) => a.type.localeCompare(b.type)) : item));
  const kept = await page.evaluate(() => instance.getJSON());
  assert.deepEqual(sorted(kept), sorted(rich));
  assert.equal(await page.evaluate(() => changes.length), 0);
  assert.deepEqual(await page.locator('.tiptap a').evaluateAll(links => links.map(node => [node.getAttribute('href'), node.target, node.rel])),
    [['https://exemplo.test/a', '_blank', 'noopener noreferrer nofollow'], ['#work/pages/' + id(5), '', ''], [null, '', '']]);
  assert.equal(await page.locator('li[data-color=green]').count(), 1);
  await page.locator('.tiptap li p').click();
  await page.keyboard.press('End');
  await page.keyboard.type(' https://exemplo.test/b ');
  await page.keyboard.press('ControlOrMeta+u');
  await page.keyboard.type('fim');
  await page.locator('.tiptap').evaluate(el => { const data = new DataTransfer(); data.setData('text/html', '<a href="https://exemplo.test/c">c</a> <u>u</u>'); el.dispatchEvent(new ClipboardEvent('paste', { bubbles: true, cancelable: true, clipboardData: data })); });
  const typed = await page.evaluate(() => instance.getJSON().content[2].content[0].content[0]);
  assert.equal(typed.content.map(node => node.text).join(''), 'Item https://exemplo.test/b fimc u');
  assert.equal(typed.content.some(node => node.marks), false);

  assert.deepEqual(errors, []);
  console.log('PASS: text fallback, edits, checklist, table, remount, read-only, HTML paste');
} finally { await browser.close(); await new Promise(resolve => server.close(resolve)); }
