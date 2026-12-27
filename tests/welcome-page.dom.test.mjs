import test from 'node:test';
import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';

const dom=new JSDOM('<main></main>',{url:'https://painel.test/',pretendToBeVisual:true});
for(const name of ['document','window','Element','HTMLElement'])globalThis[name]=name==='window'?dom.window:dom.window[name];
dom.window.HTMLDialogElement.prototype.showModal=function(){this.open=true;};
dom.window.HTMLDialogElement.prototype.close=function(){if(!this.open)return;this.open=false;this.dispatchEvent(new dom.window.Event('close'));};
const {mountWelcome,openNameDialog,cleanName,firstName}=await import('../dist/welcome-page.js');
const AGENTS=[{id:'a',name:'Steve',role:'Assistente'},{id:'b',name:'Bia <b>',role:''}];
const tick=()=>new Promise(resolve=>setTimeout(resolve));
function open(options={}){
 const host=document.querySelector('main'),events=[];
 const view=mountWelcome(host,{company:'Empresa <i>',role:'operator',agents:AGENTS,onName:async name=>{events.push(['name',name]);},onPick:id=>events.push(['pick',id]),onToday:()=>events.push(['today']),...options});
 return {host,view,events,text:()=>host.textContent.replace(/\s+/g,' '),click:selector=>host.querySelector(selector).click(),
  type:async value=>{host.querySelector('input').value=value;host.querySelector('form').dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));await tick();}};
}

test('a person with a name goes straight to the team and to a first conversation',()=>{
 const ui=open({name:'Bia  Souza'});
 assert.match(ui.text(),/Que bom ter você aqui, Bia/);assert.match(ui.text(),/equipe de Empresa <i>.*2 agentes/);assert.equal(ui.host.querySelector('i,.td-team b b'),null);
 assert.equal(document.activeElement,ui.host.querySelector('h1'));
 ui.click('[data-welcome-agent="b"]');ui.click('[data-welcome="today"]');assert.deepEqual(ui.events,[['pick','b'],['today']]);ui.view.destroy();assert.equal(ui.host.innerHTML,'');
});

test('without a name it asks once, and it can be left for later',async()=>{
 const ui=open();
 assert.match(ui.text(),/Como podemos chamar você/);assert.equal(document.activeElement,ui.host.querySelector('input'));
 await ui.type('   ');assert.match(ui.text(),/Escreva como você quer ser chamado/);assert.deepEqual(ui.events,[]);assert.equal(ui.host.querySelector('input').getAttribute('aria-invalid'),'true');
 await ui.type(' Ana   Lima ');assert.deepEqual(ui.events,[['name','Ana Lima']]);assert.match(ui.text(),/aqui, Ana/);ui.view.destroy();
 const later=open();later.click('[data-welcome="skip"]');assert.match(later.text(),/Que bom ter você aquiEsta/);assert.deepEqual(later.events,[]);later.view.destroy();
});

test('a name that was not kept stays in the field and can be sent again',async()=>{
 let fail=true;const ui=open({onName:async()=>{if(fail)throw new Error('segredo');}});
 await ui.type('Ana');assert.match(ui.text(),/Não deu para salvar agora/);assert.doesNotMatch(ui.text(),/segredo/);assert.equal(ui.host.querySelector('input').value,'Ana');
 fail=false;await ui.type('Ana');assert.match(ui.text(),/aqui, Ana/);ui.view.destroy();
});

test('a late answer does not draw over the page that came next',async()=>{
 let release;const ui=open({onName:()=>new Promise(resolve=>{release=resolve;})});
 await ui.type('Ana');const old=ui.host.querySelector('.td-body'),before=old.innerHTML;ui.view.destroy();ui.host.textContent='Outra tela';release();await tick();
 assert.equal(ui.host.textContent,'Outra tela');assert.equal(old.innerHTML,before,'the old page is not drawn again');
});

test('who only reads is not offered a conversation',()=>{
 const ui=open({name:'Bia',role:'viewer',agents:AGENTS.slice(0,1)});
 assert.match(ui.text(),/um agente\. Seu acesso é para acompanhar/);assert.equal(ui.host.querySelector('[data-welcome-agent]'),null);
 ui.click('[data-welcome="today"]');assert.deepEqual(ui.events,[['today']]);ui.view.destroy();
});

test('the name can be changed later, from the account menu',async()=>{
 const saved=[];let done=0;openNameDialog({name:'Ana',onName:async name=>{saved.push(name);},onDone:()=>{done++;}});
 const dialog=document.querySelector('dialog'),input=dialog.querySelector('input');assert.equal(input.value,'Ana');
 input.value='Ana Lima';dialog.querySelector('form').dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));await tick();
 assert.deepEqual(saved,['Ana Lima']);assert.equal(done,1);assert.equal(document.querySelector('dialog'),null);
});

test('names are cleaned before they are shown or kept',()=>{
 assert.equal(cleanName(' a\n b '),'a b');assert.equal(cleanName(null),'');assert.equal(cleanName('x'.repeat(300)).length,120);assert.equal(firstName('  Ana Lima'),'Ana');
});
