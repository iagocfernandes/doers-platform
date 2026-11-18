import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {test} from 'node:test';
import {Script} from 'node:vm';
import {mountPanelAssistant} from '../dist/panel-assistant.js';
import {mountSupabaseMcp,supabaseProjectRef} from '../dist/supabase-mcp.js';
import {agentResourceURL} from '../dist/agent-context.js';

const {JSDOM}=await import(process.env.DOERS_UI_DOM_MODULE || 'jsdom');
const callback=new Script(await readFile(new URL('../dist/supabase-mcp-oauth-callback.js',import.meta.url),'utf-8'));
const origin='https://doers.test', returnURL=origin+'/integrations/supabase/callback';
const project='abcdefghijklmnopqrst', state='c'.repeat(43), code='private-oauth-code', issuer='https://api.supabase.com';
const authorizationURL=issuer+'/v1/oauth/authorize?state='+state;
const scope={organization_id:'org-a',agent_id:'agent-a',profile_id:'research'};
const context={key:'org-a/agent-a/research/integrations',screen:'integrations',title:'Integrações',profile_id:scope.profile_id,data:{scope:{organization_id:scope.organization_id,parent_id:scope.agent_id,profile_id:scope.profile_id}}};
const status=(updates={})=>({...scope,available:true,read_only:true,state:'disconnected',...updates});
const pending=(updates={})=>status({state:'authorization_pending',project_ref:project,authorization_url:authorizationURL,expires_at:Date.now()/1000+300,...updates});
const connected=()=>status({state:'connected',project_ref:project});
const farmProject='z'.repeat(20), farmState='f'.repeat(43);
const projects=[{project_ref:project,name:'doers-agents'},{project_ref:farmProject,name:'fazenda-tijao'}];
const flush=()=>new Promise(resolve=>setImmediate(resolve));

