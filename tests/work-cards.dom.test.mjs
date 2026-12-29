// Tasks, pages and databases in a conversation and in a channel: the cards, the item open beside, and the "+" menu.
import test,{after} from 'node:test';
import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';

const dom=new JSDOM('<aside id="menu"></aside><main id="page"></main>',{url:'https://doers.test/#conversations',pretendToBeVisual:true});
const {window}=dom,{document}=window;
window.matchMedia=query=>({media:query,matches:false,addEventListener(){},removeEventListener(){}});
for(const name of ['window','document','location','localStorage','CSS','MutationObserver','HTMLElement','Element','Node','Event','FormData','AbortController','AbortSignal'])if(window[name]!==undefined)Object.defineProperty(globalThis,name,{value:window[name],configurable:true,writable:true});
globalThis.window=window;globalThis.CSS??={escape:value=>String(value).replace(/["\\]/g,'\\$&')};
window.HTMLElement.prototype.getBoundingClientRect=()=>({width:1100,height:700,top:0,left:0,right:0,bottom:0});
const {mountConversations}=await import('../dist/conversations-page.js');
const {mountWorkspacePages}=await import('../dist/workspace-pages.js');
const {createWorkCards,cardLine,cardMarkup,dueText,personText,toneOf,workLink,workRef}=await import('../dist/work-cards.js');
const {richText}=await import('../dist/office-actions-ui.js');
after(()=>{window.close();setTimeout(()=>process.exit(process.exitCode||0),50);});

const settle=async(turns=10)=>{for(let i=0;i<turns;i++)await new Promise(resolve=>setTimeout(resolve,2));};
const uuid=number=>'00000000-0000-4000-8000-'+String(number).padStart(12,'0');
const TASK=uuid(1),DONE=uuid(2),PAGE=uuid(3),CHILD=uuid(4),BASE=uuid(5),SECRET=uuid(6),RECORD=uuid(7),STATE=uuid(8),CHANNEL=uuid(20),ME='me',DAY='2026-12-20T12:00:00Z';
const link=(kind,id)=>workLink(kind,id);

/** The workspace of a fictional company. */
function workspace(){
 const seen=[],items={[TASK]:{id:TASK,title:'Enviar <b>proposta</b>',status:'todo',description:'Mandar para a **Ana**.',outcome:'',revision:3},[DONE]:{id:DONE,title:'Já feita',status:'completed',description:'',outcome:'Feito.',revision:7}};
 const pages={[PAGE]:{id:PAGE,title:'Projetos',parent_id:null,revision:1},[CHILD]:{id:CHILD,title:'Lançamento',parent_id:PAGE,revision:1}};
 const base={id:BASE,name:'Eventos',revision:1,properties:[{id:STATE,name:'Estado',type:'select',options:['Ideia','Confirmado']}],access:null};
 const rows=[{id:RECORD,title:'Feira',revision:4,values:{[STATE]:'Ideia'},database_id:BASE}];
 const state={seen,items,pages,rows,failing:null,secret:true};
 const card=ref=>{const [kind,id]=ref.split(':');
  if(id===SECRET&&state.secret)return {kind,id,unavailable:'restricted'};
  if(kind==='task'&&items[id]){const item=items[id];return {kind,id,title:item.title,status:item.status,due_at:null,assignee_user_id:ME,project:'Evento',revision:item.revision,needs_outcome:item.status!=='completed'&&!item.outcome};}
  if(kind==='page'&&pages[id])return {kind,id,title:pages[id].title,path:pages[id].parent_id?[pages[pages[id].parent_id].title]:[],can_edit:true};
  if(kind==='database'&&id===BASE)return {kind,id,title:base.name,total:rows.length,rows:rows.map(row=>({title:row.title,status:row.values[STATE]||'',date:'2027-01-05'}))};
  return {kind,id,unavailable:'missing'};};
 state.action=(action,payload)=>{
  seen.push([action,payload]);
  if(state.failing?.action===action){const {status,code='',message='Falhou.'}=state.failing;throw Object.assign(new Error(message),{status,code});}
  if(action==='work_cards')return {viewer_id:ME,cards:payload.refs.map(card)};
  if(action==='work_cards_find')return {cards:({task:[TASK,DONE],page:[PAGE,CHILD],database:[BASE]})[payload.kind].map(id=>card(payload.kind+':'+id)).filter(item=>item.title.toLowerCase().includes(payload.q.toLowerCase()))};
  if(action==='work_get'){if(!items[payload.work_id])throw Object.assign(Error('x'),{status:404});return {item:{...items[payload.work_id]}};}
  const item=items[payload.work_id],{expected_revision,idempotency_key,...values}=payload.body;assert.equal(expected_revision,item.revision);assert.ok(idempotency_key);
  Object.assign(item,values,{revision:item.revision+1});return {item:{...item}};
 };
 state.scope=()=>({storageScope:{scope:'me/org/agent',actor:ME},readOnly:false,onAuth(){},requestFile(){},
  loadEditor:async()=>({mountTaskEditor:host=>{host.textContent='Texto da página';return {destroy(){},setReadOnly(){}};}}),
  request:async(path,{method='GET',body}={})=>{
   seen.push([method+' '+path,body]);const capabilities={create:true,update:true};
   if(path.startsWith('?'))return {work_items:[],views:[],property_definitions:[],projects:[]};
   if(path==='/workspace-pages')return {pages:Object.values(pages),capabilities};
   const page=/^\/workspace-pages\/([^/?]+)$/.exec(path)?.[1];
   if(page){if(method==='PATCH')Object.assign(pages[page],{title:body.title??pages[page].title,revision:pages[page].revision+1});return {item:{...pages[page],document:{type:'doc',content:[]}},capabilities};}
   if(path==='/workspace-databases')return {databases:[base],views:[],capabilities};
   if(method==='PATCH'){if(state.failing?.action==='record')throw Object.assign(new Error('Mudou.'),{status:state.failing.status});const row=rows.find(item=>path.endsWith(item.id));Object.assign(row,{values:{...row.values,...body.values},revision:row.revision+1});return {item:{...row}};}
   if(path.includes('/records'))return {rows:rows.map(row=>({...row})),has_more:false};
   return {};
  }});
 return state;
}
async function open(text,{answer='Pronto.',work=workspace(),readOnly=false,beside=true,channel=false,running=false}={}){
 const sent=[],page=document.querySelector('#page');
 const chat={id:'c1',kind:'chat',title:'Conversa',profile_ids:['default'],status:running?'running':'completed',created_at:DAY,updated_at:DAY,runs:running?[{id:'r1',profile_id:'default',status:'running'}]:[],messages:[{id:'m1',role:'user',text,created_at:DAY},{id:'m2',role:'assistant',profile_id:'default',run_id:'r',text:answer,created_at:DAY}]};
 const other={...chat,id:'c2',title:'Outra',messages:[{id:'m3',role:'user',text:'Oi',created_at:DAY}]};
 const posts=[{id:uuid(30),seq:1,author_id:ME,author_name:'Bia',profile_id:null,text,mentions:[],attachments:[],refused:[],reply_files:0,created_at:DAY,removed:false,can_remove:true,replies:0,unread:false,last_reply_at:null,repliers:[],working_profiles:[]}];
 const room=()=>({enabled:true,viewer_id:ME,channels:[{id:CHANNEL,name:'geral',unread:false}],archived:[],channel:{id:CHANNEL,name:'geral',archived:false,last_seq:posts.length,can_manage:true,can_write:!readOnly},posts,has_more:false,unread_threads:[],thread:null});
 const view=mountConversations(page,{listHost:document.querySelector('#menu'),route:channel?'canal-'+CHANNEL:'c1',selectedProfile:'default',readOnly,userName:()=>'Bia',onRoute(){},onOpenArea(){},onRetryTeam(){},...(beside?{onWork:work.scope}:{}),
  onAction:async(action,payload={})=>{
   if(action.startsWith('work_'))return work.action(action,payload);
   if(action==='channel_post'){sent.push(payload.body);if(work.failing?.action===action)throw Object.assign(new Error('Sem conexão.'),{status:503});posts.push({...posts[0],id:uuid(31+posts.length),seq:posts.length+1,text:payload.body.text});return {...room(),post_id:posts.at(-1).id};}
   if(action.startsWith('channel_'))return room();
   if(['send','create','message','steer'].includes(action)){sent.push(payload);return {conversation:chat};}
   return {enabled:true,channels:true,capabilities:{chat:!readOnly,media:true,steer:true},conversations:[chat,other]};
  }});
 view.update({profiles:[{id:'default',name:'Steve',role:'Direção'}]});await settle();
 const one=selector=>document.querySelector(selector),all=selector=>[...document.querySelectorAll(selector)];
 const press=(target,key)=>{const event=new window.KeyboardEvent('keydown',{key,bubbles:true,cancelable:true});target.dispatchEvent(event);return event;};
 const type=(field,value)=>{field.value=value;field.dispatchEvent(new window.Event('input',{bubbles:true}));};
 return {view,work,sent,one,all,press,type,asked:action=>work.seen.filter(([name])=>name===action).map(([,payload])=>payload),click:async selector=>{one(selector).click();await settle();},close(){view.destroy();}};
}

test('only an address of this panel is an item, and only alone in its line it is a card',()=>{
 assert.equal(workRef(link('task',TASK)),'task:'+TASK);assert.equal(workRef('https://doers.test/#work/pages/'+PAGE),'page:'+PAGE);
 for(const other of ['https://outro.test/#work/tasks/'+TASK,'https://doers.test/x#work/tasks/'+TASK,'https://doers.test/#work/tasks/1','https://doers.test/#work/pages/'+PAGE+'/files/'+BASE,'javascript:alert(1)',''])assert.equal(workRef(other),'',other);
 assert.match(cardLine('  '+link('page',PAGE)),/^<div class="wc-slot" data-work-card="page:/);assert.match(cardLine(`[A página](${link('page',PAGE)})`),/data-named[^>]*>A página</);
 // An agent does not know where the panel is, so it writes only the end of the address.
 assert.equal(workRef('#work/pages/'+PAGE),'page:'+PAGE);assert.equal(workRef('#work/notas/'+PAGE),'');assert.match(cardLine(`[A página](#work/pages/${PAGE})`),/data-work-card="page:[^>]*><a[^>]*data-named[^>]*>A página</);assert.match(cardLine('#work/databases/'+BASE),/data-work-card="database:/);assert.equal(cardLine('#work/notas/1'),'');
 assert.match(richText(`Veja [A página](#work/pages/${PAGE}) pronta.`),/^<p>Veja <a class="oa-link wc-link" data-work-ref="page:[^>]*>A página<\/a> pronta\.<\/p>$/);assert.ok(!richText('[x](#outro)').includes('<a'));assert.ok(!richText(`[x](#work/notas/${PAGE})`).includes('<a'));
 assert.equal(cardLine('Veja '+link('page',PAGE)),'');assert.equal(cardLine('https://exemplo.test/a'),'');
});
test('a Google file alone in its line is a card that opens there, and nothing else passes for one',()=>{
 for(const [address,name] of [['https://docs.google.com/spreadsheets/d/a/edit','Planilha do Google'],['https://docs.google.com/document/d/a','Documento do Google'],['https://drive.google.com/file/d/a/view','Google Drive']])assert.ok(cardLine(address).includes(name),address);
 const safe=cardLine('https://docs.google.com/document/d/a?x="onmouseover=1');assert.ok(!safe.includes('"onmouseover'));assert.match(cardLine('https://docs.google.com/document/d/a'),/target="_blank" rel="noopener noreferrer"/);
 for(const other of ['http://docs.google.com/document/d/a','https://docs.google.com.mal.test/document/d/a','https://eu@docs.google.com/document/d/a','https://docs.google.com/'])assert.equal(cardLine(other),'',other);
});
test('what a person wrote stays as typed around the cards',()=>{
 const html=personText(`Olha <isto>:\n${link('task',TASK)}\ne **aquilo** em ${link('page',PAGE)}.`);
 assert.ok(html.startsWith('<p>Olha &lt;isto&gt;:</p><div class="wc-slot"'));assert.match(html,/<p>e \*\*aquilo\*\* em <a [^>]*data-work-ref="page:[^>]*>Página do Espaço de trabalho<\/a>\.<\/p>$/);
});
test('the due date in words, and a card never carries markup of the item',()=>{
 const now=new Date('2026-12-28T15:00:00Z');
 assert.deepEqual([dueText('2026-12-28T13:00:00Z',false,now),dueText('2026-12-26T13:00:00Z',false,now),dueText('2026-12-26T13:00:00Z',true,now),dueText('2027-01-05T13:00:00Z',false,now),dueText('',false,now)],
  [{text:'Vence hoje',late:false},{text:'Atrasada, 26 dez',late:true},{text:'26 dez',late:false},{text:'5 jan 2027',late:false},null]);
 for(const kind of ['task','page','database'])assert.ok(!cardMarkup({kind,id:TASK,title:'<img src=x>',status:'todo',total:1,rows:[{title:'<img src=x>',status:'<img src=x>'}],path:['<img src=x>'],emoji:'<img src=x>',project:'<img src=x>'},{personName:()=>'<img src=x>',canEdit:true}).includes('<img'),kind);
});

test('a usual situation has the colour of its meaning, and its opposite does not share it',()=>{
 const same=(tone,...words)=>{for(const word of words)assert.equal(toneOf(word),tone,word);};
 same(3,'Confirmado','CONFIRMADA','Concluído','Concluída','Pago','Aprovados',' Entregue ','Feito');
 same(2,'Pendente','A confirmar','Em revisão');same(5,'Recusado','Atrasada','Cancelado');same(1,'Em andamento');same(0,'A fazer','Inativo','Não iniciado','Não concluído','Não aprovada','Não paga','Sem resposta');
 assert.equal(toneOf('Lisboa'),toneOf('Lisboa'));
 for(const word of ['Lisboa','','🙂',null])assert.ok(toneOf(word)>=0&&toneOf(word)<6);
});
test('the links of a message become cards of the items as they are now, read together',async()=>{
 const ui=await open([link('task',TASK),link('page',CHILD),link('database',BASE),link('page',SECRET),link('task',uuid(99))].join('\n'),{answer:`Veja ${link('page',PAGE)} e [o plano](${link('page',CHILD)}).`});
 assert.equal(ui.asked('work_cards').length,1);assert.equal(ui.asked('work_cards')[0].refs.length,6);
 assert.deepEqual(ui.all('.from-user .wc-card strong').map(item=>item.textContent),['Enviar <b>proposta</b>','Lançamento','Eventos','Página restrita','Tarefa não encontrada']);
 assert.match(ui.one('.is-task .wc-meta').textContent,/A fazer.*Você/);assert.match(ui.one('.is-base').textContent,/1 registro.*Feira.*Ideia.*5 jan/s);
 assert.equal(ui.all('.is-off a,.is-off button').length,0,'what cannot be seen does not open');
 assert.deepEqual(ui.all('.oa-message:not(.from-user) .wc-link').map(item=>item.textContent),['Projetos','o plano'],'inside a sentence the item gives its name, unless the link had one');
 ui.close();
});
test('when the cards cannot be read the links stay, and losing the access takes back what was read',async()=>{
 const work=workspace();work.failing={action:'work_cards',status:503};
 const ui=await open(link('task',TASK),{work});assert.equal(ui.one('.wc-slot .wc-link').getAttribute('href'),'#work/tasks/'+TASK);assert.equal(ui.one('.wc-card'),null);ui.close();
 const other=await open(link('task',TASK));assert.ok(other.one('.wc-card'));
 other.work.failing={action:'work_get',status:404};await other.click('.wc-open');assert.match(other.one('.wb-body').textContent,/não está mais disponível/);assert.equal(other.one('.wb-foot').hidden,true);other.close();
});
test('a task opens beside; the same card, or Esc, closes it and the keyboard goes back',async()=>{
 const ui=await open(link('task',TASK));
 ui.type(ui.one('[name="work-prompt"]'),'rascunho');await ui.click('.wc-open');
 assert.ok(ui.one('.oa-hub').classList.contains('has-file-document'));assert.equal(ui.one('.wc-open').getAttribute('aria-current'),'true');assert.equal(document.activeElement.dataset.workBeside,'close');
 assert.equal(ui.one('.wb-title').textContent,'Enviar <b>proposta</b>');assert.equal(ui.one('.wb-text strong').textContent,'Ana');assert.equal(ui.one('[name="work-prompt"]').value,'rascunho');
 assert.equal(ui.one('[data-work-beside="full"]').getAttribute('href'),'#work/tasks/'+TASK);
 await ui.click('.wc-open');assert.equal(ui.one('.wb-pane'),null);
 await ui.click('.wc-open');await ui.click('[data-work-beside="focus"]');assert.ok(ui.one('.oa-hub').classList.contains('is-file-focused'));
 ui.press(ui.one('[data-work-beside="focus"]'),'Escape');await settle();assert.ok(ui.one('.wb-pane'),'first it gives the conversation back');
 ui.press(ui.one('[data-work-beside="focus"]'),'Escape');await settle();assert.equal(ui.one('.wb-pane'),null);assert.equal(document.activeElement.dataset.workOpen,'task:'+TASK);
 assert.ok(!ui.one('.oa-hub').classList.contains('has-file-document'));ui.close();
});
test('closing a task asks what was done once, in the card or beside, and the card follows',async()=>{
 const ui=await open(link('task',TASK));await ui.click('.wc-tick');
 assert.equal(document.activeElement.className,'wb-outcome');assert.equal(ui.asked('work_update').length,0);
 ui.one('.wb-close').dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true}));await settle();assert.equal(ui.asked('work_update').length,0,'nothing goes without the result');
 ui.type(ui.one('.wb-outcome'),'Enviada.');await ui.view.refresh?.();assert.equal(ui.one('.wb-outcome').value,'Enviada.');
 ui.one('.wb-close').dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true}));await settle();
 const [first]=ui.asked('work_update');assert.deepEqual([first.work_id,first.body.status,first.body.outcome,first.body.expected_revision],[TASK,'completed','Enviada.',3]);assert.equal(ui.sent.length,0,'the message form did not take it');
 assert.ok(ui.one('.wc-card.is-done'));assert.match(ui.one('.wb-task').textContent,/Enviada\./);assert.equal(ui.one('.wb-foot').textContent,'Reabrir tarefa');assert.equal(document.activeElement.dataset.workBeside,'reopen','the keyboard goes on from there');
 await ui.click('.wc-tick');assert.equal(ui.work.items[TASK].status,'todo');assert.equal(ui.one('.wc-card.is-done'),null);
 await ui.click('.wc-tick');assert.equal(ui.work.items[TASK].status,'completed','the result is already there');ui.close();
});
test('a refusal is said in the panel, and the choice of the person is not lost',async()=>{
 const ui=await open(link('task',DONE));ui.work.failing={action:'work_update',status:409,code:'work_execution_active'};
 await ui.click('.wc-tick');assert.match(ui.one('.wb-problem').textContent,/agente está trabalhando/);assert.ok(ui.one('.wc-card.is-done'));
 ui.work.failing=null;const select=ui.one('[data-work-beside="status"]');select.value='waiting';select.dispatchEvent(new window.Event('change',{bubbles:true}));await settle();
 assert.equal(ui.work.items[DONE].status,'waiting');assert.equal(ui.one('.wb-problem').textContent,'');ui.close();
});
test('a repeated try keeps its key, so the service does not do it twice',async()=>{
 const ui=await open(link('task',DONE));await ui.click('.wc-open');ui.work.failing={action:'work_update',status:503};
 await ui.click('[data-work-beside="reopen"]');await ui.click('[data-work-beside="reopen"]');
 const keys=ui.asked('work_update').map(({body})=>body.idempotency_key);assert.equal(keys.length,2);assert.equal(keys[0],keys[1]);ui.close();
});
test('who only reads sees the item without any way to change it',async()=>{
 const ui=await open(link('task',TASK),{readOnly:true});assert.equal(ui.one('button.wc-tick'),null);await ui.click('.wc-open');
 assert.equal(ui.one('.wb-pane select'),null);assert.equal(ui.one('.wb-foot').hidden,true);assert.match(ui.one('.wb-task').textContent,/A fazer/);ui.close();
});
test('a page opens in its own editor, goes to another page in the panel, and "Voltar" returns',async()=>{
 const ui=await open(link('page',PAGE)+'\n'+link('page',CHILD));await ui.click(`[data-work-open="page:${PAGE}"]`);await settle(20);
 assert.equal(ui.one('.wb-pane .workspace-pages__title').value,'Projetos');assert.match(ui.one('.wb-pane').textContent,/Texto da página/);assert.equal(ui.one('[data-work-beside="back"]'),null);
 const mounts=ui.asked('GET /workspace-pages').length;await ui.click(`.wb-pane a[href="#work/pages/${CHILD}"]`);await settle(20);
 assert.equal(ui.one('.wb-pane .workspace-pages__title').value,'Lançamento');assert.equal(ui.one('.wb-pane .oa-file-head p').textContent,'Projetos');assert.equal(ui.one(`[data-work-open="page:${CHILD}"]`).getAttribute('aria-current'),'true');
 await ui.click('[data-work-beside="back"]');await settle(20);assert.equal(ui.one('.wb-pane .workspace-pages__title').value,'Projetos');assert.equal(ui.one('[data-work-beside="back"]'),null);
 assert.equal(ui.asked('GET /workspace-pages').length,mounts,'the same screen serves every item');ui.close();
});
test('a new title is saved when the panel closes, and the card takes it',async()=>{
 const ui=await open(link('page',PAGE));await ui.click('.wc-open');await settle(20);
 ui.type(ui.one('.workspace-pages__title'),'Projetos de janeiro');await ui.click('[data-work-beside="close"]');await settle(20);
 assert.equal(ui.work.pages[PAGE].title,'Projetos de janeiro');assert.equal(ui.one('.wc-card strong').textContent,'Projetos de janeiro');ui.close();
});
test('a choice of a database changes beside, and a change of somebody else gives the value back',async()=>{
 const ui=await open(link('database',BASE));await ui.click('.wc-open');await settle(20);
 assert.equal(ui.one('.wb-pane .oa-file-head h2').textContent,'Eventos');
 const pick=async value=>{const select=ui.one('.workspace-db__choice select');select.value=value;select.dispatchEvent(new window.Event('change',{bubbles:true}));await settle(20);};
 await pick('Confirmado');const [,body]=ui.work.seen.find(([name])=>name.startsWith('PATCH'));assert.deepEqual([body.values,body.expected_revision],[{[STATE]:'Confirmado'},4]);
 assert.match(ui.one('.wc-card.is-base').textContent,/Confirmado/);assert.equal(document.activeElement,ui.one('.workspace-db__choice select'));
 for(const status of [409,503]){ui.work.failing={action:'record',status};await pick('Ideia');assert.equal(ui.one('.workspace-db__choice select').value,'Confirmado',String(status));}ui.close();
});
test('an item that stops being visible leaves the panel at once',async()=>{
 const work=workspace();work.secret=false;work.pages[SECRET]={id:SECRET,title:'Salários',parent_id:null,revision:1};
 const ui=await open(link('page',SECRET),{work});await ui.click('.wc-open');await settle(20);assert.equal(ui.one('.workspace-pages__title').value,'Salários');
 const later=async()=>{const real=Date.now;Date.now=()=>real()+20000;try{ui.view.update({profiles:[{id:'default',name:'Steve',role:'Direção'}]});await settle(20);}finally{Date.now=real;}};
 work.secret=true;await later();
 assert.match(ui.one('.wb-body').textContent,/restrito/);assert.ok(!document.querySelector('.oa-hub').textContent.includes('Salários'));assert.equal(ui.one('.workspace-pages__title'),null);assert.equal(ui.one('[data-work-beside="full"]'),null);ui.close();
});
test('another conversation closes the panel',async()=>{
 const ui=await open(link('task',TASK));await ui.click('.wc-open');ui.view.setRoute?.('c2');ui.view.openConversation?.('c2');await settle();
 assert.equal(ui.one('.wb-pane'),null);assert.ok(!ui.one('.oa-hub').classList.contains('has-file-document'));ui.close();
});
test('without room beside, the card is a plain link to the item',async()=>{
 const ui=await open(link('task',TASK),{beside:false});const event=new window.MouseEvent('click',{bubbles:true,cancelable:true});event.preventDefault=()=>assert.fail('the browser must follow the link');
 ui.one('.wc-open').dispatchEvent(event);await settle();assert.equal(ui.one('.wb-pane'),null);assert.equal(ui.one('button.wc-tick'),null);ui.close();
});

