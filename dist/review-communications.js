import {escapeHTML as esc,icon} from './ui.js';

const array=value=>Array.isArray(value)?value:[];
const uuid=()=>globalThis.crypto.randomUUID();
const text=(value,fallback='')=>typeof value==='string'?value:fallback;
const date=value=>{const parsed=new Date(value);return value&&!Number.isNaN(parsed.valueOf())?parsed:null;};
const when=value=>date(value)?.toLocaleString('pt-BR',{day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'})||'';
const bytes=value=>{const size=Number(value);if(!Number.isFinite(size)||size<1)return '';if(size<1024)return `${size} B`;if(size<1048576)return `${Math.round(size/1024)} KB`;return `${(size/1048576).toFixed(1).replace('.',',')} MB`;};
const mime=attachment=>text(attachment?.content_type||attachment?.mime_type);
const image=attachment=>mime(attachment).startsWith('image/');
const reviewerName=review=>review?.reviewer?.name||review?.reviewer_name||'Você';
const submitterName=review=>review?.submitter?.name||review?.submitter?.profile_name||'Agente';
const statusLabel=status=>({pending:'Aguardando você',changes_requested:'Ajustes solicitados',approved:'Aprovada'}[status]||'Em revisão');
const eventKind=event=>event?.kind||event?.type;
const eventLabel=event=>({submitted:'Enviou para revisão',revision_submitted:'Enviou uma nova versão',approved:'Aprovou a versão',changes_requested:'Pediu ajustes',pinned:'Fixou a revisão',unpinned:'Removeu dos fixados'}[eventKind(event)]||event?.label||'Atualizou a revisão');
const versionNumber=version=>Number(version?.version)||1;
const capability=(review,key)=>review?.capabilities?.[key]===true;
const failure=error=>String(error?.message||error||'Não foi possível atualizar a revisão.');
const QUEUES=new Set(['attention','submitted','saved','resolved','all']);

function attachmentURL(option,review,attachment){
 if(typeof option!=='function')return text(attachment?.content_url||attachment?.url);
 try{return text(option(review.id,attachment));}catch{return '';}
}

function attachmentMarkup(review,attachment,urlFor){
 const url=attachmentURL(urlFor,review,attachment),label=text(attachment?.name||attachment?.filename,'Arquivo da entrega'),meta=[mime(attachment),bytes(attachment?.size)].filter(Boolean).join(' · ');
 if(image(attachment)&&url)return `<button type="button" class="rc-media rc-media-image" data-review-attachment="${esc(attachment.id)}" aria-label="Abrir ${esc(label)}"><img src="${esc(url)}" alt="${esc(label)}" loading="lazy"><span><strong>${esc(label)}</strong>${meta?`<small>${esc(meta)}</small>`:''}</span></button>`;
 return `<button type="button" class="rc-media" data-review-attachment="${esc(attachment.id)}">${icon('document')}<span><strong>${esc(label)}</strong>${meta?`<small>${esc(meta)}</small>`:''}</span>${icon('external')}</button>`;
}

function versionMarkup(review,version,urlFor){
 const attachments=array(version?.attachments);
 return `<section class="rc-version" data-version-id="${esc(version?.id||'')}"><header><div><span>VERSÃO ${versionNumber(version)}</span><h3>${esc(review.task?.title||review.title||'Entrega para revisão')}</h3></div><time>${esc(when(version?.created_at))}</time></header>${version?.text?`<div class="rc-version-copy"><p>${esc(version.text)}</p>${version.text_truncated?'<small>O texto completo permanece no registro da entrega.</small>':''}</div>`:''}${attachments.length?`<div class="rc-media-grid">${attachments.map(item=>attachmentMarkup(review,item,urlFor)).join('')}</div>`:'<p class="rc-empty-copy">Esta versão não contém anexos.</p>'}</section>`;
}

function timelineMarkup(review,members){
 const events=array(review.events).concat(array(review.messages).filter(message=>message.kind!=='review_event').map(message=>({...message,_message:true}))).sort((a,b)=>String(a.created_at||'').localeCompare(String(b.created_at||'')));
 if(!events.length)return '<p class="rc-empty-copy">A decisão e as novas versões aparecerão nesta thread.</p>';
 const person=id=>array(members).find(item=>String(item.id||item.user_id||item.actor_id||item.profile_id)===String(id));
 return events.map(event=>{const member=person(event.actor_id),actor=event.actor?.name||event.actor_name||member?.name||member?.display_name||member?.full_name||'Membro da equipe',kind=eventKind(event);return `<article class="rc-event"><span class="rc-event-dot">${icon(event._message?'chat':kind==='approved'?'check':kind==='changes_requested'?'chat':'document')}</span><div><header><strong>${esc(actor)}</strong><time>${esc(when(event.created_at))}</time></header>${event._message?`<p>${esc(event.text||'')}</p>`:`<b>${esc(eventLabel(event))}${event.version?` · v${esc(event.version)}`:''}</b>${event.feedback?`<p>${esc(event.feedback)}</p>`:''}`}</div></article>`;}).join('');
}

function queueItem(review){
 const latest=review.latest_version||array(review.versions).at(-1)||{},first=array(latest.attachments)[0],preview=text(first?.content_url||first?.url);
 return `<button type="button" class="rc-queue-item" data-review-open="${esc(review.id)}"><span class="rc-queue-icon">${first&&image(first)&&preview?`<img src="${esc(preview)}" alt="">`:first&&image(first)?icon('image'):icon('document')}</span><span><strong>${esc(review.task?.title||review.title||'Entrega para revisão')}</strong><small>${esc(submitterName(review))} · v${versionNumber(latest)}${latest.created_at?' · '+esc(when(latest.created_at)):''}</small></span><em class="status-${esc(review.status||'pending')}">${esc(statusLabel(review.status))}</em></button>`;
}

/**
 * Shared review inbox and decision thread.
 * `onAction` is the authenticated transport supplied by the shell. Supported actions:
 * list {queue,limit,offset}, get {review_id}, decision {review_id,body}, pin {review_id,body}.
 */
export function mountReviewCommunications(host,{onAction,onReply=null,initialQueue='attention',channelLabel='#marketing',members=[],onOpenTask=()=>{},onOpenSourceThread=()=>{},onOpenAttachment=()=>{},attachmentURL:urlFor=null,pollInterval=15000}={}){
 let people=array(members),queue=QUEUES.has(initialQueue)?initialQueue:'attention',reviews=[],selected='',detail=null,loading=true,busy=false,error='',feedback='',disposed=false,timer=null,epoch=0,changesOpen=false,changesDraft='',replyDraft='';
 const current=()=>detail?.id===selected?detail:reviews.find(item=>item.id===selected)||null;
 function schedule(){
  clearTimeout(timer);
  if(disposed||!onAction||pollInterval<1000)return;
  timer=setTimeout(()=>{
   if(document.hidden||changesOpen||replyDraft||host.querySelector('.rc-version-history[open]'))schedule();
   else void load(true);
  },pollInterval);
 }
 function render(){
  if(disposed)return;
  const review=current(),counts={attention:reviews.filter(item=>['pending','changes_requested'].includes(item.status)).length,submitted:queue==='submitted'?reviews.length:0};
  host.innerHTML=`<section class="review-comms" aria-label="Revisões compartilhadas"><aside class="rc-sidebar"><header><strong>Conversas</strong></header><nav aria-label="Revisões"><button type="button" data-review-queue="attention" aria-current="${queue==='attention'?'page':'false'}">${icon('clock')}Precisa de mim${counts.attention?`<span>${counts.attention}</span>`:''}</button><button type="button" data-review-queue="submitted" aria-current="${queue==='submitted'?'page':'false'}">${icon('arrow')}Enviadas por mim${counts.submitted?`<span>${counts.submitted}</span>`:''}</button><button type="button" data-review-queue="all" aria-current="${queue==='all'?'page':'false'}">${icon('chat')}Todas as revisões</button></nav><div class="rc-channel"><small>GRUPO</small><button type="button" class="is-current" data-review-channel>${icon('hash')}${esc(channelLabel.replace(/^#/,'')||'marketing')}</button></div></aside><main class="rc-main"><header class="rc-main-head"><button type="button" class="rc-mobile-back" data-review-nav aria-label="Abrir lista">${icon('menu')}</button><div><h2>${review?esc(review.task?.title||review.title||'Revisão'):queue==='attention'?'Precisa de mim':queue==='submitted'?'Enviadas por mim':'Revisões'}</h2><p>${review?`${esc(channelLabel)} · Thread de decisão`:queue==='attention'?'Entregas que aguardam sua decisão':'Histórico compartilhado de versões e decisões'}</p></div>${review&&capability(review,'pin')?`<button type="button" class="rc-icon-button" data-review-pin aria-label="${review.pinned?'Remover dos fixados':'Fixar revisão'}" title="${review.pinned?'Remover dos fixados':'Fixar revisão'}">${icon('pin')}<span>${review.pinned?'Fixada':'Fixar'}</span></button>`:''}</header><div class="rc-content">${error?`<div class="rc-error" role="alert">${esc(error)}<button type="button" data-review-retry>Atualizar</button></div>`:''}${feedback?`<p class="rc-feedback" role="status">${esc(feedback)}</p>`:''}${review?detailMarkup(review):queueMarkup()}</div></main></section>`;
  host.querySelector('.rc-sidebar nav')?.insertAdjacentHTML('beforeend',`<button type="button" data-review-queue="saved" aria-current="${queue==='saved'?'page':'false'}">${icon('pin')}Salvos</button><button type="button" data-review-queue="resolved" aria-current="${queue==='resolved'?'page':'false'}">${icon('check')}Resolvidos</button>`);
  if(!review){const labels={attention:['Precisa de mim','Entregas que aguardam sua ação'],submitted:['Enviadas por mim','Entregas que você compartilhou'],saved:['Salvos','Revisões fixadas por você'],resolved:['Resolvidos','Entregas com decisão registrada'],all:['Revisões','Histórico compartilhado de versões e decisões']}[queue],heading=host.querySelector('.rc-main-head h2'),description=host.querySelector('.rc-main-head p');if(heading)heading.textContent=labels[0];if(description)description.textContent=labels[1];}
  if(review&&onReply)host.querySelector('.rc-timeline')?.insertAdjacentHTML('afterend',`<form class="rc-thread-reply"><label><span class="rc-sr-only">Responder na thread</span><textarea name="review-reply" rows="2" maxlength="2000" placeholder="Responder na thread…" ${busy?'disabled':''}>${esc(replyDraft)}</textarea></label><button type="submit" aria-label="Enviar resposta" ${busy||!replyDraft.trim()?'disabled':''}>${icon('send')}</button></form>`);
 }
 function queueMarkup(){
  if(loading)return '<div class="rc-loading" role="status">Carregando revisões…</div>';
  if(!reviews.length)return `<div class="rc-empty">${icon('check')}<h3>${queue==='attention'?'Você está em dia':'Nenhuma revisão encontrada'}</h3><p>${queue==='attention'?'Quando uma entrega precisar da sua decisão, ela aparecerá aqui.':'As revisões compartilhadas aparecerão nesta lista.'}</p></div>`;
  return `<section class="rc-queue"><div class="rc-queue-heading"><span>${queue==='attention'?'SUA PRÓXIMA AÇÃO':'REVISÕES'}</span><small>${reviews.length} ${reviews.length===1?'item':'itens'}</small></div>${reviews.map(queueItem).join('')}</section>`;
 }
 function detailMarkup(review){
  const latest=review.latest_version||array(review.versions).at(-1)||{},canApprove=capability(review,'approve'),canRequest=capability(review,'request_changes'),source=review.source_thread||{};
  const previous=array(review.versions).filter(version=>version.id!==latest.id);
  const history=previous.length?`<details class="rc-version-history"><summary>Versões anteriores (${previous.length})</summary>${previous.map(version=>versionMarkup(review,version,urlFor)).join('')}</details>`:'';
  return `<div class="rc-review-layout"><div class="rc-review-main"><div class="rc-review-meta"><span class="rc-status status-${esc(review.status||'pending')}">${esc(statusLabel(review.status))}</span><span>Versão ${versionNumber(latest)}</span><span>Revisão ${esc(review.revision??'—')}</span></div>${versionMarkup(review,latest,urlFor)}${history}${review.task?`<button type="button" class="rc-linked-task" data-review-task>${icon('check')}<span><small>TAREFA VINCULADA</small><strong>${esc(review.task.title||'Abrir tarefa')}</strong></span>${icon('external')}</button>`:''}${source.accessible&&source.id?`<button type="button" class="rc-source-thread" data-review-source>${icon('chat')}Abrir conversa de origem</button>`:''}</div><aside class="rc-decision"><header><h3>Thread da decisão</h3><small>${array(review.events).length} registros</small></header><div class="rc-timeline">${timelineMarkup(review,people)}</div>${canApprove||canRequest?`<div class="rc-decision-actions">${changesOpen?`<form data-review-changes><label for="rc-feedback">O que precisa mudar?</label><textarea id="rc-feedback" name="review-feedback" maxlength="2000" rows="4" required placeholder="Descreva o ajuste para ${esc(submitterName(review))}…">${esc(changesDraft)}</textarea><div><button type="button" data-review-cancel>Cancelar</button><button type="submit" ${busy?'disabled':''}>Enviar ajustes</button></div></form>`:`${canRequest?`<button type="button" data-review-request ${busy?'disabled':''}>Pedir ajustes</button>`:''}${canApprove?`<button type="button" class="is-primary" data-review-approve ${busy?'disabled':''}>${icon('check')}Aprovar v${versionNumber(latest)}</button>`:''}`}</div>`:''}</aside></div>`;
 }
 async function load(quiet=false){
  if(disposed||!onAction||busy)return;const ticket=++epoch;if(!quiet){loading=true;error='';render();}
  try{const result=await onAction('list',{queue,limit:20,offset:0});if(disposed||ticket!==epoch)return;reviews=array(result?.reviews);if(selected&&!reviews.some(item=>item.id===selected)&&detail?.id!==selected){selected='';detail=null;}error='';if(selected)await open(selected,true);}
  catch(err){if(!disposed&&ticket===epoch)error=failure(err);}
  finally{if(!disposed&&ticket===epoch){loading=false;render();schedule();}}
 }
 async function open(reviewId,quiet=false){
  if(disposed||!onAction)return;const ticket=++epoch;selected=reviewId;changesOpen=false;changesDraft='';if(!quiet){loading=true;error='';render();}
  try{const result=await onAction('get',{review_id:reviewId});if(disposed||ticket!==epoch)return;detail=result?.review||null;if(detail){const index=reviews.findIndex(item=>item.id===detail.id);if(index>=0)reviews[index]={...reviews[index],...detail};else reviews.unshift(detail);}error='';}
  catch(err){if(!disposed&&ticket===epoch)error=failure(err);}
  finally{if(!disposed&&ticket===epoch){loading=false;render();schedule();}}
 }
 async function mutate(action,body,message){
  const review=current();if(!review||busy||!onAction)return;busy=true;error='';feedback='';render();
  try{const result=await onAction(action,{review_id:review.id,body:{...body,idempotency_key:uuid()}});detail=result?.review||null;if(!detail)await open(review.id,true);feedback=message;changesOpen=false;changesDraft='';}
  catch(err){error=failure(err);}
  finally{busy=false;render();schedule();}
 }
 async function reply(){const review=current(),value=replyDraft.trim();if(!review||!value||busy||!onReply)return;busy=true;error='';render();try{await onReply(review,value);replyDraft='';await open(review.id,true);feedback='Resposta registrada na thread.';}catch(err){error=failure(err);}finally{busy=false;render();schedule();}}
 const click=event=>{const button=event.target.closest('button');if(!button||button.disabled||!host.contains(button))return;if(button.dataset.reviewQueue){queue=button.dataset.reviewQueue;selected='';detail=null;feedback='';void load();return;}if(button.dataset.reviewOpen){void open(button.dataset.reviewOpen);return;}if(button.hasAttribute('data-review-nav')){selected='';detail=null;feedback='';render();return;}if(button.hasAttribute('data-review-retry')){selected?void open(selected):void load();return;}if(button.hasAttribute('data-review-request')){changesOpen=true;render();host.querySelector('[name=review-feedback]')?.focus();return;}if(button.hasAttribute('data-review-cancel')){changesOpen=false;changesDraft='';render();return;}const review=current();if(!review)return;if(button.hasAttribute('data-review-approve'))void mutate('decision',{decision:'approve',expected_revision:review.revision},'A aprovação foi registrada nesta thread.');if(button.hasAttribute('data-review-pin'))void mutate('pin',{pinned:!review.pinned},review.pinned?'Revisão removida dos fixados.':'Revisão fixada para você.');if(button.hasAttribute('data-review-task'))onOpenTask(review.task?.id,review.task);if(button.hasAttribute('data-review-source'))onOpenSourceThread(review.source_thread?.id,review);if(button.dataset.reviewAttachment){const attachment=array(review.latest_version?.attachments).concat(...array(review.versions).map(item=>array(item.attachments))).find(item=>String(item.id)===button.dataset.reviewAttachment);if(attachment)onOpenAttachment(review.id,attachment,attachmentURL(urlFor,review,attachment));}};
 const input=event=>{if(event.target.name==='review-feedback')changesDraft=event.target.value;if(event.target.name==='review-reply'){replyDraft=event.target.value;const button=event.target.closest('form')?.querySelector('[type=submit]');if(button)button.disabled=busy||!replyDraft.trim();}};
 const submit=event=>{if(event.target.matches('.rc-thread-reply')){event.preventDefault();void reply();return;}if(!event.target.matches('[data-review-changes]'))return;event.preventDefault();const value=changesDraft.trim(),review=current();if(!value){event.target.querySelector('textarea')?.focus();return;}if(review)void mutate('decision',{decision:'request_changes',feedback:value,expected_revision:review.revision},'O pedido de ajuste foi registrado nesta thread.');};
 host.addEventListener('click',click);host.addEventListener('input',input);host.addEventListener('submit',submit);render();void load();
 return {refresh:()=>selected?open(selected,true):load(true),updateMembers(next=[]){people=array(next);render();},showQueue(next='attention'){queue=QUEUES.has(next)?next:'attention';selected='';detail=null;void load();},open:reviewId=>open(reviewId),destroy(){disposed=true;epoch++;clearTimeout(timer);host.removeEventListener('click',click);host.removeEventListener('input',input);host.removeEventListener('submit',submit);host.innerHTML='';}};
}

/**
 * Real submission action for a completed private run. The browser sends identifiers only;
 * the server captures the run output and attachments, preserving the private transcript.
 */
export function mountReviewSubmissionAction(host,{onAction,source,review=null,tasks=[],reviewers=[],onSubmitted=()=>{}}={}){
 let existing=review,open=false,busy=false,error='';
 const options=(rows,label)=>array(rows).map(item=>`<option value="${esc(item.id)}">${esc(item.title||item.name||item.id||label)}</option>`).join('');
 function render(){const revision=existing?.status==='changes_requested'&&capability(existing,'submit_revision');host.innerHTML=`<div class="review-submit-action"><button type="button" data-submit-toggle ${busy?'disabled':''}>${icon('send')}${revision?'Enviar nova versão':'Enviar para revisão'}</button>${open?`<form data-submit-review>${revision?`<p class="review-submit-context">${esc(existing.task?.title||'Tarefa vinculada')} · revisão ${esc(existing.revision)}</p>`:`<label>Tarefa vinculada<select name="review-task" required><option value="">Escolha a tarefa…</option>${options(tasks,'Tarefa')}</select></label><label>Responsável pela revisão<select name="reviewer" required><option value="">Escolha quem revisa…</option>${options(reviewers,'Pessoa')}</select></label>`}${error?`<p role="alert">${esc(error)}</p>`:''}<div><button type="button" data-submit-cancel>Cancelar</button><button type="submit" ${busy?'disabled':''}>${busy?'Enviando…':revision?'Enviar revisão':'Criar revisão'}</button></div><small>O servidor usa a entrega real desta execução. A conversa privada não é compartilhada.</small></form>`:''}</div>`;}
 async function submitForm(form){if(busy||!onAction)return;const context=typeof source==='function'?source():source;if(!context?.conversation_id||!context?.run_id){error='A execução de origem não está disponível.';render();return;}const revision=existing?.status==='changes_requested'&&capability(existing,'submit_revision'),taskId=revision?existing.task?.id:form.elements['review-task']?.value;if(!revision&&!taskId)return;busy=true;error='';render();try{const payload=revision?{review_id:existing.id,body:{run_id:context.run_id,expected_revision:existing.revision,idempotency_key:uuid()}}:{body:{task_id:taskId,conversation_id:context.conversation_id,run_id:context.run_id,reviewer_id:form.elements.reviewer.value,idempotency_key:uuid()}};const result=await onAction(revision?'revision':'create',payload);existing=result?.review||existing;open=false;onSubmitted(existing,result);}catch(err){error=failure(err);}finally{busy=false;render();}}
 const click=event=>{const button=event.target.closest('button');if(!button||button.disabled)return;if(button.hasAttribute('data-submit-toggle')){open=!open;render();return;}if(button.hasAttribute('data-submit-cancel')){open=false;render();}};
 const submit=event=>{if(!event.target.matches('[data-submit-review]'))return;event.preventDefault();void submitForm(event.target);};
 host.addEventListener('click',click);host.addEventListener('submit',submit);render();
 return {update({review:next=existing,tasks:nextTasks=tasks,reviewers:nextReviewers=reviewers}={}){existing=next;tasks=nextTasks;reviewers=nextReviewers;render();},destroy(){host.removeEventListener('click',click);host.removeEventListener('submit',submit);host.innerHTML='';}};
}
