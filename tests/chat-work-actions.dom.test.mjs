import test from 'node:test';
import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';
import {createChatWorkActions,placeWork} from '../dist/chat-work-actions.js';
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

const item={id:'work-1',revision:1,title:'Revisar plano',description:'Reunir os números do mês.',expected_delivery:'Documento',assignee_profile_id:'sales',due_at:null,status:'todo',execution:{state:'unscheduled'}};
const action={result_id:'run-1',work_id:item.id,action:'create',state:'created',item,delivery:null};
const delivery={id:'d1',version:1,profile_id:'sales',created_at:'2026-12-30T12:05:00Z',approved:false,approved_by_you:false,can_approve:true,can_adjust:true,adjustment:null};
const waiting={...item,revision:4,status:'waiting',execution:{state:'completed',run_id:'r9',conversation_id:'c9'}};
/** One card on its own. `answer` stands for the server. */
function card(answer=async()=>({item}),options={}){
 const dom=new JSDOM('<div id="host"></div>',{url:'https://doers.test/'}),doc=dom.window.document,calls=[];
 const cards=createChatWorkActions({document:doc,request:async(kind,payload)=>{calls.push([kind,payload]);return answer(kind,payload,calls.length);},...options});
 cards.attach(doc.querySelector('#host'));
 const one=selector=>doc.querySelector(selector),button=name=>one(`[data-work-action="${name}"]`);
 return {dom,doc,calls,cards,one,button,buttons:()=>[...doc.querySelectorAll('.cwa-row .cwa-buttons button')].map(el=>el.textContent),line:()=>one('.cwa-row small').textContent,
  show:(change={},more={})=>cards.update([{...action,...change}],{canWrite:true,availableProfiles:[{id:'sales',name:'Snoop'}],...more}),
  press:async name=>{button(name).click();await tick();await tick();},type:(field,value)=>{const el=one(`[data-field="${field}"]`);el.value=value;el.dispatchEvent(new dom.window.Event('input',{bubbles:true}));return el;},
  submit:async()=>{one('.cwa-form').dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));await tick();await tick();}};
}

test('cada situação tem os seus botões, e uma entrega pronta nunca oferece começar de novo',()=>{
 const ui=card(),cases=[
  [{},'Por começar',['Executar agora','Agendar']],
  [{item:{...item,execution:{state:'pending',execute_at:'2020-01-01T12:00:00Z'}}},'Na fila',['Acompanhar','Cancelar']],
  [{item:{...item,status:'in_progress',execution:{state:'running'}}},'Em andamento',['Acompanhar','Cancelar']],
  [{item:{...item,execution:{state:'stopping'}}},'Interrompendo',['Acompanhar']],
  [{item:{...item,execution:{state:'waiting_for_approval'}}},'Precisa da sua decisão',['Ver pedido','Cancelar']],
  [{item:waiting,delivery},'Entrega pronta para revisar',['Ver entrega','Aprovar','Pedir ajuste']],
  [{state:'completed',item:{...item,status:'waiting',result_id:'run-1'},delivery},'Entrega pronta para revisar',['Ver entrega','Aprovar','Pedir ajuste']],
  [{item:{...waiting,status:'completed'},delivery:{...delivery,approved:true,approved_by_you:true}},'Aprovada por você',['Ver entrega']],
  [{item:{...waiting,status:'completed'},delivery:{...delivery,approved:true}},'Aprovada',['Ver entrega']],
  [{item:{...waiting,status:'completed'},delivery},'Concluída',['Ver entrega']],
  [{item:{...item,status:'waiting',execution:{state:'failed'}}},'Falhou',['Tentar de novo','Ver o que houve']],
  [{item:{...item,execution:{state:'cancelled'}}},'Execução cancelada',['Executar agora','Agendar']],
  [{item:{...item,status:'cancelled'}},'Cancelada',['Ver tarefa']],
  [{item:{...item,assignee_profile_id:null,assignee_name:'Diego'}},'Por começar',['Ver tarefa']],
 ];
 let revision=10;
 for(const [change,label,buttons] of cases){
  ui.show({...change,...(change.item?{item:{...change.item,revision:++revision}}:{})});
  assert.match(ui.line(),new RegExp('^'+label+' · '),label);assert.deepEqual(ui.buttons(),buttons,label);
 }
 assert.match(ui.line(),/Diego$/);assert.equal(ui.doc.querySelectorAll('.cwa-card').length,1);
});

