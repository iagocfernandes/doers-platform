import {escapeHTML as esc,icon} from './ui.js';
import {cardMarkup,workGlyph} from './work-cards.js';

const CLIP='<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m21 11-8.5 8.5a6 6 0 0 1-8.5-8.5L13 2a4 4 0 0 1 5.7 5.7l-8.9 8.9a2 2 0 0 1-2.8-2.8l8.5-8.5"/></svg>';
const ASK={task:['Tarefa','Buscar tarefa','Nenhuma tarefa encontrada.'],page:['Página','Buscar página','Nenhuma página encontrada.'],database:['Base de dados','Buscar base','Nenhuma base encontrada.']};

/** What goes with a message besides its text: a file of the computer, or an item of the workspace. */
export function openWorkMenu({form,button,find,onFile,onPick,onClose=()=>{}}){
 const menu=document.createElement('div'),events=new AbortController(),{signal}=events;let turn=0,timer=null,kind='',closed=false;
 menu.className='wc-menu';menu.setAttribute('aria-label','Adicionar à mensagem');
 const close=(focus=false)=>{if(closed)return;closed=true;clearTimeout(timer);events.abort();menu.remove();onClose();if(focus)focusButton();};
 // The button is drawn again whenever the files of the message change.
 const focusButton=()=>form.querySelector('[data-media="menu"]')?.focus({preventScroll:true});
 const choices=()=>[...menu.querySelectorAll('[data-pick-item],[data-pick-kind],[data-pick-file]')];
 function first(){
  kind='';turn++;menu.setAttribute('role','menu');
  menu.innerHTML=`<button type="button" role="menuitem" data-pick-file>${CLIP}<span>Enviar arquivo</span></button><p>Do Espaço de trabalho</p>${Object.entries(ASK).map(([key,[name]])=>`<button type="button" role="menuitem" data-pick-kind="${key}">${workGlyph(key)}<span>${name}</span></button>`).join('')}<small>Um link colado na mensagem também vira cartão.</small>`;
 }
 function search(wanted){
  kind=wanted;const [name,label]=ASK[kind];menu.setAttribute('role','dialog');
  menu.innerHTML=`<div class="wc-find"><button type="button" class="cv-icon" data-pick-back aria-label="Voltar"><svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m14 5-7 7 7 7"/></svg></button><input type="search" maxlength="160" autocomplete="off" placeholder="${label}" aria-label="${label}"></div><div class="wc-found" role="group" aria-label="${name}"></div>`;
  menu.querySelector('input').focus({preventScroll:true});void look('');
 }
 async function look(text){
  const mine=++turn,box=menu.querySelector('.wc-found'),say=words=>{box.innerHTML=`<p role="status">${esc(words)}</p>`;};
  if(!box.childElementCount)say('Buscando…');
  try{
   const result=await find(kind,text.trim());if(closed||mine!==turn)return;
   const found=Array.isArray(result?.cards)?result.cards:[];
   if(!found.length){say(ASK[kind][2]);return;}
   box.innerHTML=found.map((card,index)=>{
    // The same words of the card, without its actions.
    const shape=document.createElement('template');shape.innerHTML=cardMarkup(card);const words=shape.content.querySelector('.wc-text');
    return `<button type="button" data-pick-item="${index}">${kind==='page'&&card.emoji?`<span class="wc-badge">${esc(card.emoji)}</span>`:workGlyph(kind)}${words.outerHTML}</button>`;
   }).join('')+(result.has_more?'<p>Escreva mais do nome para achar outros.</p>':'');
   box.scrollTop=0;menu.found=found;
  }catch{if(!closed&&mine===turn)say('Não deu para buscar agora. Tente de novo.');}
 }
 menu.addEventListener('click',event=>{
  const target=event.target.closest('button');if(!target)return;event.stopPropagation();
  if(target.hasAttribute('data-pick-file')){close();onFile();}
  else if(target.dataset.pickKind)search(target.dataset.pickKind);
  else if(target.hasAttribute('data-pick-back')){const back=kind;first();menu.querySelector(`[data-pick-kind="${back}"]`).focus({preventScroll:true});}
  else if(target.dataset.pickItem){const card=menu.found[Number(target.dataset.pickItem)];close();onPick(card);}
 },{signal});
 menu.addEventListener('input',event=>{event.stopPropagation();clearTimeout(timer);const {value}=event.target;timer=setTimeout(()=>void look(value),180);},{signal});
 menu.addEventListener('keydown',event=>{
  if(event.key==='Escape'){event.preventDefault();event.stopPropagation();close(true);return;}
  // Enter in the search takes the first one found; it must never send the message.
  if(event.key==='Enter'&&event.target.matches('input')){event.preventDefault();event.stopPropagation();menu.querySelector('[data-pick-item]')?.click();return;}
  const step={ArrowDown:1,ArrowUp:-1}[event.key];if(!step)return;
  event.preventDefault();event.stopPropagation();
  const list=choices(),at=list.indexOf(document.activeElement),field=menu.querySelector('input');
  if(at===0&&step<0&&field){field.focus();return;}
  list.at((at<0?step>0?0:-1:at+step)%list.length)?.focus({preventScroll:false});
 },{signal});
 document.addEventListener('pointerdown',event=>{if(!menu.contains(event.target)&&!event.target.closest?.('[data-media="menu"]'))close();},{signal});
 menu.addEventListener('focusout',event=>{if(event.relatedTarget&&!menu.contains(event.relatedTarget)&&event.relatedTarget!==button)close();},{signal});
 first();form.append(menu);menu.querySelector('button').focus({preventScroll:true});
 return {close};
}
