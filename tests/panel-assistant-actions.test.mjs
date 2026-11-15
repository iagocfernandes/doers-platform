import {test} from 'node:test';import assert from 'node:assert/strict';
import {createPanelActionRunner} from '../dist/panel-assistant-actions.js';
const fixture=()=>({key:'org/parent/default/routines',profile_id:'default',screen:'routines',actions:['routine_update','memory_update','profile_update','navigate'],data:{scope:{organization_id:'org',parent_id:'parent',profile_id:'default'},routines:[{id:'job',name:'Briefing',enabled:true,revision:'r1',capabilities:{toggle:true,edit:true}}],entries:[{id:'m1',revision:'m1',section:'profile',editable:true,text:'Antigo'}],memory_editable:true,profile:{id:'default',revision:'p1',capabilities:{edit:true},appearance:{shirt:'#112233',hairstyle:'curly',accessory:'glasses'}}}});
function harness(){let context=fixture(),allowed=true,attempt=0;const calls=[],snapshots=[];let handler=async(path,options)=>{if(path.includes('routines/'))return{routines:[{...context.data.routines[0],...options.body}]};if(path.includes('memory/'))return{entries:[{id:'m2',section:'profile',text:options.body.text}]};return{profiles:[{id:'default',appearance:options.body.appearance}]};};const apply=createPanelActionRunner({getContext:()=>structuredClone(context),canWrite:()=>allowed,api:async(path,options)=>{calls.push({path,options});attempt++;return handler(path,options,attempt);},url:(path,expected)=>expected.data.scope.profile_id+'/'+path,getEditor:()=>null,onSnapshot:(type,value)=>snapshots.push({type,value})});return{apply,calls,snapshots,get context(){return context;},set context(v){context=v;},set allowed(v){allowed=v;},set handler(v){handler=v;}};}
test('scope, role, server revision and exact available resource gate every apply',async()=>{
 const h=harness(),expected=structuredClone(h.context),p={kind:'routine_update',values:{id:'job',changes:{enabled:false}}};
 h.allowed=false;await assert.rejects(h.apply(p,expected),{code:'read_only'});h.allowed=true;h.context.data.scope.profile_id='ana';await assert.rejects(h.apply(p,expected),{code:'context_changed'});assert.equal(h.calls.length,0);
 h.context=fixture();await assert.rejects(h.apply({...p,values:{...p.values,id:'foreign'}},expected),{code:'unavailable'});await h.apply(p,expected);assert.equal(h.calls[0].options.body.revision,'r1');assert.equal(h.calls[0].path,'default/routines/job');assert.equal(h.snapshots[0].type,'routines');
});
test('ambiguous failures reuse idempotency; unconfirmed writes never claim success',async()=>{
 const h=harness(),ctx=structuredClone(h.context),p={kind:'routine_update',values:{id:'job',changes:{enabled:false}}};h.handler=async(path,opt,n)=>{if(n===1)throw new Error('offline');return{routines:[{id:'job',enabled:true}]};};
 await assert.rejects(h.apply(p,ctx),/offline/);await assert.rejects(h.apply(p,ctx),{code:'confirmation_pending'});assert.equal(h.calls[0].options.body.idempotency_key,h.calls[1].options.body.idempotency_key);assert.equal(h.snapshots.length,0);
});
test('memory uses the viewed revision and confirms changed hashes by section and text',async()=>{
 const h=harness();await h.apply({kind:'memory_update',values:{id:'m1',text:'Corrigido'}},h.context);assert.equal(h.calls[0].options.body.revision,'m1');assert.equal(h.snapshots[0].value.entries[0].id,'m2');
});
test('partial appearance keeps the other saved choices outside the editor',async()=>{
 const h=harness();await h.apply({kind:'profile_update',values:{appearance:{shirt:'#445566'}}},h.context);assert.deepEqual(h.calls[0].options.body.appearance,{shirt:'#445566',hairstyle:'curly',accessory:'glasses'});assert.equal(h.calls[0].options.body.revision,'p1');
});
test('context changes during mutation cannot replace another page snapshot',async()=>{
 const h=harness(),ctx=structuredClone(h.context);h.handler=async()=>{h.context.key='other-agent';return{routines:[{id:'job',enabled:false}]};};await assert.rejects(h.apply({kind:'routine_update',values:{id:'job',changes:{enabled:false}}},ctx),{code:'context_changed'});assert.equal(h.snapshots.length,0);
});
