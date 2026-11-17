import test from 'node:test';
import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';
import {mountProvider} from '../dist/provider-ui.js';
const flush=async()=>{for(let i=0;i<25;i++)await Promise.resolve();};
const snapshot=model=>({enabled:true,profile_id:'ana',connection:{provider:'openai',method:'api_key',model,status:'configured'},capabilities:{models:true,api_key:true}});
test('default model uses the scoped catalog and saves without reconnecting credentials',async()=>{
 const dom=new JSDOM('<main></main>');globalThis.document=dom.window.document;const root=document.querySelector('main'),calls=[];
 const ui=mountProvider(root,{profileId:'ana',url:s=>'/ana/provider'+s,api:async(url,options={})=>{calls.push({url,options});if(url.endsWith('/models'))return {...snapshot('first'),models:[{id:'first',name:'Primeiro'},{id:'second',name:'Segundo'}]};return snapshot(options.body?.model||'first');}});
 await flush();let select=root.querySelector('[data-model-select]');assert(select);assert.equal(select.value,'first');select.value='second';select.dispatchEvent(new dom.window.Event('change'));assert(!root.querySelector('[data-model-save]').disabled);
 root.querySelector('form').dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));await flush();assert.equal(root.querySelector('[data-model-select]').value,'second');assert.match(root.textContent,/Modelo padrão salvo/);
 const write=calls.find(c=>c.options.method==='POST');assert.equal(write.url,'/ana/provider/model');assert.equal(write.options.body.model,'second');assert(write.options.body.idempotency_key);assert.equal(calls.filter(c=>/api-key|subscription/.test(c.url)).length,0);ui.destroy();dom.window.close();
});
test('viewer cannot edit and an unconfirmed profile cannot expose another catalog',async()=>{
 const dom=new JSDOM('<main></main>');globalThis.document=dom.window.document;const root=document.querySelector('main');
 let ui=mountProvider(root,{profileId:'ana',readOnly:true,url:s=>s,api:async()=>snapshot('first')});await flush();assert.equal(root.querySelector('form'),null);ui.destroy();
 ui=mountProvider(root,{profileId:'ana',url:s=>s,api:async url=>url==='/models'?{...snapshot('first'),profile_id:'other',models:[{id:'private-model'}]}:snapshot('first')});await flush();assert.equal(root.querySelector('[data-model-select]'),null);assert(!root.textContent.includes('private-model'));ui.destroy();dom.window.close();
});
test('late catalog response after disposal cannot redraw a new agent',async()=>{
 const dom=new JSDOM('<main></main>');globalThis.document=dom.window.document;const root=document.querySelector('main');let resolve;
 const ui=mountProvider(root,{profileId:'ana',url:s=>s,api:async url=>url==='/models'?new Promise(r=>resolve=r):snapshot('first')});await flush();ui.destroy();root.textContent='Outro agente';resolve({...snapshot('first'),models:[{id:'first'}]});await flush();assert.equal(root.textContent,'Outro agente');dom.window.close();
});
