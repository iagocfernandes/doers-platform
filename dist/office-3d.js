import { normalizeAgentAppearance } from './agent-appearance.js';
import * as THREE from './vendor/three.js';
import { createOfficeScene, createOfficeActor } from './office-3d-scene.js';
import { createOfficeLighting } from './office-lighting.js';
import { mountOfficeResourceMarkers } from './office-resource-markers.js';
import { officeHourAt } from './office-time-controller.js';

const MIN_ZOOM = .6;
const MAX_ZOOM = 3.5;
const FRAME_MS = 1000 / 30;
const clamp = (value, min, max) => Math.min(max, Math.max(min, value));

/** Camera-local bounds, with real screen space reserved for controls and labels. */
export function officeCameraFrame(width, height, points) {
  width = Math.max(1, width); height = Math.max(1, height);
  const topMargin = Math.min(80, height * .2);
  const bottomMargin = Math.min(100, height * .25);
  const sideMargin = Math.min(28, width * .08);
  const xs = points.map(p => p.x), ys = points.map(p => p.y);
  const minX = Math.min(...xs), maxX = Math.max(...xs);
  const minY = Math.min(...ys), maxY = Math.max(...ys);
  const aspect = width / height;
  const halfHeight = Math.max(
    (maxY - minY) / 2 * height / (height - topMargin - bottomMargin),
    (maxX - minX) / 2 / aspect * width / (width - sideMargin * 2),
    .01,
  ) * 1.025;
  const halfWidth = halfHeight * aspect;
  const centerX = (minX + maxX) / 2;
  const centerY = (minY + maxY) / 2 + (topMargin - bottomMargin) * halfHeight / height;
  return { left:centerX-halfWidth, right:centerX+halfWidth, top:centerY+halfHeight, bottom:centerY-halfHeight };
}

/** Resolve front-to-back intersections while allowing interaction through glass. */
export function officePickTarget(hits, computerAvailable = false) {
  for (const hit of hits) {
    const ancestry = [];
    for (let object=hit.object; object; object=object.parent) ancestry.push(object);
    const material = Array.isArray(hit.object.material)
      ? hit.object.material[hit.face?.materialIndex || 0]
      : hit.object.material;
    if (ancestry.some(object => object.userData.pickThrough) || material?.transparent && material.opacity < .5) continue;
    for (const object of ancestry) {
      if (object.userData.agentId !== undefined) return { agentId:object.userData.agentId };
      if (computerAvailable && object.userData.resource === 'computer') return {resource:'computer'};
      if (['work','processes'].includes(object.userData.resource)) return { resource:object.userData.resource };
      if (['meeting','chat','team'].includes(object.userData.zone)) return { zone:object.userData.zone };
    }
    // The first solid surface occludes anything behind it.
    if (hit.object.isMesh) return null;
  }
  return null;
}

