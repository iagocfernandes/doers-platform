// One rule for whatever opens beside the main column, a file or a topic: drag the edge, or fill the whole area.
const KEY='doers-side-width',LEAST=340,MAIN=380,STEP=40;
const keep=width=>{try{if(width)localStorage.setItem(KEY,String(width));else localStorage.removeItem(KEY);}catch{/* The panel still opens without storage. */}};
const apply=width=>{if(width)document.documentElement.style.setProperty('--cv-side',width+'px');else document.documentElement.style.removeProperty('--cv-side');};
const BIG='<path d="M14 4h6v6M10 20H4v-6M20 4l-7 7M4 20l7-7"/>',SMALL='<path d="M20 10h-6V4M4 14h6v6M14 10l7-7M10 14l-7 7"/>';

export const grip='<div class="cv-grip" role="separator" aria-orientation="vertical" aria-label="Largura da aba lateral" tabindex="0" title="Arraste para mudar a largura"></div>';
export const expandLabel=(wide,from='da conversa')=>wide?`Voltar ao lado ${from}`:'Ampliar';
export const expandIcon=wide=>`<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${wide?SMALL:BIG}</svg>`;

/** Listens for every edge inside `root`. The width is one for all of them and stays in this browser. */
export function watchEdges(root,{signal}={}){
 try{const kept=Number(localStorage.getItem(KEY));apply(kept>=LEAST&&kept<=4000?Math.round(kept):0);}catch{/* Same as above. */}
 const around=edge=>{const panel=edge.parentElement,main=[...panel.parentElement.children].find(item=>item.matches('.oa-main,.ch-room')),width=panel.getBoundingClientRect().width;return {width,most:Math.max(LEAST,width+(main?.getBoundingClientRect().width||0)-MAIN)};};
 const tell=(edge,{width,most})=>{edge.setAttribute('aria-valuemin',LEAST);edge.setAttribute('aria-valuemax',Math.round(most));edge.setAttribute('aria-valuenow',Math.round(width));};
 const change=(edge,wanted,most)=>{const width=Math.round(Math.max(LEAST,Math.min(most,wanted)));apply(width);tell(edge,{width,most});return width;};
 const edgeOf=event=>event.target.closest?.('.cv-grip');
 root.addEventListener('focusin',event=>{const edge=edgeOf(event);if(edge)tell(edge,around(edge));},{signal});
 root.addEventListener('pointerdown',event=>{
  const edge=edgeOf(event);if(!edge||event.button)return;
  event.preventDefault();edge.focus({preventScroll:true});edge.setPointerCapture?.(event.pointerId);edge.classList.add('is-held');
  const {width,most}=around(edge),from=event.clientX,held=new AbortController();let last=0;
  const move=next=>{if(next.pointerId===event.pointerId&&(last||Math.abs(next.clientX-from)>2))last=change(edge,width+from-next.clientX,most);};
  const end=()=>{held.abort();edge.classList.remove('is-held');if(last)keep(last);};
  for(const [name,run] of [['pointermove',move],['pointerup',end],['pointercancel',end],['lostpointercapture',end]])edge.addEventListener(name,run,{signal:held.signal});
 },{signal});
 root.addEventListener('keydown',event=>{
  const edge=edgeOf(event);if(!edge)return;
  const {width,most}=around(edge),wanted={ArrowLeft:width+STEP,ArrowRight:width-STEP,Home:LEAST,End:most}[event.key];if(wanted===undefined)return;
  event.preventDefault();keep(change(edge,wanted,most));
 },{signal});
 root.addEventListener('dblclick',event=>{const edge=edgeOf(event);if(!edge)return;apply(0);keep(0);tell(edge,around(edge));},{signal});
}
