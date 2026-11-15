import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';
const {JSDOM}=await import(pathToFileURL(process.env.DOERS_UI_DOM_MODULE||new URL('../node_modules/jsdom/lib/api.js',import.meta.url).pathname));
const {renderWorkDateField,mountWorkDatePicker}=await import('../dist/work-date-picker.js');
process.env.TZ='Pacific/Honolulu';
const dom=new JSDOM('<main></main><button id="outside">Outro controle</button>',{url:'http://localhost'}),doc=dom.window.document,host=doc.querySelector('main');
const q=s=>doc.querySelector(s),click=s=>{assert.ok(q(s),s);q(s).click();},tick=()=>new Promise(r=>setTimeout(r,0));
let changes=[],events=[],submits=0;
const picker=mountWorkDatePicker(host,{onChange:change=>changes.push({name:change.name,value:change.value})});
host.addEventListener('submit',e=>{e.preventDefault();submits++;});host.addEventListener('input',e=>events.push('input:'+e.target.name));host.addEventListener('change',e=>events.push('change:'+e.target.name));
function render(value='',disabled=false){host.innerHTML=`<form>${renderWorkDateField({name:'due_at',label:'Prazo da tarefa',value,disabled})}</form>`;}
function key(selector,key,options={}){q(selector).dispatchEvent(new dom.window.KeyboardEvent('keydown',{key,bubbles:true,cancelable:true,...options}));}
const open=()=>click('[data-date-open="due_at"]'),action=a=>click(`[data-date-action="${a}"]`);
render('2028-02-29T00:15');
assert.equal(q('[name=due_at]').hidden,true);assert.equal(q('[name=due_at]').value,'2028-02-29T00:15');assert.match(q('[data-date-display]').textContent,/29\/02\/2028 às 00:15/);
open();assert.equal(q('.wk-date-picker').parentElement,doc.body);assert.match(q('[data-date-month]').textContent,/fevereiro de 2028/);assert.equal(q('[data-date-day="2028-02-29"]').getAttribute('aria-selected'),'true');assert.deepEqual([...doc.querySelectorAll('[role=columnheader]')].map(x=>x.textContent),['Seg','Ter','Qua','Qui','Sex','Sáb','Dom']);
assert.equal(q('[data-date-day="2028-02-01"]').parentElement.children[1].dataset.dateDay,'2028-02-01','leap February starts on Tuesday');
action('next');assert.match(q('[data-date-month]').textContent,/março de 2028/);action('prev');action('apply');
assert.equal(q('[name=due_at]').value,'2028-02-29T00:15','canonical value survives a browser time zone far from Brasilia');assert.deepEqual(events,['input:due_at','change:due_at']);assert.equal(changes.length,1);assert.equal(doc.activeElement,q('[data-date-open]'));

// Calendar movement and selection are provisional until Apply; Cancel restores the field.
open();click('[data-date-day="2028-03-01"]');assert.equal(q('[name=due_at]').value,'2028-02-29T00:15');assert.match(q('[data-date-text]').value,/01\/03\/2028/);action('cancel');assert.equal(changes.length,1);assert.equal(q('[name=due_at]').value,'2028-02-29T00:15');
open();q('[data-date-text]').value='29/02/2027';action('apply');assert.ok(q('.wk-date-picker'));assert.match(q('[data-date-error]').textContent,/data válida/);assert.equal(changes.length,1);q('[data-date-text]').value='30/04/2028';q('[data-date-time]').value='24:00';action('apply');assert.match(q('[data-date-error]').textContent,/horário válido/);q('[data-date-time]').value='23:59';action('apply');assert.equal(q('[name=due_at]').value,'2028-04-30T23:59');

// Keyboard navigation clamps month overflow and preserves leap days.
render('2028-01-31T10:30');open();key('[data-date-day="2028-01-31"]','PageDown');assert.equal(doc.activeElement.dataset.dateDay,'2028-02-29');key('[data-date-day="2028-02-29"]','Home');assert.equal(doc.activeElement.dataset.dateDay,'2028-02-28');key('[data-date-day="2028-02-28"]','End');assert.equal(doc.activeElement.dataset.dateDay,'2028-03-05');key('[data-date-day="2028-03-05"]','ArrowLeft');assert.equal(doc.activeElement.dataset.dateDay,'2028-03-04');key('[data-date-day="2028-03-04"]','ArrowUp');assert.equal(doc.activeElement.dataset.dateDay,'2028-02-26');key('[data-date-day="2028-02-26"]','PageUp',{shiftKey:true});assert.equal(doc.activeElement.dataset.dateDay,'2027-02-26');action('cancel');

// Empty fields stay empty on open, Escape, outside click, and background re-render.
render();const before=changes.length;open();assert.equal(q('[name=due_at]').value,'');assert.equal(changes.length,before);let escaped=0;const escapeListener=e=>{if(e.key==='Escape')escaped++;};doc.addEventListener('keydown',escapeListener);key('[data-date-text]','Escape');assert.equal(q('.wk-date-picker'),null);assert.equal(escaped,0);assert.equal(doc.activeElement,q('[data-date-open]'));doc.removeEventListener('keydown',escapeListener);
open();q('#outside').dispatchEvent(new dom.window.Event('pointerdown',{bubbles:true}));assert.equal(q('.wk-date-picker'),null);assert.equal(q('[name=due_at]').value,'');open();render();await tick();assert.equal(q('.wk-date-picker'),null);assert.equal(changes.length,before);
open();doc.body.classList.add('panel-assistant-open');await tick();assert.equal(q('.wk-date-picker'),null);doc.body.classList.remove('panel-assistant-open');
open();action('today');assert.equal(q('[name=due_at]').value,'');const todayDate=q('[data-date-text]').value;assert.match(todayDate,/^\d{2}\/\d{2}\/\d{4}$/);assert.equal(doc.querySelectorAll('[aria-current=date]').length,1);action('tomorrow');assert.notEqual(q('[data-date-text]').value,todayDate);action('apply');assert.match(q('[name=due_at]').value,/T09:00$/);open();action('clear');assert.equal(q('[name=due_at]').value,'');assert.deepEqual(changes.at(-1),{name:'due_at',value:''});

// No picker action submits the task; read-only fields cannot open even programmatically.
assert.equal(submits,0);render('2028-02-29T09:00',true);open();assert.equal(q('.wk-date-picker'),null);q('[data-date-open]').disabled=false;q('[name=due_at]').disabled=false;q('[name=due_at]').readOnly=true;open();assert.equal(q('.wk-date-picker'),null);render('2027-02-29T09:00');assert.equal(q('[name=due_at]').value,'');
render('2028-02-29T09:00');open();q('[data-date-text]').value='29022028';q('[data-date-text]').dispatchEvent(new dom.window.InputEvent('input',{bubbles:true,inputType:'insertText'}));assert.equal(q('[data-date-text]').value,'29/02/2028');q('[data-date-time]').value='0845';q('[data-date-time]').dispatchEvent(new dom.window.InputEvent('input',{bubbles:true,inputType:'insertText'}));assert.equal(q('[data-date-time]').value,'08:45');key('[data-date-time]','Enter');assert.equal(q('[name=due_at]').value,'2028-02-29T08:45');assert.equal(submits,0);
open();picker.destroy();assert.equal(q('.wk-date-picker'),null);open();assert.equal(q('.wk-date-picker'),null);dom.window.close();console.log('work date picker DOM: localized calendar, civil dates, keyboard, draft safety and read-only: ok');
