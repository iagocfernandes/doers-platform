// Intercepted synthetic account; never writes production or starts inference.
import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
const {chromium}=await import(process.env.DOERS_BROWSER_MODULE||'playwright');
const browser=await chromium.launch({headless:true,executablePath:process.env.DOERS_BROWSER_EXECUTABLE||undefined,args:['--enable-unsafe-swiftshader']});
const org='11111111-1111-4111-8111-111111111111',parent='22222222-2222-4222-8222-222222222222',actor='33333333-3333-4333-8333-333333333333',diego='44444444-4444-4444-8444-444444444444';
const cid='55555555-5555-4555-8555-555555555555',rid='66666666-6666-4666-8666-666666666666',wid='77777777-7777-4777-8777-777777777777';
const profiles=[{id:'default',name:'Steve'},{id:'nico',name:'Nico'}].map(p=>({...p,visible:true,role:'Agente',revision:'one',appearance:{}}));
const output=process.env.DOERS_SCREENSHOT_DIR||'/tmp/doers-chat-work-inline-review';await mkdir(output,{recursive:true});
try{for(const width of [1470,390])for(const mode of ['office','floating']){
 const page=await browser.newPage({viewport:{width,height:900},reducedMotion:'reduce'}),writes=[],errors=[];
 let created=false,item={id:wid,revision:1,title:'Preparar briefing de teste',description:'Organizar o contexto da reunião.',expected_delivery:'Briefing revisado.',assignee_profile_id:mode==='office'?'nico':null,assignee_user_id:mode==='floating'?diego:null,assignee_name:mode==='floating'?'Diego Amorim':'Nico',status:'todo',due_at:null,execution:{state:'unscheduled'}};
 const convo=()=>({id:cid,kind:'chat',purpose:mode==='floating'?'panel_assistant':null,title:'Organizar trabalho',profile_ids:['default'],status:'completed',messages:[{id:rid,role:'assistant',text:'Registro solicitado processado.'}],runs:[],work_actions:[{result_id:rid,action:'create',state:item.execution.state==='unscheduled'?'created':item.execution.state,work_id:wid,item}]});
 page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/vendor/supabase.js',r=>r.fulfill({contentType:'text/javascript',body:`export function createClient(){const session={user:{id:'${actor}'},access_token:'fixture'};return{auth:{initialize:async()=>({error:null}),getSession:async()=>({data:{session}}),onAuthStateChange:()=>({data:{subscription:{unsubscribe(){}}}})}}}`}));
 await page.route('**/api/**',async route=>{
  const req=route.request(),path=new URL(req.url()).pathname;let result;
  if(path==='/api/config')result={mode:'supabase',configured:true,auth:{url:'https://auth.example.test',publishable_key:'fixture'}};
  else if(path==='/api/session')result={user:{id:actor}};
  else if(path==='/api/organizations')result={organizations:[{id:org,name:'Doers',role:'owner'}]};
  else if(path==='/api/agents')result={agents:[{id:parent,name:'Steve'}]};
  else if(path.endsWith('/profiles'))result={profiles,revision:'one',capabilities:{create:true}};
  else if(path.endsWith('/provider/models')){
   const {searchParams}=new URL(req.url()),profile=searchParams.get('profile_id')||'default';
   assert.equal(path,`/api/agents/${parent}/provider/models`);
   assert.equal(searchParams.get('organization_id'),org);
   assert(profiles.some(person=>person.id===profile));
   result={profile_id:profile,models:[{id:`modelo-${profile}`,name:`Modelo ${profile}`}]};
  }
  else if(path.endsWith('/office'))result={organization_id:org,agent_id:parent,profiles,observed_at:new Date().toISOString(),source:'fixture',connection:{status:'connected'}};
  else if(path.includes('/office/conversations')){
   if(req.method()==='POST'){created=true;writes.push({kind:'chat',body:req.postDataJSON()});}
   result={enabled:true,capabilities:{chat:true,meetings:true},conversations:created?[convo()]:[],...(created?{conversation_id:cid}:{})};
  }else if(path.endsWith('/work/'+wid)||path.endsWith('/work/'+wid+'/execution')){
   const body=req.postDataJSON();assert.equal(body.expected_revision,item.revision);assert(body.idempotency_key);writes.push({kind:'work',path,body});
   if(req.method()==='PATCH'){const {expected_revision,idempotency_key,...changes}=body;item={...item,...changes,revision:item.revision+1};}
   else item={...item,revision:item.revision+1,execution:{state:body.action==='cancel'?'cancelled':body.action==='schedule'?'pending':'queued',execute_at:body.execute_at||null}};
   result={item};
  }else if(path.endsWith('/work'))result={work_items:created?[item]:[],projects:[],views:[],property_definitions:[]};
  else if(path.endsWith('/work/members'))result={members:[{id:actor,name:'Iago'},{id:diego,name:'Diego Amorim'}]};
  else if(path.endsWith('/provider'))result={enabled:false};
  else throw Error('Unhandled fixture request '+path);
  await route.fulfill({contentType:'application/json',body:JSON.stringify(result)});
 });
 await page.goto((process.env.DOERS_FIXTURE_BASE_URL||'http://127.0.0.1:8879')+'/dist/index.html#'+(mode==='office'?'office':'work'));
 if(mode==='office'){await page.locator('[data-dock="chat"]').click();await page.locator('[name="chat-model"] option[value="modelo-default"]').waitFor({state:'attached'});await page.locator('[name="work-prompt"]').fill('Delegue este briefing ao Nico.');await page.locator('.oa-compose [type="submit"]').click();}
 else{await page.locator('.pa-launcher').click();await page.locator('[data-pa-message]').fill('Crie esta tarefa completa para o Diego.');await page.locator('.pa-compose [type="submit"]').click();}
 const card=page.locator('.cwa-card');await card.waitFor();assert.equal(await page.locator('.wk-dialog').count(),0,'creation is acknowledged in chat without opening a task form');assert.equal(writes.filter(w=>w.kind==='work').length,0,'reading a completed action never repeats task creation');
 assert((await card.innerText()).includes(mode==='office'?'Nico':'Diego Amorim'));
 await card.locator('[data-work-action="edit"]').click();await card.locator('[data-field="title"]').fill('Briefing ajustado no chat');await card.locator('[data-field="description"]').fill('Contexto e próximos passos revisados.');await card.locator('[data-work-action="save"]').click();await page.waitForFunction(()=>document.querySelector('.cwa-card h4')?.textContent==='Briefing ajustado no chat');
 assert.equal(writes.filter(w=>w.kind==='work').length,1);assert.equal(item.description,'Contexto e próximos passos revisados.');
 if(mode==='office'){
  await card.locator('[data-field="execute_at"]').fill('2026-12-10T18:30');await card.locator('[data-work-action="schedule"]').click();await page.waitForFunction(()=>document.querySelector('.cwa-card')?.textContent.includes('Execução agendada'));
  assert.equal(writes.at(-1).body.execute_at,'2026-12-10T21:30:00.000Z');assert.equal(writes.at(-1).body.timezone,'America/Sao_Paulo');
 }else assert.equal(await card.locator('[data-work-action="run"],[data-work-action="schedule"]').count(),0,'human assignment is registered without an agent execution');
 await page.screenshot({path:`${output}/${mode}-${width}.png`});assert.deepEqual(errors,[]);await page.close();console.log(`PASS ${mode} ${width}: saved task, human/exact agent, inline revision and scheduling without modal.`);
}}finally{await browser.close();}
