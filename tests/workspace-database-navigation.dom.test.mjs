import assert from 'node:assert/strict';
import test from 'node:test';
import {setImmediate} from 'node:timers/promises';
import {JSDOM} from 'jsdom';
import {mountWorkspaceDatabases} from '../dist/workspace-databases.js';

test('restaura apenas visualizações do catálogo que pertencem à base', async t => {
  const dom = new JSDOM('<main></main>');
  const host = dom.window.document.querySelector('main');
  const database = {id: 'projetos', name: 'Projetos', revision: 1, properties: []};
  const otherDatabase = {id: 'tarefas', name: 'Tarefas', revision: 1, properties: []};
  const view = {id: 'lista', database_id: database.id, name: 'Lista', layout: 'list', revision: 1};
  const foreignView = {...view, id: 'tarefas-lista', database_id: otherDatabase.id};
  const activeView = () => host.querySelector('[data-workspace-database-view][aria-pressed="true"]');
  let resolveCatalog;
  let resolveRecords;
  const visits = [];
  const renderedRecords = [];
  const manager = mountWorkspaceDatabases(host, {
    readOnly: true,
    async request(path) {
      if (path === '/workspace-databases') return new Promise(resolve => {resolveCatalog = resolve;});
      assert.match(path, /^\/workspace-databases\/projetos\/records\?/);
      return new Promise(resolve => {resolveRecords = resolve;});
    },
    onSelectDatabase(id, source, viewId) {
      assert.equal(source, database);
      visits.push([id, viewId]);
    },
    onRender() {
      renderedRecords.push(host.querySelector('.workspace-db__records')?.textContent);
    },
  });
  t.after(() => {manager.destroy(); dom.window.close();});

  manager.openDatabase(database.id, {viewId: view.id, focus: true});
  manager.setVisible(true);
  assert.deepEqual(visits, []);
  assert.match(host.textContent, /Carregando bases de dados/);
  resolveCatalog({databases: [database, otherDatabase], views: [view, foreignView]});
  await setImmediate();
  assert.equal(activeView()?.dataset.workspaceDatabaseView, view.id);
  assert.deepEqual(visits, [[database.id, view.id]]);
  assert.equal(dom.window.document.activeElement, host.querySelector('h1'));
  assert.match(renderedRecords.at(-1), /Carregando registros/);
  resolveRecords({rows: [{id: 'registro', title: 'Planejamento'}], has_more: false});
  await setImmediate();
  assert.match(renderedRecords.at(-1), /Planejamento/);
  assert.equal(dom.window.document.activeElement, host.querySelector('h1'));

  manager.openDatabase(database.id, {viewId: foreignView.id});
  assert.equal(activeView()?.dataset.workspaceDatabaseView, '');
  assert.deepEqual(visits.at(-1), [database.id, null]);
  host.querySelector('[data-workspace-database-view="lista"]').click();
  assert.deepEqual(visits.at(-1), [database.id, view.id]);
  host.querySelector('[data-workspace-database-view=""]').click();
  assert.equal(dom.window.document.activeElement, activeView());
  assert.deepEqual(visits.at(-1), [database.id, null]);

  manager.openDatabase(database.id, {viewId: view.id});
  host.querySelector('[aria-label="Atualizar bases"]').click();
  resolveCatalog({databases: [database, otherDatabase], views: [foreignView]});
  await setImmediate();
  assert.equal(activeView()?.dataset.workspaceDatabaseView, '');
  assert.deepEqual(visits.at(-1), [database.id, null]);
});
