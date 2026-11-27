import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mountPanelAssistant,validatePanelProposal} from '../dist/panel-assistant.js';
import {USER_CONTEXT_MARKER} from '../dist/message-content.js';
const {JSDOM} = await import(process.env.DOERS_UI_DOM_MODULE || 'jsdom');
const flush = async () => {for (let index=0;index<35;index++) await Promise.resolve();};
const context = extra => ({key:'agent:clara',title:'Personalização',screen:'team',profile_id:'clara',profile_name:'Clara',revision:'r1',data:{name:'Clara',scope:{organization_id:'org-a',parent_id:'parent-a',profile_id:'clara'}},actions:['profile_update'],suggestions:['Melhore a função de Clara'],...extra});
const thread = extra => ({id:'panel-1',kind:'chat',purpose:'panel_assistant',profile_ids:['default'],messages:[],runs:[],status:'completed',panel_proposal:null,...extra});
const snapshot = conversation => ({enabled:true,capabilities:{chat:true},conversation_id:conversation.id,conversations:[{id:'unrelated-newer',kind:'chat',purpose:'chat',profile_ids:['default'],messages:[{role:'assistant',text:'NEVER_ADOPT'}]},conversation]});
const proposal = {kind:'profile_update',values:{name:'Clara',role:'Organizar as tarefas',soul:'Priorize e confirme alterações.'}};

function fixture(t,options = {}) {
  const dom = new JSDOM('<main id="host"></main><p>PRIVATE_DOM_ONLY</p>',{url:'https://doers.test'}), host = dom.window.document.querySelector('main');
  const realSet = globalThis.setTimeout, realClear = globalThis.clearTimeout, timers = new Map(); let timerId=0;
  globalThis.setTimeout = (fn,delay) => {timers.set(++timerId,{fn,delay}); return timerId;};
  globalThis.clearTimeout = id => timers.delete(id);
  const calls=[], applied=[]; let current = thread();
  const ui=mountPanelAssistant(host,{request:async (action,payload,options) => {calls.push({action,payload,options}); return snapshot(current);},onApply:async (...args) => {applied.push(args); return {message:'Alteração salva.'};},...options});
  const $ = selector => host.querySelector(selector);
  const input = value => {$('textarea').value=value; $('textarea').dispatchEvent(new dom.window.Event('input',{bubbles:true}));};
  const submit = () => $('form').dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));
  const poll = async () => {const entry=[...timers].find(([,timer]) => timer.delay===2000); assert(entry,'busy conversation polls every two seconds'); timers.delete(entry[0]); entry[1].fn(); await flush();};
  t.after(() => {ui.destroy(); dom.window.close(); globalThis.setTimeout=realSet; globalThis.clearTimeout=realClear;});
  return {ui,host,dom,$,calls,applied,timers,input,submit,poll,setCurrent:value => {current=value;}};
}

test('mount/open/context/suggestions are inert; first explicit send creates a dedicated default thread',async t => {
  const f=fixture(t); f.ui.setContext(context()); assert.equal(f.calls.length,0); assert(f.$('.pa-drawer').hidden);
  f.$('[data-pa="open"]').click(); assert.equal(f.calls.length,0); assert(f.dom.window.document.body.classList.contains('panel-assistant-open'));
  assert(f.$('.agent-portrait')); assert.equal(f.$('.pa-launcher').getAttribute('aria-expanded'),'true');
  f.$('[data-pa-suggestion]').click(); assert.equal(f.calls.length,0); assert.equal(f.$('textarea').value,'Melhore a função de Clara');
  f.$('textarea').dispatchEvent(new f.dom.window.KeyboardEvent('keydown',{key:'Enter',shiftKey:true,bubbles:true,cancelable:true})); await flush(); assert.equal(f.calls.length,0);
  f.submit(); await flush(); const sent=f.calls[0];
  assert.equal(sent.action,'create'); assert.equal(sent.payload.title,'Assistente Steve'); assert.equal(sent.payload.purpose,'panel_assistant'); assert.equal(sent.payload.kind,'chat'); assert.deepEqual(sent.payload.profile_ids,['default']);
  assert.match(sent.payload.idempotency_key,/^[\da-f-]{36}$/); assert(!sent.payload.message.includes('PRIVATE_DOM_ONLY')); assert(!f.host.textContent.includes('NEVER_ADOPT'));
  const envelope=JSON.parse(sent.payload.message.split(USER_CONTEXT_MARKER)[1]); assert.equal(envelope.reference.kind,'panel_assistant'); const attached=JSON.parse(envelope.excerpt); assert.equal(attached.profile_id,'clara'); assert.equal(attached.data.scope.organization_id,'org-a');
  f.setCurrent(thread({messages:[{role:'user',text:sent.payload.message}]}));
  f.ui.close(); assert(!f.dom.window.document.body.classList.contains('panel-assistant-open')); f.ui.open(); await flush();
  assert.equal(f.calls.at(-1).action,'get'); assert(f.$('.message-context'),'user context is a readable disclosure');
  f.input('Outra pergunta'); f.submit(); await flush(); assert.equal(f.calls.at(-1).action,'message'); assert.equal(f.calls.at(-1).payload.conversation_id,'panel-1');
});

