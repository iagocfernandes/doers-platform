import {test} from 'node:test';
import assert from 'node:assert/strict';
const {JSDOM}=await import(process.env.DOERS_UI_DOM_MODULE||'jsdom');
import {renderAgentPortrait,hydrateAgentPortraits} from '../dist/agent-portrait.js';
import {normalizeAgentAppearance} from '../dist/agent-appearance.js';

test('portrait markup normalizes hostile appearance and keeps a cropped SVG without WebGL',async()=>{
  const dom=new JSDOM('<main></main>'),host=dom.window.document.querySelector('main');
  try{
    const appearance={shirt:'"><img src=x onerror=alert(1)>',skin:'#ABCDEF',headwear:'cap',beard:'full'};
    host.innerHTML=renderAgentPortrait(appearance,3);
    const portrait=host.firstElementChild;
    assert.equal(host.querySelectorAll('img,script').length,0);
    assert.equal(portrait.querySelector('svg').getAttribute('viewBox'),'10 8 60 60');
    assert.deepEqual(JSON.parse(decodeURIComponent(portrait.dataset.agentPortrait)),normalizeAgentAppearance(appearance,3));
    assert.deepEqual(await hydrateAgentPortraits(host),[false]);
    assert.deepEqual(await hydrateAgentPortraits(portrait),[false],'includes root itself');
    assert(portrait.querySelector('svg'),'fallback remains mounted');
    assert.deepEqual(await hydrateAgentPortraits(null),[]);
    assert.deepEqual(await hydrateAgentPortraits(dom.window.document.createElement('div')),[]);
    // Failure is retryable; this does not attach permanent pending state to nodes.
    assert.deepEqual(await hydrateAgentPortraits(host),[false]);
  }finally{dom.window.close();}
});

test('complete appearances have the same portrait signature in every roster slot',()=>{
  const appearance=normalizeAgentAppearance({hairstyle:'mohawk',accessory:'headphones'},7);
  assert.equal(renderAgentPortrait(appearance,0),renderAgentPortrait(appearance,9));
  assert.notEqual(renderAgentPortrait({},0),renderAgentPortrait({},9),'missing colors resolve slot defaults first');
});

test('detached, malformed and mismatched placeholders remain unchanged',async()=>{
  const dom=new JSDOM('<main></main>'),host=dom.window.document.querySelector('main');
  try{
    host.innerHTML=renderAgentPortrait({});
    const detached=host.firstElementChild;detached.remove();
    assert.deepEqual(await hydrateAgentPortraits(detached),[false]);
    host.append(detached);detached.dataset.agentPortrait='%malformed';
    const before=host.innerHTML;
    assert.deepEqual(await hydrateAgentPortraits(host),[false]);
    assert.equal(host.innerHTML,before);
    host.innerHTML=renderAgentPortrait({});host.firstElementChild.dataset.portraitSignature='obsolete';
    assert.deepEqual(await hydrateAgentPortraits(host),[false]);
    assert.equal(host.querySelectorAll('svg').length,1);
  }finally{dom.window.close();}
});
