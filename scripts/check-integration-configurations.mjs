import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';
import {mountIntegrationConfigurations} from '../dist/integration-configurations.js';
import {mountTenantIntegrations} from '../dist/tenant-integrations.js';

const dom=new JSDOM('<main></main>',{url:'https://panel.example'});
globalThis.document=dom.window.document;
const root=document.querySelector('main'),scope={organizationId:'org-a',agentId:'agent-a',profileId:'default'};
const id='11111111-1111-4111-8111-111111111111';
let rows=[],calls=[],fail=false,delay=null,view;
const result=extra=>({organization_id:scope.organizationId,agent_id:scope.agentId,profile_id:scope.profileId,configurations:rows,available:true,read_only:false,...extra});
const api=async(url,options={})=>{
 calls.push({url,options});
 if(delay)return new Promise(resolve=>{delay.resolve=resolve});
 if(fail&&options.method==='POST')throw new Error('FAKE_SECRET_NOT_FOR_OUTPUT');
 if(options.method==='POST'){
  if(url.endsWith('/remove'))rows=[];
  else {const c=options.body.configuration;rows=[{...c,id,revision:1,state:'configured',verification:'not_verified',secret_fields_set:Object.keys(c.credentials),credentials:{token:'MUST_NOT_RENDER'}}]}
 }
 return result();
};
const flush=async()=>{for(let i=0;i<24;i++)await Promise.resolve()};
const mount=opts=>mountIntegrationConfigurations(root,{api,url:suffix=>suffix,...scope,available:true,...opts});
const set=(selector,value)=>{const input=document.querySelector(selector);assert(input,selector);input.value=value;return input};
const click=selector=>{const node=document.querySelector(selector);assert(node,selector);node.click()};
const submit=()=>document.querySelector('[data-config-form]').dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));
try{
 view=mount();await flush();assert.equal(calls.length,1);assert.equal(calls[0].options.method,undefined,'mount only reads configuration');
 click('[data-config-new="api"]');set('[name=name]','Minha API');set('[data-setting=base_url]','https://api.example.test/v1');set('[data-secret=token]','FAKE_TOKEN_FOR_LOCAL_TEST');
 fail=true;submit();await flush();assert.match(document.querySelector('[data-config-feedback]').textContent,/Não foi possível salvar/);assert(!root.textContent.includes('FAKE_SECRET'));
 const first=calls.at(-1).options.body.idempotency_key;fail=false;submit();await flush();
 assert.equal(calls.at(-1).options.body.idempotency_key,first,'retry uses the same key');assert.equal(calls.at(-1).options.body.configuration.credentials.token,'FAKE_TOKEN_FOR_LOCAL_TEST');
 assert.match(root.textContent,/Salva · não verificada/);assert(!root.textContent.includes('MUST_NOT_RENDER'));assert(!root.innerHTML.includes('FAKE_TOKEN'));assert.equal(document.querySelector('[role=dialog]'),null);
 assert.equal(dom.window.localStorage.length,0);assert.equal(dom.window.sessionStorage.length,0);

 click('[data-config-edit]');const secret=document.querySelector('[data-secret=token]');assert.equal(secret.value,'');assert.match(secret.placeholder,/Já informado/);
 set('[data-secret=token]','SYNTHETIC_DRAFT');click('[data-config-cancel]');assert.equal(secret.value,'','close clears detached secret inputs too');
 click('[data-config-edit]');submit();await flush();assert.deepEqual(calls.at(-1).options.body.configuration.credentials,{},'blank edit preserves the stored credential');
 click('[data-config-remove]');const before=calls.length;click('[data-config-cancel]');assert.equal(calls.length,before);
 click('[data-config-remove]');click('[data-remove-confirm]');await flush();assert.equal(rows.length,0);assert.match(root.textContent,/Configuração removida/);view.destroy();

 view=mount();await flush();click('[data-config-new="oauth2"]');assert.equal(document.querySelector('[name=auth_type]').value,'oauth2');
 for(const field of ['authorization_url','token_url','client_id','scopes','redirect_uri'])assert(document.querySelector(`[data-setting=${field}]`),field);
 assert.equal(document.querySelector('[data-secret=client_secret]').required,false);click('[data-config-cancel]');
 click('[data-config-new="mcp"]');assert.equal(document.querySelector('[data-setting=transport]').value,'streamable_http');set('[data-setting=url]','https://mcp.example.test/server');
 const auth=set('[name=auth_type]','api_key');auth.dispatchEvent(new dom.window.Event('change',{bubbles:true}));
 assert.equal(document.querySelector('[data-setting=url]').value,'https://mcp.example.test/server');assert.equal(document.querySelector('[data-setting=header_name]').value,'X-API-Key');
 const key=set('[data-secret=api_key]','FAKE_KEY');auth.value='oauth2';auth.dispatchEvent(new dom.window.Event('change',{bubbles:true}));assert.equal(key.value,'','auth changes clear detached secret inputs');assert(!document.querySelector('[data-secret=api_key]'));assert(!document.body.textContent.includes('FAKE_KEY'));
 click('[data-config-cancel]');view.destroy();

 view=mount({readOnly:true});await flush();assert([...root.querySelectorAll('[data-config-new]')].every(button=>button.disabled));view.open({kind:'api'});assert.equal(document.querySelector('[role=dialog]'),null);view.destroy();
 const previous=api;view=mountIntegrationConfigurations(root,{api:async()=>result({profile_id:'other-profile'}),url:s=>s,...scope,available:true});await flush();assert.match(root.textContent,/Não foi possível consultar/);view.destroy();

 view=mount();await flush();click('[data-config-new=api]');set('[name=name]','API');set('[data-setting=base_url]','https://api.example.test');set('[data-secret=token]','FAKE_PENDING');delay={};submit();await flush();view.destroy();delay.resolve(result());delay=null;await flush();assert.equal(root.children.length,0);assert.equal(document.querySelector('[role=dialog]'),null);

 // Full integration screen: brand logos, Advanced presets and configuration independent of polling.
 const snapshot=()=>({organization_id:scope.organizationId,agent_id:scope.agentId,profile_id:scope.profileId,read_only:false,configuration_setup:{available:true},connection_setup:{state:'ready'},integrations:[{id:'notion',name:'Notion',kind:'composio',state:'disconnected',configured:true,can_connect:true,can_disconnect:false}]});
 calls=[];const screenApi=async(url,options={})=>{calls.push({url,options});return url.includes('/configurations')?result():snapshot()};
 view=mountTenantIntegrations(root,{api:screenApi,url:s=>'/integrations'+s,...scope,mode:'tools'});await flush();
 assert(root.querySelector('[data-integration=notion] .integration-brand').src.endsWith('/assets/integrations/notion.svg'));
 const advanced=root.querySelector('[data-advanced=notion]');assert.equal(advanced.open,false);
 click('[data-advanced=notion] summary');assert.equal(advanced.open,true);assert.equal(calls.filter(call=>call.options.method==='POST').length,0);
 click('[data-api-config]');assert.equal(document.querySelector('[name=name]').value,'Notion');assert.equal(document.querySelector('[data-setting=base_url]').value,'https://api.notion.com/v1');assert.match(document.querySelector('[data-secret=token]').closest('label').textContent,/Notion/);
 set('[data-secret=token]','FAKE_NOTION_DRAFT');const stable=document.querySelector('[data-secret=token]');await view.refresh();await flush();assert.equal(document.querySelector('[data-secret=token]'),stable);assert.equal(stable.value,'FAKE_NOTION_DRAFT','status refresh does not erase configuration drafts');
 click('[data-config-cancel]');click('[data-connect=notion]');await flush();assert(calls.some(call=>call.url.endsWith('/notion/connect')&&call.options.method==='POST'));assert.equal(document.querySelector('[role=dialog]'),null);
 view.destroy();assert.equal(document.querySelector('[role=dialog]'),null);
 console.log('PASS: API/OAuth/MCP forms, service-specific fields, secret cleanup, read-only, retry, scope, removal, local logos and stable drafts. No remote connections.');
}finally{view?.destroy();dom.window.close()}
