import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';
import {createReviewRequestAdapter,mountSharedChannel,mountSharedCommunications,mountSharedReviewSubmission} from '../dist/shared-communications.js';

const dom=new JSDOM('<!doctype html><div id="inbox"></div><div id="channel"></div><div id="submit"></div><div id="revision"></div>',{url:'https://doers.test/'});
Object.assign(globalThis,{window:dom.window,document:dom.window.document});
if(!globalThis.crypto?.randomUUID)globalThis.crypto={randomUUID:()=>`test-${Math.random()}`};
const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
const base={id:'review-1',thread_id:'thread-1',task:{id:'task-1',title:'Peça de lançamento'},status:'pending',revision:2,submitter:{actor_id:'maia-user',profile_id:'maia',name:'Maia'},reviewer_id:'diego-user',reviewer:{name:'Diego'},latest_version:{id:'version-1',version:1,text:'Arte e legenda prontas para revisão.',created_at:'2026-11-21T12:24:00Z',attachments:[{id:'attachment-1',name:'feed-novembro-v1.png',mime_type:'image/png',size:1200},{id:'attachment-2',name:'briefing.pdf',mime_type:'application/pdf',size:2400}]},versions:[],events:[{kind:'submitted',actor_name:'Maia',version:1,created_at:'2026-11-21T12:24:00Z'}],messages:[{id:'reply-1',actor_id:'diego-user',text:'A decisão fica ligada a esta versão.',created_at:'2026-11-21T12:26:00Z'}],pinned:false,source_thread:{id:'private-1',accessible:true},capabilities:{approve:true,request_changes:true,pin:true,submit_revision:false}};
let current=structuredClone(base),openedTask='',openedPrivate='',calls=[];
async function request(path,options={}){
 calls.push({path,options});
 if(path.startsWith('?'))return {reviews:[current]};
 if(path==='/review-1/decision'){
  current={...current,status:options.body.decision==='approve'?'approved':'changes_requested',revision:current.revision+1,capabilities:{...current.capabilities,approve:false,request_changes:false,submit_revision:options.body.decision==='request_changes'},events:[...current.events,{type:options.body.decision==='approve'?'approved':'changes_requested',actor_name:'Diego',feedback:options.body.feedback,version:1,created_at:'2026-11-21T12:30:00Z'}]};return {review:current};
 }
 if(path==='/review-1/pin'){current={...current,pinned:options.body.pinned};return {review:current};}
 if(path==='/review-1')return {review:current};
 throw new Error(`Unexpected ${path}`);
}
const inbox=mountSharedCommunications(document.querySelector('#inbox'),{request,pollInterval:0,loadMembers:async()=>({members:[{user_id:'diego-user',name:'Diego'}]}),attachmentURL:(reviewId,attachment)=>`/reviews/${reviewId}/attachments/${attachment.id}/content`,onOpenWork:id=>openedTask=id,onOpenPrivate:id=>openedPrivate=id});
await tick();
assert.match(document.querySelector('#inbox').textContent,/Precisa de mim/);
assert.match(document.querySelector('#inbox').textContent,/Peça de lançamento/);
document.querySelector('[data-review-open]').click();await tick();await tick();
assert.equal(document.querySelector('.rc-media-image img').getAttribute('src'),'/reviews/review-1/attachments/attachment-1/content');
assert.match(document.querySelector('#inbox').textContent,/Diego/);assert.doesNotMatch(document.querySelector('#inbox').textContent,/diego-user/);
let openedAttachment='';const originalAnchorClick=dom.window.HTMLAnchorElement.prototype.click;dom.window.HTMLAnchorElement.prototype.click=function(){openedAttachment=this.href;};
document.querySelector('[data-review-attachment="attachment-2"]').click();await tick();assert.match(openedAttachment,/attachment-2\/content$/);dom.window.HTMLAnchorElement.prototype.click=originalAnchorClick;
document.querySelector('[data-review-task]').click();document.querySelector('[data-review-source]').click();
assert.equal(openedTask,'task-1');assert.equal(openedPrivate,'private-1');
document.querySelector('[data-review-pin]').click();await tick();
assert.equal(calls.at(-1).path,'/review-1/pin');assert.equal(calls.at(-1).options.body.pinned,true);
document.querySelector('[data-review-approve]').click();await tick();
assert.equal(calls.at(-1).path,'/review-1/decision');assert.equal(calls.at(-1).options.body.decision,'approve');assert.equal(calls.at(-1).options.body.expected_revision,2);
assert.match(document.querySelector('#inbox').textContent,/Aprovada/);
inbox.show('saved');await tick();assert.match(calls.at(-1).path,/queue=saved/);
inbox.destroy();

