import {escapeHTML as esc,icon} from './ui.js';
import {mountOffice} from './office-live.js';
import {mountOfficeResourcePopup} from './office-resource-popup.js';
import {mountShellPicker} from './shell-picker.js';
import {mountProvider} from './provider-ui.js';
import {mountAgentEditor} from './agent-editor.js';
import {agentIdentity,agentResourceURL,agentIntegrationURL,flattenAgentCatalog,integrationConnectionRoute} from './agent-context.js';
import {renderAgentPortrait,hydrateAgentPortraits} from './agent-portrait.js';
import {mountWork} from './work-ui.js';
import {workAddress,workRoute} from './work-route.js';
import {mountContextChat} from './context-chat.js';
import {mountPanelAssistant} from './panel-assistant.js';
import {createPanelActionRunner} from './panel-assistant-actions.js';
import {mountTenantIntegrations} from './tenant-integrations.js';
import {renderIntegrationBrand} from './integration-brand.js';
import {whatsappOnboardingRoute,whatsappOnboardingHash,shouldOfferWhatsAppOnboarding} from './whatsapp-onboarding.js';
import {mountSupabaseMcp} from './supabase-mcp.js';
import {mountWhatsAppAccess} from './whatsapp-access.js';
import {mountOrganizationSettings} from './organization-settings.js';
import {mountOrganizationPeople} from './organization-people.js';
import {inviteRoute,mountInvitation} from './organization-invite.js';
import {mountOrganizationIntegrations} from './organization-integrations.js';
import {assistantConsentRoute,mountAssistantConsent} from './assistant-consent.js';
import {createLoginAccounts,mountLoginAccounts} from './login-accounts.js';
import {mountLearnings,knowledgeHeading} from './agent-learnings.js';
import {mountConversations} from './conversations-page.js';
import {channelRequest} from './channels-page.js';
import {mountToday} from './today-page.js';
import {openedConversation,withoutMeetings} from './conversations-source.js';
import {cleanName,firstName,mountWelcome,openNameDialog} from './welcome-page.js';
import {mountOfficialRules} from './official-rules.js';
import {memoryAddForm,readMemoryAdd,routineCreateForm,readRoutineCreate,bindScheduleMode,confirmAction,processToggleMarkup} from './agent-admin-ui.js';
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
const areaNames={welcome:'Boas-vindas',today:'Home',overview:'Overview',routines:'Routines',processes:'Skills',knowledge:'Knowledge',memory:'Memória',rules:'Regras oficiais',connections:'Conexões',office:'Office',conversations:'Chat',work:'Work',intelligence:'IA e modelo',team:'Agents',integrations:'Integrations',organization:'Configurações','assistant-consent':'Autorizar assistente','whatsapp-onboarding':'Configuração do WhatsApp'};
let data=null,error=null,loading=false,requestId=0,query='',filter='all';
let processQuery='',processCategory='all',selectedProcess='',routineActions=new Map(),openRoutines=new Set(),memoryActions=new Map(),processActions=new Map();
let memoryDraft=null,routineDraft=null;
let providerView=null,learningsView=null;
let integrationsView=null,supabaseMcpView=null,whatsappAccessView=null,integrationsKey='',initialTool=null;
let whatsappOnboardingNotice=null;
const whatsappOnboardingSkipped=new Set();
let organizationSettingsView=null,organizationSettingsKey='',assistantConsentView=null,assistantConsentKey='';
let agentEditor=null,agentEditorKey='',agentEditorEpoch=0,agentEditorSelected=null;
const officeResources=new Map();let officeResource='',officeResourceEpoch=0,workTransfer=null;
let workView=null,workKey='',workEpoch=0,workDraft=null,workSummary=null;
let contextChat=null,contextChatKey='',profileCache=null;
const contextHost=document.createElement('div');contextHost.id='context-chat-root';document.body.append(contextHost);
let panelAssistant=null,panelAssistantKey='',panelMutationBusy=false,panelItemContext=null,lastAssistantEditorId='';
const panelAssistantHost=document.createElement('div');panelAssistantHost.id='panel-assistant-root';panelAssistantHost.hidden=true;document.body.append(panelAssistantHost);
let officeView=null,officeKey='',conversationRoute='',officeData=null,officeError='',officeBusy=false,officeTimer=null,officeAbort=null,officeEpoch=0;
const officeMediaTransfers=new Set();
let catalogParents=[],catalogProfiles={};
let config=null,auth=null,user=null,organizations=[],agents=[],organizationId='',agentId='steve',contextId=0;
let loginMessage='',loginEmail='',bootError='',sessionReady=false,authVersion=0,loginAccounts=null;
let authScreen='login',authBusy=false,signingOut=false,recovery=null;
// The link stays in this tab until it is used or left, so a reload does not lose it.
let invitation=null,invitationView=null,invitationKey='';
let resetEmail='',resetMessage='',resetSent=false,resetCooldownUntil=0,resetCooldownTimer=null;
const isSaas=()=>config?.mode==='supabase';
// This tenant is intentionally a directory, not a control surface. Keep the
// existing Steve/Hermes identity linked, without exposing runtime controls.
const isGustavoWorkspace=()=>isSaas()&&organizations.some(org=>org.id===organizationId&&org.slug==='operacao-gustavo');
const fmt=value=>{if(!value)return 'Não informado';const d=new Date(value);return Number.isNaN(d.getTime())?'Não informado':new Intl.DateTimeFormat('pt-BR',{dateStyle:'short',timeStyle:'short',timeZone:data?.routines?.timezone||'America/Sao_Paulo'}).format(d)};
const organizationTab=()=>location.hash==='#organization/integrations'?'integrations':location.hash==='#organization/people'?'people':'general';
// Operação Gustavo uses ClickUp for its work view.
const usesExternalWorkspace=()=>isSaas()&&organizations.some(org=>org.id===organizationId&&org.slug==="operacao-gustavo");
// '#conversations' is the list; '#conversations/<id>' and '#conversations/new' open one.
const conversationsRoute=()=>/^#conversations(?:\/([\w-]{1,128}))?$/.exec(location.hash);
const isOfficeArea=area=>['office','conversations'].includes(area);
const page=()=>assistantConsentRoute(location.href)?'assistant-consent':
 conversationsRoute()?'conversations':whatsappOnboardingRoute(location.hash)?'whatsapp-onboarding':location.hash.startsWith('#organization/')?'organization':integrationConnectionRoute(location.hash)?'integrations':workRoute(location.hash)?'work':['','#today'].includes(location.hash)?config?.mode==='local'?'overview':'today':location.hash.slice(1);
