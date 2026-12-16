import assert from 'node:assert/strict';
const {chromium}=await import(process.env.DOERS_BROWSER_MODULE||'playwright');
const browser=await chromium.launch({headless:true,executablePath:process.env.DOERS_BROWSER_EXECUTABLE||undefined,args:['--enable-unsafe-swiftshader']});
const org='11111111-1111-4111-8111-111111111111',parent='22222222-2222-4222-8222-222222222222',actor='33333333-3333-4333-8333-333333333333',cid='44444444-4444-4444-8444-444444444444',rid='55555555-5555-4555-8555-555555555555';
const people=[{id:'default',name:'Steve',visible:true},{id:'nico',name:'Nico',visible:true}].map(p=>({...p,role:'Agente',revision:'one',capabilities:{edit:true},appearance:{}}));
const values={title:'Preparar resumo',description:'Escrever o resumo solicitado.',expected_delivery:'Resumo na conversa de execução.',assignee_profile_id:'nico',execute_at:'2026-11-18T09:00:00-03:00',due_at:'2026-11-19T18:00:00-03:00',timezone:'America/Sao_Paulo'};
try{for(const mode of ['floating','conversation']){
 const page=await browser.newPage({viewport:{width:1470,height:900},reducedMotion:'reduce'}),writes=[],errors=[];let created=mode==='conversation';
 page.on('pageerror',e=>errors.push(e.message));
 const convo=()=>({id:cid,kind:'chat',purpose:mode==='floating'?'panel_assistant':null,title:'Organizar trabalho',profile_ids:[mode==='floating'?'default':'nico'],status:'completed',messages:[{id:'reply',role:'assistant',text:'Preparei a tarefa para revisão.'}],runs:[{id:rid,status:'completed',profile_id:mode==='floating'?'default':'nico'}],work_proposal:{values,conversation_id:cid,result_id:rid}});
 const snapshot=()=>({enabled:true,capabilities:{chat:true,meetings:true},conversations:created?[convo()]:[]});
 await page.route('**/vendor/supabase.js',r=>r.fulfill({contentType:'text/javascript',body:`export function createClient(){const session={user:{id:'${actor}'},access_token:'fixture'};return{auth:{initialize:async()=>({error:null}),getSession:async()=>({data:{session}}),onAuthStateChange:()=>({data:{subscription:{unsubscribe(){}}}})}}}`}));
 await page.route('**/api/**',async route=>{const req=route.request(),u=new URL(req.url()),p=u.pathname,body=req.postDataJSON();let result;
  if(p==='/api/config')result={mode:'supabase',configured:true,auth:{url:'https://auth.example.test',publishable_key:'fixture'}};
  else if(p==='/api/session')result={user:{id:actor}};
  else if(p==='/api/organizations')result={organizations:[{id:org,name:'Doers',role:'owner'}]};
  else if(p==='/api/agents')result={agents:[{id:parent,name:'Steve'}]};
  else if(p.endsWith('/profiles'))result={profiles:people,capabilities:{create:true},revision:'one'};
  else if(p.endsWith('/office'))result={profiles:people,source:'fixture',observed_at:new Date().toISOString(),connection:{status:'connected'}};
  else if(p.includes('/office/conversations')){if(req.method()==='POST'){created=true;writes.push({kind:'chat',body});}result={...snapshot(),conversation_id:created?cid:undefined};}
  else if(p.endsWith('/work/members'))result={members:[{id:actor,name:'Iago',role:'owner'}],mention_agents:[],mention_agent_id:parent,mention_agent_next_offset:null};
  else if(p.endsWith('/deliveries'))result={deliveries:[],revision:1,total:0,has_more:false,approval:null,capabilities:{comment:true,request_revision:false,approve_delivery:false}};
  else if(p.endsWith('/comments'))result={comments:[],revision:1,total:0,has_more:false};
  else if(p.endsWith('/files'))result={files:[],has_more:false};
  else if(p.endsWith('/provider/models')){const profile=new URL(req.url()).searchParams.get('profile_id')||'default';result={profile_id:profile,models:[{id:`modelo-${profile}`,name:`Modelo ${profile}`}]};}
  else if(p.endsWith('/work')){if(req.method()==='POST'){writes.push({kind:'work',method:req.method(),path:p,body});result={work_items:[],item:{...body,id:'saved-task',revision:1},work_id:'saved-task'};}else result={work_items:[],projects:[],views:[],property_definitions:[],has_more:false};}
  else if(p.endsWith('/provider'))result={enabled:false};
  else throw Error('Unhandled request '+p);
  await route.fulfill({contentType:'application/json',body:JSON.stringify(result)});
 });
 await page.goto((process.env.DOERS_FIXTURE_BASE_URL||'http://127.0.0.1:8879')+'/dist/index.html#'+(mode==='floating'?'work':'office'));
 if(mode==='floating'){await page.locator('.pa-launcher').click();await page.locator('[data-pa-message]').fill('Daqui a duas horas, prepare meu resumo.');await page.locator('.pa-compose [type=submit]').click();await page.locator('[data-pa=review-work]').click();}
 else{await page.locator('[data-dock=chat]').click();await page.locator(`[data-conversation="${cid}"]`).click();await page.locator('[data-oa=review-work-proposal]').click();}
 const dialog=page.locator('.wk-dialog');await dialog.waitFor();assert.equal(await dialog.isVisible(),true,`proposal opened in ${mode} mode`);assert.equal(await dialog.locator('[name=title]').inputValue(),values.title);assert.equal(await dialog.locator('[name=assignee_profile_id]').inputValue(),'nico');assert.equal(await dialog.locator('[name=execute_at]').inputValue(),'2026-11-18T09:00');assert.equal(await dialog.locator('[name=due_at]').inputValue(),'2026-11-19T18:00');assert.equal(writes.filter(w=>w.kind==='work').length,0,'review alone never saves');
 await dialog.locator('[name=title]').focus();await page.keyboard.press('Meta+S');await page.waitForFunction(()=>document.querySelector('[data-autosave-status]')?.textContent.includes('Todas as alterações salvas'));const savedWrite=writes.find(w=>w.kind==='work');assert.equal(writes.filter(w=>w.kind==='work').length,1,`explicit save recorded in ${mode} mode`);assert.equal(savedWrite.method,'POST');const saved=savedWrite.body;assert.equal(saved.assignee_profile_id,'nico');assert.equal(saved.conversation_id,cid);assert.equal(saved.result_id,rid);assert.equal(saved.due_at,'2026-11-19T21:00:00.000Z');assert.deepEqual(errors,[]);console.log('PASS managed task review and explicit save:',mode);await page.close();
}}finally{await browser.close();}