function fixture(t,{initial=status(),authorize=pending(),projectStatuses=[]}={}) {
  const dom=new JSDOM('<main><button type="button">Conversar com o Steve</button></main><section id="chat"></section>',{url:origin});
  const {document}=dom.window, $=selector=>document.querySelector(selector), calls=[], chatCalls=[], broadcasts=[], listeners=new Set();
  class Channel {
    constructor(name){this.name=name;listeners.add(this);}
    addEventListener(type,fn){if(type==='message')this.receive=fn;}
    postMessage(data){
      broadcasts.push({name:this.name,data:structuredClone(data)});
      for(const recipient of listeners){if(recipient!==this&&recipient.name===this.name)recipient.receive?.({data});}
    }
    close(){listeners.delete(this);}
  }
  dom.window.BroadcastChannel=Channel;
  let current=true, currentStatus=initial;
  const statuses=new Map(projectStatuses.map(result=>[result.project_ref,result]));
  const show=()=>ui.open(context,{returnFocus:()=>$('main button')});
  const view=mountSupabaseMcp(document,{
    scope,isCurrent:()=>current,onSessionExpired:()=>assert.fail('Unexpected logout'),
    request:async (suffix,{method,body,signal,projectRef})=>{
      const url=agentResourceURL('integrations/supabase-mcp'+suffix,'agent-a~research','org-a');
      calls.push({suffix,method,body,signal,projectRef,url:url+(projectRef?'&'+new URLSearchParams({project_ref:projectRef}):'')});
      if (initial.projects && (projectRef || body?.project_ref)){
        const ref=projectRef||body.project_ref;
        const scopedStatus=statuses.get(ref)||status({project_ref:ref});
        if(suffix==='/tables')return {...scopedStatus,tables:[{schema:'public',name:ref===farmProject?'safras':'agents'},{schema:'auth',name:'private_users'}]};
        if(suffix==='/authorize'){
          const result=pending({project_ref:ref,authorization_url:issuer+'/v1/oauth/authorize?state='+(ref===farmProject?farmState:state)});
          statuses.set(ref,result);
          return result;
        }
        if(suffix==='/complete'||suffix==='/disconnect'){
          const result=status({project_ref:ref,state:suffix==='/complete'?'connected':'disconnected'});
          statuses.set(ref,result);
          return result;
        }
        return scopedStatus;
      }
      if(suffix==='/authorize'){
        if(authorize instanceof Error)throw authorize;
        currentStatus=authorize;
        return authorize;
      }
      if(suffix==='/complete'){currentStatus=connected();return currentStatus;}
      if(suffix==='/tables')return {...currentStatus,tables:[{schema:'public',name:'<img src=x onerror=report()>'}]};
      if(suffix==='/disconnect'){currentStatus=status();return currentStatus;}
      return currentStatus;
    },
  });
  $('main button').addEventListener('click',show);
  const ui=mountPanelAssistant($('#chat'),{
    supabaseMcp:selected=>selected.profile_id===scope.profile_id ? view : null,
    request:async (action,payload)=>{
      chatCalls.push({action,payload});
      const id='83c0e33a-33e2-47f9-9160-1b7800dace11';
      return {conversation_id:id,conversation:{id,kind:'chat',purpose:'panel_assistant',profile_ids:['default'],status:'completed',messages:[],runs:[]}};
    },
  });
  t.after(()=>{ui.destroy();view.destroy();dom.window.close();});
  function submit(form){form.dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));}
  function input(field,value){field.value=value;field.dispatchEvent(new dom.window.Event('input',{bubbles:true}));}
  function publish(data){const sender=new Channel('doers-supabase-mcp');sender.postMessage(data);sender.close();}
  function returning(params){
    const land=new JSDOM('<p data-callback-status></p>',{url:returnURL+'?'+params+'#return',runScripts:'outside-only'});
    t.after(()=>land.window.close());
    land.window.BroadcastChannel=Channel;
    callback.runInContext(land.getInternalVMContext());
    return land.window;
  }
  function ask(text='Quero conectar meu projeto no Supabase'){
    input($('.pa-compose textarea'),text);
    submit($('.pa-compose'));
  }
  function selectProject(ref){const field=$('.pa-supabase select');field.value=ref;field.dispatchEvent(new dom.window.Event('change',{bubbles:true}));}
  return {$,document,ui,view,calls,chatCalls,broadcasts,publish,returning,ask,submit,input,selectProject,setCurrent:value=>{current=value;},setStatus:value=>{currentStatus=value;}};
}

test('project ref accepts the official HTTPS dashboard project and rejects lookalikes',()=>{
  assert.equal(supabaseProjectRef(' '+project+' '),project);
  assert.equal(supabaseProjectRef('https://supabase.com/dashboard/project/'+project+'/editor?schema=public#overview'),project);
  for(const bad of ['','project','A'+project.slice(1),project+'x','http://supabase.com/dashboard/project/'+project,'https://supabase.com.evil.test/dashboard/project/'+project,'https://supabase.com:444/dashboard/project/'+project,'https://user@supabase.com/dashboard/project/'+project,'https://supabase.com/dashboard/org/'+project,'https://'+project+'.supabase.co']){
    assert.equal(supabaseProjectRef(bad),null,bad);
  }
});

