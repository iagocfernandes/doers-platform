// Serve this repository; uses a real WebGL renderer and no backend or agent API.
import assert from 'node:assert/strict';
const {chromium}=await import(process.env.DOERS_BROWSER_MODULE||'playwright');
const browser=await chromium.launch({headless:true,...(process.env.DOERS_BROWSER_EXECUTABLE?{executablePath:process.env.DOERS_BROWSER_EXECUTABLE}:{}),args:['--enable-unsafe-swiftshader']});
try{
  const page=await browser.newPage({viewport:{width:1050,height:700},deviceScaleFactor:2});
  const errors=[];page.on('pageerror',error=>errors.push(error.message));
  await page.goto((process.env.DOERS_FIXTURE_BASE_URL||'http://127.0.0.1:8765')+'/tests/agent-portrait-fixture.html');
  const result=await page.evaluate(async()=>{
    const m=await import('/dist/agent-portrait.js'),host=document.querySelector('#fixture');
    const a={outfit:'hoodie',shirt:'#323c44',pants:'#6d6158',hairstyle:'curly',accessory:'glasses',hair:'#403b34',skin:'#d5a17d'};
    const canvasProto=HTMLCanvasElement.prototype,toDataURL=canvasProto.toDataURL,getContext=canvasProto.getContext;
    let captures=0,fail=false;const contexts=new Set();
    canvasProto.toDataURL=function(...args){captures++;if(fail){fail=false;throw new Error('Synthetic capture failure');}return toDataURL.apply(this,args);};
    canvasProto.getContext=function(...args){const context=getContext.apply(this,args);if(context&&args[0]==='webgl2')contexts.add(context);return context;};
    const put=value=>{host.innerHTML=`<div class="photo">${m.renderAgentPortrait(value)}</div>`;};
    try{
      // The old preview disappears before the deferred queue begins rendering.
      put({...a,shirt:'#ff0000'});const obsolete=host.querySelector('[data-agent-portrait]'),oldPromise=m.hydrateAgentPortraits(host);
      host.innerHTML=`<div class="photo">${m.renderAgentPortrait(a)}</div><div class="photo">${m.renderAgentPortrait(a,9)}</div>`;
      const current=await m.hydrateAgentPortraits(host);await oldPromise;
      const firstCaptures=captures,photos=[...host.querySelectorAll('img')],first=photos[0]?.src;
      const alphaCanvas=document.createElement('canvas');alphaCanvas.width=alphaCanvas.height=768;
      const ctx=alphaCanvas.getContext('2d');ctx.drawImage(photos[0],0,0);
      const dimensions=photos[0]&&[photos[0].naturalWidth,photos[0].naturalHeight];
      const alpha=ctx.getImageData(0,0,1,1).data[3];
      const circle=getComputedStyle(host.querySelector('.agent-portrait')).borderRadius;
      const releasedAfterFirst=[...contexts].every(context=>context.isContextLost());
      put(a);await m.hydrateAgentPortraits(host);const cachedCaptures=captures;
      // Mutating a placeholder while an image decode is pending cannot apply
      // its old photo. A new signature is required before hydration resumes.
      put(a);const stale=host.firstElementChild.firstElementChild,p=m.hydrateAgentPortraits(stale);
      stale.dataset.portraitSignature='replaced';await p;const stalePreserved=!!stale.querySelector('svg');
      put({...a,headwear:'beanie'});await m.hydrateAgentPortraits(host);const changed=host.querySelector('img')?.src!==first;
      fail=true;put({...a,beard:'full'});const failed=await m.hydrateAgentPortraits(host);
      const failureFallback=!!host.querySelector('svg');const afterFailure=captures;
      const retried=await m.hydrateAgentPortraits(host),retryCaptures=captures;
      const releasedAtEnd=[...contexts].every(context=>context.isContextLost());
      // Reuse the approved Steve appearance for optional visual inspection.
      put(a);await m.hydrateAgentPortraits(host);
      return {current,firstCaptures,cachedCaptures,coalesced:photos.length===2&&photos[0].src===photos[1].src,dimensions,alpha,circle,releasedAfterFirst,releasedAtEnd,obsoleteUntouched:!obsolete.querySelector('img'),stalePreserved,changed,failed,failureFallback,afterFailure,retried,retryCaptures,mountedCanvases:host.querySelectorAll('canvas').length};
    }finally{canvasProto.toDataURL=toDataURL;canvasProto.getContext=getContext;}
  });
  assert.deepEqual(result.current,[true,true]);assert.equal(result.firstCaptures,1,'same appearance coalesces; obsolete preview is skipped');
  assert(result.coalesced);assert.equal(result.cachedCaptures,1,'cache survives transient renderer disposal');
  assert.deepEqual(result.dimensions,[768,768]);assert.equal(result.alpha,0,'PNG keeps transparent background');assert.equal(result.circle,'50%');
  assert(result.releasedAfterFirst);assert(result.releasedAtEnd);assert(result.obsoleteUntouched);assert(result.stalePreserved);assert(result.changed);
  assert.deepEqual(result.failed,[false]);assert(result.failureFallback);assert.deepEqual(result.retried,[true]);assert.equal(result.retryCaptures,result.afterFailure+1);
  assert.equal(result.mountedCanvases,0);assert.deepEqual(errors,[]);
  if(process.env.DOERS_SCREENSHOT_PATH)await page.screenshot({path:process.env.DOERS_SCREENSHOT_PATH});
  console.log('PASS: static 768px PNG, alpha/circle, coalescing/cache, obsolete DOM, appearance changes, failure retry, released WebGL contexts');
}finally{await browser.close();}
