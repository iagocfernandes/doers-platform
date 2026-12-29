const paths = {
 textLines:'<path d="M3 6h18M3 12h13M3 18h8"/>',
 selectProperty:'<circle cx="12" cy="12" r="9"/><path d="m8 10 4 5 4-5Z" fill="currentColor" stroke="none"/>',
 table:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18M3 14h18M10 4v16"/>',
 list:'<path d="M8 6h13M8 12h13M8 18h13M3 6h.01M3 12h.01M3 18h.01"/>',
 board:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16M15 4v16"/>',
 filter:'<path d="M4 6h16M7 11h10M10 16h4"/>',
 sort:'<path d="M8 20V4M4 8l4-4 4 4m4-4v16m-4-4 4 4 4-4"/>',
 sliders:'<path d="M3 8h5m4 0h9M3 16h9m4 0h5"/><circle cx="10" cy="8" r="2"/><circle cx="14" cy="16" r="2"/>',
 expand:'<path d="M9 3H3v6m12-6h6v6M3 15v6h6m12-6v6h-6"/>',
 collapse:'<path d="M3 9h6V3m6 0v6h6M9 21v-6H3m18 0h-6v6"/>',
 peek:'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M13 5v14"/>',
 overview:'<rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><rect x="14" y="14" width="7" height="7" rx="1.5"/>',
 clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
 process:'<rect x="3" y="3" width="7" height="5" rx="1"/><rect x="14" y="16" width="7" height="5" rx="1"/><path d="M6.5 8v5h11v3M15 10l3 3-3 3"/>',
 memory:'<circle cx="12" cy="12" r="3"/><circle cx="5" cy="4" r="2"/><circle cx="20" cy="6" r="2"/><circle cx="4" cy="19" r="2"/><circle cx="19" cy="20" r="2"/><path d="m6 6 4 4m4-1 4-2m-8 7-4 4m8-4 4 4"/>',
 plug:'<path d="m9 3 3 3m3-3 3 3m-7 1 6 6-3 3a4 4 0 0 1-6-6l3-3Zm-3 9-5 5m12-11 4-4"/>',
 chat:'<path d="M21 11.5a8.5 8.5 0 0 1-8.5 8.5H4l-1 1v-9a9 9 0 0 1 18-.5Z"/><path d="M7 9h10M7 13h6"/>',
 search:'<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>',
 plus:'<path d="M12 5v14M5 12h14"/>',
 arrow:'<path d="M5 12h14m-5-5 5 5-5 5"/>',
 chevron:'<path d="m9 5 7 7-7 7"/>',
 down:'<path d="m6 9 6 6 6-6"/>',
 check:'<path d="m5 12 4 4L19 6"/>',
 close:'<path d="m6 6 12 12M6 18 18 6"/>',
 play:'<path d="m8 4 12 8-12 8V4Z"/>',
 pause:'<path d="M8 5v14M16 5v14"/>',
 more:'<circle cx="5" cy="12" r="1"/><circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/>',
 bell:'<path d="M18 8a6 6 0 0 0-12 0c0 7-3 7-3 9h18c0-2-3-2-3-9M9 21h6"/>',
 settings:'<path d="m12 3 2 3 3-.3.7 3 2.3 2-2 2 .3 3-3 .7-2 2.3-2-2-3 .3-.7-3L4.3 12l2-2L6 7l3-.7L12 3Z"/><circle cx="12" cy="12" r="3"/>',
 logout:'<path d="M9 4H4v16h5m5-12 4 4-4 4m-7-4h11"/>',
 calendar:'<rect x="3" y="5" width="18" height="16" rx="2"/><path d="M7 3v4M17 3v4M3 11h18m-12 4h3"/>',
 bolt:'<path d="m13 2-9 12h7l-1 8 10-13h-7l1-7Z"/>',
 document:'<path d="M13 3H5v18h14V9l-6-6Zm0 0v6h6M8 13h8M8 17h5"/>',
 group:'<circle cx="9" cy="8" r="3"/><path d="M3 21v-3a6 6 0 0 1 12 0v3m1-16a3 3 0 0 1 0 6m2 3a5 5 0 0 1 3 5v2"/>',
 mic:'<rect x="9" y="2" width="6" height="13" rx="3"/><path d="M5 10v2a7 7 0 0 0 14 0v-2M12 19v3m-3 0h6"/>',
 phone:'<rect x="6" y="2" width="12" height="20" rx="3"/><path d="M10 5h4m-3 14h2"/>',
 whatsapp:'<path d="M20.5 11.5a8.5 8.5 0 0 1-12.8 7.4L3 20l1.2-4.6A8.5 8.5 0 1 1 20.5 11.5Z"/><path d="M8 7c-1 2 3 7 5 7l2-2-2-1-1 1-2-2 1-1-2-2Z"/>',
 shield:'<path d="m12 3 8 3v6c0 5-8 9-8 9s-8-4-8-9V6l8-3Z"/><path d="m8 12 3 3 5-6"/>',
 external:'<path d="M13 4h7v7m0-7-10 10M9 4H4v16h16v-5"/>',
 refresh:'<path d="M20 7v5h-5M4 17v-5h5m-4-4a8 8 0 0 1 13-3l2 3M4 16l2 3a8 8 0 0 0 13-3"/>',
 menu:'<path d="M4 6h16M4 12h16M4 18h16"/>',
 link:'<path d="m10 13 4-4m-6 3-1 1a3.5 3.5 0 0 0 5 5l3-3a3.5 3.5 0 0 0 0-5m1 2 1-1a3.5 3.5 0 0 0-5-5l-3 3a3.5 3.5 0 0 0 0 5"/>',
 copy:'<rect x="8" y="8" width="12" height="13" rx="2"/><path d="M15 8V3H3v12h5"/>',
 mail:'<rect x="3" y="5" width="18" height="14" rx="2"/><path d="m3 6 9 7 9-7"/>',
 monitor:'<rect x="3" y="4" width="18" height="13" rx="2"/><path d="M12 17v4m-5 0h10"/>',
 folder:'<path d="M3 5h7l2 3h9v12H3V5Z"/>',
 info:'<circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-10v1"/>',
 trash:'<path d="M3 6h18M9 6V3h6v3M5 6l1 15h12l1-15M10 10v7m4-7v7"/>',
 edit:'<path d="m15 4 5 5-11 11-6 1 1-6L15 4Zm-2 2 5 5"/>',
 spark:'<path d="m12 3 2.4 6.6L21 12l-6.6 2.4L12 21l-2.4-6.6L3 12l6.6-2.4L12 3Z"/>',
 sidebar:'<rect x="4" y="5" width="16" height="14" rx="2"/><path d="M9.5 5v14"/>',
 smile:'<circle cx="12" cy="12" r="9"/><path d="M8.5 14a4 4 0 0 0 7 0M9 9.5h.01M15 9.5h.01"/>',
 image:'<rect x="4" y="5" width="16" height="14" rx="2"/><path d="m4 16 5-5 4 4 3-3 4 4"/>',
 move:'<path d="M4 12h14m-5-5 5 5-5 5"/>',
 volume:'<path d="M3 9h4l5-4v14l-5-4H3V9Zm13-2a7 7 0 0 1 0 10m3-13a11 11 0 0 1 0 16"/>'
};
export const icon = (name, cls='') => `<svg class="icon ${cls}" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${paths[name]||paths.document}</svg>`;
export const escapeHTML = s => String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export function toast(message){const host=document.querySelector('#toast');host.innerHTML=icon('check')+`<span>${escapeHTML(message)}</span>`;host.classList.add('visible');clearTimeout(window.toastTimer);window.toastTimer=setTimeout(()=>host.classList.remove('visible'),3400)}
export function openModal({title,subtitle='',content='',footer='',size=''}){
 document.querySelectorAll('dialog').forEach(d=>d.close());
 const el=document.createElement('dialog');el.className=`modal ${size}`;el.setAttribute('aria-label',title);
 el.innerHTML=`<header class="modal-head"><div><h2>${escapeHTML(title)}</h2>${subtitle?`<p>${escapeHTML(subtitle)}</p>`:''}</div><button class="icon-btn modal-close" aria-label="Fechar">${icon('close')}</button></header><div class="modal-body">${content}</div><footer class="modal-footer">${footer}</footer>`;
 const previouslyFocused=document.activeElement;
 const close=()=>el.close();el.addEventListener('close',()=>{el.remove();previouslyFocused?.focus?.()});el.querySelector('.modal-close').onclick=close;
 el.addEventListener('click',e=>{if(e.target===el){const r=el.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)close()}});
 document.body.append(el);el.showModal();return{el,body:el.querySelector('.modal-body'),footer:el.querySelector('.modal-footer'),close};
}
