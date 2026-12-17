import * as THREE from './vendor/three.js';
import {escapeHTML as esc,icon} from './ui.js';

const RESOURCES=[
 {id:'computer',name:'Computador do Steve',description:'Ver a tela do Steve',glyph:'monitor'},
 {id:'work',name:'Tarefas',description:'Abrir gestor de tarefas',glyph:'check'},
 {id:'processes',name:'Processos',description:'Consultar processos',glyph:'folder'},
 {id:'team',name:'Equipe',description:'Ver todos os agentes',glyph:'group',kind:'zone'},
 {id:'meeting',name:'Reuniões',description:'Abrir sala de reunião',glyph:'calendar',kind:'zone'},
 {id:'chat',name:'Conversas',description:'Abrir conversas',glyph:'chat',kind:'zone'},
];

/** Contextual actions over existing physical targets; invisible until hover or keyboard focus. */
export function mountOfficeResourceMarkers(stage,{scene,office,computerAvailable,onOpen=()=>{}}={}){
 const doc=stage.ownerDocument,win=doc.defaultView,layer=doc.createElement('div');layer.className='ol3d-resources';layer.setAttribute('aria-label','Recursos do escritório');layer.setAttribute('role','group');layer.hidden=true;
 const entries=[],listeners=[];let enabled=false,disposed=false,hovered='',buttonHover='',pressed='',hideTimer=null;
 const listen=(node,event,handler)=>{node.addEventListener(event,handler);listeners.push(()=>node.removeEventListener(event,handler));};
 office.group.updateMatrixWorld(true);
 for(const resource of RESOURCES){
  if(resource.id==='computer'&&!computerAvailable)continue;
  const box=new THREE.Box3();office.group.traverse(object=>{if(object.userData[resource.kind==='zone'?'zone':'resource']===resource.id&&object.isMesh&&!object.userData.pickThrough)box.union(new THREE.Box3().setFromObject(object));});
  if(box.isEmpty())continue;
  const anchor=new THREE.Vector3((box.min.x+box.max.x)/2,box.max.y+.12,(box.min.z+box.max.z)/2);
  const outline=new THREE.Box3Helper(box.clone().expandByScalar(.025),'#758563');outline.visible=false;outline.userData.pickThrough=true;outline.material.transparent=true;outline.material.opacity=.9;outline.material.depthWrite=false;scene.add(outline);
  const button=doc.createElement('button');button.type='button';button.className='ol3d-resource';button.dataset.officeLandmark=resource.id;button.setAttribute('aria-label',resource.description);button.setAttribute('aria-haspopup','dialog');button.hidden=true;
  button.innerHTML=`<span class="ol3d-resource-name">${icon(resource.glyph)}<strong>${esc(resource.name)}</strong>${icon('external')}</span><span class="ol3d-resource-hint" aria-hidden="true">${esc(resource.description)}</span>`;
  layer.append(button);entries.push({resource,box,anchor,outline,button});
  listen(button,'click',()=>onOpen(resource.id,button));
  listen(button,'focus',sync);listen(button,'blur',sync);
  listen(button,'pointerenter',event=>{if(event.pointerType==='touch')return;win.clearTimeout(hideTimer);buttonHover=resource.id;hovered='';sync();});
  listen(button,'pointerleave',()=>{buttonHover='';pressed='';sync();});
  listen(button,'pointerdown',()=>{pressed=resource.id;sync();});
  for(const event of ['pointerup','pointercancel'])listen(button,event,()=>{pressed='';sync();});
 }
 stage.append(layer);
 function sync(){if(disposed)return;const focused=entries.find(entry=>entry.button===doc.activeElement&&entry.button.matches(':focus-visible'))?.resource.id;
  const current=pressed||buttonHover||hovered||focused;for(const entry of entries){const active=enabled&&!entry.button.hidden&&current===entry.resource.id;entry.button.classList.toggle('is-active',active);entry.outline.visible=active;}
 }
 const projected=new THREE.Vector3();
 return {
  setEnabled(value){enabled=!!value;layer.hidden=!enabled;if(!enabled){win.clearTimeout(hideTimer);hovered=buttonHover=pressed='';}sync();},
  hover(resource=''){win.clearTimeout(hideTimer);if(!resource&&hovered){hideTimer=win.setTimeout(()=>{hovered='';sync();},100);return;}if(hovered===resource)return;hovered=resource;sync();},
  press(resource=''){pressed=resource;sync();},
  project(camera,width,height){if(disposed||!enabled)return;for(const entry of entries){if(entry.resource.id==='computer'&&!computerAvailable()){entry.button.hidden=true;continue;}projected.copy(entry.anchor).project(camera);const x=(projected.x+1)*width/2,y=(1-projected.y)*height/2;const visible=projected.z>=-1&&projected.z<=1&&x>=0&&x<=width&&y>=45&&y<=height-45;entry.button.hidden=!visible;if(!visible)continue;const half=(entry.button.offsetWidth||110)/2;entry.button.style.left=`${Math.max(half+10,Math.min(width-half-10,x))}px`;entry.button.style.top=`${y}px`;}sync();},
  destroy(){if(disposed)return;disposed=true;win.clearTimeout(hideTimer);listeners.forEach(remove=>remove());for(const {outline}of entries){outline.removeFromParent();outline.geometry.dispose();outline.material.dispose();}layer.remove();},
 };
}
