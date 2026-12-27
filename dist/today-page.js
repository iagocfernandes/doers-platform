import {awaits,conversationPreview,face,keepPortraits,nameOf,shortTime} from './conversations-page.js';
import {hydrateAgentPortraits} from './agent-portrait.js';
import {escapeHTML as esc,icon} from './ui.js';

const list=value=>Array.isArray(value)?value:[];
const ZONE='America/Sao_Paulo';
const DONE=new Set(['completed','cancelled']);
const WORKING=new Set(['queued','running','stopping']);
const SHOWN=6,RECENT=4,RULE_READERS=3,RULE_EVERY=5*60*1000,RULE_RETRY=60*1000;
const day=value=>new Date(value).toLocaleDateString('en-CA',{timeZone:ZONE});
const moment=value=>{const at=Date.parse(value);return Number.isNaN(at)?0:at;};
const plural=(count,one,many)=>count===1?one:many;
const CHEVRON='<svg class="icon td-next" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m9 6 6 6-6 6"/></svg>';

// "O prazo era qui" reads badly in a sentence, so the weekday comes in full here.
function deadline(value,now){
 const short=shortTime(value,now),at=new Date(value);
 if(day(value)===day(now))return 'O prazo era hoje às '+short;
 return 'O prazo era '+(/^\p{L}{3}$/u.test(short)?at.toLocaleDateString('pt-BR',{weekday:'long',timeZone:ZONE}):short);
}
const isWorking=conversation=>!awaits(conversation)&&(WORKING.has(conversation.status)||list(conversation.runs).some(run=>WORKING.has(run.status)));

/** Turns what each source answered into what the person needs to see. Pure, so the rules are easy to check. */
export function buildToday({sources=[],suggestions=[],agents=[],userId='',canWrite=true,now=new Date()}={}){
 const needs=[],later=[],running=[],recent=[],today=day(now);
 const agent=(parentId,profileId)=>agents.find(item=>(item.parent_id||item.id)===parentId&&(item.profile_id||'default')===profileId)||null;
 for(const {parentId,conversations,work} of sources){
  const seen=new Set(),told=new Set();
  for(const item of list(work)){
   if(DONE.has(item.status))continue;
   const run=item.execution||{},state=run.state,due=moment(item.due_at),person=item.assignee_profile_id?agent(parentId,item.assignee_profile_id):null;
   // The company shares the board, but a task waits for one person: who received it, or who asked the agent to do it.
   // Without either, any person who can change tasks may take it.
   const reviewer=item.assignee_user_id||run.approved_by,reviews=canWrite&&(!reviewer||reviewer===userId);
   // A deadline without a person in charge concerns the whole company, even when a colleague asked an agent for it.
   const mine=item.assignee_user_id?item.assignee_user_id===userId:canWrite;
   const row={key:'work/'+item.id,parentId,target:'work',id:item.id,title:item.title||'Tarefa',person,agentId:person?.id,glyph:'check',at:due||moment(item.updated_at)};
   const who=person?nameOf(person)+' · ':'';
   // Only who asked for the work can answer the agent, and the answer is given in the conversation of that work.
   if(state==='waiting_for_approval'&&run.conversation_id&&!run.conversation_private&&canWrite)needs.push({...row,target:'conversation',id:run.conversation_id,rank:0,detail:who+'Precisa da sua decisão para continuar'});
   else if(state==='waiting_for_approval')running.push({...row,held:true,detail:who+'Espera a decisão de quem pediu'});
   else if(WORKING.has(state))running.push({...row,detail:who+'Trabalhando nesta tarefa'});
   else if(item.status==='waiting'&&reviews)needs.push({...row,rank:1,detail:who+'Tarefa para você revisar'});
   else if(!mine)continue;
   else if(due&&due<now.valueOf())needs.push({...row,rank:2,detail:who+deadline(item.due_at,now)});
   else if(due&&day(due)===today)later.push({...row,detail:who+'Até as '+shortTime(item.due_at,now)});
   else continue;
   if(run.conversation_id)told.add(run.conversation_id);
  }
  for(const result of list(conversations?.unread_results)){
   seen.add(result.id);
   needs.push({key:'conversation/'+result.id,parentId,target:'conversation',id:result.id,title:result.title||'Reunião',person:null,glyph:'group',rank:1,at:moment(result.created_at||result.updated_at),detail:'Resultado da reunião para você revisar'});
  }
  // Open meetings come whole; the conversations are only the most recent ones.
  const talks=list(conversations?.conversations),shown=new Set(talks.map(item=>item.id));
  for(const item of [...talks,...list(conversations?.meeting_presence).filter(item=>!shown.has(item.id)).map(item=>({...item,kind:'meeting'}))]){
   if(seen.has(item.id)||told.has(item.id))continue;
   const profile=list(item.profile_ids)[0],known=item.kind==='meeting'?null:agent(parentId,profile),person=item.kind==='meeting'?null:known||{id:profile,name:'Agente'};
   const row={key:'conversation/'+item.id,parentId,target:'conversation',id:item.id,title:item.title||(item.kind==='meeting'?'Reunião':'Conversa'),person,agentId:known?.id,glyph:'group',at:moment(item.updated_at)};
   const who=person?nameOf(person)+' · ':'';
   if(awaits(item)&&canWrite)needs.push({...row,rank:0,detail:who+'Precisa da sua decisão para continuar'});
   else if(isWorking(item))running.push({...row,detail:who+conversationPreview(item,true)});
   else recent.push({...row,time:shortTime(item.updated_at,now),detail:conversationPreview(item,false)});
  }
 }
 // A rule shared by several agents brings the same suggestion in each of them.
 for(const item of new Map([...suggestions].reverse().map(item=>[item.id,item])).values())needs.push({key:'rule/'+item.id,agentId:item.agentId,target:'rule',id:item.id,title:item.skill,person:agents.find(row=>row.id===item.agentId)||null,rank:3,at:moment(item.at),detail:item.by==='you'?'Sua sugestão de regra espera uma decisão':'Um colega sugeriu mudar esta regra'});
 needs.sort((a,b)=>a.rank-b.rank||a.at-b.at);later.sort((a,b)=>a.at-b.at);recent.sort((a,b)=>b.at-a.at);
 return {needs,later,running,recent:recent.slice(0,RECENT)};
}

