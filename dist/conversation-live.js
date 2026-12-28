/**
 * What an answer is doing, on the page of a conversation: a line that says it now, the steps behind
 * it and the text as it is written. The nodes live outside the page's repaint, so reading, focus and
 * what is open stay in place while the text grows.
 */
import {escapeHTML as esc,icon} from './ui.js';
// The server says something at least every 9 seconds. Beyond this, the reading is dead even if nobody closed it.
const SILENCE=20000;
const ENDED=new Set(['completed','failed','cancelled','interrupted']);
// icon, what was done, what is being done, and whether the detail is a file or command.
const ACTS={
 search:['search','Pesquisou na web','Pesquisando na web'],fetch:['external','Abriu','Abrindo'],browse:['external','Navegou em','Navegando em'],
 find:['search','Procurou','Procurando',true],read:['document','Leu','Lendo',true],write:['edit','Escreveu','Escrevendo',true],edit:['edit','Editou','Editando',true],
 run:['monitor','Rodou','Rodando',true],code:['monitor','Rodou um código','Rodando um código',true],delegate:['group','Pediu apoio','Pedindo apoio'],
 image:['spark','Criou uma imagem','Criando uma imagem'],look:['spark','Olhou uma imagem','Olhando uma imagem'],voice:['volume','Gravou um áudio','Gravando um áudio'],
 skill:['memory','Consultou a habilidade','Consultando a habilidade'],memory:['memory','Consultou a memória','Consultando a memória'],recall:['clock','Procurou em conversas anteriores','Procurando em conversas anteriores'],
 plan:['list','Organizou as etapas','Organizando as etapas'],routine:['calendar','Cuidou de uma rotina','Cuidando de uma rotina'],tools:['plug','Procurou a ferramenta certa','Procurando a ferramenta certa'],tool:['plug','Usou','Usando']};
const actOf=step=>ACTS[step.act]||ACTS.tool;
/** Without a detail, some verbs would hang in the air. */
const said=(step,now=false)=>{const verb=actOf(step)[now?2:1];if(step.detail)return verb;return {fetch:now?'Abrindo uma página':'Abriu uma página',browse:now?'Navegando na web':'Navegou na web',read:verb+' um arquivo',write:verb+' um arquivo',edit:verb+' um arquivo',run:verb+' um comando',tool:verb+' uma ferramenta',skill:now?'Consultando uma habilidade':'Consultou uma habilidade'}[step.act]||verb;};
export function lasting(seconds){const s=Math.max(0,Math.round(Number(seconds)||0));if(s<60)return s+' s';const m=Math.floor(s/60);return m<60?m+' min'+(s%60?' '+s%60+' s':''):Math.floor(m/60)+' h'+(m%60?' '+m%60+' min':'');}
/** Equal steps in a row say it once, with how many times. */
export function grouped(steps){const out=[];for(const step of steps){const last=out.at(-1);if(last&&step.state&&step.act===last.act&&step.state===last.state&&(step.detail||'')===(last.detail||'')&&step.state!=='running')last.times++;else out.push({...step,times:1});}return out;}
function stepMarkup(step){
 if(step.act==='gap')return `<li class="is-gap"><p>Alguns passos anteriores não ficaram guardados.</p></li>`;
 if(step.act==='steer')return `<li class="is-note">${icon('check')}<p>Recebeu sua orientação</p></li>`;
 if(!step.state)return `<li class="is-${step.act==='thought'?'thought':'note'}">${icon(step.act==='thought'?'spark':'chat')}<p>${step.act==='thought'?'<span class="oa-sr-only">Pensou: </span>':''}${esc(step.text||'')}</p></li>`;
 const [glyph,,,mono]=actOf(step),end=step.state==='failed'?'<i class="is-bad">Não funcionou</i>':step.state==='stopped'?'<i>Interrompido</i>':step.seconds>=1?`<i>${lasting(step.seconds)}</i>`:'';
 return `<li class="is-${esc(step.state)}">${icon(glyph)}<div><b>${esc(said(step,step.state==='running'))}</b>${step.detail?`<${mono?'code':'span'} title="${esc(step.detail)}">${esc(step.detail)}</${mono?'code':'span'}>`:''}${step.times>1?`<em>${step.times} vezes</em>`:''}${end}</div></li>`;
}
/** The empty places a message or a running answer reserves; `mountLive` fills them. */
export const workPlace=(run,{text=false}={})=>`<div class="cv-work" data-work-run="${esc(run)}"></div>${text?`<div class="cv-writing cv-said" data-writing-run="${esc(run)}"></div>`:''}`;

