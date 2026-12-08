import {escapeHTML as esc,icon} from './ui.js';
import {mountOffice} from './office-live.js';
import {mountOfficeResourcePopup} from './office-resource-popup.js';
import {mountShellPicker} from './shell-picker.js';
import {mountProvider} from './provider-ui.js';
import {mountAgentEditor} from './agent-editor.js';
import {agentIdentity,agentResourceURL,agentIntegrationURL,flattenAgentCatalog,primaryProfileId} from './agent-context.js';
import {renderAgentPortrait,hydrateAgentPortraits} from './agent-portrait.js';
import {openReviewEntry} from './shared-review-entry.js';
import {mountWork} from './work-ui.js';
import {mountSharedChannel,mountSharedCommunications} from './shared-communications.js';
import {mountContextChat} from './context-chat.js';
import {mountPanelAssistant} from './panel-assistant.js';
import {createPanelActionRunner} from './panel-assistant-actions.js';
import {mountTenantIntegrations} from './tenant-integrations.js';
import {mountSupabaseMcp} from './supabase-mcp.js';
import {mountWhatsAppAccess} from './whatsapp-access.js';
import {mountOrganizationSettings} from './organization-settings.js';
import {mountOrganizationIntegrations} from './organization-integrations.js';
import {assistantConsentRoute,mountAssistantConsent} from './assistant-consent.js';
import {createLoginAccounts,mountLoginAccounts} from './login-accounts.js';
const content=document.querySelector('#page-content');
const status=document.querySelector('#agent-status');
const count=document.querySelector('#nav-count');
const refresh=document.querySelector('#refresh');
const sidebar=document.querySelector('#sidebar');
const workspacePicker=document.querySelector('#workspace-picker');
const agentPicker=document.querySelector('#agent-picker');
const accountPicker=document.querySelector('#account-picker');
const accountToggle=document.querySelector('#account-toggle');
const accountMenu=document.querySelector('#account-menu');
const accountAppearanceToggle=document.querySelector('#account-appearance-toggle');
const accountAppearanceOptions=document.querySelector('#account-appearance-options');
const areaNames={overview:'Visão geral',routines:'Rotinas',processes:'Skills',memory:'Memória',connections:'Conexões',office:'Escritório',conversations:'Conversas','needs-me':'Precisa de mim',work:'Espaço de trabalho',intelligence:'IA e modelo',team:'Agentes',integrations:'Integrações',organization:'Configurações','assistant-consent':'Autorizar assistente'};
let data=null,error=null,loading=false,requestId=0,query='',filter='all';
let processQuery='',processCategory='all',selectedProcess='',routineActions=new Map(),openRoutines=new Set(),memoryActions=new Map();
let providerView=null;
let integrationsView=null,supabaseMcpView=null,whatsappAccessView=null,integrationsKey='',initialTool=null;
let organizationSettingsView=null,organizationSettingsKey='',assistantConsentView=null,assistantConsentKey='';
let agentEditor=null,agentEditorKey='',agentEditorEpoch=0,agentEditorSelected=null;
const officeResources=new Map();let officeResource='',officeResourceEpoch=0,workTransfer=null;
const isCommunications=area=>area==='conversations'||area==='needs-me';
let channelAccess={scope:'',enabled:false},communications=null,reviewEntryController=null;
let workView=null,workKey='',workEpoch=0,workDraft=null,workOpenId=null,workSummary=null;
let contextChat=null,contextChatKey='',requestedOfficeConversation=null,profileCache=null;
const contextHost=document.createElement('div');contextHost.id='context-chat-root';document.body.append(contextHost);
let panelAssistant=null,panelAssistantKey='',panelMutationBusy=false,panelItemContext=null,lastAssistantEditorId='';
const panelAssistantHost=document.createElement('div');panelAssistantHost.id='panel-assistant-root';panelAssistantHost.hidden=true;document.body.append(panelAssistantHost);
let officeView=null,officeKey='',officeData=null,officeError='',officeBusy=false,officeTimer=null,officeAbort=null,officeEpoch=0;
const officeMediaTransfers=new Set();
let catalogParents=[],catalogProfiles={},catalogPrimaryProfiles={};
let config=null,auth=null,user=null,organizations=[],agents=[],organizationId='',agentId='steve',contextId=0;
let loginMessage='',loginEmail='',bootError='',sessionReady=false,authVersion=0,loginAccounts=null;
let authScreen='login',authBusy=false,signingOut=false,recovery=null;
let resetEmail='',resetMessage='',resetSent=false,resetCooldownUntil=0,resetCooldownTimer=null;
const isSaas=()=>config?.mode==='supabase';
const fmt=value=>{if(!value)return 'Não informado';const d=new Date(value);return Number.isNaN(d.getTime())?'Não informado':new Intl.DateTimeFormat('pt-BR',{dateStyle:'short',timeStyle:'short',timeZone:data?.routines?.timezone||'America/Sao_Paulo'}).format(d)};
const organizationTab=()=>location.hash==='#organization/integrations'?'integrations':'general';
const workspaceLocation=()=>/^#work\/pages(?:\/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}))?$/.exec(location.hash);
const reviewLocation=()=>/^#conversations\/review\/([0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})$/.exec(location.hash)?.[1];
const savedReviews=()=>location.hash==='#conversations/saved';
const page=()=>assistantConsentRoute(location.href)?'assistant-consent':
 location.hash==='#organization/integrations'?'organization':workspaceLocation()?'work':(reviewLocation()||savedReviews())?'conversations':location.hash.slice(1)||'overview';