test('quem só consulta vê a situação e a entrega, sem botões que mudam a tarefa',()=>{
 const ui=card();ui.show({item:waiting,delivery},{canWrite:false});assert.deepEqual(ui.buttons(),['Ver entrega']);
 ui.show({item:{...item,revision:9,status:'waiting',execution:{state:'failed'}}},{canWrite:false});assert.deepEqual(ui.buttons(),['Ver o que houve']);
});

test('aprovar conclui a tarefa pela entrega mostrada',async()=>{
 const ui=card(async()=>({item:{...waiting,revision:5,status:'completed'},approval:{}}));ui.show({item:waiting,delivery});await ui.press('approve');
 const [[kind,sent]]=ui.calls;assert.equal(kind,'work_approve');assert.deepEqual([sent.work_id,sent.delivery_id,sent.body.expected_revision],['work-1','d1',4]);assert.ok(sent.body.idempotency_key);
 assert.match(ui.line(),/^Aprovada por você/);assert.deepEqual(ui.buttons(),['Ver entrega']);
 // An answer that was on its way when the person approved never brings the old situation back.
 ui.show({item:waiting,delivery});assert.match(ui.line(),/^Aprovada por você/);
});

test('o ajuste vai para o agente com o que mudar, e o texto sobrevive às atualizações',async()=>{
 const ui=card(async()=>({item:{...waiting,revision:5,execution:{state:'pending'}},comment:{}}));ui.show({item:waiting,delivery});await ui.press('adjust');
 assert.match(ui.one('.cwa-form').textContent,/O que mudar\?.*Enviar para Snoop/);assert.equal(ui.doc.activeElement.dataset.field,'note');
 const field=ui.type('note','Troque o título');field.setSelectionRange(3,3);
 ui.cards.prepare();ui.one('#host').innerHTML='';ui.cards.attach(ui.one('#host'));ui.show({item:waiting,delivery});
 assert.equal(ui.one('[data-field="note"]'),field,'the field is the same element');assert.deepEqual([ui.doc.activeElement===field,field.selectionStart,field.value],[true,3,'Troque o título']);
 await ui.submit();const [[kind,sent]]=ui.calls;assert.equal(kind,'work_comment');
 assert.deepEqual([sent.body.text,sent.body.mentions,sent.body.delivery_id,sent.body.expected_revision],['@sales Troque o título',['sales'],'d1',4]);
 assert.match(ui.line(),/^Na fila/);assert.equal(ui.one('.cwa-form'),null);
});

test('um pedido vazio não sai, e Esc fecha o campo sem perder o texto',async()=>{
 const ui=card();ui.show({item:waiting,delivery});await ui.press('adjust');await ui.submit();assert.equal(ui.calls.length,0);assert.match(ui.one('[role="alert"]').textContent,/Escreva o que precisa mudar/);
 ui.type('note','Meio').dispatchEvent(new ui.dom.window.KeyboardEvent('keydown',{key:'Escape',bubbles:true,cancelable:true}));assert.equal(ui.one('.cwa-form'),null);await ui.press('adjust');assert.equal(ui.one('[data-field="note"]').value,'Meio');
});

