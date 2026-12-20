import {createChatWorkActions} from './chat-work-actions.js';
import {escapeHTML as esc, icon} from './ui.js';
import {renderAgentPortrait, hydrateAgentPortraits} from './agent-portrait.js';
import {USER_CONTEXT_MARKER, messageContentMarkup, modelEvidenceMarkup} from './message-content.js';
import {APPEARANCE_COLORS, APPEARANCE_OPTIONS, LEGACY_APPEARANCE_OPTIONS, STYLE_APPEARANCE_COLORS, STYLE_APPEARANCE_OPTIONS} from './agent-appearance.js';
import {profileAllowsField} from './agent-context.js';

const list = value => Array.isArray(value) ? value : [];
const object = value => value && typeof value === 'object' && !Array.isArray(value);
const str = (value, max = 300) => typeof value === 'string' ? value.slice(0, max) : '';
const keys = (value, allowed) => object(value) && Object.keys(value).every(key => allowed.includes(key));
const copy = value => JSON.parse(JSON.stringify(value));
const uuid = () => globalThis.crypto.randomUUID();
const conversationUUID = value => typeof value === 'string' && /^[\da-f]{8}-[\da-f]{4}-[\da-f]{4}-[\da-f]{4}-[\da-f]{12}$/i.test(value) ? value : '';
const working = new Set(['pending', 'queued', 'running', 'working', 'in_progress', 'starting', 'submitted', 'waiting_approval', 'waiting_for_approval', 'awaiting_approval', 'stopping']);
const busy = conversation => working.has(conversation?.status) || list(conversation?.runs).some(run => working.has(run.status) || run.approval);
const pages = ['overview', 'routines', 'processes', 'memory', 'intelligence', 'team', 'integrations', 'connections', 'office', 'work'];
const labels = {name:'Nome', role:'Função', department:'Departamento', soul:'Instruções do agente', skin:'Pele', hair:'Cabelo', shirt:'Camisa', pants:'Calça', hairstyle:'Penteado', accessory:'Acessório', outfit:'Roupa', headwear:'Chapéu', beard:'Barba', gender:'Gênero do avatar', makeup:'Maquiagem', jewelry:'Joias', sleeves:'Mangas', arm_accessory:'Braços', bottom:'Parte de baixo', footwear:'Calçado', shoe_color:'Cor do calçado', overview:'Visão geral', routines:'Rotinas', processes:'Processos', memory:'Memória', intelligence:'Provedor de IA', team:'Personalização', integrations:'Integrações', connections:'Conexões', office:'Escritório', work:'Espaço de trabalho'};
const choices = {short:'Curto', long:'Longo', bald:'Sem cabelo', curly:'Cacheado', bob:'Chanel', ponytail:'Rabo de cavalo', mohawk:'Moicano', none:'Nenhum', glasses:'Óculos', sunglasses:'Óculos escuros', headphones:'Fones', casual:'Casual', suit:'Terno', hoodie:'Moletom', polo:'Polo', jacket:'Jaqueta', vest:'Colete', overalls:'Macacão', cap:'Boné', beanie:'Gorro', stubble:'Por fazer', full:'Cheia',
  classic:'Masculino', feminine:'Feminino', masculine:'Masculino', neutral:'Masculino',
  dress:'Vestido', blazer:'Blazer', cardigan:'Cardigã', skirt:'Saia', scrubs:'Uniforme',
  bun:'Coque', braids:'Tranças', waves:'Ondulado', blush:'Blush', lipstick:'Batom',
  eyeliner:'Delineado', studs:'Brincos pequenos', hoops:'Argolas', necklace:'Colar',
  streetwear:'Urbano', sport:'Esportivo', denim:'Jaqueta jeans', linen:'Camisa de linho',
  turtleneck:'Gola alta', blouse:'Blusa', knit:'Tricô', original:'Original', rolled:'Dobradas',
  sleeveless:'Sem mangas', watch:'Relógio', bracelet:'Pulseira', tattoo:'Tatuagem',
  jeans:'Jeans', chinos:'Calça chino', shorts:'Shorts', cargo:'Calça cargo', leggings:'Legging',
  sneakers:'Tênis', high_tops:'Tênis de cano alto', loafers:'Mocassim', boots:'Botas'};
export function panelAppearanceAllowed(value, profile) {
  if (!value || profile?.capabilities?.avatar_wardrobe === true) return true;
  const options = profile?.capabilities?.avatar_styles === true ? STYLE_APPEARANCE_OPTIONS : LEGACY_APPEARANCE_OPTIONS;
  return Object.entries(value).every(([key, setting]) =>
    STYLE_APPEARANCE_COLORS.includes(key) || options[key]?.includes(setting));
}
const limited = (value, max, empty = false) => typeof value === 'string' && value.length <= max && (empty || !!value.trim());

