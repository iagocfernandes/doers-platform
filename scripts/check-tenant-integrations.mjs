import assert from 'node:assert/strict';
import {readFile} from 'node:fs/promises';
import {JSDOM} from 'jsdom';
import {mountTenantIntegrations} from '../dist/tenant-integrations.js';
import {agentIdentity,agentIntegrationURL,agentResourceURL,integrationConnectionRoute} from '../dist/agent-context.js';
import {shouldOfferWhatsAppOnboarding,whatsappOnboardingHash,whatsappOnboardingRoute} from '../dist/whatsapp-onboarding.js';

const dom=new JSDOM('<main id="root"></main>',{url:'https://panel.example/',pretendToBeVisual:true});
globalThis.document=dom.window.document;
const root=document.querySelector('#root'),scope={organizationId:'org-a',agentId:'agent-a',profileId:'sales'};
const PNG='data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aWQAAAABJRU5ErkJggg==';
const PNG_RENEWED=PNG.replace(/=$/,'A');
const timers=new Map();let nextTimer=0,handler,calls=[],view;
const realSet=globalThis.setTimeout,realClear=globalThis.clearTimeout,realNow=Date.now;
let now=Date.now();Date.now=()=>now;
globalThis.setTimeout=(fn,ms)=>{const id=++nextTimer;timers.set(id,{fn,ms});return id};
globalThis.clearTimeout=id=>timers.delete(id);
const flush=async()=>{for(let i=0;i<16;i++)await Promise.resolve()};
const row=(state='disconnected',extra={})=>({id:'whatsapp',name:'WhatsApp',kind:'channel',state,configured:true,observed_at:new Date(now).toISOString(),expires_at:null,qr_data_url:null,connect_url:null,can_connect:['disconnected','expired','error'].includes(state),can_disconnect:state!=='disconnected',...extra});
const data=(rows=[row()],extra={})=>({organization_id:scope.organizationId,agent_id:scope.agentId,profile_id:scope.profileId,read_only:false,integrations:rows,...extra});
const qr=()=>data([row('qr_pending',{qr_data_url:PNG,expires_at:new Date(now+60000).toISOString()})]);
const api=async(url,options={})=>{calls.push({url,options});return handler(url,options)};
const mount=opts=>mountTenantIntegrations(root,{api,url:suffix=>'/integrations'+suffix+'?organization_id=org-a&profile_id=sales',...scope,...opts});
const liveSource=await readFile(new URL('../dist/live.js',import.meta.url),'utf8');
const renderStart=liveSource.indexOf('function renderTenantConnections(){');
const renderEnd=liveSource.indexOf('\nfunction renderIntelligence(){',renderStart);
assert.ok(renderStart>=0&&renderEnd>renderStart);
const renderNativeChannels=new Function('fixture',`
 const {content,api,currentRole,agentIdentity,agentIntegrationURL,agentResourceURL,integrationConnectionRoute,mountTenantIntegrations,organizationId,agentId}=fixture;
 const agents=[{id:agentId,parent_id:agentId,profile_id:'default'}],user={id:'fixture-owner'},contextId=0;
 const organizations=[{id:organizationId,role:currentRole()}];
 const location=content.ownerDocument.defaultView.location;
 const page=()=> 'connections',heading=()=>'',disposeIntegrations=()=>{},mountWhatsAppAccess=()=>null;
 const loseSession=()=>{},openAgentConversation=()=>{},talkAbout=()=>{},syncPanelAssistant=()=>{};
 let integrationsView,integrationsKey,initialTool,whatsappAccessView,catalogProfiles={};
 ${liveSource.slice(renderStart,renderEnd)}
 renderTenantConnections();
 return integrationsView;
`);
const mountNative=currentRole=>renderNativeChannels({content:root,api,currentRole,agentIdentity,agentIntegrationURL,
 agentResourceURL,integrationConnectionRoute,mountTenantIntegrations,organizationId:scope.organizationId,agentId:scope.agentId});
