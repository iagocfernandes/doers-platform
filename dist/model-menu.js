/**
 * Model and effort of a conversation, chosen where the person writes. Markup only: the page keeps
 * what was chosen and sends it with the next message. An empty choice follows the agent.
 */
import {escapeHTML as esc,icon} from './ui.js';
// Hermes' own levels, by the names people already know.
export const EFFORTS=[['low','Baixo'],['medium','Médio'],['high','Alto'],['xhigh','Extra'],['max','Máximo']];
export const effortName=level=>EFFORTS.find(([id])=>id===level)?.[1]||'';
/** Where only the model can be changed, the level a conversation keeps is at least said. */
export const keptEffort=conversation=>effortName(conversation?.effort_override)?` Esforço desta conversa: ${effortName(conversation.effort_override)}.`:'';
const nameOf=(models,id)=>{const known=models.find(model=>model.id===id);return known?.name||id;};
const option=(kind,value,label,{on,tag='',warn=false,off=false}={})=>`<button type="button" role="menuitemradio" data-pick="${kind}" data-value="${esc(value)}" aria-checked="${!!on}" ${off?'disabled':''}><span>${esc(label)}${tag?`<i${warn?' class="is-warn"':''}>${esc(tag)}</i>`:''}</span>${icon('check')}</button>`;

/** `view` is what is open: nothing, the models, or the effort beside them (over them on a phone). */
export function modelMenu({view='',narrow=false,models=[],standard='',model='',usual='',effort='',loading=false,off=false,hint=''}){
 const used=model||standard,level=effort||usual,title=used?nameOf(models,used):loading?'Modelo…':'Modelo padrão';
 const button=`<button type="button" class="oa-model-pick" data-pick="open" aria-haspopup="menu" aria-expanded="${!!view}" aria-label="${esc(`Modelo: ${title}${level?`, esforço ${effortName(level)}`:''}`)}" title="${esc(hint)}" ${off?'disabled':''}><span>${esc(title)}</span>${level?`<em>${effortName(level)}</em>`:''}${icon('down')}</button>`;
 if(!view||off)return button;
 const rest=models.filter(item=>item.id!==standard),missing=model&&model!==standard&&!models.some(item=>item.id===model);
 const main=`<div class="oa-pick-panel is-models" role="menu" aria-label="Modelo e esforço"><h4>Modelo desta conversa</h4><div class="oa-pick-list">${option('model','',standard?nameOf(models,standard):'Padrão do agente',{on:!model||model===standard,tag:standard?'Padrão':''})}${missing?option('model',model,model,{on:true,tag:'Indisponível',off:true}):''}${rest.map(item=>option('model',item.id,item.name||item.id,{on:item.id===model})).join('')}</div>${loading?'<p role="status">Carregando modelos…</p>':models.length?'':'<p>Não deu para carregar outros modelos agora. A conversa segue normal.</p>'}<hr><button type="button" class="is-effort" role="menuitem" data-pick="effort-open" aria-haspopup="menu" aria-expanded="${view==='effort'}"><span>Esforço</span><em>${effortName(level)||'Padrão'}</em>${icon('down')}</button></div>`;
 if(view!=='effort')return button+`<div class="oa-pick-menu">${main}</div>`;
 const levels=`<div class="oa-pick-panel is-levels" role="menu" aria-label="Esforço">${narrow?`<button type="button" class="is-back" role="menuitem" data-pick="back">${icon('down')}<span>Esforço</span></button>`:''}<p>Mais esforço traz respostas mais completas, mas demora mais e gasta mais do seu plano.</p>${usual?'':option('effort','','Padrão do agente',{on:!effort})}${EFFORTS.map(([id,label])=>option('effort',id===usual?'':id,label,{on:id===level,tag:id===usual?'Padrão':id==='max'?'Gasta bem mais':'',warn:id==='max'&&id!==usual})).join('')}</div>`;
 return button+`<div class="oa-pick-menu">${narrow?levels:levels+main}</div>`;
}