test('a confirmed non-default principal receives the dedicated help thread',async t => {
 const f=fixture(t,{steve:{id:'ana',name:'Ana'}}); // Legacy default remains only because the test has not declared a principal.
 f.ui.destroy();
 const host=f.host, calls=[];
 const ui=mountPanelAssistant(host,{steve:{id:'ana',name:'Ana'},primaryProfileId:'ana',request:async(action,payload)=>{calls.push({action,payload});const conversation={id:'ana-panel',kind:'chat',purpose:'panel_assistant',profile_ids:['ana'],messages:[],runs:[],status:'completed'};return {enabled:true,capabilities:{chat:true},conversation_id:conversation.id,conversations:[conversation]};}});
 t.after(()=>ui.destroy());
 ui.setContext(context());ui.open();host.querySelector('textarea').value='Ajude com esta tela.';host.querySelector('textarea').dispatchEvent(new f.dom.window.Event('input',{bubbles:true}));host.querySelector('form').dispatchEvent(new f.dom.window.Event('submit',{bubbles:true,cancelable:true}));await flush();
 assert.deepEqual(calls[0].payload.profile_ids,['ana']);assert.equal(calls[0].payload.title,'Assistente Ana');
});

test('integration help stages a draft and offers the live authorization link outside chat',async t => {
  const link='https://connect.composio.dev/link/ln_example';
  let available=true;
  const focused=context({screen:'integrations',title:'Gmail · Integrações',data:{...context().data,selected_item:{source:{kind:'integration',id:'gmail'}}}});
  const f=fixture(t,{authorizationLink:value=>available&&value.data.selected_item?.source.id==='gmail'?link:null});
  f.ui.open(focused,{suggestion:'Me ajude a conectar o Gmail.'});
  const authorize=f.$('[data-pa-authorize]');
  assert.equal(authorize.hidden,false);assert.equal(authorize.href,link);assert.equal(authorize.rel,'noopener noreferrer');
  assert.equal(f.$('textarea').value,'Me ajude a conectar o Gmail.');assert.equal(f.calls.length,0);
  f.input('Minha própria pergunta');
  f.ui.open(focused,{suggestion:'Sugestão atualizada'});
  assert.equal(f.$('textarea').value,'Minha própria pergunta');
  f.submit();await flush();
  assert.ok(!f.calls[0].payload.message.includes(link),'only the local action can see the link');
  available=false;
  assert.equal(authorize.dispatchEvent(new f.dom.window.MouseEvent('click',{bubbles:true,cancelable:true})),false);
  assert.equal(authorize.hidden,true);assert.equal(authorize.hasAttribute('href'),false);
  available=true;f.ui.setReadOnly(true);
  assert.equal(authorize.hidden,true);assert.equal(authorize.hasAttribute('href'),false);
  f.ui.setReadOnly(false);f.ui.setContext(context());
  assert.equal(authorize.hidden,true);
});

