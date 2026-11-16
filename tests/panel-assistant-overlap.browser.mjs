import assert from 'node:assert/strict';
import {fileURLToPath} from 'node:url';
const {chromium}=await import(process.env.DOERS_BROWSER_MODULE||'playwright');
import {readFile} from 'node:fs/promises';
const root=fileURLToPath(new URL('../dist/',import.meta.url));
const css=await Promise.all(['styles.css','office-live.css','chat-desktop.css','panel-assistant.css'].map(f=>readFile(root+f,'utf8')));
const browser=await chromium.launch({headless:true,...(process.env.DOERS_BROWSER_EXECUTABLE?{executablePath:process.env.DOERS_BROWSER_EXECUTABLE}:{})});
try {
 for (const size of [{width:1440,height:900},{width:1024,height:768},{width:390,height:844},{width:320,height:568}]) {
  const page=await browser.newPage({viewport:size});
  await page.setContent(`<body class="office-immersive"><div class="ol-page drawer-open drawer-work"><aside class="ol-drawer"><header class="ol-drawer-header"><h2>Conversas</h2><div class="ol-drawer-controls"><button class="ol-panel-focus" id="expand">Expandir</button><button class="ol-icon-button" id="close">Fechar</button></div></header><div class="ol-work-hub"><div class="oa-hub is-sidebar-collapsed" style="height:100%"><div class="oa-workspace"><main class="oa-thread"><div class="oa-thread-content">Conversa</div><form class="oa-compose"><textarea>${'Rascunho longo '.repeat(80)}</textarea><div class="oa-compose-bottom"><div class="oa-compose-actions"><button type="submit" id="send">Enviar</button><div class="oa-composer-run"><button type="button" class="oa-composer-stop" id="stop"><span></span></button></div></div></div></form></main></div></div></div></aside></div><div class="panel-assistant"><button class="pa-launcher"><span class="pa-portrait"></span>Steve</button><aside class="pa-drawer" hidden>Assistente</aside></div></body>`);
  for(const content of css)await page.addStyleTag({content});
  for(const focused of [false,true]) {
   await page.locator('.ol-page').evaluate((el,v)=>el.classList.toggle('panel-focused',v),focused);
   for(const id of ['send','stop','close',...(size.width>700?['expand']:[])]) {
    const result=await page.locator('#'+id).evaluate(el=>{const r=el.getBoundingClientRect();const hit=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return {rect:[r.x,r.y,r.width,r.height],hit:hit?.id||hit?.parentElement?.id||hit?.className,reachable:!!hit&&(hit===el||el.contains(hit))};});
    if(!result.reachable)throw new Error(JSON.stringify({size,focused,id,...result}));
   }
   assert(await page.locator('.pa-launcher').isVisible(),'launcher remains visible');
   const launcher=page.locator('.pa-launcher');const hit=await launcher.evaluate(el=>{const r=el.getBoundingClientRect();const target=document.elementFromPoint(r.x+r.width/2,r.y+r.height/2);return !!target&&(target===el||el.contains(target))});assert(hit,'launcher remains reachable');
  }
  await page.locator('.ol-page').evaluate(el=>el.classList.remove('drawer-open','drawer-work','panel-focused'));
  if(!await page.locator('.pa-launcher').isVisible())throw new Error('launcher missing after close');
  console.log(`${size.width}x${size.height}: send and stop reachable, standard and expanded; launcher restored`);
  await page.close();
 }
} finally {await browser.close()}
