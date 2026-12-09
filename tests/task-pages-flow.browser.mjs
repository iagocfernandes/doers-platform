import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
const child=spawn(process.env.DOERS_TEST_PYTHON||'python3',['-c',"import runpy;runpy.run_path('tests/serve-task-pages-fixture.py',run_name='__main__')"],{stdio:['ignore','pipe','inherit']});
let port='';for await (const chunk of child.stdout){port+=chunk.toString();if(port.includes('\n'))break;}
assert.match(port.trim(),/^\d+$/);const base='http://127.0.0.1:'+port.trim();
const {chromium}=await import(process.env.DOERS_BROWSER_MODULE||'playwright');
const browser=await chromium.launch({headless:true,...(process.env.DOERS_BROWSER_EXECUTABLE?{executablePath:process.env.DOERS_BROWSER_EXECUTABLE}:{})});
try{
 const page=await browser.newPage({viewport:{width:1100,height:800}}),errors=[];page.on('pageerror',e=>errors.push(e.message));
 page.setDefaultTimeout(10_000);
 await page.route('**/fixture.html',r=>r.fulfill({contentType:'text/html',body:`<!doctype html><html lang="pt-BR"><meta charset="utf-8"><style>*{box-sizing:border-box}body{font-family:Arial;margin:0}</style><link rel="stylesheet" href="/dist/work-ui.css"><link rel="stylesheet" href="/dist/work-date-picker.css"><link rel="stylesheet" href="/dist/task-page-editor.css"><main></main><script type="module">import {mountWork} from '/dist/work-ui.js';const api=async(u,o={})=>{const r=await fetch(u,{...o,headers:{'Content-Type':'application/json'},body:o.body?JSON.stringify(o.body):undefined});const d=await r.json();if(!r.ok)throw Object.assign(Error(d.detail.message),{status:r.status});return d;};window.api=api;window.mount=readOnly=>mountWork(document.querySelector('main'),{api,url:p=>'/fixture-work'+p,profiles:[{id:'default',name:'Steve'}],readOnly});window.ui=mount(false);</script>`}));
 await page.goto(base+'/fixture.html');await page.getByRole('button',{name:'Nova tarefa',exact:true}).click();
 await page.getByRole('textbox',{name:'Título',exact:true}).fill('Lançar campanha');
 const editor=page.locator('.tiptap');await editor.fill('Briefing da campanha');await page.keyboard.press('Enter');await page.keyboard.type('Revisar proposta');
 await page.getByRole('button',{name:'Inserir e formatar conteúdo',exact:true}).click();await page.getByRole('button',{name:'Lista de tarefas',exact:true}).click();await editor.locator('input').check();
 await page.keyboard.press('ControlOrMeta+End');await page.keyboard.press('Enter');await page.keyboard.press('Enter');await page.getByRole('button',{name:'Inserir e formatar conteúdo',exact:true}).click();await page.getByRole('button',{name:'Inserir tabela',exact:true}).click();
 await editor.locator('th').first().click();await page.keyboard.type('Canal');await page.keyboard.press('Tab');await page.keyboard.type('Investimento');
 const saved = page.getByRole('status').filter({hasText: 'Todas as alterações salvas'});
 await saved.waitFor();
 const parent=(await page.evaluate(()=>api('/fixture-work'))).work_items[0];assert.equal(parent.title,'Lançar campanha');assert(parent.document.content.some(n=>n.type==='table'));assert(parent.document.content.some(n=>n.type==='taskList'));assert.match(parent.description,/Briefing/);
 // Navigate while the parent has an unsaved edit; its draft must survive the child page.
 await page.getByRole('textbox',{name:'Título',exact:true}).fill('Lançar campanha — rascunho');
 const pageMenu = page.locator('summary[aria-label="Opções da página"]');
 await pageMenu.click();
 await page.getByRole('button', {name: 'Adicionar subtarefa', exact: true}).click();
 await page.getByRole('textbox',{name:'Título',exact:true}).fill('Preparar criativos');
 await editor.fill('Criar três variações');
 await saved.waitFor();
 await page.waitForFunction(async()=>{const d=await api('/fixture-work');return d.work_items.length===2;});
 const tasks=(await page.evaluate(()=>api('/fixture-work'))).work_items;const sub=tasks.find(t=>t.parent_id===parent.id);assert.equal(sub.title,'Preparar criativos');
 await page.locator('.wk-parent-link').click();
 await editor.locator('table').waitFor();
 assert.equal(await page.getByRole('textbox',{name:'Título',exact:true}).inputValue(),'Lançar campanha — rascunho');
 await page.getByText('Subtarefas · 1', {exact: true}).click();
 await page.locator('.wk-subtask-list').getByRole('button', {name: /Preparar criativos/}).waitFor();
 await page.getByRole('button', {name: 'Tela inteira', exact: true}).click();
 assert.equal(await page.locator('.wk-expanded').count(),1);
 assert.equal(await editor.locator('table').count(),1);
 await page.waitForFunction(async()=>{const d=await api('/fixture-work');return d.work_items.some(t=>t.title==='Lançar campanha — rascunho');});
 await page.reload();await page.getByRole('button',{name:'Lançar campanha — rascunho',exact:true}).click();await editor.waitFor();assert.match(await editor.innerText(),/Investimento/);assert.equal(await editor.locator('input:checked').count(),1);
 await page.evaluate(()=>{ui.destroy();ui=mount(true);});await page.getByRole('button',{name:'Lançar campanha — rascunho',exact:true}).click();await editor.waitFor();assert.equal(await editor.getAttribute('contenteditable'),'false');
 await pageMenu.click();
 assert.equal(await page.getByRole('button', {name: 'Adicionar subtarefa', exact: true}).count(),0);
 assert.deepEqual(errors,[]);console.log('PASS: real SQLite persistence, task page, rich text, checklist, table, child links, draft navigation, expanded page, reload and read-only');
}finally{await browser.close();child.kill();}
