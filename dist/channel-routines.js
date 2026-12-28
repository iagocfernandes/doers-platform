// Routines of a channel: the list, one routine, and the form that creates or edits it.
// The routine runs in the agent. Its report arrives in the channel as a message, and the team answers in the thread.
import {grip} from './side-panel.js';
import {escapeHTML as esc,icon} from './ui.js';

const ZONE='America/Sao_Paulo',MAX_PROMPT=8000,MAX_NAME=80,TEST_EVERY=3000;
const DAYS=['domingo','segunda','terça','quarta','quinta','sexta','sábado'],WEEK=[1,2,3,4,5,6,0];
const both=new Intl.ListFormat('pt-BR',{type:'conjunction'});

/** What people choose, from what the agent stores. A schedule made elsewhere, with other rules, has no kind. */
export function readSchedule(expression){
 const [minute,hour,day,month,week,...rest]=String(expression||'').trim().split(/\s+/);
 if(rest.length||day!=='*'||month!=='*'||!/^\d{1,2}$/.test(minute)||!/^\d{1,2}$/.test(hour)||+minute>59||+hour>23)return null;
 const time=hour.padStart(2,'0')+':'+minute.padStart(2,'0');
 if(week==='*')return {kind:'daily',days:[],time};
 if(week==='1-5')return {kind:'weekdays',days:[],time};
 if(!/^[0-7](,[0-7])*$/.test(week))return null;
 const chosen=new Set(week.split(',').map(value=>+value%7));
 return {kind:'weekly',days:WEEK.filter(value=>chosen.has(value)),time};
}
export function writeSchedule({kind,days,time}){
 const [hour,minute]=time.split(':').map(Number);
 return `${minute} ${hour} * * ${kind==='daily'?'*':kind==='weekdays'?'1-5':[...days].sort().join(',')}`;
}
export const spokenTime=time=>{const [hour,minute]=time.split(':');return +hour+'h'+(minute==='00'?'':minute);};
export function spokenSchedule(schedule){
 const plan=readSchedule(schedule?.expression);if(!plan)return 'Em horário próprio';
 const days=plan.kind==='daily'?'Todo dia':plan.kind==='weekdays'?'Dias úteis':(plan.days[0]%6?'Toda ':'Todo ')+both.format(plan.days.map(day=>DAYS[day]));
 return `${days}, às ${spokenTime(plan.time)}`;
}
/** "hoje, às 9h", in the clock the routine follows. */
export function spokenMoment(value,zone=ZONE,now=new Date()){
 const date=new Date(value||'');if(Number.isNaN(date.getTime()))return '';
 const day=moment=>moment.toLocaleDateString('en-CA',{timeZone:zone}),apart=Math.round((Date.parse(day(date))-Date.parse(day(now)))/864e5);
 const name=apart===0?'hoje':apart===1?'amanhã':apart===-1?'ontem':date.toLocaleDateString('pt-BR',{timeZone:zone,weekday:'long',day:'numeric',month:'long'}).replace('-feira','');
 return `${name}, às ${spokenTime(date.toLocaleTimeString('en-GB',{timeZone:zone,hour:'2-digit',minute:'2-digit'}))}`;
}
const upper=text=>text.charAt(0).toLocaleUpperCase('pt-BR')+text.slice(1);

/**
 * The panel beside the channel. `view()` says what is open: {channel, routine, routines, canManage, channels, people, loading}.
 * `act` runs a change and gives the answer, or throws; `go` changes the address inside the channel.
 */