test('Steve previews public settings and opening the configuration editor requires explicit review',async t => {
  const kind='integration_configuration_prepare';
  const value={kind,values:{kind:'mcp',name:'Ferramentas da equipe',auth_type:'none',settings:{url:'https://mcp.acme.com/tools',transport:'streamable_http'}}};
  const integrationContext=context({screen:'integrations',title:'Integrações',actions:[kind]});
  const opened=[];
  const f=fixture(t,{onApply:async (proposal,scope)=>{opened.push({proposal,scope});return{message:'Configuração preparada para revisão.'};}});
  f.setCurrent(thread({panel_proposal:value}));
  f.ui.open(integrationContext);
  f.input('Quero usar as ferramentas da equipe.');f.submit();await flush();
  assert.equal(f.$('[data-pa="apply"]').textContent,'Revisar configuração');
  assert.match(f.$('.pa-proposal-card').textContent,/Ferramentas da equipe.*MCP.*Sem autenticação.*https:\/\/mcp\.acme\.com\/tools.*Streamable HTTP/);
  assert.match(f.$('.pa-proposal-card').textContent,/Informe as credenciais somente no formulário/);
  assert.equal(f.$('.pa-proposal-card a'),null);
  assert.equal(opened.length,0);
  f.$('[data-pa="apply"]').click();await flush();
  assert.deepEqual(opened,[{proposal:value,scope:integrationContext}]);
  assert.equal(f.calls.length,1);
  assert.match(f.host.textContent,/Configuração preparada para revisão/);
  assert.match(f.$('.pa-proposal-card').textContent,/salve para registrar a configuração/);
});

test('integration drafts reject secrets, nonpublic URLs and settings that do not match the editor',() => {
  const kind='integration_configuration_prepare';
  const values={kind:'api',name:'API da equipe',auth_type:'api_key',settings:{base_url:'https://api.acme.com/v1',header_name:'X-API-Key'}};
  const validate=changes=>validatePanelProposal({kind,values:{...values,...changes}});
  assert.deepEqual(validate({}),{kind,values});
  assert.deepEqual(validate({settings:{}})?.values.settings,{});
  for (const base_url of ['http://api.acme.com','https://owner:pass@api.acme.com','https://api.acme.com?q=1','https://api.acme.com/#','https://127.0.0.1','https://169.254.169.254','https://[::1]','https://localhost','https://api.localhost.com','https://server.home.arpa','https://api.acme.com:','https://api.acme.com/%2f']) {
    assert.equal(validate({settings:{base_url}}),null,base_url);
  }
  for (const changes of [{id:null},{credentials:{token:'secret'}},{name:' '},{name:'X'.repeat(121)},{name:'ghp_00000000000000000000'},
    {auth_type:'oauth2'},{auth_type:'unknown'},{kind:'unknown'},{kind:'oauth2',auth_type:'api_key',settings:{}},
    {kind:'mcp',auth_type:'basic',settings:{}},{kind:'mcp',auth_type:'none',settings:{transport:'stdio'}},
    {settings:{api_key:'secret'}},{settings:{other:''}},{settings:{header_name:'Cookie'}},{settings:{base_url:1}},{settings:[]},
    {kind:'oauth2',auth_type:'oauth2',settings:{client_id:'Bearer private-value'}}]) {
    assert.equal(validate(changes),null,JSON.stringify(changes));
  }
});

test('context and user message stay within 8k for escaped and oversized caller values',async t => {
  const f=fixture(t); f.ui.open(context({revision:'x'.repeat(20000),data:{name:'\u0001'.repeat(60000),nested:Array.from({length:300},() => ({value:'z'.repeat(10000)}))}}));
  f.input('x'.repeat(3001)); f.submit(); await flush(); assert.equal(f.calls.length,0);
  f.input('x'.repeat(3000)); f.submit(); await flush(); assert(f.calls[0].payload.message.length<=8000);
  const envelope=JSON.parse(f.calls[0].payload.message.split(USER_CONTEXT_MARKER)[1]); assert(JSON.stringify(envelope).length<=4900); assert.doesNotThrow(() => JSON.parse(envelope.excerpt));
});

test('Steve appearance refresh updates both portraits without resetting the draft, thread or focus',async t => {
  const f=fixture(t); f.ui.open(context()); f.input('Rascunho preservado'); f.$('textarea').focus();
  const signature=f.$('.agent-portrait').dataset.portraitSignature;
  f.ui.setAgent({appearance:{shirt:'#123456',hairstyle:'mohawk'}});
  const portraits=[...f.host.querySelectorAll('.pa-portrait .agent-portrait')]; assert.equal(portraits.length,2); assert.notEqual(portraits[0].dataset.portraitSignature,signature); assert.equal(portraits[0].dataset.portraitSignature,portraits[1].dataset.portraitSignature);
  const first=portraits[0]; f.ui.setAgent({appearance:{shirt:'#123456',hairstyle:'mohawk'}}); assert.equal(f.$('.agent-portrait'),first,'same appearance keeps hydrated portrait nodes');
  assert.equal(f.$('textarea').value,'Rascunho preservado'); assert.equal(f.dom.window.document.activeElement,f.$('textarea')); assert.equal(f.calls.length,0);
});

