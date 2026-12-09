// Agent administration forms: memory, routines and processes.
// Pure markup/reader helpers plus a confirmation dialog; network calls stay in live.js.
import {escapeHTML as esc} from './ui.js';

export const MEMORY_SECTIONS=[['memory','Memória do agente','Fatos, preferências e decisões que o agente usa no trabalho.'],['profile','Perfil do usuário','Quem é você e como prefere ser atendido.']];
const SECRET=/(?:api[_ -]?key|access[_ -]?token|refresh[_ -]?token|client[_ -]?secret|secret|token|password|senha|authorization|bearer|private[_ -]?key)\s*[:=]\s*\S+|\b(?:sk-[A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9]{16,}|xox[baprs]-[A-Za-z0-9-]{12,}|eyJ[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]+)|-----BEGIN [A-Z ]*PRIVATE KEY-----/i;
const DELIMITER='\n§\n';

export function memoryAddForm({pending=false}={}){
 const disabled=pending?'disabled':'';
 return `<details class="live-edit-form live-admin-create" data-memory-create ${pending?'open':''}><summary>Adicionar informação</summary><form data-add-memory novalidate><fieldset class="live-admin-choice" ${disabled}><legend>Tipo de informação</legend>${MEMORY_SECTIONS.map(([value,label,hint],i)=>`<label><input type="radio" name="section" value="${value}" ${i===0?'checked':''}><span><strong>${esc(label)}</strong><small>${esc(hint)}</small></span></label>`).join('')}</fieldset><label class="field">Informação<textarea name="text" rows="4" maxlength="12000" required ${disabled} placeholder="Ex.: Relatórios de vendas devem sair às segundas, em tópicos curtos."></textarea><small>Uma informação por item. Não inclua senhas, chaves ou tokens.</small></label><p class="field-error" role="status"></p><button class="btn btn-primary" type="submit" ${disabled}>${pending?'Confirmando…':'Guardar informação'}</button></form></details>`;
}

export function readMemoryAdd(form,entries=[]){
 const section=form.elements.section?.value||'memory',text=String(form.elements.text?.value||'').trim();
 if(!MEMORY_SECTIONS.some(([value])=>value===section))return{error:'Escolha o tipo de informação.'};
 if(!text)return{error:'Escreva a informação que o agente deve guardar.'};
 if(text.length>12000)return{error:'Use até 12.000 caracteres.'};
 if(text.includes('\u0000')||text.includes(DELIMITER))return{error:'O texto contém um separador reservado. Remova-o para salvar.'};
 if(SECRET.test(text))return{error:'Informações de acesso não podem ser guardadas na memória.'};
 if(entries.some(entry=>entry.section===section&&entry.text===text))return{error:'Esta informação já está guardada.'};
 return{body:{section,text}};
}

export function scheduleExpression(mode,time,expression){
 if(mode==='daily'||mode==='weekdays'||mode==='weekly'){
  const [hour,minute]=String(time||'').split(':');
  if(hour===undefined||minute===undefined||hour===''||minute==='')return{error:'Escolha um horário.'};
  const day=mode==='weekdays'?'1-5':mode==='weekly'?'1':'*';
  return{expression:`${Number(minute)} ${Number(hour)} * * ${day}`};
 }
 const value=String(expression||'').trim().replace(/\s+/g,' ');
 if(value.split(' ').length!==5||!/^[A-Za-z0-9*?,/ \-]+$/.test(value))return{error:'Informe uma expressão com cinco campos: minuto, hora, dia, mês e dia da semana.'};
 return{expression:value};
}

export function routineCreateForm({processes=[],timezone='America/Sao_Paulo',pending=false}={}){
 const disabled=pending?'disabled':'';
 const available=processes.filter(p=>p.enabled!==false);
 return `<details class="live-edit-form live-admin-create" data-routine-create ${pending?'open':''}><summary>Nova rotina</summary><form data-create-routine novalidate><label class="field">Nome da rotina<input name="name" maxlength="160" required ${disabled} placeholder="Ex.: Resumo das tarefas da semana"></label><label class="field">O que o agente deve fazer<textarea name="prompt" rows="5" maxlength="8000" required ${disabled} placeholder="Descreva o resultado esperado, as fontes a consultar e o formato da resposta."></textarea><small>A instrução fica guardada no Hermes e não é exibida novamente por esta tela. Não inclua senhas ou chaves.</small></label><div class="live-admin-row"><label class="field">Frequência<select name="schedule_mode" ${disabled}><option value="weekdays">Dias úteis</option><option value="daily">Todos os dias</option><option value="weekly">Toda segunda-feira</option><option value="advanced">Expressão de agendamento avançada</option></select></label><label class="field" data-time-field>Às<input name="time" type="time" value="09:00" required ${disabled}></label></div><label class="field" data-cron-field hidden>Expressão de agendamento<input name="expression" maxlength="100" placeholder="0 9 * * 1-5" ${disabled}><small>Cinco campos: minuto, hora, dia, mês e dia da semana.</small></label><small class="live-note">Fuso horário: ${esc(timezone)} · Resultado guardado no histórico do agente, sem envio por canais.</small>${available.length?`<fieldset class="live-admin-processes" ${disabled}><legend>Processos que a rotina deve seguir <small>(opcional, até 10)</small></legend>${available.map(p=>`<label><input type="checkbox" name="skills" value="${esc(p.name)}"><span>${esc(p.name)}</span></label>`).join('')}</fieldset>`:''}<p class="field-error" role="status"></p><button class="btn btn-primary" type="submit" ${disabled}>${pending?'Confirmando…':'Criar rotina'}</button></form></details>`;
}

