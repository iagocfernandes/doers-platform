// Verify that rendering a projected label never corrupts the walking coordinates.
import assert from 'node:assert/strict';
import {createOfficeMovement} from '../dist/office-movement.js';
const {JSDOM}=await import(process.env.DOERS_UI_DOM_MODULE||'jsdom');
const dom=new JSDOM('<div class="ol3d-mode"><button></button></div>');
const host=dom.window.document.querySelector('div'),node=host.querySelector('button');
let time=0,next=0;const frames=new Map(),timers=new Map();
const movement=createOfficeMovement({visibility:null,now:()=>time,
 requestFrame:fn=>{frames.set(++next,fn);return next;},cancelFrame:id=>frames.delete(id),
 setTimer:(fn,delay)=>{timers.set(++next,{fn,at:time+delay});return next;},clearTimer:id=>timers.delete(id)});
node.style.left='400px';node.style.top='250px';
movement.set('person',node,0,'idle');
const start={x:node.dataset.officeX,y:node.dataset.officeY};
movement.set('person',node,0,'home:0');
for(let i=0;i<40;i++){time+=16;const list=[...frames];frames.clear();for(const [,fn]of list)fn(time);}
assert.notDeepEqual({x:node.dataset.officeX,y:node.dataset.officeY},start,'walking updates world coordinates');
assert.equal(node.style.left,'400px','the projection retains ownership of the visible x coordinate');
assert.equal(node.style.top,'250px','the projection retains ownership of the visible y coordinate');
host.classList.remove('ol3d-mode');
for(let i=0;i<2;i++){time+=16;const list=[...frames];frames.clear();for(const [,fn]of list)fn(time);}
assert.ok(Math.abs(parseFloat(node.style.left)-Number(node.dataset.officeX))<1e-8,'2D reads the same continuous world position');
assert.ok(Math.abs(parseFloat(node.style.top)-Number(node.dataset.officeY))<1e-8,'CSS serialization preserves the continuous y position');
movement.destroy();assert.equal(frames.size,0);assert.equal(timers.size,0);
console.log('PASS: shared walking coordinates survive 3D projection and 2D restoration without label jitter.');
