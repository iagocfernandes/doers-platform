import {face,nameOf} from './conversations-page.js';
import {hydrateAgentPortraits} from './agent-portrait.js';
import {escapeHTML as esc,openModal} from './ui.js';

const LIMIT=120;
export const cleanName=value=>String(value||'').replace(/\s+/g,' ').trim().slice(0,LIMIT).trim();
export const firstName=value=>cleanName(value).split(' ')[0];
const form=(name,action,extra='',label='Seu nome')=>`<form class="wl-form" novalidate><label for="wl-name">${label}</label><input id="wl-name" type="text" autocomplete="name" maxlength="${LIMIT}" value="${esc(name)}" aria-describedby="wl-note"><p class="wl-note" id="wl-note" role="status">Seus colegas da empresa veem este nome.</p><div class="wl-acts"><button class="wl-main" type="submit">${action}</button>${extra}</div></form>`;

/** One form for the first access and for the account menu. Answers true once the name is kept. */
async function submitName(node,onName){
 const input=node.querySelector('input'),note=node.querySelector('.wl-note'),button=node.querySelector('[type="submit"]'),name=cleanName(input.value);
 if(button.disabled)return false;
 const refuse=text=>{note.textContent=text;note.classList.add('is-wrong');input.setAttribute('aria-invalid','true');input.focus();return false;};
 if(!name)return refuse('Escreva como você quer ser chamado.');
 button.disabled=true;input.removeAttribute('aria-invalid');note.classList.remove('is-wrong');note.textContent='Salvando…';
 try{await onName(name);return true;}
 catch{button.disabled=false;return refuse('Não deu para salvar agora. Tente de novo.');}
}

export function openNameDialog({name='',onName,onDone=()=>{}}){
 const modal=openModal({title:'Seu nome',content:form(name,'Salvar','','Como você quer ser chamado')}),node=modal.body.querySelector('form');
 node.addEventListener('submit',async event=>{event.preventDefault();if(await submitName(node,onName)&&modal.el.isConnected){modal.close();onDone();}});
 node.querySelector('input').select();
 return modal;
}

/** What a person sees right after accepting an invitation: who they are, where they are and who to talk to first. */
export function mountWelcome(host,{name='',company='',role='viewer',agents=[],onName,onPick=()=>{},onToday=()=>{}}){
 let disposed=false,known=cleanName(name),asking=!known;
 const talks=['owner','operator'].includes(role),count=agents.length;
 host.innerHTML='<div class="cv-page td-page wl-page"><div class="td-scroll"><div class="td-body"></div></div></div>';
 const body=host.querySelector('.td-body');
 function draw(){
  const card=person=>`${face(person)}<strong>${esc(nameOf(person))}</strong>${person.role?`<small>${esc(person.role)}</small>`:''}`;
  body.innerHTML=asking
   ?`<header class="wl-top"><h1 tabindex="-1">Como podemos chamar você?</h1></header>${form('','Continuar','<button class="wl-quiet" type="button" data-welcome="skip">Agora não</button>')}`
   :`<header class="wl-top"><h1 tabindex="-1">Que bom ter você aqui${known?', '+esc(firstName(known)):''}</h1><p>Esta é a equipe de <strong>${esc(company)}</strong>. Aqui as pessoas trabalham junto com ${count===1?'um agente':count+' agentes'}. ${talks?'Você pode conversar, pedir trabalhos e cuidar das tarefas.':'Seu acesso é para acompanhar o trabalho, sem pedir nem mudar nada.'}</p></header>
    <section class="td-group"><h2>${talks?'Com quem você quer começar?':'Quem trabalha aqui'}</h2><div class="td-team">${agents.map(person=>talks?`<button type="button" data-welcome-agent="${esc(person.id)}">${card(person)}</button>`:`<div>${card(person)}</div>`).join('')}</div></section>
    <div class="wl-acts"><button class="${talks?'wl-quiet':'wl-main'}" type="button" data-welcome="today">${talks?'Ver o painel primeiro':'Ver o painel'}</button></div>`;
  body.querySelector(asking?'input':'h1').focus({preventScroll:true});
  void hydrateAgentPortraits(body);
 }
 const next=()=>{if(disposed)return;asking=false;draw();};
 body.addEventListener('submit',async event=>{
  event.preventDefault();
  if(await submitName(event.target,async value=>{await onName(value);known=value;}))next();
 });
 body.addEventListener('click',event=>{
  const agent=event.target.closest('[data-welcome-agent]'),action=event.target.closest('[data-welcome]')?.dataset.welcome;
  if(agent)onPick(agent.dataset.welcomeAgent);
  else if(action==='skip')next();
  else if(action==='today')onToday();
 });
 draw();
 return {destroy(){disposed=true;host.innerHTML='';}};
}
