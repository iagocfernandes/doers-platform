import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import vm from 'node:vm';
import {JSDOM} from 'jsdom';
import {createLoginAccounts,mountLoginAccounts} from '../dist/login-accounts.js';

const source=await readFile(new URL('../dist/live.js',import.meta.url),'utf8');
const flow=source.slice(source.indexOf('async function leaveAuthFlow('),source.indexOf('async function boot(){'));
const dom=new JSDOM('<main id="content"></main>',{url:'https://panel.example/',pretendToBeVisual:true});
const content=dom.window.document.querySelector('#content');
let session={id:'user-one',email:'one@example.test'},updates=0,requests=[],defer=null;
const auth={auth:{signOut:async()=>({}),updateUser:async()=>{updates++;return {}},
 resetPasswordForEmail:async email=>{requests.push(email);return {}},signInWithPassword:async()=>({})}};
const ctx=vm.createContext({content,auth,document:dom.window.document,location:dom.window.location,Date,URL,setTimeout,clearTimeout,mountLoginAccounts,
 loginAccounts:createLoginAccounts('https://auth.example',()=>dom.window.localStorage),loadContext:async()=>{},
 esc:s=>String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;'),
 get:async()=>defer?await defer:({user:session}),resetContext(){},forgetRecovery(){},rememberRecovery(){},shell(){}});
vm.runInContext(`let authVersion=0,authBusy=false,signingOut=false,authScreen='login',recovery=null,loginMessage='',loginEmail='',resetMessage='',resetSent=false,resetEmail='',resetCooldownUntil=0,resetCooldownTimer=null,user=null;
function render(){if(authScreen==='update')renderNewPassword();else if(authScreen==='request')renderResetRequest();else renderLogin()}
${flow}`,ctx);
const run=s=>vm.runInContext(s,ctx);
const flush=async()=>{for(let i=0;i<12;i++)await Promise.resolve()};
try{
 let release;defer=new Promise(resolve=>{release=resolve});const pending=run("beginRecovery('user-one')");
 assert.doesNotMatch(content.textContent,/one@example.test/);assert.equal(content.querySelector('#new-password-form'),null);
 release({user:session});await pending;defer=null;
 assert.match(content.textContent,/Conta: one@example.test/);
 let pw=content.querySelector('#new-password'),confirm=content.querySelector('#confirm-password');pw.value='fixture-password';confirm.value='fixture-password';
 content.querySelector('form').dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));await flush();
 assert.equal(updates,1);assert.equal(content.querySelector('#login-email').value,'one@example.test');
 assert.equal(content.querySelector('#login-password').value,'');
 session={id:'user-one',email:'one@example.test'};await run("beginRecovery('user-one')");
 pw=content.querySelector('#new-password');confirm=content.querySelector('#confirm-password');pw.value='fixture-password';confirm.value='fixture-password';
 session={id:'user-two',email:'two@example.test'};
 content.querySelector('form').dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));await flush();
 assert.equal(updates,1,'submit must not update a different session');
 session={id:'user-one',email:'<unsafe@example.test>'};await run("beginRecovery('user-one')");
 assert.equal(content.querySelector('img[onerror]'),null);assert.match(content.textContent,/<unsafe@example.test>/);
 run("authScreen='request';resetEmail='unknown@example.test';resetCooldownUntil=0;render()");
 content.querySelector('#reset-request-form').dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));await flush();
 assert.deepEqual(requests,['unknown@example.test']);assert.match(content.textContent,/Se houver uma conta para este e-mail/);
 console.log('Auth account clarity: verified account, submit identity check, safe rendering, login and generic recovery passed.');
}finally{run('clearTimeout(resetCooldownTimer)');dom.window.close()}
