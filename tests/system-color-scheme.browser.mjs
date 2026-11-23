// Run against scripts/serve-tenant-fixture.py with fictional data only.
import assert from 'node:assert/strict';
import { mkdir } from 'node:fs/promises';

const { chromium } = await import(process.env.DOERS_BROWSER_MODULE || 'playwright');
const base = new URL(process.env.DOERS_FIXTURE_BASE_URL || 'http://127.0.0.1:4201');
assert.equal(base.hostname, '127.0.0.1', 'Use the loopback fixture');
const browser = await chromium.launch({
  headless: true,
  executablePath: process.env.DOERS_BROWSER_EXECUTABLE,
});
const page = await browser.newPage({
  viewport: { width: 1440, height: 1000 },
  colorScheme: 'dark',
  reducedMotion: 'reduce',
});
const screenshots = process.env.DOERS_SCREENSHOT_DIR;
const white = 'rgb(255, 255, 255)';
const darkPage = 'rgb(25, 25, 25)';
const darkSurface = 'rgb(32, 32, 32)';
const background = selector => page.locator(selector).first().evaluate(
  node => getComputedStyle(node).backgroundColor,
);
const open = async area => {
  await page.evaluate(area => { location.hash = area; }, area);
  await page.waitForFunction(area => document.body.dataset.area === area, area);
};
const screenshot = async name => {
  if (screenshots) {
    await mkdir(screenshots, { recursive: true });
    await page.screenshot({ path: screenshots + '/' + name + '.png' });
  }
};

let connected = true;
let permissionsWrites = 0;
let accessReads = 0;
let confirmed = {
  schema_version: 1, enabled: true, public_chat: true, groups: [],
  people: [{ person_id:'admin-fixture', name:'Alex de exemplo', role:'admin', enabled:true,
    resources:[], destinations:[], can_create_tasks:false, can_update_tasks:false, can_send:false }],
};
const addedPerson = { id:'person-fixture', name:'Marina de exemplo', label:'Final 0123' };

