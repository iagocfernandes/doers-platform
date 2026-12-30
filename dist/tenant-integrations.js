import {icon} from './ui.js';
import {escapeHTML as esc} from './ui.js';
import {renderAgentPortrait,hydrateAgentPortraits} from './agent-portrait.js';
import {renderIntegrationBrand} from './integration-brand.js';
import {mountIntegrationConfigurations} from './integration-configurations.js';
import {mountIntegrationCatalog} from './integration-catalog.js';
import {trackWhatsAppPairing} from './whatsapp-pairing-ui-state.js';

const labels={not_configured:'Não configurado',disconnected:'Desconectado',connecting:'Aguardando autorização',qr_pending:'Leia o QR code',connected:'Conectado',expired:'Autorização expirada',error:'Estado não confirmado',unsupported:'Indisponível neste perfil'};
const setupMessage='A Doers precisa ativar a autorização de contas para este espaço.';
const reasons={profile_unsupported:'A autorização guiada não está disponível neste perfil.',bridge_unavailable:'O serviço de WhatsApp não respondeu.',qr_expired:'O QR code expirou. Gere um novo para conectar.',authorization_expired:'O link de autorização expirou. Gere um novo para continuar.',connection_failed:'A conexão não foi concluída. Você pode tentar novamente.',stale_status:'A última consulta está desatualizada. Atualize para conferir a conexão.',service_unavailable:'O serviço não respondeu. Atualize para conferir a conexão.',composio_not_configured:setupMessage,revocation_not_supported:'O serviço não confirmou a revogação. Confira o acesso no aplicativo de origem.',pending_command:'A solicitação anterior está sendo conferida. Atualize para acompanhar.'};
Object.assign(reasons,{
 native_maintenance_required:'O pareamento está indisponível agora. Verifique a conexão e tente novamente.',
 native_session_preserved:'A sessão existente está guardada. Peça à equipe para conferir a conexão.',
 native_session_metadata_required:'A equipe precisa conferir as permissões da sessão original.',
 native_activation_pending:'QR code confirmado. Estamos preparando a conexão.',
 native_activation_in_progress:'Estamos ativando a nova sessão. Aguarde a confirmação.',
 native_activation_failed:'Não foi possível ativar a nova sessão. Você pode tentar novamente quando a conexão estiver disponível.',
 native_activation_confirmed:'A nova sessão do WhatsApp está pronta.',
 native_activation_unconfirmed:'Ainda não foi possível confirmar a nova conexão. Verifique novamente em instantes.',
 native_activation_unavailable:'O serviço de conexão está indisponível agora. Verifique novamente em instantes.',
 native_qr_refreshing:'O código expirou. Aguarde o próximo QR code.',
 native_pairing_confirming:'Confirmando a vinculação. Aguarde alguns segundos.',
 native_pairing_cancelling:'Cancelando a tentativa de pareamento…',
 native_pairing_recovery:'Peça à equipe para conferir a tentativa anterior.',
 native_pairing_number_mismatch:'O celular pareado tem outro número. A equipe precisa conferir a tentativa.',
 native_passkey_required:'O WhatsApp pediu confirmação por chave de acesso. Peça à equipe para retomar.',
});
const presets={
 notion:['https://api.notion.com/v1','Token da integração Notion'],
 github:['https://api.github.com','Token de acesso do GitHub'],
 hubspot:['https://api.hubapi.com','Token do aplicativo privado HubSpot'],
 slack:['https://slack.com/api','Token do aplicativo Slack'],
 gmail:['https://gmail.googleapis.com/gmail/v1','Token de acesso do Google'],
 googlecalendar:['https://www.googleapis.com/calendar/v3','Token de acesso do Google'],
 googledrive:['https://www.googleapis.com/drive/v3','Token de acesso do Google'],
};
const serviceResources={
 gmail:'Mensagens, marcadores e rascunhos',
 googlecalendar:'Agendas, eventos e convidados',
 googledrive:'Arquivos, pastas e documentos',
 slack:'Canais, mensagens e perfis',
 notion:'Páginas e bancos de dados compartilhados com a integração',
 github:'Repositórios, issues e pull requests',
 hubspot:'Contatos, empresas e negócios',
 supabase:'Organizações, projetos e recursos de banco de dados',
};
const pending=row=>['connecting','qr_pending'].includes(row.state);
const finishing=row=>['native_activation_pending','native_activation_in_progress'].includes(row.reason_code)&&row.state==='connecting';
const hasTime=(row,max)=>{const remaining=Date.parse(row.expires_at)-Date.now();return remaining>0&&remaining<=max};
const officialLink=value=>{if(typeof value!=='string'||value.length>2048||/\s/.test(value))return null;try{const u=new URL(value);return u.protocol==='https:'&&u.hostname==='connect.composio.dev'&&(!u.port||u.port==='443')&&!u.username&&!u.password&&/^\/link\/[A-Za-z0-9_-]+$/.test(u.pathname)&&!u.hash?u.href:null}catch{return null}};
const authLink=row=>row.state==='connecting'&&hasTime(row,86400000)?officialLink(row.connect_url):null;
const safeQR=value=>typeof value==='string'&&value.length<=262200&&/^data:image\/png;base64,iVBORw0KGgo[A-Za-z0-9+/=]+$/.test(value)?value:null;
const safeClickUpTaskURL=value=>{if(typeof value!=='string'||value.length>2048||/\s/.test(value))return null;try{const u=new URL(value);return u.protocol==='https:'&&u.hostname==='app.clickup.com'&&(!u.port||u.port==='443')&&!u.username&&!u.password&&/^\/t\/[A-Za-z0-9_-]+\/?$/.test(u.pathname)&&!u.hash?u.href:null}catch{return null}};
const clickUpListId=value=>{if(typeof value!=='string'||value.length>2048||/\s/.test(value))return null;try{const u=new URL(value);if(u.protocol!=='https:'||u.hostname!=='app.clickup.com'||u.port&&u.port!=='443'||u.username||u.password||u.hash)return null;const match=u.pathname.match(/(?:^|\/)li\/(\d+)(?:\/|$)/);return match?.[1]||null}catch{return null}};
const safeError=e=>e?.status===401?'Sua sessão expirou. Entre novamente.':e?.status===403?'Seu acesso permite apenas consultar as integrações.':e?.status===409?'A solicitação anterior precisa ser conferida. Atualize antes de tentar novamente.':'Não foi possível confirmar a conexão. Atualize ou repita a solicitação.';
const accountVerified=row=>row.state==='connected'&&(row.account==null||row.account?.verified===true&&row.account?.state==='verified');
const availableAgentActions=row=>{
 const access=row?.agent_access;
 if(access?.state!=='available'||access.verified!==false||!Array.isArray(access.capabilities))return [];
 return access.capabilities.filter(label=>typeof label==='string'&&label.trim()&&label.trim().length<=200).map(label=>label.trim()).slice(0,20);
};
const agentAccessNext=row=>availableAgentActions(row).length&&row?.next_step==='ask_agent'
 ? 'Peça ao agente o que precisa, na conversa direta com ele. A conclusão será confirmada ali.' : '';
