// The Conversas page with a fictional team: list, address, panel, phone and what each row says.
import test,{after} from 'node:test';
import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';

const dom=new JSDOM('<aside id="menu"></aside><main id="page"></main>',{url:'https://doers.test/#conversations',pretendToBeVisual:true});
const {window}=dom,{document}=window;
const screens=new Map();
const media=query=>{if(!screens.has(query)){const listeners=new Set();screens.set(query,{media:query,matches:false,addEventListener:(_type,run)=>listeners.add(run),removeEventListener:(_type,run)=>listeners.delete(run),set(value){this.matches=value;for(const run of listeners)run();}});}return screens.get(query);};
window.matchMedia=media;
for(const name of ['window','document','localStorage','CSS','MutationObserver','HTMLElement','Element','Node','Event','FormData','AbortController','AbortSignal'])if(window[name]!==undefined)Object.defineProperty(globalThis,name,{value:window[name],configurable:true,writable:true});
globalThis.window=window;globalThis.CSS??={escape:value=>String(value).replace(/["\\]/g,'\\$&')};
const {mountConversations,conversationPreview,shortTime}=await import('../dist/conversations-page.js');
const {mountOfficeActions}=await import('../dist/office-actions-ui.js');
after(()=>{window.close();setTimeout(()=>process.exit(process.exitCode||0),50);});

const NARROW='(max-width: 760px)',ROOMY='(min-width: 1280px)';
const settle=async()=>{for(let i=0;i<6;i++)await new Promise(resolve=>setTimeout(resolve,2));};
const profiles=[{id:'default',name:'Steve',role:'Direção'},{id:'ana',name:'Ana',role:'Vendas'}];
const conversation=(id,profile,text,at,more={})=>({id,kind:'chat',title:'Conversa '+id,profile_ids:[profile],status:'completed',created_at:at,updated_at:at,runs:[],
 messages:[{id:id+'-1',role:'user',text:'Pedido '+id,created_at:at},{id:id+'-2',role:'assistant',profile_id:profile,run_id:'r-'+id,text,created_at:at}],...more});
const DAY='2026-12-20T12:00:00Z';
async function open({narrow=false,roomy=false,route='',team=profiles,conversations,failOn='',readOnly=false,answer=null,extra={}}={}){
 media(NARROW).set(narrow);media(ROOMY).set(roomy);
 const rows=conversations||[conversation('c1','default','**Pronto**, veja a [lista](https://x.test)','2026-12-19T12:00:00Z'),conversation('c2','ana','Tudo certo',DAY)];
 const calls=[],routes=[],areas=[],retries=[],menu=document.querySelector('#menu'),page=document.querySelector('#page');
 const view=mountConversations(page,{listHost:menu,route,selectedProfile:'default',readOnly,userName:()=>'Bia',onRoute:(id,options={})=>routes.push([id,!!options.replace]),onOpenArea:(...args)=>areas.push(args),onRetryTeam:()=>retries.push(1),...extra,
  onAction:async(action,payload={})=>{
   calls.push([action,payload]);
   const special=await answer?.(action,payload);if(special)return special;
   if(failOn&&payload.conversation_id===failOn)throw Object.assign(new Error('Recurso não disponível.'),{status:404});
   if(action==='create'){const created=conversation('c9',payload.profile_ids?.[0]||'default','Feito',DAY,{title:'Nova'});rows.push(created);return {enabled:true,capabilities:{chat:true},conversation_id:'c9',conversation:created};}
   return {enabled:true,capabilities:{chat:!readOnly,meeting:!readOnly},conversations:rows};
  }});
 if(team)view.update({profiles:team});await settle();
 const all=selector=>[...document.querySelectorAll(selector)],one=selector=>document.querySelector(selector);
 return {view,calls,routes,areas,retries,rows,menu,page,all,one,close(){view.destroy();}};
}

test('on a computer the list lives in the menu and the latest conversation opens by itself',async()=>{
 const ui=await open({roomy:true});
 assert.deepEqual([...ui.menu.querySelectorAll('.cv-row strong')].map(row=>row.textContent),['Conversa c1','Conversa c2'],'under each agent, in the order of the team');
 assert.equal(ui.page.querySelector('.cv-list'),null);
 assert.equal(ui.one('#oa-title').textContent,'Conversa c2');assert.match(ui.one('.cv-heading p').textContent,/Ana · Vendas/);
 assert.equal(ui.menu.querySelector('[aria-current="page"]').dataset.conversation,'c2');
 assert.equal(ui.menu.querySelector('.cv-row small'),null,'a finished conversation is only its title');
 assert.equal(conversationPreview(ui.rows[0]),'Pronto, veja a lista','no formatting marks');
 ui.menu.querySelector('[data-conversation="c1"]').click();await settle();
 assert.equal(ui.one('#oa-title').textContent,'Conversa c1');assert.deepEqual(ui.routes.at(-1),['c1',false]);
 ui.close();assert.equal(ui.menu.textContent,'');assert.equal(ui.page.textContent,'');
});
test('a click in the list and the browser address reach the same conversation',async()=>{
 const ui=await open({route:'c1'});
 assert.equal(ui.one('#oa-title').textContent,'Conversa c1');
 ui.view.route('c2');await settle();assert.equal(ui.one('#oa-title').textContent,'Conversa c2');
 ui.view.route('new');await settle();assert.equal(ui.one('#oa-title').textContent,'Nova conversa');
 ui.close();
});
test('a conversation that cannot be opened is explained and never becomes the target of a message',async()=>{
 const ui=await open({route:'alheia',failOn:'alheia'});
 assert.match(ui.one('.oa-problem').textContent,/Não foi possível abrir esta conversa/);
 assert.deepEqual(ui.routes.at(-1),['new',true]);
 const field=ui.one('.oa-compose textarea');field.value='Olá';field.dispatchEvent(new window.Event('input',{bubbles:true}));
 ui.one('form.oa-compose').dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true}));await settle();
 const sent=ui.calls.find(([action])=>['create','message'].includes(action));
 assert.equal(sent[0],'create');assert.equal(sent[1].conversation_id??null,null);
 ui.close();
});
test('a new conversation goes to the chosen agent and takes its own address',async()=>{
 const ui=await open();
 ui.one('.cv-new').click();await settle();assert.match(ui.one('.cv-hello').textContent,/Oi, eu sou Ana/,'continues with the agent of the open conversation');
 ui.one('[data-agent-new="default"]').click();await settle();
 assert.match(ui.one('.cv-hello').textContent,/Oi, eu sou Steve/);
 assert.match(ui.one('.oa-shared-notice').textContent,/vale para toda a equipe/);
 const before=ui.calls.length;ui.one('[data-suggest]').click();await settle();
 assert.equal(ui.calls.length,before,'a suggestion only fills the field');assert.ok(ui.one('.oa-compose textarea').value);
 ui.one('form.oa-compose').dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true}));await settle();
 assert.deepEqual(ui.calls.find(([action])=>action==='create')[1].profile_ids,['default']);
 assert.deepEqual(ui.routes.at(-1),['c9',true]);
 ui.close();
});
const shown=(ui,agent)=>ui.all(`[data-cv-group="${agent}"] .cv-row`).filter(row=>!row.hidden).map(row=>row.dataset.conversation);
const many=(agent,count,more={})=>Array.from({length:count},(_,i)=>conversation(agent+i,agent,'Oi',`2026-12-${String(20-i).padStart(2,'0')}T12:00:00Z`,more));
test('each agent folds its conversations, the open one stays and the choice is kept',async()=>{
 localStorage.removeItem('doers-conversation-folded');
 const conversations=[...many('default',2),...many('ana',2)],ui=await open({route:'default1',conversations});
 const toggle=agent=>ui.one(`[data-cv-fold="${agent}"]`);
 assert.equal(toggle('ana').getAttribute('aria-expanded'),'true');toggle('ana').focus();toggle('ana').click();toggle('default').click();
 assert.equal(toggle('ana').getAttribute('aria-expanded'),'false');assert.deepEqual(shown(ui,'ana'),[]);
 assert.deepEqual(shown(ui,'default'),['default1'],'the open conversation is still in sight');
 ui.view.update({profiles});await settle();assert.deepEqual(shown(ui,'ana'),[],'a repaint keeps it folded');
 ui.close();
 const again=await open({route:'default1',conversations});assert.deepEqual(shown(again,'ana'),[]);
 again.one('[data-cv-fold="ana"]').click();assert.deepEqual(shown(again,'ana'),['ana0','ana1']);
 again.one('[data-cv-fold="default"]').click();assert.equal(localStorage.getItem('doers-conversation-folded'),'[]');again.close();
});
test('a decision hidden by a folded agent shows beside its name',async()=>{
 localStorage.removeItem('doers-conversation-folded');
 const wait={status:'waiting_for_approval',runs:[{id:'r',status:'waiting_for_approval',approval:{request_id:'q'}}]};
 const ui=await open({route:'c1',conversations:[conversation('c1','default','Oi',DAY),conversation('c2','ana','Oi',DAY,wait)]});
 const dot=()=>ui.one('[data-cv-group="ana"] .cv-agent-top .cv-dot');
 assert.match(ui.one('[data-conversation="c2"] small').textContent,/Precisa da sua decisão/);assert.equal(dot().hidden,true);
 ui.one('[data-cv-fold="ana"]').click();assert.equal(dot().hidden,false);ui.one('[data-cv-fold="ana"]').click();ui.close();
});
test('a long history shows a few and a search looks inside everything',async()=>{
 localStorage.setItem('doers-conversation-folded','["ana"]');
 const ui=await open({route:'default0',conversations:[...many('default',8),...many('ana',1,{title:'Orçamento'})]});
 const rest=()=>ui.one('[data-cv-rest="default"]');
 assert.equal(shown(ui,'default').length,5);assert.equal(rest().textContent,'Ver mais 3');
 rest().click();assert.equal(shown(ui,'default').length,8);assert.equal(rest().textContent,'Ver menos');rest().click();assert.equal(shown(ui,'default').length,5);
 const field=ui.one('[name="history-search"]'),look=text=>{field.value=text;field.dispatchEvent(new window.Event('input',{bubbles:true}));};
 look('orca');assert.deepEqual(shown(ui,'ana'),['ana0'],'also inside a folded agent');assert.equal(ui.one('[data-cv-group="default"]').hidden,true);
 look('default7');assert.deepEqual(shown(ui,'default'),['default7'],'also past the first ones');
 look('zzz');assert.equal(ui.one('[data-no-match]').hidden,false);
 look('');assert.deepEqual(shown(ui,'ana'),[]);assert.equal(shown(ui,'default').length,5);assert.equal(ui.one('[data-cv-fold="ana"]').disabled,false);
 localStorage.removeItem('doers-conversation-folded');ui.close();
});
test('older conversations that were asked for appear, and the focus stays on the chosen agent',async()=>{
 const all=many('default',8),answer=(action,payload)=>action==='list'?{enabled:true,capabilities:{chat:true},conversations:payload.cursor?all.slice(6):all.slice(0,6),has_more:!payload.cursor,next_cursor:payload.cursor?null:'mais'}:{enabled:true,capabilities:{chat:true},conversations:all.filter(item=>item.id===payload.conversation_id)};
 const ui=await open({route:'default0',conversations:all,answer});
 assert.equal(shown(ui,'default').length,5);ui.one('[data-oa="more-history"]').click();await settle();
 assert.equal(shown(ui,'default').length,8);assert.equal(ui.one('[data-cv-rest="default"]').textContent,'Ver menos');
 ui.one('.cv-new').click();await settle();const chip=ui.one('.cv-who [data-agent-new="ana"]');chip.focus();chip.click();await settle();
 assert.equal(document.activeElement,ui.one('.cv-who [data-agent-new="ana"]'));ui.close();
});
test('every agent starts a new conversation from the list, and one that left keeps its history',async()=>{
 const ui=await open({narrow:true,conversations:[conversation('c1','default','Oi',DAY),conversation('c3','antigo','Oi',DAY)]});
 assert.equal(ui.one('[data-cv-group="ana"] [data-cv-fold]'),null,'nothing to fold yet');
 assert.deepEqual(shown(ui,'antigo'),['c3']);assert.equal(ui.one('[data-cv-group="antigo"] [data-agent-new]'),null);
 ui.one('[data-cv-group="ana"] [data-agent-new]').click();await settle();
 assert.match(ui.one('.cv-hello').textContent,/Oi, eu sou Ana/);assert.equal(document.activeElement,ui.one('.oa-compose textarea'));
 assert.deepEqual(ui.routes.at(-1),['new',false]);assert.equal(ui.one('.oa-hub').classList.contains('is-sidebar-collapsed'),true);ui.close();
 const alone=await open({team:[profiles[0]],conversations:[conversation('c1','default','Oi',DAY)]});
 alone.one('.cv-new').click();await settle();assert.equal(alone.one('.cv-who'),null);alone.close();
});
test('on a phone the list comes first, a conversation covers it and back returns',async()=>{
 const ui=await open({narrow:true});
 assert.equal(ui.menu.textContent,'');assert.ok(ui.page.querySelector('.cv-list'));
 const covered=()=>ui.one('.oa-hub').classList.contains('is-sidebar-collapsed');
 assert.equal(covered(),false);assert.deepEqual(ui.routes,[],'nothing opens by itself');
 ui.one('[data-conversation="c1"]').click();await settle();assert.equal(covered(),true);assert.deepEqual(ui.routes.at(-1),['c1',false]);
 ui.one('.cv-back').click();await settle();assert.equal(covered(),false);assert.deepEqual(ui.routes.at(-1),['',false]);
 ui.view.route('c2');await settle();assert.equal(covered(),true);ui.view.route('');await settle();assert.equal(covered(),false);
 media(NARROW).set(false);await settle();
 assert.ok(ui.menu.querySelector('.cv-list'),'turning into a wide window moves the list to the menu');assert.equal(ui.all('.cv-list').length,1);
 ui.close();
});
test('the side panel keeps the profile of the conversation in every link',async()=>{
 const ui=await open({roomy:true,route:'c2'});
 assert.equal(ui.one('.cv-about').hidden,false);
 ui.one('[data-cv-area="knowledge"]').click();assert.deepEqual(ui.areas,[['knowledge','ana']]);
 ui.one('.cv-header [data-cv="about"]').click();assert.equal(ui.one('.cv-about').hidden,true);
 ui.view.update({profiles});await settle();assert.equal(ui.one('.cv-about').hidden,true,'a new reading does not reopen it');
 ui.close();window.localStorage.clear();
});
test('a person who can only read sees the history and cannot write',async()=>{
 const ui=await open({readOnly:true,route:'c1'});
 assert.match(ui.one('.oa-messages').textContent,/Pedido c1/);assert.equal(ui.one('.oa-compose textarea').disabled,true);assert.equal(ui.one('.cv-new').disabled,true);
 ui.close();
});
test('names and messages are shown as text',async()=>{
 const evil='<img src=x onerror=alert(1)>';
 const ui=await open({roomy:true,team:[{...profiles[0],name:evil,role:evil},profiles[1]],conversations:[conversation('c1','default',evil,DAY,{title:evil}),conversation('c2','ana','x',DAY)],route:'c1'});
 assert.equal(document.querySelector('img[onerror]'),null);assert.equal(ui.one('#oa-title').textContent,evil);
 ui.one('.cv-new').click();await settle();assert.equal(document.querySelector('img[onerror]'),null);
 ui.close();
});
test('each row says what the person needs to know first',()=>{
 const base=conversation('c1','default','Oi',DAY);
 assert.equal(conversationPreview({...base,runs:[{approval:{id:'a'}}]},true),'Precisa da sua decisão');
 assert.equal(conversationPreview(base,true),'Trabalhando nisso…');
 assert.equal(conversationPreview({...base,status:'failed'},false),'Não terminou. Abra para ver');
 assert.equal(conversationPreview({...base,messages:base.messages.slice(0,1)},false),'Você: Pedido c1');
 assert.equal(conversationPreview({...base,kind:'meeting',result_unread:true},false),'Resultado pronto para você revisar');
 const now=new Date(2026,11,26,15,0);
 assert.equal(shortTime(new Date(2026,11,26,9,5),now),'09:05');assert.equal(shortTime(new Date(2026,11,25,23,0),now),'ontem');
 assert.equal(shortTime(new Date(2026,11,22,9,0),now),'ter');assert.equal(shortTime(new Date(2026,10,2,9,0),now),'02/11');
 assert.equal(shortTime(new Date(2025,10,2,9,0),now),'02/11/25');assert.equal(shortTime('x',now),'');
});

