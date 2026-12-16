import assert from 'node:assert/strict';
import * as THREE from '../dist/vendor/three.js';
import { officeCameraFrame, officePickTarget } from '../dist/office-3d.js';
import { createOfficeScene } from '../dist/office-3d-scene.js';

// Verify the actual projection, including narrow mobile and short desktop stages.
// Every floor/wall corner must stay inside the space reserved for the UI at fit.
let scenarios=0;
for (const [minX,maxX,minZ,maxZ,maxY] of [[0,16,0,10,2.2],[0,23.2,0,14.5,2.2],[0,36,0,30,3.2],[6,29.2,4,18.5,2.2]]) {
const center = new THREE.Vector3((minX+maxX)/2, .7, (minZ+maxZ)/2);
const corners=[];
for (const x of [minX,maxX]) for (const z of [minZ,maxZ]) for (const y of [-.2,maxY]) corners.push(new THREE.Vector3(x,y,z));
for (const [width,height] of [[1280,720],[900,420],[390,520],[320,300],[1600,240],[240,800]]) {
  for (const offset of [[16,17.6,17],[-16,17.3,17],[0,25.3,2]]) {
    const position=center.clone().add(new THREE.Vector3(...offset));
    const camera=new THREE.OrthographicCamera(-1,1,1,-1,.1,120);
    camera.position.copy(position);camera.lookAt(center);camera.updateMatrixWorld();
    const inverseRotation=camera.quaternion.clone().invert();
    const local=corners.map(point=>point.clone().sub(center).applyQuaternion(inverseRotation));
    const frame=officeCameraFrame(width,height,local);
    assert.ok(Object.values(frame).every(Number.isFinite),'finite frustum');
    Object.assign(camera,frame);camera.updateProjectionMatrix();
    for(const corner of corners){
      const p=corner.clone().project(camera),x=(p.x+1)*width/2,y=(1-p.y)*height/2;
      assert.ok(x>=Math.min(28,width*.08)-.001&&x<=width-Math.min(28,width*.08)+.001,`horizontal fit at ${width}×${height}: ${x}`);
      assert.ok(y>=Math.min(80,height*.2)-.001&&y<=height-Math.min(100,height*.25)+.001,`vertical fit at ${width}×${height}: ${y}`);
      assert.ok(p.z>-1&&p.z<1,'visible within near/far planes');
    }
    // Zoom-in remains centered and changes the projected span proportionally.
    const before=corners.map(p=>p.clone().project(camera));
    camera.zoom=1.2;camera.updateProjectionMatrix();
    const after=corners.map(p=>p.clone().project(camera));
    const span=points=>Math.max(...points.map(p=>p.x))-Math.min(...points.map(p=>p.x));
    assert.ok(Math.abs(span(after)/span(before)-1.2)<1e-9,'orthographic zoom ratio');
    scenarios++;
  }
}
}
const collapsed=officeCameraFrame(0,0,[{x:0,y:0}]);
assert.ok(Object.values(collapsed).every(Number.isFinite),'collapsed stage remains finite');
assert.ok(collapsed.right>collapsed.left&&collapsed.top>collapsed.bottom,'collapsed stage has nonzero projection');
// Real Three intersections: glass in front of an actor must preserve model selection.
const geometry=new THREE.BoxGeometry(1,1,.1);
const glassMaterial=new THREE.MeshBasicMaterial({transparent:true,opacity:.18});
const solidMaterial=new THREE.MeshBasicMaterial();
const glass=new THREE.InstancedMesh(geometry,glassMaterial,1);
glass.setMatrixAt(0,new THREE.Matrix4().makeTranslation(0,0,2));glass.userData.zone='meeting';
const actorGroup=new THREE.Group();actorGroup.userData.agentId='test-person';
const actor=new THREE.Mesh(geometry,solidMaterial);actorGroup.add(actor);
glass.updateMatrixWorld();actorGroup.updateMatrixWorld();
const raycaster=new THREE.Raycaster(new THREE.Vector3(0,0,5),new THREE.Vector3(0,0,-1));
const hits=()=>raycaster.intersectObjects([glass,actorGroup],true);
assert.deepEqual(officePickTarget(hits()),{agentId:'test-person'},'low-opacity instanced glass passes through its zone');
glassMaterial.transparent=false;
assert.deepEqual(officePickTarget(hits()),{zone:'meeting'},'opaque zone remains interactive');
glass.userData.pickThrough=true;
assert.deepEqual(officePickTarget(hits()),{agentId:'test-person'},'explicit glass marker passes through');
glass.userData.pickThrough=false;delete glass.userData.zone;
assert.equal(officePickTarget(hits()),null,'opaque partition blocks selection behind it');
const wallParent=new THREE.Group();wallParent.userData.pickThrough=true;wallParent.add(glass);wallParent.updateMatrixWorld();
assert.deepEqual(officePickTarget(hits()),{agentId:'test-person'},'ancestor glass marker passes through');
// Exercise the physical scene, not just synthetic tags: a resource owns only its
// board/bookcase batches, while intervening solids and glass retain their behavior.
const office=createOfficeScene(THREE);office.group.updateMatrixWorld(true);
for (const [x,y,z,resource] of [[7.55,.89,.9,'work'],[13.7,.7,5.2,'processes']]) {
  const p=office.mapPoint(x,z), origin=new THREE.Vector3(p.x,y,p.z);
  const ray=new THREE.Raycaster(origin,new THREE.Vector3(0,0,-1),0,2);
  const sceneHits=()=>ray.intersectObject(office.group,true);
  assert.deepEqual(officePickTarget(sceneHits()),{resource},`${resource} physical object is selectable`);
  const blocker=new THREE.Mesh(new THREE.BoxGeometry(.2,.2,.1),new THREE.MeshBasicMaterial());
  blocker.position.copy(origin).add(new THREE.Vector3(0,0,-.1));blocker.updateMatrixWorld();
  const combined=()=>[...sceneHits(),...ray.intersectObject(blocker)].sort((a,b)=>a.distance-b.distance);
  assert.equal(officePickTarget(combined()),null,`${resource} is blocked by solid geometry`);
  blocker.userData.pickThrough=true;
  assert.deepEqual(officePickTarget(combined()),{resource},`${resource} remains selectable through glass`);
  blocker.geometry.dispose();blocker.material.dispose();
}
for(const [x,z,steve] of [[2.4,3.15,true],[5.1,3.45,false]]){
  const desk=office.mapPoint(x,z);
  const ray=new THREE.Raycaster(new THREE.Vector3(desk.x,1,desk.z-.9),new THREE.Vector3(0,0,-1),0,1);
  const monitor=ray.intersectObject(office.group,true);
  assert.equal(officePickTarget(monitor),null,'a disabled computer is ordinary furniture');
  assert.deepEqual(officePickTarget(monitor,true),steve?{resource:'computer'}:null,'only Steve’s monitor opens the screen');
}
const tagged=[];office.group.traverse(object=>{if(object.userData.resource)tagged.push(object.userData.resource);});
assert.deepEqual([...new Set(tagged)].sort(),['computer','processes','work'],'only supported resource targets are tagged');
office.dispose();
glass.dispose();geometry.dispose();glassMaterial.dispose();solidMaterial.dispose();
console.log(`Office 3D: ${scenarios} camera scenarios and resource/glass-picking checks passed.`);
