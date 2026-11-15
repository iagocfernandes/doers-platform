import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
const {chromium}=await import(process.env.DOERS_BROWSER_MODULE||'playwright');
const browser=await chromium.launch({headless:true,...(process.env.DOERS_BROWSER_EXECUTABLE?{executablePath:process.env.DOERS_BROWSER_EXECUTABLE}:{}),args:['--enable-unsafe-swiftshader']});
const org='11111111-1111-4111-8111-111111111111',agent='22222222-2222-4222-8222-222222222222',actor='33333333-3333-4333-8333-333333333333';
const profile={id:'default',name:'Steve',role:'Operador estratégico',department:'Direção',soul:'Ajude com clareza.',revision:'p1',visible:true,appearance:{skin:'#d5a17d',hair:'#403b34',shirt:'#323c44',pants:'#6d6158',outfit:'hoodie',hairstyle:'curly',accessory:'glasses',headwear:'none',beard:'none'},integrations:[],capabilities:{edit:true,integrations:true}};
const screenshotDir=process.env.DOERS_SCREENSHOT_DIR||'/tmp/doers-work-assistant-layout-review';
await mkdir(screenshotDir,{recursive:true});
try {
 for(const width of [1470,1101,1024,700,390,320]) {
  const page=await browser.newPage({viewport:{width,height:640},reducedMotion:'reduce'}),errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/vendor/supabase.js',route=>route.fulfill({contentType:'text/javascript',body:`export function createClient(){const session={user:{id:'${actor}',email:'owner@example.test'},access_token:'fixture-token'};return{auth:{initialize:async()=>({error:null}),getSession:async()=>({data:{session},error:null}),onAuthStateChange:()=>({data:{subscription:{unsubscribe(){}}}}),signOut:async()=>({error:null})}}}`}));
  await page.route('**/api/**',async route=>{
   const path=new URL(route.request().url()).pathname;let result;
   if(path==='/api/config')result={mode:'supabase',configured:true,auth:{url:'https://auth.example.test',publishable_key:'fixture'}};
   else if(path==='/api/session')result={user:{id:actor,email:'owner@example.test'}};
   else if(path==='/api/organizations')result={organizations:[{id:org,name:'Doers',role:'owner'}]};
   else if(path==='/api/agents')result={agents:[{id:agent,name:'Steve',role:'Operador estratégico'}]};
   else if(path.endsWith('/profiles'))result={profiles:[profile],revision:'team1',capabilities:{edit:true,create:true,integrations:true},integration_catalog:[]};
   else if(path.endsWith('/work'))result={work_items:[],projects:[],property_definitions:[],views:[]};
   else if(path.includes('/office/conversations'))result={enabled:true,capabilities:{chat:true},conversations:[]};
   else if(path.endsWith('/office'))result={organization_id:org,agent_id:agent,profiles:[profile],observed_at:new Date().toISOString(),source:'fixture',connection:{status:'connected'}};
   else if(path.endsWith('/provider'))result={enabled:false,profile_id:'default'};
   else throw new Error('Unhandled fixture request: '+path);
   await route.fulfill({contentType:'application/json',body:JSON.stringify(result)});
  });
  await page.goto((process.env.DOERS_FIXTURE_BASE_URL||'http://127.0.0.1:8879')+'/dist/index.html#work');
  await page.locator('.wk-heading [data-action="new"]').click({timeout:10000});
  const dialog=page.locator('.wk-dialog');
  const draft={title:'Tarefa de teste',description:'Descrição preservada',due_at:'2026-12-10T14:30',execute_at:'2026-12-09T09:15'};
  for(const [name,value] of Object.entries(draft))await dialog.locator(`[name="${name}"]`).fill(value);
  await dialog.locator('[data-action="help"]').click();
  const steve=page.locator('.pa-drawer');await steve.waitFor({state:'visible'});assert.match(await steve.locator('.pa-context').innerText(),/Nova tarefa/);
  if(width>=1101){
   const a=await dialog.boundingBox(),b=await steve.boundingBox();
   assert(a&&b&&a.x+a.width<=b.x+1,`${width}: task and Steve must not overlap`);
   for(const name of Object.keys(draft)){
    const field=dialog.locator(`[name="${name}"]`);await field.scrollIntoViewIfNeeded();
    assert.equal(await field.evaluate(el=>{const r=el.getBoundingClientRect(),hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return el===hit||el.contains(hit)}),true,`${width}: ${name} reachable`);
   }
   const save=dialog.locator('[type="submit"]');await save.scrollIntoViewIfNeeded();
   assert.equal(await save.evaluate(el=>{const r=el.getBoundingClientRect(),hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return el===hit||el.contains(hit)}),true,`${width}: save reachable`);
  } else {
   assert.equal(await dialog.evaluate(el=>el.inert||!!el.closest('[inert]')||getComputedStyle(el).visibility==='hidden'||getComputedStyle(el).display==='none'),true,`${width}: task must be hidden or inert while Steve is open`);
  }
  await page.screenshot({path:`${screenshotDir}/work-assistant-${width}.png`});
  await steve.locator('[data-pa-message]').focus();await page.keyboard.press('Escape');await steve.waitFor({state:'hidden'});
  assert.equal(await dialog.isVisible(),true,`${width}: Escape preserves work dialog`);
  for(const [name,value] of Object.entries(draft))assert.equal(await dialog.locator(`[name="${name}"]`).inputValue(),value,`${width}: ${name} preserved`);
  await dialog.locator('[data-action="help"]').click();await steve.waitFor({state:'visible'});
  await steve.locator('[data-pa="close"]').click();await steve.waitFor({state:'hidden'});
  for(const [name,value] of Object.entries(draft))assert.equal(await dialog.locator(`[name="${name}"]`).inputValue(),value,`${width}: ${name} preserved after close`);
  const save=dialog.locator('[type="submit"]');await save.scrollIntoViewIfNeeded();
  assert.equal(await save.evaluate(el=>{const r=el.getBoundingClientRect(),hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return el===hit||el.contains(hit)}),true,`${width}: launcher must not cover save`);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,`${width}: horizontal overflow`);
  assert.deepEqual(errors,[]);await page.close();console.log(`PASS ${width}x640`);
 }
}finally{await browser.close();}
