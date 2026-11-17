// Task-scoped PDF transport. No conversation, native path or bearer token enters documents.
const MAX=20*1024*1024;
const abortError=()=>new DOMException('A tarefa mudou.','AbortError');
export function mountWorkTaskFiles({request,requestFile,taskId}){
 let dead=false,listing=null;const controller=new AbortController(),attempts=new Map();
 const path='/'+encodeURIComponent(taskId)+'/files';
 const current=()=>{if(dead||controller.signal.aborted)throw abortError();};
 async function call(url,opts={}){current();let result;for(let i=0;i<2;i++){try{result=await request(url,{...opts,signal:controller.signal});break;}catch(e){if(i||e.name==='AbortError'||(e.status&&e.status<500))throw e;}}current();return result;}
 return {
  async list(){current();if(!listing)listing=call(path).then(r=>{if(!Array.isArray(r.files))throw Error('Não foi possível listar os PDFs.');return r.files;}).catch(e=>{listing=null;throw e;});return listing;},
  async upload(file,{onProgress=()=>{}}={}){
   current();if(!file||!file.name?.toLowerCase().endsWith('.pdf')||(file.type&&file.type!=='application/pdf')||!file.size||file.size>MAX)throw Error('Escolha um PDF de até 20 MB.');
   const buffer=await file.arrayBuffer();current();const bytes=new Uint8Array(buffer);if(new TextDecoder().decode(bytes.slice(0,5))!=='%PDF-')throw Error('O conteúdo não corresponde a um PDF.');
   const hash=[...new Uint8Array(await crypto.subtle.digest('SHA-256',buffer))].map(x=>x.toString(16).padStart(2,'0')).join('');current();
   const identity=file.name+':'+hash;let key=attempts.get(identity);if(!key){key=crypto.randomUUID();attempts.set(identity,key);}
   let response=await call(path,{method:'POST',body:{filename:file.name,mime_type:'application/pdf',size_bytes:file.size,sha256:hash,idempotency_key:key}}),metadata=response.file;
   if(!metadata?.id)throw Error('O envio não retornou um identificador.');
   const chunkSize=Number(response.chunk_size)||8192;if(!Number.isInteger(chunkSize)||chunkSize<1||chunkSize>65536)throw Error('O tamanho de envio não foi confirmado.');
   let offset=Number(metadata.received_bytes)||0;if(!Number.isInteger(offset)||offset<0||offset>bytes.length)throw Error('Não foi possível retomar o envio.');
   while(offset<bytes.length){const chunk=bytes.slice(offset,offset+chunkSize);let binary='';for(const value of chunk)binary+=String.fromCharCode(value);response=await call(path+'/'+encodeURIComponent(metadata.id)+'/chunks',{method:'POST',body:{offset,data_base64:btoa(binary)}});offset+=chunk.length;onProgress(Math.round(offset/bytes.length*100));}
   response=await call(path+'/'+encodeURIComponent(metadata.id)+'/complete',{method:'POST',body:{}});metadata=response.file;
   if(!metadata?.id||!['ready','attached'].includes(metadata.status))throw Error('O PDF ainda não foi confirmado. Repita o envio.');listing=null;return metadata;
  },
  async fetch(id,{signal}={}){current();if(!requestFile)throw Error('O PDF está indisponível.');const abort=new AbortController(),cancel=()=>abort.abort();controller.signal.addEventListener('abort',cancel,{once:true});signal?.addEventListener('abort',cancel,{once:true});try{if(signal?.aborted)throw abortError();const blob=await requestFile(path+'/'+encodeURIComponent(id)+'/content?inline=true',{signal:abort.signal});current();if(blob.type.split(';')[0].trim().toLowerCase()!=='application/pdf'||blob.size>MAX)throw Error('Não foi possível conferir o PDF.');return blob;}finally{controller.signal.removeEventListener('abort',cancel);signal?.removeEventListener('abort',cancel);}},
  dispose(){dead=true;controller.abort();listing=null;attempts.clear();}
 };
}
