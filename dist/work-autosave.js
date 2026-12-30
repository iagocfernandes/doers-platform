// Object key order is not meaningful in task values; array order is.
const canonical=value=>Array.isArray(value)?value.map(canonical):value&&typeof value==='object'?Object.fromEntries(Object.keys(value).sort().map(key=>[key,canonical(value[key])])):value;
export const sameWorkValue=(a,b)=>JSON.stringify(canonical(a))===JSON.stringify(canonical(b));
/** Who answers for each draft. The workspace and the panel beside a conversation save to the same place: each writes only its own
 *  drafts, and opening a page takes its draft over from the other one. */
const owners=new Map();
/** A stored draft that can be trusted, ready to go on from where it stopped. */
function revive(e){
 if(!e||typeof e.key!=='string'||e.key.length>256||!e.form||typeof e.form!=='object'||Array.isArray(e.form)||typeof e.form.title!=='string'||e.form.title.length>160||!e.origin||typeof e.origin!=='object'||(e.form.id&&e.key!==String(e.form.id))||(!e.form.id&&!e.key.startsWith('new:')))return null;
 if(e.operation&&(!['POST','PATCH'].includes(e.operation.method)||!e.operation.body||typeof e.operation.body!=='object'||!/^[0-9a-f-]{36}$/i.test(e.operation.body.idempotency_key)||e.operation.id!==(e.form.id||null)))return null;
 if(e.operation){e.uncertain=true;if(e.state!=='error')e.autoRetry=true;}e.state=e.operation||e.state==='error'?'error':e.state==='conflict'?'conflict':'dirty';return e;
}
// Keeps the exact in-flight operation durable until the server confirms it.
export function createWorkAutosave({scope,actor,storage,request,values,makeBody,onSaved,onConflict,onStatus,onAuth,win,baseFromSaved=x=>x,onRebase=()=>true,onLost=()=>{},isDeferred=()=>false,persistEntry=()=>true}){
 const storageKey='doers.work.autosave.v1:'+encodeURIComponent(scope||'')+':'+encodeURIComponent(actor||'');
 const enabled=!!scope&&!!actor;let disposed=false,storageError=!enabled;const entries=new Map(),timers=new Map(),retryTimers=new Map(),running=new Map();
 const taken=new WeakSet(),me={wait:key=>running.get(entries.get(key)),give(key){const e=entries.get(key);clearTimeout(timers.get(e));timers.delete(e);clearTimeout(retryTimers.get(e));retryTimers.delete(e);entries.delete(key);if(e){taken.add(e);onLost(e);}return e;}};
 if(enabled&&!owners.has(storageKey))owners.set(storageKey,new Map());const owned=owners.get(storageKey);
 const own=key=>owned?.set(key,me),owns=key=>!enabled||owned.get(key)===me;
 function stored(){const raw=storage.getItem(storageKey);if(!raw||raw.length>2000000)return [];let data;try{data=JSON.parse(raw);}catch{return [];}return data?.version===1&&data.scope===scope&&data.actor===actor&&Array.isArray(data.entries)&&data.entries.length<=30?data.entries:[];}
 if(enabled)try{for(const e of stored())if(revive(e))entries.set(e.key,e);}catch{storageError=true;}
 function persist(){if(!enabled){storageError=true;return false;}try{const list=[...stored().filter(e=>typeof e?.key==='string'&&!owns(e.key)&&revive(structuredClone(e))),...[...entries.values()].filter(e=>owns(e.key)&&persistEntry(e)&&(e.state!=='saved'||e.operation))];const raw=JSON.stringify({version:1,scope,actor,entries:list});if(list.length>30||raw.length>2000000)throw Error('limit');storage.setItem(storageKey,raw);storageError=false;return true;}catch{storageError=true;return false;}}
 function notify(e){onStatus(e,storageError);}
 function get(key){return entries.get(key);}
 function attach(key,form,origin={}){own(key);let e=entries.get(key);if(!e){e={key,form,origin,state:'saved',operation:null};entries.set(key,e);}return e;}
 /** A draft read from the browser belongs to whoever goes on with it first, if it is still there as it was read. */
 function claim(e){if(owns(e.key))return true;if(owned.has(e.key))return false;let same=false;try{same=stored().some(item=>item?.key===e.key&&item.operation?.body?.idempotency_key===e.operation?.body?.idempotency_key);}catch{}if(same)own(e.key);else entries.delete(e.key);return same;}
 /** Takes over the draft of a page that is about to open here. A save on its way elsewhere ends first. */
 async function adopt(key){
  if(disposed||owns(key))return;
  await owned.get(key)?.wait(key);if(disposed||owns(key))return;
  const from=owned.get(key);let e;try{e=from?from.give(key):revive(stored().find(item=>item?.key===key));}catch{storageError=true;}
  entries.delete(key);own(key);if(!e)return;
  taken.delete(e);entries.set(key,e);if(e.state==='error'&&e.autoRetry){e.retryCount=0;retryLater(e);}
 }
 // A draft that went on elsewhere is no longer written from here: only opening the page again brings it back.
 const gone=e=>taken.has(e),pending=e=>!!e&&(e.state!=='saved'||!!e.operation);
 function changed(e){if(disposed||gone(e))return;if(!pending(entries.get(e.key)))entries.set(e.key,e);own(e.key);if(e.state==='error'&&!e.operation&&[400,422].includes(e.errorStatus)){e.state='dirty';e.errorStatus=null;}else e.state=e.state==='error'||e.state==='conflict'?e.state:'dirty';persist();notify(e);if(e.state==='dirty')schedule(e);}
 function retryLater(e){clearTimeout(retryTimers.get(e));if(disposed||!e.autoRetry||e.retryCount>=4)return;const delay=[1000,3000,10000,30000][e.retryCount++];retryTimers.set(e,setTimeout(()=>{retryTimers.delete(e);if(!disposed&&e.state==='error'&&e.uncertain&&e.autoRetry&&win?.navigator?.onLine!==false)void flush(e,{retry:true});},delay));}
 const online=()=>{for(const e of entries.values())if(e.state==='error'&&e.uncertain&&e.autoRetry)void flush(e,{retry:true});};win?.addEventListener('online',online);
 function schedule(e,delay=800){clearTimeout(timers.get(e));if(disposed||e.state!=='dirty')return;timers.set(e,setTimeout(()=>{timers.delete(e);void flush(e);},delay));}
 const clean=x=>typeof x==='string'?x.trim():x;
 function differs(saved,body){return Object.entries(body).some(([k,v])=>{if(k==='idempotency_key'||k==='expected_revision'||k==='conversation_id'||k==='result_id')return false;return Object.hasOwn(saved,k)&&!sameWorkValue(clean(saved[k]??null),clean(v??null));});}
 async function flush(e,{retry=false}={}){
  if(disposed||gone(e)||!claim(e))return false;clearTimeout(timers.get(e));timers.delete(e);clearTimeout(retryTimers.get(e));retryTimers.delete(e);if(running.has(e))return running.get(e);if(e.state==='conflict'||(e.state==='error'&&!retry))return false;
  if(!e.form.title?.trim()){e.state='dirty';persist();notify(e);return false;}if(isDeferred(e)){e.state='dirty';persist();notify(e);schedule(e,800);return false;}
  if(!e.operation){const body=makeBody(e);if(!body){e.state='saved';persist();notify(e);return true;}e.operation={id:e.form.id||null,method:e.form.id?'PATCH':'POST',snapshot:values(e.form),body:{...body,idempotency_key:crypto.randomUUID()}};}
  e.state='saving';persist();notify(e);const op=structuredClone(e.operation),wasRetry=!!e.uncertain;
  const work=(async()=>{try{const result=await request(op.id?'/'+encodeURIComponent(op.id):'',{method:op.method,body:op.body});if(disposed)return false;const saved=result.item;if(!saved||!saved.id||!Number.isInteger(saved.revision)||(op.id&&saved.id!==op.id))throw Error('A resposta não confirmou o salvamento.');
   if((wasRetry&&differs(baseFromSaved(saved),op.snapshot||op.body))||!onRebase(e,saved,op.snapshot||op.body)){const oldKey=e.key;if(!e.form.id){e.form.id=saved.id;e.form.revision=saved.revision;e.key=saved.id;own(e.key);entries.delete(oldKey);entries.set(e.key,e);}e.operation=null;e.uncertain=false;e.state='conflict';e.latest=saved;persist();if(oldKey!==e.key)onSaved(e,saved,oldKey);onConflict(e,saved);notify(e);return false;}
   const oldKey=e.key;e.confirmedSaves=(e.confirmedSaves||0)+1;e.form.id=saved.id;e.form.revision=saved.revision;e.form._base=structuredClone(baseFromSaved(saved));e.key=saved.id;own(e.key);e.operation=null;e.uncertain=false;e.autoRetry=false;e.retryCount=0;entries.delete(oldKey);entries.set(e.key,e);e.state='dirty';onSaved(e,saved,oldKey);const body=makeBody(e);e.state=body?'dirty':'saved';persist();notify(e);if(body)schedule(e,0);return !body;
  }catch(error){if(disposed)return false;if(error.status===409){e.operation=null;e.state='conflict';e.latest=null;persist();onConflict(e,null);}else if([400,403,404,422].includes(error.status)){e.operation=null;e.state='error';e.errorStatus=error.status;e.uncertain=false;persist();}else{e.state='error';e.uncertain=true;e.autoRetry=!error.status||error.status>=500;e.retryCount=e.retryCount||0;persist();if(error.status===401)onAuth();else retryLater(e);}notify(e);return false;}finally{running.delete(e);}})();running.set(e,work);return work;
 }
 function resolved(e){if(gone(e))return;own(e.key);e.operation=null;e.latest=null;e.uncertain=false;e.state='dirty';persist();notify(e);schedule(e);}
 function dispose(){disposed=true;if(enabled)for(const [key,owner] of owned)if(owner===me)owned.delete(key);for(const timer of timers.values())clearTimeout(timer);for(const timer of retryTimers.values())clearTimeout(timer);timers.clear();retryTimers.clear();win?.removeEventListener('online',online);}
 return {get,owns,claim,adopt,entries:()=>[...entries.values()],attach,changed,flush,resolved,persist,dispose,hasPending:pending,hasPendingDrafts:()=>[...entries.values()].some(e=>e.state!=='saved'||!!e.operation),get storageError(){return storageError;}};
}
