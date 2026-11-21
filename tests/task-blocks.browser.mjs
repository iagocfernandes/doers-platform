// Real editor interactions against synthetic data only.
import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
const {chromium}=await import(process.env.DOERS_BROWSER_MODULE||'playwright');
const browser=await chromium.launch({headless:true,executablePath:process.env.DOERS_BROWSER_EXECUTABLE||undefined});
const output=process.env.DOERS_SCREENSHOT_DIR||'/tmp/doers-task-blocks';await mkdir(output,{recursive:true});
try {for(const width of [1470,390]){
 const page=await browser.newPage({viewport:{width,height:950}}),errors=[];page.on('pageerror',e=>errors.push(e.message));
 await page.goto((process.env.DOERS_FIXTURE_BASE_URL||'http://127.0.0.1:8879')+'/dist/index.html');
 await page.evaluate(async()=>{
  document.body.innerHTML='<main style="max-width:760px;margin:60px auto;padding:30px"><h1>Página da tarefa</h1><div id="fixture-editor"></div></main>';
  const css=document.createElement('link');css.rel='stylesheet';css.href='/dist/task-page-editor.css';document.head.append(css);
  const {mountTaskEditor}=await import('/dist/vendor/task-page-editor.js');window.changes=[];window.linkedCalls=[];
  window.fixture=mountTaskEditor(document.querySelector('#fixture-editor'),{
   document:{type:'doc',content:[{type:'paragraph',attrs:{blockId:'11111111-1111-4111-8111-111111111111'},content:[{type:'text',text:'Texto inicial'}]},{type:'paragraph',content:[{type:'text',text:'Segundo bloco'}]}]},
   onChange:(doc,text)=>window.changes.push({doc,text}),
   linkedViews:{
    properties:()=>[{id:'company',name:'Empresa',type:'text'},{id:'approved',name:'Aprovada',type:'checkbox'},
      {id:'category',name:'Etapa',type:'select'},{id:'release',name:'Lançamento',type:'date'}],
    projectName:id=>id==='fixture-project'?'Marca':null,
    assigneeName:row=>row.assignee_user_id==='fixture-user'?'Nina':null,
    list:()=>[{id:'22222222-2222-4222-8222-222222222222',name:'Entregas da equipe'}],
    rows:async(id,opts)=>{
     window.linkedCalls.push({id,offset:opts.offset});
     return {view:{name:'Entregas da equipe',layout:window.fixtureLayout||'table',
      config:{visible_properties:['company'],...window.fixtureConfig}},
      rows:[{id:'task-a',title:'Preparar proposta',status:'waiting',priority:'high',due_at:null,
       project_id:'fixture-project',assignee_user_id:'fixture-user',
       property_values:{company:'Acme',approved:false,category:'Proposta',release:'2026-11-21T01:30:00+00:00'}}],has_more:false};
    },open:id=>window.openedTask=id
   }
  });
 });
 const editor=page.locator('.tiptap');await editor.waitFor();assert.equal(await page.evaluate(()=>window.changes.length),0,'opening does not save');
 await editor.locator('p').first().click();await page.keyboard.press('End');await page.keyboard.type(' editado');await page.keyboard.press('Enter');await page.keyboard.type('/titulo');
 await page.getByRole('option',{name:'Título 2',exact:true}).click();await page.keyboard.type('Próximos passos');assert.equal(await editor.locator('h2').textContent(),'Próximos passos');
 let model=await page.evaluate(()=>window.fixture.getJSON());assert.equal(model.content[0].attrs.blockId,'11111111-1111-4111-8111-111111111111','text editing keeps block identity');
 const ids=[];function visit(node){if(!['doc','text','hardBreak'].includes(node.type)){assert(node.attrs?.blockId);ids.push(node.attrs.blockId);}node.content?.forEach(visit);}visit(model);assert.equal(new Set(ids).size,ids.length,'split has fresh unique identities');
 await page.keyboard.press('Enter');await page.keyboard.type('/tabela');await page.getByRole('option',{name:'Tabela simples',exact:true}).click();assert.equal(await editor.locator('table tr').count(),3);
 await editor.locator('p').last().click();await page.keyboard.press('End');await page.keyboard.press('Enter');await page.keyboard.type('/visual');await page.getByRole('option',{name:'Visualização vinculada de tarefas',exact:true}).click();await page.getByRole('option',{name:'Entregas da equipe',exact:true}).click();await page.locator('.task-linked-view').getByRole('button',{name:'Preparar proposta',exact:true}).waitFor();
 assert.equal(await page.locator('.task-linked-view th').last().textContent(),'Empresa');assert.equal(await page.locator('.task-linked-view td').last().textContent(),'Acme');
 const refresh=page.getByRole('button',{name:'Atualizar visualização vinculada',exact:true});
 await page.evaluate(()=>{window.fixtureLayout='list';window.fixtureConfig={group_by:'status',visible_properties:['title','priority']};});
 await refresh.click();await page.locator('.task-linked-list').getByText('Prioridade · Alta').waitFor();
 assert.equal(await page.locator('.task-linked-view table').count(),0);
 assert.equal(await page.locator('.task-linked-groups').count(),0);
 assert.equal(await page.locator('.task-linked-list').getByText(/Situação|Empresa/).count(),0);
 for(const [group_by,label] of [[undefined,'Para revisar'],['priority','Alta'],['project_id','Marca'],
   ['assignee_profile_id','Nina'],['category','Proposta'],['approved','Não']]){
  await page.evaluate(group_by=>{window.fixtureLayout='board';window.fixtureConfig={group_by};},group_by);
  await refresh.click();await page.locator('.task-linked-groups').getByRole('heading',{name:label,exact:true}).waitFor();
 }
 await page.evaluate(()=>{window.fixtureLayout='calendar';window.fixtureConfig={};});
 await refresh.click();await page.locator('.task-linked-groups.is-calendar h4').filter({hasText:'Sem data'}).waitFor();
 await page.evaluate(()=>window.fixtureConfig={calendar_date_field:'release'});
 await refresh.click();await page.locator('.task-linked-groups.is-calendar h4').filter({hasText:'20/11/2026'}).waitFor();
 await page.locator('.task-linked-view').getByRole('button',{name:'Preparar proposta',exact:true}).click();assert.equal(await page.evaluate(()=>window.openedTask),'task-a');assert.equal((await page.evaluate(()=>window.linkedCalls))[0].offset,0);
 // A block handle acts on the whole heading, retaining its ID through movement.
 const heading=editor.locator('h2');await heading.hover();await page.getByRole('button',{name:'Ações do bloco',exact:true}).click();await page.getByRole('option',{name:'Mover para cima',exact:true}).click();model=await page.evaluate(()=>window.fixture.getJSON());assert.equal(model.content[0].type,'heading');
 await editor.locator('h2').hover();await page.getByRole('button',{name:'Ações do bloco',exact:true}).click();await page.getByRole('option',{name:'Duplicar bloco',exact:true}).click();model=await page.evaluate(()=>window.fixture.getJSON());assert.equal(model.content.filter(n=>n.type==='heading').length,2);assert.notEqual(model.content[0].attrs.blockId,model.content[1].attrs.blockId);
 const draggedId=model.content[0].attrs.blockId;await editor.locator('h2').first().hover();await page.getByRole('button',{name:'Ações do bloco',exact:true}).dragTo(editor.locator(':scope > p').last());model=await page.evaluate(()=>window.fixture.getJSON());assert.notEqual(model.content[0].attrs.blockId,draggedId,'drag moves the whole block');assert(model.content.some(n=>n.attrs.blockId===draggedId),'drag preserves identity');
 await page.screenshot({path:output+'/blocks-'+width+'.png'});await page.evaluate(()=>window.fixture.setReadOnly(true));assert.equal(await editor.getAttribute('contenteditable'),'false');assert.equal(await page.getByRole('button',{name:'Adicionar bloco',exact:true}).isVisible(),false);assert.equal(await page.getByRole('button',{name:'Inserir e formatar conteúdo',exact:true}).isVisible(),false);assert.deepEqual(errors,[]);await page.close();console.log('PASS '+width+': slash, stable IDs, linked table/list/board/calendar, custom columns and groups, move/duplicate/drag and read-only.');
}}finally{await browser.close();}
