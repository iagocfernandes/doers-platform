import {escapeHTML as esc} from './ui.js';

const CALLBACK_PATH='/integrations/oauth/callback';
const STATE=/^[A-Za-z0-9_-]{32,128}$/;
const safeError=error=>error?.status===401?'Sua sessão expirou. Entre novamente.':error?.status===404?'Este vínculo não está disponível para o agente selecionado.':error?.status===409?'A autorização expirou ou pertence a outra sessão. Inicie novamente.':error?.status===503?'A Doers ainda precisa configurar o vínculo pessoal do Slack neste ambiente.':'Não foi possível atualizar o vínculo do Slack.';

export function mountSlackActorBinding(root,{api,url,onSessionExpired=()=>{},win=root.ownerDocument.defaultView}){
 let disposed=false,busy=false,status=null,available=null,notice='',channel=null,pendingState=null,queuedReturn=null,controller=new AbortController();
 const active=()=>!disposed&&root.isConnected;
 const closeChannel=()=>{channel?.close();channel=null;pendingState=null};
 const request=(action,options={})=>api(url('/slack/actor-binding/'+action),{...options,signal:controller.signal});
 function draw(){
  if(!active())return;
  const bound=status?.bound===true,pending=status?.pending===true;
  const state=available===false?'Não configurado':bound?'Vinculado':pending?'Autorização pendente':status?'Não vinculado':'Consultando…';
  root.innerHTML=`<section class="tenant-slack-binding card" aria-labelledby="slack-binding-title"><div><h3 id="slack-binding-title">Sua identidade no Slack</h3><p>Confirme sua identidade para pedidos em canais autorizados.</p></div><span class="tenant-integration-state" data-slack-binding-state="${bound?'bound':pending?'pending':'unbound'}">${esc(state)}</span><p role="status" aria-live="polite" data-slack-binding-feedback>${esc(notice)}</p>${available!==true?'':`<div class="tenant-integration-actions"><button class="btn btn-primary" type="button" data-slack-binding-begin ${busy?'disabled':''}>${busy?'Aguarde…':bound?'Vincular novamente':'Vincular minha conta Slack'}</button>${bound||pending?`<button class="btn btn-secondary" type="button" data-slack-binding-revoke ${busy?'disabled':''}>Revogar vínculo</button>`:''}</div>`}</section>`;
 }
 function validAuthorization(value){
  try{const link=new URL(value),redirect=link.searchParams.get('redirect_uri'),state=link.searchParams.get('state');return link.protocol==='https:'&&link.hostname==='slack.com'&&!link.port&&!link.username&&!link.password&&link.pathname==='/openid/connect/authorize'&&!link.hash&&STATE.test(state||'')&&redirect===win.location.origin+CALLBACK_PATH?{link,state}:null}catch{return null}
 }
 async function refresh(){
  if(disposed||busy)return;
  try{const value=await request('status');if(!active())return;if(typeof value?.bound!=='boolean'||typeof value?.pending!=='boolean')throw new Error('status');available=true;status=value;notice='';draw()}
  catch(error){if(!active()||error?.name==='AbortError')return;if(error?.status===503)available=false;notice=safeError(error);draw();if(error?.status===401)onSessionExpired()}
 }
 async function complete(code,state){
  if(disposed||busy||state!==pendingState||typeof code!=='string'||!code||code.length>2048||/[\x00-\x20\x7f]/.test(code))return;
  busy=true;notice='Confirmando sua conta no Slack…';draw();
  try{const value=await request('complete',{method:'POST',body:{consent:true,code,state}});if(!active())return;if(value?.bound!==true)throw new Error('complete');status={bound:true,pending:false};notice='Identidade vinculada.';closeChannel()}
  catch(error){if(!active()||error?.name==='AbortError')return;notice=safeError(error);if(error?.status===401)onSessionExpired()}
  finally{if(active()){busy=false;draw()}}
 }
 async function begin(){
  if(disposed||busy)return;
  const popup=win.open?.('about:blank','_blank');if(popup)popup.opener=null;
  busy=true;notice='Preparando autorização segura…';draw();
  try{const value=await request('begin',{method:'POST',body:{consent:true}});if(!active()){popup?.close();return}const authorization=validAuthorization(value?.authorization_url);if(!authorization)throw new Error('authorization');closeChannel();pendingState=authorization.state;
   if(typeof win.BroadcastChannel==='function'){channel=new win.BroadcastChannel('doers-integration-oauth-'+pendingState);channel.onmessage=event=>{const data=event.data;if(data?.type!=='doers:integration-oauth'||data.state!==pendingState||data.redirect_uri!==win.location.origin+CALLBACK_PATH)return;if(busy)queuedReturn={code:data.code,state:data.state};else void complete(data.code,data.state)}}
   status={bound:false,pending:true};notice=popup?'Conclua a autorização na janela do Slack.':'O navegador bloqueou a janela. Permita pop-ups e tente novamente.';if(popup)popup.location.href=authorization.link.href;
  }catch(error){popup?.close();if(!active()||error?.name==='AbortError')return;if(error?.status===503)available=false;notice=safeError(error);if(error?.status===401)onSessionExpired()}
  finally{if(active()){busy=false;draw();const queued=queuedReturn;queuedReturn=null;if(queued)void complete(queued.code,queued.state)}}
 }
 async function revoke(){
  if(disposed||busy)return;busy=true;notice='Revogando vínculo…';draw();
  try{const value=await request('revoke',{method:'POST',body:{}});if(!active())return;if(value?.revoked!==true)throw new Error('revoke');closeChannel();status={bound:false,pending:false};notice='Vínculo revogado.'}
  catch(error){if(!active()||error?.name==='AbortError')return;notice=safeError(error);if(error?.status===401)onSessionExpired()}
  finally{if(active()){busy=false;draw()}}
 }
 const click=event=>{if(event.target.closest('[data-slack-binding-begin]'))void begin();if(event.target.closest('[data-slack-binding-revoke]'))void revoke()};
 root.addEventListener('click',click);
 draw();void refresh();
 return {refresh,destroy(){disposed=true;queuedReturn=null;controller.abort();closeChannel();root.removeEventListener('click',click);root.replaceChildren()}};
}
