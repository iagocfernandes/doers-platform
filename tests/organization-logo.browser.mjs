// Real browser/canvas and full shell, synthetic tenants/API. No production writes.
import assert from 'node:assert/strict';
import {mkdir,writeFile} from 'node:fs/promises';
const {chromium}=await import(process.env.DOERS_BROWSER_MODULE||'playwright');
const browser=await chromium.launch({headless:true,executablePath:process.env.DOERS_BROWSER_EXECUTABLE||undefined});
const output=process.env.DOERS_SCREENSHOT_DIR||'/tmp/doers-organization-logo-review';
await mkdir(output,{recursive:true});
const first='11111111-1111-4111-8111-111111111111',second='22222222-2222-4222-8222-222222222222';
const parent='33333333-3333-4333-8333-333333333333',actor='44444444-4444-4444-8444-444444444444';
const base=process.env.DOERS_FIXTURE_BASE_URL||'http://127.0.0.1:8892';
try {for(const width of [1470,390]) {
  const page=await browser.newPage({viewport:{width,height:960},reducedMotion:'reduce'});
  const errors=[],writes=[];
  let fail=false,version=0,reader=false;
  const organizations=[{id:first,name:'Doers',slug:'doers',role:'owner',logo_data_url:null,logo_version:null},
    {id:second,name:'Outra empresa',slug:'other',role:'owner',logo_data_url:null,logo_version:null}];
  page.on('pageerror',error=>errors.push(error.message));
  await page.route('**/vendor/supabase.js',route=>route.fulfill({contentType:'text/javascript',body:`export function createClient(){const session={user:{id:'${actor}'},access_token:'fixture'};return{auth:{initialize:async()=>({error:null}),getSession:async()=>({data:{session}}),onAuthStateChange:()=>({data:{subscription:{unsubscribe(){}}}})}}}`}));
  await page.route('**/api/**',async route=>{
    const request=route.request(),url=new URL(request.url()),path=url.pathname;let result;
    if(path==='/api/config')result={mode:'supabase',configured:true,auth:{url:'https://auth.example.test',publishable_key:'fixture'}};
    else if(path==='/api/session')result={user:{id:actor}};
    else if(path==='/api/organizations')result={organizations:organizations.map(item=>({...item,role:reader?'viewer':item.role}))};
    else if(path==='/api/agents')result={agents:[{id:parent,name:'Steve'}]};
    else if(path.endsWith('/profiles'))result={profiles:[{id:'default',name:'Steve',visible:true}],revision:'one',capabilities:{create:!reader}};
    else if(path.startsWith('/api/organizations/')&&request.method()==='PATCH'){
      if(fail){fail=false;await route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({detail:{message:'Não foi possível salvar agora. Tente novamente.'}})});return;}
      assert(!reader);
      const org=organizations.find(item=>path.split('/')[3]===item.id),body=request.postDataJSON();assert(org);
      if(path.endsWith('/logo')){
        assert.equal(body.expected_logo_version,org.logo_version);
        org.logo_data_url=body.logo_data_url;org.logo_version=`55555555-5555-4555-8555-${String(++version).padStart(12,'0')}`;
      }else{assert.equal(body.expected_name,org.name);org.name=body.name;}
      writes.push({path,body});result={organization:{...org}};
    }else if(path.endsWith('/provider'))result={enabled:false};
    else throw Error('Unhandled synthetic API request: '+path);
    await route.fulfill({contentType:'application/json',body:JSON.stringify(result)});
  });
  await page.goto(base+'/dist/index.html#organization');
  await page.getByRole('heading',{name:'Foto da organização',exact:true}).waitFor();
  const preview=page.locator('.organization-photo-preview'),save=page.getByRole('button',{name:'Salvar foto',exact:true});
  assert.equal(await preview.locator('.workspace-mascot').count(),1);
  assert(await save.isDisabled());
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>window.innerWidth),false);
  await page.screenshot({path:`${output}/organization-${width}.png`,fullPage:true});

  // A non-square image exercises actual decoding, transparency and contain scaling.
  const png=await page.evaluate(()=>{const canvas=document.createElement('canvas');canvas.width=300;canvas.height=150;const c=canvas.getContext('2d');c.fillStyle='#171717';c.fillRect(0,0,300,150);c.fillStyle='#f6f6f6';c.fillRect(75,35,150,80);return canvas.toDataURL('image/png')});
  const upload=page.locator('input[type=file]');
  await upload.setInputFiles({name:'logo.png',mimeType:'image/png',buffer:Buffer.from(png.split(',')[1],'base64')});
  await page.getByText('Confira a prévia e clique em Salvar foto.',{exact:true}).waitFor();
  assert.equal(writes.length,0,'selecting does not persist');
  const prepared=await preview.locator('img').getAttribute('src');
  assert(prepared.startsWith('data:image/png;base64,'));
  await writeFile(`${output}/prepared-${width}.txt`,prepared);
  await page.getByRole('button',{name:'Cancelar',exact:true}).click();
  assert.equal(await preview.locator('.workspace-mascot').count(),1);
  await upload.setInputFiles({name:'logo.png',mimeType:'image/png',buffer:Buffer.from(png.split(',')[1],'base64')});
  await page.getByText('Confira a prévia e clique em Salvar foto.',{exact:true}).waitFor();
  fail=true;await save.click();await page.getByText('Não foi possível salvar agora. Tente novamente.',{exact:true}).waitFor();
  assert.equal(writes.length,0);await save.click();await page.getByText('Foto salva.',{exact:true}).waitFor();
  assert.equal(writes.length,1);
  assert.equal(await page.locator('#workspace-picker .shell-picker-trigger .workspace-logo').getAttribute('src'),prepared);
  await page.screenshot({path:`${output}/saved-${width}.png`,fullPage:true});
  await page.reload();await page.getByRole('heading',{name:'Foto da organização',exact:true}).waitFor();
  assert.equal(await preview.locator('img').getAttribute('src'),prepared,'photo survives a full context reload');

  const name=page.getByRole('textbox',{name:'Nome do espaço',exact:true});
  await name.fill('Doers personalizada');await page.getByRole('button',{name:'Salvar nome',exact:true}).click();
  await page.getByText('Nome salvo.',{exact:true}).waitFor();
  assert.equal(await preview.locator('img').getAttribute('src'),prepared,'renaming preserves the photo');

  // The picker settings link and logos remain scoped to each organization.
  if(width<=760&&!await page.locator('#sidebar').evaluate(el=>el.classList.contains('open')))await page.locator('#mobile-menu').click();
  await page.locator('#workspace-picker .shell-picker-trigger').click();
  assert.equal(await page.getByRole('button',{name:'Configurações da organização',exact:true}).count(),1);
  await page.getByRole('button',{name:'Configurações da organização',exact:true}).click();
  if(width<=760) {
    assert.equal(await page.locator('#sidebar').evaluate(el=>el.classList.contains('open')),false);
    assert.equal(await page.locator('#page-content').evaluate(el=>el.inert),false);
    await page.locator('#mobile-menu').click();
  }
  await page.locator('#workspace-picker .shell-picker-trigger').click();
  await page.locator('#workspace-picker [role=option]').filter({hasText:'Outra empresa'}).click();
  await page.waitForFunction(()=>document.querySelector('input[type=text]')?.value==='Outra empresa');
  assert.equal(await preview.locator('img').count(),0,'another organization has no inherited photo');
  await page.getByRole('button',{name:'Trocar foto',exact:true}).waitFor();
  if(width<=760&&!await page.locator('#sidebar').evaluate(el=>el.classList.contains('open')))await page.locator('#mobile-menu').click();
  await page.locator('#workspace-picker .shell-picker-trigger').click();
  await page.locator('#workspace-picker [role=option]').filter({hasText:'Doers personalizada'}).click();
  await page.waitForFunction(()=>document.querySelector('input[type=text]')?.value==='Doers personalizada');
  if(width<=760&&await page.locator('#sidebar').evaluate(el=>el.classList.contains('open')))await page.locator('#mobile-shade').click({position:{x:370,y:500}});
  await page.getByRole('button',{name:'Remover foto',exact:true}).click();await save.click();
  await page.getByText('Foto removida. O ícone padrão está em uso.',{exact:true}).waitFor();
  assert.equal(writes.length,3);assert.equal(organizations[0].logo_data_url,null);

  await upload.setInputFiles({name:'fake.svg',mimeType:'image/svg+xml',buffer:Buffer.from('<svg/>')});
  await page.getByText('Escolha uma imagem PNG, JPG ou WebP.',{exact:true}).waitFor();
  assert.equal(writes.length,3,'unsupported files never reach the API');
  reader=true;await page.reload();
  await page.getByText('Somente o titular pode alterar a foto e o nome da organização.',{exact:true}).waitFor();
  assert.equal(await page.getByRole('button',{name:'Trocar foto',exact:true}).count(),0);
  assert.deepEqual(errors,[]);await page.close();
  console.log(`PASS ${width}px: preview, cancel, retry, save, reload, name preservation, tenant switch, removal and viewer restrictions.`);
}}finally{await browser.close();}
