// Synthetic server exercises the actual shell/editor. Never writes a production task.
import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
const {chromium}=await import(process.env.DOERS_BROWSER_MODULE||'playwright');
const browser=await chromium.launch({headless:true,executablePath:process.env.DOERS_BROWSER_EXECUTABLE||undefined});
const org='11111111-1111-4111-8111-111111111111',parent='22222222-2222-4222-8222-222222222222',actor='33333333-3333-4333-8333-333333333333',wid='44444444-4444-4444-8444-444444444444';
const output=process.env.DOERS_SCREENSHOT_DIR||'/tmp/doers-native-task-page';await mkdir(output,{recursive:true});
try{for(const width of [1470,390]){
 const context=await browser.newContext({viewport:{width,height:900},reducedMotion:'reduce'}),page=await context.newPage(),writes=[],errors=[],replays=new Map();
 let linkedTitle='Proposta para revisar';
 let server={id:wid,title:'Tarefa para edição',description:'Texto inicial',document:{type:'doc',content:[{type:'paragraph',content:[{type:'text',text:'Texto inicial'}]}]},revision:1,status:'todo',assignee_profile_id:null,assignee_user_id:actor,property_values:{}},hold=null,holdFirst=false,loseCommitted=false,conflictNext=false;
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
  else if(p.includes('/blocks/')&&p.endsWith('/rows')){const blockId=p.split('/blocks/')[1].split('/')[0];const node=server.document?.content?.find(n=>n.type==='linkedWorkView'&&n.attrs.blockId===blockId);assert(node,'view fetch waits for persisted block');result={view:{id:'55555555-5555-4555-8555-555555555555',name:'Entregas da equipe',layout:'table'},rows:[{id:'other-task',title:linkedTitle,status:'waiting',due_at:null}],has_more:false};}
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
  else if(p.endsWith('/work'))result={work_items:[server],projects:[],views:[{id:'55555555-5555-4555-8555-555555555555',name:'Entregas da equipe',layout:'table',config:{}}],property_definitions:[],shared:true,has_more:false};
  else if(p.endsWith('/provider'))result={enabled:false};
  else if(/\/workspace-(pages|databases)$/.test(p))result={items:[],databases:[],views:[]};
  else throw Error('Unhandled fixture '+p+' '+req.method());
  await route.fulfill({contentType:'application/json',body:JSON.stringify(result)});
 });
 const open=async()=>{await page.goto((process.env.DOERS_FIXTURE_BASE_URL||'http://127.0.0.1:8879')+'/dist/index.html#work/tasks');await page.locator(`[data-open="${wid}"]`).first().click();await page.locator('.tiptap').waitFor();};
 const saved=async()=>page.waitForFunction(()=>document.querySelector('.wk-save-status')?.textContent.includes('Todas as alterações salvas'),null,{timeout:15000});
 await open();await page.getByRole('button',{name:'Tela inteira',exact:true}).click();
 const title=page.locator('[name=title]');await title.fill('Preparar apresentação da plataforma e do Steve para Gustavão');
 const editor=page.locator('.tiptap');await editor.fill('Contexto e referências para a apresentação.');await page.keyboard.press('End');await page.keyboard.press('Enter');await page.keyboard.type('/titulo');await page.getByRole('option',{name:'Título 2',exact:true}).click();await page.keyboard.type('Entregas relacionadas');await page.keyboard.press('Enter');await page.keyboard.type('/visual');await page.getByRole('option',{name:'Visualização vinculada de tarefas',exact:true}).click();await page.getByRole('option',{name:'Entregas da equipe',exact:true}).click();
 await page.locator('.task-linked-view').getByRole('button',{name:linkedTitle,exact:true}).waitFor();await saved();const linked=server.document.content.find(n=>n.type==='linkedWorkView');assert(linked?.attrs.blockId);assert.equal(linked.attrs.viewId,'55555555-5555-4555-8555-555555555555');assert.equal(JSON.stringify(server.document).includes('Proposta para revisar'),false,'referenced rows are not copied into document');
 linkedTitle='Proposta atualizada na base';await page.getByRole('button',{name:'Atualizar visualização vinculada',exact:true}).click();await page.locator('.task-linked-view').getByRole('button',{name:linkedTitle,exact:true}).waitFor();assert.equal(server.description.includes('Proposta atualizada na base'),false);
 await page.screenshot({path:`${output}/page-${width}.png`});await page.reload();await page.locator(`[data-open="${wid}"]`).first().click();await page.locator('.task-linked-view').getByRole('button',{name:linkedTitle,exact:true}).waitFor();assert.equal(server.document.content.find(n=>n.type==='linkedWorkView').attrs.blockId,linked.attrs.blockId,'reload keeps block identity');
 assert.deepEqual(errors,[]);await context.close();console.log(`PASS ${width}: fullscreen, multiline title, live linked block flush, no copied rows and persisted identity after reload.`);
}}finally{await browser.close();}