test('the "+" finds an item by its name and sends its link with the message',async()=>{
 const ui=await open('Oi');await ui.click('[data-media="menu"]');
 assert.deepEqual(ui.all('.wc-menu [role="menuitem"]').map(item=>item.textContent.trim()),['Enviar arquivo','Tarefa','Página','Base de dados']);assert.equal(ui.one('[data-media="menu"]').getAttribute('aria-expanded'),'true');
 ui.press(document.activeElement,'Escape');assert.equal(ui.one('.wc-menu'),null);assert.equal(document.activeElement.dataset.media,'menu');
 await ui.click('[data-media="menu"]');await ui.click('[data-pick-kind="page"]');assert.equal(ui.all('[data-pick-item]').length,2);
 ui.type(ui.one('.wc-find input'),'lanç');await new Promise(resolve=>setTimeout(resolve,220));await settle();assert.equal(ui.all('[data-pick-item]').length,1);
 ui.press(ui.one('.wc-find input'),'Enter');await settle();assert.equal(ui.one('.wc-menu'),null);assert.equal(ui.sent.length,0);assert.equal(document.activeElement.name,'work-prompt');
 assert.match(ui.one('.oa-media-chip.is-work').textContent,/Lançamento.*Página/);
 ui.type(ui.one('[name="work-prompt"]'),'Revise');ui.one('.oa-compose').dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true}));await settle();
 assert.equal(ui.sent[0].message??ui.sent[0].body?.message,'Revise\n'+link('page',CHILD));assert.equal(ui.one('.oa-media-chip'),null);ui.close();
});
test('in a channel the items go in the message, and a failure gives them back',async()=>{
 const ui=await open('Bom dia',{channel:true});const add=async kind=>{await ui.click('.ch-room [data-media="menu"]');await ui.click(`[data-pick-kind="${kind}"]`);await ui.click('[data-pick-item="0"]');};
 await add('task');await add('task');assert.equal(ui.all('.oa-media-chip.is-work').length,1,'the same item goes once');
 const field=ui.one('.ch-room textarea');ui.type(field,'Vejam');ui.work.failing={action:'channel_post'};ui.press(field,'Enter');await settle();
 assert.equal(field.value,'Vejam');assert.equal(ui.all('.oa-media-chip.is-work').length,1);
 ui.work.failing=null;ui.press(field,'Enter');await settle();assert.equal(ui.sent.at(-1).text,'Vejam\n'+link('task',TASK));
 assert.ok(ui.one('.ch-room .wc-card.is-task'));assert.equal(ui.one('.oa-media-chip'),null);ui.close();
});
test('in a channel the item opens beside, and its form is not taken for a message',async()=>{
 const ui=await open(link('task',TASK),{channel:true});await ui.click('.cv-channel .wc-tick');
 assert.ok(ui.one('.cv-channel').classList.contains('has-file-document'));ui.type(ui.one('.wb-outcome'),'Feito.');ui.press(ui.one('.wb-outcome'),'Enter');
 ui.one('.wb-close').dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true}));await settle();
 assert.equal(ui.sent.length,0);assert.equal(ui.work.items[TASK].status,'completed');assert.ok(ui.one('.cv-channel .wc-card.is-done'));
 ui.press(ui.one('[data-work-beside="reopen"]'),'Escape');await settle();assert.equal(ui.one('.wb-pane'),null);assert.ok(!ui.one('.cv-channel').classList.contains('has-file-document'));ui.close();
});

