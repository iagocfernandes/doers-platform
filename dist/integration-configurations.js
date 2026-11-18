import {escapeHTML as esc,icon} from './ui.js';
import {renderIntegrationBrand} from './integration-brand.js';
import {createIntegrationRuntime} from './integration-runtime.js';

const labels={api:'API',oauth2:'OAuth 2.0',mcp:'MCP'};
const authLabels={none:'Sem autenticação',api_key:'Chave de API',bearer:'Token de acesso',basic:'Usuário e senha',oauth2:'OAuth 2.0'};
const keyLabels={api_key:'Chave de API',token:'Token de acesso',username:'Usuário',password:'Senha',client_secret:'Client secret'};
const secretKeys={none:[],api_key:['api_key'],bearer:['token'],basic:['username','password'],oauth2:['client_secret']};
const authOptions={api:['api_key','bearer','basic','none'],oauth2:['oauth2'],mcp:['none','api_key','bearer','oauth2']};
const intents={key:'Tenho uma chave de API',mcp:'Tenho um link MCP',unknown:'Não sei como conectar'};
const goalLimit=700;
const oauthFields=[['authorization_url','URL de autorização','url'],['token_url','URL de token','url'],['client_id','Client ID','text'],['scopes','Permissões (scopes)','text'],['redirect_uri','URL de retorno (redirect URI)','url']];
const allowedFields=new Set(['base_url','header_name','url','resource_url','transport',...oauthFields.map(field=>field[0])]);
const safeError=error=>error?.code==='configuration_limit'?'O limite de configurações deste agente foi atingido.':error?.code==='profile_unsupported'?'A configuração personalizada ainda não está disponível neste perfil.':error?.status===409?'Esta configuração mudou. Feche a edição, atualize a lista e tente novamente.':error?.status===401?'Sua sessão expirou. Entre novamente.':error?.status===403?'Seu acesso permite apenas consultar as configurações.':error?.status===400?'Confira os campos. Use URLs HTTPS públicas, sem senha ou token no endereço.':error?.status===503?'A configuração personalizada ainda não está disponível neste ambiente.':'Não foi possível salvar. Seus dados continuam neste formulário para tentar novamente.';

