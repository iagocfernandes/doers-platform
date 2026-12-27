// Run with DOERS_UI_DOM_MODULE=/absolute/path/to/jsdom/lib/api.js node scripts/check-office-meeting-ui.mjs.
import assert from 'node:assert/strict';
import {mountOfficeActions} from '../dist/office-actions-ui.js';
const {JSDOM}=await import(process.env.DOERS_UI_DOM_MODULE||'jsdom');
const dom=new JSDOM('<div id="host"></div><div id="other"></div>',{url:'https://office.test/',pretendToBeVisual:true});
global.document=dom.window.document;global.window=dom.window;
const timers=new Map();let timerId=0;
global.setTimeout=(fn,delay)=>{timers.set(++timerId,{fn,delay});return timerId;};global.clearTimeout=id=>timers.delete(id);
const flush=async()=>{for(let i=0;i<20;i++)await Promise.resolve();};
const poll=async()=>{const [id,{fn}]=[...timers].filter(([,timer])=>timer.delay===3000||timer.delay===15000).at(-1);timers.delete(id);fn();await flush();};
const caps={chat:true,meetings:true,stop:true,approval:true,review:true,close:true};
const profiles=[{id:'default',name:'Steve'},{id:'ana',name:'Ana'},{id:'bruno',name:'Bruno'}];
const message=(id,text)=>({id,role:'assistant',text,profile_id:'ana',created_at:'2026-11-11T10:'+id.padStart(2,'0')+':00Z'});
const meeting={id:'meeting-old',kind:'meeting',title:'Planejamento',profile_ids:['ana','bruno'],round_id:'round-1',status:'completed',meeting_state:'awaiting_review',result_unread:true,result:{id:'result-1',text:'# Resultado\n\n**Entrega aprovada**\n- Preparar proposta\n- Revisar prazo\n<img src=x onerror=alert(1)>',created_at:'2026-11-11T10:30:00Z',reviewed_at:null},messages:[message('20','Contribuição recente')],runs:[],has_more_messages:true,next_message_cursor:'messages-older'};
const thin={id:meeting.id,title:meeting.title,round_id:meeting.round_id,meeting_state:meeting.meeting_state,result_unread:true};
const chat={id:'legacy-task',kind:'task',title:'Solicitação anterior',profile_ids:['ana'],status:'completed',messages:[],runs:[]};
const active={id:'active',kind:'meeting',title:'Em andamento',round_id:'round-active',profile_ids:['ana','bruno'],status:'running',meeting_state:'contributing',result:null,result_unread:false,messages:[],runs:[{id:'run-active',profile_id:'ana',status:'running',phase:'contribution',approval:{request_id:'approval-1',description:'Executar consulta'}}]};
let state=structuredClone(meeting),calls=[],events=[];
const response=conversations=>({enabled:true,capabilities:caps,total_counts:{chat:1,meeting:30},meeting_presence:[thin],unread_results:state.result_unread?[{...thin,id:'meeting-recent'}]:[],conversations});
const action=async(type,payload)=>{calls.push({type,payload});
 if(type==='list')return {...response(payload.kind==='chat'?[chat]:payload.cursor?[{...active,id:'page-two',title:'Página dois'}]:[active,{...active,id:'meeting-recent',title:'Reunião recente'}]),has_more:payload.kind==='meeting'&&!payload.cursor,next_cursor:payload.kind==='meeting'&&!payload.cursor?'history-older':null};
 if(type==='get'){const entry=payload.conversation_id===state.id?state:payload.conversation_id===chat.id?chat:active;return {...response([{...entry,...(payload.before?{messages:[message('01','Primeira contribuição')],has_more_messages:false,next_message_cursor:null}:{})}]),...(payload.before?{}:{meeting_presence:undefined,unread_results:undefined})};}
 if(type==='review'){assert.equal(payload.result_id,state.result.id);state={...state,result_unread:false,result:{...state.result,reviewed_at:'2026-11-11T11:00:00Z'}};return response([state]);}
 if(type==='close'){assert.equal(payload.round_id,state.round_id);state={...state,meeting_state:'closed'};return response([state]);}
 if(type==='create'||type==='message')throw Error('No automatic requests allowed in this check');
 return response([active]);
};
// Omit metadata keys in detail responses, as supported by the UI merge contract.
const onAction=async(type,payload)=>{const result=await action(type,payload);for(const key of ['meeting_presence','unread_results'])if(result[key]===undefined)delete result[key];return structuredClone(result);};
const host=document.querySelector('#host'),ui=mountOfficeActions(host,{profiles,onAction,onStateChange:value=>events.push(value)});
await flush();
assert.equal(host.querySelector('[data-kind]'),null,'one history, without a tab for meetings');
assert.deepEqual(calls.map(call=>[call.type,call.payload.kind]),[['list','chat'],['list','meeting']],'old meetings come once, after the conversations');
assert.deepEqual([...host.querySelectorAll('.oa-history-heading')].map(el=>el.textContent),['Conversas','Reuniões antigas']);
assert(host.querySelector('[data-conversation="legacy-task"]'));
host.querySelector('[data-conversation="legacy-task"]').click();await flush();
assert.equal(calls.at(-1).type,'get');assert.equal(host.querySelector('textarea').disabled,false);
host.querySelector('textarea').value='Rascunho continua';
const exactOpenStart=calls.length;ui.show('chat',{conversationId:meeting.id,focus:false});await flush();
assert.deepEqual(calls.slice(exactOpenStart).map(call=>call.type),['get'],'exact open reads only the selected detail');
assert.equal(calls.at(-1).payload.conversation_id,meeting.id);
assert.equal(host.querySelectorAll('.oa-history-items [data-conversation]').length,4,'the conversation, the loaded meetings and the selected older one appear together');
assert(host.querySelector('[data-conversation="meeting-recent"]'));
assert.equal(host.querySelector('.oa-thread-header h3').textContent,'Planejamento');assert(!host.querySelector('.oa-sidebar').contains(host.querySelector('.oa-thread-header')),'conversation header stays in central workspace');assert(host.querySelector('.oa-history-search'),'compact sidebar has search');
assert(host.querySelector('[data-conversation="active"]'));assert(host.querySelector('.oa-result'));
assert.equal(host.querySelector('.oa-compose'),null,'an old meeting is only read');assert.match(host.querySelector('.oa-past-note').textContent,/só para leitura/);assert.equal(host.querySelector('[data-result-action="continue"]'),null);
assert.equal(calls.filter(call=>call.type==='review').length,0,'opening or polling never implicitly reviews');
assert.equal(host.querySelector('.oa-result-body img'),null);assert(host.querySelector('.oa-result-body ul'));assert(host.querySelector('.oa-result-body').textContent.includes('<img'));
assert(events.at(-1).conversations.some(c=>c.id==='legacy-task'));assert.equal(events.at(-1).meeting_presence.length,1);assert.equal(events.at(-1).unread_results.length,1);
const thread=host.querySelector('.oa-thread');await poll();assert.equal(host.querySelector('.oa-thread'),thread,'a poll changes only the parts that changed');
host.querySelector('[data-oa="older-messages"]').click();await flush();assert.equal(calls.at(-1).payload.before,'messages-older');
assert(host.querySelector('.oa-transcript').textContent.includes('Primeira contribuição'));assert(host.querySelector('.oa-transcript').textContent.includes('Contribuição recente'));
await poll();assert.equal(host.querySelector('[data-oa="older-messages"]'),null,'poll keeps loaded pagination boundary');
host.querySelector('[data-oa="more-history"]').click();await flush();assert(calls.some(call=>call.type==='list'&&call.payload.cursor==='history-older'));assert.equal(host.querySelector('.oa-thread-header h3').textContent,'Planejamento');
await poll();assert.equal(host.querySelector('[data-oa="more-history"]'),null,'refresh does not reset exhausted history cursor');
host.querySelector('[data-result-action="view"]').click();await flush();assert.equal(host.querySelector('.oa-document').hidden,false);const documentPanel=host.querySelector('.oa-document');assert.equal(calls.filter(call=>call.type==='review').length,0,'view does not review');
host.querySelector('[data-result-action="focus"]').click();assert(host.querySelector('.oa-hub').classList.contains('is-document-focused'));host.querySelector('[data-result-action="focus"]').click();host.querySelector('[data-result-action="dismiss"]').click();assert(host.querySelector('.oa-document').hidden);assert.equal(host.querySelector('.oa-document'),documentPanel);assert.equal(calls.filter(call=>call.type==='review').length,0,'focus and dismiss do not review');
host.querySelector('[data-result-action="view"]').click();assert.equal(host.querySelector('.oa-document'),documentPanel);await poll();assert.equal(calls.filter(call=>call.type==='review').length,0,'reopen and polling do not review');host.querySelector('[data-result-action="review"]').click();await flush();assert.equal(calls.filter(call=>call.type==='review').length,1);assert.equal(calls.find(call=>call.type==='review').payload.result_id,'result-1');
const requestsBefore=calls.filter(call=>['create','message'].includes(call.type)).length;
host.querySelector('[data-result-action="handoff"]').click();await flush();assert.equal(host.querySelector('.oa-thread-header h3').textContent,'Nova conversa');assert(host.querySelector('textarea').value.includes('Entrega aprovada'));assert.equal(host.querySelector('[name="work-profile"]'),null);assert.match(host.querySelector('.oa-agent-context').getAttribute('aria-label'),/Steve/);assert.equal(calls.filter(call=>['create','message'].includes(call.type)).length,requestsBefore);
ui.show('chat',{conversationId:meeting.id,focus:false});await flush();state={...state,result:null,result_unread:false,meeting_state:'needs_attention',round_id:'failed-round',runs:[{id:'partial',profile_id:'ana',status:'interrupted',output:'Contribuição parcial preservada'}]};
await poll();assert.equal(host.querySelector('.oa-result'),null,'a newer failed round never shows an old final');assert(host.querySelector('.oa-messages').textContent.includes('Contribuição parcial preservada'));assert(host.querySelector('[data-result-action="close"]'));
host.querySelector('[data-result-action="close"]').click();await flush();assert.equal(calls.filter(call=>call.type==='close').at(-1).payload.round_id,'failed-round');assert(host.querySelector('.oa-thread-header').textContent.includes('Encerrada'));
// What was written for a conversation waited there while the person read the meeting.
ui.show('chat',{conversationId:chat.id,focus:false});await flush();const prompt=host.querySelector('textarea'),form=host.querySelector('form');assert.equal(prompt.value,'Rascunho continua');prompt.focus();prompt.setSelectionRange(2,7);
const beforeComposition=calls.length;for(const options of [{isComposing:true},{ctrlKey:true,isComposing:true},{shiftKey:true}])prompt.dispatchEvent(new dom.window.KeyboardEvent('keydown',{key:'Enter',...options,bubbles:true,cancelable:true}));await flush();assert.equal(calls.length,beforeComposition,'composing Enter and Shift+Enter do not submit');
await poll();assert.equal(host.querySelector('textarea'),prompt);assert.equal(host.querySelector('form'),form);assert.equal(document.activeElement,prompt);assert.equal(prompt.selectionStart,2);
ui.show('chat',{conversationId:meeting.id,focus:false});await flush();
// Viewer capabilities are enforced by the buttons and action handler.
state={...meeting};caps.review=false;caps.close=false;await poll();assert(host.querySelector('[data-result-action="review"]').disabled);assert(host.querySelector('[data-result-action="close"]').disabled);const reviewed=calls.filter(call=>call.type==='review').length;host.querySelector('[data-result-action="view"]').click();await flush();assert.equal(calls.filter(call=>call.type==='review').length,reviewed);
ui.show('chat',{conversationId:'active',focus:false});await flush();assert(host.querySelector('.oa-transcript').open);assert(host.querySelector('[data-stop="run-active"]'));assert(host.querySelector('[data-approval="once"]'));
ui.open('chat');await flush();host.querySelector('textarea').value='ࠀ'.repeat(6000);host.querySelector('form button').click();await flush();assert.equal(calls.filter(call=>['create','message'].includes(call.type)).length,requestsBefore);assert(host.querySelector('.oa-problem').textContent.includes('grande demais'));
const other=mountOfficeActions(document.querySelector('#other'),{profiles,onAction:async()=>({enabled:true,capabilities:caps,conversations:[],meeting_presence:[],unread_results:[]})});await flush();assert.equal(document.querySelector('#other [data-conversation]'),null,'new mount cannot inherit another user history');
other.destroy();ui.destroy();assert.equal(host.innerHTML,'');
console.log('PASS: one history with the old meetings at the end; no way to start or continue one; exact old meeting selection; safe result Markdown; explicit exact review; terminal close without result; failed partial output; result-to-chat draft only; list/message pagination retained across polls; compose DOM/cursor; top presence merge; viewer controls; approvals/stop; UTF-8 limit; new-context isolation.');
