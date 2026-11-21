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
// The desk and chair are human-sized offsets from a spread furniture anchor.
assert.equal(scene.workSeats.length,10);
const deskAnchors=[[2.4,3.15],[5.1,3.45],[7.5,3.45],[9.9,3.45],[2.2,5.9],[5.1,6.1],[7.5,6.1],[9.9,6.1],[6.2,8.55],[9.9,8.55]];
for(let i=0;i<people.length;i++){
 const person=people[i],seat=scene.workSeats[i],anchor=scene.mapPoint(...deskAnchors[i]);
 assert.equal(seat.x,anchor.x);assert(Math.abs(seat.z-(anchor.z-.25))<1e-9);
 person.group.position.set(seat.x,seat.y,seat.z);person.update({seated:true,working:true,time:0});person.group.updateMatrixWorld(true);
 const world=name=>person.group.getObjectByName(name).getWorldPosition(new THREE.Vector3());
 for(const side of ['left','right']){
  const hip=world(`avatar-${side}-leg`),knee=world(`avatar-knee-${side}`),foot=world(`avatar-foot-${side}`),hand=world(`avatar-hand-${side}`);
  assert(Math.abs(hip.y-seat.seatHeight)<.03&&Math.abs(hip.z-seat.z)<.23,'hips align with chair cushion');
  assert(knee.z<hip.z-.15&&Math.abs(knee.y-hip.y)<.01,'thigh reaches forward to a bent knee');
  assert(Math.abs(foot.y-.045)<.002&&foot.z>seat.keyboard.z+.25,'foot rests on floor under desk');
  assert(Math.abs(hand.y-seat.keyboard.y)<.03&&Math.abs(hand.z-seat.keyboard.z)<.16,'hands reach keyboard height and depth');
 }
 assert(new THREE.Box3().setFromObject(person.group).getSize(new THREE.Vector3()).y<1.6);
 person.update({seated:true,working:false,time:1});const restingArm=person.group.getObjectByName('avatar-left-arm').rotation.x;person.update({seated:true,working:false,time:2});assert.equal(person.group.getObjectByName('avatar-left-arm').rotation.x,restingArm,'waiting hands stay still');person.update({seated:true,working:true,time:2});assert.notEqual(person.group.getObjectByName('avatar-left-arm').rotation.x,restingArm,'typing requires active work');
 person.update({seated:true,working:true,walking:true,time:0,direction:Math.PI/2});
 assert.equal(person.group.rotation.y,Math.PI*1.5,'walking heading overrides seated heading');
 assert.equal(person.group.getObjectByName('avatar-knee-left').rotation.x,0,'walking clears bent knees');
 assert.equal(person.group.getObjectByName('avatar-elbow-left').rotation.x,0,'walking clears bent elbows');
 assert.equal(person.group.getObjectByName('avatar-left-arm').scale.y,1,'walking restores arm length');
 assert.equal(person.group.children[0].position.z,0,'walking restores body origin');
 person.update({seated:true,working:true,direction:Math.PI/2});assert.equal(person.group.rotation.y,0,'seated direction faces desk');
}
assert(scene.focusBounds.minX>=0&&scene.focusBounds.maxX<=scene.bounds.width);
assert(scene.focusBounds.minZ>=0&&scene.focusBounds.maxZ<=scene.bounds.height);

