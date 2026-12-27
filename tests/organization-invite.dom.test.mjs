import test from 'node:test';
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
const {JSDOM}=await import(process.env.DOERS_UI_DOM_MODULE||'jsdom');
const {mountInvitation,inviteRoute,inviteLink}=await import('../dist/organization-invite.js');

const TOKEN='ab'.repeat(32),INFO={organization_name:'Empresa <b>',email:'bia@example.test',role:'operator',expires_at:'x'};
const tick=async()=>{for(let i=0;i<4;i++)await new Promise(resolve=>setTimeout(resolve))};
const fail=(status,message='Recusado.')=>Object.assign(new Error(message),{status});
const session={data:{session:{},user:{id:'bia',email:'bia@example.test'}}};

async function mount({actor=null,token=TOKEN,preview=[INFO],accept=[{organization_id:'o'}],signUp=session,signIn=session}={}){
 const dom=new JSDOM('<main></main>',{url:'https://painel.test/'}),root=dom.window.document.querySelector('main'),calls=[],events=[];
 const reply=queue=>{const a=queue.length>1?queue.shift():queue[0];if(a instanceof Error)throw a;return a};
 const view=mountInvitation(root,{token,actor,failure:e=>e.message,card:(title,text,body)=>`<h1></h1><p>${title.replaceAll('<','&lt;')} ${text}</p>${body}`,
  request:async(path,options)=>{calls.push({path,...options});return reply(path.endsWith('/preview')?preview:accept)},
  auth:{signUp:async body=>{calls.push({signUp:body});return signUp},signInWithPassword:async body=>{calls.push({signIn:body});return signIn}},
  onEntered:async(...args)=>events.push(['entered',...args]),onLeave:()=>events.push(['leave']),onSwitchAccount:()=>events.push(['switch'])});
 await tick();
 return {root,view,calls,events,text:()=>root.textContent,
  click:async action=>{root.querySelector(`[data-do="${action}"]`).click();await tick()},
  submit:async(values={})=>{for(const [id,value] of Object.entries(values))root.querySelector('#invited-'+id).value=value;root.querySelector('form').dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));await tick()}};
}

test('the link carries the secret only after the hash',()=>{
 const link=new URL(inviteLink('https://painel.test',TOKEN));
 assert.equal(link.pathname+link.search,'/');assert.deepEqual(inviteRoute(link.hash),{token:TOKEN});
 assert.deepEqual(inviteRoute('#convite?codigo=<img>'),{token:''});assert.equal(inviteRoute('#conversations'),null);assert.equal(inviteRoute(''),null);
});

test('a new person creates the account and enters the company',async()=>{
 const ui=await mount();
 assert.deepEqual(ui.calls[0],{path:'/api/invites/preview',method:'POST',body:{token:TOKEN},authorization:'none'});
 assert.match(ui.text(),/Empresa <b> convidou você.*conversar com os agentes/);assert.equal(ui.root.querySelector('#invited-email').readOnly,true);
 await ui.submit({name:'Bia',password:'uma-senha',confirm:'outra-senha'});
 assert.match(ui.text(),/precisam ser iguais/);assert.equal(ui.calls.length,1);
 await ui.submit({name:' Bia ',password:'uma-senha',confirm:'uma-senha'});
 const {signUp}=ui.calls[1];
 assert.deepEqual(signUp,{email:'bia@example.test',password:'uma-senha',options:{data:{full_name:'Bia',invite_proof:createHash('sha256').update(TOKEN).digest('hex')},emailRedirectTo:'https://painel.test'}});
 assert.doesNotMatch(JSON.stringify(signUp),new RegExp(TOKEN),'the link never goes to the account');
 assert.deepEqual(ui.calls[2],{path:'/api/invites/accept',method:'POST',body:{token:TOKEN}});
 assert.deepEqual(ui.events,[['entered','o','bia@example.test']]);
});

test('someone who already has an account enters with the password',async()=>{
 for(const signUp of [{error:{code:'user_already_exists'},data:{}},{data:{session:null,user:{identities:[]}}}]){
  const ui=await mount({signUp});
  await ui.submit({name:'Bia',password:'uma-senha',confirm:'uma-senha'});
  assert.match(ui.text(),/já tem conta/);assert.equal(ui.root.querySelector('#invited-confirm'),null);assert.deepEqual(ui.events,[]);
  await ui.submit({password:'a-antiga'});
  assert.deepEqual(ui.calls.at(-2),{signIn:{email:'bia@example.test',password:'a-antiga'}});assert.equal(ui.events[0][0],'entered');
 }
 const wrong=await mount({signIn:{error:{code:'invalid_credentials'},data:{}}});
 await wrong.click('mode');await wrong.submit({password:'x'});assert.match(wrong.text(),/Confira a senha/);assert.deepEqual(wrong.events,[]);
});

test('when the e-mail must be confirmed, nobody enters before that; a refused account explains itself',async()=>{
 const wait=await mount({signUp:{data:{session:null,user:{identities:[{}]}}}});
 await wait.submit({name:'Bia',password:'uma-senha',confirm:'uma-senha'});
 assert.match(wait.text(),/Confirme seu e-mail.*bia@example\.test/);assert.equal(wait.calls.length,2);
 const refused=await mount({signUp:{error:{code:'hook_payload'},data:{}}});
 await refused.submit({name:'Bia',password:'uma-senha',confirm:'uma-senha'});
 assert.match(refused.text(),/Não foi possível criar a conta/);assert.equal(refused.root.querySelector('#invited-name').value,'Bia');
});

test('a signed-in person only accepts; another account is never used',async()=>{
 const same=await mount({actor:{id:'bia',email:'Bia@example.test'}});
 assert.equal(same.root.querySelector('input'),null);await same.submit();assert.equal(same.events[0][1],'o');
 const other=await mount({actor:{id:'x',email:'x@example.test'}});
 assert.match(other.text(),/bia@example\.test.*x@example\.test/);assert.equal(other.root.querySelector('form'),null);
 await other.click('switch');assert.deepEqual(other.events,[['switch']]);assert.equal(other.calls.length,1);
});

test('dead, malformed and unreachable links say what to do',async()=>{
 const bad=await mount({token:''});assert.equal(bad.calls.length,0);assert.match(bad.text(),/não vale mais.*já aceitou, é só entrar.*peça outro/);
 const dead=await mount({preview:[fail(404)]});assert.match(dead.text(),/não vale mais/);await dead.click('leave');assert.deepEqual(dead.events,[['leave']]);
 const back=await mount({preview:[fail(503,'Sem conexão.'),INFO]});assert.match(back.text(),/Sem conexão/);await back.click('retry');assert.match(back.text(),/convidou você/);
 // The account was created, the acceptance failed: only accepting is asked again.
 const lost=await mount({accept:[fail(503,'Sem conexão.'),{organization_id:'o'}]});
 await lost.submit({name:'Bia',password:'uma-senha',confirm:'uma-senha'});
 assert.match(lost.text(),/Sem conexão/);assert.equal(lost.root.querySelector('input'),null);await lost.submit();
 assert.equal(lost.calls.filter(call=>call.signUp).length,1);assert.equal(lost.events[0][0],'entered');
 const late=await mount({accept:[fail(404)],actor:{id:'bia',email:'bia@example.test'}});await late.submit();assert.match(late.text(),/não vale mais/);
});
