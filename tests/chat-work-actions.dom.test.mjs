import test from 'node:test';
import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';
import {createChatWorkActions} from '../dist/chat-work-actions.js';
import {mountOfficeActions} from '../dist/office-actions-ui.js';

const tick=()=>new Promise(resolve=>setTimeout(resolve,0));

test('resultado incerto: reverifica o mesmo pedido sem mensagem nova',async t=>{
 const dom=new JSDOM('<main></main>'),calls=[];
 globalThis.window=dom.window;globalThis.document=window.document;
 const run={id:'r1',profile_id:'ana',status:'failed',error_code:'native_session_unverified',can_recheck:true,
  connection_status:'unavailable',error_message:'Seu pedido pode já ter sido executado.'};
 const chat={id:'test',kind:'chat',title:'Teste',profile_ids:['ana'],status:'failed',messages:[{role:'user',text:'Pedido original'}],runs:[run]};
 const ui=mountOfficeActions(document.querySelector('main'),{profiles:[{id:'ana',name:'Ana'}],selectedProfile:'ana',
  onAction:async(...args)=>{calls.push(args);return {enabled:true,capabilities:{chat:true},conversations:[chat]};}});
 t.after(()=>{ui.destroy();dom.window.close();delete globalThis.window;delete globalThis.document;});
 await tick();ui.show('chat',{conversationId:chat.id,focus:false});await tick();
 assert.match(document.body.textContent,/Pedido original.*pode já ter sido executado.*sem reenviar/s);
 assert.doesNotMatch(document.body.textContent,/native_session|conexão com esta execução/);
 calls.length=0;document.querySelector('[data-recheck]').click();await tick();
 assert.deepEqual(calls,[['recheck',{run_id:'r1'}]]);
});

test('Office mostra o modelo de cada resposta sem usar a preferência atual',async t=>{
 const dom=new JSDOM('<main></main>');
 globalThis.window=dom.window;globalThis.document=window.document;
 const selected={provider:'openai',model:'first'},effective={provider:'openrouter',model:'vendor/second'};
 const cases=[{selected,effective},{selected,effective:selected},{selected,effective:null},
  {selected:null,effective:{provider:'openai',model:'other'}},{selected:null,effective:null},{selected,effective:{...selected,provider:'openrouter'}},
  {selected:null,profile_default:selected,effective:selected},{selected:null,profile_default:selected,effective},
  {selected:null,profile_default:selected,effective:null}];
 const messages=cases.map((model_evidence,i)=>({
  id:'a'+i,run_id:'r'+i,role:'assistant',profile_id:'ana',text:'Resposta',model_evidence
 }));
 messages.unshift({id:'u',role:'user',text:'Teste'});
 messages.push({...messages[1],id:'wrong',profile_id:'bia'});
 const chat={id:'test',kind:'chat',title:'Teste',profile_ids:['ana'],status:'completed',messages,runs:[],model_override:'later'};
 const ui=mountOfficeActions(document.querySelector('main'),{profiles:[{id:'ana',name:'Ana'}],selectedProfile:'ana',
  onAction:async()=>({enabled:true,capabilities:{chat:true},conversations:[chat]})});
 t.after(()=>{ui.destroy();dom.window.close();delete globalThis.window;delete globalThis.document;});
 await tick();ui.show('chat',{conversationId:chat.id,focus:false});await tick();
 const rows=[...document.querySelectorAll('.oa-message')].map(node=>node.textContent);
 assert.equal(rows.length,11);
 assert.doesNotMatch(rows[0],/Modelo/);
 assert.match(rows[1],/openrouter.*vendor\/second.*diverge.*openai.*first.*não confirmado/i);
 assert.match(rows[2],/openai.*first.*coincide/i);
 assert.match(rows[3],/Modelo não confirmado.*openai.*first/i);
 assert.match(rows[4],/Respondeu: openai \/ other\. Escolha indisponível para comparação\. Uso do modelo escolhido não confirmado\./);
 assert.doesNotMatch(rows[4],/sem escolha|coincide|diverge/i);
 assert.match(rows[5],/Modelo não confirmado/);
 assert.match(rows[6],/openrouter.*first.*diverge/i);
 assert.match(rows[7],/openai.*first.*coincide.*padrão.*agente/i);
 assert.match(rows[8],/openrouter.*second.*diverge.*padrão.*agente.*openai.*first.*não confirmado/i);
 assert.match(rows[9],/Modelo não confirmado.*padrão.*agente.*openai.*first/i);
 assert.doesNotMatch(rows[10],/openrouter|openai/);
 assert.doesNotMatch(rows.join(''),/later/);
});