// Use the portrait camera on the same actors that sit and walk in the office.
const portrait=new THREE.PerspectiveCamera(30,1,.01,20);
portrait.position.set(.46,1.25,-1.36);
portrait.lookAt(0,1.035,0);
portrait.updateMatrixWorld(true);
const fullBody=new THREE.PerspectiveCamera(32,1,.01,20);
fullBody.position.set(.58,1.12,-2.6);
fullBody.lookAt(0,.65,0);
fullBody.updateMatrixWorld(true);
const ray=new THREE.Raycaster();
function visibleFeature(actor,prefix,camera=portrait){
 const features=[];
 actor.group.traverse(mesh=>{if(mesh.isMesh&&mesh.name.startsWith(prefix))features.push(mesh);});
 return features.some(mesh=>{
  mesh.geometry.computeBoundingBox();
  const box=mesh.geometry.boundingBox;
  return [-.3,0,.3].some(dx=>[-.3,0,.3].some(dy=>{
   // Sample around the center as the center of a hoop is intentionally empty.
   const point=box.getCenter(new THREE.Vector3()),size=box.getSize(new THREE.Vector3());
   point.x+=dx*size.x;point.y+=dy*size.y;
   point.applyMatrix4(mesh.matrixWorld).project(camera);
   if(Math.abs(point.x)>=1||Math.abs(point.y)>=1)return false;
   ray.setFromCamera({x:point.x,y:point.y},camera);
   return ray.intersectObject(actor.group,true)[0]?.object.name.startsWith(prefix);
  }));
 });
}
const variants=[
 {gender:'feminine',outfit:'dress',hairstyle:'bun',makeup:'lipstick',jewelry:'hoops',detail:'avatar-outfit-dress-neckline'},
 {gender:'classic',outfit:'blazer',hairstyle:'braids',makeup:'eyeliner',jewelry:'studs',detail:'avatar-outfit-blazer-lapel'},
 {gender:'classic',outfit:'cardigan',hairstyle:'waves',makeup:'blush',jewelry:'necklace',detail:'avatar-outfit-cardigan-placket'},
 {gender:'feminine',outfit:'skirt',hairstyle:'braids',makeup:'blush',jewelry:'studs',detail:'avatar-outfit-skirt-collar'},
 {gender:'classic',outfit:'scrubs',hairstyle:'bun',makeup:'eyeliner',jewelry:'necklace',detail:'avatar-outfit-scrubs-vneck'},
];
for(const {detail,...appearance} of variants){
 const actor=createOfficeActor(THREE,0,{...appearance,accessory:'none',shirt:'#728477',pants:'#445b75'});
 const {group}=actor;
 tree.add(group);
 group.updateMatrixWorld(true);
 const object=name=>group.getObjectByName(name);
 const world=name=>object(name).getWorldPosition(new THREE.Vector3());
 const torso=object('avatar-torso');
 assert.equal(torso.material.color.getHexString(),'728477','new wardrobe keeps the configured top color');
 assert(visibleFeature(actor,`avatar-makeup-${appearance.makeup}`),`${appearance.makeup} is visible in the portrait crop`);
 const jewelry=appearance.jewelry==='necklace'?'avatar-necklace':`avatar-earring-${appearance.jewelry}`;
 assert(visibleFeature(actor,jewelry),`${appearance.jewelry} is visible in the portrait crop`);
 assert(visibleFeature(actor,detail),`${appearance.outfit} detail is visible in the portrait crop`);
 const seat=scene.workSeats[0];
 group.position.set(seat.x,seat.y,seat.z);
 actor.update({seated:true,working:true});
 group.updateMatrixWorld(true);
 for(const side of ['left','right']){
  const foot=world(`avatar-foot-${side}`),hand=world(`avatar-hand-${side}`);
  assert(Math.abs(foot.y-.045)<.002,'new styles keep seated feet planted');
  assert(Math.abs(hand.y-seat.keyboard.y)<.03&&Math.abs(hand.z-seat.keyboard.z)<.16,'new styles reach the keyboard');
 }
 if(['dress','skirt'].includes(appearance.outfit)){
  assert(object(`avatar-outfit-${appearance.outfit}-drape`),'seated fabric drapes over the lap');
  assert.equal(object(`avatar-outfit-${appearance.outfit}-flare`),undefined,'standing fabric clears the chair');
  actor.update({walking:true,seated:true,time:1});
  assert(object(`avatar-outfit-${appearance.outfit}-flare`),'walking restores the flared hem');
  assert.equal(object(`avatar-outfit-${appearance.outfit}-drape`),undefined,'walking clears the seated drape');
 }
 actor.dispose();
}

const [classic,feminine,masculine,neutral]=['classic','feminine','masculine','neutral'].map(gender=>createOfficeActor(THREE,0,{gender}));
const head=actor=>actor.group.getObjectByName('avatar-head').geometry;
const torso=actor=>actor.group.getObjectByName('avatar-torso');
assert(torso(feminine).scale.x<torso(classic).scale.x,'the original and feminine models have distinct silhouettes');
assert.notEqual(head(classic),head(feminine),'the two models have differently sculpted faces');
for(const legacy of [masculine,neutral])assert.equal(head(legacy),head(classic),'saved alternate models fall back to the original');
for(const actor of [classic,feminine,masculine,neutral])actor.dispose();

