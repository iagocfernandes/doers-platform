import assert from 'node:assert/strict';
import {mkdir, readFile, rename, writeFile} from 'node:fs/promises';
import {join} from 'node:path';

const {chromium} = await import(process.env.DOERS_BROWSER_MODULE || 'playwright');
const base = process.env.DOERS_PARTITION_FIXTURE_URL || 'http://127.0.0.1:8766';
const file = process.env.DOERS_PARTITION_MANIFEST;
assert(file, 'Provide the manifest of the synthetic partition fixture');
const output = process.env.DOERS_SCREENSHOT_DIR;
const original = JSON.parse(await readFile(file, 'utf8'));
const org = original.pilot_orgs[0];
const channel = '#communication/channel/canal-geral';
const thread = channel + '?thread=msg-roteiro';
let generation = original.generation;

async function configure({enabled = true, missingSocket = false} = {}) {
  const config = structuredClone(original);
  config.generation = ++generation;
  if (!enabled) config.pilot_orgs = config.pilot_orgs.filter(id => id !== org);
  if (missingSocket) config.routes.find(route => route.organization_id === org).socket_path += '.absent';
  await writeFile(file + '.new', JSON.stringify(config), {mode: 0o600});
  await rename(file + '.new', file);
}

async function capture(page, name, width) {
  if (!output) return;
  await mkdir(output, {recursive: true});
  await page.screenshot({path: join(output, `${name}-${width}.png`), animations: 'disabled', scale: 'css'});
}