test('a saved UUID resumes only the exact dedicated thread and requires a fresh send before Apply',async t => {
  const id='7a12ffb9-e346-4ae2-880e-df47c414e36f', saved=[];
  const f=fixture(t,{initialConversationId:id,onConversation:value=>saved.push(value)}); f.setCurrent(thread({id,panel_proposal:proposal,messages:[{role:'assistant',text:'Conversa retomada'}]}));
  assert.equal(f.calls.length,0); f.ui.open(context()); await flush(); assert.equal(f.calls.length,1); assert.equal(f.calls[0].action,'get'); assert.deepEqual(f.calls[0].payload,{conversation_id:id});
  assert(f.host.textContent.includes('Conversa retomada')); assert(f.$('[data-pa="apply"]').disabled,'resumed proposal has no trusted captured context'); assert.deepEqual(saved,[]);
  f.input('Atualize esta sugestão para a página atual'); f.submit(); await flush(); assert.equal(f.calls.at(-1).action,'message'); assert.equal(f.calls.at(-1).payload.conversation_id,id); assert(!f.$('[data-pa="apply"]').disabled);
});

test('a missing saved thread clears its UUID, preserves the draft and creates a new conversation only on send',async t => {
  const id='7a12ffb9-e346-4ae2-880e-df47c414e36f', nextId='a94ab2c1-4100-4147-ac0d-f050b9446f09', saved=[],calls=[];
  const f=fixture(t,{initialConversationId:id,onConversation:value=>saved.push(value),request:async (action,payload)=>{calls.push({action,payload}); if(action==='get') throw Object.assign(new Error('missing'),{status:404}); return snapshot(thread({id:nextId}));}});
  f.input('Rascunho preservado'); f.ui.open(context()); await flush(); assert.deepEqual(saved,['']); assert.equal(calls.length,1); assert.equal(f.$('textarea').value,'Rascunho preservado'); assert(f.host.textContent.includes('não está mais disponível'));
  f.submit(); await flush(); assert.equal(calls.at(-1).action,'create'); assert(!Object.hasOwn(calls.at(-1).payload,'conversation_id')); assert.deepEqual(saved,['',nextId]);
});

test('an invalid saved ID is ignored and an unrelated resumed purpose is never adopted',async t => {
  await t.test('invalid UUID stays inert',async child=>{const f=fixture(child,{initialConversationId:'latest'}); f.ui.open(context()); await flush(); assert.equal(f.calls.length,0);});
  await t.test('exact UUID with wrong purpose is refused',async child=>{const id='7a12ffb9-e346-4ae2-880e-df47c414e36f'; const f=fixture(child,{initialConversationId:id}); f.setCurrent(thread({id,purpose:'agent_setup',panel_proposal:proposal,messages:[{role:'assistant',text:'WRONG_RESUME'}]})); f.ui.open(context()); await flush(); assert.equal(f.calls[0].action,'get'); assert(!f.host.textContent.includes('WRONG_RESUME')); assert.equal(f.$('[data-pa="apply"]'),null);});
});

test('context change preserves in-flight work but a late proposal cannot apply to a different screen/profile/revision',async t => {
  let resolve; const calls=[];
  const f=fixture(t,{request:(action,payload,options) => {calls.push({action,payload,options}); return new Promise(done => {resolve=done;});}});
  f.ui.open(context()); f.input('Ajuste'); f.submit(); await flush();
  f.ui.setContext(context({key:'agent:bruno',profile_id:'bruno',profile_name:'Bruno'})); assert(!calls[0].options.signal.aborted);
  resolve(snapshot(thread({status:'running'}))); await flush(); assert(f.$('textarea').disabled);
  const polling=f.poll(); await flush(); resolve(snapshot(thread({panel_proposal:proposal}))); await polling; await flush();
  assert(f.$('[data-pa="apply"]').disabled); f.$('[data-pa="apply"]').click(); assert.equal(f.applied.length,0);
  f.ui.setContext(context({revision:'r2'})); assert(f.$('[data-pa="apply"]').disabled);
  f.ui.setContext(context()); assert(!f.$('[data-pa="apply"]').disabled); f.$('[data-pa="apply"]').click(); await flush();
  assert.equal(f.applied.length,1); assert.equal(f.applied[0][1].profile_id,'clara'); assert.equal(f.applied[0][1].revision,'r1');
  assert(f.$('[data-pa="apply"]').disabled); assert(f.host.textContent.includes('Alteração salva.'));
  assert.equal([...f.timers.values()].filter(timer=>timer.delay===2000).length,0);
});

