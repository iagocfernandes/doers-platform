// Serve the repository locally; uses fictional fixtures only, with no authenticated runtime.
import assert from 'node:assert/strict';
import {readFile,mkdir} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
const {chromium}=await import(process.env.DOERS_BROWSER_MODULE||'playwright');
const repo=fileURLToPath(new URL('..',import.meta.url)).replace(/\/$/,'');
const base=process.env.DOERS_FIXTURE_BASE_URL||'http://127.0.0.1:8892';
const browser=await chromium.launch({headless:true,...(process.env.DOERS_BROWSER_EXECUTABLE?{executablePath:process.env.DOERS_BROWSER_EXECUTABLE}:{})});
const page=await browser.newPage({viewport:{width:1440,height:1000}}),errors=[];page.on('pageerror',e=>errors.push(e.message));
const output=process.env.DOERS_SCREENSHOT_DIR||repo+'/test-results/navigation-models';await mkdir(output,{recursive:true});
try{
 // Render production shell and editor with an isolated fictional catalog.
 let html=await readFile(repo+'/dist/index.html','utf8');html=html.replace(/<script\b[^>]*>[\s\S]*?<\/script>/g,'');
 await page.route('**/dist/index.html',route=>route.fulfill({contentType:'text/html',body:html}));
 await page.goto(base+'/dist/index.html');
 await page.evaluate(async()=>{
  document.body.className='platform-ready';document.body.dataset.area='team';document.querySelector('.agent-heading').hidden=true;
  document.querySelector('#breadcrumb-agent').textContent='Escritório de exemplo';document.querySelector('#breadcrumb-area').textContent='Agentes';
  const {mountShellPicker}=await import('/dist/shell-picker.js');
  mountShellPicker(document.querySelector('#workspace-picker'),{kind:'workspace',items:[{id:'example',name:'Doers · exemplo',description:'Seu espaço de trabalho'}],value:'example',onSelect:()=>{}});
  mountShellPicker(document.querySelector('#agent-picker'),{kind:'agent',items:[{id:'default',name:'Steve',description:'Operador estratégico'}],value:'default',onSelect:()=>{}});
  document.querySelector('#agent-total').textContent='2';
  const {icon}=await import('/dist/ui.js');document.querySelectorAll('.agent-nav [data-page]').forEach(link=>link.insertAdjacentHTML('afterbegin',icon({overview:'overview',routines:'calendar',processes:'process',memory:'memory',integrations:'document',connections:'plug'}[link.dataset.page])));
  const {mountAgentEditor}=await import('/dist/agent-editor.js');
  window.editor=mountAgentEditor(document.querySelector('#page-content'),{onAction:async()=>{},selectedProfile:'default',onOpenArea:()=>{}});
  window.editor.update({profiles:[{id:'default',name:'Steve',role:'Operador estratégico',revision:'1',soul:'Organize as prioridades da equipe.'},{id:'ana',name:'Ana',role:'Operações',revision:'1'}],capabilities:{edit:true,create:true}});
 });
 assert(await page.locator('.workspace-nav [href="#team"]').isVisible());assert.equal(await page.locator('#sidebar [href="#intelligence"]').count(),0);
 assert(await page.locator('[data-open-area="intelligence"]').isVisible());
 await page.screenshot({path:output+'/agents-desktop.png'});
 await page.evaluate(async()=>{window.editor.destroy();const {mountProvider}=await import('/dist/provider-ui.js');const snapshot={enabled:true,connection:{status:'configured',provider:'openai',model:'example-standard',method:'api_key'},capabilities:{models:true,api_key:true}};window.provider=mountProvider(document.querySelector('#page-content'),{api:async p=>p.endsWith('/models')?{...snapshot,models:[{id:'example-standard',name:'Modelo padrão de exemplo'},{id:'example-fast',name:'Modelo rápido de exemplo'}]}:snapshot,url:s=>s});});
 await page.locator('[data-model-select]').waitFor();await page.screenshot({path:output+'/provider-desktop.png'});
 await page.setViewportSize({width:390,height:844});await page.screenshot({path:output+'/provider-mobile.png'});assert.equal(await page.evaluate(()=>document.body.scrollWidth>innerWidth),false);
 await page.goto(base+'/tests/chat-desktop.fixture.html');await page.waitForFunction(()=>window.fixtureReady);
 await page.evaluate(async()=>{window.fixture.ui.destroy();const {mountOfficeActions}=await import('/dist/office-actions-ui.js');const c={id:'model-chat',kind:'chat',title:'Planejamento da equipe',profile_ids:['default'],status:'completed',messages:[],runs:[],model_override:null};window.ui=mountOfficeActions(document.querySelector('#host'),{profiles:[{id:'default',name:'Steve'}],onModels:async()=>({models:[{id:'example-standard',name:'Modelo padrão de exemplo'},{id:'example-fast',name:'Modelo rápido de exemplo'}]}),onAction:async()=>({enabled:true,capabilities:{chat:true},conversations:[c]})});await window.ui.show('chat',{conversationId:c.id,focus:false});});
 await page.locator('[name=chat-model]:not(:disabled)').waitFor();await page.locator('[name=chat-model]').selectOption('example-fast');assert.equal(await page.locator('[name=chat-model]').inputValue(),'example-fast');assert.equal(await page.evaluate(()=>document.body.scrollWidth>innerWidth),false);await page.screenshot({path:output+'/chat-mobile.png'});
 await page.setViewportSize({width:1440,height:1000});await page.screenshot({path:output+'/chat-desktop.png'});assert.equal(errors.length,0,errors.join('\n'));console.log('PASS desktop/mobile: global Agents; agent provider catalog; chat model selection; no overflow/errors. Fictional fixtures only.');
}finally{await browser.close();}