export function greeting(now=new Date()){const hour=now.getHours();return hour>=5&&hour<12?'Bom dia':hour>=12&&hour<18?'Boa tarde':'Boa noite';}

/** One sentence that is true even when part of the panel did not answer. */
export function summary({needs,running},{problem=false,checking=false,partial=false}={}){
 const count=needs.length,active=running.filter(row=>!row.held).length,busy=active?' '+plural(active,'Um trabalho está em andamento.',active+' trabalhos estão em andamento.'):'';
 if(count)return plural(count,'Uma coisa precisa de você.',count+' coisas precisam de você.')+busy;
 return (problem?'Não deu para conferir tudo agora.':checking?'Conferindo o que precisa de você…':partial?'Nada recente esperando por você.':'Nada esperando por você.')+busy;
}

/**
 * The first page of the panel. `read(parentId,resource,parameters)` and `readRules(agentId)` answer with data already
 * confirmed for this company; `memory` keeps the last answer, so that coming back does not start from a blank page.
 */
export function mountToday(host,{name='',userId='',canWrite=false,owner=false,parents=[],agents=()=>[],read,readRules,memory={},onOpen=()=>{},onNew=()=>{},onName=null,onExpired=()=>{},interval=15000}={}){
 let disposed=false,timer=null,busy=false,again=false,all=false,shown='';
 const sources=memory.sources||(memory.sources=new Map()),failed=memory.failed||(memory.failed=new Set()),rules=memory.rules||(memory.rules=new Map());
 const checksRules=owner&&!!readRules;
 // Coming back often follows a decision about a rule, so the rules are read again; until then the last answer shows.
 for(const known of rules.values())known.until=0;
 host.innerHTML='<div class="cv-page td-page"><div class="td-scroll"><div class="td-body"></div></div></div>';
 const body=host.querySelector('.td-body');
 const row=item=>`<button type="button" class="td-row" data-today="${esc(item.key)}">${item.person?face(item.person):`<span class="cv-face" aria-hidden="true">${icon(item.glyph||'check')}</span>`}<span class="td-text"><strong>${esc(item.title)}</strong><small>${esc(item.detail)}</small></span>${item.time?`<time>${esc(item.time)}</time>`:''}${CHEVRON}</button>`;
 const group=(title,rows,extra='',kind='')=>rows.length?`<section class="td-group ${kind}"><h2>${title}</h2><div class="td-list">${rows.map(row).join('')}</div>${extra}</section>`:'';
 const model=()=>buildToday({sources:[...sources.values()],suggestions:checksRules?agents().flatMap(person=>list(rules.get(person.id)?.items).map(item=>({...item,agentId:person.id}))):[],agents:agents(),userId,canWrite});
 function render(){
  if(disposed)return;
  const view=model(),team=agents(),known=sources.size>0,hidden=all?0:Math.max(0,view.needs.length-SHOWN);
  const problem=failed.size>0||checksRules&&team.some(person=>rules.get(person.id)?.failed);
  // Nothing may be called empty before every source has answered at least once.
  const checking=parents.some(parent=>!sources.has(parent.id))||checksRules&&team.some(person=>!rules.has(person.id));
  const partial=[...sources.values()].some(source=>source.conversations?.has_more||source.more);
  const ready=[...sources.values()].some(source=>!source.off);
  const quiet=known&&!problem&&!checking&&!view.needs.length&&!view.running.length&&!view.recent.length&&!view.later.length;
  const first=quiet&&ready&&!partial,off=quiet&&!ready;
  const talk=canWrite&&team.length&&(!known||ready);
  const markup=`<header class="td-top"><div><h1 tabindex="-1">${greeting()}${name?', '+esc(name):''}</h1><p role="status">${known?esc(off?'As conversas desta empresa ainda não estão ligadas.':first?'Sua equipe está pronta para começar.':summary(view,{problem,checking,partial})):problem?'Não deu para abrir o seu dia agora.':'Conferindo o que precisa de você…'}</p>${!name&&onName?'<button type="button" class="wl-quiet td-name" data-today-name>Adicionar seu nome</button>':''}</div>${talk?`<button type="button" class="td-new" data-today-new="">${icon('plus')}Nova conversa</button>`:''}</header>`
   +(problem?'<div class="live-note td-problem">Parte das informações não carregou. Vamos tentar de novo em instantes. <button type="button" class="cv-retry" data-today-retry>Tentar de novo</button></div>':'')
   +(known?group('Precisa de você',view.needs.slice(0,view.needs.length-hidden),hidden?`<button type="button" class="cv-more" data-today-all>Mostrar mais ${hidden}</button>`:'','is-needed')
     +group('Para hoje',view.later)+group('Acontecendo agora',view.running)
     +group('Últimas conversas',view.recent,'<a class="cv-more" href="#conversations">Ver todas</a>')
     +(off?'<p class="td-off">Assim que estiverem, o que precisa de você aparece aqui. <a href="#team">Ver seus agentes</a></p>':'')
     +(first&&talk?`<section class="td-group"><h2>Com quem você quer falar?</h2><div class="td-team">${team.slice(0,12).map(person=>`<button type="button" data-today-new="${esc(person.id)}">${face(person)}<strong>${esc(nameOf(person))}</strong>${person.role?`<small>${esc(person.role)}</small>`:''}</button>`).join('')}</div></section>`:'')
    :problem?'':'<div class="cv-skeleton td-skeleton" aria-hidden="true"><i></i><i></i><i></i></div>');
  if(markup===shown)return;
  shown=markup;
  const active=document.activeElement,inside=body.contains(active),mark=inside&&['data-today','data-today-new','data-today-retry','data-today-all','data-today-name','href'].find(attribute=>active.hasAttribute(attribute));
  const next=document.createElement('template');next.innerHTML=markup;keepPortraits(body,next.content);
  const value=mark&&active.getAttribute(mark);
  body.replaceChildren(next.content);
  // The item under the keyboard may be gone because it was solved; the page itself takes its place.
  if(inside)((mark&&body.querySelector(`[${mark}="${CSS.escape(value)}"]`))||body.querySelector('h1'))?.focus({preventScroll:true});
  void hydrateAgentPortraits(body);
 }
 // Not found and no longer allowed: what was known leaves the screen too.
 const gone=answer=>answer.status==='rejected'&&[403,404].includes(answer.reason?.status);
 async function readParent(parent){
  const answers=await Promise.allSettled([read(parent.id,'office/conversations'),read(parent.id,'work'),read(parent.id,'work',{status:'waiting'})]);
  if(disposed)return;
  const expired=answers.find(answer=>answer.status==='rejected'&&answer.reason?.status===401);
  if(expired)throw expired.reason;
  const previous=sources.get(parent.id)||{parentId:parent.id},[talks,board,waiting]=answers;
  // A company whose conversations were not connected yet has nothing to try again.
  const off=talks.value?.enabled===false;
  for(const [index,answer] of answers.entries()){
   const missing=answer.status==='rejected'&&answer.reason?.status!==404&&!(off&&answer.reason?.code==='office_not_configured');
   if(missing)failed.add(parent.id+'/'+index);else failed.delete(parent.id+'/'+index);
  }
  const boards=[waiting,board],complete=boards.every(answer=>answer.status==='fulfilled'||gone(answer))||off;
  const rows=boards.flatMap(answer=>list(answer.value?.work_items));
  const next={parentId:parent.id,off,conversations:talks.status==='fulfilled'?talks.value:gone(talks)?null:previous.conversations,
   work:complete?[...new Map(rows.map(item=>[item.id,item])).values()]:previous.work,
   more:complete?boards.some(answer=>answer.value?.has_more):previous.more};
  // Without any answer there is nothing to show yet, not an empty day.
  if(sources.has(parent.id)||answers.some(answer=>answer.status==='fulfilled'||answer.reason?.status===404))sources.set(parent.id,next);
 }
 async function readSuggestions(){
  const waiting=agents().filter(person=>!(rules.get(person.id)?.until>Date.now()));
  const reader=async()=>{for(let person=waiting.shift();person&&!disposed;person=waiting.shift()){
   try{const answer=await readRules(person.id);if(!disposed)rules.set(person.id,{items:list(answer?.suggestions),until:Date.now()+RULE_EVERY});}
   catch(error){
    if(error?.status===401)throw error;
    if(disposed)return;
    // One agent that does not answer neither hides what it had nor makes the others be read again.
    rules.set(person.id,[403,404].includes(error?.status)?{items:[],until:Date.now()+RULE_EVERY}:{items:rules.get(person.id)?.items,failed:true,until:Date.now()+RULE_RETRY});
   }
  }};
  await Promise.all(Array.from({length:RULE_READERS},reader));
 }
 async function refresh(){
  if(disposed)return;
  if(busy){again=true;return;}
  clearTimeout(timer);busy=true;
  try{
   await Promise.all(parents.map(parent=>readParent(parent).then(render)));
   failed.delete('page');
   if(checksRules)await readSuggestions();
  }catch(error){if(!disposed&&error?.status===401){onExpired();return;}if(!disposed)failed.add('page');}
  finally{busy=false;if(!disposed){render();if(again){again=false;void refresh();}else timer=setTimeout(tick,interval);}}
 }
 function tick(){if(document.hidden){timer=setTimeout(tick,interval);return;}void refresh();}
 const seen=()=>{if(!document.hidden)void refresh();};
 document.addEventListener('visibilitychange',seen);
 body.addEventListener('click',event=>{
  const fresh=event.target.closest('[data-today-new]');if(fresh){onNew(fresh.dataset.todayNew);return;}
  if(event.target.closest('[data-today-name]')){onName?.();return;}
  if(event.target.closest('[data-today-retry]')){for(const known of rules.values())if(known.failed)known.until=0;void refresh();return;}
  if(event.target.closest('[data-today-all]')){const next=body.querySelectorAll('.is-needed .td-row').length;all=true;render();body.querySelectorAll('.is-needed .td-row')[next]?.focus({preventScroll:true});return;}
  const button=event.target.closest('[data-today]');if(!button)return;
  const view=model(),item=[...view.needs,...view.later,...view.running,...view.recent].find(entry=>entry.key===button.dataset.today);
  if(item)onOpen(item);
 });
 render();void refresh();
 return {refresh,destroy(){disposed=true;clearTimeout(timer);document.removeEventListener('visibilitychange',seen);host.innerHTML='';}};
}
