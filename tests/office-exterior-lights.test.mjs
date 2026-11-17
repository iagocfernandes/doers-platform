import {test} from 'node:test';
import assert from 'node:assert/strict';
import * as THREE from '../dist/vendor/three.js';
import {createOfficeScene} from '../dist/office-3d-scene.js';
import {createOfficeLighting} from '../dist/office-lighting.js';

function harness(reduced=true) {
  const office=createOfficeScene(THREE),scene=new THREE.Scene();scene.add(office.group);
  const renderer={shadowMap:{autoUpdate:true,needsUpdate:false}};
  const lighting=createOfficeLighting({scene,renderer,ambient:new THREE.HemisphereLight(),sunlight:new THREE.DirectionalLight(),fill:new THREE.DirectionalLight(),center:new THREE.Vector3(18,.7,15),mapPoint:office.mapPoint,reducedMotion:()=>reduced,exterior:office.exteriorLighting});
  const lights=scene.children.filter(o=>o.name.startsWith('office-exterior-'));
  return {office,scene,renderer,lighting,lights,destroy(){lighting.destroy();office.dispose();}};
}

test('Seven localized exterior lights align with physical diffusers and add no shadow maps',()=>{
  const h=harness();
  assert.equal(h.lights.length,7);
  assert.equal(h.scene.children.filter(o=>o.isPointLight).length,10);
  const batches=[];h.office.group.updateMatrixWorld(true);
  h.office.group.traverse(o=>{if(o.material===h.office.exteriorLighting.material)batches.push(o);});
  assert.equal(batches.reduce((n,b)=>n+b.count,0),7,'one visible diffuser per light');
  for(const light of h.lights){
    assert.equal(light.castShadow,false);assert.equal(light.decay,2);
    assert(light.distance<=7.5&&light.distance>0);
    assert(light.position.z>=20,'exterior points stay outside building');
    const aligned=batches.some(batch=>Array.from({length:batch.count},(_,i)=>{
      const matrix=new THREE.Matrix4();batch.getMatrixAt(i,matrix);
      const p=new THREE.Vector3().setFromMatrixPosition(matrix).applyMatrix4(batch.matrixWorld);
      return p.distanceTo(light.position)<1e-5;
    }).some(Boolean));
    assert(aligned,`${light.name} has a physical diffuser`);
  }
  h.destroy();
});

test('Day is off, dusk is intermediate, midnight is warm; reduced motion applies directly',()=>{
  const h=harness();h.lighting.setHour(14);h.lighting.update(0);
  assert(h.lights.every(l=>l.intensity===0));assert.equal(h.office.exteriorLighting.material.emissiveIntensity,0);
  h.lighting.setHour(18.5);h.lighting.update(100);const dusk=h.lights.map(l=>l.intensity);
  assert(h.office.exteriorLighting.material.emissiveIntensity>0);
  h.lighting.setHour(0);h.lighting.update(200);
  h.lights.forEach((l,i)=>{assert(dusk[i]>0&&dusk[i]<l.intensity);assert(l.color.r>l.color.b);});
  const night=h.lights.map(l=>l.intensity);
  h.lighting.setHour(24);h.lighting.update(300);assert.deepEqual(h.lights.map(l=>l.intensity),night);
  h.lighting.setHour(10);h.lighting.update(400);assert(h.lights.every(l=>l.intensity===0));h.destroy();
});

test('Exterior transitions share the bounded clock and do not leak material state across campuses',()=>{
  const h=harness(false),other=harness();h.lighting.setHour(14);h.lighting.update(0);
  h.lighting.setHour(0);h.lighting.update(100);const first=h.lights[0].intensity;
  assert(first>0&&first<4);h.lighting.update(110);assert.equal(h.lights[0].intensity,first,'same 10Hz update budget');
  for(let t=200;t<=3000;t+=100)h.lighting.update(t);
  assert(Math.abs(h.lights[0].intensity-4)<.001);
  assert.equal(other.office.exteriorLighting.material.emissiveIntensity,0);
  assert.notEqual(h.office.exteriorLighting.material,other.office.exteriorLighting.material);
  h.renderer.shadowMap.needsUpdate=false;h.lighting.update(3100);assert.equal(h.renderer.shadowMap.needsUpdate,false);
  h.lighting.setHour(14);h.lighting.resume();h.lighting.update(900000);
  assert(h.lights.every(l=>Number.isFinite(l.intensity)));
  let lightsDisposed=0,materialDisposed=0;
  h.lights.forEach(l=>l.addEventListener('dispose',()=>lightsDisposed++));
  h.office.exteriorLighting.material.addEventListener('dispose',()=>materialDisposed++);
  h.destroy();h.destroy();assert.equal(lightsDisposed,7);assert.equal(materialDisposed,1);
  assert.equal(h.scene.children.length,0);other.destroy();
});
