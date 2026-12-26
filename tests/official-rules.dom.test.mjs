import test from 'node:test';
import assert from 'node:assert/strict';
const {JSDOM}=await import(process.env.DOERS_UI_DOM_MODULE||'jsdom');
const {mountOfficialRules}=await import('../dist/official-rules.js');

const tick=()=>new Promise(resolve=>setTimeout(resolve));
const digest='d'.repeat(64),at='2026-12-26T10:00:00Z';
const OWNER={manage:true,suggest:true},OPERATOR={manage:false,suggest:true},VIEWER={manage:false,suggest:false};
const rule=(options={})=>({skill:'proposta',version:2,state:'current',enabled:true,by:'you',at,...options});
const list=(rules=[],options={})=>({ok:true,rules,candidates:['livre'],suggestions:[],capabilities:OWNER,observed_at:at,...options});
const detail=(options={})=>({ok:true,skill:'proposta',version:2,digest,state:'current',files:1,text:'\nPasso <b>um</b>',editable:true,changes:null,compared:null,versions:[{version:2,by:'you',at},{version:1,by:'colleague',at}],...options});
const fail=(status,message='Recusado.')=>Object.assign(new Error(message),{status});

async function mount(answers,{accept=true,agents}={}){
 const dom=new JSDOM('<main></main>'),root=dom.window.document.querySelector('main'),calls=[],asked=[];let expired=0;
 const view=mountOfficialRules(root,{
  api:async(path,options={})=>{calls.push({path,...options});const answer=answers.shift();if(answer instanceof Error)throw answer;return answer},
  url:resource=>'/'+resource+'?organization_id=o',confirms:value=>value?.ok===true,confirm:async question=>{asked.push(question);return accept},
  failure:e=>e.message,formatDate:String,onSessionExpired:()=>{expired++},...(agents?{agents:async()=>agents}:{})});
 await tick();
 const button=(action,extra='')=>root.querySelector(`[data-do="${action}"]${extra}`);
 return {dom,root,calls,asked,view,button,expired:()=>expired,click:async(action,extra)=>{button(action,extra).click();await tick()},
  choose:async(selector,value,event)=>{const node=root.querySelector(selector);node.value=value;node.dispatchEvent(new dom.window.Event(event));await tick()}};
}

test('the owner sees the text and approves exactly what was seen',async()=>{
 const ui=await mount([list(),detail({skill:'livre',version:null,state:null,versions:[]}),list([rule({skill:'livre',version:1})],{candidates:[]})]);
 assert.match(ui.root.textContent,/Nenhuma regra oficial/);
 await ui.choose('[data-candidate]','livre','change');
 assert.equal(ui.calls[1].path,'/rules/livre?organization_id=o');
 assert.equal(ui.root.querySelector('.live-rule-text').textContent,'Passo <b>um</b>');
 await ui.click('approve');
 assert.match(ui.asked[0].message,/não pode mudá-lo/);
 const {path,body}=ui.calls[2];
 assert.deepEqual([path,body.action,body.skill,body.digest],['/rules/actions?organization_id=o','approve','livre',digest]);
 assert.match(ui.root.querySelector('[role="status"]').textContent,/Regra aprovada/);assert.match(ui.root.textContent,/Em dia/);
});

test('an outside change shows the difference and both ways out',async()=>{
 const changes={files:[{name:'SKILL.md',state:'changed',readable:true,lines:[['removed','um'],['added','por fora']]}],omitted:0};
 const ui=await mount([list([rule({state:'changed'})]),detail({state:'changed',changes}),list([rule()])]);
 assert.match(ui.root.textContent,/Diferente do aprovado/);
 await ui.click('open');
 assert.match(ui.root.textContent,/Do texto aprovado para o que está no agente/);assert.match(ui.root.textContent,/Entroupor fora/);
 assert(ui.button('approve'));assert.equal(ui.button('edit'),null,'editing waits for a decision');
 await ui.click('restore');
 assert.deepEqual([ui.calls[2].body.action,ui.calls[2].body.version],['restore',2]);
});

