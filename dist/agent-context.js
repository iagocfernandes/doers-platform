export function primaryProfileId(snapshot) {
  const profiles = Array.isArray(snapshot?.profiles) ? snapshot.profiles : [];
  const candidate = Object.hasOwn(snapshot || {}, 'primary_profile_id')
    ? snapshot.primary_profile_id : 'default';
  return typeof candidate === 'string' && profiles.some(profile => profile?.id === candidate)
    ? candidate : '';
}

// One company binding can own several real Hermes profiles. Their context stays explicit.
export function agentIdentity(value, agents=[]){
 const known=agents.find(a=>a.id===value);
 if(known)return {parentId:known.parent_id||known.id,profileId:known.profile_id||'default'};
 const [parentId,profileId='default']=String(value||'').split('~');
 return {parentId,profileId};
}
export function profileAllowsField(profile, field){
 if(!profile||!Object.hasOwn(profile,'editable_fields'))return true;
 return Array.isArray(profile.editable_fields)&&profile.editable_fields.includes(field);
}
export function agentResourceURL(resource,value,organization,agents=[],saas=true){
 const {parentId,profileId}=agentIdentity(value,agents);
 let url=`/api/agents/${encodeURIComponent(parentId)}/${resource}`;
 if(saas){const params=new URLSearchParams({organization_id:organization});if(!/^(office|work|profiles)(\/|$)/.test(resource))params.set('profile_id',profileId);url+='?'+params;}
 return url;
}
export function agentIntegrationURL(suffix='',value,organization,agents=[]){
 const [path,query,...extra]=String(suffix).split('?');
 const normalPath=/^(?:\/(?:catalog|[a-z0-9_][a-z0-9_-]{0,63}(?:\/(?:connect|disconnect|capabilities))?))?$/.test(path);
 const notionDestinationPath=['/notion/destination','/notion/destination/sources','/notion/destination/revoke'].includes(path);
 const clickUpDestinationPath=['/clickup/destination','/clickup/destination/lists','/clickup/destination/revoke'].includes(path);
 const slackActorBindingPath=['/slack/actor-binding/status','/slack/actor-binding/begin','/slack/actor-binding/complete','/slack/actor-binding/revoke'].includes(path);
 const nativePairingPath=path==='/whatsapp/native-pairing/connect'||path==='/whatsapp/native-pairing/disconnect';
 const configurationPath=/^\/configurations\/[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\/(?:remove|runtime|authorize|complete-authorization|verify|execute|disconnect)$/.test(path);
 if(/[\r\n]/.test(path)||extra.length||!configurationPath&&!normalPath&&!notionDestinationPath&&!clickUpDestinationPath&&!nativePairingPath&&!slackActorBindingPath)throw new Error('Invalid integration path');
 const params=new URLSearchParams(query||'');
 if([...params.keys()].some(key=>!['query','cursor',...(path==='/catalog'?['category']:[])].includes(key)))throw new Error('Integration scope cannot be replaced');
 const base=agentResourceURL('integrations'+path,value,organization,agents,true);
 return base+(params.size?'&'+params:'');
}
export function flattenAgentCatalog(parents, lists={}){
 return parents.flatMap(parent=>{
  const profiles=lists[parent.id];
  if(!Array.isArray(profiles))return [{...parent,parent_id:parent.id,profile_id:'default'}];
  return profiles.filter(p=>p.visible!==false).map(p=>({...parent,id:p.id==='default'?parent.id:parent.id+'~'+p.id,parent_id:parent.id,profile_id:p.id,name:p.name,role:p.role,department:p.department,appearance:p.appearance}));
 });
}
