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

const colorScheme = () => page.locator('html').getAttribute('data-color-scheme');
const storedColorScheme = () => page.evaluate(() => localStorage.getItem('doers-color-scheme'));
const changeSystem = async (system, expected = system) => {
  await page.emulateMedia({ colorScheme: system });
  await page.waitForFunction(expected => document.documentElement.dataset.colorScheme === expected, expected);
  assert.equal(
    await page.locator('html').evaluate(element => getComputedStyle(element).colorScheme),
    expected,
    'native controls follow the resolved appearance',
  );
};
const accountToggle = page.locator('#account-toggle');
const appearanceToggle = page.locator('#account-appearance-toggle');
const appearanceCurrent = page.locator('#account-appearance-current');
const appearanceInput = label => page.getByLabel(label, { exact: true });
const openAccountAppearance = async () => {
  await accountToggle.focus();
  await page.keyboard.press('Enter');
  assert.equal(await accountToggle.getAttribute('aria-expanded'), 'true', 'Enter opens the account menu');
  assert.equal(await page.evaluate(() => document.activeElement?.id), 'account-appearance-toggle', 'Appearance is reachable by keyboard');
  await page.keyboard.press('Enter');
  assert.equal(await appearanceToggle.getAttribute('aria-expanded'), 'true', 'Enter opens Appearance');
};
const setAppearance = async (label, value, scheme) => {
  await appearanceInput(label).check();
  assert.equal(await appearanceInput(label).isChecked(), true, `${label} stays selected`);
  assert.equal(await storedColorScheme(), value, `${label} is persisted`);
  assert.equal(await colorScheme(), scheme, `${label} applies immediately`);
  assert.equal(await appearanceToggle.getAttribute('aria-expanded'), 'true', 'selecting an option keeps Appearance open');
  assert.equal(await appearanceCurrent.textContent(), label, 'the account menu names the selected appearance');
};

let connected = true;
let permissionsWrites = 0;
let accessReads = 0;
let nativeAccess = false;
let confirmed = {
  schema_version: 1, enabled: true, public_chat: true, groups: [],
  people: [{ person_id:'admin-fixture', name:'Alex de exemplo', role:'admin', enabled:true,
    resources:[], destinations:[], can_create_tasks:false, can_update_tasks:false, can_send:false }],
};
const addedPerson = { id:'person-fixture', name:'Marina de exemplo', label:'Final 0123' };
const nativeConfirmed = {
  mode: 'native',
  source_state: 'confirmed',
  native: {
    dm_access: 'all', allowed_contacts: null,
    groups_access: 'all', allowed_groups: null,
    group_trigger: 'mention_reply_command', owner_messages: true,
    observe_unmentioned: 'unverified', reaction: 'all_addressed', reaction_groups: null,
    tools_access: 'agent_tools', toolset_names: ['fixture-tools'], per_sender_roles: false,
  },
  capabilities: { managed: false, can_edit: false, hot_reload: false },
};

