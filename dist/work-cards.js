import {escapeHTML as esc,icon} from './ui.js';

/* A link to a task, a page or a database of the panel is a card in the conversation. The message keeps only the link,
 * so the card always shows the item as it is now, and only to who may see it. */
const UUID='[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}';
const PLACE={task:'tasks',page:'pages',database:'databases'},KIND=Object.fromEntries(Object.entries(PLACE).map(([kind,place])=>[place,kind]));
const ADDRESS=new RegExp(`^#work/(tasks|pages|databases)/(${UUID})$`);
export const WORK_NAME={task:'Tarefa',page:'Página',database:'Base de dados'};
export const WORK_STATUS={todo:'A fazer',in_progress:'Em andamento',waiting:'Para revisar',completed:'Concluído',cancelled:'Cancelado'};
export const workHash=(kind,id)=>`#work/${PLACE[kind]}/${id}`;
export const workLink=(kind,id)=>location.origin+location.pathname+workHash(kind,id);
export const refOf=(kind,id)=>kind+':'+id;
export const splitRef=ref=>{const at=ref.indexOf(':');return {kind:ref.slice(0,at),id:ref.slice(at+1)};};
/** The item an address of this panel opens. Agents write only the end of it, as they do not know where the panel is. Another panel's address, or a file inside a page, is only a link. */
export function workRef(value){
 const own=ADDRESS.exec(String(value).trim());if(own)return refOf(KIND[own[1]],own[2]);
 const here=globalThis.location;if(!here)return '';
 let url;try{url=new URL(String(value).trim());}catch{return '';}
 const found=url.origin===here.origin&&(url.pathname===here.pathname||url.pathname==='/')?ADDRESS.exec(url.hash):null;
 return found?refOf(KIND[found[1]],found[2]):'';
}
const GOOGLE=[[/^docs\.google\.com\/document\//,'Documento do Google','DOC','is-word'],[/^docs\.google\.com\/spreadsheets\//,'Planilha do Google','XLS','is-sheet'],[/^docs\.google\.com\/presentation\//,'Apresentação do Google','PPT','is-slides'],[/^docs\.google\.com\/forms\//,'Formulário do Google','FORM','is-form'],[/^drive\.google\.com\/(?:file|drive|open)\b/,'Google Drive','DRIVE','is-drive']];
function googleFile(value){
 let url;try{url=new URL(value);}catch{return null;}
 if(url.protocol!=='https:'||url.username||url.password||url.port)return null;
 const found=GOOGLE.find(([shape])=>shape.test(url.host+url.pathname));
 return found&&{href:url.href,name:found[1],badge:found[2],look:found[3]};
}
const OUT='<svg class="icon wc-out" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M14 5h5v5M19 5l-8 8M17 14v4a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V8a1 1 0 0 1 1-1h4"/></svg>';
const LOCK='<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="5" y="10.5" width="14" height="9.5" rx="2.5"/><path d="M8.5 10.5V8a3.5 3.5 0 0 1 7 0v2.5"/></svg>';
export const workGlyph=kind=>icon(kind==='task'?'check':kind==='database'?'table':'document');

const placeText=kind=>WORK_NAME[kind]+' do Work';
/** The place of an item inside a sentence. Until its name arrives it says what it is. */
export function workAnchor(ref,label=''){
 const {kind,id}=splitRef(ref),named=label&&!workRef(label);
 return `<a class="oa-link wc-link" data-work-ref="${esc(ref)}"${named?' data-named':''} href="${workHash(kind,id)}">${esc(named?label:placeText(kind))}</a>`;
}
const SOLE=/^\s*(?:\[([^[\]\n]+)\]\(((?:https?:\/\/|#work\/)[^\s()<>]+)\)|<?((?:https?:\/\/|#work\/)[^\s<>]+?)>?)\s*$/i;
/** A link alone in its line becomes a card. Anything else stays as text. */
export function cardLine(line){
 const found=SOLE.exec(line);if(!found)return '';
 const address=found[2]||found[3],ref=workRef(address);
 if(ref)return `<div class="wc-slot" data-work-card="${esc(ref)}">${workAnchor(ref,found[1])}</div>`;
 const file=googleFile(address);
 return file?`<div class="wc-slot"><a class="wc-card" href="${esc(file.href)}" title="${esc(file.href)}" target="_blank" rel="noopener noreferrer"><span class="oa-file-badge ${file.look}" aria-hidden="true">${file.badge}</span><span class="wc-text"><strong>${esc(found[1]||file.name)}</strong><small>${found[1]?file.name+', abre':'Abre'} no Google</small></span>${OUT}</a></div>`:'';
}
/** What a person wrote is kept as typed; only the items of the panel gain a card or a name. */
export function personText(value){
 let out='',lines=[];
 const close=()=>{const text=lines.join('\n');lines=[];if(text.trim())out+=`<p>${text.split(/(https?:\/\/[^\s<>]+)/i).map((part,index)=>{
  if(!(index%2))return esc(part);
  const clean=part.replace(/[.,;:!?)\]]+$/,''),ref=workRef(clean);return ref?workAnchor(ref)+esc(part.slice(clean.length)):esc(part);
 }).join('')}</p>`;};
 for(const line of String(value??'').split('\n')){const card=cardLine(line);if(card){close();out+=card;}else lines.push(line);}
 close();return out||'<p></p>';
}

const ZONE='America/Sao_Paulo',dayKey=date=>new Intl.DateTimeFormat('en-CA',{timeZone:ZONE}).format(date);
/** When a task is due, in words. */
export function dueText(value,done=false,now=new Date()){
 const date=new Date(value||NaN);if(Number.isNaN(date.valueOf()))return null;
 const day=dayKey(date),today=dayKey(now),label=new Intl.DateTimeFormat('pt-BR',{timeZone:ZONE,day:'numeric',month:'short',...(day.slice(0,4)===today.slice(0,4)?{}:{year:'numeric'})}).format(date).replace(/ de /g,' ').replace('.','');
 if(done)return {text:label,late:false};
 return date<now&&day<today?{text:'Atrasada, '+label,late:true}:{text:day===today?'Vence hoje':label,late:false};
}
/** A plain date of a database has no hour, so no time zone may move it. */
const plainDay=value=>{const [,year,month,day]=/^(\d{4})-(\d{2})-(\d{2})/.exec(value||'')||[];return year?new Intl.DateTimeFormat('pt-BR',{timeZone:'UTC',day:'numeric',month:'short'}).format(new Date(Date.UTC(year,month-1,day))).replace(/ de /g,' ').replace('.',''):'';};
const TONES=6;
/** The usual situations say what they mean; a denial is always grey, so "Não concluído" is never green. Any other text keeps a colour of its own. */
const KNOWN=[
 [0,/^(nao|sem)\s/],
 [3,/^(confirmad|concluid|finalizad|aprovad|resolvid|pag|ativ|feit)[oa]s?$|^entregues?$/],
 [2,/^(pendentes?|a confirmar|aguardando|em espera|em revisao|em analise)$/],
 [5,/^(recusad|cancelad|atrasad|bloquead|reprovad|rejeitad|vencid)[oa]s?$/],
 [1,/^(em andamento|em progresso|fazendo)$/],
 [0,/^(a fazer|rascunho|arquivad[oa]s?|inativ[oa]s?)$/],
];
const plain=text=>String(text).normalize('NFD').replace(/[\u0300-\u036f]/g,'').trim().toLowerCase();
export const toneOf=text=>KNOWN.find(([,words])=>words.test(plain(text)))?.[0]??[...String(text)].reduce((sum,char)=>(sum*31+char.codePointAt(0))%997,7)%TONES;
export const pill=text=>`<span class="wc-pill is-${toneOf(text)}">${esc(text)}</span>`;
export const statusMark=status=>`<span class="wc-status is-${esc(status)}">${esc(WORK_STATUS[status]||status)}</span>`;
const records=count=>count===1?'1 registro':`${count} registros`;

// What a card says of an item that does not open.
const OFF={missing:[name=>name+' não encontrada','O item pode ter sido removido.'],restricted:[name=>name+' restrita','Peça acesso a quem enviou.'],trashed:[name=>name+' na lixeira','Quem edita pode restaurar no Work.']};

export function cardMarkup(card,{personName=()=>'',open=false,canEdit=false}={}){
 const ref=refOf(card.kind,card.id);
 if(card.unavailable){const [title,detail]=OFF[card.unavailable]||OFF.restricted;return `<div class="wc-card is-off"><span class="wc-badge">${card.unavailable==='restricted'?LOCK:workGlyph(card.kind)}</span><span class="wc-text"><strong>${title(card.kind==='database'?'Base':WORK_NAME[card.kind])}</strong><small>${detail}</small></span></div>`;}
 const attributes=`class="wc-open" data-work-open="${esc(ref)}" href="${workHash(card.kind,card.id)}" aria-current="${open}"`;
 if(card.kind==='task'){
  const done=card.status==='completed',due=dueText(card.due_at,['completed','cancelled'].includes(card.status)),who=personName(card);
  return `<div class="wc-card is-task${done?' is-done':''}">${canEdit?`<button type="button" class="wc-tick" data-work-tick="${esc(ref)}" aria-pressed="${done}" aria-label="${done?'Reabrir':'Concluir'}: ${esc(card.title)}" title="${done?'Reabrir':'Concluir'}"><i>${icon('check')}</i></button>`:`<span class="wc-tick" aria-hidden="true"><i>${icon('check')}</i></span>`}<a ${attributes}><span class="wc-text"><strong>${esc(card.title)}</strong><small class="wc-meta">${statusMark(card.status)}${who?`<span>${esc(who)}</span>`:''}${due?`<span${due.late?' class="is-late"':''}>${esc(due.text)}</span>`:''}</small></span></a></div>`;
 }
 if(card.kind==='page')return `<div class="wc-card"><a ${attributes}><span class="wc-badge">${card.emoji?esc(card.emoji):workGlyph('page')}</span><span class="wc-text"><strong>${esc(card.title)}</strong><small>${esc(card.path?.length?card.path.join(' / '):'Página')}${card.restricted?', restrita':''}</small></span></a></div>`;
 const rows=card.rows||[];
 return `<div class="wc-card is-base"><a ${attributes}><span class="wc-badge">${workGlyph('database')}</span><span class="wc-text"><strong>${esc(card.title)}</strong><small>Base de dados, ${records(card.total)}${card.restricted?', restrita':''}</small></span></a>${rows.length?`<ul>${rows.map(row=>`<li><span>${esc(row.title)}</span>${row.status?pill(row.status):''}${row.date?`<small>${esc(plainDay(row.date))}</small>`:''}</li>`).join('')}</ul>`:''}${card.total>rows.length?`<a class="wc-more" data-work-open="${esc(ref)}" href="${workHash(card.kind,card.id)}">Ver os ${records(card.total)}</a>`:''}</div>`;
}

const FRESH=10000,BATCH=40;
/** Fills the cards inside `host`. It reads them together, again while they are in sight, and never one by one. */
export function createWorkCards(host,{ask,agentName=id=>id,canEdit=()=>false,onOpen=null,onTick=()=>{},isOpen=()=>false,also=()=>[],steady=change=>change(),onRead=()=>{}}){
 const cards=new Map(),drawn=new WeakMap();let viewer='',reading=false,again=false,failedAt=0,dead=false,epoch=0;
 const personName=card=>card.assignee_profile_id?agentName(card.assignee_profile_id):card.assignee_user_id===viewer?'Você':card.assignee_name||'Colega';
 const spots=()=>[...host.querySelectorAll('[data-work-card],[data-work-ref]')];
 const get=ref=>cards.get(ref)?.card||null;
 function remember(result){viewer=result?.viewer_id||viewer;for(const card of result?.cards||[])cards.set(refOf(card.kind,card.id),{card,at:Date.now()});}
 /** Writes what is known. */
 function fill(){
  for(const spot of spots()){
   const ref=spot.dataset.workCard||spot.dataset.workRef,card=get(ref);if(!card)continue;
   if(spot.dataset.workRef){
    // The name follows the item, unless whoever wrote the link gave it another.
    const text=card.unavailable?card.unavailable==='missing'?'Item não encontrado':WORK_NAME[card.kind]+(card.unavailable==='trashed'?' na lixeira':' restrita'):card.title;
    if(!spot.closest('[data-work-card]')&&!spot.hasAttribute('data-named')&&spot.textContent!==text)spot.textContent=text;continue;
   }
   const html=cardMarkup(card,{personName,open:isOpen(ref),canEdit:canEdit()});if(drawn.get(spot)===html)continue;
   const active=document.activeElement,held=spot.contains(active)?active.hasAttribute('data-work-tick')?'[data-work-tick]':'[data-work-open]':'';
   spot.innerHTML=html;drawn.set(spot,html);
   if(held)spot.querySelector(held)?.focus({preventScroll:true});
  }
 }
 async function read(refs){
  reading=true;const mine=epoch;
  try{for(let index=0;index<refs.length;index+=BATCH){const result=await ask('work_cards',{refs:refs.slice(index,index+BATCH)});if(dead||mine!==epoch)return;remember(result);}failedAt=0;}
  // Whoever lost the access keeps nothing of what was read before.
  catch(error){if(dead||mine!==epoch)return;failedAt=Date.now();if([401,403,404].includes(error?.status)){for(const spot of spots())if(spot.dataset.workRef){if(cards.has(spot.dataset.workRef)&&!spot.closest('[data-work-card]')&&!spot.hasAttribute('data-named'))spot.textContent=placeText(splitRef(spot.dataset.workRef).kind);}else if(drawn.has(spot)){spot.innerHTML=workAnchor(spot.dataset.workCard);drawn.delete(spot);}cards.clear();}}
  finally{if(mine===epoch)reading=false;}
  if(dead||mine!==epoch)return;
  steady(fill);onRead();
  if(again){again=false;sync({now:true});}
 }
 /** Runs after every repaint of the messages. `now` asks again even for what was just read. */
 function sync({now=false}={}){
  if(dead)return;fill();
  if(document.hidden)return;if(reading){again||=now;return;}
  if(!now&&Date.now()-failedAt<FRESH)return;
  const old=Date.now()-FRESH,refs=[...new Set([...spots().map(spot=>spot.dataset.workCard||spot.dataset.workRef),...also()])].filter(ref=>now||(cards.get(ref)?.at||0)<old);
  if(refs.length)void read(refs);
 }
 const click=event=>{
  const tick=event.target.closest('[data-work-tick]');if(tick&&host.contains(tick)){event.preventDefault();onTick(tick.dataset.workTick,tick);return;}
  const link=event.target.closest('[data-work-open],[data-work-ref]');
  if(!link||!onOpen||event.button||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey)return;
  event.preventDefault();const ref=link.dataset.workOpen||link.dataset.workRef;if(!get(ref)?.unavailable)onOpen(ref,link);
 };
 host.addEventListener('click',click);
 return {sync,get,remember,personName,agentName,forget(){epoch++;reading=false;cards.clear();},destroy(){dead=true;host.removeEventListener('click',click);}};
}