test('sem resposta do servidor, o mesmo pedido é repetido uma vez só',async()=>{
 const ui=card(async(kind,payload,count)=>{if(count===1)throw Error('offline');return {item:{...item,revision:2,execution:{state:'queued'}}};});ui.show();await ui.press('run');
 assert.match(ui.one('[role="alert"]').textContent,/Não deu para confirmar/);assert.equal(ui.button('run').disabled,true);
 await ui.press('again');assert.equal(ui.calls[0][1].body.idempotency_key,ui.calls[1][1].body.idempotency_key);assert.equal(ui.calls[0][1].body.action,'run_now');assert.match(ui.line(),/^Na fila/);
});

test('voltar depois de um envio sem resposta não trava os botões',async()=>{
 const ui=card(async(kind,payload,count)=>{if(count===1)throw Error('offline');return {item:{...waiting,revision:5,execution:{state:'pending'}}};});ui.show({item:waiting,delivery});await ui.press('adjust');ui.type('note','Troque');await ui.submit();
 await ui.press('close-form');assert.ok(ui.button('again'),'the same request can still be sent');await ui.press('again');assert.equal(ui.calls[0][1].body.idempotency_key,ui.calls[1][1].body.idempotency_key);assert.match(ui.line(),/^Na fila/);
});

test('com a entrega aberta embaixo, só dá para aprovar a versão que está na tela',async()=>{
 let latest={...delivery,text:'Versão um'},release=null;
 const ui=card(async kind=>{if(kind!=='work_deliveries')return {item:{...waiting,revision:9,status:'completed'}};if(release)await release;return {deliveries:[latest],capabilities:{approve_delivery:true,request_revision:true}};});
 ui.show({item:waiting,delivery});await ui.press('see');assert.match(ui.one('.cwa-detail').textContent,/Versão um/);assert.equal(ui.button('approve').disabled,false);
 let go;release=new Promise(resolve=>{go=resolve;});latest={...delivery,id:'d2',version:2,text:'Versão dois'};ui.show({item:{...waiting,revision:8},delivery:{...delivery,id:'d2',version:2}});
 assert.equal(ui.button('approve').disabled,true,'the new version is not on the screen yet');assert.equal(ui.button('adjust').disabled,true);
 go();await tick();await tick();assert.match(ui.one('.cwa-detail').textContent,/Versão dois/);await ui.press('approve');assert.equal(ui.calls.at(-2)[0]==='work_approve'?ui.calls.at(-2)[1].delivery_id:ui.calls.at(-1)[1].delivery_id,'d2');ui.cards.destroy();
});

test('uma leitura que falha é refeita, e uma versão mais nova pede a conversa de novo',async t=>{
 t.mock.timers.enable({apis:['setTimeout']});const rest=async()=>{for(let i=0;i<20;i++)await Promise.resolve();};let fail=false,latest={...delivery,text:'Versão um'},read=0;
 const ui=card(async()=>{if(fail)throw Error('offline');return {deliveries:[latest],capabilities:{approve_delivery:true,request_revision:true}};},{onRefresh:()=>read++});Object.defineProperty(ui.doc,'hidden',{value:false});
 ui.show({item:waiting,delivery});ui.button('see').click();await rest();assert.equal(ui.button('approve').disabled,false);assert.equal(read,0);
 fail=true;latest={...delivery,id:'d2',version:2,text:'Versão dois'};const next={item:{...waiting,revision:8},delivery:{...delivery,id:'d2',version:2}};ui.show(next);await rest();assert.equal(ui.button('approve').disabled,true);
 fail=false;t.mock.timers.tick(4000);await rest();assert.match(ui.one('.cwa-detail').textContent,/Versão dois/);assert.equal(ui.button('approve').disabled,false);
 latest={...delivery,id:'d3',version:3,text:'Versão três'};ui.button('see').click();ui.button('see').click();await rest();assert.equal(ui.button('approve').disabled,true);assert.equal(read,1,'the conversation is asked for what it does not know yet');
 ui.show({item:{...waiting,revision:12},delivery:{...delivery,id:'d3',version:3}});await rest();assert.equal(ui.button('approve').disabled,false);ui.cards.destroy();
});

