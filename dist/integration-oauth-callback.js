// Same-origin landing page only. No tokens, SDK session handling, or external requests.
const url=new URL(location.href),original=url.href,feedback=document.querySelector('[data-callback-status]'),copy=document.querySelector('[data-copy-return]');
const state=url.searchParams.get('state'),code=url.searchParams.get('code');
history.replaceState(null,'',url.pathname);
const validState=typeof state==='string'&&/^[A-Za-z0-9_-]{32,128}$/.test(state)&&url.searchParams.getAll('state').length===1;
const validCode=typeof code==='string'&&code.length>0&&code.length<=2048&&!/[\x00-\x20\x7f]/.test(code)&&url.searchParams.getAll('code').length===1;
if(validState&&validCode&&!url.searchParams.has('error')){
 feedback.textContent='Autorização recebida. Volte à plataforma para concluir e verificar a conexão.';
 copy.hidden=false;
 if(typeof BroadcastChannel!=='undefined'){
  const channel=new BroadcastChannel('doers-integration-oauth-'+state);
  channel.postMessage({type:'doers:integration-oauth',state,code,redirect_uri:url.origin+url.pathname});channel.close();
 }
 copy.addEventListener('click',async()=>{try{await navigator.clipboard.writeText(original);feedback.textContent='Retorno copiado. Cole na janela de autorização da plataforma.'}catch{feedback.textContent='Não foi possível copiar automaticamente. Volte à plataforma e inicie outra autorização.'}});
}else feedback.textContent='A autorização não foi concluída ou o retorno é inválido. Volte à plataforma e tente novamente.';
