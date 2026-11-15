import {normalizeAgentAppearance,renderAgentAppearancePreview} from './agent-appearance.js';

// The editor remains usable without WebGL. Three and the scene load only on demand.
export function mountAgentAvatarPreview(host,appearance,index=0){
  let current=normalizeAgentAppearance(appearance,index),destroyed=false,renderer=null,controls=null,actor=null,scene=null,ground=null,observer=null,frame=0,view='front';
  const fallback=()=>{if(!destroyed)host.innerHTML=renderAgentAppearancePreview(current,index);};
  fallback();
  let camera,THREE,createActor;
  function draw(){
    if(destroyed||!renderer||!host.isConnected)return;
    const width=host.clientWidth,height=host.clientHeight;
    if(!width||!height)return;
    renderer.setSize(width,height,false);camera.aspect=width/height;camera.updateProjectionMatrix();
    controls.update();renderer.render(scene,camera);
  }
  function schedule(){if(!frame&&!destroyed)frame=requestAnimationFrame(()=>{frame=0;draw();});}
  function applyView(){
    if(!camera||!controls)return;
    const detail=view==='detail';
    controls.target.set(0,detail?1.04:.65,0);
    camera.position.set(detail?.4:.58,detail?1.26:1.12,view==='back'?2.6:detail?-1.25:-2.6);
    controls.update();schedule();
  }
  function replace(){
    if(!scene)return;
    actor?.dispose();actor=createActor(THREE,index,current);scene.add(actor.group);actor.update();schedule();
  }
  function cleanup(){
    if(frame)cancelAnimationFrame(frame);frame=0;
    observer?.disconnect();observer=null;
    document.removeEventListener('visibilitychange',schedule);window.removeEventListener('resize',schedule);
    controls?.removeEventListener('change',schedule);controls?.dispose();controls=null;
    actor?.dispose();actor=null;
    if(ground){ground.geometry.dispose();ground.material.dispose();ground=null;}
    scene?.traverse(object=>{if(object.isLight)object.shadow?.dispose();});
    renderer?.renderLists.dispose();renderer?.dispose();renderer?.forceContextLoss();renderer=null;scene=null;
  }
  Promise.all([import('./vendor/three.js'),import('./office-3d-scene.js')]).then(([three,office])=>{
    if(destroyed)return;
    THREE=three;createActor=office.createOfficeActor;
    try{
      renderer=new THREE.WebGLRenderer({antialias:true,alpha:true});
      renderer.setPixelRatio(Math.min(window.devicePixelRatio||1,2));
      renderer.outputColorSpace=THREE.SRGBColorSpace;
      renderer.shadowMap.enabled=true;renderer.shadowMap.type=THREE.PCFShadowMap;
      scene=new THREE.Scene();camera=new THREE.PerspectiveCamera(32,1,.1,20);
      scene.add(new THREE.HemisphereLight(0xffffff,0xd7dce1,2.6));
      const light=new THREE.DirectionalLight(0xfff4e8,3);light.position.set(-2,4,-3);light.castShadow=true;light.shadow.mapSize.set(512,512);scene.add(light);
      const fill=new THREE.DirectionalLight(0xe6eeff,2.3);fill.position.set(3,2,-4);scene.add(fill);
      const rim=new THREE.DirectionalLight(0xffffff,2.2);rim.position.set(-1,3,3);scene.add(rim);
      ground=new THREE.Mesh(new THREE.CircleGeometry(1.1,48),new THREE.MeshStandardMaterial({color:'#e9e6de',roughness:1}));ground.rotation.x=-Math.PI/2;ground.position.y=-.005;ground.receiveShadow=true;scene.add(ground);
      controls=new THREE.OrbitControls(camera,renderer.domElement);controls.enablePan=false;controls.enableDamping=false;controls.minDistance=.65;controls.maxDistance=4;controls.minPolarAngle=.35;controls.maxPolarAngle=Math.PI/2;controls.addEventListener('change',schedule);applyView();
      renderer.domElement.setAttribute('aria-hidden','true');host.replaceChildren(renderer.domElement);
      if(typeof ResizeObserver==='function'){observer=new ResizeObserver(schedule);observer.observe(host);}else window.addEventListener('resize',schedule);
      document.addEventListener('visibilitychange',schedule);
      replace();
    }catch(error){cleanup();fallback();}
  }).catch(()=>fallback());
  return {
    update(value){if(destroyed)return;current=normalizeAgentAppearance(value,index);if(scene)replace();else fallback();},
    setView(value){if(destroyed||!['front','back','detail'].includes(value))return;view=value;applyView();},
    resetView(){if(destroyed)return;view='front';applyView();},
    destroy(){if(destroyed)return;destroyed=true;window.removeEventListener('resize',schedule);cleanup();host.replaceChildren();},
  };
}
