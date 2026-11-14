import assert from 'node:assert/strict';
import {mkdir,readFile,writeFile} from 'node:fs/promises';
import {resolve} from 'node:path';
const {chromium}=await import(process.env.OFFICE_PLAYWRIGHT_MODULE || '../../office-day-night/qa-tools/node_modules/playwright/index.mjs');
const url=new URL(process.env.OFFICE_FIXTURE_URL || 'http://127.0.0.1:4199/');
const out=resolve(process.env.OFFICE_EVIDENCE_DIR || 'test-results/office-time');await mkdir(out,{recursive:true});
const report={status:'running',checks:[],externalRequests:[],note:'Synthetic loopback fixture. API responses below are explicit test doubles; no production/backend access.'};
const browser=await chromium.launch({headless:true,args:['--no-sandbox','--use-angle=swiftshader','--enable-unsafe-swiftshader']});
report.browser=browser.version();
async function scenario(name,{vendor='abort',live=false,noWebGL=false}={}){
  const context=await browser.newContext({viewport:{width:1280,height:800},reducedMotion:'reduce',timezoneId:'Asia/Tokyo'});
  const result={name,requests:[],vendorRequests:[],httpErrors:[],pageErrors:[],console:[]};
  const page=await context.newPage();
  page.on('response',response=>{if(response.status()>=400)result.httpErrors.push({path:new URL(response.url()).pathname,status:response.status()});});
  page.on('pageerror',error=>result.pageErrors.push(error.message));
  page.on('console',msg=>{if(['warning','error'].includes(msg.type()))result.console.push({type:msg.type(),text:msg.text()});});
  if(noWebGL)await context.addInitScript(()=>Object.defineProperty(window,'WebGL2RenderingContext',{configurable:true,value:undefined}));
  await context.route('**/*',async route=>{
    const request=route.request(),target=new URL(request.url());result.requests.push(target.pathname);
    if(target.origin!==url.origin){report.externalRequests.push(request.url());return route.abort();}
    if(target.pathname==='/dist/vendor/three.js'){
      result.vendorRequests.push({path:target.pathname,failure:vendor});
      return vendor==='abort'?route.abort('failed'):route.fulfill({status:200,contentType:'text/javascript',body:'throw new Error("BRASILIA_QA_VENDOR_EVALUATION_FAILURE");'});
    }
    if(target.pathname==='/reviewed-live.html'){
      const html=(await readFile(new URL('../dist/index.html',import.meta.url),'utf8')).replace('<head>','<head><base href="/dist/">');
      return route.fulfill({status:200,contentType:'text/html',body:html});
    }
    if(target.pathname==='/api/config')return route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({mode:'local',configured:false})});
    if(target.pathname.startsWith('/api/'))throw Error(`Unexpected synthetic API request: ${target.pathname}`);
    return route.continue();
  });
  try{
    if(live){
      await page.goto(new URL('/reviewed-live.html#overview',url).href);await page.getByRole('heading',{name:'Configuração pendente'}).waitFor();
      assert.equal(await page.locator('#context-chat-root').count(),1,'live.js top-level evaluated');
      assert.equal(result.vendorRequests.length,0,'initial live graph must not request Three');
      assert(!result.requests.includes('/dist/office-day-night.js'),'sampler is not in initial graph');
      assert(!result.requests.includes('/dist/office-3d.js'),'3D stays lazy');
      assert(result.requests.includes('/dist/office-time-controller.js'),'pure controller evaluated in live graph');
    }else{
      await page.goto(url.href);await page.waitForFunction(()=>!!window.__fixture&&!!document.querySelector('.ol-time-mode'));
      if(!noWebGL)await page.waitForFunction(()=>document.querySelector('.ol-fullscreen-notice')?.textContent.includes('indisponível'));
      assert.notEqual(await page.locator('.ol-stage').getAttribute('data-renderer'),'3d');assert.equal(await page.locator('canvas.ol3d-canvas').count(),0);
      await page.locator('.ol-time-controls summary').click();assert(await page.locator('.ol-time-mode').isDisabled());assert(await page.locator('.ol-time-fallback').isVisible());
      assert.match(await page.locator('.ol-time-local').textContent(),/Brasília/);
      await page.locator('.ol-time-controls summary').click();await page.locator('.ol-actor[data-agent="fixture-0"]').click();
      assert.equal(await page.locator('#ol-drawer-title').textContent(),'Pessoa A · teste');
      await page.keyboard.press('Escape');await page.locator('[data-ol="refresh"]').click();await page.locator('[data-ol="navigation"]').click();
      assert.deepEqual(await page.evaluate(()=>[__fixture.refresh,__fixture.navigation]),[1,1]);assert.equal(result.vendorRequests.length,noWebGL?0:1);
      await page.screenshot({path:resolve(out,`brasilia-${name}.png`)});await page.evaluate(()=>__fixture.destroy());
    }
    assert.deepEqual(result.pageErrors,[],'dynamic vendor failure caught, not a page exception');assert.deepEqual(report.externalRequests,[]);
    assert.deepEqual(result.httpErrors,[],'canonical fonts and other assets available');
    const unexpected=result.console.filter(item=>item.type==='error'&&!(vendor==='abort'&&!live&&!noWebGL&&item.text.includes('net::ERR_FAILED')));
    assert.deepEqual(unexpected,[]);
    result.status='passed';report.checks.push(result);console.log('PASS',name,JSON.stringify({vendorRequests:result.vendorRequests,pageErrors:result.pageErrors}));
  }catch(error){result.status='failed';result.failure=error.stack;report.checks.push(result);throw error;}
  finally{await context.close();}
}
try{
  await scenario('live-initial-graph-no-three',{live:true});
  await scenario('webgl-api-absent-no-three',{noWebGL:true});
  await scenario('vendor-fetch-failure-functional-2d');
  await scenario('vendor-evaluation-failure-functional-2d',{vendor:'evaluate'});report.status='passed';
}catch(error){report.status='failed';report.failure=error.stack;console.error(error);process.exitCode=1;}
finally{await writeFile(resolve(out,'brasilia-dependency-results.json'),JSON.stringify(report,null,2)+'\n');await browser.close();}