export function bindScheduleMode(form){
 const mode=form.elements.schedule_mode;if(!mode)return;
 const sync=()=>{const advanced=mode.value==='advanced';form.querySelector('[data-time-field]').hidden=advanced;form.querySelector('[data-cron-field]').hidden=!advanced};
 mode.addEventListener('change',sync);sync();
}

export function readRoutineCreate(form,timezone='America/Sao_Paulo'){
 const name=String(form.elements.name?.value||'').trim(),prompt=String(form.elements.prompt?.value||'').trim();
 if(!name)return{error:'Informe um nome para a rotina.'};
 if(!prompt)return{error:'Descreva o que o agente deve fazer.'};
 if(prompt.length>8000)return{error:'A instrução pode ter até 8.000 caracteres.'};
 if(SECRET.test(prompt))return{error:'A instrução parece conter uma senha ou chave. Remova-a antes de salvar.'};
 const schedule=scheduleExpression(form.elements.schedule_mode?.value,form.elements.time?.value,form.elements.expression?.value);
 if(schedule.error)return{error:schedule.error};
 const skills=[...form.querySelectorAll('input[name="skills"]:checked')].map(input=>input.value);
 if(skills.length>10)return{error:'Escolha até 10 processos.'};
 return{body:{name,prompt,schedule:{expression:schedule.expression,timezone},skills}};
}

// Resolves true only after an explicit click on the confirm button.
export function confirmAction({title,message,confirmLabel='Confirmar',documentRef=document}){
 return new Promise(resolve=>{
  const dialog=documentRef.createElement('dialog');dialog.className='modal live-admin-confirm';dialog.setAttribute('aria-labelledby','live-admin-confirm-title');
  dialog.innerHTML=`<header class="modal-head"><div><h2 id="live-admin-confirm-title">${esc(title)}</h2></div></header><div class="modal-body"><p>${esc(message)}</p></div><footer class="modal-footer"><button type="button" class="btn btn-secondary" data-cancel>Cancelar</button><button type="button" class="btn btn-danger" data-confirm>${esc(confirmLabel)}</button></footer>`;
  const previous=documentRef.activeElement;let answer=false;
  const finish=value=>{answer=value;if(dialog.open&&typeof dialog.close==='function')dialog.close();else done()};
  const done=()=>{dialog.remove();previous?.focus?.();resolve(answer)};
  dialog.addEventListener('close',done,{once:true});
  dialog.addEventListener('cancel',event=>{event.preventDefault();finish(false)});
  dialog.querySelector('[data-cancel]').onclick=()=>finish(false);
  dialog.querySelector('[data-confirm]').onclick=()=>finish(true);
  documentRef.body.append(dialog);
  if(typeof dialog.showModal==='function')dialog.showModal();else dialog.setAttribute('open','');
  dialog.querySelector('[data-cancel]').focus();
 });
}

export function processToggleMarkup(process,{pending=false,readOnly=false}={}){
 if(readOnly)return '';
 if(process.capabilities?.toggle!==true)return process.control_reason?`<p class="live-note">${esc(process.control_reason)}</p>`:'';
 const on=process.enabled!==false;
 return `<div class="live-process-activation"><p>${on?'Ativo: o agente pode seguir este processo em novas conversas e rotinas.':'Desativado: o agente não usa este processo em novas conversas e rotinas.'}</p><button type="button" class="btn ${on?'btn-secondary':'btn-primary'}" data-process-activation="${esc(process.id)}" data-enabled="${on?'false':'true'}" ${pending?'disabled':''}>${pending?'Confirmando…':on?'Desativar processo':'Ativar processo'}</button><small>Vale para novas sessões. Conversas em andamento mantêm a configuração anterior.</small></div>`;
}
