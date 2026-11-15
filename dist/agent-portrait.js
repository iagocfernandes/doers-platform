import {normalizeAgentAppearance,renderAgentAppearancePreview} from './agent-appearance.js';

// A portrait is a static, transparent image. Only the shared, short-lived studio
// owns WebGL; the avatars mounted throughout the application never own a canvas.
const VERSION='circular-studio-v1', SIZE=768, CACHE_LIMIT=48;
const images=new Map(), pending=new Map(), upgrades=new WeakMap(), queue=[];
let scheduled=false,running=false,modules=null;
const encode=appearance=>encodeURIComponent(JSON.stringify(appearance));
const signature=appearance=>`${VERSION}:${encode(appearance)}`;
const pause=delay=>new Promise(resolve=>setTimeout(resolve,delay));

export function renderAgentPortrait(appearance,index=0){
  const normalized=normalizeAgentAppearance(appearance,index),value=encode(normalized);
  const fallback=renderAgentAppearancePreview(normalized).replace('viewBox="0 0 80 100"','viewBox="10 8 60 60"');
  return `<span class="agent-portrait" data-agent-portrait="${value}" data-portrait-signature="${VERSION}:${value}" aria-hidden="true">${fallback}</span>`;
}

function remember(key,url){
  images.delete(key);images.set(key,url);
  while(images.size>CACHE_LIMIT)images.delete(images.keys().next().value);
}

function requestImage(appearance,key,isCurrent){
  if(images.has(key)){
    const url=images.get(key);remember(key,url);
    return Promise.resolve(url);
  }
  // Unsupported environments keep the SVG without scheduling application work.
  // Do not cache this result: WebGL may become available before a later call.
  if(typeof globalThis.WebGL2RenderingContext==='undefined'&&typeof globalThis.WebGLRenderingContext==='undefined')return Promise.resolve(null);
  let job=pending.get(key);
  if(job){job.consumers.push(isCurrent);return job.promise;}
  let resolve;
  const promise=new Promise(done=>{resolve=done;});
  job={appearance,key,consumers:[isCurrent],promise,resolve};
  pending.set(key,job);queue.push(job);
  if(!running&&!scheduled){
    scheduled=true;
    // Replaced color/wardrobe previews leave the queue before allocating WebGL.
    setTimeout(()=>{scheduled=false;void drain();},32);
  }
  return promise;
}

async function loadModules(){
  if(!modules)modules=Promise.all([import('./vendor/three.js'),import('./office-3d-scene.js')]).catch(error=>{modules=null;throw error;});
  return modules;
}

function disposeStudio(studio){
  if(!studio)return;
  // Attempt every release even if the driver throws while releasing one object.
  const releases=[
    ()=>studio.scene?.traverse(object=>{if(object.isLight)object.shadow?.dispose();}),
    ()=>studio.renderer?.renderLists.dispose(),
    ()=>studio.renderer?.dispose(),
    ()=>studio.renderer?.forceContextLoss(),
    ()=>studio.scene?.clear(),
  ];
  for(const release of releases)try{release();}catch{/* Fallback remains usable. */}
}

function createStudio(THREE){
  const studio={renderer:null,scene:null,camera:null};
  try{
    const renderer=studio.renderer=new THREE.WebGLRenderer({antialias:true,alpha:true,preserveDrawingBuffer:true});
    renderer.setPixelRatio(1);renderer.setSize(SIZE,SIZE,false);
    renderer.outputColorSpace=THREE.SRGBColorSpace;
    renderer.toneMapping=THREE.ACESFilmicToneMapping;renderer.toneMappingExposure=1.12;
    renderer.shadowMap.enabled=false;renderer.shadowMap.type=THREE.PCFSoftShadowMap;
    const scene=studio.scene=new THREE.Scene();
    const camera=studio.camera=new THREE.PerspectiveCamera(30,1,.01,20);
    camera.position.set(.46,1.25,-1.36);camera.lookAt(0,1.035,0);
    scene.add(new THREE.HemisphereLight(0xffffff,0x928a7d,1.6));
    const key=new THREE.DirectionalLight(0xfff4e4,3.7);key.position.set(-2.5,4,-4);
    key.castShadow=true;key.shadow.mapSize.set(2048,2048);key.shadow.bias=-.0001;scene.add(key);
    const fill=new THREE.DirectionalLight(0xe7eeff,1);fill.position.set(3,2,-3);scene.add(fill);
    const rim=new THREE.DirectionalLight(0xffffff,2.3);rim.position.set(2,3,3);scene.add(rim);
    return studio;
  }catch(error){disposeStudio(studio);throw error;}
}

