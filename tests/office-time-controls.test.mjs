import {test} from 'node:test';
import assert from 'node:assert/strict';
import {mountOfficeTimeControls} from '../dist/office-time-controls.js';
import * as pure from '../dist/office-time-controller.js';
import * as legacy from '../dist/office-day-night.js';

function environment(run, {mode='night',version=2,blocked=false}={}) {
  const saved=new Map(),keys=['document','window','setTimeout','clearTimeout','Date'];
  for(const key of keys)saved.set(key,Object.getOwnPropertyDescriptor(globalThis,key));
  const RealDate=Date;let wall=RealDate.parse('2026-11-14T10:30:00Z'),reads=0,writes=0,next=0;
  const timers=new Map(),listeners=new Set(),doc=new EventTarget();doc.hidden=false;
  const add=doc.addEventListener.bind(doc),remove=doc.removeEventListener.bind(doc);
  doc.addEventListener=(type,fn)=>{listeners.add(fn);add(type,fn);};
  doc.removeEventListener=(type,fn)=>{listeners.delete(fn);remove(type,fn);};
  doc.createElement=()=>{throw Error('Lighting must not create any DOM');};
  const storage={getItem(){reads++;if(blocked)throw Error('storage blocked');return JSON.stringify({version,mode,hour:18.5});},setItem(){writes++;}};
  Object.defineProperty(globalThis,'document',{configurable:true,value:doc});
  Object.defineProperty(globalThis,'window',{configurable:true,value:{localStorage:storage}});
  Object.defineProperty(globalThis,'Date',{configurable:true,value:class extends RealDate{constructor(...args){super(...(args.length?args:[wall]));}static now(){return wall;}}});
  Object.defineProperty(globalThis,'setTimeout',{configurable:true,value:(fn,ms)=>{const id=++next;timers.set(id,{fn,ms});return id;}});
  Object.defineProperty(globalThis,'clearTimeout',{configurable:true,value:id=>timers.delete(id)});
  const surface={append(){throw Error('Lighting must not append a panel');}};
  try{run({surface,doc,timers,listeners,storageAccess:()=>({reads,writes}),setWall:iso=>wall=RealDate.parse(iso)});}
  finally{for(const [key,descriptor] of saved){if(descriptor)Object.defineProperty(globalThis,key,descriptor);else delete globalThis[key];}}
}
for(const version of [1,2])for(const mode of ['day','night','preview'])test(`automatic Brasília ignores v${version} ${mode} preference without reading storage`,()=>{
  environment(({surface,timers,storageAccess})=>{
    const states=[],clock=mountOfficeTimeControls(surface,{onChange:s=>states.push(s)});
    try{
      assert.equal(clock.snapshot().mode,'auto');assert.equal(clock.snapshot().hour,7.5);
      assert.equal(states.length,1);assert.equal(states[0].hour,7.5);
      assert.deepEqual(storageAccess(),{reads:0,writes:0});assert.equal(timers.size,1);
      assert.equal('set' in clock,false);clock.setAvailable(false);clock.setAvailable(true);
      assert.equal(clock.snapshot().mode,'auto');
    }finally{clock.destroy();assert.equal(timers.size,0);}
  },{version,mode});
});
test('automatic clock samples Brasília again after visibility and its 30-second tick',()=>{
  environment(({surface,doc,timers,listeners,setWall})=>{
    const states=[],clock=mountOfficeTimeControls(surface,{onChange:s=>states.push(s)});
    try{
      doc.hidden=true;doc.dispatchEvent(new Event('visibilitychange'));assert.equal(timers.size,0);
      setWall('2026-11-15T01:15:00Z');doc.hidden=false;doc.dispatchEvent(new Event('visibilitychange'));
      assert.equal(states.at(-1).hour,22.25);assert.equal(states.at(-1).mode,'auto');assert.equal(timers.size,1);
      setWall('2026-11-15T03:00:00Z');const [id,timer]=[...timers][0];assert.equal(timer.ms,30000);timers.delete(id);timer.fn();
      assert.equal(states.at(-1).hour,0);assert.equal(timers.size,1);
    }finally{clock.destroy();clock.destroy();assert.equal(timers.size,0);assert.equal(listeners.size,0);}
  });
});
test('blocked storage does not affect automatic mode or create controls',()=>{
  environment(({surface,storageAccess})=>{
    const clock=mountOfficeTimeControls(surface);
    try{assert.equal(clock.snapshot().mode,'auto');assert.deepEqual(storageAccess(),{reads:0,writes:0});}
    finally{clock.destroy();}
  },{blocked:true});
});
test('original lighting exports keep the pure controller API',()=>{
  for(const key of Object.keys(pure))assert.equal(legacy[key],pure[key],key);
  assert.equal(typeof legacy.sampleOfficeLighting,'function');
});
