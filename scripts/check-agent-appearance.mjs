import assert from 'node:assert/strict';
import * as THREE from '../dist/vendor/three.js';
import {defaultAgentAppearance,normalizeAgentAppearance,renderAgentAppearancePreview,randomAgentAppearance,APPEARANCE_OUTFITS,APPEARANCE_OPTIONS,LEGACY_APPEARANCE_OPTIONS} from '../dist/agent-appearance.js';
import {createOfficeActor,createOfficeScene} from '../dist/office-3d-scene.js';

assert.equal(defaultAgentAppearance(0).accessory,'glasses');
assert.deepEqual(defaultAgentAppearance(11),defaultAgentAppearance(1));
const custom={...defaultAgentAppearance(0),skin:'#112233',hair:'#445566',shirt:'#778899',pants:'#aabbcc',hairstyle:'bald',accessory:'none'};
assert.deepEqual(normalizeAgentAppearance(custom,0),custom);
assert.deepEqual(normalizeAgentAppearance({skin:'#fff',hair:'red',shirt:'#12345678',pants:'<script>',hairstyle:'x',accessory:'x'},0),defaultAgentAppearance(0));
assert(!renderAgentAppearancePreview({skin:'<script>'}).includes('<script>'));
assert(renderAgentAppearancePreview(custom).includes('#778899'));
assert.equal(renderAgentAppearancePreview(custom),renderAgentAppearancePreview(custom,0,{seated:false}),'default preview stays unchanged');
const seatedPreview=renderAgentAppearancePreview(custom,0,{seated:true});
assert.notEqual(seatedPreview,renderAgentAppearancePreview(custom));
assert(seatedPreview.includes('M25 72h15v9')&&seatedPreview.includes('M18 89h13v5'),'seated preview has bent legs and shoes');
assert(seatedPreview.includes('M30 64h7v6'),'seated preview has hands extended forward');
for(const [key,values] of Object.entries(APPEARANCE_OPTIONS)){
  assert.equal(new Set(values.map(value=>renderAgentAppearancePreview({...custom,[key]:value},0,{seated:true}))).size,values.length,`seated preview preserves ${key}`);
}

