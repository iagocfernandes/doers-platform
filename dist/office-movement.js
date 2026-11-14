// Scene coordinates describe walking space, never fabricated work or tool activity.
import {OFFICE_SLOTS, OFFICE_MEETING_SEATS} from './office-scene.js';

const points = new Map(), edges = new Map();
const node=(id,x,y)=>{points.set(id,{x,y});edges.set(id,[]);};
const link=(a,b)=>{edges.get(a).push(b);edges.get(b).push(a);};
[425,660,890].forEach((y,i)=>node(`aisle:${i}`,1175,y));
link('aisle:0','aisle:1');link('aisle:1','aisle:2');
OFFICE_SLOTS.forEach((p,i)=>{const row=i<4?0:i<8?1:2;node(`home:${i}`,p.x,p.y);node(`exit:${i}`,p.x,[425,660,890][row]);link(`home:${i}`,`exit:${i}`);link(`exit:${i}`,`aisle:${row}`);});
node('entry',1298,425);node('door',1298,385);node('inside',1298,365);
node('left-bottom',1193,365);node('left-top',1193,185);node('right-bottom',1450,365);node('right-top',1450,185);
link('aisle:0','entry');link('entry','door');link('door','inside');
link('inside','left-bottom');link('left-bottom','left-top');link('inside','right-bottom');link('right-bottom','right-top');
OFFICE_MEETING_SEATS.forEach((p,i)=>{node(`seat:${i}`,p.x,p.y);if(i===0||i===1){node(`seat-entry:${i}`,p.x,185);link(i===0?'left-top':'right-top',`seat-entry:${i}`);link(`seat-entry:${i}`,`seat:${i}`);}else if(i===4)link('left-bottom',`seat:${i}`);else{node(`seat-entry:${i}`,p.x,365);link('inside',`seat-entry:${i}`);link(`seat-entry:${i}`,`seat:${i}`);}});
// Foot positions use the real clear passages, including the aisle east of the plants.
node('lounge-entry',450,660);node('lounge-lower',450,900);node('lounge-side',450,800);
link('aisle:1','lounge-entry');link('lounge-entry','lounge-lower');link('lounge-lower','lounge-side');
node('library-entry',1190,660);node('library-upper',1190,490);node('library-lower',1190,670);
link('aisle:1','library-entry');link('library-entry','library-upper');link('library-entry','library-lower');
node('cafe-entry',1175,810);link('aisle:2','cafe-entry');link('aisle:1','cafe-entry');
export const OFFICE_IDLE_STOPS = Object.freeze({
 cafe:[{x:1250,y:810},{x:1365,y:810},{x:1480,y:810},{x:1390,y:910}],
 lounge:[{x:150,y:900},{x:270,y:900},{x:400,y:800}],
 library:[{x:1190,y:490},{x:1190,y:580},{x:1250,y:670},{x:1370,y:670}],
});
for(const [zone,stops] of Object.entries(OFFICE_IDLE_STOPS))stops.forEach((p,i)=>{
 const key=`${zone}:${i}`;node(key,p.x,p.y);
 link(zone==='cafe'?(i===3?'aisle:2':'cafe-entry'):zone==='lounge'?(i===2?'lounge-side':'lounge-lower'):i<2?'library-upper':'library-lower',key);
});
const distance=(a,b)=>Math.hypot(a.x-b.x,a.y-b.y);
export function officeRoute(from,to){
 if(!points.has(from)||!points.has(to))return [];
 const costs=new Map([[from,0]]),previous=new Map(),pending=new Set(points.keys());
 while(pending.size){let best=null;for(const key of pending)if(best===null||(costs.get(key)??Infinity)<(costs.get(best)??Infinity))best=key;
  if(!Number.isFinite(costs.get(best)))break;pending.delete(best);if(best===to)break;
  for(const next of edges.get(best)){const cost=costs.get(best)+distance(points.get(best),points.get(next));if(cost<(costs.get(next)??Infinity)){costs.set(next,cost);previous.set(next,best);}}
 }
 if(!costs.has(to))return [];const keys=[to];while(keys[0]!==from)keys.unshift(previous.get(keys[0]));return keys.map(key=>({key,...points.get(key)}));
}

const zones=['cafe','lounge','library'];
const hash=value=>[...String(value)].reduce((sum,ch)=>(sum*31+ch.charCodeAt(0))>>>0,0);


