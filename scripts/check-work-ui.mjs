import assert from 'node:assert/strict';
import {webcrypto} from 'node:crypto';
import {mountWork} from '../dist/work-ui.js';
const {JSDOM}=await import(process.env.DOERS_UI_DOM_MODULE||'jsdom');
const dom=new JSDOM('<div id="a"></div><div id="b"></div>',{url:'https://example.test',pretendToBeVisual:true});
globalThis.document=dom.window.document;globalThis.window=dom.window;
const flush=async()=>{for(let i=0;i<12;i++)await Promise.resolve();};
const host=document.querySelector('#a');let calls=[],rev=1,conflict=false;
let item={id:'one',title:'<img src=x onerror=alert(1)>',description:'Contexto',assignee_profile_id:null,status:'todo',due_at:null,outcome:'',revision:rev,conversation_id:'thread'};
const api=async(url,options={})=>{calls.push({url,...options});if(options.method){if(conflict){conflict=false;rev++;item={...item,revision:rev};throw Object.assign(Error('conflict'),{status:409});}item={...item,...options.body,revision:++rev};}return {work_items:[item]};};
const ui=mountWork(host,{api,url:r=>'/tenant/a/work'+r,profiles:[{id:'ana',name:'Ana'}]});await flush();
assert.equal(host.querySelector('img'),null);assert(host.textContent.includes('<img'));assert.equal(calls.length,1);
host.querySelector('[data-open]').click();assert.equal(calls.length,1);const title=host.querySelector('[name=title]');title.value='Rascunho';title.dispatchEvent(new dom.window.Event('input',{bubbles:true}));conflict=true;host.querySelector('form').dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));await flush();assert(host.textContent.includes('rascunho foi preservado'));assert.equal(host.querySelector('[name=title]').value,'Rascunho');assert.equal(calls.find(x=>x.method).body.expected_revision,1);
host.querySelector('form').dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));await flush();assert.equal(calls.filter(x=>x.method).at(-1).body.expected_revision,2);assert.equal(item.title,'Rascunho');
const beforeDraft=calls.length;ui.openCreate({title:'De conversa',description:'Contexto',assignee_profile_id:'ana',conversation_id:'thread-1',result_id:'result-1'});assert.equal(calls.length,beforeDraft,'opening a draft never writes');assert.equal(host.querySelector('[name=title]').value,'De conversa');host.querySelector('[name=status]').value='completed';host.querySelector('[name=status]').dispatchEvent(new dom.window.Event('change',{bubbles:true}));assert.equal(host.querySelector('[name=outcome]').required,false);host.querySelector('form').dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));await flush();const creation=calls.findLast(x=>x.method==='POST');assert.equal(creation.body.conversation_id,'thread-1');assert.equal(creation.body.result_id,'result-1');assert.equal(creation.body.assignee_profile_id,'ana');
const other=document.querySelector('#b');const readonly=mountWork(other,{api:async()=>({work_items:[]}),url:r=>'/tenant/b/work'+r,readOnly:true});await flush();assert(!other.textContent.includes('Rascunho'));assert.equal(other.querySelector('[data-action=new]'),null);readonly.openCreate({title:'Não permitido'});assert.equal(other.querySelector('form'),null);readonly.destroy();
let resolve;const pending=mountWork(other,{api:()=>new Promise(r=>{resolve=r;}),url:r=>'/tenant/c/work'+r});pending.destroy();resolve({work_items:[item]});await flush();assert.equal(other.innerHTML,'');ui.destroy();
// Freeze the viewer's local clock and exercise both edges of the local day.
const RealDate=Date, fixed=new RealDate(2026,10,14,12).valueOf();
globalThis.Date=class extends RealDate{constructor(...args){super(...(args.length?args:[fixed]));}static now(){return fixed;}};
try {
 const at=(day,hour,minute,second=0,millisecond=0)=>new RealDate(2026,10,day,hour,minute,second,millisecond).toISOString();
 const entries=[
  ['start','todo',at(14,0,0)],['end','waiting',at(14,23,59,59,999)],
  ['previous','todo',at(13,23,59,59,999)],['next','todo',at(15,0,0)],
  ['done','completed',at(14,12,0)],['cancelled','cancelled',at(14,12,0)],['no due','todo',null]
 ].map(([title,status,due_at],i)=>({id:String(i),title,status,due_at}));
 const todayUI=mountWork(other,{api:async()=>({work_items:entries,has_more:true}),url:r=>r});await flush();
 assert.equal(other.querySelector('[data-filter=today] strong').textContent,'2');
 other.querySelector('[data-filter=today]').click();
 assert.equal(other.querySelector('[name=filter]').value,'today');
 assert.deepEqual([...other.querySelectorAll('.wk-title')].map(x=>x.textContent).sort(),['end','start']);
 assert(other.textContent.includes('compromissos carregados'));
 other.querySelector('[name=filter]').value='attention';other.querySelector('[name=filter]').dispatchEvent(new dom.window.Event('change',{bubbles:true}));
 assert([...other.querySelectorAll('.wk-title')].some(x=>x.textContent==='previous'));
 todayUI.destroy();
} finally {globalThis.Date=RealDate;}
console.log('PASS: escaped content, explicit mutations, revision conflict preserves draft, tenant isolation, read-only and stale response cleanup.');
