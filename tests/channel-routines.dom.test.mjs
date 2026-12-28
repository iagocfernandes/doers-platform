// Routines of a channel: the panel, the form, the private test and the report in the channel. Fictional company and service.
import test,{after} from 'node:test';
import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';

const dom=new JSDOM('<aside id="menu"></aside><main id="page"></main>',{url:'https://doers.test/#conversations',pretendToBeVisual:true});
const {window}=dom,{document}=window;
window.matchMedia=query=>({media:query,matches:query.includes('pointer: fine'),addEventListener(){},removeEventListener(){}});
for(const name of ['window','document','localStorage','CSS','MutationObserver','HTMLElement','Element','Node','Event','FormData','AbortController','AbortSignal'])if(window[name]!==undefined)Object.defineProperty(globalThis,name,{value:window[name],configurable:true,writable:true});
globalThis.window=window;globalThis.CSS??={escape:value=>String(value).replace(/["\\]/g,'\\$&')};
const {mountConversations}=await import('../dist/conversations-page.js');
const {channelPlace,channelRequest}=await import('../dist/channels-page.js');
const {readSchedule,spokenMoment,spokenSchedule,writeSchedule}=await import('../dist/channel-routines.js');
const {richText}=await import('../dist/office-actions-ui.js');
after(()=>{window.close();setTimeout(()=>process.exit(process.exitCode||0),50);});

const settle=async(turns=6)=>{for(let i=0;i<turns;i++)await new Promise(resolve=>setTimeout(resolve,2));};
const uuid=number=>'00000000-0000-4000-8000-'+String(number).padStart(12,'0');
const MARKETING=uuid(1),VENDAS=uuid(2),REPORT=uuid(11),WEEKLY=uuid(31),NEW=uuid(32),TEST=uuid(41);
const DAY='2026-12-20T12:00:00Z',ZONE='America/Sao_Paulo',at=(suffix='',id=MARKETING)=>`canal-${id}${suffix&&'-'+suffix}`;
const profiles=[{id:'default',name:'Steve',role:'Direção'},{id:'ana',name:'Ana',role:'Vendas'}];
const routine=(id,more={})=>({id,profile_id:'ana',name:'Relatório da semana',prompt:'Compare com a semana anterior',schedule:{expression:'0 9 * * 1',timezone:ZONE},enabled:true,next_run_at:'2026-12-21T12:00:00Z',revision:'r1',busy:false,quiet_at:null,failed_at:null,publications:[],...more});
const post=(id,seq,text,more={})=>({id,seq,author_id:'beto',author_name:'Beto',profile_id:null,text,mentions:[],attachments:[],refused:[],reply_files:0,routine_id:null,created_at:DAY,removed:false,can_remove:false,replies:0,unread:false,last_reply_at:null,repliers:[],working_profile_ids:[],needs_you:false,...more});

function company({manage=true}={}){
 const state={manage,failing:null,test:null,routines:[routine(WEEKLY,{publications:[{post_id:REPORT,channel_id:MARKETING,created_at:DAY,replies:2}]})],
  posts:[post(uuid(12),1,'Bom dia'),post(REPORT,2,'# Semana\n'+'Linha do relatório.\n'.repeat(20),{author_id:null,author_name:'',profile_id:'ana',routine_id:WEEKLY})]};
 const channels=[{id:MARKETING,name:'marketing',unread:false},{id:VENDAS,name:'vendas',unread:false}];
 state.view=(id,thread)=>({enabled:true,viewer_id:'me',channels,archived:[],channel:{id,name:channels.find(item=>item.id===id).name,archived:false,last_seq:9,can_manage:manage,can_write:manage},
  routines:state.routines.filter(item=>(item.at||MARKETING)===id),can_manage_routines:state.manage,posts:id===MARKETING?state.posts:[],has_more:false,unread_threads:[],
  thread:thread?{root:state.posts.find(item=>item.id===thread),posts:[],has_more:false,calls:[]}:null});
 const change=(id,more)=>{state.routines=state.routines.map(item=>item.id===id?{...item,...more}:item);};
 state.answer=(action,{channel_id:id,routine_id:rid,body={},thread,test_id:tid})=>{
  if(action==='channel_list')return {enabled:true,viewer_id:'me',channels,archived:[]};
  if(action==='channel_get')return state.view(id,thread);
  if(action==='channel_routine_test'){state.test={id:TEST,profile_id:body.profile_id,status:'running',text:''};return {test:state.test};}
  if(action==='channel_routine_test_get'){assert.equal(tid,TEST);return {test:state.test};}
  if(action==='channel_routine_create'){state.routines=[...state.routines,routine(NEW,{...body,at:id})];return {...state.view(id),routine_id:NEW};}
  if(action==='channel_routine_update'){
   const {idempotency_key:_,revision:__,channel_id:to,...more}=body;change(rid,{...more,...(to?{at:to}:{}),revision:'r2'});return {...state.view(to||id),routine_id:rid};
  }
  if(action==='channel_routine_run'){change(rid,{busy:true,failed_at:null});return {...state.view(id),routine_id:rid};}
  if(action==='channel_routine_remove'){state.routines=state.routines.filter(item=>item.id!==rid);return {...state.view(id),routine_id:rid};}
  return state.view(id||MARKETING);
 };
 state.change=change;return state;
}
async function open({route=at(),service=company()}={}){
 const calls=[],routes=[],page=document.querySelector('#page');
 window.HTMLElement.prototype.getBoundingClientRect=()=>({width:1100,height:700,top:0,left:0,right:0,bottom:0});
 const view=mountConversations(page,{listHost:document.querySelector('#menu'),route,selectedProfile:'default',userName:()=>'Bia',onRoute:(id,options={})=>routes.push([id,options]),onStateChange(){},
  onAction:async(action,payload={})=>{
   if(!action.startsWith('channel_'))return {enabled:true,channels:true,capabilities:{chat:true,meeting:true},conversations:[]};
   calls.push([action,payload]);
   if(service.failing?.action===action)throw Object.assign(new Error(service.failing.message),{status:service.failing.status,code:service.failing.code});
   return service.answer(action,payload);
  }});
 view.update({profiles});await settle();
 const one=selector=>document.querySelector(selector),all=selector=>[...document.querySelectorAll(selector)],panel=()=>one('.ch-routines');
 const click=async selector=>{const target=typeof selector==='string'?one(selector):selector;assert.ok(target,String(selector));target.click();await settle();};
 const type=(name,value)=>{const field=one(`[data-rt-field="${name}"]`);field.value=value;field.dispatchEvent(new window.Event('input',{bubbles:true}));return field;};
 const save=async()=>{one('[data-rt-form]').dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true}));await settle();};
 const wake=async()=>{document.dispatchEvent(new window.Event('visibilitychange'));await settle();};
 return {view,service,calls,routes,one,all,panel,click,type,save,wake,sent:action=>calls.filter(([name])=>name===action).map(([,payload])=>payload),last:()=>routes.at(-1),close(){view.destroy();}};
}

