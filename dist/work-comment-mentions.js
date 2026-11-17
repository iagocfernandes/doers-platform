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
 const normalize=value=>String(value||'').normalize('NFKC').trim().toLocaleLowerCase('pt-BR');
 const entries=members.map(m=>({target:{type:'user',id:String(m.id)},name:m.name,detail:'Pessoa'}));
 for(const agent of agents){
  const local=String(agent.id)===agentId,items=Array.isArray(agent.profiles)?agent.profiles:local&&profiles.length?profiles:[];
  for(const p of items){const profile=String(p.id||p.profile),name=p.name||p.display_name||agent.name;entries.push({target:{type:'agent',id:String(agent.id),profile_id:profile},name,detail:normalize(name)===normalize(agent.name)?'Agente':'Agente · '+agent.name});}
 }
 const groups=new Map();
 for(const entry of entries){const key=normalize(entry.name)+'\0'+normalize(entry.detail);if(!groups.has(key))groups.set(key,[]);groups.get(key).push(entry);}
 for(const group of groups.values()){
  if(group.length<2)continue;
  for(const entry of group){
   const peers=group.filter(other=>other!==entry),id=entry.target.id;let length=8;
   while(length<id.length&&peers.some(other=>other.target.id!==id&&other.target.id.slice(-length)===id.slice(-length)))length++;
   const sameBinding=peers.some(other=>other.target.id===id),suffix=sameBinding?entry.target.profile_id:id.slice(-length);
   entry.detail+=' · '+suffix;
  }
 }
 return entries;
}
