import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import vm from 'node:vm';
import {JSDOM} from 'jsdom';
import {createLoginAccounts,mountLoginAccounts} from '../dist/login-accounts.js';

const dom=new JSDOM('<main id="content"></main>',{url:'https://panel.example/',pretendToBeVisual:true});
const {document,localStorage}=dom.window,content=document.querySelector('#content');
const accounts=createLoginAccounts('https://auth.example',()=>localStorage);
const source=await readFile(new URL('../dist/live.js',import.meta.url),'utf8');
const flow=source.slice(source.indexOf('async function leaveAuthFlow('),source.indexOf('async function boot(){'));
let result={error:{message:'denied'}},signIns=0,loads=0;
const ctx=vm.createContext({content,document,mountLoginAccounts,loginAccounts:accounts,URL,Date,setTimeout,clearTimeout,
 esc:s=>String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;'),
 auth:{auth:{signInWithPassword:async()=>{signIns++;return result},signOut:async()=>({})}},
 resetContext(){},forgetRecovery(){},rememberRecovery(){},shell(){},loadContext:async()=>{loads++},
});
vm.runInContext(`let authVersion=0,authBusy=false,signingOut=false,authScreen='login',recovery=null,loginMessage='',loginEmail='',resetMessage='',resetSent=false,resetEmail='',resetCooldownUntil=0,resetCooldownTimer=null,user=null;
function render(){renderLogin()}
${flow}`,ctx);
const run=code=>vm.runInContext(code,ctx);
const flush=async()=>{for(let i=0;i<20;i++)await Promise.resolve()};
const submit=async()=>{
 content.querySelector('#login-email').value='typed@example.test';content.querySelector('#login-password').value='fixture-password';
 content.querySelector('#login-form').dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));await flush();
};
try{
 run('renderLogin()');assert.equal(content.querySelector('.auth-recent').hidden,true);
 await submit();assert.equal(signIns,1);assert.deepEqual(accounts.list(),[],'failed login must not be remembered');
 result={data:{session:{access_token:'fixture-token'},user:{id:'one',email:'verified@example.test'}}};
 await submit();assert.equal(loads,1);assert.deepEqual(accounts.list(),['verified@example.test'],'remember the authenticated response, not typed input');
 assert.equal(content.querySelector('#login-password').value,'');
 accounts.remember('two@example.test');accounts.remember('VERIFIED@example.test');
 assert.deepEqual(accounts.list(),['VERIFIED@example.test','two@example.test']);
 await run("leaveAuthFlow('login')");
 assert.equal(content.querySelectorAll('[data-recent-account]').length,2,'logout retains email suggestions');
 let password=content.querySelector('#login-password');password.value='old-account-password';
 content.querySelector('#show-login-password').click();assert.equal(password.type,'text');
 content.querySelector('[data-recent-account="1"]').click();
 assert.equal(content.querySelector('#login-email').value,'two@example.test');assert.equal(password.value,'');assert.equal(password.type,'password');
 assert.equal(document.activeElement,password);assert.equal(signIns,2,'choosing an account does not sign in');
 assert.equal(content.querySelector('#show-login-password').getAttribute('aria-pressed'),'false');
 content.querySelector('.auth-recent-other').click();assert.equal(content.querySelector('#login-email').value,'');assert.equal(document.activeElement.id,'login-email');
 password.value='draft';content.querySelector('[data-forget-account="0"]').click();
 assert.equal(password.value,'draft','forgetting another account preserves the form');
 assert.deepEqual(accounts.list(),['two@example.test']);
 content.querySelector('[data-recent-account]').click();content.querySelector('[data-forget-account]').click();
 assert.equal(content.querySelector('.auth-recent').hidden,true);assert.equal(document.activeElement.id,'login-email');
 assert.equal(content.querySelector('#login-email').value,'');
 for(let i=0;i<7;i++)accounts.remember(`person${i}@example.test`);
 assert.equal(accounts.list().length,5);assert.equal(accounts.list()[0],'person6@example.test');
 const reopened=createLoginAccounts('https://auth.example',()=>localStorage);
 assert.deepEqual(reopened.list(),accounts.list(),'email suggestions survive a new window/store instance');
 assert.deepEqual(createLoginAccounts('https://other-auth.example',()=>localStorage).list(),[],'different Auth project has separate suggestions');
 assert.equal(dom.window.sessionStorage.length,0,'history never writes auth session storage');
 assert.doesNotMatch([...Array(localStorage.length)].map((_,i)=>localStorage.getItem(localStorage.key(i))).join(''),/password|access_token|fixture-token/);
 accounts.remember('<img@example.test>');accounts.remember({password:'secret'});assert.equal(accounts.list().length,5);
 const key=localStorage.key(0);localStorage.setItem(key,'{broken');assert.doesNotThrow(()=>accounts.list());
 localStorage.setItem(key,JSON.stringify([{email:'bad@example.test',password:'secret'},'safe@example.test','SAFE@example.test']));
 assert.deepEqual(accounts.list(),['safe@example.test']);
 accounts.remember('"quoted"@example.test');run('renderLogin()');assert.equal(content.querySelector('img[onerror]'),null);
 assert.match(content.querySelector('[data-recent-account]').textContent,/"quoted"@example.test/);
 const unavailable=createLoginAccounts('blocked',()=>{throw new Error('storage unavailable')});
 unavailable.remember('one@example.test');assert.deepEqual(unavailable.list(),['one@example.test']);unavailable.forget('one@example.test');assert.deepEqual(unavailable.list(),[]);
 const readOnly=createLoginAccounts('readonly',()=>({getItem:()=>JSON.stringify(['old@example.test']),setItem:()=>{throw new Error('quota')}}));
 readOnly.remember('new@example.test');assert.deepEqual(readOnly.list(),['new@example.test','old@example.test']);
 readOnly.forget('old@example.test');assert.deepEqual(readOnly.list(),['new@example.test']);
 accounts.forget('"quoted"@example.test');run("loginEmail='';renderLogin()");content.querySelector('[data-forget-account]').focus();content.querySelector('[data-forget-account]').click();
 assert.equal(document.activeElement.id,'login-email','forget last unselected suggestion restores a useful focus target');
 ctx.loadContext=async()=>{content.innerHTML='<button id="protected-action" disabled>Protected action</button>'};
 run('renderLogin()');await submit();assert.equal(content.querySelector('#protected-action').disabled,true,'login completion cannot enable controls in the new page');
 console.log('PASS: authenticated email history, per-project device persistence, limit/deduplication, failure isolation, logout, choose/forget/focus, password clearing and unavailable/corrupt storage.');
}finally{dom.window.close()}