/** Cosmetic presence only. One shared animation frame and one shared idle wake timer. */
export function createOfficeMovement({
 reducedMotion=()=>false,requestFrame=cb=>requestAnimationFrame(cb),cancelFrame=id=>cancelAnimationFrame(id),
 now=()=>performance.now(),setTimer=(fn,delay)=>setTimeout(fn,delay),clearTimer=id=>clearTimeout(id),
 visibility=globalThis.document,
}={}){
 const actors=new Map();let frame=null,timer=null,timerAt=null,disposed=false;
 const hidden=()=>!!visibility?.hidden;
 function idleStop(slot,visit=0,id=null){
  const occupied=new Set([...actors.values()].filter(a=>a.id!==id).map(a=>a.target));
  const own=actors.get(id)?.target;
  for(let offset=0;offset<zones.length;offset++){
   const zone=zones[(slot+visit+offset)%zones.length],count=OFFICE_IDLE_STOPS[zone].length;
   for(let i=0;i<count;i++){const key=`${zone}:${(Math.floor(slot/3)+i)%count}`;if(!occupied.has(key)&&(visit===0||key!==own))return key;}
  }
  return own; // Capacity exceeds the ten-profile scene limit; never steal another actor's stop.
 }
 const position=actor=>{actor.element.dataset.officeX=String(actor.position.x);actor.element.dataset.officeY=String(actor.position.y);if(!actor.element.closest('.ol3d-mode')){actor.element.style.left=`${actor.position.x}px`;actor.element.style.top=`${actor.position.y}px`;}};
 const resting=actor=>{actor.element.classList.remove('is-walking');actor.element.removeAttribute('data-walking');};
 const cancelScheduled=()=>{if(frame!==null)cancelFrame(frame);if(timer!==null)clearTimer(timer);frame=null;timer=null;timerAt=null;};
 const pause=(actor,initial=false)=>{const duration=(initial?1800:20000)+(hash(actor.id)+actor.visits*3571)%(initial?7000:22000);actor.nextAt=now()+duration;if(hidden())actor.remaining=duration;};
 const arrive=actor=>{actor.started=null;resting(actor);if(actor.intent==='idle'&&!reducedMotion())pause(actor);};
 const snap=actor=>{actor.position={...points.get(actor.target)};actor.node=actor.target;actor.path=[];position(actor);resting(actor);};
 function route(actor,target){
  // Retrace the current clear segment on interruption; never cut a corner through furniture.
  const prefix=distance(actor.position,points.get(actor.node))>.1?[{key:actor.node,...points.get(actor.node)}]:[];
  actor.target=target;actor.path=[...prefix,...officeRoute(actor.node,target).slice(1)];actor.started=null;actor.nextAt=null;
  actor.element.dataset.destination=target;
  if(reducedMotion()){snap(actor);return;}
  actor.speed=actor.intent==='idle'?.12:.30;
  actor.element.classList.toggle('is-walking',!!actor.path.length);
  if(actor.path.length)actor.element.dataset.walking=target.startsWith('seat:')?'meeting':target.startsWith('home:')?'home':'idle';
  else arrive(actor);
 }
 function step(time){
  frame=null;if(disposed||hidden())return;
  for(const actor of actors.values()){
   if(!actor.path.length)continue;
   if(reducedMotion()){snap(actor);actor.nextAt=null;continue;}
   actor.started??=time;let available=Math.min(64,Math.max(0,time-actor.started))*actor.speed;actor.started=time;
   while(actor.path.length){const next=actor.path[0],length=distance(actor.position,next);
    if(available<length){const t=length?available/length:1;actor.position={x:actor.position.x+(next.x-actor.position.x)*t,y:actor.position.y+(next.y-actor.position.y)*t};break;}
    available-=length;actor.position={x:next.x,y:next.y};actor.node=next.key;actor.path.shift();
   }
   position(actor);if(!actor.path.length)arrive(actor);
  }
  schedule();
 }
 function wake(){
  timer=null;timerAt=null;if(disposed||hidden()||reducedMotion())return;
  for(const actor of actors.values())if(actor.intent==='idle'&&actor.nextAt!==null&&actor.nextAt<=now()){
   actor.visits++;route(actor,idleStop(actor.slot,actor.visits,actor.id));
  }
  schedule();
 }
 function schedule(){
  if(disposed||hidden())return;
  if([...actors.values()].some(a=>a.path.length)&&frame===null)frame=requestFrame(step);
  if(reducedMotion())return;
  const next=Math.min(...[...actors.values()].filter(a=>a.intent==='idle'&&a.nextAt!==null).map(a=>a.nextAt));
  if(timer!==null&&timerAt===next)return;
  if(timer!==null)clearTimer(timer);timer=null;timerAt=null;
  if(Number.isFinite(next)){timerAt=next;timer=setTimer(wake,Math.max(0,next-now()));}
 }
 function visibilityChange(){
  cancelScheduled();const time=now();
  for(const actor of actors.values()){
   actor.started=null;actor.element.classList.toggle('motion-paused',hidden());
   if(hidden()&&actor.nextAt!==null)actor.remaining=Math.max(0,actor.nextAt-time);
   else if(!hidden()&&actor.remaining!==undefined){actor.nextAt=time+actor.remaining;delete actor.remaining;}
  }
  if(!hidden())schedule();
 }
 visibility?.addEventListener?.('visibilitychange',visibilityChange);
 return {
  // idle/neutral are semantic destinations; explicit home/seat targets preserve the public route API.
  set(id,element,homeIndex,intent=`home:${homeIndex}`){
   if(disposed)return;
   const target=intent==='idle'||intent==='neutral'?idleStop(homeIndex,0,id):intent;
   if(!points.has(target))return;let actor=actors.get(id);
   if(!actor){
    actor={id,element,slot:homeIndex,node:target,target,intent,position:{...points.get(target)},path:[],started:null,speed:.3,nextAt:null,visits:0};
    actors.set(id,actor);element.dataset.destination=target;element.classList.toggle('motion-paused',hidden());position(actor);
    if(intent==='idle'&&!reducedMotion())pause(actor,true);schedule();return;
   }
   actor.element=element;if(actor.intent===intent)return;
   actor.intent=intent;actor.visits=0;delete actor.remaining;
   route(actor,target);schedule();
  },
  remove(id){const actor=actors.get(id);if(actor){resting(actor);actor.element.classList.remove('motion-paused');delete actor.element.dataset.destination;}actors.delete(id);cancelScheduled();schedule();},
  finish(){cancelScheduled();for(const actor of actors.values()){snap(actor);actor.nextAt=null;}},
  preferencesChanged(){
   cancelScheduled();for(const actor of actors.values()){
    actor.started=null;delete actor.remaining;
    if(reducedMotion()){snap(actor);actor.nextAt=null;}
    else if(actor.intent==='idle'&&!actor.path.length)pause(actor);
   }
   schedule();
  },
  destroy(){disposed=true;cancelScheduled();visibility?.removeEventListener?.('visibilitychange',visibilityChange);for(const actor of actors.values()){resting(actor);actor.element.classList.remove('motion-paused');delete actor.element.dataset.destination;}actors.clear();},
 };
}

