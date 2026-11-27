import test from 'node:test';
import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';
import {mountNotionDestination} from '../dist/notion-destination.js';

const flush=async()=>{for(let i=0;i<12;i++)await Promise.resolve();};
const scope={organizationId:'org',agentId:'agent',profileId:'real'};
const id='11111111-1111-4111-8111-111111111111';
const snap=(extra={})=>({organization_id:'org',agent_id:'agent',profile_id:'real',integration_id:'notion',account:{state:'connected',ref:'safe'},state:'selected',destination:{source_id:id,name:'<img src=x>',title_property:'Nome',status_properties:[{name:'Status'}]},revision:2,origin:'owner',operations:[{id:'create',label:'Criar tarefa',requires_confirmation:true}],available:true,read_only:false,...extra});
test('owner selects and revokes only the scoped real source',async()=>{
 const dom=new JSDOM('<main></main>');globalThis.document=dom.window.document;const root=document.querySelector('main'),calls=[];
 const api=async(url,options={})=>{calls.push({url,options});if(url.includes('/sources'))return {...snap(),sources:[{source_id:id,name:'<img src=x>',title_property:'Nome',status_properties:[{name:'Status'}]}]};if(options.method==='POST'&&url.endsWith('/revoke'))return snap({state:'revoked',destination:null,origin:'revoked',revision:3,operations:[]});return snap();};
 const view=mountNotionDestination(root,{api,url:s=>'/integrations'+s+'?organization_id=org&profile_id=real',...scope,owner:true});await flush();assert.match(root.textContent,/Criar tarefa/);assert.equal(root.querySelector('img'),null);root.querySelector('[data-notion-revoke]').click();document.querySelector('[data-notion-confirm]').click();await flush();const write=calls.find(call=>call.options.method==='POST');assert.match(write.url,/notion\/destination\/revoke\?organization_id=org&profile_id=real/);assert.equal(write.options.body.expected_revision,2);assert.ok(write.options.body.idempotency_key);assert.match(root.textContent,/Destino revogado/);view.destroy();dom.window.close();
});
test('operator sees a redacted selected destination without write controls',async()=>{
 const dom=new JSDOM('<main></main>');globalThis.document=dom.window.document;const root=document.querySelector('main'),calls=[];const view=mountNotionDestination(root,{api:async(url,options={})=>{calls.push(options);return snap({destination:null,operations:[],read_only:true});},url:s=>s,...scope,owner:false});await flush();assert.match(root.textContent,/Destino configurado; detalhes disponíveis ao proprietário/);assert.doesNotMatch(root.textContent,/Nenhuma fonte autorizada/);assert.equal(root.querySelector('[data-notion-select]'),null);assert.equal(root.querySelector('[data-notion-revoke]'),null);assert.equal(calls.filter(call=>call.method==='POST').length,0);view.destroy();dom.window.close();
});
test('an unavailable account blocks selection but preserves safe owner revocation',async()=>{
 const dom=new JSDOM('<main></main>');globalThis.document=dom.window.document;const root=document.querySelector('main'),calls=[];
 const view=mountNotionDestination(root,{api:async(url,options={})=>{calls.push({url,options});return options.method==='POST'?snap({state:'revoked',destination:null,origin:'revoked',account:{state:'expired',ref:null}}):snap({state:'account_unavailable',destination:null,account:{state:'expired',ref:null}});},url:s=>s,...scope,owner:true});await flush();assert.match(root.textContent,/Conecte uma conta ativa/);assert.equal(root.querySelector('[data-notion-select]'),null);root.querySelector('[data-notion-revoke]').click();document.querySelector('[data-notion-confirm]').click();await flush();assert.match(calls.find(call=>call.options.method==='POST').url,/\/revoke$/);view.destroy();dom.window.close();
});
test('a legacy binding without a selected source remains revocable',async()=>{
 const dom=new JSDOM('<main></main>');globalThis.document=dom.window.document;const root=document.querySelector('main'),calls=[];
 const view=mountNotionDestination(root,{api:async(url,options={})=>{calls.push({url,options});return options.method==='POST'?snap({state:'revoked',destination:null,origin:'revoked'}):snap({state:'unselected',destination:null,origin:'binding'});},url:s=>s,...scope,owner:true});await flush();assert.match(root.textContent,/Destino requer revisão/);root.querySelector('[data-notion-revoke]').click();document.querySelector('[data-notion-confirm]').click();await flush();assert.match(calls.find(call=>call.options.method==='POST').url,/\/revoke$/);view.destroy();dom.window.close();
});