const click=selector=>{const element=root.querySelector(selector);assert.ok(element,selector);element.click()};
const timer=async ms=>{const entry=[...timers].find(([,value])=>value.ms===ms);assert.ok(entry,'timer '+ms);timers.delete(entry[0]);entry[1].fn();await flush()};
try{
 handler=async()=>data();view=mount();await flush();assert.match(root.textContent,/Desconectado/);assert.equal(calls.length,1);assert.equal(calls[0].options.method,undefined,'mount only reads');

 view.destroy();
 // Native pairing remains in the normal Channels card but uses its own,
 // cancelable API contract rather than the generic WhatsApp actions.
 const firstAttempt='11111111-1111-4111-8111-111111111111',renewedAttempt='22222222-2222-4222-8222-222222222222';
 const nativeRow=(state='disconnected',extra={})=>row(state,{connection_mode:'native',pairing_attempt_id:null,can_connect:['disconnected','expired','error'].includes(state),can_disconnect:state==='qr_pending',...extra});
 const activeNumber='+12025550123';
 const activeNative=(state='connected',extra={})=>nativeRow(state,{active_session:true,connected_number:activeNumber,...extra});
 let native=activeNative('connected',{can_connect:true}),nativeConnects=0, nativeRole='owner';
 calls=[];
 handler=async(url,options={})=>{
  if(options.method==='POST'&&url.includes('/whatsapp/native-pairing/connect')){
   nativeConnects++;
   native=activeNative('qr_pending',{pairing_attempt_id:nativeConnects===1?firstAttempt:renewedAttempt,qr_data_url:nativeConnects===1?PNG:PNG_RENEWED,expires_at:new Date(now+20000).toISOString(),can_disconnect:true});
   return data([native],{role:nativeRole,profile_id:'default'});
  }
  if(options.method==='POST'&&url.includes('/whatsapp/native-pairing/disconnect')){native=activeNative('connected',{can_connect:true});return data([native],{role:nativeRole,profile_id:'default'})}
  return data([native],{role:nativeRole,profile_id:'default'});
 };
 view=mountNative(()=>nativeRole);await flush();
 assert.equal(root.querySelector('[data-integration="whatsapp"]').dataset.channelState,'connected');
 assert.match(root.textContent,/12025550123/);
 assert.equal(root.querySelector('[data-disconnect="whatsapp"]'),null);
 click('[data-connect="whatsapp"]');await flush();
 const nativeConnect=calls.find(call=>call.options.method==='POST');
 assert.equal(nativeConnect?.url,'/api/agents/agent-a/integrations/whatsapp/native-pairing/connect?organization_id=org-a&profile_id=default');
 assert.match(nativeConnect.options.body.idempotency_key,/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i);
 assert.deepEqual(Object.keys(nativeConnect.options.body).sort(),['idempotency_key']);
 const nativeDialog=()=>document.querySelector('.tenant-channel-qr-dialog');
 assert.ok(nativeDialog(),'the normal channel card opens the native QR');
 assert.equal(nativeDialog().querySelector('img').src,PNG);
 assert.match(nativeDialog().textContent,/mesmo número/);
 assert.match(root.textContent,/Sessão atual em uso/);
 native={...native,qr_data_url:PNG_RENEWED};await view.refresh();
 assert.equal(nativeDialog().querySelector('img').src,PNG_RENEWED,'an open QR view receives the renewed code');
 document.querySelector('[data-close]').click();click('[data-disconnect="whatsapp"]');document.querySelector('[data-confirm-disconnect="whatsapp"]').click();await flush();
 const nativeDisconnect=calls.filter(call=>call.options.method==='POST').at(-1);
 assert.equal(nativeDisconnect.url,'/api/agents/agent-a/integrations/whatsapp/native-pairing/disconnect?organization_id=org-a&profile_id=default');
 assert.deepEqual(nativeDisconnect.options.body,{idempotency_key:nativeDisconnect.options.body.idempotency_key,attempt_id:firstAttempt});
 assert.match(root.textContent,/Conectado/);
 assert.match(root.textContent,/12025550123/);

 // Expiry removes the sensitive image and its dialog. Recovery starts visibly
 // from the same card. A scanned account activates automatically, with no
 // disconnect control while the host is taking over.
 native=activeNative('qr_pending',{pairing_attempt_id:firstAttempt,qr_data_url:PNG,expires_at:new Date(now+1000).toISOString(),can_connect:false,can_disconnect:true});await view.refresh();
 click('[data-channel-qr="whatsapp"]');assert.ok(nativeDialog());now+=1001;await timer(1000);
 assert.equal(nativeDialog(),null,'an expired native attempt closes the QR dialog');
 assert.equal(root.querySelector('.tenant-channel-qr-dialog img'),null);
 assert.equal(root.querySelector('[data-connect="whatsapp"]'),null,'one expired image does not create a parallel attempt');
 native=activeNative('connecting',{reason_code:'native_qr_refreshing',pairing_attempt_id:firstAttempt,can_connect:false,can_disconnect:true});
 await view.refresh();assert.match(root.textContent,/Aguarde o próximo QR code/);
 native=activeNative('expired',{reason_code:'qr_expired',can_connect:true,can_disconnect:false});await view.refresh();
 assert.equal(root.querySelector('[data-connect="whatsapp"]').textContent,'Gerar novo QR code');
 click('[data-connect="whatsapp"]');await flush();assert.equal(nativeConnects,2,'the card resumes with a new pairing attempt');assert.equal(native.pairing_attempt_id,renewedAttempt);
 native=activeNative('connecting',{reason_code:'native_activation_pending',can_connect:false,can_disconnect:false});await view.refresh();
 assert.equal(root.querySelector('[data-integration="whatsapp"]').dataset.channelState,'connecting');
 assert.match(root.textContent,/Ativando WhatsApp/);
 assert.match(root.textContent,/Sessão atual em uso/);
 assert.equal(nativeDialog(),null);
 native=nativeRow('connecting',{reason_code:'native_activation_pending',active_session:false,can_connect:false,can_disconnect:false});await view.refresh();
 assert.match(root.textContent,/Ativando WhatsApp/);
 assert.match(root.textContent,/QR code confirmado/);
 assert.match(root.textContent,/Conexão atual sem confirmação/);
 assert.doesNotMatch(root.textContent,/Pareamento não concluído|Sessão atual em uso|12025550123/);
 assert.equal(root.querySelector('[data-connect="whatsapp"]'),null);
 assert.equal(root.querySelector('[data-disconnect="whatsapp"]'),null);
 assert.equal(root.querySelector('[data-channel-qr="whatsapp"]'),null);
 assert.ok(root.querySelector('[data-recheck="whatsapp"]'));
 native=activeNative('connected',{can_connect:false,can_disconnect:false});await view.refresh();
 assert.equal(root.querySelector('[data-disconnect="whatsapp"]'),null,'a connected native session is not offered a shutdown control');
 view.destroy();

 // Native pairing material supplied to an operator is never rendered or made actionable.
 native=activeNative('qr_pending',{pairing_attempt_id:firstAttempt,qr_data_url:PNG,expires_at:new Date(now+20000).toISOString(),can_connect:true,can_disconnect:true});nativeRole='operator';calls=[];view=mountNative(()=>nativeRole);await flush();
 assert.equal(root.querySelector('.tenant-channel-qr-dialog'),null);assert.equal(root.querySelector('[data-channel-qr="whatsapp"]'),null);assert.equal(root.querySelector('[data-connect="whatsapp"]'),null);assert.equal(root.querySelector('[data-disconnect="whatsapp"]'),null);assert.equal(calls.filter(call=>call.options.method==='POST').length,0);view.destroy();

 // The initial workspace gate uses the same current, scoped channel snapshot.
 assert.deepEqual(whatsappOnboardingRoute(whatsappOnboardingHash(scope)),scope);
 assert.equal(whatsappOnboardingRoute('#onboarding/whatsapp/org-a/agent-a/%2f'),null);
 assert.equal(shouldOfferWhatsAppOnboarding(data([row()],{role:'owner'}),scope),true);
 assert.equal(shouldOfferWhatsAppOnboarding(data([row()],{role:'operator'}),scope),false);
 assert.equal(shouldOfferWhatsAppOnboarding(data([row()],{role:'owner',profile_id:'default'}),scope),false);
 assert.equal(shouldOfferWhatsAppOnboarding(data([row('connected')],{role:'owner'}),scope),false);
 assert.equal(shouldOfferWhatsAppOnboarding(data([activeNative('connecting')],{role:'owner'}),scope),false);
 assert.equal(shouldOfferWhatsAppOnboarding(data([nativeRow('disconnected',{can_connect:true})],{role:'owner'}),scope),true);

 // Both onboarding and Canais use the actual integration URL builder. A lost
 // response keeps its key across reload and a previous activation receipt
 // never confirms a new attempt.
 const liveUrl=suffix=>agentIntegrationURL(suffix,scope.agentId+'~'+scope.profileId,scope.organizationId);
 const author={mode:'channels',actorId:'renewing-owner',url:liveUrl};
 const older=activeNative('connected',{can_connect:true,reason_code:'native_activation_confirmed',activation_generation:firstAttempt});
 let nativeCurrent=older,posts=[],confirmed=0,loseReply=true;
 handler=async(url,options)=>{
  if(options.method==='POST'){
   posts.push({url,body:options.body});
   if(loseReply)throw new Error('response was lost');
   nativeCurrent=activeNative('qr_pending',{can_connect:false,pairing_attempt_id:renewedAttempt,activation_generation:renewedAttempt,
    qr_data_url:PNG,expires_at:new Date(now+20000).toISOString()});
   return data([activeNative('connecting',{can_connect:false,pairing_attempt_id:renewedAttempt,activation_generation:renewedAttempt})],{role:'owner'});
  }
  return data([nativeCurrent],{role:'owner'});
 };
 view=mount({...author,onWhatsAppConfirmed:()=>confirmed++});await flush();
 assert.equal(confirmed,0,'visiting Canais never reports a prior receipt as a new activation');
 click('[data-connect="whatsapp"]');await flush();view.destroy();
 view=mount({...author,onWhatsAppConfirmed:()=>confirmed++});await flush();
 assert.equal(root.querySelector('.tenant-channel-state').dataset.state,'connecting');
 assert.equal(confirmed,0,'reload with a pre-existing green receipt stays unconfirmed');
 assert.match(root.textContent,/Sessão atual em uso/);
 loseReply=false;click('[data-connect="whatsapp"]');await flush();
 assert.equal(posts.length,2);
 assert.equal(posts[0].body.idempotency_key,posts[1].body.idempotency_key);
 assert.equal(posts[1].url,'/api/agents/agent-a/integrations/whatsapp/native-pairing/connect?organization_id=org-a&profile_id=sales');
 assert.equal(document.querySelector('[role="dialog"] img'),null);
 await timer(3000);
 assert.ok(document.querySelector('[role="dialog"] img'),'Canais opens the QR as soon as the pending request supplies it');
 view.destroy();

 view=mount({...author,onboarding:true,onWhatsAppConfirmed:()=>confirmed++});await flush();
 assert.equal(root.querySelector('.tenant-onboarding-qr img').src,PNG);
 assert.equal(document.querySelector('[role="dialog"]'),null);
 assert.equal(posts.length,2,'reload obtains the QR by GET');
 assert.doesNotMatch(JSON.stringify(dom.window.sessionStorage),/data:image|12025550123/);
 nativeCurrent=activeNative('expired',{reason_code:'qr_expired',activation_generation:renewedAttempt,can_connect:false,can_disconnect:true});
 await timer(3000);
 assert.equal(root.querySelector('.tenant-onboarding-qr img'),null);
 nativeCurrent=older;await timer(3000);
 assert.equal(root.querySelector('.tenant-channel-state').dataset.state,'connecting','an expired QR image does not discard an in-flight generation');
 assert.equal(confirmed,0);
 nativeCurrent=activeNative('connecting',{reason_code:'native_activation_pending',activation_generation:renewedAttempt,can_connect:false,can_disconnect:false});
 await timer(3000);
 assert.equal(root.querySelector('.tenant-onboarding-qr img'),null);
 assert.equal(root.querySelector('[data-disconnect="whatsapp"]'),null);
 assert.match(root.textContent,/Ativando WhatsApp/);
 assert.equal(confirmed,0);
 nativeCurrent=older;await timer(3000);
 assert.equal(root.querySelector('.tenant-channel-state').dataset.state,'connecting','fallback health from the old device never shows green');
 assert.equal(confirmed,0);
 nativeCurrent=activeNative('connecting',{reason_code:'native_activation_in_progress',activation_generation:renewedAttempt,can_connect:false,can_disconnect:false});
 await timer(3000);assert.equal(confirmed,0);
 nativeCurrent=activeNative('connected',{reason_code:'native_activation_confirmed',activation_generation:renewedAttempt,can_connect:true});
 await timer(3000);assert.equal(confirmed,1);assert.equal(root.querySelector('.tenant-channel-state').dataset.state,'connected');
 await view.refresh();assert.equal(confirmed,1);
 assert.equal(posts.length,2,'scan and activation transition with GET alone');view.destroy();

 // Managed tenants use the ordinary connect endpoint. A stale code is removed
 // locally, retry uses a fresh key, and a reload resumes the latest attempt.
 let managedCurrent=row(),managedPosts=[],managedConfirmed=0;
 const managed={mode:'channels',onboarding:true,actorId:'workspace-owner',url:liveUrl,onWhatsAppConfirmed:()=>managedConfirmed++};
 handler=async(url,options)=>{
  if(options.method==='POST'){
   managedPosts.push({url,body:options.body});
   managedCurrent=row('qr_pending',{qr_data_url:PNG,expires_at:new Date(now+1000).toISOString()});
  }
  return data([managedCurrent],{role:'owner'});
 };
 view=mount(managed);await flush();click('[data-connect="whatsapp"]');await flush();
 assert.equal(root.querySelector('.tenant-onboarding-qr img').src,PNG);
 assert.equal(managedPosts[0].url,'/api/agents/agent-a/integrations/whatsapp/connect?organization_id=org-a&profile_id=sales');
 now+=1001;await timer(1000);assert.equal(root.querySelector('.tenant-onboarding-qr img'),null);
 managedCurrent=row('expired',{can_disconnect:false});await timer(3000);
 click('[data-connect="whatsapp"]');await flush();assert.notEqual(managedPosts[0].body.idempotency_key,managedPosts[1].body.idempotency_key);
 view.destroy();
 view=mount(managed);await flush();assert.equal(root.querySelector('.tenant-onboarding-qr img').src,PNG);
 managedCurrent=row('connected',{connected_number:'+12025550124'});await timer(3000);
 assert.equal(root.querySelector('.tenant-onboarding-qr img'),null);
 assert.equal(root.querySelector('[data-disconnect="whatsapp"]'),null);
 assert.equal(managedConfirmed,1);
 assert.equal(managedPosts.length,2);view.destroy();

 handler=async()=>data();view=mount();await flush();
 handler=async(_url,options)=>options.method==='POST'?qr():qr();click('[data-connect]');await flush();assert.ok(root.querySelector('.tenant-integration-qr img'));assert.match(root.querySelector('.tenant-integration-qr img').alt,/WhatsApp/);assert.match(root.textContent,/outra tela/);assert.ok(calls.at(-1).options.body.idempotency_key);
 root.querySelector('[data-disconnect]').focus();await timer(3000);assert.equal(document.activeElement?.dataset.disconnect,'whatsapp','poll restores keyboard focus');const cancel=root.querySelector('[data-disconnect]');await timer(3000);assert.equal(document.activeElement,cancel,'unchanged polling preserves the focused node');
 now+=61000;await timer(1000);assert.equal(root.querySelector('.tenant-integration-qr img'),null,'expired QR removed even without server response');assert.match(root.textContent,/expirada/);view.destroy();assert.equal(timers.size,0);

 handler=async()=>data(['gmail','github'].map(id=>row('disconnected',{id,kind:'composio',name:id})));
 calls=[];view=mount({mode:'tools',preferredToolkits:['github']});await flush();
 const ordered=[...root.querySelectorAll('article[data-integration]')];
 assert.deepEqual(ordered.map(card=>card.dataset.integration),['github','gmail']);
 assert.match(ordered[0].textContent,/Sugerida para este agente/);
 assert.ok(calls.every(call=>call.options.method!=='POST'));view.destroy();

 // Viewers cannot pair, disconnect, or follow hosted links even if a backend mistakenly sends them.
 handler=async()=>qr();view=mount({readOnly:true});await flush();assert.equal(root.querySelector('.tenant-integration-qr img'),null);assert.equal(root.querySelector('[data-connect]'),null);assert.equal(root.querySelector('[data-disconnect]'),null);view.destroy();

 // The displayed account follows the connected session and disappears when it is no longer confirmed.
 let whatsapp=row('connected',{connected_number:'+12025550123'});
 handler=async()=>data([whatsapp]);view=mount({mode:'channels'});await flush();
 assert.equal(root.querySelector('[data-integration="whatsapp"] .tenant-channel-number').textContent,'+12025550123');
 whatsapp=row('connected',{connected_number:'+12025550124'});await timer(15000);
 assert.equal(root.querySelector('[data-integration="whatsapp"] .tenant-channel-number').textContent,'+12025550124');
 whatsapp=row('disconnected',{connected_number:'+12025550124'});await timer(15000);
 assert.doesNotMatch(root.textContent,/12025550124/);view.destroy();
 whatsapp=row('connected',{connected_number:'+12025550123'});
 view=mount({mode:'channels',readOnly:true});await flush();assert.doesNotMatch(root.textContent,/12025550123/);view.destroy();

 // Cross-profile/tenant results are rejected and an unmounted request never reappears.
 handler=async()=>data([row('connected')],{profile_id:'default'});view=mount();await flush();assert.equal(root.querySelector('[data-state="connected"]'),null);assert.match(root.textContent,/Não foi possível/);view.destroy();
 let resolveRead;handler=()=>new Promise(resolve=>{resolveRead=resolve});view=mount();view.destroy();resolveRead(qr());await flush();assert.equal(root.textContent,'');assert.equal(timers.size,0);

 // Lost mutation response keeps the same key on explicit retry; no hidden send/message verbs.
 let fail=true;handler=async(_url,options)=>{if(options.method==='POST'){if(fail)throw new Error('PRIVATE_TOKEN');return data([row('connecting')])}return data()};calls=[];view=mount();await flush();click('[data-connect]');await flush();assert.equal(view.busy(),false);assert.equal(root.textContent.includes('PRIVATE_TOKEN'),false);const firstKey=calls.find(call=>call.options.method==='POST').options.body.idempotency_key;fail=false;click('[data-connect]');await flush();assert.equal(calls.filter(call=>call.options.method==='POST').at(-1).options.body.idempotency_key,firstKey);assert.ok(calls.every(call=>!call.url.includes('send')));view.destroy();

 // An agent without this area says so; asking to try again is kept for what trying again can solve.
 for(const [error,text] of [[{status:404,code:'not_found'},/As integrações não estão disponíveis para este agente\./],[{status:404,code:''},/Atualize ou repita a solicitação/],[{status:503,code:'integration_unavailable'},/Atualize ou repita a solicitação/]]){
  handler=async()=>{throw Object.assign(new Error('x'),error)};view=mount({mode:'tools'});await flush();assert.match(root.querySelector('.tenant-integrations-notice').textContent,text);view.destroy();
 }

 // A failed poll removes pairing material and never shows stale connected status.
 handler=async()=>qr();view=mount();await flush();assert.ok(root.querySelector('.tenant-integration-qr img'));handler=async()=>{throw new Error('secret')};await timer(3000);assert.equal(root.querySelector('.tenant-integration-qr img'),null);assert.equal(root.querySelector('[data-state="connected"]'),null);view.destroy();

 // Hosted links are allowlisted and card text is escaped; separate channel/tools mounts.
 const gmail=row('connecting',{id:'gmail',name:'<img src=x onerror=alert(1)>',kind:'composio',connect_url:'https://evil.example/link/id',expires_at:new Date(now+60000).toISOString()});handler=async()=>data([row(),gmail]);view=mount({mode:'tools'});await flush();assert.equal(root.querySelector('[data-integration="whatsapp"]'),null);assert.equal(root.querySelector('a'),null);assert.equal(root.querySelector('.tenant-integration-qr img'),null);assert.match(root.textContent,/<img src=x/);view.destroy();
 gmail.connect_url='https://connect.composio.dev/link/ln_test';handler=async()=>data([row(),gmail]);view=mount({mode:'tools'});await flush();assert.equal(root.querySelector('a').href,gmail.connect_url);assert.equal(root.querySelector('a').rel,'noopener noreferrer');view.destroy();view=mount({mode:'channels'});await flush();assert.ok(root.querySelector('[data-integration="whatsapp"]'));assert.equal(root.querySelector('[data-integration="gmail"]'),null);view.destroy();

 // Busy state prevents double clicks; context destroy invalidates the pending mutation.
 let resolveChange;handler=async(_url,options)=>options.method==='POST'?new Promise(resolve=>{resolveChange=resolve}):data();view=mount();await flush();click('[data-connect]');assert.equal(view.busy(),true);assert.ok(root.querySelector('[data-connect]').disabled);view.destroy();resolveChange(qr());await flush();assert.equal(root.textContent,'');assert.equal(timers.size,0);
 // Unconfigured curated tools explain the prerequisite with no disabled primary action.
 const tool=(id,name)=>row('not_configured',{id,name,kind:'composio',configured:false,can_connect:false,can_disconnect:false});
 const curated=['gmail','googlecalendar','googledrive','slack','notion','github','hubspot'].map(id=>tool(id,id));
 let help;
 handler=async()=>data(curated,{connection_setup:{state:'required'}});view=mount({mode:'tools',onHelp:details=>{help=details}});await flush();
 assert.equal(root.querySelectorAll('[data-connect]').length,0);
 assert.doesNotMatch(root.querySelector('[data-integration="gmail"]').textContent,/Doers precisa ativar/);
 click('[data-integration-details="gmail"]');
 assert.match(document.querySelector('[data-access-details]').textContent,/Doers precisa ativar/);
 document.querySelector('[data-close]').click();
 click('[data-help="gmail"]');assert.match(help.excerpt,/Doers precisa ativar/);assert.equal(help.source.id,'gmail');
 click('[data-add-tool]');await flush();assert.match(document.querySelector('[data-catalog-status]').textContent,/Não foi possível/);view.destroy();

 // Real hosted authorization starts directly, preserves Advanced and enables only the verified status.
 const oauth=row('disconnected',{id:'gmail',name:'Gmail',kind:'composio',managed_auth_schemes:['OAUTH2'],can_disconnect:false});
 const hosted={...oauth,state:'connecting',can_connect:false,can_disconnect:true,connect_url:'https://connect.composio.dev/link/ln_example',expires_at:new Date(now+60000).toISOString()};
 const ready={connection_setup:{state:'ready'},configuration_setup:{available:true}};
 let opened;calls=[];
 handler=async(_url,options)=>data([options.method==='POST'?hosted:oauth],ready);
 view=mount({mode:'tools',entry:{kind:'connect',id:'gmail'},openAuthorization:link=>{opened=link}});
 await flush();assert.equal(document.activeElement?.dataset.connect,'gmail');
 assert.ok(calls.length>0);assert.ok(calls.every(call=>!call.options.method));assert.equal(opened,undefined);
 click('[data-connect="gmail"]');await flush();
 assert.equal(calls.filter(call=>call.options.method==='POST').length,1);
 assert.equal(opened,hosted.connect_url);view.destroy();

 const verified={...oauth,state:'connected',can_connect:false,can_disconnect:true,account:{state:'verified',verified:true},agent_access:{state:'available',verified:false,capabilities:['Ler mensagens','Buscar rascunhos']},next_step:'ask_agent'};
 let stage=oauth;
 handler=async(url,options)=>{
  if(url.includes('/configurations'))return {...data(),available:true,configurations:[]};
  if(options.method==='POST')stage=hosted;
  return data([stage],ready);
 };
 const askedProfiles=[];
 calls=[];view=mount({mode:'tools',onHelp:details=>{help=details},onAskAgent:profile=>askedProfiles.push(profile)});await flush();
 const manual=root.querySelector('section.tenant-integration-guide:has(.integration-configurations)');
 assert.ok(manual);assert.equal(manual.hidden,false);
 assert.equal(root.querySelector('[data-advanced="gmail"]'),null);
 click('[data-integration-details="gmail"]');
 assert.equal(document.querySelector('[data-advanced="gmail"]').open,false);
 document.querySelector('[data-close]').click();
 click('[data-help="gmail"]');assert.match(help.excerpt,/Conectar conta/);
 const connect=root.querySelector('[data-connect="gmail"]');connect.focus();connect.click();await flush();
 assert.equal(document.querySelector('[role=dialog]'),null,'guided authorization skips the method picker');
 assert.equal(calls.filter(call=>call.options.method==='POST').length,1);
 const link=root.querySelector('[data-authorize="gmail"]');assert.equal(document.activeElement,link);
 assert.equal(view.authorization('gmail'),hosted.connect_url);
 assert.doesNotMatch(root.textContent,/Escolha a conta e revise as permissões/);
 click('[data-integration-details="gmail"]');
 assert.match(document.querySelector('[data-access-details]').textContent,/Escolha a conta e revise as permissões/);
 assert.equal(root.querySelector('[data-disconnect="gmail"]'),null,'cancel does not add an action row');
 const cancelAuthorization=document.querySelector('[data-access-details] [data-disconnect="gmail"]');
 assert.match(cancelAuthorization.textContent,/Cancelar conexão/);
 cancelAuthorization.focus();
 await timer(1000);
 assert.equal(document.activeElement,cancelAuthorization,'the countdown preserves focus');
 assert.match(document.querySelector('[data-authorization-countdown]').textContent,/Expira em/);
 document.querySelector('[data-close]').click();
 click('[data-help="gmail"]');assert.match(help.excerpt,/Continuar autorização/);
 assert.ok(!JSON.stringify(help).includes(hosted.connect_url),'the authorization address stays out of the Steve context');
 stage=verified;await timer(3000);
 assert.equal(root.querySelector('[data-authorize="gmail"]'),null);assert.equal(view.authorization('gmail'),null);
 const connectedCard=root.querySelector('[data-integration="gmail"]');
 assert.match(connectedCard.textContent,/Conta autorizada/);
 assert.doesNotMatch(connectedCard.textContent,/Ler mensagens|Peça ao agente|execução concluída|executado com sucesso|Verificado às/);
 assert.equal(connectedCard.querySelector('[data-ask-agent]'),null);
 assert.ok(connectedCard.querySelector('[data-disconnect]'));
 assert.equal(root.querySelector('section.tenant-integration-guide:has(.integration-configurations)'),manual,'polling preserves the mounted Advanced section');
 const beforeDetails=calls.length;
 click('[data-integration-details="gmail"]');
 const dialog=document.querySelector('[role=dialog]'),detailBody=dialog.querySelector('[data-access-details]');
 assert.match(dialog.querySelector('h3').textContent,/Detalhes de Gmail/);
 assert.match(detailBody.textContent,/Mensagens, marcadores e rascunhos/);
 assert.match(detailBody.textContent,/serviço não informou as permissões/);
 assert.match(detailBody.textContent,/Peça ao agente/);
 assert.ok(detailBody.querySelector('[data-ask-agent="gmail"]'));
 const agentAccess=()=>[...detailBody.querySelectorAll('.tenant-access-details div')].find(node=>node.querySelector('dt')?.textContent==='Acesso do agente no Doers');
 const accountPermissions=()=>[...detailBody.querySelectorAll('.tenant-access-details div')].find(node=>node.querySelector('dt')?.textContent==='Permissões da conta');
 assert.deepEqual([...agentAccess().querySelectorAll('li')].map(node=>node.textContent),['Ler mensagens','Buscar rascunhos']);
 assert.equal(detailBody.querySelector('time').dateTime,verified.observed_at);
 assert.equal(calls.length,beforeDetails,'opening Details only uses the current snapshot');
 stage={...verified,account:{...verified.account,permissions:['Ler mensagens','<img src=x>'],permissions_partial:true},agent_access:{...verified.agent_access,capabilities:['Ler mensagens','<img src=x>']}};
 await view.refresh();
 assert.deepEqual([...accountPermissions().querySelectorAll('li')].map(node=>node.textContent),['Ler mensagens','<img src=x>']);
 assert.deepEqual([...agentAccess().querySelectorAll('li')].map(node=>node.textContent),['Ler mensagens','<img src=x>']);
 assert.equal(detailBody.querySelector('img'),null);
 assert.match(detailBody.textContent,/Algumas permissões não foram detalhadas/);
 stage=oauth;await view.refresh();
 assert.equal(detailBody.querySelector('[data-ask-agent]'),null);
 assert.doesNotMatch(detailBody.textContent,/Ler mensagens/);
 assert.match(detailBody.textContent,/Sem autorização confirmada/);
 dialog.querySelector('[data-close]').dispatchEvent(new dom.window.KeyboardEvent('keydown',{key:'Escape',bubbles:true}));
 assert.equal(document.activeElement,root.querySelector('[data-integration-details="gmail"]'));
 const notVerified={...verified,agent_access:{state:'not_verified',verified:false,capabilities:[]},next_step:'verify_agent_access'};
 stage=notVerified;await view.refresh();
 assert.equal(root.querySelector('[data-ask-agent]'),null);
 click('[data-help="gmail"]');assert.match(help.excerpt,/verificar as operações disponíveis para este agente/);
 stage={...notVerified,agent_access:{...notVerified.agent_access,reason_code:'connected_by_someone_else'}};await view.refresh();
 click('[data-integration-details="gmail"]');
 assert.match(document.querySelector('[data-access-details]').textContent,/Outra pessoa conectou esta conta/);
 assert.equal(document.querySelector('[data-access-details] [data-ask-agent]'),null);
 document.querySelector('[data-close]').click();
 stage=verified;await view.refresh();
 click('[data-integration-details="gmail"]');
 const beforeAsk=calls.length;
 document.querySelector('[data-access-details] [data-ask-agent="gmail"]').click();
 assert.deepEqual(askedProfiles,[scope.profileId]);
 assert.equal(document.querySelector('[role=dialog]'),null);
 assert.equal(calls.length,beforeAsk,'opening the selected agent chat sends no message');
 click('[data-help="gmail"]');assert.match(help.excerpt,/Peça ao agente o que precisa/);view.destroy();

 // Expiration blocks even a click between countdown ticks and refreshes the retry state.
 stage=hosted;view=mount({mode:'tools'});await flush();
 const expiredLink=root.querySelector('[data-authorize="gmail"]');expiredLink.focus();
 stage={...oauth,state:'expired',reason_code:'authorization_expired'};
 now+=61000;
 const clicked=expiredLink.dispatchEvent(new dom.window.MouseEvent('click',{bubbles:true,cancelable:true}));
 assert.equal(clicked,false);await flush();assert.equal(root.querySelector('[data-authorize="gmail"]'),null);
 assert.equal(view.authorization('gmail'),null);assert.match(root.querySelector('[data-connect="gmail"]').textContent,/Gerar novo link/);view.destroy();

 // A hosted authorization can still be canceled from Details.
 stage={...hosted,expires_at:new Date(now+60000).toISOString()};
 handler=async(url,options)=>data([url.endsWith('/gmail/disconnect?organization_id=org-a&profile_id=sales')&&options.method==='POST'?(stage=oauth):stage],ready);
 view=mount({mode:'tools'});await flush();
 click('[data-integration-details="gmail"]');
 document.querySelector('[data-access-details] [data-disconnect="gmail"]').click();await flush();
 assert.equal(document.querySelector('[data-access-details]'),null);
 assert.equal(root.querySelector('[data-authorize="gmail"]'),null);
 assert.equal(document.activeElement,root.querySelector('[data-connect="gmail"]'));
 view.destroy();

 // Server catalog search, pagination and selection of a tool outside the curated grid.
 let searchCalls=[];handler=async(url,options)=>{
  if(options.method==='POST')return data([...curated,tool('trello','Trello')]);
  if(url.includes('/catalog')){searchCalls.push(url);return {organization_id:scope.organizationId,agent_id:scope.agentId,profile_id:scope.profileId,items:[{id:'trello',name:'Trello',kind:'composio',can_connect:true,setup_required:false}],next_cursor:null,connection_setup:{state:'ready'}}}
  return data(curated,{connection_setup:{state:'ready'}});
 };
 view=mount({mode:'tools'});await flush();click('[data-add-tool]');await flush();assert.match(document.querySelector('[data-results]').textContent,/Trello/);
 const search=document.querySelector('[data-search]');search.value='Trello';search.dispatchEvent(new dom.window.Event('input',{bubbles:true}));await timer(250);assert.ok(searchCalls.at(-1).includes('query=Trello'));
 document.querySelector('[aria-label="Conectar Trello"]').click();await flush();assert.ok(calls.some(call=>call.url.includes('/trello/connect')&&call.options.method==='POST'));assert.equal(document.querySelector('[role=dialog]'),null);view.destroy();

 // ClickUp test creation is an explicit Details action, validates its scoped receipt and retries a selected list with one stable key.
 const clickup={...verified,id:'clickup',name:'ClickUp',clickup_task_creation:'available',clickup_task_creation_verified:true};
 calls=[];handler=async(url,options)=>url.includes('/clickup/test-task')?{organization_id:scope.organizationId,agent_id:scope.agentId,profile_id:scope.profileId,task:{name:'Teste de integração do Doers',url:'https://app.clickup.com/t/abc_123'}}:data([clickup],ready);
 view=mount({mode:'tools'});await flush();click('[data-integration-details="clickup"]');
 const clickupDetails=document.querySelector('[data-access-details]');assert.match(clickupDetails.textContent,/Criar tarefas no ClickUp via WhatsApp/);assert.match(clickupDetails.textContent,/Criação confirmada nesta conexão/);
 clickupDetails.querySelector('[data-clickup-test]').click();await flush();
 const testCall=calls.find(call=>call.url.includes('/clickup/test-task'));assert.ok(testCall);assert.equal(testCall.options.body.list_id,undefined);assert.match(testCall.options.body.idempotency_key,/^[0-9a-f-]{36}$/);
 assert.equal(clickupDetails.querySelector('a[href="https://app.clickup.com/t/abc_123"]').textContent,'Teste de integração do Doers');view.destroy();
 let testAttempt=0;calls=[];handler=async(url,options)=>{
  if(url.includes('/clickup/test-task')){testAttempt++;if(testAttempt===1)throw {code:'clickup_list_ambiguous',status:409};return {organization_id:scope.organizationId,agent_id:scope.agentId,profile_id:scope.profileId,task:{name:'Teste de integração do Doers',url:'https://app.clickup.com/t/123'}}}
  return data([clickup],ready);
 };
 view=mount({mode:'tools'});await flush();click('[data-integration-details="clickup"]');document.querySelector('[data-clickup-test]').click();await flush();
 const listInput=document.querySelector('[data-clickup-list-url]');assert.ok(listInput);listInput.value='https://app.clickup.com/901/v/li/456';document.querySelector('[data-clickup-test]').click();await flush();
 const clickupCalls=calls.filter(call=>call.url.includes('/clickup/test-task'));assert.equal(clickupCalls.length,2);assert.equal(clickupCalls[1].options.body.list_id,'456');assert.equal(clickupCalls[1].options.body.idempotency_key,clickupCalls[0].options.body.idempotency_key);view.destroy();

 // Viewer cannot open the catalog, and late responses cannot revive a closed dialog.
 handler=async()=>data(curated,{read_only:true});view=mount({mode:'tools',readOnly:true});await flush();assert.equal(root.querySelector('[data-add-tool]'),null);assert.equal(root.querySelector('[data-connect]'),null);click('[data-integration-details="googlecalendar"]');assert.match(document.querySelector('[data-access-details]').textContent,/Agendas, eventos e convidados/);view.destroy();
 let resolveCatalog;handler=async(url)=>url.includes('/catalog')?new Promise(resolve=>{resolveCatalog=resolve}):data(curated);view=mount({mode:'tools'});await flush();click('[data-add-tool]');view.destroy();resolveCatalog({organization_id:scope.organizationId,agent_id:scope.agentId,profile_id:scope.profileId,items:[]});await flush();assert.equal(document.querySelector('[role=dialog]'),null);
 const css=await readFile(new URL('../dist/tenant-integrations.css',import.meta.url),'utf8');assert.match(css,/@media\(max-width:600px\)/);assert.match(css,/minmax\(min\(100%,300px\),1fr\)/);assert.match(css,/min-height:44px/);assert.match(css,/width:min\(100%,240px\)/);
 console.log('Tenant integration DOM checks passed: guided authorization, contextual Steve help, verified account state, scope, expiry, focus, retries, disposal and mobile layout rules.');
}finally{view?.destroy();globalThis.setTimeout=realSet;globalThis.clearTimeout=realClear;Date.now=realNow;dom.window.close()}
