import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {JSDOM} from 'jsdom';
const html=await readFile(new URL('../dist/index.html',import.meta.url),'utf8');
const live=await readFile(new URL('../dist/live.js',import.meta.url),'utf8');
test('agent management is global and provider stays inside agent settings',()=>{
 const dom=new JSDOM(html);const doc=dom.window.document;
 assert.equal(doc.querySelector('.workspace-nav [href="#team"]').textContent.trim(),'Agentes');
 assert(doc.querySelector('.workspace-nav [href="#office"]'));
 assert(doc.querySelector('.workspace-nav [href="#work"]'));
 assert.equal(doc.querySelector('.agent-nav [href="#team"]'),null);
 assert.equal(doc.querySelector('#sidebar [href="#intelligence"]'),null);
 dom.window.close();
});
test('breadcrumbs and current navigation reflect general versus individual scope',()=>{
 const dom=new JSDOM(html);const document=dom.window.document;let current='team', toolConnections=false;
 const start=live.indexOf('function updateShellNavigation(){'),end=live.indexOf('function closeAccount(',start);
 const update=new Function('document','page','agents','agentId','organizations','organizationId','areaNames','organizationPages','toolConnectionsLocation',`${live.slice(start,end)}; updateShellNavigation();`);
 const render=()=>update(document,()=>current,[{id:'a',name:'Steve'}],'a',[{id:'o',name:'Doers'}],'o',
  {team:'Agentes',intelligence:'IA e modelo',routines:'Rotinas',integrations:'Integrações','organization-tools':'Ferramentas da equipe'},['organization','organization-tools'],()=>toolConnections);
 render();assert.equal(document.querySelector('#breadcrumb-agent').textContent,'Doers');assert.equal(document.querySelector('#breadcrumb-area').textContent,'Agentes');
 current='intelligence';render();assert.equal(document.querySelector('#breadcrumb-agent').textContent,'Agentes');assert.equal(document.querySelector('#breadcrumb-area').textContent,'Steve · IA e modelo');assert.equal(document.querySelector('.workspace-nav [href="#team"]').getAttribute('aria-current'),'page');
 current='routines';render();assert.equal(document.querySelector('#breadcrumb-agent').textContent,'Steve');assert.equal(document.querySelector('.workspace-nav [href="#team"]').getAttribute('aria-current'),null);
 current='integrations';render();assert.equal(document.querySelector('#breadcrumb-agent').textContent,'Steve');
 toolConnections=true;render();assert.equal(document.querySelector('#breadcrumb-agent').textContent,'Doers'); current='organization-tools';render();assert.equal(document.querySelector('#breadcrumb-agent').textContent,'Doers');assert.equal(document.querySelector('#breadcrumb-area').textContent,'Ferramentas da equipe');
 dom.window.close();
});