function capture(studio,THREE,createActor,appearance){
  let actor;
  try{
    // Resolve slot defaults before this point. Camera, pose and casual-shirt
    // details must be identical wherever the same appearance is displayed.
    actor=createActor(THREE,0,appearance);studio.scene.add(actor.group);actor.update();
    studio.renderer.render(studio.scene,studio.camera);
    const url=studio.renderer.domElement.toDataURL('image/png');
    if(!url.startsWith('data:image/png;base64,'))throw new Error('Portrait capture unavailable');
    return url;
  }finally{actor?.dispose();}
}

async function drain(){
  if(running)return;
  running=true;
  let studio=null;
  try{
    while(queue.length){
      const job=queue.shift();
      let url=null;
      try{
        if(job.consumers.some(current=>current())&&
          (typeof globalThis.WebGL2RenderingContext!=='undefined'||typeof globalThis.WebGLRenderingContext!=='undefined')){
          const [THREE,office]=await loadModules();
          if(job.consumers.some(current=>current())){
            if(!studio)studio=createStudio(THREE);
            url=capture(studio,THREE,office.createOfficeActor,job.appearance);
            remember(job.key,url);
          }
        }
      }catch{
        // Never retain a failed promise/image: a future hydration can retry.
        disposeStudio(studio);studio=null;
      }finally{
        pending.delete(job.key);job.resolve(url);
      }
      // Let newer DOM replace obsolete requests between synchronous captures.
      if(queue.length)await pause(0);
    }
  }finally{disposeStudio(studio);running=false;}
}

function upgrade(node){
  const value=node.getAttribute('data-agent-portrait'),key=node.getAttribute('data-portrait-signature');
  let appearance;
  try{appearance=normalizeAgentAppearance(JSON.parse(decodeURIComponent(value)));}catch{return Promise.resolve(false);}
  if(signature(appearance)!==key)return Promise.resolve(false);
  if(node.dataset.portraitRendered===key)return Promise.resolve(true);
  const existing=upgrades.get(node);
  if(existing?.key===key)return existing.promise;
  const isCurrent=()=>node.isConnected&&node.getAttribute('data-agent-portrait')===value&&node.getAttribute('data-portrait-signature')===key;
  const promise=requestImage(appearance,key,isCurrent).then(async url=>{
    if(!url||!isCurrent())return false;
    const img=node.ownerDocument.createElement('img');
    img.alt='';img.setAttribute('aria-hidden','true');img.draggable=false;
    img.width=SIZE;img.height=SIZE;img.decoding='async';img.src=url;
    if(typeof img.decode==='function')await img.decode();
    if(!isCurrent())return false;
    node.replaceChildren(img);node.dataset.portraitRendered=key;
    return true;
  }).catch(()=>false).finally(()=>{if(upgrades.get(node)?.promise===promise)upgrades.delete(node);});
  upgrades.set(node,{key,promise});
  return promise;
}

// Call after inserting markup or replacing a preview. No observers, animation
// loops, permanent event listeners, storage, or external image service are used.
export function hydrateAgentPortraits(root=globalThis.document){
  if(!root)return Promise.resolve([]);
  const nodes=[...(root.matches?.('[data-agent-portrait]')?[root]:[]),...(root.querySelectorAll?.('[data-agent-portrait]')||[])];
  return Promise.all(nodes.map(upgrade));
}
