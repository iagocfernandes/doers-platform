import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const {JSDOM}=await import(pathToFileURL(process.env.DOERS_UI_DOM_MODULE||new URL('../node_modules/jsdom/lib/api.js',import.meta.url).pathname));
const dom=new JSDOM('<main></main>',{url:'http://localhost'});globalThis.document=dom.window.document;globalThis.window=dom.window;
const RealDate=Date;const now='2026-11-16T02:30:00Z';globalThis.Date=class extends RealDate{constructor(...a){super(...(a.length?a:[now]));}static now(){return new RealDate(now).valueOf();}};
const {mountWork}=await import('../dist/work-ui.js');
const host=document.querySelector('main'),writes=[];
const snapshot={work_items:[
{id:'a',title:'Prazo',status:'todo',due_at:'2026-11-16T02:00:00Z',project_id:'p'},
{id:'b',title:'Execução',status:'waiting',assignee_profile_id:'agent',execution:{state:'pending',execute_at:'2026-11-15T08:00:00Z'}},
{id:'c',title:'Ambas',status:'todo',due_at:'2026-11-15T08:00:00Z',execution:{state:'completed',execute_at:'2026-11-15T09:00:00Z'}},
{id:'d',title:'Amanhã',status:'todo',due_at:'2026-11-16T03:00:00Z'},
{id:'e',title:'Finalizada',status:'completed',due_at:'2026-11-15T08:00:00Z'},
{id:'f',title:'Cancelada',status:'cancelled',due_at:'2026-11-15T08:00:00Z'},
{id:'g',title:'Agendamento cancelado',status:'todo',execution:{state:'cancelled',execute_at:'2026-11-15T08:00:00Z'}}],projects:[{id:'p',name:'Projeto'}],views:[{id:'v',name:'Hoje salvo',layout:'table',config:{filters:[{field:'quick_view',operator:'equals',value:'today'},{field:'project_id',operator:'equals',value:'p'}]}},{id:'v2',name:'Todas',layout:'table',config:{filters:[]}}],has_more:false};
const opts={api:async(u,o={})=>{if(o.method)writes.push(o);return snapshot;},url:p=>'/work'+p,profiles:[{id:'agent',name:'Agente'}],readOnly:true};
const flush=async()=>{for(let i=0;i<16;i++)await Promise.resolve();};const click=s=>host.querySelector(s).click();const change=(n,v)=>{const e=host.querySelector(`[name="${n}"]`);e.value=v;e.dispatchEvent(new dom.window.Event('change',{bubbles:true}));};
let ui=mountWork(host,opts);await flush();
assert.equal(host.querySelector('[data-quick-view=today] b').textContent,'3');click('[data-quick-view=today]');assert.equal(host.querySelectorAll('.wk-title').length,3);assert.equal(host.querySelector('[data-quick-view=today]').getAttribute('aria-pressed'),'true');
change('projectFilter','p');assert.equal(host.querySelectorAll('.wk-title').length,1);change('projectFilter','');change('search','Execução');assert.equal(host.querySelectorAll('.wk-title').length,1);change('search','');
click('[data-layout=board]');assert.equal(host.querySelectorAll('.wk-card').length,3);click('[data-layout=calendar]');assert.equal(host.querySelectorAll('.wk-day [data-open]').length,3);await ui.refresh();assert.equal(host.querySelector('[data-quick-view=today]').getAttribute('aria-pressed'),'true');ui.destroy();
ui=mountWork(host,opts);await flush();assert.equal(host.querySelector('[data-quick-view=today]').getAttribute('aria-pressed'),'true');click('[data-quick-view=today]');assert.equal(host.querySelectorAll('.wk-title').length,7);click('[data-quick-view=mine]');assert.equal(host.querySelectorAll('.wk-title').length,6);assert.match(host.querySelector('[data-quick-view=mine]').textContent,/Sob sua responsabilidade/);click('[data-quick-view=review]');assert.equal(host.querySelectorAll('.wk-title').length,1);
change('selectedView','v');assert.equal(host.querySelector('[data-quick-view=today]').getAttribute('aria-pressed'),'true');assert.equal(host.querySelectorAll('.wk-title').length,1);change('selectedView','v2');assert.equal(host.querySelector('[data-quick-view=today]').getAttribute('aria-pressed'),'false');assert.equal(host.querySelectorAll('.wk-title').length,7);assert.deepEqual(writes,[]);ui.destroy();
const saved=[];ui=mountWork(host,{...opts,readOnly:false,api:async(u,o={})=>{if(o.method)saved.push(o.body);return snapshot;}});await flush();click('[data-quick-view=today]');click('[data-action=save-view]');const name=host.querySelector('.wk-dialog [name=name]');name.value='Meu hoje';name.dispatchEvent(new dom.window.Event('input',{bubbles:true}));host.querySelector('.wk-form').dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));await flush();assert.deepEqual(saved[0].filters,undefined);assert.deepEqual(saved[0].config.filters,[{field:'quick_view',operator:'equals',value:'today'}]);ui.destroy();console.log('PASS: quick views, São Paulo dates, ownership, filters, saved views, layouts and read-only.');