const write=(ui,text)=>{const field=ui.one('.oa-compose textarea');field.value=text;field.dispatchEvent(new window.Event('input',{bubbles:true}));};
const send=ui=>ui.one('form.oa-compose').dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true}));
test('a first read that fails is tried again, by itself and by hand',async context=>{
 context.mock.timers.enable({apis:['setTimeout']});
 const settleNow=async()=>{for(let i=0;i<30;i++)await Promise.resolve();};
 let down=true;const menu=document.querySelector('#menu'),calls=[];
 const view=mountConversations(document.querySelector('#page'),{listHost:menu,onAction:async action=>{calls.push(action);if(down)throw new Error('Sem conexão');return {enabled:true,capabilities:{chat:true},conversations:[conversation('c1','default','Oi',DAY)]};}});
 view.update({profiles});await settleNow();
 assert.match(menu.textContent,/Vamos tentar de novo/);assert.equal(document.querySelector('.oa-unavailable'),null,'one message for one failure');assert.equal(calls.length,1);
 context.mock.timers.tick(15000);await settleNow();assert.equal(calls.length,2,'by itself');
 menu.querySelector('.cv-empty [data-oa="reload"]').click();await settleNow();assert.equal(calls.length,3,'by hand');
 down=false;context.mock.timers.tick(15000);await settleNow();
 assert.equal(menu.querySelectorAll('.cv-row').length,1);assert.equal(document.querySelector('.oa-compose textarea').disabled,false);
 view.destroy();const total=calls.length;context.mock.timers.tick(60000);await settleNow();assert.equal(calls.length,total,'nothing runs after leaving');
});
test('an update keeps the keyboard and the scroll in the side panel',async()=>{
 const ui=await open();ui.one('.cv-header [data-cv="about"]').click();
 const link=ui.one('[data-cv-area="knowledge"]'),panel=ui.one('.cv-about');link.focus();
 ui.view.update({profiles});await settle();
 assert.equal(ui.one('.cv-about'),panel,'the time alone never replaces the panel');assert.equal(document.activeElement,link);
 panel.scrollTop=40;ui.view.update({profiles:profiles.map(person=>({...person,role:'Outro cargo'}))});await settle();
 assert.notEqual(ui.one('.cv-about'),panel);assert.equal(ui.one('.cv-about').scrollTop,40);
 assert.equal(document.activeElement,ui.one('[data-cv-area="knowledge"]'));
 document.activeElement.dispatchEvent(new window.KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
 assert.equal(ui.one('.cv-about').hidden,true);ui.close();
});
test('going back during a send is followed after it, and a failure stays with the message',async()=>{
 let release;const wait=()=>new Promise((resolve,reject)=>{release={resolve,reject};});
 const ui=await open({route:'c1',answer:async action=>{if(action==='message'){await wait();return {enabled:true,capabilities:{chat:true},conversations:ui.rows};}}});
 write(ui,'Para a c1');send(ui);await settle();
 ui.view.route('c2');assert.equal(ui.one('#oa-title').textContent,'Conversa c1','nothing moves while it is sent');
 release.resolve();await settle();
 assert.equal(ui.one('#oa-title').textContent,'Conversa c2');assert.equal(ui.one('.oa-compose textarea').value,'');
 ui.view.route('c1');await settle();assert.equal(ui.one('.oa-compose textarea').value,'','the sent text does not come back');
 write(ui,'De novo para a c1');send(ui);await settle();ui.view.route('c2');release.reject(new Error('Sem conexão'));await settle();
 assert.equal(ui.one('#oa-title').textContent,'Conversa c1');assert.deepEqual(ui.routes.at(-1),['c1',true]);
 assert.equal(ui.one('.oa-compose textarea').value,'De novo para a c1');
 assert.ok(ui.calls.filter(([action])=>action==='message').every(([,payload])=>payload.conversation_id==='c1'));
 ui.close();
});
test('a person who leaves while a new conversation is created finds the address they chose',async()=>{
 let release;const ui=await open({answer:async action=>{if(action==='create')await new Promise(resolve=>{release=resolve;});}});
 ui.one('.cv-new').click();await settle();write(ui,'Começar');send(ui);await settle();
 const before=ui.routes.length;ui.view.route('c1');release();await settle();
 assert.equal(ui.one('#oa-title').textContent,'Conversa c1');assert.equal(ui.routes.length,before);ui.close();
});
test('a draft of a new conversation waits for the person, and leaves once sent',async()=>{
 const ui=await open({route:'c1'});
 ui.one('.cv-new').click();await settle();write(ui,'Rascunho novo');
 ui.menu.querySelector('[data-conversation="c1"]').click();await settle();assert.equal(ui.one('.oa-compose textarea').value,'');
 ui.one('.cv-new').click();await settle();assert.equal(ui.one('.oa-compose textarea').value,'Rascunho novo');
 send(ui);await settle();ui.one('.cv-new').click();await settle();assert.equal(ui.one('.oa-compose textarea').value,'');ui.close();
});
test('a team that does not load is explained and can be tried again',async()=>{
 const ui=await open({team:null,conversations:[]});
 assert.match(ui.one('.cv-hello').textContent,/Abrindo sua equipe/);
 ui.view.update(null,{error:'Falha'});assert.match(ui.one('.cv-notices').textContent,/Não deu para carregar sua equipe/);
 ui.view.update(null,{loading:true,error:''});assert.ok(ui.one('[data-team-problem]'),'does not blink on each try');
 ui.one('[data-retry-team]').click();assert.equal(ui.retries.length,1);
 ui.view.update({profiles});await settle();
 assert.equal(ui.one('[data-team-problem]'),null);assert.match(ui.one('.cv-hello').textContent,/Oi, eu sou Steve/);
 ui.view.update(null,{error:'Falha'});assert.equal(ui.one('[data-team-problem]'),null,'a known team keeps working');ui.close();
 const empty=await open({team:[],conversations:[]});assert.match(empty.one('.cv-hello').textContent,/Nenhum agente por aqui ainda/);empty.close();
});
test('turning the phone keeps the open conversation in front',async()=>{
 const ui=await open({route:'c1'}),covered=()=>ui.one('.oa-hub').classList.contains('is-sidebar-collapsed');
 media(NARROW).set(true);await settle();assert.equal(ui.one('#oa-title').textContent,'Conversa c1');assert.equal(covered(),true);
 ui.close();
 
});
test('a draft goes back to the agent it was written for',async()=>{
 const ui=await open({route:'c1'});
 ui.one('.cv-new').click();await settle();assert.match(ui.one('.cv-heading p').textContent,/Steve/);write(ui,'Só para o Steve');
 ui.menu.querySelector('[data-conversation="c2"]').click();await settle();ui.one('.cv-new').click();await settle();
 assert.match(ui.one('.cv-heading p').textContent,/Steve/);assert.equal(ui.one('.oa-compose textarea').value,'Só para o Steve');
 send(ui);await settle();assert.deepEqual(ui.calls.find(([action])=>action==='create')[1].profile_ids,['default']);ui.close();
});
test('nothing can be written until the conversation in the address arrives',async()=>{
 let arrive;const old=conversation('velha','ana','Antiga','2026-10-01T12:00:00Z');
 const ui=await open({route:'c1',answer:async(action,payload)=>{if(action==='get'&&payload.conversation_id==='velha'){await new Promise((resolve,reject)=>{arrive={resolve,reject};});return {enabled:true,capabilities:{chat:true},conversation:old};}}});
 ui.view.route('velha');await settle();
 assert.equal(ui.one('#oa-title').textContent,'Abrindo a conversa…');assert.equal(ui.one('.oa-compose textarea').disabled,true);
 assert.doesNotMatch(ui.one('.cv-about').textContent,/Sobre Steve/);send(ui);await settle();
 assert.equal(ui.calls.some(([action])=>['create','message'].includes(action)),false);
 arrive.resolve();await settle();assert.equal(ui.one('#oa-title').textContent,'Conversa velha');assert.equal(ui.one('.oa-compose textarea').disabled,false);
 write(ui,'Resposta');send(ui);await settle();assert.equal(ui.calls.find(([action])=>action==='message')[1].conversation_id,'velha');ui.close();
});
const MEETING={kind:'meeting',title:'Ata',round_id:'r1',meeting_state:'awaiting_review',result_unread:true,result:{id:'res1',text:'# Ata\n\nDecidimos lançar.',created_at:DAY,reviewed_at:null}};
// As the server does: only the kind asked for, and how many there are of each.
const withMeetings=(meetings,chats=[conversation('c1','default','Oi',DAY)])=>async(action,payload)=>{
 const all=[...chats,...meetings],wanted=payload.kind==='meeting'?meetings:chats;
 return {enabled:true,capabilities:{chat:true,meetings:true,review:true,close:true},total_counts:{chat:chats.length,meeting:meetings.length},conversations:action==='list'?wanted:all.filter(item=>item.id===payload.conversation_id)};
};
test('no meeting can be started, and a company that never held one does not see the subject',async()=>{
 const ui=await open({route:'c1',answer:withMeetings([])});
 assert.equal(ui.one('[data-kind],[role="tab"]'),null);assert.equal(ui.one('.cv-past'),null);
 assert.doesNotMatch(ui.menu.textContent+ui.page.textContent,/reuni/i);assert.equal(ui.calls.some(([,payload])=>payload.kind==='meeting'),false,'nothing else is asked');
 ui.close();
});
test('old meetings wait folded at the end of the list and open only for reading',async()=>{
 localStorage.removeItem('doers-conversation-folded');
 const meeting=conversation('m1','default','Oi','2026-12-10T12:00:00Z',{...MEETING,profile_ids:['default','ana']});
 const ui=await open({route:'c1',answer:withMeetings([meeting])}),fold=()=>ui.one('[data-cv-fold="#reunioes"]'),line=()=>ui.menu.querySelector('[data-conversation="m1"]');
 assert.equal(fold().getAttribute('aria-expanded'),'false');assert.equal(line().hidden,true);assert.equal(fold().querySelector('.cv-dot').hidden,false,'a result that waits shows even folded');
 fold().click();assert.equal(line().hidden,false);write(ui,'Rascunho');line().click();await settle();
 assert.equal(ui.one('#oa-title').textContent,'Ata');assert.equal(ui.one('.oa-compose'),null);assert.match(ui.one('.oa-past-note').textContent,/só para leitura.*canal/);
 assert.equal(ui.one('[data-result-action="continue"]'),null);assert.ok(ui.one('[data-result-action="close"]'));
 assert.equal(ui.menu.querySelectorAll('.cv-agent .is-session[data-conversation]').length,1,'the conversations stay in the list');
 ui.menu.querySelector('[data-conversation="c1"]').click();await settle();assert.equal(ui.one('.oa-compose textarea').value,'Rascunho','what was not sent stays');
 assert.equal(line().hidden,false,'it stays as the person left it');ui.close();localStorage.removeItem('doers-conversation-folded');
});
test('a company with old meetings and no conversation still sees its agents',async()=>{
 const ui=await open({answer:withMeetings([conversation('m1','default','Oi',DAY,MEETING)],[])});
 assert.equal(ui.menu.querySelectorAll('[data-cv-group="default"],[data-cv-group="ana"]').length,2);assert.ok(ui.one('.cv-past'));assert.equal(ui.one('#oa-title').textContent,'Nova conversa','an old meeting never opens by itself');ui.close();
});
test('from an old meeting, a new conversation starts with an agent',async()=>{
 const ui=await open({route:'m1',answer:async(action,payload)=>action==='create'?null:withMeetings([conversation('m1','default','Oi',DAY,MEETING)])(action,payload)});
 assert.equal(ui.one('#oa-title').textContent,'Ata');ui.one('.cv-new').click();await settle();assert.equal(ui.one('#oa-title').textContent,'Nova conversa');
 write(ui,'Vamos continuar');send(ui);await settle();assert.equal(ui.calls.find(([action])=>action==='create')[1].kind,'chat');ui.close();
});
test('an old meeting never gets a composer, whichever reading brings it first',async()=>{
 const meeting=conversation('m1','default','Oi','2026-12-10T12:00:00Z',MEETING),serve=withMeetings([meeting]);let past,detail;
 const ui=await open({route:'c1',answer:async(action,payload)=>{
  if(payload.kind==='meeting')await new Promise(resolve=>{past=resolve;});
  if(action==='get'&&payload.conversation_id==='m1')await new Promise(resolve=>{detail=resolve;});
  return serve(action,payload);
 }});
 ui.view.route('m1');await settle();past();await settle();assert.equal(ui.one('.oa-compose:not([hidden]) textarea:not(:disabled)'),null);
 for(let i=0;i<4;i++){past();detail();await settle();}
 assert.equal(ui.one('#oa-title').textContent,'Ata');assert.equal(ui.one('.oa-compose'),null);assert.ok(ui.one('.oa-past-note'));
 assert.equal(ui.calls.some(([action])=>['message','create'].includes(action)),false);ui.close();
});
test('an old meeting that failed to open and came with the list is still only for reading',async()=>{
 const meeting=conversation('m1','default','Oi','2026-12-10T12:00:00Z',MEETING),serve=withMeetings([meeting]),sent=[],host=document.querySelector('#page');
 const ui=mountOfficeActions(host,{profiles,selectedProfile:'default',onAction:async(action,payload)=>{sent.push(action);if(action==='get'&&payload.conversation_id==='m1')throw Object.assign(new Error('falhou'),{status:503});return serve(action,payload);}});
 ui.show('chat',{conversationId:'m1',focus:false});await settle();
 assert.ok(host.querySelector('.oa-past-note'));assert.equal(host.querySelector('.oa-compose'),null);assert.equal(sent.includes('message'),false);ui.destroy();host.innerHTML='';
});
test('a meeting that changed elsewhere is read again, and only then',async()=>{
 const make=more=>conversation('m1','default','Oi','2026-12-10T12:00:00Z',{...MEETING,...more});let now=make({meeting_state:'awaiting_review',result_unread:false,result:null}),serve=withMeetings([now]);
 const extra=()=>({meeting_presence:[{id:'m1',status:now.status,meeting_state:now.meeting_state,round_id:'r1'}],unread_results:now.result_unread?[{id:'m1'}]:[]});
 const ui=await open({route:'c1',answer:async(action,payload)=>({...await serve(action,payload),...extra()})}),asked=()=>ui.calls.filter(([,payload])=>payload.kind==='meeting').length,again=async()=>{ui.one('[data-oa="reload"]').click();await settle();};
 assert.equal(asked(),1);await again();assert.equal(asked(),1,'nothing changed');assert.equal(ui.one('.cv-past .cv-dot').hidden,true);
 now=make({});serve=withMeetings([now]);await again();assert.equal(asked(),2);assert.equal(ui.one('.cv-past .cv-dot').hidden,false);
 ui.menu.querySelector('[data-oa="review-filter"]').click();await settle();assert.equal(ui.menu.querySelector('[data-conversation="m1"]').hidden,false);ui.close();
});
test('a change in an older page of meetings is seen, and a page that repeats does not ask forever',async()=>{
 const old=(id,more={})=>conversation(id,'default','Oi','2026-12-10T12:00:00Z',{...MEETING,meeting_state:'awaiting_review',result_unread:false,...more});let second=old('m2',{result_unread:true}),unread=[{id:'m2'}],stuck=false;
 const answer=async(action,payload)=>{const base={enabled:true,capabilities:{chat:true},total_counts:{chat:1,meeting:2},unread_results:unread,conversations:[conversation('c1','default','Oi',DAY)]};
  if(payload.kind!=='meeting')return base;
  return payload.cursor?{...base,has_more:stuck,next_cursor:stuck?'a':null,conversations:[second]}:{...base,has_more:true,next_cursor:'a',conversations:[old('m1')]};};
 const ui=await open({route:'c1',answer}),unseen=()=>ui.menu.querySelector('[data-conversation="m2"]').dataset.historyUnread,again=async()=>{ui.one('[data-oa="reload"]').click();await settle();};
 assert.equal(unseen(),'true');second=old('m2');unread=[];await again();assert.equal(unseen(),'false','reviewed on another device');ui.close();
 stuck=true;unread=[{id:'never'}];const other=await open({route:'c1',answer});assert.ok(other.calls.filter(([,payload])=>payload.kind==='meeting').length<5);other.close();
});
test('in the office, reading an old meeting keeps the whole text being written',async()=>{
 const meeting=conversation('m1','default','Oi','2026-12-10T12:00:00Z',MEETING),serve=withMeetings([meeting]),host=document.querySelector('#page');
 const ui=mountOfficeActions(host,{profiles,selectedProfile:'default',onAction:serve}),box=()=>host.querySelector('.oa-compose textarea'),put=text=>{box().value=text;box().dispatchEvent(new window.Event('input',{bubbles:true}));};
 ui.show('chat',{conversationId:'c1',focus:false});await settle();put('versão 1');ui.show('chat',{focus:false});await settle();put('versão 1 completa');
 host.querySelector('[data-conversation="m1"]').click();await settle();assert.equal(box(),null);
 ui.show('chat',{focus:false});await settle();if(!box()||box().value===''){host.querySelector('[data-conversation="c1"]').click();await settle();}
 assert.equal(box().value,'versão 1 completa');
 const fresh=()=>host.querySelector('[data-oa="new"]').click();
 fresh();await settle();assert.equal(box().value,'');put('ideia nova');host.querySelector('[data-conversation="m1"]').click();await settle();fresh();await settle();assert.equal(box().value,'ideia nova');
 ui.destroy();host.innerHTML='';
});
test('more old meetings are asked for inside their own section',async()=>{
 localStorage.removeItem('doers-conversation-folded');
 const old=(id,more={})=>conversation(id,'default','Oi','2026-12-10T12:00:00Z',{...MEETING,result_unread:false,meeting_state:'closed',...more});let unread=[];
 const answer=async(action,payload)=>{const base={enabled:true,capabilities:{chat:true},total_counts:{chat:1,meeting:3},unread_results:unread,conversations:[conversation('c1','default','Oi',DAY)]};
  if(payload.kind!=='meeting')return base;
  return payload.cursor==='b'?{...base,conversations:[old('m3')]}:payload.cursor==='a'?{...base,has_more:true,next_cursor:'b',conversations:[old('m2',{result_unread:!!unread.length})]}:{...base,has_more:true,next_cursor:'a',conversations:[old('m1')]};};
 const ui=await open({route:'c1',answer}),rows=()=>ui.menu.querySelectorAll('.cv-past [data-conversation]').length;
 assert.equal(ui.menu.querySelector('[data-oa="more-history"]'),null,'there are no older conversations');assert.equal(ui.one('[data-oa="more-past"]').hidden,true);
 ui.one('[data-cv-fold="#reunioes"]').click();assert.equal(ui.one('[data-oa="more-past"]').hidden,false);assert.equal(rows(),1);
 unread=[{id:'m2'}];ui.one('[data-oa="reload"]').click();await settle();assert.equal(rows(),2,'a result that waits is brought without asking');
 ui.one('[data-oa="more-past"]').click();await settle();assert.equal(rows(),3);assert.equal(ui.one('[data-oa="more-past"]'),null);ui.close();localStorage.removeItem('doers-conversation-folded');
});
test('the filter of results to review finds them inside the old meetings',async()=>{
 const ui=await open({route:'c1',answer:withMeetings([conversation('m1','default','Oi',DAY,MEETING)])});
 ui.menu.querySelector('[data-oa="review-filter"]').click();await settle();
 assert.equal(ui.menu.querySelector('[data-conversation="m1"]').hidden,false);assert.equal(ui.menu.querySelector('[data-conversation="c1"]').hidden,true);assert.equal(ui.one('#oa-title').textContent,'Conversa c1','the open conversation stays');ui.close();
});
test('going back to the list while a conversation is created leaves the address on the list',async()=>{
 let release;const ui=await open({narrow:true,route:'new',answer:async action=>{if(action==='create')await new Promise(resolve=>{release=resolve;});}});
 write(ui,'Começar');send(ui);await settle();ui.one('.cv-back').click();release();await settle();
 assert.equal(ui.one('.oa-hub').classList.contains('is-sidebar-collapsed'),false);assert.deepEqual(ui.routes.at(-1),['',false]);ui.close();
});
test('choosing an agent is not undone when the list finally loads',async()=>{
 let down=true;const ui=await open({answer:async action=>{if(down&&action==='list')throw new Error('Sem conexão');}});
 ui.one('[data-agent-new="default"]').click();await settle();down=false;ui.one('.cv-empty [data-oa="reload"]').click();await settle();
 assert.equal(ui.menu.querySelectorAll('.cv-row').length,2);assert.equal(ui.one('#oa-title').textContent,'Nova conversa');assert.match(ui.one('.cv-heading p').textContent,/Steve/);ui.close();
});
test('the address always names the conversation on the screen',async()=>{
 const ui=await open({roomy:true});assert.deepEqual(ui.routes,[['c2',true]],'the one that opened by itself');
 ui.menu.querySelector('[data-conversation="c1"]').click();await settle();ui.view.route('');
 assert.equal(ui.one('#oa-title').textContent,'Conversa c1');assert.deepEqual(ui.routes.at(-1),['c1',true]);ui.close();
 const phone=await open({narrow:true});assert.deepEqual(phone.routes,[],'the phone starts on the list');phone.close();
});
test('on a phone, going back closes the side panel with its conversation',async()=>{
 const ui=await open({narrow:true,route:'c1'});ui.one('.cv-header [data-cv="about"]').click();assert.equal(ui.one('.cv-about').hidden,false);
 ui.view.route('');assert.equal(ui.one('.cv-about').hidden,true);ui.close();
});
test('a link that does not open gives back what was being written',async()=>{
 const ui=await open({route:'c1',failOn:'sumiu'});ui.one('.cv-new').click();await settle();ui.one('[data-agent-new="ana"]').click();await settle();write(ui,'Para a Ana');
 ui.view.route('sumiu');await settle();assert.match(ui.one('.oa-problem').textContent,/Não foi possível abrir/);
 assert.equal(ui.one('.oa-compose textarea').value,'Para a Ana');assert.match(ui.one('.cv-heading p').textContent,/Ana/);
 ui.one('.cv-new').click();await settle();assert.equal(ui.one('.oa-compose textarea').value,'Para a Ana');ui.close();
});
test('the last agent chosen for a new conversation is the one that stays',async()=>{
 const ui=await open({route:'c1'}),fresh=async agent=>{ui.one('.cv-new').click();await settle();ui.one(`[data-agent-new="${agent}"]`).click();await settle();};
 await fresh('ana');write(ui,'Texto');ui.view.route('c1');await settle();await fresh('default');
 ui.view.route('c1');await settle();ui.one('.cv-new').click();await settle();
 assert.match(ui.one('.cv-heading p').textContent,/Steve/);assert.equal(ui.one('.oa-compose textarea').value,'Texto');ui.close();
});
test('a role that already ends with a period is not followed by another',async()=>{
 const ui=await open({team:[{...profiles[0],role:'Cuida do marketing.'},...profiles.slice(1)]});ui.one('.cv-new').click();await settle();ui.one('[data-agent-new="'+(profiles[0].profile_id||profiles[0].id)+'"]').click();await settle();
 assert.match(ui.one('.cv-hello p').textContent,/^Cuida do marketing\. Peça/);ui.close();
});
test('the list can be put away to leave only the conversation, and the choice is kept',async()=>{
 localStorage.removeItem('doers-conversation-list');
 const ui=await open({route:'c1'}),away=()=>ui.one('.oa-hub').classList.contains('is-list-away');
 write(ui,'Rascunho');ui.one('[data-cv="list-hide"]').click();
 assert.equal(away(),true);assert.equal(ui.menu.hidden,true);assert.equal(document.activeElement.dataset.cv,'list-show');
 ui.view.update({profiles});await settle();assert.equal(away(),true,'a repaint keeps it away');
 assert.equal(ui.one('#oa-title').textContent,'Conversa c1');assert.equal(ui.one('.oa-compose textarea').value,'Rascunho');
 ui.close();assert.equal(ui.menu.hidden,false,'other pages get the menu back');
 const again=await open({route:'c1'});assert.equal(again.menu.hidden,true);
 again.one('[data-cv="list-show"]').click();assert.equal(again.menu.hidden,false);assert.equal(document.activeElement.dataset.cv,'list-hide');
 assert.equal(localStorage.getItem('doers-conversation-list'),'open');again.close();
});
test('with the list away, a decision waiting in another conversation still shows',async()=>{
 const wait={status:'waiting_for_approval',runs:[{id:'r',status:'waiting_for_approval',approval:{request_id:'q'}}]};
 const ui=await open({route:'c1',conversations:[conversation('c1','default','Oi',DAY),conversation('c2','ana','Oi',DAY,wait)]});
 assert.match(ui.one('[data-cv="list-show"]').getAttribute('aria-label'),/precisa da sua decisão/);assert.ok(ui.one('[data-cv="list-show"] .cv-dot'));
 ui.view.route('c2');await settle();assert.equal(ui.one('[data-cv="list-show"] .cv-dot'),null,'the open one already says it');ui.close();
});
test('only bringing the list back moves it, and a meeting that waits is announced too',async()=>{
 localStorage.removeItem('doers-conversation-list');
 const meeting=conversation('m1','default','Oi',DAY,{kind:'meeting'}),chats=[conversation('c1','default','Oi',DAY),conversation('c2','ana','Oi',DAY)];
 // As the server does: only the kind asked for, plus the meetings that are still open.
 const answer=(action,payload)=>({enabled:true,capabilities:{chat:true,meeting:true},conversations:payload.kind==='meeting'?[meeting]:action==='get'?chats.filter(item=>item.id===payload.conversation_id):chats,meeting_presence:[{id:'m1',title:'Reunião',profile_ids:['default'],status:'waiting_for_approval'}]});
 const ui=await open({route:'c1',conversations:chats,answer});
 const moves=()=>!!ui.one('.cv-list.is-returning');
 assert.equal(moves(),false);assert.ok(ui.one('[data-cv="list-show"] .cv-dot'));
 ui.one('[data-cv="list-hide"]').click();ui.one('[data-cv="list-show"]').click();assert.equal(moves(),true);
 ui.view.route('c2');await settle();assert.equal(moves(),false,'another conversation does not replay it');ui.close();
});
const CATALOG={connection:{model:'m-padrao'},effort:'high',models:[{id:'m-forte',name:'Forte 2'},{id:'m-padrao',name:'Padrão 1'}]};
const picker=ui=>{
 const open=()=>ui.one('.oa-compose [data-pick="open"]'),items=panel=>ui.all(`.oa-pick-panel.${panel} [role="menuitemradio"]`);
 const key=name=>document.activeElement.dispatchEvent(new window.KeyboardEvent('keydown',{key:name,bubbles:true,cancelable:true}));
 return {open,items,key,shown:()=>[ui.one('.oa-model-pick>span').textContent,ui.one('.oa-model-pick>em')?.textContent||''],send:async()=>{ui.one('form.oa-compose').dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true}));await settle();}};
};
test('model and effort are chosen where the person writes, for this conversation only',async()=>{
 const ui=await open({route:'c1',extra:{onModels:async()=>CATALOG}}),at=picker(ui);
 assert.deepEqual(at.shown(),['Padrão 1','Alto'],'it says what answers now, by the agent itself');assert.equal(ui.one('.oa-pick-menu'),null);
 const field=ui.one('.oa-compose textarea');field.value='Compare os planos';field.dispatchEvent(new window.Event('input',{bubbles:true}));
 at.open().focus();at.open().click();await settle();
 assert.deepEqual(at.items('is-models').map(item=>[item.textContent,item.getAttribute('aria-checked')]),[['Padrão 1Padrão','true'],['Forte 2','false']]);
 assert.equal(document.activeElement,at.items('is-models')[0]);at.items('is-models')[1].click();await settle();
 assert.deepEqual(at.shown(),['Forte 2','Alto']);assert.equal(ui.one('.oa-pick-menu'),null,'choosing closes it');assert.equal(document.activeElement,at.open());
 at.open().click();ui.one('[data-pick="effort-open"]').click();await settle();
 assert.deepEqual(at.items('is-levels').map(item=>item.textContent),['Baixo','Médio','AltoPadrão','Extra','MáximoGasta bem mais']);
 assert.equal(document.activeElement.textContent,'AltoPadrão');at.items('is-levels')[4].click();await settle();
 assert.deepEqual(at.shown(),['Forte 2','Máximo']);assert.equal(ui.one('.oa-compose textarea').value,'Compare os planos');
 await at.send();const sent=ui.calls.find(([action])=>action==='message')[1];assert.equal(sent.model,'m-forte');assert.equal(sent.effort,'max');ui.close();
});
test('going back to the usual after an answer that was lost is said, since the choice may have been kept',async()=>{
 let lost=true;const ui=await open({route:'c1',extra:{onModels:async()=>CATALOG},answer:async action=>{if(action==='message'&&lost)throw new Error('Sem conexão');}}),at=picker(ui);
 const write=text=>{const field=ui.one('.oa-compose textarea');field.value=text;field.dispatchEvent(new window.Event('input',{bubbles:true}));},sent=()=>ui.calls.filter(([action])=>action==='message').at(-1)[1];
 at.open().click();at.items('is-models')[1].click();at.open().click();ui.one('[data-pick="effort-open"]').click();at.items('is-levels')[4].click();write('Um');await at.send();assert.equal(sent().effort,'max');
 at.open().click();at.items('is-models')[0].click();at.open().click();ui.one('[data-pick="effort-open"]').click();at.items('is-levels')[2].click();lost=false;write('Um');await at.send();
 assert.equal(sent().effort,null);assert.equal(sent().model,null);ui.close();
});
test('the open lists follow the window: side by side, or one in place of the other',async()=>{
 const ui=await open({route:'c1',extra:{onModels:async()=>CATALOG}}),at=picker(ui);let room=900;
 Object.defineProperty(window.HTMLElement.prototype,'clientWidth',{configurable:true,get(){return room;}});
 at.open().click();ui.one('[data-pick="effort-open"]').click();assert.equal(at.items('is-models').length,2);
 room=500;window.dispatchEvent(new window.Event('resize'));assert.equal(at.items('is-models').length,0);assert.equal(at.items('is-levels').length,5);
 room=900;window.dispatchEvent(new window.Event('resize'));assert.equal(at.items('is-models').length,2);
 delete window.HTMLElement.prototype.clientWidth;ui.close();
});
test('without a choice nothing is sent, and the usual level goes back to following the agent',async()=>{
 const saved={...conversation('c1','default','Oi',DAY),effort_override:'low'},ui=await open({route:'c1',conversations:[saved],extra:{onModels:async()=>CATALOG}}),at=picker(ui);
 const write=text=>{const field=ui.one('.oa-compose textarea');field.value=text;field.dispatchEvent(new window.Event('input',{bubbles:true}));},sent=()=>ui.calls.filter(([action])=>action==='message').at(-1)[1];
 assert.deepEqual(at.shown(),['Padrão 1','Baixo'],'the level kept in the conversation');write('Um');await at.send();assert.equal('effort' in sent(),false);assert.equal('model' in sent(),false);
 at.open().click();ui.one('[data-pick="effort-open"]').click();at.items('is-levels')[2].click();write('Dois');await at.send();assert.equal(sent().effort,null);ui.close();
 const fresh=await open({route:'c1',extra:{onModels:async()=>CATALOG}}),now=picker(fresh);
 for(const at of [4,2]){now.open().click();fresh.one('[data-pick="effort-open"]').click();now.items('is-levels')[at].click();}
 const field=fresh.one('.oa-compose textarea');field.value='Três';field.dispatchEvent(new window.Event('input',{bubbles:true}));await now.send();
 assert.equal('effort' in fresh.calls.filter(([action])=>action==='message').at(-1)[1],false,'nothing to undo, nothing to send');fresh.close();
});
test('what was chosen before the first message goes with it into the new conversation',async()=>{
 const rows=[conversation('c1','default','Oi',DAY)],answer=action=>{if(action==='create')rows.unshift(conversation('n1','default','Novo',DAY));return {enabled:true,capabilities:{chat:true},conversations:rows,...(action==='create'?{conversation_id:'n1'}:{})};};
 const ui=await open({route:'new',answer,extra:{onModels:async()=>CATALOG}}),at=picker(ui);
 at.open().click();ui.one('[data-pick="effort-open"]').click();at.items('is-levels')[0].click();
 const field=ui.one('.oa-compose textarea');field.value='Novo';field.dispatchEvent(new window.Event('input',{bubbles:true}));await at.send();
 assert.equal(ui.calls.find(([action])=>action==='create')[1].effort,'low');assert.equal(at.shown()[1],'Baixo');ui.close();
});
test('the menu answers to the keyboard and closes when the person goes elsewhere',async()=>{
 const ui=await open({route:'c1',extra:{onModels:async()=>CATALOG}}),at=picker(ui);
 at.open().click();at.key('ArrowDown');assert.equal(document.activeElement.textContent,'Forte 2');at.key('ArrowDown');assert.equal(document.activeElement.dataset.pick,'effort-open');
 at.key('ArrowRight');assert.equal(document.activeElement.textContent,'AltoPadrão');at.key('Escape');assert.equal(document.activeElement.dataset.pick,'effort-open');assert.equal(at.items('is-levels').length,0);
 at.key('Escape');assert.equal(ui.one('.oa-pick-menu'),null);assert.equal(document.activeElement,at.open());
 at.open().click();ui.one('.oa-messages').dispatchEvent(new window.Event('pointerdown',{bubbles:true}));assert.equal(ui.one('.oa-pick-menu'),null);
 at.open().click();ui.view.route('c2');await settle();assert.equal(ui.one('.oa-pick-menu'),null,'it belongs to the conversation it was opened in');
 ui.view.route('c1');await settle();assert.equal(ui.one('.oa-pick-menu'),null,'and does not come back by itself');
 Object.defineProperty(ui.one('.oa-main'),'clientWidth',{value:560});at.open().click();ui.one('[data-pick="effort-open"]').click();
 assert.equal(at.items('is-models').length,0,'without room for two lists, one takes the place of the other');ui.one('[data-pick="back"]').click();assert.equal(at.items('is-models').length,2);ui.close();
});
test('a click on the text does not draw a frame around the reading area; arriving by keyboard does',async()=>{
 const ui=await open({route:'c1'}),area=ui.one('.oa-thread-content');
 ui.one('.oa-messages').dispatchEvent(new window.Event('pointerdown',{bubbles:true}));area.focus();assert.equal('pointed' in area.dataset,true);
 ui.one('.oa-compose textarea').focus();area.focus();assert.equal('pointed' in area.dataset,false);ui.close();
});
test('a new reading keeps the open menu where it was',async()=>{
 let give;const ui=await open({route:'c1',extra:{onModels:()=>new Promise(resolve=>{give=resolve;})}}),at=picker(ui);
 at.open().click();assert.match(ui.one('.oa-pick-panel [role="status"]').textContent,/Carregando/);ui.one('[data-pick="effort-open"]').focus();
 give(CATALOG);await settle();assert.equal(at.items('is-models').length,2);assert.equal(document.activeElement.dataset.pick,'effort-open');
 const kept=ui.one('.oa-pick-menu');ui.one('[data-oa="reload"]').click();await settle();assert.equal(ui.one('.oa-pick-menu'),kept);ui.close();
});
test('without other models the conversation goes on, and the effort can still be chosen',async()=>{
 let asked=0,down=true;const ui=await open({route:'c1',extra:{onModels:async()=>{asked++;if(down)throw new Error('fora');return CATALOG;}}}),at=picker(ui);
 assert.deepEqual(at.shown(),['Modelo padrão','']);at.open().click();assert.match(ui.one('.oa-pick-panel').textContent,/A conversa segue normal/);
 ui.one('[data-pick="effort-open"]').click();assert.equal(at.items('is-levels')[0].textContent,'Padrão do agente');at.items('is-levels')[1].click();await settle();assert.equal(at.shown()[1],'Baixo');
 // A failure is not for the rest of the day: a later reading asks again, and not at every reading.
 const again=async()=>{ui.one('[data-oa="reload"]').click();await settle();},{now}=Date,first=asked;down=false;await again();assert.equal(asked,first);
 try{Date.now=()=>now()+31000;await again();}finally{Date.now=now;}
 assert.equal(asked,first+1);assert.deepEqual(at.shown(),['Padrão 1','Baixo']);ui.close();
});
test('leaving while the models load does not lose them on the way back',async()=>{
 const gives=[],slow=(action,payload)=>payload.conversation_id==='x'?new Promise(()=>{}):null;
 const ui=await open({route:'c1',answer:slow,extra:{onModels:()=>new Promise(resolve=>gives.push(resolve))}});
 ui.view.route('x');await settle();gives.forEach(give=>give(CATALOG));await settle();ui.view.route('c1');await settle();gives.forEach(give=>give(CATALOG));await settle();
 assert.deepEqual(picker(ui).shown(),['Padrão 1','Alto']);ui.close();
});
test('in the office, a text goes back only with the agent it was written for',async()=>{
 const host=document.querySelector('#page'),calls=[],rows=[conversation('c1','default','Oi',DAY)];
 const mount=()=>mountOfficeActions(host,{profiles,selectedProfile:'default',onAction:async(action,payload={})=>{calls.push([action,payload]);return {enabled:true,capabilities:{chat:true},conversations:rows};}});
 const box=()=>host.querySelector('.oa-compose textarea'),put=text=>{box().value=text;box().dispatchEvent(new window.Event('input',{bubbles:true}));},fresh=async()=>{host.querySelector('[data-oa="new"]').click();await settle();};
 const write=async ui=>{ui.show('chat',{focus:false});await settle();await fresh();host.querySelector('[data-agent-new="ana"]').click();await settle();put('Para a Ana');host.querySelector('[data-conversation="c1"]').click();await settle();};
 let ui=mount();await write(ui);await fresh();assert.equal(box().value,'Para a Ana');
 host.querySelector('form').dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true}));await settle();
 assert.deepEqual(calls.find(([action])=>action==='create')[1].profile_ids,['ana']);ui.destroy();host.innerHTML='';
 ui=mountOfficeActions(host,{profiles,selectedProfile:'ana',onAction:async()=>({enabled:true,capabilities:{chat:true},conversations:rows})});
 ui.show('chat',{focus:false});await settle();await fresh();put('Para a Ana');host.querySelector('[data-conversation="c1"]').click();await settle();ui.update({profiles,selectedProfile:'default'});await fresh();
 assert.equal(box().value,'','it is not handed to the agent picked meanwhile');ui.destroy();host.innerHTML='';
});

