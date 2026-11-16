import {escapeHTML as esc} from './ui.js';

const labels={not_configured:'Não configurado',disconnected:'Desconectado',connecting:'Aguardando autorização',qr_pending:'Leia o QR code',connected:'Conectado',expired:'Autorização expirada',error:'Estado não confirmado',unsupported:'Indisponível neste perfil'};
const reasons={profile_unsupported:'Este canal não está disponível neste perfil.',bridge_unavailable:'O serviço de WhatsApp não respondeu.',qr_expired:'O QR code expirou. Gere um novo para conectar.',authorization_expired:'A autorização expirou. Inicie uma nova conexão.',connection_failed:'A conexão não foi concluída.',stale_status:'A última consulta está desatualizada.',composio_not_configured:'A conexão com este serviço ainda não foi habilitada neste ambiente.',revocation_not_supported:'O serviço não confirmou a revogação. Confira o acesso no aplicativo de origem.',pending_command:'A solicitação anterior está sendo conferida.'};
const pending=row=>['connecting','qr_pending'].includes(row.state);
const officialLink=value=>{try{const u=new URL(value);return u.protocol==='https:'&&u.hostname==='connect.composio.dev'&&(!u.port||u.port==='443')&&!u.username&&!u.password&&/^\/link\/[A-Za-z0-9_-]+$/.test(u.pathname)&&!u.hash?u.href:null}catch{return null}};
const safeQR=value=>typeof value==='string'&&value.length<=262200&&/^data:image\/png;base64,iVBORw0KGgo[A-Za-z0-9+/=]+$/.test(value)?value:null;
const safeError=e=>e?.status===401?'Sua sessão expirou. Entre novamente.':e?.status===403?'Seu acesso permite apenas consultar as integrações.':e?.status===409?'A solicitação anterior precisa ser conferida. Atualize antes de tentar novamente.':'Não foi possível confirmar a conexão. Atualize ou repita a solicitação.';

