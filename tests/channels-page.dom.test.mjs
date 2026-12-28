// Channels and threads on the Conversas page, with a fictional company and a fictional service.
import test,{after} from 'node:test';
import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';

const dom=new JSDOM('<aside id="menu"></aside><main id="page"></main>',{url:'https://doers.test/#conversations',pretendToBeVisual:true});
const {window}=dom,{document}=window;
const screens=new Map();
window.matchMedia=query=>{if(!screens.has(query))screens.set(query,{media:query,matches:false,addEventListener(){},removeEventListener(){}});return screens.get(query);};
for(const name of ['window','document','localStorage','CSS','MutationObserver','HTMLElement','Element','Node','Event','FormData','AbortController','AbortSignal'])if(window[name]!==undefined)Object.defineProperty(globalThis,name,{value:window[name],configurable:true,writable:true});
globalThis.window=window;globalThis.CSS??={escape:value=>String(value).replace(/["\\]/g,'\\$&')};
const {mountConversations}=await import('../dist/conversations-page.js');
const {channelName,channelPlace,channelRequest}=await import('../dist/channels-page.js');
after(()=>{window.close();setTimeout(()=>process.exit(process.exitCode||0),50);});

const settle=async()=>{for(let i=0;i<6;i++)await new Promise(resolve=>setTimeout(resolve,2));};
const uuid=number=>'00000000-0000-4000-8000-'+String(number).padStart(12,'0');
const MARKETING=uuid(1),GERAL=uuid(2),ROOT=uuid(11),PLAIN=uuid(12),REPLY=uuid(13),RUN=uuid(21);
const DAY='2026-12-20T12:00:00Z',ME='me',BETO='beto';
const profiles=[{id:'default',name:'Steve',role:'Direção'},{id:'ana',name:'Ana',role:'Vendas'}];
const post=(id,seq,text,more={})=>({id,seq,author_id:BETO,author_name:'Beto',profile_id:null,text,mentions:[],attachments:[],refused:[],reply_files:0,created_at:DAY,removed:false,can_remove:false,replies:0,unread:false,last_reply_at:null,repliers:[],working_profile_ids:[],needs_you:false,...more});

/** The answers of the service, over data each test may change. */
function company({write=true,manage=true}={}){
 const state={channels:[{id:MARKETING,name:'marketing',unread:true},{id:GERAL,name:'geral',unread:false}],archived:[],calls:[],failing:null,
  posts:[post(PLAIN,1,'Bom dia'),post(ROOT,2,'Resuma a semana',{author_id:ME,author_name:'Bia',mentions:['ana'],replies:1,last_reply_at:DAY,repliers:[{author_id:null,author_name:'',profile_id:'ana'}]})],
  replies:[post(REPLY,3,'**Pronto**',{author_id:null,author_name:'',profile_id:'ana'})],unread:[],more:false};
 state.list=()=>({enabled:true,viewer_id:ME,channels:state.channels,archived:state.archived});
 state.view=(id,thread)=>({...state.list(),channel:{id,name:state.channels.find(item=>item.id===id)?.name||'marketing',archived:state.archived.some(item=>item.id===id),last_seq:9,can_manage:manage,can_write:write&&!state.archived.some(item=>item.id===id)},
  posts:id===MARKETING?state.posts:[],has_more:state.more,unread_threads:state.unread,
  thread:thread?{root:state.posts.find(item=>item.id===thread),posts:thread===ROOT?state.replies:[],has_more:false,calls:state.calls}:null});
 state.answer=(action,payload)=>{
  const {channel_id:id,body={}}=payload;
  if(action==='upload')return {attachment:{id:'up-'+payload.file.name}};
  if(action==='media')return new Blob(['Nome;Valor\nAna;10']);
  if(action==='channel_list')return state.list();
  if(action==='channel_create'){state.channels=[...state.channels,{id:uuid(3),name:channelName(body.name),unread:false}];return {...state.list(),channel_id:uuid(3)};}
  if(action==='channel_get')return payload.before?{...state.view(id),posts:state.older.filter(item=>item.seq<payload.before).slice(-30),has_more:false}:state.view(id,payload.thread);
  if(action==='channel_read'){if(!body.thread_id)state.channels=state.channels.map(item=>item.id===id?{...item,unread:false}:item);return state.list();}
  if(action==='channel_post'){
   const made=post(uuid(90+state.posts.length+state.replies.length),50+state.replies.length+state.posts.length,body.text||'',{attachments:(body.attachment_ids||[]).map(file=>({id:file,name:file.slice(3),mime_type:'text/plain',size:3})),author_id:ME,author_name:'Bia',mentions:body.mentions,can_remove:true});
   if(body.thread_id)state.replies=[...state.replies,made];else state.posts=[...state.posts,made];
   return {...state.view(id,body.thread_id||(body.mentions.length?made.id:'')),post_id:made.id};
  }
  if(action==='channel_update'){
   if(body.archived===true){state.archived=state.channels.filter(item=>item.id===id);state.channels=state.channels.filter(item=>item.id!==id);}
   if(body.archived===false){state.channels=[...state.channels,...state.archived];state.archived=[];}
   if(body.name)state.channels=state.channels.map(item=>item.id===id?{...item,name:channelName(body.name)}:item);
   return state.list();
  }
  if(action==='channel_remove'){state.posts=state.posts.map(item=>item.id===payload.post_id?{...item,text:'',removed:true,can_remove:false}:item);return state.view(id);}
  if(['channel_stop','channel_approval'].includes(action)){state.calls=[];return state.view(id,ROOT);}
  return null;
 };
 return state;
}
async function open({route='',service=company(),channels=true,wide=true,team=true}={}){
 const calls=[],routes=[],states=[],menu=document.querySelector('#menu'),page=document.querySelector('#page');
 window.HTMLElement.prototype.getBoundingClientRect=()=>({width:wide?1100:400,height:700,top:0,left:0,right:0,bottom:0});
 const chat={id:'c1',kind:'chat',title:'Conversa c1',profile_ids:['default'],status:'completed',created_at:DAY,updated_at:DAY,runs:[],messages:[{id:'m1',role:'user',text:'Pedido',created_at:DAY}]};
 const view=mountConversations(page,{listHost:menu,route,selectedProfile:'default',userName:()=>'Bia',onRoute:(id,options={})=>routes.push([id,options]),onStateChange:state=>states.push(state),
  onAction:async(action,payload={})=>{
   calls.push([action,payload]);
   if(action.startsWith('channel_')||['upload','discard','media'].includes(action)){await service.wait?.(action,payload);if(service.failing?.action===action)throw Object.assign(new Error(service.failing.message),{status:service.failing.status});return service.answer(action,payload);}
   return {enabled:true,channels,capabilities:{chat:true,meeting:true},conversations:[chat]};
  }});
 if(team)view.update({profiles});await settle();
 const all=selector=>[...document.querySelectorAll(selector)],one=selector=>document.querySelector(selector);
 const write=(side,text)=>{const field=one(`.ch-${side} textarea`);field.value=text;field.setSelectionRange(text.length,text.length);field.dispatchEvent(new window.Event('input',{bubbles:true}));return field;};
 const press=(field,key)=>field.dispatchEvent(new window.KeyboardEvent('keydown',{key,bubbles:true,cancelable:true}));
 const wake=async()=>{document.dispatchEvent(new window.Event('visibilitychange'));await settle();};
 const sent=action=>calls.filter(([name])=>name===action).map(([,payload])=>payload);
 return {view,service,calls,routes,all,one,write,press,wake,sent,close(){view.destroy();}};
}
const at=(id,thread='')=>`canal-${id}${thread?'-'+thread:''}`;

test('the addresses and the requests of a channel',()=>{
 assert.deepEqual(channelPlace(at(MARKETING)),{id:MARKETING,thread:'',routine:''});
 assert.deepEqual(channelPlace(at(MARKETING,ROOT)),{id:MARKETING,thread:ROOT,routine:''});
 assert.deepEqual(channelPlace('canal-novo'),{id:'novo',thread:'',routine:''});
 for(const route of ['','new',ROOT,'canal-','canal-x','canal-novo-'+ROOT+'x'])assert.equal(channelPlace(route),null,route);
 assert.equal(channelName('  # Campanha de  Verão '),'campanha-de-verão');
 assert.equal(channelRequest('channel_other'),null);
 assert.deepEqual(channelRequest('channel_get',{channel_id:MARKETING,thread:ROOT}),{resource:'office/channels/'+MARKETING,method:'GET',parameters:{thread:ROOT}});
 assert.equal(channelRequest('channel_update',{channel_id:'a/b',body:{name:'x'}}).resource,'office/channels/a%2Fb');
 assert.equal(channelRequest('channel_update',{channel_id:MARKETING}).method,'PATCH');
});
test('channels come above the agents, only where the service has them',async()=>{
 const without=await open({channels:false});
 assert.equal(without.one('.cv-channels'),null);assert.equal(without.sent('channel_list').length,0);without.close();
 const ui=await open();
 assert.deepEqual(ui.all('.cv-row[data-channel] strong').map(row=>row.textContent),['marketing','geral']);
 assert.ok(ui.one(`[data-channel="${MARKETING}"]`).classList.contains('is-news'));
 ui.one('[data-cv-fold="#canais"]').click();await settle();
 assert.equal(ui.one(`[data-channel="${MARKETING}"]`).hidden,false,'news is not hidden by folding');
 assert.equal(ui.one(`[data-channel="${GERAL}"]`).hidden,true);
 ui.one('[data-cv-fold="#canais"]').click();ui.close();
});
test('a channel takes the place of the conversation, and going back to one closes it',async()=>{
 const ui=await open();
 ui.one(`[data-channel="${MARKETING}"]`).click();await settle();
 assert.deepEqual(ui.routes.at(-1)[0],at(MARKETING));
 assert.equal(ui.one('.cv-channel').hidden,false);assert.equal(ui.one('.ch-room h1').textContent,'# marketing');
 assert.equal(ui.view.getAssistantContext(),null,'the conversation behind is not the page of the person');
 assert.equal(ui.one('.cv-row[data-conversation][aria-current="page"]'),null);
 assert.equal(ui.one(`[data-channel="${MARKETING}"]`).getAttribute('aria-current'),'page');
 assert.deepEqual(ui.sent('channel_read')[0].body,{seq:9});
 assert.equal(ui.one('.cv-row.is-news'),null);
 ui.one('[data-conversation="c1"]').click();await settle();
 assert.equal(ui.routes.at(-1)[0],'c1');assert.equal(ui.one('.cv-channel').hidden,true);
 ui.close();
});
test('names, messages and answers are text, and only who was called is marked',async()=>{
 const service=company();
 service.channels[0].name='<img src=x>';
 service.posts=[post(PLAIN,1,'<script>1</script> @Steve e @Ana',{author_name:'<b>Beto</b>',mentions:['default']})];
 const ui=await open({route:at(MARKETING),service});
 assert.equal(ui.one('.cv-channel script,.cv-channel img[src="x"],.ch-post b'),null);
 assert.equal(ui.one('.ch-post strong').textContent,'<b>Beto</b>');
 assert.deepEqual(ui.all('.ch-at').map(item=>item.textContent),['@Steve']);
 ui.close();
});
test('without @ only people receive it; with @ the thread opens with the agent',async()=>{
 const ui=await open({route:at(MARKETING)});
 assert.match(ui.one('.ch-room .ch-hint').textContent,/Só as pessoas recebem/);
 let field=ui.write('room','Reunião às 15h');ui.press(field,'Enter');await settle();
 assert.deepEqual(ui.sent('channel_post')[0].body.mentions,[]);assert.equal(field.value,'');assert.equal(ui.one('.ch-thread').hidden,true);
 ui.write('room','@ana resuma isso');
 assert.equal(ui.one('.ch-room .ch-hint').textContent,'Ana vai responder em um tópico.');
 ui.press(field,'Enter');await settle();
 const {body}=ui.sent('channel_post')[1];assert.deepEqual(body.mentions,['ana']);assert.equal(body.thread_id,undefined);
 assert.equal(ui.one('.ch-thread').hidden,false);assert.match(ui.routes.at(-1)[0],/^canal-.{36}-.{36}$/);
 assert.equal(ui.one('.ch-thread .ch-hint').textContent,'Ana vai responder aqui.');
 ui.close();
});
test('an e-mail or a longer name does not call an agent',async()=>{
 const ui=await open({route:at(MARKETING)});
 for(const text of ['fale com bia@ana.test','@Anabela viu?','@Stevens']){ui.write('room',text);assert.match(ui.one('.ch-room .ch-hint').textContent,/Só as pessoas/,text);}
 ui.close();
});
test('the menu of agents works with the keyboard',async()=>{
 const ui=await open({route:at(MARKETING)}),field=ui.write('room','Veja @');
 assert.deepEqual(ui.all('.ch-menu strong').map(item=>item.textContent),['Steve','Ana']);
 assert.equal(field.getAttribute('aria-expanded'),'true');
 ui.press(field,'ArrowDown');assert.equal(ui.one('.ch-menu [aria-selected="true"]').dataset.agent,'ana');
 ui.press(field,'Enter');await settle();
 assert.equal(ui.sent('channel_post').length,0,'choosing does not send');
 assert.equal(field.value,'Veja ');assert.equal(ui.one('.ch-chip>span:last-of-type').textContent,'@Ana');assert.equal(ui.one('.ch-menu'),null);
 ui.one('[data-ch="uncall"]').click();assert.equal(ui.one('.ch-chip'),null);
 ui.write('room','@');ui.press(field,'Escape');assert.equal(ui.one('.ch-menu'),null);
 ui.close();
});
test('in a thread the agent comes called, and may be taken off',async()=>{
 const ui=await open({route:at(MARKETING,ROOT)});
 assert.equal(ui.one('.ch-thread .ch-chip>span:last-of-type').textContent,'@Ana');assert.equal(ui.one('.ch-thread strong+time').textContent.length,5);
 assert.ok(ui.one('.ch-thread .ch-text strong'),'the answer keeps its formatting');
 ui.one('.ch-thread [data-ch="uncall"]').click();
 const field=ui.write('thread','Obrigada');ui.press(field,'Enter');await settle();
 const {body}=ui.sent('channel_post')[0];assert.deepEqual([body.mentions,body.thread_id],[[],ROOT]);
 assert.equal(ui.one('.ch-thread .ch-chip>span:last-of-type').textContent,'@Ana','the next message starts with the agent again');
 ui.close();
});
test('a message that fails stays written and trying again does not repeat it',async()=>{
 const ui=await open({route:at(MARKETING)}),field=ui.write('room','Importante');
 ui.service.failing={action:'channel_post',message:'Sem conexão.',status:503};ui.press(field,'Enter');await settle();
 assert.equal(field.value,'Importante');assert.equal(ui.one('.ch-room .ch-problem').textContent,'Sem conexão.');
 ui.service.failing=null;ui.press(field,'Enter');await settle();
 const [first,second]=ui.sent('channel_post');assert.equal(first.body.idempotency_key,second.body.idempotency_key);
 assert.equal(field.value,'');assert.equal(ui.one('.ch-room .ch-problem').hidden,true);
 ui.write('room','Importante');ui.press(field,'Enter');await settle();
 assert.notEqual(ui.sent('channel_post')[2].body.idempotency_key,second.body.idempotency_key,'the same words on purpose are a new message');
 ui.close();
});
test('what is written waits in each place',async()=>{
 const ui=await open({route:at(MARKETING)});ui.write('room','Rascunho');
 ui.one(`[data-channel="${GERAL}"]`).click();await settle();assert.equal(ui.one('.ch-room textarea').value,'');
 ui.one(`[data-channel="${MARKETING}"]`).click();await settle();assert.equal(ui.one('.ch-room textarea').value,'Rascunho');
 ui.close();
});
test('who called decides; the others only know whose decision it is',async()=>{
 const service=company(),run={run_id:RUN,post_id:ROOT,profile_id:'ana',status:'waiting_for_approval',caller_id:ME,caller_name:'Bia',can_stop:true,approval:{request_id:'q1',description:'Gerar a planilha',command:'<b>x</b>'},error_message:''};
 service.calls=[run];
 let ui=await open({route:at(MARKETING,ROOT),service});
 assert.equal(ui.one('.ch-decide h3').textContent,'Preciso da sua decisão');assert.equal(ui.one('.ch-decide pre').textContent,'<b>x</b>');
 ui.one('[data-ch="once"]').click();await settle();
 assert.deepEqual(ui.sent('channel_approval'),[{channel_id:MARKETING,run_id:RUN,body:{request_id:'q1',choice:'once'}}]);assert.equal(ui.one('.ch-decide'),null);ui.close();
 service.calls=[{...run,approval:null,can_stop:false,caller_name:'Beto'}];
 ui=await open({route:at(MARKETING,ROOT),service});
 assert.equal(ui.one('.ch-decide'),null);assert.equal(ui.one('.ch-state').textContent,'Esperando a decisão de Beto');assert.equal(ui.one('[data-ch="stop"]'),null);
 service.calls=[{...run,approval:null,status:'failed',error_message:'O agente ficou indisponível.'}];await ui.wake();
 assert.equal(ui.one('.ch-note.is-warm').textContent,'O agente ficou indisponível.');
 ui.close();
});
test('removing asks once more and leaves the mark',async()=>{
 const service=company();service.posts[0].can_remove=true;
 const ui=await open({route:at(MARKETING),service});
 ui.one('[data-ch="ask-remove"]').click();assert.equal(ui.sent('channel_remove').length,0);assert.match(ui.one('.ch-sure').textContent,/Remover para todos/);
 ui.one('[data-ch="keep"]').click();assert.equal(ui.one('.ch-sure'),null);
 ui.one('[data-ch="ask-remove"]').click();ui.one('[data-ch="remove"]').click();await settle();
 assert.equal(ui.one('.ch-gone').textContent,'Mensagem removida');assert.equal(ui.sent('channel_remove')[0].post_id,PLAIN);
 ui.close();
});
test('a new channel is created, and an archived one comes back',async()=>{
 const ui=await open();ui.one('[data-channel="novo"]').click();await settle();
 const field=ui.one('#ch-name');field.value='Campanha de Verão';field.dispatchEvent(new window.Event('input',{bubbles:true}));
 assert.match(ui.one('[data-ch-as]').textContent,/#campanha-de-verão/);
 field.form.dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true}));await settle();
 assert.deepEqual([ui.routes.at(-1)[0],ui.routes.at(-1)[1].replace],[at(uuid(3)),true]);assert.equal(ui.one('.ch-room h1').textContent,'# campanha-de-verão');
 ui.one('[data-ch="settings"]').click();ui.one('[data-ch="archive"]').click();await settle();
 assert.equal(ui.one(`.cv-row[data-channel="${uuid(3)}"]`),null);assert.equal(ui.one('.ch-room form.ch-compose').hidden,true);
 ui.one('[data-channel="novo"]').click();await settle();ui.one('[data-ch="open-archived"]').click();await settle();
 ui.one('[data-ch="settings"]').click();ui.one('[data-ch="restore"]').click();await settle();
 assert.ok(ui.one(`.cv-row[data-channel="${uuid(3)}"]`));assert.equal(ui.one('.ch-room form.ch-compose').hidden,false);
 ui.close();
});
test('a name that is refused is explained and stays in the field',async()=>{
 const ui=await open({route:'canal-novo'});ui.service.failing={action:'channel_create',message:'Já existe um canal com esse nome.',status:409};
 const field=ui.one('#ch-name');field.value='geral';field.dispatchEvent(new window.Event('input',{bubbles:true}));
 field.form.dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true}));await settle();
 assert.equal(ui.one('.ch-form .ch-problem').textContent,'Já existe um canal com esse nome.');assert.equal(ui.one('#ch-name').value,'geral');
 ui.close();
});
test('who only reads has no field, and who loses the access stops reading',async()=>{
 const service=company({write:false,manage:false});const ui=await open({route:at(MARKETING),service});
 assert.equal(ui.one('.ch-room form').hidden,true);assert.match(ui.one('.ch-room .ch-hint').textContent,/Você pode ler/);assert.equal(ui.one('[data-ch="settings"]'),null);
 service.failing={action:'channel_get',message:'Não disponível.',status:404};await ui.wake();
 assert.equal(ui.one('.ch-room h1').textContent,'Canal indisponível');assert.doesNotMatch(ui.one('.cv-channel').textContent,/Bom dia/);
 ui.close();
});
test('a short failure keeps what is on the screen',async()=>{
 const ui=await open({route:at(MARKETING)});ui.service.failing={action:'channel_get',message:'x',status:503};await ui.wake();
 assert.match(ui.one('.ch-room').textContent,/Bom dia/);assert.match(ui.one('.ch-room .ch-problem').textContent,/Sem conexão/);
 ui.service.failing=null;await ui.wake();assert.equal(ui.one('.ch-room .ch-problem').hidden,true);
 ui.close();
});
test('an update changes only what changed and is announced',async()=>{
 const ui=await open({route:at(MARKETING)}),first=ui.one(`[data-item="${PLAIN}"]`),inside=first.firstChild;
 assert.equal(ui.one('[data-ch-said]').textContent,'','what was already there is not announced');
 ui.service.posts=[...ui.service.posts,post(uuid(30),5,'Cheguei')];await ui.wake();
 assert.equal(ui.one(`[data-item="${PLAIN}"]`),first);assert.equal(first.firstChild,inside);
 assert.match(ui.one('.ch-room').textContent,/Cheguei/);assert.equal(ui.one('[data-ch-said]').textContent,'Nova mensagem de Beto');
 ui.close();
});
test('older messages come above and stay after an update; a gap drops them',async()=>{
 const service=company();service.more=true;service.older=[post(uuid(40),0.5,'Antiga')];
 const ui=await open({route:at(MARKETING),service});ui.one('[data-ch="older"]').click();await settle();
 assert.match(ui.one('.ch-room').textContent,/Antiga[\s\S]*Bom dia/);assert.equal(ui.one('[data-ch="older"]'),null);
 await ui.wake();assert.match(ui.one('.ch-room').textContent,/Antiga/);
 service.posts=[post(uuid(41),80,'Muito depois')];await ui.wake();
 assert.doesNotMatch(ui.one('.ch-room').textContent,/Antiga|Bom dia/,'never shows as neighbours messages with others between them');assert.ok(ui.one('[data-ch="older"]'));
 ui.close();
});
test('closing a thread returns to the message it came from',async()=>{
 const ui=await open({route:at(MARKETING)});ui.one(`[data-key="open-${ROOT}"]`).click();await settle();
 assert.equal(ui.one('.ch-thread').hidden,false);
 ui.one('.ch-close').click();await settle();
 assert.equal(ui.one('.ch-thread').hidden,true);assert.deepEqual(ui.routes.at(-1),[at(MARKETING),{back:true}]);assert.equal(document.activeElement.dataset.key,'open-'+ROOT);
 ui.close();
});
test('an answer not read in a thread is read only when the thread opens',async()=>{
 const service=company();service.unread=[ROOT];service.posts[1].unread=true;
 const ui=await open({route:at(MARKETING),service});
 assert.match(ui.one(`[data-key="open-${ROOT}"]`).textContent,/Nova/);assert.ok(ui.sent('channel_read').every(item=>!item.body.thread_id));
 service.channels[0].unread=true;ui.one(`[data-key="open-${ROOT}"]`).click();await settle();
 assert.ok(ui.sent('channel_read').some(item=>item.body.thread_id===ROOT));
 ui.close();
});
test('leaving the page stops the readings',async()=>{
 const ui=await open({route:at(MARKETING)});ui.close();const before=ui.calls.length;await ui.wake();
 assert.equal(ui.calls.length,before);assert.equal(document.querySelector('#page').textContent,'');
});
test('the back and forward buttons of the browser reach channel, thread and conversation',async()=>{
 const ui=await open({route:'c1'});
 ui.view.route(at(MARKETING));await settle();assert.equal(ui.one('.ch-room h1').textContent,'# marketing');
 ui.view.route(at(MARKETING,ROOT));await settle();assert.equal(ui.one('.ch-thread').hidden,false);
 ui.view.route('c1');await settle();assert.equal(ui.one('.cv-channel').hidden,true);assert.equal(ui.one('#oa-title').textContent,'Conversa c1');
 assert.equal(ui.routes.length,0,'following the address does not write another one');
 ui.close();
});
/** Thirty recent messages with older ones above them. */
function long(){
 const service=company();service.more=true;
 service.posts=Array.from({length:30},(_,index)=>post(uuid(200+index),100+index,'Recente '+index));
 service.older=[post(uuid(40),10,'Segredo antigo',{can_remove:true}),post(uuid(42),11,'Outra antiga')];
 return service;
}
const gate=()=>{let open;const closed=new Promise(resolve=>{open=resolve;});return {closed,open};};

