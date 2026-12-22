import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {agentIdentity,agentResourceURL} from '../dist/agent-context.js';
const {JSDOM}=await import(process.env.DOERS_UI_DOM_MODULE||'jsdom');
const ui=await import('../dist/agent-admin-ui.js');

const live=await readFile(new URL('../dist/live.js',import.meta.url),'utf8');
const processCode=live.slice(live.indexOf('function renderProcessList('),live.indexOf('function hasPendingActions('));
function panel(api,get){
 const dom=new JSDOM('<main><p id="process-count"></p><div id="process-content"></div></main>');
 const content=dom.window.document.querySelector('main');
 const client=new Function('content','api','get','agentResourceURL','agentIdentity','processToggleMarkup',`
  const agents=[],isSaas=()=>true,refresh={},page=()=> 'processes',render=()=>data?.processes?renderProcessList():content.querySelector('#process-content').replaceChildren(),
    processUsage=()=>'',esc=String,failure=e=>e.message,hasPendingActions=()=>false,
    processQuery='',processCategory='all',selectedProcess='a'.repeat(24),authVersion=1,organizationId='org';
  const user={},authScreen='',isGustavoWorkspace=()=>false,isIntegrationPage=()=>false,status={},count={},
    document=content.ownerDocument,updateRoutineSnapshot=()=>{};
  content.insertAdjacentHTML('beforeend','<span id="access-label"></span>');
  let data,agentId,processActions,contextId=0,requestId=0,loading,error,routineActions,memoryActions;
  ${live.slice(live.indexOf('async function load(){'),live.indexOf('const recoveryKey='))}
  ${live.split('\n').find(line=>line.startsWith('const agentURL='))}
  ${live.slice(live.indexOf('const confirmsAgent='),live.indexOf('function failure('))}
  ${processCode}
  return {select(snapshot){contextId++;agentId=snapshot.profile_id==='default'?'parent':'parent~'+snapshot.profile_id;
    agents.splice(0,agents.length,{id:agentId,parent_id:'parent',profile_id:snapshot.profile_id});
    processActions=new Map();data={processes:snapshot};render()},load,snapshot:()=>data?.processes};
 `)(content,api,get,agentResourceURL,agentIdentity,ui.processToggleMarkup);
 return {...client,content,button:()=>content.querySelector('[data-process-activation]')};
}
const snapshot=(profile_id,enabled=true)=>({organization_id:'org',agent_id:'parent',profile_id,
 processes:[{id:'a'.repeat(24),name:profile_id,enabled,revision:'b'.repeat(64),capabilities:{toggle:true}}]});

test('late activation and detached buttons from A cannot change B',async()=>{
 const response=Promise.withResolvers(),calls=[];
 const app=panel((url,options)=>{calls.push({url,options});return response.promise});
 app.select(snapshot('alpha'));
 const old=app.button(),pending=old.onclick();
 assert.equal(calls[0].url,`/api/agents/parent/processes/${'a'.repeat(24)}/activation?organization_id=org&profile_id=alpha`);
 assert.equal(calls[0].options.body.revision,'b'.repeat(64));
 const beta=snapshot('beta');app.select(beta);const html=app.content.innerHTML;
 response.resolve(snapshot('alpha',false));await pending;
 assert.equal(app.snapshot(),beta);assert.equal(app.content.innerHTML,html);
 await old.onclick();assert.equal(calls.length,1);
});

test('explicit default rejects a response for a different profile',async()=>{
 let url;const app=panel(async path=>{url=path;return snapshot('alpha',false)});
 const root=snapshot('default');app.select(root);await app.button().onclick();
 assert.match(url,/&profile_id=default$/);assert.equal(app.snapshot(),root);
 assert.ok(app.content.querySelector('.live-action-error'));
});

test('initial process load checks the binding even for default',async()=>{
 for(const profile of ['default','alpha']){
  const valid=snapshot(profile);let result=valid;
  const app=panel(null,async url=>url.includes('/processes?')?result:{organization_id:'org',agent_id:'parent',profile_id:profile,routines:[]});
  app.select(valid);await app.load();assert.equal(app.snapshot(),valid);
  for(const mismatch of [{organization_id:'other'},{agent_id:'other'},{profile_id:undefined},{profile_id:profile==='default'?'alpha':'default'}]){
   result={...valid,...mismatch};await app.load();assert.equal(app.snapshot(),undefined);assert.equal(app.button(),null);
  }
 }
});

test('409 reload keeps the confirmed process unless the entire scope matches',async()=>{
 const root=snapshot('default'),next=snapshot('default',false),urls=[];
 let result;
 const app=panel(async()=>{throw Object.assign(new Error('Conflict'),{status:409})},async url=>{urls.push(url);return result});
 app.select(root);
 for(const mismatch of [{organization_id:'other'},{agent_id:'other'},{profile_id:'alpha'},{profile_id:undefined}]){
  result={...next,...mismatch};await app.button().onclick();
  assert.equal(urls.pop(),'/api/agents/parent/processes?organization_id=org&profile_id=default');
  assert.equal(app.snapshot(),root);assert.equal(app.button().dataset.enabled,'false');
  assert.doesNotMatch(app.content.textContent,/versão atual foi carregada/);
 }
 result=next;await app.button().onclick();assert.equal(app.snapshot(),next);assert.equal(app.button().dataset.enabled,'true');
});

function mount(html){const dom=new JSDOM(`<main>${html}</main>`);globalThis.document=dom.window.document;return{dom,form:dom.window.document.querySelector('form')};}

