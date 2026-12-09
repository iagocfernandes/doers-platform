import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
import {join} from 'node:path';

const {chromium} = await import(process.env.DOERS_BROWSER_MODULE || 'playwright');
const executablePath = process.env.DOERS_BROWSER_EXECUTABLE;
const launch = {
  headless: true,
  ...(executablePath ? {executablePath} : {}),
  ...(process.env.DOERS_BROWSER_SINGLE_PROCESS === '1' ? {args: ['--single-process', '--in-process-gpu', '--disable-gpu']} : {})
};
const base = process.env.DOERS_FIXTURE_BASE_URL || 'http://127.0.0.1:8765';
const pilot = '10000000-0000-4000-8000-000000000001';
const blocked = '10000000-0000-4000-8000-000000000002';
const channel = '#communication/channel/canal-geral';
const threadHash = channel + '?thread=msg-roteiro';

async function capture(page, file) {
  const dir = process.env.DOERS_SCREENSHOT_DIR;
  if (!dir) return;
  await mkdir(dir, {recursive: true});
  await page.screenshot({path: join(dir, file + '.png'), animations: 'disabled', scale: 'css'});
}

function contextURL(org) {
  return '/api/communication/context?organization_id=' + org;
}

async function location(page, expected) {
  await page.waitForFunction(hash => window.location.hash === hash, expected);
}

async function dimensions(page, mobile, thread = false) {
  const size = await page.evaluate(() => {
    const rect = selector => document.querySelector(selector)?.getBoundingClientRect();
    return {
      overflow: document.documentElement.scrollWidth - innerWidth,
      top: rect('.comm-top').height, search: rect('.comm-search button').height,
      sidebar: rect('.comm-sidebar').width, header: rect('.comm-conversation-head').height,
      tabs: rect('.comm-tabs').height, thread: rect('.comm-thread')?.width,
      threadHeader: rect('.comm-thread-head')?.height,
      composerBottom: rect('.comm-thread .comm-composer, .comm-conversation .comm-composer')?.bottom
    };
  });
  assert.equal(size.overflow, 0);
  assert.equal(size.top, 48);
  assert(size.composerBottom <= page.viewportSize().height);
  if (!mobile) {
    assert.equal(size.search, 32);
    assert.equal(size.sidebar, 264);
    assert.equal(size.header, 48);
    assert.equal(size.tabs, 36);
    if (thread) {
      assert.equal(size.thread, 380);
      assert.equal(size.threadHeader, 44);
    }
  } else if (thread) assert.equal(size.thread, page.viewportSize().width);
}

