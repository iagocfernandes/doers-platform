import {icon} from './ui.js';

// Each instance belongs to one authenticated organization, agent and profile.
export function mountWhatsAppAccess(root,{api,url,organizationId,agentId,profileId,connection='connected',managedHere=false,onSessionExpired=()=>{}}){
 if (managedHere) return mountFazendaWhatsAppPolicy(root,{api,url,organizationId,agentId,profileId,onSessionExpired});
 let disposed=false,epoch=0,snapshot=null,draft=null,busy=false,conflict=false,notice='',tab='people',key=null,focusPrefix='',editor=null;
 let reloadAfterConnect=false,latestConflict=false,nativeGroupInput='',restrictNativeGroups=false,nativeContactInput='';
 const groupJid=/^[0-9]{5,30}(?:-[0-9]{1,20})?@g\.us$/;
 const phoneNumber=/^\+[1-9][0-9]{6,14}$/;
 const contactStates={
  policy_open:'A política do Hermes permite qualquer número no privado. Para restringir o acesso, o titular precisa aprovar a lista inicial em uma manutenção do Hermes.',
  policy_pairing:'O Hermes autoriza pessoas por pareamento. A mudança para uma lista restrita exige a aprovação do titular em uma manutenção do Hermes.',
  policy_disabled:'As conversas privadas estão desativadas no Hermes.',
  unverified:'A origem da lista de contatos no Hermes não foi confirmada.',
  groups_depend_on_contacts:'A lista de contatos também participa da autorização em grupos. Gerencie esses acessos no Hermes.',
  configuration_read_only:'A lista foi confirmada. A edição no painel depende de um executor autorizado a gravar esta configuração.',
 };
 const contactUnavailableStates=['policy_open','policy_pairing','policy_disabled','unverified'];
 const pendingNativeNotice='Alteração aguardando recarga do Hermes. Atualize as permissões depois da recarga.';
 const active=()=>!disposed&&root.isConnected;
 const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n};
 const button=(text,fn,cls='btn btn-secondary')=>{const n=el('button',text,cls);n.type='button';n.dataset.fieldkey=focusPrefix+'button:'+text;n.addEventListener('click',fn);return n};
 const field=(parent,label,control)=>{control.dataset.fieldkey=focusPrefix+'field:'+label;const l=el('label',undefined,'wa-field');l.append(el('span',label),control);parent.append(l);return control};
 const check=(parent,label,obj,prop,disabled=false)=>{const n=el('input');n.type='checkbox';n.checked=obj[prop]===true;n.disabled=disabled;n.addEventListener('change',()=>{obj[prop]=n.checked;draw()});field(parent,label,n)};
 const select=(parent,label,obj,prop,options,disabled=false)=>{const n=el('select');for(const [value,name] of options){const o=el('option',name);o.value=value;n.append(o)}n.value=obj[prop];n.disabled=disabled;n.addEventListener('change',()=>{obj[prop]=n.value;if(prop==='role'){if(n.value==='visitor'){obj.resources=[];obj.can_create_tasks=false;obj.can_update_tasks=false;obj.can_send=false;obj.destinations=[]}else if(n.value==='member'){obj.can_create_tasks=false;obj.can_update_tasks=false}}if(prop==='scope'&&n.value==='public')obj.resources=[];draw()});field(parent,label,n)};
 function multi(parent,title,items,values,disabled=false) {
  const box=el('fieldset',undefined,'wa-choices');
  box.append(el('legend',title));
  if (!items.length) box.append(el('p','Nenhuma opção disponível.'));
  const options=items.map(item=>{
   const input=el('input');input.type='checkbox';input.checked=values.includes(item.id);input.disabled=disabled;
   input.addEventListener('change',()=>{
    const index=values.indexOf(item.id);
    if (input.checked&&index<0) values.push(item.id);
    if (!input.checked&&index>=0) values.splice(index,1);
   });
   field(box,item.title||item.label||item.name||item.id,input);
   input.dataset.fieldkey=focusPrefix+'choice:'+title+':'+item.id;
   return input.parentElement;
  });
  if (title==='Tarefas selecionadas' && items.length>1) {
   const search=el('input',undefined,'wa-dialog-search');
   search.type='search';search.placeholder='Buscar tarefa';search.setAttribute('aria-label','Buscar tarefa');
   search.addEventListener('input',()=>{
    const query=search.value.trim().toLocaleLowerCase('pt-BR');
    for (const option of options) option.hidden=!option.textContent.toLocaleLowerCase('pt-BR').includes(query);
   });
   box.querySelector('legend').after(search);
  }
  parent.append(box);
 }
 const validate=result=>{if(result?.organization_id!==organizationId||result?.agent_id!==agentId||result?.profile_id!==profileId)throw new Error('Escopo inválido');if(result.mode==='native'){const n=result.native,c=result.capabilities,one=(v,values)=>values.includes(v),count=v=>v===null||(Number.isSafeInteger(v)&&v>=0);if(result.source_state!=='confirmed'||typeof result.observed_at!=='string'||!/^\d{4}-\d{2}-\d{2}T/.test(result.observed_at)||!Number.isFinite(Date.parse(result.observed_at))||!n||!c||c.managed!==false||c.can_edit!==false||c.hot_reload!==false||!one(n.dm_access,['all','allowlist','pairing','blocked','unknown'])||!count(n.allowed_contacts)||!one(n.groups_access,['all','allowlist','blocked','unknown'])||!count(n.allowed_groups)||!one(n.group_trigger,['mention_reply_command','all','unknown'])||!one(n.owner_messages,[true,false,null])||!one(n.observe_unmentioned,['enabled','disabled','unverified','unknown'])||!one(n.reaction,['all_addressed','selected_groups','disabled','unknown'])||!count(n.reaction_groups)||!one(n.tools_access,['agent_tools','none','unknown'])||!Array.isArray(n.toolset_names)||!n.toolset_names.every(x=>typeof x==='string')||n.per_sender_roles!==false)throw new Error('Resposta inválida');
  if (result.group_rules!==undefined) {
   const rules=result.group_rules;
   if (!rules || typeof rules.revision!=='string' || !/^[a-f0-9]{64}$/.test(rules.revision) ||
       !Array.isArray(rules.group_ids) || rules.group_ids.length>100 ||
       !rules.group_ids.every(id=>typeof id==='string' && groupJid.test(id)) ||
       new Set(rules.group_ids).size!==rules.group_ids.length ||
       (n.groups_access==='allowlist' ? rules.group_ids.length!==n.allowed_groups :
        rules.group_ids.length!==0 || !['all','blocked'].includes(n.groups_access))) throw new Error('Resposta inválida');
  }
  if (result.contact_rules!==undefined) {
   const rules=result.contact_rules;
   if (!rules || !['editable',...Object.keys(contactStates)].includes(rules.state)) throw new Error('Resposta inválida');
   if (!contactUnavailableStates.includes(rules.state) && (
       n.dm_access!=='allowlist' || !Array.isArray(rules.phone_numbers) || rules.phone_numbers.length>100 ||
       rules.phone_numbers.length!==n.allowed_contacts || new Set(rules.phone_numbers).size!==rules.phone_numbers.length ||
       !rules.phone_numbers.every(number=>typeof number==='string' && phoneNumber.test(number)) ||
       (rules.state==='editable' ? typeof rules.revision!=='string' || !/^[a-f0-9]{64}$/.test(rules.revision) :
        rules.revision!==null))) throw new Error('Resposta inválida');
  }
  return result}if(result.mode!==undefined||!result.policy||!Array.isArray(result.policy.people)||!Array.isArray(result.policy.groups)||!Array.isArray(result.people_catalog)||!Array.isArray(result.groups_catalog)||!Array.isArray(result.resources_catalog)||!/^\d+$/.test(String(result.revision)))throw new Error('Resposta inválida');return result};
 const copy=x=>JSON.parse(JSON.stringify(x));
 const dirty=()=>!!draft&&!!snapshot?.policy&&JSON.stringify(draft)!==JSON.stringify(snapshot.policy);
 const conflictNotice = 'As permissões mudaram em outra sessão. Seu rascunho foi preservado.';
 function changeDraft() {
  key=null;
  if (!conflict) notice='';
 }
 function finish(ticket, readCurrent=false) {
  if (!active() || ticket!==epoch) return;
  busy=false;
  draw();
  const reread=reloadAfterConnect||readCurrent;
  reloadAfterConnect=false;
  if (reread) void load();
 }
 async function load(replace=false) {
  if (!active() || busy || connection!=='connected') return;
  const keepDraft = !replace && dirty();
  const revision = snapshot?.revision;
  const ticket = ++epoch;
  busy=true;
  notice='Consultando permissões…';
  draw();
  try {
   const result=validate(await api(url,{isCurrent:active}));
   if (!active() || ticket!==epoch) return;
   snapshot=result;
   if (result.mode==='native') {
    draft=null;conflict=false;latestConflict=false;key=null;editor=null;
   } else if (!keepDraft && !conflict) {
    draft=copy(result.policy);key=null;editor=null;
   } else if (conflict || revision!==result.revision) {
    conflict=true;latestConflict=true;
   }
   notice=conflict?conflictNotice:'';
  } catch (error) {
   if (!active() || ticket!==epoch) return;
   if (snapshot?.mode==='native' || error.status===401 || error.status===403) {
    snapshot=null;editor=null;
   }
   if (error.code==='policy_runtime_pending') {
    snapshot=null;
    notice='A ativação das permissões neste painel está pendente. Quando estiver pronta, você poderá gerenciar os acessos por aqui.';
   } else if (error.code==='policy_native_pending_restart') {
    snapshot=null;
    notice='O arquivo de configuração foi atualizado. Falta o Hermes recarregar para confirmar as permissões.';
   } else {
    notice=error.status===403?'Somente o titular autenticado pode gerenciar acessos.'
     :'Não foi possível consultar as permissões. Tente atualizar.';
   }
   if (error.status===401) onSessionExpired();
  } finally { finish(ticket); }
 }
 async function save() {
  if (!active() || busy || conflict || connection!=='connected' || !dirty() ||
      !snapshot?.capabilities?.can_edit || !snapshot.capabilities.runtime_ready) return;
  const ticket=++epoch;
  const restoreFocus=document.activeElement?.dataset.fieldkey==='section:save';
  busy=true;
  notice='Salvando permissões…';
  key ||= crypto.randomUUID();
  draw();
  try {
   const result=validate(await api(url,{
    method:'PUT',
    body:{revision:snapshot.revision,idempotency_key:key,policy:draft},
    isCurrent:active,
   }));
   if (!active() || ticket!==epoch) return;
   snapshot=result;
   draft=result.policy?copy(result.policy):null;
   key=null;
   notice='Permissões salvas. Valem nas próximas mensagens e ações.';
  } catch (error) {
   if (!active() || ticket!==epoch) return;
   if (error.code==='policy_revision_conflict') {
    conflict=true;
    latestConflict=false;
    notice=conflictNotice;
   } else if (error.code==='policy_alias_conflict') {
    notice='Este nome alternativo já está em uso. Ajuste o nome do grupo e tente novamente.';
   } else if (error.code==='policy_runtime_pending') {
    notice='A ativação das permissões está pendente. Atualize a página para consultar o estado e tente novamente.';
   } else {
    notice='Não foi possível salvar. Confira os dados e tente novamente.';
   }
   if (error.status===401) onSessionExpired();
  } finally {
   const within = document.activeElement===document.body || root.contains(document.activeElement);
   finish(ticket,conflict&&!latestConflict);
   if (restoreFocus && within && active()) {
    const saveButton=root.querySelector('[data-fieldkey="section:save"]:not(:disabled)');
    (saveButton||root.querySelector('.wa-save-status'))?.focus({preventScroll:true});
   }
  }
 }
 const glyph = name => {
  const node = el('span', undefined, 'wa-icon');
  node.innerHTML = icon(name);
  return node;
 };
 const roleNames = {
  visitor:'Visitante', member:'Membro', operator:'Operador', admin:'Administrador',
 };
 const triggers = [
  ['mention','Somente @menção'],
  ['either','@menção OU resposta a uma mensagem do Steve'],
  ['both','@menção E resposta a uma mensagem do Steve (exige ambas)'],
  ['all','Qualquer mensagem'], ['observe','Apenas observar, sem responder'], ['off','Não atuar'],
 ];

 function draw(preferredFocus) {
  if (!active()) return;
  const focused = root.contains(document.activeElement) ? document.activeElement : null;
  const fieldKey = preferredFocus || focused?.dataset.fieldkey;
  const scrollTop = root.querySelector('.wa-dialog-body')?.scrollTop;
  render();
  if (scrollTop) {
   const body = root.querySelector('.wa-dialog-body');
   if (body) body.scrollTop = scrollTop;
  }
  const target = [...root.querySelectorAll('[data-fieldkey]')].find(
   node => node.dataset.fieldkey === fieldKey && !node.disabled,
  );
  target?.focus({preventScroll:true});
 }

 function switchRow(parent, title, description, property, disabled) {
  const label = el('label', undefined, 'wa-switch-row');
  const copy = el('span', undefined, 'wa-switch-copy');
  copy.append(el('strong', title), el('small', description));
  const control = el('input', undefined, 'wa-switch-input');
  control.type = 'checkbox';
  control.setAttribute('role', 'switch');
  control.setAttribute('aria-label', title);
  control.checked = draft[property];
  control.disabled = disabled;
  control.dataset.fieldkey = 'switch:'+property;
  const state = property==='enabled'
   ? (control.checked?'Ativas':'Pausadas')
   : (control.checked?'Permitidas':'Bloqueadas');
  const indicator = el('span', undefined, 'wa-switch-indicator');
  indicator.setAttribute('aria-hidden','true');
  control.addEventListener('change', () => {
   draft[property] = control.checked;
   changeDraft();
   draw();
  });
  label.append(copy, el('span', state, 'wa-switch-state'), control, indicator);
  parent.append(label);
 }

 function rulesList(rows, classes) {
  const list = el('dl', undefined, classes);
  for (const [label, value, symbol] of rows) {
   const line = el('div');
   const term = el('dt');
   if (symbol) term.append(glyph(symbol));
   term.append(document.createTextNode(label));
   line.append(term, el('dd', value));
   list.append(line);
  }
  return list;
 }

 function renderPolicyGrid(section, controls, rules) {
  const grid = el('div', undefined, 'wa-policy-grid');
  const settings = el('section');
  settings.append(el('h3', 'Atendimento', 'wa-heading'), controls);
  const current = el('section');
  current.append(el('h3', 'Em vigor', 'wa-heading'), rulesList(rules, 'wa-surface wa-summary'));
  grid.append(settings, current);
  section.append(grid);
 }

 function renderPolicy(section, locked) {
  const controls = el('div', undefined, 'wa-surface wa-controls');
  switchRow(controls, 'Respostas do Steve', 'Ao desligar, o Steve pausa respostas no privado e em grupos.', 'enabled', locked);
  switchRow(controls, 'Conversas com visitantes', 'Pessoas sem cadastro podem conversar no privado.', 'public_chat', locked || !draft.enabled);
  const policy = snapshot.policy;
  const cap = snapshot.capabilities;
  const notes = !policy.enabled ? 'Pausadas' : !cap.voice_notes ? 'Atendimento por texto'
   : policy.public_chat && cap.public_voice_notes ? 'No privado · até 1 min' : 'Contatos autorizados · até 1 min';
  renderPolicyGrid(section, controls, [
   ['Privado', !policy.enabled ? 'Pausado' : policy.public_chat ? 'Qualquer pessoa' : 'Contatos autorizados', 'chat'],
   ['Notas de voz', notes, 'mic'],
   ['Grupos', !policy.enabled ? 'Pausados' : 'Somente autorizados', 'group'],
  ]);
 }

 function accessSection() {
  const section = el('section', undefined, 'wa-list');
  section.append(el('h3', 'Acessos do WhatsApp', 'wa-heading'));
  return section;
 }

 function accessTabs() {
  const tabs = el('div', undefined, 'wa-tabs');
  tabs.setAttribute('role','group');
  tabs.setAttribute('aria-label','Tipo de acesso');
  focusPrefix = 'tabs:';
  for (const [id, label] of [['people','Pessoas'],['groups','Grupos']]) {
   const tabButton = button(label, () => { tab=id; draw(); });
   tabButton.setAttribute('aria-pressed', String(tab===id));
   tabs.append(tabButton);
  }
  return tabs;
 }

 function observedDetails(native, privateAccess, groupAccess) {
  const count = value => value===null?'Não informado':String(value);
  if (tab==='people') {
   const tools = {
    agent_tools:'Ferramentas e integrações do agente, com acesso definido pelo gateway',
    none:'Sem acesso', unknown:'Não informado',
   };
   return [
    ['Conversas privadas', privateAccess],
    ...(native.dm_access==='allowlist'?[['Contatos na lista', count(native.allowed_contacts)]]:[]),
    ['Mensagens do titular', native.owner_messages===null?'Não informado':native.owner_messages?'Permitidas':'Bloqueadas'],
    ['Ferramentas e integrações', tools[native.tools_access]],
   ];
  }
  const groupTriggers = {
   mention_reply_command:'Ao ser mencionado, receber uma resposta ou comando',
   all:'A qualquer mensagem', unknown:'Não informado',
  };
  const observation = {
   enabled:'Ativada', disabled:'Desativada', unverified:'Não verificada', unknown:'Não informada',
  };
  const reactions = {
   all_addressed:'Em mensagens direcionadas ao Steve',
   selected_groups:'Em grupos selecionados',
   disabled:'Desativadas', unknown:'Não informadas',
  };
  const rows = [
   ['Acesso', groupAccess],
   ...(native.groups_access==='allowlist'?[['Grupos na lista', count(native.allowed_groups)]]:[]),
   ['Quando responde', groupTriggers[native.group_trigger]],
   ['Observação sem menção', observation[native.observe_unmentioned]],
   ['Reações', reactions[native.reaction]],
  ];
  if (native.reaction==='selected_groups') rows.push(['Grupos com reações', count(native.reaction_groups)]);
  return rows;
 }

 async function changeNativeGroup(action, groupId) {
  if (!active() || busy || connection!=='connected' || !snapshot?.group_rules || !groupJid.test(groupId)) return;
  const needsRestriction=snapshot.native.groups_access!=='allowlist';
  if (needsRestriction && (action!=='allow' || !restrictNativeGroups)) return;
  return changeNativeRule(url,{
   revision:snapshot.group_rules.revision, group_id:groupId, action, restrict_groups:needsRestriction,
  },'Salvando regra do grupo…',()=>{
   nativeGroupInput='';
   restrictNativeGroups=false;
  });
 }

 async function changeNativeContact(action, number) {
  const rules=snapshot?.contact_rules;
  if (!active() || busy || connection!=='connected' || rules?.state!=='editable' || !phoneNumber.test(number)) return;
  const contactsUrl=url.replace(/(?=[?#]|$)/,'/contacts');
  return changeNativeRule(contactsUrl,{
   revision:rules.revision, phone_number:number, action,
  },'Salvando acesso do contato…',()=>{nativeContactInput='';});
 }

 async function changeNativeRule(targetUrl, body, saving, clearInput) {
  const ticket=++epoch;
  busy=true;
  notice=saving;
  draw();
  try {
   const result=await api(targetUrl,{method:'POST',isCurrent:active,body});
   if (!active() || ticket!==epoch) return;
   if (result?.organization_id!==organizationId || result?.agent_id!==agentId ||
       result?.profile_id!==profileId || !['pending_restart','applied'].includes(result.state)) {
    throw new Error('Resposta inválida');
   }
   clearInput();
   if (result.state==='pending_restart') {
    snapshot=null;
    notice=pendingNativeNotice;
   } else {
    notice='O Hermes já aplica esta regra.';
   }
  } catch (error) {
   if (!active() || ticket!==epoch) return;
   snapshot=null;
   notice=error.code==='policy_native_pending_restart' ? pendingNativeNotice
    : error.code==='policy_revision_conflict' ? 'As regras mudaram. Atualize as permissões antes de tentar novamente.'
    : error.code==='policy_native_contacts_unsupported' ? 'A política atual do Hermes impede a alteração deste número. Atualize as permissões.'
    : 'Não foi possível confirmar a alteração. Atualize as permissões para consultar o Hermes.';
   if (error.status===401) onSessionExpired();
  } finally {
   finish(ticket);
   if (active() && !snapshot && connection==='connected') {
    root.querySelector('.wa-unavailable [role="status"]')?.focus({preventScroll:true});
   }
  }
 }

 function renderNativeGroupRules(parent, result) {
  const rules=result.group_rules;
  const needsRestriction=result.native.groups_access!=='allowlist';
  const box=el('section',undefined,'wa-surface wa-native-groups');
  box.append(el('h4',needsRestriction?'Lista de grupos':'Grupos autorizados'));
  if (rules.group_ids.length===0 && !needsRestriction) box.append(el('p','Nenhum grupo autorizado.'));
  for (const id of rules.group_ids) {
   const row=el('div',undefined,'wa-native-group');
   const revoke=button('Revogar',()=>changeNativeGroup('revoke',id));
   revoke.dataset.fieldkey='native:revoke:'+id;
   revoke.setAttribute('aria-label','Revogar acesso do grupo '+id);
   revoke.disabled=busy;
   row.append(el('span',id),revoke);
   box.append(row);
  }
  const form=el('form',undefined,'wa-native-group-form');
  const input=el('input');
  input.type='text';
  input.value=nativeGroupInput;
  input.placeholder='120363001234567890@g.us';
  input.autocapitalize='none';
  input.spellcheck=false;
  input.required=true;
  input.maxLength=56;
  input.pattern='[0-9]{5,30}(?:\\-[0-9]{1,20})?@g\\.us';
  input.disabled=busy;
  field(form,'ID do grupo do WhatsApp',input);
  const allow=el('button','Autorizar grupo','btn btn-primary');
  allow.type='submit';
  allow.dataset.fieldkey='native:allow';
  const update=()=>{
   allow.disabled=busy || !groupJid.test(nativeGroupInput) ||
    rules.group_ids.includes(nativeGroupInput) || needsRestriction && !restrictNativeGroups;
  };
  input.addEventListener('input',()=>{
   nativeGroupInput=input.value;
   update();
  });
  if (needsRestriction) {
   const restrict=el('input');
   restrict.type='checkbox';
   restrict.checked=restrictNativeGroups;
   restrict.disabled=busy;
   restrict.addEventListener('change',()=>{
    restrictNativeGroups=restrict.checked;
    update();
   });
   field(form,'Restringir o acesso aos grupos desta lista',restrict);
   if (result.native.groups_access==='all') {
    form.append(el('p','Os demais grupos perderão acesso quando a regra for aplicada.'));
   }
  }
  form.append(allow);
  form.addEventListener('submit',event=>{
   event.preventDefault();
   if (!allow.disabled) void changeNativeGroup('allow',nativeGroupInput);
  });
  update();
  box.append(form,el('p','A alteração entra em vigor após a recarga do Hermes.'));
  parent.append(box);
 }

 function renderNativeContactRules(parent, result) {
  const rules=result.contact_rules;
  const editable=rules.state==='editable';
  const box=el('section',undefined,'wa-surface wa-native-groups');
  box.append(el('h4',rules.phone_numbers?'Contatos autorizados':'Acesso por número'));
  if (rules.phone_numbers?.length===0) box.append(el('p','Nenhum contato autorizado.'));
  for (const number of rules.phone_numbers||[]) {
   const row=el('div',undefined,'wa-native-group');
   row.append(el('span',number));
   if (editable) {
    const revoke=button('Revogar',()=>changeNativeContact('revoke',number));
    revoke.dataset.fieldkey='native:contact:revoke:'+number;
    revoke.setAttribute('aria-label','Revogar acesso de '+number);
    revoke.disabled=busy;
    row.append(revoke);
   }
   box.append(row);
  }
  if (!editable) {
   const state=rules.state==='policy_pairing' && result.native.dm_access==='all'?'policy_open':rules.state;
   box.append(el('p',contactStates[state]));
   parent.append(box);
   return;
  }
  const form=el('form',undefined,'wa-native-group-form');
  const input=el('input');
  input.type='tel';
  input.value=nativeContactInput;
  input.placeholder='+5511999999999';
  input.autocomplete='off';
  input.maxLength=24;
  input.required=true;
  input.disabled=busy;
  const number=()=>nativeContactInput.trim().replace(/[ ().-]/g,'');
  field(form,'Número com código do país',input);
  const allow=el('button','Autorizar número','btn btn-primary');
  allow.type='submit';
  allow.dataset.fieldkey='native:contact:allow';
  const update=()=>{
   allow.disabled=busy || !phoneNumber.test(number()) || rules.phone_numbers.includes(number()) ||
    rules.phone_numbers.length>=100;
  };
  input.addEventListener('input',()=>{
   nativeContactInput=input.value;
   update();
  });
  form.addEventListener('submit',event=>{
   event.preventDefault();
   if (!allow.disabled) void changeNativeContact('allow',number());
  });
  form.append(allow);
  if (rules.phone_numbers.length>=100) form.append(el('p','A lista atingiu o limite de 100 números.'));
  update();
  box.append(form,el('p','A alteração entra em vigor após a recarga do Hermes.'));
  parent.append(box);
 }

 function renderNative(section, result) {
  const native = result.native;
  const privateAccess = {
   all:'Qualquer pessoa', allowlist:'Contatos autorizados', pairing:'Exige pareamento',
   blocked:'Bloqueado', unknown:'Não informado',
  }[native.dm_access];
  const groupAccess = {
   all:'Todos os grupos', allowlist:'Somente autorizados', blocked:'Bloqueados', unknown:'Não informado',
  }[native.groups_access];

  const controls = rulesList([
   ['Respostas do Steve', 'Regras do gateway'],
   ['Conversas com visitantes', privateAccess],
  ], 'wa-surface wa-controls wa-readonly-rows');
  renderPolicyGrid(section, controls, [
   ['Privado', privateAccess, 'chat'],
   ['Notas de voz', 'Não informado', 'mic'],
   ['Grupos', groupAccess, 'group'],
  ]);

  const access = accessSection();
  const toolbar = el('div', undefined, 'wa-toolbar');
  toolbar.append(accessTabs());
  const editable=tab==='people'?result.contact_rules?.state==='editable':Boolean(result.group_rules);
  if (!editable) toolbar.append(el('span', 'Somente consulta', 'wa-badge'));
  access.append(toolbar, rulesList(observedDetails(native, privateAccess, groupAccess), 'wa-surface wa-readonly-rows'));
  if (result.group_rules && tab==='groups') renderNativeGroupRules(access,result);
  if (result.contact_rules && tab==='people') renderNativeContactRules(access,result);
  section.append(access);

  focusPrefix = 'section:';
  const footer = el('div', undefined, 'wa-savebar');
  const status = el('p', notice||undefined, 'wa-save-status');
  status.setAttribute('role', 'status');
  if (!busy && !notice) {
   const timestamp = el('time', new Date(result.observed_at).toLocaleString('pt-BR'));
   timestamp.dateTime=result.observed_at;
   status.append(document.createTextNode('Última consulta '), timestamp);
  }
  const refresh=button('Atualizar consulta',()=>load());
  refresh.setAttribute('aria-disabled', String(busy));
  footer.append(status, refresh);
  section.append(footer);
 }

 function renderAccess(section, locked) {
  const people = tab === 'people';
  const access = accessSection();
  const toolbar = el('div', undefined, 'wa-toolbar');
  toolbar.append(accessTabs());
  focusPrefix = 'list:';
  const rows = draft[tab];
  const field = people ? 'person_id' : 'group_id';
  const catalog = people ? snapshot.people_catalog : snapshot.groups_catalog;
  const available = catalog.filter(item => !rows.some(row => row[field] === item.id));
  const add = button(people?'Adicionar pessoa':'Adicionar grupo', () => {
   editor = {kind:'add', available, origin:add.dataset.fieldkey};
   draw();
  });
  add.prepend(glyph('plus'));
  add.disabled = locked;
  add.setAttribute('aria-haspopup','dialog');
  toolbar.append(add);
  access.append(toolbar);
  const list = el('div', undefined, 'wa-surface wa-rows');
  if (!rows.length) list.append(el('p', people?'Nenhuma pessoa adicionada.':'Nenhum grupo adicionado.', 'wa-empty'));
  for (const row of rows) {
   const item = catalog.find(entry => entry.id === row[field]);
   const name = people ? row.name || item?.name || 'Pessoa' : row.alias || item?.name || 'Grupo';
   const detail = people ? roleNames[row.role]+' do WhatsApp'
    : triggers.find(([value]) => value === row.trigger)?.[1];
   const state = !row.enabled ? 'Inativo' : !people && row.trigger==='off' ? 'Desativado' : 'Ativo';
   const trigger = button(undefined, () => {
    editor = {kind:'edit', row:copy(row), original:row, name, item, origin:trigger.dataset.fieldkey};
    draw();
   }, 'wa-access-row');
   trigger.dataset.fieldkey = 'row:'+row[field];
   trigger.setAttribute('aria-haspopup','dialog');
   const avatar = el('span', undefined, 'wa-avatar');
   avatar.setAttribute('aria-hidden','true');
   if (people) avatar.textContent = name.trim().split(/\s+/).slice(0,2).map(part => part[0]).join('').toUpperCase();
   else avatar.append(glyph('group'));
   const title = el('span', undefined, 'wa-row-copy');
   title.append(el('strong',name),el('small',detail || 'WhatsApp'));
   const badge = el('span',state,'wa-badge');
   badge.dataset.active = String(state==='Ativo');
   trigger.append(avatar,title,badge,glyph('chevron'));
   list.append(trigger);
  }
  access.append(list);
  const limits = el('p', undefined, 'wa-limits');
  limits.append(glyph('shield'), document.createTextNode('Integrações e arquivos privados ficam fora do WhatsApp.'));
  access.append(limits);
  section.append(access);
 }

 function renderFooter(section, locked) {
  focusPrefix = 'section:';
  const pending = dirty();
  const footer = el('div', undefined, 'wa-savebar');
  const status = el('p', undefined, 'wa-save-status');
  status.setAttribute('role','status');
  status.tabIndex=-1;
  if (notice) status.append(document.createTextNode(notice));
  else if (pending) {
   status.dataset.pending = 'true';
   status.append(el('strong','Alterações pendentes'), el('small','Valem após salvar.'));
  } else {
   status.append(glyph('check'),document.createTextNode('Permissões salvas'));
  }
  const actions = el('div', undefined, 'wa-save-actions');
  if (pending || conflict) {
   const discard = button('Descartar', () => {
    draft=copy(snapshot.policy); key=null; conflict=false; latestConflict=false; notice='';
    draw('switch:enabled');
   }, 'btn btn-ghost');
   discard.disabled = busy || (conflict&&!latestConflict);
   actions.append(discard);
  }
  if (conflict && !latestConflict) actions.append(button('Atualizar permissões em vigor', () => load()));
  const saveButton = button(busy?'Salvando…':'Salvar permissões', save, 'btn btn-primary');
  saveButton.dataset.fieldkey='section:save';
  const disabled = locked || conflict || !snapshot.capabilities.runtime_ready || !pending;
  saveButton.disabled = disabled;
  actions.append(saveButton);
  footer.append(status, actions);
  section.append(footer);
 }

 function closeEditor(focus = editor?.origin) {
  editor = null;
  draw(focus);
 }

 function renderAdd(body, actions, people) {
  const {available} = editor;
  const searchLabel = people ? 'Buscar nome ou número' : 'Buscar nome do grupo';
  const search = el('input',undefined,'wa-dialog-search');
  search.type='search'; search.placeholder=searchLabel; search.autofocus=true;
  search.setAttribute('aria-label',searchLabel);
  const choices = el('div', undefined, 'wa-add-results');
  const noResults = el('p', 'Nenhum resultado.', 'wa-empty');
  const add = button('Continuar', () => {
   const item = available.find(entry => entry.id===choices.querySelector(':checked')?.value);
   if (!item) return;
   draft[tab].push(people
    ? {person_id:item.id,name:item.name,role:'visitor',enabled:true,resources:[],
       can_create_tasks:false,can_update_tasks:false,can_send:false,destinations:[]}
    : {group_id:item.id,alias:'',enabled:true,trigger:'mention',scope:'public',resources:[],
       react:true,typing:true,observe:false,send:true});
   changeDraft();
   closeEditor('row:'+item.id);
  }, 'btn btn-primary');
  add.disabled=true;
  available.forEach(item => {
   const choice = el('label', undefined, 'wa-add-choice');
   const radio = el('input');
   radio.type='radio';radio.name='wa-add-result';radio.value=item.id;
   radio.addEventListener('change',()=>{add.disabled=false});
   const text = el('span');
   text.append(el('strong', item.name), el('small', item.label || 'WhatsApp'));
   choice.append(radio,text);
   choices.append(choice);
  });
  search.addEventListener('input', () => {
   const query = search.value.trim().toLocaleLowerCase('pt-BR');
   let count = 0;
   [...choices.children].forEach((choice,index) => {
    const item = available[index];
    choice.hidden = ![item.name,item.label].some(value => value?.toLocaleLowerCase('pt-BR').includes(query));
    if (!choice.hidden) count++;
    else if (choice.firstChild.checked) { choice.firstChild.checked=false; add.disabled=true; }
   });
   noResults.hidden=count>0;
  });
  noResults.hidden=available.length>0;
  if (!available.length) noResults.textContent = people
   ? 'Nenhuma pessoa disponível. Novos contatos aparecem depois de conversar com o Steve.'
   : 'Nenhum grupo disponível para adicionar.';
  body.append(search,choices,noResults);
  actions.append(button('Cancelar',()=>closeEditor()),add);
 }

 function renderPerson(body, row, locked) {
  const name = el('input');
  name.type='text';name.value=row.name||'';name.maxLength=160;name.disabled=locked;
  name.addEventListener('input',()=>{row.name=name.value});
  field(body,'Nome da pessoa',name);
  select(body,'Papel no WhatsApp',row,'role',[
   ['visitor','Visitante · conversa pública'],['member','Membro · lê tarefas selecionadas'],
   ['operator','Operador · tarefas selecionadas'],['admin','Administrador · delega acessos no próprio escopo'],
  ],locked);
  check(body,'Acesso desta pessoa',row,'enabled',locked);
  if (row.role==='admin') body.append(el('p','Para gerenciar pessoas, envie “Acessos:” seguido do pedido em uma conversa privada. A delegação fica limitada aos seus recursos e destinos. A gestão global e novos administradores continuam com o titular no painel.'));
  if (row.role==='visitor') return;
  multi(body,'Tarefas selecionadas',snapshot.resources_catalog,row.resources,locked);
  if (['operator','admin'].includes(row.role)) {
   check(body,'Pode criar tarefas',row,'can_create_tasks',locked);
   check(body,'Pode atualizar tarefas',row,'can_update_tasks',locked);
  }
  check(body,'Pode enviar para grupos autorizados',row,'can_send',locked);
  multi(body,'Grupos autorizados como destino',snapshot.groups_catalog,row.destinations,locked);
 }

 function renderGroup(body, row, locked) {
  const alias = el('input');
  alias.type='text';alias.value=row.alias||'';alias.maxLength=80;alias.disabled=locked;
  alias.addEventListener('input',()=>{row.alias=alias.value});
  field(body,'Nome alternativo',alias);
  select(body,'Quando responder',row,'trigger',triggers,locked);
  select(body,'Acesso às tarefas',row,'scope',[['public','Somente conteúdo público'],['selected','Tarefas selecionadas']],locked);
  if (row.scope==='selected') {
   body.append(el('p','As respostas ficam visíveis para todos os participantes deste grupo. Selecione apenas tarefas que podem ser compartilhadas ali.'));
   multi(body,'Tarefas selecionadas',snapshot.resources_catalog,row.resources,locked);
  }
  check(body,'Atendimento neste grupo',row,'enabled',locked);
  body.append(el('h4','Comportamento'));
  for (const [label, key] of [
   ['Reagir','react'],['Mostrar digitando','typing'],['Observar','observe'],
   ['Permitir envios solicitados de outras conversas','send'],
  ]) check(body,label,row,key,locked);
 }

 function renderEdit(body, actions, people, locked) {
  const {row,original,item} = editor;
  if (item?.label) body.append(el('p',item.label,'wa-meta'));
  if (people) renderPerson(body,row,locked);
  else renderGroup(body,row,locked);
  const losesGrants = people
   ? (original.role!=='visitor' && row.role==='visitor' &&
      (original.resources.length || original.destinations.length || original.can_send)) ||
     ((original.can_create_tasks || original.can_update_tasks) && ['member','visitor'].includes(row.role))
   : original.scope==='selected' && row.scope==='public' && original.resources.length;
  if (losesGrants) body.append(el('p','Ao concluir, esta mudança remove permissões incompatíveis com o novo acesso.','wa-permission-alert'));

  const remove = button('Remover acesso', () => {
   const index = draft[tab].indexOf(original);
   draft[tab].splice(index,1);
   changeDraft();
   closeEditor('tabs:button:'+(people?'Pessoas':'Grupos'));
  },'btn btn-ghost wa-remove');
  remove.disabled=locked;
  const confirm = button('Concluir', () => {
   if (!locked) {
    Object.assign(original,row);
    changeDraft();
   }
   closeEditor();
  },'btn btn-primary');
  actions.append(remove,confirm);
 }

 function renderDialog(section, locked) {
  const people = tab==='people';
  const adding = editor.kind==='add';
  const dialog = el('dialog', undefined, adding?'wa-dialog':'wa-dialog wa-drawer');
  const header = el('header', undefined, 'wa-dialog-header');
  const title = el('h3', (adding?'Adicionar ':'Editar ')+(people?'pessoa':'grupo'));
  title.id='wa-editor-title';
  dialog.setAttribute('aria-labelledby',title.id);
  const close = button(undefined,()=>closeEditor(),'btn btn-ghost wa-dialog-close');
  close.setAttribute('aria-label','Fechar');
  close.append(glyph('close'));
  header.append(title,close);
  dialog.addEventListener('cancel', event => { event.preventDefault(); closeEditor(); });
  const body = el('div', undefined, 'wa-dialog-body');
  const actions = el('footer', undefined, 'wa-dialog-actions');
  focusPrefix = 'editor:';
  if (adding) renderAdd(body,actions,people);
  else renderEdit(body,actions,people,locked);
  dialog.append(header,body,actions);
  section.append(dialog);
  if (typeof dialog.showModal==='function') dialog.showModal();
  else dialog.setAttribute('open','');
 }

 function render() {
  root.replaceChildren();
  focusPrefix='section:';
  const section = el('div', undefined, 'wa-access');
  root.append(section);
  if (connection!=='connected') {
   section.append(el('h3','Atendimento','wa-heading'));
   const card=el('div',undefined,'wa-surface wa-unavailable');
   card.setAttribute('role','status');
   const offline=connection==='disconnected'||connection==='qr_pending'||connection==='connecting';
   card.append(el('strong',connection===null?'Consultando a conexão…'
    :offline?'WhatsApp desconectado':'Conexão do WhatsApp não confirmada'));
   if (connection!==null) card.append(el('p',offline?'Conecte a conta para consultar o atendimento e editar as permissões.'
    :'Verifique a conexão para consultar o atendimento.'));
   section.append(card);
   return;
  }
  if (snapshot?.mode==='native') {
   renderNative(section, snapshot);
   return;
  }
  if (!snapshot || !draft || !snapshot.capabilities?.managed) {
   section.append(el('h3','Atendimento','wa-heading'));
   const card=el('div',undefined,'wa-surface wa-unavailable');
   const status=el('p',notice||'As permissões deste canal não estão disponíveis.');
   status.setAttribute('role','status');
   status.tabIndex=-1;
   card.append(status);
   if (!busy) card.append(button('Atualizar permissões',()=>load(true)));
   section.append(card);
   return;
  }
  const cap=snapshot.capabilities;
  const locked=busy||!cap.can_edit||!cap.runtime_ready;
  renderPolicy(section,locked);
  if (!cap.runtime_ready || !cap.can_edit) {
   section.append(el('p',cap.runtime_ready?'Somente o titular autenticado pode gerenciar acessos.'
    :'A ativação das permissões está pendente. Atualize para verificar se a edição já está disponível.','wa-meta'));
   if (!cap.runtime_ready) section.append(button('Atualizar permissões',()=>load()));
  }
  renderAccess(section,locked);
  renderFooter(section,locked);
  if (editor) renderDialog(section,locked);
 }

 draw();
 if (connection==='connected') void load();
 return {
  refresh:()=>load(),
  busy:()=>busy,
  setConnection(state) {
   if (state===connection) return;
   connection=state;
   if (state==='connected') {
    reloadAfterConnect=busy;
    if (!busy) void load();
    else draw();
   } else {
    editor=null;
    draw();
   }
  },
  destroy() {
   disposed=true;epoch++;snapshot=null;draft=null;editor=null;root.replaceChildren();
  },
 };
}

const maxEntries = 100;
const lists = {
 senders: {
  title: 'Números autorizados', empty: 'Nenhum número cadastrado.', add: 'Adicionar número',
  idLabel: 'Número com DDI ou ID do WhatsApp', example: '+55 11 99999-9999',
  idPattern: /^[0-9]{5,20}@(s\.whatsapp\.net|lid)$/,
  invalid: 'Informe o número com DDI ou um ID válido do WhatsApp.',
 },
 groups: {
  title: 'Grupos autorizados', empty: 'Nenhum grupo cadastrado.', add: 'Adicionar grupo',
  idLabel: 'ID do grupo', example: '120363000000000000@g.us',
  idPattern: /^[0-9]{5,30}@g\.us$/,
  invalid: 'Informe o ID do grupo com o final @g.us.',
 },
};
const listNames = Object.keys(lists);
const groupMode = 'mention_or_reply';
const conflictMessage = 'As permissões mudaram em outra sessão. Seu rascunho foi preservado.';

function normalizeId(kind, value) {
 const id = value.trim();
 return kind === 'senders' && /^\+?[0-9][0-9 ().-]*$/.test(id)
  ? `${id.replace(/\D/g, '')}@s.whatsapp.net` : id;
}

function readPolicy(result, organizationId, agentId, profileId) {
 if (result?.organization_id !== organizationId || result?.agent_id !== agentId || result?.profile_id !== profileId ||
     typeof result.revision !== 'string' || !/^[a-f0-9]{64}$/.test(result.revision) ||
     typeof result.direct_messages !== 'boolean' || result.group_mode !== groupMode) {
  throw new Error('Política do WhatsApp inválida');
 }
 for (const kind of listNames) {
  const entries = result[kind];
  if (!Array.isArray(entries) || entries.length > maxEntries || !entries.every(entry =>
   typeof entry?.id === 'string' && lists[kind].idPattern.test(entry.id) && typeof entry.enabled === 'boolean' &&
   (entry.name === undefined || typeof entry.name === 'string' && [...entry.name].length <= 100)) ||
   new Set(entries.map(entry => entry.id)).size !== entries.length) throw new Error('Lista do WhatsApp inválida');
 }
 return result;
}

function mountFazendaWhatsAppPolicy(root, {api,url,organizationId,agentId,profileId,onSessionExpired}) {
 let disposed = false, phase = '', snapshot = null, baseline = '', conflict = false, retry = null;
 const active = () => !disposed && root.isConnected;
 root.innerHTML = `<section class="wa-access" aria-labelledby="wa-fazenda-title">
  <h3 class="wa-heading" id="wa-fazenda-title">Pessoas e grupos autorizados</h3>
  <div class="wa-surface wa-fazenda-policy">
   <form data-fazenda-policy hidden>
    <fieldset class="wa-fazenda-fields">
     <label class="wa-field wa-fazenda-direct"><strong>Permitir conversas privadas</strong><input type="checkbox" name="direct_messages" role="switch"></label>
     <p>Somente números autorizados podem conversar com o agente no privado quando esta opção estiver ativada.</p>
     ${listNames.map(kind => `<fieldset class="wa-fazenda-list" data-fazenda-list="${kind}">
      <legend>${lists[kind].title}</legend>
      ${kind === 'groups' ? '<p>Nos grupos autorizados, o agente só responde quando é mencionado ou quando alguém responde a uma mensagem dele.</p>' : ''}
      <p data-empty>${lists[kind].empty}</p><div data-rows></div>
      <button class="btn btn-secondary" type="button" data-add>${lists[kind].add}</button>
     </fieldset>`).join('')}
    </fieldset>
    <button class="btn btn-primary" type="submit">Salvar permissões</button>
   </form>
   <div class="wa-fazenda-footer">
    <p role="status" aria-atomic="true" tabindex="-1"></p>
    <button class="btn btn-secondary" type="button" data-reload>Atualizar permissões</button>
   </div>
  </div>
 </section>`;
 const form = root.querySelector('form'), submit = form.querySelector('[type="submit"]');
 const fields = form.querySelector('.wa-fazenda-fields'), directMessages = form.elements.direct_messages;
 const refresh = root.querySelector('[data-reload]'), status = root.querySelector('[role="status"]');
 const sections = Object.fromEntries(listNames.map(kind => [kind, form.querySelector(`[data-fazenda-list="${kind}"]`)]));
 const entries = kind => [...sections[kind].querySelector('[data-rows]').children];

 function announce(message) {
  if (status.textContent !== message) status.textContent = message;
 }

 function draft() {
  const raw = {direct_messages:directMessages.checked,group_mode:groupMode};
  for (const kind of listNames) raw[kind] = entries(kind).map(row => ({
   id:row.querySelector('[data-id]').value, name:row.querySelector('[data-name]').value,
   enabled:row.querySelector('[data-enabled]').checked,
  }));
  return raw;
 }

 const dirty = () => !!snapshot && baseline !== JSON.stringify(draft());
 function draw() {
  form.hidden = !snapshot;
  fields.disabled = !!phase;
  submit.disabled = !!phase || conflict || !dirty();
  submit.textContent = phase === 'saving' ? 'Salvando…' : 'Salvar permissões';
  refresh.disabled = !!phase;
  refresh.textContent = conflict ? 'Descartar rascunho e atualizar' : 'Atualizar permissões';
  for (const kind of listNames) {
   const count = entries(kind).length;
   sections[kind].querySelector('[data-empty]').hidden = count !== 0;
   sections[kind].querySelector('[data-add]').disabled = count >= maxEntries;
  }
 }

 function appendEntry(kind, entry = {id:'',name:'',enabled:true}) {
  const row = root.ownerDocument.createElement('div');
  row.className = 'wa-fazenda-entry';
  row.innerHTML = `<label class="wa-field">${lists[kind].idLabel}<input type="text" maxlength="80" spellcheck="false" autocomplete="off" placeholder="${lists[kind].example}" data-id required></label>
   <label class="wa-field">Nome (opcional)<input type="text" maxlength="200" data-name></label>
   <label class="wa-field wa-fazenda-enabled"><input type="checkbox" data-enabled>Autorizado</label>
   <button class="btn btn-secondary" type="button" data-remove>Remover ${kind === 'senders' ? 'número' : 'grupo'}</button>`;
  const id = row.querySelector('[data-id]');
  id.value = kind === 'senders' && entry.id.endsWith('@s.whatsapp.net') ? `+${entry.id.split('@')[0]}` : entry.id;
  row.querySelector('[data-name]').value = entry.name ?? '';
  row.querySelector('[data-enabled]').checked = entry.enabled;
  row.querySelector('[data-remove]').onclick = () => {
   const focus = row.nextElementSibling?.querySelector('[data-id]') || row.previousElementSibling?.querySelector('[data-id]');
   row.remove(); changed(); (focus || sections[kind].querySelector('[data-add]')).focus();
  };
  sections[kind].querySelector('[data-rows]').append(row);
  return id;
 }

 function reset(result) {
  snapshot = result;
  directMessages.checked = result.direct_messages;
  for (const kind of listNames) {
   sections[kind].querySelector('[data-rows]').replaceChildren();
   for (const entry of result[kind]) appendEntry(kind, entry);
  }
  baseline = JSON.stringify(draft());
  conflict = false;
  retry = null;
 }

 function changed() {
  for (const input of form.querySelectorAll('input[type="text"]')) input.setCustomValidity('');
  if (!conflict) announce(dirty() ? 'Alterações ainda não salvas.' : '');
  draw();
 }

 function request(options) {
  return api(url,{isCurrent:active,...options}).then(result => readPolicy(result,organizationId,agentId,profileId));
 }

 function handleDenied(error) {
  if (error.status !== 401 && error.status !== 403) return false;
  snapshot = null;
  retry = null;
  conflict = false;
  for (const section of Object.values(sections)) section.querySelector('[data-rows]').replaceChildren();
  announce('Somente o titular autenticado pode gerenciar estas permissões.');
  if (error.status === 401) onSessionExpired();
  return true;
 }

 async function load(discard = false) {
  if (!active() || phase) return;
  const preserve = dirty() && !discard;
  phase = 'loading';
  announce('Consultando permissões…'); draw();
  try {
   const result = await request();
   if (!active()) return;
   if (!preserve && (!conflict || discard)) reset(result);
   else if (snapshot?.revision !== result.revision) conflict = true;
   announce(conflict ? conflictMessage : preserve ? 'Alterações ainda não salvas.' : '');
  } catch (error) {
   if (!active() || handleDenied(error)) return;
   announce(conflict ? `${conflictMessage} A consulta falhou. Tente atualizar novamente.` : 'Não foi possível consultar as permissões. Tente atualizar.');
  } finally {
   phase = '';
   if (active()) draw();
  }
 }

 async function save() {
  if (!active() || phase || conflict || !dirty()) return;
  const policy = draft();
  for (const kind of listNames) {
   const seen = new Set();
   const controls = entries(kind);
   for (const [index, entry] of policy[kind].entries()) {
    entry.id = normalizeId(kind,entry.id);
    entry.name = entry.name.trim();
    if (!entry.name) delete entry.name;
    const invalid = !lists[kind].idPattern.test(entry.id) ? lists[kind].invalid : seen.has(entry.id) ? 'Este ID já está na lista.' : '';
    controls[index].querySelector('[data-id]').setCustomValidity(invalid);
    controls[index].querySelector('[data-name]').setCustomValidity([...(entry.name ?? '')].length > 100 ? 'Use até 100 caracteres.' : '');
    seen.add(entry.id);
   }
  }
  if (!form.reportValidity()) return;
  const revision = snapshot.revision, payload = JSON.stringify({revision,policy});
  if (retry?.payload !== payload) retry = {payload,key:crypto.randomUUID()};
  const hadSubmitFocus = root.ownerDocument.activeElement === submit;
  phase = 'saving';
  announce('Salvando permissões…'); draw();
  try {
   const result = await request({method:'PUT',body:{revision,idempotency_key:retry.key,policy}});
   if (!active()) return;
   reset(result);
   announce('Permissões salvas.');
  } catch (error) {
   if (!active() || handleDenied(error)) return;
   conflict = error.status === 409;
   announce(conflict ? conflictMessage : 'Não foi possível confirmar a alteração. Confira os dados e tente salvar novamente.');
  } finally {
   phase = '';
   if (active()) {
    draw();
    if (hadSubmitFocus && [root.ownerDocument.body,submit].includes(root.ownerDocument.activeElement)) {
     (submit.disabled ? status : submit).focus({preventScroll:true});
    }
   }
  }
 }

 form.addEventListener('input', changed);
 form.addEventListener('submit', event => {event.preventDefault(); void save();});
 for (const kind of listNames) sections[kind].querySelector('[data-add]').onclick = () => {
  if (entries(kind).length >= maxEntries) return;
  const field = appendEntry(kind);
  changed(); field.focus();
 };
 refresh.onclick = () => void load(conflict);
 void load();
 return {refresh:load,busy:() => phase === 'saving',destroy() {disposed = true; root.replaceChildren();}};
}
