import {escapeHTML as esc} from './ui.js';
import {renderIntegrationBrand} from './integration-brand.js';
import {createIntegrationRuntime} from './integration-runtime.js';

const labels={api:'API',oauth2:'OAuth 2.0',mcp:'MCP'};
const authLabels={none:'Sem autenticação',api_key:'Chave de API',bearer:'Token de acesso',basic:'Usuário e senha',oauth2:'OAuth 2.0'};
const keyLabels={api_key:'Chave de API',token:'Token de acesso',username:'Usuário',password:'Senha',client_secret:'Client secret'};
const secretKeys={none:[],api_key:['api_key'],bearer:['token'],basic:['username','password'],oauth2:['client_secret']};
const oauthFields=[['authorization_url','URL de autorização','url'],['token_url','URL de token','url'],['client_id','Client ID','text'],['scopes','Permissões (scopes)','text'],['redirect_uri','URL de retorno (redirect URI)','url']];
const allowedFields=new Set(['base_url','header_name','url','resource_url','transport',...oauthFields.map(field=>field[0])]);
const safeError=error=>error?.code==='configuration_limit'?'O limite de configurações deste agente foi atingido.':error?.code==='profile_unsupported'?'A configuração personalizada ainda não está disponível neste perfil.':error?.status===409?'Esta configuração mudou. Feche a edição, atualize a lista e tente novamente.':error?.status===401?'Sua sessão expirou. Entre novamente.':error?.status===403?'Seu acesso permite apenas consultar as configurações.':error?.status===400?'Confira os campos. Use URLs HTTPS públicas, sem senha ou token no endereço.':error?.status===503?'A configuração personalizada ainda não está disponível neste ambiente.':'Não foi possível salvar. Seus dados continuam neste formulário para tentar novamente.';