const later=async(ui,turns=20)=>{const real=Date.now;Date.now=()=>real()+20000;try{ui.view.update({profiles:[{id:'default',name:'Steve',role:'Direção'}]});await settle(turns);}finally{Date.now=real;}};
test('what was written about a task waits for the person: Esc, another card or closing never throw it away',async()=>{
 const ui=await open(link('task',TASK)+'\n'+link('page',PAGE));await ui.click('.wc-tick');ui.type(ui.one('.wb-outcome'),'Mandei ontem');
 ui.press(ui.one('.wb-outcome'),'Escape');await settle();assert.ok(ui.one('.wb-pane'),'Esc only leaves the field');assert.equal(ui.one('.wb-outcome'),null);assert.equal(document.activeElement.dataset.workBeside,'complete');
 await ui.click('[data-work-beside="complete"]');assert.equal(ui.one('.wb-outcome').value,'Mandei ontem');
 await ui.click(`[data-work-open="page:${PAGE}"]`);await settle(20);await ui.click('.wc-tick');assert.equal(ui.one('.wb-outcome').value,'Mandei ontem');
 await ui.click('[data-work-beside="close"]');await ui.click('.wc-tick');assert.equal(ui.one('.wb-outcome').value,'Mandei ontem');
 ui.one('.wb-close').dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true}));await settle();assert.equal(ui.work.items[TASK].outcome,'Mandei ontem');ui.close();
});
test('an item goes with the guidance given while the agent works, alone or with words',async()=>{
 const ui=await open('Oi',{running:true}),send=async()=>{ui.one('.oa-compose').dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true}));await settle();};
 const add=async()=>{await ui.click('[data-media="menu"]');await ui.click('[data-pick-kind="task"]');await ui.click('[data-pick-item="0"]');};
 const button=()=>ui.one('.oa-compose [type="submit"]');assert.equal(button().disabled,true);
 await add();assert.equal(button().disabled,false);await later(ui);assert.equal(button().disabled,false,'a new reading does not close it');await send();assert.equal(ui.sent.at(-1).message,link('task',TASK));assert.equal(ui.sent.at(-1).run_id,'r1');assert.equal(ui.one('.oa-media-chip'),null);
 await add();ui.type(ui.one('[name="work-prompt"]'),'Use esta');await send();assert.equal(ui.sent.at(-1).message,'Use esta\n'+link('task',TASK));ui.close();
});
test('losing the access takes the names inside sentences too, but not the ones the author wrote',async()=>{
 const ui=await open('Oi',{answer:`Veja ${link('page',PAGE)} e [o plano](${link('page',CHILD)}).`}),names=()=>ui.all('.oa-message:not(.from-user) .wc-link').map(item=>item.textContent);
 assert.deepEqual(names(),['Projetos','o plano']);ui.work.failing={action:'work_cards',status:403};await later(ui);
 assert.deepEqual(names(),['Página do Espaço de trabalho','o plano']);ui.close();
});
test('a refresh asked during a reading is not forgotten',async()=>{
 const host=document.createElement('div');document.body.append(host);host.innerHTML=cardLine(link('task',TASK));
 let status='todo',calls=0,release;const cards=createWorkCards(host,{ask:async()=>{const seen=status;if(++calls===1)await new Promise(resolve=>{release=resolve;});return {viewer_id:ME,cards:[{kind:'task',id:TASK,title:'T',status:seen,revision:calls}]};}});
 cards.sync();status='completed';cards.sync({now:true});release();await settle();assert.equal(calls,2);assert.equal(cards.get('task:'+TASK).status,'completed');cards.destroy();host.remove();
});
test('a message of a channel too long with its links says so and keeps everything',async()=>{
 const ui=await open('Bom dia',{channel:true});await ui.click('.ch-room [data-media="menu"]');await ui.click('[data-pick-kind="task"]');await ui.click('[data-pick-item="0"]');
 const field=ui.one('.ch-room textarea'),long='a'.repeat(7990);ui.type(field,long);ui.press(field,'Enter');await settle();
 assert.equal(ui.sent.length,0);assert.equal(field.value,long);assert.match(ui.one('.ch-room .ch-problem').textContent,/8\.000/);assert.equal(ui.all('.oa-media-chip.is-work').length,1);ui.close();
});

