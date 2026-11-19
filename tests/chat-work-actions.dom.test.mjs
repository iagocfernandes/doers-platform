import test from 'node:test';
import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';
import {createChatWorkActions} from '../dist/chat-work-actions.js';

const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
const openTask=doc=>doc.querySelector('[data-cwa-summary="task"]').click();
const item={id:'work-1',revision:1,title:'Revisar plano',description:'Briefing',expected_delivery:'Documento',assignee_profile_id:'sales',due_at:null,status:'todo',execution:{state:'unscheduled'}};
const action={result_id:'run-1',work_id:item.id,action:'create',state:'created',item};

test('rascunho e foco sobrevivem ao polling e atualização usa revisão',async()=>{
 const dom=new JSDOM('<div id="host"></div>'),calls=[];const doc=dom.window.document;
 const cards=createChatWorkActions({document:doc,request:async(kind,payload)=>{calls.push({kind,payload});return {item:{...item,...payload.body,revision:2}};}});
 cards.attach(doc.querySelector('#host'));cards.update([action],{canWrite:true,availableProfiles:[{id:'sales',name:'Vendas'}]});
 assert.match(doc.body.textContent,/Vendas/);openTask(doc);doc.querySelector('[data-work-action="edit"]').click();
 const description=doc.querySelector('[data-field="description"]');description.value='Meu rascunho';description.dispatchEvent(new dom.window.Event('input',{bubbles:true}));description.focus();description.setSelectionRange(3,3);
 cards.prepare();doc.querySelector('#host').innerHTML='';cards.attach(doc.querySelector('#host'));cards.update([action],{canWrite:true});
 assert.equal(doc.querySelector('[data-field="description"]').value,'Meu rascunho');assert.equal(doc.activeElement.dataset.field,'description');assert.equal(doc.activeElement.selectionStart,3);
 doc.querySelector('[data-work-action="save"]').click();await tick();assert.equal(calls[0].kind,'work_update');assert.equal(calls[0].payload.body.expected_revision,1);assert.equal(calls[0].payload.body.description,'Meu rascunho');assert.ok(calls[0].payload.body.idempotency_key);assert.match(doc.body.textContent,/Tarefa atualizada/);
});

test('falha preserva tentativa e reusa chave; humano não executa',async()=>{
 const dom=new JSDOM('<div id="host"></div>'),calls=[];const doc=dom.window.document;const cards=createChatWorkActions({document:doc,request:async(kind,payload)=>{calls.push(payload);if(calls.length===1)throw Error('offline');return {item:{...item,revision:2,execution:{state:'queued'}}};}});
 cards.attach(doc.querySelector('#host'));cards.update([action],{canWrite:true});openTask(doc);doc.querySelector('[data-work-action="run"]').click();await tick();doc.querySelector('[data-work-action="retry"]').click();await tick();assert.equal(calls[0].body.idempotency_key,calls[1].body.idempotency_key);assert.equal(calls[0].body.action,'run_now');
 cards.update([{...action,item:{...item,revision:3,assignee_profile_id:null}}],{canWrite:true});assert.equal(doc.querySelector('[data-work-action="run"]'),null);assert.equal(doc.querySelector('[data-work-action="schedule"]'),null);
});

test('mudança concorrente bloqueia gravação e preserva rascunho',()=>{
 const dom=new JSDOM('<div id="host"></div>'),doc=dom.window.document;const cards=createChatWorkActions({document:doc,request:async()=>{throw Error('unexpected');}});cards.attach(doc.querySelector('#host'));cards.update([action],{canWrite:true});openTask(doc);doc.querySelector('[data-work-action="edit"]').click();const title=doc.querySelector('[data-field="title"]');title.value='Novo título';title.dispatchEvent(new dom.window.Event('input',{bubbles:true}));cards.update([{...action,item:{...item,revision:2,title:'Outra versão'}}],{canWrite:true});assert.equal(doc.querySelector('[data-field="title"]').value,'Novo título');assert.equal(doc.querySelector('[data-work-action="save"]').disabled,true);
});

