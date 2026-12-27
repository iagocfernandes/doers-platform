// Hoje with a fictional company: what counts as "needs you", who sees it and what happens when a source fails.
import test,{after} from 'node:test';
import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';

const dom=new JSDOM('<main id="page"></main>',{url:'https://doers.test/#today',pretendToBeVisual:true});
const {window}=dom,{document}=window;
window.matchMedia=()=>({matches:false,addEventListener(){},removeEventListener(){}});
for(const name of ['document','localStorage','MutationObserver','HTMLElement','Element','Node','Event'])Object.defineProperty(globalThis,name,{value:window[name],configurable:true,writable:true});
globalThis.window=window;globalThis.CSS??={escape:value=>String(value).replace(/["\\]/g,'\\$&')};
const {buildToday,greeting,mountToday,summary}=await import('../dist/today-page.js');
after(()=>{window.close();setTimeout(()=>process.exit(process.exitCode||0),50);});

const settle=async()=>{for(let i=0;i<8;i++)await new Promise(resolve=>setTimeout(resolve,2));};
const NOW=new Date('2026-12-22T15:00:00Z'),HOUR=3600000,at=hours=>new Date(NOW.valueOf()+hours*HOUR).toISOString();
const agents=[{id:'P',parent_id:'P',profile_id:'default',name:'Steve',role:'Direção'},{id:'P~ana',parent_id:'P',profile_id:'ana',name:'Ana',role:'Vendas'}];
const talk=(id,more={})=>({id,kind:'chat',title:'Conversa '+id,profile_ids:['default'],status:'completed',updated_at:at(-2),runs:[],messages:[{role:'user',text:'Oi'},{role:'assistant',text:'Pronto '+id}],...more});
const task=(id,more={})=>({id,title:'Tarefa '+id,status:'todo',updated_at:at(-2),execution:{state:'unscheduled'},...more});
const waiting={status:'waiting_for_approval',runs:[{id:'r',status:'waiting_for_approval',approval:{request_id:'q'}}]};
const build=(conversations=[],work=[],more={})=>buildToday({sources:[{parentId:'P',conversations:{conversations,unread_results:more.unread||[]},work}],agents,userId:'eu',now:NOW,...more});
const ids=rows=>rows.map(row=>row.id);

test('what stops an agent comes first, then reviews, then what is late',()=>{
 const view=build([talk('c1'),talk('c2',waiting)],[task('late',{due_at:at(-30)}),task('today-late',{due_at:at(-1)}),task('review',{status:'waiting'}),task('soon',{due_at:at(2)}),task('far',{due_at:at(80)}),task('done',{status:'completed',due_at:at(-30)})],{unread:[{id:'m1',title:'Reunião',result_id:'x'}]});
 assert.equal(view.needs[0].id,'c2');assert.deepEqual(new Set(ids(view.needs).slice(1,3)),new Set(['review','m1']));
 assert.deepEqual(ids(view.needs).slice(3),['late','today-late']);
 assert.match(view.needs.at(-1).detail,/^O prazo era hoje às \d/);
 assert.match(build([],[task('x',{due_at:at(-96)})]).needs[0].detail,/^O prazo era sexta-feira$/);
 assert.deepEqual(ids(view.later),['soon']);assert.deepEqual(ids(view.recent),['c1']);
});
test('an old meeting that waits for a decision shows even out of the recent list',()=>{
 const meeting={id:'m1',title:'Reunião',profile_ids:['default'],status:'waiting_for_approval',updated_at:at(-90)};
 const view=buildToday({sources:[{parentId:'P',conversations:{conversations:[talk('c1'),{...talk('m2'),...meeting,id:'m2',kind:'meeting'}],meeting_presence:[meeting,{...meeting,id:'m2'}]},work:[]}],agents,now:NOW});
 assert.deepEqual(ids(view.needs).sort(),['m1','m2']);
});
test('a task given to a colleague is not waiting for this person',()=>{
 const view=build([],[task('a',{status:'waiting',assignee_user_id:'outra'}),task('b',{status:'waiting',assignee_user_id:'eu'}),task('c',{status:'waiting',assignee_user_id:null})]);
 assert.deepEqual(new Set(ids(view.needs)),new Set(['b','c']));
});
// As the server answers: the work of an agent has its own conversation, seen only by who asked for it.
const run=(state,by='eu',cid='c2')=>({state,approved_by:by,conversation_private:by!=='eu',conversation_id:by==='eu'?cid:null});
test('the same work never shows twice, as task and as conversation',()=>{
 const held=build([talk('c2',{...waiting,kind:'task'})],[task('t',{conversation_id:'origem',execution:run('waiting_for_approval')})]);
 assert.deepEqual(held.needs.map(row=>[row.key,row.target,row.id]),[['work/t','conversation','c2']],'the decision is taken in the conversation of the work');
 const busy=build([talk('c2',{kind:'task',status:'running'})],[task('t',{execution:run('running')})]);
 assert.deepEqual([busy.needs.length,ids(busy.running),busy.recent.length],[0,['t'],0]);
 const done=build([talk('c2',{kind:'task'})],[task('t',{status:'waiting',execution:run('completed')})]);
 assert.deepEqual([ids(done.needs),done.recent.length],[['t'],0]);
});
test('nobody is asked for what only another person can do',()=>{
 const work=[task('decide',{execution:run('waiting_for_approval','outra')}),task('review',{status:'waiting',execution:run('completed','outra')}),task('late',{due_at:at(-30),execution:run('failed','outra')})];
 const view=build([],work);assert.deepEqual([ids(view.needs),ids(view.running)],[['late'],['decide']],'a late task without a person in charge concerns everybody');
 assert.equal(summary({needs:[],running:view.running}),'Nada esperando por você.','work that is stopped is not under way');assert.match(view.running[0].detail,/Espera a decisão de quem pediu/);
 const open=[task('a',{status:'waiting'}),task('b',{due_at:at(-30)})];
 assert.deepEqual(ids(build([],open).needs),['a','b']);assert.equal(build([talk('c1',waiting)],open,{canWrite:false}).needs.length,0,'who only reads is not asked');
});
test('a rule shared by two agents brings one suggestion',()=>{
 const view=build([],[],{suggestions:agents.map(agent=>({id:'s1',skill:'cafe',by:'colleague',at:at(-1),agentId:agent.id}))});
 assert.deepEqual(view.needs.map(row=>[row.key,row.agentId]),[['rule/s1','P']]);
});
test('running work shows apart, and two bindings with the same profile id never mix',()=>{
 const other={id:'Q',parent_id:'Q',profile_id:'default',name:'Bento'};
 const view=buildToday({sources:[{parentId:'P',conversations:{conversations:[talk('c1',{status:'running'})]},work:[]},{parentId:'Q',conversations:{conversations:[talk('q1',{status:'running'})]},work:[]}],agents:[...agents,other],now:NOW});
 assert.deepEqual(view.running.map(row=>[row.id,row.person.name]),[['c1','Steve'],['q1','Bento']]);
});
test('the sentence never says that nothing waits when a source did not answer',()=>{
 assert.equal(summary({needs:[],running:[]}),'Nada esperando por você.');
 assert.equal(summary({needs:[],running:[]},{checking:true}),'Conferindo o que precisa de você…');
 assert.equal(summary({needs:[],running:[]},{partial:true}),'Nada recente esperando por você.');
 assert.equal(summary({needs:[],running:[]},{problem:true}),'Não deu para conferir tudo agora.');
 assert.equal(summary({needs:[1,2],running:[1]}),'2 coisas precisam de você. Um trabalho está em andamento.');
 assert.deepEqual([4,5,12,18].map(hour=>greeting(new Date(2026,11,22,hour))),['Boa noite','Bom dia','Boa tarde','Boa noite']);
});

function open({data={},fail=()=>null,rules=()=>({suggestions:[]}),memory={},...more}={}){
 const page=document.querySelector('#page'),opened=[],fresh=[],calls=[];let expired=0;
 const view=mountToday(page,{userId:'eu',canWrite:true,owner:true,parents:[{id:'P'}],agents:()=>agents,memory,interval:100000,
  read:async(parent,resource,parameters={})=>{calls.push(resource+(parameters.status?'?'+parameters.status:''));const status=fail(resource,parameters);if(status)throw Object.assign(new Error('x'),{status});
   return resource==='work'?{work_items:(data.work||[]).filter(item=>!parameters.status||item.status===parameters.status)}:{conversations:data.conversations||[],unread_results:[]};},
  readRules:async id=>{calls.push('rules '+id);return rules(id);},onOpen:item=>opened.push(item),onNew:id=>fresh.push(id),onExpired:()=>{expired++;},...more});
 return {view,page,opened,fresh,calls,memory,expired:()=>expired,one:selector=>page.querySelector(selector),all:selector=>[...page.querySelectorAll(selector)],text:()=>page.textContent};
}
test('a new company is invited to start with one of its agents',async()=>{
 const ui=open();await settle();
 assert.match(ui.text(),/Sua equipe está pronta para começar/);ui.one('[data-today-new="P~ana"]').click();assert.deepEqual(ui.fresh,['P~ana']);ui.view.destroy();
 const viewer=open({canWrite:false,owner:false});await settle();
 assert.equal(viewer.one('[data-today-new]'),null);assert.equal(viewer.calls.some(call=>call.startsWith('rules')),false,'only the owner decides about rules');viewer.view.destroy();
});
test('text from people and agents is shown as text',async()=>{
 const ui=open({data:{conversations:[talk('c1',{title:'<img src=x onerror=1>'})]}});await settle();
 assert.equal(ui.one('img[src="x"]'),null);assert.match(ui.text(),/<img src=x/);ui.view.destroy();
});
test('an item opens itself, and a rule suggestion opens for the right agent',async()=>{
 const ui=open({data:{conversations:[talk('c1',waiting)]},rules:id=>({suggestions:id==='P~ana'?[{id:'s1',skill:'cafe',by:'colleague',at:at(-1)}]:[]})});await settle();
 ui.one('[data-today="conversation/c1"]').click();ui.one('[data-today="rule/s1"]').click();
 assert.deepEqual(ui.opened.map(item=>[item.target,item.id,item.parentId||item.agentId]),[['conversation','c1','P'],['rule','s1','P~ana']]);ui.view.destroy();
});
test('nothing is called empty before every agent and every rule answered',async()=>{
 let free;const rules=new Promise(resolve=>{free=()=>resolve({suggestions:[]});});
 const ui=open({rules:()=>rules});await settle();assert.match(ui.text(),/Conferindo o que precisa de você/);assert.doesNotMatch(ui.text(),/pronta para começar|Nada/);
 free();await settle();assert.match(ui.text(),/pronta para começar/);ui.view.destroy();
 let second;const slow=new Promise(resolve=>{second=resolve;});
 const two=open({owner:false,parents:[{id:'P'},{id:'Q'}],read:async parent=>{if(parent==='Q')await slow;return {conversations:[],work_items:[]};}});await settle();
 assert.doesNotMatch(two.text(),/pronta para começar|Nada/);second();await settle();assert.match(two.text(),/pronta para começar/);two.view.destroy();
});
test('a company without conversations connected says so, without an error to repeat',async()=>{
 const ui=open({owner:false,read:async(_parent,resource)=>{if(resource==='work')throw Object.assign(new Error('x'),{status:503,code:'office_not_configured'});return {enabled:false,conversations:[]};}});await settle();
 assert.match(ui.text(),/ainda não estão ligadas/);assert.equal(ui.one('.td-problem'),null);assert.equal(ui.one('[data-today-new]'),null);ui.view.destroy();
});
test('what the person may no longer see leaves the screen and the memory',async()=>{
 let status=null;const ui=open({data:{conversations:[talk('c1')],work:[task('t',{status:'waiting'})]},fail:()=>status});await settle();assert.match(ui.text(),/Conversa c1/);
 status=403;await ui.view.refresh();await settle();assert.doesNotMatch(ui.text(),/Conversa c1|Tarefa t/);assert.doesNotMatch(JSON.stringify([...ui.memory.sources.values()]),/c1/);ui.view.destroy();
});
test('one agent whose rules fail keeps what it had and does not make the others be read again',async()=>{
 let broken=false;const ui=open({rules:id=>{if(broken&&id==='P')throw Object.assign(new Error('x'),{status:503});return {suggestions:[{id:'s-'+id,skill:id,by:'colleague',at:at(-1)}]};}});await settle();
 const count=id=>ui.calls.filter(call=>call==='rules '+id).length;assert.deepEqual([count('P'),count('P~ana')],[1,1]);
 broken=true;ui.memory.rules.get('P').until=0;await ui.view.refresh();await ui.view.refresh();await settle();
 assert.deepEqual([count('P'),count('P~ana')],[2,1]);assert.ok(ui.one('[data-today="rule/s-P"]'));assert.ok(ui.one('.td-problem'));
 broken=false;ui.one('[data-today-retry]').click();await settle();assert.equal(count('P'),3);assert.equal(ui.one('.td-problem'),null);ui.view.destroy();
});
test('coming back reads the rules again, so a decided suggestion leaves',async()=>{
 const memory={};let suggestions=[{id:'s1',skill:'cafe',by:'colleague',at:at(-1)}];const rules=id=>({suggestions:id==='P'?suggestions:[]});
 const ui=open({memory,rules});await settle();assert.ok(ui.one('[data-today="rule/s1"]'));ui.view.destroy();
 suggestions=[];const back=open({memory,rules});await settle();assert.equal(back.one('[data-today="rule/s1"]'),null);back.view.destroy();
});
test('the keyboard keeps its place when the page changes',async()=>{
 const data={conversations:[talk('c1')]},ui=open({data});await settle();
 for(const selector of ['a[href="#conversations"]','h1']){ui.one(selector).focus();data.conversations=[talk('c'+selector.length),...data.conversations];await ui.view.refresh();await settle();assert.equal(document.activeElement,ui.one(selector));}
 ui.view.destroy();
});
test('a failed source is told, keeps what was known and recovers',async()=>{
 let broken=true;const ui=open({data:{conversations:[talk('c1')],work:[task('t',{status:'waiting'})]},fail:resource=>broken&&resource==='work'?503:null});await settle();
 assert.match(ui.text(),/Não deu para conferir tudo agora/);assert.match(ui.text(),/Conversa c1/);
 broken=false;ui.one('[data-today-retry]').focus();ui.one('[data-today-retry]').click();await settle();
 assert.match(ui.text(),/Uma coisa precisa de você/);assert.equal(ui.one('.td-problem'),null);assert.equal(document.activeElement,ui.one('h1'),'focus stays on the page');
 broken=true;await ui.view.refresh();await settle();assert.ok(ui.one('[data-today="work/t"]'),'the last known list stays');ui.view.destroy();
});
test('when nothing answers the page says so instead of looking empty; an expired session leaves',async()=>{
 const down=open({fail:()=>503});await settle();assert.match(down.text(),/Não deu para abrir o seu dia agora/);assert.doesNotMatch(down.text(),/Nada esperando|pronta para começar/);down.view.destroy();
 const gone=open({fail:()=>401});await settle();assert.equal(gone.expired(),1);gone.view.destroy();
});
test('a long list opens step by step and coming back shows the last answer at once',async()=>{
 const work=Array.from({length:9},(_,index)=>task('t'+index,{status:'waiting'})),memory={},ui=open({data:{work},memory});await settle();
 assert.equal(ui.all('.is-needed .td-row').length,6);ui.one('[data-today-all]').click();
 assert.equal(ui.all('.is-needed .td-row').length,9);assert.equal(document.activeElement,ui.all('.is-needed .td-row')[6]);ui.view.destroy();
 const back=open({data:{work},memory});assert.equal(back.all('.is-needed .td-row').length,6);back.view.destroy();
});
test('a refresh without news does not touch the page, and a late answer does not come back to life',async()=>{
 const ui=open({data:{conversations:[talk('c1')]}});await settle();const row=ui.one('.td-row');row.focus();
 await ui.view.refresh();await settle();assert.equal(ui.one('.td-row'),row);assert.equal(document.activeElement,row);
 const late=ui.view.refresh();ui.view.destroy();await late;assert.equal(ui.page.innerHTML,'');
});
