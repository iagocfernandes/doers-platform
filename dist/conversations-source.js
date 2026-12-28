/**
 * Meetings gave way to channels, where any agent is called with @. The server still keeps the old
 * ones, and what is read here is what the screens know: no list, warning or address shows a meeting.
 */
const isMeeting=item=>item?.kind==='meeting';
export function withoutMeetings(answer){
 if(!answer||typeof answer!=='object')return answer;
 const next={...answer};
 if(isMeeting(answer.conversation))delete next.conversation;
 if(Array.isArray(answer.conversations))next.conversations=answer.conversations.filter(item=>!isMeeting(item));
 // Both lists carry only meetings.
 for(const key of ['meeting_presence','unread_results'])if(key in answer)next[key]=[];
 if(answer.total_counts)next.total_counts={...answer.total_counts,meeting:0};
 return next;
}
/** An old address of a meeting is answered like any conversation that is no longer there. */
export function openedConversation(answer){
 if([answer?.conversation,...(answer?.conversations||[])].some(isMeeting))throw Object.assign(new Error('As reuniões saíram do painel.'),{status:404});
 return withoutMeetings(answer);
}
