import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {resolve} from 'node:path';
const {chromium}=await import(process.env.OFFICE_PLAYWRIGHT_MODULE || '../../office-day-night/qa-tools/node_modules/playwright/index.mjs');
const url=new URL(process.env.OFFICE_FIXTURE_URL || 'http://127.0.0.1:4199/');
const out=resolve(process.env.OFFICE_EVIDENCE_DIR || 'test-results/office-time');await mkdir(out,{recursive:true});
const browser=await chromium.launch({headless:true,args:['--no-sandbox','--use-angle=swiftshader','--enable-unsafe-swiftshader']});
const report={status:'running',checks:[],pageErrors:[],externalRequests:[],contexts:[]};
const pass=name=>{report.checks.push({name,status:'passed'});console.log('PASS',name);};
function instrument({version,mode}){
 const RealDate=Date;window.__wall=RealDate.parse('2026-11-14T10:30:00Z');
 window.Date=class extends RealDate{constructor(...args){super(...(args.length?args:[window.__wall]));}static now(){return window.__wall;}};
 if(version)localStorage.setItem('doers-office-lighting-v'+version,JSON.stringify({version,mode,hour:18.5}));
 window.__gpu={colors:{},clearColor:null,geolocationCalls:0};
 const proto=WebGL2RenderingContext.prototype,names=new WeakMap(),lookup=proto.getUniformLocation;
 proto.getUniformLocation=function(program,name){const location=lookup.call(this,program,name);if(location)names.set(location,name);return location;};
 for(const method of ['uniform3f','uniform3fv']){
  const original=proto[method];proto[method]=function(location,...args){const name=names.get(location);if(name&&(/Lights\[.*\]\.(color|skyColor|groundColor)$/.test(name)||name==='ambientLightColor'))__gpu.colors[name]=method==='uniform3fv'?Array.from(args[0]):args;return original.call(this,location,...args);};
 }
 const clear=proto.clearColor;proto.clearColor=function(...args){__gpu.clearColor=args;return clear.apply(this,args);};
 for(const name of ['getCurrentPosition','watchPosition'])Object.defineProperty(navigator.geolocation,name,{configurable:true,value:()=>{__gpu.geolocationCalls++;throw Error('No location required');}});
}
let morningReference,nightReference;
try{
 for(const [index,settings] of [
  {device:'desktop',timezoneId:'UTC',version:2,mode:'night'},
  {device:'desktop',timezoneId:'Asia/Tokyo',version:1,mode:'preview'},
  {device:'mobile',timezoneId:'UTC',version:2,mode:'day'},
  {device:'mobile',timezoneId:'Asia/Tokyo',version:0,mode:'auto'},
 ].entries()){
  const {device,timezoneId,version,mode}=settings,label=`${device}-${timezoneId.replace('/','-')}`;
  const context=await browser.newContext({viewport:device==='mobile'?{width:390,height:844}:{width:1440,height:900},timezoneId,isMobile:device==='mobile',hasTouch:device==='mobile',deviceScaleFactor:1,reducedMotion:'reduce'});
  await context.addInitScript(instrument,{version,mode});
  await context.route('**/*',route=>{if(new URL(route.request().url()).origin!==url.origin){report.externalRequests.push(route.request().url());return route.abort();}return route.continue();});
  const page=await context.newPage();page.on('pageerror',e=>report.pageErrors.push(e.message));
  await page.goto(url.href);await page.waitForFunction(()=>document.querySelector('.ol-stage')?.dataset.renderer==='3d'&&__gpu.clearColor&&Object.keys(__gpu.colors).length>=5);
  assert.equal(await page.locator('.ol-time-controls,.ol-time-panel,.ol-time-mode,.ol-time-readout').count(),0);
  assert(!/Luz do cenário|Iluminação do cenário|Prévia de horário/.test(await page.locator('body').innerText()));
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));pass(`${label}-no-lighting-panel-or-overflow`);
  const morning=await page.evaluate(()=>({clearColor:__gpu.clearColor,colors:__gpu.colors}));
  if(morningReference)assert.deepEqual(morning,morningReference);else morningReference=morning;
  if(version)assert.deepEqual(await page.evaluate(v=>JSON.parse(localStorage.getItem('doers-office-lighting-v'+v)),version),{version,mode,hour:18.5});
  pass(`${label}-legacy-${mode}-ignored-without-storage-writes`);
  await page.screenshot({path:resolve(out,`automatic-${label}-morning.png`)});
  const before=JSON.stringify(morning.clearColor);
  await page.evaluate(()=>{window.__wall=Date.parse('2026-11-15T01:15:00Z');document.dispatchEvent(new Event('visibilitychange'));});
  await page.waitForFunction(before=>JSON.stringify(__gpu.clearColor)!==before,before);
  const night=await page.evaluate(()=>({clearColor:__gpu.clearColor,colors:__gpu.colors}));
  if(nightReference)assert.deepEqual(night,nightReference);else nightReference=night;
  pass(`${label}-automatic-night-changes-real-light-uniforms`);
  await page.screenshot({path:resolve(out,`automatic-${label}-night.png`)});
  await page.locator('[data-ol="view"]').click();assert.equal(await page.locator('.ol-stage').getAttribute('data-renderer'),'2d');assert.equal(await page.locator('.ol-time-controls').count(),0);
  await page.locator('[data-ol="view"]').click();await page.waitForFunction(()=>document.querySelector('.ol-stage').dataset.renderer==='3d');
  await page.locator('[data-ol="zoom-in"]').click();await page.locator('[data-ol="fit"]').click();
  await page.locator('.ol-actor[data-agent="fixture-0"]').click({force:true});assert.equal(await page.locator('#ol-drawer-title').textContent(),'Pessoa A · teste');await page.keyboard.press('Escape');
  pass(`${label}-camera-view-and-actor-navigation-preserved`);
  const locationCalls=await page.evaluate(()=>__gpu.geolocationCalls);assert.equal(locationCalls,0);
  await page.evaluate(()=>__fixture.destroy());assert.equal(await page.locator('canvas.ol3d-canvas,.ol-time-controls').count(),0);
  await page.evaluate(()=>__fixture.mount());await page.waitForFunction(()=>document.querySelector('.ol-stage').dataset.renderer==='3d');assert.equal(await page.locator('.ol-time-controls').count(),0);await page.evaluate(()=>__fixture.destroy());
  pass(`${label}-remount-stays-automatic-without-panel`);
  report.contexts.push({...settings,morning,night});await context.close();
 }
 assert.deepEqual(report.pageErrors,[]);assert.deepEqual(report.externalRequests,[]);pass('no-external-requests-geolocation-or-page-errors');report.status='passed';
}catch(error){report.status='failed';report.failure=error.stack;console.error(error);process.exitCode=1;}
finally{await writeFile(resolve(out,'automatic-browser-results.json'),JSON.stringify(report,null,2));await browser.close();}
