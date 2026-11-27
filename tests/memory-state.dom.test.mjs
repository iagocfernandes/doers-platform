import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {JSDOM} from 'jsdom';

const source=await readFile(new URL('../dist/live.js',import.meta.url),'utf8');
const renderStart=source.indexOf('function memoryActivationNotice(');
const mutateStart=source.indexOf('async function mutateMemory(',renderStart);
const mutateEnd=source.indexOf('\nfunction disposeProvider',mutateStart);
const esc=value=>String(value??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const renderMemory=new Function('document','esc','fmt','memory',`let data={memory};const content=document.createElement('main');const memoryActions=new Map();const heading=(title,subtitle)=>'<h1>'+esc(title)+'</h1><p>'+esc(subtitle)+'</p>';const mutateMemory=()=>{};${source.slice(renderStart,mutateStart)}renderMemory();return content;`);
const base={activation:{memory:'enabled',profile:'enabled'},capabilities:{edit:true},entries:[{id:'m1',section:'profile',title:'Preferência',text:'Texto preservado',editable:true,prompt_state:'eligible'}]};

test('memory DOM distinguishes configured activation from conversation loading',()=>{
 const doc=new JSDOM().window.document,host=renderMemory(doc,esc,()=>'',base);
 assert.match(host.textContent,/Memória ativada na configuração/);
 assert.match(host.textContent,/Perfil ativado na configuração/);
 assert.match(host.textContent,/modo e os filtros da conversa podem impedir o uso/);
 assert.match(host.textContent,/Elegível pela configuração e pelo filtro consultados; isso não confirma carregamento/);
 assert.equal(host.querySelectorAll('[data-edit-memory="m1"]').length,1);
});

test('memory DOM does not claim use when disabled or unavailable',()=>{
 const doc=new JSDOM().window.document;
 let host=renderMemory(doc,esc,()=>'',{...base,activation:{memory:'disabled',profile:'enabled'},capabilities:{edit:false}});
 assert.match(host.textContent,/Memória desativada na configuração/);
 assert.match(host.textContent,/não confirma o carregamento desta memória em conversas/);
 assert.equal(host.querySelector('[data-edit-memory]'),null);
 host=renderMemory(doc,esc,()=>'',{...base,activation:{memory:'unknown',profile:'unknown'},capabilities:{edit:false}});
 assert.match(host.textContent,/A Doers não pode afirmar se esta memória é carregada em conversas/);
 assert.equal(host.querySelector('[data-edit-memory]'),null);
});

test('memory DOM explains Hermes sanitization and preservation blocks',()=>{
 const doc=new JSDOM().window.document;let host=renderMemory(doc,esc,()=>'',{...base,capabilities:{edit:false},entries:[{...base.entries[0],prompt_state:'sanitized',edit_reason:'duplicate'}]});
 assert.match(host.textContent,/O filtro do Hermes sinalizou este conteúdo/);
 assert.match(host.textContent,/Edição bloqueada para preservar conteúdo duplicado/);
 assert.equal(host.querySelector('[data-edit-memory]'),null);
 host=renderMemory(doc,esc,()=>'',{...base,entries:[{...base.entries[0],edit_reason:'format'}]});
 assert.match(host.textContent,/Edição bloqueada para preservar a formatação deste conteúdo/);
 assert.equal(host.querySelector('[data-edit-memory]'),null);
});

const mutationFactory=new Function('failure','error','profileId',`let data={memory:{capabilities:{edit:true},entries:[{id:'m1',editable:true,revision:'r1',section:'profile',text:'Texto preservado'}]}};const memoryActions=new Map(),agents=[];let contextId=1,agentId='agent',organizationId='org',authVersion=1;const refresh={disabled:false};const hasPendingActions=()=>false,render=()=>{},renderMemory=()=>{};const api=async()=>{throw error};const get=async()=>{if(error.snapshot)return error.snapshot;throw Error('should not refresh')};const agentURL=()=>'/memory';const agentIdentity=()=>({profileId});const loseSession=async()=>{};${source.slice(mutateStart,mutateEnd)}return {mutateMemory,memoryActions,get text(){return data.memory.entries[0].text}};`);

test('pending command and ambiguous memory keep the displayed text and require refresh',async()=>{
 for(const error of [Object.assign(Error('Aguardando confirmação do Hermes'),{code:'pending_command',status:409}),Object.assign(Error('Duplicatas encontradas para esta memória'),{code:'memory_ambiguous',status:409}),Object.assign(Error('A formatação precisa ser preservada'),{code:'memory_format',status:409})]){
  const runtime=mutationFactory(value=>value,error,'default');
  await runtime.mutateMemory({id:'m1',editable:true,revision:'r1',section:'profile',text:'Texto preservado'},'Novo texto');
  assert.equal(runtime.text,'Texto preservado');
  assert.match(runtime.memoryActions.get('m1').message,/Atualizar/);
  assert.doesNotMatch(runtime.memoryActions.get('m1').message,/versão atual foi carregada/);
 }
});

test('a conflicting snapshot from another non-default profile is never displayed',async()=>{
 const error=Object.assign(Error('A memória mudou'),{code:'stale_revision',status:409,snapshot:{profile_id:'default',entries:[{id:'m1',editable:true,revision:'r2',section:'profile',text:'Outro perfil'}]}});
 const runtime=mutationFactory(value=>value,error,'ana');
 await runtime.mutateMemory({id:'m1',editable:true,revision:'r1',section:'profile',text:'Texto preservado'},'Novo texto');
 assert.equal(runtime.text,'Texto preservado');
 assert.match(runtime.memoryActions.get('m1').message,/não pôde ser consultada/);
});

test('a specialist snapshot cannot replace the default profile memory',async()=>{
 const error=Object.assign(Error('A memória mudou'),{code:'stale_revision',status:409,snapshot:{profile_id:'ana',entries:[{id:'m1',editable:true,revision:'r2',section:'profile',text:'Outro perfil'}]}});
 const runtime=mutationFactory(value=>value,error,'default');
 await runtime.mutateMemory({id:'m1',editable:true,revision:'r1',section:'profile',text:'Texto preservado'},'Novo texto');
 assert.equal(runtime.text,'Texto preservado');
 assert.match(runtime.memoryActions.get('m1').message,/não pôde ser consultada/);
});
