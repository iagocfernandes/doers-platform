import {escapeHTML as esc,icon} from './ui.js';
import {renderWorkDateField,mountWorkDatePicker} from './work-date-picker.js';
import {mountWorkBoardDrag} from './work-board-drag.js';
import {mountWorkPropertyPicker} from './work-property-picker.js';
import {mountWorkDeliveries} from './work-deliveries.js';
import {mountWorkTaskFiles} from './work-task-files.js';
import {createWorkAutosave,sameWorkValue} from './work-autosave.js';
import {mountWorkspacePages} from './workspace-pages.js';
import {defaultViewConfig, matchesViewRule, normalizeViewConfig, sortViewTasks, taskColumns, viewLayouts, viewValue, visibleTaskColumns} from './work-view-config.js';

const STATUS={todo:'A fazer',in_progress:'Em andamento',waiting:'Para revisar',completed:'Concluído',cancelled:'Cancelado'};
const PRIORITY={low:'Baixa',normal:'Normal',high:'Alta',urgent:'Urgente'};
const EXECUTION={unscheduled:'Não agendada',pending:'Agendada',queued:'Na fila',running:'Em execução',waiting_for_approval:'Aguardando aprovação',stopping:'Cancelando',unknown:'Estado desconhecido',completed:'Concluída',failed:'Falhou',interrupted:'Interrompida',cancelled:'Cancelada'};
const executionLabel=execution=>{const state=execution?.state||'unscheduled';if(state==='failed'&&execution.error==='member_access_revoked')return 'Aguardando nova aprovação: quem aprovou perdeu o acesso';if(state==='interrupted'&&execution.error==='member_access_revoked')return 'Quem aprovou perdeu o acesso. Confira se a execução começou antes de aprovar de novo';if(state==='pending'&&execution.error==='member_access_unavailable')return 'Aguardando a confirmação de acesso de quem aprovou';return EXECUTION[state]||state;};
const groupTones=['gray','blue','purple','green','orange','pink','brown','yellow','red'];
const TYPES={text:'Texto',number:'Número',select:'Seleção',multi_select:'Seleção múltipla',date:'Data',checkbox:'Caixa de seleção'};
const list=x=>Array.isArray(x)?x:[];
const uid=()=>crypto.randomUUID();
const local=v=>{if(!v)return '';const d=new Date(v);if(isNaN(d))return '';return new Intl.DateTimeFormat('sv-SE',{timeZone:'America/Sao_Paulo',year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hourCycle:'h23'}).format(d).replace(' ','T');};
const iso=v=>v?new Date(v+'-03:00').toISOString():null;
const label=v=>v?new Intl.DateTimeFormat('pt-BR',{timeZone:'America/Sao_Paulo',dateStyle:'short',timeStyle:'short'}).format(new Date(v)):'Sem data';
const option=(value,text,selected)=>`<option value="${esc(String(value))}" ${String(value)===String(selected)?'selected':''}>${esc(String(text))}</option>`;
const blank=()=>({title:'',description:'',expected_delivery:'',assignee_profile_id:'',assignee_user_id:null,status:'todo',project_id:'',priority:'normal',due_at:'',execute_at:'',outcome:'',document:null,parent_id:null,properties:{}});

