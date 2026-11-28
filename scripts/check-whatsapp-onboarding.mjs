import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {registerHooks} from 'node:module';
import {setImmediate} from 'node:timers/promises';
import {JSDOM} from 'jsdom';

const index = await readFile(new URL('../dist/index.html', import.meta.url), 'utf8');
const live = new URL('../dist/live.js', import.meta.url);
const fixtureModule = 'data:text/javascript,export const createClient=()=>globalThis.whatsappFixtureClient';
const hook = registerHooks({resolve(specifier, context, next) {
  if (specifier === './vendor/supabase.js' && context.parentURL?.startsWith(live.href)) {
    return {url:fixtureModule, shortCircuit:true};
  }
  return next(specifier, context);
}});
const actor = {id:'actor-a',email:'owner@example.test'};
const png = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aWQAAAABJRU5ErkJggg==';
const channel = (state = 'disconnected', fields = {}) => ({
  id:'whatsapp', name:'WhatsApp', kind:'channel', state, configured:true,
  observed_at:new Date().toISOString(), can_connect:state==='disconnected', can_disconnect:state==='connected', ...fields,
});
let fixtureNumber = 0;

async function runFixture({organizations, catalog = {}, hash = '', initialChannel = channel(), rejectSave = false}, test) {
  const dom = new JSDOM(index,{url:'https://panel.example/'+hash, pretendToBeVisual:true});
  const {window} = dom;
  const globals = Object.fromEntries(['document','location','history','sessionStorage','localStorage','CustomEvent','HTMLElement','Node','innerWidth','AbortController','AbortSignal'].map(name=>[name,window[name]]));
  window.matchMedia=() => ({matches:false,addEventListener(){},removeEventListener(){}});
  const calls = [];
  const response = (value, status = 200) => Response.json(value, {status});
  const list = organizations.map(org=>({...org,name:org.id}));
  let whatsapp = initialChannel;
  let authChange;
  Object.assign(globalThis,globals,{
    window,
    matchMedia:window.matchMedia,
    requestAnimationFrame:window.requestAnimationFrame.bind(window),
    cancelAnimationFrame:window.cancelAnimationFrame.bind(window),
    whatsappFixtureClient:{auth:{
      onAuthStateChange(callback){authChange=callback;},
      initialize:async()=>({}),
      getSession:async()=>({data:{session:{user:actor,access_token:'fixture'}}}),
    }},
    fetch:async(path, options)=>{
      const url=new URL(path,window.location.origin);
      const method=options.method,body=options.body&&JSON.parse(options.body);
      calls.push({url,method,body});
      if (url.pathname==='/api/config') return response({mode:'supabase',configured:true,auth:{url:'https://auth.example',publishable_key:'fixture'}});
      if (url.pathname==='/api/session') return response({user:actor});
      if (url.pathname==='/api/organizations') return response({organizations:list});
      const edit=/^\/api\/organizations\/([^/]+)\/whatsapp-onboarding$/.exec(url.pathname);
      if (edit&&method==='PATCH') {
        if (rejectSave) return response({},503);
        const organization=list.find(org=>org.id===edit[1]);
        assert.equal(organization.role,'owner');
        organization.whatsapp_onboarding=body.state;
        return response({organization_id:organization.id,whatsapp_onboarding:body.state});
      }
      const org=list.find(item=>item.id===url.searchParams.get('organization_id'));
      if (!org) return response({},404);
      const agents=catalog[org.id]||[{id:org.id.replace('org','agent'),name:'Steve',runtime_status:'configured'}];
      if (url.pathname==='/api/agents') return response({agents});
      const agent=agents.find(item=>url.pathname.startsWith('/api/agents/'+item.id+'/'));
      if (!agent) return response({},404);
      const agentId=agent.id;
      const resource=url.pathname.slice(('/api/agents/'+agentId+'/').length);
      const profiles=agent.profiles||[{id:'default',name:agent.name,visible:true}];
      if (resource==='profiles') return response({profiles});
      if (resource==='office') return response({organization_id:org.id,agent_id:agentId,profiles:[{id:'default',name:'Steve',visible:true}]});
      if (resource==='office/conversations') return response({enabled:true,capabilities:{chat:true},conversations:[]});
      if (resource==='provider/models') return response({models:[]});
      if (resource==='routines') return response({routines:[]});
      if (resource==='processes'||resource==='runtime'||resource==='memory') return response({});
      if (resource.startsWith('integrations')) {
        const profileId=url.searchParams.get('profile_id');
        assert.ok(profiles.some(profile=>profile.id===profileId));
        if (method==='POST'&&resource==='integrations/whatsapp/connect') {
          whatsapp=channel('qr_pending',{qr_data_url:png,expires_at:new Date(Date.now()+20000).toISOString()});
        }
        if (method==='POST'&&resource==='integrations/whatsapp/native-pairing/connect') {
          whatsapp=channel('qr_pending',{connection_mode:'native',active_session:true,qr_data_url:png,expires_at:new Date(Date.now()+20000).toISOString(),activation_generation:'11111111-1111-4111-8111-111111111111'});
        }
        return response({organization_id:org.id,agent_id:agentId,profile_id:profileId,role:org.role,read_only:org.role==='viewer',integrations:[whatsapp]});
      }
      return response({},404);
    },
  });
  const domErrors=[];
  window.addEventListener('error',event=>domErrors.push(event.error));
  const module = new URL(live);module.searchParams.set('fixture',++fixtureNumber);
  const title = () => window.document.querySelector('#page-content h2')?.textContent;
  const wait = async(predicate, description)=>{
    for(let attempts=0;attempts<40;attempts++){
      if(predicate())return;
      if(domErrors.length)throw domErrors[0];
      await setImmediate();
    }
    assert.fail(description+' | '+title()+' | '+window.document.querySelector('#page-content').textContent.trim().slice(0,320));
  };
  try {
    await import(module.href);
    await test({window,calls,title,wait,setChannel:value=>{whatsapp=value;}});
    assert.deepEqual(domErrors,[]);
  } finally {
    authChange?.('SIGNED_OUT',null);
    window.close();
  }
}