test('depois de um envio sem resposta, o texto não muda até o mesmo pedido ser confirmado',async()=>{
 const ui=card(async()=>{throw Error('offline');});ui.show({item:waiting,delivery});await ui.press('adjust');ui.type('note','Primeiro');await ui.submit();
 assert.equal(ui.one('[data-field="note"]').disabled,true);assert.equal(ui.button('send-adjust').disabled,true);assert.equal(ui.button('close-form').disabled,false);assert.ok(ui.button('again'));
});

test('uma tarefa com entrega que falhou fora de um ajuste nunca recomeça do zero',()=>{
 const ui=card();ui.show({item:{...waiting,execution:{state:'failed'}},delivery});assert.match(ui.line(),/^Falhou/);assert.deepEqual(ui.buttons(),['Pedir ajuste','Ver o que houve','Ver entrega']);
});

test('uma recusa que não passa com o tempo diz o motivo, e a decisão de outra pessoa não é pedida aqui',async()=>{
 const ui=card(async()=>{throw Object.assign(Error('Escolha um agente responsável.'),{status:409,code:'work_execution_profile_required'});});ui.show();await ui.press('run');assert.match(ui.one('[role="alert"]').textContent,/Escolha um agente responsável/);
 ui.show({item:{...item,revision:2,execution:{state:'waiting_for_approval',conversation_private:true}}});assert.match(ui.line(),/^Esperando a decisão de quem pediu/);assert.deepEqual(ui.buttons(),['Acompanhar','Cancelar']);
});

test('uma tarefa que mudou enquanto isso explica e mostra a versão nova',async()=>{
 let read=0;const ui=card(async()=>{throw Object.assign(Error('x'),{status:409,code:'work_revision_conflict'});},{onRefresh:()=>read++});ui.show({item:waiting,delivery});await ui.press('approve');
 assert.match(ui.one('[role="alert"]').textContent,/A tarefa mudou/);assert.equal(ui.one('[data-work-action="again"]'),null);assert.equal(read,1);
});

test('agendar pede um dia que ainda não passou, muda o horário e cancela',async()=>{
 const later={...item,revision:2,execution:{state:'pending',execute_at:'2099-01-02T12:00:00.000Z'}};
 const ui=card(async(kind,payload)=>({item:payload.body.action==='cancel'?{...item,revision:4,execution:{state:'cancelled'}}:{...later,revision:payload.body.expected_revision+1}}));ui.show();await ui.press('schedule');
 ui.type('when','2020-01-01T09:00');await ui.submit();assert.equal(ui.calls.length,0);assert.match(ui.one('[role="alert"]').textContent,/ainda não passaram/);
 ui.type('when','2099-01-02T09:00');await ui.submit();assert.deepEqual([ui.calls[0][1].body.action,ui.calls[0][1].body.execute_at,ui.calls[0][1].body.timezone],['schedule','2099-01-02T12:00:00.000Z','America/Sao_Paulo']);
 assert.match(ui.line(),/^Começa 02\/01\/2099 às 09:00/);assert.deepEqual(ui.buttons(),['Executar agora','Mudar horário','Cancelar']);
 await ui.press('cancel');assert.equal(ui.calls[1][1].body.action,'cancel');assert.equal('timezone' in ui.calls[1][1].body,false);assert.match(ui.line(),/^Execução cancelada/);
});

