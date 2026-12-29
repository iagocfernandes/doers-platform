// "Enviar ao canal": an answer of the private conversation is looked at once more and only then goes to the team.
import test,{after} from 'node:test';
import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';

const dom=new JSDOM('<aside id="menu"></aside><main id="page"></main>',{url:'https://doers.test/#conversations',pretendToBeVisual:true});
const {window}=dom,{document}=window;
window.matchMedia=query=>({media:query,matches:false,addEventListener(){},removeEventListener(){}});
for(const name of ['window','document','localStorage','CSS','MutationObserver','HTMLElement','Element','Node','Event','FormData','AbortController','AbortSignal','location'])if(window[name]!==undefined)Object.defineProperty(globalThis,name,{value:window[name],configurable:true,writable:true});
globalThis.window=window;globalThis.CSS??={escape:value=>String(value).replace(/["\\]/g,'\\$&')};
const {mountConversations}=await import('../dist/conversations-page.js');
const {restrictedNote}=await import('../dist/channel-share.js');
const {workLink}=await import('../dist/work-cards.js');
after(()=>{window.close();setTimeout(()=>process.exit(process.exitCode||0),50);});

const settle=async()=>{for(let i=0;i<8;i++)await new Promise(resolve=>setTimeout(resolve,2));};
const uuid=number=>'00000000-0000-4000-8000-'+String(number).padStart(12,'0');
const GERAL=uuid(1),VENDAS=uuid(2),PAGE=uuid(5),DAY='2026-12-20T12:00:00Z';
const profiles=[{id:'default',name:'Steve',role:'Direção'}];
async function open({channels=[{id:GERAL,name:'geral',unread:false},{id:VENDAS,name:'vendas',unread:false}],enabled=true,readOnly=false,text='**Três** propostas',files=[{id:'f1',name:'proposta.txt',mime_type:'text/plain',size:3}],runs=[],run='r1',card=null,post=null}={}){
 localStorage.clear();
 const calls=[],routes=[],menu=document.querySelector('#menu'),page=document.querySelector('#page');
 const chat=(id,said)=>({id,kind:'chat',title:'Conversa '+id,profile_ids:['default'],status:'completed',created_at:DAY,updated_at:DAY,runs,messages:[
  {id:id+'-q',role:'user',text:'Pedido',created_at:DAY,run_id:null},{id:id+'-a',role:'assistant',profile_id:'default',run_id:run,text:said,attachments:files,created_at:DAY}]});
 const rows=[chat('c1',text),chat('c2','Outra')],posts=[];
 const view=mountConversations(page,{listHost:menu,route:'c1',selectedProfile:'default',readOnly,userName:()=>'Bia',onRoute:(id,options={})=>routes.push([id,options]),onWork:()=>({}),
  onAction:async(action,payload={})=>{
   calls.push([action,payload]);
   if(action==='channel_list')return {enabled:true,viewer_id:'me',channels,archived:[]};
   if(action==='channel_post'){await post?.();posts.push({id:uuid(9+posts.length),seq:posts.length+1,author_id:'me',author_name:'Bia',profile_id:null,via_profile_id:'default',text,mentions:[],attachments:[],refused:[],created_at:DAY,replies:0,repliers:[],working_profile_ids:[]});return {post_id:posts.at(-1).id};}
   if(action==='channel_get')return {enabled:true,viewer_id:'me',channels,archived:[],channel:{id:payload.channel_id,name:'vendas',last_seq:1,can_write:true},posts,routines:[],unread_threads:[],thread:null};
   if(action==='channel_read')return {channels,archived:[]};
   if(action==='work_cards')return {viewer_id:'me',cards:card?[card]:[]};
   return {enabled:true,channels:enabled,capabilities:{chat:true},conversations:rows};
  }});
 view.update({profiles});await settle();
 const one=selector=>document.querySelector(selector),all=selector=>[...document.querySelectorAll(selector)];
 return {view,calls,routes,one,all,rows,sent:()=>calls.filter(([action])=>action==='channel_post').map(([,payload])=>payload),
  async click(selector){one(selector).click();await settle();},async key(selector,key){one(selector).dispatchEvent(new window.KeyboardEvent('keydown',{key,bubbles:true,cancelable:true}));await settle();},
  async pick(id){const field=one('.cs-to select');field.value=id;field.dispatchEvent(new window.Event('change',{bubbles:true}));await settle();},
  close(){view.destroy();for(const note of all('.cv-told'))note.remove();}};
}
const SEND='[data-share-message]';

test('nothing goes before the person sees it and confirms',async()=>{
 const ui=await open();
 assert.deepEqual(ui.all(SEND).map(button=>button.dataset.shareMessage),['c1-a'],'only the answer of the agent');
 await ui.click(SEND);
 assert.equal(ui.one('.cs-pane h2').textContent,'Enviar para #geral');assert.match(ui.one('.cs-pane header p').textContent,/conversa com Steve/);
 assert.equal(ui.one('.cs-said strong').textContent,'Três');assert.match(ui.one('.cs-said').textContent,/proposta\.txt/);
 assert.equal(ui.one('.cs-notes').textContent,'Todos em #geral vão ver esta resposta e abrir o arquivo. O resto da conversa continua só seu.');
 assert.equal(ui.all('.cs-pane .is-strong').length,1);assert.deepEqual(ui.sent(),[]);
 await ui.click('[data-share="cancel"]');
 assert.equal(ui.one('.cs-pane'),null);assert.ok(!ui.one('.oa-hub').classList.contains('has-file-document'));assert.equal(document.activeElement,ui.one(SEND));
 await ui.click(SEND);await ui.key('.cs-pane','Escape');assert.equal(ui.one('.cs-pane'),null);assert.deepEqual(ui.sent(),[]);
 ui.close();
});
test('the chosen channel receives only which answer it is, and opens with it in sight',async()=>{
 const ui=await open();
 await ui.click(SEND);await ui.pick(VENDAS);
 assert.equal(ui.one('[data-share="send"]').textContent,'Enviar para #vendas');assert.match(ui.one('.cs-notes').textContent,/#vendas/);
 await ui.click('[data-share="send"]');
 const [{channel_id:channel,body}]=ui.sent();
 assert.equal(channel,VENDAS);assert.deepEqual(Object.keys(body).sort(),['answer','idempotency_key']);assert.deepEqual(body.answer,{conversation_id:'c1',message_id:'c1-a'});
 assert.equal(ui.routes.at(-1)[0],'canal-'+VENDAS);assert.equal(ui.one('.cv-told').textContent,'Enviado para #vendas');
 const post=ui.one('.ch-post.is-fresh');assert.match(post.textContent,/Bia/);assert.equal(post.querySelector('.ch-tag').textContent,'Resposta de Steve');
 assert.equal(ui.one('.cs-pane'),null);
 ui.view.route('c1');await settle();await ui.click(SEND);assert.equal(ui.one('.cs-pane h2').textContent,'Enviar para #vendas','the last channel comes chosen');
 // The channel had been left further up: what was sent now is what comes into sight.
 const scroll=ui.one('.ch-room .ch-scroll');let top=100;
 Object.defineProperties(scroll,{scrollHeight:{get:()=>5000,configurable:true},clientHeight:{get:()=>500,configurable:true},scrollTop:{get:()=>top,set:value=>{top=value;},configurable:true}});
 await ui.click('[data-share="send"]');assert.equal(top,5000);
 ui.close();
});
test('a failure keeps the panel, says why, and trying again is the same request',async()=>{
 let failing=true;const ui=await open({post:()=>{if(failing)throw Object.assign(new Error('Sem conexão.'),{status:503});}});
 await ui.click(SEND);await ui.click('[data-share="send"]');
 assert.equal(ui.one('.cs-pane .wb-problem').textContent,'Não deu para confirmar o envio. Tente de novo: a resposta não vai em dobro.');assert.equal(ui.one('.cv-told'),null);assert.equal(document.activeElement.dataset.share,'send');
 failing=false;await ui.click('[data-share="send"]');
 const keys=ui.sent().map(({body})=>body.idempotency_key);assert.equal(keys.length,2);assert.equal(keys[0],keys[1]);
 ui.close();
});
test('two clicks send once, and whoever left meanwhile is not taken away',async()=>{
 let go;const ui=await open({post:()=>new Promise(resolve=>{go=resolve;})});
 await ui.click(SEND);const button=ui.one('[data-share="send"]');button.click();button.click();await settle();
 assert.equal(ui.sent().length,1);assert.ok(ui.one('[data-share="send"]').disabled);
 ui.view.route('c2');await settle();assert.equal(ui.one('.cs-pane'),null);
 go();await settle();
 assert.equal(ui.one('.cv-told').textContent,'Enviado para #geral');assert.equal(ui.one('#oa-title').textContent,'Conversa c2');assert.ok(!ui.routes.some(([route])=>route.startsWith('canal-')));
 ui.close();
});
test('without a channel, without permission or before the end there is nothing to send',async()=>{
 for(const options of [{channels:[]},{enabled:false},{readOnly:true},{runs:[{id:'r1',profile_id:'default',status:'running'}]},{text:'',files:[]}]){const ui=await open(options);assert.equal(ui.one(SEND),null,JSON.stringify(options));ui.close();}
 const ui=await open({channels:[{id:GERAL,name:'geral',unread:false}]});await ui.click(SEND);assert.equal(ui.one('.cs-to select'),null,'one channel needs no choice');ui.close();
});
test('a restricted page is said before sending, and one panel gives place to the other',async()=>{
 const ui=await open({text:'Veja\n'+workLink('page',PAGE),card:{kind:'page',id:PAGE,title:'Orçamento interno',path:[],restricted:true}});
 await ui.click(SEND);await settle();
 assert.equal(ui.all('.cs-notes p')[1].textContent,'"Orçamento interno" é restrita. Quem não tem acesso não consegue abrir, mas lê tudo o que está escrito na resposta.');
 await ui.click('.cs-said [data-media-preview]');
 assert.equal(ui.one('.cs-pane'),null);assert.equal(ui.all('.oa-file-document').length,1);
 await ui.click(SEND);assert.ok(ui.one('.cs-pane'));assert.equal(ui.all('.oa-file-document').length,1);assert.ok(ui.one('.oa-hub').classList.contains('has-file-document'));
 ui.close();
});
test('what the answer says about a restricted item is not promised to stay hidden',()=>{
 assert.equal(restrictedNote([]),'');
 assert.equal(restrictedNote([{title:'Salários'},{title:'Metas'}]),'"Salários" e "Metas" são restritas. Quem não tem acesso não consegue abrir, mas lê tudo o que está escrito na resposta.');
});
test('a failure is told even to whoever closed the panel or went elsewhere',async()=>{
 for(const leave of [ui=>ui.click('[data-share="close"]'),ui=>ui.key('.cs-pane','Escape'),async ui=>{ui.view.route('c2');await settle();}]){
  let fail;const ui=await open({post:()=>new Promise((_,reject)=>{fail=reject;})});
  await ui.click(SEND);await ui.click('[data-share="send"]');await leave(ui);assert.equal(ui.one('.cs-pane'),null);
  fail(Object.assign(new Error('O canal está arquivado.'),{status:409}));await settle();
  assert.equal(ui.one('.cv-told').textContent,'A resposta não foi enviada para #geral. O canal está arquivado.');
  ui.close();
 }
});
test('without a refusal nobody says that it was not sent',async()=>{
 for(const [error,left] of [[Object.assign(new Error('Erro'),{status:503}),false],[new TypeError('Failed to fetch'),false],[new window.DOMException('O escritório mudou.','AbortError'),true]]){
  let fail;const ui=await open({post:()=>new Promise((_,reject)=>{fail=reject;})});
  await ui.click(SEND);await ui.click('[data-share="send"]');
  if(left)ui.view.destroy();else await ui.click('[data-share="close"]');
  fail(error);await settle();
  assert.equal(ui.one('.cv-told')?.textContent,left?undefined:'Não deu para confirmar o envio para #geral. Confira o canal antes de enviar de novo.');
  ui.close();
 }
});
test('a channel archived meanwhile is never changed for another',async()=>{for(const only of [false,true]){
 const channels=[...only?[]:[{id:GERAL,name:'geral',unread:false}],{id:VENDAS,name:'vendas',unread:false}],ui=await open({channels});
 await ui.click(SEND);if(!only)await ui.pick(VENDAS);channels.pop();
 document.dispatchEvent(new window.Event('visibilitychange'));await settle();
 assert.equal(ui.one('.cs-pane'),null);assert.equal(ui.one('.cv-told').textContent,'Este canal não está mais disponível. Nada foi enviado.');assert.deepEqual(ui.sent(),[]);
 ui.close();
}});
test('an answer given before a guidance also goes',async()=>{
 const ui=await open({run:null});await ui.click(SEND);await ui.click('[data-share="send"]');
 assert.equal(ui.sent()[0].body.answer.message_id,'c1-a');ui.close();
});
