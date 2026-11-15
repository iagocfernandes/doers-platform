import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
import {join} from 'node:path';
const {chromium}=await import(process.env.DOERS_BROWSER_MODULE||'playwright');
const browser=await chromium.launch({headless:true,...(process.env.DOERS_BROWSER_EXECUTABLE?{executablePath:process.env.DOERS_BROWSER_EXECUTABLE}:{}),args:['--enable-unsafe-swiftshader']});
try {
 for(const width of [1470,390,320]){
  const page=await browser.newPage({viewport:{width,height:1000},deviceScaleFactor:1}),errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  await page.goto((process.env.DOERS_FIXTURE_BASE_URL||'http://127.0.0.1:8870')+'/tests/agent-portrait-fixture/');
  const photo='.ae-profile-heading [data-portrait-rendered] img';
  await page.locator(photo).waitFor();
  const original=await page.locator(photo).getAttribute('src');
  const ana=await page.locator('[data-profile-id="ana"] [data-portrait-rendered] img').getAttribute('src');
  await page.locator('[data-tab="appearance"]').click();await page.locator(photo).waitFor();
  await page.locator('[data-category="hair"]').click();
  await page.locator('[data-appearance-key="hairstyle"][data-appearance-value="bald"]').click();
  await page.waitForFunction(({selector,old})=>{const img=document.querySelector(selector);return img&&img.src!==old;},{selector:photo,old:original});
  const draft=await page.locator(photo).getAttribute('src');
  assert.notEqual(draft,original,'changing appearance updates the portrait immediately');
  assert.equal(await page.evaluate(()=>window.fixtureCalls.length),0,'a draft is not a saved profile');
  assert.equal(await page.locator('[data-profile-id="default"] [data-portrait-rendered] img').getAttribute('src'),original,'saved roster remains unchanged before saving');
  await page.locator('[data-ae="save"]').click();
  await page.waitForFunction(src=>document.querySelector('[data-profile-id="default"] [data-portrait-rendered] img')?.src===src,draft);
  assert.equal(await page.locator('[data-profile-id="ana"] [data-portrait-rendered] img').getAttribute('src'),ana,'one agent appearance never changes another photo');
  await page.waitForFunction(src=>document.querySelector('#agent-picker .shell-picker-trigger [data-portrait-rendered] img')?.src===src,draft);
  assert.equal(await page.locator(photo).getAttribute('src'),draft,'saved header and picker use the same portrait');
  const dimensions=await page.locator(photo).evaluate(img=>[img.naturalWidth,img.naturalHeight]);assert.deepEqual(dimensions,[768,768]);
  const shape=await page.locator('.ae-profile-heading .agent-portrait').evaluate(node=>({radius:getComputedStyle(node).borderRadius,w:node.getBoundingClientRect().width,h:node.getBoundingClientRect().height}));
  assert.equal(shape.radius,'50%');assert(Math.abs(shape.w-shape.h)<1,'portrait frame is a circle');
  assert.equal(await page.locator('.ae-profile-heading canvas, .ae-profile-list canvas, #agent-picker canvas').count(),0,'profile pictures never keep a canvas mounted');
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,`no horizontal overflow at ${width}`);
  assert.deepEqual(errors,[]);
  if(process.env.DOERS_SCREENSHOT_DIR){await mkdir(process.env.DOERS_SCREENSHOT_DIR,{recursive:true});await page.screenshot({path:join(process.env.DOERS_SCREENSHOT_DIR,`updated-portrait-${width}.png`),fullPage:true});}
  await page.close();
 }
 console.log('PASS: real 3D portrait updates from draft to save, picker/roster sync, independent agents, circular 768px photos, no mounted avatar canvas, 1470/390/320 responsive.');
} finally {await browser.close();}