export function createRoutines({el,kit,act,ask,go,put,head,button,expand=()=>'',said,byMouse,text}){
 const {face,nameOf,idOf}=kit;
 el.innerHTML=grip+'<div class="ch-head"></div><div class="ch-scroll" tabindex="-1"><div class="ch-flow"></div></div>';
 const [top,scroll,body]=['.ch-head','.ch-scroll','.ch-flow'].map(selector=>el.querySelector(selector));
 const busy=new Set(),keys=new Map(),flips=new Map(),trials=new Map();
 let view=()=>null,form=null,draft=null,place='',sure='',sureTimer=0,problem='',made='',testTimer=0,disposed=false;
 const zoneOf=routine=>routine.schedule?.timezone||ZONE;
 // Trying the same request again never repeats what may already be done.
 function keyFor(kind,content={}){
  const same=JSON.stringify(content);if(keys.get(kind)?.same!==same)keys.set(kind,{same,key:crypto.randomUUID()});
  return keys.get(kind).key;
 }
 // A refusal did nothing. Only what was left without an answer may have been done.
 function refused(kind,error){if(error?.status>=400&&error.status<500)keys.delete(kind);}
 const agent=pid=>view().people.find(person=>idOf(person)===pid)||{id:pid,name:pid==='default'?'Agente principal':'Agente'};
 const isOn=routine=>flips.get(routine.id)??routine.enabled;
 const flip=routine=>view().canManage?`<button type="button" class="ch-switch" role="switch" aria-checked="${isOn(routine)}" data-rt="flip" data-routine="${esc(routine.id)}" data-key="flip-${esc(routine.id)}" aria-label="${esc(routine.name)} ligada"></button>`:'';
 const failure=routine=>`Não publicou ${spokenMoment(routine.failed_at,zoneOf(routine))}`;
 const following=routine=>routine.busy?'Preparando a publicação…':!isOn(routine)?'Desligada':routine.next_run_at?'Próxima '+spokenMoment(routine.next_run_at,zoneOf(routine)):'';

 function drawList({routines,canManage}){
  const rows=routines.map(routine=>`<div class="ch-routine${isOn(routine)?'':' is-off'}"><button type="button" data-rt="open" data-routine="${esc(routine.id)}" data-key="routine-${esc(routine.id)}">${face(agent(routine.profile_id))}<span><strong>${esc(routine.name)}</strong><small>${esc(spokenSchedule(routine.schedule))}</small>${routine.failed_at&&!routine.busy?`<small class="is-bad">${esc(failure(routine))}</small>`:`<small>${esc(following(routine))}</small>`}</span></button>${flip(routine)}</div>`).join('');
  const none=`<div class="ch-box"><b>Nenhuma rotina neste canal</b><p>${canManage?'Peça a um agente um relatório ou um aviso no horário que a equipe precisa. Ele publica aqui, e vocês conversam no tópico.':'Quando um agente publicar algo aqui no horário combinado, a rotina dele aparece nesta lista.'}</p></div>`;
  return (rows||none)+alert(problem)+(canManage?`<button type="button" class="ch-wide" data-rt="new" data-key="routine-new">${icon('plus')}Nova rotina</button>`:'');
 }
 const alert=message=>message?`<p class="ch-problem" role="alert">${esc(message)}</p>`:'';
 function drawOne(routine,{canManage}){
  const name=esc(nameOf(agent(routine.profile_id))),off=busy.has(routine.id)?'disabled':'',zone=zoneOf(routine),again=routine.failed_at&&!routine.busy;
  const note=again?`<div class="ch-box"><b class="is-bad">${esc(failure(routine))}</b><p>${name} não conseguiu terminar. O canal não recebeu nada, e só quem cuida das rotinas vê este aviso.</p>${routine.enabled?`<button type="button" class="ch-button" data-rt="run" data-key="routine-run" ${off}>Tentar de novo</button>`:''}</div>`
   :routine.quiet_at&&!routine.busy?`<div class="ch-box"><b>Sem novidade</b><p>${name} trabalhou ${esc(spokenMoment(routine.quiet_at,zone))} e não havia nada novo para publicar.</p></div>`
   :made===routine.id&&routine.enabled&&routine.next_run_at&&!routine.busy&&!routine.publications.length?`<div class="ch-box"><b>Rotina criada</b><p>A primeira publicação sai ${esc(spokenMoment(routine.next_run_at,zone))}.</p></div>`:'';
  const next=routine.busy?'Preparando a publicação…':!isOn(routine)?'Desligada':upper(spokenMoment(routine.next_run_at,zone))||'Sem data';
  const run=again||!isOn(routine)?'':`<button type="button" class="ch-wide" data-rt="run" data-key="routine-run" ${off||routine.busy?'disabled':''}>${routine.busy?'Preparando…':'Publicar uma agora'}</button>${routine.busy?'<p class="ch-soft">Costuma levar um ou dois minutos. Você pode fechar esta tela.</p>':''}`;
  const past=routine.publications.map(item=>`<button type="button" class="ch-past" data-rt="post" data-channel="${esc(item.channel_id)}" data-post="${esc(item.post_id)}" data-key="past-${esc(item.post_id)}">${esc(upper(spokenMoment(item.created_at,zone)))}<span>${item.replies?item.replies===1?'1 resposta':item.replies+' respostas':'Sem respostas'}</span></button>`).join('');
  return `<div class="ch-top">${face(agent(routine.profile_id))}<div><h2>${esc(routine.name)}</h2><p>${name} faz esta rotina</p></div>${flip(routine)}</div>${note}<dl class="ch-facts"><div><dt>O que faz</dt><dd class="is-prompt">${esc(routine.prompt)}</dd></div><div><dt>Quando</dt><dd>${esc(spokenSchedule(routine.schedule))}</dd></div><div><dt>Próxima</dt><dd>${esc(next)}</dd></div></dl>${alert(problem)}${canManage?`<div class="ch-stack">${run}<button type="button" class="ch-wide" data-rt="edit" data-key="routine-edit">Editar</button></div>`:''}${past?`<h3 class="ch-label">Publicações</h3>${past}`:''}${canManage?`<button type="button" class="ch-danger" data-rt="remove" data-key="routine-remove" ${off}>${sure===routine.id?'Toque de novo para excluir':'Excluir rotina'}</button>`:''}`;
 }

 /* The form. What is typed lives here and never in the markup, so a reading does not touch the fields. */
 const blank=({people,channel})=>({id:'',from:channel.id,profile_id:people.length?idOf(people[0]):'',name:'',prompt:'',channel_id:channel.id,schedule:null,kind:'weekly',days:[1],time:'09:00',test:null,problem:''});
 // What the form showed when it opened: only what the person changed from there is sent.
 const saved=({name,prompt,schedule})=>({name,prompt,expression:readSchedule(schedule?.expression)?writeSchedule(readSchedule(schedule.expression)):schedule?.expression});
 function filled(routine,channel){
  const plan=readSchedule(routine.schedule?.expression);
  return {id:routine.id,revision:routine.revision,was:saved(routine),profile_id:routine.profile_id,name:routine.name,prompt:routine.prompt,channel_id:channel.id,schedule:routine.schedule,kind:plan?.kind||'own',days:plan?.days.length?plan.days:[1],time:plan?.time||'09:00',test:null,problem:''};
 }
 const choice=(checked,attributes,label,reach=checked)=>`<button type="button" role="radio" aria-checked="${checked}" tabindex="${reach?0:-1}" ${attributes}>${label}</button>`;
 function drawForm({people,channels}){
  const editing=!!form.id,off=busy.has('form')?'disabled':'',testing=form.test?.status==='running',kinds=[['daily','Todo dia'],['weekdays','Dias úteis'],['weekly','Na semana']];
  const who=editing?`<div class="ch-field"><span class="ch-title">Quem faz</span><p class="ch-doer">${face(agent(form.profile_id))}${esc(nameOf(agent(form.profile_id)))}</p></div>`
   :`<div class="ch-field"><span class="ch-title" id="ch-who">Quem faz</span><div class="ch-doers" role="radiogroup" aria-labelledby="ch-who">${people.map(person=>choice(idOf(person)===form.profile_id,`data-rt="who" data-value="${esc(idOf(person))}" data-key="who-${esc(idOf(person))}"`,face(person)+`<span>${esc(nameOf(person))}</span>`)).join('')}</div></div>`;
  const test=form.test;
  const preview=!test?'':`<div class="ch-preview" data-ch-preview><p class="ch-soft">${icon('shield')}Só você vê este teste. Nada foi publicado.</p>${testing?`<p class="ch-working">${esc(nameOf(agent(test.profile_id)))} está preparando…</p><p class="ch-soft">É o trabalho de verdade, só que sem publicar. Costuma levar um ou dois minutos.</p>`:test.status==='done'?`<div class="ch-text">${text(test.text)}</div>`:test.status==='quiet'?'<p>Não havia novidade. No canal, nada seria publicado.</p>':'<p>O agente não conseguiu terminar este teste. Ajuste o pedido e teste de novo.</p>'}</div>`;
  return `<form class="ch-routine-form" data-rt-form novalidate>${who}
<div class="ch-field"><label for="rt-prompt">O que fazer</label><textarea id="rt-prompt" data-rt-field="prompt" data-key="rt-prompt" maxlength="${MAX_PROMPT}" aria-describedby="rt-prompt-help" placeholder="Compare os contatos desta semana com os da anterior e diga o que mudou."></textarea><small id="rt-prompt-help">Peça como pediria a um colega. Se não houver novidade, dá para pedir que ele não publique.</small></div>
<div class="ch-field"><span class="ch-title" id="ch-when">Quando</span>${form.kind==='own'?'<p class="ch-soft">Esta rotina segue um horário próprio. Ele continua igual, a menos que você escolha outro.</p>':''}<div class="ch-segments" role="radiogroup" aria-labelledby="ch-when">${kinds.map(([kind,label],index)=>choice(form.kind===kind,`data-rt="kind" data-value="${kind}" data-key="kind-${kind}"`,label,form.kind===kind||form.kind==='own'&&!index)).join('')}</div>${form.kind==='weekly'?`<div class="ch-days" role="group" aria-label="Dias da semana">${WEEK.map(day=>`<button type="button" aria-pressed="${form.days.includes(day)}" data-rt="day" data-value="${day}" data-key="day-${day}" aria-label="${DAYS[day]}">${DAYS[day][0].toUpperCase()}</button>`).join('')}</div>`:''}${form.kind==='own'?'':'<label class="ch-clock">às <input type="time" data-rt-field="time" data-key="rt-time"></label>'}</div>
<div class="ch-field"><label for="rt-name">Nome <span class="ch-soft">(opcional)</span></label><input type="text" id="rt-name" data-rt-field="name" data-key="rt-name" maxlength="${MAX_NAME}" autocomplete="off" placeholder="Relatório da semana"></div>
<div class="ch-field"><label for="rt-channel">Onde publicar</label><select id="rt-channel" data-rt-field="channel_id" data-key="rt-channel" aria-describedby="rt-channel-help">${channels.map(item=>`<option value="${esc(item.id)}"># ${esc(item.name)}</option>`).join('')}</select><small id="rt-channel-help">Toda a empresa vê o que sai no canal. Contas pessoais, como Gmail e Agenda, não entram em rotina.</small></div>
${preview}${alert(form.problem)}<div class="ch-stack"><button type="submit" class="ch-wide is-strong" data-key="rt-save" ${off}>${off?editing?'Salvando…':'Criando…':editing?'Salvar':'Criar rotina'}</button><button type="button" class="ch-wide" data-rt="test" data-key="rt-test" ${testing||busy.has('test')?'disabled':''}>${test&&!testing?'Testar de novo':'Testar antes'}</button></div></form>`;
 }
 function fill(){for(const field of body.querySelectorAll('[data-rt-field]')){const value=form[field.dataset.rtField];if(field.value!==value)field.value=value;}}

 function paint(){
  const now=view();el.hidden=!now?.routine;
  if(el.hidden){place='';leaveForm();return;}
  const {channel,routine,routines,canManage,loading}=now,[,editing,id]=/^rotina-(editar-)?([0-9a-f-]{36})$/.exec(routine)||[],one=routines.find(item=>item.id===id);
  const writes=canManage&&(routine==='rotina-nova'||editing&&one),up=writes?editing?'rotina-'+id:'rotinas':'rotinas',key=channel.id+routine;
  if(place!==key){leaveForm();problem='';sure='';if(made&&made!==id)made='';}
  if(writes&&!form){
   form=editing?filled(one,channel):draft?.from===channel.id?draft:blank(now);
   // A test goes on while the person is elsewhere, and is still here when they come back.
   form.test=trials.get(trialOf(form))||null;trials.delete(trialOf(form));follow(form);
  }
  if(writes&&form.stale&&one&&one.revision!==form.revision)rebase(one);
  if(writes&&!form.profile_id&&now.people.length)form.profile_id=idOf(now.people[0]);
  const title=writes?editing?'Editar rotina':'Nova rotina':routine==='rotinas'?'Rotinas':'Rotina',target=writes&&now.channels.find(item=>item.id===form.channel_id)||channel;
  const back=routine==='rotinas'?button('close-routines','Voltar para o canal',kit.BACK_ICON,'ch-back'):`<button type="button" class="cv-icon" data-rt="up" data-value="${up}" data-key="routine-up" aria-label="Voltar" title="Voltar">${kit.BACK_ICON}</button>`;
  put(top,head(title,(routine==='rotinas'?'Publicam':'Publica')+' em #'+target.name,{back,end:expand()+button('close-routines','Fechar rotinas',icon('close'),'ch-close')}));
  put(body,loading?'<div class="ch-loading" role="status"><span class="oa-sr-only">Abrindo as rotinas…</span><i></i><i></i></div>':writes?drawForm(now):routine==='rotinas'?drawList(now):one?drawOne(one,now):`<div class="ch-box"><b>Esta rotina não está mais aqui</b><p>Ela foi excluída ou passou para outro canal.</p></div>`);
  if(form)fill();
  if(place!==key){scroll.scrollTop=0;place=key;}
 }
 // Someone else changed it meanwhile: the notice comes first, what they changed appears here, and what this person changed stays.
 function rebase(routine){
  const {was}=form,time=form.kind==='own'?form.schedule?.expression:writeSchedule(form),fresh=filled(routine,{id:form.channel_id});
  for(const field of ['name','prompt'])if(form[field].trim()===was[field])form[field]=fresh[field];
  if(time===was.expression)Object.assign(form,{schedule:fresh.schedule,kind:fresh.kind,days:fresh.days,time:fresh.time});
  Object.assign(form,{was:fresh.was,revision:fresh.revision,stale:false});
 }
 const trialOf=({id,from})=>id||from;
 function leaveForm(){
  if(!form)return;
  // What was typed for a new routine waits for the person to come back. An edit starts again from what is saved.
  if(!form.id&&!form.saved)draft={...form,problem:''};
  if(form.test&&!form.saved&&(!form.id||form.test.status==='running'))trials.set(trialOf(form),form.test);
  form=null;clearTimeout(testTimer);
 }
 const current=id=>view()?.routines?.find(item=>item.id===id);
 async function change(id,action,payload,after){
  if(busy.has(id))return;
  busy.add(id);problem='';paint();
  try{const result=await act(action,payload);if(!disposed){keys.delete(id+action);after?.(result);}}
  catch(error){refused(id+action,error);if(!disposed&&error?.name!=='AbortError')problem=String(error?.message||'Não foi possível concluir. Tente de novo.');}
  finally{busy.delete(id);}
  if(!disposed)paint();
 }
 function toggle(target,routine){
  const enabled=!isOn(routine);if(flips.has(routine.id))return;
  flips.set(routine.id,enabled);
  // The switch moves at once; the drawing waits for the end of the movement.
  target.setAttribute('aria-checked',String(enabled));problem='';
  const body={enabled,revision:routine.revision};
  void Promise.allSettled([act('channel_routine_update',{routine_id:routine.id,body:{...body,idempotency_key:keyFor(routine.id+'flip',body)}}),new Promise(done=>setTimeout(done,260))]).then(([result])=>{
   flips.delete(routine.id);keys.delete(routine.id+'flip');if(disposed)return;
   if(result.status==='rejected'&&result.reason?.name!=='AbortError')problem=String(result.reason?.message||'Não foi possível mudar agora. Tente de novo.');
   paint();
  });
 }
 const missing=()=>!form.prompt.trim()?['Diga o que o agente deve fazer.','rt-prompt']:form.kind==='weekly'&&!form.days.length?['Escolha pelo menos um dia.','day-1']:form.kind!=='own'&&!/^\d\d:\d\d$/.test(form.time)?['Escolha o horário.','rt-time']:null;
 function complain([message,key]){form.problem=message;paint();body.querySelector(`[data-key="${key}"]`)?.focus();}
 async function save(){
  if(busy.has('form'))return;
  const lack=missing();if(lack){complain(lack);return;}
  const mine=form,prompt=mine.prompt.trim(),name=mine.name.trim()||[...prompt.split(/\s+/).slice(0,5).join(' ')].slice(0,MAX_NAME).join('');
  const schedule=mine.kind==='own'?mine.schedule:{expression:writeSchedule(mine),timezone:mine.schedule?.timezone||ZONE},from=view().channel.id;
  const {was}=mine,wanted={name,prompt,schedule};
  // An edit sends only what the person changed: the rest stays as the agent has it, even if someone else changed it.
  if(mine.id){
   if(name===was.name)delete wanted.name;if(prompt===was.prompt)delete wanted.prompt;if(schedule.expression===was.expression)delete wanted.schedule;
   if(mine.channel_id!==from)wanted.channel_id=mine.channel_id;
   if(!Object.keys(wanted).length){go('rotina-'+mine.id,{back:true});return;}
  }
  const content=mine.id?{...wanted,revision:mine.revision}:{...wanted,profile_id:mine.profile_id};
  busy.add('form');mine.problem='';paint();
  try{
   const result=await act(mine.id?'channel_routine_update':'channel_routine_create',{channel_id:mine.id?from:mine.channel_id,...(mine.id?{routine_id:mine.id}:{}),body:{...content,idempotency_key:keyFor('form',{...content,channel:mine.channel_id})}});
   if(disposed)return;
   keys.delete('form');mine.saved=true;if(!mine.id){draft=null;made=result.routine_id;}
   busy.delete('form');
   if(form===mine)go('rotina-'+result.routine_id,{replace:true,channel:result.channel.id});
  }catch(error){
   refused('form',error);if(disposed||error?.name==='AbortError')return;
   mine.problem=String(error?.message||'Não foi possível salvar. Tente de novo.');
   mine.stale=error?.code==='stale_revision';
  }finally{busy.delete('form');}
  if(!disposed)paint();
 }
 async function test(){
  if(!form.prompt.trim()){complain(missing());return;}
  const mine=form,body={profile_id:mine.profile_id,prompt:mine.prompt.trim()};
  busy.add('test');mine.problem='';paint();
  try{const result=await ask('channel_routine_test',{body:{...body,idempotency_key:keyFor('test',body)}});if(result?.test)mine.test=result.test;keys.delete('test');}
  catch(error){refused('test',error);if(error?.name!=='AbortError')mine.problem=String(error?.message||'Não foi possível testar agora. Tente de novo.');}
  finally{busy.delete('test');}
  if(disposed)return;
  // Who left before this answer finds the test on coming back.
  if(form!==mine&&mine.test&&!mine.saved){if(form&&trialOf(form)===trialOf(mine))form.test=mine.test;else trials.set(trialOf(mine),mine.test);}
  paint();if(form&&(form===mine||form.test===mine.test)){show();follow(form);}
 }
 const show=()=>body.querySelector(form?.problem?'.ch-problem':'[data-ch-preview]')?.scrollIntoView?.({block:'nearest'});
 function follow(mine){
  clearTimeout(testTimer);if(disposed||form!==mine||mine.test?.status!=='running')return;
  testTimer=setTimeout(async()=>{
   try{const result=await ask('channel_routine_test_get',{test_id:mine.test.id});if(form===mine&&result?.test)mine.test=result.test;}
   catch(error){if([403,404].includes(error?.status)&&form===mine)mine.test={...mine.test,status:'failed'};}
   if(disposed||form!==mine)return;
   if(mine.test.status!=='running'){paint();show();said('O teste ficou pronto');}
   follow(mine);
  },TEST_EVERY);
 }

 function click(event){
  const target=event.target.closest('[data-rt]');if(!target||target.disabled)return;
  const {rt:what,value}=target.dataset,id=target.dataset.routine||/[0-9a-f-]{36}$/.exec(view().routine)?.[0]||'',routine=current(id);
  if(what==='open')go('rotina-'+id);
  else if(what==='new')go('rotina-nova');
  else if(what==='edit')go('rotina-editar-'+id);
  else if(what==='up')go(value,{back:true});
  else if(what==='post')go(target.dataset.post,{channel:target.dataset.channel});
  else if(what==='flip'&&routine)toggle(target,routine);
  else if(what==='run')void change(id,'channel_routine_run',{routine_id:id,body:{idempotency_key:keyFor(id+'channel_routine_run')}},()=>said('A publicação está sendo preparada'));
  else if(what==='remove'){
   clearTimeout(sureTimer);
   if(sure!==id){sure=id;sureTimer=setTimeout(()=>{sure='';if(!disposed)paint();},4000);paint();return;}
   sure='';void change(id,'channel_routine_remove',{routine_id:id,body:{idempotency_key:keyFor(id+'channel_routine_remove')}},()=>{if(view()?.routine==='rotina-'+id)go('rotinas',{back:true});said('Rotina excluída');});
  }
  else if(what==='test')void test();
  else if(form){
   if(what==='who')form.profile_id=value;
   else if(what==='kind')form.kind=value;
   else if(what==='day')form.days=form.days.includes(+value)?form.days.filter(day=>day!==+value):[...form.days,+value];
   form.problem='';paint();
  }
 }
 function input(event){const name=event.target.dataset.rtField;if(!name||!form)return;form[name]=event.target.value;if(name==='channel_id')paint();}
 function keydown(event){
  const option=event.target.closest?.('[role="radio"]'),step={ArrowRight:1,ArrowDown:1,ArrowLeft:-1,ArrowUp:-1}[event.key];if(!option||!step)return;
  event.preventDefault();const all=[...option.parentElement.children],next=all[(all.indexOf(option)+step+all.length)%all.length],{key}=next.dataset;
  next.click();body.querySelector(`[data-key="${CSS.escape(key)}"]`)?.focus();
 }
 el.addEventListener('click',click);el.addEventListener('input',input);el.addEventListener('keydown',keydown);
 el.addEventListener('submit',event=>{if(!event.target.matches('[data-rt-form]'))return;event.preventDefault();event.stopPropagation();void save();});
 return {
  watch(source){view=source;},
  paint,
  focus(){const field=form&&!form.id&&byMouse()&&body.querySelector('#rt-prompt');(field||scroll).focus({preventScroll:true});},
  destroy(){disposed=true;clearTimeout(testTimer);clearTimeout(sureTimer);},
 };
}
