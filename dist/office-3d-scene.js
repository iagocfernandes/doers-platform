// Original procedural Doers office. Coordinates: x = SVG x/100, z = SVG y/100.
// Rendering, real presence, movement, lighting and camera belong to the host.
import { normalizeAgentAppearance } from './agent-appearance.js';
const DESKS = [[2.4,3.15],[5.1,3.45],[7.5,3.45],[9.9,3.45],[2.2,5.9],[5.1,6.1],[7.5,6.1],[9.9,6.1],[6.2,8.55],[9.9,8.55]];
const SHARED = new WeakMap();

function profileGeometry(THREE,points,bevel=0) {
  const path=new THREE.Shape();
  points.forEach(([x,y],i)=>i?path.lineTo(x,y):path.moveTo(x,y));
  path.closePath();
  return new THREE.ExtrudeGeometry(path,{
    depth:1,bevelEnabled:bevel>0,bevelSize:bevel,bevelThickness:bevel,bevelSegments:1,
  }).translate(0,0,-.5);
}

function resources(THREE) {
  let r = SHARED.get(THREE);
  if (!r) {
    const geometries = {
      box:new THREE.BoxGeometry(1,1,1),
      cylinder:new THREE.CylinderGeometry(.5,.5,1,10),
      pot:new THREE.CylinderGeometry(.5,.36,1,8),
      sphere:new THREE.SphereGeometry(1,10,8),
      leaf:new THREE.IcosahedronGeometry(1,0),
      cone:new THREE.ConeGeometry(.5,1,8),
      ring:new THREE.TorusGeometry(.40,.10,5,12),
      skirt:new THREE.CylinderGeometry(.34,.5,1,8),
      skirtBelt:new THREE.CylinderGeometry(.5,.5,1,8),
      skirtDrape:profileGeometry(THREE,[[.47,.47],[.28,.47],[-.18,.25],[-.41,.21],[-.49,-.29],[-.37,-.47],[-.28,-.25],[.28,-.04],[.47,.02]],.03),
      waveLock:profileGeometry(THREE,[[-.48,.5],[.05,.48],[.37,.26],[.16,.09],[.33,-.13],[.47,-.33],[.12,-.50],[-.19,-.36],[-.34,-.11],[-.23,.15],[-.45,.30]]),
      softTorso:profileGeometry(THREE,[[-.5,-.5],[-.35,-.1],[-.45,.38],[-.30,.5],[.30,.5],[.45,.38],[.35,-.1],[.5,-.5]]),
      softHead:profileGeometry(THREE,[[-.38,-.4],[-.46,-.19],[-.46,.31],[-.35,.46],[.35,.46],[.46,.31],[.46,-.19],[.38,-.4],[.22,-.46],[-.22,-.46]],.04),
      lapel:profileGeometry(THREE,[[-.5,.5],[.36,.44],[.5,.16],[.12,.07],[.4,-.06],[.5,-.5],[-.39,-.02],[-.18,.13]]),
    };
    r = {geometries, materials:new Map(), refs:0};
    SHARED.set(THREE,r);
  }
  r.refs++;
  let released = false;
  return {
    geometry:name=>r.geometries[name],
    material(color,emissive=false) {
      const key=`${color}:${emissive}`;
      if (!r.materials.has(key)) r.materials.set(key,new THREE.MeshStandardMaterial({color,roughness:.86,metalness:0,flatShading:true,...(emissive?{emissive:color,emissiveIntensity:.12}:{})}));
      return r.materials.get(key);
    },
    release() {
      if(released)return; released=true;
      if(--r.refs===0){Object.values(r.geometries).forEach(g=>g.dispose());r.materials.forEach(m=>m.dispose());SHARED.delete(THREE);}
    },
  };
}

const C={floor:'#e6dfd3',seam:'#d8cfc1',ivory:'#f6f3eb',wall:'#e9e5dc',charcoal:'#454744',wood:'#cbb196',woodEdge:'#b79b7d',woodDark:'#8a7762',paper:'#fffdf6',screen:'#8b9d9b',screenLine:'#d5dfd9',metal:'#6c706c',seat:'#a9aaa3',rug:'#d3d2c9',rugDark:'#b8b9b0',terra:'#b98269',green:'#6f896c',greenDark:'#4d6d56',sage:'#9ba790'};

const AVATAR_STYLE={
  classic:{torso:'box',width:1,arm:.235,armWidth:.11,head:'box',headWidth:.31,faceDepth:0,eyeX:.08,eyeWidth:.032,eyeHeight:.035},
  feminine:{torso:'softTorso',width:.94,arm:.209,armWidth:.093,head:'softHead',headWidth:.301,faceDepth:.011,eyeX:.078,eyeWidth:.039,eyeHeight:.029},
};

const TOP_FITS={
  streetwear:{width:.391,sleeves:'short',armExtra:.02},
  sport:{width:.36,sleeves:'short',armExtra:.006},
  denim:{width:.38,sleeves:'long',armExtra:.01},
  linen:{width:.374,sleeves:'rolled',armExtra:.004},
  turtleneck:{width:.36,sleeves:'long',armExtra:0},
  blouse:{width:.367,sleeves:'long',armExtra:.012},
  knit:{width:.381,sleeves:'long',armExtra:.012},
};

const BOTTOM_FITS={
  original:{thigh:.115,shin:.115},
  jeans:{thigh:.119,shin:.112},
  chinos:{thigh:.113,shin:.103},
  shorts:{thigh:.13,shin:.097},
  cargo:{thigh:.138,shin:.126},
  leggings:{thigh:.097,shin:.087},
};

