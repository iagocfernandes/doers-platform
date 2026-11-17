// A selected mention is a typed identity plus its exact range, never a name lookup.
export const mentionToken=target=>'@['+target.type+':'+target.id+(target.type==='agent'?':'+target.profile_id:'')+']';
export function rebaseMentions(previous,text,targets=[]){
 if(previous===text)return targets;
 let start=0;while(start<previous.length&&start<text.length&&previous[start]===text[start])start++;
 let oldEnd=previous.length,newEnd=text.length;while(oldEnd>start&&newEnd>start&&previous[oldEnd-1]===text[newEnd-1]){oldEnd--;newEnd--;}
 const delta=newEnd-oldEnd;
 return targets.filter(t=>t.end<=start||t.start>=oldEnd&&!(start===oldEnd&&start>t.start&&start<t.end)).map(t=>t.start>=oldEnd?{...t,start:t.start+delta,end:t.end+delta}:t).filter(t=>text.slice(t.start,t.end)===t.label);
}
export function serializeMentions(text,targets=[]){
 const mentions=[],seen=new Set();let content=text;
 for(const entry of [...targets].sort((a,b)=>b.start-a.start)){
  if(text.slice(entry.start,entry.end)!==entry.label)continue;
  const token=mentionToken(entry.target);content=content.slice(0,entry.start)+token+content.slice(entry.end);
  if(!seen.has(token)){seen.add(token);mentions.unshift(entry.target);}
 }
 return {text:content,mentions};
}
export function mentionDirectory({members=[],agents=[],profiles=[],agentId=''}){
 const entries=members.map(m=>({target:{type:'user',id:String(m.id)},name:m.name,detail:'Pessoa · '+String(m.id).slice(-8)}));
 for(const agent of agents){
  const local=String(agent.id)===agentId,items=Array.isArray(agent.profiles)?agent.profiles:local&&profiles.length?profiles:[];
  for(const p of items){const profile=String(p.id||p.profile);entries.push({target:{type:'agent',id:String(agent.id),profile_id:profile},name:p.name||p.display_name||agent.name,detail:'Agente · '+agent.name+' · '+profile+' · '+String(agent.id).slice(-8)});}
 }
 return entries;
}
