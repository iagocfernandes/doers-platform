import {escapeHTML as esc} from './ui.js';

const KINDS={created:'Processo criado',edited:'Processo alterado',removed:'Processo apagado',archived:'Processo arquivado',restored:'Trazido de volta',undone:'Alteração desfeita',redone:'Alteração refeita',recovered:'Processo recuperado'};
const ORIGINS={conversation:'pelo agente, durante uma conversa',review:'pelo agente, na revisão depois de uma conversa',maintenance:'na manutenção automática do Hermes'};
const REASONS={official:'É uma regra oficial da empresa. Só o dono muda, em Regras oficiais.',locked:'Este processo está travado no Hermes.',protected:'Este processo é protegido e não muda por aqui.',ambiguous:'Existe mais de uma versão deste processo, ou o nome dele difere da pasta. Arquivar ou trazer de volta por aqui poderia pegar a versão errada.',newer:'O agente apagou uma versão mais nova do que a arquivada. Recupere essa.',changed:'Os arquivos mudaram depois deste registro. Desfazer agora poderia apagar um trabalho mais novo.'};
const ACTIONS={
 undo:{label:'Desfazer',title:'Desfazer esta alteração?',text:name=>`“${name}” volta a ser como era antes desta alteração.`,after:'Você pode refazer depois.',done:'Alteração desfeita.'},
 redo:{label:'Refazer',title:'Refazer esta alteração?',text:name=>`“${name}” volta à versão que tinha sido desfeita.`,after:'Você pode desfazer de novo.',done:'Alteração refeita.'},
 recover:{label:'Recuperar',title:'Recuperar este processo?',text:name=>`“${name}” volta a existir, como era antes de ser apagado.`,after:'',done:'Processo recuperado.'},
 archive:{label:'Arquivar',title:'Arquivar este processo?',text:name=>`O agente deixa de usar “${name}”. Nada é apagado.`,after:'Você pode trazer de volta depois.',done:'Processo arquivado.'},
 restore:{label:'Trazer de volta',title:'Trazer este processo de volta?',text:name=>`O agente volta a poder usar “${name}”.`,after:'',done:'Processo trazido de volta.'},
};
const FUTURE='Vale para novas conversas. As que já começaram continuam como estão.';

export function knowledgeHeading(tab,sub){
 const link=(id,href,label)=>`<a href="${href}" ${tab===id?'aria-current="page"':''}>${label}</a>`;
 return `<div class="page-title-row"><div><h2>Conhecimento</h2><p>${esc(sub)}</p></div></div><nav class="org-settings-tabs live-knowledge-tabs" aria-label="Partes do conhecimento">${link('knowledge','#knowledge','Aprendizados')}${link('rules','#rules','Regras oficiais')}${link('memory','#memory','Memória')}</nav>`;
}

function author(item){
 if(item.origin!=='person')return ORIGINS[item.origin]||'autoria desconhecida';
 return {you:'por você',colleague:'por outra pessoa da equipe'}[item.by]||'por uma pessoa, fora do painel';
}

export function learningDetailMarkup(detail){
 const files=(detail.files||[]).map(file=>{
  const state={added:' · arquivo novo',removed:' · arquivo removido'}[file.state]||'';
  if(!file.readable)return `<section><h4>${esc(file.name)}${state}</h4><p class="live-note">O conteúdo deste arquivo não pode ser mostrado aqui.</p></section>`;
  const rows=file.lines.map(([kind,text])=>kind==='gap'?'<li class="is-gap" aria-hidden="true">···</li>':
   `<li class="is-${kind==='added'?'added':kind==='removed'?'removed':'same'}">${kind==='same'?'':`<span class="live-diff-mark">${kind==='added'?'Entrou':'Saiu'}</span>`}<span>${esc(text)||'&nbsp;'}</span></li>`).join('');
  return `<section><h4>${esc(file.name)}${state}</h4>${rows?`<ol class="live-diff">${rows}</ol>`:'<p class="live-note">Sem diferença visível no texto.</p>'}${file.truncated?'<p class="live-note">A alteração é longa. Esta é só a primeira parte.</p>':''}</section>`;
 }).join('');
 return files+(detail.omitted?`<p class="live-note">Mais ${Number(detail.omitted)} arquivos mudaram e não aparecem aqui.</p>`:'');
}