const clothing=[
 {outfit:'streetwear',part:'print',sleeves:'short',arm_accessory:'watch',bottom:'jeans',footwear:'sneakers'},
 {outfit:'sport',part:'stripe',sleeves:'sleeveless',arm_accessory:'bracelet',bottom:'shorts',footwear:'high_tops'},
 {outfit:'denim',part:'pocket',sleeves:'long',arm_accessory:'tattoo',bottom:'cargo',footwear:'boots'},
 {outfit:'linen',part:'collar',sleeves:'rolled',arm_accessory:'tattoo',bottom:'chinos',footwear:'loafers'},
 {outfit:'turtleneck',part:'collar',sleeves:'original',arm_accessory:'none',bottom:'leggings',footwear:'original'},
 {outfit:'blouse',part:'bow',gender:'feminine',sleeves:'original',arm_accessory:'watch',bottom:'chinos',footwear:'loafers'},
 {outfit:'knit',part:'stitch',sleeves:'original',arm_accessory:'bracelet',bottom:'jeans',footwear:'boots'},
];
const bottomDetails={jeans:'seam',shorts:'cuff',cargo:'flap',chinos:'crease',leggings:'panel'};
const shoeDetails={original:'',sneakers:'-lace',high_tops:'-ankle',boots:'-ankle',loafers:'-strap'};
for(const {part,...appearance} of clothing){
 const actor=createOfficeActor(THREE,0,{...appearance,accessory:'none',shirt:'#728477',pants:'#445b75',shoe_color:'#865b50'});
 const {group}=actor;
 group.updateMatrixWorld(true);
 assert(visibleFeature(actor,`avatar-outfit-${appearance.outfit}-${part}`,fullBody),`${appearance.outfit} has recognizable front detail`);
 assert(visibleFeature(actor,`avatar-bottom-${appearance.bottom}-${bottomDetails[appearance.bottom]}`,fullBody),`${appearance.bottom} has recognizable front detail`);
 assert(visibleFeature(actor,`avatar-shoe-${appearance.footwear}${shoeDetails[appearance.footwear]}`,fullBody),`${appearance.footwear} is recognizable in the full-body preview`);
 const upper=group.getObjectByName(appearance.footwear==='original'?'avatar-shoe-original':`avatar-shoe-${appearance.footwear}-upper`);
 assert.equal(upper.material.color.getHexString(),'865b50','every footwear style uses the selected color');
 if(appearance.sleeves!=='original')assert(visibleFeature(actor,`avatar-sleeves-${appearance.sleeves}`,fullBody),`${appearance.sleeves} sleeves are visible`);
 if(appearance.arm_accessory!=='none')assert(visibleFeature(actor,`avatar-arm-${appearance.arm_accessory}`,fullBody),`${appearance.arm_accessory} stays visible with ${appearance.sleeves} sleeves`);
 for(const update of [{seated:true,working:true},{walking:true,time:.3},{}]){
  actor.update(update);
  group.updateMatrixWorld(true);
  for(const side of ['left','right']){
   const foot=group.getObjectByName(`avatar-foot-${side}`);
   assert.equal(foot.parent.name,`avatar-knee-${side}`,'shoes follow the knee in motion');
   const shoeBounds=new THREE.Box3().setFromObject(foot);
   if(!update.walking)assert(Math.abs(shoeBounds.min.y)<1e-6,'shoe soles contact the floor in both stationary poses');
  }
 }
 actor.dispose();
}

scene.dispose();for(const person of people){person.dispose();person.dispose();}scene.dispose();
assert.equal(tree.children.length,0,'route cleanup releases the scene and every actor');
console.log(`PASS: campus + ten people; ${segments.size} walking segments/${samples} physical samples clear ${scene.wallFootprints.length} walls; wardrobe renders in portraits and full-body previews, at desks, and on walking actors.`);