function writeWorkspaceLocation(open,id){
 const hash=open?'#work/pages'+(id?'/'+id:''):'#work';
 if(location.hash!==hash)history.pushState(null,'',hash);
}
const overdue=r=>r.enabled&&['scheduled','active','enabled'].includes(r.state)&&r.next_run_at&&Date.parse(r.next_run_at)<Date.parse(data?.routines.observed_at)-120000;
const stateLabel=r=>({paused:'Pausada',completed:'Concluída',cancelled:'Cancelada',error:'Erro no agendamento',inconsistent:'Estado inconsistente',scheduled:r.enabled?'Ativa':'Pausada',enabled:'Ativa',active:'Ativa'}[r.state]||'Estado não confirmado');
const routineBadge=r=>{const label=stateLabel(r),tone=label==='Ativa'?'green':['Estado inconsistente','Erro no agendamento','Estado não confirmado'].includes(label)?'amber':'gray';return `<span class="badge badge-${tone}">${esc(label)}</span>${r.needs_attention||overdue(r)?' <span class="badge badge-amber">Atenção</span>':''}`};
const profileMatches=(snapshot,expected)=>!!snapshot&&(!snapshot.profile_id?expected==='default':snapshot.profile_id===expected);
const destinationLabel=value=>({none:'Sem destino',local:'Local',origin:'Canal de origem',configured:'Destino configurado',telegram:'Telegram',discord:'Discord',slack:'Slack',whatsapp:'WhatsApp',email:'E-mail',webhook:'Webhook',unknown:'Não informado'}[value]||'Não informado');
const detail=(label,value)=>`<div class="live-detail"><dt>${label}</dt><dd>${esc(value??'Não informado')}</dd></div>`;
const historyCoverage=(history,key='coverage')=>history&&history[key]==='available'?'available':'unavailable';
const historyBadgeTone=status=>['completed','ok','delivered','resolved'].includes(status)?'green':['failed','error','missed','cancelled','unknown','detected','alerted'].includes(status)?'amber':'gray';
const historyBadge=(status,label)=>`<span class="badge badge-${historyBadgeTone(status)}">${esc(label||'Status não informado')}</span>`;
const incidentFailureLabel=value=>({rate_limit:'Limite de uso',timeout:'Tempo esgotado',auth:'Autenticação',delivery:'Entrega',config:'Configuração',script:'Script',agent:'Agente',unknown:'Tipo não informado'}[value]||'Tipo não informado');
const executionResult=execution=>{const delivery=execution?.delivery_status;const label=({delivered:'Envio registrado pelo Hermes',failed:'Falha ou resultado de envio incerto',unknown:'Resultado de envio desconhecido'}[delivery]||execution?.delivery_label||'Entrega não informada');return `${historyBadge(execution?.status,execution?.status_label)}<span>${historyBadge(delivery==='delivered'?'recorded':delivery,label)}</span>`};
function routineHistory(routine){
 const history=routine?.history&&typeof routine.history==='object'?routine.history:{};
 const executions=Array.isArray(history.executions)?history.executions:[];
 const incidents=Array.isArray(history.incidents)?history.incidents:(Array.isArray(routine?.incidents)?routine.incidents:[]);
 const incidentSource=Object.hasOwn(history,'incidents_coverage')?history:routine;
 const executionsAvailable=historyCoverage(history)==='available',incidentsAvailable=historyCoverage(incidentSource,'incidents_coverage')==='available';
 const executionBody=executionsAvailable?(executions.length?`<ol class="live-history-list">${executions.map(execution=>`<li><div class="live-history-result">${executionResult(execution)}</div><dl>${detail('Início',fmt(execution.started_at))}${execution.claimed_at?detail('Assumida',fmt(execution.claimed_at)):''}${detail('Fim',fmt(execution.finished_at))}</dl></li>`).join('')}</ol>`:'<p class="live-history-empty">Nenhuma execução registrada nesta consulta.</p>'):'<p class="live-history-unavailable" role="status">Histórico de execuções indisponível nesta consulta. Isso não significa que a rotina nunca executou.</p>';
 const incidentBody=incidentsAvailable?(incidents.length?`<ol class="live-history-list live-incident-list">${incidents.map(incident=>`<li><div class="live-history-result">${historyBadge(incident.state,incident.state_label)}<span>${esc(incidentFailureLabel(incident.failure_type))}</span></div><dl>${detail('Primeiro sinal',fmt(incident.first_seen_at))}${detail('Último sinal',fmt(incident.last_seen_at))}</dl></li>`).join('')}</ol>`:'<p class="live-history-empty">Nenhum incidente registrado nesta consulta.</p>'):'<p class="live-history-unavailable" role="status">Histórico de incidentes indisponível nesta consulta.</p>';
 const timezone=data?.routines?.timezone||'America/Sao_Paulo';
 const incidentsTruncated=history.incidents_truncated??routine?.incidents_truncated;
 return `<section class="live-routine-history" aria-label="Histórico e incidentes"><div><h4>Histórico de execuções</h4>${executionBody}${history.truncated&&executionsAvailable?'<p class="live-history-truncated">Exibindo somente a parte mais recente do histórico.</p>':''}</div><div><h4>Incidentes</h4>${incidentBody}${incidentsTruncated&&incidentsAvailable?'<p class="live-history-truncated">A lista de incidentes pode estar incompleta.</p>':''}</div><p class="live-history-timezone">Horários exibidos em ${esc(timezone)}. O registro de envio do Hermes não confirma recebimento ou leitura no destino.</p></section>`;
}
const heading=(title,sub)=>`<div class="page-title-row"><div><h2>${esc(title)}</h2><p>${esc(sub)}</p></div></div>`;
function clearData({keepEditor=false,keepOrganization=false}={}){if(!keepEditor)disposeAgentEditor();disposeIntegrations();disposeSupabaseMcp();if(!keepOrganization){disposeOrganizationSettings();disposeAssistantConsent();initialTool=null;}channelAccess={scope:'',enabled:false};disposeCommunications();disposeWork();disposeContext();workDraft=null;workOpenId=null;workSummary=null;profileCache=null;requestedOfficeConversation=null;disposeProvider();disposeOffice();requestId++;routineActions=new Map();memoryActions=new Map();openRoutines=new Set();processQuery='';processCategory='all';selectedProcess='';refresh.disabled=false;data=null;error=null;count.textContent='—';status.textContent='Status desconhecido';document.querySelector('#access-label').textContent='Dados reais'}
function shell(){
 const agent=agents.find(a=>a.id===agentId), org=organizations.find(o=>o.id===organizationId);
 const name=isSaas()?(agent?.name||'Seus agentes'):'Steve';
 document.querySelector('#agent-name').textContent=name;
 const portrait=document.querySelector('#agent-initial');if(agent?.appearance){portrait.innerHTML=renderAgentPortrait(agent.appearance);portrait.classList.add('has-character');}else{portrait.textContent=agent?.name?.slice(0,1)||(isSaas()?'D':'S');portrait.classList.remove('has-character');}
 void hydrateAgentPortraits(portrait);
 document.querySelector('#breadcrumb-agent').textContent=name;
 document.querySelector('#agent-description').textContent=isSaas()?(agent?.role||'Seu agente de IA.'):'Consulta do perfil local.';
 document.querySelector('#agent-meta').textContent=isSaas()?(org?.name||'Acesso protegido'):'Doers · Hermes local · perfil default';
 document.querySelector('#source-label').textContent=isSaas()?'Fonte: Hermes · acesso autorizado por empresa':'Fonte: Hermes local · perfil default · somente leitura';
 document.title=name+' · Doers';
 document.body.classList.toggle('platform-ready',!!user||config?.mode==='local');
 document.querySelector('#talk-agent').hidden=!user||!isSaas()||authScreen==='update';
 closeAccount();
 mountShellPicker(workspacePicker,{kind:'workspace',items:user&&isSaas()?organizations.map(o=>({...o,description:'Seu espaço de trabalho'})):[],value:organizationId,label:'Escolher empresa',placeholder:'Seu espaço de trabalho',empty:'Nenhuma empresa encontrada.',canOpen:()=>!hasPendingActions(),onSelect:selectOrganization,onManage:org?()=>{closeMobileNavigation();setOfficeNavigation(false);location.hash='organization'}:undefined});
 syncChannelAccess();
 agentPicker.hidden=!isSaas();
 mountShellPicker(agentPicker,{kind:'agent',items:user&&isSaas()?agents.map(a=>({...a,description:a.role||'Agente da sua empresa'})):[],value:agentId,label:'Escolher agente',placeholder:'Seus agentes',empty:'Nenhum agente encontrado.',canOpen:()=>!hasPendingActions(),onSelect:selectAgent});
 document.querySelector('#local-agent').hidden=isSaas();
 document.querySelector('#agent-total').textContent=isSaas()?(agents.length>1?String(agents.length):''):'';
 accountPicker.hidden=!user;
 const accountName=String(user?.user_metadata?.full_name||user?.user_metadata?.name||user?.email?.split('@')[0]||'Sua conta').slice(0,100);
 const accountRole={owner:'Responsável',operator:'Operador',viewer:'Somente leitura'}[org?.role]||'Conta conectada';
 document.querySelector('#account-name').textContent=accountName;
 document.querySelector('#account-initial').textContent=accountName.split(/\s+/).map(word=>word[0]).slice(0,2).join('').toLocaleUpperCase('pt-BR');
 document.querySelector('#account-role').textContent=accountRole;
 document.querySelector('#account-menu-role').textContent=accountRole;
 document.querySelector('#account-email').textContent=user?.email||'';
 const organizationLink=document.querySelector('#organization-settings-link');if(organizationLink)organizationLink.hidden=!isSaas()||!org;
 accountToggle.title=accountName+' · '+accountRole;
 document.querySelector('.agent-nav').hidden=isSaas()&&(!user||!agentId);
 updateShellNavigation();
 refresh.hidden=isSaas()&&(!user||authScreen==='update');
 authPresentation();
 syncPanelAssistant();
}
function authPresentation(){
 const active=config?.mode!=='local'&&(!user||authScreen==='update');
 document.body.classList.toggle('auth-screen',active);
 if(active)document.title=(authScreen==='request'?'Recuperar senha':authScreen==='update'?(recovery?.kind==='invite'?'Ativar sua conta':'Definir senha'):'Entrar')+' · Doers';
}
function updateShellNavigation(){
 const current=page();document.body.dataset.area=current;
 const global=['office','conversations','needs-me','team','work','organization','assistant-consent'].includes(current);
 const settingsTab=document.querySelector('#breadcrumb-settings-tab'),settingsSeparator=document.querySelector('#breadcrumb-settings-separator');
 const settingsIntegration=current==='organization'&&organizationTab()==='integrations';
 settingsTab.hidden=settingsSeparator.hidden=!settingsIntegration;
 const selected=agents.find(a=>a.id===agentId),org=organizations.find(o=>o.id===organizationId);
 document.querySelector('#breadcrumb-agent').textContent=current==='intelligence'?'Agentes':global?(org?.name||'Seu escritório'):(selected?.name||'Steve');
 document.querySelector('#breadcrumb-area').textContent=current==='intelligence'?`${selected?.name||'Agente'} · IA e modelo`:
  current==='connections'&&isSaas()?'Canais':areaNames[current]||'Seu espaço';
 document.querySelectorAll('[data-page]').forEach(link=>{const active=link.dataset.page===current||(link.dataset.page==='team'&&current==='intelligence');link.classList.toggle('active',active);if(active)link.setAttribute('aria-current','page');else link.removeAttribute('aria-current')});
}
function setAccountAppearanceOpen(open){
 accountAppearanceToggle.setAttribute('aria-expanded',String(open));
 accountAppearanceOptions.hidden=!open;
}
function closeAccount(restore=false){
 if(accountMenu.hidden)return;
 if(restore)accountToggle.focus({preventScroll:true});
 setAccountAppearanceOpen(false);
 accountMenu.hidden=true;
 accountToggle.setAttribute('aria-expanded','false');
}
async function selectAgent(id){
 if(authScreen==='update'||hasPendingActions()||id===agentId||!agents.some(a=>a.id===id))return;
 closeMobileNavigation();contextId++;agentId=id;query='';filter='all';clearData({keepOrganization:page()==='organization'});shell();agentPicker.querySelector('button')?.focus({preventScroll:true});await load();
}
async function api(url,{signal,method='GET',body,isCurrent,expectedActor,image=false,authorization,onAuthorization,keepalive=false,asBlob=false}={}){
 if(isCurrent&&!isCurrent())throw new DOMException('O espaço mudou.','AbortError');
 signal=signal||AbortSignal.timeout(15000);
 const headers={'X-Doers-Client':'panel'};
 if(authorization)headers.Authorization=authorization;
 else if(isSaas()&&url!=='/api/config'){const result=await auth.auth.getSession();if(result.error||!result.data.session){const e=new Error('Sua sessão expirou. Entre novamente.');e.status=401;throw e}if(expectedActor&&result.data.session.user?.id!==expectedActor)throw new DOMException('A conta mudou.','AbortError');headers.Authorization='Bearer '+result.data.session.access_token}
 if(isCurrent&&!isCurrent())throw new DOMException('O espaço mudou.','AbortError');
 if(body!==undefined)headers['Content-Type']='application/json';
 onAuthorization?.(headers.Authorization);
 const response=await fetch(url,{headers,method,body:body===undefined?undefined:JSON.stringify(body),cache:'no-store',signal,keepalive});
 if(!response.ok){let message='Não foi possível consultar os dados.',code='';try{const body=await response.json();if(typeof body?.detail?.message==='string')message=body.detail.message;code=body?.detail?.code||''}catch{}const e=new Error(message);e.status=response.status;e.code=code;throw e}
 if(asBlob){
  const limit=20*1024*1024;
  if(Number(response.headers.get('Content-Length'))>limit)throw new Error('O arquivo excede 20 MB.');
  const blob=await response.blob();
  if(blob.size>limit)throw new Error('O arquivo excede 20 MB.');
  return blob;
 }
 return image?response.blob():response.json();
}
const get=(url,signal)=>api(url,{signal});
const agentURL=(resource,id=agentId,org=organizationId)=>agentResourceURL(resource,id,org,agents,isSaas());
function failure(e){return e.name==='AbortError'?'A consulta demorou demais. Tente atualizar.':e instanceof TypeError?'A conexão está indisponível. Verifique se o serviço está em execução e tente novamente.':e.message||'Não foi possível consultar os dados.'}
async function loseSession(){await leaveAuthFlow('login','Sua sessão expirou. Entre novamente.')}
async function logout(){await leaveAuthFlow('login')}
async function selectOrganization(id){
 if(authScreen==='update'||hasPendingActions()||!organizations.some(o=>o.id===id))return;
 const ticket=++contextId;organizationId=id;agentId='';agents=[];catalogParents=[];catalogProfiles={};catalogPrimaryProfiles={};query='';filter='all';clearData();loading=true;shell();render();
 try{const result=await get('/api/agents?organization_id='+encodeURIComponent(id));if(ticket!==contextId)return;catalogParents=result.agents||[];await loadAgentCatalog(ticket);if(ticket!==contextId)return;agentId=agents[0]?.id||'';loading=false;shell();if(agentId)await load();else render()}
 catch(e){if(ticket!==contextId)return;if(e.status===401){await loseSession();return}loading=false;error=failure(e);shell();render()}
}
async function loadContext(){
 if(authScreen==='update')return;
 const ticket=++contextId;clearData();loading=true;organizations=[];agents=[];organizationId='';agentId='';shell();render();
 try{const session=await get('/api/session');if(ticket!==contextId)return;user=session.user;const result=await get('/api/organizations');if(ticket!==contextId)return;organizations=result.organizations||[];loading=false;if(organizations.length)await selectOrganization(organizations[0].id);else{shell();render()}}
 catch(e){if(ticket!==contextId)return;if(e.status===401){await loseSession();return}loading=false;error=failure(e);shell();render()}
}
async function load(){
 if(hasPendingActions())return;
 if(authScreen==='update')return;
 if(isSaas()&&!user)return;
 if(isSaas()&&!organizationId){await loadContext();return}
 if(page()==='assistant-consent'){render();return}
 if(isSaas()&&!agentId){await selectOrganization(organizationId);return}
 if((isCommunications(page())||['office','work','team','integrations','connections','organization'].includes(page()))&&isSaas()){loading=false;refresh.disabled=false;render();return}
 const id=++requestId,context=contextId;loading=true;data=null;error=null;routineActions=new Map();memoryActions=new Map();status.textContent='Status desconhecido';count.textContent='—';refresh.disabled=true;render();
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),15000);
 try{
  let agent,routines,observed;
  const base=agentURL('routines');
  const results=await Promise.allSettled([get(base,controller.signal),get(agentURL('processes'),controller.signal),get(agentURL('runtime'),controller.signal),get(agentURL('memory'),controller.signal),...(isSaas()?[]:[get('/api/agents',controller.signal)])]);
  if(id!==requestId||context!==contextId)return;
  const expectedProfile=agentIdentity(agentId,agents).profileId;
  if(results.some(r=>r.status==='fulfilled'&&((r.value?.profile_id&&r.value.profile_id!==expectedProfile)||(expectedProfile!=='default'&&r.value?.profile_id!==expectedProfile))))throw new Error('O serviço não confirmou os dados deste agente. Atualize para tentar novamente.');
  const unauthorized=results.find(r=>r.status==='rejected'&&r.reason.status===401);if(unauthorized)throw unauthorized.reason;
  if(results[0].status==='rejected'&&!['connections','intelligence','processes','memory'].includes(page()))throw results[0].reason;
  routines=results[0].status==='fulfilled'?results[0].value:null;
  if(isSaas()){agent=agents.find(a=>a.id===agentId);observed=routines?.observed_at}
  else{if(results[4].status==='rejected')throw results[4].reason;agent=results[4].value.agents?.find(a=>a.id==='steve');observed=results[4].value.observed_at}
  if(!agent)throw new Error('Resposta do serviço incompleta.');
  if(!Array.isArray(routines?.routines)){if(!['connections','intelligence','processes','memory'].includes(page()))throw new Error('Resposta do serviço incompleta.');routines=null}
  data={agent,routines,observed,processes:results[1].status==='fulfilled'?results[1].value:null,processesError:results[1].status==='rejected'?failure(results[1].reason):'',runtime:results[2].status==='fulfilled'?results[2].value:null,runtimeError:results[2].status==='rejected'?failure(results[2].reason):'',memory:results[3].status==='fulfilled'?results[3].value:null,memoryError:results[3].status==='rejected'?failure(results[3].reason):''};
  if(routines)updateRoutineSnapshot(routines);
  document.querySelector('#access-label').textContent=isSaas()?({viewer:'Dados reais · consulta',operator:'Dados reais · operador',owner:'Dados reais · responsável'}[data.runtime?.role]||'Dados reais'):'Consulta local';
  status.textContent=data.runtime?.scheduler?.status==='observed'||agent.runtime_status==='observed'?'Sinal do agendador':'Estado consultado';

 }catch(e){if(id!==requestId||context!==contextId)return;if(e.status===401){await loseSession();return}error=failure(e)}
 finally{clearTimeout(timer);if(id===requestId){loading=false;refresh.disabled=false;render()}}
}
const recoveryKey=()=>`doers-password-recovery:${config?.auth?.url||''}`;
function rememberRecovery(id,fresh=false,kind=recovery?.kind||'recovery'){try{const previous=storedRecovery();sessionStorage.setItem(recoveryKey(),JSON.stringify({user_id:id,kind,started_at:!fresh&&previous?.user_id===id&&previous.kind===kind&&!previous.expired?previous.started_at:Date.now()}))}catch{}}
function storedRecovery(){try{const raw=sessionStorage.getItem(recoveryKey());if(!raw)return null;const value=JSON.parse(raw),age=Date.now()-value?.started_at;return value&&typeof value.user_id==='string'?{...value,kind:value.kind==='invite'?'invite':'recovery',expired:!Number.isFinite(age)||age<0||age>=3600000}:{expired:true}}catch{return {expired:true}}}
function forgetRecovery(){try{sessionStorage.removeItem(recoveryKey())}catch{}}
function resetContext(){catalogParents=[];catalogProfiles={};catalogPrimaryProfiles={};contextId++;clearData();user=null;organizations=[];agents=[];organizationId='';agentId='';loading=false}
function callbackInfo(){
 const url=new URL(location.href),fragment=new URLSearchParams(url.hash.slice(1));
 const has=key=>url.searchParams.has(key)||fragment.has(key),type=fragment.get('type')||url.searchParams.get('type');
 return {recovery:type==='recovery',invite:type==='invite',
  error:has('error')||has('error_code')||has('error_description'),
  hasSession:has('access_token')||has('code'),
  present:['access_token','refresh_token','code','error','error_code','error_description','type'].some(has)};
}
function cleanCallbackURL(){
 const url=new URL(location.href),keys=['access_token','refresh_token','provider_token','provider_refresh_token','expires_in','expires_at','token_type','type','code','error','error_code','error_description'];
 const fragment=new URLSearchParams(url.hash.slice(1));
 if(keys.some(key=>fragment.has(key)))url.hash='';
 keys.forEach(key=>url.searchParams.delete(key));
 history.replaceState(history.state,'',url.pathname+url.search+url.hash);
}
async function leaveAuthFlow(target='login',message=''){
 const ticket=++authVersion;signingOut=true;authBusy=true;resetContext();forgetRecovery();recovery=null;
 authScreen=target;loginMessage=target==='login'?message:'';resetMessage=target==='request'?message:'';resetSent=false;
 shell();render();
 try{await auth.auth.signOut({scope:'local'})}catch{}finally{
  if(ticket===authVersion){signingOut=false;authBusy=false;shell();render()}
 }
}
function expiredFlowMessage(kind){return kind==='invite'?'Convite expirado ou inválido. Peça um novo convite à Doers.':kind==='recovery'?'Este link de recuperação expirou ou não é válido. Peça um novo link para continuar.':'Este link expirou ou não é válido. Se era um convite, peça um novo convite à Doers. Para uma conta existente, use “Esqueci minha senha”.'}
function leaveInvalidFlow(kind){return leaveAuthFlow(kind==='recovery'?'request':'login',expiredFlowMessage(kind))}
async function beginRecovery(expectedId,kind='recovery'){
 if(authScreen==='update'&&recovery?.userId===expectedId&&recovery.kind===kind&&['verifying','ready'].includes(recovery.phase))return;
 const ticket=++authVersion;resetContext();authScreen='update';authBusy=false;
 recovery={phase:'verifying',kind,userId:expectedId||null,message:'Validando seu link com segurança…'};
 if(expectedId)rememberRecovery(expectedId,false,kind);
 shell();render();
 if(!expectedId){await leaveInvalidFlow(kind);return}
 await verifyRecovery(ticket);
}
async function verifyRecovery(ticket=authVersion){
 if(!recovery||authScreen!=='update')return;
 recovery.phase='verifying';recovery.message='Validando seu link com segurança…';render();
 try{
  const verified=await get('/api/session');
  if(ticket!==authVersion||authScreen!=='update')return;
  if(!verified.user?.id||verified.user.id!==recovery.userId){const e=new Error();e.status=401;throw e}
  recovery.phase='ready';recovery.message='';recovery.email=typeof verified.user.email==='string'?verified.user.email:'';rememberRecovery(verified.user.id);render();
 }catch(e){
  if(ticket!==authVersion||authScreen!=='update')return;
  const invalid=e.status===401||e.status===403;
  recovery.phase=invalid?'invalid':'unavailable';
  recovery.message=invalid?expiredFlowMessage(recovery.kind):'Não foi possível validar o link agora. Verifique sua conexão e tente novamente.';
  if(invalid){await leaveInvalidFlow(recovery.kind);return}render();
 }
}
function authCard(title,description,body,foot=''){
 return `<div class="auth-entry"><div class="auth-brand brand"><span class="brand-wordmark"><img src="assets/doers-wordmark.png" alt="Doers"></span></div><section class="auth-card card" aria-labelledby="auth-title"><h1 class="auth-title" id="auth-title">${esc(title)}</h1><p class="auth-description">${esc(description)}</p>${body}${foot?`<small class="auth-footnote">${esc(foot)}</small>`:''}</section></div>`;
}
function renderLogin(){
 content.innerHTML=authCard('Entre na sua conta',content.ownerDocument.location?.hash.startsWith('#assistant-consent')?'Entre para escolher o acesso solicitado pelo seu assistente.':'Acesse seu escritório de agentes.',`<form id="login-form"><label for="login-email">E-mail</label><input id="login-email" name="email" type="email" autocomplete="username" placeholder="voce@empresa.com" value="${esc(loginEmail)}" required><div class="auth-password-label"><label for="login-password">Senha</label><button type="button" class="auth-link" id="forgot-password">Esqueci minha senha</button></div><div class="auth-password-field"><input id="login-password" name="password" type="password" autocomplete="current-password" placeholder="Sua senha" required><button type="button" class="auth-password-toggle" id="show-login-password" aria-label="Mostrar senha" aria-controls="login-password" aria-pressed="false"><svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/><circle cx="12" cy="12" r="3"/><path class="auth-eye-slash" d="m4 4 16 16"/></svg></button></div><p class="auth-message" role="status">${esc(loginMessage)}</p><button class="btn btn-primary" type="submit" ${authBusy?'disabled':''}>Entrar</button></form>`,'Ainda não tem acesso? Peça um convite à sua empresa.');
 const form=content.querySelector('#login-form');
 const recent=document.createElement('div');recent.className='auth-recent';form.before(recent);
 const selectEmail=(email,focusPassword=false)=>{
  if(authBusy)return;
  loginEmail=email;loginMessage='';form.querySelector('#login-email').value=email;
  const password=form.querySelector('#login-password');password.value='';password.type='password';
  const toggle=form.querySelector('#show-login-password');toggle.setAttribute('aria-pressed','false');toggle.setAttribute('aria-label','Mostrar senha');
  form.querySelector('.auth-message').textContent='';
  (focusPassword?password:form.querySelector('#login-email')).focus();
 };
 mountLoginAccounts(recent,{accounts:loginAccounts,onSelect:email=>selectEmail(email,true),onOther:()=>selectEmail(''),onEmpty:()=>form.querySelector('#login-email').focus(),onForget:email=>{
  if(form.querySelector('#login-email').value.toLowerCase()===email.toLowerCase())selectEmail('');
 }});
 form.querySelector('#login-email').oninput=event=>{loginEmail=event.currentTarget.value};
 form.querySelector('#show-login-password').onclick=event=>{const button=event.currentTarget,input=form.querySelector('#login-password'),visible=input.type==='password';input.type=visible?'text':'password';button.setAttribute('aria-pressed',String(visible));button.setAttribute('aria-label',visible?'Ocultar senha':'Mostrar senha')};
 form.onsubmit=async e=>{
  e.preventDefault();if(authBusy||!form.reportValidity())return;
  const email=form.querySelector('#login-email'),password=form.querySelector('#login-password');
  const buttons=[...content.querySelectorAll('button')].map(button=>[button,button.disabled]);
  const ticket=++authVersion;authBusy=true;buttons.forEach(([button])=>button.disabled=true);
  const message=form.querySelector('.auth-message');message.textContent='Entrando…';
  try{
   const result=await auth.auth.signInWithPassword({email:email.value.trim(),password:password.value});
   if(ticket!==authVersion)return;
   if(result.error){message.textContent='Não foi possível entrar. Confira o e-mail, a senha e a confirmação da conta.';return}
   password.value='';
   if(result.data.session){forgetRecovery();recovery=null;user=result.data.user;loginAccounts?.remember(user?.email);await loadContext()}
  }catch{if(ticket===authVersion)message.textContent='Não foi possível conectar. Tente novamente.'}
  finally{if(ticket===authVersion){authBusy=false;buttons.forEach(([button,disabled])=>button.disabled=disabled)}}
 };
 form.querySelector('#forgot-password').onclick=()=>{if(authBusy)return;authVersion++;resetEmail=form.querySelector('#login-email').value.trim();authScreen='request';resetMessage='';resetSent=false;render();content.querySelector('#reset-email').focus()};
}
function armResetCooldown(form){
 clearTimeout(resetCooldownTimer);
 const button=form.querySelector('[type="submit"]'),remaining=Math.max(0,resetCooldownUntil-Date.now());
 button.disabled=authBusy||remaining>0;button.textContent=remaining>0?'Aguarde para reenviar':resetSent?'Reenviar link':'Enviar link de recuperação';
 if(remaining>0)resetCooldownTimer=setTimeout(()=>{if(authScreen==='request'&&!authBusy){button.disabled=false;button.textContent=resetSent?'Reenviar link':'Enviar link de recuperação'}},remaining);
}
function renderResetRequest(){
 content.innerHTML=authCard('Recupere sua senha','Informe o e-mail da sua conta para receber um link de recuperação.',`<form id="reset-request-form"><label for="reset-email">E-mail</label><input id="reset-email" type="email" autocomplete="email" required value="${esc(resetEmail)}"><p class="auth-message ${resetSent?'auth-message-success':''}" role="status">${esc(resetMessage)}</p><button class="btn btn-primary" type="submit">${resetSent?'Reenviar link':'Enviar link de recuperação'}</button><button class="auth-link auth-back" type="button" data-auth-back ${authBusy?'disabled':''}>Voltar para entrar</button></form>`,'Se receber mais de um e-mail, use o link mais recente. Você poderá definir a nova senha ao abri-lo.');
 const form=content.querySelector('#reset-request-form');armResetCooldown(form);
 form.querySelector('[data-auth-back]').onclick=()=>{if(authBusy)return;authVersion++;authScreen='login';loginMessage='';render()};
 form.onsubmit=async e=>{
  e.preventDefault();if(authBusy||Date.now()<resetCooldownUntil||!form.reportValidity())return;
  resetEmail=form.querySelector('#reset-email').value.trim();const ticket=++authVersion;authBusy=true;
  form.querySelectorAll('button').forEach(b=>b.disabled=true);const message=form.querySelector('.auth-message');message.textContent='Solicitando o link…';
  try{
   const result=await auth.auth.resetPasswordForEmail(resetEmail,{redirectTo:location.origin});
   if(ticket!==authVersion)return;
   if(result.error&&result.error.code!=='user_not_found'){
    resetSent=false;
    if(result.error.status===429||['over_email_send_rate_limit','over_request_rate_limit'].includes(result.error.code)){
     resetCooldownUntil=Date.now()+60000;resetMessage='Muitas tentativas. Aguarde um minuto antes de pedir outro link.';
    }else resetMessage='Não foi possível solicitar o link agora. Confira o e-mail e tente novamente.';
   }else{
    resetSent=true;resetCooldownUntil=Date.now()+60000;
    resetMessage='Se houver uma conta para este e-mail, você receberá um link para criar uma nova senha. Confira também o spam. Aguarde um minuto antes de reenviar.';
   }
  }catch{if(ticket===authVersion){resetSent=false;resetMessage='A conexão está indisponível. Tente solicitar o link novamente.'}}
  finally{if(ticket===authVersion){authBusy=false;render()}}
 };
}
function renderNewPassword(){
 const ready=recovery?.phase==='ready',invited=recovery?.kind==='invite';
 content.innerHTML=authCard(invited?'Defina sua senha':'Crie sua nova senha',invited?'Você foi convidado pela Doers. Crie uma senha para concluir seu cadastro.':'Escolha uma senha que você ainda não usa nesta conta.',ready?`<p class="auth-guidance">${recovery.email?'Conta: '+esc(recovery.email):'Confira a conta antes de continuar.'}</p><form id="new-password-form"><label for="new-password">Nova senha</label><input id="new-password" type="password" autocomplete="new-password" minlength="8" required aria-describedby="password-guidance"><span class="auth-guidance" id="password-guidance">Use pelo menos 8 caracteres.</span><label for="confirm-password">Confirme a nova senha</label><input id="confirm-password" type="password" autocomplete="new-password" minlength="8" required><p class="auth-message" role="status">${esc(recovery.message)}</p><button class="btn btn-primary" type="submit" ${authBusy?'disabled':''}>${authBusy?'Salvando…':invited?'Concluir cadastro':'Salvar nova senha'}</button><button class="auth-link auth-back" type="button" data-recovery-cancel ${authBusy?'disabled':''}>Cancelar e voltar para entrar</button></form>`:`<div class="auth-recovery-state" role="status"><p>${esc(recovery?.message||'Validando seu link…')}</p>${recovery?.phase==='unavailable'?'<button class="btn btn-primary" id="verify-recovery">Tentar validar novamente</button>':''}${recovery?.phase!=='verifying'?`<button class="btn btn-secondary" id="request-another-link">${invited?'Solicitar novo convite à Doers':'Pedir um novo link'}</button>`:''}<button class="auth-link auth-back" type="button" data-recovery-cancel>Voltar para entrar</button></div>`,invited?'Após concluir o cadastro, entre com sua senha. O acesso às empresas é liberado pela Doers.':'Ao concluir, você voltará à tela de entrada para usar a nova senha.');
 content.querySelector('[data-recovery-cancel]').onclick=()=>{if(!authBusy)leaveAuthFlow('login')};
 const retry=content.querySelector('#verify-recovery');if(retry)retry.onclick=()=>verifyRecovery();
 const another=content.querySelector('#request-another-link');if(another)another.onclick=()=>invited?leaveInvalidFlow('invite'):leaveAuthFlow('request');
 if(!ready)return;
 const form=content.querySelector('#new-password-form'),password=form.querySelector('#new-password'),confirm=form.querySelector('#confirm-password');
 const clearMismatch=()=>confirm.setCustomValidity('');password.oninput=clearMismatch;confirm.oninput=clearMismatch;
 form.onsubmit=async e=>{
  e.preventDefault();if(authBusy||authScreen!=='update'||recovery?.phase!=='ready')return;
  confirm.setCustomValidity(password.value===confirm.value?'':'As senhas precisam ser iguais.');if(!form.reportValidity())return;
  const ticket=authVersion,expectedId=recovery.userId;authBusy=true;form.querySelectorAll('button').forEach(b=>b.disabled=true);
  const message=form.querySelector('.auth-message');message.textContent='Validando e salvando sua nova senha…';
  try{
   const verified=await get('/api/session');if(ticket!==authVersion||authScreen!=='update')return;
   if(verified.user?.id!==expectedId){const invalid=new Error();invalid.status=401;throw invalid}
   const result=await auth.auth.updateUser({password:password.value});if(ticket!==authVersion)return;
   if(result.error){
    if([401,403].includes(result.error.status)){const invalid=new Error();invalid.status=401;throw invalid}
    recovery.message=result.error.code==='same_password'?'Escolha uma senha diferente da anterior.':result.error.code==='weak_password'?'Essa senha não atende aos requisitos de segurança. Escolha uma senha mais forte.':(invited?'Não foi possível concluir o cadastro. Tente novamente ou peça um novo convite à Doers.':'Não foi possível salvar a senha. Tente novamente ou peça um novo link.');
   }else{
    password.value='';confirm.value='';loginEmail=recovery.email||'';await leaveAuthFlow('login',invited?'Convite aceito. Cadastro concluído. Entre com a senha que você definiu.':'Senha atualizada. Entre com sua nova senha.');return;
   }
  }catch(e){
   if(ticket!==authVersion)return;
   if(e.status===401||e.status===403){await leaveInvalidFlow(recovery.kind);return}
   else recovery.message='Não foi possível salvar a senha agora. Verifique sua conexão e tente novamente.';
  }finally{if(ticket===authVersion){authBusy=false;render()}}
 };
}
async function boot(){
 content.innerHTML='<div class="card empty-state" role="status">Abrindo a plataforma…</div>';
 const callback=callbackInfo();let authBooting=true,recoveryEventId=null,eventKind='recovery',inviteCallbackPending=callback.invite;
 try{
  config=await get('/api/config');if(!['local','supabase'].includes(config.mode))throw new Error('Modo de operação inválido.');shell();
  if(!config.configured)throw new Error('A plataforma está aguardando a configuração de acesso. Nenhum dado de agente foi liberado.');
  if(!isSaas()){sessionReady=true;await load();return}
  loginAccounts=createLoginAccounts(config.auth.url);loginEmail=loginAccounts.list()[0]||'';
  const {createClient}=await import('./vendor/supabase.js');
  auth=createClient(config.auth.url,config.auth.publishable_key,{auth:{persistSession:true,storage:sessionStorage,storageKey:'doers-platform-auth',autoRefreshToken:true,detectSessionInUrl:true}});
  auth.auth.onAuthStateChange((event,session)=>{
   if(event==='PASSWORD_RECOVERY'||(event==='SIGNED_IN'&&inviteCallbackPending)){
    eventKind=event==='PASSWORD_RECOVERY'?'recovery':'invite';inviteCallbackPending=false;
    recoveryEventId=session?.user?.id||null;
    if(recoveryEventId)rememberRecovery(recoveryEventId,true,eventKind);
    if(!authBooting&&!(authScreen==='update'&&recovery?.userId===recoveryEventId&&recovery.kind===eventKind&&['verifying','ready'].includes(recovery.phase))){
     // Invalidate catalog requests synchronously; defer SDK calls to avoid its auth lock.
     const ticket=++authVersion;resetContext();authScreen='update';authBusy=false;
     recovery={phase:'verifying',kind:eventKind,userId:recoveryEventId,message:'Validando seu link com segurança…'};shell();render();
     setTimeout(()=>{if(ticket!==authVersion)return;if(recovery?.userId)verifyRecovery(ticket);else leaveInvalidFlow(eventKind)},0);
    }
   }
   if(event==='SIGNED_OUT'&&!signingOut&&(user||authScreen==='update')){
    authVersion++;resetContext();forgetRecovery();authBusy=false;
    if(authScreen==='update'){recovery={phase:'invalid',kind:recovery?.kind||'recovery',userId:null,message:expiredFlowMessage(recovery?.kind||'recovery')}}
    else{recovery=null;authScreen='login';loginMessage='Sua sessão terminou. Entre novamente.'}
    shell();render();
   }
  });
  // initialize surfaces callback failures that getSession alone does not report.
  const initialized=await auth.auth.initialize();
  if(callback.present)cleanCallbackURL();
  pinConsentRoute();
  const initial=await auth.auth.getSession();sessionReady=true;authBooting=false;inviteCallbackPending=false;
  const saved=storedRecovery(),session=initial.data.session;
  if(callback.error||(callback.present&&initialized.error)){
   await leaveInvalidFlow(callback.invite?'invite':callback.recovery?'recovery':saved?.kind);return;
  }
  if(callback.recovery||callback.invite||recoveryEventId||saved){
   const fromCallback=callback.recovery||callback.invite,kind=callback.invite?'invite':callback.recovery?'recovery':recoveryEventId?eventKind:saved?.kind||'recovery';
   const expectedId=recoveryEventId||(fromCallback&&callback.hasSession?session?.user?.id:(!fromCallback&&!saved?.expired?saved?.user_id:null));
   if(!session||!expectedId||session.user?.id!==expectedId){await beginRecovery(null,kind);return}
   await beginRecovery(expectedId,kind);return;
  }
  user=session?.user||null;
  if(user)await loadContext();else{shell();render()}
 }catch(e){
  if(callback.present)cleanCallbackURL();
  bootError=failure(e);sessionReady=true;render();
 }
}
function render(){try{renderPage();}finally{syncPanelAssistant();}}
function syncChannelAccess(){
 const org=organizationId,agent=agentId,actor=user?.id;
 const scope=isSaas()&&org&&agent&&actor?[contextId,org,agent,actor].join('/'):'';
 function show(enabled){document.querySelectorAll('[data-communications-link]').forEach(link=>{link.hidden=!enabled;});}
 if(!scope||channelAccess.scope===scope){show(Boolean(scope&&channelAccess.enabled));return;}
 const access=channelAccess={scope,enabled:false,pending:true};
 show(false);
 const isCurrent=()=>channelAccess===access&&actor===user?.id;
 void api(agentURL('office/channels',agent,org),{isCurrent,expectedActor:actor}).then(value=>{
  if(isCurrent())access.enabled=Boolean(value.channels?.some(item=>item.id==='marketing'));
 }).catch(error=>{
  if(isCurrent()&&error.status!==404)access.error=true;
 }).finally(()=>{
  if(!isCurrent())return;
  access.pending=false;show(access.enabled);
  if(isCommunications(page()))render();
 });
}
function disposeReviewEntry(){
 reviewEntryController?.abort();
 reviewEntryController=null;
}
function reviewTransport(controller,isCurrent){
 const org=organizationId,agent=agentId,actor=user.id;
 return async(path,options={})=>{
  if(!isCurrent())throw new DOMException('O espaço mudou.','AbortError');
  const [resource,query,...excess]=path.split('?');
  if(excess.length||!/^(?:office\/(?:reviews|channels)(?:\/[a-zA-Z0-9_-]+)*|work(?:\/members)?)$/.test(resource))throw new Error('Caminho de revisão inválido.');
  const url=new URL(agentURL(resource,agent,org),location.origin);
  for(const [name,value] of new URLSearchParams(query)){
   if(['organization_id','profile_id','agent_id'].includes(name))throw new Error('Consulta de revisão inválida.');
   url.searchParams.append(name,value);
  }
  const signals=[controller.signal,AbortSignal.timeout(20000)];
  if(options.signal)signals.push(options.signal);
  const result=await api(url.pathname+url.search,{...options,signal:AbortSignal.any(signals),expectedActor:actor,isCurrent});
  if(!isCurrent())throw new DOMException('O espaço mudou.','AbortError');
  return result;
 };
}
function submitCompletedRun(source){
 disposeReviewEntry();
 if(!channelAccess.enabled)return;
 if(!user||!organizationId||!['operator','owner'].includes(currentRole()))return;
 const controller=reviewEntryController=new AbortController(),ticket=contextId;
 const isCurrent=()=>!controller.signal.aborted&&ticket===contextId&&page()==='office';
 openReviewEntry({source,actor:user.id,signal:controller.signal,request:reviewTransport(controller,isCurrent),
  onSessionExpired:loseSession,onSubmitted:review=>{if(isCurrent())location.hash='conversations/review/'+encodeURIComponent(review.id);}});
}
function disposeCommunications(){
 if(!communications)return;
 const {controller,view}=communications;
 communications=null;
 controller.abort();
 view?.destroy();
}
function renderCommunications(){
 const area=page(),org=organizationId,agent=agentId,actor=user.id;
 const hash=location.hash,reviewId=reviewLocation();
 const key=[hash,contextId,org,agent,actor].join('/');
 if(communications?.key===key)return;
 disposeCommunications();
 const controller=new AbortController();
 communications={key,controller,view:null};
 const isCurrent=()=>communications?.key===key&&actor===user?.id&&location.hash===hash;
 const transport=reviewTransport(controller,isCurrent);
 const request=(path='',options)=>transport('office/reviews'+path,options);
 content.replaceChildren();
 const channelRequest=(path='',options)=>transport('office/channels'+path,options);
 const common={actorId:actor,profiles:agents,loadMembers:()=>transport('work/members'),readOnly:!['operator','owner'].includes(currentRole()),onSessionExpired:()=>{if(isCurrent())void loseSession();}};
 if(area==='conversations'&&!reviewId&&!savedReviews()){
  communications.view=mountSharedChannel(content,{...common,request:channelRequest,
   onOpenNeedsMe:()=>{if(isCurrent())location.hash='needs-me';},
   onOpenSaved:()=>{if(isCurrent())location.hash='conversations/saved';},
   onOpenOffice:()=>{if(isCurrent())location.hash='office';},
   onOpenReview:id=>{if(isCurrent())location.hash='conversations/review/'+encodeURIComponent(id);}
  });
  return;
 }
 communications.view=mountSharedCommunications(content,{
  ...common,request,channelRequest,onOpenChannel:()=>{if(isCurrent())location.hash='conversations';},
  initialView:savedReviews()?'saved':area==='needs-me'?'inbox':'all',
  requestFile:(path,options)=>request(path,{...options,asBlob:true}),
  onOpenWork:id=>{if(isCurrent()){workOpenId=id;location.hash='work';}},
  onOpenPrivate:id=>{if(isCurrent())openFullConversation(id);},
  onOpenOffice:()=>{if(isCurrent())location.hash='office';}
 });
 if(reviewId)void communications.view.open(reviewId);
}
function renderPage(){
 if(!isCommunications(page())||!user||authScreen==='update')disposeCommunications();
 if(page()!=='team'||!user||authScreen==='update')disposeAgentEditor();
 if(!['integrations','connections'].includes(page())||!user||authScreen==='update')disposeIntegrations();
 if(page()!=='organization'||!user||authScreen==='update')disposeOrganizationSettings();
 if(page()!=='assistant-consent'||!user||authScreen==='update')disposeAssistantConsent();
 if(page()!=='intelligence'||loading||error||!data||(isSaas()&&!user)||authScreen==='update')disposeProvider();
 if((page()!=='work'&&!(page()==='office'&&officeResources.has('work')))||!user||authScreen==='update')disposeWork();
 authPresentation();
 if(page()!=='office'||!user||authScreen==='update')disposeOffice();
 if(bootError){content.innerHTML=heading('Configuração pendente',bootError);return}
 if(!sessionReady)return;
 if(isSaas()&&authScreen==='update'){renderNewPassword();return}
 if(isSaas()&&!user){if(authScreen==='request')renderResetRequest();else renderLogin();return}
 const current=page();updateShellNavigation();document.querySelector('.agent-heading').hidden=isCommunications(current)||['team','integrations','organization','assistant-consent'].includes(current);
 if(isCommunications(current)&&isSaas()&&organizationId&&agentId&&agents.some(a=>a.id===agentId)){
  if(channelAccess.enabled)renderCommunications();
  else if(channelAccess.pending)content.innerHTML='<p role="status">Abrindo as conversas…</p>';
  else if(channelAccess.error){content.innerHTML=heading('Não foi possível abrir as conversas','Confira a conexão e tente de novo.')+'<button class="btn btn-secondary" data-retry>Tentar novamente</button>';content.querySelector('[data-retry]').onclick=()=>{channelAccess.scope='';syncChannelAccess();};}
  else content.innerHTML=heading('Conversas indisponíveis','As conversas compartilhadas ainda não estão ativas neste escritório.');
  return;
 }
 if(current==='assistant-consent'&&isSaas()&&!loading&&!error){renderAssistantConsent();return}
 if(current==='organization'&&isSaas()&&organizationId&&(!loading||organizationTab()==='general')){renderOrganizationSettings();return}
 if(['integrations','connections'].includes(current)&&isSaas()&&organizationId&&agentId&&agents.some(a=>a.id===agentId)){renderTenantConnections();return}
 if(current==='team'&&isSaas()&&organizationId&&agentId&&agents.some(a=>a.id===agentId)){void renderAgentEditor();return}
 if(current==='office'&&isSaas()&&organizationId&&agentId&&agents.some(a=>a.id===agentId)){renderOfficeArea();return}
 if(current==='work'&&isSaas()&&organizationId&&agentId&&agents.some(a=>a.id===agentId)){void renderWorkArea();return}
 if(loading){content.innerHTML='<div class="card empty-state" role="status">Consultando dados…</div>';return}
 if(error){content.innerHTML=heading('Não foi possível carregar os dados',error)+'<button class="btn btn-secondary" data-retry>Tentar novamente</button>';content.querySelector('[data-retry]').onclick=load;return}
 if(isSaas()&&!organizations.length){content.innerHTML=heading('Seu acesso está sendo preparado','Sua conta está conectada. A Doers precisa vincular você à sua empresa para liberar os agentes.')+'<button class="btn btn-secondary" data-retry>Verificar acesso</button>';content.querySelector('[data-retry]').onclick=loadContext;return}
 if(isSaas()&&!agents.length){content.innerHTML=heading('Nenhum agente cadastrado','Esta empresa ainda não tem agentes disponíveis.');return}
 if(!data){void load();return}
 if(!data.routines&&!['connections','intelligence','processes','memory'].includes(current)){void load();return}
 if(current==='overview')renderOverview();
 else if(current==='routines')renderRoutines();
 else if(current==='processes')renderProcesses();
 else if(current==='connections')renderConnections();
 else if(current==='intelligence'){if(!providerView||!content.querySelector('#provider-root')?.isConnected)renderIntelligence()}
 else if(current==='memory')renderMemory();
 else content.innerHTML=heading('Área não encontrada','Escolha uma área no menu do agente.');
}
function disposeOffice(){
 disposeReviewEntry();
 disposeOfficeResources();
 setOfficeNavigation(false,{restoreFocus:false});
 officeEpoch++;clearTimeout(officeTimer);officeTimer=null;officeAbort?.abort();officeAbort=null;
 for(const transfer of officeMediaTransfers)transfer.abort();officeMediaTransfers.clear();
 officeView?.destroy();officeView=null;officeKey='';officeData=null;officeError='';officeBusy=false;
 document.body.classList.remove('office-immersive','office-nav-open');
 sidebar.inert=false;content.inert=false;
 sidebar.removeAttribute('role');sidebar.removeAttribute('aria-modal');sidebar.removeAttribute('aria-label');
 document.querySelector('main').classList.remove('office-mode');
 document.querySelector('.agent-heading').hidden=false;
}
function renderOfficeArea(){
 const key=organizationId+'/'+agentId;
 if(officeView&&officeKey===key)return;
 disposeOffice();officeKey=key;
 document.body.classList.add('office-immersive');sidebar.classList.remove('open');sidebar.inert=true;
 document.querySelector('main').classList.add('office-mode');
 document.querySelector('.agent-heading').hidden=true;
 const computerURL=new URL(agentURL('office/computer/frame'),location.origin);
 computerURL.searchParams.set('profile_id','default');
 const actor=user.id,context=contextId;
 const currentComputer=()=>context===contextId&&actor===user?.id&&officeKey===key&&page()==='office';
 const readComputerFrame=signal=>api(computerURL,{signal,expectedActor:actor,isCurrent:currentComputer,image:true});
 let computerAuthorization;
 const controlComputer=(action,body,{signal}={})=>{
  const url=new URL(computerURL);
  url.pathname=url.pathname.replace(/\/frame$/, '/'+action);
  // Cleanup keeps the original account and binding after navigation or sign-out.
  if(action==='release')return api(url,{signal,method:'POST',body,expectedActor:actor,authorization:computerAuthorization,keepalive:true});
  return api(url,{signal,method:'POST',body,expectedActor:actor,isCurrent:currentComputer,onAuthorization:value=>{computerAuthorization=value;}});
 };
 officeView=mountOffice(content,{data:null,readOnly:!['owner','operator'].includes(currentRole()),onContextChange:()=>syncPanelAssistant(),onRefresh:()=>loadOfficeData(true),onAction:officeAction,onModels:loadChatModels,onToggleNavigation:()=>setOfficeNavigation(!document.body.classList.contains('office-nav-open')),onSubmitReview:submitCompletedRun,canSubmitReview:()=>channelAccess.enabled,onCreateWork:prepareWork,onReadComputerFrame:readComputerFrame,onControlComputer:controlComputer,onOpenResource:openOfficeResource,onNavigate:(target,_id,profile)=>{if(!['overview','routines','processes','memory','connections','work','intelligence','team','integrations'].includes(target))return;const parent=agentIdentity(agentId,agents).parentId;const wanted=agents.find(a=>a.parent_id===parent&&a.profile_id===profile);if(wanted&&wanted.id!==agentId){contextId++;agentId=wanted.id;clearData();shell();}if(target==='team')agentEditorSelected=profile;location.hash=target}});
 void loadOfficeData();
}
let officeNavigationOrigin=null;
function setOfficeNavigation(open,{restoreFocus=true}={}){
 if(!document.body.classList.contains('office-immersive'))return;
 const wasOpen=document.body.classList.contains('office-nav-open');
 if(open&&!wasOpen)officeNavigationOrigin=document.activeElement;
 document.body.classList.toggle('office-nav-open',open);
 sidebar.inert=!open;content.inert=open;
 const trigger=content.querySelector('[data-ol="navigation"]');
 trigger?.setAttribute('aria-expanded',String(open));
 trigger?.setAttribute('aria-controls','sidebar');
 if(open){
  sidebar.setAttribute('role','dialog');sidebar.setAttribute('aria-modal','true');sidebar.setAttribute('aria-label','Navegação da plataforma');
  document.querySelector('#office-navigation-close').focus({preventScroll:true});
 }else{
  sidebar.removeAttribute('role');sidebar.removeAttribute('aria-modal');sidebar.removeAttribute('aria-label');
  if(wasOpen&&restoreFocus){const origin=officeNavigationOrigin?.isConnected?officeNavigationOrigin:trigger;origin?.focus({preventScroll:true});}
  officeNavigationOrigin=null;
 }
}
async function loadChatModels(profile){
 const context=contextId,org=organizationId,id=agentId,parent=agentIdentity(id,agents).parentId;
 const selected=agents.find(item=>item.parent_id===parent&&item.profile_id===profile);
 if(!user||!isSaas()||!org||!selected)throw new Error('Agente indisponível neste escritório.');
 const result=await api(agentURL('provider/models',selected.id,org),{signal:AbortSignal.timeout(45000)});
 if(context!==contextId||org!==organizationId||id!==agentId||!user)throw new DOMException('O escritório mudou.','AbortError');
 if(profile!=='default'&&result?.profile_id!==profile)throw new Error('O serviço não confirmou os modelos deste agente.');
 return result;
}
async function officeAction(action,payload={}){
 const context=contextId,org=organizationId,id=agentId,key=officeKey;
 if(!user||!isSaas()||!org||!id||page()!=='office')throw new Error('Abra o escritório da empresa para continuar.');
 if(action==='upload'||action==='media')return officeMediaAction(action,payload,{context,org,id,key});
 let resource='office/conversations',method='GET',body,parameters={};
 if(action==='create'){method='POST';body=payload}
 else if(action==='message'){resource+='/'+encodeURIComponent(payload.conversation_id)+'/messages';method='POST';const {conversation_id,...values}=payload;body=values}
 else if(action==='get'){resource+='/'+encodeURIComponent(payload.conversation_id);if(payload.before)parameters.before=payload.before}
 else if(action==='review'){resource+='/'+encodeURIComponent(payload.conversation_id)+'/review';method='POST';body={result_id:payload.result_id}}
 else if(action==='close'){resource+='/'+encodeURIComponent(payload.conversation_id)+'/close';method='POST';body={round_id:payload.round_id}}
 else if(action==='stop'){resource='office/runs/'+encodeURIComponent(payload.run_id)+'/stop';method='POST';body={}}
 else if(action==='approval'){resource='office/runs/'+encodeURIComponent(payload.run_id)+'/approval';method='POST';body={request_id:payload.request_id,choice:payload.choice}}
 else if(action==='discard'){resource='office/attachments/'+encodeURIComponent(payload.attachment_id)+'/discard';method='POST';body={}}
 else if(action==='work_update'){resource='work/'+encodeURIComponent(payload.work_id);method='PATCH';body=payload.body}
 else if(action==='work_execute'){resource='work/'+encodeURIComponent(payload.work_id)+'/execution';method='POST';body=payload.body}
 else if(action==='list'){if(payload.kind)parameters.kind=payload.kind;if(payload.cursor)parameters.cursor=payload.cursor}
 else throw new Error('Ação do escritório indisponível.');
 const url=new URL(agentURL(resource,id,org),location.origin);Object.entries(parameters).forEach(([name,value])=>url.searchParams.set(name,String(value)));
 const result=await api(url.pathname+url.search,{method,body});
 if(context!==contextId||org!==organizationId||id!==agentId||key!==officeKey||page()!=='office')throw new DOMException('O escritório mudou.','AbortError');
 return result;
}