test('uma falha diz o motivo em uma frase, e um ajuste que falhou é pedido de novo com as mesmas palavras',async()=>{
 const failed={...item,status:'waiting',revision:6,execution:{state:'failed',error:'work_execution_output_missing'}};
 const ui=card(async()=>({item:{...failed,revision:7,execution:{state:'pending'}}}));ui.show({item:failed});await ui.press('why');assert.match(ui.one('.cwa-why').textContent,/sem escrever uma resposta/);assert.doesNotMatch(ui.doc.body.textContent,/work_execution/);
 ui.show({item:failed,delivery:{...delivery,adjustment:{text:'@sales Troque o título',profile_id:'sales'}}});assert.match(ui.line(),/^O ajuste não foi concluído/);
 await ui.press('retry');const [[kind,sent]]=ui.calls;assert.equal(kind,'work_comment');assert.deepEqual([sent.body.text,sent.body.mentions],['@sales Troque o título',['sales']]);
});

test('sem espaço ao lado, a entrega e as etapas abrem embaixo da linha',async()=>{
 const running={...item,revision:2,status:'in_progress',execution:{state:'running',run_id:'r9',conversation_id:'c9'}};let state=running;
 const answers={work_deliveries:()=>state===running?{deliveries:[]}:{deliveries:[{...delivery,text:'Receita <b>120</b>',attachments:[{id:'f1',name:'plano.pdf',mime_type:'application/pdf'}]}],capabilities:{approve_delivery:true,request_revision:true}},get:()=>({conversations:[{id:'c9',runs:[{id:'r9',status:'running',activity:[{seq:1,kind:'tool_started',label:'Lendo arquivos'},{seq:2,kind:'tool_completed',label:'Etapa técnica concluída'},{seq:3,kind:'tool_started',label:'Escrevendo'}]}]}]})};
 const ui=card(async kind=>answers[kind]());ui.show({item:running});await ui.press('follow');
 assert.deepEqual([...ui.doc.querySelectorAll('.tw-steps li')].map(el=>el.textContent),['Lendo arquivos','Escrevendo']);assert.match(ui.one('.cwa-detail').textContent,/Reunir os números do mês/);
 state=waiting;ui.show({item:waiting,delivery});await tick();await tick();assert.match(ui.one('.cwa-detail').textContent,/Receita <b>120<\/b>/);assert.ok(ui.one('[data-media-preview="f1"]'));assert.deepEqual(ui.cards.filesOf('f1').work_id,'work-1');
 assert.equal(ui.one('.cwa-full').getAttribute('href'),'#work/tasks/work-1');ui.cards.destroy();
});

test('uma tarefa recusada diz o motivo sem mostrar código interno',()=>{
 const ui=card();ui.show({result_id:'run-3',work_id:null,item:null,state:'failed',error:'operator_required'});assert.match(ui.doc.body.textContent,/apenas consultar/);assert.doesNotMatch(ui.doc.body.textContent,/operator_required/);
});

test('a linha fica onde a entrega chegou; o que espera a pessoa fica no fim',()=>{
 const messages=[{role:'user',created_at:'2026-12-30T12:00:00Z'},{role:'assistant',run_id:'run-1',created_at:'2026-12-30T12:01:00Z'},{role:'user',created_at:'2026-12-30T12:02:00Z'},{role:'assistant',run_id:'run-2',created_at:'2026-12-30T12:03:00Z'},{role:'user',created_at:'2026-12-30T12:10:00Z'}];
 const at=(change,list=messages,more)=>placeWork([{...action,...change}],list,{more}).get('work:work-1');
 assert.equal(at({}),1,'where it was asked');assert.equal(at({item:waiting,delivery}),3,'after what was said before the delivery arrived');
 assert.equal(at({item:waiting,delivery:{...delivery,created_at:'2026-12-30T12:00:59Z'}}),1);
 assert.equal(at({item:{...item,status:'waiting',execution:{state:'failed'}}}),'end');assert.equal(at({item:{...item,execution:{state:'waiting_for_approval'}}}),'end');
 assert.equal(at({},messages.slice(2),true),'hidden','it comes back with the older messages');assert.equal(at({item:{...item,execution:{state:'running'}}},messages.slice(2),true),'end');
});

