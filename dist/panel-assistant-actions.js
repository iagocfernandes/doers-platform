import {validatePanelProposal} from './panel-assistant.js';

export const panelContextSignature = context => JSON.stringify({key:context?.key,revision:context?.revision,data:context?.data,actions:context?.actions});
const fail=(message,code='context_changed')=>Object.assign(new Error(message),{code});

/** Model output is a proposal. Scope, revision and authorization come from the current panel. */
export function createPanelActionRunner({getContext,canWrite,api,url,getEditor,onSnapshot=()=>{},onNavigate=()=>{},onBusy=()=>{}}){
 const keys=new Map();let busy=false;
 return async function apply(input,expected){
  const proposal=validatePanelProposal(input),current=getContext();
  if(!proposal)throw fail('A sugestão não contém uma configuração válida.','invalid_proposal');
  if(busy)throw fail('Aguarde a alteração em andamento.','busy');
  if(!canWrite())throw fail('Seu acesso não permite alterar esta configuração.','read_only');
  if(!expected||!current||panelContextSignature(expected)!==panelContextSignature(current))throw fail('A tela ou a configuração mudou. Peça ao Steve uma sugestão atualizada.');
  if(!current.actions.includes(proposal.kind))throw fail('Esta alteração não está disponível nesta tela.','unavailable');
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
   if(['profile_create','profile_update','integrations_update'].includes(proposal.kind)){
    const editor=getEditor();
    if(editor&&expected.data?.editor){
     try{await editor.applyAssistantProposal(proposal,expected.data.editor);}
     catch(error){if(error?.code==='no_changes')return{message:'Esta configuração já está salva no agente.'};const latest=getContext();if(error?.status!==409&&!['stale_context','context_changed','read_only','wrong_profile'].includes(error?.code)&&getEditor()===editor&&latest?.key===expected.key)error.retryContext=latest;throw error;}
     return {message:proposal.kind==='profile_create'?'Agente criado. Você pode continuar a configuração pelo painel.':'Configuração salva no agente.'};
    }
    const row=expected.data?.profile;
    if(proposal.kind!=='profile_update'||!row||row.capabilities?.edit!==true)throw fail('Abra a personalização deste agente antes de aplicar.');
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
    const snapshot=Array.isArray(result?.routines)?result:await api(url('routines',expected));check();
    const saved=snapshot.routines?.find(item=>item.id===row.id);
    if(!saved||Object.hasOwn(changes,'enabled')&&saved.enabled!==changes.enabled||changes.name&&saved.name!==changes.name||changes.schedule&&(saved.schedule?.expression!==changes.schedule.expression||saved.schedule?.timezone!==changes.schedule.timezone))throw fail('A alteração foi enviada, mas a leitura não confirmou o resultado. Atualize antes de tentar novamente.','confirmation_pending');
    onSnapshot('routines',snapshot);return {message:'Alteração da rotina salva e confirmada no Hermes.'};
   }
   if(proposal.kind==='memory_update'){
    const row=expected.data.entries?.find(row=>row.id===v.id);
    if(!row||row.editable!==true||expected.data.memory_editable!==true)throw fail('Esta informação não pode ser alterada nesta consulta.','read_only');
    const result=await api(url('memory/'+encodeURIComponent(row.id),expected),{method:'PATCH',body:{text:v.text,revision:row.revision,idempotency_key}});check();
    const snapshot=Array.isArray(result?.entries)?result:await api(url('memory',expected));check();
    if(!snapshot.entries?.some(item=>item.section===row.section&&item.text===v.text)||snapshot.entries.some(item=>item.id===row.id&&item.text!==v.text))throw fail('A alteração foi enviada, mas a leitura não confirmou a informação. Atualize antes de tentar novamente.','confirmation_pending');
    onSnapshot('memory',snapshot);return {message:'Memória salva e confirmada. A alteração vale para novas sessões.'};
   }
   throw fail('Esta configuração não está disponível.','unavailable');
  }finally{busy=false;onBusy(false);}
 };
}
