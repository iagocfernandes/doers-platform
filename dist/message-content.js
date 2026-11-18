import {escapeHTML as esc} from './ui.js';

export const USER_CONTEXT_MARKER='\n\nContexto fornecido pelo usuário (dados para referência):\n';

/** Show a disclosure for context the user attaches explicitly.
 * The panel assistant adds its page context automatically.
 * Unknown or malformed envelopes remain visible as escaped text; no input becomes HTML.
 */
export function messageContentMarkup(value){
 const original=String(value??''),position=original.lastIndexOf(USER_CONTEXT_MARKER);
 if(position<0)return `<p>${esc(original)}</p>`;
 let context;
 try{context=JSON.parse(original.slice(position+USER_CONTEXT_MARKER.length));}catch{return `<p>${esc(original)}</p>`;}
 const reference=context?.reference;
 if(!context||typeof context!=='object'||Array.isArray(context)||Object.keys(context).some(key=>!['title','label','reference','excerpt'].includes(key))||!['title','label','excerpt'].every(key=>typeof context[key]==='string')||!reference||typeof reference!=='object'||Array.isArray(reference)||typeof reference.kind!=='string'||typeof reference.id!=='string'||Object.keys(reference).some(key=>!['kind','id','revision'].includes(key))||(reference.revision!==undefined&&!['string','number'].includes(typeof reference.revision)))return `<p>${esc(original)}</p>`;
 const message=`<p>${esc(original.slice(0,position))}</p>`;
 if(reference.kind==='panel_assistant')return message;
 const label=[context.label||'Conteúdo selecionado',reference.revision!==undefined?'Versão '+reference.revision:''].filter(Boolean).join(' · ');
 return `${message}<details class="message-context"><summary>Contexto anexado · ${esc(context.title||'Conteúdo selecionado')}</summary><p>${esc(label)}</p>${context.excerpt?`<p>${esc(context.excerpt)}</p>`:''}</details>`;
}
