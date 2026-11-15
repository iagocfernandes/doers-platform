import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
import {join} from 'node:path';
const {chromium}=await import(process.env.DOERS_BROWSER_MODULE || 'playwright');
const browser=await chromium.launch({headless:true,...(process.env.DOERS_BROWSER_EXECUTABLE?{executablePath:process.env.DOERS_BROWSER_EXECUTABLE}:{}),args:['--enable-unsafe-swiftshader']});
try {
 for(const width of [1470,390,320]){
  const page=await browser.newPage({viewport:{width,height:1000},deviceScaleFactor:1}),errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  const capture=async name=>{if(process.env.DOERS_SCREENSHOT_DIR){await mkdir(process.env.DOERS_SCREENSHOT_DIR,{recursive:true});await page.screenshot({path:join(process.env.DOERS_SCREENSHOT_DIR,`${name}-${width}.png`),fullPage:true});}};
  await page.goto((process.env.DOERS_FIXTURE_BASE_URL || 'http://127.0.0.1:8765')+'/tests/agent-guided-fixture/');
  await page.locator('.agent-setup-guide').waitFor();
  assert.equal(await page.evaluate(()=>window.guideCalls.length),0);
  await capture('guided-initial');
  await page.locator('.agent-setup-guide textarea').fill('Quero organizar os pedidos dos clientes e ajudar no atendimento.');
  await page.locator('.asg-send').click();await page.locator('[data-asg="apply"]').waitFor();
  assert.equal(await page.locator('[name="name"]').inputValue(),'');
  await page.locator('[data-asg="apply"]').click();
  assert.equal(await page.locator('[name="name"]').inputValue(),'Clara');
  assert.equal(await page.evaluate(()=>window.fixtureCalls.length),0);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,`no overflow at ${width}`);
  await capture('guided-proposal');
  await page.locator('[data-ae="save"]').click();
  assert.equal(await page.evaluate(()=>window.fixtureCalls.filter(c=>c.action==='create').length),1);
  assert.deepEqual(errors,[]);
  await page.close();
 }
 console.log('PASS: guided creation at 1470/390/320, no automatic calls or writes, explicit apply and create, no browser errors or horizontal overflow.');
} finally {await browser.close();}