test('memory form reads section and text, refusing secrets, separators and duplicates',()=>{
 const {dom,form}=mount(ui.memoryAddForm());
 assert.equal(form.elements.section.value,'memory');
 assert.match(ui.readMemoryAdd(form).error,/Escreva/);
 form.elements.text.value='  Relatórios às segundas.  ';
 [...form.elements.section].find(input=>input.value==='profile').checked=true;
 assert.deepEqual(ui.readMemoryAdd(form).body,{section:'profile',text:'Relatórios às segundas.'});
 assert.match(ui.readMemoryAdd(form,[{section:'profile',text:'Relatórios às segundas.'}]).error,/já está guardada/);
 assert.equal(ui.readMemoryAdd(form,[{section:'memory',text:'Relatórios às segundas.'}]).error,undefined);
 form.elements.text.value='senha: 123456';assert.match(ui.readMemoryAdd(form).error,/acesso/);
 form.elements.text.value='a\n§\nb';assert.match(ui.readMemoryAdd(form).error,/separador/);
 dom.window.close();
});

test('pending memory form is disabled and labelled as confirming',()=>{
 const {dom,form}=mount(ui.memoryAddForm({pending:true}));
 assert(form.elements.text.disabled);assert.match(form.textContent,/Confirmando/);dom.window.close();
});

test('schedule presets build five-field expressions and validate advanced input',()=>{
 assert.deepEqual(ui.scheduleExpression('weekdays','09:05'),{expression:'5 9 * * 1-5'});
 assert.deepEqual(ui.scheduleExpression('daily','18:30'),{expression:'30 18 * * *'});
 assert.deepEqual(ui.scheduleExpression('weekly','07:00'),{expression:'0 7 * * 1'});
 assert.deepEqual(ui.scheduleExpression('advanced','', ' 0  9 1 * * '),{expression:'0 9 1 * *'});
 assert.match(ui.scheduleExpression('advanced','','0 9 * *').error,/cinco campos/);
 assert.match(ui.scheduleExpression('advanced','','0 9 * * *; rm').error,/cinco campos/);
 assert.match(ui.scheduleExpression('daily','').error,/horário/);
});

test('routine form lists only active processes and builds the exact request body',()=>{
 const processes=[{name:'report',enabled:true},{name:'legacy',enabled:false},{name:'<b>x</b>',enabled:null}];
 const {dom,form}=mount(ui.routineCreateForm({processes,timezone:'America/Recife'}));
 ui.bindScheduleMode(form);
 const options=[...form.querySelectorAll('input[name="skills"]')].map(input=>input.value);
 assert.deepEqual(options,['report','<b>x</b>']);
 assert.equal(form.querySelector('b'),null,'process names are escaped');
 assert.match(form.textContent,/America\/Recife/);
 assert.match(ui.readRoutineCreate(form).error,/nome/);
 form.elements.name.value='Resumo';assert.match(ui.readRoutineCreate(form).error,/Descreva/);
 form.elements.prompt.value='Liste as tarefas abertas.';form.querySelector('input[value="report"]').checked=true;
 assert.deepEqual(ui.readRoutineCreate(form,'America/Recife').body,{name:'Resumo',prompt:'Liste as tarefas abertas.',schedule:{expression:'0 9 * * 1-5',timezone:'America/Recife'},skills:['report']});
 form.elements.schedule_mode.value='advanced';form.elements.schedule_mode.dispatchEvent(new dom.window.Event('change'));
 assert(form.querySelector('[data-time-field]').hidden);assert(!form.querySelector('[data-cron-field]').hidden);
 form.elements.expression.value='15 6 * * 0';assert.equal(ui.readRoutineCreate(form).body.schedule.expression,'15 6 * * 0');
 form.elements.prompt.value='use api_key=abc';assert.match(ui.readRoutineCreate(form).error,/senha ou chave/);
 dom.window.close();
});

test('confirmation resolves true only from the explicit confirm button',async()=>{
 const dom=new JSDOM('<main><button id="origin">x</button></main>');const doc=dom.window.document;doc.querySelector('#origin').focus();
 let pending=ui.confirmAction({title:'Remover?',message:'<img src=x onerror=alert(1)>',confirmLabel:'Remover',documentRef:doc});
 const dialog=doc.querySelector('dialog');assert(dialog);assert.equal(dialog.querySelector('img'),null);
 assert.equal(doc.activeElement,dialog.querySelector('[data-cancel]'),'safe default focus');
 dialog.querySelector('[data-cancel]').click();assert.equal(await pending,false);assert.equal(doc.querySelector('dialog'),null);
 assert.equal(doc.activeElement,doc.querySelector('#origin'));
 pending=ui.confirmAction({title:'Remover?',message:'ok',documentRef:doc});
 doc.querySelector('[data-confirm]').click();assert.equal(await pending,true);
 pending=ui.confirmAction({title:'Remover?',message:'ok',documentRef:doc});
 doc.querySelector('dialog').dispatchEvent(new dom.window.Event('cancel',{cancelable:true}));assert.equal(await pending,false);
 dom.window.close();
});

test('process activation markup respects capability, protection and read-only access',()=>{
 const base={id:'a'.repeat(24),enabled:true,capabilities:{toggle:true}};
 const dom=new JSDOM(`<main>${ui.processToggleMarkup(base)}</main>`);const button=dom.window.document.querySelector('[data-process-activation]');
 assert.equal(button.dataset.enabled,'false');assert.match(button.textContent,/Desativar/);dom.window.close();
 assert.match(ui.processToggleMarkup({...base,enabled:false}),/Ativar processo/);
 assert.match(ui.processToggleMarkup(base,{pending:true}),/disabled/);
 assert.equal(ui.processToggleMarkup(base,{readOnly:true}),'');
 const locked=ui.processToggleMarkup({...base,capabilities:{toggle:false},control_reason:'Este processo é essencial'});
 assert.doesNotMatch(locked,/data-process-activation/);assert.match(locked,/essencial/);
});
