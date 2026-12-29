import {mountOfficeActions} from './office-actions-ui.js';
import {channelPlace,createChannels} from './channels-page.js';
import {hydrateAgentPortraits,renderAgentPortrait} from './agent-portrait.js';
import {modelEvidenceMarkup} from './message-content.js';
import {actionsOf,createConversationOptions,WORKING} from './conversation-options.js';
import {watchEdges} from './side-panel.js';
import {escapeHTML as esc,icon} from './ui.js';

const list=value=>Array.isArray(value)?value:[];
const idOf=person=>String(person?.id||person?.profile||'');
export const nameOf=person=>String(person?.name||person?.display_name||'Agente');
const roleOf=person=>String(person?.role||person?.title||'');
const NARROW='(max-width: 760px)',ROOMY='(min-width: 1280px)',ABOUT_KEY='doers-conversation-about',LIST_KEY='doers-conversation-list',FOLD_KEY='doers-conversation-folded',PAST='#reunioes',AWAY='#arquivadas',FEW=5;
const BUSY=new Set(['waiting_approval','waiting_for_approval','awaiting_approval']);
const SUGGESTIONS=['O que você pode fazer por mim?','Me ajude a organizar as prioridades da semana','Quero te ensinar como fazemos algo aqui'];
const ABOUT_ICON='<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="3"/><path d="M15 4v16"/></svg>';
const LIST_ICON='<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="3"/><path d="M9 4v16"/></svg>';
const FILES_ICON='<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8Z"/><path d="M14 3v5h5M9 13h6M9 17h4"/></svg>';
const BACK_ICON='<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m14 5-7 7 7 7"/></svg>';