test('deduplica ações por tarefa e bloqueia nova execução durante estados ativos',()=>{
 const dom=new JSDOM('<div id="host"></div>'),doc=dom.window.document,cards=createChatWorkActions({document:doc,request:async()=>{}});cards.attach(doc.querySelector('#host'));
 for(const state of ['queued','running','waiting_for_approval','stopping','unknown']){
  const current={...item,revision:2,execution:{state}};cards.update([action,{...action,result_id:'run-2',state,action:'update',item:current}],{canWrite:true});
  assert.equal(doc.querySelectorAll('.cwa-card').length,1);assert.equal(doc.querySelector('[data-work-action="run"]'),null);assert.equal(doc.querySelector('[data-work-action="schedule"]'),null);assert.equal(doc.querySelector('[data-work-action="edit"]'),null);assert.ok(doc.querySelector('[data-work-action="cancel-execution"]'));
 }
});

test('reagenda e cancela execução pendente com revisão e sem fuso no cancelamento',async()=>{
 const dom=new JSDOM('<div id="host"></div>'),doc=dom.window.document,calls=[];const pending={...item,execution:{state:'pending',execute_at:'2030-01-01T12:00:00Z'}};
 const cards=createChatWorkActions({document:doc,request:async(kind,payload)=>{calls.push(payload);return {item:{...pending,revision:calls.length+1,execution:{state:calls.length===1?'pending':'cancelled'}}};}});cards.attach(doc.querySelector('#host'));cards.update([{...action,state:'scheduled',item:pending}],{canWrite:true});
 assert.match(doc.body.textContent,/Reagendar/);openTask(doc);const start=doc.querySelector('[data-field="execute_at"]');start.value='2030-01-02T09:00';start.dispatchEvent(new dom.window.Event('input',{bubbles:true}));doc.querySelector('[data-work-action="schedule"]').click();await tick();assert.equal(calls[0].body.action,'schedule');assert.equal(calls[0].body.expected_revision,1);
 doc.querySelector('[data-work-action="cancel-execution"]').click();await tick();assert.equal(calls[1].body.action,'cancel');assert.equal(calls[1].body.expected_revision,2);assert.equal('timezone' in calls[1].body,false);assert.match(doc.body.textContent,/Execução cancelada/);
});

test('traduz erro do servidor sem mostrar código interno',()=>{
 const dom=new JSDOM('<div id="host"></div>'),doc=dom.window.document,cards=createChatWorkActions({document:doc,request:async()=>{}});cards.attach(doc.querySelector('#host'));cards.update([{result_id:'run-3',action:'create',state:'failed',work_id:null,item:null,error:'operator_required'}],{canWrite:true});assert.match(doc.body.textContent,/apenas consultar/);assert.doesNotMatch(doc.body.textContent,/operator_required/);
});

test('entrega do chat fica disponível para revisão sem confundir conclusão humana',()=>{
 const dom=new JSDOM('<div id="host"></div>'),doc=dom.window.document,cards=createChatWorkActions({document:doc,request:async()=>{}});cards.attach(doc.querySelector('#host'));cards.update([{...action,state:'completed',item:{...item,status:'waiting',result_id:'run-delivery',outcome:'Briefing concluído na própria conversa.'}}],{canWrite:true});assert.match(doc.body.textContent,/Entrega pronta para revisar/);assert.match(doc.body.textContent,/Entrega nesta conversa/);assert.equal(doc.querySelector('.cwa-result p').textContent,'Briefing concluído na própria conversa.');assert.doesNotMatch(doc.body.textContent,/Tarefa concluída/);
});