/** url(suffix) must preserve organization + parent UUID + exact profile query. */
export function mountTenantIntegrations(root,{api,url,organizationId,agentId,profileId,readOnly=false,mode='all',onSessionExpired=()=>{}}){
 if(!organizationId||!agentId||!profileId)throw new Error('Integration identity required');
 let disposed=false,epoch=0,timer=null,tickTimer=null,busy=null,snapshot=null,notice='',signature='';
 const keys=new Map();
 const active=()=>!disposed&&root.isConnected;
 const stop=()=>{clearTimeout(timer);timer=null};
 const request=async(suffix='',options={})=>{const result=await api(url(suffix),options);if(result?.organization_id!==organizationId||result?.agent_id!==agentId||result?.profile_id!==profileId||!Array.isArray(result.integrations))throw new Error('Integration scope mismatch');return result};
 function expired(row){return pending(row)&&row.expires_at&&Date.parse(row.expires_at)<=Date.now()}
 function rows(){return (snapshot?.integrations||[]).filter(row=>mode==='channels'?row.kind==='channel':mode==='tools'?row.kind==='composio':true).map(row=>expired(row)?{...row,state:'expired',qr_data_url:null,connect_url:null,expires_at:null}:row)}
 function schedule(){stop();if(!active())return;timer=setTimeout(()=>refresh(true),rows().some(pending)?3000:15000)}
 function draw(){
  if(!active())return;
  const items=rows(),writable=!readOnly&&snapshot?.read_only===false;
  const stamp=JSON.stringify([items.map(({observed_at,...row})=>row),writable,busy,notice,!!snapshot]);
  if(stamp!==signature){
   signature=stamp;
   const focus=root.contains(document.activeElement)?document.activeElement?.getAttribute('data-focus'):null;
   root.innerHTML=`<section class="tenant-integrations" aria-labelledby="tenant-integrations-title"><div class="tenant-integrations-heading"><div><h3 id="tenant-integrations-title">Integrações deste agente</h3><p>Conecte os serviços que este agente pode usar.</p></div><button class="btn btn-secondary" type="button" data-refresh data-focus="refresh" ${busy?'disabled':''}>Atualizar</button></div><p class="tenant-integrations-notice" role="status" aria-live="polite">${esc(notice||(!snapshot?'Consultando integrações…':''))}</p>${readOnly||snapshot?.read_only?'<p>Seu acesso permite consultar. Um operador pode conectar e desconectar serviços.</p>':''}<div class="tenant-integrations-grid">${items.map(row=>{
    const qr=writable&&row.state==='qr_pending'&&row.expires_at&&safeQR(row.qr_data_url);
    const link=writable&&row.state==='connecting'&&row.expires_at&&officialLink(row.connect_url);
    const canConnect=writable&&row.can_connect===true,canDisconnect=writable&&row.can_disconnect===true;
    const hint=reasons[row.reason_code]||(row.state==='not_configured'?'A conexão ainda não foi habilitada neste ambiente.':row.state==='connected'?'Autenticação confirmada pelo serviço. Nenhuma mensagem de teste foi enviada.':row.id==='whatsapp'&&row.state==='disconnected'?'Use o WhatsApp no celular para vincular este ambiente.':'');
    return `<article class="tenant-integration-card" data-integration="${esc(row.id)}"><div class="tenant-integration-title"><h4>${esc(row.name)}</h4><span class="tenant-integration-state" data-state="${esc(row.state)}">${esc(labels[row.state]||'Estado não confirmado')}</span></div>${hint?`<p>${esc(hint)}</p>`:''}${qr?`<div class="tenant-integration-qr"><img src="${esc(qr)}" width="240" height="240" alt="QR code para vincular o WhatsApp deste agente"><p>No celular: WhatsApp → Configurações → Aparelhos conectados → Conectar aparelho.</p><p>Se você está neste celular, abra o painel em outra tela para escanear.</p><p data-countdown="${esc(row.id)}"></p></div>`:''}${link?`<a class="btn btn-primary" href="${esc(link)}" target="_blank" rel="noopener noreferrer" data-focus="authorize-${esc(row.id)}">Autorizar ${esc(row.name)}</a><p data-countdown="${esc(row.id)}"></p>`:''}${row.state==='connecting'&&!link?'<p>Aguardando confirmação do serviço…</p>':''}${row.state==='qr_pending'&&!qr&&!writable?'<p>Uma conexão está aguardando autorização de um operador.</p>':''}<div class="tenant-integration-actions">${canConnect&&!pending(row)?`<button class="btn btn-primary" type="button" data-connect="${esc(row.id)}" data-focus="connect-${esc(row.id)}" ${busy?'disabled':''}>${busy===row.id+':connect'?'Conectando…':row.state==='expired'?'Gerar nova autorização':'Conectar'}</button>`:''}${canDisconnect?`<button class="btn btn-secondary" type="button" data-disconnect="${esc(row.id)}" data-focus="disconnect-${esc(row.id)}" ${busy?'disabled':''}>${busy===row.id+':disconnect'?'Desconectando…':pending(row)?'Cancelar conexão':'Desconectar'}</button>`:''}</div><p class="tenant-integration-observed" data-observed="${esc(row.id)}"></p></article>`;
   }).join('')}</div><p class="tenant-integrations-footnote">O estado confirma a conexão ao serviço. As ferramentas e permissões disponíveis para o agente são configuradas separadamente.</p></section>`;
   root.querySelector('[data-refresh]')?.addEventListener('click',()=>refresh());
   for(const button of root.querySelectorAll('[data-connect]'))button.addEventListener('click',()=>change(button.dataset.connect,'connect'));
   for(const button of root.querySelectorAll('[data-disconnect]'))button.addEventListener('click',()=>change(button.dataset.disconnect,'disconnect'));
   if(focus)Array.from(root.querySelectorAll('[data-focus]')).find(el=>el.getAttribute('data-focus')===focus)?.focus();
  }
  for(const row of items){
   const observed=Array.from(root.querySelectorAll('[data-observed]')).find(el=>el.dataset.observed===row.id);
   if(observed)observed.textContent=row.observed_at&&Number.isFinite(Date.parse(row.observed_at))?'Verificado às '+new Intl.DateTimeFormat('pt-BR',{hour:'2-digit',minute:'2-digit',second:'2-digit',timeZone:'America/Sao_Paulo'}).format(new Date(row.observed_at)):'';
   const countdown=Array.from(root.querySelectorAll('[data-countdown]')).find(el=>el.dataset.countdown===row.id);
   if(countdown){const remaining=Math.max(0,Math.ceil((Date.parse(row.expires_at)-Date.now())/1000));countdown.textContent=`Expira em ${Math.floor(remaining/60)}:${String(remaining%60).padStart(2,'0')}.`}
  }
  clearTimeout(tickTimer);tickTimer=null;
  if(items.some(row=>pending(row)&&row.expires_at))tickTimer=setTimeout(()=>{if(active())draw()},1000);
 }
 async function refresh(automatic=false){
  if(!active()||busy)return;
  if(automatic&&globalThis.document?.hidden){schedule();return}
  stop();const ticket=++epoch;
  try{const result=await request();if(!active()||ticket!==epoch)return;snapshot=result;notice='';for(const row of result.integrations){if(row.state==='connected')keys.delete(row.id+':connect');if(row.state==='disconnected')keys.delete(row.id+':disconnect')}draw()}
  catch(e){if(!active()||ticket!==epoch)return;snapshot=null;notice=safeError(e);draw();if(e.status===401){onSessionExpired();return}}
  schedule();
 }
 async function change(id,action){
  const row=rows().find(row=>row.id===id);
  if(!active()||busy||readOnly||snapshot?.read_only!==false||row?.[action==='connect'?'can_connect':'can_disconnect']!==true)return;
  const command=id+':'+action;
  if(!keys.has(command))keys.set(command,crypto.randomUUID());
  const ticket=++epoch;stop();busy=command;notice='';draw();
  try{const result=await request('/'+encodeURIComponent(id)+'/'+action,{method:'POST',body:{idempotency_key:keys.get(command)}});if(!active()||ticket!==epoch)return;snapshot=result;keys.delete(command);notice=action==='disconnect'?'Estado atualizado após a solicitação de desconexão.':'Acompanhe a autorização abaixo.'}
  catch(e){if(!active()||ticket!==epoch)return;notice=safeError(e);snapshot=snapshot?{...snapshot,integrations:rows().map(row=>({...row,qr_data_url:null,connect_url:null,expires_at:null,state:row.id===id?'error':row.state}))}:null;if(e.status===401)onSessionExpired()}
  finally{if(active()&&ticket===epoch){busy=null;draw();schedule()}}
 }
 draw();refresh();
 return {refresh,busy:()=>busy!==null,destroy(){disposed=true;epoch++;stop();clearTimeout(tickTimer);keys.clear();snapshot=null;root.replaceChildren()}};
}
