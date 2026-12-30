import {escapeHTML as esc,icon} from './ui.js';
import {expandIcon,expandLabel,grip} from './side-panel.js';
import {adjustBody,adjustLimit,isWorking,readTaskWork,refusalText,taskSituation,taskWorkMarkup} from './task-work.js';
import {WORK_NAME,WORK_STATUS,dueText,refOf,splitRef,statusMark,workHash} from './work-cards.js';

const PAGE='.wb-body [contenteditable="true"],.wb-body :is(input,textarea,select),dialog,[role="dialog"],[role="menu"],details[open]';
const BACK='<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m14 5-7 7 7 7"/></svg>';
const OPEN='Abrir no Work';

/** A task, a page or a database open beside the conversation, where files also open. Pages and databases are the real ones:
 *  the same editor, the same saving and the same care when two people change them. `scope()` gives what they need to talk to the server. */
export function createWorkBeside(host,{ask,cards,scope,renderText,canEdit=()=>false,context=()=>'',onOpen=()=>{},stage=null,decide=()=>false,onChanged=()=>{},onDrawn=()=>{}}){
 let pane=null,item=null,trail=[],focused=false,loadedContext='',invoker=null,dead=false,ticket=0,reads=0;
 let pages=null,pagesHost=null,task=null,closing=false,busy=false,problem='',operation=null,seen=0,stuck=false,barred=false;
 let work=null,cameTo='',adjusting=false,pulse=null;
 const drawn=new WeakMap();
 /** What was being written about a task that is not closed yet. It waits while the person looks at something else. */
 const outcomes=new Map(),notes=new Map();
 /** The files of the deliveries seen here, with the task that lets each one be read. */
 const reach=new Map();
 const filesOf=id=>reach.get(id)||null;
 const put=(selector,html)=>{const part=pane.querySelector(selector);if(drawn.get(part)===html)return;const active=document.activeElement,held=part.contains(active)?active.dataset?.workBeside:'';part.innerHTML=html;drawn.set(part,html);if(held)part.querySelector(`[data-work-beside="${held}"]`)?.focus({preventScroll:true});};
 const current=()=>item?refOf(item.kind,item.id):'';
 const cardOf=ref=>ref&&host.querySelector(`[data-work-open="${CSS.escape(ref)}"],[data-task-open="${CSS.escape(ref)}"],[data-work-ref="${CSS.escape(ref)}"]`);
 const hub=()=>stage?stage.hub:host.querySelector('.oa-hub');

 /* Pages and databases keep one mount while the conversation lives, so that what is still being saved is never cut short. */
 function mounted(){
  if(pages)return Promise.resolve(pages);
  const work=scope();let catalog={};
  const known=Promise.resolve().then(()=>work.request('?limit=1')).then(result=>{catalog=result||{};}).catch(()=>{});
  const list=name=>Array.isArray(catalog[name])?catalog[name]:[];
  pagesHost=document.createElement('div');
  return import('./workspace-pages.js').then(({mountWorkspacePages})=>{
   if(dead||pages)return pages;
   pages=mountWorkspacePages(pagesHost,{...work,beside:true,
    loadEditor:async()=>{await known;return work.loadEditor?work.loadEditor():import('./vendor/task-page-editor.js');},
    listViews:()=>list('views').map(({id,name,layout})=>({id,name,layout})),properties:()=>list('property_definitions'),projects:()=>list('projects'),
    projectName:id=>list('projects').find(project=>project.id===id)?.name,assigneeName:row=>cards.personName(row),
    onNavigate:({kind,id})=>{if(id&&kind!=='tasks')follow(kind,id);else if(item?.kind==='page')close(true);},onOpenTask:id=>open(refOf('task',id),null,{deeper:true}),
    onChanged:()=>cards.sync({now:true})});
   return pages;
  });
 }
 /** The page itself went to another one: the panel follows, and "Voltar" returns. */
 function follow(kind,id){if(!item||item.kind===kind&&item.id===id)return;trail.push(item);item={kind,id};sync();cards.sync();}
 function rest(){if(pages){pages.setVisible(false);pages.show({kind:'home'});}}

 function close(restoreFocus=false){
  if(!item)return;
  clearTimeout(pulse);ticket++;item=null;trail=[];focused=false;task=null;work=null;adjusting=false;closing=false;problem='';operation=null;rest();
  pane?.remove();pane=null;hub()?.classList.remove('has-file-document','is-file-focused');
  cards.sync();stage?.onClose();
  if(restoreFocus){const ref=invoker?.dataset.workOpen||invoker?.dataset.workRef||cameTo;(invoker?.isConnected?invoker:cardOf(ref)||host.querySelector('[name="work-prompt"],.ch-compose textarea'))?.focus({preventScroll:true});}
 }
 async function open(ref,button=null,{deeper=false,complete=false}={}){
  if(ref===current()&&!complete){close(true);return;}
  const fresh=!item,mine=++ticket,next=splitRef(ref);
  if(deeper&&item)trail.push(item);else if(!deeper)trail=[];
  if(button){invoker=button;cameTo=ref;}
  if(ref!==current()){task=null;work=null;operation=null;problem='';}
  item=next;closing=complete;adjusting=false;loadedContext=context();
  if(fresh)onOpen();
  if(dead||!item)return;
  sync();if(!pane)return;
  if(fresh){pane.classList.add('is-opening');if(!complete)pane.querySelector('[data-work-beside="close"]').focus({preventScroll:true});}
  cards.sync();
  // The conversation gets narrower and its text grows: the card that was touched stays in sight.
  if(fresh)cardOf(ref)?.scrollIntoView?.({block:'nearest'});
  if(next.kind==='task'){rest();await load();}
  else await show(mine);
  if(complete)pane?.querySelector('.wb-outcome')?.focus({preventScroll:true});
 }
 async function show(mine){
  const {kind,id}=item;stuck=false;
  try{
   const view=await mounted();if(dead||mine!==ticket||!view||!pane)return;
   const body=pane.querySelector('.wb-body');if(pagesHost.parentElement!==body)body.replaceChildren(pagesHost);
   drawn.delete(body);view.setVisible(true);
   view.show({kind,id});
  }catch{if(mine!==ticket||!pane)return;stuck=true;put('.wb-body','<p class="oa-file-notice" role="alert">Não deu para abrir agora. Feche e tente de novo.</p>');}
 }

 /* A task is read, reviewed and closed here; everything else about it is in the workspace. */
 async function load(){
  // Of two readings at once only the last one counts, whichever answers first.
  const mine=ticket,turn=++reads,{id}=item,late=()=>dead||mine!==ticket||turn!==reads;let fresh=null;
  try{
   const result=await ask('work_get',{work_id:id});if(late())return;task=result?.item||null;seen=task?.revision||0;
   // What the task is appears at once; the delivery and the steps follow.
   if(!work)sync();
   if(task){fresh=await readTaskWork(ask,task).catch(()=>work||{delivery:null,run:null,unread:true});if(late())return;}
   if(fresh){work=fresh;for(const file of fresh.delivery?.attachments||[])reach.set(file.id,{work_id:id,list:fresh.delivery.attachments});}
  }
  catch(error){if(late())return;if(!task||[401,403,404].includes(error?.status)){task=null;problem=error?.status===404?'Esta tarefa não está mais disponível.':'Não deu para abrir a tarefa agora. Feche e tente de novo.';}}
  // The work began: the change was taken, even when its answer was lost.
  if(adjusting&&isWorking(task)){adjusting=false;problem='';if(operation){operation=null;notes.delete(refOf('task',id));}}
  sync();if(fresh)onDrawn();
  clearTimeout(pulse);if(isWorking(task)||task&&work?.unread)pulse=setTimeout(function again(){if(dead||mine!==ticket)return;if(document.hidden||busy)pulse=setTimeout(again,4000);else void load();},4000);
 }
 async function change(id,revision,values){
  const same=JSON.stringify([id,values,revision]);if(operation?.same!==same)operation={same,key:crypto.randomUUID()};
  const result=await ask('work_update',{work_id:id,body:{...values,expected_revision:revision,idempotency_key:operation.key}});operation=null;return result;
 }
 const reason=refusalText;
 async function save(values){
  if(busy||!task)return;
  busy=true;problem='';const mine=ticket,{id}=task;sync();
  try{await change(id,task.revision,values);if(mine===ticket){closing=false;}if(values.outcome)outcomes.delete(refOf('task',id));}
  catch(error){if(mine===ticket)problem=reason(error);}
  finally{busy=false;}
  if(dead)return;
  if(mine===ticket&&item)await load();
  cards.sync({now:true});onChanged();
 }
 /** Approving, asking for a change, starting again or stopping: the same request is repeated until the server answers it. */
 async function act(kind,payload,mark=null){
  if(busy||!task)return;
  const mine=ticket,{id}=task,same=JSON.stringify([kind,id,mark||[payload,task.revision]]);
  if(operation?.same!==same)operation={same,request:{...payload,work_id:id,body:{...payload.body,expected_revision:task.revision,idempotency_key:crypto.randomUUID()}}};
  busy=true;problem='';sync();
  try{
   await ask(kind,operation.request);
   operation=null;if(kind==='work_comment')notes.delete(refOf('task',id));if(mine===ticket)adjusting=false;
  }catch(error){if([400,401,403,404,409,422].includes(error?.status))operation=null;if(mine===ticket)problem=reason(error);}
  finally{busy=false;}
  if(dead)return;
  if(mine===ticket&&item)await load();
  cards.sync({now:true});onChanged();
 }
 const worker=()=>task.assignee_profile_id||work?.delivery?.profile_id||'';
 const workerName=()=>cards.agentName(worker());
 function sendNote(){const text=(notes.get(current())||'').trim();if(text&&work?.delivery)void act('work_comment',{body:adjustBody(text,worker(),work.delivery.id)},text);}
 async function answer(choice){
  const run=work?.run;if(busy||!run?.approval)return;const mine=ticket;busy=true;problem='';sync();
  try{await ask('approval',{run_id:run.id,request_id:run.approval.request_id,choice});}catch(error){if(mine===ticket)problem=reason(error);}
  finally{busy=false;}
  if(dead)return;if(mine===ticket&&item)await load();onChanged();
 }
 const needsOutcome=()=>!!task&&!task.outcome&&!task.result_id;
 function setStatus(status){if(status===task?.status)return;if(status==='completed'&&needsOutcome()){closing=true;sync();pane.querySelector('.wb-outcome')?.focus({preventScroll:true});return;}void save({status});}
 /** The tick of a card: it closes the task there, or asks here what was done. */
 async function tick(ref,button){
  const card=cards.get(ref);if(!card||busy)return;
  if(card.status!=='completed'&&card.needs_outcome){await open(ref,button,{complete:true});return;}
  busy=true;let failed='';
  try{await change(card.id,card.revision,{status:card.status==='completed'?'todo':'completed'});}
  catch(error){failed=reason(error);}
  finally{busy=false;}
  if(dead)return;
  if(failed&&ref!==current())await open(ref,button);
  if(ref===current()){problem=failed;await load();}
  cards.sync({now:true});
 }
 function taskMarkup(){
  if(!task)return `<p class="oa-file-notice" role="status">${esc(problem||'Abrindo a tarefa…')}</p>`;
  const due=dueText(task.due_at,['completed','cancelled'].includes(task.status)),who=cards.get(current()),edit=canEdit();
  return `<article class="wb-task"><h3 class="wb-title">${esc(task.title)}</h3><dl><dt>Situação</dt><dd>${edit?`<label class="wb-status is-${esc(task.status)}"><span class="oa-sr-only">Situação</span><select data-work-beside="status">${Object.entries(WORK_STATUS).map(([key,label])=>`<option value="${key}" ${key===task.status?'selected':''}>${label}</option>`).join('')}</select></label>`:statusMark(task.status)}</dd><dt>Responsável</dt><dd>${esc(who&&!who.unavailable?cards.personName(who):'')}</dd><dt>Prazo</dt><dd${due?.late?' class="is-late"':''}>${esc(due?.text||'Sem prazo')}</dd></dl>${work?.unread?'<p class="tw-note" role="status">Não deu para ler a entrega agora. Tentando de novo…</p>':work?taskWorkMarkup(task,work,{renderText,decide:decide()}):''}${task.description?`<h4>Detalhes</h4><div class="wb-text cv-said">${renderText(task.description)}</div>`:''}${task.expected_delivery?`<h4>Entrega esperada</h4><div class="wb-text cv-said">${renderText(task.expected_delivery)}</div>`:''}${task.outcome&&!work?.delivery&&!work?.unread&&!isWorking(task)?`<h4>O que foi realizado</h4><div class="wb-text cv-said">${renderText(task.outcome)}</div>`:''}</article>`;
 }
 /** The field where the person writes the result is drawn once: a reading must not touch it. */
 function footer(){
  const foot=pane.querySelector('.wb-foot');
  foot.hidden=!task||!work||work.unread||!canEdit();
  if(foot.hidden)return;
  const now=taskSituation(task,work?.delivery).key,agent=!!task.assignee_profile_id;
  const mode=closing?'form':task.status==='completed'?'reopen':task.status==='cancelled'?'none':adjusting&&work?.delivery?.can_adjust?'adjust':['running','scheduled','decision'].includes(now)?'working':now==='failed'&&agent&&!work?.delivery?'again':work?.delivery?.can_approve?'review':'complete';
  if(foot.dataset.mode!==mode){
   const held=foot.contains(document.activeElement);foot.dataset.mode=mode;
   foot.innerHTML=mode==='adjust'?`<form class="wb-close" data-form="adjust"><label>O que mudar?<textarea class="wb-note" rows="3" maxlength="${adjustLimit(worker())}" required></textarea></label><p class="wb-problem" role="alert"></p><div><button type="submit" class="wb-button is-strong">Enviar para ${esc(workerName())}</button><button type="button" class="wb-button" data-work-beside="cancel">Voltar</button></div></form>`
    :mode==='review'||mode==='again'||mode==='working'?`<p class="wb-problem" role="alert"></p>${mode==='review'?'<button type="button" class="wb-button is-strong" data-work-beside="approve">Aprovar</button><button type="button" class="wb-button" data-work-beside="adjust">Pedir ajuste</button>':mode==='again'?'<button type="button" class="wb-button is-strong" data-work-beside="again">Tentar de novo</button>':'<button type="button" class="wb-button" data-work-beside="stop">Cancelar execução</button>'}`
    :mode==='form'?'<form class="wb-close"><label>O que foi realizado?<textarea class="wb-outcome" rows="3" maxlength="8000" required></textarea></label><p class="wb-problem" role="alert"></p><div><button type="submit" class="wb-button is-strong">Registrar conclusão</button><button type="button" class="wb-button" data-work-beside="cancel">Cancelar</button></div></form>'
    :`<p class="wb-problem" role="alert"></p>${mode==='none'?'':`<button type="button" class="wb-button ${mode==='complete'?'is-strong':''}" data-work-beside="${mode}">${mode==='complete'?'Concluir tarefa':'Reabrir tarefa'}</button>`}`;
   if(mode==='form')foot.querySelector('.wb-outcome').value=outcomes.get(current())||'';
   if(mode==='adjust')foot.querySelector('.wb-note').value=notes.get(current())||'';
   // Whoever was using these buttons goes on from the ones that took their place.
   if(held)(foot.querySelector('.wb-outcome,.wb-note,button')||pane.querySelector('.wb-body')).focus({preventScroll:true});
  }
  foot.querySelector('.wb-problem').textContent=problem;foot.hidden=mode==='none'&&!problem;
  foot.setAttribute('aria-busy',String(busy));
 }
 function sync(){
  if(dead||!item)return;
  if(loadedContext!==context()){close();return;}
  const box=hub(),container=stage?box:host.querySelector('.oa-workspace');if(!box||!container)return;
  const {kind,id}=item,card=cards.get(current()),off=card?.unavailable,wide=stage?stage.wide():focused,from=trail.length?{icon:BACK,always:true,label:'Voltar'}:stage?.from();
  if(!pane){
   pane=document.createElement('section');pane.className=`oa-file-document wb-pane${stage?' ch-thread':''}`;
   pane.innerHTML=`${grip}<header class="oa-file-head"></header><div class="wb-body" tabindex="-1"></div><footer class="wb-foot" hidden></footer>`;
  }
  pane.setAttribute('aria-label',WORK_NAME[kind]);pane.dataset.kind=kind;
  box.classList.add('has-file-document');box.classList.toggle('is-file-focused',wide);
  const title=kind==='database'&&card&&!off?card.title:WORK_NAME[kind],detail=off||!card?'Work':kind==='task'?card.project||'Work':kind==='page'?card.path?.join(' / ')||'Work':'Base de dados, '+(card.total===1?'1 registro':card.total+' registros');
  put('.oa-file-head',`${from?`<button type="button" class="cv-icon wb-back ${from.always?'':'ch-back'}" data-work-beside="back" aria-label="${from.label}" title="${from.label}">${from.icon}</button>`:''}<div><h2>${esc(title)}</h2><p>${esc(detail)}</p></div>${off?'':`<a class="cv-icon" data-work-beside="full" href="${workHash(kind,id)}" aria-label="${OPEN}" title="${OPEN}">${icon('external')}</a>`}<button type="button" class="cv-icon oa-file-expand" data-work-beside="focus" aria-pressed="${wide}" aria-label="${expandLabel(wide,stage?.name)}" title="${expandLabel(wide,stage?.name)}">${expandIcon(wide)}</button><button type="button" class="cv-icon${stage?' ch-close':''}" data-work-beside="close" aria-label="Fechar" title="Fechar">${icon('close')}</button>`);
  if(kind==='task'){
   put('.wb-body',taskMarkup());footer();
   // Somebody else changed the task: it is read again, but never under the person's hand.
   if(task&&card?.revision>seen&&!busy&&!closing){seen=card.revision;void load();}
  }else{
   pane.querySelector('.wb-foot').hidden=true;
   if(off){barred=true;rest();put('.wb-body',`<p class="oa-file-notice" role="status">${off==='missing'?'Este item não está mais disponível.':off==='trashed'?'Este item está na lixeira. Quem edita pode restaurá-lo no Work.':'Este item é restrito. Peça acesso a quem enviou.'}</p>`);}
   else if(barred){barred=false;put('.wb-body','');void show(ticket);}
   else if(!stuck&&pagesHost?.parentElement!==pane.querySelector('.wb-body'))put('.wb-body','<p class="oa-file-notice" role="status">Abrindo…</p>');
  }
  if(pane.parentElement!==container)container.append(pane);
 }
 function expand(){if(stage)stage.widen(!stage.wide());else{focused=!focused;sync();}}
 function back(){
  const before=trail.pop();if(!before){close(true);return;}
  const mine=++ticket;clearTimeout(pulse);item=before;task=null;work=null;adjusting=false;closing=false;problem='';sync();cards.sync();
  if(before.kind==='task'){rest();void load();}else void show(mine);
 }
 const click=event=>{
  if(!pane?.contains(event.target))return;
  const choice=event.target.closest('[data-task-decision]');if(choice){void answer(choice.dataset.taskDecision);return;}
  const button=event.target.closest('[data-work-beside]');if(!button||button.tagName==='SELECT')return;
  const what=button.dataset.workBeside;
  if(what==='back')back();
  else if(what==='close'){close(true);stage?.leave();}
  else if(what==='focus')expand();
  else if(what==='complete')setStatus('completed');
  else if(what==='reopen')void save({status:'todo'});
  else if(what==='cancel')leaveForm();
  else if(what==='approve')void act('work_approve',{delivery_id:work.delivery.id,body:{}});
  else if(what==='adjust'){adjusting=true;problem='';sync();pane.querySelector('.wb-note')?.focus({preventScroll:true});}
  else if(what==='again')void act('work_execute',{body:{action:'run_now',timezone:'America/Sao_Paulo'}});
  else if(what==='stop')void act('work_execute',{body:{action:'cancel'}});
 };
 function leaveForm(){const from=adjusting?'adjust':'complete';closing=false;adjusting=false;problem='';sync();pane.querySelector(`[data-work-beside="${from}"]`)?.focus({preventScroll:true});}
 const input=event=>{if(pane?.contains(event.target)&&event.target.matches('.wb-outcome'))outcomes.set(current(),event.target.value);else if(pane?.contains(event.target)&&event.target.matches('.wb-note'))notes.set(current(),event.target.value);};
 const choose=event=>{if(pane?.contains(event.target)&&event.target.dataset.workBeside==='status'){const wanted=event.target.value;event.target.value=task.status;setStatus(wanted);}};
 const submit=event=>{if(!pane?.contains(event.target)||!event.target.matches('.wb-close'))return;event.preventDefault();if(event.target.dataset.form==='adjust'){sendNote();return;}const text=(outcomes.get(current())||'').trim();if(text)void save({status:'completed',outcome:text});};
 const keydown=event=>{
  if(!item||event.key!=='Escape'||host.querySelector('.oa-pick-panel,.ch-menu,.wc-menu'))return;
  if(event.target.closest('.cwa-form')||pane?.contains(event.target)&&event.target.closest(PAGE))return;
  event.preventDefault();event.stopPropagation();
  if(event.target.matches('.wb-outcome,.wb-note')){if(!busy)leaveForm();return;}
  if(stage?stage.wide():focused)expand();else close(true);
 };
 host.addEventListener('click',click);host.addEventListener('input',input);host.addEventListener('change',choose);host.addEventListener('submit',submit);host.addEventListener('keydown',keydown,true);
 return {open,close,sync,tick,current,filesOf,isOpen:()=>!!item,destroy(){
  dead=true;clearTimeout(pulse);ticket++;item=null;pages?.setVisible(false);pages?.destroy();pages=null;pane?.remove();pane=null;
  host.removeEventListener('click',click);host.removeEventListener('input',input);host.removeEventListener('change',choose);host.removeEventListener('submit',submit);host.removeEventListener('keydown',keydown,true);
 }};
}
