import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
const require=createRequire(process.env.DOERS_TEST_NODE_MODULES?process.env.DOERS_TEST_NODE_MODULES+'/package.json':import.meta.url);
const {JSDOM}=require('jsdom');
const dom=new JSDOM('<div id="root"></div>',{url:'https://example.test'});
globalThis.document=dom.window.document;
const {mountWhatsAppAccess}=await import('../dist/whatsapp-access.js');
const base={organization_id:'org',agent_id:'agent',profile_id:'profile',revision:'1',policy:{schema_version:1,enabled:true,public_chat:true,people:[],groups:[]},people_catalog:[{id:'person',name:'<img src=x onerror=alert(1)>',label:'observado'}],groups_catalog:[{id:'group',name:'Grupo',label:'observado'}],resources_catalog:[{id:'task',title:'Tarefa'}],capabilities:{can_edit:true,runtime_ready:true,managed:true}};
let response=structuredClone(base),calls=[],fail=false;
const api=async(url,options={})=>{calls.push({url,options});if(options.method==='PUT'&&fail){const e=new Error();e.status=409;e.code=fail;throw e}return structuredClone(response)};
const root=document.querySelector('#root');const instance=mountWhatsAppAccess(root,{api,url:'/access',organizationId:'org',agentId:'agent',profileId:'profile'});
await new Promise(resolve=>setTimeout(resolve,0));
const flush = () => new Promise(resolve=>setTimeout(resolve,0));
const button = (text, within=root) => [...within.querySelectorAll('button')].find(node=>node.textContent===text);
const click = (text, within=root) => {
 const node=button(text,within);assert.ok(node,text);node.click();
};
const dialog = () => root.querySelector('dialog[open]');
const openRow = id => root.querySelector('[data-fieldkey="row:'+id+'"]').click();
const add = (label,id) => {
 click(label);
 const radio=[...dialog().querySelectorAll('input[type=radio]')].find(node=>node.value===id);
 radio.click();click('Continuar',dialog());
};
const control = (label) => [...dialog().querySelectorAll('label')].find(x=>x.textContent.includes(label)).querySelector('input,select');
const setSelect = (label,value) => {
 const input=control(label);
 input.value=value;input.dispatchEvent(new dom.window.Event('change'));
};
const summary = () => root.querySelector('.wa-summary').textContent;
assert.equal(button('Salvar permissões').disabled,true);
add('Adicionar pessoa','person');
assert.equal(root.querySelector('img'),null);assert.match(root.textContent,/<img/);
openRow('person');
const role=control('Papel no WhatsApp');role.focus();
setSelect('Papel no WhatsApp','member');
assert.equal(document.activeElement.dataset.fieldkey,role.dataset.fieldkey);
const task=control('Tarefa');task.click();click('Concluir',dialog());
assert.equal(document.activeElement.dataset.fieldkey,'row:person');
const publicCheck=root.querySelector('[data-fieldkey="switch:public_chat"]');
publicCheck.focus();publicCheck.click();
assert.equal(document.activeElement.dataset.fieldkey,publicCheck.dataset.fieldkey);
assert.match(summary(),/Qualquer pessoa/);
assert.match(root.textContent,/Alterações pendentes/);

fail='policy_revision_conflict';
response.policy.public_chat=false;
response.revision='2';
click('Salvar permissões');await flush();
assert.match(root.textContent,/rascunho foi preservado/);
assert.match(summary(),/Contatos autorizados/);
assert.equal(button('Salvar permissões').disabled,true);
assert.equal(calls.findLast(call=>call.options.method==='PUT').options.body.policy.people[0].resources[0],'task');
openRow('person');assert.equal(control('Tarefa').checked,true);click('Concluir',dialog());
click('Descartar');assert.equal(root.querySelector('[data-fieldkey="row:person"]'),null);
assert.equal(button('Salvar permissões').disabled,true);
const groupTab=button('Grupos');groupTab.focus();groupTab.click();
assert.equal(document.activeElement.textContent,'Grupos');
add('Adicionar grupo','group');openRow('group');
const trigger=control('Quando responder');
assert.equal(trigger.querySelector('[value=either]').textContent,'@menção OU resposta a uma mensagem do Steve');
assert.equal(trigger.querySelector('[value=both]').textContent,'@menção E resposta a uma mensagem do Steve (exige ambas)');
dialog().dispatchEvent(new dom.window.Event('cancel',{cancelable:true}));
assert.equal(dialog(),null);assert.equal(document.activeElement.dataset.fieldkey,'row:group');
instance.destroy();assert.equal(root.childElementCount,0);

