import {escapeHTML as esc,icon} from './ui.js';
import {attachmentMarkup} from './office-media-ui.js';
import {expandIcon,expandLabel,grip} from './side-panel.js';

const KEY='doers-send-channel';
const both=new Intl.ListFormat('pt-BR',{type:'conjunction'});
const drawing=lines=>`<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${lines}</svg>`;
const EYE=drawing('<path d="M2.5 12S6 5.5 12 5.5 21.5 12 21.5 12 18 18.5 12 18.5 2.5 12 2.5 12Z"/><circle cx="12" cy="12" r="2.8"/>'),LOCK=drawing('<rect x="5" y="10.5" width="14" height="9.5" rx="2.5"/><path d="M8 10.5V8a4 4 0 0 1 8 0v2.5"/>');
const SHARE=drawing('<path d="M12 15V4m-4 4 4-4 4 4M5 13v5a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-5"/>');

export const shareButton=id=>`<button type="button" class="cs-send" data-share-message="${esc(id)}" data-oa="share-${esc(id)}">${SHARE}<span>Enviar ao canal</span></button>`;

/** What stays closed for whoever has no access. What the answer itself says about the item goes with the text. */
export function restrictedNote(items){
 if(!items.length)return '';
 const names=both.format(items.map(item=>`"${item.title}"`)),many=items.length>1;
 return `${names} ${many?'são restritas':'é restrita'}. Quem não tem acesso não consegue abrir, mas lê tudo o que está escrito na resposta.`;
}

