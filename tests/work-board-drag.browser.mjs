import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createServer} from 'node:http';
import {readFile} from 'node:fs/promises';

const moduleSource = await readFile(new URL('../dist/work-board-drag.js', import.meta.url));
const html = `<!doctype html><meta name="viewport" content="width=device-width"><style>
#board {display:flex;overflow:auto;width:100%;gap:10px} [data-status-drop] {min-width:180px;height:240px;border:1px solid} .wk-card {background:#ddd;padding:20px} .wk-card {touch-action:none;user-select:none} .is-drop-target {background:#afa}
</style><div id="board"><section data-status-drop="todo"><article class="wk-card" data-work-card="a"><button data-work-drag="a">Mover</button><button id="title"><span>Tarefa</span></button><button id="property">Status</button><div id="blank" style="height:30px"></div></article></section><section data-status-drop="in_progress"></section><section data-status-drop="waiting"></section></div><script type="module">
import {mountWorkBoardDrag} from '/module.js';
window.moves=[]; window.announcements=[]; window.opens=0; window.properties=0; window.item={status:'todo',revision:'rev-1'};
const board=document.querySelector('#board'); board.addEventListener('click',e=>{if(e.target.closest('#property')) window.properties++; else if(e.target.closest('.wk-card')) window.opens++});
window.controller=mountWorkBoardDrag(board,{getItem:()=>window.item,onMove:async (...args)=>{window.moves.push(args); if (window.holdMove) await new Promise(resolve=>window.releaseMove=resolve)},onAnnounce:text=>window.announcements.push(text)});
</script>`;
const server = createServer((req,res)=>{res.setHeader('Content-Type',req.url==='/module.js'?'text/javascript':'text/html');res.end(req.url==='/module.js'?moduleSource:html)});
await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
const {chromium}=await import(process.env.DOERS_BROWSER_MODULE||'playwright');
const browser=await chromium.launch({headless:true,...(process.env.DOERS_BROWSER_EXECUTABLE?{executablePath:process.env.DOERS_BROWSER_EXECUTABLE}:{})});
const url=`http://127.0.0.1:${server.address().port}`;
test.after(async()=>{await browser.close();await new Promise(resolve=>server.close(resolve));});

test('pointer drag uses start revision and suppresses the resulting click',async()=>{
 const page=await browser.newPage({viewport:{width:800,height:600}}); await page.goto(url); await page.waitForFunction(()=>window.controller);
 const from=await page.locator('[data-work-drag]').boundingBox(), to=await page.locator('[data-status-drop="in_progress"]').boundingBox();
 await page.mouse.move(from.x+8,from.y+8); await page.mouse.down(); await page.mouse.move(from.x+14,from.y+8); assert.equal(await page.evaluate(()=>controller.isDragging()),true);
 await page.evaluate(()=>item.revision='rev-2'); await page.mouse.move(to.x+20,to.y+20); assert(await page.locator('[data-status-drop="in_progress"]').evaluate(el=>el.classList.contains('is-drop-target')));
 await page.mouse.up(); assert.deepEqual(await page.evaluate(()=>moves),[['a','in_progress',{revision:'rev-1'}]]); assert.equal(await page.evaluate(()=>opens),0);
 assert.equal(await page.locator('.wk-drag-ghost').count(),0); await page.close();
});

test('keyboard commit, cancel, removed target and destroy clean up',async()=>{
 const page=await browser.newPage({viewport:{width:320,height:600}}); await page.goto(url); await page.waitForFunction(()=>window.controller);
 const handle=page.locator('[data-work-drag]'); await handle.focus(); await page.keyboard.press('Space'); await page.keyboard.press('ArrowRight');
 assert.equal(await handle.getAttribute('aria-pressed'),'true'); await page.keyboard.press('Enter'); assert.deepEqual(await page.evaluate(()=>moves),[['a','in_progress',{revision:'rev-1'}]]);
 await page.keyboard.press('Space'); await page.keyboard.press('Escape'); assert.equal(await page.evaluate(()=>controller.isDragging()),false); assert.equal(await handle.getAttribute('aria-pressed'),null);
 await page.keyboard.press('Space'); await page.keyboard.press('ArrowRight'); await page.locator('[data-status-drop="in_progress"]').evaluate(el=>el.remove()); await page.waitForFunction(()=>!controller.isDragging());
 await page.keyboard.press('Space'); await page.evaluate(()=>controller.destroy()); assert.equal(await handle.getAttribute('aria-pressed'),null); assert.equal(await page.locator('.is-drop-target').count(),0);
 assert.equal(await page.evaluate(()=>moves.length),1); await page.close();
});

