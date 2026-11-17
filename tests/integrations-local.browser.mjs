// Real browser + actual local API/store. Dummy Auth/credentials, outbound traffic blocked.
import assert from 'node:assert/strict';
import {mkdir} from 'node:fs/promises';
const {chromium}=await import(process.env.DOERS_BROWSER_MODULE||'playwright');
const base=process.env.DOERS_FIXTURE_BASE_URL;
assert(base&&new URL(base).hostname==='127.0.0.1','A loopback fixture URL is required');
const output=process.env.DOERS_SCREENSHOT_DIR||'/tmp/doers-integrations-local-review';await mkdir(output,{recursive:true});
const browser=await chromium.launch({headless:true,executablePath:process.env.DOERS_BROWSER_EXECUTABLE||undefined});
try{for(const width of [1470,390]){
 const page=await browser.newPage({viewport:{width,height:1000},reducedMotion:'reduce'}),errors=[],external=[],writes=[];
 page.on('pageerror',error=>errors.push(error.message));
 await page.route('**/*',route=>{const request=route.request(),url=new URL(request.url());if(url.origin!==base){external.push(url.origin);return route.abort()}if(request.method()==='POST')writes.push(new URL(request.url()).pathname);return route.continue()});
 await page.goto(base+'/tests/integrations-local.html');
 await page.getByRole('heading',{name:'Outras integrações',exact:true}).waitFor();
 await page.getByRole('button',{name:'API Chave, token ou usuário e senha'}).waitFor({state:'visible'});
 assert.equal(await page.locator('[data-integration] .integration-brand').count(),7);
 await page.waitForFunction(()=>[...document.querySelectorAll('.integration-brand')].every(image=>image.complete&&image.naturalWidth>0));
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);
 await page.screenshot({path:`${output}/integrations-${width}.png`,fullPage:true});
 await page.locator('[data-integration=notion] [data-connect]').click();await page.locator('[data-api-config]').click();
 const dialog=page.locator('[role=dialog]');await dialog.locator('[name=name]').fill('Notion · configuração fictícia');
 assert.equal(await dialog.locator('[data-setting=base_url]').inputValue(),'https://api.notion.com/v1');
 await dialog.locator('[data-secret=token]').fill('FAKE_NOTION_TOKEN_LOCAL_ONLY');
 await dialog.getByRole('button',{name:'Salvar configuração',exact:true}).click();
 await page.getByText('Configuração salva.',{exact:true}).waitFor();
 assert.equal(writes.length,1);assert(!writes[0].endsWith('/connect'),'saving is not activation');
 await page.reload();await page.getByRole('heading',{name:'Notion · configuração fictícia',exact:true}).waitFor();
 assert(!await page.locator('body').innerText().then(text=>text.includes('FAKE_NOTION_TOKEN')));
 let card=page.locator('[data-configuration]').filter({hasText:'Notion · configuração fictícia'});
 await card.getByRole('button',{name:'Editar',exact:true}).click();assert.equal(await dialog.locator('[data-secret=token]').inputValue(),'');
 await dialog.locator('[data-setting=base_url]').fill('https://api.example.com/v1');
 assert(await dialog.locator('[data-secret=token]').evaluate(input=>input.required));
 await dialog.locator('[data-secret=token]').fill('FAKE_CHANGED_ENDPOINT_TOKEN');
 await dialog.getByRole('button',{name:'Salvar configuração',exact:true}).click();await dialog.waitFor({state:'detached'});

 await page.locator('[data-config-new=oauth2]').click();await dialog.locator('[name=name]').fill('OAuth · aplicativo fictício');
 for(const [key,value] of Object.entries({resource_url:'https://api.example.com/v1',authorization_url:'https://auth.example.com/authorize',token_url:'https://auth.example.com/token',client_id:'public-local-fixture',scopes:'read:contacts read:calendar',redirect_uri:'https://panel.example.com/integrations/oauth/callback'}))await dialog.locator(`[data-setting=${key}]`).fill(value);
 await page.screenshot({path:`${output}/oauth-${width}.png`});
 await dialog.getByRole('button',{name:'Salvar configuração',exact:true}).click();await dialog.waitFor({state:'detached'});

 await page.locator('[data-config-new=mcp]').click();await dialog.locator('[name=name]').fill('MCP · servidor fictício');
 await dialog.locator('[data-setting=url]').fill('https://mcp.example.com/tools');await dialog.locator('[name=auth_type]').selectOption('api_key');
 await dialog.locator('[data-setting=header_name]').fill('X-API-Key');await dialog.locator('[data-secret=api_key]').fill('FAKE_MCP_KEY_LOCAL_ONLY');
 await page.screenshot({path:`${output}/mcp-${width}.png`});
 await dialog.getByRole('button',{name:'Salvar configuração',exact:true}).click();await dialog.waitFor({state:'detached'});
 assert.equal(await page.locator('[data-configuration]').count(),3);assert.equal(writes.length,4);
 assert.equal(await page.locator('[data-configuration]').getByText('Salva · não verificada',{exact:true}).count(),3);
 assert.equal(await page.evaluate(()=>localStorage.length+sessionStorage.length),0);
 await page.screenshot({path:`${output}/saved-${width}.png`,fullPage:true});
 // Explicit local verification and execution through real HTTP/broker/runtime/protocol layers.
 const verify=async name=>{
  const current=page.locator('[data-configuration]').filter({hasText:name});
  await current.locator('[data-runtime-verify]').click();
  await dialog.locator('[data-runtime-proof]').filter({hasText:'Conexão verificada.'}).waitFor();
  await dialog.locator('[data-runtime-close]').click();
  await current.locator('[data-runtime-tools]').waitFor();return current;
 };
 const execute=async(current,args,expected)=>{
  await current.locator('[data-runtime-tools]').click();
  await dialog.locator('[data-tool-arguments]').fill(JSON.stringify(args));
  assert(await dialog.locator('[data-run-tool]').isDisabled());
  await dialog.locator('[data-approve-execution]').check();
  await dialog.locator('[data-run-tool]').click();
  await dialog.locator('[data-tool-result]').filter({hasText:expected}).waitFor();
  await page.screenshot({path:`${output}/execution-${width}.png`});
  await dialog.locator('[data-runtime-close]').click();
 };
 card=await verify('Notion · configuração fictícia');
 await execute(card,{method:'POST',path:'items',body:{text:'Local browser only'}},'Local browser only');
 const oauth=page.locator('[data-configuration]').filter({hasText:'OAuth · aplicativo fictício'});
 await oauth.locator('[data-runtime-authorize]').click();
 const authorization=new URL(await dialog.locator('[data-open-authorization]').getAttribute('href'));
 assert.equal(authorization.searchParams.get('code_challenge_method'),'S256');
 const returned=new URL('https://panel.example.com/integrations/oauth/callback');
 returned.searchParams.set('state',authorization.searchParams.get('state'));returned.searchParams.set('code','LOCAL_ONE_USE_CODE');
 await dialog.locator('[data-return-url]').fill(returned.href);
 await dialog.getByRole('button',{name:'Concluir autorização'}).click();
 await dialog.getByText('Conta autorizada. Use Verificar conexão para conferir as ferramentas.',{exact:true}).waitFor();
 await dialog.locator('[data-runtime-close]').click();
 await verify('OAuth · aplicativo fictício');
 await execute(oauth,{method:'GET',path:''},'"ok": true');
 const mcp=await verify('MCP · servidor fictício');
 await execute(mcp,{text:'MCP local only'},'MCP local only');
 await mcp.locator('[data-runtime-disconnect]').click();await dialog.locator('[data-confirm-disconnect]').click();
 await dialog.getByText('Desconectada nesta plataforma.',{exact:true}).waitFor();await dialog.locator('[data-runtime-close]').click();
 assert.equal(await mcp.locator('[data-runtime-tools]').count(),0);
 assert.equal(writes.length,15);
 assert(!await page.locator('body').innerText().then(text=>text.includes('SYNTHETIC_ACCESS')||text.includes('FAKE_CHANGED_ENDPOINT_TOKEN')));
 assert.equal(await page.evaluate(()=>localStorage.length+sessionStorage.length),0);
 assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false);


 await page.goto(base+'/tests/integrations-local.html?viewer=1');await page.locator('[data-configuration]').first().waitFor();
 assert.equal(await page.locator('[data-config-edit]').count(),0);assert.equal(await page.locator('[data-config-remove]').count(),0);
 assert.equal(await page.locator('[data-config-new]:not([disabled])').count(),0);assert.equal(await page.locator('[data-connect]').count(),0);
 await page.goto(base+'/tests/integrations-local.html');await page.locator('[data-configuration]').first().waitFor();
 for(let remaining=3;remaining>0;remaining--){await page.locator('[data-config-remove]').first().click();await page.locator('[data-remove-confirm]').click();await page.waitForFunction(expected=>document.querySelectorAll('[data-configuration]').length===expected,remaining-1)}
 assert.equal(writes.length,18);assert(writes.every(path=>path.includes('/configurations')),'only local configuration/runtime endpoints mutated');
 assert.deepEqual(errors,[]);assert.deepEqual(external,[]);await page.close();
 console.log(`PASS ${width}px: real local API/store, 7 logos, service preset, API/OAuth/MCP saves, reload, endpoint credential reset, API/OAuth/MCP authorization, verification, approved execution, local disconnect, viewer and removal; no external requests.`);
}}finally{await browser.close()}