async function officeMediaAction(action,payload,{context,org,id,key}){
 const controller=new AbortController(),signal=controller.signal;
 let attachmentId=null,confirmed=false;
 const current=()=>context===contextId&&org===organizationId&&id===agentId&&key===officeKey&&page()==='office'&&!!user;
 const assertCurrent=()=>{if(signal.aborted||!current())throw new DOMException('O escritório mudou ou o envio foi cancelado.','AbortError')};
 const cancel=()=>controller.abort();
 payload.signal?.addEventListener('abort',cancel,{once:true});
 if(payload.signal?.aborted)controller.abort();
 officeMediaTransfers.add(controller);
 try{
  assertCurrent();
  const session=await auth.auth.getSession();
  if(session.error||!session.data.session)throw Object.assign(new Error('Sua sessão expirou. Entre novamente.'),{status:401});
  const headers={'X-Doers-Client':'panel',Authorization:'Bearer '+session.data.session.access_token};
  const urlFor=resource=>agentURL('office/attachments'+resource,id,org);
  if(action==='media'){
   const response=await fetch(urlFor('/'+encodeURIComponent(payload.attachment_id)+'/content'),{headers,cache:'no-store',signal});
   assertCurrent();
   if(!response.ok){let message='Não foi possível baixar o arquivo.';try{message=(await response.json())?.detail?.message||message}catch{}throw new Error(message)}
   const length=Number(response.headers.get('Content-Length'));
   if(!Number.isSafeInteger(length)||length<=0||length>20*1024*1024)throw new Error('O arquivo ultrapassou o limite permitido.');
   const blob=await response.blob();assertCurrent();
   if(blob.size!==length)throw new Error('O download ficou incompleto. Tente novamente.');
   return blob;
  }
  const file=payload.file;
  if(!(file instanceof Blob)||!file.size||file.size>20*1024*1024)throw new Error('Escolha um arquivo de até 20 MB.');
  payload.onProgress?.(0);
  const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',await file.arrayBuffer())),b=>b.toString(16).padStart(2,'0')).join('');
  assertCurrent();
  const started=await api(urlFor(''),{method:'POST',body:{filename:file.name||'arquivo',mime_type:file.type||'application/octet-stream',size_bytes:file.size,sha256:hash,idempotency_key:crypto.randomUUID()}});
  attachmentId=started.attachment?.id;
  assertCurrent();
  if(typeof attachmentId!=='string')throw new Error('Não foi possível preparar o envio.');
  const result=await new Promise((resolve,reject)=>{
   const request=new XMLHttpRequest();
   const abort=()=>request.abort();
   signal.addEventListener('abort',abort,{once:true});
   const done=()=>signal.removeEventListener('abort',abort);
   request.open('POST',urlFor('/'+encodeURIComponent(attachmentId)+'/content'));
   for(const [name,value] of Object.entries(headers))request.setRequestHeader(name,value);
   request.setRequestHeader('Content-Type','application/octet-stream');
   request.timeout=5*60*1000;
   request.upload.onprogress=event=>{if(current()&&!signal.aborted&&event.lengthComputable)payload.onProgress?.(Math.min(99,event.loaded/event.total*100))};
   request.onerror=()=>{done();reject(new Error('A conexão foi interrompida. Remova o anexo e tente enviá-lo novamente.'))};
   request.ontimeout=()=>{done();reject(new Error('O envio demorou demais. Tente novamente.'))};
   request.onabort=()=>{done();reject(new DOMException('Envio cancelado.','AbortError'))};
   request.onload=()=>{done();let body;try{body=JSON.parse(request.responseText)}catch{}if(request.status<200||request.status>=300)reject(new Error(body?.detail?.message||'Não foi possível enviar este arquivo.'));else if(!body?.attachment?.id)reject(new Error('O envio não foi confirmado.'));else resolve(body)};
   if(signal.aborted){done();reject(new DOMException('Envio cancelado.','AbortError'));return}
   request.send(file);
  });
  assertCurrent();confirmed=true;payload.onProgress?.(100);return result;
 }finally{
  officeMediaTransfers.delete(controller);payload.signal?.removeEventListener('abort',cancel);
  if(action==='upload'&&attachmentId&&!confirmed)void api(agentURL('office/attachments/'+encodeURIComponent(attachmentId)+'/discard',id,org),{method:'POST',body:{}}).catch(()=>{});
 }
}
async function loadOfficeData(force=false){
 if(page()!=='office'||!user||!officeView||!organizationId||!agentId)return;
 if(officeBusy&&!force)return;
 if(document.hidden&&!force){clearTimeout(officeTimer);officeTimer=setTimeout(()=>loadOfficeData(),15000);return}
 clearTimeout(officeTimer);officeAbort?.abort();
 const epoch=++officeEpoch,key=officeKey,org=organizationId,id=agentId,context=contextId;
 const controller=new AbortController();officeAbort=controller;const timeout=setTimeout(()=>controller.abort(),12000);
 officeBusy=true;officeError='';officeView.update(officeData,{loading:true,error:''});
 const current=()=>epoch===officeEpoch&&context===contextId&&org===organizationId&&id===agentId&&key===officeKey&&page()==='office'&&!!officeView&&!!user;
 try{
  const result=await get(agentURL('office',id,org),controller.signal);
  if(!current())return;
  if(!Array.isArray(result.profiles)||result.organization_id!==org||result.agent_id!==agentIdentity(id,agents).parentId)throw new Error('Resposta do escritório incompleta.');
  officeData=result;syncPanelAssistant();profileCache={key:org+'/'+id,profiles:result.profiles};officeView.update(result,{loading:false,error:''});if(requestedOfficeConversation){
   const {id:target,profileId}=requestedOfficeConversation;
   requestedOfficeConversation=null;
   if(target)officeView.openConversation?.(target);
   else officeView.openAgentConversation?.(profileId);
  }
 }catch(e){
  if(!current())return;
  if(e.status===401){await loseSession();return}
  officeData=null;officeError=failure(e);officeView.update(null,{loading:false,error:officeError});
 }finally{
  clearTimeout(timeout);
  if(current()){officeBusy=false;officeAbort=null;officeTimer=setTimeout(()=>{if(document.hidden){officeTimer=setTimeout(()=>loadOfficeData(),15000);return}void loadOfficeData()},15000)}
 }
}
function updateRoutineSnapshot(snapshot){
 const rows=snapshot.routines,incomplete=['partial','unavailable'].includes(snapshot.coverage);data.routines=snapshot;data.agent={...data.agent,routines_total:incomplete?null:rows.length,routines_enabled:incomplete?null:rows.filter(r=>stateLabel(r)==='Ativa').length,routines_paused:incomplete?null:rows.filter(r=>r.state==='paused').length,routines_attention:incomplete?null:rows.filter(r=>r.needs_attention||overdue(r)).length};count.textContent=incomplete?'—':String(rows.length);
}
function renderOverview(){
 const {agent,routines,runtime}=data;
 const ticket=contextId,org=organizationId,id=agentId;
 const incomplete=['partial','unavailable'].includes(routines.coverage),routineValue=value=>incomplete?'—':value;
 content.innerHTML=heading('Visão geral','Acompanhe as rotinas e os sinais disponíveis deste agente.')+`<div class="stat-grid"><div class="stat"><div class="stat-top">Rotinas configuradas</div><div class="stat-value">${esc(routineValue(agent.routines_total))}</div></div><div class="stat"><div class="stat-top">Ativas</div><div class="stat-value">${esc(routineValue(agent.routines_enabled))}</div></div><div class="stat"><div class="stat-top">Pausadas</div><div class="stat-value">${esc(routineValue(agent.routines_paused))}</div></div></div>${incomplete?`<section class="card live-coverage-notice" role="status"><h3>Inventário de rotinas ${routines.coverage==='unavailable'?'indisponível':'parcial'}</h3><p>${esc(routines.coverage_label||'O Hermes não confirmou o inventário completo deste perfil.')}</p></section>`:''}<section class="card live-panel"><h3>Estado observado</h3><p>${esc(runtime?.scheduler?.status==='observed'?'Sinal recente do agendador':agent.runtime_label||'Sem confirmação de atividade do agente')}</p><p>O sinal do agendador informa apenas sua atividade. A saúde completa do agente e a entrega de mensagens precisam de confirmação própria.</p><dl>${detail('Rotinas que precisam de atenção',routineValue(agent.routines_attention))}${detail('Último sinal do agendador',fmt(runtime?.scheduler?.last_seen_at||agent.scheduler_last_seen_at))}${detail('Consulta atualizada em',fmt(data.observed))}${detail('Fonte de rotinas atualizada em',fmt(routines.source_updated_at))}</dl><div class="live-inline-links"><a class="text-link" href="#routines">Ver rotinas →</a><a class="text-link" href="#connections">Ver conexões →</a></div></section><p class="live-note">Horários em ${esc(routines.timezone||'America/Sao_Paulo')} · Fonte: ${isSaas()?'Hermes · acesso por empresa':'Hermes local · perfil default'}</p>`;
 if(isSaas()){const host=document.createElement('div');host.id='work-attention';content.prepend(host);void loadAttention(host,{ticket,org,id});}
}
function renderRoutines(){
 const {routines}=data;
 const incomplete=['partial','unavailable'].includes(routines.coverage);
 content.innerHTML=heading('Rotinas','Ative ou pause os agendamentos quando seu acesso permitir.')+`${incomplete?`<section class="card live-coverage-notice" role="status"><h3>Inventário de rotinas ${routines.coverage==='unavailable'?'indisponível':'parcial'}</h3><p>${esc(routines.coverage_label||'O Hermes não confirmou o inventário completo deste perfil.')}</p><p>Os itens exibidos são somente os confirmados; uma lista vazia não significa que não existam rotinas.</p></section>`:''}<div class="toolbar"><label class="search-field"><input id="routine-search" type="search" placeholder="Buscar rotina..." aria-label="Buscar rotina"></label><select class="filter-select" id="routine-filter" aria-label="Filtrar rotinas"><option value="all">Todas</option><option value="active">Ativas</option><option value="paused">Pausadas</option><option value="attention">Atenção</option></select></div><p id="routine-count" class="section-summary"></p><div id="routine-feedback"></div><div id="routine-items"></div><p class="live-note">${isSaas()?'Estas rotinas pertencem ao ambiente vinculado pela Doers a este agente.':'O perfil principal inclui todas as rotinas registradas nele, inclusive nomes de outros clientes. O nome não define a quem pertence a rotina.'}</p><p class="live-note">Consulta: ${esc(fmt(routines.observed_at))} · Fonte atualizada: ${esc(fmt(routines.source_updated_at))} · Horários em ${esc(routines.timezone||'America/Sao_Paulo')}</p>`;
 const input=content.querySelector('#routine-search'),select=content.querySelector('#routine-filter');input.value=query;select.value=filter;input.oninput=()=>{query=input.value;renderList()};select.onchange=()=>{filter=select.value;renderList()};renderList();
}
function renderList(){
 const list=data.routines.routines.filter(r=>`${r.name} ${r.id}`.toLocaleLowerCase('pt-BR').includes(query.toLocaleLowerCase('pt-BR'))&&(filter==='all'||filter==='active'&&stateLabel(r)==='Ativa'||filter==='paused'&&r.state==='paused'||filter==='attention'&&(r.needs_attention||overdue(r))));
 content.querySelector('#routine-count').textContent=`${list.length} ${list.length===1?'rotina encontrada':'rotinas encontradas'}`;
 const recentAction=[...routineActions.entries()].at(-1);content.querySelector('#routine-feedback').innerHTML=recentAction?`<p class="live-action-message live-action-${esc(recentAction[1].phase)}" role="status">${esc(data.routines.routines.find(r=>r.id===recentAction[0])?.name||'Rotina')}: ${esc(recentAction[1].message)}</p>`:'';
 content.querySelector('#routine-items').innerHTML=list.length?`<div class="routine-list">${list.map(r=>{
  const action=routineActions.get(r.id),pending=action?.phase==='pending',allowed=r.capabilities?.toggle===true;
  return `<details class="live-routine" data-routine-id="${esc(r.id)}" ${openRoutines.has(r.id)?'open':''}><summary><div class="live-routine-title"><strong>${esc(r.name)}</strong>${routineBadge(r)}<span>${esc(r.schedule?.display||'Agendamento não informado')}</span></div><div class="live-next"><small>PRÓXIMA EXECUÇÃO</small>${r.next_run_at?esc(fmt(r.next_run_at)):r.enabled?'Não confirmada':'Sem próxima execução'}${overdue(r)?'<em>Horário previsto já passou</em>':''}</div><span aria-hidden="true">⌄</span></summary><div class="live-routine-body"><dl class="live-details">${detail('Estado do agendamento',stateLabel(r))}${detail('Agendamento',r.schedule?.display)}${detail('Fuso horário',r.schedule?.timezone||data.routines.timezone)}${detail('Última execução',fmt(r.last_run_at))}${detail('Último resultado de execução',r.status_label)}${detail('Último sinal de envio',r.last_delivery_label||'Sem confirmação de entrega')}${detail('Modo de execução',r.execution_mode==='agent'?'Agente':r.execution_mode==='script'?'Script':'Não informado')}${detail('Destino',destinationLabel(r.destination_kind))}${detail('Processos configurados',r.skills?.length?r.skills.join(', '):'Nenhum informado')}</dl>${routineHistory(r)}<div class="live-routine-controls"><button type="button" class="btn btn-secondary" data-talk-kind="routine" data-talk-id="${esc(r.id)}">${icon('chat')} Conversar sobre esta rotina</button>${allowed?`<button type="button" class="btn ${r.enabled?'btn-secondary':'btn-primary'}" data-toggle-routine="${esc(r.id)}" ${pending?'disabled':''}>${pending?'Confirmando alteração…':r.enabled?'Pausar rotina':'Ativar rotina'}</button>`:'<span class="live-note">Ativação e pausa indisponíveis para este acesso ou ambiente.</span>'}<span class="live-note">Pausar impede novos disparos; uma execução já iniciada pode continuar. Ativar uma rotina atrasada pode dispará-la na próxima verificação.</span></div>${r.capabilities?.edit===true?routineEditForm(r,pending):'<p class="live-note live-controls-note">Nome e horário não podem ser alterados por este acesso ou ambiente.</p>'}<p class="live-note live-controls-note">A execução manual ainda não está disponível por esta tela.</p>${action?`<p class="live-action-message live-action-${esc(action.phase)}" role="status">${esc(action.message)}</p>`:''}${r.needs_attention&&r.last_status==='ok'?'<p class="live-attention">A entrega mais recente ou a configuração pode precisar de atenção.</p>':''}</div></details>`;
 }).join('')}</div>`:`<div class="card empty-state"><h3>${['partial','unavailable'].includes(data.routines.coverage)?'Inventário não confirmado':data.routines.routines.length?'Nenhuma rotina encontrada':'Nenhuma rotina configurada'}</h3><p>${['partial','unavailable'].includes(data.routines.coverage)?'O Hermes não disponibilizou o inventário completo deste perfil nesta consulta.':data.routines.routines.length?'Não há resultados para esta busca ou filtro.':'As rotinas deste agente aparecerão aqui.'}</p></div>`;
 content.querySelectorAll('[data-routine-id]').forEach(el=>el.ontoggle=()=>{if(el.open)openRoutines.add(el.dataset.routineId);else openRoutines.delete(el.dataset.routineId)});
 content.querySelectorAll('[data-toggle-routine]').forEach(button=>button.onclick=()=>toggleRoutine(button.dataset.toggleRoutine));
 bindRoutineForms();
}
function routineEditForm(r,pending){
 return `<details class="live-edit-form"><summary>Editar nome e horário</summary><form data-edit-routine="${esc(r.id)}"><label class="field">Nome da rotina<input name="name" value="${esc(r.name)}" maxlength="160" required ${pending?'disabled':''}></label><label class="field">Horário<select name="schedule_mode" ${pending?'disabled':''}><option value="keep">Manter horário atual</option><option value="daily">Todos os dias</option><option value="weekdays">Dias úteis</option><option value="advanced">Expressão de agendamento avançada</option></select><small>Atual: ${esc(r.schedule?.display||'Não informado')} · ${esc(r.schedule?.timezone||data.routines.timezone||'America/Sao_Paulo')}</small></label><label class="field" data-time-field hidden>Às<input name="time" type="time" value="09:00" ${pending?'disabled':''}></label><label class="field" data-cron-field hidden>Expressão de agendamento<input name="expression" maxlength="100" value="${esc(r.schedule?.kind==='cron'?r.schedule.expression||'':'')}" placeholder="0 9 * * 1-5" ${pending?'disabled':''}><small>Cinco campos: minuto, hora, dia, mês e dia da semana.</small></label><p class="field-error" role="status"></p><button type="submit" class="btn btn-secondary" ${pending?'disabled':''}>${pending?'Confirmando…':'Salvar alterações'}</button></form></details>`;
}
function bindRoutineForms(){
 content.querySelectorAll('[data-edit-routine]').forEach(form=>{
  const mode=form.elements.schedule_mode;mode.onchange=()=>{form.querySelector('[data-time-field]').hidden=!['daily','weekdays'].includes(mode.value);form.querySelector('[data-cron-field]').hidden=mode.value!=='advanced'};
  form.onsubmit=event=>{
   event.preventDefault();if(!form.reportValidity())return;const message=form.querySelector('.field-error'),r=data.routines.routines.find(row=>row.id===form.dataset.editRoutine);if(!r)return;
   const changes={},name=form.elements.name.value.trim();if(!name){message.textContent='Informe um nome para a rotina.';return}if(name!==r.name)changes.name=name;
   if(mode.value!=='keep'){
    let expression=form.elements.expression.value.trim();
    if(['daily','weekdays'].includes(mode.value)){const [hour,minute]=form.elements.time.value.split(':');if(hour===undefined||minute===undefined){message.textContent='Escolha um horário.';return}expression=`${Number(minute)} ${Number(hour)} * * ${mode.value==='weekdays'?'1-5':'*'}`}
    if(expression.split(/\s+/).length!==5){message.textContent='Informe uma expressão com cinco campos.';return}
    changes.schedule={expression,timezone:r.schedule?.timezone||data.routines.timezone||'America/Sao_Paulo'};
   }
   if(!Object.keys(changes).length){message.textContent='Nenhuma alteração para salvar.';return}mutateRoutine(r.id,changes);
  };
 });
}
function setRoutineAction(actions,id,state){actions.delete(id);actions.set(id,state)}
function toggleRoutine(id){const routine=data?.routines.routines.find(r=>r.id===id);if(routine?.capabilities?.toggle===true)mutateRoutine(id,{enabled:!routine.enabled})}
async function mutateRoutine(id,changes){
 const routine=data?.routines.routines.find(r=>r.id===id);if(!routine||routineActions.get(id)?.phase==='pending'||(Object.hasOwn(changes,'enabled')&&routine.capabilities?.toggle!==true)||((changes.name||changes.schedule)&&routine.capabilities?.edit!==true))return;
 const context=contextId,currentAgent=agentId,currentOrg=organizationId,version=authVersion,actions=routineActions;
 const sameContext=()=>context===contextId&&currentAgent===agentId&&currentOrg===organizationId&&version===authVersion&&actions===routineActions;
 setRoutineAction(actions,id,{phase:'pending',message:'Aguardando a confirmação do Hermes. O estado atual permanece exibido.'});openRoutines.add(id);refresh.disabled=true;renderList();
 try{
  await api(agentURL('routines/'+encodeURIComponent(id),currentAgent,currentOrg),{method:'PATCH',body:{...changes,revision:routine.revision,idempotency_key:crypto.randomUUID()}});
  if(!sameContext())return;
  const snapshot=await get(agentURL('routines',currentAgent,currentOrg));if(!sameContext())return;
  if(!Array.isArray(snapshot.routines)||!profileMatches(snapshot,agentIdentity(currentAgent,agents).profileId))throw new Error('A alteração foi enviada, mas não foi possível confirmar o estado. Atualize antes de tentar novamente.');
  updateRoutineSnapshot(snapshot);const confirmed=snapshot.routines.find(r=>r.id===id);
  if(!confirmed||(Object.hasOwn(changes,'enabled')&&confirmed.enabled!==changes.enabled)||(changes.name&&confirmed.name!==changes.name)||(changes.schedule&&(confirmed.schedule?.expression!==changes.schedule.expression||confirmed.schedule?.timezone!==changes.schedule.timezone)))throw new Error('O estado retornado não confirma a alteração solicitada. Confira a rotina antes de tentar novamente.');
  setRoutineAction(actions,id,{phase:'success',message:changes.enabled===true?'Rotina ativada. Estado confirmado no Hermes.':changes.enabled===false?'Rotina pausada. Estado confirmado no Hermes.':'Alterações salvas e confirmadas no Hermes.'});
 }catch(e){
  if(!sameContext())return;
  if(e.status===401){await loseSession();return}
  if(e.status===409){
   setRoutineAction(actions,id,{phase:'conflict',message:'Esta rotina mudou desde a consulta. O estado foi atualizado; confira antes de tentar novamente.'});
   try{const snapshot=await get(agentURL('routines',currentAgent,currentOrg));if(!sameContext())return;if(!Array.isArray(snapshot.routines)||!profileMatches(snapshot,agentIdentity(currentAgent,agents).profileId))throw new Error();updateRoutineSnapshot(snapshot)}catch(readError){if(!sameContext())return;if(readError.status===401){await loseSession();return}setRoutineAction(actions,id,{phase:'error',message:'Esta rotina mudou. Não foi possível consultar a versão atual; use Atualizar antes de tentar novamente.'})}
  }else setRoutineAction(actions,id,{phase:'error',message:failure(e)+' O estado exibido é o último confirmado. Use Atualizar para conferir.'});
 }finally{if(sameContext()){refresh.disabled=hasPendingActions();render()}}
}