async function flow(browser, mobile) {
  const size = mobile ? 390 : 1440;
  const page = await browser.newPage({
    viewport: {width: size, height: mobile ? 844 : 920}, deviceScaleFactor: 1,
    isMobile: mobile, hasTouch: mobile, colorScheme: 'light', reducedMotion: 'reduce'
  });
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const click = target => mobile ? target.tap() : target.click();
  const scrollPane = page.getByRole('region', {name: 'Histórico de mensagens'});
  const side = page.getByRole('navigation', {name: 'Conversas', exact: true});
  const title = page.getByRole('heading', {name: 'geral', exact: true});
  const thread = page.getByRole('region', {name: 'Thread', exact: true});
  const search = page.getByRole('button', {name: /Buscar em Comunicação/});
  const draft = page.getByRole('textbox', {name: 'Mensagem em #geral'});
  const reply = thread.getByRole('textbox', {name: 'Responder na thread'});
  const toolbar = page.getByRole('navigation', {name: 'Destinos de Comunicação'});
  const row = side.getByRole('link', {name: /^geral/});
  await page.goto(base + '/#office');
  const entry = page.getByRole('link', {name: 'Abrir Comunicação'});
  await click(entry);
  await location(page, '#communication/home');
  await row.waitFor();
  assert.equal(await row.getAttribute('data-unread'), 'true');
  assert.equal(await row.getAttribute('aria-current'), null);
  assert.equal(await page.locator('.comm-side-row[aria-current="page"]').getAttribute('href'), '#communication/channel/canal-produto');
  await capture(page, `inicio-${size}`);
  await click(row);
  await title.waitFor();
  if (mobile) {
    const more = await toolbar.getByRole('button', {name: 'Mais'}).boundingBox();
    assert(more.width >= 44 && more.height >= 44);
    await page.getByRole('link', {name: 'Voltar às conversas'}).tap();
    await location(page, '#communication/home');
    await page.goForward();
    await location(page, channel);
  } else {
    const parent = scrollPane.locator('[data-message-id="msg-agenda"]');
    await parent.focus();
    await parent.getByRole('link', {name: 'Responder na thread'}).press('Enter');
    await location(page, channel + '?thread=msg-agenda');
    await page.keyboard.press('Escape');
    await location(page, channel);
    await page.waitForFunction(() => document.activeElement.closest('[data-message-id]')?.dataset.messageId === 'msg-agenda');
    const origin = page.getByRole('heading', {name: 'geral', exact: true});
    await origin.focus();
    await page.keyboard.press('Meta+[');
    await location(page, '#communication/home');
    await toolbar.getByRole('button', {name: 'Mais'}).click();
    await page.getByRole('button', {name: 'Avançar no histórico'}).click();
    await location(page, channel);
    await toolbar.getByRole('button', {name: 'Mais'}).click();
    await page.getByRole('button', {name: 'Voltar no histórico'}).click();
    await location(page, '#communication/home');
    await page.getByRole('heading', {name: 'geral', exact: true}).focus();
    await page.keyboard.press('Meta+]');
    await location(page, channel);
  }
  await page.getByText('Novas mensagens', {exact: true}).waitFor();
  await page.getByText('Menção a você', {exact: true}).waitFor();
  await dimensions(page, mobile);
  if (!mobile) assert.equal(await row.getAttribute('aria-current'), 'page');
  const draftText = 'Rascunho da apresentação\nSegunda linha';
  await draft.fill(draftText);
  await click(toolbar.getByRole('link', {name: 'Início'}));
  await page.reload();
  await row.waitFor();
  assert.equal(await row.getAttribute('aria-current'), 'page');
  await click(row);
  assert.equal(await draft.inputValue(), draftText);
  await capture(page, `canal-${size}`);
  const root = scrollPane.locator('[data-message-id="msg-roteiro"]');
  const good = root.getByRole('button', {name: /^Reação 👍/});
  const beforeReaction = await good.getAttribute('aria-pressed');
  if (mobile) await good.tap();
  else {
    await good.focus();
    await page.keyboard.press('Enter');
  }
  await page.waitForFunction(value => document.querySelector('[data-message-id="msg-roteiro"] [data-emoji="👍"]').getAttribute('aria-pressed') !== value, beforeReaction);
  const opener = root.getByRole('link', {name: /respostas/});
  await opener.scrollIntoViewIfNeeded();
  const anchor = await scrollPane.evaluate(element => element.scrollTop);
  const rootOffset = () => root.evaluate(element => element.offsetTop - element.closest('[data-scroll]').scrollTop);
  const marker = await rootOffset();
  if (mobile) await opener.tap();
  else {
    await opener.focus();
    await page.keyboard.press('Enter');
  }
  await location(page, threadHash);
  await thread.waitFor();
  assert.equal(await page.evaluate(() => document.activeElement.id), 'comm-thread-title');
  await dimensions(page, mobile, true);
  if (mobile) assert(await scrollPane.isHidden());
  else {
    const threadStart = await thread.locator('.comm-timeline').evaluate(element => element.scrollTop);
    await scrollPane.evaluate(element => { element.scrollTop += 64; });
    assert.equal(await thread.locator('.comm-timeline').evaluate(element => element.scrollTop), threadStart);
    await scrollPane.evaluate((element, top) => { element.scrollTop = top; }, anchor);
    await page.setViewportSize({width: 1440, height: 360});
    const independentlyScrolled = await page.evaluate(() => {
      const sidebar = document.querySelector('.comm-sidebar-scroll');
      const channel = document.querySelector('.comm-conversation .comm-timeline');
      const thread = document.querySelector('.comm-thread .comm-timeline');
      sidebar.scrollTop = 0;
      thread.scrollTop = 0;
      const anchor = channel.scrollTop;
      sidebar.scrollTop = 48;
      const sidebarOffset = sidebar.scrollTop;
      const threadStill = thread.scrollTop === 0;
      thread.scrollTop = 48;
      return [sidebarOffset > 0, threadStill, thread.scrollTop > 0, sidebar.scrollTop === sidebarOffset, channel.scrollTop === anchor];
    });
    assert.deepEqual(independentlyScrolled, [true, true, true, true, true]);
    await page.setViewportSize({width: 1440, height: 920});
    await scrollPane.evaluate((element, top) => { element.scrollTop = top; }, anchor);
  }
  const text = mobile ? 'Levo a versão revisada para o ensaio.' : 'A abertura revisada já está pronta para o ensaio.';
  const delivered = thread.getByText(text, {exact: true});
  const previousReplies = await delivered.count();
  await reply.fill(text);
  const saved = page.waitForResponse(response => response.url().includes('/commands/thread.reply') && response.status() === 200);
  if (mobile) await thread.getByRole('button', {name: 'Enviar resposta'}).tap();
  else await reply.press('Enter');
  await saved;
  await delivered.nth(previousReplies).waitFor();
  assert.equal(await reply.inputValue(), '');
  await thread.locator('[data-scroll="thread"]').evaluate(element => { element.scrollTop = 0; });
  await capture(page, `thread-${size}`);
  if (mobile) await thread.getByRole('button', {name: 'Voltar à conversa', exact: true}).tap();
  else await page.keyboard.press('Escape');
  await location(page, channel);
  await title.waitFor();
  assert.equal(await rootOffset(), marker);
  assert.equal(await page.evaluate(() => document.activeElement.dataset.threadTrigger), 'msg-roteiro');
  await page.goForward();
  await thread.waitFor();
  await page.reload();
  await delivered.nth(previousReplies).waitFor();
  await page.goBack();
  await title.waitFor();
  assert.equal(await draft.inputValue(), draftText);
  const markerAfterReload = await rootOffset();
  if (mobile) await search.tap();
  else await page.keyboard.press('Control+k');
  const input = page.getByRole('combobox', {name: 'Buscar destino'});
  await input.fill('Marina');
  await capture(page, `localizador-${size}`);
  if (mobile) await page.getByRole('option', {name: 'Marina Lopes'}).tap();
  else {
    await input.press('ArrowDown');
    await input.press('Enter');
  }
  await page.getByRole('heading', {name: 'Marina Lopes', exact: true}).waitFor();
  assert.equal(await toolbar.getByRole('link', {name: 'Início'}).getAttribute('aria-current'), 'page');
  await capture(page, `direta-${size}`);
  await page.goBack();
  await title.waitFor();
  assert.equal(await draft.inputValue(), draftText);
  assert.equal(await rootOffset(), markerAfterReload);
  if (mobile) {
    await root.getByRole('button', {name: 'Ações da mensagem'}).tap();
    await page.getByRole('dialog').getByRole('button', {name: 'Adicionar reação'}).tap();
    const reacted = page.waitForResponse(response => response.url().includes('/commands/reaction.set') && response.status() === 200);
    await page.getByRole('button', {name: 'Reagir com 🙌'}).tap();
    await reacted;
    assert.equal(await root.getByRole('button', {name: 'Reação 🙌, 1'}).getAttribute('aria-pressed'), 'true');
  }
  await click(page.getByRole('button', {name: 'Opções da conversa'}));
  await click(page.getByRole('button', {name: 'Ver membros', exact: true}));
  await page.getByRole('heading', {name: 'Membros da conversa'}).waitFor();
  assert(await page.getByRole('dialog').getByText('Lia Martins', {exact: true}).isVisible());
  if (mobile) await page.getByRole('button', {name: 'Fechar', exact: true}).tap();
  else {
    await page.keyboard.press('Escape');
    assert.equal(await page.evaluate(() => document.activeElement.dataset.action), 'channel-menu');
  }
  await click(toolbar.getByRole('link', {name: 'Atividade'}));
  await page.getByRole('heading', {name: 'Atividade'}).waitFor();
  assert(await search.isVisible());
  await capture(page, `atividade-${size}`);
  await click(page.locator('.comm-aux-list').getByRole('link', {name: /Menção de Marina Lopes/}));
  const anchoredMessage = channel + '?message=msg-roteiro';
  await location(page, anchoredMessage);
  await page.reload();
  await root.waitFor();
  assert.equal(await root.getAttribute('data-anchored'), '');
  await page.goBack();
  await page.getByRole('heading', {name: 'Atividade'}).waitFor();
  await click(toolbar.getByRole('button', {name: 'Mais'}));
  await click(page.getByRole('dialog').getByRole('link', {name: 'Diretório'}));
  await page.getByRole('heading', {name: 'Diretório'}).waitFor();
  assert(await search.isVisible());
  await click(page.locator('.comm-top').getByRole('button', {name: 'Criar'}));
  await click(page.getByRole('button', {name: 'Nova mensagem'}));
  await page.getByRole('combobox', {name: 'Pessoa ou direta'}).waitFor();
  await click(page.getByRole('option', {name: 'Marina Lopes'}));
  await page.getByRole('heading', {name: 'Marina Lopes', exact: true}).waitFor();
  await click(page.locator('.comm-top').getByRole('button', {name: 'Criar'}));
  await click(page.getByRole('button', {name: 'Nova mensagem'}));
  await page.getByRole('combobox', {name: 'Pessoa ou direta'}).fill('Caio');
  await click(page.getByRole('option', {name: 'Caio Mendes'}));
  const preview = page.getByRole('textbox', {name: 'Mensagem para Caio Mendes'});
  await preview.fill('Texto para Caio');
  assert(await page.getByRole('button', {name: 'Enviar mensagem'}).isDisabled());
  await page.goBack();
  await page.getByRole('heading', {name: 'Marina Lopes', exact: true}).waitFor();
  await click(search);
  await input.fill('sem resultado');
  await input.press('Enter');
  await page.getByRole('heading', {name: 'Resultados'}).waitFor();
  assert(await search.isVisible());
  await click(toolbar.getByRole('link', {name: 'Diretas'}));
  await page.locator('.comm-auxiliary').getByRole('link', {name: /Marina Lopes/}).waitFor();
  await click(toolbar.getByRole('link', {name: 'Início'}));
  await location(page, '#communication/home');
  assert.equal(await page.locator('.comm-side-row[aria-current="page"]').getAttribute('href'), '#communication/dm/dm-marina');
  await click(row);
  await title.waitFor();
  assert.equal(await draft.inputValue(), draftText);
  const state404 = page.waitForResponse(response => response.url().endsWith(contextURL(blocked)) && response.status() === 404);
  await page.getByLabel('Escolher empresa').selectOption(blocked);
  await state404;
  await page.getByRole('heading', {name: 'Comunicação indisponível'}).waitFor();
  assert.equal(await page.locator('article, textarea').count(), 0);
  assert.equal((await page.request.get(base + contextURL(blocked))).status(), 404);
  await page.getByLabel('Escolher empresa').selectOption(pilot);
  await title.waitFor();
  assert.equal(await draft.inputValue(), draftText);
  if (mobile) {
    await page.setViewportSize({width: 320, height: 480});
    await dimensions(page, true);
  } else {
    await page.emulateMedia({colorScheme: 'dark'});
    await toolbar.getByRole('button', {name: 'Mais'}).focus();
    await page.keyboard.press('Tab');
    assert.equal(await search.evaluate(element => element === document.activeElement), true);
    assert.equal(await search.evaluate(element => getComputedStyle(element).outlineColor), 'rgb(57, 150, 238)');
    await capture(page, 'canal-1440-escuro');
  }
  assert.deepEqual(errors, []);
  await page.close();
  console.log(`PASS ${size}px — destinos, menção, reações, thread, âncora, teclado/toque, rascunho, gate e retorno por organização.`);
}