// One instance belongs to one organization, agent and profile; the host replaces it when the scope changes.
export function mountLearnings(root,{api,url,confirms,confirm,failure,formatDate,onSessionExpired=()=>{},onBusy=()=>{}}){
 let snapshot=null,error='',notice=null,busy=false,disposed=false;
 const details=new Map(),open=new Set(),sections=new Set();
 const active=()=>!disposed&&root.isConnected;

 const valid=result=>{
  if(!confirms(result)||!Array.isArray(result?.learnings)||!Array.isArray(result.archived))throw new Error('O serviço não confirmou os aprendizados deste agente. Atualize para tentar novamente.');
  return result;
 };
 const button=(action,attribute,value)=>`<button type="button" class="btn btn-secondary" data-act="${action}" ${attribute}="${esc(value)}" ${busy?'disabled':''}>${ACTIONS[action].label}</button>`;
 function change(item,{latest=false}={}){
  // Archiving and bringing back only move the folder; the text is the same.
  const moved=['archived','restored'].includes(item.kind);
  const shown=open.has(item.id),loaded=details.get(item.id);
  const body=!shown?'':!loaded?'<p class="live-note" role="status">Consultando a alteração…</p>':loaded.error?`<p class="live-note" role="alert">${esc(loaded.error)}</p>`:learningDetailMarkup(loaded);
  return `<div class="live-learning-change"><div class="live-learning-row"><p><strong>${esc(KINDS[item.kind]||'Alteração')}</strong> ${esc(author(item))} · ${esc(formatDate(item.at))}</p>${latest&&item.action&&ACTIONS[item.action]&&item.capabilities?.act===true?button(item.action,'data-id',item.id):''}</div>${latest&&REASONS[item.reason]?`<p class="live-note">${esc(REASONS[item.reason])}</p>`:''}${moved?'':`<details data-detail="${esc(item.id)}" ${shown?'open':''}><summary>Ver o que mudou</summary><div class="live-learning-detail">${body}</div></details>`}</div>`;
 }
 const archivedRow=item=>`<div class="live-learning-row"><h3>${esc(item.skill)}</h3>${item.capabilities?.act===true?button('restore','data-skill',item.skill):''}</div>${REASONS[item.reason]?`<p class="live-note">${esc(REASONS[item.reason])}</p>`:''}`;
 function group(rows,archived=null){
  const [latest,...older]=rows,id='older:'+latest.skill;
  return `<section class="card live-learning">${archived?archivedRow(archived):`<h3>${esc(latest.skill)}</h3>`}${change(latest,{latest:true})}${older.length?`<details class="live-learning-older" data-section="${esc(id)}" ${sections.has(id)?'open':''}><summary>${older.length===1?'1 alteração anterior':older.length+' alterações anteriores'}</summary>${older.map(item=>change(item)).join('')}</details>`:''}</section>`;
 }
 function draw(){
  if(!active())return;
  if(!snapshot){
   root.innerHTML=error?`<section class="card empty-state"><h3>Aprendizados indisponíveis</h3><p>${esc(error)}</p><button type="button" class="btn btn-secondary" data-retry>Tentar novamente</button></section>`:'<div class="card empty-state" role="status">Consultando os aprendizados…</div>';
   const retry=root.querySelector('[data-retry]');if(retry)retry.onclick=load;
   return;
  }
  const groups=new Map();
  for(const item of snapshot.learnings)groups.set(item.skill,[...(groups.get(item.skill)||[]),item]);
  const away=new Set(snapshot.archived.map(item=>item.skill)),all=[...groups.values()].filter(rows=>!away.has(rows[0].skill)),learned=all.filter(rows=>rows[0].origin!=='maintenance'),kept=all.filter(rows=>rows[0].origin==='maintenance');
  const collapsed=(id,label,body)=>`<details class="live-learning-section" data-section="${id}" ${sections.has(id)?'open':''}><summary>${label}</summary><div class="live-learning-list">${body}</div></details>`;
  const hidden=snapshot.total-snapshot.learnings.length;
  root.innerHTML=`${notice?`<p class="live-action-message live-action-${notice.phase}" role="status">${esc(notice.message)}</p>`:''}<p class="live-note live-memory-guidance">${FUTURE}${snapshot.capabilities?.act===true?'':' Seu acesso permite consultar, sem desfazer.'}</p>${snapshot.recording===false?'<p class="live-action-message live-action-conflict">O registro de alterações está desligado no Hermes deste agente. O que ele aprender agora não aparecerá aqui.</p>':''}<div class="live-learning-list">${learned.length?learned.map(rows=>group(rows)).join(''):'<section class="card empty-state"><h3>Nenhum aprendizado registrado</h3><p>Quando o agente criar ou ajustar um jeito de trabalhar, ele aparece aqui.</p></section>'}</div>${snapshot.archived.length?collapsed('archived',`Arquivados (${snapshot.archived.length})`,snapshot.archived.map(item=>groups.has(item.skill)?group(groups.get(item.skill),item):`<section class="card live-learning">${archivedRow(item)}</section>`).join('')):''}${kept.length?collapsed('maintenance',`Manutenção automática (${kept.length})`,kept.map(rows=>group(rows)).join('')):''}${hidden>0?`<p class="live-note">Aparecem aqui as ${snapshot.learnings.length} alterações mais recentes, de ${Number(snapshot.total)}.</p>`:''}${snapshot.unavailable>0?`<p class="live-note">Alterações antigas sem o conteúdo guardado neste servidor: ${Number(snapshot.unavailable)}. Elas não podem ser vistas nem desfeitas.</p>`:''}<p class="live-note">Consulta em ${esc(formatDate(snapshot.observed_at))}.</p>`;
  root.querySelectorAll('[data-act]').forEach(node=>node.onclick=()=>act(node.dataset.act,node.dataset.id,node.dataset.skill));
  root.querySelectorAll('[data-section]').forEach(node=>node.addEventListener('toggle',()=>{if(node.open)sections.add(node.dataset.section);else sections.delete(node.dataset.section)}));
  root.querySelectorAll('[data-detail]').forEach(node=>node.addEventListener('toggle',()=>toggle(node)));
 }
 async function toggle(node){
  const id=node.dataset.detail;
  if(!node.open){open.delete(id);return}
  if(open.has(id)&&details.has(id))return;
  open.add(id);const target=()=>root.querySelector(`[data-detail="${id}"] .live-learning-detail`);
  if(!details.has(id)){
   target().innerHTML='<p class="live-note" role="status">Consultando a alteração…</p>';
   try{
    const result=await api(url('learnings/'+id));
    if(!confirms(result)||result.learning_id!==id||!Array.isArray(result.files))throw new Error('O serviço não confirmou esta alteração.');
    details.set(id,result);
   }catch(e){
    if(!active())return;if(e.status===401)return onSessionExpired();
    open.delete(id);if(target())target().innerHTML=`<p class="live-note" role="alert">${esc(failure(e))} Feche e abra para tentar de novo.</p>`;return;
   }
  }
  if(active()&&target())target().innerHTML=learningDetailMarkup(details.get(id));
 }
 async function read(){snapshot=valid(await api(url('learnings')))}
 async function load(){
  error='';draw();
  try{await read()}catch(e){if(!active())return;if(e.status===401)return onSessionExpired();error=failure(e)}
  draw();
 }
 async function act(action,id,skill){
  const copy=ACTIONS[action],item=id&&snapshot.learnings.find(row=>row.id===id),name=item?.skill||skill;
  if(busy||!copy||!name)return;
  if(!await confirm({title:copy.title,message:[copy.text(name),FUTURE,copy.after].filter(Boolean).join(' '),confirmLabel:copy.label})||busy||!active())return;
  busy=true;onBusy(true);notice={phase:'pending',message:'Aguardando a confirmação do Hermes.'};draw();
  try{
   snapshot=valid(await api(url('learnings/actions'),{method:'POST',body:{action,...(action==='restore'?{skill}:{learning_id:id}),idempotency_key:crypto.randomUUID()}}));
   notice={phase:'success',message:copy.done};
  }catch(e){
   if(!active())return;if(e.status===401)return onSessionExpired();
   // The answer may have been lost after Hermes acted, so always show what is there now.
   let reloaded=false;try{await read();reloaded=true}catch(again){if(!active())return;if(again.status===401)return onSessionExpired()}
   notice={phase:e.status===409?'conflict':'error',message:failure(e)+(reloaded?' A lista foi atualizada; confira antes de tentar novamente.':' Use Atualizar para conferir o estado atual.')};
  }finally{busy=false;onBusy(false)}
  draw();
 }
 void load();
 return {busy:()=>busy,destroy(){disposed=true}};
}