test('editing keeps the typed text when the server refuses and asks before dropping it',async()=>{
 const ui=await mount([list([rule()]),detail(),fail(409,'Esta regra mudou.'),list([rule({version:3})]),detail({version:3,text:'Do colega'}),list([rule({version:4})])]);
 await ui.click('open');await ui.click('edit');
 await ui.click('publish');assert.match(ui.root.textContent,/Mude o texto antes/);assert.equal(ui.calls.length,2);
 await ui.choose('[data-draft]','Passo novo','input');await ui.click('publish');
 assert.deepEqual([ui.calls[2].body.action,ui.calls[2].body.version,ui.calls[2].body.content],['publish',2,'Passo novo']);
 assert.match(ui.root.textContent,/Esta regra mudou\. A lista foi atualizada/);
 assert.equal(ui.root.querySelector('[data-draft]').value,'Passo novo');
 assert.match(ui.root.textContent,/Texto aprovado agora · versão 3Do colega/);assert.equal(ui.button('restore'),null,'no other action drops the text');
 assert.equal(await ui.view.leave(),true);assert.match(ui.asked.at(-1).title,/Descartar/);
 await ui.click('publish');assert.deepEqual([ui.calls[5].body.version,ui.calls[5].body.content],[3,'Passo novo']);
});

test('cancelling asks before dropping the typed text',async()=>{
 const ui=await mount([list([rule()]),detail()]);
 await ui.click('open');await ui.click('edit');await ui.choose('[data-draft]','Passo novo','input');await ui.click('cancel');
 assert.match(ui.asked.at(-1).title,/Descartar/);assert.equal(ui.root.querySelector('[data-draft]'),null);
});

test('approving the text in use never answers a suggested text',async()=>{
 const suggestions=[{id:'s1',skill:'proposta',change:true,by:'colleague',at}],suggestion={id:'s1',content:'Dele',version:1,by:'colleague',at};
 const ui=await mount([list([rule({state:'changed'})],{suggestions}),detail({state:'changed',suggestion}),list([rule({version:3})],{suggestions})]);
 await ui.click('open','[data-suggestion="s1"]');assert.match(ui.root.textContent,/escrita sobre a versão 1/);
 await ui.click('approve');assert.equal('suggestion' in ui.calls[2].body,false);
});

test('an operator only suggests and a viewer only reads',async()=>{
 const ui=await mount([list([rule()],{capabilities:OPERATOR}),detail(),list([rule()],{capabilities:OPERATOR,suggestions:[{id:'s1',skill:'proposta',change:true,by:'you',at}]})]);
 await ui.click('open');
 for(const action of ['approve','publish','restore','retire','dismiss'])assert.equal(ui.button(action),null,action);
 assert.equal(ui.button('edit').textContent,'Sugerir mudança');
 await ui.click('edit');await ui.choose('[data-draft]','Ideia','input');await ui.click('suggest-text');
 assert.deepEqual([ui.calls[2].body.action,ui.calls[2].body.content,ui.asked.length],['suggest','Ideia',0]);
 assert.match(ui.root.textContent,/aguardando o dono/);
 const viewer=await mount([list([rule()],{capabilities:VIEWER}),detail()]);
 assert.equal(viewer.root.querySelector('[data-candidate]'),null);await viewer.click('open');
 assert.deepEqual([...viewer.root.querySelectorAll('[data-do]')].map(node=>node.dataset.do),['close','compare']);
});

test('the owner starts from the suggested text and the suggestion closes with it',async()=>{
 const suggestions=[{id:'s1',skill:'proposta',change:true,by:'colleague',at}];
 const ui=await mount([list([rule()],{suggestions}),detail({suggestion:{id:'s1',content:'Texto <i>dele</i>',by:'colleague',at}}),list([rule({version:3})])]);
 await ui.click('open','[data-suggestion="s1"]');
 assert.equal(ui.calls[1].path,'/rules/proposta?organization_id=o&suggestion=s1');
 assert.equal(ui.root.querySelector('i'),null);
 await ui.click('edit');await ui.click('publish');
 assert.deepEqual([ui.calls[2].body.suggestion,ui.calls[2].body.content],['s1','Texto <i>dele</i>']);
});

