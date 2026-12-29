// Opens the whole panel with fictional companies and delays real requests, so a late
// answer from one (organization, binding, profile) must never reach another one's screen.
import test,{after} from 'node:test';
import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {JSDOM} from 'jsdom';

const ORG_A='a1000000-0000-0000-0000-000000000001',ORG_B='b1000000-0000-0000-0000-000000000001';
const BIND_A='a2000000-0000-0000-0000-000000000001',BIND_B='b2000000-0000-0000-0000-000000000001';
const USER={id:'a0000000-0000-0000-0000-000000000001',email:'fixture@example.test',aud:'authenticated',role:'authenticated',user_metadata:{full_name:'Bia Souza'}};
const b64=value=>Buffer.from(JSON.stringify(value)).toString('base64url');
const expires=Math.floor(Date.now()/1000)+3600;
const token=[b64({alg:'HS256',typ:'JWT'}),b64({sub:USER.id,exp:expires,role:'authenticated'}),'fixture'].join('.');

const html=(await readFile(new URL('../dist/index.html',import.meta.url),'utf8')).replace(/<script\b[^>]*>[\s\S]*?<\/script>/g,'');
const dom=new JSDOM(html,{url:'https://doers.test/#routines',pretendToBeVisual:true});
const {window}=dom,{document}=window;
window.matchMedia=query=>({matches:false,media:query,addEventListener(){},removeEventListener(){},addListener(){},removeListener(){}});
window.Element.prototype.scrollIntoView=()=>{};
window.HTMLDialogElement.prototype.showModal=function(){this.open=true;};
window.HTMLDialogElement.prototype.close=function(){if(!this.open)return;this.open=false;this.dispatchEvent(new window.Event('close'));};
window.sessionStorage.setItem('doers-platform-auth',JSON.stringify({access_token:token,refresh_token:'fixture',token_type:'bearer',expires_in:3600,expires_at:expires,user:USER}));
for(const name of ['document','location','history','sessionStorage','localStorage','HTMLElement','Element','Node','MutationObserver','CustomEvent','Event','KeyboardEvent','FormData','DOMParser','AbortController','AbortSignal','getComputedStyle','requestAnimationFrame','cancelAnimationFrame'])
 Object.defineProperty(globalThis,name,{value:typeof window[name]==='function'&&/^[a-z]/.test(name)?window[name].bind(window):window[name],configurable:true,writable:true});
Object.defineProperty(globalThis,'window',{value:window,configurable:true});
globalThis.ResizeObserver=window.ResizeObserver=class{observe(){}unobserve(){}disconnect(){}};
// Node's channel between tabs refuses the simulated browser's events; the panel works without it.
globalThis.BroadcastChannel=undefined;
globalThis.matchMedia=window.matchMedia;globalThis.innerWidth=window.innerWidth;globalThis.innerHeight=window.innerHeight;
globalThis.addEventListener=window.addEventListener.bind(window);globalThis.removeEventListener=window.removeEventListener.bind(window);