function renderUnavailable(title,message){content.innerHTML=heading(title,'Não foi possível consultar esta área.')+`<section class="card live-panel"><p role="alert">${esc(message||'Resposta do serviço incompleta.')}</p><button class="btn btn-secondary" data-retry ${hasPendingActions()?'disabled':''}>${hasPendingActions()?'Aguarde a alteração em andamento':'Tentar novamente'}</button></section>`;content.querySelector('[data-retry]').onclick=load}
// This renderer only creates escaped text and a small set of structural elements.
// Source HTML, image markup and executable links are never interpreted.
function inlineText(text){
 return esc(String(text)).replace(/`([^`]+)`/g,'<code>$1</code>').replace(/\*\*([^*]+)\*\*/g,'<strong>$1</strong>').replace(/__([^_]+)__/g,'<strong>$1</strong>').replace(/\[([^\]]+)\]\(([^)]+)\)/g,'$1');
}
function readableBody(body){
 const lines=String(body||'').replace(/^\uFEFF/,'').replace(/^---\s*\n[\s\S]*?\n---\s*(?:\n|$)/,'').split(/\r?\n/);let out='',i=0;
 const tableCells=line=>line.trim().replace(/^\||\|$/g,'').split('|').map(cell=>cell.trim());
 while(i<lines.length){
  const line=lines[i].trim();if(!line){i++;continue}
  if(/^```|^~~~/.test(line)){const fence=line.slice(0,3),code=[];i++;while(i<lines.length&&!lines[i].trim().startsWith(fence))code.push(lines[i++]);i++;out+=`<pre><code>${esc(code.join('\n'))}</code></pre>`;continue}
  if(line.includes('|')&&i+1<lines.length&&/^\s*\|?\s*:?-{3,}/.test(lines[i+1])){const head=tableCells(lines[i]);i+=2;const rows=[];while(i<lines.length&&lines[i].includes('|')&&lines[i].trim())rows.push(tableCells(lines[i++]));out+=`<div class="live-table-wrap"><table><thead><tr>${head.map(v=>`<th>${inlineText(v)}</th>`).join('')}</tr></thead><tbody>${rows.map(row=>`<tr>${head.map((_,n)=>`<td>${inlineText(row[n]||'')}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;continue}
  const heading=line.match(/^#{1,6}\s+(.+?)\s*#*$/);if(heading){out+=`<h4>${inlineText(heading[1])}</h4>`;i++;continue}
  if(/^([-*_])\1{2,}$/.test(line)){i++;continue}
  const list=line.match(/^([-+*]|\d+[.)])\s+(.+)/);if(list){const ordered=/^\d/.test(list[1]),items=[];while(i<lines.length){const m=lines[i].trim().match(/^([-+*]|\d+[.)])\s+(.+)/);if(!m||/^\d/.test(m[1])!==ordered)break;items.push(`<li>${inlineText(m[2].replace(/^\[[ xX]\]\s*/,''))}</li>`);i++}const tag=ordered?'ol':'ul',start=ordered?` start="${Number.parseInt(list[1],10)}"`:'';out+=`<${tag}${start}>${items.join('')}</${tag}>`;continue}
  const paragraph=[];while(i<lines.length&&lines[i].trim()){if(paragraph.length&&/^(#{1,6}\s|[-+*]\s|\d+[.)]\s|```|~~~)/.test(lines[i].trim()))break;paragraph.push(lines[i++].trim().replace(/^>\s?/,''))}out+=`<p>${inlineText(paragraph.join(' '))}</p>`;
 }
 return out||'<p>Sem instruções adicionais disponíveis.</p>';
}
function renderProcesses(target=content){
 if(!data?.processes||!Array.isArray(data.processes.processes)){if(target===content)renderUnavailable('Skills',data?.processesError);else target.innerHTML=heading('Skills',data?.processesError||'Não foi possível consultar esta área.');return}
 const processes=data.processes.processes,categories=[...new Set(processes.map(p=>p.category||'Geral'))].sort((a,b)=>a.localeCompare(b,'pt-BR'));
 const partial=['partial','unavailable'].includes(data.processes.coverage);
 target.innerHTML=heading('Skills','Instruções disponíveis para o agente. As rotinas definem quando ele trabalha.')+`${partial?`<section class="card live-coverage-notice" role="status"><h3>Inventário de Skills parcial</h3><p>${esc(data.processes.coverage_label||'O Hermes não confirmou todas as Skills deste perfil.')}${Number(data.processes.omitted)>0?' '+esc(String(data.processes.omitted))+' Skill(s) omitida(s) nesta consulta.':''}${Number(data.processes.details_omitted)>0?' Detalhes de '+esc(String(data.processes.details_omitted))+' Skill(s) não disponíveis.':''}</p></section>`:''}<div class="toolbar"><label class="search-field"><input id="process-search" type="search" placeholder="Buscar Skill..." aria-label="Buscar Skill"></label><select class="filter-select" id="process-category" aria-label="Categoria do processo"><option value="all">Todas as categorias</option>${categories.map(c=>`<option value="${esc(c)}">${esc(c)}</option>`).join('')}</select></div><p class="section-summary" id="process-count"></p><div id="process-content"></div><p class="live-note">${esc(data.processes.coverage_label||'Processos do perfil vinculado a este agente')} · Consulta em ${esc(fmt(data.processes.observed_at))}. A presença de um processo não confirma sua execução. A edição ainda não está disponível.</p>`;
 const search=target.querySelector('#process-search'),category=target.querySelector('#process-category');search.value=processQuery;category.value=processCategory;search.oninput=()=>{processQuery=search.value;renderProcessList(target)};category.onchange=()=>{processCategory=category.value;selectedProcess='';renderProcessList(target)};renderProcessList(target);
}
function renderProcessList(target=content){
 const items=data.processes.processes.filter(p=>`${p.name} ${p.source_identifier||''} ${p.description||''} ${p.category||''}`.toLocaleLowerCase('pt-BR').includes(processQuery.toLocaleLowerCase('pt-BR'))&&(processCategory==='all'||(p.category||'Geral')===processCategory));
 const availability=process=>process.availability==='disabled'||process.enabled===false?'Desativada':process.availability==='unknown'||process.enabled!==true?'Ativação não informada':'Ativada na configuração';
 target.querySelector('#process-count').textContent=`${items.length} ${items.length===1?'Skill exibida':'Skills exibidas'}`;
 const selected=items.find(p=>p.id===selectedProcess);
 target.querySelector('#process-content').innerHTML=selected?`<article class="card live-process-detail"><button class="text-link" id="process-back">← Voltar aos processos</button><div class="live-process-header"><span class="badge badge-gray">${esc(selected.category||'Geral')}</span><span class="badge ${availability(selected)==='Desativada'?'badge-amber':'badge-gray'}">${availability(selected)}</span><h3>${esc(selected.name)}</h3>${selected.source_identifier?`<p class="live-note">Identificador no Hermes: ${esc(selected.source_identifier)}</p>`:''}${selected.description?`<p>${esc(selected.description)}</p>`:''}<small>${esc(availability(selected)==='Desativada'?'Indisponível para novas consultas do agente':availability(selected)==='Ativada na configuração'?'Ativada na configuração; a disponibilidade no agente e nos canais não foi confirmada.':'Instruções disponíveis · ativação não informada')}</small>${Array.isArray(selected.platform_restrictions)&&selected.platform_restrictions.length?`<p class="live-process-restriction">Disponibilidade restrita nos canais: ${esc(selected.platform_restrictions.map(value=>({whatsapp:'WhatsApp',telegram:'Telegram',slack:'Slack',discord:'Discord',email:'E-mail',cli:'Terminal'}[value]||value)).join(', '))}.</p>`:''}</div>${processUsage(selected)}<div class="live-readable">${Array.isArray(selected.sections)&&selected.sections.length?selected.sections.map(section=>`<section>${section.title?`<h3>${esc(section.title)}</h3>`:''}${readableBody(section.body)}</section>`).join(''):'<p>As instruções deste processo não estão disponíveis para consulta.</p>'}</div></article>`:items.length?`<div class="live-process-grid">${items.map(p=>`<button type="button" class="card live-process-card" data-process="${esc(p.id)}"><span class="badge badge-gray">${esc(p.category||'Geral')}</span><span class="badge ${availability(p)==='Desativada'?'badge-amber':'badge-gray'}">${availability(p)}</span><h3>${esc(p.name)}</h3><p>${esc(p.description||'Veja as instruções deste processo.')}</p><span class="text-link">Ler processo →</span></button>`).join('')}</div>`:`<section class="card empty-state"><h3>Nenhuma Skill encontrada</h3><p>${['partial','unavailable'].includes(data.processes.coverage)?'O inventário é parcial; a ausência de resultados não confirma que não existam outras Skills.':'Não há Skills para esta busca ou categoria.'}</p></section>`;
 target.querySelectorAll('[data-process]').forEach(button=>button.onclick=()=>{selectedProcess=button.dataset.process;renderProcessList(target);target.querySelector('#process-back').focus()});const back=target.querySelector('#process-back');if(back)back.onclick=()=>{const previous=selectedProcess;selectedProcess='';renderProcessList(target);[...target.querySelectorAll('[data-process]')].find(el=>el.dataset.process===previous)?.focus()};
}
function hasPendingActions(){return panelMutationBusy||organizationSettingsView?.busy?.()||assistantConsentView?.busy()||integrationsView?.busy()||whatsappAccessView?.busy()||[...routineActions.values(),...memoryActions.values()].some(action=>action.phase==='pending')}
function memoryActivationNotice(memory){
 const activation=memory?.activation||{},memoryState=activation.memory,profileState=activation.profile;
 const memoryLabel=memoryState==='enabled'?'Memória ativada na configuração':memoryState==='disabled'?'Memória desativada na configuração':'Ativação da memória não confirmada';
 const profileLabel=profileState==='enabled'?'Perfil ativado na configuração':profileState==='disabled'?'Perfil desativado na configuração':'Ativação do perfil não confirmada';
 const unknown=!['enabled','disabled'].includes(memoryState)||!['enabled','disabled'].includes(profileState);
 const disabled=memoryState==='disabled'||profileState==='disabled';
 const explanation=unknown?'A Doers não pode afirmar se esta memória é carregada em conversas.':disabled?'A Doers não confirma o carregamento desta memória em conversas enquanto essa configuração estiver desativada.':'Esses sinais de configuração não confirmam o carregamento em toda conversa: o modo e os filtros da conversa podem impedir o uso.';
 return `<section class="card live-coverage-notice live-memory-activation" role="status"><h3>Estado de ativação</h3><p><strong>${esc(memoryLabel)}.</strong> ${esc(profileLabel)}.</p><p>${esc(explanation)}</p></section>`;
}
function memoryPromptNotice(entry){
 if(entry.prompt_state==='sanitized')return 'O filtro do Hermes sinalizou este conteúdo; quando aplicado, ele substitui o conteúdo no contexto.';
 if(entry.prompt_state==='disabled')return 'Este conteúdo está desativado pela configuração consultada.';
 if(entry.prompt_state==='eligible')return 'Elegível pela configuração e pelo filtro consultados; isso não confirma carregamento em uma conversa.';
 return entry.prompt_state==='unknown'?'O Hermes não confirmou a elegibilidade deste conteúdo na consulta.':'';
}
function renderMemory(){
 if(!data.memory||!Array.isArray(data.memory.entries)){renderUnavailable('Memória',data.memoryError);return}
 const recent=[...memoryActions.values()].at(-1);
 const canEdit=data.memory.capabilities?.edit===true;
 const editNotice=canEdit?'':'Edição indisponível para este item, seu acesso ou o runtime atual.';
 content.innerHTML=heading('Memória','Consulte e corrija as informações que o agente pode usar em novas conversas.')+`<p class="live-note live-memory-guidance">Alterações confirmadas ficam disponíveis para novas sessões. Conversas em andamento podem manter a memória anterior até a atualização do contexto. Apenas itens existentes podem ser editados.</p>${memoryActivationNotice(data.memory)}${recent?`<p class="live-action-message live-action-${esc(recent.phase)}" role="status">${esc(recent.message)}</p>`:''}<div class="live-memory-list">${data.memory.entries.length?data.memory.entries.map(entry=>{
  const blockReason=entry.edit_reason==='duplicate'?'Edição bloqueada para preservar conteúdo duplicado.':entry.edit_reason==='format'?'Edição bloqueada para preservar a formatação deste conteúdo.':'';
  const pending=memoryActions.get(entry.id)?.phase==='pending',allowed=canEdit&&entry.editable===true&&!blockReason,entryNotices=[memoryPromptNotice(entry),blockReason].filter(Boolean);
  return `<section class="card live-memory-entry"><span class="badge badge-gray">${entry.section==='profile'?'Perfil do usuário':'Memória do agente'}</span><h3>${esc(entry.title||'Informação guardada')}</h3><p>${esc(entry.text)}</p>${entryNotices.map(notice=>`<p class="live-note">${esc(notice)}</p>`).join('')}<button type="button" class="text-link" data-talk-kind="memory" data-talk-id="${esc(entry.id)}">Conversar sobre esta informação →</button>${allowed?`<details class="live-edit-form" ${pending?'open':''}><summary>Editar informação</summary><form data-edit-memory="${esc(entry.id)}"><label class="field">Informação<textarea name="text" rows="5" maxlength="12000" required ${pending?'disabled':''}>${esc(memoryActions.get(entry.id)?.draft??entry.text)}</textarea><small>Até 12.000 caracteres. A informação deve continuar completa e compreensível.</small></label><p class="field-error" role="status"></p><button class="btn btn-secondary" type="submit" ${pending?'disabled':''}>${pending?'Confirmando alteração…':'Salvar informação'}</button></form></details>`:`<span class="live-note">${esc(blockReason||editNotice)}</span>`}</section>`;
 }).join(''):'<section class="card empty-state"><h3>Nenhuma memória disponível</h3><p>O perfil não forneceu informações para consulta.</p></section>'}</div><p class="live-note">Memória do perfil vinculado ao agente · Consulta em ${esc(fmt(data.memory.observed_at))}.${Number(data.memory.omitted)>0?' Alguns itens não estão disponíveis para consulta.':''} Inclusão e remoção ainda não estão disponíveis por esta tela.</p>`;
 content.querySelectorAll('[data-edit-memory]').forEach(form=>form.onsubmit=event=>{
  event.preventDefault();if(!form.reportValidity())return;const entry=data.memory.entries.find(item=>item.id===form.dataset.editMemory);if(!entry)return;const text=form.elements.text.value.trim(),message=form.querySelector('.field-error');
  if(!text){message.textContent='Informe o texto da memória.';return}if(text===entry.text){message.textContent='Nenhuma alteração para salvar.';return}if(text.includes('\u0000')||text.includes('\n§\n')){message.textContent='O texto contém um separador reservado. Remova-o para salvar.';return}mutateMemory(entry,text);
 });
}
async function mutateMemory(entry,text){
 if(data.memory.capabilities?.edit!==true||entry.editable!==true||memoryActions.get(entry.id)?.phase==='pending')return;
 const context=contextId,currentAgent=agentId,currentOrg=organizationId,version=authVersion,actions=memoryActions;
 const sameContext=()=>context===contextId&&currentAgent===agentId&&currentOrg===organizationId&&version===authVersion&&actions===memoryActions;
 const validateSnapshot=snapshot=>{const expectedProfile=agentIdentity(currentAgent,agents).profileId;if(!Array.isArray(snapshot?.entries))throw new Error('A alteração foi enviada, mas a memória não pôde ser consultada.');if((snapshot.profile_id&&snapshot.profile_id!==expectedProfile)||(expectedProfile!=='default'&&!snapshot.profile_id))throw new Error('O serviço não confirmou a memória do perfil atual.');return snapshot};
 const setState=(phase,message)=>{actions.delete(entry.id);actions.set(entry.id,{phase,message,...(phase==='success'?{}:{draft:text})})};
 setState('pending','Aguardando a confirmação do Hermes. A informação atual permanece exibida.');refresh.disabled=true;renderMemory();
 try{
  await api(agentURL('memory/'+encodeURIComponent(entry.id),currentAgent,currentOrg),{method:'PATCH',body:{text,revision:entry.revision,idempotency_key:crypto.randomUUID()}});
  if(!sameContext())return;
  const snapshot=await get(agentURL('memory',currentAgent,currentOrg));if(!sameContext())return;
  validateSnapshot(snapshot);data.memory=snapshot;
  if(!snapshot.entries.some(item=>item.section===entry.section&&item.text===text)||snapshot.entries.some(item=>item.id===entry.id&&item.text!==text))throw new Error('A consulta retornada não confirma a alteração solicitada.');
  setState('success','Informação salva e confirmada no Hermes. O carregamento em cada conversa depende do modo e dos filtros.');
 }catch(e){
  if(!sameContext())return;if(e.status===401){await loseSession();return}
  if(e?.code==='pending_command'){
   setState('indeterminate','O Hermes ainda não confirmou esta alteração. O resultado é indeterminado; use Atualizar antes de editar novamente.');
  }else if(e?.code==='memory_ambiguous'||e?.code==='memory_format'){
   setState('error',failure(e)+' A edição foi bloqueada para preservar o conteúdo exibido. Use Atualizar para conferir.');
  }else if(e.status===409){
   setState('conflict','Esta memória mudou desde a consulta. Conferindo a versão atual…');
   try{const snapshot=await get(agentURL('memory',currentAgent,currentOrg));if(!sameContext())return;validateSnapshot(snapshot);data.memory=snapshot;setState('conflict','Esta memória mudou desde a consulta. A versão atual foi carregada; confira antes de editar novamente.')}catch(readError){if(!sameContext())return;if(readError.status===401){await loseSession();return}setState('error','Esta memória mudou, mas a versão atual não pôde ser consultada. Use Atualizar antes de tentar novamente.')}
  }else setState('error',failure(e)+' O texto exibido é o último confirmado. Use Atualizar para conferir.');
 }finally{if(sameContext()){refresh.disabled=hasPendingActions();render()}}
}

