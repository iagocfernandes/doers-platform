import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';

const {JSDOM}=await import(pathToFileURL(process.env.DOERS_UI_DOM_MODULE||new URL('../node_modules/jsdom/lib/api.js',import.meta.url).pathname));
const dom=new JSDOM('<main></main>',{url:'http://localhost'});
globalThis.document=dom.window.document;
globalThis.window=dom.window;
const {mountWork}=await import('../dist/work-ui.js');
const host=document.querySelector('main'),calls=[];
const ui=mountWork(host,{taskManager:'notion',storageScope:'fixture',actorId:'fixture',url:path=>'/work'+path,api:async url=>{
 calls.push(url);
 if(url.includes('/workspace-pages'))return {pages:[]};
 throw Error('A interface externa não deve consultar tarefas: '+url);
}});
const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
await tick();await tick();
assert.match(host.textContent,/Notion gerencia as tarefas/);
assert.match(host.textContent,/Nova página/);
assert.equal(host.querySelector('[data-action="new"]'),null);
assert.equal(host.querySelector('[data-open]'),null);
assert.equal(ui.openCreate({title:'Não criar'}),false);
assert.equal(await ui.openItem('task-id'),false);
assert.equal(host.querySelector('.wk-dialog'),null);
assert.ok(calls.length>0);
assert.ok(calls.every(url=>url.includes('/workspace-')));
ui.destroy();
console.log('external task manager DOM: ok');