test('an older message that is removed leaves the screen, by this person or by another',async()=>{
 const service=long(),ui=await open({route:at(MARKETING),service});
 ui.one('[data-ch="older"]').click();await settle();assert.match(ui.one('.ch-room').textContent,/Segredo antigo/);
 ui.one('[data-ch="ask-remove"]').click();ui.one('[data-ch="remove"]').click();await settle();
 assert.doesNotMatch(ui.one('.ch-room').textContent,/Segredo antigo/);assert.match(ui.one('.ch-room').textContent,/Mensagem removida/);
 service.older[1]={...service.older[1],text:'',removed:true};service.older[0]={...service.older[0],text:'',removed:true};await ui.wake();
 assert.doesNotMatch(ui.one('.ch-room').textContent,/Outra antiga/);
 ui.close();
});
test('older messages arrive even when a reading answers first',async()=>{
 const service=long(),ui=await open({route:at(MARKETING),service}),hold=gate();
 service.wait=(action,payload)=>payload.before?hold.closed:null;
 ui.one('[data-ch="older"]').click();await ui.wake();hold.open();await settle();
 assert.match(ui.one('.ch-room').textContent,/Segredo antigo[\s\S]*Recente 0/);
 ui.close();
});
test('what is typed during a send is the next message, and a failure gives both back',async()=>{
 const ui=await open({route:at(MARKETING)});let hold=gate();ui.service.wait=action=>action==='channel_post'?hold.closed:null;
 const field=ui.write('room','Oi');ui.press(field,'Enter');assert.equal(field.value,'');assert.equal(ui.one('.ch-room .ch-hint').textContent,'Enviando…');
 ui.write('room','tudo bem?');ui.press(field,'Enter');hold.open();await settle();
 assert.equal(field.value,'tudo bem?');assert.deepEqual(ui.sent('channel_post').map(item=>item.body.text),['Oi']);
 hold=gate();ui.service.failing={action:'channel_post',message:'Sem conexão.',status:503};ui.press(field,'Enter');ui.write('room','e aí');hold.open();await settle();
 assert.equal(field.value,'tudo bem?\ne aí');
 ui.close();
});
test('a reading never touches the name being typed, not even an empty one',async()=>{
 const ui=await open({route:'canal-novo'}),field=ui.one('#ch-name');field.focus();field.value='Camp';field.setSelectionRange(2,2);field.dispatchEvent(new window.Event('input',{bubbles:true}));
 await ui.wake();assert.equal(ui.one('#ch-name'),field);assert.equal(field.selectionStart,2);
 ui.service.archived=[{id:GERAL,name:'velho'}];await ui.wake();
 assert.deepEqual([ui.one('#ch-name').value,ui.one('#ch-name').selectionStart,document.activeElement.id],['Camp',2,'ch-name'],'also when the screen around it changes');
 ui.close();
 const other=await open({route:at(MARKETING)});other.one('[data-ch="settings"]').click();
 const name=other.one('#ch-name');name.value='';name.dispatchEvent(new window.Event('input',{bubbles:true}));await other.wake();
 assert.equal(other.one('#ch-name').value,'');other.close();
});
test('trying to create the same channel again does not make a second one',async()=>{
 const ui=await open({route:'canal-novo'}),submit=async()=>{const field=ui.one('#ch-name');field.value='Obras';field.dispatchEvent(new window.Event('input',{bubbles:true}));field.form.dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true}));await settle();};
 ui.service.failing={action:'channel_create',message:'Sem conexão.',status:503};await submit();ui.service.failing=null;await submit();
 const [first,second]=ui.sent('channel_create');assert.equal(first.body.idempotency_key,second.body.idempotency_key);
 ui.close();
});
test('losing the access forgets every channel, not only the open one',async()=>{
 for(const status of [401,403]){
  const ui=await open({route:at(MARKETING)});ui.one(`[data-channel="${GERAL}"]`).click();await settle();
  ui.service.failing={action:'channel_get',message:'Sem acesso.',status};await ui.wake();
  assert.equal(ui.one('.cv-row[data-channel]'),null);
  ui.view.route(at(MARKETING));assert.doesNotMatch(ui.one('.cv-channel').textContent,/Bom dia/,'before any answer');ui.close();
 }
});
test('on a phone a thread over the channel does not mark the channel as read',async()=>{
 const ui=await open({route:at(MARKETING,ROOT),wide:false});
 assert.equal(ui.sent('channel_read').length,0);
 ui.one('.ch-back').click();await settle();await ui.wake();assert.deepEqual(ui.sent('channel_read')[0].body,{seq:9});
 ui.close();
});
test('a topic fills the area and comes back; Esc undoes one thing at a time, and nothing written is lost',async()=>{
 const ui=await open({route:at(MARKETING,ROOT)}),pane=ui.one('.cv-channel'),wide=()=>pane.classList.contains('is-side-wide');
 pane.getBoundingClientRect=()=>({width:1100});
 assert.ok(ui.one('.ch-thread .cv-grip'));const field=ui.write('thread','quase pronto');
 ui.one('.ch-thread .ch-expand').click();await settle();
 assert.ok(wide());assert.equal(ui.one('.ch-thread .ch-expand').getAttribute('aria-label'),'Voltar ao lado do canal');
 await ui.wake();assert.ok(wide(),'an update keeps it');assert.equal(ui.one('.ch-thread textarea'),field);assert.equal(field.value,'quase pronto');
 ui.press(field,'Escape');await settle();assert.ok(!wide());assert.equal(ui.one('.ch-thread:not(.ch-routines)').hidden,false);
 ui.one('.ch-thread .ch-expand').click();ui.one('.ch-thread .ch-close').click();await settle();
 assert.ok(!wide());assert.equal(ui.one('.ch-thread:not(.ch-routines)').hidden,true);
 ui.view.route(at(MARKETING,ROOT));await settle();assert.ok(!wide(),'the next one opens beside');ui.close();
});
test('with the topic over the channel, what arrives in the channel stays as news',async()=>{
 const ui=await open({route:at(MARKETING,ROOT)});ui.one('.cv-channel').getBoundingClientRect=()=>({width:1100});
 ui.one('.ch-thread .ch-expand').click();await settle();const before=ui.sent('channel_read').filter(({body})=>!body.thread_id).length;
 ui.service.channels=ui.service.channels.map(item=>({...item,unread:true}));const view=ui.service.view;ui.service.view=(...given)=>{const seen=view(...given);seen.channel.last_seq=12;return seen;};
 await ui.wake();assert.equal(ui.sent('channel_read').filter(({body})=>!body.thread_id).length,before);
 ui.one('.ch-thread .ch-expand').click();await ui.wake();assert.deepEqual(ui.sent('channel_read').filter(({body})=>!body.thread_id).at(-1).body,{seq:12});ui.close();
});
test('a name inside an address or code neither calls nor is marked',async()=>{
 const service=company();service.posts=[post(PLAIN,1,'Veja https://x.test/@Ana e `@Ana`',{mentions:['ana']})];
 const ui=await open({route:at(MARKETING),service});
 assert.deepEqual(ui.all('.ch-post .ch-at').map(item=>item.parentElement.closest('a,code')),[null]);
 ui.write('room','https://x.test/@Ana e `@Steve`');assert.match(ui.one('.ch-room .ch-hint').textContent,/Só as pessoas/);
 ui.close();
});
test('a decision that appears is announced, and Shift+Tab leaves the menu',async()=>{
 const ui=await open({route:at(MARKETING,ROOT)});
 ui.service.calls=[{run_id:RUN,post_id:ROOT,profile_id:'ana',status:'waiting_for_approval',caller_id:ME,caller_name:'Bia',can_stop:true,approval:{request_id:'q1',description:'x',command:''}}];await ui.wake();
 assert.equal(ui.one('[data-ch-said]').textContent,'Ana precisa da sua decisão');
 const field=ui.write('room','@');field.dispatchEvent(new window.KeyboardEvent('keydown',{key:'Tab',shiftKey:true,bubbles:true,cancelable:true}));
 assert.equal(ui.one('.ch-room .ch-chip'),null);
 ui.close();
});
test('going from one thread to another does not pile up steps',async()=>{
 const service=company();service.posts[0].replies=1;
 const ui=await open({route:at(MARKETING),service});
 ui.one(`[data-key="open-${ROOT}"]`).click();await settle();assert.equal(ui.routes.at(-1)[1].replace,false);
 ui.one(`[data-key="open-${PLAIN}"]`).click();await settle();assert.equal(ui.routes.at(-1)[1].replace,true);
 ui.close();
});
/** A channel with a long history, in pages as the service gives them. */
function paged(total){
 const service=company(),all=Array.from({length:total},(_,index)=>post(uuid(1000+index),index+1,'Mensagem '+(index+1)));
 const page=(rows,before=Infinity)=>{const found=rows.filter(item=>item.seq<before);return {posts:found.slice(-30),has_more:found.length>30};};
 const answer=service.answer;
 service.answer=(action,payload)=>{
  if(action!=='channel_get')return answer(action,payload);
  const view={...service.view(MARKETING),...page(all,payload.before)};
  if(payload.thread)view.thread={root:all[0],calls:[],...page(service.replies,payload.thread_before)};
  return view;
 };
 return Object.assign(service,{all,add:()=>all.push(post(uuid(1000+all.length),all.length+1,'Mensagem '+(all.length+1)))});
}
test('new messages never bring older ones that nobody asked for',async()=>{
 const service=paged(400),ui=await open({route:at(MARKETING),service}),count=()=>ui.all('.ch-room .ch-post').length;
 assert.equal(count(),30);
 for(let index=1;index<=35;index++){service.add();await ui.wake();assert.equal(count(),30+index);}
 assert.ok(ui.one('[data-ch="older"]'));
 service.all[375]={...service.all[375],text:'',removed:true};await ui.wake();await ui.wake();await ui.wake();
 assert.equal(ui.all('.ch-room .ch-gone').length,1,'and what is loaded is still checked again');
 ui.one('[data-ch="older"]').click();await settle();assert.equal(count(),95,'only the button brings more');
 ui.close();
});
test('the same goes for a long thread',async()=>{
 const service=paged(5);service.replies=Array.from({length:100},(_,index)=>post(uuid(3000+index),500+index,'Resposta '+index));
 const ui=await open({route:at(MARKETING,uuid(1000)),service}),count=()=>ui.all('.ch-thread .ch-post').length;
 assert.equal(count(),31,'the first message and one page');
 for(let index=1;index<=3;index++){service.replies.push(post(uuid(3100+index),700+index,'Nova '+index));await ui.wake();assert.equal(count(),31+index);}
 ui.close();
});
test('a message that fails keeps the choice of not calling the agent',async()=>{
 const ui=await open({route:at(MARKETING,ROOT)}),hold=gate();ui.one('.ch-thread [data-ch="uncall"]').click();
 ui.service.wait=action=>action==='channel_post'?hold.closed:null;ui.service.failing={action:'channel_post',message:'Sem conexão.',status:503};
 const field=ui.write('thread','só pessoas');ui.press(field,'Enter');ui.write('thread','mais');hold.open();await settle();
 assert.equal(field.value,'só pessoas\nmais');assert.match(ui.one('.ch-thread .ch-hint').textContent,/Só as pessoas/);
 ui.close();
});
test('a message that fails before the team arrives is not lost',async()=>{
 const ui=await open({route:at(MARKETING,ROOT),team:false});ui.service.failing={action:'channel_post',message:'Sem conexão.',status:503};
 const field=ui.write('thread','importante');ui.press(field,'Enter');await settle();
 assert.equal(field.value,'importante');assert.equal(ui.one('.ch-thread .ch-problem').textContent,'Sem conexão.');
 ui.view.update({profiles});await settle();assert.equal(ui.one('.ch-thread .ch-chip>span:last-of-type').textContent,'@Ana');assert.equal(field.value,'importante');
 ui.close();
});
test('a new channel starts with the cursor in the name, except on a phone',async()=>{
 const pointer=window.matchMedia('(pointer: fine)');
 try{
  for(const fine of [true,false]){
   pointer.matches=fine;const ui=await open(),plus=ui.one('[data-channel="novo"]');plus.focus();plus.click();await settle();await ui.wake();
   assert.equal(document.activeElement?.id==='ch-name',fine);ui.close();
  }
 }finally{pointer.matches=false;}
});

