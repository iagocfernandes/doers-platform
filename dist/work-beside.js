import {escapeHTML as esc,icon} from './ui.js';
import {expandIcon,expandLabel,grip} from './side-panel.js';
import {WORK_NAME,WORK_STATUS,dueText,refOf,splitRef,statusMark,workHash} from './work-cards.js';

const PAGE='.wb-body [contenteditable="true"],.wb-body :is(input,textarea,select),dialog,[role="dialog"],[role="menu"],details[open]';
const BACK='<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m14 5-7 7 7 7"/></svg>';
const OPEN='Abrir no Espaço de trabalho';

/** A task, a page or a database open beside the conversation, where files also open. Pages and databases are the real ones:
 *  the same editor, the same saving and the same care when two people change them. `scope()` gives what they need to talk to the server. */
export function createWorkBeside(host,{ask,cards,scope,renderText,canEdit=()=>false,context=()=>'',onOpen=()=>{},stage=null}){
 let pane=null,item=null,trail=[],focused=false,loadedContext='',invoker=null,dead=false,ticket=0;
 let pages=null,pagesHost=null,task=null,closing=false,busy=false,problem='',operation=null,seen=0,stuck=false,barred=false;
 const drawn=new WeakMap();
 /** What was being written about a task that is not closed yet. It waits while the person looks at something else. */
 const outcomes=new Map();
 const put=(selector,html)=>{const part=pane.querySelector(selector);if(drawn.get(part)===html)return;const active=document.activeElement,held=part.contains(active)?active.dataset?.workBeside:'';part.innerHTML=html;drawn.set(part,html);if(held)part.querySelector(`[data-work-beside="${held}"]`)?.focus({preventScroll:true});};
 const current=()=>item?refOf(item.kind,item.id):'';
 const cardOf=ref=>ref&&host.querySelector(`[data-work-open="${CSS.escape(ref)}"],[data-work-ref="${CSS.escape(ref)}"]`);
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
    onNavigate:id=>{if(id)follow('page',id);else if(item?.kind==='page')close(true);},onOpenDatabase:id=>follow('database',id),onOpenTask:id=>open(refOf('task',id),null,{deeper:true}),
    onChanged:()=>cards.sync({now:true})});
   return pages;
  });
 }
 /** The page itself went to another one: the panel follows, and "Voltar" returns. */
 function follow(kind,id){if(!item||item.kind===kind&&item.id===id)return;trail.push(item);item={kind,id};sync();cards.sync();}
 function rest(){if(pages){pages.setVisible(false);pages.openPage(null);}}

 function close(restoreFocus=false){
  if(!item)return;
  ticket++;item=null;trail=[];focused=false;task=null;closing=false;problem='';operation=null;rest();
  pane?.remove();pane=null;hub()?.classList.remove('has-file-document','is-file-focused');
  cards.sync();stage?.onClose();
  if(restoreFocus){const ref=invoker?.dataset.workOpen||invoker?.dataset.workRef||'';(invoker?.isConnected?invoker:cardOf(ref)||host.querySelector('[name="work-prompt"],.ch-compose textarea'))?.focus({preventScroll:true});}
 }
 async function open(ref,button=null,{deeper=false,complete=false}={}){
  if(ref===current()&&!complete){close(true);return;}
  const fresh=!item,mine=++ticket,next=splitRef(ref);
  if(deeper&&item)trail.push(item);else if(!deeper)trail=[];
  if(button)invoker=button;
  if(ref!==current()){task=null;operation=null;problem='';}
  item=next;closing=complete;loadedContext=context();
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
   if(kind==='page')view.openPage(id);else view.openDatabase(id);
  }catch{if(mine!==ticket||!pane)return;stuck=true;put('.wb-body','<p class="oa-file-notice" role="alert">Não deu para abrir agora. Feche e tente de novo.</p>');}
 }

 /* A task is read and closed here; everything else about it is in the workspace. */
 async function load(){
  const mine=ticket,{id}=item;
  try{const result=await ask('work_get',{work_id:id});if(dead||mine!==ticket)return;task=result?.item||null;seen=task?.revision||0;}
  catch(error){if(dead||mine!==ticket)return;if(!task||[401,403,404].includes(error?.status)){task=null;problem=error?.status===404?'Esta tarefa não está mais disponível.':'Não deu para abrir a tarefa agora. Feche e tente de novo.';}}
  sync();
 }
 async function change(id,revision,values){
  const same=JSON.stringify([id,values,revision]);if(operation?.same!==same)operation={same,key:crypto.randomUUID()};
  const result=await ask('work_update',{work_id:id,body:{...values,expected_revision:revision,idempotency_key:operation.key}});operation=null;return result;
 }
 const reason=error=>({work_execution_active:'O agente está trabalhando nesta tarefa. Espere ele terminar.',work_revision_conflict:'A tarefa mudou enquanto você olhava. Confira e tente de novo.'})[error?.code]||(error?.status===409?'A tarefa mudou enquanto você olhava. Confira e tente de novo.':error?.message||'Não deu para salvar agora. Tente de novo.');
 async function save(values){
  if(busy||!task)return;
  busy=true;problem='';const mine=ticket,{id}=task;sync();
  try{await change(id,task.revision,values);if(mine===ticket){closing=false;}if(values.outcome)outcomes.delete(refOf('task',id));}
  catch(error){if(mine===ticket)problem=reason(error);}
  finally{busy=false;}
  if(dead)return;
  if(mine===ticket&&item)await load();
  cards.sync({now:true});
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
  return `<article class="wb-task"><h3 class="wb-title">${esc(task.title)}</h3><dl><dt>Situação</dt><dd>${edit?`<label class="wb-status is-${esc(task.status)}"><span class="oa-sr-only">Situação</span><select data-work-beside="status">${Object.entries(WORK_STATUS).map(([key,label])=>`<option value="${key}" ${key===task.status?'selected':''}>${label}</option>`).join('')}</select></label>`:statusMark(task.status)}</dd><dt>Responsável</dt><dd>${esc(who&&!who.unavailable?cards.personName(who):'')}</dd><dt>Prazo</dt><dd${due?.late?' class="is-late"':''}>${esc(due?.text||'Sem prazo')}</dd></dl>${task.description?`<h4>Detalhes</h4><div class="wb-text cv-said">${renderText(task.description)}</div>`:''}${task.expected_delivery?`<h4>Entrega esperada</h4><div class="wb-text cv-said">${renderText(task.expected_delivery)}</div>`:''}${task.outcome?`<h4>O que foi realizado</h4><div class="wb-text cv-said">${renderText(task.outcome)}</div>`:''}</article>`;
 }
 /** The field where the person writes the result is drawn once: a reading must not touch it. */
 function footer(){
  const foot=pane.querySelector('.wb-foot');
  foot.hidden=!task||!canEdit();
  if(foot.hidden)return;
  const mode=closing?'form':task.status==='completed'?'reopen':task.status==='cancelled'?'none':'complete';
  if(foot.dataset.mode!==mode){
   const held=foot.contains(document.activeElement);foot.dataset.mode=mode;
   foot.innerHTML=mode==='form'?'<form class="wb-close"><label>O que foi realizado?<textarea class="wb-outcome" rows="3" maxlength="8000" required></textarea></label><p class="wb-problem" role="alert"></p><div><button type="submit" class="wb-button is-strong">Registrar conclusão</button><button type="button" class="wb-button" data-work-beside="cancel">Cancelar</button></div></form>'
    :`<p class="wb-problem" role="alert"></p>${mode==='none'?'':`<button type="button" class="wb-button ${mode==='complete'?'is-strong':''}" data-work-beside="${mode}">${mode==='complete'?'Concluir tarefa':'Reabrir tarefa'}</button>`}`;
   if(mode==='form')foot.querySelector('.wb-outcome').value=outcomes.get(current())||'';
   // Whoever was using these buttons goes on from the ones that took their place.
   if(held)(foot.querySelector('.wb-outcome,button')||pane.querySelector('.wb-body')).focus({preventScroll:true});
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
  const title=kind==='database'&&card&&!off?card.title:WORK_NAME[kind],detail=off||!card?'Espaço de trabalho':kind==='task'?card.project||'Espaço de trabalho':kind==='page'?card.path?.join(' / ')||'Espaço de trabalho':'Base de dados, '+(card.total===1?'1 registro':card.total+' registros');
  put('.oa-file-head',`${from?`<button type="button" class="cv-icon wb-back ${from.always?'':'ch-back'}" data-work-beside="back" aria-label="${from.label}" title="${from.label}">${from.icon}</button>`:''}<div><h2>${esc(title)}</h2><p>${esc(detail)}</p></div>${off?'':`<a class="cv-icon" data-work-beside="full" href="${workHash(kind,id)}" aria-label="${OPEN}" title="${OPEN}">${icon('external')}</a>`}<button type="button" class="cv-icon oa-file-expand" data-work-beside="focus" aria-pressed="${wide}" aria-label="${expandLabel(wide,stage?.name)}" title="${expandLabel(wide,stage?.name)}">${expandIcon(wide)}</button><button type="button" class="cv-icon${stage?' ch-close':''}" data-work-beside="close" aria-label="Fechar" title="Fechar">${icon('close')}</button>`);
  if(kind==='task'){
   put('.wb-body',taskMarkup());footer();
   // Somebody else changed the task: it is read again, but never under the person's hand.
   if(task&&card?.revision>seen&&!busy&&!closing){seen=card.revision;void load();}
  }else{
   pane.querySelector('.wb-foot').hidden=true;
   if(off){barred=true;rest();put('.wb-body',`<p class="oa-file-notice" role="status">${off==='missing'?'Este item não está mais disponível.':'Este item é restrito. Peça acesso a quem enviou.'}</p>`);}
   else if(barred){barred=false;put('.wb-body','');void show(ticket);}
   else if(!stuck&&pagesHost?.parentElement!==pane.querySelector('.wb-body'))put('.wb-body','<p class="oa-file-notice" role="status">Abrindo…</p>');
  }
  if(pane.parentElement!==container)container.append(pane);
 }
 function expand(){if(stage)stage.widen(!stage.wide());else{focused=!focused;sync();}}
 function back(){
  const before=trail.pop();if(!before){close(true);return;}
  const mine=++ticket;item=before;task=null;closing=false;problem='';sync();cards.sync();
  if(before.kind==='task'){rest();void load();}else void show(mine);
 }
 const click=event=>{
  if(!pane?.contains(event.target))return;
  const button=event.target.closest('[data-work-beside]');if(!button||button.tagName==='SELECT')return;
  const what=button.dataset.workBeside;
  if(what==='back')back();
  else if(what==='close'){close(true);stage?.leave();}
  else if(what==='focus')expand();
  else if(what==='complete')setStatus('completed');
  else if(what==='reopen')void save({status:'todo'});
  else if(what==='cancel')leaveForm();
 };
 function leaveForm(){closing=false;problem='';sync();pane.querySelector('[data-work-beside="complete"]')?.focus({preventScroll:true});}
 const input=event=>{if(pane?.contains(event.target)&&event.target.matches('.wb-outcome'))outcomes.set(current(),event.target.value);};
 const choose=event=>{if(pane?.contains(event.target)&&event.target.dataset.workBeside==='status'){const wanted=event.target.value;event.target.value=task.status;setStatus(wanted);}};
 const submit=event=>{if(!pane?.contains(event.target)||!event.target.matches('.wb-close'))return;event.preventDefault();const text=(outcomes.get(current())||'').trim();if(text)void save({status:'completed',outcome:text});};
 const keydown=event=>{
  if(!item||event.key!=='Escape'||host.querySelector('.oa-pick-panel,.ch-menu,.wc-menu'))return;
  if(pane?.contains(event.target)&&event.target.closest(PAGE))return;
  event.preventDefault();event.stopPropagation();
  if(event.target.matches('.wb-outcome')){if(!busy)leaveForm();return;}
  if(stage?stage.wide():focused)expand();else close(true);
 };
 host.addEventListener('click',click);host.addEventListener('input',input);host.addEventListener('change',choose);host.addEventListener('submit',submit);host.addEventListener('keydown',keydown,true);
 return {open,close,sync,tick,current,isOpen:()=>!!item,destroy(){
  dead=true;ticket++;item=null;pages?.setVisible(false);pages?.destroy();pages=null;pane?.remove();pane=null;
  host.removeEventListener('click',click);host.removeEventListener('input',input);host.removeEventListener('change',choose);host.removeEventListener('submit',submit);host.removeEventListener('keydown',keydown,true);
 }};
}
