import {awaits,conversationPreview,face,keepPortraits,nameOf,shortTime} from './conversations-page.js';
import {hydrateAgentPortraits} from './agent-portrait.js';
import {escapeHTML as esc,icon} from './ui.js';

const list=value=>Array.isArray(value)?value:[];
const ZONE='America/Sao_Paulo';
const DONE=new Set(['completed','cancelled']);
const WORKING=new Set(['queued','running','stopping']);
const SHOWN=6,RECENT=4,RULE_READERS=3,RULE_EVERY=5*60*1000;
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
export function buildToday({sources=[],suggestions=[],agents=[],userId='',now=new Date()}={}){
 const needs=[],later=[],running=[],recent=[],today=day(now);
 const agent=(parentId,profileId)=>agents.find(item=>(item.parent_id||item.id)===parentId&&(item.profile_id||'default')===profileId)||null;
 for(const {parentId,conversations,work} of sources){
  const seen=new Set(),decided=new Set();
  for(const item of list(work)){
   // The company shares the board. What was given to a colleague is not waiting for this person.
   if(DONE.has(item.status)||item.assignee_user_id&&item.assignee_user_id!==userId)continue;
   const state=item.execution?.state,due=moment(item.due_at),person=item.assignee_profile_id?agent(parentId,item.assignee_profile_id):null;
   const row={key:'work/'+item.id,parentId,target:'work',id:item.id,title:item.title||'Tarefa',person,glyph:'check',at:due||moment(item.updated_at)};
   const who=person?nameOf(person)+' · ':'';
   if(state==='waiting_for_approval'){needs.push({...row,rank:0,detail:who+'Precisa da sua decisão para continuar'});if(item.conversation_id)decided.add(item.conversation_id);}
   else if(item.status==='waiting')needs.push({...row,rank:1,detail:who+'Tarefa para você revisar'});
   else if(due&&due<now.valueOf())needs.push({...row,rank:2,detail:who+deadline(item.due_at,now)});
   else if(due&&day(due)===today)later.push({...row,detail:who+'Até as '+shortTime(item.due_at,now)});
   else if(WORKING.has(state))running.push({...row,detail:who+'Trabalhando nesta tarefa'});
  }
  for(const result of list(conversations?.unread_results)){
   seen.add(result.id);
   needs.push({key:'conversation/'+result.id,parentId,target:'conversation',id:result.id,title:result.title||'Reunião',person:null,glyph:'group',rank:1,at:moment(result.created_at||result.updated_at),detail:'Resultado da reunião para você revisar'});
  }
  // Open meetings come whole; the conversations are only the most recent ones.
  const talks=list(conversations?.conversations),shown=new Set(talks.map(item=>item.id));
  for(const item of [...talks,...list(conversations?.meeting_presence).filter(item=>!shown.has(item.id)).map(item=>({...item,kind:'meeting'}))]){
   if(seen.has(item.id)||decided.has(item.id))continue;
   const profile=list(item.profile_ids)[0],person=item.kind==='meeting'?null:agent(parentId,profile)||{id:profile,name:'Agente'};
   const row={key:'conversation/'+item.id,parentId,target:'conversation',id:item.id,title:item.title||(item.kind==='meeting'?'Reunião':'Conversa'),person,glyph:'group',at:moment(item.updated_at)};
   const who=person?nameOf(person)+' · ':'';
   if(awaits(item))needs.push({...row,rank:0,detail:who+'Precisa da sua decisão para continuar'});
   else if(isWorking(item))running.push({...row,detail:who+conversationPreview(item,true)});
   else recent.push({...row,time:shortTime(item.updated_at,now),detail:conversationPreview(item,false)});
  }
 }
 for(const item of suggestions)needs.push({key:'rule/'+item.agentId+'/'+item.id,agentId:item.agentId,target:'rule',id:item.id,title:item.skill,person:agents.find(row=>row.id===item.agentId)||null,rank:3,at:moment(item.at),detail:item.by==='you'?'Sua sugestão de regra espera uma decisão':'Um colega sugeriu mudar esta regra'});
 needs.sort((a,b)=>a.rank-b.rank||a.at-b.at);later.sort((a,b)=>a.at-b.at);recent.sort((a,b)=>b.at-a.at);
 return {needs,later,running,recent:recent.slice(0,RECENT)};
}