test('na conversa, a linha entra depois da resposta e não volta para o fim',async t=>{
 const dom=new JSDOM('<main></main>',{url:'https://doers.test/'});globalThis.window=dom.window;globalThis.document=window.document;
 const said=(id,role,minute,run_id)=>({id,role,profile_id:role==='user'?null:'sales',run_id,text:'Texto '+id,created_at:`2026-12-30T12:0${minute}:00Z`});
 const chat={id:'c1',kind:'chat',title:'Plano',profile_ids:['sales'],status:'completed',created_at:'2026-12-30T12:00:00Z',messages:[said('a','user',0),said('b','assistant',1,'run-1'),said('c','user',6),said('d','assistant',7,'run-2')],runs:[],work_actions:[{...action,state:'completed',item:{...waiting,result_id:'run-1',execution:{state:'unscheduled'}},delivery:{...delivery,created_at:'2026-12-30T12:01:00Z'}}]};
 const ui=mountOfficeActions(document.querySelector('main'),{profiles:[{id:'sales',name:'Snoop'}],selectedProfile:'sales',onAction:async()=>({enabled:true,capabilities:{chat:true},conversations:[structuredClone(chat)]})});
 t.after(()=>{ui.destroy();dom.window.close();delete globalThis.window;delete globalThis.document;});
 await tick();ui.show('chat',{conversationId:chat.id,focus:false});await tick();
 const row=document.querySelector('.cwa-card');assert.equal(row.parentElement.previousElementSibling.textContent.includes('Texto b'),true);assert.equal(row.parentElement.nextElementSibling.textContent.includes('Texto c'),true);
 chat.messages.push(said('e','user',9));ui.show('chat',{conversationId:chat.id,focus:false});await tick();await tick();
 assert.equal(document.querySelector('.cwa-card'),row);assert.equal(document.querySelectorAll('.cwa-card').length,1);assert.equal(row.isConnected,true);
});

test('no Office, o arquivo da entrega aberta fica no lugar quando a conversa cresce',async t=>{
 const dom=new JSDOM('<main></main>',{url:'https://doers.test/'});globalThis.window=dom.window;globalThis.document=window.document;
 const file={id:'f1',name:'plano.pdf',mime_type:'application/pdf',size_bytes:9},said=(id,role,minute,run_id)=>({id,role,profile_id:role==='user'?null:'sales',run_id,text:'Texto '+id,created_at:`2026-12-30T12:0${minute}:00Z`,attachments:id==='b'?[file]:[]});
 const chat={id:'c1',kind:'chat',title:'Plano',profile_ids:['sales'],status:'completed',created_at:'2026-12-30T12:00:00Z',messages:[said('a','user',0),said('b','assistant',1,'run-1')],runs:[],work_actions:[{...action,state:'completed',item:{...waiting,execution:{state:'unscheduled'}},delivery}]};
 const ui=mountOfficeActions(document.querySelector('main'),{profiles:[{id:'sales',name:'Snoop'}],selectedProfile:'sales',onAction:async kind=>kind==='work_deliveries'?{deliveries:[{...delivery,text:'x',attachments:[file]}],capabilities:{}}:{enabled:true,capabilities:{chat:true,media:true},conversations:[structuredClone(chat)]}});
 t.after(()=>{ui.destroy();dom.window.close();delete globalThis.window;delete globalThis.document;});const rest=async()=>{for(let i=0;i<6;i++)await tick();};
 await rest();ui.show('chat',{conversationId:'c1',focus:false});await rest();document.querySelector('[data-work-action="see"]').click();await rest();
 const places=()=>['.cwa-detail','.oa-message'].map(where=>document.querySelectorAll(where+' .oa-media-attachment').length);assert.deepEqual(places(),[1,1]);
 chat.messages.push(said('e','user',9));ui.show('chat',{conversationId:'c1',focus:false});await rest();assert.deepEqual(places(),[1,1]);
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
