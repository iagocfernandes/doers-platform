import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
const {chromium}=await import(process.env.DOERS_BROWSER_MODULE||'playwright');
const browser=await chromium.launch({headless:true,...(process.env.DOERS_BROWSER_EXECUTABLE?{executablePath:process.env.DOERS_BROWSER_EXECUTABLE}:{}),args:['--enable-unsafe-swiftshader']});
const org='11111111-1111-4111-8111-111111111111',agent='22222222-2222-4222-8222-222222222222',actor='33333333-3333-4333-8333-333333333333';
const profile={id:'default',name:'Steve',role:'Operador estratégico',department:'Direção',soul:'Ajude com clareza.',revision:'p1',visible:true,appearance:{skin:'#d5a17d',hair:'#403b34',shirt:'#323c44',pants:'#6d6158',outfit:'hoodie',hairstyle:'curly',accessory:'glasses',headwear:'none',beard:'none'},integrations:[],capabilities:{edit:true,integrations:true}};
const screenshotDir=process.env.DOERS_SCREENSHOT_DIR||'/tmp/doers-work-assistant-layout-review';
await mkdir(screenshotDir,{recursive:true});
try {
 for(const width of (process.env.DOERS_VIEWPORT_WIDTHS?process.env.DOERS_VIEWPORT_WIDTHS.split(',').map(Number):[1470,1101,1024,700,390,320])) {
  const page=await browser.newPage({viewport:{width,height:640},reducedMotion:'reduce'}),errors=[];
  const listed={id:'task-1',title:'Preparar calendário de conteúdo',status:'waiting',priority:'high',assignee_profile_id:'default',due_at:'2026-12-10T14:30:00-03:00'};
  const draftId='44444444-4444-4444-8444-444444444444';
  let savedTask=null;
  page.on('pageerror',e=>errors.push(e.message));
  await page.route('**/vendor/supabase.js',route=>route.fulfill({contentType:'text/javascript',body:`export function createClient(){const session={user:{id:'${actor}',email:'owner@example.test'},access_token:'fixture-token'};return{auth:{initialize:async()=>({error:null}),getSession:async()=>({data:{session},error:null}),onAuthStateChange:()=>({data:{subscription:{unsubscribe(){}}}}),signOut:async()=>({error:null})}}}`}));
  await page.route('**/api/**',async route=>{
   const path=new URL(route.request().url()).pathname;let result;
   if(path==='/api/config')result={mode:'supabase',configured:true,auth:{url:'https://auth.example.test',publishable_key:'fixture'}};
   else if(path==='/api/session')result={user:{id:actor,email:'owner@example.test'}};
   else if(path==='/api/organizations')result={organizations:[{id:org,name:'Doers',role:'owner'}]};
   else if(path==='/api/agents')result={agents:[{id:agent,name:'Steve',role:'Operador estratégico'}]};
   else if(path.endsWith('/profiles'))result={profiles:[profile],revision:'team1',capabilities:{edit:true,create:true,integrations:true},integration_catalog:[]};
   else if(path.endsWith('/work/members'))result={members:[{id:actor,name:'Iago',role:'owner'}]};
   else if(path.endsWith('/work')){
    if(route.request().method()==='POST'){
     savedTask={...route.request().postDataJSON(),id:draftId,revision:1};
     result={item:savedTask};
    } else result={work_items:[listed,...savedTask?[savedTask]:[]],projects:[],property_definitions:[],views:[]};
   }
   else if(path.endsWith('/work/'+draftId)){
    if(route.request().method()==='PATCH'){
     const {expected_revision,idempotency_key,...fields}=route.request().postDataJSON();
     assert.equal(expected_revision,savedTask.revision);
     savedTask={...savedTask,...fields,revision:savedTask.revision+1};
    }
    result={item:savedTask};
   }
   else if(path.endsWith('/deliveries'))result={deliveries:[],revision:savedTask.revision,total:0,has_more:false,capabilities:{}};
   else if(path.endsWith('/comments'))result={comments:[],revision:savedTask.revision,total:0,has_more:false};
   else if(path.endsWith('/files'))result={files:[],has_more:false};
   else if(path.includes('/office/conversations'))result={enabled:true,capabilities:{chat:true},conversations:[]};
   else if(path.endsWith('/office'))result={organization_id:org,agent_id:agent,profiles:[profile],observed_at:new Date().toISOString(),source:'fixture',connection:{status:'connected'}};
   else if(path.endsWith('/provider'))result={enabled:false,profile_id:'default'};
   else if(/\/workspace-(pages|databases)$/.test(path))result={items:[],databases:[],views:[]};
   else if(path.includes('/integrations/'))result={enabled:false,connected:false};
  else throw new Error('Unhandled fixture request: '+path);
   await route.fulfill({contentType:'application/json',body:JSON.stringify(result)});
  });
  await page.goto((process.env.DOERS_FIXTURE_BASE_URL||'http://127.0.0.1:8879')+'/dist/index.html#work/tasks');
  await page.locator('.wk-toolbar [data-action="new"]').waitFor({timeout:10000}).catch(async error=>{console.error(JSON.stringify({errors,text:(await page.locator('body').innerText()).slice(0,1500)}));throw error;});
  await page.locator('[data-quick-view="review"]').click();assert.equal(await page.locator('.wk-title').count(),1);assert.equal(await page.locator('[data-quick-view="review"]').getAttribute('aria-pressed'),'true');
  await page.locator('[data-quick-view="mine"]').click();assert.equal(await page.locator('.wk-title').count(),0);
  await page.locator('[data-quick-view="today"]').click();assert.equal(await page.locator('.wk-title').count(),0);
  await page.locator('[data-quick-view="today"]').click();assert.equal(await page.locator('.wk-title').count(),1);
  assert.equal(await page.locator('#wk-filter-panel').isVisible(),false);
  await page.locator('[data-action="toggle-filters"]').click();await page.locator('[name="statusFilter"]').selectOption('waiting');
  await page.locator('[data-action="toggle-filters"]').click();assert.equal(await page.locator('#wk-filter-panel').isVisible(),false);assert.equal(await page.locator('.wk-title').count(),1);
  assert.match(await page.locator('.wk-active-filters').innerText(),/Para revisar/);await page.screenshot({path:`${screenshotDir}/work-list-${width}.png`});
  await page.locator('[data-action="clear-filters"]').click();
  await page.locator('.wk-toolbar [data-action="new"]').click();
  const dialog=page.locator('.wk-dialog');
  const openHelp=async()=>{
   const help=dialog.locator('[data-action="help"]');
   if(!await help.isVisible())await dialog.locator('.wk-page-menu>summary').click();
   await help.click();
  };
  await dialog.locator('[data-property-field="assignee_profile_id"]').click();await page.getByRole('option',{name:/Steve/}).click();
  await dialog.locator('.wk-more-properties>summary').focus();await page.keyboard.press('Shift+Tab');assert.equal(await page.evaluate(()=>document.activeElement.name),'expected_delivery','property disclosure preserves keyboard navigation');
  const draft={title:'Tarefa de teste',description:'Descrição preservada',due_at:'2026-12-10T14:30',execute_at:'2026-12-09T09:15'};
  for(const [name,value] of Object.entries(draft)){
   if(name==='description'){await dialog.locator('.tiptap').fill(value);continue;}if(!name.endsWith('_at')){await dialog.locator(`[name="${name}"]`).fill(value);continue;}
   if(name==='execute_at'){
    await dialog.locator('[data-wk-detail=execution-menu]>summary').click();
    await dialog.locator('[data-wk-detail=schedule]>summary').click();
   }
   await dialog.locator(`[data-date-open="${name}"]`).click();
   const picker=page.locator('.wk-date-picker');await picker.waitFor();await page.screenshot({path:`${screenshotDir}/work-date-${width}.png`});const [ymd,time]=value.split('T'),[year,month,day]=ymd.split('-');
   await picker.locator('[data-date-text]').fill(`${day}/${month}/${year}`);await picker.locator('[data-date-time]').fill(time);
   const bounds=await picker.boundingBox();assert(bounds&&bounds.x>=0&&bounds.y>=0&&bounds.x+bounds.width<=width+1&&bounds.y+bounds.height<=641,`${width}: date picker fits viewport`);
   await picker.locator('[data-date-action="apply"]').click();assert.equal(await picker.count(),0);
  }
  await dialog.locator('[data-date-open="due_at"]').click();await page.keyboard.press('Escape');assert.equal(await page.locator('.wk-date-picker').count(),0);assert.equal(await dialog.isVisible(),true,'Escape only closes date picker');
  await dialog.locator('.wk-form-body').evaluate(el=>el.scrollTop=0);await page.screenshot({path:`${screenshotDir}/work-page-${width}.png`});assert.equal(await dialog.locator('[data-task-editor]').innerText().then(t=>t.includes('Abrindo editor')),false);await openHelp();
  const steve=page.locator('.pa-drawer');await steve.waitFor({state:'visible'});assert.match(await steve.locator('.pa-context').innerText(),/Nova tarefa|Tarefa de teste/);
  if(width>=1101){
   const a=await dialog.boundingBox(),b=await steve.boundingBox();
   assert(a&&b&&a.x+a.width<=b.x+1,`${width}: task and Steve must not overlap`);
   for(const name of Object.keys(draft)){
    const field=dialog.locator(name==='description'?'.tiptap':name.endsWith('_at')?`[data-date-open="${name}"]`:`[name="${name}"]`);await field.scrollIntoViewIfNeeded();
    assert.equal(await field.evaluate(el=>{const r=el.getBoundingClientRect(),hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return el===hit||el.contains(hit)}),true,`${width}: ${name} reachable`);
   }
   const fullPage=dialog.locator('[data-action="expand-page"]');await fullPage.scrollIntoViewIfNeeded();
   assert.equal(await fullPage.evaluate(el=>{const r=el.getBoundingClientRect(),hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return el===hit||el.contains(hit)}),true,`${width}: full page action reachable`);
  } else {
   assert.equal(await dialog.evaluate(el=>el.inert||!!el.closest('[inert]')||getComputedStyle(el).visibility==='hidden'||getComputedStyle(el).display==='none'),true,`${width}: task must be hidden or inert while Steve is open`);
  }
  await page.screenshot({path:`${screenshotDir}/work-assistant-${width}.png`});
  await steve.locator('[data-pa-message]').focus();await page.keyboard.press('Escape');await steve.waitFor({state:'hidden'});
  assert.equal(await dialog.isVisible(),true,`${width}: Escape preserves work dialog`);
  for(const [name,value] of Object.entries(draft))assert.equal(await dialog.locator(`[name="${name}"]`).inputValue(),value,`${width}: ${name} preserved`);
  await openHelp();await steve.waitFor({state:'visible'});
  await steve.locator('[data-pa="close"]').click();await steve.waitFor({state:'hidden'});
  for(const [name,value] of Object.entries(draft))assert.equal(await dialog.locator(`[name="${name}"]`).inputValue(),value,`${width}: ${name} preserved after close`);
  const fullPage=dialog.locator('[data-action="expand-page"]');await fullPage.scrollIntoViewIfNeeded();
  assert.equal(await fullPage.evaluate(el=>{const r=el.getBoundingClientRect(),hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return el===hit||el.contains(hit)}),true,`${width}: launcher must not cover full page action`);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,`${width}: horizontal overflow`);
  assert.deepEqual(errors,[]);await page.close();console.log(`PASS ${width}x640`);
 }
}finally{await browser.close();}