test('the general Steve guide opens Supabase only on request and preserves an unrelated draft on OAuth return',async t=>{
  const f=fixture(t);
  await flush();
  assert.equal(f.calls[0].url,'/api/agents/agent-a/integrations/supabase-mcp?organization_id=org-a&profile_id=research');
  assert.deepEqual([...f.$('main').querySelectorAll('button')].map(button=>button.textContent),['Conversar com o Steve']);
  f.$('main button').click();
  assert(f.$('.pa-supabase').hidden,'an ordinary chat opens without a Supabase panel');
  const composer=f.$('.pa-compose textarea'), chatForm=f.$('.pa-compose'), chatSubmit=f.$('.pa-compose button');
  f.ask('Steve, quero integrar meu projeto no Supabase');
  const card=f.$('.pa-supabase'), projectInput=card.querySelector('input'), projectForm=card.querySelector('form'), link=card.querySelector('a');
  assert.equal(card.hidden,false);
  assert(card.open);
  assert.match(card.textContent,/Somente leitura/);
  assert.equal(f.document.activeElement,projectInput);
  assert.equal(f.chatCalls.length,0);
  assert.equal(composer.value,'');
  assert.equal(chatSubmit.disabled,true);
  assert.equal(f.calls.length,1);

  f.input(projectInput,'https://supabase.com.evil.test/dashboard/project/'+project);
  f.submit(projectForm);
  assert.equal(projectInput.getAttribute('aria-invalid'),'true');
  assert.equal(f.calls.length,1);
  f.input(projectInput,'https://supabase.com/dashboard/project/'+project+'/settings');
  f.submit(projectForm);
  await flush();
  assert.deepEqual(f.calls[1].body,{project_ref:project});
  assert.equal(f.calls[1].method,'POST');
  assert.equal(f.calls[1].url,'/api/agents/agent-a/integrations/supabase-mcp/authorize?organization_id=org-a&profile_id=research');
  assert.equal(link.parentElement.closest('.pa-drawer'),f.$('.pa-drawer'));
  assert.equal(link.hidden,false);
  assert.equal(link.href,authorizationURL);
  assert.equal(link.rel,'noopener noreferrer');
  assert.equal(link.target,'_blank');
  assert.equal(f.document.activeElement,link);
  f.ask('Quero autorizar meu projeto no Supabase');
  assert.equal(f.document.activeElement,link,'the command also focuses the existing authorization CTA');
  assert.equal(f.chatCalls.length,0);

  f.input(composer,'Minha pergunta sobre a organização');
  composer.focus();
  f.publish({state:'wrong',code});
  assert.equal(f.calls.length,2);
  const win=f.returning(new URLSearchParams({state,code,iss:issuer}));
  assert.equal(win.location.href,returnURL);
  assert.deepEqual(f.broadcasts.at(-1),{name:'doers-supabase-mcp',data:{state,code,iss:issuer}});
  assert.equal(win.document.querySelector('button'),null);
  await flush();
  assert.equal(f.calls[2].suffix,'/complete');
  assert.deepEqual(f.calls[2].body,{state,code,iss:issuer});
  assert.equal(link.hidden,true);
  assert.equal(link.hasAttribute('href'),false);
  assert.match(card.textContent,/Projeto conectado em modo somente leitura/);
  assert.equal(f.document.activeElement,composer);
  assert.equal(composer.value,'Minha pergunta sobre a organização');
  f.publish({state,code});
  assert.equal(f.calls.length,3,'a callback is consumed once');

  card.querySelector('[data-supabase-tables]').click();
  await flush();
  assert.equal(f.calls[3].method,'GET');
  assert.equal(f.calls[3].suffix,'/tables');
  assert.equal(card.querySelector('li').textContent,'public.<img src=x onerror=report()>');
  assert.equal(card.querySelector('img'),null);
  f.input(composer,'Como funciona o Supabase?');
  f.submit(chatForm);
  await flush();
  assert.equal(f.chatCalls.length,1);
  assert.match(f.chatCalls[0].payload.message,/Como funciona o Supabase/);
  for(const value of [project,state,code,authorizationURL,'onerror=report'])assert(!f.chatCalls[0].payload.message.includes(value),value);

  card.querySelector('[data-supabase-disconnect]').click();
  await flush();
  assert.equal(f.calls[4].suffix,'/disconnect');
  assert.deepEqual(f.calls[4].body,{});
  assert.match(card.textContent,/Supabase desconectado/);
  assert.equal(card.querySelector('li'),null);
  f.ui.close();
  assert.equal(f.document.activeElement,f.$('main button'));
});

