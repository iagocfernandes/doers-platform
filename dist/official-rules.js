import {escapeHTML as esc} from './ui.js';
import {learningDetailMarkup} from './agent-learnings.js';

const STATES={
 current:['Em dia','badge-green',''],
 changed:['Diferente do aprovado','badge-amber','O texto em uso mudou fora daqui. Confira a diferença e decida qual vale.'],
 unlocked:['Sem trava','badge-amber','O texto é o aprovado, mas a trava foi retirada fora daqui. O agente pode mudar esta regra.'],
 missing:['Fora do agente','badge-amber','Esta regra não está mais instalada no agente. Restaure para ele voltar a seguir.'],
 ambiguous:['Nome repetido','badge-amber','Outro processo usa este nome, e o agente pode não conseguir abrir a regra. Apague ou renomeie o outro.'],
};
const FUTURE='Vale para novas conversas. Conversas abertas ainda podem usar a versão anterior.';
const DONE={approve:'Regra aprovada. O agente segue este texto e não pode mudá-lo.',publish:'Nova versão publicada e confirmada.',restore:'Versão aprovada em uso e confirmada.',retire:'Deixou de ser regra oficial. O texto continua no agente.',suggest:'Sugestão enviada. O dono decide.',dismiss:'Sugestão recusada.'};

