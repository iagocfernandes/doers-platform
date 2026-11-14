import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {resolve} from 'node:path';
// QA dependency stays outside the application/runtime dependency tree.
const {chromium} = await import(process.env.OFFICE_PLAYWRIGHT_MODULE || '../../office-day-night/qa-tools/node_modules/playwright/index.mjs');
const out=resolve(process.env.OFFICE_EVIDENCE_DIR || 'test-results/office-time');await mkdir(out,{recursive:true});
const report={browser:'',checks:[],console:[],pageErrors:[],externalRequests:[],metrics:{}};
const pass=(name,details={})=>{report.checks.push({name,status:'passed',...details});console.log('PASS',name,JSON.stringify(details));};
const url=new URL(process.env.OFFICE_FIXTURE_URL || 'http://127.0.0.1:4199/').href;
const browser=await chromium.launch({headless:true,args:['--no-sandbox','--use-angle=swiftshader','--enable-unsafe-swiftshader']});
report.browser=browser.version();
function instrument(){
  // Mock ONLY wall-clock Date: timers/rAF remain native for cleanup/render checks.
  const RealDate=Date;window.__qaWallTime=RealDate.parse('2026-11-14T10:30:00Z');
  window.Date=class extends RealDate{constructor(...args){super(...(args.length?args:[window.__qaWallTime]));}static now(){return window.__qaWallTime;}};
  const rafs=new Set(),timers=new Set(),listeners=new Map();
  const qa=window.__qa={rafs,timers,listeners,draws:0,stamp:0,drawFrames:new Set(),textures:new Set(),buffers:new Set(),resources:new Map(),contextLosses:0};
  const getContext=HTMLCanvasElement.prototype.getContext,seen=new WeakSet();
  HTMLCanvasElement.prototype.getContext=function(...args){
    const context=getContext.apply(this,args);
    if(context&&/webgl/.test(args[0])&&!seen.has(context)){
      seen.add(context);this.addEventListener('webglcontextlost',()=>{
        qa.contextLosses++;
        for(const [resource,entry] of qa.resources)if(entry.context===context){qa[entry.key].delete(resource);qa.resources.delete(resource);}
      });
    }
    return context;
  };
  const raf=window.requestAnimationFrame.bind(window),caf=window.cancelAnimationFrame.bind(window);
  window.requestAnimationFrame=fn=>{let id=raf(t=>{rafs.delete(id);qa.stamp=t;fn(t);});rafs.add(id);return id;};
  window.cancelAnimationFrame=id=>{rafs.delete(id);caf(id);};
  const timeout=window.setTimeout.bind(window),clear=window.clearTimeout.bind(window);
  window.setTimeout=(fn,delay,...args)=>{let id=timeout(()=>{timers.delete(id);fn(...args);},delay);timers.add(id);return id;};
  window.clearTimeout=id=>{timers.delete(id);clear(id);};
  const add=document.addEventListener.bind(document),remove=document.removeEventListener.bind(document);
  document.addEventListener=(type,fn,options)=>{if(!listeners.has(type))listeners.set(type,new Set());listeners.get(type).add(fn);return add(type,fn,options);};
  document.removeEventListener=(type,fn,options)=>{listeners.get(type)?.delete(fn);return remove(type,fn,options);};
  const proto=window.WebGL2RenderingContext?.prototype;
  if(proto){
    for(const name of ['drawElements','drawArrays','drawElementsInstanced','drawArraysInstanced']){const original=proto[name];proto[name]=function(...args){qa.draws++;qa.drawFrames.add(qa.stamp);return original.apply(this,args);};}
    for(const [create,del,key] of [['createTexture','deleteTexture','textures'],['createBuffer','deleteBuffer','buffers']]){
      const original=proto[create],dispose=proto[del];proto[create]=function(...args){const resource=original.apply(this,args);qa[key].add(resource);qa.resources.set(resource,{key,context:this});return resource;};proto[del]=function(resource){qa[key].delete(resource);qa.resources.delete(resource);return dispose.call(this,resource);};
    }
  }
}
async function fixtureContext(options={}){
  const context=await browser.newContext({viewport:{width:1440,height:900},timezoneId:'UTC',reducedMotion:'reduce',...options});
  await context.addInitScript(instrument);
  await context.route('**/*',async route=>{
    const request=route.request();if(!request.url().startsWith(url)&&!request.url().startsWith('data:')){report.externalRequests.push(request.url());await route.abort();}else await route.continue();
  });
  context.on('page',page=>{
    page.on('pageerror',error=>report.pageErrors.push(error.message));
    page.on('console',msg=>{if(['error','warning'].includes(msg.type()))report.console.push({type:msg.type(),text:msg.text(),expected:page.__qaExpectedWebGLFailure===true&&msg.text()==='THREE.WebGLRenderer: THREE.WebGLRenderer: Error creating WebGL context.'});});
  });
  return context;
}
const context=await fixtureContext(),page=await context.newPage();
async function ready(p=page){await p.waitForFunction(()=>document.querySelector('.ol-stage')?.dataset.renderer==='3d');await p.waitForFunction(()=>!document.querySelector('.ol-time-mode')?.disabled);await p.waitForTimeout(400);}
async function openTime(p=page){if(await p.locator('.ol-time-controls').getAttribute('open')===null)await p.locator('.ol-time-controls summary').click();}
async function mode(value,p=page){await openTime(p);await p.locator('.ol-time-mode').selectOption(value);}
async function closeTime(p=page){if(await p.locator('.ol-time-controls').getAttribute('open')!==null)await p.locator('.ol-time-controls summary').click();}
async function preview(hour,p=page){await mode('preview',p);await p.locator('.ol-time-hour').fill(String(hour));await p.locator('.ol-time-hour').dispatchEvent('input');}
async function stats(p=page){return p.evaluate(()=>({rafs:__qa.rafs.size,timers:__qa.timers.size,draws:__qa.draws,textures:__qa.textures.size,buffers:__qa.buffers.size,contextLosses:__qa.contextLosses,visibilityListeners:__qa.listeners.get('visibilitychange')?.size||0}));}
try{
  await page.goto(url);await ready();await openTime();
  assert.equal(await page.locator('.ol-time-mode').inputValue(),'auto');assert.match(await page.locator('.ol-time-readout').textContent(),/Manhã · 07:30 BRT · Brasília/);
  assert.match(await page.locator('.ol-time-local').textContent(),/America\/Sao_Paulo/);pass('default-auto-Brasilia-07:30-in-UTC-browser');
  await mode('night');await page.waitForTimeout(300);
  assert.equal(await page.evaluate(()=>JSON.parse(localStorage.getItem('doers-office-lighting-v2')).mode),'night');
  await page.reload();await ready();assert.equal(await page.locator('.ol-time-mode').inputValue(),'night');pass('manual-night-persists-reload');
  await preview(18.5);await mode('night');await page.reload();await ready();
  assert.equal(await page.locator('.ol-time-hour').inputValue(),'18.5');
  await mode('preview');assert.equal(await page.locator('.ol-time-hour').inputValue(),'18.5');
  assert.match(await page.locator('.ol-time-readout').textContent(),/18:30/);
  assert.deepEqual(await page.evaluate(()=>JSON.parse(localStorage.getItem('doers-office-lighting-v2'))),{version:2,mode:'preview',hour:18.5});
  pass('preview-18:30-night-reload-preview-preserves-hour');
  await preview(7.5);await page.waitForTimeout(300);await page.screenshot({path:resolve(out,'brasilia-desktop-morning.png')});
  await preview(18.5);await page.waitForTimeout(300);await page.screenshot({path:resolve(out,'brasilia-desktop-sunset.png')});
  await mode('night');await page.waitForTimeout(300);await page.screenshot({path:resolve(out,'brasilia-desktop-night.png')});pass('desktop-captures-morning-sunset-night');
  const ui=await page.locator('.ol-topbar').evaluate(el=>({background:getComputedStyle(el).backgroundColor,color:getComputedStyle(el).color}));
  await mode('day');await page.waitForTimeout(200);assert.deepEqual(await page.locator('.ol-topbar').evaluate(el=>({background:getComputedStyle(el).backgroundColor,color:getComputedStyle(el).color})),ui);pass('scene-only-ui-colors-unchanged',ui);
  await mode('auto');await page.evaluate(()=>window.__qaWallTime=Date.parse('2026-11-15T02:59:00Z'));
  await page.evaluate(()=>document.dispatchEvent(new Event('visibilitychange')));assert.match(await page.locator('.ol-time-readout').textContent(),/23:59 BRT/);
  await page.evaluate(()=>{window.__qaWallTime=Date.parse('2026-11-15T03:00:00Z');document.dispatchEvent(new Event('visibilitychange'));});assert.match(await page.locator('.ol-time-readout').textContent(),/00:00 BRT/);pass('auto-midnight-wall-clock-resample');
  await mode('night');await closeTime();
  await page.locator('[data-ol="motion"]').click();assert.equal(await page.locator('[data-ol="motion"]').getAttribute('aria-pressed'),'true');await page.locator('[data-ol="motion"]').click();pass('legacy-setAmbient-control-preserved');
  const zoom=Number(await page.locator('.ol-stage').getAttribute('data-camera-zoom'));await page.locator('[data-ol="zoom-in"]').click();assert(Number(await page.locator('.ol-stage').getAttribute('data-camera-zoom'))>zoom);
  await page.locator('[data-ol="fit"]').click();assert.equal(await page.locator('.ol-stage').getAttribute('data-camera-zoom'),'1.000');
  await page.locator('[data-ol="fill"]').click();assert.equal(await page.locator('.ol-stage').getAttribute('data-camera-framing'),'fill');await page.locator('[data-ol="inside"]').click();assert.equal(await page.locator('.ol-stage').getAttribute('data-camera-framing'),'office');await page.locator('[data-ol="fit"]').click();
  const oldTarget=await page.locator('.ol-stage').getAttribute('data-camera-target');await page.mouse.move(700,620);await page.mouse.down();await page.mouse.move(745,625,{steps:8});await page.mouse.up();await page.waitForTimeout(250);assert.notEqual(await page.locator('.ol-stage').getAttribute('data-camera-target'),oldTarget);await page.locator('[data-ol="fit"]').click();pass('camera-pan-zoom-fit-fill-inside');
  await page.locator('.ol-actor[data-agent="fixture-0"] .ol-actor-label').click();assert.equal(await page.locator('#ol-drawer-title').textContent(),'Pessoa A · teste');
  await page.keyboard.press('Escape');await page.locator('.ol-actor[data-agent="fixture-0"]').focus();await page.keyboard.press('ArrowRight');assert.equal(await page.evaluate(()=>document.activeElement.dataset.agent),'fixture-1');await page.keyboard.press('Enter');assert.equal(await page.locator('#ol-drawer-title').textContent(),'Pessoa B · teste');await page.keyboard.press('Escape');
  await page.locator('[data-ol="navigation"]').click();await page.locator('[data-ol="refresh"]').click();assert.deepEqual(await page.evaluate(()=>[__fixture.navigation,__fixture.refresh]),[1,1]);
  await page.locator('[data-dock="team"]').click();assert.equal(await page.locator('.ol-roster-person').count(),10);await page.keyboard.press('Escape');pass('actors-label-click-keyboard-navigation-team-refresh');
  await page.locator('[data-ol="view"]').click();assert.equal(await page.locator('.ol-stage').getAttribute('data-renderer'),'2d');await openTime();assert(await page.locator('.ol-time-mode').isDisabled());assert(await page.locator('.ol-time-fallback').isVisible());await closeTime();await page.locator('[data-ol="view"]').click();await ready();assert.equal(await page.locator('.ol-time-mode').inputValue(),'night');pass('switch-2d-3d-keeps-night-preference');
  await page.evaluate(()=>__qa.drawFrames.clear());
  // Software GPU throughput varies; assert the cap, not a minimum FPS benchmark.
  await page.waitForFunction(()=>__qa.drawFrames.size>=3,null,{timeout:20000});
  const times=await page.evaluate(()=>[...__qa.drawFrames].sort((a,b)=>a-b));assert(times.length>=2);
  const gaps=times.slice(1).map((t,i)=>t-times[i]);assert(gaps.every(gap=>gap>=99));
  report.metrics.reducedMotionMinimumFrameGapMs=Math.min(...gaps);pass('reduced-motion-render-cap-100ms',report.metrics);
  await page.evaluate(()=>{Object.defineProperty(document,'hidden',{configurable:true,value:true});document.dispatchEvent(new Event('visibilitychange'));});const hidden=await stats();await page.waitForTimeout(400);const hiddenAfter=await stats();assert.equal(hiddenAfter.draws,hidden.draws);assert.equal(hiddenAfter.rafs,0);assert.equal(hiddenAfter.timers,0);
  await page.evaluate(()=>{Object.defineProperty(document,'hidden',{configurable:true,value:false});document.dispatchEvent(new Event('visibilitychange'));document.dispatchEvent(new Event('visibilitychange'));});await page.waitForFunction(before=>__qa.draws>before,hiddenAfter.draws,{timeout:20000});assert((await stats()).draws>hiddenAfter.draws);pass('visibility-stops-gpu-and-timers-resumes-single-loop');
  await page.evaluate(()=>__fixture.destroy());await page.waitForTimeout(200);const clean=await stats();assert.equal(clean.rafs,0);assert.equal(clean.timers,0);assert.equal(clean.textures,0);assert.equal(clean.buffers,0);assert.equal(clean.visibilityListeners,0);assert.equal(await page.locator('canvas.ol3d-canvas').count(),0);pass('dispose-cancels-loops-timers-listeners-gpu',clean);
  for(let i=0;i<3;i++){await page.evaluate(()=>__fixture.mount());await ready();assert.equal(await page.locator('canvas.ol3d-canvas').count(),1);assert.equal((await stats()).visibilityListeners,3);await page.evaluate(()=>__fixture.destroy());await page.waitForTimeout(100);assert.equal((await stats()).rafs,0);assert.equal((await stats()).timers,0);assert.equal((await stats()).textures,0);}
  pass('three-remounts-no-canvas-or-gpu-leak');
  await page.evaluate(()=>__fixture.mount());await ready();await page.evaluate(()=>document.querySelector('canvas.ol3d-canvas').getContext('webgl2').getExtension('WEBGL_lose_context').loseContext());await page.waitForFunction(()=>document.querySelector('.ol-stage').dataset.renderer==='2d');await openTime();assert(await page.locator('.ol-time-mode').isDisabled());await closeTime();await page.locator('.ol-actor[data-agent="fixture-0"]').click();assert.equal(await page.locator('#ol-drawer-title').textContent(),'Pessoa A · teste');pass('real-webgl-context-loss-falls-back-2d');await page.evaluate(()=>__fixture.destroy());
  const mobileContext=await fixtureContext({viewport:{width:390,height:844},hasTouch:true,isMobile:true,deviceScaleFactor:1,timezoneId:'Asia/Tokyo'});
  const mobile=await mobileContext.newPage();await mobile.goto(url);await ready(mobile);await mode('night',mobile);await closeTime(mobile);await mobile.waitForTimeout(300);await mobile.screenshot({path:resolve(out,'brasilia-mobile-night.png')});
  assert(await mobile.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));await openTime(mobile);const rect=await mobile.locator('.ol-time-controls').boundingBox();assert(rect.x>=0&&rect.x+rect.width<=390);await closeTime(mobile);
  await mobile.locator('.ol-actor[data-agent="fixture-0"] .ol-actor-label').tap({force:true});assert.equal(await mobile.locator('#ol-drawer-title').textContent(),'Pessoa A · teste');await mobile.keyboard.press('Escape');pass('mobile-night-390x844-control-bounds-and-actor');await mobileContext.close();
  const fallback=await context.newPage();fallback.__qaExpectedWebGLFailure=true;await fallback.addInitScript(()=>{const original=HTMLCanvasElement.prototype.getContext;HTMLCanvasElement.prototype.getContext=function(type,...args){return /webgl/.test(type)?null:original.call(this,type,...args);};});await fallback.goto(url);await fallback.waitForTimeout(800);assert.equal(await fallback.locator('.ol-stage').getAttribute('data-renderer'),'2d');await openTime(fallback);assert(await fallback.locator('.ol-time-mode').isDisabled());await closeTime(fallback);await fallback.locator('.ol-actor[data-agent="fixture-0"]').click();assert.equal(await fallback.locator('#ol-drawer-title').textContent(),'Pessoa A · teste');pass('webgl-unavailable-initial-2d-functional');await fallback.close();
  const timezone=await fixtureContext({viewport:{width:1280,height:720},timezoneId:'Asia/Tokyo'});const tz=await timezone.newPage();await tz.goto(url);await ready(tz);await openTime(tz);assert.match(await tz.locator('.ol-time-readout').textContent(),/07:30 BRT/);assert.match(await tz.locator('.ol-time-local').textContent(),/America\/Sao_Paulo/);pass('Tokyo-browser-still-Brasilia-no-geolocation');await timezone.close();
  assert.equal(report.externalRequests.length,0);assert.deepEqual(report.pageErrors,[]);assert(!report.console.some(item=>item.type==='error'&&!item.expected));pass('no-external-requests-or-unexpected-console-errors');report.status='passed';
}catch(error){report.status='failed';report.failure=error.stack;await page.screenshot({path:resolve(out,'brasilia-browser-failure.png')}).catch(()=>{});console.error(error);process.exitCode=1;}
finally{await writeFile(resolve(out,'brasilia-browser-results.json'),JSON.stringify(report,null,2)+'\n');await page.evaluate(()=>__fixture?.destroy()).catch(()=>{});await browser.close();}
