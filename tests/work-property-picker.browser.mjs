import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {readFile} from 'node:fs/promises';
const js=await readFile(new URL('../dist/work-property-picker.js',import.meta.url));
const css=await readFile(new URL('../dist/work-property-picker.css',import.meta.url));
const html=`<!doctype html><meta name="viewport" content="width=device-width"><link rel="stylesheet" href="/picker.css"><style>#host{padding:20px}button{font:inherit}.bottom{margin-top:450px}</style><main id="host"><button data-property-field="select">Status</button><button data-property-field="multi">Pessoas</button><button data-property-field="text">Título</button><button data-property-field="number">Número</button><button data-property-field="checkbox">Feito</button><button data-property-field="readonly">Somente leitura</button><button class="bottom" data-property-field="bottom">Fim</button></main><button id="outside">Fora</button><script type="module">
import {mountWorkPropertyPicker} from '/picker.js'; window.calls=[];window.errors=[];window.fail=false;
const options=[{value:'todo',label:'A fazer'},{value:'doing',label:'Em andamento',detail:'Ativo'},{value:'',label:'Nenhum'}];
const types={select:'select',multi:'multi_select',text:'text',number:'number',checkbox:'checkbox',bottom:'select'};
window.picker=mountWorkPropertyPicker(document.querySelector('#host'),{getModel:anchor=>anchor.dataset.propertyField==='readonly'?null:{label:anchor.textContent,type:types[anchor.dataset.propertyField],value:anchor.dataset.propertyField==='multi'?['todo']:anchor.dataset.propertyField==='number'?2:'todo',options,commit:async value=>{if(window.fail)throw Error('Erro de teste');window.calls.push([anchor.dataset.propertyField,value]);}},onError:error=>window.errors.push(error.message)});
</script>`;
const server=createServer((req,res)=>{res.setHeader('Content-Type',req.url==='/picker.js'?'text/javascript':req.url==='/picker.css'?'text/css':'text/html');res.end(req.url==='/picker.js'?js:req.url==='/picker.css'?css:html)});
await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
const {chromium}=await import(process.env.DOERS_BROWSER_MODULE||'playwright'); const browser=await chromium.launch({headless:true,...(process.env.DOERS_BROWSER_EXECUTABLE?{executablePath:process.env.DOERS_BROWSER_EXECUTABLE}:{})});
const url=`http://127.0.0.1:${server.address().port}`;
test.after(async()=>{await browser.close();await new Promise(resolve=>server.close(resolve));});
async function setup(){const page=await browser.newPage({viewport:{width:320,height:600}});await page.goto(url);await page.waitForFunction(()=>window.picker);return page;}
test('search, keyboard selection, read-only and outside cancel',async()=>{const page=await setup();await page.click('[data-property-field="readonly"]');assert.equal(await page.evaluate(()=>picker.isOpen()),false);
 await page.click('[data-property-field="select"]'); const search=page.getByRole('searchbox'); await search.fill('xyz');assert(await page.getByText('Nenhuma opção encontrada.').isVisible());await search.fill('andamento');await search.press('ArrowDown');await page.keyboard.press('Enter');assert.deepEqual(await page.evaluate(()=>calls),[['select','doing']]);
 await page.click('[data-property-field="select"]');await page.click('#outside');assert.equal(await page.evaluate(()=>picker.isOpen()),false);assert.equal(await page.evaluate(()=>calls.length),1);await page.close();});
test('text, number, error retry, Escape and multi-select drafts',async()=>{const page=await setup();await page.click('[data-property-field="text"]');await page.getByRole('textbox').fill('novo');await page.keyboard.press('Escape');assert.equal(await page.evaluate(()=>calls.length),0);
 await page.click('[data-property-field="text"]');await page.getByRole('textbox').fill('novo');await page.evaluate(()=>fail=true);await page.getByRole('button',{name:'Aplicar'}).click();assert.equal(await page.getByRole('alert').textContent(),'Erro de teste');assert.equal(await page.getByRole('textbox').inputValue(),'novo');await page.evaluate(()=>fail=false);await page.getByRole('button',{name:'Aplicar'}).click();
 await page.click('[data-property-field="number"]');await page.locator('input[type="number"]').fill('42');await page.getByRole('button',{name:'Aplicar'}).click();
 await page.click('[data-property-field="multi"]');await page.getByRole('option',{name:'A fazer'}).click();await page.getByRole('button',{name:'Aplicar'}).click();
 assert.deepEqual(await page.evaluate(()=>calls),[['text','novo'],['number',42],['multi',[]]]);assert.deepEqual(await page.evaluate(()=>errors),['Erro de teste']);await page.close();});
test('checkbox, narrow viewport placement, focus trap and removal',async()=>{const page=await setup();await page.click('[data-property-field="checkbox"]');await page.getByRole('button',{name:'Não',exact:true}).click();assert.deepEqual(await page.evaluate(()=>calls),[['checkbox',false]]);
 await page.locator('[data-property-field="bottom"]').scrollIntoViewIfNeeded();await page.click('[data-property-field="bottom"]');const bounds=await page.getByRole('dialog').boundingBox();assert(bounds.x>=0 && bounds.x+bounds.width<=320 && bounds.y>=0 && bounds.y+bounds.height<=600);
 await page.keyboard.press('Shift+Tab');assert.equal(await page.evaluate(()=>document.activeElement.getAttribute('role')),'option');
 await page.locator('[data-property-field="bottom"]').evaluate(el=>el.remove());await page.waitForFunction(()=>!picker.isOpen());await page.evaluate(()=>picker.destroy());await page.close();});


test('focus returns to replacement trigger after async save and to the original on Escape',async()=>{
 const page=await setup();
 await page.evaluate(async()=>{
  picker.destroy(); const host=document.querySelector('#host');
  host.innerHTML='<button data-property-field="status" data-property-task="task-1">Estado</button><button data-property-field="status" data-property-task="other">Outro</button>';
  const {mountWorkPropertyPicker}=await import('/picker.js');
  window.picker=mountWorkPropertyPicker(host,{getModel:()=>({label:'Estado',type:'select',value:'a',options:[{value:'b',label:'Novo'}],commit:async()=>{
   host.innerHTML='<button data-property-field="status" data-property-task="other">Outro</button><button data-property-field="status" data-property-task="task-1">Estado atualizado</button>';
   await new Promise(resolve=>setTimeout(resolve,20));
  }})});
 });
 const trigger=page.locator('[data-property-task="task-1"]');await trigger.focus();await page.keyboard.press('Enter');await page.getByRole('option',{name:'Novo'}).click();await page.waitForFunction(()=>!picker.isOpen());assert.equal(await page.evaluate(()=>document.activeElement.dataset.propertyTask),'task-1');
 await page.keyboard.press('Enter');await page.keyboard.press('Escape');assert.equal(await page.evaluate(()=>document.activeElement.dataset.propertyTask),'task-1');assert.equal(await page.evaluate(()=>picker.isOpen()),false);await page.close();
});
