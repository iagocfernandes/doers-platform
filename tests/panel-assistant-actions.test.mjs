import {test} from 'node:test';import assert from 'node:assert/strict';
import {createPanelActionRunner} from '../dist/panel-assistant-actions.js';
const own={organization_id:'org',agent_id:'parent',profile_id:'default'};
const fixture=()=>({key:'org/parent/default/routines',profile_id:'default',screen:'routines',actions:['routine_update','memory_update','profile_update','navigate'],data:{scope:{organization_id:'org',parent_id:'parent',profile_id:'default'},routines:[{id:'job',name:'Briefing',enabled:true,revision:'r1',capabilities:{toggle:true,edit:true}}],entries:[{id:'m1',revision:'m1',section:'profile',editable:true,text:'Antigo'}],memory_editable:true,profile:{id:'default',revision:'p1',capabilities:{edit:true},appearance:{shirt:'#112233',hairstyle:'curly',accessory:'glasses'}}}});
function harness(){let context=fixture(),allowed=true,attempt=0;const calls=[],snapshots=[];let handler=async(path,options)=>{if(path.includes('routines/'))return{...own,routines:[{...context.data.routines[0],...options.body}]};if(path.includes('memory/'))return{...own,entries:[{id:'m2',section:'profile',text:options.body.text}]};return{profiles:[{id:'default',appearance:options.body.appearance}]};};const apply=createPanelActionRunner({getContext:()=>structuredClone(context),canWrite:()=>allowed,api:async(path,options)=>{calls.push({path,options});attempt++;return handler(path,options,attempt);},url:(path,expected)=>expected.data.scope.profile_id+'/'+path,getEditor:()=>null,onSnapshot:(type,value)=>snapshots.push({type,value})});return{apply,calls,snapshots,get context(){return context;},set context(v){context=v;},set allowed(v){allowed=v;},set handler(v){handler=v;}};}
test('scope, role, server revision and exact available resource gate every apply',async()=>{
 const h=harness(),expected=structuredClone(h.context),p={kind:'routine_update',values:{id:'job',changes:{enabled:false}}};
 h.allowed=false;await assert.rejects(h.apply(p,expected),{code:'read_only'});h.allowed=true;h.context.data.scope.profile_id='ana';await assert.rejects(h.apply(p,expected),{code:'context_changed'});assert.equal(h.calls.length,0);
 h.context=fixture();await assert.rejects(h.apply({...p,values:{...p.values,id:'foreign'}},expected),{code:'unavailable'});await h.apply(p,expected);assert.equal(h.calls[0].options.body.revision,'r1');assert.equal(h.calls[0].path,'default/routines/job');assert.equal(h.snapshots[0].type,'routines');
});
test('ambiguous failures reuse idempotency; unconfirmed writes never claim success',async()=>{
 const h=harness(),ctx=structuredClone(h.context),p={kind:'routine_update',values:{id:'job',changes:{enabled:false}}};h.handler=async(path,opt,n)=>{if(n===1)throw new Error('offline');return{...own,routines:[{id:'job',enabled:true}]};};
 await assert.rejects(h.apply(p,ctx),/offline/);await assert.rejects(h.apply(p,ctx),{code:'confirmation_pending'});assert.equal(h.calls[0].options.body.idempotency_key,h.calls[1].options.body.idempotency_key);assert.equal(h.snapshots.length,0);
});
test('memory uses the viewed revision and confirms changed hashes by section and text',async()=>{
 const h=harness();await h.apply({kind:'memory_update',values:{id:'m1',text:'Corrigido'}},h.context);assert.equal(h.calls[0].options.body.revision,'m1');assert.equal(h.snapshots[0].value.entries[0].id,'m2');
});
test('an answer from another target, or without identity, never becomes the confirmed state',async()=>{
 for(const [p,rows] of [[{kind:'routine_update',values:{id:'job',changes:{enabled:false}}},{routines:[{id:'job',enabled:false}]}],[{kind:'memory_update',values:{id:'m1',text:'Corrigido'}},{entries:[{id:'m2',section:'profile',text:'Corrigido'}]}]]){
  for(const wrong of [{organization_id:'other'},{agent_id:'other'},{profile_id:'ana'},{profile_id:undefined}]){
   const h=harness();h.handler=async()=>({...own,...wrong,...rows});
   await assert.rejects(h.apply(p,h.context),{code:'confirmation_pending'});assert.equal(h.snapshots.length,0);assert.equal(h.calls.length,2);
  }
  const h=harness();h.handler=async(path,options)=>options?.method==='PATCH'?{...own,profile_id:undefined,...rows}:{...own,...rows};
  await h.apply(p,h.context);assert.equal(h.snapshots.length,1,'a releitura identificada confirma a alteração');
 }
});
test('partial appearance keeps the other saved choices outside the editor',async()=>{
 const h=harness();await h.apply({kind:'profile_update',values:{appearance:{shirt:'#445566'}}},h.context);assert.deepEqual(h.calls[0].options.body.appearance,{shirt:'#445566',hairstyle:'curly',accessory:'glasses'});assert.equal(h.calls[0].options.body.revision,'p1');
});
test('new avatar options require support and preserve the rest of the appearance', async()=>{
 const h=harness(), proposal={kind:'profile_update',values:{appearance:{gender:'feminine',outfit:'dress',jewelry:'hoops'}}};
 await assert.rejects(h.apply(proposal,h.context),{code:'read_only'});
 assert.equal(h.calls.length,0);
 h.context.data.profile.capabilities.avatar_styles=true;
 await h.apply(proposal,h.context);
 assert.deepEqual(h.calls[0].options.body.appearance,
  {shirt:'#112233',hairstyle:'curly',accessory:'glasses',gender:'feminine',outfit:'dress',jewelry:'hoops'});
});
test('wardrobe proposals require the expanded catalog and preserve the existing outfit', async()=>{
 const h=harness(), proposal={kind:'profile_update',values:{appearance:{bottom:'shorts',footwear:'sneakers'}}};
 h.context.data.profile.capabilities.avatar_styles=true;
 await assert.rejects(h.apply(proposal,h.context),{code:'read_only'});
 assert.equal(h.calls.length,0);
 h.context.data.profile.capabilities.avatar_wardrobe=true;
 await h.apply(proposal,h.context);
 assert.deepEqual(h.calls[0].options.body.appearance,
  {shirt:'#112233',hairstyle:'curly',accessory:'glasses',bottom:'shorts',footwear:'sneakers'});
});
test('profile field restrictions block mixed proposals outside the editor',async()=>{
 const h=harness();h.context.data.profile.editable_fields=['appearance'];
 await assert.rejects(h.apply({kind:'profile_update',values:{soul:'Bloqueado',appearance:{shirt:'#445566'}}},h.context),{code:'read_only'});
 assert.equal(h.calls.length,0);
 await h.apply({kind:'profile_update',values:{appearance:{shirt:'#445566'}}},h.context);
 assert.equal(h.calls.length,1);
 assert.equal(h.calls[0].options.body.appearance.shirt,'#445566');
});
test('context changes during mutation cannot replace another page snapshot',async()=>{
 const h=harness(),ctx=structuredClone(h.context);h.handler=async()=>{h.context.key='other-agent';return{routines:[{id:'job',enabled:false}]};};await assert.rejects(h.apply({kind:'routine_update',values:{id:'job',changes:{enabled:false}}},ctx),{code:'context_changed'});assert.equal(h.snapshots.length,0);
});

