import {escapeHTML as esc} from './ui.js';
import {renderAgentPortrait,hydrateAgentPortraits} from './agent-portrait.js';
import {renderIntegrationBrand} from './integration-brand.js';
import {mountIntegrationConfigurations} from './integration-configurations.js';
import {mountIntegrationCatalog} from './integration-catalog.js';

const labels={not_configured:'Não configurado',disconnected:'Desconectado',connecting:'Aguardando autorização',qr_pending:'Leia o QR code',connected:'Conectado',expired:'Autorização expirada',error:'Estado não confirmado',unsupported:'Indisponível neste perfil'};
const setupMessage='A Doers precisa ativar a autorização de contas para este espaço.';
const reasons={profile_unsupported:'A autorização guiada não está disponível neste perfil.',bridge_unavailable:'O serviço de WhatsApp não respondeu.',qr_expired:'O QR code expirou. Gere um novo para conectar.',authorization_expired:'O link de autorização expirou. Gere um novo para continuar.',connection_failed:'A conexão não foi concluída. Você pode tentar novamente.',stale_status:'A última consulta está desatualizada. Atualize para conferir a conexão.',service_unavailable:'O serviço não respondeu. Atualize para conferir a conexão.',composio_not_configured:setupMessage,revocation_not_supported:'O serviço não confirmou a revogação. Confira o acesso no aplicativo de origem.',pending_command:'A solicitação anterior está sendo conferida. Atualize para acompanhar.'};
const presets={
 notion:['https://api.notion.com/v1','Token da integração Notion'],
 github:['https://api.github.com','Token de acesso do GitHub'],
 hubspot:['https://api.hubapi.com','Token do aplicativo privado HubSpot'],
 slack:['https://slack.com/api','Token do aplicativo Slack'],
 gmail:['https://gmail.googleapis.com/gmail/v1','Token de acesso do Google'],
 googlecalendar:['https://www.googleapis.com/calendar/v3','Token de acesso do Google'],
 googledrive:['https://www.googleapis.com/drive/v3','Token de acesso do Google'],
};
const pending=row=>['connecting','qr_pending'].includes(row.state);
const hasTime=(row,max)=>{const remaining=Date.parse(row.expires_at)-Date.now();return remaining>0&&remaining<=max};
const officialLink=value=>{if(typeof value!=='string'||value.length>2048||/\s/.test(value))return null;try{const u=new URL(value);return u.protocol==='https:'&&u.hostname==='connect.composio.dev'&&(!u.port||u.port==='443')&&!u.username&&!u.password&&/^\/link\/[A-Za-z0-9_-]+$/.test(u.pathname)&&!u.hash?u.href:null}catch{return null}};
const authLink=row=>row.state==='connecting'&&hasTime(row,86400000)?officialLink(row.connect_url):null;
const safeQR=value=>typeof value==='string'&&value.length<=262200&&/^data:image\/png;base64,iVBORw0KGgo[A-Za-z0-9+/=]+$/.test(value)?value:null;
const safeError=e=>e?.status===401?'Sua sessão expirou. Entre novamente.':e?.status===403?'Seu acesso permite apenas consultar as integrações.':e?.status===409?'A solicitação anterior precisa ser conferida. Atualize antes de tentar novamente.':'Não foi possível confirmar a conexão. Atualize ou repita a solicitação.';
const accountVerified=row=>row.state==='connected'&&(row.account==null||row.account?.verified===true&&row.account?.state==='verified');
const proofHints={
 checking:'Conferindo a verificação do destino neste perfil…',
 verified:'Acesso ao destino confirmado. A gravação de teste foi verificada anteriormente neste perfil.',
 reconnect:'Reconecte a conta neste perfil e verifique o destino novamente.',
 rate_limited:'O serviço limitou as consultas. Aguarde antes de atualizar o acesso ao destino.',
 unavailable:'Não foi possível conferir a última verificação neste perfil. Use Atualizar para tentar novamente.',
 changed:'A escolha da equipe mudou. Volte às ferramentas da equipe e abra Integrações novamente.',
};
const proofHint=(proof,authorized)=>proof==='reconnect'&&authorized
 ?'Verifique novamente para confirmar o destino neste perfil.'
 :proof==='verified'&&!authorized?'':proofHints[proof];