const isIntegrationPage=area=>['connections','integrations','whatsapp-onboarding'].includes(area);
function writeWorkspaceLocation(place){
 const hash=workAddress(place);
 if(location.hash!==hash)history.pushState(null,'',hash);
}
const overdue=r=>r.enabled&&r.next_run_at&&Date.parse(r.next_run_at)<Date.parse(data?.routines.observed_at)-120000;
const stateLabel=r=>({paused:'Pausada',completed:'Concluída',error:'Erro no agendamento',inconsistent:'Estado inconsistente',enabled:'Ativa',active:'Ativa'}[r.state]||(r.enabled?'Ativa':'Pausada'));
const routineBadge=r=>`<span class="badge badge-${r.enabled?'green':'gray'}">${r.enabled?'Ativa':'Pausada'}</span>${['completed','error','inconsistent'].includes(r.state)?` <span class="badge badge-${r.state==='completed'?'gray':'amber'}">${esc(stateLabel(r))}</span>`:''}${r.needs_attention||overdue(r)?' <span class="badge badge-amber">Atenção</span>':''}`;
const destinationLabel=value=>({none:'Sem destino',local:'Local',origin:'Canal de origem',configured:'Destino configurado',telegram:'Telegram',discord:'Discord',slack:'Slack',whatsapp:'WhatsApp',email:'E-mail',webhook:'Webhook',unknown:'Não informado'}[value]||'Não informado');
const detail=(label,value)=>`<div class="live-detail"><dt>${label}</dt><dd>${esc(value??'Não informado')}</dd></div>`;
const heading=(title,sub)=>`<div class="page-title-row"><div><h2>${esc(title)}</h2><p>${esc(sub)}</p></div></div>`;
function clearData({keepEditor=false,keepOrganization=false}={}){if(!keepEditor)disposeAgentEditor();disposeIntegrations();disposeSupabaseMcp();if(!keepOrganization){disposeOrganizationSettings();disposeAssistantConsent();initialTool=null;}disposeToday();disposeWelcome();todayMemory=null;disposeWork();disposeContext();workDraft=null;workSummary=null;profileCache=null;disposeProvider();disposeLearnings();disposeOffice();requestId++;routineActions=new Map();processActions=new Map();memoryDraft=null;routineDraft=null;memoryActions=new Map();openRoutines=new Set();processQuery='';processCategory='all';selectedProcess='';refresh.disabled=false;data=null;error=null;count.textContent='—';status.textContent='Status desconhecido';document.querySelector('#access-label').textContent='Dados reais'}
function shell(){
 const agent=agents.find(a=>a.id===agentId), org=organizations.find(o=>o.id===organizationId);
 const gustavo=isGustavoWorkspace();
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
 document.querySelector('#talk-agent').hidden=!user||!isSaas()||authScreen==='update'||gustavo;
 closeAccount();
 mountShellPicker(workspacePicker,{kind:'workspace',items:user&&isSaas()?organizations.map(o=>({...o,description:'Seu espaço de trabalho'})):[],value:organizationId,label:'Escolher empresa',placeholder:'Seu espaço de trabalho',empty:'Nenhuma empresa encontrada.',canOpen:()=>!hasPendingActions(),onSelect:selectOrganization,onManage:org&&!gustavo?()=>{closeMobileNavigation();setOfficeNavigation(false);location.hash='organization'}:undefined});
 agentPicker.hidden=!isSaas()||gustavo;
 mountShellPicker(agentPicker,{kind:'agent',items:user&&isSaas()?agents.map(a=>({...a,description:a.role||'Agente da sua empresa'})):[],value:agentId,label:'Escolher agente',placeholder:'Seus agentes',empty:'Nenhum agente encontrado.',canOpen:()=>!hasPendingActions(),onSelect:selectAgent});
 document.querySelector('#local-agent').hidden=isSaas();
 document.querySelector('#agent-total').textContent=isSaas()?(agents.length>1?String(agents.length):''):'';
 accountPicker.hidden=!user;
 const accountName=String(personName()||user?.email?.split('@')[0]||'Sua conta').slice(0,100);
 const accountRole={owner:'Responsável',operator:'Operador',viewer:'Somente leitura'}[org?.role]||'Conta conectada';
 document.querySelector('#account-name').textContent=accountName;
 document.querySelector('#account-initial').textContent=accountName.split(/\s+/).map(word=>word[0]).slice(0,2).join('').toLocaleUpperCase('pt-BR');
 document.querySelector('#account-role').textContent=accountRole;
 document.querySelector('#account-menu-role').textContent=accountRole;
 document.querySelector('#account-email').textContent=user?.email||'';
 const organizationLink=document.querySelector('#organization-settings-link');if(organizationLink)organizationLink.hidden=!isSaas()||!org||gustavo;
 accountToggle.title=accountName+' · '+accountRole;
 document.body.classList.toggle('gustavo-readonly-panel',gustavo);
 document.querySelector('.workspace-nav').hidden=gustavo;
 for(const link of document.querySelectorAll('[data-page="today"]'))link.hidden=!isSaas();
 document.querySelector('.agent-nav').hidden=gustavo||(isSaas()&&(!user||!agentId));
 updateShellNavigation();
 authPresentation();
 syncPanelAssistant();
}
function authPresentation(){
 const active=config?.mode!=='local'&&(!user||authScreen==='update'||!!invitation);
 document.body.classList.toggle('auth-screen',active);
 if(active)document.title=(invitation&&authScreen!=='update'?'Convite':authScreen==='request'?'Recuperar senha':authScreen==='update'?(recovery?.kind==='invite'?'Ativar sua conta':'Definir senha'):'Entrar')+' · Doers';
}
function updateShellNavigation(){
 const current=page();if(document.body.dataset.area!==current){document.body.dataset.area=current;placeSidebar();}
 document.body.toggleAttribute('data-external-workspace',usesExternalWorkspace());
 const global=['welcome','today','office','conversations','team','work','organization','assistant-consent','whatsapp-onboarding'].includes(current);
 const settingsTab=document.querySelector('#breadcrumb-settings-tab'),settingsSeparator=document.querySelector('#breadcrumb-settings-separator');
 const settingsIntegration=current==='organization'&&organizationTab()==='integrations';
 settingsTab.hidden=settingsSeparator.hidden=!settingsIntegration;
 const selected=agents.find(a=>a.id===agentId),org=organizations.find(o=>o.id===organizationId);
 refresh.hidden=isSaas()&&(!user||authScreen==='update'||(current==='connections'&&org?.role==='owner'&&!!whatsappManagementURL(selected)));
 document.querySelector('#breadcrumb-agent').textContent=current==='intelligence'?'Agents':global?(org?.name||'Seu escritório'):(selected?.name||'Steve');
 document.querySelector('#breadcrumb-area').textContent=current==='intelligence'?`${selected?.name||'Agente'} · IA e modelo`:
  current==='connections'&&isSaas()?'Messaging':areaNames[current]||'Seu espaço';
 document.querySelectorAll('[data-page]').forEach(link=>{const active=link.dataset.page===current||(link.dataset.page==='team'&&current==='intelligence')||(link.dataset.page==='knowledge'&&['memory','rules'].includes(current));link.classList.toggle('active',active);if(active)link.setAttribute('aria-current','page');else link.removeAttribute('aria-current')});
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
 if(integrationConnectionRoute(location.hash))leaveIntegrationLink();
 if(page()==='whatsapp-onboarding')history.replaceState(history.state,'','#connections');
 closeMobileNavigation();contextId++;agentId=id;query='';filter='all';clearData({keepOrganization:page()==='organization'});shell();agentPicker.querySelector('button')?.focus({preventScroll:true});await load();
}
async function api(url,{signal,method='GET',body,isCurrent,expectedActor,image=false,authorization,onAuthorization,keepalive=false,onLine}={}){
 if(isCurrent&&!isCurrent())throw new DOMException('O espaço mudou.','AbortError');
 // Reading line by line lasts as long as the answer; the rest has 15 seconds.
 signal=onLine?signal:signal||AbortSignal.timeout(15000);
 const headers={'X-Doers-Client':'panel'};
 if(authorization){if(authorization!=='none')headers.Authorization=authorization}
 else if(isSaas()&&url!=='/api/config'){const result=await auth.auth.getSession();if(result.error||!result.data.session){const e=new Error('Sua sessão expirou. Entre novamente.');e.status=401;throw e}if(expectedActor&&result.data.session.user?.id!==expectedActor)throw new DOMException('A conta mudou.','AbortError');headers.Authorization='Bearer '+result.data.session.access_token}
 if(isCurrent&&!isCurrent())throw new DOMException('O espaço mudou.','AbortError');
 if(body!==undefined)headers['Content-Type']='application/json';
 onAuthorization?.(headers.Authorization);
 const response=await fetch(url,{headers,method,body:body===undefined?undefined:JSON.stringify(body),cache:'no-store',signal,keepalive});
 if(!response.ok){let message='Não foi possível consultar os dados.',code='';try{const body=await response.json();if(typeof body?.detail?.message==='string')message=body.detail.message;code=body?.detail?.code||''}catch{}const e=new Error(message);e.status=response.status;e.code=code;throw e}if(onLine)return readLines(response,onLine);return image?response.blob():response.json();
}
async function readLines(response,onLine){
 const reader=response.body.pipeThrough(new TextDecoderStream()).getReader();let held='';
 for(;;){const {done,value}=await reader.read();held+=value||'';const lines=held.split('\n');held=done?'':lines.pop();for(const line of lines)if(line.trim())onLine(JSON.parse(line));if(done)return;}
}
const get=(url,signal)=>api(url,{signal});
const agentURL=(resource,id=agentId,org=organizationId)=>agentResourceURL(resource,id,org,agents,isSaas());
// The target is always (organization, binding, Hermes profile). The default
// profile is checked like any other: missing or divergent identity is refused.
const confirmsAgent=(result,id=agentId,org=organizationId)=>{if(!isSaas())return !!result;const {parentId,profileId}=agentIdentity(id,agents);return result?.organization_id===org&&result.agent_id===parentId&&result.profile_id===profileId;};
async function readAgent(resource,id=agentId,org=organizationId){
 const result=await get(agentURL(resource,id,org));
 if(!confirmsAgent(result,id,org))throw new Error('O serviço não confirmou os dados deste agente. Atualize para tentar novamente.');
 return result;
}
function failure(e){return e.name==='AbortError'?'A consulta demorou demais. Tente atualizar.':e instanceof TypeError?'A conexão está indisponível. Verifique se o serviço está em execução e tente novamente.':e.message||'Não foi possível consultar os dados.'}
async function loseSession(){await leaveAuthFlow('login','Sua sessão expirou. Entre novamente.')}
async function logout(){if(conversationsRoute()?.[1])history.replaceState(null,'','#conversations');else if(page()==='welcome')history.replaceState(null,'','#today');await leaveAuthFlow('login')}
function leaveIntegrationLink(){
 history.replaceState(history.state,'','#integrations');
}
async function selectOrganization(id,route=null){
 if(authScreen==='update'||hasPendingActions()||!organizations.some(o=>o.id===id))return;
 if(!route&&integrationConnectionRoute(location.hash))leaveIntegrationLink();
 if(!route&&page()==='whatsapp-onboarding')history.replaceState(history.state,'','#connections');
 // A conversation belongs to one company, so its address does not follow the person to another.
 if(organizationId&&organizationId!==id&&conversationsRoute()?.[1])history.replaceState(null,'','#conversations');
 const ticket=++contextId;organizationId=id;agentId='';agents=[];catalogParents=[];catalogProfiles={};query='';filter='all';clearData();loading=true;shell();render();
 try{
  const result=await get('/api/agents?organization_id='+encodeURIComponent(id));
  if(ticket!==contextId)return;
  catalogParents=result.agents||[];
  if(isGustavoWorkspace())agents=catalogParents;else await loadAgentCatalog(ticket);
  if(ticket!==contextId)return;
  const onboarding=whatsappOnboardingRoute(location.hash),connection=integrationConnectionRoute(location.hash),place=conversationPlace();
  agentId=onboarding?.agentId?agents.find(agent=>agent.parent_id===onboarding.agentId&&agent.profile_id===onboarding.profileId)?.id||'':
   connection?.organizationId===id?(agents.find(agent=>agent.id===connection.agentId&&agent.profile_id==='default')?.id||''):((place?.organizationId===id&&agents.find(agent=>agent.id===place.agentId)||agents[0])?.id||'');
  if(agentId&&!route&&!isGustavoWorkspace())await offerWhatsAppOnboarding(ticket);
  if(ticket!==contextId)return;
  loading=false;shell();if(agentId)await load();else render();
 }
 catch(e){if(ticket!==contextId)return;if(e.status===401){await loseSession();return}loading=false;error=failure(e);shell();render()}
}
async function loadContext(preferred=''){
 if(authScreen==='update')return;
 const ticket=++contextId;clearData();loading=true;organizations=[];agents=[];organizationId='';agentId='';shell();render();
 try{
  const session=await get('/api/session'),signed=(await auth.auth.getSession()).data.session?.user;if(ticket!==contextId)return;
  // The server answers only who the person is; the name to show comes from the account the browser signed in with.
  user=signed?.id===session.user?.id?{...session.user,user_metadata:signed.user_metadata}:session.user;
  const result=await get('/api/organizations');if(ticket!==contextId)return;organizations=result.organizations||[];loading=false;
  const onboarding=whatsappOnboardingRoute(location.hash),connection=integrationConnectionRoute(location.hash);
  const place=conversationPlace(),target=onboarding?organizations.find(organization=>organization.id===onboarding.organizationId&&organization.role==='owner'):
   connection?organizations.find(organization=>organization.id===connection.organizationId):organizations.find(organization=>organization.id===(preferred||place?.organizationId))||organizations[0];
  if(target)await selectOrganization(target.id,onboarding||connection);else{shell();render()}
 }
 catch(e){if(ticket!==contextId)return;if(e.status===401){await loseSession();return}loading=false;error=failure(e);shell();render()}
}
async function load(){
 if(hasPendingActions())return;
 if(authScreen==='update')return;
 if(isSaas()&&!user)return;
 if(isSaas()&&!organizationId){await loadContext();return}
 if(page()==='assistant-consent'){render();return}
 if(isSaas()&&!agentId){await selectOrganization(organizationId);return}
 if(isGustavoWorkspace()){loading=false;error=null;render();return}
 if((isIntegrationPage(page())||['welcome','today','office','conversations','work','team','organization'].includes(page()))&&isSaas()){loading=false;refresh.disabled=false;render();return}
 const id=++requestId,context=contextId;loading=true;data=null;error=null;routineActions=new Map();memoryActions=new Map();status.textContent='Status desconhecido';count.textContent='—';refresh.disabled=true;render();
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),15000);
 try{
  let agent,routines,observed;
  const base=agentURL('routines');
  const results=await Promise.allSettled([get(base,controller.signal),get(agentURL('processes'),controller.signal),get(agentURL('runtime'),controller.signal),get(agentURL('memory'),controller.signal),...(isSaas()?[]:[get('/api/agents',controller.signal)])]);
  if(id!==requestId||context!==contextId)return;
  const unauthorized=results.find(r=>r.status==='rejected'&&r.reason.status===401);if(unauthorized)throw unauthorized.reason;
  const identity=agentIdentity(agentId,agents);
  if(isSaas()&&results[1].status==='fulfilled'&&!matchesProcessScope(results[1].value,organizationId,identity))throw new Error('O serviço não confirmou as skills deste agente.');
  if(isSaas()&&results.some(r=>r.status==='fulfilled'&&!confirmsAgent(r.value)))throw new Error('O serviço não confirmou os dados deste agente. Atualize para tentar novamente.');
  if(results[0].status==='rejected'&&!['connections','intelligence'].includes(page()))throw results[0].reason;
  routines=results[0].status==='fulfilled'?results[0].value:null;
  if(isSaas()){agent=agents.find(a=>a.id===agentId);observed=routines?.observed_at}
  else{if(results[4].status==='rejected')throw results[4].reason;agent=results[4].value.agents?.find(a=>a.id==='steve');observed=results[4].value.observed_at}
  if(!agent)throw new Error('Resposta do serviço incompleta.');
  if(!Array.isArray(routines?.routines)){if(!['connections','intelligence'].includes(page()))throw new Error('Resposta do serviço incompleta.');routines=null}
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
function resetContext(){nameDialog?.close();nameDialog=null;catalogParents=[];catalogProfiles={};contextId++;clearData();whatsappOnboardingNotice=null;whatsappOnboardingSkipped.clear();user=null;organizations=[];agents=[];organizationId='';agentId='';loading=false}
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
const INVITATION='doers-organization-invite';
function captureInvitation(){
 const route=inviteRoute(location.hash);
 if(route){
  invitation=route;try{sessionStorage.setItem(INVITATION,route.token)}catch{}
  history.replaceState(history.state,'',location.pathname+location.search);
 }else if(!invitation){try{const token=sessionStorage.getItem(INVITATION);if(token)invitation={token}}catch{}}
}
function disposeInvitation(){invitationView?.destroy();invitationView=null;invitationKey=''}
function forgetInvitation(){disposeInvitation();invitation=null;try{sessionStorage.removeItem(INVITATION)}catch{}}
async function leaveInvitation(organization=''){
 forgetInvitation();authScreen='login';
 const {data}=await auth.auth.getSession();
 if(data.session){user=data.session.user;await loadContext(organization)}else{shell();render()}
}
function renderInvitation(){
 const key=invitation.token+'/'+(user?.id||'');
 if(invitationView&&invitationKey===key&&content.querySelector('.auth-entry'))return;
 disposeInvitation();invitationKey=key;
 invitationView=mountInvitation(content,{token:invitation.token,actor:user,auth:auth.auth,request:api,card:authCard,failure,
  onEntered:(organization,email)=>{loginAccounts?.remember(email);history.replaceState(history.state,'','#welcome');return leaveInvitation(organization)},
  onLeave:()=>leaveInvitation(),onSwitchAccount:()=>leaveAuthFlow('login')});
}
async function boot(){
 content.innerHTML='<div class="card empty-state" role="status">Abrindo a plataforma…</div>';
 const callback=callbackInfo();let authBooting=true,recoveryEventId=null,eventKind='recovery',inviteCallbackPending=callback.invite;
 try{
  config=await get('/api/config');if(!['local','supabase'].includes(config.mode))throw new Error('Modo de operação inválido.');shell();
  if(!config.configured)throw new Error('A plataforma está aguardando a configuração de acesso. Nenhum dado de agente foi liberado.');
  if(!isSaas()){sessionReady=true;await load();return}
  captureInvitation();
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
  if(user&&!invitation)await loadContext();else{shell();render()}
 }catch(e){
  if(callback.present)cleanCallbackURL();
  bootError=failure(e);sessionReady=true;render();
 }
}
function render(){try{renderPage();}finally{syncPanelAssistant();}}
function renderPage(){
 if(page()!=='team'||!user||authScreen==='update')disposeAgentEditor();
 if(!isIntegrationPage(page())||!user||authScreen==='update')disposeIntegrations();
 if(page()!=='organization'||!user||authScreen==='update')disposeOrganizationSettings();
 if(page()!=='assistant-consent'||!user||authScreen==='update')disposeAssistantConsent();
 if(page()!=='intelligence'||loading||error||!data||(isSaas()&&!user)||authScreen==='update')disposeProvider();
 if(!['knowledge','rules'].includes(page())||loading||error||!data||(isSaas()&&!user)||authScreen==='update')disposeLearnings();
 if((page()!=='work'&&!(page()==='office'&&officeResources.has('work')))||!user||authScreen==='update')disposeWork();
 authPresentation();
 if(page()!=='today'||!user||authScreen==='update')disposeToday();
 if(page()!=='welcome'||!user||authScreen==='update')disposeWelcome();
 if(!isOfficeArea(page())||!user||authScreen==='update')disposeOffice();
 if(bootError){content.innerHTML=heading('Configuração pendente',bootError);return}
 if(!sessionReady)return;
 if(isSaas()&&authScreen==='update'){disposeInvitation();renderNewPassword();return}
 if(isSaas()&&invitation){renderInvitation();return}
 if(isSaas()&&!user){if(authScreen==='request')renderResetRequest();else renderLogin();return}
 if(isGustavoWorkspace()){renderGustavoAgentCard();return}
 if(usesExternalWorkspace()&&page()==='work'){
  history.replaceState(null,'','#integrations');
  workDraft=null;
 }
 const onboardingTarget=whatsappOnboardingRoute(location.hash);
 const selectedAgent=agents.find(agent=>agent.id===agentId);
 if(onboardingTarget&&onboardingTarget.organizationId===organizationId&&currentRole()==='owner'&&
    onboardingTarget.agentId===selectedAgent?.parent_id&&onboardingTarget.profileId==='default'&&whatsappManagementURL(selectedAgent)){
  history.replaceState(history.state,'','#connections');
 }
 const current=page();updateShellNavigation();document.querySelector('.agent-heading').hidden=['welcome','today','conversations','team','integrations','organization','assistant-consent','whatsapp-onboarding'].includes(current);
 if(current==='assistant-consent'&&isSaas()&&!loading&&!error){renderAssistantConsent();return}
 if(current==='organization'&&isSaas()&&organizationId&&(!loading||organizationTab()==='general')){renderOrganizationSettings();return}
 const connection=integrationConnectionRoute(location.hash);
 if(connection&&(!isSaas()||organizationId!==connection.organizationId||agentId!==connection.agentId||agentIdentity(agentId,agents).profileId!=='default')){
  disposeIntegrations();content.innerHTML=heading('Conectar ferramenta',loading?'Carregando o espaço de trabalho…':error||'Esta conta não tem acesso ao agente indicado no link.');return;
 }
 if(current==='whatsapp-onboarding'){
  const target=onboardingTarget,identity=agentIdentity(agentId,agents);
  if(isSaas()&&target?.organizationId===organizationId&&currentRole()==='owner'){
   if(!target.agentId&&!loading){renderWhatsAppOnboardingChoice();return;}
   if(target.agentId===identity.parentId&&target.profileId===identity.profileId&&agents.some(a=>a.id===agentId)){renderTenantConnections();return;}
  }
  content.innerHTML=heading('Configuração do WhatsApp',loading?'Abrindo o espaço de trabalho…':'Esta conta precisa ser responsável pelo espaço e ter acesso ao agente indicado.')+(!loading?'<a class="btn btn-secondary" href="#conversations">Ir para o Chat</a>':'');
  return;
 }
 if(isIntegrationPage(current)&&isSaas()&&organizationId&&agentId&&agents.some(a=>a.id===agentId)){renderTenantConnections();return}
 if(current==='team'&&isSaas()&&organizationId&&agentId&&agents.some(a=>a.id===agentId)){void renderAgentEditor();return}
 if(current==='welcome'&&isSaas()&&!loading&&!error&&organizationId&&agents.length){renderWelcome();return}
 if(current==='today'&&isSaas()&&!loading&&!error&&organizationId&&agentId&&agents.some(a=>a.id===agentId)){renderToday();return}
 if(isOfficeArea(current)&&isSaas()&&organizationId&&agentId&&agents.some(a=>a.id===agentId)){if(current==='office')renderOfficeArea();else renderConversationsArea();return}
 if(current==='work'&&isSaas()&&organizationId&&agentId&&agents.some(a=>a.id===agentId)){void renderWorkArea();return}
 if(loading&&current==='conversations'){content.innerHTML='<div class="cv-page" role="status"><span class="oa-sr-only">Abrindo suas conversas…</span></div>';return}
 if(loading&&['welcome','today'].includes(current)){content.innerHTML='<div class="cv-page td-page" role="status"><span class="oa-sr-only">Abrindo o seu dia…</span></div>';return}
 if(loading){content.innerHTML='<div class="card empty-state" role="status">Consultando dados…</div>';return}
 if(error){content.innerHTML=heading('Não foi possível carregar os dados',error)+'<button class="btn btn-secondary" data-retry>Tentar novamente</button>';content.querySelector('[data-retry]').onclick=load;return}
 if(isSaas()&&!organizations.length){content.innerHTML=heading('Sua conta não tem acesso a nenhuma empresa','Você entrou, mas nenhuma empresa está liberada para esta conta agora. Se você esperava ver uma, fale com o responsável por ela.')+'<button class="btn btn-secondary" data-retry>Verificar acesso</button>';content.querySelector('[data-retry]').onclick=loadContext;return}
 if(isSaas()&&!agents.length){content.innerHTML=heading('Nenhum agente cadastrado','Esta empresa ainda não tem agentes disponíveis.');return}
 if(!data){void load();return}
 if(!data.routines&&!['connections','intelligence'].includes(current)){void load();return}
 if(current==='overview')renderOverview();
 else if(current==='routines')renderRoutines();
 else if(current==='processes')renderProcesses();
 else if(current==='connections')renderConnections();
 else if(current==='intelligence'){if(!providerView||!content.querySelector('#provider-root')?.isConnected)renderIntelligence()}
 else if(current==='memory')renderMemory();
 else if(['knowledge','rules'].includes(current)){if(!learningsView||!content.querySelector(`[data-knowledge="${current}"]`)?.isConnected)renderKnowledge(current)}
 else content.innerHTML=heading('Área não encontrada','Escolha uma área no menu do agente.');
}
function disposeOffice(){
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
const personName=()=>cleanName(user?.user_metadata?.full_name||user?.user_metadata?.name);
async function saveName(name){
 const actor=user?.id,{data,error:refused}=await auth.auth.updateUser({data:{full_name:name}});
 if(user?.id!==actor)return;
 if(refused||data?.user?.id!==actor){
  // Trying again does not bring an ended session back.
  if([401,403].includes(refused?.status)||refused?.name==='AuthSessionMissingError')void loseSession();
  throw refused||new Error('Nome não salvo.');
 }
 user={...user,user_metadata:data.user.user_metadata};shell();
 // Written in the menu or in the page, the name shows at once where the person is.
 if(page()==='welcome'&&welcomeView){disposeWelcome();render();}
 else if(page()==='today'&&todayView){disposeToday();render();}
}
let nameDialog=null;
function editName(){
 closeAccount(true);
 nameDialog=openNameDialog({name:personName(),onName:saveName,onDone:()=>{if(['welcome','today'].includes(page()))content.querySelector('h1')?.focus({preventScroll:true});}});
}
let welcomeView=null,welcomeKey='';
function disposeWelcome(){welcomeView?.destroy();welcomeView=null;welcomeKey='';}
function renderWelcome(){
 const org=organizationId,actor=user.id,key=org+'/'+actor;
 if(welcomeView&&welcomeKey===key)return;
 disposeWelcome();welcomeKey=key;
 const current=()=>org===organizationId&&actor===user?.id&&page()==='welcome'&&!hasPendingActions();
 // The welcome is seen once: going back does not return to it.
 const leave=hash=>location.replace(hash);
 welcomeView=mountWelcome(content,{name:personName(),company:organizations.find(item=>item.id===org)?.name||'',role:currentRole(),agents,onName:saveName,
  onToday:()=>{if(current())leave('#today');},
  onPick:id=>{if(!current()||!agents.some(agent=>agent.id===id))return;if(id!==agentId){agentId=id;clearData();shell();}leave('#conversations/new');}});
}
let todayView=null,todayKey='',todayMemory=null;
function disposeToday(){todayView?.destroy();todayView=null;todayKey='';}
function renderToday(){
 const org=organizationId,actor=user,context=contextId,key=org+'/'+actor.id;
 if(todayView&&todayKey===key)return;
 disposeToday();todayKey=key;if(todayMemory?.key!==key)todayMemory={key};
 const current=()=>context===contextId&&org===organizationId&&actor.id===user?.id;
 const read=async(url,confirmed)=>{
  const result=await get(url);
  if(!current())throw new DOMException('A empresa mudou.','AbortError');
  if(!confirmed(result))throw new Error('O serviço não confirmou os dados desta empresa.');
  return result;
 };
 // Conversations, tasks and rules belong to one agent; the address only makes sense with it chosen.
 const choose=id=>{
  if(!current()||hasPendingActions()||!agents.some(a=>a.id===id))return false;
  // Another agent of the same company: what Hoje already knows is still right.
  if(id!==agentId){const known=todayMemory;agentId=id;clearData();todayMemory=known;shell();}
  return true;
 };
 todayView=mountToday(content,{name:firstName(personName()),onName:editName,userId:actor.id,
  canWrite:['owner','operator'].includes(currentRole()),owner:currentRole()==='owner',parents:catalogParents.filter(parent=>agents.some(a=>(a.parent_id||a.id)===parent.id)),agents:()=>agents,memory:todayMemory,
  read:async(parentId,resource,parameters={})=>{const answer=await read(agentURL(resource,parentId,org)+Object.entries(resource==='office/conversations'?{kind:'chat',...parameters}:parameters).map(([name,value])=>'&'+name+'='+encodeURIComponent(value)).join(''),result=>result?.organization_id===org&&result.agent_id===parentId);return resource==='office/conversations'?withoutMeetings(answer):answer;},
  readRules:id=>read(agentURL('rules',id,org),result=>confirmsAgent(result,id,org)),
  onExpired:()=>void loseSession(),
  onNew:id=>{if(choose(id||agentId))location.hash='conversations/new';},
  onOpen:item=>{
   const target=item.agentId||(agentIdentity(agentId,agents).parentId===item.parentId?agentId:agents.find(a=>a.parent_id===item.parentId)?.id);
   if(!choose(target))return;
   location.hash=item.target==='work'?'work/tasks/'+item.id:item.target==='rule'?'rules':'conversations/'+item.id;
  }});
}
function renderConversationsArea(){
 // An older entry of the history may name a conversation of the company the person has left.
 if(conversationsRoute()?.[1]&&history.state?.conversationOrganization&&history.state.conversationOrganization!==organizationId)history.replaceState(null,'','#conversations');
 else if(conversationsRoute()?.[1])history.replaceState({...history.state,conversationOrganization:organizationId},'',location.hash);
 const key=organizationId+'/'+agentId+'/conversations',route=conversationsRoute()?.[1]||'';
 // Only a new address moves the person; redrawing the panel never does.
 if(officeView&&officeKey===key){if(route!==conversationRoute){conversationRoute=route;officeView.route(route);}showOnboardingNotice();return;}
 disposeOffice();officeKey=key;conversationRoute=route;
 document.querySelector('.agent-heading').hidden=true;
 const actor=user;
 rememberConversationPlace();
 officeView=mountConversations(content,{listHost:document.querySelector('#conversation-list'),route,
  selectedProfile:agentIdentity(agentId,agents).profileId,readOnly:!['owner','operator'].includes(currentRole()),
  userName:()=>personName()||user?.email||'',
  onRoute:routeConversation,onOpenArea:openAgentArea,onRetryTeam:()=>void loadOfficeData(true),onContextChange:()=>syncPanelAssistant(),
  onAction:officeAction,onLive:officeLive,onModels:loadChatModels,onRules:loadRulesChange,onCreateWork:prepareWork,onWork:workBeside});
 showOnboardingNotice();
 void loadOfficeData();
}
// An id alone does not say the company. This tab remembers it, so that a reload opens the same conversation.
const CONVERSATION_PLACE='doers-conversation-place';
function rememberConversationPlace(){try{sessionStorage.setItem(CONVERSATION_PLACE,JSON.stringify({actorId:user.id,organizationId,agentId}));}catch{}}
function conversationPlace(){
 if(!conversationsRoute()?.[1])return null;
 let place=null;try{place=JSON.parse(sessionStorage.getItem(CONVERSATION_PLACE)||'null');}catch{}
 // Another account in the same tab starts from its own list.
 if(place&&place.actorId!==user?.id){history.replaceState(null,'','#conversations');return null;}
 return place;
}
// The address follows the open conversation, so the phone's back gesture returns to the list.
function routeConversation(id,{replace=false,back=false}={}){
 if(page()!=='conversations')return;
 const hash='#conversations'+(id?'/'+id:'');
 if(location.hash===hash)return;
 if(!id&&history.state?.fromConversationList){history.back();return;}
 // Closing a thread goes back to the channel it was opened from, and leaves no extra step in the history.
 if(back&&history.state?.from===hash){history.back();return;}
 conversationRoute=id;
 const conversationOrganization=organizationId;
 if(replace||back||!id)history.replaceState(id?{...history.state,conversationOrganization}:null,'',hash);
 else history.pushState({fromConversationList:location.hash==='#conversations',from:location.hash,conversationOrganization},'',hash);
}
// On a computer the list is already there, so the menu item adds nothing to the history.
document.querySelector('.workspace-nav a[href="#conversations"]').addEventListener('click',event=>{
 if(event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
 if(page()==='conversations'&&conversationsRoute()?.[1]&&content.querySelector('.cv-page')&&!window.matchMedia('(max-width: 760px)').matches)event.preventDefault();
});
function renderOfficeArea(){
 const key=organizationId+'/'+agentId+'/office';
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
 officeView=mountOffice(content,{data:null,readOnly:!['owner','operator'].includes(currentRole()),onContextChange:()=>syncPanelAssistant(),onRefresh:()=>loadOfficeData(true),onAction:officeAction,onModels:loadChatModels,onRules:loadRulesChange,onToggleNavigation:()=>setOfficeNavigation(!document.body.classList.contains('office-nav-open')),onCreateWork:prepareWork,onReadComputerFrame:readComputerFrame,onControlComputer:controlComputer,onOpenResource:openOfficeResource,onNavigate:(target,_id,profile)=>{if(!['overview','routines','processes','memory','connections','work','intelligence','team','integrations'].includes(target))return;const parent=agentIdentity(agentId,agents).parentId;const wanted=agents.find(a=>a.parent_id===parent&&a.profile_id===profile);if(wanted&&wanted.id!==agentId){contextId++;agentId=wanted.id;clearData();shell();}if(target==='team')agentEditorSelected=profile;location.hash=target}});
 void loadOfficeData();
}
function showOnboardingNotice(){
 const recorded=whatsappOnboardingNotice,existing=content.querySelector('[data-whatsapp-onboarding-notice]');
 if(!conversationsRoute()||recorded?.organizationId!==organizationId||recorded.actorId!==user?.id){existing?.remove();return;}
 const notice=existing||document.createElement('p');
 notice.className='live-note';
 notice.setAttribute('role','status');notice.dataset.whatsappOnboardingNotice='';
 notice.textContent=recorded.message;
 if(!existing)content.querySelector('.cv-notices')?.append(notice);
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
 if(!result||result.organization_id!==org||result.agent_id!==parent||(result.profile_id!==profile&&!(profile==='default'&&result.profile_id===undefined)))throw new Error('O serviço não confirmou os modelos deste agente.');
 return result;
}
// When an official rule last changed in this agent, so an older conversation can say so.
async function loadRulesChange(profile){
 const context=contextId,org=organizationId,parent=agentIdentity(agentId,agents).parentId;
 const selected=agents.find(item=>item.parent_id===parent&&item.profile_id===profile);
 if(!user||!isSaas()||!org||!selected)return null;
 const result=await api(agentURL('rules',selected.id,org));
 return context===contextId&&confirmsAgent(result,selected.id,org)?result.changed_at:null;
}
/** The delivery of a task, its approval and the request of a change, asked from a conversation. */
function taskRequest(action,payload){
 const task='work/'+encodeURIComponent(payload.work_id);
 if(action==='work_deliveries')return {resource:task+'/deliveries',method:'GET',parameters:{limit:1}};
 if(action==='work_approve')return {resource:task+'/deliveries/'+encodeURIComponent(payload.delivery_id)+'/approve',method:'POST',body:payload.body,parameters:{}};
 if(action==='work_comment')return {resource:task+'/comments',method:'POST',body:payload.body,parameters:{}};
 return null;
}
async function officeAction(action,payload={}){
 const context=contextId,org=organizationId,id=agentId,key=officeKey;
 if(!user||!isSaas()||!org||!id||!isOfficeArea(page()))throw new Error('Abra suas conversas para continuar.');
 if(action==='upload'||action==='media')return officeMediaAction(action,payload,{context,org,id,key});
 let resource='office/conversations',method='GET',body,parameters={};
 if(action==='create'){method='POST';body=payload}
 else if(action==='message'){resource+='/'+encodeURIComponent(payload.conversation_id)+'/messages';method='POST';const {conversation_id,...values}=payload;body=values}
 else if(action==='get'){resource+='/'+encodeURIComponent(payload.conversation_id);if(payload.before)parameters.before=payload.before}
 else if(action==='review'){resource+='/'+encodeURIComponent(payload.conversation_id)+'/review';method='POST';body={result_id:payload.result_id}}
 else if(action==='close'){resource+='/'+encodeURIComponent(payload.conversation_id)+'/close';method='POST';body={round_id:payload.round_id}}
 else if(action==='archive'||action==='delete'){resource+='/'+encodeURIComponent(payload.conversation_id)+'/'+action;method='POST';body=action==='archive'?{archived:payload.archived}:{}}
 else if(action==='stop'||action==='recheck'){resource='office/runs/'+encodeURIComponent(payload.run_id)+'/'+action;method='POST';body={}}
 else if(action==='steer'){const {run_id,...values}=payload;resource='office/runs/'+encodeURIComponent(run_id)+'/steer';method='POST';body=values}
 else if(action==='approval'){resource='office/runs/'+encodeURIComponent(payload.run_id)+'/approval';method='POST';body={request_id:payload.request_id,choice:payload.choice}}
 else if(action==='discard'){resource='office/attachments/'+encodeURIComponent(payload.attachment_id)+'/discard';method='POST';body={}}
 else if(action==='work_update'){resource='work/'+encodeURIComponent(payload.work_id);method='PATCH';body=payload.body}
 else if(action==='work_execute'){resource='work/'+encodeURIComponent(payload.work_id)+'/execution';method='POST';body=payload.body}
 else if(taskRequest(action,payload))({resource,method,body,parameters}=taskRequest(action,payload));
 else if(action==='work_get')resource='work/'+encodeURIComponent(payload.work_id);
 else if(action==='work_cards'){resource='work/cards';parameters.ref=payload.refs}
 else if(action==='work_cards_find'){resource='work/cards/search';parameters={kind:payload.kind,q:payload.q||''}}
 else if(action==='list'){if(payload.kind)parameters.kind=payload.kind;if(payload.cursor)parameters.cursor=payload.cursor}
 else if(action.startsWith('channel_')&&channelRequest(action,payload))({resource,method,body,parameters}=channelRequest(action,payload));
 else throw new Error('Ação do escritório indisponível.');
 const url=new URL(agentURL(resource,id,org),location.origin);for(const [name,value] of Object.entries(parameters))for(const one of [value].flat())url.searchParams.append(name,String(one));
 const result=await api(url.pathname+url.search,{method,body});
 if(context!==contextId||org!==organizationId||id!==agentId||key!==officeKey||!isOfficeArea(page()))throw new DOMException('O escritório mudou.','AbortError');
 return action==='get'?openedConversation(result):withoutMeetings(result);
}

/** The answer as it is written. Whoever leaves the company or the page stops reading it. */
async function officeLive({conversation_id,run_id},{signal,onLine}){
 const context=contextId,org=organizationId,id=agentId,key=officeKey,here=()=>context===contextId&&org===organizationId&&id===agentId&&key===officeKey&&isOfficeArea(page());
 if(!user||!isSaas()||!org||!id||!here())throw new Error('Abra suas conversas para continuar.');
 const stop=new AbortController(),leave=()=>stop.abort();signal?.addEventListener('abort',leave);if(signal?.aborted)leave();
 try{await api(agentURL(`office/conversations/${encodeURIComponent(conversation_id)}/runs/${encodeURIComponent(run_id)}/live`,id,org),{signal:stop.signal,isCurrent:here,onLine:line=>{if(here())onLine(line);else leave();}});}
 finally{signal?.removeEventListener('abort',leave);}
}

async function officeMediaAction(action,payload,{context,org,id,key}){
 const controller=new AbortController(),signal=controller.signal;
 let attachmentId=null,confirmed=false;
 const current=()=>context===contextId&&org===organizationId&&id===agentId&&key===officeKey&&isOfficeArea(page())&&!!user;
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
   // The file of a delivery comes through its task, and a file of a channel through the channel: both are the company's. Any other belongs to one person.
   const file='/'+encodeURIComponent(payload.attachment_id)+'/content',address=payload.work_id?agentURL('work/'+encodeURIComponent(payload.work_id)+'/attachments/'+encodeURIComponent(payload.attachment_id)+'/content',id,org):payload.channel_id?agentURL('office/channels/'+encodeURIComponent(payload.channel_id)+'/files'+file,id,org):urlFor(file);
   const response=await fetch(address,{headers,cache:'no-store',signal});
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
 if(!isOfficeArea(page())||!user||!officeView||!organizationId||!agentId)return;
 if(officeBusy&&!force)return;
 if(document.hidden&&!force){clearTimeout(officeTimer);officeTimer=setTimeout(()=>loadOfficeData(),15000);return}
 clearTimeout(officeTimer);officeAbort?.abort();
 const epoch=++officeEpoch,key=officeKey,org=organizationId,id=agentId,context=contextId;
 const controller=new AbortController();officeAbort=controller;const timeout=setTimeout(()=>controller.abort(),12000);
 officeBusy=true;officeError='';officeView.update(officeData,{loading:true,error:''});
 const current=()=>epoch===officeEpoch&&context===contextId&&org===organizationId&&id===agentId&&key===officeKey&&isOfficeArea(page())&&!!officeView&&!!user;
 try{
  const result=await get(agentURL('office',id,org),controller.signal);
  if(!current())return;
  if(!Array.isArray(result.profiles)||result.organization_id!==org||result.agent_id!==agentIdentity(id,agents).parentId)throw new Error('Resposta do escritório incompleta.');
  officeData=result;syncPanelAssistant();profileCache={key:org+'/'+id,profiles:result.profiles};officeView.update(result,{loading:false,error:''});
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
 const rows=snapshot.routines;data.routines=snapshot;data.agent={...data.agent,routines_total:rows.length,routines_enabled:rows.filter(r=>r.enabled).length,routines_paused:rows.filter(r=>r.state==='paused').length,routines_attention:rows.filter(r=>r.needs_attention||overdue(r)).length};count.textContent=String(rows.length);
}
function renderOverview(){
 const {agent,routines,runtime}=data;
 const ticket=contextId,org=organizationId,id=agentId;
 content.innerHTML=heading('Overview','Acompanhe as rotinas e os sinais disponíveis deste agente.')+`<div class="stat-grid"><div class="stat"><div class="stat-top">Rotinas configuradas</div><div class="stat-value">${esc(agent.routines_total)}</div></div><div class="stat"><div class="stat-top">Ativas</div><div class="stat-value">${esc(agent.routines_enabled)}</div></div><div class="stat"><div class="stat-top">Pausadas</div><div class="stat-value">${esc(agent.routines_paused)}</div></div></div><section class="card live-panel"><h3>Estado observado</h3><p>${esc(runtime?.scheduler?.status==='observed'?'Sinal recente do agendador':agent.runtime_label||'Sem confirmação de atividade do agente')}</p><p>O sinal do agendador informa apenas sua atividade. A saúde completa do agente e a entrega de mensagens precisam de confirmação própria.</p><dl>${detail('Rotinas que precisam de atenção',agent.routines_attention)}${detail('Último sinal do agendador',fmt(runtime?.scheduler?.last_seen_at||agent.scheduler_last_seen_at))}${detail('Consulta atualizada em',fmt(data.observed))}${detail('Fonte de rotinas atualizada em',fmt(routines.source_updated_at))}</dl><div class="live-inline-links"><a class="text-link" href="#routines">Ver rotinas →</a><a class="text-link" href="#connections">Ver conexões →</a></div></section><p class="live-note">Horários em ${esc(routines.timezone||'America/Sao_Paulo')} · Fonte: ${isSaas()?'Hermes · acesso por empresa':'Hermes local · perfil default'}</p>`;
 if(isSaas()){const host=document.createElement('div');host.id='work-attention';content.prepend(host);void loadAttention(host,{ticket,org,id});}
}
function renderRoutines(){
 const {routines}=data;
 const canCreate=isSaas()&&routines.capabilities?.create===true;
 content.innerHTML=heading('Routines',canCreate?'Crie, ajuste, pause ou exclua os agendamentos deste agente.':'Ative ou pause os agendamentos quando seu acesso permitir.')+`${canCreate?routineCreateForm({processes:data.processes?.processes||[],timezone:routines.timezone||'America/Sao_Paulo',pending:routineActions.get('new')?.phase==='pending'}):''}<div class="toolbar"><label class="search-field"><input id="routine-search" type="search" placeholder="Buscar rotina..." aria-label="Buscar rotina"></label><select class="filter-select" id="routine-filter" aria-label="Filtrar rotinas"><option value="all">Todas</option><option value="active">Ativas</option><option value="paused">Pausadas</option><option value="attention">Atenção</option></select></div><p id="routine-count" class="section-summary"></p><div id="routine-feedback"></div><div id="routine-items"></div><p class="live-note">${isSaas()?'Estas rotinas pertencem ao ambiente vinculado pela Doers a este agente.':'O perfil principal inclui todas as rotinas registradas nele, inclusive nomes de outros clientes. O nome não define a quem pertence a rotina.'}</p><p class="live-note">Consulta: ${esc(fmt(routines.observed_at))} · Fonte atualizada: ${esc(fmt(routines.source_updated_at))} · Horários em ${esc(routines.timezone||'America/Sao_Paulo')}</p>`;
 const createForm=content.querySelector('[data-create-routine]');
 if(createForm){
  bindScheduleMode(createForm);
  if(routineDraft){for(const name of ['name','prompt','schedule_mode','time','expression'])if(routineDraft[name]!==undefined)createForm.elements[name].value=routineDraft[name];createForm.querySelectorAll('input[name="skills"]').forEach(input=>{input.checked=routineDraft.skills?.includes(input.value)===true});createForm.elements.schedule_mode.dispatchEvent(new Event('change'));if(routineDraft.name||routineDraft.prompt)createForm.closest('details').open=true}
  createForm.oninput=createForm.onchange=()=>{routineDraft={name:createForm.elements.name.value,prompt:createForm.elements.prompt.value,schedule_mode:createForm.elements.schedule_mode.value,time:createForm.elements.time.value,expression:createForm.elements.expression.value,skills:[...createForm.querySelectorAll('input[name="skills"]:checked')].map(input=>input.value)}};
  createForm.onsubmit=event=>{event.preventDefault();const result=readRoutineCreate(createForm,routines.timezone||'America/Sao_Paulo');if(result.error){createForm.querySelector('.field-error').textContent=result.error;return}createRoutine(result.body)};
 }
 const input=content.querySelector('#routine-search'),select=content.querySelector('#routine-filter');input.value=query;select.value=filter;input.oninput=()=>{query=input.value;renderList()};select.onchange=()=>{filter=select.value;renderList()};renderList();
}
function renderList(){
 const list=data.routines.routines.filter(r=>`${r.name} ${r.id}`.toLocaleLowerCase('pt-BR').includes(query.toLocaleLowerCase('pt-BR'))&&(filter==='all'||filter==='active'&&r.enabled||filter==='paused'&&r.state==='paused'||filter==='attention'&&(r.needs_attention||overdue(r))));
 content.querySelector('#routine-count').textContent=`${list.length} ${list.length===1?'rotina encontrada':'rotinas encontradas'}`;
 const recentAction=[...routineActions.entries()].at(-1);const recentName=recentAction&&data.routines.routines.find(r=>r.id===recentAction[0])?.name;content.querySelector('#routine-feedback').innerHTML=recentAction?`<p class="live-action-message live-action-${esc(recentAction[1].phase)}" role="status">${recentName?esc(recentName)+': ':''}${esc(recentAction[1].message)}</p>`:'';
 content.querySelector('#routine-items').innerHTML=list.length?`<div class="routine-list">${list.map(r=>{
  const action=routineActions.get(r.id),pending=action?.phase==='pending',allowed=r.capabilities?.toggle===true;
  return `<details class="live-routine" data-routine-id="${esc(r.id)}" ${openRoutines.has(r.id)?'open':''}><summary><div class="live-routine-title"><strong>${esc(r.name)}</strong>${routineBadge(r)}<span>${esc(r.schedule?.display||'Agendamento não informado')}</span></div><div class="live-next"><small>PRÓXIMA EXECUÇÃO</small>${r.enabled?esc(fmt(r.next_run_at)):'Sem próxima execução'}${overdue(r)?'<em>Horário previsto já passou</em>':''}</div><span aria-hidden="true">⌄</span></summary><div class="live-routine-body"><dl class="live-details">${detail('Estado do agendamento',stateLabel(r))}${detail('Agendamento',r.schedule?.display)}${detail('Fuso horário',r.schedule?.timezone||data.routines.timezone)}${detail('Última execução',fmt(r.last_run_at))}${detail('Último resultado',r.status_label)}${detail('Modo de execução',r.execution_mode==='agent'?'Agente':r.execution_mode==='script'?'Script':'Não informado')}${detail('Destino',destinationLabel(r.destination_kind))}${detail('Skills configuradas',r.skills?.length?r.skills.join(', '):'Nenhum informado')}</dl><div class="live-routine-controls"><button type="button" class="btn btn-secondary" data-talk-kind="routine" data-talk-id="${esc(r.id)}">${icon('chat')} Conversar sobre esta rotina</button>${allowed?`<button type="button" class="btn ${r.enabled?'btn-secondary':'btn-primary'}" data-toggle-routine="${esc(r.id)}" ${pending?'disabled':''}>${pending?'Confirmando alteração…':r.enabled?'Pausar rotina':'Ativar rotina'}</button>`:'<span class="live-note">Ativação e pausa indisponíveis para este acesso ou ambiente.</span>'}${isSaas()&&r.capabilities?.remove===true?`<button type="button" class="btn btn-danger" data-remove-routine="${esc(r.id)}" ${pending?'disabled':''}>Excluir rotina</button>`:''}<span class="live-note">Pausar impede novos disparos; uma execução já iniciada pode continuar. Ativar uma rotina atrasada pode dispará-la na próxima verificação.</span></div>${r.capabilities?.edit===true?routineEditForm(r,pending):'<p class="live-note live-controls-note">Nome e horário não podem ser alterados por este acesso ou ambiente.</p>'}<p class="live-note live-controls-note">A execução manual ainda não está disponível por esta tela.</p>${action?`<p class="live-action-message live-action-${esc(action.phase)}" role="status">${esc(action.message)}</p>`:''}${r.needs_attention&&r.last_status==='ok'?'<p class="live-attention">A entrega mais recente ou a configuração pode precisar de atenção.</p>':''}</div></details>`;
 }).join('')}</div>`:`<div class="card empty-state"><h3>${data.routines.routines.length?'Nenhuma rotina encontrada':'Nenhuma rotina configurada'}</h3><p>${data.routines.routines.length?'Não há resultados para esta busca ou filtro.':'As rotinas deste agente aparecerão aqui.'}</p></div>`;
 content.querySelectorAll('[data-routine-id]').forEach(el=>el.ontoggle=()=>{if(el.open)openRoutines.add(el.dataset.routineId);else openRoutines.delete(el.dataset.routineId)});
 content.querySelectorAll('[data-toggle-routine]').forEach(button=>button.onclick=()=>toggleRoutine(button.dataset.toggleRoutine));
 content.querySelectorAll('[data-remove-routine]').forEach(button=>button.onclick=async()=>{const routine=data.routines.routines.find(r=>r.id===button.dataset.removeRoutine);if(!routine||hasPendingActions())return;if(await confirmAction({title:'Excluir rotina?',message:`“${routine.name}” deixará de ser executada e será removida do Hermes. Uma execução já iniciada pode terminar. Esta ação não pode ser desfeita pelo painel.`,confirmLabel:'Excluir rotina'}))removeRoutine(routine)});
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
  const snapshot=await readAgent('routines',currentAgent,currentOrg);if(!sameContext())return;
  if(!Array.isArray(snapshot.routines))throw new Error('A alteração foi enviada, mas não foi possível confirmar o estado. Atualize antes de tentar novamente.');
  updateRoutineSnapshot(snapshot);const confirmed=snapshot.routines.find(r=>r.id===id);
  if(!confirmed||(Object.hasOwn(changes,'enabled')&&confirmed.enabled!==changes.enabled)||(changes.name&&confirmed.name!==changes.name)||(changes.schedule&&(confirmed.schedule?.expression!==changes.schedule.expression||confirmed.schedule?.timezone!==changes.schedule.timezone)))throw new Error('O estado retornado não confirma a alteração solicitada. Confira a rotina antes de tentar novamente.');
  setRoutineAction(actions,id,{phase:'success',message:changes.enabled===true?'Rotina ativada. Estado confirmado no Hermes.':changes.enabled===false?'Rotina pausada. Estado confirmado no Hermes.':'Alterações salvas e confirmadas no Hermes.'});
 }catch(e){
  if(!sameContext())return;
  if(e.status===401){await loseSession();return}
  if(e.status===409){
   setRoutineAction(actions,id,{phase:'conflict',message:'Esta rotina mudou desde a consulta. O estado foi atualizado; confira antes de tentar novamente.'});
   try{const snapshot=await readAgent('routines',currentAgent,currentOrg);if(!sameContext())return;if(!Array.isArray(snapshot.routines))throw new Error();updateRoutineSnapshot(snapshot)}catch(readError){if(!sameContext())return;if(readError.status===401){await loseSession();return}setRoutineAction(actions,id,{phase:'error',message:'Esta rotina mudou. Não foi possível consultar a versão atual; use Atualizar antes de tentar novamente.'})}
  }else setRoutineAction(actions,id,{phase:'error',message:failure(e)+' O estado exibido é o último confirmado. Use Atualizar para conferir.'});
 }finally{if(sameContext()){refresh.disabled=hasPendingActions();render()}}
}

async function routineCommand(key,path,body,confirmed,success){
 if(routineActions.get(key)?.phase==='pending')return;
 const context=contextId,currentAgent=agentId,currentOrg=organizationId,version=authVersion,actions=routineActions;
 const sameContext=()=>context===contextId&&currentAgent===agentId&&currentOrg===organizationId&&version===authVersion&&actions===routineActions;
 setRoutineAction(actions,key,{phase:'pending',message:'Aguardando a confirmação do Hermes. O estado atual permanece exibido.'});refresh.disabled=true;render();
 try{
  const result=await api(agentURL(path,currentAgent,currentOrg),{method:'POST',body:{...body,idempotency_key:crypto.randomUUID()}});
  if(!sameContext())return;
  const snapshot=Array.isArray(result?.routines)&&confirmsAgent(result,currentAgent,currentOrg)?result:await readAgent('routines',currentAgent,currentOrg);if(!sameContext())return;
  if(!Array.isArray(snapshot.routines))throw new Error('A alteração foi enviada, mas não foi possível confirmar o estado. Atualize antes de tentar novamente.');
  updateRoutineSnapshot(snapshot);
  if(!confirmed(snapshot,result))throw new Error('O estado retornado não confirma a alteração solicitada. Confira as rotinas antes de tentar novamente.');
  setRoutineAction(actions,key,{phase:'success',message:success});return result;
 }catch(e){
  if(!sameContext())return;if(e.status===401){await loseSession();return}
  if(e.status===409){
   setRoutineAction(actions,key,{phase:'conflict',message:failure(e)+' O estado foi atualizado; confira antes de tentar novamente.'});
   try{const snapshot=await readAgent('routines',currentAgent,currentOrg);if(!sameContext())return;if(Array.isArray(snapshot.routines))updateRoutineSnapshot(snapshot)}catch(readError){if(!sameContext())return;if(readError.status===401){await loseSession();return}}
  }else setRoutineAction(actions,key,{phase:'error',message:failure(e)+' O estado exibido é o último confirmado. Use Atualizar para conferir.'});
 }finally{if(sameContext()){refresh.disabled=hasPendingActions();render()}}
}
async function createRoutine(body){
 const result=await routineCommand('new','routines',body,(snapshot,response)=>snapshot.routines.some(r=>r.id===response?.command?.routine_id&&r.name===body.name),`Rotina “${body.name}” criada e confirmada no Hermes.`);
 if(result?.command?.routine_id){routineDraft=null;openRoutines.add(result.command.routine_id);query='';filter='all';render()}
}
async function removeRoutine(routine){
 if(routine.capabilities?.remove!==true)return;
 openRoutines.delete(routine.id);
 await routineCommand(routine.id,'routines/'+encodeURIComponent(routine.id)+'/remove',{revision:routine.revision},snapshot=>!snapshot.routines.some(r=>r.id===routine.id),`Rotina “${routine.name}” excluída e confirmada no Hermes.`);
}
function renderUnavailable(title,message){content.innerHTML=heading(title,'Não foi possível consultar esta área.')+`<section class="card live-panel"><p role="alert">${esc(message||'Resposta do serviço incompleta.')}</p><button class="btn btn-secondary" data-retry ${hasPendingActions()?'disabled':''}>${hasPendingActions()?'Aguarde a alteração em andamento':'Tentar novamente'}</button></section>`;content.querySelector('[data-retry]').onclick=load}
function renderGustavoAgentCard(){
 const org=organizations.find(item=>item.id===organizationId);
 const list=agents.filter((item,index,self)=>self.findIndex(other=>other.parent_id===item.parent_id&&other.profile_id===item.profile_id)===index);
 document.querySelector('.agent-heading').hidden=true;
 document.querySelector('#breadcrumb-agent').textContent=org?.name||'Operação Gustavo';
 document.querySelector('#breadcrumb-area').textContent='Agentes vinculados';
 content.innerHTML=`<section class="gustavo-agent-directory" aria-labelledby="gustavo-agent-directory-title"><h2 id="gustavo-agent-directory-title">Agentes vinculados</h2><div class="gustavo-agent-directory__list">${list.length?list.map(agent=>`<article class="gustavo-agent-card"><div class="gustavo-agent-card__portrait">${agent.appearance?renderAgentPortrait(agent.appearance):esc((agent.name||'A').slice(0,1).toLocaleUpperCase('pt-BR'))}</div><div><h3>${esc(agent.name||'Agente')}</h3><p>${esc(agent.role||'Agente da operação')}</p></div></article>`).join(''):'<p class="gustavo-agent-directory__empty">Nenhum agente vinculado foi encontrado.</p>'}</div></section>`;
 void hydrateAgentPortraits(content);
}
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
 target.innerHTML=heading('Skills','Como o agente faz o trabalho. As rotinas definem quando ele acontece.')+`<div class="toolbar"><label class="search-field"><input id="process-search" type="search" placeholder="Buscar skill…" aria-label="Buscar skill"></label><select class="filter-select" id="process-category" aria-label="Categoria da skill"><option value="all">Todas as categorias</option>${categories.map(c=>`<option value="${esc(c)}">${esc(c)}</option>`).join('')}</select></div><p class="section-summary" id="process-count"></p><div id="process-content"></div><p class="live-note">${esc(data.processes.coverage_label||'Skills do perfil vinculado a este agente')} · Consulta em ${esc(fmt(data.processes.observed_at))}. A presença de uma skill não confirma sua execução. ${data.processes.capabilities?.toggle===true?'Abra uma skill para ativá-la ou desativá-la. A edição do conteúdo ainda não está disponível.':'A edição ainda não está disponível.'}</p>`;
 const search=target.querySelector('#process-search'),category=target.querySelector('#process-category');search.value=processQuery;category.value=processCategory;search.oninput=()=>{processQuery=search.value;renderProcessList(target)};category.onchange=()=>{processCategory=category.value;selectedProcess='';renderProcessList(target)};renderProcessList(target);
}
function renderProcessList(target=content){
 const items=data.processes.processes.filter(p=>`${p.name} ${p.description||''} ${p.category||''}`.toLocaleLowerCase('pt-BR').includes(processQuery.toLocaleLowerCase('pt-BR'))&&(processCategory==='all'||(p.category||'Geral')===processCategory));
 target.querySelector('#process-count').textContent=`${items.length} ${items.length===1?'skill encontrada':'skills encontradas'}`;
 const selected=items.find(p=>p.id===selectedProcess);
 target.querySelector('#process-content').innerHTML=selected?`<article class="card live-process-detail"><button class="text-link" id="process-back">← Voltar às skills</button><div class="live-process-header"><span class="badge badge-gray">${esc(selected.category||'Geral')}</span><h3>${esc(selected.name)}</h3>${selected.description?`<p>${esc(selected.description)}</p>`:''}<small>${esc(selected.enabled===false?'Indisponível para novas consultas do agente':selected.enabled===true?'Disponível para novas consultas do agente':'Instruções disponíveis · ativação não informada')}</small>${Array.isArray(selected.platform_restrictions)&&selected.platform_restrictions.length?`<p class="live-process-restriction">Disponibilidade restrita nos canais: ${esc(selected.platform_restrictions.map(value=>({whatsapp:'WhatsApp',telegram:'Telegram',slack:'Slack',discord:'Discord',email:'E-mail',cli:'Terminal'}[value]||value)).join(', '))}.</p>`:''}</div>${processActions.get(selected.id)?`<p class="live-action-message live-action-${esc(processActions.get(selected.id).phase)}" role="status">${esc(processActions.get(selected.id).message)}</p>`:''}${processToggleMarkup(selected,{pending:processActions.get(selected.id)?.phase==='pending',readOnly:!isSaas()})}${processUsage(selected)}<div class="live-readable">${Array.isArray(selected.sections)&&selected.sections.length?selected.sections.map(section=>`<section>${section.title?`<h3>${esc(section.title)}</h3>`:''}${readableBody(section.body)}</section>`).join(''):'<p>As instruções desta skill não estão disponíveis para consulta.</p>'}</div></article>`:items.length?`<div class="live-process-grid">${items.map(p=>`<button type="button" class="card live-process-card" data-process="${esc(p.id)}"><span class="badge badge-gray">${esc(p.category||'Geral')}</span><h3>${esc(p.name)}</h3><p>${esc(p.description||'Veja as instruções desta skill.')}</p><span class="text-link">Ler skill →</span></button>`).join('')}</div>`:'<section class="card empty-state"><h3>Nenhuma skill encontrada</h3><p>Não há skills disponíveis para esta busca ou categoria.</p></section>';
 const rendered=data.processes;
 target.querySelectorAll('[data-process-activation]').forEach(button=>button.onclick=()=>{
  if(button.isConnected&&data?.processes===rendered)return toggleProcess(button.dataset.processActivation,button.dataset.enabled==='true',target);
 });
 target.querySelectorAll('[data-process]').forEach(button=>button.onclick=()=>{selectedProcess=button.dataset.process;renderProcessList(target);target.querySelector('#process-back').focus()});const back=target.querySelector('#process-back');if(back)back.onclick=()=>{const previous=selectedProcess;selectedProcess='';renderProcessList(target);[...target.querySelectorAll('[data-process]')].find(el=>el.dataset.process===previous)?.focus()};
}
function matchesProcessScope(snapshot,org,{parentId,profileId}){
 return snapshot?.organization_id===org&&snapshot.agent_id===parentId&&snapshot.profile_id===profileId&&Array.isArray(snapshot.processes);
}
async function toggleProcess(id,enabled,target=content){
 const process=data?.processes?.processes?.find(p=>p.id===id);
 if(!process||process.capabilities?.toggle!==true||processActions.get(id)?.phase==='pending'||process.enabled===enabled)return;
 const context=contextId,currentAgent=agentId,currentOrg=organizationId,version=authVersion,actions=processActions;
 const identity=agentIdentity(currentAgent,agents);
 const matches=s=>matchesProcessScope(s,currentOrg,identity);
 if(!matches(data.processes))return;
 const sameContext=()=>context===contextId&&currentAgent===agentId&&currentOrg===organizationId&&version===authVersion&&actions===processActions;
 const setState=(phase,message)=>{actions.delete(id);actions.set(id,{phase,message})};
 const redraw=()=>{if(target===content){if(page()==='processes')render()}else if(target.isConnected&&data?.processes)renderProcessList(target)};
 setState('pending','Aguardando a confirmação do Hermes. O estado atual permanece exibido.');refresh.disabled=true;redraw();
 try{
  const result=await api(agentURL('processes/'+id+'/activation',currentAgent,currentOrg),{method:'POST',isCurrent:sameContext,body:{enabled,revision:process.revision,idempotency_key:crypto.randomUUID()}});
  if(!sameContext())return;
  const snapshot=Array.isArray(result?.processes)&&confirmsAgent(result,currentAgent,currentOrg)?result:await readAgent('processes',currentAgent,currentOrg);if(!sameContext())return;
  if(!matches(snapshot))throw new Error('A alteração foi enviada, mas não foi possível confirmar o estado.');
  data.processes=snapshot;
  if(snapshot.processes.find(p=>p.id===id)?.enabled!==enabled)throw new Error('O estado retornado não confirma a alteração solicitada.');
  setState('success',enabled?'Skill ativada e confirmada no Hermes. Vale para novas sessões.':'Skill desativada e confirmada no Hermes. Vale para novas sessões.');
 }catch(e){
  if(!sameContext())return;if(e.status===401){await loseSession();return}
  let reloaded=false;
  if(e.status===409){
   try{
    const snapshot=await readAgent('processes',currentAgent,currentOrg);
    if(sameContext()&&matches(snapshot)){data.processes=snapshot;reloaded=true}
   }catch(readError){if(readError.status===401&&sameContext()){await loseSession();return}}
  }
  if(sameContext())setState(e.status===409?'conflict':'error',failure(e)+(reloaded?' A versão atual foi carregada; confira antes de tentar novamente.':' O estado exibido é o último confirmado.'));
 }finally{if(sameContext()){refresh.disabled=hasPendingActions();redraw()}}
}
function hasPendingActions(){return panelMutationBusy||organizationSettingsView?.busy?.()||assistantConsentView?.busy()||integrationsView?.busy()||whatsappAccessView?.busy()||learningsView?.busy()||[...routineActions.values(),...memoryActions.values(),...processActions.values()].some(action=>action.phase==='pending')}
function renderMemory(){
 if(!data.memory||!Array.isArray(data.memory.entries)){renderUnavailable('Memória',data.memoryError);return}
 const recent=[...memoryActions.values()].at(-1);
 const canAdd=data.memory.capabilities?.add===true,canDelete=data.memory.capabilities?.delete===true;
 content.innerHTML=knowledgeHeading('memory','Consulte, inclua, corrija e remova as informações que o agente usa nas próximas conversas.')+`<p class="live-note live-memory-guidance">As alterações valem para novas sessões. Conversas já iniciadas continuam com a memória carregada anteriormente.${canAdd||canDelete?'':' Apenas itens existentes podem ser editados neste agente.'}</p>${recent?`<p class="live-action-message live-action-${esc(recent.phase)}" role="status">${esc(recent.message)}</p>`:''}${canAdd?memoryAddForm({pending:memoryActions.get('new')?.phase==='pending'}):''}<div class="live-memory-list">${data.memory.entries.length?data.memory.entries.map(entry=>{
  const pending=memoryActions.get(entry.id)?.phase==='pending',allowed=data.memory.capabilities?.edit===true&&entry.editable===true;
  return `<section class="card live-memory-entry"><span class="badge badge-gray">${entry.section==='profile'?'Perfil do usuário':'Memória do agente'}</span><h3>${esc(entry.title||'Informação guardada')}</h3><p>${esc(entry.text)}</p><div class="live-memory-actions"><button type="button" class="text-link" data-talk-kind="memory" data-talk-id="${esc(entry.id)}">Conversar sobre esta informação →</button>${canDelete&&entry.removable===true?`<button type="button" class="btn btn-danger" data-remove-memory="${esc(entry.id)}" ${pending?'disabled':''}>Remover</button>`:''}</div>${allowed?`<details class="live-edit-form" ${pending?'open':''}><summary>Editar informação</summary><form data-edit-memory="${esc(entry.id)}"><label class="field">Informação<textarea name="text" rows="5" maxlength="12000" required ${pending?'disabled':''}>${esc(entry.text)}</textarea><small>Até 12.000 caracteres. A informação deve continuar completa e compreensível.</small></label><p class="field-error" role="status"></p><button class="btn btn-secondary" type="submit" ${pending?'disabled':''}>${pending?'Confirmando alteração…':'Salvar informação'}</button></form></details>`:'<span class="live-note">Edição indisponível para este item ou acesso.</span>'}</section>`;
 }).join(''):'<section class="card empty-state"><h3>Nenhuma memória disponível</h3><p>O perfil não forneceu informações para consulta.</p></section>'}</div><p class="live-note">Memória do perfil vinculado ao agente · Consulta em ${esc(fmt(data.memory.observed_at))}.${Number(data.memory.omitted)>0?' Alguns itens não estão disponíveis para consulta.':''}${canAdd&&canDelete?'':' Inclusão e remoção dependem da versão do Hermes deste agente.'}</p>`;
 const addForm=content.querySelector('[data-add-memory]');
 if(addForm){
  if(memoryDraft){addForm.elements.text.value=memoryDraft.text;const radio=[...addForm.elements.section].find(input=>input.value===memoryDraft.section);if(radio)radio.checked=true;if(memoryDraft.text)addForm.closest('details').open=true}
  addForm.oninput=()=>{memoryDraft={section:addForm.elements.section.value,text:addForm.elements.text.value}};
  addForm.onsubmit=event=>{event.preventDefault();const result=readMemoryAdd(addForm,data.memory.entries);if(result.error){addForm.querySelector('.field-error').textContent=result.error;return}memoryDraft={...result.body};addMemory(result.body)};
 }
 content.querySelectorAll('[data-remove-memory]').forEach(button=>button.onclick=async()=>{const entry=data.memory.entries.find(item=>item.id===button.dataset.removeMemory);if(!entry||hasPendingActions())return;if(await confirmAction({title:'Remover informação?',message:`O agente deixará de usar “${entry.title||'esta informação'}” nas próximas conversas. Esta ação não pode ser desfeita pelo painel.`,confirmLabel:'Remover informação'}))removeMemory(entry)});
 content.querySelectorAll('[data-edit-memory]').forEach(form=>form.onsubmit=event=>{
  event.preventDefault();if(!form.reportValidity())return;const entry=data.memory.entries.find(item=>item.id===form.dataset.editMemory);if(!entry)return;const text=form.elements.text.value.trim(),message=form.querySelector('.field-error');
  if(!text){message.textContent='Informe o texto da memória.';return}if(text===entry.text){message.textContent='Nenhuma alteração para salvar.';return}if(text.includes('\u0000')||text.includes('\n§\n')){message.textContent='O texto contém um separador reservado. Remova-o para salvar.';return}mutateMemory(entry,text);
 });
}
async function memoryCommand(key,path,body,confirmed,success){
 if(memoryActions.get(key)?.phase==='pending')return;
 const context=contextId,currentAgent=agentId,currentOrg=organizationId,version=authVersion,actions=memoryActions;
 const sameContext=()=>context===contextId&&currentAgent===agentId&&currentOrg===organizationId&&version===authVersion&&actions===memoryActions;
 const setState=(phase,message)=>{actions.delete(key);actions.set(key,{phase,message})};
 setState('pending','Aguardando a confirmação do Hermes. A memória atual permanece exibida.');refresh.disabled=true;renderMemory();
 try{
  const result=await api(agentURL(path,currentAgent,currentOrg),{method:'POST',body:{...body,idempotency_key:crypto.randomUUID()}});
  if(!sameContext())return;
  const snapshot=Array.isArray(result?.entries)&&confirmsAgent(result,currentAgent,currentOrg)?result:await readAgent('memory',currentAgent,currentOrg);if(!sameContext())return;
  if(!Array.isArray(snapshot.entries))throw new Error('A alteração foi enviada, mas a memória não pôde ser consultada.');
  data.memory=snapshot;
  if(!confirmed(snapshot))throw new Error('A consulta retornada não confirma a alteração solicitada.');
  setState('success',success);return true;
 }catch(e){
  if(!sameContext())return;if(e.status===401){await loseSession();return}
  if(e.status===409){
   setState('conflict',failure(e)+' A versão atual foi carregada; confira antes de tentar novamente.');
   try{const snapshot=await readAgent('memory',currentAgent,currentOrg);if(!sameContext())return;if(Array.isArray(snapshot.entries))data.memory=snapshot}catch(readError){if(!sameContext())return;if(readError.status===401){await loseSession();return}}
  }else setState('error',failure(e)+' A memória exibida é a última confirmada. Use Atualizar para conferir.');
 }finally{if(sameContext()){refresh.disabled=hasPendingActions();render()}}
}
async function addMemory(body){
 if(data.memory.capabilities?.add!==true)return;
 const ok=await memoryCommand('new','memory',body,snapshot=>snapshot.entries.some(item=>item.section===body.section&&item.text===body.text),'Informação guardada e confirmada no Hermes. Vale para novas sessões.');
 if(ok){memoryDraft=null;render()}
}
async function removeMemory(entry){
 if(data.memory.capabilities?.delete!==true||entry.removable!==true)return;
 const before=data.memory.entries.filter(item=>item.section===entry.section&&item.text===entry.text).length;
 await memoryCommand(entry.id,'memory/'+encodeURIComponent(entry.id)+'/remove',{revision:entry.revision},snapshot=>snapshot.entries.filter(item=>item.section===entry.section&&item.text===entry.text).length===before-1,'Informação removida e confirmada no Hermes. Vale para novas sessões.');
}
async function mutateMemory(entry,text){
 if(data.memory.capabilities?.edit!==true||entry.editable!==true||memoryActions.get(entry.id)?.phase==='pending')return;
 const context=contextId,currentAgent=agentId,currentOrg=organizationId,version=authVersion,actions=memoryActions;
 const sameContext=()=>context===contextId&&currentAgent===agentId&&currentOrg===organizationId&&version===authVersion&&actions===memoryActions;
 const setState=(phase,message)=>{actions.delete(entry.id);actions.set(entry.id,{phase,message})};
 setState('pending','Aguardando a confirmação do Hermes. A informação atual permanece exibida.');refresh.disabled=true;renderMemory();
 try{
  await api(agentURL('memory/'+encodeURIComponent(entry.id),currentAgent,currentOrg),{method:'PATCH',body:{text,revision:entry.revision,idempotency_key:crypto.randomUUID()}});
  if(!sameContext())return;
  const snapshot=await readAgent('memory',currentAgent,currentOrg);if(!sameContext())return;
  if(!Array.isArray(snapshot.entries))throw new Error('A alteração foi enviada, mas a memória não pôde ser consultada.');
  data.memory=snapshot;
  if(!snapshot.entries.some(item=>item.section===entry.section&&item.text===text)||snapshot.entries.some(item=>item.id===entry.id&&item.text!==text))throw new Error('A consulta retornada não confirma a alteração solicitada.');
  setState('success','Informação salva e confirmada no Hermes. A alteração vale para novas sessões.');
 }catch(e){
  if(!sameContext())return;if(e.status===401){await loseSession();return}
  if(e.status===409){
   setState('conflict','Esta memória mudou desde a consulta. A versão atual foi carregada; confira antes de editar novamente.');
   try{const snapshot=await readAgent('memory',currentAgent,currentOrg);if(!sameContext())return;if(!Array.isArray(snapshot.entries))throw new Error();data.memory=snapshot}catch(readError){if(!sameContext())return;if(readError.status===401){await loseSession();return}setState('error','Esta memória mudou, mas a versão atual não pôde ser consultada. Use Atualizar antes de tentar novamente.')}
  }else setState('error',failure(e)+' O texto exibido é o último confirmado. Use Atualizar para conferir.');
 }finally{if(sameContext()){refresh.disabled=hasPendingActions();render()}}
}

function disposeProvider(){providerView?.destroy();providerView=null}
function disposeLearnings(){learningsView?.destroy();learningsView=null}
function renderKnowledge(tab){
 disposeLearnings();
 const [mount,sub]=tab==='rules'?[mountOfficialRules,'O que o dono aprovou. O agente segue e não muda sozinho.']:[mountLearnings,'O que o agente aprendeu trabalhando com a equipe. Se algo não ficou bom, desfaça.'];
 content.innerHTML=knowledgeHeading(tab,sub)+`<div data-knowledge="${tab}"></div>`;
 const id=agentId,org=organizationId,context=contextId;
 learningsView=mount(content.querySelector('[data-knowledge]'),{
  api:(path,options)=>api(path,{...options,isCurrent:()=>context===contextId&&id===agentId&&org===organizationId}),
  url:resource=>agentURL(resource,id,org),confirms:result=>confirmsAgent(result,id,org),confirm:confirmAction,failure,
  formatDate:fmt,onSessionExpired:loseSession,onBusy:busy=>{refresh.disabled=busy||hasPendingActions()},agents:authorizedProfiles,
 });
}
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
     ${org.role==='owner'?`<a href="#organization/people" ${tab==='people'?'aria-current="page"':''}>Pessoas</a>`:''}
     <a href="#organization/integrations" ${tab==='integrations'?'aria-current="page"':''}>Integrations</a>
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
 if(tab==='people'){
  if(org.role!=='owner'){root.className='card live-panel';root.textContent='Somente o responsável pode ver e mudar quem tem acesso.';return}
  organizationSettingsView=mountOrganizationPeople(root,{organization:org,request:(url,options)=>api(url,{...options,expectedActor:actor.id}),confirm:confirmAction,failure,formatDate:fmt,onSessionExpired:loseSession,
   onBusy:busy=>{refresh.disabled=busy||hasPendingActions()}});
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
const whatsappOnboardingAgents=()=>agents.filter(agent=>agent.profile_id==='default'&&agent.runtime_status!=='not_connected'&&!whatsappManagementURL(agent));
async function offerWhatsAppOnboarding(ticket){
 const organization=organizations.find(item=>item.id===organizationId),actorId=user?.id;
 if(location.hash||assistantConsentRoute(location.href)||organization?.role!=='owner'||
    organization.whatsapp_onboarding!=='pending'||whatsappOnboardingSkipped.has(organizationId))return;
 const available=whatsappOnboardingAgents();
 if(available.length>1){
  history.replaceState(history.state,'',whatsappOnboardingHash({organizationId}));
  return;
 }
 const [transport]=available;
 if(!transport)return;
 const scope={organizationId,agentId:transport.parent_id,profileId:transport.profile_id};
 const isCurrent=()=>ticket===contextId&&actorId===user?.id&&!location.hash;
 try{
  const result=await api(agentIntegrationURL('',transport.id,scope.organizationId,agents),
    {expectedActor:actorId,isCurrent,signal:AbortSignal.timeout(4000)});
  if(isCurrent()&&shouldOfferWhatsAppOnboarding(result,scope)){
   agentId=transport.id;
   history.replaceState(history.state,'',whatsappOnboardingHash(scope));
  }
 }catch(error){if(isCurrent()&&error.status===401)await loseSession();}
}
async function saveWhatsAppOnboarding(org,actor,state){
 const organization=organizations.find(item=>item.id===org);
 if(organization?.role!=='owner'||!['pending','deferred','done'].includes(organization.whatsapp_onboarding))return false;
 if(organization.whatsapp_onboarding===state||organization.whatsapp_onboarding==='done')return true;
 const isCurrent=()=>actor===user?.id;
 try{
  const result=await api('/api/organizations/'+encodeURIComponent(org)+'/whatsapp-onboarding',
    {method:'PATCH',body:{state},expectedActor:actor,isCurrent,signal:AbortSignal.timeout(5000)});
  if(!isCurrent()||result.organization_id!==org||
     (result.whatsapp_onboarding!==state&&result.whatsapp_onboarding!=='done'))return false;
  organizations=organizations.map(item=>item.id===org?{...item,
    whatsapp_onboarding:item.whatsapp_onboarding==='done'?'done':result.whatsapp_onboarding}:item);
  return true;
 }catch(error){if(isCurrent()&&error.status===401)void loseSession();return false;}
}
function leaveWhatsAppOnboarding(isCurrent){
 if(!isCurrent())return;
 history.replaceState(history.state,'','#conversations');
 render();
}
function bindWhatsAppDeferral(button,org,actor,isCurrent,canDefer=()=>true){
 button.addEventListener('click',async()=>{
  if(!isCurrent()||!canDefer()||button.disabled)return;
  button.disabled=true;button.textContent='Salvando…';
  const saved=await saveWhatsAppOnboarding(org,actor,'deferred');
  if(!isCurrent())return;
  if(!saved){
   whatsappOnboardingSkipped.add(org);
   whatsappOnboardingNotice={organizationId:org,actorId:actor,message:'Sua preferência não foi salva. Você pode voltar à configuração em Messaging.'};
  }
  leaveWhatsAppOnboarding(isCurrent);
 });
}
function renderWhatsAppOnboardingChoice(){
 const org=organizationId,actor=user.id,ticket=contextId,hash=location.hash;
 const key=org+'/choose-whatsapp-agent';
 if(integrationsKey===key&&content.querySelector('[data-whatsapp-onboarding-agents]'))return;
 disposeIntegrations();integrationsKey=key;
 const available=whatsappOnboardingAgents();
 const choices=available.map(agent=>{
  const href=whatsappOnboardingHash({organizationId:org,agentId:agent.parent_id,profileId:agent.profile_id});
  return `<li><a class="btn btn-secondary" href="${esc(href)}">${esc(agent.name)}</a></li>`;
 }).join('');
 content.innerHTML='<section class="channels-page whatsapp-onboarding-page" aria-label="Configuração do WhatsApp">'+
  heading('Escolha o agente para o WhatsApp','O número fica vinculado ao agente que você escolher.')+
  '<ul class="whatsapp-onboarding-agents" data-whatsapp-onboarding-agents>'+choices+'</ul>'+
  (choices?'':'<p>Nenhum agente está disponível para conectar o WhatsApp agora.</p>')+
  '<div class="whatsapp-onboarding-actions"><button class="btn btn-secondary" type="button" data-onboarding-later>Fazer depois</button></div></section>';
 const title=content.querySelector('h2');title.tabIndex=-1;title.focus({preventScroll:true});
 const isCurrent=()=>ticket===contextId&&actor===user?.id&&hash===location.hash&&org===organizationId;
 bindWhatsAppDeferral(content.querySelector('[data-onboarding-later]'),org,actor,isCurrent);
}
function renderTenantConnections(){
 const org=organizationId,id=agentId,identity=agentIdentity(id,agents),connection=integrationConnectionRoute(location.hash);
 const actor=user.id,ticket=contextId,hash=location.hash;
 const isCurrent=()=>ticket===contextId&&actor===user?.id&&hash===location.hash&&org===organizationId&&id===agentId;
 const onboarding=page()==='whatsapp-onboarding',channels=onboarding||page()==='connections';
 const organization=organizations.find(item=>item.id===org);
 const selectedAgent=agents.find(agent=>agent.id===id);
 const managedHere=identity.profileId==='default'&&selectedAgent?.whatsapp_managed_here===true;
 const key=[org,id,page(),connection?.toolkit||'',organization?.role||'',managedHere].join('/');
 const managementURL=channels&&!onboarding&&organization?.role==='owner'?whatsappManagementURL(selectedAgent):'';
 if(integrationsKey===key&&(managementURL?content.querySelector('[data-whatsapp-management]'):integrationsView))return;
 disposeIntegrations();integrationsKey=key;
 if(managementURL){
  content.innerHTML=`<section class="channels-page" data-whatsapp-management>
   ${heading('Messaging','Gerencie o WhatsApp deste agente.')}
   <article class="tenant-integrations tenant-integration-card tenant-channel-card">
    <div class="tenant-channel-brand"><span class="tenant-channel-mark" aria-hidden="true">${renderIntegrationBrand({id:'whatsapp'})}</span>
     <div><h3>WhatsApp</h3><p class="tenant-channel-hint">Entre no app Fazenda para abrir o QR code, consultar o status da conexão e gerenciar permissões.</p></div>
    </div>
    <div class="tenant-channel-actions"><a class="btn btn-primary" href="${esc(managementURL)}" target="_blank" rel="noopener noreferrer" aria-label="Conectar ou gerenciar WhatsApp (abre em nova aba)">Conectar ou gerenciar WhatsApp ${icon('external')}</a></div>
   </article>
  </section>`;
  return;
 }
 const onboardingHref=channels&&!onboarding&&organization?.role==='owner'&&identity.profileId==='default'&&
  ['pending','deferred'].includes(organization.whatsapp_onboarding)?
  whatsappOnboardingHash({organizationId:org,agentId:identity.parentId,profileId:identity.profileId}):'';
 const entry=connection?{kind:'connect',id:connection.toolkit}:!channels&&initialTool?.organizationId===org&&initialTool?.agentId===id?initialTool.entry:null;
 initialTool=null;
 const channelSubtitle=managedHere?'Conecte o WhatsApp e gerencie quem pode conversar com este agente.':'Gerencie a conexão e o acesso do Steve pelo WhatsApp.';
 const title=heading(channels?'Messaging':'Integrations',channels?channelSubtitle:'Conecte os serviços que você quer usar com este agente.');
 const integrationsRoot='<div id="tenant-integrations-root"></div>';
 content.innerHTML=onboarding
  ? '<section class="channels-page whatsapp-onboarding-page" aria-label="Configuração do WhatsApp">'+heading('Conectar WhatsApp','Vincule o número que você quer usar neste espaço de trabalho.')+integrationsRoot+
    '<p class="live-note" data-onboarding-feedback role="status" hidden></p><div class="whatsapp-onboarding-actions"><button class="btn btn-secondary" type="button" data-onboarding-later>Fazer depois</button><button class="btn btn-primary" type="button" data-onboarding-continue hidden>Ir para o Chat</button></div></section>'
  : channels
  ? '<div class="channels-page">'+title+integrationsRoot+'<div id="whatsapp-access-root"></div></div>'
  : connection?heading('Conectar ferramenta','Autorize o acesso à sua conta para este agente.')+'<p><a class="text-link" href="#integrations">Ver todas as integrações</a></p>'+integrationsRoot:title+integrationsRoot;
 const later=content.querySelector('[data-onboarding-later]'),next=content.querySelector('[data-onboarding-continue]');
 const feedback=content.querySelector('[data-onboarding-feedback]');
 let confirmed=false;
 if(onboarding){
  const heading=content.querySelector('h2');heading.tabIndex=-1;heading.focus({preventScroll:true});
  bindWhatsAppDeferral(later,org,actor,isCurrent,()=>!confirmed);
  next.addEventListener('click',()=>leaveWhatsAppOnboarding(isCurrent));
 }
 const scopedApi=channels||connection?(path,options)=>api(path,{...options,expectedActor:actor,isCurrent:()=>isCurrent()&&(options?.isCurrent?.()??true)}):api;
 if(channels&&!onboarding&&currentRole()==='owner') {
  whatsappAccessView=mountWhatsAppAccess(content.querySelector('#whatsapp-access-root'),{
   api:managedHere?scopedApi:api,url:agentResourceURL(managedHere?'whatsapp/fazenda-policy':'whatsapp/access',id,org,agents,true),
   organizationId:org,agentId:identity.parentId,profileId:identity.profileId,managedHere,
   connection:null,onSessionExpired:loseSession,
  });
 }
 const access=whatsappAccessView;
 async function finishWhatsAppOnboarding(){
  if(!isCurrent()||currentRole()!=='owner'||confirmed)return;
  confirmed=true;
  if(onboarding){
   next.hidden=false;later.hidden=true;
   if(document.activeElement===later||document.activeElement===document.body)next.focus({preventScroll:true});
  }
  const organization=organizations.find(item=>item.id===org);
  if(!['pending','deferred'].includes(organization?.whatsapp_onboarding))return;
  const saved=await saveWhatsAppOnboarding(org,actor,'done');
  if(saved){
   if(whatsappOnboardingNotice?.organizationId===org&&whatsappOnboardingNotice.actorId===actor)whatsappOnboardingNotice=null;
  }else if(actor===user?.id){
   whatsappOnboardingNotice={organizationId:org,actorId:actor,message:'O WhatsApp está conectado. Não foi possível salvar o progresso da configuração.'};
   if(isCurrent()&&feedback){feedback.hidden=false;feedback.textContent=whatsappOnboardingNotice.message;}
   else if(org===organizationId&&conversationsRoute())render();
  }
 }
  const preferredToolkits=catalogProfiles[identity.parentId]?.find(profile=>profile.id===identity.profileId)?.creation_preset?.composio_toolkits||[];
integrationsView=mountTenantIntegrations(content.querySelector('#tenant-integrations-root'),{api:scopedApi,preferredToolkits,openAuthorization:link=>{if(isCurrent())location.assign(link)},url:suffix=>agentIntegrationURL(suffix,id,org,agents),organizationId:org,agentId:identity.parentId,profileId:identity.profileId,actorId:actor,readOnly:!['owner','operator'].includes(currentRole()),mode:channels?'channels':'tools',onboarding,onboardingHref,entry,onSessionExpired:loseSession,onAskAgent:openAgentConversation,onHelp:(details,options)=>talkAbout(details,{suggestion:details?.suggestions[0],focusComposer:true,...options}),onContextChange:()=>queueMicrotask(syncPanelAssistant),onChannelState:state=>access?.setConnection?.(state),onWhatsAppConfirmed:finishWhatsAppOnboarding});
}
function whatsappManagementURL(agent){
 if(agent?.profile_id!=='default'||agent.whatsapp_managed_here===true||typeof agent.whatsapp_management_url!=='string')return '';
 try{
  const url=new URL(agent.whatsapp_management_url);
  return url.protocol==='https:'&&!url.username&&!url.password?url.href:'';
 }catch{return '';}
}
function renderIntelligence(){
 content.innerHTML='<a class="text-link provider-back" href="#team">← Configurações do agente</a>'+heading('IA e modelo','Configure o provedor e o modelo padrão deste agente.')+'<div class="live-connections"><div id="provider-root"></div></div>';
 const role=organizations.find(o=>o.id===organizationId)?.role||data.runtime?.role;
 const {parentId,profileId}=agentIdentity(agentId,agents),org=organizationId,id=agentId,saas=isSaas();
 providerView=mountProvider(content.querySelector('#provider-root'),{api,url:resource=>agentURL('provider'+resource,id,org),
  organizationId:saas?org:undefined,parentId:saas?parentId:undefined,profileId,
  readOnly:!saas||role==='viewer',onSessionExpired:loseSession});
}
function renderConnections(){
 const channels=Array.isArray(data.runtime?.connections)?data.runtime.connections:null;
 const labels={connected:'Conectado',observed:'Sinal recente',disconnected:'Desconectado',unknown:'Não verificado'};
 content.innerHTML=heading('Conexões','Acompanhe os canais e as ferramentas do seu agente.')+`<div class="live-connections"><section class="card live-panel"><div class="live-connection-title"><h3>Ferramentas de trabalho</h3><span class="badge badge-gray">Gerenciadas pela Doers</span></div><p>As ferramentas deste agente são preparadas com a sua equipe. O catálogo de conexões pelo painel está em desenvolvimento.</p><a class="text-link" href="#intelligence">Configurar provedor de IA →</a></section>${channels?channels.length?channels.map(c=>`<section class="card live-panel"><div class="live-connection-title"><h3>${esc(c.label||c.kind||'Conexão')}</h3><span class="badge badge-${c.status==='connected'?'green':'gray'}">${esc(labels[c.status]||'Não verificado')}</span></div><p>${esc(c.detail||'Sem detalhes adicionais disponíveis.')}</p></section>`).join(''):'<section class="card live-panel"><h3>Nenhuma conexão informada</h3><p>O ambiente não forneceu canais para esta consulta.</p></section>':'<section class="card live-panel"><h3>Canais indisponíveis</h3><p role="status">'+esc(data.runtimeError||'O ambiente ainda não informou os canais deste agente.')+'</p></section>'}</div>${data.runtime?.observed_at?`<p class="live-note">Consulta em ${esc(fmt(data.runtime.observed_at))}. Configuração cadastrada não confirma conexão ativa nem entrega de mensagens.</p>`:''}`;
}
window.addEventListener('hashchange',()=>{
 panelItemContext=null;closeAccount();document.dispatchEvent(new CustomEvent('doers:picker-open',{detail:'navigation'}));
 if(authBusy)return;
 if(isSaas()&&sessionReady&&inviteRoute(location.hash)&&!hasPendingActions()&&!invitationView?.busy()){captureInvitation();shell();render();return}
 const target=whatsappOnboardingRoute(location.hash),identity=agentIdentity(agentId,agents);
 if(target&&user&&!loading&&!hasPendingActions()&&
    (target.organizationId!==organizationId||target.agentId&&(target.agentId!==identity.parentId||target.profileId!==identity.profileId))&&
    organizations.some(org=>org.id===target.organizationId&&org.role==='owner')){
  void selectOrganization(target.organizationId,target);return;
 }
 const connection=integrationConnectionRoute(location.hash);
 if(connection&&user&&isSaas()&&(organizationId!==connection.organizationId||agentId!==connection.agentId)&&organizations.some(org=>org.id===connection.organizationId)){
  if(!hasPendingActions())void selectOrganization(connection.organizationId,connection);else render();
  return;
 }
 if(['connections','intelligence'].includes(page())&&error)void load();else render();
});
refresh.onclick=()=>page()==='organization'&&organizationSettingsView?.refresh?organizationSettingsView.refresh():isIntegrationPage(page())?Promise.all([integrationsView?.refresh(),supabaseMcpView?.refresh()]):isOfficeArea(page())?loadOfficeData(true):page()==='work'?workView?.refresh():page()==='rules'&&learningsView?.leave?learningsView.leave().then(ok=>{if(ok)load()}):load();
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&isOfficeArea(page())&&officeView&&!officeBusy)void loadOfficeData()});
document.querySelector('#mobile-menu').onclick=()=>{sidebar.classList.add('open');sidebar.setAttribute('role','dialog');sidebar.setAttribute('aria-modal','true');sidebar.setAttribute('aria-label','Navegação da plataforma');content.inert=true;document.querySelector('#mobile-menu').setAttribute('aria-expanded','true');document.querySelector('#sidebar-toggle').focus({preventScroll:true})};
document.querySelector('#mobile-shade').onclick=()=>{closeMobileNavigation();setOfficeNavigation(false)};
document.querySelector('#office-navigation-close').onclick=()=>setOfficeNavigation(false);
document.querySelector('#sign-out').onclick=logout;
document.querySelector('#account-rename').onclick=editName;
function closeMobileNavigation(){const wasOpen=sidebar.classList.contains('open');sidebar.classList.remove('open');document.querySelector('#mobile-menu').setAttribute('aria-expanded','false');if(!document.body.classList.contains('office-nav-open')){content.inert=false;sidebar.removeAttribute('role');sidebar.removeAttribute('aria-modal');sidebar.removeAttribute('aria-label')}if(wasOpen)document.querySelector('#mobile-menu').focus({preventScroll:true})}
function setSidebarCollapsed(collapsed){document.body.classList.toggle('sidebar-collapsed',collapsed);const button=document.querySelector('#sidebar-toggle');button.setAttribute('aria-expanded',String(!collapsed));button.setAttribute('aria-label',collapsed?'Expandir lateral':'Recolher lateral');button.title=collapsed?'Expandir lateral':'Recolher lateral'}
/** The Work area brings its own sidebar: there this one starts collapsed, and what the person chooses there stays there. */
function sidebarKey(){return page()==='work'?'doers-sidebar-collapsed:work':'doers-sidebar-collapsed';}
function placeSidebar(){let saved=null;try{saved=localStorage.getItem(sidebarKey());}catch{}setSidebarCollapsed(saved===null?page()==='work':saved==='true');}
placeSidebar();
document.querySelector('#sidebar-toggle').onclick=()=>{
 document.dispatchEvent(new CustomEvent('doers:picker-open',{detail:'navigation'}));closeAccount();
 if(matchMedia('(max-width:760px)').matches){closeMobileNavigation();return}
 const collapsed=!document.body.classList.contains('sidebar-collapsed');setSidebarCollapsed(collapsed);officeView?.relayout?.();try{localStorage.setItem(sidebarKey(),String(collapsed))}catch{}
};
document.querySelectorAll('.agent-nav [data-page]').forEach(link=>link.insertAdjacentHTML('afterbegin',icon({overview:'overview',routines:'calendar',processes:'process',knowledge:'memory',integrations:'plug',connections:'chat'}[link.dataset.page])));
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
/** The way to the workspace of the open company. `here` says whether who asked is still on the screen. */
function workTransport(here){
 const ticket=contextId,org=organizationId,id=agentId,scopedActor=user?.id;
 const isCurrent=()=>here()&&ticket===contextId&&org===organizationId&&id===agentId&&user?.id===scopedActor;
 const scopedApi=async(url,opts={})=>{if(!isCurrent())throw new DOMException('O espaço mudou.','AbortError');const result=await api(url,{...opts,isCurrent,expectedActor:scopedActor});if(!isCurrent())throw new DOMException('O espaço mudou.','AbortError');return result;};
 const workURL=resource=>{
  const [path,query,...extra]=String(resource).split('?');
  if(extra.length)throw new Error('Consulta da tarefa inválida.');
  const target=new URL(agentURL('work'+path,id,org),location.origin),params=new URLSearchParams(query||'');
  for(const [key,value] of params){if(!['limit','offset','inline','agent_offset','q','ref','view_id'].includes(key))throw new Error('Consulta da tarefa inválida.');target.searchParams.append(key,value);}
  return target.pathname+target.search;
 };
 const requestFile=async(path,{signal}={})=>{
  if(typeof path!=='string'||!(/^\/[\da-f-]{36}\/(?:attachments|files)\/[\da-f-]{36}\/content(?:\?inline=true)?$/.test(path)||
    /^\/workspace-pages\/[\da-f-]{36}\/files\/[\da-f-]{36}\/content(?:\?inline=true)?$/.test(path)))throw new Error('Arquivo inválido.');
  const current=()=>isCurrent()&&!signal?.aborted;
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
 return {scopedApi,workURL,requestFile,ticket,org,id,scopedActor};
}
/** What a page or a database needs to open beside a conversation. A save on its way ends even after the person leaves it. */
function workBeside(){
 const {scopedApi,workURL,requestFile,org,id,scopedActor}=workTransport(()=>true);
 return {request:(path,opts)=>{const [name,query]=path.split('?'),target=workURL(name);return scopedApi(target+(query?(target.includes('?')?'&':'?')+query:''),opts);},requestFile,
  storageScope:{scope:scopedActor+'/'+org+'/'+id,actor:scopedActor},readOnly:!['owner','operator'].includes(currentRole()),onAuth:loseSession};
}
function mountScopedWork(host,profiles,{embedded=false}={}){
 const epoch=workEpoch,{scopedApi,workURL,requestFile,ticket,org,id,scopedActor}=workTransport(()=>epoch===workEpoch);
 const role=currentRole(), parentId=agentIdentity(id,agents).parentId;
 const migrationScope=!embedded&&org==='f962982e-bb37-4799-9313-237e7f0a62fa'&&
  parentId==='ba3b1d33-14d9-4b60-b155-5f915c1dc08c'&&['owner','operator'].includes(role)
  ? {organizationId:org,agentId:parentId,actorId:scopedActor,organizationName:'Doers',agentName:'Steve',role}:null;
 return mountWork(host,{embedded,migrationScope,spaceName:organizations.find(o=>o.id===org)?.name||'',onWorkspaceLocationChange:writeWorkspaceLocation,storageScope:user.id+'/'+org+'/'+id,actorId:user.id,loadMembers:(offset=0)=>scopedApi(workURL('/members?agent_offset='+offset)),onContextChange:()=>queueMicrotask(syncPanelAssistant),api:async(...args)=>{const result=await scopedApi(...args);if(epoch===workEpoch&&ticket===contextId&&Array.isArray(result?.work_items)){workSummary=result;syncPanelAssistant();}return result;},requestFile,url:workURL,profiles,readOnly:!['owner','operator'].includes(role),onOpenConversation:openFullConversation,onSessionExpired:loseSession,onHelp:()=>{syncPanelAssistant();panelAssistant?.open(panelPageContext());}});
}
async function renderWorkArea(){
 document.querySelector('.agent-heading').hidden=true;
 const key=organizationId+'/'+agentId;
 const syncLocation=()=>{
  const place=workRoute(location.hash);
  // A task and a block open once: drawing the area again never brings back what the person already left.
  if(place.block||place.kind==='tasks'&&place.id)history.replaceState(null,'',workAddress(place));
  workView.open(place);
 };
 if(workKey===key&&workView){if(workTransfer){content.replaceChildren(workTransfer);workTransfer=null;workView.setEmbedded(false);workView.setVisible(true);(content.querySelector('.wk-dialog [name=title],.wk-dialog [data-action=close]')||content.querySelector('.wk-toolbar [data-action=new]'))?.focus({preventScroll:true});}syncLocation();return;}
 if(workKey===key)return;
 disposeWork();workKey=key;const epoch=workEpoch,ticket=contextId;
 content.innerHTML='<section class="card empty-state" role="status">Abrindo seu espaço de trabalho…</section>';
 const profiles=await authorizedProfiles();
 if(epoch!==workEpoch||ticket!==contextId||page()!=='work'||!user)return;
 workView=mountScopedWork(content,profiles);
 syncLocation();
 if(workDraft){const draft=workDraft;workDraft=null;workView.openCreate(draft);}
}
function disposeOfficeResources(){
 officeResourceEpoch++;officeResource='';
 for(const popup of officeResources.values())popup.destroy();officeResources.clear();
 document.body.classList.remove('office-resource-open');
}
function openOfficeResource(resource,origin){
 if(page()!=='office'||!user||!['work','processes'].includes(resource))return;
 if(resource==='work'&&usesExternalWorkspace()){location.hash='integrations';return;}
 setOfficeNavigation(false,{restoreFocus:false});
 if(officeResource&&officeResource!==resource)officeResources.get(officeResource)?.close({restore:false});
 let popup=officeResources.get(resource);
 if(!popup){
  const ticket=contextId,epoch=officeResourceEpoch;
  popup=mountOfficeResourcePopup({resource,title:resource==='work'?'Tarefas e projetos':'Biblioteca · Skills',onVisibility:visible=>{
   if(resource==='work')workView?.setVisible(visible);
   if(visible)officeResource=resource;else if(officeResource===resource)officeResource='';
   content.inert=visible;document.body.classList.toggle('office-resource-open',visible);syncPanelAssistant();
  },onClose:()=>syncPanelAssistant(),onExpand:()=>{
   // Move the existing Work host, including its rich editor and unsaved draft.
   if(resource==='work'&&workView){workTransfer=popup.body;workTransfer.remove();workTransfer.className='work-page-host';}else if(resource==='work')disposeWork();
   popup.close({restore:false});location.hash=resource==='work'?'work/tasks':resource;
  }});
  officeResources.set(resource,popup);popup.body.addEventListener('click',()=>queueMicrotask(syncPanelAssistant));
  const current=()=>ticket===contextId&&epoch===officeResourceEpoch&&officeResources.get(resource)===popup&&page()==='office'&&!!user;
  popup.body.innerHTML='<p class="live-note" role="status">Abrindo '+(resource==='work'?'tarefas…':'skills…')+'</p>';
  if(resource==='work'){
   disposeWork();workKey=organizationId+'/'+agentId;const workTicket=workEpoch;
   void authorizedProfiles().then(profiles=>{if(!current()||workTicket!==workEpoch)return;workView=mountScopedWork(popup.body,profiles,{embedded:true});workView.setVisible(popup.isOpen());syncPanelAssistant();});
  }else{
   const org=organizationId,id=agentId;
   const loadProcesses=async()=>{
    popup.body.innerHTML='<p class="live-note" role="status">Abrindo skills…</p>';
    const results=await Promise.allSettled([readAgent('processes',id,org),readAgent('routines',id,org)]);if(!current())return;
    try{
     for(const result of results)if(result.status==='rejected'&&result.reason.status===401){await loseSession();return;}
     if(results[0].status==='rejected')throw results[0].reason;
     const processes=results[0].value,routines=results[1].status==='fulfilled'?results[1].value:null;
     if(!Array.isArray(processes?.processes))throw Error('O serviço não confirmou as skills deste agente.');
     data={...data,processes,routines};renderProcesses(popup.body);syncPanelAssistant();
    }catch(error){if(!current())return;popup.body.innerHTML='<p class="live-note" role="alert">'+esc(failure(error))+'</p><button class="btn btn-secondary" data-resource-retry>Tentar novamente</button>';popup.body.querySelector('[data-resource-retry]').onclick=loadProcesses;}
   };void loadProcesses();
  }
 }
 popup.show(origin);syncPanelAssistant();
}

function prepareWork(values={}){workDraft={...values};contextChat?.close();if((page()==='work'||officeResource==='work')&&workView){workView.openCreate(workDraft);workDraft=null;}else location.hash='work/tasks';}
function openFullConversation(id){if(typeof id!=='string')return;officeResources.get(officeResource)?.close({restore:false});contextChat?.close();if(page()==='office'&&officeView)officeView.openConversation?.(id);else location.hash='conversations/'+id;}
function openAgentConversation(profileId){
 if(hasPendingActions()||agentIdentity(agentId,agents).profileId!==profileId)return;
 panelAssistant?.close();
 location.hash='conversations/new';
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
 const names=new Set([process.name,String(process.name).split('/').pop()].map(v=>String(v).toLocaleLowerCase('pt-BR')));
 const related=(data?.routines?.routines||[]).filter(r=>(r.skills||[]).some(v=>names.has(String(v).toLocaleLowerCase('pt-BR'))||names.has(String(v).split('/').pop().toLocaleLowerCase('pt-BR'))));
 return `<section class="product-usage"><div class="product-usage-heading"><h3>Como usar esta skill</h3><button type="button" class="btn btn-secondary" data-talk-kind="process" data-talk-id="${esc(process.id)}">${icon('chat')} Conversar sobre isto</button></div><p>Defina com o assistente as informações necessárias e a entrega esperada antes de começar.</p><div class="product-prompt"><span>PEÇA ASSIM</span><button type="button" data-talk-kind="process" data-talk-id="${esc(process.id)}">Quero usar ${esc(process.name)}. Vamos definir as informações necessárias e a entrega?</button></div>${related.length?`<div class="product-related"><strong>Configurado nas rotinas</strong>${related.map(r=>`<button class="text-link" type="button" data-routine-link="${esc(r.id)}">${esc(r.name)} →</button>`).join('')}</div>`:'<p class="product-note">Esta skill pode ser usada em uma conversa. Nenhuma rotina vinculada foi identificada na configuração consultada.</p>'}<p class="product-note">O vínculo mostra a configuração; o uso em uma execução precisa de confirmação do agente.</p></section>`;
}
function itemContext(kind,id){
 if(kind==='routine'){
  const r=data?.routines?.routines?.find(r=>r.id===id);if(!r)return null;
  return {title:r.name,sourceLabel:'Rotina',excerpt:[r.name,'Agendamento: '+(r.schedule?.display||'Não informado'),'Estado: '+stateLabel(r),'Skills configuradas: '+(r.skills?.join(', ')||'Nenhum informado')].join('\n'),source:{kind,id:r.id,revision:r.revision},suggestions:['Explique esta rotina','Proponha uma melhoria','Que informações ela precisa?']};
 }
 if(kind==='process'){
  const p=data?.processes?.processes?.find(p=>p.id===id);if(!p)return null;
  return {title:p.name,sourceLabel:'Skill',excerpt:[p.name,p.description,...(p.sections||[]).map(s=>(s.title||'')+'\n'+s.body)].join('\n\n').slice(0,5000),source:{kind,id:p.id},suggestions:['Explique como usar esta skill','Quais informações preciso fornecer?','Ajude a preparar uma primeira entrega']};
 }
 if(kind==='memory'){
  const m=data?.memory?.entries?.find(m=>m.id===id);if(!m)return null;
  return {title:m.title||'Informação guardada',sourceLabel:'Memória',excerpt:m.text.slice(0,5000),source:{kind,id:m.id,revision:m.revision},suggestions:['Explique como esta informação é usada','Ajude a revisar esta informação','Existe alguma ambiguidade aqui?']};
 }
 return null;
}
async function loadAttention(host,{ticket,org,id}){
 try{
  const [work,history]=await Promise.allSettled([get(agentURL('work',id,org)),get(agentURL('office/conversations',id,org)+'&kind=chat').then(withoutMeetings)]);
  if(ticket!==contextId||org!==organizationId||id!==agentId||page()!=='overview'||!host.isConnected)return;
  const snapshot=!usesExternalWorkspace()&&work.status==='fulfilled'?work.value:null,unread=history.status==='fulfilled'?(history.value.unread_results||[]):[];
  workSummary=snapshot;
  const today=new Date().toLocaleDateString('en-CA',{timeZone:'America/Sao_Paulo'});
  const upcoming=(snapshot?.work_items||[]).filter(w=>!['completed','cancelled'].includes(w.status)&&w.due_at&&new Date(w.due_at).toLocaleDateString('en-CA',{timeZone:'America/Sao_Paulo'})===today);
  const attention=(snapshot?.work_items||[]).filter(w=>w.status==='waiting'||!['completed','cancelled'].includes(w.status)&&w.due_at&&Date.parse(w.due_at)<Date.now());
  if(!attention.length&&!upcoming.length&&!unread.length){host.remove();return;}
  const entries=[...new Map([...attention,...upcoming].map(w=>[w.id,w])).values()].slice(0,4);
  host.innerHTML=`<section class="product-attention"><div><span class="product-eyebrow">SEU DIA</span><h2>Precisa da sua atenção</h2></div><div class="product-attention-list">${entries.map(w=>`<button type="button" data-work-link="${esc(w.id)}"><span>${icon('check')}<strong>${esc(w.title)}</strong></span><small>${w.status==='waiting'?'Aguardando alguém':Date.parse(w.due_at)<Date.now()?'Prazo passou':'Hoje'}</small></button>`).join('')}${unread.slice(0,3).map(r=>`<button type="button" data-conversation-link="${esc(r.id)}"><span>${icon('document')}<strong>${esc(r.title)}</strong></span><small>Entrega para revisar</small></button>`).join('')}</div>${usesExternalWorkspace()?'':'<a class="text-link" href="#work">Abrir o Work →</a>'}</section>`;
 }catch{if(host.isConnected)host.remove();}
}
const talkButton=document.querySelector('#talk-agent');
talkButton.onclick=()=>talkAbout({title:agents.find(a=>a.id===agentId)?.name||'Seu assistente',sourceLabel:'Seu agente',excerpt:'',source:{kind:'agent',id:agentId},suggestions:['O que posso delegar a você?','Quais são as prioridades de hoje?','Vamos organizar meus próximos passos']});
document.addEventListener('click',event=>{
 const talk=event.target.closest('[data-talk-kind]');if(talk){const value=itemContext(talk.dataset.talkKind,talk.dataset.talkId);if(value)void talkAbout(value);return;}
 const routine=event.target.closest('[data-routine-link]');if(routine){openRoutines.add(routine.dataset.routineLink);location.hash='routines';return;}
 const work=event.target.closest('[data-work-link]');if(work){location.hash='work/tasks/'+work.dataset.workLink;return;}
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
  else if(action==='start_only_steve'||action==='restore_team'){path+='/visibility';method='POST';body={revision:payload.revision,idempotency_key:payload.idempotency_key,mode:action==='start_only_steve'?'steve_only':'all'};}
  else if(action!=='list')throw new Error('Esta ação ainda não está disponível.');
  try{const result=await api(agentURL(path,id,org),{method,body});if(!current())throw new DOMException('O espaço mudou.','AbortError');profileCache=null;return result;}catch(e){if(e.status===401&&current())void loseSession();throw e;}
 };
 const loadProfiles=async()=>{
  if(!current())return;
  agentEditor.update(null,{loading:true});
  try{
   const result=await request('list');
   if(!current())return;
   if(!Array.isArray(result?.profiles))throw new Error('A resposta do cadastro de agentes veio incompleta.');
   agentEditor.update(result,{loading:false});
   syncAgentCatalog(result);
  }catch(e){if(current())agentEditor.update(null,{loading:false,error:failure(e)});}
 };

 agentEditor=mountAgentEditor(content,{
  onAction:request,onContextChange:()=>syncPanelAssistant(),
  onNavigate:target=>{if(['office','intelligence'].includes(target))location.hash=target;},
  selectedProfile:agentEditorSelected||agentIdentity(agentId,agents).profileId,
  initialTab:page()==='integrations'?'integrations':'identity',
  onProfileChange:selectEditorAgent,onOpenArea:openAgentArea,
  onConverse:profile=>{
   if(hasPendingActions())return;
   selectEditorAgent(profile);
   openAgentConversation(profile);
  },
  onRetry:loadProfiles,onSaved:syncAgentCatalog,
 });
 agentEditorSelected=null;
 await loadProfiles();
}

async function loadAgentCatalog(ticket=contextId){
 const org=organizationId;
 const results=await Promise.allSettled(catalogParents.map(async parent=>{const result=await get(agentResourceURL('profiles',parent.id,org,[],true));return [parent.id,result.profiles];}));
 if(ticket!==contextId||org!==organizationId)return;
 catalogProfiles={};
 for(const result of results){if(result.status==='fulfilled'&&Array.isArray(result.value[1]))catalogProfiles[result.value[0]]=result.value[1];else if(result.status==='rejected'&&result.reason.status===401)throw result.reason;}
 agents=flattenAgentCatalog(catalogParents,catalogProfiles);
}
function syncAgentCatalog(result){
 if(!Array.isArray(result?.profiles))return;
 const previous=agentId,parent=agentIdentity(agentId,agents).parentId;
 catalogProfiles[parent]=result.profiles;agents=flattenAgentCatalog(catalogParents,catalogProfiles);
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
 if(!['overview','routines','processes','knowledge','memory','connections','intelligence','team','integrations'].includes(area))return;
 selectEditorAgent(profile);location.hash=area;
}

function panelPageContext(){
 if(!user||!isSaas()||!organizationId||!agentId||page()==='assistant-consent')return null;
 const identity=agentIdentity(agentId,agents),selected=agents.find(item=>item.id===agentId),screen=officeResource|| (page()==='conversations'?'office':['welcome','today'].includes(page())?'overview':['knowledge','rules'].includes(page())?'memory':Object.hasOwn(areaNames,page())?page():'overview');
 if(!selected)return null;
 const editor=['team','integrations'].includes(screen)?agentEditor?.getAssistantContext?.():null;
 const profile=editor?.profile_id||identity.profileId,name=editor?(editor.profile_name||(editor.profile_id==='__new_agent__'?'Novo agente':'Agente')):(selected.name||'Agente');
 const key=[organizationId,identity.parentId,profile,screen,editor?.tab||''].join('/');
 const allowed=['owner','operator'].includes(currentRole()),actions=['navigate'];
 const context={key,title:editor?.profile_id==='__new_agent__'?'Criar agente':screen==='organization'?'Configurações da organização':(page()==='conversations'?areaNames.conversations:areaNames[screen])+' · '+name,screen,profile_id:profile,profile_name:name,data:{scope:{organization_id:organizationId,parent_id:identity.parentId,profile_id:profile}},actions,suggestions:['O que posso fazer nesta tela?','Me ajude a configurar esta área.','O que você recomenda melhorar aqui?']};
 // The visible Office panel takes precedence over the selected agent's settings.
 const office=screen==='office'?officeView?.getAssistantContext?.():null;
 if(office){
  context.key+='/'+office.kind+'/'+(office.conversation_id||'new');
  if(office.kind==='meeting'){
   const phase=office.meeting_state;
   context.title=office.title?'Reunião · '+office.title:'Reunião';
   context.data.meeting_help={
    history:'Reuniões antigas ficam guardadas só para leitura. Não dá para iniciar nem continuar uma reunião.',
    replacement:'Para juntar agentes, a pessoa chama cada um com @ em um canal. Todos respondem no mesmo tópico.',
    result:'O documento reúne contribuições, decisões, divergências e próximos passos sugeridos. Abrir não registra revisão; use Marcar como revisado.',
    continuation:'Conversar só com Steve sobre isso prepara uma conversa com o resultado, para revisar e enviar.',
    closing:'Encerrar preserva o histórico e só é possível depois das execuções.'
   };
   context.suggestions=office.result?.present?['Como reviso o resultado desta reunião?','Como continuo este assunto?','Qual a diferença entre revisar e encerrar?']:['O que significa esta etapa da reunião?','Como continuo este assunto?'];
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
  if(form){context.key+='/'+form.kind+'/'+(form.task?.id||'new');context.title=form.kind==='task'?(form.mode==='new'?'Nova tarefa':'Tarefa · '+(form.task?.title||'Detalhes')):'Work · '+({projects:'Projetos',properties:'Propriedades','save-view':'Salvar visualização','view-settings':'Configurar visualização'}[form.kind]||'Configuração');context.data.work_form=form;}
  const workItems=workView?.getItems?.()||workSummary?.work_items||[];
  context.data.work=workItems.map(row=>({id:row.id,revision:row.revision,creator_id:row.creator_id,title:row.title,status:row.status,due_at:row.due_at,project_id:row.project_id,assignee_profile_id:row.assignee_profile_id,assignee_user_id:row.assignee_user_id,priority:row.priority,expected_delivery:row.expected_delivery,outcome:row.outcome,property_values:row.property_values,execution_state:row.execution?.state,capabilities:{update:allowed},dirty:form?.task?.id===row.id&&form.dirty===true}));
  context.data.work_total=workItems.length;
  context.data.projects=(workView?.getProjects?.()||workSummary?.projects||[]).map(row=>({id:row.id,name:row.name,status:row.status}));
  context.data.property_definitions=workView?.getProperties?.()||workSummary?.property_definitions||[];
  context.data.work_members=workView?.getMembers?.()||[];
  context.data.work_profiles=(profileCache?.profiles||[]).map(row=>({id:row.id,name:row.name||row.display_name||row.id}));
  if(allowed&&workView&&workItems.length)actions.push('work_open','work_update');
  context.data.guidance='Work reúne projetos e tarefas nas visualizações de tabela, Kanban e calendário. Pedidos imediatos no chat são executados na própria conversa. Pedidos explícitos para registrar, delegar ou agendar usam o protocolo de trabalho e retornam um cartão com o registro confirmado, ajustável no chat. Prazo de entrega é diferente do início da execução. Os controles Executar agora e Agendar ficam no topo da tarefa; agendamentos confirmados são acompanhados pelo servidor com o app fechado. Nunca afirme que salvou ou agendou algo antes da confirmação real do servidor. Configurações e alterações fora do protocolo de trabalho mantêm os controles de revisão próprios.';
  context.suggestions=['Como organizo este trabalho em projetos e tarefas?','Como delego uma tarefa com dia e horário?','Qual a diferença entre prazo e execução?'];
 }else context.data.summary={routines_total:data?.routines?.routines?.length,routines_enabled:data?.routines?.routines?.filter(row=>row.enabled).length};
 return context;
}
function disposePanelAssistant(){integrationsView?.setSteve(null);panelAssistant?.destroy();disposeSupabaseMcp();panelAssistant=null;panelAssistantKey='';lastAssistantEditorId='';panelItemContext=null;panelAssistantHost.hidden=true;}
function syncPanelAssistant(){
 if(invitation){disposePanelAssistant();return;}
 if(isGustavoWorkspace()||page()==='whatsapp-onboarding'){disposePanelAssistant();return;}
 const context=panelPageContext();
 if(!context||authScreen==='update'){disposePanelAssistant();return;}
 const scope=context.data.scope,key=user.id+'/'+scope.organization_id+'/'+scope.parent_id;
 const steve=catalogProfiles[scope.parent_id]?.find(profile=>profile.id==='default');
 if(!steve){disposePanelAssistant();return;}
 if(panelAssistantKey!==key){
  disposePanelAssistant();panelAssistantKey=key;
  const current=()=>panelAssistantKey===key&&!!user&&user.id+'/'+organizationId+'/'+agentIdentity(agentId,agents).parentId===key;
  const request=async(action,payload={},options={})=>{
   if(!current())throw new DOMException('O espaço mudou.','AbortError');
   let path='office/conversations',method='POST',body,query='';
   const about=taskRequest(action,payload);
   if(action==='create')body=payload;
   else if(action==='get'){path+='/'+encodeURIComponent(payload.conversation_id);method='GET';}
   else if(action==='message'){path+='/'+encodeURIComponent(payload.conversation_id)+'/messages';body={message:payload.message,idempotency_key:payload.idempotency_key,...(payload.work_page?{work_page:payload.work_page}:{})};}
   else if(about){path=about.resource;method=about.method;body=about.body;query=Object.entries(about.parameters).map(([name,value])=>'&'+name+'='+value).join('');}
   else if(action==='approval'){path='office/runs/'+encodeURIComponent(payload.run_id)+'/approval';body={request_id:payload.request_id,choice:payload.choice};}
   else if(action==='work_execute'){path='work/'+encodeURIComponent(payload.work_id)+'/execution';body=payload.body;}
   else throw new Error('Ação indisponível.');
   try{const result=await api(agentResourceURL(path,scope.parent_id,scope.organization_id,[],true)+query,{method,body,signal:options.signal});if(!current())throw new DOMException('O espaço mudou.','AbortError');return result;}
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
  panelAssistant=mountPanelAssistant(panelAssistantHost,{request,steve,prepareWorkPage,onCreateWork:prepareWork,readOnly:!['owner','operator'].includes(currentRole()),onApply:apply,authorizationLink,supabaseMcp,initialConversationId,onConversation:conversation=>{try{if(conversation)sessionStorage.setItem('doers-panel-assistant:'+key,conversation);else sessionStorage.removeItem('doers-panel-assistant:'+key);}catch{}}});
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