function disposeProvider(){providerView?.destroy();providerView=null}
function disposeIntegrations(){integrationsView?.destroy();integrationsView=null;whatsappAccessView?.destroy();whatsappAccessView=null;integrationsKey='';}
function disposeSupabaseMcp(){supabaseMcpView?.destroy();supabaseMcpView=null;}
function disposeOrganizationSettings(){organizationSettingsView?.destroy();organizationSettingsView=null;organizationSettingsKey='';}
function disposeAssistantConsent(){assistantConsentView?.destroy();assistantConsentView=null;assistantConsentKey='';}
function pinConsentRoute(){
 const url=new URL(location.href),handle=assistantConsentRoute(url.href)?.requestId;
 if(!url.searchParams.has('assistant_request')&&!url.searchParams.has('request_id'))return;
 url.searchParams.delete('assistant_request');url.searchParams.delete('request_id');
 url.hash='assistant-consent'+(handle?'?'+new URLSearchParams({request_id:handle}):'');
 history.replaceState(history.state,'',url.pathname+url.search+url.hash);
}
function renderAssistantConsent(){
 const capture=assistantConsentRoute(location.href),actor=user;
 if(!capture)return;
 const key=actor.id+'/'+capture.requestId;
 if(assistantConsentKey===key)return;
 disposeAssistantConsent();
 assistantConsentKey=key;
 assistantConsentView=mountAssistantConsent(content,{
  requestId:capture.requestId,actor,organizations,request:api,onSessionExpired:loseSession,
  loadProfiles:async(org,options)=>{
   const result=await api('/api/assistant-connections/targets?'+new URLSearchParams({organization_id:org}),options);
   if(result?.organization_id!==org||!Array.isArray(result.agents)||
      result.agents.some(row=>typeof row?.agent_id!=='string'||typeof row.profile_id!=='string'||typeof row.name!=='string')){
    throw new Error('Resposta de outra organização');
   }
   const pending=Array.isArray(result.pending_containers)?
    result.pending_containers.filter(row=>typeof row?.name==='string').map(row=>row.name):[];
   return {pending,profiles:result.agents.map(row=>{
    const duplicate=result.agents.some(other=>other!==row&&other.name===row.name);
    return {...row,description:duplicate?(row.profile_id==='default'?row.agent_id:row.profile_id+' · '+row.agent_id):''};
   }),incomplete:result.incomplete===true};
  },
  onExit:()=>{location.hash='organization/integrations';},
  onRedirect:url=>location.replace(url),
 });
}
function renderOrganizationSettings(){
 const org=organizations.find(o=>o.id===organizationId),actor=user,tab=organizationTab();
 if(!org)return;
 const key=org.id+'/'+actor.id+'/'+tab;
 if(organizationSettingsKey===key)return;
 const currentTab=document.activeElement?.matches('.org-settings-tabs a');
 disposeOrganizationSettings();organizationSettingsKey=key;
 content.innerHTML=`<div class="org-settings-page">
   <h1>Configurações da organização</h1>
   <nav class="org-settings-tabs" aria-label="Configurações da organização">
     <a href="#organization" ${tab==='general'?'aria-current="page"':''}>Geral</a>
     <a href="#organization/integrations" ${tab==='integrations'?'aria-current="page"':''}>Integrações</a>
   </nav>
   <div id="organization-settings-root"></div>
  </div>`;
 const root=content.querySelector('#organization-settings-root');
 if(currentTab)content.querySelector('.org-settings-tabs [aria-current]').focus({preventScroll:true});
 if(tab==='integrations'){
  organizationSettingsView=mountOrganizationIntegrations(root,{organization:org,agents,actor,request:api,
   onSessionExpired:loseSession,onOpenTool:openOrganizationTool});
  return;
 }
 root.className='card live-panel';
 if(org.role!=='owner'){root.textContent='Somente o titular pode alterar a foto e o nome da organização.';return}
 const destroy=mountOrganizationSettings(root,{organization:org,request:api,onSaved:updated=>{
  if(user?.id!==actor.id||organizationId!==updated.id)return;
  organizations=organizations.map(item=>item.id===updated.id?{...item,...updated}:item);shell();
 }});
 organizationSettingsView={destroy};
}
function openOrganizationTool(id,entry){
 if(!agents.some(agent=>agent.id===id)||hasPendingActions())return;
 if(agentId!==id){
  contextId++;agentId=id;clearData();shell();
 }
 initialTool={organizationId,agentId,entry};
 location.hash='integrations';
}
function renderTenantConnections(){
 const org=organizationId,id=agentId,identity=agentIdentity(id,agents),key=org+'/'+id+'/'+page();
 if(integrationsView&&integrationsKey===key)return;
 disposeIntegrations();integrationsKey=key;
 const channels=page()==='connections';
 const profile=catalogProfiles[identity.parentId]?.find(item=>item.id===identity.profileId);
 const preferredToolkits=profile?.creation_preset?.composio_toolkits||[];
 const entry=!channels&&initialTool?.organizationId===org&&initialTool?.agentId===id?initialTool.entry:null;
 initialTool=null;
 const title=heading(channels?'Canais':'Integrações',channels?'Gerencie a conexão e o acesso do Steve pelo WhatsApp.':'Conecte os serviços que você quer usar com este agente.');
 const integrationsRoot='<div id="tenant-integrations-root"></div>';
 content.innerHTML=channels
  ? '<div class="channels-page">'+title+integrationsRoot+'<div id="whatsapp-access-root"></div></div>'
  : title+integrationsRoot;
 if(channels&&currentRole()==='owner') {
  whatsappAccessView=mountWhatsAppAccess(content.querySelector('#whatsapp-access-root'),{
   api,url:agentResourceURL('whatsapp/access',id,org,agents,true),
   organizationId:org,agentId:identity.parentId,profileId:identity.profileId,
   connection:null,onSessionExpired:loseSession,
  });
 }
 const access=whatsappAccessView;
 integrationsView=mountTenantIntegrations(content.querySelector('#tenant-integrations-root'),{api,url:suffix=>agentIntegrationURL(suffix,id,org,agents),taskManagerUrl:()=>agentResourceURL('task-manager',id,org,agents,true),organizationId:org,agentId:identity.parentId,profileId:identity.profileId,readOnly:!['owner','operator'].includes(currentRole()),owner:currentRole()==='owner',mode:channels?'channels':'tools',preferredToolkits,entry,slackActorBinding:!channels,onSessionExpired:loseSession,onAskAgent:openAgentConversation,onHelp:(details,options)=>talkAbout(details,{suggestion:details?.suggestions[0],focusComposer:true,...options}),onContextChange:()=>queueMicrotask(syncPanelAssistant),onChannelState:state=>access?.setConnection(state)});
}
function renderIntelligence(){
 content.innerHTML='<a class="text-link provider-back" href="#team">← Configurações do agente</a>'+heading('IA e modelo','Configure o provedor e o modelo padrão deste agente.')+'<div class="live-connections"><div id="provider-root"></div></div>';
 const role=organizations.find(o=>o.id===organizationId)?.role||data.runtime?.role;
 providerView=mountProvider(content.querySelector('#provider-root'),{api,url:resource=>agentURL('provider'+resource),profileId:agentIdentity(agentId,agents).profileId,readOnly:!isSaas()||role==='viewer',onSessionExpired:loseSession});
}
function renderConnections(){
 const channels=Array.isArray(data.runtime?.connections)?data.runtime.connections:null;
 const labels={connected:'Conectado',observed:'Sinal recente',disconnected:'Desconectado',unknown:'Não verificado'};
 content.innerHTML=heading('Conexões','Acompanhe os canais e as ferramentas do seu agente.')+`<div class="live-connections"><section class="card live-panel"><div class="live-connection-title"><h3>Ferramentas de trabalho</h3><span class="badge badge-gray">Gerenciadas pela Doers</span></div><p>As ferramentas deste agente são preparadas com a sua equipe. O catálogo de conexões pelo painel está em desenvolvimento.</p><a class="text-link" href="#intelligence">Configurar provedor de IA →</a></section>${channels?channels.length?channels.map(c=>`<section class="card live-panel"><div class="live-connection-title"><h3>${esc(c.label||c.kind||'Conexão')}</h3><span class="badge badge-${c.status==='connected'?'green':'gray'}">${esc(labels[c.status]||'Não verificado')}</span></div><p>${esc(c.detail||'Sem detalhes adicionais disponíveis.')}</p></section>`).join(''):'<section class="card live-panel"><h3>Nenhuma conexão informada</h3><p>O ambiente não forneceu canais para esta consulta.</p></section>':'<section class="card live-panel"><h3>Canais indisponíveis</h3><p role="status">'+esc(data.runtimeError||'O ambiente ainda não informou os canais deste agente.')+'</p></section>'}</div>${data.runtime?.observed_at?`<p class="live-note">Consulta em ${esc(fmt(data.runtime.observed_at))}. Configuração cadastrada não confirma conexão ativa nem entrega de mensagens.</p>`:''}`;
}
window.addEventListener('hashchange',()=>{panelItemContext=null;closeAccount();document.dispatchEvent(new CustomEvent('doers:picker-open',{detail:'navigation'}));if(!authBusy){if(['connections','intelligence'].includes(page())&&error)void load();else render()}});
refresh.onclick=()=>isCommunications(page())?communications?.view?.refresh():page()==='organization'&&organizationSettingsView?.refresh?organizationSettingsView.refresh():['connections','integrations'].includes(page())?Promise.all([integrationsView?.refresh(),supabaseMcpView?.refresh()]):page()==='office'?loadOfficeData(true):page()==='work'?workView?.refresh():load();
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&page()==='office'&&officeView&&!officeBusy)void loadOfficeData()});
document.querySelector('#mobile-menu').onclick=()=>{sidebar.classList.add('open');sidebar.setAttribute('role','dialog');sidebar.setAttribute('aria-modal','true');sidebar.setAttribute('aria-label','Navegação da plataforma');content.inert=true;document.querySelector('#mobile-menu').setAttribute('aria-expanded','true');document.querySelector('#sidebar-toggle').focus({preventScroll:true})};
document.querySelector('#mobile-shade').onclick=()=>{closeMobileNavigation();setOfficeNavigation(false)};
document.querySelector('#office-navigation-close').onclick=()=>setOfficeNavigation(false);
document.querySelector('#sign-out').onclick=logout;
function closeMobileNavigation(){const wasOpen=sidebar.classList.contains('open');sidebar.classList.remove('open');document.querySelector('#mobile-menu').setAttribute('aria-expanded','false');if(!document.body.classList.contains('office-nav-open')){content.inert=false;sidebar.removeAttribute('role');sidebar.removeAttribute('aria-modal');sidebar.removeAttribute('aria-label')}if(wasOpen)document.querySelector('#mobile-menu').focus({preventScroll:true})}
function setSidebarCollapsed(collapsed){document.body.classList.toggle('sidebar-collapsed',collapsed);const button=document.querySelector('#sidebar-toggle');button.setAttribute('aria-expanded',String(!collapsed));button.setAttribute('aria-label',collapsed?'Expandir lateral':'Recolher lateral');button.title=collapsed?'Expandir lateral':'Recolher lateral'}
try{setSidebarCollapsed(localStorage.getItem('doers-sidebar-collapsed')==='true')}catch{}
document.querySelector('#sidebar-toggle').onclick=()=>{
 document.dispatchEvent(new CustomEvent('doers:picker-open',{detail:'navigation'}));closeAccount();
 if(matchMedia('(max-width:760px)').matches){closeMobileNavigation();return}
 const collapsed=!document.body.classList.contains('sidebar-collapsed');setSidebarCollapsed(collapsed);try{localStorage.setItem('doers-sidebar-collapsed',String(collapsed))}catch{}
};
document.querySelectorAll('.agent-nav [data-page]').forEach(link=>link.insertAdjacentHTML('afterbegin',icon({overview:'overview',routines:'calendar',processes:'process',memory:'memory',integrations:'plug',connections:'chat'}[link.dataset.page])));
accountToggle.addEventListener('click',()=>{
 if(!accountMenu.hidden){closeAccount();return}
 document.dispatchEvent(new CustomEvent('doers:picker-open',{detail:'account-picker'}));accountMenu.hidden=false;accountToggle.setAttribute('aria-expanded','true');
 const rect=accountToggle.getBoundingClientRect(),width=Math.min(288,innerWidth-24);
 accountMenu.style.width=width+'px';accountMenu.style.left=Math.min(Math.max(12,rect.left),innerWidth-width-12)+'px';
 accountMenu.style.setProperty('--account-menu-bottom',Math.max(12,innerHeight-rect.top+6)+'px');
 accountAppearanceToggle.focus();
});
accountAppearanceToggle.addEventListener('click',()=>setAccountAppearanceOpen(accountAppearanceOptions.hidden));
accountPicker.addEventListener('keydown',event=>{
 if(event.key!=='Escape'||accountMenu.hidden)return;
 event.preventDefault();
 event.stopPropagation();
 if(accountAppearanceOptions.hidden){closeAccount(true);return}
 accountAppearanceToggle.focus();
 setAccountAppearanceOpen(false);
});
accountPicker.addEventListener('focusout',event=>{
 // A tap on a radio label can blur the button before forwarding the click.
 if(event.relatedTarget&&!accountPicker.contains(event.relatedTarget))closeAccount();
});
document.addEventListener('click',event=>{if(!accountPicker.contains(event.target))closeAccount()});
document.addEventListener('doers:picker-open',event=>{if(event.detail!=='account-picker')closeAccount()});
window.addEventListener('resize',()=>{closeAccount();if(innerWidth>760&&sidebar.classList.contains('open'))closeMobileNavigation()});
sidebar.addEventListener('click',e=>{if(e.target.closest('a')){closeMobileNavigation();setOfficeNavigation(false)}});
document.addEventListener('keydown',e=>{
 const officeNav=document.body.classList.contains('office-nav-open'),mobileNav=sidebar.classList.contains('open')&&matchMedia('(max-width:760px)').matches;
 if(!officeNav&&!mobileNav)return;
 if(e.key==='Escape'){e.preventDefault();e.stopPropagation();if(officeNav)setOfficeNavigation(false);else closeMobileNavigation();return}
 if(e.key!=='Tab')return;
 const targets=Array.from(sidebar.querySelectorAll('a[href],button:not(:disabled),select:not(:disabled),input:not(:disabled),[tabindex="0"]')).filter(el=>el.getClientRects().length&&!el.closest('[hidden]'));
 const first=targets[0],last=targets[targets.length-1];if(!first)return;
 if(!sidebar.contains(document.activeElement)){e.preventDefault();(e.shiftKey?last:first).focus()}else if(e.shiftKey&&document.activeElement===first){e.preventDefault();last.focus()}else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first.focus()}
});
boot();