const item={id:'work-1',revision:1,title:'Revisar plano',description:'Briefing',expected_delivery:'Documento',assignee_profile_id:'sales',due_at:null,status:'todo',execution:{state:'unscheduled'}};
const action={result_id:'run-1',work_id:item.id,action:'create',state:'created',item};

test('rascunho e foco sobrevivem ao polling e atualização usa revisão',async()=>{
 const dom=new JSDOM('<div id="host"></div>'),calls=[];const doc=dom.window.document;
 const cards=createChatWorkActions({document:doc,request:async(kind,payload)=>{calls.push({kind,payload});return {item:{...item,...payload.body,revision:2}};}});
 cards.attach(doc.querySelector('#host'));cards.update([action],{canWrite:true,availableProfiles:[{id:'sales',name:'Vendas'}]});
 assert.match(doc.body.textContent,/Vendas/);doc.querySelector('[data-work-action="edit"]').click();
 const description=doc.querySelector('[data-field="description"]');description.value='Meu rascunho';description.dispatchEvent(new dom.window.Event('input',{bubbles:true}));description.focus();description.setSelectionRange(3,3);
 cards.prepare();doc.querySelector('#host').innerHTML='';cards.attach(doc.querySelector('#host'));cards.update([action],{canWrite:true});
 assert.equal(doc.querySelector('[data-field="description"]').value,'Meu rascunho');assert.equal(doc.activeElement.dataset.field,'description');assert.equal(doc.activeElement.selectionStart,3);
 doc.querySelector('[data-work-action="save"]').click();await tick();assert.equal(calls[0].kind,'work_update');assert.equal(calls[0].payload.body.expected_revision,1);assert.equal(calls[0].payload.body.description,'Meu rascunho');assert.ok(calls[0].payload.body.idempotency_key);assert.match(doc.body.textContent,/Tarefa atualizada/);
});

test('falha preserva tentativa e reusa chave; humano não executa',async()=>{
 const dom=new JSDOM('<div id="host"></div>'),calls=[];const doc=dom.window.document;const cards=createChatWorkActions({document:doc,request:async(kind,payload)=>{calls.push(payload);if(calls.length===1)throw Error('offline');return {item:{...item,revision:2,execution:{state:'queued'}}};}});
 cards.attach(doc.querySelector('#host'));cards.update([action],{canWrite:true});doc.querySelector('[data-work-action="run"]').click();await tick();doc.querySelector('[data-work-action="retry"]').click();await tick();assert.equal(calls[0].body.idempotency_key,calls[1].body.idempotency_key);assert.equal(calls[0].body.action,'run_now');
 cards.update([{...action,item:{...item,revision:3,assignee_profile_id:null}}],{canWrite:true});assert.equal(doc.querySelector('[data-work-action="run"]'),null);assert.equal(doc.querySelector('[data-work-action="schedule"]'),null);
});

test('mudança concorrente bloqueia gravação e preserva rascunho',()=>{
 const dom=new JSDOM('<div id="host"></div>'),doc=dom.window.document;const cards=createChatWorkActions({document:doc,request:async()=>{throw Error('unexpected');}});cards.attach(doc.querySelector('#host'));cards.update([action],{canWrite:true});doc.querySelector('[data-work-action="edit"]').click();const title=doc.querySelector('[data-field="title"]');title.value='Novo título';title.dispatchEvent(new dom.window.Event('input',{bubbles:true}));cards.update([{...action,item:{...item,revision:2,title:'Outra versão'}}],{canWrite:true});assert.equal(doc.querySelector('[data-field="title"]').value,'Novo título');assert.equal(doc.querySelector('[data-work-action="save"]').disabled,true);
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
 assert.match(doc.body.textContent,/Reagendar/);const start=doc.querySelector('[data-field="execute_at"]');start.value='2030-01-02T09:00';start.dispatchEvent(new dom.window.Event('input',{bubbles:true}));doc.querySelector('[data-work-action="schedule"]').click();await tick();assert.equal(calls[0].body.action,'schedule');assert.equal(calls[0].body.expected_revision,1);
 doc.querySelector('[data-work-action="cancel-execution"]').click();await tick();assert.equal(calls[1].body.action,'cancel');assert.equal(calls[1].body.expected_revision,2);assert.equal('timezone' in calls[1].body,false);assert.match(doc.body.textContent,/Execução cancelada/);
});