test('polling reports approval, stopping and failure faithfully, pauses on close, stops when idle',async t => {
  const f=fixture(t); f.ui.open(context()); f.setCurrent(thread({status:'waiting_approval',runs:[{status:'waiting_approval',approval:{id:'approval-1'}}]}));
  f.input('Explique'); f.submit(); await flush(); assert(f.$('.pa-feedback').textContent.includes('aguarda uma aprovação')); assert(f.$('textarea').disabled);
  f.setCurrent(thread({status:'stopping'})); await f.poll(); assert(f.$('.pa-feedback').textContent.includes('interrupção')); assert(!f.$('.pa-feedback').textContent.includes('preparando'));
  f.ui.close(); assert.equal([...f.timers.values()].filter(timer=>timer.delay===2000).length,0);
  f.setCurrent(thread({status:'failed'})); f.ui.open(); await flush(); assert(f.$('.pa-feedback').textContent.includes('não conseguiu concluir')); assert(!f.$('textarea').disabled); assert.equal([...f.timers.values()].filter(timer=>timer.delay===2000).length,0);
});

test('failed send retries the same key, payload and captured scope after a context change',async t => {
  const calls=[]; let fail=true;
  const f=fixture(t,{request:async (action,payload) => {calls.push({action,payload}); if(fail) throw new Error('lost response'); return snapshot(thread({panel_proposal:proposal}));}});
  f.ui.open(context()); f.input('Faça uma sugestão'); f.submit(); await flush(); const first=structuredClone(calls[0]); assert(f.host.textContent.includes('pedido não será duplicado'));
  f.ui.setContext(context({profile_id:'other'})); f.input('Outro texto ainda no rascunho'); fail=false; f.$('[data-pa="retry"]').click(); await flush();
  assert.deepEqual(calls.at(-1),first); assert(f.$('[data-pa="apply"]').disabled); assert.equal(f.applied.length,0);
});

test('Apply is explicit, waits for success, survives revision changes, and retries failures without discarding proposal',async t => {
  let resolve, reject, attempts=0;
  const f=fixture(t,{onApply:() => {attempts++; return new Promise((done,fail)=>{resolve=done;reject=fail;});}});
  f.setCurrent(thread({panel_proposal:proposal})); f.ui.open(context()); f.input('Mude o nome'); f.submit(); await flush(); assert.equal(attempts,0);
  f.$('[data-pa="apply"]').click(); assert.equal(attempts,1); assert(f.$('[data-pa="apply"]').disabled); assert(!f.host.textContent.includes('Alteração confirmada.'));
  reject(Object.assign(new Error('conflict'),{status:409})); await flush(); assert(f.host.textContent.includes('Os dados mudaram')); assert(f.$('.pa-proposal-card')); assert(!f.$('[data-pa="apply"]').disabled);
  f.$('[data-pa="retry"]').click(); assert.equal(attempts,2);
  f.ui.setContext(context({revision:'r2'})); resolve({message:'Nome salvo.'}); await flush(); assert(f.host.textContent.includes('Nome salvo.')); assert(f.$('[data-pa="apply"]').disabled);
});

test('trusted retryContext rebases only the same editor scope after its local draft changed',async t => {
  let attempts=0; const next=context({revision:'r2',data:{...context().data,name:'Clara revisada'}});
  const f=fixture(t,{onApply:async (value,captured)=>{attempts++; assert.deepEqual(value,proposal); if(attempts===1){assert.equal(captured.revision,'r1'); f.ui.setContext(next); throw Object.assign(new Error('save failed'),{retryContext:next});} assert.equal(captured.revision,'r2'); return {message:'Rascunho salvo.'};}});
  f.setCurrent(thread({panel_proposal:proposal})); f.ui.open(context()); f.input('Atualize'); f.submit(); await flush(); f.$('[data-pa="apply"]').click(); await flush();
  assert(!f.$('[data-pa="apply"]').disabled); assert(f.host.textContent.includes('Sua proposta foi preservada')); f.$('[data-pa="retry"]').click(); await flush(); assert.equal(attempts,2); assert(f.host.textContent.includes('Rascunho salvo.'));
});

