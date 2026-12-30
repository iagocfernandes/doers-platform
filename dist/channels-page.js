import {richText} from './office-actions-ui.js';
import {createChatFilePreview} from './chat-file-preview.js';
import {attachmentMarkup,createOfficeMedia,refusedMarkup} from './office-media-ui.js';
import {hydrateAgentPortraits} from './agent-portrait.js';
import {createRoutines,spokenSchedule} from './channel-routines.js';
import {expandIcon,expandLabel,grip} from './side-panel.js';
import {createWorkBeside} from './work-beside.js';
import {createWorkCards} from './work-cards.js';
import {escapeHTML as esc,icon} from './ui.js';

const list=value=>Array.isArray(value)?value:[];
const UUID='[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}';
const ROUTE=new RegExp(`^canal-(novo|${UUID})(?:-(${UUID})|-(rotinas|rotina-nova|rotina-(?:editar-)?${UUID}))?$`);
const LIMIT=4,PAGE=30,LONG=700,MAX_BYTES=15800,SIDE=820,NEAR=80;
const DONE=['failed','cancelled','interrupted'];
const TINTS=['#4a4f63','#7a4a2c','#2f6153','#6b3f6e','#375a86','#7d3d4a'];
const both=new Intl.ListFormat('pt-BR',{type:'conjunction'});
/** Where an address points: a channel, a thread or the routines of it, or the screen that creates one. */
export function channelPlace(route){const found=ROUTE.exec(route||'');if(!found||found[1]==='novo'&&found[0]!=='canal-novo')return null;return {id:found[1],thread:found[2]||'',routine:found[3]||''};}
export const channelRoute=(id,thread='')=>`canal-${id}${thread?'-'+thread:''}`;
export const channelName=value=>String(value||'').trim().replace(/^#+\s*/,'').replace(/\s+/g,'-').toLocaleLowerCase('pt-BR');

/** The request each channel action makes. The company, the agent and the session are added by the panel. */
export function channelRequest(action,{channel_id:id,run_id:run,post_id:post,routine_id:routine,test_id:test,body,...parameters}={}){
 const base='office/channels',one=base+'/'+encodeURIComponent(id||''),rule=one+'/routines/'+encodeURIComponent(routine||''),tests='office/channel-routine-tests',write={method:'POST',body:body||{},parameters:{}};
 return {
  channel_list:{resource:base,method:'GET',parameters:{}},
  channel_create:{...write,resource:base},
  channel_get:{resource:one,method:'GET',parameters},
  channel_update:{...write,resource:one,method:'PATCH'},
  channel_read:{...write,resource:one+'/read'},
  channel_post:{...write,resource:one+'/posts'},
  channel_remove:{...write,resource:`${one}/posts/${encodeURIComponent(post||'')}/remove`},
  channel_stop:{...write,resource:`${one}/runs/${encodeURIComponent(run||'')}/stop`},
  channel_approval:{...write,resource:`${one}/runs/${encodeURIComponent(run||'')}/approval`},
  channel_routine_create:{...write,resource:one+'/routines'},
  channel_routine_update:{...write,resource:rule},
  channel_routine_run:{...write,resource:rule+'/run'},
  channel_routine_remove:{...write,resource:rule+'/remove'},
  channel_routine_test:{...write,resource:tests},
  channel_routine_test_get:{resource:tests+'/'+encodeURIComponent(test||''),method:'GET',parameters:{}},
 }[action]||null;
}

/** Joins a page to what is loaded, in order. What was removed never comes back with an answer that was on its way. */
function blend(old,posts){
 const all=new Map(old.map(post=>[post.id,post]));
 for(const post of posts)if(!all.get(post.id)?.removed||post.removed)all.set(post.id,post);
 return [...all.values()].sort((a,b)=>a.seq-b.seq);
}
/** The latest page keeps what was loaded above it, unless there is a gap between the two. */
function latest(old,posts,more){
 const gap=!posts.length||more&&posts[0].seq>(old.posts.at(-1)?.seq||0);
 return gap?{posts,more}:{posts:blend(old.posts,posts),more:old.posts[0]?.seq<posts[0].seq?old.more:more};
}
/** A page above only enters beside the message it was asked from. */
function above(old,posts,more,before){
 if(!old.posts.some(post=>post.seq===before))return {};
 return {posts:blend(old.posts,posts),more:!posts.length||posts[0].seq<=old.posts[0].seq?more:old.more};
}

/** Channels of the company: people talk, and an agent answers in the thread when called with @. */
export function createChannels({pane,ask,kit,onRoute,onChange,onWork=null}){
 const {face,nameOf,idOf,hour,dayLabel,keepPortraits}=kit;
 const rooms=new Map(),drafts=new Map(),acting=new Set(),whole=new Set(),events=new AbortController(),{signal}=events;
 let people=[],channels=[],archived=[],enabled=false,here=null,ticket=0,applied=0,timer=0,offline=false,gone=false,fresh='',landing=false,settings='',removing='',wide=false,disposed=false,known=null,made=null,makeKey=null,makeProblem='';
 const agent=pid=>people.find(person=>idOf(person)===pid)||{id:pid,name:pid==='default'?'Agente principal':'Agente'};
 const room=()=>here&&rooms.get(here.id),thread=()=>here?.thread&&room()?.threads.get(here.thread);

 /* What is being written, by place. */
 const placeOf=side=>side==='thread'?'t:'+here.thread:'c:'+here.id;
 function firstCalled(side){
  if(side!=='thread')return [];
  const root=thread()?.root;return root?(root.profile_id?[root.profile_id]:root.mentions).filter(pid=>people.some(person=>idOf(person)===pid)):[];
 }
 function draft(side){
  const key=placeOf(side);
  if(!drafts.has(key))drafts.set(key,{text:'',called:null,problem:'',sent:null});
  const value=drafts.get(key);
  // The agent of the thread comes called, in sight; the person may take it off.
  if(!value.called&&(side!=='thread'||thread()?.root&&people.length))value.called=new Set(firstCalled(side));
  return value;
 }
 // A name inside an address or a piece of code is not a call.
 const spoken=text=>text.replace(/```[\s\S]*?(?:```|$)|`[^`\n]*`|\b[a-z][a-z\d+.-]*:\/\/\S+|\bwww\.\S+/gi,' ');
 const plain=text=>String(text).replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
 function named(text){
  let rest=spoken(text);const found=[];
  for(const person of [...people].sort((a,b)=>nameOf(b).length-nameOf(a).length)){
   const shape=new RegExp(`(^|[^\\p{L}\\p{N}_@])@${plain(nameOf(person))}(?![\\p{L}\\p{N}_])`,'giu');
   if(shape.test(rest)){found.push(idOf(person));rest=rest.replace(shape,'$1');}
  }
  return found;
 }
 const calledIn=value=>[...new Set([...(value.called||[]),...named(value.text)])];

 /* Reading */
 function take(result){
  if(!result)return;
  if(Array.isArray(result.channels)){channels=result.channels;archived=list(result.archived);}
  if(!result.channel)return;
  const id=result.channel.id,old=rooms.get(id)||{posts:[],more:false,threads:new Map()},page=result.thread;
  const next={...old,...latest(old,list(result.posts),!!result.has_more),channel:result.channel,routines:list(result.routines),canManage:!!result.can_manage_routines,unread:list(result.unread_threads),loaded:true};
  if(page)next.threads.set(page.root.id,{...old.threads.get(page.root.id),root:page.root,calls:list(page.calls),...latest(old.threads.get(page.root.id)||{posts:[],more:false},list(page.posts),!!page.has_more)});
  rooms.set(id,next);
 }
 async function call(action,payload={}){
  const mine=++ticket,result=await ask(action,payload);
  if(disposed)return null;
  // An older answer never covers a newer one.
  if(mine>=applied){applied=mine;take(result);}
  return result;
 }
 /** Reads a page above the latest one, in the channel or in the thread that is open. */
 async function readAbove(place,at,before,{extend=true}={}){
  const inThread=place==='thread',result=await ask('channel_get',{channel_id:at.id,...(at.thread?{thread:at.thread}:{}),[inThread?'thread_before':'before']:before});
  const open=!disposed&&rooms.get(at.id),target=inThread?open?.threads?.get(at.thread):open,page=inThread?result?.thread:result;
  if(!target||!page)return;
  // Checking again brings nothing that was not asked for: only the button adds older messages.
  const {posts,more}=target,first=posts[0]?.seq;
  Object.assign(target,extend?above(target,list(page.posts),!!page.has_more,before):{posts:blend(posts,list(page.posts).filter(post=>post.seq>=first)),more});
 }
 /** What was loaded above also changes: each reading checks again one of those pages. */
 async function recheck(at){
  for(const [place,target] of [['room',rooms.get(at.id)],['thread',rooms.get(at.id)?.threads.get(at.thread)]]){
   const pages=target?Math.ceil(target.posts.length/PAGE)-1:0;if(pages<1)continue;
   target.turn=(target.turn||0)%pages+1;
   await readAbove(place,at,target.posts[target.posts.length-PAGE*target.turn].seq,{extend:false});
  }
 }
 function forget(){rooms.clear();channels=[];archived=[];}
 async function refresh(){
  clearTimeout(timer);if(disposed)return;
  const place=here;
  try{
   if(place&&place.id!=='novo')await call('channel_get',{channel_id:place.id,...(place.thread?{thread:place.thread}:{})}).then(()=>recheck(place));
   else if(enabled||place)await call('channel_list');
   offline=false;if(place===here)gone=false;
  }catch(error){
   if(disposed)return;
   // Whoever lost the access stops reading here, including what was already loaded from other channels.
   if([401,403].includes(error?.status)){forget();gone=!!place&&place.id!=='novo';}
   else if(place===here&&place&&error?.status===404){
    if(place.thread){go(channelRoute(place.id),{replace:true});return;}
    rooms.delete(place.id);channels=channels.filter(item=>item.id!==place.id);gone=true;
   }else if(error?.name!=='AbortError')offline=true;
  }
  paint();markRead();schedule();
 }
 function schedule(){
  clearTimeout(timer);if(disposed||!enabled&&!here)return;
  timer=setTimeout(()=>{if(document.hidden)schedule();else void refresh();},here&&here.id!=='novo'?4000:20000);
 }
 function markRead(){
  const open=here&&rooms.get(here.id);
  if(!open||document.hidden||!channels.find(item=>item.id===here.id)?.unread)return;
  // The channel and each thread are read apart: an answer still closed in its thread stays new.
  const {last_seq:seq}=open.channel,topic=thread(),covered=(here.thread||here.routine||opened())&&(wide||pane.getBoundingClientRect().width<SIDE);
  // Only what is in sight counts: not a channel under its thread, nor the end of one read further up.
  const marks=[...(covered||!atEnd(columns.room)?[]:[[open,{seq}]]),...(topic&&!opened()&&atEnd(columns.thread)&&open.unread.includes(here.thread)?[[topic,{seq,thread_id:here.thread}]]:[])];
  for(const [place,body] of marks)if(place.read!==seq){place.read=seq;void call('channel_read',{channel_id:here.id,body}).then(()=>onChange(),()=>{place.read=0;});}
 }

 /* Drawing */
 pane.innerHTML=`<div class="ch-room"></div><div class="ch-thread" hidden></div><section class="ch-thread ch-routines" aria-label="Rotinas" hidden></section><p class="oa-sr-only" role="status" data-ch-said></p>`;
 const say=text=>{pane.querySelector('[data-ch-said]').textContent=text;};
 const columns=Object.fromEntries(['room','thread'].map(side=>{
  const el=pane.querySelector('.ch-'+side),label=side==='thread'?'Responder no tópico':'Escrever no canal';
  el.innerHTML=`${side==='thread'?grip:''}<div class="ch-head"></div><div class="ch-scroll" tabindex="-1"><div class="ch-flow"></div></div><p class="ch-problem" role="alert" hidden></p><form class="ch-compose" data-side="${side}" hidden><div class="ch-chips"></div><textarea rows="1" maxlength="8000" aria-label="${label}" aria-describedby="ch-hint-${side}"></textarea><div class="oa-media-compose"></div><button type="button" class="cv-icon ch-mention" data-ch="mention" aria-label="Chamar um agente" title="Chamar um agente"><span aria-hidden="true">@</span></button><button type="submit" class="ch-send" aria-label="Enviar">${icon('arrow')}</button></form><p class="ch-hint" id="ch-hint-${side}"></p>`;
  const part=selector=>el.querySelector(selector);
  return [side,{side,el,head:part('.ch-head'),scroll:part('.ch-scroll'),flow:part('.ch-flow'),problem:part('.ch-problem'),form:part('form'),chips:part('.ch-chips'),field:part('textarea'),box:part('.oa-media-compose'),send:part('.ch-send'),hint:part('.ch-hint'),place:'',menu:null}];
 }));
 const atEnd=({scroll})=>scroll.scrollHeight-scroll.scrollTop-scroll.clientHeight<NEAR;
 const sources=new WeakMap();
 function put(element,html){
  if(sources.get(element)===html)return;
  const held=holding(element),next=document.createElement('template');next.innerHTML=html;keepPortraits(element,next.content);
  // A picture that already arrived, or an audio that is playing, stays as it is.
  const playing=[...element.querySelectorAll('audio')].filter(audio=>!audio.paused);
  for(const fresh of next.content.querySelectorAll('[data-media-id]')){const same=element.querySelector(`[data-media-id="${CSS.escape(fresh.dataset.mediaId)}"]`);if(same)fresh.replaceWith(same);}
  element.replaceChildren(next.content);sources.set(element,html);held(element);
  for(const audio of playing)if(audio.isConnected)void Promise.resolve(audio.play()).catch(()=>{});
 }
 // A button that is drawn again keeps the keyboard.
 function holding(root){
  const active=document.activeElement,inside=root.contains(active),key=inside&&active.dataset?.key,card=inside&&active.dataset?.mediaPreview;
  const caret=key&&active.selectionStart!=null?[active.value,active.selectionStart,active.selectionEnd]:null;
  return next=>{
   const same=key?next.querySelector(`[data-key="${CSS.escape(key)}"]`):card&&next.querySelector(`[data-media-preview="${CSS.escape(card)}"]`);if(!same)return;
   same.focus({preventScroll:true});if(caret){same.value=caret[0];same.setSelectionRange(caret[1],caret[2]);}
  };
 }
 /** Draws only the messages that changed, so nothing flickers and a selection survives a new answer. */
 function flow(column,items){
  const old=new Map([...column.flow.children].map(element=>[element.dataset.item,element]));
  items.forEach(([key,html],index)=>{
   let element=old.get(key);
   if(!element){element=document.createElement('div');element.dataset.item=key;}
   put(element,html);old.delete(key);
   if(column.flow.children[index]!==element)column.flow.insertBefore(element,column.flow.children[index]||null);
  });
  for(const element of old.values())element.remove();
 }
 const faceOf=(post,size='')=>{
  if(post.profile_id)return face(agent(post.profile_id),size);
  const name=post.author_name||'Colega',tint=TINTS[[...String(post.author_id)].reduce((sum,char)=>sum+char.codePointAt(0),0)%TINTS.length];
  return `<span class="cv-you ${size}" style="background:${tint}" aria-hidden="true">${esc([...name.trim()][0]?.toLocaleUpperCase('pt-BR')||'C')}</span>`;
 };
 const who=post=>post.profile_id?nameOf(agent(post.profile_id)):post.author_name||'Colega';
 /** Marks the names of who was called, only in the text: never inside a tag or an address. */
 function marked(html,called){
  const names=called.map(pid=>nameOf(agent(pid))).sort((a,b)=>b.length-a.length).map(name=>plain(esc(name)));if(!names.length)return html;
  const shape=new RegExp(`(^|[^\\p{L}\\p{N}_@])(@(?:${names.join('|')}))(?![\\p{L}\\p{N}_])`,'giu');
  let inside=0;
  return html.split(/(<[^>]*>)/).map((part,index)=>{
   if(index%2){if(/^<(?:a|code|pre)\b/i.test(part))inside++;else if(/^<\/(?:a|code|pre)>/i.test(part))inside--;return part;}
   return inside?part:part.replace(shape,'$1<span class="ch-at">$2</span>');
  }).join('');
 }
 function said(post){
  if(post.removed)return '<p class="ch-gone">Mensagem removida</p>';
  const typed=named(post.text).filter(pid=>post.mentions.includes(pid)),apart=post.mentions.filter(pid=>!typed.includes(pid)).map(pid=>`<span class="ch-at">@${esc(nameOf(agent(pid)))}</span>`).join(' ');
  const html=marked(richText(post.text),typed),body=!apart?html:/^<p>/.test(html)?html.replace(/^<p>/,()=>'<p>'+apart+' '):`<p>${apart}</p>${html}`;
  return body;
 }
 function tag(post){
  if(post.via_profile_id&&!post.removed)return `<span class="ch-tag">Resposta de ${esc(nameOf(agent(post.via_profile_id)))}</span>`;
  if(!post.routine_id)return '';
  const routine=room()?.routines.find(item=>item.id===post.routine_id),label=icon('clock')+esc(routine?spokenSchedule(routine.schedule):'Rotina');
  return routine?`<button type="button" class="ch-tag" data-ch="routine" data-routine="${esc(routine.id)}" data-key="tag-${esc(post.id)}" aria-label="Abrir a rotina ${esc(routine.name)}">${label}</button>`:`<span class="ch-tag">${label}</span>`;
 }
 /** The way into the routines. Only who manages them is told that one failed. */
 function pill({routines,canManage,channel}){
  if(channel.archived||!routines.length&&!canManage)return '';
  const open=!!here.routine,count=routines.length;
  return `<button type="button" class="ch-pill" data-ch="routines" data-key="routines" aria-expanded="${open}">${icon('clock')}${count?`${count}<span> ${count>1?'rotinas':'rotina'}</span>`:'<span>Rotinas</span>'}${routines.some(item=>item.failed_at&&!item.busy)?'<i class="cv-dot" role="img" aria-label="Uma rotina precisa de atenção"></i>':''}</button>`;
 }
 const preparing=routine=>`<article class="ch-post">${face(agent(routine.profile_id))}<div><header><strong>${esc(nameOf(agent(routine.profile_id)))}</strong></header><p class="ch-state"><span class="ch-working">Preparando a publicação…</span></p></div></article>`;
 function article(post,{root=false}={}){
  const pid=esc(post.id),busy=root?list(post.working_profile_ids).map(id=>nameOf(agent(id))):[],faces=root?list(post.repliers):[];
  const count=(post.replies===1?'1 resposta':`${post.replies} respostas`)+(post.reply_files?` · ${post.reply_files===1?'1 arquivo':`${post.reply_files} arquivos`}`:'');
  const pill=!root?'':post.replies||busy.length?`<button type="button" class="ch-open" data-ch="open" data-post="${pid}" data-key="open-${pid}">${faces.length?`<span class="ch-faces" aria-hidden="true">${faces.map(item=>faceOf(item,'is-small')).join('')}</span>`:''}${post.replies?`<b>${count}</b>`:''}${post.unread&&!post.needs_you&&here.thread!==post.id?'<span class="ch-needs"><i class="cv-dot"></i>Nova</span>':''}${post.needs_you?'<span class="ch-needs"><i class="cv-dot"></i>Precisa da sua decisão</span>':busy.length?`<span class="ch-working">${esc(both.format(busy))} ${busy.length>1?'estão respondendo':'está respondendo'}…</span>`:post.last_reply_at?`<span>última às ${esc(hour(post.last_reply_at))}</span>`:''}</button>`:'';
  const reply=root&&!pill&&!post.removed?`<button type="button" class="ch-act" data-ch="open" data-post="${pid}" data-key="open-${pid}">${icon('chat')}Responder</button>`:'';
  // A long report shows its beginning in the channel and all of it in its thread.
  const long=root&&(post.routine_id||post.via_profile_id)&&!post.removed&&!whole.has(post.id)&&(post.text.length>LONG||post.text.split('\n').length>12);
  const remove=post.can_remove?`<button type="button" class="ch-act is-icon" data-ch="ask-remove" data-post="${pid}" data-key="remove-${pid}" aria-label="Remover mensagem de ${esc(who(post))}" title="Remover">${icon('trash')}</button>`:'';
  const sure=removing===post.id?`<div class="ch-sure" role="group" aria-label="Remover esta mensagem"><p>Remover para todos? ${list(post.attachments).length?list(post.attachments).length>1?'Os arquivos saem junto. ':'O arquivo sai junto. ':''}${post.mentions.length||!root?'O que um agente já leu continua na conversa dele.':'Fica só a marca de que ela existiu.'}</p><button type="button" class="ch-button is-strong" data-ch="remove" data-post="${pid}" data-key="sure-${pid}">Remover</button><button type="button" class="ch-button" data-ch="keep" data-post="${pid}" data-key="keep-${pid}">Manter</button></div>`:'';
  const text=said(post),attached=post.removed?'':attachmentMarkup(list(post.attachments))+refusedMarkup(list(post.refused));
  return `<article class="ch-post${post.removed?' is-removed':''}${post.id===fresh?' is-fresh':''}">${faceOf(post)}<div><header><strong>${esc(who(post))}</strong><time datetime="${esc(post.created_at)}">${esc(hour(post.created_at))}</time>${tag(post)}</header>${long?`<div class="ch-text is-cut">${text}</div><button type="button" class="ch-more" data-ch="whole" data-post="${pid}" data-key="whole-${pid}" aria-label="Mostrar toda a mensagem de ${esc(who(post))}">Mostrar tudo</button>`:text&&`<div class="ch-text">${text}</div>`}${attached}${sure}${pill}</div>${sure||!reply&&!remove?'':`<div class="ch-acts">${reply}${remove}</div>`}</article>`;
 }
 function running(run){
  const name=nameOf(agent(run.profile_id)),key=esc(run.run_id),off=acting.has(run.run_id)?'disabled':'',over=DONE.includes(run.status);
  const stop=run.can_stop?`<button type="button" class="ch-button" data-ch="stop" data-run="${key}" data-key="stop-${key}" ${off||run.status==='stopping'?'disabled':''}>Parar</button>`:'';
  let body;
  if(over)body=`<p class="ch-note is-warm">${run.status==='cancelled'?'Resposta interrompida.':esc(run.error_message||'Não terminou. Chame de novo para tentar outra vez.')}</p>`;
  else if(run.approval)body=`<div class="ch-decide"><h3>Preciso da sua decisão</h3><p>${esc(run.approval.description||'Revise a ação solicitada antes de permitir a execução.')}</p>${run.approval.command?`<pre>${esc(run.approval.command)}</pre>`:''}<div><button type="button" class="ch-button is-strong" data-ch="once" data-run="${key}" data-key="once-${key}" ${off}>Permitir uma vez</button><button type="button" class="ch-button" data-ch="deny" data-run="${key}" data-key="deny-${key}" ${off}>Negar</button></div></div>`;
  else body=`<p class="ch-state"><span class="ch-working">${run.status==='waiting_for_approval'?`Esperando a decisão de ${esc(run.caller_name||'quem chamou')}`:run.status==='stopping'?'Interrompendo…':run.status==='queued'?'Na fila…':'Trabalhando nisso…'}</span>${stop}</p>`;
  return `<article class="ch-post">${face(agent(run.profile_id))}<div><header><strong>${esc(name)}</strong></header>${body}</div></article>`;
 }
 const older=(place,post)=>['older',`<button type="button" class="ch-older" data-ch="older" data-place="${place}" data-before="${post?.seq||''}" data-key="older-${place}">Ver mensagens anteriores</button>`];
 const notice='<p class="oa-shared-notice">O que os agentes aprendem aqui vale para toda a equipe. Não conte assuntos particulares nem senhas. Gmail e Agenda funcionam só na conversa privada.</p>';
 const skeleton='<div class="ch-loading" role="status"><span class="oa-sr-only">Abrindo o canal…</span><i></i><i></i><i></i></div>';
 function days(posts,draw){
  const items=[];let last='';
  for(const post of posts){const label=dayLabel(post.created_at);if(label!==last)items.push(['day-'+label,`<p class="ch-day">${esc(label)}</p>`]);last=label;items.push([post.id,draw(post)]);}
  return items;
 }
 const button=(name,label,symbol,extra='')=>`<button type="button" class="cv-icon ${extra}" data-ch="${name}" data-key="${name}" aria-label="${label}" title="${label}">${symbol}</button>`;
 const expand=()=>button('side-wide',expandLabel(wide,'do canal'),expandIcon(wide),'ch-expand');
 function head(title,detail,{back,end=''}){return `<header class="cv-header">${back}<div class="cv-heading"><h1>${esc(title)}</h1><p>${esc(detail)}</p></div>${end}</header>`;}
 const back=`<button type="button" class="cv-icon cv-show-list" data-cv="list-show" aria-label="Mostrar conversas" title="Mostrar conversas">${kit.LIST_ICON}</button>`+button('leave','Voltar para a lista',kit.BACK_ICON,'cv-back');

 function form(column,{name='',editing=false}={}){
  const away=editing?'':archived.map(item=>`<li><span># ${esc(item.name)}</span><button type="button" class="ch-button" data-ch="open-archived" data-channel="${esc(item.id)}">Abrir</button></li>`).join('');
  return `<form class="ch-form" data-ch-form="${editing?'rename':'create'}">${editing?'':'<h2>Novo canal</h2><p>Um lugar da empresa para um assunto. Todas as pessoas da empresa leem, e um agente só responde quando alguém o chama com @.</p>'}<label for="ch-name">Nome do canal</label><div class="ch-name"><span aria-hidden="true">#</span><input id="ch-name" name="channel-name" data-key="ch-name" maxlength="41" autocomplete="off" placeholder="marketing" value="${esc(name)}"></div><p class="ch-as" data-ch-as></p>${makeProblem?`<p class="ch-problem" role="alert">${esc(makeProblem)}</p>`:''}<div class="ch-buttons"><button type="submit" class="ch-button is-strong" ${acting.has('form')?'disabled':''}>${editing?'Salvar nome':'Criar canal'}</button>${editing?'<button type="button" class="ch-button" data-ch="settings">Cancelar</button>':''}</div></form>${away?`<section class="ch-archived"><h3>Arquivados</h3><ul>${away}</ul></section>`:''}`;
 }
 /** What is typed in the name lives here, so a reading never touches the field or its cursor. */
 function typedName(){
  const field=pane.querySelector('#ch-name');if(!field)return;
  const value=made??field.value,shown=channelName(value);if(field.value!==value)field.value=value;
  pane.querySelector('[data-ch-as]').textContent=shown&&shown!==value?`Vai aparecer como #${shown}`:'';
 }
 function drawRoom(){
  const column=columns.room,open=room(),channel=open?.channel;
  wide=wide&&!!(here.thread||here.routine||opened());
  pane.classList.toggle('has-thread',!!(here.thread||here.routine));pane.classList.toggle('is-side-wide',wide);
  if(here.id==='novo'){
   put(column.head,head('Novo canal','Todas as pessoas da empresa vão ver',{back}));
   flow(column,[['new',form(column)]]);compose(column,false);return;
  }
  if(gone){
   put(column.head,head('Canal indisponível','',{back}));
   flow(column,[['gone','<div class="ch-start"><h2>Este canal não está disponível</h2><p>Ele pode ter saído do ar, ou o seu acesso mudou. Fale com o responsável pela empresa.</p></div>']]);compose(column,false);return;
  }
  put(column.head,head(channel?'# '+channel.name:'Abrindo o canal…',channel?channel.archived?'Arquivado: dá para ler, mas não para escrever':'Toda a empresa vê este canal':'',{back,end:(channel?pill(open):'')+(channel?.can_manage?button('settings','Ajustes do canal',icon('settings')):'')}));
  if(!channel){flow(column,[['loading',offline?'<div class="ch-start"><p>Não deu para abrir o canal agora. Vamos tentar de novo em instantes.</p><button type="button" class="ch-button" data-ch="retry">Tentar de novo</button></div>':skeleton]]);compose(column,false);return;}
  if(settings===here.id&&channel.can_manage){
   flow(column,[['settings',`<div class="ch-settings">${channel.archived?'':form(column,{name:channel.name,editing:true})}<section><h3>${channel.archived?'Canal arquivado':'Arquivar'}</h3><p>${channel.archived?'Devolver traz o canal para a lista de todos, com as mensagens que já estavam nele.':'O canal sai da lista de todos e ninguém escreve mais nele. Nada é apagado, e dá para devolver depois.'}</p><button type="button" class="ch-button" data-ch="${channel.archived?'restore':'archive'}" data-key="archive" ${acting.has('form')?'disabled':''}>${channel.archived?'Devolver à lista':'Arquivar canal'}</button></section></div>`]]);
   compose(column,false);return;
  }
  const start=open.more?older('room',open.posts[0]):['start',`<div class="ch-start"><h2># ${esc(channel.name)}</h2><p>${channel.can_write?'Escreva para a equipe. Para pedir algo a um agente, use @ e ele responde em um tópico.':'Aqui aparece o que a equipe conversa neste canal.'}</p>${notice}</div>`];
  // An answer in a thread too old to be on the screen still has a way in.
  const far=open.unread.filter(id=>id!==here.thread&&!open.posts.some(post=>post.id===id));
  flow(column,[start,...days(open.posts,post=>article(post,{root:true})),...(far.length?[['far',`<button type="button" class="ch-older" data-ch="open" data-post="${esc(far[0])}" data-key="far"><i class="cv-dot"></i>Ver resposta nova em um tópico antigo</button>`]]:[]),...open.routines.filter(item=>item.busy).map(item=>['preparing-'+item.id,preparing(item)])]);
  compose(column,channel.can_write);
 }
 function drawThread(){
  const column=columns.thread,open=thread(),channel=room()?.channel;
  column.el.hidden=!here.thread||gone;if(column.el.hidden)return;
  put(column.head,head('Tópico',channel?'# '+channel.name:'',{back:button('close-thread','Voltar para o canal',kit.BACK_ICON,'ch-back'),end:expand()+button('close-thread','Fechar tópico',icon('close'),'ch-close')}));
  if(!open){flow(column,[['loading',skeleton]]);compose(column,false);return;}
  const answers=open.posts.length,items=[['root-'+open.root.id,article(open.root)]],calls=open.calls.filter(run=>DONE.includes(run.status)),active=open.calls.filter(run=>!DONE.includes(run.status));
  const after=id=>calls.filter(run=>run.post_id===id).map(run=>['run-'+run.run_id,running(run)]);
  items.push(['count',answers?`<p class="ch-count">${open.more?'Respostas':answers===1?'1 resposta':answers+' respostas'}</p>`:''],...after(open.root.id));
  if(open.more)items.push(older('thread',open.posts[0]));
  for(const post of open.posts)items.push([post.id,article(post)],...after(post.id));
  flow(column,[...items,...active.map(run=>['run-'+run.run_id,running(run)])]);
  compose(column,!!channel?.can_write);
 }
 function compose(column,writing){
  const returning=column.form.hidden;column.form.hidden=!writing;const channel=room()?.channel;
  column.hint.textContent=writing||!channel||channel.archived||settings||gone||here.id==='novo'?'':'Você pode ler este canal. Para escrever, peça acesso ao responsável.';
  if(!writing){column.problem.hidden=true;return;}
  const value=draft(column.side),place=placeOf(column.side),called=calledIn(value),names=called.map(pid=>nameOf(agent(pid)));
  if(column.place!==place){column.place=place;column.field.value=value.text;closeMenu(column);fit(column);media.render();}
  // What happened to a file while the field was away shows when it is back.
  else if(returning)media.render();
  column.field.placeholder=column.side==='thread'?'Responder no tópico':'Escrever em #'+channel.name;
  put(column.chips,[...(value.called||[])].map(pid=>`<button type="button" class="ch-chip" data-ch="uncall" data-agent="${esc(pid)}" data-key="chip-${esc(pid)}" aria-label="Não chamar ${esc(nameOf(agent(pid)))}">${face(agent(pid),'is-small')}<span>@${esc(nameOf(agent(pid)))}</span>${icon('close')}</button>`).join(''));
  const answer=names.length>1?'vão responder':'vai responder';
  const attached=media.has(place),blocked=media.blocked(place);
  column.hint.textContent=acting.has(place)?'Enviando…':blocked?media.problem(place)?'Remova o arquivo que não foi para poder enviar.':'Espere o arquivo ficar pronto para enviar.':names.length>LIMIT?`Chame até ${LIMIT} agentes por vez.`:names.length?`${both.format(names)} ${answer} ${column.side==='thread'?'aqui.':'em um tópico.'}`:'Só as pessoas recebem. Use @ para chamar um agente.';
  column.send.disabled=!value.text.trim()&&!attached||blocked||acting.has(place)||names.length>LIMIT;
  const problem=value.problem||(offline?'Sem conexão agora. Vamos tentar de novo em instantes.':'');
  column.problem.hidden=!problem;column.problem.textContent=problem;
 }
 function announce(){
  const posts=here&&[...(room()?.posts||[]),...(thread()?.posts||[])];if(!posts)return;
  const place=channelRoute(here.id,here.thread),seen=known?.place===place?known.ids:null,ids=new Set(posts.map(post=>post.id));
  const asks=list(thread()?.calls).filter(run=>run.approval),asked=asks.filter(run=>seen&&!known.asks.has(run.run_id));
  const fresh=seen&&posts.filter(post=>!seen.has(post.id)&&post.seq>known.last);
  if(asked.length)say(`${both.format(asked.map(run=>nameOf(agent(run.profile_id))))} precisa da sua decisão`);
  else if(fresh?.length)say(`Nova mensagem de ${both.format([...new Set(fresh.map(who))])}`);
  if(room()?.loaded&&(!here.thread||thread()))known={place,ids,asks:new Set(asks.map(run=>run.run_id)),last:Math.max(0,...posts.map(post=>post.seq))};
 }
 function paint({end='',keep=''}={}){
  if(disposed)return;
  if(here){
   const marks=Object.values(columns).map(column=>({column,place:channelRoute(here.id,column.side==='thread'?here.thread:''),height:column.scroll.scrollHeight,top:column.scroll.scrollTop,near:atEnd(column)}));
   drawRoom();typedName();drawThread();routines.paint();items.sync();announce();
   // What was just brought here is what the person came to see, wherever this channel had been left.
   if(landing&&room()?.posts.some(post=>post.id===fresh)){landing=false;end='room';}
   for(const {column,place,height,top,near} of marks){
    const ready=column.side==='thread'?!!thread():!!room()?.loaded;
    if(keep===column.side)column.scroll.scrollTop=top+column.scroll.scrollHeight-height;
    // A thread opens at what was asked and follows new answers; the channel opens at the latest message.
    else if(ready&&(column.shown!==place||near||end===column.side))column.scroll.scrollTop=column.scroll.scrollHeight;
    column.shown=ready?place:'';
   }
   void hydrateAgentPortraits(pane);
   // A file of a message that was removed closes with it.
   // So does any file, when the channel is no longer there for this person.
   if(gone)kept.clear();
   if(files.isOpen()&&(gone||owner(files.current())?.removed))files.close();
   if(gone){beside.close();items.forget();}
   files.sync();beside.sync();media.switchContext();media.pictures();
  }
  onChange();
 }

 /* Writing */
 const fit=column=>{column.field.style.height='auto';column.field.style.height=Math.min(168,column.field.scrollHeight||42)+'px';};
 function closeMenu(column){column.menu?.remove();column.menu=null;column.field.removeAttribute('aria-activedescendant');column.field.setAttribute('aria-expanded','false');}
 function openMenu(column,query=''){
  closeMenu(column);const value=draft(column.side),fold=text=>String(text).normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLocaleLowerCase('pt-BR');
  const options=people.filter(person=>!value.called?.has(idOf(person))&&fold(nameOf(person)).startsWith(fold(query)));
  if(!options.length)return;
  const menu=document.createElement('div');menu.className='ch-menu';menu.id='ch-menu-'+column.side;menu.setAttribute('role','listbox');menu.setAttribute('aria-label','Agentes que você pode chamar');
  menu.innerHTML=options.map((person,index)=>`<button type="button" role="option" tabindex="-1" id="ch-option-${column.side}-${index}" data-ch="call" data-agent="${esc(idOf(person))}" aria-selected="${index===0}">${face(person,'is-small')}<span><strong>${esc(nameOf(person))}</strong>${person.role?`<small>${esc(person.role)}</small>`:''}</span></button>`).join('');
  column.form.append(menu);column.menu=menu;column.field.setAttribute('aria-controls',menu.id);column.field.setAttribute('aria-expanded','true');column.field.setAttribute('aria-activedescendant',`ch-option-${column.side}-0`);
  void hydrateAgentPortraits(menu);
 }
 // The word being written after an @, up to the cursor.
 const typing=field=>/(?:^|[\s(])@([^\s@]*)$/u.exec(field.value.slice(0,field.selectionStart??field.value.length));
 function choose(column,pid){
  const value=draft(column.side),found=typing(column.field);
  if(found){
   const caret=column.field.selectionStart,start=caret-found[1].length-1;
   column.field.value=column.field.value.slice(0,start)+column.field.value.slice(caret);column.field.setSelectionRange(start,start);value.text=column.field.value;
  }
  (value.called??=new Set()).add(pid);value.problem='';closeMenu(column);paint();column.field.focus();
 }
 async function send(column){
  const value=draft(column.side),place=placeOf(column.side),typed=value.text.trim(),text=[typed,...media.links(place)].filter(Boolean).join('\n'),mentions=calledIn(value),at=here;
  if(!text&&!media.has(place)||media.blocked(place)||acting.has(place)||mentions.length>LIMIT)return;
  if(text.length>8000){value.problem='Use no máximo 8.000 caracteres para enviar.';paint();return;}
  const files=media.attachments(place);
  const body={...(text?{text}:{}),mentions,...(files.length?{attachment_ids:files}:{}),...(column.side==='thread'?{thread_id:at.thread}:{})},same=JSON.stringify(body);
  // Trying the same message again never sends it twice.
  if(value.sent?.same!==same)value.sent={same,key:crypto.randomUUID()};
  const full={...body,idempotency_key:value.sent.key};
  if(new TextEncoder().encode(JSON.stringify(full)).byteLength>MAX_BYTES){value.problem='A mensagem ficou grande demais. Reduza o texto antes de enviar.';paint();return;}
  // The field is free at once: what is typed meanwhile is already the next message.
  const chosen=value.called,usual=firstCalled(column.side),taken=media.take(place);
  acting.add(place);Object.assign(value,{problem:'',text:'',called:null});column.field.value='';fit(column);paint();
  try{
   const result=await call('channel_post',{channel_id:at.id,body:full});
   if(disposed||!result)return;
   value.sent=null;offline=false;media.drop(taken);
   if(at===here&&column.side==='room'&&mentions.length&&pane.getBoundingClientRect().width>=SIDE&&!at.thread){acting.delete(place);go(channelRoute(at.id,result.post_id));return;}
  }catch(error){
   if(disposed)return;
   if(error?.name!=='AbortError')value.problem=String(error?.message||'Não deu para enviar. Tente de novo.');
   // What did not go returns to the field, before what was typed since.
   media.give(place,taken);value.text=value.text.trim()?typed+'\n'+value.text:typed;if(chosen)value.called=new Set([...chosen,...[...value.called||[]].filter(pid=>!usual.includes(pid))]);
   if(column.place===place){column.field.value=value.text;fit(column);}
  }finally{acting.delete(place);}
  paint({end:column.side});schedule();
 }
 async function act(key,action,payload,{side='room'}={}){
  if(acting.has(key))return null;
  acting.add(key);paint();let result=null;
  try{result=await call(action,{channel_id:here.id,...payload});}
  catch(error){if(error?.name!=='AbortError'&&here&&here.id!=='novo')draft(side).problem=String(error?.message||'Não foi possível concluir. Tente de novo.');}
  finally{acting.delete(key);}
  paint();schedule();return result;
 }
 async function submitForm(kind,name){
  if(acting.has('form'))return;
  made=name;makeProblem='';acting.add('form');paint();
  // Trying the same name again after a failure finds the channel that may already exist.
  if(makeKey?.name!==name)makeKey={name,key:crypto.randomUUID()};
  try{
   const at=here,result=await call(kind==='create'?'channel_create':'channel_update',kind==='create'?{body:{name,idempotency_key:makeKey.key}}:{channel_id:at.id,body:{name}});
   made=null;makeKey=null;settings='';acting.delete('form');
   if(kind==='create'&&at===here){go(channelRoute(result.channel_id),{replace:true});if(byMouse())columns.room.field.focus({preventScroll:true});return;}
   await refresh();
  }catch(error){if(error?.name!=='AbortError')makeProblem=String(error?.message||'Não foi possível concluir. Tente de novo.');}
  finally{acting.delete('form');}
  paint();
 }
 /* Routines, in the place where a thread opens. */
 const routines=createRoutines({el:pane.querySelector('.ch-routines'),kit,put,head,button,expand,byMouse:()=>byMouse(),said:say,text:richText,ask,
  act:async(action,payload)=>{try{return await call(action,{channel_id:here?.id,...payload});}finally{void refresh();}},
  go:(target,{channel=here.id,...options}={})=>{go(channelRoute(channel,target),options);if(here.thread)focusThread();else routines.focus();}});
 routines.watch(()=>{
  if(!here?.routine||gone)return null;
  const open=room(),known=channels.find(item=>item.id===here.id);
  return {channel:open?.channel||{id:here.id,name:known?.name||''},routine:here.routine,routines:open?.routines||[],canManage:!!open?.canManage,channels,people,loading:!open?.loaded};
 });

 /* Files: they open over the topic, or in its place, and the tabs are the files of the same message. */
 const kept=new Map();
 // The same file is on the screen, in the panel and in the download: it comes once.
 function fetched(id){
  if(!kept.has(id)){const coming=Promise.resolve().then(()=>{const from=beside.filesOf(id);return ask('media',from&&!owner(id)?{attachment_id:id,work_id:from.work_id}:{channel_id:here?.id,attachment_id:id});});kept.set(id,coming);coming.catch(()=>kept.delete(id));if(kept.size>8)kept.delete(kept.keys().next().value);}
  return kept.get(id);
 }
 const media=createOfficeMedia(pane,{findWork:(kind,q)=>ask('work_cards_find',{kind,q}),onAction:(action,payload)=>action==='media'?fetched(payload.attachment_id):ask(action,payload),
  places:()=>here&&here.id!=='novo'?Object.values(columns).filter(column=>!column.form.hidden&&(column.side==='room'||here.thread)).map(({side,box,form,field})=>({key:placeOf(side),box,form,field})):[],
  changed:()=>{const writing=!!room()?.channel?.can_write;for(const column of Object.values(columns))if(!column.form.hidden&&(column.side==='room'||here?.thread))compose(column,writing);}});
 let shown=null,spots=null;
 const opened=()=>files.isOpen()||beside.isOpen();
 const everyPost=()=>{const open=room();return open?[...open.posts,...[...open.threads.values()].flatMap(topic=>[topic.root,...topic.posts])]:[];};
 const owner=id=>everyPost().find(post=>list(post.attachments).some(item=>item.id===id)||post.removed&&post.id===shown?.id);
 const remember=()=>{spots=Object.values(columns).map(column=>[column,column.shown,column.scroll.scrollTop,atEnd(column)]);};
 const stage={hub:pane,name:'do canal',wide:()=>wide,widen:next=>widen(next),
   from:()=>({icon:kit.BACK_ICON,always:!!(here?.thread||here?.routine),label:here?.thread?'Voltar para o tópico':here?.routine?'Voltar para as rotinas':'Voltar para o canal'}),
   leave:()=>{if(here?.thread)closeThread();else if(here?.routine)closeRoutines();},
   // What was behind the file comes back where it was.
   onClose:()=>{const back=spots;spots=null;if(!here||!back)return;paint();for(const [{scroll,shown:place},before,top,near] of back)if(place===before)scroll.scrollTop=near?scroll.scrollHeight:top;markRead();}};
 const files=createChatFilePreview(pane,{onAction:(action,payload)=>action==='media'?fetched(payload.attachment_id):ask(action,payload),renderText:richText,
  context:()=>here?channelRoute(here.id,here.thread||here.routine):'',
  attachments:id=>{const post=owner(id),from=!post&&beside.filesOf(id);if(from){shown=null;return from.list;}if(post&&!post.removed)shown=post;return list(shown?.attachments);},
  renderControls:()=>shown?`<small class="ch-scope">Todos em #${esc(room()?.channel?.name||'')} podem abrir.</small>`:'',
  canAsk:()=>!!maker(shown)&&!!room()?.channel?.can_write,onAsk:askChange,
  onOpen:()=>{beside.close();remember();},stage});
 // Tasks, pages and databases of a message: cards that show the item as it is now, and the item beside the channel.
 const canEdit=()=>!!room()?.channel?.can_write;
 const items=createWorkCards(pane,{ask,agentName:pid=>nameOf(agent(pid)),canEdit,also:()=>beside.isOpen()?[beside.current()]:[],
  onOpen:onWork?(ref,link)=>void beside.open(ref,link):null,onTick:(ref,button)=>void beside.tick(ref,button),isOpen:ref=>beside.current()===ref,onRead:()=>beside.sync(),
  steady:change=>{const ends=Object.values(columns).filter(atEnd);change();for(const {scroll} of ends)scroll.scrollTop=scroll.scrollHeight;}});
 const beside=createWorkBeside(pane,{ask,cards:items,scope:onWork,renderText:richText,canEdit,onDrawn:()=>media.pictures(),context:()=>here?channelRoute(here.id,here.thread||here.routine):'',onOpen:()=>{files.close();remember();},stage});
 /** The agent that made what is in the message, also when a person brought it. */
 const maker=post=>post?.profile_id||post?.via_profile_id||'';
 /** The change is asked in the topic of the file, to the agent that made it. */
 function askChange(name){
  const {id}=shown,author=maker(shown),inThread=here.thread&&(here.thread===id||thread()?.posts.some(post=>post.id===id));
  if(!inThread)go(channelRoute(here.id,id),{replace:!!here.thread});
  const value=draft('thread'),{field}=columns.thread,before=value.text.trimEnd(),start=`No arquivo ${name},`;
  if(people.some(person=>idOf(person)===author))(value.called??=new Set()).add(author);
  value.text=before.endsWith(start)?before+' ':`${before?before+'\n':''}${start} `;field.value=value.text;fit(columns.thread);
  paint();field.focus({preventScroll:true});field.setSelectionRange(field.value.length,field.value.length);
 }

 const click=event=>{
  const target=event.target.closest('[data-ch]');if(!target)return;
  const what=target.dataset.ch,column=columns[target.closest('form')?.dataset.side]||null,{run,post}=target.dataset,side=target.closest('.ch-thread')?'thread':'room';
  if(what==='leave')onRoute('');
  else if(what==='open')go(channelRoute(here.id,post),{focus:true,replace:!!here.thread});
  else if(what==='close-thread')closeThread();
  else if(what==='side-wide')widen(!wide);
  else if(what==='routines'){if(here.routine)closeRoutines();else{go(channelRoute(here.id,'rotinas'),{replace:!!here.thread});routines.focus();}}
  else if(what==='routine'){go(channelRoute(here.id,'rotina-'+target.dataset.routine),{replace:!!here.thread});routines.focus();}
  else if(what==='close-routines')closeRoutines();
  else if(what==='whole'){whole.add(post);const {scroll}=columns.room,top=scroll.scrollTop;paint();scroll.scrollTop=top;pane.querySelector(`[data-key="open-${CSS.escape(post)}"]`)?.focus({preventScroll:true});}
  else if(what==='retry')void refresh();
  else if(what==='settings'){settings=settings===here.id?'':here.id;made=null;makeProblem='';paint();}
  else if(what==='archive'||what==='restore')void act('form','channel_update',{body:{archived:what==='archive'}}).then(result=>{if(result){settings='';void refresh();}});
  else if(what==='open-archived')go(channelRoute(target.dataset.channel));
  else if(what==='ask-remove'){removing=post;paint();pane.querySelector(`[data-key="keep-${CSS.escape(post)}"]`)?.focus({preventScroll:true});}
  else if(what==='keep'){removing='';paint();pane.querySelector(`[data-key="remove-${CSS.escape(post)}"]`)?.focus({preventScroll:true});}
  else if(what==='remove'){removing='';void act('remove-'+post,'channel_remove',{post_id:post},{side}).then(result=>{if(result)erase(post);paint();void refresh();});}
  else if(what==='stop')void act(run,'channel_stop',{run_id:run},{side:'thread'});
  else if(what==='once'||what==='deny'){const asked=thread()?.calls.find(item=>item.run_id===run)?.approval;if(asked)void act(run,'channel_approval',{run_id:run,body:{request_id:asked.request_id,choice:what}},{side:'thread'});}
  else if(what==='older'){const place=target.dataset.place,before=Number(target.dataset.before);void loadOlder(place,before);}
  else if(what==='mention'){if(column.menu)closeMenu(column);else openMenu(column);column.field.focus();}
  else if(what==='call')choose(column,target.dataset.agent);
  else if(what==='uncall'){draft(column.side).called.delete(target.dataset.agent);paint();column.field.focus();}
 };
 /** The answer of a removal is the latest page: an older message is marked here. */
 function erase(id){
  const gone=post=>post?.id===id?{...post,text:'',mentions:[],attachments:[],refused:[],removed:true,can_remove:false}:post,open=room();if(!open)return;
  open.posts=open.posts.map(gone);
  for(const topic of open.threads.values())Object.assign(topic,{root:gone(topic.root),posts:topic.posts.map(gone)});
 }
 async function loadOlder(place,before){
  const at=here;if(acting.has('older'))return;acting.add('older');
  try{await readAbove(place,at,before);}
  catch(error){if(error?.name!=='AbortError')offline=true;}
  finally{acting.delete('older');}
  if(at===here)paint({keep:place});
 }
 const input=event=>{
  if(event.target.name==='channel-name'){made=event.target.value;typedName();return;}
  const column=columns[event.target.closest('form')?.dataset.side];if(!column)return;
  const value=draft(column.side);value.text=column.field.value;value.problem='';fit(column);
  const found=typing(column.field);if(found)openMenu(column,found[1]);else closeMenu(column);
  const room=here&&rooms.get(here.id);compose(column,!!room?.channel.can_write);
 };
 const keydown=event=>{
  const column=columns[event.target.closest?.('form')?.dataset.side],menu=column?.menu;
  if(menu&&['ArrowDown','ArrowUp','Enter','Tab','Escape'].includes(event.key)&&!event.shiftKey&&!event.isComposing){
   event.preventDefault();event.stopPropagation();
   const options=[...menu.children],now=options.findIndex(option=>option.getAttribute('aria-selected')==='true');
   if(event.key==='Escape'){closeMenu(column);return;}
   if(event.key==='Enter'||event.key==='Tab'){choose(column,options[now].dataset.agent);return;}
   const next=(now+(event.key==='ArrowDown'?1:-1)+options.length)%options.length;
   options.forEach((option,index)=>option.setAttribute('aria-selected',String(index===next)));options[next].scrollIntoView?.({block:'nearest'});
   column.field.setAttribute('aria-activedescendant',options[next].id);return;
  }
  if(event.target===column?.field&&event.key==='Enter'&&!event.shiftKey&&!event.altKey&&!event.isComposing&&event.keyCode!==229){event.preventDefault();if(!event.repeat)void send(column);return;}
  if(event.key==='Escape'&&!event.target.closest?.('.wb-pane')&&(here?.thread||here?.routine)){event.preventDefault();event.stopPropagation();if(wide&&pane.getBoundingClientRect().width>=SIDE)widen(false);else if(here.thread)closeThread();else closeRoutines();}
 };
 const submit=event=>{
  // A form of the item open beside belongs to it.
  if(event.target.closest('.wb-pane'))return;
  event.preventDefault();
  if(event.target.dataset.chForm)void submitForm(event.target.dataset.chForm,event.target.elements['channel-name'].value);
  else void send(columns[event.target.dataset.side]);
 };
 const blur=event=>{const column=columns[event.target.closest?.('form')?.dataset.side];if(column?.menu&&!column.form.contains(event.relatedTarget))closeMenu(column);};
 pane.addEventListener('click',click,{signal});pane.addEventListener('input',input,{signal});pane.addEventListener('keydown',keydown,{signal});pane.addEventListener('submit',submit,{signal});pane.addEventListener('focusout',blur,{signal});
 // Choosing in the menu must not take the keyboard away from the field.
 pane.addEventListener('pointerdown',event=>{if(event.target.closest('.ch-menu'))event.preventDefault();},{signal});
 document.addEventListener('visibilitychange',()=>{if(!document.hidden&&(here||enabled))void refresh();},{signal});

 /** The topic, or the routines, over the whole area and back. The list of conversations stays. */
 function widen(next){wide=next;paint();}
 function closeThread(){const post=here.thread;go(channelRoute(here.id),{back:true});pane.querySelector(`[data-key="open-${CSS.escape(post)}"]`)?.focus({preventScroll:true});}
 function closeRoutines(){go(channelRoute(here.id),{back:true});pane.querySelector('[data-key="routines"]')?.focus({preventScroll:true});}
 const byMouse=()=>!!window.matchMedia?.('(pointer: fine)').matches;
 function go(route,{focus=false,...options}={}){onRoute(route,options);open(route);if(focus)focusThread();}
 function focusThread(){const {field,form,scroll}=columns.thread;(byMouse()&&!form.hidden?field:scroll).focus({preventScroll:true});}
 function open(route){
  const next=channelPlace(route);
  if(!next||here&&here.id===next.id&&here.thread===next.thread&&here.routine===next.routine)return;
  if(here?.id!==next.id){gone=false;settings='';made=null;makeProblem='';}
  removing='';here=next;
  // The first message of the thread is already on the screen of the channel.
  const root=next.thread&&room()?.posts.find(post=>post.id===next.thread);
  if(root&&!room().threads.has(next.thread))room().threads.set(next.thread,{root,posts:[],more:false,calls:[]});
  paint();void refresh();
  if(next.id==='novo'&&byMouse())pane.querySelector('#ch-name')?.focus({preventScroll:true});
 }
 return {
  open,
  active:()=>!!here,
  current:()=>here?.id||'',
  writable:()=>enabled?channels:[],
  /** Marks a message that has just come, for as long as the mark takes to fade. */
  arrived(id){fresh=id;landing=true;setTimeout(()=>{if(fresh===id){fresh='';landing=false;}},4000);},
  focus(){columns.room.scroll.focus({preventScroll:true});},
  close(){if(!here)return;here=null;files.close();beside.close();media.switchContext();wide=false;for(const column of Object.values(columns))column.place='';schedule();},
  enable(value){if(enabled===value)return;enabled=value;if(value&&!here)void refresh();else onChange();},
  update(next){people=next;if(here)paint();},
  /** The channels in the list, above the agents. */
  section({searchable,canCreate}){
   if(!enabled)return '';
   return `<div class="cv-agent cv-channels" role="group" aria-label="Channels" data-cv-group="#canais"><div class="cv-agent-top"><button type="button" class="cv-section" data-cv-fold="#canais" aria-expanded="true" aria-controls="cv-channels">Channels${icon('down')}<i class="cv-dot" role="img" aria-label="Um canal tem novidade" hidden></i></button>${canCreate?`<button type="button" class="cv-icon" data-channel="novo" aria-label="Novo canal" title="Novo canal">${icon('plus')}</button>`:''}</div><div class="cv-sessions is-channels" id="cv-channels">${channels.map(item=>`<button type="button" class="cv-row is-session${item.unread&&item.id!==here?.id?' is-news':''}" data-channel="${esc(item.id)}" data-news="${item.unread&&item.id!==here?.id}" data-history-search="${esc(searchable(item.name))}" aria-current="${item.id===here?.id?'page':'false'}" title="#${esc(item.name)}"><span class="cv-hash" aria-hidden="true">#</span><span class="cv-row-text"><strong>${esc(item.name)}</strong></span>${item.unread&&item.id!==here?.id?'<i class="cv-dot" role="img" aria-label="Novidade"></i>':''}</button>`).join('')||`<p class="cv-none">${canCreate?'Crie um canal para conversar com a equipe e os agentes.':'Nenhum canal ainda.'}</p>`}</div></div><h2 class="cv-section is-title">Agents</h2>`;
  },
  destroy(){disposed=true;clearTimeout(timer);routines.destroy();files.destroy();items.destroy();beside.destroy();media.destroy();events.abort();pane.innerHTML='';},
 };
}
