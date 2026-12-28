// PDF pages drawn beside the conversation. The reader is Mozilla's pdf.js, brought only when a PDF is opened.
const HERE=new URL('./vendor/pdf/',import.meta.url).href,MAX_PIXELS=16e6,MAX_PAGES=1000;
let library=null;
const reader=()=>library||=import('./vendor/pdf/pdf.js').then(pdf=>{pdf.GlobalWorkerOptions.workerSrc=HERE+'pdf.worker.js';return pdf;}).catch(()=>{library=null;throw Error('Não deu para carregar o leitor de PDF. Tente de novo ou baixe o arquivo.');});

/** Draws the pages near the reading area and lets go of the far ones, so that a long file stays light. */
export async function showPDF(host,buffer,current=()=>true){
 const pdf=await reader(),opening=pdf.getDocument({data:new Uint8Array(buffer),wasmUrl:HERE});
 let file;try{file=await opening.promise;}catch(error){void opening.destroy();throw Error(error?.name==='PasswordException'?'Este PDF tem senha. Baixe para abrir no seu computador.':'Não deu para ler este PDF. Baixe para abrir no seu computador.');}
 let gone=false,timer=null;const sheets=[],pages=Math.min(file.numPages,MAX_PAGES),first=(await file.getPage(1)).getViewport({scale:1});
 const list=document.createElement('div');list.className='fv-pages';
 for(let number=1;number<=pages;number++){
  const page=document.createElement('section');page.className='fv-page';page.setAttribute('aria-label',`Página ${number} de ${file.numPages}`);page.style.aspectRatio=`${first.width} / ${first.height}`;
  list.append(page);sheets.push({page,number,near:false,width:0,natural:first.width,turn:0,task:null});
 }
 const clear=sheet=>{sheet.turn++;sheet.task?.cancel();sheet.task=null;sheet.width=0;sheet.page.replaceChildren();};
 async function draw(sheet){
  const width=sheet.page.clientWidth;if(gone||!sheet.near||!width||Math.abs(width-sheet.width)<2)return;
  const turn=++sheet.turn;sheet.task?.cancel();sheet.width=width;
  try{
   const page=await file.getPage(sheet.number);if(gone||turn!==sheet.turn)return;
   const natural=page.getViewport({scale:1}),view=page.getViewport({scale:width/natural.width});
   sheet.natural=natural.width;sheet.page.style.aspectRatio=`${natural.width} / ${natural.height}`;sheet.page.style.setProperty('--total-scale-factor',width/natural.width);
   const fine=Math.min(window.devicePixelRatio||1,2,Math.sqrt(MAX_PIXELS/(view.width*view.height))),canvas=document.createElement('canvas'),text=document.createElement('div');
   canvas.width=Math.floor(view.width*fine);canvas.height=Math.floor(view.height*fine);canvas.setAttribute('aria-hidden','true');text.className='fv-words';
   sheet.task=page.render({canvas,viewport:view,transform:fine===1?null:[fine,0,0,fine,0,0]});
   await sheet.task.promise;if(gone||turn!==sheet.turn)return;
   sheet.page.replaceChildren(canvas,text);
   // The words lie over the drawing, so that they can be selected, copied and read aloud.
   await new pdf.TextLayer({textContentSource:page.streamTextContent(),container:text,viewport:view}).render();
  }catch(error){if(!gone&&turn===sheet.turn&&error?.name!=='RenderingCancelledException'){sheet.page.replaceChildren();sheet.page.insertAdjacentHTML('beforeend','<p class="oa-file-notice">Esta página não pôde ser mostrada.</p>');}}
 }
 const watcher=window.IntersectionObserver?new IntersectionObserver(entries=>{for(const entry of entries){const sheet=sheets.find(item=>item.page===entry.target);sheet.near=entry.isIntersecting;if(sheet.near)void draw(sheet);else clear(sheet);}},{root:host,rootMargin:'100% 0px'}):null;
 const sizes=window.ResizeObserver?new ResizeObserver(()=>{
  for(const sheet of sheets)if(sheet.width)sheet.page.style.setProperty('--total-scale-factor',sheet.page.clientWidth/sheet.natural);
  clearTimeout(timer);timer=setTimeout(()=>{for(const sheet of sheets)void draw(sheet);},160);
 }):null;
 // Another file may have been opened while this one was being read.
 if(!current()){watcher?.disconnect();void opening.destroy();return null;}
 host.replaceChildren(list);sizes?.observe(list);
 if(pages<file.numPages)host.insertAdjacentHTML('beforeend',`<p class="fv-note">Aqui aparecem as primeiras ${MAX_PAGES} páginas. Baixe para ver todas.</p>`);
 for(const sheet of sheets){if(watcher)watcher.observe(sheet.page);else{sheet.near=true;void draw(sheet);}}
 return {pages:file.numPages,destroy(){gone=true;clearTimeout(timer);watcher?.disconnect();sizes?.disconnect();for(const sheet of sheets)sheet.task?.cancel();void opening.destroy();}};
}
