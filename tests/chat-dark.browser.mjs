// Chat contrast in both themes, with the same stylesheets and order as dist/index.html.
// Serve the repository locally; see chat-desktop.browser.mjs for the environment variables.
import assert from 'node:assert/strict';
import {mkdir,readFile} from 'node:fs/promises';
import {join} from 'node:path';
const {chromium}=await import(process.env.DOERS_BROWSER_MODULE||'playwright');
const index=await readFile(new URL('../dist/index.html',import.meta.url),'utf8');
const styles=[...index.matchAll(/<link[^>]+href="([^":]+\.css)[^"]*"/g)].map(match=>'/dist/'+match[1]);
assert(styles.includes('/dist/theme.css')&&styles.includes('/dist/chat-desktop.css'));
const base=process.env.DOERS_FIXTURE_BASE_URL||'http://127.0.0.1:8836',shots=process.env.DOERS_SCREENSHOT_DIR;
const browser=await chromium.launch({headless:true,...(process.env.DOERS_BROWSER_EXECUTABLE?{executablePath:process.env.DOERS_BROWSER_EXECUTABLE}:{})});
// Every visible text against the first opaque background behind it, plus large light surfaces.
const audit=()=>{
 const canvas=document.createElement('canvas').getContext('2d',{willReadFrequently:true});
 const rgba=value=>{canvas.clearRect(0,0,1,1);canvas.fillStyle=value;canvas.fillRect(0,0,1,1);return [...canvas.getImageData(0,0,1,1).data];};
 const over=(top,under)=>{const a=top[3]/255;return top.slice(0,3).map((c,i)=>c*a+under[i]*(1-a));};
 const light=rgb=>{const [r,g,b]=rgb.map(v=>{v/=255;return v<=.04045?v/12.92:((v+.055)/1.055)**2.4;});return .2126*r+.7152*g+.0722*b;};
 const behind=node=>{const layers=[];for(let e=node;e;e=e.parentElement)layers.push(rgba(getComputedStyle(e).backgroundColor));return layers.reverse().reduce((under,top)=>over(top,under),[255,255,255]);};
 const own=e=>e.tagName.toLowerCase()+[...e.classList].map(c=>'.'+c).join(''),name=e=>e.classList.length?own(e):own(e.parentElement)+'>'+own(e);
 const texts=[],surfaces=[];
 for(const e of document.querySelectorAll('.drawer-work, .drawer-work *')){
  const box=e.getBoundingClientRect(),style=getComputedStyle(e);
  if(!box.width||!box.height||style.visibility==='hidden'||e.closest('.oa-sr-only'))continue;
  const back=behind(e);if(box.width*box.height>400&&rgba(style.backgroundColor)[3]>200&&light(back)>.4)surfaces.push(name(e));
  const placeholder=e.matches('textarea,input')&&e.placeholder;
  if(!placeholder&&![...e.childNodes].some(n=>n.nodeType===3&&n.data.trim())||parseFloat(style.fontSize)<1)continue;
  if(e.disabled)continue;
  const color=over(rgba(placeholder?getComputedStyle(e,'::placeholder').color:style.color),back),pair=[light(color),light(back)].sort((a,b)=>b-a);
  const ratio=(pair[0]+.05)/(pair[1]+.05);texts.push({name:name(e),text:(placeholder||e.textContent).trim().slice(0,40),ratio:Math.round(ratio*100)/100});
 }
 return {texts,surfaces:[...new Set(surfaces)]};
};
const failures=[];
try{
 for(const scheme of ['light','dark'])for(const [device,viewport] of [['desktop',{width:1440,height:1000}],['mobile',{width:390,height:844}]]){
  const page=await browser.newPage({viewport,colorScheme:scheme,reducedMotion:'reduce'});page.on('pageerror',error=>failures.push(error.message));
  await page.addInitScript(value=>localStorage.setItem('doers-color-scheme',value),scheme);
  await page.goto(base+'/tests/chat-desktop.fixture.html');await page.waitForFunction(()=>window.fixtureReady);
  await page.evaluate(async hrefs=>{document.querySelectorAll('link[rel=stylesheet]').forEach(link=>link.remove());await Promise.all(hrefs.map(href=>new Promise((resolve,reject)=>{const link=Object.assign(document.createElement('link'),{rel:'stylesheet',href,onload:resolve,onerror:reject});document.head.append(link);})));},styles);
  assert.equal(await page.evaluate(()=>document.documentElement.dataset.colorScheme||'light'),scheme);
  const show=(kind,id)=>page.evaluate(([kind,id])=>window.fixture.ui.show(kind,{conversationId:id,focus:false}),[kind,id]);
  const states={
   conversa:async()=>{await page.evaluate(()=>{const {chat}=window.fixture;chat.messages.at(-1).text+='\n\nFonte: ([exemplo.test](https://exemplo.test/noticia)) e https://exemplo.test/outra. Use `npm test`.';chat.messages.at(-1).run_id='fixture-run';chat.messages.at(-1).model_evidence={selected:null,effective:{provider:'openai-codex',model:'modelo'},profile_default:{provider:'openai-codex',model:'modelo'}};});await show('chat','fixture-chat');},
   aprovacao:()=>page.locator('[data-state=approval]').click(),
   offline:()=>page.locator('[data-state=offline]').click(),
   concluida:()=>page.locator('[data-state=completed]').click(),
   nova:()=>page.evaluate(()=>window.fixture.ui.show('chat',{fresh:true,focus:false})),
   novaReuniao:async()=>{await page.evaluate(()=>window.fixture.ui.show('meeting',{fresh:true,focus:false}));assert(await page.locator('.oa-participants label').count()>1,'participants are on screen');},
   reuniao:()=>show('meeting','fixture-meeting'),
   resultado:async()=>{const button=page.locator('[data-result-action=view]');if(await button.count())await button.first().click();},
  };
  for(const [state,open] of Object.entries(states)){
   await open();await page.waitForTimeout(60);const result=await page.evaluate(audit);assert(result.texts.length>3,state);
   if(scheme==='dark'){
    failures.push(...result.surfaces.map(surface=>`${device}/${state}: fundo claro em ${surface}`));
    failures.push(...result.texts.filter(item=>item.ratio<4.5).map(item=>`${device}/${state}: ${item.ratio} em ${item.name} "${item.text}"`));
   }
   if(shots){await mkdir(shots,{recursive:true});await page.screenshot({path:join(shots,`${scheme}-${device}-${state}.png`)});}
  }
  await page.close();
 }
}finally{await browser.close();}
assert.deepEqual([...new Set(failures)],[]);
console.log('PASS: chat keeps readable text and dark surfaces in the dark theme, desktop and mobile, across conversation, approval, offline, finished, new chat, new meeting, meeting and result.');
