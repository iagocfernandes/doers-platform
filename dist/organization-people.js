import {escapeHTML as esc} from './ui.js';

const ROLES={owner:'Responsável',operator:'Operador',viewer:'Somente leitura'};
const ABOUT={operator:'pede trabalho, muda agentes e sugere regras',viewer:'consulta, sem pedir nem mudar nada'};

// One instance belongs to one organization and one signed-in owner; the host replaces it when either changes.
export function mountOrganizationPeople(root,{organization,request,confirm,failure,formatDate,onSessionExpired=()=>{},onBusy=()=>{}}){
 const url='/api/organizations/'+encodeURIComponent(organization.id)+'/people';
 let people=null,error='',notice=null,busy=false,disposed=false;
 const active=()=>!disposed&&root.isConnected,off=()=>busy?'disabled':'';
 const valid=result=>{
  if(result?.organization_id!==organization.id||!Array.isArray(result.people))throw new Error('O serviço não confirmou quem tem acesso a esta organização.');
  return result.people;
 };
 function row(person){
  const id=`data-person="${esc(person.id)}"`,fixed=person.role==='owner',removed=person.status==='revoked';
  const when=person.changed_at?`${removed?'Acesso retirado':'Acesso alterado'} ${person.changed_by_you?'por você':'por outro responsável'} · ${esc(formatDate(person.changed_at))}`:removed?'Acesso retirado fora do painel':'';
  const actions=fixed?`<span class="badge badge-gray">${ROLES.owner}</span>`:removed
   ?`<button type="button" class="btn btn-secondary" data-do="restore" ${id} ${off()}>Devolver acesso</button>`
   :`<select data-role ${id} aria-label="Papel de ${esc(person.name)}" ${off()}>${['operator','viewer'].map(role=>`<option value="${role}" ${role===person.role?'selected':''}>${ROLES[role]}</option>`).join('')}</select><button type="button" class="btn btn-secondary" data-do="remove" ${id} ${off()}>Tirar acesso</button>`;
  return `<li class="live-learning-row"><p><strong>${esc(person.name)}</strong>${person.you?' (você)':''}<br>${esc([person.email,removed?ROLES[person.role]:''].filter(Boolean).join(' · '))}${when?`<br>${when}`:''}</p><span class="live-rule-actions">${actions}</span></li>`;
 }
 function draw(){
  if(!active())return;
  if(!people){
   root.innerHTML=error?`<section class="card empty-state"><h3>Pessoas indisponíveis</h3><p>${esc(error)}</p><button type="button" class="btn btn-secondary" data-do="retry">Tentar novamente</button></section>`:'<div class="card empty-state" role="status">Consultando quem tem acesso…</div>';
   return;
  }
  const inside=people.filter(p=>p.status==='active'),outside=people.filter(p=>p.status==='revoked');
  root.innerHTML=`${notice?`<p class="live-action-message live-action-${notice.phase}" role="status">${esc(notice.message)}</p>`:''}
   <p class="live-note live-memory-guidance">${Object.entries(ABOUT).map(([role,text])=>`<strong>${ROLES[role]}:</strong> ${text}.`).join(' ')} O acesso de um responsável não muda por aqui.</p>
   <section class="card live-people"><h3>Com acesso</h3><ul>${inside.map(row).join('')}</ul></section>
   ${outside.length?`<section class="card live-people"><h3>Sem acesso</h3><ul>${outside.map(row).join('')}</ul>
    <p class="live-note">Agentes, regras, aprendizados e tarefas continuam na empresa. Para quem saiu, confira à parte: o número no WhatsApp dos agentes, as rotinas que a pessoa criou, as contas conectadas em Integrações e as senhas que a pessoa conhecia.</p></section>`:''}`;
 }
 const QUESTIONS={
  remove:p=>({title:`Tirar o acesso de ${p.name}?`,message:'A pessoa deixa de usar o painel na hora, inclusive em abas já abertas. Uma resposta já em andamento pode terminar. O que ela pediu e ainda não começou só é barrado se a conferência de acesso estiver ligada neste servidor. Agentes, regras, aprendizados e tarefas continuam na empresa.',confirmLabel:'Tirar acesso'}),
  restore:p=>({title:`Devolver o acesso de ${p.name}?`,message:`Volta como ${ROLES[p.role]}. Pedidos que pararam na saída não recomeçam sozinhos.`,confirmLabel:'Devolver acesso'}),
  role:(p,role)=>({title:`Mudar ${p.name} para ${ROLES[role]}?`,message:`${ROLES[role]}: ${ABOUT[role]}.${role==='viewer'?' Uma resposta já em andamento pode terminar.':''} Vale na hora no painel.`,confirmLabel:'Mudar papel'}),
 };
 const DONE={remove:p=>`${p.name} não tem mais acesso.`,restore:p=>`${p.name} voltou a ter acesso.`,role:(p,role)=>`${p.name} agora é ${ROLES[role]}.`};
 async function change(action,id,role){
  const person=people?.find(p=>p.id===id);if(!person||busy)return;
  role=role||person.role;
  // Redraw on refusal, so the menu goes back to the current role.
  if(!await confirm(QUESTIONS[action](person,role)))return draw();
  if(busy||!active())return;
  busy=true;onBusy(true);notice={phase:'pending',message:'Aguardando a confirmação.'};draw();
  try{
   people=valid(await request(url+'/'+encodeURIComponent(id),{method:'PATCH',body:{role,status:action==='remove'?'revoked':'active',expected_role:person.role,expected_status:person.status}}));
   notice={phase:'success',message:DONE[action](person,role)};
  }catch(e){
   if(!active())return;if(e.status===401)return onSessionExpired();
   // The answer may have been lost after the change, so always show what is true now.
   let fresh=false;try{people=valid(await request(url));fresh=true}catch(again){if(again.status===401)return onSessionExpired()}
   notice={phase:e.status===409?'conflict':'error',message:failure(e)+(fresh?' A lista foi atualizada; confira antes de tentar novamente.':' Use Atualizar para conferir.')};
  }finally{busy=false;onBusy(false)}
  draw();root.querySelector('.live-action-message')?.scrollIntoView?.({block:'center'});
 }
 async function load(){
  if(busy)return;
  people=null;error='';notice=null;draw();
  try{people=valid(await request(url))}catch(e){if(!active())return;if(e.status===401)return onSessionExpired();error=failure(e)}
  draw();
 }
 const click=event=>{const b=event.target.closest('[data-do]');if(!b||b.disabled)return;if(b.dataset.do==='retry')return load();change(b.dataset.do,b.dataset.person)};
 const choose=event=>{if(event.target.matches('[data-role]'))change('role',event.target.dataset.person,event.target.value)};
 root.addEventListener('click',click);root.addEventListener('change',choose);load();
 return {refresh:load,busy:()=>busy,destroy(){disposed=true;root.removeEventListener('click',click);root.removeEventListener('change',choose);root.replaceChildren()}};
}
