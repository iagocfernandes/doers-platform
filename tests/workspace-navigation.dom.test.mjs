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
  assert.deepEqual(workspaceLocation('#work/pages/' + parent), {kind: 'page', id: parent});
  assert.deepEqual(workspaceLocation('#workspace'), {kind: 'last'});
  assert.equal(workspaceLocation('#work/pages/sem-permissao'), null);
  const scope = 'org/vinculo/perfil-a';
  workspaceNavigationPreferences(window, scope, 'autor').save({
    expanded: [parent], destination: {kind: 'base', id: child},
  });
  assert.deepEqual(workspaceNavigationPreferences(window, scope, 'autor').state, {
    expanded: [parent], destination: {kind: 'base', id: child},
  });
  for (const [otherScope, actor] of [
    [scope, 'outro-autor'], ['org/vinculo/perfil-b', 'autor'], ['outro-org/vinculo/perfil-a', 'autor'],
  ]) {
    assert.deepEqual(workspaceNavigationPreferences(window, otherScope, actor).state, {
      expanded: [], destination: null,
    });
  }
  dom.window.close();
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
  const workspace = mountWorkspacePages(host, {
    readOnly: true,
    loadEditor: async () => ({mountTaskEditor: () => ({destroy() {}})}),
    async request(path) {
      if (path === '/workspace-databases') return {databases: [database], views: []};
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
  assert.match(host.querySelector('.workspace-pages__breadcrumbs').textContent, /Processos.*Registro pai.*Filha do registro/);
});