/** An answer of a private conversation, looked at once more before it goes to a channel. The server copies the answer itself. */
export function createChannelShare(host,{ask,channels,message,agentName,cards,renderText,context,onOpen=()=>{},onSent=()=>{},tell=()=>{}}){
 let pane=null,open='',focused=false,loadedContext='',chosen='',invoker=null,busy=false,problem='',dead=false;
 const drawn=new WeakMap(),keys=new Map();
 const put=(selector,html)=>{const part=pane.querySelector(selector);if(drawn.get(part)===html)return;const active=document.activeElement,held=part.contains(active)?active.dataset?.share:'';part.innerHTML=html;drawn.set(part,html);if(held)part.querySelector(`[data-share="${held}"]`)?.focus({preventScroll:true});};
 const target=()=>channels().find(item=>item.id===chosen);
 function close(restoreFocus=false){
  if(!open)return;
  const id=open;open='';focused=false;problem='';pane?.remove();pane=null;
  host.querySelector('.oa-hub')?.classList.remove('has-file-document','is-file-focused');
  if(restoreFocus)(invoker?.isConnected?invoker:host.querySelector(`[data-share-message="${CSS.escape(id)}"]`)||host.querySelector('[name="work-prompt"]'))?.focus({preventScroll:true});
 }
 function restricted(){
  const found=new Map();
  for(const spot of pane.querySelectorAll('.cs-said :is([data-work-card],[data-work-ref])')){
   const ref=spot.dataset.workCard||spot.dataset.workRef,card=cards.get(ref);if(!card?.restricted||card.unavailable)continue;
   found.set(ref,{title:card.title});
  }
  return [...found.values()];
 }
 function sync(){
  if(dead||!open)return;
  const answer=message(open),channel=target(),hub=host.querySelector('.oa-hub'),container=host.querySelector('.oa-workspace');
  if(loadedContext!==context()){close();return;}
  // It never changes to another channel by itself: the next click would send it to a place nobody chose.
  if(!channel){close();if(!busy)tell('Este canal não está mais disponível. Nada foi enviado.');return;}
  if(!answer){close();return;}
  if(!hub||!container)return;
  if(!pane){
   pane=document.createElement('section');pane.className='oa-file-document cs-pane';pane.setAttribute('aria-label','Enviar ao canal');
   pane.innerHTML=`${grip}<header class="oa-file-head"></header><div class="cs-body" tabindex="0" role="region" aria-label="O que será enviado"><div class="cs-to"></div><h3>O que será enviado</h3><div class="cs-said cv-said"></div><div class="cs-notes"></div></div><footer class="wb-foot"></footer>`;
  }
  hub.classList.add('has-file-document');hub.classList.toggle('is-file-focused',focused);
  const files=answer.attachments||[],name=esc('#'+channel.name),off=busy?'disabled':'';
  put('.oa-file-head',`<div><h2>Enviar para ${name}</h2><p>A partir da sua conversa com ${esc(agentName(answer))}</p></div><button type="button" class="cv-icon oa-file-expand" data-share="focus" aria-pressed="${focused}" aria-label="${expandLabel(focused)}" title="${expandLabel(focused)}">${expandIcon(focused)}</button><button type="button" class="cv-icon" data-share="close" aria-label="Fechar" title="Fechar">${icon('close')}</button>`);
  put('.cs-to',channels().length>1?`<label>Canal<select data-share="channel" ${off}>${channels().map(item=>`<option value="${esc(item.id)}"># ${esc(item.name)}</option>`).join('')}</select></label>`:'');
  const select=pane.querySelector('select');if(select)select.value=channel.id;
  put('.cs-said',renderText(answer.text||'')+attachmentMarkup(files));
  if(pane.parentElement!==container)container.append(pane);
  const lock=restrictedNote(restricted());
  put('.cs-notes',`<p>${EYE}<span>Todos em ${name} vão ver esta resposta${files.length?files.length>1?' e abrir os arquivos':' e abrir o arquivo':''}. O resto da conversa continua só seu.</span></p>${lock?`<p>${LOCK}<span>${esc(lock)}</span></p>`:''}`);
  put('.wb-foot',`<p class="wb-problem" role="alert">${esc(problem)}</p><button type="button" class="wb-button is-strong" data-share="send" ${off}>${busy?'Enviando…':`Enviar para ${name}`}</button><button type="button" class="wb-button" data-share="cancel" ${off}>Cancelar</button>`);
 }
 function show(id,button){
  if(open===id){close(true);return;}
  if(busy)return;
  const fresh=!open;open=id;invoker=button;problem='';loadedContext=context();
  try{chosen=localStorage.getItem(KEY)||'';}catch{/* The first channel comes chosen. */}
  if(!target())chosen=channels()[0]?.id||'';
  if(fresh)onOpen();
  sync();if(!pane)return;
  cards.sync();
  if(fresh){pane.classList.add('is-opening');pane.querySelector('[data-share="close"]').focus({preventScroll:true});}
  else pane.querySelector('.cs-body').scrollTop=0;
  button.scrollIntoView?.({block:'nearest'});
 }
 async function send(){
  if(busy)return;
  const channel=target(),id=open,at=loadedContext,same=channel.id+':'+id;
  // Trying again after a failure never sends it twice.
  if(!keys.has(same))keys.set(same,crypto.randomUUID());
  busy=true;problem='';sync();let result=null,refused='';
  try{
   result=await ask('channel_post',{channel_id:channel.id,body:{answer:{conversation_id:message(id).conversation_id,message_id:id},idempotency_key:keys.get(same)}});
   keys.delete(same);try{localStorage.setItem(KEY,channel.id);}catch{/* Same as above. */}
  }catch(error){
   // Only a refusal says that nothing was sent. A lost reply, or an area left meanwhile, may have been recorded.
   const status=error?.status||0;
   if(status>=400&&status<500&&status!==408)refused=status===404?'Esta resposta ou este canal não está mais disponível.':String(error.message||'O pedido foi recusado.');
  }
  finally{busy=false;}
  if(!result){
   // With the panel gone, the failure is told as the success would be.
   const seen=!dead&&open===id&&context()===at;if(seen)problem=refused||'Não deu para confirmar o envio. Tente de novo: a resposta não vai em dobro.';
   else if(refused)tell(`A resposta não foi enviada para #${channel.name}. ${refused}`);
   else if(!dead)tell(`Não deu para confirmar o envio para #${channel.name}. Confira o canal antes de enviar de novo.`);
   sync();if(seen)pane?.querySelector('[data-share="send"]')?.focus({preventScroll:true});return;
  }
  if(dead)return;
  // Whoever went elsewhere meanwhile stays there and is only told.
  const here=open===id&&context()===at;if(here)close();
  onSent(channel,result.post_id,{here});
 }
 const click=event=>{
  const button=event.target.closest('[data-share-message]');if(button&&host.contains(button)){show(button.dataset.shareMessage,button);return;}
  if(!pane?.contains(event.target))return;
  const what=event.target.closest('button[data-share]')?.dataset.share;
  if(what==='send')void send();
  else if(what==='close'||what==='cancel')close(true);
  else if(what==='focus'){focused=!focused;sync();}
 };
 const change=event=>{if(pane?.contains(event.target)&&event.target.dataset.share==='channel'){chosen=event.target.value;problem='';sync();}};
 const keydown=event=>{
  if(!open||event.key!=='Escape'||host.querySelector('.oa-pick-panel,.wc-menu'))return;
  event.preventDefault();event.stopPropagation();
  if(focused){focused=false;sync();}else close(true);
 };
 host.addEventListener('click',click);host.addEventListener('change',change);host.addEventListener('keydown',keydown,true);
 return {sync,close,isOpen:()=>!!open,destroy(){dead=true;open='';pane?.remove();pane=null;host.removeEventListener('click',click);host.removeEventListener('change',change);host.removeEventListener('keydown',keydown,true);}};
}
