import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';
import {mountIntegrationConfigurations} from '../dist/integration-configurations.js';
import {mountTenantIntegrations} from '../dist/tenant-integrations.js';
import {mountPanelAssistant} from '../dist/panel-assistant.js';
import {createPanelActionRunner} from '../dist/panel-assistant-actions.js';
import {USER_CONTEXT_MARKER} from '../dist/message-content.js';

const dom=new JSDOM('<main></main>',{url:'https://panel.example'});
globalThis.document=dom.window.document;
const root=document.querySelector('main'),scope={organizationId:'org-a',agentId:'agent-a',profileId:'default'};
const id='11111111-1111-4111-8111-111111111111';
let rows=[],calls=[],fail=false,delay=null,view,panel;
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
const help=[];
const onHelp=details=>help.push(details);
try{
 view=mount({onHelp});await flush();assert.equal(calls.length,1);assert.equal(calls[0].options.method,undefined,'mount only reads configuration');
 const manual=root.querySelector('.integration-config-manual');assert.equal(manual.open,false);
 assert.equal(root.querySelector('textarea,[data-config-intent]'),null,'the form is only shown in the editor');
 click('.integration-config-manual summary');assert.equal(manual.open,true);
 await view.refresh();assert.equal(manual.open,true);

 click('[data-config-new="api"]');set('[name=name]','Minha API');set('[data-setting=base_url]','https://api.example.test/v1');set('[data-secret=token]','FAKE_TOKEN_FOR_LOCAL_TEST');
 fail=true;submit();await flush();assert.match(document.querySelector('[data-config-feedback]').textContent,/Não foi possível salvar/);assert(!root.textContent.includes('FAKE_SECRET'));
 const first=calls.at(-1).options.body.idempotency_key;fail=false;submit();await flush();
 assert.equal(calls.at(-1).options.body.idempotency_key,first,'retry uses the same key');assert.equal(calls.at(-1).options.body.configuration.credentials.token,'FAKE_TOKEN_FOR_LOCAL_TEST');
 assert.match(root.textContent,/Salva · não verificada/);assert(!root.textContent.includes('MUST_NOT_RENDER'));assert(!root.innerHTML.includes('FAKE_TOKEN'));assert.equal(document.querySelector('[role=dialog]'),null);
 assert.equal(dom.window.localStorage.length,0);assert.equal(dom.window.sessionStorage.length,0);

 rows[0].settings={...rows[0].settings,scopes:'FAKE_SENSITIVE_SETTING'};await view.refresh();
 const beforeHelp=calls.length;click('[data-config-help]');
 assert.deepEqual(help.at(-1).source,{kind:'integration_configuration',id});assert.match(help.at(-1).excerpt,/Minha API/);
 assert.match(help.at(-1).excerpt,/Salva · não verificada/);assert.deepEqual(view.helpContext(id),help.at(-1));
 assert(!JSON.stringify(help.at(-1)).match(/MUST_NOT_RENDER|FAKE_SENSITIVE_SETTING|api\.example/));
 assert.equal(view.helpContext('other-agent'),null);assert.equal(calls.length,beforeHelp);
 click('[data-config-edit]');const secret=document.querySelector('[data-secret=token]');assert.equal(secret.value,'');assert.match(secret.placeholder,/Já informado/);
 set('[name=name]','FAKE_SECRET_IN_UNSAVED_NAME');set('[data-setting=base_url]','https://api.example.test/?token=FAKE_SETTING_DRAFT');
 set('[data-secret=token]','SYNTHETIC_DRAFT');click('[data-config-form-help]');
 assert.deepEqual(help.at(-1).source,{kind:'integration_configuration',id});assert.match(help.at(-1).excerpt,/em edição/);
 assert(!JSON.stringify(help.at(-1)).match(/SYNTHETIC_DRAFT|FAKE_SETTING_DRAFT|FAKE_SECRET_IN_UNSAVED_NAME/));
 assert.equal(calls.length,beforeHelp);assert.equal(document.querySelector('.integration-config-backdrop').hidden,true);
 assert.equal(view.canPrepare(),false,'a proposal cannot replace a suspended edit');
 click('[data-config-resume]');assert.equal(document.querySelector('.integration-config-backdrop').hidden,false);
 assert.equal(secret.value,'SYNTHETIC_DRAFT','the credential field is still present on explicit resume');
 assert.equal(document.querySelector('[data-setting=base_url]').value,'https://api.example.test/?token=FAKE_SETTING_DRAFT');
 click('[data-config-cancel]');assert.equal(secret.value,'','close clears detached secret inputs too');
 document.querySelector('[data-config-edit]').focus();click('[data-config-edit]');submit();await flush();
 assert.deepEqual(calls.at(-1).options.body.configuration.credentials,{},'blank edit preserves the stored credential');
 assert.equal(document.activeElement,root.querySelector('[data-config-edit]'),'save restores focus to the new edit button');
 click('[data-config-remove]');const before=calls.length;click('[data-config-cancel]');assert.equal(calls.length,before);
 document.querySelector('[data-config-remove]').focus();click('[data-config-remove]');click('[data-remove-confirm]');await flush();
 assert.equal(rows.length,0);assert.match(root.textContent,/Configuração removida/);
 assert.equal(document.activeElement,root.querySelector('[data-config-refresh]'),'removal restores focus to a remaining control');view.destroy();

 const prepareStates=[];
 view=mount({onHelp:()=>false,onContextChange:()=>prepareStates.push(view.canPrepare())});
 await flush();assert.equal(prepareStates.at(-1),true);click('[data-config-new="oauth2"]');assert.equal(document.querySelector('[name=auth_type]').value,'oauth2');
 await flush();assert.equal(prepareStates.at(-1),false,'opening the editor updates Steve action availability');
 for(const field of ['authorization_url','token_url','client_id','scopes','redirect_uri'])assert(document.querySelector(`[data-setting=${field}]`),field);
 assert.equal(document.querySelector('[data-secret=client_secret]').required,false);
 set('[data-secret=client_secret]','FAKE_OAUTH_DRAFT');click('[data-config-form-help]');
 assert.match(document.querySelector('[data-config-feedback]').textContent,/O chat do Steve está indisponível/);
 assert.equal(document.querySelector('.integration-config-backdrop').hidden,false);
 assert.equal(document.querySelector('[data-secret=client_secret]').value,'FAKE_OAUTH_DRAFT');click('[data-config-cancel]');
 await flush();assert.equal(prepareStates.at(-1),true,'closing the editor re-enables reviewable proposals');
 click('[data-config-new="mcp"]');assert.equal(document.querySelector('[data-setting=transport]').value,'streamable_http');set('[data-setting=url]','https://mcp.example.test/server');
 const auth=set('[name=auth_type]','api_key');auth.dispatchEvent(new dom.window.Event('change',{bubbles:true}));
 assert.equal(document.querySelector('[data-setting=url]').value,'https://mcp.example.test/server');assert.equal(document.querySelector('[data-setting=header_name]').value,'X-API-Key');
 const key=set('[data-secret=api_key]','FAKE_KEY');auth.value='oauth2';auth.dispatchEvent(new dom.window.Event('change',{bubbles:true}));assert.equal(key.value,'','auth changes clear detached secret inputs');assert(!document.querySelector('[data-secret=api_key]'));assert(!document.body.textContent.includes('FAKE_KEY'));
 click('[data-config-cancel]');
 const beforePrepare=calls.length;
 assert.equal(view.canPrepare(),true);
 assert.equal(view.prepare({kind:'api',name:'CRM da equipe',auth_type:'api_key',id,settings:{base_url:'https://api.example.test/v1',header_name:'X-API-Key',api_key:'FAKE_IN_PROPOSAL'},credentials:{api_key:'FAKE_IN_PROPOSAL'}}),true);
 assert.match(document.querySelector('[role=dialog] h3').textContent,/Revisar configuração sugerida pelo Steve/);
 assert.equal(document.querySelector('[name=name]').value,'CRM da equipe');assert.equal(document.querySelector('[data-setting=base_url]').value,'https://api.example.test/v1');
 assert.equal(document.querySelector('[data-secret=api_key]').value,'');assert(!document.body.innerHTML.includes('FAKE_IN_PROPOSAL'));
 assert.equal(calls.length,beforePrepare,'a proposal only opens the form');click('[data-config-cancel]');view.destroy();

 rows=[{id,revision:1,name:'Integração consultável',kind:'mcp',auth_type:'none'}];
 view=mount({readOnly:true,onHelp});await flush();assert([...root.querySelectorAll('[data-config-new]')].every(button=>button.disabled));
 assert.equal(view.open({kind:'api'}),false);assert.equal(view.canPrepare(),false);assert.equal(root.querySelector('[data-config-edit]'),null);
 assert.doesNotMatch(root.querySelector('[data-configuration]').textContent,/Autorizar a conta e verificar a conexão/);
 click('[data-config-details]');
 assert.match(document.querySelector('[data-access-details]').textContent,/MCP/);
 assert.match(document.querySelector('[data-access-details]').textContent,/Sem autenticação/);
 assert.match(document.querySelector('[data-access-details]').textContent,/Ações ainda não verificadas/);
 click('[data-config-close]');
 assert.equal(document.activeElement,root.querySelector('[data-config-details]'));
 click('[data-config-help]');assert.deepEqual(help.at(-1).source,{kind:'integration_configuration',id});assert.match(help.at(-1).excerpt,/um operador/);
 assert.equal(document.querySelector('[role=dialog]'),null);view.destroy();
 const beforeUnavailable=calls.length;view=mount({available:false,onHelp});
 assert.equal(view.openGuide('Airtable'),true);
 assert.match(help.at(-1).excerpt,/Serviço: Airtable/);assert.match(help.at(-1).excerpt,/ainda não permite salvar/);
 assert.equal(view.canPrepare(),false);assert.equal(calls.length,beforeUnavailable);view.destroy();
 view=mountIntegrationConfigurations(root,{api:async()=>result({profile_id:'other-profile'}),url:s=>s,...scope,available:true});await flush();
 assert.match(root.textContent,/Não foi possível consultar/);assert.equal(view.helpContext(id),null);assert.equal(root.querySelector('[data-config-help]'),null);view.destroy();
 rows=[];

 view=mount();await flush();click('[data-config-new=api]');set('[name=name]','API');set('[data-setting=base_url]','https://api.example.test');set('[data-secret=token]','FAKE_PENDING');delay={};submit();await flush();view.destroy();delay.resolve(result());delay=null;await flush();assert.equal(root.children.length,0);assert.equal(document.querySelector('[role=dialog]'),null);

 // Full integration screen: brand logos, Advanced presets and configuration independent of polling.
 const notion={id:'notion',name:'Notion',kind:'composio',state:'disconnected',configured:true,can_connect:true,can_disconnect:false};
 const snapshot=()=>({organization_id:scope.organizationId,agent_id:scope.agentId,profile_id:scope.profileId,read_only:false,configuration_setup:{available:true},connection_setup:{state:'ready'},integrations:[notion]});
 calls=[];const screenApi=async(url,options={})=>{calls.push({url,options});return url.includes('/configurations')?result():snapshot()};
 const host=document.createElement('div');document.body.append(host);
 const proposal={kind:'integration_configuration_prepare',values:{kind:'api',name:'API da equipe',auth_type:'bearer',settings:{base_url:'https://api.example.com/v1'}}};
 const chatCalls=[];
 let selected=null;
 const context=()=>({key:'org/agent/default/integrations',title:selected?.title||'Integrações',screen:'integrations',profile_id:scope.profileId,
  data:{scope,...(selected?{selected_item:selected}:{})},actions:[proposal.kind]});
 const apply=createPanelActionRunner({getContext:context,canWrite:()=>true,getIntegrations:()=>view,
  api:()=>assert.fail('Reviewing a configuration does not call an API')});
 const steve={appearance:{hair:'#633217'}};
 panel=mountPanelAssistant(host,{onApply:apply,steve,request:async (action,payload)=>{
  chatCalls.push({action,payload});
  return {enabled:true,conversation_id:id,conversations:[{id,kind:'chat',purpose:'panel_assistant',profile_ids:['default'],status:'completed',
   messages:[],runs:[],panel_proposal:proposal}]};
 }});
 view=mountTenantIntegrations(root,{api:screenApi,url:s=>'/integrations'+s,...scope,mode:'tools',onHelp(details,options){
  selected=details;panel.open(context(),{suggestion:details?.suggestions[0],focusComposer:true,...options});
 }});await flush();
 const launcher=host.querySelector('.pa-launcher'),drawer=host.querySelector('.pa-drawer');
 const row=root.querySelector('.tenant-integration-steve');assert.equal(row.hidden,true);assert.equal(launcher.hidden,false);
 const trigger=view.setSteve(steve);panel.setLocalLauncher(trigger);
 assert.equal(row.hidden,false);assert.equal(root.firstElementChild,row);assert.equal(launcher.hidden,true);
 assert.equal(row.querySelector('.agent-portrait').dataset.agentPortrait,launcher.querySelector('.agent-portrait').dataset.agentPortrait);
 assert.equal(trigger.getAttribute('aria-controls'),drawer.id);assert.equal(trigger.getAttribute('aria-expanded'),'false');
 trigger.focus();trigger.click();assert.equal(drawer.hidden,false);assert.equal(trigger.getAttribute('aria-expanded'),'true');
 assert.equal(document.activeElement,drawer.querySelector('textarea'));assert.equal(chatCalls.length,0);
 assert.match(drawer.querySelector('.pa-footnote').textContent,/formulário de configuração/);
 const composer=drawer.querySelector('textarea');
 const input=value=>{composer.value=value;composer.dispatchEvent(new dom.window.Event('input',{bubbles:true}));};
 const send=()=>drawer.querySelector('form').dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));
 const escape=()=>document.activeElement.dispatchEvent(new dom.window.KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
 for(const value of ['Minha chave de API: FAKE_LOCAL_KEY','Authorization: Bearer EXEMPLO_TOKEN','https://mcp.example.test/?token=FAKE_TOKEN']){
  input(value);send();assert.equal(chatCalls.length,0);assert.match(drawer.querySelector('.pa-feedback').textContent,/Remova possíveis credenciais/);
 }
 input('');escape();assert.equal(document.activeElement,trigger);assert.equal(trigger.getAttribute('aria-expanded'),'false');
 assert(root.querySelector('[data-integration=notion] .integration-brand').src.endsWith('/assets/integrations/notion.svg'));
 click('[data-advanced=notion] summary');
 const originalCardButton=root.querySelector('[data-guide-config]');originalCardButton.focus();originalCardButton.click();
 assert.equal(drawer.hidden,false);assert.equal(document.activeElement,composer);assert.match(drawer.querySelector('.pa-context').textContent,/Notion/);
 assert.match(view.helpContext('setup').excerpt,/Serviço: Notion/);assert.equal(chatCalls.length,0);
 notion.reason_code='profile_unsupported';await view.refresh();
 escape();assert.equal(document.activeElement,root.querySelector('[data-guide-config]'));assert.notEqual(document.activeElement,originalCardButton);
 trigger.click();assert.doesNotMatch(drawer.querySelector('.pa-context').textContent,/Notion/);
 assert.equal(composer.value,'','opening the general chat discards only the untouched card suggestion');
 input('Quero consultar pedidos na API da equipe');send();await flush();
 assert.equal(chatCalls[0].action,'create');
 assert.match(chatCalls[0].payload.message,/Quero consultar pedidos na API da equipe/);
 const envelope=JSON.parse(chatCalls[0].payload.message.split(USER_CONTEXT_MARKER)[1]);
 assert.equal(JSON.parse(envelope.excerpt).screen,'integrations');
 const countBeforeReview=calls.length;
 click('[data-pa=apply]');await flush();
 assert.equal(calls.length,countBeforeReview);assert.equal(document.querySelector('[name=name]').value,'API da equipe');
 assert.equal(document.querySelector('[data-setting=base_url]').value,'https://api.example.com/v1');
 assert.equal(document.querySelector('[data-secret=token]').value,'');
 assert.equal(view.canPrepareConfiguration(),false,'a draft cannot be overwritten by another suggestion');
 set('[data-secret=token]','INTEGRATED_FIXTURE_TOKEN');click('[data-config-form-help]');
 assert(!JSON.stringify(selected).includes('INTEGRATED_FIXTURE_TOKEN'));
 panel.close();assert.equal(document.activeElement,root.querySelector('[data-config-resume]'));
 click('[data-config-resume]');assert.equal(document.querySelector('[data-secret=token]').value,'INTEGRATED_FIXTURE_TOKEN');
 click('[data-config-cancel]');await flush();assert.equal(view.canPrepareConfiguration(),true);
 panel.setLocalLauncher(view.setSteve(null));assert.equal(launcher.hidden,false);
 assert.equal(trigger.hasAttribute('aria-controls'),false);panel.destroy();host.remove();

 const advanced=root.querySelector('[data-advanced=notion]');assert.equal(advanced.open,true);
 assert.equal(calls.filter(call=>call.options.method==='POST').length,0);
 click('[data-api-config]');assert.equal(document.querySelector('[name=name]').value,'Notion');assert.equal(document.querySelector('[data-setting=base_url]').value,'https://api.notion.com/v1');assert.match(document.querySelector('[data-secret=token]').closest('label').textContent,/Notion/);
 set('[data-secret=token]','FAKE_NOTION_DRAFT');const stable=document.querySelector('[data-secret=token]');await view.refresh();await flush();assert.equal(document.querySelector('[data-secret=token]'),stable);assert.equal(stable.value,'FAKE_NOTION_DRAFT','status refresh does not erase configuration drafts');
 click('[data-config-cancel]');click('[data-connect=notion]');await flush();assert(calls.some(call=>call.url.endsWith('/notion/connect')&&call.options.method==='POST'));assert.equal(document.querySelector('[role=dialog]'),null);
 view.destroy();assert.equal(document.querySelector('[role=dialog]'),null);
 console.log('PASS: compact Steve entry, real drawer, contextual focus, explicit review, preserved drafts, credential handling, manual API/OAuth/MCP, retry and removal.');
}finally{panel?.destroy();view?.destroy();dom.window.close()}