/** A page whose running answer is fed by hand. */
async function live({row={},...options}={}){
 const feeds=[],run={id:'r1',profile_id:'default',status:'running',work:{seconds:5,steps:0},activity:[]};
 const busy={...conversation('v','default','',DAY),status:'running',runs:[run],messages:[{id:'v1',role:'user',text:'Corrija',created_at:DAY}],...row};
 const onLive=(target,{signal,onLine})=>new Promise((resolve,reject)=>{feeds.push({target,signal,line:onLine,end:resolve,fail:reject});signal?.addEventListener('abort',()=>reject(new Error('saiu')));});
 const ui=await open({route:'v',conversations:[busy,conversation('outra','ana','Oi',DAY)],extra:{onLive},...options});
 return {...ui,feeds,run,busy,label:()=>ui.one('.cv-work-label')?.textContent};
}
const STEP={seq:1,act:'read',state:'done',detail:'site/<b>.html'};
test('the answer appears as it is written, with what the agent is doing',async()=>{
 const ui=await live(),[feed]=ui.feeds;
 assert.deepEqual(feed.target,{conversation_id:'v',run_id:'r1'});assert.equal(ui.label(),'Pensando');assert.equal(ui.one('.cv-work-line').disabled,true,'nothing to open yet');
 feed.line({run_id:'r1',status:'running',ended:false,seconds:6,steps:[{...STEP,state:'running'}],text:''});assert.equal(ui.label(),'Lendo site/<b>.html');
 ui.one('.cv-work-line').click();assert.equal(ui.one('.cv-steps').hidden,false);assert.equal(ui.one('.cv-steps code').textContent,'site/<b>.html');assert.equal(ui.one('.cv-steps code b'),null);
 feed.line({steps:[STEP,{seq:2,act:'run',state:'failed',detail:'npm test'},{seq:3,act:'thought',text:'Falta validar'}],seconds:8,text:'Pronto,'});
 feed.line({add:' **corrigi** <img src=x>',seconds:9});feed.line({});
 assert.equal(ui.label(),'Escrevendo');assert.equal(ui.one('.cv-writing strong').textContent,'corrigi');assert.equal(ui.one('.cv-writing img'),null);
 assert.match(ui.one('.cv-steps').textContent,/Leu.*Rodounpm testNão funcionou.*Falta validar/);
 // Another reading of the page keeps what is open, the same nodes and what the person was writing.
 const line=ui.one('.cv-work-line'),writing=ui.one('.cv-writing'),box=ui.one('.oa-compose textarea');box.value='depois';box.dispatchEvent(new window.Event('input',{bubbles:true}));
 ui.busy.messages[0].text='Corrija já';ui.busy.runs=[{...ui.run,activity:[{kind:'tool_started',label:'x',sequence:1}]}];ui.one('[data-oa="reload"]').click();await settle();
 assert.match(ui.one('.from-user').textContent,/Corrija já/);assert.equal(ui.one('.cv-work-line'),line);assert.equal(ui.one('.cv-writing'),writing);assert.equal(ui.one('.cv-steps').hidden,false);assert.equal(ui.one('.oa-compose textarea').value,'depois');assert.equal(ui.feeds.length,1,'one reading only');
 // The end: the saved answer takes the place of the text, and the steps stay open.
 Object.assign(ui.busy,{status:'completed',runs:[{...ui.run,status:'completed',output:'Pronto, corrigi',work:{seconds:72,steps:3}}]});ui.busy.messages.push({id:'v2',role:'assistant',profile_id:'default',run_id:'r1',text:'Pronto, corrigi',created_at:DAY,work:{seconds:72,steps:3}});
 feed.line({status:'completed',ended:true,seconds:72,text:''});feed.end();await settle();
 assert.equal(ui.one('.cv-writing'),null);assert.equal(ui.label(),'Trabalhou por 1 min 12 s');assert.equal(ui.one('.cv-steps').hidden,false);
 assert.equal(ui.all('.from-agent .cv-said').length,1);ui.close();
});
test('the steps of an answer that ended are read only when somebody opens them',async()=>{
 const done={...conversation('v','default','Feito',DAY),runs:[{id:'r-v',profile_id:'default',status:'completed',output:'Feito',work:{seconds:9,steps:3}}]};done.messages[1].work={seconds:9,steps:3};
 const ui=await live({row:done});assert.equal(ui.feeds.length,0);assert.equal(ui.label(),'Trabalhou por 9 s');
 ui.one('.cv-work-line').click();assert.match(ui.one('.cv-steps').textContent,/Abrindo os passos/);ui.feeds[0].fail(new Error('fora'));await settle();
 assert.match(ui.one('.cv-steps').textContent,/Não deu para abrir/);ui.one('.cv-work-line').click();ui.one('.cv-work-line').click();
 const same={act:'search',state:'done',detail:'frete'};ui.feeds[1].line({status:'completed',ended:true,steps:[{seq:1,...same},{seq:2,...same},{seq:3,act:'tool',state:'stopped'}]});ui.feeds[1].end();await settle();
 assert.equal(ui.all('.cv-steps li').length,2);assert.match(ui.one('.cv-steps').textContent,/Pesquisou na webfrete2 vezes.*Usou uma ferramentaInterrompido/);
 assert.equal(ui.one('.cv-work-line').getAttribute('aria-expanded'),'true');ui.close();
});
test('leaving the conversation stops the reading, and a stopped answer keeps what it had said',async()=>{
 const ui=await live();ui.feeds[0].line({status:'running',ended:false,seconds:6,steps:[STEP],text:'Até aqui'});
 ui.view.route('outra');await settle();assert.equal(ui.feeds[0].signal.aborted,true);ui.feeds[0].line({add:' tarde demais'});
 ui.view.route('v');await settle();assert.equal(ui.feeds.length,2);assert.equal(ui.one('.cv-writing').textContent.trim(),'Até aqui');
 Object.assign(ui.busy,{status:'cancelled',runs:[{...ui.run,status:'cancelled',work:{seconds:30,steps:1}}]});ui.feeds[1].line({status:'cancelled',ended:true,seconds:30,steps:[STEP],text:''});ui.feeds[1].end();await settle();
 assert.equal(ui.label(),'Parou depois de 30 s');assert.equal(ui.one('.cv-writing').textContent.trim(),'Até aqui');
 ui.close();assert.equal(ui.feeds[1].signal.aborted,false,'what ended is not cancelled');
});
test('without the live reading, the page still says what it knows, and a decision comes first',async()=>{
 const run={id:'r1',profile_id:'default',status:'running',work:{seconds:5,steps:0},activity:[{kind:'tool_started',label:'Pesquisando na web',sequence:1}]};
 let ui=await live({row:{runs:[run]},extra:{}});assert.equal(ui.label(),'Pesquisando na web');ui.close();
 ui=await live({row:{runs:[{...run,status:'waiting_for_approval',approval:{request_id:'p',description:'Posso?'}}]}});
 assert.equal(ui.label(),'Esperando você');assert.match(ui.one('.oa-approval').textContent,/Posso\?/);ui.close();
});

