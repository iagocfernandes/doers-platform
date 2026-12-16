import assert from 'node:assert/strict';
import {test} from 'node:test';
import {setImmediate} from 'node:timers/promises';
import {JSDOM} from 'jsdom';
import {workspaceLocation, workspaceHash, workspaceNavigationPreferences} from '../dist/workspace-navigation.js';
import {mountWorkspacePages} from '../dist/workspace-pages.js';

const parent = '11111111-1111-4111-8111-111111111111';
const child = '22222222-2222-4222-8222-222222222222';
const created = '33333333-3333-4333-8333-333333333333';
const options = {url: 'http://127.0.0.1/'};

test('rotas legadas e preferências da árvore isoladas por ator, organização, vínculo e perfil', () => {
  const dom = new JSDOM('', options);
  const {window} = dom;
  const canonical = workspaceHash('base', child);
  assert.deepEqual(workspaceLocation(canonical), {kind: 'base', id: child});
  assert.deepEqual(workspaceLocation(workspaceHash('base', child, created)), {kind: 'base', id: child, viewId: created});
  assert.deepEqual(workspaceLocation('#work/pages/' + parent), {kind: 'page', id: parent});
  assert.deepEqual(workspaceLocation('#workspace'), {kind: 'last'});
  assert.equal(workspaceLocation('#work/pages/sem-permissao'), null);
  assert.equal(workspaceLocation('#work/pages/' + parent + '?view=' + created), null);
  assert.equal(workspaceLocation('#work/bases?view=' + created), null);
  const scope = 'org/vinculo/perfil-a';
  workspaceNavigationPreferences(window, scope, 'autor').save({
    expanded: [parent], destination: {kind: 'base', id: child, viewId: created}, width: 500, collapsed: true,
  });
  assert.deepEqual(workspaceNavigationPreferences(window, scope, 'autor').state, {
    expanded: [parent], destination: {kind: 'base', id: child, viewId: created}, width: 352, collapsed: true,
  });
  for (const [otherScope, actor] of [
    [scope, 'outro-autor'], ['org/vinculo/perfil-b', 'autor'], ['outro-org/vinculo/perfil-a', 'autor'],
  ]) {
    assert.deepEqual(workspaceNavigationPreferences(window, otherScope, actor).state, {
      expanded: [], destination: null, width: 248, collapsed: false,
    });
  }
  dom.window.close();
});

test('lateral restaura foco e abre links no perfil atual sem capturar edição de texto', async t => {
  const dom = new JSDOM('<main></main>', options);
  t.after(() => dom.window.close());
  const {document, MouseEvent, KeyboardEvent} = dom.window;
  const host = document.querySelector('main');
  const record = {id: parent, title: 'Manual', revision: 1};
  const scope = {organization_id: 'org', agent_id: 'vinculo', profile_id: 'redacao'};
  const visited = [];
  const workspace = mountWorkspacePages(host, {
    workspaceScope: scope,
    storageScope: {scope: 'org/vinculo/redacao', actor: 'autor'},
    onNavigate: id => {visited.push(id);},
    loadEditor: async () => ({mountTaskEditor: () => ({destroy() {}})}),
    async request(path) {
      if (path === '/workspace-databases') return {databases: [], views: []};
      if (path === '/workspace-pages') return {pages: [record], root_collection_revision: 1};
      return {item: record};
    },
  });
  t.after(() => workspace.destroy());
  workspace.setVisible(true);
  await setImmediate();
  const link = host.querySelector('.workspace-pages__tree a');
  assert.equal(link.getAttribute('href'), '/?organization_id=org&agent_id=vinculo&profile_id=redacao#work/pages/' + parent);
  host.addEventListener('click', event => {
    if (event.ctrlKey) {
      assert.equal(event.defaultPrevented, false);
      event.preventDefault();
    }
  });
  link.dispatchEvent(new MouseEvent('click', {ctrlKey: true, bubbles: true, cancelable: true}));
  assert.deepEqual(visited, []);
  link.focus();
  const toggle = host.querySelector('.workspace-pages__tree-toggle');
  toggle.click();
  assert.equal(document.activeElement, toggle);
  assert.equal(toggle.getAttribute('aria-expanded'), 'false');
  toggle.click();
  assert.equal(document.activeElement, link);
  link.click();
  await setImmediate();
  assert.deepEqual(visited, [parent]);
  const title = host.querySelector('.workspace-pages__title');
  const back = new KeyboardEvent('keydown', {key: '[', ctrlKey: true, bubbles: true, cancelable: true});
  title.dispatchEvent(back);
  assert.equal(back.defaultPrevented, false);
  const newTab = host.querySelector('.workspace-pages__menu a[target="_blank"]');
  assert.equal(newTab.href, link.href);
  assert.equal(host.querySelector('textarea[aria-label="Endereço da página"]').value, link.href);
});