// One instance belongs to one organization, agent and profile; the host replaces it when the scope changes.
export function mountOfficialRules(root,{api,url,confirms,confirm,failure,formatDate,onSessionExpired=()=>{},onBusy=()=>{}}){
 let snapshot=null,error='',notice=null,busy=false,disposed=false;
 // The one process shown in full: {skill, detail, error, suggestion, version, editing, draft}.
 let shown=null;
 const active=()=>!disposed&&root.isConnected,off=()=>busy?'disabled':'';
 const manage=()=>snapshot?.capabilities?.manage===true,suggest=()=>snapshot?.capabilities?.suggest===true;
 const who=item=>item.by==='you'?'por você':'por outra pessoa da equipe';
 const button=(action,label,data='',kind='secondary')=>`<button type="button" class="btn btn-${kind}" data-do="${action}" ${data} ${off()}>${label}</button>`;

 const valid=result=>{
  if(!confirms(result)||!Array.isArray(result?.rules)||!Array.isArray(result.candidates)||!Array.isArray(result.suggestions))throw new Error('O serviço não confirmou as regras deste agente. Atualize para tentar novamente.');
  return result;
 };
 function panel(){
  if(shown.error)return `<p class="live-note" role="alert">${esc(shown.error)}</p>${button('close','Fechar')}`;
  const d=shown.detail;if(!d)return '<p class="live-note" role="status">Consultando o texto…</p>';
  const s=d.suggestion,official=d.version!==null,parts=[];
  if(d.changes)parts.push(`<section><h4>${d.compared?`Da versão em vigor (${Number(d.version)}) para a versão ${Number(d.compared)}`:'Do texto aprovado para o que está no agente'}</h4>${d.changes.files.length?learningDetailMarkup(d.changes):'<p class="live-note">Os textos são iguais.</p>'}</section>`);
  if(official&&manage()&&!d.compared&&d.state!=='current')parts.push(`<div class="live-rule-actions">${d.state==='ambiguous'?'':button('restore',d.state==='unlocked'?'Travar de novo':'Restaurar o aprovado',`data-version="${Number(d.version)}"`,'primary')}${d.state==='changed'&&d.digest?button('approve','Aprovar como está no agente'):''}</div>`);
  if(s?.content)parts.push(`<section><h4>Texto sugerido ${who(s)}</h4>${official&&s.version!==d.version?`<p class="live-note">Esta sugestão foi escrita sobre a versão ${Number(s.version)}. A versão em vigor é a ${Number(d.version)}: confira se nada se perde.</p>`:''}${shown.editing?'':`<pre class="live-rule-text">${esc(s.content)}</pre>`}</section>`);
  if(shown.editing)parts.push(`${shown.moved?`<section><h4>Texto aprovado agora · versão ${Number(d.version)}</h4><pre class="live-rule-text">${esc((d.text||'').trim())}</pre></section>`:''}<label class="field">${manage()?'Novo texto da regra':'Texto que você sugere'}<textarea data-draft rows="16" maxlength="100000" ${off()}>${esc(shown.draft)}</textarea><small>Não inclua senhas, chaves ou tokens.</small></label><div class="live-rule-actions">${manage()?button('publish','Publicar nova versão','','primary'):button('suggest-text','Enviar sugestão','','primary')}${button('cancel','Cancelar')}</div>`);
  else{
   parts.push(d.text===null?'<p class="live-note">O texto deste processo não pode ser mostrado aqui.</p>':`<section><h4>${official?`Texto aprovado · versão ${Number(d.version)}`:'Texto em uso'}</h4><pre class="live-rule-text">${esc(d.text.trim())}</pre>${d.files>1?`<p class="live-note">Este processo também tem ${d.files===2?'1 arquivo de apoio':`${Number(d.files)-1} arquivos de apoio`}. ${official?'Eles fazem parte da versão aprovada.':'Eles entram na aprovação.'}</p>`:''}</section>`);
   const canEdit=official&&d.editable&&d.state==='current'&&suggest(),actions=[];
   if(!official&&manage())actions.push(button('approve','Tornar regra oficial','','primary'));
   if(!official&&!manage()&&suggest())actions.push(button('suggest','Sugerir como regra oficial','','primary'));
   if(canEdit)actions.push(button('edit',s?.content&&manage()?'Usar a sugestão':manage()?'Editar':'Sugerir mudança','',s?.content?'primary':'secondary'));
   if(s&&manage())actions.push(button('dismiss','Recusar sugestão',`data-suggestion="${esc(s.id)}"`));
   if(official&&manage())actions.push(button('retire','Deixar de ser oficial'));
   parts.push(`<div class="live-rule-actions">${actions.join('')}${button('close','Fechar')}</div>`);
   if(official&&suggest()&&!d.editable&&d.text!==null)parts.push('<p class="live-note">Este texto não pode ser editado por aqui, porque é longo demais ou tem uma linha que parece senha ou chave. Para mudar, o dono pode deixar de ser oficial, pedir a mudança ao agente e aprovar de novo.</p>');
  }
  if(d.versions.length>1&&!shown.editing)parts.push(`<section><h4>Versões aprovadas</h4><ul class="live-rule-versions">${d.versions.map(v=>`<li class="live-learning-row"><p>Versão ${Number(v.version)}${v.version===d.version?' · em vigor':''} · aprovada ${who(v)} · ${esc(formatDate(v.at))}</p>${v.version===d.version?'':`<span class="live-rule-actions">${button('compare','Ver diferença',`data-version="${Number(v.version)}"`)}${manage()?button('restore','Restaurar',`data-version="${Number(v.version)}"`):''}</span>`}</li>`).join('')}</ul></section>`);
  return parts.join('');
 }
 const slot=skill=>shown?.skill===skill?`<div class="live-learning-detail" data-panel>${panel()}</div>`:'';
 function card(rule){
  const [label,tone,text]=STATES[rule.state]||STATES.changed;
  return `<section class="card live-learning"><div class="live-learning-row"><h3>${esc(rule.skill)}</h3><span class="badge ${tone}">${label}</span></div><div class="live-learning-row"><p>Versão ${Number(rule.version)} · aprovada ${who(rule)} · ${esc(formatDate(rule.at))}</p>${shown?.skill===rule.skill?'':button('open','Abrir',`data-skill="${esc(rule.skill)}"`)}</div>${text?`<p class="live-note">${text}</p>`:''}${rule.enabled===false?'<p class="live-note">Este processo está desativado em Processos. O agente não segue a regra enquanto ele estiver assim.</p>':''}${slot(rule.skill)}</section>`;
 }
 function draw(){
  if(!active())return;
  if(!snapshot){
   root.innerHTML=error?`<section class="card empty-state"><h3>Regras indisponíveis</h3><p>${esc(error)}</p><button type="button" class="btn btn-secondary" data-retry>Tentar novamente</button></section>`:'<div class="card empty-state" role="status">Consultando as regras…</div>';
   const retry=root.querySelector('[data-retry]');if(retry)retry.onclick=load;
   return;
  }
  const {rules,candidates,suggestions}=snapshot,official=new Set(rules.map(rule=>rule.skill)),choosing=shown&&!official.has(shown.skill);
  root.innerHTML=`${notice?`<p class="live-action-message live-action-${notice.phase}" role="status">${esc(notice.message)}</p>`:''}<p class="live-note live-memory-guidance">${FUTURE}${manage()?'':suggest()?' Você pode sugerir; o dono decide.':' Seu acesso permite consultar.'}</p>${suggestions.length?`<section class="card live-learning"><h3>Sugestões ${manage()?'para você decidir':'aguardando o dono'}</h3>${suggestions.map(s=>`<div class="live-learning-row"><p><strong>${esc(s.skill)}</strong> · ${s.change?'novo texto':'virar regra oficial'} · sugerido ${who(s)} · ${esc(formatDate(s.at))}</p>${button('open','Ver',`data-skill="${esc(s.skill)}" data-suggestion="${esc(s.id)}"`)}</div>`).join('')}</section>`:''}<div class="live-learning-list">${rules.length?rules.map(card).join(''):'<section class="card empty-state"><h3>Nenhuma regra oficial</h3><p>Escolha um processo que o agente já usa e aprove o texto. A partir daí, ele segue e não muda sozinho.</p></section>'}</div>${suggest()&&candidates.length||choosing?`<section class="card live-learning live-rule-new"><h3>${manage()?'Nova regra oficial':'Sugerir uma regra oficial'}</h3>${suggest()&&candidates.length?`<label class="field">Processo do agente<select data-candidate ${off()}><option value="">Escolha um processo</option>${candidates.map(name=>`<option ${choosing&&shown.skill===name?'selected':''}>${esc(name)}</option>`).join('')}</select></label>`:''}${choosing?slot(shown.skill):''}</section>`:''}<p class="live-note">Os outros processos continuam livres para o agente melhorar. Consulta em ${esc(formatDate(snapshot.observed_at))}.</p>`;
  root.querySelectorAll('[data-do]').forEach(node=>node.onclick=()=>handle(node.dataset));
  const select=root.querySelector('[data-candidate]');if(select)select.onchange=()=>select.value?open(select.value):close();
  const draft=root.querySelector('[data-draft]');if(draft)draft.oninput=()=>{shown.draft=draft.value};
 }
 const changed=()=>shown?.editing&&shown.draft!==shown.start;
 // Text the person typed is never dropped without asking.
 const leave=async()=>!changed()||await confirm({title:'Descartar o texto que você escreveu?',message:'Ele ainda não foi enviado.',confirmLabel:'Descartar'});
 async function close(){if(busy||!await leave())return draw();shown=null;draw()}
 async function fetchDetail({skill,suggestion,version}){
  const query=[suggestion&&'suggestion='+encodeURIComponent(suggestion),version&&'version='+Number(version)].filter(Boolean).join('&');
  const target=url('rules/'+encodeURIComponent(skill)),detail=await api(target+(query?(target.includes('?')?'&':'?')+query:''));
  if(!confirms(detail)||detail.skill!==skill||!Array.isArray(detail.versions))throw new Error('O serviço não confirmou este texto.');
  return detail;
 }
 async function open(skill,{suggestion,version}={}){
  if(busy||!await leave()||!active())return draw();
  const mine=shown={skill,suggestion,version,detail:null};notice=null;draw();
  try{mine.detail=await fetchDetail(mine)}catch(e){if(!active())return;if(e.status===401)return onSessionExpired();mine.error=failure(e)}
  if(shown===mine)draw();
 }
 const REQUESTS={
  approve:()=>[{action:'approve',skill:shown.skill,digest:shown.detail.digest,...(shown.detail.suggestion&&!shown.detail.suggestion.content?{suggestion:shown.detail.suggestion.id}:{})},{title:'Aprovar este texto como regra oficial?',message:`O agente passa a seguir “${shown.skill}” como está e não pode mudá-lo. Só o dono muda. ${FUTURE}`,confirmLabel:'Aprovar'}],
  publish:()=>[{action:'publish',skill:shown.skill,version:shown.detail.version,content:shown.draft,...(shown.detail.suggestion?.content?{suggestion:shown.detail.suggestion.id}:{})},{title:'Publicar nova versão?',message:`O agente passa a seguir este texto em “${shown.skill}”. A versão atual fica guardada. ${FUTURE}`,confirmLabel:'Publicar'}],
  restore:data=>[{action:'restore',skill:shown.skill,version:Number(data.version)},{title:`Usar a versão ${Number(data.version)}?`,message:`“${shown.skill}” volta a ser exatamente o que foi aprovado nessa versão. O que estiver diferente no agente é substituído. ${FUTURE}`,confirmLabel:'Usar esta versão'}],
  retire:()=>[{action:'retire',skill:shown.skill,version:shown.detail.version},{title:'Deixar de ser regra oficial?',message:`O texto de “${shown.skill}” continua no agente, mas ele volta a poder mudá-lo, a menos que já estivesse travado antes. As versões aprovadas ficam guardadas.`,confirmLabel:'Deixar de ser oficial'}],
  dismiss:data=>[{action:'dismiss',suggestion:data.suggestion},{title:'Recusar esta sugestão?',message:'Nada muda no agente.',confirmLabel:'Recusar'}],
  suggest:()=>[{action:'suggest',skill:shown.skill}],
  'suggest-text':()=>[{action:'suggest',skill:shown.skill,content:shown.draft}],
 };
 async function handle(data){
  const action=data.do;if(busy)return;
  if(action==='open')return open(data.skill,{suggestion:data.suggestion});
  if(action==='compare')return open(shown.skill,{version:data.version,suggestion:shown.suggestion});
  if(action==='close')return close();
  if(action==='cancel'){if(await leave()){shown.editing=false}return draw()}
  if(action==='edit'){
   shown.start=shown.detail.text.trim();shown.draft=(manage()&&shown.detail.suggestion?.content||shown.start).trim();shown.editing=true;draw();
   return root.querySelector('[data-draft]')?.focus();
  }
  if(['publish','suggest-text'].includes(action)&&(!shown.draft.trim()||shown.draft.trim()===shown.start)){notice={phase:'conflict',message:'Mude o texto antes de enviar.'};return draw()}
  const mine=shown,[body,question]=REQUESTS[action](data);
  if(question&&!await confirm(question)||busy||!active()||shown!==mine)return;
  busy=true;onBusy(true);notice={phase:'pending',message:'Aguardando a confirmação do Hermes.'};draw();
  try{
   snapshot=valid(await api(url('rules/actions'),{method:'POST',body:{...body,idempotency_key:crypto.randomUUID()}}));
   shown=null;notice={phase:'success',message:DONE[body.action]};
  }catch(e){
   if(!active())return;if(e.status===401)return onSessionExpired();
   // The answer may have been lost after Hermes acted, so always show what is there now. A typed text stays.
   let reloaded=false;try{snapshot=valid(await api(url('rules')));reloaded=true}catch(again){if(!active())return;if(again.status===401)return onSessionExpired()}
   const mine=shown;
   if(!mine?.editing)shown=null;
   else try{
    // Someone may have published meanwhile: keep the typed text and show it beside what is approved now.
    let detail;
    try{detail=await fetchDetail(mine)}catch(closed){
     // The suggestion was answered meanwhile; the typed text goes on without it.
     if(closed.status!==409||!mine.suggestion)throw closed;
     mine.suggestion=undefined;detail=await fetchDetail(mine);
    }
    if(!active())return;
    mine.moved=detail.version!==mine.detail.version;mine.detail=detail;mine.start=(detail.text||'').trim();
   }catch(again){if(!active())return;if(again.status===401)return onSessionExpired()}
   notice={phase:e.status===409?'conflict':'error',message:failure(e)+(reloaded?' A lista foi atualizada; confira antes de tentar novamente.':' Use Atualizar para conferir o estado atual.')};
  }finally{busy=false;onBusy(false)}
  draw();
 }
 async function load(){
  error='';draw();
  try{snapshot=valid(await api(url('rules')))}catch(e){if(!active())return;if(e.status===401)return onSessionExpired();error=failure(e)}
  draw();
 }
 void load();
 return {busy:()=>busy,leave,destroy(){disposed=true}};
}