test('a reading that goes silent is given up, and another takes its place',async()=>{
 const {setTimeout:real}=globalThis,waits=[];
 globalThis.setTimeout=(run,ms,...rest)=>ms===20000?(waits.push(run),real(()=>{},0)):real(run,ms>=400&&ms<=800?1:ms,...rest);
 try{
  const ui=await live();assert.equal(waits.length,1,'silence from the start counts too');ui.feeds[0].line({status:'running',ended:false,seconds:6,steps:[],text:'Quase'});const before=waits.length;ui.feeds[0].line({});
  assert.equal(waits.length,before+1,'a sign of life counts');assert.equal(ui.feeds[0].signal.aborted,false);
  waits.at(-1)();await settle();assert.equal(ui.feeds[0].signal.aborted,true);assert.equal(ui.feeds.length,2);
  ui.feeds[1].line({status:'waiting_for_approval',ended:false,seconds:9,steps:[],text:'Quase'});assert.equal(ui.label(),'Esperando você');ui.close();
 }finally{globalThis.setTimeout=real;}
});
test('while the agent works, the same field guides it, and stopping is there when nothing is written',async()=>{
 let refuse=false;const sent=[],run={id:'r1',profile_id:'default',status:'running',work:{seconds:5,steps:0},activity:[]};
 let ui=await live();assert.equal(ui.one('.oa-compose [type="submit"]').disabled,true,'without the capability nothing changes');assert.match(ui.one('.oa-compose textarea').placeholder,/Peça algo/);ui.close();
 const answer=(action,payload)=>{
  if(action==='steer'){sent.push(payload);document.activeElement.blur();/* as browsers do with a field that closes */if(refuse)return Promise.reject(new Error('O agente não pode receber orientação agora.'));ui.busy.messages[0].steers=[{id:payload.idempotency_key,text:payload.message,created_at:DAY}];}
  return ui.rows?{enabled:true,capabilities:{chat:true,stop:true,steer:true},conversations:ui.rows}:null;
 };
 ui={};ui=await live({answer});
 const box=()=>ui.one('.oa-compose textarea'),send=()=>ui.one('.oa-compose [type="submit"]'),write=text=>{box().value=text;box().dispatchEvent(new window.Event('input',{bubbles:true}));};
 const enter=()=>{box().focus();box().dispatchEvent(new window.KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}));};
 ui.one('[data-oa="reload"]').click();await settle();
 assert.equal(box().placeholder,'Oriente Steve enquanto trabalha');assert.equal(send().disabled,true);assert.ok(ui.one('.oa-composer-stop'));assert.equal(send().getAttribute('aria-label'),'Enviar orientação');
 write('  ');assert.equal(send().disabled,true);write('Mais <b>curto</b>');assert.equal(send().disabled,false);
 ui.one('[data-oa="reload"]').click();await settle();assert.equal(send().disabled,false,'a reading does not close the button');
 refuse=true;enter();await settle();assert.equal(box().value,'Mais <b>curto</b>','what was not taken stays in the field');assert.match(ui.one('.oa-feedback').textContent,/não pode receber/);
 refuse=false;enter();await settle();
 assert.deepEqual(sent.map(({run_id,message})=>[run_id,message]),[['r1','Mais <b>curto</b>'],['r1','Mais <b>curto</b>']]);assert.equal(sent[0].idempotency_key,sent[1].idempotency_key,'the same try has the same key');
 assert.equal(box().value,'');assert.equal(document.activeElement,box(),'who was writing goes on writing');assert.equal(send().disabled,true);
 const order=[...ui.one('.oa-messages').querySelectorAll('.oa-message')].map(node=>node.className.match(/is-steer|from-user|from-agent/g).at(-1));
 assert.deepEqual(order,['from-user','is-steer','from-agent']);assert.match(ui.one('.is-steer').textContent,/Mais <b>curto<\/b>.*Orientação enviada durante o trabalho/s);assert.equal(ui.one('.is-steer b'),null);
 ui.feeds.at(-1).line({run_id:'r1',status:'running',ended:false,seconds:6,steps:[{seq:1,act:'steer'}],text:''});assert.match(ui.one('.cv-steps').textContent||(ui.one('.cv-work-line').click(),ui.one('.cv-steps').textContent),/Recebeu sua orientação/);
 // A decision on hold comes first, and so does a stop on its way.
 for(const more of [{status:'waiting_for_approval',approval:{request_id:'p',description:'Posso?'}},{status:'stopping'}]){ui.busy.runs=[{...run,...more}];ui.one('[data-oa="reload"]').click();await settle();write('Mais');assert.equal(send().disabled,true);assert.doesNotMatch(box().placeholder,/Oriente/);}
 ui.busy.runs=[run];ui.busy.purpose='panel_assistant';ui.one('[data-oa="reload"]').click();await settle();assert.doesNotMatch(box().placeholder,/Oriente/,'the floating assistant has its own screen');delete ui.busy.purpose;
 // It ended with something written: the same text is now an ordinary message.
 Object.assign(ui.busy,{status:'completed',runs:[{...run,status:'completed'}]});ui.one('[data-oa="reload"]').click();await settle();
 assert.equal(box().value,'Mais');assert.equal(send().disabled,false);assert.equal(send().getAttribute('aria-label'),'Enviar mensagem');enter();await settle();assert.equal(ui.calls.at(-1)[0],'message');ui.close();
});

