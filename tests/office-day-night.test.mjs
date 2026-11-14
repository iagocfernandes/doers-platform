import { test } from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from '../dist/vendor/three.js';
import {
  OFFICE_TIME_KEY, normalizeOfficeHour, officeLocalHour, officeTimePeriod,
  sampleOfficeLighting, blendOfficeLighting, officeLightingDelta,
  readOfficeTimePreference, createOfficeTimeController,
} from '../dist/office-day-night.js';
import {createOfficeLighting} from '../dist/office-lighting.js';

const memory = () => {
  const map=new Map();
  return {getItem:key=>map.get(key)||null,setItem:(key,value)=>map.set(key,value)};
};
function clockHarness(storage=memory()) {
  const doc=new EventTarget();doc.hidden=false;
  let date=new Date('2026-11-14T10:30:00Z'),next=0;
  const timers=new Map(),events=[];
  const controller=createOfficeTimeController({storage,document:doc,now:()=>date,
    schedule:fn=>{timers.set(++next,fn);return next;},cancel:id=>timers.delete(id),
    onChange:value=>events.push(value)});
  return {storage,doc,timers,events,controller,date:value=>{date=value;},hide(value){doc.hidden=value;doc.dispatchEvent(new Event('visibilitychange'));},tick(){const fn=timers.values().next().value;fn?.();}};
}

test('Office hours and wrapping include midnight, negative and nonfinite input',()=>{
  assert.equal(officeLocalHour(new Date('2026-11-14T10:30:30Z')),7.5+30/3600);
  assert.equal(normalizeOfficeHour(24),0);assert.equal(normalizeOfficeHour(-1),23);
  assert.equal(normalizeOfficeHour(49),1);assert.equal(normalizeOfficeHour(NaN),12);
  assert.equal(normalizeOfficeHour(Infinity),12);
});

test('Morning/day/sunset/night have coherent light, warm interiors and changing sun',()=>{
  const morning=sampleOfficeLighting(7),day=sampleOfficeLighting(14),sunset=sampleOfficeLighting(18.5),night=sampleOfficeLighting(22);
  assert.deepEqual([7,14,18.5,22].map(officeTimePeriod),['Manhã','Dia','Entardecer','Noite']);
  assert(day.sunIntensity>morning.sunIntensity&&morning.sunIntensity>sunset.sunIntensity&&sunset.sunIntensity>night.sunIntensity);
  assert(night.ambient>=.8&&night.interior>sunset.interior&&sunset.interior>day.interior);
  assert(morning.sunX<0&&sunset.sunX>0);assert(day.sunY>sunset.sunY);
  assert(sunset.sun.r>sunset.sun.b);assert(night.background.b>night.background.r);
  for(let hour=-48;hour<=72;hour+=.0625){
    const state=sampleOfficeLighting(hour);
    for(const [key,value] of Object.entries(state)){
      if(typeof value==='number')assert(Number.isFinite(value),key);
      if(value?.isColor)assert([value.r,value.g,value.b].every(n=>Number.isFinite(n)&&n>=0&&n<=1),key);
    }
  }
});

test('Every keyframe and the midnight seam are continuous',()=>{
  for(const h of [0,5,7,10,14,17,18.5,20,24]){
    const a=sampleOfficeLighting(h-.00001),b=sampleOfficeLighting(h+.00001);
    for(const key of ['background','sky','ground','sun','fill']) assert(Math.abs(a[key].r-b[key].r)+Math.abs(a[key].g-b[key].g)+Math.abs(a[key].b-b[key].b)<.001);
    for(const key of ['ambient','sunIntensity','fillIntensity','interior','sunX','sunY','sunZ'])assert(Math.abs(a[key]-b[key])<.001,key);
  }
});

test('Manual transition eases, dt is bounded, negative dt cannot reverse, reduced motion snaps',()=>{
  const start=sampleOfficeLighting(14),target=sampleOfficeLighting(22);
  const next=blendOfficeLighting(start,target,.1);
  assert(next.interior>start.interior&&next.interior<target.interior);
  assert.equal(blendOfficeLighting(start,target,-3).interior,start.interior);
  assert.equal(officeLightingDelta(NaN),0);assert.equal(officeLightingDelta(-1),0);assert.equal(officeLightingDelta(10000),.25);
  let state=start;for(let i=0;i<30;i++)state=blendOfficeLighting(state,target,.1);
  assert(Math.abs(state.interior-target.interior)<.001);
  assert.equal(blendOfficeLighting(start,target,0,true).interior,target.interior);
  assert.equal(start.interior,0,'does not mutate current/target');
});

