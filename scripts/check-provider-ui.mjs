import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {JSDOM} from '/tmp/doers-ui-check/node_modules/jsdom/lib/api.js';
import {mountProvider} from '../dist/provider-ui.js';
const dom=new JSDOM('<main id="root"></main>',{url:'https://panel.example/'});
globalThis.document=dom.window.document;;
dom.window.HTMLDialogElement.prototype.showModal=function(){this.open=true};
dom.window.HTMLDialogElement.prototype.close=function(){this.open=false};
const root=document.querySelector('#root');let calls=[],handler,scheduled=new Map(),nextTimer=0;
const realSet=globalThis.setTimeout,realClear=globalThis.clearTimeout;
globalThis.setTimeout=(fn,ms)=>{const id=++nextTimer;scheduled.set(id,{fn,ms});return id};globalThis.clearTimeout=id=>scheduled.delete(id);
const flush=async()=>{for(let i=0;i<8;i++)await Promise.resolve()};
const base=()=>({enabled:true,capabilities:{subscription:true,api_key:true},connection:{status:'disconnected'}});
const attempt=(status='awaiting_user',uri='https://auth.openai.com/codex/device')=>({...base(),attempt:{id:'attempt-1',status,expires_at:new Date(Date.now()+60000).toISOString(),challenge:{verification_uri:uri,user_code:'CODE-123'}}});
const api=async(url,options={})=>{calls.push({url,options});return handler(url,options)};
const mount=(opts={})=>mountProvider(root,{api,url:path=>'/provider'+path,...opts});
const click=selector=>{const el=root.querySelector(selector);assert.ok(el,selector);el.click()};
const timer=async ms=>{const entry=[...scheduled].find(([,v])=>v.ms===ms);assert.ok(entry,'timer '+ms);scheduled.delete(entry[0]);entry[1].fn();await flush()};
let view;
try{
 handler=async(url,options)=>options.method==='POST'?attempt():base();view=mount();await flush();
 assert.match(root.textContent,/Conectar ChatGPT/);assert.ok(root.textContent.indexOf('Conectar ChatGPT')<root.textContent.indexOf('Usar chave de API'));
 click('[data-sub]');await flush();assert.equal(root.querySelector('dialog a').href,'https://auth.openai.com/codex/device');assert.match(root.textContent,/CODE-123/);assert.match(root.textContent,/expira em/);
 handler=async url=>url.endsWith('/cancel')?attempt('cancelled'):attempt('expired');await timer(2000);assert.match(root.textContent,/Código expirado/);assert.equal(calls.filter(c=>c.url.endsWith('/api-key')).length,0);
 click('[data-retry]');await flush(); // handler now returns expired
 assert.match(root.textContent,/Código expirado/);view.destroy();
 // Unchanged polling and countdown preserve the modal and keyboard focus.
 const stableChallenge=attempt();handler=async(url,options)=>options.method==='POST'||url.includes('/attempts/')?stableChallenge:base();view=mount();await flush();click('[data-sub]');await flush();const modal=root.querySelector('dialog'),cancelButton=root.querySelector('[data-cancel]');cancelButton.focus();await timer(1000);await timer(2000);assert.equal(root.querySelector('dialog'),modal);assert.equal(root.querySelector('[data-cancel]'),cancelButton);assert.equal(document.activeElement,cancelButton);assert.equal([...scheduled.values()].filter(item=>item.ms===1000).length,1);view.destroy();
 handler=async(url,options)=>options.method==='POST'&&url.endsWith('/cancel')?attempt('cancelled'):options.method==='POST'?attempt():base();view=mount();await flush();click('[data-sub]');await flush();click('[data-cancel]');await flush();assert.match(root.textContent,/Conexão cancelada/);assert.ok(calls.some(c=>c.url.endsWith('/cancel')));view.destroy();
 handler=async(url,options)=>options.method==='POST'?attempt('awaiting_user','https://evil.example/<img src=x onerror=1>'):base();view=mount();await flush();click('[data-sub]');await flush();assert.equal(root.querySelector('dialog a'),null);assert.equal(root.querySelector('img'),null);view.destroy();
 let resolveKey;handler=async(url,options)=>options.method==='POST'?new Promise(resolve=>{resolveKey=resolve}):base();view=mount();await flush();click('[data-key]');const key=root.querySelector('[name=api_key]');key.value='secret-for-test';root.querySelector('[name=model]').value='valid-model';root.querySelector('form').dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));assert.equal(key.value,'');assert.equal(calls.at(-1).options.body.api_key,'secret-for-test');view.destroy();resolveKey(attempt('succeeded'));await flush();assert.equal(root.textContent,'');assert.equal(key.value,'');
 handler=async()=>base();view=mount();await flush();click('[data-key]');const before=root.querySelector('[name=api_key]');before.value='another-secret';view.destroy();assert.equal(before.value,'');
 // An asynchronous API attempt stays in the API flow on failure and retry.
 const apiAttempt=status=>({...base(),attempt:{id:'api-1',method:'api_key',status}});
 handler=async(url,options)=>options.method==='POST'?apiAttempt('validating'):url.includes('/attempts/')?apiAttempt('failed'):base();view=mount();await flush();click('[data-key]');root.querySelector('[name=api_key]').value='secret';root.querySelector('[name=model]').value='valid-model';root.querySelector('form').dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));await flush();assert.match(root.querySelector('dialog h3').textContent,/chave de API/);await timer(2000);assert.match(root.textContent,/Não foi possível concluir/);const subsBefore=calls.filter(c=>c.url.endsWith('/subscription')).length;click('[data-retry]');assert.equal(root.querySelector('[name=api_key]').value,'');assert.equal(calls.filter(c=>c.url.endsWith('/subscription')).length,subsBefore);view.destroy();
 handler=async(url,options)=>options.method==='POST'?apiAttempt('validating'):url.includes('/attempts/')?apiAttempt('succeeded'):base();view=mount();await flush();click('[data-key]');root.querySelector('[name=api_key]').value='secret';root.querySelector('[name=model]').value='valid-model';root.querySelector('form').dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));await flush();await timer(2000);assert.match(root.querySelector('dialog h3').textContent,/chave de API/);assert.match(root.textContent,/Conexão concluída/);view.destroy();
 handler=async()=>apiAttempt('validating');view=mount();await flush();click('[data-resume]');assert.match(root.querySelector('dialog h3').textContent,/chave de API/);view.destroy();
 handler=async()=>({...base(),connection:{status:'credential_validated',model:'<img src=x onerror=1>'}});view=mount({readOnly:true});await flush();assert.equal(root.querySelector('[data-sub]'),null);assert.equal(root.querySelector('[data-key]'),null);assert.equal(root.querySelector('img'),null);assert.match(root.textContent,/<img src=x onerror=1>/);view.destroy();
 handler=async(url,options)=>{if(options.method==='POST')throw Object.assign(new Error('<img src=x onerror=1>'),{status:403});return base()};view=mount();await flush();click('[data-sub]');await flush();assert.match(root.textContent,/acesso não permite/);assert.equal(root.querySelector('img'),null);assert.equal(root.textContent.includes('<img'),false);view.destroy();
 const live=await readFile(new URL('../dist/live.js',import.meta.url),'utf8');assert.match(live,/if\(!providerView\|\|!content\.querySelector\('#provider-root'\)\?\.isConnected\)renderConnections\(\)/);assert.match(live,/page\(\)!=='connections'\|\|loading\|\|error/);
 // Exercise the actual connections renderer with an agent that has no runtime.
 const renderer=live.slice(live.indexOf('function renderConnections(){'),live.indexOf('\nwindow.addEventListener(\'hashchange\''));
 const renderConnections=new Function('data','content','heading','esc','organizations','organizationId','isSaas','mountProvider','api','agentURL','loseSession','fmt',`let providerView; ${renderer}; renderConnections(); return providerView`);
 let mounted=false;const unavailable={runtime:null,runtimeError:'<img src=x onerror=1>'};
 renderConnections(unavailable,root,()=>'',value=>String(value).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;'),[{id:'org',role:'owner'}],'org',()=>true,el=>{mounted=!!el;return {}},()=>{},()=>'',()=>{},()=> '');
 assert.ok(mounted,'provider mounts without runtime');assert.match(root.textContent,/Canais indisponíveis/);assert.equal(root.querySelector('img'),null);
 assert.match(live,/results\[0\]\.status==='rejected'&&page\(\)!=='connections'/);assert.match(live,/!data\.routines&&current!=='connections'/);
 console.log('Provider UI checks passed');
}finally{view?.destroy();globalThis.setTimeout=realSet;globalThis.clearTimeout=realClear;dom.window.close()}