const list=value=>Array.isArray(value)?value:[];
const idOf=p=>String(p.id||p.agent_id||p.profile||'');
const phaseRank={contributing:0,consolidating:0,awaiting_review:1,needs_attention:2};
const compareMeetings=(a,b)=>(phaseRank[a.meeting_state]??9)-(phaseRank[b.meeting_state]??9)||(Date.parse(b.updated_at)||0)-(Date.parse(a.updated_at)||0)||String(a.id).localeCompare(String(b.id));
/** Authoritative thin lists survive conversation pagination. No status implies completion. */
export function officeMeetingState(profiles,snapshot={}){
 const conversations=list(snapshot?.conversations).filter(c=>c.kind==='meeting');
 const presence=(Array.isArray(snapshot?.meeting_presence)?snapshot.meeting_presence:conversations).filter(c=>c?.id&&Object.hasOwn(phaseRank,c.meeting_state)).slice().sort(compareMeetings);
 const unread=(Array.isArray(snapshot?.unread_results)?snapshot.unread_results:conversations.filter(c=>c.result_unread===true&&c.meeting_state==='awaiting_review')).filter(c=>c?.id&&c.result_unread!==false&&(!c.kind||c.kind==='meeting')).slice().sort((a,b)=>(Date.parse(b.updated_at)||0)-(Date.parse(a.updated_at)||0)||String(a.id).localeCompare(String(b.id)));
 const canonical=raw=>{const key=String(raw);return profiles.find(p=>[idOf(p),p.profile,p.agent_id].filter(Boolean).map(String).includes(key));};
 const facilitator=profiles.find(p=>[idOf(p),p.profile].includes('default'))||profiles.find(p=>[idOf(p),p.profile,p.name,p.display_name].some(v=>String(v||'').toLowerCase()==='steve'));
 // One real room displays one meeting; a profile is never duplicated between meetings.
 const meeting=presence.find(c=>list(c.visual_profile_ids||c.profile_ids).some(pid=>canonical(pid)))||null;
 const assignments=new Map();
 if(meeting){const people=[];for(const raw of list(meeting.visual_profile_ids||meeting.profile_ids)){const p=canonical(raw);if(p&&p!==facilitator&&!people.includes(p))people.push(p);}people.slice(0,4).forEach((p,seat)=>assignments.set(idOf(p),{meeting,seat,facilitator:false}));if(facilitator)assignments.set(idOf(facilitator),{meeting,seat:4,facilitator:true});}
 return {meeting,presence,unread,assignments};
}