/* Files */
let urls=0;URL.createObjectURL=()=>'blob:'+ ++urls;URL.revokeObjectURL=()=>{};globalThis.File??=window.File;
const PDF={id:'pdf',name:'Proposta.pdf',mime_type:'application/pdf',size:2048},CSV={id:'csv',name:'Contatos.csv',mime_type:'text/csv',size:40},PHOTO={id:'foto',name:'Foto.png',mime_type:'image/png',size:40};
const withFiles=()=>{const service=company();Object.assign(service.replies[0],{attachments:[CSV,PDF,PHOTO],refused:[{name:'site.zip',reason:'type'}]});Object.assign(service.posts[1],{reply_files:3});Object.assign(service.posts[0],{attachments:[{...CSV,id:'dela',name:'Dela.csv'}]});return service;};
const bring=async(target,type,files,types=['Files'])=>{const event=new window.Event(type,{bubbles:true,cancelable:true});event[type==='paste'?'clipboardData':'dataTransfer']={files,types};target.dispatchEvent(event);await settle();return event;};
const click=async(ui,selector)=>{ui.one(selector).click();await settle();};

test('a file of the channel is asked through the channel',async()=>{
 const ui=await open({route:at(MARKETING,ROOT),service:withFiles()});
 assert.deepEqual(ui.all('.ch-thread .is-card strong').map(item=>item.textContent),['Contatos.csv','Proposta.pdf']);
 assert.match(ui.one('.ch-thread .oa-refused').textContent,/site\.zip O painel não recebe este formato/);
 assert.equal(ui.one(`[data-key="open-${ROOT}"]>b`).textContent,'1 resposta · 3 arquivos');
 assert.ok(ui.one('.ch-thread [data-media-picture="foto"].is-loaded img'),'a picture shows itself');
 assert.deepEqual(ui.sent('media'),[{channel_id:MARKETING,attachment_id:'foto'}],'nothing else is read before it is opened');
 await click(ui,'[data-media-preview="csv"]');assert.deepEqual(ui.sent('media').at(-1),{channel_id:MARKETING,attachment_id:'csv'});
 ui.close();
});
test('a file opens over the topic with the files of its message, and goes back to it',async()=>{
 const ui=await open({route:at(MARKETING,ROOT),service:withFiles()}),pane=ui.one('.cv-channel');ui.write('thread','rascunho');
 await click(ui,'[data-media-preview="csv"]');
 assert.ok(pane.classList.contains('has-file-document'));assert.equal(ui.all('.fv-grid tbody tr').length,2);
 assert.deepEqual(ui.all('[data-file-tab]').map(tab=>tab.textContent),['Contatos.csv','Proposta.pdf','Foto.png'],'not the files of other messages');
 assert.equal(ui.one('.ch-scope').textContent,'Todos em #marketing podem abrir.');
 assert.equal(ui.one('[data-file-action="back"]').getAttribute('aria-label'),'Voltar para o tópico');
 await ui.wake();assert.ok(ui.one('.oa-file-document'),'a reading does not close it');
 await click(ui,'[data-file-action="focus"]');assert.ok(pane.classList.contains('is-side-wide'));
 ui.press(document.activeElement,'Escape');await settle();assert.ok(!pane.classList.contains('is-side-wide')&&ui.one('.oa-file-document'),'Esc first leaves the wide view');
 ui.press(document.activeElement,'Escape');await settle();
 assert.equal(ui.one('.oa-file-document'),null);assert.equal(document.activeElement.dataset.mediaPreview,'csv');assert.equal(ui.one('.ch-thread').hidden,false);assert.equal(ui.one('.ch-thread textarea').value,'rascunho');
 await click(ui,'[data-media-preview="csv"]');await click(ui,'[data-file-action="close"]');
 assert.equal(ui.one('.oa-file-document'),null);assert.equal(ui.one('.ch-thread').hidden,true,'closing leaves the channel alone');assert.equal(ui.routes.at(-1)[0],at(MARKETING));
 ui.close();
});
test('a file of the channel opens without a topic, and leaves with its message or its channel',async()=>{
 const service=withFiles(),ui=await open({route:at(MARKETING),service});
 await click(ui,'[data-media-preview="dela"]');assert.equal(ui.one('[data-file-action="ask"]').hidden,true,'there is no agent to ask');assert.equal(ui.one('.oa-file-tabs').hidden,true);
 service.posts[0]={...service.posts[0],removed:true,text:'',attachments:[]};await ui.wake();assert.equal(ui.one('.oa-file-document'),null);
 service.posts[0]={...withFiles().posts[0],id:uuid(14),seq:4};await ui.wake();await click(ui,'[data-media-preview="dela"]');assert.ok(ui.one('.oa-file-document'));
 ui.all('.cv-row[data-channel]')[1].click();await settle();assert.equal(ui.one('.oa-file-document'),null);assert.equal(ui.one('.cv-channel').classList.contains('has-file-document'),false);
 ui.close();
});
test('an open file leaves with the access to the channel',async()=>{
 for(const status of [403,404]){
  const service=withFiles(),ui=await open({route:at(MARKETING,ROOT),service});
  await click(ui,'[data-media-preview="csv"]');assert.ok(ui.one('.fv-grid'));
  service.failing={action:'channel_get',message:'Sem acesso.',status};await ui.wake();
  assert.equal(ui.one('.oa-file-document'),null,String(status));assert.equal(ui.one('.fv-grid'),null);
  ui.close();
 }
});
test('a file that finished while the settings were open is ready on the way back',async()=>{
 const service=company(),hold=gate(),ui=await open({route:at(MARKETING),service,role:'owner'}),field=ui.write('room','Segue');
 service.wait=action=>action==='upload'?hold.closed:null;await bring(field,'drop',[new File(['abc'],'a.txt')]);
 await click(ui,'[data-ch="settings"]');hold.open();await settle();await click(ui,'[data-ch="settings"]');
 assert.match(ui.one('.ch-room .oa-media-chip').textContent,/Pronto/);assert.equal(ui.one('.ch-room .ch-send').disabled,false);
 ui.close();
});
test('a change is asked to the agent that made the file, in its topic',async()=>{
 const service=withFiles();service.replies[0].profile_id='default';const ui=await open({route:at(MARKETING,ROOT),service});ui.write('thread','Oi');
 await click(ui,'[data-media-preview="pdf"]');await click(ui,'[data-file-action="ask"]');
 const field=ui.one('.ch-thread textarea');assert.equal(field.value,'Oi\nNo arquivo Proposta.pdf, ');assert.equal(document.activeElement,field);assert.equal(ui.one('.oa-file-document'),null);
 assert.match(ui.one('.ch-thread .ch-hint').textContent,/Steve/);ui.close();
 // What a routine published is answered in a topic of its own.
 const other=company();other.posts[0]=post(PLAIN,1,'Relatório',{author_id:null,author_name:'',profile_id:'ana',attachments:[CSV]});
 const page=await open({route:at(MARKETING),service:other});await click(page,'[data-media-preview="csv"]');await click(page,'[data-file-action="ask"]');
 assert.equal(page.routes.at(-1)[0],at(MARKETING,PLAIN));assert.equal(page.one('.ch-thread textarea').value,'No arquivo Contatos.csv, ');page.close();
});
test('files are written apart in the channel and in the topic, and go without words',async()=>{
 const ui=await open({route:at(MARKETING,ROOT)}),room=ui.one('.ch-room textarea'),thread=ui.one('.ch-thread textarea'),send=side=>ui.one(`.ch-${side} .ch-send`);
 assert.equal(send('room').disabled,true);
 assert.ok((await bring(room,'paste',[new File(['abc'],'a.txt')])).defaultPrevented);await bring(thread,'drop',[new File(['abc'],'b.png')]);
 assert.deepEqual(['room','thread'].map(side=>ui.all(`.ch-${side} .oa-media-chip strong`).map(item=>item.textContent)),[['a.txt'],['b.png']]);
 assert.equal(send('room').disabled,false);
 assert.equal((await bring(room,'paste',[new File(['x'],'celulas.png')],['text/plain','Files'])).defaultPrevented,false,'copied cells enter as text');
 send('room').click();await settle();
 const [{body}]=ui.sent('channel_post');assert.deepEqual([body.attachment_ids,'text' in body],[['up-a.txt'],false]);
 assert.equal(ui.all('.ch-room .oa-media-chip').length,0);assert.equal(ui.all('.ch-thread .oa-media-chip').length,1,'the other place keeps its own');
 assert.match(ui.one('.ch-room .ch-flow').textContent,/a\.txt/);
 ui.one('.ch-thread [data-media-remove]').click();await settle();assert.deepEqual(ui.sent('discard'),[{attachment_id:'up-b.png'}]);assert.equal(send('thread').disabled,true);
 ui.close();
});
test('a file on its way holds the message, and one that fails says so',async()=>{
 const service=company(),hold=gate(),ui=await open({route:at(MARKETING),service}),field=ui.write('room','Segue');
 service.wait=action=>action==='upload'?hold.closed:null;await bring(field,'drop',[new File(['abc'],'a.txt')]);
 assert.equal(ui.one('.ch-room .ch-send').disabled,true);assert.match(ui.one('.ch-room .ch-hint').textContent,/Espere o arquivo/);ui.press(field,'Enter');await settle();assert.equal(ui.sent('channel_post').length,0);
 hold.open();await settle();assert.equal(ui.one('.ch-room .ch-send').disabled,false);
 service.failing={action:'upload',message:'Não coube.',status:413};await bring(field,'drop',[new File(['abc'],'c.txt')]);
 assert.match(ui.one('.ch-room .oa-media-chip.is-error').textContent,/Não coube/);assert.match(ui.one('.ch-room .ch-hint').textContent,/Remova o arquivo/);assert.equal(ui.one('.ch-room .ch-send').disabled,true);
 ui.close();
});
test('a message that does not go returns with its files, before those added since',async()=>{
 const service=company(),hold=gate(),ui=await open({route:at(MARKETING),service}),field=ui.write('room','Segue');await bring(field,'drop',[new File(['abc'],'a.txt')]);
 service.wait=action=>action==='channel_post'?hold.closed:null;service.failing={action:'channel_post',message:'Sem conexão.',status:503};
 ui.press(field,'Enter');await settle();assert.equal(ui.all('.ch-room .oa-media-chip').length,0);await bring(field,'drop',[new File(['abc'],'b.txt')]);
 hold.open();await settle();assert.deepEqual(ui.all('.ch-room .oa-media-chip strong').map(item=>item.textContent),['a.txt','b.txt']);assert.equal(field.value,'Segue');
 ui.close();
});
test('a picture and a player stay when their message is drawn again',async()=>{
 const service=withFiles();service.posts[0].attachments=[PHOTO,{id:'som',name:'Som.mp3',mime_type:'audio/mpeg',size:40}];
 const ui=await open({route:at(MARKETING),service}),image=ui.one('.ch-room .is-picture img');await click(ui,'.ch-room [data-media-type="audio"]');const player=ui.one('.ch-room audio');assert.ok(image&&player);
 service.posts[0]={...service.posts[0],replies:1};await ui.wake();
 assert.ok(ui.one(`[data-key="open-${PLAIN}"]>b`));assert.equal(ui.one('.ch-room .is-picture img'),image);assert.equal(ui.one('.ch-room audio'),player);
 assert.equal(ui.sent('media').length,2,'nothing is read again');ui.close();
});
test('removing says that the files leave too, and whoever only reads still opens them',async()=>{
 const service=withFiles();service.posts[0].can_remove=true;const ui=await open({route:at(MARKETING),service});
 await click(ui,`[data-key="remove-${PLAIN}"]`);assert.match(ui.one('.ch-sure').textContent,/O arquivo sai junto/);await click(ui,`[data-key="sure-${PLAIN}"]`);
 assert.equal(ui.one('.ch-room [data-media-preview="dela"]'),null);ui.close();
 const reader=withFiles(),view=reader.view;reader.view=(...args)=>{const seen=view(...args);seen.channel.can_write=false;return seen;};
 const page=await open({route:at(MARKETING,ROOT),service:reader});await click(page,'[data-media-preview="csv"]');
 assert.equal(page.all('.fv-grid tbody tr').length,2);assert.equal(page.one('[data-file-action="ask"]').hidden,true);page.close();
});
test('an answer under a file is not read yet',async()=>{
 const service=withFiles(),ui=await open({route:at(MARKETING,ROOT),service});await click(ui,'[data-media-preview="csv"]');
 const before=ui.sent('channel_read').length;service.unread=[ROOT];service.channels[0].unread=true;await ui.wake();
 assert.equal(ui.sent('channel_read').slice(before).filter(({body})=>body.thread_id).length,0);
 await click(ui,'[data-file-action="back"]');await ui.wake();assert.equal(ui.sent('channel_read').at(-1).body.thread_id,ROOT);ui.close();
});
