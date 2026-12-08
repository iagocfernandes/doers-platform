import assert from 'node:assert/strict';
import {agentIdentity,agentResourceURL,agentIntegrationURL,flattenAgentCatalog} from '../dist/agent-context.js';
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
const catalog=new URL(agentIntegrationURL('/catalog?query=Google+Sheets&cursor=a%2Bb%3D&category=documents','parent-a~writer','org-a',agents),'https://example.test');
assert.equal(catalog.pathname,'/api/agents/parent-a/integrations/catalog');
assert.equal(catalog.searchParams.get('organization_id'),'org-a');
assert.equal(catalog.searchParams.get('profile_id'),'writer');
assert.equal(catalog.searchParams.get('query'),'Google Sheets');
assert.equal(catalog.searchParams.get('cursor'),'a+b=');
assert.equal(catalog.searchParams.get('category'),'documents');
assert.equal(catalog.searchParams.getAll('organization_id').length,1);
for(const slug of ['0codekit','_1password','_2chat']){
 const connect=new URL(agentIntegrationURL('/'+slug+'/connect','parent-a~writer','org-a',agents),'https://example.test');
 assert.equal(connect.pathname,'/api/agents/parent-a/integrations/'+slug+'/connect');
 assert.equal(connect.searchParams.get('organization_id'),'org-a');assert.equal(connect.searchParams.get('profile_id'),'writer');
}
for(const suffix of ['/catalog?organization_id=other','/catalog?profile_id=default','//evil.test','https://evil.test'])assert.throws(()=>agentIntegrationURL(suffix,'parent-a~writer','org-a',agents));
for(const [suffix, selected, profile] of [
 ...['/gmail/capabilities','/configurations/12345678-1234-1234-1234-123456789abc/remove','/configurations/12345678-1234-1234-1234-123456789abc/runtime'].map(path=>[path,'parent-a~writer','writer']),
 ['/whatsapp/native-pairing/connect','parent-a','default'],
 ['/whatsapp/native-pairing/disconnect','parent-a','default'],
 ...['','/sources','/revoke'].map(path=>['/notion/destination'+path,'parent-a~writer','writer']),
]){
 const base='/api/agents/parent-a/integrations'+suffix+'?organization_id=org-a&profile_id='+profile;
 assert.equal(agentIntegrationURL(suffix,selected,'org-a',agents),base);
 for(const key of ['organization_id','profile_id','category'])assert.throws(()=>agentIntegrationURL(suffix+'?'+key+'=override',selected,'org-a',agents));
}
assert.equal(new URL(agentIntegrationURL('/notion/destination/sources?query=Product+Plans','parent-a~writer','org-a',agents),'https://example.test').searchParams.get('query'),'Product Plans');
for(const suffix of ['/gmail/native-pairing/connect','/whatsapp/native-pairing/rotate','/whatsapp/native-pairing/connect/extra','/whatsapp/native-pairing%2Fconnect','/whatsapp/native-pairing/connect\n','/notion/destination/connect','/notion/destination/revoke/extra','/notion/destination%2Fsources','/notion/destination/sources\n']){
 assert.throws(()=>agentIntegrationURL(suffix,'parent-a','org-a',agents));
}
assert.equal(flattenAgentCatalog(parents,{'parent-a':[{id:'default',name:'Steve'}]}).filter(a=>a.parent_id==='parent-a').length,1,'Steve-only matches the visible office count');
console.log('PASS: first-class agent catalog, cross-parent identity, every individual resource and workspace routing.');