test('delegação mostra origem, executor e somente a entrega publicada confirmada',()=>{
 const dom=new JSDOM('<div id="host"></div>'),doc=dom.window.document;
 const cards=createChatWorkActions({document:doc,request:async()=>{}});
 const roster=[{id:'default',name:'Steve'},{id:'sales',name:'Vendas'}];
 cards.attach(doc.querySelector('#host'));
 const handoff={...action,delegated_by_profile_id:'default',requested_by_name:'João',
  action:'run_now',state:'queued',delivery:null,item:{...item,execution:{state:'queued'},outcome:'Entrega antiga'}};
 cards.update([handoff],{availableProfiles:roster});
 assert.match(doc.body.textContent,/Delegado por: Steve/);
 assert.match(doc.body.textContent,/Responsável: Vendas/);
 assert.match(doc.body.textContent,/Solicitado por: João/);
 assert.match(doc.body.textContent,/Execução na fila/);
 assert.doesNotMatch(doc.body.textContent,/Entrega antiga|Entrega pronta/);

 const delivery={id:'delivery-1',profile_id:'sales',text:'Relatório: 24 sacas. <b>&</b>',attachment_count:1};
 const completed={...handoff,state:'completed',delivery,item:{...handoff.item,revision:2,status:'waiting',execution:{state:'completed'}}};
 cards.update([completed],{availableProfiles:roster});
 const details=doc.querySelector('.cwa-result');
 assert.equal(details.querySelector('summary').textContent,'Ver entrega de Vendas');
 assert.equal(details.querySelector('p').textContent,delivery.text);
 assert.equal(details.querySelector('b'),null);
 assert.match(details.textContent,/1 arquivo disponível em Trabalho/);
 details.open=true;
 cards.update([completed],{availableProfiles:roster});
 assert.equal(doc.querySelector('.cwa-result').open,true);
 cards.update([handoff],{availableProfiles:roster});
 assert.match(doc.body.textContent,/Entrega pronta para revisar/, 'consulta obsoleta não substitui a entrega confirmada');
});

test('a mesma tarefa em dois fios mantém origem e rascunhos separados',()=>{
 const dom=new JSDOM('<div id="host"></div>'),doc=dom.window.document;
 const cards=createChatWorkActions({document:doc,request:async()=>{}});
 cards.attach(doc.querySelector('#host'));
 const first={...action,conversation_id:'individual',delegated_by_profile_id:'default'};
 const second={...action,conversation_id:'grupo',delegated_by_profile_id:'comercial',result_id:'run-2'};
 cards.update([first],{canWrite:true});
 openTask(doc);doc.querySelector('[data-work-action="edit"]').click();
 doc.querySelector('[data-field="title"]').value='Rascunho individual';
 doc.querySelector('[data-field="title"]').dispatchEvent(new dom.window.Event('input',{bubbles:true}));
 cards.update([second],{canWrite:true});
 assert.match(doc.body.textContent,/Delegado por: comercial/);
 assert.equal(doc.querySelector('[data-field="title"]'),null);
 cards.update([first],{canWrite:true});
 assert.equal(doc.querySelector('[data-field="title"]').value,'Rascunho individual');
});

test('a entrega fica acima dos detalhes recolhidos e a abertura e o foco resistem ao polling',()=>{
 const dom=new JSDOM('<div id="host"></div>'),doc=dom.window.document;
 const cards=createChatWorkActions({document:doc,request:async()=>{}});
 const completed={...action,state:'completed',delivery:{id:'delivery-1',profile_id:'sales',text:'Entrega confirmada'},
  item:{...item,status:'waiting',execution:{state:'completed'}}};
 const options={canWrite:true,availableProfiles:[{id:'sales',name:'Vendas'}]};
 const host=doc.querySelector('#host');cards.attach(host);cards.update([completed],options);
 const task=doc.querySelector('.cwa-task'),result=doc.querySelector('.cwa-result');
 assert.equal(task.open,false);
 assert.equal(task.querySelector('summary').textContent,'Detalhes da tarefa');
 assert.match(doc.querySelector('.cwa-attribution').textContent,/Responsável: Vendas/);
 assert.equal(doc.querySelector('.cwa-attribution').closest('details'),null);
 assert.ok(result.compareDocumentPosition(task)&dom.window.Node.DOCUMENT_POSITION_FOLLOWING);
 for(const selector of ['[data-work-action="edit"]','[data-field="execute_at"]','[data-work-action="schedule"]']){
  assert.equal(doc.querySelector(selector).closest('details'),task);
 }

 const taskSummary=task.querySelector('summary');
 taskSummary.click();taskSummary.focus();result.querySelector('summary').click();
 cards.prepare();host.replaceChildren();cards.attach(host);cards.update([completed],options);
 assert.equal(doc.querySelector('.cwa-task').open,true);
 assert.equal(doc.querySelector('.cwa-result').open,true);
 assert.equal(doc.activeElement.dataset.cwaSummary,'task');
});