const taskId='11111111-1111-4111-8111-111111111111',propId='22222222-2222-4222-8222-222222222222',otherProp='33333333-3333-4333-8333-333333333333';
function workHarness(){
 let ctx={key:'org/parent/default/work',screen:'work',actions:['work_open','work_update'],data:{scope:{organization_id:'org',parent_id:'parent',profile_id:'default'},work:[{id:taskId,title:'Original',revision:7,property_values:{[propId]:'Antigo',[otherProp]:42},capabilities:{update:true}}],projects:[],work_profiles:[{id:'default',name:'Steve'}],property_definitions:[{id:propId,type:'text',name:'Texto'},{id:otherProp,type:'number',name:'Número'}]}},allowed=true,handler;
 const calls=[];const work={openItem:async id=>calls.push({open:id}),updateItem:async(id,changes,options)=>{calls.push({id,changes,options});if(handler)return handler(id,changes,options);return{...ctx.data.work[0],...changes,revision:8};}};
 const apply=createPanelActionRunner({getContext:()=>structuredClone(ctx),canWrite:()=>allowed,getWork:()=>work,getEditor:()=>null,api:()=>{throw Error('Work must use the shared mutation path');},url:()=>''});
 return{apply,calls,work,get context(){return ctx;},set context(v){ctx=v;},set allowed(v){allowed=v;},set handler(v){handler=v;}};
}
const updateWork=changes=>({kind:'work_update',values:{id:taskId,changes}});
test('work actions use trusted IDs/revision, explicit navigation, and preserve omitted custom properties',async()=>{
 const h=workHarness();await h.apply({kind:'work_open',values:{id:taskId}},h.context);assert.deepEqual(h.calls[0],{open:taskId});
 await h.apply(updateWork({title:'Novo',property_values:{[propId]:'Atualizado'}}),h.context);
 assert.equal(h.calls[1].options.revision,7);assert.equal(h.calls[1].options.source,'assistant');assert.deepEqual(h.calls[1].changes.property_values,{[propId]:'Atualizado',[otherProp]:42});
 await assert.rejects(h.apply({kind:'work_open',values:{id:otherProp}},h.context),{code:'unavailable'});
});
test('work refuses stale context, dirty draft, readonly, unknown handles, and wrong property types before writing',async()=>{
 const h=workHarness(),expected=structuredClone(h.context);h.context.data.work[0].revision=8;await assert.rejects(h.apply(updateWork({status:'waiting'}),expected),{code:'context_changed'});h.context=expected;
 h.allowed=false;await assert.rejects(h.apply(updateWork({status:'waiting'}),h.context),{code:'read_only'});h.allowed=true;
 h.context.data.work_form={kind:'task',dirty:true,task:{...h.context.data.work[0],dirty:true}};await assert.rejects(h.apply(updateWork({title:'Novo'}),h.context),{code:'unsaved_changes'});delete h.context.data.work_form;
 for(const changes of [{assignee_profile_id:'foreign'},{project_id:otherProp},{property_values:{[propId]:2}},{property_values:{[otherProp]:'wrong'}}])await assert.rejects(h.apply(updateWork(changes),h.context));
 assert.equal(h.calls.length,0);
});
test('work preserves backend completion/execution errors; conflict never retries with a new revision',async()=>{
 const h=workHarness(),expected=structuredClone(h.context),p=updateWork({status:'completed'});h.handler=async()=>{throw Object.assign(Error('conflict'),{status:409,code:'work_revision_conflict'});};
 await assert.rejects(h.apply(p,expected),{status:409});await assert.rejects(h.apply(p,expected),{status:409});assert.equal(h.calls.length,2);assert.equal(h.calls[0].options.key,h.calls[1].options.key);assert.equal(h.calls[1].options.revision,7);
 h.handler=async()=>{throw Object.assign(Error('evidence required'),{status:400,code:'work_outcome_required'});};await assert.rejects(h.apply(p,expected),{code:'work_outcome_required'});
 h.handler=async()=>{throw Object.assign(Error('active'),{status:409,code:'work_execution_active'});};await assert.rejects(h.apply(p,expected),{code:'work_execution_active'});
});
test('work confirms saved values and refuses success after navigation during mutation',async()=>{
 const h=workHarness(),expected=structuredClone(h.context);h.handler=async()=>({...h.context.data.work[0],revision:8});await assert.rejects(h.apply(updateWork({title:'Novo'}),expected),{code:'confirmation_pending'});
 h.handler=async(id,changes)=>{h.context.key='elsewhere';return{id,revision:8,...changes};};await assert.rejects(h.apply(updateWork({title:'Novo'}),expected),{code:'context_changed'});
});
test('work human assignment uses the organization roster, rejects ambiguous targets and confirms effective creator on reset',async()=>{
 const userId='44444444-4444-4444-8444-444444444444',creator='55555555-5555-4555-8555-555555555555',h=workHarness();
 Object.assign(h.context.data.work[0],{creator_id:creator,assignee_profile_id:'default',assignee_user_id:null});h.context.data.work_members=[{id:userId,name:'Diego',role:'operator'}];
 await assert.rejects(h.apply(updateWork({assignee_user_id:otherProp}),h.context),{code:'unavailable'});
 await assert.rejects(h.apply(updateWork({assignee_user_id:userId,assignee_profile_id:'default'}),h.context),{code:'invalid_proposal'});assert.equal(h.calls.length,0);
 h.handler=async(id,changes)=>({...h.context.data.work[0],...changes,assignee_profile_id:changes.assignee_profile_id??null,assignee_user_id:changes.assignee_user_id??creator,revision:8});
 await h.apply(updateWork({assignee_user_id:userId}),h.context);assert.equal(h.calls[0].changes.assignee_user_id,userId);assert.equal(h.calls[0].options.revision,7);
 await h.apply(updateWork({assignee_user_id:null}),h.context);assert.equal(h.calls.length,2);
 h.handler=async()=>({...h.context.data.work[0],assignee_profile_id:null,assignee_user_id:creator,revision:8});
 await assert.rejects(h.apply(updateWork({assignee_user_id:userId}),h.context),{code:'confirmation_pending'});
});