test('generic conflicts and retryContext from a different scope cannot rebase an old proposal',async t => {
  await t.test('generic revision conflict',async child=>{
    const f=fixture(child,{onApply:async ()=>{f.ui.setContext(context({revision:'r2'})); throw Object.assign(new Error('conflict'),{status:409});}}); f.setCurrent(thread({panel_proposal:proposal})); f.ui.open(context()); f.input('Atualize'); f.submit(); await flush(); f.$('[data-pa="apply"]').click(); await flush(); assert(f.$('[data-pa="apply"]').disabled);
  });
  await t.test('different profile scope',async child=>{
    const next=context({key:'agent:bruno',profile_id:'bruno',revision:'r2'}); const f=fixture(child,{onApply:async ()=>{f.ui.setContext(next); throw Object.assign(new Error('failed'),{retryContext:next});}}); f.setCurrent(thread({panel_proposal:proposal})); f.ui.open(context()); f.input('Atualize'); f.submit(); await flush(); f.$('[data-pa="apply"]').click(); await flush(); assert(f.$('[data-pa="apply"]').disabled);
  });
  await t.test('different organization binding',async child=>{
    const next=context({revision:'r2',data:{...context().data,scope:{organization_id:'org-b',parent_id:'parent-a',profile_id:'clara'}}}); const f=fixture(child,{onApply:async ()=>{f.ui.setContext(next); throw Object.assign(new Error('failed'),{retryContext:next});}}); f.setCurrent(thread({panel_proposal:proposal})); f.ui.open(context()); f.input('Atualize'); f.submit(); await flush(); f.$('[data-pa="apply"]').click(); await flush(); assert(f.$('[data-pa="apply"]').disabled);
  });
});

test('readonly and allowed actions block writes; proposal and assistant text cannot inject markup',async t => {
  const f=fixture(t,{readOnly:true}); f.ui.open(context()); f.input('Não enviar'); f.submit(); await flush(); assert.equal(f.calls.length,0); assert(f.$('textarea').disabled);
  f.ui.setReadOnly(false); f.setCurrent(thread({panel_proposal:{kind:'profile_update',values:{name:'<img src=x onerror=bad()>'}},messages:[{role:'assistant',text:'<script>bad()</script>'}]})); f.submit(); await flush();
  assert.equal(f.$('img,script'),null); assert(!f.$('[data-pa="apply"]').disabled);
  f.ui.setContext(context({actions:['navigate']})); assert(f.$('[data-pa="apply"]').disabled); f.ui.setContext(context()); f.ui.setReadOnly(true); assert(f.$('[data-pa="apply"]').disabled); f.$('[data-pa="apply"]').click(); assert.equal(f.applied.length,0);
});

test('appearance-only profiles offer Apply only for appearance proposals',async t => {
  const f=fixture(t);
  f.ui.open(context({data:{...context().data,editor:{editable_fields:['appearance']}}}));
  f.setCurrent(thread({panel_proposal:proposal}));
  f.input('Mude a função'); f.submit(); await flush();
  assert(f.$('[data-pa="apply"]').disabled);
  assert.match(f.$('.pa-proposal-card').textContent,/campos indisponíveis/);
  const appearance = {kind:'profile_update',values:{appearance:{outfit:'hoodie'}}};
  f.setCurrent(thread({panel_proposal:appearance}));
  f.input('Mude a roupa'); f.submit(); await flush();
  assert(!f.$('[data-pa="apply"]').disabled);
  f.$('[data-pa="apply"]').click(); await flush();
  assert.deepEqual(f.applied[0][0],appearance);
});

test('unrelated or incorrectly scoped threads are rejected without borrowing recent history',async t => {
  const f=fixture(t,{request:async () => snapshot(thread({purpose:'agent_setup',messages:[{role:'assistant',text:'WRONG_PURPOSE'}]}))});
  f.ui.open(context()); f.input('Iniciar'); f.submit(); await flush(); assert(!f.host.textContent.includes('WRONG_PURPOSE')); assert(!f.host.textContent.includes('NEVER_ADOPT')); assert(f.host.textContent.includes('Não foi possível confirmar'));
  assert.equal([...f.timers.values()].filter(timer=>timer.delay===2000).length,0);
});

