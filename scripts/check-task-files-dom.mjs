import assert from 'node:assert/strict';
import {mountWorkTaskFiles, mountWorkspaceFiles} from '../dist/work-task-files.js';
const id='11111111-1111-4111-8111-111111111111',task='22222222-2222-4222-8222-222222222222';
const bytes=new TextEncoder().encode('%PDF-1.4\n'+'x'.repeat(17000)+'\n%%EOF');const input=new File([bytes],'Meu PDF.pdf',{type:'application/pdf'});let received=0,requests=[],dropped=false;
const api=mountWorkTaskFiles({taskId:task,request:async(path,opts={})=>{requests.push({path,...opts});assert(path.startsWith('/'+task+'/files'));if(!opts.method)return {files:[]};if(path.endsWith('/chunks')){assert.equal(opts.body.offset,received);const n=Buffer.from(opts.body.data_base64,'base64').length;received+=n;return {file:{id,received_bytes:received}};}if(path.endsWith('/complete')){if(!dropped){dropped=true;throw Error('resposta perdida');}return {file:{id,name:input.name,mime_type:'application/pdf',size:bytes.length,status:'ready'}};}return {file:{id,received_bytes:received},chunk_size:8192};},requestFile:async(path)=>{assert.equal(path,'/'+task+'/files/'+id+'/content?inline=true');return new Blob([bytes],{type:'application/pdf'});}});
const uploaded=await api.upload(input);assert.equal(uploaded.id,id);assert.equal(received,bytes.length);assert.equal(requests.filter(x=>x.path.endsWith('/complete')).length,2);assert.equal((await api.fetch(id)).type,'application/pdf');await assert.rejects(()=>api.upload(new File(['bad'],'bad.pdf',{type:'application/pdf'})));api.dispose();await assert.rejects(()=>api.list(),{name:'AbortError'});
const workspacePath = '/workspace-pages/' + task + '/files';
const source = new File(['{"example":true}'], 'Example.json', {type:'application/json'});
const workspaceFile = {id, name:source.name, mime_type:source.type, status:'ready'};
const workspace = mountWorkspaceFiles({pageId:task, request:async(path, opts = {}) => {
  if (!opts.method) {
    assert.equal(path, workspacePath);
    return {files:[workspaceFile]};
  }
  if (path === workspacePath) {
    assert.equal(opts.body.mime_type, 'application/json');
    return {file:{id,received_bytes:0}, chunk_size:8192};
  }
  if (path === workspacePath + '/' + id + '/chunks') {
    assert.equal(Buffer.from(opts.body.data_base64,'base64').toString(), await source.text());
  } else assert.equal(path, workspacePath + '/' + id + '/complete');
  return {file:workspaceFile};
}, requestFile:async path => {
  assert.equal(path, workspacePath + '/' + id + '/content?inline=true');
  return new Blob([await source.text()], {type:source.type});
}});
assert.equal((await workspace.upload(source)).id, id);
assert.deepEqual(await workspace.list(), [workspaceFile]);
assert.equal(await (await workspace.fetch(id)).text(), await source.text());
await assert.rejects(() => workspace.upload(new File(['<svg>'], 'bad.svg', {type:'image/svg+xml'})));
workspace.dispose();
const {JSDOM}=await import(process.env.DOERS_UI_DOM_MODULE||'jsdom');const dom=new JSDOM('<div id="editor"></div>',{pretendToBeVisual:true,url:'https://example.test'});
for(const name of ['window','document','Node','HTMLElement','Element','MutationObserver','DOMParser','getComputedStyle','navigator'])Object.defineProperty(globalThis,name,{value:typeof dom.window[name]==='function'&&name==='getComputedStyle'?dom.window[name].bind(dom.window):dom.window[name],configurable:true});
globalThis.requestAnimationFrame=fn=>setTimeout(fn,0);globalThis.cancelAnimationFrame=clearTimeout;globalThis.innerHeight=900;dom.window.Range.prototype.getClientRects=()=>[];dom.window.Range.prototype.getBoundingClientRect=()=>({top:0,left:0,right:0,bottom:0,width:0,height:0});
const {mountTaskEditor}=await import('../src/task-page-editor.js');let updated;const host=document.querySelector('#editor'),originalURL=URL.createObjectURL,originalRevoke=URL.revokeObjectURL;let revoked=0;URL.createObjectURL=()=> 'blob:task-pdf';URL.revokeObjectURL=()=>revoked++;
const files={list:async()=>[{id,name:'<b>Meu PDF</b>.pdf',mime_type:'application/pdf'}],upload:async file=>{assert.equal(file.name,input.name);return {id};},fetch:async()=>new Blob([bytes],{type:'application/pdf'})};
const editor=mountTaskEditor(host,{files,onChange:doc=>updated=doc});const tick=()=>new Promise(r=>setTimeout(r,10));host.querySelector('.task-page-editor__trigger').click();host.querySelector('[aria-label="Inserir tabela"]').click();assert.ok(host.querySelector('table'));assert.ok(editor.getJSON().content.some(n=>n.type==='table'));
const picker=host.querySelector('input[type=file]');Object.defineProperty(picker,'files',{value:[input],configurable:true});picker.dispatchEvent(new dom.window.Event('change'));await tick();await tick();const nodes=n=>[n,...(n.content||[]).flatMap(nodes)];assert(nodes(updated).some(n=>n.type==='fileAttachment'&&n.attrs.attachmentId===id));assert.equal(host.querySelector('.task-page-file b'),null,'filename is never HTML');assert.equal(host.querySelector('.task-page-file strong').textContent,'<b>Meu PDF</b>.pdf');
[...host.querySelectorAll('.task-page-file button')].find(b=>b.textContent==='Ver PDF').click();await tick();assert.equal(host.querySelector('object').type,'application/pdf');const saved=editor.getJSON();editor.setReadOnly(true);assert.equal([...host.querySelectorAll('.task-page-file button')].find(b=>b.textContent==='Remover bloco').hidden,true);editor.destroy();assert.equal(revoked,1);assert.equal(host.querySelector('object'),null);
const restored=mountTaskEditor(host,{files,document:saved,readOnly:true});await tick();assert.ok(host.querySelector('table'));assert.equal(host.querySelectorAll('.task-page-file').length,1);assert(host.querySelector('.task-page-editor__trigger').hidden);restored.destroy();URL.createObjectURL=originalURL;URL.revokeObjectURL=originalRevoke;dom.window.close();console.log('PASS: scoped resumable PDF upload, read-only PDF node, real Tiptap table/PDF JSON persistence, escaped names and URL disposal.');
const {mountWork}=await import('../dist/work-ui.js');const checkHost=document.createElement('div');document.body.append(checkHost);let mounts=0,writes=0;const row={id:'file-task',title:'Tarefa',status:'todo',description:'Texto',revision:1};const work=mountWork(checkHost,{api:async(p,o={})=>{if(o.method)writes++;return p.includes('/deliveries?')?{deliveries:[],capabilities:{}}:p.includes('/comments?')?{comments:[],revision:1}:{work_items:[row]};},url:p=>'/work'+p,loadEditor:async()=>({mountTaskEditor:()=>{mounts++;return {isBusy:()=>true,getJSON:()=>null,getText:()=>row.description,destroy(){},setReadOnly(){}};}})});await tick();checkHost.querySelector('[data-open=file-task]').click();await tick();const originalMounts=mounts;await work.refresh();assert.equal(mounts,originalMounts,'polling preserves an in-flight PDF upload');checkHost.querySelector('.wk-form').dispatchEvent(new dom.window.Event('submit',{bubbles:true,cancelable:true}));await tick();assert.equal(writes,0);assert.match(checkHost.textContent,/Aguardando envio do PDF/);work.destroy();console.log('PASS: polling and Save preserve in-flight PDF uploads.');
