import {mountReviewCommunications,mountReviewSubmissionAction} from './review-communications.js';
import {mountReviewChannel} from './review-channel.js';
import {escapeHTML as esc,icon} from './ui.js';

const enc=value=>encodeURIComponent(String(value));
const query=values=>{const params=new URLSearchParams();for(const [key,value] of Object.entries(values||{}))if(value!==undefined&&value!==null&&value!=='')params.set(key,String(value));const result=params.toString();return result?'?'+result:'';};

/** Convert the authenticated shell request into the UI's semantic review actions. */
export function createReviewRequestAdapter(request,{readOnly=false,onSessionExpired=()=>{},requestFile=null}={}){
 if(typeof request!=='function')return null;
 const files=new Map(),pendingFiles=new Map(),controllers=new Set(),maxFiles=8;
 const remember=(key,url)=>{files.delete(key);files.set(key,url);while(files.size>maxFiles){const [oldKey,oldURL]=files.entries().next().value;files.delete(oldKey);URL.revokeObjectURL?.(oldURL);}};
 const loadPreview=async(review,attachment)=>{const key=review.id+':'+attachment.id;if(files.has(key)){const url=files.get(key);remember(key,url);attachment.content_url=url;return;}if(pendingFiles.has(key)){attachment.content_url=await pendingFiles.get(key);return;}const task=(async()=>{const controller=new AbortController();controllers.add(controller);try{const response=await requestFile(`/${enc(review.id)}/attachments/${enc(attachment.id)}/content`,{signal:controller.signal});const blob=response instanceof Blob?response:typeof response?.blob==='function'?await response.blob():null;if(!blob||typeof URL.createObjectURL!=='function')return '';const url=URL.createObjectURL(blob);remember(key,url);return url;}finally{controllers.delete(controller);pendingFiles.delete(key);}})();pendingFiles.set(key,task);attachment.content_url=await task;};
 const hydrate=async result=>{if(typeof requestFile!=='function'||!result?.review)return result;const review=result.review,attachments=Array.isArray(review.latest_version?.attachments)?review.latest_version.attachments:[],preview=attachments.find(attachment=>String(attachment.content_type||attachment.mime_type||'').startsWith('image/'));if(preview)await loadPreview(review,preview);return result;};
 const adapter=async(action,payload={})=>{
  const reviewId=payload.review_id?'/'+enc(payload.review_id):'';
  let path='',options={};
  if(action==='list')path=query({queue:payload.queue||'attention',conversation_id:payload.conversation_id,limit:payload.limit||20,offset:payload.offset||0});
  else if(action==='get')path=reviewId;
  else if(action==='create'){path='';options={method:'POST',body:payload.body};}
  else if(action==='revision'){path=reviewId+'/revisions';options={method:'POST',body:payload.body};}
  else if(action==='decision'){path=reviewId+'/decision';options={method:'POST',body:payload.body};}
  else if(action==='pin'){path=reviewId+'/pin';options={method:'POST',body:payload.body};}
  else throw new Error('Ação de revisão não reconhecida.');
  if(readOnly&&options.method==='POST')throw new Error('Seu acesso permite apenas consultar revisões.');
  try{return await hydrate(await request(path,options));}
  catch(error){if(error?.status===401||error?.status===403&&error?.code==='session_expired')onSessionExpired(error);throw error;}
 };
 adapter.dispose=()=>{for(const controller of controllers)controller.abort();controllers.clear();pendingFiles.clear();for(const url of files.values())URL.revokeObjectURL?.(url);files.clear();};
 return adapter;
}

/** Adapter for a request scoped to `/api/agents/:id/office/channels`. */
export function createChannelRequestAdapter(request,{readOnly=false,onSessionExpired=()=>{}}={}){
 if(typeof request!=='function')return null;
 return async(action,payload={})=>{const channel=payload.channel_id?'/'+enc(payload.channel_id):'',path=action==='channels'?'':action==='messages'?`${channel}/messages${query({limit:payload.limit||50,offset:payload.offset||0})}`:action==='send'?`${channel}/messages`:null;if(path===null)throw new Error('Ação de canal não reconhecida.');const options=action==='send'?{method:'POST',body:payload.body}:{};if(readOnly&&options.method==='POST')throw new Error('Seu acesso permite apenas consultar o canal.');try{return await request(path,options);}catch(error){if(error?.status===401||error?.status===403&&error?.code==='session_expired')onSessionExpired(error);throw error;}};
}

