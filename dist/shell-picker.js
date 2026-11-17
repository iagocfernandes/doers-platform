import {renderAgentPortrait, hydrateAgentPortraits} from './agent-portrait.js';
import {escapeHTML as esc,icon} from './ui.js';
import {renderOrganizationMark as workspaceMark} from './organization-logo.js';

const mounted=new WeakMap();
const normalize=value=>String(value||'').normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLocaleLowerCase('pt-BR');

// The selected IDs always come from the authorized catalog, never from labels.
export function mountShellPicker(host,{kind,items,value,label,placeholder,empty,onSelect,canOpen=()=>true,onManage}){
 mounted.get(host)?.();
 const events=new AbortController(),{signal}=events;
 items=items.map(item=>({...item,name:String(item.name||'Agente'),description:String(item.description||'')}));
 const selected=items.find(item=>item.id===value),name=selected?.name||placeholder;
 const menuId=host.id+'-menu',listId=host.id+'-options';
 host.innerHTML=`<button type="button" class="shell-picker-trigger ${kind==='agent'?'shell-agent-trigger':''}" aria-label="${esc(label)}: ${esc(name)}" title="${esc(label)}: ${esc(name)}" aria-expanded="false" aria-haspopup="listbox" aria-controls="${menuId}" ${!items.length?'disabled':''}><span class="${kind==='agent'?'avatar avatar-sm':'workspace-mark'}">${kind==='workspace'?workspaceMark(selected||{name}):selected?.appearance?renderAgentPortrait(selected.appearance):esc(name.slice(0,1).toLocaleUpperCase('pt-BR'))}</span><span class="shell-picker-copy"><strong>${esc(name)}</strong><small>${esc(selected?.description||(kind==='agent'?'Escolha um agente':'Seu espaço de trabalho'))}</small></span>${icon('down','shell-chevron')}</button><div class="shell-picker-menu" id="${menuId}" hidden><div class="shell-picker-search">${icon('search')}<input type="search" aria-label="${esc(kind==='agent'?'Buscar agente':'Buscar empresa')}" placeholder="${esc(kind==='agent'?'Buscar agente…':'Buscar empresa…')}" autocomplete="off" spellcheck="false" role="combobox" aria-expanded="true" aria-autocomplete="list" aria-controls="${listId}"></div><div class="shell-picker-options" id="${listId}" role="listbox" aria-label="${esc(label)}"></div><p class="shell-picker-empty" hidden></p></div>`;
 const trigger=host.querySelector('button'),menu=host.querySelector('.shell-picker-menu'),input=host.querySelector('input'),list=host.querySelector('[role=listbox]'),emptyState=host.querySelector('.shell-picker-empty');
 if(kind==='workspace'&&onManage){
  const manage=document.createElement('button');manage.type='button';manage.className='shell-workspace-settings';manage.textContent='Configurações da organização';
  manage.addEventListener('click',()=>{close();onManage()},{signal});menu.append(manage);
 }
 let active=-1,visible=[];
 function paint(){
  const needle=normalize(input.value);
  visible=items.filter(item=>normalize(item.name+' '+(item.description||'')).includes(needle));active=-1;
  input.removeAttribute('aria-activedescendant');
  list.innerHTML=visible.map((item,index)=>`<button type="button" class="shell-picker-option" id="${listId}-${index}" role="option" aria-selected="${item.id===value}" data-option="${index}" tabindex="-1"><span class="${kind==='agent'?'avatar avatar-sm':'workspace-mark'}">${kind==='workspace'?workspaceMark(item):item.appearance?renderAgentPortrait(item.appearance):esc(item.name.slice(0,1).toLocaleUpperCase('pt-BR'))}</span><span class="shell-option-copy"><strong>${esc(item.name)}</strong><small>${esc(item.description||'')}</small></span>${item.id===value?icon('check','shell-option-check'):''}</button>`).join('');
  emptyState.hidden=visible.length>0;emptyState.textContent=empty;
  void hydrateAgentPortraits(host);
 }
 function close(restore=false){menu.hidden=true;trigger.setAttribute('aria-expanded','false');input.removeAttribute('aria-activedescendant');if(restore&&trigger.isConnected)trigger.focus({preventScroll:true})}
 function open(){
  if(!items.length||!canOpen())return;
  document.dispatchEvent(new CustomEvent('doers:picker-open',{detail:host.id}));
  input.value='';paint();menu.hidden=false;trigger.setAttribute('aria-expanded','true');
  const rect=trigger.getBoundingClientRect(),width=Math.min(288,window.innerWidth-24);
  const rail=document.body.classList.contains('sidebar-collapsed')&&!document.body.classList.contains('office-immersive')&&window.innerWidth>760;
  menu.style.width=width+'px';menu.style.left=Math.min(Math.max(12,rail?rect.right+12:rect.left),window.innerWidth-width-12)+'px';
  menu.style.top=Math.max(12,Math.min(rect.bottom+6,window.innerHeight-menu.offsetHeight-12))+'px';
  input.focus({preventScroll:true});
 }
 function choose(index){const item=visible[index];if(!item)return;close(true);if(item.id!==value)onSelect(item.id)}
 function highlight(index){
  if(!visible.length)return;
  active=(index+visible.length)%visible.length;
  list.querySelectorAll('[role=option]').forEach((el,i)=>el.classList.toggle('is-highlighted',i===active));
  const option=list.children[active];input.setAttribute('aria-activedescendant',option.id);option.scrollIntoView({block:'nearest'});
 }
 trigger.addEventListener('click',()=>menu.hidden?open():close(),{signal});
 input.addEventListener('input',paint,{signal});
 list.addEventListener('click',event=>{const option=event.target.closest('[data-option]');if(option)choose(Number(option.dataset.option))},{signal});
 host.addEventListener('keydown',event=>{
  if(event.key==='Escape'&&!menu.hidden){event.preventDefault();event.stopPropagation();close(true);return}
  if(event.key==='Tab'&&!menu.hidden){close();return}
  if(!['ArrowDown','ArrowUp','Home','End','Enter'].includes(event.key))return;
  if(menu.hidden){if(event.key==='ArrowDown'||event.key==='ArrowUp'){event.preventDefault();open();highlight(event.key==='ArrowUp'?visible.length-1:0)}return}
  if(event.key==='Enter'){if(event.target===trigger)return;event.preventDefault();choose(active<0?0:active);return}
  event.preventDefault();highlight(event.key==='Home'?0:event.key==='End'?visible.length-1:active<0?(event.key==='ArrowDown'?0:visible.length-1):active+(event.key==='ArrowDown'?1:-1));
 },{signal});
 document.addEventListener('click',event=>{if(!host.contains(event.target))close()},{signal});
 document.addEventListener('doers:picker-open',event=>{if(event.detail!==host.id)close()},{signal});
 window.addEventListener('resize',()=>close(),{signal});
 sidebarScroll(host)?.addEventListener('scroll',()=>close(),{signal});
 paint();mounted.set(host,()=>events.abort());
 return {close,destroy:()=>events.abort()};
}
function sidebarScroll(host){return host.closest('.shell-sidebar-scroll')}
