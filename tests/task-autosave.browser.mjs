// Synthetic server exercises the actual shell/editor. Never writes a production task.
import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
const {chromium}=await import(process.env.DOERS_BROWSER_MODULE||'playwright');
const browser=await chromium.launch({headless:true,executablePath:process.env.DOERS_BROWSER_EXECUTABLE||undefined});
const org='11111111-1111-4111-8111-111111111111',parent='22222222-2222-4222-8222-222222222222',actor='33333333-3333-4333-8333-333333333333',wid='44444444-4444-4444-8444-444444444444';
const output=process.env.DOERS_SCREENSHOT_DIR||'/tmp/doers-task-autosave';await mkdir(output,{recursive:true});
const widths=process.env.DOERS_VIEWPORT_WIDTHS?.split(',').map(Number)||[1470,390];
try{for(const width of widths){
 const otherId='55555555-5555-4555-8555-555555555555';
 const other={id:otherId,title:'Outra tarefa',revision:1,status:'todo',assignee_user_id:actor,property_values:{}};
 const extra=width>1100?Array.from({length:35},(_,i)=>({...other,id:'extra-'+i,title:'Tarefa adicional '+i})):[];
 const context=await browser.newContext({viewport:{width,height:900},reducedMotion:'reduce'}),page=await context.newPage(),writes=[],errors=[],replays=new Map();
 let server={id:wid,title:'Tarefa para edição',description:'Texto inicial',document:{type:'doc',content:[{type:'paragraph',content:[{type:'text',text:'Texto inicial'}]}]},revision:1,status:'todo',assignee_profile_id:null,assignee_user_id:actor,property_values:{}},hold=null,holdFirst=true,loseCommitted=false,conflictNext=false;
 page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/vendor/supabase.js',r=>r.fulfill({contentType:'text/javascript',body:`export function createClient(){const session={user:{id:'${actor}'},access_token:'fixture-token'};window.fixtureSession=session;return{auth:{initialize:async()=>({error:null}),getSession:async()=>{if(window.holdSession)await new Promise(resolve=>{window.releaseSession=resolve;});return {data:{session}};},onAuthStateChange:()=>({data:{subscription:{unsubscribe(){}}}})}}}`}));
 await page.route('**/api/**',async route=>{
  const req=route.request(),u=new URL(req.url()),p=u.pathname;let result;
  if(p==='/api/config')result={mode:'supabase',configured:true,auth:{url:'https://auth.example.test',publishable_key:'fixture'}};
  else if(p==='/api/session')result={user:{id:actor}};
  else if(p==='/api/organizations')result={organizations:[{id:org,name:'Doers',role:'owner'}]};
  else if(p==='/api/agents')result={agents:[{id:parent,name:'Steve'}]};
  else if(p.endsWith('/profiles'))result={profiles:[{id:'default',name:'Steve',visible:true}],revision:'one'};
  else if(p.endsWith('/office'))result={profiles:[{id:'default',name:'Steve',visible:true}],connection:{status:'connected'},observed_at:new Date().toISOString()};
  else if(p.endsWith('/work/members'))result={members:[{id:actor,name:'Iago'}]};
  else if(p.endsWith('/deliveries'))result={deliveries:[],revision:server.revision,total:0,has_more:false,approval:null,capabilities:{comment:true,request_revision:false,approve_delivery:false}};
  else if(p.endsWith('/comments'))result={comments:[],revision:server.revision,total:0,has_more:false};
  else if(p.endsWith('/files'))result={files:[],has_more:false};
  else if(p.endsWith('/work/'+wid)&&req.method()==='PATCH'){
   assert.equal(u.searchParams.get('organization_id'),org);assert.equal(req.headers().authorization,'Bearer fixture-token');const body=req.postDataJSON();writes.push(structuredClone(body));
   if(replays.has(body.idempotency_key)){assert.deepEqual(body,replays.get(body.idempotency_key));if(loseCommitted){await route.abort('failed');return;}result={item:server};}
   else{
    if(holdFirst){holdFirst=false;await new Promise(resolve=>{hold=resolve;});}
    if(conflictNext){conflictNext=false;server={...server,title:'Título alterado por outro membro',revision:server.revision+1};await route.fulfill({status:409,contentType:'application/json',body:JSON.stringify({detail:{message:'A tarefa mudou em outro lugar.'}})});return;}
    assert.equal(body.expected_revision,server.revision);assert(body.idempotency_key);replays.set(body.idempotency_key,structuredClone(body));const {expected_revision,idempotency_key,...fields}=body;server={...server,...fields,revision:server.revision+1};
    if(loseCommitted){await route.abort('failed');return;}result={item:server};
   }
  }else if(p.endsWith('/work/'+wid))result={item:server};
  else if(p.endsWith('/work'))result={work_items:[server,other,...extra],projects:[],views:[],property_definitions:[],shared:true,has_more:false};
  else if(p.includes('/office/conversations'))result={enabled:true,capabilities:{chat:true},conversations:[]};
  else if(p.endsWith('/provider'))result={enabled:false};
  else if(/\/workspace-(pages|databases)$/.test(p))result={items:[],databases:[],views:[]};
  else if(p.includes('/integrations/'))result={enabled:false,connected:false};
  else throw Error('Unhandled fixture '+p+' '+req.method());
  await route.fulfill({contentType:'application/json',body:JSON.stringify(result)});
 });
 const open=async()=>{await page.goto((process.env.DOERS_FIXTURE_BASE_URL||'http://127.0.0.1:8879')+'/dist/index.html#work/tasks');await page.locator(`[data-open="${wid}"]`).first().click();await page.locator('.tiptap').waitFor();};
 const saved=async()=>page.waitForFunction(()=>document.querySelector('.wk-save-status')?.textContent.includes('Todas as alterações salvas'),null,{timeout:15000});
 await open();await page.waitForTimeout(1000);assert.equal(writes.length,0,'opening a task does not write');
 await page.locator('[name=title]').fill('Nome enviado primeiro');await page.waitForFunction(()=>document.querySelector('.wk-save-status')?.textContent.includes('Salvando'));
 while(!hold)await new Promise(r=>setTimeout(r,10));
 await page.locator('[name=title]').fill('Nome final');await page.locator('.tiptap').fill('Texto novo digitado durante o envio.');await page.evaluate(()=>window.fixtureEditor=document.querySelector('.tiptap'));hold();
 await saved();assert.equal(server.title,'Nome final');assert.equal(server.description,'Texto novo digitado durante o envio.');assert(writes.length>=2);assert.equal(await page.evaluate(()=>window.fixtureEditor===document.querySelector('.tiptap')),true,'save does not replace the live editor');assert.equal(await page.locator('.tiptap').getAttribute('contenteditable'),'true');
 const list=page.locator('.wk:not(.wk-pages-surface)'),panel=page.locator('.wk-dialog');
 assert.equal(await list.evaluate(el=>el.inert),width<1101);
 assert.equal(await panel.getAttribute('aria-modal'),width<1101?'true':null);
 if(width>=1101){
  await page.locator(`.wk [data-open="${otherId}"]`).scrollIntoViewIfNeeded();
  await page.evaluate(()=>window.scrollTo(0,100));
  const top=await page.evaluate(()=>window.scrollY);
  const table=list.locator('.wk-table-wrap');
  const left=await table.evaluate(el=>{el.scrollLeft=60;return el.scrollLeft;});
  assert(top>0&&left>0);
  await page.getByRole('button',{name:'Tela inteira',exact:true}).click();
  assert.equal(await page.locator('dialog.wk-overlay').evaluate(el=>el.matches(':modal')),true);
  await page.getByRole('button',{name:'Sair da tela inteira',exact:true}).click();
  assert.equal(await page.evaluate(()=>window.scrollY),top,'leaving fullscreen restores vertical list scroll');
  assert.equal(await table.evaluate(el=>el.scrollLeft),left,'leaving fullscreen restores horizontal list scroll');
  const otherTrigger=page.locator(`.wk [data-open="${otherId}"]`);
  const title=page.locator('.wk-dialog [name=title]');
  hold=null;holdFirst=true;
  await title.fill('Rascunho preservado ao trocar de tarefa');
  await page.waitForFunction(()=>document.querySelector('.wk-save-status')?.textContent.includes('Salvando'));
  while(!hold)await new Promise(r=>setTimeout(r,10));
  await otherTrigger.click();
  assert.equal(await title.inputValue(),other.title);
  assert.equal(await otherTrigger.getAttribute('aria-expanded'),'true');
  const firstTrigger=page.locator(`.wk [data-open="${wid}"]`);
  await firstTrigger.click();
  assert.equal(await title.inputValue(),'Rascunho preservado ao trocar de tarefa');
  hold();
  await saved();
  await page.waitForFunction(id=>document.querySelector(`.wk [data-open="${id}"]`)?.textContent.includes('Rascunho preservado'),wid);
  await list.locator('[data-action=toggle-search]').click();
  const search=page.locator('.wk [name=search]');
  await search.fill('Outra tarefa');
  assert.equal(await firstTrigger.count(),0);
  assert.equal(await otherTrigger.count(),1);
  assert.equal(await title.inputValue(),'Rascunho preservado ao trocar de tarefa');
  await search.fill('');
  await otherTrigger.click();
  await page.keyboard.press('Escape');
  assert.equal(await panel.count(),0);
  assert.equal(await page.evaluate(()=>document.activeElement.dataset.open),otherId);
  await firstTrigger.click();
 }
 await panel.locator('.wk-page-menu>summary').click();
 await panel.locator('[data-action=help]').click();
 const assistant=page.locator('.pa-drawer');
 await assistant.waitFor({state:'visible'});
 await page.waitForFunction(()=>document.querySelector('.wk').inert);
 assert.equal(await panel.getAttribute('aria-modal'),'false');
 if(width<1101)assert.equal(await panel.getAttribute('aria-hidden'),'true');
 else {
  const taskBounds=await panel.boundingBox(),assistantBounds=await assistant.boundingBox();
  assert(taskBounds&&assistantBounds&&taskBounds.x+taskBounds.width<=assistantBounds.x+1);
 }
 await assistant.locator('[data-pa="close"]').click();
 await assistant.waitFor({state:'hidden'});
 await page.waitForFunction(mobile=>document.querySelector('.wk').inert===mobile,width<1101);
 assert.equal(await panel.getAttribute('aria-modal'),width<1101?'true':null);
 assert.equal(await panel.getAttribute('aria-hidden'),null);
 await page.screenshot({path:`${output}/saved-${width}.png`});
 loseCommitted=true;await page.locator('[name=title]').fill('Rascunho com resposta perdida');while(!writes.some(x=>x.title==='Rascunho com resposta perdida'))await new Promise(r=>setTimeout(r,20));const pending=writes.find(x=>x.title==='Rascunho com resposta perdida');await page.waitForTimeout(150);await page.reload();loseCommitted=false;await page.locator(`[data-open="${wid}"]`).first().click();await page.locator('.tiptap').waitFor();assert.equal(await page.locator('[name=title]').inputValue(),'Rascunho com resposta perdida');loseCommitted=false;
 await saved();assert(writes.filter(x=>x.idempotency_key===pending.idempotency_key).length>=2,'uncertain request replays with stable key');
 conflictNext=true;await page.locator('[name=title]').fill('Meu título em conflito');await page.waitForFunction(()=>Boolean(document.querySelector('[data-action=conflict-draft]')));assert.equal(await page.locator('[name=title]').inputValue(),'Meu título em conflito');const count=writes.length;await page.waitForTimeout(1200);assert.equal(writes.length,count,'conflict never loops or overwrites');assert.equal(server.title,'Título alterado por outro membro');await page.screenshot({path:`${output}/conflict-${width}.png`});
 await page.locator('[data-action=conflict-current]').click();await page.evaluate(()=>{window.holdSession=true;});const beforeAccountChange=writes.length;await page.locator('[name=title]').fill('Alteração da conta anterior');await page.waitForFunction(()=>typeof window.releaseSession==='function');await page.evaluate(()=>{window.fixtureSession.user.id='99999999-9999-4999-8999-999999999999';window.holdSession=false;window.releaseSession();});await page.waitForTimeout(1200);assert.equal(writes.length,beforeAccountChange,'account change while obtaining token cannot send a stale mutation');
 assert.deepEqual(errors,[]);await context.close();console.log(`PASS ${width}: debounced edits, serialized writes, uninterrupted editor, lost-response reload recovery and explicit conflict.`);
}}finally{await browser.close();}
