import {escapeHTML as esc} from './ui.js';

// Account suggestions contain email addresses only. Auth tokens stay in the SDK's
// separate per-window sessionStorage; no password or session is copied here.
const limit=5;
function emailAddress(value){
 if(typeof value!=='string')return '';
 const email=value.trim();
 return email.length<=254&&/^[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+$/.test(email)?email:'';
}
function uniqueEmails(values){
 const seen=new Set();
 return (Array.isArray(values)?values:[]).filter(value=>{
  const email=emailAddress(value),key=email.toLowerCase();
  if(!email||seen.has(key))return false;seen.add(key);return true;
 }).map(value=>value.trim()).slice(0,limit);
}
export function createLoginAccounts(authURL,storage=()=>globalThis.localStorage){
 const key='doers-recent-logins:'+authURL;
 let memory=[],memoryOnly=false;
 function list(){
  if(!memoryOnly)try{memory=uniqueEmails(JSON.parse(storage().getItem(key)||'[]'))}catch{}
  return [...memory];
 }
 function save(values){
  memory=uniqueEmails(values);
  try{storage().setItem(key,JSON.stringify(memory));memoryOnly=false}catch{memoryOnly=true}
 }
 return {
  list,
  remember(value){const email=emailAddress(value);if(email)save([email,...list()])},
  forget(value){save(list().filter(email=>email.toLowerCase()!==String(value).toLowerCase()))},
 };
}

export function mountLoginAccounts(host,{accounts,onSelect,onForget,onOther,onEmpty}){
 function render(){
  const emails=accounts?.list()||[];
  host.hidden=!emails.length;
  host.innerHTML=emails.length?`<section aria-labelledby="recent-logins-title"><p class="auth-recent-title" id="recent-logins-title">Contas recentes neste dispositivo</p><ul class="auth-recent-list">${emails.map((email,index)=>`<li><button type="button" class="auth-recent-select" data-recent-account="${index}" title="${esc(email)}"><span class="auth-recent-initial" aria-hidden="true">${esc(email[0].toLocaleUpperCase('pt-BR'))}</span><span class="auth-recent-email">${esc(email)}</span></button><button type="button" class="auth-recent-forget" data-forget-account="${index}" aria-label="Esquecer ${esc(email)} neste dispositivo" title="Esquecer esta conta">×</button></li>`).join('')}</ul><button type="button" class="auth-link auth-recent-other">Usar outra conta</button></section>`:'';
  host.querySelectorAll('[data-recent-account]').forEach(button=>button.onclick=()=>onSelect(emails[Number(button.dataset.recentAccount)]));
  host.querySelectorAll('[data-forget-account]').forEach(button=>button.onclick=()=>{
   const index=Number(button.dataset.forgetAccount),email=emails[index];
   accounts.forget(email);onForget?.(email);render();
   const next=host.querySelectorAll('[data-forget-account]');
   if(next.length)next[Math.min(index,next.length-1)].focus();else onEmpty?.();
  });
  const other=host.querySelector('.auth-recent-other');if(other)other.onclick=()=>onOther();
 }
 render();
}