response=structuredClone(base);
response.policy.people=[{person_id:'person',name:'Nome',role:'admin',enabled:true,resources:['task'],can_create_tasks:true,can_update_tasks:true,can_send:true,destinations:['group']}];
response.policy.groups=[{group_id:'group',alias:'',enabled:true,trigger:'mention',scope:'selected',resources:['task'],react:true,typing:true,observe:false,send:true}];
fail=false;
const second=mountWhatsAppAccess(root,{api,url:'/access',organizationId:'org',agentId:'agent',profileId:'profile'});await flush();
assert.match(summary(),/Atendimento por texto/);
openRow('person');
assert.match(root.textContent,/Administrador · delega acessos no próprio escopo/);
assert.match(root.textContent,/Para gerenciar pessoas, envie “Acessos:”/);
setSelect('Papel no WhatsApp','member');
assert.doesNotMatch(root.textContent,/Para gerenciar pessoas, envie “Acessos:”/);
assert.match(root.textContent,/remove permissões incompatíveis/);
click('Concluir',dialog());
const saveFocus=button('Salvar permissões');saveFocus.focus();saveFocus.click();await flush();
assert.equal(document.activeElement.className,'wa-save-status');
let person=calls.at(-1).options.body.policy.people[0];
assert.equal(person.can_create_tasks,false);assert.equal(person.can_update_tasks,false);assert.equal(person.can_send,true);

openRow('person');setSelect('Papel no WhatsApp','visitor');
assert.doesNotMatch(root.textContent,/Pode enviar para grupos autorizados/);
click('Concluir',dialog());
click('Grupos');openRow('group');setSelect('Acesso às tarefas','public');
assert.equal(control('Nome alternativo').maxLength,80);
click('Concluir',dialog());click('Salvar permissões');await flush();
const policy=calls.at(-1).options.body.policy;
person=policy.people[0];
assert.deepEqual(person.resources,[]);assert.deepEqual(person.destinations,[]);assert.equal(person.can_send,false);assert.equal(person.can_create_tasks,false);assert.equal(person.can_update_tasks,false);assert.deepEqual(policy.groups[0].resources,[]);

click('Pessoas');openRow('person');
const nameField=control('Nome da pessoa');nameField.value='<img src=x>';nameField.dispatchEvent(new dom.window.Event('input'));
click('Concluir',dialog());fail='policy_runtime_pending';click('Salvar permissões');await flush();
assert.match(root.textContent,/ativação das permissões está pendente/);
assert.equal(button('Salvar permissões').disabled,false);assert.equal(root.querySelector('img'),null);
openRow('person');assert.equal(control('Nome da pessoa').value,'<img src=x>');click('Concluir',dialog());
fail='policy_alias_conflict';click('Salvar permissões');await flush();
assert.match(root.textContent,/nome alternativo já está em uso/);assert.equal(button('Salvar permissões').disabled,false);
second.destroy();