test('addresses, requests and the words of a schedule',()=>{
 assert.deepEqual(channelPlace(at('rotinas')),{id:MARKETING,thread:'',routine:'rotinas'});
 for(const name of ['rotina-nova','rotina-'+WEEKLY,'rotina-editar-'+WEEKLY])assert.equal(channelPlace(at(name)).routine,name);
 for(const route of ['canal-novo-rotinas',at('rotina-x'),at('rotinas-'+WEEKLY)])assert.equal(channelPlace(route),null,route);
 assert.equal(channelRequest('channel_routine_run',{channel_id:MARKETING,routine_id:'a/b'}).resource,`office/channels/${MARKETING}/routines/a%2Fb/run`);
 assert.deepEqual(channelRequest('channel_routine_test_get',{test_id:TEST}),{resource:'office/channel-routine-tests/'+TEST,method:'GET',parameters:{}});
 const spoken=expression=>spokenSchedule({expression});
 assert.deepEqual(['0 9 * * *','30 8 * * 1-5','0 9 * * 1','0 17 * * 6,7','5 0 * * 0,1,3'].map(spoken),['Todo dia, às 9h','Dias úteis, às 8h30','Toda segunda, às 9h','Todo sábado e domingo, às 17h','Toda segunda, quarta e domingo, às 0h05']);
 assert.deepEqual(['*/15 * * * *','0 9 1 * *','0 25 * * *',''].map(readSchedule),[null,null,null,null]);
 for(const expression of ['0 9 * * *','30 8 * * 1-5','5 0 * * 0,1,3'])assert.equal(writeSchedule(readSchedule(expression)),expression);
 const now=new Date('2026-12-21T02:00:00Z');
 assert.equal(spokenMoment('2026-12-21T12:00:00Z',ZONE,now),'amanhã, às 9h','the day follows the clock of the routine');
 assert.equal(spokenMoment('2026-12-20T12:00:00Z',ZONE,now),'hoje, às 9h');
 assert.equal(spokenMoment(null),'');
});