const owner = (id, whatsapp_onboarding='pending') => ({id,role:'owner',whatsapp_onboarding});
const officeChat = window => {
  const title=window.document.querySelector('#ol-drawer-title');
  const input=window.document.querySelector('.oa-compose textarea');
  return title?.textContent==='Conversas'&&!title.closest('[hidden]')&&input&&!input.disabled;
};
try {
  await runFixture({organizations:[owner('org-a')]},async({window,calls,title,wait})=>{
    await wait(()=>window.document.querySelector('[data-connect="whatsapp"]'),'owner receives the WhatsApp setup step');
    assert.equal(window.location.hash,'#onboarding/whatsapp/org-a/agent-a/default');
    assert.equal(title(),'Conectar WhatsApp');
    assert.equal(calls.some(call=>call.method==='POST'),false);
    window.document.querySelector('[data-onboarding-later]').click();
    await wait(()=>officeChat(window),'Fazer depois opens a usable Office conversation');
    assert.equal(window.location.hash,'#conversations');
    assert.deepEqual(calls.find(call=>call.method==='PATCH')?.body,{state:'deferred'});
    assert.equal(calls.some(call=>call.method==='POST'),false);
    assert.ok(calls.some(call=>call.url.pathname.endsWith('/office/conversations')));
    window.location.hash='#connections';
    await wait(()=>window.document.querySelector('[data-channel-setup]'),'Canais offers the same setup step after deferral');
    assert.equal(title(),'Canais');
    assert.equal(window.document.querySelector('[data-connect="whatsapp"]'),null);
    assert.equal(calls.some(call=>call.method==='POST'),false);
  });

  await runFixture({organizations:[owner('org-a')],catalog:{'org-a':[
    {id:'agent-alpha',name:'Alfa',runtime_status:'configured'},
    {id:'agent-steve',name:'Steve',runtime_status:'configured'},
  ]}},async({window,calls,title,wait})=>{
    await wait(()=>title()==='Escolha o agente para o WhatsApp','multiple parents require an explicit selection');
    assert.equal(window.location.hash,'#onboarding/whatsapp/org-a');
    assert.equal(calls.some(call=>call.url.pathname.endsWith('/integrations')),false);
    window.document.querySelector('[data-whatsapp-onboarding-agents] a[href$="/agent-steve/default"]').click();
    await wait(()=>window.document.querySelector('[data-connect="whatsapp"]'),'selected parent receives the setup step');
    assert.equal(window.location.hash,'#onboarding/whatsapp/org-a/agent-steve/default');
    assert.ok(calls.some(call=>call.url.pathname==='/api/agents/agent-steve/integrations'));
    assert.equal(calls.some(call=>call.url.pathname==='/api/agents/agent-alpha/integrations'||call.method==='POST'),false);
  });

  await runFixture({organizations:[owner('org-a','deferred')],hash:'#connections',
    initialChannel:channel('connected',{connection_mode:'native',active_session:true,can_connect:true,can_disconnect:false})},async({window,calls,title,wait})=>{
    await wait(()=>window.document.querySelector('[data-channel-setup]'),'the existing deferred Steve can enter the same setup step from Canais');
    const setup=window.document.querySelector('[data-channel-setup]');
    assert.equal(setup.hash,'#onboarding/whatsapp/org-a/agent-a/default');
    assert.equal(window.document.querySelector('[data-connect="whatsapp"]'),null);
    setup.click();
    await wait(()=>window.document.querySelector('[data-connect="whatsapp"]'),'native onboarding offers the scoped renewal action');
    assert.equal(title(),'Conectar WhatsApp');
    assert.equal(window.document.querySelector('.tenant-channel-state').dataset.state,'current_session');
    assert.equal(calls.some(call=>call.method==='POST'),false);
    window.document.querySelector('[data-connect="whatsapp"]').click();
    await wait(()=>window.document.querySelector('.tenant-onboarding-qr img'),'native QR is embedded in the same setup step');
    assert.ok(calls.some(call=>call.method==='POST'&&call.url.pathname==='/api/agents/agent-a/integrations/whatsapp/native-pairing/connect'&&call.url.searchParams.get('profile_id')==='default'));
  });

  await runFixture({organizations:[owner('org-a','deferred'),owner('org-b')],hash:'#onboarding/whatsapp/org-b/agent-b/default',
    initialChannel:channel('qr_pending',{qr_data_url:png,expires_at:new Date(Date.now()+20000).toISOString()})},async({window,calls,title,wait,setChannel})=>{
    await wait(()=>window.document.querySelector('.tenant-onboarding-qr img'),'reload restores the QR for its original workspace');
    assert.equal(calls.some(call=>call.url.searchParams.get('organization_id')==='org-a'),false);
    setChannel(channel('connected',{connected_number:'+12025550123'}));
    window.document.querySelector('#refresh').click();
    await wait(()=>!window.document.querySelector('[data-onboarding-continue]').hidden,'scan automatically confirms connection');
    assert.equal(window.document.querySelector('.tenant-onboarding-qr img'),null);
    assert.deepEqual(calls.find(call=>call.method==='PATCH')?.body,{state:'done'});
    assert.equal(calls.some(call=>call.method==='POST'),false);
    window.document.querySelector('[data-onboarding-continue]').click();
    await wait(()=>officeChat(window),'confirmed owner enters Office conversations');
  });

  for (const [organization, initialChannel, probes] of [
    [{id:'org-a',role:'operator',whatsapp_onboarding:'pending'},channel(),0],
    [{id:'org-a',role:'owner'},channel(),0],
    [owner('org-a','deferred'),channel(),0],
    [owner('org-a'),channel('connected'),1],
  ]) {
    await runFixture({organizations:[organization],initialChannel},async({window,calls,title,wait})=>{
      await wait(()=>title()==='Visão geral','preserve the default workspace entry');
      assert.equal(window.location.hash,'');
      assert.equal(calls.filter(call=>call.url.pathname.endsWith('/integrations')).length,probes);
      assert.equal(calls.some(call=>call.method==='POST'||call.method==='PATCH'),false);
    });
  }
  await runFixture({organizations:[owner('org-a')],rejectSave:true},async({window,title,wait})=>{
    await wait(()=>window.document.querySelector('[data-connect="whatsapp"]'),'WhatsApp setup is available');
    window.document.querySelector('[data-onboarding-later]').click();
    await wait(()=>officeChat(window),'the user can enter Office conversations after a failed save');
    assert.match(window.document.querySelector('[data-whatsapp-onboarding-notice]').textContent,/preferência não foi salva/);
  });

  const managementURL='https://fazenda.example/#gestao/conexoes';
  const managedAgent={id:'agent-a',name:'Steve',runtime_status:'configured',whatsapp_management_url:managementURL,
    profiles:[{id:'default',name:'Steve',visible:true},{id:'support',name:'Clara',visible:true}]};
  const catalog={'org-a':[managedAgent], 'org-b':[{id:'agent-b',name:'Outro Steve',runtime_status:'configured'}]};
  const requestsChannel=call=>/\/(integrations|whatsapp\/access)(\/|$)/.test(call.url.pathname);
  await runFixture({organizations:[owner('org-a'),owner('org-b','deferred')],catalog},async({window,calls,title,wait})=>{
    const doc=window.document;
    await wait(()=>title()==='Visão geral','managed workspace skips the panel onboarding probe');
    assert.equal(window.location.hash,'');
    window.location.hash='#connections';
    await wait(()=>doc.querySelector('[data-whatsapp-management] a'),'Canais displays the Fazenda settings link');
    assert.equal(title(),'Canais');
    const link=doc.querySelector('[data-whatsapp-management] a');
    assert.equal(link.href,managementURL);
    assert.equal(link.target,'_blank');
    assert.ok(link.relList.contains('noopener')&&link.relList.contains('noreferrer'));
    assert.match(link.textContent,/Conectar ou gerenciar WhatsApp/);
    assert.match(link.closest('article').textContent,/app Fazenda.*QR code.*status da conexão.*permissões/);
    assert.equal(doc.querySelector('[data-channel-state], [data-recheck], #whatsapp-access-root'),null);
    assert.equal(doc.querySelector('#refresh').hidden,true);
    assert.equal(calls.some(requestsChannel),false);

    doc.querySelector('#agent-picker button').click();
    doc.querySelector('#agent-picker [data-option="1"]').click();
    await wait(()=>calls.some(call=>requestsChannel(call)&&call.url.searchParams.get('profile_id')==='support'),'secondary profile keeps the standard channel view');
    assert.equal(doc.querySelector('[data-whatsapp-management]'),null);
    assert.equal(doc.querySelector('#refresh').hidden,false);

    doc.querySelector('#workspace-picker button').click();
    doc.querySelector('#workspace-picker [data-option="1"]').click();
    await wait(()=>doc.querySelector('[data-channel-setup]'),'other workspace keeps panel onboarding');
    assert.equal(doc.querySelector('[data-whatsapp-management]'),null);
    assert.equal(calls.some(call=>call.method==='POST'||call.method==='PATCH'),false);
  });

  await runFixture({organizations:[owner('org-a')],catalog,hash:'#onboarding/whatsapp/org-a/agent-a/default'},async({window,calls,wait})=>{
    await wait(()=>window.document.querySelector('[data-whatsapp-management]'),'an existing onboarding link directs the managed profile to Canais');
    assert.equal(window.location.hash,'#connections');
    assert.equal(calls.some(requestsChannel),false);
  });

  for (const [role,url] of [['operator',managementURL],['viewer',managementURL],['owner','javascript:alert(1)']]) {
    await runFixture({organizations:[{id:'org-a',role,whatsapp_onboarding:'deferred'}],
      catalog:{'org-a':[{...managedAgent,whatsapp_management_url:url}]},hash:'#connections'},async({window,calls,wait})=>{
      await wait(()=>calls.some(requestsChannel),'standard channels remain available without an owner management link');
      assert.equal(window.document.querySelector('[data-whatsapp-management]'),null);
      assert.equal(window.document.querySelector('#refresh').hidden,false);
    });
  }
  console.log('PASS: real shell preserves scoped WhatsApp onboarding and shows the Fazenda management link only to the bound default profile owner.');
} finally {hook.deregister();}
