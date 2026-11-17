import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
import {resolve} from 'node:path';
const {chromium}=await import(process.env.OFFICE_PLAYWRIGHT_MODULE || '../.local/qa/node_modules/playwright/index.mjs');
const url=new URL(process.env.OFFICE_FIXTURE_URL || 'http://127.0.0.1:4207/');
const out=resolve(process.env.OFFICE_EVIDENCE_DIR || 'test-results/exterior-lights');await mkdir(out,{recursive:true});
const browser=await chromium.launch({headless:true,args:['--use-angle=swiftshader','--enable-unsafe-swiftshader']});
const report={status:'running',contexts:[],errors:[],externalRequests:[]};
try {
  for(const mobile of [false,true]) for(const reducedMotion of ['reduce','no-preference']) {
    const label=`${mobile?'mobile':'desktop'}-${reducedMotion}`;
    const context=await browser.newContext({viewport:mobile?{width:390,height:844}:{width:1440,height:900},isMobile:mobile,hasTouch:mobile,deviceScaleFactor:1,timezoneId:'Asia/Tokyo',reducedMotion});
    await context.addInitScript(()=>{
      const RealDate=Date;window.__wall=RealDate.parse('2026-11-17T17:00:00Z');
      window.Date=class extends RealDate{constructor(...args){super(...(args.length?args:[window.__wall]));}static now(){return window.__wall;}};
      window.__points={};window.__frames=0;
      const proto=WebGL2RenderingContext.prototype,names=new WeakMap(),lookup=proto.getUniformLocation;
      proto.getUniformLocation=function(program,name){const loc=lookup.call(this,program,name);if(loc)names.set(loc,name);return loc;};
      for(const method of ['uniform3f','uniform3fv']) {
        const original=proto[method];proto[method]=function(loc,...args){const name=names.get(loc);if(name&&/^pointLights\[\d+\]\.color$/.test(name))window.__points[name]=method==='uniform3fv'?Array.from(args[0]):args;return original.call(this,loc,...args);};
      }
      const clear=proto.clear;proto.clear=function(...args){window.__frames++;return clear.apply(this,args);};
    });
    await context.route('**/*',route=>{if(new URL(route.request().url()).origin!==url.origin){report.externalRequests.push(route.request().url());return route.abort();}return route.continue();});
    const page=await context.newPage();page.on('pageerror',error=>report.errors.push(error.message));
    await page.goto(url.href);await page.waitForFunction(()=>document.querySelector('.ol-stage')?.dataset.renderer==='3d'&&Object.keys(__points).length===10);
    const states={};
    for(const [phase,date] of [['day','2026-11-17T17:00:00Z'],['dusk','2026-11-17T21:30:00Z'],['night','2026-11-18T03:00:00Z']]) {
      await page.evaluate(date=>{window.__wall=Date.parse(date);document.dispatchEvent(new Event('visibilitychange'));},date);
      // Wait for the actual eased GPU value, including normal-motion transitions.
      const expected=phase==='day'?0:phase==='night'?26:26*(Math.pow(25/32,2)*(3-2*25/32));
      await page.waitForFunction(expected=>Math.abs((__points['pointLights[9].color']||[])[0]-expected)<.015,expected);
      states[phase]=await page.evaluate(()=>({lights:__points,frames:__frames,overflow:document.documentElement.scrollWidth>innerWidth}));
      assert.equal(states[phase].overflow,false);
      const exterior=Object.entries(states[phase].lights).filter(([name])=>Number(name.match(/\[(\d+)\]/)[1])>=3).map(([,color])=>color);
      assert.equal(exterior.length,7);
      if(phase==='day')assert(exterior.every(c=>c.every(v=>v===0)));
      else assert(exterior.every(c=>c[0]>0&&c[0]>c[2]));
      await page.screenshot({path:resolve(out,`${label}-${phase}.png`)});
    }
    assert.equal(await page.locator('.ol-time-controls').count(),0);
    await page.locator('[data-ol="zoom-in"]').click();await page.locator('[data-ol="fit"]').click();
    await page.locator('[data-ol="view"]').click();assert.equal(await page.locator('.ol-stage').getAttribute('data-renderer'),'2d');
    await page.locator('[data-ol="view"]').click();await page.waitForFunction(()=>document.querySelector('.ol-stage')?.dataset.renderer==='3d');
    await page.evaluate(()=>__fixture.destroy());assert.equal(await page.locator('.ol3d-canvas').count(),0);
    await page.evaluate(()=>__fixture.mount());await page.waitForFunction(()=>document.querySelector('.ol-stage')?.dataset.renderer==='3d');
    await page.evaluate(()=>__fixture.destroy());
    report.contexts.push({label,states});console.log(`PASS ${label}: day/dusk/midnight GPU lights, screenshots, view/camera, teardown/remount`);
    await context.close();
  }
  assert.deepEqual(report.errors,[]);assert.deepEqual(report.externalRequests,[]);report.status='passed';
} catch(error) {report.status='failed';report.failure=error.stack;process.exitCode=1;console.error(error);}
finally {await writeFile(resolve(out,'browser-results.json'),JSON.stringify(report,null,2));await browser.close();}