function disposeWork(){workTransfer=null;workEpoch++;workView?.destroy();workView=null;workKey='';}
function disposeContext(){contextChat?.destroy();contextChat=null;contextChatKey='';contextHost.innerHTML='';}
const currentRole=()=>organizations.find(o=>o.id===organizationId)?.role;
async function authorizedProfiles(){
 const key=organizationId+'/'+agentId,ticket=contextId,org=organizationId,id=agentId;
 if(profileCache?.key===key)return profileCache.profiles;
 try{const value=await get(agentURL('office',id,org));if(ticket!==contextId||org!==organizationId||id!==agentId)return [];
 const profiles=Array.isArray(value.profiles)?value.profiles:[];profileCache={key,profiles};return profiles;
 }catch(e){if(ticket===contextId&&e.status===401)await loseSession();return [];}
}
function mountScopedWork(host,profiles,{embedded=false,taskManager='unavailable'}={}){
 const epoch=workEpoch,ticket=contextId,org=organizationId,id=agentId,scopedActor=user?.id;
 const isCurrent=()=>epoch===workEpoch&&ticket===contextId&&org===organizationId&&id===agentId&&user?.id===scopedActor;
 const scopedApi=async(url,opts={})=>{if(!isCurrent())throw new DOMException('O espaço mudou.','AbortError');const result=await api(url,{...opts,isCurrent,expectedActor:scopedActor});if(!isCurrent())throw new DOMException('O espaço mudou.','AbortError');return result;};
 const workURL=resource=>{
  const [path,query,...extra]=String(resource).split('?');
  if(extra.length)throw new Error('Consulta da tarefa inválida.');
  const target=new URL(agentURL('work'+path,id,org),location.origin),params=new URLSearchParams(query||'');
  for(const [key,value] of params){if(!['limit','offset','inline','agent_offset'].includes(key))throw new Error('Consulta da tarefa inválida.');target.searchParams.set(key,value);}
  return target.pathname+target.search;
 };
 const requestFile=async(path,{signal}={})=>{
  if(typeof path!=='string'||!(/^\/[\da-f-]{36}\/(?:attachments|files)\/[\da-f-]{36}\/content(?:\?inline=true)?$/.test(path)||
    /^\/workspace-pages\/[\da-f-]{36}\/files\/[\da-f-]{36}\/content(?:\?inline=true)?$/.test(path)))throw new Error('Arquivo inválido.');
  const current=()=>epoch===workEpoch&&ticket===contextId&&org===organizationId&&id===agentId&&user?.id===scopedActor&&!signal?.aborted;
  if(!current())throw new DOMException('O espaço mudou.','AbortError');
  const session=await auth.auth.getSession();
  if(session.error||!session.data.session)throw Object.assign(new Error('Sua sessão expirou. Entre novamente.'),{status:401});
  if(!current()||session.data.session.user?.id!==scopedActor)throw new DOMException('O espaço mudou.','AbortError');
  const response=await fetch(workURL(path),{headers:{'X-Doers-Client':'panel',Authorization:'Bearer '+session.data.session.access_token},cache:'no-store',signal});
  if(!current())throw new DOMException('O espaço mudou.','AbortError');
  if(!response.ok){let message='Não foi possível abrir a entrega.';try{message=(await response.json())?.detail?.message||message}catch{}throw Object.assign(new Error(message),{status:response.status});}
  if(Number(response.headers.get('Content-Length'))>20*1024*1024)throw new Error('O arquivo excede o limite de visualização.');
  const blob=await response.blob();
  if(!current())throw new DOMException('O espaço mudou.','AbortError');
  if(blob.size>20*1024*1024)throw new Error('O arquivo excede o limite de visualização.');
  return blob;
 };
 const role=currentRole(), parentId=agentIdentity(id,agents).parentId;
 const migrationScope=!embedded&&org==='f962982e-bb37-4799-9313-237e7f0a62fa'&&
  parentId==='ba3b1d33-14d9-4b60-b155-5f915c1dc08c'&&['owner','operator'].includes(role)
  ? {organizationId:org,agentId:parentId,actorId:scopedActor,organizationName:'Doers',agentName:'Steve',role}:null;
 return mountWork(host,{embedded,migrationScope,taskManager,onWorkspaceLocationChange:writeWorkspaceLocation,storageScope:user.id+'/'+org+'/'+id,actorId:user.id,loadMembers:(offset=0)=>scopedApi(workURL('/members?agent_offset='+offset)),onContextChange:()=>queueMicrotask(syncPanelAssistant),api:async(...args)=>{const result=await scopedApi(...args);if(epoch===workEpoch&&ticket===contextId&&Array.isArray(result?.work_items)){workSummary=result;syncPanelAssistant();}return result;},requestFile,url:workURL,profiles,readOnly:!['owner','operator'].includes(role),onOpenConversation:openFullConversation,onSessionExpired:loseSession,onHelp:()=>{syncPanelAssistant();panelAssistant?.open(panelPageContext());}});
}
async function readTaskManagerPolicy(org=organizationId,id=agentId){
 const identity=agentIdentity(id,agents),result=await get(agentResourceURL('task-manager',id,org,agents,true));
 if(!result||result.organization_id!==org||result.agent_id!==identity.parentId||result.profile_id!==identity.profileId||
    !['doers','notion'].includes(result.manager)||!Number.isInteger(result.revision)||result.revision<0||
    typeof result.read_only!=='boolean'||typeof result.notion_ready!=='boolean'||typeof result.runtime_ready!=='boolean')throw Error('O serviço não confirmou o gestor de tarefas deste agente.');
 if(result.manager==='notion'&&(!result.notion_ready||!result.runtime_ready))throw Error('O Notion ainda não está pronto para gerir tarefas deste agente.');
 return result.manager;
}
async function renderWorkArea(){
 document.querySelector('.agent-heading').hidden=true;
 const key=organizationId+'/'+agentId;
 const syncLocation=()=>{
  const workspace=workspaceLocation();
  workView.showWorkspace(Boolean(workspace),workspace?.[1]||null);
 };
 if(workKey===key&&workView){if(workTransfer){content.replaceChildren(workTransfer);workTransfer=null;workView.setEmbedded(false);workView.setVisible(true);(content.querySelector('.wk-dialog [name=title],.wk-dialog [data-action=close]')||content.querySelector('.wk-toolbar [data-action=new]'))?.focus({preventScroll:true});}syncLocation();return;}
 if(workKey===key)return;
 disposeWork();workKey=key;const epoch=workEpoch,ticket=contextId;
 content.innerHTML='<section class="card empty-state" role="status">Abrindo seu espaço de trabalho…</section>';
 let profiles,taskManager='unavailable';
 try{[profiles,taskManager]=await Promise.all([authorizedProfiles(),readTaskManagerPolicy()]);}
 catch(error){if(error?.status===401){await loseSession();return;}profiles=await authorizedProfiles();}
 if(epoch!==workEpoch||ticket!==contextId||page()!=='work'||!user)return;
 workView=mountScopedWork(content,profiles,{taskManager});
 syncLocation();
 if(workDraft){const draft=workDraft;workDraft=null;workView.openCreate(draft);}
 if(workOpenId){const target=workOpenId;workOpenId=null;void workView.openItem(target);}
}
function disposeOfficeResources(){
 officeResourceEpoch++;officeResource='';
 for(const popup of officeResources.values())popup.destroy();officeResources.clear();
 document.body.classList.remove('office-resource-open');
}
function openOfficeResource(resource,origin){
 if(page()!=='office'||!user||!['work','processes'].includes(resource))return;
 setOfficeNavigation(false,{restoreFocus:false});
 if(officeResource&&officeResource!==resource)officeResources.get(officeResource)?.close({restore:false});
 let popup=officeResources.get(resource);
 if(!popup){
  const ticket=contextId,epoch=officeResourceEpoch;
  popup=mountOfficeResourcePopup({resource,title:resource==='work'?'Tarefas e projetos':'Biblioteca · Processos',onVisibility:visible=>{
   if(resource==='work')workView?.setVisible(visible);
   if(visible)officeResource=resource;else if(officeResource===resource)officeResource='';
   content.inert=visible;document.body.classList.toggle('office-resource-open',visible);syncPanelAssistant();
  },onClose:()=>syncPanelAssistant(),onExpand:()=>{
   // Move the existing Work host, including its rich editor and unsaved draft.
   if(resource==='work'&&workView){workTransfer=popup.body;workTransfer.remove();workTransfer.className='work-page-host';}else if(resource==='work')disposeWork();
   popup.close({restore:false});location.hash=resource;
  }});
  officeResources.set(resource,popup);popup.body.addEventListener('click',()=>queueMicrotask(syncPanelAssistant));
  const current=()=>ticket===contextId&&epoch===officeResourceEpoch&&officeResources.get(resource)===popup&&page()==='office'&&!!user;
  popup.body.innerHTML='<p class="live-note" role="status">Abrindo '+(resource==='work'?'tarefas…':'processos…')+'</p>';
  if(resource==='work'){
   disposeWork();workKey=organizationId+'/'+agentId;const workTicket=workEpoch;
   void Promise.all([authorizedProfiles(),readTaskManagerPolicy()]).then(([profiles,taskManager])=>{
    if(!current()||workTicket!==workEpoch)return;workView=mountScopedWork(popup.body,profiles,{embedded:true,taskManager});workView.setVisible(popup.isOpen());syncPanelAssistant();
   }).catch(async error=>{if(!current()||workTicket!==workEpoch)return;if(error?.status===401){await loseSession();return;}const profiles=await authorizedProfiles();if(!current()||workTicket!==workEpoch)return;workView=mountScopedWork(popup.body,profiles,{embedded:true,taskManager:'unavailable'});workView.setVisible(popup.isOpen());syncPanelAssistant();});
  }else{
   const org=organizationId,id=agentId,expected=agentIdentity(id,agents).profileId;
   const loadProcesses=async()=>{
    popup.body.innerHTML='<p class="live-note" role="status">Abrindo processos…</p>';
    const results=await Promise.allSettled([get(agentURL('processes',id,org)),get(agentURL('routines',id,org))]);if(!current())return;
    try{
     for(const result of results)if(result.status==='rejected'&&result.reason.status===401){await loseSession();return;}
     if(results[0].status==='rejected')throw results[0].reason;
     const processes=results[0].value,routines=results[1].status==='fulfilled'?results[1].value:null;
     if(!Array.isArray(processes?.processes)||expected!=='default'&&(processes.profile_id!==expected||routines&&routines.profile_id!==expected))throw Error('O serviço não confirmou os processos deste agente.');
     data={...data,processes,routines};renderProcesses(popup.body);syncPanelAssistant();
    }catch(error){if(!current())return;popup.body.innerHTML='<p class="live-note" role="alert">'+esc(failure(error))+'</p><button class="btn btn-secondary" data-resource-retry>Tentar novamente</button>';popup.body.querySelector('[data-resource-retry]').onclick=loadProcesses;}
   };void loadProcesses();
  }
 }
 popup.show(origin);syncPanelAssistant();
}