export function greeting(now=new Date()){const hour=now.getHours();return hour>=5&&hour<12?'Bom dia':hour>=12&&hour<18?'Boa tarde':'Boa noite';}

/** One sentence that is true even when part of the panel did not answer. */
export function summary({needs,running},problem){
 const count=needs.length,busy=running.length?' '+plural(running.length,'Um trabalho está em andamento.',running.length+' trabalhos estão em andamento.'):'';
 if(count)return plural(count,'Uma coisa precisa de você.',count+' coisas precisam de você.')+busy;
 return (problem?'Não deu para conferir tudo agora.':'Nada esperando por você.')+busy;
}

/**
 * The first page of the panel. `read(parentId,resource,parameters)` and `readRules(agentId)` answer with data already
 * confirmed for this company; `memory` keeps the last answer, so that coming back does not start from a blank page.
 */
export function mountToday(host,{name='',userId='',canWrite=false,owner=false,parents=[],agents=()=>[],read,readRules,memory={},onOpen=()=>{},onNew=()=>{},onExpired=()=>{},interval=15000}={}){
 let disposed=false,timer=null,busy=false,again=false,all=false,rulesAt=0,shown='';
 const sources=memory.sources||(memory.sources=new Map()),failed=new Set();
 host.innerHTML='<div class="cv-page td-page"><div class="td-scroll"><div class="td-body"></div></div></div>';
 const body=host.querySelector('.td-body');
 const row=item=>`<button type="button" class="td-row" data-today="${esc(item.key)}">${item.person?face(item.person):`<span class="cv-face" aria-hidden="true">${icon(item.glyph||'check')}</span>`}<span class="td-text"><strong>${esc(item.title)}</strong><small>${esc(item.detail)}</small></span>${item.time?`<time>${esc(item.time)}</time>`:''}${CHEVRON}</button>`;
 const group=(title,rows,extra='',kind='')=>rows.length?`<section class="td-group ${kind}"><h2>${title}</h2><div class="td-list">${rows.map(row).join('')}</div>${extra}</section>`:'';
 const model=()=>buildToday({sources:[...sources.values()],suggestions:list(memory.suggestions),agents:agents(),userId});
 function render(){
  if(disposed)return;
  const view=model(),known=sources.size>0,problem=failed.size>0,team=agents(),hidden=all?0:Math.max(0,view.needs.length-SHOWN);
  const first=known&&!problem&&!view.needs.length&&!view.running.length&&!view.recent.length&&!view.later.length;
  const markup=`<header class="td-top"><div><h1 tabindex="-1">${greeting()}${name?', '+esc(name):''}</h1><p role="status">${known?esc(first?'Sua equipe está pronta para começar.':summary(view,problem)):problem?'Não deu para abrir o seu dia agora.':'Conferindo o que precisa de você…'}</p></div>${canWrite&&team.length?`<button type="button" class="td-new" data-today-new="">${icon('plus')}Nova conversa</button>`:''}</header>`
   +(problem?'<div class="live-note td-problem">Parte das informações não carregou. Vamos tentar de novo em instantes. <button type="button" class="cv-retry" data-today-retry>Tentar de novo</button></div>':'')
   +(known?group('Precisa de você',view.needs.slice(0,view.needs.length-hidden),hidden?`<button type="button" class="cv-more" data-today-all>Mostrar mais ${hidden}</button>`:'','is-needed')
     +group('Para hoje',view.later)+group('Acontecendo agora',view.running)
     +group('Últimas conversas',view.recent,'<a class="cv-more" href="#conversations">Ver todas</a>')
     +(first&&canWrite&&team.length?`<section class="td-group"><h2>Com quem você quer falar?</h2><div class="td-team">${team.slice(0,12).map(person=>`<button type="button" data-today-new="${esc(person.id)}">${face(person)}<strong>${esc(nameOf(person))}</strong>${person.role?`<small>${esc(person.role)}</small>`:''}</button>`).join('')}</div></section>`:'')
    :problem?'':'<div class="cv-skeleton td-skeleton" aria-hidden="true"><i></i><i></i><i></i></div>');
  if(markup===shown)return;
  shown=markup;
  const active=document.activeElement,mark=body.contains(active)&&['data-today','data-today-new','data-today-retry','data-today-all'].find(attribute=>active.hasAttribute(attribute));
  const next=document.createElement('template');next.innerHTML=markup;keepPortraits(body,next.content);
  const value=mark&&active.getAttribute(mark);
  body.replaceChildren(next.content);
  // The item under the keyboard may be gone because it was solved; the page itself takes its place.
  if(mark)(body.querySelector(`[${mark}="${CSS.escape(value)}"]`)||body.querySelector('h1'))?.focus({preventScroll:true});
  void hydrateAgentPortraits(body);
 }
 async function readParent(parent){
  const answers=await Promise.allSettled([read(parent.id,'office/conversations'),read(parent.id,'work'),read(parent.id,'work',{status:'waiting'})]);
  if(disposed)return;
  const previous=sources.get(parent.id)||{parentId:parent.id},[talks,board,waiting]=answers;
  for(const [index,answer] of answers.entries()){
   if(answer.status==='rejected'&&answer.reason?.status===401)throw answer.reason;
   // A company may not have this area at all. That is not something to try again.
   if(answer.status==='rejected'&&answer.reason?.status!==404)failed.add(parent.id+'/'+index);else failed.delete(parent.id+'/'+index);
  }
  const rows=[...list(waiting.value?.work_items),...list(board.value?.work_items)];
  const complete=[board,waiting].every(answer=>answer.status==='fulfilled'||answer.reason?.status===404);
  const next={parentId:parent.id,conversations:talks.status==='fulfilled'?talks.value:talks.reason?.status===404?null:previous.conversations,
   work:complete?[...new Map(rows.map(item=>[item.id,item])).values()]:previous.work};
  // Without any answer there is nothing to show yet, not an empty day.
  if(sources.has(parent.id)||answers.some(answer=>answer.status==='fulfilled'||answer.reason?.status===404))sources.set(parent.id,next);
 }
 async function readSuggestions(){
  const waiting=[...agents()],found=[];let missing=false;
  const reader=async()=>{for(let person=waiting.shift();person&&!disposed;person=waiting.shift()){
   try{for(const item of list((await readRules(person.id))?.suggestions))found.push({...item,agentId:person.id});}
   catch(error){if(error?.status===401)throw error;if(error?.status!==404)missing=true;}
  }};
  await Promise.all(Array.from({length:RULE_READERS},reader));
  if(disposed)return;
  if(missing)failed.add('rules');else{failed.delete('rules');rulesAt=Date.now();}
  if(!missing||found.length||!memory.suggestions)memory.suggestions=found;
 }
 async function refresh(){
  if(disposed)return;
  if(busy){again=true;return;}
  clearTimeout(timer);busy=true;
  try{
   await Promise.all(parents.map(parent=>readParent(parent).then(render)));
   if(owner&&readRules&&Date.now()-rulesAt>RULE_EVERY){await readSuggestions();}
  }catch(error){if(!disposed&&error?.status===401){onExpired();return;}if(!disposed)failed.add('page');}
  finally{busy=false;if(!disposed){render();if(again){again=false;void refresh();}else timer=setTimeout(tick,interval);}}
 }
 function tick(){if(document.hidden){timer=setTimeout(tick,interval);return;}void refresh();}
 const seen=()=>{if(!document.hidden)void refresh();};
 document.addEventListener('visibilitychange',seen);
 body.addEventListener('click',event=>{
  const fresh=event.target.closest('[data-today-new]');if(fresh){onNew(fresh.dataset.todayNew);return;}
  if(event.target.closest('[data-today-retry]')){failed.delete('page');rulesAt=0;void refresh();return;}
  if(event.target.closest('[data-today-all]')){const next=body.querySelectorAll('.is-needed .td-row').length;all=true;render();body.querySelectorAll('.is-needed .td-row')[next]?.focus({preventScroll:true});return;}
  const button=event.target.closest('[data-today]');if(!button)return;
  const view=model(),item=[...view.needs,...view.later,...view.running,...view.recent].find(entry=>entry.key===button.dataset.today);
  if(item)onOpen(item);
 });
 render();void refresh();
 return {refresh,destroy(){disposed=true;clearTimeout(timer);document.removeEventListener('visibilitychange',seen);host.innerHTML='';}};
}
