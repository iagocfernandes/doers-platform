// Full shell with intercepted synthetic data. No production task or agent run is changed.
import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
const {chromium}=await import(process.env.DOERS_BROWSER_MODULE||'playwright');
const browser=await chromium.launch({headless:true,executablePath:process.env.DOERS_BROWSER_EXECUTABLE||undefined,args:['--enable-unsafe-swiftshader']});
const org='11111111-1111-4111-8111-111111111111',parent='22222222-2222-4222-8222-222222222222',actor='33333333-3333-4333-8333-333333333333',wid='44444444-4444-4444-8444-444444444444',aid='55555555-5555-4555-8555-555555555555',did='66666666-6666-4666-8666-666666666666';
function pdf(){
 const stream='BT /F1 24 Tf 72 720 Td (Entrega para revisar) Tj ET',objects=['<< /Type /Catalog /Pages 2 0 R >>','<< /Type /Pages /Kids [3 0 R] /Count 1 >>','<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>',`<< /Length ${stream.length} >>\nstream\n${stream}\nendstream`,'<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>'];
 let body='%PDF-1.4\n',offsets=[0];objects.forEach((object,i)=>{offsets.push(Buffer.byteLength(body));body+=`${i+1} 0 obj\n${object}\nendobj\n`;});const start=Buffer.byteLength(body);body+=`xref\n0 6\n0000000000 65535 f \n${offsets.slice(1).map(o=>String(o).padStart(10,'0')+' 00000 n ').join('\n')}\ntrailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n${start}\n%%EOF\n`;return Buffer.from(body);
}
const bytes=pdf(),output=process.env.DOERS_SCREENSHOT_DIR||'/tmp/doers-task-deliveries-review';await mkdir(output,{recursive:true});
try{for(const width of [1470,390])for(const reader of [false,true]){
 const page=await browser.newPage({viewport:{width,height:900},reducedMotion:'reduce'}),writes=[],downloads=[],errors=[];
 const profiles=[{id:'default',name:'Steve',visible:true,appearance:{}}];let revision=3,revised=false,comments=[];
 const item=()=>({id:wid,revision,title:'Preparar apresentação para revisão',description:'Briefing longo. '.repeat(200),expected_delivery:'Apresentação de cinco páginas.',status:revised?'in_progress':'waiting',assignee_profile_id:'default',due_at:null,execution:{state:revised?'queued':'completed'}});
 page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/vendor/supabase.js',r=>r.fulfill({contentType:'text/javascript',body:`export function createClient(){const session={user:{id:'${actor}'},access_token:'fixture-token'};return{auth:{initialize:async()=>({error:null}),getSession:async()=>({data:{session}}),onAuthStateChange:()=>({data:{subscription:{unsubscribe(){}}}})}}}`}));
 await page.route('**/api/**',async route=>{
  const request=route.request(),url=new URL(request.url()),path=url.pathname;let result;
  if(path==='/api/config')result={mode:'supabase',configured:true,auth:{url:'https://auth.example.test',publishable_key:'fixture'}};
  else if(path==='/api/session')result={user:{id:actor}};
  else if(path==='/api/organizations')result={organizations:[{id:org,name:'Doers',role:reader?'viewer':'owner'}]};
  else if(path==='/api/agents')result={agents:[{id:parent,name:'Steve'}]};
  else if(path.endsWith('/profiles'))result={profiles,revision:'one',capabilities:{create:!reader}};
  else if(path.endsWith('/office'))result={organization_id:org,agent_id:parent,profiles,observed_at:new Date().toISOString(),source:'fixture',connection:{status:'connected'}};
  else if(path.endsWith('/work/members'))result={members:[{id:actor,name:'Iago'}]};
  else if(path.endsWith('/work'))result={shared:true,work_items:[item()],projects:[],views:[],property_definitions:[],read_only:reader};
  else if(path.endsWith('/deliveries'))result={work_id:wid,revision,deliveries:[{id:did,version:1,profile_id:'default',created_at:'2026-11-17T02:00:00Z',text:'Apresentação pronta para sua revisão.',attachments:[{id:aid,name:'apresentacao.pdf',mime_type:'application/pdf',size:bytes.length}]}],total:1,has_more:false,capabilities:{comment:!reader,request_revision:!reader}};
  else if(path.endsWith('/comments')){
   if(request.method()==='POST'){assert(!reader);const body=request.postDataJSON();assert.equal(body.expected_revision,revision);assert.deepEqual(body.mentions,['default']);assert.match(body.text,/@Steve|@default/);assert(body.idempotency_key);writes.push(body);revised=true;revision++;comments=[{id:'comment-1',text:body.text,author_id:actor,created_at:new Date().toISOString(),mentions:body.mentions,execution_id:'revision-1'}];result={comment:comments[0],item:item(),revision,execution:{state:'queued'}};}
   else result={work_id:wid,revision,comments,total:comments.length,has_more:false};
  }else if(path.endsWith('/attachments/'+aid+'/content')){
   assert.equal(url.searchParams.get('organization_id'),org);assert.equal(url.searchParams.get('inline'),'true');assert.equal(request.headers().authorization,'Bearer fixture-token');downloads.push(path);await route.fulfill({contentType:'application/pdf',body:bytes});return;
  }else if(path.endsWith('/provider'))result={enabled:false};
  else throw Error('Unhandled fixture request '+path);
  await route.fulfill({contentType:'application/json',body:JSON.stringify(result)});
 });
 await page.goto((process.env.DOERS_FIXTURE_BASE_URL||'http://127.0.0.1:8879')+'/dist/index.html#work');
 await page.locator(`[data-open="${wid}"]`).first().click();const delivery=page.locator('.wk-deliveries');await delivery.getByText('apresentacao.pdf',{exact:true}).waitFor();
 assert.equal(await delivery.evaluate(el=>el.compareDocumentPosition(document.querySelector('.wk-page-content'))&Node.DOCUMENT_POSITION_FOLLOWING?true:false),true,'delivery is before the long brief');
 await delivery.locator('[data-delivery-preview]').click();await delivery.locator('object[type="application/pdf"]').waitFor();assert.equal(downloads.length,1);assert.equal(writes.length,0,'opening a delivery never starts work');
 await page.waitForTimeout(1000);await page.screenshot({path:`${output}/pdf-${width}-${reader?'reader':'owner'}.png`});
 await delivery.locator('[data-delivery-close]').click();
 if(!reader){
  await delivery.locator('[data-delivery-comment]').fill('Corrija o título da segunda página.');await delivery.locator('[data-delivery-mention]').selectOption('default');await delivery.locator('[data-delivery-send]').click();await page.waitForFunction(()=>document.querySelector('.wk-deliveries')?.textContent.includes('Pedido de ajustes enviado.'));assert.equal(writes.length,1);assert.equal(await page.locator('.ol-work-hub').count(),0,'revision stays in task instead of opening a conversation');
  await page.screenshot({path:`${output}/revision-${width}.png`});
 }else assert.equal(await delivery.locator('[data-delivery-send]').count(),0,'reader sees delivery without mutation controls');
 assert.deepEqual(errors,[]);await page.close();console.log(`PASS ${width} ${reader?'reader':'owner'}: scoped PDF, task delivery and exact-profile revision without opening chat.`);
}}finally{await browser.close();}
