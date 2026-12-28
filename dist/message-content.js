import {escapeHTML as esc} from './ui.js';

export const USER_CONTEXT_MARKER='\n\nContexto fornecido pelo usuário (dados para referência):\n';

/** Only the immutable evidence on this reply can describe its model. */
export function modelEvidenceMarkup(message,profileId){
 const evidence=message.model_evidence;
 if(!evidence||message.role!=='assistant'||!message.run_id||!profileId||message.profile_id!==profileId)return '';
 const label=pair=>typeof pair?.provider==='string'&&pair.provider&&typeof pair.model==='string'&&pair.model
  ?`${esc(pair.provider)} / ${esc(pair.model)}`:'';
 const {selected,effective,profile_default}=evidence,used=label(effective);
 const isDefault=selected===null&&!!profile_default;
 const expected=isDefault?profile_default:selected,saved=label(expected);
 let text='Modelo não confirmado.';
 if(!used&&saved)text+=isDefault?` Padrão do agente no envio: ${saved}.`:` Escolha salva: ${saved}.`;
 if(used){
  text=`Respondeu: ${used}. `;
  if(!saved)text+='Escolha indisponível para comparação. Uso do modelo escolhido não confirmado.';
  else if(expected.provider===effective.provider&&expected.model===effective.model)
   text+=isDefault?'Coincide com o padrão do agente no envio.':'Coincide com a escolha salva.';
  else text+=`Diverge ${isDefault?'do padrão do agente no envio':'da escolha salva'} (${saved}). Uso do modelo escolhido não confirmado.`;
 }
 return `<small class="model-evidence">${text}</small>`;
}

/** Present our user-context envelope as an ordinary request and an optional disclosure.
 * Unknown or malformed envelopes remain visible as escaped text; no input becomes HTML.
 */
export function messageContentMarkup(value,paragraph=text=>`<p>${esc(text)}</p>`){
 const original=String(value??''),position=original.lastIndexOf(USER_CONTEXT_MARKER);
 if(position<0)return paragraph(original);
 let context;
 try{context=JSON.parse(original.slice(position+USER_CONTEXT_MARKER.length));}catch{return `<p>${esc(original)}</p>`;}
 const reference=context?.reference;
 if(!context||typeof context!=='object'||Array.isArray(context)||Object.keys(context).some(key=>!['title','label','reference','excerpt'].includes(key))||!['title','label','excerpt'].every(key=>typeof context[key]==='string')||!reference||typeof reference!=='object'||Array.isArray(reference)||typeof reference.kind!=='string'||typeof reference.id!=='string'||Object.keys(reference).some(key=>!['kind','id','revision'].includes(key))||(reference.revision!==undefined&&!['string','number'].includes(typeof reference.revision)))return `<p>${esc(original)}</p>`;
 const label=[context.label||'Conteúdo selecionado',reference.revision!==undefined?'Versão '+reference.revision:''].filter(Boolean).join(' · ');
 return `${paragraph(original.slice(0,position))}<details class="message-context"><summary>Contexto anexado · ${esc(context.title||'Conteúdo selecionado')}</summary><p>${esc(label)}</p>${context.excerpt?`<p>${esc(context.excerpt)}</p>`:''}</details>`;
}