test('touch drag moves from the card and a cancelled pointer never commits',async()=>{
 const page=await browser.newPage({viewport:{width:800,height:600},hasTouch:true,isMobile:true}); await page.goto(url); await page.waitForFunction(()=>window.controller);
 const from=await page.locator('#property').boundingBox(), to=await page.locator('[data-status-drop="in_progress"]').boundingBox();
 const cdp=await page.context().newCDPSession(page);
 await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:from.x+8,y:from.y+8}]});
 await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:to.x+20,y:to.y+20}]});
 await cdp.send('Input.dispatchTouchEvent',{type:'touchEnd',touchPoints:[]});
 assert.deepEqual(await page.evaluate(()=>moves),[['a','in_progress',{revision:'rev-1'}]]);
 await cdp.send('Input.dispatchTouchEvent',{type:'touchStart',touchPoints:[{x:from.x+8,y:from.y+8}]});
 await cdp.send('Input.dispatchTouchEvent',{type:'touchMove',touchPoints:[{x:to.x+20,y:to.y+20}]});
 await cdp.send('Input.dispatchTouchEvent',{type:'touchCancel',touchPoints:[]});
 assert.equal(await page.evaluate(()=>controller.isDragging()),false); assert.equal(await page.evaluate(()=>moves.length),1);
 await page.close();
});


test('card surfaces drag without opening; normal clicks and unrelated clicks still work',async()=>{
 const page=await browser.newPage({viewport:{width:800,height:600}}); await page.goto(url); await page.waitForFunction(()=>window.controller);
 const to=await page.locator('[data-status-drop="in_progress"]').boundingBox();
 for (const selector of ['#title span','#property','#blank']) {
  const from=await page.locator(selector).boundingBox();
  await page.mouse.move(from.x+3,from.y+3); await page.mouse.down(); await page.mouse.move(from.x+9,from.y+3);
  assert.equal(await page.evaluate(()=>controller.isDragging()),true);
  assert.equal(await page.locator('.wk-drag-ghost [id]').count(),0);
  await page.mouse.move(to.x+20,to.y+20); await page.mouse.up();
 }
 assert.equal(await page.evaluate(()=>moves.length),3); assert.equal(await page.evaluate(()=>opens+properties),0);
 await page.locator('#title').click(); await page.locator('#property').click();
 assert.deepEqual(await page.evaluate(()=>[opens,properties]),[1,1]);
 await page.close();
});

test('readonly, busy and Escape prevent moves; pending moves retain their starting revision',async()=>{
 const page=await browser.newPage({viewport:{width:800,height:600}}); await page.goto(url); await page.waitForFunction(()=>window.controller);
 const from=await page.locator('#title').boundingBox(), to=await page.locator('[data-status-drop="in_progress"]').boundingBox();
 const drag=async()=>{await page.mouse.move(from.x+3,from.y+3); await page.mouse.down(); await page.mouse.move(to.x+20,to.y+20)};
 await page.evaluate(()=>item=null); await drag(); await page.mouse.up(); assert.equal(await page.evaluate(()=>moves.length),0);
 await page.evaluate(()=>item={status:'todo',revision:'rev-1'}); await drag(); await page.keyboard.press('Escape'); await page.mouse.up();
 assert.equal(await page.evaluate(()=>controller.isDragging()),false); assert.equal(await page.evaluate(()=>moves.length),0);
 await page.evaluate(()=>{holdMove=true}); await drag(); await page.mouse.up();
 await drag(); assert.equal(await page.evaluate(()=>controller.isDragging()),false); await page.mouse.up();
 assert.equal(await page.evaluate(()=>moves.length),1); await page.evaluate(()=>releaseMove());
 await page.close();
});
