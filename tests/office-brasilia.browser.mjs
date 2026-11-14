import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import {mkdir,writeFile} from 'node:fs/promises';
import {resolve} from 'node:path';
const {chromium}=await import(process.env.OFFICE_PLAYWRIGHT_MODULE || '../../office-day-night/qa-tools/node_modules/playwright/index.mjs');
const url=new URL(process.env.OFFICE_FIXTURE_URL || 'http://127.0.0.1:4199/');
const out=resolve(process.env.OFFICE_EVIDENCE_DIR || 'test-results/office-time');await mkdir(out,{recursive:true});
const browser=await chromium.launch({headless:true,args:['--no-sandbox','--use-angle=swiftshader','--enable-unsafe-swiftshader']});
const report={status:'running',browser:browser.version(),checks:[],contexts:[],pageErrors:[],consoleErrors:[],externalRequests:[]};
const pass=name=>{report.checks.push({name,status:'passed'});console.log('PASS',name);};
function instrument(){
  const RealDate=Date;window.__wall=RealDate.parse('2026-11-14T10:30:00Z');
  window.Date=class extends RealDate{constructor(...args){super(...(args.length?args:[window.__wall]));}static now(){return window.__wall;}};
  window.__gpu={colors:{},clearColor:null,geolocationCalls:0};
  // Observe actual shader light uniforms and clear color, without changing app modules.
  const proto=WebGL2RenderingContext.prototype,names=new WeakMap();
  const lookup=proto.getUniformLocation;
  proto.getUniformLocation=function(program,name){const location=lookup.call(this,program,name);if(location)names.set(location,name);return location;};
  for(const method of ['uniform3f','uniform3fv']){
    const original=proto[method];
    proto[method]=function(location,...args){
      const name=names.get(location);
      if(name&&(/Lights\[.*\]\.(color|skyColor|groundColor)$/.test(name)||name==='ambientLightColor'))window.__gpu.colors[name]=method==='uniform3fv'?Array.from(args[0]):args;
      return original.call(this,location,...args);
    };
  }
  const clearColor=proto.clearColor;
  proto.clearColor=function(...args){window.__gpu.clearColor=args;return clearColor.apply(this,args);};
  for(const name of ['getCurrentPosition','watchPosition'])Object.defineProperty(navigator.geolocation,name,{configurable:true,value:()=>{window.__gpu.geolocationCalls++;throw Error('No geolocation allowed in QA');}});
}
async function collect(page,label){
  await page.waitForFunction(()=>Object.keys(__gpu.colors).length>=5&&__gpu.clearColor);
  await page.waitForTimeout(300);
  const state=await page.evaluate(()=>({readout:document.querySelector('.ol-time-readout').textContent,summary:document.querySelector('.ol-time-summary').textContent,gpu:__gpu,deviceZone:Intl.DateTimeFormat().resolvedOptions().timeZone}));
  assert.equal(state.gpu.geolocationCalls,0);
  const image=await page.locator('canvas.ol3d-canvas').screenshot();
  state.canvasSHA256=createHash('sha256').update(image).digest('hex');
  await writeFile(resolve(out,`${label}-canvas.png`),image);
  await page.screenshot({path:resolve(out,`${label}.png`)});
  return state;
}
try{
  for(const device of ['desktop','mobile']){
    const pair=[];
    for(const timezoneId of ['UTC','Asia/Tokyo']){
      const context=await browser.newContext({viewport:device==='desktop'?{width:1440,height:900}:{width:390,height:844},isMobile:device==='mobile',hasTouch:device==='mobile',deviceScaleFactor:1,reducedMotion:'reduce',timezoneId});
      await context.addInitScript(instrument);
      await context.route('**/*',route=>{const target=new URL(route.request().url());if(target.origin!==url.origin){report.externalRequests.push(target.href);return route.abort();}return route.continue();});
      const page=await context.newPage();page.on('pageerror',e=>report.pageErrors.push(e.message));page.on('console',msg=>{if(msg.type()==='error')report.consoleErrors.push(msg.text());});
      await page.goto(url.href);await page.waitForFunction(()=>document.querySelector('.ol-stage')?.dataset.renderer==='3d');
      await page.locator('.ol-time-controls summary').click();
      assert.equal(await page.locator('.ol-time-mode option:checked').textContent(),'Automático (Brasília)');
      const label=`brasilia-${device}-${timezoneId.replace('/','-')}`;
      const morning=await collect(page,`${label}-auto-morning`);assert.equal(morning.readout,'Manhã · 07:30 BRT · Brasília');
      assert.equal(morning.summary,'Automático (Brasília)');assert.equal(morning.deviceZone,timezoneId);
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
      const oldColor=JSON.stringify(morning.gpu.clearColor);
      await page.evaluate(()=>{window.__wall=Date.parse('2026-11-15T01:15:00Z');document.dispatchEvent(new Event('visibilitychange'));});
      await page.waitForFunction(old=>JSON.stringify(__gpu.clearColor)!==old,oldColor);
      const night=await collect(page,`${label}-auto-night`);assert.equal(night.readout,'Noite · 22:15 BRT · Brasília');
      assert.notDeepEqual(morning.gpu.clearColor,night.gpu.clearColor);
      assert.notDeepEqual(morning.gpu.colors,night.gpu.colors);
      const pointKey='pointLights[0].color';
      assert(morning.gpu.colors[pointKey]&&night.gpu.colors[pointKey],'actual point-light shader uniform observed');
      assert(night.gpu.colors[pointKey][0]>morning.gpu.colors[pointKey][0],'warm interior actually increases at night');
      // Native day/night/preview controls remain functional in all four contexts.
      await page.locator('.ol-time-mode').selectOption('day');assert.match(await page.locator('.ol-time-readout').textContent(),/14:00 · prévia/);
      await page.locator('.ol-time-mode').selectOption('night');assert.match(await page.locator('.ol-time-readout').textContent(),/22:00 · prévia/);
      await page.locator('.ol-time-mode').selectOption('preview');await page.locator('.ol-time-hour').fill('18.5');await page.locator('.ol-time-hour').dispatchEvent('input');assert.match(await page.locator('.ol-time-readout').textContent(),/18:30/);
      // Browser migration of a legacy automatic preference, ignoring old Tokyo metadata.
      await page.evaluate(()=>{localStorage.removeItem('doers-office-lighting-v2');localStorage.setItem('doers-office-lighting-v1',JSON.stringify({version:1,mode:'auto',hour:18.5,timeZone:'Asia/Tokyo'}));});
      await page.reload();await page.waitForFunction(()=>document.querySelector('.ol-stage')?.dataset.renderer==='3d');
      assert.match(await page.locator('.ol-time-readout').textContent(),/07:30 BRT/);
      assert.deepEqual(await page.evaluate(()=>JSON.parse(localStorage.getItem('doers-office-lighting-v2'))),{version:2,mode:'auto',hour:18.5});
      const result={device,timezoneId,morning,night};report.contexts.push(result);pair.push(result);
      pass(`${device}-${timezoneId}-auto-real-GPU-day-night-preview-legacy-migration`);
      await page.evaluate(()=>__fixture.destroy());await context.close();
    }
    for(const period of ['morning','night']){
      assert.equal(pair[0][period].readout,pair[1][period].readout);
      assert.deepEqual(pair[0][period].gpu,pair[1][period].gpu,'actual GPU light/color inputs identical in UTC and Tokyo');
      pass(`${device}-${period}-UTC-Tokyo-identical-Brasilia-and-actual-GPU-lighting`);
    }
  }
  assert.deepEqual(report.pageErrors,[]);assert.deepEqual(report.consoleErrors,[]);assert.deepEqual(report.externalRequests,[]);pass('all-contexts-no-page-console-errors-external-requests-or-geolocation');report.status='passed';
}catch(error){report.status='failed';report.failure=error.stack;console.error(error);process.exitCode=1;}
finally{await writeFile(resolve(out,'brasilia-timezone-results.json'),JSON.stringify(report,null,2)+'\n');await browser.close();}
