// Files of a conversation on the page: cards, pictures, the panel beside it, its edge, and what did not arrive.
import test,{after} from 'node:test';
import assert from 'node:assert/strict';
import {JSDOM} from 'jsdom';

const dom=new JSDOM('<aside id="menu"></aside><main id="page"></main>',{url:'https://doers.test/#conversations',pretendToBeVisual:true});
const {window}=dom,{document}=window;
window.matchMedia=query=>({media:query,matches:false,addEventListener(){},removeEventListener(){}});
for(const name of ['window','document','localStorage','CSS','MutationObserver','HTMLElement','Element','Node','Event','FormData','AbortController','AbortSignal'])if(window[name]!==undefined)Object.defineProperty(globalThis,name,{value:window[name],configurable:true,writable:true});
globalThis.window=window;globalThis.CSS??={escape:value=>String(value).replace(/["\\]/g,'\\$&')};
let made=0;const freed=[];URL.createObjectURL=()=>'blob:'+ ++made;URL.revokeObjectURL=url=>freed.push(url);
const {mountConversations}=await import('../dist/conversations-page.js');
after(()=>{window.close();setTimeout(()=>process.exit(process.exitCode||0),50);});

const settle=async()=>{for(let i=0;i<8;i++)await new Promise(resolve=>setTimeout(resolve,2));};
const DAY='2026-12-20T12:00:00Z';
const PDF={id:'pdf',name:'Proposta.pdf',mime_type:'application/pdf',size:2048},CSV={id:'csv',name:'Contatos <1>.csv',mime_type:'text/csv',size:40},NOTE={id:'nota',name:'Nota.md',mime_type:'text/markdown',size:40},ONE={id:'foto',name:'Foto.png',mime_type:'image/png',size:900},TWO={...ONE,id:'foto2',name:'Outra.png'},SOUND={id:'som',name:'Voz.mp3',mime_type:'audio/mpeg',size:900};
const chat=(id,answer,user={})=>({id,kind:'chat',title:'Conversa '+id,profile_ids:['default'],status:'completed',created_at:DAY,updated_at:DAY,runs:[],
 messages:[{id:id+'-1',role:'user',text:'Pedido',created_at:DAY,...user},{id:id+'-2',role:'assistant',profile_id:'default',run_id:'r',text:'Pronto.',created_at:DAY,...answer}]});
async function open(answer,{user,route='c1',extra=[],answers={},readOnly=false}={}){
 const rows=[chat('c1',answer,user),...extra],calls=[],page=document.querySelector('#page');
 const view=mountConversations(page,{listHost:document.querySelector('#menu'),route,selectedProfile:'default',readOnly,userName:()=>'Bia',onRoute(){},onOpenArea(){},onRetryTeam(){},
  onAction:async(action,payload={})=>{
   calls.push([action,payload]);
   if(action==='media'){const given=answers[payload.attachment_id];if(given instanceof Error)throw given;return await given||new Blob(['Nome;Valor\nAna;10']);}
   return {enabled:true,capabilities:{chat:!readOnly,media:true},conversations:rows};
  }});
 view.update({profiles:[{id:'default',name:'Steve',role:'Direção'}]});await settle();
 const one=selector=>document.querySelector(selector),all=selector=>[...document.querySelectorAll(selector)];
 const press=(target,key)=>{const event=new window.KeyboardEvent('keydown',{key,bubbles:true,cancelable:true});target.dispatchEvent(event);return event;};
 return {view,rows,calls,one,all,press,hub:()=>one('.oa-hub').classList,click:async selector=>{one(selector).click();await settle();},close(){view.destroy();}};
}

test('files are cards with what they are, pictures show themselves, and a sound keeps its player',async()=>{
 const ui=await open({attachments:[PDF,ONE,CSV,TWO,SOUND]});
 assert.deepEqual(ui.all('.is-card strong').map(item=>item.textContent),['Proposta.pdf','Contatos <1>.csv']);
 assert.deepEqual(ui.all('.is-card small').map(item=>item.textContent),['PDF, 2 KB','Planilha CSV, 1 KB']);
 assert.equal(ui.all('.oa-media-pictures.is-many .is-picture img').length,2,'without a click');
 assert.deepEqual(ui.calls.filter(([action])=>action==='media').map(([,payload])=>payload.attachment_id).sort(),['foto','foto2'],'no other file is read before it is opened');
 assert.ok(ui.one('.is-audio [data-media-open="som"]'));
 const answer=ui.one('.oa-message:not(.from-user)');assert.ok(answer.textContent.indexOf('Pronto.')<answer.textContent.indexOf('Proposta.pdf'),'the text comes first');
 ui.close();
});
test('a picture that cannot be read leaves its name, and the others arrive',async()=>{
 const ui=await open({attachments:[ONE,TWO]},{answers:{foto:Error('fora')}});
 assert.ok(ui.one('[data-media-picture="foto"].is-missing').textContent.includes('Foto.png'));assert.ok(ui.one('[data-media-picture="foto2"].is-loaded img'));ui.close();
});
test('what did not arrive is said with the way out',async()=>{
 const ui=await open({refused_files:[{name:'site<b>.zip',reason:'type'},{name:'video.mp4',reason:'size'}]});
 assert.equal(ui.one('.oa-refused strong').textContent,'2 arquivos não chegaram');assert.match(ui.one('.oa-refused').textContent,/site<b>\.zip O painel não recebe este formato/);
 assert.equal(ui.one('[data-files-open]').hidden,true);ui.close();
 const other=await open({attachments:[PDF],refused_files:[{name:'x.pdf',reason:'motivo novo'}]});assert.match(other.one('.oa-refused').textContent,/^Um arquivo não chegoux\.pdf O arquivo veio vazio/);other.close();
});
test('a card opens the file beside the conversation; the same card, or Esc, closes it',async()=>{
 const ui=await open({attachments:[CSV,NOTE]});
 const field=ui.one('.oa-compose textarea');field.value='rascunho';field.dispatchEvent(new window.Event('input',{bubbles:true}));
 await ui.click('[data-media-preview="csv"]');
 assert.ok(ui.hub().contains('has-file-document'));assert.equal(ui.one('[data-media-preview="csv"]').getAttribute('aria-pressed'),'true');
 assert.equal(ui.one('.oa-file-head h2').textContent,'Contatos <1>.csv');assert.equal(ui.all('.fv-grid tbody tr').length,2);
 assert.equal(document.activeElement.dataset.fileAction,'close');assert.equal(ui.one('.oa-compose textarea').value,'rascunho');
 await ui.click('[data-media-preview="csv"]');assert.equal(ui.one('.oa-file-document'),null);
 await ui.click('[data-media-preview="csv"]');ui.press(document.activeElement,'Escape');await settle();
 assert.equal(ui.one('.oa-file-document'),null);assert.equal(document.activeElement.dataset.mediaPreview,'csv','the keyboard returns to the card');ui.close();
});
test('the other files are tabs, by mouse and by arrows',async()=>{
 const ui=await open({attachments:[CSV,NOTE]},{user:{attachments:[PDF]},answers:{nota:new Blob(['# Título\n\n<script>x</script>'])}});
 assert.equal(ui.one('[data-files-open]').hidden,false);await ui.click('[data-files-open]');
 assert.deepEqual(ui.all('[data-file-tab]').map(tab=>[tab.dataset.fileTab,tab.getAttribute('aria-selected')]),[['pdf','false'],['csv','false'],['nota','true']],'starts at the latest');
 assert.equal(ui.one('.fv-text h4').textContent,'Título');assert.equal(ui.one('.oa-file-document script'),null);assert.ok(ui.one('[data-file-action="copy"]:not([hidden])'));
 ui.press(ui.one('[data-file-tab="nota"]'),'ArrowLeft');await settle();
 assert.equal(ui.one('.oa-file-head h2').textContent,'Contatos <1>.csv');
 await ui.click('[data-files-open]');assert.equal(ui.one('.oa-file-document'),null);ui.close();
});
test('the file fills the area and comes back, and Esc undoes one thing at a time',async()=>{
 const ui=await open({attachments:[CSV]});await ui.click('[data-media-preview="csv"]');
 await ui.click('.oa-file-expand');assert.ok(ui.hub().contains('is-file-focused'));assert.equal(ui.one('.oa-file-expand').getAttribute('aria-label'),'Voltar ao lado da conversa');
 ui.press(ui.one('.oa-file-body'),'Escape');assert.ok(!ui.hub().contains('is-file-focused'));assert.ok(ui.one('.oa-file-document'));
 ui.press(ui.one('.oa-file-body'),'Escape');assert.equal(ui.one('.oa-file-document'),null);
 await ui.click('[data-media-preview="csv"]');assert.ok(!ui.hub().contains('is-file-focused'),'the next one opens beside');ui.close();
});
test('asking for a change starts the message, keeps what was written, and never hides it',async()=>{
 const ui=await open({attachments:[CSV]});
 const field=()=>ui.one('.oa-compose textarea');field().value='depois me avise';field().dispatchEvent(new window.Event('input',{bubbles:true}));
 window.HTMLTextAreaElement.prototype.getClientRects=()=>[{}];
 await ui.click('[data-media-preview="csv"]');await ui.click('.oa-file-expand');await ui.click('[data-file-action="ask"]');
 assert.match(field().value,/No arquivo Contatos <1>\.csv, /);assert.match(field().value,/depois me avise/);assert.equal(document.activeElement,field());
 assert.ok(ui.one('.oa-file-document'),'there is room for both');assert.ok(!ui.hub().contains('is-file-focused'));
 delete window.HTMLTextAreaElement.prototype.getClientRects;
 await ui.click('[data-file-action="ask"]');assert.equal(ui.one('.oa-file-document'),null,'where the file covers the field, it leaves');
 assert.equal(field().value.match(/No arquivo/g).length,1,'asking twice does not repeat it');
 assert.equal(ui.calls.some(([action])=>['message','create'].includes(action)),false,'nothing is sent');ui.close();
 const reader=await open({attachments:[CSV]},{readOnly:true});await reader.click('[data-media-preview="csv"]');assert.ok(!reader.one('[data-file-action="ask"]:not([hidden])'));reader.close();
});
test('a slow file never appears in place of the one opened after it, nor in another conversation',async()=>{
 let free;const slow=new Promise(resolve=>{free=resolve;});
 const ui=await open({attachments:[CSV,NOTE]},{answers:{csv:slow,nota:new Blob(['segunda'])},extra:[chat('c2',{})]});
 await ui.click('[data-media-preview="csv"]');assert.match(ui.one('.oa-file-body').textContent,/Abrindo/);
 await ui.click('[data-file-tab="nota"]');free(new Blob(['a;b']));await settle();assert.match(ui.one('.oa-file-body').textContent,/segunda/);
 ui.view.route('c2');await settle();assert.equal(ui.one('.oa-file-document'),null);assert.equal(ui.one('[data-files-open]').hidden,true);ui.close();
});
test('a PDF still being read never takes the place of the file opened after it',async()=>{
 // Two empty pages, written by hand: the reader finds its way without an index.
 const pdf=new Blob(['%PDF-1.4\n1 0 obj<</Type/Catalog/Pages 2 0 R>>endobj\n2 0 obj<</Type/Pages/Kids[3 0 R 4 0 R]/Count 2>>endobj\n3 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 300]>>endobj\n4 0 obj<</Type/Page/Parent 2 0 R/MediaBox[0 0 200 300]>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF']);
 const ui=await open({attachments:[PDF,NOTE]},{answers:{pdf,nota:new Blob(['a nota'])}}),pages=async()=>{for(let wait=0;wait<200&&!ui.one('.fv-page');wait++)await settle();return ui.all('.fv-page').length;};
 await ui.click('[data-media-preview="pdf"]');assert.equal(await pages(),2,'the reader works here');
 // From here on the PDF is handed to the reader only after the other file is already open.
 const read=pdf.arrayBuffer.bind(pdf);let hand,asked=0;pdf.arrayBuffer=()=>{asked++;return new Promise(resolve=>{hand=()=>resolve(read());});};
 await ui.click('[data-file-tab="nota"]');await ui.click('[data-file-tab="pdf"]');assert.equal(asked,1);await ui.click('[data-file-tab="nota"]');
 hand();await new Promise(resolve=>setTimeout(resolve,500));
 assert.equal(ui.one('.oa-file-body').textContent.trim(),'a nota');assert.equal(ui.one('.fv-page'),null);
 ui.close();
});
test('what does not open says what to do, and a picture lets go of its memory',async()=>{
 const deck={id:'ppt',name:'Plano.pptx',mime_type:'application/vnd',size:9},bad={id:'doc',name:'Quebrado.docx',mime_type:'x',size:9};
 const ui=await open({attachments:[deck,bad,ONE]});
 await ui.click('[data-media-preview="ppt"]');assert.match(ui.one('.oa-file-body').textContent,/Apresentações ainda não abrem aqui/);
 await ui.click('[data-file-tab="doc"]');assert.match(ui.one('.oa-file-body').textContent,/Não deu para ler este arquivo/);
 await ui.click('[data-file-tab="foto"]');const shown=ui.one('.oa-file-body img').src;ui.press(document.activeElement,'Escape');await settle();assert.ok(freed.includes(shown));ui.close();
});
test('the edge changes the width by keyboard and by mouse, inside the limits, and stays',async()=>{
 const ui=await open({attachments:[CSV]});await ui.click('[data-media-preview="csv"]');
 const edge=ui.one('.oa-file-document .cv-grip'),wide=()=>document.documentElement.style.getPropertyValue('--cv-side');
 ui.one('.oa-file-document').getBoundingClientRect=()=>({width:parseInt(wide())||500});ui.one('.oa-main').getBoundingClientRect=()=>({width:1000-(parseInt(wide())||500)});
 edge.focus();assert.equal(edge.getAttribute('aria-valuenow'),'500');assert.equal(edge.getAttribute('aria-valuemax'),'620');
 ui.press(edge,'ArrowLeft');assert.equal(wide(),'540px');ui.press(edge,'End');ui.press(edge,'ArrowLeft');assert.equal(wide(),'620px','the conversation keeps its room');ui.press(edge,'Home');assert.equal(wide(),'340px');
 assert.equal(localStorage.getItem('doers-side-width'),'340');
 const mouse=(type,clientX)=>edge.dispatchEvent(Object.assign(new window.MouseEvent(type,{clientX,bubbles:true,cancelable:true}),{pointerId:1}));
 mouse('pointerdown',600);mouse('pointermove',599);assert.equal(wide(),'340px','a click is not a drag');mouse('pointermove',500);assert.equal(wide(),'440px');assert.ok(edge.classList.contains('is-held'));
 mouse('pointerup',500);assert.ok(!edge.classList.contains('is-held'));assert.equal(localStorage.getItem('doers-side-width'),'440');mouse('pointermove',300);assert.equal(wide(),'440px');
 ui.close();const again=await open({attachments:[CSV]});assert.equal(wide(),'440px');await again.click('[data-media-preview="csv"]');
 again.one('.cv-grip').dispatchEvent(new window.MouseEvent('dblclick',{bubbles:true}));assert.equal(wide(),'');assert.equal(localStorage.getItem('doers-side-width'),null);again.close();
});
