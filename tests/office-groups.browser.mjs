import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
import {join} from 'node:path';

const {chromium}=await import(process.env.DOERS_BROWSER_MODULE||'playwright');
const origin=new URL(process.env.DOERS_FIXTURE_BASE_URL||'http://127.0.0.1:8765');
assert.equal(origin.hostname,'127.0.0.1');
const output=process.env.DOERS_SCREENSHOT_DIR||'test-results/office-groups';
await mkdir(output,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.DOERS_BROWSER_EXECUTABLE});

async function run(width){
 const page=await browser.newPage({viewport:{width,height:850},reducedMotion:'reduce'});
 page.setDefaultTimeout(7000);
 const errors=[];
 page.on('pageerror',error=>errors.push(error.message));
 await page.route('**/*',request=>new URL(request.request().url()).origin===origin.origin?request.continue():request.abort());
 try{
  await page.goto(new URL('/tests/chat-desktop.fixture.html',origin).href);
  await page.waitForFunction(()=>window.fixtureReady);
  await page.evaluate(async()=>{
   window.fixture.ui.destroy();
   const {mountOfficeActions}=await import('/dist/office-actions-ui.js');
   const groups=new Map();
   const records=[];
   const navigation=[];
   let viewOnly=false;
   let threadGate=null,releaseThread=null;
   const profiles=[{id:'default',name:'Steve',role:'Coordenação'},{id:'ana',name:'Ana',role:'Operações'},{id:'lia',name:'Lia',role:'Financeiro'}];
   const meeting={id:'fixture-meeting',kind:'meeting',title:'Revisão de prioridades',profile_ids:['default','ana'],status:'completed',meeting_state:'closed',messages:[],runs:[]};
   const chat={id:'fixture-chat',kind:'chat',title:'Prioridades da semana',profile_ids:['default'],status:'completed',messages:[],runs:[]};
   const snapshot=()=>({enabled:true,read_only:viewOnly,capabilities:{chat:!viewOnly,group:!viewOnly,meetings:!viewOnly,media:!viewOnly},conversations:[],total_counts:{chat:1,group:groups.size,meeting:1}});
   async function onAction(action,payload){
    records.push({action,payload});
    const response=snapshot();
    if(action==='list')return {...response,conversations:payload.kind==='group'?[...groups.values()]:[payload.kind==='meeting'?meeting:chat]};
    if(action==='get'){
     if(threadGate)await threadGate;
     return {...response,conversation:structuredClone(groups.get(payload.conversation_id)||[chat,meeting].find(thread=>thread.id===payload.conversation_id))};
    }
    if(action==='create'){
     const group={id:'fixture-group',kind:payload.kind,title:payload.title,profile_ids:payload.profile_ids,default_responder_profile_id:payload.profile_ids[0],status:'completed',messages:[],runs:[]};
     groups.set(group.id,group);
     return {...snapshot(),conversation_id:group.id,conversation:structuredClone(group)};
    }
    if(action==='message'){
     const group=groups.get(payload.conversation_id);
     const participant=profiles.find(profile=>profile.id===payload.target_profile_id);
     group.messages.push({id:crypto.randomUUID(),role:'user',target_profile_id:participant.id,text:payload.message},{id:crypto.randomUUID(),role:'assistant',profile_id:participant.id,text:'Resposta de '+participant.name+'.'});
     return {...response,conversation_id:group.id,conversation:structuredClone(group)};
    }
    throw Error('Unexpected action '+action);
   }
   const host=document.querySelector('#host');
   window.groupFixture={
    records,navigation,profiles,
    pauseThread(){threadGate=new Promise(resolve=>{releaseThread=resolve;});},
    resumeThread(){threadGate=null;releaseThread?.();},
    mount(standalone,readOnly=false){
     this.ui?.destroy();
     viewOnly=readOnly;
     this.ui=mountOfficeActions(host,{
      profiles,standalone,onAction,readOnly,selectedProfile:'default',
      onModels:async()=>({models:[{id:'fast',name:'Modelo rápido'}]}),
      onReturnToOffice:id=>navigation.push(['office',id]),
      onOpenConversations:id=>navigation.push(['conversations',id]),
      onKindChange:kind=>navigation.push(['kind',kind]),
     });
    },
   };
   window.groupFixture.mount(true);
  });
  const sidebar=page.locator('.oa-sidebar');
  const openSidebar=async()=>{if(!await sidebar.isVisible())await page.locator('[data-oa="sidebar-open"]').click();};
  await page.getByText('Converse com Steve',{exact:true}).waitFor();
  const model=page.getByRole('combobox',{name:'Modelo desta conversa',includeHidden:true});
  assert(await model.isHidden());
  await page.locator('.oa-model-options summary').click();
  await model.selectOption('fast');
  await page.locator('.oa-model-options summary').click();
  assert.equal(await model.inputValue(),'fast');
  if(width===390)assert(await page.getByRole('button',{name:'Abrir histórico'}).isVisible());
  await openSidebar();
  await page.getByRole('tab',{name:/Grupos/}).click();
  await page.getByRole('button',{name:'Novo grupo',exact:true}).click();
  const title=page.getByRole('textbox',{name:'Nome do grupo'});
  await title.fill('Operação da fazenda');
  await page.getByRole('checkbox',{name:/Steve/}).check();
  await page.getByRole('button',{name:'Criar grupo',exact:true}).click();
  const validation=page.getByRole('alert');
  assert.match(await validation.innerText(),/dois a quatro/);
  assert.equal(await page.evaluate(()=>window.groupFixture.records.filter(row=>row.action==='create').length),0);
  await page.getByRole('checkbox',{name:/Ana/}).check();
  assert(await validation.isHidden());
  await page.screenshot({path:join(output,`grupo-criar-${width}.png`)});
  await page.getByRole('button',{name:'Criar grupo',exact:true}).click();
  await page.getByRole('heading',{name:'Operação da fazenda',exact:true}).waitFor();
  const creation=await page.evaluate(()=>window.groupFixture.records.find(row=>row.action==='create').payload);
  assert.equal(creation.kind,'group');
  assert.deepEqual(creation.profile_ids,['default','ana']);
  assert(!Object.hasOwn(creation,'message'),'Creating the group must not send a prompt.');
  const responder=page.getByRole('combobox',{name:'Agente que vai responder'});
  assert.deepEqual(await responder.locator('option').allTextContents(),['Steve','Ana']);
  await responder.selectOption('ana');
  const compose=page.getByRole('textbox',{name:'Sua mensagem'});
  await compose.fill('Ana, qual é a prioridade desta semana?');
  await compose.press('Enter');
  await page.getByText('Resposta de Ana.',{exact:true}).waitFor();
  assert.equal(await page.locator('.from-agent header strong').textContent(),'Ana');
  assert.equal(await page.locator('.oa-group-target').textContent(),'Para Ana');
  const turn=await page.evaluate(()=>window.groupFixture.records.find(row=>row.action==='message').payload);
  assert.equal(turn.conversation_id,'fixture-group');
  assert.equal(turn.target_profile_id,'ana');
  assert.match(turn.idempotency_key,/^[a-f0-9-]{36}$/i);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.screenshot({path:join(output,`grupo-conversa-${width}.png`)});
  if(width===1440){
   await page.setViewportSize({width:390,height:850});
   await sidebar.waitFor({state:'hidden'});
   assert(await page.getByRole('button',{name:'Abrir histórico'}).isVisible());
   assert(await page.getByText('Resposta de Ana.',{exact:true}).isVisible());
   await page.setViewportSize({width,height:850});
  }
  await openSidebar();
  await page.getByRole('button',{name:'Ver no Escritório',exact:true}).click();
  assert.deepEqual(await page.evaluate(()=>window.groupFixture.navigation.at(-1)),['office','fixture-group']);

  await page.evaluate(()=>{
   window.groupFixture.mount(false);
   window.groupFixture.pauseThread();
   window.groupFixture.ui.show('chat',{conversationId:'fixture-group',focus:false});
  });
  await page.getByText('Abrindo conversa…',{exact:true}).waitFor();
  assert(await page.locator('.oa-compose textarea').isDisabled());
  await page.evaluate(()=>window.groupFixture.resumeThread());
  await page.getByText('Resposta de Ana.',{exact:true}).waitFor();
  assert.equal(await page.locator('.oa-hub').getAttribute('data-conversation-kind'),'group');
  assert.equal(await page.evaluate(()=>window.groupFixture.navigation.filter(row=>row[0]==='kind').at(-1)[1]),'chat');
  await openSidebar();
  await page.getByRole('button',{name:'Abrir em Conversas',exact:true}).click();
  assert.deepEqual(await page.evaluate(()=>window.groupFixture.navigation.at(-1)),['conversations','fixture-group']);
  await page.getByRole('tab',{name:/Reuniões/}).click();
  await page.locator('[data-conversation="fixture-meeting"]').click();
  await page.getByRole('heading',{name:'Revisão de prioridades',exact:true}).waitFor();
  assert.equal(await page.locator('.oa-hub').getAttribute('data-conversation-kind'),'meeting');

  await page.evaluate(()=>window.groupFixture.mount(true,true));
  await openSidebar();
  await page.getByRole('tab',{name:/Grupos/}).click();
  await page.locator('[data-conversation="fixture-group"]').click();
  await page.getByText('Resposta de Ana.',{exact:true}).waitFor();
  assert(await page.getByRole('textbox',{name:'Sua mensagem'}).isDisabled());
  assert(await page.getByRole('button',{name:'Novo grupo',exact:true,includeHidden:true}).isDisabled());
  assert.deepEqual(errors,[]);
  console.log(`PASS ${width}px: named group, explicit responder, message authors, preserved ID, separate meeting.`);
 }finally{await page.close();}
}

try{await run(1440);await run(390);}
finally{await browser.close();}
