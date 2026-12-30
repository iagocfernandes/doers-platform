// The line of a task in a conversation and the task open beside it, with a fictional server.
import test from 'node:test';
import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';

const dom=new JSDOM('<aside id="menu"></aside><main id="page"></main>',{url:'https://doers.test/#conversations',pretendToBeVisual:true});
const {window}=dom,{document}=window;
Object.assign(globalThis,{window,document,location:window.location,Blob:window.Blob,File:window.File,AbortController:window.AbortController,CSS:{escape:value=>String(value).replace(/["\\]/g,'\\$&')}});
window.matchMedia=()=>({matches:false,addEventListener(){},removeEventListener(){}});window.URL.createObjectURL=()=>'blob:x';window.URL.revokeObjectURL=()=>{};
const {mountConversations}=await import('../dist/conversations-page.js');
const settle=async(turns=10)=>{for(let i=0;i<turns;i++)await new Promise(resolve=>setTimeout(resolve,2));};
const uuid=number=>'00000000-0000-4000-8000-'+String(number).padStart(12,'0');
const TASK=uuid(1),DAY='2026-12-20T12:00:00Z',LATER='2026-12-20T12:30:00Z';

async function open({readOnly=false,state='waiting'}={}){
 const seen=[],server={failing:null,approval:null};
 const task={id:TASK,title:'Montar <b>proposta</b>',status:'waiting',description:'Usar os números do mês.',expected_delivery:'PDF',outcome:'Segue a proposta.',assignee_profile_id:'snoop',revision:3,due_at:null,execution:{state:'completed',run_id:'r1',conversation_id:'c9'}};
 const delivery={id:uuid(41),version:2,profile_id:'snoop',text:'Segue a **proposta**.',created_at:DAY,attachments:[{id:uuid(40),name:'proposta.pdf',mime_type:'application/pdf',size_bytes:2048}]};
 const run={id:'r2',status:'running',activity:[{seq:1,kind:'tool_started',label:'Lendo um arquivo'}],approval:null};
 if(state==='decision'){task.status='in_progress';task.execution={state:'waiting_for_approval',run_id:'r2',conversation_id:'c9'};run.approval={request_id:'q1',description:'Publicar <i>agora</i>?'};}
 const open_=()=>task.status==='waiting',summary=()=>({id:delivery.id,version:2,profile_id:'snoop',created_at:DAY,approved:!!server.approval,approved_by_you:!!server.approval,can_approve:open_(),can_adjust:open_(),adjustment:null});
 const said=(id,role,at,run_id)=>({id,role,profile_id:role==='user'?null:'default',run_id,text:'Texto '+id,created_at:at,attachments:[]});
 const chat=()=>({id:'c1',kind:'chat',title:'Conversa',profile_ids:['default'],status:'completed',created_at:DAY,updated_at:DAY,runs:[],messages:[said('m1','user',DAY),said('m2','assistant',DAY,'r0'),{...said('m3','user',LATER),attachments:[{id:uuid(50),name:'notas.txt',mime_type:'text/plain',size_bytes:9}]}],work_actions:[{result_id:'r0',action:'run_now',state:task.execution.state,error:null,work_id:TASK,item:structuredClone(task),delivery:summary()}]});
 const view=mountConversations(document.querySelector('#page'),{listHost:document.querySelector('#menu'),route:'c1',selectedProfile:'default',readOnly,userName:()=>'Bia',onRoute(){},onOpenArea(){},onRetryTeam(){},onWork:()=>({request:async()=>({})}),
  onAction:async(action,payload={})=>{
   seen.push([action,payload]);if(server.failing===action)throw Object.assign(new Error('Falhou.'),{status:503});
   if(action==='work_cards')return {viewer_id:'me',cards:payload.refs.map(()=>({kind:'task',id:TASK,title:task.title,status:task.status,assignee_profile_id:'snoop',project:'',revision:task.revision}))};
   if(action==='work_get'){const answer={item:structuredClone(task)};if(server.slow)await server.slow;return answer;}
   if(action==='work_deliveries')return {deliveries:[delivery],approval:server.approval,capabilities:{approve_delivery:open_(),request_revision:open_()}};
   if(action==='get'&&payload.conversation_id==='c9')return {conversations:[{id:'c9',runs:[structuredClone(run)]}]};
   if(action==='media')return new Blob(['x']);
   if(action==='approval'){run.approval=null;task.execution.state='running';task.revision++;return {};}
   if(action==='work_approve'||action==='work_comment'||action==='work_execute'){
    assert.equal(payload.body.expected_revision,task.revision);assert.ok(payload.body.idempotency_key);task.revision++;
    if(action==='work_approve'){task.status='completed';server.approval={delivery_id:payload.delivery_id};}else{task.status='in_progress';task.execution={state:'running',run_id:'r2',conversation_id:'c9'};}
    if(server.lost===action)throw Error('offline');return {item:structuredClone(task)};
   }
   return {enabled:true,capabilities:{chat:!readOnly,media:true,approval:true},conversations:[chat()]};
  }});
 view.update({profiles:[{id:'default',name:'Steve',role:'Direção'},{id:'snoop',name:'Snoop',role:'Conteúdo'}]});await settle();
 const one=selector=>document.querySelector(selector),all=selector=>[...document.querySelectorAll(selector)];
 return {view,server,task,one,all,foot:()=>all('.wb-foot button').map(button=>button.textContent),line:()=>one('.cwa-row small').textContent,asked:action=>seen.filter(([name])=>name===action).map(([,payload])=>payload),
  click:async selector=>{one(selector).click();await settle(20);},type:(field,value)=>{field.value=value;field.dispatchEvent(new window.Event('input',{bubbles:true}));},
  submit:async selector=>{one(selector).dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true}));await settle(20);}};
}

test('the line stays where the delivery arrived, and its details open beside the conversation',async t=>{
 const ui=await open();t.after(()=>ui.view.destroy());const slot=ui.one('.cwa-card').parentElement;
 assert.match(slot.previousElementSibling.textContent,/Texto m2/);assert.match(slot.nextElementSibling.textContent,/12:30|09:30|Texto m3/);assert.equal(ui.one('.cwa-name').textContent,'Montar <b>proposta</b>');
 await ui.click('[data-work-action="see"]');const text=ui.one('.wb-task').textContent;
 assert.match(text,/Entrega Versão 2/);assert.match(text,/Segue a proposta\./);assert.ok(!text.includes('O que foi realizado'),'the delivery is not said twice');assert.equal(ui.one('.cwa-detail'),null);
 assert.deepEqual(ui.foot(),['Aprovar','Pedir ajuste']);await ui.click('[data-work-beside="close"]');assert.equal(document.activeElement.closest('.cwa-card')!==null,true,'the focus goes back to the line');
});
test('approving beside closes the task, and the line says so',async t=>{
 const ui=await open();t.after(()=>ui.view.destroy());await ui.click('[data-work-action="see"]');await ui.click('[data-work-beside="approve"]');
 const [sent]=ui.asked('work_approve');assert.deepEqual([sent.work_id,sent.delivery_id],[TASK,uuid(41)]);assert.deepEqual(ui.foot(),['Reabrir tarefa']);assert.match(ui.line(),/^Aprovada por você/);
});
test('approving in the line updates what is open beside',async t=>{
 const ui=await open();t.after(()=>ui.view.destroy());await ui.click('[data-work-action="see"]');await ui.click('[data-work-action="approve"]');await settle(20);assert.match(ui.line(),/^Aprovada por você/);assert.deepEqual(ui.foot(),['Reabrir tarefa']);
});
test('a file of the delivery is read through the task and goes back to it',async t=>{
 const ui=await open();t.after(()=>ui.view.destroy());await ui.click('[data-work-action="see"]');await ui.click('.wb-body [data-media-preview]');
 assert.equal(ui.one('.wb-pane'),null);assert.equal(ui.one('.oa-file-document h2').textContent,'proposta.pdf');assert.equal(ui.one('[data-file-action="ask"]').hidden,true);assert.deepEqual(ui.asked('media')[0],{attachment_id:uuid(40),work_id:TASK});
 await ui.click('[data-file-action="back"]');assert.match(ui.one('.wb-task').textContent,/Segue a proposta/);assert.equal(ui.all('.oa-file-document').length,1);
});
test('a file of the conversation opened after one of a delivery is of the conversation again',async t=>{
 const ui=await open();t.after(()=>ui.view.destroy());await ui.click('[data-work-action="see"]');await ui.click('.wb-body [data-media-preview]');assert.ok(ui.one('[data-file-action="back"]'));
 await ui.click(`.oa-message [data-media-preview="${uuid(50)}"]`);assert.equal(ui.one('.oa-file-document h2').textContent,'notas.txt');assert.equal(ui.one('[data-file-action="back"]'),null);assert.equal(ui.one('[data-file-action="ask"]').hidden,false);
});
test('Esc in the line closes only its field',async t=>{
 const ui=await open();t.after(()=>ui.view.destroy());await ui.click('[data-work-action="see"]');await ui.click('[data-work-action="adjust"]');
 ui.one('.cwa-form textarea').dispatchEvent(new window.KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}));assert.equal(ui.one('.cwa-form'),null);assert.ok(ui.one('.wb-task'));
});
test('a reading left behind by closing the panel never draws over the next one',async t=>{
 const ui=await open();t.after(()=>ui.view.destroy());let release;ui.server.slow=new Promise(resolve=>{release=resolve;});
 await ui.click('[data-work-action="see"]');assert.match(ui.one('.wb-task,.oa-file-notice').textContent,/Abrindo/);
 // The card of the task says that it changed, so it is read again; the first reading answers only after that.
 ui.server.slow=null;ui.task.status='completed';ui.task.revision=9;ui.server.approval={delivery_id:uuid(41)};await ui.click('[data-work-beside="close"]');await ui.click('[data-work-action="see"]');assert.deepEqual(ui.foot(),['Reabrir tarefa']);
 release();await settle(20);assert.deepEqual(ui.foot(),['Reabrir tarefa']);
});
test('a change asked beside waits written after a failure, is sent once and shows the work',async t=>{
 const ui=await open();t.after(()=>ui.view.destroy());await ui.click('[data-work-action="see"]');await ui.click('[data-work-beside="adjust"]');assert.equal(document.activeElement,ui.one('.wb-note'));
 ui.type(ui.one('.wb-note'),'Troque o título');ui.server.failing='work_comment';await ui.submit('.wb-close');assert.equal(ui.one('.wb-note').value,'Troque o título');assert.match(ui.one('.wb-problem').textContent,/Falhou/);
 ui.server.failing=null;await ui.submit('.wb-close');const [first,second]=ui.asked('work_comment');assert.equal(first.body.idempotency_key,second.body.idempotency_key);assert.deepEqual([second.body.text,second.body.mentions],['@snoop Troque o título',['snoop']]);
 assert.match(ui.one('.wb-task').textContent,/Andamento.*Lendo um arquivo/s);assert.deepEqual(ui.foot(),['Cancelar execução']);assert.match(ui.line(),/^Em andamento/);
});
test('a change whose answer was lost is never asked a second time',async t=>{
 const ui=await open();t.after(()=>ui.view.destroy());await ui.click('[data-work-action="see"]');await ui.click('[data-work-beside="adjust"]');ui.type(ui.one('.wb-note'),'Troque o título');
 // The server takes the change and its answer is lost; the task is read again already at work.
 ui.server.lost='work_comment';await ui.submit('.wb-close');ui.server.lost=null;assert.equal(ui.task.execution.state,'running');assert.deepEqual(ui.foot(),['Cancelar execução']);
 // The new version arrives: the form does not come back on its own.
 ui.task.status='waiting';ui.task.execution={state:'completed'};ui.task.revision++;await ui.click('[data-work-beside="close"]');await ui.click('[data-task-open]');assert.deepEqual(ui.foot(),['Aprovar','Pedir ajuste']);
 await ui.click('[data-work-beside="adjust"]');assert.equal(ui.one('.wb-note').value,'','what was already taken is not offered again');
});
test('without the delivery nothing is offered, least of all starting over',async t=>{
 const ui=await open();t.after(()=>ui.view.destroy());ui.task.execution={state:'failed',error:'recovery_expired'};ui.server.failing='work_deliveries';await ui.click('[data-work-action="see"]');
 assert.match(ui.one('.wb-task').textContent,/Não deu para ler a entrega agora/);assert.equal(ui.one('.wb-foot').hidden,true);assert.equal(ui.one('[data-work-beside="again"]'),null);
});
test('a decision of the agent is answered beside, and its line waits at the end',async t=>{
 const ui=await open({state:'decision'});t.after(()=>ui.view.destroy());assert.ok(ui.one('.oa-work-actions .cwa-card'));await ui.click('[data-work-action="decide"]');
 assert.match(ui.one('.tw-decision').textContent,/Publicar <i>agora<\/i>\?/);await ui.click('[data-task-decision="once"]');assert.deepEqual(ui.asked('approval'),[{run_id:'r2',request_id:'q1',choice:'once'}]);assert.equal(ui.one('.tw-decision'),null);
});
test('who only reads sees the delivery and changes nothing',async t=>{
 const ui=await open({readOnly:true});t.after(()=>ui.view.destroy());assert.deepEqual(ui.all('.cwa-buttons button').map(button=>button.textContent),['Ver entrega']);await ui.click('[data-work-action="see"]');assert.match(ui.one('.wb-task').textContent,/Segue a proposta/);assert.equal(ui.one('.wb-foot').hidden,true);
});