test('a table written by an agent is a table, and its cells stay text',()=>{
 const html=richText('Veja:\n| Campanha | Valor |\n|---|---:|\n| **Férias** | R$ 20 |\n| <img src=x> | a \\| b |\nFim');
 const box=document.createElement('div');box.innerHTML=html;
 assert.deepEqual([...box.querySelectorAll('tr')].map(row=>[...row.children].map(cell=>cell.textContent)),[['Campanha','Valor'],['Férias','R$ 20'],['<img src=x>','a | b']]);
 assert.equal(box.querySelector('img'),null);assert.equal(box.querySelectorAll('.is-end').length,3);
 assert.deepEqual([...box.querySelectorAll('p')].map(item=>item.textContent),['Veja:','Fim']);
 for(const text of ['a | b\nc | d','| só uma linha |','```\n| a |\n|---|\n```','a | b\n---'])assert.ok(!richText(text).includes('<table'),text);
});

test('a small text never becomes an enormous table, and a real one stays whole',()=>{
 const wide=richText('a|'.repeat(900)+'\n'+'-|'.repeat(900)+'\n'+'|\n'.repeat(1700)),many=richText('-|-\n'.repeat(2000));
 assert.ok(wide.includes('<table>'));
 for(const html of [wide,many])assert.ok(html.length<400000,String(html.length));
 assert.equal(richText('a|b\n-|-\n'+'1|2\n'.repeat(300)).match(/<tr>/g).length,301);
 const rows=richText('| a | b | c |\n|---|---|---|\n'+'|1|2|3|\n'.repeat(1000));
 assert.equal(rows.match(/<tr>/g).length,1001);assert.ok(!rows.includes('|'));
});

test('the report arrives as a message, short in the channel and whole in its thread',async()=>{
 const app=await open(),report=app.all('.ch-room .ch-post')[1];
 assert.match(report.querySelector('.ch-tag').textContent,/Toda segunda, às 9h/);assert.ok(report.querySelector('.is-cut'));
 assert.equal(app.all('.ch-tag').length,1);
 await app.click(report.querySelector('.ch-more'));assert.equal(app.one('.ch-room .is-cut'),null);
 await app.click(app.one('.ch-tag'));assert.deepEqual(app.last()[0],at('rotina-'+WEEKLY));
 await app.click('.ch-past');assert.equal(app.last()[0],at(REPORT));
 assert.ok(!app.one('.ch-thread:not(.ch-routines) .is-cut'));assert.ok(app.panel().hidden);
 assert.match(app.one('.ch-thread .ch-chips').textContent,/@Ana/,'the agent that published comes called');
 app.close();
});

test('the panel opens beside the channel, and Escape and the button close it',async()=>{
 const app=await open(),pill=()=>app.one('.ch-pill');
 assert.equal(pill().textContent,'1 rotina');assert.equal(pill().getAttribute('aria-expanded'),'false');
 await app.click('.ch-pill');assert.equal(app.last()[0],at('rotinas'));assert.equal(pill().getAttribute('aria-expanded'),'true');
 assert.match(app.panel().textContent,/Relatório da semana.*Toda segunda, às 9h.*Próxima/s);
 app.panel().querySelector('.ch-scroll').dispatchEvent(new window.KeyboardEvent('keydown',{key:'Escape',bubbles:true}));await settle();
 assert.deepEqual(app.last(),[at(),{back:true}]);assert.ok(app.panel().hidden);assert.equal(document.activeElement,pill());
 app.close();
});