/** A larger connected building. Logical movement coordinates map to physical space. */
export function createOfficeScene(THREE) {
  const r=resources(THREE), group=new THREE.Group(), campus=new THREE.Group(),buckets=new Map();
  const SPREAD=1.45,OFFSET_X=6,OFFSET_Z=4,localPoint=(x,z)=>({x:x*SPREAD,z:z*SPREAD}),mapPoint=(x,z)=>({x:x*SPREAD+OFFSET_X,z:z*SPREAD+OFFSET_Z}),wallFootprints=[],owned=[];
  let disposed=false;
  campus.name='doers-campus';group.position.set(OFFSET_X,0,OFFSET_Z);campus.add(group);
  const glass=new THREE.MeshStandardMaterial({color:'#c0d5d0',transparent:true,opacity:.19,roughness:.2,metalness:.05,depthWrite:false,side:THREE.DoubleSide});owned.push(glass);
  let zone=null,resource=null,anchor=null;
  group.name='doers-open-office';
  const matrix=new THREE.Matrix4(), position=new THREE.Vector3(), scale=new THREE.Vector3(), quaternion=new THREE.Quaternion(), euler=new THREE.Euler();
  function mesh(shape,color,x,y,z,w,h,d,rotation=0,emissive=false) {
    const geometry=r.geometry(shape),material=color==='glass'?glass:r.material(color,emissive);
    const key=`${geometry.uuid}:${material.uuid}:${zone||''}:${resource||''}`;
    let bucket=buckets.get(key);if(!bucket)buckets.set(key,bucket={geometry,material,zone,resource,transforms:[]});
    // Compound furniture moves with its mapped anchor, retaining human-sized details.
    const px=anchor?anchor.x*SPREAD+x-anchor.x:x*SPREAD;
    const pz=anchor?anchor.z*SPREAD+z-anchor.z:z*SPREAD;
    position.set(px,y,pz);scale.set(w*(anchor?1:SPREAD),h,d*(anchor?1:SPREAD));euler.set(0,rotation,0);quaternion.setFromEuler(euler);
    matrix.compose(position,quaternion,scale);bucket.transforms.push(matrix.clone());
  }
  const box=(color,x,y,z,w,h,d,rotation=0)=>mesh('box',color,x,y,z,w,h,d,rotation);
  const cylinder=(color,x,y,z,w,h,d=w)=>mesh('cylinder',color,x,y,z,w,h,d);
  function furniture(x,z,build){if(anchor)return build();anchor={x,z};try{return build();}finally{anchor=null;}}
  function rug(x,z,w,d,color=C.rug) {
    box(color,x,.009,z,w,.018,d);
    box(C.rugDark,x,.02,z-d/2+.06,w-.12,.006,.014);
    box(C.rugDark,x,.02,z+d/2-.06,w-.12,.006,.014);
  }
  function plant(x,z,size=1) {
    return furniture(x,z,()=>{
    mesh('pot',C.terra,x,.16*size,z,.34*size,.32*size,.34*size);
    cylinder(C.woodDark,x,.32*size,z,.29*size,.025*size);
    cylinder(C.greenDark,x,.58*size,z,.042*size,.53*size);
    for(let i=0;i<7;i++) {
      const a=i*2.399,rad=(i%2?.17:.24)*size;
      mesh('leaf',i%3?C.green:C.greenDark,x+Math.cos(a)*rad,(.58+(i%3)*.13)*size,z+Math.sin(a)*rad,.23*size,.16*size,.18*size,a);
    }
    mesh('leaf',C.sage,x,.95*size,z,.19*size,.25*size,.18*size);
    });
  }
  function mug(x,y,z,color=C.paper) {
    return furniture(x,z,()=>{
    cylinder(color,x,y+.055,z,.105,.11);
    cylinder(C.woodDark,x,y+.113,z,.078,.008);
    box(color,x+.064,y+.06,z,.055,.055,.038);
    });
  }
  function chair(x,z,rotation=0,color=C.seat) {
    return furniture(x,z,()=>{
    const local=(col,lx,y,lz,w,h,d)=>box(col,x+Math.cos(rotation)*lx+Math.sin(rotation)*lz,y,z-Math.sin(rotation)*lx+Math.cos(rotation)*lz,w,h,d,rotation);
    cylinder(C.charcoal,x,.20,z,.05,.34);
    local(C.charcoal,0,.07,0,.46,.045,.075);
    local(C.charcoal,0,.07,0,.075,.045,.46);
    local(color,0,.42,0,.48,.12,.45);
    local(color,0,.65,.20,.48,.40,.075);
    [-1,1].forEach(side=>local(C.charcoal,side*.25,.52,.015,.045,.05,.32));
    });
  }
  function desk(x,feet,i) {
    return furniture(x,feet,()=>{
    const z=feet-1.15;
    box(C.woodEdge,x,.68,z,1.56,.08,.75);box(C.wood,x,.727,z,1.56,.035,.75);
    [-.65,.65].forEach(dx=>{box(C.charcoal,x+dx,.34,z,.055,.66,.58);box(C.charcoal,x+dx,.04,z,.12,.06,.64);});
    if(i===0)resource='computer';
    box(C.metal,x,.79,z-.10,.07,.12,.06);box(C.charcoal,x,.755,z-.08,.30,.025,.18);
    box(C.charcoal,x,.995,z-.19,.65,.37,.055);
    mesh('box',i===9?'#b0a48f':C.screen,x,1,z-.156,.57,.28,.012,0,true);
    for(let line=0;line<3;line++)box(C.screenLine,x-.065,1.07-line*.065,z-.146,.32+line%2*.1,.018,.004);
    resource=null;
    box('#b0b2ac',x,.758,z+.22,.47,.028,.15);
    for(let row=0;row<3;row++)box(C.metal,x,.774,z+.18+row*.035,.39,.002,.006);
    box(C.metal,x+.37,.76,z+.20,.075,.032,.11);
    box(C.paper,x-.54,.752,z+.03,.23,.012,.29,-.12);
    box(C.rugDark,x-.54,.76,z+.03,.14,.003,.013,-.12);
    mug(x+.56,.746,z+.02,i%3===0?C.terra:C.ivory);
    if(i===2||i===6||i===8)box(['#b6a082','#b39a8e','#a2aba1'][i%3],x-.54,.765,z-.04,.24,.025,.29);
    chair(x,feet-.25,0,i===0?'#737a74':C.seat);
    });
  }
  function bookcase(x,z,w=2.55) {
    return furniture(x,z,()=>{
    box(C.woodDark,x,.7,z,w,1.4,.32);
    box(C.woodEdge,x,.72,z+.18,w-.11,1.32,.025);
    for(let shelf=0;shelf<3;shelf++) {
      const y=.14+shelf*.43;
      box(C.wood,x,y,z+.07,w,.055,.47);
      for(let b=0;b<10;b++) {
        const h=.23+(b%3)*.035;
        box([C.charcoal,C.terra,'#b7aa8e','#949d97',C.ivory][b%5],x-w/2+.18+b*(w-.28)/10,y+.03+h/2,z+.12,.12,h,.21);
      }
    }
    box(C.wood,x,1.43,z,w,.065,.43);
    });
  }

  function partition(room,x1,z1,x2,z2,{low=false}={}) {
    const w=Math.abs(x2-x1)||.065,d=Math.abs(z2-z1)||.065,x=(x1+x2)/2,z=(z1+z2)/2;
    wallFootprints.push({room,...mapPoint(x,z),width:w*SPREAD,depth:d*SPREAD,minX:(x-w/2)*SPREAD+OFFSET_X,maxX:(x+w/2)*SPREAD+OFFSET_X,minZ:(z-d/2)*SPREAD+OFFSET_Z,maxZ:(z+d/2)*SPREAD+OFFSET_Z});
    box(C.wall,x,.11,z,w,.22,d);
    box(C.woodEdge,x,.235,z,w,.035,d+.014);
    if(low)return;
    box('glass',x,.86,z,w,1.20,d*.32);
    box(C.metal,x,1.48,z,w,.035,d*.75);
    [[x1,z1],[x2,z2]].forEach(([px,pz])=>box(C.metal,px,.85,pz,.026,1.27,.026));
  }
  function label(text,x,z,width=2.5,action=null) {
    if(typeof document==='undefined')return;
    const canvas=document.createElement('canvas');canvas.width=768;canvas.height=128;
    const context=canvas.getContext('2d');if(!context)return;
    context.clearRect(0,0,768,128);context.fillStyle='#585d55';context.font='600 56px sans-serif';context.textAlign='center';context.textBaseline='middle';context.fillText(text,384,64,730);
    const texture=new THREE.CanvasTexture(canvas);texture.colorSpace=THREE.SRGBColorSpace;
    const material=new THREE.MeshBasicMaterial({map:texture,transparent:true,depthWrite:false,side:THREE.DoubleSide});
    const geometry=new THREE.PlaneGeometry(width,.42),sign=new THREE.Mesh(geometry,material),p=localPoint(x,z);
    sign.position.set(p.x,.046,p.z);sign.rotation.x=-Math.PI/2;if(action)sign.userData.zone=action;
    group.add(sign);owned.push(geometry,material,texture);
  }

  // Solid plinth and restrained board seams; every walking position is on one floor.
  box('#c7c0b5',8,-.16,5,16,.29,10);
  box(C.floor,8,-.025,5,15.95,.05,9.95);
  for(let row=0;row<24;row++) {
    const z=.25+row*.4;box(C.seam,8,.001,z,15.85,.002,.009);
    for(let j=0;j<4;j++)box(C.seam,.8+j*4+(row%3)*.85,.002,z+.20,.007,.002,.39);
  }
  // Two exterior walls remain cut away toward the viewer; rooms share one building.
  box(C.wall,8,.80,.12,16,1.60,.18);box(C.wall,.12,.80,5,.18,1.60,10);
  box(C.ivory,8,1.625,.12,16,.05,.23);box(C.ivory,.12,1.625,5,.23,.05,10);
  box(C.woodDark,8,.08,.235,15.7,.10,.025);box(C.woodDark,.235,.08,5,.025,.10,9.7);
  [2.1,5.6,9.1,13.4].forEach(x=>{
    box(C.charcoal,x,1.03,.225,2.3,.85,.045);
    box('#c6d3cf',x,1.04,.255,2.18,.73,.015);
    box(C.ivory,x,1.04,.27,.04,.74,.018);
    box(C.ivory,x,.63,.29,2.44,.065,.20);
  });
  // Physical activity board: quiet decoration, with no fabricated status numbers.
  resource='work';
  box(C.woodDark,7.55,.88,.55,4.25,1.03,.10);
  box(C.ivory,7.55,.89,.61,4.12,.91,.035);
  for(let i=0;i<12;i++)box([C.wood,C.rugDark,'#c6b3a4'][i%3],5.9+(i%6)*.64,.66+Math.floor(i/6)*.33,.639,.37,.22,.009);
  resource=null;
  DESKS.forEach(([x,z],i)=>desk(x,z,i));
  // Shared desk rugs mark work areas without closing off the floor.
  rug(2.4,2.30,2.0,2.0,'#d4d1c6');rug(7.5,2.58,6.9,2.05);
  rug(2.2,5.03,2.0,1.96,'#d8d2c4');rug(7.5,5.23,6.9,1.96);
  rug(6.2,7.65,2.0,2.0);rug(9.9,7.65,2.0,2.0,'#d6d1c4');
  [[.9,1.0,1.1],[3.5,1.2,.8],[10.9,2.1,.85],[10.9,4.75,.85],[3.35,4.65,.75],[10.95,7.65,.9]].forEach(p=>plant(...p));
  // Open meeting zone: table footprint x12.23..14.20, z2.10..2.88.
  zone='meeting';
  rug(13.4,2.55,3.3,2.9,'#cbcfc7');
  box(C.woodEdge,13.215,.66,2.49,1.97,.08,.78);box(C.wood,13.215,.715,2.49,1.97,.03,.78);
  [-.65,.65].forEach(dx=>box(C.charcoal,13.215+dx,.33,2.49,.07,.64,.52));
  [[12.68,1.95,Math.PI],[13.90,1.95,Math.PI],[12.68,3.50,0],[13.9,3.50,0],[11.93,2.8,Math.PI/2]].forEach(([x,z,a])=>chair(x,z,a));
  chair(14.65,2.50,-Math.PI/2);
  box(C.paper,13.22,.738,2.49,.4,.016,.29,.12);mug(12.65,.732,2.5);mug(13.9,.732,2.5);
  box(C.charcoal,13.25,.94,1.01,1.55,.84,.08);mesh('box','#a1aca7',13.25,.96,1.06,1.40,.66,.015,0,true);
  plant(15.03,1.05,.95);plant(15.05,3.55,.85);
  // Library furniture sits east of the x11.90 walking line; reading stop z6.7 is clear.
  zone=null;
  rug(13.65,5.52,3.05,2.01,'#ded8cd');resource='processes';bookcase(13.70,4.78,2.65);resource=null;
  chair(13.07,6.15,0,'#a58e76');
  cylinder(C.wood,14.15,.50,6.02,.66,.065);cylinder(C.charcoal,14.15,.25,6.02,.07,.48);
  mug(14.25,.535,6.04);box(C.paper,14.02,.543,6.02,.20,.012,.25,-.18);plant(15.08,5.95,.82);
  // Team lounge: route z9.0, x4.5 and stop (4.0,8.0) remain free.
  zone='team';
  rug(2.42,8.01,3.42,1.93,'#c7c8bf');
  box(C.charcoal,1.93,.29,7.5,1.88,.42,.67);box('#92998f',1.93,.52,7.26,1.88,.51,.16);
  [-.90,.90].forEach(dx=>box('#7d877b',1.93+dx,.48,7.49,.15,.43,.68));
  [-.56,0,.56].forEach(dx=>box('#a3aa9e',1.93+dx,.48,7.52,.52,.16,.48));
  box(C.ivory,1.35,.64,7.36,.30,.29,.12,-.08);box('#c9b593',2.49,.64,7.36,.30,.29,.12,.08);
  chair(3.46,7.45,-Math.PI/2,'#a58e76');chair(3.46,8.55,-Math.PI/2,'#a58e76');
  box(C.woodEdge,2.10,.34,8.25,1.24,.10,.54);box(C.wood,2.10,.40,8.25,1.25,.035,.55);
  [-.49,.49].forEach(dx=>box(C.charcoal,2.10+dx,.17,8.25,.05,.31,.35));
  box(C.charcoal,1.83,.433,8.25,.33,.026,.24);mug(2.34,.42,8.25);plant(.95,8.40,.78);
  // Café: counter north of the z8.1 pause positions; no furniture on z8.9 aisle.
  zone=null;
  rug(13.65,7.85,3.17,1.94,'#d8d9d1');
  box(C.woodEdge,13.63,.40,7.28,2.85,.78,.61);box(C.ivory,13.63,.82,7.28,2.94,.09,.67);
  for(let i=0;i<3;i++){box('#c6c9c0',12.68+i*.94,.44,7.60,.88,.64,.022);box(C.metal,12.68+i*.94,.63,7.62,.18,.022,.025);}
  box(C.charcoal,12.62,1.03,7.22,.42,.38,.34);box(C.metal,12.62,1.07,7.405,.31,.18,.025);
  mug(12.56,.87,7.43);mug(14.57,.87,7.37,C.terra);
  box(C.metal,13.66,.873,7.28,.57,.018,.36);box('#a9b4af',13.66,.886,7.28,.45,.014,.26);
  cylinder(C.metal,13.77,1.02,7.15,.035,.29);box(C.metal,13.72,1.16,7.15,.13,.035,.035);
  cylinder(C.wood,12.72,.50,8.40,.55,.07);cylinder(C.charcoal,12.72,.25,8.40,.07,.48);
  mug(12.61,.54,8.40);chair(13.72,8.32,-Math.PI/2);plant(15.02,8.32,.85);
  // A small generic entry mat is the only branding; geometry avoids texture/font I/O.
  rug(5.46,9.47,1.02,.45,'#8c9087');
  // Steve and meeting rooms use the existing real doorways and walking graph.
  zone=null;
  partition('steve',3.95,.86,3.95,2.70);
  partition('steve',.77,3.74,1.67,3.74);partition('steve',3.27,3.74,4.04,3.74);
  zone='meeting';
  partition('meeting',11.55,.77,11.55,3.98);
  partition('meeting',11.55,3.95,12.43,3.95);partition('meeting',13.55,3.95,15.28,3.95);
  // Library and café open onto the shared right aisle. No wall crosses x11.75.
  zone=null;
  partition('library',12.2,4.48,15.4,4.48);partition('library',15.4,4.48,15.4,6.95);
  partition('library',12.12,4.48,12.12,4.68);
  partition('cafe',12.2,6.95,15.4,6.95);partition('cafe',15.4,6.95,15.4,9.3);
  partition('cafe',12.05,6.95,12.05,7.55);
  partition('cafe',12.2,9.40,15.4,9.40,{low:true});
  // Lounge has a wide east opening at z7.55..8.50 plus its south walking entrance.
  zone='team';
  partition('lounge',.60,6.95,4.12,6.95);partition('lounge',4.12,6.95,4.12,7.55);
  partition('lounge',4.12,8.50,4.12,8.68);
  partition('lounge',.60,9.35,4.12,9.35,{low:true});
  zone=null;
  label('STEVE · CEO',2.35,1.15,2.5);label('REUNIÕES',13.3,1.38,2.7,'meeting');
  label('EQUIPE',7.5,4.08,2.4,'chat');label('BIBLIOTECA',13.95,6.42,2.6);
  label('LOUNGE',2.28,8.82,2.2,'team');label('CAFÉ',14.2,8.75,1.5);
  // Batch static geometry: draw calls scale with material/shape count, not prop count.
  for(const {geometry,material,transforms,zone:action,resource:resourceAction} of buckets.values()){
    const batch=new THREE.InstancedMesh(geometry,material,transforms.length);
    transforms.forEach((m,i)=>batch.setMatrixAt(i,m));batch.instanceMatrix.needsUpdate=true;
    batch.castShadow=material!==glass;batch.receiveShadow=material!==glass;batch.computeBoundingSphere();if(material===glass)batch.userData.pickThrough=true;if(action)batch.userData.zone=action;if(resourceAction)batch.userData.resource=resourceAction;group.add(batch);
  }
  // Exterior uses physical campus coordinates, independent of the office movement map.
  const exterior=new THREE.Group(),outsideBuckets=new Map();exterior.name='landscaped-campus';campus.add(exterior);
  function outside(shape,color,x,y,z,w,h,d,rx=0,ry=0,rz=0,emissive=false) {
    const geometry=r.geometry(shape),material=typeof color==='string'?r.material(color,emissive):color,key=`${geometry.uuid}:${material.uuid}`;
    let bucket=outsideBuckets.get(key);if(!bucket)outsideBuckets.set(key,bucket={geometry,material,transforms:[]});
    position.set(x,y,z);scale.set(w,h,d);euler.set(rx,ry,rz);quaternion.setFromEuler(euler);matrix.compose(position,quaternion,scale);bucket.transforms.push(matrix.clone());
  }
  const outdoorBox=(color,x,y,z,w,h,d)=>outside('box',color,x,y,z,w,h,d);
  outdoorBox('#d1d0c5',18,-.32,15,36,.20,30);
  // Restrained lawns frame the building, leaving the front entrance and parking paved.
  [[3,13.5,5.65,25],[18,1.95,24,3.65],[32.65,11.2,6.2,16.8],[7.4,22.2,10.8,6.8]].forEach(([x,z,w,d])=>{
    outdoorBox('#879a79',x,-.205,z,w,.035,d);outdoorBox('#a0af8c',x,-.18,z,w-.10,.03,d-.10);
  });
  outdoorBox('#ded8cb',17.6,-.12,19.25,23.8,.18,1.3);
  outdoorBox('#ded8cb',13.9,-.12,24.35,1.8,.18,11.3);
  outdoorBox('#ded8cb',21.7,-.13,20.95,13.8,.16,1.25);
  for(let i=0;i<8;i++)outdoorBox('#c7bfb1',13.9,-.023,20.1+i*1.25,1.75,.006,.018);
  // Parking bay and a separate drive lane. Cars are original low-poly geometry.
  outdoorBox('#c4c4b8',25,-.16,25.2,17.7,.10,8.2);
  outdoorBox('#858d87',25,-.095,25.2,17.2,.035,7.7);
  for(let i=0;i<7;i++)outdoorBox('#e5e3d7',17.5+i*2.45,-.073,24.05,.055,.008,3.9);
  outdoorBox('#e5e3d7',24.85,-.073,22.08,14.75,.008,.055);
  for(let i=0;i<6;i++)outdoorBox('#d9d9cd',18+i*2.7,-.073,28.1,1.35,.008,.055);
  for(let i=0;i<5;i++)outdoorBox('#e9e5da',15.52+i*.36,-.07,21.16,.16,.008,.75);
  function car(x,z,color) {
    outdoorBox(C.charcoal,x,.10,z,1.32,.20,2.90);
    outdoorBox(color,x,.34,z,1.38,.43,2.88);
    outdoorBox(color,x,.67,z+.10,1.20,.39,1.54);
    outdoorBox('#657c7d',x,.71,z-.69,1.05,.27,.025);
    outdoorBox('#73898a',x,.71,z+.89,1.05,.26,.025);
    [-1,1].forEach(side=>{
      outdoorBox('#6c8281',x+side*.613,.72,z+.10,.018,.24,1.27);
      outdoorBox(color,x+side*.628,.72,z+.10,.025,.29,.055);
      [-.91,.91].forEach(dz=>outside('cylinder',C.charcoal,x+side*.68,.105,z+dz,.43,.13,.43,0,0,Math.PI/2));
    });
    [-.44,.44].forEach(dx=>{outdoorBox('#e7e3c9',x+dx,.37,z-1.453,.28,.10,.018);outdoorBox('#ab7a68',x+dx,.36,z+1.453,.25,.095,.018);});
    outdoorBox('#b5b7ac',x,.17,z-1.47,1.05,.075,.04);
  }
  car(18.72,24.07,'#e5e0d4');car(23.62,24.07,'#a4aea0');car(30.97,24.07,'#5c6464');
  function tree(x,z,size=1) {
    outside('cylinder','#85745f',x,.65*size-.15,z,.18*size,1.6*size,.18*size);
    outside('leaf','#7b9472',x,1.95*size,z,1.05*size,1.18*size,1.02*size);
    outside('leaf','#8fa780',x-.36*size,1.73*size,z+.16*size,.68*size,.76*size,.72*size);
    outside('leaf','#a0af8b',x+.30*size,2.12*size,z-.10*size,.67*size,.82*size,.67*size);
    outside('cylinder','#c2b49c',x,-.12,z,1.30*size,.11,1.30*size);
  }
  [[2.2,2.3,1],[3.4,9.0,.85],[2.3,17.5,1.05],[3.0,25.0,.95],[10.0,2.0,.85],[23.0,2.0,.95],[33.2,5.4,1.05],[32.9,14.0,.9],[34.0,20.0,.8],[8.7,23.2,.85],[7.2,28.0,.9]].forEach(p=>tree(...p));
  function bench(x,z) {
    [-.72,.72].forEach(dx=>outdoorBox(C.charcoal,x+dx,.12,z,.065,.58,.43));
    for(let slat=0;slat<4;slat++)outdoorBox(C.wood,x,.43,z-.22+slat*.14,1.86,.065,.10);
    [-.72,.72].forEach(dx=>outdoorBox(C.charcoal,x+dx,.60,z-.27,.055,.78,.055));
    for(let slat=0;slat<3;slat++)outdoorBox(C.wood,x,.62+slat*.14,z-.27,1.86,.10,.055);
  }
  bench(8.5,20.8);bench(31.8,18.4);
  // One scene-owned diffuser material; clock updates cannot affect another campus.
  const diffuser=new THREE.MeshStandardMaterial({color:'#f0e7ce',emissive:'#ffdaa0',emissiveIntensity:0,roughness:.86,flatShading:true});
  owned.push(diffuser);
  const exteriorLighting={material:diffuser,fixtures:[]};
  [[12.6,20.0],[15.2,23.4],[12.6,27.5],[29.8,20.5],[5.1,20.0]].forEach(([x,z],i)=>{
    outside('cylinder',C.charcoal,x,.30,z,.07,.95,.07);
    outside('cylinder',C.charcoal,x,.80,z,.27,.10,.27);
    outside('cylinder',diffuser,x,.74,z,.20,.075,.20);
    exteriorLighting.fixtures.push({id:`path-${i}`,x,y:.74,z,intensity:4,distance:3.8});
  });
  // Two modest posts cover the parking bays, with their pools clear of the office.
  [[20,27.2],[28.5,27.2]].forEach(([x,z],i)=>{
    outside('cylinder',C.charcoal,x,1.04,z,.085,2.42,.085);
    outside('cylinder',C.charcoal,x,-.06,z,.30,.16,.30);
    outdoorBox(C.charcoal,x,2.33,z,.62,.10,.48);
    outdoorBox(diffuser,x,2.26,z,.48,.06,.34);
    exteriorLighting.fixtures.push({id:`parking-${i}`,x,y:2.26,z,intensity:26,distance:7.5});
  });
  // The provided official logo is loaded only from this site's assets directory.
  outdoorBox(C.charcoal,17.0,1.30,20.25,3.74,1.22,.16);
  [-1.2,1.2].forEach(dx=>outdoorBox(C.charcoal,17+dx,.34,20.25,.09,1.05,.09));
  outdoorBox(C.woodEdge,17.0,-.05,20.25,2.80,.22,.50);
  if(typeof document!=='undefined'&&typeof Image!=='undefined') {
    const logoMaterial=new THREE.MeshBasicMaterial({color:'#ffffff',transparent:false,side:THREE.DoubleSide});
    const logoGeometry=new THREE.PlaneGeometry(3.60,1.08),logo=new THREE.Mesh(logoGeometry,logoMaterial);
    logo.name='official-doers-logo';logo.position.set(17.0,1.30,20.338);exterior.add(logo);owned.push(logoGeometry,logoMaterial);
    try {
      const texture=new THREE.TextureLoader().load(new URL('./assets/doers-wordmark.png',import.meta.url).href,loaded=>{if(disposed)loaded.dispose();else{loaded.colorSpace=THREE.SRGBColorSpace;logoMaterial.needsUpdate=true;}},undefined,()=>{if(!disposed)logo.visible=false;});
      // UV crop removes only the supplied image's black padding; letterforms keep aspect.
      texture.repeat.set(1,.30);texture.offset.set(0,.35);texture.colorSpace=THREE.SRGBColorSpace;logoMaterial.map=texture;owned.push(texture);
    } catch {logo.visible=false;}
  }
  for(const {geometry,material,transforms}of outsideBuckets.values()){
    const batch=new THREE.InstancedMesh(geometry,material,transforms.length);transforms.forEach((m,i)=>batch.setMatrixAt(i,m));batch.instanceMatrix.needsUpdate=true;batch.castShadow=true;batch.receiveShadow=true;batch.computeBoundingSphere();exterior.add(batch);
  }
  const hotspots=[{action:'meeting',label:'Reunião',x:13.25,z:2.49,y:.73},{action:'chat',label:'Quadro de atividades',x:7.55,z:.55,y:1.42},{action:'team',label:'Lounge da equipe',x:2.42,z:8.01,y:.5}].map(p=>({...p,...mapPoint(p.x,p.z)}));
  const workSeats=DESKS.map(([x,feet])=>{const anchor=mapPoint(x,feet);return {x:anchor.x,y:0,z:anchor.z-.25,yaw:0,home:{x:anchor.x,z:anchor.z},seatHeight:.48,keyboard:{x:anchor.x,y:.774,z:anchor.z-.93}};});
  return {group:campus,workSeats,exteriorLighting,bounds:{width:36,height:30,minY:-.42,maxY:3.4},focusBounds:{minX:6,maxX:29.2,minZ:4,maxZ:18.5,minY:-.2,maxY:2.2},mapPoint,wallFootprints,hotspots,dispose(){if(disposed)return;disposed=true;campus.removeFromParent();campus.traverse(o=>{if(o.isInstancedMesh)o.dispose();});campus.clear();owned.forEach(o=>o.dispose());r.release();}};
}