try {
  await page.route('**/*', async route => {
    const url = new URL(route.request().url());
    if (url.origin !== base.origin) return route.abort();
    if (url.pathname.endsWith('/integrations') && connected) {
      const fixture = await route.fetch();
      const payload = await fixture.json();
      payload.integrations = payload.integrations.map(row => row.id === 'whatsapp'
        ? { ...row, state:'connected', can_connect:false, can_disconnect:!nativeAccess, connected_number:'+5521990000123' }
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
    if (nativeAccess) return route.fulfill({ json: {
      ...nativeConfirmed,
      observed_at: new Date().toISOString(),
      organization_id: url.searchParams.get('organization_id'),
      agent_id: url.pathname.split('/')[3],
      profile_id: url.searchParams.get('profile_id'),
    } });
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
  assert.equal(await storedColorScheme(), null, 'Following the system is the implicit default');
  assert.equal(await colorScheme(), 'dark', 'the default follows the initial dark system preference');
  await openAccountAppearance();
  assert.equal(await appearanceCurrent.textContent(), 'Seguir o sistema');
  assert.equal(await appearanceInput('Seguir o sistema').isChecked(), true);
  await appearanceToggle.press('Tab');
  assert.equal(await page.evaluate(() => document.activeElement?.value), 'system', 'Tab lands on the selected native radio');
  await page.keyboard.press('ArrowRight');
  assert.equal(await appearanceInput('Claro').isChecked(), true, 'native radio arrows choose the next option');
  assert.equal(await colorScheme(), 'light', 'keyboard radio selection applies immediately');
  assert.equal(await storedColorScheme(), 'light', 'keyboard selection persists');
  await page.keyboard.press('Tab');
  assert.equal(await page.evaluate(() => document.activeElement?.id), 'sign-out', 'Tab can leave the radio group');
  await page.keyboard.press('Shift+Tab');
  assert.equal(await page.evaluate(() => document.activeElement?.value), 'light', 'Shift+Tab returns to the newly selected radio');
  await page.keyboard.press('Escape');
  assert.equal(await appearanceToggle.getAttribute('aria-expanded'), 'false', 'Escape closes Appearance');
  assert.equal(await page.evaluate(() => document.activeElement?.id), 'account-appearance-toggle', 'Escape restores focus to Appearance');
  await page.keyboard.press('Escape');
  assert.equal(await accountToggle.getAttribute('aria-expanded'), 'false', 'second Escape closes the account menu');
  assert.equal(await page.evaluate(() => document.activeElement?.id), 'account-toggle', 'second Escape restores focus to the account button');

  await openAccountAppearance();
  await setAppearance('Escuro', 'dark', 'dark');
  await changeSystem('light', 'dark');
  assert.equal(await colorScheme(), 'dark', 'explicit dark takes precedence over a light system');
  await screenshot('aparencia-desktop');
  await page.keyboard.press('Escape');
  await page.keyboard.press('Escape');
  for (const area of ['connections', 'work', 'integrations']) {
    await open(area);
    assert.equal(await background('body'), darkPage, `explicit dark wins in ${area} when the system is light`);
    if (area === 'connections') {
      await enabled.waitFor();
      assert.equal(await background('[data-integration=whatsapp]'), darkSurface, 'explicit dark wins in Canais when the system is light');
      assert.equal(await background('.wa-controls'), darkSurface, 'explicit dark keeps the Canais permission surface dark');
    }
    if (area === 'work') await page.waitForFunction(expected => {
      const workspace = document.querySelector('.wk');
      return workspace && getComputedStyle(workspace).backgroundColor === expected;
    }, darkPage);
  }
  await open('office');
  await page.locator('[data-ol=navigation]').click();
  await page.locator('body.office-nav-open').waitFor({ state: 'attached' });
  assert.equal(await background('.ol-topbar'), darkSurface, 'explicit dark wins in the Office when the system is light');
  await page.locator('#office-navigation-close').click();
  await open('connections');
  await page.locator('.pa-launcher').click();
  await page.locator('.pa-drawer').waitFor();
  assert.equal(await background('.pa-drawer'), darkSurface, 'explicit dark wins in Steve when the system is light');
  await page.getByRole('button', { name: 'Fechar assistente Steve' }).click();
  await page.reload();
  await whatsapp.waitFor();
  assert.equal(await appearanceInput('Escuro').isChecked(), true, 'dark selection survives reload');
  assert.equal(await colorScheme(), 'dark', 'saved dark selection is restored on reload');

  await openAccountAppearance();
  await setAppearance('Claro', 'light', 'light');
  await changeSystem('dark', 'light');
  assert.equal(await colorScheme(), 'light', 'explicit light takes precedence over a dark system');
  await page.reload();
  await whatsapp.waitFor();
  assert.equal(await appearanceInput('Claro').isChecked(), true, 'light selection survives reload');
  assert.equal(await colorScheme(), 'light', 'saved light selection is restored on reload');
  for (const area of ['connections', 'work', 'integrations']) {
    await open(area);
    assert.equal(await background('body'), white, `explicit light wins in ${area} when the system is dark`);
    if (area === 'connections') {
      await enabled.waitFor();
      assert.equal(await background('[data-integration=whatsapp]'), white, 'explicit light wins in Canais when the system is dark');
      assert.equal(await background('.wa-controls'), white, 'explicit light keeps the Canais permission surface light');
    }
    if (area === 'work') await page.waitForFunction(expected => {
      const workspace = document.querySelector('.wk');
      return workspace && getComputedStyle(workspace).backgroundColor === expected;
    }, white);
  }
  await open('office');
  await page.locator('[data-ol=navigation]').click();
  await page.locator('body.office-nav-open').waitFor({ state: 'attached' });
  assert.equal(await background('.ol-topbar'), white, 'explicit light wins in the Office when the system is dark');
  await page.locator('#office-navigation-close').click();
  await open('connections');
  await page.locator('.pa-launcher').click();
  await page.locator('.pa-drawer').waitFor();
  assert.equal(await background('.pa-drawer'), 'rgb(253, 253, 253)', 'explicit light wins in Steve when the system is dark');
  await page.getByRole('button', { name: 'Fechar assistente Steve' }).click();

  await openAccountAppearance();
  await setAppearance('Seguir o sistema', 'system', 'dark');
  await changeSystem('light');
  assert.equal(await colorScheme(), 'light', 'system selection reacts while the app remains open');
  await page.reload();
  await whatsapp.waitFor();
  assert.equal(await appearanceInput('Seguir o sistema').isChecked(), true, 'system selection survives reload');
  assert.equal(await colorScheme(), 'light', 'saved system selection restores the current system appearance');

  await changeSystem('dark');
  await enabled.waitFor();
  assert.match(await whatsapp.innerText(), /\+55 21 99000-0123/);
  assert.equal(await background('[data-integration=whatsapp]'), darkSurface);
  assert.equal(await background('.wa-controls'), darkSurface);
  assert(await enabled.isChecked());
  assert(await save.isDisabled());
  await screenshot('canais-escuro');

  await changeSystem('light');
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

  await changeSystem('dark');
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
  await changeSystem('light');
  for (const selector of ['.ol-topbar', '.pa-launcher']) {
    assert.equal(await background(selector), white, selector);
  }
  assert.notEqual(await background('.sidebar'), darkSurface);
  await page.locator('#office-navigation-close').click();

  await open('connections');
  await whatsapp.waitFor();
  await page.locator('.pa-launcher').click();
  await page.locator('.pa-drawer').waitFor();
  await changeSystem('dark');
  assert.equal(await background('.pa-drawer'), darkSurface);
  await changeSystem('light');
  assert.equal(await background('.pa-drawer'), 'rgb(253, 253, 253)');

  await page.reload();
  await whatsapp.waitFor();
  await page.setViewportSize({ width: 390, height: 844 });
  await changeSystem('dark');
  assert.equal(await background('[data-integration=whatsapp]'), darkSurface);
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
  await enabled.waitFor();
  await screenshot('canais-celular-escuro');
  await visitors.click();
  await save.click();
  await page.getByText(/Valem nas próximas mensagens/).waitFor();
  assert.equal(confirmed.public_chat, true);
  await page.locator('#mobile-menu').click();
  await page.locator('#sidebar.open').waitFor();
  await openAccountAppearance();
  const mobileMenu = await page.locator('#account-menu').boundingBox();
  const mobileAppearance = await page.locator('#account-appearance-options').boundingBox();
  assert(mobileMenu && mobileAppearance, 'mobile account and Appearance popups are rendered');
  assert(mobileMenu.x >= 0 && mobileMenu.x + mobileMenu.width <= 390, 'mobile account popup stays inside the viewport');
  assert(mobileMenu.y >= 0 && mobileMenu.y + mobileMenu.height <= 844, 'mobile account popup fits vertically');
  assert(mobileAppearance.x >= 0 && mobileAppearance.x + mobileAppearance.width <= 390, 'mobile Appearance popup stays inside the viewport');
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'mobile Appearance popup does not cause horizontal overflow');
  await screenshot('aparencia-mobile');
  await page.locator('#account-appearance-options').getByText('Claro', { exact: true }).click();
  assert(await appearanceInput('Claro').isChecked(), 'the mobile option label selects its radio');
  assert.equal(await background('[data-integration=whatsapp]'), white, 'appearance also applies from the mobile menu');

  // A connected native runtime exposes the same Canais layout, but never fabricates editable or voice permissions.
  nativeAccess = true;
  await page.evaluate(() => localStorage.setItem('doers-color-scheme', 'system'));
  await page.setViewportSize({ width: 1440, height: 1000 });
  await page.reload();
  await whatsapp.waitFor();
  const nativeChannel = page.locator('.channels-page');
  const nativeHeadings = nativeChannel.locator('.wa-heading');
  const nativeRefresh = nativeChannel.getByRole('button', { name: 'Atualizar consulta', exact: true });
  const nativeSurfaces = nativeChannel.locator('.wa-controls, .wa-summary, .wa-readonly-rows:not(.wa-controls)');
  await nativeChannel.locator('.wa-summary').waitFor();
  assert.deepEqual(await nativeHeadings.allTextContents(), ['Atendimento', 'Em vigor', 'Acessos do WhatsApp']);
  assert.equal(await nativeSurfaces.count(), 3, 'native sections reuse the Canais surfaces');
  assert.equal(await nativeChannel.getByRole('switch').count(), 0, 'native rules cannot be toggled');
  assert.equal(await nativeChannel.locator('input, select, textarea').count(), 0, 'native rules expose no editable fields');
  assert.equal(await nativeChannel.getByRole('button', { name: 'Salvar permissões' }).count(), 0, 'native rules cannot be saved');
  assert.equal(await nativeChannel.getByRole('button', { name: /Adicionar |Editar / }).count(), 0, 'native rules expose no access editor');
  assert.equal(await nativeRefresh.count(), 1, 'native rules offer one consultation refresh');
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'native Canais has no desktop overflow');
  assert.match(await nativeChannel.locator('.wa-summary').innerText(), /Notas de voz\s+Não informado/);
  assert.doesNotMatch(await nativeChannel.locator('.wa-summary').innerText(), /até 1 min/,
    'native rules do not claim a voice-note grant without native evidence');
  await nativeChannel.getByRole('button', { name: 'Grupos', exact: true }).click();
  assert.equal(await nativeChannel.getByRole('button', { name: 'Grupos', exact: true }).getAttribute('aria-pressed'), 'true');
  assert.equal(await nativeChannel.getByRole('button', { name: 'Pessoas', exact: true }).getAttribute('aria-pressed'), 'false');
  const nativeReadsBeforeRefresh = accessReads;
  const nativeWritesBeforeRefresh = permissionsWrites;
  const observedBeforeRefresh = await nativeChannel.locator('time').getAttribute('datetime');
  await nativeRefresh.click();
  await page.waitForFunction(previous => {
    const timestamp = document.querySelector('.channels-page time');
    return timestamp && timestamp.dateTime !== previous;
  }, observedBeforeRefresh);
  assert.equal(accessReads, nativeReadsBeforeRefresh + 1, 'native refresh consults the service once');
  assert.equal(permissionsWrites, nativeWritesBeforeRefresh, 'native refresh never writes permissions');

  await changeSystem('dark');
  for (const surface of ['.wa-controls', '.wa-summary', '.wa-rows']) {
    const selector = surface === '.wa-rows' ? '.wa-readonly-rows:not(.wa-controls)' : surface;
    assert.equal(await background(selector), darkSurface, `native ${surface} follows dark system appearance`);
  }
  await screenshot('canais-nativo-desktop-escuro');
  await changeSystem('light');
  for (const surface of ['.wa-controls', '.wa-summary', '.wa-rows']) {
    const selector = surface === '.wa-rows' ? '.wa-readonly-rows:not(.wa-controls)' : surface;
    assert.equal(await background(selector), white, `native ${surface} follows light system appearance`);
  }
  await screenshot('canais-nativo-desktop-claro');
  await page.setViewportSize({ width: 390, height: 844 });
  await changeSystem('dark');
  assert.deepEqual(await nativeHeadings.allTextContents(), ['Atendimento', 'Em vigor', 'Acessos do WhatsApp']);
  assert.equal(await background('.wa-summary'), darkSurface, 'native summary remains dark on a narrow viewport');
  assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), 'native Canais has no narrow-screen overflow');
  await screenshot('canais-nativo-celular-escuro');
  console.log('PASS: appearance preference and system precedence, published permissions and drafts, accessible dialogs, connection and QR states, workspace, office and mobile.');
} finally {
  await browser.close();
}
