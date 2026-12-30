import {escapeHTML as esc,icon} from './ui.js';
import {refOf,workHash} from './work-cards.js';
import {adjustBody,adjustLimit,failureText,fieldTime,fromField,isWorking,readTaskWork,refusalText,taskSituation,taskWorkMarkup} from './task-work.js';

const ZONE='America/Sao_Paulo',EVERY=4000;
const REFUSED={invalid_work_action:'O agente não conseguiu registrar a tarefa. Peça de novo, com outras palavras.',operator_required:'Seu acesso permite apenas consultar tarefas.',work_revision_conflict:'A tarefa mudou enquanto o agente respondia. Peça de novo.',work_execution_active:'O agente já está trabalhando nesta tarefa.',work_execution_output_missing:'O agente respondeu sem o conteúdo da entrega. Peça de novo.'};
const BUTTON={run:'Executar agora',schedule:'Agendar',reschedule:'Mudar horário',follow:'Acompanhar',cancel:'Cancelar',see:'Ver entrega',approve:'Aprovar',adjust:'Pedir ajuste',retry:'Tentar de novo',why:'Ver o que houve',decide:'Ver pedido',open:'Ver tarefa'};
const LOOKS=new Set(['follow','see','why','decide','open']);
const FACE={ready:'document',approved:'check',done:'check',failed:'info',decision:'info',scheduled:'clock',cancelled:'close',refused:'info',todo:'list'};
const list=value=>Array.isArray(value)?value:[];
const keyOf=action=>action.work_id?'work:'+action.work_id:'result:'+action.result_id+':'+(action.action||'');
const valid=action=>action&&typeof action.result_id==='string'&&typeof action.state==='string';

/** Where each task is shown: after the message in which it was asked or, once there is a delivery, after the last message
 *  before it arrived. What waits for the person stays at the end. Answers a Map of task to message index, 'end' or 'hidden'. */
export function placeWork(actions,messages,{more=false}={}){
 const places=new Map(),said=list(messages);
 for(const action of list(actions).filter(valid)){
  const {item,delivery}=action;
  let at=said.findLastIndex(message=>message.role!=='user'&&message.run_id===action.result_id);
  const arrived=Date.parse(delivery?.created_at);
  if(arrived)at=Math.max(at,said.findLastIndex(message=>Date.parse(message.created_at)<=arrived));
  const waits=!!item&&(taskSituation(item,delivery).ends||isWorking(item)&&at<0);
  places.set(keyOf(action),waits?'end':at>=0?at:more?'hidden':'end');
 }
 return places;
}

/** One line for each task of a conversation: what it is, how it is going and what can be done now.
 *  The caller supplies the authenticated transport. With `onOpen` the details open beside the conversation; without it, under the line. */