const now=new Date().toISOString();
let toggled=null;
let held=[],holding=null,version=1,alter=null,requests=[];
const owner=(org,profile)=>`DE-${org===ORG_A?'A':'B'}-${profile}`;
let renamed='Bia Souza';
function answer(url,method){
 const path=url.pathname,org=url.searchParams.get('organization_id'),profile=url.searchParams.get('profile_id')||'default';
 if(path==='/auth/v1/user')return {...USER,user_metadata:{full_name:renamed}};
 if(path==='/api/invites/preview')return {organization_name:'Empresa B',email:USER.email,role:'operator',expires_at:now};
 if(path==='/api/invites/accept')return {organization_id:ORG_B};
 if(path==='/api/config')return {mode:'supabase',configured:true,auth:{url:'https://auth.doers.test',publishable_key:'sb_publishable_fixture'}};
 // The server confirms who the person is and nothing else; the name comes from the signed-in account.
 if(path==='/api/session')return {user:{id:USER.id,email:USER.email}};
 if(path==='/api/organizations')return {organizations:[{id:ORG_A,name:'Empresa A',slug:'fixture-a',role:'owner'},{id:ORG_B,name:'Empresa B',slug:'fixture-b',role:'owner'}]};
 if(path==='/api/agents')return {agents:[{id:org===ORG_A?BIND_A:BIND_B,organization_id:org,name:'Steve',role:'Operador',status:'active'}]};
 const found=/^\/api\/agents\/([^/]+)\/(.+)$/.exec(path);if(!found)return null;
 const [,agent,resource]=found,mark=owner(org,profile)+' v'+version;
 if(agent!==(org===ORG_A?BIND_A:BIND_B))return null;
 const scope={organization_id:org,agent_id:agent,profile_id:profile,role:'owner',observed_at:now};
 if(resource==='profiles')return {organization_id:org,agent_id:agent,profiles:[{id:'default',name:'Steve '+owner(org,'default'),role:'Operador',revision:'1'},...(org===ORG_A?[{id:'ana',name:'Ana '+owner(org,'ana'),role:'Operações',revision:'1'}]:[])],capabilities:{edit:true,create:true}};
 if(resource==='routines'||/^routines\//.test(resource))return {...scope,timezone:'America/Sao_Paulo',capabilities:{create:true,toggle:true},routines:[{id:'r1',name:'Rotina '+mark,enabled:toggled??true,revision:'1',state:'enabled',schedule:{display:'9h',expression:'0 9 * * *'},capabilities:{toggle:true,edit:true}}]};
 if(resource==='processes')return {...scope,processes:[{id:'p1',name:'Processo '+mark,description:'',category:'Operações',enabled:true,revision:'1',capabilities:{}}],capabilities:{}};
 if(resource==='memory')return {...scope,entries:[{id:'m1',title:'Memória',text:'Memória '+mark,section:'memory',revision:'m1'}],capabilities:{}};
 if(resource==='runtime')return {...scope,scheduler:{status:'observed',last_seen_at:now},connections:[],capabilities:{}};
 if(resource==='provider')return {...scope,enabled:true,connection:{status:'configured',provider:'openai',model:'modelo-'+owner(org,profile),method:'api_key'},capabilities:{models:true}};
 if(resource==='provider/models')return {...scope,enabled:true,connection:{model:'modelo-'+owner(org,profile)},models:[{id:'modelo-'+owner(org,profile),name:'modelo-'+owner(org,profile)}]};
 if(resource==='office')return {organization_id:org,agent_id:agent,observed_at:now,runtime:{status:'running'},profiles:[{id:'default',name:'Mesa '+owner(org,'default'),role:'Operador',status:'idle',active_work:[],capabilities:{}}],summary:{},capabilities:{}};
 const thread=org===ORG_A?'c1':'b1';if(/^office\/conversations\/[cb]1$/.test(resource)&&!resource.endsWith(thread))return null;
 if(resource==='office/conversations')return {organization_id:org,agent_id:agent,enabled:true,capabilities:{chat:true},conversations:[{id:thread,kind:'chat',title:'Conversa '+owner(org,'default'),profile_ids:['default'],status:'completed',messages:[{id:'m',role:'assistant',text:'Resposta '+owner(org,'default'),created_at:now}],runs:[],updated_at:now}]};
 if(resource.startsWith('office/conversations/'))return {organization_id:org,agent_id:agent,enabled:true,capabilities:{chat:true},conversation:{id:thread,kind:'chat',title:'Conversa '+owner(org,'default'),profile_ids:['default'],status:'completed',messages:[{id:'m',role:'assistant',text:'Resposta '+owner(org,'default'),created_at:now}],runs:[]}};
 const page={id:org===ORG_A?'11111111-1111-4111-8111-1111111111aa':'11111111-1111-4111-8111-1111111111bb',title:'Página '+owner(org,'default'),parent_id:null,revision:1,document:null,appearance:{},can_edit:true};
 if(resource==='work/workspace-pages')return {pages:[page],home_id:page.id,favorites:[]};
 if(resource==='work/workspace-pages/'+page.id)return {item:page};
 if(resource==='work/workspace-databases')return {databases:[],views:[]};
 if(resource==='work')return {organization_id:org,agent_id:agent,work_items:[{id:'t1',title:'Tarefa '+owner(org,'default'),status:'todo',revision:1,priority:'normal',property_values:{},execution:{state:'unscheduled'}}],projects:[],property_definitions:[],views:[],capabilities:{create:true,edit:true},total:1};
 return null;
}
const respond=(status,body)=>new Response(JSON.stringify(body),{status,headers:{'Content-Type':'application/json'}});
globalThis.fetch=window.fetch=async(input,{method='GET',signal}={})=>{
 const url=new URL(String(input?.url||input),'https://doers.test');requests.push({url,method});
 let status=200,body=structuredClone(answer(url,method));
 if(!body){status=404;body={detail:{code:'not_found',message:'Indisponível na fixture.'}};}
 if(alter){const changed=alter(url,body,method);if(changed?.status){status=changed.status;body={detail:{message:'Sessão expirada na fixture.'}};}}
 // A held answer was already produced for its target and ignores cancellation, like a
 // response that was already on its way back when the person moved on.
 if(holding?.(url))await new Promise(release=>held.push({url,release}));
 return respond(status,body);
};
const settle=async()=>{for(let i=0;i<8;i++)await new Promise(resolve=>setTimeout(resolve,4));};
const waitFor=async(check,label)=>{for(let i=0;i<200;i++){if(check())return;await new Promise(resolve=>setTimeout(resolve,10));}assert.fail('Tempo esgotado: '+label+'\n'+screen().slice(0,600));};
const screen=()=>document.querySelector('#page-content').textContent.replace(/\s+/g,' ')+' '+[...document.querySelectorAll('#page-content option')].map(x=>x.value).join(' ');
const pick=async(kind,name)=>{
 document.querySelector(`#${kind}-picker button`).click();
 const option=[...document.querySelectorAll(`#${kind}-picker [role=option]`)].find(row=>row.textContent.includes(name));
 assert.ok(option,'opção '+name);option.click();await settle();
};
const go=async hash=>{window.location.hash=hash;window.dispatchEvent(new window.HashChangeEvent('hashchange'));await settle();};
const release=async()=>{holding=null;for(const row of held.splice(0).reverse())row.release();await settle();};
const from=(org,profile)=>url=>url.searchParams.get('organization_id')===org&&url.pathname.startsWith('/api/agents/')&&(url.searchParams.get('profile_id')||'default')===profile;

await import('../dist/live.js');
await waitFor(()=>screen().includes('DE-A-default'),'primeira tela');
after(()=>{window.close();setTimeout(()=>process.exit(process.exitCode||0),50);});

for(const [area,seen] of [['routines','Rotina'],['processes','Processo'],['memory','Memória'],['overview',null],['intelligence','modelo-']]){
 test(`${area}: a late answer from another profile never reaches the screen`,async()=>{
  await go('#'+area);
  for(const [slow,fast,name] of [['default','ana','Ana'],['ana','default','Steve']]){
   // Leave and come back so the slow profile has to be read again, this time held.
   await waitFor(()=>!screen().includes('Consultando'),'carga');
   if(!document.querySelector('#agent-picker button').title.includes(owner(ORG_A,fast)))await pick('agent',name);
   holding=from(ORG_A,slow);await pick('agent',slow==='ana'?'Ana':'Steve');
   assert.ok(held.length,'a consulta lenta precisa estar em voo');
   assert.equal(screen().includes(owner(ORG_A,fast)),false,'o conteúdo anterior some ao trocar');
   await pick('agent',name);
   if(seen)await waitFor(()=>screen().includes(owner(ORG_A,fast)),area+' '+fast);
   const before=screen();await release();
   assert.equal(screen().includes(owner(ORG_A,slow)),false);
   assert.equal(screen(),before,'a resposta atrasada não muda a tela');
   await go(window.location.hash);assert.equal(screen(),before,'nem quando a tela é desenhada de novo');
  }
 });
}
for(const area of ['today','routines','memory','office','conversations','work','team','intelligence']){
 test(`${area}: a late answer from another company never reaches the screen`,async()=>{
  if(document.querySelector('#workspace-picker button').title.includes('Empresa B'))await pick('workspace','Empresa A');
  await go('#overview');holding=url=>url.searchParams.get('organization_id')===ORG_A;
  await go('#'+area);
  if(!held.length){document.querySelector('#refresh').click();await settle();}
  assert.ok(held.length,'a consulta lenta precisa estar em voo');
  await pick('workspace','Empresa B');
  await waitFor(()=>screen().includes('DE-B-default'),area+' da Empresa B');
  await release();
  assert.doesNotMatch(screen(),/DE-A-/);assert.match(screen(),/DE-B-default/);
  assert.doesNotMatch(document.querySelector('#agent-picker').textContent,/DE-A-/);
  assert.doesNotMatch(document.querySelector('#sidebar').textContent,/DE-A-/,'the list in the menu belongs to the company on screen');
 });
}
test('an open conversation does not follow the person to another company',async()=>{
 if(document.querySelector('#workspace-picker button').title.includes('Empresa B'))await pick('workspace','Empresa A');
 await go('#conversations/c1');await waitFor(()=>document.querySelector('#oa-title')?.textContent==='Conversa DE-A-default','conversa da Empresa A');
 assert.match(document.querySelector('#conversation-list').textContent,/DE-A-default/);
 await pick('workspace','Empresa B');
 await waitFor(()=>document.querySelector('#conversation-list').textContent.includes('DE-B-default'),'lista da Empresa B');
 assert.doesNotMatch(document.body.textContent,/DE-A-/);assert.doesNotMatch(window.location.hash,/c1/);assert.equal(document.querySelector('.oa-problem'),null);
 await go('#overview');assert.equal(document.querySelector('#conversation-list').textContent,'','the list leaves the menu with the page');
});
test('going back to the same agent keeps the newest answer',async()=>{
 await pick('workspace','Empresa A');await go('#routines');await pick('agent','Ana');
 holding=from(ORG_A,'default');version=1;await pick('agent','Steve');const old=held.splice(0);
 await pick('agent','Ana');holding=null;version=2;await pick('agent','Steve');
 await waitFor(()=>screen().includes('DE-A-default v2'),'versão atual');
 for(const row of old)row.release();await settle();
 assert.match(screen(),/DE-A-default v2/);assert.doesNotMatch(screen(),/DE-A-default v1/);
});
test('a company whose agents are still loading cannot replace the one chosen after it',async()=>{
 await go('#routines');await pick('workspace','Empresa B');
 for(const resource of ['/api/agents',`/api/agents/${BIND_A}/profiles`]){
  holding=url=>url.pathname===resource&&url.searchParams.get('organization_id')===ORG_A;
  await pick('workspace','Empresa A');assert.equal(held.length,1);assert.doesNotMatch(screen(),/DE-/);
  await pick('workspace','Empresa B');await waitFor(()=>screen().includes('DE-B-default'),'Empresa B');await release();await go('#routines');
  assert.match(screen(),/DE-B-default/);assert.doesNotMatch(document.body.textContent,/DE-A-/);
 }
});
test('the first access greets by name, opens the chosen agent and is seen once',async()=>{
 await go('#today');await pick('workspace','Empresa A');await waitFor(()=>/, Bia$/.test(document.querySelector('#page-content h1')?.textContent||''),'nome no cumprimento');
 assert.equal(document.querySelector('[data-today-name]'),null);assert.equal(document.querySelector('#account-name').textContent,'Bia Souza');
 await go('#welcome');assert.match(screen(),/Que bom ter você aqui, Bia/);assert.match(screen(),/equipe de Empresa A/);
 const entries=window.history.length,ana=[...document.querySelectorAll('[data-welcome-agent]')].find(card=>card.textContent.includes('Ana'));
 ana.click();await settle();assert.equal(window.location.hash,'#conversations/new');assert.equal(window.history.length,entries);
 await waitFor(()=>document.querySelector('#agent-picker').textContent.includes('Ana'),'agente escolhido');
 // The company changed while the welcome was open: it speaks of the new one.
 await go('#welcome');await pick('workspace','Empresa B');await waitFor(()=>/equipe de Empresa B/.test(screen()),'outra empresa');assert.doesNotMatch(screen(),/Ana DE-A/);
 await pick('workspace','Empresa A');await go('#today');
});

test('accepting an invitation opens the welcome of that company, and a name written in the menu shows there',async()=>{
 await go('#today');await pick('workspace','Empresa A');
 await go('#convite?codigo='+'ab'.repeat(32));await waitFor(()=>/Empresa B convidou você/.test(screen()),'convite');
 document.querySelector('[data-form="accept"]').dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true}));
 await waitFor(()=>/equipe de Empresa B/.test(screen()),'boas-vindas');assert.equal(window.location.hash,'#welcome');
 const rename=async name=>{renamed=name;document.querySelector('#account-rename').click();const field=document.querySelector('dialog input');field.value=name;field.form.dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true}));await settle();};
 await rename('Ana Lima');assert.equal(document.querySelector('dialog'),null);assert.match(screen(),/aqui, Ana/);assert.equal(document.querySelector('#account-name').textContent,'Ana Lima');
 // Closed before the answer: the page still learns the name.
 await go('#today');renamed='Bia Souza';document.querySelector('#account-rename').click();const field=document.querySelector('dialog input');field.value=renamed;
 field.form.dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true}));document.querySelector('dialog .modal-close').click();await settle();assert.match(document.querySelector('#page-content h1').textContent,/, Bia$/);
 await pick('workspace','Empresa A');
});

