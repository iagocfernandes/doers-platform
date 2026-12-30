import {escapeHTML as esc} from './ui.js';
import {describeFile} from './office-files.js';
import {attachmentMarkup} from './office-media-ui.js';
import {WORK_STATUS} from './work-cards.js';

/* What is happening with a task, said the same way in the row of the conversation and in the panel beside it. */
const ZONE='America/Sao_Paulo';
const ACTIVE=new Set(['pending','queued','running','waiting_for_approval','stopping','unknown','starting','submitted']);
const list=value=>Array.isArray(value)?value:[];
const parts=date=>Object.fromEntries(new Intl.DateTimeFormat('en-CA',{timeZone:ZONE,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).formatToParts(date).map(({type,value})=>[type,value]));

/** An hour of São Paulo in the shape a date field takes, and back. */
export function fieldTime(value){const date=new Date(value||NaN);if(Number.isNaN(date.valueOf()))return '';const at=parts(date);return `${at.year}-${at.month}-${at.day}T${at.hour}:${at.minute}`;}
export const fromField=value=>value?new Date(value+'-03:00').toISOString():null;
export function whenText(value,now=new Date()){
 const date=new Date(value||NaN);if(Number.isNaN(date.valueOf()))return '';
 const at=parts(date),today=parts(now),tomorrow=parts(new Date(now.valueOf()+864e5)),day=x=>`${x.day}/${x.month}/${x.year}`;
 const name=day(at)===day(today)?'hoje':day(at)===day(tomorrow)?'amanhã':at.year===today.year?`${at.day}/${at.month}`:day(at);
 return `${name} às ${at.hour}:${at.minute}`;
}

export const isWorking=item=>ACTIVE.has(item?.execution?.state);

/** The one situation a task is in, and what can be done from there. The first button is the main one when `lead` is set.
 *  `ends` marks what waits for the person: it stays at the end of the conversation. */
export function taskSituation(item,delivery=null,now=Date.now()){
 const run=item?.execution||{},state=run.state||'unscheduled',agent=!!item?.assignee_profile_id;
 if(item.status==='cancelled')return {key:'cancelled',label:'Cancelada',buttons:['open']};
 if(item.status==='completed')return delivery?.approved?{key:'approved',label:delivery.approved_by_you?'Aprovada por você':'Aprovada',buttons:['see']}:{key:'done',label:'Concluída',buttons:[delivery?'see':'open']};
 // Only whoever asked for the work may answer the agent, and only they see its steps.
 if(state==='waiting_for_approval'&&run.conversation_private)return {key:'running',label:'Esperando a decisão de quem pediu',buttons:['follow','cancel']};
 if(state==='waiting_for_approval')return {key:'decision',label:'Precisa da sua decisão',lead:true,ends:true,buttons:['decide','cancel']};
 if(state==='pending'&&Date.parse(run.execute_at)>now+6e4)return {key:'scheduled',label:'Começa '+whenText(run.execute_at,new Date(now)),buttons:['run','reschedule','cancel']};
 if(ACTIVE.has(state)){
  const leaving=state==='stopping'||run.cancel_requested;
  return {key:'running',label:leaving?'Interrompendo':state==='unknown'?'Confirmando a situação':['pending','queued','submitted'].includes(state)?'Na fila':'Em andamento',buttons:leaving?['follow']:['follow','cancel']};
 }
 if(state==='failed'||state==='interrupted'){
  // With a delivery the work never starts over: the same change is asked again, or a new one.
  const next=delivery&&!delivery.adjustment?delivery.can_adjust&&'adjust':agent&&'retry';
  return {key:'failed',label:delivery?.adjustment?'O ajuste não foi concluído':state==='failed'?'Falhou':'Interrompida',lead:!!next,ends:true,buttons:[next,'why',delivery&&'see'].filter(Boolean)};
 }
 if(delivery)return {key:'ready',label:'Entrega pronta para revisar',lead:true,buttons:['see',delivery.can_approve&&'approve',delivery.can_adjust&&'adjust'].filter(Boolean)};
 if(agent&&(state==='cancelled'||['todo','in_progress'].includes(item.status)))return {key:'todo',label:state==='cancelled'?'Execução cancelada':item.status==='todo'?'Por começar':WORK_STATUS[item.status],lead:true,buttons:['run','schedule']};
 return {key:'todo',label:item.status==='todo'?'Por começar':WORK_STATUS[item.status]||'Registrada',buttons:['open']};
}

/** What a refusal means. Only these say that the task moved on; for any other the server gives the reason. */
const MOVED=new Set(['work_revision_conflict','work_delivery_stale','work_execution_terminal']);
export const refusalText=error=>error?.code==='work_execution_active'?'O agente está trabalhando nesta tarefa. Espere ele terminar.':MOVED.has(error?.code)||error?.status===409&&!error.code?'A tarefa mudou. Confira a situação dela e tente de novo.':error?.message||'Não deu para concluir agora. Tente de novo.';

const REASONS={
 member_access_revoked:'Quem fez o pedido não tem mais acesso à empresa. Com o seu acesso, o pedido pode ser feito de novo.',
 work_execution_output_missing:'O agente terminou sem escrever uma resposta nem entregar um arquivo.',
 native_session_unverified:'A resposta não foi confirmada, e o trabalho pode já ter sido feito. Confira antes de tentar de novo.',
 native_run_unknown:'O estado do trabalho não foi confirmado. Confira se algo já foi feito antes de tentar de novo.',
 recovery_expired:'A conexão caiu e não deu para confirmar o fim do trabalho. Confira se algo já foi feito antes de tentar de novo.',
 native_office_unavailable:'A conexão com o agente caiu antes do fim.',
 native_office_rejected:'O agente recusou o pedido. Confira a conexão e as permissões dele.',
 agent_room_full:'O espaço de arquivos deste agente está cheio. Exclua conversas antigas com ele e tente de novo.',
 profile_unavailable:'O agente responsável não está disponível agora.',
 profile_verification_unavailable:'Não deu para confirmar se o agente está disponível.',
};
export const failureText=item=>REASONS[item?.execution?.error]||(item?.execution?.state==='interrupted'?'O trabalho parou antes do fim.':'O agente não conseguiu terminar o trabalho.');
const WAITS={office_busy:'O agente está terminando outro trabalho. Este começa em seguida.',member_access_unavailable:'Esperando a confirmação de acesso de quem fez o pedido.',profile_unavailable:'Esperando o agente ficar disponível.',profile_verification_unavailable:'Esperando o agente ficar disponível.'};

/** The request of a change goes as a comment that names the agent; the server gives them the delivery it is about. */
export const adjustBody=(text,profile,delivery)=>({text:`@${profile} ${text}`,mentions:[profile],delivery_id:delivery});
export const adjustLimit=profile=>4000-profile.length-2;

/** What a listing of deliveries says, in the shape of the summary that comes with a conversation. */
function summary(answer){
 const latest=list(answer?.deliveries)[0];if(!latest)return null;
 const can=answer.capabilities||{};
 return {...latest,approved:answer.approval?.delivery_id===latest.id,can_approve:!!can.approve_delivery,can_adjust:!!can.request_revision};
}
/** Reads the last delivery and, while the agent works or after a failure, the steps of the work. */
export async function readTaskWork(ask,item){
 const run=item.execution||{},follow=(isWorking(item)||['failed','interrupted'].includes(run.state))&&run.conversation_id&&run.run_id;
 const [answer,chat]=await Promise.all([ask('work_deliveries',{work_id:item.id}),follow?ask('get',{conversation_id:run.conversation_id}).catch(()=>null):null]);
 const talk=chat&&(list(chat.conversations).find(entry=>entry.id===run.conversation_id)||chat.conversation);
 return {delivery:summary(answer),run:list(talk?.runs).find(entry=>entry.id===run.run_id)||null};
}

const steps=run=>list(run?.activity).filter(step=>step.kind!=='tool_completed'||/falhou/i.test(step.label||'')).map(step=>step.label||'Etapa atualizada').filter((label,index,all)=>label!==all[index-1]);
/** The progress, the request of a decision and the delivery. `decide` says whether this screen may answer the agent. */
export function taskWorkMarkup(item,work,{renderText=text=>`<p>${esc(text)}</p>`,decide=false,files=true}={}){
 const run=item.execution||{},done=steps(work?.run),approval=work?.run?.approval,delivery=work?.delivery;let html='';
 if(isWorking(item)){
  const waits=WAITS[run.error],scheduled=taskSituation(item).key==='scheduled';
  html+=`<h4>Andamento</h4>${done.length?`<ol class="tw-steps">${done.map((label,index)=>`<li${index===done.length-1&&!approval?' aria-current="step"':''}>${esc(label)}</li>`).join('')}</ol>`:`<p class="tw-note">${esc(scheduled?'Começa '+whenText(run.execute_at)+'.':waits||(run.conversation_private?'As etapas aparecem só para quem fez o pedido.':run.run_id?'O agente recebeu a tarefa. As etapas aparecem aqui.':'A tarefa está na fila do agente.'))}</p>`}`;
  if(approval)html+=`<div class="tw-decision"><strong>O agente precisa da sua decisão</strong><p>${esc(approval.description||'Confira a ação antes de permitir.')}</p>${approval.command?`<pre>${esc(approval.command)}</pre>`:''}${decide?`<div><button type="button" class="wb-button is-strong" data-task-decision="once">Permitir uma vez</button><button type="button" class="wb-button" data-task-decision="deny">Negar</button></div>`:''}</div>`;
 }else if(['failed','interrupted'].includes(run.state)&&!['completed','cancelled'].includes(item.status))html+=`<h4>O que houve</h4><p class="tw-note">${esc(failureText(item))}</p>`;
 if(delivery){
  const about=[delivery.version>1?'Versão '+delivery.version:'',whenText(delivery.created_at)].filter(Boolean).join(', ');
  html+=`<h4>Entrega${about?` <small>${esc(about)}</small>`:''}</h4>${delivery.text?`<div class="wb-text cv-said">${renderText(delivery.text)}</div>`:''}${delivery.text_truncated?'<p class="tw-note">O texto é longo e continua na conversa do agente.</p>':''}${files?attachmentMarkup(list(delivery.attachments)):list(delivery.attachments).map(file=>`<p class="tw-note">${esc(describeFile(file).name)}</p>`).join('')}`;
 }
 return html;
}
