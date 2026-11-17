import {escapeHTML as esc} from './ui.js';
import {renderIntegrationBrand} from './integration-brand.js';
import {mountIntegrationConfigurations} from './integration-configurations.js';

const labels={not_configured:'Não configurado',disconnected:'Desconectado',connecting:'Aguardando autorização',qr_pending:'Leia o QR code',connected:'Conectado',expired:'Autorização expirada',error:'Estado não confirmado',unsupported:'Indisponível neste perfil'};
const reasons={profile_unsupported:'Este canal não está disponível neste perfil.',bridge_unavailable:'O serviço de WhatsApp não respondeu.',qr_expired:'O QR code expirou. Gere um novo para conectar.',authorization_expired:'A autorização expirou. Inicie uma nova conexão.',connection_failed:'A conexão não foi concluída.',stale_status:'A última consulta está desatualizada.',composio_not_configured:'A conexão com este serviço ainda não foi habilitada neste ambiente.',revocation_not_supported:'O serviço não confirmou a revogação. Confira o acesso no aplicativo de origem.',pending_command:'A solicitação anterior está sendo conferida.'};
const pending=row=>['connecting','qr_pending'].includes(row.state);
const officialLink=value=>{try{const u=new URL(value);return u.protocol==='https:'&&u.hostname==='connect.composio.dev'&&(!u.port||u.port==='443')&&!u.username&&!u.password&&/^\/link\/[A-Za-z0-9_-]+$/.test(u.pathname)&&!u.hash?u.href:null}catch{return null}};
const safeQR=value=>typeof value==='string'&&value.length<=262200&&/^data:image\/png;base64,iVBORw0KGgo[A-Za-z0-9+/=]+$/.test(value)?value:null;
const safeError=e=>e?.status===401?'Sua sessão expirou. Entre novamente.':e?.status===403?'Seu acesso permite apenas consultar as integrações.':e?.status===409?'A solicitação anterior precisa ser conferida. Atualize antes de tentar novamente.':'Não foi possível confirmar a conexão. Atualize ou repita a solicitação.';

