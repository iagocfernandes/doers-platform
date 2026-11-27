import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';

const {JSDOM}=await import(pathToFileURL(process.env.DOERS_UI_DOM_MODULE||new URL('../node_modules/jsdom/lib/api.js',import.meta.url).pathname));
const dom=new JSDOM('<main></main>',{url:'http://localhost'});
globalThis.document=dom.window.document;globalThis.window=dom.window;
const {mountTaskManagerSelector}=await import('../dist/task-manager-selector.js');
const scope={organizationId:'00000000-0000-4000-8000-000000000001',agentId:'00000000-0000-4000-8000-000000000002',profileId:'default'};
let state={organization_id:scope.organizationId,agent_id:scope.agentId,profile_id:scope.profileId,manager:'doers',revision:2,read_only:false,notion_ready:true,runtime_ready:true};
const calls=[];
const api=async(_url,options={})=>{calls.push(options);if(options.method==='POST'){assert.deepEqual(Object.keys(options.body).sort(),['expected_revision','idempotency_key','manager']);assert.equal(options.body.manager,'notion');state={...state,manager:'notion',revision:3};}return structuredClone(state)};
const tick=()=>new Promise(resolve=>setTimeout(resolve,20));
const root=document.querySelector('main');let view=mountTaskManagerSelector(root,{api,url:()=>'/api/agents/a/task-manager?organization_id=o&profile_id=default',...scope,owner:true});
await tick();assert.match(root.textContent,/Gestor de tarefas/);assert.equal(root.querySelector('[value=doers]').checked,true);
root.querySelector('[value=notion]').click();assert.match(root.textContent,/Revisar alteração/);assert.equal(calls.length,1);
root.querySelector('[data-task-manager-confirm]').click();await tick();assert.equal(state.manager,'notion');assert.match(root.textContent,/Gestor confirmado/);assert.equal(calls.filter(call=>call.method==='POST').length,1);view.destroy();

state={...state,manager:'doers',revision:4,notion_ready:false,runtime_ready:true};view=mountTaskManagerSelector(root,{api,url:()=>'/task-manager',...scope,owner:true});await tick();const unavailable=root.querySelector('[value=notion]');assert.equal(unavailable.disabled,true);assert.match(root.textContent,/Autorize uma fonte/);view.destroy();
state={...state,notion_ready:true,runtime_ready:false};view=mountTaskManagerSelector(root,{api,url:()=>'/task-manager',...scope,owner:true});await tick();assert.equal(root.querySelector('[value=notion]').disabled,true);assert.match(root.textContent,/confirmação dos runtimes/);view.destroy();
state={...state,read_only:true,runtime_ready:true};view=mountTaskManagerSelector(root,{api,url:()=>'/task-manager',...scope,owner:false});await tick();assert.equal(root.querySelector('[value=notion]').disabled,true);assert.match(root.textContent,/apenas consultar/);view.destroy();
console.log('task manager selector DOM: owner review, unavailable Notion, runtime fence and read-only states: ok');
