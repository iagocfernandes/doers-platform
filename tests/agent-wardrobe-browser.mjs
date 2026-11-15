// Serve the repository locally; supply installed Playwright and Chrome if needed.
import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
import {join} from 'node:path';
const {chromium} = await import(process.env.DOERS_BROWSER_MODULE || 'playwright');
const browser = await chromium.launch({headless:true,...(process.env.DOERS_BROWSER_EXECUTABLE ? {executablePath:process.env.DOERS_BROWSER_EXECUTABLE} : {}),args:['--enable-unsafe-swiftshader']});
try {
 for (const width of [320,390,1470]) {
  const page=await browser.newPage({viewport:{width,height:900},deviceScaleFactor:1});
  const errors=[]; page.on('pageerror', error => errors.push(error.message));
  const capture=async name=>{if(process.env.DOERS_SCREENSHOT_DIR){await mkdir(process.env.DOERS_SCREENSHOT_DIR,{recursive:true});await page.screenshot({path:join(process.env.DOERS_SCREENSHOT_DIR,`${name}-${width}.png`),fullPage:true});}};
  await page.goto((process.env.DOERS_FIXTURE_BASE_URL || 'http://127.0.0.1:8765')+'/tests/agent-wardrobe-fixture/');
  const canvas=page.locator('[data-ae="character-preview"] canvas'); await canvas.waitFor();
  await page.waitForFunction(()=>{const c=document.querySelector('[data-ae="character-preview"] canvas');return c && c.width>0 && c.height>0;});
  assert.equal(await page.locator('[data-category="outfit"]').getAttribute('aria-pressed'),'true');
  const swatchSize=await page.locator('.ae-swatch').first().boundingBox(); assert(swatchSize.width>=30 && swatchSize.height>=30, 'color touch targets are at least 30px');
  await page.locator('[data-appearance-key="outfit"][data-appearance-value="overalls"]').click();
  assert.equal(await page.locator('[data-appearance-key="outfit"][data-appearance-value="overalls"]').getAttribute('aria-pressed'),'true');
  await page.locator('.ae-category-content:not([hidden]) input[type="color"]').last().click();
  await capture('doers-wardrobe-outfits');
  await page.locator('[data-category="hair"]').click();
  assert(await page.locator('[data-appearance-key="hairstyle"][data-appearance-value="long"]').isVisible());
  await page.locator('[data-appearance-key="headwear"][data-appearance-value="cap"]').click();
  await page.locator('[data-category="face"]').click();
  await page.locator('[data-appearance-key="accessory"][data-appearance-value="glasses"]').click();
  await page.locator('[data-appearance-key="beard"][data-appearance-value="full"]').click();
  for (const [key,value] of [['headwear','cap'],['accessory','glasses'],['beard','full']]) assert.equal(await page.locator(`[data-appearance-key="${key}"][data-appearance-value="${value}"]`).getAttribute('aria-pressed'),'true');
  assert.equal(await page.evaluate(()=>window.fixtureCalls.length),0,'editing is a draft');
  await page.locator('[data-view="front"]').click(); await page.waitForTimeout(400); const front=await canvas.screenshot();
  await page.locator('[data-view="back"]').click(); await page.waitForTimeout(400); const back=await canvas.screenshot();
  assert.notDeepEqual(front,back,'back view changes the rendered character');
  await page.locator('[data-view="front"]').click(); await page.waitForTimeout(400);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,`overflow ${width}`);
  assert.deepEqual(errors, [], `page errors at ${width}`);
  await capture('doers-wardrobe-combined');
  await page.locator('[data-ae="save"]').click(); await page.waitForFunction(()=>window.fixtureCalls.length===1);
  const call=await page.evaluate(()=>window.fixtureCalls[0]);
  assert.equal(call.action,'save'); assert.equal(call.payload.changes.appearance.headwear,'cap'); assert.equal(call.payload.changes.appearance.beard,'full'); assert.equal(call.payload.changes.appearance.accessory,'glasses');
  await page.close();
 }
 console.log('PASS: WebGL, views, catalog, independent choices, explicit save, responsive 320/390/1470');
} finally {await browser.close();}