let fileReads=0,objectURLs=0;
const originalCreate=URL.createObjectURL,originalRevoke=URL.revokeObjectURL;
URL.createObjectURL=()=>`blob:review-${++objectURLs}`;URL.revokeObjectURL=()=>{};
const mediaAdapter=createReviewRequestAdapter(async path=>path.startsWith('?')?{reviews:[structuredClone(base)]}:{review:structuredClone(base)},{requestFile:async()=>{fileReads++;return new Blob(['image'],{type:'image/png'});}});
await mediaAdapter('list',{queue:'attention'});assert.equal(fileReads,0,'a fila não deve baixar mídia');
const firstDetail=await mediaAdapter('get',{review_id:'review-1'});assert.equal(fileReads,1);assert.equal(firstDetail.review.latest_version.attachments[0].content_url,'blob:review-1');
await mediaAdapter('get',{review_id:'review-1'});assert.equal(fileReads,1,'polling deve reutilizar a miniatura em cache');mediaAdapter.dispose();
URL.createObjectURL=originalCreate;URL.revokeObjectURL=originalRevoke;

let channelCalls=[],channelMessages=[{id:'message-1',kind:'message',actor_id:'diego-user',text:'Hoje fechamos a primeira peça.',parent_id:null,review_id:null,created_at:'2026-11-21T12:00:00Z'},{id:'message-2',kind:'review_event',actor_id:'maia-user',text:'A peça está pronta para revisão.',parent_id:null,review_id:'review-1',created_at:'2026-11-21T12:24:00Z'}],openedReview='',needsMe=0;
const channel=mountSharedChannel(document.querySelector('#channel'),{pollInterval:0,onOpenReview:id=>openedReview=id,onOpenNeedsMe:()=>needsMe++,loadMembers:async()=>({members:[{user_id:'diego-user',name:'Diego'},{user_id:'maia-user',name:'Maia'}]}),request:async(path,options={})=>{channelCalls.push({path,options});if(options.method==='POST')channelMessages=[...channelMessages,{id:'message-3',kind:'message',actor_id:'diego-user',text:options.body.text,parent_id:options.body.parent_id,created_at:'2026-11-21T12:35:00Z'}];return {messages:channelMessages};}});
await tick();await tick();assert.match(document.querySelector('#channel').textContent,/Hoje fechamos/);assert.match(document.querySelector('#channel').textContent,/Diego/);assert.doesNotMatch(document.querySelector('#channel').textContent,/diego-user/);
document.querySelector('#channel [data-channel-needs]').click();assert.equal(needsMe,1);
document.querySelector('#channel [data-channel-review]').click();assert.equal(openedReview,'review-1');
document.querySelector('#channel [data-channel-reply="message-1"]').click();
const channelText=document.querySelector('#channel [name=channel-message]');channelText.value='A peça está pronta.';channelText.dispatchEvent(new dom.window.Event('input',{bubbles:true}));
document.querySelector('#channel form').requestSubmit();await tick();
assert.equal(channelCalls.at(-1).path,'/marketing/messages');assert.equal(channelCalls.at(-1).options.body.parent_id,'message-1');
assert.match(document.querySelector('#channel').textContent,/A peça está pronta\./);channel.destroy();

let submissionCall=null;
const submitRequest=async(path,options={})=>{submissionCall={path,options};return {review:{...base}};};
const submission=mountSharedReviewSubmission(document.querySelector('#submit'),{request:submitRequest,source:{conversation_id:'private-conversation',run_id:'run-1'},tasks:[{id:'task-1',title:'Peça de lançamento'}],reviewers:[{id:'diego-user',name:'Diego'}]});
document.querySelector('#submit [data-submit-toggle]').click();
document.querySelector('#submit [name=review-task]').value='task-1';document.querySelector('#submit [name=reviewer]').value='diego-user';
document.querySelector('#submit form button[type=submit]').click();await tick();
assert.equal(submissionCall.path,'');assert.equal(submissionCall.options.method,'POST');
assert.deepEqual(Object.keys(submissionCall.options.body).sort(),['conversation_id','idempotency_key','reviewer_id','run_id','task_id']);
assert.equal(submissionCall.options.body.conversation_id,'private-conversation');
assert.equal('text' in submissionCall.options.body,false);assert.equal('attachment_ids' in submissionCall.options.body,false);
submission.destroy();

let revisionCall=null;
const changed={...base,status:'changes_requested',revision:5,capabilities:{...base.capabilities,submit_revision:true}};
const revision=mountSharedReviewSubmission(document.querySelector('#revision'),{request:async(path,options)=>{revisionCall={path,options};return {review:{...changed,status:'pending'}};},source:{conversation_id:'private-conversation',run_id:'run-2'},review:changed});
document.querySelector('#revision [data-submit-toggle]').click();
assert.equal(document.querySelector('#revision [name=review-task]'),null);
document.querySelector('#revision form button[type=submit]').click();await tick();
assert.equal(revisionCall.path,'/review-1/revisions');
assert.deepEqual(Object.keys(revisionCall.options.body).sort(),['expected_revision','idempotency_key','run_id']);
assert.equal(revisionCall.options.body.expected_revision,5);
revision.destroy();
console.log('shared communications checks passed');