for (const [publicChat, copy] of [
 [true, /No privado · até 1 min/],
 [false, /Contatos autorizados · até 1 min/],
]) {
 const voice = structuredClone(base);
 voice.capabilities.voice_notes = true;
 voice.capabilities.public_voice_notes = true;
 voice.policy.public_chat = publicChat;
 const view = mountWhatsAppAccess(root,{api:async()=>voice,url:'/access',organizationId:'org',agentId:'agent',profileId:'profile',connection:'disconnected'});
 assert.match(root.textContent,/WhatsApp desconectado/);
 assert.equal(root.querySelector('input'),null);
 view.setConnection('connected');
 await flush();
 assert.match(summary(), copy);
 root.querySelector('[data-fieldkey="switch:enabled"]').click();
 assert.equal(root.querySelector('[data-fieldkey="switch:public_chat"]').disabled,true);
 assert.doesNotMatch(summary(),/Pausad/);
 view.destroy();
}
// Late responses must not pull focus back from another region, including after disposal.
const outside=document.createElement('button');document.body.append(outside);let resolveRequest;
const deferredApi=()=>new Promise(resolve=>{resolveRequest=resolve});
const third=mountWhatsAppAccess(root,{api:deferredApi,url:'/access',organizationId:'org',agentId:'agent',profileId:'profile'});outside.focus();resolveRequest(structuredClone(base));await new Promise(resolve=>setTimeout(resolve,0));assert.equal(document.activeElement,outside);
third.destroy();const fourth=mountWhatsAppAccess(root,{api:deferredApi,url:'/access',organizationId:'org',agentId:'agent',profileId:'profile'});fourth.destroy();outside.focus();resolveRequest(structuredClone(base));await new Promise(resolve=>setTimeout(resolve,0));assert.equal(document.activeElement,outside);assert.equal(root.childElementCount,0);
// Missing initial controllers are setup pending, without fabricated grants or editable policy.
for(const code of ['policy_runtime_pending']){
 let pending=true,putCalls=0;
 const pendingApi=async(_url,options={})=>{if(options.method==='PUT')putCalls++;if(pending){const error=new Error();error.status=503;error.code=code;throw error}return structuredClone(base)};
 const view=mountWhatsAppAccess(root,{api:pendingApi,url:'/access',organizationId:'org',agentId:'agent',profileId:'profile'});
 await new Promise(resolve=>setTimeout(resolve,0));
 assert.match(root.textContent,/ativação das permissões neste painel está pendente/);
 assert.doesNotMatch(root.textContent,/Não foi possível consultar/);
 assert.equal(root.querySelectorAll('input,select,fieldset').length,0);
 assert.equal([...root.querySelectorAll('button')].some(button=>button.textContent==='Salvar permissões'),false);
 assert.equal(putCalls,0);
 pending=false;root.querySelector('button').click();await new Promise(resolve=>setTimeout(resolve,0));
 assert.doesNotMatch(root.textContent,/ativação das permissões neste painel está pendente/);
 assert.ok(root.querySelector('input[type=checkbox]'));
 view.destroy();
}
// Unrelated service failures remain retryable consultation errors.
for(const code of ['policy_unavailable','broker_unavailable']){
const unavailable=mountWhatsAppAccess(root,{api:async()=>{const error=new Error();error.status=503;error.code=code;throw error},url:'/access',organizationId:'org',agentId:'agent',profileId:'profile'});
await new Promise(resolve=>setTimeout(resolve,0));
assert.match(root.textContent,/Não foi possível consultar as permissões/);
assert.doesNotMatch(root.textContent,/ativação das permissões neste painel está pendente/);
unavailable.destroy();
}
// Native rules are read-only, scoped, and refreshed from the service.
const native={organization_id:'org',agent_id:'agent',profile_id:'profile',mode:'native',observed_at:'2026-11-17T12:00:00Z',source_state:'confirmed',native:{dm_access:'all',allowed_contacts:null,groups_access:'all',allowed_groups:null,group_trigger:'mention_reply_command',owner_messages:true,observe_unmentioned:'unverified',reaction:'all_addressed',reaction_groups:null,tools_access:'agent_tools',toolset_names:['<img src=x>'],per_sender_roles:false},capabilities:{managed:false,can_edit:false,hot_reload:false}};
let nativeResult=structuredClone(native),nativeCalls=[],nativeError=false;
const nativeApi=async(url,options={})=>{nativeCalls.push({url,options});if(nativeError)throw new Error('offline');return structuredClone(nativeResult)};
const nativeView=mountWhatsAppAccess(root,{api:nativeApi,url:'/access',organizationId:'org',agentId:'agent',profileId:'profile'});
await new Promise(resolve=>setTimeout(resolve,0));
assert.deepEqual([...root.querySelectorAll('h3')].map(node=>node.textContent),
 ['Atendimento','Em vigor','Acessos do WhatsApp']);
assert.match(summary(),/Qualquer pessoa/);
assert.match(summary(),/Notas de vozNão informado/);
assert.match(summary(),/Todos os grupos/);
assert.match(root.textContent,/Somente consulta/);
assert.match(root.textContent,/Ferramentas e integrações do agente/);
assert.equal(root.querySelectorAll('input,select,fieldset,img').length,0);
assert.deepEqual([...root.querySelectorAll('button')].map(node=>node.textContent),
 ['Pessoas','Grupos','Atualizar consulta']);