/** The workspace and the panel beside, open at once over the same browser storage. */
async function twoScreens(work=workspace()){
 localStorage.clear();const state={fail:0,hold:null};
 const make=()=>{const host=document.createElement('div');document.body.append(host);const scope=work.scope();
  const pages=mountWorkspacePages(host,{...scope,request:async(path,options)=>{if(options?.method==='PATCH'){if(state.hold)await state.hold;if(state.fail)throw Object.assign(new Error('x'),{status:state.fail});}return scope.request(path,options);}});
  return {pages,host,title:()=>host.querySelector('.workspace-pages__title'),status:()=>host.querySelector('[data-state]')?.dataset.state,
   async show(id){pages.setVisible(true);pages.openPage(id);await settle(20);},async leave({page=true}={}){pages.setVisible(false);if(page)pages.openPage(null);await settle(20);},
   type(value){this.title().value=value;this.title().dispatchEvent(new window.Event('input',{bubbles:true}));},end(){pages.destroy();host.remove();}};};
 const drafts=()=>Object.keys(localStorage).filter(key=>key.startsWith('doers.work.autosave')).flatMap(key=>JSON.parse(localStorage.getItem(key)).entries.map(entry=>entry.form.title)).sort();
 const full=make(),side=make();return {work,state,full,side,make,drafts,end(){full.end();side.end();localStorage.clear();}};
}
test('a draft written beside survives in the workspace, whatever is saved there',async()=>{
 for(const status of [503,409]){
  const s=await twoScreens();await s.full.show(PAGE);await s.full.leave({page:false});
  s.state.fail=status;await s.side.show(CHILD);s.side.type('Rascunho ao lado');await s.side.leave();assert.deepEqual(s.drafts(),['Rascunho ao lado'],String(status));
  await s.full.show(PAGE);s.full.type('Projetos, revisto');await s.full.leave({page:false});assert.deepEqual(s.drafts(),['Projetos, revisto','Rascunho ao lado']);
  await s.full.show(CHILD);assert.equal(s.full.title().value,'Rascunho ao lado');assert.equal(s.full.status(),status===409?'conflict':'error');s.end();
 }
});
test('the draft follows the page from one screen to the other, and is saved once',async()=>{
 const s=await twoScreens();await s.full.show(PAGE);s.state.fail=503;s.full.type('Um');await s.full.leave({page:false});
 await s.side.show(PAGE);assert.equal(s.side.title().value,'Um');s.side.type('Um e dois');s.state.fail=0;
 s.side.host.querySelector('.workspace-pages__recovery button, [class*="recovery"] button').click();await settle(30);assert.equal(s.work.pages[PAGE].title,'Um e dois');assert.deepEqual(s.drafts(),[]);
 await s.side.leave();await s.full.show(PAGE);assert.equal(s.full.title().value,'Um e dois','the workspace does not keep the old one');assert.equal(s.full.status(),'saved');s.end();
});
test('opening the page elsewhere waits for the save on its way',async()=>{
 const s=await twoScreens();let release;await s.side.show(PAGE);s.state.hold=new Promise(resolve=>{release=resolve;});s.side.type('Salvando');await s.side.leave();
 await s.full.show(PAGE);assert.equal(s.full.title(),null);release();s.state.hold=null;await settle(20);
 assert.equal(s.full.title().value,'Salvando');assert.equal(s.full.status(),'saved');assert.deepEqual(s.drafts(),[]);s.end();
});
test('a draft whose screen is gone is still there for the next one',async()=>{
 const s=await twoScreens();await s.full.show(PAGE);await s.full.leave({page:false});s.state.fail=503;await s.side.show(CHILD);s.side.type('Sem rede');await s.side.leave();s.side.end();
 await s.full.show(PAGE);s.full.type('Outra');await s.full.leave({page:false});assert.deepEqual(s.drafts(),['Outra','Sem rede']);
 await s.full.show(CHILD);assert.equal(s.full.title().value,'Sem rede');s.full.end();
 const next=s.make();await next.show(CHILD);assert.equal(next.title().value,'Sem rede');s.state.fail=0;await new Promise(resolve=>setTimeout(resolve,1100));await settle();
 assert.equal(s.work.pages[CHILD].title,'Sem rede','it goes by itself when the network is back');assert.equal(next.status(),'saved');next.end();s.end();
});
test('an old copy of a draft that was already saved elsewhere is not sent again',async()=>{
 const s=await twoScreens();s.state.fail=503;await s.side.show(CHILD);s.side.type('Uma vez');await s.side.leave();s.side.end();
 await s.full.show(null);const other=s.make();s.state.fail=0;await other.show(CHILD);await new Promise(resolve=>setTimeout(resolve,1100));await settle();assert.equal(other.status(),'saved');other.end();
 const sent=()=>s.work.seen.filter(([name])=>name.startsWith('PATCH')).length,before=sent();window.dispatchEvent(new window.Event('online'));await settle();assert.equal(sent(),before);assert.deepEqual(s.drafts(),[]);s.end();
});

