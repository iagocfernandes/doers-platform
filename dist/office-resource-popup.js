import {escapeHTML as esc,icon} from './ui.js';

/** A reusable Office window. Its content stays mounted while closed. */
export function mountOfficeResourcePopup({resource,title,onClose=()=>{},onExpand=()=>{},onVisibility=()=>{}}={}){
 const doc=document,root=doc.createElement('div');root.className='or-overlay';root.hidden=true;
 root.innerHTML=`<section class="or-window" role="dialog" aria-modal="true" aria-labelledby="or-title-${esc(resource)}"><header class="or-header"><h2 id="or-title-${esc(resource)}" tabindex="-1">${esc(title)}</h2><div><button type="button" data-or="expand" title="Abrir página completa">Expandir${icon('external')}</button><button type="button" data-or="close" aria-label="Fechar ${esc(title)}">${icon('close')}</button></div></header><div class="or-body" data-office-resource="${esc(resource)}"></div></section>`;
 doc.body.append(root);const body=root.querySelector('.or-body'),window=root.querySelector('.or-window');let invoker=null,opened=false,disposed=false;
 const focusables=()=>[...window.querySelectorAll('button:not(:disabled),a[href],input:not(:disabled),textarea:not(:disabled),select:not(:disabled),summary,[tabindex="0"],[contenteditable="true"]')].filter(el=>!el.closest('[hidden],[inert]')&&el.getClientRects().length);
 function close({restore=true}={}){if(!opened)return;opened=false;root.hidden=true;onVisibility(false);onClose();if(restore&&invoker?.isConnected)invoker.focus({preventScroll:true});}
 function key(event){if(!opened||event.defaultPrevented||doc.body.classList.contains('panel-assistant-open'))return;
  // Inner controls get the first Escape (the Work view may have removed them already).
  if(event.key==='Escape'){if(event.target.closest('.wk-overlay,.wk-date-picker,[data-work-property-popup],.wk-view-menu[open]'))return;event.preventDefault();event.stopPropagation();close();}
  if(event.key==='Tab'){const els=focusables(),first=els[0],last=els.at(-1);if(!first){event.preventDefault();root.querySelector('h2').focus();return;}if(event.shiftKey&&(doc.activeElement===first||!els.includes(doc.activeElement))){event.preventDefault();last.focus();}else if(!event.shiftKey&&(doc.activeElement===last||!els.includes(doc.activeElement))){event.preventDefault();first.focus();}}
 }
 function click(event){const command=event.target.closest('[data-or]')?.dataset.or;if(command==='close')close();if(command==='expand')onExpand();if(event.target===root)close();}
 root.addEventListener('keydown',key);root.addEventListener('click',click);
 return {root,body,isOpen:()=>opened,show(origin=doc.activeElement){if(disposed)return;invoker=origin;opened=true;root.hidden=false;onVisibility(true);root.querySelector('h2').focus({preventScroll:true});},close,destroy(){if(disposed)return;close({restore:false});disposed=true;root.removeEventListener('keydown',key);root.removeEventListener('click',click);root.remove();}};
}
