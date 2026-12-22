import test from 'node:test';
import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';
import {mountProvider} from '../dist/provider-ui.js';
const flush=async()=>{for(let i=0;i<25;i++)await Promise.resolve();};
const snapshot=model=>({revision:'a'.repeat(64),enabled:true,profile_id:'ana',connection:{provider:'openai',method:'api_key',model,status:'configured'},capabilities:{models:true,api_key:true}});
const scoped={organization_id:'A',agent_id:'parent',profile_id:'ana',enabled:true,capabilities:{subscription:true}};
const waiting={...scoped,attempt:{id:'one',method:'subscription',status:'awaiting_user',expires_at:new Date(Date.now()+60000).toISOString(),challenge:{user_code:'TEST-ONLY',verification_uri:'https://auth.openai.com/test'}}};
const denied=()=>{throw Object.assign(new Error('private detail'),{status:403})};
async function resume(t,reply){
 const dom=new JSDOM('<main></main>',{url:'https://panel.example.test'});globalThis.document=dom.window.document;
 dom.window.HTMLDialogElement.prototype.showModal=function(){this.open=true};
 dom.window.HTMLDialogElement.prototype.close=function(){this.open=false};
 t.mock.timers.enable({apis:['setTimeout']});
 const root=document.querySelector('main'),calls=[];
 const ui=mountProvider(root,{organizationId:'A',parentId:'parent',profileId:'ana',url:s=>s,api:async(path,options)=>{
  calls.push([options.method||'GET',path]);return calls.length===1?waiting:reply(path);
 }});
 t.after(()=>{ui.destroy();dom.window.close()});
 await flush();root.querySelector('[data-resume]').click();
 assert.match(root.textContent,/TEST-ONLY/);assert.equal(root.querySelector('dialog a').href,waiting.attempt.challenge.verification_uri);
 assert(root.querySelector('[data-countdown]'));assert(root.querySelector('[data-cancel]'));
 return {root,calls,tick:async()=>{t.mock.timers.tick(2000);await flush()}};
}
for(const action of ['poll','cancel'])test(`403 on ${action} clears resumed authorization until an authorized reread`,async t=>{
 let restored=false;
 const {root,calls,tick}=await resume(t,path=>restored&&path===''?scoped:denied());
 if(action==='poll')await tick();else{root.querySelector('[data-cancel]').click();await flush()}
 assert.deepEqual(calls,[['GET',''],action==='poll'?['GET','/attempts/one']:['POST','/attempts/one/cancel']]);
 assert.doesNotMatch(root.textContent,/TEST-ONLY|private detail|Preparando/);
 assert.equal(root.querySelector('a,[data-countdown],[data-cancel],[data-resume],[data-retry],[data-sub],[data-key]'),null);
 assert.match(root.querySelector('dialog').textContent,/acesso/);await tick();assert.equal(calls.length,2);
 root.querySelector('[data-close]').click();assert.equal(root.querySelector('dialog'),null);
 root.querySelector('[data-refresh]').click();await flush();assert.equal(root.querySelector('[data-sub]'),null);
 restored=true;root.querySelector('[data-refresh]').click();await flush();assert(root.querySelector('[data-sub]'));
 assert.deepEqual(calls.slice(2),[['GET',''],['GET','']]);
});
test('resume polls the same attempt without creating another and removes resume on failure',async t=>{
 const {root,calls,tick}=await resume(t,()=>({...scoped,attempt:{id:'one',status:'failed'}}));
 await tick();assert.deepEqual(calls,[['GET',''],['GET','/attempts/one']]);
 assert.match(root.textContent,/Não foi possível concluir/);assert.equal(root.querySelector('.provider-code,a,[data-resume]'),null);
});
function assertEnded(root,message){
 assert.match(root.querySelector('dialog').textContent,message);
 assert.equal(root.querySelector('.provider-code,a,[data-countdown],[data-cancel],[data-resume]'),null);
 assert(root.querySelector('[data-close]'));
}
test('terminal poll wins even when concurrent cancellation fails',async t=>{
 const poll=Promise.withResolvers(),cancel=Promise.withResolvers();
 const {root,tick}=await resume(t,path=>path.endsWith('/cancel')?cancel.promise:poll.promise);
 await tick();root.querySelector('[data-cancel]').click();
 poll.resolve({...scoped,attempt:{id:'one',status:'failed'}});await flush();
 const clearedImmediately=!root.querySelector('.provider-code');
 cancel.reject(new Error('offline'));await flush();
 assertEnded(root,/Não foi possível concluir a conexão/);assert(clearedImmediately);
});
test('repeated clicks and Escape share one cancellation',async t=>{
 const cancel=Promise.withResolvers(),duplicate=Promise.withResolvers();let posts=0;
 const {root,calls,tick}=await resume(t,()=>++posts===1?cancel.promise:duplicate.promise);
 root.querySelector('[data-cancel]').click();root.querySelector('[data-cancel]').click();
 root.querySelector('dialog').dispatchEvent(new document.defaultView.Event('cancel',{cancelable:true}));
 cancel.resolve({...scoped,attempt:{id:'one',status:'cancelled'}});await flush();
 if(posts>1)duplicate.reject({status:409});await tick();
 assert.deepEqual(calls,[['GET',''],['POST','/attempts/one/cancel']]);
 assertEnded(root,/Conexão cancelada/);
});
test('403 from a concurrent poll blocks a late cancellation result',async t=>{
 const poll=Promise.withResolvers(),cancel=Promise.withResolvers();
 const {root,tick}=await resume(t,path=>path.endsWith('/cancel')?cancel.promise:poll.promise);
 await tick();root.querySelector('[data-cancel]').click();
 poll.reject({status:403});await flush();
 assertEnded(root,/acesso/);
 cancel.resolve({...scoped,attempt:{id:'one',status:'cancelled'}});await flush();
 assertEnded(root,/acesso/);assert.equal(root.querySelector('[data-retry],[data-sub]'),null);
});
test('a failed cancellation allows a deliberate retry',async t=>{
 let posts=0;
 const {root}=await resume(t,()=>{
  if(++posts===1)throw new Error('offline');
  return {...scoped,attempt:{id:'one',status:'cancelled'}};
 });
 root.querySelector('[data-cancel]').click();await flush();
 assert.match(root.querySelector('dialog').textContent,/Tente novamente/);
 root.querySelector('[data-cancel]').click();await flush();
 assert.equal(posts,2);assertEnded(root,/Conexão cancelada/);
});
test('late poll cannot restore a challenge after cancellation was denied',async t=>{
 const late=Promise.withResolvers();
 const {root,tick}=await resume(t,path=>path.endsWith('/cancel')?denied():late.promise);
 await tick();root.querySelector('[data-cancel]').click();await flush();
 late.resolve({...waiting,attempt:{...waiting.attempt,challenge:{...waiting.attempt.challenge,user_code:'LATE'}}});await flush();
 assert.doesNotMatch(root.textContent,/LATE|TEST-ONLY/);assert.match(root.textContent,/acesso/);
});
test('a late denial from a cancelled attempt cannot interrupt its replacement',async t=>{
 const late=Promise.withResolvers();
 const {root,tick,calls}=await resume(t,path=>{
  if(path.endsWith('/cancel'))return {...scoped,attempt:{id:'one',status:'cancelled'}};
  if(path==='/subscription')return {...waiting,attempt:{...waiting.attempt,id:'two',challenge:{...waiting.attempt.challenge,user_code:'NEW'}}};
  return late.promise;
 });
 await tick();root.querySelector('[data-cancel]').click();await flush();
 assert.equal(root.querySelector('[data-resume]'),null);
 root.querySelector('[data-retry]').click();await flush();
 late.reject({status:403});await flush();
 assert.equal(root.querySelector('.provider-code').textContent,'NEW');assert.doesNotMatch(root.textContent,/acesso/);
 assert.deepEqual(calls.slice(2),[['POST','/attempts/one/cancel'],['POST','/subscription']]);
});
for(const [field,value] of [['organization_id','B'],['agent_id','other'],['profile_id','default']])test(`recovery rejects a different ${field}`,async t=>{
 const {root,tick}=await resume(t,path=>path===''?{...waiting,[field]:value}:denied());
 await tick();root.querySelector('[data-close]').click();root.querySelector('[data-refresh]').click();await flush();
 assert.equal(root.querySelector('[data-resume],[data-sub],a'),null);assert(root.querySelector('[data-refresh]'));
});
test('catalog must confirm company, parent and profile, including the root',async()=>{
 const dom=new JSDOM('<main></main>',{url:'https://panel.example.test'});globalThis.document=dom.window.document;const root=document.querySelector('main');
 for(const change of [{organization_id:'B'},{agent_id:'other'},{profile_id:'ana'},{organization_id:undefined}]){
  const valid={...snapshot('first'),organization_id:'A',agent_id:'parent',profile_id:'default'};
  const ui=mountProvider(root,{organizationId:'A',parentId:'parent',url:s=>s,api:async url=>url==='/models'?{...valid,...change,models:[{id:'private-model'}]}:valid});
  await flush();assert(!root.textContent.includes('private-model'));ui.destroy();
 }
 dom.window.close();
});
test('a late save cannot confirm a change after switching company or profile',async()=>{
 const dom=new JSDOM('<main></main>',{url:'https://panel.example.test'});globalThis.document=dom.window.document;const root=document.querySelector('main');
 for(const [org,pid] of [['B','ana'],['A','bia']]){
  dom.window.sessionStorage.clear(); // independent tab fixture
  const pending=Promise.withResolvers();
  function mount(organizationId,profileId,model){
   const data={...snapshot(model),organization_id:organizationId,agent_id:'parent',profile_id:profileId};
   return mountProvider(root,{organizationId,parentId:'parent',profileId,url:s=>s,api:async url=>url==='/model'?pending.promise:{...data,models:[{id:model},{id:'second'}]}});
  }
  const a=mount('A','ana','first');await flush();root.querySelector('select').value='second';
  root.querySelector('form').dispatchEvent(new dom.window.Event('submit',{cancelable:true}));await flush();
  assert.match(root.textContent,/Salvando/);a.destroy();const b=mount(org,pid,'current');await flush();
  pending.resolve({...snapshot('second'),organization_id:'A',agent_id:'parent'});await flush();
  assert.equal(root.querySelector('select').value,'current');assert.doesNotMatch(root.textContent,/Modelo padrão salvo|first/);b.destroy();
 }
 dom.window.close();
});
test('default model uses the scoped catalog and saves without reconnecting credentials',async()=>{
 const dom=new JSDOM('<main></main>',{url:'https://panel.example.test'});globalThis.document=dom.window.document;const root=document.querySelector('main'),calls=[];
 const ui=mountProvider(root,{profileId:'ana',url:s=>'/ana/provider'+s,api:async(url,options={})=>{calls.push({url,options});if(options.body)return {...snapshot('second'),provider:'openai',model:'second',status:'saved',previous_revision:options.body.revision,revision:'b'.repeat(64),idempotency_key:options.body.idempotency_key};if(url.endsWith('/models'))return {...snapshot(calls.some(c=>c.options.body)?'second':'first'),models:[{id:'first',name:'Primeiro'},{id:'second',name:'Segundo'}]};return snapshot(options.body?.model||'first');}});
 await flush();let select=root.querySelector('[data-model-select]');assert(select);assert.equal(select.value,'first');select.value='second';select.dispatchEvent(new dom.window.Event('change'));assert(!root.querySelector('[data-model-save]').disabled);
 root.querySelector('form').dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));await flush();assert.equal(root.querySelector('[data-model-select]').value,'second');assert.match(root.textContent,/Modelo padrão salvo/);
 const write=calls.find(c=>c.options.method==='POST');assert.equal(write.url,'/ana/provider/model');assert.equal(write.options.body.model,'second');assert(write.options.body.idempotency_key);assert.equal(write.options.body.revision,'a'.repeat(64));assert.equal(calls.filter(c=>/api-key|subscription/.test(c.url)).length,0);ui.destroy();dom.window.close();
});
test('definitive refusals release the pending save and refresh failure keeps confirmation',async()=>{
 const dom=new JSDOM('<main></main>',{url:'https://panel.example.test'});globalThis.document=dom.window.document;const root=document.querySelector('main');let fail=true,list=0;
 const ui=mountProvider(root,{profileId:'ana',url:s=>s,api:async(url,options={})=>{
  if(options.body){if(fail)throw Object.assign(new Error('Recusado'),{status:403,code:'provider_access_required'});return {provider:'openai',model:'second',status:'saved',previous_revision:options.body.revision,revision:'b'.repeat(64),idempotency_key:options.body.idempotency_key};}
  if(url==='/models'){if(++list>1&&!fail)throw Object.assign(new Error('x'),{status:503});return {...snapshot('first'),models:[{id:'first'},{id:'second'}]};}
  return snapshot('first');}});
 const submit=async()=>{await flush();root.querySelector('select').value='second';root.querySelector('form').dispatchEvent(new dom.window.Event('submit',{cancelable:true}));await flush();};
 await submit();assert.equal(dom.window.sessionStorage.length,0);assert.doesNotMatch(root.textContent,/Não repita/);
 ui.destroy();fail=false;list=0;const again=mountProvider(root,{profileId:'ana',url:s=>s,api:async(url,options={})=>{
  if(options.body)return {profile_id:'ana',provider:'openai',model:'second',status:'saved',previous_revision:options.body.revision,revision:'b'.repeat(64),idempotency_key:options.body.idempotency_key};
  if(url==='/models'&&++list>1)throw Object.assign(new Error('x'),{status:503});return {...snapshot('first'),models:[{id:'first'},{id:'second'}]};}});
 await submit();assert.match(root.textContent,/Modelo padrão salvo/);assert.equal(dom.window.sessionStorage.length,0);again.destroy();dom.window.close();
});
test('viewer cannot edit and an unconfirmed profile cannot expose another catalog',async()=>{
 const dom=new JSDOM('<main></main>',{url:'https://panel.example.test'});globalThis.document=dom.window.document;const root=document.querySelector('main');
 let ui=mountProvider(root,{profileId:'ana',readOnly:true,url:s=>s,api:async()=>snapshot('first')});await flush();assert.equal(root.querySelector('form'),null);ui.destroy();
 ui=mountProvider(root,{profileId:'ana',url:s=>s,api:async url=>url==='/models'?{...snapshot('first'),profile_id:'other',models:[{id:'private-model'}]}:snapshot('first')});await flush();assert.equal(root.querySelector('[data-model-select]'),null);assert(!root.textContent.includes('private-model'));ui.destroy();dom.window.close();
});
test('late catalog response after disposal cannot redraw a new agent',async()=>{
 const dom=new JSDOM('<main></main>',{url:'https://panel.example.test'});globalThis.document=dom.window.document;const root=document.querySelector('main');let resolve;
 const ui=mountProvider(root,{profileId:'ana',url:s=>s,api:async url=>url==='/models'?new Promise(r=>resolve=r):snapshot('first')});await flush();ui.destroy();root.textContent='Outro agente';resolve({...snapshot('first'),models:[{id:'first'}]});await flush();assert.equal(root.textContent,'Outro agente');dom.window.close();
});
