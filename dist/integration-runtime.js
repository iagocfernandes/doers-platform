import {escapeHTML as esc} from './ui.js';

const labels={configured:'Salva · não verificada',authorization_pending:'Autorização pendente',authorized:'Conta autorizada',verified:'Conexão verificada',disconnected:'Desconectada nesta plataforma',error:'Precisa de conferência',expired:'Autorização expirada'};
const errorText=error=>({integration_approval_required:'Confirme a ação antes de executar.',integration_execution_uncertain:'O resultado não foi confirmado. Não repita esta execução antes da conferência.',integration_result_unknown:'O resultado não foi confirmado. Não repita esta execução antes da conferência.',integration_authorization_required:'Autorize a conta antes de verificar a conexão.',integration_invalid_catalog:'O servidor retornou um formato de ferramenta ainda não suportado.',integration_redirect_not_allowed:'A URL de retorno precisa estar autorizada para este ambiente.',revision_conflict:'A configuração mudou. Atualize antes de continuar.'}[error?.code]||(error?.status===401?'Sua sessão expirou. Entre novamente.':error?.status===403?'Seu acesso permite apenas consultar.':'Não foi possível concluir a operação. Confira o estado antes de tentar novamente.'));
const uncertain=error=>['integration_execution_uncertain','integration_result_unknown','integration_operation_pending'].includes(error?.code);
const scopeKeys=['organization_id','agent_id','profile_id'];

