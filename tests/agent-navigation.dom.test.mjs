import test from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {JSDOM} from 'jsdom';
const html=await readFile(new URL('../dist/index.html',import.meta.url),'utf8');
const live=await readFile(new URL('../dist/live.js',import.meta.url),'utf8');
test('agent management is global and provider stays inside agent settings',()=>{
 const dom=new JSDOM(html);const doc=dom.window.document;
 assert.equal(doc.querySelector('.workspace-nav [href="#team"]').textContent.trim(),'Agents');
 assert.deepEqual([...doc.querySelectorAll('.workspace-nav a')].map(link=>link.dataset.page),['today','conversations','work','team','office']);
 assert(doc.querySelector('#tab-bar #mobile-menu'),'the phone bar holds the button of the whole menu');
 assert(doc.querySelector('.workspace-nav [href="#office"]'));
 assert(doc.querySelector('.workspace-nav [href="#work"]'));
 assert.equal(doc.querySelector('.agent-nav [href="#team"]'),null);
 assert.equal(doc.querySelector('#sidebar [href="#intelligence"]'),null);
 dom.window.close();
});
test('breadcrumbs and current navigation reflect general versus individual scope',()=>{
 const dom=new JSDOM(html);const document=dom.window.document;let current='team';
 const start=live.indexOf('function updateShellNavigation(){'),end=live.indexOf('function closeAccount(',start);
 const helpers=live.split('\n').filter(line=>/^const (isSaas|organizationTab|usesExternalWorkspace)=/.test(line)).join('\n');
 const update=new Function('document','page','agents','agentId','organizations','organizationId','areaNames','config','location',
  `${helpers}\nconst refresh=document.createElement('button'),user={id:'u'},authScreen='',placeSidebar=()=>{},whatsappManagementURL=()=>'';\n${live.slice(start,end)}\nupdateShellNavigation();`);
 const organizations=[{id:'o',name:'Doers',slug:'doers'},{id:'g',name:'Operação Gustavo',slug:'operacao-gustavo'}];
 const render=(organizationId='o',mode='supabase',hash='#'+current)=>update(document,()=>current,[{id:'a',name:'Steve'}],'a',
  organizations,organizationId,{team:'Agents',conversations:'Chat',intelligence:'IA e modelo',routines:'Routines','whatsapp-onboarding':'Configuração do WhatsApp'},{mode},{hash});
 render();assert.equal(document.querySelector('#breadcrumb-agent').textContent,'Doers');assert.equal(document.querySelector('#breadcrumb-area').textContent,'Agents');
 assert.equal(document.body.hasAttribute('data-external-workspace'),false);
 render('g');assert.equal(document.querySelector('#breadcrumb-agent').textContent,'Operação Gustavo');
 assert.equal(document.body.hasAttribute('data-external-workspace'),true);
 render('g','local');assert.equal(document.body.hasAttribute('data-external-workspace'),false);
 current='intelligence';render();assert.equal(document.querySelector('#breadcrumb-agent').textContent,'Agents');assert.equal(document.querySelector('#breadcrumb-area').textContent,'Steve · IA e modelo');assert.equal(document.querySelector('.workspace-nav [href="#team"]').getAttribute('aria-current'),'page');
 current='routines';render();assert.equal(document.querySelector('#breadcrumb-agent').textContent,'Steve');assert.equal(document.querySelector('.workspace-nav [href="#team"]').getAttribute('aria-current'),null);
 current='conversations';render('o','supabase','#conversations/c1');
 for(const place of ['.workspace-nav','#tab-bar'])assert.equal(document.querySelector(place+' [aria-current="page"]').getAttribute('href'),'#conversations');
 assert.equal(document.querySelector('#breadcrumb-agent').textContent,'Doers');assert.equal(document.querySelector('#breadcrumb-area').textContent,'Chat');
 current='whatsapp-onboarding';render('o','supabase','#onboarding/whatsapp/o/a/default');
 assert.equal(document.querySelector('#breadcrumb-agent').textContent,'Doers');assert.equal(document.querySelector('#breadcrumb-area').textContent,'Configuração do WhatsApp');
 dom.window.close();
});