export function createChatWorkActions({document:doc=document,request,onRefresh=()=>{},onOpen=null,renderText,onDrawn=()=>{},files=true}={}){
 const root=doc.createElement('div');root.className='chat-work-actions';
 const entries=new Map();let write=false,profiles=[],focus=null,timer=null,dead=false,place=()=>null;
 const nodes=()=>[...entries.values()].map(entry=>entry.node);
 function capture(){
  const el=doc.activeElement,node=el&&nodes().find(one=>one.contains(el));
  focus=node?{key:node.dataset.workKey,field:el.dataset.field,action:el.dataset.workAction||(el.dataset.taskOpen?'title':''),start:el.selectionStart,end:el.selectionEnd}:null;
 }
 function restore(){
  const node=entries.get(focus?.key)?.node;if(!node?.isConnected)return;
  const {field,action,start,end}=focus;focus=null;if(node.contains(doc.activeElement))return;
  // Whoever pressed a button that is gone goes on from the first one that took its place.
  const el=field?node.querySelector(`[data-field="${field}"]`):action==='title'?node.querySelector('.cwa-name'):node.querySelector(`[data-work-action="${action}"]:not(:disabled)`)||node.querySelector('.cwa-buttons button:not(:disabled)')||node.querySelector('.cwa-name');
  if(!el)return;el.focus({preventScroll:true});if(typeof start==='number'&&el.setSelectionRange&&el.type!=='datetime-local')el.setSelectionRange(start,end);
 }
 const nameOf=pid=>{const found=profiles.find(profile=>(profile.id||profile.profile)===pid);return found?.name||found?.display_name||pid;};
 const worker=entry=>entry.item.assignee_profile_id||entry.delivery?.profile_id||'';
 const responsible=item=>item.assignee_profile_id?nameOf(item.assignee_profile_id):item.assignee_name||item.assignee_user_name||'Pessoa responsável';
 const situation=entry=>taskSituation(entry.item,entry.delivery);
 function form(entry){
  const off=entry.busy||entry.pending?'disabled':'',back=entry.busy?'disabled':'';
  if(entry.form==='adjust')return `<form class="cwa-form" data-work-form="adjust"><label>O que mudar?<textarea data-field="note" rows="2" maxlength="${adjustLimit(worker(entry))}" ${off}>${esc(entry.note)}</textarea></label><div class="cwa-buttons"><button type="submit" class="is-strong" data-work-action="send-adjust" ${off}>Enviar para ${esc(nameOf(worker(entry)))}</button><button type="button" data-work-action="close-form" ${back}>Voltar</button></div></form>`;
  if(entry.form==='schedule')return `<form class="cwa-form" data-work-form="schedule"><label>Quando começar?<input type="datetime-local" data-field="when" value="${esc(entry.when)}" ${off}></label><div class="cwa-buttons"><button type="submit" class="is-strong" data-work-action="send-schedule" ${off}>Agendar</button><button type="button" data-work-action="close-form" ${back}>Voltar</button></div></form>`;
  return '';
 }
 function detail(entry){
  if(entry.why)return `<p class="cwa-why">${esc(failureText(entry.item))}</p>`;
  if(!entry.open)return '';
  const {item}=entry,work=entry.work;
  return `<div class="cwa-detail">${work?taskWorkMarkup(item,work,{renderText,files,decide:write}):`<p class="tw-note" role="status">${esc(entry.unread||'Abrindo…')}</p>`}${item.description?`<h4>Detalhes</h4><p class="cwa-text">${esc(item.description)}</p>`:''}${item.expected_delivery?`<h4>Entrega esperada</h4><p class="cwa-text">${esc(item.expected_delivery)}</p>`:''}<a class="cwa-full" href="${workHash('task',item.id)}">Abrir no Work</a></div>`;
 }
 /** With the delivery open under the line, only the version on the screen can be approved or sent back. */
 const unseen=(entry,name)=>entry.open&&['approve','adjust'].includes(name)&&behind(entry);
 function markup(entry){
  const {item}=entry;
  if(!item){const reason=REFUSED[entry.action.error]||'Não deu para registrar a tarefa. Peça de novo.';return `<div class="cwa-row is-refused"><span class="cwa-face" aria-hidden="true">${icon(FACE.refused)}</span><div class="cwa-text"><strong>Tarefa não registrada</strong><small>${esc(reason)}</small></div></div>`;}
  const now=situation(entry),ref=refOf('task',item.id),can=write&&Number.isInteger(item.revision);
  const buttons=entry.form?[]:now.buttons.filter(name=>LOOKS.has(name)||can);
  return `<div class="cwa-row is-${now.key}"><span class="cwa-face" aria-hidden="true">${now.key==='running'?'<i class="cwa-turn"></i>':icon(FACE[now.key])}</span><div class="cwa-text"><button type="button" class="cwa-name" data-task-open="${esc(ref)}" title="${esc(item.title||'Tarefa')}">${esc(item.title||'Tarefa')}</button><small><span class="cwa-state">${esc(now.label)}</span> · ${esc(responsible(item))}</small></div>${buttons.length?`<div class="cwa-buttons">${buttons.map((name,index)=>`<button type="button" class="${now.lead&&!index&&name!=='why'?'is-strong':''}" data-work-action="${name}" ${name==='why'?`aria-expanded="${!!entry.why}"`:!onOpen&&LOOKS.has(name)?`aria-expanded="${!!entry.open}"`:''} ${entry.busy||entry.pending&&!LOOKS.has(name)||unseen(entry,name)?'disabled':''}>${entry.open&&name!=='why'&&LOOKS.has(name)?'Fechar':BUTTON[name]}</button>`).join('')}</div>`:''}</div>${form(entry)}${detail(entry)}${entry.error?`<p class="cwa-error" role="alert"><span>${esc(entry.error)}</span>${entry.pending?`<button type="button" data-work-action="again" ${entry.busy?'disabled':''}>Tentar de novo</button>`:''}</p>`:''}`;
 }
 /** Every line keeps its element; only what changed is written again, so a text being typed is never touched. */
 function draw(entry){
  const html=markup(entry);if(entry.html===html)return;
  // The field already holds what was typed: the same form is not drawn again only because its text grew.
  entry.html=html;const held=entry.node.contains(doc.activeElement);if(held)capture();
  entry.node.innerHTML=html;entry.node.setAttribute('aria-busy',String(!!entry.busy));if(held)restore();
 }
 /** What is open under the line is not yet the delivery the conversation knows, or is already a newer one. */
 const behind=entry=>!!entry.delivery&&entry.work?.delivery?.id!==entry.delivery.id;
 const watched=entry=>entry.visible&&entry.open&&entry.item&&(isWorking(entry.item)||behind(entry));
 function follow(){
  clearTimeout(timer);if(dead)return;
  if([...entries.values()].some(watched))timer=setTimeout(()=>{if(!doc.hidden)for(const entry of entries.values())if(watched(entry))void look(entry);follow();},EVERY);
 }
 /** Reads the delivery and the steps for the details under the line. */
 async function look(entry){
  const mine=entry.reading=(entry.reading||0)+1;
  try{const work=await readTaskWork(request,entry.item);if(dead||mine!==entry.reading)return;entry.work=work;entry.unread='';if(entry.open&&Number(work.delivery?.version)>Number(entry.delivery?.version||0))onRefresh();}
  catch{if(dead||mine!==entry.reading)return;entry.unread='Não deu para abrir agora. Feche e tente de novo.';}
  draw(entry);if(entry.open){onDrawn();if(entry.first){entry.first=false;reveal(entry);}}
 }
 function show(entry,button){
  if(onOpen){onOpen(refOf('task',entry.item.id),button);return;}
  entry.open=!entry.open;entry.why=false;if(entry.open){entry.unread='';entry.first=true;void look(entry);}draw(entry);if(entry.open)reveal(entry);follow();
 }
 /** What opened under the line comes into sight. */
 const reveal=entry=>entry.node.scrollIntoView?.({block:'nearest'});
 const SURE=[400,401,403,404,409,422];
 /** One request at a time for a task. Without an answer the same request is sent again, never a second one. */
 async function send(entry,kind,payload){
  if(entry.busy||!write)return;
  if(!entry.pending)entry.pending={kind,payload:{...payload,work_id:entry.item.id,body:{...payload.body,idempotency_key:globalThis.crypto.randomUUID()}}};
  const sent=entry.pending;entry.busy=true;entry.error='';draw(entry);
  try{
   const result=await request(sent.kind,sent.payload);if(!result?.item)throw Error('no confirmation');
   if(Number(result.item.revision)>=Number(entry.item.revision||0))entry.item={...result.item,assignee_name:result.item.assignee_name??(result.item.assignee_user_id===entry.item.assignee_user_id?entry.item.assignee_name:undefined)};
   if(sent.kind==='work_approve')entry.delivery={...entry.delivery,approved:true,approved_by_you:true,can_approve:false,can_adjust:false};
   if(sent.kind==='work_comment')entry.note='';
   entry.pending=null;entry.form='';entry.why=false;entry.error='';if(entry.open)void look(entry);follow();onRefresh();
  }catch(error){
   if(SURE.includes(error?.status)){entry.pending=null;entry.error=refusalText(error);onRefresh();}
   else entry.error='Não deu para confirmar.';
  }finally{entry.busy=false;if(!dead)draw(entry);}
 }
 const execute=(entry,body)=>send(entry,'work_execute',{body:{...body,expected_revision:entry.item.revision}});
 const adjust=(entry,text,profile)=>send(entry,'work_comment',{body:{...(typeof text==='string'?adjustBody(text,profile,entry.delivery.id):text),expected_revision:entry.item.revision}});
 function act(entry,name,button){
  if(name==='again'){if(entry.pending)void send(entry,entry.pending.kind,entry.pending.payload);return;}
  if(name==='run')void execute(entry,{action:'run_now',timezone:ZONE});
  else if(name==='retry'){const before=entry.delivery?.adjustment;if(before)void adjust(entry,{text:before.text,mentions:[before.profile_id],delivery_id:entry.delivery.id});else void execute(entry,{action:'run_now',timezone:ZONE});}
  else if(name==='cancel')void execute(entry,{action:'cancel'});
  else if(name==='approve')void send(entry,'work_approve',{delivery_id:entry.delivery.id,body:{expected_revision:entry.item.revision}});
  else if(name==='why'){entry.why=!entry.why;entry.open=false;draw(entry);if(entry.why)reveal(entry);}
  else if(name==='adjust'||name==='schedule'||name==='reschedule'){
   entry.form=name==='adjust'?'adjust':'schedule';entry.error='';entry.why=false;
   if(name!=='adjust'&&!(Date.parse(fromField(entry.when))>Date.now()))entry.when=fieldTime(name==='reschedule'?entry.item.execution.execute_at:Date.now()+36e5);
   draw(entry);entry.node.querySelector('[data-field]')?.focus({preventScroll:true});reveal(entry);
  }
  else if(name==='close-form'){entry.form='';if(!entry.pending)entry.error='';draw(entry);entry.node.querySelector('.cwa-buttons button')?.focus({preventScroll:true});}
  else if(LOOKS.has(name))show(entry,button);
 }
 async function decide(entry,choice){
  const run=entry.work?.run;if(entry.busy||!write||!run?.approval)return;entry.busy=true;entry.error='';draw(entry);
  try{await request('approval',{run_id:run.id,request_id:run.approval.request_id,choice});onRefresh();}
  catch(error){entry.error=error?.message||'Não deu para enviar a decisão. Tente de novo.';}
  finally{entry.busy=false;if(!dead){draw(entry);void look(entry);}}
 }
 function listen(entry){
  const {node}=entry;
  node.addEventListener('input',event=>{const {field}=event.target.dataset;if(field){entry[field]=event.target.value;entry.html=markup(entry);}});
  node.addEventListener('click',event=>{
   const decision=event.target.closest('[data-task-decision]');if(decision){void decide(entry,decision.dataset.taskDecision);return;}
   const button=event.target.closest('[data-work-action],[data-task-open]');if(!button||button.disabled||button.type==='submit')return;
   if(button.dataset.taskOpen)show(entry,button);else act(entry,button.dataset.workAction,button);
  });
  // The conversation has a form of its own above this one.
  node.addEventListener('submit',event=>{
   event.preventDefault();event.stopPropagation();if(entry.busy||entry.pending)return;
   if(entry.form==='adjust'){const text=entry.note.trim();if(!text){entry.error='Escreva o que precisa mudar.';draw(entry);node.querySelector('[data-field]')?.focus();return;}void adjust(entry,text,worker(entry));return;}
   const when=fromField(entry.when);if(!when||Date.parse(when)<Date.now()){entry.error='Escolha um dia e uma hora que ainda não passaram.';draw(entry);node.querySelector('[data-field]')?.focus();return;}
   void execute(entry,{action:'schedule',timezone:ZONE,execute_at:when});
  });
  node.addEventListener('keydown',event=>{if(event.key==='Escape'&&entry.form&&!entry.busy){event.preventDefault();event.stopPropagation();act(entry,'close-form');}});
 }
 function put(){
  let last=null;
  for(const entry of entries.values()){
   const spot=entry.visible?place(entry.key):false;
   if(spot===false){entry.node.remove();continue;}
   const target=spot||root;if(entry.node.parentElement!==target)target.append(entry.node);
   else if(target===root&&last&&last.nextElementSibling!==entry.node)last.after(entry.node);
   if(target===root)last=entry.node;
  }
  root.hidden=!root.childElementCount;
 }
 return {root,prepare:capture,
  attach(host){if(host&&root.parentElement!==host)host.append(root);restore();},
  /** `where` answers the place of a task inside the conversation: an element, null for the end or false for nowhere. */
  update(actions,{canWrite=false,availableProfiles=[],where=()=>null}={}){
   write=canWrite;profiles=availableProfiles;place=where;
   for(const entry of entries.values())entry.visible=false;
   for(const action of list(actions).filter(valid)){
    const key=keyOf(action);let entry=entries.get(key);
    if(!entry){entry={key,action,item:null,delivery:null,node:doc.createElement('article'),html:'',note:'',when:'',form:'',error:''};entry.node.className='cwa-card';entry.node.dataset.workKey=key;entries.set(key,entry);listen(entry);}
    entry.visible=true;entry.action=action;
    if(action.item&&(!entry.item||Number(action.item.revision)>=Number(entry.item.revision))){
     const before=entry.item&&situation(entry).key,version=entry.delivery?.id;entry.item=action.item;entry.delivery=action.delivery||null;
     if(before===situation(entry).key&&version!==entry.delivery?.id&&entry.open)void look(entry);
     if(before&&before!==situation(entry).key){entry.why=false;if(entry.open)void look(entry);if(entry.form&&!entry.busy&&!entry.pending&&!situation(entry).buttons.some(name=>name===entry.form||entry.form==='schedule'&&name==='reschedule'))entry.form='';}
    }
   }
   put();for(const entry of entries.values())if(entry.visible)draw(entry);
   restore();focus=null;follow();
  },
  /** The files of a delivery open under its line are read through their task. */
  filesOf(id){for(const entry of entries.values()){const files=list(entry.work?.delivery?.attachments);if(files.some(file=>file.id===id))return {work_id:entry.item.id,list:files};}return null;},
  destroy(){dead=true;clearTimeout(timer);for(const node of nodes())node.remove();root.remove();entries.clear();}};
}