const agentAccessMissing=row=>row?.agent_access?.reason_code==='connected_by_someone_else'?'Outra pessoa conectou esta conta. O agente só a usa a pedido dela.':'';
const observedTime=new Intl.DateTimeFormat('pt-BR',{hour:'2-digit',minute:'2-digit',second:'2-digit',timeZone:'America/Sao_Paulo'});
const observedLabel=row=>row.observed_at&&Number.isFinite(Date.parse(row.observed_at))?observedTime.format(new Date(row.observed_at)):'';
const apiKeyOnly=row=>Array.isArray(row.auth_schemes)&&row.auth_schemes.includes('API_KEY')&&
 !(Array.isArray(row.managed_auth_schemes)&&row.managed_auth_schemes.some(scheme=>['OAUTH2','OAUTH1','DCR_OAUTH'].includes(scheme)));

/** url(suffix) must preserve organization + parent UUID + exact profile query. */
export function mountTenantIntegrations(root,{api,url,organizationId,agentId,profileId,actorId,readOnly=false,mode='all',preferredToolkits=[],entry=null,onboarding=false,onboardingHref='',onSessionExpired=()=>{},onHelp,onAskAgent,openAuthorization=url=>root.ownerDocument.defaultView.location.assign(url),onContextChange=()=>{},onChannelState=()=>{},onWhatsAppConfirmed=()=>{}}){
 if(!organizationId||!agentId||!profileId)throw new Error('Integration identity required');
 let disposed=false,epoch=0,timer=null,tickTimer=null,busy=null,snapshot=null,notice='',signature='',dialog=null,helpSelection=null,lastChannelState=Symbol('unreported'),clickupTest=null,pairingConfirmed=false;
 let channelQrRequested=false;
 const doc=root.ownerDocument;
 const connectionId=entry?.kind==='connect'?entry.id:null;
 const pairing=trackWhatsAppPairing(doc.defaultView,{actorId,organizationId,agentId,profileId});
 const cards=doc.createElement('div'),advanced=doc.createElement('section'),configurationRoot=doc.createElement('div');
 const channelFeedback=doc.createElement('p');
 channelFeedback.className='tenant-channel-feedback';
 channelFeedback.setAttribute('role','status');
 channelFeedback.setAttribute('aria-atomic','true');
 const guide=doc.createElement('div');
 guide.className='tenant-integration-steve';guide.hidden=true;
 guide.innerHTML='<span class="tenant-integration-steve-portrait"></span><p>O que você quer integrar?</p><button class="btn btn-primary" type="button" data-integration-steve-open>Conversar com o Steve</button>';
 const guideButton=guide.querySelector('button'),portrait=guide.querySelector('.tenant-integration-steve-portrait');
 let portraitMarkup='';
 advanced.className='tenant-integration-guide';advanced.hidden=true;
 advanced.append(configurationRoot);
 root.replaceChildren(...(mode==='tools'?[guide]:[]),advanced,cards,...(mode==='channels'?[channelFeedback]:[]));
 let configurationView=null,configurationAccess='';
 const keys=new Map();
 const active=()=>!disposed&&root.isConnected;
 const writable=()=>!readOnly&&snapshot?.read_only===false;
 const nativePairing=row=>row?.id==='whatsapp'&&row.connection_mode==='native';
 const canPair=row=>writable()&&(!nativePairing(row)||snapshot?.role==='owner');
 const setupRequired=row=>row?.setup_required===true||snapshot?.connection_setup?.state==='required';
 const hasAdvanced=()=>snapshot?.configuration_setup?.available===true;
 const stop=()=>{clearTimeout(timer);timer=null};
 const request=async(suffix='',options={})=>{const result=await api(url(suffix),options);if(result?.organization_id!==organizationId||result?.agent_id!==agentId||result?.profile_id!==profileId||!Array.isArray(result.integrations))throw new Error('Integration scope mismatch');return result};
 const requestClickUpTest=async(body)=>{const result=await api(url('/clickup/test-task'),{method:'POST',body});if(result?.organization_id!==organizationId||result?.agent_id!==agentId||result?.profile_id!==profileId)throw new Error('Integration scope mismatch');return result};
 function expired(row){return pending(row)&&row.expires_at&&Date.parse(row.expires_at)<=Date.now()}
 // Toolkits suggested by the profile's creation preset come first in Tools.
 const priority=new Map(preferredToolkits.map((slug,index)=>[slug,index]));
 function rows(){
  const current=snapshot?.integrations||[];
  const items=current.map((row,index)=>{
   if(!expired(row))return row;
   const expiredRow={...row,state:'expired',reason_code:row.kind==='composio'?'authorization_expired':'qr_expired',
    qr_data_url:null,connect_url:null,expires_at:null};
   if(nativePairing(row))current[index]=expiredRow;
   return expiredRow;
  }).filter(row=>mode==='channels'?row.kind==='channel'&&(!onboarding||row.id==='whatsapp'):mode==='tools'?row.kind==='composio':true);
  if(mode==='tools'&&priority.size)items.sort((a,b)=>(priority.get(a.id)??priority.size)-(priority.get(b.id)??priority.size));
  return items;
 }
 function reportChannelState(result=snapshot,fallback=null){
  if(disposed||mode!=='channels'||typeof onChannelState!=='function')return;
  const row=result?.integrations?.find(item=>item.id==='whatsapp'&&item.kind==='channel');
  const state=row?.active_session===true?'connected':row?.state||fallback;
  if(state===lastChannelState)return;
  lastChannelState=state;onChannelState(state);
 }
 function observePairing(result){
  if(mode!=='channels')return;
  const row=result.integrations.find(item=>item.id==='whatsapp'&&item.kind==='channel');
  if(row&&canPair(row)&&pairing.observe(row,onboarding)&&!pairingConfirmed){
   pairingConfirmed=true;onWhatsAppConfirmed();
  }
 }
 function schedule(){
  stop();if(!active())return;
  const checking=rows().some(pending)||mode==='channels'&&pairing.inProgress();
  timer=setTimeout(()=>refresh(true),checking?3000:15000);
 }
 function helpContext(id){
  const row=rows().find(item=>item.id===id)||(snapshot&&helpSelection?.id===id&&helpSelection);
  if(!row||row.kind!=='composio')return configurationView?.helpContext(id)||null;
  const verified=accountVerified(row),canStart=writable()&&!setupRequired(row)&&row.can_connect===true;
  let step='Conferir o estado no painel.';
  if(!writable())step='Peça a um operador para conduzir a conexão.';
  else if(setupRequired(row))step=setupMessage;
  else if(availableAgentActions(row).length)step=agentAccessNext(row);
  else if(verified&&agentAccessMissing(row))step=agentAccessMissing(row);
  else if(verified)step='A conta está autorizada. A Doers ainda precisa verificar as operações disponíveis para este agente.';
  else if(authLink(row))step=apiKeyOnly(row)?'Use Continuar autorização e informe a chave na página de autorização.':'Use Continuar autorização. Escolha a conta e revise as permissões quando forem solicitadas.';
  else if(pending(row))step='Aguarde a confirmação do serviço ou use Atualizar.';
  else if(canStart)step=apiKeyOnly(row)?'Gere o link e informe a chave apenas na página de autorização.':'Use Conectar conta para gerar o link de autorização.';
  else if(row.state==='unsupported'||row.reason_code==='profile_unsupported')step='Confira as opções de configuração avançada com o administrador.';
  const name=row.name;
  return {
   title:name,sourceLabel:'Integração',source:{kind:'integration',id:row.id},
   excerpt:[`Serviço: ${name}`,`Estado da conta: ${verified?'Conta autorizada':labels[row.state]||'Disponível no catálogo'}`,availableAgentActions(row).length?`O que o agente pode fazer no Doers: ${availableAgentActions(row).join(' ')}`:'Acesso do agente a este serviço: ainda não verificado por esta conexão.',`Próximo passo: ${step}`].join('\n'),
   suggestions:[`Me guie pelo próximo passo da conexão com ${name}.`,`O que o agente pode fazer com ${name} agora?`],
  };
 }
 function showHelpFallback(details){
  modal('Ajuda com '+details.title,`<p>O chat do Steve está indisponível neste perfil.</p><p>${esc(details.excerpt.split('\n').at(-1))}</p>`);
 }
 function help(row,returnFocus){
  helpSelection=rows().some(item=>item.id===row.id)?null:row;
  const details=helpContext(row.id);
  if(!details||typeof onHelp!=='function')return;
  if(onHelp(details,{returnFocus})===false)showHelpFallback(details);
 }
 function connectionActions(row,canWrite){
  const hosted=row.kind==='composio',setup=hosted&&setupRequired(row),id=esc(row.id);
  const link=canWrite&&hosted&&!setup&&authLink(row);
  const canConnect=canWrite&&!setup&&!pending(row)&&row.state!=='connected'&&row.can_connect===true;
  let start='';
  if(link){
   start=`<a class="btn btn-primary" href="${esc(link)}" ${row.id===connectionId?'':'target="_blank"'} rel="noopener noreferrer" aria-label="Continuar autorização de ${esc(row.name)}" data-authorize="${id}" data-focus="authorize-${id}">Continuar autorização</a>`;
  }else if(canConnect){
   const startLabel=busy===row.id+':connect'?(hosted?'Gerando link…':'Conectando…'):row.state==='expired'?(hosted?'Gerar novo link':'Gerar nova autorização'):hosted?(apiKeyOnly(row)?'Gerar link para chave':'Conectar conta'):'Conectar';
   start=`<button class="btn btn-primary" type="button" data-connect="${id}" data-focus="connect-${id}" ${busy?'disabled':''}>${startLabel}</button>`;
  }else if(canWrite&&!setup&&row.state==='expired'){
   start=`<button class="btn btn-secondary" type="button" data-recheck="${id}" data-focus="recheck-${id}" ${busy?'disabled':''}>Conferir autorização</button>`;
  }
  const disconnect=canWrite&&row.can_disconnect===true
   ? `<button class="btn btn-secondary" type="button" data-disconnect="${id}" data-focus="disconnect-${id}" ${busy?'disabled':''}>${busy===row.id+':disconnect'?'Desconectando…':pending(row)?'Cancelar conexão':'Desconectar'}</button>`
   : '';
  return {start,disconnect,link};
 }
 function setCountdown(element,row){
  const remaining=Math.max(0,Math.ceil((Date.parse(row.expires_at)-Date.now())/1000));
  element.textContent=`Expira em ${Math.floor(remaining/60)}:${String(remaining%60).padStart(2,'0')}.`;
 }
 function connectedNumber(row){
  const value=typeof row.connected_number==='string'&&/^\+[1-9][0-9]{6,14}$/.test(row.connected_number)?row.connected_number:null;
  if(!value)return null;
  const digits=value.slice(1);
  if(!digits.startsWith('55'))return value;
  const local=digits.slice(2),area=local.slice(0,2),subscriber=local.slice(2);
  if((subscriber.length===8||subscriber.length===9)&&area.length===2)return `+55 ${area} ${subscriber.length===9?subscriber.slice(0,5):subscriber.slice(0,4)}-${subscriber.slice(-4)}`;
  return value;
 }
 function channelQRInstructions(row,qr){
  const guidance=nativePairing(row)&&row.active_session?'Use o celular com o mesmo número que o Steve atende hoje.':'Use o celular com a conta que você quer conectar.';
  return `<p>${guidance}</p><img src="${esc(qr)}" width="240" height="240" alt="QR code para vincular o WhatsApp deste agente"><ol><li>No WhatsApp, abra <strong>Aparelhos conectados</strong>.</li><li>Toque em <strong>Conectar um aparelho</strong> e leia o código.</li></ol><p>Se estiver no próprio celular, abra a Doers em outra tela para escanear.</p><p class="tenant-channel-qr-status" data-countdown="${esc(row.id)}"></p>`;
 }
 function channelCard(row,canWrite){
  const id=esc(row.id),name=esc(row.name);
  const number=canWrite?connectedNumber(row):null;
  const activeSession=row.state==='connected'||row.active_session===true;
  const native=nativePairing(row);
  const activationPending=native&&finishing(row);
  const previousSession=pairing.hidesOldSession(row,onboarding);
  const waiting=previousSession&&pairing.waiting(row);
  const displayedState=previousSession?(waiting?'connecting':'current_session'):row.state;
  const allowed=canPair(row);
  const qr=allowed&&row.state==='qr_pending'&&hasTime(row,300000)&&safeQR(row.qr_data_url);
  const connect=allowed&&!pending(row)&&(!activeSession||native)&&row.can_connect===true;
  const setup=onboardingHref&&allowed&&row.configured&&(!activeSession||native)&&!['unsupported','not_configured'].includes(row.state);
  const disconnect=allowed&&row.can_disconnect===true&&(!native&&!onboarding||row.state!=='connected');
  const statusLabel=waiting?'Confirmando a nova conexão':previousSession?'Sessão atual em uso':
   activationPending?'Ativando WhatsApp':native&&row.state==='error'?'Pareamento não concluído':labels[row.state]||labels.error;
  const badge='<span class="tenant-channel-state" data-state="'+esc(displayedState)+'">'+esc(statusLabel)+'</span>';
  const sessionStatus=waiting||row.state!=='connected'&&activeSession?'Sessão atual em uso':activationPending&&!activeSession?'Conexão atual sem confirmação.':'';
  const check='<button class="btn btn-secondary" type="button" data-recheck="'+id+'" data-focus="recheck-'+id+'" '+(busy?'disabled':'')+'>'+icon('refresh')+' Verificar conexão</button>';
  const primary=setup?`<a class="btn btn-primary" href="${esc(onboardingHref)}" data-channel-setup data-focus="setup-${id}">${qr?'Ver QR code':pending(row)?'Acompanhar conexão':'Configurar WhatsApp'}</a>`
   :qr?(onboarding?'':'<button class="btn btn-primary" type="button" data-channel-qr="'+id+'" data-focus="qr-'+id+'">Ver QR code</button>')
   :connect?'<button class="btn btn-primary" type="button" data-connect="'+id+'" data-focus="connect-'+id+'" '+(busy?'disabled':'')+'>'+(busy===row.id+':connect'?'Preparando QR code…':row.state==='expired'?'Gerar novo QR code':waiting?'Tentar novamente':activeSession?'Renovar sessão':'Conectar WhatsApp')+'</button>'
   :onboarding&&row.state==='connected'&&!previousSession?'':check;
  const remove=disconnect?'<details class="tenant-channel-overflow"><summary aria-label="Opções da conexão" data-focus="options-'+id+'">'+icon('more')+'</summary><div class="tenant-channel-menu"><button class="tenant-channel-menu-action" type="button" data-disconnect="'+id+'" data-focus="disconnect-'+id+'">'+(native||pending(row)?'Cancelar conexão':'Desconectar WhatsApp…')+'</button></div></details>':'';
  const hint=previousSession&&row.reason_code==='native_activation_confirmed'?'':reasons[row.reason_code]||(row.state==='disconnected'?'Vincule uma conta pelo QR code do seu celular.':row.state==='connecting'?'Aguardando confirmação do serviço.':'');
  return `<article class="tenant-integration-card tenant-channel-card" data-integration="${id}" data-channel-state="${esc(displayedState)}">
   <div class="tenant-channel-brand"><span class="tenant-channel-mark">${renderIntegrationBrand(row)}</span>
    <div class="tenant-channel-info"><h4>${name}</h4>
     <div class="tenant-channel-status">
      ${activeSession&&canWrite?`<p class="tenant-channel-number" dir="ltr">${esc(number||'Número conectado não identificado.')}</p>`:''}
      ${badge}
     </div>
     ${sessionStatus?`<p class="tenant-channel-observed">${esc(sessionStatus)}</p>`:''}
     ${row.state==='connected'&&!previousSession?'<p class="tenant-channel-observed" data-observed="'+id+'"></p>':''}
     ${hint?'<p class="tenant-channel-hint">'+esc(hint)+'</p>':''}
    </div>
   </div>
   ${primary||remove?`<div class="tenant-channel-actions">${primary}${remove}</div>`:''}
   ${onboarding&&qr?`<div class="tenant-channel-qr-dialog tenant-onboarding-qr" data-focus="onboarding-qr" tabindex="-1">${channelQRInstructions(row,qr)}</div>`:''}
  </article>`;
 }
 function card(row,canWrite){
  if(mode==='channels'&&row.id==='whatsapp')return channelCard(row,canWrite);
  if(nativePairing(row))canWrite=canPair(row);
  const hosted=row.kind==='composio',verified=hosted&&accountVerified(row),setup=hosted&&setupRequired(row);
  const showNumber=canWrite&&row.id==='whatsapp'&&row.state==='connected';
  const number=showNumber&&connectedNumber(row);
  const qr=canWrite&&row.state==='qr_pending'&&hasTime(row,300000)&&safeQR(row.qr_data_url);
  const {start,disconnect}=connectionActions(row,canWrite);
  const stateLabel=verified?'Conta autorizada':hosted&&row.state==='connected'?labels.error:setup&&row.state==='not_configured'?'Ativação necessária':labels[row.state]||labels.error;
  const hint=hosted?(priority.has(row.id)?'Sugerida para este agente.':''):reasons[row.reason_code]||
   (row.state==='connected'?'Autenticação confirmada pelo WhatsApp.':
    row.id==='whatsapp'&&row.state==='disconnected'?'Use o WhatsApp no celular para vincular este ambiente.':'');
  const id=esc(row.id),name=esc(row.name);
  return `<article class="tenant-integration-card${hosted?' tenant-integration-card-hosted':''}" data-integration="${id}">
   <div class="tenant-integration-title"><div class="integration-service-name">${renderIntegrationBrand(row)}<h4>${name}</h4></div><span class="tenant-integration-state" data-state="${verified||!hosted||row.state!=='connected'?esc(row.state):'error'}">${esc(stateLabel)}</span></div>
   ${hint?`<p>${esc(hint)}</p>`:''}
   ${showNumber?`<p>${number?`Número conectado <strong dir="ltr">${esc(number)}</strong>`:'Número conectado não identificado.'}</p>`:''}
   ${qr?`<div class="tenant-integration-qr"><img src="${esc(qr)}" width="240" height="240" alt="QR code para vincular o WhatsApp deste agente"><p>No celular, abra Configurações → Aparelhos conectados → Conectar aparelho.</p><p>Se você está neste celular, abra o painel em outra tela para escanear.</p><p data-countdown="${id}"></p></div>`:''}
   ${!hosted&&row.state==='connecting'?'<p>Aguardando confirmação do serviço…</p>':''}
   ${row.state==='qr_pending'&&!qr&&!canWrite?'<p>Uma conexão está aguardando autorização de um operador.</p>':''}
   <div class="tenant-integration-actions">
    ${hosted?`<div class="tenant-integration-primary">${start||disconnect}</div>`:start+disconnect}
    ${hosted?`<button class="btn btn-ghost" type="button" data-integration-details="${id}" data-focus="details-${id}" aria-label="Detalhes de ${name}" aria-haspopup="dialog">Detalhes</button>`:''}
    ${hosted&&canWrite&&typeof onHelp==='function'?`<button class="btn btn-secondary" type="button" data-help="${id}" data-focus="help-${id}">Pedir ajuda ao Steve</button>`:''}
   </div>
   ${hosted?'':`<p class="tenant-integration-observed" data-observed="${id}"></p>`}
  </article>`;
 }
 function accessDetails(row,showCountdown){
  const verified=accountVerified(row), permissions=verified&&Array.isArray(row.account?.permissions)
   ? row.account.permissions.filter(label=>typeof label==='string'&&label.trim()) : [];
  const actions=availableAgentActions(row),agentNext=agentAccessNext(row);
  const partial=verified&&row.account?.permissions_partial===true;
  const permissionStatus=verified?(partial?'Permissões sem descrição disponível.':'O serviço não informou as permissões concedidas.'):
   row.state==='connecting'?'Aguardando autorização.':'Sem autorização confirmada.';
  const resources=Object.hasOwn(serviceResources,row.id)?serviceResources[row.id]:row.description;
  const next=setupRequired(row)?setupMessage:reasons[row.reason_code]||
   (authLink(row)?(apiKeyOnly(row)?'Informe a chave na página de autorização.':'Escolha a conta e revise as permissões na página de autorização.'):'');
  return `<dl class="tenant-access-details">
   ${resources?`<div><dt>Recursos do serviço</dt><dd>${esc(resources)}</dd></div>`:''}
   <div><dt>Permissões da conta</dt><dd>${permissions.length?`<ul>${permissions.map(label=>`<li>${esc(label)}</li>`).join('')}</ul>`:esc(permissionStatus)}
    ${permissions.length&&partial?`<p>Algumas permissões não foram detalhadas.</p>`:''}</dd></div>
   <div><dt>Acesso do agente no Doers</dt><dd>${actions.length?`<ul>${actions.map(action=>`<li>${esc(action)}</li>`).join('')}</ul>${agentNext?`<p>${esc(agentNext)}</p>`:''}
    ${typeof onAskAgent==='function'?`<div class="tenant-integration-actions"><button class="btn btn-secondary" type="button" data-ask-agent="${esc(row.id)}" data-focus="ask-agent-${esc(row.id)}">Pedir a este agente</button></div>`:''}`:esc(agentAccessMissing(row)||'Ações ainda não verificadas.')}</dd></div>
   ${next?`<div><dt>Próximo passo</dt><dd>${esc(next)}${showCountdown?'<p data-authorization-countdown></p>':''}</dd></div>`:''}
   ${clickUpTaskDetails(row)}
   <div hidden data-details-observed><dt>Última verificação</dt><dd><time></time></dd></div>
  </dl>`;
 }
 function clickUpTaskDetails(row){
  if(row.id!=='clickup'||!accountVerified(row)||row.clickup_task_creation!=='available')return '';
  const verified=row.clickup_task_creation_verified===true?'<p>Criação confirmada nesta conexão</p>':'';
  let test='';
  if(writable()){
   if(clickupTest?.task){
    test=`<p role="status">Tarefa criada: <a href="${esc(clickupTest.task.url)}" target="_blank" rel="noopener noreferrer">${esc(clickupTest.task.name)}</a></p>`;
   }else{
    const destination=clickupTest?.ambiguous
     ? `<p>Há mais de uma lista. Cole a URL da lista do ClickUp para continuar.</p>
       <label>URL da lista <input type="url" data-clickup-list-url data-focus="clickup-list-url" value="${esc(clickupTest.listURL||'')}" placeholder="https://app.clickup.com/…/li/123" autocomplete="url"></label>`
     : '<p>O teste cria uma tarefa real chamada “Teste de integração do Doers”.</p>';
    test=destination+(clickupTest?.error?`<p role="status">${esc(clickupTest.error)}</p>`:'')
     +`<div class="tenant-integration-actions"><button class="btn btn-primary" type="button" data-clickup-test data-focus="clickup-test" ${busy?'disabled':''}>${busy==='clickup:test'?'Criando tarefa…':'Criar tarefa de teste'}</button></div>`;
   }
  }
  return `<div><dt>Tarefas pelo WhatsApp</dt><dd><p>Criar tarefas no ClickUp via WhatsApp</p>${verified}${test}</dd></div>`;
 }
 function showAccessDetails(row,control){
  const node=modal('Detalhes de '+row.name,'<div data-access-details></div>');
  node.querySelector('.tenant-modal').classList.add('tenant-access-modal');
  dialog.detailsId=row.id;dialog.previous=control.closest('details')?.querySelector('summary')||control;
  control.closest('details')?.removeAttribute('open');
  node.addEventListener('click',clickCard);
  drawAccessDetails(row);
 }
 function drawAccessDetails(row){
  if(!row){closeDialog();return}
  const body=dialog.node.querySelector('[data-access-details]');
  const canWrite=writable(),{start,disconnect,link}=connectionActions(row,canWrite);
  const showAdvanced=canWrite&&hasAdvanced()&&(setupRequired(row)||!pending(row)&&row.state!=='connected');
  const markup=accessDetails(row,!!link)
   +(start&&disconnect?`<div class="tenant-integration-actions">${disconnect}</div>`:'')
   +(showAdvanced?advancedOptions(esc(row.id)):'');
  if(markup!==dialog.detailsMarkup){
   const open=body.querySelector('[data-advanced]')?.open;
   const focus=body.contains(doc.activeElement)?doc.activeElement.dataset.focus:null;
   dialog.detailsMarkup=markup;body.innerHTML=markup;
   const options=body.querySelector('[data-advanced]');
   if(open&&options)options.open=true;
   if(focus){
    const replacement=[...body.querySelectorAll('[data-focus]')].find(el=>el.dataset.focus===focus&&!el.disabled);
    (replacement||dialog.node.querySelector('[data-close]')).focus();
   }
  }
  const observed=observedLabel(row),time=body.querySelector('time');
  time.closest('[data-details-observed]').hidden=!observed;
  time.dateTime=observed?row.observed_at:'';
  time.textContent=observed;
  const countdown=body.querySelector('[data-authorization-countdown]');
  if(countdown)setCountdown(countdown,row);
 }
 function advancedOptions(id){
  return `<details class="tenant-integration-advanced" data-advanced="${id}"><summary data-focus="advanced-${id}">Outras formas de conectar</summary><div class="tenant-integration-actions">
   ${typeof onHelp==='function'?`<button type="button" class="btn btn-secondary" data-guide-config="${id}" data-focus="guide-${id}">Configurar com o Steve</button>`:''}
   <button type="button" class="btn btn-secondary" data-api-config="${id}" data-focus="api-${id}">Configurar por API ou token</button>
   <button type="button" class="btn btn-secondary" data-oauth-config="${id}" data-focus="oauth-${id}">Configurar aplicativo OAuth próprio</button>
  </div></details>`;
 }
 function findControl(key){
  return [...cards.querySelectorAll('[data-focus]')].find(el=>
   el.dataset.focus===key&&!el.disabled&&(el.matches('summary')||!el.closest('details:not([open])')),
  );
 }
 function focusControl(key){
  const element=findControl(key);
  element?.focus();
  return !!element;
 }
 function draw(){
  if(!active())return;
  const items=rows(),canWrite=writable();
  const visible=connectionId?items.filter(row=>row.id===connectionId):items;
  const stamp=JSON.stringify([items.map(({observed_at,account,...row})=>[row,account?.state,account?.verified]),canWrite,busy,notice,!!snapshot,setupRequired(),hasAdvanced(),pairing.inProgress()]);
  if(stamp!==signature){
   signature=stamp;
   const focus=cards.contains(document.activeElement)?document.activeElement.dataset.focus:null;
   const recheck=!snapshot&&notice?'<button class="btn btn-secondary" type="button" data-recheck data-focus="refresh">Verificar conexão</button>':'';
   const channelHeading=mode==='channels'?(onboarding?recheck:`<div class="tenant-channels-heading"><h3 id="tenant-integrations-title">Conexão</h3>${recheck}</div>`):'';
   const standardHeading=mode==='channels'?'':`<div class="tenant-integrations-heading"><div><h3 id="tenant-integrations-title">Integrações deste agente</h3><p>Conecte uma conta e confira o acesso do agente.</p></div>${canWrite?'<button class="btn btn-primary" type="button" data-add-tool data-focus="add-tool">+ Adicionar ferramenta</button>':''}<button class="btn btn-secondary" type="button" data-refresh data-focus="refresh" ${busy?'disabled':''}>Atualizar</button></div>`;
   const sectionLabel=onboarding?'aria-label="Conexão do WhatsApp"':'aria-labelledby="tenant-integrations-title"';
   const loading=onboarding?'Consultando o WhatsApp…':'Consultando integrações…';
   const empty=onboarding&&snapshot&&!items.length?'O WhatsApp está indisponível para este agente.':'';
   cards.innerHTML=`<section class="tenant-integrations${mode==='channels'?' tenant-channels':''}" ${sectionLabel}>${channelHeading}${standardHeading}<p class="tenant-integrations-notice" role="status" aria-live="polite">${esc(notice||(!snapshot?loading:empty))}</p>${readOnly||snapshot?.read_only?'<p>Seu acesso permite consultar. Um operador pode conectar e desconectar serviços.</p>':''}<div class="tenant-integrations-grid">${visible.map(row=>card(row,canWrite)).join('')}</div></section>`;
   if(focus){
    const previousAuthorization=focus.startsWith('authorize-')&&items.find(row=>'authorize-'+row.id===focus);
    if(previousAuthorization&&!authLink(previousAuthorization)){
     const id=previousAuthorization.id;
     focusControl('connect-'+id)||focusControl('recheck-'+id)||focusControl('disconnect-'+id)||focusControl('details-'+id);
    }else if(!focusControl(focus)&&focus.startsWith('recheck-')){
     if(!focusControl('connect-'+focus.slice('recheck-'.length)))focusControl('refresh');
    }
   }
   onContextChange();
   dialog?.catalog?.refresh();
   const whatsApp=cards.querySelector('[data-integration="whatsapp"]');
   const announcement=whatsApp?.querySelector('.tenant-channel-state')?.textContent||'';
   if(channelFeedback.textContent!==announcement)channelFeedback.textContent=announcement;
  }
  if(dialog?.detailsId)drawAccessDetails(items.find(row=>row.id===dialog.detailsId));
  if(dialog?.channelQrId){
   const row=items.find(item=>item.id===dialog.channelQrId);
   const qr=safeQR(row?.qr_data_url);
   if(!canPair(row)||row?.state!=='qr_pending'||!qr||!hasTime(row,300000)||
       nativePairing(row)&&row.pairing_attempt_id!==dialog.channelAttemptId)closeDialog();
   else if(dialog.qrImage.getAttribute('src')!==qr)dialog.qrImage.setAttribute('src',qr);
  }
  for(const row of items){
   const observed=Array.from(root.querySelectorAll('[data-observed]')).find(el=>el.dataset.observed===row.id);
   if(observed){const label=observedLabel(row);observed.textContent=label?'Verificado às '+label:''}
   const countdown=Array.from(root.querySelectorAll('[data-countdown]')).find(el=>el.dataset.countdown===row.id);
   if(countdown)setCountdown(countdown,row);
  }
  clearTimeout(tickTimer);tickTimer=null;
  if(items.some(row=>pending(row)&&row.expires_at))tickTimer=setTimeout(()=>{if(active())draw()},1000);
  advanced.hidden=!snapshot||mode==='channels';
  if(mode==='channels')return;
  const available=hasAdvanced(),runtimeAvailable=snapshot?.runtime_setup?.available===true,key=String(available)+':'+String(canWrite)+':'+String(runtimeAvailable);
  if(snapshot&&key!==configurationAccess){configurationAccess=key;configurationView?.destroy();configurationView=mountIntegrationConfigurations(configurationRoot,{api,url,organizationId,agentId,profileId,readOnly:!canWrite,available,runtimeAvailable,onSessionExpired,onHelp,onContextChange})}
 }
 function openAdvanced(row,kind){
  if(!writable()||!hasAdvanced())return;
  if(kind==='oauth2'){configurationView?.open({kind,name:row.name,auth_type:'oauth2'});return}
  const preset=presets[row.id];
  configurationView?.open({kind,name:row.name,auth_type:'bearer',settings:{base_url:preset?.[0]||''},secret_labels:{token:preset?.[1]||'Token de acesso'}});
 }
 function authorization(id){
  const row=rows().find(item=>item.id===id&&item.kind==='composio');
  return row&&writable()&&!setupRequired(row)?authLink(row):null;
 }
 function clickCard(event){
  const control=event.target.closest('button,[data-authorize]');
  if(!control)return;
  const inDetails=dialog?.detailsId&&dialog.node.contains(control);
  if(!inDetails&&!cards.contains(control))return;
  const {connect,disconnect,addTool,refresh:refreshButton,authorize,recheck,help:helpId,apiConfig,oauthConfig,guideConfig,integrationDetails,askAgent,channelQr,clickupTest:clickupTestAction}=control.dataset;
  if(authorize!==undefined){
   if(!authorization(authorize)){event.preventDefault();draw();void refresh()}
   return;
  }
  if(refreshButton!==undefined||recheck!==undefined){void refresh(false,recheck!==undefined);return}
  if(addTool!==undefined){openCatalog();return}
  if(clickupTestAction!==undefined){if(inDetails&&dialog.detailsId==='clickup')void createClickUpTestTask();return}
  const id=connect||disconnect||helpId||apiConfig||oauthConfig||guideConfig||integrationDetails||channelQr||askAgent;
  const row=rows().find(item=>item.id===id);
  if(!row||inDetails&&id!==dialog.detailsId)return;
  if(integrationDetails){showAccessDetails(row,control);return}
  if(channelQr!==undefined){showWhatsAppQR(row,control);return}
  if(askAgent){
   if(inDetails&&availableAgentActions(row).length&&typeof onAskAgent==='function'){
    closeDialog();
    onAskAgent(profileId);
   }
   return;
  }
  const origin=inDetails?'details-'+row.id:control.dataset.focus;
  if(inDetails)closeDialog();
  if(disconnect&&mode==='channels'){confirmWhatsAppDisconnect(row,control);return}
  if(connect||disconnect){void change(row.id,connect?'connect':'disconnect',row,origin);return}
  const returnFocus=()=>findControl(origin)||findControl('refresh');
  if(helpId){help(row,returnFocus);return}
  if(guideConfig){if(!configurationView?.openGuide(row.name,returnFocus))showHelpFallback(helpContext(row.id));return}
  openAdvanced(row,apiConfig?'api':'oauth2');
 }
 async function refresh(automatic=false,announce=false){
  if(!active()||busy)return;
  if(automatic&&globalThis.document?.hidden){schedule();return}
  stop();const ticket=++epoch;
  try{
   const result=await request();
   if(!active()||ticket!==epoch)return;
   const authorized=result.integrations.some(row=>row.kind==='composio'&&accountVerified(row)&&snapshot?.integrations.some(previous=>previous.id===row.id&&pending(previous)));
   snapshot=result;reportChannelState(result,'unknown');observePairing(result);
   notice=authorized?'Conta autorizada. Confira o acesso do agente em Detalhes.':
    announce?'Conexão verificada agora.':'';
   for(const row of result.integrations){
    if(row.state==='connected')keys.delete(row.id+':connect');
    if(row.state==='disconnected')keys.delete(row.id+':disconnect');
    if(row.id==='clickup'&&['disconnected','connecting'].includes(row.state)){clickupTest=null;keys.delete('clickup:test')}
   }
   draw();
   showRequestedWhatsAppQR();
   if(entry&&!dialog&&mode==='tools'){
    const initial=entry;entry=null;
    if(initial.kind==='catalog'){focusControl('add-tool');openCatalog();}
    if(initial.kind==='hosted'){
     const row=rows().find(item=>item.id===initial.id);
     if(row)showAccessDetails(row,findControl('details-'+row.id));
    }
    if(initial.kind==='custom')void configurationView?.openDetails(initial.id);
    if(initial.kind==='connect'){
     const row=rows().find(item=>item.id===connectionId);
     if(row){
      const control=findControl('authorize-'+row.id)||findControl('connect-'+row.id)||findControl('details-'+row.id);
      const card=cards.querySelector('[data-integration="'+row.id+'"]');
      card?.scrollIntoView?.({block:'nearest'});
      control?.focus();
     }else if(writable())openCatalog(connectionId);
    }
   }
  }
  catch(e){if(!active()||ticket!==epoch)return;snapshot=null;reportChannelState(null,'unknown');notice=e?.status===404&&e.code==='not_found'?'As integrações não estão disponíveis para este agente.':safeError(e);draw();if(e.status===401){onSessionExpired();return}}
  schedule();
 }
 async function change(id,action,row,origin){
  if(!active()||busy||!row||!canPair(row))return;
  const native=nativePairing(row);
  if(action==='connect'&&(pending(row)||!native&&row.state==='connected'||row.kind==='composio'&&setupRequired(row)))return;
  if(native&&action==='disconnect'&&(!row.pairing_attempt_id||row.state==='connected'))return;
  if(row[action==='connect'?'can_connect':'can_disconnect']!==true)return;
  const command=id+':'+action;
  const whatsappConnect=mode==='channels'&&id==='whatsapp'&&action==='connect';
  if(whatsappConnect&&!onboarding)channelQrRequested=true;
  if(!whatsappConnect&&!keys.has(command))keys.set(command,crypto.randomUUID());
  const key=whatsappConnect?pairing.start(row):keys.get(command);
  const ticket=++epoch;stop();busy=command;notice='';draw();
  let nextFocus=origin;
  try{
   const body={idempotency_key:key};
   if(native&&action==='disconnect')body.attempt_id=row.pairing_attempt_id;
   const path='/'+encodeURIComponent(id)+(native?'/native-pairing':'')+'/'+action;
   const result=await request(path,{method:'POST',body});
   if(!active()||ticket!==epoch)return;
   if(native){
    const updated=result.integrations.find(item=>item.id===id&&nativePairing(item));
    if(!updated)throw new Error('Native WhatsApp status missing');
    snapshot={...snapshot,role:result.role,integrations:snapshot.integrations.map(item=>item.id===id?updated:item)};
   }else snapshot=result;
   if(id==='whatsapp'&&action==='disconnect'){pairing.cancel();channelQrRequested=false;}
   reportChannelState(snapshot);observePairing(snapshot);keys.delete(command);
   const updated=rows().find(item=>item.id===id);
   if(id==='clickup'&&updated?.state!=='connected'){clickupTest=null;keys.delete('clickup:test')}
   const link=action==='connect'?authorization(id):null;
   if(action==='disconnect'){
    notice=native?'Cancelamento solicitado.':'Estado atualizado após a solicitação de desconexão.';
    if(updated?.can_disconnect!==true)nextFocus=updated?.can_connect?'connect-'+id:'refresh';
   }else if(link){
    notice='Link de autorização pronto.';
    nextFocus='authorize-'+id;
    if(id===connectionId)openAuthorization(link);
   }else if(updated&&updated.kind==='composio'&&accountVerified(updated)){
    notice='Conta autorizada. Confira o acesso do agente em Detalhes.';
    nextFocus=updated.can_disconnect?'disconnect-'+id:'refresh';
   }else if(updated&&pending(updated)){
    notice=updated.state==='qr_pending'?'Escaneie o QR code para vincular o WhatsApp.':'Aguardando confirmação do serviço.';
    nextFocus=updated.can_disconnect?'disconnect-'+id:'refresh';
    if(onboarding&&safeQR(updated.qr_data_url))nextFocus='onboarding-qr';
   }
  }catch(e){
   if(!active()||ticket!==epoch)return;
   notice=native&&reasons[e?.code]?reasons[e.code]:safeError(e);
   if(e?.status===401||e?.status===403){snapshot=null;reportChannelState(null,'unknown');if(e.status===401)onSessionExpired();return}
   if(e?.code==='integration_setup_required'||e?.code==='integration_not_configured'){
    if(row.kind==='composio'){snapshot={...snapshot,connection_setup:{state:'required'}};notice=setupMessage}
    else notice='O serviço de WhatsApp ainda precisa ser configurado neste ambiente.';
    nextFocus='refresh';
    return;
   }
   const unavailable=e?.code==='integration_unsupported',uncertain=e?.code==='pending_command';
   if(unavailable){notice=reasons.profile_unsupported;nextFocus='refresh'}
   if(uncertain){notice=reasons.pending_command;nextFocus='refresh'}
   snapshot={...snapshot,integrations:snapshot.integrations.map(item=>item.id===id?{
    ...item,qr_data_url:null,connect_url:null,expires_at:null,state:unavailable?'unsupported':'error',
    reason_code:unavailable?'profile_unsupported':uncertain?'pending_command':'service_unavailable',
    can_connect:!unavailable&&!uncertain&&item.can_connect,
   }:item)};
  }finally{
   if(active()&&ticket===epoch){
    busy=null;draw();
    showRequestedWhatsAppQR();
    if(document.activeElement===document.body||document.activeElement?.dataset.focus===origin){
     if(!focusControl(nextFocus))focusControl('refresh');
    }
    schedule();
   }
  }
 }
 async function createClickUpTestTask(){
  const row=rows().find(item=>item.id==='clickup');
  if(!active()||busy||!writable()||!row||!accountVerified(row)||row.clickup_task_creation!=='available')return;
  const input=dialog?.node.querySelector('[data-clickup-list-url]');
  const listURL=input?.value.trim()||'';
  const listId=listURL?clickUpListId(listURL):null;
  if(listURL&&!listId){clickupTest={ambiguous:true,listURL,error:'Use uma URL válida de lista do ClickUp.'};drawAccessDetails(row);return}
  const command='clickup:test';if(!keys.has(command))keys.set(command,crypto.randomUUID());
  const ticket=++epoch;stop();busy=command;clickupTest={...(clickupTest||{}),ambiguous:!!listURL,listURL,error:''};draw();
  try{
   const result=await requestClickUpTest({idempotency_key:keys.get(command),...(listId?{list_id:listId}:{})});
   if(!active()||ticket!==epoch)return;
   const task=result.task,taskURL=safeClickUpTaskURL(task?.url);
   if(task?.name!=='Teste de integração do Doers'||!taskURL)throw new Error('Invalid ClickUp task receipt');
   clickupTest={task:{name:task.name,url:taskURL}};
   snapshot={...snapshot,integrations:snapshot.integrations.map(item=>item.id==='clickup'?{...item,clickup_task_creation_verified:true}:item)};
   keys.delete(command);notice='Tarefa de teste criada no ClickUp.';
  }catch(e){
   if(!active()||ticket!==epoch)return;
   if(e?.status===401){snapshot=null;onSessionExpired();return}
   if(e?.code==='clickup_list_ambiguous'){clickupTest={ambiguous:true,listURL,error:''};notice='Escolha uma lista do ClickUp para continuar.'}
   else {
    const errors={clickup_no_active_lists:'O ClickUp não retornou nenhuma lista ativa.',clickup_task_rejected:'O ClickUp recusou a tarefa de teste. Confira a lista escolhida.',clickup_write_denied:'A conta conectada não pode criar tarefas nessa lista.',clickup_write_unconfirmed:'O ClickUp ainda não confirmou o resultado. Confira a lista antes de tentar novamente.',clickup_proposal_unavailable:'A tentativa anterior venceu ou a conexão mudou. Atualize os detalhes.',integration_authorization_required:'A autorização do ClickUp precisa ser refeita.',integration_not_connected:'O ClickUp não está conectado neste agente.'};
    if(['clickup_task_rejected','clickup_write_denied','clickup_proposal_unavailable','integration_authorization_required','integration_not_connected'].includes(e?.code))keys.delete(command);
    clickupTest={...(clickupTest||{}),error:errors[e?.code]||'Não foi possível confirmar a criação. Confira o ClickUp antes de tentar novamente.'};
    notice='Não foi possível confirmar a criação da tarefa.';
   }
  }finally{if(active()&&ticket===epoch){busy=null;draw();schedule()}}
 }
 function showRequestedWhatsAppQR(){
  if(!channelQrRequested||doc.hidden||dialog)return;
  const row=rows().find(item=>item.id==='whatsapp');
  if(row?.state==='qr_pending'&&safeQR(row.qr_data_url)&&hasTime(row,300000)&&canPair(row)){
   showWhatsAppQR(row,findControl('qr-whatsapp'));
  }else if(row&&!pending(row)&&!pairing.waiting(row))channelQrRequested=false;
 }
 function showWhatsAppQR(row,control){
  const qr=safeQR(row?.qr_data_url);
  if(!qr||!canPair(row)||row.state!=='qr_pending'||!hasTime(row,300000)){void refresh();return}
  channelQrRequested=false;
  const node=modal('Vincular WhatsApp',`<div class="tenant-channel-qr-dialog">${channelQRInstructions(row,qr)}<button class="btn btn-secondary" type="button" data-close>Fechar QR code</button></div>`);
  dialog.previous=control;dialog.channelQrId=row.id;dialog.channelAttemptId=row.pairing_attempt_id;
  dialog.qrImage=node.querySelector('img');const countdown=node.querySelector('[data-countdown]');if(countdown)setCountdown(countdown,row);
 }
 function confirmWhatsAppDisconnect(row,control){
  if(!canPair(row)||row.can_disconnect!==true)return;
  const native=nativePairing(row);
  const title=native?'Cancelar pareamento?':'Desconectar WhatsApp?';
  const detail=native?'Você pode gerar outro código quando estiver com o celular.':'O Steve deixará de atender por esse número. Para voltar, vincule a conta pelo celular.';
  const label=native?'Cancelar pareamento':'Desconectar';
  const node=modal(title,`<div class="tenant-channel-confirm"><p>${detail}</p><div class="tenant-channel-confirm-actions"><button class="btn btn-secondary" type="button" data-close>${native?'Voltar':'Cancelar'}</button><button class="btn btn-danger" type="button" data-confirm-disconnect="${esc(row.id)}">${label}</button></div></div>`);
  dialog.previous=control.closest('details')?.querySelector('summary')||control;
  control.closest('details')?.removeAttribute('open');
  node.addEventListener('click',event=>{
   const action=event.target.closest('[data-confirm-disconnect]');
   if(!action)return;
   const current=rows().find(item=>item.id===action.dataset.confirmDisconnect);
   closeDialog();
   if(!current||native&&current.pairing_attempt_id!==row.pairing_attempt_id)return;
   void change(current.id,'disconnect',current,control.dataset.focus);
  });
 }
 function closeDialog(){
  if(!dialog)return;const {previous,node,cancel}=dialog;cancel?.();node.remove();dialog=null;
  if(previous?.isConnected)previous.focus();
  else if(!focusControl(previous?.dataset.focus))focusControl('add-tool')||focusControl('refresh');
 }
 function modal(title,body){
  closeDialog();const previous=document.activeElement,node=document.createElement('div');
  node.className='tenant-modal-backdrop';node.innerHTML=`<section class="tenant-modal" role="dialog" aria-modal="true" aria-labelledby="tenant-modal-title"><header><h3 id="tenant-modal-title">${esc(title)}</h3><button type="button" data-close aria-label="Fechar">×</button></header>${body}</section>`;
  document.body.append(node);dialog={node,previous};
  node.querySelector('[data-close]').addEventListener('click',closeDialog);
  node.addEventListener('click',event=>{if(event.target===node||event.target.closest('[data-close]'))closeDialog()});
  node.addEventListener('keydown',event=>{
   if(event.key==='Escape'){event.preventDefault();closeDialog();return}
   if(event.key!=='Tab')return;
   const controls=[...node.querySelectorAll('button:not(:disabled),input:not(:disabled),select:not(:disabled),textarea:not(:disabled),a[href],summary')].filter(el=>!el.closest('[hidden]')&&(!el.closest('details:not([open])')||el.matches('summary')));
   if(!controls.length)return;
   if(event.shiftKey&&document.activeElement===controls[0]){event.preventDefault();controls.at(-1).focus()}
   else if(!event.shiftKey&&document.activeElement===controls.at(-1)){event.preventDefault();controls[0].focus()}
  });
  node.querySelector('input,button')?.focus();return node;
 }
 function openCatalog(toolkit=null){
  if(!active()||!writable()||busy)return;
  const node=modal('Explorar integrações','<div data-catalog-body></div>');
  node.querySelector('.tenant-modal').classList.add('tenant-catalog-modal');
  const catalog=mountIntegrationCatalog(node,{api,url,organizationId,agentId,profileId,getRows:rows,toolkit,
   canWrite:writable,hasAdvanced,onSessionExpired:()=>{closeDialog();onSessionExpired()},
   onConnect:item=>{closeDialog();void change(item.id,'connect',rows().find(row=>row.id===item.id)||item,'add-tool')},
   onViewConnection:row=>{closeDialog();focusControl('authorize-'+row.id)||focusControl('disconnect-'+row.id)||focusControl('refresh')},
   onHelp:typeof onHelp==='function'?item=>{closeDialog();help(item,()=>findControl('add-tool'))}:undefined,
   onAdvanced:(item,kind)=>{closeDialog();openAdvanced(item,kind)},
  });
  dialog.catalog=catalog;dialog.cancel=()=>catalog.destroy();
 }
 function setSteve(steve){
  guide.hidden=!steve||mode!=='tools'||typeof onHelp!=='function';
  if(guide.hidden||!active())return null;
  const nextPortrait=renderAgentPortrait(steve.appearance);
  if(nextPortrait!==portraitMarkup){portraitMarkup=nextPortrait;portrait.innerHTML=nextPortrait;void hydrateAgentPortraits(portrait)}
  return guideButton;
 }
 guideButton.addEventListener('click',()=>{
  if(!guide.hidden&&onHelp(null,{returnFocus:()=>guideButton,focusComposer:true})===false){
   showHelpFallback({title:'integrações',excerpt:'Use o catálogo ou as opções de configuração manual.'});
  }
 });
 function dismissChannelMenu(event){
  const menu=cards.querySelector('.tenant-channel-overflow[open]');
  if(!menu)return;
  if(event.type==='click'&&menu.contains(event.target))return;
  if(event.type==='keydown'){
   if(event.key!=='Escape')return;
   menu.querySelector('summary')?.focus();
  }
  menu.open=false;
 }
 function resumeChannel(){
  if(!doc.hidden&&active()){draw();void refresh(true);}
 }
 if(mode==='channels'){
  doc.addEventListener('click',dismissChannelMenu);
  doc.addEventListener('keydown',dismissChannelMenu);
  doc.addEventListener('visibilitychange',resumeChannel);
 }
 cards.addEventListener('click',clickCard);
 draw();refresh();
 return {refresh,setSteve,helpContext,authorization,canPrepareConfiguration:()=>writable()&&configurationView?.canPrepare()===true,prepareConfiguration:preset=>writable()&&configurationView?.prepare(preset)===true,busy:()=>busy!==null||configurationView?.busy()===true,destroy(){disposed=true;epoch++;doc.removeEventListener('click',dismissChannelMenu);doc.removeEventListener('keydown',dismissChannelMenu);doc.removeEventListener('visibilitychange',resumeChannel);closeDialog();configurationView?.destroy();stop();clearTimeout(tickTimer);keys.clear();snapshot=null;root.replaceChildren()}};
}
