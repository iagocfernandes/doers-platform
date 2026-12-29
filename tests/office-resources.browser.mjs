import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
const {chromium}=await import(process.env.DOERS_BROWSER_MODULE||'playwright');
const browser=await chromium.launch({headless:true,...(process.env.DOERS_BROWSER_EXECUTABLE?{executablePath:process.env.DOERS_BROWSER_EXECUTABLE}:{}),args:['--enable-unsafe-swiftshader']});
const base=process.env.DOERS_FIXTURE_BASE_URL||'http://127.0.0.1:8879',out=process.env.DOERS_SCREENSHOT_DIR||'/tmp/doers-office-resources-review';await mkdir(out,{recursive:true});
const org='11111111-1111-4111-8111-111111111111',agent='22222222-2222-4222-8222-222222222222',actor='33333333-3333-4333-8333-333333333333';
async function fixture(width,{role='owner',profileDelay=0,control=false,touch=false}={}){
 const profiles=[{id:'default',name:'Steve',role:'Operador',visible:true,capabilities:{computer_view:true,computer_control:control}},{id:'marketing',name:'Marina',role:'Marketing',visible:true}];
 const page=await browser.newPage({viewport:{width,height:900},reducedMotion:'reduce',hasTouch:touch}),errors=[],requests=[],writes=[],computerEvents=[];let delayed=false,handle;
 page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/vendor/supabase.js',r=>r.fulfill({contentType:'text/javascript',body:`export function createClient(){const session={user:{id:'${actor}',email:'owner@example.test'},access_token:'fixture'};return{auth:{initialize:async()=>({error:null}),getSession:async()=>({data:{session}}),onAuthStateChange:()=>({data:{subscription:{unsubscribe(){}}}}),signOut:async()=>({error:null})}}}`}));
 await page.route('**/api/**',async r=>{const u=new URL(r.request().url()),path=u.pathname;requests.push({path,profile:u.searchParams.get('profile_id'),organization:u.searchParams.get('organization_id')});let result;
  if(r.request().method()!=='GET')writes.push({path,method:r.request().method()});
  if(path==='/api/config')result={mode:'supabase',configured:true,auth:{url:'https://auth.example.test',publishable_key:'fixture'}};
  else if(path==='/api/session')result={user:{id:actor,email:'owner@example.test'}};
  else if(path==='/api/organizations')result={organizations:[{id:org,name:'Doers',role}]};
  else if(path==='/api/agents')result={agents:[{id:agent,name:'Steve'}]};
  else if(path.endsWith('/profiles'))result={profiles,revision:'r1',capabilities:{edit:role==='owner'},integration_catalog:[]};
  else if(path.endsWith('/work/members'))result={members:[{id:actor,name:'Iago',role}]};
  else if(path.endsWith('/work'))result={shared:true,work_items:[{id:'task-1',revision:'w1',title:'Preparar entrega',description:'Instruções preservadas',status:'todo',priority:'normal',assignee_user_id:actor,creator_id:actor}],projects:[],property_definitions:[],views:[]};
  else if(path.includes('/office/conversations'))result={enabled:true,capabilities:{chat:true},conversations:[]};
  else if(path.endsWith('/office/computer/frame')){
   assert.equal(r.request().headers().authorization,'Bearer fixture');
   assert.equal(u.searchParams.get('profile_id'),'default');assert.equal(u.searchParams.get('organization_id'),org);
   assert.equal(r.request().method(),'GET');
   const n=requests.filter(row=>row.path===path).length;
   if(n===1)return r.fulfill({status:503,json:{detail:{message:'Tela do Steve indisponível.'}}});
   const png=await page.evaluate(color=>{const canvas=document.createElement('canvas');canvas.width=48;canvas.height=32;const ctx=canvas.getContext('2d');ctx.fillStyle=color;ctx.fillRect(0,0,48,32);return canvas.toDataURL().split(',')[1];},n%2?'#346ead':'#bc4832');
   return r.fulfill({contentType:'image/png',body:Buffer.from(png,'base64')});
  }
  else if(path.includes('/office/computer/')){
   assert.equal(control,true);
   assert.equal(r.request().headers().authorization,'Bearer fixture');
   assert.equal(u.searchParams.get('profile_id'),'default');assert.equal(u.searchParams.get('organization_id'),org);
   assert.equal(r.request().method(),'POST');
   const action=path.split('/').at(-1),body=r.request().postDataJSON();
   computerEvents.push({action,body});
   if(action==='acquire'){
    assert(!handle);assert.match(body.request_id,/^[\da-f]{8}-[\da-f]{4}-4/);
    handle='c'.repeat(43);
    result={control_id:handle,expires_in:30};
   }else{
    assert.equal(body.control_id,handle);
    if(action==='release')handle=undefined;
    result={ok:true,expires_in:30};
   }
  }
  else if(path.endsWith('/office')){if(profileDelay&&delayed)await new Promise(resolve=>setTimeout(resolve,profileDelay));delayed=true;result={organization_id:org,agent_id:agent,profiles,observed_at:new Date().toISOString(),connection:{status:'connected'}};}
  else if(path.endsWith('/processes'))result={profile_id:u.searchParams.get('profile_id')||'default',processes:[{id:'brief',name:'Preparar briefing',category:'Operação',description:'Organizar uma entrega',sections:[{title:'Etapas',body:'# Objetivo\n\nLeia o contexto.\n\n| Ação | Estado |\n| --- | --- |\n| Revisar | Aberto |'}]}],observed_at:new Date().toISOString()};
  else if(path.endsWith('/routines'))result={profile_id:u.searchParams.get('profile_id')||'default',routines:[],observed_at:new Date().toISOString()};
  else if(path.endsWith('/memory'))result={profile_id:u.searchParams.get('profile_id')||'default',entries:[]};
  else if(path.endsWith('/runtime'))result={profile_id:u.searchParams.get('profile_id')||'default',connections:[]};
  else if(path.endsWith('/provider/models'))result={profile_id:'default',models:[]};
  else if(path.endsWith('/provider'))result={enabled:false,profile_id:'default'};
  else if(/\/workspace-(pages|databases)$/.test(path))result={items:[],databases:[],views:[]};
  else throw Error('Unhandled fixture '+path);
  await r.fulfill({contentType:'application/json',body:JSON.stringify(result)});
 });
 await page.goto(base+'/dist/index.html#office');await page.locator('.ol-resource-shortcuts').waitFor();return {page,errors,requests,writes,computerEvents};
}
try{
 {const {page,errors,writes,requests}=await fixture(1470);await page.waitForFunction(()=>document.querySelector('.ol-stage')?.dataset.renderer==='3d');
  const points=await page.evaluate(async()=>{
   const THREE=await import('/dist/vendor/three.js'),{createOfficeScene}=await import('/dist/office-3d-scene.js'),{officeCameraFrame}=await import('/dist/office-3d.js');
   const stage=document.querySelector('.ol-stage'),rect=stage.getBoundingClientRect(),camera=new THREE.OrthographicCamera(-10,10,8,-8,.1,120),scene=createOfficeScene(THREE),center=new THREE.Vector3(18,.7,15);
   camera.position.fromArray(stage.dataset.cameraPosition.split(',').map(Number));camera.lookAt(new THREE.Vector3().fromArray(stage.dataset.cameraTarget.split(',').map(Number)));camera.updateMatrixWorld();
   const inv=camera.quaternion.clone().invert(),corners=[];for(const x of [0,36])for(const z of [0,30])for(const y of [scene.bounds.minY,scene.bounds.maxY])corners.push(new THREE.Vector3(x,y,z).sub(center).applyQuaternion(inv));Object.assign(camera,officeCameraFrame(rect.width,rect.height,corners));camera.zoom=Number(stage.dataset.cameraZoom);camera.updateProjectionMatrix();
   const points=[[7.55,.95,.61],[13.7,1,4.78]].map(([x,y,z])=>{const p=scene.mapPoint(x,z),v=new THREE.Vector3(p.x,y,p.z).project(camera);return {x:rect.left+(v.x+1)*rect.width/2,y:rect.top+(1-v.y)*rect.height/2};});const desk=scene.mapPoint(2.4,3.15),monitor=new THREE.Vector3(desk.x,1,desk.z-1.306).project(camera);points.push({x:rect.left+(monitor.x+1)*rect.width/2,y:rect.top+(1-monitor.y)*rect.height/2});scene.dispose();return points;
  });
  await page.mouse.move(points[0].x,points[0].y);await page.mouse.down();await page.mouse.move(points[0].x+40,points[0].y+20,{steps:6});await page.mouse.up();assert.equal(await page.locator('.or-overlay:not([hidden])').count(),0,'camera drag never opens an object');
  await page.locator('[data-ol=fit]').click();
  for(const [i,resource] of ['work','processes'].entries()){await page.mouse.click(points[i].x,points[i].y);await page.locator(`.or-overlay:not([hidden]) [data-office-resource=${resource}]`).waitFor();await page.locator('.or-overlay:not([hidden]) [data-or=close]').click();}
  const dialog=page.getByRole('dialog',{name:'Computador do Steve'}),countFrames=()=>requests.filter(row=>row.path.endsWith('/computer/frame')).length;
  assert.equal(countFrames(),0);
  await page.mouse.click(points[2].x,points[2].y);
  await dialog.getByText('Tela do Steve indisponível.').waitFor();
  await dialog.getByRole('button',{name:'Tentar novamente'}).click();
  const screen=dialog.getByRole('img');await screen.waitFor();
  const first=await screen.getAttribute('src');assert.equal(await screen.evaluate(img=>img.naturalWidth),48);
  await page.waitForFunction(src=>document.querySelector('.ol-computer img')?.src!==src,first);
  await page.keyboard.press('Escape');await dialog.waitFor({state:'detached'});const closedCount=countFrames();
  await page.waitForTimeout(3200);assert.equal(countFrames(),closedCount,'no background screen reads after close');
  await page.locator('[data-ol=view]').click();const monitor=page.locator('.ol-zone[data-resource=computer]');await monitor.focus();await page.keyboard.press('Enter');await screen.waitFor();
  await dialog.getByRole('button',{name:'Fechar computador'}).click();assert(await monitor.evaluate(el=>el===document.activeElement));
  assert.equal(writes.length,0);assert.deepEqual(errors,[]);await page.screenshot({path:out+'/office-objects.png'});await page.close();console.log('PASS WebGL monitor click, scoped frames, retry, refresh, Escape, close and 2D keyboard access');
 }
 for(const width of [1470,390]){
  const {page,errors,computerEvents}=await fixture(width,{control:true,touch:width===390});
  const monitor=page.locator('.ol-zone[data-resource=computer]');
  await page.waitForFunction(()=>document.querySelector('.ol-stage')?.dataset.renderer==='3d');
  await page.locator('[data-ol=view]').click();
  if(width===390)await monitor.tap();
  else await monitor.click();
  const dialog=page.getByRole('dialog',{name:'Computador do Steve'});
  await dialog.getByRole('button',{name:'Tentar novamente'}).click();
  const image=dialog.getByRole('img');
  await image.waitFor();
  assert.deepEqual(computerEvents,[]);
  await dialog.getByRole('button',{name:'Assumir controle'}).click();
  await dialog.getByText('Você está no controle',{exact:true}).waitFor();
  const rect=await image.boundingBox();
  const scale=Math.min(rect.width/48,rect.height/32);
  const actual={width:48*scale,height:32*scale};
  const x=rect.x+(rect.width-actual.width)/2+actual.width*.25;
  const y=rect.y+(rect.height-actual.height)/2+actual.height*.75;
  assert(rect.width>actual.width,'fixture shows horizontal letterboxing');
  await page.mouse.click(rect.x+2,y);
  if(width===390)await page.touchscreen.tap(x,y);
  else await page.mouse.click(x,y);
  await page.keyboard.press('Control+a');
  await page.keyboard.press('Escape');
  const text=dialog.getByRole('textbox',{name:'Digitar no computador do Steve'});
  await text.fill('áx');
  const giveBack=dialog.getByRole('button',{name:'Devolver ao Steve'});
  for(let i=0;i<100&&computerEvents.filter(entry=>entry.action==='input').length<5;i++)await page.waitForTimeout(25);
  const inputs=computerEvents.filter(entry=>entry.action==='input').map(entry=>entry.body);
  assert.deepEqual(inputs.map(input=>input.seq),[1,2,3,4,5]);
  assert.equal(inputs[0].event.type,'click');
  assert.equal(inputs[0].event.button,'left');
  assert(Math.abs(inputs[0].event.x-2500)<100);
  assert(Math.abs(inputs[0].event.y-7500)<100);
  assert.deepEqual(inputs.slice(1).map(row=>row.event),[
   {type:'key',key:'a',modifiers:['Control']},
   {type:'key',key:'Escape',modifiers:[]},
   {type:'key',key:'á',modifiers:[]},
   {type:'key',key:'x',modifiers:[]},
  ]);
  assert(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth),'control fits the narrow viewport');
  await page.screenshot({path:out+'/office-computer-'+width+'.png'});
  await giveBack.click();
  await dialog.getByText('Somente leitura',{exact:true}).waitFor();
  assert.equal(computerEvents.at(-1).action,'release');
  await dialog.getByRole('button',{name:'Assumir controle'}).click();
  await dialog.getByText('Você está no controle',{exact:true}).waitFor();
  await page.evaluate(()=>{location.hash='work';});
  await dialog.waitFor({state:'detached'});
  for(let i=0;i<100&&computerEvents.at(-1).action!=='release';i++)await page.waitForTimeout(25);
  assert.equal(computerEvents.at(-1).action,'release');
  assert.deepEqual(errors,[]);
  await page.close();
  console.log('PASS physical monitor, focused keyboard and scoped control at '+width+'px');
 }
 for(const width of [1470,700,390,320]){
  const {page,errors,requests,writes}=await fixture(width);
  const open=resource=>page.locator(`.ol-resource-shortcuts [data-resource="${resource}"]`).click();
  if(width<=390){
   const shortcut=page.locator('.ol-resource-shortcuts [data-resource=computer]');await shortcut.click();
   const computer=page.getByRole('dialog',{name:'Computador do Steve'});await computer.getByRole('button',{name:'Tentar novamente'}).click();
   await computer.getByRole('img').waitFor();
   assert(await computer.evaluate(el=>el.scrollWidth<=el.clientWidth),'screen fits the narrow viewport');
   await computer.getByRole('button',{name:'Fechar computador'}).click();
  }
  await open('work');const popup=page.locator('.or-overlay:not([hidden])'),tasks=popup.locator('[data-office-resource=work]');await tasks.locator('.wk-title').waitFor();
  assert.equal(await page.locator('#page-content').evaluate(el=>el.inert),true);assert.match(page.url(),/#office$/);
  await tasks.locator('[data-action=new]').first().click();await tasks.locator('[name=title]').fill('Rascunho preservado');await tasks.locator('.tiptap').fill('Conteúdo sem perder o editor');
  await popup.locator('[data-or=close]').click();assert.equal(await popup.count(),0);assert.equal(await page.locator('body').evaluate(el=>el.classList.contains('work-dialog-open')),false);
  assert.equal(await page.locator('#page-content').evaluate(el=>el.inert),false);assert.equal(await page.evaluate(()=>document.activeElement.dataset.resource),'work');
  await open('processes');await popup.locator('[data-process=brief]').click();await popup.locator('.live-readable table').waitFor();assert.match(await popup.locator('.live-readable').innerText(),/Revisar/);
  await popup.locator('[data-or=close]').click();await open('work');assert.equal(await tasks.locator('[name=title]').inputValue(),'Rascunho preservado');assert.match(await tasks.locator('.tiptap').innerText(),/Conteúdo sem perder/);
  await page.screenshot({path:`${out}/task-window-${width}.png`});
  await popup.locator('[data-or=expand]').click();await page.waitForURL(/#work\/tasks$/);await page.locator('#page-content [name=title]').waitFor();assert.equal(await page.locator('[name=title]').inputValue(),'Rascunho preservado');assert.match(await page.locator('.tiptap').innerText(),/Conteúdo sem perder/);assert.equal(await page.locator('.or-overlay').count(),0);
  await page.keyboard.press('Escape');assert.equal(await page.locator('.wk-dialog').count(),0);assert.equal(await page.locator('.wk-title').count(),1);
  await page.evaluate(()=>location.hash='office');await page.locator('.ol-resource-shortcuts').waitFor();await open('processes');await popup.locator('.live-readable table').waitFor();await page.screenshot({path:`${out}/process-window-${width}.png`});await popup.locator('[data-or=expand]').click();await page.waitForURL(/#processes$/);await page.locator('.live-readable table').waitFor();assert.match(await page.locator('.live-process-header h3').innerText(),/Preparar briefing/);
  assert.equal(writes.length,0,'opening/closing/expanding must not write');assert.deepEqual(errors,[]);const resourceRequests=requests.filter(x=>/\/(work|processes|routines)(\/|$)/.test(x.path));assert(resourceRequests.every(x=>x.organization===org),'all resource reads keep organization scope');
  await page.close();console.log('PASS Office resources '+width+': close/reopen, rich draft, expand retained editor, process details, scoped reads, no writes');
 }
 {const {page,errors}=await fixture(1024,{profileDelay:450});await page.locator('.ol-resource-shortcuts [data-resource=work]').click();await page.locator('.or-overlay:not([hidden]) [data-or=expand]').click();await page.waitForURL(/#work\/tasks$/);await page.locator('.wk-title').waitFor();assert.deepEqual(errors,[]);await page.close();console.log('PASS expand while profiles load');}
 {const {page,errors}=await fixture(1024,{role:'viewer'});assert(await page.locator('.ol-zone[data-resource=computer]').isHidden());await page.locator('.ol-resource-shortcuts [data-resource=work]').click();await page.locator('.wk-title').waitFor();assert.equal(await page.locator('[data-action=new]').first().count(),0);await page.keyboard.press('Escape');assert.equal(await page.locator('.or-overlay:not([hidden])').count(),0);assert.deepEqual(errors,[]);await page.close();console.log('PASS viewer and Escape');}
}finally{await browser.close();}