export function mountWork(container,{api,url,requestFile=null,profiles=[],members=[],loadMembers=null,readOnly=false,onOpenConversation=()=>{},onSessionExpired=()=>{},onHelp=()=>{},storageScope='',actorId='',embedded=false,migrationScope=null,onContextChange=()=>{},onWorkspaceLocationChange=()=>{},spaceName='',loadEditor=()=>import('./vendor/task-page-editor.js')}={}){
 const host=container.ownerDocument.createElement('div');
 host.className='wk-work-host';
 const pagesSurface=container.ownerDocument.createElement('section');
 pagesSurface.className='wk-pages-surface';
 pagesSurface.hidden=true;
 pagesSurface.innerHTML='<div data-workspace-pages-host></div>';
 // The list of tasks opens beside the same navigation as the pages. When that is closed, the strip above the list opens it.
 const area=container.ownerDocument.createElement('div'),strip=container.ownerDocument.createElement('header');
 area.className='wk-area';strip.className='wk-strip';strip.hidden=true;
 strip.innerHTML=`<button type="button" aria-label="Abrir navegação" title="Abrir navegação">${icon('sidebar')}</button><span aria-hidden="true">Tarefas</span>`;
 strip.querySelector('button').addEventListener('click',()=>workspacePages?.setNavigation(true));
 area.append(pagesSurface,strip,host);
 container.replaceChildren(area);
 let workspacePages=null,workspaceOpen=false,workspaceTaskTrigger=null,workspaceRowsQueued=false;
 const workspaceRowsListeners=new Set();
 const storageKey='doers.work.quick-view:'+(storageScope||url(''));
 const storedQuick=()=>{try{return host.ownerDocument.defaultView.sessionStorage.getItem(storageKey)||'';}catch{return '';}};
 let quickView=['today','mine','review'].includes(storedQuick())?storedQuick():'';
 const setQuick=v=>{quickView=v;try{host.ownerDocument.defaultView.sessionStorage.setItem(storageKey,v);}catch{}};
 const viewStorageKey=storageKey.replace('quick-view:', 'active-view:')+':'+actorId;
 let initialView='';
 try{initialView=host.ownerDocument.defaultView.sessionStorage.getItem(viewStorageKey)||'';}catch{}
 const storeView=id=>{try{host.ownerDocument.defaultView.sessionStorage.setItem(viewStorageKey,id);}catch{}};
 let baseView=null,searchOpen=false;
 const panelId='wk-view-content-'+uid();

 let shared=false,visible=true,composing=false;const deliveryStates=new Map();
 let items=[],projects=[],properties=[],views=[],layout='table',selectedView='',config=defaultViewConfig(),filtersOpen=false,search='',projectFilter='',statusFilter='',personFilter='',priorityFilter='',dialog='',draft=null,origin={},busy=false,loading=true,error='',notice='',disposed=false,epoch=0,pending=null,executionKey=null,pollTimer=null,month=local(new Date()).slice(0,7);
 let taskEditor=null,editorFiles=null,editorHost=null,editorDraft=null,editorEpoch=0,expanded=false,historyOpen=false,conflictVersion=null;const pageDrafts=new Map(),completionDrafts=new Map(),completionBusyTasks=new Set();let autoEntry=null,completionTask='';
 const prof=id=>list(profiles).find(p=>String(p.id||p.profile)===String(id));
 const person=id=>id?(prof(id)?.name||prof(id)?.display_name||id):'Você';
 const humanId=row=>row?.assignee_profile_id?null:row?.assignee_user_id||row?.creator_id||actorId||null;
 const member=id=>list(members).find(m=>m.id===id);
 const assigneeValue=row=>row?.assignee_profile_id?'agent:'+row.assignee_profile_id:humanId(row)?'user:'+humanId(row):'';
 const taskPerson=row=>row?.assignee_profile_id?person(row.assignee_profile_id):humanId(row)===actorId?'Você':member(humanId(row))?.name||(humanId(row)?(members.length?'Membro indisponível':'Criador da tarefa'):'Você');
 const project=id=>projects.find(p=>String(p.id)===String(id));
 const item=id=>items.find(x=>String(x.id)===String(id));
 const request=(path,opts)=>{const [pathname,query]=path.split('?'),target=url(pathname);return api(target+(query?(target.includes('?')?'&':'?')+query:''),opts);};
 function invalidateWorkspaceRows(){
  if(!workspaceOpen||!workspaceRowsListeners.size||workspaceRowsQueued)return;
  workspaceRowsQueued=true;
  queueMicrotask(()=>{
   workspaceRowsQueued=false;
   if(!disposed&&workspaceOpen&&visible)for(const update of workspaceRowsListeners)update();
  });
 }
 /** Opens a place of the area: the home, a page, the bases or the tasks. A task with an address opens over its list. */
 function open(place){
  if(disposed)return;
  showPlace(place);
  if(place.kind==='tasks'&&place.id)void openItem(place.id);
 }
 function showPlace(place){
  const pages=place.kind!=='tasks',changed=workspaceOpen!==pages;
  if(!embedded&&!workspacePages)mountPages();
  if(!workspacePages)return;
  workspaceOpen=pages;
  if(changed)render();
  else syncDialogLayout();
  workspacePages.setVisible(visible);
  workspacePages.show(place);
 }
 /** The person went somewhere inside the area: the screen and the address follow. */
 function follow(place){
  if(disposed||embedded||!visible)return;
  if(workspaceOpen!==(place.kind!=='tasks'))showPlace(place);
  onWorkspaceLocationChange(place);
 }
 function mountPages(){
  workspacePages=mountWorkspacePages(pagesSurface.querySelector('[data-workspace-pages-host]'),{
   request,requestFile,readOnly,migrationScope,spaceName,storageScope:{scope:storageScope||url(''),actor:actorId},onAuth:onSessionExpired,loadEditor,
   listViews:()=>views.map(({id,name,layout})=>({id,name,layout})),
   properties:()=>properties,projects:()=>projects,projectName:id=>project(id)?.name,assigneeName:taskPerson,
   createLinkedView:saveWorkspaceView,tasks:true,
   people:async()=>{if(!members.length&&loadMembers)members=list((await loadMembers())?.members);return members;},
   subscribeRows:update=>{workspaceRowsListeners.add(update);return ()=>workspaceRowsListeners.delete(update);},
   onNavigate:follow,onNavigationChange:open=>{strip.classList.toggle('is-navigation-open',open);},
   onOpenTask:id=>{
    workspaceTaskTrigger=pagesSurface.contains(host.ownerDocument.activeElement)?host.ownerDocument.activeElement:null;
    void openItem(id);
   },
  });
 }
 async function saveWorkspaceView({name,layout,projectId,idempotencyKey}){
  if(readOnly||disposed)throw Error('Seu acesso não permite criar visualizações.');
  if(!viewLayouts.some(([id])=>id===layout))throw Error('Escolha o formato da visualização.');
  if(projectId&&!project(projectId))throw Error('O projeto escolhido não está disponível.');
  const viewConfig=defaultViewConfig();
  if(projectId)viewConfig.filters.push({field:'project_id',operator:'equals',value:projectId});
  const {item:saved}=await request('/views',{method:'POST',body:{
   name:name.trim(),layout,config:viewConfig,idempotency_key:idempotencyKey,
  }});
  if(disposed)throw new DOMException('O espaço mudou.','AbortError');
  if(!saved?.id)throw Error('A visualização ainda não foi confirmada.');
  views=[...views.filter(view=>view.id!==saved.id),saved];
  return {id:saved.id,name:saved.name,layout:saved.layout};
 }
 let durableStorage;try{durableStorage=host.ownerDocument.defaultView.localStorage;}catch{durableStorage=null;}
 const autosave=createWorkAutosave({scope:readOnly?'':storageScope,actor:actorId,storage:durableStorage,request,win:host.ownerDocument.defaultView,baseFromSaved:x=>({...x,assignee_user_id:humanId(x)}),onRebase:rebaseAutoForm,values:taskValues,makeBody:autoBody,isDeferred:e=>completionBusyTasks.has(e.form.id)||(e===autoEntry&&(composing||!!taskEditor?.isBusy?.())),onAuth:onSessionExpired,onStatus:updateAutoStatus,onSaved:autosaveSaved,onConflict:autosaveConflict});
 async function flushCurrent(){if(!autoEntry||readOnly)return true;const entry=autoEntry,form=draft;capture();autosave.changed(entry);for(let i=0;i<20;i++){if(disposed||dialog!=='task'||autoEntry!==entry||draft!==form)return false;const ok=await autosave.flush(entry,{retry:false});if(disposed||dialog!=='task'||autoEntry!==entry||draft!==form)return false;if(ok)return true;if(entry.state==='error'||entry.state==='conflict'||taskEditor?.isBusy?.())break;}return false;}
 async function flushAssistantContext(){const entry=autoEntry,form=draft;if(disposed||readOnly||dialog!=='task'||!entry||!form)throw Error('Abra uma tarefa para fornecer o contexto ao agente.');if(conflictVersion||entry.state==='conflict')throw Error('Resolva o conflito da tarefa antes de enviar ao agente.');if(!await flushCurrent())throw Error('Conclua o salvamento da tarefa antes de enviar ao agente.');if(disposed||dialog!=='task'||autoEntry!==entry||draft!==form||!form.id||!Number.isInteger(form.revision))throw Error('A tarefa mudou. Confira a página antes de enviar.');return {work_id:form.id,expected_revision:form.revision};}
 const deliveryWire=new Map();
 const deliveryRequest=async(path,opts)=>{if(opts?.method!=='POST'||(!path.includes('/comments')&&!path.endsWith('/approve')))return request(path,opts);const key=String(opts.body?.idempotency_key||''),identity=path+':'+key;if(!key)throw Error('Não foi possível confirmar a solicitação.');let wire=deliveryWire.get(identity);if(!wire){const entry=autoEntry,taskId=entry?.form?.id;if(!entry||!taskId||!path.startsWith('/'+encodeURIComponent(taskId)+'/'))throw Error('A tarefa mudou. Reabra a entrega.');if(!await flushCurrent())throw Error('Salve as alterações pendentes da tarefa antes de continuar.');if(disposed||entry!==autoEntry||entry.form.id!==taskId)throw Error('A tarefa mudou. Reabra a entrega.');const panelRevision=opts.body.expected_revision,taskRevision=entry.form.revision;if(!Number.isInteger(panelRevision)||panelRevision<0)throw Error('Não foi possível confirmar a revisão da tarefa.');wire={...structuredClone(opts.body),expected_revision:Number.isInteger(taskRevision)&&taskRevision>=0?Math.max(panelRevision,taskRevision):panelRevision};deliveryWire.set(identity,wire);}return request(path,{...opts,body:structuredClone(wire)});};
 let mentionAgents=[],mentionAgentId='';
 const deliveriesPanel=mountWorkDeliveries(host,{request:deliveryRequest,requestFile,profiles,getMembers:()=>members,getMentionAgents:()=>mentionAgents,getMentionAgentId:()=>mentionAgentId,readOnly,onSessionExpired,onState:(id,state)=>{const previous=deliveryStates.get(id);deliveryStates.set(id,state.hasDeliveries);if(previous!==state.hasDeliveries&&dialog==='task'&&draft?.id===id)queueMicrotask(()=>{if(!disposed&&dialog==='task'&&draft?.id===id){capture();render();}});},onItem:(saved)=>{if(!saved)return;items=[...items.filter(x=>x.id!==saved.id),saved];invalidateWorkspaceRows();if(dialog==='task'&&draft?.id===saved.id&&autoEntry){capture();const base=draft._base?taskValues(draftItem(draft._base)):taskValues(draft);if(!rebaseAutoForm(autoEntry,saved,base)){autoEntry.state='conflict';autoEntry.latest=saved;autosave.persist();conflictVersion=saved;error='A tarefa mudou durante a operação. Seu rascunho foi preservado; escolha como revisar.';render();return;}draft.revision=saved.revision;draft._base=structuredClone({...saved,assignee_user_id:humanId(saved)});if(autosave.hasPending(autoEntry))autosave.changed(autoEntry);render();}}});
 const withPage=(offset)=>{const u=url('');return u+(u.includes('?')?'&':'?')+'limit=100&offset='+offset;};

 async function loadCatalogs(data,ticket){
  const fields={projects:'projects',properties:'property_definitions',views:'views'};
  const loaded=await Promise.all(Object.entries(fields).map(async([kind,field])=>{
   const rows=[...list(data[field])];let page=data.catalog_pagination?.[kind];
   while(page?.has_more){const offset=Number(page.next_offset);if(!Number.isInteger(offset)||offset<=Number(page.offset||0))throw Error('Não foi possível carregar todas as propriedades e projetos.');const target=url('/'+kind);const result=await api(target+(target.includes('?')?'&':'?')+'limit=100&offset='+offset);if(ticket!==epoch||disposed)return null;if(!Array.isArray(result[field]))throw Error('O catálogo retornou uma página incompleta. Atualize para tentar novamente.');rows.push(...result[field]);page={...result,offset};}
   return [field,[...new Map(rows.map(row=>[row.id,row])).values()]];
  }));
  if(ticket!==epoch||disposed||loaded.some(row=>row===null))return false;
  const result=Object.fromEntries(loaded);
  if(workspaceOpen){
   const changed=(before,after)=>before.length!==after.length||after.some((row,i)=>row.id!==before[i]?.id||row.revision!==before[i]?.revision);
   if(changed(projects,result.projects)||changed(properties,result.property_definitions)||changed(views,result.views))invalidateWorkspaceRows();
  }
  projects=result.projects;properties=result.property_definitions;views=result.views;
  if(initialView){selectSavedView(initialView);initialView='';}
  return true;
 }
 function schedulePoll(){clearTimeout(pollTimer);pollTimer=setTimeout(()=>{if(disposed)return;if(document.hidden||!visible||busy){schedulePoll();return;}load();},15000);}
 async function load(){if(taskEditor?.isBusy?.()||boardDrag?.isDragging()||propertyPicker?.isOpen()||host.querySelector('[data-date-open][aria-expanded=true]')||updatingItems.size){clearTimeout(pollTimer);pollTimer=setTimeout(load,1500);return;}capture();const ticket=++epoch;loading=items.length===0;render();try{const roster=loadMembers?await loadMembers():null;if(ticket!==epoch||disposed)return;if(roster){if(!Array.isArray(roster.members))throw Error('Não foi possível carregar os responsáveis.');members=roster.members;let agents=list(roster.mention_agents),next=roster.mention_agent_next_offset,previous=0;while(next!=null){if(!Number.isInteger(next)||next<=previous||next>10000)throw Error('Não foi possível carregar todos os agentes.');previous=next;const page=await loadMembers(next);if(ticket!==epoch||disposed)return;if(!Array.isArray(page.mention_agents))throw Error('Não foi possível carregar todos os agentes.');agents.push(...page.mention_agents);next=page.mention_agent_next_offset;}mentionAgents=[...new Map(agents.map(agent=>[agent.id,agent])).values()];mentionAgentId=String(roster.mention_agent_id||'');}let offset=0,all=[],data;do{data=await api(withPage(offset));if(ticket!==epoch||disposed)return;if(typeof data.shared==='boolean')shared=data.shared;all.push(...list(data.work_items));if(!data.has_more)break;const next=Number(data.next_offset);if(!Number.isInteger(next)||next<=offset)throw Error('Não foi possível carregar todas as páginas. Atualize para tentar novamente.');offset=next;}while(true);if(!await loadCatalogs(data,ticket))return;if(dialog==='task'&&draft?.id&&!busy&&!pending&&!executionKey&&!conflictVersion&&!taskEditor?.isBusy?.()&&!autosave.hasPending(autoEntry)&&!dirtyTask(draft.id)){const fresh=all.find(x=>x.id===draft.id);if(fresh&&fresh.revision!==draft.revision&&!host.querySelector('.wk-dialog')?.contains(document.activeElement)){const scheduled=draft.execute_at;draft=draftItem(fresh);draft.execute_at=scheduled;if(autoEntry)autoEntry.form=draft;}}if(workspaceOpen&&(all.length!==items.length||all.some((row,i)=>row.id!==items[i]?.id||row.revision!==items[i]?.revision)))invalidateWorkspaceRows();items=all;if(!conflictVersion)error='';}catch(e){if(ticket!==epoch||disposed)return;if(e.status===401)onSessionExpired();else error=e.message||'Não foi possível carregar o Work.';}finally{if(ticket===epoch&&!disposed){loading=false;render();if(dialog==='task'&&draft?.id)deliveriesPanel.refresh();schedulePoll();}}}
 const draftItem=x=>({...blank(),...x,_base:structuredClone({...x,assignee_user_id:humanId(x)}),assignee_user_id:humanId(x),project_id:x.project_id||'',assignee_profile_id:x.assignee_profile_id||'',due_at:local(x.due_at),execute_at:local(x.execute_at),properties:{...(x.property_values||{})},execute_at:local(x.execution?.execute_at)});
 function capture(){if(!dialog||!draft)return;host.querySelectorAll('.wk-dialog [name]').forEach(el=>{const n=el.name;if(el.closest('[data-task-editor]')||(dialog==='task'&&n==='description'))return;if(n.startsWith('prop:')){const id=n.slice(5);draft.properties[id]=el.type==='checkbox'?el.checked:el.multiple?[...el.selectedOptions].map(o=>o.value):el.type==='number'?(el.value===''?null:Number(el.value)):el.type==='date'?(el.value?iso(el.value+'T00:00'):null):el.type==='datetime-local'?iso(el.value):el.tagName==='SELECT'?(el.value||null):el.value;}else if(el.type==='checkbox')draft[n]=el.checked;else draft[n]=el.value;});}
 const quickMatch=(x,view,today=local(new Date()).slice(0,10))=>view==='today'?!['completed','cancelled'].includes(x.status)&&(local(x.due_at).slice(0,10)===today||(x.execution?.state!=='cancelled'&&local(x.execution?.execute_at).slice(0,10)===today)):view==='mine'?!x.assignee_profile_id&&(!actorId||humanId(x)===actorId):view==='review'?x.status==='waiting':true;
 function filtered(){
  const searchTerm=search.toLocaleLowerCase('pt-BR');
  const rules=currentConfig().filters;
  const matches=items.filter(x=>rules.every(rule=>matchesViewRule(x,rule,humanId,quickMatch))&&
   [x.title,x.description,taskPerson(x)].join(' ').toLocaleLowerCase('pt-BR').includes(searchTerm));
  return sortViewTasks(matches,config.sort,humanId);
 }
 const activeExecution=x=>['pending','queued','running','waiting_for_approval','stopping','unknown'].includes(x?.execution?.state);
 const mutationKeys=new Map(),updatingItems=new Set();
 const normalized=(v,key)=>v??(key==='property_values'?{}:key==='priority'?'normal':['due_at','assignee_profile_id','assignee_user_id','project_id','parent_id','document'].includes(key)?null:'');
 function dirtyTask(id){if(dialog==='task'&&draft?.id===id)capture();const form=dialog==='task'&&draft?.id===id?draft:pageDrafts.get(id)?.draft;if(!form?._base)return false;return Object.entries(taskValues(form)).some(([k,v])=>!sameWorkValue(v,normalized(form._base[k],k)));}
 function announce(text){const live=host.querySelector('[data-work-announcement]');if(live)live.textContent=text;}
 async function updateItem(id,changes,{revision,key,source='inline'}={}){
  if(readOnly||disposed)throw Object.assign(Error('Seu acesso não permite alterar tarefas.'),{code:'read_only'});
  const row=item(id);if(!row)throw Error('Esta tarefa não está na consulta atual.');
  if(busy||updatingItems.has(id))throw Error('Aguarde a alteração em andamento.');
  if(dirtyTask(id))throw Error('Há um rascunho desta tarefa. Salve ou revise os detalhes antes de aplicar outra alteração.');
  const expected=revision??row.revision;if(expected!==row.revision)throw Object.assign(Error('Esta tarefa mudou. Atualize antes de alterar.'),{status:409,code:'work_revision_conflict'});
  const assignment=Object.hasOwn(changes,'assignee_user_id')||Object.hasOwn(changes,'assignee_profile_id');
  if(assignment&&activeExecution(row))throw Error('A execução está ativa. Cancele antes de trocar o responsável.');
  const patch={...changes,...(changes.property_values?{property_values:{...(row.property_values||{}),...changes.property_values}}:{})};
  const identity=JSON.stringify({id,expected,patch});if(!mutationKeys.has(identity))mutationKeys.set(identity,key||uid());while(mutationKeys.size>40)mutationKeys.delete(mutationKeys.keys().next().value);
  updatingItems.add(id);
  try{const result=await request('/'+encodeURIComponent(id),{method:'PATCH',body:{...patch,expected_revision:expected,idempotency_key:mutationKeys.get(identity)}});const saved=result.item;
   if(!saved||saved.id!==id||!Number.isInteger(saved.revision))throw Error('A resposta não confirmou a alteração. Atualize antes de tentar novamente.');
   if(disposed)throw new DOMException('O espaço mudou.','AbortError');
   items=[...items.filter(x=>x.id!==id),saved];mutationKeys.delete(identity);invalidateWorkspaceRows();
   if(!dirtyTask(id)){pageDrafts.delete(id);if(dialog==='task'&&draft?.id===id){const scheduled=draft.execute_at;draft=draftItem(saved);draft.execute_at=scheduled;}}
   notice='Alteração salva.';error='';render();announce('Alteração salva.');return saved;
  }catch(e){if(e.status===401)onSessionExpired();else if(e.status===409){propertyPicker.close();datePicker.close();updatingItems.delete(id);await load();error='Esta tarefa mudou ou tem uma execução ativa. A alteração não foi repetida; confira a versão atual.';render();}throw e;}
  finally{updatingItems.delete(id);}
 }
 async function moveItem(id,status,{revision}={}){const row=item(id);if(!row)return;
  if(status==='completed'&&!row.outcome&&!row.result_id){await openItem(id);if(dialog==='task'&&draft?.id===id)openCompletion();return;}
  try{await updateItem(id,{status},{revision});announce('Tarefa movida para '+STATUS[status]+'.');}catch(e){if(!disposed){error=e.message||'Não foi possível mover a tarefa.';render();announce(error);}}
 }
 function selectProperty(name,options,selected,disabled,shown){return `<div class="wk-select-property"><select name="${esc(name)}" hidden ${disabled}>${options}</select><button type="button" data-property-field="${esc(name)}" data-property-draft="true" aria-haspopup="dialog" aria-expanded="false" ${disabled}>${shown}</button></div>`;}
 function propertyOptions(field,row=draft){if(field==='status')return Object.entries(STATUS).map(([value,label])=>({value,label}));if(field==='priority')return Object.entries(PRIORITY).map(([value,label])=>({value,label}));if(field==='assignee_profile_id'){const people=list(members).map(m=>({value:'user:'+m.id,label:m.name,detail:m.id===actorId?'Você':'',group:'Pessoas'}));if(!people.length)people.push({value:humanId({...row,assignee_profile_id:null})?'user:'+humanId({...row,assignee_profile_id:null}):'',label:taskPerson({...row,assignee_profile_id:null}),group:'Pessoas'});return [...people,...list(profiles).map(p=>({value:'agent:'+(p.id||p.profile),label:p.name||p.display_name||p.profile,detail:p.role||'',group:'Agentes'}))];}if(field==='project_id')return [{value:'',label:'Sem projeto'},...projects.map(p=>({value:p.id,label:p.name,detail:p.description||''}))];if(field==='parent_id')return [{value:'',label:'Sem tarefa principal'},...items.filter(x=>!descendants(draft?.id).has(x.id)).map(x=>({value:x.id,label:x.title}))];return [];}
 function propertyModel(anchor){const field=anchor.dataset.propertyField,inDraft=anchor.dataset.propertyDraft==='true',row=inDraft?draft:item(anchor.dataset.propertyTask);if(!row||readOnly||busy)return null;
  const prop=field.startsWith('prop:')?properties.find(p=>p.id===field.slice(5)):null,type=prop?.type||'select';
  const current=prop?(inDraft?draft.properties?.[prop.id]:row.property_values?.[prop.id]):row[field];
  const selected=field==='assignee_profile_id'?assigneeValue(row):type==='multi_select'?list(current):['assignee_profile_id','project_id','parent_id'].includes(field)?current||'':current;
  const options=prop?[...(type==='select'?[{value:'',label:'Sem seleção'}]:[]),...list(prop.options).map(v=>({value:v,label:v}))]:propertyOptions(field,row),revision=row.revision;
  const labels={status:'Situação',priority:'Prioridade',assignee_profile_id:'Responsável',project_id:'Projeto',parent_id:'Tarefa principal'};
  return {label:prop?.name||labels[field]||field,type,value:selected,options,commit:async value=>{
   if(prop&&((type==='number'||type==='select')&&value===''))value=null;
   const assignment=field==='assignee_profile_id'?(String(value).startsWith('user:')?{assignee_user_id:String(value).slice(5),assignee_profile_id:null}:{assignee_profile_id:String(value).replace(/^agent:/,'')||null,assignee_user_id:null}):null;
   if(inDraft){if(draft!==row||disposed||editorLocked()&&['status','assignee_profile_id','parent_id'].includes(field))throw Error('A tarefa mudou. Reabra a propriedade.');if(field==='status'&&value==='completed'&&!draft.outcome&&!draft.result_id){if(!draft.id)throw Error('Aguarde a tarefa ser salva antes de registrar a conclusão.');openCompletion();return;}capture();if(prop)draft.properties[prop.id]=value;else if(assignment)Object.assign(draft,assignment);else draft[field]=value;render();markTaskDirty();return;}
   const patch=assignment|| (prop?{property_values:{[prop.id]:value}}:{[field]:value||(['assignee_profile_id','project_id'].includes(field)?null:value)});
   if(field==='status'&&value==='completed'&&!row.outcome&&!row.result_id){await openItem(row.id);if(dialog==='task'&&draft?.id===row.id)openCompletion();return;}
   await updateItem(row.id,patch,{revision});
  }};
 }
 function cellButton(x,field,text){if(readOnly)return `<span>${text}</span>`;const blocked=activeExecution(x)&&['status','assignee_profile_id'].includes(field);return `<button type="button" class="wk-cell-property" data-property-task="${esc(x.id)}" data-property-field="${esc(field)}" aria-label="Editar ${esc(field.startsWith('prop:')?properties.find(p=>p.id===field.slice(5))?.name||'propriedade':({status:'situação',priority:'prioridade',project_id:'projeto',assignee_profile_id:'responsável'}[field]||field))} de ${esc(x.title)}" aria-haspopup="dialog" aria-expanded="false" ${blocked?'disabled title="A execução está ativa. Aguarde para alterar."':''}>${text}</button>`;}
 function dateCell(x,prop=null){
  const value=prop?x.property_values?.[prop.id]:x.due_at;
  if(readOnly)return value?esc(label(value)):'';
  return renderWorkDateField({name:'cell:'+x.id+':'+(prop?.id||'due_at'),label:prop?.name||'Prazo de '+x.title,value:local(value),inline:true,revision:x.revision});
 }
 function optionTag(text,tone){
  return `<span class="wk-option-tag" data-tone="${tone}">${esc(text)}</span>`;
 }
 function choiceTags(value,prop){
  const values=Array.isArray(value)?value:value==null?[]:[value];
  return values.map(label=>optionTag(label,groupTones[(list(prop.options).indexOf(label)+1)%groupTones.length])).join(' ');
 }
 function columnCell(x,field){
  if(field==='title')return `<button type="button" class="wk-title" data-open="${esc(x.id)}">${icon('document')}<span class="wk-title-text">${esc(x.title)}</span>${layout==='table'?`<span class="wk-row-open" aria-hidden="true">${icon('peek')}</span>`:''}</button>`;
  if(field==='project_id')return cellButton(x,field,esc(project(x.project_id)?.name||'Sem projeto'));
  if(field==='assignee_profile_id')return cellButton(x,field,`<span class="wk-avatar">${esc(taskPerson(x).slice(0,1).toUpperCase())}</span> ${esc(taskPerson(x))}`);
  if(field==='status')return cellButton(x,field,`<span class="wk-status" data-task-status="${esc(x.status)}">${esc(STATUS[x.status]||x.status)}</span>`);
  if(field==='priority')return cellButton(x,field,optionTag(PRIORITY[x.priority]||'Normal',({low:'gray',normal:'gray',high:'orange',urgent:'red'})[x.priority]||'gray'));
  if(field==='due_at')return dateCell(x);
  if(field==='execute_at')return x.execution?.state&&x.execution.state!=='unscheduled'?esc((['completed','failed','interrupted','cancelled'].includes(x.execution.state)&&({completed:'Tarefa concluída',cancelled:'Tarefa cancelada'})[x.status])||executionLabel(x.execution)||'Atualização pendente'):'—';
  const prop=properties.find(p=>p.id===field);
  const value=viewValue(x,field);
  if(prop?.type==='date')return dateCell(x,prop);
  if(['select','multi_select'].includes(prop?.type))return cellButton(x,'prop:'+field,choiceTags(value,prop)||'—');
  const shown=Array.isArray(value)?value.join(', '):prop?.type==='checkbox'?(value?'Sim':'Não'):String(value??'—');
  return cellButton(x,'prop:'+field,esc(shown));
 }
 const groupField=()=>config.group_by||'status';
 const groupValue=(task,field)=>field==='assignee_profile_id'?assigneeValue(task):viewValue(task,field);
 const groupKey=value=>JSON.stringify(value??null);
 function groupOptions(field){
  if(['status','priority','project_id','assignee_profile_id'].includes(field))return propertyOptions(field);
  const prop=properties.find(p=>p.id===field);
  if(prop?.type==='select')return [{value:null,label:'Sem seleção'},...list(prop.options).map(value=>({value,label:value}))];
  if(prop?.type==='checkbox')return [{value:false,label:'Não'},{value:true,label:'Sim'}];
  return [];
 }
 function boardGroupKey(x){
  const field=groupField();
  const value=groupValue(x,field);
  if(field==='priority')return groupKey(value||'normal');
  if(field==='status')return value;
  return groupKey(field==='project_id'?(value||''):properties.find(p=>p.id===field)?.type==='checkbox'?Boolean(value):value);
 }
 function boardGroups(rows){
  const field=groupField(), options=groupOptions(field);
  const groups=new Map(options.map(({value,label})=>[field==='status'?value:groupKey(value),{label,rows:[],movable:true}]));
  for(const row of rows){
   const key=boardGroupKey(row);
   if(!groups.has(key)){
    const raw=groupValue(row,field);
    const label=field==='assignee_profile_id'?taskPerson(row):Array.isArray(raw)?raw.join(', '):String(raw??'Sem valor');
    groups.set(key,{label,rows:[],movable:false});
   }
   groups.get(key).rows.push(row);
  }
  return [...groups.entries()];
 }
 function groupChanges(field,key){
  if(field==='status')return {status:key};
  const value=JSON.parse(key);
  if(field==='priority')return {priority:value};
  if(field==='project_id')return {project_id:value||null};
  if(field==='assignee_profile_id'){
   if(!value)return {assignee_user_id:actorId||null,assignee_profile_id:null};
   return value.startsWith('user:')?{assignee_user_id:value.slice(5),assignee_profile_id:null}:{assignee_profile_id:value.slice(6),assignee_user_id:null};
  }
  return {property_values:{[field]:value}};
 }
 function boardContent(rows){
  const field=groupField(), canDrag=groupOptions(field).length>0;
  const columns=visibleTaskColumns(config,properties).filter(([key])=>key!=='title'&&key!==field);
  const card=x=>`<article class="wk-card" data-work-card="${esc(x.id)}" ${!readOnly&&canDrag&&!activeExecution(x)?'data-work-movable':''}><div class="wk-card-heading">${!readOnly&&canDrag?`<button type="button" data-work-drag="${esc(x.id)}" aria-label="Mover tarefa ${esc(x.title)}" title="Arraste ou use Espaço e as setas" ${activeExecution(x)?'disabled':''}>⠿</button>`:''}<button type="button" class="wk-card-title" data-open="${esc(x.id)}">${icon('document')}<strong>${esc(x.title)}</strong></button></div><div class="wk-card-properties">${columns.filter(([key])=>key!=='execute_at'||x.execution?.state&&x.execution.state!=='unscheduled').map(([key])=>`<div>${columnCell(x,key)}</div>`).join('')}</div></article>`;
  return `<div class="wk-board">${boardGroups(rows).map(([key,group],index)=>`<section class="wk-column" data-group-tone="${field==='status'?esc(key):groupTones[index%groupTones.length]}" ${group.movable?`data-work-drop="${esc(key)}"`:''} ${field==='status'&&group.movable?`data-status-drop="${esc(key)}"`:''} aria-label="${esc(group.label)}"><h3><span class="wk-column-name">${esc(group.label)}</span><span class="wk-column-count">${group.rows.length}</span></h3>${group.rows.map(card).join('')}${!readOnly&&group.movable&&!['completed','cancelled'].includes(key)?`<button type="button" class="wk-add-row" data-action="new-in-group" data-group-key="${esc(key)}" aria-label="Nova tarefa em ${esc(group.label)}">+ Nova tarefa</button>`:''}</section>`).join('')}</div>`;
 }
 function calendarContent(rows){
  const field=config.calendar_date_field;
  const today=local(new Date()).slice(0,10);
  const year=Number(month.slice(0,4)), mon=Number(month.slice(5,7));
  const first=new Date(year,mon-1,1).getDay(), days=new Date(year,mon,0).getDate();
  const title=new Intl.DateTimeFormat('pt-BR',{month:'long',year:'numeric'}).format(new Date(year,mon-1,1));
  const dateName=quickView==='today'?'Prazo ou execução hoje':field==='due_at'?'Prazo de entrega':field==='execute_at'?'Execução':properties.find(p=>p.id===field)?.name||'Data';
  const byDay=new Map();
  const undated=[];
  for(const row of rows){
   const value=quickView==='today'?(local(row.due_at).startsWith(today)?row.due_at:row.execution?.execute_at):viewValue(row,field);
   const day=local(value).slice(0,10);
   if(!day){undated.push(row);continue;}
   if(!day.startsWith(month))continue;
   if(!byDay.has(day))byDay.set(day,[]);
   byDay.get(day).push({row,time:local(value).slice(11,16)});
  }
  const visibleStatus=visibleTaskColumns(config,properties).some(([id])=>id==='status');
  const create=!readOnly&&field!=='execute_at'&&quickView!=='today';
  const dayCells=Array.from({length:days},(_,i)=>{
   const day=month+'-'+String(i+1).padStart(2,'0');
   return `<div class="wk-day"><div class="wk-day-heading"><time datetime="${day}" ${day===today?'aria-current="date"':''}>${i+1}</time>${create?`<button type="button" class="wk-day-add" data-action="new-on-date" data-day="${day}" aria-label="Nova tarefa em ${i+1} de ${esc(title)}">+</button>`:''}</div>${(byDay.get(day)||[]).map(({row,time})=>`<button type="button" class="wk-day-task" data-open="${esc(row.id)}" aria-label="${esc(row.title)}"><span class="wk-day-task-title">${icon('document')}<span>${esc(row.title)}</span>${time?`<time>${esc(time)}</time>`:''}</span>${visibleStatus?`<span class="wk-day-task-details"><span class="wk-status" data-task-status="${esc(row.status)}">${esc(STATUS[row.status]||row.status)}</span></span>`:''}</button>`).join('')}</div>`;
  }).join('');
  return `<div class="wk-calendar-head"><strong data-month="${month}">${esc(title)}</strong>${undated.length?`<details class="wk-calendar-undated"><summary aria-label="Tarefas sem data: ${undated.length}">Sem data (${undated.length})</summary><div><strong>Tarefas sem data: ${undated.length}</strong><ul>${undated.map(x=>`<li>${columnCell(x,'title')}${create?dateCell(x,properties.find(p=>p.id===field)):''}</li>`).join('')}</ul></div></details>`:''}<span class="wk-calendar-field">${esc(dateName)}</span><button type="button" data-action="prev-month" aria-label="Mês anterior">‹</button><button type="button" data-action="calendar-today">Hoje</button><button type="button" data-action="next-month" aria-label="Próximo mês">›</button></div><p class="wk-calendar-hint">Deslize para ver todos os dias.</p><div class="wk-calendar-scroll"><div class="wk-calendar">${['Dom','Seg','Ter','Qua','Qui','Sex','Sáb'].map(day=>`<b>${day}</b>`).join('')}${'<div class="wk-day wk-day-empty"></div>'.repeat(first)}${dayCells}${'<div class="wk-day wk-day-empty"></div>'.repeat((7-(first+days)%7)%7)}</div></div>`;
 }
 function columnIcon(field){
  const prop=properties.find(p=>p.id===field);
  if(field==='title')return '<span class="wk-text-icon" aria-hidden="true">Aa</span>';
  return icon(({project_id:'folder',assignee_profile_id:'group',status:'check',priority:'sort',due_at:'calendar',execute_at:'bolt'})[field]||({checkbox:'check',date:'calendar',select:'down',multi_select:'list',number:'sort'})[prop?.type]||'menu');
 }
 function content(xs){
  if(layout==='calendar')return calendarContent(xs);
  if(layout==='board'&&(xs.length||!items.length||groupOptions(groupField()).length))return boardContent(xs);
  if(!xs.length)return `<div class="wk-empty"><strong>${items.length?'Nenhuma tarefa encontrada':'Nenhuma tarefa ainda'}</strong><p>${items.length?'Ajuste a busca ou os filtros.':''}</p>${!readOnly&&!items.length?'<button class="wk-primary" data-action="new">Criar tarefa</button>':''}</div>`;
  const columns=visibleTaskColumns(config,properties);
  const create=readOnly?'':`<button type="button" class="wk-insert-row" data-action="new-row" aria-label="Adicionar tarefa à visualização">${icon('plus')} Nova tarefa</button>`;
  if(layout==='list')return `<ul class="wk-task-list" aria-label="Tarefas">${xs.map(x=>`<li>${columnCell(x,'title')}<div class="wk-list-properties">${columns.filter(([key])=>key!=='title').map(([key,name])=>`<div><span class="sr-only">${esc(name)}</span>${columnCell(x,key)}</div>`).join('')}</div></li>`).join('')}</ul>${create}`;
  return `<div class="wk-table-wrap"><table class="wk-table"><thead><tr>${columns.map(([key,name])=>`<th scope="col" data-column="${esc(key)}"><span>${columnIcon(key)}${esc(name)}</span></th>`).join('')}</tr></thead><tbody>${xs.map(x=>`<tr>${columns.map(([key])=>`<td data-column="${esc(key)}">${columnCell(x,key)}</td>`).join('')}</tr>`).join('')}</tbody></table>${create}</div>`;
 }
 function newTaskInView(overrides={}){
  const values={}, custom={};
  for(const filter of currentConfig().filters){
   const {field,value}=filter;
   if(filter.operator!=='equals'||value==null)continue;
   if(field==='project_id'&&project(value))values.project_id=value;
   if(field==='status'&&['todo','in_progress','waiting'].includes(value))values.status=value;
   if(field==='priority'&&Object.hasOwn(PRIORITY,value))values.priority=value;
   if(field==='assignee_profile_id'&&typeof value==='string'){
    const key=value.startsWith('user:')||value.startsWith('agent:')?value:'agent:'+value;
    if(propertyOptions(field).some(option=>option.value===key))Object.assign(values,groupChanges(field,groupKey(key)));
   }
   const prop=properties.find(p=>p.id===field);
   if(prop?.type==='select'&&list(prop.options).includes(value))custom[field]=value;
   if(prop?.type==='checkbox'&&typeof value==='boolean')custom[field]=value;
   if(prop?.type==='number'&&typeof value==='number')custom[field]=value;
  }
  const {properties:newProperties,...fields}=overrides;
  const taskProperties={...custom,...newProperties};
  openCreate({...values,...fields,...(Object.keys(taskProperties).length?{properties:taskProperties}:{})});
 }
 function viewFields(){
  return [...taskColumns,['created_at','Criação'],['updated_at','Última edição'],...properties.map(p=>[p.id,p.name])];
 }
 function dateFields(){
  return [['due_at','Prazo de entrega'],['execute_at','Execução'],...properties.filter(p=>p.type==='date').map(p=>[p.id,p.name])];
 }
 function groupFields(){
  const fields=['status','priority','project_id','assignee_profile_id',...properties.filter(p=>['select','checkbox'].includes(p.type)).map(p=>p.id)];
  if(config.group_by&&!fields.includes(config.group_by))fields.push(config.group_by);
  return viewFields().filter(([id])=>fields.includes(id));
 }
 function fieldOptions(fields,selected){
  return fields.map(([id,name])=>option(id,name,selected)).join('');
 }
 function viewSettingsMarkup(){
  const order=Array.from({length:3},(_,i)=>{
   const suffix=i?':'+i:'';
   return `<div class="wk-sort-row"><label>${i===0?'Ordenar por':'Depois por'}<select name="sort_field${suffix}">${option('','Sem ordenação',draft['sort_field'+suffix])}${fieldOptions(viewFields(),draft['sort_field'+suffix])}</select></label><label>Direção<select name="sort_direction${suffix}">${option('asc','Crescente',draft['sort_direction'+suffix])}${option('desc','Decrescente',draft['sort_direction'+suffix])}</select></label></div>`;
  }).join('');
  return `<fieldset><legend>Ordenação</legend>${order}</fieldset><label>Agrupar quadro por<select name="group_by">${fieldOptions(groupFields(),draft.group_by)}</select></label><label>Data do calendário<select name="calendar_date_field">${fieldOptions(dateFields(),draft.calendar_date_field)}</select></label><fieldset><legend>Propriedades visíveis</legend>${[...taskColumns,...properties.map(p=>[p.id,p.name])].filter(([key])=>key!=='title').map(([id,name])=>`<label class="wk-check"><input type="checkbox" name="column:${esc(id)}" ${draft.columns.includes(id)?'checked':''}> ${esc(name)}</label>`).join('')}</fieldset>`;
 }
 const staleViewMessage='Outra pessoa alterou esta visualização. Marque “Salvar como nova visualização” para guardar suas alterações, ou feche e abra a versão atual.';
 const ruleOperators=[['equals','É igual a'],['not_equals','É diferente de'],['contains','Contém']];
 function filterRuleMarkup(){
  const field=draft.rule_field, prop=properties.find(p=>p.id===field);
  const choices=prop?.type==='checkbox'?[['true','Sim'],['false','Não']]:prop?.options?.length?prop.options.map(value=>[value,value]):propertyOptions(field).map(({value,label})=>[value,label]);
  const control=draft.rule_operator==='contains'?`<input name="rule_value" value="${esc(draft.rule_value)}" maxlength="1500">`
   :choices.length?`<select name="rule_value">${choices.some(([value])=>value==='')?'':option('','Sem valor',draft.rule_value)}${fieldOptions(choices,draft.rule_value)}</select>`
   :`<input name="rule_value" value="${esc(draft.rule_value)}" ${prop?.type==='number'?'type="number" step="any"':'maxlength="1500"'}>`;
  return `<label>Propriedade<select name="rule_field">${fieldOptions(viewFields(),field)}</select></label><label>Condição<select name="rule_operator">${fieldOptions(ruleOperators,draft.rule_operator)}</select></label><label>Valor${control}</label>`;
 }
 function ruleLabel(rule){
  const field=viewFields().find(([id])=>id===rule.field)?.[1]||rule.field;
  const operator=ruleOperators.find(([id])=>id===rule.operator)?.[1]||'';
  const prop=properties.find(p=>p.id===rule.field);
  const selected=propertyOptions(rule.field).find(({value})=>value===rule.value)?.label;
  const value=rule.value==null||rule.value===''?'Sem valor':selected||(prop?.type==='checkbox'&&typeof rule.value==='boolean'?(rule.value?'Sim':'Não'):String(rule.value));
  return `${field} ${operator.toLocaleLowerCase('pt-BR')} ${value}`;
 }
 function openWorkDialog(kind,values){
  if(busy)return;
  if(dialog==='task')rememberPage();
  openRequest++;openedExistingTask=false;
  autoEntry=null;origin={};pending=null;executionKey=null;conflictVersion=null;
  completionTask='';historyOpen=false;expanded=false;
  dialog=kind;draft=values;error='';render();
  host.querySelector('.wk-form-body input, .wk-form-body select')?.focus();
 }
 function openRule(index){
  const rule=config.filters[index];
  if(!rule&&currentConfig().filters.length>=20){notice='Esta visualização comporta até 20 filtros.';render();return;}
  openWorkDialog('filter-rule',{ruleIndex:index,rule_field:rule?.field||'title',rule_operator:rule?.operator||'contains',rule_value:String(rule?.value??'')});
 }
 function applyRule(){
  const field=draft.rule_field, operator=draft.rule_operator, raw=draft.rule_value;
  const prop=properties.find(p=>p.id===field);
  const value=raw===''?null:operator!=='contains'&&prop?.type==='checkbox'?raw==='true':operator!=='contains'&&prop?.type==='number'?Number(raw):raw;
  const next={field,operator,value};
  if(draft.ruleIndex>=0)config.filters.splice(draft.ruleIndex,1,next);
  else config.filters.push(next);
 }
 function selectSavedView(id){
  const view=views.find(x=>String(x.id)===id);
  if(!view&&!id&&selectedView){
   ({layout,config,projectFilter,statusFilter,personFilter,priorityFilter}=baseView);
   selectedView='';quickView=baseView.quickView;storeView('');return;
  }
  if(!view)return;
  if(!selectedView)baseView={layout,config,projectFilter,statusFilter,personFilter,priorityFilter,quickView};
  selectedView=id;layout=view.layout||'table';config=normalizeViewConfig(view.config);
  const take=field=>{
   const index=config.filters.findIndex(rule=>rule.field===field&&rule.operator==='equals'&&(typeof rule.value==='string'&&rule.value));
   if(index<0)return '';
   const rule=config.filters[index];
   config.filters=[...config.filters.slice(0,index),...config.filters.slice(index+1)];
   return rule.value;
  };
  quickView=take('quick_view');
  projectFilter=take('project_id');statusFilter=take('status');personFilter=take('assignee_profile_id');priorityFilter=take('priority');
  if(personFilter.startsWith('agent:'))personFilter=personFilter.slice(6);
  if(quickView==='today')month=local(new Date()).slice(0,7);
  storeView(id);
 }
 function selectLayout(next){
  if(selectedView)selectSavedView('');
  layout=next;
 }
 function viewTabs(){
  return [...viewLayouts.map(([key,name])=>({attr:`data-layout="${key}"`,type:key,name,active:!selectedView&&layout===key})),...views.map(view=>({attr:`data-view="${esc(view.id)}"`,type:view.layout,name:view.name,active:String(view.id)===selectedView}))];
 }
 function viewTabsMarkup(){
  return viewTabs().map(({attr,type,name,active})=>`<button type="button" role="tab" aria-controls="${panelId}" aria-selected="${active}" tabindex="${active?'0':'-1'}" ${attr} title="${esc(name)}">${icon(type)}<span>${esc(name)}</span></button>`).join('');
 }
 function filterMarkup(){
  const active=[['projectFilter',projectFilter,project(projectFilter)?.name||'Projeto'],['statusFilter',statusFilter,STATUS[statusFilter]],['personFilter',personFilter,personFilter.startsWith('user:')?member(personFilter.slice(5))?.name||'Membro':person(personFilter.replace(/^agent:/,''))],['priorityFilter',priorityFilter,PRIORITY[priorityFilter]]].filter(([,v])=>v);
  const count=active.length+list(config.filters).length;
  const chip=(key,text,{removeOnly=false}={})=>`<button type="button" class="wk-filter-chip" data-remove-filter="${esc(key)}" aria-label="Remover filtro: ${esc(text)}">${removeOnly?'':esc(text)+' '}<span aria-hidden="true">×</span></button>`;
  return `<div class="wk-tools wk-search-row" ${searchOpen?'':'hidden'}><input name="search" type="search" placeholder="Buscar tarefas" aria-label="Buscar tarefas" value="${esc(search)}"></div><div class="wk-filters" id="wk-filter-panel" ${filtersOpen?'':'hidden'} aria-label="Filtros de tarefas"><label>Projeto<select name="projectFilter" aria-label="Filtrar projeto">${option('','Todos os projetos',projectFilter)}${projects.map(p=>option(p.id,p.name,projectFilter)).join('')}</select></label><label>Situação<select name="statusFilter" aria-label="Filtrar situação">${option('','Todas as situações',statusFilter)}${Object.entries(STATUS).map(([k,v])=>option(k,v,statusFilter)).join('')}</select></label><label>Responsável<select name="personFilter" aria-label="Filtrar responsável">${option('','Todos os responsáveis',personFilter)}<optgroup label="Pessoas">${list(members).map(m=>option('user:'+m.id,m.name,personFilter)).join('')}</optgroup><optgroup label="Agentes">${list(profiles).map(p=>option(p.id||p.profile,p.name||p.display_name||p.profile,personFilter)).join('')}</optgroup></select></label><label>Prioridade<select name="priorityFilter" aria-label="Filtrar prioridade">${option('','Todas as prioridades',priorityFilter)}${Object.entries(PRIORITY).map(([k,v])=>option(k,v,priorityFilter)).join('')}</select></label><button type="button" class="wk-add-rule" data-action="add-filter">+ Filtrar por propriedade</button></div>${count?`<div class="wk-active-filters" aria-label="Filtros ativos">${active.map(([key,,name])=>chip(key,name)).join('')}${config.filters.map((rule,i)=>`<span class="wk-rule-chip"><button type="button" data-rule-edit="${i}">${esc(ruleLabel(rule))}</button>${chip('custom:'+i,ruleLabel(rule),{removeOnly:true})}</span>`).join('')}<button type="button" data-action="clear-filters">Limpar filtros</button></div>`:''}`;
 }
 function toolbarMarkup(){
  const filters=[projectFilter,statusFilter,personFilter,priorityFilter].filter(Boolean).length+config.filters.length;
  return `<div class="wk-toolbar">
   <div role="tablist" aria-label="Visualizações de tarefas" class="wk-tabs">${viewTabsMarkup()}</div>
   <div class="wk-toolbar-actions">
    <button type="button" data-action="toggle-filters" aria-expanded="${filtersOpen}" aria-controls="wk-filter-panel" aria-label="Filtros" title="Filtros" class="${filters?'wk-active-tool':''}">${icon('filter')}${filters?`<b aria-hidden="true">${filters}</b>`:''}</button>
    <button type="button" data-action="view-sort" aria-label="Ordenar" title="Ordenar" class="${config.sort.length?'wk-active-tool':''}">${icon('sort')}</button>
    <button type="button" data-action="toggle-search" aria-expanded="${searchOpen}" aria-label="Buscar" title="Buscar" class="${search?'wk-active-tool':''}">${icon('search')}</button>
    <button type="button" data-action="view-settings" aria-label="Configurar" title="Configurar visualização">${icon('sliders')}</button>
    <details class="wk-view-menu"><summary aria-label="Mais opções da visualização" title="Mais opções da visualização">${icon('more')}</summary><div>
     <button type="button" data-action="refresh">${icon('refresh')} Atualizar tarefas</button>
     ${readOnly?'':`<button type="button" data-action="projects">${icon('folder')} Projetos</button><button type="button" data-action="properties">${icon('sliders')} Propriedades</button><button type="button" data-action="save-view">${icon('copy')} Salvar visualização</button>`}
    </div></details>
    ${readOnly?'':`<div class="wk-new-actions"><button type="button" class="wk-primary" data-action="new">Nova tarefa</button><details class="wk-view-menu wk-create-menu"><summary aria-label="Opções de criação" title="Opções de criação">${icon('down')}</summary><div><button type="button" data-action="create-view">${icon('plus')} Nova visualização</button><button type="button" data-action="projects">${icon('folder')} Novo projeto</button></div></details></div>`}
   </div>
  </div>`;
 }
 function recoveryMarkup(){if(readOnly)return '';const drafts=autosave.entries().filter(e=>autosave.hasPending(e)&&(e.key.startsWith('new:')&&!e.form.id||e.form.id===e.key&&!!item(e.key)));if(!drafts.length)return '';return `<section class="wk-recovered" aria-label="Rascunhos de tarefas"><strong>Rascunhos de tarefas</strong>${drafts.map(e=>`<button type="button" data-recover-task="${esc(e.key)}">${esc(e.form.title?.trim()||'Sem título')}</button>`).join('')}</section>`;}
 let workScroll=null;
 function viewTabKey(el){return el?.dataset.view?'view:'+el.dataset.view:el?.dataset.layout?'layout:'+el.dataset.layout:null;}
 function revealActiveViewTab(){
  const tabs=host.querySelector('.wk-tabs'),active=tabs?.querySelector('[aria-selected=true]');
  if(!active)return;
  const button=active.getBoundingClientRect(),rail=tabs.getBoundingClientRect();
  if(button.left<rail.left)tabs.scrollLeft-=rail.left-button.left+2;
  else if(button.right>rail.right)tabs.scrollLeft+=button.right-rail.right+2;
 }
 function render(){if(disposed)return;const active=document.activeElement,completionFocus=active?.hasAttribute?.('data-completion-note'),completionStart=completionFocus?active.selectionStart:null,focus=host.contains(active)?active.name||active.dataset.action||viewTabKey(active)||(active.dataset.propertyField?'property:'+String(active.dataset.propertyTask||'draft')+':'+active.dataset.propertyField:active.dataset.dateOpen?'date:'+active.dataset.dateOpen:active.dataset.workDrag?'drag:'+active.dataset.workDrag:null)||(active.hasAttribute('data-quick-view')?'quick:'+active.dataset.quickView:null):null,start=active?.selectionStart;const selection=taskEditor?.getSelection?.();const keepEditor=editorDraft===draft&&dialog==='task'&&editorHost;if(keepEditor)editorHost.remove();else releaseEditor();const deliveryFocus=deliveriesPanel.contains(active)?active:null,deliverySelection=deliveryFocus?.selectionStart;deliveriesPanel.detach();const detailStates=keepEditor?[...host.querySelectorAll('details[data-wk-detail]')].map(el=>[el.dataset.wkDetail,el.open]):[];const scroll=dialog==='task'&&!keepEditor?0:host.querySelector('.wk-form-body')?.scrollTop||0;const xs=filtered(),oldList=host.querySelector('.wk:not([hidden])'),scroller=document.scrollingElement;
  const scrollable='.wk-table-wrap,.wk-board,.wk-calendar-scroll';
  if(oldList){
   const container=oldList.querySelector(scrollable);
   workScroll={top:scroller?.scrollTop||0,container:container?.classList[0],left:container?.scrollLeft||0};
  }
  host.innerHTML=`${workspaceOpen?'':expanded&&dialog==='task'?'<section class="wk" hidden></section>':`<section class="wk"><p class="sr-only" aria-live="polite" data-work-announcement></p><header class="wk-heading"><div><h1>Tarefas</h1><p>${items.length} ${items.length===1?'tarefa':'tarefas'}${shared?' · Compartilhado com sua organização':''}</p></div></header>${recoveryMarkup()}${toolbarMarkup()}<select class="wk-view-select" ${views.length?'':'hidden'} name="selectedView" aria-label="Visualização salva">${option('','Visualizações salvas',selectedView)}${views.map(v=>option(v.id,v.name,selectedView)).join('')}</select><div class="wk-quick-views" role="group" aria-label="Atalhos de tarefas">${[['today','Hoje'],['mine','Minhas tarefas'],['review','Para revisar']].map(([key,name])=>`<button type="button" data-quick-view="${key}" aria-pressed="${quickView===key}" ${key==='mine'?'title="Sob sua responsabilidade" aria-description="Sob sua responsabilidade"':''}><span>${name}</span><b>${items.filter(x=>quickMatch(x,key)).length}</b></button>`).join('')}</div>${filterMarkup()}${error&&!dialog?`<div class="wk-alert" role="alert">${esc(error)}</div>`:''}${notice?`<div class="wk-notice" role="status">${esc(notice)}</div>`:''}<div role="tabpanel" id="${panelId}" aria-label="${esc(viewTabs().find(tab=>tab.active)?.name||'Tarefas')}">${loading?'<div class="wk-empty" role="status">Carregando tarefas…</div>':content(xs)}</div></section>`}${dialog?dialogHTML():''}`;const modal=host.querySelector('dialog.wk-overlay');if(modal&&!modal.open&&typeof modal.showModal==='function'){
   modal.addEventListener('cancel',event=>{event.preventDefault();if(!busy)close();});
   modal.showModal();
  }
  syncDialogLayout();revealActiveViewTab();const shownList=host.querySelector('.wk:not([hidden])');
  if(shownList&&workScroll){
   const container=shownList.querySelector(scrollable);
   if(container?.classList.contains(workScroll.container))container.scrollLeft=workScroll.left;
   if(scroller&&scroller.scrollTop!==workScroll.top)scroller.scrollTop=workScroll.top;
  }
  const body=host.querySelector('.wk-form-body');for(const [key,open] of detailStates){const detail=host.querySelector('details[data-wk-detail="'+key+'"]');if(detail)detail.open=open;}if(dialog==='task'){const placeholder=host.querySelector('[data-task-editor]');if(keepEditor&&placeholder){placeholder.replaceWith(editorHost);taskEditor?.setReadOnly?.(editorLocked());if(selection)taskEditor?.restoreSelection?.(selection);}else mountEditor();deliveriesPanel.sync(draft?.id,{comments:host.querySelector('[data-work-comments]'),content:host.querySelector('[data-work-delivery-content]'),history:host.querySelector('[data-work-delivery-history]')});}else deliveriesPanel.close();if(deliveryFocus?.isConnected){deliveryFocus.focus({preventScroll:true});if(typeof deliverySelection==='number')deliveryFocus.setSelectionRange?.(deliverySelection,deliverySelection);}if(completionFocus&&completionTask===draft?.id){const note=host.querySelector('[data-completion-note]');note?.focus({preventScroll:true});if(typeof completionStart==='number')note?.setSelectionRange(completionStart,completionStart);}resizeTitle();if(dialog==='task'&&autoEntry)updateAutoStatus(autoEntry,autosave.storageError);
  if(active?.id==='wk-task-panel')host.querySelector('.wk-dialog')?.focus({preventScroll:true});
  else if(active?.dataset?.open&&oldList?.contains(active))taskTrigger(active.dataset.open)?.focus({preventScroll:true});
  if(focus){const el=[...host.querySelectorAll('input,textarea,select,button')].find(x=>(x.name||x.dataset.action||viewTabKey(x)||(x.dataset.propertyField?'property:'+String(x.dataset.propertyTask||'draft')+':'+x.dataset.propertyField:x.dataset.dateOpen?'date:'+x.dataset.dateOpen:x.dataset.workDrag?'drag:'+x.dataset.workDrag:null)||(x.hasAttribute('data-quick-view')?'quick:'+x.dataset.quickView:null))===focus);if(el){el.focus({preventScroll:true});if(typeof start==='number'&&el.setSelectionRange)try{el.setSelectionRange(start,start);}catch{}}}if(body)body.scrollTop=scroll;onContextChange();}
 function field(p){const value=draft.properties?.[p.id],n=`prop:${p.id}`,disabled=readOnly||busy?'disabled':'';
  if(p.type==='date')return renderWorkDateField({name:n,label:p.name,value:local(value),disabled:readOnly||busy});
  const shown=Array.isArray(value)?value.join(', '):p.type==='checkbox'?(value?'☑ Sim':'☐ Não'):String(value??'Definir valor');
  let mirror=p.type==='checkbox'?`<input hidden type="checkbox" name="${esc(n)}" ${value?'checked':''}>`:p.type==='select'||p.type==='multi_select'?`<select hidden name="${esc(n)}" ${p.type==='multi_select'?'multiple':''}>${p.type==='select'?option('','Sem seleção',value):''}${list(p.options).map(o=>`<option value="${esc(o)}" ${(Array.isArray(value)?value.includes(o):value===o)?'selected':''}>${esc(o)}</option>`).join('')}</select>`:`<input hidden name="${esc(n)}" type="${p.type==='number'?'number':'text'}" value="${esc(String(value??''))}">`;
  return propertyRow(esc(p.name),p.type==='checkbox'?'check':'document',`<div class="wk-select-property">${mirror}<button type="button" data-property-field="${esc(n)}" data-property-draft="true" aria-haspopup="dialog" aria-expanded="false" ${disabled}>${esc(shown)}</button></div>`);
 }

 function editorLocked(){return readOnly||busy||['pending','queued','running','waiting_for_approval','stopping','unknown'].includes(item(draft?.id)?.execution?.state);}
 function releaseEditor(){editorEpoch++;taskEditor?.destroy();editorFiles?.dispose();editorFiles=null;taskEditor=null;editorHost=null;editorDraft=null;}
 function mountEditor(){const target=host.querySelector('[data-task-editor]');if(!target)return;editorHost=target;editorDraft=draft;const version=++editorEpoch;loadEditor().then(({mountTaskEditor})=>{if(disposed||version!==editorEpoch||editorDraft!==draft||!target.isConnected)return;target.replaceChildren();editorFiles=draft.id?mountWorkTaskFiles({request,requestFile,taskId:draft.id}):null;const editorEntry=autoEntry,editorForm=draft;const linkedViews={list:()=>views.map(v=>({id:v.id,name:v.name,layout:v.layout})),properties:()=>properties.map(p=>({id:p.id,name:p.name,type:p.type})),projectName:id=>project(id)?.name,assigneeName:row=>taskPerson(row),rows:async(blockId,options={})=>{await Promise.resolve();if(disposed||draft!==editorForm||autoEntry!==editorEntry||dialog!=='task')throw Error('A tarefa mudou.');const limit=options.limit??20,offset=options.offset??0;if(!/^[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(String(blockId))||!Number.isInteger(limit)||limit<1||limit>50||!Number.isInteger(offset)||offset<0||offset>100000)throw Error('Não foi possível abrir esta visualização.');if(!readOnly&&!await flushCurrent())throw Error('Aguarde o salvamento da tarefa para abrir a visualização.');const taskId=editorForm.id;if(disposed||draft!==editorForm||autoEntry!==editorEntry||dialog!=='task'||!taskId)throw Error('A tarefa mudou.');const result=await request('/'+encodeURIComponent(taskId)+'/blocks/'+encodeURIComponent(blockId)+'/rows?limit='+limit+'&offset='+offset);if(disposed||draft!==editorForm||autoEntry!==editorEntry||dialog!=='task'||editorForm.id!==taskId)throw Error('A tarefa mudou.');return result;},open:id=>{if(!disposed&&draft===editorForm&&autoEntry===editorEntry&&dialog==='task')void openItem(id);}};taskEditor=mountTaskEditor(target,{files:editorFiles,linkedViews,document:draft.document,description:draft.description||'',readOnly:editorLocked(),onChange:(doc,plain)=>{if(editorDraft!==draft||editorLocked())return;draft.document=doc;draft.description=plain.slice(0,8000);markTaskDirty();const mirror=host.querySelector('[name=description]');if(mirror)mirror.value=draft.description;}});}).catch(()=>{if(version===editorEpoch&&!disposed){target.innerHTML='<p role="alert">Não foi possível abrir o editor. Reabra a tarefa para tentar novamente.</p>';}});}
 function descendants(id){const ids=new Set([id]);let changed=true;while(changed){changed=false;for(const x of items)if(x.parent_id&&ids.has(x.parent_id)&&!ids.has(x.id)){ids.add(x.id);changed=true;}}return ids;}
 function propertyRow(name,symbol,control){return `<label class="wk-property-row"><span class="wk-property-name">${icon(symbol)}${name}</span>${control}</label>`;}
 function taskPage(x,d,locked){
  const children=draft.id?items.filter(y=>y.parent_id===draft.id):[],parent=item(draft.parent_id),excluded=descendants(draft.id);
  const active=['pending','queued','running','waiting_for_approval','stopping','unknown'].includes(x?.execution?.state);
  const rows=propertyRow('Responsável','group',selectProperty('assignee_profile_id',`${option('','Pessoa',draft.assignee_profile_id)}${list(profiles).map(p=>option(p.id||p.profile,p.name||p.display_name||p.profile,draft.assignee_profile_id)).join('')}`,draft.assignee_profile_id,locked,esc(taskPerson(draft))).replace('</select>',`</select><input type="hidden" name="assignee_user_id" value="${esc(String(draft.assignee_user_id||''))}">`))
   +propertyRow('Situação','check',selectProperty('status',`${Object.entries(STATUS).map(([k,v])=>option(k,v,draft.status)).join('')}`,draft.status,locked,`<span class="wk-status" data-task-status="${esc(draft.status)}">${esc(STATUS[draft.status])}</span>`))
   +propertyRow('Projeto','folder',selectProperty('project_id',`${option('','Sem projeto',draft.project_id)}${projects.map(p=>option(p.id,p.name,draft.project_id)).join('')}`,draft.project_id,d,esc(project(draft.project_id)?.name||'Sem projeto')))
   +propertyRow('Prioridade','bolt',selectProperty('priority',`${Object.entries(PRIORITY).map(([k,v])=>option(k,v,draft.priority)).join('')}`,draft.priority,d,esc(PRIORITY[draft.priority]||'Normal')))
   +renderWorkDateField({name:'due_at',label:'Prazo',value:draft.due_at,disabled:readOnly||busy});
  const secondary=propertyRow('Tarefa principal','document',selectProperty('parent_id',`${option('','Sem tarefa principal',draft.parent_id)}${items.filter(y=>!excluded.has(y.id)).map(y=>option(y.id,y.title,draft.parent_id)).join('')}`,draft.parent_id,locked,esc(item(draft.parent_id)?.title||'Sem tarefa principal')))+properties.map(field).join('');
  const state=x?.execution?.state||'unscheduled',agent=!!draft.assignee_profile_id,canStart=(!active||state==='pending')&&!['completed','cancelled'].includes(draft.status);
  const delivered=deliveryStates.get(draft.id),waitingForDeliveries=!!x&&delivered===undefined,deliveryCheckFailed=!!x&&delivered===null,terminal=['completed','cancelled'].includes(x?.status)||['completed','cancelled'].includes(draft.status);
  const schedule=renderWorkDateField({name:'execute_at',label:'Início da execução',value:draft.execute_at,disabled:readOnly||busy});
  const execution=`<section class="wk-execution-panel" aria-label="Execução da tarefa"><span class="wk-property-name">${icon('bolt')}Execução</span><div class="wk-execution-value">${waitingForDeliveries?`<span>${esc(executionLabel(x?.execution))}${state==='pending'&&x?.execution?.execute_at?' · '+esc(label(x.execution.execute_at)):''} · Verificando entregas…</span>`:deliveryCheckFailed?'<span>Atualize as entregas para verificar a execução.</span>':terminal?`<span>${(x?.status==='completed'||draft.status==='completed')?'Tarefa concluída':'Tarefa cancelada'}</span>`:!readOnly&&agent?`<details data-wk-detail="execution-menu"><summary>${delivered&&x?.execution?.error!=='member_access_revoked'?'Entrega disponível para revisão':esc(executionLabel(x?.execution))}${state==='pending'&&x?.execution?.execute_at?' · '+esc(label(x.execution.execute_at)):''}</summary><div class="wk-execution">${canStart?(delivered?`<details data-wk-detail="rerun"><summary>Executar novamente</summary><div class="wk-schedule-content"><button type="button" data-action="run_now" ${d}>Executar novamente</button><details class="wk-schedule" data-wk-detail="schedule"><summary>Agendar nova execução</summary><div class="wk-schedule-content">${schedule}<button type="button" data-action="schedule" ${d}>Confirmar agendamento</button></div></details></div></details>`:`<button type="button" class="wk-execute-now" data-action="run_now" ${d}>Executar agora</button><details class="wk-schedule" data-wk-detail="schedule"><summary>Agendar</summary><div class="wk-schedule-content">${schedule}<button type="button" data-action="schedule" ${d}>Confirmar agendamento</button></div></details>`):'<span class="wk-form-note">Uma nova execução não está disponível neste estado.</span>'}${x&&active?`<button type="button" data-action="cancel" ${d}>Cancelar execução</button>`:''}</div></details>`:`<span>${delivered&&x?.execution?.error!=='member_access_revoked'?'Entrega disponível para revisão':esc(executionLabel(x?.execution))}${state==='pending'&&x?.execution?.execute_at?' · '+esc(label(x.execution.execute_at)):''}</span>`}</div></section>`;

  const subtasks=children.length?`<details class="wk-subtasks" data-wk-detail="subtasks"><summary>Subtarefas · ${children.length}</summary><div class="wk-subtask-list">${children.map(c=>`<button type="button" data-open="${esc(c.id)}">${icon('document')}<span class="wk-subtask-name">${esc(c.title)}</span><span class="wk-status" data-task-status="${esc(c.status)}">${esc(STATUS[c.status]||c.status)}</span><small>${esc(taskPerson(c))} · ${esc(label(c.due_at))}</small></button>`).join('')}</div></details>`:'';
  return `${draft.parent_id?`<button type="button" class="wk-parent-link" data-open="${esc(draft.parent_id)}">← ${esc(parent?.title||'Tarefa principal')}</button>`:''}<label class="wk-page-title"><span class="sr-only">Título</span><textarea name="title" aria-label="Título" placeholder="Sem título" rows="1" required maxlength="160" ${locked}>${esc(draft.title)}</textarea></label><section class="wk-page-properties" aria-label="Propriedades da tarefa">${rows}${propertyRow('Entrega esperada','document',`<textarea name="expected_delivery" rows="1" placeholder="Definir entrega" ${locked}>${esc(draft.expected_delivery||'')}</textarea>`)}<details class="wk-more-properties" data-wk-detail="properties" ${draft.parent_id?'open':''}><summary>Mais propriedades${properties.length?' · '+properties.length:''}</summary>${secondary}</details>${execution}${subtasks}</section>${draft.id?'<div data-work-comments></div>':''}<section class="wk-page-content ${delivered?'has-delivery':''}" aria-label="Conteúdo da tarefa"><h3 class="sr-only">Conteúdo</h3><textarea name="description" hidden aria-hidden="true">${esc(draft.description||'')}</textarea><div data-task-editor><p role="status">Abrindo editor…</p></div>${draft.id?'<div data-work-delivery-content></div>':''}</section>`;

 }
 function completionPanel(){if(!completionTask||completionTask!==draft?.id)return '';const state=completionDrafts.get(completionTask);if(!state)return '';return `<div class="wk-completion-backdrop"><section class="wk-completion-panel" role="dialog" aria-modal="true" aria-labelledby="wk-completion-title"><header><h3 id="wk-completion-title">Registrar conclusão</h3><button type="button" data-action="completion-close" aria-label="Fechar">✕</button></header><p>Descreva o resultado desta tarefa para concluí-la.</p><label>Resultado<textarea data-completion-note rows="4" maxlength="8000" placeholder="O que foi realizado?" ${state.busy||state.attempt?'disabled':''}>${esc(state.note)}</textarea></label>${state.error?`<p class="wk-completion-error" role="alert">${esc(state.error)}</p>`:''}<div class="wk-completion-actions"><button type="button" data-action="completion-close">Cancelar</button><button type="button" class="wk-primary" data-action="completion-confirm" ${state.busy?'disabled':''}>${state.busy?'Concluindo…':state.attempt?'Repetir conclusão anterior':'Concluir tarefa'}</button></div></section></div>`;}
 function openCompletion(){if(readOnly||disposed||dialog!=='task'||!draft?.id||editorLocked())return;const row=item(draft.id);if(!row||(['completed','cancelled'].includes(row.status)&&!completionDrafts.get(draft.id)?.attempt))return;historyOpen=false;completionTask=draft.id;if(!completionDrafts.has(completionTask))completionDrafts.set(completionTask,{note:'',busy:false,error:'',attempt:null});const menu=host.querySelector('.wk-page-menu');if(menu)menu.open=false;render();host.querySelector('[data-completion-note]')?.focus({preventScroll:true});const current=completionTask;queueMicrotask(()=>queueMicrotask(()=>{if(!disposed&&completionTask===current)host.querySelector('[data-completion-note]')?.focus({preventScroll:true});}));}
 async function confirmCompletion(){const id=completionTask,state=completionDrafts.get(id);if(!id||!state||state.busy||readOnly||disposed)return;const input=host.querySelector('[data-completion-note]');if(input&&!state.attempt)state.note=input.value;const note=state.note.trim();if(!state.attempt&&!note){state.error='Descreva o resultado antes de concluir.';render();host.querySelector('[data-completion-note]')?.focus({preventScroll:true});return;}if(!state.attempt&&note.length>8000){state.error='O resultado pode ter no máximo 8.000 caracteres.';render();return;}
  const entry=autoEntry,form=draft;state.busy=true;state.error='';render();try{if(!state.attempt){if(!await flushCurrent())throw Object.assign(Error('Conclua o salvamento da tarefa antes de registrar a conclusão.'),{local:true});if(disposed||entry!==autoEntry||form!==draft||completionTask!==id)return;state.attempt={body:{outcome:note,status:'completed',expected_revision:form.revision,idempotency_key:uid()},snapshot:structuredClone(taskValues(form))};}const attempt=state.attempt;completionBusyTasks.add(id);const result=await request('/'+encodeURIComponent(id),{method:'PATCH',body:attempt.body});if(disposed)return;const saved=result.item;if(!saved||saved.id!==id||!Number.isInteger(saved.revision))throw Error('A resposta não confirmou a conclusão.');items=[...items.filter(x=>x.id!==id),saved];if(saved.status!=='completed'||String(saved.outcome||'').trim()!==attempt.body.outcome){state.attempt=null;entry.state='conflict';entry.latest=saved;autosave.persist();if(autoEntry===entry&&dialog==='task'){completionTask='';await autosaveConflict(entry,saved);}return;}
   state.attempt=null;if(!rebaseAutoForm(entry,saved,attempt.snapshot)){entry.state='conflict';entry.latest=saved;autosave.persist();if(autoEntry===entry&&dialog==='task'){completionTask='';await autosaveConflict(entry,saved);}return;}entry.form.revision=saved.revision;entry.form._base=structuredClone({...saved,assignee_user_id:humanId(saved)});if(autosave.hasPending(entry))autosave.changed(entry);completionDrafts.delete(id);if(completionTask===id&&autoEntry===entry&&dialog==='task'){completionTask='';notice='Tarefa concluída.';render();}else if(!dialog)render();
  }catch(e){if(disposed)return;if([400,401,403,404,409,422].includes(e.status))state.attempt=null;if(e.status===401)onSessionExpired();else if(e.status===409){state.error='A tarefa mudou. Revise a versão atual antes de tentar novamente.';entry.state='conflict';entry.latest=null;autosave.persist();if(autoEntry===entry&&dialog==='task'){completionTask='';await autosaveConflict(entry,null);}}else state.error=e.local?e.message:state.attempt?'Não foi possível confirmar. Repita a conclusão anterior.':e.message||'Não foi possível concluir a tarefa.';
  }finally{completionBusyTasks.delete(id);state.busy=false;if(!disposed&&completionTask===id&&autoEntry===entry&&dialog==='task')render();}}
 function historyPanel(x){return `<aside class="wk-page-history" data-page-history ${historyOpen?'':'hidden'} aria-label="Histórico da tarefa"><header><h3>Histórico</h3><button type="button" data-action="history-close" aria-label="Fechar histórico">✕</button></header><div class="wk-history-body">${draft.outcome?`<section><h4>Resultado anterior</h4><p class="wk-history-text">${esc(draft.outcome)}</p></section>`:''}${x?.conversation_id?'<button type="button" data-action="source">Abrir conversa de origem</button>':''}${x?.execution?.conversation_id?'<button type="button" data-action="execution-source">Ver execução e resultado</button>':''}${x?.execution?.state&&x.execution.state!=='unscheduled'?`<p class="wk-form-note">Execução: ${esc(EXECUTION[x.execution.state]||x.execution.state)}</p>`:''}<div data-work-delivery-history></div></div></aside>`;}
 function dialogHTML(){const isTask=dialog==='task',x=isTask&&draft.id?item(draft.id):null,d=readOnly||busy?'disabled':'',locked=editorLocked()?'disabled':'';let body='';if(isTask){body=taskPage(x,d,locked);}
 else if(dialog==='projects')body=`<label>Projeto<select name="id">${option('','Novo projeto',draft.id)}${projects.map(p=>option(p.id,p.name,draft.id)).join('')}</select></label><label>Nome<input name="name" required value="${esc(draft.name||'')}"></label><label>Descrição<textarea name="description">${esc(draft.description||'')}</textarea></label><label>Situação<select name="status">${[['planned','Planejado'],['active','Ativo'],['completed','Concluído'],['archived','Arquivado']].map(([k,v])=>option(k,v,draft.status)).join('')}</select></label>${renderWorkDateField({name:'due_at',label:'Prazo do projeto',value:draft.due_at||''})}`;
 else if(dialog==='properties')body=`<label>Propriedade<select name="id">${option('','Nova propriedade',draft.id)}${properties.map(p=>option(p.id,p.name,draft.id)).join('')}</select></label><label>Nome<input name="name" required value="${esc(draft.name||'')}"></label><label>Tipo<select name="type">${Object.entries(TYPES).map(([k,v])=>option(k,v,draft.type)).join('')}</select></label><label>Opções <small>uma por linha, para seleção</small><textarea name="options">${esc(draft.options||'')}</textarea></label>`;
 else if(dialog==='view-settings')body=viewSettingsMarkup();
 else if(dialog==='filter-rule')body=filterRuleMarkup();
 else body=`<label>Nome da visualização<input name="name" required maxlength="160" value="${esc(draft.name||'')}"></label>${draft.id?'<label class="wk-check"><input type="checkbox" name="save_copy"> Salvar como nova visualização</label>':''}`;
 const expandLabel=expanded?'Sair da tela inteira':'Tela inteira';
 const title={task:x?'Página da tarefa':'Nova tarefa',projects:'Projetos',properties:'Propriedades','view-settings':'Configurar visualização','filter-rule':'Filtrar por propriedade','save-view':'Salvar visualização'}[dialog];return `<${isTask&&expanded?'dialog aria-labelledby="wk-dialog-title"':'div'} class="wk-overlay"><aside id="wk-task-panel" class="wk-drawer wk-dialog ${isTask?'wk-task-page':dialog==='projects'?'wk-project-page':''} ${isTask&&expanded?'wk-expanded':''}" tabindex="-1" ${isTask&&expanded?'':'role="dialog" aria-labelledby="wk-dialog-title"'}><div class="wk-drawer-top"><span${isTask?' class="wk-page-crumb" aria-hidden="true"':''}>${isTask?esc(draft.title||title):'TRABALHO'}</span><div class="wk-drawer-tools">${isTask&&!readOnly?`<span class="wk-save-status" data-autosave-status role="status"></span><button type="button" data-action="retry-autosave" hidden>Tentar novamente</button>`:''}${isTask?`<button type="button" data-action="expand-page" aria-pressed="${expanded}" aria-label="${expandLabel}" title="${expandLabel}">${icon(expanded?'collapse':'expand')}</button><details class="wk-page-menu" data-wk-detail="page-options"><summary aria-label="Opções da página" title="Opções da página">${icon('more')}</summary><div><button type="button" data-action="page-history">Histórico</button>${!readOnly&&x&&(completionDrafts.get(x.id)?.attempt||!['completed','cancelled'].includes(x.status)&&!x.outcome&&!x.result_id)?`<button type="button" data-action="completion-open" ${activeExecution(x)?'disabled':''}>${completionDrafts.get(x.id)?.attempt?'Retomar conclusão':'Registrar conclusão'}</button>`:''}${!readOnly?`<button type="button" data-action="new-subtask" ${!x||busy?'disabled':''}>Adicionar subtarefa</button>`:''}<button type="button" data-action="refresh-task-deliveries" ${!x?'disabled':''}>Atualizar</button><button type="button" data-action="help">Ajuda do Steve</button></div></details>`:''}${isTask?'':'<button type="button" data-action="help">Ajuda do Steve</button>'}<button type="button" data-action="close" aria-label="Fechar" title="Fechar">${isTask?icon('close'):'✕'}</button></div></div><h2 id="wk-dialog-title" ${isTask?'class="sr-only"':''}>${title}</h2>${error?`<div class="wk-alert" role="alert">${esc(error)}</div>`:''}${isTask&&conflictVersion?(conflictVersion._unavailable?'<div class="wk-conflict-actions"><button type="button" data-action="conflict-refresh">Tentar carregar versão atual</button></div>':'<div class="wk-conflict-actions"><button type="button" data-action="conflict-current">Usar versão atual</button><button type="button" data-action="conflict-draft">Revisar meu rascunho</button></div>'):''}<form class="wk-form"><div class="wk-form-body">${body}</div>${isTask?'':`<div class="wk-form-actions"><button type="button" class="wk-secondary" data-action="close" ${busy?'disabled':''}>Fechar</button><button class="wk-primary" type="submit" ${busy||conflictVersion?'disabled':''}>${busy?'Salvando…':'Salvar'}</button></div>`}</form>${isTask?historyPanel(x)+completionPanel():''}</aside></${isTask&&expanded?'dialog':'div'}>`;}
 function taskTrigger(id){return [...host.querySelectorAll('.wk [data-open]')].find(button=>button.dataset.open===String(id));}
 function close(){
  const closedId=draft?.id,linkedOrigin=workspaceTaskTrigger,restoreFocus=!isSidePeek()||host.querySelector('.wk-dialog')?.contains(document.activeElement);
  workspaceTaskTrigger=null;openRequest++;rememberPage();openedExistingTask=false;expanded=false;historyOpen=false;completionTask='';dialog='';draft=null;autoEntry=null;origin={};error='';pending=null;executionKey=null;conflictVersion=null;render();
  if(visible&&restoreFocus){
   const invoker=closedId?taskTrigger(closedId):host.querySelector('.wk-toolbar [data-action=new]');
   (workspaceOpen&&linkedOrigin?.isConnected?linkedOrigin:invoker||host.querySelector('.wk [data-action=toggle-search]'))?.focus({preventScroll:true});
  }
 }
 function rememberPage(){capture();if(dialog==='task'&&draft){if(autoEntry){autoEntry.form=draft;autoEntry.origin=origin;if(autosave.hasPending(autoEntry))autosave.changed(autoEntry);}pageDrafts.set(draft.id||autoEntry?.key||'new:'+String(draft.parent_id||''),{draft,origin,pending,executionKey,conflictVersion,autoEntry});}}
 function resumeUncertainOnOpen(entry){if(!entry||entry.state!=='error'||!entry.operation||!entry.uncertain||!entry.autoRetry||host.ownerDocument.defaultView.navigator?.onLine===false)return;queueMicrotask(()=>{if(!disposed&&dialog==='task'&&autoEntry===entry&&entry.state==='error')void autosave.flush(entry,{retry:true});});}
 function openRecovered(key){if(readOnly||disposed||busy)return;historyOpen=false;if(!key.startsWith('new:')){if(item(key))void openItem(key);return;}const entry=autosave.get(key);if(!entry||entry.form.id)return;openRequest++;rememberPage();openedExistingTask=false;autoEntry=entry;draft=entry.form;origin=entry.origin;pending=null;executionKey=null;conflictVersion=entry.state==='conflict'?(entry.latest||{_unavailable:true}):null;dialog='task';error='';render();if(entry.state==='dirty')autosave.changed(entry);resumeUncertainOnOpen(entry);}
 function openCreate(values={}){if(readOnly||disposed||busy)return;openRequest++;historyOpen=false;completionTask='';rememberPage();openedExistingTask=false;const explicit=(!values.parent_id&&!!values.project_id)||Object.keys(values).some(key=>!['parent_id','project_id'].includes(key));const slot=explicit?'new:explicit:'+uid():'new:'+String(values.parent_id||'');const cached=autosave.get(slot);const remembered=pageDrafts.get(slot)||(cached?{draft:cached.form,origin:cached.origin,pending:null,executionKey:null,conflictVersion:cached.latest||null,autoEntry:cached}:null);if(remembered){({draft,origin,pending,executionKey,conflictVersion,autoEntry}=remembered);if(autoEntry?.state==='conflict')conflictVersion=autoEntry.latest||{_unavailable:true};dialog='task';error='';render();if(autoEntry?.state==='dirty')autosave.changed(autoEntry);resumeUncertainOnOpen(autoEntry);return;}conflictVersion=null;dialog='task';draft={...blank(),assignee_user_id:actorId||null,...values,properties:{...(values.properties||{})}};origin={conversation_id:values.conversation_id,result_id:values.result_id};autoEntry=autosave.attach(slot,draft,origin);pending=null;executionKey=null;error='';render();if(draft.title.trim())markTaskDirty();host.querySelector('[name="title"]')?.focus();}
 let openRequest=0,openedExistingTask=false;
 function focusTask(){
  const panel=host.querySelector('.wk-dialog');
  const target=isSidePeek()?panel:(panel?.querySelector('[name=title]:not(:disabled)')||panel?.querySelector('[data-action=close]'));
  target?.focus({preventScroll:true});
 }
 async function openItem(id){
  if(!id||disposed||busy)return;
  const ticket=++openRequest;
  if(dialog==='task'&&String(draft?.id)===String(id)){focusTask();return;}
  const remembered=pageDrafts.get(id);
  let x=item(id);
  if(!remembered&&!x){
   const oldDraft=draft,oldDialog=dialog;
   try{
    const data=await request('/'+encodeURIComponent(id));
    if(disposed||busy||ticket!==openRequest||draft!==oldDraft||dialog!==oldDialog)return;
    x=data.item;
    if(!x)throw Error('Tarefa não encontrada.');
    if(!item(x.id))items.push(x);
   }catch(e){
    if(!disposed&&ticket===openRequest&&draft===oldDraft&&dialog===oldDialog){error=e.message;render();}
    return;
   }
  }
  rememberPage();openedExistingTask=true;historyOpen=false;completionTask='';dialog='task';error='';
  if(remembered)({draft,origin,pending,executionKey,conflictVersion,autoEntry}=remembered);
  else{
   const recovered=!readOnly?autosave.get(id):null;
   draft=recovered?recovered.form:draftItem(x);origin=recovered?recovered.origin:{};autoEntry=readOnly?null:autosave.attach(id,draft,origin);
   pending=null;executionKey=null;
  }
  conflictVersion=autoEntry?.state==='conflict'?autoEntry.latest||{_unavailable:true}:null;
  render();
  if(autoEntry?.state==='dirty')autosave.changed(autoEntry);
  resumeUncertainOnOpen(autoEntry);focusTask();
 }
 function currentConfig(){const filters=[...list(config.filters)];if(quickView)filters.push({field:'quick_view',operator:'equals',value:quickView});if(projectFilter)filters.push({field:'project_id',operator:'equals',value:projectFilter});if(statusFilter)filters.push({field:'status',operator:'equals',value:statusFilter});if(personFilter)filters.push({field:'assignee_profile_id',operator:'equals',value:personFilter});if(priorityFilter)filters.push({field:'priority',operator:'equals',value:priorityFilter});return {...config,filters};}
 function taskValues(form=draft){const base=form._base,props={...(form.properties||{})};for(const p of properties)if(p.type==='date'&&base?.property_values?.[p.id]&&local(base.property_values[p.id])===local(props[p.id]))props[p.id]=base.property_values[p.id];return {title:form.title.trim(),description:form.description||'',expected_delivery:form.expected_delivery||'',assignee_profile_id:form.assignee_profile_id||null,assignee_user_id:form.assignee_profile_id?null:form.assignee_user_id||null,status:form.status,project_id:form.project_id||null,priority:form.priority,due_at:base&&local(base.due_at)===form.due_at?base.due_at||null:iso(form.due_at),outcome:form.outcome||'',document:form.document||null,parent_id:form.parent_id||null,property_values:props};}
 function resolveConflict(useCurrent){capture();const latest=conflictVersion;if(!latest||latest._unavailable)return;const values=taskValues(),base=draft._base||{},edits={};for(const k of Object.keys(values)){const previous=base[k]??(k==='property_values'?{}:k==='priority'?'normal':['due_at','assignee_profile_id','assignee_user_id','project_id','parent_id','document'].includes(k)?null:'');if(!sameWorkValue(values[k],previous))edits[k]=values[k];}const executeAt=draft.execute_at;draft=draftItem(useCurrent?latest:{...latest,...edits});draft.execute_at=executeAt;draft._base=structuredClone(latest);conflictVersion=null;pending=null;error=useCurrent?'':'Seu rascunho foi combinado com a versão atual.';if(autoEntry){autoEntry.form=draft;autosave.resolved(autoEntry);}render();}
 function rebaseAutoForm(e,saved,snapshot){if(e===autoEntry&&dialog==='task'&&draft===e.form)capture();const form=e.form,current=taskValues(form),server=taskValues(draftItem(saved)),changes=[];const equivalent=(key,a,b)=>{if(typeof a==='string')a=a.trim();if(typeof b==='string')b=b.trim();if(key==='due_at'&&a&&b)return Date.parse(a)===Date.parse(b);return sameWorkValue(a??null,b??null);};for(const key of Object.keys(current)){if(!Object.hasOwn(saved,key)||!Object.hasOwn(snapshot,key))continue;const before=snapshot[key],now=current[key],remote=server[key],localChanged=!equivalent(key,now,before),remoteChanged=!equivalent(key,remote,before);if(localChanged&&remoteChanged&&!equivalent(key,now,remote))return false;if(remoteChanged&&!localChanged){if(key==='document'||key==='description')return false;changes.push([key,remote]);}}for(const [key,value] of changes){if(key==='property_values')form.properties=structuredClone(value||{});else if(key==='due_at')form.due_at=local(value);else form[key]=structuredClone(value);}e.rebased=changes.length>0;return true;}
 function autoBody(e){const form=e.form,vals=taskValues(form);for(const key of ['title','description','expected_delivery','outcome'])vals[key]=vals[key].trim();if(!form.id)return {...vals,...(e.origin.conversation_id?{conversation_id:e.origin.conversation_id}:{}),...(e.origin.result_id?{result_id:e.origin.result_id}:{})};const body={expected_revision:form.revision};for(const [k,v] of Object.entries(vals)){let old=normalized(form._base?.[k],k);if(typeof old==='string')old=old.trim();if(!sameWorkValue(v,old))body[k]=v;}return Object.keys(body).length===1?null:body;}
 function updateAutoStatus(e,storageFailed){if(e!==autoEntry||dialog!=='task')return;const target=host.querySelector('[data-autosave-status]'),retry=host.querySelector('[data-action=retry-autosave]');if(!target)return;target.textContent=e.state==='saving'?'Salvando…':e.state==='conflict'?'Conflito: revise as alterações.':e.state==='error'?'Salvamento pendente. Tente novamente.':!e.form.title?.trim()?'Informe um título para salvar.':e.state==='saved'?'Todas as alterações salvas':taskEditor?.isBusy?.()?'Aguardando envio do PDF…':'Alterações pendentes…';if(storageFailed)target.textContent+=' O rascunho não pode ser recuperado neste dispositivo.';if(retry)retry.hidden=e.state!=='error';}
 function autosaveSaved(e,saved,oldKey){
  const index=items.findIndex(row=>row.id===saved.id);
  if(index<0)items.push(saved);else items[index]=saved;pageDrafts.delete(oldKey);invalidateWorkspaceRows();if(!dialog){render();return;}if(e===autoEntry&&dialog==='task'&&draft===e.form){if(editorDraft===draft&&taskEditor&&!editorFiles&&draft.id){editorFiles=mountWorkTaskFiles({request,requestFile,taskId:draft.id});taskEditor?.setFiles?.(editorFiles);}if(e.rebased){e.rebased=false;render();}const content=host.querySelector('.wk-page-content'),props=host.querySelector('.wk-page-properties');if(content&&props&&!host.querySelector('[data-work-comments]')){props.insertAdjacentHTML('afterend','<div data-work-comments></div>');content.insertAdjacentHTML('beforeend','<div data-work-delivery-content></div>');deliveriesPanel.sync(draft.id,{comments:host.querySelector('[data-work-comments]'),content:host.querySelector('[data-work-delivery-content]'),history:host.querySelector('[data-work-delivery-history]')});}}
  if(isSidePeek())queueMicrotask(()=>{
   if(!disposed&&isSidePeek()&&!busy&&!composing&&!taskEditor?.isBusy?.()&&!boardDrag?.isDragging()&&!propertyPicker.isOpen()&&!host.querySelector('[data-date-open][aria-expanded=true]'))render();
  });
 }
 async function autosaveConflict(e,latest){if(!latest&&e.form.id)try{const result=await request('/'+encodeURIComponent(e.form.id));if(result.item?.id===e.form.id&&Number.isInteger(result.item.revision))latest=result.item;}catch{}if(disposed)return;e.latest=latest||null;autosave.persist();if(e===autoEntry&&dialog==='task'){conflictVersion=latest||{_unavailable:true};error=latest?'Esta tarefa mudou em outro lugar. Seu rascunho foi preservado; escolha como revisar.':'Não foi possível carregar a versão atual. Seu rascunho foi preservado; tente carregar novamente.';render();}}

 async function execute(action){if(readOnly||busy||conflictVersion)return;capture();if(action!=='cancel'&&!await flushCurrent()){error='Resolva o salvamento pendente antes de executar.';render();return;}if(action==='schedule'&&!draft.execute_at){error='Informe quando executar a tarefa.';render();return;}busy=true;error='';render();try{let intent=JSON.stringify({action,execute_at:action==='schedule'?draft.execute_at:null,task:{...draft,execute_at:undefined}}),saved,body;if(executionKey&&executionKey.intent===intent){saved=item(draft.id);body=executionKey.body;}else{if(executionKey){const latest=await request('/'+encodeURIComponent(draft.id));if(!latest.item)throw Error('Não foi possível verificar a execução anterior. Tente novamente antes de alterar a solicitação.');items=[...items.filter(y=>String(y.id)!==String(latest.item.id)),latest.item];const sameFields=Object.keys(taskValues()).every(k=>JSON.stringify((draft._base||{})[k]??null)===JSON.stringify(latest.item[k]??null));if(sameFields){draft.revision=latest.item.revision;draft._base=structuredClone(latest.item);}}saved=item(draft.id);if(!saved)throw Error('Salve a tarefa antes de cancelar a execução.');body={action,...(action==='cancel'?{}:{timezone:'America/Sao_Paulo'}),expected_revision:saved.revision,idempotency_key:uid()};if(action==='schedule')body.execute_at=iso(draft.execute_at);intent=JSON.stringify({action,execute_at:action==='schedule'?draft.execute_at:null,task:{...draft,execute_at:undefined}});executionKey={intent,body};}const result=await request('/'+encodeURIComponent(draft.id)+'/execution',{method:'POST',body});if(result.item)items=[...items.filter(y=>String(y.id)!==String(draft.id)),result.item];executionKey=null;notice=action==='schedule'?'Execução agendada.':action==='run_now'?'Execução solicitada.':'Execução cancelada.';close();await load();}catch(e){if(e.status===401)onSessionExpired();else if(e.status===409&&draft?.id){await load();conflictVersion=item(draft.id);error='Esta tarefa mudou em outro lugar. Seu rascunho foi preservado. Escolha como revisar antes de executar.';}else error=(draft.id?'Tarefa salva. ':'')+(e.message||'Não foi possível solicitar a execução.');}finally{busy=false;render();}}
 async function saveCatalogDialog(){
  if(busy||readOnly&&!['view-settings','filter-rule'].includes(dialog))return;
  capture();
  if(dialog==='filter-rule'){
   if(draft.rule_operator==='contains'&&!draft.rule_value.trim()){error='Digite o valor que deseja buscar.';render();return;}
   applyRule();close();return;
  }
  if(dialog==='view-settings'){
   const columns=['title',...Array.from(host.querySelectorAll('[name^="column:"]:checked'),el=>el.name.slice(7))];
   const sort=[];
   for(const suffix of ['',':1',':2']){
    const field=draft['sort_field'+suffix];
    if(field&&!sort.some(rule=>rule.field===field))sort.push({field,direction:draft['sort_direction'+suffix]});
   }
   config={...config,sort,group_by:draft.group_by,calendar_date_field:draft.calendar_date_field,visible_properties:columns};
   close();return;
  }
  const kind=dialog,id=kind==='save-view'&&draft.save_copy?'':draft.id;
  let path,body,revision;
  if(kind==='projects'){
   path='/projects';revision=projects.find(p=>String(p.id)===String(id))?.revision;
   body={name:draft.name,description:draft.description||'',status:draft.status||'planned',due_at:iso(draft.due_at)};
  }else if(kind==='properties'){
   path='/properties';revision=properties.find(p=>String(p.id)===String(id))?.revision;
   body={name:draft.name,type:draft.type,options:String(draft.options||'').split('\n').map(s=>s.trim()).filter(Boolean)};
  }else{
   if(id&&draft.stale){error=staleViewMessage;render();return;}
   const savedConfig=currentConfig();
   if(savedConfig.filters.length>20){error='A visualização aceita até 20 filtros. Feche esta janela e remova os filtros excedentes antes de salvar.';render();return;}
   path='/views';revision=draft.revision;
   body={name:draft.name,layout,config:savedConfig};
  }
  if(!body.name?.trim()){error='Informe um nome.';render();return;}
  body.name=body.name.trim();
  const identity=JSON.stringify({kind,id,body});
  if(!pending||pending.identity!==identity){
   if(id)body.expected_revision=revision;
   body.idempotency_key=uid();pending={identity,body};
  }
  busy=true;error='';render();
  try{
   const result=await request(path+(id?'/'+encodeURIComponent(id):''),{method:id?'PATCH':'POST',body:pending.body});
   if(disposed)return;
   pending=null;
   if(kind==='save-view'&&result?.item?.id){
    const saved=result.item;
    views=[...views.filter(v=>v.id!==saved.id),saved];
    selectSavedView(String(saved.id));
   }
   notice=kind==='save-view'?'Visualização salva.':'Alterações salvas.';
   close();await load();
  }catch(e){
   if(e.status===401)onSessionExpired();
   else if(e.status===409&&kind==='save-view'&&id){
    draft.stale=true;pending=null;await load();if(!disposed)error=staleViewMessage;
   }else error=e.message||'Não foi possível salvar.';
  }finally{busy=false;render();}
 }
 function click(e){if(e.target.closest('[data-task-editor],[data-work-property-popup],[data-work-drag]'))return;const quick=e.target.closest('[data-quick-view]');if(quick){const next=quickView===quick.dataset.quickView?'':quick.dataset.quickView;if(selectedView)quickView=next;else setQuick(next);if(next==='today')month=local(new Date()).slice(0,7);render();return;}const removed=e.target.closest('[data-remove-filter]');if(removed){const key=removed.dataset.removeFilter;if(key==='projectFilter')projectFilter='';else if(key==='statusFilter')statusFilter='';else if(key==='personFilter')personFilter='';else if(key==='priorityFilter')priorityFilter='';else if(key.startsWith('custom:'))config.filters=list(config.filters).filter((_,i)=>i!==Number(key.slice(7)));render();return;}const opened=e.target.closest('[data-open]');if(opened){openItem(opened.dataset.open);return;}const tab=e.target.closest('[data-layout],[data-view]');if(tab){activateViewTab(tab);return;}const rule=e.target.closest('[data-rule-edit]');if(rule){openRule(Number(rule.dataset.ruleEdit));return;}const recovered=e.target.closest('[data-recover-task]');if(recovered){openRecovered(recovered.dataset.recoverTask);return;}const action=e.target.closest('[data-action]')?.dataset.action;if(!action)return;if(action==='retry-autosave'){if(autoEntry){capture();void autosave.flush(autoEntry,{retry:true});}}else if(action==='conflict-refresh'){if(autoEntry)void autosaveConflict(autoEntry,null);}else if(action==='conflict-current'){resolveConflict(true);}else if(action==='conflict-draft'){resolveConflict(false);}else if(action==='completion-open'){const menu=host.querySelector('.wk-page-menu');if(menu)menu.open=false;openCompletion();}else if(action==='completion-close'){completionTask='';render();host.querySelector('.wk-page-menu summary')?.focus({preventScroll:true});}else if(action==='completion-confirm'){void confirmCompletion();}else if(action==='page-history'){const menu=host.querySelector('.wk-page-menu');if(menu)menu.open=false;historyOpen=true;render();host.querySelector('[data-action=history-close]')?.focus({preventScroll:true});}else if(action==='history-close'){historyOpen=false;render();host.querySelector('.wk-page-menu summary')?.focus({preventScroll:true});}else if(action==='refresh-task-deliveries'){const menu=host.querySelector('.wk-page-menu');if(menu)menu.open=false;void load();}else if(action==='expand-page'){capture();expanded=!expanded;render();}else if(action==='new-subtask'){if(readOnly||busy||!draft?.id)return;const parent=draft;openCreate({parent_id:parent.id,project_id:parent.project_id});}else if(action==='toggle-filters'){filtersOpen=!filtersOpen;render();}
 else if(action==='toggle-search'){searchOpen=!searchOpen;if(!searchOpen)search='';render();if(searchOpen)host.querySelector('[name=search]')?.focus();}else if(action==='clear-filters'){projectFilter=statusFilter=personFilter=priorityFilter='';config.filters=[];render();}else if(action==='help'){capture();if(expanded){expanded=false;render();}onHelp(getAssistantContext());}else if(action==='new'||action==='new-row')newTaskInView();
 else if(action==='new-on-date'){
  const time=e.target.closest('[data-day]').dataset.day+'T09:00';
  const field=config.calendar_date_field;
  newTaskInView(field==='due_at'?{due_at:time}:{properties:{[field]:iso(time)}});
 }else if(action==='new-in-group'){
  const key=e.target.closest('[data-group-key]').dataset.groupKey;
  const {property_values,...changes}=groupChanges(groupField(),key);
  newTaskInView({...changes,...property_values&&{properties:property_values}});
 }else if(action==='add-filter')openRule(-1);else if(action==='close'&&!busy)close();else if(action==='refresh'&&!busy)load();else if(action==='source'){const x=item(draft?.id);if(x?.conversation_id)onOpenConversation(x.conversation_id,x);}else if(action==='execution-source'){const x=item(draft?.id);if(x?.execution?.conversation_id)onOpenConversation(x.execution.conversation_id,x);}else if(['schedule','run_now','cancel'].includes(action))execute(action);else if(action==='projects')openWorkDialog('projects',{id:'',name:'',description:'',status:'planned',due_at:''});
 else if(action==='properties')openWorkDialog('properties',{id:'',name:'',type:'text',options:''});
 else if(action==='view-settings'||action==='view-sort'){
  const settings={group_by:groupField(),calendar_date_field:config.calendar_date_field,columns:visibleTaskColumns(config,properties).map(([id])=>id)};
  for(let i=0;i<3;i++){
   const suffix=i?':'+i:'';
   settings['sort_field'+suffix]=config.sort[i]?.field||'';
   settings['sort_direction'+suffix]=config.sort[i]?.direction||'asc';
  }
  openWorkDialog('view-settings',settings);
 }else if(action==='save-view'||action==='create-view'){
  const view=action==='save-view'?views.find(v=>String(v.id)===selectedView):null;
  openWorkDialog('save-view',{id:view?.id||'',name:view?.name||'',revision:view?.revision});
 }else if(action==='calendar-today'){month=local(new Date()).slice(0,7);render();}
 else if(action==='prev-month'||action==='next-month'){const date=new Date(Number(month.slice(0,4)),Number(month.slice(5,7))-1+(action==='prev-month'?-1:1),1);month=`${date.getFullYear()}-${String(date.getMonth()+1).padStart(2,'0')}`;render();}}
 function activateViewTab(tab){
  filtersOpen=false;
  if(tab.hasAttribute('data-view'))selectSavedView(tab.dataset.view);
  else selectLayout(tab.dataset.layout);
  render();
  host.querySelector('.wk-tabs [aria-selected=true]')?.focus({preventScroll:true});
 }
 async function moveBoardItem(id,key,options){
  const field=groupField();
  if(field==='status')return moveItem(id,key,options);
  try{await updateItem(id,groupChanges(field,key),options);}
  catch(e){if(!disposed){error=e.message||'Não foi possível mover a tarefa.';render();announce(error);}}
 }
 function resizeTitle(){const title=host.querySelector('.wk-page-title [name=title]');if(!title)return;title.style.height='auto';if(title.scrollHeight)title.style.height=title.scrollHeight+'px';}
 function markTaskDirty(){if(dialog!=='task'||readOnly||busy||!autoEntry)return;capture();notice='';autoEntry.form=draft;autoEntry.origin=origin;autosave.changed(autoEntry);}
 function change(e){const el=e.target,n=el.name;if(el.hasAttribute('data-completion-note')&&completionTask){const state=completionDrafts.get(completionTask);if(state)state.note=el.value;return;}if(n==='title'&&dialog==='task')resizeTitle();if(el.closest('[data-work-property-popup]'))return;if(n&&el.closest('.wk-dialog')&&dialog==='task')markTaskDirty();if(n==='search'){if(search!==el.value){search=el.value;render();}}else if(n==='projectFilter'){projectFilter=el.value;render();}else if(n==='statusFilter'){statusFilter=el.value;render();}else if(n==='personFilter'){personFilter=el.value;render();}else if(n==='priorityFilter'){priorityFilter=el.value;render();}else if(n==='selectedView'){filtersOpen=false;selectSavedView(el.value);render();}
 else if(dialog==='filter-rule'&&['rule_field','rule_operator'].includes(n)&&e.type==='change'){
  if(n==='rule_field')draft.rule_value='';
  else draft.rule_value=host.querySelector('[name=rule_value]')?.value||'';
  draft[n]=el.value;render();
 }
 else if(n==='id'&&['projects','properties'].includes(dialog)){const x=(dialog==='projects'?projects:properties).find(p=>String(p.id)===el.value);draft=dialog==='projects'?(x?{...x,due_at:local(x.due_at)}:{id:'',name:'',description:'',status:'planned',due_at:''}):(x?{...x,options:list(x.options).join('\n')}:{id:'',name:'',type:'text',options:''});render();}}
 function key(e){if(pagesSurface.contains(e.target))return;if(e.key==='Enter'&&!e.isComposing&&e.target.matches('.wk-page-title [name=title]')){e.preventDefault();host.querySelector('[data-task-editor] [contenteditable=true]')?.focus();return;}if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='s'&&dialog==='task'&&(!isSidePeek()||e.target.closest('.wk-dialog'))){e.preventDefault();if(autoEntry){capture();autosave.changed(autoEntry);void autosave.flush(autoEntry,{retry:true});}return;}if(e.target.closest('[data-work-property-popup],.wk-date-picker'))return;if(dialog&&completionTask&&e.key==='Tab'){const panel=host.querySelector('.wk-completion-panel'),els=[...panel.querySelectorAll('button:not(:disabled),textarea:not(:disabled)')].filter(el=>el.getClientRects().length),i=els.indexOf(document.activeElement);if(els.length&&e.shiftKey&&i<=0){e.preventDefault();els.at(-1).focus();}else if(els.length&&!e.shiftKey&&i===els.length-1){e.preventDefault();els[0].focus();}return;}if(dialog&&e.key==='Escape'&&completionTask){e.preventDefault();e.stopPropagation();completionTask='';render();host.querySelector('.wk-page-menu summary')?.focus({preventScroll:true});return;}if(dialog&&e.key==='Escape'&&historyOpen){e.preventDefault();e.stopPropagation();historyOpen=false;render();host.querySelector('.wk-page-menu summary')?.focus({preventScroll:true});return;}if(dialog&&e.key==='Escape'){const pageMenu=host.querySelector('.wk-page-menu[open]');if(pageMenu){e.preventDefault();e.stopPropagation();pageMenu.open=false;pageMenu.querySelector('summary')?.focus();return;}}if(e.key==='Escape'&&(!dialog||isSidePeek()&&!e.target.closest('.wk-dialog'))){const menu=host.querySelector('.wk-view-menu[open],.wk-calendar-undated[open]');if(menu){e.preventDefault();menu.open=false;menu.querySelector('summary')?.focus();return;}}if(dialog&&e.key==='Escape'&&!busy){if(document.body.classList.contains('panel-assistant-open')&&!expanded)return;e.preventDefault();e.stopPropagation();close();return;}if(dialog&&e.key==='Tab'&&host.querySelector('[aria-modal=true].wk-dialog,dialog.wk-overlay[open]')){const panel=host.querySelector('.wk-dialog'),els=[...panel.querySelectorAll('button:not(:disabled),input:not(:disabled),textarea:not(:disabled),select:not(:disabled),summary,[contenteditable=true]')].filter(el=>el.getClientRects().length),i=els.indexOf(document.activeElement);if(e.shiftKey&&i<=0){e.preventDefault();els.at(-1)?.focus();}else if(!e.shiftKey&&i===els.length-1){e.preventDefault();els[0]?.focus();}}if(e.target.getAttribute('role')==='tab'&&['ArrowRight','ArrowLeft','Home','End'].includes(e.key)){
  e.preventDefault();
  const tabs=[...host.querySelectorAll('.wk-tabs [role=tab]')];
  const current=tabs.indexOf(e.target);
  const next=e.key==='Home'?0:e.key==='End'?tabs.length-1:(current+(e.key==='ArrowRight'?1:tabs.length-1))%tabs.length;
  activateViewTab(tabs[next]);
 }}
 const narrow=host.ownerDocument.defaultView?.matchMedia?.('(max-width:1100px)');
 function isSidePeek(){
  return visible&&dialog==='task'&&openedExistingTask&&!!draft?.id&&!expanded&&!embedded&&narrow?.matches===false&&!document.body.classList.contains('panel-assistant-open');
 }
 function syncDialogLayout(){
  const overlay=host.querySelector('.wk-overlay'),panel=host.querySelector('.wk-dialog'),main=host.querySelector('.wk');
  const assistant=document.body.classList.contains('panel-assistant-open'),peek=isSidePeek(),covered=assistant&&narrow?.matches&&!expanded;
  const completion=!!completionTask;
  pagesSurface.hidden=!visible||embedded||!workspacePages||expanded&&dialog==='task';
  pagesSurface.classList.toggle('wk',!pagesSurface.hidden);
  strip.hidden=pagesSurface.hidden||workspaceOpen;
  area.classList.toggle('has-tasks',!strip.hidden);
  pagesSurface.inert=!!dialog&&(!peek||completion);
  document.body.classList.toggle('work-dialog-open',visible&&!!dialog&&!peek);
  if(main){
   main.inert=!!dialog&&(!peek||completion);
   for(const trigger of main.querySelectorAll('[data-open][aria-expanded=true]')){
    trigger.removeAttribute('aria-expanded');trigger.removeAttribute('aria-controls');
   }
   if(peek)for(const trigger of main.querySelectorAll('[data-open]')){
    if(trigger.dataset.open===String(draft.id)){
     trigger.setAttribute('aria-expanded','true');trigger.setAttribute('aria-controls',panel?.id||'wk-task-panel');
    }
   }
  }
  if(!panel)return;
  const wasPeek=overlay.classList.contains('wk-overlay--peek');
  overlay.classList.toggle('wk-overlay--peek',peek);
  overlay.inert=!!covered;
  if(peek||expanded)panel.removeAttribute('aria-modal');
  else panel.setAttribute('aria-modal',String(!assistant&&!embedded));
  if(covered)panel.setAttribute('aria-hidden','true');else panel.removeAttribute('aria-hidden');
  if(wasPeek&&!peek&&!assistant&&main?.contains(document.activeElement))focusTask();
 }
 function getAssistantContext(){capture();if(!dialog)return null;const documentValue=dialog==='task'?(editorDraft===draft?taskEditor?.getJSON?.()||draft.document:draft.document):null,blockIds=[];const collectBlocks=node=>{if(!node||typeof node!=='object'||blockIds.length>=100)return;if(typeof node.attrs?.blockId==='string'&&!blockIds.includes(node.attrs.blockId))blockIds.push(node.attrs.blockId);for(const child of list(node.content))collectBlocks(child);};collectBlocks(documentValue);const dirty=dialog==='task'?(draft.id?dirtyTask(draft.id)||autosave.hasPending(autoEntry):true):false;return {kind:dialog,mode:draft?.id?'edit':'new',dirty,...(dialog==='task'?{task:{id:draft.id||null,draft_token:autoEntry?.key||null,revision:draft.revision||null,title:draft.title,description:draft.description,document_summary:draft.description||'',document:structuredClone(documentValue||null),block_ids:blockIds,expected_delivery:draft.expected_delivery,assignee_profile_id:draft.assignee_profile_id||null,assignee_user_id:humanId(draft),project_id:draft.project_id||null,due_at:iso(draft.due_at),execute_at:iso(draft.execute_at),status:draft.status,priority:draft.priority,parent_id:draft.parent_id,outcome:draft.outcome||'',result_id:draft.result_id||null,property_values:structuredClone(draft.properties||{}),creator_id:draft.creator_id||actorId||null,execution_state:item(draft.id)?.execution?.state||'unscheduled',dirty,capabilities:{update:!readOnly&&!!draft.id&&!busy&&!dirty&&!conflictVersion}},timezone:'America/Sao_Paulo'}:{})};}
 const layoutObserver=typeof MutationObserver==='function'?new MutationObserver(syncDialogLayout):null;layoutObserver?.observe(document.body,{attributes:true,attributeFilter:['class']});narrow?.addEventListener?.('change',syncDialogLayout);
 const datePicker=mountWorkDatePicker(host,{onChange:async({name,value,input})=>{if(name.startsWith('cell:')){const [,id,field]=name.split(':');try{await updateItem(id,field==='due_at'?{due_at:iso(value)}:{property_values:{[field]:iso(value)}},{revision:Number(input.dataset.taskRevision)});}catch(e){if(!disposed){error=e.message;render();}}}else{capture();markTaskDirty();}}});
 let boardDrag=mountWorkBoardDrag(host,{getItem:id=>!readOnly&&!busy&&!activeExecution(item(id))?item(id):null,getGroup:boardGroupKey,onMove:moveBoardItem,onAnnounce:announce});
 const propertyPicker=mountWorkPropertyPicker(host,{getModel:propertyModel,onError:e=>{error=e.message;}});
 const submit=e=>{if(e.target.matches('.wk-form')){e.preventDefault();if(dialog==='task'){if(autoEntry){capture();autosave.changed(autoEntry);void autosave.flush(autoEntry,{retry:true});}}else void saveCatalogDialog();}};
 host.ownerDocument.defaultView.addEventListener('resize',resizeTitle);const dismissPageMenu=e=>{for(const menu of host.querySelectorAll('.wk-page-menu[open],.wk-view-menu[open]'))if(!menu.contains(e.target))menu.open=false;};host.ownerDocument.addEventListener('pointerdown',dismissPageMenu,true);const beforeUnload=e=>{if(!readOnly&&autosave.storageError&&autosave.hasPendingDrafts()){e.preventDefault();e.returnValue='';}};host.ownerDocument.defaultView.addEventListener('beforeunload',beforeUnload);const compositionStart=e=>{if(e.target.closest('.wk-dialog'))composing=true;},compositionEnd=e=>{if(composing){composing=false;markTaskDirty();}},pageHide=()=>{if(!disposed&&dialog==='task'&&autoEntry&&autosave.hasPending(autoEntry)){capture();autosave.changed(autoEntry);autosave.persist();}};host.addEventListener('compositionstart',compositionStart);host.addEventListener('compositionend',compositionEnd);host.ownerDocument.defaultView.addEventListener('pagehide',pageHide);host.addEventListener('click',click);host.addEventListener('input',change);host.addEventListener('change',change);host.addEventListener('submit',submit);container.addEventListener('keydown',key);render();load();return {openCreate,openItem,open,getAssistantContext,flushAssistantContext,updateItem,setEmbedded(value){embedded=!!value;syncDialogLayout();},setVisible(value){visible=!!value;if(!visible){propertyPicker.close();datePicker.close({restoreFocus:false});}workspacePages?.setVisible(visible&&!embedded);syncDialogLayout();},getItems:()=>structuredClone(items),getProperties:()=>structuredClone(properties),getProjects:()=>structuredClone(projects),getMembers:()=>structuredClone(members),refresh:load,destroy(){if(!disposed&&dialog==='task'&&autoEntry&&!readOnly&&autosave.hasPending(autoEntry)){capture();autosave.changed(autoEntry);autosave.persist();}disposed=true;workspacePages?.destroy();workspaceRowsListeners.clear();boardDrag.destroy();propertyPicker.destroy();deliveriesPanel.destroy();releaseEditor();autosave.dispose();pageDrafts.clear();completionDrafts.clear();completionBusyTasks.clear();datePicker.destroy();layoutObserver?.disconnect();narrow?.removeEventListener?.('change',syncDialogLayout);document.body.classList.remove('work-dialog-open');epoch++;clearTimeout(pollTimer);host.removeEventListener('compositionstart',compositionStart);host.removeEventListener('compositionend',compositionEnd);host.ownerDocument.defaultView.removeEventListener('pagehide',pageHide);host.ownerDocument.defaultView.removeEventListener('beforeunload',beforeUnload);host.ownerDocument.removeEventListener('pointerdown',dismissPageMenu,true);host.ownerDocument.defaultView.removeEventListener('resize',resizeTitle);host.removeEventListener('click',click);host.removeEventListener('input',change);host.removeEventListener('change',change);host.removeEventListener('submit',submit);container.removeEventListener('keydown',key);area.remove();}};
}