test('a session that ended while the name was open closes the window, and signing in works again',async()=>{
 await go('#welcome');document.querySelector('#account-rename').click();
 const fetching=globalThis.fetch;
 globalThis.fetch=window.fetch=async(input,options)=>{
  const {pathname}=new URL(String(input?.url||input),'https://doers.test');
  if(pathname==='/auth/v1/user')return respond(403,{code:'session_not_found',message:'x'});
  if(pathname==='/auth/v1/token')return respond(200,{access_token:token,refresh_token:'fixture',token_type:'bearer',expires_in:3600,expires_at:expires,user:USER});
  return fetching(input,options);
 };
 try{
  const field=document.querySelector('dialog input');field.value='Outra';field.form.dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true}));
  await waitFor(()=>document.querySelector('#page-content input[type="password"]'),'entrada');assert.equal(document.querySelector('dialog'),null,'no name is left over the sign-in page');
  await settle();const form=document.querySelector('#page-content form');form.querySelector('input[type="email"]').value=USER.email;form.querySelector('input[type="password"]').value='ficticia';
  form.dispatchEvent(new window.Event('submit',{bubbles:true,cancelable:true}));await waitFor(()=>/aqui, Bia/.test(screen()),'volta');
 }finally{globalThis.fetch=window.fetch=fetching;}
 await go('#today');
});

