import test from 'node:test';
import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';
import {mountClickUpDestination} from '../dist/clickup-destination.js';

const flush=async()=>{for(let i=0;i<12;i++)await Promise.resolve();};
const scope={organizationId:'org',agentId:'agent',profileId:'real'};
const snap=(extra={})=>({organization_id:'org',agent_id:'agent',profile_id:'real',integration_id:'clickup',account:{state:'connected',ref:'safe'},state:'selected',destination:{list_id:'list-1',name:'<img src=x>',workspace_id:'workspace-1',workspace_name:'Espaço <script>',space_id:'space-1',space_name:'Operações',folder_id:'folder-1',folder_name:'Sprint'},revision:2,origin:'owner',operations:[{id:'create',label:'Criar tarefa',requires_confirmation:true},{id:'update',label:'Editar tarefa',requires_confirmation:true}],available:true,read_only:false,...extra});

test('owner can inspect the scoped list, search it, authorize it, and revoke it',async()=>{
 const dom=new JSDOM('<main></main>');globalThis.document=dom.window.document;const root=document.querySelector('main'),calls=[];
 const api=async(url,options={})=>{calls.push({url,options});if(url.includes('/lists'))return {...snap(),lists:[{list_id:'list-2',name:'Triagem <img>',workspace_name:'Equipe',space_name:'Suporte'}]};if(options.method==='POST'&&url.includes('/revoke?'))return snap({state:'revoked',destination:null,origin:'revoked',revision:4,operations:[]});if(options.method==='POST')return snap({destination:{list_id:'list-2',name:'Triagem',workspace_name:'Equipe',space_name:'Suporte'},revision:3});return snap();};
 const view=mountClickUpDestination(root,{api,url:s=>'/integrations'+s+'?organization_id=org&profile_id=real',...scope,owner:true});await flush();assert.match(root.textContent,/Criar tarefa/);assert.match(root.textContent,/Editar tarefa/);assert.equal(root.querySelector('img'),null);root.querySelector('[data-clickup-select]').click();await flush();assert.match(document.body.textContent,/Triagem/);document.querySelector('[data-clickup-list="list-2"]').click();document.querySelector('[data-clickup-confirm]').click();await flush();const save=calls.find(call=>call.options.method==='POST'&&!call.url.includes('/revoke?'));assert.match(save.url,/clickup\/destination\?organization_id=org&profile_id=real/);assert.equal(save.options.body.list_id,'list-2');assert.equal(save.options.body.expected_revision,2);assert.ok(save.options.body.idempotency_key);root.querySelector('[data-clickup-revoke]').click();document.querySelector('[data-clickup-confirm]').click();await flush();const revoke=calls.find(call=>call.options.method==='POST'&&call.url.includes('/revoke?'));assert.equal(revoke.options.body.expected_revision,3);assert.match(root.textContent,/Destino revogado/);view.destroy();dom.window.close();
});

test('operator sees a redacted selected destination without list discovery or mutation',async()=>{
 const dom=new JSDOM('<main></main>');globalThis.document=dom.window.document;const root=document.querySelector('main'),calls=[];
 const view=mountClickUpDestination(root,{api:async(url,options={})=>{calls.push({url,options});return snap({destination:null,operations:[],read_only:true});},url:s=>s,...scope,owner:false});await flush();assert.match(root.textContent,/Destino configurado; detalhes disponíveis ao proprietário/);assert.doesNotMatch(root.textContent,/Nenhuma lista autorizada/);assert.equal(root.querySelector('[data-clickup-select]'),null);assert.equal(root.querySelector('[data-clickup-revoke]'),null);assert.equal(calls.filter(call=>call.options.method==='POST'||call.url.includes('/lists')).length,0);view.destroy();dom.window.close();
});

test('truncated empty discovery states that some lists may be absent',async()=>{
 const dom=new JSDOM('<main></main>');globalThis.document=dom.window.document;const root=document.querySelector('main');
 const view=mountClickUpDestination(root,{api:async(url)=>url.includes('/lists')?{...snap(),lists:[],truncated:true}:snap(),url:s=>s,...scope,owner:true});await flush();root.querySelector('[data-clickup-select]').click();await flush();assert.match(document.body.textContent,/Busca parcial: algumas listas podem não aparecer\./);assert.doesNotMatch(document.body.textContent,/Nenhuma lista compartilhada foi encontrada/);view.destroy();dom.window.close();
});

test('a UI-limited list response also states that discovery is partial',async()=>{
 const dom=new JSDOM('<main></main>');globalThis.document=dom.window.document;const root=document.querySelector('main');
 const lists=Array.from({length:21},(_,index)=>({list_id:'list-'+index,name:'Lista '+index,workspace_name:'Equipe'}));
 const view=mountClickUpDestination(root,{api:async(url)=>url.includes('/lists')?{...snap(),lists,truncated:false}:snap(),url:s=>s,...scope,owner:true});await flush();root.querySelector('[data-clickup-select]').click();await flush();assert.match(document.body.textContent,/Busca parcial: algumas listas podem não aparecer\./);assert.equal(document.querySelectorAll('[data-clickup-list]').length,20);view.destroy();dom.window.close();
});

test('inactive account prevents selection but preserves safe revocation of legacy destination',async()=>{
 const dom=new JSDOM('<main></main>');globalThis.document=dom.window.document;const root=document.querySelector('main'),calls=[];
 const view=mountClickUpDestination(root,{api:async(url,options={})=>{calls.push({url,options});return options.method==='POST'?snap({state:'revoked',destination:null,origin:'revoked',account:{state:'expired',ref:null}}):snap({state:'account_unavailable',destination:null,account:{state:'expired',ref:null}});},url:s=>s,...scope,owner:true});await flush();assert.match(root.textContent,/Conecte uma conta ativa/);assert.equal(root.querySelector('[data-clickup-select]'),null);root.querySelector('[data-clickup-revoke]').click();document.querySelector('[data-clickup-confirm]').click();await flush();assert.match(calls.find(call=>call.options.method==='POST').url,/\/revoke$/);view.destroy();dom.window.close();
});

test('legacy unselected state fails closed and still allows revocation',async()=>{
 const dom=new JSDOM('<main></main>');globalThis.document=dom.window.document;const root=document.querySelector('main'),calls=[];
 const view=mountClickUpDestination(root,{api:async(url,options={})=>{calls.push({url,options});return options.method==='POST'?snap({state:'revoked',destination:null,origin:'revoked'}):snap({state:'unselected',destination:null,origin:'binding'});},url:s=>s,...scope,owner:true});await flush();assert.match(root.textContent,/Destino requer revisão/);root.querySelector('[data-clickup-revoke]').click();document.querySelector('[data-clickup-confirm]').click();await flush();assert.match(calls.find(call=>call.options.method==='POST').url,/\/revoke$/);view.destroy();dom.window.close();
});
