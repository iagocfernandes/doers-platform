import assert from 'node:assert/strict';
import * as THREE from '../dist/vendor/three.js';
import {createOfficeScene,createOfficeActor} from '../dist/office-3d-scene.js';
import {officeRoute,OFFICE_IDLE_STOPS} from '../dist/office-movement.js';
import {OFFICE_SLOTS,OFFICE_MEETING_SEATS} from '../dist/office-scene.js';

const scene=createOfficeScene(THREE),people=Array.from({length:10},(_,index)=>createOfficeActor(THREE,index));
const endpoints=[...OFFICE_SLOTS.map((_,i)=>`home:${i}`),...OFFICE_MEETING_SEATS.map((_,i)=>`seat:${i}`),...Object.entries(OFFICE_IDLE_STOPS).flatMap(([zone,stops])=>stops.map((_,i)=>`${zone}:${i}`))];
const segments=new Map();
for(const from of endpoints)for(const to of endpoints){const route=officeRoute(from,to);for(let i=1;i<route.length;i++){const a=route[i-1],b=route[i];segments.set([a.key,b.key].sort().join('|'),[a,b]);}}
let samples=0;
for(const [a,b] of segments.values()){
 const start=scene.mapPoint(a.x/100,a.y/100),end=scene.mapPoint(b.x/100,b.y/100);
 const steps=Math.max(1,Math.ceil(Math.hypot(start.x-end.x,start.z-end.z)/.03));
 for(let i=0;i<=steps;i++){
  const x=start.x+(end.x-start.x)*i/steps,z=start.z+(end.z-start.z)*i/steps;
  assert(x>=0&&x<=scene.bounds.width&&z>=0&&z<=scene.bounds.height,'a walking route stays inside the campus');
  for(const wall of scene.wallFootprints){const radius=.15;assert(!(x>wall.minX-radius&&x<wall.maxX+radius&&z>wall.minZ-radius&&z<wall.maxZ+radius),`route ${a.key} → ${b.key} clears ${wall.room}`);}
  samples++;
 }
}
const tree=new THREE.Scene();tree.add(scene.group);people.forEach((person,index)=>{const slot=OFFICE_SLOTS[index],p=scene.mapPoint(slot.x/100,slot.y/100);person.group.position.set(p.x,0,p.z);person.update({time:10,working:index===0,walking:index!==0,meeting:false,direction:Math.PI/2});tree.add(person.group);assert(new THREE.Box3().setFromObject(person.group).getSize(new THREE.Vector3()).y<1.6,'furniture expansion does not enlarge the people');});
assert(scene.focusBounds.minX>=0&&scene.focusBounds.maxX<=scene.bounds.width);
assert(scene.focusBounds.minZ>=0&&scene.focusBounds.maxZ<=scene.bounds.height);
scene.dispose();for(const person of people){person.dispose();person.dispose();}scene.dispose();
assert.equal(tree.children.length,0,'route cleanup releases the scene and every actor');
console.log(`PASS: campus + ten people; ${segments.size} walking segments/${samples} physical samples clear ${scene.wallFootprints.length} walls; independent interior bounds and idempotent disposal.`);
