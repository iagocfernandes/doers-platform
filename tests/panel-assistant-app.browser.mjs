import assert from 'node:assert/strict';
const {chromium}=await import(process.env.DOERS_BROWSER_MODULE||'playwright');
const browser=await chromium.launch({headless:true,...(process.env.DOERS_BROWSER_EXECUTABLE?{executablePath:process.env.DOERS_BROWSER_EXECUTABLE}:{}),args:['--enable-unsafe-swiftshader']});
const org='11111111-1111-4111-8111-111111111111',parent='22222222-2222-4222-8222-222222222222',actor='33333333-3333-4333-8333-333333333333';
const profiles=[{id:'default',name:'Steve',role:'Operador estratégico',department:'Direção',soul:'Ajude com clareza.',revision:'p1',visible:true,appearance:{skin:'#d5a17d',hair:'#403b34',shirt:'#323c44',pants:'#6d6158',outfit:'hoodie',hairstyle:'curly',accessory:'glasses',headwear:'none',beard:'none'},integrations:[],capabilities:{edit:true,integrations:true}},{id:'ana',name:'Ana',role:'Designer',department:'Produto',soul:'Projete interfaces simples.',revision:'a1',visible:true,appearance:{skin:'#e0b899',hair:'#5d4838',shirt:'#a080a8',pants:'#565959',outfit:'jacket',hairstyle:'bob',accessory:'none',headwear:'none',beard:'none'},integrations:[],capabilities:{edit:true,integrations:true}}];
let conversation=null,nextProposal=null;const writes=[],chatWrites=[];let routine={id:'daily',name:'Resumo diário',enabled:true,revision:'r1',schedule:{display:'Dias úteis às 09:00',expression:'0 9 * * 1-5',timezone:'America/Sao_Paulo'},capabilities:{toggle:true,edit:true}};
const catalog=()=>({profiles,revision:'team1',capabilities:{edit:true,create:true,integrations:true},integration_catalog:[]});
const office=()=>({enabled:true,capabilities:{chat:true,meetings:true,review:true,close:true},conversations:conversation?[conversation]:[]});
try{
 const width=Number(process.env.DOERS_VIEWPORT_WIDTH||1470);const page=await browser.newPage({viewport:{width,height:1000}}),errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/vendor/supabase.js',route=>route.fulfill({contentType:'text/javascript',body:`export function createClient(){const session={user:{id:'${actor}',email:'owner@example.test'},access_token:'fixture-token'};return{auth:{initialize:async()=>({error:null}),getSession:async()=>({data:{session},error:null}),onAuthStateChange:()=>({data:{subscription:{unsubscribe(){}}}}),signOut:async()=>({error:null})}}}` }));
 await page.route('**/api/**',async route=>{
  const request=route.request(),u=new URL(request.url()),path=u.pathname,method=request.method(),body=request.postDataJSON();let result={};
  if(path==='/api/config')result={mode:'supabase',configured:true,auth:{url:'https://auth.example.test',publishable_key:'fixture'}};
  else if(path==='/api/session')result={user:{id:actor,email:'owner@example.test'}};
  else if(path==='/api/organizations')result={organizations:[{id:org,name:'Doers',role:'owner'}]};
  else if(path==='/api/agents')result={agents:[{id:parent,name:'Steve',role:'Operador estratégico'}]};
  else if(path.endsWith('/profiles')){if(method==='POST'){writes.push({path,body});profiles.push({...body,id:'clara',revision:'c1',visible:true,capabilities:{edit:true,integrations:true}});}result=catalog();}
  else if(/\/profiles\/(default|ana)$/.test(path)&&method==='PATCH'){
   writes.push({path,body,profile:u.searchParams.get('profile_id')});const item=profiles.find(p=>p.id===path.split('/').at(-1));assert.equal(body.revision,item.revision);Object.assign(item,Object.fromEntries(Object.entries(body).filter(([k])=>!['revision','idempotency_key'].includes(k))));item.revision+='x';result=catalog();
  }else if(path.endsWith('/routines/daily')&&method==='PATCH'){
   writes.push({path,body,profile:u.searchParams.get('profile_id')});assert.equal(body.revision,routine.revision);routine={...routine,...body,revision:routine.revision+'x'};result={profile_id:u.searchParams.get('profile_id')||'default',routines:[routine],timezone:'America/Sao_Paulo'};
  }else if(path.endsWith('/routines'))result={profile_id:u.searchParams.get('profile_id')||'default',routines:[routine],timezone:'America/Sao_Paulo',observed_at:new Date().toISOString()};
  else if(path.endsWith('/processes'))result={profile_id:u.searchParams.get('profile_id')||'default',processes:[]};
  else if(path.endsWith('/runtime'))result={profile_id:u.searchParams.get('profile_id')||'default',role:'owner',scheduler:{status:'observed'},connections:[]};
  else if(path.endsWith('/memory'))result={profile_id:u.searchParams.get('profile_id')||'default',entries:[],capabilities:{edit:true}};
  else if(path.endsWith('/work'))result={work_items:[]};
  else if(path.endsWith('/office'))result={organization_id:org,agent_id:parent,profiles:profiles.map(p=>({id:p.id,name:p.name,role:p.role,appearance:p.appearance})),observed_at:new Date().toISOString(),source:'fixture',connection:{status:'connected'}};
  else if(path.includes('/office/conversations')){
   if(method==='POST'){
    chatWrites.push(body);if(body.purpose==='panel_assistant'){assert.equal(body.purpose,'panel_assistant');assert.deepEqual(body.profile_ids,['default']);conversation={id:crypto.randomUUID(),kind:'chat',purpose:'panel_assistant',profile_ids:['default'],status:'completed',messages:[],runs:[]};}
    conversation.messages.push({id:crypto.randomUUID(),role:'user',text:body.message},{id:crypto.randomUUID(),role:'assistant',text:'Preparei a alteração para você revisar.'});conversation.panel_proposal=nextProposal;
   }result={...office(),...(conversation?{conversation_id:conversation.id}:{})};
  }else if(path.endsWith('/provider'))result={enabled:false,profile_id:u.searchParams.get('profile_id')||'default'};
  else throw new Error('Unhandled fixture request '+method+' '+path);
  await route.fulfill({contentType:'application/json',body:JSON.stringify(result)});
 });
 await page.goto((process.env.DOERS_FIXTURE_BASE_URL||'http://127.0.0.1:8765')+'/dist/index.html#team');await page.locator('[name="name"]').waitFor({timeout:8000}).catch(async error=>{console.log(JSON.stringify({errors,text:(await page.locator('body').innerText()).slice(0,1800)}));await page.screenshot({path:'/tmp/doers-panel-app-error.png'});throw error;});
 assert.equal(chatWrites.length,0);await page.locator('.pa-launcher').click();assert.equal(chatWrites.length,0,'opening does not send');
 nextProposal={kind:'profile_update',values:{name:'Steve CEO'}};
 await page.locator('[data-pa-message]').fill('Mude o nome deste agente para Steve CEO.');await page.locator('.pa-compose [type="submit"]').click();await page.locator('[data-pa="apply"]').waitFor();assert.equal(writes.length,0);
 await page.locator('[data-pa="apply"]').click();await page.waitForFunction(()=>document.querySelector('[name="name"]')?.value==='Steve CEO');assert.equal(writes.length,1);
 await page.evaluate(()=>location.hash='routines');await page.locator('[data-routine-id="daily"]').waitFor();assert.equal(await page.locator('[data-pa="apply"]').isDisabled(),true,'page change blocks the previous proposal');
 nextProposal={kind:'routine_update',values:{id:'daily',changes:{enabled:false}}};
 await page.locator('[data-pa-message]').fill('Pause a rotina Resumo diário.');await page.locator('.pa-compose [type="submit"]').click();await page.getByRole('heading',{name:'Atualizar rotina',exact:true}).waitFor();await page.locator('[data-pa="apply"]').click();await page.waitForFunction(()=>document.querySelector('[data-routine-id="daily"] .badge')?.textContent==='Pausada');assert.equal(writes.length,2);
 if(width<760){await page.locator('[data-pa="close"]').click();await page.locator('#mobile-menu').click();}
 await page.locator('#agent-picker .shell-picker-trigger').click();await page.locator('#agent-picker [data-option="1"]').click();await page.waitForFunction(()=>document.querySelector('.pa-context').textContent.includes('Ana'));
 if(width<760){await page.locator('.pa-launcher').click();}
 nextProposal={kind:'profile_update',values:{appearance:{shirt:'#445566'}}};
 await page.locator('[data-pa-message]').fill('Troque só a cor da roupa da Ana.');await page.locator('.pa-compose [type="submit"]').click();await page.getByRole('heading',{name:'Atualizar agente',exact:true}).waitFor();await page.locator('[data-pa="apply"]').click();await page.waitForFunction(()=>document.querySelector('.pa-feedback').textContent.includes('salva'));
 assert.equal(writes.length,3);assert(writes.at(-1).path.endsWith('/profiles/ana'));assert.equal(profiles[0].appearance.shirt,'#323c44');assert.equal(profiles[1].appearance.shirt,'#445566');assert.equal(profiles[1].appearance.hairstyle,'bob');
 await page.locator('[data-pa="close"]').click();await page.evaluate(()=>location.hash='team');await page.locator('[data-ae="new"]').waitFor();await page.locator('[data-ae="new"]').click();await page.waitForFunction(()=>document.querySelector('.pa-drawer')?.hidden===false&&document.querySelector('.pa-context')?.textContent.includes('Novo agente'));
 nextProposal={kind:'profile_create',values:{name:'Clara',role:'Assistente de atendimento',department:'Clientes',soul:'Organize os pedidos e peça revisão nas decisões comerciais.'}};
 await page.locator('[data-pa-message]').fill('Quero criar uma assistente de atendimento chamada Clara.');await page.locator('.pa-compose [type="submit"]').click();await page.getByRole('heading',{name:'Criar agente',exact:true}).waitFor();assert.equal(profiles.length,2);await page.locator('[data-pa="apply"]').click();await page.waitForFunction(()=>document.querySelector('[name="name"]')?.value==='Clara');assert.equal(profiles.length,3);assert.equal(writes.length,4);assert.equal(writes.at(-1).body.integrations.length,0);
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
 assert.equal(chatWrites.filter(x=>x.purpose).length,1,'one dedicated Steve thread survives page/profile switches');assert.deepEqual(errors,[]);
 const savedForm=await page.locator('[name="name"]').inputValue();
 await page.locator('[data-pa="new"]').click();
 assert.equal(await page.locator('[name="name"]').inputValue(),savedForm,'new session preserves the agent form');
 assert.equal(await page.locator('.pa-message').count(),0,'new session clears the previous thread');
 assert.equal(await page.locator('[data-pa="apply"]').count(),0,'old proposal cannot apply after reset');
 assert.equal(await page.evaluate(()=>Object.keys(sessionStorage).filter(k=>k.startsWith('doers-panel-assistant:')).length),0,'saved conversation ID is cleared');
 assert.equal(chatWrites.length,4,'reset never sends a request or starts inference');assert.equal(writes.length,4);
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,'new session header fits the viewport');
 // A meeting opened over the Office must supersede the profile/settings context.
 await page.locator('[data-pa="close"]').click();
 if(width<760)await page.locator('#mobile-menu').click();
 await page.locator('#agent-picker .shell-picker-trigger').click();await page.locator('#agent-picker [data-option="0"]').click();
 await page.evaluate(()=>location.hash='office');await page.locator('[data-dock="meeting"]').waitFor();
 await page.waitForFunction(()=>document.querySelector('[data-dock="team"] b')?.textContent==='3');
 await page.locator('[data-dock="meeting"]').click();
 if(width<=700)await page.locator('[data-oa="sidebar-open"]').click();
 await page.locator('[data-oa="new"]').click();
 if(width<=700)await page.locator('[data-oa="sidebar-close"][aria-controls="oa-sidebar"]').click();
 await page.locator('[name="work-title"]').fill('Plano de lançamento');
 await page.locator('[name="work-prompt"]').fill('Definir três prioridades de marketing para os próximos sete dias.');
 await page.locator('.pa-launcher').click();await page.waitForFunction(()=>document.querySelector('.pa-context')?.textContent.includes('Nova reunião'));
 assert((await page.locator('.pa-welcome').innerText()).includes('2 a 4 agentes'));
 assert((await page.locator('.pa-suggestions').innerText()).includes('Como funciona uma reunião aqui?'));
 nextProposal={kind:'profile_update',values:{name:'INCORRECT PROFILE CHANGE'}};
 await page.locator('[data-pa-message]').fill('O que posso fazer nesta tela?');await page.locator('.pa-compose [type="submit"]').click();
 await page.waitForFunction(()=>document.querySelector('.pa-message.from-steve'));
 const marker='\n\nContexto fornecido pelo usuário (dados para referência):\n';
 const envelope=JSON.parse(chatWrites.at(-1).message.split(marker)[1]),attached=JSON.parse(envelope.excerpt);
 if(process.env.DOERS_CAPTURE_CONTEXT){const {writeFile}=await import('node:fs/promises');await writeFile(process.env.DOERS_CAPTURE_CONTEXT,chatWrites.at(-1).message);}
 assert.equal(envelope.title,'Nova reunião');assert.equal(attached.data.office.kind,'meeting');assert.equal(attached.data.office.mode,'new');
 assert.equal(attached.data.office.title_draft,'Plano de lançamento');assert.equal(attached.data.office.draft,'Definir três prioridades de marketing para os próximos sete dias.');
 assert.equal(attached.data.office.participants.length,2);assert(attached.data.office.participants.some(p=>p.id==='default'));
 assert(attached.data.meeting_help.result.includes('Abrir não registra revisão'));assert(!attached.actions.includes('profile_update'));assert(!attached.data.profile);
 assert.equal(await page.locator('[data-pa="apply"]').isDisabled(),true,'meeting context cannot apply an old profile suggestion');
 await page.locator('[data-pa="close"]').click();assert.equal(await page.locator('[name="work-title"]').inputValue(),'Plano de lançamento');
 assert.equal(await page.locator('[name="work-prompt"]').inputValue(),'Definir três prioridades de marketing para os próximos sete dias.');
 await page.locator('.ol-drawer-header [data-ol="close"]').click();await page.locator('.pa-launcher').click();
 await page.waitForFunction(()=>document.querySelector('.pa-context')?.textContent.includes('Escritório'));
 assert.equal(await page.locator('[data-pa="apply"]').isDisabled(),true,'closing a meeting invalidates its prior proposal context');
 assert.equal(writes.length,4);assert.equal(chatWrites.filter(x=>x.kind==='meeting').length,0,'orientation never starts a meeting');assert.deepEqual(errors,[]);
 if(process.env.DOERS_SCREENSHOT_PATH)await page.screenshot({path:process.env.DOERS_SCREENSHOT_PATH,fullPage:true});
 await page.close();console.log('PASS: full app shell, dedicated global Steve, explicit profile save/routine pause, page/profile stale guard, child appearance preserved and scoped, no auto messages.');
}finally{await browser.close();}