try {
  await page.route('**/*', async route => {
    const url = new URL(route.request().url());
    if (url.origin !== base.origin) return route.abort();
    if (url.pathname.endsWith('/integrations') && connected) {
      const fixture = await route.fetch();
      const payload = await fixture.json();
      payload.integrations = payload.integrations.map(row => row.id === 'whatsapp'
        ? { ...row, state:'connected', can_connect:false, can_disconnect:true, connected_number:'+5521990000123' }
        : row);
      return route.fulfill({ response:fixture, json:payload });
    }
    if (url.pathname.endsWith('/integrations/whatsapp/disconnect')) connected=false;
    if (!url.pathname.endsWith('/whatsapp/access')) return route.continue();
    if (route.request().method() === 'PUT') {
      const body = route.request().postDataJSON();
      assert.equal(body.revision, String(permissionsWrites+1));
      assert.match(body.idempotency_key, /^[0-9a-f-]{36}$/);
      permissionsWrites++;
      confirmed = body.policy;
    } else {
      accessReads++;
    }
    return route.fulfill({ json: {
      organization_id: url.searchParams.get('organization_id'),
      agent_id: url.pathname.split('/')[3],
      profile_id: url.searchParams.get('profile_id'),
      revision: String(permissionsWrites+1),
      policy: confirmed,
      people_catalog: [addedPerson], groups_catalog: [{id:'group-fixture', name:'Operações'}],
      resources_catalog: [{id:'task-fixture', title:'Revisar campanha'}],
      capabilities: { runtime_ready: true, managed: true, can_edit: true,
        hot_reload: true, voice_notes: true, public_voice_notes: true },
      observed_at: new Date().toISOString(),
    } });
  });

  await page.goto(new URL('/#connections', base).href);
  await page.locator('input[type=email]').fill('operator@example.test');
  await page.locator('input[type=password]').fill('Fixture-Only-123');
  assert.equal(await background('body'), darkPage, 'Dark sign-in screen');
  await page.locator('form:has(input[type=password]) button[type=submit]').click();

  const whatsapp = page.locator('[data-integration=whatsapp]');
  const enabled = page.getByRole('switch', { name: 'Respostas do Steve' });
  const visitors = page.getByRole('switch', { name: 'Conversas com visitantes' });
  const summary = page.locator('.wa-summary');
  const save = page.getByRole('button', { name: 'Salvar permissões' });
  await whatsapp.waitFor();
  await enabled.waitFor();
  assert.match(await whatsapp.innerText(), /\+55 21 99000-0123/);
  assert.equal(await background('[data-integration=whatsapp]'), darkSurface);
  assert.equal(await background('.wa-controls'), darkSurface);
  assert(await enabled.isChecked());
  assert(await save.isDisabled());
  await screenshot('canais-escuro');

  await page.emulateMedia({ colorScheme: 'light' });
  assert.equal(await background('[data-integration=whatsapp]'), white);
  assert.equal(await background('.wa-controls'), white);
  assert(await enabled.isChecked(), 'Appearance change does not modify permissions');
  await screenshot('canais-claro');

  await enabled.click();
  assert(await visitors.isDisabled());
  assert.match(await summary.innerText(), /Qualquer pessoa/);
  assert.equal(permissionsWrites, 0, 'Draft never sends an update');
  await page.getByRole('button',{name:'Descartar'}).click();
  assert(await enabled.isChecked());
  await visitors.click();
  assert.match(await summary.innerText(), /Qualquer pessoa/);
  await screenshot('canais-alteracoes-pendentes');
  await save.click();
  await page.getByText(/Valem nas próximas mensagens/).waitFor();
  assert.match(await summary.innerText(), /Contatos autorizados/);
  assert(await save.isDisabled());
  assert.equal(permissionsWrites, 1);

  await page.getByRole('button',{name:'Adicionar pessoa'}).click();
  let dialog = page.getByRole('dialog',{name:'Adicionar pessoa'});
  await dialog.getByRole('searchbox').fill('0123');
  await dialog.getByRole('radio',{name:/Marina de exemplo/}).click();
  await dialog.getByRole('button',{name:'Continuar'}).click();
  const accessRow = page.getByRole('button',{name:/Marina de exemplo/});
  assert(await accessRow.evaluate(node=>node===document.activeElement));
  await accessRow.click();
  dialog = page.getByRole('dialog',{name:'Editar pessoa'});
  await dialog.getByLabel('Nome da pessoa').fill('Alteração descartada');
  await page.keyboard.press('Escape');
  assert(await accessRow.evaluate(node=>node===document.activeElement));
  assert.match(await accessRow.innerText(), /Marina de exemplo/);
  await accessRow.click();
  dialog = page.getByRole('dialog',{name:'Editar pessoa'});
  await dialog.getByLabel('Papel no WhatsApp').selectOption('member');
  await dialog.getByLabel('Revisar campanha').check();
  await dialog.getByRole('button',{name:'Concluir'}).click();
  await save.click();
  await page.getByText(/Valem nas próximas mensagens/).waitFor();
  assert.deepEqual(confirmed.people.find(person=>person.person_id===addedPerson.id).resources,['task-fixture']);

  await page.emulateMedia({ colorScheme: 'dark' });
  const options = whatsapp.locator('summary');
  await options.click();
  await page.keyboard.press('Escape');
  assert.equal(await whatsapp.locator('details[open]').count(), 0);
  await options.click();
  await whatsapp.getByRole('button', { name: /Desconectar WhatsApp/ }).click();
  const disconnect = page.getByRole('dialog', {name:'Desconectar WhatsApp?'});
  await disconnect.getByRole('button', {name:'Cancelar',exact:true}).click();
  assert(await options.evaluate(node=>node===document.activeElement));
  await options.click();
  await whatsapp.getByRole('button', { name: /Desconectar WhatsApp/ }).click();
  await disconnect.getByRole('button', {name:'Desconectar',exact:true}).click();
  await page.getByText('WhatsApp desconectado',{exact:true}).waitFor();
  assert.equal(await enabled.count(),0);
  const readsBeforeQr = accessReads;
  await whatsapp.getByRole('button', { name: 'Conectar WhatsApp', exact: true }).click();
  const qr = page.locator('.tenant-channel-qr-dialog img');
  await qr.waitFor();
  assert.equal(await background('.tenant-channel-qr-dialog img'), white);
  await page.keyboard.press('Escape');
  await qr.waitFor({state:'hidden'});
  assert.equal(accessReads, readsBeforeQr);
  // The fake runtime becomes connected when the pairing completes.
  connected = true;

  for (const area of ['integrations', 'work', 'overview', 'team']) {
    await open(area);
    assert.equal(await background('body'), darkPage, area);
    assert.equal(await background('.sidebar'), darkSurface, area);
    assert.equal(await background('.topbar'), darkPage, area);
  }

  await open('office');
  await page.locator('[data-ol=navigation]').click();
  await page.locator('body.office-nav-open').waitFor({ state: 'attached' });
  await page.locator('.sidebar').waitFor();
  for (const selector of ['.sidebar', '.ol-topbar', '.ol-map-tools', '.ol-dock', '.pa-launcher']) {
    assert.equal(await background(selector), darkSurface, selector);
  }
  await screenshot('escritorio-escuro');
  await page.emulateMedia({ colorScheme: 'light' });
  for (const selector of ['.ol-topbar', '.pa-launcher']) {
    assert.equal(await background(selector), white, selector);
  }
  assert.notEqual(await background('.sidebar'), darkSurface);
  await page.locator('#office-navigation-close').click();

  await open('connections');
  await whatsapp.waitFor();
  await page.locator('.pa-launcher').click();
  await page.locator('.pa-drawer').waitFor();
  await page.emulateMedia({ colorScheme: 'dark' });
  assert.equal(await background('.pa-drawer'), darkSurface);
  await page.emulateMedia({ colorScheme: 'light' });
  assert.equal(await background('.pa-drawer'), 'rgb(253, 253, 253)');

  await page.reload();
  await whatsapp.waitFor();
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ colorScheme: 'dark' });
  assert.equal(await background('[data-integration=whatsapp]'), darkSurface);
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await enabled.waitFor();
  await screenshot('canais-celular-escuro');
  await visitors.click();
  await save.click();
  await page.getByText(/Valem nas próximas mensagens/).waitFor();
  assert.equal(confirmed.public_chat, true);
  console.log('PASS: both themes, published permissions and drafts, accessible dialogs, connection and QR states, workspace, office and mobile.');
} finally {
  await browser.close();
}
