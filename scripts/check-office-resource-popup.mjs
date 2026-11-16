import assert from 'node:assert/strict';
import {mountOfficeResourcePopup} from '../dist/office-resource-popup.js';
import {mountWork} from '../dist/work-ui.js';
import {mountOffice} from '../dist/office-live.js';
const {JSDOM}=await import(process.env.DOERS_UI_DOM_MODULE||'jsdom');
const dom=new JSDOM('<button id="invoker">Quadro</button><main id="office"></main>',{url:'https://fixture.test',pretendToBeVisual:true});
globalThis.window=dom.window;globalThis.document=dom.window.document;
globalThis.requestAnimationFrame=()=>1;globalThis.cancelAnimationFrame=()=>{};
const realTimer=globalThis.setTimeout;const timers=new Map();let timer=0;globalThis.setTimeout=(fn,delay)=>{timers.set(++timer,{fn,delay});return timer;};globalThis.clearTimeout=id=>timers.delete(id);
const flush=async()=>{for(let i=0;i<30;i++)await Promise.resolve();};
const event=key=>new dom.window.KeyboardEvent('keydown',{key,bubbles:true,cancelable:true});
let view=null,expanded=0;const visibility=[];
const popup=mountOfficeResourcePopup({resource:'work',title:'Tarefas',onVisibility:value=>{visibility.push(value);view?.setVisible(value);},onExpand:()=>expanded++});
let writes=0;const api=async(_url,options={})=>{if(options.method)writes++;return {shared:true,work_items:[{id:'one',title:'Entrega',revision:'r1',status:'todo'}],projects:[],property_definitions:[],views:[]};};
try{
 const invoker=document.querySelector('#invoker');invoker.focus();popup.show(invoker);assert.equal(popup.isOpen(),true);assert.equal(document.activeElement,popup.root.querySelector('h2'));
 view=mountWork(popup.body,{api,url:r=>'/scoped/work'+r,embedded:true,loadEditor:async()=>({mountTaskEditor:host=>{host.innerHTML='<p>Editor</p>';return {destroy(){}};}})});await flush();view.openCreate({title:'Rascunho'});await flush();assert.equal(popup.body.querySelector('.wk-dialog').getAttribute('aria-modal'),'false');
 popup.body.querySelector('[data-date-open=due_at]').click();assert(document.querySelector('.wk-date-picker'));popup.root.querySelector('[data-or=close]').click();assert.equal(document.querySelector('.wk-date-picker'),null);assert.equal(popup.isOpen(),false);assert.equal(document.body.classList.contains('work-dialog-open'),false);assert.equal(document.activeElement,invoker);
 popup.show(invoker);assert.equal(popup.body.querySelector('[name=title]').value,'Rascunho');assert.equal(document.body.classList.contains('work-dialog-open'),true);
 // Escape closes the task first; the Office window remains available.
 popup.body.querySelector('[name=title]').dispatchEvent(event('Escape'));assert.equal(popup.body.querySelector('.wk-dialog'),null);assert.equal(popup.isOpen(),true);
 popup.root.querySelector('[data-or=expand]').click();assert.equal(expanded,1);assert.equal(writes,0);
 popup.root.querySelector('h2').dispatchEvent(event('Escape'));assert.equal(popup.isOpen(),false);assert.deepEqual(visibility,[true,false,true,false]);
 popup.show(invoker);view.openCreate({title:'Move draft'});const body=popup.body;body.remove();popup.destroy();document.body.append(body);view.setEmbedded(false);view.setVisible(true);assert.equal(body.querySelector('[name=title]').value,'Move draft');assert.equal(body.querySelector('.wk-dialog').getAttribute('aria-modal'),'true');view.destroy();view=null;
 const resources=[];const office=mountOffice(document.querySelector('#office'),{data:{profiles:[]},onOpenResource:(resource,button)=>resources.push([resource,button])});
 for(const resource of ['work','processes']){document.querySelector(`.ol-zone[data-resource="${resource}"]`).click();document.querySelector(`.ol-resource-shortcuts [data-resource="${resource}"]`).click();}
 assert.deepEqual(resources.map(r=>r[0]),['work','work','processes','processes']);assert(resources.every(r=>r[1].tagName==='BUTTON'));office.destroy();assert.equal(document.querySelector('#office').innerHTML,'');
 console.log('PASS Office resource window: draft retention, transfer without writes, nested Escape, visibility/body cleanup, 2D object + keyboard button actions');
}finally{view?.destroy();popup.destroy();globalThis.setTimeout=realTimer;dom.window.close();}
