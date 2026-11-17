// Synthetic server exercises the actual shell/editor. Never writes a production task.
import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
const {chromium}=await import(process.env.DOERS_BROWSER_MODULE||'playwright');
const browser=await chromium.launch({headless:true,executablePath:process.env.DOERS_BROWSER_EXECUTABLE||undefined});
const org='11111111-1111-4111-8111-111111111111',parent='22222222-2222-4222-8222-222222222222',actor='33333333-3333-4333-8333-333333333333',wid='44444444-4444-4444-8444-444444444444';
const output=process.env.DOERS_SCREENSHOT_DIR||'/tmp/doers-task-autosave';await mkdir(output,{recursive:true});
try{for(const width of [1470,390]){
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
  else if(p.endsWith('/work'))result={work_items:[server],projects:[],views:[],property_definitions:[],shared:true,has_more:false};
  else if(p.endsWith('/provider'))result={enabled:false};
  else throw Error('Unhandled fixture '+p+' '+req.method());
  await route.fulfill({contentType:'application/json',body:JSON.stringify(result)});
 });
 const open=async()=>{await page.goto((process.env.DOERS_FIXTURE_BASE_URL||'http://127.0.0.1:8879')+'/dist/index.html#work');await page.locator(`[data-open="${wid}"]`).first().click();await page.locator('.tiptap').waitFor();};
 const saved=async()=>page.waitForFunction(()=>document.querySelector('.wk-save-status')?.textContent.includes('Todas as alterações salvas'),null,{timeout:15000});
 await open();await page.waitForTimeout(1000);assert.equal(writes.length,0,'opening a task does not write');
 await page.locator('[name=title]').fill('Nome enviado primeiro');await page.waitForFunction(()=>document.querySelector('.wk-save-status')?.textContent.includes('Salvando'));
 while(!hold)await new Promise(r=>setTimeout(r,10));
 await page.locator('[name=title]').fill('Nome final');await page.locator('.tiptap').fill('Texto novo digitado durante o envio.');await page.evaluate(()=>window.fixtureEditor=document.querySelector('.tiptap'));hold();
 await saved();assert.equal(server.title,'Nome final');assert.equal(server.description,'Texto novo digitado durante o envio.');assert(writes.length>=2);assert.equal(await page.evaluate(()=>window.fixtureEditor===document.querySelector('.tiptap')),true,'save does not replace the live editor');assert.equal(await page.locator('.tiptap').getAttribute('contenteditable'),'true');
 await page.screenshot({path:`${output}/saved-${width}.png`});
 loseCommitted=true;await page.locator('[name=title]').fill('Rascunho com resposta perdida');while(!writes.some(x=>x.title==='Rascunho com resposta perdida'))await new Promise(r=>setTimeout(r,20));const pending=writes.find(x=>x.title==='Rascunho com resposta perdida');await page.waitForTimeout(150);await page.reload();loseCommitted=false;await page.locator(`[data-open="${wid}"]`).first().click();await page.locator('.tiptap').waitFor();assert.equal(await page.locator('[name=title]').inputValue(),'Rascunho com resposta perdida');loseCommitted=false;
 await saved();assert(writes.filter(x=>x.idempotency_key===pending.idempotency_key).length>=2,'uncertain request replays with stable key');
 conflictNext=true;await page.locator('[name=title]').fill('Meu título em conflito');await page.waitForFunction(()=>Boolean(document.querySelector('[data-action=conflict-draft]')));assert.equal(await page.locator('[name=title]').inputValue(),'Meu título em conflito');const count=writes.length;await page.waitForTimeout(1200);assert.equal(writes.length,count,'conflict never loops or overwrites');assert.equal(server.title,'Título alterado por outro membro');await page.screenshot({path:`${output}/conflict-${width}.png`});
 await page.locator('[data-action=conflict-current]').click();await page.evaluate(()=>{window.holdSession=true;});const beforeAccountChange=writes.length;await page.locator('[name=title]').fill('Alteração da conta anterior');await page.waitForFunction(()=>typeof window.releaseSession==='function');await page.evaluate(()=>{window.fixtureSession.user.id='99999999-9999-4999-8999-999999999999';window.holdSession=false;window.releaseSession();});await page.waitForTimeout(1200);assert.equal(writes.length,beforeAccountChange,'account change while obtaining token cannot send a stale mutation');
 assert.deepEqual(errors,[]);await context.close();console.log(`PASS ${width}: debounced edits, serialized writes, uninterrupted editor, lost-response reload recovery and explicit conflict.`);
}}finally{await browser.close();}