// Opt-in UI. No authorization or execution happens while mounting or polling.
export function createIntegrationRuntime({api,url,organizationId,agentId,profileId,readOnly=false,onChange=()=>{},onSessionExpired=()=>{}}){
 let disposed=false,loading=false,working=false,dialog=null,states=new Map(),epoch=0;
 const scope=[organizationId,agentId,profileId];
 function checked(value){if(!value||scopeKeys.some((key,index)=>value[key]!==scope[index])||value.runtime_available!==true)throw new Error('scope');return value}
 function state(row){const current=states.get(row.id);return current?.revision===row.revision?current:{id:row.id,revision:row.revision,state:'configured',tools:[]}}
 function verifiedTools(row){
  const current=state(row);
  return current.state==='verified'&&Array.isArray(current.tools)?current.tools.map(tool=>tool?.name).filter(name=>typeof name==='string'&&name):null;
 }
 async function refresh(){
  if(disposed||loading||working)return;
  const ticket=++epoch;loading=true;
  try{const value=checked(await api(url('/runtime')));if(disposed||ticket!==epoch)return;if(!Array.isArray(value.connections))throw new Error('connections');states=new Map(value.connections.filter(row=>row&&typeof row.id==='string').map(row=>[row.id,row]));onChange()}
  catch(error){if(!disposed&&error?.status===401){close();onSessionExpired()}}
  finally{if(!disposed&&ticket===epoch)loading=false}
 }
 function controls(row){
  const current=state(row),verified=current.state==='verified';
  return `<div class="integration-runtime-status"><span class="tenant-integration-state" data-runtime-state="${esc(current.state)}">${esc(labels[current.state]||'Estado não confirmado')}</span>${verified?`<small>${Number(current.tool_count??current.tools?.length??0)} ferramenta(s)</small>`:''}</div>${readOnly?'':`<div class="tenant-integration-actions integration-runtime-actions">${row.auth_type==='oauth2'?`<button type="button" class="btn btn-secondary" data-runtime-authorize="${esc(row.id)}">${['authorized','verified'].includes(current.state)?'Autorizar novamente':'Autorizar conta'}</button>`:''}<button type="button" class="btn btn-secondary" data-runtime-verify="${esc(row.id)}">Verificar conexão</button>${verified?`<button type="button" class="btn btn-primary" data-runtime-tools="${esc(row.id)}">Executar ferramenta</button>`:''}${current.state!=='configured'&&current.state!=='disconnected'?`<button type="button" class="integration-config-remove" data-runtime-disconnect="${esc(row.id)}">Desconectar nesta plataforma</button>`:''}</div>`}`;
 }
 function close(){
  if(!dialog)return;const previous=dialog;dialog=null;
  previous.node.querySelectorAll('textarea,input').forEach(input=>{input.value=''});
  previous.channel?.close();previous.controller.abort();previous.node.remove();
  if(previous.previous?.isConnected)previous.previous.focus();
 }
 function modal(title,body){
  close();const node=document.createElement('div');node.className='tenant-modal-backdrop';
  node.innerHTML=`<section class="tenant-modal integration-runtime-modal" role="dialog" aria-modal="true" aria-labelledby="integration-runtime-title"><header><h3 id="integration-runtime-title">${esc(title)}</h3><button type="button" data-runtime-close aria-label="Fechar operação">×</button></header>${body}<p role="status" data-runtime-feedback></p></section>`;
  const previous=document.activeElement;document.body.append(node);dialog={node,previous,controller:new AbortController()};
  node.querySelector('[data-runtime-close]').addEventListener('click',close);
  node.addEventListener('click',event=>{if(event.target===node)close()});
  node.addEventListener('keydown',event=>{
   if(event.key==='Escape'){event.preventDefault();close();return}
   if(event.key!=='Tab')return;
   const inputs=[...node.querySelectorAll('button:not(:disabled),input:not(:disabled),select:not(:disabled),textarea:not(:disabled),a[href]')];
   if(event.shiftKey&&document.activeElement===inputs[0]){event.preventDefault();inputs.at(-1)?.focus()}
   else if(!event.shiftKey&&document.activeElement===inputs.at(-1)){event.preventDefault();inputs[0]?.focus()}
  });node.querySelector('button')?.focus();return dialog;
 }
 function setWorking(current,value){working=value;if(dialog===current)current.node.querySelectorAll('button,input,textarea,select').forEach(input=>{input.disabled=value})}
 async function operation(row,action,extra={},key=crypto.randomUUID(),signal){
  const value=checked(await api(url('/configurations/'+encodeURIComponent(row.id)+'/'+action),{method:'POST',body:{expected_revision:row.revision,idempotency_key:key,...extra},signal}));
  if(value.connection?.id!==row.id||value.connection?.revision!==row.revision)throw new Error('connection scope');
  if(!disposed){states.set(row.id,value.connection);onChange()}return value;
 }
 function showError(current,error){if(disposed||dialog!==current)return;current.node.querySelector('[data-runtime-feedback]').textContent=errorText(error);if(error?.status===401){close();onSessionExpired()}}
 async function verify(row){
  if(readOnly||disposed||working)return;
  const current=modal('Verificar '+row.name,'<p>A verificação consulta a conexão e o catálogo de ferramentas, sem executar uma ação de negócio.</p><p data-runtime-proof>Verificando…</p>');setWorking(current,true);
  try{
   if(row.auth_type!=='oauth2'&&!['authorized','verified'].includes(state(row).state))await operation(row,'authorize',{},undefined,current.controller.signal);
   const value=await operation(row,'verify',{},undefined,current.controller.signal);
   if(!disposed&&dialog===current)current.node.querySelector('[data-runtime-proof]').textContent=`Conexão verificada. ${value.connection.tools?.length||0} ferramenta(s) disponível(is).`;
  }catch(error){showError(current,error)}finally{setWorking(current,false)}
 }
 async function authorize(row){
  if(readOnly||disposed||working)return;
  const current=modal('Autorizar '+row.name,'<p>Abrir a autorização não libera execução automática de ferramentas.</p><div data-authorization-body>Preparando autorização…</div>');setWorking(current,true);
  try{
   const value=await operation(row,'authorize',{},undefined,current.controller.signal);if(disposed||dialog!==current)return;
   const auth=value.authorization,link=new URL(auth?.url),base=new URL(row.settings.authorization_url);
   if(link.protocol!=='https:'||link.origin!==base.origin||link.pathname!==base.pathname||link.username||link.password||link.hash||link.searchParams.has('client_secret'))throw new Error('authorization URL');
   const expected=link.searchParams.get('state');if(!expected||!auth.attempt_id)throw new Error('state');
   const body=current.node.querySelector('[data-authorization-body]');
   body.innerHTML=`<a class="btn btn-primary" href="${esc(link.href)}" target="_blank" rel="noopener noreferrer" data-open-authorization>Abrir autorização no serviço</a><p>Depois de autorizar, volte a esta tela. Se o retorno não for recebido automaticamente, copie a URL de retorno e cole abaixo.</p><form data-complete-authorization><label>URL de retorno da autorização<textarea data-return-url rows="3" maxlength="8192" required autocomplete="off" spellcheck="false"></textarea></label><button class="btn btn-secondary" type="submit">Concluir autorização</button></form>`;
   let completionKey=null,completionSignature=null;
   async function complete(code,stateValue){
    if(working||disposed||dialog!==current)return;
    if(stateValue!==expected||typeof code!=='string'||!code||code.length>2048){current.node.querySelector('[data-runtime-feedback]').textContent='O retorno não corresponde a esta autorização.';return}
    const signature=stateValue+'\n'+code;if(signature!==completionSignature){completionKey=crypto.randomUUID();completionSignature=signature}
    setWorking(current,true);
    try{await operation(row,'complete-authorization',{attempt_id:auth.attempt_id,state:stateValue,code},completionKey,current.controller.signal);if(dialog===current){body.innerHTML='<p>Conta autorizada. Use Verificar conexão para conferir as ferramentas.</p>';current.channel?.close();current.channel=null}}
    catch(error){showError(current,error)}finally{setWorking(current,false)}
   }
   body.querySelector('form').addEventListener('submit',event=>{
    event.preventDefault();
    try{const returned=new URL(body.querySelector('[data-return-url]').value),redirect=new URL(row.settings.redirect_uri);
     if(returned.origin!==redirect.origin||returned.pathname!==redirect.pathname||returned.hash||returned.searchParams.getAll('state').length!==1||returned.searchParams.getAll('code').length!==1)throw new Error('return');
     void complete(returned.searchParams.get('code'),returned.searchParams.get('state'));
    }catch{current.node.querySelector('[data-runtime-feedback]').textContent='Cole a URL de retorno registrada nesta configuração.'}
   });
   if(typeof BroadcastChannel!=='undefined'){
    current.channel=new BroadcastChannel('doers-integration-oauth-'+expected);
    current.channel.onmessage=event=>{if(event.data?.type==='doers:integration-oauth'&&event.data.state===expected&&event.data.redirect_uri===row.settings.redirect_uri)void complete(event.data.code,event.data.state)};
   }
  }catch(error){showError(current,error)}finally{setWorking(current,false)}
 }
 function example(schema){
  if(schema?.enum?.length)return schema.enum[0];
  if(schema?.type==='object')return Object.fromEntries((schema.required||[]).map(key=>[key,example(schema.properties?.[key])]));
  if(schema?.type==='array')return [];
  if(schema?.type==='integer'||schema?.type==='number')return schema.minimum||0;
  if(schema?.type==='boolean')return false;
  return schema?.type==='null'?null:'texto de teste';
 }
 async function tools(row){
  if(disposed||readOnly||working)return;
  const current=modal('Executar ferramenta · '+row.name,'<p>Consultando o catálogo verificado…</p>');setWorking(current,true);
  try{
   const value=checked(await api(url('/configurations/'+encodeURIComponent(row.id)+'/runtime'),{signal:current.controller.signal}));if(disposed||dialog!==current)return;
   const connection=value.connection;
   if(connection?.id!==row.id||connection.revision!==row.revision||connection.state!=='verified'||!Array.isArray(connection.tools)||!connection.tools.length)throw {code:'integration_verification_required'};
   const section=current.node.querySelector('section'),header=section.querySelector('header'),feedback=section.querySelector('[data-runtime-feedback]');
   section.replaceChildren(header);
   const form=document.createElement('form');form.innerHTML=`<label>Ferramenta<select data-tool-choice>${connection.tools.map((tool,index)=>`<option value="${index}">${esc(tool.name)}</option>`).join('')}</select></label><p data-tool-description></p><details><summary>Campos aceitos</summary><pre data-tool-schema></pre></details><label>Dados da ação (JSON)<textarea data-tool-arguments rows="7" maxlength="4096" spellcheck="false" required></textarea></label><label class="integration-execution-approval"><input type="checkbox" data-approve-execution required> Aprovo a execução desta ferramenta com os dados acima.</label><button class="btn btn-primary" type="submit" disabled data-run-tool>Executar ferramenta</button><pre data-tool-result hidden></pre>`;
   section.append(form,feedback);
   const choice=form.querySelector('[data-tool-choice]'),args=form.querySelector('[data-tool-arguments]'),approval=form.querySelector('[data-approve-execution]'),run=form.querySelector('[data-run-tool]');
   let key=null,signature=null,blocked=false;
   function paint(){const tool=connection.tools[Number(choice.value)];form.querySelector('[data-tool-description]').textContent=tool.description||'';form.querySelector('[data-tool-schema]').textContent=JSON.stringify(tool.input_schema,null,2);args.value=JSON.stringify(tool.name==='request'?{method:'GET',path:''}:example(tool.input_schema),null,2);approval.checked=false;run.disabled=true;key=null}
   choice.addEventListener('change',paint);args.addEventListener('input',()=>{approval.checked=false;run.disabled=true});approval.addEventListener('change',()=>{run.disabled=!approval.checked||blocked});paint();
   form.addEventListener('submit',async event=>{
    event.preventDefault();if(working||blocked||!approval.checked||dialog!==current)return;
    let argumentsValue;try{argumentsValue=JSON.parse(args.value);if(!argumentsValue||typeof argumentsValue!=='object'||Array.isArray(argumentsValue))throw new Error('arguments')}catch{feedback.textContent='Informe um objeto JSON válido.';return}
    const tool=connection.tools[Number(choice.value)],candidate=JSON.stringify([tool.name,argumentsValue]);if(signature!==candidate){signature=candidate;key=crypto.randomUUID()}
    setWorking(current,true);feedback.textContent='Executando a ação confirmada…';
    try{const result=await operation(row,'execute',{tool_name:tool.name,arguments:argumentsValue,approved:true},key,current.controller.signal);if(dialog!==current)return;const output=form.querySelector('[data-tool-result]');output.hidden=false;output.textContent=JSON.stringify(result.execution?.result??{},null,2);feedback.textContent='Execução concluída.'}
    catch(error){blocked=uncertain(error);showError(current,error)}finally{setWorking(current,false);run.disabled=blocked||!approval.checked}
   });
  }catch(error){showError(current,error)}finally{setWorking(current,false);current.node.querySelector('[data-run-tool]')?.setAttribute('disabled','')}
 }
 function disconnect(row){
  if(disposed||readOnly||working)return;
  const current=modal('Desconectar '+row.name,'<p>Remover a autorização e as ferramentas nesta plataforma? A revogação no provedor deve ser conferida no serviço de origem.</p><button class="btn btn-primary" type="button" data-confirm-disconnect>Confirmar desconexão local</button>');
  current.node.querySelector('[data-confirm-disconnect]').addEventListener('click',async()=>{
   if(working)return;setWorking(current,true);
   try{await operation(row,'disconnect',{},undefined,current.controller.signal);if(dialog===current){current.node.querySelector('[data-runtime-feedback]').textContent='Desconectada nesta plataforma.';current.node.querySelector('[data-confirm-disconnect]').hidden=true}}
   catch(error){showError(current,error)}finally{setWorking(current,false)}
  });
 }
 function bind(root,lookup){
  for(const [selector,handler] of [['authorize',authorize],['verify',verify],['tools',tools],['disconnect',disconnect]])root.querySelectorAll(`[data-runtime-${selector}]`).forEach(button=>button.addEventListener('click',()=>{const row=lookup(button.getAttribute('data-runtime-'+selector));if(row)void handler(row)}));
 }
 return {controls,bind,refresh,verifiedTools,setReadOnly(value){readOnly=readOnly||value===true;if(readOnly)close()},busy:()=>working,destroy(){disposed=true;epoch++;close();states.clear()}};
}
