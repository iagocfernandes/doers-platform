import assert from 'node:assert/strict';
import {agentIdentity,agentResourceURL,flattenAgentCatalog} from '../dist/agent-context.js';
const parents=[{id:'parent-a',name:'Steve'},{id:'parent-b',name:'Marina'}];
const lists={'parent-a':[{id:'default',name:'Steve',visible:true},{id:'writer',name:'Ana',visible:true},{id:'hidden',name:'Old',visible:false}], 'parent-b':[{id:'default',name:'Marina'},{id:'writer',name:'Outra Ana'}]};
const agents=flattenAgentCatalog(parents,lists);
assert.equal(agents.length,4);assert.equal(new Set(agents.map(a=>a.id)).size,4);
assert.deepEqual(agentIdentity('parent-a~writer',agents),{parentId:'parent-a',profileId:'writer'});
for(const resource of ['routines','routines/same-id','memory','memory/same-id','processes','runtime','provider','provider/attempts/owned/cancel']){
 const url=new URL(agentResourceURL(resource,'parent-a~writer','org-a',agents),'https://example.test');
 assert.equal(url.pathname,'/api/agents/parent-a/'+resource);
 assert.equal(url.searchParams.get('organization_id'),'org-a');assert.equal(url.searchParams.get('profile_id'),'writer');
}
for(const resource of ['office','office/conversations','work','profiles','profiles/writer']){
 const url=new URL(agentResourceURL(resource,'parent-a~writer','org-a',agents),'https://example.test');
 assert.equal(url.searchParams.has('profile_id'),false,'workspace context is not replaced by individual selection');
}
assert.equal(flattenAgentCatalog(parents,{}).length,2,'unavailable profile catalogs never fabricate people');
assert.equal(flattenAgentCatalog(parents,{'parent-a':[{id:'default',name:'Steve'}]}).filter(a=>a.parent_id==='parent-a').length,1,'Steve-only matches the visible office count');
console.log('PASS: first-class agent catalog, cross-parent identity, every individual resource and workspace routing.');