/** A server that puts away and deletes, as the real one answers. */
function shelves(rows,{fail='',waiting=false}={}){
 const day=row=>row.updated_at,sorted=wanted=>rows.filter(row=>!!row.archived===wanted).sort((a,b)=>day(b).localeCompare(day(a)));
 const answer=(list,more={})=>({enabled:true,capabilities:{chat:true},conversations:list.map(row=>({...row,archived:!!row.archived})),has_more:false,total_counts:{chat:sorted(false).length,meeting:0,archived:sorted(true).length},...more});
 return (action,payload)=>{
  if(action==='list')return answer(sorted(payload.kind==='archived'));
  const row=rows.find(item=>item.id===payload.conversation_id);
  if(fail&&['archive','delete'].includes(action))throw new Error(fail);
  if(action==='get'){if(!row)throw Object.assign(new Error('Recurso não disponível.'),{status:404});return answer([row]);}
  if(action==='archive'){row.archived=payload.archived;return answer(sorted(false));}
  if(action==='delete'){rows.splice(rows.indexOf(row),1);return answer(sorted(false),{deleted:{id:payload.conversation_id,agent_waiting:waiting}});}
  if(action==='message'){row.archived=false;return answer([row]);}
  return null;
 };
}
const three=()=>[conversation('c1','default','Um','2026-12-18T12:00:00Z'),conversation('c2','default','Dois','2026-12-19T12:00:00Z'),conversation('c3','ana','Três',DAY)];
const titles=ui=>ui.all('.cv-sessions .cv-row:not([hidden]) strong').map(node=>node.textContent);
const told=()=>document.querySelector('.cv-told')?.textContent;
const key=(name,target=document.activeElement)=>target.dispatchEvent(new window.KeyboardEvent('keydown',{key:name,bubbles:true,cancelable:true}));

