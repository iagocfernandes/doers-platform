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

  const whatsapp = page.locator('[data-integration=whatsapp]');
  const permissions = page.locator('.wa-access');
  const enabled = permissions.getByRole('checkbox', { name: /Permitir interações/ });
  await whatsapp.waitFor();
  await enabled.waitFor();
  assert.equal(await background('[data-integration=whatsapp]'), darkSurface);
  assert.equal(await background('.wa-access'), darkSurface);
  assert(await enabled.isChecked());
  await screenshot('canais-escuro');

  await page.emulateMedia({ colorScheme: 'light' });
  assert.equal(await background('[data-integration=whatsapp]'), white);
  assert.equal(await background('.wa-access'), white);
  assert(await enabled.isChecked(), 'Appearance change does not modify permissions');
  await screenshot('canais-claro');

  await page.emulateMedia({ colorScheme: 'dark' });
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
  console.log('PASS: system theme changes on sign-in, channels, permissions, workspace, office and Steve; QR contrast and mobile layout.');
} finally {
  await browser.close();
}
