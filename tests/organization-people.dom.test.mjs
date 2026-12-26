import test from 'node:test';
import assert from 'node:assert/strict';
const {JSDOM}=await import(process.env.DOERS_UI_DOM_MODULE||'jsdom');
const {mountOrganizationPeople}=await import('../dist/organization-people.js');

const tick=()=>new Promise(resolve=>setTimeout(resolve));
const person=(id,options={})=>({id,name:id,email:id+'@example.test',role:'operator',status:'active',changed_at:null,changed_by_you:null,you:false,...options});
const list=(...people)=>({organization_id:'o',people:[person('dona',{role:'owner',you:true}),...people]});
const fail=(status,message='Recusado.')=>Object.assign(new Error(message),{status});

const LINK='ab'.repeat(32),invited=(...invites)=>({organization_id:'o',invites:invites.map((invite,i)=>({id:'i'+i,email:'bia@example.test',role:'operator',expires_at:'dia 2',expired:false,...invite}))});
// Invites are read apart from people, so each kind of answer has its own queue.
async function mount(answers,{accept=true,invites=[invited()],copy=async()=>{}}={}){
 const dom=new JSDOM('<main></main>'),root=dom.window.document.querySelector('main'),calls=[],inviteCalls=[],asked=[],busy=[];let expired=0;
 const view=mountOrganizationPeople(root,{organization:{id:'o'},request:async(path,options={})=>{const about=path.includes('/invites');(about?inviteCalls:calls).push({path,...options});const a=about?(invites.length>1?invites.shift():invites[0]):answers.shift();if(a instanceof Error)throw a;return a},
  confirm:async q=>{asked.push(q);return accept},failure:e=>e.message,formatDate:String,origin:'https://painel.test',copy,onSessionExpired:()=>{expired++},onBusy:value=>busy.push(value)});
 await tick();
 return {dom,root,view,calls,inviteCalls,
  invite:async(email,role)=>{for(const [id,value] of [['email',email],['role',role]]){const node=root.querySelector('#invite-'+id);node.value=value;node.dispatchEvent(new dom.window.Event('input',{bubbles:true}))}root.querySelector('[data-invite-form]').dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));await tick()},asked,busy,expired:()=>expired,text:()=>root.textContent,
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
 const view=mountOrganizationPeople(root,{organization:{id:'o'},request:path=>path.includes('/invites')?Promise.resolve(invited()):new Promise(resolve=>{answer=resolve}),confirm:async()=>true,failure:String,formatDate:String,origin:''});
 view.destroy();answer(list(person('Bia')));await tick();assert.equal(root.textContent,'');
});

test('the owner creates a link once, copies it and cancels it',async()=>{
 const copied=[],made={organization_id:'o',email:'bia@example.test',role:'viewer',token:LINK};
 const ui=await mount([list()],{invites:[invited(),made,invited({role:'viewer'}),invited(),invited()],copy:async text=>copied.push(text)});
 assert.doesNotMatch(ui.text(),/Convites em aberto/);
 await ui.invite('bia@example.test','viewer');
 assert.deepEqual([ui.inviteCalls[1].path,ui.inviteCalls[1].method,ui.inviteCalls[1].body],['/api/organizations/o/invites','POST',{email:'bia@example.test',role:'viewer'}]);
 assert.equal(ui.root.querySelector('#invite-link').value,'https://painel.test/#convite?codigo='+LINK);
 assert.match(ui.text(),/Convite criado para bia@example\.test/);assert.match(ui.text(),/Convites em aberto.*Somente leitura · vale até dia 2/);
 assert.equal(ui.root.querySelector('#invite-email').value,'','ready for the next one');
 await ui.click('copy');assert.deepEqual(copied,['https://painel.test/#convite?codigo='+LINK]);assert.match(ui.text(),/Link copiado/);
 await ui.click('cancel-invite');
 assert.match(ui.asked[0].message,/deixa de funcionar/);assert.equal(ui.inviteCalls[3].path,'/api/organizations/o/invites/i0/cancel');
 assert.equal(ui.root.querySelector('#invite-link'),null,'a dead link is not offered');assert.doesNotMatch(ui.text(),/Convites em aberto/);
 assert.equal(ui.calls.length,1,'people were not touched');assert.deepEqual(ui.busy,[true,false,true,false]);
});

test('a refused invite keeps what was typed; copying by hand and unavailable invites still work',async()=>{
 const refused=await mount([list()],{invites:[invited(),fail(409,'Esta pessoa já tem acesso à organização.'),invited()]});
 await refused.invite('<bia>@example.test','viewer');
 assert.match(refused.text(),/já tem acesso/);assert.equal(refused.root.querySelector('#invite-email').value,'<bia>@example.test');assert.equal(refused.root.querySelector('#invite-role').value,'viewer');assert.equal(refused.root.querySelector('#invite-link'),null);
 const manual=await mount([list()],{invites:[invited(),{organization_id:'o',email:'a@b.c',role:'operator',token:LINK},invited()],copy:async()=>{throw new Error('denied')}});
 await manual.invite('a@b.c','operator');await manual.click('copy');assert.match(manual.text(),/Copie o link selecionado/);
 const wrong=await mount([list()],{invites:[invited(),{organization_id:'x',email:'a@b.c',token:LINK},invited()]});
 await wrong.invite('a@b.c','operator');assert.equal(wrong.root.querySelector('#invite-link'),null,'an answer of another organization is not shown');
 const off=await mount([list(person('Bia'))],{invites:[fail(503,'Os convites ainda não foram ativados neste servidor.')]});
 assert.match(off.text(),/ainda não foram ativados/);assert.equal(off.root.querySelector('[data-invite-form]'),null);assert(off.root.querySelector('[data-do="remove"]:not(:disabled)'));
 assert.equal((await mount([list()],{invites:[fail(401)]})).expired(),1);
 const old=await mount([list()],{accept:false,invites:[invited({expired:true}),invited(),invited()]});
 assert.match(old.text(),/venceu em/);await old.click('cancel-invite');assert.equal(old.asked.length,0,'an expired invite needs no question');
});
