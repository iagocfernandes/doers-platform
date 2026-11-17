import * as THREE from './vendor/three.js';
import { sampleOfficeLighting, blendOfficeLighting } from './office-day-night.js';

/** Owns lighting only; uses the host's one render loop, no shaders/textures/timers. */
export function createOfficeLighting({scene,renderer,ambient,sunlight,fill,center,mapPoint,reducedMotion,exterior}) {
  let target = sampleOfficeLighting(14), current = null, last = null, lastShadow = -Infinity;
  let ambientBoost = false, disposed = false, dirty = true;
  const background = new THREE.Color();
  const interior = [[3,3],[8,5],[13.2,5]].map(([x,z],i) => {
    const p = mapPoint(x,z);
    const light = new THREE.PointLight('#ffdaa0',0,16,1.65);
    light.name = `office-interior-${i}`;
    light.position.set(p.x,3.8,p.z);
    light.castShadow = false;
    scene.add(light);
    return light;
  });
  // Fixed budget: five existing bollards + two parking posts, no shadow maps.
  // Keep lights allocated during the day to avoid recompiling materials at dusk.
  const outdoor = (exterior?.fixtures || []).map(fixture => {
    const light = new THREE.PointLight('#ffdaa0',0,fixture.distance,2);
    light.name = `office-exterior-${fixture.id}`;
    light.position.set(fixture.x,fixture.y,fixture.z);
    light.castShadow = false;
    scene.add(light);
    return {light,intensity:fixture.intensity};
  });
  // Reuse one allocated shadow map, refreshed at most twice/second for moving actors.
  renderer.shadowMap.autoUpdate = false;
  function update(now, immediate = false) {
    if (disposed) return;
    if (!immediate && last !== null && now >= last && now-last < 100) return;
    const dt = last === null ? 0 : (now-last)/1000;
    last = now;
    current = blendOfficeLighting(current,target,dt,reducedMotion());
    ambient.color.copy(current.sky); ambient.groundColor.copy(current.ground);
    ambient.intensity = current.ambient + (ambientBoost ? .4 : 0);
    sunlight.color.copy(current.sun); sunlight.intensity = current.sunIntensity * (ambientBoost ? .4 : 1);
    sunlight.position.set(center.x+current.sunX,current.sunY,center.z+current.sunZ);
    fill.color.copy(current.fill); fill.intensity = current.fillIntensity * (ambientBoost ? .65 : 1);
    interior.forEach(light => { light.intensity = current.interior; });
    // The existing warm-light curve provides the same eased dusk/dawn and
    // reduced-motion behavior. Full daylight is off; no extra clock or loop.
    const outdoorLevel = THREE.MathUtils.smoothstep(current.interior,2,34);
    outdoor.forEach(({light,intensity}) => { light.intensity = intensity*outdoorLevel; });
    if (exterior) exterior.material.emissiveIntensity = outdoorLevel*1.7;
    background.copy(current.background);
    scene.background = background;
    if (dirty || now < lastShadow || now-lastShadow >= 500) {
      renderer.shadowMap.needsUpdate = true;
      lastShadow = now; dirty = false;
    }
  }
  return {
    setHour(hour) { if (!disposed) { target=sampleOfficeLighting(hour); } },
    setAmbient(value) { ambientBoost=Boolean(value); },
    resume() { last=null; dirty=true; },
    update,
    destroy() {
      if (disposed) return;
      disposed=true;
      interior.forEach(light => { scene.remove(light); light.dispose(); });
      outdoor.forEach(({light}) => { scene.remove(light); light.dispose(); });
      if (exterior) exterior.material.emissiveIntensity = 0;
      if (scene.background === background) scene.background=null;
    },
  };
}
