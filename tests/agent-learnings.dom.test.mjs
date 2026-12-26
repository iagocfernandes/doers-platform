import test from 'node:test';
import assert from 'node:assert/strict';
const {JSDOM}=await import(process.env.DOERS_UI_DOM_MODULE||'jsdom');
const {mountLearnings,knowledgeHeading,learningDetailMarkup}=await import('../dist/agent-learnings.js');

const tick=()=>new Promise(resolve=>setTimeout(resolve));
const row=(id,skill,options={})=>({id,skill,at:'2026-12-20T10:00:00Z',kind:'edited',origin:'conversation',by:null,files:1,action:null,reason:'older',capabilities:{act:false},...options});
const newest=(id,skill,action,options={})=>row(id,skill,{action,reason:null,capabilities:{act:true},...options});
const snapshot=(learnings,options={})=>({ok:true,learnings,archived:[],total:learnings.length,unavailable:0,recording:true,capabilities:{act:true},observed_at:'2026-12-24T10:00:00Z',...options});
const fail=(status,message='Recusado.')=>Object.assign(new Error(message),{status});

async function mount(answers,{accept=true}={}){
 const dom=new JSDOM('<main></main>'),root=dom.window.document.querySelector('main'),calls=[],asked=[];let expired=0;
 const view=mountLearnings(root,{
  api:async(path,options={})=>{calls.push({path,...options});const answer=answers.shift();if(answer instanceof Error)throw answer;return answer},
  url:resource=>'/'+resource,confirms:value=>value?.ok===true,confirm:async question=>{asked.push(question);return accept},
  failure:e=>e.message,formatDate:String,onSessionExpired:()=>{expired++}});
 await tick();
 return {dom,root,calls,asked,view,expired:()=>expired,button:action=>root.querySelector(`[data-act="${action}"]`)};
}

test('undo asks first, sends one command and shows what the server confirmed',async()=>{
 const id='a'.repeat(12);
 const ui=await mount([snapshot([newest(id,'proposta','undo'),row('b'.repeat(12),'proposta',{kind:'created'})]),snapshot([newest('c'.repeat(12),'proposta','redo',{kind:'undone',origin:'person',by:'you'})])]);
 assert.equal(ui.root.querySelectorAll('[data-act]').length,1,'only the latest change can move');
 assert.match(ui.root.textContent,/1 alteração anterior/);
 ui.button('undo').click();await tick();
 assert.match(ui.asked[0].message,/Vale para novas conversas/);
 const {path,method,body}=ui.calls[1];
 assert.deepEqual([path,method,body.action,body.learning_id],['/learnings/actions','POST','undo',id]);
 assert.match(body.idempotency_key,/^[0-9a-f-]{36}$/);
 assert.match(ui.root.querySelector('[role="status"]').textContent,/Alteração desfeita/);
 assert.match(ui.root.textContent,/por você/);assert(ui.button('redo'));assert.equal(ui.view.busy(),false);
});

test('declining sends nothing and a viewer has no buttons',async()=>{
 const ui=await mount([snapshot([newest('a'.repeat(12),'proposta','undo')])],{accept:false});
 ui.button('undo').click();await tick();assert.equal(ui.calls.length,1);
 const viewer=await mount([snapshot([newest('a'.repeat(12),'proposta','undo',{capabilities:{act:false}})],{archived:[{skill:'antiga',capabilities:{act:false}}],capabilities:{act:false}})]);
 assert.equal(viewer.root.querySelector('[data-act]'),null);assert.match(viewer.root.textContent,/permite consultar/);
});

test('archived processes come back by name; maintenance, old history and locks are explained',async()=>{
 const ui=await mount([snapshot([row('c'.repeat(12),'antiga',{kind:'archived',reason:'archived'}),row('a'.repeat(12),'travado',{reason:'locked'}),row('d'.repeat(12),'segundo',{reason:'locked'}),newest('b'.repeat(12),'limpeza','undo',{origin:'maintenance'})],{archived:[{skill:'antiga',capabilities:{act:true}},{skill:'dupla',reason:'ambiguous',capabilities:{act:false}}],unavailable:155}),snapshot([])]);
 assert.match(ui.root.textContent,/travado no Hermes/);assert.match(ui.root.textContent,/neste servidor: 155\./);
 assert(ui.root.querySelector('[data-section="maintenance"]').textContent.includes('limpeza'));
 assert.deepEqual([...ui.root.querySelectorAll('.live-learning h3')].map(h=>h.textContent),['travado','segundo','antiga','dupla','limpeza']);
 const archived=ui.root.querySelector('[data-section="archived"]');
 assert.match(archived.textContent,/Processo arquivado/);assert.equal(archived.querySelector('[data-detail]'),null);
 assert.match(archived.textContent,/mais de uma versão/);assert.equal(ui.root.querySelectorAll('[data-act="restore"]').length,1);
 ui.button('restore').click();await tick();
 assert.deepEqual([ui.calls[1].body.action,ui.calls[1].body.skill,'learning_id' in ui.calls[1].body],['restore','antiga',false]);
});

test('a refused change reloads the list, an expired session leaves',async()=>{
 const item=newest('a'.repeat(12),'proposta','undo');
 const ui=await mount([snapshot([item]),fail(409,'Este aprendizado mudou.'),snapshot([row('b'.repeat(12),'proposta',{reason:'changed'})])]);
 ui.button('undo').click();await tick();
 assert.match(ui.root.textContent,/Este aprendizado mudou\. A lista foi atualizada/);assert.equal(ui.button('undo'),null);
 const gone=await mount([fail(401)]);assert.equal(gone.expired(),1);
 const wrong=await mount([{learnings:[],archived:[]}]);assert.match(wrong.root.textContent,/não confirmou os aprendizados/);
});

test('the difference is loaded on demand and all text is escaped',async()=>{
 const id='a'.repeat(12);
 const ui=await mount([snapshot([newest(id,'<b>x</b>','undo')]),{ok:true,learning_id:id,omitted:0,files:[{name:'SKILL.md',readable:true,state:'changed',truncated:false,lines:[['same','a'],['removed','<img src=x>'],['added','novo']]}]}]);
 assert.equal(ui.root.querySelector('b'),null);assert.equal(ui.calls.length,1);
 const details=ui.root.querySelector('[data-detail]');details.open=true;details.dispatchEvent(new ui.dom.window.Event('toggle'));await tick();
 assert.equal(ui.calls[1].path,'/learnings/'+id);assert.equal(details.querySelector('img'),null);
 assert.match(details.textContent,/Saiu<img src=x>Entrounovo/);
 assert.match(learningDetailMarkup({files:[{name:'foto.png',readable:false,state:'added',lines:[]}]}),/não pode ser mostrado/);
});

test('the three parts of the area link to each other',()=>{
 const dom=new JSDOM(knowledgeHeading('memory','Texto'));
 assert.deepEqual([...dom.window.document.querySelectorAll('nav a')].map(a=>[a.getAttribute('href'),a.getAttribute('aria-current')]),[['#knowledge',null],['#rules',null],['#memory','page']]);
});