test('criação usa revisão da coleção, atualiza após conflito e abre o título em foco', async () => {
  const dom = new JSDOM('<main></main>', options);
  const {document, Event} = dom.window;
  const host = document.querySelector('main');
  const parentPage = {id: parent, title: 'Lançamento', revision: 1, collection_revision: 4};
  const existing = {id: child, title: 'Calendário', parent_id: parent, revision: 1, collection_revision: 1};
  const result = {id: created, title: 'Guia', parent_id: parent, revision: 1, collection_revision: 1};
  const submissions = [];
  const visits = [];
  const workspace = mountWorkspacePages(host, {
    storageScope: {scope: 'org/vinculo/perfil', actor: 'autor'},
    onNavigate: (...args) => visits.push(args),
    loadEditor: async () => ({mountTaskEditor: () => ({destroy() {}})}),
    request: async (path, options) => {
      if (path === '/workspace-databases') return {databases: [], views: []};
      if (options?.method === 'POST') {
        submissions.push(options.body);
        if (submissions.length === 1) {
          parentPage.collection_revision++;
          throw Object.assign(Error('Conflito'), {code: 'workspace_page_collection_conflict'});
        }
        return {item: result, collection_revision: 6};
      }
      if (path === '/workspace-pages') return {pages: [parentPage, existing], root_collection_revision: 1};
      return {item: path.endsWith(parent) ? parentPage : result};
    },
  });
  workspace.setVisible(true);
  await setImmediate();
  host.querySelector('[aria-label="Expandir Lançamento"]').click();
  assert.equal(host.querySelector('[aria-label="Recolher Lançamento"]').getAttribute('aria-description'), '1 subpágina');
  host.querySelector('[aria-label="Criar subpágina em Lançamento"]').click();
  assert.equal(host.querySelector('dialog'), null);
  assert.equal(submissions[0]?.title, 'Sem título');
  await setImmediate();
  const dialog = host.querySelector('dialog');
  const input = dialog.querySelector('input');
  assert.equal(document.activeElement, input);
  assert.match(dialog.querySelector('[role=alert]').textContent, /lista de páginas mudou/);
  input.value = 'Guia';
  dialog.querySelector('form').dispatchEvent(new Event('submit', {cancelable: true}));
  await setImmediate();
  assert.deepEqual(submissions.map(body => [body.parent_id, body.expected_revision]), [[parent, 4], [parent, 5]]);
  assert.notEqual(submissions[0].idempotency_key, submissions[1].idempotency_key);
  assert.deepEqual(visits, [[created]]);
  assert.equal(document.activeElement.value, 'Guia');
  assert.equal(host.querySelectorAll('.workspace-pages__tree [aria-current="page"]').length, 1);
  workspace.destroy();
  dom.window.close();
});

test('catálogo abre um ramo para o registro pai antes de visitar seu documento', async t => {
  const dom = new JSDOM('<main></main>', options);
  t.after(() => dom.window.close());
  const host = dom.window.document.querySelector('main');
  const database = {id: created, name: 'Processos', revision: 1};
  const record = {id: parent, title: 'Registro pai', database_id: database.id, revision: 1};
  const daughter = {id: child, title: 'Filha do registro', parent_id: parent, revision: 1};
  let confirmCatalog;
  const catalog = new Promise(resolve => {confirmCatalog = resolve;});
  const workspace = mountWorkspacePages(host, {
    readOnly: true,
    loadEditor: async () => ({mountTaskEditor: () => ({destroy() {}})}),
    async request(path) {
      if (path === '/workspace-databases') return catalog;
      if (path === '/workspace-pages') return {pages: [daughter], record_parents: [record], root_collection_revision: 1};
      return {item: path.endsWith(parent) ? record : daughter};
    },
  });
  t.after(() => workspace.destroy());
  workspace.setVisible(true);
  await setImmediate();
  const tree = host.querySelector('.workspace-pages__tree');
  const expand = tree.querySelector('[aria-label="Expandir Registro pai"]');
  assert.ok(expand, 'o catálogo deve exibir o ramo do registro');
  assert.equal(expand.getAttribute('aria-description'), '1 subpágina');
  expand.click();
  const link = tree.querySelector('[data-workspace-page="' + child + '"]');
  assert.equal(link.textContent, daughter.title);
  link.click();
  await setImmediate();
  const path = host.querySelector('.workspace-pages__breadcrumbs');
  assert.match(path.textContent, /Base de dados.*Registro pai.*Filha do registro/);
  confirmCatalog({databases: [database], views: []});
  await setImmediate();
  assert.match(path.textContent, /Processos.*Registro pai.*Filha do registro/);
});