/**
 * Shell-ready shared communications view.
 * `request` is scoped by the caller to `/api/agents/:id/office/reviews` and receives
 * relative paths such as `?queue=attention`, `/:reviewId`, and `/:reviewId/decision`.
 */
export function mountSharedCommunications(host,{request,channelRequest=null,requestFile=null,onOpenWork=()=>{},onOpenPrivate=()=>{},onOpenChannel=()=>{},initialView='inbox',actorId='',profiles=[],loadMembers=null,readOnly=false,onSessionExpired=()=>{},onOpenOffice=()=>{},onOpenAttachment=null,attachmentURL=null,channelLabel='#marketing',pollInterval=15000}={}){
 const transport=createReviewRequestAdapter(request,{readOnly,onSessionExpired,requestFile});
 const channelTransport=createChannelRequestAdapter(channelRequest,{readOnly,onSessionExpired});
 const initialQueue={inbox:'attention',attention:'attention',submitted:'submitted',saved:'saved',resolved:'resolved',all:'all'}[initialView]||'attention';
 const previousPosition=host.style.position;
 if(!previousPosition)host.style.position='relative';
 const openAttachment=typeof onOpenAttachment==='function'?onOpenAttachment:async(reviewId,attachment,existingURL)=>{let url=existingURL,temporary=false;try{if(!url&&typeof requestFile==='function'){const response=await requestFile(`/${enc(reviewId)}/attachments/${enc(attachment.id)}/content`,{}),blob=response instanceof Blob?response:typeof response?.blob==='function'?await response.blob():null;if(blob&&typeof URL.createObjectURL==='function'){url=URL.createObjectURL(blob);temporary=true;}}if(!url)return;const anchor=host.ownerDocument.createElement('a'),mime=String(attachment.content_type||attachment.mime_type||'');anchor.href=url;anchor.target='_blank';anchor.rel='noopener';if(!mime.startsWith('image/')&&mime!=='application/pdf')anchor.download=attachment.name||attachment.filename||'anexo';host.ownerDocument.body.append(anchor);anchor.click();anchor.remove();if(temporary)setTimeout(()=>URL.revokeObjectURL?.(url),60000);}catch(error){if(error?.status===401||error?.status===403&&error?.code==='session_expired')onSessionExpired(error);}};
 let people=Array.isArray(profiles)?profiles:[];
 const api=mountReviewCommunications(host,{onAction:transport,onReply:channelTransport?(review,text)=>channelTransport('send',{channel_id:channelLabel.replace(/^#/,''),body:{text,parent_id:review.thread_id,idempotency_key:crypto.randomUUID()}}):null,initialQueue,channelLabel,members:people,pollInterval,attachmentURL,onOpenTask:onOpenWork,onOpenSourceThread:onOpenPrivate,onOpenAttachment:openAttachment});
 if(typeof loadMembers==='function')Promise.resolve().then(loadMembers).then(result=>{const loaded=Array.isArray(result)?result:Array.isArray(result?.members)?result.members:[];people=[...people,...loaded.filter(item=>!people.some(person=>String(person.id||person.user_id||person.actor_id||person.profile_id)===String(item.id||item.user_id||item.actor_id||item.profile_id)))];api.updateMembers(people);}).catch(()=>{});
 host.classList.add('shared-communications-host');
 host.dataset.reviewActor=String(actorId||'');
 let channelEnabled=false;
 const syncChannelVisibility=()=>{const node=host.querySelector('.rc-channel');if(node)node.hidden=!channelEnabled;};
 const observer=new (host.ownerDocument.defaultView?.MutationObserver||MutationObserver)(syncChannelVisibility);observer.observe(host,{childList:true,subtree:true});syncChannelVisibility();
 if(channelTransport)channelTransport('channels').then(result=>{channelEnabled=Array.isArray(result?.channels)&&result.channels.some(channel=>channel.id===channelLabel.replace(/^#/,'')&&channel.capabilities?.read!==false);syncChannelVisibility();}).catch(()=>{channelEnabled=false;syncChannelVisibility();});
 const officeButton=document.createElement('button');officeButton.type='button';officeButton.className='rc-open-office';officeButton.textContent='Voltar ao Escritório';officeButton.addEventListener('click',onOpenOffice);host.append(officeButton);
 const channelClick=event=>{if(channelEnabled&&event.target.closest('[data-review-channel]'))onOpenChannel(channelLabel.replace(/^#/,''));};host.addEventListener('click',channelClick);
 return {refresh:api.refresh,open:api.open,show(next='inbox'){api.showQueue({inbox:'attention',attention:'attention',submitted:'submitted',saved:'saved',resolved:'resolved',all:'all'}[next]||'attention');},destroy(){observer.disconnect();host.removeEventListener('click',channelClick);officeButton.removeEventListener('click',onOpenOffice);api.destroy();transport?.dispose?.();officeButton.remove();host.classList.remove('shared-communications-host');host.style.position=previousPosition;delete host.dataset.reviewActor;}};
}

/**
 * Mount on a completed private run. `tasks` are `{id,title}` and `reviewers` are
 * organization members `{id,name}` already loaded by the shell; no new API is required.
 */
export function mountSharedReviewSubmission(host,{request,source,review=null,tasks=[],reviewers=[],readOnly=false,onSessionExpired=()=>{},onSubmitted=()=>{}}={}){
 if(readOnly){host.innerHTML='';return {update(){},destroy(){host.innerHTML='';}};}
 return mountReviewSubmissionAction(host,{onAction:createReviewRequestAdapter(request,{readOnly,onSessionExpired}),source,review,tasks,reviewers,onSubmitted});
}

/** Mount a real shared channel. Empty channel lists should keep this route hidden in the shell. */
export function mountSharedChannel(host,{request,channelId='marketing',channelName='#marketing',onOpenReview=()=>{},onOpenNeedsMe=()=>{},onOpenSaved=null,onOpenOffice=()=>{},profiles=[],loadMembers=null,readOnly=false,onSessionExpired=()=>{},pollInterval=15000}={}){
 host.innerHTML=`<section class="review-comms rc-channel-shell" aria-label="Conversas compartilhadas"><aside class="rc-sidebar"><header><strong>Histórico</strong></header><nav aria-label="Histórico de conversas"><button type="button" data-channel-needs>${icon('clock')}Precisa de mim</button><button type="button" aria-current="page">${icon('chat')}Todas as conversas</button>${typeof onOpenSaved==='function'?`<button type="button" data-channel-saved>${icon('pin')}Salvos</button>`:''}</nav><div class="rc-channel"><small>GRUPOS</small><button type="button" class="is-current">${icon('hash')}${esc(channelName.replace(/^#/,''))}</button></div><button type="button" class="rc-channel-office" data-channel-office>Ver no Escritório</button></aside><main class="rc-main"><div class="rc-channel-mount"></div></main></section>`;
 const transport=createChannelRequestAdapter(request,{readOnly,onSessionExpired}),mount=host.querySelector('.rc-channel-mount');
 let people=Array.isArray(profiles)?profiles:[];
 const channel=mountReviewChannel(mount,{channelId,channelName,onOpenReview,members:people,readOnly,pollInterval,onAction:transport});
 if(typeof loadMembers==='function')Promise.resolve().then(loadMembers).then(result=>{const loaded=Array.isArray(result)?result:Array.isArray(result?.members)?result.members:[];people=[...people,...loaded.filter(item=>!people.some(person=>String(person.id||person.user_id||person.actor_id||person.profile_id)===String(item.id||item.user_id||item.actor_id||item.profile_id)))];channel.update({members:people});}).catch(()=>{});
 const click=event=>{if(event.target.closest('[data-channel-needs]'))onOpenNeedsMe();if(event.target.closest('[data-channel-saved]'))onOpenSaved?.();if(event.target.closest('[data-channel-office]'))onOpenOffice();};host.addEventListener('click',click);
 return {refresh:channel.refresh,reply:channel.reply,update({profiles:next=people}={}){people=next;channel.update({members:people});},destroy(){host.removeEventListener('click',click);channel.destroy();host.innerHTML='';}};
}

export {mountReviewCommunications,mountReviewSubmissionAction,mountReviewChannel};