export function mountLive({onLive,onTurn=()=>{},richText,find,findAll,area}){
 const known=new Map(),open=new Set();let following=null,clock=null,gone=false;
 const now=()=>performance.now(),record=run=>{if(!known.has(run))known.set(run,{run,steps:null,text:'',at:now(),seconds:0,status:'running'});return known.get(run);};
 const elapsed=item=>item.seconds+(ENDED.has(item.status)||item.status==='waiting_for_approval'?0:(now()-item.at)/1000);
 function label(item){
  if(item.status==='waiting_for_approval')return 'Esperando você';if(item.status==='stopping')return 'Parando';
  if(ENDED.has(item.status))return {completed:'Trabalhou por ',failed:'Não terminou. Trabalhou por '}[item.status]||'Parou depois de ';
  if(item.text)return 'Escrevendo';if(item.status==='queued'&&!item.steps?.length)return 'Começando';if(item.status==='unknown')return 'Conferindo o andamento';
  const step=item.steps?.findLast?.(row=>row.state);return step?.state==='running'?said(step,true)+(step.detail?' '+step.detail:''):!item.steps&&item.hint||'Pensando';
 }
 function paintLine(node,item){
  const done=ENDED.has(item.status),many=done?item.count||item.steps?.length:item.steps?.length;
  if(done&&!many){node.replaceChildren();node.dataset.shown='';return;}
  let line=node.querySelector('.cv-work-line');
  if(!line){node.innerHTML=`<button type="button" class="cv-work-line" data-work-toggle="${esc(item.run)}"><span class="cv-work-face" aria-hidden="true"></span><span class="cv-work-label"></span><time aria-hidden="true"></time>${icon('down')}</button><ol class="cv-steps" aria-label="Passos desta resposta" hidden></ol>`;line=node.firstElementChild;}
  node.classList.toggle('is-live',!done);node.classList.toggle('is-waiting',item.status==='waiting_for_approval');line.disabled=!many;
  const face=line.querySelector('.cv-work-face');if(item.face&&!done&&!face.firstChild)face.innerHTML=item.face;else if(done&&face.firstChild)face.replaceChildren();
  const text=line.querySelector('.cv-work-label'),next=label(item)+(done?lasting(item.seconds):'');if(text.textContent!==next)text.textContent=next;
  line.querySelector('time').textContent=done||item.status==='waiting_for_approval'||elapsed(item)<2?'':lasting(elapsed(item));
  const shown=open.has(item.run)&&!!many,list=node.querySelector('.cv-steps');line.setAttribute('aria-expanded',String(shown));list.hidden=!shown;if(!shown)return;
  const rows=item.steps?grouped(item.steps).map(stepMarkup):[`<li class="is-gap"><p>${item.failed?'Não deu para abrir os passos agora. Feche e abra para tentar de novo.':'Abrindo os passos…'}</p></li>`];
  // Only what changed is replaced: a long list does not blink at every step.
  rows.forEach((row,index)=>{const old=list.children[index];if(old?._row===row)return;const holder=document.createElement('template');holder.innerHTML=row;const fresh=holder.content.firstElementChild;fresh._row=row;if(old)old.replaceWith(fresh);else list.append(fresh);});
  while(list.children.length>rows.length)list.lastElementChild.remove();
 }
 function paint(run){
  const item=known.get(run);if(!item)return;const reading=area(),low=reading&&reading.scrollHeight-reading.scrollTop-reading.clientHeight<60;
  for(const node of findAll(`[data-work-run="${CSS.escape(run)}"]`))paintLine(node,item);
  const writing=find(`[data-writing-run="${CSS.escape(run)}"]`);
  if(writing&&writing._text!==item.text){writing._text=item.text;writing.innerHTML=item.text?richText(item.text):'';}
  writing?.classList.toggle('is-growing',!!item.text&&!ENDED.has(item.status));
  if(low)reading.scrollTop=reading.scrollHeight;
 }
 function apply(item,line){
  const before=item.status;
  for(const key of ['status','seconds','steps'])if(line[key]!==undefined&&line[key]!==null)item[key]=line[key];
  // A stopped answer keeps on the screen what it had already said.
  if(typeof line.add==='string')item.text+=line.add;else if(typeof line.text==='string'&&!line.ended)item.text=line.text;
  item.at=now();item.failed=false;return before!==item.status;
 }
 async function follow(conversation,run){
  const mine={conversation,run,stop:new AbortController(),healthy:false};following=mine;let wait=400;
  const alive=()=>!gone&&following===mine;
  while(alive()){
   if(document.hidden){await new Promise(done=>setTimeout(done,1000));continue;}
   const turn=new AbortController(),leave=()=>turn.abort();let patience=setTimeout(leave,SILENCE);mine.stop.signal.addEventListener('abort',leave);
   try{
    let ended=false;await onLive({conversation_id:conversation,run_id:run},{signal:turn.signal,onLine:line=>{
     clearTimeout(patience);patience=setTimeout(leave,SILENCE);
     if(!alive()||!line||typeof line!=='object'||!Object.keys(line).length)return;
     mine.healthy=true;wait=400;const item=record(run),turned=apply(item,line);paint(run);ended=ended||!!line.ended;mine.over=ended;if(turned||line.ended)onTurn(run);
    }});
    if(ended){mine.over=true;break;}
   }catch{if(!alive())break;mine.healthy=false;wait=Math.min(wait*2,20000);}
   finally{clearTimeout(patience);mine.stop.signal.removeEventListener('abort',leave);}
   await new Promise(done=>setTimeout(done,wait));
  }
  if(following===mine)mine.healthy=false;
 }
 function release(){if(!following?.over)following?.stop.abort();following=null;}
 async function load(run){
  const item=known.get(run);if(!onLive||!item||item.loading||item.steps&&item.full)return;item.loading=true;
  try{await onLive({conversation_id:item.conversation,run_id:run},{onLine:line=>{if(Array.isArray(line?.steps)){item.steps=line.steps;item.full=true;item.failed=false;}}});if(!item.steps)item.failed=true;}catch{item.failed=true;}
  item.loading=false;if(!gone)paint(run);
 }
 return {
  /** Tells what the page knows and returns nothing: drawing happens in the places the page reserved. */
  sync(conversation,items,busy){
   for(const row of items){const item=record(row.run);item.conversation=conversation;item.face=row.face||item.face;item.count=row.steps;item.hint=row.hint;
    if(!(following?.run===row.run&&following.healthy)||ENDED.has(row.status)){if(item.status!==row.status||ENDED.has(row.status)||!item.steps){item.status=row.status;item.seconds=row.seconds??item.seconds;item.at=now();}}}
   if(onLive&&busy){if(following?.run!==busy)release(),follow(conversation,busy);}else release();
   for(const row of items)paint(row.run);
   clearInterval(clock);clock=null;if(busy)clock=setInterval(()=>{if(!document.hidden)paint(busy);},1000);
  },
  /** The page is about to swap a block: what is alive moves to the new one instead of being redrawn. */
  keep(old,next){for(const kind of ['work','writing'])for(const node of old.querySelectorAll(`[data-${kind}-run]`)){const place=next.querySelector(`[data-${kind}-run="${CSS.escape(node.dataset[kind+'Run'])}"]`);if(place)place.replaceWith(node);}},
  toggle(run){if(open.has(run))open.delete(run);else open.add(run);const item=known.get(run);if(open.has(run)&&item&&ENDED.has(item.status)&&(!item.full||item.failed))load(run);paint(run);},
  text:run=>known.get(run)?.text||'',healthy:run=>following?.run===run&&following.healthy,
  destroy(){gone=true;release();clearInterval(clock);}
 };
}