test('closing preserves in-flight create and draft; destroy aborts work and releases every timer',async t => {
  let resolve; const calls=[];
  const f=fixture(t,{request:(action,payload,options) => {calls.push({action,payload,options}); return new Promise(done=>{resolve=done;});}});
  f.ui.open(context()); f.input('Começar'); f.ui.close(); f.ui.open(); assert.equal(f.$('textarea').value,'Começar'); assert.equal(calls.length,0);
  f.submit(); await flush(); f.ui.close(); assert(!calls[0].options.signal.aborted,'close does not cancel accepted server work');
  resolve(snapshot(thread({status:'running'}))); await flush(); assert.equal([...f.timers.values()].filter(timer=>timer.delay===2000).length,0);
  f.ui.open(); await flush(); assert.equal(calls.at(-1).action,'get'); const lateResolve=resolve; f.ui.destroy(); assert(calls.at(-1).options.signal.aborted); assert.equal([...f.timers.values()].filter(timer=>[2000,20000].includes(timer.delay)).length,0); lateResolve(snapshot(thread())); await flush(); assert.equal(f.host.innerHTML,'');
});

test('proposal validator rejects unknown fields/actions and only accepts the bounded backend vocabulary',() => {
  const accepted=[proposal,{kind:'profile_create',values:{name:'Clara',role:'Organizar',department:'',soul:''}},{kind:'profile_update',values:{appearance:{skin:'#123456',hairstyle:'short'}}},{kind:'routine_update',values:{id:'r1',changes:{enabled:false}}},{kind:'routine_update',values:{id:'r1',changes:{name:'Relatório',schedule:{expression:'0 9 * * 1-5',timezone:'America/Sao_Paulo'}}}},{kind:'memory_update',values:{id:'m1',text:'Informação revista'}},{kind:'integrations_update',values:{integrations:[{source_profile_id:'clara',server_name:'calendar'}]}},{kind:'navigate',values:{page:'office'}}];
  accepted.forEach(value=>assert.deepEqual(validatePanelProposal(value),value));
  const rejected=[{kind:'delete',values:{}},{kind:'profile_update',values:{token:'SECRET'}},{kind:'profile_create',values:{name:'Only name'}},{kind:'profile_update',values:{appearance:{skin:'red'}}},{kind:'profile_update',values:{appearance:{hairstyle:'unknown'}}},{kind:'routine_update',values:{id:'r1',changes:{enabled:true,name:'Combined'}}},{kind:'routine_update',values:{id:'r1',changes:{schedule:{expression:'* * * * *'}}}},{kind:'memory_update',values:{id:'m',text:'x'.repeat(12001)}},{kind:'integrations_update',values:{integrations:[{source_profile_id:'c',server_name:'mcp',command:'unsafe'}]}},{kind:'navigate',values:{page:'https://evil.test'}}];
  rejected.forEach(value=>assert.equal(validatePanelProposal(value),null));
});

test('new session clears the conversation and preserves page context and portrait without sending',async t => {
  const saved=[], calls=[];
  const f=fixture(t,{onConversation:value=>saved.push(value),request:async (action,payload,options)=>{calls.push({action,payload,options}); return snapshot(thread({panel_proposal:proposal,messages:[{role:'assistant',text:'Histórico anterior'}]}));}});
  f.ui.open(context()); f.ui.setAgent({appearance:{shirt:'#123456',hairstyle:'mohawk'}}); const portrait=f.$('.agent-portrait').dataset.portraitSignature;
  f.input('Primeira mensagem'); f.submit(); await flush(); assert(f.$('[data-pa="apply"]'));
  f.input('Rascunho do chat'); const count=calls.length; f.$('[data-pa="new"]').click();
  assert.equal(calls.length,count); assert.deepEqual(saved,['panel-1',null]); assert.equal(f.$('textarea').value,''); assert.equal(f.$('[data-pa="apply"]'),null); assert(!f.host.textContent.includes('Histórico anterior')); assert(f.host.textContent.includes('Personalização')); assert.equal(f.$('.agent-portrait').dataset.portraitSignature,portrait);
  f.input('Nova mensagem'); f.submit(); await flush(); assert.equal(calls.at(-1).action,'create'); assert.equal(calls.at(-1).payload.purpose,'panel_assistant'); assert.equal(JSON.parse(JSON.parse(calls.at(-1).payload.message.split(USER_CONTEXT_MARKER)[1]).excerpt).profile_id,'clara');
});

