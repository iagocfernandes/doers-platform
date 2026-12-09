// Synthetic account, delayed Office roster and intercepted writes only; no live messages.
import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
const {chromium}=await import(process.env.DOERS_BROWSER_MODULE||'playwright');
const browser=await chromium.launch({headless:true,executablePath:process.env.DOERS_BROWSER_EXECUTABLE||undefined,args:['--enable-unsafe-swiftshader']});
const org='11111111-1111-4111-8111-111111111111',parent='22222222-2222-4222-8222-222222222222',actor='33333333-3333-4333-8333-333333333333';
const people=[{id:'default',name:'Steve'},{id:'nico',name:'Nico'}].map(p=>({...p,visible:true,role:'Agente',revision:'one',appearance:{}}));
const output=process.env.DOERS_SCREENSHOT_DIR||'/tmp/doers-office-chat-send-review';
await mkdir(output,{recursive:true});
try{for(const width of [1470,390]){
 const page=await browser.newPage({viewport:{width,height:900},reducedMotion:'reduce'}),writes=[],errors=[];
 let conversation=null,releaseRoster;const rosterReady=new Promise(resolve=>releaseRoster=resolve);
 page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/vendor/supabase.js',r=>r.fulfill({contentType:'text/javascript',body:`export function createClient(){const session={user:{id:'${actor}'},access_token:'fixture'};return{auth:{initialize:async()=>({error:null}),getSession:async()=>({data:{session}}),onAuthStateChange:()=>({data:{subscription:{unsubscribe(){}}}})}}}`}));
 await page.route('**/api/**',async route=>{
  const req=route.request(),path=new URL(req.url()).pathname;let result;
  if(path==='/api/config')result={mode:'supabase',configured:true,auth:{url:'https://auth.example.test',publishable_key:'fixture'}};
  else if(path==='/api/session')result={user:{id:actor}};
  else if(path==='/api/organizations')result={organizations:[{id:org,name:'Doers',role:'owner'}]};
  else if(path==='/api/agents')result={agents:[{id:parent,name:'Steve'}]};
  else if(path.endsWith('/profiles'))result={profiles:people,revision:'one',capabilities:{create:true}};
  else if(path.endsWith('/provider/models')){
   const {searchParams}=new URL(req.url()),profile=searchParams.get('profile_id')||'default';
   assert.equal(path,`/api/agents/${parent}/provider/models`);
   assert.equal(searchParams.get('organization_id'),org);
   assert(people.some(person=>person.id===profile));
   result={profile_id:profile,models:[{id:`modelo-${profile}`,name:`Modelo ${profile}`}]};
  }
  else if(path.endsWith('/office')){await rosterReady;result={organization_id:org,agent_id:parent,profiles:people,source:'fixture',observed_at:new Date().toISOString(),connection:{status:'connected'}};}
  else if(path.includes('/office/conversations')){
   if(req.method()==='POST'){
    const body=req.postDataJSON();writes.push({path,body});
    assert.deepEqual(body.profile_ids,[writes.length===1?'default':'nico'],'the sole sidebar selection reaches the scoped API');
    conversation={id:crypto.randomUUID(),kind:'chat',title:'Conversa de teste',profile_ids:body.profile_ids,status:'completed',messages:[{id:crypto.randomUUID(),role:'user',text:body.message}],runs:[]};
   }
   result={enabled:true,capabilities:{chat:true,meetings:true},conversations:conversation?[conversation]:[],...(conversation?{conversation_id:conversation.id}:{})};
  }else if(path.endsWith('/provider'))result={enabled:false};
  else throw Error('Unhandled fixture request '+path);
  await route.fulfill({contentType:'application/json',body:JSON.stringify(result)});
 });
 await page.goto((process.env.DOERS_FIXTURE_BASE_URL||'http://127.0.0.1:8879')+'/dist/index.html#office');
 await page.locator('[data-dock="chat"]').click();
 const prompt=page.locator('[name="work-prompt"]');await prompt.waitFor();
 await prompt.fill('Preparar uma apresentação de teste.');
 releaseRoster();
 await page.waitForFunction(()=>document.querySelectorAll('[data-agent-new]').length===2);
 await page.locator('[name="chat-model"] option[value="modelo-default"]').waitFor({state:'attached'});
 assert.equal(await prompt.inputValue(),'Preparar uma apresentação de teste.','the delayed roster preserves the draft');
 assert.equal(await page.locator('[name="work-profile"],.oa-profile-picker').count(),0,'chat has no duplicate responsible picker');
 const send=page.locator('.oa-compose [type="submit"]');
 assert.equal(await send.evaluate(el=>{const r=el.getBoundingClientRect(),hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return el===hit||el.contains(hit)}),true,'send is reachable in the drawer');
 await page.screenshot({path:`${output}/chat-ready-${width}.png`});
 await send.click();await page.waitForFunction(()=>document.querySelector('.oa-message.from-user'));
 assert.equal(writes.length,1);assert(writes[0].path.includes(`/agents/${parent}/office/conversations`));
 if(width<=700)await page.locator('[data-oa="sidebar-open"]').click();
 await page.locator('.oa-agent-selector>summary').click();await page.locator('[data-agent-new="nico"]').click();
 if(width<=700&&await page.locator('[data-oa="sidebar-close"][aria-controls="oa-sidebar"]').isVisible())await page.locator('[data-oa="sidebar-close"][aria-controls="oa-sidebar"]').click();
 await page.locator('[name="work-prompt"]').fill('Pedido de teste exclusivo do Nico.');
 await page.locator('[name="chat-model"] option[value="modelo-nico"]').waitFor({state:'attached'});
 await page.locator('[data-ol="panel-focus"]').click();
 assert.equal(await page.locator('[name="work-prompt"]').inputValue(),'Pedido de teste exclusivo do Nico.');
 const expandedSend=page.locator('.oa-compose [type="submit"]');
 assert.equal(await expandedSend.evaluate(el=>{const r=el.getBoundingClientRect(),hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return el===hit||el.contains(hit)}),true,'send is reachable when expanded');
 await page.screenshot({path:`${output}/chat-expanded-${width}.png`});
 await expandedSend.click();await page.waitForFunction(()=>document.querySelector('.oa-message.from-user')?.textContent.includes('exclusivo do Nico'));
 assert.equal(writes.length,2);assert.deepEqual(errors,[]);await page.close();console.log(`PASS ${width}: delayed roster, one agent selector, explicit scoped sends and reachable composer in drawer/expanded.`);
}}finally{await browser.close();}