test('traduz erro do servidor sem mostrar código interno',()=>{
 const dom=new JSDOM('<div id="host"></div>'),doc=dom.window.document,cards=createChatWorkActions({document:doc,request:async()=>{}});cards.attach(doc.querySelector('#host'));cards.update([{result_id:'run-3',action:'create',state:'failed',work_id:null,item:null,error:'operator_required'}],{canWrite:true});assert.match(doc.body.textContent,/apenas consultar/);assert.doesNotMatch(doc.body.textContent,/operator_required/);
});

test('entrega do chat fica disponível para revisão sem confundir conclusão humana',()=>{
 const dom=new JSDOM('<div id="host"></div>'),doc=dom.window.document,cards=createChatWorkActions({document:doc,request:async()=>{}});cards.attach(doc.querySelector('#host'));cards.update([{...action,state:'completed',item:{...item,status:'waiting',result_id:'run-delivery',outcome:'Briefing concluído na própria conversa.'}}],{canWrite:true});assert.match(doc.body.textContent,/Entrega pronta para revisar/);assert.match(doc.body.textContent,/Entrega nesta conversa/);assert.equal(doc.querySelector('.cwa-result p').textContent,'Briefing concluído na própria conversa.');assert.doesNotMatch(doc.body.textContent,/Tarefa concluída/);
});

test('uma conversa iniciada antes da mudança de uma regra oficial avisa; a nova não',async t=>{
 const dom=new JSDOM('<main></main>'),asked=[];
 globalThis.window=dom.window;globalThis.document=window.document;
 const chat=(id,created_at)=>({id,kind:'chat',title:id,profile_ids:['ana'],status:'completed',created_at,messages:[{id:id+'m',role:'user',text:'Pedido'}],runs:[]});
 const conversations=[chat('antiga','2026-12-26T10:00:00Z'),chat('nova','2026-12-26T12:00:00Z')];
 const ui=mountOfficeActions(document.querySelector('main'),{profiles:[{id:'ana',name:'Ana'}],selectedProfile:'ana',
  onRules:async profile=>{asked.push(profile);return '2026-12-26T11:00:00.123456+00:00'},onAction:async()=>({enabled:true,capabilities:{chat:true},conversations})});
 t.after(()=>{ui.destroy();dom.window.close();delete globalThis.window;delete globalThis.document;});
 await tick();ui.show('chat',{conversationId:'antiga',focus:false});await tick();await tick();
 assert.match(document.querySelector('.oa-live-support').textContent,/regra oficial de Ana mudou.*comece uma nova conversa/);
 assert.equal(document.querySelector('.oa-live-support').nextElementSibling,document.querySelector('.oa-compose'),'right above the message field, outside the scroll');
 ui.show('chat',{conversationId:'nova',focus:false});await tick();
 assert.doesNotMatch(document.body.textContent,/regra oficial/);
 assert.deepEqual(asked,['ana'],'one question per agent, not per conversation');
});

test('nova conversa continua com o agente da conversa aberta, e o aviso some depois do envio',async t=>{
 const dom=new JSDOM('<main></main>'),sent=[];
 globalThis.window=dom.window;globalThis.document=window.document;
 const chat={id:'c1',kind:'chat',title:'Com Bia',profile_ids:['bia'],status:'completed',created_at:'2026-12-26T10:00:00Z',messages:[{id:'m',role:'user',text:'Pedido'}],runs:[]};
 const ui=mountOfficeActions(document.querySelector('main'),{profiles:[{id:'ana',name:'Ana'},{id:'bia',name:'Bia'}],selectedProfile:'ana',
  onAction:async(action,payload)=>{if(action==='create')sent.push(payload);return {enabled:true,capabilities:{chat:true},conversations:[chat]};}});
 t.after(()=>{ui.destroy();dom.window.close();delete globalThis.window;delete globalThis.document;});
 await tick();ui.show('chat',{conversationId:'c1',focus:false});await tick();
 const send=async()=>{
  const text=document.querySelector('#oa-prompt');text.value='Oi';text.dispatchEvent(new window.Event('input',{bubbles:true}));
  document.querySelector('.oa-compose').dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true}));await tick();await tick();
 };
 document.querySelector('[data-oa="new"]').click();await send();
 assert.deepEqual(sent.map(p=>p.profile_ids),[['bia']]);
 document.querySelector('[data-agent-new="ana"]').click();assert.match(document.body.textContent,/Nova conversa com Ana/);
 await send();assert.deepEqual(sent[1].profile_ids,['ana']);assert.doesNotMatch(document.body.textContent,/Nova conversa com Ana/);
});
