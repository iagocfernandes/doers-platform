/**
 * What the person can do with a conversation beyond opening it: put it away, bring it back or delete it.
 * The menu, the question and the notice live outside the list, which is drawn again while they are open.
 */
import {escapeHTML as esc,icon} from './ui.js';

const ARCHIVE='<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="3" y="4" width="18" height="5" rx="1.5"/><path d="M5 9v9a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V9M10 13h4"/></svg>';
const RESTORE='<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M9 14 4 9l5-5"/><path d="M4 9h10a6 6 0 0 1 0 12h-3"/></svg>';
export const WORKING='Pare o trabalho do agente antes de arquivar ou excluir.';
/** The same two actions in the menu of the list and in the panel of the open conversation. */
export const actionsOf=conversation=>[conversation.archived?['restore','Trazer de volta',RESTORE]:['archive','Arquivar',ARCHIVE],['delete','Excluir',icon('trash')]];

const HOLD=500,SLIP=10,STAY=8000;
export function createConversationOptions({conversation,agentName,keep,signal}){
 let menu=null,from=null,shown='',level=0,question=null,note=null,noteTimer=null;
 const dots=id=>document.querySelector(`[data-cv-menu="${CSS.escape(id)}"]`);
 const height=()=>dots(shown)?.parentElement.getBoundingClientRect().top;
 function close({focus=false}={}){
  if(!menu)return;
  menu.remove();menu=null;const back=from?.isConnected?from:dots(shown);dots(shown)?.setAttribute('aria-expanded','false');from=null;shown='';
  if(focus)back?.focus({preventScroll:true});
 }
 function open(id,anchor,point=null){
  const item=conversation(id);if(!item)return;
  const again=shown===id;close();if(again&&!point)return;
  from=anchor;shown=id;dots(id)?.setAttribute('aria-expanded','true');
  menu=document.createElement('div');menu.className='cv-options';menu.setAttribute('role','menu');menu.setAttribute('aria-label','Opções de '+(item.title||'Conversa'));
  menu.innerHTML=actionsOf(item).map(([action,label,glyph])=>`<button type="button" role="menuitem" tabindex="-1" class="${action==='delete'?'is-danger':''}" data-cv-do="${action}" ${item.running?'aria-disabled="true"':''}>${glyph}<span>${label}</span></button>`).join('')+(item.running?`<p>${WORKING}</p>`:'');
  document.body.append(menu);level=height();
  const place=anchor.getBoundingClientRect(),size={width:menu.offsetWidth,height:menu.offsetHeight},wide=document.documentElement.clientWidth,high=window.innerHeight,edge=8;
  const left=point?point.x:place.right-size.width,below=(point?point.y:place.bottom)+4,above=(point?point.y:place.top)-size.height-4,up=below+size.height>high-edge&&above>edge;
  menu.style.left=Math.max(edge,Math.min(left,wide-size.width-edge))+'px';menu.style.top=Math.max(edge,up?above:Math.min(below,high-size.height-edge))+'px';
  menu.classList.toggle('is-above',up);
  menu.addEventListener('click',event=>{const chosen=event.target.closest('[data-cv-do]');if(!chosen||chosen.getAttribute('aria-disabled')==='true')return;close({focus:true});void run(chosen.dataset.cvDo,id);});
  menu.querySelector('button').focus({preventScroll:true});
 }
 document.addEventListener('keydown',event=>{
  if(!menu)return;
  const items=[...menu.querySelectorAll('button')],at=items.indexOf(document.activeElement),step={ArrowDown:1,ArrowUp:-1}[event.key];
  if(event.key==='Escape')close({focus:true});
  else if(event.key==='Tab'){close({focus:true});return;}
  else if(step)items.at((at+step)%items.length).focus();
  else if(event.key==='Home'||event.key==='End')items.at(event.key==='Home'?0:-1).focus();
  else return;
  event.preventDefault();event.stopPropagation();
 },{signal,capture:true});
 document.addEventListener('pointerdown',event=>{if(menu&&!menu.contains(event.target)&&!event.target.closest?.('[data-cv-menu]'))close();},{signal,capture:true});
 // An answer arriving moves the conversation, and drawing the list again puts it back where it was: only a row that left closes the menu.
 document.addEventListener('scroll',()=>{if(menu&&!(Math.abs(height()-level)<4))close();},{signal,capture:true});
 window.addEventListener('resize',()=>close(),{signal});

 function tell(text,undo=null){
  clearTimeout(noteTimer);note?.remove();
  note=document.createElement('div');note.className='cv-told';note.setAttribute('role','status');document.body.append(note);
  note.innerHTML=`<span>${esc(text)}</span>${undo?'<button type="button">Desfazer</button>':''}`;
  const leave=()=>{clearTimeout(noteTimer);note?.remove();note=null;},wait=()=>{clearTimeout(noteTimer);noteTimer=setTimeout(leave,STAY);};
  note.querySelector('button')?.addEventListener('click',()=>{leave();undo();});
  // It stays while the person is on it.
  for(const type of ['pointerenter','focusin'])note.addEventListener(type,()=>clearTimeout(noteTimer));
  for(const type of ['pointerleave','focusout'])note.addEventListener(type,wait);
  wait();
 }
 /** Whoever uses the keyboard goes on from the next conversation when this one leaves its place. */
 function neighbour(id){
  const row=dots(id)?.parentElement.querySelector('.cv-row'),rows=row?[...row.closest('.cv-sessions').querySelectorAll('.cv-row')].filter(item=>!item.hidden):[],at=rows.indexOf(row),next=(rows[at+1]||rows[at-1])?.dataset.conversation;
  return ()=>{const active=document.activeElement;if(!active||active===document.body||active===dots(id))dots(next||'')?.parentElement.querySelector('.cv-row').focus({preventScroll:true});};
 }
 async function put(id,archived,said){
  const follow=neighbour(id),answer=await keep('archive',{conversation_id:id,archived});if(!answer||signal.aborted)return;
  follow();
  tell(answer.error||said,!answer.error&&archived?()=>void put(id,false,'Conversa de volta à lista.'):null);
 }
 function ask(id){
  const item=conversation(id);if(!item)return;
  clearTimeout(noteTimer);note?.remove();note=null;question?.remove();const dialog=question=document.createElement('dialog');dialog.className='cv-confirm';dialog.setAttribute('aria-labelledby','cv-confirm-title');dialog.setAttribute('aria-describedby','cv-confirm-text');
  dialog.innerHTML=`<h2 id="cv-confirm-title">Excluir esta conversa?</h2><p class="cv-confirm-name">${esc(item.title||'Conversa')}</p><p id="cv-confirm-text">As mensagens e os arquivos dela são apagados e não dá para desfazer. As tarefas, com o que foi entregue nelas, e o que ${esc(agentName(item))} aprendeu continuam.</p><div><button type="button" data-cv-answer="no">Cancelar</button><button type="button" class="is-danger" data-cv-answer="yes">Excluir</button></div>`;
  const back=document.activeElement,leave=()=>{dialog.remove();if(question===dialog)question=null;const next=back?.isConnected?back:dots(id);next?.focus?.({preventScroll:true});};
  dialog.addEventListener('close',leave);
  dialog.addEventListener('click',async event=>{
   const answer=event.target.closest('[data-cv-answer]')?.dataset.cvAnswer;if(!answer&&event.target!==dialog||dialog.dataset.busy)return;
   if(answer!=='yes'){leave();return;}
   dialog.dataset.busy='true';for(const button of dialog.querySelectorAll('button'))button.disabled=true;
   const follow=neighbour(id),done=await keep('delete',{conversation_id:id});leave();if(!done||signal.aborted)return;
   follow();
   tell(done.error||(done.result?.deleted?.agent_waiting?`Conversa excluída. A cópia que ${agentName(item)} guarda sai assim que o agente responder.`:'Conversa excluída.'));
  });
  dialog.addEventListener('cancel',event=>{if(dialog.dataset.busy)event.preventDefault();});
  document.body.append(dialog);
  if(typeof dialog.showModal==='function')dialog.showModal();else dialog.setAttribute('open','');
  dialog.querySelector('[data-cv-answer="no"]').focus();
 }
 function run(action,id){
  if(action==='delete')return ask(id);
  return put(id,action==='archive',action==='archive'?'Conversa arquivada.':'Conversa de volta à lista.');
 }

 /** The three dots with a mouse or the keyboard, the other button of the mouse, or a finger held on the row. */
 function watch(root){
  let timer=null,start=null,held=false;
  const stop=()=>{clearTimeout(timer);timer=null;};
  const rowOf=event=>event.target.closest?.('.cv-line .cv-row');
  root.addEventListener('click',event=>{
   if(held){held=false;event.preventDefault();event.stopImmediatePropagation();return;}
   const button=event.target.closest('[data-cv-menu]');if(button&&!button.disabled){event.stopPropagation();open(button.dataset.cvMenu,button);}
  },{signal,capture:true});
  root.addEventListener('contextmenu',event=>{const row=rowOf(event);if(!row||!row.parentElement.querySelector('[data-cv-menu]'))return;event.preventDefault();stop();if(held)return;held=start?.type==='touch';open(row.dataset.conversation,row,{x:event.clientX,y:event.clientY});},{signal});
  root.addEventListener('pointerdown',event=>{
   held=false;stop();start={type:event.pointerType,x:event.clientX,y:event.clientY};
   const row=rowOf(event);if(event.pointerType!=='touch'||!row||!row.parentElement.querySelector('[data-cv-menu]'))return;
   timer=setTimeout(()=>{held=true;if(row.isConnected)open(row.dataset.conversation,row);},HOLD);
  },{signal});
  root.addEventListener('pointermove',event=>{if(timer&&Math.hypot(event.clientX-start.x,event.clientY-start.y)>SLIP)stop();},{signal});
  for(const type of ['pointerup','pointercancel'])root.addEventListener(type,stop,{signal});
  root.addEventListener('scroll',stop,{signal,capture:true});
 }
 return {watch,run,tell,
  /** After the list is drawn again, the open menu still belongs to its row. */
  sync(){if(!menu)return;if(conversation(shown))dots(shown)?.setAttribute('aria-expanded','true');else close();},
  destroy(){close();clearTimeout(noteTimer);note?.remove();note=null;question?.remove();question=null;},
 };
}