test('availability, identity and navigation gate the local control and reject stale callbacks',async t=>{
  const f=fixture(t,{initial:status({available:false})});
  await flush();
  f.$('main button').click();
  assert(f.$('.pa-supabase').hidden);
  f.setStatus(pending({profile_id:'other'}));
  await f.view.refresh();
  assert(f.$('.pa-supabase').hidden);
  assert(!f.$('.pa-supabase a').hasAttribute('href'));
  f.setStatus(pending());
  await f.view.refresh();
  assert(f.$('.pa-supabase').hidden);
  f.ask('Gerenciar Supabase');
  assert(!f.$('.pa-supabase').hidden);
  f.ui.setContext({...context,profile_id:'other'});
  assert.equal(f.$('.pa-supabase'),null);
  f.setCurrent(false);
  const calls=f.calls.length;
  f.publish({state,code});
  await flush();
  assert.equal(f.calls.length,calls);
  assert.equal(f.chatCalls.length,0);
});

test('unofficial links are never clickable and invalid callback queries are scrubbed before rejecting',async t=>{
  const f=fixture(t,{authorize:pending({authorization_url:'https://api.supabase.com.evil.test/v1/oauth/authorize?state='+state})});
  await flush();
  f.$('main button').click();
  f.ask();
  f.input(f.$('.pa-supabase input'),project);
  f.submit(f.$('.pa-supabase form'));
  await flush();
  assert(!f.$('.pa-supabase a').hasAttribute('href'));
  assert.match(f.$('.pa-supabase-feedback').textContent,/indisponível/);
  for(const params of [new URLSearchParams({state,code,iss:'https://example.test'}),`state=${state}&code=${code}&code=duplicate`]){
    const win=f.returning(params);
    assert.equal(win.location.href,returnURL);
    assert.match(win.document.body.textContent,/Não foi possível encaminhar/);
  }
  assert.equal(f.broadcasts.length,0);
  assert.equal(f.calls.length,2);
});

test('declining OAuth permits generating a new link without posting a code',async t=>{
  const f=fixture(t,{initial:pending()});
  await flush();
  f.$('main button').click();
  f.ask();
  assert.equal(f.document.activeElement,f.$('.pa-supabase a'));
  f.returning(new URLSearchParams({state,error:'access_denied',error_description:'private upstream text'}));
  assert.deepEqual(f.broadcasts[0],{name:'doers-supabase-mcp',data:{state,error:'access_denied'}});
  assert.match(f.$('.pa-supabase-feedback').textContent,/Autorização cancelada/);
  assert.equal(f.document.activeElement,f.$('.pa-supabase input'));
  assert.equal(f.calls.length,1);
  assert.equal(f.chatCalls.length,0);
});

test('a callback received while status is loading still completes the same attempt',async t=>{
  const f=fixture(t,{initial:pending()});
  await flush();
  f.$('main button').click();
  assert(f.$('.pa-supabase').hidden);
  const refresh=f.view.refresh();
  const win=f.returning(new URLSearchParams({state,code}));
  assert.equal(win.location.href,returnURL);
  await refresh;
  await flush();
  assert.deepEqual(f.calls.map(call=>call.suffix),['','','/complete']);
  assert.equal(f.$('[data-supabase-state]').textContent,'Conectado');
  assert.equal(f.$('.pa-supabase').hidden,false,'a matching return reveals the completed operation');
});

test('a project connected in another tab requires disconnect before requesting another link',async t=>{
  const f=fixture(t,{authorize:Object.assign(new Error('Upstream error'),{code:'supabase_mcp_already_connected',status:409})});
  await flush();
  f.$('main button').click();
  f.ask();
  f.setStatus(connected());
  f.input(f.$('.pa-supabase input'),'z'.repeat(20));
  f.submit(f.$('.pa-supabase form'));
  await flush();
  assert.deepEqual(f.calls.map(call=>call.suffix),['','/authorize','']);
  assert.equal(f.$('[data-supabase-state]').textContent,'Conectado');
  assert.equal(f.$('.pa-supabase a').hasAttribute('href'),false);
  assert.equal(f.$('.pa-supabase form').hidden,true);
  assert.equal(f.$('[data-supabase-disconnect]').hidden,false);
});

