import assert from 'node:assert/strict';
import {mountWork} from '../dist/work-ui.js';
const {JSDOM}=await import(process.env.DOERS_UI_DOM_MODULE||'jsdom');
const dom=new JSDOM('<main></main>',{url:'https://example.test',pretendToBeVisual:true});
globalThis.document=dom.window.document;globalThis.window=dom.window;
const flush=async()=>{for(let i=0;i<30;i++)await Promise.resolve();};
const host=document.querySelector('main');
const initial=()=>({id:'one',title:'Original',description:'',expected_delivery:'',assignee_profile_id:null,project_id:null,priority:'normal',status:'todo',outcome:'',revision:1,property_values:{first:'A',second:'B'},creator_id:'actor-1'});
function backend(start=initial()){
 let row=structuredClone(start),mode='',pending,requests=[],seen=new Map();
 async function api(url,options={}){
  requests.push({url,method:options.method||'GET',body:structuredClone(options.body)});
  if(!options.method&&url.includes('/deliveries?'))return {deliveries:[],revision:row.revision,capabilities:{}};
  if(!options.method&&url.includes('/comments?'))return {comments:[],revision:row.revision};
  if(options.method==='PATCH'){
   const b=options.body;
   if(mode==='defer')return new Promise(resolve=>{pending=()=>{row={...row,...b,revision:row.revision+1};resolve({item:structuredClone(row)});};});
   if(mode==='active')throw Object.assign(Error('Execução ativa'),{status:409});
   if(mode==='conflict'){mode='';row={...row,priority:'urgent',revision:row.revision+1};throw Object.assign(Error('Conflito'),{status:409});}
   if(seen.has(b.idempotency_key))return {item:structuredClone(seen.get(b.idempotency_key))};
   assert.equal(b.expected_revision,row.revision);row={...row,...b,revision:row.revision+1};seen.set(b.idempotency_key,structuredClone(row));
   if(mode==='lost'){mode='';throw Error('Resposta perdida');}
   return {item:structuredClone(row)};
  }
  return {work_items:[structuredClone(row)]};
 }
 return {api,requests,setMode:x=>mode=x,resolve:()=>pending(),row:()=>structuredClone(row)};
}
async function fixture(b,options={}){const ui=mountWork(host,{api:b.api,url:p=>'/work'+p,loadEditor:async()=>({mountTaskEditor:()=>({destroy(){},setReadOnly(){}})}),...options});await flush();return ui;}
// Partial values are merged, and a lost response uses the identical idempotency key on retry.
{
 const b=backend(),ui=await fixture(b);await ui.updateItem('one',{property_values:{first:'C'}});assert.deepEqual(b.row().property_values,{first:'C',second:'B'});
 b.setMode('lost');await assert.rejects(ui.updateItem('one',{priority:'high'}),/Resposta perdida/);await ui.updateItem('one',{priority:'high'});
 const patches=b.requests.filter(x=>x.method==='PATCH');assert.equal(patches[1].body.idempotency_key,patches[2].body.idempotency_key);assert.equal(patches[1].body.expected_revision,patches[2].body.expected_revision);assert.equal(b.row().revision,3);ui.destroy();
}
// A real refresh follows a conflict; the original write is not retried automatically.
{
 const b=backend(),ui=await fixture(b);b.setMode('conflict');await assert.rejects(ui.updateItem('one',{priority:'high'}));assert.equal(b.requests.filter(x=>x.method==='PATCH').length,1);assert.equal(b.requests.filter(x=>x.method==='GET').length,2);assert.equal(ui.getItems()[0].priority,'urgent');assert.match(host.textContent,/mudou|execução ativa/i);ui.destroy();
}
// Read-only never writes; backend execution conflicts cannot silently change the UI.
{
 const b=backend(),ui=await fixture(b,{readOnly:true});await assert.rejects(ui.updateItem('one',{priority:'high'}),/não permite/i);assert.equal(b.requests.filter(x=>x.method==='PATCH').length,0);ui.destroy();
 const c=backend(),editable=await fixture(c);c.setMode('active');await assert.rejects(editable.updateItem('one',{status:'waiting'}));assert.equal(c.requests.filter(x=>x.method==='PATCH').length,1);assert.equal(editable.getItems()[0].status,'todo');editable.destroy();
}
// Destroyed mounts cannot render late responses.
{
 const b=backend(),ui=await fixture(b);b.setMode('defer');const saving=ui.updateItem('one',{priority:'high'});ui.destroy();b.resolve();await assert.rejects(saving);assert.equal(host.innerHTML,'');
}
// Typing while a PATCH is pending keeps the live draft and its prior revision.
{
 const b=backend(),ui=await fixture(b);b.setMode('defer');const saving=ui.updateItem('one',{priority:'high'});await ui.openItem('one');await flush();const title=host.querySelector('[name=title]');assert(title);title.value='Rascunho humano';title.dispatchEvent(new dom.window.Event('input',{bubbles:true}));b.resolve();await saving;assert.equal(host.querySelector('[name=title]').value,'Rascunho humano');assert.equal(ui.getAssistantContext().task.revision,1);assert.equal(ui.getAssistantContext().task.dirty,true);assert.equal(ui.getItems()[0].revision,2);ui.destroy();
}
// Opening dates represented with another UTC spelling does not create a human draft.
{
 const row={...initial(),due_at:'2026-11-16T14:24:59+00:00',property_values:{date:'2026-11-17T15:30:00+00:00'}},b=backend(row);
 const api=async(...args)=>{const result=await b.api(...args);return {...result,property_definitions:[{id:'date',name:'Data',type:'date',options:[]}]};};
 const ui=await fixture(b,{api});await ui.openItem('one');await flush();assert.equal(ui.getAssistantContext().dirty,false);
 await ui.updateItem('one',{priority:'high'},{revision:1,source:'assistant'});assert.equal(ui.getAssistantContext().task.revision,2);assert.equal(b.row().due_at,row.due_at);assert.deepEqual(b.row().property_values,row.property_values);ui.destroy();
}
// Shared unassigned tasks belong to their creator in the Mine quick view.
{
 const rows=[{...initial(),id:'mine',title:'Minha',creator_id:'actor-1'},{...initial(),id:'other',title:'Outra pessoa',creator_id:'actor-2'},{...initial(),id:'agent',title:'Agente',creator_id:'actor-1',assignee_profile_id:'steve'}];
 const ui=mountWork(host,{api:async()=>({work_items:rows}),url:p=>'/shared'+p,actorId:'actor-1',profiles:[{id:'steve',name:'Steve'}]});await flush();assert.match(host.textContent,/Criador da tarefa/);host.querySelector('[data-quick-view="mine"]').click();assert(host.textContent.includes('Minha'));assert(!host.textContent.includes('Outra pessoa'));assert(!host.textContent.includes('Agente'));ui.destroy();
}
dom.window.close();console.log('PASS: partial properties, idempotent retry, conflict refresh, access, disposal, concurrent draft and shared ownership.');
