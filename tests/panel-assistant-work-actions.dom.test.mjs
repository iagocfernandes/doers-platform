import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mountPanelAssistant} from '../dist/panel-assistant.js';
import {USER_CONTEXT_MARKER} from '../dist/message-content.js';
const {JSDOM}=await import(process.env.DOERS_UI_DOM_MODULE||'jsdom');
const flush=async()=>{for(let i=0;i<35;i++)await Promise.resolve();};
const id='11111111-1111-4111-8111-111111111111',property='22222222-2222-4222-8222-222222222222';
const task=()=>({id,revision:4,title:'Preparar proposta',status:'todo',priority:'normal',property_values:{[property]:true},capabilities:{update:true},dirty:false});
const ctx=()=>({key:'org/parent/default/work/task/'+id,title:'Tarefa',screen:'work',profile_id:'default',data:{scope:{organization_id:'org',parent_id:'parent',profile_id:'default'},work:[task()],work_form:{kind:'task',mode:'edit',dirty:false,task:task()},work_profiles:[{id:'default',name:'Steve'}],projects:[],property_definitions:[{id:property,name:'Pronto',type:'checkbox',options:[]}]},actions:['work_open','work_update'],suggestions:[]});
const proposal={kind:'work_update',values:{id,changes:{status:'waiting',property_values:{[property]:false}}}};
function fixture(t,{onApply=async()=>({message:'Alteração salva.'})}={}){
 const dom=new JSDOM('<main></main>',{url:'https://doers.test'}),host=dom.window.document.querySelector('main'),calls=[],applied=[];
 const ui=mountPanelAssistant(host,{request:async(action,payload)=>{calls.push({action,payload});return{enabled:true,capabilities:{chat:true},conversation_id:'panel-1',conversations:[{id:'panel-1',kind:'chat',purpose:'panel_assistant',profile_ids:['default'],status:'completed',messages:[],runs:[],panel_proposal:proposal}]};},onApply:async(...args)=>{applied.push(args);return onApply(...args);}});
 const $=selector=>host.querySelector(selector);const send=async()=>{$('textarea').value='Mude esta tarefa para revisão';$('textarea').dispatchEvent(new dom.window.Event('input',{bubbles:true}));$('form').dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));await flush();};
 t.after(()=>{ui.destroy();dom.window.close();});return{dom,host,ui,$,calls,applied,send};
}
test('AI suggestion never writes on inference; explicit Apply displays property names and captures original revision',async t=>{
 const f=fixture(t);f.ui.open(ctx());assert.equal(f.calls.length,0);await f.send();assert.equal(f.applied.length,0);assert.match(f.$('.pa-proposal').textContent,/Para revisar/);assert.match(f.$('.pa-proposal').textContent,/Pronto/);assert.match(f.$('.pa-proposal').textContent,/Não/);
 f.$('[data-pa="apply"]').click();await flush();assert.equal(f.applied.length,1);assert.equal(f.applied[0][1].data.work_form.task.revision,4);assert.match(f.host.textContent,/Alteração salva/);
});
test('dirty or changed context and readonly block application; a conflict retains the proposal without automatic retry',async t=>{
 const f=fixture(t,{onApply:async()=>{throw Object.assign(Error('conflict'),{status:409});}});f.ui.open(ctx());await f.send();f.ui.setReadOnly(true);assert(f.$('[data-pa="apply"]').disabled);f.ui.setReadOnly(false);
 const changed=ctx();changed.data.work_form.task.revision=5;f.ui.setContext(changed);assert(f.$('[data-pa="apply"]').disabled);f.ui.setContext(ctx());f.$('[data-pa="apply"]').click();await flush();assert.equal(f.applied.length,1);assert.match(f.host.textContent,/Sua proposta foi preservada/);assert(f.$('[data-pa="apply"]'));await flush();assert.equal(f.applied.length,1);assert.equal(f.applied[0][1].data.work_form.task.revision,4);
});
test('oversized work context preserves selected identity, revision, dirty state and typed values; marks omitted data',async t=>{
 const f=fixture(t),context=ctx(),selected=context.data.work_form.task;selected.dirty=true;context.data.work_form.dirty=true;selected.document_summary='document '.repeat(6000);
 for(let i=0;i<40;i++)selected.property_values[`30000000-0000-4000-8000-${String(i).padStart(12,'0')}`]='x'.repeat(1900);
 context.data.work=Array.from({length:100},(_,i)=>({...task(),id:`40000000-0000-4000-8000-${String(i).padStart(12,'0')}`}));context.data.work_total=100;
 f.ui.open(context);await f.send();const envelope=JSON.parse(f.calls[0].payload.message.split(USER_CONTEXT_MARKER)[1]),attached=JSON.parse(envelope.excerpt);
 assert(JSON.stringify(envelope).length<=4900);assert.equal(attached.data.work_form.task.id,id);assert.equal(attached.data.work_form.task.revision,4);assert.equal(attached.data.work_form.task.dirty,true);assert.equal(attached.data.work_form.task.property_values[property],true);assert.equal(attached.data.work_form.task.property_values_partial,true);assert.equal(attached.data.work_partial,true);assert.equal(attached.data.work_total,100);
 // The apply guard retains the complete original trusted context, not the shortened model excerpt.
 assert.equal(f.applied.length,0);
});