test('Steve lists both configured projects in the sidebar and switches their results independently',async t=>{
  const f=fixture(t,{initial:status({projects}),projectStatuses:[connected(),status({project_ref:farmProject,state:'connected'})]});
  f.ui.open({...context,screen:'work'});
  assert(f.$('.pa-supabase').hidden);
  f.ask('Steve, liste as tabelas dos dois projetos da AMR');
  await flush();
  assert.deepEqual(f.calls.filter(call=>call.suffix==='/tables').map(call=>call.projectRef),[project,farmProject]);
  assert.equal(f.chatCalls.length,0);
  assert.equal(f.$('.pa-supabase').hidden,false);
  assert.deepEqual([...f.$('.pa-supabase select').options].map(option=>option.textContent),['Selecione um projeto','doers-agents','fazenda-tijao']);
  assert.equal(f.$('.pa-supabase li').textContent,'public.agents');
  f.selectProject(farmProject);
  assert.equal(f.$('.pa-supabase li').textContent,'public.safras');
  assert.equal(f.$('.pa-supabase [name="project_ref"]').closest('label').hidden,true);
  f.ask('Quais tabelas temos em fazenda-tijao?');
  await flush();
  assert.equal(f.$('.pa-supabase li').textContent,'public.safras');
  assert.equal(f.$('.pa-supabase ul').childElementCount,1);
  assert.equal(f.calls.at(-1).url,'/api/agents/agent-a/integrations/supabase-mcp/tables?organization_id=org-a&profile_id=research&project_ref='+farmProject);
  assert.equal(f.chatCalls.length,0);
  f.ask('Como funciona o Supabase?');
  await flush();
  assert.equal(f.chatCalls.length,1);
  assert(!f.chatCalls[0].payload.message.includes('public.safras'));
  f.$('[data-pa="new"]').click();
  assert(f.$('.pa-supabase').hidden);
});

test('configured project consent can return while the other project is selected',async t=>{
  const f=fixture(t,{initial:status({projects})});
  await flush();
  f.ui.open({...context,screen:'overview'});
  f.ask('Liste as tabelas de fazenda-tijao');
  const picker=f.$('.pa-supabase select'), form=f.$('.pa-supabase form'), link=f.$('.pa-supabase a');
  assert.equal(picker.value,farmProject);
  assert.match(f.$('.pa-supabase-feedback').textContent,/Autorize este projeto/);
  assert.equal(f.calls.filter(call=>call.suffix).length,0);
  f.submit(form);
  await flush();
  assert.deepEqual(f.calls.at(-1).body,{project_ref:farmProject});
  assert.equal(new URL(link.href).searchParams.get('state'),farmState);
  f.ask('Conecte doers-agents');
  assert.equal(picker.value,project);
  assert.equal(link.hidden,true);
  f.submit(form);
  await flush();
  assert.deepEqual(f.calls.at(-1).body,{project_ref:project});
  assert.equal(link.href,authorizationURL);

  f.publish({state:farmState,code});
  await flush();
  const complete=f.calls.find(call=>call.suffix==='/complete');
  assert.deepEqual(complete.body,{project_ref:farmProject,state:farmState,code});
  assert.deepEqual(f.calls.filter(call=>call.suffix==='/tables').map(call=>call.projectRef),[farmProject]);
  assert.equal(picker.value,project);
  assert.equal(link.href,authorizationURL);
  assert.equal(f.$('[data-supabase-state]').textContent,'Aguardando autorização');
  assert.equal(f.$('.pa-supabase li'),null);

  f.selectProject(farmProject);
  assert.equal(f.$('[data-supabase-state]').textContent,'Conectado');
  assert.equal(f.$('.pa-supabase li').textContent,'public.safras');
  f.$('[data-supabase-disconnect]').click();
  await flush();
  assert.deepEqual(f.calls.at(-1).body,{project_ref:farmProject});
  assert.equal(f.$('[data-supabase-state]').textContent,'Desconectado');
  f.selectProject(project);
  assert.equal(f.$('[data-supabase-state]').textContent,'Aguardando autorização');
  assert.equal(link.href,authorizationURL);
  assert.equal(f.chatCalls.length,0);
});
