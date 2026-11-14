// DOERS_UI_DOM_MODULE=/absolute/path/to/jsdom/lib/api.js node scripts/check-office-movement.mjs
import assert from 'node:assert/strict';
import {createOfficeMovement,officeRoute,OFFICE_IDLE_STOPS,officeMeetingState} from '../dist/office-movement.js';
import {OFFICE_SLOTS,OFFICE_MEETING_SEATS} from '../dist/office-scene.js';
import {mountOffice} from '../dist/office-live.js';
const {JSDOM}=await import(process.env.DOERS_UI_DOM_MODULE||'jsdom');
const dom=new JSDOM('<div id="host"></div>',{url:'https://office.test/',pretendToBeVisual:true});
global.document=dom.window.document;global.window=dom.window;
const element=()=>document.createElement('button');
function clock(){
 let time=0,next=0;const frames=new Map(),timers=new Map();let reduced=false;
 const visibility=new EventTarget();visibility.hidden=false;
 const options={now:()=>time,requestFrame:fn=>{frames.set(++next,fn);return next;},cancelFrame:id=>frames.delete(id),setTimer:(fn,delay)=>{timers.set(++next,{fn,at:time+delay});return next;},clearTimer:id=>timers.delete(id),reducedMotion:()=>reduced,visibility};
 const advance=duration=>{const until=time+duration;while(time<until){time=Math.min(until,time+16);for(const [id,timer]of [...timers])if(timer.at<=time){timers.delete(id);timer.fn();}const pending=[...frames];frames.clear();for(const [,fn]of pending)fn(time);}};
 return {options,frames,timers,advance,get time(){return time;},reduce(value){reduced=value;},hide(value){visibility.hidden=value;visibility.dispatchEvent(new Event('visibilitychange'));}};
}
const coords=el=>[parseFloat(el.style.left),parseFloat(el.style.top)];
const moving=el=>el.classList.contains('is-walking');
const destinations=Object.entries(OFFICE_IDLE_STOPS).flatMap(([zone,stops])=>stops.map((_,i)=>`${zone}:${i}`));
// These occupied footprints correspond to the SVG scene, not decorative rugs or shadows.
const obstacles=[
 [395,86,9,184],[77,374,90,9],[327,374,77,9],[1155,77,10,321],[1155,395,88,10],[1355,395,173,10],
 ...OFFICE_SLOTS.map(p=>[p.x-78,p.y-150,156,84]),[1223,210,197,91],
 [584,195,88,74],[827,460,88,66],[751,774,82,72],[737,705,112,48],
 [1224,466,280,48],[1224,522,280,48],[1380,587,62,55],[1281,602,50,49],
 [91,719,192,71],[144,808,126,59],[332,735,52,50],[327,842,52,50],
 [1215,710,293,78],[1223,831,105,50],[1344,831,52,50],[1453,842,56,55],
 [1100,798,47,46],[1085,491,44,44],[1085,221,44,44],
];
const within=(p,[x,y,w,h])=>p.x>x&&p.x<x+w&&p.y>y&&p.y<y+h;
let segments=0;
const terminals=[...OFFICE_SLOTS.map((_,i)=>`home:${i}`),...OFFICE_MEETING_SEATS.map((_,i)=>`seat:${i}`),...destinations];
for(const from of terminals)for(const to of terminals){
 const path=officeRoute(from,to);assert(path.length,`${from} reaches ${to}`);assert.equal(path[0].key,from);assert.equal(path.at(-1).key,to);
 for(let i=1;i<path.length;i++){const a=path[i-1],b=path[i],length=Math.hypot(b.x-a.x,b.y-a.y);segments++;
  for(let n=0;n<=Math.ceil(length/3);n++){const t=n/Math.max(1,Math.ceil(length/3)),p={x:a.x+(b.x-a.x)*t,y:a.y+(b.y-a.y)*t};assert(!obstacles.some(r=>within(p,r)),`${a.key} → ${b.key} crosses furniture at ${p.x},${p.y}`);}
 }
}
assert.deepEqual(officeRoute('missing','home:0'),[]);
assert(OFFICE_IDLE_STOPS.cafe.every(p=>p.x>1200&&p.y>790));assert(OFFICE_IDLE_STOPS.lounge.every(p=>p.x<435&&p.y>=790));assert(OFFICE_IDLE_STOPS.library.every(p=>p.x>=1180&&p.y>=460&&p.y<700));
{
 const c=clock(),m=createOfficeMovement(c.options),el=element();m.set('ana',el,1,'idle');const first=el.dataset.destination;
 assert(!first.startsWith('home:'));const due=[...c.timers.values()][0].at;
 for(let i=0;i<20;i++)m.set('ana',el,1,'idle');assert.equal([...c.timers.values()][0].at,due,'unchanged polls preserve initial dwell');
 c.advance(due+500);assert(moving(el));const current=coords(el),target=el.dataset.destination;m.set('ana',el,1,'idle');assert.equal(el.dataset.destination,target);assert.deepEqual(coords(el),current);
 m.set('ana',el,1,'home:1');assert.deepEqual(coords(el),current,'work redirects without teleport');c.advance(300);const inFlight=coords(el);m.set('ana',el,1,'idle');assert.deepEqual(coords(el),inFlight,'very fast completed task redirects before reaching desk');assert(!el.dataset.destination.startsWith('home:'));
 m.set('ana',el,1,'home:1');c.advance(15000);assert.deepEqual(coords(el),[510,345]);assert(!moving(el));
 m.set('ana',el,1,'seat:0');c.advance(15000);assert.deepEqual(coords(el),[1268,195]);m.set('ana',el,1,'seat:0');assert.equal(c.frames.size,0,'unchanged meeting poll stays seated');
 m.set('ana',el,1,'idle');c.advance(22000);assert(!el.dataset.destination.startsWith('home:'));assert(!moving(el));
 const resting=coords(el),remaining=[...c.timers.values()][0].at-c.time;c.hide(true);assert.equal(c.frames.size,0);assert.equal(c.timers.size,0);c.advance(60000);assert.deepEqual(coords(el),resting);c.hide(false);assert.equal([...c.timers.values()][0].at-c.time,remaining,'hidden dwell does not expire offscreen');
 c.advance(remaining+250);assert(moving(el));const beforeHide=coords(el);c.hide(true);c.advance(60000);c.hide(false);c.advance(16);assert.deepEqual(coords(el),beforeHide,'resume does not catch up or teleport');
 c.reduce(true);m.preferencesChanged();assert(!moving(el));assert.equal(c.frames.size,0);assert.equal(c.timers.size,0);const reducedPosition=coords(el);c.advance(120000);assert.deepEqual(coords(el),reducedPosition);m.set('ana',el,1,'home:1');assert.deepEqual(coords(el),[510,345]);m.set('ana',el,1,'idle');assert(!el.dataset.destination.startsWith('home:'));
 c.reduce(false);m.preferencesChanged();assert.equal(c.timers.size,1);m.remove('ana');assert.equal(c.frames.size,0);assert.equal(c.timers.size,0);m.destroy();c.hide(true);assert.equal(c.timers.size,0);
}
{
 const c=clock(),m=createOfficeMovement(c.options),els=Array.from({length:10},element),seen=els.map(()=>new Set());
 const unique=()=>{const targets=els.map(el=>el.dataset.destination);assert.equal(new Set(targets).size,10,'ten profiles reserve distinct destinations');assert(c.frames.size<=1);assert(c.timers.size<=1);targets.forEach((t,i)=>seen[i].add(t));};
 els.forEach((el,i)=>m.set(`agent-${i}`,el,i,i===9?'neutral':'idle'));unique();const fixed=els[9].dataset.destination;
 let walkedEarly=false;for(let i=0;i<15000;i+=1000){c.advance(1000);walkedEarly||=els.some(moving);unique();}assert(walkedEarly,'staggered initial movement is visible');
 for(let i=0;i<360;i++){c.advance(1000);if(i%3===0)els.forEach((el,index)=>m.set(`agent-${index}`,el,index,index===9?'neutral':'idle'));unique();}
 assert.equal(els[9].dataset.destination,fixed,'neutral unknown presence does not wander');assert(seen.slice(0,9).every(z=>z.size>=3),'idle agents visit varied destinations');
 m.destroy();assert.equal(c.frames.size,0);assert.equal(c.timers.size,0);assert(els.every(el=>!moving(el)));
}
const profiles=[{id:'default',name:'Steve',status:'idle',active_work_count:0},{id:'ana',name:'Ana',status:'idle',active_work_count:0}];
const meeting={id:'meeting',kind:'meeting',profile_ids:['ana'],meeting_state:'awaiting_review',result_unread:true};
assert.equal(officeMeetingState(profiles,{meeting_presence:[meeting]}).assignments.get('ana').seat,0);
assert.equal(officeMeetingState(profiles,{meeting_presence:[{...meeting,result_unread:false}]}).assignments.size,2,'reviewed meeting keeps seats until close');
assert.equal(officeMeetingState(profiles,{meeting_presence:[{...meeting,meeting_state:'closed'}]}).assignments.size,0);
// Mount integration: real native action response changes evidence before the slower profile poll.
{
 const c=clock(),originals={setTimeout:global.setTimeout,clearTimeout:global.clearTimeout,requestAnimationFrame:global.requestAnimationFrame,cancelAnimationFrame:global.cancelAnimationFrame,performance:global.performance,matchMedia:global.matchMedia};
 Object.assign(global,{setTimeout:c.options.setTimer,clearTimeout:c.options.clearTimer,requestAnimationFrame:c.options.requestFrame,cancelAnimationFrame:c.options.cancelFrame,performance:{now:c.options.now},matchMedia:()=>({matches:false,addEventListener(){},removeEventListener(){}})});
 const timestamp=()=>new Date().toISOString();let state={enabled:true,source:'hermes-native-api',observed_at:timestamp(),capabilities:{chat:true,meetings:true},conversations:[],meeting_presence:[],unread_results:[]},calls=[];
 const action=async(type,payload)=>{calls.push(type);if(type==='create'){state={...state,observed_at:timestamp(),conversation_id:'quick',conversations:[{id:'quick',kind:'chat',profile_ids:['default'],status:'running',messages:[],runs:[{id:'run',profile_id:'default',status:'running',connection_status:'connected',updated_at:timestamp()}]}]};}return structuredClone(state);};
 const host=document.querySelector('#host'),data=()=>({agents:structuredClone(profiles),observed_at:timestamp(),freshness:'fresh'}),ui=mountOffice(host,{data:data(),onAction:action});
 const flush=async()=>{for(let i=0;i<30;i++)await Promise.resolve();};await flush();const actor=()=>host.querySelector('.ol-actors [data-agent="default"]');
 assert.equal(actor().querySelector('em').textContent,'Sem execução ativa');assert(!actor().dataset.destination.startsWith('home:'));
 host.querySelector('[data-dock="chat"]').click();await flush();host.querySelector('textarea').value='Trabalho rápido real';host.querySelector('form button[type="submit"]').click();await flush();
 assert(calls.includes('create'));assert.equal(actor().querySelector('em').textContent,'Em execução');assert.equal(actor().dataset.destination,'home:0');
 state.conversations[0].status='completed';state.conversations[0].runs[0].status='completed';state.observed_at=timestamp();host.querySelector('[data-oa="reload"]').click();await flush();assert.equal(actor().querySelector('em').textContent,'Sem execução ativa');assert(!actor().dataset.destination.startsWith('home:'),'terminal response interrupts work before desk arrival');
 state.conversations[0].status='running';state.conversations[0].runs[0].status='unknown';host.querySelector('[data-oa="reload"]').click();await flush();assert(!actor().dataset.destination.startsWith('home:'),'conversation status and unknown run cannot invent work');
 state.conversations[0].runs[0]={...state.conversations[0].runs[0],status:'running',updated_at:'2000-01-01T00:00:00Z'};host.querySelector('[data-oa="reload"]').click();await flush();assert(!actor().dataset.destination.startsWith('home:'),'old active history is not current evidence');
 state.conversations[0].runs[0].updated_at=timestamp();for(const connection of ['unavailable','unknown',undefined]){state.conversations[0].runs[0].connection_status=connection;host.querySelector('[data-oa="reload"]').click();await flush();assert(!actor().dataset.destination.startsWith('home:'),'only explicit connected native evidence claims work');}
 for(const [status,label]of [['unknown','Sem leitura'],['offline','Sem conexão'],['stale','Leitura antiga']]){const payload=data();payload.agents[0]={id:'default',name:'Steve',status};ui.update(payload);assert.equal(actor().querySelector('em').textContent,label);assert(!actor().dataset.destination.startsWith('home:'));}
 const payload=data();payload.agents[0].status='running';payload.agents[0].active_work_count=1;ui.update(payload);assert.equal(actor().dataset.destination,'home:0');ui.update(data());assert.equal(actor().querySelector('em').textContent,'Sem execução ativa');assert(!actor().dataset.destination.startsWith('home:'));
 state.meeting_presence=[{...meeting,profile_ids:['ana'],meeting_state:'contributing'}];host.querySelector('[data-oa="reload"]').click();await flush();assert.equal(actor().dataset.destination,'seat:4');state.meeting_presence=[meeting];host.querySelector('[data-oa="reload"]').click();await flush();assert.equal(actor().dataset.destination,'seat:4');assert.equal(actor().querySelector('em').textContent,'Resultado pronto');state.meeting_presence=[];host.querySelector('[data-oa="reload"]').click();await flush();assert(!actor().dataset.destination.startsWith('seat:'));
 ui.destroy();assert.equal(host.innerHTML,'');assert.equal(c.frames.size,0);c.advance(16);assert.equal(c.timers.size,0,'destroy clears application timers after jsdom selectionchange drains');Object.assign(global,originals);
}
console.log(`PASS: ${terminals.length ** 2} all-pairs routes / ${segments} clear segments; unique ten-agent idle cycles; quick work redirects; native action evidence; truthful unknown/stale/offline labels; meeting review/close; unchanged polls; hidden pause; reduced motion; removal/destroy cleanup.`);
