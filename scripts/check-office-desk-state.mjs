import assert from 'node:assert/strict';
import {mountOffice} from '../dist/office-live.js';
const {JSDOM}=await import(process.env.DOERS_UI_DOM_MODULE||'jsdom');
const dom=new JSDOM('<main id="office"></main>',{url:'https://fixture.test',pretendToBeVisual:true});globalThis.window=dom.window;globalThis.document=dom.window.document;
globalThis.requestAnimationFrame=()=>1;globalThis.cancelAnimationFrame=()=>{};const nativeTimer=globalThis.setTimeout;globalThis.setTimeout=()=>1;globalThis.clearTimeout=()=>{};
const flush=async()=>{for(let i=0;i<30;i++)await Promise.resolve();};const now=new Date().toISOString();const profiles=[{id:'default',name:'Steve',status:'working',active_work_count:1,observed_at:now},{id:'other',name:'Outro',status:'idle',active_work_count:0,observed_at:now}];const host=document.querySelector('#office');const office=mountOffice(host,{data:{profiles,observed_at:now},onAction:async()=>({enabled:false,conversations:[]})});
const actor=()=>host.querySelector('.ol-actor[data-agent=default]');const update=patch=>{Object.assign(profiles[0],patch);office.update({profiles,observed_at:now});};
try{
 await flush();assert.equal(actor().dataset.workActivity,'working');assert.equal(actor().dataset.destination,'home:0');assert(actor().querySelector('.ol-person-seated svg'));
 update({status:'waiting_for_approval'});assert.equal(actor().dataset.workActivity,'waiting','approval is seated waiting, never typing');
 update({status:'queued'});assert.equal(actor().dataset.workActivity,'waiting');
 update({status:'offline'});assert.equal(actor().dataset.workActivity,'');
 update({status:'working',observed_at:'2020-01-01T00:00:00Z'});assert.equal(actor().dataset.workActivity,'','old evidence cannot animate current work');
 update({status:'idle',active_work_count:0,observed_at:now});assert.equal(actor().dataset.workActivity,'');
 update({status:'working',active_work_count:1});assert.equal(actor().dataset.workActivity,'working');assert.equal(host.querySelector('.ol-actor[data-agent=other]').dataset.workActivity,'','activity never leaks into another profile');
 office.destroy();assert.equal(host.children.length,0);console.log('PASS desk activity uses current per-profile evidence; queued/approval do not type; stale/offline/idle reset; 2D pose keeps appearance markup');
}finally{office.destroy();globalThis.setTimeout=nativeTimer;dom.window.close();}