const date=value=>{const day=new Date(value);return value&&!Number.isNaN(day.valueOf())?day:null;};
const startOfDay=day=>new Date(day.getFullYear(),day.getMonth(),day.getDate()).valueOf();
const daysAgo=(day,now)=>Math.round((startOfDay(now)-startOfDay(day))/86400000);
const hour=value=>date(value)?.toLocaleTimeString('pt-BR',{hour:'2-digit',minute:'2-digit'})||'';
/** Short time for the list: the hour today, then "ontem", the weekday and the date. */
export function shortTime(value,now=new Date()){
 const day=date(value);if(!day)return '';
 const ago=daysAgo(day,now);
 if(ago<=0)return hour(value);
 if(ago===1)return 'ontem';
 if(ago<7)return day.toLocaleDateString('pt-BR',{weekday:'short'}).replace('.','');
 return day.toLocaleDateString('pt-BR',{day:'2-digit',month:'2-digit',...(day.getFullYear()===now.getFullYear()?{}:{year:'2-digit'})});
}
function dayLabel(value,now=new Date()){
 const day=date(value);if(!day)return '';
 const ago=daysAgo(day,now);
 return ago<=0?'Hoje':ago===1?'Ontem':day.toLocaleDateString('pt-BR',{day:'numeric',month:'long',...(day.getFullYear()===now.getFullYear()?{}:{year:'numeric'})});
}
const plain=text=>String(text||'').replace(/```[\s\S]*?(```|$)/g,' ').replace(/\[([^\]]+)\]\([^)]*\)/g,'$1').replace(/^\s*(?:#{1,6}|[-*+>]|\d+[.)])\s+/gm,'').replace(/[*`_]{1,3}/g,'').replace(/\s+/g,' ').trim();
export const awaits=conversation=>list(conversation.runs).some(run=>run.approval)||BUSY.has(conversation.status);
/** What the person needs to know about a conversation before opening it. */
export function conversationPreview(conversation,running){
 if(awaits(conversation))return 'Precisa da sua decisão';
 if(running)return conversation.kind==='meeting'?'Reunião em andamento':'Trabalhando nisso…';
 if(conversation.kind==='meeting')return conversation.result_unread?'Resultado pronto para você revisar':conversation.meeting_state==='closed'?'Encerrada':conversation.meeting_state==='needs_attention'?'Precisa de atenção':conversation.result?'Resultado salvo':'Reunião aberta';
 if(['failed','error'].includes(conversation.status))return 'Não terminou. Abra para ver';
 const last=list(conversation.messages).filter(message=>message.text||list(message.attachments).length).at(-1);
 if(!last)return 'Sem mensagens ainda';
 return ((last.role==='user'?'Você: ':'')+(plain(last.text)||'Arquivo')).slice(0,140);
}

export function face(person,size=''){
 const label=nameOf(person);
 return `<span class="cv-face ${size}" aria-hidden="true">${person?.appearance?renderAgentPortrait(person.appearance):`<b>${esc(label.trim().slice(0,1).toLocaleUpperCase('pt-BR')||'A')}</b>`}</span>`;
}

// A repaint keeps the portrait already drawn instead of flashing the simple one.
export function keepPortraits(previous,next){
 const drawn=new Map(Array.from(previous.querySelectorAll('[data-portrait-rendered]'),node=>[node.dataset.portraitSignature,node]));
 for(const node of next.querySelectorAll('[data-agent-portrait]')){const ready=drawn.get(node.dataset.portraitSignature);if(ready)node.replaceWith(ready.cloneNode(true));}
}

// Which model answered matters to few people, so it is said once here and not under every message.
function lastAnswerModel(conversation){
 const answer=list(conversation?.messages).findLast(message=>message.role==='assistant'&&message.model_evidence);
 const evidence=answer?modelEvidenceMarkup(answer,list(conversation.profile_ids)[0]):'';
 return evidence?`<p class="cv-model-used">Na última resposta: ${evidence}</p>`:'';
}

// Controls that a repaint replaces, so the keyboard stays where the person left it.
const HELD=['data-cv','data-cv-area','data-agent-new','data-cv-fold','data-cv-rest','data-channel','data-oa','data-files-open','data-cv-menu','data-cv-do'];
function hold(roots){
 const find=selector=>roots.map(root=>root.querySelector(selector)).find(Boolean),active=document.activeElement,panel=find('.cv-about'),scroll=panel?.scrollTop||0;
 const attribute=roots.some(root=>root.contains(active))&&HELD.find(name=>active.hasAttribute(name));
 const inside=!!panel?.contains(active),place=inside?'.cv-about ':active?.closest?.('.cv-header')?'.cv-header ':active?.closest?.('.cv-list')?'.cv-list ':active?.closest?.('.cv-who')?'.cv-who ':'';
 const selector=active&&active===panel?'.cv-about':attribute?`${place}[${attribute}="${CSS.escape(active.getAttribute(attribute))}"]`:'';
 return ()=>{
  const next=find('.cv-about');if(next&&next!==panel)next.scrollTop=scroll;
  if(active?.isConnected||!selector&&!inside)return false;
  const target=(selector&&find(selector))||(inside&&!next?.hidden?next:null);
  target?.focus({preventScroll:true});return !!target;
 };
}

function createLayout({chat,listHost,docked,userName,onRoute,onAbout,onList,onAway,onPainted,team:roster,channels,share}){
 let synced='',searching=false,atHand='',before=null;
 const folded=new Set(),whole=new Set();
 try{for(const id of list(JSON.parse(localStorage.getItem(FOLD_KEY)||'[]')))folded.add(String(id));}catch{/* The list still works without storage. */}
 const people=(view,conversation)=>list(conversation?.profile_ids).map(pid=>view.people.find(person=>idOf(person)===pid)||{id:pid,name:view.profileName(pid)});
 /** The options appear only where the person points; the row itself stays clean. */
 const line=(view,item,named=false)=>`<div class="cv-line">${row(view,item,named)}${view.valid?`<button type="button" class="cv-dots" data-cv-menu="${esc(item.id)}" aria-label="Opções de ${esc(item.title||'Conversa')}" aria-haspopup="menu" aria-expanded="false" title="Opções" ${view.sending?'disabled':''}>${icon('more')}</button>`:''}</div>`;
 function row(view,item,named=false){
  const team=people(view,item),running=view.isRunning(item),urgent=awaits(item)||item.result_unread,open=!channels.active()&&item.id===view.conversationId;
  const title=item.title||(item.kind==='meeting'?'Reunião':'Conversa');
  // Under its agent a conversation is only its title, and says more when there is something to know.
  if(item.kind!=='meeting'){
   const news=awaits(item)||running||['failed','error'].includes(item.status);
   return `<button type="button" class="cv-row is-session" data-conversation="${esc(item.id)}" data-urgent="${urgent}" data-history-unread="${!!item.result_unread}" data-history-search="${esc(view.searchable(title+' '+team.map(nameOf).join(' ')))}" aria-current="${open?'page':'false'}" title="${esc(title)}" ${view.sending?'disabled':''}><span class="cv-row-text"><strong>${esc(title)}</strong>${news?`<small class="${running&&!awaits(item)?'is-working':''}">${esc(conversationPreview(item,running))}</small>`:named?`<small>${esc(team.map(nameOf).join(', '))}</small>`:''}</span><span class="cv-row-end">${urgent?'<i class="cv-dot" role="img" aria-label="Precisa de você"></i>':`<time>${esc(shortTime(item.updated_at||item.created_at))}</time>`}</span></button>`;
  }
  return `<button type="button" class="cv-row" data-conversation="${esc(item.id)}" data-urgent="${!!urgent}" data-history-unread="${!!item.result_unread}" data-history-search="${esc(view.searchable(title+' '+team.map(nameOf).join(' ')))}" aria-current="${open?'page':'false'}" ${view.sending?'disabled':''}><span class="cv-face" aria-hidden="true">${icon('group')}</span><span class="cv-row-text"><strong>${esc(title)}</strong><small class="${running&&!awaits(item)?'is-working':''}"><span class="oa-sr-only">${esc(team.map(nameOf).join(', '))}. </span>${esc(conversationPreview(item,running))}</small></span><span class="cv-row-end"><time>${esc(shortTime(item.updated_at||item.created_at))}</time>${urgent?'<i class="cv-dot" role="img" aria-label="Precisa de você"></i>':''}</span></button>`;
 }
 function agent(view,{person,items,known}){
  const pid=esc(idOf(person)),name=esc(nameOf(person)),top=`${face(person,'is-agent')}<span class="cv-agent-text"><strong><span>${name}</span>${items.length?icon('down'):''}</strong>${roleOf(person)?`<small>${esc(roleOf(person))}</small>`:''}</span>`;
  return `<div class="cv-agent" role="group" aria-label="${name}" data-cv-group="${pid}"><div class="cv-agent-top">${items.length?`<button type="button" class="cv-agent-name" data-cv-fold="${pid}" aria-expanded="true" aria-controls="cv-with-${pid}">${top}<i class="cv-dot" role="img" aria-label="Uma conversa precisa de você" hidden></i></button>`:`<div class="cv-agent-name">${top}</div>`}${known?`<button type="button" class="cv-icon" data-agent-new="${pid}" aria-label="Nova conversa com ${name}" title="Nova conversa com ${name}" ${!view.valid||view.sending?'disabled':''}>${icon('plus')}</button>`:''}</div>${items.length?`<div class="cv-sessions" id="cv-with-${pid}">${items.map(item=>line(view,item)).join('')}<button type="button" class="cv-rest" data-cv-rest="${pid}" hidden></button></div>`:''}</div>`;
 }
 /** Every agent with its conversations, in the order of the team. One that left keeps its conversations at the end. */
 function agents(view){
  const groups=new Map(view.people.map(person=>[idOf(person),{person,items:[],known:true}]));
  for(const item of view.history){const pid=String(list(item.profile_ids)[0]||'');if(!groups.has(pid))groups.set(pid,{person:people(view,item)[0]||{},items:[]});groups.get(pid).items.push(item);}
  return [...groups.values()].map(group=>agent(view,group)).join('');
 }
 /** Meetings held before the channels. They wait folded at the end, and only where there are any. */
 const past=view=>view.past.length?`<div class="cv-agent cv-channels cv-past" role="group" aria-label="Reuniões antigas" data-cv-group="${PAST}"><div class="cv-agent-top"><button type="button" class="cv-section" data-cv-fold="${PAST}" aria-expanded="false" aria-controls="cv-past">Reuniões antigas${icon('down')}<i class="cv-dot" role="img" aria-label="Uma reunião precisa de você" hidden></i></button></div><div class="cv-sessions is-channels" id="cv-past">${view.past.map(item=>row(view,item)).join('')}${view.morePast?`<button type="button" class="cv-more" data-oa="more-past" ${view.loading||view.sending?'disabled':''}>Ver reuniões mais antigas</button>`:''}</div></div>`:'';
 /** One quiet line at the end of the list. What was put away is read only when somebody opens it. */
 function away(view){
  if(!view.awayCount)return '';
  const waiting=view.awayProblem?'<p class="cv-none">Não deu para carregar agora. <button type="button" class="cv-retry" data-oa="more-away">Tentar de novo</button></p>':view.away.length?'':'<p class="cv-none" role="status">Carregando…</p>';
  return `<div class="cv-agent cv-channels cv-past" role="group" aria-label="Arquivadas" data-cv-group="${AWAY}"><div class="cv-agent-top"><button type="button" class="cv-section" data-cv-fold="${AWAY}" aria-expanded="false" aria-controls="cv-away">Arquivadas <span class="cv-count">${view.awayCount}</span>${icon('down')}<i class="cv-dot" hidden></i></button></div><div class="cv-sessions is-channels" id="cv-away">${view.away.map(item=>line(view,item,view.people.length>1)).join('')}${waiting}${view.moreAway&&!view.awayProblem?'<button type="button" class="cv-more" data-oa="more-away">Ver mais antigas</button>':''}</div></div>`;
 }
 // Everything starts open, except what is over: for the old meetings the browser keeps that the person opened them.
 const unfolded=pid=>folded.has(pid)===(pid===PAST||pid===AWAY);
 const groupsNow=()=>[chat,listHost].flatMap(root=>root?[...root.querySelectorAll('[data-cv-group]')]:[]),count=group=>group.querySelectorAll('.cv-row').length;
 /** Folds each agent as the person left it. A search looks everywhere, and the open conversation never disappears. */
 function sift(now=searching){
  searching=now;
  const groups=groupsNow();
  // Older conversations were asked for: the agents that received them show everything.
  if(before&&groups.some(group=>count(group)>(before.get(group.dataset.cvGroup)||0))){for(const group of groups)if(count(group)>(before.get(group.dataset.cvGroup)||0))whole.add(group.dataset.cvGroup);before=null;}
  for(const group of groups){
   const pid=group.dataset.cvGroup,rows=[...group.querySelectorAll('.cv-row')],open=unfolded(pid),section=pid.startsWith('#'),all=section||whole.has(pid);
   if(!searching)rows.forEach((row,index)=>{row.hidden=(row.getAttribute('aria-current')!=='page'||pid===AWAY)&&(!open||index>=FEW&&!all)&&row.dataset.news!=='true';});
   group.hidden=searching&&!rows.some(row=>!row.hidden);
   const toggle=group.querySelector('[data-cv-fold]'),rest=group.querySelector('[data-cv-rest]'),away=rows.filter(row=>row.hidden);
   if(!toggle)continue;
   toggle.disabled=searching;toggle.setAttribute('aria-expanded',String(searching||open));
   toggle.querySelector('.cv-dot').hidden=searching||!away.some(row=>row.dataset.urgent==='true');
   if(section){for(const extra of group.querySelectorAll('.cv-none,.cv-more'))extra.hidden=!open;continue;}
   rest.hidden=searching||!open||!away.length&&(!all||rows.length<=FEW);rest.textContent=all?'Ver menos':`Ver mais ${away.length}`;rest.setAttribute('aria-expanded',String(all));
  }
 }
 function fold(event){
  if(event.target.closest('[data-oa="more-history"]'))before=new Map(groupsNow().map(group=>[group.dataset.cvGroup,count(group)]));
  const toggle=event.target.closest('[data-cv-fold]'),rest=event.target.closest('[data-cv-rest]');if(!toggle&&!rest)return;
  const kept=toggle?folded:whole,pid=toggle?toggle.dataset.cvFold:rest.dataset.cvRest;
  if(!kept.delete(pid))kept.add(pid);
  if(toggle)try{localStorage.setItem(FOLD_KEY,JSON.stringify([...folded].filter(id=>id!==AWAY)));}catch{/* Same as above. */}
  sift();
  // Only what the person has just opened moves; the list is drawn again at every change.
  event.target.closest('[data-cv-group]').querySelector('.cv-sessions').classList.toggle('is-unfolding',toggle?unfolded(pid):whole.has(pid));
  if(toggle&&pid===AWAY&&unfolded(pid))onAway();
 }
 const skeleton='<div class="cv-skeleton" role="status"><span class="oa-sr-only">Carregando suas conversas…</span>'+'<i></i>'.repeat(4)+'</div>';
 function rows(view){
  const none='<p class="cv-empty" data-no-match role="status" hidden>Nada encontrado nas conversas já carregadas.</p>';
  const top=view.booted?channels.section({searchable:view.searchable,canCreate:view.valid}):'';
  if(view.history.length||view.past.length||view.awayCount)return top+agents(view)+past(view)+away(view)+none;
  if(view.loading||!view.booted)return skeleton;
  if(view.readProblem)return '<div class="cv-empty"><p>Não deu para carregar a lista agora. Vamos tentar de novo em instantes.</p><button type="button" class="cv-retry" data-oa="reload">Tentar de novo</button></div>';
  return top+agents(view)+'<p class="cv-empty"><strong>Nenhuma conversa ainda</strong>Escreva para um agente e ela aparece aqui.</p>';
 }
 const filters=view=>view.unread||view.reviewOnly?`<div class="cv-filter" role="group" aria-label="Filtrar conversas"><button type="button" class="cv-chip" data-oa="review-filter" aria-pressed="${view.reviewOnly}">Para revisar <b>${view.unread}</b></button></div>`:'<div class="cv-filter" hidden></div>';
 // With the list put away, a decision that waits in another conversation or meeting still shows here.
 // The list is read one kind at a time; open meetings come along with every reading.
 const others=view=>view.all.some(item=>item.id!==view.conversationId&&awaits(item));
 const header=(view,title,detail,portrait)=>`<header class="cv-header"><button type="button" class="cv-icon cv-show-list" data-cv="list-show" aria-label="Mostrar conversas${others(view)?'. Outra conversa precisa da sua decisão':''}" title="Mostrar conversas">${LIST_ICON}${others(view)?'<span class="cv-dot"></span>':''}</button><button type="button" class="cv-icon cv-back" data-oa="sidebar-open" aria-label="Voltar para a lista">${BACK_ICON}</button>${portrait}<div class="cv-heading"><h1 id="oa-title">${esc(title)}</h1><p>${esc(detail)}</p></div><button type="button" class="cv-icon" data-files-open aria-label="Arquivos desta conversa" title="Arquivos desta conversa" aria-expanded="false" hidden>${FILES_ICON}</button><button type="button" class="cv-icon" data-cv="about" aria-label="Sobre a conversa" title="Sobre a conversa" aria-controls="cv-about" aria-expanded="false">${ABOUT_ICON}</button></header>`;
 return {share,
  listHost,docked,onRoute,hour,hold,sift,fold,showsAway:()=>unfolded(AWAY),
  pieces:['.cv-new','.cv-filter','.cv-rows','.cv-header','.cv-about','.oa-delivery','.oa-live-support','.oa-messages','.oa-feedback','.oa-document'],
  list:view=>`<section class="cv-list" id="cv-list" aria-label="Suas conversas"><div class="cv-list-top"><h2 class="cv-list-title" lang="en">Chat</h2><button type="button" class="cv-new" data-oa="new" aria-label="Nova conversa" title="Nova conversa" ${!view.valid||view.sending?'disabled':''}>${icon('plus')}</button><button type="button" class="cv-icon cv-hide-list" data-cv="list-hide" aria-label="Recolher conversas" title="Recolher conversas">${LIST_ICON}</button></div><label class="cv-search">${icon('search')}<input type="search" name="history-search" aria-label="Buscar nas suas conversas" placeholder="Buscar" autocomplete="off" value="${esc(view.historyQuery)}"><kbd aria-hidden="true">${/Mac|iPhone|iPad/.test(globalThis.navigator?.platform||'')?'⌘K':'Ctrl K'}</kbd></label>${filters(view)}<div class="cv-rows">${rows(view)}${view.moreChats?`<button type="button" class="cv-more" data-oa="more-history" ${view.loading||view.sending?'disabled':''}>Ver conversas mais antigas</button>`:''}</div></section>`,
  header(view){
   if(view.opening)return header(view,'Abrindo a conversa…','',`<span class="cv-face" aria-hidden="true">${icon('chat')}</span>`);
   const {c}=view,team=c?people(view,c):view.kind==='chat'&&view.selected&&!view.opening?[view.selected]:[],meeting=view.kind==='meeting';
   const state=c&&awaits(c)?'precisa da sua decisão':view.running?meeting?view.meetingPhase(c):'trabalhando agora':c&&meeting?view.meetingPhase(c):!meeting?roleOf(team[0]):'';
   return header(view,c?c.title||(meeting?'Reunião':'Conversa'):'Nova conversa',[team.map(nameOf).join(', '),state].filter(Boolean).join(' · '),meeting?`<span class="cv-face" aria-hidden="true">${icon('group')}</span>`:face(team[0]));
  },
  about(view){
   const {c}=view,team=c?people(view,c):view.kind==='chat'&&view.selected&&!view.opening?[view.selected]:[],agent=view.kind==='chat'?team[0]:null,known=agent&&view.people.some(person=>idOf(person)===idOf(agent)),ours=c&&c.kind!=='meeting'&&view.valid;
   // The time is written after the repaint: on its own it must not replace the panel under the person's hand.
   synced=view.readProblem?'Sem conexão com o histórico':view.lastRead?`Atualizado às ${hour(view.lastRead)}`:'Atualizando…';
   return `<aside class="cv-about" id="cv-about" aria-label="Sobre a conversa" tabindex="-1" hidden><div class="cv-about-top"><h2>Na conversa</h2><button type="button" class="cv-icon" data-cv="about" aria-label="Fechar">${icon('close')}</button></div><ul class="cv-team">${team.map(person=>`<li>${face(person,'is-small')}<span><strong>${esc(nameOf(person))}</strong>${roleOf(person)?`<small>${esc(roleOf(person))}</small>`:''}</span></li>`).join('')}<li><span class="cv-you" aria-hidden="true">${esc(initial(userName()))}</span><span><strong>Você</strong></span></li></ul><p class="cv-privacy">No painel, só você vê esta conversa. O que ${team.length===1?esc(nameOf(team[0]))+' aprende':'os agentes aprendem'} aqui vale para toda a equipe.</p>${known?`<h2>Sobre ${esc(nameOf(agent))}</h2><nav class="cv-links" aria-label="Sobre ${esc(nameOf(agent))}">${[['knowledge','memory','O que sabe e quais regras segue'],['integrations','plug','Ferramentas que pode usar'],['routines','calendar','Routines']].map(([area,symbol,label])=>`<button type="button" data-cv-area="${area}" data-cv-agent="${esc(idOf(agent))}">${icon(symbol)}<span>${label}</span>${icon('chevron')}</button>`).join('')}</nav>`:''}${view.canRecord||ours?`<h2>Desta conversa</h2><div class="cv-links">${view.canRecord?`<button type="button" data-oa="record-work" ${view.sending?'disabled':''}>${icon('check')}<span>Criar uma tarefa</span>${icon('chevron')}</button>`:''}${ours?actionsOf(c).map(([action,label,glyph])=>`<button type="button" class="${action==='delete'?'is-danger':''}" data-cv-do="${action}" ${view.sending||view.running?'disabled':''}>${glyph}<span>${label}</span></button>`).join(''):''}</div>${ours&&view.running?`<p class="cv-privacy">${WORKING}</p>`:''}`:''}${lastAnswerModel(c)}<p class="cv-sync"><span></span><button type="button" data-oa="reload" ${view.sending?'disabled':''}>Atualizar</button></p></aside>`;
  },
  intro(view){
   if(view.opening)return '<div class="cv-hello" role="status"><span class="oa-sr-only">Abrindo a conversa…</span></div>';
   if(!view.booted&&view.loading||!view.people.length&&view.loading)return '<div class="cv-hello" role="status"><span class="oa-sr-only">Abrindo suas conversas…</span></div>';
   if(!view.people.length)return `<div class="cv-hello" role="status">${roster.empty()?'<h2>Nenhum agente por aqui ainda</h2><p>Peça ao responsável para liberar um agente nesta empresa.</p>':'<span class="oa-sr-only">Abrindo sua equipe…</span>'}</div>`;
   const agent=view.selected,others=view.people.length>1,role=roleOf(agent).replace(/[.\s]+$/,'');
   return `<div class="cv-hello">${face(agent,'is-large')}<h2>${agent?`Oi, eu sou ${esc(nameOf(agent))}`:'Com quem você quer falar?'}</h2><p>${agent?`${role?esc(role)+'. ':''}Peça como pediria a um colega.`:'Escolha um agente da equipe para começar.'}</p>${others?`<div class="cv-who" role="group" aria-label="Com quem você quer falar">${view.people.map(person=>`<button type="button" class="cv-chip has-face" data-agent-new="${esc(idOf(person))}" aria-pressed="${idOf(person)===idOf(agent)}" ${view.sending?'disabled':''}>${face(person,'is-small')}${esc(nameOf(person))}</button>`).join('')}</div>`:''}${agent&&view.valid?`<div class="cv-suggestions">${SUGGESTIONS.map(text=>`<button type="button" data-suggest="${esc(text)}">${esc(text)}</button>`).join('')}</div>`:''}<p class="oa-shared-notice">O que este agente aprende aqui vale para toda a equipe. Não conte assuntos particulares nem senhas.</p></div>`;
  },
  placeholder:view=>{const person=view.c?people(view,view.c)[0]:view.selected;return person?'Peça algo para '+nameOf(person):'Escreva sua mensagem';},
  avatar:person=>person?face(person):`<span class="cv-you" aria-hidden="true">${esc(initial(userName()))}</span>`,
  day:(message,previous)=>{const label=dayLabel(message.created_at);return label&&label!==dayLabel(previous?.created_at)?`<p class="cv-day">${esc(label)}</p>`:'';},
  keepPortraits,
  painted(host){onAbout.sync();onList.sync();onPainted();const now=[host,listHost].map(root=>root?.querySelector('.cv-row[aria-current="page"]')).find(Boolean),id=now?.dataset.conversation||'';if(id!==atHand){atHand=id;if(now)window.requestAnimationFrame?.(()=>now.isConnected&&now.scrollIntoView?.({block:'nearest'}));}const sync=host.querySelector('.cv-sync span');if(sync&&sync.textContent!==synced)sync.textContent=synced;const who=host.querySelector('.cv-who'),chosen=who?.querySelector('[aria-pressed="true"]');if(chosen&&who.scrollWidth>who.clientWidth)who.scrollLeft=chosen.offsetLeft-who.offsetLeft-(who.clientWidth-chosen.offsetWidth)/2;void hydrateAgentPortraits(host);if(listHost)void hydrateAgentPortraits(listHost);},
 };
}
const initial=value=>Array.from(String(value||'').trim())[0]?.toLocaleUpperCase('pt-BR')||'V';

/** Conversations as a page of their own: the list sits in the platform menu on a computer and fills the phone. */
export function mountConversations(host,{listHost=null,route='',selectedProfile='',userName=()=>'',onRoute=()=>{},onOpenArea=()=>{},onRetryTeam=()=>{},...transport}={}){
 const events=new AbortController(),{signal}=events,media=query=>window.matchMedia?.(query)||{matches:false,addEventListener(){}};
 const narrow=media(NARROW),roomy=media(ROOMY);
 let preference=null;try{preference=localStorage.getItem(ABOUT_KEY);}catch{/* The panel still works without storage. */}
 let aboutOpen=roomy.matches&&preference!=='closed';
 const docked=()=>!!listHost&&!narrow.matches&&!document.body.classList.contains('sidebar-collapsed');
 host.innerHTML='<div class="cv-page"><div class="cv-notices"></div><div class="cv-body"><div class="cv-chat"></div><div class="cv-channel" hidden></div></div></div>';
 watchEdges(host,{signal});
 const chat=host.querySelector('.cv-chat'),pane=host.querySelector('.cv-channel'),shell=host.querySelector('.cv-page');
 // Open or closed is written after each repaint, so that toggling never makes the panel look changed.
 const about={sync(){
  chat.querySelector('.oa-hub')?.classList.toggle('has-about',aboutOpen);
  const panel=chat.querySelector('.cv-about');if(panel)panel.hidden=!aboutOpen;
  for(const button of chat.querySelectorAll('.cv-header [data-cv="about"]'))button.setAttribute('aria-expanded',String(aboutOpen));
 }};
 function setAbout(open,{focus=true}={}){
  if(open===aboutOpen)return;
  aboutOpen=open;about.sync();
  // Only the opening moves; a panel redrawn while the agent works stays still.
  chat.querySelector('.cv-about')?.classList.toggle('is-opening',open);
  if(roomy.matches)try{localStorage.setItem(ABOUT_KEY,open?'open':'closed');}catch{/* Same as above. */}
  if(focus)(open?chat.querySelector('.cv-about'):chat.querySelector('.cv-header [data-cv="about"]'))?.focus({preventScroll:true});
 }
 // Putting the list away leaves only the open conversation. The phone has its own way of moving between the two.
 let listAway=false;try{listAway=localStorage.getItem(LIST_KEY)==='closed';}catch{/* Same as above. */}
 const conversationList={sync(){chat.querySelector('.oa-hub')?.classList.toggle('is-list-away',listAway);shell.classList.toggle('is-list-away',listAway);shell.classList.toggle('is-docked',docked());if(listHost)listHost.hidden=listAway;}};
 function setList(away,{focus=true}={}){
  listAway=away;conversationList.sync();
  // Only bringing it back moves; the list is drawn again at every change of conversation.
  (docked()?listHost:chat).querySelector('.cv-list')?.classList.toggle('is-returning',!away);
  try{localStorage.setItem(LIST_KEY,away?'closed':'open');}catch{/* Same as above. */}
  if(focus)(away?(channels.active()?pane:chat).querySelector('[data-cv="list-show"]'):(docked()?listHost:chat).querySelector('[data-cv="list-hide"]'))?.focus({preventScroll:true});
 }
 const onList=event=>{const button=event.target.closest('[data-cv="list-hide"],[data-cv="list-show"]');if(button)setList(button.dataset.cv==='list-hide');};
 chat.addEventListener('click',onList,{signal});pane.addEventListener('click',onList,{signal});listHost?.addEventListener('click',onList,{signal});
 let address=route,teamKnown=false,teamEmpty=false;
 let options=null;
 const layout=createLayout({onAway:()=>void actions.readAway(),onPainted:()=>options?.sync(),chat,listHost,docked,userName,onAbout:about,onList:conversationList,team:{empty:()=>teamEmpty},channels:{active:()=>channels.active(),section:options=>channels.section(options)},share:{channels:()=>channels.writable(),sent:arrive,tell:text=>options.tell(text)},
  // With a channel open the conversation behind it keeps reading, but only the person changes the address.
  onRoute:(id,options)=>{if(channels.active())return;address=id;onRoute(id,options);}});
 chat.addEventListener('click',layout.fold,{signal});listHost?.addEventListener('click',layout.fold,{signal});
 let actions=null;
 options=createConversationOptions({signal,conversation:id=>actions.conversation(id),agentName:item=>item.agent,keep:(action,payload)=>actions.keep(action,payload)});
 // Before the conversation answers the same click: holding a row does not open it.
 for(const root of [chat,listHost])if(root)options.watch(root);
 const channels=createChannels({pane,onWork:transport.onWork,ask:(action,payload)=>transport.onAction(action,payload),
  kit:{face,nameOf,idOf,hour,dayLabel,keepPortraits,LIST_ICON,BACK_ICON},onChange:()=>{if(actions)actions.update();},
  onRoute:(target,options)=>{if(!channelPlace(target))leaveChannel();address=target;onRoute(target,options);}});
 function showChannel(target){actions?.putAway();shell.classList.add('has-channel');pane.hidden=false;channels.open(target);actions?.update();}
 /** What was sent opens in its channel, in sight. */
 function arrive(channel,post,{here}){
  if(here&&!channels.active()){address='canal-'+channel.id;onRoute(address);channels.arrived(post);showChannel(address);channels.focus();}
  options.tell(`Enviado para #${channel.name}`);
 }
 function leaveChannel(){if(!channels.active())return;channels.close();shell.classList.remove('has-channel');pane.hidden=true;actions?.update();}
 // Runs before the conversation answers the same click, so that it finds the channel already closed.
 const pick=event=>{
  const channel=event.target.closest('[data-channel]');
  if(channel){event.stopPropagation();const target='canal-'+channel.dataset.channel;if(address!==target){address=target;onRoute(target);}showChannel(target);return;}
  const other=event.target.closest('[data-conversation],[data-agent-new],[data-oa="new"]');
  if(!other||other.disabled||!channels.active())return;
  leaveChannel();address=other.dataset.conversation||'new';onRoute(address);
 };
 chat.addEventListener('click',pick,{signal,capture:true});listHost?.addEventListener('click',pick,{signal,capture:true});
 actions=mountOfficeActions(chat,{...transport,selectedProfile,layout,onStateChange:state=>{channels.enable(state?.channels===true);transport.onStateChange?.(state);}});
 if(channelPlace(route))showChannel(route);else if(route)actions.route(route);
 chat.addEventListener('click',event=>{
  if(event.target.closest('[data-cv="about"]')){setAbout(!aboutOpen);return;}
  const own=event.target.closest('[data-cv-do]');
  if(own){if(!roomy.matches)setAbout(false,{focus:false});void options.run(own.dataset.cvDo,actions.openId());return;}
  const area=event.target.closest('[data-cv-area]');
  if(area){onOpenArea(area.dataset.cvArea,area.dataset.cvAgent);return;}
  if(aboutOpen&&!roomy.matches&&!event.target.closest('.cv-about'))setAbout(false,{focus:false});
 },{signal});
 chat.addEventListener('keydown',event=>{if(event.key==='Escape'&&aboutOpen&&!roomy.matches){event.preventDefault();event.stopPropagation();setAbout(false);}},{signal});
 document.addEventListener('keydown',event=>{
  if(event.key.toLowerCase()!=='k'||!(event.metaKey||event.ctrlKey)||event.altKey||event.shiftKey)return;
  if(listAway&&!narrow.matches&&host.getClientRects().length)setList(false,{focus:false});
  const search=(docked()?listHost:chat).querySelector('[name="history-search"]');
  if(!search?.getClientRects().length)return;
  event.preventDefault();search.focus();search.select();
 },{signal});
 const relayout=()=>actions.relayout();
 const routeTo=target=>{address=target;if(channelPlace(target)){showChannel(target);return;}leaveChannel();if(!roomy.matches)setAbout(false,{focus:false});actions.route(target);};
 // Turning the phone keeps the open conversation in front.
 narrow.addEventListener('change',()=>{relayout();if(narrow.matches&&!channels.active())actions.route(address);},{signal});
 const notices=host.querySelector('.cv-notices');
 notices.addEventListener('click',event=>{if(event.target.closest('[data-retry-team]'))onRetryTeam();},{signal});
 function teamProblem(show){
  const note=notices.querySelector('[data-team-problem]');
  if(!show){note?.remove();return;}
  if(!note)notices.insertAdjacentHTML('afterbegin','<div class="live-note" data-team-problem role="status">Não deu para carregar sua equipe agora. Vamos tentar de novo em instantes. <button type="button" class="cv-retry" data-retry-team>Tentar de novo</button></div>');
 }
 roomy.addEventListener('change',()=>{setAbout(roomy.matches&&preference!=='closed',{focus:false});},{signal});
 return {
  getAssistantContext:()=>channels.active()?null:actions.getAssistantContext(),
  openConversation:routeTo,
  route:routeTo,
  relayout,
  update(payload,{error=''}={}){
   const profiles=list(payload?.profiles).filter(person=>person.visible!==false);
   if(payload){teamKnown=true;teamProblem(false);}else if(error&&!teamKnown)teamProblem(true);
   const empty=!!payload&&!profiles.length;
   if(profiles.length)channels.update(profiles);
   if(profiles.length)actions.update({profiles,selectedProfile:profiles.some(person=>idOf(person)===selectedProfile)?selectedProfile:undefined});
   if(empty!==teamEmpty&&(payload||teamEmpty)){teamEmpty=empty;if(empty)actions.update();}
  },
  destroy(){options.destroy();events.abort();channels.destroy();actions.destroy();host.innerHTML='';if(listHost)listHost.hidden=false;},
 };
}