test('who only reads sees the routines and nothing to change them',async()=>{
 const app=await open({service:company({manage:false}),route:at('rotinas')});
 assert.equal(app.all('.ch-switch,[data-rt="new"]').length,0);
 await app.click('[data-rt="open"]');
 assert.equal(app.all('[data-rt="run"],[data-rt="edit"],[data-rt="remove"],.ch-switch').length,0);assert.equal(app.all('.ch-past').length,1);
 app.close();
 const typed=await open({service:company({manage:false}),route:at('rotina-nova')});
 assert.equal(typed.one('[data-rt-form]'),null);typed.close();
});

test('creating asks for what is missing, names the routine alone and does not repeat a request',async()=>{
 const app=await open({route:at('rotina-nova')});
 await app.save();assert.match(app.panel().textContent,/Diga o que o agente deve fazer/);assert.equal(document.activeElement.id,'rt-prompt');
 app.type('prompt','Resuma as vendas da semana para a equipe');
 await app.click('[data-key="day-1"]');await app.save();assert.match(app.panel().textContent,/Escolha pelo menos um dia/);
 await app.click('[data-key="day-5"]');await app.click('[data-key="day-3"]');app.type('time','08:30');await app.click('[data-key="who-ana"]');
 assert.equal(app.one('#rt-prompt').value,'Resuma as vendas da semana para a equipe','choosing keeps what was typed');
 app.service.failing={action:'channel_routine_create',status:503,message:'Sem resposta do agente.'};await app.save();
 assert.match(app.panel().textContent,/Sem resposta do agente/);app.service.failing=null;await app.save();
 const [first,second]=app.sent('channel_routine_create');
 assert.equal(first.body.idempotency_key,second.body.idempotency_key);
 const {idempotency_key:_,...body}=second.body;
 assert.deepEqual([second.channel_id,body],[MARKETING,{profile_id:'ana',name:'Resuma as vendas da semana',prompt:'Resuma as vendas da semana para a equipe',schedule:{expression:'30 8 * * 3,5',timezone:ZONE}}]);
 assert.deepEqual(app.last(),[at('rotina-'+NEW),{replace:true}]);assert.match(app.panel().textContent,/Rotina criada/);
 const made=app.service.routines.find(item=>item.id===NEW);made.publications=[{post_id:REPORT,channel_id:MARKETING,created_at:DAY,replies:0}];await app.wake();
 assert.doesNotMatch(app.panel().textContent,/Rotina criada/,'after it published, the first publication is no longer ahead');
 await app.click('[data-rt="up"]');await app.click('[data-rt="new"]');assert.equal(app.one('#rt-prompt').value,'','the next one starts empty');
 app.close();
});

test('a reading does not disturb who is typing, and a new routine waits for the person to come back',async()=>{
 const app=await open({route:at('rotina-nova')}),field=app.type('prompt','Resuma as ven');
 field.focus();field.setSelectionRange(6,6);await app.wake();
 assert.equal(app.one('#rt-prompt'),field);assert.equal(field.selectionStart,6);
 await app.click('[data-rt="up"]');await app.click('[data-rt="new"]');assert.equal(app.one('#rt-prompt').value,'Resuma as ven');
 app.close();
});

test('a test is shown only here and publishes nothing',async()=>{
 const app=await open({route:at('rotina-nova')}),{setTimeout:real}=globalThis;
 app.type('prompt','Resuma a semana');
 globalThis.setTimeout=(work,wait,...rest)=>real(work,wait===3000?5:wait,...rest);
 try{
  await app.click('[data-rt="test"]');assert.match(app.panel().textContent,/Só você vê este teste\. Nada foi publicado\.Steve está preparando/);
  assert.ok(app.one('[data-rt="test"]').disabled);
  app.service.test={...app.service.test,status:'done',text:'**Tudo** certo'};await settle(12);
 }finally{globalThis.setTimeout=real;}
 assert.equal(app.one('[data-ch-preview] strong').textContent,'Tudo');assert.equal(app.one('[data-rt="test"]').textContent,'Testar de novo');
 assert.equal(app.sent('channel_routine_create').length,0);
 app.close();
});