test('new session aborts pending requests and ignores their late results',async t => {
  for (const action of ['create','get']) await t.test(action,async child=>{
    const id='7a12ffb9-e346-4ae2-880e-df47c414e36f', calls=[], saved=[]; let finish;
    const f=fixture(child,{initialConversationId:action==='get'?id:'',onConversation:value=>saved.push(value),request:(name,payload,options)=>{calls.push({name,payload,options}); return new Promise(resolve=>{finish=resolve;});}});
    f.ui.open(context()); if(action==='create'){f.input('Anterior'); f.submit();} await flush();
    assert.equal(calls[0].name,action); f.$('[data-pa="new"]').click(); assert(calls[0].options.signal.aborted); assert.deepEqual(saved,[null]); assert(!f.$('textarea').disabled);
    finish(snapshot(thread({id,panel_proposal:proposal,messages:[{role:'assistant',text:'RESPOSTA ANTIGA'}],status:'running'}))); await flush();
    assert(!f.host.textContent.includes('RESPOSTA ANTIGA')); assert.equal(f.$('[data-pa="apply"]'),null); assert.deepEqual(saved,[null]); assert.equal([...f.timers.values()].filter(timer=>timer.delay===2000).length,0);
    f.input('Agora'); f.submit(); assert.equal(calls.at(-1).name,'create'); assert.equal(calls.at(-1).payload.purpose,'panel_assistant');
  });
});


test('meeting guidance follows the visible stage; oversized context preserves review and approval facts',async t => {
  const f=fixture(t), office={kind:'meeting',mode:'new',conversation_id:null,title:'',title_draft:'Plano de lançamento',draft:'Defina a entrega esperada.',meeting_state:null,status:null,participants:[{id:'default',name:'Steve',role:'Direção'}],available_profiles:[],result:{id:null,present:false,reviewed:false,unread:false,document_open:false,focused:false},approval_pending:false,runs:[],capabilities:{meetings:true,review:true},sending:false,loading:false};
  const guide={participants:'Escolha de 2 a 4 agentes. Cada um contribui e Steve consolida.',result:'Abrir o documento não registra revisão; use Marcar como revisado.',preparation:'Defina contexto, pergunta e entrega esperada.'};
  const meeting=data => context({key:'org/office/meeting/new',title:'Nova reunião',screen:'office',data:{scope:{organization_id:'org-a',parent_id:'parent-a',profile_id:'default'},meeting_help:guide,office:data},actions:['navigate']});
  f.ui.open(meeting(office));assert(f.$('.pa-welcome').textContent.includes('2 a 4 agentes'));assert.equal(f.calls.length,0);
  const longOffice={...office,mode:'existing',conversation_id:'meeting-1',meeting_state:'awaiting_review',status:'completed',draft:'x'.repeat(1800),title:'t'.repeat(120),participants:Array.from({length:4},(_,i)=>({id:'agent-'+i,name:'n'.repeat(100),role:'r'.repeat(100)})),available_profiles:Array.from({length:10},(_,i)=>({id:'agent-'+i,name:'n'.repeat(100),role:'r'.repeat(100)})),result:{id:'result-1',present:true,reviewed:false,unread:true,document_open:true,focused:false,excerpt:'z'.repeat(1000)}};
  f.ui.setContext(meeting(longOffice));assert(f.$('.pa-welcome').textContent.includes('marcar a revisão'));
  f.input('Explique como revisar esta reunião.');f.submit();await flush();
  const envelope=JSON.parse(f.calls[0].payload.message.split(USER_CONTEXT_MARKER)[1]),attached=JSON.parse(envelope.excerpt);
  assert(JSON.stringify(envelope).length<=4900);assert.equal(attached.data.office.meeting_state,'awaiting_review');assert.equal(attached.data.office.result.reviewed,false);assert.equal(attached.data.office.result.id,'result-1');assert.equal(attached.data.office.context_truncated,true);assert(attached.data.meeting_help.result.includes('não registra revisão'));assert(!attached.actions.includes('profile_update'));
});
