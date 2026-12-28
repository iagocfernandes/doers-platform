import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {openedConversation,withoutMeetings} from '../dist/conversations-source.js';
const chat={id:'c1',kind:'chat'},meeting={id:'m1',kind:'meeting'};

test('what the screens read has no meeting, and everything else stays as it came',()=>{
 const answer={enabled:true,capabilities:{chat:true},conversations:[chat,meeting,{id:'t1',kind:'task'}],meeting_presence:[meeting],unread_results:[meeting],total_counts:{chat:2,meeting:5},has_more:true,next_cursor:'x'};
 assert.deepEqual(withoutMeetings(answer),{enabled:true,capabilities:{chat:true},conversations:[chat,{id:'t1',kind:'task'}],meeting_presence:[],unread_results:[],total_counts:{chat:2,meeting:0},has_more:true,next_cursor:'x'});
 assert.equal(answer.conversations.length,3,'the answer itself is not changed');
});
test('a partial answer does not gain fields that would erase what the screen already knows',()=>{
 assert.deepEqual(withoutMeetings({conversations:[chat]}),{conversations:[chat]});
 assert.deepEqual(withoutMeetings({channels:[1]}),{channels:[1]});assert.equal(withoutMeetings(null),null);
});
test('the address of a meeting is answered as a conversation that is gone',()=>{
 for(const answer of [{conversations:[meeting]},{conversation:meeting}])assert.throws(()=>openedConversation(answer),error=>error.status===404);
 assert.deepEqual(openedConversation({conversations:[chat]}),{conversations:[chat]});
});
test('every place that reads conversations goes through here',()=>{
 const live=readFileSync(new URL('../dist/live.js',import.meta.url),'utf8');
 assert.match(live,/return action==='get'\?openedConversation\(result\):withoutMeetings\(result\)/);
 assert.match(live,/resource==='office\/conversations'\?withoutMeetings\(answer\):answer/);
 assert.match(live,/get\(agentURL\('office\/conversations',id,org\)\+'&kind=chat'\)\.then\(withoutMeetings\)/);
});