// This editor only saves configuration. It never starts OAuth, calls a service or enables agent tools.
export function mountIntegrationConfigurations(root,{api,url,organizationId,agentId,profileId,readOnly=false,available=false,runtimeAvailable=false,onSessionExpired=()=>{}}){
 let disposed=false,epoch=0,rows=[],loading=false,message='',modal=null,writing=false,command=null;
 const runtime=runtimeAvailable?createIntegrationRuntime({api,url,organizationId,agentId,profileId,readOnly,onChange:render,onSessionExpired}):null;
 const scope=value=>value?.organization_id===organizationId&&value?.agent_id===agentId&&value?.profile_id===profileId&&Array.isArray(value.configurations);
 function project(row){
  if(!row||typeof row.id!=='string'||!/^[0-9a-f-]{36}$/.test(row.id)||!labels[row.kind]||!authLabels[row.auth_type]||typeof row.name!=='string'||!Number.isInteger(row.revision))return null;
  const settings=Object.fromEntries(Object.entries(row.settings||{}).filter(([key,value])=>allowedFields.has(key)&&typeof value==='string'));
  return {id:row.id,name:row.name,kind:row.kind,auth_type:row.auth_type,settings,revision:row.revision,
   secret_fields_set:Array.isArray(row.secret_fields_set)?row.secret_fields_set.filter(key=>Object.hasOwn(keyLabels,key)):[]};
 }
 function update(value){
  if(!scope(value))throw new Error('scope');
  available=value.available===true;readOnly=readOnly||value.read_only!==false;runtime?.setReadOnly(readOnly);
  rows=value.configurations.map(project).filter(Boolean);render();if(runtime)void runtime.refresh();
 }
 function render(){
  if(disposed)return;
  root.innerHTML=`<section class="integration-configurations" aria-labelledby="other-integrations-title"><div class="integration-config-heading"><div><h3 id="other-integrations-title">Outras integrações</h3><p>Configure uma API, um aplicativo OAuth ou um servidor MCP.</p></div>${available?'<button class="btn btn-secondary" type="button" data-config-refresh>Atualizar configurações</button>':''}</div>
   <div class="integration-config-choices">${Object.entries(labels).map(([kind,label])=>`<button class="integration-config-choice" type="button" data-config-new="${kind}" ${readOnly||!available?'disabled':''}>${renderIntegrationBrand({id:kind==='mcp'?'mcp':'api'})}<strong>${esc(label)}</strong><span>${kind==='api'?'Chave, token ou usuário e senha':kind==='oauth2'?'Client ID, retorno e permissões':'URL, transporte e autenticação'}</span></button>`).join('')}</div>
   <p role="status" class="integration-config-status">${esc(message||(loading?'Consultando configurações…':!available?'A configuração personalizada ainda não está disponível neste ambiente.':readOnly?'Seu acesso permite consultar. Um operador pode configurar integrações.':''))}</p>
   <div class="integration-config-list">${rows.map(row=>`<article class="tenant-integration-card" data-configuration="${esc(row.id)}"><div class="tenant-integration-title"><div class="integration-service-name">${renderIntegrationBrand({kind:row.kind})}<h4>${esc(row.name)}</h4></div>${runtime?'':'<span class="tenant-integration-state">Salva · não verificada</span>'}</div><p>${esc(labels[row.kind])} · ${esc(authLabels[row.auth_type])}</p>${runtime?runtime.controls(row):'<p>A configuração está salva. Nenhuma conexão ou ferramenta foi ativada.</p>'}<div class="tenant-integration-actions">${!readOnly&&available?`<button type="button" class="btn btn-secondary" data-config-edit="${esc(row.id)}">Editar</button><button type="button" class="integration-config-remove" data-config-remove="${esc(row.id)}">Remover configuração</button>`:''}</div></article>`).join('')}</div>
   <p class="tenant-integrations-footnote">Salvar prepara os dados da integração. A autorização da conta e a liberação de ferramentas para o agente são etapas separadas.</p></section>`;
  root.querySelector('[data-config-refresh]')?.addEventListener('click',()=>refresh());
  root.querySelectorAll('[data-config-new]').forEach(button=>button.addEventListener('click',()=>open({kind:button.dataset.configNew})));
  root.querySelectorAll('[data-config-edit]').forEach(button=>button.addEventListener('click',()=>open(rows.find(row=>row.id===button.dataset.configEdit))));
  root.querySelectorAll('[data-config-remove]').forEach(button=>button.addEventListener('click',()=>remove(rows.find(row=>row.id===button.dataset.configRemove))));
  runtime?.bind(root,id=>rows.find(row=>row.id===id));
 }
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
  old.controller.abort();old.node.remove();command=null;
  if(old.previous?.isConnected)old.previous.focus();
 }
 function dialog(title,body){
  close();const node=root.ownerDocument.createElement('div'),controller=new AbortController(),previous=document.activeElement;
  node.className='tenant-modal-backdrop';node.innerHTML=`<section class="tenant-modal integration-config-modal" role="dialog" aria-modal="true" aria-labelledby="integration-config-title"><header><h3 id="integration-config-title">${esc(title)}</h3><button type="button" data-config-close aria-label="Fechar configuração">×</button></header>${body}</section>`;
  document.body.append(node);modal={node,controller,previous};
  node.querySelector('[data-config-close]').addEventListener('click',close);
  node.addEventListener('click',event=>{if(event.target===node)close()});
  node.addEventListener('keydown',event=>{
   if(event.key==='Escape'){event.preventDefault();close();return}
   if(event.key!=='Tab')return;
   const controls=[...node.querySelectorAll('button:not(:disabled),input:not(:disabled),select:not(:disabled),textarea:not(:disabled),a[href]')].filter(el=>!el.hidden);
   if(event.shiftKey&&document.activeElement===controls[0]){event.preventDefault();controls.at(-1)?.focus()}
   else if(!event.shiftKey&&document.activeElement===controls.at(-1)){event.preventDefault();controls[0]?.focus()}
  });return node;
 }
 function open(preset={}){
  if(disposed||readOnly||!available||writing)return;
  const kind=labels[preset.kind]?preset.kind:'api',editing=!!preset.id;
  let originalAuth=preset.auth_type|| (kind==='oauth2'?'oauth2':kind==='mcp'?'none':'bearer');
  const node=dialog(editing?'Editar '+preset.name:'Configurar '+labels[kind],`<p>Preencha os dados indicados pelo serviço. Salvar não inicia conexões nem autorizações.</p><form data-config-form><label>Nome da integração<input name="name" type="text" maxlength="120" required autocomplete="off" value="${esc(preset.name||'')}"></label><label>Autenticação<select name="auth_type">${(kind==='oauth2'?['oauth2']:kind==='mcp'?['none','api_key','bearer','oauth2']:['api_key','bearer','basic','none']).map(auth=>`<option value="${auth}" ${auth===originalAuth?'selected':''}>${esc(authLabels[auth])}</option>`).join('')}</select></label><div data-config-settings></div><div data-config-secrets></div><p class="integration-config-guidance">Os valores de chaves e senhas não aparecem na lista nem são gravados no armazenamento do navegador.</p><p role="status" data-config-feedback></p><div class="tenant-integration-actions"><button class="btn btn-primary" type="submit">Salvar configuração</button><button class="btn btn-secondary" type="button" data-config-cancel>Cancelar</button></div></form>`);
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
  form.addEventListener('submit',async event=>{
   event.preventDefault();if(writing||modal?.node!==node||!form.reportValidity())return;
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
  });form.elements.name.focus();
 }
 function remove(row){
  if(!row||disposed||readOnly||writing)return;
  const node=dialog('Remover configuração',`<p>Remover a configuração de <strong>${esc(row.name)}</strong>? Isso não revoga acessos no serviço de origem.</p><p role="status" data-remove-feedback></p><div class="tenant-integration-actions"><button class="btn btn-primary" type="button" data-remove-confirm>Confirmar remoção</button><button class="btn btn-secondary" type="button" data-config-cancel>Cancelar</button></div>`),key=crypto.randomUUID();
  node.querySelector('[data-config-cancel]').addEventListener('click',close);
  node.querySelector('[data-remove-confirm]').addEventListener('click',async()=>{
   if(writing)return;const current=modal;writing=true;node.querySelectorAll('button').forEach(button=>{button.disabled=true});
   try{const result=await api(url('/configurations/'+encodeURIComponent(row.id)+'/remove'),{method:'POST',body:{idempotency_key:key,expected_revision:row.revision},signal:current.controller.signal});if(disposed||modal!==current)return;update(result);close();message='Configuração removida.';render()}
   catch(error){if(!disposed&&modal===current){node.querySelector('[data-remove-feedback]').textContent=safeError(error);if(error?.status===401){close();onSessionExpired()}}}
   finally{writing=false;if(modal===current)node.querySelectorAll('button').forEach(button=>{button.disabled=false})}
  });node.querySelector('[data-config-cancel]').focus();
 }
 render();if(available)void refresh();
 return {open,refresh,busy:()=>writing||runtime?.busy()===true,destroy(){disposed=true;epoch++;close();runtime?.destroy();rows=[];root.replaceChildren()}};
}
