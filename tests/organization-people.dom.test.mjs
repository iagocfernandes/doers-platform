import test from 'node:test';
import assert from 'node:assert/strict';
const {JSDOM}=await import(process.env.DOERS_UI_DOM_MODULE||'jsdom');
const {mountOrganizationPeople}=await import('../dist/organization-people.js');

const tick=()=>new Promise(resolve=>setTimeout(resolve));
const person=(id,options={})=>({id,name:id,email:id+'@example.test',role:'operator',status:'active',changed_at:null,changed_by_you:null,you:false,...options});
const list=(...people)=>({organization_id:'o',people:[person('dona',{role:'owner',you:true}),...people]});
const fail=(status,message='Recusado.')=>Object.assign(new Error(message),{status});

async function mount(answers,{accept=true}={}){
 const dom=new JSDOM('<main></main>'),root=dom.window.document.querySelector('main'),calls=[],asked=[],busy=[];let expired=0;
 const view=mountOrganizationPeople(root,{organization:{id:'o'},request:async(path,options={})=>{calls.push({path,...options});const a=answers.shift();if(a instanceof Error)throw a;return a},
  confirm:async q=>{asked.push(q);return accept},failure:e=>e.message,formatDate:String,onSessionExpired:()=>{expired++},onBusy:value=>busy.push(value)});
 await tick();
 return {dom,root,view,calls,asked,busy,expired:()=>expired,text:()=>root.textContent,
  click:async action=>{root.querySelector(`[data-do="${action}"]`).click();await tick()},
  role:async value=>{const node=root.querySelector('[data-role]');node.value=value;node.dispatchEvent(new dom.window.Event('change',{bubbles:true}));await tick()}};
}

test('the owner removes a person, sees what stays, and gives the access back',async()=>{
 const gone=person('Bia <b>',{status:'revoked',changed_at:'hoje',changed_by_you:true});
 const ui=await mount([list(person('Bia <b>')),list(gone),list(person('Bia <b>'))]);
 assert.match(ui.text(),/dona \(você\)/);assert.equal(ui.root.querySelectorAll('[data-do="remove"]').length,1,'never for an owner');assert.equal(ui.root.querySelector('b'),null);
 await ui.click('remove');
 assert.match(ui.asked[0].message,/abas já abertas.*Agentes, regras, aprendizados e tarefas continuam/);
 assert.deepEqual([ui.calls[1].path,ui.calls[1].method,ui.calls[1].body],['/api/organizations/o/people/Bia%20%3Cb%3E','PATCH',{role:'operator',status:'revoked',expected_role:'operator',expected_status:'active'}]);
 assert.match(ui.text(),/Bia <b> não tem mais acesso/);assert.match(ui.text(),/Sem acesso.*Acesso retirado por você · hoje/);assert.match(ui.text(),/WhatsApp/);
 assert.deepEqual(ui.busy,[true,false]);
 await ui.click('restore');
 assert.deepEqual(ui.calls[2].body,{role:'operator',status:'active',expected_role:'operator',expected_status:'revoked'});
 assert.match(ui.text(),/voltou a ter acesso/);assert.doesNotMatch(ui.text(),/Sem acesso/);
});

test('changing the role asks first, and giving up puts the menu back',async()=>{
 const no=await mount([list(person('Bia'))],{accept:false});
 await no.role('viewer');assert.equal(no.calls.length,1);assert.equal(no.root.querySelector('[data-role]').value,'operator');
 const yes=await mount([list(person('Bia')),list(person('Bia',{role:'viewer'}))]);
 await yes.role('viewer');
 assert.deepEqual(yes.calls[1].body,{role:'viewer',status:'active',expected_role:'operator',expected_status:'active'});assert.match(yes.text(),/Bia agora é Somente leitura/);
});

test('a refused or lost answer shows what is true now',async()=>{
 const ui=await mount([list(person('Bia')),fail(409,'O acesso desta pessoa mudou em outra tela.'),list(person('Bia',{role:'viewer'}))]);
 await ui.click('remove');
 assert.match(ui.text(),/mudou em outra tela\. A lista foi atualizada/);assert.equal(ui.root.querySelector('[data-role]').value,'viewer');
 const lost=await mount([list(person('Bia')),fail(503),fail(503)]);
 await lost.click('remove');assert.match(lost.text(),/Use Atualizar/);assert(lost.root.querySelector('[data-do="remove"]:not(:disabled)'));
});

test('another organization, an expired session and a late answer never draw people',async()=>{
 const other=await mount([{...list(person('Bia')),organization_id:'x'},list()]);
 assert.doesNotMatch(other.text(),/Bia/);await other.click('retry');assert.match(other.text(),/dona/);
 const old=await mount([fail(401)]);assert.equal(old.expired(),1);
 let answer;const dom=new JSDOM('<main></main>'),root=dom.window.document.querySelector('main');
 const view=mountOrganizationPeople(root,{organization:{id:'o'},request:()=>new Promise(resolve=>{answer=resolve}),confirm:async()=>true,failure:String,formatDate:String});
 view.destroy();answer(list(person('Bia')));await tick();assert.equal(root.textContent,'');
});