test('a conversation is put away from its row, waits folded at the end and comes back with one click',async()=>{
 const rows=three(),ui=await open({roomy:true,conversations:rows,answer:shelves(rows)});
 assert.equal(ui.one('[data-cv-group="#arquivadas"]'),null,'nobody who never put anything away sees the subject');
 const dots=ui.one('[data-cv-menu="c2"]');dots.click();
 const menu=ui.one('.cv-options');assert.deepEqual([...menu.querySelectorAll('[role="menuitem"]')].map(item=>item.textContent),['Arquivar','Excluir']);
 assert.equal(dots.getAttribute('aria-expanded'),'true');assert.equal(ui.one('#oa-title').textContent,'Conversa c3','the options do not open the conversation');
 menu.querySelector('[data-cv-do="archive"]').click();await settle();
 assert.deepEqual(ui.calls.filter(([action])=>action==='archive').map(call=>call[1]),[{conversation_id:'c2',archived:true}]);
 assert.deepEqual(titles(ui),['Conversa c1','Conversa c3']);assert.equal(told(),'Conversa arquivada.Desfazer');
 const fold=ui.one('[data-cv-fold="#arquivadas"]');assert.equal(fold.getAttribute('aria-expanded'),'false');assert.match(fold.textContent,/Arquivadas 1/);
 fold.click();await settle();
 assert.equal(ui.one('#cv-away .cv-row:not([hidden]) small').textContent,'Steve','with more than one agent the row says whose it is');
 assert.ok(ui.calls.some(([action,payload])=>action==='list'&&payload.kind==='archived'));
 assert.ok(!(localStorage.getItem('doers-conversation-folded')||'').includes('arquivadas'),'it is folded again at the next visit');
 ui.one('.cv-told button').click();await settle();
 assert.deepEqual(titles(ui),['Conversa c2','Conversa c1','Conversa c3']);assert.equal(ui.one('[data-cv-group="#arquivadas"]'),null);
 ui.close();assert.equal(ui.one('.cv-told'),null);
});
test('an archived conversation is still read, says what it is, and writing brings it back',async()=>{
 const rows=three();rows[0].archived=true;const ui=await open({roomy:true,conversations:rows,route:'c1',answer:shelves(rows)});
 assert.match(ui.one('.oa-messages').textContent,/Um/);assert.equal(ui.one('.cv-away-note').textContent,'Conversa arquivada. Se você escrever, ela volta para a lista.');
 assert.ok(ui.one('.cv-about [data-cv-do="restore"]'));assert.ok(!titles(ui).includes('Conversa c1'));
 const field=ui.one('[name="work-prompt"]');field.value='Mais uma coisa';field.dispatchEvent(new window.Event('input',{bubbles:true}));
 field.form.dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true}));await settle();
 assert.equal(ui.one('.cv-away-note'),null);assert.ok(titles(ui).includes('Conversa c1'));
 ui.close();
});
test('deleting asks first, takes only what was asked and leaves the open one for a new conversation',async()=>{
 const rows=three(),ui=await open({roomy:true,conversations:rows,route:'c2',answer:shelves(rows)}),deleted=()=>ui.calls.filter(([action])=>action==='delete').map(call=>call[1]);
 ui.one('.cv-about [data-cv-do="delete"]').click();
 let question=ui.one('dialog.cv-confirm');assert.match(question.textContent,/Excluir esta conversa\?Conversa c2.*não dá para desfazer.*o que Steve aprendeu continuam/);
 assert.equal(document.activeElement.textContent,'Cancelar','the safe answer is the one at hand');
 document.activeElement.click();await settle();assert.equal(ui.one('dialog.cv-confirm'),null);assert.deepEqual(deleted(),[]);
 ui.one('[data-cv-menu="c1"]').click();ui.one('.cv-options [data-cv-do="delete"]').click();ui.one('[data-cv-answer="yes"]').click();await settle();
 assert.deepEqual(deleted(),[{conversation_id:'c1'}]);assert.equal(ui.one('#oa-title').textContent,'Conversa c2','another conversation stays open');assert.equal(told(),'Conversa excluída.');
 ui.one('.cv-about [data-cv-do="delete"]').click();ui.one('[data-cv-answer="yes"]').click();await settle();
 assert.equal(ui.one('#oa-title').textContent,'Nova conversa');assert.deepEqual(ui.routes.at(-1),['new',true]);assert.deepEqual(titles(ui),['Conversa c3']);
 assert.equal(ui.one('.cv-who [aria-pressed="true"]').textContent.trim().endsWith('Steve'),true,'with the same agent');
 ui.close();
});
test('while the agent works nothing is put away, and a refusal says why and keeps the conversation',async()=>{
 const rows=three();rows[1].status='running';rows[1].runs=[{id:'r1',profile_id:'default',status:'running'}];
 const ui=await open({roomy:true,conversations:rows,route:'c2',answer:shelves(rows,{fail:'Aguarde a execução atual terminar.'})});
 assert.ok(ui.one('.cv-about [data-cv-do="archive"]').disabled);assert.match(ui.one('.cv-about').textContent,/Pare o trabalho do agente antes/);
 ui.one('[data-cv-menu="c2"]').click();ui.one('.cv-options [data-cv-do="archive"]').click();assert.ok(ui.one('.cv-options'),'the menu explains instead of acting');
 assert.match(ui.one('.cv-options').textContent,/Pare o trabalho/);assert.ok(!ui.calls.some(([action])=>action==='archive'));
 ui.one('[data-cv-menu="c1"]').click();ui.one('.cv-options [data-cv-do="archive"]').click();await settle();
 assert.equal(told(),'Aguarde a execução atual terminar.');assert.ok(titles(ui).includes('Conversa c1'));
 ui.close();
});
test('the options answer to the keyboard, and the focus goes on to the next conversation',async()=>{
 const rows=three(),ui=await open({roomy:true,conversations:rows,answer:shelves(rows)}),dots=ui.one('[data-cv-menu="c2"]');
 dots.focus();dots.click();assert.equal(document.activeElement.textContent,'Arquivar');
 key('ArrowDown');assert.equal(document.activeElement.textContent,'Excluir');key('ArrowDown');assert.equal(document.activeElement.textContent,'Arquivar');
 key('Escape');assert.equal(ui.one('.cv-options'),null);assert.equal(document.activeElement,dots);
 dots.click();ui.one('.oa-thread-content').dispatchEvent(new window.Event('scroll'));assert.ok(ui.one('.cv-options'),'an answer that arrives does not close it');
 dots.parentElement.getBoundingClientRect=()=>({top:40});ui.one('.cv-options').ownerDocument.querySelector('.cv-rows').dispatchEvent(new window.Event('scroll'));assert.equal(ui.one('.cv-options'),null,'a row that moved does');
 dots.focus();dots.click();document.activeElement.click();await settle();
 assert.equal(document.activeElement.dataset.conversation,'c1');
 ui.close();
});
test('holding a row with the finger opens the options and not the conversation',async()=>{
 const rows=three(),ui=await open({narrow:true,conversations:rows,answer:shelves(rows)});await settle();
 const touch=(type,row,x=10)=>{const event=new window.MouseEvent(type,{bubbles:true,cancelable:true,clientX:x,clientY:10});Object.defineProperty(event,'pointerType',{value:'touch'});row.dispatchEvent(event);},wait=ms=>new Promise(resolve=>setTimeout(resolve,ms));
 const row=ui.one('[data-conversation="c2"]');
 touch('pointerdown',row);touch('pointermove',row,60);await wait(560);assert.equal(ui.one('.cv-options'),null,'moving the list is not holding');
 touch('pointerdown',row);await wait(560);touch('pointerup',row);row.click();await settle();
 assert.ok(ui.one('.cv-options'));assert.deepEqual(ui.routes,[],'the end of the touch does not open it');
 ui.one('.cv-options [data-cv-do="archive"]').click();await settle();assert.ok(!titles(ui).includes('Conversa c2'));
 touch('pointerdown',ui.one('[data-conversation="c1"]'));ui.one('[data-conversation="c1"]').click();await settle();assert.equal(ui.routes.at(-1)[0],'c1');
 ui.close();
});
test('what was put away or deleted on another device leaves this one too',async()=>{
 const rows=three(),ui=await open({roomy:true,conversations:rows,answer:shelves(rows)});
 rows.splice(0,1);rows[0].archived=true;ui.one('[data-oa="reload"]').click();await settle();
 assert.deepEqual(titles(ui),['Conversa c3']);
 rows.splice(1,1);ui.one('[data-oa="reload"]').click();await settle();
 assert.equal(ui.one('#oa-title').textContent,'Nova conversa','the open one was deleted');
 ui.close();
});
test('a search also finds what was put away, and who only reads has no options',async()=>{
 const rows=three();rows[0].archived=true;let ui=await open({roomy:true,conversations:rows,answer:shelves(rows)});
 const search=ui.one('[name="history-search"]');search.value='c1';search.dispatchEvent(new window.Event('input',{bubbles:true}));await settle();
 assert.deepEqual(titles(ui),['Conversa c1']);ui.close();
 ui=await open({roomy:true,readOnly:true});assert.equal(ui.one('[data-cv-menu]'),null);assert.equal(ui.one('[data-cv-do]'),null);ui.close();
});