function prepareWork(values={}){workDraft={...values};contextChat?.close();if((page()==='work'||officeResource==='work')&&workView){workView.openCreate(workDraft);workDraft=null;}else location.hash='work';}
function openFullConversation(id){if(typeof id!=='string')return;officeResources.get(officeResource)?.close({restore:false});contextChat?.close();requestedOfficeConversation={id};if(page()==='office'&&officeView){officeView.openConversation?.(id);requestedOfficeConversation=null;}else location.hash='office';}
function openAgentConversation(profileId){
 if(hasPendingActions()||agentIdentity(agentId,agents).profileId!==profileId)return;
 panelAssistant?.close();
 requestedOfficeConversation={profileId};
 location.hash='office';
}
function talkAbout(details,options){
 if(!user||!isSaas())return false;
 syncPanelAssistant();
 if(!panelAssistant)return false;
 const current=panelPageContext();
 panelItemContext=details&&current?{key:current.key,value:details}:null;
 panelAssistant.open(panelPageContext(),options);
 return true;
}

function processUsage(process){
 const identifier=String(process.source_identifier||process.name||'').toLocaleLowerCase('pt-BR');
 const related=(data?.routines?.routines||[]).filter(r=>identifier&&(r.skills||[]).some(v=>String(v).toLocaleLowerCase('pt-BR')===identifier));
 return `<section class="product-usage"><div class="product-usage-heading"><h3>Como usar este processo</h3><button type="button" class="btn btn-secondary" data-talk-kind="process" data-talk-id="${esc(process.id)}">${icon('chat')} Conversar sobre isto</button></div><p>Defina com o assistente as informações necessárias e a entrega esperada antes de começar.</p><div class="product-prompt"><span>PEÇA ASSIM</span><button type="button" data-talk-kind="process" data-talk-id="${esc(process.id)}">Quero usar ${esc(process.name)}. Vamos definir as informações necessárias e a entrega?</button></div>${related.length?`<div class="product-related"><strong>Configurado nas rotinas</strong>${related.map(r=>`<button class="text-link" type="button" data-routine-link="${esc(r.id)}">${esc(r.name)} →</button>`).join('')}</div>`:`<p class="product-note">${!data?.routines?'A consulta de rotinas está indisponível; o vínculo não foi confirmado.':['partial','unavailable'].includes(data.routines.coverage)?'A consulta de rotinas é parcial; o vínculo pode não estar visível.':'Nenhuma rotina vinculada foi identificada na configuração consultada.'}</p>`}<p class="product-note">O vínculo mostra a configuração; o uso em uma execução precisa de confirmação do agente.</p></section>`;
}
function itemContext(kind,id){
 if(kind==='routine'){
  const r=data?.routines?.routines?.find(r=>r.id===id);if(!r)return null;
  return {title:r.name,sourceLabel:'Rotina',excerpt:[r.name,'Agendamento: '+(r.schedule?.display||'Não informado'),'Estado: '+stateLabel(r),'Processos configurados: '+(r.skills?.join(', ')||'Nenhum informado')].join('\n'),source:{kind,id:r.id,revision:r.revision},suggestions:['Explique esta rotina','Proponha uma melhoria','Que informações ela precisa?']};
 }
 if(kind==='process'){
  const p=data?.processes?.processes?.find(p=>p.id===id);if(!p)return null;
  return {title:p.name,sourceLabel:'Processo',excerpt:[p.name,p.description,...(p.sections||[]).map(s=>(s.title||'')+'\n'+s.body)].join('\n\n').slice(0,5000),source:{kind,id:p.id},suggestions:['Explique como usar este processo','Quais informações preciso fornecer?','Ajude a preparar uma primeira entrega']};
 }
 if(kind==='memory'){
  const m=data?.memory?.entries?.find(m=>m.id===id);if(!m)return null;
  return {title:m.title||'Informação guardada',sourceLabel:'Memória',excerpt:m.text.slice(0,5000),source:{kind,id:m.id,revision:m.revision},suggestions:['Explique como esta informação é usada','Ajude a revisar esta informação','Existe alguma ambiguidade aqui?']};
 }
 return null;
}
async function loadAttention(host,{ticket,org,id}){
 try{
  const [work,history]=await Promise.allSettled([get(agentURL('work',id,org)),get(agentURL('office/conversations',id,org))]);
  if(ticket!==contextId||org!==organizationId||id!==agentId||page()!=='overview'||!host.isConnected)return;
  const snapshot=work.status==='fulfilled'?work.value:null,unread=history.status==='fulfilled'?(history.value.unread_results||[]):[];
  workSummary=snapshot;
  const today=new Date().toLocaleDateString('en-CA',{timeZone:'America/Sao_Paulo'});
  const upcoming=(snapshot?.work_items||[]).filter(w=>!['completed','cancelled'].includes(w.status)&&w.due_at&&new Date(w.due_at).toLocaleDateString('en-CA',{timeZone:'America/Sao_Paulo'})===today);
  const attention=(snapshot?.work_items||[]).filter(w=>w.status==='waiting'||!['completed','cancelled'].includes(w.status)&&w.due_at&&Date.parse(w.due_at)<Date.now());
  if(!attention.length&&!upcoming.length&&!unread.length){host.remove();return;}
  const entries=[...new Map([...attention,...upcoming].map(w=>[w.id,w])).values()].slice(0,4);
  host.innerHTML=`<section class="product-attention"><div><span class="product-eyebrow">SEU DIA</span><h2>Precisa da sua atenção</h2></div><div class="product-attention-list">${entries.map(w=>`<button type="button" data-work-link="${esc(w.id)}"><span>${icon('check')}<strong>${esc(w.title)}</strong></span><small>${w.status==='waiting'?'Aguardando alguém':Date.parse(w.due_at)<Date.now()?'Prazo passou':'Hoje'}</small></button>`).join('')}${unread.slice(0,3).map(r=>`<button type="button" data-conversation-link="${esc(r.id)}"><span>${icon('document')}<strong>${esc(r.title)}</strong></span><small>Entrega para revisar</small></button>`).join('')}</div><a class="text-link" href="#work">Abrir espaço de trabalho →</a></section>`;
 }catch{if(host.isConnected)host.remove();}
}
const talkButton=document.querySelector('#talk-agent');
talkButton.onclick=()=>talkAbout({title:agents.find(a=>a.id===agentId)?.name||'Seu assistente',sourceLabel:'Seu agente',excerpt:'',source:{kind:'agent',id:agentId},suggestions:['O que posso delegar a você?','Quais são as prioridades de hoje?','Vamos organizar meus próximos passos']});
document.addEventListener('click',event=>{
 const talk=event.target.closest('[data-talk-kind]');if(talk){const value=itemContext(talk.dataset.talkKind,talk.dataset.talkId);if(value)void talkAbout(value);return;}
 const routine=event.target.closest('[data-routine-link]');if(routine){openRoutines.add(routine.dataset.routineLink);location.hash='routines';return;}
 const work=event.target.closest('[data-work-link]');if(work){workOpenId=work.dataset.workLink;location.hash='work';return;}
 const conversation=event.target.closest('[data-conversation-link]');if(conversation)openFullConversation(conversation.dataset.conversationLink);
});

function disposeAgentEditor(){agentEditorEpoch++;agentEditor?.destroy();agentEditor=null;agentEditorKey='';}
async function renderAgentEditor(){
 const key=organizationId+'/'+agentId+'/'+page();
 if(agentEditor&&agentEditorKey===key)return;
 disposeAgentEditor();agentEditorKey=key;const epoch=agentEditorEpoch,ticket=contextId,org=organizationId,id=agentId;
 document.querySelector('.agent-heading').hidden=true;
 const current=()=>epoch===agentEditorEpoch&&ticket===contextId&&['team','integrations'].includes(page())&&!!user;
 const request=async(action,payload={})=>{
  let path='profiles',method='GET',body;
  if(action==='save'){path+='/'+encodeURIComponent(payload.profile_id);method='PATCH';body={...payload.changes,revision:payload.revision,idempotency_key:payload.idempotency_key};}
  else if(action==='create'){method='POST';body=payload;}
  else if(action==='set_primary'){path+='/primary';method='POST';body={profile_id:payload.profile_id,revision:payload.revision,idempotency_key:payload.idempotency_key};}
  else if(action==='start_only_steve'||action==='restore_team'){path+='/visibility';method='POST';body={revision:payload.revision,idempotency_key:payload.idempotency_key,mode:action==='start_only_steve'?'steve_only':'all'};}
  else if(action!=='list')throw new Error('Esta ação ainda não está disponível.');
  try{const result=await api(agentURL(path,id,org),{method,body});if(!current())throw new DOMException('O espaço mudou.','AbortError');profileCache=null;return result;}catch(e){if(e.status===401&&current())void loseSession();throw e;}
 };

 const guideRequest=async(action,payload={},options={})=>{
  const primaryId=catalogPrimaryProfiles[id]||'';
  if(!primaryId)throw new Error('O agente principal não foi confirmado para este espaço.');
  let path='office/conversations',method='POST',body;
  if(action==='create')body=payload;
  else if(action==='get'){path+='/'+encodeURIComponent(payload.conversation_id);method='GET';}
  else if(action==='message'){path+='/'+encodeURIComponent(payload.conversation_id)+'/messages';body={message:payload.message,idempotency_key:payload.idempotency_key};}
  else throw new Error('Ação indisponível.');
  const result=await api(agentURL(path,id,org),{method,body,signal:options.signal});
  if(!current())throw new DOMException('O espaço mudou.','AbortError');
  return result;
 };
 agentEditor=mountAgentEditor(content,{onAction:request,onGuideRequest:guideRequest,onContextChange:()=>syncPanelAssistant(),onNavigate:target=>{if(['office','intelligence'].includes(target))location.hash=target;},selectedProfile:agentEditorSelected||agentIdentity(agentId,agents).profileId,initialTab:page()==='integrations'?'integrations':'identity',onProfileChange:selectEditorAgent,onOpenArea:openAgentArea,onSaved:result=>syncAgentCatalog(result)});
 agentEditorSelected=null;
 agentEditor.update(null,{loading:true,error:''});
 try{const result=await request('list');if(current()){syncAgentCatalog(result);agentEditor.update(result,{loading:false,error:''});}}
 catch(e){if(current())agentEditor.update(null,{loading:false,error:failure(e)});}
}

async function loadAgentCatalog(ticket=contextId){
 const org=organizationId;
 const results=await Promise.allSettled(catalogParents.map(async parent=>{const result=await get(agentResourceURL('profiles',parent.id,org,[],true));return [parent.id,result];}));
 if(ticket!==contextId||org!==organizationId)return;
 catalogProfiles={};catalogPrimaryProfiles={};
 for(const result of results){if(result.status==='fulfilled'&&Array.isArray(result.value[1]?.profiles)){const [parent,snapshot]=result.value;catalogProfiles[parent]=snapshot.profiles;catalogPrimaryProfiles[parent]=primaryProfileId(snapshot);}else if(result.status==='rejected'&&result.reason.status===401)throw result.reason;}
 agents=flattenAgentCatalog(catalogParents,catalogProfiles);
}
function syncAgentCatalog(result){
 if(!Array.isArray(result?.profiles))return;
 const previous=agentId,parent=agentIdentity(agentId,agents).parentId;
 catalogProfiles[parent]=result.profiles;catalogPrimaryProfiles[parent]=primaryProfileId(result);agents=flattenAgentCatalog(catalogParents,catalogProfiles);
 if(!agents.some(a=>a.id===agentId))agentId=agents.find(a=>a.parent_id===parent)?.id||agents[0]?.id||'';
 if(previous!==agentId){clearData({keepEditor:true});agentEditorKey=organizationId+'/'+agentId+'/'+page();}
 shell();
}

