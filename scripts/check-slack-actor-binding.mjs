import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';
import {mountSlackActorBinding} from '../dist/slack-actor-binding.js';

const dom=new JSDOM('<main id="root"></main>',{url:'https://doers.test/integrations'});
const root=dom.window.document.querySelector('#root');
const state='s'.repeat(43),code='private-one-use-code';
let server={bound:false,pending:false},calls=[],popup;
class Channel{
 static instances=[];
 static immediate=null;
 constructor(name){this.name=name;this.closed=false;Channel.instances.push(this)}
 set onmessage(handler){this.handler=handler;if(Channel.immediate){const data=Channel.immediate;Channel.immediate=null;handler({data})}}
 get onmessage(){return this.handler}
 close(){this.closed=true}
 emit(data){this.onmessage?.({data})}
}
dom.window.BroadcastChannel=Channel;
dom.window.open=()=>popup={opener:dom.window,location:{href:'about:blank'},closed:false,close(){this.closed=true}};
const api=async(url,options={})=>{
 calls.push({url,method:options.method,body:options.body,signal:options.signal});
 const path=new URL(url,'https://doers.test').pathname;
 if(path.endsWith('/status'))return {...server};
 if(path.endsWith('/begin')){server.pending=true;return {authorization_url:'https://slack.com/openid/connect/authorize?client_id=fixture&state='+state+'&nonce=n&redirect_uri='+encodeURIComponent('https://doers.test/integrations/oauth/callback'),expires_at:2_000_000_000}}
 if(path.endsWith('/complete')){assert.deepEqual(options.body,{consent:true,code,state});server={bound:true,pending:false};return {bound:true}}
 if(path.endsWith('/revoke')){assert.deepEqual(options.body,{});server={bound:false,pending:false};return {revoked:true}}
 throw new Error('unexpected request');
};
const url=suffix=>'/api/agents/agent/integrations'+suffix+'?organization_id=org&profile_id=sales';
const flush=async()=>{for(let index=0;index<12;index++)await Promise.resolve()};

let view=mountSlackActorBinding(root,{api,url,win:dom.window});
await flush();
assert.match(root.textContent,/Não vinculado/);
root.querySelector('[data-slack-binding-begin]').click();await flush();
assert.equal(popup.opener,null);
assert.match(popup.location.href,/^https:\/\/slack\.com\/openid\/connect\/authorize\?/);
assert.equal(Channel.instances.at(-1).name,'doers-integration-oauth-'+state);
assert.deepEqual(calls.find(call=>new URL(call.url,'https://doers.test').pathname.endsWith('/begin')).body,{consent:true});
assert.doesNotMatch(root.textContent,new RegExp(state+'|'+code));

Channel.instances.at(-1).emit({type:'doers:integration-oauth',state:'x'.repeat(43),code,redirect_uri:'https://doers.test/integrations/oauth/callback'});
Channel.instances.at(-1).emit({type:'doers:integration-oauth',state,code,redirect_uri:'https://evil.test/integrations/oauth/callback'});
await flush();assert.equal(calls.some(call=>new URL(call.url,'https://doers.test').pathname.endsWith('/complete')),false);
Channel.instances.at(-1).emit({type:'doers:integration-oauth',state,code,redirect_uri:'https://doers.test/integrations/oauth/callback'});
await flush();
assert.match(root.textContent,/Vinculado/);
assert.equal(Channel.instances.at(-1).closed,true);
assert.doesNotMatch(root.innerHTML,new RegExp(state+'|'+code));
assert.equal(dom.window.localStorage.length,0);assert.equal(dom.window.sessionStorage.length,0);
view.destroy();

server={bound:false,pending:false};
view=mountSlackActorBinding(root,{api,url,win:dom.window});await flush();
Channel.immediate={type:'doers:integration-oauth',state,code,redirect_uri:'https://doers.test/integrations/oauth/callback'};
root.querySelector('[data-slack-binding-begin]').click();await flush();
assert.match(root.textContent,/Vinculado/,'callback arriving while begin is busy is queued');
view.destroy();

const unavailable=mountSlackActorBinding(root,{api:async()=>{throw Object.assign(new Error('disabled'),{status:503})},url,win:dom.window});
await flush();
assert.match(root.textContent,/ainda precisa configurar/);
assert.equal(root.querySelector('[data-slack-binding-begin]'),null,'disabled configuration offers no dead action');
unavailable.destroy();

view=mountSlackActorBinding(root,{api,url,win:dom.window});await flush();
assert.match(root.textContent,/Vinculado/,'durable server status survives remount');
root.querySelector('[data-slack-binding-revoke]').click();await flush();
assert.match(root.textContent,/Não vinculado/);
assert.equal(calls.filter(call=>new URL(call.url,'https://doers.test').pathname.endsWith('/revoke')).length,1);
view.destroy();dom.window.close();
console.log('Slack actor binding DOM: fixed callback, in-memory state/code, session pin handoff, durable status and revocation passed.');