/** url(suffix) must preserve organization + parent UUID + exact profile query. */
export function mountTenantIntegrations(root,{api,url,organizationId,agentId,profileId,readOnly=false,mode='all',onSessionExpired=()=>{}}){
 if(!organizationId||!agentId||!profileId)throw new Error('Integration identity required');
 let disposed=false,epoch=0,timer=null,tickTimer=null,busy=null,snapshot=null,notice='',signature='',dialog=null,catalogEpoch=0;
 const cards=document.createElement('div'),configurationRoot=document.createElement('div');root.replaceChildren(cards,configurationRoot);
 let configurationView=null,configurationAccess='';
 const fallback=['Trello','Asana','Airtable','Outlook','Linear','ClickUp'].map(name=>({id:name.toLowerCase(),name,kind:'composio',setup_required:true}));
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
   cards.innerHTML=`<section class="tenant-integrations" aria-labelledby="tenant-integrations-title"><div class="tenant-integrations-heading"><div><h3 id="tenant-integrations-title">Integrações deste agente</h3><p>Conecte os serviços que este agente pode usar.</p></div>${mode!=='channels'&&writable?'<button class="btn btn-primary" type="button" data-add-tool data-focus="add-tool">+ Adicionar ferramenta</button>':''}<button class="btn btn-secondary" type="button" data-refresh data-focus="refresh" ${busy?'disabled':''}>Atualizar</button></div><p class="tenant-integrations-notice" role="status" aria-live="polite">${esc(notice||(!snapshot?'Consultando integrações…':''))}</p>${readOnly||snapshot?.read_only?'<p>Seu acesso permite consultar. Um operador pode conectar e desconectar serviços.</p>':''}<div class="tenant-integrations-grid">${items.map(row=>{
    const qr=writable&&row.state==='qr_pending'&&row.expires_at&&safeQR(row.qr_data_url);
    const link=writable&&row.state==='connecting'&&row.expires_at&&officialLink(row.connect_url);
    const canConnect=writable&&(row.can_connect===true||(row.kind==='composio'&&row.state==='not_configured')),canDisconnect=writable&&row.can_disconnect===true;
    const hint=reasons[row.reason_code]||(row.state==='not_configured'?'A conexão ainda não foi habilitada neste ambiente.':row.state==='connected'?'Autenticação confirmada pelo serviço. Nenhuma mensagem de teste foi enviada.':row.id==='whatsapp'&&row.state==='disconnected'?'Use o WhatsApp no celular para vincular este ambiente.':'');
    return `<article class="tenant-integration-card" data-integration="${esc(row.id)}"><div class="tenant-integration-title"><div class="integration-service-name">${renderIntegrationBrand(row)}<h4>${esc(row.name)}</h4></div><span class="tenant-integration-state" data-state="${esc(row.state)}">${esc(labels[row.state]||'Estado não confirmado')}</span></div>${hint?`<p>${esc(hint)}</p>`:''}${qr?`<div class="tenant-integration-qr"><img src="${esc(qr)}" width="240" height="240" alt="QR code para vincular o WhatsApp deste agente"><p>No celular: WhatsApp → Configurações → Aparelhos conectados → Conectar aparelho.</p><p>Se você está neste celular, abra o painel em outra tela para escanear.</p><p data-countdown="${esc(row.id)}"></p></div>`:''}${link?`<a class="btn btn-primary" href="${esc(link)}" target="_blank" rel="noopener noreferrer" data-focus="authorize-${esc(row.id)}">Autorizar ${esc(row.name)}</a><p data-countdown="${esc(row.id)}"></p>`:''}${row.state==='connecting'&&!link?'<p>Aguardando confirmação do serviço…</p>':''}${row.state==='qr_pending'&&!qr&&!writable?'<p>Uma conexão está aguardando autorização de um operador.</p>':''}<div class="tenant-integration-actions">${canConnect&&!pending(row)?`<button class="btn btn-primary" type="button" data-connect="${esc(row.id)}" data-focus="connect-${esc(row.id)}" ${busy?'disabled':''}>${busy===row.id+':connect'?'Conectando…':row.state==='expired'?'Gerar nova autorização':'Conectar'}</button>`:''}${canDisconnect?`<button class="btn btn-secondary" type="button" data-disconnect="${esc(row.id)}" data-focus="disconnect-${esc(row.id)}" ${busy?'disabled':''}>${busy===row.id+':disconnect'?'Desconectando…':pending(row)?'Cancelar conexão':'Desconectar'}</button>`:''}</div><p class="tenant-integration-observed" data-observed="${esc(row.id)}"></p></article>`;
   }).join('')}</div><p class="tenant-integrations-footnote">O estado confirma a conexão ao serviço. As ferramentas e permissões disponíveis para o agente são configuradas separadamente.</p></section>`;
   root.querySelector('[data-refresh]')?.addEventListener('click',()=>refresh());
   root.querySelector('[data-add-tool]')?.addEventListener('click',()=>openCatalog());
   for(const button of root.querySelectorAll('[data-connect]'))button.addEventListener('click',()=>connect(rows().find(row=>row.id===button.dataset.connect)));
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
  if(snapshot&&mode!=='channels'){
   const available=snapshot.configuration_setup?.available===true,runtimeAvailable=snapshot.runtime_setup?.available===true,key=String(available)+':'+String(writable)+':'+String(runtimeAvailable);
   if(key!==configurationAccess){configurationAccess=key;configurationView?.destroy();configurationView=mountIntegrationConfigurations(configurationRoot,{api,url,organizationId,agentId,profileId,readOnly:!writable,available,runtimeAvailable,onSessionExpired})}
  }
 }
 function connect(row){
  if(!row)return;
  if(row.kind!=='composio'||snapshot?.configuration_setup?.available!==true){change(row.id,'connect',row);return}
  const presets={notion:['https://api.notion.com/v1','Token da integração Notion'],github:['https://api.github.com','Token de acesso do GitHub'],hubspot:['https://api.hubapi.com','Token do aplicativo privado HubSpot'],slack:['https://slack.com/api','Token do aplicativo Slack'],gmail:['https://gmail.googleapis.com/gmail/v1','Token de acesso do Google'],googlecalendar:['https://www.googleapis.com/calendar/v3','Token de acesso do Google'],googledrive:['https://www.googleapis.com/drive/v3','Token de acesso do Google']};
  const setup=row.setup_required||snapshot.connection_setup?.state==='required';
  const node=modal('Conectar '+row.name,`<div class="integration-connect-brand">${renderIntegrationBrand(row)}<p>Escolha o método indicado por ${esc(row.name)}.</p></div><div class="integration-connect-methods"><button type="button" class="btn btn-primary" data-guided ${setup?'disabled':''}>Continuar com autorização guiada</button><p>${setup?'A autorização guiada ainda não foi habilitada neste ambiente. Você pode preparar a configuração abaixo.':'O serviço solicitará as permissões e os campos necessários na página de autorização.'}</p><button type="button" class="btn btn-secondary" data-api-config>Configurar por API ou token</button><button type="button" class="btn btn-secondary" data-oauth-config>Configurar aplicativo OAuth próprio</button></div>`);
  node.querySelector('[data-guided]').addEventListener('click',()=>{closeDialog();change(row.id,'connect',row)});
  node.querySelector('[data-api-config]').addEventListener('click',()=>{closeDialog();const preset=presets[row.id];configurationView?.open({kind:'api',name:row.name,auth_type:'bearer',settings:{base_url:preset?.[0]||''},secret_labels:{token:preset?.[1]||'Token de acesso'}})});
  node.querySelector('[data-oauth-config]').addEventListener('click',()=>{closeDialog();configurationView?.open({kind:'oauth2',name:row.name,auth_type:'oauth2'})});
 }
 async function refresh(automatic=false){
  if(!active()||busy)return;
  if(automatic&&globalThis.document?.hidden){schedule();return}
  stop();const ticket=++epoch;
  try{const result=await request();if(!active()||ticket!==epoch)return;snapshot=result;notice='';for(const row of result.integrations){if(row.state==='connected')keys.delete(row.id+':connect');if(row.state==='disconnected')keys.delete(row.id+':disconnect')}draw()}
  catch(e){if(!active()||ticket!==epoch)return;snapshot=null;notice=safeError(e);draw();if(e.status===401){onSessionExpired();return}}
  schedule();
 }
 async function change(id,action,selected=null){
  const row=selected||rows().find(row=>row.id===id);
  if(!active()||busy||readOnly||snapshot?.read_only!==false||!row)return;
  if(action==='connect'&&row.kind==='composio'&&(row.setup_required||snapshot?.connection_setup?.state==='required'||(!row.configured&&!selected))){openSetup();return}
  if(row[action==='connect'?'can_connect':'can_disconnect']!==true)return;
  const command=id+':'+action;
  if(!keys.has(command))keys.set(command,crypto.randomUUID());
  const ticket=++epoch;stop();busy=command;notice='';draw();
  try{const result=await request('/'+encodeURIComponent(id)+'/'+action,{method:'POST',body:{idempotency_key:keys.get(command)}});if(!active()||ticket!==epoch)return;snapshot=result;keys.delete(command);notice=action==='disconnect'?'Estado atualizado após a solicitação de desconexão.':'Acompanhe a autorização abaixo.'}
  catch(e){if(!active()||ticket!==epoch)return;if(e?.code==='integration_setup_required'||e?.code==='integration_not_configured'){openSetup();return}notice=safeError(e);snapshot=snapshot?{...snapshot,integrations:rows().map(row=>({...row,qr_data_url:null,connect_url:null,expires_at:null,state:row.id===id?'error':row.state}))}:null;if(e.status===401)onSessionExpired()}
  finally{if(active()&&ticket===epoch){busy=null;draw();schedule()}}
 }
 function closeDialog(){
  if(!dialog)return;catalogEpoch++;const previous=dialog.previous;dialog.node.remove();dialog=null;
  if(previous?.isConnected)previous.focus();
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
   const controls=[...node.querySelectorAll('button:not(:disabled),input:not(:disabled),a[href]')];
   if(!controls.length)return;
   if(event.shiftKey&&document.activeElement===controls[0]){event.preventDefault();controls.at(-1).focus()}
   else if(!event.shiftKey&&document.activeElement===controls.at(-1)){event.preventDefault();controls[0].focus()}
  });
  node.querySelector('input,button')?.focus();return node;
 }
 function openSetup(){
  const node=modal('Conectar ferramentas','<p>A conexão de ferramentas precisa ser ativada pela Doers para este espaço.</p><p>Peça à equipe responsável pela sua conta para ativar as integrações. Depois, volte aqui e escolha a ferramenta que deseja conectar.</p><button class="btn btn-primary" type="button" data-done>Entendi</button>');
  node.querySelector('[data-done]').addEventListener('click',closeDialog);
 }
 function openCatalog(){
  if(!active()||readOnly||snapshot?.read_only!==false)return;
  const node=modal('Adicionar ferramenta','<label>Buscar ferramenta<input type="search" data-search placeholder="Ex.: Trello" maxlength="100" autocomplete="off"></label><p role="status" data-catalog-status>Buscando ferramentas…</p><div class="tenant-catalog-list" data-results></div><button class="btn btn-secondary" type="button" data-more hidden>Carregar mais</button>');
  const input=node.querySelector('[data-search]'),status=node.querySelector('[data-catalog-status]'),results=node.querySelector('[data-results]'),more=node.querySelector('[data-more]');
  let cursor=null,items=[],delay=null;
  const render=()=>{results.replaceChildren();for(const item of items){
    if(!item||typeof item.id!=='string'||!/^[a-z0-9_-]+$/.test(item.id)||typeof item.name!=='string')continue;
    const line=document.createElement('article');line.className='tenant-catalog-item';const logo=document.createElement('span');logo.innerHTML=renderIntegrationBrand(item);
    const text=document.createElement('div'),name=document.createElement('strong');name.textContent=item.name;text.append(name);
    if(typeof item.description==='string'){const description=document.createElement('p');description.textContent=item.description;text.append(description)}
    const button=document.createElement('button');button.type='button';button.className='btn btn-secondary';button.textContent='Conectar';button.setAttribute('aria-label','Conectar '+item.name);
    button.disabled=snapshot?.configuration_setup?.available!==true&&item.can_connect!==true&&!item.setup_required&&snapshot?.connection_setup?.state!=='required';
    button.addEventListener('click',()=>{if(snapshot?.configuration_setup?.available===true){connect(item);return}if(item.setup_required||snapshot?.connection_setup?.state==='required'||item.can_connect!==true){openSetup();return}closeDialog();change(item.id,'connect',item)});
    line.append(logo,text,button);results.append(line);
   }more.hidden=!cursor;};
  const load=async(append=false)=>{const ticket=++catalogEpoch;status.textContent='Buscando ferramentas…';more.disabled=true;
   try{const params=new URLSearchParams();if(input.value.trim())params.set('query',input.value.trim());if(append&&cursor)params.set('cursor',cursor);
    const result=await api(url('/catalog'+(params.size?'?'+params:'')));
    if(!active()||dialog?.node!==node||ticket!==catalogEpoch)return;
    if(result?.organization_id!==organizationId||result?.agent_id!==agentId||result?.profile_id!==profileId||!Array.isArray(result.items))throw new Error('scope');
    if(result.connection_setup?.state==='required'){items=fallback.filter(item=>item.name.toLowerCase().includes(input.value.trim().toLowerCase()));cursor=null;status.textContent='Ativação necessária. Estas são sugestões de ferramentas.'}
    else {items=append?[...items,...result.items]:result.items;cursor=typeof result.next_cursor==='string'?result.next_cursor:null;status.textContent=items.length?'Escolha uma ferramenta.':'Nenhuma ferramenta encontrada.'}
   }catch(e){if(!active()||dialog?.node!==node||ticket!==catalogEpoch)return;if(e?.status===401){closeDialog();onSessionExpired();return}items=[];cursor=null;status.textContent='Não foi possível consultar as ferramentas. Tente novamente.'}
   finally{if(dialog?.node===node&&ticket===catalogEpoch){more.disabled=false;render()}}
  };
  input.addEventListener('input',()=>{clearTimeout(delay);cursor=null;delay=setTimeout(()=>load(),250)});
  more.addEventListener('click',()=>load(true));input.focus();load();
 }
 draw();refresh();
 return {refresh,busy:()=>busy!==null||configurationView?.busy()===true,destroy(){disposed=true;epoch++;closeDialog();configurationView?.destroy();stop();clearTimeout(tickTimer);keys.clear();snapshot=null;root.replaceChildren()}};
}
