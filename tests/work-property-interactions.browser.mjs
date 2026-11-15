import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
// Extend the existing disposable SQLite fixture with its catalog routes.
const python=`from pathlib import Path\ns=Path('tests/serve-task-pages-fixture.py').read_text()\ns=s.replace("            try:\\n                result=office.request", "            if suffix and suffix[0] in ('projects', 'properties', 'views'):\\n                operation=suffix[0] + ('_update' if len(suffix)>1 else '_create')\\n                args={'body':body}\\n                if len(suffix)>1: args['entity_id']=suffix[1]\\n            try:\\n                result=office.request")\nexec(compile(s, 'tests/serve-task-pages-fixture.py', 'exec'), {'__name__':'__main__', '__file__':'tests/serve-task-pages-fixture.py'})`;
const child=spawn(process.env.DOERS_TEST_PYTHON||'python3',['-c',python],{stdio:['ignore','pipe','inherit']});
let port='';for await(const chunk of child.stdout){port+=chunk.toString();if(port.includes('\n'))break;}assert.match(port.trim(),/^\d+$/);const base='http://127.0.0.1:'+port.trim();
const {chromium}=await import(process.env.DOERS_BROWSER_MODULE||'playwright');const browser=await chromium.launch({headless:true,...(process.env.DOERS_BROWSER_EXECUTABLE?{executablePath:process.env.DOERS_BROWSER_EXECUTABLE}:{})});
try{
 const page=await browser.newPage({viewport:{width:1280,height:800}}),errors=[];page.on('pageerror',e=>errors.push(e.message));page.setDefaultTimeout(5000);
 await page.route('**/fixture.html',r=>r.fulfill({contentType:'text/html',body:`<!doctype html><meta charset="utf-8"><style>*{box-sizing:border-box}body{font-family:Arial;margin:0}</style><link rel="stylesheet" href="/dist/work-ui.css"><link rel="stylesheet" href="/dist/work-date-picker.css"><link rel="stylesheet" href="/dist/work-property-picker.css"><link rel="stylesheet" href="/dist/task-page-editor.css"><main></main><script type="module">
 import {mountWork} from '/dist/work-ui.js';const api=async(u,o={})=>{const r=await fetch(u,{...o,headers:{'Content-Type':'application/json'},body:o.body?JSON.stringify(o.body):undefined});const d=await r.json();if(!r.ok)throw Object.assign(Error(d.detail?.message||'Erro'),{status:r.status});return d;};window.api=api;window.mount=readOnly=>mountWork(document.querySelector('main'),{api,url:p=>'/fixture-work'+p,profiles:[{id:'default',name:'Steve'}],readOnly});window.ui=mount(false);
 </script>`}));
 await page.goto(base+'/fixture.html');await page.waitForFunction(()=>window.ui);
 const seed=await page.evaluate(async()=>{const create=(path,body)=>api('/fixture-work'+path,{method:'POST',body:{...body,idempotency_key:crypto.randomUUID()}});const project=(await create('/projects',{name:'Lançamento',status:'active'})).item;const props=[];for(const [name,type,options] of [['Canal','select',['Site','Email']],['Etiquetas','multi_select',['A','B']],['Esforço','number',[]],['Observação','text',[]],['Aprovado','checkbox',[]],['Marco','date',[]]])props.push((await create('/properties',{name,type,options})).item);const task=(await create('',{title:'Campanha',status:'todo'})).item;const view=(await create('/views',{name:'Completa',layout:'table',config:{visible_properties:props.map(p=>p.id)}})).item;return {project,props,task,view};});
 await page.evaluate(()=>ui.refresh());await page.locator('[data-property-field="priority"]').waitFor();
 const read=()=>page.evaluate(async id=>(await api('/fixture-work/'+id)).item,seed.task.id);
 const choose=async(field,label)=>{await page.locator(`[data-property-task="${seed.task.id}"][data-property-field="${field}"]`).click();await page.getByRole('option',{name:label,exact:true}).click();await page.locator('[data-work-property-popup]').waitFor({state:'detached'});};
 await choose('priority','Alta');assert.equal((await read()).priority,'high');
 await choose('project_id','Lançamento');assert.equal((await read()).project_id,seed.project.id);
 await choose('assignee_profile_id','Steve');assert.equal((await read()).assignee_profile_id,'default');
 await choose('status','Em andamento');assert.equal((await read()).status,'in_progress');assert.equal(await page.locator('.wk-task-page').count(),0);
 await page.locator('[name="selectedView"]').selectOption(seed.view.id);
 const p=Object.fromEntries(seed.props.map(x=>[x.name,x.id]));
 await choose('prop:'+p.Canal,'Site');
 await page.locator(`[data-property-field="prop:${p.Etiquetas}"]`).click();await page.getByRole('option',{name:'A',exact:true}).click();await page.getByRole('button',{name:'Aplicar',exact:true}).click();
 for(const [name,value] of [['Esforço','3.5'],['Observação','Revisar']]){await page.locator(`[data-property-field="prop:${p[name]}"]`).click();await page.locator('.wk-property-picker input').fill(value);await page.getByRole('button',{name:'Aplicar',exact:true}).click();await page.locator('[data-work-property-popup]').waitFor({state:'detached'});}
 await page.locator(`[data-property-field="prop:${p.Aprovado}"]`).click();await page.getByRole('button',{name:'Sim',exact:true}).click();await page.locator('[data-work-property-popup]').waitFor({state:'detached'});
 assert.deepEqual((await read()).property_values,{[p.Canal]:'Site',[p.Etiquetas]:['A'],[p.Esforço]:3.5,[p.Observação]:'Revisar',[p.Aprovado]:true});
 const editDate=async(name,date,time,action='apply')=>{await page.locator(`[data-date-open="${name}"]`).click();assert.match(await page.locator('.wk-date-picker').innerText(),/Horário de Brasília/);await page.locator('[data-date-text]').fill(date);await page.locator('[data-date-time]').fill(time);await page.locator(`[data-date-action="${action}"]`).last().click();};
 await editDate(`cell:${seed.task.id}:due_at`,'25/12/2026','10:30');await page.waitForFunction(async id=>(await api('/fixture-work/'+id)).item.due_at==='2026-12-25T13:30:00Z',seed.task.id);
 const beforeCancel=await read();await editDate(`cell:${seed.task.id}:due_at`,'26/12/2026','11:00','cancel');assert.equal((await read()).revision,beforeCancel.revision);
 await editDate(`cell:${seed.task.id}:${p.Marco}`,'15/11/2026','09:15');await page.waitForFunction(async ([id,prop])=>(await api('/fixture-work/'+id)).item.property_values[prop]==='2026-11-15T12:15:00Z',[seed.task.id,p.Marco]);
 await editDate(`cell:${seed.task.id}:${p.Marco}`,'15/11/2026','09:15','clear');await page.waitForFunction(async ([id,prop])=>!(await api('/fixture-work/'+id)).item.property_values[prop],[seed.task.id,p.Marco]);
 await page.getByRole('button',{name:'Campanha',exact:true}).click();await page.locator('.wk-task-page').waitFor();
 await page.locator('[data-property-draft][data-property-field="priority"]').click();await page.getByRole('option',{name:'Urgente',exact:true}).click();assert.equal((await read()).priority,'high');
 await page.locator('[data-wk-detail=properties] summary').click();
 await page.locator(`[data-property-draft][data-property-field="prop:${p.Canal}"]`).click();await page.getByRole('option',{name:'Email',exact:true}).click();
 await page.locator(`[data-property-draft][data-property-field="prop:${p.Etiquetas}"]`).click();await page.getByRole('option',{name:'B',exact:true}).click();await page.getByRole('button',{name:'Aplicar',exact:true}).click();
 await page.locator(`[data-property-draft][data-property-field="prop:${p.Aprovado}"]`).click();await page.getByRole('button',{name:'Não',exact:true}).click();
 assert.equal((await read()).property_values[p.Canal],'Site');
 await page.getByRole('button',{name:'Salvar',exact:true}).click();await page.waitForFunction(async ([id,prop])=>{const item=(await api('/fixture-work/'+id)).item;return item.priority==='urgent'&&item.property_values[prop]==='Email';},[seed.task.id,p.Canal]);
 const savedDraft=(await read()).property_values;assert.deepEqual(savedDraft[p.Etiquetas],['A','B']);assert.equal(savedDraft[p.Aprovado],false);
 await page.getByRole('button',{name:'Fechar',exact:true}).first().click();await page.locator('[data-layout="board"]').click();
 let handle=page.locator(`[data-work-drag="${seed.task.id}"]`);await handle.focus();await page.keyboard.press('Space');await page.keyboard.press('ArrowRight');await page.keyboard.press('Enter');await page.waitForFunction(async id=>(await api('/fixture-work/'+id)).item.status==='waiting',seed.task.id);
 handle=page.locator(`[data-work-drag="${seed.task.id}"]`);const from=await handle.boundingBox();const target=page.locator('[data-status-drop="todo"]');await target.scrollIntoViewIfNeeded();const to=await target.boundingBox();const from2=await handle.boundingBox();await page.mouse.move(from2.x+8,from2.y+8);await page.mouse.down();await page.mouse.move(to.x+30,to.y+80,{steps:5});await page.mouse.up();await page.waitForFunction(async id=>(await api('/fixture-work/'+id)).item.status==='todo',seed.task.id);
 handle=page.locator(`[data-work-drag="${seed.task.id}"]`);await handle.focus();await page.keyboard.press('Space');await page.keyboard.press('ArrowRight');await page.keyboard.press('ArrowRight');await page.keyboard.press('ArrowRight');await page.keyboard.press('Enter');await page.locator('.wk-task-page').waitFor();assert.equal((await read()).status,'todo');assert.match(await page.locator('.wk-alert').innerText(),/resultado/i);assert.equal(await page.locator('[data-wk-detail=execution]').evaluate(el=>el.open),true);assert.equal(await page.locator('[name=outcome]').evaluate(el=>el===document.activeElement),true);
 await page.evaluate(()=>{ui.destroy();ui=mount(true)});await page.locator('[data-layout="board"]').click();assert.equal(await page.locator('[data-work-drag]').count(),0);assert.equal(await page.locator('[data-property-field]').count(),0);
 assert.deepEqual(errors,[]);console.log('PASS: SQLite, inline properties, drafts, drag, outcome guard and read-only');
}finally{await browser.close();child.kill();}
