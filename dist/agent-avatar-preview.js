import {normalizeAgentAppearance,renderAgentAppearancePreview} from './agent-appearance.js';

// The editor remains usable without WebGL. Three and the scene load only on demand.
export function mountAgentAvatarPreview(host,appearance,index=0){
  let current=normalizeAgentAppearance(appearance,index),destroyed=false,renderer=null,controls=null,actor=null,scene=null,ground=null,observer=null,frame=0;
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
      scene=new THREE.Scene();camera=new THREE.PerspectiveCamera(32,1,.1,20);camera.position.set(2.3,1.7,-3.6);
      scene.add(new THREE.HemisphereLight(0xffffff,0xb8b4aa,2));
      const light=new THREE.DirectionalLight(0xffffff,2.2);light.position.set(-2,4,-3);light.castShadow=true;light.shadow.mapSize.set(512,512);scene.add(light);
      ground=new THREE.Mesh(new THREE.CircleGeometry(1.1,48),new THREE.MeshStandardMaterial({color:'#e9e6de',roughness:1}));ground.rotation.x=-Math.PI/2;ground.position.y=-.005;ground.receiveShadow=true;scene.add(ground);
      controls=new THREE.OrbitControls(camera,renderer.domElement);controls.target.set(0,.68,0);controls.enablePan=false;controls.enableDamping=false;controls.minDistance=1.8;controls.maxDistance=6;controls.minPolarAngle=.35;controls.maxPolarAngle=Math.PI/2;controls.addEventListener('change',schedule);
      renderer.domElement.setAttribute('aria-hidden','true');host.replaceChildren(renderer.domElement);
      if(typeof ResizeObserver==='function'){observer=new ResizeObserver(schedule);observer.observe(host);}else window.addEventListener('resize',schedule);
      document.addEventListener('visibilitychange',schedule);
      replace();
    }catch(error){cleanup();fallback();}
  }).catch(()=>fallback());
  return {
    update(value){if(destroyed)return;current=normalizeAgentAppearance(value,index);if(scene)replace();else fallback();},
    destroy(){if(destroyed)return;destroyed=true;window.removeEventListener('resize',schedule);cleanup();host.replaceChildren();},
  };
}
