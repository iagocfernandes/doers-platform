import {escapeHTML as esc} from './ui.js';

// Provider credentials stay in the form only until submission; the server owns them thereafter.
export function mountProvider(root,{api,url,readOnly=false,actorId,organizationId,parentId,profileId='default',onSessionExpired=()=>{}}){
 let disposed=false,epoch=0,timer=null,snapshot=null,dialog=null,busy=false,notice='',returnFocus=null,dialogSignature='',countdownTimer=null;
 let modelCatalog=null,modelNotice='',modelLoading=false;
 const storageKey='doers:model:'+JSON.stringify([actorId,organizationId,parentId,profileId]);
 const storage=()=>root.ownerDocument.defaultView.sessionStorage;
 const revisionOK=value=>typeof value==='string'&&/^[a-f0-9]{64}$/.test(value);
 const uncertain='Não foi possível confirmar a alteração. Recarregue para consultar o recibo. Não repita o envio.';
 function confirm(saved,body){
  if(saved.status!=='saved'||saved.idempotency_key!==body.idempotency_key||saved.previous_revision!==body.revision||
     !revisionOK(saved.revision)||saved.revision===body.revision||saved.model!==body.model||saved.provider!==body.provider)
   throw new Error(uncertain);
  storage().removeItem(storageKey);
  modelNotice='Modelo padrão salvo. A execução em uma nova conversa ainda não foi verificada.';
 }
 const active=()=>!disposed&&root.isConnected;
 const clear=()=>{const field=root.querySelector('[name="api_key"]');if(field)field.value=''};
 const stop=()=>{clearTimeout(timer);timer=null};
 const labels={disconnected:'Não conectado',authenticated:'Conta autenticada',credential_validated:'Credencial validada',configured:'Configurado · nova sessão',needs_reauthentication:'Conecte novamente',inherited_pending:'Configuração do espaço · não verificada'};
 const methods={subscription:'Assinatura ChatGPT',api_key:'Chave de API'};
 const providers={'openai-codex':'ChatGPT',openai:'OpenAI',openrouter:'OpenRouter'};
 const statusText={pending:'Preparando conexão…',awaiting_user:'Aguardando autorização no ChatGPT.',validating:'Validando conexão…',succeeded:'Conexão concluída.',failed:'Não foi possível concluir a conexão.',cancelled:'Conexão cancelada.',expired:'Código expirado. Inicie uma nova conexão.'};
 const pending=a=>['pending','awaiting_user','validating'].includes(a?.status);
 const official=value=>{try{const u=new URL(value);return u.protocol==='https:'&&['auth.openai.com','chatgpt.com'].includes(u.hostname)&&!u.username&&!u.password?u.href:''}catch{return ''}};
 const safeError=e=>e?.status===401?'Sua sessão expirou. Entre novamente.':e?.status===403?'Seu acesso não permite esta ação.':e?.status===409?'Esta conexão mudou. Atualize e tente novamente.':'Não foi possível concluir a ação. Tente novamente.';
 const request=async(resource='',options={})=>{
  if(actorId)options={...options,expectedActor:actorId,isCurrent:active};
  const result=await api(url(resource),['/models','/model'].includes(resource)?{...options,signal:AbortSignal.timeout(45000)}:options);
  if(!result||(organizationId!==undefined&&result.organization_id!==organizationId)||
     (parentId!==undefined&&result.agent_id!==parentId)||
     (result.profile_id!==profileId&&!(profileId==='default'&&result.profile_id===undefined)))
   throw new Error('O serviço não confirmou o provedor deste agente.');
  return result;
 };
 async function refresh(){
  const ticket=++epoch;
  try{const result=await request();if(!active()||ticket!==epoch)return;snapshot=result;notice='';modelCatalog=null;draw();void refreshModels()}
  catch(e){if(!active()||ticket!==epoch)return;if(e.status===401){onSessionExpired();return}snapshot=null;notice=e.status===403?safeError(e):'Não foi possível consultar o provedor.';draw()}
 }
 function accessLost(){
  ++epoch;++attemptVersion;stop();clear();snapshot=null;modelCatalog=null;modelLoading=false;busy=false;
  notice='Seu acesso não permite continuar esta conexão. Atualize o provedor para verificar suas permissões.';
  dialog='denied';draw();returnFocus=root.querySelector('[data-refresh]');
 }
 let attemptVersion=0,cancellingAttempt=null;
 function schedule(){stop();if(!pending(snapshot?.attempt)||!dialog)return;timer=setTimeout(()=>updateAttempt(false),2000)}
 function cancel(){return updateAttempt(true)}
 async function updateAttempt(cancelling){
  const attempt=snapshot?.attempt;
  if(!active()||!dialog||!pending(attempt)||!attempt.id||cancellingAttempt===attempt)return;
  if(cancelling)cancellingAttempt=attempt;
  stop();const version=++attemptVersion;
  const ticket=epoch;
  const current=()=>active()&&ticket===epoch&&dialog&&snapshot?.attempt===attempt;
  const path='/attempts/'+encodeURIComponent(attempt.id);
  try{
   const result=await (cancelling?request(path+'/cancel',{method:'POST',body:{}}):request(path));
   if(!current())return;
   if(result.attempt&&result.attempt.id!==attempt.id)throw new Error('Tentativa divergente');
   // Cancellation supersedes pending polls, not a confirmed end of this attempt.
   if(version!==attemptVersion&&!['failed','cancelled','expired','succeeded'].includes(result.attempt?.status))return;
   snapshot=result;notice='';
   if(pending(result.attempt)){drawDialog();schedule();return}
   draw();
   if(result.attempt?.status==='succeeded')void refreshModels();
  }catch(e){
   if(!current())return;
   // A denial for this attempt still wins while cancellation is in flight.
   if(e.status===403){accessLost();return}
   if(e.status===401){onSessionExpired();return}
   if(version!==attemptVersion)return;
   notice=cancelling?safeError(e):'Não foi possível atualizar o estado. Tente novamente.';drawDialog();
  }finally{
   if(cancelling&&cancellingAttempt===attempt)cancellingAttempt=null;
  }
 }
 function draw(){if(!active())return;dialogSignature='';clearTimeout(countdownTimer);countdownTimer=null;const c=snapshot?.connection||{},caps=snapshot?.capabilities||{},enabled=snapshot?.enabled===true;
 root.innerHTML=`<section class="card live-panel provider-panel"><div class="live-connection-title"><h3>Provedor do agente</h3><span class="badge badge-gray">${esc(labels[c.status]||'Não verificado')}</span></div><dl>${c.credential_scope?row('Credencial',({own:'Própria deste agente',inherited:'Configuração do espaço · não verificada',not_configured:'Nenhuma credencial própria'})[c.credential_scope]||'Não verificada'):''}${row('Método ativo',methods[c.method]||'Nenhum')}${row('Provedor',providers[c.provider]||'Não informado')}${row('Modelo padrão',c.model||'Não informado')}</dl>${modelForm(c,enabled)}<p>${c.status==='credential_validated'||c.status==='authenticated'?'A autenticação foi validada; uma resposta gerada ainda não foi comprovada.':'A configuração e a autenticação precisam ser confirmadas pelo serviço.'}</p>${c.requires_new_session?'<p>Uma nova sessão do agente é necessária para usar esta conexão.</p>':''}${notice?`<p role="status">${esc(notice)}</p>`:''}${!snapshot&&!notice?'<p role="status">Consultando provedor…</p>':''}${!enabled&&snapshot?'<p>Conexão de provedor indisponível neste ambiente.</p>':''}${readOnly?'<p>Seu acesso permite apenas consultar esta conexão.</p>':''}${enabled&&!readOnly?`${pending(snapshot?.attempt)?'<p>Há uma conexão em andamento.</p><button type="button" class="btn btn-secondary" data-resume>Retomar conexão</button>':''}<div class="provider-actions"><button type="button" class="btn btn-primary" data-sub ${caps.subscription&&!busy?'':'disabled'}>Conectar ChatGPT</button><button type="button" class="btn btn-secondary" data-key ${caps.api_key&&!busy?'':'disabled'}>Usar chave de API</button></div><p>Escolha uma opção. O uso de chave de API pode gerar cobranças separadas.</p>`:''}</section><div data-dialog></div>`;
 if(!snapshot&&notice){
  const button=document.createElement('button');button.type='button';button.className='btn btn-secondary';
  button.dataset.refresh='';button.textContent='Atualizar provedor';
  button.addEventListener('click',()=>{button.disabled=true;void refresh()});root.querySelector('.provider-panel').append(button);
 }
 root.querySelector('[data-model-form]')?.addEventListener('submit',saveModel);
 root.querySelector('[data-model-select]')?.addEventListener('change',event=>{root.querySelector('[data-model-save]').disabled=busy||event.target.value===snapshot?.connection?.model;});
 root.querySelector('[data-resume]')?.addEventListener('click',()=>{openDialog(snapshot?.attempt?.method==='api_key'?'api-progress':'subscription');schedule()});root.querySelector('[data-sub]')?.addEventListener('click',()=>startSubscription());root.querySelector('[data-key]')?.addEventListener('click',()=>openDialog('key'));
 if(dialog)drawDialog();
 }
 async function refreshModels(recover=true){
  if(!snapshot?.enabled||!snapshot?.connection?.provider)return;
  const ticket=epoch;modelLoading=true;modelCatalog=null;draw();
  try{
   if(!readOnly&&recover){
    const body=JSON.parse(storage().getItem(storageKey));
    if(body){
     if(!/^[a-f0-9-]{36}$/.test(body.idempotency_key))throw new Error(uncertain);
     const saved=await request('/model-changes/'+body.idempotency_key);
     if(!active()||ticket!==epoch)return;
     confirm(saved,body);
    }
   }
   const result=await request('/models');if(!active()||ticket!==epoch)return;
   if(!revisionOK(result.revision)||!result.connection?.provider||result.profile_id!==profileId){
    modelNotice='Atualize o serviço para alterar o modelo com segurança.';return;
   }
   snapshot={...snapshot,connection:result.connection};modelCatalog=result;
  }catch(e){if(!active()||ticket!==epoch)return;if(e.status===401){onSessionExpired();return}modelFailure(e);}
  finally{if(active()&&ticket===epoch){modelLoading=false;draw();}}
 }
 function modelFailure(e){
  modelCatalog=null;
  // Keep the pending key only when the server outcome may be unknown or the session must be renewed.
  const unknown=!e.status||e.status===401||e.status===408||e.status>=500||e.code==='model_pending';
  if(!unknown)storage().removeItem(storageKey);
  modelNotice=e.code==='model_conflict'?'O padrão mudou. Alteração suspensa. Recarregue e confira antes de continuar.':
   unknown?uncertain:e.code?.startsWith('model_')?e.message:safeError(e);
 }
 function modelForm(connection,enabled){
  if(!enabled||!connection.provider)return '';
  if(readOnly)return '<p>O modelo padrão é usado em novas conversas. O modelo de cada conversa pode ser escolhido no chat.</p>';
  if(modelLoading)return '<p role="status">Carregando modelos disponíveis…</p>';
  const models=Array.isArray(modelCatalog?.models)?modelCatalog.models.filter(model=>typeof model.id==='string'):[];
  if(!models.length||modelCatalog?.capabilities?.models!==true)return `<p role="status">${esc(modelNotice||'A lista de modelos deste provedor está indisponível.')}</p>`;
  const options=models.some(model=>model.id===connection.model)?models:[{id:connection.model,name:connection.model},...models].filter(model=>model.id);
  return `<form class="provider-model-form" data-model-form><label for="agent-default-model">Modelo padrão deste agente</label><select id="agent-default-model" data-model-select ${busy||pending(snapshot?.attempt)?'disabled':''}>${options.map(model=>`<option value="${esc(model.id)}" ${model.id===connection.model?'selected':''}>${esc(model.name||model.id)}</option>`).join('')}</select><p>Usado em novas conversas. Você pode escolher outro modelo dentro de cada chat.</p><button class="btn btn-secondary" type="submit" data-model-save disabled>${busy?'Salvando…':'Salvar modelo padrão'}</button>${modelNotice?`<p role="status">${esc(modelNotice)}</p>`:''}</form>`;
 }
 async function saveModel(event){
  event.preventDefault();if(busy||readOnly||pending(snapshot?.attempt))return;
  const model=event.currentTarget.querySelector('[data-model-select]').value;
  if(!modelCatalog?.models?.some(item=>item.id===model)||model===snapshot?.connection?.model)return;
  if(!revisionOK(modelCatalog.revision)||modelCatalog.capabilities?.models!==true)return;
  busy=true;modelNotice='';draw();const ticket=++epoch;
  try{
   const body={model,revision:modelCatalog.revision,idempotency_key:crypto.randomUUID()};
   const pendingBody={...body,provider:modelCatalog.connection.provider};
   if(storage().getItem(storageKey))throw new Error(uncertain);
   storage().setItem(storageKey,JSON.stringify(pendingBody));
   const saved=await request('/model',{method:'POST',body});if(!active()||ticket!==epoch)return;
   confirm(saved,pendingBody);
   const notice=modelNotice;await refreshModels(false);
   if(active()&&!modelCatalog)modelNotice=notice+' Não foi possível atualizar a lista agora.';
  }catch(e){if(!active()||ticket!==epoch)return;if(e.status===401){onSessionExpired();return}modelFailure(e);}
  finally{if(active()&&ticket===epoch){busy=false;draw();}}
 }
 function row(label,value){return `<div class="live-detail"><dt>${esc(label)}</dt><dd>${esc(value)}</dd></div>`}
 function openDialog(kind){returnFocus=document.activeElement;dialog=kind;notice='';drawDialog();const el=root.querySelector('dialog');if(el&&!el.open)el.showModal();}
 function closeDialog(){clear();stop();clearTimeout(countdownTimer);countdownTimer=null;dialogSignature='';dialog=null;const el=root.querySelector('dialog');if(el?.open)el.close();root.querySelector('[data-dialog]')?.replaceChildren();returnFocus?.focus?.();}
 function drawDialog(){if(!active()||!dialog)return;const slot=root.querySelector('[data-dialog]');if(!slot)return;const a=snapshot?.attempt,challenge=a?.challenge,link=official(challenge?.verification_uri);const signature=JSON.stringify([dialog,a?.id,a?.status,a?.method,a?.expires_at,challenge?.verification_uri,challenge?.user_code,notice,busy]);if(signature===dialogSignature&&slot.querySelector('dialog'))return;dialogSignature=signature;clearTimeout(countdownTimer);countdownTimer=null;const wasOpen=slot.querySelector('dialog')?.open;clear();let body='';
 if(dialog==='key')body=`<h3 id="provider-dialog-title">Usar chave de API</h3><p>Informe a chave do provedor escolhido. O uso da API pode gerar cobranças separadas da assinatura.</p><form data-key-form autocomplete="off"><label>Provedor<select name="provider" required><option value="openai">OpenAI</option><option value="openrouter">OpenRouter</option></select></label><label>Modelo<input name="model" required maxlength="160" pattern="[A-Za-z0-9][A-Za-z0-9._:/@+\-]{0,159}" autocomplete="off" placeholder="Informe o modelo"></label><label>Chave de API<input name="api_key" type="password" required autocomplete="off" spellcheck="false"></label><p>Não informe sua senha do ChatGPT.</p><div class="provider-actions"><button class="btn btn-primary" type="submit" ${busy?'disabled':''}>${busy?'Validando…':'Conectar chave'}</button><button class="btn btn-secondary" type="button" data-close>Cancelar</button></div></form>`;
 else body=`<h3 id="provider-dialog-title">${dialog==='api-progress'?'Conectar chave de API':'Conectar ChatGPT'}</h3><p role="status">${esc(statusText[a?.status]||'Preparando conexão…')}</p>${dialog==='subscription'&&link&&challenge?.user_code&&pending(a)?`<p>Abra o site oficial e informe este código:</p><p class="provider-code">${esc(challenge.user_code)}</p><a class="btn btn-primary" href="${esc(link)}" target="_blank" rel="noopener noreferrer">Abrir site oficial</a>`:''}${a?.expires_at&&pending(a)?`<p data-countdown></p>`:''}${pending(a)&&dialog==='subscription'?'<p>Aguardando confirmação. Não informe sua senha neste painel.</p>':''}<div class="provider-actions">${pending(a)?'<button class="btn btn-secondary" data-cancel>Cancelar conexão</button>':`<button class="btn btn-secondary" data-close>Fechar</button>${['failed','expired','cancelled'].includes(a?.status)?'<button class="btn btn-primary" data-retry>Conectar novamente</button>':''}`}</div>`;
 if(dialog==='denied')body='<h3 id="provider-dialog-title">Acesso à conexão interrompido</h3><button class="btn btn-secondary" data-close>Fechar</button>';
 slot.innerHTML=`<dialog class="provider-dialog" aria-labelledby="provider-dialog-title"><div>${body}${notice?`<p role="alert">${esc(notice)}</p>`:''}</div></dialog>`;const el=slot.querySelector('dialog');el.addEventListener('cancel',e=>{e.preventDefault();if(pending(snapshot?.attempt))cancel();else closeDialog()});slot.querySelector('[data-close]')?.addEventListener('click',closeDialog);slot.querySelector('[data-cancel]')?.addEventListener('click',cancel);slot.querySelector('[data-retry]')?.addEventListener('click',()=>{if(dialog==='api-progress')openDialog('key');else startSubscription()});slot.querySelector('[data-key-form]')?.addEventListener('submit',submitKey);if(wasOpen||dialog)el.showModal();updateCountdown();
 }
 function updateCountdown(){const el=root.querySelector('[data-countdown]'),expires=Date.parse(snapshot?.attempt?.expires_at);if(!el||!Number.isFinite(expires))return;const seconds=Math.max(0,Math.ceil((expires-Date.now())/1000));el.textContent=`Código expira em ${Math.floor(seconds/60)}:${String(seconds%60).padStart(2,'0')}.`;if(seconds>0)countdownTimer=setTimeout(()=>{countdownTimer=null;if(active()&&el.isConnected)updateCountdown()},1000)}
 async function startSubscription(){
  if(busy||!snapshot?.enabled)return;
  stop();snapshot={...snapshot,attempt:null};openDialog('subscription');busy=true;
  try{
   const result=await request('/subscription',{method:'POST',body:{idempotency_key:crypto.randomUUID()}});
   if(!active()||dialog!=='subscription')return;
   snapshot=result;busy=false;draw();schedule();
  }catch(e){
   if(!active()||dialog!=='subscription')return;
   if(e.status===401){onSessionExpired();return}
   if(e.status===403){accessLost();return}
   notice=safeError(e);snapshot={...snapshot,attempt:{status:'failed'}};busy=false;draw();
  }finally{busy=false}
 }
 async function submitKey(event){event.preventDefault();if(busy)return;const form=event.currentTarget,field=form.elements.api_key,body={provider:form.elements.provider.value,model:form.elements.model.value.trim(),api_key:field.value,idempotency_key:crypto.randomUUID()};field.value='';busy=true;for(const element of form.elements)element.disabled=true;try{const result=await request('/api-key',{method:'POST',body});body.api_key='';if(!active()||dialog!=='key')return;snapshot=result;dialog='api-progress';notice='';busy=false;draw();schedule()}catch(e){body.api_key='';if(!active())return;if(e.status===401){onSessionExpired();return}notice=safeError(e);drawDialog()}finally{body.api_key='';busy=false}}
 draw();refresh();return {destroy(){disposed=true;epoch++;stop();clearTimeout(countdownTimer);countdownTimer=null;clear();const el=root.querySelector('dialog');if(el?.open)el.close();root.replaceChildren()}};
}
