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
const whatsapp = page.locator('[data-integration=whatsapp]');
const permissions = page.locator('.wa-access');
const enabled = permissions.getByRole('checkbox', { name: /Permitir interações/ });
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

try {
  await page.route('**/*', route => {
    const url = new URL(route.request().url());
    if (url.origin !== base.origin) return route.abort();
    if (!url.pathname.endsWith('/whatsapp/access')) return route.continue();
    assert.equal(route.request().method(), 'GET');
    return route.fulfill({ json: {
      organization_id: url.searchParams.get('organization_id'),
      agent_id: url.pathname.split('/')[3],
      profile_id: url.searchParams.get('profile_id'),
      revision: '1',
      policy: { schema_version: 1, enabled: true, public_chat: true, people: [], groups: [] },
      people_catalog: [], groups_catalog: [], resources_catalog: [],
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
      assert.equal(await background('.wa-access'), darkSurface, 'explicit dark keeps the Canais permission surface dark');
    }
    if (area === 'work') assert.equal(await background('.wk'), darkPage, 'explicit dark wins in the Workspace surface when the system is light');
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
      assert.equal(await background('.wa-access'), white, 'explicit light keeps the Canais permission surface light');
    }
    if (area === 'work') assert.equal(await background('.wk'), white, 'explicit light wins in the Workspace surface when the system is dark');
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

  // Keep the original channel/QR assertions on the system-following setting.
  await changeSystem('dark');
  await enabled.waitFor();
  assert.equal(await background('[data-integration=whatsapp]'), darkSurface);
  assert.equal(await background('.wa-access'), darkSurface);
  assert(await enabled.isChecked());
  await screenshot('canais-escuro');

  await changeSystem('light');
  assert.equal(await background('[data-integration=whatsapp]'), white);
  assert.equal(await background('.wa-access'), white);
  assert(await enabled.isChecked(), 'Appearance change does not modify permissions');
  await screenshot('canais-claro');

  await changeSystem('dark');
  await whatsapp.getByRole('button', { name: 'Conectar', exact: true }).click();
  await page.locator('.tenant-integration-qr img').waitFor();
  assert.equal(await background('.tenant-integration-qr img'), white);
  await whatsapp.getByRole('button', { name: /Cancelar|Desconectar/ }).click();
  await page.locator('.tenant-integration-qr img').waitFor({ state: 'hidden' });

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
  console.log('PASS: appearance options, keyboard, persistence, system changes and precedence on sign-in, Channels, Workspace, Office and Steve; QR contrast, permissions, desktop and mobile.');
} finally {
  await browser.close();
}
