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
  assert.ok(await page.locator('.task-page-editor__toolbar').evaluate(node => node.getBoundingClientRect().height) < 150);
  assert.equal(await page.evaluate(() => instance.getText()), '<img src=x onerror=alert(1)>');
  assert.equal(await page.evaluate(() => changes.length), 0);
  await page.locator('.tiptap').click();
  await page.keyboard.press('ControlOrMeta+A');
  await page.keyboard.type('Item');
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
  await page.getByRole('button', { name: 'Inserir tabela' }).click();
  assert.equal(await page.locator('.tiptap table tr').count(), 3);
  assert.equal(await page.getByRole('button', { name: 'Adicionar linha' }).count(), 1);
  assert.equal(await page.locator('.tiptap table tr').first().locator('th').count(), 3);
  await page.getByRole('button', { name: 'Adicionar linha' }).click();
  assert.equal(await page.locator('.tiptap table tr').count(), 4);
  const tableDoc = await page.evaluate(() => instance.getJSON());
  await page.evaluate(doc => { instance.destroy(); instance = mountTaskEditor(document.querySelector('#host'), { document: doc, readOnly: true }); }, tableDoc);
  assert.deepEqual(await page.evaluate(() => instance.getJSON()), tableDoc);
  assert.equal(await page.locator('.tiptap').getAttribute('contenteditable'), 'false');
  await page.locator('.tiptap input[type=checkbox]').last().click({ force: true });
  assert.deepEqual(await page.evaluate(() => instance.getJSON()), tableDoc);
  await page.evaluate(() => { instance.destroy(); instance = mountTaskEditor(document.querySelector('#host')); });
  await page.locator('.tiptap').click();
  await page.locator('.tiptap').evaluate(el => { const data = new DataTransfer(); data.setData('text/html', '<p>safe <strong>bold</strong><img src=x onerror="alert(1)"><script>alert(2)</script></p>'); el.dispatchEvent(new ClipboardEvent('paste', { bubbles: true, cancelable: true, clipboardData: data })); });
  assert.equal(await page.locator('.tiptap img, .tiptap script').count(), 0);
  assert.match(await page.evaluate(() => instance.getText()), /safe bold/);
  assert.deepEqual(errors, []);
  console.log('PASS: text fallback, edits, checklist, table, remount, read-only, HTML paste');
} finally { await browser.close(); await new Promise(resolve => server.close(resolve)); }