assert.deepEqual(APPEARANCE_OUTFITS,['casual','suit','hoodie','polo','jacket','vest','overalls','dress','blazer','cardigan','skirt','scrubs','streetwear','sport','denim','linen','turtleneck','blouse','knit']);
const {headwear,beard,gender,makeup,jewelry,sleeves,arm_accessory,bottom,footwear,shoe_color,...legacy}=custom;
assert.deepEqual(normalizeAgentAppearance(legacy),custom,'legacy appearances gain the original avatar and empty adornments');
assert.deepEqual([sleeves,arm_accessory,bottom,footwear,shoe_color],['original','none','original','original','#454744']);
for(const alias of ['masculine','neutral']){
  const saved={...custom,gender:alias,outfit:'dress',makeup:'lipstick',beard:'full'};
  assert.deepEqual(normalizeAgentAppearance(saved),{...saved,gender:'classic'},'legacy aliases preserve worn clothing and face details');
  assert.equal(renderAgentAppearancePreview(saved),renderAgentAppearancePreview({...saved,gender:'classic'}));
}
assert.deepEqual(normalizeAgentAppearance({...custom,gender:'invalid',makeup:'<style>',jewelry:'invalid'}),custom);
assert.equal(normalizeAgentAppearance({...custom,shoe_color:'#ABBCCD'}).shoe_color,'#abbccd');
assert.equal(normalizeAgentAppearance({...custom,shoe_color:'<script>'}).shoe_color,'#454744');
assert.notEqual(renderAgentAppearancePreview({...custom,shoe_color:'#abbccd'}),renderAgentAppearancePreview(custom),'default shoes can be recolored in the fallback preview');
assert.equal(normalizeAgentAppearance({...custom,headwear:'script',beard:'invalid'}).headwear,'none');
assert.equal(normalizeAgentAppearance({...custom,headwear:'script',beard:'invalid'}).beard,'none');
assert.equal(normalizeAgentAppearance({...custom,outfit:'invalid'}).outfit,'casual');
for(const outfit of APPEARANCE_OUTFITS){
  assert.equal(normalizeAgentAppearance({...custom,outfit}).outfit,outfit);
  assert.notEqual(renderAgentAppearancePreview({...custom,outfit}),outfit==='casual'?'':renderAgentAppearancePreview(custom));
}
const random=randomAgentAppearance(null,()=>0);
assert.deepEqual(randomAgentAppearance(null,()=>0),random);
assert.notDeepEqual(randomAgentAppearance(random,()=>0),random);
assert.deepEqual(normalizeAgentAppearance(random),random);
const legacyRandom=randomAgentAppearance(null,()=>.999,{legacy:true});
for(const [key,values] of Object.entries(LEGACY_APPEARANCE_OPTIONS)) assert(values.includes(legacyRandom[key]));
assert.deepEqual([legacyRandom.gender,legacyRandom.makeup,legacyRandom.jewelry],['classic','none','none']);
assert.equal(randomAgentAppearance(null,()=>.999,{gender:'feminine'}).beard,'none','feminine random looks leave the beard group out');
assert.equal(randomAgentAppearance(null,()=>.999,{gender:'classic'}).makeup,'none','masculine random looks leave makeup out');
const styleRandom=randomAgentAppearance(null,()=>.999,{wardrobe:false,gender:'feminine'});
assert.deepEqual([styleRandom.sleeves,styleRandom.arm_accessory,styleRandom.bottom,styleRandom.footwear,styleRandom.shoe_color],['original','none','original','original','#454744']);
const scene=createOfficeScene(THREE),actor=createOfficeActor(THREE,0,custom);
const materials=new Set();actor.group.traverse(o=>{if(o.isMesh)materials.add(o.material);});
assert([...materials].some(m=>m.color.getHexString()==='778899'),'custom shirt material is used');
let disposed=0;materials.forEach(m=>m.addEventListener('dispose',()=>disposed++));
actor.dispose();actor.dispose();assert.equal(disposed,materials.size,'actor materials are disposed exactly once while scene remains alive');

