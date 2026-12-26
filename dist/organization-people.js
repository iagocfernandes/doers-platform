import {escapeHTML as esc} from './ui.js';
import {inviteLink} from './organization-invite.js';

const ROLES={owner:'Responsável',operator:'Operador',viewer:'Somente leitura'};
const ABOUT={operator:'pede trabalho, muda agentes e sugere regras',viewer:'consulta, sem pedir nem mudar nada'};

// One instance belongs to one organization and one signed-in owner; the host replaces it when either changes.
export function mountOrganizationPeople(root,{organization,request,confirm,failure,formatDate,origin=location.origin,copy=text=>navigator.clipboard.writeText(text),onSessionExpired=()=>{},onBusy=()=>{}}){
 const url='/api/organizations/'+encodeURIComponent(organization.id)+'/people',invitesUrl=url.replace(/people$/,'invites');
 // The link comes once, in the answer that created it. It stays only in this screen's memory.
 let invites=null,invitesError='',made=null,draft={email:'',role:'operator'};
 let people=null,error='',notice=null,busy=false,disposed=false;
 const active=()=>!disposed&&root.isConnected,off=()=>busy?'disabled':'';
 const valid=result=>{
  if(result?.organization_id!==organization.id||!Array.isArray(result.people))throw new Error('O serviço não confirmou quem tem acesso a esta organização.');
  return result.people;
 };
 const validInvites=result=>{
  if(result?.organization_id!==organization.id||!Array.isArray(result.invites))throw new Error('O serviço não confirmou os convites desta organização.');
  return result.invites;
 };
 function row(person){
  const id=`data-person="${esc(person.id)}"`,fixed=person.role==='owner',removed=person.status==='revoked';
  const when=person.changed_at?`${removed?'Acesso retirado':'Acesso alterado'} ${person.changed_by_you?'por você':'por outro responsável'} · ${esc(formatDate(person.changed_at))}`:removed?'Acesso retirado fora do painel':'';
  const actions=fixed?`<span class="badge badge-gray">${ROLES.owner}</span>`:removed
   ?`<button type="button" class="btn btn-secondary" data-do="restore" ${id} ${off()}>Devolver acesso</button>`
   :`<select data-role ${id} aria-label="Papel de ${esc(person.name)}" ${off()}>${roleOptions(person.role)}</select><button type="button" class="btn btn-secondary" data-do="remove" ${id} ${off()}>Tirar acesso</button>`;
  return `<li class="live-learning-row"><p><strong>${esc(person.name)}</strong>${person.you?' (você)':''}<br>${esc([person.email,removed?ROLES[person.role]:''].filter(Boolean).join(' · '))}${when?`<br>${when}`:''}</p><span class="live-rule-actions">${actions}</span></li>`;
 }
 const roleOptions=selected=>['operator','viewer'].map(role=>`<option value="${role}" ${role===selected?'selected':''}>${ROLES[role]}</option>`).join('');
 function inviteSection(){
  const open=!invites?`<p class="live-note">${esc(invitesError)}</p>`:invites.length?`<h4>Convites em aberto</h4><ul>${invites.map(invite=>`<li class="live-learning-row"><p><strong>${esc(invite.email)}</strong><br>${esc(ROLES[invite.role]||'')} · ${invite.expired?'venceu em':'vale até'} ${esc(formatDate(invite.expires_at))}</p><span class="live-rule-actions"><button type="button" class="btn btn-secondary" data-do="cancel-invite" data-invite="${esc(invite.id)}" ${off()}>${invite.expired?'Retirar da lista':'Cancelar convite'}</button></span></li>`).join('')}</ul>`:'';
  const link=made?`<div class="live-invite-link"><label for="invite-link">Link de ${esc(made.email)}</label><span class="live-rule-actions"><input id="invite-link" type="text" readonly value="${esc(made.link)}"><button type="button" class="btn btn-secondary" data-do="copy">Copiar link</button></span><p class="live-note">Envie só para essa pessoa. O link vale uma vez, por 7 dias, e não aparece de novo depois que você sair desta tela. Se perder, crie outro convite.</p></div>`:'';
  return `<section class="card live-people"><h3>Convidar pessoa</h3>
   ${invites?`<form data-invite-form><label for="invite-email">E-mail</label><label for="invite-role">Papel</label><input id="invite-email" type="email" maxlength="254" autocomplete="off" required value="${esc(draft.email)}" placeholder="pessoa@empresa.com" ${off()}><select id="invite-role" ${off()}>${roleOptions(draft.role)}</select><button type="submit" class="btn btn-primary" ${off()}>Criar convite</button></form>
   <p class="live-note">A Doers não envia e-mail: você recebe um link e manda por onde preferir. A pessoa passa a ver os agentes desta empresa e o que eles sabem.</p>`:''}${link}${open}</section>`;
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
   ${inviteSection()}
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
 // Invites are a separate answer: without them, removing access keeps working.
 async function readInvites(){
  try{invites=validInvites(await request(invitesUrl));invitesError=''}catch(e){if(e.status===401)throw e;invites=null;invitesError=failure(e)}
 }
 async function changeInvite(pending,work){
  if(busy)return;
  const before=made;
  busy=true;onBusy(true);notice={phase:'pending',message:pending};draw();
  try{notice={phase:'success',message:await work()}}
  catch(e){if(!active())return;if(e.status===401)return onSessionExpired();notice={phase:e.status===409?'conflict':'error',message:failure(e)}}
  // The answer may have been lost after the change, so always show what is open now.
  try{await readInvites()}catch{if(active())onSessionExpired();return}finally{busy=false;onBusy(false)}
  // A new link goes to the middle of the screen, away from the floating assistant button.
  draw();root.querySelector(made&&made!==before?'.live-invite-link':'.live-action-message')?.scrollIntoView?.({block:'center'});
 }
 const invite=()=>changeInvite('Criando o convite.',async()=>{
  const wanted={...draft},result=await request(invitesUrl,{method:'POST',body:wanted});
  if(result?.organization_id!==organization.id||!/^[0-9a-f]{64}$/.test(result.token||''))throw new Error('O serviço não confirmou o convite.');
  made={email:result.email,link:inviteLink(origin,result.token)};draft={email:'',role:'operator'};
  return `Convite criado para ${result.email}. Copie o link abaixo e envie para a pessoa.`;
 });
 async function cancelInvite(id){
  const target=invites?.find(item=>item.id===id);if(!target||busy)return;
  if(!target.expired&&!await confirm({title:`Cancelar o convite de ${target.email}?`,message:'O link que você enviou deixa de funcionar.',confirmLabel:'Cancelar convite'}))return;
  if(!active())return;
  return changeInvite('Cancelando o convite.',async()=>{
   validInvites(await request(invitesUrl+'/'+encodeURIComponent(id)+'/cancel',{method:'POST',body:{}}));
   if(made?.email===target.email)made=null;
   return `O convite de ${target.email} não vale mais.`;
  });
 }
 async function copyLink(button){
  const field=root.querySelector('#invite-link');
  try{await copy(field.value);button.textContent='Link copiado'}
  catch{field.focus();field.select();button.textContent='Copie o link selecionado'}
 }
 async function load(){
  if(busy)return;
  people=null;error='';notice=null;draw();
  try{[people]=await Promise.all([request(url).then(valid),readInvites()])}catch(e){if(!active())return;if(e.status===401)return onSessionExpired();error=failure(e)}
  draw();
 }
 const click=event=>{const b=event.target.closest('[data-do]');if(!b||b.disabled)return;if(b.dataset.do==='retry')return load();if(b.dataset.do==='copy')return copyLink(b);if(b.dataset.do==='cancel-invite')return cancelInvite(b.dataset.invite);change(b.dataset.do,b.dataset.person)};
 const choose=event=>{if(event.target.matches('[data-role]'))change('role',event.target.dataset.person,event.target.value)};
 const type=event=>{if(event.target.id==='invite-email')draft.email=event.target.value;if(event.target.id==='invite-role')draft.role=event.target.value};
 const submit=event=>{if(event.target.matches('[data-invite-form]')){event.preventDefault();invite()}};
 root.addEventListener('input',type);root.addEventListener('submit',submit);
 root.addEventListener('click',click);root.addEventListener('change',choose);load();
 return {refresh:load,busy:()=>busy,destroy(){disposed=true;root.removeEventListener('input',type);root.removeEventListener('submit',submit);root.removeEventListener('click',click);root.removeEventListener('change',choose);root.replaceChildren()}};
}