/** A feet-origin person, animated only from host-supplied real state. time is seconds. */
export function createOfficeActor(THREE,index=0,appearance) {
  const r=resources(THREE),group=new THREE.Group(),body=new THREE.Group();group.add(body);
  const i=Number.isFinite(Number(index))?((Math.trunc(Number(index))%10)+10)%10:0;
  const {
    skin,hair,shirt:top,pants,hairstyle,accessory,outfit,headwear,beard,
    gender,makeup,jewelry,sleeves,arm_accessory:armAccessory,bottom,footwear,shoe_color:shoeColor,
  }=normalizeAgentAppearance(appearance,i);
  const style=AVATAR_STYLE[gender];
  const gold='#dca354', cream='#ebe9df';
  // Actor materials are owned independently so replacing appearances releases old colors.
  const materials=new Map();
  function material(color){
    if(!materials.has(color))materials.set(color,new THREE.MeshStandardMaterial({color,roughness:.86,metalness:0,flatShading:true}));
    return materials.get(color);
  }
  group.name=`doers-person-${i}`;
  function add(parent,shape,color,x,y,z,w,h,d) {
    const m=new THREE.Mesh(r.geometry(shape),material(color));m.position.set(x,y,z);m.scale.set(w,h,d);m.castShadow=true;m.receiveShadow=true;parent.add(m);return m;
  }
  function tint(color,target,amount){
    return `#${new THREE.Color(color).lerp(new THREE.Color(target),amount).getHexString()}`;
  }
  function limb(x,y,length,color,width,name,lowerColor=color) {
    const pivot=new THREE.Group();pivot.position.set(x,y,0);pivot.name=`avatar-${name}`;body.add(pivot);
    const upper=add(pivot,'box',color,0,-length/4,0,width,length/2,width);
    const joint=new THREE.Group();joint.position.y=-length/2;joint.name=`avatar-${name.includes('leg')?'knee':'elbow'}-${name.startsWith('left')?'left':'right'}`;pivot.add(joint);
    const lower=add(joint,'box',lowerColor,0,-length/4,0,width,length/2,width);
    return {pivot,joint,upper,lower};
  }
  const isDress=outfit==='dress',isSkirt=outfit==='skirt',isBlazer=outfit==='blazer';
  const isCardigan=outfit==='cardigan',isScrubs=outfit==='scrubs';
  const separates=isDress||isSkirt;
  const bottomFit=BOTTOM_FITS[bottom];
  const seam=tint(pants,cream,.32), shadow=tint(pants,'#252428',.32);
  function addLeg(side,sign){
    const leg=limb(sign*.09,.46,.37,pants,bottomFit.thigh,`${side}-leg`,bottom==='shorts'?skin:pants);
    const shin=new THREE.Group();
    leg.joint.add(shin);
    shin.add(leg.lower);
    leg.lower.scale.x=leg.lower.scale.z=bottomFit.shin;
    leg.upper.name=`avatar-bottom-${bottom}-thigh`;
    leg.lower.name=`avatar-bottom-${bottom}-shin`;
    if(bottom==='jeans'){
      for(const [parent,width] of [[leg.pivot,bottomFit.thigh],[shin,bottomFit.shin]]){
        add(parent,'box',seam,sign*width*.38,-.093,-width/2-.002,.008,.181,.006).name='avatar-bottom-jeans-seam';
      }
      add(shin,'box',seam,0,-.165,0,bottomFit.shin+.008,.023,bottomFit.shin+.008).name='avatar-bottom-jeans-cuff';
    }else if(bottom==='chinos'){
      for(const [parent,width] of [[leg.pivot,bottomFit.thigh],[shin,bottomFit.shin]]){
        add(parent,'box',shadow,0,-.092,-width/2-.001,.009,.171,.005).name='avatar-bottom-chinos-crease';
      }
      const pocket=add(leg.pivot,'box',seam,sign*.025,-.038,-bottomFit.thigh/2-.002,.009,.055,.007);
      pocket.rotation.z=sign*-.48;
      pocket.name='avatar-bottom-chinos-pocket';
    }else if(bottom==='shorts'){
      add(leg.pivot,'box',seam,0,-.169,0,.137,.029,.137).name='avatar-bottom-shorts-cuff';
    }else if(bottom==='cargo'){
      add(leg.pivot,'box',shadow,sign*.041,-.111,-.075,.064,.073,.023).name='avatar-bottom-cargo-pocket';
      add(leg.pivot,'box',seam,sign*.041,-.076,-.089,.069,.018,.013).name='avatar-bottom-cargo-flap';
      add(leg.pivot,'box',shadow,sign*.071,-.106,-.008,.022,.076,.094).name='avatar-bottom-cargo-pocket';
    }else if(bottom==='leggings'){
      for(const [parent,width] of [[leg.pivot,bottomFit.thigh],[shin,bottomFit.shin]]){
        add(parent,'box',seam,sign*width*.47,-.093,-width/2-.001,.013,.181,.005).name='avatar-bottom-leggings-panel';
      }
    }
    const foot=new THREE.Group();
    foot.position.z=-.035;
    foot.name=`avatar-foot-${side}`;
    leg.joint.add(foot);
    if(footwear==='original'){
      add(foot,'box',shoeColor,0,0,0,.13,.09,.22).name='avatar-shoe-original';
    }else{
      const athletic=footwear==='sneakers'||footwear==='high_tops';
      const lifted=footwear==='high_tops'||footwear==='boots';
      const shoeTrim=tint(shoeColor,athletic?cream:'#1e1a1a',athletic?.72:.47);
      const width=footwear==='boots'?.147:athletic?.139:.124;
      const depth=footwear==='boots'?.234:athletic?.228:.216;
      add(foot,'box',shoeTrim,0,-.032,0,width+.007,.026,depth+.009).name=`avatar-shoe-${footwear}-sole`;
      add(foot,'box',shoeColor,0,.003,0,width,.053,depth).name=`avatar-shoe-${footwear}-upper`;
      if(lifted){
        add(foot,'box',shoeColor,0,footwear==='boots'?.078:.061,.028,width-.005,footwear==='boots'?.114:.075,.135).name=`avatar-shoe-${footwear}-ankle`;
      }
      if(athletic){
        add(foot,'box',shoeTrim,0,.028,-.084,width-.014,.013,.048).name=`avatar-shoe-${footwear}-toe`;
        for(const z of [-.056,-.037,-.018])add(foot,'box',cream,0,.034,z,.059,.009,.008).name=`avatar-shoe-${footwear}-lace`;
      }else if(footwear==='loafers'){
        add(foot,'box',shoeTrim,0,.032,-.037,width+.002,.013,.035).name='avatar-shoe-loafers-strap';
        add(foot,'box',gold,0,.041,-.039,.040,.009,.013).name='avatar-shoe-loafers-buckle';
      }else{
        add(foot,'box',shoeTrim,sign*(width/2-.002),.07,.039,.012,.078,.053).name='avatar-shoe-boots-panel';
        add(foot,'box',gold,sign*width/2,.095,.047,.015,.013,.026).name='avatar-shoe-boots-buckle';
      }
    }
    return {...leg,shin,foot};
  }
  const leftLeg=addLeg('left',-1),rightLeg=addLeg('right',1);
  const topFit=TOP_FITS[outfit];
  const torsoShape=gender==='classic'&&(separates||isCardigan)?'softTorso':style.torso;
  const torsoWidth=(isBlazer?.386:isScrubs?.373:topFit?.width??.36)*style.width;
  const torsoHeight=separates?.34:isBlazer||isCardigan?.425:.40;
  add(body,torsoShape,top,0,separates?.685:.65,0,torsoWidth,torsoHeight,.23).name='avatar-torso';
  let skirt,seatedSkirt;
  if(outfit==='suit'){
    add(body,'box','#ebe9df',0,.735,-.122,.12,.25,.025);
    add(body,'box','#41494b',0,.735,-.139,.025,.19,.014);
    const left=add(body,'box','#e1dbce',-.084,.75,-.14,.025,.21,.015);left.rotation.z=-.55;
    const right=add(body,'box','#e1dbce',.084,.75,-.14,.025,.21,.015);right.rotation.z=.55;
  }else if(outfit==='hoodie'){
    add(body,'box',top,0,.885,.065,.29,.16,.20);
    add(body,'box','#d9d2c4',-.045,.775,-.126,.012,.12,.015);
    add(body,'box','#d9d2c4',.045,.775,-.126,.012,.12,.015);
    add(body,'box','#d9d2c4',0,.54,-.126,.20,.085,.012);
    add(body,'box',top,0,.545,-.136,.17,.055,.012);
  }else if(outfit==='polo'){
    for(const side of [-1,1]){const collar=add(body,'box','#e6ded1',side*.055,.835,-.129,.07,.035,.018);collar.rotation.z=side*.35;}
    add(body,'box','#e6ded1',0,.78,-.128,.016,.08,.016);
    for(const y of [.79,.755])add(body,'box',C.charcoal,0,y,-.14,.01,.01,.01);
  }else if(outfit==='jacket'){
    add(body,'box','#ebe9df',0,.7,-.124,.14,.29,.016);
    for(const side of [-1,1]){
      add(body,'box',top,side*.105,.69,-.143,.065,.32,.022);
      const collar=add(body,'box','#e6ded1',side*.066,.8,-.155,.026,.12,.012);collar.rotation.z=side*.42;
      add(body,'box',C.charcoal,side*.12,.59,-.158,.06,.012,.012);
    }
    add(body,'box',C.charcoal,0,.66,-.141,.012,.20,.012);
  }else if(outfit==='vest'){
    add(body,'box','#ebe9df',0,.80,-.125,.13,.11,.016);
    for(const side of [-1,1]){const edge=add(body,'box','#d9d2c4',side*.044,.80,-.144,.014,.13,.012);edge.rotation.z=side*.6;}
    for(const y of [.70,.64,.58])add(body,'box','#e6ded1',0,y,-.132,.014,.014,.012);
  }else if(outfit==='overalls'){
    add(body,'box',pants,0,.60,-.13,.30,.26,.025);
    for(const side of [-1,1]){
      add(body,'box',pants,side*.105,.77,-.133,.045,.19,.025);
      add(body,'box','#e6ded1',side*.105,.735,-.151,.022,.022,.012);
    }
    add(body,'box','#e6ded1',0,.62,-.147,.15,.09,.012);
    add(body,'box',pants,0,.628,-.156,.125,.065,.012);
  }else if(separates){
    const skirtColor=isDress?top:pants;
    const hemWidth=(isDress?.49:.43)*style.width;
    skirt=new THREE.Group();
    seatedSkirt=new THREE.Group();
    skirt.position.y=.51;
    body.add(skirt);
    const length=isDress?.31:.283;
    add(skirt,'skirt',skirtColor,0,-length/2,0,hemWidth,length,.29).name=`avatar-outfit-${outfit}-flare`;
    const drape=add(seatedSkirt,'skirtDrape',skirtColor,0,.489,-.13,.323,.174,hemWidth*.81);
    drape.rotation.y=-Math.PI/2;
    drape.name=`avatar-outfit-${outfit}-drape`;
    const beltColor='#453b38';
    add(skirt,'skirtBelt',beltColor,0,-.01,0,hemWidth*.73,.034,.233).name='avatar-outfit-waistband';
    add(skirt,'box',gold,0,-.01,-.121,.048,.026,.012).name='avatar-outfit-buckle';
    add(seatedSkirt,'box',beltColor,0,.531,-.109,hemWidth*.68,.023,.037).name='avatar-outfit-waistband';
    add(seatedSkirt,'box',gold,0,.531,-.128,.048,.019,.01).name='avatar-outfit-buckle';
    if(isDress){
      add(body,'sphere',skin,0,.845,-.108,.089,.04,.022).name='avatar-outfit-dress-neckline';
    }else{
      add(body,'box',cream,0,.825,-.122,.138,.027,.017).name='avatar-outfit-skirt-collar';
      for(const side of [-1,1]){
        const pleat=add(skirt,'box',beltColor,side*hemWidth*.19,-length*.57,-.12,.009,length*.68,.008);
        pleat.rotation.set(.14,0,side*.12);
        pleat.name='avatar-outfit-skirt-pleat';
      }
    }
  }else if(isBlazer){
    add(body,'box',cream,0,.71,-.118,.126,.321,.024).name='avatar-outfit-blazer-inset';
    const lapelColor=`#${new THREE.Color(top).lerp(new THREE.Color('#151c27'),.36).getHexString()}`;
    for(const side of [-1,1]){
      const lapel=add(body,'lapel',lapelColor,side*.079,.757,-.144,.10,.198,.017);
      lapel.scale.x*=side;
      lapel.name='avatar-outfit-blazer-lapel';
      add(body,'box',lapelColor,side*torsoWidth*.29,.562,-.124,.078,.022,.02).name='avatar-outfit-blazer-pocket';
    }
    add(body,'box',cream,torsoWidth*.29,.752,-.127,.066,.021,.021).name='avatar-outfit-blazer-square';
    add(body,'leaf',gold,.02,.603,-.149,.013,.013,.008).name='avatar-outfit-blazer-button';
  }else if(isCardigan){
    const knit=`#${new THREE.Color(top).lerp(new THREE.Color('#eee0d1'),.37).getHexString()}`;
    add(body,'box',knit,0,.457,-.013,torsoWidth*.83,.044,.221).name='avatar-outfit-cardigan-hem';
    add(body,'box',cream,0,.794,-.120,.112,.14,.022).name='avatar-outfit-cardigan-inset';
    for(const side of [-1,1]){
      const binding=add(body,'box',knit,side*.048,.798,-.141,.025,.14,.018);
      binding.rotation.z=side*-.52;
      binding.name='avatar-outfit-cardigan-binding';
    }
    add(body,'box',knit,0,.596,-.121,.052,.268,.019).name='avatar-outfit-cardigan-placket';
    for(const y of [.72,.66,.60,.54])add(body,'leaf','#604c3f',0,y,-.138,.012,.012,.007).name='avatar-outfit-cardigan-button';
  }else if(isScrubs){
    for(const side of [-1,1]){
      const binding=add(body,'box',cream,side*.036,.813,-.121,.018,.103,.012);
      binding.rotation.z=side*-.70;
      binding.name='avatar-outfit-scrubs-vneck';
    }
    const pocketColor=`#${new THREE.Color(top).lerp(new THREE.Color('#152034'),.26).getHexString()}`;
    add(body,'box',pocketColor,torsoWidth*.30,.70,-.121,.087,.076,.019).name='avatar-outfit-scrubs-pocket';
    add(body,'box',cream,torsoWidth*.30,.735,-.134,.085,.012,.01).name='avatar-outfit-scrubs-pocket-edge';
    add(body,'box',cream,-torsoWidth*.28,.665,-.125,.053,.026,.015).name='avatar-outfit-scrubs-badge';
  }else if(outfit==='streetwear'){
    const dark=tint(top,'#231e26',.54);
    add(body,'box',dark,0,.736,-.118,.224,.123,.018).name='avatar-outfit-streetwear-print';
    const slash=add(body,'box',cream,-.029,.736,-.131,.083,.025,.01);
    slash.rotation.z=.55;
    slash.name='avatar-outfit-streetwear-print';
    add(body,'box','#c88462',.054,.739,-.131,.040,.050,.01).name='avatar-outfit-streetwear-print';
    add(body,'box',dark,0,.468,0,torsoWidth*.93,.035,.236).name='avatar-outfit-streetwear-hem';
  }else if(outfit==='sport'){
    const contrast=tint(top,cream,.62);
    add(body,'box',contrast,0,.759,-.118,torsoWidth*.86,.044,.013).name='avatar-outfit-sport-stripe';
    add(body,'box',cream,0,.723,-.118,torsoWidth*.86,.012,.013).name='avatar-outfit-sport-stripe';
    add(body,'box',contrast,0,.831,-.118,.119,.037,.019).name='avatar-outfit-sport-collar';
    for(const side of [-1,1])add(body,'box',tint(top,'#283b44',.34),side*torsoWidth*.355,.598,-.117,.041,.215,.011).name='avatar-outfit-sport-panel';
  }else if(outfit==='denim'){
    const topstitch=tint(top,'#e4c298',.47), pocket=tint(top,'#24272d',.28);
    add(body,'box',topstitch,0,.649,-.119,.016,.379,.016).name='avatar-outfit-denim-placket';
    for(const side of [-1,1]){
      const collar=add(body,'box',pocket,side*.06,.816,-.13,.067,.038,.022);
      collar.rotation.z=side*.30;
      collar.name='avatar-outfit-denim-collar';
      const x=side*torsoWidth*.27;
      add(body,'box',pocket,x,.734,-.121,.091,.069,.017).name='avatar-outfit-denim-pocket';
      add(body,'box',topstitch,x,.761,-.131,.092,.015,.012).name='avatar-outfit-denim-pocket';
      add(body,'leaf',gold,x,.752,-.137,.009,.009,.008).name='avatar-outfit-denim-rivet';
    }
    for(const y of [.77,.70,.63,.56])add(body,'leaf',gold,0,y,-.13,.010,.010,.009).name='avatar-outfit-denim-button';
  }else if(outfit==='linen'){
    const binding=tint(top,cream,.48);
    const notch=add(body,'box',skin,0,.815,-.122,.096,.063,.014);
    notch.name='avatar-outfit-linen-neckline';
    for(const side of [-1,1]){
      const collar=add(body,'box',binding,side*.045,.815,-.134,.066,.018,.012);
      collar.rotation.z=side*.43;
      collar.name='avatar-outfit-linen-collar';
    }
    add(body,'box',binding,0,.694,-.120,.026,.189,.014).name='avatar-outfit-linen-placket';
    for(const y of [.768,.712,.656])add(body,'leaf',cream,0,y,-.130,.011,.009,.008).name='avatar-outfit-linen-button';
    add(body,'box',binding,torsoWidth*.25,.702,-.122,.085,.015,.015).name='avatar-outfit-linen-pocket';
  }else if(outfit==='turtleneck'){
    const collar=tint(top,'#39333b',.29),rib=tint(top,cream,.25);
    add(body,'cylinder',collar,0,.879,0,.164,.083,.164).name='avatar-outfit-turtleneck-collar';
    for(const x of [-.048,-.024,0,.024,.048]){
      const z=-Math.sqrt(.076**2-x**2);
      add(body,'box',rib,x,.880,z,.009,.064,.012).name='avatar-outfit-turtleneck-rib';
    }
    add(body,'box',collar,0,.477,0,torsoWidth*.89,.045,.232).name='avatar-outfit-turtleneck-hem';
  }else if(outfit==='blouse'){
    const ribbon=tint(top,cream,.57);
    for(const side of [-1,1]){
      const loop=add(body,'sphere',ribbon,side*.036,.806,-.133,.042,.023,.013);
      loop.rotation.z=side*.32;
      loop.name='avatar-outfit-blouse-bow';
      const tail=add(body,'box',ribbon,side*.022,.759,-.132,.027,.088,.012);
      tail.rotation.z=side*.34;
      tail.name='avatar-outfit-blouse-bow';
      add(body,'box',tint(top,'#44373c',.31),side*torsoWidth*.28,.640,-.117,.012,.18,.009).name='avatar-outfit-blouse-seam';
    }
    add(body,'sphere',cream,0,.799,-.149,.019,.020,.012).name='avatar-outfit-blouse-knot';
  }else if(outfit==='knit'){
    const rib=tint(top,cream,.39);
    add(body,'box',rib,0,.835,-.123,.140,.029,.014).name='avatar-outfit-knit-collar';
    for(const x of [-.07,0,.07]){
      for(const side of [-1,1])for(const y of [.63,.698,.766]){
        const stitch=add(body,'box',rib,x+side*.012,y,-.120,.015,.040,.011);
        stitch.rotation.z=side*.56;
        stitch.name='avatar-outfit-knit-stitch';
      }
    }
    add(body,'box',rib,0,.471,0,torsoWidth*.89,.041,.235).name='avatar-outfit-knit-hem';
  }else add(body,'box',i%2?'#e1dbce':'#cad5cd',0,.82,-.125,.11,.055,.025);
  const sleeveColor=outfit==='vest'?cream:top;
  const sleeveStyle=sleeves==='original'?topFit?.sleeves??'original':sleeves;
  const shoulder=style.arm+(isBlazer?.012:(topFit?.armExtra??0)*.32);
  const armWidth=style.armWidth+(isBlazer?.018:topFit?.armExtra??0);
  const bareUpper=sleeveStyle==='sleeveless'||sleeveStyle==='short';
  const bareLower=sleeveStyle!=='long'&&(sleeveStyle!=='original'||isScrubs||isDress);
  const sleeveTrim=isScrubs?cream:tint(sleeveColor,cream,.32);
  function addArm(side,sign){
    const arm=limb(sign*shoulder,.81,.28,bareUpper?skin:sleeveColor,armWidth,`${side}-arm`,bareLower?skin:sleeveColor);
    const skinWidth=style.armWidth*.83;
    if(bareUpper)arm.upper.scale.x=arm.upper.scale.z=sleeveStyle==='sleeveless'?skinWidth*1.09:skinWidth;
    if(bareLower&&sleeveStyle!=='original')arm.lower.scale.x=arm.lower.scale.z=skinWidth;
    if(sleeveStyle==='original'){
      if(isScrubs||isCardigan){
        const cuff=isScrubs?arm.pivot:arm.joint;
        add(cuff,'box',isScrubs?cream:top,0,-.126,0,armWidth+.018,.032,armWidth+.018).name=`avatar-outfit-${outfit}-cuff`;
      }
    }else if(sleeveStyle==='short'){
      add(arm.pivot,'box',sleeveColor,0,-.047,0,armWidth,.094,armWidth).name='avatar-sleeves-short';
      add(arm.pivot,'box',sleeveTrim,0,-.088,0,armWidth+.005,.018,armWidth+.005).name='avatar-sleeves-short-cuff';
    }else if(sleeveStyle==='rolled'){
      add(arm.joint,'box',sleeveColor,0,-.017,0,armWidth,.036,armWidth).name='avatar-sleeves-rolled';
      add(arm.joint,'box',sleeveTrim,0,-.039,0,armWidth+.017,.041,armWidth+.017).name='avatar-sleeves-rolled-cuff';
    }else if(sleeveStyle==='long'){
      add(arm.joint,'box',sleeveTrim,0,-.124,0,armWidth+.009,.028,armWidth+.009).name='avatar-sleeves-long-cuff';
    }else{
      arm.upper.name='avatar-sleeves-sleeveless';
    }
    add(arm.joint,'sphere',skin,0,-.16,0,.066,.075,.066).name=`avatar-hand-${side}`;
    return arm;
  }
  const leftArm=addArm('left',-1),rightArm=addArm('right',1);
  const wrist=rightArm.lower.scale.x+.025;
  if(armAccessory==='watch'){
    add(rightArm.joint,'box','#393635',0,-.122,0,wrist,.036,wrist).name='avatar-arm-watch-band';
    add(rightArm.joint,'sphere','#a3aeb2',0,-.122,-wrist/2,.037,.038,.019).name='avatar-arm-watch-bezel';
    add(rightArm.joint,'sphere','#283840',0,-.122,-wrist/2-.015,.026,.027,.009).name='avatar-arm-watch-face';
    add(rightArm.joint,'box','#e0ece8',.003,-.114,-wrist/2-.023,.006,.022,.003).name='avatar-arm-watch-hand';
  }else if(armAccessory==='bracelet'){
    add(rightArm.joint,'box',gold,0,-.124,0,wrist,.026,wrist).name='avatar-arm-bracelet-band';
    add(rightArm.joint,'leaf','#568984',0,-.123,-wrist/2-.005,.024,.019,.017).name='avatar-arm-bracelet-stone';
  }else if(armAccessory==='tattoo'){
    const ink=tint(skin,'#22242d',.79);
    const y=bareLower?-.072:-.174;
    const z=bareLower?-(rightArm.lower.scale.z/2+.003):-.065;
    for(const side of [-1,1]){
      const stroke=add(rightArm.joint,'box',ink,side*.012,y,z,.008,.044,.006);
      stroke.rotation.z=side*.55;
      stroke.name='avatar-arm-tattoo';
    }
    add(rightArm.joint,'leaf',ink,0,y-.024,z,.007,.006,.005).name='avatar-arm-tattoo-dot';
  }
  add(body,'cylinder',skin,0,.89,0,.10,.12,.10);
  if(jewelry==='necklace'){
    const links=[[.071,.902,-.051],[.080,.870,-.119],[.049,.819,-.158],[0,.795,-.162]];
    for(const side of [-1,1])for(let i=1;i<links.length;i++){
      const from=new THREE.Vector3(side*links[i-1][0],...links[i-1].slice(1));
      const to=new THREE.Vector3(side*links[i][0],...links[i].slice(1));
      const delta=to.clone().sub(from),length=delta.length();
      const center=from.addScaledVector(delta,.5);
      const link=add(body,'box',gold,center.x,center.y,center.z,.011,length+.006,.011);
      link.quaternion.setFromUnitVectors(new THREE.Vector3(0,1,0),delta.normalize());
      link.name='avatar-necklace-chain';
    }
    add(body,'leaf',gold,0,.782,-.165,.023,.028,.013).name='avatar-necklace-pendant';
    add(body,'leaf','#568984',0,.780,-.176,.012,.015,.006).name='avatar-necklace-stone';
  }
  const head=new THREE.Group();head.position.set(0,1.04,0);body.add(head);
  add(head,style.head,skin,0,0,0,style.headWidth,.31,.28).name='avatar-head';
  const headOffset=(style.headWidth-.31)/2;
  if(jewelry==='studs'||jewelry==='hoops')for(const side of [-1,1]){
    add(head,'leaf',skin,side*(.155+headOffset),-.054,-.062,.036,.065,.043).name='avatar-ear';
    const stud=jewelry==='studs';
    const earring=add(head,stud?'leaf':'ring',gold,side*(.163+headOffset),stud?-.064:-.102,-.108,
      stud?.016:.046,stud?.016:.062,stud?.013:.055);
    earring.rotation.y=side*.23;
    earring.name=`avatar-earring-${jewelry}`;
  }
  if(hairstyle!=='bald'){
    // A fitted box shell follows the head. The shared hairline stays above the
    // eyes; side and rear panels sit outside the skin, independent of roster slot.
    add(head,'box',hair,0,.165,.004,.35+headOffset*2,.07,.312).name='avatar-hair-top';
    const long=hairstyle==='long',bob=hairstyle==='bob',waves=hairstyle==='waves';
    const sideHeight=long?.326:bob?.29:waves?.236:.09,sideY=.136-sideHeight/2;
    for(const side of [-1,1])add(head,'box',hair,side*(.162+headOffset),sideY,.008,.022,sideHeight,.30).name=side<0?'avatar-hair-left':'avatar-hair-right';
    add(head,'box',hair,0,long?-.045:bob?-.015:waves?-.055:.053,.145,.324+headOffset*2,
      long?.37:bob?.31:waves?.39:.174,.026).name='avatar-hair-back';
    if(hairstyle==='curly'&&headwear==='none')for(const x of [-.105,0,.105])for(const z of [-.08,.07])add(head,'leaf',hair,x,.205,z,.072,.065,.08).name='avatar-hair-curl';
    if(hairstyle==='ponytail'){
      add(head,'leaf',hair,0,.055,.21,.075,.075,.075).name='avatar-hair-knot';
      add(head,'box',hair,0,-.065,.225,.09,.19,.09).name='avatar-hair-tail';
      add(head,'box',C.charcoal,0,.012,.225,.095,.022,.095).name='avatar-hair-tie';
    }
    if(hairstyle==='mohawk'&&headwear==='none')add(head,'box',hair,0,.235,.004,.075,.15,.295).name='avatar-hair-crest';
    if(hairstyle==='bun'){
      add(head,'leaf',hair,0,.17,.156,.098,.094,.073).name='avatar-hair-bun-base';
      add(head,'sphere',hair,0,headwear==='none'?.237:.199,headwear==='none'?.169:.227,.103,.079,.082).name='avatar-hair-bun';
    }
    if(hairstyle==='braids')for(const side of [-1,1]){
      for(let i=0;i<6;i++){
        const braid=add(head,'leaf',hair,side*(.189+headOffset+(i%2)*.011),.097-i*.049,.034-i*.024,.034,.047,.042);
        braid.rotation.z=side*(i%2?.36:-.36);
        braid.name='avatar-hair-braid';
      }
      add(head,'box',gold,side*(.20+headOffset),-.170,-.095,.048,.018,.053).name='avatar-hair-braid-tie';
      add(head,'leaf',hair,side*(.19+headOffset),-.199,-.102,.026,.037,.032).name='avatar-hair-braid-tip';
    }
    if(waves){
      const highlight=`#${new THREE.Color(hair).lerp(new THREE.Color('#a27c55'),.26).getHexString()}`;
      for(const side of [-1,1]){
        const lock=add(head,'waveLock',hair,side*(.213+headOffset),-.073,.057,.115,.432,.219);
        lock.scale.x*=side;
        lock.name='avatar-hair-wave';
        const sweep=add(head,'waveLock',highlight,side*(.208+headOffset),-.082,-.057,.077,.388,.085);
        sweep.scale.x*=side;
        sweep.name='avatar-hair-wave-highlight';
      }
      if(headwear==='none'){
        const fringe=add(head,'leaf',highlight,.025,.178,-.143,.15,.030,.035);
        fringe.rotation.z=.12;
        fringe.name='avatar-hair-wave-fringe';
      }
    }
  }
  const faceZ=style.faceDepth;
  const roundedEyes=gender==='feminine';
  const eyeScale=roundedEyes?.5:1;
  for(const side of [-1,1]){
    add(head,roundedEyes?'sphere':'box','#3b3833',side*style.eyeX,.015,-.145-faceZ,
      style.eyeWidth*eyeScale,style.eyeHeight*eyeScale,.016*eyeScale).name='avatar-eye';
    if(gender==='feminine'){
      const brow=add(head,'box',hair,side*style.eyeX,.063,-.146-faceZ,.052,.010,.010);
      brow.rotation.z=side*-.09;
      brow.name='avatar-brow';
    }
    if(makeup==='blush'){
      const blushColor=`#${new THREE.Color(skin).lerp(new THREE.Color('#c84b67'),.64).getHexString()}`;
      const blush=add(head,'sphere',blushColor,side*.106,-.055,-.143-faceZ,.033,.016,.008);
      blush.rotation.z=side*.14;
      blush.name='avatar-makeup-blush';
    }else if(makeup==='eyeliner'){
      const line=add(head,'box','#2d2331',side*(style.eyeX+.009),.029,-.154-faceZ,.046,.012,.011);
      line.rotation.z=side*.08;
      line.name='avatar-makeup-eyeliner';
      const wing=add(head,'box','#2d2331',side*(style.eyeX+.033),.036,-.152-faceZ,.023,.010,.010);
      wing.rotation.z=side*.36;
      wing.name='avatar-makeup-eyeliner-wing';
    }
  }
  add(head,'box',skin,0,-.034,-.157-faceZ,gender==='feminine'?.039:.055,.06,.035);
  if(makeup==='lipstick'){
    add(head,'sphere','#9d3d54',0,-.096,-.151-faceZ,.043,.016,.009).name='avatar-makeup-lipstick';
    add(head,'box','#713044',0,-.096,-.160-faceZ,.068,.005,.003).name='avatar-makeup-lip-line';
  }else{
    add(head,gender==='feminine'?'sphere':'box','#a26b56',0,-.096,-.147-faceZ,
      gender==='feminine'?.039:.07,gender==='feminine'?.009:.018,.012);
  }
  // One understated accessory gives Steve a distinct silhouette without a name texture.
  if(beard!=='none'){
    const full=beard==='full',stubble=beard==='stubble';
    for(const side of [-1,1])add(head,'box',hair,side*(.116+headOffset),-.094,-.148-faceZ,stubble?.022:.035,.104,stubble?.02:.038).name='avatar-beard-cheek';
    add(head,'box',hair,0,full?-.172:stubble?-.145:-.146,-.15-faceZ,stubble?.20:.24,full?.11:stubble?.024:.06,stubble?.026:.05).name='avatar-beard-chin';
    if(!stubble)for(const side of [-1,1])add(head,'box',hair,side*.032,-.073,-.169-faceZ,.048,.016,.012).name='avatar-beard-moustache';
  }
  if(headwear==='cap'){
    add(head,'box',top,0,.21,.01,.38,.09,.35).name='avatar-headwear-crown';
    add(head,'box',top,0,.17,-.22,.38,.025,.15).name='avatar-headwear-visor';
  }else if(headwear==='beanie'){
    add(head,'box',top,0,.245,.01,.365,.13,.33).name='avatar-headwear-crown';
    add(head,'box',top,0,.17,.01,.39,.05,.355).name='avatar-headwear-cuff';
  }
  if(accessory==='glasses'||accessory==='sunglasses'){
    // Open frames keep the actual eyes visible instead of covering them with
    // opaque lens blocks. Arms run outside even the long hairstyle's side shell.
    for(const x of [-style.eyeX,style.eyeX]){
      if(accessory==='sunglasses')add(head,'box','#293b40',x,.017,-.166-faceZ,.075,.043,.008).name='avatar-sunglasses-lens';
      for(const y of [-.014,.048])add(head,'box',C.charcoal,x,y,-.166-faceZ,.095,.01,.012).name='avatar-glasses-frame';
      for(const side of [-1,1])add(head,'box',C.charcoal,x+side*.0425,.017,-.166-faceZ,.01,.062,.012).name='avatar-glasses-frame';
    }
    add(head,'box',C.charcoal,0,.024,-.166-faceZ,.066+2*(style.eyeX-.08),.01,.012).name='avatar-glasses-bridge';
    for(const side of [-1,1]){
      add(head,'box',C.charcoal,side*(.154+headOffset),.025,-.166-faceZ,.06,.012,.012).name='avatar-glasses-hinge';
      add(head,'box',C.charcoal,side*(.18+headOffset),.025,-.086-faceZ,.012,.012,.16).name='avatar-glasses-arm';
    }
  }else if(accessory==='headphones'){
    const bandY=headwear==='beanie'||hairstyle==='mohawk'&&headwear==='none'?.335:headwear==='cap'?.28:hairstyle==='curly'?.295:hairstyle==='bald'?.18:.225;
    for(const side of [-1,1]){
      add(head,'box',C.charcoal,side*(.21+headOffset),.04,.02,.055,.15,.115).name='avatar-headphones-earcup';
      add(head,'box',C.charcoal,side*(.22+headOffset),(bandY+.04)/2,.02,.025,bandY-.04+.025,.05).name='avatar-headphones-band';
    }
    add(head,'box',C.charcoal,0,bandY,.02,.465+2*headOffset,.025,.05).name='avatar-headphones-top';
  }
  let disposed=false;
  function update({walking=false,working=false,meeting=false,seated=false,time=0,direction}={}) {
    if(disposed)return;
    const t=Number.isFinite(time)?time:0,phase=t*8+i*.7;
    let yaw=null;
    // Host heading uses atan2(dx,dz): 0 means south (+z). Faces are modeled north.
    if(typeof direction==='number'&&Number.isFinite(direction))yaw=direction+Math.PI;
    else if(direction&&typeof direction==='object'){
      const x=Number(direction.x)||0,z=Number(direction.z??direction.y)||0;
      if(Math.hypot(x,z)>.0001)yaw=Math.atan2(-x,-z);
    }
    if(walking&&yaw!==null)group.rotation.y=yaw;
    else if((working||seated)&&!walking)group.rotation.y=0;
    else if(yaw!==null)group.rotation.y=yaw;
    const sitting=!!seated&&!walking, stride=walking?Math.sin(phase)*.52:0;
    if(skirt){
      const next=sitting?seatedSkirt:skirt;
      if(next.parent!==body){
        (sitting?skirt:seatedSkirt).removeFromParent();
        body.add(next);
      }
      skirt.rotation.x=Math.abs(stride)*.26;
      skirt.rotation.z=stride*.17;
    }
    leftLeg.pivot.rotation.x=sitting?Math.PI/2:stride;rightLeg.pivot.rotation.x=sitting?Math.PI/2:-stride;
    leftLeg.joint.rotation.x=rightLeg.joint.rotation.x=sitting?-Math.PI/2:0;
    // The seated shin reaches the floor from the cushion; standing retains its original silhouette.
    for(const leg of [leftLeg,rightLeg]){
      leg.shin.scale.y=sitting?2:1;
      leg.foot.position.y=sitting?-.415:-.23;
    }
    leftArm.pivot.rotation.x=sitting?(working?Math.PI/2+Math.sin(t*9+i)*.025:.9):walking?-stride*.75:working?-.87+Math.sin(t*9+i)*.045:meeting?-.14:0;
    rightArm.pivot.rotation.x=sitting?(working?Math.PI/2+Math.cos(t*9+i)*.025:.9):walking?stride*.75:working?-.87+Math.cos(t*9+i)*.045:meeting?-.18:0;
    leftArm.joint.rotation.x=rightArm.joint.rotation.x=sitting?(working?-.15:-.8):0;
    leftArm.pivot.position.x=-(sitting?.235:shoulder);
    rightArm.pivot.position.x=sitting?.235:shoulder;
    leftArm.pivot.scale.y=rightArm.pivot.scale.y=sitting?1.45:1;
    leftArm.pivot.rotation.z=sitting?0:walking?-.05:working?.12:-.045;rightArm.pivot.rotation.z=sitting?0:walking?.05:working?-.12:.045;
    body.position.y=walking?Math.abs(Math.sin(phase))*.028:0;
    body.position.z=sitting?-.12:0;
    body.rotation.x=working&&!walking&&!sitting?-.07:0;
    body.rotation.z=walking?Math.sin(phase)*.022:0;
    head.rotation.y=walking||working?0:Math.sin(t*.6+i)*.055;
    head.rotation.x=working&&!walking?-.055:0;
  }
  update();
  return {group,update,dispose(){if(disposed)return;disposed=true;group.removeFromParent();group.clear();materials.forEach(m=>m.dispose());materials.clear();r.release();}};
}
