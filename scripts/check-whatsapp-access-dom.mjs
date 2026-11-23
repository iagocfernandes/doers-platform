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
let picker=root.querySelector('.wa-add select');picker.value='person';root.querySelector('.wa-add button').click();
assert.equal(root.querySelector('img'),null);assert.match(root.textContent,/<img/);
const role=[...root.querySelectorAll('label')].find(x=>x.textContent.includes('Papel no WhatsApp')).querySelector('select');role.focus();role.value='member';role.dispatchEvent(new dom.window.Event('change'));assert.equal(document.activeElement.getAttribute('data-fieldkey'),role.getAttribute('data-fieldkey'));
const publicCheck=[...root.querySelectorAll('label')].find(x=>x.textContent.includes('pessoas sem cadastro')).querySelector('input');publicCheck.focus();publicCheck.click();assert.equal(document.activeElement.dataset.fieldkey,publicCheck.dataset.fieldkey);
const task=[...root.querySelectorAll('label')].find(x=>x.textContent.includes('Tarefa')).querySelector('input');task.checked=true;task.dispatchEvent(new dom.window.Event('change'));
fail='policy_revision_conflict';[...root.querySelectorAll('button')].find(x=>x.textContent==='Salvar permissões').click();await new Promise(resolve=>setTimeout(resolve,0));
assert.match(root.textContent,/rascunho foi preservado/);assert.equal(root.querySelector('fieldset input').checked,true);assert.equal(calls.at(-1).options.body.policy.people[0].resources[0],'task');
assert.equal([...root.querySelectorAll('button')].find(x=>x.textContent==='Salvar permissões').disabled,true);
const groupTab=[...root.querySelectorAll('button')].find(x=>x.textContent==='Grupos');groupTab.focus();groupTab.click();assert.equal(document.activeElement.textContent,'Grupos');
picker=root.querySelector('.wa-add select');picker.value='group';root.querySelector('.wa-add button').click();
const trigger=[...root.querySelectorAll('label')].find(x=>x.textContent.includes('Quando responder')).querySelector('select');
assert.equal(trigger.querySelector('[value=either]').textContent,'@menção OU resposta a uma mensagem do Steve');
assert.equal(trigger.querySelector('[value=both]').textContent,'@menção E resposta a uma mensagem do Steve (exige ambas)');
instance.destroy();assert.equal(root.childElementCount,0);
response=structuredClone(base);response.policy.people=[{person_id:'person',name:'Nome',role:'admin',enabled:true,resources:['task'],can_create_tasks:true,can_update_tasks:true,can_send:true,destinations:['group']}];response.policy.groups=[{group_id:'group',alias:'',enabled:true,trigger:'mention',scope:'selected',resources:['task'],react:true,typing:true,observe:false,send:true}];fail=false;
const second=mountWhatsAppAccess(root,{api,url:'/access',organizationId:'org',agentId:'agent',profileId:'profile'});await new Promise(resolve=>setTimeout(resolve,0));
assert.match(root.textContent,/Administrador · delega acessos no próprio escopo/);assert.match(root.textContent,/Para gerenciar pessoas, envie “Acessos:”/);assert.match(root.textContent,/Atendimento por texto/);
const setSelect=(label,value)=>{const input=[...root.querySelectorAll('label')].find(x=>x.textContent.includes(label)).querySelector('select');input.value=value;input.dispatchEvent(new dom.window.Event('change'))};
setSelect('Papel no WhatsApp','member');assert.doesNotMatch(root.textContent,/Para gerenciar pessoas, envie “Acessos:”/);
const saveFocus=[...root.querySelectorAll('button')].find(x=>x.textContent==='Salvar permissões');saveFocus.focus();saveFocus.click();await new Promise(resolve=>setTimeout(resolve,0));assert.equal(document.activeElement.dataset.fieldkey,'section:save');
let person=calls.at(-1).options.body.policy.people[0];assert.equal(person.can_create_tasks,false);assert.equal(person.can_update_tasks,false);assert.equal(person.can_send,true);
// Reset the canonical result and test the complete downgrade independently.
setSelect('Papel no WhatsApp','visitor');assert.doesNotMatch(root.textContent,/Pode enviar para grupos autorizados/);
[...root.querySelectorAll('button')].find(x=>x.textContent==='Grupos').click();setSelect('Acesso às tarefas','public');
assert.equal(root.querySelector('input[type=text]').maxLength,80);
[...root.querySelectorAll('button')].find(x=>x.textContent==='Salvar permissões').click();await new Promise(resolve=>setTimeout(resolve,0));
const policy=calls.at(-1).options.body.policy;person=policy.people[0];assert.deepEqual(person.resources,[]);assert.deepEqual(person.destinations,[]);assert.equal(person.can_send,false);assert.equal(person.can_create_tasks,false);assert.equal(person.can_update_tasks,false);assert.deepEqual(policy.groups[0].resources,[]);
// A runtime conflict must leave the draft editable, including a user-entered name.
[...root.querySelectorAll('button')].find(x=>x.textContent==='Pessoas').click();
const nameField=[...root.querySelectorAll('label')].find(x=>x.textContent==='Nome da pessoa').querySelector('input');nameField.value='<img src=x>';nameField.dispatchEvent(new dom.window.Event('input'));
fail='policy_runtime_pending';[...root.querySelectorAll('button')].find(x=>x.textContent==='Salvar permissões').click();await new Promise(resolve=>setTimeout(resolve,0));
assert.match(root.textContent,/ativação das permissões está pendente/);assert.equal([...root.querySelectorAll('button')].find(x=>x.textContent==='Salvar permissões').disabled,false);assert.equal(root.querySelector('img'),null);assert.equal(root.querySelector('input[type=text]').value,'<img src=x>');
fail='policy_alias_conflict';[...root.querySelectorAll('button')].find(x=>x.textContent==='Salvar permissões').click();await new Promise(resolve=>setTimeout(resolve,0));assert.match(root.textContent,/nome alternativo já está em uso/);assert.equal([...root.querySelectorAll('button')].find(x=>x.textContent==='Salvar permissões').disabled,false);
second.destroy();
for (const [publicChat, copy] of [
 [true, /Qualquer pessoa pode enviar áudio/],
 [false, /Contatos autorizados podem enviar áudio/],
]) {
 const voice = structuredClone(base);
 voice.capabilities.voice_notes = true;
 voice.capabilities.public_voice_notes = true;
 voice.policy.public_chat = publicChat;
 const view = mountWhatsAppAccess(root,{api:async()=>voice,url:'/access',organizationId:'org',agentId:'agent',profileId:'profile'});
 await new Promise(resolve=>setTimeout(resolve,0));
 assert.match(root.textContent, copy);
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
assert.match(root.textContent,/Permissões atuais do Steve/);assert.match(root.textContent,/Qualquer número pode conversar/);assert.match(root.textContent,/Todos os grupos/);assert.match(root.textContent,/Não verificada/);assert.match(root.textContent,/sem divisão por pessoa/);assert.doesNotMatch(root.textContent,/Integrações e arquivos privados não são liberados/);assert.equal(root.querySelectorAll('input,select,fieldset,img').length,0);assert.equal(root.querySelectorAll('button').length,1);
nativeResult.observed_at='2026-11-17T13:00:00Z';nativeResult.native.dm_access='unknown';nativeResult.native.groups_access='unknown';nativeResult.native.group_trigger='unknown';nativeResult.native.reaction='unknown';nativeResult.native.tools_access='unknown';
root.querySelector('button').click();await new Promise(resolve=>setTimeout(resolve,0));assert.equal(nativeCalls.length,2);assert.match(root.textContent,/Não informado/);assert.doesNotMatch(root.textContent,/Qualquer número pode conversar/);assert.equal(nativeCalls.some(x=>x.options.method==='PUT'),false);
nativeError=true;root.querySelector('button').click();await new Promise(resolve=>setTimeout(resolve,0));assert.match(root.textContent,/Não foi possível consultar/);assert.doesNotMatch(root.textContent,/Permissões atuais do Steve|Consulta realizada em/);nativeView.destroy();
for(const mutate of [x=>x.organization_id='other',x=>x.native.dm_access='invalid',x=>x.native.allowed_contacts=-1,x=>x.native.owner_messages='true',x=>x.native.toolset_names=[1],x=>x.native.per_sender_roles=true,x=>x.capabilities.can_edit=true,x=>x.observed_at='invalid']){
 const invalid=structuredClone(native);mutate(invalid);const view=mountWhatsAppAccess(root,{api:async()=>invalid,url:'/access',organizationId:'org',agentId:'agent',profileId:'profile'});await new Promise(resolve=>setTimeout(resolve,0));assert.match(root.textContent,/Não foi possível consultar/);assert.equal(root.querySelectorAll('input,select,fieldset').length,0);assert.doesNotMatch(root.textContent,/Permissões atuais do Steve/);view.destroy();
}
console.log('WhatsApp access DOM checks passed');