test('Default auto, modes, storage reload, invalid storage, and midnight use wall clock',()=>{
  const h=clockHarness();assert.equal(h.controller.snapshot().mode,'auto');assert.equal(h.controller.snapshot().hour,7.5);
  assert.equal(h.timers.size,1);
  h.controller.set('night');assert.equal(h.controller.snapshot().hour,22);assert.equal(h.timers.size,0);
  const reload=clockHarness(h.storage);assert.equal(reload.controller.snapshot().mode,'night');reload.controller.destroy();
  h.controller.set('day');assert.equal(h.controller.snapshot().hour,14);
  h.controller.set('preview',18.5);assert.equal(h.controller.snapshot().hour,18.5);
  h.controller.set('bogus',1);assert.equal(h.controller.snapshot().mode,'preview');
  h.controller.set('auto');h.date(new Date('2026-11-15T02:59:59Z'));h.tick();assert(h.controller.snapshot().hour>23.9);
  h.date(new Date('2026-11-15T03:00:00Z'));h.tick();assert.equal(h.controller.snapshot().hour,0);
  h.date(new Date('2026-11-15T02:58:00Z'));h.tick();assert(h.controller.snapshot().hour>23.9,'clock adjustment uses actual office wall time');
  h.controller.destroy();
  for(const raw of ['oops','null','{"version":3,"mode":"night","hour":2}','{"version":2,"mode":"preview","hour":"22"}','{"version":2,"mode":"preview","hour":99}']){
    const storage=memory();storage.setItem(OFFICE_TIME_KEY,raw);assert.equal(readOfficeTimePreference(storage).mode,'auto');
  }
  assert.equal(readOfficeTimePreference({getItem(){throw Error('blocked');}}).mode,'auto');
  const blocked=clockHarness({getItem(){throw Error();},setItem(){throw Error();}});blocked.controller.set('night');assert.equal(blocked.controller.snapshot().hour,22);blocked.controller.destroy();
});

test('Visibility pauses auto clock, resumes once, disposal removes listener/timer idempotently',()=>{
  const h=clockHarness();assert.equal(h.timers.size,1);
  h.hide(true);assert.equal(h.timers.size,0);
  h.date(new Date('2026-11-15T01:00:00Z'));h.hide(false);assert.equal(h.events.at(-1).hour,22);assert.equal(h.timers.size,1);
  h.hide(false);assert.equal(h.timers.size,1);
  const stale=h.timers.values().next().value;
  h.controller.destroy();h.controller.destroy();assert.equal(h.timers.size,0);
  const count=h.events.length;h.hide(false);h.controller.set('day');stale();assert.equal(h.events.length,count);assert.equal(h.timers.size,0);
});

function lightHarness(reduced=false) {
  const scene=new THREE.Scene(),ambient=new THREE.HemisphereLight(),sunlight=new THREE.DirectionalLight(),fill=new THREE.DirectionalLight();
  const renderer={shadowMap:{autoUpdate:true,needsUpdate:false}};
  const lighting=createOfficeLighting({scene,renderer,ambient,sunlight,fill,center:new THREE.Vector3(18,.7,15),mapPoint:(x,z)=>({x:x*1.45+6,z:z*1.45+4}),reducedMotion:()=>reduced});
  return {scene,ambient,sunlight,fill,renderer,lighting};
}

test('Real Three light objects get warm night lighting; legacy ambient does not override time mode',()=>{
  const h=lightHarness(true);h.lighting.setHour(22);h.lighting.update(0);
  const interiors=h.scene.children.filter(light=>light.isPointLight);
  assert.equal(interiors.length,3);assert(interiors.every(light=>light.intensity===34&&!light.castShadow&&light.color.r>light.color.b));
  assert.equal(h.ambient.intensity,.85);const nightPosition=h.sunlight.position.clone();
  h.lighting.setAmbient(true);h.lighting.update(100);assert(h.ambient.intensity>.85);assert(h.sunlight.intensity<.08);
  h.lighting.setAmbient(false);h.lighting.setHour(7);h.lighting.update(200);assert(!nightPosition.equals(h.sunlight.position));
  let disposed=0;interiors.forEach(light=>light.addEventListener('dispose',()=>disposed++));
  h.lighting.destroy();h.lighting.destroy();assert.equal(disposed,3);assert.equal(h.scene.children.length,0);assert.equal(h.scene.background,null);
});

test('Lighting update and shadow refresh are bounded; negative frame time and resume stay finite',()=>{
  const h=lightHarness();let shadows=0;
  h.lighting.setHour(22);
  for(let ms=0;ms<=2000;ms+=10){h.lighting.update(ms);if(h.renderer.shadowMap.needsUpdate){shadows++;h.renderer.shadowMap.needsUpdate=false;}}
  assert.equal(shadows,5);assert.equal(h.renderer.shadowMap.autoUpdate,false);
  const before=h.ambient.intensity;h.lighting.setHour(14);h.lighting.update(-100);assert.equal(h.ambient.intensity,before);
  h.lighting.resume();h.lighting.update(99999999);assert(Number.isFinite(h.ambient.intensity));
  h.lighting.destroy();
});