function selectEditorAgent(profile){
 const parent=agentIdentity(agentId,agents).parentId;
 const chosen=agents.find(a=>a.parent_id===parent&&a.profile_id===profile);
 if(!chosen||chosen.id===agentId)return;
 agentId=chosen.id;clearData({keepEditor:true});agentEditorKey=organizationId+'/'+agentId+'/'+page();shell();
}
function openAgentArea(area,profile){
 if(!['overview','routines','processes','memory','connections','intelligence','team','integrations'].includes(area))return;
 selectEditorAgent(profile);location.hash=area;
}

function panelPageContext(){
 if(!user||!isSaas()||!organizationId||!agentId||page()==='assistant-consent')return null;
 const identity=agentIdentity(agentId,agents),selected=agents.find(item=>item.id===agentId),screen=officeResource|| (Object.hasOwn(areaNames,page())?page():'overview');
 if(!selected)return null;
 const editor=['team','integrations'].includes(screen)?agentEditor?.getAssistantContext?.():null;
 const profile=editor?.profile_id||identity.profileId,name=editor?(editor.profile_name||(editor.profile_id==='__new_agent__'?'Novo agente':'Agente')):(selected.name||'Agente');
 const key=[organizationId,identity.parentId,profile,screen,editor?.tab||''].join('/');
 const allowed=['owner','operator'].includes(currentRole()),actions=['navigate'];
 const context={key,title:editor?.profile_id==='__new_agent__'?'Criar agente':screen==='organization'?'Configurações da organização':areaNames[screen]+' · '+name,screen,profile_id:profile,profile_name:name,data:{scope:{organization_id:organizationId,parent_id:identity.parentId,profile_id:profile}},actions,suggestions:['O que posso fazer nesta tela?','Me ajude a configurar esta área.','O que você recomenda melhorar aqui?']};
 // The visible Office panel takes precedence over the selected agent's settings.
 const office=screen==='office'?officeView?.getAssistantContext?.():null;
 if(office){
  context.key+='/'+office.kind+'/'+(office.conversation_id||'new');
  if(office.kind==='meeting'){
   const phase=office.meeting_state;
   context.title=office.mode==='new'?'Nova reunião':office.title?'Reunião · '+office.title:'Reunião';
   context.data.meeting_help={
    participants:'Escolha de 2 a 4 agentes. Cada um contribui separadamente; Steve consolida ao final, mesmo quando não foi selecionado como participante.',
    preparation:'O título é opcional. A pauta vai no campo de mensagem: contexto, pergunta e decisão ou entrega esperada. Revise a equipe e envie para iniciar.',
    progress:'Todos os participantes precisam concluir uma resposta para Steve consolidar. Confira a etapa atual e eventuais aprovações no painel.',
    result:'O documento reúne contribuições, decisões, divergências e próximos passos sugeridos. Abrir não registra revisão; use Marcar como revisado.',
    continuation:'Continuar reunião foca a mensagem; enviar inicia outra rodada com a mesma equipe e histórico. Conversar só com Steve sobre isso prepara outro chat para revisar e enviar.',
    closing:'Encerrar só é possível depois das execuções e preserva o histórico. Se precisar de atenção, confira o erro/aprovação e continue; as contribuições ficam preservadas.',
    assistant:'A ajuda explica a reunião, sugere participantes disponíveis e redige uma pauta. Para iniciar, enviar, revisar ou encerrar, o usuário usa os controles da reunião.'
   };
   context.suggestions=office.mode==='new'?['Como funciona uma reunião aqui?','Me ajude a montar uma pauta com uma entrega clara.','Quem deve participar desta reunião e por quê?']:phase==='needs_attention'||office.approval_pending?['Por que esta reunião precisa de atenção?','Como posso continuar esta reunião com segurança?','O que significa esta etapa da reunião?']:office.result?.present?['Como reviso o resultado desta reunião?','Qual a diferença entre continuar, revisar e encerrar?','Me ajude a preparar a próxima rodada.']:['O que está acontecendo nesta etapa da reunião?','Como as contribuições viram o resultado?','O que posso fazer enquanto a reunião acontece?'];
  }else{
   context.title=office.mode==='new'?'Nova conversa':office.title?'Conversa · '+office.title:'Conversa';
   context.suggestions=['Como funciona esta conversa com o agente?','Me ajude a escrever um pedido claro.','Como acompanho a resposta e os arquivos?'];
  }
  context.data.office=office;
  return context;
 }
 let focused=panelItemContext?.key===key?panelItemContext.value:null;
 if(screen==='integrations'&&['integration','integration_configuration'].includes(focused?.source?.kind)){
  const current=integrationsView?.helpContext(focused.source.id);
  if(current)focused=current;
  else focused={...focused,excerpt:'Confira o estado desta integração no painel antes de orientar a próxima etapa.'};
 }
 if(focused){context.data.selected_item={title:focused.title,sourceLabel:focused.sourceLabel,excerpt:focused.excerpt,source:focused.source};context.title=focused.title+' · '+areaNames[screen];}
 if(!editor&&screen!=='work'){const saved=catalogProfiles[identity.parentId]?.find(row=>row.id===profile);if(saved){context.data.profile={id:saved.id,name:saved.name,role:saved.role,department:saved.department,soul:saved.soul,appearance:saved.appearance,revision:saved.revision,capabilities:{edit:saved.capabilities?.edit===true,avatar_styles:saved.capabilities?.avatar_styles===true,avatar_wardrobe:saved.capabilities?.avatar_wardrobe===true},...(Object.hasOwn(saved,'editable_fields')?{editable_fields:saved.editable_fields}:{})};if(allowed&&saved.capabilities?.edit===true)actions.push('profile_update');}}
 if(editor){
  context.revision=editor.revision;context.data.editor=editor;
  if(allowed){if(editor.profile_id==='__new_agent__'&&editor.capabilities.create)actions.push('profile_create');else if(editor.capabilities.edit)actions.push('profile_update');if(editor.profile_id!=='__new_agent__'&&editor.capabilities.integrations)actions.push('integrations_update');}
  context.suggestions=editor.profile_id==='__new_agent__'?['Quero criar um agente. Me ajude a definir a função.','Que agente seria útil para minha equipe?','Vamos definir nome, responsabilidades e limites.']:editor.tab==='appearance'||editor.editable_fields?.length===1&&editor.editable_fields[0]==='appearance'?['Sugira uma aparência para este agente.','Quero um visual mais formal.','Mude a roupa, mantendo o cabelo e os acessórios.']:['Me ajude a melhorar as instruções deste agente.','Quais integrações fazem sentido para esta função?','Revise o nome, a função e as responsabilidades.'];
 }else if(screen==='routines'){
  context.data.routines=(data?.routines?.routines||[]).filter(row=>focused?.source?.kind!=='routine'||row.id===focused.source.id).map(row=>({id:row.id,name:row.name,enabled:row.enabled,revision:row.revision,schedule:{expression:row.schedule?.expression,timezone:row.schedule?.timezone||data?.routines?.timezone},capabilities:{toggle:row.capabilities?.toggle===true,edit:row.capabilities?.edit===true}}));
  if(allowed&&context.data.routines.some(row=>row.capabilities.toggle||row.capabilities.edit))actions.push('routine_update');
  context.suggestions=['Explique minhas rotinas atuais.','Quero mudar o horário de uma rotina.','Quais rotinas posso ativar ou pausar?'];
 }else if(screen==='memory'){
  context.data.memory_editable=data?.memory?.capabilities?.edit===true;
  context.data.entries=(data?.memory?.entries||[]).filter(row=>focused?.source?.kind!=='memory'||row.id===focused.source.id).map(row=>({id:row.id,title:row.title,section:row.section,text:row.text,revision:row.revision,editable:row.editable===true}));
  if(allowed&&context.data.memory_editable&&context.data.entries.some(row=>row.editable))actions.push('memory_update');
  context.suggestions=['Como estas informações são usadas?','Me ajude a corrigir uma informação.','Existe alguma informação ambígua aqui?'];
 }else if(screen==='processes'){
  const rows=data?.processes?.processes||[];
  context.data.processes=rows.map(row=>({id:row.id,name:row.name,description:row.description}));
  const selected=rows.find(row=>row.id===selectedProcess);if(selected)context.data.selected_process={name:selected.name,description:selected.description,sections:selected.sections};
 }else if(screen==='connections'){
  context.data.connections=(data?.runtime?.connections||[]).map(row=>({kind:row.kind,label:row.label,status:row.status}));
  context.data.guidance='Conexões só podem ser configuradas pelos controles disponíveis no painel. Não afirme que conectou um canal sem confirmação.';
 }else if(screen==='integrations'){
  if(allowed&&integrationsView?.canPrepareConfiguration())actions.push('integration_configuration_prepare');
  context.data.guidance='Entenda o serviço e o objetivo. Para integrações personalizadas, prepare os campos públicos com integration_configuration_prepare quando disponível. Use URLs públicas confirmadas pela documentação ou pelo usuário. O usuário revisa e salva o formulário e informa chaves, tokens e senhas somente nele ou na página oficial de autorização. Os controles do painel geram o link de autorização. Use Continuar autorização quando o painel exibir esse botão. A conta e as permissões são escolhidas na página oficial. Salvar, autorizar, verificar o acesso do agente e liberar ferramentas são etapas separadas.';
  context.suggestions=focused?.suggestions||['Me guie para conectar uma conta.','Onde reviso o acesso de uma integração?','Quando preciso de uma configuração avançada?'];
 }else if(screen==='intelligence'){
  context.data.guidance='A tela oferece conectar assinatura ChatGPT ou usar chave de API. Autorização e credenciais devem ser preenchidas pelo usuário nos controles seguros da plataforma; nunca no chat.';
  context.suggestions=['Me guie para conectar minha assinatura ChatGPT.','Qual a diferença entre assinatura e chave de API?','Como configuro o provedor deste agente?'];
 }else if(screen==='office'){
  context.data.team=(officeData?.profiles||[]).map(row=>({id:row.id,name:row.name,role:row.role}));
 }else if(screen==='work'){
  const form=workView?.getAssistantContext?.();
  if(form){context.key+='/'+form.kind+'/'+(form.task?.id||'new');context.title=form.kind==='task'?(form.mode==='new'?'Nova tarefa':'Tarefa · '+(form.task?.title||'Detalhes')):'Espaço de trabalho · '+({projects:'Projetos',properties:'Propriedades','save-view':'Salvar visualização','view-settings':'Configurar visualização'}[form.kind]||'Configuração');context.data.work_form=form;}
  const workItems=workView?.getItems?.()||workSummary?.work_items||[];
  context.data.work=workItems.map(row=>({id:row.id,revision:row.revision,creator_id:row.creator_id,title:row.title,status:row.status,due_at:row.due_at,project_id:row.project_id,assignee_profile_id:row.assignee_profile_id,assignee_user_id:row.assignee_user_id,priority:row.priority,expected_delivery:row.expected_delivery,outcome:row.outcome,property_values:row.property_values,execution_state:row.execution?.state,capabilities:{update:allowed},dirty:form?.task?.id===row.id&&form.dirty===true}));
  context.data.work_total=workItems.length;
  context.data.projects=(workView?.getProjects?.()||workSummary?.projects||[]).map(row=>({id:row.id,name:row.name,status:row.status}));
  context.data.property_definitions=workView?.getProperties?.()||workSummary?.property_definitions||[];
  context.data.work_members=workView?.getMembers?.()||[];
  context.data.work_profiles=(profileCache?.profiles||[]).map(row=>({id:row.id,name:row.name||row.display_name||row.id}));
  if(allowed&&workView&&workItems.length)actions.push('work_open','work_update');
  context.data.guidance='Espaço de trabalho reúne projetos e tarefas nas visualizações de tabela, Kanban e calendário. Pedidos imediatos no chat são executados na própria conversa. Pedidos explícitos para registrar, delegar ou agendar usam o protocolo de trabalho e retornam um cartão com o registro confirmado, ajustável no chat. Prazo de entrega é diferente do início da execução. Os controles Executar agora e Agendar ficam no topo da tarefa; agendamentos confirmados são acompanhados pelo servidor com o app fechado. Nunca afirme que salvou ou agendou algo antes da confirmação real do servidor. Configurações e alterações fora do protocolo de trabalho mantêm os controles de revisão próprios.';
  context.suggestions=['Como organizo este trabalho em projetos e tarefas?','Como delego uma tarefa com dia e horário?','Qual a diferença entre prazo e execução?'];
 }else context.data.summary={routines_total:data?.routines?.routines?.length,routines_enabled:data?.routines?.routines?.filter(row=>row.enabled).length};
 return context;
}
function disposePanelAssistant(){integrationsView?.setSteve(null);panelAssistant?.destroy();disposeSupabaseMcp();panelAssistant=null;panelAssistantKey='';lastAssistantEditorId='';panelItemContext=null;panelAssistantHost.hidden=true;}
function syncPanelAssistant(){
 if(isCommunications(page())){disposePanelAssistant();return;}
 const context=panelPageContext();
 if(!context||authScreen==='update'){disposePanelAssistant();return;}
 const scope=context.data.scope;
 const primaryId=catalogPrimaryProfiles[scope.parent_id]||'';
 const steve=catalogProfiles[scope.parent_id]?.find(profile=>profile.id===primaryId);
 if(!steve||!primaryId){disposePanelAssistant();return;}
 const key=user.id+'/'+scope.organization_id+'/'+scope.parent_id+'/'+primaryId;
 if(panelAssistantKey!==key){
  disposePanelAssistant();panelAssistantKey=key;
  const current=()=>panelAssistantKey===key&&!!user&&user.id+'/'+organizationId+'/'+agentIdentity(agentId,agents).parentId+'/'+(catalogPrimaryProfiles[agentIdentity(agentId,agents).parentId]||'')===key;
  const request=async(action,payload={},options={})=>{
   if(!current())throw new DOMException('O espaço mudou.','AbortError');
   let path='office/conversations',method='POST',body;
   if(action==='create')body=payload;
   else if(action==='get'){path+='/'+encodeURIComponent(payload.conversation_id);method='GET';}
   else if(action==='message'){path+='/'+encodeURIComponent(payload.conversation_id)+'/messages';body={message:payload.message,idempotency_key:payload.idempotency_key,...(payload.work_page?{work_page:payload.work_page}:{})};}
   else if(action==='work_update'){path='work/'+encodeURIComponent(payload.work_id);method='PATCH';body=payload.body;}
   else if(action==='work_execute'){path='work/'+encodeURIComponent(payload.work_id)+'/execution';body=payload.body;}
   else throw new Error('Ação indisponível.');
   try{const result=await api(agentResourceURL(path,scope.parent_id,scope.organization_id,[],true),{method,body,signal:options.signal});if(!current())throw new DOMException('O espaço mudou.','AbortError');return result;}
   catch(error){if(error.status===401&&current())void loseSession();throw error;}
  };
  const apply=createPanelActionRunner({getContext:panelPageContext,canWrite:()=>current()&&['owner','operator'].includes(currentRole()),api,url:(resource,expected)=>{const s=expected.data.scope;return agentResourceURL(resource,s.parent_id+'~'+s.profile_id,s.organization_id,[],true);},getEditor:()=>agentEditor,getWork:()=>workView,getIntegrations:()=>integrationsView,onNavigate:target=>{location.hash=target;},onBusy:value=>{panelMutationBusy=value;refresh.disabled=value||hasPendingActions();if(!value)render();},onSnapshot:(resource,snapshot)=>{if(resource==='routines')updateRoutineSnapshot(snapshot);else if(resource==='memory')data.memory=snapshot;else if(resource==='profiles')syncAgentCatalog(snapshot);render();}});
  let initialConversationId='';try{initialConversationId=sessionStorage.getItem('doers-panel-assistant:'+key)||'';}catch{}
  const prepareWorkPage=async(captured)=>{const selected=captured?.screen==='work'&&captured.data?.work_form?.kind==='task'?captured.data.work_form.task:null;if(!selected)return null;const view=workView,live=panelPageContext(),currentTask=live?.screen==='work'&&live.data?.work_form?.kind==='task'?live.data.work_form.task:null;if(!current()||!view||!currentTask||JSON.stringify(live?.data?.scope||{})!==JSON.stringify(captured.data?.scope||{})||live?.profile_id!==captured.profile_id||currentTask.draft_token!==selected.draft_token||currentTask.id!==selected.id)throw Error('A tarefa mudou. Confira a página antes de enviar.');const workPage=await view.flushAssistantContext();const fresh=panelPageContext(),freshTask=fresh?.screen==='work'&&fresh.data?.work_form?.kind==='task'?fresh.data.work_form.task:null;if(!current()||view!==workView||JSON.stringify(fresh?.data?.scope||{})!==JSON.stringify(captured.data?.scope||{})||fresh?.profile_id!==captured.profile_id||freshTask?.id!==workPage.work_id||freshTask?.revision!==workPage.expected_revision||freshTask?.dirty)throw Error('A tarefa mudou. Confira a página antes de enviar.');return {work_page:workPage,context:fresh};};
  const isCurrentIntegration=selected=>{
   const selectedScope=selected?.data?.scope;
   return current()&&page()==='integrations'&&selected?.screen==='integrations'&&selectedScope?.organization_id===organizationId&&selectedScope?.parent_id===scope.parent_id&&selectedScope?.profile_id===agentIdentity(agentId,agents).profileId;
  };
  const authorizationLink=selected=>{
   const service=selected?.data?.selected_item?.source;
   return isCurrentIntegration(selected)&&service?.kind==='integration'?integrationsView?.authorization(service.id)||null:null;
  };
  const supabaseMcp=selected=>{
   const selectedScope=selected?.data?.scope,id=agentId,org=organizationId,identity=agentIdentity(id,agents);
   if(!current()||selectedScope?.organization_id!==org||selectedScope?.parent_id!==identity.parentId||selectedScope?.profile_id!==identity.profileId){
    disposeSupabaseMcp();return null;
   }
   if(!supabaseMcpView){
    const expectedActor=user.id,ticket=contextId;
    const isCurrent=()=>current()&&ticket===contextId&&agentId===id&&authScreen!=='update'&&['owner','operator'].includes(currentRole());
    supabaseMcpView=mountSupabaseMcp(content.ownerDocument,{
     request:(suffix,{projectRef,...options})=>{
      const url=agentResourceURL('integrations/supabase-mcp'+suffix,id,org,agents,true);
      return api(url+(projectRef?'&'+new URLSearchParams({project_ref:projectRef}):''),{...options,isCurrent,expectedActor});
     },
     scope:{organization_id:org,agent_id:identity.parentId,profile_id:identity.profileId},
     isCurrent,onSessionExpired:loseSession,
    });
   }
   return supabaseMcpView;
  };
  panelAssistant=mountPanelAssistant(panelAssistantHost,{request,steve,primaryProfileId:primaryId,prepareWorkPage,onCreateWork:prepareWork,readOnly:!['owner','operator'].includes(currentRole()),onApply:apply,authorizationLink,supabaseMcp,initialConversationId,onConversation:conversation=>{try{if(conversation)sessionStorage.setItem('doers-panel-assistant:'+key,conversation);else sessionStorage.removeItem('doers-panel-assistant:'+key);}catch{}}});
 }
 panelAssistantHost.hidden=false;document.querySelector('#talk-agent').hidden=true;
 panelAssistant.setLocalLauncher(page()==='integrations'?integrationsView?.setSteve(steve)||null:null);
 panelAssistant.setAgent?.(steve);panelAssistant.setReadOnly(!['owner','operator'].includes(currentRole()));panelAssistant.setContext(context);
 const editorId=context.data.editor?.profile_id||'';
 if(editorId==='__new_agent__'&&lastAssistantEditorId!==editorId)panelAssistant.open(context);
 lastAssistantEditorId=editorId;
}
content.addEventListener('click',()=>queueMicrotask(syncPanelAssistant));
content.addEventListener('input',()=>queueMicrotask(syncPanelAssistant));