export function mountOffice3D(stage, {
  world, actors, onSelectAgent = () => {}, onZone = () => {}, onResource = () => {},
  computerAvailable = () => false, onUnavailable = () => {}, reducedMotion = () => false, onCameraChange = () => {},
  lightingHour = officeHourAt(new Date()),
}) {
  if (!stage || !world || !actors) throw new Error('The office stage and actors are required.');
  let renderer, controls, office;
  const scene = new THREE.Scene();
  const camera = new THREE.OrthographicCamera(-10, 10, 8, -8, .1, 120);
  try {
    renderer = new THREE.WebGLRenderer({ antialias:true, alpha:false, powerPreference:'low-power' });
    renderer.setClearColor('#f7f7f5', 1);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
    renderer.outputColorSpace = THREE.SRGBColorSpace;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFShadowMap;
    renderer.domElement.className = 'ol3d-canvas';
    renderer.domElement.setAttribute('aria-hidden', 'true');
    renderer.domElement.setAttribute('role', 'presentation');
    controls = new THREE.OrbitControls(camera, renderer.domElement);
    controls.mouseButtons = { LEFT:THREE.MOUSE.PAN, MIDDLE:THREE.MOUSE.DOLLY, RIGHT:THREE.MOUSE.ROTATE };
    controls.touches = { ONE:THREE.TOUCH.PAN, TWO:THREE.TOUCH.DOLLY_PAN };
    controls.minPolarAngle = .35; controls.maxPolarAngle = 1.18;
    controls.enableDamping = !reducedMotion(); controls.dampingFactor = .12;
    controls.screenSpacePanning = false;
    controls.panSpeed = .8; controls.rotateSpeed = .65; controls.zoomSpeed = .8;
    controls.minZoom = MIN_ZOOM; controls.maxZoom = MAX_ZOOM;
    controls.zoomToCursor = true;
    office = createOfficeScene(THREE);
    scene.add(office.group);
  } catch (error) {
    controls?.dispose(); office?.dispose(); renderer?.dispose();
    throw error;
  }
  const { width:floorWidth, height:floorDepth } = office.bounds;
  const mapPoint = typeof office.mapPoint === 'function' ? (x,z) => office.mapPoint(x,z) : (x,z) => ({x,z});
  const center = new THREE.Vector3(floorWidth / 2, .7, floorDepth / 2);
  const campusBounds = { minX:0, maxX:floorWidth, minZ:0, maxZ:floorDepth, minY:office.bounds.minY ?? -.2, maxY:office.bounds.maxY ?? 3.2 };
  let framingBounds = campusBounds;
  let framingMode = 'fit';
  const frameCenter = center.clone();
  const ambient = new THREE.HemisphereLight('#fffdf5', '#a7aaa2', 2.3);
  const sunlight = new THREE.DirectionalLight('#fff7e9', 2.3);
  sunlight.position.set(center.x-11, 15, center.z+3); sunlight.target.position.set(center.x, 0, center.z);
  sunlight.castShadow = true;
  sunlight.shadow.mapSize.set(1024, 1024);
  const shadowRadius = Math.max(floorWidth, floorDepth) / 2 + 4;
  Object.assign(sunlight.shadow.camera, { left:-shadowRadius, right:shadowRadius, top:shadowRadius, bottom:-shadowRadius, near:.5, far:60 });
  sunlight.shadow.normalBias = .035; sunlight.shadow.bias = -.0002;
  scene.add(ambient, sunlight, sunlight.target);
  const fill = new THREE.DirectionalLight('#f0f4f4', .65);
  fill.position.set(15, 8, -5); scene.add(fill);
  const lighting = createOfficeLighting({scene,renderer,ambient,sunlight,fill,center,mapPoint,reducedMotion,exterior:office.exteriorLighting});
  lighting.setHour(lightingHour);

  const landmarks=mountOfficeResourceMarkers(stage,{scene,office,computerAvailable,onOpen:(target,origin)=>['work','processes','computer'].includes(target)?onResource(target,origin):onZone(target,origin)});
  const meshes = new Map();
  const anchor = new THREE.Vector3();
  const raycaster = new THREE.Raycaster();
  const pointer = new THREE.Vector2();
  const originalParent = actors.parentNode;
  const originalNext = actors.nextSibling;
  const originalAriaHidden = world.getAttribute('aria-hidden');
  let enabled = false, destroyed = false, unavailable = false;
  let frame = 0, lastFrame = -Infinity, viewWidth = 1, viewHeight = 1;
  let pointerStart = null, touchCount = 0, hoverId = null, hoverInteractive = false, hoverResource = '', pendingHover = null;
  let previousCameraSignature = '';
  const activePointers = new Set();

  function notifyCamera() {
    stage.dataset.cameraZoom = camera.zoom.toFixed(3);
    stage.dataset.cameraFraming = framingMode;
    stage.dataset.cameraTarget = controls.target.toArray().map(n => n.toFixed(3)).join(',');
    stage.dataset.cameraPosition = camera.position.toArray().map(n => n.toFixed(3)).join(',');
    stage.classList.toggle('ol3d-near', camera.zoom >= 1.6);
    const signature = [camera.zoom, camera.position.x, camera.position.y, camera.position.z, controls.target.x, controls.target.y, controls.target.z].map(n => n.toFixed(3)).join(',');
    if (signature !== previousCameraSignature) {
      previousCameraSignature = signature;
      onCameraChange({ zoom:camera.zoom, minZoom:MIN_ZOOM, maxZoom:MAX_ZOOM });
    }
  }
  function constrainCamera() {
    const target = controls.target;
    const x = clamp(target.x, -1, floorWidth + 1);
    const z = clamp(target.z, -1, floorDepth + 1);
    const y = clamp(target.y, .15, 1.5);
    camera.position.add(new THREE.Vector3(x-target.x, y-target.y, z-target.z));
    target.set(x, y, z);
    camera.zoom = clamp(camera.zoom, MIN_ZOOM, MAX_ZOOM);
    camera.updateProjectionMatrix();
  }
  function frameCamera() {
    camera.updateMatrixWorld();
    const inverseRotation = camera.quaternion.clone().invert();
    const corners = [];
    for (const x of [framingBounds.minX, framingBounds.maxX]) for (const z of [framingBounds.minZ, framingBounds.maxZ]) for (const y of [framingBounds.minY, framingBounds.maxY]) {
      corners.push(new THREE.Vector3(x, y, z).sub(frameCenter).applyQuaternion(inverseRotation));
    }
    Object.assign(camera, officeCameraFrame(viewWidth, viewHeight, corners));
    camera.updateProjectionMatrix();
  }
  function syncActors(time) {
    const live = new Set();
    const motionReduced = reducedMotion();
    for (const node of Array.from(actors.children).filter(n => n.matches('.ol-actor[data-agent]')).slice(0, 10)) {
      const id = node.dataset.agent;
      live.add(id);
      const slot = Number(node.dataset.officeSlot) || 0;
      let rawAppearance;
      try { rawAppearance = JSON.parse(node.dataset.appearance || 'null'); } catch { rawAppearance = null; }
      const appearance = normalizeAgentAppearance(rawAppearance, slot);
      const signature = JSON.stringify(appearance);
      let entry = meshes.get(id);
      if (entry && (entry.slot !== slot || entry.signature !== signature)) { scene.remove(entry.model.group); entry.model.dispose(); meshes.delete(id); entry = null; }
      if (!entry) {
        const model = createOfficeActor(THREE, slot, appearance);
        model.group.userData.agentId = id;
        scene.add(model.group);
        entry = { model, slot, signature, x:null, z:null, direction:0 };
        meshes.set(id, entry);
      }
      const { x, z } = mapPoint(Number(node.dataset.officeX) / 100, Number(node.dataset.officeY) / 100);
      if (!Number.isFinite(x) || !Number.isFinite(z)) { entry.model.group.visible = false; continue; }
      entry.model.group.visible = true;
      if (entry.x !== null && Math.abs(x-entry.x)+Math.abs(z-entry.z) > .0001) entry.direction = Math.atan2(x-entry.x, z-entry.z);
      entry.x = x; entry.z = z;
      const seat=office.workSeats?.[slot];
      const atHome=seat&&node.dataset.destination===`home:${slot}`&&Math.hypot(x-seat.home.x,z-seat.home.z)<.05;
      const seated=!!node.dataset.workActivity&&!node.classList.contains('is-walking')&&!node.classList.contains('in-meeting')&&!!atHome;
      entry.model.group.position.set(seated?seat.x:x,seated?seat.y:0,seated?seat.z:z);
      node.dataset.officePose=seated?'seated':'standing';
      entry.model.update({
        seated,
        walking:!motionReduced && node.classList.contains('is-walking'),
        working:node.dataset.workActivity==='working',
        meeting:node.classList.contains('in-meeting'),
        selected:node.classList.contains('selected'),
        time:motionReduced ? 0 : time,
        direction:entry.direction,
      });
      anchor.set(entry.model.group.position.x, 1.45, entry.model.group.position.z).project(camera);
      node.style.left = `${(anchor.x+1)*viewWidth/2}px`;
      node.style.top = `${(1-anchor.y)*viewHeight/2}px`;
      node.style.zIndex = `${Math.round((1-anchor.z)*1000)+10}`;
      node.style.visibility = anchor.z < -1 || anchor.z > 1 ? 'hidden' : '';
    }
    landmarks.project(camera,viewWidth,viewHeight);
    for (const [id, entry] of meshes) if (!live.has(id)) { scene.remove(entry.model.group); entry.model.dispose(); meshes.delete(id); }
  }
  function fail(error) {
    if (destroyed || unavailable) return;
    unavailable = true;
    setEnabled(false);
    onUnavailable(error);
  }
  function draw(now = performance.now()) {
    if (!enabled || destroyed || document.hidden) { frame = 0; return; }
    frame = requestAnimationFrame(draw);
    if (now-lastFrame < (reducedMotion() ? 100 : FRAME_MS)-.5) return;
    lastFrame = now;
    try {
      controls.update(); constrainCamera(); camera.updateMatrixWorld();
      syncActors(now / 1000);
      lighting.update(now);
      if (pendingHover && !activePointers.size) {
        const hit = pickAt(pendingHover.x, pendingHover.y);
        setHover(hit); pendingHover = null;
      }
      renderer.render(scene, camera);
      notifyCamera();
    } catch (error) { fail(error); }
  }
  function start() { if (!frame && enabled && !document.hidden && !destroyed) { lastFrame=-Infinity; lighting.resume(); frame=requestAnimationFrame(draw); } }
  function stop() { cancelAnimationFrame(frame); frame=0; pointerStart=null; activePointers.clear(); touchCount=0;landmarks.press(''); clearHover(); }
  function restoreActorPositions() {
    for (const node of actors.children) {
      if (node.dataset.officeX !== undefined) node.style.left = `${node.dataset.officeX}px`;
      if (node.dataset.officeY !== undefined) node.style.top = `${node.dataset.officeY}px`;
      delete node.dataset.officePose;
      node.style.removeProperty('visibility'); node.style.removeProperty('z-index');
    }
  }
  function setEnabled(value) {
    if (destroyed || unavailable && value) return;
    value = Boolean(value);
    if (value === enabled) return;
    enabled = value; controls.enabled = value;
    stage.classList.toggle('ol3d-mode', value);
    if (!value) stage.classList.remove('ol3d-near');
    stage.dataset.renderer = value ? '3d' : '2d';
    renderer.domElement.hidden = !value;landmarks.setEnabled(value);
    if (value) {
      stage.append(actors); world.setAttribute('aria-hidden', 'true');
      resize(); syncActors(performance.now()/1000); start();
    } else {
      stop();
      if (originalNext?.parentNode === originalParent) originalParent.insertBefore(actors, originalNext);
      else (originalParent || world).append(actors);
      if (originalAriaHidden === null) world.removeAttribute('aria-hidden'); else world.setAttribute('aria-hidden', originalAriaHidden);
      restoreActorPositions();
    }
  }
  function resize() {
    if (destroyed) return;
    viewWidth = Math.max(1, stage.clientWidth); viewHeight = Math.max(1, stage.clientHeight);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
    renderer.setSize(viewWidth, viewHeight, false);
    frameCamera();
    if (enabled) { controls.update(); camera.updateMatrixWorld(); syncActors(performance.now()/1000); notifyCamera(); }
  }
  function reset(mode = 'fit') {
    if (destroyed) return;
    controls.enableDamping = false; controls.update();
    framingMode = mode === 'office' && office.focusBounds ? 'office' : mode === 'fill' ? 'fill' : 'fit';
    framingBounds = framingMode === 'office' ? { ...campusBounds, ...office.focusBounds } : campusBounds;
    frameCenter.set((framingBounds.minX+framingBounds.maxX)/2, .7, (framingBounds.minZ+framingBounds.maxZ)/2);
    controls.target.copy(frameCenter);
    camera.position.copy(frameCenter).add(new THREE.Vector3(16, 17.6, 17));
    camera.up.set(0, 1, 0); camera.lookAt(frameCenter);
    camera.zoom = mode === 'fill' ? 1.2 : 1;
    controls.update(); frameCamera();
    controls.enableDamping = !reducedMotion();
    notifyCamera();
  }
  function zoomBy(factor) {
    if (destroyed || !enabled || !Number.isFinite(factor) || factor <= 0) return;
    camera.zoom = clamp(camera.zoom * factor, MIN_ZOOM, MAX_ZOOM);
    camera.updateProjectionMatrix(); controls.update(); notifyCamera();
  }
  function reveal(id) {
    if (!enabled || destroyed) return;
    const node = Array.from(actors.children).find(n => n.dataset.agent === String(id));
    if (!node) return;
    const { x, z } = mapPoint(Number(node.dataset.officeX)/100, Number(node.dataset.officeY)/100);
    if (!Number.isFinite(x) || !Number.isFinite(z)) return;
    const model=meshes.get(String(id))?.model.group;
    anchor.set(model?.position.x??x,1.45,model?.position.z??z).project(camera);
    if (Math.abs(anchor.x) < .8 && Math.abs(anchor.y) < .7) return;
    const delta = new THREE.Vector3(x, controls.target.y, z).sub(controls.target);
    controls.target.add(delta); camera.position.add(delta); controls.update(); constrainCamera(); notifyCamera();
  }
  function setAmbient(value) { lighting.setAmbient(value); }
  function setTimeOfDay(hour) { lighting.setHour(hour); }
  function preferencesChanged() { controls.enableDamping = !reducedMotion(); controls.update(); }
  function setHover(hit) {
    const id = hit?.agentId ?? null, interactive = !!(hit?.resource || hit?.zone || id !== null);
    const resource=hit?.resource||hit?.zone||'';
    if (id === hoverId && interactive === hoverInteractive && resource===hoverResource) return;
    hoverId = id; hoverInteractive = interactive;hoverResource=resource;landmarks.hover(resource);
    for (const node of actors.children) node.classList.toggle('ol3d-hover', node.dataset.agent === id);
    renderer.domElement.style.cursor = interactive ? 'pointer' : '';
  }
  function clearHover() { pendingHover = null; setHover(null); }
  function pickAt(clientX, clientY) {
    const rect=renderer.domElement.getBoundingClientRect();
    if (!rect.width || !rect.height) return null;
    pointer.set((clientX-rect.left)/rect.width*2-1, -(clientY-rect.top)/rect.height*2+1);
    raycaster.setFromCamera(pointer,camera);
    return officePickTarget(raycaster.intersectObjects(scene.children,true), computerAvailable());
  }
  function onPointerDown(event) {
    clearHover();const target=event.button===0?pickAt(event.clientX,event.clientY):null;landmarks.press(target?.resource||target?.zone||'');
    activePointers.add(event.pointerId); touchCount = Math.max(touchCount, activePointers.size);
    if (event.button !== 0 || activePointers.size !== 1) { pointerStart=null;landmarks.press(''); return; }
    pointerStart={ id:event.pointerId, x:event.clientX, y:event.clientY, dragged:false };
  }
  function onPointerMove(event) {
    if (pointerStart?.id === event.pointerId && Math.hypot(event.clientX-pointerStart.x, event.clientY-pointerStart.y)>6) {pointerStart.dragged=true;landmarks.press('');}
    if (!activePointers.size && event.pointerType !== 'touch') pendingHover={x:event.clientX,y:event.clientY};
  }
  function onPointerUp(event) {
    const startPoint=pointerStart;landmarks.press('');
    activePointers.delete(event.pointerId); pointerStart=null;
    const wasMulti=touchCount>1; if (!activePointers.size) touchCount=0;
    if (!enabled || !startPoint || startPoint.id!==event.pointerId || startPoint.dragged || wasMulti || event.button!==0 || Math.hypot(event.clientX-startPoint.x,event.clientY-startPoint.y)>6) return;
    const hit=pickAt(event.clientX,event.clientY);
    if (hit?.agentId !== undefined) onSelectAgent(hit.agentId);
    else if (hit?.resource) onResource(hit.resource);
    else if (hit?.zone) onZone(hit.zone);
  }
  const onPointerCancel=event=>{ landmarks.press('');activePointers.delete(event.pointerId); pointerStart=null; if(!activePointers.size)touchCount=0; };
  const onVisibility=()=>document.hidden?stop():start();
  const onContextLost=event=>{ event.preventDefault(); fail(new Error('WebGL context lost.')); };
  const onContextMenu=event=>event.preventDefault();
  const canvas=renderer.domElement;
  canvas.addEventListener('pointerdown',onPointerDown);
  canvas.addEventListener('pointermove',onPointerMove);
  canvas.addEventListener('pointerup',onPointerUp);
  canvas.addEventListener('pointercancel',onPointerCancel);
  canvas.addEventListener('pointerleave',clearHover);
  canvas.addEventListener('contextmenu',onContextMenu);
  canvas.addEventListener('webglcontextlost',onContextLost);
  document.addEventListener('visibilitychange',onVisibility);
  stage.prepend(canvas);
  function destroy() {
    if (destroyed) return;
    setEnabled(false); destroyed=true; stop();
    document.removeEventListener('visibilitychange',onVisibility);
    canvas.removeEventListener('pointerdown',onPointerDown);
    canvas.removeEventListener('pointermove',onPointerMove);
    canvas.removeEventListener('pointerup',onPointerUp);
    canvas.removeEventListener('pointercancel',onPointerCancel);
    canvas.removeEventListener('pointerleave',clearHover);
    canvas.removeEventListener('contextmenu',onContextMenu);
    canvas.removeEventListener('webglcontextlost',onContextLost);
    controls.dispose();landmarks.destroy();
    for (const entry of meshes.values()) entry.model.dispose();
    meshes.clear(); office.dispose(); lighting.destroy(); sunlight.shadow.map?.dispose();
    renderer.renderLists.dispose(); renderer.dispose();
    try { renderer.forceContextLoss?.(); } catch {}
    canvas.remove();
    delete stage.dataset.cameraZoom;
    delete stage.dataset.cameraFraming;
    delete stage.dataset.cameraTarget;
    delete stage.dataset.cameraPosition;
  }
  try { reset(); setEnabled(true); }
  catch(error) { destroy(); throw error; }
  return { setEnabled, resize, reset, zoomBy, reveal, setAmbient, setTimeOfDay, preferencesChanged, destroy };
}
