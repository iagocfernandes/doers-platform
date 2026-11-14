import { icon, escapeHTML, openModal, toast } from './ui.js';
import { state, saveState } from './model.js';

const esc = escapeHTML;
const modes = [['mentions','Somente menções'],['all','Todas as mensagens'],['silent','Silencioso']];
const uid = () => globalThis.crypto?.randomUUID?.() || `demo-${Date.now()}-${Math.random().toString(36).slice(2)}`;
const groupDefaults = () => ['Doers / Estratégia','Doers / Projetos','Doers / Ideias'].map(name => ({id:uid(),name,enabled:false,mode:'mentions'}));
const groupRows = groups => groups.map((g,i) => `<div class="wa-group"><label class="wa-group-label"><input type="checkbox" data-group="${i}" ${g.enabled?'checked':''}><span>${esc(g.name)}</span></label><label class="wa-mode"><span class="wa-sr-only">Modo de ${esc(g.name)}</span><select data-mode="${i}" ${g.enabled?'':'disabled'}>${modes.map(([v,l])=>`<option value="${v}" ${g.mode===v?'selected':''}>${l}</option>`).join('')}</select></label></div>`).join('');
function bindGroups(body, groups){
 body.querySelectorAll('[data-group]').forEach(el=>el.addEventListener('change',()=>{groups[+el.dataset.group].enabled=el.checked;body.querySelector(`[data-mode="${el.dataset.group}"]`).disabled=!el.checked}));
 body.querySelectorAll('[data-mode]').forEach(el=>el.addEventListener('change',()=>{groups[+el.dataset.mode].mode=el.value}));
}
function wizard(existing=null){
 let step=existing?1:0, pairing='ready';
 const draft={name:existing?.name || 'Steve · Demonstração',number:existing?.number || '+55 (00) 00000-0002',groups:existing ? structuredClone(existing.groups || []) : groupDefaults()};
 const modal=openModal({title:existing?'Reconectar WhatsApp':'Conectar número',subtitle:'Fluxo demonstrativo · nenhuma conexão real será criada',content:'',footer:''});
 function draw(){
  const labels=['Identificação','Pareamento','Grupos','Revisão'];
  const progress=`<div class="wa-progress" aria-label="Etapa ${step+1} de 4">${labels.map((l,i)=>`<span class="${i===step?'is-current':i<step?'is-done':''}"><b>${i+1}</b>${l}</span>`).join('')}</div>`;
  let content='', footer='';
  if(step===0){content=`<h3>Identifique o número</h3><p>Use dados de demonstração para identificar esta conexão no painel.</p><label class="field wa-field">Nome da conexão<input name="name" maxlength="80" value="${esc(draft.name)}" autocomplete="off"></label><label class="field wa-field">Número de demonstração<input name="number" type="tel" maxlength="30" value="${esc(draft.number)}" autocomplete="off"></label><p class="wa-error" role="alert" hidden></p>`;footer=`<button class="btn btn-secondary" data-action="close">Fechar</button><button class="btn btn-primary" data-action="next">Continuar ${icon('arrow')}</button>`}
  if(step===1){content=`<h3>Simule o pareamento</h3><p>Este QR é ilustrativo e <strong>não pode ser escaneado</strong>. Nenhuma rede ou API será acessada.</p><div class="wa-qr" aria-label="Ilustração de QR não escaneável"><span>SIMULAÇÃO</span></div>${pairing==='error'?'<div class="wa-notice wa-notice-error" role="alert">Não foi possível simular o pareamento. Tente novamente.</div>':'<div class="wa-notice">O pareamento acontece apenas neste protótipo.</div>'}<button class="wa-link" data-action="error">Simular erro de pareamento</button>`;footer=`<button class="btn btn-secondary" data-action="back">Voltar</button><button class="btn btn-primary" data-action="pair">${pairing==='error'?'Tentar novamente':'Simular pareamento'}</button>`}
  if(step===2){content=`<h3>Escolha os grupos</h3><p>Selecione os grupos fictícios em que o Steve pode atuar e escolha o modo de cada um.</p><div class="wa-groups">${groupRows(draft.groups)}</div>`;footer=`<button class="btn btn-secondary" data-action="back">Voltar</button><button class="btn btn-primary" data-action="next">Continuar ${icon('arrow')}</button>`}
  if(step===3){content=`<h3>Revise a conexão</h3><p>Confira os dados antes de concluir a simulação.</p><div class="wa-review"><div><span>Nome</span><strong>${esc(draft.name)}</strong></div><div><span>Número</span><strong>${esc(draft.number)}</strong></div><div><span>Grupos habilitados</span><strong>${draft.groups.filter(g=>g.enabled).length}</strong></div></div><div class="wa-notice">Esta conexão é fictícia e fica salva apenas neste navegador.</div>`;footer=`<button class="btn btn-secondary" data-action="back">Voltar</button><button class="btn btn-primary" data-action="finish">Concluir conexão simulada</button>`}
  modal.body.innerHTML=progress+content;modal.footer.innerHTML=footer;
  if(step===2)bindGroups(modal.body,draft.groups);
 }
 modal.el.addEventListener('click',e=>{const action=e.target.closest('[data-action]')?.dataset.action;if(!action)return;
  if(action==='close'){modal.close();return}
  if(action==='back'){step=Math.max(0,step-1);draw();return}
  if(action==='error'){pairing='error';draw();return}
  if(action==='pair'){pairing='ready';step=2;draw();return}
  if(action==='next'){
   if(step===0){draft.name=modal.body.querySelector('[name=name]').value.trim();draft.number=modal.body.querySelector('[name=number]').value.trim();const error=modal.body.querySelector('.wa-error');if(!draft.name || draft.number.replace(/\D/g,'').length<8){error.textContent='Informe um nome e um número com pelo menos 8 dígitos.';error.hidden=false;return}}
   step++;draw();return;
  }
  if(action==='finish'){
   if(existing){const current=state.connections.find(c=>c.id===existing.id);if(!current){modal.close();toast('Conexão não encontrada');return}current.status='connected';current.groups=draft.groups}
   else state.connections.push({id:uid(),kind:'whatsapp',status:'connected',...draft});
   saveState();modal.close();toast(existing?'Reconexão simulada concluída':'Conexão simulada concluída');
  }
 });draw();
}
function manage(connection){
 const groups=structuredClone(connection.groups||[]);
 const modal=openModal({title:'Gerenciar grupos',subtitle:connection.name,content:`<p>Escolha onde o Steve pode atuar e como deve acompanhar cada grupo.</p><div class="wa-groups">${groupRows(groups)}</div>`,footer:`<button class="btn btn-secondary" data-action="close">Cancelar</button><button class="btn btn-primary" data-action="save">Salvar alterações</button>`});
 bindGroups(modal.body,groups);modal.footer.addEventListener('click',e=>{const a=e.target.closest('[data-action]')?.dataset.action;if(a==='close')modal.close();if(a==='save'){const current=state.connections.find(c=>c.id===connection.id);if(current){current.groups=groups;saveState();toast('Grupos atualizados')}modal.close()}});
}
function unlink(connection){
 const modal=openModal({title:'Desvincular número?',subtitle:'Esta ação remove a conexão simulada do painel.',content:`<p>Desvincular <strong>${esc(connection.name)}</strong> (${esc(connection.number)}) e suas configurações de grupos?</p>`,footer:'<button class="btn btn-secondary" data-action="cancel">Cancelar</button><button class="btn btn-primary" data-action="confirm">Desvincular</button>'});
 modal.footer.addEventListener('click',e=>{const a=e.target.closest('[data-action]')?.dataset.action;if(a==='cancel')modal.close();if(a==='confirm'){state.connections=state.connections.filter(c=>c.id!==connection.id);saveState();modal.close();toast('Número desvinculado')}});
}
function toolDetail(name){openModal({title:name,subtitle:'Disponível no protótipo',content:`<div class="wa-notice">Esta é uma prévia da integração com ${esc(name)}. Nenhuma conta é conectada e nenhuma autorização é solicitada.</div>`,footer:'<button class="btn btn-primary" data-close>Entendi</button>'}).el.querySelector('[data-close]').addEventListener('click',e=>e.target.closest('dialog').close())}
export function renderConnections(container){
 const connections=state.connections.filter(c=>c.kind==='whatsapp');
 container.innerHTML=`<div class="conn-page"><div class="conn-heading"><div><h1>Conexões</h1><p>Gerencie os canais e ferramentas que o Steve utiliza.</p></div><button class="btn btn-primary" data-action="new">${icon('plus')} Conectar número</button></div><section class="conn-section"><div class="conn-section-title"><div><h2>WhatsApp</h2><p>Números e grupos disponíveis para o Steve.</p></div></div>${connections.length?`<div class="conn-list">${connections.map((c,i)=>`<article class="card conn-card"><div class="conn-card-top"><div class="conn-service-icon wa-brand">${icon('whatsapp')}</div><div class="conn-card-info"><div class="conn-card-title"><h3>${esc(c.name)}</h3><span class="badge ${c.status==='connected'?'conn-connected':'conn-disconnected'}">${c.status==='connected'?'Conectado':'Desconectado'}</span></div><p>${esc(c.number)}</p></div></div><div class="conn-card-meta">${icon('group')} ${(c.groups||[]).filter(g=>g.enabled).length} de ${(c.groups||[]).length} grupos habilitados</div><div class="conn-actions"><button class="btn btn-secondary" data-action="groups" data-index="${i}">Gerenciar grupos</button><button class="btn btn-secondary" data-action="toggle" data-index="${i}">${c.status==='connected'?'Simular desconexão':'Reconectar'}</button><button class="conn-text-button" data-action="unlink" data-index="${i}">Desvincular</button></div></article>`).join('')}</div>`:'<div class="card conn-empty">Nenhum número conectado. Adicione um número de demonstração para começar.</div>'}</section><section class="conn-section"><div class="conn-section-title"><div><h2>Ferramentas</h2><p>Recursos para organizar o trabalho do Steve.</p></div></div><div class="conn-tools">${[['calendar','Google Agenda','Compromissos e contexto para reuniões.'],['check','Google Tarefas','Pendências e próximos passos em um só lugar.']].map(([ico,name,desc])=>`<article class="card conn-tool"><div class="conn-service-icon">${icon(ico)}</div><div><h3>${name}</h3><p>${desc}</p><span class="badge">Disponível no protótipo</span></div><button class="icon-btn" data-action="tool" data-name="${name}" aria-label="Ver detalhes de ${name}">${icon('chevron')}</button></article>`).join('')}</div></section></div>`;
 container.onclick=e=>{const target=e.target.closest('[data-action]');if(!target||!container.contains(target))return;const {action,index,name}=target.dataset;const c=connections[Number(index)];if(action==='new')wizard();if(action==='groups'&&c)manage(c);if(action==='unlink'&&c)unlink(c);if(action==='tool')toolDetail(name);if(action==='toggle'&&c){if(c.status==='connected'){c.status='disconnected';saveState();toast('Desconexão simulada')}else wizard(c)}};
}