test('reviewed AI edits use the real work page mutation path and retain document content',async t=>{
 const {mountWork}=await import('../dist/work-ui.js'),{createPanelActionRunner}=await import('../dist/panel-assistant-actions.js');
 const dom=new JSDOM('<main></main>',{url:'https://doers.test',pretendToBeVisual:true}),host=dom.window.document.querySelector('main'),priorDocument=globalThis.document,priorWindow=globalThis.window,priorObserver=globalThis.MutationObserver;globalThis.document=dom.window.document;globalThis.window=dom.window;globalThis.MutationObserver=dom.window.MutationObserver;
 let saved={...task(),description:'Existing description',expected_delivery:'File',outcome:'',assignee_profile_id:null,project_id:null,due_at:null,parent_id:null,document:{type:'doc',content:[{type:'paragraph',content:[{type:'text',text:'Preserve this document'}]}]},execution:{state:'unscheduled'}},mutations=[];
 const view=mountWork(host,{url:p=>'/work'+p,loadEditor:async()=>({mountTaskEditor:(h)=>{h.textContent='Document';return{destroy(){},setReadOnly(){}};}}),api:async(path,options={})=>{if(options.method){mutations.push({path,body:structuredClone(options.body)});assert.equal(options.body.expected_revision,saved.revision);saved={...saved,...options.body,revision:saved.revision+1};return{item:structuredClone(saved)};}return{work_items:[structuredClone(saved)],has_more:false,property_definitions:[{id:property,name:'Pronto',type:'checkbox',options:[]}]};}});
 t.after(()=>{view.destroy();dom.window.close();globalThis.document=priorDocument;globalThis.window=priorWindow;globalThis.MutationObserver=priorObserver;});await flush();await view.openItem(id);await flush();
 const current=()=>{const form=view.getAssistantContext();return{...ctx(),key:'org/parent/default/work/task/'+id,data:{...ctx().data,work_form:form,work:view.getItems().map(row=>({...row,capabilities:{update:true}})),property_definitions:view.getProperties()}};};
 const apply=createPanelActionRunner({getContext:current,canWrite:()=>true,getWork:()=>view});const captured=current();assert.equal(captured.data.work_form.task.revision,4);assert.equal(captured.data.work_form.dirty,false);
 await apply({kind:'work_update',values:{id,changes:{priority:'high',property_values:{[property]:false}}}},captured);
 assert.equal(mutations.length,1);assert.equal(mutations[0].body.expected_revision,4);assert(!Object.hasOwn(mutations[0].body,'description'));assert(!Object.hasOwn(mutations[0].body,'document'));assert.equal(saved.document.content[0].content[0].text,'Preserve this document');assert.equal(view.getAssistantContext().task.revision,5);assert.equal(host.querySelector('[name=priority]').value,'high');
 host.querySelector('[name=title]').value='Unsaved human edit';const dirty=current();assert.equal(dirty.data.work_form.dirty,true);await assert.rejects(apply({kind:'work_update',values:{id,changes:{priority:'low'}}},dirty));assert.equal(mutations.length,1);
});