click('Grupos');
assert.match(root.textContent,/Não verificada/);
assert.match(root.textContent,/Ao ser mencionado, receber uma resposta ou comando/);
assert.equal(nativeCalls.length,1,'Switching tabs uses the existing verified response');
nativeResult.observed_at='2026-11-17T13:00:00Z';
nativeResult.native.dm_access='unknown';
nativeResult.native.groups_access='allowlist';
nativeResult.native.allowed_groups=2;
nativeResult.native.group_trigger='unknown';
nativeResult.native.reaction='unknown';
nativeResult.native.tools_access='unknown';
button('Atualizar consulta').focus();click('Atualizar consulta');await flush();
assert.equal(nativeCalls.length,2);
assert.match(summary(),/Não informado/);
assert.doesNotMatch(summary(),/Qualquer pessoa/);
assert.match(root.querySelector('.wa-list').textContent,/Grupos na lista2/);
assert.equal(document.activeElement.textContent,'Atualizar consulta');
assert.equal(root.querySelector('time').dateTime,nativeResult.observed_at);
assert.equal(nativeCalls.some(x=>x.options.method==='PUT'),false);
nativeError=true;click('Atualizar consulta');await flush();
assert.match(root.textContent,/Não foi possível consultar/);
assert.equal(root.querySelector('.wa-summary'),null);assert.equal(root.querySelector('time'),null);
nativeView.destroy();
for(const mutate of [x=>x.organization_id='other',x=>x.native.dm_access='invalid',x=>x.native.allowed_contacts=-1,x=>x.native.owner_messages='true',x=>x.native.toolset_names=[1],x=>x.native.per_sender_roles=true,x=>x.capabilities.can_edit=true,x=>x.observed_at='invalid']){
 const invalid=structuredClone(native);mutate(invalid);const view=mountWhatsAppAccess(root,{api:async()=>invalid,url:'/access',organizationId:'org',agentId:'agent',profileId:'profile'});await new Promise(resolve=>setTimeout(resolve,0));assert.match(root.textContent,/Não foi possível consultar/);assert.equal(root.querySelectorAll('input,select,fieldset').length,0);assert.equal(root.querySelector('.wa-summary'),null);view.destroy();
}

const groupId='120363001234567890@g.us';
let groupApplied=[], groupPending=null, groupOpen=true;
const groupCalls=[];
const groupView=mountWhatsAppAccess(root,{url:'/access',organizationId:'org',agentId:'agent',profileId:'profile',
 api:async(_url,options={})=>{
  if(options.method==='POST'){
   groupCalls.push(options.body);
   groupPending=options.body.action==='allow'?[groupId]:[];
   return {organization_id:'org',agent_id:'agent',profile_id:'profile',state:'pending_restart'};
  }
  if(groupPending!==null) throw Object.assign(new Error(),{status:409,code:'policy_native_pending_restart'});
  const result=structuredClone(native);
  result.native.groups_access=groupOpen?'all':'allowlist';
  result.native.allowed_groups=groupOpen?null:groupApplied.length;
  result.group_rules={revision:(groupOpen?'a':'b').repeat(64),group_ids:groupApplied};
  return result;
 }});
await flush();
assert.equal(root.querySelector('input'),null);
click('Grupos');
const groupInput=root.querySelector('input[type="text"]');
groupInput.value=groupId;
groupInput.dispatchEvent(new dom.window.Event('input',{bubbles:true}));
assert.equal(button('Autorizar grupo').disabled,true);
const restrict=root.querySelector('input[type="checkbox"]');
restrict.click();
assert.equal(button('Autorizar grupo').disabled,false);
button('Autorizar grupo').click();
await flush();
assert.deepEqual(groupCalls[0],{revision:'a'.repeat(64),group_id:groupId,action:'allow',restrict_groups:true});
assert.match(root.querySelector('[role="status"]').textContent,/aguardando recarga/);
assert.equal(root.querySelector('.wa-summary'),null);
click('Atualizar permissões');
await flush();
assert.match(root.textContent,/Falta o Hermes recarregar para confirmar as permissões/);
assert.equal(root.querySelector('input,select,fieldset'),null);
assert.doesNotMatch(root.textContent,new RegExp(groupId));
groupApplied=groupPending;groupPending=null;groupOpen=false;
click('Atualizar permissões');
await flush();
assert.match(root.textContent,new RegExp(groupId));
click('Revogar');
await flush();
assert.deepEqual(groupCalls[1],{revision:'b'.repeat(64),group_id:groupId,action:'revoke',restrict_groups:false});
groupApplied=groupPending;groupPending=null;
click('Atualizar permissões');
await flush();
assert.match(root.textContent,/Nenhum grupo autorizado/);
assert.equal(root.querySelector('button[aria-label^="Revogar"]'),null);
groupView.destroy();
console.log('WhatsApp access DOM checks passed');