test('integration draft opens only the current eligible editor, with no request or write',async()=>{
 const kind='integration_configuration_prepare';
 const values={kind:'api',name:'API da equipe',auth_type:'api_key',settings:{base_url:'https://api.acme.com/v1'}};
 const proposal={kind,values};
 const expected={...fixture(),screen:'integrations',profile_id:'default',revision:'r1',actions:[kind]};
 let context=expected, canWrite=true, canPrepare=true, prepared=true;
 const openings=[];
 const apply=createPanelActionRunner({
  getContext:()=>context,canWrite:()=>canWrite,
  getIntegrations:()=>({canPrepareConfiguration:()=>canPrepare,prepareConfiguration:value=>{openings.push(value);return prepared;}}),
  api:()=>assert.fail('Opening the editor must not call an API'),
  onSnapshot:()=>assert.fail('Opening the editor must not publish saved state'),
 });
 await assert.rejects(apply({...proposal,values:{...values,credentials:{token:'unsafe'}}},expected),{code:'invalid_proposal'});
 canWrite=false;await assert.rejects(apply(proposal,expected),{code:'read_only'});canWrite=true;
 context={...expected,revision:'r2'};await assert.rejects(apply(proposal,expected),{code:'context_changed'});
 context={...expected,profile_id:'ana'};await assert.rejects(apply(proposal,expected),{code:'context_changed'});
 context={...expected,data:{scope:{...expected.data.scope,organization_id:'other'}}};await assert.rejects(apply(proposal,expected),{code:'context_changed'});
 context={...expected,screen:'overview'};await assert.rejects(apply(proposal,expected),{code:'unavailable'});
 context={...expected,actions:[]};await assert.rejects(apply(proposal,context),{code:'unavailable'});
 context=expected;canPrepare=false;await assert.rejects(apply(proposal,expected),{code:'unsaved_changes'});
 assert.deepEqual(openings,[]);
 canPrepare=true;prepared=false;await assert.rejects(apply(proposal,expected),{code:'unsaved_changes'});
 prepared=true;assert.deepEqual(await apply(proposal,expected),{message:'Configuração preparada para revisão.'});
 assert.deepEqual(openings,[values,values]);
});
