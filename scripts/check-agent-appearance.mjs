import assert from 'node:assert/strict';
import * as THREE from '../dist/vendor/three.js';
import {defaultAgentAppearance,normalizeAgentAppearance,renderAgentAppearancePreview,randomAgentAppearance,APPEARANCE_OUTFITS} from '../dist/agent-appearance.js';
import {createOfficeActor,createOfficeScene} from '../dist/office-3d-scene.js';

assert.equal(defaultAgentAppearance(0).accessory,'glasses');
assert.deepEqual(defaultAgentAppearance(11),defaultAgentAppearance(1));
const custom={skin:'#112233',hair:'#445566',shirt:'#778899',pants:'#aabbcc',hairstyle:'bald',accessory:'none',outfit:'casual'};
assert.deepEqual(normalizeAgentAppearance(custom,0),custom);
assert.deepEqual(normalizeAgentAppearance({skin:'#fff',hair:'red',shirt:'#12345678',pants:'<script>',hairstyle:'x',accessory:'x'},0),defaultAgentAppearance(0));
assert(!renderAgentAppearancePreview({skin:'<script>'}).includes('<script>'));
assert(renderAgentAppearancePreview(custom).includes('#778899'));
assert.deepEqual(APPEARANCE_OUTFITS,['casual','suit','hoodie']);
assert.equal(normalizeAgentAppearance({...custom,outfit:'invalid'}).outfit,'casual');
for(const outfit of APPEARANCE_OUTFITS){
  assert.equal(normalizeAgentAppearance({...custom,outfit}).outfit,outfit);
  assert.notEqual(renderAgentAppearancePreview({...custom,outfit}),outfit==='casual'?'':renderAgentAppearancePreview(custom));
}
const random=randomAgentAppearance(null,()=>0);
assert.deepEqual(randomAgentAppearance(null,()=>0),random);
assert.notDeepEqual(randomAgentAppearance(random,()=>0),random);
assert.deepEqual(normalizeAgentAppearance(random),random);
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
assert(counts[1]>counts[0]&&counts[2]>counts[0],'wardrobe adds distinct 3D geometry');
scene.dispose();
console.log('PASS: appearance defaults, strict validation, preview, visible geometry and material disposal.');
