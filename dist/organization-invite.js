import {escapeHTML as esc} from './ui.js';

const ROLES={operator:'Você vai conversar com os agentes da empresa e cuidar das tarefas.',viewer:'Você vai acompanhar o trabalho dos agentes, sem pedir nem mudar nada.'};

// The link's secret stays after "#", so the browser never sends it to a server or keeps it in a log.
export const inviteLink=(origin,token)=>origin+'/#convite?codigo='+token;
export function inviteRoute(hash){
 const [area,search='']=String(hash).slice(1).split('?');
 if(area!=='convite')return null;
 const token=new URLSearchParams(search).get('codigo')||'';
 return {token:/^[0-9a-f]{64}$/.test(token)?token:''};
}
async function proof(token){
 const digest=await crypto.subtle.digest('SHA-256',new TextEncoder().encode(token));
 return [...new Uint8Array(digest)].map(byte=>byte.toString(16).padStart(2,'0')).join('');
}

// One instance belongs to one link and one signed-in account (or none); the host replaces it when either changes.
export function mountInvitation(root,{token,actor=null,auth,request,card,failure,onEntered,onLeave,onSwitchAccount}){
 let info=null,phase='loading',message='',busy=false,disposed=false,mode='create',name='',email=actor?.email||'',signedIn=!!actor;
 const active=()=>!disposed&&root.isConnected,off=()=>busy?'disabled':'';
 const leave=label=>`<button class="auth-link auth-back" type="button" data-do="leave" ${off()}>${label}</button>`;
 const status=()=>`<p class="auth-message" role="status">${esc(message)}</p>`;
 function draw(){
  if(!active())return;
  if(phase!=='ready'){
   const TEXT={loading:['Abrindo seu convite','Conferindo o link.'],invalid:['Este convite não vale mais','Ele venceu, já foi usado ou foi cancelado. Se você já aceitou, é só entrar. Se não, peça outro a quem convidou você.'],
    unavailable:['Não foi possível abrir o convite',message],confirm:['Confirme seu e-mail',`Enviamos uma mensagem para ${info?.email}. Confirme por ela e depois abra este convite de novo.`]}[phase];
   root.innerHTML=card(TEXT[0],TEXT[1],phase==='loading'?'':`<div class="auth-recovery-state">${phase==='unavailable'?'<button class="btn btn-primary" type="button" data-do="retry">Tentar novamente</button>':''}${leave(signedIn?'Ir para o painel':'Ir para a entrada')}</div>`);
   return;
  }
  const title=`${info.organization_name} convidou você`,role=ROLES[info.role]||`Seu acesso será ${info.role}.`;
  if(signedIn&&email.toLowerCase()===info.email){
   root.innerHTML=card(title,role,`<form data-form="accept"><p class="auth-guidance">Conta: ${esc(info.email)}</p>${status()}<button class="btn btn-primary" type="submit" ${off()}>Aceitar convite</button>${leave('Agora não')}</form>`);
  }else if(signedIn){
   root.innerHTML=card('Este convite é para outra conta',`Ele é de ${info.email}. Você está usando ${email||'outra conta'}.`,`<div class="auth-recovery-state"><button class="btn btn-primary" type="button" data-do="switch">Sair e usar a conta convidada</button>${leave('Voltar ao painel')}</div>`);
  }else{
   const create=mode==='create';
   root.innerHTML=card(title,create?role+' Crie sua conta para entrar.':role+' Entre com a sua conta.',`<form data-form="${mode}"><label for="invited-email">E-mail</label><input id="invited-email" type="email" autocomplete="username" readonly value="${esc(info.email)}">
    ${create?`<label for="invited-name">Seu nome</label><input id="invited-name" type="text" autocomplete="name" maxlength="120" required value="${esc(name)}">`:''}
    <label for="invited-password">Senha</label><input id="invited-password" type="password" autocomplete="${create?'new-password':'current-password'}" ${create?'minlength="8" aria-describedby="invited-guidance"':''} required>
    ${create?'<span class="auth-guidance" id="invited-guidance">Use pelo menos 8 caracteres.</span><label for="invited-confirm">Confirme a senha</label><input id="invited-confirm" type="password" autocomplete="new-password" minlength="8" required>':''}
    ${status()}<button class="btn btn-primary" type="submit" ${off()}>${create?'Criar conta e entrar':'Entrar e aceitar'}</button><button class="auth-link auth-back" type="button" data-do="mode" ${off()}>${create?'Já tenho conta na Doers':'Ainda não tenho conta'}</button></form>`);
  }
 }
 async function load(){
  phase='loading';message='';draw();
  if(!token){phase='invalid';draw();return}
  try{info=await request('/api/invites/preview',{method:'POST',body:{token},authorization:'none'});phase='ready'}
  catch(e){phase=e.status===404?'invalid':'unavailable';message=failure(e)}
  draw();
 }
 async function accept(){
  try{
   const result=await request('/api/invites/accept',{method:'POST',body:{token}});
   if(!active())return;
   disposed=true;await onEntered(result.organization_id,info.email);
  }catch(e){
   if(!active())return;
   if(e.status===404)phase='invalid';
   if(e.status===401)signedIn=false;
   // The account already exists by now, so the next screen only asks to accept again.
   message=failure(e);
  }
 }
 async function enter(form){
  const password=form.querySelector('#invited-password').value,confirm=form.querySelector('#invited-confirm');
  if(confirm&&confirm.value!==password){message='As senhas precisam ser iguais.';form.querySelector('.auth-message').textContent=message;return}
  name=form.querySelector('#invited-name')?.value.trim()||name;
  const known=()=>{mode='login';message='Você já tem conta na Doers. Entre com a sua senha.'};
  busy=true;message='';form.querySelectorAll('button').forEach(button=>{button.disabled=true});form.querySelector('.auth-message').textContent='Entrando…';
  try{
   const result=mode==='create'
    ?await auth.signUp({email:info.email,password,options:{data:{full_name:name,invite_proof:await proof(token)},emailRedirectTo:root.ownerDocument.location.origin}})
    :await auth.signInWithPassword({email:info.email,password});
   if(!active())return;
   if(result.error){
    if(result.error.code==='user_already_exists'||result.error.code==='email_exists')known();
    else if(result.error.code==='weak_password')message='Essa senha é fraca. Escolha uma mais forte.';
    else message=mode==='create'?'Não foi possível criar a conta agora. Tente novamente ou peça outro convite.':'Não foi possível entrar. Confira a senha.';
   }else if(result.data.session){signedIn=true;email=result.data.user?.email||info.email;await accept()}
   // Supabase answers an existing account without a session and without identities, instead of an error.
   else if(result.data.user?.identities?.length===0)known();
   else phase='confirm';
  }catch{message='Não foi possível conectar. Tente novamente.'}
  finally{busy=false}
  draw();
 }
 const submit=async event=>{
  event.preventDefault();const form=event.target.closest('[data-form]');if(!form||busy)return;
  if(form.dataset.form!=='accept')return enter(form);
  busy=true;message='';draw();await accept();busy=false;draw();
 };
 const click=event=>{
  const action=event.target.closest('[data-do]')?.dataset.do;if(!action||busy)return;
  if(action==='retry')load();
  if(action==='mode'){mode=mode==='create'?'login':'create';message='';draw()}
  if(action==='leave'){disposed=true;onLeave()}
  if(action==='switch'){disposed=true;onSwitchAccount()}
 };
 root.addEventListener('submit',submit);root.addEventListener('click',click);load();
 return {busy:()=>busy,destroy(){disposed=true;root.removeEventListener('submit',submit);root.removeEventListener('click',click)}};
}