function containsPrivateInput(value){
 return /(?:https?:\/\/|www\.|-----BEGIN [A-Z ]*PRIVATE KEY-----)/i.test(value)||
  /\b(?:bearer|basic)\s+[\w+/=.-]{6,}|\beyJ[\w-]+\.[\w-]+\.[\w-]+/i.test(value)||
  /\b(?:sk-[\w-]+|gh[pousr]_[\w]+|github_pat_[\w]+|xox[baprs]-[\w-]+|ntn_[\w]+|AIza[\w-]{20,}|AKIA[A-Z0-9]{16})\b/.test(value)||
  /(?:api[ _-]?key|chave(?: de api)?|token|client[ _-]?secret|senha|password|authorization)["']?\s*(?:[:=]\s*|é\s+)\S+/i.test(value)||
  /\b\d{18,}\b/.test(value)||
  (value.match(/[a-z0-9_-]{24,}/gi)||[]).some(part=>/[a-z]/i.test(part)&&/[0-9_-]/.test(part));
}
const publicName=value=>typeof value==='string'&&!containsPrivateInput(value)?value.trim().replace(/\s+/g,' ').slice(0,120):'';

// This editor only saves configuration. It never starts OAuth, calls a service or enables agent tools.
export function mountIntegrationConfigurations(root,{api,url,organizationId,agentId,profileId,readOnly=false,available=false,runtimeAvailable=false,onSessionExpired=()=>{},onHelp,onContextChange=()=>{}}){
 let disposed=false,epoch=0,rows=[],loading=false,message='',modal=null,writing=false,command=null;
 let intent='',selection={},lastHelp=null,contextChangePending=false;
 const doc=root.ownerDocument;
 root.innerHTML=`<section class="integration-configurations" aria-labelledby="other-integrations-title">
  <div class="integration-config-heading"><h3 id="other-integrations-title">Integrações personalizadas</h3><button class="btn btn-secondary" type="button" data-config-refresh>Atualizar configurações</button></div>
  <form class="integration-config-guide" data-config-guide>
   <div class="integration-config-guide-heading"><span aria-hidden="true">${icon('spark')}</span><div><h4>Conecte com a ajuda do Steve</h4><p data-config-guide-description></p></div></div>
   <p class="integration-config-guidance" data-config-service hidden></p>
   <label for="integration-config-goal">Qual serviço você quer conectar e para quê?</label>
   <textarea id="integration-config-goal" rows="2" maxlength="${goalLimit}" autocomplete="off" aria-describedby="integration-config-goal-hint" placeholder="Quero conectar o Airtable para consultar os pedidos da minha equipe."></textarea>
   <p id="integration-config-goal-hint" class="integration-config-guidance">Use o nome do serviço e seu objetivo. Preencha credenciais e URLs no formulário de configuração.</p>
   <div class="integration-config-intents" role="group" aria-label="Escolha como começar">${Object.entries(intents).map(([id,label])=>`<button type="button" data-config-intent="${id}" aria-pressed="false">${label}</button>`).join('')}</div>
   <div class="integration-config-guide-actions"><button class="btn btn-primary" type="submit">${icon('chat')} Pedir ao Steve</button><button class="btn btn-secondary" type="button" data-config-resume hidden>Voltar à configuração em edição</button></div>
   <p class="integration-config-status" role="status" data-config-help-status></p>
  </form>
  <details class="integration-config-manual"><summary>Configurar manualmente</summary><div class="integration-config-choices">${Object.entries(labels).map(([kind,label])=>`<button class="integration-config-choice" type="button" data-config-new="${kind}">${renderIntegrationBrand({id:kind==='mcp'?'mcp':'api'})}<strong>${label}</strong><span>${kind==='api'?'Chave, token ou usuário e senha':kind==='oauth2'?'Client ID, retorno e permissões':'URL, transporte e autenticação'}</span></button>`).join('')}</div></details>
  <p role="status" class="integration-config-status" data-config-status></p>
  <div class="integration-config-list" data-config-list></div>
  <p class="tenant-integrations-footnote">Salvar registra a configuração. Autorizar a conta e liberar ferramentas são etapas separadas.</p></section>`;
 const guide=root.querySelector('[data-config-guide]'),goal=guide.querySelector('textarea'),guideFeedback=guide.querySelector('[data-config-help-status]');
 const resume=guide.querySelector('[data-config-resume]'),refreshButton=root.querySelector('[data-config-refresh]');
 const list=root.querySelector('[data-config-list]'),choices=[...root.querySelectorAll('[data-config-new]')];
 const runtime=runtimeAvailable?createIntegrationRuntime({api,url,organizationId,agentId,profileId,readOnly,onChange:render,onSessionExpired}):null;
 const scope=value=>value?.organization_id===organizationId&&value?.agent_id===agentId&&value?.profile_id===profileId&&Array.isArray(value.configurations);
 const findRow=id=>rows.find(row=>row.id===id);
 const canWrite=()=>!disposed&&available&&!readOnly;
 const canPrepare=()=>canWrite()&&!writing&&!modal;
 function notifyContext(){
  if(contextChangePending)return;
  contextChangePending=true;
  queueMicrotask(()=>{contextChangePending=false;if(!disposed)onContextChange()});
 }
 function project(row){
  if(!row||typeof row.id!=='string'||!/^[0-9a-f-]{36}$/.test(row.id)||!Object.hasOwn(labels,row.kind)||!Object.hasOwn(authLabels,row.auth_type)||typeof row.name!=='string'||!Number.isInteger(row.revision))return null;
  const settings=Object.fromEntries(Object.entries(row.settings||{}).filter(([key,value])=>allowedFields.has(key)&&typeof value==='string'));
  return {id:row.id,name:row.name,kind:row.kind,auth_type:row.auth_type,settings,revision:row.revision,
   secret_fields_set:Array.isArray(row.secret_fields_set)?row.secret_fields_set.filter(key=>Object.hasOwn(keyLabels,key)):[]};
 }
 function update(value){
  if(!scope(value))throw new Error('scope');
  available=value.available===true;readOnly=readOnly||value.read_only!==false;runtime?.setReadOnly(readOnly||!available);
  rows=value.configurations.map(project).filter(Boolean);render();if(runtime)void runtime.refresh();
 }
 function replacementControl(previous){
  const attribute=['data-config-edit','data-config-help','data-config-remove'].find(name=>previous?.hasAttribute(name));
  if(!attribute)return null;
  return [...list.querySelectorAll(`[${attribute}]`)].find(button=>button.getAttribute(attribute)===previous.getAttribute(attribute));
 }
 function render(){
  if(disposed)return;
  const focused=list.contains(doc.activeElement)?doc.activeElement:null;
  refreshButton.hidden=!available;
  refreshButton.disabled=loading;
  choices.forEach(button=>{button.disabled=!canWrite()});
  guide.querySelector('[data-config-guide-description]').textContent=canWrite()?'Steve ajuda a escolher o caminho e pode preparar o formulário para você revisar.':'Steve ajuda a escolher o caminho e a reunir os dados necessários.';
  root.querySelector('[data-config-status]').textContent=message||(loading?'Consultando configurações…':!available?'A configuração personalizada ainda não está disponível neste ambiente.':readOnly?'Seu acesso permite consultar. Um operador pode configurar integrações.':'');
  list.innerHTML=rows.map(row=>`<article class="tenant-integration-card" data-configuration="${esc(row.id)}">
   <div class="tenant-integration-title"><div class="integration-service-name">${renderIntegrationBrand({kind:row.kind})}<h4>${esc(row.name)}</h4></div>${runtime?'':'<span class="tenant-integration-state">Salva · não verificada</span>'}</div>
   <p>${labels[row.kind]} · ${authLabels[row.auth_type]}</p>${runtime?runtime.controls(row):'<p>Autorizar a conta e verificar a conexão são as próximas etapas quando disponíveis.</p>'}
   <div class="tenant-integration-actions"><button type="button" class="btn btn-secondary" data-config-help="${row.id}">Pedir ajuda ao Steve</button>${canWrite()?`<button type="button" class="btn btn-secondary" data-config-edit="${row.id}">Editar</button><button type="button" class="integration-config-remove" data-config-remove="${row.id}">Remover configuração</button>`:''}</div>
   <p class="integration-config-status" role="status" data-config-card-feedback></p></article>`).join('');
  list.querySelectorAll('[data-config-help]').forEach(button=>button.addEventListener('click',()=>requestHelp({id:button.dataset.configHelp},button.closest('article').querySelector('[data-config-card-feedback]'))));
  list.querySelectorAll('[data-config-edit]').forEach(button=>button.addEventListener('click',()=>{const row=findRow(button.dataset.configEdit);if(row)open(row)}));
  list.querySelectorAll('[data-config-remove]').forEach(button=>button.addEventListener('click',()=>remove(findRow(button.dataset.configRemove))));
  runtime?.bind(list,findRow);
  replacementControl(focused)?.focus();
  notifyContext();
 }
 function describeHelp(id,context){
  const row=id==='setup'?null:findRow(id);
  if(disposed||id!=='setup'&&!row)return null;
  const kind=context?.kind||row?.kind,auth=context?.auth_type||row?.auth_type;
  const name=publicName(row?.name||context?.name);
  const runtimeStatus=row&&list.querySelector(`[data-configuration="${row.id}"] [data-runtime-state]`);
  const state=runtimeStatus?.dataset.runtimeState;
  let step='Identifique a opção de conexão que atende ao objetivo. Peça só os dados públicos que faltarem para preparar uma configuração para revisão.';
  if(!available)step='Oriente quais dados públicos preparar. O painel ainda não permite salvar esta configuração neste ambiente.';
  else if(readOnly)step='Oriente a configuração para que um operador possa revisar e realizar as etapas no painel.';
  else if(context?.editing)step='Ajude a revisar o formulário em edição. Chaves e senhas são informadas nos campos do painel.';
  else if(row){
   if(!runtime)step='Confira a disponibilidade de autorização e verificação antes de usar ferramentas.';
   else if(state==='verified')step='Confira as ferramentas disponíveis no cartão antes de aprovar uma execução.';
   else if(state==='authorization_pending')step='Conclua a autorização na página do serviço e volte para verificar a conexão.';
   else if(row.auth_type==='oauth2'&&state!=='authorized')step='Use Autorizar conta e revise as permissões na página do serviço.';
   else step='Use Verificar conexão para conferir o acesso e as ferramentas disponíveis.';
  }
  const stateLabel=context?.editing?(row?'Alterações em edição. A configuração salva só muda ao salvar.':'Formulário em edição. A configuração ainda não foi salva.'):
   row?(runtimeStatus?.textContent||'Salva · não verificada'):'Configuração a preparar.';
  return {
   title:name||'Configuração de integração',sourceLabel:'Integração personalizada',source:{kind:'integration_configuration',id},
   excerpt:[name&&`Serviço: ${name}`,labels[kind]&&`Tipo: ${labels[kind]}`,authLabels[auth]&&`Autenticação: ${authLabels[auth]}`,
    context?.goal&&`Objetivo: ${context.goal}`,intents[context?.intent]&&`Ponto de partida: ${intents[context.intent]}`,`Estado: ${stateLabel}`,`Próximo passo: ${step}`].filter(Boolean).join('\n'),
   suggestions:row?['Me guie pela próxima etapa desta integração.','Que acesso já foi confirmado pelo painel?']:
    context?.editing?['Me ajude a preencher este formulário.','Quais dados preciso obter no serviço?']:
    ['Me ajude a escolher como conectar este serviço e prepare a configuração para eu revisar.','Quais informações do serviço ainda preciso reunir?'],
  };
 }
 function helpContext(id='setup'){
  return describeHelp(id,lastHelp?.id===id?lastHelp:null);
 }
 function requestHelp(context,feedback,editor=null){
  const id=context.id||'setup',details=describeHelp(id,context);
  if(!details)return;
  const previous=lastHelp;
  lastHelp={...context,id};
  if(editor){editor.hidden=true;resume.hidden=false;resume.focus()}
  feedback.textContent='';
  if(typeof onHelp==='function'&&onHelp(details)!==false){notifyContext();return}
  lastHelp=previous;
  if(editor)resumeDraft();
  feedback.textContent='O chat do Steve está indisponível neste perfil. '+details.excerpt.split('\n').at(-1);
 }
 function openGuide(preset={}){
  if(disposed)return false;
  const row=findRow(preset.id);
  selection={id:row?.id,name:publicName(row?.name||preset.name),kind:Object.hasOwn(labels,preset.kind)?preset.kind:undefined,
   auth_type:Object.hasOwn(authLabels,preset.auth_type)?preset.auth_type:undefined};
  const service=guide.querySelector('[data-config-service]');
  service.textContent=selection.name?`Serviço escolhido: ${selection.name}`:'';
  service.hidden=!selection.name;
  guideFeedback.textContent='';
  goal.focus();
  return true;
 }
 function resumeDraft(){
  if(!modal?.node.hidden)return;
  modal.node.hidden=false;
  resume.hidden=true;
  modal.node.querySelector('[data-config-form-help]')?.focus();
 }
 function prepare(preset){
  const name=publicName(preset?.name);
  if(!canPrepare()||!Object.hasOwn(authOptions,preset?.kind)||!authOptions[preset.kind].includes(preset.auth_type)||!name)return false;
  const settings=Object.fromEntries(Object.entries(preset.settings||{}).filter(([key,value])=>allowedFields.has(key)&&typeof value==='string'));
  return open({kind:preset.kind,name,auth_type:preset.auth_type,settings},true);
 }
 guide.addEventListener('submit',event=>{
  event.preventDefault();
  const value=goal.value.trim();
  if(!value&&!intent&&!selection.name){guideFeedback.textContent='Conte qual ferramenta você quer conectar ou escolha uma opção para começar.';goal.focus();return}
  if(containsPrivateInput(value)){guideFeedback.textContent='Remova links e possíveis credenciais. Use só o nome da ferramenta e o que você quer fazer.';goal.focus();return}
  requestHelp({...selection,goal:value.slice(0,goalLimit),intent},guideFeedback);
 });
 const intentButtons=[...guide.querySelectorAll('[data-config-intent]')];
 intentButtons.forEach(button=>button.addEventListener('click',()=>{
  intent=intent===button.dataset.configIntent?'':button.dataset.configIntent;
  intentButtons.forEach(option=>option.setAttribute('aria-pressed',String(option.dataset.configIntent===intent)));
  guideFeedback.textContent='';
 }));
 goal.addEventListener('input',()=>{guideFeedback.textContent=''});
 resume.addEventListener('click',resumeDraft);
 refreshButton.addEventListener('click',refresh);
 choices.forEach(button=>button.addEventListener('click',()=>open({kind:button.dataset.configNew})));
 async function refresh(){
  if(disposed||loading||writing||!available)return;
  const ticket=++epoch;loading=true;message='';render();
  try{const value=await api(url('/configurations'));if(!disposed&&ticket===epoch)update(value)}
  catch(error){if(!disposed&&ticket===epoch){message='Não foi possível consultar as configurações. Tente atualizar.';if(error?.status===401){close();onSessionExpired()}}}
  finally{if(!disposed&&ticket===epoch){loading=false;render()}}
 }
 function close(){
  if(!modal)return;
  const old=modal;modal=null;
  old.node.querySelectorAll('[data-secret]').forEach(input=>{input.value=''});
  old.controller.abort();old.node.remove();command=null;resume.hidden=true;
  if(lastHelp?.editing)lastHelp=null;
  if(!disposed){
   const previous=old.previous?.isConnected&&old.previous!==doc.body?old.previous:replacementControl(old.previous);
   const fallback=refreshButton.hidden||refreshButton.disabled?goal:refreshButton;
   (previous||fallback).focus();
   notifyContext();
  }
 }
 function dialog(title,body){
  close();const node=doc.createElement('div'),controller=new AbortController(),previous=doc.activeElement;
  node.className='tenant-modal-backdrop integration-config-backdrop';node.innerHTML=`<section class="tenant-modal integration-config-modal" role="dialog" aria-modal="true" aria-labelledby="integration-config-title"><header><h3 id="integration-config-title">${esc(title)}</h3><button type="button" data-config-close aria-label="Fechar configuração">×</button></header>${body}</section>`;
  doc.body.append(node);modal={node,controller,previous};
  node.querySelector('[data-config-close]').addEventListener('click',close);
  node.addEventListener('click',event=>{if(event.target===node)close()});
  node.addEventListener('keydown',event=>{
   if(event.key==='Escape'){event.preventDefault();close();return}
   if(event.key!=='Tab')return;
   const controls=[...node.querySelectorAll('button:not(:disabled),input:not(:disabled),select:not(:disabled),textarea:not(:disabled),a[href]')].filter(el=>!el.hidden);
   if(event.shiftKey&&doc.activeElement===controls[0]){event.preventDefault();controls.at(-1)?.focus()}
   else if(!event.shiftKey&&doc.activeElement===controls.at(-1)){event.preventDefault();controls[0]?.focus()}
  });notifyContext();return node;
 }
 function open(preset={},prepared=false){
  if(!canWrite()||writing)return false;
  if(modal?.node.hidden){resumeDraft();return false}
  const kind=Object.hasOwn(labels,preset.kind)?preset.kind:'api',editing=!!preset.id;
  const originalAuth=preset.auth_type||(kind==='oauth2'?'oauth2':kind==='mcp'?'none':'bearer');
  const node=dialog(editing?'Editar '+preset.name:prepared?'Revisar configuração sugerida pelo Steve':'Configurar '+labels[kind],`<p>${prepared?'Confira os dados sugeridos e preencha as credenciais exigidas pelo serviço.':'Preencha os dados indicados pelo serviço.'} Depois de salvar, use os controles de autorização e verificação disponíveis no cartão.</p><form data-config-form><label>Nome da integração<input name="name" type="text" maxlength="120" required autocomplete="off" value="${esc(preset.name||'')}"></label><label>Autenticação<select name="auth_type">${authOptions[kind].map(auth=>`<option value="${auth}" ${auth===originalAuth?'selected':''}>${esc(authLabels[auth])}</option>`).join('')}</select></label><div data-config-settings></div><div data-config-secrets></div><p class="integration-config-guidance">Preencha chaves, tokens e senhas só neste formulário. Para pedir ajuda, use o botão abaixo.</p><p role="status" data-config-feedback></p><div class="tenant-integration-actions"><button class="btn btn-primary" type="submit">Salvar configuração</button><button class="btn btn-secondary" type="button" data-config-form-help>Pedir ajuda ao Steve</button><button class="btn btn-secondary" type="button" data-config-cancel>Cancelar</button></div></form>`);
  const form=node.querySelector('form'),settingsRoot=node.querySelector('[data-config-settings]'),secretsRoot=node.querySelector('[data-config-secrets]'),auth=form.elements.auth_type,feedback=node.querySelector('[data-config-feedback]');
  let settings={...preset.settings};
  const fields=()=>{
   const base=kind==='api'?[['base_url','URL base da API','url']]:kind==='mcp'?[['url','URL do servidor MCP','url'],['transport','Transporte','select']]:[['resource_url','URL base da API autorizada','url']];
   return [...base,...(auth.value==='api_key'?[['header_name','Nome do cabeçalho da chave','text']]:[]),...(auth.value==='oauth2'?oauthFields:[])];
  };
  function paintFields(){
   secretsRoot.querySelectorAll('[data-secret]').forEach(input=>{input.value=''});
   settingsRoot.innerHTML=fields().map(([key,label,type])=>`<label>${esc(label)}${type==='select'?`<select data-setting="${key}"><option value="streamable_http" ${settings[key]!=='sse'?'selected':''}>Streamable HTTP</option><option value="sse" ${settings[key]==='sse'?'selected':''}>SSE</option></select>`:`<input data-setting="${key}" type="${type}" maxlength="${key==='scopes'?1000:key==='header_name'?64:key==='client_id'?256:2048}" ${key!=='scopes'?'required':''} autocomplete="off" spellcheck="false" placeholder="${type==='url'?'https://…':key==='header_name'?'X-API-Key':key==='scopes'?'Permissões separadas por espaço':''}" value="${esc(settings[key]|| (key==='header_name'?'X-API-Key':''))}">`}</label>`).join('');
   secretsRoot.innerHTML=secretKeys[auth.value].map(key=>{
    const saved=auth.value===originalAuth&&preset.secret_fields_set?.includes(key),optional=key==='client_secret';
    return `<label>${esc(preset.secret_labels?.[key]||keyLabels[key])}${optional?' (opcional)':''}<input type="${key==='username'?'text':'password'}" data-secret="${key}" maxlength="2048" autocomplete="off" spellcheck="false" autocapitalize="none" ${!saved&&!optional?'required':''} placeholder="${saved?'Já informado. Deixe vazio para manter.':''}"></label>`;
   }).join('');
  }
  auth.addEventListener('change',()=>{for(const input of settingsRoot.querySelectorAll('[data-setting]'))settings[input.dataset.setting]=input.value;paintFields();command=null;feedback.textContent=''});
  const targets=['base_url','url','resource_url','authorization_url','token_url','client_id','redirect_uri'];
  settingsRoot.addEventListener('input',()=>{
   const changed=targets.some(key=>(settingsRoot.querySelector(`[data-setting="${key}"]`)?.value||'')!==(preset.settings?.[key]||''));
   for(const input of secretsRoot.querySelectorAll('[data-secret]')){
    const saved=auth.value===originalAuth&&preset.secret_fields_set?.includes(input.dataset.secret);
    input.required=input.dataset.secret!=='client_secret'&&(!saved||changed);
    input.placeholder=saved&&!changed?'Já informado. Deixe vazio para manter.':saved?'Informe novamente ao alterar o serviço.':'';
   }
  });
  form.querySelector('[data-config-cancel]').addEventListener('click',close);paintFields();
  form.querySelector('[data-config-form-help]').addEventListener('click',()=>requestHelp({id:preset.id,name:publicName(preset.name),kind,auth_type:auth.value,editing:true},feedback,node));
  form.addEventListener('submit',async event=>{
   event.preventDefault();if(!canWrite()||writing||node.hidden||modal?.node!==node||!form.reportValidity())return;
   const configuration={id:preset.id||null,name:form.elements.name.value.trim(),kind,auth_type:auth.value,
    settings:Object.fromEntries([...settingsRoot.querySelectorAll('[data-setting]')].map(input=>[input.dataset.setting,input.value.trim()])),
    credentials:Object.fromEntries([...secretsRoot.querySelectorAll('[data-secret]')].filter(input=>input.value!=='').map(input=>[input.dataset.secret,input.value]))};
   const unsigned={expected_revision:preset.revision||0,configuration},signature=JSON.stringify(unsigned);
   if(!command||command.signature!==signature)command={signature,key:crypto.randomUUID()};
   const body={idempotency_key:command.key,...unsigned},current=modal;
   writing=true;form.querySelectorAll('input,button,select').forEach(control=>{control.disabled=true});feedback.textContent='Salvando configuração…';
   try{
    const result=await api(url('/configurations'),{method:'POST',body,signal:current.controller.signal});
    if(disposed||modal!==current)return;update(result);close();message='Configuração salva.';render();
   }catch(error){if(!disposed&&modal===current){feedback.textContent=safeError(error);if(error?.status===401){close();onSessionExpired()}}}
   finally{writing=false;if(modal===current)form.querySelectorAll('input,button,select').forEach(control=>{control.disabled=false})}
  });form.elements.name.focus();return true;
 }
 function remove(row){
  if(!row||!canWrite()||writing)return;
  if(modal?.node.hidden){resumeDraft();return}
  const node=dialog('Remover configuração',`<p>Remover a configuração de <strong>${esc(row.name)}</strong>? Isso não revoga acessos no serviço de origem.</p><p role="status" data-remove-feedback></p><div class="tenant-integration-actions"><button class="btn btn-primary" type="button" data-remove-confirm>Confirmar remoção</button><button class="btn btn-secondary" type="button" data-config-cancel>Cancelar</button></div>`),key=crypto.randomUUID();
  node.querySelector('[data-config-cancel]').addEventListener('click',close);
  node.querySelector('[data-remove-confirm]').addEventListener('click',async()=>{
   if(!canWrite()||writing||modal?.node!==node)return;const current=modal;writing=true;node.querySelectorAll('button').forEach(button=>{button.disabled=true});
   try{const result=await api(url('/configurations/'+encodeURIComponent(row.id)+'/remove'),{method:'POST',body:{idempotency_key:key,expected_revision:row.revision},signal:current.controller.signal});if(disposed||modal!==current)return;update(result);close();message='Configuração removida.';render()}
   catch(error){if(!disposed&&modal===current){node.querySelector('[data-remove-feedback]').textContent=safeError(error);if(error?.status===401){close();onSessionExpired()}}}
   finally{writing=false;if(modal===current)node.querySelectorAll('button').forEach(button=>{button.disabled=false})}
  });node.querySelector('[data-config-cancel]').focus();
 }
 render();if(available)void refresh();
 return {open,openGuide,helpContext,prepare,canPrepare,refresh,busy:()=>writing||runtime?.busy()===true,destroy(){disposed=true;epoch++;close();runtime?.destroy();rows=[];goal.value='';selection={};lastHelp=null;root.replaceChildren()}};
}