test('a test goes on while the person looks elsewhere, and its result is here when they come back',async()=>{
 const app=await open({route:at('rotina-nova')}),{setTimeout:real}=globalThis;
 app.type('prompt','Resuma a semana');await app.click('[data-rt="test"]');await app.click('[data-rt="up"]');
 app.service.test={...app.service.test,status:'done',text:'Pronto enquanto isso'};
 globalThis.setTimeout=(work,wait,...rest)=>real(work,wait===3000?5:wait,...rest);
 try{await app.click('[data-rt="new"]');await settle(12);}finally{globalThis.setTimeout=real;}
 assert.match(app.one('[data-ch-preview]').textContent,/Pronto enquanto isso/);assert.equal(app.sent('channel_routine_test').length,1);
 app.close();
});

test('editing sends only what changed, and may move the routine to another channel',async()=>{
 const app=await open({route:at('rotina-editar-'+WEEKLY)});
 assert.equal(app.all('[data-rt="who"]').length,0,'the agent of a routine does not change');
 await app.save();assert.equal(app.sent('channel_routine_update').length,0);assert.equal(app.last()[0],at('rotina-'+WEEKLY));
 await app.click('[data-rt="edit"]');await app.click('[data-key="kind-daily"]');app.type('channel_id',VENDAS);await app.save();
 const [{body,channel_id:from}]=app.sent('channel_routine_update');delete body.idempotency_key;
 assert.deepEqual([from,body],[MARKETING,{schedule:{expression:'0 9 * * *',timezone:ZONE},channel_id:VENDAS,revision:'r1'}]);
 assert.equal(app.last()[0],at('rotina-'+WEEKLY,VENDAS));assert.match(app.panel().textContent,/Publica em #vendas/);
 app.close();
});

test('a schedule made elsewhere stays as it is until someone chooses another',async()=>{
 const service=company();service.change(WEEKLY,{schedule:{expression:'*/30 8-18 * * *',timezone:'UTC'}});
 const app=await open({service,route:at('rotina-editar-'+WEEKLY)});
 assert.match(app.panel().textContent,/segue um horário próprio/);assert.equal(app.one('[data-rt-field="time"]'),null);
 app.type('name','Outro nome');await app.save();
 const [{body}]=app.sent('channel_routine_update');delete body.idempotency_key;assert.deepEqual(body,{name:'Outro nome',revision:'r1'});
 app.close();
});

test('a schedule written in another way is not sent back as if the person had changed it',async()=>{
 const service=company();service.change(WEEKLY,{schedule:{expression:'00 09 * * 5,1',timezone:ZONE}});
 const app=await open({service,route:at('rotina-editar-'+WEEKLY)});
 app.type('name','Outro nome');await app.save();
 assert.deepEqual(Object.keys(app.sent('channel_routine_update')[0].body).sort(),['idempotency_key','name','revision']);
 app.close();
});

test('who leaves before the test is even accepted finds it on coming back',async()=>{
 const service=company(),answer=service.answer;let accept;
 service.answer=(action,payload)=>action==='channel_routine_test'?new Promise(done=>{accept=()=>done(answer(action,payload));}):answer(action,payload);
 const app=await open({service,route:at('rotina-nova')});
 app.type('prompt','Resuma a semana');await app.click('[data-rt="test"]');await app.click('[data-rt="up"]');accept();await settle();
 await app.click('[data-rt="new"]');assert.match(app.one('[data-ch-preview]').textContent,/está preparando/);
 app.close();
});

test('someone else changed it: the notice comes first and trying again applies over what is there',async()=>{
 const app=await open({route:at('rotina-editar-'+WEEKLY)});
 app.type('name','Novo');app.service.change(WEEKLY,{revision:'r9',prompt:'Pedido de outra pessoa',schedule:{expression:'0 7 * * *',timezone:ZONE}});
 app.service.failing={action:'channel_routine_update',status:409,code:'stale_revision',message:'A rotina mudou.'};await app.save();
 assert.match(app.panel().textContent,/A rotina mudou/);assert.equal(app.one('#rt-name').value,'Novo');
 await app.wake();assert.equal(app.one('#rt-prompt').value,'Pedido de outra pessoa');assert.equal(app.one('[data-rt-field="time"]').value,'07:00');
 app.service.failing=null;await app.save();
 const [first,second]=app.sent('channel_routine_update');
 assert.deepEqual([first.body.revision,second.body.revision],['r1','r9']);assert.deepEqual(Object.keys(second.body).sort(),['idempotency_key','name','revision'],'what the other person changed is not undone');assert.notEqual(first.body.idempotency_key,second.body.idempotency_key);
 app.close();
});

test('publishing now, a failure and a quiet run say what happened',async()=>{
 const app=await open({route:at('rotina-'+WEEKLY)});
 await app.click('[data-rt="run"]');
 assert.ok(app.one('[data-rt="run"]').disabled);assert.match(app.one('.ch-room').textContent,/Preparando a publicação/);
 app.service.change(WEEKLY,{busy:false,failed_at:DAY});await app.wake();
 assert.match(app.panel().textContent,/Não publicou.*Ana não conseguiu terminar\. O canal não recebeu nada/s);assert.ok(app.one('.ch-pill .cv-dot'));
 assert.equal(app.one('[data-rt="run"]').textContent,'Tentar de novo');
 app.service.change(WEEKLY,{failed_at:null,quiet_at:DAY});await app.wake();
 assert.match(app.panel().textContent,/não havia nada novo para publicar/);assert.equal(app.one('.ch-pill .cv-dot'),null);
 app.close();
});

test('turning off moves the switch at once, and a refusal brings it back',async()=>{
 const app=await open({route:at('rotina-'+WEEKLY)}),flip=()=>app.one('.ch-switch'),done=()=>new Promise(resolve=>setTimeout(resolve,300));
 app.service.failing={action:'channel_routine_update',status:503,message:'Sem resposta agora.'};
 flip().click();assert.equal(flip().getAttribute('aria-checked'),'false');await done();
 assert.equal(flip().getAttribute('aria-checked'),'true');assert.match(app.panel().textContent,/Sem resposta agora/);
 app.service.failing=null;flip().click();await done();
 assert.equal(flip().getAttribute('aria-checked'),'false');assert.equal(app.sent('channel_routine_update')[1].body.enabled,false);
 assert.equal(app.one('[data-rt="run"]'),null,'a routine that is off does not publish');
 app.close();
});

test('deleting takes two taps and keeps what was published',async()=>{
 const app=await open({route:at('rotina-'+WEEKLY)});
 await app.click('[data-rt="remove"]');assert.equal(app.sent('channel_routine_remove').length,0);assert.match(app.panel().textContent,/Toque de novo para excluir/);
 await app.click('[data-rt="remove"]');assert.equal(app.sent('channel_routine_remove').length,1);
 assert.equal(app.last()[0],at('rotinas'));assert.match(app.panel().textContent,/Nenhuma rotina neste canal/);
 assert.equal(app.one('.ch-room span.ch-tag').textContent,'Rotina');
 app.close();
});

test('names and requests of a routine are text',async()=>{
 const service=company();service.change(WEEKLY,{name:'<img src=x onerror=1>',prompt:'<b>oi</b>'});
 const app=await open({service,route:at('rotinas')});
 assert.equal(app.panel().querySelector('img[src="x"]'),null);await app.click('[data-rt="open"]');
 assert.equal(app.one('.is-prompt').textContent,'<b>oi</b>');assert.equal(app.panel().querySelector('img[src="x"]'),null);
 app.close();
});

test('radio options answer to the arrows',async()=>{
 const app=await open({route:at('rotina-nova')}),weekly=app.one('[data-key="kind-weekly"]');
 weekly.focus();weekly.dispatchEvent(new window.KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true,cancelable:true}));await settle();
 assert.equal(document.activeElement.dataset.key,'kind-daily');assert.equal(document.activeElement.getAttribute('aria-checked'),'true');assert.equal(app.one('.ch-days'),null);
 app.close();
});