const workUUID = value => typeof value === 'string' && /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(value);
const workText = (value, max, required = false) => typeof value === 'string' && value.length <= max && (!required || !!value.trim()) && !/[\u0000-\u0008\u000b\u000c\u000e-\u001f]/.test(value);
const workDateValue = value => value === null || typeof value === 'string' && !value.startsWith('0000') && value.length <= 40 && (/^\d{4}-\d{2}-\d{2}$/.test(value) ? !Number.isNaN(Date.parse(value)) && new Date(value).toISOString().slice(0,10) === value : /^\d{4}-\d{2}-\d{2}T(?:[01]\d|2[0-3]):[0-5]\d(?::[0-5]\d(?:\.\d+)?)?(?:Z|[+-](?:[01]\d|2[0-3]):[0-5]\d)$/.test(value) && !Number.isNaN(Date.parse(value)) && new Date(value.slice(0,10)).toISOString().slice(0,10) === value.slice(0,10));
const workStatuses = {todo:'A fazer',in_progress:'Em andamento',waiting:'Para revisar',completed:'Concluído',cancelled:'Cancelado'};
const workPriorities = {low:'Baixa',normal:'Normal',high:'Alta',urgent:'Urgente'};
const asciiJSONLength = value => JSON.stringify(value).replace(/[\u0080-\uffff]/g,c=>'\\u'+c.charCodeAt(0).toString(16).padStart(4,'0')).length;
const integrationDraftKind = 'integration_configuration_prepare';
const integrationKinds = {api:'API',oauth2:'OAuth 2.0',mcp:'MCP'};
const integrationAuth = {api:['none','api_key','bearer','basic'],oauth2:['oauth2'],mcp:['none','api_key','bearer','oauth2']};
const integrationAuthLabels = {none:'Sem autenticação',api_key:'Chave de API',bearer:'Token de acesso',basic:'Usuário e senha',oauth2:'OAuth 2.0'};
const integrationSettings = {api:['base_url'],oauth2:['resource_url'],mcp:['url','transport']};
const integrationOAuth = ['authorization_url','token_url','client_id','scopes','redirect_uri'];
const integrationSettingLabels = {base_url:'URL base da API',resource_url:'URL base da API autorizada',url:'URL do servidor MCP',transport:'Transporte',header_name:'Nome do cabeçalho da chave',authorization_url:'URL de autorização',token_url:'URL de token',client_id:'Client ID',scopes:'Permissões',redirect_uri:'URL de retorno'};
const reservedHeaders = new Set(['accept','host','connection','content-length','content-type','transfer-encoding','proxy-authorization','proxy-authenticate','cookie','set-cookie','origin','referer','forwarded','x-forwarded-for','x-forwarded-host','x-forwarded-proto','mcp-session-id','mcp-protocol-version','upgrade','te','trailer']);
const localHostLabels = new Set(['localhost','local','internal']);
const reservedSuffixes = new Set(['invalid','test','example','arpa','home','lan','onion']);
const secretValue = /(?:api[_ -]?key|access[_ -]?token|refresh[_ -]?token|client[_ -]?secret|secret|token|password|senha|authorization|bearer|private[_ -]?key)\s*[:=]\s*\S+|\b(?:sk-[\w-]{12,}|gh[pousr]_\w{16,}|xox[baprs]-[\w-]{12,}|eyJ[\w-]{16,}\.[\w-]+|github_pat_\w+|ntn_\w+|AIza[\w-]{20,}|AKIA[A-Z0-9]{16})\b|\b(?:bearer|basic)\s+[\w+/=.-]{6,}|-----BEGIN [A-Z ]*PRIVATE KEY-----/i;
const integrationChatGuidance = 'Preencha chaves, tokens e senhas somente no formulário de configuração.';
const privateIntegrationMessage = value => secretValue.test(value) ||
  /(?:chave(?: de api)?|token|senha|client[_ -]?secret)\s*(?:[:=]\s*|é\s+)\S+|https?:\/\/[^\s]*[?#@][^\s]+/i.test(value);
function integrationText(value,max,empty=false) {
  return typeof value === 'string' && [...value].length <= max && (empty || !!value.trim()) && !/[\x00-\x1f\x7f\ud800-\udfff]/u.test(value) && !secretValue.test(value);
}

function integrationURL(value) {
  if (/[\s\\%?#]/u.test(value)) return false;
  const match = /^https:\/\/([a-z\d.-]+)(?::(\d+))?(?=\/|$)/i.exec(value);
  if (!match || match[2] && !(Number(match[2]) >= 1 && Number(match[2]) <= 65535)) return false;
  const host = match[1].toLowerCase().replace(/\.$/,''), labels = host.split('.');
  return host.length <= 253 && labels.length > 1 && /^[a-z]{2,63}$/.test(labels.at(-1)) && !reservedSuffixes.has(labels.at(-1)) &&
    labels.every(label => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(label) && !localHostLabels.has(label));
}

function validateIntegrationDraft(value) {
  if (!keys(value,['kind','name','auth_type','settings']) || Object.keys(value).length !== 4) return null;
  const {kind,name,auth_type,settings} = value;
  if (typeof kind !== 'string' || !Object.hasOwn(integrationAuth,kind) || !integrationAuth[kind].includes(auth_type) || !integrationText(name,120)) return null;
  const allowed = [...integrationSettings[kind], ...(auth_type === 'api_key' ? ['header_name'] : []), ...(auth_type === 'oauth2' ? integrationOAuth : [])];
  if (!keys(settings,allowed)) return null;
  const checked = {};
  for (const [field,setting] of Object.entries(settings)) {
    if (!integrationText(setting,field === 'scopes' ? 1000 : field === 'client_id' ? 256 : 2048,field === 'scopes')) return null;
    if ((field.endsWith('_url') || field === 'url' || field === 'redirect_uri') && !integrationURL(setting)) return null;
    if (field === 'transport' && !['streamable_http','sse'].includes(setting)) return null;
    if (field === 'header_name' && (!/^[A-Za-z][A-Za-z0-9-]{0,63}$/.test(setting) || reservedHeaders.has(setting.toLowerCase()))) return null;
    checked[field] = setting.trim();
  }
  return {kind,name:name.trim(),auth_type,settings:checked};
}

function workPropertyValues(value) {
  if (!object(value) || Object.keys(value).length > 50 || asciiJSONLength(value) > 12000) return false;
  return Object.entries(value).every(([id,v]) => workUUID(id) && (v === null || typeof v === 'boolean' || typeof v === 'number' && Number.isFinite(v) && Math.abs(v) <= 1e15 || workText(v,2000) || Array.isArray(v) && v.length <= 50 && new Set(v).size === v.length && v.every(item => workText(item,160,true))));
}

/** Defense in depth: only the server's small, structured proposal vocabulary reaches Apply. */
export function validatePanelProposal(proposal) {
  if (!keys(proposal, ['kind', 'values']) || !object(proposal.values)) return null;
  const {kind, values:v} = proposal;
  if (kind === 'profile_create' || kind === 'profile_update') {
    if (!keys(v, ['name','role','department','soul', ...(kind === 'profile_update' ? ['appearance'] : [])]) || !Object.keys(v).length) return null;
    if (kind === 'profile_create' && !['name','role','department','soul'].every(key => Object.hasOwn(v,key))) return null;
    for (const [key,max] of Object.entries({name:120,role:180,department:120,soul:12000})) if (Object.hasOwn(v,key) && !limited(v[key],max,['department','soul'].includes(key))) return null;
    if (Object.hasOwn(v,'appearance')) {
      if (!keys(v.appearance,[...APPEARANCE_COLORS,...Object.keys(APPEARANCE_OPTIONS)]) || !Object.keys(v.appearance).length) return null;
      for (const [key,value] of Object.entries(v.appearance)) if (APPEARANCE_OPTIONS[key] ? !APPEARANCE_OPTIONS[key].includes(value) : typeof value !== 'string' || !/^#[\da-f]{6}$/i.test(value)) return null;
    }
  } else if (kind === 'routine_update') {
    if (!keys(v,['id','changes']) || !limited(v.id,256) || !keys(v.changes,['name','enabled','schedule']) || !Object.keys(v.changes).length) return null;
    if (Object.hasOwn(v.changes,'name') && !limited(v.changes.name,160)) return null;
    if (Object.hasOwn(v.changes,'enabled') && (typeof v.changes.enabled !== 'boolean' || Object.keys(v.changes).length !== 1)) return null;
    if (Object.hasOwn(v.changes,'schedule') && (!keys(v.changes.schedule,['expression','timezone']) || !limited(v.changes.schedule.expression,100) || !limited(v.changes.schedule.timezone,100))) return null;
  } else if (kind === 'memory_update') {
    if (!keys(v,['id','text']) || !limited(v.id,256) || !limited(v.text,12000)) return null;
  } else if (kind === 'integrations_update') {
    if (!keys(v,['integrations']) || !Array.isArray(v.integrations) || v.integrations.length > 24 || v.integrations.some(item => !keys(item,['source_profile_id','server_name']) || !limited(item.source_profile_id,120) || !limited(item.server_name,160))) return null;
  } else if (kind === integrationDraftKind) {
    const values = validateIntegrationDraft(v);
    return values ? {kind,values} : null;
  } else if (kind === 'work_open' || kind === 'work_update') {
    if (!keys(v,kind === 'work_open' ? ['id'] : ['id','changes']) || !workUUID(v.id)) return null;
    if (kind === 'work_update') {
      const c = v.changes;
      if (!keys(c,['title','status','priority','assignee_profile_id','assignee_user_id','project_id','due_at','expected_delivery','outcome','property_values']) || !Object.keys(c).length) return null;
      for (const [key,max] of Object.entries({title:160,expected_delivery:8000,outcome:8000})) if (Object.hasOwn(c,key) && !workText(c[key],max,key === 'title')) return null;
      if (Object.hasOwn(c,'status') && (typeof c.status !== 'string' || !Object.hasOwn(workStatuses,c.status)) || Object.hasOwn(c,'priority') && (typeof c.priority !== 'string' || !Object.hasOwn(workPriorities,c.priority))) return null;
      if (Object.hasOwn(c,'assignee_profile_id') && c.assignee_profile_id !== null && (typeof c.assignee_profile_id !== 'string' || !/^[a-z0-9][a-z0-9-]{0,79}$/.test(c.assignee_profile_id))) return null;
      if (Object.hasOwn(c,'assignee_user_id') && c.assignee_user_id !== null && !workUUID(c.assignee_user_id) || c.assignee_user_id != null && c.assignee_profile_id != null) return null;
      if (Object.hasOwn(c,'project_id') && c.project_id !== null && !workUUID(c.project_id) || Object.hasOwn(c,'due_at') && !workDateValue(c.due_at) || Object.hasOwn(c,'property_values') && !workPropertyValues(c.property_values)) return null;
    } else if (Object.keys(v).length !== 1) return null;
  } else if (kind === 'navigate') {
    if (!keys(v,['page']) || !pages.includes(v.page)) return null;
  } else return null;
  return copy(proposal);
}

function localWorkTime(value) {
  if (value === null) return '';
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?(?:Z|[+-]\d{2}:\d{2})$/.test(value)) return null;
  const date = new Date(value); if (Number.isNaN(date.valueOf())) return null;
  const parts = Object.fromEntries(new Intl.DateTimeFormat('en-CA',{timeZone:'America/Sao_Paulo',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).formatToParts(date).map(p => [p.type,p.value]));
  return `${parts.year}-${parts.month}-${parts.day}T${parts.hour}:${parts.minute}`;
}
function validateWorkProposal(value, id) {
  if (!keys(value,['values','conversation_id','result_id']) || value.conversation_id !== id || !limited(value.result_id,256) || !keys(value.values,['title','description','expected_delivery','assignee_profile_id','due_at','execute_at','timezone'])) return null;
  const v = value.values;
  if (!limited(v.title,160) || !limited(v.description,4000,true) || !limited(v.expected_delivery,2000,true) || !limited(v.assignee_profile_id,120) || v.timezone !== 'America/Sao_Paulo' || localWorkTime(v.due_at) === null || localWorkTime(v.execute_at) === null) return null;
  return copy(value);
}
function workDate(value) {const local=localWorkTime(value);return local ? `${local.slice(8,10)}/${local.slice(5,7)}/${local.slice(0,4)} às ${local.slice(11)} (São Paulo)` : 'Não definido';}

function welcomeMarkup(context) {
  const office=context.data?.office;
  let title='Como posso ajudar?',text='Posso explicar esta página e ajudar a preparar alterações para você revisar.';
  if(office?.kind==='meeting') {
    title=office.mode==='new'?'Vamos preparar a reunião?':'Vamos acompanhar a reunião?';
    text=office.mode==='new'?'Escolha de 2 a 4 agentes e descreva o que precisa decidir ou receber. Cada participante contribui e Steve organiza o resultado para sua revisão. Posso ajudar com a equipe e a pauta.':office.approval_pending?'Uma execução está aguardando sua decisão. Posso explicar essa etapa e como continuar pelo painel.':office.meeting_state==='needs_attention'?'A reunião precisa de atenção. As contribuições estão preservadas; posso ajudar a entender a etapa e preparar a continuação.':office.meeting_state==='closed'?'O histórico e o resultado da reunião estão salvos. Posso explicar as opções e ajudar a preparar uma próxima rodada.':office.result?.present?'O resultado está disponível. Posso explicar como ler o documento, marcar a revisão ou continuar a discussão com a mesma equipe.':'Os participantes contribuem e, depois, Steve consolida as respostas. Posso explicar a etapa atual e o que acontece a seguir.';
  }
  return `<div class="pa-welcome"><span>COM VOCÊ EM CADA PASSO</span><h2>${esc(title)}</h2><p>${esc(text)}</p><small>A conversa começa quando você envia uma mensagem.</small></div>`;
}

// Read only the explicit context supplied by the authenticated shell; never inspect the page DOM.
function contextCopy(value = {}) {
  let data = {};
  try { if (object(value.data)) data = copy(value.data); } catch { /* Invalid caller data is omitted. */ }
  return {key:str(value.key), title:str(value.title,180) || 'Página atual', screen:str(value.screen,80), profile_id:str(value.profile_id,120), profile_name:str(value.profile_name,120), ...(typeof value.revision === 'string' || typeof value.revision === 'number' && Number.isFinite(value.revision) ? {revision:typeof value.revision === 'string' ? value.revision.slice(0,300) : value.revision} : {}), data, actions:list(value.actions).filter(item => typeof item === 'string').slice(0,12).map(item => item.slice(0,80)), suggestions:list(value.suggestions).filter(item => typeof item === 'string').slice(0,3).map(item => item.slice(0,220))};
}

function contextEnvelope(context) {
  const snapshot = copy(context);
  delete snapshot.suggestions;
  let excerpt = JSON.stringify(snapshot);
  const envelope = {title:context.title, label:`Página atual${context.profile_name ? ' · '+context.profile_name : ''}`, reference:{kind:'panel_assistant',id:context.key,...(context.revision !== undefined ? {revision:context.revision} : {})}, excerpt};
  if (snapshot.screen === 'work') {
    const data=snapshot.data, form=object(data.work_form)?data.work_form:null, selected=form?.kind==='task'&&object(form.task)?form.task:null;
    const compactTask=task=>({id:task.id,revision:task.revision,title:str(task.title,160),status:task.status,priority:task.priority,assignee_profile_id:task.assignee_profile_id,assignee_user_id:task.assignee_user_id,creator_id:task.creator_id,project_id:task.project_id,due_at:task.due_at,execution_state:task.execution_state,dirty:task.dirty,capabilities:task.capabilities});
    const selectedTask=selected?{...compactTask(selected),expected_delivery:str(selected.expected_delivery,500),outcome:str(selected.outcome,500),property_values:copy(selected.property_values||{}),document_summary:str(selected.document_summary,500)}:null;
    const compact={scope:data.scope,context_truncated:true,work_total:data.work_total??list(data.work).length,work_partial:true,work:list(data.work).slice(0,8).map(compactTask),
      projects:list(data.projects).slice(0,8),projects_partial:list(data.projects).length>8,
      work_members:list(data.work_members).slice(0,8),work_members_partial:list(data.work_members).length>8,
      work_profiles:list(data.work_profiles).slice(0,10),work_profiles_partial:list(data.work_profiles).length>10,
      property_definitions:list(data.property_definitions).slice(0,8).map(def=>({id:def.id,name:str(def.name,160),type:def.type,options:list(def.options).slice(0,8),options_partial:list(def.options).length>8})),property_definitions_partial:list(data.property_definitions).length>8,
      ...(form?{work_form:{kind:form.kind,mode:form.mode,dirty:form.dirty,capabilities:form.capabilities,...(selectedTask?{task:selectedTask}:{})}}:{})};
    snapshot.data=compact;
    const refresh=()=>{envelope.excerpt=JSON.stringify(snapshot);};refresh();
    for(const name of ['work','projects','work_profiles','work_members','property_definitions'])while(JSON.stringify(envelope).length>4900&&compact[name].length){compact[name].pop();compact[name+'_partial']=true;refresh();}
    if(selectedTask&&JSON.stringify(envelope).length>4900){delete selectedTask.document_summary;delete selectedTask.outcome;delete selectedTask.expected_delivery;refresh();}
    while(selectedTask&&JSON.stringify(envelope).length>4900&&Object.keys(selectedTask.property_values).length){delete selectedTask.property_values[Object.keys(selectedTask.property_values).at(-1)];selectedTask.property_values_partial=true;refresh();}
    // IDs, original revision, dirty state and typed values are never shortened into another value.
    if(JSON.stringify(envelope).length<=4900)return envelope;
  }
  if (object(snapshot.data.office) && JSON.stringify(envelope).length > 4900) {
    const office=snapshot.data.office, result=object(office.result) ? office.result : null;
    const people=values => list(values).slice(0,10).map(person=>({id:str(person?.id,64),name:str(person?.name,40),role:str(person?.role,60)}));
    // Keep stage/review facts when a long agenda or roster exceeds the message budget.
    const compact={kind:office.kind,mode:office.mode,conversation_id:office.conversation_id,meeting_state:office.meeting_state,status:office.status,approval_pending:office.approval_pending,sending:office.sending,loading:office.loading,context_truncated:true,
      result:result ? {id:result.id,present:result.present,reviewed:result.reviewed,unread:result.unread,document_open:result.document_open,focused:result.focused,...(result.excerpt?{excerpt:str(result.excerpt,300)}:{})} : null,
      capabilities:office.capabilities,participant_count:office.participant_count,unavailable_participant_count:office.unavailable_participant_count,participants:people(office.participants).slice(0,4),title:str(office.title,120),title_draft:str(office.title_draft,120),draft:str(office.draft,600),available_profiles:people(office.available_profiles),available_profile_count:list(office.available_profiles).length,runs:list(office.runs).slice(0,5)};
    const help=object(snapshot.data.meeting_help)?Object.fromEntries(Object.entries(snapshot.data.meeting_help).slice(0,7).map(([key,value])=>[key,str(value,240)])):undefined;
    snapshot.data={scope:snapshot.data.scope,...(help?{meeting_help:help}:{}),office:compact};
    const refresh=()=>{envelope.excerpt=JSON.stringify(snapshot);};refresh();
    while(JSON.stringify(envelope).length>4900&&compact.available_profiles.length){compact.available_profiles.pop();compact.available_profiles_partial=true;refresh();}
    if(JSON.stringify(envelope).length>4900){delete compact.result?.excerpt;compact.draft=compact.draft.slice(0,200);refresh();}
  }

  // Preserve complete JSON; reduce only the root-provided page fields until the whole envelope fits.
  let budget = 3500;
  function trim(value, depth = 0) {
    if (depth > 5 || budget <= 0) return null;
    if (typeof value === 'string') {const result = value.slice(0,Math.max(0,Math.min(900,budget))); budget -= JSON.stringify(result).length; return result;}
    if (value === null || typeof value === 'number' || typeof value === 'boolean') return value;
    if (Array.isArray(value)) return value.slice(0,20).map(item => trim(item,depth+1));
    if (object(value)) return Object.fromEntries(Object.entries(value).slice(0,30).map(([key,item]) => [key.slice(0,100),trim(item,depth+1)]));
    return null;
  }
  while (JSON.stringify(envelope).length > 4900) {
    snapshot.data = trim(snapshot.data); envelope.excerpt = JSON.stringify(snapshot);
    if (budget <= 0) {snapshot.data = {}; envelope.excerpt = JSON.stringify(snapshot); break;}
    budget = Math.floor(budget / 2);
  }
  if (JSON.stringify(envelope).length > 4900) {delete snapshot.revision; envelope.reference = {kind:'panel_assistant',id:context.key}; envelope.excerpt = JSON.stringify({...snapshot,data:{}});}
  return envelope;
}

function proposalMarkup(proposal, context) {
  const v = proposal.values, row = (label,value) => `<div><dt>${esc(label)}</dt><dd>${esc(value)}</dd></div>`;
  if (proposal.kind.startsWith('profile_')) return Object.entries(v).map(([key,value]) => key === 'soul' ? `<details><summary>Ver instruções do agente</summary><p>${esc(value || 'Sem instruções adicionais')}</p></details>` : key === 'appearance' ? `<dl>${Object.entries(value).map(([field,setting]) => row(labels[field],choices[setting] || setting)).join('')}</dl>` : `<dl>${row(labels[key],value || 'Não informado')}</dl>`).join('');
  if (proposal.kind === 'routine_update') {const routine = list(context?.data?.routines).find(item => item.id === v.id); return `<dl>${row('Rotina',routine?.name || v.id)}${Object.entries(v.changes).map(([key,value]) => key === 'schedule' ? row('Agendamento',`${value.expression} · ${value.timezone}`) : row(key === 'enabled' ? 'Estado' : 'Nome',key === 'enabled' ? value ? 'Ativar rotina' : 'Pausar rotina' : value)).join('')}</dl>`;}
  if (proposal.kind === 'memory_update') {const entry = list(context?.data?.entries).find(item => item.id === v.id); return `<dl>${row('Informação',entry?.title || v.id)}</dl><p>${esc(v.text)}</p>`;}
  if (proposal.kind === 'work_open' || proposal.kind === 'work_update') {
    const tasks = [context?.data?.work_form?.task,...list(context?.data?.work)].filter(Boolean), task = tasks.find(item => item.id === v.id);
    const names = {title:'Título',status:'Situação',priority:'Prioridade',assignee_profile_id:'Agente responsável',assignee_user_id:'Pessoa responsável',project_id:'Projeto',due_at:'Prazo',expected_delivery:'Entrega esperada',outcome:'Entrega registrada'};
    const display = (key,value) => key === 'status' ? workStatuses[value] : key === 'priority' ? workPriorities[value] : key === 'assignee_profile_id' ? list(context?.data?.work_profiles).find(item=>item.id===value)?.name || (value || 'Criador da tarefa') : key === 'assignee_user_id' ? list(context?.data?.work_members).find(member=>member.id===value)?.name || (value || 'Criador da tarefa') : key === 'project_id' ? list(context?.data?.projects).find(item=>item.id===value)?.name || (value || 'Sem projeto') : key === 'due_at' ? value ? new Intl.DateTimeFormat('pt-BR',{timeZone:'America/Sao_Paulo',dateStyle:'short',...(value.includes('T')?{timeStyle:'short'}:{})}).format(new Date(value.includes('T')?value:value+'T12:00:00-03:00')) : 'Sem prazo' : value;
    let markup = `<dl>${row('Tarefa',task?.title || v.id)}</dl>`;
    if (proposal.kind === 'work_update') markup += Object.entries(v.changes).map(([key,value]) => key === 'property_values' ? `<dl>${Object.entries(value).map(([id,setting])=>row(list(context?.data?.property_definitions).find(item=>item.id===id)?.name || id,Array.isArray(setting)?setting.join(', '):setting === null?'Sem valor':typeof setting === 'boolean'?setting?'Sim':'Não':setting)).join('')}</dl>` : `<dl>${row(names[key],display(key,value))}</dl>`).join('');
    return markup;
  }
  if (proposal.kind === 'integrations_update') return v.integrations.length ? `<ul>${v.integrations.map(item => `<li><strong>${esc(item.server_name)}</strong><small>Perfil de origem: ${esc(item.source_profile_id)}</small></li>`).join('')}</ul>` : '<p>Remover as integrações selecionadas deste perfil.</p>';
  if (proposal.kind === integrationDraftKind) {
    const settings = Object.entries(v.settings).map(([key,value]) => row(integrationSettingLabels[key],key === 'transport' ? value === 'sse' ? 'SSE' : 'Streamable HTTP' : value || 'Nenhuma')).join('');
    return `<dl>${row('Nome',v.name)}${row('Tipo',integrationKinds[v.kind])}${row('Autenticação',integrationAuthLabels[v.auth_type])}${settings}</dl>`;
  }
  return `<dl>${row('Abrir página',labels[v.page])}</dl>`;
}

/** Dedicated global thread. request(create|get|message, payload, {signal}) is authenticated by the shell.
 * Mounting never requests. Fresh conversations and inference require an explicit send.
 * Context changes never send messages.
 * An optional initialConversationId resumes that exact UUID on open, with no trusted proposal context.
 * onConversation receives successful create IDs or null when a new session is started ('' when the saved conversation no longer exists).
 */
export function mountPanelAssistant(host, {request, steve = {}, readOnly = false, onApply = null, onCreateWork = null, prepareWorkPage = null, authorizationLink = () => null, supabaseMcp = () => null, initialConversationId = '', onConversation = () => {}} = {}) {
  const doc = host.ownerDocument, uid = uuid();
  let generation = 0, disposed = false, visible = false, context = contextCopy(), conversation = null, conversationId = conversationUUID(initialConversationId), snapshot = null;
  let draft = '', pending = null, sentContext = null, proposalContext = null, sending = false, reading = false, applying = false, problem = '', problemKind = '', notice = '', applied = '', pollTimer = null, readController = null;
  const controllers = new Set(), deadlines = new Set();
  let portraitMarkup = renderAgentPortrait(steve.appearance);
  const root = doc.createElement('section'); root.className = 'panel-assistant';
  root.innerHTML = `<button type="button" class="pa-launcher" data-pa="open" aria-controls="pa-drawer-${uid}" aria-expanded="false"><span class="pa-portrait">${portraitMarkup}</span><span>Steve</span></button><aside id="pa-drawer-${uid}" class="pa-drawer" role="dialog" aria-label="Assistente Steve" hidden><header class="pa-header"><div class="pa-person"><span class="pa-portrait">${portraitMarkup}</span><div><strong>Steve</strong><span>Seu assistente na Doers</span></div></div><div class="pa-header-actions"><button type="button" class="pa-new-session" data-pa="new">Nova sessão</button><button type="button" class="pa-icon-button" data-pa="close" aria-label="Fechar assistente Steve">${icon('close')}</button></div></header><div class="pa-context" aria-label="Contexto da conversa"></div><a class="btn btn-primary pa-authorization" data-pa-authorize target="_blank" rel="noopener noreferrer" aria-label="Continuar autorização em nova aba" hidden>Continuar autorização</a><div class="pa-scroll"><div class="pa-thread" role="log" aria-label="Conversa com Steve" aria-live="polite" aria-relevant="additions text" tabindex="0"></div><div class="pa-proposal"></div><div class="pa-work-actions"></div><div class="pa-suggestions" aria-label="Sugestões de mensagem"></div></div><div class="pa-feedback" role="status" aria-live="polite"></div><form class="pa-compose"><label for="pa-message-${uid}">Mensagem para Steve</label><textarea id="pa-message-${uid}" data-pa-message rows="2" maxlength="3000" placeholder="Peça ajuda com esta página…"></textarea><div class="pa-compose-actions"><small>Enter envia · Shift + Enter quebra a linha</small><button type="submit" aria-label="Enviar mensagem para Steve">${icon('arrow')}</button></div></form><p class="pa-footnote">Converse, acompanhe entregas e revise alterações.</p></aside>`;
  host.append(root); void hydrateAgentPortraits(root);
  const field = root.querySelector('textarea'), drawer = root.querySelector('.pa-drawer'), launcher = root.querySelector('.pa-launcher');
  const compose = root.querySelector('.pa-compose');
  const integrationControls = doc.createElement('div');
  integrationControls.className = 'pa-integration-controls';
  drawer.insertBefore(integrationControls,drawer.querySelector('.pa-scroll'));
  let currentSupabaseMcp = null;
  const authorize = root.querySelector('[data-pa-authorize]'), footnote = root.querySelector('.pa-footnote');
  footnote.id = `pa-footnote-${uid}`;
  let localLauncher = null, prefilledContext = null;
  const workCards = createChatWorkActions({document:doc,request:(action,payload)=>call(action,payload),onRefresh:()=>{if (visible) void read();}});
  workCards.attach(root.querySelector('.pa-work-actions'));
  const canWrite = () => !readOnly && snapshot?.read_only !== true && snapshot?.enabled !== false && snapshot?.capabilities?.chat !== false;
  const scope = value => JSON.stringify(value);
  const proposal = () => {
    const value = validatePanelProposal(conversation?.panel_proposal);
    if (!context.data.editor || !['profile_create','profile_update'].includes(value?.kind)) return value;
    const {department, ...fields} = value.values;
    return Object.keys(fields).length ? {kind: value.kind, values: fields} : null;
  };
  const workProposal = () => !sending && !pending && !problem && !busy(conversation) && !['failed','error','cancelled','canceled','interrupted','stopped'].includes(conversation?.status) ? validateWorkProposal(conversation?.work_proposal,conversationId) : null;
  const canReviewWork = value => !!value && typeof onCreateWork === 'function' && canWrite() && !reading && !applying && !stale();
  const identity = value => JSON.stringify({proposal:value,context:proposalContext});
  const sameScope = (a,b) => !!a?.key && a.key === b.key && a.profile_id === b.profile_id && a.screen === b.screen && JSON.stringify(a.data?.scope || {}) === JSON.stringify(b.data?.scope || {});
  const rememberConversation = id => {try {onConversation(id);} catch { /* Local storage failure must never turn an accepted send into a retry. */ }};
  const stale = () => !proposalContext || scope(proposalContext) !== scope(context);
  const profileFieldsAllowed = value => {
    if (value?.kind !== 'profile_update') return true;
    const profile = context.data.editor || context.data.profile;
    return Object.keys(value.values).every(field => profileAllowsField(profile, field)) &&
      panelAppearanceAllowed(value.values.appearance, profile);
  };
  const canApply = value => !!value && typeof onApply === 'function' && canWrite() && !sending && !reading && !applying && !busy(conversation) && !pending && !stale() && context.actions.includes(value.kind) && profileFieldsAllowed(value) && (value.kind === integrationDraftKind || applied !== identity(value));
  const pause = () => {clearTimeout(pollTimer); pollTimer = null; readController?.abort();};
  async function call(action,payload) {
    const controller = new AbortController(); controllers.add(controller);
    if (action === 'get') readController = controller;
    const timeout = setTimeout(() => controller.abort(),20000); deadlines.add(timeout);
    try {return await request(action,payload,{signal:controller.signal});}
    finally {clearTimeout(timeout); deadlines.delete(timeout); controllers.delete(controller); if (readController === controller) readController = null;}
  }
  function merge(result, creating = false) {
    if (!object(result)) throw new Error('invalid_snapshot');
    const returnedId = str(result.conversation_id,200), id = conversationId || returnedId;
    if (!id || (creating && !returnedId) || returnedId && conversationId && returnedId !== conversationId) throw new Error('wrong_conversation');
    const selected = [...list(result.conversations), ...(object(result.conversation) ? [result.conversation] : [])].find(item => item.id === id);
    if (!selected || selected.purpose !== 'panel_assistant' || selected.kind !== 'chat' || JSON.stringify(selected.profile_ids) !== '["default"]') throw new Error('wrong_conversation');
    conversationId = id; conversation = {...conversation,...selected,work_proposal:selected.work_proposal || null}; snapshot = {...snapshot,...result}; proposalContext = sentContext;
    if (creating) rememberConversation(conversationId);
  }
  function failure(error, write = false) {
    problemKind = write ? 'send' : 'read';
    if (error?.status === 403) snapshot = {...snapshot,read_only:true};
    problem = error?.status === 401 ? 'Sua sessão expirou. Entre novamente para continuar.' : error?.status === 403 ? 'Seu acesso permite apenas consultar.' : write ? 'Não foi possível confirmar o envio. Tente novamente: o pedido não será duplicado.' : 'Não foi possível atualizar a conversa. Tente novamente.';
  }
  function workFeedback() {
    const runs = list(conversation?.runs), states = [conversation?.status,...runs.map(run => run.status)];
    if (runs.some(run => run.approval) || states.some(value => ['waiting_approval','waiting_for_approval','awaiting_approval'].includes(value))) return 'Steve aguarda uma aprovação no Escritório.';
    if (states.includes('stopping')) return 'A interrupção de Steve está em andamento…';
    if (busy(conversation)) return 'Steve está preparando a resposta…';
    const uncertain = runs.find(run => run.error_code === 'native_session_unverified');
    if (uncertain) return uncertain.error_message;
    if (states.includes('failed')) return 'Steve não conseguiu concluir a resposta. Você pode enviar uma nova mensagem.';
    if (states.some(value => ['cancelled','interrupted','stopped'].includes(value))) return 'A resposta foi interrompida. Você pode continuar a conversa.';
    return notice;
  }
  function updateCompose() {
    const disabled = !canWrite() || sending || reading || applying || busy(conversation);
    field.disabled = disabled;
    compose.querySelector('[type="submit"]').disabled = disabled || !draft.trim() || draft.length > 3000;
    root.querySelectorAll('[data-pa-suggestion]').forEach(button => {button.disabled = disabled;});
  }
  const visibleLocalLauncher = () => localLauncher?.isConnected && !localLauncher.closest('[hidden]') ? localLauncher : null;
  function updateLaunchers() {
    launcher.setAttribute('aria-expanded',String(visible));
    launcher.hidden = visible || !!visibleLocalLauncher();
    localLauncher?.setAttribute('aria-expanded',String(visible));
  }
  function setLocalLauncher(button) {
    if (disposed || localLauncher === button) return;
    localLauncher?.removeAttribute('aria-controls');
    localLauncher?.removeAttribute('aria-expanded');
    localLauncher = button;
    localLauncher?.setAttribute('aria-controls',drawer.id);
    updateLaunchers();
  }
  function draw() {
    if (disposed) return;
    drawer.hidden = !visible; updateLaunchers();
    if (context.screen === 'integrations') {
      drawer.dataset.integrationChat = '';
      footnote.textContent = integrationChatGuidance;
      field.setAttribute('aria-describedby',footnote.id);
    } else {
      delete drawer.dataset.integrationChat;
      footnote.textContent = 'Converse, acompanhe entregas e revise alterações.';
      field.removeAttribute('aria-describedby');
    }
    root.querySelector('.pa-context').innerHTML = `<span>Página atual</span><strong>${esc(context.title)}</strong>${context.profile_name ? `<small>${esc(context.profile_name)}</small>` : ''}`;
    const link = visible && !readOnly ? authorizationLink(context) : null;
    if (link) authorize.href = link; else authorize.removeAttribute('href');
    authorize.hidden = !link;
    const integration = visible && !readOnly ? supabaseMcp(context) : null;
    if (integration !== currentSupabaseMcp) {
      const moveFocus = integrationControls.contains(doc.activeElement);
      currentSupabaseMcp?.detach();
      currentSupabaseMcp = integration;
      integration?.attach(integrationControls);
      if (visible && moveFocus) root.querySelector('[data-pa="close"]').focus();
    }
    const messages = list(conversation?.messages), thread = root.querySelector('.pa-thread');
    const markup = messages.filter(message => message.role === 'user' || message.role === 'assistant').map(message => `<article class="pa-message ${message.role === 'user' ? 'from-user' : 'from-steve'}"><strong>${message.role === 'user' ? 'Você' : 'Steve'}</strong>${message.role === 'user' ? messageContentMarkup(str(message.text,8000)) : `<p>${esc(str(message.text,18000))}</p>${modelEvidenceMarkup(message,'default')}`}</article>`).join('') + list(conversation?.runs).filter(run => run.output && !messages.some(message => message.role === 'assistant' && message.text === run.output)).map(run => `<article class="pa-message from-steve"><strong>Steve</strong><p>${esc(str(run.output,18000))}</p></article>`).join('');
    const content = markup || welcomeMarkup(context);
    if (thread.innerHTML !== content) {const scroll = root.querySelector('.pa-scroll'), bottom = scroll.scrollHeight-scroll.scrollTop-scroll.clientHeight < 80; thread.innerHTML = content; if (bottom) scroll.scrollTop = scroll.scrollHeight;}
    const value = proposal(), done = value && applied === identity(value), integrationDraft = value?.kind === integrationDraftKind;
    const hint = done ? integrationDraft ? 'Complete os dados no editor e salve para registrar a configuração.' : 'Alteração confirmada.' : stale() ? 'A página ou os dados mudaram. Envie uma mensagem neste contexto para preparar uma nova sugestão.' : value && !context.actions.includes(value.kind) ? 'Esta alteração não está disponível nesta página.' : !profileFieldsAllowed(value) ? 'A sugestão inclui campos indisponíveis para edição neste perfil.' : integrationDraft ? 'Abra o editor para revisar os dados. Informe as credenciais somente no formulário.' : 'Revise a sugestão antes de aplicar.';
    const actionLabel = integrationDraft ? applying ? 'Abrindo editor…' : 'Revisar configuração' : applying ? 'Confirmando…' : done ? 'Aplicado' : 'Aplicar sugestão';
    const card = value ? `<section class="pa-proposal-card" aria-label="Sugestão do Steve"><span>SUGESTÃO DO STEVE</span><h3>${esc({profile_create:'Criar agente',profile_update:'Atualizar agente',routine_update:'Atualizar rotina',memory_update:'Atualizar memória',integrations_update:'Atualizar integrações',integration_configuration_prepare:'Preparar integração',work_open:'Abrir tarefa',work_update:'Atualizar tarefa',navigate:'Ir para outra página'}[value.kind])}</h3>${proposalMarkup(value,proposalContext)}<button type="button" data-pa="apply" ${canApply(value) ? '' : 'disabled'}>${actionLabel}</button><small>${esc(hint)}</small></section>` : '';
    const work = workProposal(), v = work?.values, responsible = v?.assignee_profile_id === context.profile_id ? context.profile_name || v.assignee_profile_id : context.data?.office?.available_profiles?.find(p => p.id === v?.assignee_profile_id)?.name || v?.assignee_profile_id;
    const workCard = work ? `<section class="pa-proposal-card" aria-label="Proposta de tarefa"><span>PROPOSTA · REGISTRO PENDENTE</span><h3>${esc(v.title)}</h3><dl><div><dt>Responsável</dt><dd>${esc(responsible)}</dd></div><div><dt>Execução</dt><dd>${esc(workDate(v.execute_at))}</dd></div><div><dt>Prazo</dt><dd>${esc(workDate(v.due_at))}</dd></div>${v.expected_delivery ? `<div><dt>Entrega esperada</dt><dd>${esc(v.expected_delivery)}</dd></div>` : ''}</dl>${canWrite() && typeof onCreateWork === 'function' ? `<button type="button" data-pa="review-work" ${canReviewWork(work) ? '' : 'disabled'}>Revisar tarefa</button>` : ''}<small>${stale() ? 'A página ou os dados mudaram. Peça uma nova proposta neste contexto.' : 'Revise a tarefa antes de registrar.'}</small></section>` : '';
    const proposalHost = root.querySelector('.pa-proposal'); if (proposalHost.innerHTML !== card + workCard) proposalHost.innerHTML = card + workCard;
    workCards.update(conversation?.work_actions,{canWrite:canWrite(),availableProfiles:context.data?.office?.available_profiles || []});
    const feedback = problem || (applying ? 'Confirmando alteração…' : sending ? 'Enviando sua mensagem…' : readOnly || snapshot?.read_only ? 'Seu acesso permite apenas consultar.' : !canWrite() ? 'A conversa com Steve está indisponível.' : workFeedback());
    root.querySelector('.pa-feedback').innerHTML = `${esc(feedback)}${problem && problemKind !== 'credentials' && canWrite() && !sending && !reading && !applying ? '<button type="button" data-pa="retry">Tentar novamente</button>' : ''}`;
    const suggestions = root.querySelector('.pa-suggestions'); suggestions.hidden = !!conversationId || sending;
    const suggestionMarkup = context.suggestions.map((item,index) => `<button type="button" data-pa-suggestion="${index}">${esc(item)}</button>`).join(''); if (suggestions.innerHTML !== suggestionMarkup) suggestions.innerHTML = suggestionMarkup;
    if (field.value !== draft) field.value = draft; updateCompose();
  }
  function schedule() {
    clearTimeout(pollTimer); pollTimer = null;
    if (!disposed && visible && conversationId && busy(conversation) && !problem) pollTimer = setTimeout(() => {pollTimer = null; void read();},2000);
  }
  async function read() {
    if (disposed || !visible || !conversationId || sending || reading) return;
    const current = generation; reading = true;
    try {const result = await call('get',{conversation_id:conversationId}); if (!disposed && current === generation && visible) {merge(result); problem = '';}}
    catch (error) {
      if (!disposed && current === generation && error?.status === 404) {conversationId = ''; conversation = null; sentContext = null; proposalContext = null; pending = null; problem = ''; notice = 'Esta conversa não está mais disponível. Envie uma mensagem para começar outra.'; rememberConversation('');}
      else if (!disposed && current === generation && visible && error?.name !== 'AbortError') failure(error);
    }
    finally {if (!disposed && current === generation) {reading = false; draw(); schedule();}}
  }
  async function submit(event, retry = false) {
    if (event && event.target !== compose) return;
    event?.preventDefault();
    if (disposed || !visible || !canWrite() || sending || reading || applying || busy(conversation)) return;
    draft = field.value;if (!draft.trim() || draft.length > 3000) return;if(pending&&!retry&&pending.draft!==draft.trim()){problemKind='send';problem='O envio anterior não foi confirmado. Repita esse envio antes de enviar outra mensagem.';draw();return;}
    const integration = currentSupabaseMcp;
    let handled = !pending && integration?.handleRequest(draft);
    if (handled && typeof handled.then === 'function') {
      const current = generation;
      sending = true;
      draw();
      handled = await handled;
      if (disposed || current !== generation) return;
      sending = false;
      if (handled == null || !visible || integration !== currentSupabaseMcp) {draw();return;}
    }
    if (handled) {
      draft = field.value = '';
      problem = problemKind = '';
      draw();
      return;
    }
    if (!pending && (context.screen === 'integrations' || /\bsupabase\b/i.test(draft)) && privateIntegrationMessage(draft)) {
      problemKind = 'credentials'; problem = 'Remova possíveis credenciais ou dados privados do link antes de enviar.'; draw(); field.focus(); return;
    }
    const current=generation,needsAttempt=!pending;clearTimeout(pollTimer);pollTimer=null;sending=true;problem='';problemKind='';notice='';draw();
    try {
      if(needsAttempt){let captured=contextCopy(context),workPage=null;if(typeof prepareWorkPage==='function'){const prepared=await prepareWorkPage(captured);if(disposed||current!==generation)return;if(prepared){workPage=prepared.work_page||null;if(prepared.context)captured=contextCopy(prepared.context);}}
       const message=`${draft.trim()}${USER_CONTEXT_MARKER}${JSON.stringify(contextEnvelope(captured))}`;
       pending={draft:draft.trim(),context:captured,action:conversationId?'message':'create',payload:{message,idempotency_key:uuid(),...(workPage?{work_page:workPage}:{}),...(conversationId?{conversation_id:conversationId}:{kind:'chat',purpose:'panel_assistant',profile_ids:['default'],title:'Assistente Steve'})}};
      }
      const attempt=pending;sentContext=attempt.context;proposalContext=null;const result=await call(attempt.action,attempt.payload);if(!disposed&&current===generation){merge(result,attempt.action==='create');pending=null;if(draft.trim()===attempt.draft)draft='';problem='';}
    }catch(error){if(!disposed&&current===generation){if(!pending){problemKind='prepare';problem=error?.message||'Não foi possível confirmar a tarefa. Seu texto foi preservado.';}else if(error?.status===409&&pending.payload.work_page){pending=null;problemKind='prepare';problem='A tarefa mudou antes do envio. Confira a página e tente novamente; sua mensagem foi preservada.';}else failure(error,true);}}
    finally{if(!disposed&&current===generation){sending=false;draw();schedule();}}
  }
  async function apply() {
    const value = proposal(); if (!canApply(value)) return;
    const current = generation, captured = copy(proposalContext), appliedIdentity = identity(value); applying = true; problem = ''; notice = ''; draw();
    try {const result = await onApply(copy(value),captured); if (!disposed && current === generation) {applied = appliedIdentity; notice = str(result?.message,500) || 'Alteração confirmada.';}}
    catch (error) {if (!disposed && current === generation) {
      // The authenticated shell may fill its own local draft before a save fails. Only its
      // explicit retryContext can rebase that local edit; generic revision conflicts never do.
      const retryContext = object(error?.retryContext) ? contextCopy(error.retryContext) : null;
      const rebased = retryContext && sameScope(captured,context) && sameScope(retryContext,context);
      if (rebased) {proposalContext = retryContext; sentContext = retryContext;}
      problemKind = 'apply';
      if (value.kind === integrationDraftKind && error?.code === 'unsaved_changes') problem = 'Feche a configuração em edição para revisar esta sugestão.';
      else problem = error?.status === 409 && !rebased ? 'Os dados mudaram. Atualize a página e peça uma nova sugestão. Sua proposta foi preservada.' : 'Não foi possível confirmar a alteração. Sua proposta foi preservada; tente novamente.';
    }}
    finally {if (!disposed && current === generation) {applying = false; draw();}}
  }
  function newSession() {
    generation++; pause(); controllers.forEach(controller => controller.abort());
    currentSupabaseMcp?.reset();
    conversation = null; conversationId = ''; snapshot = null; draft = ''; prefilledContext = null; pending = null; sentContext = null; proposalContext = null;
    sending = false; reading = false; applying = false; problem = ''; problemKind = ''; notice = ''; applied = '';
    rememberConversation(null); draw(); field.focus();
  }
  let returnFocus=null;
  function open(value, {suggestion = '', focusComposer = false, returnFocus: origin = null} = {}) {
    if (disposed) return;
    if (value) context = contextCopy(value);
    const target = JSON.stringify([context.key,context.title,context.data?.selected_item?.source]);
    if (focusComposer && prefilledContext && prefilledContext !== target && !pending && !sending) {
      draft = ''; prefilledContext = null;
    }
    const fill = !!suggestion && !draft.trim() && !pending && canWrite();
    if (fill) {draft = str(suggestion,3000); prefilledContext = target;}
    const wasVisible = visible;
    const previous = doc.activeElement;
    if (origin || !wasVisible) returnFocus = origin || (()=>previous);
    if (!wasVisible) {
      visible = true;
      drawer.setAttribute('aria-modal',String(!!doc.defaultView?.matchMedia?.('(max-width: 700px)').matches));
      doc.body.classList.add('panel-assistant-open');
    }
    draw();
    if ((fill || focusComposer) && !field.disabled) field.focus();
    else if (!wasVisible || !drawer.contains(doc.activeElement)) root.querySelector('[data-pa="close"]').focus();
    if (!wasVisible && conversationId) void read();
  }
  function close() {
    if (disposed || !visible) return;
    visible = false; pause(); doc.body.classList.remove('panel-assistant-open'); draw();
    const target = returnFocus?.();
    const usable = target?.isConnected && !target.closest('[hidden]') && !target.disabled;
    (usable ? target : doc.querySelector('.wk-dialog [data-action=help]') || visibleLocalLauncher() || launcher).focus();
    returnFocus = null;
  }
  function click(event) {
    if (event.target.closest('[data-pa-authorize]') === authorize) {
      const link = readOnly ? null : authorizationLink(context);
      if (!link || authorize.getAttribute('href') !== link) {event.preventDefault(); draw();}
      return;
    }
    const button = event.target.closest('button'); if (!button || !root.contains(button)) return; if (button.dataset.pa === 'open') open(); if (button.dataset.pa === 'close') close(); if (button.dataset.pa === 'new') newSession(); if (button.dataset.pa === 'apply') void apply(); if (button.dataset.pa === 'review-work') {const work=workProposal();if (canReviewWork(work)) onCreateWork({...work.values,due_at:localWorkTime(work.values.due_at),execute_at:localWorkTime(work.values.execute_at),conversation_id:work.conversation_id,result_id:work.result_id});} if (button.dataset.pa === 'retry') {if (problemKind === 'apply') void apply(); else if (problemKind === 'prepare') void submit(null); else if (pending) void submit(null,true); else if (conversationId) void read(); else void apply();} if (button.dataset.paSuggestion !== undefined && !button.disabled) {field.value = context.suggestions[Number(button.dataset.paSuggestion)] || ''; input(); field.focus();}}
  function input() {draft = field.value; prefilledContext = null; if (problemKind === 'credentials') {problemKind='';problem='';draw();} else updateCompose();}
  function keydown(event) {
    if (event.key === 'Escape' && visible) {event.preventDefault(); close(); return;}
    if (event.target === field && event.key === 'Enter' && !event.shiftKey && !event.isComposing) {event.preventDefault(); void submit();}
    if (event.key === 'Tab' && visible && doc.defaultView?.matchMedia?.('(max-width: 700px)').matches) {const fields = [...drawer.querySelectorAll('button:not([disabled]),input:not([disabled]),select:not([disabled]),textarea:not([disabled]),a[href],[tabindex="0"],summary')].filter(element => !element.closest('[hidden]') && (element.matches('summary') || !element.closest('details:not([open])'))); const first = fields[0], last = fields.at(-1); if (event.shiftKey && doc.activeElement === first) {event.preventDefault(); last?.focus();} else if (!event.shiftKey && doc.activeElement === last) {event.preventDefault(); first?.focus();}}
  }
  root.addEventListener('click',click); root.addEventListener('submit',submit); root.addEventListener('keydown',keydown); field.addEventListener('input',input); draw();
  return {open,close,setLocalLauncher,setAgent(value) {if (disposed) return; const markup = renderAgentPortrait(value?.appearance); if (markup === portraitMarkup) return; portraitMarkup = markup; root.querySelectorAll('.pa-portrait').forEach(element => {element.innerHTML = markup;}); void hydrateAgentPortraits(root);},setContext(value) {if (!disposed) {context = contextCopy(value); draw();}},setReadOnly(value) {if (!disposed) {readOnly = !!value; draw();}},destroy() {if (disposed) return; setLocalLauncher(null); disposed = true; currentSupabaseMcp?.detach(); currentSupabaseMcp = null; workCards.destroy(); pause(); controllers.forEach(controller => controller.abort()); deadlines.forEach(timeout => clearTimeout(timeout)); controllers.clear(); deadlines.clear(); doc.body.classList.remove('panel-assistant-open'); root.removeEventListener('click',click); root.removeEventListener('submit',submit); root.removeEventListener('keydown',keydown); field.removeEventListener('input',input); root.remove(); pending = null; conversation = null; snapshot = null;}};
}
