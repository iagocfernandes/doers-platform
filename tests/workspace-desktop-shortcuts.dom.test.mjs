import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {test} from 'node:test';
import {setImmediate} from 'node:timers/promises';
import {JSDOM} from 'jsdom';
import {mountWorkspacePages} from '../dist/workspace-pages.js';
import {installDesktopShortcuts} from '../dist/desktop-shortcuts.js';

const id = '11111111-1111-4111-8111-111111111111';
const scope = {organization_id: 'org', agent_id: 'vinculo', profile_id: 'redacao'};

async function openWorkspace(t, {desktop = true, readOnly = false, platform = 'MacIntel'} = {}) {
  const {window: win} = new JSDOM('<main></main>', {url: 'https://doers.local/'});
  t.after(() => win.close());
  const {document: doc} = win;
  Object.defineProperty(win.navigator, 'platform', {value: platform});
  if (desktop) Object.defineProperty(win, '__DOERS_DESKTOP__', {value: true});
  installDesktopShortcuts(doc);
  const copied = [];
  Object.defineProperty(win.navigator, 'clipboard', {value: {writeText: async text => copied.push(text)}});
  const history = [];
  win.history.back = () => history.push('back');
  win.history.forward = () => history.push('forward');
  const host = doc.querySelector('main');
  const record = {id, title: 'Manual', revision: 1, collection_revision: 1};
  const workspace = mountWorkspacePages(host, {
    readOnly, workspaceScope: scope,
    storageScope: {scope: 'org/vinculo/redacao', actor: 'autor'},
    loadEditor: async () => ({mountTaskEditor: () => ({destroy() {}})}),
    async request(path) {
      if (path === '/workspace-databases') return {databases: [], views: []};
      if (path === '/workspace-pages') return {pages: [record], root_collection_revision: 1};
      return {item: record};
    },
  });
  workspace.setVisible(true);
  workspace.openPage(id);
  t.after(() => workspace.destroy());
  await setImmediate();
  const heading = host.querySelector('h1');
  heading.focus();
  const key = (target, key, modifiers = {}) => {
    const event = new win.KeyboardEvent('keydown', {
      key, metaKey: platform === 'MacIntel', ctrlKey: platform !== 'MacIntel',
      bubbles: true, cancelable: true, ...modifiers,
    });
    target.dispatchEvent(event);
    return event.defaultPrevented;
  };
  const menu = detail => doc.dispatchEvent(new win.CustomEvent('doers:desktop-menu-command', {detail}));
  return {win, doc, host, heading, copied, history, workspace, key, menu};
}

test('desktop cria página e copia URL canônica pelos atalhos do WebView', async t => {
  const {doc, host, heading, copied, key} = await openWorkspace(t);
  assert.equal(key(heading, 'l'), true);
  assert.deepEqual(copied, ['https://doers.local/?organization_id=org&agent_id=vinculo&profile_id=redacao#work/pages/' + id]);
  assert.equal(doc.activeElement, heading);
  assert.equal(key(heading, 'n'), true);
  assert.ok(host.querySelector('dialog[open]'));
  assert.equal(doc.activeElement, host.querySelector('dialog input'));
});

test('menu nativo aplica a precedência de edição ao voltar e avançar', async t => {
  const {host, heading, history, key, menu} = await openWorkspace(t);
  const title = host.querySelector('textarea');
  title.focus();
  menu('back');
  menu('forward');
  assert.deepEqual(history, []);
  assert.equal(key(title, '['), false);
  heading.focus();
  menu('back');
  menu('forward');
  assert.deepEqual(history, ['back', 'forward']);
});

test('o host Tauri encaminha o menu ao WebView e deixa o WebView receber as teclas', async () => {
  const source = await readFile(new URL('../desktop/src-tauri/src/main.rs', import.meta.url), 'utf8');
  assert.doesNotMatch(source, /window\.eval\("window\.history/);
  assert.match(source, /doers:desktop-menu-command/);
  assert.doesNotMatch(source, /Some\("CmdOrCtrl\+[\[\]NL]"\)/);
});