const apiKeyOnly=row=>Array.isArray(row.auth_schemes)&&row.auth_schemes.includes('API_KEY')&&
 !(Array.isArray(row.managed_auth_schemes)&&row.managed_auth_schemes.some(scheme=>['OAUTH2','OAUTH1','DCR_OAUTH'].includes(scheme)));

/** url(suffix) must preserve organization + parent UUID + exact profile query. */
export function mountTenantIntegrations(root,{api,url,organizationId,agentId,profileId,readOnly=false,mode='all',preferredToolkits=[],toolChoices=null,onVerifyTool,onToolSnapshot,onSessionExpired=()=>{},onHelp,onContextChange=()=>{}}){
 if(!organizationId||!agentId||!profileId)throw new Error('Integration identity required');
 let disposed=false,epoch=0,timer=null,tickTimer=null,busy=null,snapshot=null,notice='',signature='',dialog=null,helpSelection=null;
 const doc=root.ownerDocument;
 const cards=doc.createElement('div'),advanced=doc.createElement('section'),configurationRoot=doc.createElement('div');
 const proofStatus=doc.createElement('p');
 proofStatus.className='sr-only';proofStatus.setAttribute('role','status');
 const guide=doc.createElement('div');
 guide.className='tenant-integration-steve';guide.hidden=true;
 guide.innerHTML='<span class="tenant-integration-steve-portrait"></span><p>O que você quer integrar?</p><button class="btn btn-primary" type="button" data-integration-steve-open>Conversar com o Steve</button>';
 const guideButton=guide.querySelector('button'),portrait=guide.querySelector('.tenant-integration-steve-portrait');
 let portraitMarkup='';
 advanced.className='tenant-integration-guide';advanced.hidden=true;
 advanced.append(configurationRoot);
 root.replaceChildren(...(mode==='tools'&&!toolChoices?[guide]:[]),advanced,cards,...(toolChoices?[proofStatus]:[]));
 let configurationView=null,configurationAccess='';
 const keys=new Map();
 const active=()=>!disposed&&root.isConnected;
 const writable=()=>!readOnly&&snapshot?.read_only===false;
 const setupRequired=row=>row?.setup_required===true||snapshot?.connection_setup?.state==='required';
 const hasAdvanced=()=>!toolChoices&&snapshot?.configuration_setup?.available===true;
 const stop=()=>{clearTimeout(timer);timer=null};
 const request=async(suffix='',options={})=>{const result=await api(url(suffix),options);if(result?.organization_id!==organizationId||result?.agent_id!==agentId||result?.profile_id!==profileId||!Array.isArray(result.integrations))throw new Error('Integration scope mismatch');return result};
 function expired(row){return pending(row)&&row.expires_at&&Date.parse(row.expires_at)<=Date.now()}
 const priority=new Map(preferredToolkits.map((slug,index)=>[slug,index]));
 const chosen=new Map(toolChoices?.map(item=>[item.provider,item]));
 function rows(){const items=(snapshot?.integrations||[]).filter(row=>mode==='channels'?row.kind==='channel':mode==='tools'?row.kind==='composio':true).map(row=>expired(row)?{...row,state:'expired',reason_code:row.kind==='composio'?'authorization_expired':'qr_expired',qr_data_url:null,connect_url:null,expires_at:null}:row);
  if(toolChoices)return toolChoices.map(item=>items.find(row=>row.id===item.provider)).filter(Boolean);
  if(mode==='tools'&&priority.size)items.sort((a,b)=>(priority.get(a.id)??priority.size)-(priority.get(b.id)??priority.size));
  return items;
 }
 function schedule(){stop();if(!active())return;timer=setTimeout(()=>refresh(true),rows().some(pending)?3000:toolChoices?120000:15000)}
 function helpContext(id){
  const row=rows().find(item=>item.id===id)||(snapshot&&helpSelection?.id===id&&helpSelection);
  if(!row||row.kind!=='composio')return configurationView?.helpContext(id)||null;
  const verified=accountVerified(row),canStart=writable()&&!setupRequired(row)&&row.can_connect===true;
  let step='Conferir o estado no painel.';
  if(!writable())step='Peça a um operador para conduzir a conexão.';
  else if(setupRequired(row))step=setupMessage;
  else if(verified&&row.agent_access?.state==='available')step='Peça ao agente para buscar um e-mail nesta conversa.';
  else if(verified)step='A conta está autorizada. A Doers ainda precisa verificar as operações disponíveis para este agente.';
  else if(authLink(row))step=apiKeyOnly(row)?'Use Continuar autorização e informe a chave na página de autorização.':'Use Continuar autorização. Escolha a conta e revise as permissões quando forem solicitadas.';
  else if(pending(row))step='Aguarde a confirmação do serviço ou use Atualizar.';
  else if(canStart)step=apiKeyOnly(row)?'Gere o link e informe a chave apenas na página de autorização.':'Use Conectar conta para gerar o link de autorização.';
  else if(row.state==='unsupported'||row.reason_code==='profile_unsupported')step='Confira as opções de configuração avançada com o administrador.';
  const name=row.name;
  return {
   title:name,sourceLabel:'Integração',source:{kind:'integration',id:row.id},
   excerpt:[`Serviço: ${name}`,`Estado da conta: ${verified?'Conta autorizada':labels[row.state]||'Disponível no catálogo'}`,row.agent_access?.state==='available'?'Ação disponível: buscar e-mails no Gmail.':'Acesso do agente a este serviço: ainda não verificado por esta conexão.',`Próximo passo: ${step}`].join('\n'),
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
 function card(row,canWrite,openAdvanced){
  const hosted=row.kind==='composio',verified=hosted&&accountVerified(row),setup=hosted&&setupRequired(row);
  const tool=chosen.get(row.id),proof=tool?.verification;
  const destinationVerified=verified&&proof==='verified';
  const verificationHint=proofHint(proof,verified);
  const canVerify=verified&&canWrite&&onVerifyTool&&tool&&!['checking','changed'].includes(proof);
  const verifyLabel=destinationVerified?'Alterar destino':proof==='reconnect'?'Verificar novamente':'Configurar e verificar destino';
  const qr=canWrite&&row.state==='qr_pending'&&hasTime(row,300000)&&safeQR(row.qr_data_url);
  const link=canWrite&&hosted&&!setup&&authLink(row);
  const canConnect=canWrite&&!setup&&!pending(row)&&row.state!=='connected'&&row.can_connect===true;
  const showAdvanced=canWrite&&hosted&&hasAdvanced()&&(setup||!pending(row)&&row.state!=='connected');
  const stateLabel=destinationVerified?'Destino verificado':verified?'Conta autorizada':hosted&&row.state==='connected'?labels.error:setup&&row.state==='not_configured'?'Ativação necessária':labels[row.state]||labels.error;
  let hint=reasons[row.reason_code]||'';
  if(hosted){
   if(setup)hint=setupMessage;
   else if(verificationHint)hint=verificationHint;
   else if(verified&&tool)hint='Escolha um destino do catálogo e verifique o acesso neste perfil.';
   else if(verified&&row.agent_access?.state==='available')hint='Este agente pode buscar e-mails no Gmail.';
   else if(verified)hint='A Doers ainda precisa verificar quais ações o agente pode executar com esta conta.';
   else if(!hint&&canConnect&&!chosen.has(row.id))hint=apiKeyOnly(row)?'Informe a chave na página de autorização do serviço.':'Escolha sua conta e revise as permissões na página de autorização.';
   else if(!hint&&!canConnect&&row.state==='not_configured')hint='A autorização guiada ainda não está disponível.';
  }else if(!hint&&row.state==='connected')hint='Autenticação confirmada pelo WhatsApp.';
  else if(!hint&&row.id==='whatsapp'&&row.state==='disconnected')hint='Use o WhatsApp no celular para vincular este ambiente.';
  if(hosted&&!toolChoices&&priority.has(row.id))hint=('Sugerida para este agente. '+hint).trim();
  const id=esc(row.id),name=esc(row.name);
  const startLabel=busy===row.id+':connect'?(hosted?'Gerando link…':'Conectando…'):row.state==='expired'?(hosted?'Gerar novo link':'Gerar nova autorização'):hosted?(apiKeyOnly(row)?'Gerar link para chave':'Conectar conta'):'Conectar';
  return `<article class="tenant-integration-card" data-integration="${id}">
   <div class="tenant-integration-title"><div class="integration-service-name">${renderIntegrationBrand(row)}<h4>${name}</h4></div><span class="tenant-integration-state" data-state="${verified||!hosted||row.state!=='connected'?esc(row.state):'error'}">${esc(stateLabel)}</span></div>
   ${hint?`<p>${esc(hint)}</p>`:''}
   ${tool&&!verified?`<p>${esc(tool.guidance)}</p>`:''}
   ${qr?`<div class="tenant-integration-qr"><img src="${esc(qr)}" width="240" height="240" alt="QR code para vincular o WhatsApp deste agente"><p>No celular, abra Configurações → Aparelhos conectados → Conectar aparelho.</p><p>Se você está neste celular, abra o painel em outra tela para escanear.</p><p data-countdown="${id}"></p></div>`:''}
   ${link?`<div class="tenant-integration-authorization"><a class="btn btn-primary" href="${esc(link)}" target="_blank" rel="noopener noreferrer" aria-label="Continuar autorização de ${name} em nova aba" data-authorize="${id}" data-focus="authorize-${id}">Continuar autorização</a><p>${apiKeyOnly(row)?'Informe a chave na página de autorização.':'Escolha a conta e revise as permissões na página de autorização.'} Volte para conferir a conexão.</p><p data-countdown="${id}"></p></div>`:''}
   ${row.state==='connecting'&&!link?'<p>Aguardando confirmação do serviço…</p>':''}
   ${row.state==='qr_pending'&&!qr&&!canWrite?'<p>Uma conexão está aguardando autorização de um operador.</p>':''}
   <div class="tenant-integration-actions">
    ${canVerify?`<button type="button" class="btn ${destinationVerified?'btn-secondary':'btn-primary'}" data-verify-tool="${id}" data-focus="verify-${id}">${verifyLabel}</button>`:''}
    ${canConnect?`<button class="btn btn-primary" type="button" data-connect="${id}" data-focus="connect-${id}" ${busy?'disabled':''}>${startLabel}</button>`:''}
    ${canWrite&&!setup&&row.state==='expired'&&!canConnect?`<button class="btn btn-secondary" type="button" data-recheck="${id}" data-focus="recheck-${id}" ${busy?'disabled':''}>Conferir autorização</button>`:''}
    ${canWrite&&row.can_disconnect===true?`<button class="btn btn-secondary" type="button" data-disconnect="${id}" data-focus="disconnect-${id}" ${busy?'disabled':''}>${busy===row.id+':disconnect'?'Desconectando…':pending(row)||hosted&&row.state==='expired'?'Cancelar conexão':'Desconectar'}</button>`:''}
    ${hosted&&canWrite&&typeof onHelp==='function'?`<button class="btn btn-secondary" type="button" data-help="${id}" data-focus="help-${id}">Pedir ajuda ao Steve</button>`:''}
   </div>
   ${showAdvanced?advancedOptions(id,openAdvanced):''}
   <p class="tenant-integration-observed" data-observed="${id}"></p>
  </article>`;
 }
 function advancedOptions(id,open=false){
  return `<details class="tenant-integration-advanced" data-advanced="${id}" ${open?'open':''}><summary data-focus="advanced-${id}">Outras formas de conectar</summary><div class="tenant-integration-actions">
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
  const stamp=JSON.stringify([items.map(({observed_at,account,...row})=>[row,account?.state,account?.verified]),canWrite,busy,notice,!!snapshot,setupRequired(),hasAdvanced(),[...chosen.values()].map(tool=>tool.verification)]);
  if(stamp!==signature){
   signature=stamp;
   if(toolChoices){
    const message=items.map(row=>{
     const hint=proofHint(chosen.get(row.id)?.verification,accountVerified(row));
     return hint?row.name+'. '+hint:'';
    }).filter(Boolean).join(' ');
    if(proofStatus.textContent!==message)proofStatus.textContent=message;
   }
   const focus=cards.contains(document.activeElement)?document.activeElement.dataset.focus:null;
   const openAdvanced=new Set([...cards.querySelectorAll('[data-advanced][open]')].map(detail=>detail.dataset.advanced));
   const missing=snapshot&&toolChoices?toolChoices.filter(item=>!items.some(row=>row.id===item.provider)):[];
   const missingCards=missing.map(item=>`<article class="tenant-integration-card"><h4>${esc(item.label)}</h4>
    <p>${esc(item.guidance)}</p><div class="tenant-integration-actions">${canWrite?
     `<button type="button" class="btn btn-secondary" data-find-tool="${esc(item.provider)}" data-focus="find-${esc(item.provider)}" ${busy?'disabled':''}>Buscar conexão</button>`:
     '<p>Seu acesso permite consultar a escolha.</p>'}</div></article>`).join('');
   const title=toolChoices?'<p id="tenant-integrations-title">Autorize a conta e verifique o destino que sua equipe vai usar.</p>':
    `<div><h3 id="tenant-integrations-title">Integrações deste agente</h3><p>${mode==='channels'?'Vincule o WhatsApp pelo seu celular.':'Conecte uma conta e confira o acesso do agente.'}</p></div>`;
   cards.innerHTML=`<section class="tenant-integrations" aria-labelledby="tenant-integrations-title"><div class="tenant-integrations-heading">${title}${mode!=='channels'&&!toolChoices&&canWrite?'<button class="btn btn-primary" type="button" data-add-tool data-focus="add-tool">+ Adicionar ferramenta</button>':''}<button class="btn btn-secondary" type="button" data-refresh data-focus="refresh" ${busy?'disabled':''}>Atualizar</button></div><p class="tenant-integrations-notice" role="status" aria-live="polite">${esc(notice||(!snapshot?'Consultando integrações…':''))}</p>${readOnly||snapshot?.read_only?'<p>Seu acesso permite consultar. Um operador pode conectar e desconectar serviços.</p>':''}<div class="tenant-integrations-grid">${items.map(row=>card(row,canWrite,openAdvanced.has(row.id))).join('')}${missingCards}</div></section>`;
   if(focus){
    const previousAuthorization=focus.startsWith('authorize-')&&items.find(row=>'authorize-'+row.id===focus);
    if(previousAuthorization&&!authLink(previousAuthorization)){
     const id=previousAuthorization.id;
     if(!accountVerified(previousAuthorization)||!focusControl('verify-'+id))
      focusControl(previousAuthorization.state==='expired'?(previousAuthorization.can_connect?'connect-':'recheck-')+id:previousAuthorization.can_disconnect?'disconnect-'+id:'refresh');
    }else if(!focusControl(focus)){
     if(focus.startsWith('recheck-')&&!focusControl('connect-'+focus.slice('recheck-'.length)))focusControl('refresh');
     if(focus.startsWith('find-')&&!focusControl('connect-'+focus.slice('find-'.length)))focusControl('refresh');
     if(focus.startsWith('verify-')&&!focusControl('connect-'+focus.slice('verify-'.length)))focusControl('refresh');
    }
   }
   onContextChange();
   dialog?.catalog?.refresh();
  }
  for(const row of items){
   const observed=Array.from(root.querySelectorAll('[data-observed]')).find(el=>el.dataset.observed===row.id);
   if(observed)observed.textContent=row.observed_at&&Number.isFinite(Date.parse(row.observed_at))?'Verificado às '+new Intl.DateTimeFormat('pt-BR',{hour:'2-digit',minute:'2-digit',second:'2-digit',timeZone:'America/Sao_Paulo'}).format(new Date(row.observed_at)):'';
   const countdown=Array.from(root.querySelectorAll('[data-countdown]')).find(el=>el.dataset.countdown===row.id);
   if(countdown){const remaining=Math.max(0,Math.ceil((Date.parse(row.expires_at)-Date.now())/1000));countdown.textContent=`Expira em ${Math.floor(remaining/60)}:${String(remaining%60).padStart(2,'0')}.`}
  }
  clearTimeout(tickTimer);tickTimer=null;
  if(items.some(row=>pending(row)&&row.expires_at))tickTimer=setTimeout(()=>{if(active())draw()},1000);
  advanced.hidden=!snapshot||mode==='channels'||!!toolChoices;
  if(mode==='channels'||toolChoices)return;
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
  if(!control||!cards.contains(control))return;
  const {connect,disconnect,addTool,refresh:refreshButton,authorize,recheck,help:helpId,apiConfig,oauthConfig,guideConfig,verifyTool,findTool}=control.dataset;
  if(findTool!==undefined){
   if(chosen.has(findTool))openCatalog(chosen.get(findTool));
   return;
  }
  if(verifyTool!==undefined){
   const row=rows().find(item=>item.id===verifyTool);
   const tool=chosen.get(verifyTool);
   if(writable()&&row&&accountVerified(row)&&tool&&!['checking','changed'].includes(tool.verification)){
    onVerifyTool?.(tool,()=>focusControl('verify-'+verifyTool)||focusControl('connect-'+verifyTool)||focusControl('refresh'));
   }
   return;
  }
  if(authorize!==undefined){
   if(!authorization(authorize)){event.preventDefault();draw();void refresh()}
   return;
  }
  if(refreshButton!==undefined||recheck!==undefined){void refresh();return}
  if(addTool!==undefined){openCatalog();return}
  const id=connect||disconnect||helpId||apiConfig||oauthConfig||guideConfig;
  const row=rows().find(item=>item.id===id);
  if(!row)return;
  if(connect||disconnect){void change(row.id,connect?'connect':'disconnect',row,control.dataset.focus);return}
  const returnFocus=()=>findControl(control.dataset.focus)||findControl('advanced-'+row.id)||findControl('refresh');
  if(helpId){help(row,returnFocus);return}
  if(guideConfig){if(!configurationView?.openGuide(row.name,returnFocus))showHelpFallback(helpContext(row.id));return}
  openAdvanced(row,apiConfig?'api':'oauth2');
 }
 async function refresh(automatic=false){
  if(!active()||busy)return;
  if(automatic&&globalThis.document?.hidden){schedule();return}
  stop();const ticket=++epoch;
  try{
   const result=await request();
   if(!active()||ticket!==epoch)return;
   const authorized=result.integrations.some(row=>row.kind==='composio'&&accountVerified(row)&&snapshot?.integrations.some(previous=>previous.id===row.id&&pending(previous)));
   snapshot=result;notice=authorized?'Conta autorizada. Confira o acesso do agente no cartão.':'';
   for(const row of result.integrations){
    if(row.state==='connected')keys.delete(row.id+':connect');
    if(row.state==='disconnected')keys.delete(row.id+':disconnect');
   }
   draw();
   if(!automatic||authorized||!result.integrations.some(row=>chosen.has(row.id)&&pending(row)))onToolSnapshot?.({automatic});
  }
  catch(e){if(!active()||ticket!==epoch)return;snapshot=null;notice=safeError(e);draw();if(e.status===401){onSessionExpired();return}}
  schedule();
 }
 async function change(id,action,row,origin){
  if(!active()||busy||!writable()||!row)return;
  if(action==='connect'&&(pending(row)||row.state==='connected'||row.kind==='composio'&&setupRequired(row)))return;
  if(row[action==='connect'?'can_connect':'can_disconnect']!==true)return;
  const command=id+':'+action;
  if(!keys.has(command))keys.set(command,crypto.randomUUID());
  const ticket=++epoch;stop();busy=command;notice='';draw();
  let nextFocus=origin;
  try{
   const result=await request('/'+encodeURIComponent(id)+'/'+action,{method:'POST',body:{idempotency_key:keys.get(command)}});
   if(!active()||ticket!==epoch)return;
   snapshot=result;keys.delete(command);
   onToolSnapshot?.({automatic:false});
   const updated=rows().find(item=>item.id===id);
   if(action==='disconnect'){
    notice='Estado atualizado após a solicitação de desconexão.';
    if(updated?.can_disconnect!==true)nextFocus=updated?.can_connect?'connect-'+id:'refresh';
   }else if(authorization(id)){
    notice='Link de autorização pronto.';
    nextFocus='authorize-'+id;
   }else if(updated&&updated.kind==='composio'&&accountVerified(updated)){
    notice='Conta autorizada. Confira o acesso do agente no cartão.';
    nextFocus=updated.can_disconnect?'disconnect-'+id:'refresh';
   }else if(updated&&pending(updated)){
    notice=updated.state==='qr_pending'?'Escaneie o QR code para vincular o WhatsApp.':'Aguardando confirmação do serviço.';
    nextFocus=updated.can_disconnect?'disconnect-'+id:'refresh';
   }
  }catch(e){
   if(!active()||ticket!==epoch)return;
   notice=safeError(e);
   if(e?.status===401||e?.status===403){snapshot=null;if(e.status===401)onSessionExpired();return}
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
    if(document.activeElement===document.body||document.activeElement?.dataset.focus===origin){
     if(!focusControl(nextFocus))focusControl('refresh');
    }
    schedule();
   }
  }
 }
 function closeDialog(){
  if(!dialog)return;const {previous,node,cancel}=dialog;cancel?.();node.remove();dialog=null;
  if(previous?.isConnected)previous.focus();else focusControl('add-tool');
 }
 function modal(title,body){
  closeDialog();const previous=document.activeElement,node=document.createElement('div');
  node.className='tenant-modal-backdrop';node.innerHTML=`<section class="tenant-modal" role="dialog" aria-modal="true" aria-labelledby="tenant-modal-title"><header><h3 id="tenant-modal-title">${esc(title)}</h3><button type="button" data-close aria-label="Fechar">×</button></header>${body}</section>`;
  document.body.append(node);dialog={node,previous};
  node.querySelector('[data-close]').addEventListener('click',closeDialog);
  node.addEventListener('click',event=>{if(event.target===node)closeDialog()});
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
 function openCatalog(tool=null){
  if(!active()||!writable()||busy)return;
  const node=modal(tool?`Conectar ${tool.label}`:'Explorar integrações','<div data-catalog-body></div>');
  node.querySelector('.tenant-modal').classList.add('tenant-catalog-modal');
  const returnControl=tool?'find-'+tool.provider:'add-tool';
  const catalog=mountIntegrationCatalog(node,{api,url,organizationId,agentId,profileId,getRows:rows,selectedToolkit:tool?.provider,
   canWrite:writable,hasAdvanced,onSessionExpired:()=>{closeDialog();onSessionExpired()},
   onConnect:item=>{closeDialog();void change(item.id,'connect',rows().find(row=>row.id===item.id)||item,returnControl)},
   onViewConnection:row=>{closeDialog();focusControl('authorize-'+row.id)||focusControl('disconnect-'+row.id)||focusControl('refresh')},
   onHelp:typeof onHelp==='function'?item=>{closeDialog();help(item,()=>findControl(returnControl))}:undefined,
   onAdvanced:(item,kind)=>{closeDialog();openAdvanced(item,kind)},
  });
  dialog.catalog=catalog;dialog.cancel=()=>catalog.destroy();
 }
 function setSteve(steve){
  guide.hidden=!!toolChoices||!steve||mode!=='tools'||typeof onHelp!=='function';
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
 cards.addEventListener('click',clickCard);
 function resumeAuthorization(){
  if(!doc.hidden&&snapshot?.integrations.some(row=>chosen.has(row.id)&&pending(row)))void refresh(true);
 }
 if(toolChoices)doc.addEventListener('visibilitychange',resumeAuthorization);
 draw();refresh();
 return {refresh,setSteve,helpContext,authorization,drawToolVerification:draw,canPrepareConfiguration:()=>writable()&&configurationView?.canPrepare()===true,prepareConfiguration:preset=>writable()&&configurationView?.prepare(preset)===true,busy:()=>busy!==null||configurationView?.busy()===true,destroy(){disposed=true;epoch++;doc.removeEventListener('visibilitychange',resumeAuthorization);closeDialog();configurationView?.destroy();stop();clearTimeout(tickTimer);keys.clear();snapshot=null;root.replaceChildren()}};
}
