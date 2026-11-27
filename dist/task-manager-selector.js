import {escapeHTML as esc} from './ui.js';

const managers = new Set(['doers', 'notion']);
const errors = error => {
  if(error?.status===401)return 'Sua sessão expirou. Entre novamente.';
  if(error?.status===403)return 'Somente o proprietário pode alterar o gestor de tarefas.';
  if(error?.status===409)return error?.code==='notion_not_ready'
    ? 'O Notion ainda não tem um destino autorizado com ações prontas. Escolha o destino antes de tentar novamente.'
    : 'Esta escolha mudou. Atualize e revise antes de salvar.';
  return 'Não foi possível confirmar o gestor. O gestor atual não foi alterado.';
};

export function mountTaskManagerSelector(root,{api,url,organizationId,agentId,profileId,owner=false,onSessionExpired=()=>{},onContextChange=()=>{}}={}){
  let disposed=false,loading=true,saving=false,snapshot=null,choice=null,notice='';
  const active=()=>!disposed&&root.isConnected;
  const scoped=value=>value&&value.organization_id===organizationId&&value.agent_id===agentId&&value.profile_id===profileId&&managers.has(value.manager)&&Number.isInteger(value.revision)&&value.revision>=0&&typeof value.read_only==='boolean'&&typeof value.notion_ready==='boolean'&&typeof value.runtime_ready==='boolean';
  const request=async(options={})=>{const value=await api(url(),options);if(!scoped(value))throw Error('Task-manager scope mismatch');return value;};
  const writable=()=>owner&&snapshot?.read_only===false&&!saving;
  const selected=value=>value===snapshot?.manager;
  function render(){
    if(!active())return;
    const pending=choice&&choice!==snapshot?.manager?choice:null;
    const state=notice||(loading?'Consultando gestor de tarefas…':snapshot?.read_only?'Seu acesso permite apenas consultar este gestor.':!owner?'Somente o proprietário pode alterar este gestor.':'');
    root.innerHTML=`<section class="task-manager-selector" aria-labelledby="task-manager-title">
      <div class="task-manager-selector__heading"><div><h3 id="task-manager-title">Gestor de tarefas</h3><p>Escolha onde o Steve cria e edita tarefas. Esta regra vale para a organização; documentos e bases do Workspace continuam disponíveis.</p></div><button class="btn btn-secondary" type="button" data-task-manager-refresh ${loading||saving?'disabled':''}>Atualizar</button></div>
      <p class="task-manager-selector__status" role="status" aria-live="polite">${esc(state)}</p>
      ${snapshot?`<div class="task-manager-selector__options" role="radiogroup" aria-label="Gestor de tarefas autorizado">
        ${option('doers','Doers','Tarefas ficam no gestor nativo da Doers. O Workspace segue disponível.',selected('doers'),writable())}
        ${option('notion','Notion',snapshot.notion_ready&&snapshot.runtime_ready?'O Steve usa o destino do Notion já autorizado neste perfil.':!snapshot.notion_ready?'Autorize uma fonte e as ações do Notion antes de escolher este gestor.':'Aguarde a confirmação dos runtimes da organização antes de escolher o Notion.',selected('notion'),writable(),!snapshot.notion_ready||!snapshot.runtime_ready)}
      </div>`:''}
      ${pending?`<section class="task-manager-selector__review" aria-labelledby="task-manager-review"><h4 id="task-manager-review">Revisar alteração</h4><p>${pending==='notion'?'O Steve deixará de usar tarefas nativas e passará a usar o destino autorizado do Notion.':'O Steve voltará a usar as tarefas nativas da Doers.'}</p><div><button class="btn btn-secondary" type="button" data-task-manager-cancel>Cancelar</button><button class="btn btn-primary" type="button" data-task-manager-confirm ${saving?'disabled':''}>Confirmar gestor</button></div></section>`:''}
    </section>`;
    root.querySelector('[data-task-manager-refresh]')?.addEventListener('click',refresh);
    root.querySelectorAll('[data-task-manager-choice]').forEach(control=>control.addEventListener('change',()=>{
      const manager=control.value;
      if(!writable()||!managers.has(manager)||manager===snapshot.manager)return;
      if(manager==='notion'&&(!snapshot.notion_ready||!snapshot.runtime_ready)){notice=snapshot.notion_ready?'Aguarde a confirmação dos runtimes da organização antes de escolher o Notion.':'Autorize uma fonte e as ações do Notion antes de escolhê-lo.';render();return;}
      choice=manager;notice='';render();
    }));
    root.querySelector('[data-task-manager-cancel]')?.addEventListener('click',()=>{choice=null;notice='Alteração cancelada.';render();});
    root.querySelector('[data-task-manager-confirm]')?.addEventListener('click',save);
    onContextChange();
  }
  async function refresh(){
    if(!active()||saving)return;
    loading=true;notice='';choice=null;render();
    try{snapshot=await request();}
    catch(error){notice=errors(error);if(error?.status===401)onSessionExpired();}
    finally{if(active()){loading=false;render();}}
  }
  async function save(){
    if(!writable()||!choice||choice===snapshot.manager)return;
    saving=true;notice='';render();
    try{
      snapshot=await request({method:'POST',body:{manager:choice,expected_revision:snapshot.revision,idempotency_key:crypto.randomUUID()}});
      notice='Gestor confirmado. O Steve usará '+(snapshot.manager==='notion'?'o Notion':'a Doers')+' nas próximas tarefas.';choice=null;
    }catch(error){notice=errors(error);if(error?.status===401)onSessionExpired();}
    finally{if(active()){saving=false;render();}}
  }
  refresh();
  return {refresh,busy:()=>loading||saving,destroy(){disposed=true;root.replaceChildren();}};
}

function option(value,title,description,checked,enabled,disabled=false){
  return `<label class="task-manager-selector__option${checked?' is-current':''}${disabled?' is-unavailable':''}"><input type="radio" name="task-manager" value="${value}" data-task-manager-choice ${checked?'checked':''} ${!enabled||disabled?'disabled':''}><span><strong>${title}</strong><small>${esc(description)}</small></span>${checked?'<b>Atual</b>':''}</label>`;
}
