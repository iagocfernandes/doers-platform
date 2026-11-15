import assert from 'node:assert/strict';
import {mountOfficeActions} from '../dist/office-actions-ui.js';
const {JSDOM} = await import(process.env.DOERS_UI_DOM_MODULE || 'jsdom');
const dom = new JSDOM('<div id="host"></div>', {url:'https://office.test/', pretendToBeVisual:true});
global.document=dom.window.document; global.window=dom.window;
Object.defineProperty(global,'navigator',{value:dom.window.navigator, configurable:true});
const flush=async()=>{for(let i=0;i<40;i++)await Promise.resolve();};
const timers=new Map();let next=0;
global.setTimeout=(fn,delay)=>{timers.set(++next,{fn,delay});return next;};
global.clearTimeout=id=>timers.delete(id);
const attachment={id:'safe-file', name:'Relatório.txt', mime_type:'text/plain', size:70};
const chats=[{id:'one',kind:'chat',title:'Um',profile_ids:['a'],status:'completed',messages:[{id:'m1',role:'assistant',text:'Segue o arquivo.',attachments:[attachment]}],runs:[]},{id:'two',kind:'chat',title:'Dois',profile_ids:['a'],status:'completed',messages:[],runs:[]}];
let slowText=null,mode='normal';const calls=[];
const snapshot=()=>({enabled:true,capabilities:{chat:true,meetings:true,media:true,stop:true},conversations:chats});
const onAction=async(action,payload)=>{
 calls.push({action,payload});
 if(action==='media'){
  if(mode==='slow') {const blob=new Blob(['old']);blob.text=()=>new Promise(resolve=>slowText=resolve);return blob;}
  return new Blob(['<script>PRIVATE_TEST()</script>\nTexto completo.'],{type:'text/plain'});
 }
 return snapshot();
};
const host=document.querySelector('#host');const ui=mountOfficeActions(host,{profiles:[{id:'a',name:'Ana'}],onAction});
await flush();host.querySelector('[data-conversation="one"]').click();await flush();
const textarea=host.querySelector('textarea');textarea.value='Meu rascunho';textarea.dispatchEvent(new dom.window.Event('input',{bubbles:true}));
const initialWrites=calls.filter(c=>['message','create','review','close'].includes(c.action)).length;
host.querySelector('[data-media-preview="safe-file"]').click();await flush();
assert(host.querySelector('.oa-hub').classList.contains('has-file-document'));
assert(host.querySelector('.oa-file-document').textContent.includes('<script>PRIVATE_TEST()</script>'));
assert.equal(host.querySelector('.oa-file-document script'),null,'text files never execute markup');
assert.equal(host.querySelector('textarea'),textarea);assert.equal(textarea.value,'Meu rascunho');
const body=host.querySelector('.oa-file-body');body.scrollTop=150;
chats[0].runs=[{id:'running',profile_id:'a',status:'running',output:''}];chats[0].status='running';
host.querySelector('[data-file-action="focus"]').click();assert(host.querySelector('.oa-hub').classList.contains('is-file-focused'));
const poll=[...timers].find(([,t])=>t.delay===15000);assert(poll);timers.delete(poll[0]);poll[1].fn();await flush();
assert(host.querySelector('.oa-file-document [data-stop="running"]'),'file focus retains real Stop control');
assert.equal(host.querySelector('.oa-file-body'),body,'poll keeps document node');assert.equal(body.scrollTop,150);
assert.equal(calls.filter(c=>['message','create','review','close'].includes(c.action)).length,initialWrites,'opening does not execute or approve');
host.querySelector('[data-file-action="close"]').click();assert.equal(host.querySelector('.oa-file-document'),null);
mode='slow';host.querySelector('[data-media-preview="safe-file"]').click();await flush();assert(slowText);
host.querySelector('[data-conversation="two"]').click();await flush();slowText('STALE_SECRET_FROM_PREVIOUS_CONVERSATION');await flush();
assert.equal(host.querySelector('.oa-file-document'),null);assert(!host.textContent.includes('STALE_SECRET'));
// A forged DOM ID is never sent to Office when absent from the current conversation.
const fake=document.createElement('button');fake.dataset.mediaPreview='unowned';host.append(fake);
const reads=calls.filter(c=>c.action==='media').length;fake.click();await flush();assert.equal(calls.filter(c=>c.action==='media').length,reads);
ui.destroy();assert.equal(host.innerHTML,'');
console.log('PASS: authorized file preview, escaped text, focus/scroll/draft preservation, read-only open, stale-response isolation and unowned ID rejection.');