test('a late expired-session answer from the previous company does not sign the person out',async()=>{
 await pick('workspace','Empresa A');await go('#routines');await pick('agent','Ana');
 alter=url=>url.searchParams.get('organization_id')===ORG_A&&url.pathname.endsWith('/routines')?{status:401}:null;
 holding=from(ORG_A,'default');await pick('agent','Steve');alter=null;
 await pick('workspace','Empresa B');await release();
 assert.match(screen(),/DE-B-default/);assert.equal(document.body.classList.contains('auth-screen'),false);
});
for(const [label,change] of [['another profile',{profile_id:'ana'}],['no profile',{profile_id:undefined}],['another binding',{agent_id:BIND_B}],['another company',{organization_id:ORG_B}]]){
 for(const resource of ['routines','memory']){
  test(`the default agent refuses ${resource} identified as ${label}`,async()=>{
   if(document.querySelector('#workspace-picker button').title.includes('Empresa B'))await pick('workspace','Empresa A');
   await go('#'+resource);await pick('agent','Ana');
   alter=(url,body)=>{if(url.pathname.endsWith('/'+resource))Object.assign(body,change);};
   await pick('agent','Steve');alter=null;
   assert.match(screen(),/não confirmou os dados deste agente/);assert.doesNotMatch(screen(),/DE-A-/);
   document.querySelector('#page-content [data-retry]').click();await waitFor(()=>screen().includes('DE-A-default'),'nova consulta');
  });
 }
}
test('a change confirmed with another profile is not shown as confirmed',async()=>{
 await pick('agent','Ana');await go('#routines');await pick('agent','Steve');await waitFor(()=>screen().includes('DE-A-default'),'rotinas');
 alter=(url,body,method)=>{if(url.pathname.endsWith('/routines')&&method==='GET'){body.profile_id='ana';body.routines[0].name='Rotina DE-A-ana';}};
 toggled=false;document.querySelector('[data-toggle-routine]').click();await settle();alter=null;toggled=null;
 assert.doesNotMatch(screen(),/DE-A-ana|Estado confirmado/);assert.match(screen(),/não confirmou os dados deste agente/);
 assert.ok(requests.some(row=>row.method==='PATCH'&&row.url.pathname===`/api/agents/${BIND_A}/routines/r1`&&row.url.searchParams.get('profile_id')==='default'));
});
test('going back after changing company opens the current list, and the menu item adds nothing to the history',async()=>{
 await go('#overview');if(document.querySelector('#workspace-picker button').title.includes('Empresa B'))await pick('workspace','Empresa A');
 await go('#conversations');await waitFor(()=>window.location.hash==='#conversations/c1','conversa aberta sozinha');
 const size=window.history.length,link=document.querySelector('.workspace-nav a[href="#conversations"]');
 link.click();await settle();assert.equal(window.history.length,size);
 const other=new window.MouseEvent('click',{bubbles:true,cancelable:true,metaKey:true});assert.equal(link.dispatchEvent(other),true,'opening in another tab still works');
 window.history.replaceState(null,'','#conversations/c1');window.dispatchEvent(new window.HashChangeEvent('hashchange'));await settle();assert.equal(window.history.state.conversationOrganization,ORG_A,'a typed address is marked too');assert.equal(window.location.hash,'#conversations/c1');
 const old=window.history.state;await pick('workspace','Empresa B');await waitFor(()=>window.location.hash==='#conversations/b1','conversa da Empresa B');
 requests=[];window.history.replaceState(old,'','#conversations/c1');window.dispatchEvent(new window.HashChangeEvent('hashchange'));await settle();
 assert.equal(window.location.hash,'#conversations/b1');assert.equal(document.querySelector('.oa-problem'),null);
 assert.equal(requests.some(row=>row.url.pathname.endsWith('/conversations/c1')),false);
});
test('the panel opens in Hoje, and an item there opens its own page with a way back',async()=>{
 if(document.querySelector('#workspace-picker button').title.includes('Empresa B'))await pick('workspace','Empresa A');
 await go('');await waitFor(()=>document.querySelector('[data-today="conversation/c1"]'),'Hoje');
 for(const place of ['.workspace-nav','#tab-bar'])assert.equal(document.querySelector(place+' [aria-current="page"]').getAttribute('href'),'#today');
 assert.equal(document.querySelector('.agent-heading').hidden,true);
 document.querySelector('[data-today="conversation/c1"]').click();await waitFor(()=>document.querySelector('#oa-title')?.textContent==='Conversa DE-A-default','conversa');
 assert.equal(document.querySelector('.td-page'),null);assert.equal(window.location.hash,'#conversations/c1');
 await go('#today');assert.ok(document.querySelector('[data-today="conversation/c1"]'),'the last answer is there at once');
 document.querySelector('[data-today-new=""]').click();await settle();assert.equal(window.location.hash,'#conversations/new');
});
test('a rule suggestion in Hoje opens the rules of the agent it is about',async()=>{
 await go('#routines');await pick('agent','Steve');
 const real=globalThis.fetch;
 globalThis.fetch=window.fetch=async(input,options)=>{const url=new URL(String(input?.url||input),'https://doers.test');
  if(!url.pathname.endsWith('/rules'))return real(input,options);
  const profile=url.searchParams.get('profile_id')||'default',org=url.searchParams.get('organization_id');
  return respond(200,{organization_id:org,agent_id:url.pathname.split('/')[3],profile_id:profile,role:'owner',rules:[],suggestions:profile==='ana'?[{id:'s1',skill:'cafe',by:'colleague',at:now}]:[]});};
 try{
  await go('#overview');await go('#routines');await pick('agent','Ana');await pick('agent','Steve');await go('#today');
  await waitFor(()=>document.querySelector('[data-today^="rule/"]'),'sugestão');document.querySelector('[data-today^="rule/"]').click();await settle();
  assert.equal(window.location.hash,'#rules');assert.match(document.querySelector('#agent-picker').textContent,/DE-A-ana/);
 }finally{globalThis.fetch=window.fetch=real;}
});
// A second boot of the panel in the same tab, as a browser reload does. Keep these last.
test('a reload opens the same conversation in its own company',async()=>{
 await go('#overview');
 if(!document.querySelector('#workspace-picker button').title.includes('Empresa B'))await pick('workspace','Empresa B');
 await go('#conversations/b1');await waitFor(()=>document.querySelector('#oa-title')?.textContent==='Conversa DE-B-default','conversa da Empresa B');
 requests=[];await import('../dist/live.js?recarga');
 await waitFor(()=>requests.some(row=>row.url.pathname==='/api/organizations')&&document.querySelector('#oa-title')?.textContent==='Conversa DE-B-default','conversa depois de recarregar');
 assert.equal(window.location.hash,'#conversations/b1');assert.equal(document.querySelector('.oa-problem'),null);
 assert.equal(requests.some(row=>row.url.searchParams.get('organization_id')===ORG_A),false,'the other company is not even asked');
});
test('another account in the same tab does not inherit the open conversation',async()=>{
 const place=JSON.parse(window.sessionStorage.getItem('doers-conversation-place'));assert.deepEqual([place.actorId,place.organizationId],[USER.id,ORG_B]);
 window.sessionStorage.setItem('doers-conversation-place',JSON.stringify({...place,actorId:'outra-conta'}));
 window.history.replaceState(null,'','#conversations/conversa-alheia');
 requests=[];await import('../dist/live.js?outra-conta');
 await waitFor(()=>document.querySelector('#oa-title')?.textContent==='Conversa DE-A-default','lista da própria conta');
 assert.equal(requests.some(row=>row.url.pathname.includes('conversa-alheia')),false);assert.equal(document.querySelector('.oa-problem'),null);
 document.querySelector('#sign-out').click();await settle();assert.equal(window.location.hash,'#conversations');
});
