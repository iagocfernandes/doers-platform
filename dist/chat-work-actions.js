import {escapeHTML as esc} from './ui.js';

const states={created:'Tarefa registrada',updated:'Tarefa atualizada',completed:'Entrega pronta para revisar',scheduled:'Execução agendada',queued:'Execução na fila',failed:'Não foi possível concluir',running:'Em execução',pending:'Aguardando início',cancelled:'Execução cancelada',stopping:'Interrompendo execução',interrupted:'Execução interrompida'};
const execution={pending:'Agendada',queued:'Na fila',running:'Em execução',waiting_for_approval:'Aguardando aprovação',stopping:'Interrompendo',unknown:'Estado não confirmado',completed:'Concluída',failed:'Falhou',cancelled:'Cancelada',interrupted:'Interrompida',unscheduled:'Não agendada'};
const activeStates=new Set(['pending','queued','running','waiting_for_approval','stopping','unknown','starting','submitted','in_progress']);
const friendlyError=code=>({invalid_work_action:'Não foi possível interpretar a solicitação de tarefa.',operator_required:'Seu acesso permite apenas consultar tarefas.',work_revision_conflict:'A tarefa mudou. Atualize a conversa para revisar a versão atual.',work_execution_active:'Já existe uma execução em andamento.',work_execution_failed:'A execução terminou sem uma entrega confirmada.',work_execution_output_missing:'A execução terminou sem devolver um resultado.',profile_unavailable:'O agente responsável está indisponível.',profile_verification_unavailable:'Ainda não foi possível confirmar a disponibilidade do responsável.'}[code]||'Não foi possível concluir a solicitação. Atualize a conversa para tentar novamente.');
const local=v=>{if(!v)return '';const d=new Date(v);if(Number.isNaN(d.valueOf()))return '';const p=Object.fromEntries(new Intl.DateTimeFormat('en-CA',{timeZone:'America/Sao_Paulo',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).formatToParts(d).map(x=>[x.type,x.value]));return `${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}`;};
const date=v=>{const s=local(v);return s?`${s.slice(8,10)}/${s.slice(5,7)}/${s.slice(0,4)} às ${s.slice(11)} (São Paulo)`:'Não definido';};
const iso=v=>v?new Date(v+'-03:00').toISOString():null;
const fields=['title','description','expected_delivery','due_at'];
const values=item=>Object.fromEntries(fields.map(k=>[k,k==='due_at'?local(item[k]):item[k]||'']));

function deliveryFor(action,item){
 if(action.delivery)return action.delivery;
 // An older response can only confirm an inline delivery through its linked result.
 if(!Object.hasOwn(action,'delivery')&&action.state==='completed'&&item.result_id&&item.outcome){
  return {profile_id:item.assignee_profile_id,text:item.outcome,legacy:true};
 }
 return null;
}

/** Cards own their drafts and retry keys; caller supplies authenticated transport. */
export function createChatWorkActions({document:doc=document,request,onRefresh=()=>{}}={}){
 const root=doc.createElement('div');root.className='chat-work-actions';const entries=new Map();let write=false,profiles=[],focus=null;
 const findCard=key=>[...root.querySelectorAll('[data-work-key]')].find(card=>card.dataset.workKey===key);
 function captureFocus(){
  const el=doc.activeElement;
  focus=root.contains(el)?{key:el.closest('[data-work-key]')?.dataset.workKey,
   field:el.dataset.field,action:el.dataset.workAction,disclosure:el.dataset.cwaSummary,
   start:el.selectionStart,end:el.selectionEnd}:null;
 }
 function restoreFocus(){
  if(!focus)return;
  const card=findCard(focus.key);
  const selector=focus.field?`[data-field="${focus.field}"]`:focus.disclosure?`[data-cwa-summary="${focus.disclosure}"]`:
   focus.action?`[data-work-action="${focus.action}"]`:'';
  const previous=selector?card?.querySelector(selector):null;
  const el=previous&&!previous.disabled?previous:card?.querySelector('[data-cwa-summary="task"]');
  el?.focus({preventScroll:true});
  if(typeof focus.start==='number'&&el?.setSelectionRange)el.setSelectionRange(focus.start,focus.end);
  focus=null;
 }
 function profileName(id){
  const profile=profiles.find(p=>(p.id||p.profile)===id);
  return profile?.name||profile?.display_name||id;
 }
 function draw(){captureFocus();
  for(const details of root.querySelectorAll('details[data-cwa-disclosure]')){
   const entry=entries.get(details.closest('[data-work-key]').dataset.workKey);
   if(entry)entry[details.dataset.cwaDisclosure+'Open']=details.open;
  }
  root.innerHTML=[...entries.values()].filter(e=>e.visible).map(e=>{
  const i=e.item,can=write&&i&&Number.isInteger(i.revision)&&!e.busy,active=activeStates.has(i?.execution?.state),closed=['completed','cancelled'].includes(i?.status),agent=!!i?.assignee_profile_id;
  const delivery=i?deliveryFor(e.action,i):null;
  const actionState=e.action.state==='pending'&&Date.parse(i?.execution?.execute_at)>Date.now()?'scheduled':e.action.state;
  const heading=i?.status==='completed'?'Tarefa concluída':i?.status==='cancelled'&&e.action.state!=='cancelled'?'Tarefa cancelada':
   actionState==='completed'&&!delivery?'Execução concluída · entrega indisponível':states[actionState]||execution[actionState]||'Estado não confirmado';
  if(!i)return `<article class="cwa-card" data-work-key="${esc(e.key)}"><strong>${esc(heading)}</strong>${e.action.error?`<p role="alert">${esc(friendlyError(e.action.error))}</p>`:''}</article>`;
  const responsible=agent?profileName(i.assignee_profile_id):i.assignee_name||i.assignee_user_name||'Pessoa responsável';
  const origin=e.action.delegated_by_profile_id;
  const attribution=`<div class="cwa-attribution"><p><b>Responsável:</b> ${esc(responsible)} · ${agent?'Agente':'Pessoa'}</p>${origin?`<p><b>${origin===i.assignee_profile_id?'Registrado por':'Delegado por'}:</b> ${esc(profileName(origin))}</p>`:''}${e.action.requested_by_name?`<p><b>Solicitado por:</b> ${esc(e.action.requested_by_name)}</p>`:''}</div>`;
  const resultMarkup=delivery?`<details class="cwa-result" data-cwa-disclosure="result" ${e.resultOpen?'open':''}>
   <summary data-cwa-summary="result">Ver entrega${delivery.profile_id&&!delivery.legacy?' de '+esc(profileName(delivery.profile_id)):''}</summary>
   ${delivery.text?`<p>${esc(delivery.text)}</p>`:''}
   ${delivery.text_truncated?'<p>O texto completo está na entrega em Trabalho.</p>':''}
   ${delivery.attachment_count?`<p>${delivery.attachment_count===1?'1 arquivo disponível':'Arquivos disponíveis'} em Trabalho.</p>`:''}
  </details>`:i.status==='completed'&&i.outcome?`<details class="cwa-result" data-cwa-disclosure="result" ${e.resultOpen?'open':''}><summary data-cwa-summary="result">Ver resultado registrado</summary><p>${esc(i.outcome)}</p></details>`:'';
  const edit=e.editing?`<div class="cwa-editor"><label>Título<input ${e.busy||active?'disabled':''} data-field="title" maxlength="160" value="${esc(e.draft.title)}"></label><label>Briefing<textarea ${e.busy||active?'disabled':''} data-field="description" rows="3">${esc(e.draft.description)}</textarea></label><label>Entrega esperada<textarea ${e.busy||active?'disabled':''} data-field="expected_delivery" rows="2">${esc(e.draft.expected_delivery)}</textarea></label><label>Prazo de entrega<input ${e.busy?'disabled':''} type="datetime-local" data-field="due_at" value="${esc(e.draft.due_at)}"></label><div class="cwa-buttons"><button type="button" data-work-action="save" ${!can||e.conflict||active?'disabled':''}>Salvar alterações</button><button type="button" data-work-action="cancel-edit" ${e.busy?'disabled':''}>Cancelar edição</button></div></div>`:`<div class="cwa-details"><p><b>Briefing:</b> ${esc(i.description||'Não definido')}</p><p><b>Entrega esperada:</b> ${esc(i.expected_delivery||'Não definida')}</p>${delivery?.legacy?'<p><b>Execução:</b> Entrega nesta conversa</p>':i.execution?.execute_at?`<p><b>Início da execução:</b> ${esc(date(i.execution.execute_at))}</p>`:''}<p><b>Prazo de entrega:</b> ${esc(date(i.due_at))}</p></div>${can&&!active?'<button type="button" data-work-action="edit">Editar tarefa</button>':''}`;
  const canStart=agent&&!closed&&(!active||i.execution?.state==='pending');
  const actions=!e.editing&&can&&(canStart||active)?`<div class="cwa-buttons">${canStart?`<button type="button" data-work-action="run">Executar agora</button><label>Início da execução<input type="datetime-local" data-field="execute_at" value="${esc(e.executeAt||'')}"></label><button type="button" data-work-action="schedule">${active?'Reagendar':'Agendar'}</button>`:''}${active?'<button type="button" data-work-action="cancel-execution">Cancelar execução</button>':''}</div>`:'';
  return `<article class="cwa-card" data-work-key="${esc(e.key)}"><strong>${esc(heading)}</strong><h4>${esc(i.title||'Tarefa')}</h4>
   ${attribution}${resultMarkup}${!e.error&&e.action.error?`<p role="alert">${esc(friendlyError(e.action.error))}</p>`:''}
   <details class="cwa-task" data-cwa-disclosure="task" ${e.taskOpen?'open':''}>
    <summary data-cwa-summary="task">Detalhes da tarefa</summary>
    ${edit}${actions}
    ${e.editing&&active?'<p role="status">A execução está ativa. Seu rascunho foi preservado até ela terminar.</p>':''}
    ${e.conflict?'<p role="alert">A tarefa mudou. Seu rascunho foi preservado; cancele a edição e revise a versão atual.</p>':''}
    ${e.error?`<p role="alert">${esc(e.error)}</p>${e.pending?'<button type="button" data-work-action="retry">Tentar novamente</button>':''}`:''}
   </details>
  </article>`;
 }).join('');restoreFocus();}
 async function mutate(e,kind,body){
  if(e.busy||!write)return;
  const intent=JSON.stringify({kind,body});
  if(e.pending&&e.pending.intent!==intent){e.error='Confirme a tentativa anterior antes de solicitar outra alteração.';draw();return;}
  if(!e.pending)e.pending={intent,kind,body:{...body,idempotency_key:globalThis.crypto.randomUUID()}};
  e.busy=true;e.error='';draw();
  try{
   const result=await request(kind,{work_id:e.item.id,body:e.pending.body}),item=result?.item;
   if(!item||item.id!==e.item.id||!Number.isInteger(item.revision))throw Error('A resposta não confirmou a tarefa.');
   if(item.revision>=e.item.revision){
    const priorExecution=e.item.execution?.execution_id;
    const assigneeName=item.assignee_name||(item.assignee_user_id===e.item.assignee_user_id?e.item.assignee_name:null);
    e.item={...item,assignee_name:assigneeName};
    if(kind==='work_update'){
     if(!e.action.delivery&&(!item.execution?.state||item.execution.state==='unscheduled')){
      e.action={...e.action,state:'updated',error:null};
     }
    }else{
     const settledState=item.execution?.state||'unknown';
     const state=settledState==='pending'&&body.action==='schedule'?'scheduled':settledState;
     const delivery=state==='completed'&&priorExecution===item.execution.execution_id?e.action.delivery:null;
     e.action={...e.action,state,error:item.execution?.error||null,delivery};
    }
   }
   e.pending=null;e.editing=false;e.conflict=false;e.error='';onRefresh();
  }catch(err){
   e.error=err?.status===409?'A tarefa mudou. Seu rascunho foi preservado; atualize e revise antes de salvar.':'Não foi possível confirmar a alteração. Tente novamente com a mesma solicitação.';
   if(err?.status===409){e.pending=null;e.conflict=true;onRefresh();}
  }finally{e.busy=false;draw();}
 }
 root.addEventListener('input',ev=>{const key=ev.target.closest('[data-work-key]')?.dataset.workKey,e=entries.get(key),field=ev.target.dataset.field;if(!e||!field)return;if(field==='execute_at')e.executeAt=ev.target.value;else if(e.editing&&fields.includes(field))e.draft[field]=ev.target.value;});
 root.addEventListener('click',ev=>{const btn=ev.target.closest('[data-work-action]'),e=entries.get(btn?.closest('[data-work-key]')?.dataset.workKey);if(!e||!btn||btn.disabled)return;const action=btn.dataset.workAction;if(action==='edit'){e.editing=true;e.baseRevision=e.item.revision;e.draft=values(e.item);e.error='';draw();findCard(e.key)?.querySelector('[data-field="title"]')?.focus({preventScroll:true});}else if(action==='cancel-edit'){if(e.pending){e.error='Confirme a tentativa anterior antes de cancelar.';draw();return;}e.editing=false;e.conflict=false;e.error='';draw();}else if(action==='retry'&&e.pending){void mutate(e,e.pending.kind,JSON.parse(e.pending.intent).body);}else if(action==='save'){if(!e.draft.title.trim()){e.error='Informe o título da tarefa.';draw();return;}const changes={};for(const k of fields){const val=k==='due_at'?iso(e.draft[k]):k==='title'?e.draft[k].trim():e.draft[k];if(val!==(e.item[k]||null)&&!(val===''&&!e.item[k]))changes[k]=val;}if(!Object.keys(changes).length){e.editing=false;draw();return;}void mutate(e,'work_update',{...changes,expected_revision:e.baseRevision});}else if(action==='cancel-execution'){void mutate(e,'work_execute',{action:'cancel',expected_revision:e.item.revision});}else if(action==='run'||action==='schedule'){if(action==='schedule'&&!e.executeAt){e.error='Informe o início da execução.';draw();return;}void mutate(e,'work_execute',{action:action==='run'?'run_now':'schedule',timezone:'America/Sao_Paulo',...(action==='schedule'?{execute_at:iso(e.executeAt)}:{}),expected_revision:e.item.revision});}});
 return {root,prepare:captureFocus,attach(host){if(host)host.append(root);restoreFocus();},update(actions,{canWrite=false,availableProfiles=[]}={}){write=canWrite;profiles=availableProfiles;for(const e of entries.values())e.visible=false;for(const action of Array.isArray(actions)?actions:[]){if(!action||typeof action.result_id!=='string'||typeof action.state!=='string')continue;const key=action.work_id?(action.conversation_id||'')+':work:'+action.work_id:'result:'+action.result_id+':'+(action.action||'');let e=entries.get(key);if(!e){e={key,action,item:action.item||null,visible:true};entries.set(key,e);}else{e.visible=true;const incoming=action.item;if(incoming&&e.item&&Number(incoming.revision)<Number(e.item.revision))continue;e.action=action;if(incoming){if(e.editing&&incoming.revision!==e.baseRevision)e.conflict=true;e.item=incoming;}}}draw();},destroy(){root.remove();entries.clear();}};
}