async function flow(width) {
  const mobile = width === 390;
  const browser = await chromium.launch({
    headless: true, executablePath: process.env.DOERS_BROWSER_EXECUTABLE,
    args: process.env.DOERS_BROWSER_SINGLE_PROCESS === '1' ? ['--single-process', '--in-process-gpu', '--disable-gpu'] : []
  });
  try {
    const page = await browser.newPage({
      viewport: {width, height: mobile ? 844 : 900}, deviceScaleFactor: 1,
      isMobile: mobile, hasTouch: mobile, reducedMotion: 'reduce', colorScheme: 'light'
    });
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    const cmd = target => mobile ? target.tap() : target.click();
    const title = page.getByRole('heading', {name: 'geral', exact: true});
    const snapshot = page.waitForResponse(res => res.url().includes('/api/communication/context') && res.ok());
    await page.goto(base + '/' + channel);
    await title.waitFor();
    const context = await (await snapshot).json();
    assert.equal(context.organization.id, org);
    assert.equal(context.role, 'viewer');
    assert.equal(typeof context.event_cursor, 'string');
    await page.getByText('Você tem acesso somente para leitura.', {exact: true}).waitFor();
    assert.equal(await page.getByRole('button', {name: 'Enviar mensagem'}).count(), 0);
    const geometry = await page.evaluate(() => {
      const rect = selector => document.querySelector(selector).getBoundingClientRect();
      return {overflow: document.documentElement.scrollWidth - innerWidth,
        top: rect('.comm-top').height, search: rect('.comm-search button').height,
        sidebar: rect('.comm-sidebar').width, header: rect('.comm-conversation-head').height,
        tabs: rect('.comm-tabs').height, footer: rect('.comm-reading-state').bottom};
    });
    assert.equal(geometry.overflow, 0);
    assert.equal(geometry.top, 48);
    assert(geometry.footer <= page.viewportSize().height);
    if (!mobile) assert.deepEqual([geometry.search, geometry.sidebar, geometry.header, geometry.tabs], [32, 264, 48, 36]);
    await capture(page, 'canal-leitura', width);
    assert.equal(await page.getByRole('button', {name: 'Criar', exact: true}).count(), 0);

    await cmd(page.getByRole('button', {name: 'Ver membros, 6'}));
    const roster = page.getByRole('dialog', {name: 'Membros da conversa'});
    await roster.getByText('Agente · editorial', {exact: true}).waitFor();
    await roster.getByText('Agente · operacoes', {exact: true}).waitFor();
    await capture(page, 'membros', width);
    await page.keyboard.press('Escape');
    assert(await page.getByRole('button', {name: 'Ver membros, 6'}).evaluate(el => el === document.activeElement));

    await cmd(page.getByRole('button', {name: 'Mais', exact: true}));
    await cmd(page.getByRole('dialog').getByRole('link', {name: 'Diretório'}));
    const directory = page.getByRole('region', {name: 'Diretório'});
    await directory.getByRole('link', {name: /geral Público/}).waitFor();
    await directory.getByRole('link', {name: /criação Privado/}).waitFor();
    await directory.getByRole('link', {name: /entregas-2025 Arquivado/}).waitFor();
    assert.equal(await directory.getByText(/reservado/).count(), 0);
    const directoryBounds = await directory.getByRole('link', {name: /geral Público/}).boundingBox();
    assert(directoryBounds.height >= 44 && directoryBounds.height <= 56);
    await capture(page, 'diretorio', width);
    await cmd(directory.getByRole('link', {name: /criação Privado/}));
    await page.getByRole('heading', {name: 'criação', exact: true}).waitFor();
    await page.locator('.comm-conversation-head').getByText('Privado', {exact: true}).waitFor();

    await page.evaluate(() => { location.hash = '#communication/search?q=entregas'; });
    const search = page.getByRole('region', {name: 'Resultados'});
    const archived = search.getByRole('link', {name: /entregas-2025 Arquivado/});
    await archived.waitFor();
    await capture(page, 'busca', width);
    await cmd(archived);
    await page.locator('.comm-conversation-head').getByText('Arquivado', {exact: true}).waitFor();
    await page.evaluate(hash => { location.hash = hash; }, channel);
    await title.waitFor();


    await cmd(page.getByRole('link', {name: /3 respostas/}));
    const threadPane = page.getByRole('region', {name: 'Thread', exact: true});
    await threadPane.waitFor();
    await threadPane.getByText('Você tem acesso somente para leitura.').waitFor();
    assert.equal(Math.round((await threadPane.boundingBox()).width), mobile ? width : 380);
    assert(page.url().endsWith(thread));
    await capture(page, 'thread-leitura', width);

    const closed = page.waitForResponse(res => res.url().includes('/api/communication/events') && res.status() === 404);
    await configure({enabled: false});
    const rejection = await (await closed).json();
    assert.equal(rejection.detail.code, 'module_disabled');
    await page.getByRole('heading', {name: 'Comunicação indisponível', exact: true}).waitFor();
    assert.equal(await threadPane.count(), 0);
    assert.equal(await title.count(), 0);
    assert(page.url().endsWith(thread));
    await capture(page, 'piloto-revogado', width);

    await configure({missingSocket: true});
    await page.reload();
    await page.getByRole('heading', {name: 'Comunicação temporariamente indisponível'}).waitFor();
    await capture(page, 'servico-indisponivel', width);
    await configure();
    const restored = page.waitForResponse(res => res.url().includes('/api/communication/context') && res.ok());
    await cmd(page.getByRole('button', {name: 'Tentar novamente'}));
    await threadPane.waitFor();
    const fresh = await (await restored).json();
    assert(fresh.gate_generation > context.gate_generation);
    assert.notEqual(fresh.event_cursor, context.event_cursor);
    assert.equal(fresh.conversations.find(item => item.id === 'canal-geral').messages[0].id,
      context.conversations.find(item => item.id === 'canal-geral').messages[0].id);
    assert.deepEqual(errors, []);
    console.log(`${width}px: leitura, thread, revogação durante poll, 503 e recuperação pela mesma partição`);
  } finally {
    await browser.close();
  }
}

try {
  for (const width of [1440, 390]) await flow(width);
} finally {
  await configure();
}