test('the same page in a conversation and then in a channel never goes back in time',async()=>{
 for(const fail of [0,503]){
  localStorage.clear();const work=workspace(),scope=work.scope;let broken=0;work.scope=()=>{const given=scope();return {...given,request:async(path,options)=>{if(options?.method==='PATCH'&&broken)throw Object.assign(new Error('x'),{status:broken});return given.request(path,options);}};};
  const ui=await open(link('page',PAGE),{work});await ui.click('.oa-hub .wc-open');await settle(20);ui.type(ui.one('.wb-pane .workspace-pages__title'),'Escrito na conversa');
  ui.view.route('canal-'+CHANNEL);await settle(20);assert.equal(ui.one('.wb-pane'),null,'nothing stays open behind the channel');assert.equal(work.pages[PAGE].title,'Escrito na conversa');
  await ui.click('.cv-channel .wc-open');await settle(20);const field=()=>ui.one('.wb-pane .workspace-pages__title');assert.equal(field().value,'Escrito na conversa');
  broken=fail;ui.type(field(),'Escrito no canal');ui.view.route('c1');await settle(30);await ui.click('.oa-hub .wc-open');await settle(20);
  assert.equal(field().value,'Escrito no canal',String(fail));broken=0;ui.type(field(),'Escrito no canal e mais');
  if(fail){ui.one('.workspace-pages__recovery button').click();await settle(30);}else{await ui.click('[data-work-beside="close"]');await settle(20);}
  assert.equal(work.pages[PAGE].title,'Escrito no canal e mais');ui.close();localStorage.clear();
 }
});
test('two panels open on the same page: the one left behind stops writing and says so',async()=>{
 const s=await twoScreens();await s.full.show(PAGE);const old=s.full.title();await s.side.show(PAGE);
 assert.equal(s.full.title(),null);assert.match(s.full.host.textContent,/aberta em outro lugar/);
 s.side.type('Mais novo');old.value='Velho';old.dispatchEvent(new window.Event('input',{bubbles:true}));await s.side.leave();assert.equal(s.work.pages[PAGE].title,'Mais novo');
 [...s.full.host.querySelectorAll('button')].find(button=>button.textContent==='Abrir aqui').click();await settle(20);assert.equal(s.full.title().value,'Mais novo');s.end();
});
test('a draft handed over refuses what still comes from the old screen',async()=>{
 const {createWorkAutosave}=await import('../dist/work-autosave.js');localStorage.clear();const calls=[],lost=[];
 const make=name=>createWorkAutosave({scope:'s',actor:'a',storage:localStorage,win:window,values:form=>({title:form.title}),makeBody:entry=>entry.form.title===entry.form._base.title?null:{title:entry.form.title,expected_revision:entry.form.revision},onSaved(){},onConflict(){},onStatus(){},onAuth(){},onLost:entry=>lost.push([name,entry.key]),
  request:async(path,{body})=>{calls.push([name,body.title]);return {item:{id:PAGE,title:body.title,revision:calls.length+1}};}});
 const one=make('um'),two=make('dois'),entry=one.attach(PAGE,{id:PAGE,title:'A',revision:1,_base:{title:'A'}});
 await two.adopt(PAGE);assert.deepEqual(lost,[['um',PAGE]]);
 entry.form.title='Velho';one.changed(entry);one.resolved(entry);assert.equal(await one.flush(entry,{retry:true}),false);assert.deepEqual(calls,[]);assert.equal(two.owns(PAGE),true);
 const mine=two.get(PAGE);mine.form.title='Novo';two.changed(mine);assert.equal(await two.flush(mine),true);assert.deepEqual(calls,[['dois','Novo']]);one.dispose();two.dispose();localStorage.clear();
});

