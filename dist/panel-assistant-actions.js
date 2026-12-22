import {panelAppearanceAllowed, validatePanelProposal} from './panel-assistant.js';
import {profileAllowsField} from './agent-context.js';

export const panelContextSignature = context => JSON.stringify({key:context?.key,revision:context?.revision,data:context?.data,actions:context?.actions});
const fail=(message,code='context_changed')=>Object.assign(new Error(message),{code});

/** Model output is a proposal. Scope, revision and authorization come from the current panel. */
// Only an answer naming the exact organization, binding and profile may reach the screen.
const fromTarget=(result,expected)=>{const scope=expected.data.scope;return result?.organization_id===scope.organization_id&&result.agent_id===scope.parent_id&&result.profile_id===scope.profile_id;};
const requireTarget=(result,expected)=>{if(!fromTarget(result,expected))throw fail('A alteração foi enviada, mas o serviço não confirmou os dados deste agente. Atualize antes de tentar novamente.','confirmation_pending');};
export function createPanelActionRunner({getContext,canWrite,api,url,getEditor,getWork=()=>null,getIntegrations=()=>null,onSnapshot=()=>{},onNavigate=()=>{},onBusy=()=>{}}){
 const keys=new Map();let busy=false;
 return async function apply(input,expected){
  const proposal=validatePanelProposal(input),current=getContext();
  if(!proposal)throw fail('A sugestão não contém uma configuração válida.','invalid_proposal');
  if(busy)throw fail('Aguarde a alteração em andamento.','busy');
  if(!canWrite())throw fail('Seu acesso não permite alterar esta configuração.','read_only');
  if(!expected||!current||panelContextSignature(expected)!==panelContextSignature(current))throw fail('A tela ou a configuração mudou. Peça ao Steve uma sugestão atualizada.');
  if(!current.actions.includes(proposal.kind))throw fail('Esta alteração não está disponível nesta tela.','unavailable');
  if(proposal.kind==='integration_configuration_prepare'){
   const view=getIntegrations();
   if(expected.profile_id!==current.profile_id)throw fail('O perfil mudou. Peça ao Steve uma sugestão atualizada.');
   if(expected.screen!=='integrations'||current.screen!=='integrations'||!view)throw fail('Abra as integrações deste agente para revisar a configuração.','unavailable');
   if(view.canPrepareConfiguration?.()!==true||view.prepareConfiguration?.(proposal.values)!==true)throw fail('Feche a configuração em edição para revisar esta sugestão.','unsaved_changes');
   return {message:'Configuração preparada para revisão.'};
  }
  const signature=panelContextSignature(expected),same=()=>signature===panelContextSignature(getContext())&&canWrite();
  const check=()=>{if(!same())throw fail('O contexto mudou. Atualize a tela para conferir o resultado.');};
  const identity=signature+JSON.stringify(proposal);if(!keys.has(identity))keys.set(identity,crypto.randomUUID());
  while(keys.size>32)keys.delete(keys.keys().next().value);
  const idempotency_key=keys.get(identity),v=proposal.values;
  busy=true;onBusy(true);
  try{
   if(proposal.kind==='navigate'){
    onNavigate(v.page);return {message:'Abri a área para você continuar a configuração.'};
   }
   if(proposal.kind==='work_open'||proposal.kind==='work_update'){
    const form=expected.data?.work_form,selected=form?.kind==='task'?form.task:null;
    const row=selected?.id===v.id?selected:expected.data?.work?.find(item=>item.id===v.id),view=getWork();
    if(expected.screen!=='work'||!view||!row)throw fail('Esta tarefa não está na consulta atual.','unavailable');
    if(proposal.kind==='work_open'){
     await view.openItem(v.id);return{message:'Tarefa aberta para revisão.'};
    }
    if(!Number.isInteger(row.revision)||row.revision<1||row.capabilities?.update!==true)throw fail('Esta tarefa não permite esta alteração.','read_only');
    if(row.dirty===true||selected?.id===v.id&&form.dirty===true)throw fail('Salve ou descarte o rascunho desta tarefa antes de aplicar a sugestão.','unsaved_changes');
    const changes={...v.changes},definitions=expected.data?.property_definitions||[];
    if(changes.assignee_profile_id!==undefined&&changes.assignee_profile_id!==null&&!expected.data?.work_profiles?.some(profile=>profile.id===changes.assignee_profile_id))throw fail('Este responsável não está disponível nesta consulta.','unavailable');
    if(changes.assignee_user_id!==undefined&&changes.assignee_user_id!==null&&!expected.data?.work_members?.some(member=>member.id===changes.assignee_user_id))throw fail('Esta pessoa não está disponível nesta organização.','unavailable');
    if(changes.project_id!==undefined&&changes.project_id!==null&&!expected.data?.projects?.some(project=>project.id===changes.project_id))throw fail('Este projeto não está disponível nesta consulta.','unavailable');
    if(Object.hasOwn(changes,'property_values')){
     for(const [id,value] of Object.entries(changes.property_values)){
      const def=definitions.find(item=>item.id===id);
      if(!def||value!==null&&!(def.type==='text'&&typeof value==='string'||def.type==='number'&&typeof value==='number'||def.type==='checkbox'&&typeof value==='boolean'||def.type==='date'&&typeof value==='string'&&!Number.isNaN(Date.parse(value))||def.type==='select'&&def.options?.includes(value)||def.type==='multi_select'&&Array.isArray(value)&&value.every(option=>def.options?.includes(option))))throw fail('Confira o tipo e as opções da propriedade antes de aplicar.','invalid_proposal');
     }
     // Proposals contain only edited property keys; preserve every other saved value.
     changes.property_values={...(row.property_values||{}),...changes.property_values};
    }
    const saved=await view.updateItem(v.id,changes,{revision:row.revision,key:idempotency_key,source:'assistant'});
    const latest=getContext();
    if(!canWrite()||getWork()!==view||latest?.key!==expected.key||JSON.stringify(latest.data?.scope)!==JSON.stringify(expected.data?.scope))throw fail('A tela mudou. Confira a tarefa para confirmar o resultado.');
    const matches=(field,value,actual)=>field==='due_at'?value===null?actual===null:/^\d{4}-\d{2}-\d{2}$/.test(value)?new Intl.DateTimeFormat('en-CA',{timeZone:'America/Sao_Paulo'}).format(new Date(actual))===value:Date.parse(actual)===Date.parse(value):typeof value==='string'?actual===value.trim():JSON.stringify(actual)===JSON.stringify(value);
    if(!saved||saved.id!==v.id||!Number.isInteger(saved.revision)||saved.revision<=row.revision||Object.entries(changes).some(([field,value])=>field==='property_values'?Object.entries(value).some(([id,setting])=>!matches(definitions.find(def=>def.id===id)?.type==='date'?'due_at':'property',setting,saved.property_values?.[id])):!matches(field,field==='assignee_user_id'&&value===null&&!changes.assignee_profile_id?row.creator_id||null:value,saved[field])))throw fail('A alteração foi enviada, mas a tarefa retornada não confirmou o resultado. Atualize antes de tentar novamente.','confirmation_pending');
    return{message:'Alteração salva na tarefa.'};
   }
   if(['profile_create','profile_update','integrations_update'].includes(proposal.kind)){
    const editor=getEditor();
    if(editor&&expected.data?.editor){
     try{await editor.applyAssistantProposal(proposal,expected.data.editor);}
     catch(error){if(error?.code==='no_changes')return{message:'Esta configuração já está salva no agente.'};const latest=getContext();if(error?.status!==409&&!['stale_context','context_changed','read_only','wrong_profile'].includes(error?.code)&&getEditor()===editor&&latest?.key===expected.key)error.retryContext=latest;throw error;}
     return {message:proposal.kind==='profile_create'?'Agente criado. Você pode continuar a configuração pelo painel.':'Configuração salva no agente.'};
    }
    const row=expected.data?.profile;
    if(proposal.kind!=='profile_update'||!row||row.capabilities?.edit!==true)throw fail('Abra a personalização deste agente antes de aplicar.');
    if(Object.keys(v).some(field=>!profileAllowsField(row,field))||!panelAppearanceAllowed(v.appearance,row))throw fail('A sugestão inclui campos indisponíveis para edição neste perfil.','read_only');
    const changes={...v,...(v.appearance?{appearance:{...row.appearance,...v.appearance}}:{})};
    const result=await api(url('profiles/'+encodeURIComponent(row.id),expected),{method:'PATCH',body:{...changes,revision:row.revision,idempotency_key}});check();
    const saved=result.profiles?.find(item=>item.id===row.id);
    if(!saved||Object.entries(changes).some(([key,value])=>key==='appearance'?Object.entries(value).some(([field,setting])=>saved.appearance?.[field]!==setting):saved[key]!==value))throw fail('A alteração foi enviada, mas o perfil retornado não confirmou o resultado. Atualize antes de tentar novamente.','confirmation_pending');
    onSnapshot('profiles',result);return {message:'Configuração salva no agente.'};
   }
   if(proposal.kind==='routine_update'){
    const row=expected.data.routines?.find(row=>row.id===v.id),changes=v.changes;
    if(!row||!row.revision)throw fail('Esta rotina não está na consulta atual.','unavailable');
    const toggle=Object.hasOwn(changes,'enabled'),edit=Object.hasOwn(changes,'name')||Object.hasOwn(changes,'schedule');
    if(toggle&&edit)throw fail('Ative ou pause a rotina separadamente da alteração de nome e horário.','invalid_proposal');
    if(toggle&&row.capabilities?.toggle!==true||edit&&row.capabilities?.edit!==true)throw fail('A rotina não permite esta alteração.','read_only');
    const result=await api(url('routines/'+encodeURIComponent(row.id),expected),{method:'PATCH',body:{...changes,revision:row.revision,idempotency_key}});
    check();
    const snapshot=Array.isArray(result?.routines)&&fromTarget(result,expected)?result:await api(url('routines',expected));check();requireTarget(snapshot,expected);
    const saved=snapshot.routines?.find(item=>item.id===row.id);
    if(!saved||Object.hasOwn(changes,'enabled')&&saved.enabled!==changes.enabled||changes.name&&saved.name!==changes.name||changes.schedule&&(saved.schedule?.expression!==changes.schedule.expression||saved.schedule?.timezone!==changes.schedule.timezone))throw fail('A alteração foi enviada, mas a leitura não confirmou o resultado. Atualize antes de tentar novamente.','confirmation_pending');
    onSnapshot('routines',snapshot);return {message:'Alteração da rotina salva e confirmada no Hermes.'};
   }
   if(proposal.kind==='memory_update'){
    const row=expected.data.entries?.find(row=>row.id===v.id);
    if(!row||row.editable!==true||expected.data.memory_editable!==true)throw fail('Esta informação não pode ser alterada nesta consulta.','read_only');
    const result=await api(url('memory/'+encodeURIComponent(row.id),expected),{method:'PATCH',body:{text:v.text,revision:row.revision,idempotency_key}});check();
    const snapshot=Array.isArray(result?.entries)&&fromTarget(result,expected)?result:await api(url('memory',expected));check();requireTarget(snapshot,expected);
    if(!snapshot.entries?.some(item=>item.section===row.section&&item.text===v.text)||snapshot.entries.some(item=>item.id===row.id&&item.text!==v.text))throw fail('A alteração foi enviada, mas a leitura não confirmou a informação. Atualize antes de tentar novamente.','confirmation_pending');
    onSnapshot('memory',snapshot);return {message:'Memória salva e confirmada. A alteração vale para novas sessões.'};
   }
   throw fail('Esta configuração não está disponível.','unavailable');
  }finally{busy=false;onBusy(false);}
 };
}
