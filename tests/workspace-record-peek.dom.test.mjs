import assert from 'node:assert/strict';
import test from 'node:test';
import {JSDOM} from 'jsdom';
import {mountWorkspaceDatabases} from '../dist/workspace-databases.js';

const database = {id: 'database', name: 'Projetos', revision: 1, properties: [{id: 'status', name: 'Status', type: 'select'}]};
const row = {id: 'record', database_id: database.id, title: 'Planejamento editorial', revision: 1, values: {status: 'Em andamento'}};
const route = '/workspace-databases/database/records';
const nextRender = () => new Promise(resolve => setImmediate(resolve));

test('o peek carrega o registro correto, devolve o foco e abre a página completa', async t => {
  const dom = new JSDOM('<main><div data-host></div></main>');
  const {document, KeyboardEvent} = dom.window;
  const host = document.querySelector('[data-host]');
  Object.defineProperty(host, 'clientWidth', {value: 1000});
  const selection = [];
  const navigation = [];
  let cleanupCount = 0;
  const ui = mountWorkspaceDatabases(host, {
    readOnly: true,
    async request(path) {
      if (path === '/workspace-databases') return {databases: [database], views: []};
      if (path.startsWith(route + '?')) return {rows: [row], has_more: false};
      assert.equal(path, route + '/' + row.id);
      return {item: {...row, title: 'Planejamento editorial revisado', document: {type: 'doc'}}};
    },
    onSelectDatabase: id => selection.push(id),
    onOpenRecord: (item, source) => navigation.push([item.id, source.id]),
    renderRecordDocument(target, record) {
      assert.deepEqual(record.document, {type: 'doc'});
      target.textContent = 'Conteúdo do registro';
      return () => {cleanupCount++;};
    },
  });
  t.after(() => {ui.destroy(); dom.window.close();});
  ui.setVisible(true);
  ui.openDatabase(database.id);
  await nextRender();
  assert.deepEqual(selection, [database.id]);

  const trigger = host.querySelector('[data-workspace-record]');
  const title = trigger.closest('td').querySelector('.workspace-db__record-name');
  assert.equal(title?.textContent, row.title);
  title.click();
  assert.equal(host.querySelector('.workspace-db__peek'), null);
  assert.equal(trigger.getAttribute('aria-label'), 'Abrir ' + row.title);
  const table = trigger.closest('.workspace-db__scroll');
  table.scrollTo = (left, top) => {
    table.scrollLeft = left;
    table.scrollTop = top;
  };
  table.scrollTo(140, 0);
  trigger.focus();
  trigger.click();
  await nextRender();
  const panel = host.querySelector('.workspace-db__peek[open]');
  assert.equal(document.activeElement, panel.querySelector('[data-peek-close]'));
  assert.equal(trigger.getAttribute('aria-expanded'), 'true');
  assert.equal(panel.dataset.mode, 'side');
  assert.equal(panel.style.getPropertyValue('--peek-width'), '480px');
  const main = host.querySelector('.workspace-db__main');
  assert.equal(main.style.getPropertyValue('--workspace-db-peek-width'), '480px');
  assert.match(panel.textContent, /Planejamento editorial revisado.*Em andamento.*Conteúdo do registro/);
  table.scrollTo(0, 0);
  document.activeElement.dispatchEvent(new KeyboardEvent('keydown', {key: 'Escape', bubbles: true}));
  assert.equal(host.querySelector('.workspace-db__peek'), null);
  assert.equal(document.activeElement, trigger);
  assert.equal(trigger.getAttribute('aria-expanded'), 'false');
  assert.equal(main.style.getPropertyValue('--workspace-db-peek-width'), '');
  assert.equal(table.scrollLeft, 140);
  assert.equal(cleanupCount, 1);

  trigger.click();
  await nextRender();
  host.querySelector('[data-peek-expand]').click();
  assert.deepEqual(navigation, [[row.id, database.id]]);
  assert.equal(cleanupCount, 2);

  dom.window.innerWidth = 390;
  trigger.click();
  await nextRender();
  const mobilePanel = host.querySelector('.workspace-db__peek');
  assert.equal(mobilePanel.dataset.mode, 'full');
  assert.equal(mobilePanel.getAttribute('aria-modal'), 'true');
  assert.equal(main.style.getPropertyValue('--workspace-db-peek-width'), '');
  trigger.closest('tr').remove();
  mobilePanel.querySelector('[data-peek-close]').click();
  assert.equal(document.activeElement, host.querySelector('.workspace-db__tab[aria-pressed="true"]'));
  ui.openDatabase(null);
  assert.deepEqual(selection, [database.id, null]);
});

test('fechar o peek durante o carregamento descarta a resposta antiga', async t => {
  const dom = new JSDOM('<main><div data-host></div></main>');
  const host = dom.window.document.querySelector('[data-host]');
  let resolveRecord;
  let documentRendered = false;
  const ui = mountWorkspaceDatabases(host, {
    async request(path) {
      if (path === '/workspace-databases') return {databases: [database], views: []};
      if (path.startsWith(route + '?')) return {rows: [row], has_more: false};
      assert.equal(path, route + '/' + row.id);
      return new Promise(resolve => {resolveRecord = resolve;});
    },
    onOpenRecord() {},
    renderRecordDocument() {documentRendered = true;},
  });
  t.after(() => {ui.destroy(); dom.window.close();});
  ui.setVisible(true);
  ui.openDatabase(database.id);
  await nextRender();
  const trigger = host.querySelector('[data-workspace-record]');
  trigger.click();
  host.querySelector('[data-peek-close]').click();
  resolveRecord({item: row});
  await nextRender();
  assert.equal(documentRendered, false);
  assert.equal(dom.window.document.activeElement, trigger);
});