test('a suggestion answered meanwhile does not trap the typed text',async()=>{
 const suggestions=[{id:'s1',skill:'proposta',change:true,by:'colleague',at}],suggestion={id:'s1',content:'Dele',version:2,by:'colleague',at};
 const ui=await mount([list([rule()],{suggestions}),detail({suggestion}),fail(409),list([rule({version:3})]),fail(409),detail({version:3}),list([rule({version:4})])]);
 await ui.click('open','[data-suggestion="s1"]');await ui.click('edit');await ui.click('publish');await ui.click('publish');
 const {body}=ui.calls[6];assert.deepEqual([body.version,body.content,'suggestion' in body],[3,'Dele',false]);
});

test('an expired session leaves and an answer from another agent is refused',async()=>{
 assert.equal((await mount([fail(401)])).expired(),1);
 assert.match((await mount([{...list(),ok:false}])).root.textContent,/não confirmou as regras/);
});

const AGENTS=[{id:'default',name:'Steve'},{id:'snoop',name:'Snoop <b>'},{id:'nova',name:'Nova'}];
const both=(state='current',options={})=>list([rule({origin:true,agents:[{profile_id:'snoop',state,enabled:true,origin:false,added:true}],...options})],{profile_id:'default',available_agents:['default','snoop','nova','oculto']});

test('the owner takes a rule to another agent and sees where it is valid',async()=>{
 const ui=await mount([both(),detail(),both()],{agents:AGENTS});
 assert.match(ui.root.textContent,/Vale também em Snoop <b>\./);
 await ui.click('open');
 assert.match(ui.root.textContent,/Steve · Em dia.*Snoop <b> · Em dia.*Nova · ainda não usa/);assert.doesNotMatch(ui.root.textContent,/oculto/);
 assert.equal(ui.button('unshare','[data-profile="default"]'),null,'the rule stays where it was born');
 const seen=[];ui.root.ownerDocument.defaultView.Element.prototype.scrollIntoView=function(){seen.push(this.textContent)};
 await ui.click('share','[data-profile="nova"]');
 assert.match(ui.asked[0].message,/Nova passa a seguir a versão 2.*contas, ferramentas e permissões continuam/);
 const {body}=ui.calls[2];assert.deepEqual([body.action,body.skill,body.version,body.profile],['share','proposta',2,'nova']);
 assert.deepEqual(seen,['O outro agente já segue esta regra e não pode mudá-la.'],'the result comes into view');
});

test('a new version names the other agents and says who was left behind',async()=>{
 const ui=await mount([both(),detail(),both('outdated'),detail(),both()],{agents:AGENTS});
 await ui.click('open');await ui.click('edit');await ui.choose('[data-draft]','Novo','input');await ui.click('publish');
 assert.match(ui.asked[0].message,/Vale também para Snoop <b>\./);
 assert.match(ui.root.querySelector('[role="status"]').textContent,/Nova versão publicada.*Falta conferir Snoop <b>/);assert.match(ui.root.textContent,/\(versão anterior\)/);
 await ui.click('open');assert.equal(ui.button('share','[data-profile="snoop"]').textContent,'Atualizar');
 await ui.click('unshare','[data-profile="snoop"]');assert.match(ui.asked[1].message,/sai de uso em Snoop <b> e fica no arquivo/);
 assert.deepEqual([ui.calls[4].body.action,ui.calls[4].body.profile],['unshare','snoop']);
});

test('an agent changed outside is decided there, and only the owner moves a rule',async()=>{
 const ui=await mount([both('changed'),detail()],{agents:AGENTS});await ui.click('open');
 assert.match(ui.root.textContent,/Diferente do aprovado · abra este agente para conferir/);assert.equal(ui.button('share','[data-profile="snoop"]'),null);
 const operator=await mount([{...both(),capabilities:OPERATOR},detail()],{agents:AGENTS});await operator.click('open');
 assert.match(operator.root.textContent,/Onde esta regra vale/);assert.equal(operator.button('share'),null);assert.equal(operator.button('unshare'),null);
 const late=await mount([list([rule({state:'outdated'})]),detail({state:'outdated'}),list([rule()])]);await late.click('open');
 assert.equal(late.button('restore').textContent,'Atualizar para a versão em vigor');assert.equal(late.button('edit'),null);
 assert.doesNotMatch(late.root.textContent,/Onde esta regra vale/,'one agent needs no list');
});
