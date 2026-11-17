import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {JSDOM} from 'jsdom';
import {createIntegrationRuntime} from '../dist/integration-runtime.js';

const dom=new JSDOM('<main></main>',{url:'https://panel.example/',runScripts:'outside-only'});
globalThis.document=dom.window.document;
const scope={organizationId:'org',agentId:'agent',profileId:'profile'};
const envelope={organization_id:'org',agent_id:'agent',profile_id:'profile',runtime_available:true};
const state='s'.repeat(43),redirect='https://panel.example/oauth/callback';
const row={id:'row',revision:1,name:'Example',auth_type:'oauth2',settings:{authorization_url:'https://auth.example/authorize',redirect_uri:redirect}};
const tool={name:'lookup',description:'Lookup',input_schema:{type:'object',properties:{query:{type:'string'}},required:['query']}};
let connection={id:row.id,revision:1,state:'verified',tools:[tool]},calls=[],failure=null,wrongScope=false;
class Channel {static instances=[];constructor(name){this.name=name;this.closed=false;Channel.instances.push(this)} close(){this.closed=true} postMessage(value){this.sent=value}}
globalThis.BroadcastChannel=Channel;
const api=async(path,options={})=>{
 calls.push({path,options});
 if(failure&&path.endsWith('/execute'))throw {code:failure};
 const base={...envelope,...(wrongScope?{profile_id:'other'}:{})};
 if(path==='/runtime')return {...base,connections:[connection]};
 if(path.endsWith('/runtime'))return {...base,connection};
 if(path.endsWith('/authorize'))return {...base,connection,authorization:{attempt_id:'attempt',url:`https://auth.example/authorize?response_type=code&state=${state}&code_challenge=abc&code_challenge_method=S256`}};
 return {...base,connection,execution:{result:{ok:true}}};
};
const flush=async()=>{for(let i=0;i<20;i++)await Promise.resolve()};
const root=document.querySelector('main');
const mount=(options={})=>createIntegrationRuntime({api,url:x=>x,...scope,...options});
const render=view=>{root.innerHTML=view.controls(row);view.bind(root,id=>id===row.id?row:null)};
const click=s=>{const el=document.querySelector(s);assert(el,s);el.click()};
const submit=s=>{const el=document.querySelector(s);assert(el,s);el.dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}))};
const change=(el,type='change')=>el.dispatchEvent(new dom.window.Event(type,{bubbles:true}));
let view;
try{
 view=mount();assert.equal(calls.length,0,'construction does not authorize or execute');await view.refresh();render(view);assert.deepEqual(calls.map(c=>c.path),['/runtime']);
 view.destroy();calls=[];wrongScope=true;view=mount();await view.refresh();render(view);assert.match(root.textContent,/não verificada/);assert(!root.querySelector('[data-runtime-tools]'));view.destroy();wrongScope=false;
 view=mount({readOnly:true});await view.refresh();render(view);assert.equal(root.querySelectorAll('button').length,0);view.destroy();calls=[];
 view=mount();await view.refresh();render(view);click('[data-runtime-authorize]');await flush();assert.equal(calls.filter(c=>c.options.method==='POST').length,1);
 const link=new URL(document.querySelector('[data-open-authorization]').href);assert.equal(link.searchParams.get('state'),state);assert.equal(link.searchParams.get('code_challenge_method'),'S256');assert(link.searchParams.get('code_challenge'));
 const channel=Channel.instances.at(-1);assert.equal(channel.name,'doers-integration-oauth-'+state);
 channel.onmessage({data:{type:'doers:integration-oauth',state:'wrong',code:'abc',redirect_uri:redirect}});channel.onmessage({data:{type:'doers:integration-oauth',state,code:'abc',redirect_uri:'https://evil.example/'}});await flush();assert(!calls.some(c=>c.path.endsWith('/complete-authorization')));
 const input=document.querySelector('[data-return-url]');input.value=redirect+'?state=wrong&code=abc';submit('[data-complete-authorization]');await flush();assert(!calls.some(c=>c.path.endsWith('/complete-authorization')));
 input.value=redirect+'?state='+state+'&code=abc';submit('[data-complete-authorization]');await flush();const complete=calls.find(c=>c.path.endsWith('/complete-authorization'));assert.equal(complete.options.body.attempt_id,'attempt');assert.equal(complete.options.body.code,'abc');assert(channel.closed);
 click('[data-runtime-close]');render(view);click('[data-runtime-tools]');await flush();let approval=document.querySelector('[data-approve-execution]'),args=document.querySelector('[data-tool-arguments]'),run=document.querySelector('[data-run-tool]');approval.checked=true;change(approval);assert.equal(run.disabled,false);args.value='{"query":"first"}';change(args,'input');assert.equal(approval.checked,false);assert.equal(run.disabled,true);submit('form');assert(!calls.some(c=>c.path.endsWith('/execute')));
 approval.checked=true;change(approval);failure='temporary_failure';submit('form');await flush();const first=calls.filter(c=>c.path.endsWith('/execute')).at(-1).options.body;submit('form');await flush();const retry=calls.filter(c=>c.path.endsWith('/execute')).at(-1).options.body;assert.equal(first.idempotency_key,retry.idempotency_key);
 args.value='{"query":"second"}';change(args,'input');approval.checked=true;change(approval);failure='integration_execution_uncertain';submit('form');await flush();const executions=calls.filter(c=>c.path.endsWith('/execute'));assert.notEqual(executions.at(-1).options.body.idempotency_key,first.idempotency_key);assert.equal(run.disabled,true);submit('form');await flush();assert.equal(calls.filter(c=>c.path.endsWith('/execute')).length,executions.length);
 view.destroy();assert.equal(document.querySelector('[role=dialog]'),null);assert.equal(args.value,'');
 let resolvePending,signal,changes=0;const pendingApi=(_path,options)=>{signal=options.signal;return new Promise(resolve=>{resolvePending=resolve})};
 view=createIntegrationRuntime({api:pendingApi,url:x=>x,...scope,onChange:()=>changes++});render(view);click('[data-runtime-authorize]');await flush();assert(document.querySelector('[role=dialog]'));view.destroy();assert(signal.aborted);assert.equal(document.querySelector('[role=dialog]'),null);resolvePending({...envelope,connection,authorization:{attempt_id:'attempt',url:`https://auth.example/authorize?state=${state}`}});await flush();assert.equal(changes,0);assert.equal(document.querySelector('[role=dialog]'),null);
 view=mount();await view.refresh();render(view);view.setReadOnly(true);render(view);assert.equal(root.querySelectorAll('button').length,0,'role downgrade hides all runtime actions');view.destroy();
 const callbackSource=await readFile(new URL('../dist/integration-oauth-callback.js',import.meta.url),'utf8');
 const callback=new JSDOM('<p data-callback-status></p><button data-copy-return hidden></button>',{url:redirect+'?state='+state+'&code=abc',runScripts:'outside-only'});callback.window.BroadcastChannel=Channel;callback.window.eval(callbackSource);assert.equal(callback.window.location.search,'');assert.equal(callback.window.document.querySelector('[data-copy-return]').hidden,false);assert.equal(Channel.instances.at(-1).sent.redirect_uri,redirect);assert(Channel.instances.at(-1).closed);callback.window.close();
 const invalid=new JSDOM('<p data-callback-status></p><button data-copy-return hidden></button>',{url:redirect+'?state='+state+'&state=duplicate&code=abc',runScripts:'outside-only'});invalid.window.BroadcastChannel=Channel;const count=Channel.instances.length;invalid.window.eval(callbackSource);assert.equal(Channel.instances.length,count);assert.equal(invalid.window.document.querySelector('[data-copy-return]').hidden,true);invalid.window.close();
 console.log('PASS: explicit actions, scope, read-only, OAuth return and channel, approval, idempotency, uncertain blocking and cleanup (local DOM).');
}finally{view?.destroy();dom.window.close();delete globalThis.BroadcastChannel}
