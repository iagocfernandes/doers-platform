import {mountSharedReviewSubmission} from './shared-communications.js';

async function collect(request, resource, property, limit){
 const items=[];
 let offset=0;
 for(;;){
  const suffix=resource.includes('?')?'&':'?';
  const page=await request(resource+suffix+new URLSearchParams({limit,offset}));
  items.push(...(page[property]||[]));
  if(!Number.isInteger(page.next_offset)||page.next_offset<=offset)return items;
  offset=page.next_offset;
 }
}

export function openReviewEntry({source,actor,request,signal,onSubmitted,onSessionExpired}){
 const dialog=document.createElement('dialog');
 dialog.className='doers-review-dialog';
 dialog.setAttribute('aria-labelledby','doers-review-dialog-title');
 dialog.innerHTML='<header><h2 id="doers-review-dialog-title">Enviar para revisão</h2><button type="button" aria-label="Fechar">×</button></header><div class="doers-review-fields" role="status">Buscando tarefas e revisores…</div>';
 const body=dialog.lastElementChild;
 const close=()=>dialog.close();
 let form=null;
 signal.addEventListener('abort',close,{once:true});
 dialog.firstElementChild.querySelector('button').addEventListener('click',close);
 dialog.addEventListener('close',()=>{
  signal.removeEventListener('abort',close);
  form?.destroy();
  dialog.remove();
 },{once:true});
 document.body.append(dialog);
 dialog.showModal();
 const requestReview=(path,options)=>request('office/reviews'+path,options);
 async function load(){
  try{
   const [tasks,directory,reviews]=await Promise.all([
    collect(request,'work','work_items',100),
    request('work/members'),
    collect(request,'office/reviews?queue=submitted&conversation_id='+encodeURIComponent(source.conversation_id),'reviews',50)
   ]);
   if(!dialog.open)return;
   const reviewers=(directory.members||[]).filter(member=>member.id!==actor&&['operator','owner'].includes(member.role));
   const revisions=reviews.filter(review=>review.source_thread?.id===source.conversation_id&&review.submitter?.profile_id===source.profile_id&&review.status==='changes_requested'&&review.capabilities?.submit_revision);
   body.replaceChildren();
   body.removeAttribute('role');
   const target=document.createElement('select');
   if(revisions.length){
    const label=document.createElement('label');
    label.textContent='Destino desta versão';
    revisions.forEach(review=>target.add(new Option(review.task.title+' · Atualizar entrega',review.id)));
    target.add(new Option('Iniciar outra revisão',''));
    label.append(target);
    body.append(label);
   }
   const action=document.createElement('div');
   body.append(action);
   function renderForm(){
    form?.destroy();form=null;
    const review=revisions.find(item=>item.id===target.value);
    if(!review&&(!reviewers.length||!tasks.length)){
     action.textContent=!reviewers.length?'A organização precisa ter outra pessoa com permissão para revisar.':'Crie uma tarefa em Trabalho para vincular a entrega.';
     return;
    }
    form=mountSharedReviewSubmission(action,{request:requestReview,source,tasks,reviewers,review,onSessionExpired,
     onSubmitted:result=>{if(dialog.open){close();onSubmitted(result);}}});
    action.querySelector('[data-submit-toggle]')?.click();
   }
   target.addEventListener('change',renderForm);
   renderForm();
  }catch(error){
   if(!dialog.open||signal.aborted)return;
   if(error.status===401){close();onSessionExpired();return;}
   body.textContent=error.message||'Não foi possível abrir a revisão.';
   const retry=document.createElement('button');
   retry.type='button';retry.textContent='Tentar novamente';
   retry.addEventListener('click',()=>{body.replaceChildren();void load();},{once:true});
   body.append(retry);
  }
 }
 void load();
 return close;
}