test('a task opened from the list while its creation is still being confirmed goes on saving',async()=>{
 const {createWorkAutosave}=await import('../dist/work-autosave.js');localStorage.clear();let lose=true;const server={title:'',revision:0},sent=[];
 const saver=createWorkAutosave({scope:'t',actor:'a',storage:localStorage,win:window,values:form=>({title:form.title}),makeBody:entry=>entry.form.id&&entry.form.title===entry.form._base?.title?null:{title:entry.form.title,...(entry.form.id?{expected_revision:entry.form.revision}:{})},baseFromSaved:saved=>({title:saved.title}),onSaved(){},onConflict(){},onStatus(){},onAuth(){},
  request:async(path,{method,body})=>{sent.push([method,body.title]);if(method==='POST'){Object.assign(server,{title:body.title,revision:1});if(lose){lose=false;throw new Error('perdida');}}else{assert.equal(body.expected_revision,server.revision);Object.assign(server,{title:body.title,revision:server.revision+1});}return {item:{id:TASK,...server}};}});
 const created=saver.attach('new:1',{title:'Nova'});saver.changed(created);assert.equal(await saver.flush(created),false);
 const opened=saver.attach(TASK,{id:TASK,title:'Nova',revision:1,_base:{title:'Nova'}});assert.equal(await saver.flush(created,{retry:true}),true);
 opened.form.title='Editado';saver.changed(opened);assert.match(localStorage.getItem(Object.keys(localStorage)[0]),/Editado/,'kept in the browser until it is confirmed');
 assert.equal(await saver.flush(opened),true);assert.equal(server.title,'Editado');assert.deepEqual(sent,[['POST','Nova'],['POST','Nova'],['PATCH','Editado']]);saver.dispose();localStorage.clear();
});