const firstPhone='+5511999990001';
const secondPhone='+5511999990002';
const contactsCalls=[];
let contactsApplied=[firstPhone], contactsPending=null, contactState='editable', contactRevision='c';
const contactView=mountWhatsAppAccess(root,{url:'/access?organization_id=org&profile_id=profile',
 organizationId:'org',agentId:'agent',profileId:'profile',api:async(url,options={})=>{
  if (options.method==='POST') {
   contactsCalls.push({url,body:options.body});
   const {action,phone_number}=options.body;
   contactsPending=action==='allow'?[...contactsApplied,phone_number]:contactsApplied.filter(x=>x!==phone_number);
   return {organization_id:'org',agent_id:'agent',profile_id:'profile',state:'pending_restart'};
  }
  if (contactsPending!==null) throw Object.assign(new Error(),{status:409,code:'policy_native_pending_restart'});
  const result=structuredClone(native);
  Object.assign(result.native,{dm_access:'allowlist',allowed_contacts:contactsApplied.length,
   groups_access:'allowlist',allowed_groups:1});
  result.group_rules={revision:'b'.repeat(64),group_ids:[groupId]};
  const pairedWithWildcard=contactState==='pairing_with_wildcard';
  result.contact_rules={state:pairedWithWildcard?'policy_pairing':contactState};
  if (pairedWithWildcard) Object.assign(result.native,{dm_access:'all',allowed_contacts:null});
  if (['editable','groups_depend_on_contacts','configuration_read_only'].includes(contactState)) {
   result.contact_rules.revision=contactState==='editable'?contactRevision.repeat(64):null;
   result.contact_rules.phone_numbers=contactsApplied;
  }
  return result;
 }});
await flush();
assert.equal(root.querySelector('button[aria-label="Revogar acesso de '+firstPhone+'"]').disabled,false);
assert.equal(button('Autorizar número').disabled,true);
const contactInput=root.querySelector('input[type="tel"]');
contactInput.value='5511999990002';
contactInput.dispatchEvent(new dom.window.Event('input',{bubbles:true}));
assert.equal(button('Autorizar número').disabled,true);
contactInput.value='+55 (11) 99999-0002';
contactInput.dispatchEvent(new dom.window.Event('input',{bubbles:true}));
assert.equal(button('Autorizar número').disabled,false);
assert.deepEqual(contactsCalls,[]);
click('Autorizar número');await flush();
assert.deepEqual(contactsCalls[0],{url:'/access/contacts?organization_id=org&profile_id=profile',
 body:{revision:'c'.repeat(64),phone_number:secondPhone,action:'allow'}});
assert.match(root.querySelector('[role="status"]').textContent,/aguardando recarga/);
assert.equal(root.querySelector('input[type="tel"]'),null);
contactsApplied=contactsPending;contactsPending=null;contactRevision='d';
click('Atualizar permissões');await flush();
assert.ok(root.querySelector('button[aria-label="Revogar acesso de '+secondPhone+'"]'));
click('Grupos');
assert.ok(root.querySelector('button[aria-label="Revogar acesso do grupo '+groupId+'"]'));
click('Pessoas');
root.querySelector('button[aria-label="Revogar acesso de '+secondPhone+'"]').click();await flush();
assert.deepEqual(contactsCalls[1].body,{revision:'d'.repeat(64),phone_number:secondPhone,action:'revoke'});
contactsApplied=contactsPending;contactsPending=null;
click('Atualizar permissões');await flush();
assert.equal(root.querySelector('button[aria-label="Revogar acesso de '+secondPhone+'"]'),null);
for (const [state,message] of [
 ['groups_depend_on_contacts',/lista de contatos também participa da autorização em grupos/],
 ['configuration_read_only',/depende de um executor autorizado a gravar/],
 ['pairing_with_wildcard',/permite qualquer número no privado/],
 ['policy_disabled',/conversas privadas estão desativadas/],
 ['policy_open',/permite qualquer número no privado/],
 ['policy_pairing',/autoriza pessoas por pareamento/],
 ['unverified',/origem da lista de contatos no Hermes não foi confirmada/],
]) {
 contactState=state;
 click('Atualizar consulta');await flush();
 assert.match(root.textContent,message);
 assert.equal(button('Autorizar número'),undefined);
 assert.equal(button('Revogar'),undefined);
}
contactView.destroy();
console.log('Native WhatsApp contact access DOM checks passed');

const pendingWithoutEdit = mountWhatsAppAccess(root,{url:'/access',organizationId:'org',agentId:'agent',
 profileId:'profile',api:async()=>{throw Object.assign(new Error(),{status:409,code:'policy_native_pending_restart'});}});
await flush();
assert.match(root.textContent,/O arquivo de configuração foi atualizado/);
assert.equal(root.querySelector('input,select,fieldset'),null);
assert.deepEqual([...root.querySelectorAll('button')].map(node=>node.textContent),['Atualizar permissões']);
pendingWithoutEdit.destroy();