async function shellFlow(browser) {
  const page = await browser.newPage({viewport: {width: 1440, height: 920}});
  page.setDefaultTimeout(5000);
  const errors = [];
  page.on('pageerror', error => errors.push(error.message));
  const fixtureOrigin = new URL(base).origin;
  await page.route(url => url.origin !== fixtureOrigin, route => route.abort());
  await page.route('**/vendor/supabase.js', route => route.fulfill({
    contentType: 'text/javascript',
    body: `export const createClient = () => ({auth: {
      onAuthStateChange() {},
      async initialize() { return {error: null}; },
      async getSession() { return {data: {session: {access_token: 'fixture', user: {id: 'pessoa-lia'}}}}; }
    }});`
  }));
  await page.route('**/api/config', route => route.fulfill({json: {
    configured: true, mode: 'supabase', auth: {url: 'https://fixture.invalid', publishable_key: 'fixture'}
  }}));
  await page.route('**/api/session', route => route.fulfill({json: {user: {id: 'pessoa-lia', email: 'lia@example.test'}}}));
  await page.route('**/api/organizations', route => route.fulfill({json: {organizations: [
    {id: pilot, name: 'Doers Studio', role: 'owner', communication_pilot: true},
    {id: blocked, name: 'Estúdio Horizonte', role: 'owner', communication_pilot: true}
  ]}}));
  let moduleDisabled = false;
  await page.route('**/api/communication/context?organization_id=*', route => {
    if (route.request().url().endsWith(contextURL(blocked))) return route.fulfill({json: {
      organization: {id: blocked, name: 'Estúdio Horizonte'}, actor: {id: 'pessoa-lia', name: 'Lia Martins'},
      conversations: [{id: 'canal-geral', name: 'geral', kind: 'channel', topic: 'Canal do Horizonte', members: [], messages: []}]
    }});
    if (moduleDisabled) return route.fulfill({status: 404, json: {detail: {code: 'module_disabled', message: 'Piloto desativado'}}});
    return route.continue();
  });
  await page.route('**/api/agents?*', route => route.fulfill({json: {agents: [{id: 'binding', name: 'Ari'}]}}));
  await page.route('**/api/agents/binding/profiles?*', route => route.fulfill({json: {profiles: [
    {id: 'default', name: 'Ari', visible: true}, {id: 'editorial', name: 'Ari editorial', visible: true}
  ]}}));

  await page.goto(base + '/index.html' + channel);
  await page.getByRole('heading', {name: 'geral', exact: true}).waitFor();
  const agent = page.getByRole('button', {name: /Escolher agente/});
  await agent.click();
  await page.getByRole('option', {name: /Ari editorial/}).click();
  await page.getByRole('heading', {name: 'geral', exact: true}).waitFor();
  assert.match(await agent.getAttribute('aria-label'), /Ari editorial/);
  const siteLink = page.locator('#communication-link');
  assert(await siteLink.isVisible());
  assert.equal(await siteLink.getAttribute('aria-current'), 'page');
  await page.evaluate(() => { window.location.hash = 'organization'; });
  await page.getByRole('heading', {name: 'Organização', exact: true}).waitFor();
  await siteLink.click();
  await page.getByRole('heading', {name: 'geral', exact: true}).waitFor();
  assert.match(await agent.getAttribute('aria-label'), /Ari editorial/);
  const workspace = page.getByRole('button', {name: /Escolher empresa/});
  async function pick(name) {
    await workspace.click();
    await page.getByRole('option', {name}).click();
  }
  const draft = page.getByRole('textbox', {name: 'Mensagem em #geral'});
  await draft.fill('Rascunho no Doers Studio');
  await pick('Estúdio Horizonte');
  await page.getByText('Canal do Horizonte').waitFor();
  assert.equal(await draft.inputValue(), '');
  await page.locator('.comm-side-row[href$="/canal-geral"]').click();
  await draft.fill('Rascunho no Horizonte');
  await page.reload();
  await page.getByText('Canal do Horizonte').waitFor();
  assert.match(await workspace.getAttribute('aria-label'), /Estúdio Horizonte/);
  assert.equal(await draft.inputValue(), 'Rascunho no Horizonte');
  await pick('Doers Studio');
  await location(page, channel);
  await draft.waitFor();
  assert.equal(await draft.inputValue(), 'Rascunho no Doers Studio');
  await pick('Estúdio Horizonte');
  await page.getByText('Canal do Horizonte').waitFor();
  await page.evaluate(() => { window.location.hash = 'organization'; });
  await page.getByRole('heading', {name: 'Organização', exact: true}).waitFor();
  await pick('Doers Studio');
  await page.evaluate(() => { window.location.hash = 'communication/channel/canal-produto'; });
  await page.getByRole('heading', {name: 'produto', exact: true}).waitFor();
  await location(page, '#communication/channel/canal-produto');

  await page.evaluate(() => { window.location.hash = 'organization'; });
  await page.getByRole('heading', {name: 'Organização', exact: true}).waitFor();
  moduleDisabled = true;
  assert(await siteLink.isVisible());
  await siteLink.click();
  await page.getByRole('heading', {name: 'Comunicação indisponível', exact: true}).waitFor();
  assert(await siteLink.isHidden());
  assert.equal(await page.locator('.comm article').count(), 0);
  await pick('Estúdio Horizonte');
  await page.getByText('Canal do Horizonte').waitFor();
  assert(await siteLink.isVisible());
  assert.equal(await draft.inputValue(), 'Rascunho no Horizonte');
  assert.deepEqual(errors, []);
  await page.close();
  console.log('PASS shell Doers — URL explícita, empresa e rascunho após recarga, gate revogado e perfil Hermes.');
}

for (const mobile of [false, true]) {
  const browser = await chromium.launch(launch);
  try {
    await flow(browser, mobile);
  } finally {
    await browser.close();
  }
}

const shellBrowser = await chromium.launch(launch);
try {
  await shellFlow(shellBrowser);
} finally {
  await shellBrowser.close();
}