const other=createOfficeActor(THREE,0,{...custom,hairstyle:'long',accessory:'glasses'});
let count=0;other.group.traverse(o=>{if(o.isMesh)count++;});
let baldMeshes=0;const bald=createOfficeActor(THREE,0,custom);bald.group.traverse(o=>{if(o.isMesh)baldMeshes++;});
assert(count>baldMeshes,'hair and glasses add visible geometry');
other.dispose();bald.dispose();
const counts=APPEARANCE_OUTFITS.map(outfit=>{const avatar=createOfficeActor(THREE,0,{...custom,outfit});let meshes=0;avatar.group.traverse(o=>{if(o.isMesh)meshes++;});avatar.dispose();return meshes;});
assert(counts.slice(1).every(n=>n>counts[0]),'every outfit adds visible 3D details');
for(const [key,values] of Object.entries(APPEARANCE_OPTIONS)){
  const svg=new Set(),geometry=new Set();
  for(const value of values){
    const appearance={...custom,[key]:value},avatar=createOfficeActor(THREE,0,appearance),meshes=[];
    assert.equal(normalizeAgentAppearance(appearance)[key],value);
    svg.add(renderAgentAppearancePreview(appearance));
    avatar.group.traverse(mesh=>{if(mesh.isMesh)meshes.push([mesh.geometry.type,mesh.position.toArray(),mesh.scale.toArray(),mesh.rotation.toArray(),mesh.material.color.getHexString()]);});
    geometry.add(JSON.stringify(meshes));avatar.dispose();
  }
  assert.equal(svg.size,values.length,`${key}: every choice has a distinct SVG thumbnail`);
  assert.equal(geometry.size,values.length,`${key}: every choice changes the actual shared 3D actor`);
}
// Head-local bounds catch hair entering the face/lenses, even when a roster slot
// gives the idle head a different yaw. They also exercise the actual shared actor.
function headParts(avatar,prefix){
  const parts=[];avatar.group.traverse(mesh=>{
    if(!mesh.isMesh||!mesh.name.startsWith(prefix))return;
    mesh.geometry.computeBoundingBox();mesh.updateMatrix();
    parts.push({name:mesh.name,bounds:mesh.geometry.boundingBox.clone().applyMatrix4(mesh.matrix)});
  });return parts;
}
const face=new THREE.Box3(new THREE.Vector3(-.14,-.155,-.19),new THREE.Vector3(.14,.12,-.135));
for(const hairstyle of ['short','long','bald']){
  let signature;
  for(let index=0;index<10;index++){
    const avatar=createOfficeActor(THREE,index,{...custom,hairstyle,accessory:'glasses'});
    const hair=headParts(avatar,'avatar-hair'),glasses=headParts(avatar,'avatar-glasses');
    assert.equal(hair.length,hairstyle==='bald'?0:4,'bald has no hair; fitted styles have a continuous cap, sides and rear');
    for(const {name,bounds} of hair)assert(!bounds.intersectsBox(face),`${hairstyle}: ${name} keeps the forehead, eyes and glasses clear`);
    for(const h of hair)for(const g of glasses)assert(!h.bounds.intersectsBox(g.bounds),'hair does not intersect the glasses');
    for(const x of [-.08,.08]){
      const eye=new THREE.Box3(new THREE.Vector3(x-.016,-.0025,-.18),new THREE.Vector3(x+.016,.0325,-.135));
      for(const {name,bounds} of glasses)assert(!bounds.intersectsBox(eye),`${name} leaves the eye visible through the lens opening`);
    }
    const actual=hair.map(({name,bounds})=>({name,min:bounds.min.toArray(),max:bounds.max.toArray()}));
    if(signature)assert.deepEqual(actual,signature,'an explicit hairstyle has identical geometry in every roster slot');else signature=actual;
    if(hair.length){
      const cap=hair.find(p=>p.name==='avatar-hair-top').bounds;
      for(const part of hair.slice(1))assert(part.bounds.intersectsBox(cap),`${part.name} joins the cap without a gap`);
      const rear=hair.find(p=>p.name==='avatar-hair-back').bounds;
      assert(rear.min.z>=.13,'rear hair stays at the back of the head');
      assert(hairstyle==='long'?rear.min.y<-.155:rear.min.y>-.05,'long hair extends below the head; short hair stays cropped');
    }
    avatar.dispose();
  }
}
for(const hairstyle of APPEARANCE_OPTIONS.hairstyle)for(const headwear of APPEARANCE_OPTIONS.headwear)for(const accessory of APPEARANCE_OPTIONS.accessory){
  const avatar=createOfficeActor(THREE,0,{...custom,hairstyle,headwear,accessory,beard:'full'});
  for(const part of headParts(avatar,'avatar-hair'))assert(!part.bounds.intersectsBox(face),'combined styles preserve the face opening');
  if(headwear!=='none')assert(!headParts(avatar,'avatar-hair').some(p=>p.name==='avatar-hair-curl'||p.name==='avatar-hair-crest'),'a hat contains the upper hair volume');
  const headphones=headParts(avatar,'avatar-headphones-top');
  if(headphones.length)for(const part of [...headParts(avatar,'avatar-hair'),...headParts(avatar,'avatar-headwear')])assert(!part.bounds.intersectsBox(headphones[0].bounds),'headphone band clears the selected hair and hat');
  avatar.dispose();
}
scene.dispose();
console.log('PASS: appearance defaults, validation, preview, wardrobe, hair continuity/face clearance/roster consistency, open glasses and material disposal.');
